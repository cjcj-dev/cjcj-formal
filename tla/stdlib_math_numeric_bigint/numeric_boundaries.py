"""Source-shaped boundary checks beyond TLC's machine integer range."""
import decimal
import re
from itertools import product
from struct import pack, unpack

from bfs_stdlib_math_numeric_bigint import MODES, arithmetic_right, rounded, signed

B = 1 << 32
U = 1 << 64
MASK = B-1
BIG = "stdlib/libs/std/math/numeric/big_int.cj"


def limbs(x):
    return [(x >> i) & MASK for i in range(0, x.bit_length(), 32)]


def schoolbook(x, y):
    """Paired multiplies and the odd tail of mulLimbsSchoolbook."""
    a, b = limbs(x), limbs(y)
    out = [0]*(len(a)+len(b))
    for j in range(0, len(b), 2):
        c0 = c1 = 0
        paired = j+1 < len(b)
        for i, av in enumerate(a):
            p0 = av*b[j]
            p1 = av*b[j+1] if paired else 0
            t = (p0 & MASK)+out[i+j]+c0
            out[i+j] = t & MASK
            c0 = c1+(p0 >> 32)+(p1 & MASK)+(t >> 32)
            c1 = p1 >> 32
            assert t < U and c0 < U
        k = j+len(a)
        carry = c0+B*c1
        while carry:
            carry, out[k] = divmod(out[k]+carry, B)
            k += 1
    return sum(v << (32*i) for i, v in enumerate(out))


def karatsuba(x, y):
    # Exact integers abstract scratch slices and carry propagation in adds.
    if x < y:
        x, y = y, x
    n, m = len(limbs(x)), len(limbs(y))
    if m < 40:
        return schoolbook(x, y)
    if n >= 2*m-1:
        stride = B**m
        return sum(karatsuba(x//stride**j % stride, y)*stride**j
                   for j in range((n+m-1)//m))
    split = B**((n+1)//2)
    h, a = divmod(x, split)
    w, b = divmod(y, split)
    z0, z2 = karatsuba(a, b), karatsuba(h, w)
    z1 = karatsuba(a+h, b+w)-z0-z2
    assert z1 >= 0
    return z0+split*(z1+split*z2)


def divide_word(x, d):
    # divByUInt32InSitu on the upper limbs, then privateDivAndMod's
    # decomposition of rem * 2^64 + low into two 2^63 contributions.
    q = rem = 0
    for digit in reversed(limbs(x >> 64)):
        part = rem*B+digit
        digit_q = part//d
        rem = part-digit_q*d
        assert digit_q < B and 0 <= rem < d
        q = q*B+digit_q
    q63, r63 = divmod(1 << 63, d)
    extra, residual = divmod(rem*r63, d)
    low_q, low_r = divmod(x % U, d)
    low_q += 2*rem*q63+2*extra+(2*residual)//d
    low_r += (2*residual)%d
    low_q += low_r//d
    assert low_q < U
    return q*U+low_q, low_r%d


def mont_power(base, n, m):
    """Odd multiword modPow branch, with each reduction done a limb at a time."""
    k = len(limbs(m))
    radius = B**k
    inv = 1
    for _ in range(5):
        inv = inv*(2-(m & MASK)*inv) & MASK

    def reduce(t):
        for _ in range(k):
            t += ((-inv*t) & MASK)*m
            assert t % B == 0
            t >>= 32
        assert t < 2*m
        return t-m if t >= m else t

    r2 = radius*radius % m
    one, factor = reduce(r2), reduce((abs(base)%m)*r2)
    width = 4 if n.bit_length() >= 32 else 1
    table = [one, factor]
    for _ in range(2, 1 << width):
        table.append(reduce(table[-1]*factor))
    pos = (n.bit_length()-1)//width*width
    acc = table[n >> pos]
    while pos:
        pos -= width
        for _ in range(width):
            acc = reduce(acc*acc)
        digit = (n >> pos) & ((1 << width)-1)
        if digit:
            acc = reduce(acc*table[digit])
    return signed(reduce(acc), base < 0 and n%2)


def big_arithmetic():
    for n, m in [(2, 1), (4, 3), (39, 39), (40, 40), (72, 71), (72, 72),
                 (142, 72), (143, 72), (200, 73)]:
        for a, b in [(B**n-1, B**m-1), (B**(n-1)+1, B**(m-1)+MASK)]:
            assert schoolbook(a, b) == a*b
            # Also enter directly at recursive thresholds below mul's 72-limb cutoff.
            assert karatsuba(a, b) == a*b
            for d in (1, 2, 3, 10, B//2+1, MASK):
                assert divide_word(a, d) == divmod(a, d)
    for x, e, m in product([-U-7, -3, 2, U+3], [1, 17, 2**31-1, 2**31, 2**35+57],
                           [U+1, U+3, B**3-1, B**4+17]):
        expected = signed(pow(abs(x), e, m), x < 0 and e%2)
        assert mont_power(x, e, m) == expected


def complement(data):
    out = bytearray(255-b for b in data)
    for i in reversed(range(len(out))):
        out[i] = (out[i]+1) % 256
        if out[i]:
            break
    return bytes(out)


def encode(x, source):
    mag = abs(x)
    length = mag.bit_length()//8+1
    # toBytes tests only the high limbs when intArr is nonempty.
    tested = mag >> 64 if source and mag >= U else mag
    if x < 0 and mag.bit_length()%8 == 0 and tested & (tested-1) == 0:
        length -= 1
    buf = mag.to_bytes(length, "big")
    return complement(buf) if x < 0 else buf


def decode(buf):
    neg = buf[0] >= 128
    data = complement(buf) if neg else buf
    return signed(int.from_bytes(data, "big"), neg)


def representations():
    for k, delta, sign in product(range(130), [-1, 0, 1], [-1, 1]):
        x = sign*((1 << k)+delta)
        data = encode(x, False)
        assert decode(data) == x == int.from_bytes(data, "big", signed=True)
        assert len(data) == ((~x if x < 0 else x).bit_length()//8+1)
        actual = decode(encode(x, True))
        if actual != x:
            assert k >= 71 and k%8 == 7 and delta == 1 and sign == -1
            assert actual == (1 << k)-1
        for n in (0, 1, 31, 32, 33, 63, 64, 65, 128):
            assert arithmetic_right(x, n) == x//(1 << n)
            assert arithmetic_right(x << n, n) == x
    found = decode(encode(-(2**71+1), True))
    if found != -(2**71+1):
        print(f"[FIND] {BIG}:1409 toBytes omits the low UInt64 from its power-of-two "
              f"test. -(2^71+1) decodes as {found} (2^71-1).")

    # Raw flags returned by the nonzero, single-word privateDivAndMod path.
    def raw_div(a, b):
        q, r = divmod(abs(a), abs(b))
        return (q, (a < 0) != (b < 0)), (r, a < 0)

    def unsigned(pair):
        mag, neg = pair
        return mag if mag < U and not neg else None

    q, r = raw_div(-1, 2)[0], raw_div(-2, 2)[1]
    if unsigned(q) != unsigned((0, False)) or unsigned(r) != unsigned((0, False)):
        print(f"[FIND] {BIG}:1862 and {BIG}:1953 preserve a negative flag on zero "
              f"(-1 / 2, -2 divAndMod 2 remainder). {BIG}:1775 rejects both in toUInt64.")


def decimals():
    # Test the short-circuit in reScale as well as the exact division branch.
    for drop, mode in product([1, 2, 6, 19, 64], MODES):
        d = 10**drop
        for k, delta in product(range(-7, 8), [-1, 0, 1]):
            x = k*(d//2)+delta
            bits = max(1, abs(x).bit_length())
            if x < 0 and (x == -1 or abs(x) & (abs(x)-1)):
                bits += 1
            if x and bits*693 < drop*2302-693:
                assert 2*abs(x) < d
                got = int(mode == "Ceiling" and x > 0)-int(mode == "Floor" and x < 0)
            else:
                got = rounded(*divmod(abs(x), d), d, x < 0, mode)
            want = decimal.Decimal(f"{x}e-{drop}").to_integral_value(rounding=MODES[mode])
            assert got == want
    for lo, hi in [(-U//2, U//2-1), (0, U-1)]:
        for scale, boundary, offset in product([-65, -64, -20, -1, 0, 1, 19, 20],
                                                [lo, hi, 0], range(-2, 3)):
            coeff = boundary*10**max(scale, 0)+offset
            exact = int(decimal.Decimal(f"{coeff}e{-scale}"))
            if not coeff or scale >= len(str(abs(coeff))):
                result = 0
            elif scale <= -64:
                result = None
                assert exact % U == 0
            else:
                mag = abs(coeff)*10**max(-scale, 0)//10**max(scale, 0)
                cap = -lo if coeff < 0 else hi
                result = signed(mag, coeff < 0) if mag <= cap else None
            assert result == (exact if lo <= exact <= hi else None)


ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyz"


def format_int(x, base):
    raw = x % U
    mag = (-raw)%U if x < 0 else raw
    digits = ""
    while True:
        if base in (2, 4, 8, 16, 32):
            mag, d = mag >> (base.bit_length()-1), mag & (base-1)
        else:
            mag, d = divmod(mag, base)
        digits = ALPHABET[d]+digits
        if not mag:
            break
    return ("-" if x < 0 else "") + digits


def parse_int(text, base, width, is_signed):
    if not text or not 2 <= base <= 36 or not text.isascii():
        return None
    neg = text.startswith("-")
    if neg and not is_signed:
        return None
    if text[0] in "+-":
        text = text[1:]
    cap = (1 << (width-int(is_signed))) - int(not neg)
    n, previous_digit = 0, False
    for c in text.lower():
        if c == "_" and previous_digit:
            previous_digit = False
            continue
        d = ALPHABET.find(c)
        if not 0 <= d < base or n > cap//base or cap-n*base < d:
            return None
        n, previous_digit = n*base+d, True
    return signed(n, neg) if previous_digit else None


def radix_bounds():
    for base, width, is_signed in product(range(2, 37), [8, 16, 32, 64], [False, True]):
        hi = (1 << (width-int(is_signed)))-1
        lo = -hi-1 if is_signed else 0
        values = range(lo, hi+1) if width == 8 else (lo, lo+1, 0, hi-1, hi)
        for x in values:
            text = format_int(x, base)
            assert int(text, base) == parse_int(text, base, width, is_signed) == x
            assert format_int(parse_int(text.upper(), base, width, is_signed), base) == text
            if base not in (2, 4, 8, 16, 32):
                assert len(text) <= 44
        for x in (lo-1, hi+1):
            # The out-of-range UInt64 value has no UInt64 representation.
            text = format_int(x, base) if x < U else format_unbounded(x, base)
            assert parse_int(text, base, width, is_signed) is None
        if is_signed:
            assert format_int(lo, base) == "-"+format_unbounded(-lo, base)
    for text in ("", "_1", "1_", "1__0", "+", "-", "g", "0x1"):
        assert parse_int(text, 16, 64, True) is None
    assert parse_int("+F_f", 16, 8, False) == 255
    assert parse_int("0", 1, 64, True) is parse_int("0", 37, 64, True) is None


def format_unbounded(n, b):
    if n < b:
        return ALPHABET[n]
    return format_unbounded(n//b, b)+ALPHABET[n%b]


def float_bounds():
    # parseFloat64Core handles decimal mantissas only. Hexadecimal spelling
    # and >19 digits bypass the fast path. Native conversions are abstract.
    def dispatch(text):
        text = text.strip(" \t\n\r\v\f")
        if text.lower().lstrip("+-").startswith("0x"):
            return "fallback"
        parts = re.fullmatch(r"([+-]?)([0-9]*)(?:\.([0-9]*))?(?:[eE]([+-]?)([0-9]+))?", text)
        if not parts:
            return "invalid"
        sign, whole, fraction, exp_sign, exponent = parts.groups("")
        digits = whole+fraction
        if not digits:
            return "invalid"
        m = e = 0
        for c in digits:
            m = (10*m+int(c)) % U
        for c in exponent:
            if e < 1_000_000_000:
                e = 10*e+int(c)
        e = signed(e, exp_sign == "-")-len(fraction)
        if len(digits) > 19:
            return "fallback"
        assert m == int(digits)
        if m == 0:
            assert pack(">d", float(text)) == pack(">d", signed(0.0, sign == "-"))
            return "zero"
        if m < 2**53 and -22 <= e <= 22:
            factor = float(10**abs(e))
            value = float(m)/factor if e < 0 else float(m)*factor
            assert signed(value, sign == "-") == float(text)
            return "exact"
        if e < -342:
            return "underflow"
        if e > 308:
            return "overflow"
        assert 0 <= e+342 < 651
        return "table"

    assert dispatch("0x1.8p1") == dispatch(str(U)) == "fallback"
    assert dispatch("-0.00e309") == "zero"
    assert dispatch(str(2**53)) == "table"
    for bad in (".", "+", ".e3", "1e+", "1.2.3", "1_2"):
        assert dispatch(bad) == "invalid"
    for good in ("+.5", " -1.25E+3 ", "1.", "0.0001e-18"):
        assert dispatch(good) == "exact"
    for e in (-22, 22):
        assert dispatch(f"{2**53-1}e{e}") == "exact"
    for e in (-342, -23, 23, 308):
        assert dispatch("9"*19+f"e{e}") == "table"
    assert dispatch("1e-343") == dispatch("1e-99999999999") == "underflow"
    assert dispatch("1e309") == dispatch("1e99999999999") == "overflow"
    # formatFixedSmall with binary ties, sign bit, subnormals and shift >=64.
    for value, p in product([0.0, -0.0, 5e-324, 0.125, -0.375, 1.5, 2.5, 9.99999,
                             2.0**-12, 2.0**48-0.5], range(5)):
        bits = unpack(">Q", pack(">d", value))[0]
        shift = 1075-((bits >> 52) & 2047)-p
        if shift <= 0:
            continue
        scaled = ((bits & (2**52-1)) | 2**52)*5**p
        n = 0
        if shift < 64:
            n, rest = divmod(scaled, 1 << shift)
            half = 1 << (shift-1)
            n += int(rest > half or (rest == half and n%2))
        text = format(value, f".{p}f")
        assert int(text.lstrip("-").replace(".", "")) == n
        assert text.startswith("-") == bool(bits >> 63)


def stable_merge():
    # Tagged indices expose ordering of equal keys in both merge directions.
    for keys, direction in product(product(range(3), repeat=6), [-1, 1]):
        key = lambda i: direction*keys[i]
        for reverse in (False, True):
            split = 4 if reverse else 3
            left = sorted(range(split), key=key)
            right = sorted(range(split, len(keys)), key=key)
            out = []
            while left and right:
                if reverse:
                    run = left if key(left[-1]) > key(right[-1]) else right
                    out.insert(0, run.pop())
                else:
                    run = right if key(left[0]) > key(right[0]) else left
                    out.append(run.pop(0))
            merged = left+right+out if reverse else out+left+right
            assert merged == sorted(range(len(keys)), key=key)


def main():
    if not __debug__:
        raise RuntimeError("Run without -O so boundary assertions are active")
    for group in (big_arithmetic, representations, decimals, radix_bounds, float_bounds, stable_merge):
        group()
        print(f"[BOUND] {group.__name__} checked")
