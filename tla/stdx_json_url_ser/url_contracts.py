"""RFC 3986 raw-path algorithms. Never interpret escaped dots as syntax."""
from collections import deque
from itertools import product
from ipaddress import IPv6Address
from string import ascii_letters, digits, hexdigits
from typing import NamedTuple
import re

UNRESERVED = ascii_letters + digits + "-._~"
SUB = "!$&'()*+,;="
COMPONENT = UNRESERVED + "!'()*"
RESERVED = "#$&+,/:;=?@"  # stdx COMPONENT_CHAR, not the RFC reserved set


def encode(text, component=True):
    safe = COMPONENT if component else COMPONENT + RESERVED
    return "".join(chr(b) if chr(b) in safe else f"%{b:02X}" for b in text.encode())


def decode(text, component=True):
    data = bytearray()
    pos = 0
    while pos < len(text):
        if text[pos] != "%":
            data.extend(text[pos].encode())
            pos += 1
        else:
            pair = text[pos+1:pos+3]
            if len(pair) != 2 or any(c not in hexdigits for c in pair):
                raise ValueError("percent escape")
            b = int(pair, 16)
            if not component and chr(b) in RESERVED:
                data.extend(text[pos:pos+3].encode())
            else:
                data.append(b)
            pos += 3
    return data.decode()


def normalize(raw):
    """Literal cursor implementation of url_util.cj:436-492, rules A-E."""
    pos, output = 0, []
    while pos < len(raw):
        start = pos
        if raw.startswith(("../", "./"), pos):
            pos = raw.index("/", pos) + 1
        elif raw.startswith("/./", pos):
            pos += 2
        elif raw[pos:] == "/.":
            output.append("/")
            pos += 2
        elif raw.startswith("/../", pos) or raw[pos:] == "/..":
            if output:
                output.pop()
            pos += 3
            if pos == len(raw):
                output.append("/")
        elif raw[pos:] in (".", ".."):
            pos = len(raw)
        else:
            end = raw.find("/", pos+1)
            pos = len(raw) if end < 0 else end
            output.append(raw[start:pos])
        if not start < pos <= len(raw):
            raise AssertionError((raw, start, pos))
    return "".join(output)


def paths(bound):
    yield ()
    slash = ("/a", "/b", "/", "/.", "/..")
    for n in range(bound):
        for first in ("a", "b", ".", "..") + slash:
            for rest in product(slash, repeat=n):
                yield (first,) + rest


def step(todo, out, mutation):
    t, rest = todo[0], todo[1:]
    if t in (".", ".."):
        if rest:
            bare = rest[0][1:]
            rest = ((bare,) if bare else ()) + rest[1:]
    elif t in ("/.", "/.."):
        if t == "/.." and mutation != "no pop":
            out = out[:-1]
        if not rest and mutation != "lost slash":
            out += ("/",)
    else:
        out += (t,)
    return rest, out


def bfs(bound, mutation=""):
    # Carry an independent cursor result as a ghost value. Coalescing two
    # histories must preserve it, including on the second pass.
    expected = {(p, (), (), False, 2*len(p)+1): normalize("".join(p)) for p in paths(bound)}
    queue = deque(expected)
    while queue:
        state = queue.popleft()
        todo, out, first, replay, fuel = state
        budget = len(todo) if replay else len(out) + 2*len(todo) + 1
        if budget > fuel or any(s in (".", "..", "/.", "/..") for s in out):
            raise AssertionError(state)
        if replay and out + todo != first:
            raise AssertionError("replay changed canonical tokens")
        if todo:
            todo, out = step(todo, out, mutation)
            nxt = (todo, out, first, replay, fuel-1)
        else:
            if "".join(out) != expected[state]:
                raise ValueError((out, expected[state]))
            if replay:
                continue
            nxt = (out, (), out, True, fuel-1)
        if nxt not in expected:
            expected[nxt] = expected[state]
            queue.append(nxt)
        elif expected[nxt] != expected[state]:
            raise ValueError((expected[nxt], expected[state]))
    return len(expected)


class URI(NamedTuple):
    scheme: str
    authority: str | None
    path: str
    query: str | None
    fragment: str | None

    def render(self):
        return ((self.scheme + ":" if self.scheme else "") +
                ("//" + self.authority if self.authority is not None else "") +
                self.path + ("?" + self.query if self.query is not None else "") +
                ("#" + self.fragment if self.fragment is not None else ""))


def validate(raw, extra):
    if any(c not in UNRESERVED + SUB + "%" + extra for c in raw):
        raise ValueError("invalid character")
    decode(raw)


def parse(text):
    """ASCII URI subset, UTF-8 escapes, reg-name and bracketed IPv6 hosts."""
    head, mark, frag = text.partition("#")
    head, qmark, query = head.partition("?")
    validate(frag, ":@/?")
    validate(query, ":@/?")
    scheme, authority = "", None
    if ":" in head.partition("/")[0]:
        scheme, _, head = head.partition(":")
        if not re.fullmatch("[a-zA-Z][a-zA-Z0-9+.-]*", scheme):
            raise ValueError("scheme")
        scheme = scheme.lower()
    if head.startswith("//"):
        authority, slash, tail = head[2:].partition("/")
        head = slash + tail
        user, _, hostport = authority.rpartition("@")
        validate(user, ":")
        if hostport.startswith("["):
            host, close, suffix = hostport[1:].partition("]")
            if not close or (suffix and not suffix.startswith(":")):
                raise ValueError("brackets")
            IPv6Address(host)
            port = suffix[1:]
        else:
            host, _, port = hostport.partition(":")
            validate(host, "")
        if not re.fullmatch("[0-9]*", port):
            raise ValueError("port")
    validate(head, ":@/")
    return URI(scheme, authority, head, query if qmark else None, frag if mark else None)


def resolve(base, ref, stdx=False):
    """Section 5.2. In stdx mode use mergePaths then toAbsolutePath."""
    if ref.scheme:
        if stdx and ref.path and not ref.path.startswith("/"):
            return ref  # opaque
        return ref._replace(path=normalize(ref.path))
    if ref.authority is not None and (not stdx or ref.authority):
        return ref._replace(scheme=base.scheme, path=normalize(ref.path))
    query = ref.query
    if not ref.path:
        path = base.path
        if query is None:
            query = base.query
    elif ref.path.startswith("/"):
        path = normalize(ref.path)
    else:
        directory = base.path[:base.path.rfind("/") + 1]
        if not stdx and base.authority is not None and not base.path:
            directory = "/"
        path = normalize(directory + ref.path)
    if stdx and path and not path.startswith("/"):
        path = "/" + path
    return URI(base.scheme, base.authority, path, query, ref.fragment)


def check_url(bound):
    count = bfs(bound)
    for mutant in ("no pop", "lost slash"):
        try:
            bfs(bound, mutant)
        except ValueError as err:
            print(f"[NEG] URL {mutant} rejected {err}")
        else:
            raise AssertionError(mutant)
    for mode in (True, False):
        for text in ("", "".join(map(chr, range(128))), "é中😀/%2f+?", "%", "\U0010ffff"):
            if decode(encode(text, mode), mode) != text:
                raise AssertionError(text)
    if decode("%2f%41+", False) != "%2fA+" or decode("%2f%41+") != "/A+":
        raise AssertionError("URL reserved handling")
    for bad in ("%", "%f", "%1x", "%gg", "%C0%80", "%F0%90", "%ED%A0%80",
                "1a:x", "a b", "//[::1", "//h:bad", "/p\\q", "#f#f"):
        try:
            parse(bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    for raw, want in [("/a/b/c/./../../g", "/a/g"), ("mid/content=5/../6", "mid/6"),
                      ("//a//b/../", "//a//"), ("/%2e/%2E%2e/%2f", "/%2e/%2E%2e/%2f")]:
        if normalize(raw) != want or normalize(want) != want:
            raise AssertionError(raw)
    if parse("HtTp://u:p@[::1]:80/a%2Fb?#") != URI("http", "u:p@[::1]:80", "/a%2Fb", "", ""):
        raise AssertionError("component split")

    base = parse("http://a/b/c/d;p?q")
    # RFC 3986 section 5.4 normal and abnormal examples, strict scheme case.
    cases = {
        "g:h": "g:h", "g": "/b/c/g", "./g": "/b/c/g", "g/": "/b/c/g/",
        "/g": "/g", "//g": "http://g", "?y": "/b/c/d;p?y", "g?y": "/b/c/g?y",
        "#s": "/b/c/d;p?q#s", "g#s": "/b/c/g#s", "g?y#s": "/b/c/g?y#s",
        ";x": "/b/c/;x", "g;x": "/b/c/g;x", "g;x?y#s": "/b/c/g;x?y#s",
        "": "/b/c/d;p?q", ".": "/b/c/", "./": "/b/c/", "..": "/b/",
        "../": "/b/", "../g": "/b/g", "../..": "/", "../../": "/", "../../g": "/g",
        "../../../g": "/g", "../../../../g": "/g", "/./g": "/g", "/../g": "/g",
        "g.": "/b/c/g.", ".g": "/b/c/.g", "g..": "/b/c/g..", "..g": "/b/c/..g",
        "./../g": "/b/g", "./g/.": "/b/c/g/", "g/./h": "/b/c/g/h", "g/../h": "/b/c/h",
        "g;x=1/./y": "/b/c/g;x=1/y", "g;x=1/../y": "/b/c/y",
        "g?y/./x": "/b/c/g?y/./x", "g?y/../x": "/b/c/g?y/../x",
        "g#s/./x": "/b/c/g#s/./x", "g#s/../x": "/b/c/g#s/../x", "http:g": "http:g",
        "?": "/b/c/d;p?", "#": "/b/c/d;p?q#", "%2e%2e/g": "/b/c/%2e%2e/g",
    }
    for raw, want in cases.items():
        if want.startswith("/"):
            want = "http://a" + want
        for source in (False, True):
            got = resolve(base, parse(raw), source).render()
            if got != want:
                raise AssertionError((raw, got, want))
    for base_text, raw, line in [("http://a", ".", 975), ("s://a/b", "///g", 929),
                                 ("http://a/", "x:a/../b", 923)]:
        base, ref = parse(base_text), parse(raw)
        got = resolve(base, ref, True).render()
        want = resolve(base, ref).render()
        if got != want:
            print(f"[FIND] src/stdx/encoding/url/url.cj:{line} {base_text} + {raw} "
                  f"resolves to {got}, RFC 3986 section 5.2 gives {want}.")
    print(f"[PASS] URL BFS {count} states, percent codec, parsing, {len(cases)} references")
    return count
