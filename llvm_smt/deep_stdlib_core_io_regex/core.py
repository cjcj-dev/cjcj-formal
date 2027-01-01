"""Checked slices, allocation policy, UTF-8 encoders and validators."""

import re
from engine import (
    A,
    Body,
    I,
    M,
    N,
    O,
    U,
    between,
    constant,
    expr,
    inside,
    literal,
    maximum,
    minimum,
    size,
    small,
    source,
)
from z3 import (
    BitVec,
    BitVecVal,
    BitVecs,
    BoolVal,
    Bools,
    Concat,
    Extract,
    Implies,
    IntVal,
    Ints,
    LShR,
    UGE,
    UGT,
    ULE,
    ULT,
    ZeroExt,
)

S, C, R, B, F = (
    "core/" + x for x in ("string", "string_common", "char_extension", "string_builder", "array")
)
n, i, j, k, l, p, c, d, s, t, a, z = Ints("n i j k l p c d s t a z")
closed, hs, he = Bools("closed hasStart hasEnd")
x, y = BitVecs("x y", 8)
# Signed indexes are bit-reinterpreted for the single unsigned bounds check.
for file, line, label in [
    (S, 327, "string"),
    (F, 369, "array"),
    (F, 406, "array_subscript"),
    (R, 171, "local_decode"),
]:
    b = Body(file, line)
    u, v = BitVecs("index length", 64)
    guard = b.g(411 if line == 406 else line + 1, u, v, aliases={"UInt64(": "("})
    b.v(
        label + "_unsigned_index_domain",
        v >= 0,
        guard,
        u >= v,
        lambda reject: N(reject) == inside(u, v),
        "compare signed indexes",
    )
b = Body(S, 3117)
b.v(
    "string_load_within_backing_view",
    A(small(n, p), size(i)),
    b.g(3118, i, n),
    i > n,
    lambda bad: Implies(
        N(bad), inside(b.x(3121, i, p, rx=r", (index .*)\)$", aliases={"Int64(": "("}), p + n)
    ),
    "permit one past end",
)
b = Body(S, 884)
start = I(b.g(888, i), 0, i)
b.v(
    "byte_scan_clamps_negative_origin",
    A(small(n), n > 0, N(b.g(885, i, n))),
    start,
    i,
    lambda o: A(inside(o, n), o >= i),
    "pass negative origin",
)
b = Body(S, 898)
b.v(
    "byte_scan_rebases_absolute_hit",
    A(small(n, p), between(i, p, p + n - 1)),
    b.x(901, i, p, rx=r"else \{ (.+) \}"),
    i,
    lambda h: A(inside(h, n), p + h == i),
    "return raw offset",
)
b = Body(S, 924)
b.v(
    "empty_needle_accepts_terminal_origin",
    A(small(n), i >= 0),
    N(b.g(928, i, n)),
    i < n,
    lambda ok: ok == between(i, 0, n),
    "exclude terminal position",
)
b = Body(S, 978)
b.v(
    "reverse_word_probe_stays_in_suffix",
    A(small(i, n), b.g(987, n, i)),
    b.step(988, n),
    n - 9,
    lambda o: A(o >= i, o + 8 <= n),
    "subtract nine",
)
b = Body(S, 3161)
end = I(b.g(3175, he), n, I(b.g(3171, closed), b.step(3172, j), j))
bad = b.g(3179, i, end, n)
b.v(
    "string_only_contiguous_steps",
    t != 0,
    N(b.g(3167, t)),
    t > 0,
    lambda ok: ok == (t == 1),
    "accept positive strides",
)
b.v(
    "string_open_end_overrides_closed_adjustment",
    A(small(n, i, j), i <= n, N(he)),
    end,
    j + 1,
    lambda e: e - i == n - i,
    "retain closed adjustment",
)
b.v(
    "string_closed_last_byte_included",
    A(small(n), inside(j, n), closed, he),
    end,
    j,
    lambda e: A(e <= n, e > j, e - j == 1),
    "omit increment",
)
b.v(
    "string_half_open_extent",
    small(n),
    bad,
    O(i < 0, end > n),
    lambda fail: Implies(N(fail), between(end - i, 0, n)),
    "omit order check",
)
for line, off, byte, label in [(3182, i, x, "start"), (3186, end, y, "end")]:
    guard = b.g(line, off, n, byte, aliases={b.match(line, r"(arrayGetUnchecked\(.*?\)\))")[1]: "byte"})
    b.v(
        "slice_" + label + "_excludes_continuations",
        A(small(n), N(bad)),
        guard,
        A(off < n, byte == 128),
        lambda g: g == A(off != n, UGE(byte, 128), ULT(byte, 192)),
        "check only byte 0x80",
    )
    b.v(
        "slice_" + label + "_never_loads_sentinel",
        A(small(n), N(bad)),
        guard,
        LShR(byte, 6) == 2,
        lambda g: Implies(g, inside(off, n)),
        "remove size short circuit",
    )
b = Body(S, 3137)
b.need("UInt32(Int64(this.start) + startIndex)", "UInt32(len)")
base, off = BitVecs("base offset", 64)
width = int(b.match(3139, r"UInt(\d+)\(")[1])
b.v(
    "nested_slice_start_roundtrips",
    A(ULE(base, U), ULE(off, U - base)),
    Extract(width - 1, 0, base + off),
    Extract(15, 0, base + off),
    lambda o: ZeroExt(64 - o.size(), o) == base + off,
    "narrow start to 16 bits",
)
b = Body(S, 4602)
op = b.match(4605, r"(\w+)\(used, size - used\)")[1]
cnt = {"min": minimum, "max": maximum}[op](i, n - i)
b.v(
    "repeat_prefix_nonoverlapping_copy",
    A(size(n), between(i, 1, n - 1)),
    cnt,
    n - i,
    lambda q: between(q, 1, i),
    "copy entire remainder",
)
b.v(
    "repeat_prefix_decreasing_work",
    A(size(n), between(i, 1, n - 1)),
    b.step(4607, i, cnt),
    i + i,
    lambda r: between(n - r, 0, n - i - 1),
    "double final short block",
)

# Derive each emitted octet from the real mask and shift expressions.
constants = {
    m[1]: literal(m[2])
    for row in source(C)[1]
    if (m := re.search(r"const (\w+): UInt(?:32|8) = (0[xb][0-9a-fA-F]+|\d+)", row))
}


def masks(text):
    return re.sub(
        r"\b(?:LOW_\d_MASK|HIGH_\d_MASK|SHIFT_\d+|UTF8_\d_MAX)\b", lambda m: str(constants[m[0]]), text
    )


ch = BitVec("scalar", 32)
scalar = A(ULE(ch, 0x10FFFF), O(ULT(ch, 0xD800), UGT(ch, 0xDFFF)))
enc = Body(R, 240)
widthfn = Body(R, 146)
width = IntVal(-1)
for h in reversed(range(1, 5)):
    m = widthfn.match(148 + h, r"case (.*?) => (\d+)")
    width = I(expr(masks(m[1]), ch), int(m[2]), width)
for h, first in enumerate([242, 245, 249, 254], 1):
    low, high = [(0, 127), (128, 2047), (2048, 65535), (65536, 0x10FFFF)][h - 1]
    pre = A(scalar, UGE(ch, low), ULE(ch, high))
    widthfn.v(
        f"rune_width_{h}_minimal_encoding",
        pre,
        width,
        I(ch == high, h + 1, width),
        lambda w: w == h,
        "move inclusive width cutoff",
    )
    out = []
    for idx in range(h):
        m = enc.match(first + idx, r"arr, (.*?), UInt8\((.*)\)\)")
        out.append(Extract(7, 0, expr(masks(m[2]), ch)))
    head = [0, 0xC0, 0xE0, 0xF0][h - 1]
    headmask = [127, 31, 15, 7][h - 1]

    def decode(os):
        val = ZeroExt(24, os[0] & headmask)
        for o in os[1:]:
            val = (val << 6) | ZeroExt(24, o & 63)
        return val

    enc.v(
        f"utf8_{h}_payload_roundtrip",
        pre,
        out,
        out[:-1] + [out[-1] & 0xFE],
        lambda os: decode(os) == ch,
        "clear final payload bit",
    )
    enc.v(
        f"utf8_{h}_unique_leading_boundary",
        pre,
        out,
        [out[0] ^ 128] + out[1:],
        lambda os: A((os[0] & (~headmask)) == head, *[(o & 192) == 128 for o in os[1:]]),
        "toggle leader high bit",
    )
    if h == 1:
        continue
    start = {2: 59, 3: 103, 4: 183}[h]
    b = Body(C, start)
    bs = BitVecs("byte1 byte2 byte3 byte4", 8)[:h]
    lead = A(UGE(bs[0], head), ULE(bs[0], head + headmask))
    reject = [
        b.g(line, *[bs[int(num) - 1] for num in dict.fromkeys(re.findall(r"byte(\d)", b.at(line)))])
        for line in {2: [65], 3: [111, 116, 121], 4: [192, 197, 202, 207]}[h]
    ]
    valid = N(O(*reject))
    val = decode(bs)
    legal = A(
        UGE(val, low),
        ULE(val, high),
        O(ULT(val, 0xD800), UGT(val, 0xDFFF)),
        *[(o & 192) == 128 for o in bs[1:]],
    )
    b.v(
        f"decode_{h}_complete_scalar_domain",
        lead,
        valid,
        N(O(False, *reject[1:])),
        lambda ok: ok == legal,
        "drop continuation rejection",
    )
    b.v(
        f"decode_{h}_truncation_before_load",
        A(small(n, i), i <= n),
        N(b.g(start + 1, i, n)),
        i + h - 1 <= n,
        lambda ok: Implies(ok, inside(i + h - 1, n)),
        "reduce required bytes by one",
    )
    if h >= 3:
        b.v(
            f"decode_{h}_reject_overlong",
            lead,
            valid,
            N(O(reject[0], *reject[2 if h == 3 else 3 :])),
            lambda ok: Implies(ok, UGE(val, low)),
            "skip lower scalar cutoff",
        )
        b.v(
            f"decode_{h}_scalar_ceiling_or_surrogate",
            lead,
            valid,
            N(O(*reject[:-1])),
            lambda ok: Implies(ok, A(ULE(val, 0x10FFFF), O(ULT(val, 0xD800), UGT(val, 0xDFFF)))),
            "omit final restricted lead pair",
        )
    q = Body(C, {2: 84, 3: 160, 4: 252}[h])
    if h == 2:
        test = N(q.g(90, *bs))
    if h == 3:
        test = A(N(q.g(169, *bs[1:])), q.x(172, *bs[:2]))
    if h == 4:
        test = A(N(q.g(262, q.x(261, *bs[1:]), bs[0])), q.x(265, *bs[:2]))
    q.v(
        f"boolean_validator_{h}_agrees_with_decoder",
        lead,
        test,
        bs[0] != 0,
        lambda ok: ok == valid,
        "accept on nonzero leader alone",
    )
    for key, line, step, label in [(S, 3728, 3732 + 5 * h, "check"), (C, 290, 293 + 3 * h, "throw")]:
        loop = Body(key, line)
        loop.need(f"checkUtf8Of{h}Bytes")
        loop.v(
            f"{label}_utf8_{h}_cursor_alignment",
            A(small(n, i), i + h <= n),
            loop.step(step, i),
            i + h - 1,
            lambda k: A(k <= n, k - i == h),
            "advance into last continuation",
        )
b = Body(R, 295)
guard = O(b.g(296, i), b.g(312, i, n, l))
b.v(
    "rune_write_fits_exactly",
    A(size(n), between(l, 1, 4)),
    N(guard),
    A(i >= 0, i <= n),
    lambda ok: ok == A(i >= 0, i + l <= n),
    "ignore encoded width",
)
b = Body(R, 208)
b.v(
    "reverse_decode_skips_only_continuations",
    BoolVal(True),
    b.g(214, x, 128, 192),
    UGE(x, 128),
    lambda more: more == (Extract(7, 6, x) == 2),
    "skip multibyte leader too",
)
b = Body(C, 272)
for line, delta, w in [(274, 278, 32), (280, 283, 8)]:
    b.v(
        f"ascii_block_{w}_load_and_progress",
        A(small(i, n), b.g(line, i, n)),
        b.step(delta, i),
        i + w + 1,
        lambda end: A(end <= n, end > i, end - i == w),
        "advance past inspected block",
    )


# Builder. Capacities use nonnegative Int64, encoded string lengths UInt32.
for label, line, guard, required, cut, choose in [
    ("builder_append", 305, 306, 309, 310, 311),
    ("builder_reserve", 714, 718, 721, 723, 728),
    ("builder_expand", 747, 748, 751, 753, 754),
]:
    b = Body(B, line)
    pre = A(size(c, p, l), p <= c, l > c - p)
    overflow = b.g(guard, l, p)
    req = b.x(required, p, l)
    sat_guard = b.g(cut, c)
    if line == 714:
        scaled = b.x(726, c, rx=r"^(.*)$")
    else:
        scaled = b.x(cut, c, rx=r"else \{ (.+) \}")
    candidate = I(sat_guard, M, scaled)
    capacity = I(b.g(choose, candidate, req), req, candidate)
    b.v(
        label + "_overflow_cutoff",
        pre,
        overflow,
        l >= M - p,
        lambda bad: bad == (p + l > M),
        "reject exact Int64 maximum",
    )
    b.v(
        label + "_growth_saturates",
        A(pre, N(overflow)),
        candidate,
        scaled,
        lambda cap: A(cap <= M, cap >= c, cap == minimum(M, scaled)),
        "remove saturation branch",
    )
    b.v(
        label + "_enough_room_for_suffix",
        A(pre, N(overflow)),
        capacity,
        candidate,
        lambda cap: A(cap - c > 0, cap - p >= l, cap <= M),
        "ignore required minimum",
    )
    b.v(
        label + "_growth_policy_lower_bound",
        A(pre, N(overflow)),
        capacity,
        req,
        lambda cap: cap >= minimum(scaled, M),
        "discard geometric slack",
    )
b = Body(B, 126)
b.v(
    "builder_string_length_lossless_narrowing",
    size(p),
    N(b.g(127, p, aliases={"Int64(": "("})),
    p <= U + 1,
    lambda ok: Implies(ok, p % (U + 1) == p),
    "admit 2^32 bytes",
)
b = Body(B, 270)
b.v(
    "append_direct_path_no_overrun",
    A(size(c, p), p <= c, small(l), l > 0),
    N(b.g(274, c, p, l)),
    l <= c,
    lambda direct: Implies(direct, b.x(301, p, l) <= c),
    "compare against total capacity",
)
for line in [283, 286, 289, 292, 295]:
    limit = int(b.match(line, r"<= (\d+)")[1])
    first = int(b.match(line + 1, r", (\d+)\)")[1])
    m = b.match(line + 2, r"src (.*?), dest (.*?), (\d+)\)")
    src = expr("src " + m[1], s, l)
    dst = expr("dest " + m[2], p, l)
    last = int(m[3])
    pre = A(small(l, s), l > limit // 2, b.g(line, l), size(p, c), p + l <= c, inside(i, l))
    b.v(
        f"append_upto_{limit}_overlap_covers_all_bytes",
        pre,
        dst,
        dst + 1,
        lambda offset: A(
            offset >= p,
            offset + last <= c,
            src - s == offset - p,
            O(i < first, inside(p + i - offset, last)),
        ),
        "shift trailing copy right",
    )
b = Body(B, 345)
b.v(
    "builder_self_append_disjoint_halves",
    A(size(c, p), p > 0, p <= c),
    N(b.g(350, c, p, p)),
    p <= c,
    lambda ok: Implies(ok, b.step(354, p, p) <= c),
    "ignore occupied prefix",
)
b = Body(B, 533)
width = I(b.g(535, l, d), l, d)
pad = b.x(538, p, width, d)
b.v(
    "decimal_prefix_padding_partition",
    A(between(d, 1, 20), small(l, p)),
    pad,
    p + width,
    lambda end: A(end >= p, end + d == p + maximum(d, l)),
    "omit digit subtraction",
)

# Explicit slices, range normalization, and count clamping.
b = Body(F, 338)
guard = b.g(339, i, l, n)
b.v(
    "slice_exact_admission",
    A(size(n), between(i, -M - 1, M), between(l, -M - 1, M)),
    N(guard),
    A(i >= 0, l >= 0, i <= n),
    lambda ok: ok == A(i >= 0, l >= 0, i + l <= n),
    "remove residual bound",
)
b.v(
    "slice_raw_base_and_extent",
    A(size(n, p), n + p <= M, N(guard)),
    b.x(342, p, i, rx=r"rawptr, (.*), len"),
    i,
    lambda off: A(off >= p, off + l <= p + n, off - p == i),
    "forget parent view offset",
)
b = Body(F, 653)
legal = b.x(654, i, j, n, rx=r"^(.*)$")
for label, mut in [
    ("lower", A(i <= j, j <= n)),
    ("order", A(i >= 0, j <= n)),
    ("upper", A(i >= 0, i <= j)),
]:
    b.v(
        "array_range_" + label + "_bound",
        size(n),
        legal,
        mut,
        lambda ok: Implies(ok, A(between(i, 0, n), between(j - i, 0, n - i))),
        "remove " + label + " comparison",
    )
b = Body(F, 666)
start = I(b.g(667, hs), i, 0)
end = I(b.g(672, he), j, n)
delta = I(b.g(678, t), int(b.at(679)), int(b.at(681)))
adjusted = I(b.g(677, closed, he), end + delta, end)
b.v(
    "range_default_start_is_origin",
    A(size(n), N(hs)),
    start,
    i,
    lambda a: n - a == n,
    "use unspecified start",
)
b.v(
    "range_default_end_not_extended",
    A(size(n), N(he), closed),
    adjusted,
    n + delta,
    lambda a: a == n,
    "extend omitted closed end",
)
for sign, tag in [(1, "ascending"), (-1, "descending")]:
    b.v(
        "closed_" + tag + "_inclusive_cardinality",
        A(small(i, j, n), he, hs, closed, t * sign > 0, sign * (j - i) >= 0),
        adjusted,
        end,
        lambda x: (x - start) * sign == (j - i) * sign + 1,
        "leave closed end unadjusted",
    )
b = Body(F, 605)
b.need("!isLegal(start_, end_)")
b.v(
    "range_view_unit_stride",
    t != 0,
    N(b.g(606, t)),
    t >= 1,
    lambda ok: ok == (t == 1),
    "allow strided views",
)
b.v(
    "range_view_end_reconstruction",
    A(size(n, p), p + n <= M, legal),
    b.x(616, j, i, rx=r", (end_ .*)\)$"),
    j,
    lambda extent: p + i + extent == p + j,
    "use end as length",
)
b = Body(F, 517)
b.v(
    "range_assignment_exact_size",
    A(size(n, l), legal),
    N(b.g(529, b.x(528, j, i), l)),
    l <= j - i,
    lambda ok: Implies(ok, i + l == j),
    "allow shorter source",
)
b = Body(F, 53)
b.need("UInt64(-(step + 1)) + 1", "magnitude / stride", "quotient * stride != magnitude")
step = BitVec("step", 64)
absstep = I(step < 0, -(step + 1) + 1, step)
b.v(
    "clone_stride_unsigned_min_int",
    step != 0,
    absstep,
    I(step < 0, -(step + 1), step),
    lambda m: A(UGT(m, 0), ULE(m, 1 << 63), I(step < 0, -m, m) == step),
    "drop compensating unit",
)
# Euclidean quotient abstracted by quotient*stride and remainder.
prod, rem = Ints("product remainder")
ceil = I(b.g(66, k, t, n), 1, 0) + k
b.v(
    "clone_ceil_division_terminal",
    A(size(k, n), between(t, 1, M), prod == k * t, between(rem, 0, t - 1), n == prod + rem),
    ceil,
    k,
    lambda q: A(q * t >= n, (q - 1) * t < n),
    "round down partial stride",
)
b = Body(F, 1156)
b.v(
    "array_step_positive_divisor",
    between(t, -M - 1, M),
    N(b.g(1157, t)),
    t >= 0,
    lambda ok: Implies(ok, t > 0),
    "permit zero divisor",
)
new = b.x(1162, n, t)
b.v(
    "step_last_sample_precedes_end",
    A(size(n, t), n > 0, t > 0),
    new,
    (n / t) + 1,
    lambda count: A(count >= 1, (count - 1) * t < n, count * t >= n),
    "divide full length",
)
b = Body(F, 1210)
take = {"min": minimum, "max": maximum}[b.match(1217, r"= (\w+)\(")[1]](k, n)
b.v(
    "take_clamps_to_available",
    A(size(n, k), k > 0),
    take,
    k,
    lambda count: A(count <= n, count <= k, O(count == k, count == n)),
    "omit clamp",
)
b = Body(F, 1249)
left = b.x(1256, n, k)
skip = I(b.g(1257, left), 0, left)
b.v(
    "skip_take_partition",
    A(size(n, k), k > 0),
    skip,
    left,
    lambda m: A(m >= 0, take + m == n),
    "retain negative remainder",
)
b = Body(F, 859)
ok = A(N(b.g(860, l)), N(b.g(863, l)), N(b.g(866, i, j)), N(b.g(869, i, n)), N(b.g(872, j, c)))
residual = b.g(875, l, n, i, c, j)
for label, limit, base, mut in [("source", n, i, l > c - j), ("destination", c, j, l > n - i)]:
    b.v(
        "copy_" + label + "_last_byte",
        A(size(n, c), ok),
        residual,
        mut,
        lambda bad: Implies(N(bad), inside(base + l - 1, limit)),
        "omit " + label + " residual check",
    )
b = Body(F, 20)
half = b.x(26, n)
b.v(
    "parallel_copy_disjoint_cover",
    A(size(n), n >= 2),
    half,
    n,
    lambda q: A(q > 0, n - q > 0, n - q >= q, n - q <= q + 1),
    "delegate entire copy to first worker",
)


# SWAR operations. Each lane is an unsigned byte. Quantify over every word.
word = BitVec("word", 64)
ones = constant(S, "SWAR_ONES")
lanes = [Extract(8 * i + 7, 8 * i, word) for i in range(8)]
anyzero = O(*[u == 0 for u in lanes])
b = Body(S, 4465)
test = b.x(4466, word, ones)
b.v(
    "swar_zero_detection_with_cross_byte_borrows",
    BoolVal(True),
    test,
    (word & 0x8080808080808080) != 0,
    lambda z: z == anyzero,
    "omit subtract and complement",
)
b = Body(S, 4402)
mask = literal(b.match(4403, r"= (\w+)")[1])
flags = b.x(4404, word, mask)
spec = Concat(*[I(u == 0, BitVecVal(1, 8), BitVecVal(0, 8)) for u in lanes[::-1]])
b.v(
    "swar_exact_zero_flags_per_lane",
    BoolVal(True),
    flags,
    LShR(flags, 1),
    lambda z: z == spec,
    "shift one extra bit",
)
b = Body(S, 4410)
b.v(
    "swar_splat_preserves_all_octets",
    BoolVal(True),
    b.x(4411, ZeroExt(56, x), ones, aliases={"UInt64(": "("}),
    ZeroExt(56, x) * (ones - 1),
    lambda z: z == Concat(*([x] * 8)),
    "omit low multiplier lane",
)
lowest = highest = BitVecVal(8, 64)
for index, u in enumerate(lanes):
    highest = I(u == 0, index, highest)
    lowest = I(lanes[7 - index] == 0, 7 - index, lowest)
b = Body(S, 4473)
first = b.x(4474, flags, aliases={"Int64(": "("})
b.v(
    "swar_first_flag_lowest_zero_byte",
    anyzero,
    first,
    first + 1,
    lambda z: z == lowest,
    "move past first flag",
)
b = Body(S, 4480)
fold = b.x(4481, flags)
for line in [4482, 4483]:
    fold = fold | b.x(line, fold, rx=r"\|= (.*)")
last = b.x(4484, fold, ones, aliases={"Int64(": "("})
b.v(
    "swar_last_flag_highest_zero_byte",
    anyzero,
    last,
    last + 1,
    lambda z: z == highest,
    "omit final decrement",
)
b = Body(S, 783)
limits = [int(w) for w in re.findall(r"case len >= (\d+)", b.body)]
for hi, lo in zip(limits, limits[1:]):
    b.need("end - " + str(lo))
    pre = A(between(n, lo, hi - 1), inside(i, n))
    b.v(
        f"short_ascii_{lo}_two_ends_cover_every_byte",
        pre,
        n - lo,
        n - lo - 1,
        lambda tail: A(tail >= 0, tail + lo <= n, O(i < lo, inside(i - tail, lo))),
        "move trailing load one byte left",
    )
b.v(
    "tiny_ascii_middle_sample_covers_three",
    A(between(n, 1, 3), inside(i, n)),
    b.x(799, n, rx=r"\((len >> \d+)\)"),
    0,
    lambda mid: O(i == 0, i == mid, i == n - 1),
    "repeat first sample",
)
