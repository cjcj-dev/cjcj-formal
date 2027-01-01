"""Usefulness over constructors and pattern matrices. Interval laws use the
actual comparisons emitted for integer for-in, not hypothetical range patterns.
"""

from harness import *

PU = "PatternUsefulness"
FI = "Desugar/AfterTypeCheck/ForInExpr"
i, j, n, m, x, y, z, t = bv("i j n m x y z t")
a, b, c, d, e, f, g, h = bits("a b c d e f g h")
p = Site(PU, 179)
p.check(
    "enum_constructor_separation",
    "within one enum distinct names leave a missing constructor witness",
    "enumIdentifier !=",
    ("||", "&&"),
    lambda miss: Implies(And(x != y, z == x), And(miss(2, 2, x, y), Not(miss(2, 2, z, x)))),
)
p.test(
    "enum_shape_equivalence",
    "matching enum heads agree on nullary versus callable form and type-argument count",
    "leftTy.IsEnum() == rightTy.IsEnum() && leftTy.typeArgs.size == rightTy.typeArgs.size",
    ("&&", "||"),
    lambda matches: Implies(And(matches(a, b, i, j), matches(b, c, j, n)), And(i == n, a == c)),
)
p.test(
    "bool_exhaustiveness",
    "two Boolean alternatives exhaust the domain iff they differ",
    "other.kind == PatternCtorKind.BOOLEAN && boolValue == other.boolValue",
    ("&&", "||"),
    lambda hit: And(*[Or(hit(1, 1, q, a), hit(1, 1, q, b)) for q in [True, False]]) == (a != b),
)
p.check(
    "wildcard_precedence",
    "wildcard and missing catch-all rows each cover all heads before shape tests",
    "other.kind == PatternCtorKind.WILDCARD || other.kind == PatternCtorKind.MISSING",
    ("||", "&&"),
    lambda catch: Implies(
        Distinct(x, y, z), And(catch(x, x, x, y), catch(y, x, y, y), Not(catch(z, x, z, y)))
    ),
)
p = Site(PU, 722)
p.check(
    "open_enum_remainder",
    "full declared coverage still needs a catch-all for an open enum",
    "enumTy.IsNonExhaustive",
    ("enumTy", "!enumTy"),
    lambda extra: Or(b, And(c, d, Not(extra(a)))) == And(Or(b, c), Or(b, d), Or(b, Not(a))),
)


def bool_split(s):
    values = [BoolVal(q == "true") for q in re.findall(r"add\(PatternCtor.Boolean\((\w+)\)\)", s)]
    return And(member(a, values), Distinct(*values))


p.block(
    "wildcard_boolean_partition",
    "the wildcard split enumerates each possible Boolean exactly once",
    ("Boolean(false)", "Boolean(true)"),
    bool_split,
)
p = Site(PU, 938)
p.test(
    "integer_literal_equivalence",
    "same-kind integer and byte rune equality is transitive on their 64-bit values",
    "left.constNumValue.asInt.Uint64() == right.constNumValue.asInt.Uint64()",
    ("==", "!="),
    lambda eq: Implies(And(eq(x, y), eq(y, z)), eq(x, z)),
)
p.check(
    "integer_typed_distinction",
    "identical digits of different resolved integer types are not interchangeable",
    "leftTy.kind !=",
    ("!=", "=="),
    lambda reject: Implies(And(x != y, a, b), reject(a, b, x, y)),
)
p = Site(PU, 321)
p.test(
    "pattern_disjointness",
    "comparable final types are never discarded as unreachable",
    "!goalIsSubtype && !patternIsSubtype",
    ("&&", "||"),
    lambda dead: Implies(
        sub(x, y), And(Not(dead(sub(x, y), sub(y, x))), Not(dead(sub(y, x), sub(x, y))))
    ),
)
p.check(
    "generic_pattern_conservative",
    "generic or non-final types defer disjointness proof",
    "goalTy.HasGeneric",
    ("||", "&&"),
    lambda defer: Implies(Not(defer(a, b, c, d)), And(c, d, Not(a), Not(b))),
)
p = Site(PU, 342)
p.check(
    "nested_irrefutability",
    "recursively nested wildcard tuples are irrefutable iff every leaf is wild",
    "subPattern.AllWildcard",
    ("!", ""),
    lambda reject: And(Not(reject(a)), Not(reject(And(Not(reject(b)), Not(reject(c)))))) == And(a, b, c),
)
p = Site(PU, 360)
p.test(
    "tuple_column_elimination",
    "without constructor coverage only irrefutable rows survive wildcard elimination",
    p.body.removeprefix("return "),
    ("&&", "||"),
    lambda keep: Implies(Not(a), keep(a, x, y, b) == And(x == y, b)),
)
p = Site(PU, 389)
p.check(
    "tuple_field_zip",
    "the tuple decomposition pairs exactly the intersection of valid field positions",
    "tupleTy.typeArgs.size",
    ("&&", "||"),
    lambda take: Implies(And(n >= 0, m >= 0, i >= 0), take(i, n, i, m) == (i < If(n < m, n, m))),
)
p = Site(PU, 402)
p.check(
    "enum_field_arity",
    "a well-typed payload has no dropped or surplus specialized column",
    "funcTy.paramTys.size",
    ("<", ">"),
    lambda take: Implies(And(i >= 0, n == m, n >= 0), take(i, n, i, m) == (i < n)),
)
p = Site(PU, 458)
p.check(
    "wildcard_expansion",
    "wildcard expansion stays within both constructor arity and tuple type arguments",
    "ctor.arity",
    ("&&", "||"),
    lambda take: Implies(And(i >= 0, take(i, n, i, m)), And(i + 1 <= n, i + 1 <= m)),
)
p = Site(PU, 521)
p.check(
    "replace_head_frame",
    "head replacement preserves exactly the prefix and never copies the old head",
    "idx <",
    ("<", "<="),
    lambda keep: Implies(And(n > 0, i >= 0, i < n), If(keep(i, n), x, y) == If(i == n - 1, y, x)),
)
p = Site(PU, 533)


def roundtrip(s):
    # Use exact arithmetic over the non-overflowing Int64 size domain.
    n, m, i = Ints("prefix arity field")
    push = expr(grab(r"var subIdx = (.*?) while", s))
    test = expr(next(q for q in guards(s) if "subIdx" in q))
    apply = Site(PU, 549)
    top = expr(grab(r"var readIdx = (.*?) while", apply.body))
    # Field r occupies slot prefix + (arity-1-r) and is read at top-r.
    return Implies(
        And(n >= 0, m > 0, m <= 2**63 - 1 - n, i >= 0, i < m),
        And(
            test(push(m) - i),
            n + push(m) - i == top(n + m) - i,
            n + push(m) - i >= n,
            n + push(m) - i < n + m,
        ),
    )


p.block(
    "specialize_apply_inverse",
    "reverse push and top-down Apply recover each nested field at its original index",
    ("headSub.size - 1", "headSub.size - 2"),
    roundtrip,
)
p = Site(PU, 549)
p.test(
    "apply_stack_conservation",
    "reconstruction consumes arity fields and restores exactly one head",
    "stack.size - ctor.arity",
    ("-", "+"),
    lambda keep: Implies(
        And(n >= 0, m >= 0, n < 2**63 - 1, m <= 2**63 - 1 - n), keep(n + m, m) + 1 == n + 1
    ),
)


def read_bounds(read):
    n, m, i = Ints("size arity taken")
    return Implies(
        And(n >= m, m >= 0, i >= 0, n < 2**63, read(i, m)), And(n - 1 - i >= n - m, n - 1 - i < n)
    )


p.check(
    "apply_read_bounds",
    "each constructor field read is within the consumed suffix",
    "taken <",
    ("<", "<="),
    read_bounds,
)
p = Site(PU, 609)
p.check(
    "matrix_wildcard_rows",
    "only nonempty rows with irrefutable heads permit matrix-wide elimination",
    "row.IsEmpty",
    ("||", "&&"),
    lambda stop: And(Not(stop(a, b)), Not(stop(c, d))) == And(Not(a), Not(c), b, d),
)
p = Site(PU, 621)


def matrix(keep):
    # Two rows with heads X and Y and unconstrained tails. Specialize at Z.
    # Tail match bits are independent of the head, allowing nested patterns.
    return Or(And(keep(x == z), a), And(keep(y == z), b)) == Or(And(a, z == x), And(b, z == y))


p.check(
    "matrix_specialization",
    "matching the specialized tail commutes with selection of a constructor column",
    "CanSpecialize",
    ("row.Head", "!row.Head"),
    matrix,
)
p = Site(PU, 687)
p.check(
    "matrix_empty_vector",
    "a zero-column query is useful only when no row already covers the empty vector",
    "matrix.IsEmpty",
    ("matrix", "!matrix"),
    lambda witness: witness(And(Not(a), Not(b))) == Not(Or(a, b)),
)
p = Site(PU, 972)
p.block(
    "guarded_rows",
    "a guarded arm alone cannot hide the next matching witness",
    ("let None <- mc.patternGuard", "let Some(_) <- mc.patternGuard"),
    lambda s: (
        Or(a, And(b, If(grab(r"let (None|Some)\S* <- mc.patternGuard", s) == "None", Not(c), c)))
        == If(c, a, Or(a, b))
    ),
)
p = Site(PU, 905)
p.test(
    "sealed_leaf_closed",
    "sealed enumeration excludes all open, nested sealed and abstract leaves",
    p.body.removeprefix("return "),
    ("&&", "||"),
    lambda leaf: leaf(a, Or(b, c, d)) == Not(Or(a, b, c, d)),
)
p = Site(PU, 898)
p.test(
    "sealed_root_closed",
    "a sealed concrete class needs a self case beyond its listed children",
    "!ty.IsClass() || decl.TestAttr(Attribute.ABSTRACT)",
    ("||", "&&"),
    lambda closed: Not(closed(a, b)) == And(a, Not(b)),
)
p = Site(PU, 909)
p.check(
    "sealed_hierarchy_scope",
    "generic and foreign C representations cannot be closed by local enumeration",
    "commonDecl.isNone",
    ("||", "&&"),
    lambda stop: Implies(Not(stop(a, b, c)), And(Not(a), b, Not(c))),
)

# Comparators are read from the emitted TokenKind in each of the four arms.
p = Site(FI, 554)


def intervals(s, law):
    ops = {"LT": operator.lt, "LE": operator.le, "GT": operator.gt, "GE": operator.ge}
    le, ge, lt, gt = [ops[q] for q in re.findall(r"TokenKind\.(\w+)", s)]
    half = lambda lo, hi: And(ge(t, lo), lt(t, hi))
    closed = lambda lo, hi: And(ge(t, lo), le(t, hi))
    if law == "split":
        return Implies(
            And(x <= y, y <= z),
            And(half(x, z) == Or(half(x, y), half(y, z)), Not(And(half(x, y), half(y, z)))),
        )
    if law == "merge":
        return Implies(And(x <= y, y <= z), Or(half(x, y), closed(y, z)) == And(x <= t, t <= z))
    if law == "descending":
        return Implies(
            And(x <= y, y <= z),
            And(gt(t, x), le(t, z)) == Or(And(gt(t, x), le(t, y)), And(gt(t, y), le(t, z))),
        )
    return Implies(
        x <= y, And(closed(x, y) == Or(half(x, y), t == y), closed(x, y) == And(t >= x, t <= y))
    )


p.block(
    "interval_split",
    "ascending half-open ranges split at any interior or boundary point without overlap",
    ("TokenKind.LT", "TokenKind.LE"),
    lambda s: intervals(s, "split"),
)
p.block(
    "interval_merge",
    "a half-open prefix and closed suffix merge to cover exactly the closed interval",
    ("TokenKind.GE", "TokenKind.GT"),
    lambda s: intervals(s, "merge"),
)
p.block(
    "interval_descending",
    "descending unit-step ranges compose across the cut without losing endpoints",
    ("TokenKind.GT", "TokenKind.LT"),
    lambda s: intervals(s, "descending"),
)
p.block(
    "interval_closed_endpoint",
    "closing an ascending range adds exactly its stop even at signed extrema",
    ("TokenKind.LE", "TokenKind.LT"),
    lambda s: intervals(s, "closed"),
)
p = Site(FI, 323)
p.test(
    "range_unit_stride",
    "integer specialization only accepts adjacent steps in either direction",
    "stepValue == 1 || stepValue == -1",
    ("||", "&&"),
    lambda ok: Implies(And(x > -(2**63), x < 2**63 - 1), ok(y, y) == Or(x + y == x - 1, x + y == x + 1)),
)

p = Site("TypeCheckPattern", 475)
p.test(
    "enum_candidate_refinement",
    "non-nullary candidate arity implies the payload checker accepts the same index domain",
    "funcTy.paramTys.size == pattern.patterns.size",
    ("==", "<="),
    lambda match: Implies(
        And(n >= 0, m > 0, match(n, m)),
        Not(expr(Site("TypeCheckPattern", 812).guard("paramTys.size !="))(n, m)),
    ),
)
p = Site("TypeCheckPattern", 1016)
p.check(
    "tuple_typing_specialization",
    "every index of an accepted tuple pattern is visited in decomposition",
    "typeArgs.size !=",
    ("!=", ">"),
    lambda reject: Implies(
        And(i >= 0, i < m, n >= 0, Not(reject(n, m))),
        expr(Site(PU, 389).guard("tupleTy.typeArgs.size"))(i, n, i, m),
    ),
)
p = Site("TypeCheckPattern", 927)
p.check(
    "private_constructor_visibility",
    "either privacy annotation forces the owner visibility check before import lookup",
    "owner.TestAttr(Attribute.PRIVATE)",
    ("||", "&&"),
    lambda private: If(private(a, b), c, True) == Or(c, And(Not(a), Not(b))),
)

# Specialize the nested patterns (A, _) | (_, B) on the Boolean product.
# Recurse on tails only for rows selected by the extracted matrix guard.
p = Site(PU, 621)


def product(s):
    selected = expr(next(guards(s)))
    base = expr(Site(PU, 687).guard("matrix.IsEmpty"))

    def useful(left, right):
        rows = [And(selected(left == a), selected(True)), And(selected(True), selected(right == b))]
        return base(Not(Or(*rows)))

    missing = [useful(l, r) for l in [False, True] for r in [False, True]]
    return And(Sum(*map(bit, missing)) == 1, useful(c, d) == And(c != a, d != b))


p.block(
    "nested_product_witness",
    "two perpendicular wildcard rows leave exactly their complementary Boolean pair",
    ("row.Head().CanSpecialize", "!row.Head().CanSpecialize"),
    product,
)
