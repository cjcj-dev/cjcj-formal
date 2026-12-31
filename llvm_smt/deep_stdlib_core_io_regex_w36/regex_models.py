"""Byte scanner induction, region transitions and native vector interfaces."""

import re
from engine import A, Body, I, M, N, O, U, between, inside, literal, minimum, small
from z3 import BitVec, BoolVal, Bools, Extract, Implies, Ints, UGE, ULE

R, MAT, D, C = ["regex/" + f for f in ("regex", "matcher", "match_data", "native/regex_match.c")]
s, e, n, i, j, k, l, g, a, d, t, p, m = Ints(
    "start end size i j count limit group begin delta offset pairs matched"
)
dot, word, absent, utf = Bools("dot word absent utf")
byte = BitVec("byte", 8)
span = A(small(n), between(s, 0, n), between(e, s, n))
region = A(small(n), between(a, 0, n), between(j, a, n))
q = Body(MAT, 262)
valid = N(O(q.g(263, a, n), q.g(266, j, n), q.g(269, a, j)))
q.v(
    "region_exact_interval_domain",
    small(n),
    valid,
    A(a >= 0, j <= n),
    lambda ok: ok == region,
    "omit ordering check",
)
q.need("replaceOffset = 0", "replacedOption = None", "replacedAtEnd = false")
q.v(
    "region_restarts_existing_iterator",
    A(small(n), valid),
    q.x(280, a),
    i,
    lambda x: A(x == a, between(x, 0, j)),
    "preserve stale offset",
)
q = Body(MAT, 68)
accepted = q.g(71, a, s, j, e)
q.v(
    "matcher_region_contains_returned_span",
    A(region, span),
    accepted,
    a <= s,
    lambda ok: Implies(ok, between(e - s, 0, j - a)),
    "drop end constraint",
)
q = Body(MAT, 90)
q.v(
    "matcher_scanner_agrees_with_region_filter",
    A(region, span),
    N(q.g(94, s, a, e, j)),
    e <= j,
    lambda ok: ok == accepted,
    "forget lower bound",
)
q.v(
    "matcher_success_cursor_strictly_increases",
    A(region, span, accepted, between(t, a, s), e > s),
    q.x(93, e),
    s,
    lambda next: between(next, t + 1, j),
    "resume at start",
)
q = Body(MAT, 122)
q.v(
    "find_index_nonempty_suffix",
    small(n),
    N(q.g(123, i, n)),
    between(i, 0, n),
    lambda ok: ok == inside(i, n),
    "allow terminal find index",
)
q = Body(MAT, 45)
q.v(
    "full_match_implies_entire_subject",
    span,
    N(q.g(52, e, s, n)),
    e == n,
    lambda ok: Implies(ok, A(s == 0, e == n)),
    "test end only",
)
q = Body(MAT, 160)
delta = q.x(170, l, e, s)
pre = A(span, region, N(q.g(167, s, a, e, j)), small(l), s + d >= 0, small(n + d), small(n + d + delta))
q.v(
    "replacement_size_prefix_suffix_partition",
    pre,
    q.x(171, n + d, delta),
    n + d + l,
    lambda z: z == (s + d) + l + (n - e),
    "forget removed span",
)
q.v(
    "replacement_offset_tracks_next_suffix",
    pre,
    q.step(181, d, delta),
    delta,
    lambda off: e + off == s + d + l,
    "discard previous offset",
)
q.v(
    "replacement_cursor_clamped_at_region_end",
    A(pre, between(t, e, n + 1)),
    I(q.x(179, t, j), j, t),
    t,
    lambda z: between(z, e, j),
    "store exhausted sentinel",
)
q = Body(R, 63)
wordtest = q.x(64, byte)
asciiword = O(
    *[A(UGE(byte, lo), ULE(byte, hi)) for lo, hi in [(48, 57), (65, 90), (97, 122)]], byte == 95
)
q.v(
    "word_byte_classifier_all_octets",
    BoolVal(True),
    wordtest,
    A(wordtest, byte != 95),
    lambda z: z == asciiword,
    "omit underscore",
)
q = Body(R, 75)
q.need("repeatByte = pattern[length]", r'pattern == #"\w+"#', 'BytePattern("", 0, false)')
star = q.g(90, l, byte, aliases={"pattern[length - 1]": "byte"})
prefix = q.step(91, l)
q.v(
    "star_atom_extraction_in_pattern",
    A(small(l), star),
    prefix,
    l - 1,
    lambda x: A(inside(x, l), x + 2 == l),
    "retain atom in prefix",
)
q.v(
    "scanner_nonempty_bounded_literal_prefix",
    A(small(l), star),
    N(q.g(98, prefix)),
    prefix <= 16,
    lambda ok: Implies(ok, between(prefix, 1, 16)),
    "admit bare star atom",
)
q = Body(R, 111)
q.v(
    "literal_first_span_stays_within_input",
    A(small(n, s, l), l > 0, s + l <= n),
    q.x(119, s, l, rx=r", (start .*)\)"),
    s + l + 1,
    lambda z: A(s < z, z <= n, z - s == l),
    "add trailing byte",
)
q = Body(R, 123)
# Inductive intervals for the implemented quantifiers w+, literal* and dot.
# n-s is the maximum available run length, including the first required byte.
word_head = q.x(132, s)
pre = A(small(n, s), N(q.g(129, s, n)))
q.v(
    "word_plus_minimum_fits_maximum",
    pre,
    word_head - s,
    0,
    lambda lower: between(lower, 1, n - s),
    "permit zero width plus",
)
q.v(
    "word_skip_loop_progress",
    A(small(n, s), q.g(126, s, n, word, aliases={"wordByte(input[start])": "word"})),
    q.step(127, s),
    s,
    lambda z: between(z, s + 1, n),
    "stall at separator",
)
q.v(
    "word_plus_induction_preserves_span",
    A(pre, e >= word_head, q.g(133, e, n, word, aliases={"wordByte(input[end])": "word"})),
    q.step(134, e),
    e + 2,
    lambda z: A(z > e, z - s >= 1, z - s <= n - s),
    "advance two bytes",
)
q.v(
    "prefix_initial_position",
    A(small(n), inside(s, n)),
    q.x(141, s),
    s,
    lambda z: A(s < z, z <= n),
    "zero length seed",
)
walk = q.g(143, i, l, e, n, byte, BitVec("prefix", 8), aliases={"input[end]": "a", "prefix[i]": "b"})
q.v(
    "prefix_walk_indices_lockstep",
    A(span, i >= 1, e == s + i, between(l, 1, 16), walk),
    q.step(145, e),
    e,
    lambda z: A(z <= n, z == s + q.step(144, i)),
    "increment only prefix index",
)
skip = q.g(147, i, l, dot, e, n, byte, aliases={"input[end]": "b"})
q.v(
    "dot_exact_one_min_max",
    A(span, dot, N(skip)),
    q.step(152, e),
    e,
    lambda z: A(z - e == 1, z - e <= n - e),
    "make dot optional",
)
q.v(
    "dot_excludes_lf",
    A(span, dot, i == l, e < n),
    skip,
    BoolVal(False),
    lambda reject: reject == (byte == 10),
    "remove LF exclusion",
)
q.v(
    "prefix_failure_retry_strictly_progresses",
    A(span, inside(s, n), between(t, 0, s), skip),
    q.x(148, s),
    s,
    lambda z: between(z, t + 1, n),
    "restart at failed candidate",
)
star_walk = q.g(154, e, n, byte, BitVec("repeat", 8), aliases={"input[end]": "b"})
q.v(
    "star_zero_minimum_fits_residual_maximum",
    A(span, between(l, 1, 16), e == s + l),
    I(star_walk, q.step(155, e), e),
    e + 1,
    lambda z: between(z - (s + l), 0, n - (s + l)),
    "force mandatory first repetition",
)
q.v(
    "star_greedy_progress_and_upper_bound",
    A(span, between(l, 1, 16), s + l <= e, star_walk),
    q.step(155, e),
    e + 2,
    lambda z: A(z > e, between(z - s - l, 0, n - s - l)),
    "consume extra byte",
)
q = Body(R, 164)
q.v(
    "scan_count_bounded_by_consumed_bytes",
    A(region, span, s >= a, k >= 0, k <= s - a, e > s, N(q.g(181, e, j))),
    q.step(184, k),
    k + 2,
    lambda z: between(z, 1, j - a),
    "double count",
)
q = Body(R, 190)
slots = int(q.match(192, r"\$(\d+)")[1])
q.v(
    "findall_small_span_stack_bound",
    A(k >= 0, q.g(195, k, slots)),
    q.step(198, k),
    k + 2,
    lambda z: A(inside(k, slots), z <= slots),
    "advance two slots",
)
q = Body(R, 709)
nextbyte = q.x(716, e)
nextpos = I(q.g(712, s, e), e, nextbyte)
q.v(
    "non_utf_offset_progress_even_empty",
    span,
    nextpos,
    e,
    lambda z: between(z, s + 1, n + 1),
    "repeat empty match",
)
q.v(
    "empty_at_end_exhaustion_marker",
    A(span, s == e),
    nextpos,
    minimum(n, nextpos),
    lambda z: (z > n) == (s == n),
    "clamp sentinel",
)
q = Body(R, 732)
more = q.g(734, i, n, byte, aliases={"input[next]": "b"})
q.v(
    "codepoint_skips_only_continuation_bytes",
    A(small(i, n), i < n),
    more,
    UGE(byte, 128),
    lambda z: z == (Extract(7, 6, byte) == 2),
    "skip all high bytes",
)
q.v(
    "codepoint_loop_stays_in_bounds",
    A(small(i, n), more),
    q.step(735, i),
    i + 2,
    lambda z: between(z, i + 1, n),
    "skip an extra byte",
)
q = Body(R, 48)
q.v(
    "iterator_stops_only_after_terminal_position",
    A(small(n), between(t, 0, n + 1)),
    q.g(49, t, n),
    t >= n,
    lambda done: N(done) == between(t, 0, n),
    "lose terminal empty match",
)

q = Body(D, 83)
group0 = q.g(84, g)
disabled = q.g(87, absent, p, g, aliases={"positions.isNone()": "none"})
invalid = q.g(90, g, p)
domain = between(p, 1, U + 1)
ok = A(N(group0), N(disabled), N(invalid))
q.v(
    "capture_access_requires_positions",
    domain,
    ok,
    A(N(group0), N(invalid)),
    lambda access: Implies(access, N(absent)),
    "omit disabled captures guard",
)
q.v(
    "capture_index_strict_bounds",
    domain,
    ok,
    A(N(group0), N(disabled), g >= 0, g <= p),
    lambda access: Implies(access, between(g, 1, p - 1)),
    "admit index pairCount",
)
q.v(
    "capture_zero_independent_of_group_storage",
    domain,
    O(group0, ok),
    ok,
    lambda access: access == O(g == 0, A(N(absent), between(g, 1, p - 1))),
    "omit whole-match branch",
)
q = Body(D, 114)
q.v(
    "group_count_excludes_whole",
    domain,
    q.x(115, p),
    p,
    lambda z: A(z >= 0, z <= U, z + 1 == p),
    "include group zero",
)
q = Body(D, 48)
q.v(
    "uncaptured_group_never_sliced",
    A(s >= -1, e >= -1),
    q.g(50, s, -1, e),
    A(s == -1, e == -1),
    lambda reject: Implies(N(reject), A(s >= 0, e >= 0)),
    "require both sentinels",
)
q = Body(R, 420)
stack = int(q.match(421, r"\$(\d+)")[1])
lim = literal(q.match(424, r", (\d+u32)\)")[1])
pre = A(domain, between(k, 1, p), inside(i, k))
idx = q.x(439, i, rx=r"ovec\[(2 \* i \+ 1)\]")
q.v(
    "capture_stack_last_pair_fits",
    pre,
    q.g(436, k),
    k <= lim + 1,
    lambda ok: Implies(ok, A(idx < stack, i < p)),
    "raise stack threshold one pair",
)
q.v(
    "capture_heap_retry_allocation",
    A(pre, k > lim),
    q.x(443, k, rx=r"Native>\((.*?),"),
    k,
    lambda length: inside(idx, length),
    "allocate one word per pair",
)
q = Body(C, 748)
copy = I(q.x(766, k, p, rx=r"(rc .*?) \?"), k, p)
q.v(
    "native_capture_copy_truncates_to_caller",
    A(between(k, 1, U), between(p, 1, U)),
    copy,
    k,
    lambda z: A(z <= p, z <= k, O(z == k, z == p)),
    "ignore output vector size",
)
q = Body(C, 818)
cap = int(re.search(r"#define CJ_REGEX_BATCH_SIZE \((\d+)\)", "\n".join(q.lines))[1])
budget = I(q.x(834, l, cap, rx=r"= (.*) \?"), l, cap)
q.v(
    "native_batch_limit_bounded",
    between(l, -M - 1, M),
    budget,
    I(l > 0, l, cap),
    lambda z: A(between(z, 1, cap), Implies(l > 0, z <= l)),
    "discard physical batch bound",
)
loop = q.g(838, k, budget, t, (1 << 64) - 1, n, aliases={"*offset": "offset"})
q.v(
    "native_batch_record_index",
    A(small(n, t), k >= 0),
    loop,
    A(k <= budget, t <= n),
    lambda ok: Implies(ok, inside(k, cap)),
    "permit full batch store",
)
q = Body(R, 670)
budget = I(q.g(679, l), q.x(679, l, rx=r"\{ (.*?) \}"), -1)
q.v(
    "split_reserves_final_tail_slot",
    between(l, 2, M),
    budget,
    l,
    lambda z: A(z >= 1, z + 1 == l),
    "use whole limit for delimiters",
)
q.v(
    "split_budget_decreases_without_underflow",
    A(between(l, 2, M), between(k, 1, budget)),
    q.step(698, budget, k),
    budget - k - 1,
    lambda z: between(z, 0, budget - 1),
    "charge an extra delimiter",
)
q = Body(R, 602)
q.v(
    "replace_limit_conserved_between_batches",
    A(l > 0, between(m, 1, l)),
    q.step(630, l, m),
    l - 1,
    lambda z: A(z >= 0, z + m == l),
    "decrement once per batch",
)


# Keep native batch progress in agreement with the managed empty-match protocol.
q = Body(C, 798)
q.need("return PCRE2_UNSET", "++offset;")
nonempty = q.g(801, s, e, aliases={"ovector[0]": "start", "ovector[1]": "end"})
unset = (1 << 64) - 1
native = I(nonempty, e, I(q.g(805, e, n), unset, e + 1))
q.v(
    "native_non_utf_batch_offset_agrees_with_managed",
    span,
    native,
    I(nonempty, e, e + 1),
    lambda z: z == I(nextpos > n, unset, nextpos),
    "return length plus one instead of native sentinel",
)
q.v(
    "native_empty_at_end_never_repeats",
    span,
    native,
    I(s == e, e, native),
    lambda z: O(z == unset, between(z, s + 1, n)),
    "keep offset on empty span",
)
q.v(
    "native_utf_continuation_test_matches_managed",
    A(small(i, n)),
    q.g(810, i, n, byte, aliases={"subject[offset]": "b"}),
    i < n,
    lambda z: z == more,
    "skip every byte in UTF mode",
)
