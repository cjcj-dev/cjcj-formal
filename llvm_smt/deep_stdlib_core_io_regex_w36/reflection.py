"""Metadata accesses, signature selection, nested type grammar and memo hits."""

import re
from engine import A, Body, I, N, O, U, between, expr, inside, size, small
from z3 import BitVec, BoolVal, Bools, Extract, Implies, Ints, LShR, ULT, ZeroExt

T, F, V = "reflect/type_info_cjnative", "reflect/function_info_cjnative", "reflect/utils"
n, m, i, p, k, a, b, j, d = Ints("n m i p k a b j depth")
null, same, ok, closed, seen = Bools("null same ok closed seen")
ch = BitVec("char", 8)
q = Body(T, 49)
valid = N(q.g(60, null, n, i, aliases={"template._info.isNull()": "null"}))
q.v(
    "reflection_template_data_alignment",
    A(size(n, m), inside(i, m)),
    valid,
    A(N(null), i <= n),
    lambda z: Implies(z, inside(i, n)),
    "allow missing parallel row",
)
q.v(
    "reflection_template_requires_metadata",
    A(size(n, m), inside(i, m)),
    valid,
    i < n,
    lambda z: Implies(z, N(null)),
    "ignore null type pointer",
)
q.v(
    "reflection_template_return_only_at_root",
    A(size(m), inside(i, m)),
    q.g(79, i, m),
    i == m,
    lambda z: z == (i + 1 == m),
    "return after final iteration",
)
q = Body(T, 86)
pre = A(small(n), between(p, 0, n), between(i, p, n - 1))
q.v(
    "nested_type_recursive_start_progress",
    pre,
    q.x(103, i, rx=r"name, (.*?), end"),
    i,
    lambda z: between(z, i + 1, n),
    "recurse at opening bracket",
)
q.v(
    "nested_type_parenthesis_depth_nonnegative",
    d >= 0,
    I(q.g(98, d), q.step(99, d), d),
    d - 1,
    lambda z: z >= 0,
    "unconditional decrement",
)
q.v(
    "nested_type_splits_only_outer_comma",
    d >= 0,
    q.g(109, ch, d, aliases={"name[idx]": "ch"}),
    ch == 44,
    lambda z: Implies(z, d == 0),
    "split tuple arguments",
)
q.v(
    "nested_type_next_slice_excludes_comma",
    pre,
    q.x(111, i),
    i,
    lambda z: A(z > i, z <= n),
    "retain comma in next argument",
)
q = Body(T, 283)
pre = A(small(n, p, m), p <= n, inside(i, m))
fits = N(q.g(284, p, m, n))
q.v(
    "prefix_comparison_both_arrays_in_bounds",
    pre,
    fits,
    p + m <= n + 1,
    lambda z: Implies(z, A(inside(p + i, n), inside(i, m))),
    "allow last byte beyond buffer",
)
q.v(
    "prefix_comparison_progress",
    A(pre, fits),
    q.step(292, i),
    i,
    lambda z: between(m - z, 0, m - i - 1),
    "repeat byte",
)
q = Body(T, 297)
separators = [ord(c) for c in re.findall(r"case b'(.)' => true", q.body)]
q.need("case _ => false")
q.v(
    "core_name_boundary_excludes_identifiers",
    BoolVal(True),
    O(*[ch == c for c in separators]),
    O(ch == 95, *[ch == c for c in separators]),
    lambda z: z == O(*[ch == c for c in b"<>, ()[]:"]),
    "classify underscore as delimiter",
)
q = Body(T, 312)
q.v(
    "generic_arrow_has_predecessor",
    A(small(n), inside(i, n)),
    q.g(325, i, ch, aliases={"bytes[idx - 1]": "prev"}),
    ch == 45,
    lambda z: Implies(z, inside(i - 1, n)),
    "remove index zero check",
)
q.v(
    "generic_close_bracket_balance",
    A(d >= 0, q.g(329, d)),
    q.step(330, d),
    d + 1,
    lambda z: A(z >= 0, z < d),
    "increment depth",
)
q.v(
    "generic_closed_only_at_outermost",
    d > 0,
    q.g(331, q.step(330, d)),
    d >= 1,
    lambda z: z == (d == 1),
    "close on nested bracket",
)
q = Body(T, 189)
key = BitVec("key", 64)
slot = q.x(190, key, rx=r"Int64\((.*)\)")
count = int(re.search(r"HOT = Array\((\d+)", "\n".join(q.lines))[1])
q.v(
    "metadata_hot_slot_mask_within_table",
    BoolVal(True),
    slot,
    LShR(key, 4),
    lambda z: ULT(z, count),
    "remove slot mask",
)
q = Body(T, 456)
hit = q.g(463, seen, a, b, p, j, aliases={"let Some(memo) <- slot.load()": "seen"})
q.v(
    "metadata_hot_slot_collision_misses",
    A(seen, p != j),
    hit,
    a == b,
    lambda z: N(z),
    "drop pointer comparison",
)
q.v(
    "metadata_generation_change_misses",
    A(seen, a != b),
    hit,
    p == j,
    lambda z: N(z),
    "drop UUID comparison",
)
q.v(
    "metadata_zero_uuid_not_published",
    BoolVal(True),
    q.g(491, a),
    a >= 0,
    lambda z: Implies(z, a != 0),
    "cache zero generation",
)
q = Body(F, 969)
width = int(q.match(975, r"UInt(\d+)\(index\)")[1])
idx = BitVec("idx", 64)
q.v(
    "parameter_native_index_roundtrip",
    ULT(idx, U),
    Extract(width - 1, 0, idx),
    Extract(15, 0, idx),
    lambda z: ZeroExt(64 - z.size(), z) == idx,
    "truncate to UInt16",
)
q = Body(F, 993)
valid = N(O(q.g(995, m, n), q.g(999, a, b)))
for label, mut, left, right in [("generic", a == b, m, n), ("actual", m == n, a, b)]:
    q.v(
        "invoke_" + label + "_parameter_access",
        A(size(m, n, a, b), inside(i, left)),
        valid,
        mut,
        lambda z: Implies(z, inside(i, right)),
        "omit " + label + " arity guard",
    )
q = Body(V, 82)
q.v(
    "signature_match_parallel_index",
    A(size(n, m), inside(i, m)),
    N(q.g(83, n, m)),
    n <= m,
    lambda z: Implies(z, inside(i, n)),
    "admit fewer parameters",
)
mismatch = q.g(88, same, a, b, aliases={"refEq(actual, types[i])": "same", "types[i]": "other"})
q.v(
    "signature_structural_or_reference_match",
    BoolVal(True),
    mismatch,
    N(same),
    lambda z: N(z) == O(same, a == b),
    "require reference identity",
)
q = Body(V, 95)
match = q.g(99, a, b, ok, aliases={"matchesParameters(currParams, parameterTypes)": "matches"})
q.v(
    "overload_selection_rejects_wrong_signature",
    BoolVal(True),
    match,
    a == b,
    lambda z: Implies(z, A(ok, a == b)),
    "match by name only",
)
q = Body("reflect/class_type_info_cjnative", 176)
predicate = q.match(177, r"where (.*)\)")[1]
first = I(expr(predicate, a, b), 0, I(expr(predicate, p, b), 1, -1))
q.v(
    "instance_lookup_first_matching_member",
    BoolVal(True),
    first,
    I(p == b, 1, I(a == b, 0, -1)),
    lambda z: A((z < 0) == A(a != b, p != b), (z == 0) == (a == b), Implies(z == 1, p == b)),
    "prefer last duplicate",
)
q = Body(V, 115)
q.v(
    "qualified_basename_after_final_dot",
    A(small(n), between(i, -1, n - 1)),
    q.x(121, i, rx=r"\[(.*?)\.\."),
    i,
    lambda z: A(between(z, 0, n), z > i),
    "include separator or negative sentinel",
)
q = Body(V, 155)
new = q.step(160, k)
q.v(
    "annotation_unique_or_none",
    between(k, 0, 1),
    q.g(161, new),
    new > 2,
    lambda z: N(z) == (new == 1),
    "accept duplicate annotation",
)
q = Body(V, 34)
q.v(
    "parameter_arrow_lookbehind",
    A(small(n), inside(i, n)),
    q.g(49, i, ch, aliases={"parameterTypes[index - 1]": "prev"}),
    ch != 45,
    lambda z: Implies(N(z), i > 0),
    "drop first byte check",
)
q.v(
    "parameter_negative_depth_rejected",
    BoolVal(True),
    q.g(54, p, d),
    A(p < 0, d < 0),
    lambda z: Implies(N(z), A(p >= 0, d >= 0)),
    "require both depths negative",
)
q.v(
    "parameter_top_level_comma_only",
    A(d >= 0, p >= 0),
    q.g(58, p, d, ch, aliases={"parameterTypes[index]": "ch"}),
    O(d != 0, ch != 44),
    lambda skip: N(skip) == A(p == 0, d == 0, ch == 44),
    "ignore parentheses",
)
q.v(
    "parameter_tail_balanced",
    A(d >= 0, p >= 0),
    q.g(69, p, d),
    p != 0,
    lambda bad: N(bad) == (p + d == 0),
    "ignore unmatched angle bracket",
)
