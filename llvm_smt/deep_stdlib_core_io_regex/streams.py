"""Single-step stream simulations. Counts obey InputStream.read's contract."""

import re
from engine import A, Body, I, M, N, O, between, constant, inside, literal, maximum, minimum, size, small
from z3 import BitVec, BitVecVal, BitVecs, BoolVal, Bools, Concat, Implies, Ints, ULT, ZeroExt

BB, BI, BO, SR, SW = [
    "io/" + f
    for f in (
        "byte_buffer",
        "buffered_input_stream",
        "buffered_output_stream",
        "string_reader",
        "string_writer",
    )
]
p, n, c, k, l, j, r, d, i = Ints("cursor available capacity count length pos read delta i")
h, closed, resource = Bools("h closed resource")
state = A(size(p, c), between(p + n, 0, c))
live = A(state, n > 0)
for file, line, label, positive in [
    (BB, 40, "byte", False),
    (BI, 44, "input", True),
    (BO, 55, "output", True),
]:
    q = Body(file, line)
    q.v(
        label + "_capacity_initial_domain",
        between(c, -M - 1, M),
        N(q.g(line + 1, c)),
        c >= 0 if positive else c > 0,
        lambda ok: ok == (c > 0 if positive else c >= 0),
        "change zero capacity admission",
    )
q = Body(BB, 116)
take = I(q.g(124, n, l), l, n)
pre = A(state, N(q.g(117, n)), size(l), N(q.g(121, l)))
pos = q.step(130, p, take)
rem = q.step(131, n, take)
q.v(
    "byte_read_bounded_progress",
    pre,
    take,
    maximum(l, n),
    lambda x: A(x >= 1, x <= l, x <= n, O(x == l, x == n)),
    "use maximum",
)
q.v(
    "byte_read_conserves_logical_end",
    pre,
    rem,
    n + take,
    lambda x: A(pos + x == p + n, x >= 0, x < n),
    "add read count to remaining",
)
q.v(
    "byte_read_cursor_monotone_bounded",
    pre,
    pos,
    p + l,
    lambda x: A(p < x, x <= c, x - p <= l),
    "advance by requested size",
)
q.v(
    "byte_read_past_end_stops",
    state,
    q.g(117, n),
    n == 0,
    lambda eof: eof == (p >= p + n),
    "test only equality",
)
q = Body(BB, 162)
q.v(
    "readbyte_last_consumes_one",
    live,
    q.step(168, n),
    n,
    lambda x: A(q.step(167, p) + x == p + n, x >= 0),
    "retain length",
)
q.v(
    "readbyte_access_guard",
    state,
    N(q.g(163, n)),
    n >= 0,
    lambda ok: Implies(ok, inside(p, c)),
    "read at EOF",
)
q = Body(BB, 312)
q.need("this.start = pos", "case End(offset) => this.start + this._length + offset")
new = q.step(323, n, p, j)
pre = A(state, size(j))
q.v(
    "seek_conserves_absolute_end",
    pre,
    new,
    n - j,
    lambda x: j + x == p + n,
    "subtract absolute position",
)
q.v(
    "seek_past_end_signed_distance",
    pre,
    new,
    maximum(0, new),
    lambda x: A(between(x, -M, M), (x < 0) == (j > p + n)),
    "clamp negative remainder",
)
rel = q.x(316, p, n, d, rx=r"=> (.*)")
q.v(
    "seek_from_end_zeroes_prior_displacement",
    A(state, size(rel)),
    n + p - rel,
    n - rel,
    lambda x: x == -d,
    "discard previous cursor",
)
q = Body(BB, 226)
clamp = I(q.g(242, p, l), l, p)
q.v(
    "set_length_clamps_and_preserves_prefix",
    A(state, size(l)),
    clamp,
    p,
    lambda x: A(between(x, 0, l), x <= p, O(x == l, x == p)),
    "leave cursor after truncation",
)
q.v(
    "set_length_remaining_reconstructs_target",
    A(state, size(l)),
    q.x(246, l, clamp),
    l,
    lambda x: A(x >= 0, clamp + x == l),
    "ignore read prefix",
)
q = Body(BB, 372)
overflow = q.g(373, c, k)
q.v(
    "checked_growth_full_signed_domain",
    size(c, k),
    overflow,
    c >= M - k,
    lambda x: N(x) == (c + k <= M),
    "exclude exact maximum",
)
q.v(
    "checked_growth_room",
    A(size(c, k), N(overflow)),
    q.x(376, c, k),
    c - k,
    lambda x: A(x >= c, x - c == k, x <= M),
    "subtract increment",
)
q = Body(BB, 346)
scale = q.x(348, c, rx=r", \((.*)\)\)")
grown = c + scale
cap = I(q.g(349, grown, l), l, grown)
q.v(
    "byte_grow_meets_both_minima",
    A(size(c, l), grown <= M),
    cap,
    grown,
    lambda x: A(x >= l, x >= c, x <= M),
    "ignore caller minimum",
)
q.v(
    "byte_grow_prefix_copy_fits",
    A(state, size(l), grown <= M),
    q.x(354, p, n, rx=r", (start .*)\)"),
    p,
    lambda x: between(x, 0, minimum(c, cap)),
    "copy to seek position",
)
q = Body(BB, 257)
fast = O(q.g(262, n, c, p, k), q.g(266, n, c, p, k))
tail = p + maximum(n, 0)
q.v(
    "reserve_fast_path_exact_free_space",
    A(state, size(k)),
    fast,
    c - p - n >= k,
    lambda ok: ok == (tail + k <= c),
    "use negative length as space",
)
q.v(
    "reserve_growth_base_covers_gap",
    A(state, size(k), N(fast)),
    I(q.g(270, n), c, p) + k,
    c + k,
    lambda x: x >= tail + k,
    "always use allocated capacity",
)
q = Body(BB, 182)
used = I(q.g(183, n), n, 0)
pos = q.x(184, p, used)
pre = A(state, size(k), tail + k <= M)
q.v(
    "write_range_reserves_before_copy",
    pre,
    q.g(185, k, c, pos),
    k > c - p,
    lambda need: N(need) == (pos + k <= c),
    "ignore unread suffix",
)
q.v(
    "write_range_extends_after_seek",
    pre,
    q.x(187, used, k),
    n + k,
    lambda x: A(x >= 0, p + x == maximum(p, p + n) + k),
    "reuse negative remainder",
)
q = Body(BB, 216)
pos = q.x(218, p, I(q.g(217, n), n, 0))
q.v(
    "writebyte_full_buffer_requires_growth",
    state,
    q.g(219, pos, c),
    pos > c,
    lambda g: Implies(N(g), inside(pos, c)),
    "omit equality",
)
q.v(
    "writebyte_logical_end_monotone",
    A(state, tail < M),
    q.x(223, used),
    used,
    lambda x: p + x == tail + 1,
    "omit increment",
)

# Buffered input
q = Body(BI, 69)
buf = A(size(p, n, c), p + n <= c, c > 0)
fast = q.g(79, l, n)
q.v(
    "input_fast_copy_both_bounds",
    A(buf, size(l), l > 0),
    fast,
    l <= c,
    lambda ok: Implies(ok, A(p + l <= c, l <= n)),
    "compare with capacity",
)
q.v(
    "input_fast_copy_conservation",
    A(buf, size(l), l > 0, fast),
    q.step(82, n, l),
    n + l,
    lambda x: A(x >= 0, x + q.step(81, p, l) == p + n),
    "invert decrement",
)
bulk = q.x(102, l, c)
q.v(
    "aligned_read_maximum_block",
    A(buf, n == 0, size(l), q.g(101, l, c)),
    bulk,
    bulk + c,
    lambda x: A(between(x, c, l), l - x < c, x % c == 0),
    "round up a block",
)
pre = A(buf, size(k, l), k + l <= M, l >= c, between(r, 1, bulk))
q.v(
    "input_bulk_destination_partition",
    pre,
    q.step(108, k, r),
    k + bulk,
    lambda x: A(x > k, x + q.step(109, l, r) == k + l),
    "account requested block on partial read",
)
q.v(
    "input_bulk_loop_variant",
    pre,
    q.step(109, l, r),
    l + r,
    lambda x: between(x, 0, l - 1),
    "increase remainder",
)
take = I(q.g(118, n, l), n, l)
pre = A(buf, n > 0, l > 0, size(k, l), k + l <= M)
q.v(
    "input_partial_refill_copy_bounds",
    pre,
    take,
    l,
    lambda x: A(between(x, 1, n), p + x <= c, k + x <= k + l),
    "copy all requested bytes",
)
q.v(
    "input_partial_refill_dual_conservation",
    pre,
    q.step(127, k, take),
    k + n,
    lambda x: A(
        q.step(125, p, take) + q.step(126, n, take) == p + n,
        x + q.step(128, l, take) == k + l,
        x - k == q.step(125, p, take) - p,
    ),
    "count all buffered data",
)
q.v(
    "input_partial_failure_returns_only_progress",
    size(k),
    q.g(131, k),
    k >= 0,
    lambda ok: ok == (k != 0),
    "swallow error before progress",
)
q = Body(BI, 171)
after = I(q.g(173, r), r, int(q.match(177, r"= (-?\d+)")[1]))
q.v(
    "refill_empty_sets_eof_sentinel",
    A(size(c), between(r, 0, c)),
    after,
    r,
    lambda x: A(x <= c, (x == -1) == (r == 0), x != 0),
    "retain zero on EOF",
)
q = Body(BI, 141)
q.v(
    "input_read_byte_consumption",
    A(buf, n > 0),
    q.step(154, p),
    p,
    lambda x: A(x <= c, x + q.step(152, n) == p + n),
    "forget cursor increment",
)
q = Body(BI, 219)
unread = I(q.g(221, n), n, int(q.at(224)))
q.v(
    "input_eof_no_phantom_unread",
    n >= -1,
    unread,
    n,
    lambda x: A(x >= 0, x == maximum(0, n)),
    "expose EOF sentinel",
)
q = Body(BI, 208)
q.v(
    "input_seek_relative_to_logical_position",
    A(n >= -1, size(p), p >= unread, size(p - unread + d)),
    q.x(210, d, unread, rx=r"seek\(Current\((.*)\)\)", aliases={"unreadLength()": "unread"}),
    d,
    lambda offset: p + offset == p - unread + d,
    "ignore lookahead",
)
q = Body(BI, 240)
q.v(
    "remaining_length_includes_lookahead",
    A(size(p, l), p <= l, between(n, 0, p)),
    q.x(249, l, q.x(243, p, n, aliases={"unreadLength()": "u"}), rx=r"^(.*)$"),
    l - p,
    lambda x: x == l - p + n,
    "use physical position",
)

# Buffered output. Downstream writes are atomic on success.
q = Body(BO, 71)
out = A(size(c, p), p <= c, c > 0)
pre = A(out, between(l, 1, M))
fast = q.g(81, l, c, p)
direct = q.g(88, l, c)
newpos = I(fast, q.step(83, p, l), I(direct, 0, l))
sent = I(fast, 0, I(q.g(87, p), p, 0) + I(direct, l, 0))
q.v(
    "output_fast_append_bounded",
    pre,
    fast,
    l < c,
    lambda ok: Implies(ok, p + l <= c),
    "ignore occupancy",
)
q.v(
    "output_write_all_paths_conserve_bytes",
    pre,
    sent,
    I(fast, 0, I(direct, l, 0)),
    lambda x: A(x + newpos == p + l, between(newpos, 0, c)),
    "omit old buffered prefix",
)
q.v(
    "output_large_write_bypasses_buffer",
    pre,
    newpos,
    I(fast, p + l, l),
    lambda x: Implies(l >= c, x == 0),
    "stage oversize writes",
)
q = Body(BO, 101)
slot = I(q.g(106, p, c), 0, p)
q.v("output_byte_flush_before_full_slot", out, slot, p, lambda x: inside(x, c), "skip full flush")
q.v(
    "output_byte_preserves_stream_size",
    out,
    q.step(110, slot),
    slot + 2,
    lambda x: A(x <= c, x + I(p == c, c, 0) == p + 1),
    "double increment",
)
q = Body(BO, 113)
q.need("_closed || ((outputStream as Resource)?.isClosed() ?? false)")
q.v(
    "output_closed_if_either_layer_closed",
    any_input := BoolVal(True),
    O(closed, A(resource, h)),
    closed,
    lambda x: N(x) == A(N(closed), O(N(resource), N(h))),
    "ignore resource closure",
)
q = Body(BO, 117)
q.need("outputStream.write(outBuf.slice(0, curPos))")


def flush(p):
    return I(q.g(118, p), I(q.g(121, p, c), c, p), 0), I(q.g(118, p), int(q.at(126).split()[-1]), p)


sent, rest = flush(p)
q.v("flush_exact_pending_prefix", out, sent, I(p > 0, c, 0), lambda x: x == p, "write stale tail")
q.v(
    "flush_twice_idempotent",
    out,
    rest,
    p,
    lambda x: A(flush(x)[0] + sent == p, x == 0),
    "retain pending bytes",
)
q = Body(BO, 144)
q.v(
    "reset_drains_open_stream",
    out,
    I(q.g(145, closed), sent, 0),
    0,
    lambda x: Implies(N(closed), x == p),
    "discard on reset",
)
q = Body(BO, 158)
q.need("finally {", "outputStream.close()", "_closed = true")
q.v(
    "close_finally_runs_after_flush_failure",
    any_input,
    q.g(159, closed, aliases={"isClosed()": "closed"}),
    A(N(closed), h),
    lambda x: x == N(closed),
    "close only after successful flush",
)

# UTF-8 input and output.
default = constant("io/stream", "DEFAULT_BUFFER_CAPACITY")
q = Body(SR, 186)
q.v(
    "reader_consumption_keeps_refill_end",
    A(buf, between(r, 1, n)),
    q.step(188, n, r),
    n - 1,
    lambda x: A(x >= 0, x + q.step(187, p, r) == p + n),
    "subtract one for multibyte rune",
)
q = Body(SR, 194)
q.v(
    "reader_refill_threshold_covers_all_widths",
    A(buf, between(l, 1, 4)),
    q.g(196, n),
    n < 3,
    lambda guard: Implies(N(guard), n >= l),
    "lower threshold to three",
)
q = Body(SR, 206)
pre = A(buf, c == default, between(l, 1, 4), q.g(207, l, n))
space = q.x(212, c, n, rx=r", (inputBIS.inBuf.size .*)\)\)")
q.v(
    "reader_compaction_leaves_required_space",
    pre,
    space,
    c - p - n,
    lambda x: A(x >= l - n, x + n == c),
    "retain consumed prefix",
)
q.v(
    "reader_partial_rune_rejects_eof",
    A(pre, between(r, 0, space)),
    q.g(213, r),
    r < 0,
    lambda fail: Implies(N(fail), r > 0),
    "accept empty refill",
)
q.v(
    "reader_refill_variant_and_capacity",
    A(pre, between(r, 1, space)),
    q.step(216, n, r),
    r,
    lambda x: A(x <= c, l - x < l - n),
    "overwrite preserved byte count",
)
q = Body(SR, 55)
byte, following = BitVecs("byte following", 8)
guard = q.g(64, k, n, byte, aliases={"bytes[start + count]": "byte"})
crlf = q.x(
    66,
    byte,
    following,
    aliases={"bytes[start + count]": "byte", "bytes[start + count + 1]": "following"},
)
pre = A(buf, between(k, 0, n))
q.v(
    "readline_cr_lookahead_valid",
    pre,
    guard,
    k < n,
    lambda ok: Implies(A(ok, byte == 13), inside(p + k + 1, p + n)),
    "look beyond trailing CR",
)
q.v(
    "readline_delimiter_consumption",
    A(pre, guard),
    k + I(crlf, 2, 1),
    k + 2,
    lambda x: A(x <= n, x > k),
    "always consume two bytes",
)
q = Body(SR, 150)
q.v(
    "readuntil_ascii_delimiter_included",
    A(
        buf,
        between(k, 0, n),
        q.g(159, k, n, byte, following, aliases={"input.inBuf[start + count]": "b"}),
    ),
    q.x(160, k, rx=r"Info\((.*)\)"),
    k,
    lambda x: A(x <= n, x > k),
    "leave delimiter unconsumed",
)
q = Body(SW, 182)
pos = I(q.g(186, l, c, p), 0, p)
q.v(
    "writer_ensure_space_after_flush",
    A(out, between(l, 1, c)),
    pos,
    p,
    lambda x: x + l <= c,
    "skip flush",
)
q = Body(SW, 378)
needed = int(q.match(379, r"Buf\((\d+)")[1])
q.v(
    "writer_rune_advance_fits_default_buffer",
    A(out, c == default, l == needed, between(r, 1, 4)),
    q.step(381, pos, r),
    pos + 1,
    lambda x: A(x <= c, x - pos == r),
    "count runes instead of bytes",
)
q = Body(SW, 391)
fast = q.g(397, l, c, p)
q.v(
    "writeln_reserves_newline_slot",
    A(out, small(l)),
    fast,
    l <= c - p,
    lambda ok: Implies(ok, inside(p + l, c)),
    "allow exact string fit",
)
q.v(
    "writeln_cursor_past_delimiter",
    A(out, small(l), fast),
    q.x(401, p, l),
    p + l,
    lambda x: A(x <= c, x - 1 == p + l),
    "omit delimiter increment",
)


# Little-endian word construction and line-scan fast path.
q = Body(SR, 243)
lanes = BitVecs("b0 b1 b2 b3 b4 b5 b6 b7", 8)
parts = re.findall(r"UInt64\(bytes.getUnchecked\(i(?: \+ (\d+))?\)\)(?: << (\d+))?", q.body)
q.need("bytes.getUnchecked(i)")
word = BitVecVal(0, 64)
for idx, shift in parts:
    word = word | (ZeroExt(56, lanes[int(idx or 0)]) << int(shift or 0))
q.v(
    "reader_word_little_endian_reconstruction",
    BoolVal(True),
    word,
    word & ((1 << 56) - 1),
    lambda z: z == Concat(*lanes[::-1]),
    "omit highest byte",
)
q = Body(SR, 254)
ones = literal(q.match(256, r"= (\w+)")[1])
lf = q.x(261, word)
cr = q.x(262, word)
stop = q.g(263, lf, ones, cr)
q.v(
    "line_block_scan_never_skips_cr_or_lf",
    BoolVal(True),
    stop,
    ((lf - ones) & ~lf & 0x8080808080808080) != 0,
    lambda z: z == O(*[O(x == 10, x == 13) for x in lanes]),
    "ignore carriage return lanes",
)
high = BitVec("high", 64)
ascii_ok = q.x(275, high | word, rx=r", (.*)\)$")
q.v(
    "line_ascii_disables_unchecked_decode_on_high_bit",
    BoolVal(True),
    ascii_ok,
    ((high | word) & 0x80) == 0,
    lambda z: Implies(z, A(*[ULT(x, 128) for x in lanes])),
    "inspect low lane only",
)
