"""Generic substitution, constraint checking and the monomorphization worklist."""

from harness import *

TM = "TypeManager"
MU = "MultiTypeSubstUtils"
MC = "GenericInstantiation/MonoCollector"
IP = "GenericInstantiation/InstantiationPolicy"
x, y, z, k, v, w, t, u = bv("x y z k v w t u")
a, b, c, d, e, f, g, h = bits("a b c d e f g h")
p = Site(TM, 4639)


def chase(body):
    # Two acyclic entries X -> Y -> ground Z. Reads after an absent entry stop.
    first = grab(r"let first = typeMapping.Get\(ty\) \?\? return (\w+)", body)
    step = grab(r"Get\(currentGen\)\) \{ current = (\w+)", body)

    def apply(q):
        r = If(q == x, y, If(q == y, z, {"ty": q, "first": y}[first]))
        return If(r == y, {"mapped": z, "current": r}[step], r)

    return Implies(Distinct(x, y, z), And(apply(apply(t)) == apply(t), apply(x) == z, apply(z) == z))


p.block(
    "subst_normal_form",
    "acyclic two-hop substitution reaches an idempotent ground form",
    ("current = mapped", "current = current"),
    chase,
)
p.check(
    "subst_ground_fastpath",
    "a concrete outer kind cannot bypass nested free variables",
    "first.IsGeneric",
    ("&&", "||"),
    lambda stop: Implies(And(b, Not(a)), If(stop(a, b), x, y) == y),
)
p.check(
    "subst_cycle_cut",
    "a repeated generic halts before a duplicate visit",
    "containsGeneric",
    ("containsGeneric", "!containsGeneric"),
    lambda stop: Implies(Distinct(x, y), And(stop(member(x, [x, y])), Not(stop(member(y, [x]))))),
)
p = Site(TM, 1595)


def composition(s):
    first, second = grab(
        r"afterU2I = GetInstantiatedTy\((\w+), u2i\) return GetBestInstantiatedTy\((\w+), maps.inst", s
    )

    def apply(q):
        env = {"declaredTy": q}
        env["afterU2I"] = If(env[first] == x, y, env[first])
        return If(env[second] == y, z, env[second])

    return Implies(Distinct(x, y, z), apply(t) == If(Or(t == x, t == y), z, t))


p.block(
    "subst_pack_composition",
    "singleton instantiation after renaming equals the fused substitution",
    ("Ty(afterU2I,", "Ty(declaredTy,"),
    composition,
)
p = Site(TM, 1461)
p.check(
    "subst_dispatch",
    "only a valid open type with a nonempty map can be rebuilt",
    "typeMapping.IsEmpty()",
    ("||", "&&"),
    lambda skip: If(skip(a, b, c), x, y) == If(And(b, c, Not(a)), y, x),
)


def signature(s):
    params, ret = grab(
        r"params = instantiateArgs\(funcTy.(\w+), typeMapping\) let ret = GetInstantiatedTy\(funcTy\.([\w\[\]]+), typeMapping\)",
        s,
    )
    env = {"paramTys": x, "retTy": y, "paramTys[0]": x}
    mapped = lambda q: If(q == k, v, q)
    # A replacement by a fresh ground value removes exactly the substituted
    # free variable, without changing any other free-variable membership.
    out = [mapped(env[params]), mapped(env[ret])]
    return Implies(And(k != v, t != v), member(t, out) == And(t != k, member(t, [x, y])))


p.block(
    "subst_function_product",
    "unary function rewriting removes exactly the replaced variable from the free-variable set",
    ("funcTy.retTy", "funcTy.paramTys[0]"),
    signature,
)
p = Site(TM, 1439)
p.check(
    "subst_depth_fallback",
    "the unchecked prefix has at most eight descents before visited-set fallback",
    "depth >=",
    (">=", ">"),
    lambda stop: Implies(And(x >= 0, Not(stop(x))), And(x + 1 <= 8, x + 1 > x)),
)
p = Site(MU, 246)
p.check(
    "mapping_shape",
    "nested bindings require both nominal identity and kind agreement",
    "srcTy.kind",
    ("||", "&&"),
    lambda skip: If(skip(x, y, k == v), w, t) == If(Or(x != y, k != v), w, t),
)
p.check(
    "mapping_zip_total",
    "nonnegative accepted lengths give identical valid index sets",
    "srcArgs.size",
    ("!=", "<"),
    lambda skip: Implies(And(x >= 0, y >= 0, k >= 0, Not(skip(x, y))), (k < x) == (k < y)),
)
p = Site(MU, 430)
p.check(
    "mapping_nonself",
    "non-reflexive alternative dominates a self mapping in either iteration order",
    "SameTy",
    ("!", ""),
    lambda choose: Implies(x != y, And(If(choose(x == x), x, y) == y, If(choose(y == x), y, x) == y)),
)
p = Site(MU, 530)
p.check(
    "inverse_first_preimage",
    "colliding generic targets retain the first preimage",
    "inversed.Contains",
    ("!", ""),
    lambda put: And(
        Implies(y == z, If(put(y == z), v, k) == k), Implies(y != z, If(put(y == z), v, k) == v)
    ),
)
p = Site(MU, 574)
p.check(
    "occurs_proper",
    "a direct identity is benign but a proper self occurrence is cyclic",
    "SameTy",
    ("&&", "||"),
    lambda bad: Implies(Implies(x == y, a), And(Not(bad(True, True)), bad(x == y, a) == And(x != y, a))),
)
p = Site(TM, 4940)
p.check(
    "constraint_concrete_strengthening",
    "satisfaction of a stronger concrete bound entails the weaker one",
    "isNotGeneric &&",
    ("&& typeNotMatch", "&& !typeNotMatch"),
    lambda reject: Implies(
        And(sub(y, z), Not(reject(True, Not(sub(x, y))))), Not(reject(True, Not(sub(x, z))))
    ),
)
p.check(
    "constraint_assumption_growth",
    "adding a sufficient assumption preserves acceptance and discharges mismatch",
    "!satisfyConstraint",
    ("!satisfyConstraint", "satisfyConstraint"),
    lambda reject: And(
        Implies(Not(reject(a, b)), Not(reject(Or(a, c), b))), Implies(c, Not(reject(Or(a, c), b)))
    ),
)
p = Site("TypeCheckGeneric", 372)
p.check(
    "constraint_bound_intersection",
    "multiple upper bounds intersect, excluding reflexive C bounds",
    "SameTy",
    ("||", "&&"),
    lambda reject: (
        And(Not(reject(x == y, a, sub(x, y))), Not(reject(x == z, a, sub(x, z))))
        == And(sub(x, y & z), Not(And(a, Or(x == y, x == z))))
    ),
)
p = Site(TM, 351)


def pack(s):
    shifts = [int(q) for q in re.findall(r"<< (\d+)", s)]
    l, r, i, j = bv("l r i j", 32)

    def pair(left, right, n):
        return (ZeroExt(32, left) << n) | ZeroExt(32, right)

    return And(*[(pair(l, r, n) == pair(i, j, n)) == And(l == i, r == j) for n in shifts])


p.block(
    "subtype_id_pair",
    "ordered 32-bit type and argument pairs pack injectively",
    ("<< 32", "<< 31"),
    pack,
)


def flag_pack(s):
    masks = [int(n) for n in re.findall(r"\{ (\d+)u8 \} else", s)]

    def encode(*xs):
        return functools.reduce(
            operator.or_,
            [If(q, BitVecVal(m, 8), BitVecVal(0, 8)) for q, m in zip(xs, masks, strict=True)],
        )

    return (encode(a, b, c) == encode(d, e, f)) == same([a, b, c], [d, e, f])


p.block(
    "subtype_flag_partition",
    "boxing, option and ArkTS settings identify eight disjoint cache variants",
    ("4u8", "2u8"),
    flag_pack,
)

# Read the actual ordered-key equality, even under a hash collision. All
# sites remain in sema. The independent AST reads are part of the proof.
key = Site("%TypeSubst", 161)
key_guard = expr(key.guard("hash !="))
pair_guard = expr(key.guard("KeyAt(i)"))
Site("%MonoItem", 11).get("SubstitutionCacheKey(decl.objectId, subst, snapshot: snapshot)")


def keyeq(owner1, owner2, k1, k2, v1, v2):
    return And(Not(key_guard(x, x, owner1, owner2, a, a)), Not(pair_guard(k1, k2, v1 == v2)))


p = Site(MC, 420)


def local_key(s):
    owner = grab(r"let key = MonoKey\(([^,]+), bindings\)", s)
    left, right = (y, z) if owner == "fn" else (t, t)
    return keyeq(left, right, k, v, w, u) == And(y == z, k == v, w == u)


p.block(
    "mono_local_key_injective",
    "one-binding local keys separate sibling functions and substitutions even on equal hashes",
    ("key = MonoKey(fn,", "key = MonoKey(fn.outerDecl.getOrThrow(),"),
    local_key,
)
p.test(
    "mono_ordinal_fresh",
    "within a scope the next same-name miss receives a strictly larger ordinal",
    "ordinal + 1",
    ("+", "-"),
    lambda inc: Implies(And(x >= 0, x < 2**63 - 1), And(inc(x) > x, inc(x) - x == 1)),
)
p = Site(MC, 407)
p.check(
    "mono_lexical_projection",
    "captured bindings are the intersection of generic parameters and active keys",
    "active.Get",
    ("&&", "||"),
    lambda copy: If(copy(a, b), k, v) == If(Not(a), v, If(b, k, v)),
)
p = Site(MC, 329)
p.check(
    "mono_admission",
    "a fresh catalog entry requires a substitution and a nominal or function declaration",
    "subst.IsEmpty",
    ("&&", "||"),
    lambda skip: Not(skip(a, b, c)) == And(Not(a), Or(b, c)),
)
p.check(
    "mono_closed_only",
    "invalid or unresolved concrete types cannot enter the catalog",
    "Ty.IsTyCorrect",
    ("||", "&&"),
    lambda skip: Implies(Not(skip(a, b)), And(a, Not(b))),
)


def depth(s):
    reject = expr(next(q for q in guards(s) if q.startswith("count ")))
    inc = expr(grab(r"activeDeclCount\[decl.objectId\] = (.*?) steps.add", s))
    return Implies(And(x >= 0, Not(reject(x))), And(128 - inc(x) >= 0, 128 - inc(x) < 128 - x))


p.block(
    "mono_recursion_rank",
    "128 minus active count is nonnegative and decreases on every fresh recursive entry",
    ("count >=", "count >"),
    depth,
)


def publish(s):
    Site("%MonoItem", 129).get("byKey.get(MonoKey(decl, subst, snapshot: false))")
    Site("%MonoItem", 141).get("byKey[key] = item")
    # Fresh insertion, then a lookup. Equality is evaluated at an arbitrary
    # ordered entry. The induction hypothesis covers all preceding entries.
    visible = BoolVal(False)
    for event in re.findall(r"catalog.Add\(item\)|PushWalk\(decl, ctx, Some\(item\)\)", s):
        if event.startswith("catalog"):
            visible = True
        else:
            return And(visible, b, keyeq(y, z, k, v, w, u)) == And(b, y == z, k == v, w == u)
    raise ValueError("no recursive call")


p.block(
    "mono_recursive_publication",
    "after publication a lookup finds exactly the owner and substitution just registered",
    ("catalog.Add(item)", ""),
    publish,
)
p = Site(MC, 257)
p.test(
    "mono_leave_balance",
    "a Leave after registration restores the old active multiplicity",
    "activeDeclCount[decl.objectId] - 1",
    ("-", "+"),
    lambda dec: Implies(And(x >= 0, x < 128), And(dec(x + 1) == x, (dec(x + 1) == 0) == (x == 0))),
)
p = Site(MC, 245)
p.check(
    "worklist_reverse_rank",
    "swapping endpoints shrinks the remaining work interval without crossing its prefix",
    "left <",
    ("<", "<="),
    lambda loop: Implies(
        And(x >= 0, y < 2**63 - 1, loop(x, y)), And(x + 1 <= y, y - 1 >= x, (y - 1) - (x + 1) < y - x)
    ),
)
p = Site(MC, 599)
p.check(
    "layout_high_water",
    "two discoveries retain the maximum observed extension count",
    "previous >=",
    (">=", "<="),
    lambda skip: (
        If(skip(If(skip(x, y), x, y), z), If(skip(x, y), x, y), z)
        == If(And(x >= y, x >= z), x, If(y >= z, y, z))
    ),
)
p = Site(MC, 377)
p.check(
    "mono_complete_mapping",
    "an existing parameter list requires a total mapping",
    "params.typeParameters.size",
    ("!=", "<"),
    lambda skip: Implies(And(a, x >= 0, y >= 0, Not(skip(a, x, y))), x == y),
)
p = Site(MC, 290)
p.check(
    "mono_normalize_partition",
    "only composites containing generics need normalization",
    "ty.HasGeneric",
    ("||", "&&"),
    lambda skip: If(skip(a, b), t, u) == If(And(a, Not(b)), u, t),
)
p = Site(MC, 304)
p.test(
    "mono_signature_rebuild",
    "calling convention or return changes force function rebuilding",
    "fn.isClosureTy || fn.noCast || !refEq(ret, fn.retTy)",
    ("||", "&&"),
    lambda change: Not(change(a, b, x == y)) == And(Not(a), Not(b), x == y),
)
p = Site(IP, 67)


def memo(s, mode):
    masks = [int(m) for m in re.findall(r"\{ (\d+)u8 \}", s)]
    C, D, V, W = [BitVecVal(m, 8) for m in masks]
    old = BitVec("old", 8)
    yes, no = map(expr, grab(r"next = if \(result\) \{ (.*?) \} else \{ (.*?) \}", s))

    def write(bits, q, value):
        mark, val = If(q, C, D), If(q, V, W)
        return If(value, yes(bits, mark, val), no(bits, mark, val))

    if mode == "read":
        read = expr(grab(r"return (\(bits & valueBit\) != 0u8)", s))
        result = write(old, a, b)
        return And(result & If(a, C, D) != 0, read(result, If(a, V, W)) == b)
    if mode == "frame":
        return write(write(old, a, b), Not(a), c) == write(write(old, Not(a), c), a, b)
    return write(write(old, a, c), a, b) == write(old, a, b)


p.block(
    "memo_read_after_write",
    "cached eager and lazy results round trip even over stale bits",
    ("(!valueBit)", "valueBit"),
    lambda s: memo(s, "read"),
)
p.block(
    "memo_disjoint_updates",
    "eager and deferred writes commute",
    ("8u8", "2u8"),
    lambda s: memo(s, "frame"),
)
p.block(
    "memo_overwrite",
    "second write absorbs an earlier result for the same mode",
    ("else { (prev | computedBit) & (!valueBit) }", "else { (prev | computedBit) | (!valueBit) }"),
    lambda s: memo(s, "overwrite"),
)
p = Site(IP, 86)
p.check(
    "mono_optimization_gate",
    "freestanding policy and O2 promotion never force imported nominals through the local gate",
    "!decl.TestAttr(Attribute.IMPORTED)",
    ("&&", "||"),
    lambda force: force(a, x, y, b) == And(Not(b), Or(a, x >= y)),
)
p = Site(IP, 53)
p.check(
    "mono_defer_local",
    "deferred membership requires an imported frozen callable outside local mode",
    "enableLocalMode",
    ("||", "&&"),
    lambda exclude: Not(exclude(a, b, c, d)) == And(Not(a), b, c, d),
)

# Cross-symbol refinements. Check both guards at the boundary between
# declaration validation and installation of concrete receiver types.
p = Site(TM, 2300)
p.check(
    "extend_receiver_recheck",
    "a rebuilt specialization must agree with each actual receiver argument",
    "!SameTy(instantiatedParam",
    ("!", ""),
    lambda reject: Implies(And(Not(reject(x == y)), Not(reject(v == w))), Concat(x, v) == Concat(y, w)),
)
p = Site(TM, 1392)
p.check(
    "subst_candidate_elimination",
    "self removal never empties a nonempty result and eliminates a dominated identity",
    "res.values.size",
    (">", ">="),
    lambda drop: And(
        Not(drop(BitVecVal(1, 64))), Implies(And(x > 1, y > 0, y < x), And(drop(x), x - 1 >= y))
    ),
)
p = Site(MU, 201)


def cartesian(s):
    step = expr(next(q for q in guards(s) if "tyIdx" in q))
    # An arbitrary result prefix and two distinct alternatives per key.
    # Unroll first two layers and project the resulting set back onto a pair.
    choices = [[x, y], [k, v]]
    result = [([], BoolVal(True))]
    for layer in choices:
        result = [
            (xs + [item], And(ok, step(BitVecVal(idx, 64), BitVecVal(len(layer), 64))))
            for xs, ok in result
            for idx, item in enumerate(layer)
        ]
    present = Or(*[And(ok, same(xs, [t, u])) for xs, ok in result])
    return Implies(And(x != y, k != v), present == And(member(t, choices[0]), member(u, choices[1])))


p.block(
    "substitution_cartesian_product",
    "two branching substitutions yield the complete product without correlated choices",
    ("tyIdx < tys.size", "tyIdx < tys.size - 1"),
    cartesian,
)
p = Site(MC, 680)
p.check(
    "mono_virtual_dispatch",
    "only a concrete receiver with a virtual callable schedules override resolution",
    "IsVirtualMember",
    ("&&", "||"),
    lambda schedule: Implies(schedule(a, b, c, d, e), And(a, b, Not(c), d, e)),
)
p = Site(MC, 734)
p.check(
    "mono_default_uniqueness",
    "default collection rejects an absent or ambiguous promotion before selecting slot zero",
    "promoted.values.size",
    ("!=", "<"),
    lambda skip: Implies(And(x >= 0, Not(skip(x)), y >= 0, y < x), And(x == 1, y == 0)),
)
p = Site(MC, 723)
p.check(
    "mono_receiver_concreteness",
    "neither an interface nor an unresolved receiver can close default dispatch",
    "ty.IsInterface",
    ("||", "&&"),
    lambda skip: Implies(Not(skip(a, b, c)), And(a, Not(b), Not(c))),
)
p = Site(MC, 116)
p.check(
    "mono_owner_locality",
    "prefix rebasing requires a non-generic extension method on a foreign generic owner",
    "base.fullPackageName",
    ("&&", "||"),
    lambda rebase: Implies(rebase(a, b, c, d, e, f, x, y), And(a, b, c, d, e, f, x != y)),
)
p = Site(TM, 4236)
p.test(
    "varray_substitution_invariance",
    "fixed-array subtyping preserves length and canonical element identity",
    grab(r"return (leftArray.size .*?) \}", p.body),
    ("&&", "||"),
    lambda subtype: Implies(
        subtype(x, y, a, b, k == v), And(Not(a), Not(b), Concat(x, k) == Concat(y, v))
    ),
)

# Arbitrary single-entry maps acting on a free type variable. This is a
# one-step lookup, distinguished from recursive chasing in subst_normal_form.
p = Site(MU, 444)


def commute(s):
    hit, miss = grab(r"\{ return (\w+) \} return (\w+)", s)

    def apply(q, key, val):
        bindings = {"ty": val, "tyVar": q}
        return If(q == key, bindings[hit], bindings[miss])

    ab = apply(apply(t, x, y), k, v)
    ba = apply(apply(t, k, v), x, y)
    return Implies(And(x != k, y != k, v != x), And(ab == ba, ab == If(t == x, y, If(t == k, v, t))))


p.block(
    "subst_independent_commutation",
    "noninterfering singleton mappings commute and agree with the union",
    ("return ty }", "return tyVar }"),
    commute,
)

# A mismatch in any ordered binding is a separating witness. At a fixed
# arbitrary index, equality must reject independently of every other entry.
p = Site(MC, 329)


def catalog_key(s):
    used = grab(r"catalog.Find\(([^,]+), subst\)", s)
    sizes = expr(key.guard("entries.size !="))
    key.get("for (i in 0..leftSubst.entries.size)")
    n, m, i = bv("leftSize rightSize index")
    owner = y if used == "decl" else t
    test = And(
        Not(key_guard(x, x, owner, z, a, a)),
        Not(sizes(n, m)),
        Implies(i < n, Not(pair_guard(k, v, w == u))),
    )
    valid = And(n > 0, m > 0, i >= 0)
    difference = Or(n != m, y != z, And(i < n, Or(k != v, w != u)))
    return Implies(And(valid, difference), Not(test))


p.block(
    "mono_catalog_entry_separation",
    "equal hashes cannot hide a different owner, arity or any differing ordered binding",
    ("catalog.Find(decl, subst)", "catalog.Find(decl.outerDecl.getOrThrow(), subst)"),
    catalog_key,
)
