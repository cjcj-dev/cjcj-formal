#!/usr/bin/env python3
"""Prove arithmetic lemmas by refutation. Every query has a 15 s timeout.

Run directly with python3 and z3-solver. Fixed divisors in integer formulas
and byte operations in bit-vectors avoid variable-width division circuits.
"""
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
try:
    import z3 as z
except ModuleNotFoundError:
    # The shared build image keeps z3-solver in a separate virtualenv.
    cache = Path("/tmp/cjcj_ext_tools")
    if cache.is_dir() and not cache.is_symlink() and cache.stat().st_uid == os.getuid():
        sys.path.extend(map(str, cache.glob("v/lib/python*/site-packages")))
    import z3 as z

U = 1 << 64
H = 1 << 63
MODES = ("HalfEven", "HalfUp", "Ceiling", "Floor", "Down")


def prove(name, domain, claim):
    solver = z.Solver()
    solver.set(timeout=15000)
    solver.add(domain)
    status = solver.check()
    if status != z.sat:
        raise AssertionError(f"{name}: empty or unknown domain ({status})")
    solver.add(z.Not(claim))
    status = solver.check()
    if status != z.unsat:
        why = solver.model() if status == z.sat else solver.reason_unknown()
        raise AssertionError(f"{name}: {status} {why}")


def sign_and_bytes():
    x, mag = z.Ints("x magnitude")
    neg = z.Bool("negative")
    val = z.If(neg, -mag, mag)
    prove("canonical sign/magnitude", z.And(mag >= 0, z.Implies(neg, mag != 0)),
          z.And(z.Abs(val) == mag, (val < 0) == neg))
    prove("split low UInt64", True,
          z.If(x < 0, -1, 1) * ((z.Abs(x) / U) * U + z.Abs(x) % U) == x)
    # Unsigned subtraction in formatIntFast, including the signed minimum.
    raw = x % U
    magnitude = z.If(x < 0, (-raw) % U, raw)
    prove("Int64.Min formatting", z.And(x >= -H, x < H),
          z.And(magnitude == z.Abs(x), magnitude <= H,
                (magnitude == H) == (x == -H)))

    def complement(octets):
        carry = z.BitVecVal(1, 9)
        out = []
        for byte in reversed(octets):
            total = z.ZeroExt(1, ~byte) + carry
            out.append(z.Extract(7, 0, total))
            carry = z.LShR(total, 8)
        return out[::-1]

    # Model minimal signed width selection separately from compToMag.
    # This checks the correct width contract, including -128. The large
    # limb branch that can violate this precondition is probed in Python.
    word = z.BitVec("signedWord", 24)
    magnitude = z.If(word < 0, -word, word)
    for n in (1, 2, 3):
        bits = 8*n
        bound = 1 << (bits-1)
        fits = z.If(word < 0, z.ULE(magnitude, bound), z.ULT(magnitude, bound))
        small = z.Extract(bits-1, 0, word)
        prove(f"width {n}", True, fits == (z.SignExt(24-bits, small) == word))
        ms = [z.Extract(i+7, i, magnitude) for i in reversed(range(0, bits, 8))]
        bs = [z.If(word < 0, b, a) for a, b in zip(ms, complement(ms))]
        minus = bs[0] < 0
        recovered = [z.If(minus, b, a) for a, b in zip(bs, complement(bs))]
        m = z.ZeroExt(24-bits, z.Concat(*recovered) if n > 1 else recovered[0])
        prove(f"{n}-byte roundtrip", fits,
              z.And(minus == (word < 0), m == magnitude, z.If(minus, -m, m) == word))
    for k in [0, 1, 7, 31, 32, 63, 64, 95]:
        d = 1 << k
        right = z.If(x < 0, -(((-x-1) / d) + 1), x / d)
        prove(f"arithmetic shift {k}", True, z.And(right*d <= x, x < (right+1)*d))


def limbs():
    # One paired schoolbook iteration. Abstract p0 and p1 by their exact
    # low/high halves. c0 + B*c1 is the incoming carry across iterations.
    b = 1 << 32
    lo, hi, lo1, hi1, dst, c0, c1 = z.Ints("lo hi lo1 hi1 dst c0 c1")
    domain = z.And(*[z.And(0 <= i, i < b) for i in (lo, hi, lo1, hi1, dst, c1)],
                   0 <= c0, c0 <= 3*b+1)
    t = lo + dst + c0
    next0 = c1 + hi + lo1 + t/b
    full = (lo + hi*b) + b*(lo1 + hi1*b) + dst + c0 + b*c1
    prove("paired schoolbook carry", domain,
          z.And(t < U, next0 <= 3*b+1, full == t%b + b*(next0+b*hi1)))
    a, h, u, w = z.Ints("a h u w")
    cross = (a+h)*(u+w)-a*u-h*w
    # Polynomial identity, no nonlinear quotient or remainder.
    prove("Karatsuba recomposition", True,
          z.simplify(a*u+b*cross+b*b*h*w == (a+b*h)*(u+b*w), som=True))
    q, r, d = z.Ints("q r d")
    for sign in (-1, 1):
        prove("Euclidean correction", z.And(d > 0, r < 0, r > -d),
              z.And(q*(sign*d)+r == (q-sign)*(sign*d)+(r+d),
                    r+d >= 0, r+d < d))


def round_magnitude(q, r, d, mode):
    # Signed truncating quotient and remainder let us express the order
    # of two numerators lexicographically without multiplying q by d.
    twice = 2*z.Abs(r)
    carry = {
        "HalfEven": z.Or(twice > d, z.And(twice == d, q % 2 == 1)),
        "HalfUp": twice >= d, "Floor": r < 0, "Ceiling": r > 0,
        "Down": False,
    }[mode]
    return q + z.If(z.And(r != 0, carry), z.If(r < 0, -1, 1), 0)


def rounding():
    q, r, p, s, d = z.Ints("q r p s divisor")

    def valid(a, b):
        return z.And(z.Abs(b) < d, z.Or(a >= 0, b <= 0), z.Or(a <= 0, b >= 0))

    for mode in MODES:
        out = round_magnitude(q, r, d, mode)
        other = round_magnitude(p, s, d, mode)
        prove(mode + " monotone", z.And(d > 0, valid(q, r), valid(p, s),
                                        z.Or(q < p, z.And(q == p, r <= s))), out <= other)
        error = z.If(out > q, d, z.If(out < q, -d, 0)) - r
        nearest = 2*z.Abs(error)
        spec = {
            "HalfEven": z.And(nearest <= d, z.Implies(nearest == d, out%2 == 0)),
            "HalfUp": z.And(nearest <= d, z.Implies(nearest == d, z.Abs(out) > z.Abs(q))),
            "Floor": z.And(-d < error, error <= 0),
            "Ceiling": z.And(0 <= error, error < d),
            "Down": out == q,
        }[mode]
        prove(mode + " rounding", z.And(d > 0, valid(q, r)),
              z.And(z.Abs(out-q) <= 1, spec))


def scales_and_conversions():
    x, y, a, b = z.Ints("x y scaleA scaleB")
    half = 1 << 31
    i32 = lambda n: z.And(-half <= n, n < half)
    for n in (a+b, a-b, z.Abs(a-b)):
        narrowed = (n+half) % (2*half) - half
        prove("Int32 scale guard", z.And(i32(a), i32(b)), (narrowed == n) == i32(n))
    for sa in range(-2, 3):
        for sb in range(-2, 3):
            top = max(sa, sb)
            left, right = x * 10**(top-sa), y * 10**(top-sb)
            xa, yb = x * 10**(2-sa), y * 10**(2-sb)
            prove("scale alignment", True, z.simplify(z.And(
                (left+right)*10**(2-top) == xa+yb, (left-right)*10**(2-top) == xa-yb,
                x*y*10**(4-sa-sb) == xa*yb), som=True))
    # For any truncated integer x the high limb array is empty iff the
    # absolute value fits one word. Include wrapping and saturating paths.
    mag = z.Abs(x)
    low = mag % U
    wrapped = z.If(x < 0, U-1-((low-1) % U), low)
    for lo, hi in ((-H, H-1), (0, U-1)):
        allowed = z.And(mag / U == 0, z.If(x < 0, low <= -lo, low <= hi))
        sat = z.If(allowed, x, z.If(x < 0, lo, hi))
        prove("integer overflow strategies", True,
              z.And(allowed == z.And(lo <= x, x <= hi), wrapped == x % U,
                    sat == z.If(x < lo, lo, z.If(x > hi, hi, x))))
    for scale in (-64, -63, -20, -19, -1, 0, 1, 2, 19, 20, 64):
        den = 10**max(0, scale)
        num = x * 10**max(0, -scale)
        mag = z.Abs(num) / den
        value = z.If(num < 0, -mag, mag)
        # Decimal returns 0 before the sign test when only a fraction remains.
        zero = z.Abs(num) < den
        empty = mag < U
        signed = z.Or(zero, z.And(scale > -64, empty, z.If(num < 0, mag <= H, mag < H)))
        unsigned = z.Or(zero, z.And(scale > -64, empty, num >= 0))
        prove(f"conversion at scale {scale}", True,
              z.And(signed == z.And(-H <= value, value < H),
                    unsigned == z.And(0 <= value, value < U),
                    z.Implies(scale <= -64, value % U == 0)))


def radix():
    # Lowercase canonical words only. Parsing also accepts aliases. Prove
    # both inverse steps and strict descent for induction on digit count.
    x, d, lim = z.Ints("prefix digit limit")
    ch = z.If(d < 10, 48+d, 97+d-10)
    decode = z.If(z.And(ch >= 48, ch <= 57), ch-48, ch-97+10)
    prove("alphabet inverse", z.And(d >= 0, d < 36), decode == d)
    for b in range(2, 37):
        q, r = x/b, x % b
        prove(f"parse(format) base {b}", x >= 0,
              z.And(q*b+r == x, 0 <= r, r < b, q >= 0,
                    z.Implies(x > 0, q < x), z.Implies(x < b, r == x)))
        n = x*b+d
        guard = z.And(x <= lim/b, lim-x*b >= d)
        prove(f"format(parse) base {b}", z.And(x >= 0, lim >= 0, 0 <= d, d < b),
              z.And(n/b == x, n%b == d, guard == (n <= lim)))
        # Compose the two loops on every signed or unsigned byte. Leading
        # unused positions are zero, the identity for an empty prefix.
        rest = z.Abs(x)
        emitted = []
        for _ in range(8):
            emitted.append(rest % b)
            rest = rest / b
        parsed = 0
        for digit in reversed(emitted):
            parsed = parsed*b+digit
        prove(f"signed radix word base {b}", z.And(-128 <= x, x <= 255),
              z.And(rest == 0, z.If(x < 0, -parsed, parsed) == x))


def format_and_sort():
    w, p, digits, extra = z.Ints("width precision digits extra")
    zero = z.Bool("zeroFlag")
    maximum = lambda x, y: z.If(x > y, x, y)
    count = maximum(digits, z.If(z.And(zero, p == -1), w-extra, p))
    body = count+extra
    size = maximum(w, body)
    prove("formatIntFast padding", z.And(-1 <= w, w <= 100000, -1 <= p, p <= 100000,
                                         1 <= digits, digits <= 64, 0 <= extra, extra <= 3),
          z.And(size >= w, size <= 100003, size-body >= 0, count >= digits))
    m, e = z.Ints("mantissa exp10")
    prove("float decimal fast path", z.And(0 <= m, m < 10**19, -342 <= e, e <= 308),
          z.And(m < U, e+342 >= 0, e+342 < 651,
                z.Implies(z.And(m <= 9007199254740991, -22 <= e, e <= 22),
                          z.And(m < 2**53, z.Abs(e) < 23))))
    prove("fixed small scaling", z.And(0 <= m, m < 2**53), m*625 < H)
    # finishFloatFormatFromBytes. A fixed finite Float64 has at most
    # 309 whole digits, a decimal point, and 350 fractional digits.
    neg, plus, left = z.Bools("negative plus left")
    sign = z.If(z.Or(neg, plus), 1, 0)
    payload = digits + z.If(p > 0, p+1, 0)
    zeros = z.If(zero, maximum(0, w-payload-z.If(neg, 1, 0)), 0)
    body = sign+zeros+payload
    pad = maximum(0, w-body)
    pos = z.If(left, 0, pad)+sign+zeros
    prove("fixed float padding", z.And(-1 <= w, w <= 100000, 0 <= p, p <= 350,
                                      1 <= digits, digits <= 309,
                                      z.AtMost(zero, plus, left, 1)),
          z.And(payload+sign < 1024, pos >= 0, pos+payload <= body+pad,
                body+pad == maximum(w, payload+sign), body+pad <= 100000))
    prove("format width/precision accumulation",
          z.And(0 <= w, w < H, 0 <= digits, digits <= 9),
          (w <= (H-1-digits)/10) == (10*w+digits < H))
    a, b, c = z.Ints("keyA keyB keyC")
    for sign in (-1, 1):
        prove("comparator transitivity", z.And(sign*a < sign*b, sign*b < sign*c),
              sign*a < sign*c)


def main():
    for group in (sign_and_bytes, limbs, rounding, scales_and_conversions, radix, format_and_sort):
        group()
        print(f"[SMT] {group.__name__} proved (UNSAT)")


if __name__ == "__main__":
    main()
