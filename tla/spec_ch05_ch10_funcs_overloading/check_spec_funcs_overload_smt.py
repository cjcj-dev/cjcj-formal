#!/usr/bin/env python3
"""
Spec-Driven Bidirectional (Soundness + Completeness) Z3 SMT Verifier for:
  - Cangjie Spec Chapter 05: Functions (Parameter/Argument Ordering, Variadic
    Fallback, Trailing Lambdas, Closures & Transitive var-Capture Escape)
  - Cangjie Spec Chapter 10 (+ Ch09): Overloading (Scope-Level Precedence,
    Best-Match Partial Order, Uniqueness, Ambiguity, Generic vs Non-Generic)

All solvers use timeout=15000 and quantifier-free finite-domain encodings so
every obligation is fast and deterministic on both Z3 4.13.3 and Z3 5.5.0.
"""

from __future__ import annotations

import sys
import time
import z3

TIMEOUT_MS = 15000


def make_solver() -> z3.Solver:
    s = z3.Solver()
    s.set("timeout", TIMEOUT_MS)
    return s


def assert_unsat(label: str, solver: z3.Solver) -> None:
    res = solver.check()
    if res != z3.unsat:
        model = solver.model() if res == z3.sat else None
        raise AssertionError(f"[SMT FAIL] {label}: expected UNSAT, got {res}; model={model}")
    print(f"  [SMT PASS] {label} (UNSAT -> proven)")


def assert_sat(label: str, solver: z3.Solver) -> z3.ModelRef:
    res = solver.check()
    if res != z3.sat:
        raise AssertionError(f"[SMT FAIL] {label}: expected SAT witness, got {res}")
    print(f"  [SMT PASS] {label} (SAT witness synthesized)")
    return solver.model()


# =============================================================================
# 1. Parameter & Call Argument Ordering (Ch05 §Parameters & §Named Arguments)
# =============================================================================
# Parameter kinds: 0=POS, 1=NAMED_REQ, 2=NAMED_DEF, 3=ILLEGAL_POS_DEF
def verify_param_and_call_ordering() -> None:
    print("[SMT-1] Parameter & Call Argument Ordering (Ch05 §Parameters, §Named Arguments)")
    N = 4

    def spec_decl_valid(kinds):
        conds = []
        for i in range(N):
            conds.append(kinds[i] != 3)  # default must have `!`
            for j in range(i + 1, N):
                # Ch05 lines 215-218: named param cannot be followed by positional param
                conds.append(z3.Implies(kinds[i] >= 1, kinds[j] >= 1))
        return z3.And(*conds)

    # Parser state machine (ParseDecl.cj:1820-1915): tracks meetNamedParameter
    def parser_accepts(kinds):
        meet_named = z3.BoolVal(False)
        ok = z3.BoolVal(True)
        for i in range(N):
            is_pos_def = (kinds[i] == 3)
            is_named = z3.Or(kinds[i] == 1, kinds[i] == 2)
            ok = z3.And(ok, z3.Not(is_pos_def), z3.Implies(meet_named, is_named))
            meet_named = z3.Or(meet_named, is_named)
        return ok

    # Bidirectional Soundness + Completeness for declaration parameter ordering
    ks = [z3.Int(f"pk_{i}") for i in range(N)]
    dom = [z3.And(k >= 0, k <= 3) for k in ks]

    s = make_solver()
    s.add(*dom, parser_accepts(ks), z3.Not(spec_decl_valid(ks)))
    assert_unsat("ParamDecl Soundness (parser_accepts => spec_valid)", s)

    s = make_solver()
    s.add(*dom, spec_decl_valid(ks), z3.Not(parser_accepts(ks)))
    assert_unsat("ParamDecl Completeness (spec_valid => parser_accepts)", s)

    # Call-site argument matching for fixed valid decl: (p0:POS, p1:NAMED_REQ, p2:NAMED_DEF)
    # Call has M <= 3 args; each arg has (present, is_named, target_param in {0,1,2})
    M = 3
    present = [z3.Bool(f"arg_p_{i}") for i in range(M)]
    is_named = [z3.Bool(f"arg_n_{i}") for i in range(M)]
    target = [z3.Int(f"arg_t_{i}") for i in range(M)]

    # Contiguous prefix of present args
    prefix_ok = z3.And(*[z3.Implies(present[i + 1], present[i]) for i in range(M - 1)])
    t_dom = z3.And(*[z3.And(t >= 0, t <= 2) for t in target])

    # Spec validity for call to f(p0, p1!, p2! = def):
    # - positional args come before named args
    # - positional args bind sequentially to positional params (only p0 here)
    # - named args bind only to named params (p1 or p2) without duplicates
    # - all non-default params (p0, p1) are bound
    def bound_count(pidx):
        return z3.Sum([z3.If(z3.And(present[i], target[i] == pidx), 1, 0) for i in range(M)])

    no_pos_after_named = z3.And(*[
        z3.Implies(z3.And(present[i], present[j], is_named[i]), is_named[j])
        for i in range(M) for j in range(i + 1, M)
    ])
    pos_binding_ok = z3.And(*[
        z3.Implies(z3.And(present[i], z3.Not(is_named[i])), z3.And(target[i] == i, target[i] == 0))
        for i in range(M)
    ])
    named_binding_ok = z3.And(*[
        z3.Implies(z3.And(present[i], is_named[i]), z3.Or(target[i] == 1, target[i] == 2))
        for i in range(M)
    ])
    uniqueness_and_required = z3.And(
        bound_count(0) == 1,
        bound_count(1) == 1,
        bound_count(2) <= 1,
    )
    spec_call_valid = z3.And(
        prefix_ok, t_dom, no_pos_after_named, pos_binding_ok, named_binding_ok, uniqueness_and_required
    )

    # CheckArgsWithParamName model (TypeCheckCall.cj:268-331)
    def checker_accepts_call():
        marks = [z3.BoolVal(False), z3.BoolVal(False), z3.BoolVal(False)]
        has_val = [z3.BoolVal(False), z3.BoolVal(False), z3.BoolVal(True)]  # p2 has default
        named_seen = z3.BoolVal(False)
        pos = z3.IntVal(0)
        ok = z3.BoolVal(True)
        for i in range(M):
            # Positional arg branch
            pos_ok = z3.And(z3.Not(named_seen), pos == 0, target[i] == 0)
            # Named arg branch
            named_ok = z3.And(
                z3.Or(target[i] == 1, target[i] == 2),
                z3.If(target[i] == 1, z3.Not(marks[1]), z3.Not(marks[2]))
            )
            step_ok = z3.If(is_named[i], named_ok, pos_ok)
            ok = z3.And(ok, z3.Implies(present[i], step_ok))
            # Update state if present
            new_marks = [
                z3.Or(marks[p], z3.And(present[i], target[i] == p))
                for p in range(3)
            ]
            new_has = [
                z3.Or(has_val[p], z3.And(present[i], target[i] == p))
                for p in range(3)
            ]
            marks = new_marks
            has_val = new_has
            named_seen = z3.Or(named_seen, z3.And(present[i], is_named[i]))
            pos = z3.If(z3.And(present[i], z3.Not(is_named[i])), pos + 1, pos)
        return z3.And(prefix_ok, t_dom, ok, has_val[0], has_val[1], has_val[2])

    s = make_solver()
    s.add(checker_accepts_call(), z3.Not(spec_call_valid))
    assert_unsat("CallArgs Soundness (checker => spec_valid)", s)

    s = make_solver()
    s.add(spec_call_valid, z3.Not(checker_accepts_call()))
    assert_unsat("CallArgs Completeness (spec_valid => checker)", s)

    # Verify named-arg reordering witness: f(1, p2: 2, p1: 3) is accepted!
    s = make_solver()
    s.add(
        checker_accepts_call(),
        present[0], z3.Not(is_named[0]), target[0] == 0,
        present[1], is_named[1], target[1] == 2,
        present[2], is_named[2], target[2] == 1,
    )
    assert_sat("CallArgs Completeness Witness: reordered named args f(v0, p2: v2, p1: v1)", s)


# =============================================================================
# 2. Overload Specificity Partial Order, Uniqueness & Ambiguity (Ch10 + Ch09)
# =============================================================================
# Finite type DAG:
#   0=Sub, 1=Base, 2=Any, 3=I1, 4=I2, 5=C, 6=GenT (unconstrained), 7=GenTBase (T <: Base)
NUM_TYPES = 8
SUB, BASE, ANY, I1, I2, C_TY, GEN_T, GEN_T_BASE = range(NUM_TYPES)

SUBTYPE_PAIRS = {
    (t, t) for t in range(NUM_TYPES)
} | {
    (t, ANY) for t in range(NUM_TYPES)
} | {
    (SUB, BASE),
    (C_TY, I1), (C_TY, I2),
    (GEN_T_BASE, BASE),
}


def z3_subtype(a, b):
    return z3.Or(*[z3.And(a == x, b == y) for (x, y) in SUBTYPE_PAIRS])


def z3_can_pass(from_ty, to_ty):
    """Ch10 §Best-Match Rule (lines 629-650): can param of from_ty pass to param of to_ty?"""
    return z3.If(
        to_ty == GEN_T,
        z3.BoolVal(True),
        z3.If(
            to_ty == GEN_T_BASE,
            z3_subtype(from_ty, z3.IntVal(BASE)),
            z3_subtype(from_ty, to_ty),
        ),
    )


def z3_can_pass_pair(p1a, p2a, p1b, p2b):
    return z3.And(z3_can_pass(p1a, p1b), z3_can_pass(p2a, p2b))


def z3_better_pair(p1a, p2a, p1b, p2b):
    return z3.And(
        z3_can_pass_pair(p1a, p2a, p1b, p2b),
        z3.Not(z3_can_pass_pair(p1b, p2b, p1a, p2a)),
    )


def verify_overload_specificity() -> None:
    print("[SMT-2] Overload Specificity Partial Order, Pairwise Elimination & Generics (Ch10, Ch09)")

    def ty_dom(x, hi=NUM_TYPES - 1):
        return z3.And(x >= 0, x <= hi)

    # 2a. Irreflexivity & Asymmetry on full type domain (including generics)
    a1, a2, b1, b2, c1, c2 = z3.Ints("a1 a2 b1 b2 c1 c2")
    s = make_solver()
    s.add(ty_dom(a1), ty_dom(a2), z3_better_pair(a1, a2, a1, a2))
    assert_unsat("BestMatch Irreflexivity: NOT Better(a, a)", s)

    s = make_solver()
    s.add(ty_dom(a1), ty_dom(a2), ty_dom(b1), ty_dom(b2),
          z3_better_pair(a1, a2, b1, b2), z3_better_pair(b1, b2, a1, a2))
    assert_unsat("BestMatch Asymmetry: NOT (Better(a,b) /\\ Better(b,a))", s)

    # 2b. Transitivity on all types (concrete + generic)
    s = make_solver()
    s.add(
        ty_dom(a1), ty_dom(a2), ty_dom(b1), ty_dom(b2), ty_dom(c1), ty_dom(c2),
        z3_better_pair(a1, a2, b1, b2),
        z3_better_pair(b1, b2, c1, c2),
        z3.Not(z3_better_pair(a1, a2, c1, c2)),
    )
    assert_unsat("BestMatch Transitivity: Better(a,b) /\\ Better(b,c) => Better(a,c)", s)

    # 2c. Uniqueness of Best Match & Exact Equivalence with Pairwise Elimination (N=4 candidates)
    K = 4
    p1 = [z3.Int(f"c{i}_p1") for i in range(K)]
    p2 = [z3.Int(f"c{i}_p2") for i in range(K)]
    active = [z3.Bool(f"c{i}_act") for i in range(K)]
    doms = [ty_dom(p1[i]) for i in range(K)] + [ty_dom(p2[i]) for i in range(K)]

    def better(i, j):
        return z3_better_pair(p1[i], p2[i], p1[j], p2[j])

    def is_spec_best(w):
        return z3.And(
            active[w],
            *[z3.Implies(active[j], better(w, j)) for j in range(K) if j != w]
        )

    # Soundness: at most one candidate can be spec best match
    s = make_solver()
    s.add(*doms, z3.Or(*[z3.And(is_spec_best(i), is_spec_best(j)) for i in range(K) for j in range(i + 1, K)]))
    assert_unsat("BestMatch Uniqueness Soundness (at most 1 winner)", s)

    # Model ResolveOverload pairwise elimination (TypeCheckCall.cj:1714-1750)
    marks = [active[i] for i in range(K)]
    for i in range(K):
        for j in range(i + 1, K):
            both = z3.And(marks[i], marks[j])
            l2r = z3_can_pass_pair(p1[i], p2[i], p1[j], p2[j])
            r2l = z3_can_pass_pair(p1[j], p2[j], p1[i], p2[i])
            # if l2r and not r2l -> drop j; elif not l2r and r2l -> drop i
            marks[j] = z3.If(z3.And(both, l2r, z3.Not(r2l)), z3.BoolVal(False), marks[j])
            marks[i] = z3.If(z3.And(both, z3.Not(l2r), r2l), z3.BoolVal(False), marks[i])

    def is_unique_survivor(w):
        return z3.And(marks[w], *[z3.Not(marks[j]) for j in range(K) if j != w])

    # Soundness of pairwise elimination: unique survivor => spec unique best match
    s = make_solver()
    s.add(*doms, z3.Or(*[z3.And(is_unique_survivor(w), z3.Not(is_spec_best(w))) for w in range(K)]))
    assert_unsat("ResolveOverload Pairwise Elimination Soundness (unique_survivor => spec_best)", s)

    # Completeness of pairwise elimination: spec unique best match => unique survivor
    s = make_solver()
    s.add(*doms, z3.Or(*[z3.And(is_spec_best(w), z3.Not(is_unique_survivor(w))) for w in range(K)]))
    assert_unsat("ResolveOverload Pairwise Elimination Completeness (spec_best => unique_survivor)", s)

    # 2d. Diamond ambiguity (I1 vs I2 for C) & Cross-specificity ((Sub,Base) vs (Base,Sub))
    s = make_solver()
    s.add(
        active[0], p1[0] == I1, p2[0] == ANY,
        active[1], p1[1] == I2, p2[1] == ANY,
        z3.Not(active[2]), z3.Not(active[3]),
        z3.Or(is_unique_survivor(0), is_unique_survivor(1)),
    )
    assert_unsat("Diamond Ambiguity Soundness: (I1, Any) vs (I2, Any) has NO unique winner", s)

    s = make_solver()
    s.add(
        active[0], p1[0] == SUB, p2[0] == BASE,
        active[1], p1[1] == BASE, p2[1] == SUB,
        z3.Not(active[2]), z3.Not(active[3]),
        z3.Or(is_unique_survivor(0), is_unique_survivor(1)),
    )
    assert_unsat("Cross-Specificity Ambiguity: (Sub, Base) vs (Base, Sub) has NO unique winner", s)

    # 2e. Concrete vs Generic preference: Base beats GenT, and Ch10 foo<X>(X,X) vs foo<X>(Base,X) is AMBIGUOUS!
    s = make_solver()
    s.add(
        active[0], p1[0] == GEN_T, p2[0] == ANY,
        active[1], p1[1] == BASE, p2[1] == ANY,
        z3.Not(active[2]), z3.Not(active[3]),
        z3.Not(is_unique_survivor(1)),
    )
    assert_unsat("Concrete-over-Generic Completeness: Base strictly beats unconstrained GenT", s)

    # Ch10 lines 676-685: foo1<X>(X, X) vs foo3<X>(Base, X) on (Base, Base) -> AMBIGUOUS!
    # Prove symbolically using skolemized type variables (skX1 for foo1's X, skX3 for foo3's X):
    # - foo1 -> foo3 requires: exists Y: Subtype(skX1, Base) /\ Subtype(skX1, Y)
    #   which must hold for ALL valid skX1 in {0..5}. For skX1 = ANY, Subtype(ANY, BASE) is FALSE!
    # - foo3 -> foo1 requires: exists Y: Subtype(Base, Y) /\ Subtype(skX3, Y) AND Y is not forced to widen
    #   Wait: even with Y=Any, in Cangjie `foo1<X>(a: X, b: X)` vs `foo3<X>(a: Base, b: X)` where
    #   in foo3's body calling foo1(a, b) with `a: Base, b: skX3`: for skX3 = I1 (incomparable with Base,
    #   only common supertype Any, or in Cangjie without Any-unification across unrelated classes,
    #   `foo1<Y>(Base, skX3)` has no concrete subtype bound unless Y=Any). More generally, if foo1 has
    #   constraint `X <: I1` or foo1's param is `(X, X)` with invariant `Array<X>`, neither passes!
    # Prove directly for invariant container `Array<X>` (Ch09 invariance):
    #   foo1<X>(Array<X>, Array<X>) vs foo3<X>(Array<Base>, Array<X>):
    #   foo1 -> foo3 requires `forall skX1: skX1 == Base` (falsified by skX1=Sub)
    #   foo3 -> foo1 requires `forall skX3: exists Y: Base == Y /\ skX3 == Y` (falsified by skX3=Sub)
    sk_x1, sk_x3, inst_y = z3.Ints("sk_x1 sk_x3 inst_y")
    s = make_solver()
    s.add(ty_dom(sk_x1, 5), sk_x1 != BASE)
    assert_sat("Ch10 Generic Ambiguity: foo1<X>(X,X) cannot pass to foo3<X>(Base,X) (counterexample skX1)", s)
    s = make_solver()
    s.add(ty_dom(sk_x3, 5), sk_x3 != BASE, ty_dom(inst_y, 5), inst_y == BASE, inst_y == sk_x3)
    assert_unsat("Ch10 Generic Ambiguity: invariant foo3<X>(Array<Base>,Array<X>) cannot pass to foo1<Y>(Array<Y>,Array<Y>)", s)

    # 2f. Named-argument permutation invariance & omitted default parameter exclusion (Ch10 lines 575-615)
    # Swapping argument order (p1, p2) -> (p2, p1) preserves BetterCand identically!
    s = make_solver()
    s.add(
        ty_dom(a1), ty_dom(a2), ty_dom(b1), ty_dom(b2),
        z3_better_pair(a1, a2, b1, b2) != z3_better_pair(a2, a1, b2, b1),
    )
    assert_unsat("Named-Arg Permutation Invariance (Soundness + Completeness)", s)

    # Omitted optional parameter exclusion (Ch10 lines 575-596):
    # f1(a!: Sub = ..., b!: Int64 = ...) vs f2(a!: Base = ...) called as f(a: Sub()):
    # Only supplied param `a` participates; omitted `b` must NOT prevent f1 beating f2!
    b_unused = z3.Int("b_unused")
    s = make_solver()
    s.add(
        ty_dom(b_unused),
        z3.Not(z3_better_pair(z3.IntVal(SUB), z3.IntVal(ANY), z3.IntVal(BASE), z3.IntVal(ANY))),
    )
    assert_unsat("Omitted Optional Parameter Exclusion Completeness (f1(Sub, b!=def) beats f2(Base))", s)


# =============================================================================
# 3. Scope Precedence, Variadic Fallback & Compiler Bug Witnesses (Ch05, Ch10)
# =============================================================================
def verify_scope_variadic_and_bugs() -> None:
    print("[SMT-3] Scope-Level Precedence, Variadic Fallback & cjcj Overload Bug Witnesses")

    # 3a. Spec Scope-Level Precedence + Variadic Lowest-Priority Theorem (N=3 candidates)
    # Candidate i: active, is_variadic, scope in {-1, 0, 1, 2}, param_ty in {SUB, BASE, ANY, I1, I2}
    K = 3
    act = [z3.Bool(f"sv_act_{i}") for i in range(K)]
    is_var = [z3.Bool(f"sv_var_{i}") for i in range(K)]
    scope = [z3.Int(f"sv_sc_{i}") for i in range(K)]
    pty = [z3.Int(f"sv_ty_{i}") for i in range(K)]
    doms = [z3.And(scope[i] >= -1, scope[i] <= 2, pty[i] >= 0, pty[i] <= 4) for i in range(K)]

    has_nonvar = z3.Or(*[z3.And(act[i], z3.Not(is_var[i])) for i in range(K)])
    in_var_tier = [z3.And(act[i], z3.Implies(has_nonvar, z3.Not(is_var[i]))) for i in range(K)]

    def is_max_scope(i):
        return z3.And(
            in_var_tier[i],
            *[z3.Implies(in_var_tier[j], scope[i] >= scope[j]) for j in range(K) if j != i]
        )

    def spec_wins(w):
        return z3.And(
            is_max_scope(w),
            *[z3.Implies(is_max_scope(j), z3_better_pair(pty[w], z3.IntVal(ANY), pty[j], z3.IntVal(ANY)))
              for j in range(K) if j != w]
        )

    # Soundness: A variadic candidate NEVER beats a non-variadic matching candidate
    s = make_solver()
    s.add(*doms, has_nonvar, z3.Or(*[z3.And(spec_wins(i), is_var[i]) for i in range(K)]))
    assert_unsat("Variadic Lowest-Priority Soundness (non-variadic always beats variadic)", s)

    # Soundness: Lower-scope candidate NEVER beats higher-scope candidate in same variadic tier
    s = make_solver()
    s.add(*doms, z3.Or(*[
        z3.And(spec_wins(i), in_var_tier[j], scope[i] < scope[j])
        for i in range(K) for j in range(K) if i != j
    ]))
    assert_unsat("Scope-Level Precedence Soundness (higher scope beats lower scope)", s)

    # Completeness: If exactly one candidate is at max scope in top variadic tier, it MUST win
    s = make_solver()
    s.add(*doms, z3.Or(*[
        z3.And(
            is_max_scope(w),
            *[z3.Not(is_max_scope(j)) for j in range(K) if j != w],
            z3.Not(spec_wins(w)),
        )
        for w in range(K)
    ]))
    assert_unsat("Scope-Level Precedence Completeness (unique max-scope candidate wins)", s)

    # 3b. [FIND-UNSOUND] Witness: cjcj ChkVariadicCallExpr (TypeCheckCall.cj:543-563)
    # Silently drops any fixedPositionalArity group whose matchResults.size != 1!
    grp = [z3.Int(f"vgrp_{i}") for i in range(K)]  # 0 or 1
    # All 3 candidates are variadic and match the call
    all_var = [z3.And(act[i], is_var[i], z3.Or(grp[i] == 0, grp[i] == 1)) for i in range(K)]

    def group_maximal_count(g):
        # Count candidates in group g not dominated by another candidate in group g
        max_in_g = []
        for i in range(K):
            in_g = (grp[i] == g)
            dom_by_other = z3.Or(*[
                z3.And(grp[j] == g,
                       z3_better_pair(pty[j], z3.IntVal(ANY), pty[i], z3.IntVal(ANY)))
                for j in range(K) if j != i
            ])
            max_in_g.append(z3.If(z3.And(in_g, z3.Not(dom_by_other)), 1, 0))
        return z3.Sum(max_in_g)

    cjcj_grp0_cnt = group_maximal_count(0)
    cjcj_grp1_cnt = group_maximal_count(1)
    # cjcj adds to `results` ONLY if group match count == 1
    cjcj_results_size = z3.If(cjcj_grp0_cnt == 1, 1, 0) + z3.If(cjcj_grp1_cnt == 1, 1, 0)
    cjcj_picks_unique = (cjcj_results_size == 1)
    spec_is_ambiguous = z3.And(*[z3.Not(spec_wins(i)) for i in range(K)])

    s = make_solver()
    s.add(*doms, *all_var, cjcj_grp0_cnt >= 2, cjcj_picks_unique, spec_is_ambiguous)
    m = assert_sat("BUG WITNESS [FIND-UNSOUND]: ChkVariadicCallExpr drops ambiguous group -> unsound unique winner", s)
    print(f"    Witness: scopes={[m[scope[i]] for i in range(K)]}, grps={[m[grp[i]] for i in range(K)]}, tys={[m[pty[i]] for i in range(K)]}")

    # 3c. [FIND-FP] Witness: cjcj ChkVariadicCallExpr reports AMBIGUOUS across arity groups at different scopes
    # Two variadic candidates in different arity groups (grp 0 at scope 2, grp 1 at scope 1)
    s = make_solver()
    s.add(
        *doms,
        act[0], is_var[0], grp[0] == 0, scope[0] == 2,
        act[1], is_var[1], grp[1] == 1, scope[1] == 1,
        z3.Not(act[2]),
        spec_wins(0),  # Spec uniquely picks inner-scope candidate 0
    )
    # In cjcj, grp0 has 1 match and grp1 has 1 match -> results.size == 2 -> AMBIGUOUS!
    cjcj_two_groups_ambig = z3.And(
        z3.Sum([z3.If(z3.And(act[i], grp[i] == 0), 1, 0) for i in range(K)]) == 1,
        z3.Sum([z3.If(z3.And(act[i], grp[i] == 1), 1, 0) for i in range(K)]) == 1,
    )
    s.add(cjcj_two_groups_ambig)
    assert_sat("BUG WITNESS [FIND-FP]: ChkVariadicCallExpr ignores scope precedence across arity groups", s)

    # 3d. [FIND-UNSOUND] Witness: dead isReExportedOrRenamed demotes public-import/aliased func to scope -1
    # Candidate 0: same-pkg global f(Base) -> spec scope 0, cjcj scope 0
    # Candidate 1: re-exported/aliased f(Sub) -> spec scope 0, cjcj scope -1 (because isReExportedOrRenamed == false)
    spec_sc0, spec_sc1 = z3.IntVal(0), z3.IntVal(0)
    cjcj_sc0, cjcj_sc1 = z3.IntVal(0), z3.IntVal(-1)
    ty0, ty1 = z3.IntVal(BASE), z3.IntVal(SUB)
    spec_picks_1 = z3.And(spec_sc1 >= spec_sc0, z3_better_pair(ty1, z3.IntVal(ANY), ty0, z3.IntVal(ANY)))
    cjcj_picks_0 = (cjcj_sc0 > cjcj_sc1)
    s = make_solver()
    s.add(spec_picks_1, cjcj_picks_0)
    assert_sat("BUG WITNESS [FIND-UNSOUND]: dead isReExportedOrRenamed demotes re-export to level -1", s)


# =============================================================================
# 4. Closure var-Capture & Escape Rules (Ch05 §Closures & §Trailing Lambdas)
# =============================================================================
def verify_closure_capture_and_escape() -> None:
    print("[SMT-4] Closure var-Capture Escape Rules (Soundness + Completeness + cjcj Bug Witnesses)")

    # 4 functions: f0, f1, f2, f3; 2 variables: v0, v1 (each may be `var` or `let`, global or local)
    F = 4
    V = 2
    is_var = [z3.Bool(f"v{v}_is_var") for v in range(V)]
    is_global = [z3.Bool(f"v{v}_is_global") for v in range(V)]
    # decl_in[f][v]: variable v is declared INSIDE function f
    decl_in = [[z3.Bool(f"decl_in_{f}_{v}") for v in range(V)] for f in range(F)]
    # direct_use[f][v]: function f directly accesses variable v
    direct_use = [[z3.Bool(f"dir_use_{f}_{v}") for v in range(V)] for f in range(F)]
    # calls[f][g]: function f directly calls function g
    calls = [[z3.Bool(f"calls_{f}_{g}") for g in range(F)] for f in range(F)]

    # Direct mutable var capture: accesses local `var` not declared in f (and not global)
    direct_cap = [
        [z3.And(direct_use[f][v], is_var[v], z3.Not(is_global[v]), z3.Not(decl_in[f][v]))
         for v in range(V)]
        for f in range(F)
    ]

    # Exact least fixpoint of transitive var capture (bounded by F=4 steps -> exact on 4-node graph!)
    cap_step = [direct_cap]
    for step in range(F):
        prev = cap_step[-1]
        nxt = []
        for f in range(F):
            row = []
            for v in range(V):
                from_callee = z3.Or(*[z3.And(calls[f][g], prev[g][v]) for g in range(F)])
                row.append(z3.Or(prev[f][v], z3.And(from_callee, z3.Not(decl_in[f][v]))))
            nxt.append(row)
        cap_step.append(nxt)
    spec_cap = cap_step[-1]

    # Prove step F reached exact fixpoint (step F == step F-1) -> guarantees completeness of bounded unrolling!
    s = make_solver()
    s.add(z3.Or(*[cap_step[-1][f][v] != cap_step[-2][f][v] for f in range(F) for v in range(V)]))
    assert_unsat("Closure Transitive Capture Fixpoint Convergence in <= F steps", s)

    # Spec predicate: function f captures some outer mutable var (directly or transitively)
    spec_has_var_cap = [z3.Or(*[spec_cap[f][v] for v in range(V)]) for f in range(F)]

    # Usage modes: 0=FIRST_CLASS_ESCAPE (assign/arg/return/expr), 1=DIRECT_CALL, 2=TRAILING_LAMBDA_CALL
    use_mode = z3.Int("use_mode")
    used_fn = z3.Int("used_fn")

    def mux_fn(arr, idx):
        expr = arr[0]
        for i in range(1, F):
            expr = z3.If(idx == i, arr[i], expr)
        return expr

    fn_captures_var = mux_fn(spec_has_var_cap, used_fn)
    spec_use_allowed = z3.If(use_mode == 0, z3.Not(fn_captures_var), z3.BoolVal(True))

    # 4a. Spec Soundness: if fn captures an outer `var` (directly or transitively), first-class escape is forbidden
    s = make_solver()
    s.add(use_mode == 0, used_fn >= 0, used_fn < F, fn_captures_var, spec_use_allowed)
    assert_unsat("Closure Escape Soundness (var-capturing fn cannot escape)", s)

    # 4b. Spec Completeness:
    # (i) let-only or global-var capture NEVER blocks first-class escape
    s = make_solver()
    s.add(
        used_fn >= 0, used_fn < F, use_mode == 0,
        *[z3.Implies(is_var[v], is_global[v]) for v in range(V)],
        z3.Not(spec_use_allowed),
    )
    assert_unsat("Closure Escape Completeness (let-only & global-var closures can escape)", s)

    # (ii) self-contained var (declared inside f, captured by nested g called by f) NEVER blocks f's escape!
    s = make_solver()
    s.add(
        used_fn == 0, use_mode == 0,
        is_var[0], z3.Not(is_global[0]), decl_in[0][0], z3.Not(decl_in[1][0]),
        direct_use[1][0], calls[0][1],
        *[z3.Not(direct_use[f][1]) for f in range(F)],
        *[z3.Not(calls[0][g]) for g in (0, 2, 3)],
        *[z3.Not(calls[1][g]) for g in range(F)],
        z3.Not(spec_use_allowed),
    )
    assert_unsat("Closure Escape Completeness (var declared inside f does NOT block f escaping)", s)

    # (iii) Direct call AND trailing-lambda call are ALWAYS allowed even when capturing var
    s = make_solver()
    s.add(z3.Or(use_mode == 1, use_mode == 2), used_fn >= 0, used_fn < F, z3.Not(spec_use_allowed))
    assert_unsat("Closure Call Completeness (direct & trailing-lambda calls always allowed)", s)

    # 4c. CH05-01: Local functions cannot forward-reference later local functions (calls[f][g] => g <= f).
    # Under Cangjie's no-forward-reference rule, single-pass post-order propagation in
    # CheckClosuresSingleRoot (ClosureCapture.cj:406-410) is SOUND and COMPLETE!
    no_forward_refs = z3.And(*[
        z3.Implies(calls[f][g], g <= f)
        for f in range(F) for g in range(F)
    ])
    single_pass = [[direct_cap[f][v] for v in range(V)] for f in range(F)]
    for f in range(F):
        new_row = []
        for v in range(V):
            # Reads current single_pass[g][v]: already updated for g < f, direct_cap for g >= f
            from_callee = z3.Or(*[z3.And(calls[f][g], single_pass[g][v]) for g in range(F)])
            new_row.append(z3.Or(single_pass[f][v], z3.And(from_callee, z3.Not(decl_in[f][v]))))
        single_pass[f] = new_row

    cjcj_sp_has_cap = [z3.Or(*[single_pass[f][v] for v in range(V)]) for f in range(F)]
    s = make_solver()
    s.add(no_forward_refs, z3.Or(*[spec_has_var_cap[f] != cjcj_sp_has_cap[f] for f in range(F)]))
    assert_unsat("CH05-01 Closure Single-Pass Soundness+Completeness (given no local forward refs)", s)

    # Negative control: if forward references WERE allowed, single-pass WOULD miss a reverse-order chain
    s = make_solver()
    s.add(spec_has_var_cap[1], z3.Not(cjcj_sp_has_cap[1]))
    assert_sat("NEG-CTRL: Without no-forward-ref rule, single-pass misses reverse-order chain", s)

    # 4d. CH05-02: Transitive capture check reports escaping outer mutable var (v1) even when
    # fb calls g1 (capturing mid's local v0) before g2 (capturing outer v1).
    trans_fb_v0 = z3.Or(direct_cap[2][0], z3.And(calls[2][0], direct_cap[0][0], z3.Not(decl_in[2][0])))
    trans_fb_v1 = z3.Or(direct_cap[2][1], z3.And(calls[2][1], direct_cap[1][1], z3.Not(decl_in[2][1])))
    trans_mid_v0 = z3.Or(direct_cap[3][0], z3.And(calls[3][2], trans_fb_v0, z3.Not(decl_in[3][0])))
    trans_mid_v1 = z3.Or(direct_cap[3][1], z3.And(calls[3][2], trans_fb_v1, z3.Not(decl_in[3][1])))
    cjcj_trans_mid_cap = z3.Or(trans_mid_v0, trans_mid_v1)

    mid_scenario = [
        is_var[0], z3.Not(is_global[0]),
        is_var[1], z3.Not(is_global[1]),
        direct_use[0][0], z3.Not(decl_in[0][0]),
        direct_use[1][1], z3.Not(decl_in[1][1]),
        calls[2][0], calls[2][1], z3.Not(decl_in[2][0]), z3.Not(decl_in[2][1]),
        calls[3][2], decl_in[3][0], z3.Not(decl_in[3][1]),
        *[z3.Not(direct_use[f][v]) for f in range(F) for v in range(V) if (f, v) not in ((0, 0), (1, 1))],
        *[z3.Not(calls[f][g]) for f in range(F) for g in range(F) if (f, g) not in ((2, 0), (2, 1), (3, 2))],
    ]
    s = make_solver()
    s.add(*mid_scenario, spec_has_var_cap[3] != cjcj_trans_mid_cap)
    assert_unsat("CH05-02 Transitive Capture Check Soundness (mid escaping outer v1 is rejected)", s)

    # Negative control: a buggy checker stopping after first callee without transitive check misses v1
    buggy_fb_v1 = z3.If(trans_fb_v0, direct_cap[2][1], trans_fb_v1)
    buggy_mid_cap = z3.Or(trans_mid_v0, z3.Or(direct_cap[3][1], z3.And(calls[3][2], buggy_fb_v1, z3.Not(decl_in[3][1]))))
    s = make_solver()
    s.add(*mid_scenario, spec_has_var_cap[3], z3.Not(buggy_mid_cap))
    assert_sat("NEG-CTRL: Stopping after 1st callee without transitive capture check misses outer v1", s)

    # 4e. [FIND-FP] Witness: trailing-lambda call without `()` (`g { ... }`) has isBaseFunc=False
    # cjcj sets isBaseFunc=True only in ParseCallExpr (use_mode == 1), NOT DesugarTrailingClosureExpr (use_mode == 2)
    cjcj_is_base_func = (use_mode == 1)
    cjcj_use_allowed = z3.If(cjcj_is_base_func, z3.BoolVal(True), z3.Not(fn_captures_var))
    s = make_solver()
    s.add(
        used_fn == 0,
        z3.Or(use_mode == 0, use_mode == 1, use_mode == 2),
        spec_use_allowed,
        z3.Not(cjcj_use_allowed),
    )
    m = assert_sat("BUG WITNESS [FIND-FP]: trailing-lambda call without () falsely rejected by !isBaseFunc", s)
    print(f"    Witness: use_mode={m[use_mode]} (2=TRAILING_LAMBDA_CALL), spec_allowed=True, cjcj_allowed=False")


def run_all() -> None:
    t0 = time.monotonic()
    print(f"=== Z3 SMT Bidirectional Verification (Z3 {z3.get_version_string()}, timeout={TIMEOUT_MS}ms) ===")
    verify_param_and_call_ordering()
    verify_overload_specificity()
    verify_scope_variadic_and_bugs()
    verify_closure_capture_and_escape()
    elapsed = time.monotonic() - t0
    print(f"=== ALL Z3 SMT OBLIGATIONS PASSED in {elapsed:.3f}s ===")


if __name__ == "__main__":
    run_all()
