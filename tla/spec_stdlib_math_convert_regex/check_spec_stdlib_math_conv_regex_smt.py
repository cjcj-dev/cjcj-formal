#!/usr/bin/env python3
"""Two inclusions of input/output relations. Quantifier-free, no Cangjie runtime.
See README.md for abstractions. A SAT mutant must have a real witness.
"""
import z3 as z
from z3 import And, Or, Not, If, Int, Ints, Bool, BitVec, ULE, UGE, Extract, LShR

TIMEOUT = 15000
count = controls = 0


def query(label, formula, expected):
    solver = z.Solver()
    solver.set(timeout=TIMEOUT)
    solver.add(formula)
    status = solver.check()
    if status != expected:
        detail = solver.model() if status == z.sat else solver.reason_unknown()
        raise AssertionError(f"{label} expected {expected}, got {status} {detail}")
    return solver.model() if status == z.sat else None


def both(name, domain, impl, spec, mutant=None, missing=False):
    """Free output variables are existential in each counterexample query."""
    global count, controls
    query(name + " non-vacuity", And(domain, spec), z.sat)
    query(name + " Soundness", And(domain, impl, Not(spec)), z.unsat)
    query(name + " Completeness", And(domain, spec, Not(impl)), z.unsat)
    count += 1
    if mutant is not None:
        leak = And(spec, Not(mutant)) if missing else And(mutant, Not(spec))
        query(name + " negative control", And(domain, leak), z.sat)
        controls += 1


def mag(x):
    return If(x < 0, -x, x)


def signed(neg, x):
    return If(neg, -x, x)


def bit(b):
    return If(b, 1, 0)


def between(x, lo, hi):
    return And(lo <= x, x <= hi)


def bigint():
    x, y, out, rem = Ints("x y out rem")
    a, b = mag(x), mag(y)
    neg = (x < 0) != (y < 0)
    for sub in (False, True):
        diff = If(a > b, signed(x < 0, a-b), signed((y < 0) != sub, b-a))
        val = If(neg == sub, signed(x < 0, a+b), diff)
        both("subAbs" if sub else "addAbs", True, out == val,
             out == (x-y if sub else x+y))
    both("mul sign", True, out == signed(neg, a*b), out == x*y)
    # The high limb is nonzero iff the uint64 low limb alone is insufficient.
    hi, lo = Ints("high low")
    sign = Bool("negative")
    nonzero = Or(hi != 0, lo != 0)
    both("canonical sign", And(hi >= 0, between(lo, 0, 2**64-1)),
         And(out == signed(sign, hi*2**64+lo), sign == And(sign, nonzero)),
         And(mag(out) == hi*2**64+lo, sign == (out < 0)))
    # Unsigned division is a primitive. Check the signs, uniqueness and
    # reconstruction for arbitrary magnitudes at representative divisors.
    for d in (1, 2, 3, 10, 2**32-1, 2**64+1):
        div = And(out == signed(neg, a/d), rem == signed(x < 0, a%d))
        product = If(y < 0, -d*out, d*out)
        contract = And(x == product + rem, mag(rem) < d,
                       Or(rem == 0, (rem < 0) == (x < 0)))
        both("divAndMod", b == d, div, contract)
        fix = And(x < 0, a%d != 0)
        both("Euclidean adjustment", b == d,
             And(out == signed(neg, a/d + bit(fix)),
                 rem == If(fix, d-a%d, a%d)),
             And(x == product+rem, between(rem, 0, d-1)))
    for n in (0, 1, 31, 32, 33, 63, 64, 65, 96, 129):
        p = 1 << n
        right = If(x < 0, -((a-1)/p+1), a/p)
        both(f"signed shifts {n}", True,
             And(out == right, rem == signed(x < 0, a*p)),
             And(out*p <= x, x < (out+1)*p, rem == x*p),
             And(out == signed(x < 0, a/p), rem == x*p) if n == 1 else None)
    # Bits propagated across the low 64 bits and the next 32-bit limb.
    # This quantifies over all limb values, including a zero low word.
    low, high = BitVec("low_word", 64), BitVec("next_limb", 32)
    res = BitVec("shifted", 96)
    for n in (1, 7, 31):
        left = z.Concat((high << n) | Extract(31, 0, LShR(low, 64-n)), low << n)
        right = z.Concat(LShR(high, n), LShR(low, n) | (z.ZeroExt(32, high) << (64-n)))
        both("left shift limb boundary", True, res == left, res == (z.Concat(high,low) << n))
        both("right shift limb boundary", True, res == right, res == LShR(z.Concat(high,low), n))
    # Per-limb carry/borrow conservation, including incoming borrow.
    base = 2**64
    c = Int("carry")
    dom = And(between(x, 0, base-1), between(y, 0, base-1), between(c, 0, 1))
    t = (x-y) % base
    both("subAbs borrow", dom,
         And(out == (t-c) % base, rem == bit(x < y)+bit(t < c)),
         And(between(out, 0, base-1), out-rem*base == x-y-c))
    both("add carry", dom, And(out == (x+y+c) % base, rem == bit(x+y+c >= base)),
         And(between(out, 0, base-1), out+rem*base == x+y+c))

    n = Int("exponent")
    both("modPow domain", True, Not(Or(n < 0, y == 0)), And(n >= 0, mag(y) > 0))
    both("shift domain", True, Not(n < 0), Or(n == 0, n > 0))
    # Model the strict source guard separately from the canonical algorithm.
    # The source agrees outside equality. The exact gap is v == |m|.
    for mod in (2, 4, 7, 2**64+1):
        raw = If(mod >= x, x, x % mod)
        both("modOption discrepancy", x >= 0, raw != x%mod, x == mod)
        both("modOption outside equality", And(x >= 0, x != mod),
             out == raw, And(between(out, 0, mod-1), (x-out)%mod == 0))
    for base in (-6, -3, -1, 0, 1, 2, 5):
        for mod in (None, -7, 1, 4, 9, 2**64+13):
            def reduce(v):
                return v if mod is None else v % abs(mod)
            power = reduce(abs(base))
            acc = z.IntVal(1)
            for k in range(3):
                acc = If((n/(1 << k)) % 2 == 1, reduce(acc*power), acc)
                power = reduce(power*power)
            # Direct exponentiation and truncating remainder, independent of loop.
            vals = [reduce(abs(base**j)) * (-1 if base**j < 0 else 1) for j in range(8)]
            spec = Or(*[And(n == j, out == v) for j, v in enumerate(vals)])
            both("modPow", between(n, 0, 7),
                 out == signed(And(base < 0, n%2 == 1), reduce(acc)), spec,
                 out == reduce(acc) if (base, mod) == (-3, -7) else None)


def decimal():
    q, r, d, mode, out = Ints("quotient remainder divisor mode output")
    neg = Bool("result_negative")
    # Abstract absolute division q,r. d may be any positive integer.
    dom = And(d > 0, between(r, 0, d-1), q >= 0, between(mode, 0, 5))
    inc = And(r != 0, Or(mode == 0, And(mode == 2, Not(neg)),
                         And(mode == 3, neg), And(mode == 4, r*2 >= d),
                         And(mode == 5, Or(2*r > d, And(2*r == d, q%2 == 1)))))
    impl = out == signed(neg, q+bit(inc))
    toward = signed(neg, q)
    away = toward + signed(neg, bit(r != 0))
    floor = If(neg, away, toward)
    ceil = If(neg, toward, away)
    # Choose by distances to the two neighbors, parity of the returned value.
    nearest = Or(And(r < d-r, out == toward), And(r > d-r, out == away),
                 And(r == d-r, If(mode == 4, out == away, out%2 == 0)))
    spec = And(Or(out == floor, out == ceil),
               Or(And(mode == 0, out == away), And(mode == 1, out == toward),
                  And(mode == 2, out == ceil), And(mode == 3, out == floor),
                  And(mode >= 4, nearest)))
    both("needCarry six modes", dom, impl, spec,
         And(mode == 5, out == signed(neg, q+bit(2*r >= d))))
    both("reScale tiny shortcut", And(dom, q == 0, r > 0, 2*r < d),
         out == signed(neg, bit(Or(mode == 0, And(mode == 2, Not(neg)),
                                  And(mode == 3, neg)))), spec)
    # Exact integer certificate for the log inequality used by reScale.
    if not 2**2302 < 10**693:
        raise AssertionError("invalid 693/2302 bound")
    x, y, scale = Ints("unscaled factor scale")
    mn, mx = -2**31, 2**31-1
    narrow = lambda v: (v-mn) % 2**32 + mn
    for val in (x-y, x+y, mag(x-y)):
        both("scale Int32", And(between(x, mn, mx), between(y, mn, mx)),
             And(narrow(val) == val, out == narrow(val)),
             And(between(val, mn, mx), out == val))
    for den in (1, 10, 100, 10**19, 10**64):
        trunc = signed(x < 0, mag(x)/den)
        both("toBigInt Down", True, out == If(mag(x) < den, 0, trunc),
             And(mag(x-out*den) < den, If(x < 0, x <= out*den, x >= out*den)))
    policy = Int("policy")
    for width in (8, 16, 32, 64):
        modulus = 1 << width
        for is_signed in (True, False):
            lo = -modulus//2 if is_signed else 0
            hi = lo+modulus-1
            def contract(v):
                return And(between(out, lo, hi),
                           Or(And(policy == 0, out == v),
                              And(policy == 1, (out-v) % modulus == 0),
                              And(policy == 2, out == If(v < lo, lo, If(v > hi, hi, v)))))
            # Normal conversion after truncation. Complement (|x|-1) on negatives.
            ok = If(x < 0, -x <= -lo, x <= hi)
            low = If(x < 0, modulus-1-((-x-1)%modulus), x%modulus)
            wrap = If(low > hi, low-modulus, low)
            sat = If(x < 0, lo, hi)
            both(f"integer {width} signed={is_signed}", between(policy, 0, 2),
                 If(ok, out == x, Or(And(policy == 1, out == wrap),
                                     And(policy == 2, out == sat))), contract(x))
            # If scale <= -width, x here absorbs the remaining decimal power.
            # The zero coefficient is dispatched before the overflow shortcut.
            fast = If(x == 0, out == 0, Or(And(policy == 1, out == 0),
                                           And(policy == 2, out == sat)))
            both("handleScaleOverflow", And(between(policy, 0, 2), scale <= -width),
                 fast, contract(x*10**width), And(x != 0, fast) if is_signed else None,
                 missing=True)
            both("scale cutoff", True, scale <= -width, -scale >= width,
                 scale < -width if is_signed else None, missing=True)

def ascii_range(b, a, c):
    return And(UGE(b, ord(a)), ULE(b, ord(c)))


def convert():
    base, acc, d, limit, out = Ints("base acc digit limit out")
    both("radix parse/format range", True, And(base >= 2, base <= 36),
         Or(*[base == b for b in range(2, 37)]), between(base, 2, 37))
    ch, code = BitVec("char", 8), BitVec("code", 8)
    n, low = ch-48, (ch | 32)-97
    decoded = If(ULE(n, 9), n, If(ULE(low, 25), low+10, 100))
    truth = If(ascii_range(ch, '0', '9'), ch-48, If(ascii_range(ch, 'A', 'Z'),
               ch-55, If(ascii_range(ch, 'a', 'z'), ch-87, 100)))
    both("decodeDigit", True, code == decoded, code == truth)
    both("radixDigitByte", ULE(code, 35), ch == If(ULE(code, 9), code+48, code+87),
         And(Or(ascii_range(ch, '0', '9'), ascii_range(ch, 'a', 'z')), decoded == code))
    u64 = 2**64-1
    for b in range(2, 37):
        dom = And(between(limit, 0, u64), between(acc, 0, limit), d >= 0)
        v = acc*b+d
        test = And(d < b, acc <= limit/b, limit-acc*b >= d, out == v%2**64)
        both(f"parse digit base {b}", dom, test, And(d < b, v <= limit, out == v),
             And(d < b, acc <= limit/b, out == v%2**64) if b == 10 else None)
        both(f"format step base {b}", between(acc, 0, u64),
             And(out == acc/b, d == acc%b), And(between(d, 0, b-1), acc == b*out+d))
    for width in (8, 16, 32, 64):
        half = 1 << (width-1)
        neg, is_signed = Bool("minus"), Bool("signed")
        allowed = If(is_signed, If(neg, half, half-1), 2*half-1)
        both("signed or unsigned parse", acc >= 0,
             And(Or(Not(neg), is_signed), acc <= allowed, out == signed(neg, acc)),
             And(out == signed(neg, acc),
                 If(is_signed, between(out, -half, half-1),
                    And(Not(neg), between(out, 0, 2*half-1)))))
    both("UInt64 twentieth digit", And(between(d, 0, 9), between(acc, 0, 10**19-1)),
         And(acc <= u64//10, (10*acc)%2**64 <= u64-d), 10*acc+d <= u64,
         (10*acc+d)%2**64 <= u64)
    both("formatIntFast signed magnitude", between(acc, -2**63, 2**63-1),
         out == If(acc < 0, (0-(acc%2**64))%2**64, acc), out == mag(acc))
    both("width/precision accumulation", And(acc >= 0, between(d, 0, 9)),
         acc <= (2**63-1-d)/10, acc*10+d < 2**63)
    plus, minus, explicit, signed_type = z.Bools("plus minus explicit signed_type")
    both("integer sign gate", Not(And(plus, minus)),
         If(plus, explicit, If(minus, signed_type, True)),
         Not(Or(And(plus, Not(explicit)), And(minus, Not(signed_type)))))
    for cap in (350, 100000):
        both("format cap", And(acc >= -1, d >= -1),
             Not(Or(acc > 100000, d > cap)), And(acc < 100001, d < cap+1))
    # Four-token slice after sign and prefix. -1 denotes a separator.
    # Compare the two scanner flags against a grammar of adjacent tokens.
    tokens = Ints("t0 t1 t2 t3")
    for size in range(1,5):
        seq = tokens[:size]
        has_digit = previous_sep = False
        ok = True
        for val in seq:
            ok = And(ok, If(val == -1, And(has_digit, Not(previous_sep)), val < base))
            has_digit, previous_sep = Or(has_digit, val >= 0), val == -1
        grammar = And(seq[0] >= 0, seq[-1] >= 0, *[v < base for v in seq],
                      *[Or(u >= 0, v >= 0) for u,v in zip(seq,seq[1:])])
        both("integer separators", And(between(base,2,36), *[v >= -1 for v in seq]),
             And(ok, has_digit, Not(previous_sep)), grammar)
    word = BitVec("digits8", 64)
    lanes = [Extract(8*i+7, 8*i, word) for i in range(8)]
    both("eightDigits validation", True,
         ((word-0x3030303030303030 | (word+0x4646464646464646)) & 0x8080808080808080) == 0,
         And(*[ascii_range(v, '0', '9') for v in lanes]))


def floats():
    e, m, out, width, payload, pos = Ints("exponent mantissa result width payload offset")
    neg, nan, raw_minus = Bool("sign"), Bool("nan"), Bool("leading_minus")
    # Bound the exponent dispatch with exact rationals. All nonzero <=19-digit
    # mantissas are below half a min subnormal at -343 and overflow at +309.
    dom = between(m, 1, 10**19-1)
    both("Float64 outer underflow", dom, e < -342,
         And(e <= -343, m*2**1075 < 10**343))
    both("Float64 outer overflow", dom, e > 308,
         And(e >= 309, m*10**309 > 2**1024-2**970))
    digits = Int("digits")
    both("original spelling before zero", And(digits > 0, between(m, 0, 2**64-1)),
         And(digits <= 19, m == 0, out == If(neg, 0x8000000000000000, 0)),
         And(m == 0, digits < 20, out == bit(neg)*2**63),
         And(m == 0, out == 0))
    # Float16 and Float32 formatting widen to Float64. Both must preserve
    # the sign of zero even though IEEE numeric equality treats zeros alike.
    for typ in (z.Float16(), z.Float32()):
        zero = If(neg, z.fpMinusZero(typ), z.fpPlusZero(typ))
        bits = z.fpToIEEEBV(z.fpToFP(z.RNE(), zero, z.Float64()))
        encoding = BitVec("zero_bits", 64)
        both("widen signed zero", True, encoding == bits,
             And(Extract(62,0,encoding) == 0, (Extract(63,63,encoding) == 1) == neg),
             encoding == 0)
    # Sign occupies byte zero for a zero-pad flag. A minus already emitted by
    # snprintf (including negative NaN) belongs to the sign, never the payload.
    sign = Or(And(neg, Not(nan)), raw_minus)
    size = payload+bit(sign)
    zeros = If(width > size, width-size, 0)
    pad_dom = And(between(width, 0, 100000), between(payload, 1, 1022),
                  Or(nan, Not(raw_minus)))
    impl = And(out == size+zeros, pos == bit(sign)+zeros, m == If(sign, 0, -1))
    spec = And(out == If(width > size, width, size), pos == out-payload,
               m == If(If(nan, raw_minus, neg), 0, -1))
    both("negative zero / NaN zero pad", pad_dom, impl, spec,
         And(nan, raw_minus, out == size+zeros, pos == out-payload, m == zeros))
    # Fixed-small formatting of a normalized significand times 5^prec.
    # The multiplication fits UInt64 even at prec=4. Compare the distances
    # to the two adjacent integers independently of the guard-bit decision.
    for shift in (1, 10, 52, 63, 64, 65, 1075):
        den = 1 << shift
        q, r = m/den, m%den
        rounded = 0 if shift >= 64 else q+bit(Or(r > den//2, And(r == den//2, q%2 == 1)))
        err = mag(out*den-m)
        both("formatFixedSmall", between(m, 0, (2**53-1)*625), out == rounded,
             Or(err < den//2, And(err == den//2, out%2 == 0)))
    # Normal f32 fast cast is excluded at the 29-bit halfway residue.
    b = BitVec("abs64", 64)
    both("Float32 direct cast region", ULE(b, 0x7fffffffffffffff),
         Or(b == 0, UGE(b, 0x7ff0000000000000),
            And(UGE(b, 0x3810000000000000), ULE(b, 0x47efffffe0000000),
                (b & 0x1fffffff) != 0x10000000)),
         Not(And(b != 0, z.ULT(b, 0x7ff0000000000000),
                 Or(z.ULT(b, (1023-126)<<52), z.UGT(b, ((1023+127)<<52)+((2**23-1)<<29)),
                    Extract(28, 0, b) == 2**28))))
    # Midpoint iff the exact binary64 magnitude is an odd multiple of
    # half the local target spacing. Include transition to infinity (65520).
    frac = BitVec("fraction", 52)
    both("Float16 normal mask", between(e, 1009, 1038),
         (frac & 0x03ffffffffff) == 0x020000000000,
         And(Extract(41, 41, frac) == 1, Extract(40, 0, frac) == 0))
    fdom = between(m, 0, 2**52-1)
    both("Float16 normal reconstruction", And(fdom, between(e, 1009, 1038)),
         And(m%2**42 == 2**41, out == (e-1008)*1024+m/2**42,
             pos == 2048+m/2**41),
         And(between(out, 1024, 31743), out/1024 == e-1008,
             pos == 2049+2*(out%1024), (2**52+m) == pos*2**41))
    for exp in range(998, 1009):
        shift = 27-(exp-1023)
        mid = m == 0 if exp == 998 else And(m%2**shift == 0, (m/2**shift)%2 == 1)
        sig = (2**52+m)/2**shift
        both(f"Float16 subnormal {exp}", fdom,
             And(mid, out == (sig-1)/2),
             And(between(out, 0, 1023), (2*out+1)*2**shift == 2**52+m))
    # Exact signed input magnitude measured in target ulps relative to lower.
    dist = z.Real("distance")
    lower = m + 32768*bit(neg)
    select = If(dist < z.Q(1, 2), lower, If(dist > z.Q(1, 2), lower+1, lower+m%2))
    both("Float16 signed tie and exact correction",
         And(between(m, 0, 31743), between(dist, 0, 1)), out == select,
         And(between(out, lower, lower+1),
             If(dist == 1-dist, out%2 == 0, (out == lower) == (dist < 1-dist))),
         out == lower+m%2)

def regex():
    h, h2 = BitVec("hash", 32), BitVec("other_hash", 32)
    index = lambda v: z.URem(v ^ LShR(v, 16), 64)
    stripe = lambda v: z.URem(index(v), 8)
    both("shard selection", True, stripe(h) == stripe(h2),
         (Extract(2, 0, h) ^ Extract(18, 16, h)) ==
         (Extract(2, 0, h2) ^ Extract(18, 16, h2)))
    slots = z.Array("slots", z.BitVecSort(32), z.IntSort())
    k, v, opts, opts2 = Ints("key value options other_options")
    after = z.Store(slots, index(h), k)
    both("direct mapped eviction", True, v == after[index(h2)],
         Or(And(index(h) == index(h2), v == k),
            And(index(h) != index(h2), v == slots[index(h2)])))
    # Cache entries carry canonical pattern bytes (CString prefix) and flags.
    a, b = z.Strings("stored query")
    live = Bool("handle_live")
    key = And(live, opts == opts2, z.Length(a) == z.Length(b))
    cmp = z.SubString(a, 0, z.Length(b)) == b
    both("TLS and locked GetCachedCode", between(z.Length(a), 0, 256),
         And(key, cmp), And(live, a == b, opts == opts2),
         And(live, a == b, opts != opts2))
    length, size = Ints("length size")
    both("cache admission", And(length >= 0, size >= 0),
         And(length <= 256, Not(size > 4096)), And(length < 257, size < 4097))
    # Project global/TLS replacement onto an arbitrary handle. 'other'
    # counts callers and owners outside these two slots. An alias can be
    # evicted twice, but each installed slot owns a separate reference.
    old_g, old_t, new, publish = z.Bools("global tls result publish")
    other, refs = Ints("other refs")
    before = other+bit(old_g)+bit(old_t)
    delta = If(publish, bit(new)-bit(old_g), 0) + bit(new)-bit(old_t)
    both("retain/evict/release", other >= 0,
         refs == before+delta+bit(new),
         And(refs >= 0, refs == other+bit(If(publish, new, old_g))+2*bit(new)),
         refs == before+delta)
    request, captures = Bool("group"), Int("captures")
    both("findAll owner / batch gate", captures >= 0, Not(And(request, captures > 0)),
         Or(Not(request), captures == 0), z.BoolVal(True))
    def word(b):
        return Or(ULE((b | 32)-97, 25), ULE(b-48, 9), b == 95)

    def refword(b):
        return Or(ascii_range(b, 'a', 'z'), ascii_range(b, 'A', 'Z'),
                  ascii_range(b, '0', '9'), b == 95)

    byte = BitVec("byte", 8)
    both("wordByte", True, word(byte), refword(byte))
    # BytePattern.parse after identifying the final token. n counts the
    # entire pattern in bytes. Star consumes a word byte plus the star.
    n, kind = Ints("pattern_length kind")
    lf, prefix_ok = Bool("lf_newline"), Bool("word_prefix")
    adjusted = n - If(kind == 1, 1, If(kind == 2, 2, 0))
    fast = And(opts == 0, n != 0, Or(kind == 3,
               And(prefix_ok, between(adjusted,1,16),
                   Or(kind != 1,lf), Or(kind != 2,word(byte)))))
    allowed = And(opts == 0, Or(And(kind == 3, n == 3),
                  And(prefix_ok, Or(And(kind == 0, between(n,1,16)),
                                    And(kind == 1, lf, between(n,2,17)),
                                    And(kind == 2, refword(byte), between(n,3,18))))))
    both("scanner grammar", And(n >= 0, between(kind,0,3), Or(kind != 3,n == 3)),
         fast, allowed, And(kind == 1, opts == 0, prefix_ok, between(n,2,17)))
    # Arbitrary four-byte subjects and all cursors. Prefixes a/ab overlap
    # suffix runs. The reference orders the entire language of matching spans.
    text = [BitVec(f"b{i}", 8) for i in range(4)]
    start, end, cursor = Ints("start end cursor")
    for prefix in (b"a", b"ab", b""):
        for kind in (("literal", "dot", "star") if prefix else ("word",)):
            width = len(prefix)
            match = {}
            for i in range(4):
                for j in range(i+1, 5):
                    if kind == "word":
                        valid = And(*map(refword, text[i:j]))
                    elif j-i < width:
                        continue
                    else:
                        head = And(*[text[i+k] == b for k, b in enumerate(prefix)])
                        tail = text[i+width:j]
                        suffix = (not tail if kind == "literal" else
                                  len(tail) == 1 and tail[0] != 10 if kind == "dot" else
                                  And(*[b == 98 for b in tail]))
                        valid = And(head, suffix)
                    match[i, j] = And(cursor <= i, valid)
            ref = Or(*[And(start == i, end == j, ok,
                           Not(Or(*[v for (a, b), v in match.items()
                                    if a < i or (a == i and b > j)])))
                       for (i, j), ok in match.items()])

            def scanner(broken):
                first = last = -1
                for i in reversed(range(4)):
                    j = i+width
                    if j > 4 or (kind == "dot" and j == 4):
                        continue
                    found = And(cursor <= i, *[text[i+k] == b for k, b in enumerate(prefix)])
                    if kind == "dot":
                        found = And(found, Or(broken, text[j] != 10))
                        j += 1
                    elif kind in ("star", "word"):
                        if kind == "word":
                            found = And(found, word(text[i]))
                            j += 1
                        for k in range(j, 4):
                            more = word(text[k]) if kind == "word" else text[k] == 98
                            j = If(And(j == k, more), k+1, j)
                    first, last = If(found, i, first), If(found, j, last)
                return And(first >= 0, start == first, end == last)
            both(f"BytePattern {prefix!r} {kind}", between(cursor, 0, 4),
                 scanner(False), ref, scanner(True) if kind == "dot" else None)


def source_witnesses():
    """Existence of two arithmetic failures, reported only at matching sites."""
    base, modulus, result, scale = Ints("base modulus result scale")
    def reduce(v):
        return If(modulus >= v, v, v % modulus)
    # n=2: initialize, square, then multiply by the accumulator 1.
    p = reduce(base)
    squared = reduce(p*p)
    raw = reduce(1*squared)
    model = query("strict modOption", And(base == 2, modulus == 4,
                  result == raw, result != base*base % modulus), z.sat)
    lower, upper = -2**31, 2**31-1
    dec = query("narrow negation", And(between(scale, lower, upper), scale%2 == 0,
                -scale > upper, between(-scale/2, lower, upper),
                -scale < 2**63), z.sat)
    return model[result].as_long(), dec[scale].as_long()


def main():
    print(f"Z3 {z.get_version_string()} timeout={TIMEOUT} ms per query")
    for group in (bigint, decimal, convert, floats, regex):
        before = count
        group()
        print(f"  {group.__name__} {count-before} relation pairs", flush=True)
    pow_result, min_scale = source_witnesses()
    print(f"[SAT] strict reduction 2^2 mod 4 gives {pow_result}, narrow negation at {min_scale}")
    print(f"[PASS] Soundness {count} UNSAT, Completeness {count} UNSAT, "
          f"{count} SAT domains, {controls} SAT negative controls")


if __name__ == "__main__":
    main()
