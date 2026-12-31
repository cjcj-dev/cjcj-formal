"""Compositional verification conditions. A builder returns a BAD state."""

import re
from z3 import (
    Bool,
    Bools,
    BoolVal,
    BitVec,
    BitVecVal,
    And,
    Or,
    Not,
    If,
    Implies,
    Sum,
    ULE,
    ULT,
    UGT,
    UGE,
    Distinct,
)
from engine import register, tree, lower, compare, source

TM = "TypeManager"
TC = "TypeCheckCall"
PU = "PatternUsefulness"
IN = "LegalityOfUsage/InitializationChecker"
AC = "TypeCheckAccess"
TG = "TypeCheckGeneric"
MR = "MacroCallResolve"


def bits(names, w=3):
    return [BitVec(x, w) for x in names.split()]


def case(file, tag, n, old, new, summary, f):
    register(tag, file, n, summary, (n, old, new), f)


# Correct canonical closed ground types: bottom 0, top 7, six unrelated atoms.
# No inference holes, coercions, imported/FFI relationships or nominal edges.
def ground(s, a, b):
    return s.guard(
        2062,
        {
            "ffiFastCheck": False,
            "SameTy(leaf, root)": a == b,
            "leaf.IsNothing()": a == 0,
            "root.IsPlaceholder()": False,
            "implicitBoxed": True,
            "leaf.IsClassLike()": False,
            "root.IsAny()": b == 7,
            "root.IsNothing()": b == 0,
            "leaf.IsPlaceholder()": False,
        },
    )


x, y, z = bits("x y z")
case(
    TM,
    "type_reflexivity",
    2062,
    "SameTy(leaf, root)",
    "leaf.IsNothing()",
    "distinct representations of a correct canonical type agree",
    lambda s: Not(ground(s, x, x)),
)
case(
    TM,
    "type_antisymmetry",
    2062,
    "&& root.IsAny()",
    "|| root.IsAny()",
    "mutual ground subtyping implies identical canonical tags",
    lambda s: And(ground(s, x, y), ground(s, y, x), x != y),
)
case(
    TM,
    "type_bottom",
    2062,
    "leaf.IsNothing()",
    "root.IsAny()",
    "Nothing injects into every closed ground type",
    lambda s: Not(ground(s, 0, x)),
)
case(
    TM,
    "type_top",
    2062,
    "root.IsAny()",
    "leaf.IsNothing()",
    "every boxable closed ground type reaches Any",
    lambda s: Not(ground(s, x, 7)),
)
case(
    TM,
    "type_incomparable",
    2062,
    "&& !root.IsPlaceholder()",
    "|| !root.IsPlaceholder()",
    "distinct ordinary atoms have no spurious edge",
    lambda s: And(x != 0, y != 7, x != y, ground(s, x, y)),
)


def product_edge(s, a, b):
    tests = []
    for i, j in zip(a, b):
        calls = {
            "IsSubtype(rightTuple.typeArgs[idx], rightTuple.typeArgs[idx], implicitBoxed: false, includeArkTSImplicitSupertype: includeArkTSImplicitSupertype)": ground(
                s, j, j
            ),
            "IsSubtype(leftTuple.typeArgs[idx], rightTuple.typeArgs[idx], implicitBoxed: false, includeArkTSImplicitSupertype: includeArkTSImplicitSupertype)": ground(
                s, i, j
            ),
            "IsSubtype(rightTuple.typeArgs[idx], leftTuple.typeArgs[idx], implicitBoxed: false, includeArkTSImplicitSupertype: includeArkTSImplicitSupertype)": ground(
                s, j, i
            ),
        }
        tests.append(Not(s.guard(2183, calls)))
    return And(*tests)


# The top tag here denotes the class-like fragment where unboxed promotion
# to Any is available. Tuple constructors and arities are already matched.
A, B, C = [bits(" ".join(k + str(i) for i in range(3))) for k in "abc"]
case(
    TM,
    "tuple_covariance",
    2183,
    "leftTuple.typeArgs[idx], rightTuple.typeArgs[idx]",
    "rightTuple.typeArgs[idx], leftTuple.typeArgs[idx]",
    "all three projections preserve source-to-target ordering",
    lambda s: product_edge(s, A, B) != And(*[Or(i == 0, j == 7, i == j) for i, j in zip(A, B)]),
)
case(
    TM,
    "tuple_order_reflection",
    2183,
    "leftTuple",
    "rightTuple",
    "mutual structural inclusion determines every projection",
    lambda s: And(product_edge(s, A, B), product_edge(s, B, A), Or(*[i != j for i, j in zip(A, B)])),
)
case(
    TM,
    "tuple_transitivity",
    2183,
    "!IsSubtype",
    "IsSubtype",
    "composition of two unboxed three-field tuple conversions",
    lambda s: And(product_edge(s, A, B), product_edge(s, B, C), Not(product_edge(s, A, C))),
)


# ASTMode encodes NOT=0, FULL=1, HALF=2. Generalize to extra
# incomparable leaves. Only HALF is above a different element.
def submode(a, b):
    return Or(a == b, b == 2)


def func(s, a, b):
    # A mode is ordered by inclusion, independently of the ground parameter.
    rejected = s.guard(
        2166,
        {
            "root.ParamMode(idx).IsSubMode(leaf.ParamMode(idx))": submode(b[0], a[0]),
            "IsSubtype(root.paramTys[idx], leaf.paramTys[idx], implicitBoxed: noCast, includeArkTSImplicitSupertype: includeArkTSImplicitSupertype)": ground(
                s, b[1], a[1]
            ),
            "IsSubtype(leaf.paramTys[idx], root.paramTys[idx], implicitBoxed: noCast, includeArkTSImplicitSupertype: includeArkTSImplicitSupertype)": ground(
                s, a[1], b[1]
            ),
        },
    )
    call = s.read(2151)
    ret = {"leftFunc": a[2], "rightFunc": b[2]}
    l, r = re.findall(r"(\w+)\.retTy", call)
    return And(Not(rejected), ground(s, ret[l], ret[r]))


case(
    TM,
    "function_subtype_transitive",
    2166,
    "||",
    "&&",
    "mode and input contravariance compose with output covariance",
    lambda s: And(func(s, A, B), func(s, B, C), Not(func(s, A, C))),
)
case(
    TM,
    "function_parameter_direction",
    2166,
    "root.paramTys[idx], leaf.paramTys[idx]",
    "leaf.paramTys[idx], root.paramTys[idx]",
    "every target argument is accepted by the implementation",
    lambda s: And(func(s, A, B), ground(s, x, B[1]), Not(ground(s, x, A[1]))),
)
case(
    TM,
    "function_result_direction",
    2151,
    "leftFunc.retTy, rightFunc.retTy",
    "rightFunc.retTy, leftFunc.retTy",
    "implementation results are consumable at every target supertype",
    lambda s: And(func(s, A, B), ground(s, B[2], x), Not(ground(s, A[2], x))),
)
case(
    TM,
    "function_mode_safety",
    2166,
    "!root.ParamMode",
    "root.ParamMode",
    "target input mode never exceeds the implementation allowance",
    lambda s: And(func(s, A, B), Not(submode(B[0], A[0]))),
)


def override(s):
    return s.guard(
        3108,
        {
            "type1.retMode.IsSubMode(type2.retMode)": submode(A[0], B[0]),
            "IsFuncParameterTypesIdentical(type1, type2)": A[1] == B[1],
            "IsSubtype(type1.retTy, type2.retTy)": ground(s, A[2], B[2]),
        },
    )


case(
    TM,
    "override_input_identity",
    3108,
    "&&",
    "||",
    "override admission preserves invariant input signatures",
    lambda s: And(override(s), A[1] != B[1]),
)
case(
    TM,
    "override_output_covariant",
    3108,
    "&& IsSubtype",
    "|| IsSubtype",
    "override chains cannot leak a result outside the base contract",
    lambda s: And(override(s), ground(s, B[2], x), Not(ground(s, A[2], x))),
)


def opt(s, d, r, n, allowed):
    return s.guard(
        4213,
        {
            "root.IsCoreOptionType()": True,
            "root.TypeArgCount()": n,
            "1": 1,
            "allowOptionBox": allowed,
            "CountOptionNestedLevel(leaf)": d,
            "CountOptionNestedLevel(root)": r,
        },
    )


case(
    TM,
    "option_progress",
    4213,
    " < ",
    " <= ",
    "peeling a unary Option decreases positive nesting difference without underflow",
    lambda s: And(x >= 0, y >= 0, opt(s, x, y, 1, True), Or(y <= x, y - 1 < x, y - 1 >= y)),
)
case(
    TM,
    "option_no_malformed_peel",
    4213,
    "==",
    "!=",
    "only unary options expose payload zero",
    lambda s: And(z >= 0, opt(s, x, y, z, True), z != 1),
)
case(
    TM,
    "option_explicit_only",
    4213,
    "&& allowOptionBox",
    "|| allowOptionBox",
    "disabled option injection cannot enter the recursive payload branch",
    lambda s: And(x >= 0, y > x, opt(s, x, y, 1, False)),
)


# MoreSpecificModes, non-constructor receivers and two arguments. Each
# dimension uses the V-shaped mode order.
def more(s, a, b):
    diff = s.guard(1618, {"a": a[0], "b": b[0]})
    bad = [And(diff, s.guard(1623, {"a.IsSubMode(b)": submode(a[0], b[0])}))]
    gains = [diff]
    for l, r in zip(a[1:], b[1:]):
        bad.append(s.guard(1630, {"l.IsSubMode(r)": submode(l, r)}))
        gains.append(s.guard(1631, {"l": l, "r": r, "l.IsSubMode(r)": submode(l, r)}))
    return And(Not(Or(*bad)), Or(*gains))


def dominates(a, b):
    return And(*[submode(i, j) for i, j in zip(a, b)], Or(*[i != j for i, j in zip(a, b)]))


case(
    TC,
    "specific_irreflexive",
    1631,
    "l != r",
    "l.IsSubMode(r)",
    "ties cannot beat themselves",
    lambda s: more(s, A, A),
)
case(
    TC,
    "specific_asymmetric",
    1618,
    "!=",
    "==",
    "opposing preferences cannot both win",
    lambda s: And(more(s, A, B), more(s, B, A)),
)
case(
    TC,
    "specific_transitive",
    1631,
    "!=",
    "==",
    "strict parameter improvements compose across three candidates",
    lambda s: And(more(s, A, B), more(s, B, C), Not(more(s, A, C))),
)
case(
    TC,
    "specific_acyclic",
    1623,
    "!a.",
    "false && !a.",
    "no preference triangle for three distinct signatures",
    lambda s: And(Distinct(A[0], B[0], C[0]), more(s, A, B), more(s, B, C), more(s, C, A)),
)
case(
    TC,
    "specific_pareto",
    1623,
    "!a.",
    "a.",
    "receiver and argument dominance agrees with strict product order",
    lambda s: more(s, A, B) != dominates(A, B),
)


def survivors(s, rows):
    live = [BoolVal(True) for a in rows]
    for i, a in enumerate(rows):
        for j in range(i + 1, len(rows)):
            b = rows[j]
            args = {"leftToRight": more(s, a, b), "rightToLeft": more(s, b, a)}
            left, right = s.guard(1798, args), s.guard(1800, args)
            active = And(live[i], live[j])
            live[j] = And(live[j], Not(And(active, left)))
            live[i] = And(live[i], Not(And(active, Not(left), right)))
    return live


rows = [A, B, C]
case(
    TC,
    "overload_unique_maximum",
    1798,
    "leftToRight",
    "!leftToRight",
    "a dominating candidate leaves no false ambiguity in the pairwise filter",
    lambda s: And(dominates(A, B), dominates(A, C), Sum([If(v, 1, 0) for v in survivors(s, rows)]) != 1),
)
case(
    TC,
    "overload_antichain",
    1800,
    "&&",
    "||",
    "three mutually incomparable signatures retain all alternatives",
    lambda s: And(
        *[Not(dominates(a, b)) for a in rows for b in rows if a is not b], Not(And(*survivors(s, rows)))
    ),
)
case(
    TC,
    "overload_permutation",
    1798,
    "!rightToLeft",
    "rightToLeft",
    "reversing traversal preserves the maximal set before interface and ordinary-mode tie breaks",
    lambda s: Or(*[l != r for l, r in zip(survivors(s, rows), survivors(s, rows[::-1])[::-1])]),
)
case(
    TC,
    "overload_no_lost_best",
    1800,
    "!leftToRight",
    "leftToRight",
    "pairwise marks exactly match declarative undominated signatures",
    lambda s: Or(
        *[l != Not(Or(*[dominates(b, a) for b in rows])) for a, l in zip(rows, survivors(s, rows))]
    ),
)

argc, total, defaults = bits("argc total defaults", 64)
arity_domain = And(argc >= 0, total >= 0, defaults >= 0, defaults <= total)


def arity(s):
    return s.guard(
        706,
        {"ce.args.size": argc, "paramSize - initializedParamSize": total - defaults, "paramSize": total},
    )


case(
    TC,
    "default_arity_lower",
    706,
    ">=",
    ">",
    "every feasible omission including all defaults reaches name matching",
    lambda s: And(arity_domain, argc <= total, total - argc <= defaults, Not(arity(s))),
)
case(
    TC,
    "default_arity_upper",
    706,
    "<=",
    ">=",
    "name checking never sees an excess argument count",
    lambda s: And(arity_domain, arity(s), argc > total),
)
case(
    TC,
    "default_arity_shortfall",
    706,
    "&&",
    "||",
    "a missing mandatory argument selects the count diagnostic",
    lambda s: And(arity_domain, arity(s), total - argc > defaults),
)


# Generic direct bounds. The DFS receives an independent path per child.
# Compare it with a reflexive-free transitive closure over all 2^16 graphs.
def recursive(s):
    s.require(
        52,
        "visited.add(value)",
        "visited.add(Ptr<GenericsTy>(genericTy))",
        "for (it in genericTy.upperBounds)",
        "AreUpperBoundsDirectlyRecursive(visited, it)",
    )
    repeated = s.read(58)
    if repeated not in ("true", "false"):
        raise ValueError(repeated)
    N = range(4)
    e = [[Bool(f"e{i}_{j}") for j in N] for i in N]

    def dfs(i, path):
        seen = s.guard(57, {"visitedGenerics.contains(Ptr<GenericsTy>(genericTy))": i in path})
        if i in path:
            return And(seen, repeated == "true")
        return Or(seen, *[And(e[i][j], dfs(j, path + [i])) for j in N])

    closure = e
    for k in N:
        closure = [[Or(closure[i][j], And(closure[i][k], closure[k][j])) for j in N] for i in N]
    cycle = Or(*[And(closure[0][j], closure[j][j]) for j in N])
    return dfs(0, []), cycle, e


def rec_bad(s, positive):
    result, cycle, _ = recursive(s)
    return And(cycle, Not(result)) if positive else And(Not(cycle), result)


case(
    "Assumption",
    "bounds_reachable_cycle",
    58,
    "true",
    "false",
    "all reachable self and indirect generic cycles detected within four nodes",
    lambda s: rec_bad(s, True),
)
case(
    "Assumption",
    "bounds_shared_dag",
    57,
    "visitedGenerics.contains",
    "!visitedGenerics.contains",
    "shared descendants in acyclic upper-bound graphs yield no false recursion",
    lambda s: rec_bad(s, False),
)

# Renames of four type variables. 4..7 are ground types. An absent key is
# represented by an identity edge. Terminal results are compared with an
# independently enumerated simple path or a second application.
mapping = bits("m0 m1 m2 m3")


def lookup(key):
    val = key
    for i, m in enumerate(mapping):
        val = If(key == i, m, val)
    return val


def subst(s, key):
    s.require(
        4639,
        "typeMapping.Get(ty) ?? return ty",
        "var current = first",
        "let visited = ArrayList<GenericsTy>([ty])",
        "visited.add(currentGen)",
        "current = mapped searching = true",
    )
    cur = lookup(key)
    # Only generic first hops run the single-rename fast path.
    shortcut = And(ULT(cur, 4), s.guard(4645, {"typeMapping.Get(firstGen).isNone()": lookup(cur) == cur}))
    path = [key]
    done = shortcut
    for i in range(4):
        seen = s.guard(
            4653,
            {
                "containsGeneric(visited, currentGen)": Or(*[cur == v for v in path]),
                "containsGeneric(visited, ty)": key == path[0],
            },
        )
        done = Or(done, UGE(cur, 4), seen)
        path.append(cur)
        cur = If(done, cur, lookup(cur))
    return cur


def rename_bad(s, kind):
    result = subst(s, x)
    if kind == "idempotent":
        return And(*[UGT(m, i) for i, m in enumerate(mapping)], subst(s, result) != result)
    if kind == "terminal":
        return And(*[UGT(m, i) for i, m in enumerate(mapping)], lookup(result) != result)
    if kind == "cycle":
        return And(x == 0, mapping[0] == 1, mapping[1] == 2, mapping[2] == 0, result != x)
    return And(
        x == 0,
        mapping[0] == 1,
        mapping[1] == 2,
        mapping[2] == 3,
        UGE(mapping[3], 4),
        result != mapping[3],
    )


for tag, description, n, old, new in [
    (
        "idempotent",
        "normalizing an acyclic rename twice equals normalizing once",
        4653,
        "containsGeneric",
        "!containsGeneric",
    ),
    (
        "terminal",
        "normal form lies outside the strict forward mapping",
        4653,
        "containsGeneric",
        "true || containsGeneric",
    ),
    (
        "cycle",
        "three-variable cycle stops at the first repeated declaration",
        4653,
        ", currentGen)",
        ", ty)",
    ),
    ("chain", "four followed keys resolve to their ground target", 4645, "typeMapping", "!typeMapping"),
]:
    case(TM, "substitution_" + tag, n, old, new, description, lambda s, t=tag: rename_bad(s, t))


def constraints(s):
    out = []
    for bound in (y, z):
        out.append(
            s.guard(
                380,
                {
                    "SameTy(ty, upperBoundTy)": x == bound,
                    "ty.IsCType()": x == 5,
                    "typeManager.IsSubtype(ty, upperBoundTy, implicitBoxed: true, allowOptionBox: false)": ULE(
                        x, bound
                    ),
                },
            )
        )
    return Not(Or(*out))


case(
    TG,
    "generic_bound_intersection",
    380,
    "||",
    "&&",
    "both instantiated upper bounds constrain the argument",
    lambda s: And(constraints(s), Or(UGT(x, y), UGT(x, z))),
)
case(
    TG,
    "generic_ctype_exclusion",
    380,
    "&&",
    "&& !",
    "exact CType self bounds are excluded even with reflexivity",
    lambda s: And(x == 5, x == y, ULE(x, z), constraints(s)),
)
case(
    TG,
    "generic_strict_refinement",
    380,
    "&&",
    "||",
    "a strict common refinement satisfies both ordered bounds",
    lambda s: And(ULT(x, y), ULT(x, z), Not(constraints(s))),
)


def diagnosis(s):
    same = s.guard(770, {"SameTy(instTy, upperBoundTy)": x == y, "instTy.IsCType()": x == 5})
    return s.guard(
        771,
        {
            "sameTyButCType": same,
            "typeManager.IsSubtype(instTy, upperBoundTy, implicitBoxed: true, allowOptionBox: false)": ULE(
                x, y
            ),
        },
    )


case(
    TG,
    "generic_diagnostic_consistency",
    771,
    "||",
    "&&",
    "single-bound diagnostics agree with speculative instantiation",
    lambda s: And(y == z, diagnosis(s) == constraints(s)),
)


def generic_arity(s):
    return Not(
        s.guard(
            396, {"typeArgs.isEmpty()": argc == 0, "genericParams.size": total, "typeArgs.size": argc}
        )
    )


case(
    TG,
    "generic_total_mapping",
    396,
    "!=",
    "<",
    "each admitted instantiation has a complete nonempty positional mapping",
    lambda s: And(argc >= 0, total >= 0, generic_arity(s), Or(total == 0, argc != total)),
)
case(
    TG,
    "generic_no_inferred_holes",
    396,
    "||",
    "&&",
    "empty actuals must not enter explicit construction",
    lambda s: And(argc == 0, total == 0, generic_arity(s)),
)


# One column of a matrix over three nullary enum constructors. A row mask is
# an arbitrary subset (or-pattern); the fourth bit is the open-world witness.
def match_rows(s):
    s.require(
        972,
        "checker.AddWitnesses(witnesses)",
        "mc.EnableAttr(Attribute.UNREACHABLE)",
        "checker.FindWitnesses(stack)",
    )
    masks = bits("row0 row1 row2", 4)
    guards = Bools("guard0 guard1 guard2")
    seen = BitVecVal(0, 4)
    dead = []
    for row, g in zip(masks, guards):
        fresh = row & ~seen
        useful = s.guard(998, {"witnesses.isEmpty()": fresh == 0, "mc.patternGuard.isSome()": g})
        unguarded = s.guard(999, {"mc.patternGuard": g})
        dead.append(Not(useful))
        seen = If(And(useful, unguarded), seen | fresh, seen)
    success = s.guard(
        1011,
        {
            "witnesses.isEmpty()": seen == 15,
            "witnesses.size": Sum([If((seen & (1 << i)) == 0, 1, 0) for i in range(4)]),
            "1": 1,
        },
    )
    return masks, guards, dead, seen, success


def match_bad(s, k):
    m, g, d, seen, success = match_rows(s)
    if k == "guard":
        return And(*g, success)
    if k == "wildcard":
        return And(m[0] == 15, Not(g[0]), Or(Not(d[1]), Not(d[2]), Not(success)))
    if k == "reach":
        prior = If(g[0], 0, m[0]) | If(g[1], 0, m[1])
        return d[2] != ((m[2] & ~prior) == 0)
    if k == "duplicate":
        return And(m[0] != 0, m[0] == m[1], g[0], d[1])
    if k == "open":
        return And(*[(i & 8) == 0 for i in m], success)
    return success != ((If(g[0], 0, m[0]) | If(g[1], 0, m[1]) | If(g[2], 0, m[2])) == 15)


for k, n, old, new, desc in [
    (
        "guard",
        999,
        "let None <- mc.patternGuard",
        "true",
        "guard-only matrices cannot prove exhaustiveness",
    ),
    (
        "wildcard",
        998,
        "!witnesses",
        "mc.patternGuard.isSome() && !witnesses",
        "unconditional wildcard dominates the remaining suffix",
    ),
    (
        "reach",
        998,
        "!witnesses",
        "witnesses",
        "third arm is dead exactly when its mask is already covered",
    ),
    (
        "duplicate",
        999,
        "let None",
        "let Some(_)",
        "guarded rows do not shadow an identical later alternative",
    ),
    (
        "open",
        1011,
        "witnesses.isEmpty()",
        "witnesses.size <= 1",
        "known constructors alone leave the open enum witness",
    ),
    (
        "exhaustive",
        1011,
        "witnesses",
        "!witnesses",
        "wildcard probe agrees with union of unconditional rows",
    ),
]:
    case(PU, "match_" + k, n, old, new, desc, lambda s, k=k: match_bad(s, k))


def enum_split(s):
    s.require(722, "for (decl in enumDecl.constructors)", "ctors.add(PatternCtor.NonExhaustiveEnum())")
    opened, matched = Bools("open wildcard")
    extra = s.guard(767, {"enumTy.IsNonExhaustive()": opened})
    known = [s.guard(758, {"decl.GetTy()": True}) for _ in range(3)]
    uncovered = Or(
        And(extra, Not(matched)),
        *[And(ok, Not(matched), x != i, y != i, z != i) for i, ok in enumerate(known)],
    )
    return And(
        ULE(x, 2),
        ULE(y, 2),
        ULE(z, 2),
        uncovered != And(Not(matched), Or(opened, Not(Distinct(x, y, z)))),
    )


case(
    PU,
    "enum_residual_witness",
    767,
    "enumTy.",
    "!enumTy.",
    "non-exhaustive enum requires an extra constructor even after all named arms",
    enum_split,
)
case(
    PU,
    "enum_constructor_surjection",
    758,
    "let Some(targetTy)",
    "let None",
    "closed enum is covered by three singleton arms exactly when they form a permutation or wildcard covers",
    enum_split,
)


# Numeric partitions are proof-side intervals around singleton literal patterns.
# Rune string equality is interpreted on canonical scalar representations.
def literal_partition(s, rune, endpoint):
    w = 21 if rune else 64
    v, lo, hi = bits("value lower upper", w)
    domain = [ULT(lo, hi)]
    if rune:
        domain += [And(ULE(k, 0x10FFFF), Or(ULT(k, 0xD800), UGT(k, 0xDFFF))) for k in (v, lo, hi)]

    def hit(p):
        if rune:
            return s.guard(959, {"left.stringValue": v, "right.stringValue": p})
        return s.guard(
            944, {"left.constNumValue.asInt.Uint64()": v, "right.constNumValue.asInt.Uint64()": p}
        )

    cells = [ULT(v, lo), hit(lo), And(UGT(v, lo), ULT(v, hi)), hit(hi), UGT(v, hi)]
    if endpoint:
        return And(
            *domain,
            Or(lo == 0, hi == (0x10FFFF if rune else 2**64 - 1)),
            Or(v == lo, v == hi),
            hit(lo) == hit(hi),
        )
    return And(*domain, Sum([If(c, 1, 0) for c in cells]) != 1)


for name, n in [("integer", 944), ("rune", 959)]:
    for endpoint in (False, True):
        case(
            PU,
            name + ("_endpoints" if endpoint else "_partition"),
            n,
            "==",
            "<=" if endpoint else "!=",
            "extreme singleton patterns remain distinguishable"
            if endpoint
            else "two literals and three open residual ranges partition the domain exactly once",
            lambda s, r=name == "rune", e=endpoint: literal_partition(s, r, e),
        )

# Filtering over the real macro arity constants. Invalid multi-definition
# shapes are investigated separately, outside the well-formed contract.
macro_constants = {
    a: int(b) for a, b in re.findall(r"let (MACRO_\w+): Int64 = (\d+)", "\n".join(source(MR)[0]))
}


def macro_pair(s, attr):
    ambiguous = s.guard(148, {"argsSize1": x, "argsSize2": y})
    source_text = s.read(153 if attr else 155)
    op, key = re.search(r"argsSize1 (==|!=) (MACRO_\w+)", source_text).groups()
    return ambiguous, If(compare(op, x, macro_constants[key]), x, y)


for attr, n, key in [(True, 153, "ATTR"), (False, 155, "COMMON")]:
    case(
        MR,
        "macro_overload_" + key.lower(),
        n,
        "==",
        "!=",
        "valid complementary arities select the requested macro shape in either order",
        lambda s, a=attr: And(
            Or(And(x == 1, y == 2), And(x == 2, y == 1)), macro_pair(s, a)[1] != (2 if a else 1)
        ),
    )
case(
    MR,
    "macro_ambiguous_duplicate",
    148,
    "==",
    "!=",
    "duplicate valid shapes cannot bind by order",
    lambda s: And(x == y, Or(x == 1, x == 2), Not(macro_pair(s, True)[0])),
)


# Package relation tags: unrelated, other related package, child, same.
# Modifier order: private, internal, protected, public. Only the package
# predicate is called here, not the separate private owner check.
def visible(s, m, r):
    return s.guard(
        97,
        {
            "decl.TestAttr(Attribute.PUBLIC)": m == 3,
            "decl.TestAttr(Attribute.PROTECTED)": m == 2,
            "decl.TestAttr(Attribute.INTERNAL)": m == 1,
            "relation": r,
            "ModulesPackageRelation.NONE": 0,
            "ModulesPackageRelation.CHILD": 2,
            "ModulesPackageRelation.SAME_PACKAGE": 3,
        },
    )


case(
    AC,
    "visibility_widening",
    97,
    "relation !=",
    "relation ==",
    "widening a nonprivate modifier preserves package visibility",
    lambda s: And(UGE(x, 1), ULT(x, y), ULE(y, 3), ULE(z, 3), visible(s, x, z), Not(visible(s, y, z))),
)
case(
    AC,
    "visibility_closer",
    97,
    "relation == ModulesPackageRelation.CHILD",
    "relation != ModulesPackageRelation.CHILD",
    "moving into a closer package cannot revoke package visibility",
    lambda s: And(UGE(x, 1), ULE(x, 3), ULT(y, z), ULE(z, 3), visible(s, x, y), Not(visible(s, x, z))),
)
case(
    AC,
    "public_export",
    97,
    "decl.TestAttr(Attribute.PUBLIC)",
    "false",
    "public package visibility spans the entire relation domain",
    lambda s: And(ULE(x, 3), Not(visible(s, 3, x))),
)
case(
    AC,
    "internal_child_only",
    97,
    "&&",
    "||",
    "internal permits exactly the same package and descendants",
    lambda s: And(ULE(x, 3), visible(s, 1, x) != UGE(x, 2)),
)
case(
    AC,
    "protected_related",
    97,
    "!=",
    "==",
    "protected permits all related packages",
    lambda s: And(ULE(x, 3), visible(s, 2, x) != (x != 0)),
)
case(
    "LookUpImpl",
    "private_hash_collision",
    310,
    "&&",
    "||",
    "outside core exceptions private globals require owner path even for equal hashes",
    lambda s: And(
        x != y,
        s.guard(310, {"owner.fileHash": z, "file.fileHash": z, "owner.filePath": x, "file.filePath": y}),
    ),
)


def member_access(s):
    # Nominal, non-global, non-constructor target after the extend gate.
    own, derived, ctx, specific = Bools("own derived ctx specific")
    pub = s.guard(395, {"target.TestAttr(Attribute.PUBLIC)": x == 3})
    internal = s.guard(429, {"target.TestAttr(Attribute.INTERNAL)": x == 1})
    protected = s.guard(431, {"target.TestAttr(Attribute.PROTECTED)": x == 2})
    parent = s.guard(
        436,
        {
            "SameDecl(curDecl2, targetOuter)": own,
            "SearchTargetDeclForProtectMember(typeManager, curDecl2, targetOuter)": derived,
        },
    )
    alias = s.guard(442, {"targetOuter.specificImplementation": specific})
    private = s.guard(446, {"SameDecl(curDecl3, expectedOuter)": If(alias, A[0] == A[1], own)})
    allowed = Or(
        pub,
        If(
            internal,
            visible(s, x, y),
            If(protected, Or(visible(s, x, y), And(ctx, parent)), And(ctx, private)),
        ),
    )
    return allowed, ctx, own, derived, specific


def member_bad(s, k):
    ok, ctx, own, derived, spec = member_access(s)
    if k == "private":
        return And(x == 0, Not(spec), ctx, Not(own), ok)
    if k == "specific":
        return And(x == 0, spec, ctx, A[0] != A[1], ok)
    if k == "protected":
        return And(x == 2, y == 0, ctx, derived, Not(ok))
    return And(x == 1, y == 0, ctx, derived, ok)


for k, n, old, new, summary in [
    ("private", 431, "target.", "!target.", "private nominal members require the enclosing owner"),
    (
        "specific",
        442,
        "let Some(specific)",
        "let None",
        "specific implementation replaces the common owner for private access",
    ),
    ("protected", 436, "||", "&&", "protected nominal members permit derived access across packages"),
    (
        "internal",
        429,
        "target.",
        "!target.",
        "derivation alone cannot grant access to unrelated internal members",
    ),
]:
    case(AC, "member_" + k, n, old, new, summary, lambda s, k=k: member_bad(s, k))

exported, b1, b2, i1, i2, base, member, imported = Bools("exported b1 b2 i1 i2 base member imported")


def extension(s):
    def imported_bound(b):
        return Not(s.guard(234, {"AccessIsTypeAccessible(typeManager, file, upperBound)": b}))

    allowed = s.guard(
        282,
        {
            "extendDecl.IsExportedDecl()": exported,
            "allUpperBoundsImported": And(imported_bound(b1), imported_bound(b2)),
            "hasAnyInterfacesImported": Or(i1, i2),
            "extendedTypeAccessible": base,
        },
    )
    return And(
        Not(s.guard(349, {"AccessIsExtendAccessible(typeManager, file, extendDecl)": allowed})),
        Not(s.guard(352, {"member.IsExportedDecl()": member})),
        s.guard(355, {"AccessIsExtendMemberImported(typeManager, extendDecl, file, member)": imported}),
    )


for k, n, old, new, fail in [
    ("bounds", 234, "!Access", "Access", Or(Not(b1), Not(b2))),
    ("interface", 282, "&& hasAny", "|| hasAny", Not(Or(i1, i2))),
    ("receiver", 282, "&& extended", "|| extended", Not(base)),
    ("member", 352, "!member", "member", Not(member)),
    ("export", 349, "!Access", "Access", Not(exported)),
    ("import", 355, "AccessIs", "!AccessIs", Not(imported)),
]:
    case(
        AC,
        "extend_requires_" + k,
        n,
        old,
        new,
        "foreign extension access implies " + k + " checks after both export gates",
        lambda s, fail=fail: And(extension(s), fail),
    )


def inheritable(s):
    abstract, opened, mock, sealed, external = Bools("abstract open mock sealed external")
    mockonly = s.guard(
        69, {"decl.TestAttr(Attribute.OPEN)": opened, "decl.TestAttr(Attribute.OPEN_TO_MOCK)": mock}
    )
    final = s.guard(
        248,
        {
            "superClass.TestAttr(Attribute.ABSTRACT)": abstract,
            "superClass.TestAttr(Attribute.OPEN)": opened,
            "TypeCheckClassLikeIsDeclOpenToMock(superClass)": mockonly,
        },
    )
    free = s.guard(129, {"target.TestAttr(Attribute.SEALED)": sealed})
    illegal = s.guard(
        133,
        {"target.TestAttr(Attribute.IMPORTED)": external, "child.TestAttr(Attribute.IMPORTED)": False},
    )
    return And(Not(final), Or(free, Not(illegal))), abstract, opened, mock, sealed, external


def class_bad(s, k):
    ok, a, o, m, se, e = inheritable(s)
    return [
        And(ok, e, se),
        And(ok, Not(o), Not(a)),
        And(ok, o, m),
        And(Not(e), Not(m), Or(a, o), Not(ok)),
    ][k]


for k, (tag, n, old, new) in enumerate(
    [
        ("sealed_border", 133, "&&", "&& !"),
        ("final_parent", 248, "!superClass", "superClass"),
        ("mock_only", 69, "&&", "&& !"),
        ("abstract_or_open", 248, "&&", "||"),
    ]
):
    case(
        "TypeCheckClassLike",
        "inherit_" + tag,
        n,
        old,
        new,
        "local subclass legality under " + tag.replace("_", " ") + " rules",
        lambda s, k=k: class_bad(s, k),
    )


# Pointwise semantics of InitFlowState. A fact for an unreachable successor
# is unobservable. A short snapshot contributes false at later indices.
def snapshot(s, idx, size, bit):
    return s.guard(37, {"index": idx, "definite.size": size, "definite[index]": bit})


def merge(s, l, r):
    a, b = l
    c, d = r
    skip = s.guard(519, {"left.reachable": a})
    other = s.guard(520, {"right.reachable": c, "refEq(left, right)": False})
    expr = re.search(r"i => (.*?) }", s.read(522, True))[1]
    common = lower(tree(expr), {"left.definite[i]": b, "right.definite[i]": d}.__getitem__, None)
    return If(skip, c, If(other, a, True)), If(skip, d, If(other, b, common))


L, R, T = [Bools(f"{k}_reachable {k}_bit") for k in "LRT"]


def flow_bad(s, kind):
    live, fact = merge(s, L, R)
    if kind == "intersection":
        return And(live, fact, Or(And(L[0], Not(L[1])), And(R[0], Not(R[1]))))
    if kind == "reachable":
        return live != Or(L[0], R[0])
    if kind == "order":
        return And(live, fact != merge(s, R, L)[1])
    if kind == "nested":
        q, v = merge(s, (live, fact), T)
        return And(q, v != And(*[Implies(a, b) for a, b in (L, R, T)]))
    return And(L[0], R[0], L[1], R[1], Not(fact))


for tag, n, old, new in [
    ("intersection", 522, "&&", "||"),
    ("reachable", 519, "!left", "left"),
    ("order", 520, "||", "&&"),
    ("nested", 520, "!right", "right"),
    ("complete", 522, "&&", "&& !"),
]:
    case(
        IN,
        "flow_merge_" + tag,
        n,
        old,
        new,
        "definite initialization over reachable predecessors checks " + tag,
        lambda s, k=tag: flow_bad(s, k),
    )
case(
    IN,
    "flow_snapshot_prefix",
    37,
    " < ",
    " <= ",
    "a declaration appended after a snapshot cannot acquire a definite bit",
    lambda s: And(total >= 0, argc >= total, snapshot(s, argc, total, L[1])),
)


def finally_bad(s):
    expr = re.search(r"i => (.*?) }", s.read(2143, True))[1]
    post = lower(
        tree(expr),
        {
            "input.IsDefinite(i)": L[1],
            "output.IsDefinite(i)": R[1],
            "entry.IsDefinite(i)": T[1],
        }.__getitem__,
        None,
    )
    return post != Or(L[1], And(Not(T[1]), R[1]))


case(
    IN,
    "flow_finally_delta",
    2143,
    "!entry",
    "entry",
    "only newly definite finally facts augment each exit path",
    finally_bad,
)

mutable, initialized, global_, ctor, field, common = Bools("mutable initialized global ctor field common")


def blocked(s, init):
    v = s.guard(198, {"vd.isVar": mutable})
    flags = s.guard(
        201,
        {
            "vd.TestAnyAttr(Attribute.GLOBAL, Attribute.INITIALIZED, Attribute.ENUM_CONSTRUCTOR)": Or(
                global_, init
            )
        },
    )
    outside = s.guard(
        204,
        {
            "vd.TestAnyAttr(Attribute.IN_STRUCT, Attribute.IN_CLASSLIKE, Attribute.IN_EXTEND)": field,
            "inInitFunction": ctor,
        },
    )
    inside = s.guard(
        207,
        {
            "vd.TestAnyAttr(Attribute.IN_STRUCT, Attribute.IN_CLASSLIKE)": field,
            "inInitFunction": ctor,
            "vd.TestAttr(Attribute.COMMON)": common,
        },
    )
    return And(Not(v), Or(flags, outside, inside))


for k, n, old, new, fail in [
    ("second_write", 201, "vd.", "!vd.", Not(mutable)),
    ("outside_ctor", 204, "!inInit", "inInit", And(Not(mutable), field, Not(ctor))),
    ("common_field", 207, "&& inInit", "&& !inInit", And(Not(mutable), common, field, ctor)),
]:
    case(
        IN,
        "immutable_" + k,
        n,
        old,
        new,
        "let assignment rejection for " + k.replace("_", " "),
        lambda s, f=fail, k=k: And(f, Not(blocked(s, True if k == "second_write" else initialized))),
    )
case(
    IN,
    "mutable_write",
    198,
    "vd.",
    "!vd.",
    "mutable variables remain assignable after an initialization",
    lambda s: And(mutable, blocked(s, True)),
)


def chain(s):
    present, correct, boxes = Bools("present correct boxes")
    absent = s.guard(17, {"oce.desugarExpr": present})
    fail = s.guard(
        26,
        {
            "oce.desugarExpr": present,
            "Ty.IsTyCorrect(SynOptionalChainExpr(CheckerContext(ctx, SynPos.EXPR_ARG), oce))": And(
                Not(absent), correct
            ),
        },
    )
    mismatch = s.guard(
        31, {"CheckOptionBox(impl.typeManager, target, innerExpr.GetTy().getOrThrow())": boxes}
    )
    return And(Not(fail), Not(mismatch)), present, correct, boxes


def chain_bad(s, k):
    ok, p, c, b = chain(s)
    return [And(ok, Not(c)), And(p, c, b, Not(ok)), And(ok, Not(b))][k]


for i, (tag, n, old, new) in enumerate(
    [
        ("typed", 26, "||", "&&"),
        ("present", 17, "let None", "let Some(_)"),
        ("boxed", 31, "!Check", "Check"),
    ]
):
    case(
        "TypeCheckExpr/OptionalChainExpr",
        "optional_chain_" + tag,
        n,
        old,
        new,
        "optional chain synthesis and contextual checking preserve " + tag + " contract",
        lambda s, k=i: chain_bad(s, k),
    )

case(
    TM,
    "ground_subtype_transitivity",
    2062,
    "root.IsAny()",
    "root.IsNothing()",
    "subtyping composes over the flat ground lattice",
    lambda s: And(ground(s, x, y), ground(s, y, z), Not(ground(s, x, z))),
)


def abi(s, a, b):
    return And(
        Not(s.guard(2161, {"leaf.paramTys.size": a[0], "root.paramTys.size": b[0]})),
        s.guard(
            2172,
            {
                "leaf.isC": a[1],
                "root.isC": b[1],
                "leaf.hasVariableLenArg": a[2],
                "root.hasVariableLenArg": b[2],
            },
        ),
    )


case(
    TM,
    "function_abi_sound",
    2172,
    "&&",
    "||",
    "successful parameter matching implies the same ABI and variadic convention",
    lambda s: And(abi(s, A, B), Or(A[1] != B[1], A[2] != B[2])),
)
case(
    TM,
    "function_arity_preserved",
    2161,
    "!=",
    "<",
    "subtyping never grants access to a missing parameter slot in either signature",
    lambda s: And(abi(s, A, B), A[0] != B[0]),
)


def override_vectors(s):
    accepted = []
    for i in range(3):
        accepted.append(
            Not(
                s.guard(
                    2250,
                    {
                        "t1.ParamMode(idx)": A[i],
                        "t2.ParamMode(idx)": B[i],
                        "CheckTypeCompatibility(t1.paramTys[idx], t2.paramTys[idx], implicitBoxed: false)": C[
                            i
                        ],
                        "TypeCompatibility.IDENTICAL": 0,
                    },
                )
            )
        )
    return And(*accepted, Or(*[Or(A[i] != B[i], C[i] != 0) for i in range(3)]))


case(
    TM,
    "override_vector_modes",
    2250,
    "||",
    "&&",
    "every one of three input slots preserves both mode and exact type",
    override_vectors,
)


def boxed(s, a, b):
    bad = s.guard(
        187,
        {
            "IsSubtypeBoxed(typeManager, root.paramTys[idx], leaf.paramTys[idx])": ULE(b[0], a[0]),
            "IsSubtypeBoxed(typeManager, leaf.paramTys[idx], root.paramTys[idx])": ULE(a[0], b[0]),
        },
    )
    return And(
        Not(bad),
        s.guard(
            192,
            {
                "leaf.isC": False,
                "root.isC": False,
                "leaf.hasVariableLenArg": False,
                "root.hasVariableLenArg": False,
                "IsSubtypeBoxed(typeManager, leaf.retTy, root.retTy)": ULE(a[1], b[1]),
                "IsSubtypeBoxed(typeManager, root.retTy, leaf.retTy)": ULE(b[1], a[1]),
            },
        ),
    )


case(
    "TypeCheckPattern",
    "boxed_pattern_contravariance",
    187,
    "root.paramTys[idx], leaf.paramTys[idx]",
    "leaf.paramTys[idx], root.paramTys[idx]",
    "boxed function patterns admit every promised argument",
    lambda s: And(boxed(s, A, B), ULE(x, B[0]), UGT(x, A[0])),
)
case(
    "TypeCheckPattern",
    "boxed_pattern_covariance",
    192,
    "leaf.retTy, root.retTy",
    "root.retTy, leaf.retTy",
    "boxed function pattern results refine the target result",
    lambda s: And(boxed(s, A, B), ULE(A[1], x), UGT(x, B[1]), x == A[1]),
)


# The variadic tail contributes one slot. Exclude an impossible count
# of INT64_MAX allocated arguments to stay within checked addition.
def pack_bad(s):
    raw = s.guard(432, {"GetPositionalArgSize(ce) + 1": argc + 1, "GetPositionalParamSize(fd)": total})
    return And(argc >= 0, argc < 2**63 - 1, total >= 1, raw != (argc >= total - 1))


case(
    TC,
    "variadic_empty_pack",
    432,
    ">=",
    ">",
    "packing zero trailing arguments is legal exactly at fixed arity",
    pack_bad,
)


def implicit_tail(s):
    has, tail = Bools("hasImplicit tailNamed")
    corrected = s.guard(
        180,
        {
            "callCtx.hasImplicitLastArg": has,
            "hasTrailingNamedParam": tail,
            "posArgs": argc,
            "callCtx.argCount": total,
        },
    )
    count = If(corrected, argc - 1, argc)
    return And(
        argc >= 0,
        total > 0,
        argc <= total,
        Or(
            count < 0, And(argc < total, count != argc), And(has, tail, argc == total, count != total - 1)
        ),
    )


case(
    "CandidateSignatureCache",
    "positional_tail_adjustment",
    180,
    "==",
    "!=",
    "implicit named tail adjusts a nonempty positional prefix exactly once",
    implicit_tail,
)


# Tuple and enum specialization consume a prefix shared by two arrays.
# Arbitrary 64-bit lengths, symbolic index. Taking a successful step is
# safe and the loop exits exactly at min(count, arity).
def zip_bad(s, n, left, right):
    stop = If(argc < total, argc, total)
    test = s.guard(n, {"idx": defaults, left: argc, right: total})
    return And(
        arity_domain,
        defaults <= stop,
        Or(test != (defaults != stop), And(test, Or(defaults + 1 <= defaults, defaults + 1 > stop))),
    )


for n, a, b, name in [
    (393, "tupleTy.typeArgs.size", "pattern.patterns.size", "tuple"),
    (428, "funcTy.paramTys.size", "pattern.patterns.size", "enum"),
    (462, "ctor.arity", "ty.typeArgs.size", "wildcard"),
]:
    case(
        PU,
        name + "_specialization_progress",
        n,
        " < ",
        " <= ",
        "specialization cannot step past either sequence or wrap the cursor",
        lambda s, n=n, a=a, b=b: zip_bad(s, n, a, b),
    )


def literal_residual(s):
    # Compare a Missing constructor against one of Wildcard, Literal, Enum.
    values = {"kind": 1, "other.kind": x, "PatternCtorKind.WILDCARD": 0, "PatternCtorKind.MISSING": 1}
    first = s.guard(180, values)
    reject = s.guard(183, values)
    # The final fallback below is false for Missing as well.
    return And(ULE(x, 3), x != 1, Or(first != (x == 0), And(Not(first), Not(reject))))


case(
    PU,
    "literal_missing_dominance",
    180,
    "||",
    "&&",
    "residual value can be covered by a wildcard but no literal or named constructor",
    literal_residual,
)


def boolean_split(s):
    body = s.read(745, True)
    tags = re.findall(r"ctors.add\(PatternCtor.Boolean\((true|false)\)\)", body)
    if len(tags) != 2:
        raise ValueError(tags)
    yes, no = Bools("yes no")
    missed = Or(*[Not(yes if t == "true" else no) for t in tags])
    return missed == And(yes, no)


case(
    PU,
    "boolean_constructor_completeness",
    745,
    "Boolean(false)",
    "Boolean(true)",
    "both truth values and only both exhaust the Boolean selector",
    boolean_split,
)


def condition_bad(s):
    s.require(
        2320,
        "InitConditionFlow(right.onTrue, MergeFlow(left.onFalse, right.onFalse)",
        "InitConditionFlow(MergeFlow(left.onTrue, right.onTrue), right.onFalse",
    )
    is_and = s.guard(2334, {"binary.op": x, "TokenKind.AND": 0})
    # l and r are reachability/fact pairs of the short-circuit and RHS exits.
    lf, rf, lt, rt = L, R, T, Bools("rightTrue rightBit")
    true_bit = If(is_and, rt[1], merge(s, lt, rt)[1])
    false_bit = If(is_and, merge(s, lf, rf)[1], rf[1])
    true_wrong = And(
        Or(And(x == 1, lt[0]), rt[0]),
        true_bit != And(Implies(And(x == 1, lt[0]), lt[1]), Implies(rt[0], rt[1])),
    )
    false_wrong = And(
        Or(And(x == 0, lf[0]), rf[0]),
        false_bit != And(Implies(And(x == 0, lf[0]), lf[1]), Implies(rf[0], rf[1])),
    )
    return And(ULE(x, 1), Or(true_wrong, false_wrong))


case(
    IN,
    "short_circuit_path_facts",
    2334,
    "==",
    "!=",
    "AND false and OR true merge both feasible ways to reach their respective exits",
    condition_bad,
)


def compound_bad(s):
    s.require(
        1624,
        "let skipped = SaveFlow() CheckExprOption(assign.rightExpr) RestoreFlow(MergeFlow(skipped, SaveFlow()))",
    )
    skip = s.guard(
        1625,
        {"assign.isCompound": True, "assign.op": x, "TokenKind.AND_ASSIGN": 0, "TokenKind.OR_ASSIGN": 1},
    )
    joined = merge(s, L, R)
    return And(ULE(x, 1), L[0], Not(L[1]), R[0], R[1], If(skip, joined[1], R[1]))


case(
    IN,
    "short_circuit_rhs_write",
    1625,
    "==",
    "!=",
    "a write on the conditional RHS alone is insufficient for definite initialization",
    compound_bad,
)


def guarded_read(s):
    # Older snapshot on one arm and a longer tracker on the other.
    state = s.read(521, True)
    extent = re.search(r"Array<Bool>\((min|max)\(", state)[1]
    size = If(argc < total, argc, total) if extent == "min" else If(argc > total, argc, total)
    return And(
        argc >= 0, total >= 0, defaults >= 0, defaults < size, Or(defaults >= argc, defaults >= total)
    )


case(
    IN,
    "merge_snapshot_array_safety",
    521,
    "min(",
    "max(",
    "a merged definite slot can be read safely in both predecessor arrays",
    guarded_read,
)


# The two option traversals have dual continue and break guards. The loop
# invariant equates the computed nesting level and the number of removed
# constructors, including early stop at a malformed arity.
def option_walk(s):
    cores = Bools("core0 core1 core2 core3")
    a = BoolVal(True)
    b = BoolVal(True)
    count, removed = 0, 0
    for core, n in zip(cores, mapping):
        stop = s.guard(919, {"currentTy.IsCoreOptionType()": core, "currentTy.typeArgs.size": n, "1": 1})
        step = s.guard(
            933,
            {
                "Ty.IsTyCorrect(current)": True,
                "current.IsCoreOptionType()": core,
                "current.typeArgs.size": n,
                "1": 1,
            },
        )
        a, b = And(a, Not(stop)), And(b, step)
        count, removed = count + If(a, 1, 0), removed + If(b, 1, 0)
    return count != removed


case(
    "TypeCheckUtil",
    "option_depth_unbox_agreement",
    919,
    "!=",
    "==",
    "depth and unboxing traverse the same maximal unary prefix through four valid nodes",
    option_walk,
)


def option_relation(s):
    # Equal base type under zero to three nested unary Options, initial
    # subtype and equality fast paths excluded for checking the loop alone.
    s.require(6, "currentTarget = currentTarget.typeArgs[0]", "keepGoing = false")
    active = BoolVal(True)
    hits = []
    for i in range(3):
        active = And(
            active,
            s.guard(
                19,
                {
                    "Ty.IsTyCorrect(currentTarget)": True,
                    "currentTarget.IsCoreOptionType()": UGT(y, i),
                    "currentTarget.typeArgs.size": 1,
                    "1": 1,
                },
            ),
        )
        hits.append(
            And(active, s.guard(21, {"typeManager.IsTyEqual(ty, currentTarget)": x == y - i - 1}))
        )
    return And(ULE(x, 3), ULE(y, 3), Or(*hits) != ULT(x, y))


case(
    "TypeCheckExpr",
    "option_nested_payload",
    21,
    "typeManager.",
    "!typeManager.",
    "fallback accepts precisely the proper payload depths of a homogeneous Option chain",
    option_relation,
)


def signed_partition(s):
    from z3 import Extract

    value, pivot = bits("signed_value signed_pivot", 64)
    expr = s.read(944)
    left, right = expr.split(" == ")

    def convert(part, bv):
        if part.startswith("UInt32("):
            return Extract(31, 0, bv)
        if not part.endswith(".Uint64()"):
            raise ValueError(part)
        return bv

    match = convert(left, value) == convert(right, pivot)
    return Sum(If(value < pivot, 1, 0), If(match, 1, 0), If(value > pivot, 1, 0)) != 1


case(
    PU,
    "signed_integer_split",
    944,
    "left.constNumValue.asInt.Uint64() == right.constNumValue.asInt.Uint64()",
    "UInt32(left.constNumValue.asInt.Uint64()) == UInt32(right.constNumValue.asInt.Uint64())",
    "full-width integer equality partitions signed values at a singleton without truncation",
    signed_partition,
)
