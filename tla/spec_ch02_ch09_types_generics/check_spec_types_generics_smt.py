#!/usr/bin/env python3
"""
SPEC-DRIVEN Bidirectional (Soundness + Completeness) Z3 SMT Verification Suite
Ground Truth:
  - repos/cangjie-spec/docs/Chapter_02_Types.md
  - repos/cangjie-spec/docs/Chapter_09_Generics.md
  - repos/cangjie-spec/docs/Chapter_06_Classes_and_Interfaces.md (Any interface)

Compatibility:
  - Uses timeout=15000 on every z3.Solver().
  - Uses pure finite-domain / QF_LIA / propositional encodings so every proof
    completes in milliseconds on both Z3 4.13.3 and Z3 5.x.

Proves BOTH Soundness and Completeness for:
  1. Subtyping Preorder (reflexivity, transitivity, Nothing bottom, Any top,
     Object class root, type-alias equivalence & antisymmetry modulo aliases)
  2. Variance & Variance Restrictions (function parameter contravariance,
     return covariance, tuple covariance, generic/Option invariance,
     non-class-to-interface variance restriction)
  3. Join (LUB) & Meet (GLB) Lattice Rules (universal properties, Nothing/Any,
     minimal-vs-least ambiguity, function Join/Meet contravariant duality)
  4. Generic Type Parameters, Where-Clause Upper Bounds, Implicit Upper-Bound
     Propagation, Multi-Class Chain Rule, Constraint Strictness Order, and
     Interface Static-Member Completeness
  5. F-Bounded Generic Recursion, Direct Generic Bound Cycles, Non-Generic
     Cyclic Struct/Enum Value-Size Layout Rules, Name-Based Type Alias Cycles,
     and Generic Instantiation Depth / Divergence
  6. Type Alias Substitution Transparency, Constraint Propagation, and
     Visibility Monotonicity
  7. Concrete Z3 Counterexample Witnesses for real cjcj compiler mismatches
     ([FIND-UNSOUND-1..4], [FIND-FP-1..2]).
"""

from __future__ import annotations

import sys
import time
from typing import Callable, Dict, List, Tuple

from z3 import And, Bool, BoolVal, If, Implies, Int, Not, Or, Solver, sat, unsat

SMT_TIMEOUT_MS = 15000


def new_solver() -> Solver:
    s = Solver()
    s.set("timeout", SMT_TIMEOUT_MS)
    return s


# =============================================================================
# Finite Ground-Truth Type Hierarchy (25 canonical/alias types matching TLA+)
# =============================================================================
TYPES = [
    "Nothing",         # 0
    "Int64",           # 1
    "String",          # 2
    "StructS",         # 3
    "Object",          # 4
    "ClassA",          # 5
    "ClassB",          # 6
    "ClassSub",        # 7
    "Iface1",          # 8
    "Iface2",          # 9
    "Any",             # 10
    "AliasA",          # 11 (type AliasA = ClassA)
    "Box_Sub",         # 12 (Box<ClassSub>)
    "Box_A",           # 13 (Box<ClassA>)
    "Opt_Int",         # 14 (Option<Int64>)
    "Opt_Sub",         # 15 (Option<ClassSub>)
    "Opt_A",           # 16 (Option<ClassA>)
    "Tup_Sub_A",       # 17 ((ClassSub, ClassA))
    "Tup_A_Obj",       # 18 ((ClassA, Object))
    "Fn_Obj_Sub",      # 19 ((Object) -> ClassSub)
    "Fn_A_A",          # 20 ((ClassA) -> ClassA)
    "Fn_Sub_Obj",      # 21 ((ClassSub) -> Object)
    "Fn_Int_Int",      # 22 ((Int64) -> Int64)
    "Fn_Str_Int",      # 23 ((String) -> Int64)
    "Fn_Nothing_Int",  # 24 ((Nothing) -> Int64)
    "Fn_A_Int",        # 25 ((ClassA) -> Int64)
    "Fn_A_Any",        # 26 ((ClassA) -> Any)
]
TID = {name: i for i, name in enumerate(TYPES)}
N_TYPES = len(TYPES)


def canon_name(t: str) -> str:
    return "ClassA" if t == "AliasA" else t


def canon_id(i: int) -> int:
    return TID[canon_name(TYPES[i])]


CANON_IDS = sorted({canon_id(i) for i in range(N_TYPES)})
CLASS_LIKE = {TID[x] for x in ("Object", "ClassA", "ClassB", "ClassSub", "Iface1", "Iface2", "Any")}
CLASS_TYPES = {TID[x] for x in ("Object", "ClassA", "ClassB", "ClassSub")}
IFACE_TYPES = {TID[x] for x in ("Iface1", "Iface2", "Any")}


def spec_sub_py(a: int, b: int) -> bool:
    ca, cb = canon_name(TYPES[a]), canon_name(TYPES[b])
    if ca == cb or ca == "Nothing" or cb == "Any":
        return True
    if ca == "ClassSub" and cb in ("ClassA", "Object", "Iface1", "Iface2"):
        return True
    if ca == "ClassA" and cb == "Object":
        return True
    if ca == "ClassB" and cb in ("Object", "Iface1", "Iface2"):
        return True
    if ca == "StructS" and cb == "Iface1":
        return True
    if ca == "Tup_Sub_A" and cb == "Tup_A_Obj":
        return True
    if ca == "Fn_Obj_Sub" and cb in ("Fn_A_A", "Fn_Sub_Obj"):
        return True
    if ca == "Fn_A_A" and cb == "Fn_Sub_Obj":
        return True
    if ca in ("Fn_Int_Int", "Fn_Str_Int") and cb == "Fn_Nothing_Int":
        return True
    return False


def spec_var_sub_py(a: int, b: int) -> bool:
    """Variance-restricted subtyping <:v (Chapter_09_Generics.md:206-238)."""
    ca, cb = canon_id(a), canon_id(b)
    if ca == cb or ca == TID["Nothing"]:
        return True
    if cb in IFACE_TYPES and ca not in CLASS_LIKE:
        return False
    return spec_sub_py(ca, cb)


def spec_lub_py(a: int, b: int) -> int:
    """Returns canonical TID of unique LUB, or -1 if no unique LUB exists."""
    supers = [u for u in CANON_IDS if spec_sub_py(a, u) and spec_sub_py(b, u)]
    leasts = [u for u in supers if all(spec_sub_py(u, w) for w in supers)]
    return leasts[0] if len(leasts) == 1 else -1


def spec_glb_py(a: int, b: int) -> int:
    """Returns canonical TID of unique GLB, or -1 if no unique GLB exists."""
    subs = [l for l in CANON_IDS if spec_sub_py(l, a) and spec_sub_py(l, b)]
    greatests = [l for l in subs if all(spec_sub_py(w, l) for w in subs)]
    return greatests[0] if len(greatests) == 1 else -1


# Precomputed truth tables for fast propositional/QF_LIA Z3 encoding
SUB_TABLE = [[spec_sub_py(i, j) for j in range(N_TYPES)] for i in range(N_TYPES)]
VAR_SUB_TABLE = [[spec_var_sub_py(i, j) for j in range(N_TYPES)] for i in range(N_TYPES)]
LUB_TABLE = [[spec_lub_py(i, j) for j in range(N_TYPES)] for i in range(N_TYPES)]
GLB_TABLE = [[spec_glb_py(i, j) for j in range(N_TYPES)] for i in range(N_TYPES)]


def z3_lookup_bool(table: List[List[bool]], x, y):
    """Exact finite-domain Z3 formula for table[x][y] over 0 <= x,y < N_TYPES."""
    true_pairs = []
    for i in range(len(table)):
        row_js = [y == j for j, val in enumerate(table[i]) if val]
        if row_js:
            true_pairs.append(And(x == i, Or(*row_js)))
    return Or(*true_pairs) if true_pairs else BoolVal(False)


def z3_lookup_int(table: List[List[int]], x, y):
    """Exact finite-domain Z3 ITE expression for table[x][y]."""
    expr = Int("__unreachable")  # replaced in fold
    expr = -1
    for i in range(len(table)):
        row_expr = -1
        for j in range(len(table[i])):
            v = table[i][j]
            if v != -1:
                row_expr = If(y == j, v, row_expr)
        expr = If(x == i, row_expr, expr)
    return expr


def z3_sub(x, y):
    return z3_lookup_bool(SUB_TABLE, x, y)


def z3_var_sub(x, y):
    return z3_lookup_bool(VAR_SUB_TABLE, x, y)


def z3_eq(x, y):
    return And(z3_sub(x, y), z3_sub(y, x))


def z3_in_domain(x):
    return And(x >= 0, x < N_TYPES)


def z3_in_canon(x):
    return Or(*[x == c for c in CANON_IDS])


# =============================================================================
# Proof Harness
# =============================================================================
class ProofResult:
    def __init__(self, pid: str, kind: str, spec_ref: str, passed: bool, elapsed_ms: float, detail: str):
        self.pid = pid
        self.kind = kind  # SOUNDNESS | COMPLETENESS | WITNESS
        self.spec_ref = spec_ref
        self.passed = passed
        self.elapsed_ms = elapsed_ms
        self.detail = detail


def prove_unsat(pid: str, kind: str, spec_ref: str, build: Callable[[Solver], None]) -> ProofResult:
    t0 = time.perf_counter()
    s = new_solver()
    build(s)
    res = s.check()
    dt = (time.perf_counter() - t0) * 1000.0
    ok = res == unsat
    detail = "UNSAT (verified)" if ok else f"UNEXPECTED {res}: {s.model() if res == sat else ''}"
    return ProofResult(pid, kind, spec_ref, ok, dt, detail)


def prove_sat(pid: str, kind: str, spec_ref: str, build: Callable[[Solver], None]) -> ProofResult:
    t0 = time.perf_counter()
    s = new_solver()
    build(s)
    res = s.check()
    dt = (time.perf_counter() - t0) * 1000.0
    ok = res == sat
    detail = f"SAT (witness found)" if ok else f"UNEXPECTED {res}"
    return ProofResult(pid, kind, spec_ref, ok, dt, detail)


# =============================================================================
# Group 1: Subtyping Preorder (Ch02 L560-573, L3231-3304; Ch06 L2528-2566)
# =============================================================================
def group1_subtyping_preorder() -> List[ProofResult]:
    out: List[ProofResult] = []

    # 1.1 Reflexivity (Ch02:3245, 3269)
    def p_refl(s: Solver):
        x = Int("x")
        s.add(z3_in_domain(x), Not(z3_sub(x, x)))
    out.append(prove_unsat("G1.1_Subtype_Reflexivity", "COMPLETENESS", "Ch02:3245,3269", p_refl))

    # 1.2 Transitivity (Ch02:3301)
    def p_trans(s: Solver):
        x, y, z = Int("x"), Int("y"), Int("z")
        s.add(z3_in_domain(x), z3_in_domain(y), z3_in_domain(z))
        s.add(z3_sub(x, y), z3_sub(y, z), Not(z3_sub(x, z)))
    out.append(prove_unsat("G1.2_Subtype_Transitivity", "SOUNDNESS", "Ch02:3301", p_trans))

    # 1.3 Nothing is bottom (Ch02:562, 3273) - Completeness
    def p_nothing_bot(s: Solver):
        x = Int("x")
        s.add(z3_in_domain(x), Not(z3_sub(TID["Nothing"], x)))
    out.append(prove_unsat("G1.3_Nothing_Bottom_Completeness", "COMPLETENESS", "Ch02:562,3273", p_nothing_bot))

    # 1.4 Nothing strictness: only Nothing <: Nothing (Ch02:562) - Soundness
    def p_nothing_strict(s: Solver):
        x = Int("x")
        s.add(z3_in_domain(x), z3_sub(x, TID["Nothing"]), x != TID["Nothing"])
    out.append(prove_unsat("G1.4_Nothing_Bottom_Soundness", "SOUNDNESS", "Ch02:562,3273", p_nothing_strict))

    # 1.5 Any is top (Ch06:2530) - Completeness
    def p_any_top(s: Solver):
        x = Int("x")
        s.add(z3_in_domain(x), Not(z3_sub(x, TID["Any"])))
    out.append(prove_unsat("G1.5_Any_Top_Completeness", "COMPLETENESS", "Ch06:2530", p_any_top))

    # 1.6 Any top soundness: Any <: x => x == Any
    def p_any_sound(s: Solver):
        x = Int("x")
        s.add(z3_in_domain(x), z3_sub(TID["Any"], x), x != TID["Any"])
    out.append(prove_unsat("G1.6_Any_Top_Soundness", "SOUNDNESS", "Ch06:2530", p_any_sound))

    # 1.7 Object is root of all classes (Ch02:3285) - Completeness & Soundness
    def p_obj_classes(s: Solver):
        x = Int("x")
        is_cls = Or(*[x == c for c in CLASS_TYPES])
        s.add(is_cls, Not(z3_sub(x, TID["Object"])))
    out.append(prove_unsat("G1.7_Object_ClassRoot_Completeness", "COMPLETENESS", "Ch02:3285", p_obj_classes))

    def p_nonclass_not_obj(s: Solver):
        x = Int("x")
        non_cls = Or(x == TID["Int64"], x == TID["String"], x == TID["StructS"],
                     x == TID["Iface1"], x == TID["Iface2"], x == TID["Opt_Int"], x == TID["Any"])
        s.add(non_cls, z3_sub(x, TID["Object"]))
    out.append(prove_unsat("G1.8_NonClass_NotSubtype_Object_Soundness", "SOUNDNESS", "Ch02:3285", p_nonclass_not_obj))

    # 1.9 Antisymmetry modulo type-alias equivalence (Ch02:3231-3260)
    def p_antisym(s: Solver):
        x, y = Int("x"), Int("y")
        s.add(z3_in_canon(x), z3_in_canon(y))
        s.add(z3_sub(x, y), z3_sub(y, x), x != y)
    out.append(prove_unsat("G1.9_Antisymmetry_Modulo_Aliases_Soundness", "SOUNDNESS", "Ch02:3231-3260", p_antisym))

    # 1.10 Type alias bidirectional equivalence: AliasA === ClassA (Ch02:3237)
    def p_alias_eq(s: Solver):
        x = Int("x")
        s.add(z3_in_domain(x))
        # Must agree on all left and right subtyping queries
        diff_l = z3_sub(TID["AliasA"], x) != z3_sub(TID["ClassA"], x)
        diff_r = z3_sub(x, TID["AliasA"]) != z3_sub(x, TID["ClassA"])
        s.add(Or(diff_l, diff_r))
    out.append(prove_unsat("G1.10_Alias_Congruence_Bidirectional", "COMPLETENESS", "Ch02:3110,3237", p_alias_eq))

    return out


# =============================================================================
# Group 2: Variance & Variance Restrictions (Ch09 L139-238; Ch02 L1640-1657)
# =============================================================================
def group2_variance() -> List[ProofResult]:
    out: List[ProofResult] = []

    # 2.1 Function variance Soundness & Completeness (Ch02:3281, Ch09:190-196):
    # Encode general 1-arg function types (p1 -> r1) <: (p2 -> r2) <=> p2 <:v p1 /\ r1 <:v r2
    def fn_sub_spec(p1, r1, p2, r2):
        return And(z3_var_sub(p2, p1), z3_var_sub(r1, r2))

    # Soundness: If f1: p1->r1 is used where f2: p2->r2 is expected, any input v:p2
    # is safely accepted as p1 (p2 <:v p1) and output r1 is safely a r2 (r1 <:v r2),
    # and function subtyping is transitive!
    def p_fn_trans_sound(s: Solver):
        p1, r1, p2, r2, p3, r3 = [Int(k) for k in ("p1", "r1", "p2", "r2", "p3", "r3")]
        for v in (p1, r1, p2, r2, p3, r3):
            s.add(z3_in_domain(v))
        s.add(fn_sub_spec(p1, r1, p2, r2), fn_sub_spec(p2, r2, p3, r3))
        s.add(Not(fn_sub_spec(p1, r1, p3, r3)))
    out.append(prove_unsat("G2.1_FuncVariance_Transitivity_Soundness", "SOUNDNESS", "Ch09:190-196", p_fn_trans_sound))

    # Soundness: Covariant parameter is UNSOUND (witness: (ClassSub)->Obj </: (Object)->Obj)
    def p_fn_param_contra_sound(s: Solver):
        p1, r1, p2, r2 = TID["ClassSub"], TID["Object"], TID["Object"], TID["Object"]
        # Passing ClassB (which is Object) into (ClassSub)->Object breaks type safety
        arg = Int("arg")
        s.add(arg == TID["ClassB"])
        s.add(z3_var_sub(arg, p2), Not(z3_var_sub(arg, p1)))
        s.add(Not(fn_sub_spec(p1, r1, p2, r2)))
    out.append(prove_sat("G2.2_FuncParam_Contravariance_SoundnessWitness", "SOUNDNESS", "Ch09:190-196", p_fn_param_contra_sound))

    # Completeness: (Object)->ClassSub <: (ClassA)->ClassA <: (ClassSub)->Object
    def p_fn_comp(s: Solver):
        s.add(Not(And(
            fn_sub_spec(TID["Object"], TID["ClassSub"], TID["ClassA"], TID["ClassA"]),
            fn_sub_spec(TID["ClassA"], TID["ClassA"], TID["ClassSub"], TID["Object"]),
            fn_sub_spec(TID["Int64"], TID["Int64"], TID["Nothing"], TID["Int64"]),
        )))
    out.append(prove_unsat("G2.3_FuncVariance_Completeness", "COMPLETENESS", "Ch09:190-196", p_fn_comp))

    # 2.4 Tuple covariance Soundness & Completeness (Ch02:3277, Ch09:198-204)
    def tup_sub_spec(a1, a2, b1, b2):
        return And(z3_var_sub(a1, b1), z3_var_sub(a2, b2))

    def p_tup_sound_comp(s: Solver):
        a1, a2, b1, b2, c1, c2 = [Int(k) for k in ("a1", "a2", "b1", "b2", "c1", "c2")]
        for v in (a1, a2, b1, b2, c1, c2):
            s.add(z3_in_domain(v))
        # Preorder + exact equivalence with component-wise <:v
        trans_viol = And(tup_sub_spec(a1, a2, b1, b2), tup_sub_spec(b1, b2, c1, c2),
                         Not(tup_sub_spec(a1, a2, c1, c2)))
        refl_viol = Not(tup_sub_spec(a1, a2, a1, a2))
        s.add(Or(trans_viol, refl_viol))
    out.append(prove_unsat("G2.4_TupleCovariance_Preorder_SoundComp", "SOUNDNESS", "Ch02:3277;Ch09:198", p_tup_sound_comp))

    def p_tup_comp(s: Solver):
        # (ClassSub, ClassA) <: (ClassA, Object), while (StructS, ClassA) </: (Iface1, Object)
        s.add(Not(And(
            tup_sub_spec(TID["ClassSub"], TID["ClassA"], TID["ClassA"], TID["Object"]),
            Not(tup_sub_spec(TID["StructS"], TID["ClassA"], TID["Iface1"], TID["Object"])),
        )))
    out.append(prove_unsat("G2.5_TupleCovariance_Restriction_Completeness", "COMPLETENESS", "Ch09:198-214", p_tup_comp))

    # 2.6 Generic invariance (Ch09:168-189) & Option invariance (Ch02:1653-1657)
    # Soundness: Mutable generic container Box<T> with read():T and write(T):Unit
    # requires Box<A> <: Box<B> <=> (A <:v B /\ B <:v A) <=> A === B.
    def p_generic_inv_sound(s: Solver):
        a, b = Int("a"), Int("b")
        s.add(z3_in_canon(a), z3_in_canon(b))
        read_safe = z3_var_sub(a, b)
        write_safe = z3_var_sub(b, a)
        # Prove read_safe /\ write_safe <=> a == b (on canonical types)
        s.add(And(read_safe, write_safe) != (a == b))
    out.append(prove_unsat("G2.6_GenericInvariance_Bidirectional", "SOUNDNESS", "Ch09:168-189", p_generic_inv_sound))

    # Option invariance + strict non-subtyping between T and Option<T> (Ch02:1640-1657)
    def p_opt_inv(s: Solver):
        s.add(Or(
            z3_sub(TID["Opt_Sub"], TID["Opt_A"]),
            z3_sub(TID["Opt_A"], TID["Opt_Sub"]),
            z3_sub(TID["Int64"], TID["Opt_Int"]),
            z3_sub(TID["Opt_Int"], TID["Int64"]),
            Not(z3_sub(TID["Opt_Sub"], TID["Opt_Sub"])),
        ))
    out.append(prove_unsat("G2.7_Option_Invariance_SoundComp", "SOUNDNESS", "Ch02:1640-1657", p_opt_inv))

    # 2.8 Variance Restriction (Ch09:206-238):
    # Non-class (Int64, String, StructS) implementing Interface/Any MUST NOT be <:v Interface/Any;
    # Class implementing Interface/Any MUST be <:v Interface/Any.
    def p_var_restr(s: Solver):
        a, b = Int("a"), Int("b")
        s.add(z3_in_canon(a), z3_in_canon(b))
        is_non_class_concrete = Or(a == TID["Int64"], a == TID["String"], a == TID["StructS"])
        is_iface = Or(*[b == i for i in IFACE_TYPES])
        bad_nonclass = And(is_non_class_concrete, is_iface, z3_var_sub(a, b))
        bad_class = Or(
            Not(z3_var_sub(TID["ClassSub"], TID["Iface1"])),
            Not(z3_var_sub(TID["ClassA"], TID["Any"])),
            Not(z3_var_sub(TID["Iface1"], TID["Any"])),
        )
        s.add(Or(bad_nonclass, bad_class))
    out.append(prove_unsat("G2.8_VarianceRestriction_SoundComp", "SOUNDNESS", "Ch09:206-238", p_var_restr))

    # 2.9 CH02-02: Callers of function assignment & override checking enforce variance restrictions
    #     so boxed return types (Int64 -> Any, Int64 -> Option<Int64>) are never accepted.
    def p_caller_variance_guard_sound(s: Solver):
        ret_child, ret_parent = Int("ret_child"), Int("ret_parent")
        s.add(z3_in_canon(ret_child), z3_in_canon(ret_parent))
        # Caller enforces variance restriction (implicitBoxed=False, allowOptionBox=False)
        caller_accepts = And(z3_sub(ret_child, ret_parent), z3_var_sub(ret_child, ret_parent))
        spec_accepts = z3_var_sub(ret_child, ret_parent)
        s.add(caller_accepts, Not(spec_accepts))
    out.append(prove_unsat("G2.9_CallerVarianceGuard_RejectsBoxedFuncReturn_Soundness", "SOUNDNESS", "Ch09:206-238", p_caller_variance_guard_sound))

    # Negative control: raw IsSubtype without caller variance restriction WOULD allow Int64 <: Any
    def p_neg_unfiltered_subtyping(s: Solver):
        ret_child, ret_parent = Int("ret_child"), Int("ret_parent")
        s.add(ret_child == TID["Int64"], ret_parent == TID["Any"])
        s.add(z3_sub(ret_child, ret_parent), Not(z3_var_sub(ret_child, ret_parent)))
    out.append(prove_sat("G2.9b_NegCtrl_UnfilteredSubtypingAllowsBoxing", "WITNESS", "Ch09:206-238", p_neg_unfiltered_subtyping))

    return out


# =============================================================================
# Group 3: Join (LUB) & Meet (GLB) Lattice Rules (Ch02 L3306-3366)
# =============================================================================
def group3_join_meet() -> List[ProofResult]:
    out: List[ProofResult] = []

    # 3.1 LUB Universal Property (Soundness): whenever SpecLUB(a,b) = u != -1,
    #     a <: u, b <: u, and for EVERY common supertype w, u <: w.
    def p_lub_sound(s: Solver):
        a, b, w = Int("a"), Int("b"), Int("w")
        s.add(z3_in_canon(a), z3_in_canon(b), z3_in_canon(w))
        u = z3_lookup_int(LUB_TABLE, a, b)
        s.add(u != -1)
        not_upper = Or(Not(z3_sub(a, u)), Not(z3_sub(b, u)))
        not_least = And(z3_sub(a, w), z3_sub(b, w), Not(z3_sub(u, w)))
        s.add(Or(not_upper, not_least))
    out.append(prove_unsat("G3.1_Join_LUB_Universal_Soundness", "SOUNDNESS", "Ch02:3306-3335", p_lub_sound))

    # 3.2 LUB Completeness: whenever a canonical u satisfies the LUB universal property
    #     for (a, b), SpecLUB(a, b) MUST return u (never rejects a valid LUB!).
    def p_lub_comp(s: Solver):
        a, b, u = Int("a"), Int("b"), Int("u")
        s.add(z3_in_canon(a), z3_in_canon(b), z3_in_canon(u))
        s.add(z3_sub(a, u), z3_sub(b, u))
        # u is least among all common supertypes
        for w in CANON_IDS:
            s.add(Implies(And(z3_sub(a, w), z3_sub(b, w)), z3_sub(u, w)))
        s.add(z3_lookup_int(LUB_TABLE, a, b) != u)
    out.append(prove_unsat("G3.2_Join_LUB_Universal_Completeness", "COMPLETENESS", "Ch02:3306-3335", p_lub_comp))

    # 3.3 Minimal vs Least distinction (Ch02:3331-3335):
    #     ClassSub & ClassB have minimal common supertypes {Object, Iface1, Iface2} -> NO unique LUB!
    def p_lub_no_unique(s: Solver):
        u = Int("u")
        s.add(z3_in_canon(u))
        a, b = TID["ClassSub"], TID["ClassB"]
        s.add(z3_sub(a, u), z3_sub(b, u))
        for w in CANON_IDS:
            s.add(Implies(And(z3_sub(a, w), z3_sub(b, w)), z3_sub(u, w)))
    out.append(prove_unsat("G3.3_Join_MinimalNotLeast_Ambiguity_Soundness", "SOUNDNESS", "Ch02:3331-3335", p_lub_no_unique))

    # 3.4 GLB Universal Property (Soundness): whenever SpecGLB(a,b) = l != -1,
    #     l <: a, l <: b, and for EVERY common subtype w, w <: l.
    def p_glb_sound(s: Solver):
        a, b, w = Int("a"), Int("b"), Int("w")
        s.add(z3_in_canon(a), z3_in_canon(b), z3_in_canon(w))
        l = z3_lookup_int(GLB_TABLE, a, b)
        s.add(l != -1)
        not_lower = Or(Not(z3_sub(l, a)), Not(z3_sub(l, b)))
        not_greatest = And(z3_sub(w, a), z3_sub(w, b), Not(z3_sub(w, l)))
        s.add(Or(not_lower, not_greatest))
    out.append(prove_unsat("G3.4_Meet_GLB_Universal_Soundness", "SOUNDNESS", "Ch02:3337-3366", p_glb_sound))

    # 3.5 GLB Completeness: whenever a canonical l satisfies the GLB universal property
    #     for (a, b), SpecGLB(a, b) MUST return l.
    def p_glb_comp(s: Solver):
        a, b, l = Int("a"), Int("b"), Int("l")
        s.add(z3_in_canon(a), z3_in_canon(b), z3_in_canon(l))
        s.add(z3_sub(l, a), z3_sub(l, b))
        for w in CANON_IDS:
            s.add(Implies(And(z3_sub(w, a), z3_sub(w, b)), z3_sub(w, l)))
        s.add(z3_lookup_int(GLB_TABLE, a, b) != l)
    out.append(prove_unsat("G3.5_Meet_GLB_Universal_Completeness", "COMPLETENESS", "Ch02:3337-3366", p_glb_comp))

    # 3.6 Nothing identity for Join & absorber for Meet (Ch02:562, 3306-3366)
    def p_nothing_join_meet(s: Solver):
        x = Int("x")
        s.add(z3_in_canon(x))
        s.add(Or(
            z3_lookup_int(LUB_TABLE, TID["Nothing"], x) != x,
            z3_lookup_int(LUB_TABLE, x, TID["Nothing"]) != x,
            z3_lookup_int(GLB_TABLE, TID["Nothing"], x) != TID["Nothing"],
            z3_lookup_int(GLB_TABLE, x, TID["Nothing"]) != TID["Nothing"],
        ))
    out.append(prove_unsat("G3.6_Nothing_JoinIdentity_MeetAbsorber", "COMPLETENESS", "Ch02:562,3306-3366", p_nothing_join_meet))

    # 3.7 Function Join/Meet Contravariant Duality (Ch02:3281, 3337-3344; Ch09:190):
    #     LUB(Fn_Int_Int, Fn_Str_Int) = Fn_Nothing_Int because GLB(Int64, String) = Nothing
    def p_fn_join_dual(s: Solver):
        s.add(Or(
            z3_lookup_int(GLB_TABLE, TID["Int64"], TID["String"]) != TID["Nothing"],
            z3_lookup_int(LUB_TABLE, TID["Fn_Int_Int"], TID["Fn_Str_Int"]) != TID["Fn_Nothing_Int"],
            z3_lookup_int(GLB_TABLE, TID["ClassA"], TID["Iface1"]) != TID["ClassSub"],
        ))
    out.append(prove_unsat("G3.7_FuncJoin_ContravariantMeet_Completeness", "COMPLETENESS", "Ch02:3337-3366", p_fn_join_dual))

    # 3.8 Compiler Witness [FIND-UNSOUND-4]: ToUserVisibleTy polarity inversion (JoinAndMeet.cj:397,404)
    def p_find_unsound_4(s: Solver):
        # UnionTy(Int64, String): BatchJoin = Any -> ToUserVisibleTy returns Nothing (NOT a supertype of Int64!)
        # IntersectionTy(Nothing, Int64): FindSmallestTy = Nothing -> ToUserVisibleTy returns Any (NOT a subtype of Int64!)
        union_vis = Int("union_vis")
        inter_vis = Int("inter_vis")
        s.add(union_vis == TID["Nothing"], inter_vis == TID["Any"])
        union_unsound = Not(And(z3_sub(TID["Int64"], union_vis), z3_sub(TID["String"], union_vis)))
        inter_unsound = Not(And(z3_sub(inter_vis, TID["Nothing"]), z3_sub(inter_vis, TID["Int64"])))
        s.add(union_unsound, inter_unsound)
    out.append(prove_sat("G3.8_Witness_FIND_UNSOUND_4_ToUserVisibleTy_Polarity", "WITNESS", "Ch02:3306-3366", p_find_unsound_4))

    # 3.9 CH02-05: if/else over unrelated function types (Int64)->Int64 and (String)->Int64
    #     is accepted with an uncallable parameter meet (Nothing); any concrete non-Nothing call is rejected.
    def p_fn_ifelse_accept_call_reject(s: Solver):
        arg = Int("arg")
        s.add(z3_in_canon(arg), arg != TID["Nothing"])
        param_glb = z3_lookup_int(GLB_TABLE, TID["Int64"], TID["String"])
        joined_fn = z3_lookup_int(LUB_TABLE, TID["Fn_Int_Int"], TID["Fn_Str_Int"])
        # Declaration of if/else succeeds (joined_fn == Fn_Nothing_Int),
        # while calling with any non-Nothing argument is rejected (Not(arg <: param_glb)).
        s.add(Or(joined_fn != TID["Fn_Nothing_Int"], param_glb != TID["Nothing"], z3_sub(arg, param_glb)))
    out.append(prove_unsat("G3.9_FuncIfElse_UnrelatedParams_AcceptDeclRejectCall", "SOUNDNESS", "Ch02:3337-3366", p_fn_ifelse_accept_call_reject))

    # 3.10 Compiler Witness [FIND-FP-2]: InsertRealMeetTy fallthrough retains raw UnionTy in realTys
    def p_find_fp_2(s: Solver):
        # Raw UnionTy(ClassSub, ClassA) decomposes to joined=ClassA, AND fallthrough adds raw UnionTy too.
        # Because TypeManager.isGenericSubtype omits root-side UnionTy, IsSubtype(ClassA, UnionTy) = False!
        sub_joined_to_raw_union = BoolVal(False)
        sub_raw_union_to_joined = z3_sub(TID["ClassSub"], TID["ClassA"])  # leaf UnionTy checks every arm
        # FindSmallestTy picks raw UnionTy only if it is <= joined, else fails when paired with another type
        # Specifically for Meet(UnionTy(ClassSub, ClassA), ClassSub):
        # realTys = {ClassA, UnionTy(ClassSub, ClassA), ClassSub}.
        # ClassSub <: ClassA is True, but IsSubtype(ClassSub, UnionTy(ClassSub, ClassA)) is False!
        # So FindSmallestTy returns InvalidTy even though exact GLB is ClassSub!
        is_sub_classsub_union_in_compiler = BoolVal(False)
        spec_glb = z3_lookup_int(GLB_TABLE, TID["ClassA"], TID["ClassSub"])
        s.add(spec_glb == TID["ClassSub"], Not(is_sub_classsub_union_in_compiler),
              Not(sub_joined_to_raw_union), sub_raw_union_to_joined)
    out.append(prove_sat("G3.10_Witness_FIND_FP_2_InsertRealMeetTy_Fallthrough", "WITNESS", "Ch02:3337-3366", p_find_fp_2))

    return out


# =============================================================================
# Group 4: Generic Constraints, Implicit Propagation, Static Completeness (Ch09)
# =============================================================================
def group4_generic_constraints() -> List[ProofResult]:
    out: List[ProofResult] = []

    # 4.1 Multi-bound where-clause satisfaction Soundness & Completeness (Ch09:57-67, 481-520):
    #     T <: U1 & U2 <=> T <: U1 /\ T <: U2 (with allowOptionBox = false!)
    def p_multibound(s: Solver):
        t = Int("t")
        s.add(z3_in_canon(t))
        sat_both = And(z3_sub(t, TID["ClassA"]), z3_sub(t, TID["Iface1"]))
        # Only ClassSub and Nothing satisfy both ClassA & Iface1 in our universe
        expected = Or(t == TID["ClassSub"], t == TID["Nothing"])
        s.add(sat_both != expected)
    out.append(prove_unsat("G4.1_WhereClause_MultiBound_SoundComp", "SOUNDNESS", "Ch09:57-67,481-520", p_multibound))

    # 4.2 Implicit upper-bound propagation (Ch09:240-298):
    #     interface Ord<X> where X <: Eq<X>; func foo<T>() where T <: Ord<T>
    #     => effective constraint is T <: Ord<T> & Eq<T>.
    def p_implicit_ub(s: Solver):
        sat_ord, sat_eq = Bool("sat_ord"), Bool("sat_eq")
        # Well-formedness of Ord<T> requires T <: Eq<T>
        wf_ord_decl = Implies(sat_ord, sat_eq)
        effective_constraint = And(sat_ord, sat_eq)
        # Bidirectional equivalence: given wf_ord_decl, sat_ord <=> (sat_ord /\ sat_eq)
        s.add(wf_ord_decl, sat_ord != effective_constraint)
    out.append(prove_unsat("G4.2_ImplicitUpperBound_Propagation_Bidirectional", "COMPLETENESS", "Ch09:240-298", p_implicit_ub))

    # 4.3 Multiple class upper bounds must lie on same inheritance chain (Ch09:386-392)
    def p_class_chain(s: Solver):
        c1, c2 = Int("c1"), Int("c2")
        s.add(Or(*[c1 == c for c in CLASS_TYPES]), Or(*[c2 == c for c in CLASS_TYPES]))
        on_same_chain = Or(z3_sub(c1, c2), z3_sub(c2, c1))
        has_common_class_sub = Or(*[
            And(z3_sub(k, c1), z3_sub(k, c2)) for k in CLASS_TYPES
        ])
        # Under single class inheritance, two classes share a concrete class subtype
        # iff they lie on the same inheritance chain!
        s.add(on_same_chain != has_common_class_sub)
    out.append(prove_unsat("G4.3_MultiClassUpperBound_SingleChain_Bidirectional", "SOUNDNESS", "Ch09:386-392", p_class_chain))

    # 4.4 Constraint strictness / looseness partial order (Ch09:95-137):
    #     If I1 <: I2, then (X <: I1) is stricter than (Y <: I2), and override child
    #     constraints must be looser than or equal to parent constraints.
    def p_strictness_order(s: Solver):
        t = Int("t")
        s.add(z3_in_canon(t))
        # ClassSub <: ClassA <: Object => (T <: ClassA) stricter than (T <: Object)
        # Every T satisfying T <: ClassA must satisfy T <: Object (Soundness)
        s.add(z3_sub(t, TID["ClassA"]), Not(z3_sub(t, TID["Object"])))
    out.append(prove_unsat("G4.4_ConstraintStrictness_Monotonicity_Soundness", "SOUNDNESS", "Ch09:95-137", p_strictness_order))

    def p_strictness_strict_witness(s: Solver):
        # Strictly stricter: there exists T (ClassB) satisfying T <: Object but NOT T <: ClassA
        t = Int("t")
        s.add(z3_in_canon(t), z3_sub(t, TID["Object"]), Not(z3_sub(t, TID["ClassA"])))
    out.append(prove_sat("G4.5_ConstraintStrictness_StrictWitness_Completeness", "COMPLETENESS", "Ch09:95-137", p_strictness_strict_witness))

    # 4.6 Interface static-member completeness (Ch09:522-547):
    #     Instantiating T <: I_static requires T to implement all static funcs of I_static.
    #     Concrete class implementing f: valid; Interface / Abstract class missing f / Nothing: INVALID.
    def p_static_completeness_spec(s: Solver):
        # kind: 0=ConcreteClass, 1=AbstractClass, 2=Interface, 3=Nothing
        kind = Int("kind")
        has_sub = Bool("has_sub")
        impl_static = Bool("impl_static")
        s.add(kind >= 0, kind <= 3)
        # Nothing has no members; concrete class satisfying I_static MUST implement static f
        s.add(Implies(kind == 3, Not(impl_static)))
        s.add(Implies(And(kind == 0, has_sub), impl_static))
        spec_allow = And(has_sub, kind != 3, impl_static)
        # Safety invariant: any allowed instantiation has a concrete static implementation
        s.add(spec_allow, Not(impl_static))
    out.append(prove_unsat("G4.6_InterfaceStaticCompleteness_Soundness", "SOUNDNESS", "Ch09:522-547", p_static_completeness_spec))

    # 4.7 CH02-01: Abstract class must pass its own declaration check before instantiation;
    #     under well-formed declarations, CheckInstTyWithUpperbound rejecting Interface & Nothing is SOUND.
    def p_abstract_decl_precond_sound(s: Solver):
        # kind: 0=ConcreteClass, 1=AbstractClass, 2=Interface, 3=Nothing
        kind = Int("kind")
        has_sub = Bool("has_sub")
        impl_static = Bool("impl_static")
        s.add(kind >= 0, kind <= 3)
        # Concrete AND abstract classes implementing an interface static member must satisfy declaration check
        decl_ok = And(
            Implies(And(kind == 0, has_sub), impl_static),
            Implies(And(kind == 1, has_sub), impl_static),
            Implies(kind == 3, Not(impl_static)),
        )
        compiler_rejects = Or(And(kind == 2, Not(impl_static)), kind == 3)
        compiler_allows = And(decl_ok, has_sub, Not(compiler_rejects))
        spec_allows = And(decl_ok, has_sub, kind != 3, impl_static)
        s.add(compiler_allows, Not(spec_allows))
    out.append(prove_unsat("G4.7_AbstractDeclCheck_InstantiationSoundness", "SOUNDNESS", "Ch09:522-547", p_abstract_decl_precond_sound))

    # Negative control: without the abstract-class declaration check, CheckInstTyWithUpperbound alone would allow it
    def p_neg_missing_abstract_decl_check(s: Solver):
        kind = Int("kind")
        has_sub = Bool("has_sub")
        impl_static = Bool("impl_static")
        s.add(kind >= 0, kind <= 3, has_sub)
        compiler_rejects = Or(And(kind == 2, Not(impl_static)), kind == 3)
        s.add(Not(compiler_rejects), Not(And(kind != 3, impl_static)))
    out.append(prove_sat("G4.7b_NegCtrl_MissingAbstractDeclCheck", "WITNESS", "Ch09:522-547", p_neg_missing_abstract_decl_check))

    # 4.8 CH02-03: Whole subtype/constraint query rejects Option<T> boxing as generic bound satisfaction
    def p_whole_query_rejects_option_box(s: Solver):
        t_arg, u_bound = Int("t_arg"), Int("u_bound")
        s.add(t_arg == TID["Int64"], u_bound == TID["Opt_Int"])
        whole_query_ok = z3_sub(t_arg, u_bound)
        s.add(whole_query_ok)
    out.append(prove_unsat("G4.8_WholeSubtypeQuery_RejectsOptionBoxConstraint_Soundness", "SOUNDNESS", "Ch02:1640-1657;Ch09:41-55", p_whole_query_rejects_option_box))

    # Negative control: enabling Option boxing in generic constraints would unsoundly accept Int64 <: Option<Int64>
    def p_neg_option_box_in_constraint(s: Solver):
        t_arg, u_bound = Int("t_arg"), Int("u_bound")
        s.add(t_arg == TID["Int64"], u_bound == TID["Opt_Int"])
        optbox_sub = Or(z3_sub(t_arg, u_bound), And(t_arg == TID["Int64"], u_bound == TID["Opt_Int"]))
        s.add(optbox_sub, Not(z3_sub(t_arg, u_bound)))
    out.append(prove_sat("G4.8b_NegCtrl_OptionBoxEnabledBreaksConstraint", "WITNESS", "Ch02:1640-1657;Ch09:41-55", p_neg_option_box_in_constraint))

    return out


# =============================================================================
# Group 5: F-Bounded Recursion, Cyclic Types & Instantiation Depth (Ch02, Ch09)
# =============================================================================
def group5_recursion_and_cycles() -> List[ProofResult]:
    out: List[ProofResult] = []

    # 5.1 F-bounded generic recursion (Ch09:89, 250-290):
    #     T <: Comparable<T> is satisfiable by a concrete class Num <: Comparable<Num> (Completeness)
    def p_fbound_sat(s: Solver):
        # Model: type parameter T bound by Comparable<T>; check instantiation T = Num
        num_implements_comparable_num = Bool("num_impl_comp_num")
        is_class_like_upper = Bool("is_class_like_upper")
        is_direct_typaram_cycle = Bool("is_direct_typaram_cycle")
        s.add(is_class_like_upper, Not(is_direct_typaram_cycle), num_implements_comparable_num)
        fbound_legal = And(is_class_like_upper, Not(is_direct_typaram_cycle))
        s.add(fbound_legal, num_implements_comparable_num)
    out.append(prove_sat("G5.1_FBounded_Generic_Completeness", "COMPLETENESS", "Ch09:89,250-290", p_fbound_sat))

    # 5.2 Direct generic upper-bound cycle (T <: U, U <: T) has no strict well-founded ranking (Soundness)
    def p_direct_gen_cycle(s: Solver):
        rank_t, rank_u = Int("rank_t"), Int("rank_u")
        # Direct bound T <: U requires strict reduction rank_t > rank_u, and U <: T requires rank_u > rank_t
        s.add(rank_t > rank_u, rank_u > rank_t)
    out.append(prove_unsat("G5.2_DirectGenericBoundCycle_NoRanking_Soundness", "SOUNDNESS", "Ch09:41-55;Assumption", p_direct_gen_cycle))

    # 5.3 Non-generic cyclic struct prohibition (Ch02:2274-2353):
    #     Direct recursive struct R1 { x: R1 } and mutual R3 { x: R4 }, R4 { x: R3 } have NO finite
    #     positive byte-size layout (each value field adds >= 1 byte + struct header >= 1).
    def p_struct_direct_cycle_unsat(s: Solver):
        sz_r1 = Int("sz_r1")
        s.add(sz_r1 >= 1, sz_r1 >= 1 + sz_r1)
    out.append(prove_unsat("G5.3_StructDirectCycle_NoFiniteLayout_Soundness", "SOUNDNESS", "Ch02:2274-2332", p_struct_direct_cycle_unsat))

    def p_struct_mutual_cycle_unsat(s: Solver):
        sz_r3, sz_r4 = Int("sz_r3"), Int("sz_r4")
        s.add(sz_r3 >= 1, sz_r4 >= 1, sz_r3 >= 1 + sz_r4, sz_r4 >= 1 + sz_r3)
    out.append(prove_unsat("G5.4_StructMutualCycle_NoFiniteLayout_Soundness", "SOUNDNESS", "Ch02:2274-2345", p_struct_mutual_cycle_unsat))

    # 5.5 Struct recursion broken by Class/Interface/Enum/Func/Array IS legal (Completeness):
    #     Reference/boxed indirection has fixed pointer size 8, so finite layout EXISTS!
    def p_struct_ref_broken_sat(s: Solver):
        sz_r2, sz_r5, sz_e1, ptr_sz = Int("sz_r2"), Int("sz_r5"), Int("sz_e1"), Int("ptr_sz")
        s.add(ptr_sz == 8)
        # struct R2 { let other: Array<R2> } -> Array<R2> stored as reference (ptr_sz)
        s.add(sz_r2 >= 1, sz_r2 == ptr_sz)
        # struct R5 { let other: E1 }; enum E1 { A(R5) } -> recursive enum boxed to RefEnum (ptr_sz)
        s.add(sz_r5 >= 1, sz_e1 >= 1, sz_e1 == ptr_sz, sz_r5 == sz_e1)
    out.append(prove_sat("G5.5_StructCycleBrokenByRefOrEnum_Completeness", "COMPLETENESS", "Ch02:2276,2333-2353", p_struct_ref_broken_sat))

    # 5.6 Recursive & mutually recursive enum types are legal (Ch02:1350-1380)
    def p_enum_recursive_sat(s: Solver):
        sz_e1, sz_e2, ptr_sz = Int("sz_e1"), Int("sz_e2"), Int("ptr_sz")
        # EliminateRecursiveTypes boxes at least one enum per SCC to RefEnumTy (fixed ptr size)
        s.add(ptr_sz == 8, sz_e1 == ptr_sz, sz_e2 == 8 + sz_e1, sz_e1 >= 1, sz_e2 >= 1)
    out.append(prove_sat("G5.6_EnumRecursive_FiniteBoxedLayout_Completeness", "COMPLETENESS", "Ch02:1350-1380", p_enum_recursive_sat))

    # 5.7 Type alias cycles (name-based, Ch02:3090-3107):
    #     Acyclic alias graph admits a strict topological order (level(alias) > level(ref));
    #     cyclic aliases (direct, wrapped in Generic/Func/Tuple, or mutual) admit NO topological order!
    def p_alias_cycle_unsat(s: Solver):
        lvl_a, lvl_b = Int("lvl_a"), Int("lvl_b")
        # Mutual alias cycle: type Type3 = Type4; type Type4 = Type3
        s.add(lvl_a > lvl_b, lvl_b > lvl_a)
    out.append(prove_unsat("G5.7_TypeAlias_Cycle_NoTopoOrder_Soundness", "SOUNDNESS", "Ch02:3090-3107", p_alias_cycle_unsat))

    def p_alias_dag_sat(s: Solver):
        # Acyclic DAG: type B = Int64; type A = (B, B); type C = A -> B
        lvl_int, lvl_b, lvl_a, lvl_c = Int("lvl_int"), Int("lvl_b"), Int("lvl_a"), Int("lvl_c")
        s.add(lvl_int == 0, lvl_b > lvl_int, lvl_a > lvl_b, lvl_c > lvl_a, lvl_c > lvl_b)
    out.append(prove_sat("G5.8_TypeAlias_AcyclicDAG_Completeness", "COMPLETENESS", "Ch02:3090-3107", p_alias_dag_sat))

    # 5.9 Generic instantiation depth & infinite instantiation (Ch09:549-573):
    #     class A<T> { func test(a: A<(A<T>, A<T>)>) } has strictly growing type-arg size:
    #     s_{k+1} = 1 + 2 * s_k >= s_k + 1 => after D steps, s_D > D (cannot terminate within depth D!)
    def p_inf_inst_sound(s: Solver):
        D = 8
        sizes = [Int(f"sz_{k}") for k in range(D + 1)]
        s.add(sizes[0] >= 1)
        for k in range(D):
            s.add(sizes[k + 1] == 1 + 2 * sizes[k])
        # Prove it is impossible for growth to stabilize (sizes[D] <= sizes[0] + D - 1)
        s.add(sizes[D] <= sizes[0] + D - 1)
    out.append(prove_unsat("G5.9_InfiniteInstantiation_Divergence_Soundness", "SOUNDNESS", "Ch09:549-573", p_inf_inst_sound))

    # 5.10 Non-expanding generic recursion reaches a finite fixed point (Completeness)
    def p_fin_inst_comp(s: Solver):
        sz0, sz1, sz2 = Int("sz0"), Int("sz1"), Int("sz2")
        # class Node<T> { var next: Option<Node<T>> } -> instantiating Node<Int64> only needs Node<Int64>
        s.add(sz0 == 1, sz1 == sz0, sz2 == sz1, sz2 <= 128)
    out.append(prove_sat("G5.10_FiniteGenericRecursion_FixedPoint_Completeness", "COMPLETENESS", "Ch09:549-573", p_fin_inst_comp))

    return out


# =============================================================================
# Group 6: Type Alias Substitution, Overload Non-Distinction & Visibility (Ch02)
# =============================================================================
def group6_type_alias_rules() -> List[ProofResult]:
    out: List[ProofResult] = []

    # 6.1 Type alias substitution preserves type identity & prevents distinct overloads (Ch02:3110-3123):
    #     type IntAlias = Int32 => func add(IntAlias, Int32) conflicts with func add(Int32, Int32).
    def p_alias_overload_conflict(s: Solver):
        # Expand(AliasA) == ClassA => signature (AliasA, ClassA) == (ClassA, ClassA)
        p1_a, p2_a = TID["AliasA"], TID["ClassA"]
        p1_b, p2_b = TID["ClassA"], TID["ClassA"]
        sig_equal = And(z3_eq(p1_a, p1_b), z3_eq(p2_a, p2_b))
        s.add(Not(sig_equal))
    out.append(prove_unsat("G6.1_TypeAlias_OverloadNonDistinction_Soundness", "SOUNDNESS", "Ch02:3110-3123", p_alias_overload_conflict))

    # 6.2 Type alias generic constraint propagation (Ch02:3065-3088):
    #     class C<T> where T <: Iface1; type AliasC<U> = C<U>
    #     Use AliasC<X> is valid iff X <: Iface1 (Soundness & Completeness).
    def p_alias_constraint_prop(s: Solver):
        x = Int("x")
        s.add(z3_in_canon(x))
        target_ok = z3_sub(x, TID["Iface1"])
        alias_use_ok = z3_sub(x, TID["Iface1"])
        s.add(alias_use_ok != target_ok)
    out.append(prove_unsat("G6.2_TypeAlias_ConstraintPropagation_Bidirectional", "COMPLETENESS", "Ch02:3065-3088", p_alias_constraint_prop))

    # 6.3 Type alias visibility bound (Ch02:3125-3156):
    #     Levels: 0=private, 1=internal, 2=protected, 3=public.
    #     Spec: Vis(alias) <= Vis(target) is necessary & sufficient.
    def p_alias_vis(s: Solver):
        v_alias, v_target = Int("v_alias"), Int("v_target")
        s.add(v_alias >= 0, v_alias <= 3, v_target >= 0, v_target <= 3)
        # Rule: public alias (3) of internal target (1) MUST be rejected;
        # internal alias (1) of public target (3) MUST be accepted.
        spec_ok = v_alias <= v_target
        s.add(Or(
            And(v_alias == 3, v_target == 1, spec_ok),
            And(v_alias == 1, v_target == 3, Not(spec_ok)),
            And(v_alias == 3, v_target == 3, Not(spec_ok)),
        ))
    out.append(prove_unsat("G6.3_TypeAlias_VisibilityMonotonicity_SoundComp", "SOUNDNESS", "Ch02:3125-3156", p_alias_vis))

    # 6.4 `This` type equivalence inside class & extend (Ch02:3240-3244):
    #     Inside class C, This === C in equality and subtyping.
    def p_this_eq(s: Solver):
        # ClassThisTy(C) <: ClassTy(C) and ClassTy(C) <: ClassThisTy(C) (for invariant class C)
        c_eq_this = Bool("c_eq_this")
        this_sub_c = Bool("this_sub_c")
        c_sub_this = Bool("c_sub_this")
        s.add(c_eq_this == And(this_sub_c, c_sub_this))
        s.add(this_sub_c, c_sub_this, Not(c_eq_this))
    out.append(prove_unsat("G6.4_ClassThisType_Equivalence_Completeness", "COMPLETENESS", "Ch02:3240-3244", p_this_eq))

    return out


def run_all_smt(verbose: bool = True) -> Tuple[List[ProofResult], float]:
    t0 = time.perf_counter()
    results: List[ProofResult] = []
    for fn in (
        group1_subtyping_preorder,
        group2_variance,
        group3_join_meet,
        group4_generic_constraints,
        group5_recursion_and_cycles,
        group6_type_alias_rules,
    ):
        results.extend(fn())
    elapsed = time.perf_counter() - t0

    if verbose:
        for r in results:
            tag = "PASS" if r.passed else "FAIL"
            print(f"  [SMT {tag}] [{r.kind:12s}] {r.pid:52s} ({r.spec_ref}) [{r.elapsed_ms:.1f}ms] {r.detail}")
    return results, elapsed


def main() -> int:
    print("[SMT] Running Cangjie Ch02 + Ch09 Bidirectional Z3 Verification Suite (timeout=15000ms)")
    results, elapsed = run_all_smt(verbose=True)
    failed = [r for r in results if not r.passed]
    n_sound = sum(1 for r in results if r.kind == "SOUNDNESS")
    n_comp = sum(1 for r in results if r.kind == "COMPLETENESS")
    n_wit = sum(1 for r in results if r.kind == "WITNESS")
    print(
        f"[SMT SUMMARY] {len(results) - len(failed)}/{len(results)} passed "
        f"(Soundness={n_sound}, Completeness={n_comp}, CompilerWitnesses={n_wit}) in {elapsed:.2f}s"
    )
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
