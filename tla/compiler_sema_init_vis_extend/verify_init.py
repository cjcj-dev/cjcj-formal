"""Z3 SMT verification of cjcj definite initialization, let single-assignment, and this-escape rules.

Models transcribed from:
  - packages/sema/src/LegalityOfUsage/InitializationChecker.cj
  - packages/sema/src/TypeCheckExpr/ClosureCapture.cj
"""
from harness import find, prove, z3


def make_state(prefix):
    """InitFlowState(reachable, definite, possible, writes) for a tracked variable v."""
    return (
        z3.Bool(f"{prefix}_reach"),
        z3.Bool(f"{prefix}_def"),
        z3.Bool(f"{prefix}_poss"),
        z3.Bool(f"{prefix}_wr"),
    )


def state_eq(a, b):
    """Semantic equivalence of InitFlowStates (all unreachable states represent the single unreachable element)."""
    ar, ad, ap, aw = a
    br, bd, bp, bw = b
    return z3.And(ar == br, z3.Implies(ar, z3.And(ad == bd, ap == bp, aw == bw)))


def state_le(a, b):
    """Information-order partial order on InitFlowState:
    unreachable <= any reachable; among reachable states, more definite / fewer possible writes is stronger.
    In standard meet-semilattice order (a <= b iff merge(a, b) == a):
      a <= b  <=>  (!b.reach) || (a.reach && (a.def => b.def) && (b.poss => a.poss) && (b.wr => a.wr))
    Wait: merge(a, b) has reach = a.reach || b.reach, so unreachable is TOP (identity of meet)!
    """
    ar, ad, ap, aw = a
    br, bd, bp, bw = b
    return z3.Or(
        z3.Not(br),
        z3.And(ar, z3.Implies(ad, bd), z3.Implies(bp, ap), z3.Implies(bw, aw)),
    )


def merge_flow(left, right, drop_unreach_identity=False, use_or_definite=False):
    """Exact transcription of InitializationChecker.MergeFlow (InitializationChecker.cj:521-528)."""
    lr, ld, lp, lw = left
    rr, rd, rp, rw = right
    if use_or_definite:
        both_def = z3.Or(ld, rd)
    else:
        both_def = z3.And(ld, rd)
    both = (z3.BoolVal(True), both_def, z3.Or(lp, rp), z3.Or(lw, rw))
    if drop_unreach_identity:
        return (z3.Or(lr, rr), both_def, z3.Or(lp, rp), z3.Or(lw, rw))
    return tuple(
        z3.If(z3.Not(lr), r, z3.If(z3.Not(rr), l, b))
        for l, r, b in zip(left, right, both)
    )


def apply_finally(inp, entry, output, drop_not_entry_guard=False, overwrite_definite=False):
    """Exact transcription of InitializationChecker.ApplyFinallyState (InitializationChecker.cj:2122-2134)."""
    ir, id_, ip, iw = inp
    _er, ed, _ep, _ew = entry
    or_, od, _op, ow = output
    if overwrite_definite:
        new_def = od
    elif drop_not_entry_guard:
        new_def = z3.Or(id_, od)
    else:
        new_def = z3.Or(id_, z3.And(od, z3.Not(ed)))
    return (
        z3.And(ir, or_),
        new_def,
        z3.Or(ip, ow),
        z3.Or(iw, ow),
    )


def run():
    # ------------------------------------------------------------------
    # Proof 1: MergeFlow semilattice laws & monotonicity
    # ------------------------------------------------------------------
    a = make_state("a")
    b = make_state("b")
    c = make_state("c")
    unreach = (z3.BoolVal(False), z3.BoolVal(False), z3.BoolVal(False), z3.BoolVal(False))

    # Associativity, commutativity, idempotence, and identity of MergeFlow
    def merge_laws(drop_unreach=False, use_or_def=False):
        m_ab = merge_flow(a, b, drop_unreach, use_or_def)
        m_ba = merge_flow(b, a, drop_unreach, use_or_def)
        m_ab_c = merge_flow(m_ab, c, drop_unreach, use_or_def)
        m_a_bc = merge_flow(a, merge_flow(b, c, drop_unreach, use_or_def), drop_unreach, use_or_def)
        m_aa = merge_flow(a, a, drop_unreach, use_or_def)
        m_ua = merge_flow(unreach, a, drop_unreach, use_or_def)
        m_au = merge_flow(a, unreach, drop_unreach, use_or_def)
        return z3.And(
            state_eq(m_ab, m_ba),
            state_eq(m_ab_c, m_a_bc),
            state_eq(m_aa, a),
            z3.Implies(a[0], state_eq(m_ua, a)),
            z3.Implies(a[0], state_eq(m_au, a)),
            # Must-analysis soundness: if both inputs reachable and left is uninitialized, merged is uninitialized
            z3.Implies(z3.And(a[0], b[0], z3.Not(a[1])), z3.Not(m_ab[1])),
        )

    ok_laws = z3.Bool("ok_laws")
    prove(
        "init_merge_lattice_laws",
        [ok_laws == merge_laws()],
        ok_laws,
        {
            "drop_unreachable_identity": [ok_laws == merge_laws(drop_unreach=True)],
            "or_instead_of_and_definite": [ok_laws == merge_laws(use_or_def=True)],
        },
    )

    # Monotonicity & lower-bound property of MergeFlow w.r.t. lattice order
    a2 = make_state("a2")
    b2 = make_state("b2")
    mono_ok = z3.Bool("mono_ok")
    prove(
        "init_merge_monotonicity",
        [
            state_le(a, a2),
            state_le(b, b2),
            mono_ok == z3.And(
                state_le(merge_flow(a, b), merge_flow(a2, b2)),
                state_le(merge_flow(a, b), a),
                state_le(merge_flow(a, b), b),
            ),
        ],
        mono_ok,
        {
            "or_definite_breaks_meet_lower_bound": [
                state_le(a, a2),
                state_le(b, b2),
                mono_ok == z3.And(
                    state_le(merge_flow(a, b, use_or_definite=True), merge_flow(a2, b2, use_or_definite=True)),
                    state_le(merge_flow(a, b, use_or_definite=True), a),
                    state_le(merge_flow(a, b, use_or_definite=True), b),
                ),
            ],
        },
    )

    # ------------------------------------------------------------------
    # Proof 2: Conditional branching (CheckInitInIfExpr & CheckConditionFlow)
    # ------------------------------------------------------------------
    # CheckInitInIfExpr passes foldBoolLiterals=false so literal `if (true) { x = 1 }`
    # still merges condition.onFalse (uninitialized) and rejects reading x afterwards.
    init_before = z3.Bool("if_init_before")
    writes_then = z3.Bool("if_writes_then")
    writes_else = z3.Bool("if_writes_else")
    has_else = z3.Bool("if_has_else")
    then_returns = z3.Bool("if_then_returns")
    else_returns = z3.Bool("if_else_returns")
    cond_is_true_lit = z3.Bool("if_cond_is_true_lit")

    def if_after_state(fold_true_lit=False, drop_no_else_edge=False):
        on_true = (z3.BoolVal(True), init_before, init_before, z3.BoolVal(False))
        on_false_reach = z3.Not(cond_is_true_lit) if fold_true_lit else z3.BoolVal(True)
        on_false = (on_false_reach, init_before, init_before, z3.BoolVal(False))
        then_exit = (
            z3.Not(then_returns),
            z3.Or(init_before, writes_then),
            z3.Or(init_before, writes_then),
            writes_then,
        )
        else_exit = (
            z3.If(has_else, z3.And(on_false_reach, z3.Not(else_returns)),
                  z3.BoolVal(False) if drop_no_else_edge else on_false_reach),
            z3.If(has_else, z3.Or(init_before, writes_else), init_before),
            z3.If(has_else, z3.Or(init_before, writes_else), init_before),
            z3.If(has_else, writes_else, z3.BoolVal(False)),
        )
        return merge_flow(then_exit, else_exit)

    out_if = make_state("out_if")
    # Soundness invariant: if variable starts uninitialized and no `else` branch exists,
    # it CANNOT become definitely initialized after `if`, even when condition is literal `true`.
    if_hyps = [
        z3.Not(init_before),
        z3.Not(has_else),
        state_eq(out_if, if_after_state()),
    ]
    prove(
        "init_if_branch_soundness",
        if_hyps,
        z3.Implies(out_if[0], z3.Not(out_if[1])),
        {
            "fold_bool_literal_true_in_if": [
                z3.Not(init_before),
                z3.Not(has_else),
                state_eq(out_if, if_after_state(fold_true_lit=True)),
            ],
            "drop_implicit_false_edge": [
                z3.Not(init_before),
                z3.Not(has_else),
                state_eq(out_if, if_after_state(drop_no_else_edge=True)),
            ],
        },
    )

    # Short-circuit && condition flow: (cond1 && cond2)
    # onTrue = right.onTrue, onFalse = MergeFlow(left.onFalse, right.onFalse)
    # If x is written only in right (cond2), then x is definite onTrue, NOT definite onFalse.
    l_write = z3.Bool("and_l_write")
    r_write = z3.Bool("and_r_write")
    and_on_true = (z3.BoolVal(True), z3.Or(l_write, r_write), z3.Or(l_write, r_write), z3.Or(l_write, r_write))
    and_left_false = (z3.BoolVal(True), l_write, l_write, l_write)
    and_right_false = (z3.BoolVal(True), z3.Or(l_write, r_write), z3.Or(l_write, r_write), z3.Or(l_write, r_write))
    and_on_false = merge_flow(and_left_false, and_right_false)
    and_after = merge_flow(and_on_true, and_on_false)
    and_res_def = z3.Bool("and_res_def")
    prove(
        "init_short_circuit_and_soundness",
        [z3.Not(l_write), r_write, and_res_def == and_after[1]],
        z3.Not(and_res_def),
        {
            "use_right_onFalse_only": [z3.Not(l_write), r_write, and_res_def == and_right_false[1]],
        },
    )

    # ------------------------------------------------------------------
    # Proof 3: Loop dataflow (while / do-while / for-in)
    # ------------------------------------------------------------------
    # CheckInitInWhileExpr (InitializationChecker.cj:2056-2069):
    # condition.onFalse is always reachable (foldBoolLiterals=false), so body-only write
    # cannot initialize variable after while loop.
    w_init = z3.Bool("w_init")
    w_body_write = z3.Bool("w_body_write")
    w_has_break = z3.Bool("w_has_break")
    w_break_write = z3.Bool("w_break_write")
    w_cond_false = (z3.BoolVal(True), w_init, w_init, z3.BoolVal(False))
    w_break_state = (w_has_break, z3.Or(w_init, w_break_write), z3.Or(w_init, w_break_write), w_break_write)
    w_backedge = (z3.BoolVal(True), z3.Or(w_init, w_body_write), z3.Or(w_init, w_body_write), w_body_write)
    w_outgoing = merge_flow(w_cond_false, w_break_state)
    w_after = merge_flow(w_outgoing, w_backedge)
    w_after_def = z3.Bool("w_after_def")
    prove(
        "init_while_zero_trip_soundness",
        [z3.Not(w_init), w_body_write, w_after_def == w_after[1]],
        z3.Not(w_after_def),
        {
            "drop_zero_trip_cond_false": [
                z3.Not(w_init),
                w_body_write,
                w_after_def == merge_flow(w_break_state, w_backedge)[1],
            ],
        },
    )

    # CheckInitInDoWhileExpr (InitializationChecker.cj:2072-2080):
    # Body runs at least once. If body writes x before any break, x IS definite after do-while;
    # if a reachable break occurs BEFORE the write, x is NOT definite after do-while.
    dw_write_before_break = z3.Bool("dw_write_before_break")
    dw_has_break = z3.Bool("dw_has_break")
    dw_body_end_reach = z3.Bool("dw_body_end_reach")
    dw_breaks = (dw_has_break, dw_write_before_break, dw_write_before_break, dw_write_before_break)
    dw_cond_false = (dw_body_end_reach, z3.BoolVal(True), z3.BoolVal(True), z3.BoolVal(True))
    dw_after = merge_flow(dw_breaks, dw_cond_false)
    dw_after_def = z3.Bool("dw_after_def")
    prove(
        "init_dowhile_break_bypass_soundness",
        [dw_has_break, z3.Not(dw_write_before_break), dw_after_def == dw_after[1]],
        z3.Not(dw_after_def),
        {
            "drop_breaks_merge_in_dowhile": [
                dw_has_break,
                z3.Not(dw_write_before_break),
                dw_body_end_reach,
                dw_after_def == dw_cond_false[1],
            ],
        },
    )

    # ------------------------------------------------------------------
    # Proof 4: Try-Catch-Finally & ApplyFinallyState soundness
    # ------------------------------------------------------------------
    # In CheckInitInTryExpr (InitializationChecker.cj:2212-2291):
    #   finallyEntry = Merge(normal, pending_exits)
    #   finallyOutput = state after running finally starting from finallyEntry
    #   ApplyFinallyState(path, finallyEntry, finallyOutput):
    #     definite' = path.definite || (finallyOutput.definite && !finallyEntry.definite)
    # Key invariant: if `path` did NOT initialize x, and `finally` does NOT write x
    # (so finallyOutput.definite == finallyEntry.definite), then x MUST remain uninitialized
    # on `path`, even if `finallyEntry` had x initialized on some unrelated path!
    # Wait: if `path` is part of `pending` (or `normal`), then `finallyEntry = Merge(path, other)`,
    # so `finallyEntry.definite => path.definite` when `path.reachable`!
    # Conversely, if `finally` DOES definitely initialize x (`finallyOutput.definite == True`
    # while `finallyEntry.definite == False`), then x IS definitely initialized on `path`!
    path_s = make_state("path")
    other_s = make_state("other")
    fin_writes_x = z3.Bool("fin_writes_x")
    fin_returns = z3.Bool("fin_returns")
    fin_entry = merge_flow(path_s, other_s)
    fin_out = (
        z3.And(fin_entry[0], z3.Not(fin_returns)),
        z3.Or(fin_entry[1], fin_writes_x),
        z3.Or(fin_entry[2], fin_writes_x),
        fin_writes_x,
    )
    res_fin = make_state("res_fin")
    prove(
        "init_try_finally_soundness",
        [
            path_s[0],
            state_eq(res_fin, apply_finally(path_s, fin_entry, fin_out)),
        ],
        z3.Implies(
            res_fin[0],
            z3.And(
                # Soundness: if neither path nor finally initialized x, x stays uninitialized
                z3.Implies(z3.And(z3.Not(path_s[1]), z3.Not(fin_writes_x)), z3.Not(res_fin[1])),
                # Completeness: if path initialized x, finally cannot erase definiteness
                z3.Implies(path_s[1], res_fin[1]),
                # Propagation: if finally definitely initializes x, result is definitely initialized
                z3.Implies(fin_writes_x, res_fin[1]),
            ),
        ),
        {
            "overwrite_definite_with_finally_output": [
                path_s[0],
                other_s[0],
                state_eq(res_fin, apply_finally(path_s, fin_entry, fin_out, overwrite_definite=True)),
            ],
        },
    )

    # Also test ApplyFinallyState if `entry` was erroneously stronger than `path` (e.g., missed pending exit):
    # Without `!entry.IsDefinite(i)`, if `entry` had x=true (from another path) and `finally` didn't write x,
    # `output.IsDefinite(i)` would still be true and falsely mark `path` initialized!
    bad_entry = make_state("bad_entry")
    bad_out = (z3.BoolVal(True), bad_entry[1], bad_entry[2], z3.BoolVal(False))
    res_guard = make_state("res_guard")
    prove(
        "init_finally_entry_diff_guard",
        [
            path_s[0],
            z3.Not(path_s[1]),
            bad_entry[1],
            state_eq(res_guard, apply_finally(path_s, bad_entry, bad_out)),
        ],
        z3.Not(res_guard[1]),
        {
            "drop_not_entry_guard": [
                path_s[0],
                z3.Not(path_s[1]),
                bad_entry[1],
                state_eq(res_guard, apply_finally(path_s, bad_entry, bad_out, drop_not_entry_guard=True)),
            ],
        },
    )

    # ------------------------------------------------------------------
    # Proof 5: `let` single-assignment & standalone `this` escape before full init
    # ------------------------------------------------------------------
    # CheckLetFlag (InitializationChecker.cj:990-1007):
    # A `let` variable (isVar=false) cannot be assigned if:
    #   NotAssignableVariable (global / already INITIALIZED / member outside init / common in init)
    #   OR possibleReassignments.contains(vd)
    #   OR IsAssignLetDefinedOuterLoop
    is_var = z3.Bool("let_is_var")
    already_init = z3.Bool("let_already_init")
    poss_reassigned = z3.Bool("let_poss_reassigned")
    in_outer_loop = z3.Bool("let_in_outer_loop")
    is_global = z3.Bool("let_is_global")
    in_member = z3.Bool("let_in_member")
    in_init_fn = z3.Bool("let_in_init_fn")

    def let_rejected(drop_poss=False, drop_loop=False):
        not_assignable = z3.And(
            z3.Not(is_var),
            z3.Or(is_global, already_init, z3.And(in_member, z3.Not(in_init_fn))),
        )
        poss_chk = z3.BoolVal(False) if drop_poss else z3.And(z3.Not(is_var), poss_reassigned)
        loop_chk = z3.BoolVal(False) if drop_loop else z3.And(z3.Not(is_var), in_outer_loop)
        return z3.Or(not_assignable, poss_chk, loop_chk)

    rej = z3.Bool("let_rej")
    prove(
        "init_let_single_assignment",
        [
            z3.Not(is_var),
            z3.Or(already_init, poss_reassigned, in_outer_loop),
            rej == let_rejected(),
        ],
        rej,
        {
            "drop_possible_reassignment_check": [
                z3.Not(is_var),
                z3.Or(already_init, poss_reassigned, in_outer_loop),
                rej == let_rejected(drop_poss=True),
            ],
            "drop_outer_loop_let_check": [
                z3.Not(is_var),
                z3.Or(already_init, poss_reassigned, in_outer_loop),
                rej == let_rejected(drop_loop=True),
            ],
        },
    )

    # Standalone `this` escape check (InitializationChecker.cj:1464-1468)
    m1_init, m2_init = z3.Bools("m1_init m2_init")
    is_this = z3.Bool("is_this")
    is_alone = z3.Bool("is_alone")
    is_struct_or_class = z3.Bool("is_struct_or_class")
    all_init = z3.And(m1_init, m2_init)
    invalid_this = z3.And(is_this, is_alone, is_struct_or_class, z3.Not(all_init))
    this_blocked = z3.Bool("this_blocked")
    prove(
        "init_this_escape_blocked_before_full_init",
        [is_this, is_alone, is_struct_or_class, z3.Not(m2_init), this_blocked == invalid_this],
        this_blocked,
        {
            "drop_all_members_check": [
                is_this,
                is_alone,
                is_struct_or_class,
                z3.Not(m2_init),
                this_blocked == z3.And(is_this, is_alone, is_struct_or_class, z3.Not(m1_init)),
            ],
        },
    )

    # ------------------------------------------------------------------
    # [FIND] Real compiler soundness bugs in InitializationChecker.cj
    # ------------------------------------------------------------------

    # FIND-INIT-1: GetNonFuncDeclsInSuperClass inverted cycle guard (InitializationChecker.cj:2640)
    # `superClasses` starts empty (line 817); line 2640 checks `if (superClasses.contains(superClass))`
    # instead of `if (!superClasses.contains(superClass))`. On any unseen superclass it immediately
    # returns, skipping all grandparent fields; if seen, it recurses infinitely.
    seen_super = z3.Bool("f_init1_seen_super")
    actual_recurses = seen_super  # buggy: if (superClasses.contains(superClass))
    expected_recurses = z3.Not(seen_super)
    find(
        "FIND-INIT-1_inverted_superclass_cycle_guard",
        [z3.Not(seen_super), actual_recurses != expected_recurses],
        "packages/sema/src/LegalityOfUsage/InitializationChecker.cj:2640",
        "GetNonFuncDeclsInSuperClass checks `if (superClasses.contains(superClass))` (missing `!`) "
        "on an initially empty HashSet (line 817), immediately returning before visiting any grandparent class.",
    )

    # FIND-INIT-2: Lambda writing `this.x = v` in non-open class ctor bypasses let-immutability & capture-before-init
    # In CheckInitInAssignExpr (line 1644): `needCheck` only checks `left.astKind == ASTKind.REF_EXPR`,
    # NOT `MEMBER_ACCESS`. In CheckLetFlagInMemberAccess, IsUsedInInitFunction uses GetOutMostSymbol(FUNC)
    # (= ctor) so `inInitFunction=true`, and `x` is uninitialized so `NotAssignableVariable(x, true)=false`.
    # ClosureCapture.cj:131 skips non-open concrete classes. Thus `{ => this.x = 1 }; this.x = 2; f()` passes!
    in_lambda_in_concrete_ctor = z3.Bool("f_init2_in_lambda_concrete_ctor")
    left_is_member_access = z3.Bool("f_init2_left_is_member_access")
    field_is_let = z3.Bool("f_init2_field_is_let")
    field_init_now = z3.Bool("f_init2_field_init_now")
    closure_capture_rejects = z3.BoolVal(False)  # concrete non-open class -> ClosureCapture.cj:131 false
    let_flag_rejects = z3.And(z3.Not(field_is_let), z3.BoolVal(False))  # NotAssignableVariable(x, inInit=true) is false while !field_init_now
    need_check_lhs = z3.And(z3.Not(left_is_member_access), z3.Not(field_init_now))  # line 1644: REF_EXPR only
    this_alone = z3.BoolVal(False)  # `this` is base of MemberAccess, isAlone=false
    accepted_by_checker = z3.Not(z3.Or(closure_capture_rejects, let_flag_rejects, need_check_lhs, this_alone))
    find(
        "FIND-INIT-2_lambda_member_assign_in_ctor_bypasses_init_and_let",
        [in_lambda_in_concrete_ctor, left_is_member_access, field_is_let, z3.Not(field_init_now), accepted_by_checker],
        "packages/sema/src/LegalityOfUsage/InitializationChecker.cj:1644",
        "Inside a concrete non-open class init(), `{ => this.x = 1 }` before `this.x = 2` bypasses "
        "ClosureCapture.cj:131 (concrete class), CheckLetFlagInMemberAccess (GetOutMostSymbol finds init), "
        "and CheckInitInAssignExpr:1644 (`needCheck` only checks REF_EXPR, not MEMBER_ACCESS).",
    )

    # FIND-INIT-3: Delegating constructor (`this(...)`, ConstructorCall.OTHER_INIT) never clears INITIALIZED
    # CheckInitInTypeDecl:2472 enables INITIALIZED on all uninitNonFuncDecls;
    # CheckInitInConstructors:2501 skips disabling INITIALIZED when `IsOtherInit(fd.constructorCall)`.
    # Therefore `this(this.uninitField)` / `this(this.method())` / `this(escape(this))` sees all fields INITIALIZED!
    is_other_init = z3.Bool("f_init3_is_other_init")
    field_was_uninit = z3.Bool("f_init3_field_was_uninit")
    attr_enabled_in_typedecl = z3.BoolVal(True)
    attr_after_ctor_entry = z3.If(z3.Not(is_other_init), z3.BoolVal(False), attr_enabled_in_typedecl)
    uninit_read_before_this_call_accepted = z3.And(field_was_uninit, attr_after_ctor_entry)
    find(
        "FIND-INIT-3_delegating_ctor_other_init_keeps_fields_initialized",
        [is_other_init, field_was_uninit, uninit_read_before_this_call_accepted],
        "packages/sema/src/LegalityOfUsage/InitializationChecker.cj:2501",
        "CheckInitInConstructors skips DisableAttr(Attribute.INITIALIZED) when `IsOtherInit(fd.constructorCall)`, "
        "leaving uninitialized fields marked INITIALIZED during `this(...)` argument evaluation and permitting pre-init reads/this-escape.",
    )
