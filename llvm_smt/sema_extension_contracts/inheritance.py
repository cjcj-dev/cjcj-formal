"""Nominal DAGs, signature merging and extension policy."""

from harness import *

TM = "TypeManager"
SI = "InheritanceChecker/StructInheritanceChecker"
CL = "TypeCheckClassLike"
EX = "TypeCheckExtend"
x, y, z, u, v, w = bv("x y z u v w", 8)
a, b, c, d, e, f, g, h = bits("a b c d e f g h")
# Topologically numbered nominal declarations, all three possible edges.
# Enumerate all triples, including diamonds via the direct 0->2 edge.
edges = {(0, 1): a, (1, 2): b, (0, 2): c}
nodes = range(3)
p = Site(TM, 4494)


def closure(s):
    op = grab(r"out\.(\w+)\(", s)

    def reaches(i, j):
        inherited = [
            And(flag, reaches(k, j) if op == "AddAll" else k == j)
            for (n, k), flag in edges.items()
            if n == i
        ]
        return Or(i == j, *inherited)

    return And(
        *[
            Implies(And(reaches(i, j), reaches(j, k)), reaches(i, k))
            for i in nodes
            for j in nodes
            for k in nodes
        ]
    )


p.block(
    "nominal_transitivity",
    "recursive union closes every path in the three-node nominal DAG",
    ("AddAll(ReadAllSuperTys(inheritedTy, typeMapping: substituteMapping))", "Add(inheritedTy)"),
    closure,
)
p = Site(TM, 4508)


def antisymmetric(step):
    def has(i, j):
        return Or(
            i == j, *[And(flag, step(True, has(k, j))) for (n, k), flag in edges.items() if n == i]
        )

    return And(*[Not(And(has(i, j), has(j, i))) for i in nodes for j in nodes if i != j])


p.check(
    "nominal_antisymmetry",
    "distinct nodes in a nominal DAG cannot be mutual supertypes",
    "IsInheritableType",
    ("&&", "||"),
    antisymmetric,
)
p = Site(TM, 1850)
p.check(
    "nominal_reflexivity",
    "self is included for both class-like and struct instances",
    "maybeInstTy.IsClassLike",
    ("||", "&&"),
    lambda add: Implies(Or(a, b), member(x, [If(add(a, b), x, y)])),
)
p = Site(TM, 1892)
p.test(
    "extension_query_monotone",
    "enabling extensions adds exactly the direct extension matches on the fallback path",
    "withExtended && HasExtendedInterfaceTy(ty, superTy, typeMapping)",
    ("&&", "||"),
    lambda has: And(Not(has(False, a)), has(True, a) == a),
)
p = Site(TM, 2159)
p.check(
    "function_contravariance",
    "a valid parameter accepts every argument admitted by the parent type and mode",
    "!root.ParamMode",
    ("||", "&&"),
    lambda bad: Implies(
        And(Not(bad(sub(x, y), sub(u, v))), sub(z, x), sub(w, u)), And(sub(z, y), sub(w, v))
    ),
)
p.test(
    "abi_compatibility",
    "the C convention and variadic flags form disjoint ABI classes",
    "leaf.isC == root.isC && leaf.hasVariableLenArg == root.hasVariableLenArg",
    ("&&", "||"),
    lambda compat: Implies(compat(a, b, c, d), If(a, 2, 0) + bit(c) == If(b, 2, 0) + bit(d)),
)
p = Site(TM, 2175)
p.check(
    "tuple_product_order",
    "covariance on both tuple fields entails covariance of their concatenation",
    "!IsSubtype",
    ("!", ""),
    lambda bad: Implies(And(Not(bad(sub(x, y))), Not(bad(sub(u, v)))), sub(Concat(x, u), Concat(y, v))),
)
p = Site(CL, 120)
p.check(
    "sealed_import_boundary",
    "imported sealed parents can only acquire already imported children",
    "target.TestAttr(Attribute.IMPORTED)",
    ("&&", "||"),
    lambda bad: Not(bad(a, b)) == Implies(a, b),
)
p.check(
    "sealed_common_origin",
    "specific sealed counterpart admits exactly common-part or specific children",
    "FROM_COMMON_PART",
    ("&&", "||"),
    lambda bad: Not(bad(a, b)) == Or(a, b),
)
p = Site(CL, 248)
p.check(
    "class_inheritance_gate",
    "abstract and open classes are inheritable except mock-only opening",
    "!superClass.TestAttr",
    ("&&", "||"),
    lambda reject: Not(reject(a, b, c)) == And(Or(a, b), Not(c)),
)
p = Site(SI, 31)
p.check(
    "interface_strict_edge",
    "superinterface membership excludes reflexive declarations",
    "SameDecl",
    ("&&", "||"),
    lambda edge: Or(edge(x == y, x == x), edge(z == y, z == x)) == And(z == y, x != y),
)
p = Site(SI, 51)
p.check(
    "modal_override_domain",
    "a nonmodal declaration cannot suppress a modal implementation",
    "IsModalDefault",
    ("||", "&&"),
    lambda bypass: Implies(And(a, Not(b)), And(bypass(a, b), bypass(b, a))),
)
p = Site(SI, 76)


def merge_law(keep):
    # A and B unrelated. C may refine either or both. All inputs are defaults.
    def merge(left, right):
        all_ = [Or(l, r) for l, r in zip(left, right)]
        return [
            And(all_[0], keep(And(a, all_[2]))),
            And(all_[1], keep(And(b, all_[2]))),
            And(all_[2], keep(False)),
        ]

    A, B, C = [[i == j for i in nodes] for j in nodes]
    result = merge(merge(A, B), C)
    return And(
        same(result, merge(A, merge(B, C))),
        same(result, [Not(a), Not(b), True]),
        (Sum(*map(bit, result)) > 1) == Not(And(a, b)),
    )


p.check(
    "diamond_modal_maxima",
    "a third default settles a diamond in either order iff it overrides both sides",
    "IsOverriddenModalDefault",
    ("!", ""),
    merge_law,
)
p.check(
    "diamond_duplicate",
    "repeated paths to the same implementation contribute only once",
    "SameDecl",
    ("!", ""),
    lambda insert: (1 + bit(insert(x == y)) > 1) == (x != y),
)
p = Site(SI, 1276)
p.test(
    "diamond_plain_conflict",
    "a three-way plain merge records at least two defaults regardless of grouping",
    "parent.shouldBeImplemented || child.shouldBeImplemented || (parentDefault && childDefault)",
    ("&&", "||"),
    lambda merge: And(
        merge(merge(False, False, a, b), False, Or(a, b), c) == (bit(a) + bit(b) + bit(c) >= 2),
        merge(False, merge(False, False, b, c), a, Or(b, c)) == (bit(a) + bit(b) + bit(c) >= 2),
    ),
)
p.test(
    "abstract_replacement",
    "the selected declaration stays concrete if either implementation is concrete",
    "parentDecl.TestAttr(Attribute.ABSTRACT) || !childDecl.TestAttr(Attribute.ABSTRACT)",
    ("!childDecl", "childDecl"),
    lambda choose: If(choose(a, b), b, a) == And(a, b),
)
p = Site(SI, 1894)
p.check(
    "override_redef",
    "instance members reject static redefinition syntax",
    "Attribute.REDEF",
    ("&&", "||"),
    lambda diag: Not(diag(a, b)) == Implies(b, a),
)
p.check(
    "override_open",
    "non-mock concrete class methods require OPEN while interface defaults do not",
    "Attribute.OPEN",
    ("&&", "||"),
    lambda diag: Not(diag(a, b, c)) == And(Not(c), Implies(b, a)),
)
p.check(
    "override_abstract_partition",
    "an abstract child of an overridable concrete parent has exactly one diagnostic",
    "&& notInInterface",
    ("&&", "||"),
    lambda diag: bit(diag(a, b)) + bit(expr(p.guard("&& !notInInterface"))(a, b)) == bit(a),
)
p = Site(SI, 1449)
p.check(
    "override_covariant_meet",
    "reconciling inconsistent signatures satisfies their result and mode meet",
    "!childTy.retMode",
    ("||", "&&"),
    lambda bad: (
        And(Not(bad(sub(x, y), sub(u, v))), Not(bad(sub(x, z), sub(u, w))))
        == And(sub(x, y & z), sub(u, v & w))
    ),
)
p = Site(SI, 1230)
p.check(
    "override_const_transitive",
    "const obligations propagate across two valid overrides",
    "req.IsConst",
    ("&&", "||"),
    lambda bad: And(Implies(And(Not(bad(a, b)), Not(bad(b, c)), a), c), Not(bad(a, a))),
)
p.check(
    "override_bounds_variance",
    "a candidate may weaken but cannot strengthen the required bound",
    "!required.upperBounds",
    ("!", ""),
    lambda bad: Implies(And(Not(bad(sub(x, y))), sub(z, x)), sub(z, y)),
)
p = Site(SI, 2246)
p.test(
    "override_visibility_order",
    "weak visibility exactly detects a downward step on the four-level access lattice",
    grab(r"let weakVisibility = (.*?) if \(weakVisibility", p.body),
    ("||", "&&"),
    lambda weak: Implies(
        And(ULE(x, 3), ULE(y, 3)), weak(x == 3, y == 3, x == 2, UGE(y, 2), x != 1, y == 0) == ULT(y, x)
    ),
)
p = Site(EX, 40)
p.check(
    "extend_access_meet",
    "constraint visibility is the greatest common lower bound",
    "AccessRank",
    ("<", ">"),
    lambda less: (z <= If(less(x, y), x, y)) == And(z <= x, z <= y),
)
p = Site(EX, 47)
p.check(
    "extend_interface_join",
    "the interface envelope is the least upper bound",
    "AccessRank",
    (">", "<"),
    lambda greater: (If(greater(x, y), x, y) <= z) == And(x <= z, y <= z),
)
p = Site(EX, 890)
p.check(
    "extend_empty_external",
    "an external extension needs an inherited interface to derive visibility",
    "hasExtendedTypeTarget",
    ("||", "&&"),
    lambda stop: Not(stop(a, b, c)) == Or(And(a, Not(b)), Not(c)),
)
p = Site(EX, 388)
p.check(
    "orphan_external_delta",
    "external obligations are exactly the new foreign interfaces after set subtraction",
    "!otherPackageExtendInterfaceTy",
    ("&&", "||"),
    lambda add: add(x, y, Or(x == z, x == u)) == And(x != y, x != z, x != u),
)
p.check(
    "orphan_coherence",
    "on a fresh relation either the target or the interface must be local",
    "isImportedExtendedType &&",
    ("&&", "||"),
    lambda reject: Not(reject(x != z, y == z)) == Or(x == z, y == z),
)
p.check(
    "orphan_no_self_justification",
    "adding a same-package relation cannot discharge a foreign obligation",
    "relatedExtend.fullPackageName",
    ("==", "!="),
    lambda skip: Implies(x == y, Or(a, And(Not(skip(x, y)), b)) == a),
)
p = Site(EX, 558)
p.check(
    "extend_mapping_consistency",
    "successful overlapping substitutions agree at every shared variable",
    "SameTy",
    ("!", ""),
    lambda bad: Implies(And(Not(bad(x == y)), Not(bad(y == z))), x == z),
)

# Check merging on any finite partially ordered set of three modal defaults.
# x,y,z encode interface ancestry downsets. Distinct identities prohibit ties.
p = Site(SI, 76)


def modal_associativity(keep):
    kinds = [x, y, z]

    def merge(l, r):
        active = [Or(q, t) for q, t in zip(l, r)]

        def suppressed(i):
            return Or(*[And(active[j], sub(kinds[j], kinds[i])) for j in nodes if i != j])

        return [And(active[i], keep(suppressed(i))) for i in nodes]

    left = [a, b, c]
    middle = [d, e, f]
    right = [g, h, Bool("third")]
    lhs = merge(merge(left, middle), right)
    rhs = merge(left, merge(middle, right))
    return Implies(Distinct(*kinds), same(lhs, rhs))


p.check(
    "modal_default_associativity",
    "maximal-default merging is associative across arbitrary subsets of three distinct interfaces",
    "IsOverriddenModalDefault",
    ("!", ""),
    modal_associativity,
)
