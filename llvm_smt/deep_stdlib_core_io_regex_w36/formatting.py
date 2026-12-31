"""Decimal conversion, fixed-six fractions and ties-to-even."""

import re
from engine import A, Body, I, between, inside, literal, size, small
from z3 import BitVec, Bool, BoolVal, Implies, IntVal, Ints, Sum, ULE, substitute

B, W = "core/string_builder", "io/string_writer"
n, p, c, d, f, e, r, x, k = Ints("num pos capacity digits frac exp rem value half")
neg = Bool("negative")


def digits(body):
    # Recursive descent over the complete threshold tree, including inline returns.
    body.need("return if")
    tokens = iter(re.findall(r"if|else|\d[\d_]*u(?:32|64)|\d+|[{}]", body.body.split("{", 1)[1]))

    def branch(tok):
        if tok == "{":
            result = branch(next(tokens))
            if next(tokens) != "}":
                raise ValueError(body.row)
            return result
        if tok != "if":
            return IntVal(int(tok))
        threshold = literal(next(tokens))
        low = branch(next(tokens))
        if next(tokens) != "else":
            raise ValueError(body.row)
        return I(n < threshold, low, branch(next(tokens)))

    return branch("{")


for file, line, w, label in [
    (B, 767, 64, "builder64"),
    (B, 809, 32, "builder32"),
    (W, 23, 64, "writer64"),
]:
    b = Body(file, line)
    length = digits(b)
    domain = between(n, 0, (1 << w) - 1)
    spec = 1 + Sum(*[I(n >= 10**j, 1, 0) for j in range(1, len(str(1 << w)))])
    b.v(
        label + "_decimal_width_all_values",
        domain,
        length,
        substitute(length, (n, n + 1)),
        lambda z: z == spec,
        "include cutoff in lower subtree",
    )
    b.v(
        label + "_radix_pair_recurrence",
        A(domain, n >= 100),
        length,
        length - 1,
        lambda z: z == 2 + substitute(length, (n, n / 100)),
        "shorten digit count",
    )
b = Body(B, 831)
high = b.x(834, n)
lo = b.x(835, p, n, high, aliases={"Int64(": "("})
hi = b.x(836, p, high, aliases={"Int64(": "("})
b.v(
    "four_digit_lookup_pairs_bounded",
    A(small(p), between(n, 0, 9999)),
    lo,
    p + 2 * n,
    lambda z: A(between(hi - p, 0, 198), between(z - p, 0, 198), 100 * (hi - p) + (z - p) == 2 * n),
    "skip reduction modulo 100",
)
b = Body(B, 866)
quot = b.x(872, n)
rem = b.x(873, n, quot, aliases={"UInt32(": "("})
upper = b.x(874, rem)
lower = b.x(877, rem, upper, rx=r"Digits\((.*?),")
pre = A(b.g(871, n), n < 1 << 64)
b.v(
    "wide_decimal_remainder_narrows_safely",
    pre,
    rem,
    n,
    lambda z: between(z, 0, 99999999),
    "narrow unreduced value",
)
b.v(
    "wide_decimal_eight_digit_recomposition",
    pre,
    lower,
    rem,
    lambda z: A(between(upper, 0, 9999), between(z, 0, 9999), n == quot * 10**8 + upper * 10**4 + z),
    "retain upper quartet",
)
for line, guard, label in [(64, 67, "array"), (85, 89, "stack")]:
    b = Body(W, line)
    pre = A(b.g(guard, n), n < 1 << 64)
    quot = b.x(guard + 1, n)
    pair = b.x(guard + 2, n, quot, aliases={"Int64(": "("})
    b.v(
        label + "_two_digit_table_footprint",
        pre,
        pair,
        pair + 1,
        lambda z: A(inside(z, 200), inside(z + 1, 200), z % 2 == 0),
        "misalign table pair",
    )
    end = b.x(guard - 2, p, d)
    b.v(
        label + "_right_to_left_pair_cursor",
        A(between(d, 3, 20), between(p, 0, 1)),
        b.step(guard + 6, end),
        end - 1,
        lambda z: A(z >= p, z + 3 == p + d, z + 2 < 32),
        "retreat one digit only",
    )
b = Body(W, 157)
v = BitVec("signed", 64)
mag = I(v < 0, b.x(159, v, rx=r"\{ (.*?) \}", aliases={"UInt64(": "("}), v)
b.v(
    "signed_magnitude_including_int64_min",
    BoolVal(True),
    mag,
    I(v < 0, ~v, v),
    lambda z: A(ULE(z, 1 << 63), I(v < 0, -z, z) == v),
    "ones complement instead of two",
)
total = b.x(162, I(neg, 1, 0), d)
b.v(
    "signed_format_cursor_reserves_sign",
    A(size(p, c), between(d, 1, 19), p <= c, b.g(164, total, c, p)),
    b.x(170, p, total),
    p + d,
    lambda z: A(z <= c, z - p - d == I(neg, 1, 0)),
    "omit sign width",
)
b = Body(W, 228)
hi = b.x(249, f)
mid = b.x(251, b.x(250, f, hi))
lo = b.x(252, b.x(250, f, hi), mid)
b.v(
    "fixed_six_fraction_exact_partition",
    between(f, 1, 999999),
    lo,
    f % 10,
    lambda z: A(hi * 10000 + mid * 100 + z == f, *[between(a, 0, 99) for a in (hi, mid, z)]),
    "emit only units digit",
)
dot = b.x(239, p, I(neg, 1, 0), d)
length = b.x(230, I(neg, 1, 0), d)
b.v(
    "fixed_six_dot_and_fraction_fit",
    A(between(d, 1, 20), p == 0),
    length,
    length - 1,
    lambda z: A(dot + 6 < z, z <= 32, dot >= 1),
    "omit decimal point",
)
for file, line, cut, shift, roundline, label in [
    (W, 291, 295, 303, 307, "writer"),
    (B, 589, 593, 601, 605, "builder"),
]:
    b = Body(file, line)
    amount = b.x(shift, e)
    b.v(
        label + "_fixed6_shift_domain",
        b.g(cut, e),
        amount,
        amount + 1,
        lambda z: A(between(z, 1, 63), between(64 - z, 1, 63), between(z - 1, 0, 62)),
        "increase shift bias",
    )
    # rem and half are unsigned, use a symbolic parity bit from the quotient.
    up = b.g(roundline, r, k, x % 2, aliases={"(q & 1u64)": "parity"})
    b.v(
        label + "_round_nearest_ties_even",
        A(between(x, 0, (1 << 64) - 2), k > 0, between(r, 0, k * 2 - 1)),
        I(up, b.step(roundline + 1, x), x),
        I(r >= k, x + 1, x),
        lambda z: A(Implies(r == k, z % 2 == 0), Implies(r < k, z == x), Implies(r > k, z == x + 1)),
        "round all ties upward",
    )
