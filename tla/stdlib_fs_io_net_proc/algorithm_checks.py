"""Concrete refinements and source-linked counterexamples. No host FS/network/process fixtures."""
from itertools import product
from ipaddress import IPv4Address, IPv6Address, ip_network
import re


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def rejects(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(f"{fn.__name__} unexpectedly accepted {args}")


def root_len(path, win):
    if not win:
        return int(path.startswith("/"))
    s = path.replace("/", "\\")
    if re.match(r"[a-zA-Z]:", s):
        return 2 + (s[2:3] == "\\")
    if not s.startswith("\\\\"):
        return int(s.startswith("\\"))
    if s.startswith("\\\\\\"):
        run = len(s)-len(s.lstrip("\\"))
        if path[:run] == "/"*run:
            return 1
        start = run
    elif s[:8].upper() in ("\\\\?\\UNC\\", "\\\\.\\UNC\\"):
        start = 8
    elif s[:4] in ("\\\\?\\", "\\\\.\\"):
        end = s.find("\\", 4)
        return len(s) if end < 0 else end+1
    else:
        # countSeparator folds adjacent separators after the server.
        cuts = [m.start()+2 for m in re.finditer(r"\\+", s[2:])]
        return cuts[1]+1 if len(cuts) >= 2 else len(s)
    # countUncRootSegments skips redundant separators and embedded devices.
    start = len(s)-len(s[start:].lstrip("\\"))
    needed = 2
    if s[start:start+2] in ("?\\", ".\\"):
        if s[start+2:start+6].upper() == "UNC\\":
            start += 6
        else:
            start += 2
            needed = 1
    fields = list(re.finditer(r"[^\\]+", s[start:]))
    return len(s) if len(fields) < needed else min(len(s), start+fields[needed-1].end()+1)


def normalize(path, win):
    sep = "\\" if win else "/"
    n = root_len(path, win)
    s = path.replace("/", sep)
    stack = []
    for token in s[n:].split(sep):
        if token in ("", "."):
            continue
        if token == "..":
            if stack and stack[-1] != "..":
                stack.pop()
                continue
            if not stack and s[:n].endswith(sep):
                continue
        stack.append(token)
    out = s[:n]+sep.join(stack) or "."
    if win:
        if "\\??\\" in out:
            raise ValueError("special prefix")
        colon = s.find(":")
        middle = colon > 1 and "\\" in s[:colon]
        if (n == 0 and re.match(r"[a-zA-Z]:", out)) or (middle and out.find(":") == 1):
            out = ".\\"+out
    return out


def join(left, right, win):
    if not left or "\0" in left+right:
        raise ValueError("invalid path")
    slash = "/\\" if win else "/"
    if right and (right[0] in slash or (win and re.match(r"[A-Za-z]:[/\\]", right))):
        raise ValueError("absolute child")
    result = left+("" if left[-1] in slash else slash[-1])+right
    if win and "\\??\\" in result.replace("/", "\\"):
        raise ValueError("special prefix")
    return result


def parts(path, win):
    n = root_len(path, win)
    slash = "/\\" if win else "/"
    tail = path[n:].rstrip(slash)
    cut = max(tail.rfind(s) for s in slash)+1
    name = tail[cut:]
    stem, dot, ext = name.rpartition(".")
    return path[:n]+tail[:cut].rstrip(slash), name, stem if dot else name, ext if dot else ""


def canonical(path, links, existing, recursive=True):
    """Finite POSIX realpath oracle. Resolve links before consuming the next '..'."""
    if not recursive:
        if path not in links:
            raise ValueError("not a symlink")
        return links[path]
    pending, done, visited = path.split("/"), [], set()
    while pending:
        part = pending.pop(0)
        if part in ("", "."):
            continue
        if part == "..":
            done = done[:-1]
            continue
        key = "/" + "/".join(done+[part])
        if key in links:
            state = key, tuple(pending)
            if state in visited or len(visited) >= 40:
                raise ValueError("unresolvable link")
            visited.add(state)
            target = links[key]
            if target.startswith("/"):
                done.clear()
            pending = target.split("/")+pending
        elif key in existing:
            done.append(part)
        else:
            raise ValueError("missing")
    return "/"+"/".join(done)


def windows_header(raw, native):
    if raw.startswith("\\\\?\\"):
        return native
    if raw.startswith("\\\\.\\"):
        return native[:2]+"."+native[3:]
    return native[4:]


def filesystem(files, finding):
    roots = [(False, "", ""), (False, "/", "/"), (True, "", ""),
             (True, "C:", "C:"), (True, "C:/", "C:\\"), (True, "/", "\\"),
             (True, "///", "\\"), (True, "//host//share/", "\\\\host\\\\share\\"),
             (True, "//?/UNC//h/s/", "\\\\?\\UNC\\\\h\\s\\"),
             (True, "//./C:/", "\\\\.\\C:\\"), (True, "\\///h/s/", "\\\\\\\\h\\s\\")]
    count = 0
    for win, prefix, root in roots:
        for items in product(("", ".", "..", "a", "é.b"), repeat=4):
            tail = "/".join(items).lstrip("/")
            path = prefix+tail
            out = normalize(path, win)
            require(normalize(out, win) == out and out[:root_len(out, win)] == root, (path, out))
            require(parts(out, win)[0].startswith(root), (path, "parent"))
            count += 1
    for win, raw, expected in [
        (False, "../../a/../b", "../../b"), (False, "/../../x", "/x"),
        (False, "x\\y/..", "."), (True, "D:../a/..", "D:.."),
        (True, "a/../C:/x", ".\\C:\\x"), (True, "//h/s/../x", "\\\\h\\s\\x"),
        (True, "//?/UNC/h/s/../../x", "\\\\?\\UNC\\h\\s\\x"),
    ]:
        require(normalize(raw, win) == expected, raw)
    for win in (False, True):
        sep = "\\" if win else "/"
        for name, stem, ext in ((".env", "", "env"), ("a.b.c", "a.b", "c"),
                                ("z.", "z", ""), ("plain", "plain", "")):
            joined = join("base", name, win)
            require(joined == "base"+sep+name, joined)
            require(parts(joined+"//", win) == ("base", name, stem, ext), joined)
        require(join("a", "", win) == "a"+sep and join("a/", "", win) == "a/", "join")
        rejects(join, "base", "/abs", win)
        rejects(join, "base", "a\0", win)
    rejects(join, "base", "C:/x", True)
    rejects(normalize, "a/??/b", True)
    links = {"/a/l": "../r/t", "/r/t": "/d/k", "/broken": "/none", "/loop": "/loop"}
    real = {"/a", "/r", "/d", "/d/k", "/d/f"}
    require(canonical("/a/l", links, real, False) == "../r/t", "readlink")
    require(canonical("/a/l/../f", links, real) == "/d/f", "realpath order")
    for path in ("/broken", "/loop", "/missing"):
        rejects(canonical, path, links, real)
    require(windows_header("C:\\a", "\\\\?\\C:\\a") == "C:\\a", "DOS")
    # Derive the mode flags from the actual Cangjie match, checking both variants.
    flags = re.findall(r"case (?:OpenMode\.)?(\w+)\s+=> \((true|false), (true|false), (true|false), (\w+)\)",
                       files["fs/file.cj"])
    expected = {"Read": (1, 0, 1, "READ_ONLY"), "Write": (0, 1, 1, "WRITE_ONLY"),
                "Append": (0, 1, 0, "APPEND"), "ReadWrite": (1, 1, 1, "READ_WRITE")}
    require({m: (r=="true", w=="true", s=="true", k) for m,r,w,s,k in flags} == expected
            and all((r=="true", w=="true", s=="true", k) == expected[m] for m,r,w,s,k in flags),
            "openFile mode flags changed")
    require("case Write | ReadWrite => ()" in files["fs/file.cj"], "truncate guard")
    for pos, size, delta in product(range(5), range(5), range(-5, 6)):
        for base in (0, pos, size):
            result = base+delta
            if result >= 0:
                require(result-delta == base, "seek origin")
    print(f"[OK] {count} lexical path cases, join/parent/extension, symlinks and file modes")

    raw = r"\a\..\:x"
    first = normalize(raw, True)
    second = normalize(first, True)
    if first != second and not root_len(first, True):
        finding("fs/path.cj", 'return Path(".\\\\' + '$' + '{newPathString}")',
                f"Windows lexical input {raw!r} loses its root and is not idempotent ({first!r} then {second!r})",
                last=True)
    raw = r"\\host\share\f"
    result = windows_header(raw, "\\\\?\\UNC"+raw[1:])
    if not root_len(result, True):
        finding("fs/utils.cj", "return String.fromUtf8(canonicalPath[4..])",
                f"ordinary UNC canonicalization returns relative {result!r} for {raw!r}")
    raw = "D:log"
    absolute = join(r"C:\work", raw[2:], True)
    if absolute[:2] != raw[:2]:
        finding("fs/utils.cj", "return canonicalize(Path(CURRENT_PATH_STRING)).join(raw[2..])",
                f"toAbsolutePath drops drive D: from D:log with cwd C:\\work, yielding {absolute!r}")


def concrete_checks(files):
    def finding(file, fragment, detail, *, last=False):
        lines = [i for i, line in enumerate(files[file].splitlines(), 1) if fragment in line]
        if lines:
            print(f"[FIND] stdlib/libs/std/{file}:{lines[-1 if last else 0]} {detail}")
        else:
            print(f"[SKIP] {file} source changed, witness does not apply to this revision")

    filesystem(files, finding)


def streams(files, finding):
    # Simulate each byte split of a UTF-8 sequence. A short source read can
    # require several compactions before Rune.fromUtf8 consumes the word.
    for rune in ("a", "ñ", "水", "🌊"):
        data = rune.encode()
        for cap in range(4, 9):
            for split in range(1, len(data)+1):
                cur, avail = cap-split, split
                buf = bytearray(cap)
                buf[cur:] = data[:split]
                while avail < len(data):
                    buf[:avail] = buf[cur:cur+avail]
                    cur = 0
                    buf[avail] = data[avail]
                    avail += 1
                    require(cur+avail <= cap, "StringReader refill capacity")
                require(buf[cur:cur+avail].decode() == rune, "StringReader split rune")
                cur, avail = cur+len(data), avail-len(data)
                require(cur <= cap and avail == 0, "StringReader consume")
    # StringWriter.writeln fast path and fallback to write + writeln.
    for cap, used, n in product(range(1, 8), range(8), range(10)):
        if used > cap:
            continue
        pending, sent, data = b"a"*used, b"", b"b"*n
        if n < cap-used:
            pending += data+b"\n"
        else:
            if n >= cap or n > cap-used:
                sent, pending = pending, b""
            if n >= cap:
                sent += data
            else:
                pending += data
            if len(pending) == cap:
                sent, pending = sent+pending, b""
            pending += b"\n"
        require(len(pending) <= cap and sent+pending == b"a"*used+data+b"\n", "StringWriter")
    # ChainedInputStream advances only after EOF, releasing each slot once.
    for sizes in product(range(4), repeat=3):
        for request in range(1, 5):
            chain = [bytes([i])*n for i,n in enumerate(sizes)]
            expected = b"".join(chain)
            index = 0
            output = b""
            while index < len(chain):
                part = chain[index][:request]
                if part:
                    chain[index] = chain[index][len(part):]
                    output += part
                else:
                    chain[index] = None
                    index += 1
                require(output+b"".join(chain[index:]) == expected and
                        all(x is None for x in chain[:index]), "ChainedInputStream")
            require(output == expected, "chained EOF")
    print("[OK] UTF-8 split reads, StringWriter capacity and chained stream conservation")
    # ByteBuffer(capacity=4), seek(Begin(3)), write([]).
    start, avail, count = 3, -3, 0
    after = start+max(0, avail)+count
    if after != start+avail and "if (copyLen == 0)" in files["core/array.cj"]:
        finding("io/byte_buffer.cj", "_length = length + count",
                f"zero-byte write after seek(Begin(3)) on an empty buffer extends EOF from 0 to {after}")
    # These are rejected targets. Intermediate checked arithmetic overflows
    # before a stream can reject an invalid negative destination.
    if -(1 << 63)-1 < -(1 << 63):
        finding("io/buffered_input_stream.cj", "offset - unreadLength()",
                "Current(Int64.Min) with one unread byte underflows during seek compensation")


def parse4(text):
    parts = text.split(".")
    if len(parts) != 4 or not 7 <= len(text) <= 15:
        raise ValueError(text)
    result = 0
    for part in parts:
        if not re.fullmatch("0|[1-9][0-9]{0,2}", part) or int(part) > 255:
            raise ValueError(text)
        result = result << 8 | int(part)
    return result.to_bytes(4, "big")


def parse6(text):
    if len(text) < 2:
        raise ValueError(text)
    s, mark, zone = text.partition("%")
    scope = None
    if mark:
        if not re.fullmatch("[0-9]+", zone) or int(zone) >= 1 << 32:
            raise ValueError(text)
        scope = int(zone)
    gap = None
    if len(s) >= 2 and s.startswith(":"):
        if s[1] != ":":
            raise ValueError(text)
        s, gap = s[2:], 0
        if not s:
            return bytes(16), scope
    ip = bytearray()
    pos = 0
    while len(ip) < 16:
        if pos == len(s):
            raise ValueError(text)
        begin = pos
        while pos < len(s) and s[pos] in "0123456789abcdefABCDEF":
            pos += 1
        if pos-begin > 4:
            raise ValueError(text)
        if pos == begin:
            if s[pos] != ":" or gap is not None:
                raise ValueError(text)
            gap, pos = len(ip), pos+1
            if pos == len(s):
                break
            continue
        ip.extend(int(s[begin:pos], 16).to_bytes(2, "big"))
        if pos == len(s) or len(ip) == 16:
            break
        if s[pos] == ".":
            if (gap is None and len(ip) != 14) or len(ip) > 14:
                raise ValueError(text)
            ip[-2:] = parse4(s[begin:])
            pos = len(s)
            break
        if s[pos] != ":":
            raise ValueError(text)
        pos += 1
    if pos != len(s) or (len(ip) < 16) != (gap is not None):
        raise ValueError(text)
    if gap is not None:
        ip[gap:gap] = bytes(16-len(ip))
    return bytes(ip), scope


def format4(octets):
    return ".".join(str(v) for v in octets)


def format6(ip, scope):
    words = [int.from_bytes(ip[i:i+2], "big") for i in range(0, 16, 2)]
    start = best = run = 0
    for index, word in enumerate(words):
        run = run+1 if word == 0 else 0
        if run > best:
            start, best = index+1-run, run
    fields = [format(n, "x") for n in words]
    if start == 0 and best == 5 and words[5] == 65535:
        s = "::ffff:"+format4(ip[12:])
    elif best > 1:
        s = ":".join(fields[:start])+"::"+":".join(fields[start+best:])
    else:
        s = ":".join(fields)
    return s if scope is None else s+"%"+str(scope)


def try_prefix(text):
    raw, mark, tail = text.partition("/")
    if not mark or not re.fullmatch("[0-9]+", tail) or int(tail) > 255:
        return None
    try:
        addr = parse6(raw)[0] if ":" in raw else parse4(raw)
    except ValueError:
        return None
    n = int(tail)
    width = len(addr)*8
    if n > width:
        raise ValueError("IllegalArgumentException" if width == 32 else "IllegalFormatException")
    value = int.from_bytes(addr, "big")
    host = ((1 << width)-1) >> n
    return value & ~host, value | host


def addresses(files, finding):
    for x in range(256):
        ip = bytes([x, 255-x, 0, 10])
        require(format4(ip) == str(IPv4Address(ip)) and parse4(format4(ip)) == ip, ip)
    for bad in ("01.0.0.1", "256.1.1.1", "1..2.3", "1.2.3", "0.0.0.1.", "1.2.3.4a"):
        rejects(parse4, bad)
    for bad in (":", "1:", ":::", "1::2::3", "1:2:3:4:5:6:7:8::", "12345::",
                "1:2:3:4:5:6:7:8:9", "::%4294967296", "::ffff:01.2.3.4", "1:2:1.2.3.4"):
        rejects(parse6, bad)
    # All zero-run patterns, including ties, both ends, and singleton zeros.
    for mask in range(256):
        raw = b"".join((b"\0\0" if mask >> i & 1 else (257*i+1).to_bytes(2, "big"))
                       for i in range(8))
        for scope in (None, 0, 4294967295):
            s = format6(raw, scope)
            expected = str(IPv6Address(raw))+("" if scope is None else "%"+str(scope))
            require(s == expected and len(s) <= (39 if scope is None else 50), s)
            require(parse6(s) == (raw, scope), s)
    for s in ("::ffff:192.0.2.7", "::ffff:0.0.0.0%9", "1:2:3:4:5:6:1.2.3.4", "FE80::1%42"):
        raw, scope = parse6(s)
        require(raw == IPv6Address(s.partition("%")[0]).packed, s)
        require(parse6(format6(raw, scope)) == (raw, scope), s)
    for base, width in (("192.0.2.129", 32), ("fcde:1::9", 128)):
        for n in range(width+1):
            cidr = base+"/"+str(n)
            ref = ip_network(cidr, strict=False)
            require(try_prefix(cidr) == (int(ref.network_address), int(ref.broadcast_address)), cidr)
        bad = base+"/"+str(width+1)
        try:
            try_prefix(bad)
        except ValueError as exc:
            if f"if (prefixLength > {width})" in files["net/ip_prefix.cj"]:
                finding("net/ip_prefix.cj", f"throw {exc}(", f"IPPrefix.tryParse({bad!r}) throws {exc} instead of returning None",
                        last=(width == 128))
    for bad in ("0/1", "::", "::/256", "1.1.1.1//", "1.1.1.1/"):
        require(try_prefix(bad) is None, bad)
    if parse6(":%1") == (bytes(16), 1):
        finding("net/ip_addess.cj", "ellipsis = i", "parseIPv6 accepts a single colon before scope (:%1 becomes ::%1)")
    if "case Big => this" in files["net/ipv6_address.cj"]:
        pair = (0x1234).to_bytes(2, "little")
        if int.from_bytes(pair, "big") != 0x1234:
            finding("net/ipv6_address.cj", "addr16[i].writeLittleEndian",
                    "on big-endian hosts the eight-UInt16 constructor stores 0x1234 as network word 0x3412")
    print("[OK] IPv4 and IPv6 canonical parsing, mapped tails, scopes and all CIDR lengths")
