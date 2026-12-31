#!/usr/bin/env python3
"""Pure models of std.convert, StringBuilder and std.math. Never executes stdlib.

Run directly with Python 3.10+ and libz3 (or z3-solver). --stdlib overrides
STDLIB_ROOT. Set JAVA and TLA2TOOLS_JAR or install tlc on PATH for TLC.
--tlc-controls checks the faulty TLA+ variants as well as the Python ones.

Bound=5 bytes, StringMax=4 bytes in the finite model. Z3 uses real integer
limits. Source anchors detect drift but do not prove model/source equivalence.
Native decimal conversion is abstracted, as are allocation and physical memory.
"""
import argparse
from collections import deque
from itertools import product
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
import check_format_math_smt as smt

HERE = Path(__file__).resolve().parent
DEFAULT = "/root/cj_build/wt_009_stdlib"
MODEL = "StringBuilderFormat"
MIN, MAX, UMAX = -(1 << 63), (1 << 63) - 1, (1 << 64) - 1
ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyz"
BUILDER = "stdlib/libs/std/core/string_builder.cj"
MATH = "stdlib/libs/std/math/math_funcs.cj"


def require(ok, detail):
    if not ok:
        raise AssertionError(detail)


def source_checks(root):
    data = json.loads((HERE / "anchors.json").read_text())
    require(data["repo"] == "stdlib", "wrong anchor repo")
    sources = {}
    for a in data["anchors"]:
        path = a["file"]
        src = sources[path] = (root / path).read_text(encoding="utf-8")
        for name in a["symbols"]:
            require(re.search(r"\b" + re.escape(name) + r"\b", src), (path, name))
        for pattern in a.get("patterns", []):
            require(re.search(pattern, src), (path, pattern))
    print(f"[OK] {len(data['anchors'])} source anchors in {len(sources)} files under {root}")
    return sources


def spec(fmt, fl=False):
    i, n = 0, len(fmt)
    flag, width, prec, suffix = "", -1, -1, ""
    if n and fmt[0] in "-+#0":
        flag, i = fmt[0], 1

    def decimal():
        nonlocal i
        start, v = i, 0
        while i < n and "0" <= fmt[i] <= "9":
            d = ord(fmt[i]) - 48
            if v > (MAX - d) // 10:
                raise ValueError
            v = v * 10 + d
            i += 1
        if i == start:
            raise ValueError
        return v

    try:
        if i < n and "1" <= fmt[i] <= "9":
            width = decimal()
        if i < n and fmt[i] == ".":
            i += 1
            prec = decimal()
    except ValueError:
        return None
    if i < n and fmt[i] in ("eEgG" if fl else "bBoOxX"):
        suffix, i = fmt[i], i + 1
    if i != n or width > 100000 or prec > (350 if fl else 100000):
        return None
    return flag, width, prec, suffix


def encode(value, r):
    if not 2 <= r <= 36:
        return None
    v, out = abs(value), []
    shift = r.bit_length() - 1 if r & (r-1) == 0 else 0
    while True:
        if shift:
            q, d = v >> shift, v & (r-1)
        else:
            q = v // r
            d = v - q*r
        out.append(ALPHABET[d])
        if not q:
            break
        v = q
    if value < 0:
        out.append("-")
    require(len(out) <= (65 if shift else 44), (value, r))
    return "".join(reversed(out))


def parse(s, radix=None, signed=True):
    # Explicit radix permits '+', never consumes a prefix. Inferred base
    # defaults to decimal and interprets the second byte after a leading 0.
    if not s or (s[0] == "+" and radix is None) or (s[0] == "-" and not signed):
        return None
    neg = s[0] == "-"
    if s[0] in "+-":
        s = s[1:]
    if radix is None:
        radix = 10
        if len(s) > 1 and s[0] == "0" and s[1] not in "0123456789":
            radix = {"b": 2, "o": 8, "x": 16}.get(s[1].lower(), 0)
            s = s[2:]
    if not 2 <= radix <= 36:
        return None
    limit = (-MIN if neg else MAX) if signed else UMAX
    acc, after_digit = 0, False
    for c in s.encode():
        if c == 95 and after_digit:
            after_digit = False
            continue
        d = c - 48 if 48 <= c <= 57 else (c | 32) - 97 + 10 if 97 <= (c | 32) <= 122 else 100
        if d >= radix or acc > limit // radix:
            return None
        acc *= radix
        if limit - acc < d:
            return None
        acc += d
        after_digit = True
    return (-acc if neg else acc) if after_digit else None


def integer(x, fmt, mutant=False):
    f, w, p, suffix = spec(fmt)
    radix = {"b": 2, "o": 8, "x": 16, "": 10}[suffix.lower()]
    digits = encode(abs(x), radix)
    if suffix.isupper():
        digits = digits.upper()
    head = "-" if x < 0 else "+" if f == "+" else ""
    if f == "#" and suffix:
        head += "0" + suffix
    minimum = w - len(head) if f == "0" and (p == -1 or mutant) else p
    body = head + "0" * (minimum-len(digits)) + digits
    spaces = " " * (w-len(body))
    return body + spaces if f == "-" else spaces + body


def bits(x):
    return int.from_bytes(struct.pack(">d", x), "big")


def floating(x, fmt):
    f, w, p, suffix = spec(fmt, True)
    p = 6 if p == -1 else p
    raw = bits(x)
    neg = bool(raw >> 63) and not math.isnan(x)
    u = -x if neg else x
    shift = 1075 - ((raw >> 52) & 2047) - p
    if not suffix and p <= 4 and shift > 0 and not math.isnan(x):
        scaled = ((raw & ((1 << 52)-1)) | (1 << 52)) * 5**p
        q, rem = divmod(scaled, 1 << shift)
        half = 1 << (shift-1)
        q += int(rem > half or (rem == half and q & 1))
        s = str(q).rjust(p+1, "0")
        if p:
            s = s[:-p] + "." + s[-p:]
    else:
        # Abstract the decimal digit generator and native snprintf contract.
        s = format(u, f".{p}{suffix or 'f'}")
        if math.isnan(u) and raw >> 63:
            s = "-" + s
    neg |= s.startswith("-")
    payload = s.removeprefix("-")
    head = "-" if neg else "+" if f == "+" else ""
    zeros = max(0, w-len(payload)-int(neg)) if f == "0" else 0
    body = head + "0"*zeros + payload
    return body.ljust(max(w, 0)) if f == "-" else body.rjust(max(w, 0))


def parse_float(s):
    # Short decimal subset of parseFloat64Core. Model native special values
    # and longer decimal inputs by the corresponding host conversion.
    s = s.strip(" \t\r\n\f\v")
    if re.fullmatch(r"[+-]?(?:inf(?:inity)?|nan)", s, re.I | re.ASCII):
        return float(s)
    m = re.fullmatch(r"([+-]?)([0-9]*)(?:\.([0-9]*))?(?:[eE]([+-]?[0-9]+))?", s)
    if not m:
        return None
    sign, whole, frac, exp = m.groups("")
    digits = whole + frac
    if not digits:
        return None
    if len(digits) > 19 or len(exp) > 10:
        return float(s)
    v, e = int(digits), int(exp or 0) - len(frac)
    if not v:
        return -0.0 if sign == "-" else 0.0
    if v > (1 << 53)-1 or abs(e) > 22:
        return float(s)
    n = float(v)
    n = n * float(10**e) if e > 0 else n / float(10**-e)
    return -n if sign == "-" else n


def conversion_checks():
    tested = 0
    for fl, suffixes in ((False, "bBoOxX"), (True, "eEgG")):
        grammar = re.compile(r"([-+#0]?)([1-9][0-9]*)?(?:\.([0-9]+))?([" + suffixes + "]?)")
        for n in range(5):
            for chars in product("-+#019.xe!é", repeat=n):
                s = "".join(chars)
                m = grammar.fullmatch(s)
                want = None if not m else (m[1], int(m[2] or -1), int(m[3] or -1), m[4])
                if want and fl and want[2] > 350:
                    want = None
                require(spec(s, fl) == want, (s, fl, want))
                tested += 1
        limit = 350 if fl else 100000
        require(spec(f"0100000.{limit}", fl) == ("0", 100000, limit, ""), "spec boundary")
        for bad in ("100001", "." + str(limit+1), str(MAX+1), "." + str(MAX+1), "f", ".g", "00", "1.２"):
            require(spec(bad, fl) is None, bad)
    for r in range(2, 37):
        for x in [MIN, MIN+1, MAX-1, MAX, -r, r, r**2, r**2-1, *range(-128, 128)]:
            s = encode(x, r)
            require(int(s, r) == x == parse(s, r) == parse(s.upper(), r), (r, x, s))
            require(s == "0" or not s.lstrip("-").startswith("0"), s)
        for x in (MIN-1, MAX+1, UMAX):
            require(parse(encode(x, r), r) is None, (r, x))
        require(parse(encode(UMAX, r), r, False) == UMAX, r)
        require(parse(encode(UMAX+1, r), r, False) is None, r)
        for s in ("", "+", "-", "1__0", "_0", "1_", " 1", "١", ALPHABET[r:r+1] or "!"):
            require(parse(s, r) is None, (s, r))
        require(parse("+0_1", r) == 1 and parse("-0", r) == 0, r)
    for r in (-1, 0, 1, 37, MAX):
        require(encode(1, r) is None and parse("1", r) is None, r)
    for s, want in [("0x", None), ("-0X8000000000000000", MIN), ("0o7_1", 57),
                    ("0b2", None), ("+1", None), ("0_1", None), ("0009", 9)]:
        require(parse(s) == want, s)
    require(parse("0x10", 16) is None and parse("0x10", 36) == int("0x10", 36), "explicit prefix")
    for x, fmt, want in [(MIN, "#X", "-0X8000000000000000"), (-1, "04", "-001"),
                         (0, ".0", "0"), (9, "-5.3", "009  "), (31, "#8.4x", "  0x001f"),
                         (7, "+4", "  +7"), (1, "04.2", "  01"), (UMAX, "X", "F"*16)]:
        require(integer(x, fmt) == want, (x, fmt, want))
    for suffix in "bBoOxX":
        for x in (MIN, -1, 0, MAX):
            require(parse(integer(x, "#"+suffix)) == x, (x, suffix))
    for x, fmt, want in [(-0., "", "-0.000000"), (-0., "08.2", "-0000.00"),
                         (-0., ".0g", "-0"), (math.inf, "+6", "  +inf"),
                         (-math.inf, "07", "-000inf"), (math.nan, "-6G", "NAN   "),
                         (12.5, "+.1E", "+1.2E+01"), (2.5, ".0", "2"), (-3.5, ".0", "-4")]:
        require(floating(x, fmt) == want, (x, fmt, want))
    for p in range(5):
        for n in range(-1024, 1025):
            x = n / 32
            require(floating(x, f".{p}") == format(x, f".{p}f"), (p, n))
    for s in ("-0.0", " -0e999 ", "0.0", "+Inf", "-infinity", "1.25e-2", "18446744073709551616"):
        require(bits(parse_float(s)) == bits(float(s)), s)
    require(math.isnan(parse_float("NaN")) and all(parse_float(s) is None for s in
            ("", ".", "++0", "1e-", "inf!", "nan\0", "1_2")), "float syntax")
    print(f"[OK] {tested} scanner comparisons, radix 2..36, integer/float layouts and edge cases")

def rune_bytes(x):
    if not 0 <= x <= 0x10ffff or 0xd800 <= x <= 0xdfff:
        raise ValueError(x)
    if x <= 127:
        return bytes([x])
    n = 2 if x <= 2047 else 3 if x <= 65535 else 4
    first = [0, 0, 0xc0, 0xe0, 0xf0][n] | (x >> (6*(n-1)))
    return bytes([first] + [0x80 | ((x >> (6*i)) & 63) for i in reversed(range(n-1))])


def valid_utf8(arr):
    i = 0
    while i < len(arr):
        c = arr[i]
        if c < 128:
            i += 1
            continue
        if c < 194 or c > 244:
            return False
        n = 2 if c < 224 else 3 if c < 240 else 4
        if i+n > len(arr) or any(b & 192 != 128 for b in arr[i+1:i+n]):
            return False
        b = arr[i+1]
        if (c == 224 and b < 160 or c == 237 and b >= 160 or
                c == 240 and b < 144 or c == 244 and b >= 144):
            return False
        i += n
    return True


def builder_checks(sources):
    for x in (0, 127, 128, 2047, 2048, 0xd7ff, 0xe000, 0xffff, 65536, 0x10ffff):
        b = rune_bytes(x)
        require(b == chr(x).encode() and valid_utf8(b) and valid_utf8(b"A"*32+b), x)
        for k in range(1, len(b)):
            require(not valid_utf8(b[:k]), (x, k))
    for lead, second in product(range(128, 256), range(256)):
        b = bytes([lead, second]) + b"\x80" * (0 if lead < 224 else 1 if lead < 240 else 2)
        try:
            b.decode()
            ok = True
        except UnicodeDecodeError:
            ok = False
        require(ok == valid_utf8(b), b)
    # Overlapping first/last stores in the no-grow String append.
    for n in range(1, 66):
        raw = bytes(range(n))
        dst = bytearray(b"ab" + bytes(n))
        k = n if n == 1 or n > 64 else 1 << ((n-1).bit_length()-1)
        dst[2:2+k] = raw[:k]
        dst[2+n-k:2+n] = raw[n-k:]
        require(dst == b"ab"+raw, n)
    print("[OK] Rune widths, UTF-8 lead/second bytes, truncated inputs, split copy lengths 1..65")
    # Exercise the actual wrapping comparisons without allocating an array.
    # Check the relevant statements and overflow mode. A checked
    # implementation would reject the operation before capacity selection.
    src = sources[BUILDER]

    def wrap(n):
        return ((n-MIN) & UMAX) + MIN

    def chosen(cap, end, extra):
        return cap if cap-end >= extra else max(wrap(2*cap), wrap(end+extra))

    require(chosen(MAX-1, MAX-1, 1) == MAX, "doubling wrap must fall back to need")
    cap = end = 1 << 62
    extra = cap
    for fn, expression in (("appendGrowing", "let required = endIndex + len"),
                           ("expand", "if (newCapacity < this.endIndex + minCapacity)")):
        block = re.search(r"@OverflowWrapping\s+private func " + fn + r"\(.*?\n    }", src, re.S)
        if not (block and expression in block[0]):
            print(f"[FIXED] {BUILDER} {fn}: overflow guard updated")
            continue
        pos = block.start() + block[0].index(expression)
        line = 1 + src.count("\n", 0, pos)
        actual = chosen(cap, end, extra)
        if actual < end + extra:
            print(f"[FIND] {BUILDER}:{line} {fn}: endIndex=capacity=extra=2^62, "
                  f"required=2^63 wraps, selected capacity={actual}. Int64 model only.")



CASES = [(-1, "04", b"-001"), (1, "04.2", b"  01"), (1, "-3", b"1  "),
         (1, "+2", b"+1"), (15, "#3x", b"0xf")]
BUGS = {"grow": "Capacity", "copy": "Capacity", "rune": "Capacity", "reserve": "ReserveSpace",
        "alias": "View", "utf8": "Content", "precision": "Layout"}


def bfs(bug="none"):
    # Same six data fields as StringBuilderFormat.tla. The reserveOK monitor
    # is checked on each edge, so it need not be stored in the visited set.
    start = (b"", 0, 1, b"", b"", False)
    queue = deque([(start, ())])
    seen, covered = {start}, set()
    items = [("rune"+str(i), rune_bytes(ord(c)), c.encode()) for i, c in enumerate("Aé€😀", 1)]
    items.append(("slice", b"A\xc3\xa9", "Aé".encode()))
    for x, fmt, want in CASES:
        items.append(("format"+fmt, integer(x, fmt, bug == "precision").encode(), want))
    invalid = b"\xc3"
    if valid_utf8(invalid) or bug == "utf8":
        items.append(("badUtf8", invalid, b""))

    def edges(state):
        buf, used, cap, expected, snap, live = state
        for label, b, ref in items + [("self", buf, expected)]:
            need = used + len(b)
            if need > 5:
                continue
            bigger = need > cap
            new = cap
            if bigger:
                new = 2*cap if bug == "grow" else max(2*cap, need)
            prefix = b"" if bigger and bug == "copy" else buf
            length = used+1 if len(b) > 1 and bug == "rune" else need
            yield label, (prefix+b, length, new, expected+ref, snap, live and not bigger)
        for n in (-1, 0, 1, 3):
            bigger = cap-used < n
            target = n if bug == "reserve" else used+n
            new = max(cap+cap//2, target) if bigger else cap
            ok = new >= cap and new-used >= n and (bigger or new == cap)
            label = ("reserve" if bigger else "fits") if ok else "ReserveSpace"
            yield label, (buf, used, new, expected, snap, live and not bigger)
        for n in (0, 1, 32):
            if n <= 0:
                yield "rejectReset", state
                continue
            yield "reset"+str(n), (b"", 0, n, b"", snap, live and bug == "alias")
        if used <= 4:
            yield "toString", (buf, used, cap, expected, expected, True)
        else:
            yield "rejectLength", state
        if not valid_utf8(invalid) and bug != "utf8":
            yield "rejectUtf8", state

    while queue:
        state, path = queue.popleft()
        for label, nxt in edges(state):
            covered.add(label)
            buf, used, cap, expected, snap, live = nxt
            failure = None
            if not (0 <= used == len(buf) <= 5 and used <= cap and 1 <= cap <= 32):
                failure = "Capacity"
            elif buf != expected or not valid_utf8(buf):
                failure = "Content"
            elif len(snap) > 4 or live and not buf.startswith(snap):
                failure = "View"
            elif label == "ReserveSpace":
                failure = "ReserveSpace"
            if failure:
                trace = " -> ".join(path + (label,))
                require(failure == ("Content" if bug == "precision" else BUGS.get(bug)), (failure, trace, nxt))
                print(f"[NEG] {bug}: {failure} via {trace}")
                return None
            if nxt not in seen:
                seen.add(nxt)
                queue.append((nxt, path+(label,)))
    require(bug == "none", f"surviving mutant {bug}")
    required = {"self", "fits", "reserve", "reset1", "reset32", "rejectReset",
                "toString", "rejectLength", "rejectUtf8"}
    required.update(label for label, _, _ in items)
    require(covered == required, required ^ covered)
    print(f"[OK] Python BFS {len(seen)} distinct states, {len(covered)} actions")
    return len(seen)

def stein(x, y):
    if not x or not y:
        return x or y
    scale = 0
    while x != y:
        if x < y:
            x ^= y
            y ^= x
            x ^= y
        before = x+y
        if x & 1:
            if y & 1:
                y = (x-y) >> 1
                x -= y
            else:
                y >>= 1
        else:
            x >>= 1
            if not y & 1:
                y >>= 1
                scale += 1
        require(x > 0 and y > 0 and x+y < before, (x, y, scale))
    return x << scale


def gcd_lcm(x, y, width, signed):
    mask = (1 << width)-1
    limit = mask >> int(signed)
    low = -limit-1
    if signed and low in (x, y):
        g = None if x == y or not x or not y else stein(x & mask, y & mask)
    else:
        g = stein(abs(x), abs(y))
    if not x or not y:
        return g, 0
    if g is None:
        return g, None
    a = abs(x)//g
    if (signed and (a == -low or y == low)) or abs(y) > limit//a:
        return g, None
    return g, a*abs(y)


def ipow(x, e):
    if e == 0:
        return 1.
    if math.isnan(x):
        return math.nan
    if not x or math.isinf(x):
        value = math.inf if (x == 0) == (e < 0) else 0.
        return -value if bits(x) >> 63 and e & 1 else value
    mag = (-e if e < 0 else e) & UMAX
    tmp, mask = mag, 1
    for s in (32, 16, 8, 4, 2, 1):
        if tmp >= 1 << s:
            mask <<= s
            tmp >>= s
    require(mask == 1 << (mag.bit_length()-1), e)
    acc = x if e > 0 else 1./x
    mask >>= 1
    while mask:
        acc *= acc
        if mag & mask:
            acc = acc*x if e > 0 else acc/x
        mask >>= 1
    return acc


def math_checks(sources):
    def table(name):
        src = sources[MATH]
        m = re.search(r"var " + name + r": Array<Int64> = \[([^\]]+)\]", src)
        require(m, name)
        values = []
        for token in re.finditer(r"0x[0-9a-fA-F]+|\d+", m[1]):
            i = len(values)
            v = int(token[0], 0)
            ref = i.bit_count() if name == "poptab" else i.bit_length()
            if v != ref:
                line = src.count("\n", 0, m.start(1)+token.start()) + 1
                print(f"[FIND] {MATH}:{line} {name}[{i}]={v}, expected {ref}")
            values.append(v)
        require(len(values) == 256, (name, len(values)))
        return values

    pop, lengths = table("poptab"), table("uint8len")
    pop_ok = pop == [i.bit_count() for i in range(256)]
    lengths_ok = lengths == [i.bit_length() for i in range(256)]
    pairs = 0
    for width in (8, 16, 32, 64):
        mask = (1 << width)-1
        for signed in (False, True):
            hi = mask >> int(signed)
            lo = -hi-1 if signed else 0
            inputs = range(lo, hi+1) if width == 8 else {lo, lo+1, 0, 1, 2, 3, 8, hi//2, hi-1, hi}
            for x, y in product(inputs, repeat=2):
                want = tuple(v if v <= hi else None for v in (math.gcd(x, y), math.lcm(x, y)))
                require(gcd_lcm(x, y, width, signed) == want, (width, signed, x, y, want))
                pairs += 1
        values = set(range(256)) | {mask, mask-1}
        for j in range(width):
            values.update((1 << j, (1 << j)-1, mask ^ (1 << j)))
        for x in values:
            v, skip = x, 0
            for s in (32, 16, 8):
                if v >= (1 << s):
                    v >>= s
                    skip += s
            lz = width - skip - lengths[v]
            tz, low = (0 if x else width), x & -x
            while low > 1:
                low >>= 1
                tz += 1
            ones = sum(pop[(x >> i) & 255] for i in range(0, width, 8))
            require(tz == (width if not x else len(bin(x))-len(bin(x).rstrip("0"))), x)
            # The table entries are checked and reported independently above.
            if pop_ok:
                require(ones == x.bit_count(), (width, x, ones))
            if lengths_ok:
                require(lz == width-x.bit_length(), (width, x, lz))
            for d in range(-128, 128):
                k = d & (width-1)
                rot = ((x << k) | (x >> (width-k))) & mask if k else x
                inv = ((rot >> k) | (rot << (width-k))) & mask
                require(inv == x and rot.bit_count() == x.bit_count(), (width, x, d))
    for x in (0., -0., math.inf, -math.inf, math.nan, 1., -1., 2., -2., .5):
        for e in (*range(-10, 11), MIN, MAX):
            got = ipow(x, e)
            if math.isnan(x) and e:
                require(math.isnan(got), (x, e))
                continue
            if not x and e < 0:
                magnitude = math.inf
            else:
                try:
                    magnitude = abs(x)**e
                except OverflowError:
                    magnitude = math.inf
            want = -magnitude if math.copysign(1., x) < 0 and e % 2 else magnitude
            require(bits(got) == bits(want), (x, e, got, want))
    print(f"[OK] {pairs} gcd/lcm pairs including every Int8/UInt8 pair, bit tables, rotations and pow")


def tlc_command():
    tlc = shutil.which("tlc")
    if tlc:
        return [str(Path(tlc).absolute())]
    java = os.environ.get("JAVA") or shutil.which("java")
    if not java and os.environ.get("JAVA_HOME"):
        java = str(Path(os.environ["JAVA_HOME"]) / "bin/java")
    jar = os.environ.get("TLA2TOOLS_JAR")
    if jar and not Path(jar).is_file():
        raise FileNotFoundError(jar)
    paths = [Path(jar)] if jar else [HERE / "tla2tools.jar", Path("/usr/share/java/tla2tools.jar"),
                                     Path("/opt/tla2tools.jar"), Path("/usr/local/lib/tla2tools.jar")]
    for path in paths:
        if java and path.is_file():
            return [str(Path(shutil.which(java) or java).absolute()), "-XX:+UseParallelGC",
                    "-Xmx512m", "-cp", str(path.resolve()), "tlc2.TLC"]
    return None


def check_tlc(states, required, controls):
    cmd = tlc_command()
    if not cmd:
        require(not (required or controls), "TLC requested but unavailable")
        print("[SKIP] TLC unavailable (set JAVA and TLA2TOOLS_JAR, or put tlc on PATH)")
        return
    for bug in ("none",) + (tuple(BUGS) if controls else ()):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            wd = Path(tmp)
            for ext in (".tla", ".cfg"):
                name = MODEL + ext
                contents = (HERE/name).read_text()
                if ext == ".cfg":
                    contents = contents.replace('Bug = "none"', f'Bug = "{bug}"')
                (wd/name).write_text(contents)
            env = dict(os.environ, HOME=tmp, TMPDIR=tmp,
                       JAVA_TOOL_OPTIONS=f"-XX:-UsePerfData -Duser.home={tmp} -Djava.io.tmpdir={tmp}")
            p = subprocess.run(cmd + ["-workers", "1", "-metadir", "meta", MODEL],
                               cwd=wd, env=env, text=True, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, timeout=120)
            if bug == "none":
                count = re.search(r"([\d,]+) distinct states found, 0 states left", p.stdout)
                require(p.returncode == 0 and count and int(count[1].replace(",", "")) == states
                        and "No error has been found" in p.stdout, p.stdout)
                print(f"[OK] TLC {states} distinct states, agrees with BFS")
            else:
                hit = (re.search(r"Invariant (\w+) is violated", p.stdout) or
                       re.search(r"invariant of (\w+) is equal to FALSE", p.stdout))
                require(p.returncode != 0 and hit and hit[1] == BUGS[bug], p.stdout)
                print(f"[NEG] TLC {bug}: {hit[1]}")


def main():
    start = time.monotonic()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stdlib", type=Path, default=os.environ.get("STDLIB_ROOT") or DEFAULT)
    ap.add_argument("--require-tlc", action="store_true")
    ap.add_argument("--tlc-controls", action="store_true", help="also run the mutants under TLC")
    args = ap.parse_args()
    sources = source_checks(args.stdlib.resolve())
    conversion_checks()
    builder_checks(sources)
    states = bfs()
    for bug in BUGS:
        bfs(bug)
    math_checks(sources)
    smt.main()
    check_tlc(states, args.require_tlc, args.tlc_controls)
    print(f"[OK] verification complete in {time.monotonic()-start:.2f}s. [FIND] is non-blocking.")


if __name__ == "__main__":
    main()
