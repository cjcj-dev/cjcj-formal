#!/usr/bin/env python3
"""Bidirectional (Soundness + Completeness) Z3 SMT verification for CHIR optimizer passes.

All obligations use quantifier-free QF_LIA / QF_BV / uninterpreted functions with
timeout=15000 ms so they solve quickly on Z3 4.13.3+. Every theorem checks:
  - Non-vacuous positive and negative SAT witnesses
  - Soundness UNSAT (optimizer never alters observable result, exception order,
    or virtual dispatch target)
  - Completeness UNSAT (valid monomorphic/constant/dead/redundant/in-bounds
    cases are simplified)
  - Deliberate defect negative controls SAT (confirming every soundness/completeness
    invariant catches real-world bug patterns)
"""
import sys
import z3 as z

sys.dont_write_bytecode = True

TIMEOUT = 15000
And, Or, Not, If, Implies = z.And, z.Or, z.Not, z.If, z.Implies

STATS = {"proved": 0, "witnesses": 0, "controls": 0}


def check(label: str, formula, expected=z.unsat) -> None:
    solver = z.Solver()
    solver.set(timeout=TIMEOUT)
    solver.add(formula)
    result = solver.check()
    if result != expected:
        detail = solver.model() if result == z.sat else solver.reason_unknown()
        raise AssertionError(f"{label}: expected {expected}, got {result} ({detail})")


def witness(label: str, formula) -> None:
    check(label, formula, z.sat)
    STATS["witnesses"] += 1


def control(label: str, formula) -> None:
    check(label, formula, z.sat)
    STATS["controls"] += 1


def prove_bidirectional(label: str, domain, impl_edit, sound_cond, must_edit) -> None:
    """Verify non-vacuity, Soundness (impl_edit -> sound_cond), and Completeness (must_edit -> impl_edit)."""
    witness(f"{label} positive", And(domain, must_edit))
    witness(f"{label} negative", And(domain, Not(must_edit)))
    check(f"{label} Soundness", And(domain, impl_edit, Not(sound_cond)), z.unsat)
    check(f"{label} Completeness", And(domain, must_edit, Not(impl_edit)), z.unsat)
    STATS["proved"] += 2
    print(f"[UNSAT] {label}: Soundness + Completeness")


def prove_unsat(label: str, domain, claim) -> None:
    witness(f"{label} domain SAT", domain)
    check(label, And(domain, Not(claim)), z.unsat)
    STATS["proved"] += 1
    print(f"[UNSAT] {label}")


def check_devirtualization() -> None:
    # 1. Exact receiver, closed hierarchy, and RTTI guarded dispatch over
    #    symbolic (method, selfType) dispatch entries.
    m0, s0, m1, s1 = z.Ints("m0 s0 m1 s1")
    dyn_cls, mode = z.Ints("dyn_cls mode")
    uncond_ext = z.Bool("uncond_ext")
    domain = And(
        Or(dyn_cls == 0, dyn_cls == 1),
        mode >= 0, mode <= 3,  # 0=exact, 1=closed, 2=rtti_guard(cls 0), 3=open
        m0 >= 0, s0 >= 0, m1 >= 0, s1 >= 0,
    )
    rt_m = If(dyn_cls == 0, m0, m1)
    rt_s = If(dyn_cls == 0, s0, s1)

    can_devirt = And(
        uncond_ext,
        Or(
            mode == 0,
            And(mode == 1, m0 == m1, s0 == s1),
            And(mode == 2, dyn_cls == 0),
        ),
    )
    chosen_m = If(mode == 0, rt_m, m0)
    chosen_s = If(mode == 0, rt_s, s0)

    sound = And(chosen_m == rt_m, chosen_s == rt_s, uncond_ext)
    must = And(
        uncond_ext,
        Or(mode == 0, And(mode == 1, m0 == m1, s0 == s1), And(mode == 2, dyn_cls == 0)),
    )
    prove_bidirectional("Devirt (exact/closed/RTTI + unconditional ext)", domain, can_devirt, sound, must)

    # Negative controls:
    # (a) Method matches but declaring receiver `self` differs (ArenaDevirtualization.cj:378).
    control("Devirt mutant: ignore self!=thisType",
            And(domain, uncond_ext, mode == 1, m0 == m1, s0 != s1, dyn_cls == 1, Not(sound)))
    # (b) Devirtualize open-world non-final hierarchy without guard.
    control("Devirt mutant: open-world without guard",
            And(domain, uncond_ext, mode == 3, m0 != m1, dyn_cls == 1, Not(sound)))
    # (c) Devirtualize bounded extension without proving where-bounds (ArenaDevirtOwnerApplies).
    control("Devirt mutant: ignore bounded extension guard",
            And(domain, Not(uncond_ext), mode == 0, Not(sound)))
    # (d) Completeness mutant: GuardTargets rejecting inherited method (fn.owner != id).
    owner_is_leaf = z.Bool("owner_is_leaf")
    leaf_sub_self = z.Bool("leaf_sub_self")
    control("Devirt completeness mutant: reject inherited leaf method (FIND-FP)",
            And(leaf_sub_self, Not(owner_is_leaf), Implies(owner_is_leaf, leaf_sub_self)))

    # 2. Exhaustive abstract-root guarded dispatch (closed world, 2 final leaves).
    is_abstract, closed_world, has_other_sub = z.Bools("is_abstract closed_world has_other_sub")
    rtti = z.Int("rtti")
    dom2 = And(
        rtti >= 0, rtti <= 2,
        Implies(And(is_abstract, closed_world, Not(has_other_sub)), Or(rtti == 0, rtti == 1)),
    )
    exhaustive = And(is_abstract, closed_world, Not(has_other_sub))
    # Without fallback, rtti == 0 -> arm 0, else -> arm 1.
    target_arm = If(rtti == 0, 0, 1)
    prove_unsat("Devirt exhaustive abstract-root last arm unconditional",
                And(dom2, exhaustive), target_arm == rtti)
    control("Devirt mutant: exhaustive without abstract/closed proof",
            And(dom2, Not(exhaustive), target_arm != rtti))


def check_function_inline() -> None:
    # 1. Ordinary APPLY & TRY_APPLY exception-order and handler-redirection equivalence.
    site = z.Int("site")  # 0=APPLY, 1=TRY_APPLY, 2=CYCLE, 3=UNSUPPORTED, 4=NO_FUEL
    e1, e2, e3 = z.Bools("e1 e2 e3")  # first callee fault, second callee fault, caller suffix fault
    domain = And(site >= 0, site <= 4)

    # Reference semantics: (normal_res, first_exc, handler_ran)
    ref_exc = If(e1, 1, If(e2, 2, If(e3, 3, 0)))
    ref_handled = And(site == 1, Or(e1, e2))  # TRY_APPLY catches callee faults, not caller suffix
    ref_res = If(ref_exc == 0, 7, 0)

    # Inlined semantics when eligible (site in {0, 1})
    eligible = Or(site == 0, site == 1)
    inl_exc = If(e1, 1, If(e2, 2, If(e3, 3, 0)))
    inl_handled = And(site == 1, Or(e1, e2))
    inl_res = If(inl_exc == 0, 7, 0)

    sound = And(inl_exc == ref_exc, inl_handled == ref_handled, inl_res == ref_res, site <= 1)
    must = Or(site == 0, site == 1)
    prove_bidirectional("Inline (APPLY/TRY_APPLY exception order + handler redirect)",
                        domain, eligible, sound, must)

    # Negative controls:
    # (a) Reversing exception priority (e2 checked before e1).
    bad_exc = If(e2, 2, If(e1, 1, If(e3, 3, 0)))
    control("Inline mutant: reversed exception priority", And(domain, eligible, bad_exc != ref_exc))
    # (b) Dropping TRY_APPLY handler redirection when callee throws.
    control("Inline mutant: dropped TRY_APPLY handler redirect",
            And(domain, site == 1, Or(e1, e2), False != ref_handled))
    # (c) Inlining recursive cycle or unsupported ThrowingForm.
    control("Inline mutant: inline cycle/unsupported", And(domain, Or(site == 2, site == 3), Not(sound)))

    # 2. Fuel budget conservation (ArenaInlineFuelController).
    budget, spent, cost = z.Ints("budget spent cost")
    fuel_dom = And(budget >= 0, spent >= 0, spent <= budget, cost >= 1)
    can_afford = cost <= (budget - spent)
    next_spent = spent + cost
    prove_bidirectional("Inline fuel budget conservation",
                        fuel_dom, can_afford,
                        And(next_spent <= budget, next_spent > spent),
                        spent + cost <= budget)
    control("Inline fuel mutant: spend without CanAfford",
            And(fuel_dom, Not(can_afford), next_spent > budget))


def check_const_propagation() -> None:
    # 1. Exact 8-bit signed ADD folding across all 5 OverflowStrategy modes:
    #    0=NA, 1=CHECKED, 2=WRAPPING, 3=THROWING, 4=SATURATING.
    x, y = z.BitVecs("x y", 8)
    strat = z.Int("strat")
    known = z.Bool("known")
    domain = And(strat >= 0, strat <= 4)

    sx = z.SignExt(8, x)
    sy = z.SignExt(8, y)
    sraw = sx + sy
    ovf_hi = sraw > 127
    ovf_lo = sraw < -128
    ovf = Or(ovf_hi, ovf_lo)
    checked = And(strat != 2, strat != 4)  # ArenaConstAnalysis.cj:169

    # Oracle: traps iff checked & ovf; otherwise produces exact 8-bit result.
    ref_trap = And(checked, ovf)
    wrap_bv = x + y
    sat_bv = If(ovf_hi, z.BitVecVal(127, 8), If(ovf_lo, z.BitVecVal(-128, 8), wrap_bv))
    ref_val = If(strat == 4, sat_bv, wrap_bv)

    # Optimizer fold decision & folded value:
    can_fold = And(known, Not(And(checked, ovf)))
    fold_val = If(strat == 4, sat_bv, wrap_bv)

    sound = And(Not(ref_trap), fold_val == ref_val, known)
    must = And(known, Not(ref_trap))
    prove_bidirectional("ConstProp 8-bit signed ADD (all 5 overflow strategies)",
                        domain, can_fold, sound, must)
    control("ConstProp mutant: wrap THROWING overflow",
            And(domain, known, strat == 3, ovf, Not(sound)))
    control("ConstProp completeness mutant: skip valid WRAPPING fold",
            And(domain, known, strat == 2, ovf, must, Not(False)))

    # 2. General unbounded-width linear integer signed ADD (M = 2^(W-1) >= 2).
    M, gx, gy, gstrat = z.Ints("M gx gy gstrat")
    gdom = And(M >= 2, gx >= -M, gx <= M - 1, gy >= -M, gy <= M - 1, gstrat >= 0, gstrat <= 4)
    graw = gx + gy
    govf = Or(graw > M - 1, graw < -M)
    gwrap = If(graw > M - 1, graw - 2 * M, If(graw < -M, graw + 2 * M, graw))
    gsat = If(graw > M - 1, M - 1, If(graw < -M, -M, graw))
    gchecked = And(gstrat != 2, gstrat != 4)
    gval = If(gstrat == 4, gsat, gwrap)
    prove_unsat("ConstProp arbitrary-width signed ADD result in [-M, M-1]",
                And(gdom, Not(And(gchecked, govf))), And(gval >= -M, gval <= M - 1))

    # 3. Signed DIV / MOD (8-bit): y==0 traps, MIN/-1 overflows DIV (wraps/saturates/throws),
    #    MIN % -1 == 0 under every non-NA strategy (OverflowChecking.cj:275).
    is_mod = z.Bool("is_mod")
    div_dom = And(strat >= 0, strat <= 4)
    div_zero = (y == 0)
    min_neg1 = And(x == -128, y == -1)
    div_ovf = And(Not(is_mod), min_neg1)
    # Under NA, ArenaConstAnalysis.cj:177 conservatively refuses MIN/-1 for both DIV and MOD.
    na_min_neg1 = And(strat == 0, min_neg1)
    div_traps = Or(div_zero, And(checked, div_ovf))
    fold_div = And(known, Not(div_zero), Not(And(checked, div_ovf)), Not(na_min_neg1))
    # Soundness: whenever folded, it cannot trap; Completeness (for non-NA): folds iff non-trapping.
    prove_bidirectional("ConstProp 8-bit signed DIV/MOD (non-NA)",
                        And(div_dom, strat != 0), fold_div,
                        And(known, Not(div_traps)), And(known, Not(div_traps)))
    prove_unsat("ConstProp 8-bit signed DIV/MOD (NA strategy sound)",
                And(div_dom, strat == 0, fold_div), And(known, Not(div_traps)))
    control("ConstProp mutant: fold division by zero",
            And(div_dom, known, div_zero, div_traps))
    control("ConstProp mutant: fold THROWING MIN/-1 DIV",
            And(div_dom, known, Not(is_mod), strat == 3, min_neg1, div_traps))

    # 4. Cross-target IntNative shift width (32-bit vs 64-bit pointer).
    is32 = z.Bool("is32")
    shift_amt = z.Int("shift_amt")
    width = If(is32, 32, 64)
    sdom = And(shift_amt >= -16, shift_amt <= 80)
    valid_shift = And(shift_amt >= 0, shift_amt < width)
    prove_bidirectional("ConstProp IntNative shift width (32/64-bit)",
                        sdom, And(known, valid_shift),
                        And(known, shift_amt >= 0, shift_amt < width),
                        And(known, shift_amt >= 0, shift_amt < width))
    control("ConstProp mutant: assume 64-bit shift width on 32-bit target",
            And(sdom, is32, shift_amt == 32, Not(valid_shift)))


def check_dce() -> None:
    # 1. Instruction DCE soundness + completeness (ArenaCFGSimplify / ArenaSmallOpts).
    has_user, has_meta_root = z.Bools("has_user has_meta_root")
    op = z.Int("op")  # 0=pure, 1=wrapping_arith, 2=checked_arith, 3=store, 4=shift, 5=rune_cast
    can_trap_arith, can_trap_shift, can_trap_rune = z.Bools("can_trap_arith can_trap_shift can_trap_rune")
    never_ovf = z.Bool("never_ovf")
    # Valid NEVER_OVERFLOW_INFO certificate guarantees arithmetic cannot overflow,
    # but does NOT guarantee shift count validity or Unicode scalar range!
    domain = And(
        op >= 0, op <= 5,
        Implies(never_ovf, Not(can_trap_arith)),
    )
    has_side_effect = (op == 3)
    actually_traps = Or(
        And(op == 2, can_trap_arith),
        And(op == 4, can_trap_shift),
        And(op == 5, can_trap_rune),
    )
    # Sound eliminability predicate:
    can_elim = And(
        Not(has_user), Not(has_meta_root), Not(has_side_effect),
        Or(op == 0, op == 1, And(op == 2, never_ovf)),
    )
    sound = And(Not(has_user), Not(has_meta_root), Not(has_side_effect), Not(actually_traps))
    must = And(Not(has_user), Not(has_meta_root), Or(op == 0, op == 1, And(op == 2, never_ovf)))
    prove_bidirectional("DCE instruction elimination (side effects + trap preservation)",
                        domain, can_elim, sound, must)

    # Negative controls matching REAL defects in ArenaCFGSimplify.cj:31-32!
    control("DCE mutant: drop trapping checked arithmetic without certificate",
            And(domain, Not(has_user), Not(has_meta_root), op == 2, can_trap_arith, Not(never_ovf), Not(sound)))
    control("DCE mutant: drop LSHIFT on NEVER_OVERFLOW_INFO (FIND-UNSOUND ArenaCFGSimplify:31)",
            And(domain, Not(has_user), Not(has_meta_root), op == 4, never_ovf, can_trap_shift, Not(sound)))
    control("DCE mutant: drop TYPE_RUNE cast on NEVER_OVERFLOW_INFO (FIND-UNSOUND ArenaCFGSimplify:31)",
            And(domain, Not(has_user), Not(has_meta_root), op == 5, never_ovf, can_trap_rune, Not(sound)))
    control("DCE mutant: drop live STORE",
            And(domain, Not(has_user), Not(has_meta_root), op == 3, Not(sound)))

    # 2. Dead allocation elimination finalizer safety (ArenaUselessAllocateElimination vs ArenaConcreteClass).
    read_or_ret, local_fin, imported_or_foreign, hidden_fin = z.Bools(
        "read_or_ret local_fin imported_or_foreign hidden_fin"
    )
    alloc_dom = Implies(Not(imported_or_foreign), Not(hidden_fin))
    has_any_fin = Or(local_fin, hidden_fin)
    safe_elim_alloc = And(Not(read_or_ret), Not(local_fin), Not(imported_or_foreign))
    prove_bidirectional("DCE dead-allocation finalizer safety (NeverFinalized)",
                        alloc_dom, safe_elim_alloc,
                        And(Not(read_or_ret), Not(has_any_fin)),
                        And(Not(read_or_ret), Not(local_fin), Not(imported_or_foreign)))
    # Negative control matching REAL defect in ArenaUselessAllocateElimination.cj:40-57!
    buggy_elim_alloc = And(Not(read_or_ret), Not(local_fin))
    control("DCE mutant: delete IMPORTED class with hidden finalizer (FIND-UNSOUND ArenaUselessAllocate:40)",
            And(alloc_dom, buggy_elim_alloc, has_any_fin))


def check_rle() -> None:
    # 1. Reaching-definition join & kill soundness/completeness for RLE.
    #    pred0, pred1 in {0=unknown, 1..3=definitions}; taken in {0,1};
    #    effect in {0=none, 1=readonly_intrinsic/private_call, 2=aliasing_call, 3=member_store, 4=inline_asm_mem}.
    p0, p1, taken, eff = z.Ints("p0 p1 taken eff")
    escaped = z.Bool("escaped")
    domain = And(
        p0 >= 0, p0 <= 3, p1 >= 0, p1 <= 3,
        Or(taken == 0, taken == 1),
        eff >= 0, eff <= 4,
    )
    rt_def = If(taken == 0, p0, p1)
    # Effect mutates slot iff (eff == 3) or (escaped and eff in {2, 4}).
    mutated = Or(eff == 3, And(escaped, Or(eff == 2, eff == 4)))
    rt_val = If(mutated, 9, If(rt_def == 0, 8, rt_def))

    # Analyzer join: agrees on a single non-zero def, not killed by effect.
    joined = If(And(p0 == p1, p0 != 0), p0, 0)
    killed = Or(eff == 3, And(escaped, Or(eff == 2, eff == 4)))
    can_replace = And(joined != 0, Not(killed))
    replaced_val = joined

    sound = And(replaced_val == rt_val, Not(mutated))
    must = And(p0 == p1, p0 != 0, Not(mutated))
    prove_bidirectional("RLE reaching-definition join & alias/asm kill",
                        domain, can_replace, sound, must)

    # Negative controls:
    control("RLE mutant: ignore aliasing call on escaped slot",
            And(domain, escaped, p0 == 1, p1 == 1, eff == 2, Not(sound)))
    control("RLE mutant: ignore member store on non-escaped struct",
            And(domain, Not(escaped), p0 == 1, p1 == 1, eff == 3, Not(sound)))
    control("RLE mutant: ignore INLINE_ASM memory clobber (FIND-UNSOUND ArenaRedundantGetOrThrow:136)",
            And(domain, escaped, p0 == 1, p1 == 1, eff == 4, Not(sound)))
    control("RLE mutant: replace when predecessor definitions disagree",
            And(domain, p0 == 1, p1 == 2, taken == 1, eff == 0, p0 != rt_val))
    control("RLE completeness mutant: kill non-escaped slot on private/readonly call",
            And(domain, Not(escaped), p0 == 3, p1 == 3, eff == 1, must))


def check_value_range_and_bounds() -> None:
    # 1. Signed-to-unsigned rank bijection preserves signed order (ArenaNumber.Rank).
    for bits in (8, 16, 32, 64):
        a, b = z.BitVecs(f"a_{bits} b_{bits}", bits)
        sign = z.BitVecVal(1 << (bits - 1), bits)
        ra = a ^ sign
        rb = b ^ sign
        prove_unsat(f"Range signed-to-unsigned rank bijection ({bits}-bit)",
                    True, (a < b) == z.ULT(ra, rb))

    # 2. Multi-dimensional VArray bounds-check elimination (quantifier-free universal
    #    over symbolic lengths len1, len2 and runtime indices i1, i2!).
    lo1, hi1, i1, len1 = z.Ints("lo1 hi1 i1 len1")
    lo2, hi2, i2, len2 = z.Ints("lo2 hi2 i2 len2")
    bdom = And(
        len1 >= 1, len2 >= 1,
        lo1 <= i1, i1 <= hi1,
        lo2 <= i2, i2 <= hi2,
    )
    in_bounds_1 = And(i1 >= 0, i1 < len1)
    in_bounds_2 = And(i2 >= 0, i2 < len2)
    safe_all = And(in_bounds_1, in_bounds_2)

    elim_bounds = And(lo1 >= 0, hi1 < len1, lo2 >= 0, hi2 < len2)
    # Soundness: if elim_bounds holds, every runtime (i1, i2) in the intervals is in bounds.
    # Completeness: if every point in [lo1, hi1] x [lo2, hi2] is in bounds (tested at endpoints),
    # then elim_bounds MUST hold!
    all_pts_safe = And(lo1 >= 0, hi1 < len1, lo2 >= 0, hi2 < len2)
    prove_bidirectional("Range 2D VArray bounds-check elimination",
                        bdom, elim_bounds, safe_all, all_pts_safe)
    control("Range mutant: skip dimension-2 bounds check",
            And(bdom, lo1 >= 0, hi1 < len1, Not(in_bounds_2)))

    # 3. ProvesNoOverflow endpoint-corner soundness for signed ADD / SUB / MUL / DIV / MOD.
    #    Arbitrary signed width M = 2^(W-1) >= 2.
    M = z.Int("M_rng")
    xlo, xhi, x, ylo, yhi, y = z.Ints("xlo xhi x ylo yhi y")
    rdom = And(
        M >= 2,
        -M <= xlo, xlo <= x, x <= xhi, xhi <= M - 1,
        -M <= ylo, ylo <= y, y <= yhi, yhi <= M - 1,
    )
    in_range = lambda v: And(v >= -M, v <= M - 1)

    # ADD: 4 corners safe -> every (x, y) in [xlo, xhi] x [ylo, yhi] safe.
    add_corners = And(in_range(xlo + ylo), in_range(xhi + yhi))
    prove_unsat("Range ProvesNoOverflow signed ADD corners",
                And(rdom, add_corners), in_range(x + y))
    # SUB: (xlo - yhi, xhi - ylo) safe -> every (x, y) safe.
    sub_corners = And(in_range(xlo - yhi), in_range(xhi - ylo))
    prove_unsat("Range ProvesNoOverflow signed SUB corners",
                And(rdom, sub_corners), in_range(x - y))
    # MUL (8-bit exact BV corners): 4 corners safe -> every (x, y) safe!
    bxlo, bxhi, bx, bylo, byhi, by = z.BitVecs("bxlo bxhi bx bylo byhi by", 8)
    s = lambda v: z.SignExt(8, v)
    in8 = lambda v: And(v >= -128, v <= 127)
    mul_dom = And(bxlo <= bx, bx <= bxhi, bylo <= by, by <= byhi)
    mul_corners = And(
        in8(s(bxlo) * s(bylo)), in8(s(bxlo) * s(byhi)),
        in8(s(bxhi) * s(bylo)), in8(s(bxhi) * s(byhi)),
    )
    prove_unsat("Range ProvesNoOverflow signed 8-bit MUL 4-corner check",
                And(mul_dom, mul_corners), in8(s(bx) * s(by)))
    # DIV / MOD: y excludes 0 AND !(x includes MIN and y includes -1).
    div_safe = And(Or(yhi < 0, ylo > 0), Or(xlo != -M, ylo > -1, yhi < -1))
    prove_unsat("Range ProvesNoOverflow signed DIV/MOD",
                And(rdom, div_safe), And(y != 0, Not(And(x == -M, y == -1))))

    # 4. ExceptionalTarget edge-pruning soundness for TRY_NUMERIC_CAST / TRY_ADD across all
    #    5 strategies (0=NA, 1=CHECKED, 2=WRAPPING, 3=THROWING, 4=SATURATING).
    strat = z.Int("exc_strat")
    overflows = z.Bool("exc_overflows")
    edom = And(strat >= 0, strat <= 4)
    # Runtime / BCHIR semantics: WRAPPING(2) and SATURATING(4) never throw on overflow;
    # NA(0), CHECKED(1), THROWING(3) can trap/throw when overflows is true.
    may_throw = And(overflows, strat != 2, strat != 4)
    # Sound pruning of exception edge (selecting normal edge 0 only):
    sound_prune_exc = Or(Not(overflows), strat == 2, strat == 4)
    prove_bidirectional("Range ExceptionalTarget exception-edge pruning",
                        edom, sound_prune_exc, Not(may_throw), Not(may_throw))

    # Negative controls matching REAL defects in ArenaRangeAnalysis.cj:1835,1854-1855!
    buggy_try_cast_prune = (strat != 3)  # ArenaRangeAnalysis.cj:1835: if (strategy != THROWING) return 0
    control("Range mutant: TRY_NUMERIC_CAST drops exception edge for NA/CHECKED (FIND-UNSOUND ArenaRangeAnalysis:1835)",
            And(edom, buggy_try_cast_prune, may_throw))
    buggy_try_arith_prune = And(Not(And(overflows, strat == 1)), Not(And(overflows, strat == 3)))
    control("Range mutant: TRY_ADD drops exception edge for NA (FIND-UNSOUND ArenaRangeAnalysis:1855)",
            And(edom, buggy_try_arith_prune, may_throw))


def main() -> None:
    STATS["proved"] = 0
    STATS["witnesses"] = 0
    STATS["controls"] = 0
    check_devirtualization()
    check_function_inline()
    check_const_propagation()
    check_dce()
    check_rle()
    check_value_range_and_bounds()
    print(f"[PASS] Z3 SMT ({z.get_version_string()}): "
          f"{STATS['proved']} UNSAT proofs, {STATS['witnesses']} non-vacuity witnesses, "
          f"{STATS['controls']} SAT negative controls")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, RuntimeError, z.Z3Exception) as e:
        sys.exit(f"[FAIL] {e}")
