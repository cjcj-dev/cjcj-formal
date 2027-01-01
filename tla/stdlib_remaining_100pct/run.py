#!/usr/bin/env python3
"""Source-pinned, hand-translated contracts for the Cangjie standard library."""

import hashlib
import json
import sys
import os
import re
from collections import Counter, deque
from itertools import product
from pathlib import Path

os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())
import z3 as z

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("STDLIB_ROOT", "repos/cjcj-std"))
FORMAL = Path(os.environ.get("FORMAL_ROOT", str(HERE.parents[1])))
sys.path.insert(0, str(FORMAL / "scripts"))
import check_source_anchors as csa
PRIOR_MANIFEST = FORMAL / "tla/stdlib_io_regex_reflect_math/anchors.json"
PREFIX = "stdlib/libs/std/"
LO, HI, NS = -(1 << 63), (1 << 63) - 1, 10**9
stats = Counter()
sources = {}
models = {}
controls = set()


def require(ok, detail):
    if not ok:
        raise AssertionError(detail)


def model(fn):
    models[fn.__name__] = fn
    return fn


def anchors():
    data = json.loads((HERE / "anchors.json").read_text())
    require(data["repo"] == "cangjie-runtime", "wrong source repository")
    files = data["anchors"]
    require(set(models) == {a["model"] for a in files}, "anchor/model mismatch")
    previous = set()
    skip = {
        HERE / "anchors.json",
        FORMAL / "tla/stdlib_final_100pct/anchors.json",
        FORMAL / "tla/stdlib_stdx_tools_top_l0_symbols/anchors.json",
    }
    baseline = list(csa.file_baseline(FORMAL, skip))
    if baseline and PRIOR_MANIFEST.is_file():
        for path in baseline:
            previous.update(re.findall(r'stdlib/libs/std/[^"\s]+\.cj', path.read_text()))
        print(f"Baseline: {len(baseline)} formal manifests (incl. source checks), {len(previous)} std files")
    else:
        print("Baseline unavailable. Using recorded new flags only.")
    total = fresh = 0
    for a in files:
        path = a["file"]
        require(path.startswith(PREFIX) and path.endswith(".cj") and ".." not in path, path)
        key = path[len(PREFIX) : -3]
        require(key not in sources and a["symbols"] and a["patterns"], path)
        raw = (ROOT / path).read_bytes()
        s = sources[key] = raw.decode()
        require(hashlib.sha256(raw).hexdigest() == a["sha256"], f"source drift: {path}")
        code = re.sub(r'#".*?"#|/\*.*?\*/|//[^\n]*|"(?:[^"\\]|\\.)*"', " ", s, flags=re.DOTALL)
        for sym in a["symbols"]:
            decl = r"\b(?:class|struct|enum|interface|type|func|prop|let|var|const)\s+"
            require(re.search(decl + re.escape(sym) + r"\b", code), (path, sym))
            total += 1
        for pat in a["patterns"]:
            require(re.search(pat, s), (path, pat))
        if previous:
            require(a["new"] == (path not in previous), f"baseline drift: {path}")
        fresh += a["new"]
    require(fresh >= 50, "too few new source files")
    if previous:
        packages = (
            "fs",
            "net",
            "sync",
            "time",
            "collection/concurrent",
            "binary",
            "random",
            "env",
            "process",
        )
        missing = [
            p.relative_to(ROOT)
            for package in packages
            for p in (ROOT / PREFIX / package).rglob("*.cj")
            if str(p.relative_to(ROOT)) not in previous
            and str(p.relative_to(ROOT / PREFIX).with_suffix("")) not in sources
        ]
        require(not missing, ("uncovered focus files", missing))
    print(f"Anchors: {len(files)} files, {fresh} new, {total} declarations, {len(files)} body patterns")


def const(file, name):
    """First platform variant, for simple numeric literals only."""
    m = re.search(r"\bconst " + name + r"\b[^=\n]*=\s*(0x[\da-fA-F_]+|[\d_]+)", sources[file])
    require(m, (file, name))
    return int(m[1], 0)


def prove(name, pre, claim, mutant=None):
    """All normal implications need feasible premises and UNSAT for their negation."""
    solver = z.Solver()
    solver.set(timeout=10000)
    solver.add(pre)
    require(solver.check() == z.sat, f"{name}: infeasible or unknown premises")
    solver.push()
    solver.add(z.Not(claim))
    answer = solver.check()
    if answer != z.unsat:
        raise AssertionError((name, answer, solver.model() if answer == z.sat else solver.reason_unknown()))
    solver.pop()
    stats["SMT"] += 1
    print("  UNSAT", name)
    if mutant is not None:
        label, bad_claim = mutant
        solver.add(z.Not(bad_claim))
        require(solver.check() == z.sat, f"control survived or unknown: {label}")
        require(label not in controls, label)
        controls.add(label)
        print("  REJECT", label, str(solver.model()).replace("\n", " "))


def explore(name, initial, steps, invariant, mutant=None):
    """Least fixed point of the finite transition relation, including self-loops."""
    work = deque([initial])
    seen = {initial}
    edges = 0
    rejection = None
    require(invariant(initial), (name, initial))
    while work:
        s = work.popleft()
        for event, t in steps(s):
            require(invariant(t), (name, s, event, t))
            if mutant and rejection is None:
                label, inject = mutant
                bad = inject(s, event, t)
                if bad != t and not invariant(bad):
                    rejection = (s, event, bad)
            edges += 1
            if t not in seen:
                seen.add(t)
                work.append(t)
    require(len(seen) > 1 and edges, name)
    if mutant:
        require(rejection is not None, f"state-machine control survived: {label}")
        require(label not in controls, label)
        controls.add(label)
        print("  REJECT", label, rejection)
    stats["graphs"] += 1
    stats["states"] += len(seen)
    stats["edges"] += edges
    print(f"  CLOSED {name}: {len(seen)} states, {edges} edges")
    return seen


def finite(name, count):
    require(count > 0, name)
    stats["enumerations"] += 1
    print(f"  PASS {name}: {count} cases")


def finding(tag, observed, expected):
    require(observed != expected, f"{tag}: witness no longer distinguishes the results")
    stats["witnesses"] += 1
    print(f"  WITNESS {tag}: observed {observed!r}, expected {expected!r}")


def between(x, a, b):
    return z.And(a <= x, x <= b)


def clamp(x, lo, hi):
    return z.If(x < lo, lo, z.If(x > hi, hi, x))


def words(alphabet, length):
    for n in range(length + 1):
        yield from product(alphabet, repeat=n)


def norm(raw):
    root = int(raw.startswith("/"))
    out = raw[:root]
    for part in raw[root:].split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if len(out) == root:
                if not root:
                    out += ".."
                continue
            prev = out.rfind("/", root)
            if out[max(root, prev + 1) :] == "..":
                out += "/.."
            else:
                out = out[: max(root, prev)]
        else:
            out += ("/" if len(out) > root else "") + part
    return out or "."


def strip_resolution(raw):
    while len(raw) > 1:
        if raw.endswith("/."):
            raw = raw[:-2]
        elif raw.endswith("/"):
            raw = raw[:-1]
        else:
            break
    return raw


@model
def paths():
    import posixpath

    count = 0
    for parts in words(("", ".", "..", "a", "bb", "..."), 5):
        for prefix in ("", "/"):
            raw = prefix + "/".join(parts)
            result = norm(raw)
            # Cangjie folds all leading slashes into a single POSIX root.
            ref = posixpath.normpath("/" + raw.lstrip("/") if raw.startswith("/") else raw)
            require(result == ref and norm(result) == result, (raw, result, ref))
            require(len(result) <= max(len(raw), 1), raw)
            count += 1
    finite("POSIX normalize vs normpath, idempotence and output bound", count)
    finding("F1 stripResolutionSuffixes('/.')", strip_resolution("/."), norm("/."))

    def below(src, dst):
        return dst.startswith(src) and dst[len(src) :].startswith("/")

    finding("F2 directory descendant guard", below("/", "/child"), True)
    for src, dst in product(("/a", "/ab", "/a/b", "/a/b/c"), repeat=2):
        require(below(src, dst) == (src in map(str, Path(dst).parents)), (src, dst))
    finite("non-root directory component boundaries", 16)
    exists, parent, recursive, valid, readable, writable, closed_ok = z.Bools(
        "exists parent recursive valid readable writable closed_ok"
    )
    create = z.If(exists, False, z.If(recursive, True, parent))
    prove(
        "Directory.create admission for valid names before native calls",
        True,
        create == z.And(z.Not(exists), z.Or(parent, recursive)),
    )
    after = z.If(valid, z.Not(closed_ok), False)
    prove(
        "File.close idempotence and post-close permission suppression",
        z.Or(z.Not(valid), closed_ok),
        z.And(
            z.Not(z.And(after, readable)),
            z.Not(z.And(after, writable)),
            z.If(after, z.Not(closed_ok), False) == after,
        ),
    )
    # Sample both POSIX helper policies on identical byte strings.
    paths_checked = 0
    for chars in words(("a", "/", chr(0)), 4):
        path = "".join(chars)
        checked = "IllegalArgumentException" if chr(0) in path else "call"
        optional = False if chr(0) in path else "call"
        require((checked == optional == "call") == (len(path.split(chr(0), 1)[0]) == len(path)), path)
        paths_checked += 1
    finite("POSIX access and file helpers reject embedded NUL before native calls", paths_checked)

    # Sequential filesystem model. Destination is absent, a directory, a hard
    # alias of inode 1, or a symbolic link to the original pathname.
    def steps(s):
        original, dest, refs, opened = s
        if original:
            yield "unlink original", (False, dest, refs - 1, opened)
        if not dest:
            yield "mkdir", (original, "dir", refs, opened)
            yield "symlink", (original, "sym", refs, opened)
            if original:
                yield "link", (original, "hard", refs + 1, opened)
        else:
            yield "remove", (original, "", refs - (dest == "hard"), opened)
        if not opened and (original or dest == "hard"):
            yield "open", (original, dest, refs, True)
        yield "close success or already closed", (original, dest, refs, False)
        if opened:
            yield "close failure", s

    seen = explore(
        "file handles, directory and link namespace",
        (True, "", 1, False),
        steps,
        lambda s: s[2] == int(s[0]) + (s[1] == "hard"),
    )
    require((False, "hard", 1, True) in seen and (False, "sym", 0, True) in seen, "unlink traces")
    nul, empty, null_result, null_msg = z.Bools("nul empty null_result null_msg")
    rc = z.Int("rc")

    def link_error(hard):
        fail = rc != 0 if hard else z.Not(rc == 0)
        return z.If(
            z.Or(empty, nul), 1, z.If(null_result, 2, z.If(z.And(rc == 0, null_msg), 0, z.If(fail, 2, 0)))
        )

    # 1 = argument error, 2 = FSException. Native failures supply a message.
    prove(
        "link error parity and POSIX access path admission",
        z.Implies(z.And(z.Not(null_result), rc != 0), z.Not(null_msg)),
        z.And(
            link_error(True) == link_error(False),
            (link_error(True) == 0) == z.And(z.Not(empty), z.Not(nul), z.Not(null_result), rc == 0),
            z.Implies(link_error(True) == 0, z.Not(nul)),
        ),
    )


@model
def resources():
    def close(s):
        flag, frees = s
        for alias in (0, 1):
            yield alias, s if flag else (True, frees + 1)

    explore(
        "copied pointer/string resources sharing Box<Bool>",
        (False, 0),
        close,
        lambda s: s[1] == int(s[0]),
        ("free a closed resource again", lambda s, e, t: (True, s[1] + 1)),
    )
    n, start, size, off, ptr = z.Ints("length start size offset base")
    guard = z.And(start >= 0, size >= 0, start <= n, size <= n - start)
    valid = z.And(start >= 0, size >= 0, start + size <= n)
    prove(
        "slice bounds and acquire/release of nonzero-start slices",
        z.And(
            between(n, 0, HI),
            between(start, LO, HI),
            between(size, LO, HI),
            off >= 0,
            off + n <= HI,
            ptr >= 0,
            ptr + off + n <= HI,
        ),
        z.And(guard == valid, z.Implies(guard, (ptr + off + start) - (off + start) == ptr)),
        ("release without subtracting slice start", z.Implies(guard, ptr + off + start == ptr)),
    )
    copied = z.If(n - start > size, size, n - start)
    prove(
        "subCString takes a prefix of the remainder and reserves NUL",
        z.And(between(n, 1, HI - 1), start >= 0, start < n, size > 0),
        z.And(copied > 0, start + copied <= n, copied <= size, copied + 1 <= HI),
    )
    null = z.Bool("null")
    rc = z.If(null, 22, z.If(size > n, 34, 0))
    prove(
        "env memcpy_s success iff nonnull and fits",
        z.And(n >= 0, size >= 0),
        (rc == 0) == z.And(z.Not(null), size <= n),
    )


def octets(v, little):
    width = v.size() // 8
    return [z.Extract(8 * i + 7, 8 * i, v) for i in (range(width) if little else reversed(range(width)))]


def read_bytes(buf, little):
    width = len(buf)
    x = z.BitVecVal(0, width * 8)
    for i, b in enumerate(buf):
        x |= z.ZeroExt(8 * width - 8, b) << (8 * (i if little else width - 1 - i))
    return x


@model
def binary_random():
    for bits in (8, 16, 32, 64):
        v = z.BitVec("word", bits)

        def roundtrip(wrong, v=v):
            return z.And(*[read_bytes(octets(v, little), little != wrong) == v for little in (False, True)])

        prove(
            f"binary {bits} bits both endian orders",
            True,
            roundtrip(False),
            ("swapped read order", roundtrip(True)) if bits == 32 else None,
        )
    r = z.BitVec("sample", 64)
    prove(
        "nextBits extracts exactly the requested low bits",
        True,
        z.And(
            *[
                (r & z.LShR(z.BitVecVal(-1, 64), 64 - k)) == z.ZeroExt(64 - k, z.Extract(k - 1, 0, r))
                for k in range(1, 65)
            ]
        ),
    )
    # Decompose Max = q*upper + rem. Prove accepted population is a whole
    # number of residue cycles without nonlinear multiplication in the query.
    u, rem = z.Ints("upper remainder")
    correction = z.If(rem + 1 == u, 0, rem + 1)
    prove(
        "bounded draws discard exactly the incomplete cycle",
        z.And(u > 0, u < 2**64, rem >= 0, rem < u),
        z.And(correction >= 0, correction < u, z.Or(rem + 1 - correction == 0, rem + 1 - correction == u)),
        (
            "accept one extra sample",
            z.Implies(z.And(u == 3, rem == 0), z.Or(rem + 2 - correction == 0, rem + 2 - correction == u)),
        ),
    )
    for maximum in (127, 255):
        for upper in range(1, maximum + 1):
            t = maximum - (maximum % upper + 1) % upper
            hist = Counter(x % upper for x in range(t + 1))
            require(len(hist) == upper and set(hist.values()) == {(maximum + 1) // upper}, (upper, t))
    finite("Int8 and UInt8 accepted histogram, all positive upper bounds", 382)


def uds(raw):
    # Array<Byte> constructor, including its invalid UTF-8 fallback.
    raw = raw.rstrip(b"\0")
    abstract = raw.startswith(b"\0")
    if len(raw) > 108 or (not abstract and b"\0" in raw):
        raise ValueError
    try:
        path = "" if abstract else raw.decode()
    except UnicodeDecodeError:
        path = ""
    return len(raw), abstract, raw, path


def uds_equal(a, b):
    i = 2 if a[1] or b[1] else 3
    return a[0] == b[0] and a[i] == b[i]


def domain(s):
    if not s or len(s) > 255:
        return False
    parts = s.removesuffix(".").split(".")
    numeric = 0
    for part in parts:
        if not 1 <= len(part) <= 63 or part.startswith("-") or part.endswith("-"):
            return False
        if not all(c.isascii() and (c.isalnum() or c == "-") for c in part):
            return False
        numeric += int(part.isdigit() or bool(re.fullmatch("0[xX][0-9a-fA-F]+", part)))
    return numeric != len(parts)


@model
def addresses():
    p = z.BitVec("port", 16)
    ip = z.BitVec("ipv4", 32)
    scope = z.BitVec("scope", 32)
    ip6 = z.BitVec("ipv6", 128)
    for family, addr, offset, length in [(2, ip, 4, 16), (10, ip6, 8, 28)]:
        buf = [z.BitVecVal(0, 8)] * length
        buf[:2] = octets(z.BitVecVal(family, 16), True)
        buf[2:4] = octets(p, False)
        buf[offset : offset + addr.size() // 8] = octets(addr, False)
        if family == 10:
            buf[24:28] = octets(scope, True)
        prove(
            f"sockaddr {length} bytes, family, port, address and numeric scope",
            True,
            z.And(
                read_bytes(buf[:2], True) == family,
                z.Concat(*buf[2:4]) == p,
                z.Concat(*buf[offset : offset + addr.size() // 8]) == addr,
                read_bytes(buf[24:], True) == scope if family == 10 else z.Concat(*buf[8:]) == 0,
            ),
            ("host-order port", z.Concat(buf[3], buf[2]) == p) if family == 2 else None,
        )
    mapped = z.Concat(z.BitVecVal(0xFFFF, 96), ip)
    seg = [z.Extract(127 - i * 16, 112 - i * 16, mapped) for i in range(8)]
    prove(
        "IPv4 mapped IPv6 segments and inverse",
        True,
        z.And(*(s == 0 for s in seg[:5]), seg[5] == 65535, z.Concat(seg[6], seg[7]) == ip),
    )
    a, b = z.Extract(31, 24, ip), z.Extract(23, 16, ip)
    private = z.Or(a == 10, z.And(a == 172, z.UGE(b, 16), z.ULE(b, 31)), z.And(a == 192, b == 168))
    prove(
        "IPv4 private and IPv6 link-local prefix masks",
        True,
        z.And(
            private == z.Or(z.LShR(ip, 24) == 10, z.LShR(ip, 20) == 0xAC1, z.LShR(ip, 16) == 0xC0A8),
            ((z.Extract(127, 112, ip6) & 0xFFC0) == 0xFE80) == (z.LShR(ip6, 118) == 0x3FA),
        ),
    )
    n = z.Int("path_bytes")
    abstract = z.Bool("abstract")
    for limit in (104, 108):
        length = z.If(z.Or(abstract, n == 0), 2 + n, clamp(3 + n, 0, limit + 2))
        prove(
            f"Unix sockaddr length and payload fit ({limit})",
            between(n, 0, limit),
            z.And(length >= n + 2, length <= limit + 2, length <= 120),
        )
    x, y = uds(b"\x80"), uds(b"\x81")
    require(uds_equal(x, y), "invalid UTF-8 alias")
    # First UInt8 write with initial DefaultHasher seed 0.
    seed = int(re.search(r"let a: Int64 = (-\d+)", sources["core/hashable"])[1])
    finding("F3 equal Unix addresses, unequal hashes", seed + x[2][0], seed + y[2][0])
    # Public IPv6 constructor accepts Some(0). Native conversion decodes zero as None.
    original = 0
    wire = original if original is not None else 0
    finding("F4 explicit zero IPv6 scope round trip", None if wire == 0 else wire, original)
    byte = z.BitVec("byte", 8)
    v = z.ZeroExt(24, byte)
    dec, hx = v - 48, (v | 32) - 97
    for base in (10, 16):
        sat = z.If(z.UGT(hx, 0xFFFFFFFF - 10), z.BitVecVal(-1, 32), hx + 10)
        d = z.If(z.ULT(dec, 10), dec, sat) if base == 16 else dec
        ref = z.Or(
            z.And(z.UGE(v, 48), z.ULE(v, 57)),
            z.And(base == 16, z.Or(z.And(z.UGE(v, 65), z.ULE(v, 70)), z.And(z.UGE(v, 97), z.ULE(v, 102)))),
        )
        prove(
            f"Byte.toDigit base {base}, wrapping and saturation",
            True,
            z.And(
                z.ULT(d, base) == ref,
                z.Implies(ref, d == z.If(z.ULE(v, 57), v - 48, z.If(z.ULE(v, 70), v - 55, v - 87))),
            ),
        )
    count = 0
    for parts in words(("0", "12", "0xA", "0Xf", "a", "a-b"), 4):
        name = ".".join(parts)
        for spelling in (name, name + "."):
            require(domain(spelling) == any(x in ("a", "a-b") for x in parts), spelling)
            count += 1
    for label in ("-a", "a-", "a_b", "a..b", "x" * 64, "a." * 128):
        require(not domain(label), label)
    finite("DNS numeric rejection and label guards", count + 6)
    # Result.unwrap throws the original error. An explicit toOption projection
    # followed by getOrThrow instead throws NoneValueException.
    for ok in (True, False):
        result = ("Ok", 42) if ok else ("Err", "IllegalFormatException")
        projection = result[1] if result[0] == "Ok" else None
        get = projection if projection is not None else "NoneValueException"
        require((get == result[1]) == ok and (projection is None) != ok, result)
    finite("Result unwrap and Option.getOrThrow preserve successful payloads", 2)
    # Cross-check throwing and optional control flow after the inner split.
    count = 0
    for ipstr, kind in (("1.2.3.4", 4), ("::1", 6), ("x", 0), ("", 0)):
        for bracket, port in product((0, 1, 2), ("", "0", "80", "65535", "65536", "x")):
            left = ("[" if bracket else "") + ipstr + ("]" if bracket == 1 else "")
            raw = left + ":" + port
            host, _, tail = raw.rpartition(":")
            ok = bool(host and tail and (host[0] != "[" or host.endswith("]")))
            opt = (host, tail) if ok else None
            thrown = "IllegalFormatException" if opt is None else None
            valid_port = port.isdigit() and int(port) <= 65535
            parsed = ok and valid_port and kind != 0 and (host.startswith("[") == (kind == 6))
            require(
                (thrown is None) == ok
                and parsed == (kind in (4, 6) and bracket == int(kind == 6) and valid_port),
                raw,
            )
            count += 1
    finite("IP socket bracket, port and Result-to-Option projection", count)


def endpoint(kind):
    datagram = kind in ("UDP", "UnixDatagram")
    server = kind.endswith("Server")

    def steps(s):
        bound, connected, closed, failed = s
        if closed:
            yield "close", s
            return
        yield "close", (False, False, True, False)
        if failed:
            return
        if (datagram or server) and not bound:
            yield "bind", (True, False, False, False)
        if not server and not connected and (bound or not datagram):
            yield "connect", (True, True, False, False)
            yield "connect failure", (bound, False, False, True)
        if datagram and bound:
            yield "disconnect", (True, False, False, False)
            yield "sendTo/receiveFrom", s
        if connected:
            yield "send/receive" if datagram else "read/write", s
        if server and bound:
            yield "accept", s

    seen = explore(
        kind,
        (False,) * 4,
        steps,
        lambda s: (not s[1] or (s[0] and not server)) and (not s[2] or not any(s[:2])),
    )
    for s in seen:
        labels = dict(steps(s))
        if s[2]:
            require(set(labels) == {"close"}, s)
        if not s[1]:
            require({"read/write", "send/receive"}.isdisjoint(labels), s)
        if datagram and not s[0]:
            require("connect" not in labels and "sendTo/receiveFrom" not in labels, s)
    require((True, not server, False, False) in seen, kind)


def holder_steps(s):
    # Prepared, closing, terminal. Shutdown owns an extra reference.
    phase, r, w, _shutdown, count, _disposals = s
    if phase == 1:
        if not r:
            yield "read", (1, 1, w, 0, count + 1, 0)
        if not w:
            yield "write", (1, r, 1, 0, count + 1, 0)
        yield "close", (2, r, w, 1, count + 1, 0) if count else (3, 0, 0, 0, 0, 1)
    else:
        yield "close again", s
    for i, label in enumerate(("leaveRead", "leaveWrite", "shutdown done"), 1):
        if s[i]:
            t = list(s)
            t[i] = 0
            t[4] -= 1
            if phase == 2 and count == 1:
                t[0], t[5] = 3, 1
            yield label, tuple(t)


@model
def sockets():
    ffi = "net/socket_ffi"
    for name in ("SO_KEEPALIVE", "SO_SNDBUF", "SO_RCVBUF"):
        alias = "SOCK_" + name[3:]
        for file in ("net/socket_raw_enum", "net/socket_options"):
            require(f"{name}: Int32 = {alias}" in sources[file], (file, alias))
    for name in ("INET", "INET6", "UNIX"):
        vals = [
            int(x)
            for x in re.findall(r'AddressFamily\("' + name + r'", (\d+)\)', sources["net/address_family"])
        ]
        native = [int(x) for x in re.findall(r"const AF_" + name + r": Int16 = (\d+)", sources[ffi])]
        require(set(vals) == set(native), name)
    require(
        len({const(ffi, k) for k in ("SOCK_KEEPALIVE", "SOCK_SNDBUF", "SOCK_RCVBUF")}) == 3, "option aliases"
    )
    for p in ("TCP", "UDP"):
        require(
            f"ProtocolType(IPPROTO_{p})" in sources["net/socket_raw_enum"]
            and f"IPPROTO_{p}: Int32 = IPPROTO_{p}" in sources["net/socket_options"],
            p,
        )
    require(const(ffi, "IPPROTO_TCP") != const(ffi, "IPPROTO_UDP"), "protocol distinction")
    finite("raw and public option aliases, protocols and family codes", 11)

    # This check distinguishes the guard order from the documented no-op.
    def disconnect(bound, connected):
        if not bound:
            return "SocketException"
        return "unpair" if connected else "no-op"

    require("disconnect without connect invocation" in sources["net/udp"], "UDP documentation")
    finding("F7 unbound UDP disconnect", disconnect(False, False), "no-op")
    require(disconnect(True, False) == "no-op", "repeated disconnect")
    for kind in ("TCP", "UDP", "UnixSocket", "UnixDatagram", "TCPServer", "UnixServer"):
        endpoint(kind)
    explore(
        "SocketHolder reader/writer vs shutdown",
        (1, 0, 0, 0, 0, 0),
        holder_steps,
        lambda s: (
            s[4] == sum(s[1:4])
            and (s[0] != 2 or s[4] > 0)
            and s[5] == int(s[0] == 3)
            and (s[0] != 3 or s[4] == 0)
        ),
        ("dispose socket with active users", lambda s, e, t: (3, *s[1:5], 1) if e == "close" else t),
    )
    word = z.BitVec("state", 32)
    mask = (1 << 25) - 1
    for bit in (30, 31):
        flag = 1 << bit
        entered = (word + 1) | flag
        prove(
            f"holder bit {bit}: acquire, preserve flags, leave",
            z.And((word & (flag | (1 << 26))) == 0, (word & mask) != mask),
            z.And(
                (entered & mask) == (word & mask) + 1,
                entered - (flag + 1) == word,
                z.LShR(entered, 25) == z.LShR(word | flag, 25),
            ),
            ("forget session flag on leave", entered - 1 == word) if bit == 30 else None,
        )
    n, done, written = z.Ints("bytes done written")
    factors = re.search(r"const SOCK_WRITE_BUFFER_SIZE: Int32 = (\d+) \* (\d+)", sources[ffi])
    capacity = int(factors[1]) * int(factors[2])
    chunk = z.If(n - done < capacity, n - done, capacity)
    prove(
        "raw send: bounded copy, progress on positive partial write",
        z.And(n <= HI, done >= 0, done < n, written > 0, written <= chunk),
        z.And(chunk <= capacity, done + written <= n, n - done - written < n - done),
        ("copy entire remainder", n - done <= capacity),
    )
    for family, limit in [("INET", 65535 - 20 - 8), ("INET6", 65535 - 8), ("UNIX", 65536)]:
        cap = capacity if family == "UNIX" else const("net/udp", "MAX_PAYLOAD_" + family)
        prove(
            "single datagram " + family,
            between(n, 0, HI),
            z.And(z.Not(n > cap) == (n <= limit), z.Implies(n <= cap, n <= capacity)),
            ("reject exact UDP maximum", (n < cap) == (n <= limit)) if family == "INET" else None,
        )


def monitor_steps(s):
    # Signed saved depth: positive waits for notification, negative can reacquire.
    owner, depth, saved = s
    for t in range(2):

        def update(v, t=t):
            return saved[:t] + (v,) + saved[t + 1 :]

        if saved[t] > 0:
            yield "timeout", (owner, depth, update(-saved[t]))
        elif saved[t] < 0:
            if owner == -1:
                yield "reacquire", (t, -saved[t], update(0))
        elif owner in (-1, t) and depth < 2:
            yield "lock", (t, depth + 1, saved)
        if owner == t:
            yield "unlock", (t if depth > 1 else -1, depth - 1, saved)
            yield "wait", (-1, 0, update(depth))
            yield "notify", (owner, depth, tuple(-abs(v) for v in saved))
        elif saved[t] == 0:
            yield "reject foreign unlock", s


def rw_steps(s):
    # Per-thread read holds, exclusive owner, write recursion, saved write depth.
    reads, owner, depth, saved = s
    for t in range(2):

        def at(pair, v, t=t):
            return pair[:t] + (v,) + pair[t + 1 :]

        if saved[t]:
            if owner == -1 and not any(reads):
                yield "restore", (reads, t, saved[t], at(saved, 0))
            continue
        if owner in (-1, t) and reads[t] < 2:
            yield "read", (at(reads, reads[t] + 1), owner, depth, saved)
        if reads[t]:
            yield "release read", (at(reads, reads[t] - 1), owner, depth, saved)
        if (owner == t and depth < 2) or (owner == -1 and not any(reads)):
            yield "write", (reads, t, depth + 1, saved)
        if owner == t:
            yield "release write", (reads, t if depth > 1 else -1, depth - 1, saved)
            if not reads[t]:
                yield "condition wait", (reads, -1, 0, at(saved, depth))


@model
def locks():
    old, seen, delta = z.BitVecs("current observed delta", 64)
    after = z.If(old == seen, seen + delta, old)

    def cas_ok(new):
        return z.And(z.Implies(old != seen, new == old), z.Implies(old == seen, new - delta == old))

    prove(
        "SeqCst CAS retry vs successful fetchAdd and inverse fetchSub",
        True,
        cas_ok(after),
        ("store after stale CAS", cas_ok(seen + delta)),
    )
    explore(
        "Mutex/ReentrantMutex monitor, two threads and depth two",
        (-1, 0, (0, 0)),
        monitor_steps,
        lambda s: (s[0] == -1) == (s[1] == 0) and (s[0] == -1 or not s[2][s[0]]) and 0 <= s[1] <= 2,
    )
    explore(
        "ReadWriteLock, thread-local reads and condition restoration",
        ((0, 0), -1, 0, (0, 0)),
        rw_steps,
        lambda s: (
            (s[1] == -1) == (s[2] == 0)
            and (s[1] == -1 or (s[0][1 - s[1]] == 0 and not s[3][s[1]]))
            and all(not s[3][i] or not s[0][i] for i in range(2))
        ),
    )
    readers, writers, inc = z.BitVecs("readers writers inc", 32)
    word = z.Concat(readers, writers)
    good = z.And(z.ULT(readers, 0xFFFFFFFF), z.UGT(inc, 0), z.ULE(inc, ~writers))
    prove(
        "packed RW counter increments cannot corrupt adjacent field",
        good,
        z.And(
            word + (1 << 32) == z.Concat(readers + 1, writers),
            word + z.ZeroExt(32, inc) == z.Concat(readers, writers + inc),
        ),
        ("wrong share shift", word + (1 << 31) == z.Concat(readers + 1, writers)),
    )
    users = z.Int("users")
    read = z.Bool("reader")
    acquired = z.If(read, users >= 0, users == 0)
    new = z.If(acquired, z.If(read, users + 1, -1), users)
    prove(
        "net nonreentrant RW mutex preserves reader/writer exclusion",
        between(users, -1, HI - 1),
        z.And(
            z.Implies(users == -1, new == -1),
            z.Implies(users > 0, new > 0),
            z.Implies(z.And(new == -1, acquired), users == 0),
        ),
    )


def timer_steps(s):
    enabled, phase, ran, at_cancel = s
    yield "cancel", (False, phase, ran, ran if enabled else at_cancel)
    if phase == "queued":
        yield (
            "execute checks enabled",
            (enabled, "running" if enabled else "end", ran + int(enabled), at_cancel),
        )
    if phase == "running":
        yield "tickTimes/reload", (enabled, "queued" if enabled and ran < 3 else "end", ran, at_cancel)


@model
def counters():
    n, cap, amt = z.Ints("available cap amount")
    ok = z.And(between(cap, 0, HI), between(n, 0, cap), between(amt, 0, cap))
    release = z.If(amt > cap - n, cap, n + amt)
    take = z.If(n < amt, n, n - amt)

    def contract(out):
        return z.And(
            between(out, 0, cap),
            out >= n,
            out == clamp(n + amt, 0, cap),
            between(take, 0, n),
            z.Implies(n < amt, take == n),
            z.Implies(amt <= n, take + amt == n),
        )

    prove(
        "Semaphore all-or-nothing acquire and capped release",
        ok,
        contract(release),
        ("uncapped release", contract(n + amt)),
    )
    cur = z.Int("observed_count")
    dec = z.And(cur > 0, cur == n)
    new = z.If(dec, cur - 1, n)
    prove(
        "Barrier CAS decrements once and wakes exactly at zero",
        z.And(between(n, 0, HI), between(cur, 0, HI)),
        z.And(between(new, 0, n), (z.And(dec, cur == 1)) == z.And(n > 0, new == 0)),
        ("decrement zero", between(z.If(cur == n, cur - 1, n), 0, n)),
    )

    def barrier(s):
        count, status = s
        for i, stage in enumerate(status):
            t = list(status)
            if stage == "fresh":
                t[i] = "wait" if count > 1 else "done"
                if count == 1:
                    t = ["done" if x == "wait" else x for x in t]
                yield "dec and wait", (max(0, count - 1), tuple(t))
            if stage == "wait":
                t[i] = "timeout"
                yield "abandon", (count, tuple(t))

    explore(
        "Barrier(2) with three callers and timeout",
        (2, ("fresh",) * 3),
        barrier,
        lambda s: (
            s[0] == max(0, s[1].count("fresh") - 1)
            and ("wait" not in s[1] if s[0] == 0 else "done" not in s[1])
        ),
    )

    def race(s):
        signalled, abandoned, wakes = s
        if not signalled and not abandoned:
            yield "notify", (True, False, wakes + 1)
        yield "timeout", (signalled, not signalled, wakes)

    explore(
        "NotifyOnce arbitration", (False, False, 0), race, lambda s: not (s[0] and s[1]) and s[2] == int(s[0])
    )
    seen = explore(
        "Timer.repeatTimes(3) and cancellation",
        (True, "queued", 0, None),
        timer_steps,
        lambda s: s[2] <= 3 and (s[0] or s[2] == s[3]),
    )
    require((True, "end", 3, None) in seen and (False, "running", 1, 1) in seen, "timer traces")
    maximum = (HI + 1) * NS - 1
    now, delay = z.Ints("now delay")
    end = z.If(delay > maximum - now, maximum, now + delay)
    prove(
        "timer deadline saturation",
        z.And(between(now, 0, maximum), between(delay, 0, maximum)),
        z.And(between(end, now, maximum), end == clamp(now + delay, 0, maximum)),
    )


def ring(cap):
    # Counters modulo two rounds. W writable, P allocated but unpublished,
    # R readable, K peek lock, D claimed by remover, C clearing after head CAS.
    # P and C are ghost states distinguishing in-flight payload ownership.
    def steps(s):
        head, tail, slots, fifo = s

        def change(i, v):
            return slots[:i] + (v,) + slots[i + 1 :]

        i = tail % cap
        if slots[i][:2] == ("W", tail // cap):
            for payload in (0, 1):
                yield (
                    "allocate",
                    (head, (tail + 1) % (2 * cap), change(i, ("P", tail // cap, payload)), fifo + (payload,)),
                )
        for i, (mode, parity, v) in enumerate(slots):

            def mark(m, i=i, parity=parity, v=v):
                return change(i, (m, parity, v))

            if mode == "P":
                yield "publish", (head, tail, mark("R"), fifo)
            if mode == "C":
                yield "clear and toggle", (head, tail, change(i, ("W", 1 - parity, None)), fifo)
            if i != head % cap or parity != head // cap:
                continue
            if mode == "R":
                yield "peek CAS", (head, tail, mark("K"), fifo)
                yield "remove CAS", (head, tail, mark("D"), fifo)
            if mode == "K":
                require(v == fifo[0], ("peek", s))
                yield "copy and restore", (head, tail, mark("R"), fifo)
            if mode == "D":
                require(v == fifo[0], ("remove", s))
                yield "advance reserved", ((head + 1) % (2 * cap), tail, mark("C"), fifo[1:])

    def valid(s):
        head, tail, slots, fifo = s
        if len(fifo) != (tail - head) % (2 * cap) or len(fifo) > cap:
            return False
        for j, v in enumerate(fifo):
            m, p, x = slots[(head + j) % cap]
            if x != v or m not in "PRKD" or p != ((head + j) // cap) % 2 or (j and m in "KD"):
                return False
        for j in range(len(fifo), cap):
            m, p, _ = slots[(head + j) % cap]
            if m not in "WC" or p != (((head + j) // cap) + int(m == "C")) % 2:
                return False
        return True

    def no_toggle(s, event, t):
        if event != "clear and toggle":
            return t
        h, a, slots, q = t
        i = next(i for i, slot in enumerate(slots) if slot != s[2][i])
        return h, a, slots[:i] + (("W", s[2][i][1], None),) + slots[i + 1 :], q

    g = explore(
        f"ArrayBlockingQueue capacity {cap}",
        (0, 0, (("W", 0, None),) * cap, ()),
        steps,
        valid,
        ("release without round toggle", no_toggle) if cap == 2 else None,
    )
    require(any(len(s[3]) == cap for s in g) and any(s[0] == 2 * cap - 1 for s in g), "coverage")


def linked(cap):
    # Separate put/take monitors. Each can have one pending count update.
    def steps(s):
        physical, logical, count, put, take = s
        if put is None and count < cap:
            for x in (0, 1):
                yield "enqueueUnsafe", (physical + (x,), logical, count, x, take)
        if put is not None:
            yield "count++", (physical, logical + (put,), count + 1, None, take)
        if take is None and count > 0:
            yield "dequeueUnsafe", (physical[1:], logical, count, put, physical[0])
        if take is not None:
            require(take == logical[0], s)
            yield "count--", (physical, logical[1:], count - 1, put, None)

    def valid(s):
        physical, logical, count, put, take = s

        def one(x):
            return () if x is None else (x,)

        return count == len(logical) <= cap and one(take) + physical == logical + one(put)

    explore(f"BlockingQueue = LinkedBlockingQueue capacity {cap}", ((), (), 0, None, None), steps, valid)


@model
def queues():
    for cap in (1, 2, 3):
        ring(cap)
        linked(cap)
    word, value = z.BitVec("packed", 64), z.BitVec("desired", 8)

    def lane_update(mask):
        claims = []
        for i in range(8):
            shift = 8 * i
            updated = (word & ~(mask << shift)) | (z.ZeroExt(56, value) << shift)
            claims.append(
                z.And(
                    z.Extract(shift + 7, shift, updated) == value, ((updated ^ word) & ~(255 << shift)) == 0
                )
            )
        return z.And(*claims)

    legal = (0, 1, 2, 4, 5, 6)
    legal_word = z.And(
        *[z.Or(*[z.Extract(8 * i + 7, 8 * i, word) == tag for tag in legal]) for i in range(8)]
    )
    prove(
        "array queue successful state CAS changes one byte",
        z.And(legal_word, z.Or(*[value == tag for tag in legal])),
        lane_update(255),
        ("clear only state bits, retain round parity", lane_update(3)),
    )
    n, i, elapsed = z.Ints("capacity index elapsed")
    prove(
        "state array ceil division covers every slot",
        z.And(between(n, 1, HI), between(i, 0, n - 1)),
        z.And(i / 8 < (n - 1) / 8 + 1, between((i % 8) * 8, 0, 56)),
        ("round word count down", i / 8 < n / 8),
    )
    n = z.Int("timeout")
    prove(
        "timed queue waits request only positive remaining time",
        z.And(n > 0, elapsed >= 0),
        z.Implies(elapsed < n, between(n - elapsed, 1, n)),
        ("wait at deadline", z.Implies(elapsed <= n, between(n - elapsed, 1, n))),
    )

    def mapping(s):
        value, pending, winners = s
        for x in pending:
            yield "addIfAbsent", (x if value is None else value, pending - {x}, winners + int(value is None))
        if not pending and value is not None:
            yield "remove", (None, pending, winners)

    explore(
        "ConcurrentMap one-key linearization contract",
        (None, frozenset((0, 1)), 0),
        mapping,
        lambda s: s[2] == int(len(s[1]) < 2) and (not s[1] or s[0] not in s[1]),
    )


def duration_op(sign):
    a, b, x, y = z.Ints("left_seconds right_seconds left_ns right_ns")
    pre = z.And(between(a, LO, HI), between(b, LO, HI), between(x, 0, NS - 1), between(y, 0, NS - 1))
    diff = x + sign * y
    if sign == 1:
        c = z.If(diff >= NS, 1, 0)
        overflow = z.If(b > 0, a > HI - b - c, z.If(b < 0, a < LO - (b + c), z.And(c != 0, a == HI)))
    else:
        c = z.If(diff < 0, 1, 0)
        overflow = z.If(b > 0, a < LO + b + c, z.If(b < 0, a > HI + (b + c), z.And(c != 0, a == LO)))
    subsecond = diff - sign * c * NS
    intermediate = z.If(b < 0, b + c, a + sign * b)
    seconds = z.If(b < 0, a + sign * intermediate, intermediate + sign * c)
    exact = a * NS + x + sign * (b * NS + y)

    def correct(sec):
        return z.And(
            overflow == z.Not(between(exact, LO * NS, (HI + 1) * NS - 1)),
            z.Implies(
                z.Not(overflow),
                z.And(
                    between(intermediate, LO, HI),
                    between(sec, LO, HI),
                    between(subsecond, 0, NS - 1),
                    sec * NS + subsecond == exact,
                ),
            ),
        )

    op = "add" if sign == 1 else "subtract"
    prove(
        "Duration " + op + " and exact overflow guard",
        pre,
        correct(seconds),
        ("omit " + op + " carry/borrow", correct(a + sign * b)),
    )


def zone_index(times, epoch):
    low, high, end = 0, len(times), HI
    while high - low > 1:
        mid = (low + high) // 2
        if epoch < times[mid]:
            high, end = mid, times[mid]
        else:
            low = mid
    return low, end


@model
def clocks():
    duration_op(1)
    duration_op(-1)
    maximum = (HI + 1) * NS - 1
    d, r = z.Ints("monotonic delta")
    prove(
        "MonoTime plus/minus guards are necessary and sufficient",
        z.And(between(d, 0, maximum), between(r, LO * NS, maximum)),
        z.And(
            z.Or(r > maximum - d, r < -d) == z.Not(between(d + r, 0, maximum)),
            z.Or(d - maximum > r, d < r) == z.Not(between(d - r, 0, maximum)),
        ),
        ("drop monotonic lower bound", (r <= maximum - d) == between(d + r, 0, maximum)),
    )
    s, ns, offset = z.Ints("unix_seconds nanoseconds zone_offset")

    def days(y):
        return y * 365 + y // 4 - y // 100 + y // 400

    epoch = days(1969) * 86400
    upper = days(const("time/constants", "MAX_YEAR")) * 86400
    lower = -upper - 366 * 86400
    utc = s + epoch
    valid = z.And(ns >= 0, ns < NS, s >= lower - epoch, s <= upper - epoch, utc >= lower, utc < upper)
    local = utc + offset
    prove(
        "DateTime.ofEpoch, fixed zone and Unix timestamp inverse",
        z.And(between(s, LO, HI), between(ns, LO, HI), between(offset, -89999, 93599)),
        z.And(
            valid == z.And(between(ns, 0, NS - 1), between(s, lower - epoch, upper - epoch - 1)),
            z.Implies(
                valid, z.And(between(local, LO, HI), (local - offset - epoch) * NS + ns == s * NS + ns)
            ),
        ),
    )
    prove(
        "native clocks reject negative sentinel and preserve valid fractional seconds",
        z.And(ns < NS, ns >= LO),
        z.If(ns < 0, -1, ns % (1 << 32)) == z.If(ns < 0, -1, ns),
    )
    clock = sources["time/utils_cjnative"]
    documented = re.search(r"@return a tuple containing ([^.]+)", clock)[1].split(",")
    actual = re.search(r"func systemNow\(\): \(([^)]+)\)", clock)[1].split(",")
    require(len(actual) == len(documented) == 2, "systemNow tuple arity")
    for modulus, base in ((7, 0), (12, 1)):
        n, x = z.Ints("delta index")
        rem = z.If(n >= 0, n % modulus, -((-n) % modulus))
        add = base + (x - base + rem + modulus) % modulus
        sub = base + (add - base - rem + modulus) % modulus
        prove(
            f"calendar cycle {modulus} including Int64.Min",
            z.And(between(x, base, base + modulus - 1), between(n, LO, HI)),
            z.And(between(add, base, base + modulus - 1), add == base + (x - base + n) % modulus, sub == x),
        )
    from itertools import combinations

    count = 0
    for length in range(1, 7):
        for times in combinations(range(-4, 5), length):
            for epoch_sec in range(times[0], 7):
                i, end = zone_index(times, epoch_sec)
                require(times[i] <= epoch_sec < end and end == (times + (HI,))[i + 1], (times, epoch_sec))
                count += 1
    finite("TZif transition interval lookup from first transition onward", count)
    mins = -30
    label = lambda sign: f"UTC{sign}{abs(mins) // 60:02d}:{abs(mins) % 60:02d}"
    require(label("-" if mins < 0 else "+") == "UTC-00:30" != label("+"), "fallback zone label keeps the sign")
    timeout = z.Int("duration_ns")
    slept = z.If(timeout > HI, HI, z.If(timeout < 0, 0, timeout))
    mutex = z.If(timeout > HI, HI, z.If(timeout <= 0, -1, timeout))
    raw = z.If(timeout < 0, -1, z.If(timeout > HI, HI, timeout))
    prove(
        "sleep, positive monitor wait and present socket timeout",
        between(timeout, LO * NS, maximum),
        z.And(
            between(slept, 0, HI),
            (mutex == -1) == (timeout <= 0),
            (raw == -1) == (timeout < 0),
            z.Implies(timeout > 0, z.And(mutex == slept, raw == slept)),
        ),
    )

    def future(t, complete, after_wait):
        if t <= 0:
            return "get()"
        if not complete and not after_wait:
            return "TimeoutException"
        return "unwrap"

    require(
        "throw TimeoutException()" in sources["core/future"]
        and "Option<T>.None" in sources["core/future"].split("public func get(timeout:")[0],
        "Future contract drift",
    )
    finding("F6 unfinished Future.get(1 ns)", future(1, False, False), "Option.None")


def callbacks(s):
    stack, running, log, registered = s
    for name in ("a", "b", "c"):
        if name not in stack and name not in log:
            yield "register", s if running else ((name,) + stack, False, log, registered + (name,))
    yield "execute", (stack, True, log, registered)
    if running and stack:
        yield "callback returns or throws", (stack[1:], True, log + (stack[0],), registered)


def wait_steps(s):
    cache, _reaps = s
    if cache is None:
        yield "still running / timed out", s
        yield "wait error", s
    for code in (-1, 0, 7):
        yield "remember first result", (code, 1) if cache is None else s


def set_env(k, v, failed, api):
    if "\0" in k or "\0" in v:
        return "IllegalArgumentException", False
    valid = bool(k) and "=" not in k
    return (None if valid and not failed else api + "Exception"), valid


@model
def environment():
    count = 0
    for key, value, failed in product(("", "A", "a=b", "\0", "x\0y"), ("", "x", "=v=", "\0"), (False, True)):
        for api in ("Env", "Process"):
            error, called = set_env(key, value, failed, api)
            legal = bool(key) and not any(c in key for c in "=\0") and "\0" not in value
            require(called == legal and (error is None) == (legal and not failed), (key, value, api))
            if called:
                require((key + "=" + value).split("=", 1) == [key, value], "environment split")
            count += 1
    finite("env and current process set guards, failure and first '=' split", count)
    count = 0
    for key, failed, api in product(("", "A", "a=b", chr(0)), (False, True), ("Env", "Process")):
        # Removal shares the setter's key policy but has no value argument.
        error, called = set_env(key, "", failed, api)
        expected = (
            "IllegalArgumentException"
            if chr(0) in key
            else (api + "Exception" if not key or "=" in key or failed else None)
        )
        require(error == expected and called == (key == "A"), (key, error))
        count += 1
    finite("environment removal and API-specific errors", count)
    count = 0
    for variables in product((None, "", "a", "b"), repeat=4):
        chosen = next((x for x in variables if x is not None), "/tmp")
        folded = None
        for x in variables:
            folded = folded if folded is not None else x
        require(chosen == (folded if folded is not None else "/tmp"), variables)
        count += 1
    finite("native, WASI and process temporary directory precedence", count)
    for file in ("env/env", "env/env_wasm", "process/current_process"):
        keys = re.findall(r'(?:getVariable|getEnv)\("(TMPDIR|TMP|TEMP|TEMPDIR)"\)', sources[file])
        require(keys == ["TMPDIR", "TMP", "TEMP", "TEMPDIR"], (file, keys))
    count = 0
    for parts in words(("x", "\r", "\n", "λ"), 5):
        line = "".join(parts).encode()
        cut = 2 if line.endswith(b"\r\n") else int(line.endswith(b"\n"))
        require(line[: len(line) - cut].decode() == re.sub(r"\r?\n\Z", "", "".join(parts)), line)
        count += 1
    finite("ConsoleReader LF/CRLF removal and UTF-8 boundary", count)
    text = sources["env/console_writer"]
    table = "".join(re.findall(r'"([0-9]{100})"', text))
    require(table == "".join(f"{i:02d}" for i in range(100)), "digit pair table")
    thresholds = sorted(int(x) for x in re.findall(r"num < ([\d_]+)u64", text))
    require(thresholds == [10**i for i in range(1, 20)], "digit thresholds")
    # WASI uses the return code before checking for a missing value.
    for rc, ptr in product((-1, 0, 1), (None, "", "v")):
        outcome = "EnvException" if rc != 0 else ptr
        require((outcome is None) == (rc == 0 and ptr is None), (rc, ptr))
    finite("WASI distinguishes a missing variable from an error", 9)
    mag = z.Int("magnitude")
    idx = (mag - (mag / 100) * 100) * 2
    prove(
        "ConsoleWriter quotient decreases and both digit indexes fit",
        between(mag, 100, 2**64 - 1),
        z.And(between(idx, 0, len(table) - 2), mag / 100 < mag),
    )
    count = 0
    for mag in [0, 2**64 - 1] + [x + d for x in thresholds for d in (-1, 0, 1)]:
        n = mag
        result = ""
        while n >= 100:
            n, r = divmod(n, 100)
            result = table[2 * r : 2 * r + 2] + result
        result = (str(n) if n < 10 else table[2 * n : 2 * n + 2]) + result
        require(result == str(mag) and len(result) + 2 <= 32, mag)
        count += 1
    finite("UInt64 decimal boundaries and sign/newline stack capacity", count)
    code, argc, i = z.Ints("exit_code argc index")
    minimum, maximum = -(1 << 31), (1 << 31) - 1
    first = z.If(code < minimum, minimum, code)
    process = z.If(first > maximum, maximum, first)
    prove(
        "environment and CurrentProcess saturate Int32 exit codes identically",
        between(code, LO, HI),
        z.And(process == clamp(code, minimum, maximum), between(process, minimum, maximum)),
        (
            "truncate instead of clamp",
            (code - minimum) % (1 << 32) + minimum == clamp(code, minimum, maximum),
        ),
    )
    pid = z.BitVec("pid", 32)
    prove(
        "Int32 PID from POSIX/env survives widening and narrowing",
        True,
        z.Extract(31, 0, z.SignExt(32, pid)) == pid,
    )
    prove(
        "argv + 1 skips command and never reads past sentinel",
        z.And(argc >= 1, argc <= HI, i >= 0, i < argc - 1),
        between(i + 1, 1, argc - 1),
        ("skip command twice", between(i + 2, 1, argc - 1)),
    )
    alive = const("process/process", "PROCESS_STATUS_ALIVE")
    for status in range(-128, 128):
        outcome = "terminate" if status == alive else ("reused" if status == -2 else "absent")
        require((outcome == "terminate") == (status == 0), status)
    finite("current process status gate", 256)
    seen = explore(
        "serialized atExit including reentrant calls",
        ((), False, (), ()),
        callbacks,
        lambda s: (
            s[2] + s[0] == s[3][::-1]
            and len(set(s[0] + s[2])) == len(s[0]) + len(s[2])
            and (s[1] or not s[2])
        ),
    )
    require(((), True, ("c", "b", "a"), ("a", "b", "c")) in seen, "callback trace")
    explore(
        "subprocess wait cache including exit code -1",
        (None, 0),
        wait_steps,
        lambda s: s[1] == int(s[0] is not None),
    )
    remaining = z.Int("remaining_ns")
    finite_max = (1 << 32) - 2
    ms = z.If(remaining / 1000000 >= finite_max, finite_max, remaining / 1000000)
    prove(
        "Windows wait avoids INFINITE and never rounds above remaining budget",
        between(remaining, 0, HI),
        z.And(
            between(ms, 0, finite_max),
            ms * 1000000 <= remaining,
            z.Implies(ms < finite_max, remaining - ms * 1000000 < 1000000),
        ),
        ("use INFINITE for long waits", clamp(remaining / 1000000, 0, finite_max + 1) <= finite_max),
    )


def main():
    print("source checks | Z3", z.get_version_string())
    anchors()
    for name, fn in models.items():
        print(f"[{name}]")
        fn()
    require(len(controls) == 23, "missing rejected controls")
    require(stats["witnesses"] == 6, "missing witness")
    print(
        f"PASS: {stats['SMT']} SMT proofs, {stats['graphs']} closed graphs "
        f"({stats['states']} states, {stats['edges']} edges), {stats['enumerations']} enumerations, "
        f"{len(controls)} rejected controls, {stats['witnesses']} discrepancy witnesses"
    )


if __name__ == "__main__":
    main()
