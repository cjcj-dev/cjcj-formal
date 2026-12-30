#!/usr/bin/env python3
"""Deterministic bounded checks of stdlib logic. No checkout or runtime required."""

from collections import deque
import decimal
from fractions import Fraction
from itertools import product
from math import ceil, floor


class Violation(Exception):
    def __init__(self, law, case):
        self.law = law
        super().__init__(f"{law} at {case!r}")


def check(ok, law, case):
    if not ok:
        raise Violation(law, case)


def negative(law, test, *args):
    """Only the intended invariant failure counts as detecting a mutation."""
    try:
        test(*args)
    except Violation as error:
        if error.law != law:
            raise
        print(f"[PASS] negative control detected {error}")
        return
    raise RuntimeError(f"mutation survived: {law}")


def sign(x):
    return (x > 0) - (x < 0)


WIDTHS = (1, 2, 4, 8)
MASK = (1 << 64) - 1
ARG = "IllegalArgumentException"
BOUNDS = "IndexOutOfBoundsException"


# binary.cj:69-104. The array is a valid view [start, start+size).
# Reads and writes return their address trace, including on rejection.
def transfer(buf, start, size, width, little, value=None, fault=None):
    out = bytearray(buf)
    access = []
    if size < width and fault != "late":
        return (ARG if width == 1 else BOUNDS), buf, access
    n = 0
    for i in range(width):
        if i == size:
            return BOUNDS, bytes(out), access
        j = i if little or fault == "order" else width - i - 1
        pos = start + i
        access.append(pos)
        if value is None:
            n |= buf[pos] << (8 * j)
        else:
            out[pos] = (value >> (8 * j)) & 255
    return (n if value is None else width), bytes(out), access


def check_view(buf, start, size, width, little, value, fault=None):
    case = start, size, width, little, value
    order = "little" if little else "big"
    end = start + width
    written, out, writes = transfer(buf, *case, fault=fault)
    read, same, reads = transfer(out, start, size, width, little)
    if size < width:
        check(not writes and not reads and out == same == buf, "atomic rejection", case)
        check(read == written == (ARG if width == 1 else BOUNDS), "short slice", case)
        return out
    before, untouched, _ = transfer(buf, start, size, width, little)
    check(before == int.from_bytes(buf[start:end], order) and untouched == buf, "read slice", case)
    check(writes == reads == list(range(start, end)) and written == width, "extent", case)
    check(out[:start] == buf[:start] and out[end:] == buf[end:] and same == out, "frame", case)
    check(out[start:end] == value.to_bytes(width, order, signed=value < 0), "wire order", case)
    bits = value % (1 << (8 * width))
    check(read == bits, "round trip", case)
    signed = read - (1 << (8 * width)) if read >> (8 * width - 1) else read
    check(signed == int.from_bytes(out[start:end], order, signed=True), "signed view", case)
    swapped = transfer(out, start, size, width, not little)[0]
    check(swapped == int.from_bytes(out[start:end][::-1], order), "opposite endian", case)
    return out


def check_binary():
    # Breadth-first compositions exercise overlapping writes on the same buffer.
    root = bytes.fromhex("a5 5a 81 7e")
    queue = deque([(root, 0)])
    seen = {root}
    edges = 0
    while queue:
        buf, depth = queue.popleft()
        for start in range(len(buf) + 1):
            for size in range(len(buf) - start + 1):
                for w, le in product((1, 2, 4), (False, True)):
                    for v in (0, -1, 0x12345678 % (1 << (8*w))):
                        out = check_view(buf, start, size, w, le, v)
                        edges += 1
                        if out not in seen:
                            seen.add(out)
                            if depth + 1 < 3:
                                queue.append((out, depth + 1))
    buf = bytes(range(14))
    for w in WIDTHS:
        top = 1 << (8*w - 1)
        values = {-top, -top + 1, -1, 0, 1, top - 1, top, 2*top - 1,
                  0x0123456789abcdef % (2*top)}
        for start, size, le, v in product(range(4), range(w+3), (False, True), values):
            check_view(buf, start, size, w, le, v)
        if w <= 2:
            for v, le in product(range(2*top), (False, True)):
                check_view(buf, 1, w, w, le, v)
    for octet, le in product(range(256), (False, True)):
        truth = transfer(bytes([octet]), 0, 1, 1, le)[0] != 0
        canonical = transfer(b'?', 0, 1, 1, le, int(truth))[1]
        check(canonical == bytes([min(1, octet)]), "binary Bool", octet)
    print(f"[PASS] endian and slice bounds, BFS {len(seen)} buffers, {edges} edges")
    negative("atomic rejection", check_view, buf, 1, 1, 2, True, 0, "late")
    negative("wire order", check_view, buf, 1, 2, 2, False, 258, "order")


DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"
PREFIX = {"b": 2, "o": 8, "x": 16}


def format_radix(n, base):
    if not 2 <= base <= 36:
        return None
    if n == 0:
        return "0"
    v = abs(n)
    out = []
    if base in (2, 4, 8, 16, 32):
        shift = base.bit_length() - 1
        while v:
            out.append(DIGITS[v & (base-1)])
            v >>= shift
    else:
        while v:
            q = v // base
            out.append(DIGITS[v - q * base])
            v = q
        check(len(out) + (n < 0) <= 44, "radix scratch capacity", (n, base))
    return ("-" if n < 0 else "") + "".join(reversed(out))


def decode(b):
    d = (b - 48) & 255
    low = ((b | 32) - 97) & 255
    return d if d <= 9 else low + 10 if low <= 25 else 100


def parse(text, bits, signed, base=None, fault=None):
    """Common acceptance logic of parseCompInt / tryParseCompInt and sign helpers."""
    raw = text.encode()
    neg = raw.startswith(b"-")
    plus = raw.startswith(b"+")
    if (neg and not signed) or (plus and base is None):
        return None
    if neg or plus:
        raw = raw[1:]
    if base is None:
        base = 10
        if len(raw) > 1 and raw[0] == 48:
            if chr(raw[1] | 32) in PREFIX:
                base = PREFIX[chr(raw[1] | 32)]
                raw = raw[2:]
            elif not 48 <= raw[1] <= 57:
                return None
    if not 2 <= base <= 36:
        return None
    limit = (1 << (bits - signed)) - 1 + (neg and fault != "symmetric")
    num = 0
    need_digit = True
    for b in raw:
        if b == 95:
            if need_digit:
                return None
            need_digit = True
            continue
        d = decode(b)
        if d >= base or num > limit // base:
            return None
        num *= base
        if d > limit - num and fault != "skip_add":
            return None
        num += d
        need_digit = False
    return None if need_digit else -num if neg else num


def eight_digits(raw):
    word = int.from_bytes(raw, "little")
    digits = (word - 0x3030303030303030) & MASK
    if (digits | (word + 0x4646464646464646)) & 0x8080808080808080:
        return None
    pairs = ((digits * 2561) >> 8) & 0x00ff00ff00ff00ff
    quads = ((pairs * 6553601) >> 16) & 0x0000ffff0000ffff
    return (quads & 65535) * 10000 + (quads >> 32)


def fast_decimal(text, signed):
    # Canonical decimal input at 64 bits. Overflow on digit 20 falls back.
    raw = text.lstrip("-").encode()
    acc = 0
    while len(raw) >= 8:
        acc = acc * 100000000 + eight_digits(raw[:8])
        raw = raw[8:]
    for byte in raw:
        digit = byte - 48
        if acc > MASK // 10 or acc * 10 > MASK - digit:
            return parse(text, 64, signed)
        acc = 10 * acc + digit
    neg = text.startswith("-")
    if acc > (1 << (64 - signed)) - 1 + neg:
        return None
    return -acc if neg else acc


def boundaries(bits, signed, base, fault=None):
    lo = -(1 << (bits-1)) if signed else 0
    hi = (1 << (bits-signed)) - 1
    for n in (lo-1, lo, lo+1, hi-1, hi, hi+1, hi*base + 1):
        text = format_radix(n, base)
        expected = n if lo <= n <= hi else None
        case = bits, signed, base, text
        check(int(text, base) == n, "boundary digits", case)
        check(parse(text, bits, signed, base, fault) == expected, "range", case)
        if base == 10:
            check(parse(text, bits, signed) == expected, "default decimal", case)
            if bits == 64 and (signed or n >= 0) and len(str(abs(n))) <= (19 if signed else 20):
                check(fast_decimal(text, signed) == expected, "fast decimal", case)
        if base in PREFIX.values():
            p = {2: "B", 8: "O", 16: "X"}[base]
            marked = ("-" if n < 0 else "") + "0" + p + text.lstrip("-").upper()
            check(parse(marked, bits, signed) == expected, "prefix range", case)


def parse_bool(text):
    raw = text.encode()
    if raw == b"true":
        return True
    if raw == b"false":
        return False
    return None


def bool_case(text, fold=False):
    value = parse_bool(text.lower() if fold else text)
    check(value is {"true": True, "false": False}.get(text), "exact Bool", text)


def check_convert():
    for base in range(2, 37):
        if base < 36:
            check(parse("1" + DIGITS[base], 64, True, base) is None, "digit outside radix", base)
        for bits, signed in product((8, 16, 32, 64), (False, True)):
            boundaries(bits, signed, base)
        for signed in (False, True):
            seen = set()
            for n in (range(-128, 128) if signed else range(256)):
                text = format_radix(n, base)
                case = n, base, text
                canonical = text == "0" or not text.lstrip("-").startswith("0")
                check(canonical and text == text.lower() and text not in seen
                      and int(text, base) == n, "unique canonical digits", case)
                seen.add(text)
                check(parse(text, 8, signed, base) == n, "radix round trip", case)
                alias = ("-" if n < 0 else "+") + "0_" + text.upper().lstrip("-")
                check(format_radix(parse(alias, 8, signed, base), base) == text,
                      "normalization", case)
    for b in range(256):
        d = DIGITS.find(chr(b).lower())
        check(decode(b) == (100 if d < 0 else d), "digit alphabet", b)
        for i in range(8):
            raw = b"12345678"[:i] + bytes([b]) + b"12345678"[i+1:]
            check(eight_digits(raw) == (int(raw) if raw.isdigit() else None),
                  "eight digit lanes", raw)
    for base in (-1, 0, 1, 37, 100):
        check(parse("0", 8, True, base) is None and format_radix(0, base) is None,
              "invalid radix", base)
    for text in ("", "+", "-", "--1", " 1", "1 ", "_1", "1_", "1__2", "１２", "1.0"):
        for base in (None, 10, 36):
            check(parse(text, 8, True, base) is None, "invalid literal", (text, base))
    for text, base, expected in (("+1", None, None), ("+1", 10, 1), ("-0", None, 0),
                                 ("0x", None, None), ("0b2", None, None), ("0_1", None, None),
                                 ("0_1", 10, 1), ("01_2", None, 12), ("0x1", 16, None),
                                 ("0b1", 16, 177), ("-0X8_0", None, -128)):
        check(parse(text, 16, True, base) == expected, "literal grammar", (text, base))
    check(parse("-0", 8, False, 10) is None, "unsigned sign", "-0")
    for value in (False, True):
        literal = "true" if value else "false"
        check(parse_bool(literal) is value, "Bool round trip", value)
        for chars in product(*[(c, c.upper()) for c in literal]):
            bool_case("".join(chars))
        for bad in ("", literal[:-1], literal + " ", " " + literal, literal + "\0", str(int(value))):
            bool_case(bad)
    print("[PASS] radix 2..36, signed/unsigned limits, digit lanes, syntax and Bool")
    negative("range", boundaries, 8, True, 10, "symmetric")
    negative("range", boundaries, 64, False, 10, "skip_add")
    negative("exact Bool", bool_case, "True", True)


# big_int.cj:3038-3039,3130-3134,3162-3180. Abstract the array above
# the low UInt64 as a natural, retaining carry and borrow at the word boundary.
WORD = 1 << 64


def add(x, y, drop_carry=False):
    if abs(x) < abs(y):
        x, y = y, x
    h, u = divmod(abs(x), WORD)
    k, v = divmod(abs(y), WORD)
    if (x < 0) == (y < 0):
        low = (u + v) & MASK
        high = h + k + (low < u and not drop_carry)
    else:
        low = (u - v) & MASK
        high = h - k - (u < v)
    return sign(x) * (high * WORD + low)


def mul(x, y):
    return sign(x) * sign(y) * (abs(x) * abs(y))


def magnitude_div(n, d):
    if n < WORD or d >= 1 << 32:
        return divmod(n, d)
    # privateDivAndMod:1970-1997 splits the last 64 bits using 2^63.
    high, low = divmod(n, WORD)
    q_high, rem = divmod(high, d)
    q63, r63 = divmod(1 << 63, d)
    q_part, r_part = divmod(rem * r63, d)
    extra, r0 = divmod(2 * r_part, d)
    q_low = 2 * rem * q63 + 2 * q_part + extra + low // d + (low % d + r0) // d
    check(q_low < WORD, "low word", (n, d))
    return q_high * WORD + q_low, (r0 + low % d) % d


def trunc_div(x, y):
    if y == 0:
        raise ZeroDivisionError
    q, r = magnitude_div(abs(x), abs(y))
    return sign(x) * sign(y) * q, sign(x) * r


def rejects_zero(operation, *args):
    try:
        operation(*args)
    except ZeroDivisionError:
        return
    raise Violation("zero divisor", args)


def bigint_pair(x, y, fault=None):
    case = x, y
    z = add(x, y, fault == "carry")
    check(z == x + y and add(z, -y) == x and z == add(y, x), "addition", case)
    check(add(x, -y) == x - y and mul(x, y) == x*y, "subtraction/product", case)
    if not y:
        rejects_zero(trunc_div, x, y)
        return
    q, r = divmod(x, y) if fault == "floor" else trunc_div(x, y)
    check(x == q*y + r and abs(r) < abs(y) and r*x >= 0, "truncation", case)
    if r < 0 and fault != "adjust":
        q, r = q - sign(y), r + abs(y)
    check(x == q*y + r and 0 <= r < abs(y), "Euclidean division", case)


def check_bigint():
    values = set(range(-64, 65))
    for bits, delta, direction in product((32, 63, 64, 96, 128, 256), (-1, 0, 1), (-1, 1)):
        values.add(direction * ((1 << bits) + delta))
    for x, y in product(sorted(values), repeat=2):
        bigint_pair(x, y)
    for x, y, z in product(range(-8, 9), repeat=3):
        check(add(add(x, y), z) == add(x, add(y, z)), "associativity", (x, y, z))
        check(mul(x, add(y, z)) == add(mul(x, y), mul(x, z)), "distributivity", (x, y, z))
    print(f"[PASS] BigInt algebra and both division laws, {len(values)**2} pairs")
    negative("addition", bigint_pair, MASK, 1, "carry")
    negative("truncation", bigint_pair, -7, 2, "floor")
    negative("Euclidean division", bigint_pair, -7, -2, "adjust")


# Decimal values are (unscaled integer, signed scale). No binary floating point.
MODES = {"Up": decimal.ROUND_UP, "Down": decimal.ROUND_DOWN,
         "Floor": decimal.ROUND_FLOOR, "Ceiling": decimal.ROUND_CEILING,
         "HalfUp": decimal.ROUND_HALF_UP, "HalfEven": decimal.ROUND_HALF_EVEN}
MIN_SCALE, MAX_SCALE = -(1 << 31), (1 << 31) - 1


def scale(k):
    if not MIN_SCALE <= k <= MAX_SCALE:
        raise OverflowError
    return k


def exact(x):
    n, s = x
    return Fraction(n * 10**max(0, -s), 10**max(s, 0))


def decimal_add(x, y, fault=None):
    n, s = x
    m, t = y
    scale(s-t)
    k = max(s, t)
    a = n if fault == "align" else n * 10**(k-s)
    return add(a, m * 10**(k-t)), k


def decimal_mul(x, y):
    return mul(x[0], y[0]), scale(x[1] + y[1])


def decimal_rem(x, y):
    # Abstract divForRem's high precision Down + integer truncation by
    # dividing aligned coefficients. Reconstruct re per decimal.cj:813.
    n, s = x
    m, t = y
    k = max(s, t)
    q, _ = trunc_div(n * 10**(k-s), m * 10**(k-t))
    return q, decimal_add(x, decimal_mul((-q, 0), y))


def rounded(n, d, mode, fault=None):
    q, r = trunc_div(n, d)
    if not r:
        return q
    direction = sign(n) * sign(d)
    half = 2 * abs(r) - abs(d)
    carry = (mode == "Up" or (mode == "Floor" and direction < 0)
             or (mode == "Ceiling" and direction > 0)
             or (mode == "HalfUp" and half >= 0)
             or (mode == "HalfEven" and (half > 0 or
                 (half == 0 and (q % 2 or fault == "ties")))))
    if fault == "zero_sign":
        direction = sign(q)
    return q + direction if carry else q


def rescale(x, target, mode, fault=None):
    n, s = x
    if not n or s == target:
        return n, target
    gap = scale(abs(target-s))
    if target > s:
        return n * 10**gap, target
    # bitLen counts an extra bit for negative non-powers of two and -1.
    m = abs(n)
    bits = m.bit_length() + (n < 0 and (m == 1 or (m & (m-1)) != 0))
    if bits * 693 < gap * 2302 - 693:
        carry = mode == "Up" or (mode == "Floor" and n < 0) or (mode == "Ceiling" and n > 0)
        return sign(n) if carry else 0, target
    return rounded(n, 10**gap, mode, fault), target


def digits(n):
    return len(str(abs(n)))


def precision(x, p, mode):
    if p < 0:
        raise ValueError
    n, s = x
    while p and digits(n) > p:
        drop = digits(n) - p
        s = scale(s - drop)
        n = rounded(n, 10**drop, mode)
    return n, s


def divide(x, y, p, mode):
    """divWithPrecision, including the default exact / 34-digit fallback."""
    if p < 0:
        raise ValueError
    n, s = x
    m, t = y
    if not m:
        raise ZeroDivisionError
    if not n:
        return 0, min(MAX_SCALE, max(MIN_SCALE, s-t))
    if p == 0:
        # checkPrecisionOverFlow for small digit counts, with exact ceil.
        p = digits(n) + (10 * digits(m) + 2) // 3
        candidate = divide(x, y, p, mode)
        if exact(candidate) * exact(y) == exact(x):
            return candidate
        return divide(x, y, 34, mode)
    expected = scale(s-t)
    dx, dy = digits(n), digits(m)
    if abs(n) * 10**dy > abs(m) * 10**dx:
        dy -= 1
    shift = scale(p + dy - dx)
    k = scale(expected + shift)
    a, b = n * 10**max(0, shift), m * 10**max(0, -shift)
    q = rounded(a, b, mode)
    if a == q * b:
        while k > expected and abs(q) >= 10 and q % 10 == 0:
            q //= 10
            k -= 1
    return precision((q, k), p, mode)


def decimal_pair(x, y, fault=None):
    case = x, y
    a, b = exact(x), exact(y)
    total = decimal_add(x, y, fault)
    check(exact(total) == a+b and total[1] == max(x[1], y[1]), "alignment", case)
    check(exact(decimal_add(total, (-y[0], y[1]))) == a, "decimal inverse", case)
    xy = decimal_mul(x, y)
    check(exact(xy) == a*b and xy[1] == x[1]+y[1], "product scale", case)
    if not b:
        rejects_zero(decimal_rem, x, y)
        rejects_zero(divide, x, y, 2, "HalfEven")
        return
    q, rem = decimal_rem(x, y)
    r = exact(rem)
    check(a == q*b + r and abs(r) < abs(b) and r*a >= 0, "decimal remainder", case)


def round_case(n, d, mode, fault=None):
    got = rounded(n, d, mode, fault)
    # Oracle uses exact fractions and the two adjacent integers, including
    # negative ties where truncation and mathematical floor differ.
    v = Fraction(n, d)
    lo, hi = floor(v), ceil(v)
    if mode in ("Ceiling", "Floor"):
        want = hi if mode == "Ceiling" else lo
    elif mode in ("Up", "Down"):
        want = (max if mode == "Up" else min)((lo, hi), key=abs)
    else:
        want = min((lo, hi), key=lambda z: (abs(z-v), z % 2 if mode == "HalfEven" else -abs(z)))
    check(got == want, "rounding", (n, d, mode, got, want))


def check_decimal():
    samples = list(product(range(-12, 13), range(-2, 3)))
    for x, y in product(samples, repeat=2):
        decimal_pair(x, y)
    for n, d, mode in product(range(-48, 49), range(-12, 13), MODES):
        if d:
            round_case(n, d, mode)
    coefficients = sorted(set(range(-101, 102)) | {995, -995, 9999, -9999, 10**25+5, -10**25-5})
    for (n, s), mode in product(product(coefficients, range(-2, 3)), MODES):
        x = n, s
        ref = decimal.Decimal(f"{n}e{-s}")
        for t in range(-3, 4):
            got = rescale(x, t, mode)
            want = ref.scaleb(t).to_integral_value(rounding=MODES[mode])
            check(got == (int(want), t) and rescale(got, t, mode) == got,
                  "rescale", (x, t, mode))
            if t >= s:
                check(rescale(got, s, mode) == x, "exact scale extension", (x, t, mode))
        for p in (0, 1, 2, 3):
            got = precision(x, p, mode)
            want = decimal.Context(prec=p, rounding=MODES[mode]).plus(ref) if p else ref
            check(exact(got) == want and (not p or digits(got[0]) <= p)
                  and precision(got, p, mode) == got, "significant digits", (x, p, mode))
    operands = list(product((-99, -15, -5, -2, -1, 0, 1, 2, 3, 5, 15, 99), (-1, 0, 1)))
    for mode, p in product(MODES, (1, 2, 4, 34)):
        ctx = decimal.Context(prec=p, rounding=MODES[mode])
        for x, y in product(operands, repeat=2):
            if y[0]:
                got = divide(x, y, p, mode)
                want = ctx.divide(decimal.Decimal(f"{x[0]}e{-x[1]}"), decimal.Decimal(f"{y[0]}e{-y[1]}"))
                check(exact(got) == want and digits(got[0]) <= p, "precision division", (x, y, p, mode))
    for x, y in (((1, 0), (3, 0)), ((-1, 1), (7, -1)), ((1, 0), (2**120, 0)),
                 ((10**42 + 1, 2), (2, 1)), ((0, 2), (-5, 3))):
        v = exact(x) / exact(y)
        d = v.denominator
        for factor in (2, 5):
            while d % factor == 0:
                d //= factor
        ctx = decimal.Context(prec=34, rounding=decimal.ROUND_HALF_EVEN)
        want = v if d == 1 else ctx.divide(decimal.Decimal(v.numerator), decimal.Decimal(v.denominator))
        check(exact(divide(x, y, 0, "HalfEven")) == want, "default division", (x, y))
    for op, args in ((precision, ((1, 0), -1, "Up")), (divide, ((1, 0), (1, 0), -1, "Up"))):
        try:
            op(*args)
        except ValueError:
            continue
        raise Violation("negative precision", args)
    for op, args in ((decimal_mul, ((0, MAX_SCALE), (1, 1))),
                     (decimal_add, ((1, MIN_SCALE), (1, 1))),
                     (rescale, ((1, MAX_SCALE), MIN_SCALE, "Down")),
                     (precision, ((99, MIN_SCALE), 1, "HalfUp"))):
        try:
            op(*args)
        except OverflowError:
            continue
        raise Violation("scale overflow", (op.__name__, args))
    check(rescale((0, MAX_SCALE), MIN_SCALE, "Up") == (0, MIN_SCALE), "zero scale", 0)
    check(rescale((-1, MAX_SCALE), 0, "Floor") == (-1, 0), "large drop", -1)
    print(f"[PASS] Decimal {len(samples)**2} pairs, signed scales, precision and all six modes")
    negative("alignment", decimal_pair, (1, 0), (2, 1), "align")
    negative("rounding", round_case, 5, 2, "HalfEven", "ties")
    negative("rounding", round_case, -1, 3, "Floor", "zero_sign")


def integer_field(n, flag, width, prec, spec, bigint=False):
    """Parsed fields from formatIntFast and BigInt.paddingString."""
    if width > 100000 or (not bigint and prec > 100000):
        return None
    body = format_radix(abs(n), PREFIX.get(spec.lower(), 10))
    if spec == "X":
        body = body.upper()
    prefix = "-" if n < 0 else "+" if flag == "+" else ""
    if flag == "#" and spec:
        prefix += "0" + spec
    body = body.rjust(prec, "0")
    if flag == "0" and (bigint or prec == -1):
        body = body.rjust(width - len(prefix), "0")
    field = prefix + body
    return field.ljust(width) if flag == "-" else field.rjust(width)


def check_format():
    for n in (-2**63, -16, -1, 0, 1, 16, MASK):
        for spec in "bBoOxX":
            field = integer_field(n, "#", -1, -1, spec)
            check(parse(field, 64, n < 0) == n, "formatted prefix", field)
        check(integer_field(n, "0", 22, -1, "") == str(n).zfill(22), "zero padding", n)
    for flag, w, p, spec, want in (("+", 5, 2, "X", "  +10"), ("-", 4, 1, "o", "20  "),
                                  ("", 100001, 0, "", None), ("", 1, 100001, "", None)):
        check(integer_field(16, flag, w, p, spec) == want, "field", (flag, w, p, spec))
    fixed = integer_field(16, "0", 10, 5, "x")
    big = integer_field(16, "0", 10, 5, "x", bigint=True)
    check((fixed, big) == ("     00010", "0000000010"), "precision padding", (fixed, big))
    print(f"[FIND] 16.format('010.5x') gives {fixed!r} for Int64 and {big!r} for BigInt")


# Separate observations of the unmutated source. Keep representation-level
# counterexamples visible even when all mathematical value checks pass.
def bigint_bytes(n):
    m = abs(n)
    high = m >> 64
    # big_int.cj:1406-1417 tests the upper limbs but omits the low word.
    tested = high if high else m
    shorten = n < 0 and m.bit_length() % 8 == 0 and tested & (tested-1) == 0
    size = m.bit_length() // 8 + 1 - shorten
    return (n % (1 << (8*size))).to_bytes(size, "big")


def small_div_rep(x, y):
    # Nonzero, single-word operands in privateDivAndMod:1952-1955.
    q, r = divmod(abs(x), abs(y))
    return (q, (x < 0) != (y < 0)), (r, x < 0)


def as_uint8(rep):
    mag, negative = rep
    return mag if not negative and mag <= 255 else "OverflowException"


def check_findings():
    for n in (0, 127, -128, -129, -(1 << 71), -(1 << 71) + 1, -(1 << 71) - WORD):
        check(int.from_bytes(bigint_bytes(n), "big", signed=True) == n, "BigInt bytes", n)
    n = -(1 << 71) - 1
    wire = bigint_bytes(n)
    got = int.from_bytes(wire, "big", signed=True)
    check(got == (1 << 71) - 1 and len(wire) == 9, "sign byte witness", wire)
    print(f"[FIND] BigInt {n} encodes as {wire.hex()} and decodes as {got}")
    q = small_div_rep(-1, 2)[0]
    r = small_div_rep(-2, 2)[1]
    check(q == r == (0, True) and as_uint8(q) == "OverflowException"
          and as_uint8((0, False)) == 0, "signed zero witness", (q, r))
    print("[FIND] negative zero from BigInt division fails throwing UInt8 conversion")


def main():
    check_binary()
    check_convert()
    check_format()
    check_bigint()
    check_decimal()
    check_findings()
    print("[PASS] bounded logic checks and all negative controls")


if __name__ == "__main__":
    main()
