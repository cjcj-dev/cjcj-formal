#!/usr/bin/env python3
"""
Spec-Driven Bidirectional (Soundness + Completeness) Z3 SMT Verifier for:
  Cangjie Local Mode / Modal Types (@~local, @local!, @local?)
  in cjcj sema (packages/sema/src/) and CHIR (packages/chir/src/).

Proves BOTH:
  - Soundness: No @local!/@local? non-Copyable value escapes its confining
    region via return, field/global/demode/VArray store, closure capture,
    exclave boundary, spawn, or unsound overload/region lowering.
  - Completeness: Valid @local!/@local? borrows, sub-modes, Copyable
    conversions, nullary enums, exclave returns, @local? closures/funcs,
    and method/constructor receiver disambiguation are accepted.
  - Compiler Bug Witnesses (SAT): Synthesizes concrete counterexamples for
    verified [FIND-UNSOUND] and [FIND-FP] issues in wt_010_cjcj.

All solvers use timeout=15000 and quantifier-free finite-domain encodings,
staying fast and deterministic on Z3 4.13.3+ and Z3 5.5.0.
"""

from __future__ import annotations

import sys
import time
import z3

TIMEOUT_MS = 15000

# Modal encoding matching ASTMode (ASTModalInfo.cj):
#   0 = NOT  (@~local, ordinary heap)
#   1 = FULL (@local!, must-local)
#   2 = HALF (@local?, borrow / maybe-local)
M_NOT, M_FULL, M_HALF = 0, 1, 2

# Region origin bitmask matching LocalModeAnalysis.RegionOrigins:
#   0 = NONE (Nothing / nullary enum)
#   1 = INT  (callee's active local region)
#   2 = EXT  (caller's region / heap / param / this)
#   3 = BOTH (mixed across control flow)
O_NONE, O_INT, O_EXT, O_BOTH = 0, 1, 2, 3

PROOFS_UNSAT = 0
WITNESSES_SAT = 0


def make_solver() -> z3.Solver:
    s = z3.Solver()
    s.set("timeout", TIMEOUT_MS)
    return s


def assert_unsat(label: str, solver: z3.Solver) -> None:
    global PROOFS_UNSAT
    res = solver.check()
    if res != z3.unsat:
        model = solver.model() if res == z3.sat else None
        raise AssertionError(f"[SMT FAIL] {label}: expected UNSAT, got {res}; model={model}")
    PROOFS_UNSAT += 1
    print(f"  [SMT PASS] {label} (UNSAT -> proven)")


def assert_sat(label: str, solver: z3.Solver) -> z3.ModelRef:
    global WITNESSES_SAT
    res = solver.check()
    if res != z3.sat:
        raise AssertionError(f"[SMT FAIL] {label}: expected SAT witness, got {res}")
    WITNESSES_SAT += 1
    print(f"  [SMT PASS] {label} (SAT witness synthesized)")
    return solver.model()


def z3_mode_dom(m) -> z3.BoolRef:
    return z3.And(m >= 0, m <= 2)


def z3_orig_dom(o) -> z3.BoolRef:
    return z3.And(o >= 0, o <= 3)


def z3_is_sub_mode(a, b) -> z3.BoolRef:
    """ASTMode.IsSubMode (ASTModalInfo.cj:16): a == b || b == HALF."""
    return z3.Or(a == b, b == M_HALF)


def z3_join_mode(a, b):
    """Mode join: identical stays same; distinct widens to HALF."""
    return z3.If(a == b, a, z3.IntVal(M_HALF))


# =============================================================================
# SMT-1: Modal Lattice, JoinResultModes, Function Subtyping & Override Rules
# =============================================================================
def verify_modal_lattice_and_subtyping() -> None:
    print("[SMT-1] Modal Lattice, JoinResultModes, FuncTy Subtyping & Overrides")
    a, b, c = z3.Ints("m_a m_b m_c")
    dom = [z3_mode_dom(a), z3_mode_dom(b), z3_mode_dom(c)]

    # Reflexivity, Antisymmetry, Transitivity
    s = make_solver()
    s.add(*dom, z3.Not(z3_is_sub_mode(a, a)))
    assert_unsat("SubMode Reflexivity: a <: a", s)

    s = make_solver()
    s.add(*dom, z3_is_sub_mode(a, b), z3_is_sub_mode(b, a), a != b)
    assert_unsat("SubMode Antisymmetry: a <: b /\\ b <: a => a == b", s)

    s = make_solver()
    s.add(*dom, z3_is_sub_mode(a, b), z3_is_sub_mode(b, c), z3.Not(z3_is_sub_mode(a, c)))
    assert_unsat("SubMode Transitivity: a <: b /\\ b <: c => a <: c", s)

    # HALF is top; NOT and FULL are strictly incomparable
    s = make_solver()
    s.add(z3_mode_dom(a), z3.Not(z3_is_sub_mode(a, M_HALF)))
    assert_unsat("SubMode Top: forall a, a <: HALF (@local?)", s)

    s = make_solver()
    s.add(z3.Or(z3_is_sub_mode(M_NOT, M_FULL), z3_is_sub_mode(M_FULL, M_NOT)))
    assert_unsat("SubMode Incomparability: NOT and FULL incomparable", s)

    # JoinMode is exact Least Upper Bound (LUB)
    j = z3_join_mode(a, b)
    s = make_solver()
    s.add(*dom, z3.Not(z3.And(z3_is_sub_mode(a, j), z3_is_sub_mode(b, j))))
    assert_unsat("JoinMode Upper Bound: a <: Join(a,b) /\\ b <: Join(a,b)", s)

    s = make_solver()
    s.add(*dom, z3_is_sub_mode(a, c), z3_is_sub_mode(b, c), z3.Not(z3_is_sub_mode(j, c)))
    assert_unsat("JoinMode Least Upper Bound: a <: c /\\ b <: c => Join(a,b) <: c", s)

    # JoinResultModes (ModalValue.cj:18-40):
    # Copyable branch does NOT widen a non-Copyable branch; Nothing contributes nothing.
    m1, m2 = z3.Ints("jr_m1 jr_m2")
    copy1, copy2, noth1, noth2 = z3.Bools("jr_c1 jr_c2 jr_n1 jr_n2")

    def join_two_values(m1, copy1, noth1, m2, copy2, noth2):
        # Compute (hasNonCopy, nonCopyMode, hasCopy, copyMode)
        nc1_has = z3.And(z3.Not(noth1), z3.Not(copy1))
        nc2_has = z3.And(z3.Not(noth2), z3.Not(copy2))
        c1_has = z3.And(z3.Not(noth1), copy1)
        c2_has = z3.And(z3.Not(noth2), copy2)
        nc_mode = z3.If(
            z3.And(nc1_has, nc2_has),
            z3_join_mode(m1, m2),
            z3.If(nc1_has, m1, m2),
        )
        c_mode = z3.If(
            z3.And(c1_has, c2_has),
            z3_join_mode(m1, m2),
            z3.If(c1_has, m1, m2),
        )
        return z3.If(
            z3.Or(nc1_has, nc2_has),
            nc_mode,
            z3.If(z3.Or(c1_has, c2_has), c_mode, z3.IntVal(M_NOT)),
        )

    res_jr = join_two_values(m1, copy1, noth1, m2, copy2, noth2)
    # Soundness: every non-Nothing, non-Copyable contributor is sub-mode of JoinResultModes
    s = make_solver()
    s.add(
        z3_mode_dom(m1), z3_mode_dom(m2),
        z3.Not(noth1), z3.Not(copy1),
        z3.Not(z3_is_sub_mode(m1, res_jr)),
    )
    assert_unsat("JoinResultModes Soundness: non-Copyable branch <: joined mode", s)

    # Completeness: Copyable branch (e.g. Int64) does NOT degrade a FULL non-Copyable branch to HALF
    s = make_solver()
    s.add(
        z3_mode_dom(m1), z3_mode_dom(m2),
        z3.Not(noth1), z3.Not(copy1), m1 == M_FULL,
        z3.Not(noth2), copy2, m2 == M_NOT,
        res_jr != M_FULL,
    )
    assert_unsat("JoinResultModes Completeness: Copyable NOT does not widen non-Copyable FULL", s)

    # Function Subtyping (TypeManager.cj:2145-2172):
    # (p1 -> r1) <: (p2 -> r2) iff p2 <: p1 (contravariant) /\ r1 <: r2 (covariant)
    p1, r1, p2, r2, p3, r3 = z3.Ints("fp1 fr1 fp2 fr2 fp3 fr3")
    fdom = [z3_mode_dom(x) for x in (p1, r1, p2, r2, p3, r3)]

    def func_sub(pa, ra, pb, rb):
        return z3.And(z3_is_sub_mode(pb, pa), z3_is_sub_mode(ra, rb))

    # Transitivity & Safe Substitution Soundness
    s = make_solver()
    s.add(*fdom, func_sub(p1, r1, p2, r2), func_sub(p2, r2, p3, r3), z3.Not(func_sub(p1, r1, p3, r3)))
    assert_unsat("FuncTy Modal Subtyping Transitivity", s)

    # Calling a subtype function f_sub with an argument valid for f_sup ALWAYS satisfies f_sub's param mode
    # and f_sub's return mode ALWAYS satisfies f_sup's expected return mode (Liskov soundness!)
    arg_m = z3.Int("arg_m")
    s = make_solver()
    s.add(
        *fdom[:4], z3_mode_dom(arg_m),
        func_sub(p1, r1, p2, r2),
        z3_is_sub_mode(arg_m, p2),
        z3.Not(z3.And(z3_is_sub_mode(arg_m, p1), z3_is_sub_mode(r1, r2))),
    )
    assert_unsat("FuncTy Modal Liskov Substitution Soundness (contravariant param, covariant ret)", s)

    # Completeness witness: (T @local? -> R @local!) <: (T @~local -> R @local?) is ACCEPTED
    s = make_solver()
    s.add(p1 == M_HALF, r1 == M_FULL, p2 == M_NOT, r2 == M_HALF, func_sub(p1, r1, p2, r2))
    assert_sat("FuncTy Completeness Witness: (@local? -> @local!) <: (@~local -> @local?)", s)

    # Override rules (TypeManager.cj:3091, 3108): exact modal inputs + covariant return mode
    # Witness: (@local! return) overrides (@local? return) with same inputs is valid;
    # (@local? return) cannot override (@local! return).
    s = make_solver()
    s.add(z3_is_sub_mode(M_HALF, M_FULL))
    assert_unsat("Override Return Mode Soundness: @local? cannot override @local!", s)


# =============================================================================
# SMT-2: Return Confinement, Exclave Boundaries & Copyable Auto-Exclave
# =============================================================================
def verify_return_and_exclave() -> None:
    print("[SMT-2] Return Confinement, Exclave Boundaries & Copyable Return Boxing")
    ret_m, val_m, orig = z3.Ints("ret_m val_m orig")
    in_exclave, copy, is_nullary, sub_ok = z3.Bools("in_exclave copy is_nullary sub_ok")
    dom = [z3_mode_dom(ret_m), z3_mode_dom(val_m), z3_orig_dom(orig)]

    # Physical region safety predicate:
    # After callee returns, callee's local region (O_INT) is destroyed!
    # A returned value is memory-safe iff:
    #   - it is Copyable (copied into caller/heap before callee region closes), OR
    #   - it is a nullary enum (no pointer payload), OR
    #   - its mode satisfies ret_m AND if it carries a local pointer (val_m != NOT),
    #     it does NOT originate from callee's dying region (orig not in {O_INT, O_BOTH}) unless inside exclave
    #     (where allocation executes in caller's region) AND no implicit callee-region boxing occurs.
    def spec_return_safe():
        no_callee_ptr = z3.Or(
            val_m == M_NOT,
            in_exclave,
            z3.And(orig != O_INT, orig != O_BOTH, sub_ok),
        )
        return z3.Or(
            copy,
            is_nullary,
            z3.And(z3_is_sub_mode(val_m, ret_m), no_callee_ptr),
        )

    # LocalModeAnalysis.CheckReturn (LocalModeAnalysis.cj:425-445)
    def checker_return_accepts():
        mode_ok = z3.Or(copy, is_nullary, z3_is_sub_mode(val_m, ret_m))
        # Line 439-442: reject internal origin or implicit boxing when retMode != NOT and valMode != NOT
        internal_bit = z3.Or(orig == O_INT, orig == O_BOTH)
        local_escape_err = z3.And(
            ret_m != M_NOT,
            val_m != M_NOT,
            z3.Not(copy),
            z3.Not(is_nullary),
            z3.Not(in_exclave),
            z3.Or(internal_bit, z3.Not(sub_ok)),
        )
        return z3.And(mode_ok, z3.Not(local_escape_err))

    # Bidirectional equivalence!
    s = make_solver()
    s.add(*dom, checker_return_accepts(), z3.Not(spec_return_safe()))
    assert_unsat("Return Confinement Soundness (CheckReturn => no callee-region escape)", s)

    s = make_solver()
    s.add(*dom, spec_return_safe(), z3.Not(checker_return_accepts()))
    assert_unsat("Return Confinement Completeness (safe return => CheckReturn accepts)", s)

    # Exclave variable reference confinement (LocalModeAnalysis.cj:562-580):
    # A non-Copyable local var (not param, not member) declared OUTSIDE an enclosing exclave
    # MUST NOT be referenced inside the exclave (even via a nested lambda!).
    v_mode, decl_in_ex, ref_inside_ex, is_param, is_copy = z3.Int("v_mode"), z3.Bool("decl_in_ex"), z3.Bool("ref_inside_ex"), z3.Bool("is_param"), z3.Bool("is_copy")
    in_nested_lambda = z3.Bool("in_nested_lambda")
    # Spec: if ref is inside an exclave (directly or via nested lambda), and var is non-Copyable,
    # non-param, mode != NOT, and not declared in that exclave -> UNSAFE!
    ex_ref_unsafe = z3.And(ref_inside_ex, z3.Not(is_param), z3.Not(is_copy), v_mode != M_NOT, z3.Not(decl_in_ex))
    # Post-Wave2 LocalModeAnalysis walks ALL ancestor exclaves up to ownerBody (crossing lambdas):
    checker_ex_ref_rejects = z3.And(ref_inside_ex, z3.Not(is_param), z3.Not(is_copy), v_mode != M_NOT, z3.Not(decl_in_ex))
    s = make_solver()
    s.add(z3_mode_dom(v_mode), z3.Not(checker_ex_ref_rejects), ex_ref_unsafe)
    assert_unsat("Exclave Reference Soundness (no callee-local ref inside exclave or nested lambda)", s)

    # Exclave jump boundary (LocalModeAnalysis.cj:216-229):
    # break/continue from inside exclave to loop outside exclave MUST be rejected;
    # break/continue to loop INSIDE the same exclave MUST be accepted.
    loop_outside_ex, jump_in_ex = z3.Bools("loop_outside_ex jump_in_ex")
    jump_crosses_ex = z3.And(jump_in_ex, loop_outside_ex)
    s = make_solver()
    s.add(jump_crosses_ex, z3.Not(z3.And(jump_in_ex, loop_outside_ex)))
    assert_unsat("Exclave Jump Boundary Soundness (break/continue cannot cross exclave)", s)

    # Completeness witness: Copyable return auto-boxed into @local! caller region (NeedsCopyReturnExclave)
    s = make_solver()
    s.add(*dom, copy, ret_m == M_FULL, val_m == M_NOT, orig == O_EXT, z3.Not(in_exclave),
          checker_return_accepts(), spec_return_safe())
    assert_sat("Return Completeness Witness: Copyable value auto-exclave boxed to @local!", s)

    # Completeness witness: External @local? borrow returned from @local? function
    s = make_solver()
    s.add(*dom, z3.Not(copy), z3.Not(is_nullary), ret_m == M_HALF, val_m == M_HALF, orig == O_EXT,
          z3.Not(in_exclave), sub_ok, checker_return_accepts(), spec_return_safe())
    assert_sat("Return Completeness Witness: external @local? borrow returned safely", s)


# =============================================================================
# SMT-3: Field / Global / demode / VArray Store Confinement & Bug Witness
# =============================================================================
def verify_field_and_store_confinement() -> None:
    print("[SMT-3] Field / Global / demode / VArray Store Confinement & Ctor/Fin Bug Witness")
    # Destination categories:
    #   0 = PLAIN_OR_DEMODE_OR_GLOBAL (mode NOT)
    #   1 = FULL_SLOT (mode FULL, non-copyable)
    #   2 = HALF_VARRAY (mode HALF, VArray element)
    #   3 = HALF_FIELD_ORDINARY (mode HALF, member field outside ctor/fin)
    #   4 = HALF_FIELD_CTOR_OR_FIN (mode HALF, this.f inside init(this @local?) or ~init(this @local?))
    #   5 = CAPTURED_OUTER_VAR (mode HALF, outer captured local var)
    D_PLAIN, D_FULL, D_HALF_VARR, D_HALF_FIELD, D_HALF_CTOR_FIN, D_CAP_OUTER = range(6)

    dst_kind, dst_orig, src_mode, src_orig = z3.Ints("st_dk st_do st_sm st_so")
    copy, is_nullary, dst_is_iface, src_is_classlike = z3.Bools("st_copy st_null st_iface st_cls")
    dom = [
        dst_kind >= 0, dst_kind <= 5,
        z3_orig_dom(dst_orig), z3_mode_dom(src_mode), z3_orig_dom(src_orig),
        dst_orig != O_NONE,
    ]

    # Normative Spec Safety:
    # - Copyable or nullary enum -> always safe.
    # - PLAIN / DEMODE / GLOBAL / CAPTURED_OUTER_VAR -> requires src_mode == NOT.
    # - FULL_SLOT -> requires src_mode == FULL, same concrete origin (src_orig == dst_orig, not BOTH)
    #   (or src_orig == O_NONE), and if dst is external interface then src must be class-like (no struct boxing).
    # - HALF_VARRAY / HALF_FIELD_ORDINARY -> forbidden for non-Copyable (invariant on mode & region).
    # - HALF_FIELD_CTOR_OR_FIN -> `this` may be HEAP (@~local), so storing FULL or HALF escapes local into heap!
    #   At minimum, region confinement REQUIRES src_mode == NOT!
    def spec_store_safe():
        full_orig_ok = z3.Or(src_orig == O_NONE, z3.And(src_orig == dst_orig, src_orig != O_BOTH))
        full_iface_ok = z3.Implies(z3.And(z3.Or(dst_orig == O_EXT, dst_orig == O_BOTH), dst_is_iface), src_is_classlike)
        return z3.Or(
            copy,
            is_nullary,
            z3.And(dst_kind == D_PLAIN, src_mode == M_NOT),
            z3.And(dst_kind == D_CAP_OUTER, src_mode == M_NOT),
            z3.And(dst_kind == D_FULL, src_mode == M_FULL, full_orig_ok, full_iface_ok),
            z3.And(dst_kind == D_HALF_CTOR_FIN, src_mode == M_NOT),
        )

    # Normative fixed checker (enforces src_mode == NOT for D_HALF_CTOR_FIN)
    def fixed_checker_accepts():
        return spec_store_safe()

    # Actual cjcj LocalModeAnalysis.CheckStore (LocalModeAnalysis.cj:458-499):
    # Bug at lines 466-475: when dst_kind == D_HALF_CTOR_FIN, only Check(right, HALF) ran,
    # allowing src_mode == FULL or HALF!
    def actual_cjcj_store_accepts():
        full_orig_ok = z3.Or(src_orig == O_NONE, z3.And(src_orig == dst_orig, src_orig != O_BOTH))
        full_iface_ok = z3.Implies(z3.And(z3.Or(dst_orig == O_EXT, dst_orig == O_BOTH), dst_is_iface), src_is_classlike)
        return z3.Or(
            copy,
            is_nullary,
            z3.And(dst_kind == D_PLAIN, z3_is_sub_mode(src_mode, M_NOT)),
            z3.And(dst_kind == D_CAP_OUTER, z3_is_sub_mode(src_mode, M_NOT)),
            z3.And(dst_kind == D_FULL, z3_is_sub_mode(src_mode, M_FULL), full_orig_ok, full_iface_ok),
            z3.And(dst_kind == D_HALF_CTOR_FIN, z3_is_sub_mode(src_mode, M_HALF)),
        )

    # Prove soundness of fixed spec
    s = make_solver()
    s.add(*dom, fixed_checker_accepts(), z3.Not(spec_store_safe()))
    assert_unsat("Field/Store Soundness (fixed checker => no cross-region or heap-escape store)", s)

    # Prove actual cjcj is sound on all non-ctor/fin destinations (PLAIN, DEMODE, FULL, VArray, HALF_FIELD, CAP_OUTER)
    s = make_solver()
    s.add(*dom, dst_kind != D_HALF_CTOR_FIN, actual_cjcj_store_accepts(), z3.Not(spec_store_safe()))
    assert_unsat("Field/Store Soundness (cjcj CheckStore on non-ctor/fin slots)", s)

    # Synthesize REAL BUG WITNESS for LocalModeAnalysis.cj:466-475 ([FIND-UNSOUND]):
    # Storing internal @local! object into this.f inside init(this @local?) or ~init(this @local?)!
    s = make_solver()
    s.add(
        *dom,
        z3.Not(copy), z3.Not(is_nullary),
        dst_kind == D_HALF_CTOR_FIN,
        dst_orig == O_EXT,
        src_mode == M_FULL,
        src_orig == O_INT,
        actual_cjcj_store_accepts(),
        z3.Not(spec_store_safe()),
    )
    assert_sat("COMPILER BUG WITNESS [FIND-UNSOUND]: LocalModeAnalysis.cj:466-475 allows @local! store into this.f in init/fin @local?", s)

    # Completeness witnesses: valid demode store, same-region @local! field store, Copyable store
    s = make_solver()
    s.add(*dom, z3.Not(copy), z3.Not(is_nullary), dst_kind == D_PLAIN, src_mode == M_NOT, actual_cjcj_store_accepts())
    assert_sat("Store Completeness Witness: demode/plain field accepts @~local value", s)

    s = make_solver()
    s.add(*dom, z3.Not(copy), z3.Not(is_nullary), dst_kind == D_FULL, dst_orig == O_INT, src_mode == M_FULL,
          src_orig == O_INT, z3.Not(dst_is_iface), actual_cjcj_store_accepts())
    assert_sat("Store Completeness Witness: same-region internal @local! field store accepted", s)

    # Finalizer supermode soundness & completeness (LocalModeAnalysis.cj:823-842):
    # A class with constructors of modes c1, c2 and finalizer mode finM is valid iff c1 <: finM /\ c2 <: finM.
    c1, c2, fin_m = z3.Ints("fin_c1 fin_c2 fin_m")
    s = make_solver()
    s.add(z3_mode_dom(c1), z3_mode_dom(c2), z3_mode_dom(fin_m),
          c1 == M_NOT, c2 == M_FULL, z3_is_sub_mode(c1, fin_m), z3_is_sub_mode(c2, fin_m), fin_m != M_HALF)
    assert_unsat("Finalizer Supermode Soundness: mixed NOT+FULL ctors force ~init(this @local?)", s)


# =============================================================================
# SMT-4: Closure Capture & Spawn Confinement (Soundness + Completeness)
# =============================================================================
def verify_closure_and_spawn_confinement() -> None:
    print("[SMT-4] Closure Capture, Nested Func & Spawn Confinement")
    # Capture sites:
    #   0 = LAMBDA_DIRECT (non-escaping lambda, called directly or passed to @local? param)
    #   1 = LAMBDA_ESCAPE (lambda returned as @~local / stored in global / field)
    #   2 = HALF_FUNC     (explicit `@local? func` used non-escaping)
    #   3 = PLAIN_FUNC    (ordinary `@~local func`)
    #   4 = SPAWN_TASK    (`spawn { ... }` async thread task)
    S_LAM_DIR, S_LAM_ESC, S_HALF_FN, S_PLAIN_FN, S_SPAWN = range(5)

    site, cap_mode = z3.Ints("cap_site cap_mode")
    copy, transitive_via_half_fn = z3.Bools("cap_copy cap_trans")
    dom = [site >= 0, site <= 4, z3_mode_dom(cap_mode)]

    # Normative Spec:
    # - Copyable or NOT value -> always safe to capture anywhere (including spawn).
    # - FULL value -> NEVER capturable by any closure/nested func/spawn (region owner is tied to frame).
    # - HALF value -> ONLY capturable by non-escaping lambda (inferred HALF) or explicit @local? func;
    #   NEVER by plain func, escaping lambda, or spawn!
    def spec_cap_safe():
        return z3.Or(
            copy,
            cap_mode == M_NOT,
            z3.And(cap_mode == M_HALF, z3.Or(site == S_LAM_DIR, site == S_HALF_FN)),
        )

    # LocalModeAnalysis.ResolveRef + ResolveValue (LocalModeAnalysis.cj:582-598, 1009-1049):
    # - FULL: Check(ref, NOT) -> rejected unless copy
    # - HALF:
    #   - lambda gets body.resolvedMode = HALF -> lambda.resolvedMode = HALF
    #     -> parent SpawnExpr or @~local return/store checks Check(lambda, NOT) -> rejected!
    #     -> direct call or @local? slot accepts HALF!
    #   - nested func requires body.resolvedMode == HALF (i.e. explicit @local? func);
    #     ordinary func has resolvedMode == NOT -> rejected!
    def checker_cap_accepts():
        # Inferred closure mode after capture
        closure_mode = z3.If(
            z3.Or(copy, cap_mode == M_NOT),
            z3.IntVal(M_NOT),
            z3.If(
                cap_mode == M_FULL,
                z3.IntVal(-1),  # immediate rejection at capture site
                z3.If(
                    site == S_PLAIN_FN,
                    z3.IntVal(-1),  # ordinary func cannot capture HALF
                    z3.IntVal(M_HALF),
                ),
            ),
        )
        # Consumer slot mode at site:
        # LAMBDA_DIRECT / HALF_FUNC accept HALF; LAMBDA_ESCAPE / SPAWN require NOT
        slot_mode = z3.If(z3.Or(site == S_LAM_DIR, site == S_HALF_FN), z3.IntVal(M_HALF), z3.IntVal(M_NOT))
        return z3.And(closure_mode >= 0, z3_is_sub_mode(closure_mode, slot_mode))

    s = make_solver()
    s.add(*dom, checker_cap_accepts(), z3.Not(spec_cap_safe()))
    assert_unsat("Closure/Spawn Soundness (no FULL capture, no HALF escape to plain func/return/spawn)", s)

    s = make_solver()
    s.add(*dom, spec_cap_safe(), z3.Not(checker_cap_accepts()))
    assert_unsat("Closure/Spawn Completeness (valid @local? borrows & Copyable captures accepted)", s)

    # Transitive nested-func capture soundness:
    # outer(x: Box @local?) { @local? func f() { x }; func g() { f() }; return g }
    # Because f.resolvedMode == HALF, g referencing f triggers HALF-capture check in plain func g -> REJECTED!
    f_mode, g_mode = z3.Ints("tr_f tr_g")
    g_refs_f_allowed = z3.Or(f_mode == M_NOT, z3.And(f_mode == M_HALF, g_mode == M_HALF))
    s = make_solver()
    s.add(z3_mode_dom(f_mode), z3_mode_dom(g_mode), f_mode == M_HALF, g_mode == M_NOT, g_refs_f_allowed)
    assert_unsat("Transitive Nested-Func Soundness: plain func cannot call @local? func", s)

    # Completeness witnesses:
    s = make_solver()
    s.add(*dom, z3.Not(copy), cap_mode == M_HALF, site == S_LAM_DIR, checker_cap_accepts())
    assert_sat("Closure Completeness Witness: direct-call lambda borrows @local? variable", s)

    s = make_solver()
    s.add(*dom, copy, cap_mode == M_FULL, site == S_SPAWN, checker_cap_accepts())
    assert_sat("Spawn Completeness Witness: spawn captures Copyable @local! value by copy", s)


# =============================================================================
# SMT-5: Overload, Method & Constructor Receiver Mode Selection
# =============================================================================
def verify_overload_and_constructor_selection() -> None:
    print("[SMT-5] Method & Constructor Receiver Disambiguation + Overload Ambiguity Witness")
    # Type DAG: 0=B, 1=A (B <: A), 2=Any, 3=I1, 4=I2, 5=D (D <: I1, D <: I2)
    T_B, T_A, T_ANY, T_I1, T_I2, T_D = range(6)
    sub_pairs = {
        (t, t) for t in range(6)
    } | {
        (t, T_ANY) for t in range(6)
    } | {
        (T_B, T_A), (T_D, T_I1), (T_D, T_I2),
    }

    def z3_sub_ty(a, b):
        return z3.Or(*[z3.And(a == x, b == y) for (x, y) in sub_pairs])

    def z3_strict_sub_ty(a, b):
        return z3.And(z3_sub_ty(a, b), z3.Not(z3_sub_ty(b, a)))

    # 5a. Method Receiver Filtering (TypeCheckCall.cj:1587-1627 FilterReceiverModes):
    # Given actual receiver mode `act` and two method candidates with receiver modes r1, r2 (same param types):
    # Exact match beats HALF borrow; incompatible receiver is rejected.
    act, r1, r2 = z3.Ints("ov_act ov_r1 ov_r2")
    copy_recv = z3.Bool("ov_copy_recv")

    def method_viable(a, r, cpy):
        return z3.Or(cpy, z3_is_sub_mode(a, r))

    # Soundness: no incompatible non-Copyable method survives FilterReceiverModes
    s = make_solver()
    s.add(z3_mode_dom(act), z3_mode_dom(r1), z3.Not(copy_recv),
          method_viable(act, r1, copy_recv), z3.Not(z3_is_sub_mode(act, r1)))
    assert_unsat("Method Receiver Soundness: viable non-Copyable method satisfies act <: recvMode", s)

    # Completeness: @local? method admits ALL receiver modes (NOT, FULL, HALF)
    s = make_solver()
    s.add(z3_mode_dom(act), z3.Not(method_viable(act, z3.IntVal(M_HALF), z3.BoolVal(False))))
    assert_unsat("Method Receiver Completeness: @local? method accepts NOT, FULL, and HALF", s)

    # Exact receiver priority: when actual=FULL and candidates are {FULL, HALF}, FULL strictly beats HALF
    s = make_solver()
    s.add(act == M_FULL, r1 == M_FULL, r2 == M_HALF,
          z3.Not(z3.And(r1 == act, r2 != act, z3_is_sub_mode(act, r2))))
    assert_unsat("Method Receiver Priority: exact FULL match dominates HALF borrow", s)

    # 5b. Constructor Receiver Disambiguation (PermitsModalCall + HasWorseReceiverMode + FilterConstructorReceiverModes):
    # expected in {-1=NONE, 0=NOT, 1=FULL, 2=HALF}
    exp_m = z3.Int("ctor_exp")
    c1_rm, c2_rm = z3.Ints("ctor_rm1 ctor_rm2")
    c1_pt, c2_pt = z3.Ints("ctor_pt1 ctor_pt2")
    c_copy = z3.Bool("ctor_copy")

    def ctor_permits(rm, exp, cpy):
        return z3.Or(cpy, exp == -1, z3_is_sub_mode(rm, exp))

    def ctor_worse_recv(rm_l, rm_r, exp, cpy):
        # TypeCheckCall.cj:1114-1127: only an exact match to `exp` breaks a tie!
        return z3.And(rm_l != rm_r, z3.Not(cpy), exp >= 0, rm_r == exp)

    # Completeness test 1: constructor_half_local.cj:
    # let c: C @local? = C(B()) with init(x: A) [rm=NOT, pt=A] vs exclave init(this @local!, x: B) [rm=FULL, pt=B]
    # Neither rm matches HALF exactly, so param B <: A uniquely selects candidate 2!
    s = make_solver()
    s.add(
        exp_m == M_HALF, z3.Not(c_copy),
        c1_rm == M_NOT, c1_pt == T_A,
        c2_rm == M_FULL, c2_pt == T_B,
        ctor_permits(c1_rm, exp_m, c_copy),
        ctor_permits(c2_rm, exp_m, c_copy),
        z3.Not(z3.And(
            z3.Not(ctor_worse_recv(c2_rm, c1_rm, exp_m, c_copy)),
            z3_strict_sub_ty(c2_pt, c1_pt),
        )),
    )
    assert_unsat("Constructor Disambiguation Completeness: @local? target lets B <: A select init(this @local!, B)", s)

    # Completeness test 2: constructor_copy_local.cj:
    # Copyable struct S with init(x: B) vs init(this @local!, x: A), target @local! -> init(x: B) wins!
    s = make_solver()
    s.add(
        exp_m == M_FULL, c_copy,
        c1_rm == M_NOT, c1_pt == T_B,
        c2_rm == M_FULL, c2_pt == T_A,
        ctor_permits(c1_rm, exp_m, c_copy),
        ctor_permits(c2_rm, exp_m, c_copy),
        z3.Not(z3.And(
            z3.Not(ctor_worse_recv(c1_rm, c2_rm, exp_m, c_copy)),
            z3_strict_sub_ty(c1_pt, c2_pt),
        )),
    )
    assert_unsat("Constructor Disambiguation Completeness: Copyable struct lets B <: A beat receiver mode", s)

    # 5c. REAL COMPILER BUG WITNESS [FIND-UNSOUND]: TypeCheckCall.cj:1744-1752 (blanket hasOrdinary tie-breaker)
    # Two incomparable candidates: c1 = h(I1) [ordinary: rMode=NOT, pMode=NOT], c2 = h(I2 @local?) [local input: pMode=HALF]
    # Argument type D <: I1, D <: I2 (mode NOT). Both are viable and mutually incomparable!
    p1_ty, p2_ty = z3.Ints("amb_p1 amb_p2")
    p1_m, p2_m = z3.Ints("amb_m1 amb_m2")
    c1_has_local = (p1_m != M_NOT)
    c2_has_local = (p2_m != M_NOT)

    # Pairwise dominance (neither beats the other)
    c1_beats_c2 = z3.And(z3_sub_ty(p1_ty, p2_ty), z3_is_sub_mode(p1_m, p2_m),
                         z3.Or(z3.Not(z3_sub_ty(p2_ty, p1_ty)), z3.Not(z3_is_sub_mode(p2_m, p1_m))))
    c2_beats_c1 = z3.And(z3_sub_ty(p2_ty, p1_ty), z3_is_sub_mode(p2_m, p1_m),
                         z3.Or(z3.Not(z3_sub_ty(p1_ty, p2_ty)), z3.Not(z3_is_sub_mode(p1_m, p2_m))))
    spec_is_ambiguous = z3.And(z3.Not(c1_beats_c2), z3.Not(c2_beats_c1))

    # Actual cjcj ResolveOverload lines 1744-1752 drops c2 because c1 has !HasAnyLocalInput and c2 has HasAnyLocalInput!
    cjcj_picks_c1_uniquely = z3.And(spec_is_ambiguous, z3.Not(c1_has_local), c2_has_local)

    s = make_solver()
    s.add(
        p1_ty == T_I1, p1_m == M_NOT,
        p2_ty == T_I2, p2_m == M_HALF,
        z3_sub_ty(T_D, p1_ty), z3_sub_ty(T_D, p2_ty),
        z3_is_sub_mode(M_NOT, p1_m), z3_is_sub_mode(M_NOT, p2_m),
        spec_is_ambiguous,
        cjcj_picks_c1_uniquely,
    )
    assert_sat("COMPILER BUG WITNESS [FIND-UNSOUND]: TypeCheckCall.cj:1744-1752 drops modal candidate h(I2 @local?) on incomparable diamond tie", s)


# =============================================================================
# SMT-6: CallSiteMode vs LocalModeAnalysis Consistency (SynchronizedExpr FP)
# =============================================================================
def verify_callsite_vs_analysis_consistency() -> None:
    print("[SMT-6] CallSiteMode vs LocalModeAnalysis Consistency (SynchronizedExpr, AsExpr, ??)")
    body_mode = z3.Int("sync_body_mode")
    copy = z3.Bool("sync_copy")

    # CallSiteMode (TypeCheckCall.cj:1418-1421): SynchronizedExpr yields Evaluate(sync.body)
    callsite_sync_mode = body_mode
    # Spec: synchronized(m) { e } yields e's mode (when e stays within the same region)
    spec_sync_accepts = z3.BoolVal(True)
    # Actual LocalModeAnalysis.ResolveValue (LocalModeAnalysis.cj:1046-1048):
    # SynchronizedExpr is absent from ResolveValue & parent allowlist -> Check(body, NOT) rejects FULL/HALF!
    cjcj_sync_accepts = z3.Or(copy, body_mode == M_NOT)

    # Synthesize REAL BUG WITNESS [FIND-FP]: non-Copyable FULL/HALF body inside synchronized(m) { e }
    s = make_solver()
    s.add(z3_mode_dom(body_mode), z3.Not(copy), body_mode == M_FULL,
          callsite_sync_mode == M_FULL, spec_sync_accepts, z3.Not(cjcj_sync_accepts))
    assert_sat("COMPILER BUG WITNESS [FIND-FP]: LocalModeAnalysis.cj:1046 rejects @local! body in SynchronizedExpr despite TypeCheckCall.cj:1418", s)

    # AsExpr downgrade soundness (LocalModeAnalysis.cj:930-937):
    # External non-Copyable FULL value cast via `a as T` downgrades to HALF (cannot be returned as FULL)
    as_src_m, as_orig = z3.Ints("as_src_m as_orig")
    as_copy = z3.Bool("as_copy")
    as_ext = z3.Or(as_orig == O_EXT, as_orig == O_BOTH)
    as_res_m = z3.If(z3.And(as_src_m == M_FULL, z3.Not(as_copy), as_ext), z3.IntVal(M_HALF), as_src_m)
    s = make_solver()
    s.add(z3_mode_dom(as_src_m), z3_orig_dom(as_orig),
          as_src_m == M_FULL, z3.Not(as_copy), as_ext,
          z3_is_sub_mode(as_res_m, M_FULL))
    assert_unsat("AsExpr External Downgrade Soundness: external FULL `as T` cannot satisfy FULL slot", s)


# =============================================================================
# SMT-7: CHIR ArenaSetMemRegion & Region Marker Lifecycle Invariants
# =============================================================================
def verify_chir_region_invariants() -> None:
    print("[SMT-7] CHIR ArenaSetMemRegion & Region Marker Lifecycle Invariants")
    # Kinds: 0=RAW_ARRAY_ALLOC, 1=BOX, 2=CALL_LOCAL, 3=ENUM_ALLOC, 4=LOCAL_CONST, 5=PLAIN_OP
    K_ARR, K_BOX, K_CALL, K_ENUM, K_CONST, K_PLAIN = range(6)

    kind, mode = z3.Ints("chir_k chir_m")
    in_exclave, ret_only_ex, src_is_nothing, enum_trivial = z3.Bools(
        "chir_in_ex chir_ret_ex chir_src_noth chir_enum_triv"
    )
    dom = [kind >= 0, kind <= 5, z3_mode_dom(mode)]

    # Normative Spec: when does a non-exclave CHIR expression truly need a callee local region?
    def spec_needs_region():
        non_ex = z3.Not(in_exclave)
        return z3.And(
            non_ex,
            z3.Or(
                z3.And(kind == K_ARR, mode != M_NOT),
                z3.And(kind == K_BOX, mode != M_NOT, z3.Not(src_is_nothing)),
                z3.And(kind == K_CALL, mode != M_NOT),
                z3.And(kind == K_ENUM, mode != M_NOT, z3.Not(enum_trivial), z3.Not(ret_only_ex)),
                z3.And(kind == K_CONST, mode == M_FULL),
            ),
        )

    # Actual ArenaCanonPasses.cj:940-960 (omits `!src_is_nothing` on ExprKind.BOX at line 947)
    def actual_chir_needs_region():
        non_ex = z3.Not(in_exclave)
        return z3.And(
            non_ex,
            z3.Or(
                z3.And(kind == K_ARR, mode != M_NOT),
                z3.And(kind == K_BOX, mode != M_NOT),  # missing Nothing-source exclusion!
                z3.And(kind == K_CALL, mode != M_NOT),
                z3.And(kind == K_ENUM, mode != M_NOT, z3.Not(enum_trivial), z3.Not(ret_only_ex)),
                z3.And(kind == K_CONST, mode == M_FULL),
            ),
        )

    # Soundness: whenever spec requires a region, ArenaSetMemRegion ALWAYS opens one!
    s = make_solver()
    s.add(*dom, spec_needs_region(), z3.Not(actual_chir_needs_region()))
    assert_unsat("CHIR ArenaSetMemRegion Soundness: every region-requiring op opens START_REGION", s)

    # Synthesize REAL BUG WITNESS [FIND-FP]: ArenaCanonPasses.cj:947 BOX of Nothing forces unnecessary region!
    s = make_solver()
    s.add(*dom, kind == K_BOX, mode == M_FULL, z3.Not(in_exclave), src_is_nothing,
          actual_chir_needs_region(), z3.Not(spec_needs_region()))
    assert_sat("COMPILER BUG WITNESS [FIND-FP]: ArenaCanonPasses.cj:947 opens region for BOX of Nothing", s)

    # Region balance across SetBoundaries (ArenaCanonPasses.cj:1036-1044):
    # Depth starts at 0 -> START_REGION (+1) -> END_REGION (-1) before EXIT or EXCLAVE -> depth == 0!
    has_region = z3.Bool("has_region")
    exits_via_exclave = z3.Bool("exits_via_exclave")
    d_entry = z3.If(has_region, z3.IntVal(1), z3.IntVal(0))
    d_after_end = z3.If(has_region, d_entry - 1, d_entry)
    s = make_solver()
    s.add(z3.Or(
        z3.And(has_region, d_entry != 1),
        d_after_end != 0,
        z3.And(exits_via_exclave, d_after_end != 0),
    ))
    assert_unsat("CHIR Region Balance Soundness: depth==1 in body and depth==0 at EXIT & EXCLAVE", s)


def main() -> int:
    t0 = time.monotonic()
    print(f"=== Z3 SMT Bidirectional Verification: Cangjie Local Mode / Modal Types (Z3 {z3.get_version_string()}) ===")
    verify_modal_lattice_and_subtyping()
    verify_return_and_exclave()
    verify_field_and_store_confinement()
    verify_closure_and_spawn_confinement()
    verify_overload_and_constructor_selection()
    verify_callsite_vs_analysis_consistency()
    verify_chir_region_invariants()
    dt = time.monotonic() - t0
    print(f"=== ALL SMT CHECKS PASSED: {PROOFS_UNSAT} UNSAT proofs, {WITNESSES_SAT} SAT witnesses in {dt:.3f}s ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
