#!/usr/bin/env python3
"""Check source-pinned models of cangjie-runtime 114939eb29.

The Python transcriptions below cover the cjnative paths. Source fingerprints
prevent silently applying them to different implementations. @Intrinsic bodies
are outside stdlib. We verify the bindings and the arithmetic contracts, not
compiler lowering, generated instructions, or the floating point library.
Run with python3 -S to exercise the dependency-free path on a normal install.
"""
import argparse
import hashlib
import json
import math
import re
import sys
from itertools import product
from pathlib import Path

try:
    import z3
except ImportError:
    z3 = None

MIN = -(1 << 63)
MAX = (1 << 63) - 1
MASK = (1 << 64) - 1
NS = 10**9
ROOT = "stdlib/libs/std/"
TYPES = (("Int8", 8, True), ("Int64", 64, True), ("UInt64", 64, False))
OPS = ("Add", "Sub", "Mul", "Div", "Mod", "Neg")
HASHES = {
    "core/string.cj": "d5a554a3dc5db19e7424ff72368ebb19c3e503ed87e79bac85f05a07b12f1870",
    "core/string_common.cj": "baee62607126888328a85b01683e6e61e168dcc15d56e64361edcd9520ed0b44",
    "core/char_extension.cj": "0b2b9fbd4dc767c7927dc1e86730a90a38ce3f9ff32e519a889c483e4463b397",
    "core/duration.cj": "250166bda8d699925bb42c02370911d5bac94adcd76dd8214a29b91bd3b9b6c4",
    "math/math_funcs.cj": "b59a561c6453bc18ecfc07691629677187ec623315a773011d5a006d01958967",
    "math/math_funcs_cjnative.cj": "475306f2f34a103121fe890db6048eb2c649e2e90b65260cfa6d11727a1e7d65",
    "overflow/checked_op_cjnative.cj": "a195de2665973e97fca9402ecefec2973c8e0483d15b7bf869391fb3d4d95199",
    "overflow/wrapping_op.cj": "b6d07aa099ea30cc2c713e611b27702c3b110bac514adf4036255c9eabdf5876",
    "overflow/saturating_op.cj": "1abba9e5564f1476c001966ec863a9c86d901f7e8d529d26e7e0068384d3a34b",
    "time/constants.cj": "3c8dc9429597ead3ca4fce2a0dbb61ccd5df30553b4e9d46eded043d7a054aeb",
    "time/date_time.cj": "c1bbe440503ff6d46bd7bb9f42bf6bd379b1caa4a78ec5c0321e0dc9e5a78d03",
}


def require(ok, detail):
    if not ok:
        raise AssertionError(detail)


def sources(repo):
    manifest = json.loads(Path(__file__).with_name("anchors.json").read_text())
    require(manifest["suite"] == "llvm_smt/stdlib_core_math", "wrong suite")
    seen = set()
    for anchor in manifest["anchors"]:
        path = anchor["file"]
        key = path[len(ROOT):]
        require(path.startswith(ROOT) and key in HASHES and
                anchor["repo"] == "cangjie-runtime", path)
        src = (repo / path).read_text(encoding="utf8")
        require(hashlib.sha256(src.encode()).hexdigest() == HASHES[key],
                f"{path} differs from pinned 114939eb29, review the model before reusing it")
        seen.add(key)
        for sym in anchor["symbols"]:
            require(re.search(r"\b" + re.escape(sym) + r"\b", src), (path, sym))
        if key == "time/constants.cj":
            for name, table in (("DAYS_OF_MONTH", MONTH), ("DAYS_BEFORE", BEFORE)):
                literal = src.split(f"let {name}: Array<Int64> = ")[1].splitlines()[0]
                require(tuple(json.loads(literal)) == table, name)
        if key.startswith("overflow/"):
            mode = key.split("/")[-1].split("_")[0]
            for op in OPS:
                name = mode + op
                require(f"@Intrinsic\nfunc {name}<T>" in src, name)
                for typ, _, _ in TYPES:
                    block = src.split(f"extend {typ} <:")[1].split("\n}")[0]
                    args = "this" if op == "Neg" else "this, y"
                    body = block.split(f"func {name}(")[1].split("{")[1].split("}")[0]
                    require(body.strip() == f"{name}<{typ}>({args})", (name, typ))
    require(seen == HASHES.keys(), "incomplete anchor coverage")
    print(f"[SOURCE] {len(seen)} files match 114939eb29, 54 intrinsic bindings checked")


# 1. Model both the Bool and throwing paths in string_common.cj. Return
# widths, so a valid string of several scalars never counts as one scalar.
def cj_scan(data, throwing=False, allow_surrogate=False):
    widths = []
    i = 0
    while i < len(data):
        a = data[i]
        n = (1 if a < 128 else 0 if a < 192 else 2 if a < 224 else
             3 if a < 240 else 4 if a < 248 else 0)
        if not n or i + n > len(data):
            return None
        if n > 1:
            b = data[i + 1]
            if n == 2:
                if not a & 0x1e or b & 0xc0 != 0x80:
                    return None
            elif throwing:
                if any(t & 0xc0 != 0x80 for t in data[i + 1:i + n]):
                    return None
                if n == 3:
                    if (a & 15 == 0 and not b & 32) or (a & 15 == 13 and b & 32):
                        return None
                elif (a & 7 > 4 or (a & 7 == 0 and not b & 48)
                      or (a & 7 == 4 and b & 48)):
                    return None
            else:
                invalid = (b ^ 128) | (data[i + 2] ^ 128)
                if n == 4:
                    invalid |= data[i + 3] ^ 128
                if invalid & 0xc0:
                    return None
                if n == 3:
                    if ((a == 224 and b < 160) or
                            (a == 237 and b >= 160 and not allow_surrogate)):
                        return None
                elif a > 244 or (a == 240 and b < 144) or (a == 244 and b >= 144):
                    return None
        widths.append(n)
        i += n
    return widths


# RFC 3629 section 4 ABNF. (first min/max, second min/max, length).
RFC = ((0xc2, 0xdf, 128, 191, 2), (0xe0, 0xe0, 160, 191, 3),
       (0xe1, 0xec, 128, 191, 3), (0xed, 0xed, 128, 159, 3),
       (0xee, 0xef, 128, 191, 3), (0xf0, 0xf0, 144, 191, 4),
       (0xf1, 0xf3, 128, 191, 4), (0xf4, 0xf4, 128, 143, 4))


def rfc_scan(s):
    if not s:
        return []
    if s[0] < 128:
        n = 1
    else:
        for lo, hi, lower, upper, n in RFC:
            if (lo <= s[0] <= hi and len(s) >= n and lower <= s[1] <= upper
                    and all(128 <= b <= 191 for b in s[2:n])):
                break
        else:
            return None
    rest = rfc_scan(s[n:])
    return None if rest is None else [n] + rest


def encode(c):
    if c <= 0x7f:
        return bytes((c,))
    last = 128 | (c & 63)
    if c <= 0x7ff:
        return bytes((192 | (c >> 6 & 31), last))
    third = 128 | (c >> 6 & 63)
    if c <= 0xffff:
        return bytes((224 | (c >> 12 & 15), third, last))
    return bytes((240 | (c >> 18 & 7), 128 | (c >> 12 & 63), third, last))


def decode_valid(s):
    c = s[0] & (0, 127, 31, 15, 7)[len(s)]
    for b in s[1:]:
        c = (c << 6) | (b & 63)
    return c


def check_slices(s, widths):
    # A nonzero backing offset catches accidental use of absolute indices.
    raw = b"\xc2\xa2" + s + b"\xc2\xa2"
    size = len(s)
    bounds = {sum(widths[:i]) for i in range(len(widths) + 1)}
    indices = [MIN, -1, *range(size + 2), MAX]
    for i in indices:
        require(((i & MASK) < size) == (0 <= i < size), ("get", i))
        if 0 <= i < size:
            require(raw[2 + i] == s[i], ("byte index", i))
    for i, j, closed, step in product(indices, indices + [None], (False, True), (0, 1, 2)):
        end = size if j is None else j + closed
        u = MIN if end > MAX else end  # @OverflowWrapping end += 1
        ok = (step == 1 and 0 <= i <= u <= size
              and (i == size or raw[2 + i] >> 6 != 2)
              and (u == size or raw[2 + u] >> 6 != 2))
        want = step == 1 and i in bounds and end in bounds and i <= end
        require(ok == want, ("slice", s, i, j, closed, step))
        if ok:
            part = raw[2 + i:2 + u]
            require(part == s[i:end] and cj_scan(part) is not None, part)


def check_rune_count():
    # utf8RuneSize counts continuation bytes in 8 independent byte lanes.
    # Bit 7 of w & ~(w << 1) depends only on bits 7 and 6 of the same lane.
    high = 0x8080808080808080
    ones = 0x0101010101010101
    for lane, b in product(range(8), range(256)):
        w = b << (8*lane)
        flags = (w & ~(w << 1) & high) >> 7
        require(flags == (int(128 <= b < 192) << (8*lane)), (lane, b))
    # The accumulator is flushed after 28 words. Even the largest
    # prefix sum fits in one byte, so the multiply cannot carry across
    # lanes. Verify the horizontal sum on the basis and the maximum.
    require(28*8 < 256, "lane overflow")
    for acc in [1 << (8*i) for i in range(8)] + [28*ones]:
        require(((acc*ones & MASK) >> 56) == sum(acc.to_bytes(8, "little")), acc)


def proof_utf8():
    # Coarsest needed splits are on lead ranges and second-byte bands.
    # Each raw tail is observed only through its top two bits (and, for
    # byte 2, bits 4/5 when it is a continuation). Check homogeneity for
    # every byte including the throwing helpers' masked lead comparisons.
    cuts = (0, 128, 144, 160, 192, 194, 224, 225, 237, 238, 240, 241, 244, 245, 248, 256)

    def signature(b):
        return (tuple(b >= x for x in cuts), b >> 6 == 2,
                b & 30 == 0 if 192 <= b < 224 else None,
                (b & 15 == 0, b & 15 == 13) if 224 <= b < 240 else None,
                (b & 7 == 0, b & 7 == 4, b & 7 > 4) if 240 <= b < 248 else None,
                (bool(b & 32), bool(b & 48)) if b >> 6 == 2 else None)

    weight = {}
    for a, b in zip(cuts, cuts[1:]):
        require(all(signature(i) == signature(a) for i in range(a, b)), (a, b))
        weight[a] = b - a
    total = 0
    single = [0] * 5
    shapes = {(): b""}
    for n in range(1, 5):
        count = 0
        for s in product(weight, repeat=n):
            w = math.prod(weight[b] for b in s)
            count += w
            ref = rfc_scan(s)
            require(cj_scan(s) == ref == cj_scan(s, True), ("UTF-8", s, ref))
            if ref is not None:
                shapes[tuple(ref)] = bytes(s)
                if ref == [n]:
                    single[n] += w
        require(count == 256**n, ("pattern count", n))
        total += count
    require(single == [0, 128, 1920, 61440, 1048576], single)
    # An injective encoding into a set of the same cardinality is onto.
    # Thus the inverse identity covers every accepted single-scalar pattern.
    for cp in range(0x110000):
        if 0xd800 <= cp <= 0xdfff:
            continue
        s = encode(cp)
        require(s == chr(cp).encode("utf8") and decode_valid(s) == cp
                and cj_scan(s) == [len(s)], ("roundtrip", cp))
    check_rune_count()
    for widths, data in shapes.items():
        check_slices(data, widths)
    check_slices("a¢€😀z".encode(), [1, 2, 3, 4, 1])
    # The overlapping short ASCII loads in String.fromUtf8 must cover
    # exactly the view. Long loads are disjoint, in blocks of 32 or 8.
    for n in range(1, 32):
        block = 16 if n >= 16 else 8 if n >= 8 else 4 if n >= 4 else 0
        read = (set(range(block)) | set(range(n - block, n))
                if block else {0, n >> 1, n - 1})
        require(read == set(range(n)), ("ASCII loads", n))
    bad = bytes.fromhex("ed a0 80")
    require(cj_scan(bad, allow_surrogate=True) != rfc_scan(bad), "surrogate mutant survived")
    print(f"[PASS] utf8_boundary_roundtrip  {total:,} byte strings, {sum(single):,} scalars")
    print("[NEG] accepting U+D800 detected on ED A0 80")
    # utf8Size only classifies the lead byte. These can NEVER start an RFC scalar.
    for lead in (0xc0, 0xf5):
        width = 2 if lead < 224 else 3 if lead < 240 else 4
        if 192 <= lead < 248 and not any(lo <= lead <= hi for lo, hi, *_ in RFC):
            print(f"[FIND] {ROOT}core/char_extension.cj:111 Rune.utf8Size([{lead:#x}], 0)"
                  f" returns {width} for an impossible lead byte. String validation rejects it.")


# 2. Checked Mod follows quotient overflow (see the checkedMod examples
# in stdlib/doc/libs/std/overflow/overflow_package_api). Saturating Mod
# and wrapping Mod yield zero there. Division by zero throws in all modes.
def quot(x, y):
    return (-1 if (x < 0) != (y < 0) else 1) * (abs(x) // abs(y))


def bounds(w, signed):
    return (-(1 << (w - 1)), (1 << (w - 1)) - 1) if signed else (0, (1 << w) - 1)


def bv_policies(v, w, signed, mod_overflow=False):
    """Low word, saturation via discarded bits, checked value or None."""
    low = v & ((1 << w) - 1)
    high = v >> w
    fill = -1 if signed and low >> (w - 1) else 0
    wrapped = low + (fill << w)
    lo, hi = bounds(w, signed)
    sat = lo if high < fill else hi if high > fill else wrapped
    return wrapped, sat, None if high != fill or mod_overflow else wrapped


def specification(v, lo, hi, mod_overflow=False):
    return ((v - lo) % (hi - lo + 1) + lo, min(hi, max(lo, v)),
            v if lo <= v <= hi and not mod_overflow else None)


def division(x, y, w, signed, ignore_mod_overflow=False):
    # Exception is distinct from checked None. Test the magnitude before
    # division, including the unsigned magnitude of the signed minimum.
    a, b = abs(x), abs(y)
    if not b:
        raise ZeroDivisionError
    q, r = divmod(a, b)
    if (x < 0) != (y < 0):
        q = -q
    if x < 0:
        r = -r
    special = signed and x == -(1 << (w-1)) and y == -1
    return (bv_policies(q, w, signed),
            bv_policies(r, w, signed, special and not ignore_mod_overflow))


def exact_words(w, signed):
    """Finite affine proof for *all* operands, including the 64-bit types.

    Let v = H * 2**w + L be the unbounded mathematical result. Partition H
    by comparison to -1 and 0 and L by its sign bit. Within each rectangle
    the three policies have constant branches and values constant or affine
    in L. Euclidean reduction gives L or L-2**w since H contributes zero.
    Checking the extrema therefore certifies the entire rectangle. The
    product need not be enumerated, even unreachable wide values are covered.
    """
    lo, hi = bounds(w, signed)
    base = 1 << w
    half = base // 2
    for h0, h1 in ((-base, -2), (-1, -1), (0, 0), (1, base - 1)):
        for l0, l1 in ((0, half - 1), (half, base - 1)):
            fill = -1 if signed and l0 == half else 0
            v0, v1 = h0 * base + l0, h1 * base + l1
            require((v1 < lo and h1 < fill) or (v0 > hi and h0 > fill) or
                    (lo <= v0 <= v1 <= hi and h0 == h1 == fill), (v0, v1))
            for h, l in product((h0, h1), (l0, l1)):
                v = h * base + l
                require(bv_policies(v, w, signed) == specification(v, lo, hi), (w, v))
    # Bounds for +, -, *, unary - are attained at box vertices. The
    # largest signed quotient magnitude is |MIN| and requires |y|=1.
    # Split at MIN, -1, 0, +1 so this exceptional cell is a singleton.
    cells = [(0, 0), (1, 1), (2, hi)]
    if signed:
        cells += [(lo, lo), (lo + 1, -2), (-1, -1)]
    require(sum(b - a + 1 for a, b in cells) == base, "partition")
    for xs, ys in product(cells, repeat=2):
        for x, y in product(xs, ys):
            require(all(-base**2 <= v < base**2 for v in (x+y, x-y, x*y, -x)),
                    ("wide range", x, y))
        if ys == (0, 0):
            # The guard depends only on |y|. Its branch is independent of x.
            try:
                division(xs[0], 0, w, signed)
            except ZeroDivisionError:
                continue
            raise AssertionError("division by zero returned a value")
        qs = [quot(a, b) for a, b in product(xs, ys)]
        special = signed and xs == (lo, lo) and ys == (-1, -1)
        require((special and min(qs) == max(qs) == hi + 1) or
                (not special and lo <= min(qs) <= max(qs) <= hi), (xs, ys))
        # |r| < |y|, with the sign of x. At |y|=1 it is exactly zero.
        rmax = max(map(abs, ys)) - 1
        require(rmax <= hi and (not special or rmax == 0), ("rem", ys))
        if special:
            require(bv_policies(0, w, signed, True) == (0, 0, None), "checkedMod")


def concrete_words(w, signed):
    """Full Int8 enumeration and independent machine-word boundary checks."""
    lo, hi = bounds(w, signed)
    values = range(lo, hi + 1) if w == 8 else sorted({
        v for k in range(w + 1) for sign in (-1, 1) for d in (-1, 0, 1)
        if lo <= (v := sign * (1 << k) + d) <= hi})
    for x in values:
        require(bv_policies(-x, w, signed) == specification(-x, lo, hi), ("neg", x))
        for y in values:
            for v in (x + y, x - y, x * y):
                require(bv_policies(v, w, signed) == specification(v, lo, hi), (x, y, v))
            if y == 0:
                continue
            q = quot(x, y)
            r = x - y * q
            require(abs(r) < abs(y) and (not r or (r < 0) == (x < 0))
                    and division(x, y, w, signed) == (specification(q, lo, hi),
                                                      specification(r, lo, hi, q > hi)),
                    ("div/rem", x, y))


def prove_bv(name, *violations):
    s = z3.SolverFor("QF_BV")
    s.set("timeout", 15000)
    s.add(z3.Or(*violations))
    result = s.check()
    if result != z3.unsat:
        raise AssertionError((name, s.model() if result == z3.sat else s.reason_unknown()))


def prove_lia(name, constraints, *violations):
    s = z3.SolverFor("QF_LIA")
    s.set("timeout", 15000)
    s.add(*constraints)
    s.add(z3.Or(*violations))
    result = s.check()
    if result != z3.unsat:
        raise AssertionError((name, s.model() if result == z3.sat else s.reason_unknown()))


def smt_words(w, signed):
    """Quantifier-free counterexample queries. No bounded input sampling."""
    z = z3
    lo, hi = bounds(w, signed)
    x, y = z.BitVecs("x y", w)
    ext = z.SignExt if signed else z.ZeroExt
    low = lambda v: z.Extract(w - 1, 0, v)
    a, b = ext(w + 1, x), ext(w + 1, y)
    # 2w+1 signed bits fit unsigned products and negative differences.
    def compare(op, raw, exact, under, over):
        sat = z.If(under, lo, z.If(over, hi, raw))
        overflow = z.Or(under, over)
        clipped = z.If(exact < lo, lo, z.If(exact > hi, hi, exact))
        prove_bv((w, signed, op), raw != low(exact), ext(w + 1, sat) != clipped,
                 overflow != z.Or(exact < lo, exact > hi),
                 z.And(z.Not(overflow), ext(w + 1, raw) != exact))

    if signed:
        compare("add", x+y, a+b, z.And(x < 0, y < 0, x+y >= 0),
                z.And(x >= 0, y >= 0, x+y < 0))
        compare("sub", x-y, a-b, z.And(x < 0, y >= 0, x-y >= 0),
                z.And(x >= 0, y < 0, x-y < 0))
        compare("neg", -x, -a, False, x == lo)
    else:
        compare("add", x+y, a+b, False, z.ULT(x+y, x))
        compare("sub", x-y, a-b, z.ULT(x, y), False)
        compare("neg", -x, -a, x != 0, False)
    # Prove the low product projection separately when linear/simplified; the
    # high-word criterion holds for every 2w+1-bit p, hence for p = a*b.
    proj = z.simplify(low(a*b))
    if w <= 16 or proj.eq(x*y):
        prove_bv("mul projection", proj != x*y)
    p = z.BitVec("product", 2*w + 1)
    high = z.Extract(2*w, w, p)
    fill = z.If(low(p) < 0, z.BitVecVal(-1, w+1), z.BitVecVal(0, w+1)) if signed else 0
    compare("mul", low(p), p, high < fill, high > fill)

    # Full bit-blasted UDiv/SDiv/SRem equivalence on 8-bit words (fast on all
    # Z3 versions including Ubuntu 24.04's Z3 4.8.12); on 64-bit words prove the
    # exact division/remainder policy bounds in QF_LIA so SAT bit-blasting of
    # two 64-bit dividers never times out.
    if w <= 16:
        def operand(v, neg):
            return z.Concat(z.BitVecVal(neg, 1), z.Extract(w-2, 0, v)) if signed else v

        signs = (0, 1) if signed else (0,)
        for sx, sy in product(signs, repeat=2):
            u, v = operand(x, sx), operand(y, sy)
            ax, ay = -u if sx else u, -v if sy else v
            q, r = z.UDiv(ax, ay), z.URem(ax, ay)
            wide_q, wide_r = z.ZeroExt(1, q), z.ZeroExt(1, r)
            if sx != sy:
                wide_q = -wide_q
            if sx:
                wide_r = -wide_r
            native_q = u / v if signed else z.UDiv(u, v)
            native_r = z.SRem(u, v) if signed else z.URem(u, v)
            special = z.And(signed, u == lo, v == -1)
            prove_bv("div/rem raw", z.And(v != 0, z.Or(
                native_q != low(wide_q), native_r != low(wide_r))))
            prove_bv("div/rem magnitude bounds", z.And(v != 0, z.Or(
                z.UGT(q, ax), z.UGE(r, ay))))
            prove_bv("div/rem policies", z.And(v != 0, z.Or(
                special != z.Or(wide_q > hi, wide_q < lo),
                wide_r > hi, wide_r < lo,
                z.And(special, z.Or(wide_q != hi + 1, wide_r != 0)),
                z.And(z.Not(special), ext(1, low(wide_q)) != wide_q),
                ext(1, low(wide_r)) != wide_r,
                ext(1, z.If(special, hi, low(wide_q))) != z.If(wide_q > hi, hi, wide_q))))
            prove_bv("division guard", (ay == 0) != (v == 0), z.And(special, v == 0))
    else:
        xi, yi, qi, ri = z.Ints("xi yi qi ri")
        ax = z.If(xi < 0, -xi, xi)
        ay = z.If(yi < 0, -yi, yi)
        # Linear consequences of Euclidean division ax = ay*qi + ri, 0 <= ri < ay.
        constraints = [
            xi >= lo, xi <= hi, yi >= lo, yi <= hi, yi != 0,
            qi >= 0, qi <= ax, ri >= 0, ri < ay,
            z.Implies(ay == 1, z.And(qi == ax, ri == 0)),
            z.Implies(ay >= 2, 2 * qi <= ax),
        ]
        wide_q = z.If((xi < 0) != (yi < 0), -qi, qi)
        wide_r = z.If(xi < 0, -ri, ri)
        special = z.And(signed, xi == lo, yi == -1)
        wrap_q = z.If(wide_q > hi, lo, wide_q)
        sat_q = z.If(wide_q > hi, hi, wide_q)
        prove_lia(
            (w, signed, "div/rem policies"),
            constraints,
            special != z.Or(wide_q > hi, wide_q < lo),
            wide_r > hi, wide_r < lo,
            z.And(special, z.Or(wide_q != hi + 1, wide_r != 0)),
            z.And(z.Not(special), z.Or(wrap_q != wide_q, sat_q != wide_q)),
            z.And(special, z.Or(wrap_q != lo, sat_q != hi)),
        )


def stein(x, y):
    if not x or not y:
        return x or y
    shift = 0
    while x != y:
        if x < y:
            x, y = y, x
        if x & 1:
            if y & 1:
                y = (x - y) >> 1
                x -= y
            else:
                y >>= 1
        else:
            x >>= 1
            if not y & 1:
                y >>= 1
                shift += 1
    return x << shift


def cj_gcd_lcm(x, y, w, signed):
    lo, hi = bounds(w, signed)
    mask = (1 << w) - 1
    if signed and lo in (x, y):
        g = None if x == y or not x or not y else stein(x & mask, y & mask)
    else:
        g = stein(abs(x), abs(y))
    if not x or not y:
        return g, 0
    if g is None:
        return None, None
    a = quot(x, g)
    if (signed and lo in (a, y)) or abs(y) > hi // abs(a):
        return g, None
    return g, abs(a) * abs(y)


def cj_pow(base, e):
    if not e:
        return 1.0
    if math.isnan(base):
        return math.nan
    if base == 0 or math.isinf(base):
        mag = math.inf if (base == 0) == (e < 0) else 0.0
        return math.copysign(mag, base) if e & 1 else mag
    magnitude = e if e > 0 else (-(e & MASK)) & MASK
    mask, tmp = 1, magnitude
    for shift in (32, 16, 8, 4, 2, 1):
        if tmp >= 1 << shift:
            mask <<= shift
            tmp >>= shift
    require(mask <= abs(e) < 2 * mask, ("pow MSB", e))
    acc = base if e > 0 else 1.0 / base
    mask >>= 1
    while mask:
        acc *= acc
        if magnitude & mask:
            acc = acc * base if e > 0 else acc / base
        mask >>= 1
    return acc


def same_fp(x, y):
    return (math.isnan(x) and math.isnan(y)) or x.hex() == y.hex()


def math_boundaries():
    for _, w, signed in TYPES:
        lo, hi = bounds(w, signed)
        points = range(lo, hi+1) if w == 8 else {
            i for i in (lo, lo+1, lo+2, -12, -3, -2, -1, 0, 1, 2, 3, 12,
                        1 << 32, 1 << 62, hi-2, hi-1, hi) if lo <= i <= hi}
        for x, y in product(points, repeat=2):
            g = math.gcd(x, y)
            lcm = abs(x*y) // g if g else 0
            require(cj_gcd_lcm(x, y, w, signed) ==
                    (g if g <= hi else None, lcm if lcm <= hi else None),
                    ("gcd/lcm", w, x, y))
    # Exact power-of-two references avoid rounding the exponent to Float64
    # (which would lose the low parity bit next to Int64.Min).
    for e in (MIN, MIN+1, -1075, -1074, -1024, -3, -1, 0, 1, 2, 3, 1023, 1024, MAX):
        for k, sign in product((-1, 0, 1), (-1.0, 1.0)):
            n = k * e
            mag = 0.0 if n < -1074 else math.inf if n > 1023 else math.ldexp(1.0, n)
            base = math.ldexp(sign, k)
            require(same_fp(cj_pow(base, e), mag * sign if e & 1 else mag), (base, e))
        for base in (0.0, -0.0, math.inf, -math.inf, math.nan):
            # Reduce the exponent to its sign and parity for special bases.
            n = 0 if not e else (1 if e & 1 else 2) * (1 if e > 0 else -1)
            ref = (math.copysign(math.inf, base if n == -1 else 1.0)
                   if base == 0 and e < 0 else math.pow(base, n))
            require(same_fp(cj_pow(base, e), ref), (base, e))
    for arg, want in ((-math.inf, None), (-1., None), (-0., -0.), (0., 0.),
                      (2.0**-1074, 2.0**-537), (4., 2.), (2.0**1022, 2.0**511),
                      (math.inf, math.inf), (math.nan, math.nan)):
        got = None if arg < 0 else math.sqrt(arg)  # intrinsicSqrt contract
        require(got is None if want is None else same_fp(got, want), ("sqrt", arg))


def proof_overflow():
    for name, w, signed in TYPES:
        exact_words(w, signed)
        concrete_words(w, signed)
        if z3 is not None:
            smt_words(w, signed)
    math_boundaries()
    # Mutate checkedMod to ignore quotient overflow. The remainder still fits.
    mutant = division(MIN, -1, 64, True, ignore_mod_overflow=True)
    require(mutant[1] != specification(0, MIN, MAX, True), "checkedMod mutant survived")
    if z3 is not None:
        smt_words(8, False)
        x, y = z3.BitVecs("dividend divisor", 64)
        s = z3.SolverFor("QF_BV")
        s.set("timeout", 15000)
        s.add(x == MIN, y == -1, z3.SRem(x, y) == 0,
              z3.SignExt(1, x) / z3.SignExt(1, y) > MAX)
        require(s.check() == z3.sat, "missing SMT witness for checkedMod")
    backend = "exact Python + Z3 " + z3.get_version_string() if z3 is not None else "exact Python"
    print(f"[PASS] overflow_math  {backend}, 54 policies, gcd/lcm and pow/sqrt boundaries")
    print("[NEG] remainder-only checkedMod detected at Int64.Min % -1 (Some(0) vs None)")


# 3. Whole UTC days. Internal seconds count from AD 1, Unix days from 1970.
BEFORE = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334, 365)
MONTH = (0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
DAY = 86400
YEAR_LIMIT = 999999999
CYCLE = 146097


def leap(y):
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


def ad1_to_year(y):
    n = y - 1
    return n*365 + n//4 - n//100 + n//400


UNIX = ad1_to_year(1970)
AD_END = ad1_to_year(YEAR_LIMIT) + 365
AD_MIN = -AD_END - 366


def epoch(y, m, d, is_leap=leap):
    start = (ad1_to_year(y) if y > 0 else -366 if y == 0
             else -ad1_to_year(1-y) - 366)
    offset = BEFORE[m-1] + d - 1 + (m > 2 and is_leap(y))
    return ((start - UNIX)*DAY + offset*DAY) // DAY


def civil(day):
    sec = (day + UNIX)*DAY
    year = 1
    if sec < 0:
        sec -= AD_MIN*DAY
        year = -YEAR_LIMIT
    days = sec // DAY
    times, days = divmod(days, CYCLE)
    year += 400*times
    times = days // 36524
    times -= times >> 2
    year += 100*times
    days -= 36524*times
    times, days = divmod(days, 1461)
    year += 4*times
    times = days // 365
    times -= times >> 2
    year += times
    days -= times*365
    if leap(year):
        if days == BEFORE[2]:
            return year, 2, 29
        if days > BEFORE[2]:
            days -= 1
    for i, boundary in enumerate(BEFORE):
        if days == boundary:
            return year, i+1, 1
        if days < boundary:
            return year, i, days - BEFORE[i-1] + 1
    raise AssertionError(("getDate", year, days))


def march_epoch(y, m, d):
    # Independent March-based Gregorian formula with floor division.
    y -= m <= 2
    mp = (m + 9) % 12
    return 365*y + y//4 - y//100 + y//400 + (153*mp + 2)//5 + d - 719469


def check_calendar():
    require(UNIX == 719162 and AD_MIN == -2500000*CYCLE, "calendar constants")
    require(MIN < AD_MIN*DAY < AD_END*DAY < MAX, "second range")
    # Away from the change of AD origin, y -> y+400 adds exactly
    # 365*400 + 100 - 4 + 1 days in both forward branches. In the inverse
    # only the leading 400-year quotient changes. Both origins are 1 mod
    # 400. Cover each residue, the origin change, and both clipped ends.
    count = 0
    for first, last in ((-YEAR_LIMIT, -YEAR_LIMIT+1), (-400, 400),
                        (1800, 2200), (YEAR_LIMIT-1, YEAR_LIMIT)):
        expected = march_epoch(first, 1, 1)
        for y in range(first, last+1):
            require(epoch(y+400, 1, 1) - epoch(y, 1, 1) == CYCLE, y)
            for m in range(1, 13):
                ny, nm = (y+1, 1) if m == 12 else (y, m+1)
                length = march_epoch(ny, nm, 1) - march_epoch(y, m, 1)
                require(MONTH[m] + (m == 2 and leap(y)) == length, (y, m))
                for d in range(1, length+1):
                    # No holes or duplicates: each next civil date must
                    # map to exactly the next integer, in both directions.
                    require(epoch(y, m, d) == expected and civil(expected) == (y, m, d),
                            ("UTC day", y, m, d, expected))
                    expected += 1
                    count += 1
                # addMonths uses truncating division plus a one-based fixup.
                for n in (-13, -12, -1, 0, 1, 12, 13):
                    q = quot(m+n, 12)
                    r = m+n-12*q
                    ay, am = y+q-(r < 1), r+12*(r < 1)
                    ad = min(length, MONTH[am] + (am == 2 and leap(ay)))
                    require(1 <= am <= 12 and 12*ay+am == 12*y+m+n and
                            ad == min(length, march_epoch(ay+(am == 12), am%12+1, 1)
                                      - march_epoch(ay, am, 1)), ("addMonths", y, m, n))
                for n in (-1, 1, 4, 100, 400):
                    adj = leap(y) and BEFORE[m-1] + length + (m > 2) == 60 and not leap(y+n)
                    require(length - adj == min(length, MONTH[m] + (m == 2 and leap(y+n))),
                            ("addYears", y, m, n))
        require(expected == march_epoch(last+1, 1, 1), "block end")
    require(epoch(-YEAR_LIMIT, 1, 1) == AD_MIN-UNIX and
            epoch(YEAR_LIMIT, 12, 31) == AD_END-UNIX-1, "calendar range")
    mutant = epoch(1900, 3, 1, lambda y: y % 4 == 0)
    require(mutant != march_epoch(1900, 3, 1), "century mutant survived")
    return count


def duration_guard(x, y, cb, subtract):
    if subtract:
        if y > 0:
            return x < (MIN + y) + cb
        if y < 0:
            return x > MAX + (y + cb)
        return cb != 0 and x == MIN
    if y > 0:
        return x > MAX - y - cb
    if y < 0:
        return x < MIN - (y + cb)
    return cb != 0 and x == MAX


def duration_op(left, right, subtract):
    x, a = left
    y, b = right
    if (y | b) == 0:
        return left
    if subtract:
        ns = a - b
        borrow = 1 if ns < 0 else 0
        if borrow:
            ns += NS
        if duration_guard(x, y, borrow, True):
            return None
        sec = x - (y + borrow) if y < 0 else (x - y) - borrow
        return (sec, ns)
    ns = a + b
    carry = 1 if ns >= NS else 0
    if carry:
        ns -= NS
    if duration_guard(x, y, carry, False):
        return None
    sec = x + (y + carry) if y < 0 else (x + y) + carry
    return (sec, ns)


def total(t):
    return t[0]*NS + t[1]


def duration_laws():
    # Duration.compare compares seconds first. The difference of two
    # canonical fractions is strictly smaller than one second. Thus even
    # adjacent seconds dominate it. Equal seconds compare by ns alone.
    for ds in ((MIN-MAX, -1), (0, 0), (1, MAX-MIN)):
        for dn in ((1-NS, -1), (0, 0), (1, NS-1)):
            for s, n in product(ds, dn):
                require(((s, n) > (0, 0)) == (s*NS+n > 0)
                        and ((s, n) < (0, 0)) == (s*NS+n < 0), ("compare", s, n))
    # Exact partition by every guard threshold in raw seconds, nanos, and carry/borrow.
    # For fixed sign of y and carry/borrow cb in {0, 1}, every branch is affine
    # on the resulting rectangles. With carry/borrow integrated into isSumOverflow
    # and checkSub (114939eb29), there are ZERO false-positive overflow exceptions.
    sec_cells = ((2*MIN, MIN-2), (MIN-1,), (MIN,), (MIN+1, MAX-1),
                 (MAX,), (MAX+1,), (MAX+2, 2*MAX+1))
    for sub in (False, True):
        fractions = ((1-NS, -1), (0, NS-1)) if sub else ((0, NS-1), (NS, 2*NS-2))
        for sc, nc, ysign in product(sec_cells, fractions, (-1, 0, 1)):
            for raw, n in product(sc, nc):
                x = raw + ysign if sub else raw - ysign
                if not MIN <= x <= MAX:
                    continue
                cb = int(n < 0) if sub else int(n >= NS)
                blocked = duration_guard(x, ysign, cb, sub)
                want = divmod(raw*NS+n, NS)
                fits = MIN <= want[0] <= MAX
                if blocked:
                    got = None
                else:
                    sec = (x - (ysign + cb) if ysign < 0 else (x - ysign) - cb) if sub else (
                        x + (ysign + cb) if ysign < 0 else (x + ysign) + cb)
                    ns = n + NS if (sub and cb) else n - NS if (not sub and cb) else n
                    got = (sec, ns)
                require(got == (want if fits else None), ("duration", sub, raw, n, ysign))
    if z3 is not None:
        duration_smt()


def duration_smt():
    z = z3
    a, b, c, d, u, v = z.Ints("a b c d u v")
    s = z.SolverFor("QF_LIA")
    s.set("timeout", 15000)
    for x, n in ((a, b), (c, d), (u, v)):
        s.add(x >= MIN, x <= MAX, n >= 0, n < NS)

    def lt(x, n, y, m):
        return z.Or(x < y, z.And(x == y, n < m))

    def translate(x, n, sub):
        r = n - v if sub else n + v
        cb = z.If(r < 0, 1, 0) if sub else z.If(r >= NS, 1, 0)
        ns = r + cb * NS if sub else r - cb * NS
        if sub:
            blocked = z.If(u > 0, x < (MIN + u) + cb,
                           z.If(u < 0, x > MAX + (u + cb), z.And(cb != 0, x == MIN)))
            sec = z.If(u < 0, x - (u + cb), (x - u) - cb)
        else:
            blocked = z.If(u > 0, x > MAX - u - cb,
                           z.If(u < 0, x < MIN - (u + cb), z.And(cb != 0, x == MAX)))
            sec = z.If(u < 0, x + (u + cb), (x + u) + cb)
        return sec, ns, z.Not(blocked)

    ordered = lt(a, b, c, d)
    errors = [ordered != (a*NS+b < c*NS+d)]
    for sub in (False, True):
        x, n, ok = translate(a, b, sub)
        y, m, ok2 = translate(c, d, sub)
        exact = a*NS + b + (-1 if sub else 1)*(u*NS+v)
        fits = z.And(exact >= MIN * NS, exact <= MAX * NS + (NS - 1))
        errors += [ok != fits,
                   z.And(ok, z.Or(x*NS+n != exact, x < MIN, x > MAX, n < 0, n >= NS)),
                   z.And(ok, ok2, ordered != lt(x, n, y, m))]
    s.add(z.Or(*errors))
    result = s.check()
    require(result == z.unsat, s.model() if result == z.sat else result)


def float_duration_guard(left, op, value):
    """First matching branch of the two Float64 overloads (fixed in 114939eb29)."""
    if op == "/" and value == 0.0:
        return "IllegalArgumentException"
    if value != value:
        return "IllegalArgumentException"
    if left == (0, 0) or (op == "*" and value == 0.0):
        return "Zero"
    if value == 1.0:
        return "this"
    return "compute"


def duration_probes():
    # Verify previously found boundary bugs are now fixed on 114939eb29.
    path = ROOT + "core/duration.cj"
    cases = (
        (False, (MIN, 1), (-1, NS-1), "carry cancels seconds underflow"),
        (True, (MIN+1, 0), (1, 0), "equality at Min"),
        (True, (MAX-1, NS-1), (-1, 0), "equality at Max"),
        (True, (MAX, 0), (-1, NS-1), "borrow cancels seconds overflow"),
    )
    for sub, a, b, why in cases:
        exact = divmod(total(a) + (-1 if sub else 1)*total(b), NS)
        got = duration_op(a, b, sub)
        require(got == exact, ("fixed Duration boundary regression", sub, a, b, why, got, exact))

    # Float overloads now validate divisor/NaN before returning early for Zero.
    for op, value in (("/", 0.0), ("/", math.nan), ("*", math.nan)):
        require(float_duration_guard((0, 0), op, value) == "IllegalArgumentException",
                ("fixed Duration float guard regression", op, value))

    # getResult now computes scaled subUnit = nanosecond * div / NS_PER_SEC before bound checks.
    for unit, factor in (("Milliseconds", 1000), ("Microseconds", 1000000)):
        sec, ns = MAX // factor, 1000000
        sub_unit = ns * factor // NS
        expected = (sec*NS + ns)*factor // NS
        require(not (sec > (MAX - sub_unit) // factor) and sec * factor + sub_unit == expected,
                ("fixed Duration.getResult regression", unit, sec, ns, expected))


def proof_calendar():
    count = check_calendar()
    duration_laws()
    print(f"[PASS] calendar_duration  {count:,} UTC dates, 400-year periodicity,"
          " Duration comparison and strict translation order on successful calls")
    print("[NEG] leap-every-four-years mutant detected on 1900-03-01")
    duration_probes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdlib", type=Path, metavar="DIR",
                        default=Path("/root/cj_build/wt_009_stdlib"),
                        help="cangjie-runtime checkout containing stdlib/libs/std")
    args = parser.parse_args()
    sources(args.stdlib)
    proof_utf8()
    proof_overflow()
    proof_calendar()
    print("[PASS] 3 proofs and 3 negative controls. [FIND] probes are non-fatal.")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, OSError, ValueError, KeyError, IndexError) as error:
        sys.exit(f"[FAIL] {error}")
