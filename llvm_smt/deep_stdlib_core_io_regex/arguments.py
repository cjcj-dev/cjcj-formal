"""CLI token classification, consumption and alias state transitions."""

import re
from engine import A, Body, I, N, O, U, between, inside, size, small
from z3 import BoolVal, Bools, Implies, IntVal, Ints

file = "argopt/arg_opt"
i, n, l, k, s, t, m, x, y = Ints("argIndex argc length prefix split specSize mode x y")
short, long, missing, has, dash, double, first, known, flag, action = Bools(
    "short long missing has dash double first known flag action"
)
args = A(size(n), inside(i, n))
q = Body(file, 751)
q.need(
    "case ParseState.Start =>", "state = ParseState.End", "case ParseState.End => _nonOptions.add(cur)"
)
opt = q.g(761, l, x, aliases={"cur[0]": "ch"})
again = q.step(782, q.step(763, i))
other = q.step(782, q.step(766, i))
q.v(
    "cli_lone_dash_is_operand",
    A(small(l), x == 45, l > 0),
    opt,
    l >= 1,
    lambda z: z == (l >= 2),
    "admit lone dash",
)
q.v(
    "cli_start_reprocesses_same_token",
    A(args, small(l)),
    I(opt, again, other),
    I(opt, i + 1, other),
    lambda z: A(inside(z, n), z == i),
    "forget option rewind",
)
q.v(
    "cli_end_consumes_each_operand_once",
    args,
    q.step(782, i),
    i,
    lambda z: A(z <= n, n - z < n - i),
    "leave index unchanged",
)
for line, label, lead in [(770, "long", 2), (772, "short", 1)]:
    off = int(q.match(line, r"cur\[(\d+)\.\.")[1])
    q.v(
        "cli_" + label + "_nonempty_name_slice",
        A(small(l), l > lead),
        off,
        off + 1,
        lambda z: A(l - z > 0, l - z + lead == l),
        "skip first name byte",
    )
q.v(
    "cli_lookahead_some_exactly_before_last",
    args,
    q.x(770, i, rx=r"args.get\((.*?)\)"),
    i + 2,
    lambda z: inside(z, n) == (i < n - 1),
    "look two tokens ahead",
)
q = Body(file, 572)
duplicate = q.g(
    573,
    short,
    long,
    aliases={
        "_shortOptionSpecs.contains(r)": "inShort",
        "_longOptionSpecs.contains(String(r))": "inLong",
    },
)
q.v(
    "cli_short_alias_namespace_disjoint",
    BoolVal(True),
    duplicate,
    short,
    lambda z: N(z) == A(N(short), N(long)),
    "ignore long collision",
)
q = Body(file, 577)
duplong = q.g(
    579,
    long,
    l,
    short,
    aliases={
        "_longOptionSpecs.contains(s)": "inLong",
        "_shortOptionSpecs.contains(runes[0])": "inShort",
    },
)
q.v(
    "cli_duplicate_check_symmetric_single_rune",
    l == 1,
    duplong,
    long,
    lambda z: z == duplicate,
    "ignore short collision",
)
q.v(
    "cli_long_multirune_does_not_alias_first",
    A(l > 1, N(long)),
    duplong,
    short,
    lambda z: N(z),
    "compare only initial rune",
)
q = Body(file, 612)
q.need("_options.add(key, val)", "_options.add(longKey, val)", "_options.add(String(shortKey), val)")
via_short = q.g(616, x, s, aliases={"String(shortKey)": "sk"})
via_long = q.g(618, x, t)
q.v(
    "cli_full_alias_updates_both_keys",
    A(s != t, O(x == s, x == t)),
    A(O(x == s, via_long), O(x == t, via_short)),
    x == s,
    lambda z: z,
    "omit short alias on long input",
)

# Parse all six mode/value cases. Values are classified by their source:
# 0 empty, 1 token suffix, 2 next argument, -1 parse error.
q = Body(file, 628)
arms = re.findall(r"case \((\w+), (true|false)\) =>(.*?)(?=\n\s*case |\n\s*\})", q.body, re.S)
q.need('arg.split("=", 2)', "splited.size == 1")
modes = ["NoValue", "OptionalValue", "RequiredValue"]
result = IntVal(-2)
inc = IntVal(0)
for mode, alone, code in arms:
    cond = A(m == modes.index(mode), (l == 1) == (alone == "true"))
    code = re.sub(r"//.*", "", code)
    source_kind = (
        I(missing, -1, 2)
        if "next ?? throw" in code
        else -1
        if "throw" in code
        else 1
        if "splited[1]" in code
        else 0
    )
    result = I(cond, source_kind, result)
    inc = I(cond, 1 if "_index += 1" in code else 0, inc)
pre = A(args, between(m, 0, 2), between(l, 1, 2), missing == (i + 1 == n))
q.v(
    "long_required_fails_exactly_without_value",
    A(pre, m == 2),
    result,
    I(result == -1, 0, result),
    lambda z: (z < 0) == A(missing, l == 1),
    "default missing value to empty",
)
q.v(
    "long_no_value_rejects_assignment",
    A(pre, m == 0),
    result,
    0,
    lambda z: (z < 0) == (l == 2),
    "accept suffix",
)
q.v(
    "long_optional_never_steals_next",
    A(pre, m == 1),
    result,
    I(l == 1, 2, result),
    lambda z: z == I(l == 1, 0, 1),
    "take next positional value",
)
q.v(
    "long_inline_value_has_second_field",
    pre,
    result,
    I(m == 1, 1, result),
    lambda z: Implies(z == 1, l == 2),
    "read field one for bare flag",
)
q.v(
    "long_success_consumption_bounded",
    A(pre, result >= 0),
    inc,
    1,
    lambda z: A(i + 1 + z <= n, (z == 1) == (result == 2)),
    "always consume lookahead",
)
q = Body(file, 697)
required = q.g(713, l)
q.need("next ?? throw", "String(runeArray[1..])")
q.v(
    "short_required_inline_nonempty",
    between(l, 1, U),
    required,
    l < 1,
    lambda z: N(z) == (l - 1 > 0),
    "treat bare name as attached",
)
q.v(
    "short_optional_suffix_exact",
    between(l, 1, U),
    q.g(706, l),
    l > 2,
    lambda z: z == (l - 1 >= 1),
    "drop single rune suffix",
)
q.v(
    "short_required_consumes_next_once",
    A(args, l == 1, i + 1 < n),
    q.step(714, i),
    i + 2,
    lambda z: A(inside(z, n), z - i == 1),
    "consume twice",
)
q = Body(file, 661)
last = q.g(669, l, k)
more = q.g(683, l, k)
pre = A(between(l, 1, U), between(k, 0, l))
q.v(
    "short_cluster_dispatch_partition",
    pre,
    O(last, more),
    more,
    lambda z: z == (k < l),
    "lose final value-taking rune",
)
q.v(
    "short_cluster_last_rune_index",
    A(pre, last),
    q.x(670, l, rx=r"Array\[(.*)\]"),
    l,
    lambda z: A(inside(z, l), z == k),
    "use rune count as index",
)
q.v(
    "short_cluster_attached_suffix_nonempty",
    A(pre, more),
    q.x(688, k, rx=r"Array\[(.*?)\.\."),
    k + 2,
    lambda z: between(z, k + 1, l - 1),
    "skip an extra rune",
)
q = Body(file, 728)
q.need("if (!parseLongOption(arg, next))", "parseShortOption(arg, next)")
q.v(
    "cli_double_dash_prevents_short_fallback",
    BoolVal(True),
    A(N(known), N(q.g(734, double))),
    N(known),
    lambda z: Implies(double, N(z)),
    "allow short fallback for long-only",
)
q = Body(file, 330)
pre = A(args, between(l, 2, U), O(s == -1, between(s, 2, l - 1)))
q.v(
    "legacy_long_inline_slice_in_bounds",
    A(pre, q.g(335, s)),
    q.g(336, s, l),
    s < l,
    lambda z: z == inside(s + 1, l),
    "admit empty inline value as nonempty",
)
take = q.g(361, has, s)
q.v(
    "legacy_long_no_value_rejects_equals",
    A(pre, N(has), N(missing)),
    q.g(358, missing, has, s),
    missing,
    lambda z: z == (s >= 0),
    "ignore unexpected equals",
)
q.v(
    "legacy_long_lookahead_bounds",
    A(pre, take),
    q.g(362, i, n),
    i + 1 > n,
    lambda z: N(z) == inside(i + 1, n),
    "read past final argument",
)
q = Body(file, 372)
q.v(
    "legacy_short_colon_probe_in_bounds",
    A(small(t), inside(s, t)),
    q.g(380, s, t),
    s + 1 > t,
    lambda stop: N(stop) == inside(s + 1, t),
    "allow index at end",
)
q.v(
    "legacy_short_flag_disallows_suffix",
    between(l, 2, U),
    q.g(386, l, aliases={"args[i].size": "len"}),
    l >= 2,
    lambda z: z == (l - 2 == 0),
    "accept attached value for flag",
)
