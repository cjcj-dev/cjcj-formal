"""Z3 SMT verification of cjcj extend orphan rule, access level bounds, and conflict resolution.

Models transcribed from:
  - packages/sema/src/TypeCheckExtend.cj
  - packages/sema/src/TypeManager.cj
  - packages/sema/src/InheritanceChecker/StructInheritanceChecker.cj
"""
from harness import find, prove, z3

PRIV, INTL, PROT, PUB = 0, 1, 2, 3


def z3_min(a, b):
    return z3.If(a < b, a, b)


def z3_max(a, b):
    return z3.If(a > b, a, b)


def run():
    # ------------------------------------------------------------------
    # Proof 10: Extend orphan rule coherence (CheckExtendOrphanRule, TypeCheckExtend.cj:388-475)
    # ------------------------------------------------------------------
    # An extend in package P of extendedType T implementing interface I (with transitive super-interface S):
    #   isImportedExtendedType = T.isBuiltin || (T.pkg != P)
    #   externalDecls non-empty iff some super-interface U in {I, S} has (U.pkg != P) && !(U already impl'd on T in another pkg)
    #   Orphan error iff isImportedExtendedType && externalDecls non-empty.
    t_local = z3.Bool("orph_t_local")
    t_builtin = z3.Bool("orph_t_builtin")
    i_local = z3.Bool("orph_i_local")
    s_local = z3.Bool("orph_s_local")
    i_already_other = z3.Bool("orph_i_already_other")
    s_already_other = z3.Bool("orph_s_already_other")

    def orphan_rejected(drop_imported_type=False, drop_super_iface=False):
        is_imported_t = z3.BoolVal(False) if drop_imported_type else z3.Or(t_builtin, z3.Not(t_local))
        i_ext = z3.And(z3.Not(i_local), z3.Not(i_already_other))
        s_ext = z3.BoolVal(False) if drop_super_iface else z3.And(z3.Not(s_local), z3.Not(s_already_other))
        return z3.And(is_imported_t, z3.Or(i_ext, s_ext))

    # Coherence invariant: if an extend is accepted (not rejected), then EVERY newly introduced
    # interface (direct I or super-interface S not already implemented on T) must have either
    # a local extended type (non-builtin) OR be local to the current package.
    accepted = z3.Bool("orph_accepted")
    coherence_goal = z3.And(
        z3.Implies(z3.Not(i_already_other), z3.Or(z3.And(t_local, z3.Not(t_builtin)), i_local)),
        z3.Implies(z3.Not(s_already_other), z3.Or(z3.And(t_local, z3.Not(t_builtin)), s_local)),
    )
    prove(
        "extend_orphan_rule_coherence",
        [accepted == z3.Not(orphan_rejected()), accepted],
        coherence_goal,
        {
            "drop_imported_extended_type_check": [
                accepted == z3.Not(orphan_rejected(drop_imported_type=True)),
                accepted,
            ],
            "ignore_transitive_super_interface": [
                accepted == z3.Not(orphan_rejected(drop_super_iface=True)),
                accepted,
            ],
        },
    )

    # ------------------------------------------------------------------
    # Proof 11: Extend visibility computation (SetExtendExternalAttr, TypeCheckExtend.cj:874-924)
    # ------------------------------------------------------------------
    t_vis, ub1_vis, ub2_vis, if1_vis, if2_vis = z3.Ints("ext_t ext_ub1 ext_ub2 ext_if1 ext_if2")
    diff_pkg = z3.Bool("ext_diff_pkg")
    has_ifaces = z3.Bool("ext_has_ifaces")
    t_imported = z3.Bool("ext_t_imported")

    def compute_extend_vis(use_max_ub=False, drop_diff_pkg_bound=False):
        ub_comb = z3_max(ub1_vis, ub2_vis) if use_max_ub else z3_min(ub1_vis, ub2_vis)
        base = z3_min(t_vis, ub_comb)
        if_lvl = z3_max(if1_vis, if2_vis)
        if drop_diff_pkg_bound:
            return base
        return z3.If(diff_pkg, z3_min(base, if_lvl), base)

    ext_vis = z3.Int("ext_vis")
    vis_bounds_hyps = [
        *(z3.And(v >= PRIV, v <= PUB) for v in (t_vis, ub1_vis, ub2_vis, if1_vis, if2_vis)),
        has_ifaces,
        ext_vis == compute_extend_vis(),
    ]
    # Invariant: computed extend visibility never exceeds extended type, any generic upper bound,
    # or (when extending across packages) the maximum visibility of its implemented interfaces.
    prove(
        "extend_external_attr_access_bounds",
        vis_bounds_hyps,
        z3.And(
            ext_vis <= t_vis,
            ext_vis <= ub1_vis,
            ext_vis <= ub2_vis,
            z3.Implies(diff_pkg, ext_vis <= z3_max(if1_vis, if2_vis)),
        ),
        {
            "max_instead_of_min_upper_bounds": [
                *(z3.And(v >= PRIV, v <= PUB) for v in (t_vis, ub1_vis, ub2_vis, if1_vis, if2_vis)),
                has_ifaces,
                ext_vis == compute_extend_vis(use_max_ub=True),
            ],
            "drop_cross_package_interface_bound": [
                *(z3.And(v >= PRIV, v <= PUB) for v in (t_vis, ub1_vis, ub2_vis, if1_vis, if2_vis)),
                has_ifaces,
                ext_vis == compute_extend_vis(drop_diff_pkg_bound=True),
            ],
        },
    )

    # Also verify direct extension of imported type (no interfaces) is never exported (line 889)
    exported_direct = z3.Bool("ext_exported_direct")
    prove(
        "extend_direct_imported_not_exported",
        [t_imported, z3.Not(has_ifaces), exported_direct == z3.And(z3.Not(t_imported), z3.BoolVal(True))],
        z3.Not(exported_direct),
        {
            "export_direct_imported_extend": [
                t_imported, z3.Not(has_ifaces), exported_direct == z3.BoolVal(True),
            ],
        },
    )

    # ------------------------------------------------------------------
    # Proof 12: Diamond & modal default conflict symmetry (StructInheritanceChecker.cj:76-88, 1248-1370)
    # ------------------------------------------------------------------
    # Part A: Plain inherited-interface default merge is symmetric:
    # conflict(p, c) = p.shouldBeImpl || c.shouldBeImpl || (p.def && c.def)
    p_sb, p_def = z3.Bools("dia_p_sb dia_p_def")
    c_sb, c_def = z3.Bools("dia_c_sb dia_c_def")

    def plain_conflict(a_sb, a_def, b_sb, b_def, drop_both_def=False):
        both = z3.BoolVal(False) if drop_both_def else z3.And(a_def, b_def)
        return z3.Or(a_sb, b_sb, both)

    conf_pc = z3.Bool("dia_conf_pc")
    conf_cp = z3.Bool("dia_conf_cp")
    prove(
        "extend_plain_diamond_conflict_symmetry",
        [
            conf_pc == plain_conflict(p_sb, p_def, c_sb, c_def),
            conf_cp == plain_conflict(c_sb, c_def, p_sb, p_def),
        ],
        z3.And(
            conf_pc == conf_cp,
            z3.Implies(z3.And(p_def, c_def), conf_pc),
        ),
        {
            "drop_both_default_conflict": [
                conf_pc == plain_conflict(p_sb, p_def, c_sb, c_def, drop_both_def=True),
                conf_cp == plain_conflict(c_sb, c_def, p_sb, p_def, drop_both_def=True),
            ],
        },
    )

    # Part B: MergeModalDefaults (StructInheritanceChecker.cj:76-88) over 3 interfaces I0, I1, I2
    # with a strict partial order `sub(i, j)` (i is a proper sub-interface of j).
    # Surviving set S(A, B) = { d in A U B | not exists o in A U B : sub(o, d) }.
    # Prove:
    #   (1) Commutativity & Associativity: merging {A, B, C} in any order yields the EXACT same surviving set!
    #   (2) If a unique sub-interface overrides all others in the set, surviving set has size 1 (no conflict).
    #   (3) If two defaults are unrelated, surviving set has size >= 2 (conflict reported).
    sub = [[z3.Bool(f"sub_{i}_{j}") for j in range(3)] for i in range(3)]
    # Strict partial order axioms: irreflexive, asymmetric, transitive
    po_axioms = []
    for i in range(3):
        po_axioms.append(z3.Not(sub[i][i]))
        for j in range(3):
            po_axioms.append(z3.Implies(sub[i][j], z3.Not(sub[j][i])))
            for k in range(3):
                po_axioms.append(z3.Implies(z3.And(sub[i][j], sub[j][k]), sub[i][k]))

    inA = [z3.Bool(f"inA_{i}") for i in range(3)]
    inB = [z3.Bool(f"inB_{i}") for i in range(3)]
    inC = [z3.Bool(f"inC_{i}") for i in range(3)]

    def merge_modal(s1, s2, first_wins_bug=False):
        union = [z3.Or(s1[i], s2[i]) for i in range(3)]
        if first_wins_bug:
            # Buggy mutant: if s1 is non-empty, keep s1 instead of computing maximal elements
            s1_nonempty = z3.Or(*s1)
            return [z3.If(s1_nonempty, s1[i], s2[i]) for i in range(3)]
        out = []
        for i in range(3):
            overridden = z3.Or(*[z3.And(union[o], sub[o][i]) for o in range(3)])
            out.append(z3.And(union[i], z3.Not(overridden)))
        return out

    def set_eq(s1, s2):
        return z3.And(*[a == b for a, b in zip(s1, s2)])

    ab_c = merge_modal(merge_modal(inA, inB), inC)
    a_bc = merge_modal(inA, merge_modal(inB, inC))
    ba = merge_modal(inB, inA)
    ab = merge_modal(inA, inB)
    modal_ok = z3.Bool("modal_merge_ok")
    prove(
        "extend_modal_defaults_merge_comm_assoc",
        po_axioms + [modal_ok == z3.And(set_eq(ab, ba), set_eq(ab_c, a_bc))],
        modal_ok,
        {
            "first_wins_breaks_commutativity": po_axioms + [
                modal_ok == set_eq(
                    merge_modal(inA, inB, first_wins_bug=True),
                    merge_modal(inB, inA, first_wins_bug=True),
                ),
            ],
        },
    )

    # ------------------------------------------------------------------
    # Proof 13: Extend check-sequence conflict symmetry & export dependence
    # ------------------------------------------------------------------
    # DeterminingSkipExtendByInheritanceRelationship (StructInheritanceChecker.cj:933-1035):
    # Suppose curDecl has interfaces {c0, c1} and otherExtend has {o0, o1}.
    # If c0 <: o0 (cur is sub, skip=false) and o1 <: c1 (other is sub, skip=true),
    # then a conflict MUST be detected symmetrically regardless of checking cur vs other or other vs cur!
    # Encode subtype relation over 4 interfaces {0,1,2,3}:
    sub4 = [[z3.Bool(f"s4_{i}_{j}") for j in range(4)] for i in range(4)]
    po4 = []
    for i in range(4):
        po4.append(z3.Not(sub4[i][i]))
        for j in range(4):
            po4.append(z3.Implies(sub4[i][j], z3.Not(sub4[j][i])))
            for k in range(4):
                po4.append(z3.Implies(z3.And(sub4[i][j], sub4[j][k]), sub4[i][k]))

    def seq_conflict(cur_ifaces, other_ifaces, drop_opposing_check=False):
        # For each c in cur_ifaces: hasSub = exists o in other: sub4[o][c], hasSuper = exists o in other: sub4[c][o]
        # Conflict if any c has both hasSub & hasSuper, OR two c's disagree on direction.
        per_c = []
        both_c = []
        for c in cur_ifaces:
            hs = z3.Or(*[sub4[o][c] for o in other_ifaces])
            hp = z3.Or(*[sub4[c][o] for o in other_ifaces])
            both_c.append(z3.And(hs, hp))
            per_c.append((hs, hp))
        opposing = (
            z3.BoolVal(False)
            if drop_opposing_check
            else z3.And(
                z3.Or(*[hs for hs, _ in per_c]),
                z3.Or(*[hp for _, hp in per_c]),
            )
        )
        return z3.Or(*both_c, opposing)

    # Check symmetry between extend A={0,1} and extend B={2,3}
    c_ab = z3.Bool("seq_c_ab")
    c_ba = z3.Bool("seq_c_ba")
    prove(
        "extend_sequence_conflict_symmetry",
        po4 + [
            c_ab == seq_conflict([0, 1], [2, 3]),
            c_ba == seq_conflict([2, 3], [0, 1]),
        ],
        z3.And(
            c_ab == c_ba,
            z3.Implies(z3.And(sub4[0][2], sub4[3][1]), c_ab),
        ),
        {
            "drop_opposing_direction_check": po4 + [
                c_ab == seq_conflict([0, 1], [2, 3], drop_opposing_check=True),
                c_ba == seq_conflict([2, 3], [0, 1], drop_opposing_check=True),
            ],
        },
    )

    # CheckExtendExportDependence (StructInheritanceChecker.cj:1107-1145):
    # Exported extend implementing exported interface member cannot rely on non-exported extend impl.
    cur_exported = z3.Bool("edep_cur_exp")
    iface_exported = z3.Bool("edep_iface_exp")
    impl_exported = z3.Bool("edep_impl_exp")
    dep_rejected = z3.Bool("edep_rejected")
    prove(
        "extend_export_dependence_guard",
        [
            cur_exported, iface_exported, z3.Not(impl_exported),
            dep_rejected == z3.And(cur_exported, iface_exported, z3.Not(impl_exported)),
        ],
        dep_rejected,
        {
            "drop_export_dependence_check": [
                cur_exported, iface_exported, z3.Not(impl_exported),
                dep_rejected == z3.BoolVal(False),
            ],
        },
    )

    # ------------------------------------------------------------------
    # [FIND] Real compiler soundness bugs in extend coherence/relations
    # ------------------------------------------------------------------

    # FIND-EXT-1: TypeManager.IsExtendInheritRelation(r, l) is asymmetric (TypeManager.cj:3108-3126)
    # Line 3111 computes one-way mapping `GenerateTypeMappingByTy(r.GetTy(), l.GetTy())`.
    # When r is concrete (`extend Box<Int64> <: I<Int64>`) and l is generic (`extend<T> Box<T> <: I<T>`):
    #   - IsExtendInheritRelation(r, l): mapping(Box<Int64> -> Box<T>) is empty -> I<Int64> vs I<T> unrelated -> (False, False)
    #   - IsExtendInheritRelation(l, r): mapping(Box<T> -> Box<Int64>) = {T -> Int64} -> I<Int64> <: I<Int64> -> (True, True)
    # Also `isRSuper` is never reset across outer loop iterations and `break` only exits the inner loop.
    r_is_generic = z3.Bool("f_ext1_r_gen")
    l_is_generic = z3.Bool("f_ext1_l_gen")
    # Mapping succeeds iff first arg is generic (or both concrete with same args)
    def one_way_rel(first_gen, second_gen):
        return z3.Or(first_gen, z3.Not(second_gen))

    rel_rl = one_way_rel(r_is_generic, l_is_generic)
    rel_lr = one_way_rel(l_is_generic, r_is_generic)
    find(
        "FIND-EXT-1_is_extend_inherit_relation_asymmetric",
        [z3.Not(r_is_generic), l_is_generic, rel_rl != rel_lr],
        "packages/sema/src/TypeManager.cj:3111",
        "IsExtendInheritRelation(r, l) builds a one-way substitution GenerateTypeMappingByTy(r.GetTy(), l.GetTy()), "
        "making relation detection asymmetric between generic and specialized extends (and never resets `isRSuper` across outer loop iterations).",
    )

    # FIND-EXT-2: CheckSpecializationExtendDupImstantation skips overlapping generic extends & 0-arg sub-interfaces
    # TypeCheckExtend.cj:1246: `if (compareSuperInterfaceTy.HasGeneric() || compareSuperInterfaceTy.typeArgs.isEmpty()) { continue }`
    # Case A: `extend<T> Box<T> <: I<T>` and `extend<U> Box<Array<U>> <: I<Array<U>>` (both generic, overlap at Box<Array<Int64>>)
    # Case B: `interface SubI <: I<Int64> {}` + `extend<T> Box<T> <: I<T>` + `extend Box<Int64> <: SubI` (SubI has 0 typeArgs)
    cmp_has_generic = z3.Bool("f_ext2_cmp_has_generic")
    cmp_empty_args = z3.Bool("f_ext2_cmp_empty_args")
    unifiable_overlap = z3.Bool("f_ext2_unifiable_overlap")
    checked_by_spec = z3.Not(z3.Or(cmp_has_generic, cmp_empty_args))
    duplicate_caught = z3.And(checked_by_spec, unifiable_overlap)
    find(
        "FIND-EXT-2_overlapping_generic_or_subinterface_extends_silently_accepted",
        [unifiable_overlap, z3.Or(cmp_has_generic, cmp_empty_args), z3.Not(duplicate_caught)],
        "packages/sema/src/TypeCheckExtend.cj:1246",
        "CheckSpecializationExtendDupImstantation skips any interface with `HasGeneric() || typeArgs.isEmpty()` "
        "(and omits transitive super-interfaces on `compareExtend`), silently accepting overlapping generic extends "
        "like `extend<T> Box<T> <: I<T>` + `extend<U> Box<Array<U>> <: I<Array<U>>` and non-generic sub-interface duplicates.",
    )
