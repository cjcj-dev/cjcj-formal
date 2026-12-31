"""Fixed arity, name permutations, overload ordering and contextual lambdas."""

from harness import *

TC = "TypeCheckCall"
CS = "CandidateSignatureCache"
LA = "TypeCheckExpr/LambdaExpr"
x, y, z, u, v, w = bv("x y z u v w", 8)
i, j, n, k = bv("i j n k")
a, b, c, d, e, f, g, h = bits("a b c d e f g h")
p = Site(TC, 1730)


def order(s, law):
    left = expr(grab(r"leftToRight = (leftToRight .*?) rightToLeft =", s))
    right = expr(grab(r"rightToLeft = (rightToLeft .*?) \}", s))

    def beats(A, B):
        l, r = BoolVal(True), BoolVal(True)
        for q, t in zip(A, B):
            l, r = left(l, sub(q, t)), right(r, sub(t, q))
        return And(l, Not(r))

    A, B, C = [x, u], [y, v], [z, w]
    if law == "trans":
        return Implies(And(beats(A, B), beats(B, C)), beats(A, C))
    return And(
        Not(beats(A, A)),
        Not(And(beats(A, B), beats(B, A))),
        beats(A, B) == And(sub(Concat(x, u), Concat(y, v)), Or(x != y, u != v)),
    )


p.block(
    "specificity_asymmetry",
    "strict dominance agrees with proper product inclusion on two nonnumeric arguments",
    ("leftToRight &&", "leftToRight ||"),
    lambda s: order(s, "strict"),
)
p.block(
    "specificity_transitive",
    "strict two-slot specificity is transitive for instantiated partial-order types",
    ("leftToRight && typeManager", "leftToRight && !typeManager"),
    lambda s: order(s, "trans"),
)
p = Site(TC, 1614)
p.check(
    "specificity_mode_pareto",
    "equal receivers require a strict gain and no mode regression",
    "!l.IsSubMode",
    ("!", ""),
    lambda fail: (
        And(Not(fail(sub(x, y))), Not(fail(sub(u, v))), Or(x != y, u != v))
        == And(sub(Concat(x, u), Concat(y, v)), Concat(x, u) != Concat(y, v))
    ),
)
p = Site(TC, 1172)
p.check(
    "modal_copy_exemption",
    "a worse mode matters only at a non-copy position",
    "!l.IsSubMode",
    ("&&", "||"),
    lambda worse: Not(worse(sub(x, y), a)) == Or(a, sub(x, y)),
)
p = Site(TC, 1127)
p.check(
    "overload_pointwise",
    "pointwise nonnumeric comparison is antisymmetric on canonical binary signatures",
    "!typeManager.IsSubtype",
    ("!", ""),
    lambda reject: Implies(
        And(*[Not(reject(sub(q, t))) for q, t in [(x, y), (y, x), (u, v), (v, u)]]), And(x == y, u == v)
    ),
)
p = Site(TC, 706)


def omitted(ok):
    # Mathematical lift is exact here. All differences of nonnegative
    # Int64 counts fit in Int64, including a rejected over-application.
    i, n, k = Ints("actual formal initialized")
    return Implies(
        And(i >= 0, n >= 0, k >= 0, k <= n, i < 2**63, n < 2**63),
        ok(i, n, k, i, n) == And(n - i >= 0, n - i <= k),
    )


p.check(
    "arity_default_interval",
    "diagnostic arity window is equivalent to omitting zero through all initialized slots",
    "ce.args.size >=",
    (">=", ">"),
    omitted,
)
p.check(
    "arity_candidate_intersection",
    "fixed candidates must pass both positional and name constraints",
    "HasSamePositionalArgsSize",
    ("&&", "||"),
    lambda keep: Implies(keep(i == j, a), And(i - j == 0, a)),
)
p = Site(TC, 432)
p.test(
    "arity_variadic_floor",
    "the variadic slot absorbs exactly the excess over the fixed prefix",
    p.body.removeprefix("return "),
    (">=", ">"),
    lambda ok: Implies(And(i >= 0, i < 2**63 - 1, n >= 1), ok(i, n) == (i >= n - 1)),
)
p = Site(TC, 345)
p.test(
    "arity_prefix_suffix",
    "named suffix subtraction partitions the signature into disjoint index ranges",
    "params.size - namedSize",
    ("-", "+"),
    lambda prefix: Implies(
        And(n >= 0, j >= 0, j <= n), And(prefix(n, j) >= 0, prefix(n, j) <= n, n - prefix(n, j) == j)
    ),
)
p = Site(CS, 109)


def suffix(step):
    tail = [None, None, None, BoolVal(True)]
    for idx in [2, 1, 0]:
        tail[idx] = step(tail[idx + 1], [a, b, c][idx])
    return Implies(
        And(i >= 0, i <= 3), pick(tail, i, False) == And(Or(i > 0, a), Or(i > 1, b), Or(i > 2, c))
    )


p.test(
    "arity_tail_dynamic_program",
    "the cached suffix allows omission iff every unsupplied parameter has a default",
    "tail[i + 1] && snapshot[i].hasInitial",
    ("&&", "||"),
    suffix,
)


def prefix(test):
    pos = BitVecVal(3, 64)
    for idx in [2, 1, 0]:
        pos = If(test(pos, BitVecVal(idx, 64), [a, b, c][idx]), pos - 1, pos)
    return BV2Int(pos) == If(Not(c), 3, If(Not(b), 2, If(Not(a), 1, 0)))


p.check(
    "arity_cached_position",
    "the backward scan stops shortening at the final positional parameter",
    "positional ==",
    ("==", ">="),
    prefix,
)
p.check(
    "named_first_index",
    "duplicate nonempty names resolve to the first declaration",
    "map.contains",
    ("&&", "||"),
    lambda insert: Implies(And(x != 0, x == y), If(insert(y == 0, x == y), 1, 0) == 0),
)
p = Site(CS, 180)
p.check(
    "implicit_last_argument",
    "the implicit argument moves to the named suffix only at the positional frontier",
    "hasImplicitLastArg",
    ("&&", "||"),
    lambda adjust: Implies(
        And(i > 0, i <= n), If(adjust(a, b, i, n), i - 1, i) == If(And(a, b, i == n), n - 1, i)
    ),
)
p = Site(CS, 229)
p.test(
    "named_initial_coverage",
    "first named argument seeds coverage from the prefix and default slots only",
    "i < argIdx || ParamHasInitial(i)",
    ("<", "<="),
    lambda covered: Implies(And(i >= 0, j >= 0), Not(covered(i, j, a)) == And(i >= j, Not(a))),
)
p = Site(TC, 223)


def permutation(miss):
    def resolve(q):
        return If(miss(x, q), If(miss(y, q), If(miss(z, q), -1, 2), 1), 0)

    positions = [resolve(t) for t in [u, v, w]]
    return Implies(
        And(Distinct(x, y, z), Distinct(u, v, w), *[member(t, [x, y, z]) for t in [u, v, w]]),
        And(Distinct(*positions), Sum(*positions) == 3, *[t >= 0 for t in positions]),
    )


p.check(
    "named_permutation_unique",
    "a permutation of three distinct labels resolves bijectively onto the slots",
    "identifier.Val()",
    ("!=", "=="),
    permutation,
)
p.check(
    "named_duplicate_safety",
    "an already marked named position cannot be consumed twice",
    "marks[idx]",
    ("marks", "!marks"),
    lambda fail: Implies(
        And(member(u, [x, y]), member(v, [x, y]), Not(fail(If(u == x, v == x, v != x)))), u != v
    ),
)
p = Site(TC, 1832)


def reorder(match):
    def fill(name, value, slots):
        return [If(match(param, name), value, old) for param, old in zip([x, y], slots)]

    return Implies(
        x != y,
        And(same(fill(x, u, fill(y, v, [w, w])), [u, v]), same(fill(y, v, fill(x, u, [w, w])), [u, v])),
    )


p.check(
    "named_sort_commutes",
    "independent writes by two labels yield the same parameter-ordered call",
    "identifier.Val()",
    ("==", "!="),
    reorder,
)
p = Site(TC, 1532)
p.check(
    "named_mode_alignment",
    "reversing named arguments also reverses the formal modes used to rank the call",
    "identifier.Val()",
    ("==", "!="),
    lambda match: Implies(x != y, And(If(match(x, y), u, v) == v, If(match(x, x), u, v) == u)),
)
p = Site(TC, 268)
p.check(
    "positional_fast_path",
    "fast prefix checking stops at the first named slot or argument and before the end",
    "i < params.size",
    ("<", "<="),
    lambda run: Implies(And(i >= 0, n >= 0, run(i, n, a, b)), And(i < n, Not(a), b)),
)
p = Site(TC, 3725)
p.check(
    "cached_arity_boundary",
    "cached omission cannot cross the named frontier even with an initialized suffix",
    "argCount <=",
    ("<=", "<"),
    lambda eligible: Implies(And(i >= 0, n >= 0), eligible(i, n, a) == And(n - i >= 0, a)),
)
p.check(
    "cached_defaults_marks",
    "a supplied defaulted name is accepted once and rejected on the next use",
    "marks[argIndex]",
    ("marks", "!marks"),
    lambda reject: Implies(And(a, b), And(Not(reject(Not(a))), reject(b))),
)
p = Site(LA, 197)
p.check(
    "lambda_cache_invalidation",
    "context changes invalidate inferred parameters and spare explicitly typed lambdas",
    "targetChanged &&",
    ("&&", "||"),
    lambda clear: If(clear(x != y, Or(a, b)), z, u) == If(Or(x == y, And(Not(a), Not(b))), u, z),
)
p = Site(LA, 35)
p.test(
    "lambda_incompatible",
    "missing annotations make a parameter mismatch terminal",
    p.body.removeprefix("return "),
    ("&&", "||"),
    lambda stop: Not(stop(a, Or(b, c))) == Or(Not(a), And(Not(b), Not(c))),
)
p = Site(LA, 554)
p.check(
    "lambda_arity",
    "accepted contextual arity makes every formal lookup in bounds",
    "params.size !=",
    ("!=", "<"),
    lambda reject: Implies(And(i >= 0, i < n, Not(reject(n, k))), i < k),
)
p.check(
    "lambda_parameter_variance",
    "contextual domain flows contravariantly into an annotated parameter",
    "!impl.typeManager.IsSubtype",
    ("!", ""),
    lambda reject: Implies(And(sub(x, y), Not(reject(sub(y, z)))), sub(x, z)),
)
p.check(
    "lambda_mode_inference",
    "contextual modes must refine written modes except on copy types",
    "!impl.typeManager.IsModalCopyType",
    ("&&", "||"),
    lambda reject: Not(reject(a, sub(x, y))) == Implies(Not(a), sub(x, y)),
)
p = Site(LA, 601)
p.check(
    "lambda_body_validity",
    "return inference commits only after body, function and block checks succeed",
    "bodyMatched &&",
    ("&&", "||"),
    lambda commit: Implies(commit(a, b, c), bit(a) + bit(b) + bit(c) == 3),
)
p = Site(LA, 614)
p.check(
    "lambda_bidirectional_commit",
    "neither successful synthesis nor successful argument checking suffices alone",
    "ChkLamBody",
    ("&&", "||"),
    lambda commit: (
        If(commit(a, b), Concat(x, y), Concat(z, z))
        == If(Or(Not(a), Not(b)), Concat(z, z), Concat(x, y))
    ),
)


def result(s):
    fallback, refinement = grab(r"var bodyRetTy = (\w+).retTy .*?bodyRetTy = (\w+).retTy", s)
    types = {"targetFuncTy": x, "bodyFuncTy": y}
    actual = If(a, types[refinement], types[fallback])
    return Implies(
        sub(y, x), And(sub(actual, x), Implies(a, sub(actual, y)), Implies(Not(a), actual == x))
    )


p.block(
    "lambda_result_refinement",
    "the inferred return refines its contextual upper bound when a body signature exists",
    ("bodyFuncTy.retTy", "targetFuncTy.retTy"),
    result,
)
p = Site("TypeCheckExpr/CallArguments", 72)
p.check(
    "inout_target_domain",
    "only pointer, fixed array or CType targets reach inout pointer construction",
    "ptrParamTy.isNone",
    ("&&", "||"),
    lambda reject: Not(reject(a, b, x, y)) == Or(Not(a), Not(b), x == y),
)

p = Site(LA, 237)
p.check(
    "lambda_reinference_frame",
    "reinference clears previously typed declarations and expressions while preserving other nodes",
    "node as Decl",
    ("||", "&&"),
    lambda clear: If(clear(a, b, c), z, x) == If(And(Not(c), Or(a, b)), z, x),
)
p = Site("TypeCheckExpr/TypeCheckCache", 225)
p.check(
    "context_cache_separation",
    "a target or expected-mode change precludes reuse under an injective context key",
    "lastKey ==",
    ("==", "!="),
    lambda reuse: Implies(Or(x != y, u != v), Not(reuse(Concat(x, u), Concat(y, v)))),
)
p = Site("TypeCheckExpr/TypeCheckCache", 209)


def negative(s):
    bypass, failed = [expr(g) for g in guards(s) if "UnsolvedTyVars" in g or "cache.successful" in g]
    return If(bypass(a), c, If(And(b, failed(d)), False, c)) == And(c, Or(Not(a), Not(b), d))


p.block(
    "unsolved_negative_cache",
    "with unsolved variables a previous failure must not suppress a new successful check",
    ("!impl.typeManager.GetUnsolved", "impl.typeManager.GetUnsolved"),
    negative,
)

# Unroll the mark and default arrays for three named formal slots. All
# actuals here have already been resolved by name. Include repeated slots.
p = Site(TC, 3725)


def named_trace(s):
    valid = expr(next(q for q in guards(s) if "index < paramCount" in q))
    duplicate = expr(next(q for q in guards(s) if "marks[argIndex]" in q))
    missing = expr(next(q for q in guards(s) if "!entry" in q))
    mark, fill = grab(r"marks\[index\] = (\w+) hasTy\[index\] = (\w+)", s)
    args = [i, j]
    allowed = And(*[And(q >= 0, q < 3) for q in args])
    seen = [BoolVal(False)] * 3
    defaults = [a, b, c]
    covered = defaults[:]
    checks = []
    for q in args:
        checks.append(Not(duplicate(pick(seen, q, False))))
        for r in range(3):
            writes = And(valid(q, 3), q == r)
            seen[r] = If(writes, mark == "true", seen[r])
            covered[r] = If(writes, fill == "true", covered[r])
    accepted = And(*checks, *[Not(missing(has)) for has in covered])
    expected = And(i != j, *[Or(defaults[t], t == i, t == j) for t in range(3)])
    return Implies(allowed, accepted == expected)


p.block(
    "named_defaults_trace",
    "two supplied names cover three formals exactly when distinct and all omitted slots have defaults",
    ("marks[index] = true", "marks[index] = false"),
    named_trace,
)
