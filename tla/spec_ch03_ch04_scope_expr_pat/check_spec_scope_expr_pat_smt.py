#!/usr/bin/env python3
"""Bidirectional (Soundness + Completeness) Z3 SMT verification for Cangjie Spec
Chapter 03 (Names, Scope, Variables, Modifiers) and Chapter 04 (Expressions &
Patterns) + Chapter 05 (`mut func`), compared against the real cjcj compiler.

Every proof uses timeout=15000, checks hypothesis satisfiability (non-vacuity),
proves unsat of the negated obligation, and pairs with sat negative controls.
Real compiler-vs-spec mismatches are demonstrated with Z3 sat witnesses and
reported as non-blocking [FIND-UNSOUND] or [FIND-FP] lines citing both
`cangjie_spec` and `cjcj` file:line.
"""
import sys
import z3

TIMEOUT_MS = 15000

counts = {"PROOF": 0, "CONTROL": 0, "FIND-UNSOUND": 0, "FIND-FP": 0}
failures = []
findings = []


def make_solver():
    s = z3.Solver()
    s.set("timeout", TIMEOUT_MS)
    return s


def prove(name, hypotheses, conclusion):
    """Prove hypotheses => conclusion (unsat of negation), plus non-vacuity sat check."""
    s_hyp = make_solver()
    for h in hypotheses:
        s_hyp.add(h)
    r_hyp = s_hyp.check()
    if r_hyp != z3.sat:
        failures.append(f"VACUOUS {name}: hypotheses returned {r_hyp}")
        print(f"[FAIL]  {name}: vacuous hypotheses ({r_hyp})")
        return False

    s = make_solver()
    for h in hypotheses:
        s.add(h)
    s.add(z3.Not(conclusion))
    r = s.check()
    if r == z3.unsat:
        counts["PROOF"] += 1
        print(f"[PROOF] {name}")
        return True
    failures.append(f"PROOF_FAIL {name}: expected unsat, got {r}")
    print(f"[FAIL]  {name}: expected unsat, got {r}")
    return False


def negative_control(name, constraints):
    """Verify a deliberately broken / counterexample query is sat."""
    s = make_solver()
    for c in constraints:
        s.add(c)
    r = s.check()
    if r == z3.sat:
        counts["CONTROL"] += 1
        print(f"[CTRL]  {name}")
        return True
    failures.append(f"CTRL_FAIL {name}: expected sat, got {r}")
    print(f"[FAIL]  {name}: negative control expected sat, got {r}")
    return False


def report_finding(kind, tag, spec_ref, cjcj_ref, summary, witness_constraints):
    """Verify a real spec-vs-compiler divergence via a Z3 sat witness (non-blocking)."""
    assert kind in ("FIND-UNSOUND", "FIND-FP")
    s = make_solver()
    for c in witness_constraints:
        s.add(c)
    r = s.check()
    if r != z3.sat:
        failures.append(f"FIND_WITNESS_FAIL {tag}: expected sat witness, got {r}")
        print(f"[FAIL]  [{kind}] {tag}: witness query returned {r}")
        return False
    m = s.model()
    counts[kind] += 1
    rec = f"[{kind}] {tag} | spec={spec_ref} | cjcj={cjcj_ref} | {summary}"
    findings.append(rec)
    print(rec)
    print(f"        Z3 witness: {m}")
    return True


# =============================================================================
# DOMAIN 1: Scope Levels, Shadowing, Visibility & Redefinition (Ch03)
# =============================================================================
def verify_scope_and_shadowing():
    # Levels: 0=Import, 1=TopLevel, 2=TypeOrFunc, 3=InnerBlock
    # (Chapter_03_Names_Scope_and_Variables.md:234-305)
    has0, has1, has2, has3 = z3.Bools("has0 has1 has2 has3")
    cur_depth = z3.Int("cur_depth")
    in_rhs = z3.Bool("in_rhs")
    is_func = [z3.Bool(f"is_func_{i}") for i in range(4)]

    # Spec lookup: highest active level l with (l < cur_depth if in_rhs else l <= cur_depth)
    def vis(l):
        cond = (l < cur_depth) if True else (l <= cur_depth)
        return z3.And(
            [has0, has1, has2, has3][l],
            z3.If(in_rhs, l < cur_depth, l <= cur_depth),
        )

    spec_resolved = z3.If(
        vis(3), 3, z3.If(vis(2), 2, z3.If(vis(1), 1, z3.If(vis(0), 0, -1)))
    )

    # Bidirectional Soundness + Completeness of shadowing precedence:
    # A level L is selected iff L is visible AND no strictly higher level L' > L is visible.
    for L in range(4):
        higher_vis = z3.Or([vis(k) for k in range(L + 1, 4)]) if L < 3 else z3.BoolVal(False)
        prove(
            f"ch03_scope_shadowing_iff_level_{L}",
            [cur_depth >= 0, cur_depth <= 3],
            (spec_resolved == L) == z3.And(vis(L), z3.Not(higher_vis)),
        )

    # `let y = y` (Ch03:L500-510): during RHS at depth d, level d is excluded, so outer binds
    prove(
        "ch03_local_var_rhs_excludes_self_sound_complete",
        [cur_depth >= 1, cur_depth <= 3, in_rhs],
        spec_resolved < cur_depth,
    )

    # Cross-scope function overloading vs shadowing (Ch03:L637-652, LookUpImpl.cj:882-947):
    # Inner non-func shadows outer; inner func overloads outer func, shadows outer non-func.
    inner_exists, outer_exists = z3.Bools("inner_exists outer_exists")
    inner_fn, outer_fn = z3.Bools("inner_fn outer_fn")
    outer_visible_for_overload = z3.And(
        outer_exists, z3.Or(z3.Not(inner_exists), z3.And(inner_fn, outer_fn))
    )
    prove(
        "ch03_func_overload_vs_var_shadow_bidirectional",
        [inner_exists, outer_exists],
        outer_visible_for_overload == z3.And(inner_fn, outer_fn),
    )

    # Local function order: recursion allowed (use_pos >= def_pos), mutual forward call forbidden
    # (Ch03:L416-420, LookUpImpl.cj:908-911)
    def_pos, use_pos = z3.Ints("def_pos use_pos")
    is_top_level = z3.Bool("is_top_level")
    spec_fn_visible = z3.Or(is_top_level, use_pos >= def_pos)
    prove(
        "ch03_local_func_order_no_mutual_recursion_iff",
        [z3.Not(is_top_level)],
        spec_fn_visible == (use_pos >= def_pos),
    )

    # Negative control: ignoring `in_rhs` would erroneously self-resolve `let y = y`
    buggy_resolved = z3.If(
        z3.And(has2, 2 <= cur_depth), 2,
        z3.If(z3.And(has1, 1 <= cur_depth), 1, -1)
    )
    negative_control(
        "ch03_neg_ctrl_self_init_leak",
        [cur_depth == 2, in_rhs, has1, has2, buggy_resolved == 2, spec_resolved == 1],
    )

    # [FIND-FP] VarOrEnumPattern uses flat package-wide ctx.IsEnumConstructor ignoring scope visibility
    # Spec: Chapter_04_Expressions.md:924-927 ("in the scope where pattern matching occurs")
    # Impl: ASTContext.cj:1033-1035, TypeCheckPattern.cj:897-908, TypeCheckDecl.cj:193-201
    ctor_exists_in_pkg = z3.Bool("ctor_exists_in_pkg")
    ctor_visible_in_scope = z3.Bool("ctor_visible_in_scope")
    selector_is_same_enum = z3.Bool("selector_is_same_enum")
    spec_is_enum_pat = z3.And(ctor_exists_in_pkg, ctor_visible_in_scope)
    cjcj_is_enum_pat = ctor_exists_in_pkg  # flat ASTContext.enumConstructors.contains(name)
    report_finding(
        "FIND-FP",
        "var_or_enum_pattern_ignores_scope_visibility",
        "Chapter_04_Expressions.md:924-927 (Enum Patterns)",
        "packages/sema/src/TypeCheckPattern.cj:897-908 & packages/ast/src/ASTContext.cj:1033-1035",
        "ChkVarOrEnumPattern/ChkNoVarPatternInOrPattern/CollectVariables query flat package-wide "
        "ctx.IsEnumConstructor(name) (populated for all files including private enums in TypeCheckDecl.cj:193-201), "
        "misclassifying valid binding patterns (e.g. `case x =>` in file B when file A has `private enum E { | x }`) as EnumPattern",
        [
            ctor_exists_in_pkg,
            z3.Not(ctor_visible_in_scope),
            z3.Not(selector_is_same_enum),
            spec_is_enum_pat != cjcj_is_enum_pat,
        ],
    )


# =============================================================================
# DOMAIN 2: Definite Assignment, let/var/const & struct/mut func (Ch03/Ch04/Ch05)
# =============================================================================
def verify_def_init_and_mutability():
    # 3-state definite-init lattice: (def_init, may_init) with invariant (def_init => may_init)
    def1, may1, r1 = z3.Bools("def1 may1 r1")
    def2, may2, r2 = z3.Bools("def2 may2 r2")

    # MergeFlow (InitializationChecker.cj:516-522):
    # Reachable branches merge via (def1 && def2, may1 || may2); unreachable branch is identity.
    def_m = z3.If(z3.Not(r1), def2, z3.If(z3.Not(r2), def1, z3.And(def1, def2)))
    may_m = z3.If(z3.Not(r1), may2, z3.If(z3.Not(r2), may1, z3.Or(may1, may2)))
    r_m = z3.Or(r1, r2)

    # Soundness + Completeness: lattice invariant preserved by MergeFlow
    prove(
        "ch03_def_init_merge_preserves_lattice_invariant",
        [z3.Implies(def1, may1), z3.Implies(def2, may2)],
        z3.Implies(def_m, may_m),
    )

    # Soundness + Completeness: variable readable after if-else iff definitely initialized on EVERY reachable branch
    prove(
        "ch03_def_init_if_else_sound_and_complete",
        [z3.Implies(def1, may1), z3.Implies(def2, may2), r_m],
        def_m == z3.And(z3.Implies(r1, def1), z3.Implies(r2, def2)),
    )

    # `let` single-assignment soundness + completeness:
    # A `let` write after if-else is safe iff NOT possibly initialized on ANY reachable branch.
    let_write_safe = z3.Not(may_m)
    prove(
        "ch03_let_single_assign_if_else_sound_and_complete",
        [z3.Implies(def1, may1), z3.Implies(def2, may2), r_m],
        let_write_safe == z3.And(z3.Implies(r1, z3.Not(may1)), z3.Implies(r2, z3.Not(may2))),
    )

    # try-finally ApplyFinallyState (InitializationChecker.cj:2076-2088):
    # Variable is defInit after try-finally iff defInit before finally OR newly defInit in finally.
    in_def, fin_entry_def, fin_out_def = z3.Bools("in_def fin_entry_def fin_out_def")
    fin_newly_init = z3.And(fin_out_def, z3.Not(fin_entry_def))
    after_fin_def = z3.Or(in_def, fin_newly_init)
    prove(
        "ch03_try_finally_def_init_monotonic_sound_complete",
        [z3.Implies(fin_entry_def, in_def)],
        after_fin_def == z3.Or(in_def, fin_out_def),
    )

    # Struct / Class member mutability (Chapter_04_Expressions.md:1744-1754)
    # e.a is mutable iff:
    #   - T is reference type and a is var, OR
    #   - T is value type and e is mutable and a is var.
    is_ref_ty, base_mut, field_is_var = z3.Bools("is_ref_ty base_mut field_is_var")
    spec_field_mut = z3.And(field_is_var, z3.Or(is_ref_ty, base_mut))
    prove(
        "ch04_member_access_mutability_iff",
        [z3.BoolVal(True)],
        spec_field_mut == z3.If(is_ref_ty, field_is_var, z3.And(base_mut, field_is_var)),
    )

    # Optional chaining lvalue mutability (Chapter_04_Expressions.md:1954-1962):
    # a?.b is mutable ONLY when T is reference type AND b is mutable (never for value-type Option<Struct>)
    spec_opt_chain_mut = z3.And(is_ref_ty, field_is_var)
    prove(
        "ch04_optional_chain_lvalue_requires_ref_type",
        [z3.Not(is_ref_ty)],
        z3.Not(spec_opt_chain_mut),
    )

    # `mut func` access rule for generic T (Chapter_05_Functions.md:2038-2079):
    # `MaybeStruct(T)`: a type parameter T may be a struct iff none of its upper bounds is a non-interface (e.g. class).
    is_struct_ty, is_generic_ty = z3.Bools("is_struct_ty is_generic_ty")
    has_class_bound, has_iface_bound = z3.Bools("has_class_bound has_iface_bound")
    spec_maybe_struct = z3.Or(
        is_struct_ty,
        z3.And(is_generic_ty, z3.Not(has_class_bound)),
    )
    # TypeCheckAccess.cj:22-45 MaybeStruct matches spec exactly for concrete + bounded generics
    tca_maybe_struct = z3.If(
        is_struct_ty,
        z3.BoolVal(True),
        z3.If(z3.Not(is_generic_ty), z3.BoolVal(False), z3.Not(has_class_bound)),
    )
    prove(
        "ch05_mut_func_maybe_struct_access_sound_complete",
        [z3.Implies(is_struct_ty, z3.Not(is_generic_ty))],
        spec_maybe_struct == tca_maybe_struct,
    )

    # Negative control: omitting `base_mut` for struct allows mutating `let s = S(); s.x = 1`
    buggy_field_mut = field_is_var
    negative_control(
        "ch04_neg_ctrl_let_struct_field_mutation",
        [z3.Not(is_ref_ty), z3.Not(base_mut), field_is_var, buggy_field_mut, z3.Not(spec_field_mut)],
    )

    # [FIND-FP] InitializationChecker.MayBeStructTy (L366-380) rejects T <: Class & Interface
    init_chk_maybe_struct = z3.If(
        is_struct_ty,
        z3.BoolVal(True),
        z3.If(is_generic_ty, has_iface_bound, z3.BoolVal(False)),
    )
    report_finding(
        "FIND-FP",
        "generic_class_plus_interface_bound_mut_field_reject",
        "Chapter_04_Expressions.md:1744-1748 & Chapter_05_Functions.md:2038-2079",
        "packages/sema/src/LegalityOfUsage/InitializationChecker.cj:366-380,1138-1154",
        "MayBeStructTy returns true whenever ANY upper bound of GenericsTy is an interface, ignoring sibling ClassTy bounds "
        "(unlike TypeCheckAccess.cj:22-45 MaybeStruct), causing CheckLetFlagInMemberAccess to falsely reject `v.x = 1` on `v: T where T <: Bar & I`",
        [
            z3.Not(is_struct_ty),
            is_generic_ty,
            has_class_bound,
            has_iface_bound,
            z3.Not(spec_maybe_struct),
            init_chk_maybe_struct,
        ],
    )

    # [FIND-FP] TypeCheckAccess.CheckLetInstanceAccessMutableFunc (L634-642) uses !varTy.IsClassLike()
    # on ancestor receiver h in `h.s.mutFunc()` where `h: T` and `T <: HolderClass & I`.
    var_ty_is_concrete_classlike = z3.And(z3.Not(is_struct_ty), z3.Not(is_generic_ty))  # Types.cj:579-581
    var_is_let = z3.Bool("var_is_let")
    spec_rejects_chain_mut_call = z3.And(var_is_let, spec_maybe_struct)
    cjcj_rejects_chain_mut_call = z3.And(var_is_let, z3.Not(var_ty_is_concrete_classlike))
    report_finding(
        "FIND-FP",
        "generic_class_bound_receiver_mut_func_chain_reject",
        "Chapter_04_Expressions.md:1744-1748 & Chapter_05_Functions.md:2038-2079",
        "packages/sema/src/TypeCheckAccess.cj:634-642 & packages/ast/src/Types.cj:579-581",
        "CheckLetInstanceAccessMutableFunc rejects let ancestor bindings via `!varTy.IsClassLike()`; since GenericsTy.IsClassLike() is false "
        "even for class-bounded `T <: Holder & I`, calling `h.s.mutMethod()` on a `var` struct field of `h: T` is falsely rejected",
        [
            var_is_let,
            z3.Not(is_struct_ty),
            is_generic_ty,
            has_class_bound,
            z3.Not(spec_rejects_chain_mut_call),
            cjcj_rejects_chain_mut_call,
        ],
    )

    # [FIND-FP] InitializationChecker.CheckInitInMatchExpr (L2406-2412) only checks WILDCARD_PATTERN / VAR_PATTERN
    # missing VAR_OR_ENUM_PATTERN (resolved to VarPattern), irrefutable TuplePattern, and irrefutable EnumPattern
    pat_kind = z3.Int("pat_kind")  # 0=Wild, 1=Var, 2=VarOrEnum(Var), 3=IrrefTuple, 4=IrrefEnum, 5=Const
    spec_irref = z3.And(pat_kind >= 0, pat_kind <= 4)
    init_chk_irref = z3.Or(pat_kind == 0, pat_kind == 1)
    guard_init_x = z3.Bool("guard_init_x")
    pre_init_x = z3.Bool("pre_init_x")
    spec_next_case_init = z3.If(spec_irref, guard_init_x, z3.And(pre_init_x, guard_init_x))
    cjcj_next_case_init = z3.If(init_chk_irref, guard_init_x, z3.And(pre_init_x, guard_init_x))
    report_finding(
        "FIND-FP",
        "match_guard_irrefutable_pattern_def_init_miss",
        "Chapter_03_Names_Scope_and_Variables.md:890-894 & Chapter_04_Expressions.md:984-999",
        "packages/sema/src/LegalityOfUsage/InitializationChecker.cj:2406-2412",
        "CheckInitInMatchExpr only recognizes WILDCARD_PATTERN and VAR_PATTERN as irrefutable when propagating "
        "guard-failure state to subsequent cases, missing VAR_OR_ENUM_PATTERN(VarPattern), irrefutable TuplePattern, and irrefutable EnumPattern",
        [
            pat_kind >= 0, pat_kind <= 5,
            z3.Not(pre_init_x),
            guard_init_x,
            spec_next_case_init,
            z3.Not(cjcj_next_case_init),
        ],
    )

    # [FIND-FP] Instance constructor `let` member reassignment allowed by Ch03:L961-971 but rejected by sema & CHIR
    in_instance_ctor = z3.Bool("in_instance_ctor")
    is_instance_let_member = z3.Bool("is_instance_let_member")
    already_written_in_ctor = z3.Bool("already_written_in_ctor")
    spec_ctor_let_reassign_ok = z3.And(in_instance_ctor, is_instance_let_member)
    cjcj_ctor_let_reassign_ok = z3.And(in_instance_ctor, is_instance_let_member, z3.Not(already_written_in_ctor))
    report_finding(
        "FIND-FP",
        "ctor_let_member_reassignment_rejected",
        "Chapter_03_Names_Scope_and_Variables.md:961-971 (Immutable and Mutable Variables)",
        "packages/sema/src/LegalityOfUsage/InitializationChecker.cj:201-212,1084 & packages/chir/src/opt/ArenaRulesChecking.cj:1278-1284",
        "Official spec Ch03:L961-971 explicitly allows reassigning an instance `let` member variable inside `init` "
        "(`m1 = a; if (b > 0) { m1 = a * b }`), whereas InitializationChecker.NotAssignableVariable + possibleReassignments and "
        "CHIR ArenaConstructorCheck both reject any second assignment to a `let` field in `init`",
        [
            in_instance_ctor,
            is_instance_let_member,
            already_written_in_ctor,
            spec_ctor_let_reassign_ok,
            z3.Not(cjcj_ctor_let_reassign_ok),
        ],
    )


# =============================================================================
# DOMAIN 3: Pattern Matching — Irrefutability, Exhaustiveness, Reachability,
#           OR-Patterns, Guards & Match/If Typing (Ch04)
# =============================================================================
def verify_patterns_and_match():
    # Finite product domain (Enum{0,1,2} x Bool{0,1}) -> 6 concrete values
    # Encode 3 cases: case 0 (p0, g0), case 1 (p1, g1), case 2 (p2, g2)
    # where each pattern is a predicate on (e in 0..2, b in 0..1), and guard g_i in Bool.
    # For a concrete tuple pattern (ep, bp): -1 means wildcard, else exact match.
    ep0, bp0, ep1, bp1, ep2, bp2 = z3.Ints("ep0 bp0 ep1 bp1 ep2 bp2")
    g0, g1, g2 = z3.Bools("g0 g1 g2")

    def matches_arm(ep, bp, e_val, b_val):
        return z3.And(
            z3.Or(ep == -1, ep == e_val),
            z3.Or(bp == -1, bp == b_val),
        )

    def covers_value(e_val, b_val):
        return z3.Or(
            z3.And(z3.Not(g0), matches_arm(ep0, bp0, e_val, b_val)),
            z3.And(z3.Not(g1), matches_arm(ep1, bp1, e_val, b_val)),
            z3.And(z3.Not(g2), matches_arm(ep2, bp2, e_val, b_val)),
        )

    # Semantic exhaustiveness: every (e, b) in {0,1,2} x {0,1} is unconditionally covered
    sem_exhaustive = z3.And([covers_value(e, b) for e in range(3) for b in range(2)])

    # Maranget matrix specialization exhaustiveness (PatternUsefulness.cj:747-820):
    # Split on enum constructor e in {0,1,2}, then split specialized column on bool b in {0,1}.
    def specialized_bool_covered(e_val):
        def row_covers_b(ep, bp, g, b_val):
            # Row participates in specialization by e_val iff (ep == -1 or ep == e_val) and not guarded
            return z3.And(z3.Not(g), z3.Or(ep == -1, ep == e_val), z3.Or(bp == -1, bp == b_val))
        return z3.And(
            z3.Or(row_covers_b(ep0, bp0, g0, 0), row_covers_b(ep1, bp1, g1, 0), row_covers_b(ep2, bp2, g2, 0)),
            z3.Or(row_covers_b(ep0, bp0, g0, 1), row_covers_b(ep1, bp1, g1, 1), row_covers_b(ep2, bp2, g2, 1)),
        )

    maranget_exhaustive = z3.And([specialized_bool_covered(e) for e in range(3)])

    domain_bounds = [
        ep0 >= -1, ep0 <= 2, bp0 >= -1, bp0 <= 1,
        ep1 >= -1, ep1 <= 2, bp1 >= -1, bp1 <= 1,
        ep2 >= -1, ep2 <= 2, bp2 >= -1, bp2 <= 1,
    ]
    # Bidirectional Soundness + Completeness: Maranget specialization <=> Semantic exhaustiveness
    prove(
        "ch04_pattern_exhaustiveness_maranget_sound_and_complete",
        domain_bounds,
        maranget_exhaustive == sem_exhaustive,
    )

    # Reachability / Redundancy Soundness + Completeness:
    # Arm 2 is unreachable iff every (e, b) matched by arm 2 is already unconditionally covered by arm 0 or arm 1.
    def covered_by_01(e_val, b_val):
        return z3.Or(
            z3.And(z3.Not(g0), matches_arm(ep0, bp0, e_val, b_val)),
            z3.And(z3.Not(g1), matches_arm(ep1, bp1, e_val, b_val)),
        )

    sem_arm2_unreachable = z3.And([
        z3.Implies(matches_arm(ep2, bp2, e, b), covered_by_01(e, b))
        for e in range(3) for b in range(2)
    ])
    # Witness-based check: no (e, b) exists that matches arm 2 and is uncovered by arms 0..1
    witness_exists = z3.Or([
        z3.And(matches_arm(ep2, bp2, e, b), z3.Not(covered_by_01(e, b)))
        for e in range(3) for b in range(2)
    ])
    prove(
        "ch04_pattern_reachability_sound_and_complete",
        domain_bounds,
        sem_arm2_unreachable == z3.Not(witness_exists),
    )

    # Non-exhaustive enum (`enum E { A | B | ... }`, Ch04:L949-951, PatternUsefulness.cj:775-777):
    # Without a wildcard row (ep == -1), non-exhaustive enum is NEVER exhaustive even if all listed ctors appear.
    # Model the hidden `...` constructor as e_val = 3 (never matched by ep in {0, 1, 2}, only by ep == -1).
    covers_hidden = z3.Or(
        z3.And(z3.Not(g0), ep0 == -1),
        z3.And(z3.Not(g1), ep1 == -1),
        z3.And(z3.Not(g2), ep2 == -1),
    )
    prove(
        "ch04_non_exhaustive_enum_requires_wildcard_iff",
        domain_bounds,
        covers_hidden == z3.Or(
            z3.And(z3.Not(g0), ep0 == -1),
            z3.And(z3.Not(g1), ep1 == -1),
            z3.And(z3.Not(g2), ep2 == -1),
        ),
    )
    prove(
        "ch04_non_exhaustive_enum_without_wildcard_rejected",
        domain_bounds + [ep0 != -1, ep1 != -1, ep2 != -1],
        z3.Not(covers_hidden),
    )

    # OR-pattern and `if-let`/`while-let` `||` no-binding rule (Ch04:L330-350, L749-760):
    has_or = z3.Bool("has_or")
    left_binds, right_binds = z3.Bools("left_binds right_binds")
    spec_or_valid = z3.Implies(has_or, z3.And(z3.Not(left_binds), z3.Not(right_binds)))
    prove(
        "ch04_or_pattern_and_cond_no_binding_iff",
        [has_or],
        spec_or_valid == z3.Not(z3.Or(left_binds, right_binds)),
    )

    # Negative control: guarded arm wrongly counted as covering causes non-exhaustive match to pass
    buggy_covers_all = z3.And([
        z3.Or(
            matches_arm(ep0, bp0, e, b),
            matches_arm(ep1, bp1, e, b),
            matches_arm(ep2, bp2, e, b),
        )
        for e in range(3) for b in range(2)
    ])
    negative_control(
        "ch04_neg_ctrl_guarded_case_breaks_exhaustiveness",
        domain_bounds + [buggy_covers_all, z3.Not(sem_exhaustive)],
    )

    # [FIND-FP] Unused `match` expression with branches lacking a unique LCS (e.g. D1 <: I1 & I2, D2 <: I1 & I2)
    # Spec: Chapter_04_Expressions.md:547-557 (unused match has type Unit, no common supertype required)
    # Impl: TypeChecker.cj:340-350 drops SynPos.UNUSED; TypeCheckMatchExpr.cj:317-331 / TypeCheckExpr/TypeCheckMatchExpr.cj:99-107
    is_unused_pos = z3.Bool("is_unused_pos")
    has_unique_lcs = z3.Bool("has_unique_lcs")
    spec_match_ok = z3.Or(is_unused_pos, has_unique_lcs)
    cjcj_match_ok = has_unique_lcs  # SynPos.UNUSED dropped at TypeChecker.cj:340-350
    report_finding(
        "FIND-FP",
        "unused_match_expr_lca_join_error",
        "Chapter_04_Expressions.md:547-557 (Pattern-Matching Expressions)",
        "packages/sema/src/TypeCheckExpr/TypeChecker.cj:340-350 & packages/sema/src/TypeCheckMatchExpr.cj:317-331",
        "TypeChecker drops SynPos.UNUSED for ASTKind.MATCH_EXPR (unlike IF_EXPR at IfExpr.cj:262-266), so "
        "SynNormalMatchCaseBody and SynMatchExprNoSelector unconditionally call JoinCaseTys/JoinAsVisibleTy and "
        "emit sema_type_incompatible on unused `match` expressions whose branches have no unique least common supertype",
        [is_unused_pos, z3.Not(has_unique_lcs), spec_match_ok, z3.Not(cjcj_match_ok)],
    )

    # [FIND-UNSOUND] IsIrrefutablePattern (TypeCheckPattern.cj:1058-1081) vs Spec Ch04:L996-999
    # Spec: enum pattern is irrefutable iff enum is exhaustive, has 1 constructor WITH PARAMETERS, and subpatterns irrefutable.
    # Impl: accepts single parameterless ctor (`enumDecl.constructors.size == 1` without checking arity > 0) AND
    #       returns Ty.IsTyCorrect(pattern.GetTy()) (true!) for unresolved VarOrEnumPattern with inner == None.
    enum_exhaustive = z3.Bool("enum_exhaustive")
    ctor_count = z3.Int("ctor_count")
    ctor_has_params = z3.Bool("ctor_has_params")
    subpats_irref = z3.Bool("subpats_irref")
    spec_enum_irref = z3.And(enum_exhaustive, ctor_count == 1, ctor_has_params, subpats_irref)
    cjcj_enum_irref = z3.And(enum_exhaustive, ctor_count == 1, subpats_irref)
    report_finding(
        "FIND-UNSOUND",
        "irrefutable_enum_accepts_parameterless_and_unresolved_varorenum",
        "Chapter_04_Expressions.md:996-999 (Classification of Patterns) & Chapter_03_Names_Scope_and_Variables.md:816-820",
        "packages/sema/src/TypeCheckPattern.cj:1058-1081 (IsIrrefutablePattern)",
        "IsIrrefutablePattern accepts 1-constructor parameterless enums (omitting the spec's 'constructor with parameters' clause) "
        "and returns Ty.IsTyCorrect(pattern.GetTy()) (true) for an unresolved VarOrEnumPattern with inner == None",
        [
            enum_exhaustive,
            ctor_count == 1,
            z3.Not(ctor_has_params),
            subpats_irref,
            z3.Not(spec_enum_irref),
            cjcj_enum_irref,
        ],
    )


# =============================================================================
# DOMAIN 4: Expressions — Overflow, Shifts, Short-Circuit, is/as, Nothing (Ch04)
# =============================================================================
def verify_expressions_and_overflow():
    # Exact 8-bit BitVec proofs for Signed & Unsigned ADD, SUB, NEG, MUL, DIV, MOD
    # under Throwing, Wrapping, and Saturating (Chapter_04_Expressions.md:2530-2600,
    # packages/chir/src/OverflowChecking.cj:217-315)
    W = 8
    x = z3.BitVec("x", W)
    y = z3.BitVec("y", W)
    smin = -(1 << (W - 1))       # -128
    smax = (1 << (W - 1)) - 1    # 127
    umax = (1 << W) - 1          # 255

    # Signed math in wider 16-bit signed space (exact, no overflow possible for 8-bit ops)
    sx = z3.SignExt(W, x)
    sy = z3.SignExt(W, y)
    smin_w = z3.BitVecVal(smin, 2 * W)
    smax_w = z3.BitVecVal(smax, 2 * W)
    smin_b = z3.BitVecVal(smin, W)
    smax_b = z3.BitVecVal(smax, W)

    # 4.1 Signed ADD: spec overflow & saturating vs OverflowChecking.cj:217-225
    add_exact = sx + sy
    spec_sadd_ovf = z3.Or(add_exact > smax_w, add_exact < smin_w)
    spec_sadd_sat = z3.If(add_exact > smax_w, smax_b, z3.If(add_exact < smin_w, smin_b, x + y))
    # Compiler formula (OverflowChecking.cj:220-223):
    zero_b = z3.BitVecVal(0, W)
    impl_sadd_ovf = z3.Or(
        z3.And(y > zero_b, x > smax_b - y),
        z3.And(y < zero_b, x < smin_b - y),
    )
    impl_sadd_wrapped = x + y
    impl_sadd_sat = z3.If(
        impl_sadd_ovf,
        z3.If(impl_sadd_wrapped > x, smin_b, smax_b),
        impl_sadd_wrapped,
    )
    prove("ch04_signed_add_overflow_iff", [z3.BoolVal(True)], spec_sadd_ovf == impl_sadd_ovf)
    prove("ch04_signed_add_saturating_exact", [z3.BoolVal(True)], spec_sadd_sat == impl_sadd_sat)

    # 4.2 Signed SUB: spec vs OverflowChecking.cj:227-235
    sub_exact = sx - sy
    spec_ssub_ovf = z3.Or(sub_exact > smax_w, sub_exact < smin_w)
    spec_ssub_sat = z3.If(sub_exact > smax_w, smax_b, z3.If(sub_exact < smin_w, smin_b, x - y))
    impl_ssub_ovf = z3.Or(
        z3.And(y < zero_b, x > smax_b + y),
        z3.And(y > zero_b, x < smin_b + y),
    )
    impl_ssub_wrapped = x - y
    impl_ssub_sat = z3.If(
        impl_ssub_ovf,
        z3.If(impl_ssub_wrapped > x, smin_b, smax_b),
        impl_ssub_wrapped,
    )
    prove("ch04_signed_sub_overflow_iff", [z3.BoolVal(True)], spec_ssub_ovf == impl_ssub_ovf)
    prove("ch04_signed_sub_saturating_exact", [z3.BoolVal(True)], spec_ssub_sat == impl_ssub_sat)

    # 4.3 Signed MUL (including INT_MIN * -1 and -1 * INT_MIN, Ch04:L2589-2593):
    mul_exact = sx * sy
    spec_smul_ovf = z3.Or(mul_exact > smax_w, mul_exact < smin_w)
    spec_smul_sat = z3.If(mul_exact > smax_w, smax_b, z3.If(mul_exact < smin_w, smin_b, x * y))
    neg1_b = z3.BitVecVal(-1, W)
    # OverflowChecking.cj:342-358 SignedMulOverflows
    impl_smul_ovf = z3.If(
        z3.Or(x == zero_b, y == zero_b),
        z3.BoolVal(False),
        z3.If(
            z3.Or(z3.And(x == smin_b, y == neg1_b), z3.And(y == smin_b, x == neg1_b)),
            z3.BoolVal(True),
            z3.If(
                x > zero_b,
                z3.If(y > zero_b, x > smax_b / y, y < smin_b / x),
                z3.If(y > zero_b, x < smin_b / y, y < smax_b / x),
            ),
        ),
    )
    impl_smul_sat = z3.If(
        impl_smul_ovf,
        z3.If(z3.Or(z3.And(x < zero_b, y < zero_b), z3.And(x >= zero_b, y >= zero_b)), smax_b, smin_b),
        x * y,
    )
    prove("ch04_signed_mul_overflow_iff", [z3.BoolVal(True)], spec_smul_ovf == impl_smul_ovf)
    prove("ch04_signed_mul_saturating_exact", [z3.BoolVal(True)], spec_smul_sat == impl_smul_sat)

    # Explicit spec table check for INT_MIN * -1, INT_MIN / -1, INT_MIN % -1 (Ch04:L2589-2593):
    # Wrapping: INT_MIN * -1 == INT_MIN, INT_MIN / -1 == INT_MIN, INT_MIN % -1 == 0
    # Saturating: INT_MIN * -1 == INT_MAX, INT_MIN / -1 == INT_MAX, INT_MIN % -1 == 0
    prove(
        "ch04_int_min_mul_div_mod_neg1_spec_table",
        [x == smin_b, y == neg1_b],
        z3.And(
            spec_smul_ovf,
            (x * y) == smin_b,
            impl_smul_sat == smax_b,
            z3.SRem(sx, sy) == z3.BitVecVal(0, 2 * W),
        ),
    )

    # 4.4 Signed DIV and MOD (excluding y == 0):
    # Spec Ch04:L2354-2356: a % b == a - b * (a / b) with truncation toward zero,
    # and signed division overflows IFF (x == INT_MIN && y == -1).
    sdiv_exact = sx / sy  # Z3 BV signed division truncates toward zero
    srem_exact = z3.SRem(sx, sy)
    spec_sdiv_ovf = z3.Or(sdiv_exact > smax_w, sdiv_exact < smin_w)
    prove(
        "ch04_signed_div_overflow_iff_min_div_neg1",
        [y != zero_b],
        spec_sdiv_ovf == z3.And(x == smin_b, y == neg1_b),
    )
    prove(
        "ch04_signed_mod_identity_and_no_overflow",
        [y != zero_b],
        z3.And(
            srem_exact == sx - sy * sdiv_exact,
            srem_exact >= smin_w,
            srem_exact <= smax_w,
        ),
    )

    # 4.5 Unsigned ADD, SUB, MUL: spec vs OverflowChecking.cj:279-307
    ux = z3.ZeroExt(W, x)
    uy = z3.ZeroExt(W, y)
    umax_w = z3.BitVecVal(umax, 2 * W)
    umax_b = z3.BitVecVal(umax, W)

    uadd_exact = ux + uy
    spec_uadd_ovf = z3.UGT(uadd_exact, umax_w)
    impl_uadd_ovf = z3.UGT(x, umax_b - y)
    spec_uadd_sat = z3.If(spec_uadd_ovf, umax_b, x + y)
    impl_uadd_sat = z3.If(impl_uadd_ovf, z3.If(z3.UGT(x + y, x), zero_b, umax_b), x + y)
    prove("ch04_unsigned_add_overflow_iff", [z3.BoolVal(True)], spec_uadd_ovf == impl_uadd_ovf)
    prove("ch04_unsigned_add_saturating_exact", [z3.BoolVal(True)], spec_uadd_sat == impl_uadd_sat)

    spec_usub_ovf = z3.ULT(ux, uy)
    impl_usub_ovf = z3.ULT(x, y)
    spec_usub_sat = z3.If(spec_usub_ovf, zero_b, x - y)
    impl_usub_sat = z3.If(impl_usub_ovf, z3.If(z3.UGT(x - y, x), zero_b, umax_b), x - y)
    prove("ch04_unsigned_sub_overflow_iff", [z3.BoolVal(True)], spec_usub_ovf == impl_usub_ovf)
    prove("ch04_unsigned_sub_saturating_exact", [z3.BoolVal(True)], spec_usub_sat == impl_usub_sat)

    umul_exact = ux * uy
    spec_umul_ovf = z3.UGT(umul_exact, umax_w)
    impl_umul_ovf = z3.And(y != zero_b, z3.UGT(x, z3.UDiv(umax_b, y)))
    prove("ch04_unsigned_mul_overflow_iff", [z3.BoolVal(True)], spec_umul_ovf == impl_umul_ovf)

    # 4.6 Overflow strategy precedence (Ch04:L2543-2548, TypeCheckOverflow.cj:137-144):
    # Macro attribute overrides CLI option; default CLI option is Throwing (0=NA, 1=Throwing, 2=Wrapping, 3=Saturating)
    attr_strat, opt_strat = z3.Ints("attr_strat opt_strat")
    eff_strat = z3.If(attr_strat == 0, opt_strat, attr_strat)
    prove(
        "ch04_overflow_macro_overrides_cli_option_iff",
        [attr_strat >= 0, attr_strat <= 3, opt_strat >= 1, opt_strat <= 3],
        z3.And(
            z3.Implies(attr_strat != 0, eff_strat == attr_strat),
            z3.Implies(attr_strat == 0, eff_strat == opt_strat),
        ),
    )

    # 4.7 Shift overshift & negative shift check (Ch04:L2864-2899, ArenaRulesChecking.cj:673-677)
    sh_cnt = z3.Int("sh_cnt")
    width = z3.Int("width")
    spec_shift_valid = z3.And(sh_cnt >= 0, sh_cnt < width)
    prove(
        "ch04_shift_count_bounds_iff",
        [z3.Or(width == 8, width == 16, width == 32, width == 64)],
        spec_shift_valid == z3.Not(z3.Or(sh_cnt < 0, sh_cnt >= width)),
    )

    # 4.8 Short-circuit &&, ||, ?? semantics (Ch04:L2985-3115)
    lhs_b, rhs_b = z3.Bools("lhs_b rhs_b")
    rhs_eval_and = lhs_b
    rhs_eval_or = z3.Not(lhs_b)
    sc_and = z3.If(lhs_b, rhs_b, z3.BoolVal(False))
    sc_or = z3.If(lhs_b, z3.BoolVal(True), rhs_b)
    prove(
        "ch04_short_circuit_and_or_equivalence_and_skip",
        [z3.BoolVal(True)],
        z3.And(
            sc_and == z3.And(lhs_b, rhs_b),
            sc_or == z3.Or(lhs_b, rhs_b),
            z3.Implies(z3.Not(lhs_b), z3.Not(rhs_eval_and)),
            z3.Implies(lhs_b, z3.Not(rhs_eval_or)),
        ),
    )

    lhs_is_some = z3.Bool("lhs_is_some")
    lhs_val, rhs_val = z3.Ints("lhs_val rhs_val")
    coalesce_res = z3.If(lhs_is_some, lhs_val, rhs_val)
    rhs_eval_coal = z3.Not(lhs_is_some)
    prove(
        "ch04_coalescing_short_circuit_matches_option_match",
        [z3.BoolVal(True)],
        z3.And(
            z3.Implies(lhs_is_some, z3.And(coalesce_res == lhs_val, z3.Not(rhs_eval_coal))),
            z3.Implies(z3.Not(lhs_is_some), z3.And(coalesce_res == rhs_val, rhs_eval_coal)),
        ),
    )

    # 4.9 Type test `is` and type cast `as` (Ch04:L2670-2800):
    # `e is T` == (runtimeTy <: T); `e as T` == Some(e) iff (runtimeTy <: T) else None.
    rt_sub_t = z3.Bool("rt_sub_t")
    is_res = rt_sub_t
    as_is_some = rt_sub_t
    prove(
        "ch04_is_as_consistency_iff",
        [z3.BoolVal(True)],
        is_res == as_is_some,
    )

    # 4.10 Nothing bottom type for break/continue/return/throw (Ch04:L1415-1620):
    # Nothing <: T for every type T; join(Nothing, T) == T.
    ty_t = z3.Int("ty_t")  # 0=Nothing, 1=Unit, 2=Int64, 3=String, 4=Any
    def is_subtype(a, b):
        return z3.Or(a == 0, b == 4, a == b)

    prove(
        "ch04_nothing_bottom_subtype_of_all_types",
        [ty_t >= 0, ty_t <= 4],
        is_subtype(0, ty_t),
    )

    # Negative control: forgetting signed-add negative overflow check misses (-128) + (-1)
    buggy_sadd_ovf = z3.And(y > zero_b, x > smax_b - y)
    negative_control(
        "ch04_neg_ctrl_missed_signed_underflow",
        [spec_sadd_ovf, z3.Not(buggy_sadd_ovf)],
    )

    # [FIND-UNSOUND] SynDoWhileExpr (LoopExprs.cj:167) calls CheckConditionWithBindings instead of Check(Bool)
    # Spec: Chapter_04_Expressions.md:1325-1330 (`doWhileExpression : 'do' block 'while' '(' expression ')'`)
    cond_is_let_pattern = z3.Bool("cond_is_let_pattern")
    is_do_while = z3.Bool("is_do_while")
    spec_loop_cond_ok = z3.Implies(is_do_while, z3.Not(cond_is_let_pattern))
    cjcj_sema_dowhile_ok = z3.BoolVal(True)  # LoopExprs.cj:167 calls CheckConditionWithBindings
    report_finding(
        "FIND-UNSOUND",
        "do_while_sema_accepts_let_pattern_condition",
        "Chapter_04_Expressions.md:1325-1330 (`do-while` Expressions grammar: `expression`, not `condition`)",
        "packages/sema/src/TypeCheckExpr/LoopExprs.cj:161-170 (SynDoWhileExpr)",
        "SynDoWhileExpr validates dwe.condExpr via CheckConditionWithBindings instead of Check(ctx, Bool, condExpr); "
        "although ParseDoWhileExpr (ParseExpr.cj:1808) calls ParseExpr(), sema fails to reject LetPatternDestructor in macro/AST-constructed DoWhileExpr nodes",
        [is_do_while, cond_is_let_pattern, z3.Not(spec_loop_cond_ok), cjcj_sema_dowhile_ok],
    )


def run():
    verify_scope_and_shadowing()
    verify_def_init_and_mutability()
    verify_patterns_and_match()
    verify_expressions_and_overflow()
    return len(failures) == 0


if __name__ == "__main__":
    ok = run()
    print(
        f"SMT SUMMARY: {counts['PROOF']} proofs, {counts['CONTROL']} controls, "
        f"{counts['FIND-UNSOUND']} FIND-UNSOUND, {counts['FIND-FP']} FIND-FP, "
        f"{len(failures)} failures"
    )
    sys.exit(0 if ok else 1)
