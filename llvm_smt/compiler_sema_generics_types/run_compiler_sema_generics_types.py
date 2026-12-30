#!/usr/bin/env python3
"""Bounded model checker for the cjcj sema type system (subtyping, override, substitution, bounds).

Every rule below is a hand transcription of cjcj source at the lines listed in CITES. All checks
are exhaustive over the finite universes in this file; nothing here runs the compiler, so a PASS is
a statement about the transcribed rules within those bounds.

  python3 run_compiler_sema_generics_types.py               # model checks, no source tree needed
  python3 run_compiler_sema_generics_types.py --cjcj DIR    # also check each cited line

Exit 0: all invariants hold, every mutant is killed by its named witness, every finding fence still
reproduces. A fence that stops reproducing prints [FENCE-STALE] and does not fail the run.
"""
import argparse
import itertools
import sys
import time
from pathlib import Path

SEMA = "packages/sema/src/"
# (rule, file, line, literal text on that line)
CITES = [
    ("subtype", SEMA + "TypeManager.cj", 2042, "public func IsSubtype("),
    ("subtype dispatch", SEMA + "TypeManager.cj", 2100, "func ComputeSubtype("),
    ("function", SEMA + "TypeManager.cj", 2136, "func IsFuncSubtype("),
    ("function parameters", SEMA + "TypeManager.cj", 2151, "func IsFuncParametersSubtype("),
    ("tuple", SEMA + "TypeManager.cj", 2167, "func IsTupleSubtype("),
    ("mutual equality", SEMA + "TypeManager.cj", 2186, "func IsTyEqual("),
    ("parameter identity", SEMA + "TypeManager.cj", 2237, "public func IsFuncParameterTypesIdentical(t1: FuncTy"),
    ("compatibility", SEMA + "TypeManager.cj", 2266, "public func CheckTypeCompatibility("),
    ("override", SEMA + "TypeManager.cj", 3145, "private func IsOverrideOrShadow(src: FuncDecl"),
    ("generic", SEMA + "TypeManager.cj", 3953, "private func isGenericSubtype("),
    ("generic Any", SEMA + "TypeManager.cj", 3956, "if (root.IsAny() && !implicitBoxed) {"),
    ("bound legality", SEMA + "TypeManager.cj", 3970, "if (!genTy.isUpperBoundLegal) { return false }"),
    ("class-like", SEMA + "TypeManager.cj", 4035, "func isClassLikeSubtype("),
    ("class args", SEMA + "TypeManager.cj", 4062, "func isClassTyEqual("),
    ("enum args", SEMA + "TypeManager.cj", 4108, "private func isEnumCompatibleForSubtype("),
    ("struct/enum/option", SEMA + "TypeManager.cj", 4124, "private func isStructOrEnumSubtype("),
    ("array", SEMA + "TypeManager.cj", 4155, "func isArraySubtype("),
    ("primitive", SEMA + "TypeManager.cj", 4185, "func isPrimitiveSubtype("),
    ("generic identity", SEMA + "TypeManager.cj", 4210, "private func checkGenericType("),
    ("substitution", SEMA + "TypeManager.cj", 4567, "private func getInstantiatedGenericTy("),
    ("option level", SEMA + "TypeCheckUtil.cj", 905, "func CountOptionNestedLevel("),
    ("cyclic mapping", SEMA + "MultiTypeSubstUtils.cj", 574, "public func HaveCyclicSubstitution("),
    ("bound cycle", SEMA + "Assumption.cj", 102, "ValidRecursiveConstraintCheck("),
    ("bound loosening", SEMA + "InheritanceChecker/GenericInheritanceChecker.cj", 101, "CheckGenericTypeBoundsMapped("),
    ("member merge", SEMA + "InheritanceChecker/StructInheritanceChecker.cj", 1248, "func UpdateInheritedMemberIfNeeded("),
    ("two defaults", SEMA + "InheritanceChecker/StructInheritanceChecker.cj", 1276, "(parentDefault && childDefault)"),
    ("replace parent", SEMA + "InheritanceChecker/StructInheritanceChecker.cj", 1282, "var replaceParent = "),
    ("return compatibility", SEMA + "InheritanceChecker/StructInheritanceChecker.cj", 1449, "func AreReturnTypesCompatible("),
    ("generic return guard", SEMA + "InheritanceChecker/StructInheritanceChecker.cj", 1464, "func CheckReturnOverrideByGeneric("),
    ("visibility", SEMA + "InheritanceChecker/StructInheritanceChecker.cj", 2171, "func CheckAccessVisibility("),
    ("sealed", SEMA + "TypeCheckClassLike.cj", 120, "func TypeCheckClassLikeCheckSealedInheritance("),
    ("superclass", SEMA + "TypeCheckClassLike.cj", 250, "sema_non_inheritable_super_class"),
    ("smallest", SEMA + "JoinAndMeet.cj", 118, "func FindSmallestTy("),
    ("constraints", SEMA + "LocalTypeArgumentSynthesis.cj", 776, "func UnifyTyVarCollectConstraints("),
    ("solution", SEMA + "LocalTypeArgumentSynthesis.cj", 1132, "func FindSolution("),
    ("mono register", SEMA + "GenericInstantiation/MonoCollector.cj", 329, "func Register("),
    ("mono limit", SEMA + "GenericInstantiation/MonoCollector.cj", 337, "if (count >= 128) {"),
    ("mode order", "packages/ast/src/ASTModalInfo.cj", 17, "func IsSubMode("),
]

# ---------------------------------------------------------------- types
NOTHING, ANY = ("nothing",), ("ifc", "Any", ())


def prim(n): return ("prim", n)
def ideal(n): return ("ideal", n)
def cls(n, *a): return ("cls", n, a)
def ifc(n, *a): return ("ifc", n, a)
def struct(n, *a): return ("struct", n, a)
def enum(n, *a): return ("enum", n, a)
def refenum(n, *a): return ("refenum", n, a)
def opt(t): return enum("Option", t)
def tup(*a): return ("tup", a)
def fn(ps, r, is_c=False, nocast=False): return ("fn", tuple(ps), r, is_c, nocast)
def arr(t): return ("arr", t)
def gen(n): return ("gen", n)
def inter(*a): return ("inter", a)


INT, I32, F64 = prim("Int64"), prim("Int32"), prim("Float64")
OBJ, BASE, DER, OTHER, PI = cls("Object"), cls("Base"), cls("Derived"), cls("Other"), cls("PI")
I, J, K = ifc("I"), ifc("J"), ifc("K")
S, S2 = struct("S"), struct("S2")
T, U, V = gen("T"), gen("U"), gen("V")
QUEST = ("quest",)

# declared supertypes; struct/enum/primitive entries are interface implementations or extensions
SUPERS = {
    "Object": lambda a: [], "Base": lambda a: [OBJ], "Derived": lambda a: [BASE, J],
    "Other": lambda a: [OBJ, I], "Box": lambda a: [OBJ], "PI": lambda a: [OBJ, ifc("P", INT)],
    "Node": lambda a: [ifc("Cmp", *a)], "Cmp": lambda a: [], "P": lambda a: [], "Any": lambda a: [],
    "I": lambda a: [], "J": lambda a: [I], "K": lambda a: [], "S": lambda a: [I], "S2": lambda a: [],
    "Option": lambda a: [], "E": lambda a: [], "Int64": lambda a: [K],
}


def show(t):
    k = t[0]
    if k in ("nothing", "quest"): return k.capitalize()
    if k in ("prim", "gen"): return t[1]
    if k == "ideal": return "Ideal" + t[1]
    if k in ("cls", "ifc", "struct", "enum", "refenum"):
        return ("ref " if k == "refenum" else "") + t[1] + ("<" + ",".join(map(show, t[2])) + ">" if t[2] else "")
    if k == "tup": return "(" + ",".join(map(show, t[1])) + ")"
    if k == "fn": return ("C" if t[3] else "") + "(" + ",".join(map(show, t[1])) + ")->" + show(t[2])
    if k == "arr": return "Array<" + show(t[1]) + ">"
    return "&".join(map(show, t[1]))


def kids(t):
    k = t[0]
    if k in ("cls", "ifc", "struct", "enum", "refenum"): return t[2]
    if k in ("tup", "inter"): return t[1]
    if k == "fn": return t[1] + (t[2],)
    if k == "arr": return (t[1],)
    return ()


def rebuild(t, ks):
    k = t[0]
    if k in ("cls", "ifc", "struct", "enum", "refenum"): return (k, t[1], tuple(ks))
    if k in ("tup", "inter"): return (k, tuple(ks))
    if k == "fn": return (k, tuple(ks[:-1]), ks[-1], t[3], t[4])
    if k == "arr": return (k, ks[0])
    return t


def contains(t, v): return t == v or any(contains(c, v) for c in kids(t))
def has_gen(t): return t[0] == "gen" or any(has_gen(c) for c in kids(t))
def opt_level(t): return 1 + opt_level(t[2][0]) if t[0] == "enum" and t[1] == "Option" else 0


def layout(t):
    """Runtime layout, defined independently of the subtype rules. None is a wildcard."""
    k = t[0]
    if k in ("nothing", "ideal"): return None
    if k in ("cls", "ifc"): return "ref"
    if k == "tup": return ("tup",) + tuple(layout(c) for c in t[1])
    if k == "fn": return ("fn", t[3]) + tuple(layout(c) for c in kids(t))
    return t


def same_layout(a, b):
    if a is None or b is None: return True
    if isinstance(a, tuple) and isinstance(b, tuple) and a and b and a[0] == b[0] and a[0] in ("tup", "fn"):
        return len(a) == len(b) and all(same_layout(x, y) for x, y in zip(a[1:], b[1:]))
    return a == b


# ---------------------------------------------------------------- transcribed rules
class Sema:
    """The source rules. `mut` names guards that are switched off (or altered) for a negative control."""

    def __init__(self, *mut, bounds=None):
        self.mut, self.bounds, self.memo = set(mut), bounds or {}, {}

    def m(self, name): return name in self.mut

    # TypeManager.IsSubtype / ComputeSubtype
    def sub(self, a, b, boxed=False, ob=True):
        key = (a, b, boxed, ob)
        if key not in self.memo:
            self.memo[key] = False              # provisional entry, as in subtypeIdCache
            self.memo[key] = self._sub(a, b, boxed, ob)
        return self.memo[key]

    def _sub(self, a, b, boxed, ob):
        if a == b or QUEST in (a, b) or a == NOTHING: return True
        if b == ANY and (boxed or a[0] in ("cls", "ifc") or self.m("any_top_strict")): return True
        if b == NOTHING: return self.m("nothing_root")
        return (self._generic(a, b, boxed, ob) or self._classlike(a, b) or self._value(a, b, boxed, ob)
                or self._func(a, b) or self._tuple(a, b) or self._array(a, b) or self._prim(a, b)
                or (boxed and a[0] != "gen" and b[0] == "ifc" and b in self.supers(a)))

    def _generic(self, a, b, boxed, ob):
        if a[0] == "gen":
            ubs = self.bounds.get(a, ())
            if b == ANY and not boxed: return any(u[0] == "cls" for u in ubs)
            if b in ubs or any(self.sub(u, b, boxed, ob) for u in ubs): return True
        if a[0] == "inter" and any(self.sub(x, b, boxed, ob) for x in a[1]): return True
        return b[0] == "inter" and all(self.sub(a, x, boxed, ob) for x in b[1])

    def supers(self, t):
        if t[0] not in ("cls", "ifc", "struct", "enum", "prim"): return []
        out, todo = [], [t]
        while todo:
            x = todo.pop()
            if x not in out:
                out.append(x)
                if x[1] in SUPERS: todo += SUPERS[x[1]](x[2] if len(x) > 2 else ())
        return out

    def _classlike(self, a, b):
        if a[0] not in ("cls", "ifc") or b[0] not in ("cls", "ifc"): return False
        for s in ([a] if self.m("supers_walk") else self.supers(a)):
            if s == b: return True
            if self.m("class_args_invariant") and s[1] == b[1] and all(map(self.sub, s[2], b[2])): return True
        return False

    def _value(self, a, b, boxed, ob):
        enums = ("enum", "refenum")
        if a[0] in enums and b[0] in enums and "refenum" in (a[0], b[0]) and self.enum_compat(a, b, boxed): return True
        if self.m("enum_args_invariant") and a[0] == b[0] == "enum" and self.enum_compat(a, b, boxed): return True
        if not boxed: return False
        if a[0] in ("struct", "enum") and b[0] == "ifc" and b in self.supers(a): return True
        return ob and b[0] == "enum" and b[1] == "Option" and opt_level(a) < opt_level(b) and self.sub(a, b[2][0], boxed)

    def _func(self, a, b):
        if a[0] != "fn" or b[0] != "fn": return False
        nocast = a[4] or b[4] or self.m("func_no_inner_boxing")
        if len(a[1]) != len(b[1]) and not self.m("func_arity"): return False
        if a[3] != b[3] and not self.m("func_isC"): return False
        for p, q in zip(a[1], b[1]):
            if not (self.sub(p, q, nocast) if self.m("func_param_contra") else self.sub(q, p, nocast)): return False
        return self.sub(b[2], a[2], nocast) if self.m("func_ret_co") else self.sub(a[2], b[2], nocast)

    def _tuple(self, a, b):
        if a[0] != "tup" or b[0] != "tup": return False
        if len(a[1]) != len(b[1]) and not self.m("tuple_arity"): return False
        return all(self.sub(x, y, self.m("tuple_no_inner_boxing")) for x, y in zip(a[1], b[1]))

    def ty_equal(self, a, b): return self.sub(a, b) and self.sub(b, a)

    def _array(self, a, b):
        if a[0] != "arr" or b[0] != "arr": return False
        return self.sub(a[1], b[1]) if self.m("array_invariant") else self.ty_equal(a[1], b[1])

    def _prim(self, a, b):
        if a[0] != "ideal" or b[0] != "prim": return False
        return self.m("ideal_kind") or b[1].startswith("Int" if a[1] == "Int" else "Float")

    # TypeManager.CheckTypeCompatibility(lvalue, rvalue) and helpers
    def compat(self, l, r, boxed=False, is_gen=False):
        if l == r: return "IDENTICAL"
        if self.sub(l, r, boxed): return "SUBTYPE"
        if is_gen and self.generic_eq(l, r, boxed): return "IDENTICAL"
        if l[0] in ("enum", "refenum") and r[0] in ("enum", "refenum") and self.enum_compat(l, r, boxed): return "IDENTICAL"
        return "INCOMPATIBLE"

    def generic_eq(self, l, r, boxed):
        if l[0] == r[0] == "gen":
            x, y = self.bounds.get(l, ()), self.bounds.get(r, ())
            if not x or not y: return bool(x) == bool(y)
            return len(x) == len(y) and all(self.compat(p, q, boxed) == "IDENTICAL" for p, q in zip(x, y))
        return self.sub(r, l, boxed, False)

    def enum_compat(self, l, r, boxed):
        return l[1] == r[1] and len(l[2]) == len(r[2]) and all(
            self.compat(x, y, boxed, x[0] == "gen") != "INCOMPATIBLE" for x, y in zip(l[2], r[2]))

    # StructInheritanceChecker.CheckReturnOverrideByGeneric / AreReturnTypesCompatible
    def ret_generic_ok(self, pr, cr):
        if cr[0] != "gen" or pr == cr or self.m("override_generic_return"): return True
        return any(u[0] not in ("ifc", "gen") for u in self.bounds.get(cr, ()))

    def overrides(self, parent, child):
        (pp, pr), (cp, cr) = parent, child
        ok = ("IDENTICAL", "SUBTYPE") if self.m("override_param_identical") else ("IDENTICAL",)
        if len(pp) != len(cp) or any(self.compat(p, c) not in ok for p, c in zip(pp, cp)): return False
        if self.m("override_return_direction"): return self.sub(pr, cr)
        return self.ret_generic_ok(pr, cr) and self.sub(cr, pr, self.m("override_return_unboxed"))

    # TypeManager.getInstantiatedGenericTy / GetInstantiatedTy
    def subst(self, t, mp, fuel=40):
        if fuel == 0: raise RecursionError("substitution diverges")
        if t[0] != "gen":
            return rebuild(t, [self.subst(c, mp, fuel - 1) for c in kids(t)]) if has_gen(t) else t
        if t not in mp: return t
        cur, seen = mp[t], [t]
        while cur[0] == "gen":
            if cur in seen:
                if self.m("subst_visited"): raise RecursionError("generic chain diverges")
                return cur
            seen.append(cur)
            if cur not in mp or self.m("subst_follow_chain"): break
            cur = mp[cur]
        if cur[0] != "gen" and has_gen(cur):
            rest = mp if self.m("subst_remove_visited") else {k: v for k, v in mp.items() if k not in seen}
            if rest: return self.subst(cur, rest, fuel - 1)
        return cur

    # MultiTypeSubstUtils.HaveCyclicSubstitution
    def cyclic(self, mp):
        if self.m("cyclic_guard"): return False
        for k, v in mp.items():
            r = self.subst(v, {x: y for x, y in mp.items() if x != k})
            if r != k and contains(r, k): return True
        return False

    # JoinAndMeet.FindSmallestTy: scan for a candidate, then verify it against every element
    def smallest(self, tys):
        best = tys[0]
        for t in tys[1:]:
            if self.sub(t, best): best = t
        return best if self.m("smallest_verify") or all(self.sub(best, t) for t in tys) else None

    def join(self, tys, univ):
        ub = [u for u in univ if all(self.sub(t, u) for t in tys)]
        return self.smallest(ub) if ub else None

    # LocalTypeArgumentSynthesis: lower bounds are unified with upper bounds, then join, then meet
    def solve(self, lbs, ubs, univ):
        if not self.m("solver_cross_check") and any(not self.sub(l, u) for l in lbs for u in ubs): return None
        if lbs: return self.join(lbs, univ)
        lower = [x for x in univ if all(self.sub(x, u) for u in ubs)]
        tops = [x for x in lower if all(self.sub(y, x) for y in lower)]
        return tops[0] if tops else None


# ---------------------------------------------------------------- universes
CLASSY = [OBJ, BASE, DER, OTHER, PI, I, J, ifc("P", INT), ANY]
ATOMS = [NOTHING, INT, I32, F64, S, S2, K, cls("Box", BASE), cls("Box", DER), cls("Box", OBJ),
         opt(BASE), opt(DER), opt(INT), opt(opt(INT)), opt(ANY)] + CLASSY
PARTS = [BASE, DER, I, ANY, S, INT, NOTHING]
GROUND = (ATOMS + [ideal("Int"), ideal("Float")] + [arr(t) for t in PARTS] + [tup(t) for t in PARTS]
          + [tup(a, b) for a in PARTS[:5] for b in PARTS[:5]]
          + [fn([a], b) for a in PARTS[:5] for b in PARTS[:5]]
          + [fn([], BASE), fn([], DER), fn([BASE, BASE], BASE), fn([BASE], BASE, True), fn([DER], BASE, True),
             tup(tup(DER), S), tup(tup(BASE), S), fn([fn([DER], BASE)], BASE), fn([fn([BASE], DER)], BASE)])


# ---------------------------------------------------------------- invariants: each returns its violations
def chk_order(s):
    """Strict subtyping is a partial order on ground types and never changes runtime layout."""
    bad, up = [], {}
    for a in GROUND:
        up[a] = {b for b in GROUND if s.sub(a, b)}
        if a not in up[a]: bad.append(f"refl {show(a)}")
    for a in GROUND:
        for b in up[a]:
            if a != b and a in up[b]: bad.append(f"antisym {show(a)} = {show(b)}")
            if not same_layout(layout(a), layout(b)): bad.append(f"layout {show(a)} <: {show(b)}")
            bad += [f"trans {show(a)} <: {show(b)} <: {show(c)}" for c in up[b] - up[a]]
    return bad


def chk_rules(s):
    """Structural variance, hierarchy, ideal literals and strict-implies-boxed."""
    bad = []
    want = [(DER, BASE, 1), (DER, I, 1), (BASE, I, 0), (S, I, 0), (INT, K, 0), (S, ANY, 0), (fn([], S), ANY, 0),
            (fn([BASE], DER), fn([DER], BASE), 1), (fn([DER], BASE), fn([BASE], BASE), 0),
            (fn([BASE], BASE), fn([BASE], DER), 0), (fn([], BASE), fn([BASE], BASE), 0),
            (fn([BASE], BASE), fn([BASE], BASE, True), 0), (fn([I], BASE), fn([S], BASE), 0),
            (tup(DER, DER), tup(BASE, BASE), 1), (tup(DER), tup(BASE, BASE), 0), (tup(S), tup(I), 0),
            (arr(DER), arr(BASE), 0), (cls("Box", DER), cls("Box", BASE), 0), (opt(DER), opt(BASE), 0),
            (ideal("Int"), INT, 1), (ideal("Int"), F64, 0), (ideal("Float"), F64, 1), (NOTHING, S, 1),
            (S, NOTHING, 0)]
    for a, b, w in want:
        if s.sub(a, b) != bool(w): bad.append(f"rule {show(a)} <: {show(b)} expected {bool(w)}")
    boxed = [(S, I, 1), (INT, K, 1), (S, ANY, 1), (INT, opt(INT), 1), (INT, opt(opt(INT)), 1), (opt(INT), INT, 0),
             (tup(S), tup(I), 0), (fn([], S), fn([], I), 0)]
    for a, b, w in boxed:
        if s.sub(a, b, True) != bool(w): bad.append(f"boxed {show(a)} <: {show(b)} expected {bool(w)}")
    bad += [f"boxed-superset {show(a)} <: {show(b)}" for a in GROUND for b in GROUND if s.sub(a, b) and not s.sub(a, b, True)]
    return bad


OV = [BASE, DER, I, S, INT, ANY, tup(DER), tup(BASE), fn([], DER), fn([], BASE)]
SIGS = [((p,), r) for p in OV for r in OV]


def chk_override(s):
    """Liskov: an accepted override is a layout-preserving function subtype of its parent (no enum parameters, see F3)."""
    ref, bad = Sema(), []
    for p, c in itertools.product(SIGS, SIGS):
        if s.overrides(p, c):
            fp, fc = fn(*p), fn(*c)
            if p[0] != c[0]: bad.append(f"override-key {show(fc)} over {show(fp)}")
            if not ref.sub(fc, fp) or not same_layout(layout(fc), layout(fp)): bad.append(f"override {show(fc)} over {show(fp)}")
    # direct generic return, instantiated at a struct that satisfies the bound
    s = Sema(*s.mut, bounds={T: (I,), U: (BASE,)})
    for cr, pr, arg in [(T, I, S), (U, BASE, DER)]:
        if s.overrides(((INT,), pr), ((INT,), cr)) and not same_layout(layout(s.subst(cr, {**{cr: arg}})), layout(pr)):
            bad.append(f"override-inst ()->{show(cr)} over ()->{show(pr)} at {show(cr)}={show(arg)}")
    if not s.overrides(((INT,), BASE), ((INT,), U)): bad.append("override rejects class-bounded generic return")
    return bad


OPEN = [T, U, V, tup(T, U), cls("Box", T), fn([U], V), arr(tup(V, INT))]


def mappings(keys, vals):
    for combo in itertools.product([None] + vals, repeat=len(keys)):
        yield {k: v for k, v in zip(keys, combo) if v is not None}


def show_map(m): return "{" + ",".join(f"{show(k)}:={show(v)}" for k, v in m.items()) + "}"


def chk_subst(s):
    """Substitution terminates; it is idempotent whenever HaveCyclicSubstitution does not flag the mapping."""
    bad = []
    for mp in mappings([T, U, V], [T, U, V, INT, cls("Box", T), tup(U, V), cls("Box", V)]):
        try:
            if s.cyclic(mp): continue
            for t in OPEN:
                once = s.subst(t, mp)
                if s.subst(once, mp) != once: bad.append(f"idem {show(t)} {show_map(mp)}")
        except RecursionError as e:
            bad.append(f"diverge {show_map(mp)} {e}")
    # the three expectations of TypeInstantiationSubstitution_test.cj
    for name, mp, want in [("chain T:=U:=Int64", {T: U, U: INT}, INT), ("swap cycle", {T: U, U: T}, T),
                           ("terminal composite", {T: U, U: tup(T, V), V: INT}, tup(T, INT))]:
        try:
            if s.subst(T, mp) != want: bad.append(name)
        except RecursionError:
            bad.append(name)
    return bad


def chk_compose(s):
    """t[m1][m2] == t[m2 after m1] when m2 introduces no variable of dom(m1) and both are acyclic."""
    bad = []
    for m1 in mappings([T, U], [U, V, INT, cls("Box", V), tup(U, V)]):
        if s.cyclic(m1): continue
        for m2 in mappings([U, V], [INT, BASE, cls("Box", W), W]):
            if any(contains(v, k) for v in m2.values() for k in m1): continue
            comp = {**m2, **{k: s.subst(s.subst(k, m1), m2) for k in m1}}
            for t in OPEN:
                if s.subst(s.subst(t, m1), m2) != s.subst(t, comp): bad.append(f"compose {show(t)} {show_map(m1)} {show_map(m2)}")
    return bad


W = gen("W")
CLASS_BOUNDED = {T: (BASE,), U: (DER,)}


def chk_stable(s):
    """With class bounds, strict subtyping is preserved by every bound-respecting instantiation."""
    s, bad = Sema(*s.mut, bounds=CLASS_BOUNDED), []
    tys = [T, U, BASE, DER, I, ANY, OBJ]
    tys += [tup(t) for t in tys] + [fn([t], BASE) for t in tys] + [fn([], t) for t in tys] + [arr(t) for t in tys]
    for a, b in itertools.product(tys, tys):
        if s.sub(a, b):
            for x, y in itertools.product([BASE, DER], [DER]):
                g = {T: x, U: y}
                if not s.sub(s.subst(a, g), s.subst(b, g)): bad.append(f"stable {show(a)} <: {show(b)} {show_map(g)}")
    return bad


def bounds_legal(s, env):
    """ValidRecursiveConstraintCheck, abstracted: a generic reaching itself through bare generic bounds is illegal."""
    if s.m("bound_cycle"): return True
    for g in env:
        cur, seen = [b for b in env[g] if b[0] == "gen"], set()
        while cur:
            x = cur.pop()
            if x == g: return False
            if x not in seen:
                seen.add(x)
                cur += [b for b in env.get(x, ()) if b[0] == "gen"]
    return True


def climb(env, t, root, fuel):
    """Bound climbing without the provisional cache, so termination rests on the legality guard alone."""
    if fuel == 0: raise RecursionError
    if t == root: return True
    if t[0] == "gen": return any(climb(env, b, root, fuel - 1) for b in env.get(t, ()))
    return Sema().sub(t, root)


def chk_bounds(s):
    """Legal bound sets have a terminating, cache-independent bound climb. T <: Cmp<T> stays legal."""
    bad, choices = [], [(), (T,), (U,), (V,), (BASE,), (U, J), (V, J), (ifc("Cmp", T),)]
    for combo in itertools.product(choices, repeat=3):
        env = dict(zip((T, U, V), combo))
        if not bounds_legal(s, env): continue
        label = " ".join(f"{show(g)}<:{'&'.join(map(show, b))}" for g, b in env.items() if b)
        for g, root in itertools.product(env, (J, I)):
            try:
                if climb(env, g, root, 12) != Sema(bounds=env).sub(g, root): bad.append(f"bound-cache {label}")
            except RecursionError:
                bad.append(f"bound-loop {label}")
    if not bounds_legal(s, {T: (ifc("Cmp", T),)}): bad.append("F-bound rejected")
    return bad


def mono(s, prog, limit=24, cap=400):
    """MonoCollector.Drain/Register: LIFO worklist, catalog filled before descent, per-declaration active count."""
    # the source limit is 128; 24 keeps the same rule and a small bound
    catalog, active, work, steps = set(), {}, [("enter", "f", INT)], 0
    while work:
        steps += 1
        if steps > cap: return "diverged"
        op, f, a = work.pop()
        if op == "leave":
            active[f] -= 1
            continue
        if (f, a) in catalog: continue
        if active.get(f, 0) >= limit and not s.m("mono_limit"): return "limit"
        if not s.m("mono_catalog_first"): catalog.add((f, a))
        active[f] = active.get(f, 0) + 1
        work.append(("leave", f, a))
        work += [("enter", g, s.subst(arg, {T: a})) for g, arg in prog[f]]
    return "ok"


def chk_mono(s):
    """The worklist halts on every program; the limit fires exactly when a growing call cycle is reachable."""
    calls = [(g, a) for g in "fg" for a in (T, INT, cls("Box", T))]
    bodies = [()] + [(c,) for c in calls] + list(itertools.combinations(calls, 2))
    bad = []
    for bf, bg in itertools.product(bodies, bodies):
        prog = {"f": bf, "g": bg}
        reach = {"f"} | ({"g"} if any(c[0] == "g" for c in bf) else set())
        edges = [(x, g, a) for x in reach for g, a in prog[x] if a != INT]
        # a growing cycle: a Box edge x->g that can return to x along argument-carrying edges
        def back(g, x):
            return g == x or any(e[0] == g and e[1] == x for e in edges)
        grows = any(a != T and back(g, x) for x, g, a in edges)
        got = mono(s, prog)
        if got != ("limit" if grows else "ok"):
            bad.append("mono " + "; ".join(f"{x}->" + ",".join(f"{g}<{show(a)}>" for g, a in prog[x]) for x in "fg") + f" = {got}")
    return bad


def chk_joins(s):
    """Join results are least upper bounds; solver results satisfy every collected constraint."""
    ref, bad = Sema(), []
    for a, b in itertools.product(CLASSY, CLASSY):
        j = s.join([a, b], CLASSY)
        if j and not all(ref.sub(j, u) for u in CLASSY if ref.sub(a, u) and ref.sub(b, u)):
            bad.append(f"join {show(a)},{show(b)} = {show(j)}")
    for tys in itertools.permutations(CLASSY, 3):
        m = s.smallest(list(tys))
        if (m is None) != (not any(all(ref.sub(x, y) for y in tys) for x in tys)) or (m and not all(ref.sub(m, y) for y in tys)):
            bad.append("smallest " + ",".join(map(show, tys)))
    sets = [()] + [(x,) for x in CLASSY] + list(itertools.combinations(CLASSY, 2))
    for lbs, ubs in itertools.product(sets, sets):
        x = s.solve(lbs, ubs, CLASSY) if lbs or ubs else None
        if x and not (all(ref.sub(l, x) for l in lbs) and all(ref.sub(x, u) for u in ubs)):
            bad.append(f"solve {','.join(map(show, lbs))} <= X <= {','.join(map(show, ubs))} = {show(x)}")
    return bad


# member merging: StructInheritanceChecker.UpdateInheritedMemberIfNeeded, non-modal path, inherited interfaces
def merge(s, parent, child):
    """Members are (declaration id, is_default, must_implement). Returns the merged member."""
    conflict = parent[2] or child[2] or (parent[1] and child[1] and not s.m("merge_two_defaults"))
    replace = (not parent[1]) or child[1] or s.m("merge_keep_default")
    kept = child if replace else parent
    return (kept[0], kept[1], conflict)


def chk_merge(s):
    """A class without its own body never silently picks between two distinct defaults or loses the only one."""
    bad = []
    for flags in itertools.product([False, True], repeat=3):
        acc = (0, flags[0], False)
        for i, d in enumerate(flags[1:], 1): acc = merge(s, acc, (i, d, False))
        name = ",".join("default" if d else "abstract" for d in flags)
        if sum(flags) >= 2 and not acc[2]: bad.append(f"merge ambiguous {name}")
        if sum(flags) == 1 and (acc[2] or not acc[1]): bad.append(f"merge lost {name}")
    return bad


VIS = ("private", "internal", "protected", "public")


def chk_gates(s):
    """Declaration gates: visibility may not weaken; sealed, superclass and static tables; mode order.

    The sealed, superclass and static rows restate the source condition, so they pin the transcription only."""
    bad = []
    for p, c in itertools.product(VIS, VIS):        # CheckAccessVisibility
        weak = ((p == "public" and c != "public") or (p == "protected" and c not in ("public", "protected"))
                or (p == "internal" and c == "private")) and not s.m("visibility")
        if weak != (VIS.index(c) < VIS.index(p)): bad.append(f"vis {p}->{c}")
    for sealed, imported, child_imported in itertools.product([0, 1], repeat=3):   # sealed inheritance
        ok = not sealed or s.m("sealed") or not (imported and not child_imported)
        if ok and sealed and imported and not child_imported: bad.append("sealed imported parent, local child")
    for is_open, abstract in itertools.product([0, 1], repeat=2):                  # superclass openness
        if (is_open or abstract or s.m("superclass_open")) and not (is_open or abstract): bad.append("final superclass")
    for p_static, c_static in itertools.product([0, 1], repeat=2):                 # IsOverrideOrShadow
        if (p_static == c_static or s.m("static_match")) and p_static != c_static: bad.append(f"static {p_static}->{c_static}")
    modes = ("HALF", "A", "B")                                                     # ModalInfo.IsSubMode
    le = {(x, y) for x in modes for y in modes if x == y or (x == "HALF" if s.m("mode_order") else y == "HALF")}
    if any((x, "HALF") not in le for x in modes): bad.append("mode HALF is not top")
    if any((x, z) not in le for x, y in le for y2, z in le if y == y2): bad.append("mode order not transitive")
    return bad


# ---------------------------------------------------------------- negative controls: (mutant, check, witness)
MUTANTS = [
    ("any_top_strict", chk_order, "layout S <: Any"),
    ("nothing_root", chk_rules, "rule S <: Nothing expected False"),
    ("supers_walk", chk_rules, "rule Derived <: Base expected True"),
    ("class_args_invariant", chk_rules, "rule Box<Derived> <: Box<Base> expected False"),
    ("enum_args_invariant", chk_order, "layout Option<Derived> <: Option<Base>"),
    ("func_param_contra", chk_rules, "rule (Derived)->Base <: (Base)->Base expected False"),
    ("func_ret_co", chk_rules, "rule (Base)->Base <: (Base)->Derived expected False"),
    ("func_arity", chk_rules, "rule ()->Base <: (Base)->Base expected False"),
    ("func_isC", chk_order, "layout (Base)->Base <: C(Base)->Base"),
    ("func_no_inner_boxing", chk_order, "layout (I)->Base <: (S)->Base"),
    ("tuple_arity", chk_order, "layout (Derived) <: (Derived,Base)"),
    ("tuple_no_inner_boxing", chk_order, "layout (S) <: (I)"),
    ("array_invariant", chk_order, "layout Array<Derived> <: Array<Base>"),
    ("ideal_kind", chk_rules, "rule IdealInt <: Float64 expected False"),
    ("override_param_identical", chk_override, "override-key (Base)->Base over (Derived)->Base"),
    ("override_return_direction", chk_override, "override (Base)->Base over (Base)->Derived"),
    ("override_return_unboxed", chk_override, "override (Base)->S over (Base)->I"),
    ("override_generic_return", chk_override, "override-inst ()->T over ()->I at T=S"),
    ("subst_visited", chk_subst, "swap cycle"),
    ("subst_follow_chain", chk_subst, "chain T:=U:=Int64"),
    ("subst_remove_visited", chk_subst, "terminal composite"),
    ("cyclic_guard", chk_subst, "idem T {T:=Box<T>}"),
    ("bound_cycle", chk_bounds, "bound-loop T<:T"),
    ("mono_limit", chk_mono, "mono f->f<Box<T>>; g-> = diverged"),
    ("mono_catalog_first", chk_mono, "mono f->f<T>; g-> = limit"),
    ("smallest_verify", chk_joins, "smallest Base,"),
    ("solver_cross_check", chk_joins, "solve Base <= X <= Derived = Base"),
    ("merge_two_defaults", chk_merge, "merge ambiguous default,default,abstract"),
    ("merge_keep_default", chk_merge, "merge lost default,abstract,abstract"),
    ("visibility", chk_gates, "vis public->private"),
    ("sealed", chk_gates, "sealed imported parent, local child"),
    ("superclass_open", chk_gates, "final superclass"),
    ("static_match", chk_gates, "static 0->1"),
    ("mode_order", chk_gates, "mode HALF is not top"),
]
CHECKS = [chk_order, chk_rules, chk_override, chk_subst, chk_compose, chk_stable, chk_bounds, chk_mono, chk_joins,
          chk_merge, chk_gates]


# ---------------------------------------------------------------- finding fences (never fail the run)
def bounds_not_looser(s, child, parent):
    """GenericInheritanceChecker.CheckGenericTypeBoundsMapped on already substituted bound lists."""
    child = [c for c in child if c != ANY]
    if not child: return True
    return (all(any(s.sub(p, c) for p in parent) for c in child)
            and not any(c != p and s.sub(c, p) for p in parent for c in child))


def fences():
    s, b = Sema(), Sema(bounds={T: (I,)})
    yield ("F1", "FIND", "interface-bounded T is a strict subtype of I inside tuples and functions; false once T is a struct",
           b.sub(tup(T), tup(I)) and b.sub(fn([], T), fn([], I)) and not s.sub(tup(S), tup(I))
           and b.sub(T, I) and b.sub(I, ANY) and not b.sub(T, ANY))
    par, chi = ((INT,), tup(I, I)), ((INT,), tup(T, T))
    yield ("F2", "FIND", "override return guard rejects T over I but accepts (T,T) over (I,I); layouts differ at T=S",
           b.overrides(par, chi) and not b.overrides(((INT,), I), ((INT,), T))
           and not same_layout(layout(tup(S, S)), layout(tup(I, I))))
    yield ("F3", "FIND", "parameter 'identity' is directional for enums: Option<Derived>/Option<Base> IDENTICAL one way only",
           s.compat(opt(DER), opt(BASE)) == "IDENTICAL" and s.compat(opt(BASE), opt(DER)) == "INCOMPATIBLE"
           and s.overrides(((opt(DER),), INT), ((opt(BASE),), INT)) and not s.sub(opt(DER), opt(BASE)))
    yield ("F4", "FIND", "Option<T> and Option<U> are IDENTICAL parameter types for two distinct unbounded generics",
           s.compat(opt(T), opt(U)) == "IDENTICAL" and s.compat(T, U) == "INCOMPATIBLE")
    yield ("F5", "FIND", "RefEnum E<Derived> <: E<Base> although plain enums are invariant",
           s.sub(refenum("E", DER), enum("E", BASE)) and not s.sub(enum("E", DER), enum("E", BASE)))
    yield ("F6", "FIND", "equivalent bounds rejected: parent {Derived,Base}, child {Derived}",
           not bounds_not_looser(s, [DER], [DER, BASE]) and bounds_not_looser(s, [DER], [DER]))
    loop = {T: (U, J), U: (T,)}
    warm = Sema(bounds=loop)
    warm.sub(T, I)
    yield ("N1", "NOTE", "illegal cyclic bounds leave an order-dependent negative cache entry",
           not warm.sub(U, I) and Sema(bounds=loop).sub(U, I) and not bounds_legal(s, loop))
    yield ("N2", "NOTE", "boxed mode is a coercion, not an order: Option<Int64> <: Any <: Option<Any> does not compose",
           s.sub(opt(INT), ANY, True) and s.sub(ANY, opt(ANY), True) and not s.sub(opt(INT), opt(ANY), True))
    yield ("N3", "NOTE", "one plain default reached through two interfaces still counts as two (tests/modal_iface_diamond)",
           merge(s, (0, True, False), (0, True, False))[2])


def check_cites(root):
    bad = 0
    for rule, file, line, text in CITES:
        path = Path(root) / file
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        if not (0 < line <= len(lines) and text in lines[line - 1]):
            bad += 1
            print(f"  [FAIL] citation {rule}: {file}:{line} lacks {text!r}")
    print(f"citations: {len(CITES) - bad}/{len(CITES)} on their cited lines")
    return bad


def main():
    ap = argparse.ArgumentParser(description="cjcj sema type-system bounded verifier")
    ap.add_argument("--cjcj", metavar="DIR", help="cjcj source tree; also check the file:line citations")
    args = ap.parse_args()
    start, failed = time.time(), 0
    if args.cjcj: failed += check_cites(args.cjcj)
    for chk in CHECKS:
        bad = chk(Sema())
        failed += bool(bad)
        print(f"[{'FAIL' if bad else 'PASS'}] {chk.__name__[4:]}: {chk.__doc__.splitlines()[0]}")
        for line in bad[:5]: print(f"         {line}")
        if len(bad) > 5: print(f"         ... {len(bad)} violations")
    killed = 0
    for name, chk, witness in MUTANTS:
        hit = next((v for v in chk(Sema(name)) if v.startswith(witness)), None)
        killed += hit is not None
        print(f"  [{'KILLED' if hit else 'SURVIVED'}] {name} by {chk.__name__[4:]}: {hit or 'expected ' + witness}")
    failed += killed != len(MUTANTS)
    live = 0
    for fid, kind, text, holds in fences():
        live += holds
        print(f"[{kind if holds else 'FENCE-STALE'}] {fid} {text}")
    print(f"RESULT: {'FAIL' if failed else 'PASS'} invariants={len(CHECKS)} mutants={killed}/{len(MUTANTS)} "
          f"fences_reproduced={live} time={time.time() - start:.1f}s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
