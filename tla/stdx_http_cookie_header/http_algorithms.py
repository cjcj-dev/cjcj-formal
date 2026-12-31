"""Executable source models and independent checks. No HTTP, filesystem uploads
or Cangjie runtime. Findings are witnessed differences in the modeled source
branches. The anchors detect drift but are not an equivalence proof.
"""
import ast
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from itertools import product
import json
from pathlib import Path
import re
from urllib.parse import quote_plus, unquote

JAR, HEADER, HANDLER = "cookie_jar.cj", "http_header.cj", "http_handler.cj"
UTC = timezone.utc
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
END = datetime(9999, 1, 1, tzinfo=UTC)
PAST = datetime(1, 1, 1, tzinfo=UTC)
LIMIT = 100 * 365 * 86400
WSP = " \t\r\n\v\f"
TCHAR = b"!#$%&'*+-.^_\x60|~"
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


class Sources:
    def __init__(self, root):
        self.files = {}
        self.paths = {}
        self.count = 0
        manifest = json.loads(Path(__file__).with_name("anchors.json").read_text())
        assert manifest["repo"] == "stdx" and manifest["anchors"]
        symbols = 0
        for entry in manifest["anchors"]:
            path = Path(entry["file"])
            assert entry["repo"] == "stdx" and path.is_relative_to("src/stdx")
            text = (root / path).read_text()
            self.files[path.name] = text
            self.paths[path.name] = path
            code = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
            for name in entry["symbols"]:
                decl = r"\b(?:func|class|interface|struct|prop|let|var|const)\s+" + re.escape(name) + r"\b"
                assert re.search(decl, code), f"Missing declaration {path} {name}"
                symbols += 1
            for pattern in entry.get("patterns", []):
                assert re.search(pattern, code), f"Source drift {path} {pattern}"
        print(f"[PASS] {len(self.files)} files, {symbols} anchored declarations under {root}")

    def __getitem__(self, name):
        return self.files[name]

    def finding(self, file, snippet, witness, message):
        """Bind each diagnostic to a unique statement, even after line shifts."""
        text = self[file]
        if snippet not in text:
            print(f"[DRIFT] {file} changed, recheck model for {message}")
            return
        assert text.count(snippet) == 1, (file, snippet)
        assert witness, f"Invalid witness for {message}"
        number = text.count("\n", 0, text.index(snippet)) + 1
        print(f"[FIND] {self.paths[file]}:{number} {message}")
        self.count += 1


def token(s):
    return bool(s) and all(c.isascii() and (c.isalnum() or ord(c) in TCHAR) for c in s)


def valid_value(raw):
    return all(b == 9 or b >= 32 and b != 127 for b in raw)


def field(line):
    name, colon, value = line.partition(":")
    if not colon or not token(name) or not valid_value(value.encode()):
        raise ValueError("invalid field")
    return name.lower(), value.strip(" \t")


def rejected(fn, arg):
    try:
        fn(arg)
    except ValueError:
        return True
    return False


def check_headers(src):
    st = src["str.cj"]
    table = re.search(r"let ISTOKENTABLE: Array<Bool> = \[(.*?)\]", src["cookie.cj"], re.S)[1]
    cookie_tokens = [v == "true" for v in re.findall(r"true|false", table)]
    token_arms = re.findall(r"case (b'[^\n]*?) =>\s*\n?\s*flags \|= [^\n]*CHAR_TOKEN", st)
    if token_arms:
        literals = " | ".join(token_arms)
    else:
        literals = re.search(r"case (b'!'.*?) =>", st)[1]
    punctuation = {ord(ast.literal_eval(lit)) for lit in re.findall(r"b'(?:\\.|[^'])'", literals)}
    assert "b >= 0x20 && b != 0x7f" in st and r"b == b'\t'" in st
    for b in range(256):
        token_bit = bytes([b]).isalnum() or b in punctuation
        value_bit = token_bit or (b >= 32 and b != 127) or b == 9
        assert (b < len(cookie_tokens) and cookie_tokens[b]) == token_bit == token(chr(b))
        assert value_bit == valid_value(bytes([b])) == (b == 9 or 32 <= b <= 126 or b >= 128)
        assert rejected(field, "X:" + chr(b)) != value_bit

    # Evaluate the dispatch cases from str.cj against the slot table in http_header.cj.
    names = re.findall(r'"(.*?)"', re.search(r"let headerNames = \[(.*?)\]", src[HEADER], re.S)[1])
    ids = {key: int(n) for key, n in re.findall(r"const (HDR_\w+) = (\d+)", src[HEADER])}
    cases = re.split(r"^        case (\d+) => ", st.split("func headerCandidate(")[1], flags=re.M)
    cases = dict(zip(map(int, cases[1::2]), cases[2::2]))

    def header_id(s):
        clause = cases.get(len(s))
        if not clause:
            return -1
        options = re.findall(r"HDR_[A-Z_]+", clause.split("case _ => return")[0])
        tests = re.findall(r"b'(.)'", clause)
        i = ids[dict(zip(tests, options)).get(s[0].lower(), options[-1])]
        return i if names[i] == s.lower() else -1

    assert len(names) == len(set(names)) == len(ids) == 16
    for i, name in enumerate(names):
        assert token(name) and ids["HDR_" + name.upper().replace("-", "_")] == i
        for variant in (name, name.upper(), name.title(), name.swapcase()):
            assert header_id(variant) == i and field(variant + ": \ta:b\t") == (name, "a:b")
        for j in range(len(name)):
            assert header_id(name[:j] + ":" + name[j+1:]) == -1
    assert header_id("Set-Cookie") == -1
    for bad in ("", ": a", "X : a", "X", "X:a\rb", "X:\n", "X:\x7f"):
        assert rejected(field, bad)
    public = lambda s: valid_value(s.strip(WSP).encode())
    src.finding(HEADER, "let trimmed = value.trimAscii()", public("a\r") and rejected(field, "X:a\r"),
                "add/set strip trailing CR before validation. The wire parser rejects the same value.")
    # The overflow special case writes Set-Cookie fields on separate lines.
    cookies = ["a=1; Expires=Sun, 06 Nov 1994 08:49:37 GMT", "b=2"]
    wire = "set-cookie: " + "\r\nset-cookie: ".join(cookies)
    assert [field(line)[1] for line in wire.split("\r\n")] == cookies
    assert 'buf.append("\\r\\nset-cookie: ")' in src[HEADER]
    src.finding(HEADER, 'buf.append(",")', "; ".join(["a=1", "b=2"]) != ",".join(["a=1", "b=2"]),
                "Two Cookie values in a named slot serialize as a=1,b=2 instead of a=1; b=2.")
    print("[PASS] All 256 field bytes, 16 named slots, custom names and Set-Cookie separation")


# cookie_jar.cj token order matters, especially when two-digit years follow days.
def cookie_date(text):
    fields = {}
    for word in re.split(r"[\x09\x20-\x2f\x3b-\x40\x5b-\x60\x7b-\x7e]+", text):
        if "clock" not in fields and (m := re.match(r"([0-9]{1,2}):([0-9]{1,2}):([0-9]{1,2})(?![0-9])", word)):
            fields["clock"] = tuple(map(int, m.groups()))
        elif "day" not in fields and (m := re.match(r"[0-9]{1,2}(?![0-9])", word)):
            fields["day"] = int(m[0])
        elif "month" not in fields and word[:3].isascii() and word[:3].title() in MONTHS:
            fields["month"] = MONTHS.index(word[:3].title()) + 1
        elif "year" not in fields and (m := re.match(r"[0-9]{2,4}(?![0-9])", word)):
            fields["year"] = int(m[0])
    if len(fields) != 4:
        return None
    y = fields["year"]
    y += 2000 if y <= 69 else 1900 if y <= 99 else 0
    if y < 1601:
        return None
    try:
        return datetime(y, fields["month"], fields["day"], *fields["clock"], tzinfo=UTC)
    except ValueError:
        return None


def check_dates(src):
    util = src["utils.cj"]
    m_scratch = re.search(r'let scratch = "(xxx, .*? GMT)"', util)
    scratch = m_scratch[1] if m_scratch else "xxx, xx xxx xxxxxxxxxxxxxxxxxxxxxx xx:xx:xx GMT"
    days, months = [re.findall(r'Str\("(\w+)"\)', block) for block in
                    re.findall(r'let short\w+Form: Array<Str> = \[(.*?)\]', util, re.S)]
    assert months == MONTHS
    assert dict(re.findall(r'case "([a-z]{3})" => Some\((\d+)\)', src[JAR])) == {
        m.lower(): str(i) for i, m in enumerate(months, 1)}
    offsets = re.findall(r'writeTwoNum\(dateArr, t\.(\w+), (\d+)\)', util)
    assert len(offsets) == 3

    def write(t):
        buf = list(scratch)
        for part, pos in offsets:
            i = int(pos)
            buf[i:i+2] = f"{getattr(t, part):02}"
        i, year = 33, t.year
        while year:
            year, d = divmod(year, 10)
            buf[i] = chr(48 + d)
            i -= 1
        buf[i-11:i+1] = f"{days[(t.weekday()+1)%7]}, {t.day:02} {months[t.month-1]} "
        return "".join(buf[i-11:])

    count = 0
    for y, m, d in product((1601, 1699, 1900, 1970, 1999, 2000, 2024, 2100, 2400, 9999),
                            range(1, 13), range(1, 32)):
        try:
            t = datetime(y, m, d, d % 24, m * 4, 59, tzinfo=UTC)
        except ValueError:
            assert cookie_date(f"{d} {months[m-1]} {y} 0:0:0") is None
            continue
        wire = write(t)
        assert len(wire) == 29 and wire == format_datetime(t, usegmt=True)
        assert cookie_date(wire) == t
        count += 1
    sample = datetime(1994, 11, 6, 8, 49, 37, tzinfo=UTC)
    for s in ("Sunday, 06-Nov-94 08:49:37 GMT", "Sun Nov  6 08:49:37 1994", "6 nOVember 94 8:49:37"):
        assert cookie_date(s) == sample
    for y in range(100):
        assert cookie_date(f"1 Jan {y:02} 0:0:0").year == (1900 if y >= 70 else 2000) + y
    for s in ("1 Jan 1600 0:0:0", "1 Jan 2000", "1 Jan 2000 24:0:0", "1 Jan 2000 0:60:0",
              "1 Jan 2000 0:0:60", "1 Jan 2000 0:0:001", "01 00:00:00", "1 Jan 00:00:00"):
        assert cookie_date(s) is None
    local = sample.astimezone(timezone(timedelta(hours=8), "CST"))
    local_text = format_datetime(local).rsplit(" ", 1)[0] + " CST"
    src.finding("cookie.cj", "expiresValue.format(DateTimeFormat.RFC1123)",
                cookie_date(local_text) == sample + timedelta(hours=8),
                "toSetCookieString formats local Expires fields directly. UTC+8 reparses eight hours late.")
    print(f"[PASS] {count} UTC date roundtrips, legacy forms, year pivot and invalid dates")


@dataclass(frozen=True)
class Cookie:
    name: str
    value: str
    age: int | None = None
    expires: datetime | None = None
    domain: str = ""
    path: str = ""
    secure: bool = False
    http_only: bool = False


def cookie_value(value):
    if len(value) >= 2 and value[0] == value[-1] == '"':
        value = value[1:-1]
    return all(33 <= b < 127 and b not in (34, 44, 59, 92) for b in value.encode())


def valid_domain(s):
    name = s.removeprefix(".")
    return not s or len(name) <= 255 and all(
        re.fullmatch(r"[a-zA-Z0-9-]{1,63}", part) and not part.startswith("-") and not part.endswith("-")
        for part in name.split("."))


def default_path(path):
    return (path.rpartition("/")[0] or "/") if path.startswith("/") else "/"


def match_path(req, path):
    return req == path or (req.startswith(path) and (path.endswith("/") or req[len(path)] == "/"))


def ip(host):
    s = host[1:-1] if host.startswith("[") and host.endswith("]") else host
    return ":" in s or s.count(".") == 3 and all(c in "0123456789." for c in s)


def match_domain(host, domain):
    host, domain = host.lower(), domain.lower()
    return host == domain or host.endswith("." + domain) and not ip(host)


def int64_literal(s):
    # std.convert Int64.tryParse accepts marked bases and digit separators.
    if not re.fullmatch(r"-?(?:[0-9](?:_?[0-9])*|0[xX][\da-fA-F](?:_?[\da-fA-F])*|"
                        r"0[bB][01](?:_?[01])*|0[oO][0-7](?:_?[0-7])*)", s, re.ASCII):
        return None
    n = int(s, 0 if re.match(r"-?0[xXbBoO]", s) else 10)
    return n if -(1 << 63) <= n < 1 << 63 else None


def parse_cookie(line, request="/"):
    pair, *attrs = line.strip(WSP).split(";")
    name, eq, value = pair.partition("=")
    name, value = name.strip(WSP), value.strip(WSP)
    if not eq or not token(name) or not cookie_value(value):
        return None
    c = Cookie(name, value)
    for av in attrs:
        k, _, v = av.partition("=")
        k, v = k.strip(WSP).lower(), v.strip(WSP)
        if k == "max-age" and v:
            c = replace(c, age=int64_literal(v))
        elif k == "expires" and (date := cookie_date(v)):
            c = replace(c, expires=date)
        elif k == "domain" and v and valid_domain(v):
            c = replace(c, domain=v.removeprefix(".").lower())
        elif k == "path":
            ok = v.startswith("/") and all(32 <= b < 127 and b != 59 for b in v.encode())
            c = replace(c, path=v if ok else default_path(request))
        elif k == "secure":
            c = replace(c, secure=True)
        elif k == "httponly":
            c = replace(c, http_only=True)
    return c


def set_cookie(c):
    parts = [f"{c.name}={c.value}"]
    if c.expires:
        parts.append("Expires=" + format_datetime(c.expires, usegmt=True))
    if c.age is not None:
        parts.append(f"Max-Age={c.age}")
    if c.domain:
        parts.append("Domain=" + c.domain.removeprefix("."))
    if c.path:
        parts.append("Path=" + c.path)
    return "; ".join(parts + ["Secure"] * c.secure + ["HttpOnly"] * c.http_only)


def expiry(c, now):
    if c.age is not None:
        if c.age <= 0:
            return True, PAST
        return True, END if c.age > LIMIT else now + timedelta(seconds=c.age)
    if c.expires:
        return True, PAST if c.expires < now else c.expires
    return False, END


@dataclass
class Entry:
    cookie: Cookie
    host_only: bool
    created: datetime
    access: datetime
    expires: datetime


def evict(entries, now, quota, keep):
    by_domain = defaultdict(list)
    for key, e in entries.items():
        if e.expires > now:
            by_domain[key[0]].append(key)
    def latest(keys, n):
        return sorted(keys, key=lambda k: entries[k].access, reverse=True)[:n]
    candidates = [k for group in by_domain.values() for k in latest(group, quota)]
    return {k: entries[k] for k in latest(candidates, keep)}


class Jar:
    """Flattened cookieEntries, with an explicit clock, no locking or I/O."""
    def __init__(self, limits):
        self.cap, self.quota, self.keep = limits
        self.entries = {}

    def store(self, cookies, host, req, now, secure=True, http=True, suffixes=()):
        host = host.lower().rstrip(".")
        touched = set()
        for c in cookies:
            domain = c.domain.lower().removeprefix(".")
            if domain in suffixes:
                if domain != host:
                    continue
                domain = ""
            if domain and (ip(host) or not match_domain(host, domain)):
                continue
            if (c.http_only and not http) or (c.secure and not secure):
                continue
            path = c.path if c.path.startswith("/") else default_path(req)
            key = (domain or host, path, c.name)
            if not secure and any(name == c.name and e.cookie.secure and e.expires > now
                                  and (match_domain(key[0], d) or match_domain(d, key[0]))
                                  and match_path(path, p) for (d, p, name), e in self.entries.items()):
                continue
            end = expiry(c, now)[1]
            if end > now and len(self.entries) >= self.cap:
                self.entries = evict(self.entries, now, self.quota, self.keep)
            old = self.entries.get(key)
            self.entries[key] = Entry(c, not domain, old.created if old else now, now, end)
            touched.add(key[0])
        self.entries = {k: e for k, e in self.entries.items() if k[0] not in touched or e.expires > now}

    def get(self, host, path, now, secure=True, http=True):
        selected = []
        host = host.lower().rstrip(".")
        for key, e in list(self.entries.items()):
            d, p, name = key
            if not match_domain(host, d) or not match_path(path or "/", p):
                continue
            if e.expires < now:
                del self.entries[key]
                continue
            if (e.host_only and d != host) or (e.cookie.secure and not secure) or (e.cookie.http_only and not http):
                continue
            e.access = now
            selected.append((-len(p.encode()), e.created, name + "=" + e.cookie.value))
        return "; ".join(row[2] for row in sorted(selected, key=lambda row: row[:2]))


def check_cookies(src):
    for b in range(256):
        ok = any(a <= b <= z for a, z in ((33, 33), (35, 43), (45, 58), (60, 91), (93, 126)))
        assert cookie_value(chr(b)) == ok
    assert all(parse_cookie(s) is None for s in ("", "=1", "x", "x y=2", 'x="', "x=a,b", "x=a\\b"))
    assert parse_cookie(' k = "a=b"; sEcUrE; HTTPONLY; Domain=.A.B; Path=x; SameSite=Lax', "/a/b") == (
        Cookie("k", '"a=b"', domain="a.b", path="/a", secure=True, http_only=True))
    assert parse_cookie("k=; Path=/a; Path=/b; MAX-AGE=7; max-age=3; Max-Age=").age == 3
    assert parse_cookie("k=v; Expires=01 Jan 1970 00:00:00; Expires=bad").expires == EPOCH
    for value, age, date, path, secure, only in product(
            ("", "1", '"a=b"'), (None, -1, 0, 60), (None, EPOCH), ("/", "/x"), (True, False), (True, False)):
        c = Cookie("x", value, age, date, "a.b", path, secure, only)
        assert parse_cookie(set_cookie(c)) == c
    assert valid_domain("a"*63+".x") and not valid_domain("a"*64+".x")
    assert all(not valid_domain(s) for s in ("a..b", "-a", "a-", "a_b", "a.", ("a"*63+".")*4+"a"))
    for host, dom, result in (("a.Example", "EXAMPLE", True), ("notexample", "example", False),
                              ("127.0.0.1", "0.0.1", False), ("127.0.0.1", "127.0.0.1", True),
                              ("[::1]", "[::1]", True), ("a.example", "x.example", False)):
        assert match_domain(host, dom) == result
    for req, expected in (("", "/"), ("a/b", "/"), ("/a", "/"), ("//", "/"), ("/x/y", "/x"), ("/x/", "/x")):
        assert default_path(req) == expected
    paths = ["/" + "".join(p) for n in range(5) for p in product("/aB", repeat=n)]
    for req, p in product(paths, repeat=2):
        assert match_path(req, p) == (req == p or req.startswith(p if p.endswith("/") else p + "/"))
    for age, date in product((-(1 << 63), -1, 0, 1, LIMIT, LIMIT+1, (1 << 63)-1),
                             (None, PAST, EPOCH, END)):
        assert expiry(Cookie("x", "", age, date), EPOCH) == (
            True, PAST if age <= 0 else END if age > LIMIT else EPOCH + timedelta(seconds=age))
    assert expiry(Cookie("x", ""), EPOCH) == (False, END)
    assert expiry(Cookie("x", "", expires=PAST), EPOCH) == (True, PAST)

    age_line = "cookie._maxAge = Int64.tryParse(attributeValue)"
    src.finding(JAR, age_line, parse_cookie("a=1; Max-Age=5; Max-Age=bad").age is None,
                "An invalid later Max-Age erases a valid earlier Max-Age=5.")
    src.finding(JAR, age_line, parse_cookie("a=1; Max-Age=0x10").age == 16,
                "Int64 literal parsing admits non-decimal Max-Age=0x10 as 16 seconds.")
    overflow = parse_cookie("a=1; Max-Age=-9223372036854775809")
    src.finding(JAR, age_line, expiry(overflow, EPOCH) == (False, END),
                "A negative decimal below Int64.Min becomes a session cookie instead of a deletion.")
    src.finding(JAR, "if (deltaSeconds > maxAgeSeconds)", expiry(Cookie("k","",LIMIT+1), EPOCH)[1]
                > EPOCH + timedelta(seconds=LIMIT+1),
                "The 100-year clamp maps even a representable 3153600001 seconds from 1970 to year 9999.")
    src.finding(JAR, "if (!isCookieValueValid(value))", parse_cookie("a=two words") is None,
                "The receive path applies the stricter generation grammar and drops internal spaces allowed by RFC 6265 section 5.2.")
    assert "_path = checkAndDecode(VALID_PATH, _rawPath)" in src["url.cj"]
    raw = "/a%2Fb"
    src.finding(JAR, "let path = url.path", default_path(unquote(raw)) != default_path(raw),
                "computeDefaultPath treats %2F as a separator. /a%2Fb defaults to /a instead of /.")
    src.finding(JAR, "var path = url.path", match_path(unquote(raw), "/a") and not match_path(raw, "/a"),
                "Lookup matches Path=/a against /a%2Fb after URL decoding.")
    print(f"[PASS] Cookie grammar, Set-Cookie roundtrips, expiry precedence, {len(paths)**2} path pairs")


def check_jar(src):
    limits = tuple(int(re.search(rf"const {key} = (\d+)", src[JAR])[1])
                   for key in ("MAXCOOKIECOUNT", "MAXDOMAINCOOKIECOUNT", "MAX_COUNT_AFTER_REMOVE"))
    cap, quota, keep = limits
    assert (cap, quota, keep) == (3000, 50, 2000)
    now = EPOCH
    later = now + timedelta(seconds=1)
    jar = Jar(limits)
    jar.store([parse_cookie(s) for s in ("a=1; Path=/", "b=2; Domain=.example; Path=/x; Secure; HttpOnly",
               "c=3; Domain=else", "d=4; Domain=com")], "A.Example", "/x/y", now, suffixes=("com",))
    assert jar.get("a.example", "/x/1", later) == "b=2; a=1"
    assert jar.get("z.a.example", "/x/1", later) == "b=2"
    assert jar.get("a.example", "/x", later, secure=False) == "a=1"
    assert jar.get("a.example", "/x", later, http=False) == "a=1"
    jar.store([Cookie("a", "5", path="/"), Cookie("a", "6", path="/x")], "a.example", "/", later)
    assert jar.entries["a.example", "/", "a"].created == now
    assert jar.get("a.example", "/x", later) == "b=2; a=6; a=5"
    jar.store([Cookie("a", "gone", 0, END, path="/x")], "a.example", "/", later)
    assert jar.get("a.example", "/x", later) == "b=2; a=5"
    jar.store([Cookie("d", "1", domain="127.0.0.1"), Cookie("h", "1")], "127.0.0.1", "/", now)
    assert jar.get("127.0.0.1", "/", now) == "h=1"
    jar.store([Cookie("s", "1", age=1)], "a.b", "/", now)
    src.finding(JAR, "if (entry.expiryTime < timeNow)", jar.get("a.b", "/", later) == "s=1"
                and ("a.b", "/", "s") not in evict(jar.entries, later, quota, keep),
                "Lookup retains a cookie at expiry equality while both eviction sweeps discard it.")
    assert jar.get("a.b", "/", later + timedelta(seconds=1)) == ""
    src.finding(JAR, "if (let Some(pathCookieMap) <- cookieEntries.get(domain)) {"+ "\n                // path:",
                ("a.example", "/", "a") in jar.entries and ("A.Example", "/", "a") not in jar.entries,
                "removeCookies uses the original case. A.Example misses the canonical a.example bucket.")

    # Exercise production thresholds. Domain d0 exceeds its quota. The
    # remaining 2940 records span 98 domains without further quota pressure.
    full = {}
    for i in range(cap):
        d = 0 if i < 60 else 1 + (i-60) // 30
        key = (f"d{d}", "/", str(i))
        t = now + timedelta(seconds=i)
        full[key] = Entry(Cookie(str(i), "1"), True, t, t, END)
    sweep = now + timedelta(days=1)
    mixed = dict(full)
    mixed["d0", "/", "59"] = replace(full["d0", "/", "59"], expires=now)
    domain_only = evict(mixed, sweep, quota, cap)
    assert {int(k[2]) for k in domain_only if k[0] == "d0"} == set(range(9, 59))
    assert {int(k[2]) for k in evict(mixed, sweep, quota, keep)} == set(range(cap-keep, cap))
    jar.entries = full.copy()
    jar.store([Cookie("absent", "", 0)], "d0", "/", sweep)
    assert jar.entries == full
    jar.store([Cookie("0", "2")], "d0", "/", sweep)
    src.finding(JAR, "if (cookieEntry.expiryTime > now && cookieCount >= MAXCOOKIECOUNT)",
                len(jar.entries) == keep+1 and jar.entries["d0", "/", "0"].created != now,
                "At capacity a replacement evicts its old entry before copying creationTime, losing the original timestamp.")
    jar.entries = dict(list(full.items())[:-1])
    jar.store([Cookie("absent", "", 0), Cookie("new", "1")], "new.example", "/", sweep)
    src.finding(JAR, "nameCookieMap.add(cookieEntry.name, cookieEntry)", len(jar.entries) == keep+1,
                "A pending deletion marker counts toward the next capacity check. A batch with 2999 live entries and one new key drops 999 live cookies.")
    print(f"[PASS] Jar filtering, ordering, batch deletion, expired/domain/global LRU at {limits}")


def decode_part(text):
    # Percent runs must independently decode as UTF-8. A literal plus
    # separates runs and is folded before decoding, unlike %2B.
    if re.search(r"%(?![0-9A-Fa-f]{2})", text):
        raise ValueError("bad percent encoding")
    return re.sub(r"(?:%[0-9A-Fa-f]{2})+",
                  lambda m: bytes.fromhex(m[0].replace("%", "")).decode(),
                  text.replace("+", " "))


def check_form(src):
    util = src["url_util.cj"]
    safe = re.search(r'let UNRESERVED = .*strToCharSet\("([^"]+)"\)', util)[1].encode()
    digits = re.search(r'let HEX_BYTE_ARR = "(.*?)"', util)[1]
    limit = int(re.search(r"MAX_URL_FORM_ITEMS: Int64 = (\d+)", src["form.cj"])[1])
    assert limit == 4096

    def encode(text):
        return "".join(chr(b) if b in safe or bytes([b]).isalnum() else "+" if b == 32 else
                       "%" + digits[b >> 4] + digits[b & 15] for b in text.encode())

    def parse(query):
        form = {}
        count = 0
        for segment in query.split("&"):
            if not segment:
                continue
            key, _, value = segment.partition("=")
            if count >= limit:
                raise ValueError("form item limit")
            form.setdefault(decode_part(key), []).append(decode_part(value))
            count += 1
        return form

    def serialize(form):
        pairs = [(k, v) for k, vs in form.items() for v in vs]
        capacity = 2*len(pairs) + 3*sum(len(k.encode()) + len(v.encode()) for k, v in pairs)
        result = "&".join(encode(k) + "=" + encode(v) for k, v in pairs)
        assert len(result) <= capacity
        return result

    for ch in map(chr, range(128)):
        assert encode(ch) == quote_plus(ch) and decode_part(encode(ch)) == ch
    values = ("", "+", " ", "%2b", "&=", "a=b", "雪", "á🐍", "\0", "\r\n")
    for k, v, w in product(values, repeat=3):
        form = {k: [v, w], "other": [k]}
        assert parse(serialize(form)) == form
    assert parse("&&=x&bare&a=b=c&a=%2b+&雪=1&") == {
        "": ["x"], "bare": [""], "a": ["b=c", "+ "], "雪": ["1"]}
    assert all(rejected(parse, q) for q in ("x=%", "x=%A", "%g0=x", "x=%FF", "x=%C2+%80", "%ED%A0%80"))
    assert len(parse("k&" * limit)["k"]) == limit and rejected(parse, "k&" * (limit+1))
    # Mutating counts are checked against a flat list oracle. A set removes
    # every prior value for that key and consumes exactly one item.
    for ops in product(product(("add", "set", "remove"), ("", "k")), repeat=4):
        data, flat, count = {}, [], 0
        for index, (op, k) in enumerate(ops):
            v = str(index)
            if op != "add":
                count -= len(data.pop(k, []))
                flat = [p for p in flat if p[0] != k]
            if op != "remove":
                data.setdefault(k, []).append(v)
                count += 1
                flat.append((k, v))
            assert count == len(flat) and parse(serialize(data)) == data
            assert all(data.get(key, []) == [v for k, v in flat if k == key] for key in ("", "k"))
    print("[PASS] Form UTF-8/escape roundtrips, 1296 mutation traces and 4096-item limit")


def boundary_ok(s):
    return 1 <= len(s) <= 70 and all(c.isascii() and (c.isalnum() or c in "'()+_,-./:=?") for c in s)


class Reader:
    """MultipartReader over a fixed bytearray. Slices returned by readPayload
    alias the backing array until the caller consumes them, as in Array.slice.
    """
    def __init__(self, boundary, chunks, limit):
        self.mark = b"--" + boundary
        self.chunks = iter(chunks)
        self.buf = bytearray(65536)
        self.pos = self.end = 0
        self.limit = limit

    def refill(self):
        left = self.end - self.pos
        self.buf[:left] = self.buf[self.pos:self.end]
        chunk = next(self.chunks, b"")
        if not chunk:
            raise ValueError("unexpected end")
        assert left + len(chunk) <= len(self.buf)
        self.buf[left:left+len(chunk)] = chunk
        self.pos, self.end = 0, left + len(chunk)

    def line(self):
        pending = bytearray()
        while True:
            if self.end == self.pos:
                self.refill()
            lf = self.buf.find(b"\n", self.pos, self.end)
            if lf < 0:
                pending.extend(self.buf[self.pos:self.end])
                self.pos = self.end
                if len(pending) > self.limit:
                    raise ValueError("line too long")
            else:
                pending.extend(self.buf[self.pos:lf+1])
                self.pos = lf+1
                if pending.endswith(b"\r\n"):
                    return bytes(pending[:-2])
                raise ValueError("expected CRLF")  # model domain excludes bare LF

    def payload(self):
        result = bytearray()
        width = len(self.mark)
        while True:
            idx = self.buf.find(self.mark, self.pos, self.end)
            if idx < 0:
                cut = self.end - width - 2
                if cut > self.pos:
                    result.extend(self.buf[self.pos:cut])
                    self.pos = cut
                else:
                    self.refill()
                continue
            if idx - self.pos < 2:
                raise ValueError("missing payload terminator")
            view = memoryview(self.buf)[self.pos:idx-2]
            self.pos = idx
            if self.end < idx + width + 2:
                self.refill()
            self.pos += width + 2
            suffix = bytes(self.buf[self.pos-2:self.pos])
            if suffix not in (b"--", b"\r\n"):
                raise ValueError("bad boundary end")
            result.extend(view)
            return bytes(result), suffix == b"--"


def disposition(text):
    kind, *params = text.split(";")
    if kind.strip() != "form-data":
        raise ValueError("bad disposition")
    attrs = {}
    for item in params:
        key, eq, value = item.strip().partition("=")
        if not eq or len(value) < 2 or value[0] != '"' or value[-1] != '"':
            raise ValueError("bad parameter")
        if value[1:-1].strip(WSP):
            attrs[key.lower()] = value[1:-1].strip(WSP)
    return attrs


def multipart(boundary, chunks, limit):
    r = Reader(boundary, chunks, limit)
    if r.line() != r.mark:
        raise ValueError("invalid first delimiter")
    parts = []
    while True:
        headers = {}
        while line := r.line():
            key, value = field(line.decode())
            headers[key] = value
        attrs = disposition(headers.get("content-disposition", ""))
        if "filename" not in attrs:
            raise ValueError("missing filename")
        data, done = r.payload()
        parts.append((attrs["filename"], data))
        if done:
            return parts


def check_multipart(src):
    assert "const MAX_LINE_SIZE = 32 * 1024" in src["constants.cj"]
    limit = 32 * 1024
    assert all(boundary_ok(s) for s in ("a", "A"*70, "abc+_.-"))
    assert not any(map(boundary_ok, ("", "T"*71, "b ", "å", "x;", "a\nb")))
    boundary = b"Mix42"
    mark = b"--" + boundary

    def format_parts(parts):
        return b"".join(mark + b'\r\nContent-Disposition: form-data; name="k"; filename="' +
                        name.encode() + b'"\r\n\r\n' + data + b"\r\n" for name, data in parts) + mark + b"--\r\n"

    parts = [("a.txt", b"\0text\r\n--Mix4"), ("b.txt", b""), ("c.txt", b"end\r\n")]
    wire = format_parts(parts)
    parse = lambda chunks: multipart(boundary, chunks, limit)
    assert parse([wire]) == parts
    assert all(rejected(parse, [bad]) for bad in (b"", wire[1:], wire[:-5], wire.replace(b"filename", b"missing")))
    discrepancies = []
    for split in range(1, len(wire)):
        actual = parse([wire[:split], wire[split:]])
        if actual != parts:
            # A complete mark with a split ending takes the refill branch.
            assert wire[:split].endswith((mark, mark+b"-", mark+b"\r"))
            discrepancies.append(split)
    # A refill can overwrite an outstanding slice. Start a fresh payload
    # buffer to expose the alias even with a short, single-part record.
    data = b"hello\r\n" + mark
    reader = Reader(boundary, [data, b"--\r\n"], limit)
    reader.refill()
    src.finding(HANDLER, "let payload = buffer[curParse..curParse + index - 2]",
                reader.payload()[0] != b"hello" and bool(discrepancies),
                "A refill after a complete boundary overwrites the pending payload slice before it is returned.")
    reader = Reader(boundary, [data, b"-", b"-\r\n"], limit)
    reader.refill()
    _, stale_done = reader.payload()
    src.finding(HANDLER, "readMultipartEnd = checkBoundaryEnd(buffer[startBoundary.size]",
                stale_done and reader.pos > reader.end,
                "One short refill can leave only one suffix byte. checkBoundaryEnd then uses data outside curRead.")
    embedded = [("a", b"abc" + mark + b"--inside")]
    src.finding(HANDLER, "buffer[curParse..curRead].indexOf(startBoundary)",
                parse([format_parts(embedded)]) != embedded,
                "A mid-line boundary string ends a part even without preceding CRLF, truncating its payload.")
    reader = Reader(boundary, [b"a" * (limit+1) + b"\r\n"], limit)
    src.finding(HANDLER, "if (remainingData.size > MAX_LINE_SIZE)", len(reader.line()) > limit,
                "readLine skips its size check on the final chunk, so a 32769-byte line fits a single read.")
    media = 'multipart/form-data; boundary="Mix42"'
    src.finding(HANDLER, 'let boundary = v.split("=")[1]', not boundary_ok(media.split("=")[1]),
                "Splitting Content-Type at '=' rejects quoted boundaries, ignores the parameter name and assumes '=' exists.")
    src.finding("utils.cj", "case '\\'' | '(' | ')' | '+'", not boundary_ok("a b"),
                "checkBoundary rejects an internal space permitted by RFC 2046 section 5.1.1.")
    src.finding(HANDLER, 'let elements = v.split(";")',
                rejected(disposition, 'form-data; name="k"; filename="a;b.txt"'),
                "parseContentDisposition splits a quoted semicolon in filename=\"a;b.txt\".")
    src.finding(HANDLER, "header.set(key, value[1..value.size - 1])",
                disposition('form-data; name="k"; filename=" a.txt"')["filename"] != " a.txt",
                "Passing an unquoted value through HttpHeaders.set trims significant spaces inside the quotes.")
    src.finding(HANDLER, 'if (v.startsWith("multipart/form-data"))',
                not "Multipart/Form-Data".startswith("multipart/form-data"),
                "Content-Type dispatch rejects a mixed-case multipart media type and accepts prefix extensions.")
    print(f"[PASS] Multipart roundtrips at {len(wire)-1-len(discrepancies)} of {len(wire)-1} two-chunk splits,"
          f" {len(discrepancies)} mismatches covered by the slice finding")


def check_sources(root):
    src = Sources(root)
    for check in (check_headers, check_dates, check_cookies, check_jar, check_form, check_multipart):
        check(src)
    return src.count
