"""Independent obligations for the production slices, grouped by specification chapter."""

import re
import z3 as z
from z3 import And, Or, Not, Implies, If, Bool, Bools, BitVec, BitVecs, BitVecVal, UGT, ULT, ULE, UGE
from run import prove, require, source, pins


def bv(n, w=64):
    return BitVecVal(n, w)


def verify():
    types()
    inheritance()
    visibility()
    patterns()
    control()
    numbers()
    constants()
    macros()
    additional_rules()
    incremental()


def types():
    valid, other_valid, equal, generic = Bools("valid other_valid equal generic")
    prove(
        "super_reflexive",
        "2:3271",
        "a correct type is its own supertype after identity substitution",
        lambda c: And(Not(c(1893, valid, valid)), c(1897, equal)),
        valid,
        1897,
        equal,
    )
    parent, resolved, inheritable, ancestor = Bools("parent resolved inheritable ancestor")
    prove(
        "nominal_transitivity",
        "2:3303",
        "one declared edge propagates a proved ancestor relation",
        lambda c: And(c(4510, parent), c(4513, resolved), c((4514, 4515), inheritable, ancestor)),
        ancestor,
        (4514, "&&", "||"),
        And(parent, resolved, inheritable),
    )

    # In the ordinary boxed subtype path, all other fast-path alternatives are false.
    def fast(c, bottom, top):
        return c.dep("support_TypeManager_IsSubtype")(
            (2062, 2063), False, False, bottom, False, True, False, top, False
        )

    k = BitVec("kind", 8)
    prove(
        "nothing_bottom",
        "2:3275",
        "Nothing discharges the subtype test for every concrete target",
        lambda c: fast(c, c(623, k, 1), False),
        k == 1,
        (623, "==", "!="),
    )
    name, core, interface_obj = Bools("builtinSpelling coreDeclaration interface_obj")

    def top(c):
        any_ty = If(
            c(608, k, 1),
            True,
            If(c(609, k, 2), False, Or(c(610, name, True), And(c(611, interface_obj), core))),
        )
        return fast(c, False, any_ty)

    prove(
        "any_top",
        "6:2533",
        "boxed subtyping recognizes Any in the absence of name shadowing",
        top,
        Or(k == 1, And(k == 2, core)),
        (609, "!=", "=="),
        Implies(k == 2, And(interface_obj, name == core)),
    )

    def ffi(c):
        recognized = And(Not(c(616, k, 2)), Or(c(617, name, True), And(c(618, interface_obj), core)))
        query = c.dep("support_TypeManager_IsSubtype")
        ffi_match = query(2061, recognized, valid)
        return query((2062, 2063), ffi_match, False, False, False, True, False, False, False)

    prove(
        "ctype_subtype",
        "13:766",
        "the unshadowed CType fast path admits values satisfying the interop constraint",
        ffi,
        And(k == 2, core, valid),
        616,
        And(interface_obj, name == core),
    )

    classlike, struct, cycle = Bools("classlike struct cycle")
    prove(
        "super_closure_seed",
        "2:3261",
        "nominal closure seeds class, interface and struct instances",
        lambda c: And(Not(c(1851, valid)), c(1863, classlike, struct)),
        Or(struct, classlike),
        1863,
        valid,
    )
    prove(
        "cyclic_parent_stop",
        "6:233",
        "cyclic declarations cannot recurse through nominal supers",
        lambda c: And(Not(c(2365, valid, classlike)), c(2368, resolved), c(2369, cycle)),
        Not(Or(cycle, Not(resolved), Not(valid), Not(classlike))),
        2369,
    )
    seen, x, y = BitVecs("seen child parent", 8)

    def visit(c):
        # Set.Add returns true only on insertion. Each descent removes one unseen bit.
        step = c(4698, (seen & x) == 0)
        return If(step, ULT(~(seen | x), ~seen), (seen & x) != 0)

    prove(
        "super_walk_descent",
        "2:3303",
        "interface recursion decreases the finite unseen set or skips a repeat",
        visit,
        True,
        4698,
        And(x != 0, x & (x - 1) == 0),
    )
    l, r = BitVecs("left right", 8)
    join = Bool("join")

    def order(c, line):
        args = c.grab(line, r"IsSubtype\(([^)]+)\)")
        a, b = [{"lhs": l, "rhs": r}[w.strip()] for w in args.split(",")]
        return ULE(a, b)

    prove(
        "lower_upper_duality",
        "2:3337",
        "supertype search reverses the order on a symbolic chain",
        lambda c: If(join, order(c, 104), order(c, 105)),
        If(join, ULE(l, r), UGE(l, r)),
        (105, "rhs, lhs", "lhs, rhs"),
    )

    def batch(c, i):
        return If(
            z.BoolVal(c.grab(i, r"=> Batch(\w+)\(") == "Join"), If(ULT(l, r), r, l), If(ULT(l, r), l, r)
        )

    prove(
        "covariant_result",
        "9:190",
        "result bounds use the maximum for joins and minimum for meets",
        lambda c: If(join, batch(c, 154), batch(c, 155)),
        If(Or(And(join, UGE(l, r)), And(Not(join), ULE(l, r))), l, r),
        (154, "BatchJoin", "BatchMeet"),
    )
    prove(
        "contravariant_argument",
        "9:190",
        "parameter bounds use the dual operation",
        lambda c: If(join, batch(c, 162), batch(c, 163)),
        If(Or(And(join, UGE(l, r)), And(Not(join), ULE(l, r))), r, l),
        (162, "BatchMeet", "BatchJoin"),
    )
    n, m = BitVecs("arity1 arity2", 64)

    def subtype(c, line, field):
        a, b = c.grab(line, r"IsSubtypeBoxed\(typeManager, ([^)]*)\)").split(", ")
        return ULE(*[{"leaf." + field: l, "root." + field: r}[w] for w in (a, b)])

    prove(
        "tuple_components",
        "9:198",
        "tuple arity and covariance at the arbitrary visited position",
        lambda c: And(Not(c(168, n, m)), subtype(c, 173, "typeArgs[idx]")),
        And(n == m, Not(UGT(l, r))),
        (173, "leaf.typeArgs[idx], root.typeArgs[idx]", "root.typeArgs[idx], leaf.typeArgs[idx]"),
        And(n > 0, m > 0),
    )
    cc1, cc2, var1, var2, ret = Bools("c1 c2 var1 var2 resultSubtype")
    prove(
        "boxed_function",
        "2:3283",
        "function parameter direction, return covariance and calling convention",
        lambda c: And(
            Not(c(182, n, m)), subtype(c, 187, "paramTys[idx]"), c((192, 193), cc1, cc2, var1, var2, ret)
        ),
        And(n == m, UGE(l, r), ret, cc1 == cc2, var1 == var2),
        (187, "root.paramTys[idx], leaf.paramTys[idx]", "leaf.paramTys[idx], root.paramTys[idx]"),
        And(n > 0, m > 0),
    )
    fn, nonfn, tuple_ty, nontuple = Bools("func nonFunc tuple nonTuple")
    prove(
        "function_join_shape",
        "2:3306",
        "two function candidates with distinct parameter counts cannot join pointwise",
        lambda c: Or(c(40, n, m), c(47, fn, nonfn)),
        n != m,
        (40, "!=", "=="),
        And(fn, Not(nonfn), n >= 0, m >= 0),
    )
    prove(
        "tuple_mixed_join",
        "9:198",
        "a tuple and a non-tuple cannot form a structural tuple bound",
        lambda c: c(73, tuple_ty, nontuple),
        Not(Or(Not(tuple_ty), Not(nontuple))),
        (73, "&&", "||"),
        Or(tuple_ty, nontuple),
    )
    prove(
        "invariant_instantiation_key",
        "9:168",
        "same instantiation requires exact type identity at both argument positions",
        lambda c: And(Not(c(3949, n, m)), Not(c(3953, l == r)), Not(c(3953, x == y))),
        And(n == m, z.Concat(l, x) == z.Concat(r, y)),
        3953,
        And(n == 2, m == 2),
    )
    isparam, match = Bools("isParameter matchesAfterSubstitution")
    prove(
        "generic_constructor",
        "9:481",
        "unary constructor match requires a parameter and reconstruction of the target",
        lambda c: And(
            Not(c(3380, valid, other_valid)), Not(c(3383, n, m)), c(3389, isparam), c(3396, match)
        ),
        And(valid, other_valid, n == 1, isparam, match),
        3389,
        And(m == 1, n >= 0),
    )
    concrete, same, constraints = Bools("concrete same constraints")

    def instantiate(c):
        return And(Not(c(2313, n, m)), Not(c(2318, Not(concrete), same)), c(2345, constraints))

    prove(
        "generic_constraints",
        "9:481",
        "uncached constrained instantiation checks arity and fixed arguments before bounds",
        instantiate,
        And(n == m, Implies(concrete, same), constraints),
        (2318, "&&", "||"),
        And(m == 1, n > 0),
    )
    extend, target = Bools("extend target")
    prove(
        "extend_substitution",
        "8:740",
        "an absent extension cannot supply a constraint witness",
        lambda c: If(c(2353, extend), c(2355, constraints), False),
        Not(Or(Not(extend), Not(constraints))),
        2353,
    )
    prove(
        "extend_supertype",
        "8:740",
        "only arity-correct applicable extensions contribute inherited interfaces",
        lambda c: And(
            Not(c(4568, constraints)),
            Not(c(4577, Not(target), n, m)),
            c(4590, resolved),
            Not(c(4591, inheritable)),
            c(4595, ancestor),
        ),
        And(resolved, inheritable, ancestor, constraints, target, n == m),
        (4577, "!=", "=="),
        And(n >= 0, m >= 0),
    )
    abstract, function, req_fn, pair = Bools("abstract function requiredFunction override")
    prove(
        "static_requirement",
        "9:481",
        "an abstract declaration cannot discharge a static function obligation",
        lambda c: And(Not(c(478, abstract)), c(481, function, req_fn), c(482, pair)),
        And(Not(abstract), function, pair),
        478,
        req_fn,
    )
    direct, diff, sub = Bools("directContains changed substitutedContains")
    prove(
        "recursive_argument",
        "9:549",
        "external recursion is detected before or after substitution",
        lambda c: c(314, direct, Not(diff), sub),
        Or(direct, sub),
        (314, "||", "&&"),
        Implies(Not(diff), direct == sub),
    )
    prove(
        "recursion_any_argument",
        "9:549",
        "a recursive argument in either position blocks self-instantiation",
        lambda c: If(c(341, direct), True, c(341, sub)),
        Not(And(Not(direct), Not(sub))),
        341,
    )
    depth, steps = BitVecs("depth steps", 64)

    def budget(c):
        text = source(pins[c.key]["file"])
        limits = [
            int(re.search("const MAX_TYPE_ALIAS_EXPANSION_" + key + r": Int64 = (\d+)", text)[1])
            for key in ("DEPTH", "STEPS")
        ]
        stop = c(3857, depth, limits[0], steps, limits[1])
        step = 1 if c.text(3861).endswith("++") else -1
        return stop, If(stop, steps, steps + step)

    prove(
        "alias_termination",
        "2:3092",
        "uncached alias descent consumes a step or stops at the depth or work limit",
        budget,
        (Not(And(depth <= 256, steps < 8192)), If(And(depth <= 256, steps < 8192), steps + 1, steps)),
        (3857, ">=", ">"),
        And(depth >= 0, steps >= 0),
    )
    boxed, enum, static, field = Bools("referenceEnum enum static field")
    prove(
        "recursive_value_edge",
        "2:2276",
        "concrete unboxed struct and enum fields create value-layout edges",
        lambda c: And(Not(c(112, valid, generic, boxed)), c(113, struct, enum)),
        And(valid, Not(generic), Or(struct, And(enum, Not(boxed)))),
        (112, "|| field is", "&& field is"),
        And(Implies(boxed, enum), Not(And(enum, struct))),
    )
    prove(
        "recursive_storage",
        "2:2276",
        "static fields are excluded from recursive struct storage",
        lambda c: And(Not(c(121, generic)), c(122, struct), c((124, 125), k, 1, static, resolved)),
        And(struct, resolved, k == 1, Not(Or(generic, static))),
        124,
    )
    active = Bool("onStack")
    prove(
        "scc_back_edge",
        "2:1352",
        "only an active earlier vertex lowers the recursive component index",
        lambda c: If(c(183, active, n, m), n, m),
        If(Or(Not(active), m <= n), m, n),
        (183, "&&", "||"),
        And(n >= 0, m >= 0),
    )


def inheritance():
    sub, same, modal, other, default, child_default, abstract, concrete = Bools(
        "super self modal otherModal default childDefault abstract concrete"
    )
    prove(
        "strict_interface",
        "6:2188",
        "a declaration cannot dominate its own default",
        lambda c: c(32, sub, same),
        Not(Or(Not(sub), same)),
        (32, "&&", "||"),
    )
    prove(
        "diamond_specificity",
        "6:2188",
        "an inherited modal default is displaced only by a more specific one",
        lambda c: And(Not(c(52, modal, other)), c(55, sub)),
        And(modal, other, sub),
        52,
    )
    getter, setter, gd, sd = Bools("getter setter getterDefault setterDefault")
    prove(
        "property_default",
        "6:2089",
        "a property's first available accessor determines default status",
        lambda c: If(c(40, Not(getter)), gd, If(c(41, Not(setter)), sd, c(43, default))),
        Or(And(getter, gd), And(Not(getter), setter, sd), And(Not(Or(getter, setter)), default)),
        40,
    )

    def diamond(c):
        # Two modal interface declarations with the same signature and no
        # concrete implementation. The two surviving defaults are unrelated.
        merge = c.dep("support_StructInheritanceChecker_UpdateInheritedMemberIfNeeded")
        use_defaults = merge(
            (1368, 1369),
            True,
            c(68, default, Not(default)),
            c(68, child_default, Not(child_default)),
            False,
            True,
            True,
        )
        count = If(default, bv(1), bv(0)) + If(child_default, bv(1), bv(0))
        conflicts = merge(1376, count)
        return use_defaults, If(use_defaults, conflicts, merge(1276, False, False, default, child_default))

    prove(
        "diamond_override",
        "6:2306",
        "modal interface merge retains two independent defaults as a conflict",
        diamond,
        (True, And(default, child_default)),
        (68, "&&", "||"),
    )
    visible, generic, applies = Bools("visible generic applicable")
    prove(
        "visible_generic_extend",
        "8:1519",
        "instantiation admits visible generic extensions satisfying constraints",
        lambda c: If(c(99, visible), False, c(102, generic, applies)),
        And(applies, visible, generic),
        99,
    )
    n, m = BitVecs("arityA arityB", 64)
    static1, static2, match = Bools("static1 static2 modeMatch")
    prove(
        "overload_partition",
        "6:2454",
        "distinct arities, staticness or input modes separate function candidates",
        lambda c: And(Not(c((185, 186), True, True, n, m)), c(189, static1, static2, match)),
        And(n == m, match, static1 == static2),
        (186, "!=", "=="),
        And(n >= 0, m >= 0),
    )
    prove(
        "static_shadow",
        "6:2264",
        "opposite staticness triggers an inherited name conflict",
        lambda c: c(1875, static1, static2),
        z.Xor(static1, static2),
        (1875, "!=", "=="),
    )
    all_fn, all_prop = Bools("onlyFunctions onlyProperties")
    prove(
        "mixed_diamond_members",
        "6:2264",
        "a multiple-member family must be homogeneous in kind",
        lambda c: c(1813, n, all_fn, all_prop),
        Not(Or(n <= 1, all_fn, all_prop)),
        (1813, "!allProp", "allProp"),
        And(n > 0, Implies(n == 1, Or(all_fn, all_prop))),
    )

    inherited, empty, prior = Bools("inherited emptyMapping earlierConflict")

    def merge(c):
        forwarded = If(c(1428, empty, inherited), False, inherited)
        return And(
            forwarded,
            c.dep("support_StructInheritanceChecker_UpdateInheritedMemberIfNeeded")(
                1276, prior, False, default, child_default
            ),
        )

    prove(
        "diamond_propagation",
        "6:2249",
        "interface merge preserves earlier conflicts even with no substitutions",
        merge,
        Or(prior, And(default, child_default)),
        1428,
        inherited,
    )
    prove(
        "no_abstract_replacement",
        "6:2188",
        "abstract child cannot replace concrete interface behavior",
        lambda c: c(2089, abstract, other),
        And(abstract, Not(other)),
        (2089, "&&", "||"),
    )
    imported, hasBody, body, missing = Bools("imported hasBody body missingAccessor")
    prove(
        "concrete_accessor",
        "6:2302",
        "nonabstract accessor requires an imported definition or a local body",
        lambda c: And(
            Not(c(1958, abstract)),
            Not(c(1962, missing)),
            Not(c(1966, other)),
            Or(c(1969, imported), And(c(1972, hasBody), c(1973, body))),
        ),
        And(Not(Or(abstract, other, missing)), Or(imported, And(body, hasBody))),
        1969,
    )
    extension, baseExtension = Bools("childInExtend parentInExtend")
    prove(
        "extend_shadow",
        "8:986",
        "extension implementation exception excludes default and extension members",
        lambda c: c(2292, Or(default, baseExtension), extension),
        And(extension, Not(default), Not(baseExtension)),
        (2292, "&&", "||"),
    )
    prop, func, interface, related = Bools("prop func interface related")
    prove(
        "extended_default",
        "8:1179",
        "a related non-extension owner cannot override an extended default",
        lambda c: And(
            Not(c(2265, match)),
            Not(c((2266, 2267), func, True, prop, True, default)),
            Not(c(2271, interface, True)),
            Not(c(2275, extension, True)),
            c(2280, related),
        ),
        And(match, Or(func, prop), default, interface, Not(extension), related),
        2275,
        Not(And(prop, func)),
    )
    exported, bounds, interfaces, receiver = Bools("exported bounds interfaces receiver")
    prove(
        "extend_cross_package",
        "8:1519",
        "foreign extension lookup needs export, bounds, an interface and its receiver",
        lambda c: c((356, 357), exported, bounds, interfaces, receiver),
        Not(Or(Not(exported), Not(bounds), Not(interfaces), Not(receiver))),
        356,
    )
    b1, b2 = Bools("bound1 bound2")
    prove(
        "all_extend_bounds",
        "8:1519",
        "a missing second upper bound blocks a constrained extension",
        lambda c: If(c(375, Not(generic)), True, Not(Or(c(380, b1), c(380, b2)))),
        Implies(generic, And(b1, b2)),
        380,
    )
    first, second, pkg = Bools("firstImported secondImported samePackage")
    prove(
        "extend_origin",
        "8:1258",
        "two extensions qualify as a single imported origin only with matching packages",
        lambda c: Not(Or(c(800, first), c(800, second), c(804, pkg, True))),
        And(pkg, first, second),
        804,
    )
    private, protected = Bools("private protected")
    prove(
        "inheritance_visibility",
        "6:2970",
        "inherited protected access survives a package boundary while private is removed",
        lambda c: If(c(170, private), True, c(174, visible, protected)),
        Not(And(Not(private), Or(visible, protected))),
        174,
        Not(And(private, protected)),
    )
    sealed, child_imported, klass = Bools("sealed childImported class")

    def sealed_diag(c):
        check = c.dep("support_TypeCheckClassLikeCheckSealedInheritance")
        denied = And(Not(check(129, sealed)), check(133, imported, child_imported))
        return denied, And(denied, c(153, klass, True, interface, True))

    prove(
        "sealed_boundary",
        "6:133,1875",
        "ordinary local class cannot inherit or implement an imported sealed declaration",
        sealed_diag,
        (And(imported, sealed), And(imported, sealed, interface)),
        (153, "&&", "||"),
        And(klass, Not(child_imported)),
    )


LEVELS = ["PRIVATE", "INTERNAL", "PROTECTED", "PUBLIC"]


def visibility():
    level, rel, other = BitVecs("level relation otherLevel", 8)

    # relation 0 foreign module, 1 sibling, 2 descendant, 3 same package
    def access(c, i):
        return c((i, i + 3), level == 3, rel, 3, level == 2, rel, 0, level == 1, rel, 2, rel, 3)

    legal = And(ULE(level, 3), ULE(rel, 3))
    prove(
        "public_import_boundary",
        "11:231",
        "only public names pass the foreign module lookup gate",
        lambda c: access(c, 1968),
        level == 3,
        1968,
        And(legal, rel == 0),
    )
    prove(
        "protected_module",
        "11:227",
        "protected reference visibility includes siblings but stops at the module",
        lambda c: access(c, 1108),
        rel != 0,
        (1109, "!=", "=="),
        And(legal, level == 2),
    )
    prove(
        "internal_descendants",
        "11:223",
        "internal inherited names are confined to same and descendant packages",
        lambda c: access(c, 163),
        UGE(rel, 2),
        (166, "CHILD ||", "CHILD &&"),
        And(legal, level == 1),
    )
    file_hash, owner_hash, path, owner_path = BitVecs("fileHash ownerHash path ownerPath", 64)

    def private_ctor(c):
        owner_private = level == 0
        return If(
            c(930, owner_private, False),
            c.dep("support_isTargetVisibleToNode")(310, owner_hash, file_hash, owner_path, path),
            True,
        )

    prove(
        "private_enum_file",
        "11:219",
        "a private enum with source files requires matching file identity even on equal hashes",
        private_ctor,
        And(path == owner_path, file_hash == owner_hash),
        930,
        And(level == 0, file_hash == owner_hash),
    )
    imported, package, alias, allowed, same = Bools("direct packageImport alias allowed samePackage")
    prove(
        "qualified_access",
        "11:416",
        "outside the package a qualified lookup requires an import and visibility",
        lambda c: Or(c(921, same, True), c(930, imported), c(936, Not(package), allowed)),
        Or(imported, And(allowed, package)),
        (936, "&&", "||"),
        Not(same),
    )
    prove(
        "alias_access",
        "11:697",
        "resolved type aliases preserve access independently of direct name lookup",
        lambda c: Or(c(1981, imported), And(c(1993, package), c(1995, Not(alias)))),
        Or(imported, And(package, alias)),
        1995,
        Implies(alias, package),
    )
    present, no_sub = Bools("modifier noSubpackages")

    def direct(c):
        v = bv(LEVELS.index(c.grab(473, r"AccessLevel\.(\w+)")), 8)
        for i in reversed(range(469, 473)):
            flag, result = re.findall(r"(?:Attribute|AccessLevel)\.(\w+)", c.text(i))
            v = If(c(i, And(present, level == LEVELS.index(flag))), bv(LEVELS.index(result), 8), v)
        return v

    prove(
        "default_access",
        "11:257",
        "ordinary declarations preserve explicit access and otherwise default to internal",
        direct,
        If(present, level, bv(1, 8)),
        (473, "INTERNAL", "PUBLIC"),
        legal,
    )
    prove(
        "private_import_default",
        "11:1062",
        "an unmodified import is file-private",
        lambda c: If(c(263, present), c(264, level, 0), True),
        Or(level == 0, Not(present)),
        263,
        legal,
    )
    prove(
        "reexport_gate",
        "11:1057",
        "re-export requires an explicit non-private audience with potential clients",
        lambda c: And(c(248, present), Not(c(249, level, 0)), If(c(252, no_sub), level != 1, True)),
        And(present, Or(UGE(level, 2), And(level == 1, Not(no_sub)))),
        249,
        legal,
    )

    def rank(c, i, v):
        result = bv(255, 8)
        for line in range(i, i + 4):
            name, num = re.search(r"AccessLevel\.(\w+) => (\d+)", c.text(line)).groups()
            result = If(v == LEVELS.index(name), bv(int(num), 8), result)
        return result

    levels = And(legal, ULE(other, 3))
    prove(
        "reexport_order",
        "11:1052",
        "all import levels preserve the language visibility order",
        lambda c: ULE(rank(c, 526, level), rank(c, 526, other)),
        Or(level == other, ULT(level, other)),
        (528, "2", "1"),
        levels,
    )
    prove(
        "declaration_exposure",
        "6:2922",
        "a declaration cannot expose a less accessible type",
        lambda c: c(76, level, other),
        Not(UGT(level, other)),
        (76, "<=", "<"),
        levels,
    )
    src, alias_id = BitVecs("name aliasName", 32)
    found, wildcard = Bools("found wildcard")

    def renamed(c):
        table = {"importSpec.content.aliasName.Val()": alias_id, "sourceName": src}
        return And(Not(c(416, False)), Not(c(420, wildcard)), c(427, found)), If(
            c(428, alias), table[c.text(429)], table[c.text(431)]
        )

    prove(
        "reexport_alias",
        "11:697,1052",
        "selective re-export exposes the alias when supplied",
        renamed,
        (found, If(alias, alias_id, src)),
        (429, "importSpec.content.aliasName.Val()", "sourceName"),
        And(found, Not(wildcard)),
    )
    final = BitVec("downstreamLevel", 8)

    def path(c):
        compat = c.dep("support_IsCompatibleImportAccessLevel")
        return And(c(444, compat(521, other, level)), c(444, compat(521, final, other)))

    prove(
        "reexport_transitive",
        "11:1052",
        "two compatible re-export edges cannot widen the original audience",
        path,
        And(UGE(level, other), UGE(other, final), UGE(level, final)),
        444,
        And(levels, ULE(final, 3), level > 0, other > 0, final > 0),
    )
    prove(
        "reexport_dependency",
        "11:1052",
        "only re-export imports of the requested package introduce this graph edge",
        lambda c: And(c(92, found), Not(c(95, allowed)), c(98, src, alias_id)),
        And(found, allowed, alias_id == src),
        95,
    )

    def decode(c):
        result = bv(0, 8)
        for i in [886, 883, 880]:
            result = If(c(i, level), bv(LEVELS.index(c.grab(i + 1, r"AccessLevel\.(\w+)")), 8), result)
        return result

    prove(
        "cjo_access_decode",
        "11:1052",
        "wire import visibility is preserved and unknown levels fail private",
        decode,
        If(ULE(level, 3), level, bv(0, 8)),
        (883, "2u8", "1u8"),
    )

    def install(c):
        def value(i):
            out = bv(255, 8)
            for j in range(i, i + 4):
                key, attr = re.search(r"AccessLevel\.(\w+) => .*\.(\w+)\)?$", c.text(j)).groups()
                out = If(level == LEVELS.index(key), bv(LEVELS.index(attr), 8), out)
            return out

        return value(861), value(872)

    prove(
        "cjo_import_modifier",
        "11:1052",
        "materialized modifier and attributes agree for every access level",
        install,
        (level, level),
        (874, "Attribute.PROTECTED", "Attribute.PUBLIC"),
        legal,
    )


def patterns():
    generic, other_generic, final, other_final, sub, reverse, bottom = Bools(
        "generic otherGeneric final otherFinal subtype reverse bottom"
    )

    def unreachable(c):
        return If(
            c(326, bottom),
            True,
            If(c((329, 330), generic, other_generic, final, other_final), False, c(337, sub, reverse)),
        )

    prove(
        "unreachable_type",
        "4:800",
        "resolved Nothing or unrelated closed final types make a type arm unreachable",
        unreachable,
        Or(bottom, And(Not(Or(generic, other_generic, sub, reverse)), final, other_final)),
        337,
    )
    prove(
        "covering_type",
        "4:800",
        "a non-bottom supertype pattern covers all selector values",
        lambda c: c((439, 441), bottom, sub),
        And(sub, Not(bottom)),
        (439, "&&", "||"),
        Implies(bottom, Not(sub)),
    )
    wild, tuple_ty, a, b = Bools("wild tuple firstCover secondCover")
    prove(
        "tuple_wildcards",
        "4:969",
        "a pair of irrefutable wildcard subpatterns covers the tuple",
        lambda c: If(c(343, wild, True), True, And(c(346, tuple_ty, True), Not(c(348, a)), Not(c(348, b)))),
        Or(wild, And(tuple_ty, a, b)),
        348,
        Not(And(tuple_ty, wild)),
    )
    n, m, i = BitVecs("size arity index", 64)
    prove(
        "wildcard_specialization",
        "4:761",
        "tuple specialization generates precisely the component positions",
        lambda c: c(462, i, n, i, m),
        i < n,
        462,
        And(i >= 0, n >= 0, m == n, m > 0),
    )
    empty, empty_row = Bools("emptyMatrix emptyRow")
    prove(
        "wildcard_base",
        "4:430",
        "a single all-wildcard row closes the matrix",
        lambda c: c(597, n, a),
        And(a, n == 1),
        (597, "==", "!="),
        n > 0,
    )
    prove(
        "matrix_heads",
        "4:430",
        "the universal head optimization needs a nonempty matrix and defined wildcard heads",
        lambda c: And(Not(c(610, empty)), Not(c(614, empty_row, a)), Not(c(614, False, b))),
        And(a, b, Not(Or(empty, empty_row))),
        614,
    )
    sealed, klass, abstract, interface, opened = Bools("sealed class abstract interface open")
    prove(
        "sealed_root",
        "6:133",
        "a concrete sealed class is not exhausted merely by listing descendants",
        lambda c: If(c(899, sealed), False, c(902, klass, abstract)),
        And(sealed, Implies(klass, abstract)),
        902,
    )
    prove(
        "sealed_leaves",
        "6:151",
        "an open or abstract descendant cannot close a sealed hierarchy",
        lambda c: c(906, interface, Or(opened, sealed, abstract)),
        Not(Or(interface, opened, sealed, abstract)),
        906,
    )
    file, pkg, identity, name = Bools("hasFile package identity equalName")
    prove(
        "sealed_locality",
        "6:133",
        "closed hierarchy evidence needs both package identity and matching qualified names",
        lambda c: And(c(890, file), c(891, pkg), c(892, identity, True, name, True)),
        And(name, identity, file, pkg),
        (892, "&&", "||"),
        Implies(identity, name),
    )
    prove(
        "disjoint_class",
        "4:800",
        "generic or extensible classes cannot justify disjointness",
        lambda c: And(
            Not(c(876, False, False, False, False, generic, False)), c(881, Or(opened, abstract, sealed))
        ),
        Not(Or(generic, opened, abstract, sealed)),
        881,
    )
    prove(
        "enum_payload",
        "4:858",
        "constructor decomposition pairs only existing parameter and pattern positions",
        lambda c: c(428, i, n, i, m),
        i < If(n < m, n, m),
        (428, "&&", "||"),
        And(n >= 0, m >= 0, i >= 0),
    )
    typed, enum, fn = Bools("typed enum function")
    prove(
        "enum_candidate",
        "4:858",
        "bare constructors denote enum values and payload constructors must match arity",
        lambda c: If(c(476, n == 0), And(c(477, typed), c(478, enum)), And(c(482, fn), c(483, m, n))),
        Or(And(n == 0, typed, enum), And(n > 0, fn, n == m)),
        476,
        And(n >= 0, m >= 0, Not(And(enum, fn)), Implies(fn, typed)),
    )
    prove(
        "enum_payload_types",
        "4:858",
        "a unary pattern must check its payload and return the selector enum",
        lambda c: Not(Or(c(818, m, n), c((826, 827), a), c(832, b))),
        And(m == 1, a, b),
        832,
        And(n == 1, m >= 0),
    )
    prove(
        "or_pattern_legality",
        "4:460",
        "heterogeneous alternatives and forbidden bindings invalidate an or-pattern",
        lambda c: c((162, 163), a, b),
        Not(And(a, b)),
        (162, "||", "&&"),
    )
    guard, body, boolean = Bools("hasGuard bodyValid boolGuard")
    prove(
        "guard_type",
        "4:1016",
        "absent guards pass and present guards must type-check as Bool",
        lambda c: If(c(188, guard), c(190, boolean), c(187)),
        Implies(guard, boolean),
        188,
    )
    prove(
        "match_result_context",
        "4:546",
        "a synthesized case body in a typed match must be valid and below the target",
        lambda c: And(Not(c(198, Not(body))), Not(c(214, sub)), c(219, typed)),
        And(typed, body, sub),
        214,
    )
    prove(
        "selectorless_case",
        "4:496",
        "wildcard bypasses the Boolean test but never the result type requirement",
        lambda c: And(Or(c(66, wild), Not(c(68, boolean))), c(74, body)),
        Or(And(wild, body), And(boolean, body)),
        66,
    )

    def total(c):
        ex = c.dep("support_CheckMatchExprNoSelectorExhaustiveness")
        found = Or(ex(239, a), ex(239, b))
        return And(Not(c(122, Not(empty_row))), Not(c(131, Not(ex(253, found)))))

    prove(
        "selectorless_total",
        "4:508",
        "two typed conditional cases require a default to pass the exhaustiveness check",
        total,
        And(Not(empty_row), Or(a, b)),
        131,
    )
    # Specialize one row of the usefulness matrix over the two Bool values.
    guarded = Bools("guardA guardB")

    def coverage(c):
        check = c.dep("support_CheckMatchExprHasSelectorExhaustivenessAndReachability")

        def contribution(covers, has_guard):
            return And(c(625, covers), check(999, Not(has_guard)))

        return And(
            Or(contribution(a, guarded[0]), contribution(wild, False)),
            Or(contribution(b, guarded[1]), contribution(wild, False)),
        )

    prove(
        "guarded_bool_coverage",
        "4:490",
        "guarded true and false arms do not guarantee coverage without fallback",
        coverage,
        Or(wild, And(a, b, Not(Or(*guarded)))),
        625,
    )
    x, y = BitVecs("literal1 literal2", 64)
    prove(
        "typed_literal_equality",
        "4:604",
        "equal bits in different resolved integer types are distinct patterns",
        lambda c: And(Not(c((940, 941), True, True, n, m)), c(944, x, y)),
        z.Concat(x, n) == z.Concat(y, m),
        944,
    )
    k, t = BitVecs("suffix target", 8)
    prove(
        "literal_defaults",
        "2:128",
        "ideal integer and floating pattern literals default to their 64-bit types",
        lambda c: (
            If(c(26, k, 0), bv(int(c.grab(27, r"INT(\d+)")), 8), k),
            If(c(33, t, 0), bv(int(c.grab(34, r"FLOAT(\d+)")), 8), t),
        ),
        (If(k == 0, bv(64, 8), k), If(t == 0, bv(64, 8), t)),
        (27, "64", "32"),
    )
    in_range = Bool("rangeOK")
    prove(
        "integer_pattern_range",
        "4:604",
        "an unsuffixed or matching integer pattern is range checked in the selector type",
        lambda c: And(Not(c(48, k, 255)), If(c(52, typed, k, t, k, 0), c(54, in_range), True)),
        And(k != 255, Implies(And(typed, Or(k == 0, k == t)), in_range)),
        (52, "||", "&&"),
        And(t != 0, t != 255),
    )
    prove(
        "float_pattern_suffix",
        "2:128",
        "a mismatched explicit float suffix prevents context-driven retyping",
        lambda c: And(Not(c(63, k, 255)), c(67, typed, k, t, k, 0)),
        And(typed, Or(k == 0, k == t)),
        67,
        And(t != 0, t != 255),
    )


def control():
    p, q, g, r = Bools("pattern nextPattern guard rhs")

    def branch(c):
        # Follow block labels, including the pair returned to the selector loop.
        dests = c.grab(518, r"condValue\), (.*), CurrentBlock").split(", ")
        fail, success = c.grab(535, r"return \(([^)]+)").split(", ")
        jump = {"nextBlock": "trueBlock", "falseBlock": "falseBlock"}
        matched = If(p, jump[dests[0]] == success, jump[dests[1]] == success)
        caller = c.dep("support_Translator_TranslateMatchWithSelector")
        guard = c.dep("support_Translator_TranslatePatternGuard")
        arg = caller.grab(216, r"Guard\(current, falseBlock, (\w+)")
        require(guard.text(287) == "currentBlock = trueBlock" and arg == "matchedBlock", "guard entry")
        body = guard.grab(301, r"\), (\w+),$") == guard.grab(303, r"return (\w+)")
        on_false = guard.grab(302, r"^(\w+),") == fail and caller.text(241) == "currentBlock = falseBlock"
        test = guard.dep("support_Translator_TranslateMatchGuardCondition")
        require(test.text(279).endswith("cond, trueBlock, falseBlock, CurrentBlock())"), "branch order")
        # For an undesugared && guard, failed left operands go directly to the next case.
        left_targets = test.text(264).split(", ")[:2]
        right = And(matched, If(g, left_targets[0] == "rightBlock", left_targets[1] == "rightBlock"))
        taken = And(right, r, body)
        return matched, right, taken, Or(Not(matched), And(matched, Not(taken), on_false))

    prove(
        "guard_order",
        "4:466",
        "only a successful pattern evaluates its guard and false guards resume the search",
        branch,
        (p, And(p, g), And(p, g, r), Not(And(p, g, r))),
        (518, "nextBlock, falseBlock", "falseBlock, nextBlock"),
    )

    def condition(c):
        labels = c.grab(732, r"Branch\(cond, (.*), CurrentBlock").split(", ")
        hit = If(p, labels[0] == "currentBody", labels[1] == "currentBody")
        return hit, And(Not(hit), q)

    prove(
        "first_true_case",
        "4:502",
        "ordered conditional match reaches case two only after case one fails",
        condition,
        (p, And(q, Not(p))),
        (732, "currentBody, nextBlock", "nextBlock, currentBody"),
    )

    def alternatives(c):
        jump = c.grab(443, r"trueBlock, (\w+)")
        resume = c.grab(447, r"= (\w+)")
        return If(p, resume == "innerTrue", resume == "innerFalse"), Or(
            If(p, jump == "innerTrue", jump == "innerFalse"), And(Not(p), q)
        )

    prove(
        "ordered_alternatives",
        "4:466",
        "success of an or-pattern skips the next alternative",
        alternatives,
        (Not(p), Or(p, q)),
        (447, "innerFalse", "innerTrue"),
    )
    terminal, loop, reachable = Bools("terminated loop reachable")
    prove(
        "case_fallthrough",
        "4:466",
        "terminated arms never branch to the result merge block",
        lambda c: And(Not(c(318, terminal)), c(321, loop, reachable)),
        And(Or(reachable, loop), Not(terminal)),
        318,
    )
    some, coalesce, binary = Bools("some coalescing binary")
    value, fallback = BitVecs("payload fallback", 32)

    def coalescing(c):
        d = c.dep("support_DesugarForCoalescing")
        match = d.dep("support_ConstructOptionMatch")
        arms = {d.grab(i, r"(\w+)\.body\.add"): d.grab(i, r"add\((\w+)") for i in (105, 107)}
        names = d.grab(114, r"OptionMatch\(left, (.*), someVar").split(", ")
        order = [match.grab(i, r"add\((\w+)") for i in (69, 82)]
        require(
            order == ["valCase", "wildMatchCase"] and match.text(76).endswith("= otherExpr"), "arm order"
        )
        chosen = If(some, arms[names[0]] == "right", arms[names[1]] == "right")
        runs = And(c(129, binary), c(130, coalesce, True))
        require(
            match.text(64) == "matchExpr.selector = selector"
            and c.dep("coalesce_payload").text(46) == "valMatchCase.exprOrDecls = someExpr",
            "selector and binding",
        )
        return runs, And(runs, chosen), If(chosen, fallback, value)

    prove(
        "coalesce_effects",
        "4:3087",
        "the fallback expression is evaluated exactly on None and supplies that result",
        coalescing,
        (True, Not(some), If(some, value, fallback)),
        130,
        And(binary, coalesce),
    )
    core, enum, ok, present = Bools("core enum correct present")
    n = BitVec("arguments", 64)
    prove(
        "option_identity",
        "2:1616",
        "only unary enums with the core declaration qualify as Option",
        lambda c: And(c(531, enum, n, enum), c(532, core)),
        And(n == 1, core, enum),
        531,
        And(n >= 0, Implies(core, enum)),
    )
    prove(
        "coalesce_operand",
        "4:3087",
        "a resolved left operand must have the core package, Option name and unary shape",
        lambda c: And(Not(c(1036, ok, enum)), Not(c(1047, core, True, n)), c(1049, present, True)),
        And(ok, enum, core, present, n == 1),
        (1047, "||", "&&"),
        n >= 0,
    )
    prove(
        "coalesce_payload",
        "4:3087",
        "only a typed Option with an available payload can create the binding arm",
        lambda c: And(c(10, ok), Not(c(11, core, n == 0))),
        And(ok, core, n > 0),
        10,
        n >= 0,
    )
    prove(
        "chain_selector",
        "4:1943",
        "optional sugar requires a typed Option selector and exactly two arms",
        lambda c: Not(Or(c(348, Not(present)), c(352, ok), c(356, core), c(365, n))),
        And(present, ok, core, n == 2),
        365,
        n >= 0,
    )

    def chain(c):
        lowering = c.dep("support_DesugarOptionalChainWithMatchCase")
        bindings = [lowering.grab(i, r"CreateMatchCase\(\w+, (\w+)") for i in (372, 376)]
        success = If(some, bindings[0] == "caseExpr", bindings[1] == "caseExpr")
        wrapped = c.grab(388, r"InCore\((\w+)") == "OPTION_VALUE_CTOR"
        require(c.text(391).endswith("CreateSelector(expr)))"), "chain argument")
        return success, And(success, wrapped)

    prove(
        "chain_short_circuit",
        "4:1943",
        "a value chain runs its selector only for Some and rewraps a successful result",
        chain,
        (some, some),
        (388, "OPTION_VALUE_CTOR", "OPTION_NONE_CTOR"),
    )

    def nested(c):
        # Unroll the initial wrapper and three nested steps.
        idx = bv(int(c.grab(512, r"= (\d+)")))
        result = bv(1)
        for _ in range(3):
            more = c(513, idx, n, u=True)
            result = If(more, result + 1, result)
            idx = If(more, idx + 1, idx)
        return result

    prove(
        "nested_options",
        "2:1616",
        "one through four question marks generate the corresponding Option depth",
        nested,
        n,
        (513, "<", "<="),
        And(n >= 1, n <= 4),
    )


def numbers():
    w, x, y = BitVecs("width x y", 64)
    mask64 = bv(-1)
    widths = (8, 16, 32, 64)

    def low(v, k):
        return z.ZeroExt(64 - k, z.Extract(k - 1, 0, v))

    def signed(v, k):
        return z.SignExt(64 - k, z.Extract(k - 1, 0, v))

    def mask(c, k):
        return If(c(491, bv(k)), mask64, c(494, bv(1) << k))

    prove(
        "integer_width",
        "2:128",
        "integer operations reject widths outside the 64-bit carrier",
        lambda c: c(521, w, w),
        Not(And(w >= 1, w <= 64)),
        (521, "<=", "<"),
    )
    prove(
        "width_mask",
        "4:2523",
        "the width mask retains exactly the representable low bits",
        lambda c: [x & mask(c, k) for k in widths],
        [low(x, k) for k in widths],
        (494, "1u64", "2u64"),
    )

    def wrap_add(c, k):
        top = mask(c.dep("width_mask"), k)
        l = x & top
        r = y & top
        space = c(451, mask64, l)
        return If(
            c(448, bv(k)), (l + r) & top, If(c(452, space, r, u=True), c(453, r, space), c(455, l, r))
        )

    prove(
        "wrap_add",
        "4:2523",
        "unsigned addition agrees with the low part of a 65-bit sum at every integer width",
        lambda c: [wrap_add(c, k) for k in widths],
        [low(z.ZeroExt(1, x) + z.ZeroExt(1, y), k) for k in widths],
        (453, "1u64", "0u64"),
    )

    def wrap_sub(c, k):
        top = mask(c.dep("width_mask"), k)
        l = x & top
        r = y & top
        diff = c(465, r, l)
        return If(
            c(462, l, r, u=True),
            c(463, l, r),
            If(c(466, bv(k)), c(467, bv(1) << k, diff), c(469, mask64, diff)),
        )

    prove(
        "wrap_subtract",
        "4:2523",
        "borrow wraps to the width-specific modulus including the full carrier",
        lambda c: [wrap_sub(c, k) for k in widths],
        [low(x - y, k) for k in widths],
        (469, "1u64", "0u64"),
    )
    # Inductive shift/add multiplication invariant, modulo 256.
    acc, a, b = BitVecs("acc multiplicand multiplier", 8)

    def multiply_step(c):
        shift = int(c.grab(481, r">>= (\d+)"))
        odd = c(478, b & 1)
        nxt = z.LShR(b, shift)
        return If(odd, acc + a, acc) + If(c(482, nxt), a + a, a) * nxt

    prove(
        "multiply_step",
        "4:2523",
        "UInt8 shift-add preserves accumulator plus outstanding product",
        multiply_step,
        acc + a * b,
        (481, "1u64", "2u64"),
        b != 0,
    )

    def truncate(c, k):
        bias = int(c.grab(1807, r"- (\d+)"))
        return If(c(1804, bv(k)), x, x & ((bv(1) << k) - bias))

    prove(
        "unsigned_narrowing",
        "2:2824",
        "constant evaluation recovers each unsigned representation",
        lambda c: [truncate(c, k) for k in widths],
        [low(x, k) for k in widths],
        (1807, "- 1", "- 2"),
    )

    def sign_extend(c, k):
        t = truncate(c.dep("unsigned_narrowing"), k)
        bit = bv(1) << (k - int(c.grab(1815, r"- (\d+)")))
        return If(c(1811, bv(k)), x, If(c(1816, t & bit), t - (bv(1) << k), t))

    prove(
        "signed_narrowing",
        "2:2824",
        "narrow signed constants are sign extended",
        lambda c: [sign_extend(c, k) for k in widths],
        [signed(x, k) for k in widths],
        (1815, "- 1", "- 2"),
    )

    def bits(c, k):
        modulus = bv(1) << k
        rem = z.SRem(x, modulus)
        rem = If(c(417, rem), rem + modulus, rem)
        offset = c(425, x, bv(1 << 63))
        sign = int(c.grab(426, r"(0x\w+)u64"), 16)
        return If(c(414, bv(k)), rem & (modulus - 1), If(c(422, x), x, sign + offset))

    prove(
        "signed_encoding",
        "2:2897",
        "negative and positive signed operands map to their two's complement residues",
        lambda c: [bits(c, k) for k in widths],
        [low(x, k) for k in widths],
        (426, "0x8000000000000000", "0x4000000000000000"),
    )

    def decode(c, v, k):
        m = mask(c.dep("width_mask"), k)
        t = v & m
        sign = bv(1) << (k - int(c.grab(433, r"width - (\d+)")))
        magnitude = ((t ^ m) + int(c.grab(440, r"\+ (\d+)"))) & m
        return If(c(434, t & sign), t, If(c(437, bv(k), t, bv(1 << 63)), bv(1 << 63), -magnitude))

    prove(
        "decode_sign",
        "2:2824",
        "sign-bit and minimum-value cases implement signed interpretation",
        lambda c: [decode(c, x, k) for k in widths],
        [signed(x, k) for k in widths],
        (440, "1u64", "0u64"),
    )

    def normalize(c):
        k = 16
        width = int(c.grab(405, r"SignedToBits\(value, (\w+)").replace("width", "16"))
        return decode(c.dep("decode_sign"), bits(c.dep("signed_encoding"), width), k)

    prove(
        "normalize_signed",
        "2:2824",
        "the Int16 normalization round trip preserves representable values",
        normalize,
        x,
        (405, "value, width", "value, 8"),
        And(x >= -32768, x <= 32767),
    )

    def unsigned_norm(c):
        op = c.grab(409, r"value (.) BitMask")
        return [
            (x & mask(c.dep("width_mask"), k) if op == "&" else x | mask(c.dep("width_mask"), k))
            for k in widths
        ]

    prove(
        "normalize_unsigned",
        "2:2897",
        "unsigned normalization is invariant under addition of the width modulus",
        unsigned_norm,
        [low(x + (bv(1) << k), k) for k in widths],
        (409, "&", "|"),
    )
    throwing, checked, saturating = Bools("throwing checked saturating")
    policies = z.AtMost(throwing, checked, saturating, 1)
    # Compare Int8 compiler arithmetic in its Int64 carrier with exact Int9 arithmetic.
    v1, v2 = BitVecs("int8_x int8_y", 8)
    l, r = z.SignExt(56, v1), z.SignExt(56, v2)

    def signed_policy(c, add):
        lo, hi = bv(-128), bv(127)
        if add:
            hi = (bv(1) << (8 - int(c.grab(397, r"width - (\d+)")))) - 1
            d = c.dep("support_IsSignedAddOverflow")
            overflow = d(196, r, l, hi, r, r, l, lo, r)
            is_sat = d(197, overflow, saturating, True)
            wrapped = signed(l + r, 8)
            neg = d(198, wrapped, l)
        else:
            lo = -(bv(1) << (8 - int(c.grab(389, r"width - (\d+)"))))
            d = c.dep("support_IsSignedSubOverflow")
            overflow = d(208, r, l, hi, r, r, l, lo, r)
            is_sat = d(209, overflow, saturating, True)
            wrapped = signed(l - r, 8)
            neg = d(210, wrapped, l)
        push = c.dep("support_BCHIRInterpreter_PushIfNotOverflow")
        return (
            overflow,
            push(1356, overflow, throwing, True),
            And(push(1365, checked, True), push(1368, overflow)),
            If(is_sat, If(neg, lo, hi), wrapped),
        )

    def policy_spec(exact):
        ov = Or(exact > 127, exact < -128)
        clamp = If(exact < -128, bv(-128), If(exact > 127, bv(127), z.SignExt(55, exact)))
        return ov, And(throwing, ov), And(checked, Not(ov)), If(saturating, clamp, signed(exact, 8))

    e1, e2 = z.SignExt(1, v1), z.SignExt(1, v2)
    prove(
        "signed_add_policies",
        "4:2522-2524",
        "Int8 upper bound yields correct throwing, checked, wrapping and saturating addition",
        lambda c: signed_policy(c, True),
        policy_spec(e1 + e2),
        (397, "width - 1", "width - 2"),
        policies,
    )
    prove(
        "signed_sub_policies",
        "4:2522-2524",
        "Int8 lower bound yields correct subtraction under all overflow policies",
        lambda c: signed_policy(c, False),
        policy_spec(e1 - e2),
        (389, "width - 1", "width - 2"),
        policies,
    )

    def unsigned_sat(c):
        width = int(c.grab(401, r"BitMaskForWidth\((\w+)").replace("width", "8"))
        limit = mask(c.dep("width_mask"), width)
        d = c.dep("support_IsUnsignedAddOverflow")
        u, v = z.ZeroExt(56, v1), z.ZeroExt(56, v2)
        over = d(264, u, limit, v, u=True)
        wrap = low(u + v, 8)
        return If(d(265, over, True, True), If(d(266, wrap, u, u=True), bv(0), limit), wrap)

    total = z.ZeroExt(56, v1) + z.ZeroExt(56, v2)
    prove(
        "saturating_unsigned",
        "4:2524",
        "UInt8 addition clamps to the largest representable value",
        unsigned_sat,
        If(total > 255, bv(255), total),
        (401, "(width)", "(7)"),
    )

    def quotient(c, i):
        op = c.grab(i + 3, r"NormalizeUnsigned\(x (.) y")
        result = {"/": z.UDiv, "%": z.URem}[op](v1, v2)
        return c(i, v2), If(c(i, v2), bv(0, 8), result)

    div = z.UDiv(z.ZeroExt(1, v1), z.ZeroExt(1, v2))
    prove(
        "unsigned_division",
        "4:2264",
        "UInt8 division rejects zero before computing an unsigned quotient",
        lambda c: quotient(c, 294),
        (Not(UGT(v2, 0)), If(v2 == 0, bv(0, 8), z.Extract(7, 0, div))),
        294,
    )
    prove(
        "unsigned_remainder",
        "4:2264",
        "a nonzero UInt8 divisor yields the remainder after removing whole multiples",
        lambda c: quotient(c, 301),
        (v2 == 0, If(v2 == 0, bv(0, 8), v1 - z.Extract(7, 0, div) * v2)),
        (304, " % ", " / "),
    )


def constants():
    a, b, d, broken, unsafe, guard, body = Bools("lhs rhs declaration broken unsafe guard body")
    has, constant, constructor = Bools("has const constructor")
    prove(
        "const_constructor",
        "16:327",
        "a non-const constructor and a const method cannot supply a const initializer",
        lambda c: Or(c(207, constant, constructor), c(207, a, b)),
        Or(And(b, a), And(constructor, constant)),
        (207, "&&", "||"),
    )
    prove(
        "const_initializer_context",
        "16:205",
        "returns and function bodies inside a const variable enter its const context",
        lambda c: And(Not(c(301, constant)), Not(c(305, has)), c(312, a, True, b, True)),
        And(constant, Not(has), Or(a, b)),
        301,
        Not(And(a, b)),
    )
    prove(
        "const_return_scope",
        "16:146",
        "a return within a const initializer cannot escape its const function context",
        lambda c: And(c(713, constant), c(714, has), c(715, body)),
        And(Not(body), has, constant),
        715,
    )
    prove(
        "const_coalescing",
        "16:146",
        "the right operand of coalescing is checked against the result type in a const context",
        lambda c: If(c(807, guard, True, has), c(808, d, a), c(810, b, a)),
        And(a, If(guard, d, b)),
        (808, "&&", "||"),
        And(has, Implies(d, b)),
    )
    prove(
        "const_branches",
        "16:146",
        "a constant condition does not exempt either branch from constant checking",
        lambda c: c(819, b, If(c(816, has), c(817, a, guard), guard)),
        And(guard, b, Implies(has, a)),
        (817, "&&", "||"),
    )
    prove(
        "const_match_guard",
        "16:146",
        "a nonconstant guard rejects an otherwise constant case",
        lambda c: And(Not(c(824, broken)), If(c(828, has), c(829, body, guard), guard)),
        And(Not(broken), guard, Implies(has, body)),
        (829, "&&", "||"),
    )
    prove(
        "const_match_selector",
        "16:146",
        "a match requires a constant selector and constant arms",
        lambda c: c(848, b, c(848, a, c(846, constant))),
        Not(Or(Not(a), Not(b), Not(constant))),
        (848, "&&", "||"),
    )
    prove(
        "const_block",
        "16:219",
        "a safe block accumulates failures from declarations and expressions",
        lambda c: And(Not(c(919, unsafe)), c(928, body, c(926, d, c(923)))),
        And(d, body, Not(unsafe)),
        919,
    )
    member, init, this, qualified, ref = Bools("member inInit this qualified reference")
    prove(
        "const_field_write",
        "16:327",
        "the constructor exception is limited to its own resolved fields",
        lambda c: And(
            Not(c(935, init)), Not(c(938, member)), If(c(940, qualified), c(942, this), c(944, ref))
        ),
        And(member, init, Or(And(qualified, this), And(Not(qualified), ref))),
        938,
        Not(And(qualified, ref)),
    )
    prove(
        "const_tuple",
        "16:146",
        "a typed pair requires constant children and both element conversions",
        lambda c: If(c(790, has, True, bv(2), bv(2)), c(792, b, c(792, a, constant)), constant),
        And(a, b, constant),
        (792, "&&", "||"),
        has,
    )

    def fold(c, start, end, l, r):
        out = {}
        ops = {
            "==": lambda: l == r,
            "!=": lambda: l != r,
            "&&": lambda: And(l, r),
            "||": lambda: Or(l, r),
            "<": lambda: l < r,
            ">": lambda: l > r,
            "<=": lambda: l <= r,
            ">=": lambda: l >= r,
        }
        for i in range(start, end + 1):
            k, op = re.search(r"BIN_(\w+) => .*MakeBool\(left (\S+) right\)", c.text(i)).groups()
            out[k] = ops[op]()
        return [out[key] for key in sorted(out)]

    prove(
        "const_boolean",
        "16:146",
        "Boolean folding deterministically implements conjunction, disjunction and equality",
        lambda c: fold(c, 1434, 1437, a, b),
        [If(a, b, False), If(a, True, b), Not(z.Xor(a, b)), z.Xor(a, b)],
        (1436, "&&", "||"),
    )
    x, y = BitVecs("runeA runeB", 64)
    prove(
        "const_rune_order",
        "4:2603",
        "all six constant Rune comparisons agree with code point order",
        lambda c: fold(c, 1449, 1454, x, y),
        [x == y, UGE(x, y), UGT(x, y), ULE(x, y), ULT(x, y), x != y],
        (1451, "<=", "<"),
        And(ULE(x, 0x10FFFF), ULE(y, 0x10FFFF)),
    )

    def order(c):
        before = c.grab(494, r" (OrderByGlobalReads)\(") == "OrderByGlobalReads"
        require(before and c.text(496) == "result.add(id)", "producer traversal")
        # Cached ordered prefix ends at index x. Visiting an unseen consumer
        # appends its producer first unless that producer is already in the prefix.
        skip = c(492, Not(has))
        return If(skip, x, x + 1), If(skip, x + 1, x + 2)

    prove(
        "const_dependency_order",
        "16:205",
        "an acyclic producer is visited once and precedes its consumer",
        order,
        (If(has, x, x + 1), If(has, x + 1, x + 2)),
        492,
        And(x >= 0, x < 100000),
    )
    prove(
        "const_ready",
        "16:205",
        "only earlier non-excluded producers are available for folding",
        lambda c: Or(c(501, broken), c(503, x, y)),
        Not(And(Not(broken), x < y)),
        (503, ">=", ">"),
        And(x >= 0, y >= 0),
    )


def macros():
    custom, invocation, nested, annotation, reeval, success, failed = Bools(
        "custom invocation nested annotation reeval success failed"
    )
    prove(
        "macro_children",
        "14:707",
        "nested invocations remain discoverable below an annotation",
        lambda c: Or(And(c(94, invocation), c(95, custom)), c(99, annotation, True, nested)),
        Or(And(invocation, Not(custom)), And(nested, annotation)),
        (99, "&&", "||"),
    )

    def ready(c):
        gate = c.dep("support_IsMacroCallReadyForEval")
        count = If(gate(526, success, True), bv(1), bv(0)) + If(gate(526, nested, True), bv(1), bv(0))
        refresh = gate(533, count, bv(2))
        # INIT, ordinary non-interpolation invocation, valid argument syntax.
        require(
            c.dep("support_refreshMacroCallArgs").text(363).endswith("MacroEvalStatus.READY"),
            "refresh result",
        )
        return c(1358, gate(538, refresh, True))

    prove(
        "inner_before_outer",
        "14:707",
        "the single-threaded scheduler invokes an ordinary parent after both children finish",
        ready,
        And(success, nested),
        1358,
    )
    prove(
        "generated_macro_order",
        "14:702",
        "only successful generating calls are traversed again",
        lambda c: Not(c(1332, reeval, success, True)),
        Implies(reeval, success),
        1332,
    )
    prove(
        "macro_reevaluation",
        "14:702",
        "custom annotation outputs need another pass only with nested calls",
        lambda c: If(c(1212, custom), c((1214, 1215), nested), Not(c(1221, failed, True))),
        Or(And(custom, nested), And(Not(custom), Not(failed))),
        1212,
    )
    at, modal, ident, builtin, same = Bools("at modal identifier builtin sameName")
    prove(
        "generated_tokens",
        "14:697",
        "re-expansion distinguishes fresh invocations from builtin annotations and the current name",
        lambda c: c((110, 113), at, True, modal, ident, builtin, same, True),
        And(at, ident, Not(Or(modal, builtin, same))),
        (113, "!=", "=="),
    )
    fault, invalid = Bools("workerError invalidTokens")
    prove(
        "failed_expansion",
        "14:675",
        "worker failures, invalid expansions and failed calls cannot publish success",
        lambda c: Not(Or(c(368, Not(fault)), c(371, invalid, failed, True))),
        And(Not(fault), Not(invalid), Not(failed)),
        (371, "||", "&&"),
    )
    x, y, n = BitVecs("local parent length", 64)
    prove(
        "macro_package",
        "14:1058",
        "ordinary local same-name definition and call trigger the package diagnostic",
        lambda c: c(22, x, y),
        Not(x != y),
        (22, "==", "!="),
    )
    interpolation, outer, parens, scope = Bools("interpolation useParent parenthesized scope")
    prove(
        "interpolation_context",
        "14:675",
        "a synthetic interpolation does not become the enclosing macro context",
        lambda c: If(c(142, interpolation), y, x),
        If(Not(interpolation), x, y),
        142,
    )
    prove(
        "macro_source_line",
        "14:675",
        "a generated builtin line uses the parent position only when requested and present",
        lambda c: If(c(410, outer), If(c(411, invocation), y, x), x),
        If(And(outer, invocation), y, x),
        411,
    )
    prove(
        "macro_file_scope",
        "14:827",
        "replacement retains the call-site file ahead of a fallback",
        lambda c: If(c(237, scope), x, y),
        If(Not(scope), y, x),
        237,
    )
    prove(
        "macro_splice",
        "14:680",
        "replacing one macro node preserves unrelated siblings and rejects invalid locations",
        lambda c: And(Not(c(146, x, x, n)), c(152, y, x)),
        And(x == y, x >= 0, x < n),
        152,
        And(y >= 0, y < n),
    )
    prove(
        "macro_scope_replay",
        "14:675",
        "reevaluation preserves a known declaration scope for unparenthesized invocations",
        lambda c: If(c(266, parens), bv(0), If(c(269, scope), x, bv(1))),
        If(And(Not(parens), scope), x, If(parens, bv(0), bv(1))),
        269,
    )
    primary, decl, param = Bools("primary decl parameter")
    prove(
        "macro_ctor_scope",
        "14:675",
        "a primary parameter macro is matched by position and constructor scope",
        lambda c: And(c(219, param, x, y), c(220, invocation), c(221, scope), c(227, primary)),
        And(param, primary, scope, invocation, y == x),
        (219, "&&", "||"),
    )
    start, end, marker = Bools("stringLiteral multiline containsInterpolation")
    prove(
        "macro_in_string",
        "14:675",
        "interpolation parsing is confined to marked string tokens",
        lambda c: Not(c((1083, 1084), start, True, end, True, marker)),
        And(marker, Or(start, end)),
        (1083, "&&", "||"),
        Not(And(start, end)),
    )
    ctx = Bools("context parent children names messages items assertions reports interpolation")
    prove(
        "macro_context_isolation",
        "14:719",
        "any contextual input or pending effect excludes independent expansion",
        lambda c: c((82, 84), ctx[0], *[Not(v) for v in ctx[1:-1]], ctx[-1]),
        Not(Or(*ctx)),
        (84, "!call.isForInterpolation", "call.isForInterpolation"),
    )
    # Abstract equal-width identifiers and token streams by distinct BV values.
    # The actual key serializes these fields in a fixed order.
    a, b, d, e = BitVecs("args1 args2 attrs1 attrs2", 32)

    def token_key(c):
        fields = [c.grab(i, r"inv\.(\w+)") for i in (76, 77)]

        def key(args, attrs):
            return z.Concat(*[dict(args=args, attrs=attrs)[field] for field in fields])

        return key(a, d) == key(b, e)

    prove(
        "macro_token_identity",
        "14:685",
        "attribute and argument token sequences are distinct key components",
        token_key,
        And(a == b, d == e),
        (77, "attrs", "args"),
    )
    independent, pure, hit, stale, ready_flag = Bools("independent pure hit stale ready")
    prove(
        "macro_library_identity",
        "14:827",
        "only an independent pure expansion with current library identity can hit",
        lambda c: And(
            Not(c((103, 105), False, False, False, False, independent, failed, True, pure)),
            Not(c(107, False, x, y)),
            c(115, hit),
        ),
        And(hit, pure, Not(failed), independent, x == y),
        (107, "!=", "=="),
    )
    prove(
        "macro_generation",
        "14:719",
        "a ready expansion cannot overwrite existing output or cross cache generations",
        lambda c: Not(
            Or(
                c((130, 131), False, ready_flag, failed, True, independent, stale, False),
                c(133, invalid),
                c(136, x, y, hit),
            )
        ),
        And(ready_flag, independent, x == y, Not(Or(failed, hit, invalid, stale))),
        (136, "||", "&&"),
    )


def incremental():
    # Compiler invariants for preserving ch. 11 semantics under separate compilation.
    x, y, s, t = BitVecs("first second seed other", 64)
    combine = z.Function("combine", z.BitVecSort(64), z.BitVecSort(64), z.BitVecSort(64))

    def fold(c, a, b):
        # Two records are sufficient to test an adjacent permutation. Hash
        # equality uses only congruence, without assuming collision freedom.
        if c.text(12) == "sort(records)":
            a, b = If(ULT(a, b), a, b), If(ULT(a, b), b, a)
        require(c.text(14).endswith("ASTHasher.CombineHash(result, record) }"), "hash fold")
        return combine(combine(s, a), b)

    prove(
        "cjo_order",
        "CJO",
        "permuting two export records preserves the fingerprint",
        lambda c: fold(c, x, y) == fold(c, y, x),
        True,
        (12, "sort(records)", "records.reverse()"),
    )
    field, static, exported, private, hidden, member, top = Bools(
        "field static exported private suppressed member top"
    )
    prove(
        "cjo_layout",
        "CJO",
        "all instance fields including private storage participate in layout",
        lambda c: If(c(43, field, True, static), combine(s, x), s),
        If(Or(static, Not(field)), s, combine(s, x)),
        (43, "!member", "member"),
    )
    generic, inline, saved, defined = Bools("generic inline saved defined")

    def record(c):
        external = c((53, 54), top, member, exported, hidden, private)
        skip = c(69, saved, external, generic, inline)
        return external, Not(Or(skip, c(70, Not(defined))))

    visible = And(exported, Or(member, top), Not(Or(private, hidden)))
    prove(
        "cjo_generic_body",
        "CJO",
        "visible generic bodies enter the body digest even when payload saving is disabled",
        record,
        (visible, And(defined, Or(saved, And(visible, Or(generic, inline))))),
        (69, "generic ||", "generic &&"),
        Not(And(top, member)),
    )
    multi, reexport = Bools("multi reexport")
    prove(
        "cjo_reexport",
        "CJO",
        "individual re-export records contribute to signature change tracking",
        lambda c: If(c(87, multi, reexport), combine(s, x), s),
        If(Or(multi, Not(reexport)), s, combine(s, x)),
        87,
    )

    def wire(c):
        writer = c.dep("support_ASTWriter_AST2FB")
        vals = {"signatureHash": x, "exportBodyHash": y}
        fields = [vals[writer.grab(i, r"bytes, hashes\.(\w+)")] for i in (476, 477)]
        offset = int(c.grab(1276, r"offset \+ (\d+)"))
        return fields[0], fields[offset // 8]

    prove(
        "cjo_wire_pair",
        "CJO",
        "the two UInt64 channels round trip without swapping or aliasing",
        wire,
        (x, y),
        (1276, "+ 8", "+ 0"),
    )

    def cache(c):
        vals = {"signatureHash": x, "exportBodyHash": y}
        sig, body = [vals[name] for name in re.findall(r"importHashes\.(\w+)", c.text(118))]
        return c.dep("support_IncrementalScopeAnalysis")((495, 496), s, sig, t, body)

    prove(
        "import_invalidation",
        "CJO",
        "either serialized fingerprint mismatch triggers full-compilation rollback",
        cache,
        Not(And(x == s, y == t)),
        (118, ".exportBodyHash", ".signatureHash"),
    )
    local, hashed, named = Bools("local hashed mangledName")

    def aggregate(c):
        use = And(Not(c(237, local)), c(238, hashed))
        inputs = {"signatureHash": x, "exportBodyHash": y}
        key = combine(bv(0), s)
        return [If(use, combine(key, inputs[c.grab(i, r"hashes\.(\w+)")]), bv(0)) for i in (244, 245)]

    prove(
        "import_channels",
        "CJO",
        "a nonlocal hashed import contributes independent keyed signature and body records",
        aggregate,
        [If(Or(local, Not(hashed)), bv(0), combine(combine(bv(0), s), v)) for v in (x, y)],
        (245, "exportBodyHash", "signatureHash"),
    )
    prove(
        "legacy_import",
        "CJO",
        "only external unindexed packages with named declarations enter initial AST comparison",
        lambda c: Not(Or(c(270, local, hashed), c(274, Not(named)))),
        And(named, Not(local), Not(hashed)),
        (270, "||", "&&"),
    )

    def partition(c):
        deferred = Not(Or(c(300, local, Not(hashed)), c(302, Not(named))))
        eager = Not(Or(c.dep("legacy_import")(270, local, hashed), Not(named)))
        return Or(deferred, eager), And(deferred, eager)

    prove(
        "dependency_partition",
        "CJO",
        "deferred and eager routes cover each foreign named declaration exactly once",
        partition,
        (And(named, Not(local)), False),
        300,
    )
    # Revision numbers are ordered UInt64 values, zero means never verified.
    now, verified, changed, dep2, count = BitVecs("revision verified changed secondDep computes", 64)
    history = And(UGT(now, verified), ULE(changed, verified), verified != 0, ULE(dep2, now))
    seen = Bool("alreadyRead")

    def reads(c):
        append = c(63, seen)
        return If(append, If(seen, bv(2), bv(1)), If(seen, bv(1), bv(0)))

    prove(
        "dependency_reads",
        "Revision",
        "a read records its dependency exactly once including repeated requests",
        reads,
        bv(1),
        63,
    )

    def reuse(c):
        # Compare the public dependency log with the internal reuse decision.
        # The query exists and was verified previously.
        present = c(133, True)
        publish = c.dep("support_RevisionQueryEngine_Publish")
        probe = c.dep("support_RevisionQueryEngine_CanReuse")
        changed_at = If(publish(156, verified, x, y), now, changed)
        stale = Or(probe(146, changed_at, verified, u=True), probe(146, dep2, verified, u=True))
        reusable = If(probe(142, verified, now), True, If(probe(143, verified), False, Not(stale)))
        return UGE(changed_at, changed), reusable, And(present, stale)

    prove(
        "early_cutoff",
        "Revision",
        "equal results preserve change time and adding a newer dependency can only veto reuse",
        reuse,
        (True, And(x == y, ULE(dep2, verified)), Or(x != y, UGT(dep2, verified))),
        133,
        history,
    )

    def recomputations(c):
        e = c.dep("support_RevisionQueryEngine_Evaluate")
        stale = Or(e(185, verified), e(190, changed, verified, u=True), e(190, dep2, verified, u=True))
        increment = int(e.text(211).endswith("++"))
        new_count = If(Or(e(179, verified, now), e(196, stale)), count, count + increment)
        return If(c(128, True), new_count, bv(0))

    prove(
        "recompute_count",
        "Revision",
        "a noncyclic query with an unchanged prefix runs once iff the next dependency is newer",
        recomputations,
        If(ULE(dep2, verified), count, count + 1),
        128,
        And(history, count > 0, count < 100000),
    )

    def graph(c):
        exists = And(Not(c(259, local)), Not(c(263, hashed)))
        # A repeated edge appends an import witness without losing the old one.
        return If(exists, n + 1, bv(1))

    n = BitVec("previousImports", 64)
    prove(
        "dependency_growth",
        "Revision",
        "adding a second import of a package preserves prior edge witnesses",
        graph,
        n + 1,
        263,
        And(local, hashed, n >= 1, n < 100000),
    )


def additional_rules():
    tag = BitVec("literalKind", 8)

    def number(c):
        names = ["INTEGER", "RUNE_BYTE", "FLOAT"]
        require(
            all("GetPrimitiveTy(lce.GetNumLitTypeKind())" in c.text(i) for i in (333, 334, 335)),
            "numeric typing dispatch",
        )
        kinds = [names.index(k) for k in re.findall(r"LitConstKind\.(\w+)", c.text(346))]
        return c(346, tag, kinds[0], tag, kinds[1], tag, kinds[2])

    prove(
        "numeric_range_dispatch",
        "2:128",
        "integer, byte rune and float literals all reach range checking after synthesis",
        number,
        ULT(tag, 3),
        (346, "RUNE_BYTE", "INTEGER"),
    )
    ellipsis, catchall, known = Bools("ellipsis catchall knownConstructorsCovered")

    def open_enum(c):
        extra = c.dep("support_UsefulnessChecker_SplitWildcard")(767, And(c(1834, True), c(1835, ellipsis)))
        return And(Or(known, catchall), Implies(extra, catchall))

    prove(
        "nonexhaustive_enum",
        "2:1520",
        "listing all known constructors cannot close an enum with an ellipsis",
        open_enum,
        Or(catchall, And(known, Not(ellipsis))),
        1835,
    )
    valid, core = Bools("valid core")
    depth = BitVec("depth", 64)

    def peel(c):
        cond = c(933, valid, core, bv(1))
        return If(cond, depth - 1, depth)

    prove(
        "option_descent",
        "2:1616",
        "each valid Option peel reduces depth and stops at a non-Option",
        peel,
        If(And(valid, depth > 0), depth - 1, depth),
        933,
        And(depth >= 0, core == (depth > 0)),
    )
    literal, quoted = Bools("tokenPart nestedQuote")
    prove(
        "quote_interpolation",
        "14:231",
        "only interpolated expressions require the toTokens conversion",
        lambda c: If(c(195, literal), False, If(c(198, quoted), False, c(204))),
        Not(Or(literal, quoted)),
        198,
        Not(And(literal, quoted)),
    )
    x, y, t = BitVecs("leftTokens rightTokens thirdTokens", 16)

    def concat(c):
        args = {"next": y, "existing": x}
        require(c.text(184) == "let concatAccess = CreateMemberAccess(base, CONCAT)", "concat receiver")
        return z.Concat(x, args[c.grab(188, r"CreateFuncArg\((\w+)\)")])

    prove(
        "quote_concatenation",
        "14:221",
        "appending an interpolation preserves the prefix and adds the new tokens in order",
        concat,
        z.Concat(x, y),
        (188, "next", "existing"),
    )

    def quote(c):
        def merge(left, right):
            names = c.grab(217, r"ConcatQuoteTokens\((.*)\)").split(", ")
            return z.Concat(*[dict(existing=left, tokensExpr=right)[s] for s in names])

        return merge(merge(x, y), t)

    prove(
        "quote_sequence",
        "14:221",
        "three nonempty quote parts retain source order across repeated append operations",
        quote,
        z.Concat(x, z.Concat(y, t)),
        (217, "existing, tokensExpr", "tokensExpr, existing"),
    )

    def position(c):
        fields = dict(fileID=x, line=y, column=t)
        return [fields[c.grab(i, r"begin\.(\w+)")] for i in (106, 107, 108)]

    prove(
        "quote_provenance",
        "14:231",
        "interpolated Token constructors preserve file, line and column as separate source coordinates",
        position,
        [x, y, t],
        (108, "column", "line"),
    )

    # Sorted declarations A < B and incoming declaration C. Stable integer keys
    # model CompNodeByPos with unique keys for unique declarations.
    def add(c):
        last_hit = c(576, y, t)
        appended = c(579, ULT(y, t))
        first_hit = c(588, x, t)
        return If(last_hit, bv(2), If(appended, bv(3), If(first_hit, bv(2), bv(3))))

    prove(
        "reexport_idempotence",
        "11:917",
        "a second path to the same declaration does not add a duplicate candidate",
        add,
        If(And(t != x, t != y), bv(3), bv(2)),
        588,
        ULT(x, y),
    )
