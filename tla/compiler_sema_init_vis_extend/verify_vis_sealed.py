"""Z3 SMT verification of cjcj access visibility, sealed/open/abstract, and override rules.

Models transcribed from:
  - packages/sema/src/TypeCheckAccess.cj
  - packages/sema/src/DeclAttributeChecker.cj
  - packages/sema/src/TypeCheckClassLike.cj
  - packages/sema/src/TypeCheckExpr/DeclCheck.cj
  - packages/sema/src/TypeCheckExtend.cj
  - packages/sema/src/InheritanceChecker/StructInheritanceChecker.cj
  - packages/sema/src/LegalityOfUsage/CheckInternalTypeUse.cj
"""
from harness import find, prove, z3

# AccessLevel ranks (CheckInternalTypeUse.cj:10-16, TypeCheckExtend.cj:32-38)
PRIV, INTL, PROT, PUB = 0, 1, 2, 3

# PackageRelation ordering: NONE=0, SAME_MODULE=1, CHILD=2, SAME_PACKAGE=3
REL_NONE, REL_SAME_MOD, REL_CHILD, REL_SAME_PKG = 0, 1, 2, 3


def valid_access(x):
    return z3.And(x >= PRIV, x <= PUB)


def valid_rel(r):
    return z3.And(r >= REL_NONE, r <= REL_SAME_PKG)


def access_is_visible(level, rel, allow_intl_same_mod=False):
    """Exact transcription of TypeCheckAccess.AccessIsVisible (TypeCheckAccess.cj:56-61)."""
    intl_ok = (
        z3.Or(rel == REL_CHILD, rel == REL_SAME_PKG, rel == REL_SAME_MOD)
        if allow_intl_same_mod
        else z3.Or(rel == REL_CHILD, rel == REL_SAME_PKG)
    )
    return z3.Or(
        level == PUB,
        rel == REL_SAME_PKG,
        z3.And(level == PROT, rel != REL_NONE),
        z3.And(level == INTL, intl_ok),
    )


def weak_visibility(parent_level, child_level, drop_prot_check=False, drop_pub_check=False):
    """Exact transcription of StructInheritanceChecker.CheckAccessVisibility (StructInheritanceChecker.cj:2178-2181)."""
    pub_weak = z3.BoolVal(False) if drop_pub_check else z3.And(parent_level == PUB, child_level != PUB)
    prot_weak = (
        z3.BoolVal(False)
        if drop_prot_check
        else z3.And(parent_level == PROT, z3.And(child_level != PUB, child_level != PROT))
    )
    intl_weak = z3.And(parent_level == INTL, child_level == PRIV)
    return z3.Or(pub_weak, prot_weak, intl_weak)


def run():
    # ------------------------------------------------------------------
    # Proof 6: AccessIsVisible monotonicity across AccessLevel & PackageRelation
    # ------------------------------------------------------------------
    l1, l2 = z3.Ints("vis_l1 vis_l2")
    r1, r2 = z3.Ints("vis_r1 vis_r2")
    # Note: In AccessIsVisible, relation SAME_PACKAGE makes even PRIVATE return true at the
    # package-relation helper level (caller handles PRIVATE separately). For non-PRIVATE levels
    # and across relation strength NONE < SAME_MODULE < CHILD < SAME_PACKAGE:
    #   (l1 <= l2 && r1 <= r2) => (AccessIsVisible(l1, r1) => AccessIsVisible(l2, r2))
    # WAIT: Is `INTERNAL` vs `PROTECTED` monotone across ALL relations?
    # Let's check! For `rel == SAME_MODULE`: INTERNAL is FALSE, PROTECTED is TRUE.
    # For `rel == CHILD`: INTERNAL is TRUE, PROTECTED is TRUE (since CHILD != NONE).
    # For `rel == SAME_PACKAGE`: both TRUE. For `rel == NONE`: both FALSE.
    # So INTERNAL <= PROTECTED holds on EVERY PackageRelation!
    # And for relations: NONE (0) < SAME_MODULE (1) < CHILD (2) < SAME_PACKAGE (3),
    # every level's visibility is monotone in `rel` too!
    vis_monotone = z3.Implies(
        access_is_visible(l1, r1),
        access_is_visible(l2, r2),
    )
    prove(
        "vis_access_lattice_monotonicity",
        [valid_access(l1), valid_access(l2), valid_rel(r1), valid_rel(r2), l1 <= l2, r1 <= r2],
        vis_monotone,
        {
            "swap_internal_and_protected_order": [
                valid_access(l1), valid_access(l2), valid_rel(r1), valid_rel(r2),
                # If someone swapped INTL(2) > PROT(1), monotonicity breaks at SAME_MODULE
                l1 == PROT, l2 == INTL, r1 == REL_SAME_MOD, r2 == REL_SAME_MOD,
            ],
        },
    )

    # Also verify INTERNAL does NOT leak to sibling packages in SAME_MODULE (only SAME_PACKAGE and CHILD)
    rel_s = z3.Int("intl_rel")
    intl_vis = z3.Bool("intl_vis")
    prove(
        "vis_internal_restricted_to_same_pkg_and_child",
        [valid_rel(rel_s), rel_s == REL_SAME_MOD, intl_vis == access_is_visible(INTL, rel_s)],
        z3.Not(intl_vis),
        {
            "allow_internal_in_same_module": [
                valid_rel(rel_s), rel_s == REL_SAME_MOD,
                intl_vis == access_is_visible(INTL, rel_s, allow_intl_same_mod=True),
            ],
        },
    )

    # ------------------------------------------------------------------
    # Proof 7: Override visibility non-weakening (CheckAccessVisibility) & transitivity
    # ------------------------------------------------------------------
    pa, pb, pc = z3.Ints("ov_pa ov_pb ov_pc")
    # Single-step: not weak_visibility(pa, pb) <=> (pa != PRIV => pb >= pa)
    # Multi-step transitivity: if B overrides A validly and C overrides B validly,
    # then C cannot have weaker visibility than A!
    prove(
        "vis_override_non_weakening_transitivity",
        [
            valid_access(pa), valid_access(pb), valid_access(pc),
            pa != PRIV,
            z3.Not(weak_visibility(pa, pb)),
            z3.Not(weak_visibility(pb, pc)),
        ],
        z3.And(pb >= pa, pc >= pa, z3.Not(weak_visibility(pa, pc))),
        {
            "drop_protected_weakening_check": [
                valid_access(pa), valid_access(pb), valid_access(pc),
                pa != PRIV,
                z3.Not(weak_visibility(pa, pb, drop_prot_check=True)),
                z3.Not(weak_visibility(pb, pc, drop_prot_check=True)),
            ],
            "drop_public_weakening_check": [
                valid_access(pa), valid_access(pb), valid_access(pc),
                pa != PRIV,
                z3.Not(weak_visibility(pa, pb, drop_pub_check=True)),
                z3.Not(weak_visibility(pb, pc, drop_pub_check=True)),
            ],
        },
    )

    # ------------------------------------------------------------------
    # Proof 8: sealed / open / abstract class & member inheritance guards
    # ------------------------------------------------------------------
    # DeclAttributeChecker.CheckClassAttribute (lines 212-227) &
    # CheckAttributesForPropAndFuncDeclInClass (lines 240-275) &
    # TypeCheckClassLikeCheckAndAddSubDecls (lines 248-252) &
    # TypeCheckClassLikeCheckSealedInheritance (lines 120-147).
    cls_sealed = z3.Bool("cls_sealed")
    cls_abstract = z3.Bool("cls_abstract")
    cls_open = z3.Bool("cls_open")
    cls_open_to_mock = z3.Bool("cls_open_to_mock")
    cls_imported = z3.Bool("cls_imported")
    child_imported = z3.Bool("child_imported")
    mem_abstract = z3.Bool("mem_abstract")
    mem_open = z3.Bool("mem_open")
    mem_vis = z3.Int("mem_vis")

    def class_attr_valid(allow_sealed_non_abstract=False, allow_internal_abstract_mem=False):
        sealed_ok = z3.BoolVal(True) if allow_sealed_non_abstract else z3.Implies(cls_sealed, cls_abstract)
        sealed_implies_open = z3.Implies(cls_sealed, cls_open)
        abs_mem_ok = z3.Implies(
            mem_abstract,
            z3.And(
                cls_abstract,
                z3.BoolVal(True) if allow_internal_abstract_mem else z3.Or(mem_vis == PUB, mem_vis == PROT),
            ),
        )
        open_mem_ok = z3.Implies(
            mem_open,
            z3.And(z3.Or(cls_open, cls_abstract), z3.Or(mem_vis == PUB, mem_vis == PROT)),
        )
        return z3.And(valid_access(mem_vis), sealed_ok, sealed_implies_open, abs_mem_ok, open_mem_ok)

    def can_subclass(drop_sealed_guard=False, drop_mock_guard=False):
        inheritable = z3.Or(cls_abstract, cls_open)
        not_mock_only = z3.BoolVal(True) if drop_mock_guard else z3.Not(z3.And(cls_open, cls_open_to_mock))
        sealed_ok = (
            z3.BoolVal(True)
            if drop_sealed_guard
            else z3.Not(z3.And(cls_sealed, cls_imported, z3.Not(child_imported)))
        )
        return z3.And(inheritable, not_mock_only, sealed_ok)

    # Invariant: valid subclassing implies parent is abstract or open, not open-to-mock,
    # never cross-package sealed, and every abstract member has visibility >= PROTECTED.
    prove(
        "vis_sealed_open_abstract_subtyping_guards",
        [class_attr_valid(), can_subclass()],
        z3.And(
            z3.Implies(cls_sealed, z3.And(cls_abstract, z3.Or(z3.Not(cls_imported), child_imported))),
            z3.Implies(cls_open_to_mock, z3.Not(cls_open)),
            z3.Implies(mem_abstract, mem_vis >= PROT),
        ),
        {
            "drop_sealed_cross_pkg_guard": [class_attr_valid(), can_subclass(drop_sealed_guard=True)],
            "drop_open_to_mock_guard": [class_attr_valid(), can_subclass(drop_mock_guard=True)],
            "allow_sealed_non_abstract_class": [
                class_attr_valid(allow_sealed_non_abstract=True),
                can_subclass(),
            ],
            "allow_internal_abstract_member": [
                class_attr_valid(allow_internal_abstract_mem=True),
                can_subclass(),
            ],
        },
    )

    # ------------------------------------------------------------------
    # Proof 9: CheckInternalTypeUse (IsCompatibleAccessLevel) preorder & nested arg exposure
    # ------------------------------------------------------------------
    decl_lvl, outer_ty_lvl, arg_ty_lvl = z3.Ints("itu_decl itu_outer itu_arg")

    def sig_accessible(flip_cmp=False, skip_type_args=False):
        def compat(src, dst):
            return (src >= dst) if flip_cmp else (src <= dst)
        if skip_type_args:
            return compat(decl_lvl, outer_ty_lvl)
        return z3.And(compat(decl_lvl, outer_ty_lvl), compat(decl_lvl, arg_ty_lvl))

    # Any PUBLIC declaration passing CheckInternalTypeUse cannot expose a PRIVATE/INTERNAL/PROTECTED
    # type either at top level or nested inside a generic type argument.
    prove(
        "vis_internal_type_use_no_leakage",
        [
            valid_access(decl_lvl), valid_access(outer_ty_lvl), valid_access(arg_ty_lvl),
            decl_lvl == PUB,
            sig_accessible(),
        ],
        z3.And(outer_ty_lvl == PUB, arg_ty_lvl == PUB),
        {
            "flip_access_rank_comparison": [
                valid_access(decl_lvl), valid_access(outer_ty_lvl), valid_access(arg_ty_lvl),
                decl_lvl == PUB,
                sig_accessible(flip_cmp=True),
            ],
            "skip_generic_type_args": [
                valid_access(decl_lvl), valid_access(outer_ty_lvl), valid_access(arg_ty_lvl),
                decl_lvl == PUB,
                sig_accessible(skip_type_args=True),
            ],
        },
    )

    # ------------------------------------------------------------------
    # [FIND] Real compiler soundness bugs in visibility & sealed checking
    # ------------------------------------------------------------------

    # FIND-VIS-1: QualifiedType bypasses sealed inheritance check on ClassDecl (DeclCheck.cj:750)
    # TypeCheckClassLikeCheckClassInheritedTypes is dead (0 callers); DeclCheck.cj:750 guards with
    # `if ((inheritedType as RefType).isSome() && inheritedType.GetTarget().isSome())`.
    # A QualifiedType (`class Evil <: otherpkg.SealedBase {}`) has is_ref_type == False, skipping the check!
    is_ref_type = z3.Bool("f_vis1_is_ref_type")
    is_qualified_type = z3.Bool("f_vis1_is_qualified_type")
    target_is_sealed = z3.Bool("f_vis1_target_sealed")
    target_imported = z3.Bool("f_vis1_target_imported")
    child_imported_v1 = z3.Bool("f_vis1_child_imported")
    declcheck_runs_sealed = is_ref_type  # DeclCheck.cj:750 bug: omits QualifiedType
    rejected_v1 = z3.And(declcheck_runs_sealed, target_is_sealed, target_imported, z3.Not(child_imported_v1))
    should_reject_v1 = z3.And(target_is_sealed, target_imported, z3.Not(child_imported_v1))
    find(
        "FIND-VIS-1_qualified_type_bypasses_sealed_class_check",
        [
            is_qualified_type,
            z3.Not(is_ref_type),
            should_reject_v1,
            z3.Not(rejected_v1),
        ],
        "packages/sema/src/TypeCheckExpr/DeclCheck.cj:750",
        "DeclCheck gates TypeCheckClassLikeCheckSealedInheritance (and ThreadContext check) on "
        "`(inheritedType as RefType).isSome()`, silently allowing `class Sub <: otherpkg.SealedBase` "
        "(QualifiedType) to subclass an imported sealed class/interface across packages.",
    )

    # FIND-VIS-2: CheckExtendDeclAfterBodies passes `extendedDecl` instead of `extendDecl` (TypeCheckExtend.cj:1030)
    # 1) When extendedType is imported (`extendedDecl.IMPORTED == True`), `!child.TestAttr(IMPORTED)` is False -> bypassed!
    # 2) When extendedType is primitive (`extendedType.GetTarget() == None`), `if (let Some(decl) <- extendedDecl)` is False -> skipped!
    ext_target_is_none = z3.Bool("f_vis2_ext_target_none")
    ext_target_imported = z3.Bool("f_vis2_ext_target_imported")
    extend_decl_imported = z3.Bool("f_vis2_extend_decl_imported")
    iface_sealed_imported = z3.Bool("f_vis2_iface_sealed_imported")
    buggy_child_imported = ext_target_imported
    buggy_runs = z3.Not(ext_target_is_none)
    buggy_rejects = z3.And(buggy_runs, iface_sealed_imported, z3.Not(buggy_child_imported))
    spec_rejects = z3.And(iface_sealed_imported, z3.Not(extend_decl_imported))
    find(
        "FIND-VIS-2_extend_passes_extended_decl_instead_of_extend_decl_to_sealed_check",
        [
            z3.Not(extend_decl_imported),
            iface_sealed_imported,
            z3.Or(ext_target_is_none, ext_target_imported),
            spec_rejects,
            z3.Not(buggy_rejects),
        ],
        "packages/sema/src/TypeCheckExtend.cj:1030",
        "CheckExtendDeclAfterBodies passes `decl` (extendedType.GetTarget()) instead of `extendDecl` to "
        "TypeCheckClassLikeCheckSealedInheritance & CheckThreadContextInheritance: imported extended types "
        "falsely appear IMPORTED and primitive types (target=None) skip both checks completely.",
    )

    # FIND-VIS-3: IsLegalAccess returns true unconditionally for StructDecl, EnumDecl, TypeAliasDecl (TypeCheckAccess.cj:329-332)
    # AST hierarchy: StructDecl, EnumDecl <: InheritableDecl (NOT ClassLikeDecl), TypeAliasDecl <: Decl.
    # TypeCheckTypeCheckAccessLegality (TypeCheckType.cj:43) calls IsLegalAccess(..., target, typeNode).
    # Kinds: 0=VarDecl, 1=FuncDecl, 2=ClassLikeDecl, 3=StructDecl, 4=EnumDecl, 5=TypeAliasDecl
    decl_kind = z3.Int("f_vis3_decl_kind")
    target_vis = z3.Int("f_vis3_target_vis")
    pkg_rel = z3.Int("f_vis3_pkg_rel")
    is_checked_kind = z3.Or(decl_kind == 0, decl_kind == 1, decl_kind == 2)
    actual_legal = z3.If(z3.Not(is_checked_kind), z3.BoolVal(True), access_is_visible(target_vis, pkg_rel))
    spec_legal = z3.And(target_vis != PRIV, access_is_visible(target_vis, pkg_rel))
    find(
        "FIND-VIS-3_is_legal_access_ignores_struct_enum_typealias",
        [
            decl_kind >= 3, decl_kind <= 5,
            valid_access(target_vis), valid_rel(pkg_rel),
            actual_legal,
            z3.Not(spec_legal),
        ],
        "packages/sema/src/TypeCheckAccess.cj:329",
        "IsLegalAccess returns `true` for any Decl that is not VarDecl/FuncDecl/ClassLikeDecl, bypassing "
        "access control in TypeCheckType.cj:43 for private/internal StructDecl, EnumDecl, and TypeAliasDecl.",
    )

    # FIND-VIS-4: IsTargetMemberVisibleToNode short-circuits `if (IsSameFile(node, target)) return true` (TypeCheckAccess.cj:412)
    # Called by LookUpImpl.cj:989 (processStructDeclBody) on members returned by fieldLookupClass (which walks superclasses).
    # A subclass in the same file as its superclass sees the superclass's `private` members!
    same_file = z3.Bool("f_vis4_same_file")
    same_class = z3.Bool("f_vis4_same_class")
    member_is_private = z3.Bool("f_vis4_member_private")
    actual_visible = z3.If(same_file, z3.BoolVal(True), same_class)
    spec_visible = z3.Implies(member_is_private, same_class)
    find(
        "FIND-VIS-4_same_file_bypasses_class_private_member_encapsulation",
        [same_file, z3.Not(same_class), member_is_private, actual_visible, z3.Not(spec_visible)],
        "packages/sema/src/TypeCheckAccess.cj:412",
        "IsTargetMemberVisibleToNode returns `true` whenever `IsSameFile(node, target)` before calling "
        "IsLegalAccess, allowing a subclass in the same file (LookUpImpl.cj:989) to resolve its superclass's `private` members.",
    )

    # Proof 10: Bidirectional Soundness + Completeness of CheckNominalDeclAccessLevelValidity
    # on ExtendDecl (`packages/sema/src/LegalityOfUsage/CheckInternalTypeUse.cj:126-156`).
    # In Cangjie, interface-implementing extend members MUST be declared `public` even when an
    # implemented interface has lower visibility (e.g. `extend PublicType <: ProtectedInterface`,
    # as in `std.unittest.common/pretty_serialization.cj`). The effective export bound is:
    #   export_bound = min(extended_ty_vis, iface_vis)
    # where `iface_vis = PUB` when no interface is implemented (direct extend).
    ext_ty_vis, ext_iface_vis, ext_sig_vis = z3.Ints("ext_ty_vis ext_iface_vis ext_sig_vis")
    ext_accepts = z3.Bool("ext_accepts")
    export_bound = z3.If(ext_ty_vis <= ext_iface_vis, ext_ty_vis, ext_iface_vis)

    def extend_check_accepts(ty_v, if_v, sig_v, ignore_iface_vis=False, skip_extend=False):
        if skip_extend:
            return z3.BoolVal(True)
        bound = ty_v if ignore_iface_vis else z3.If(ty_v <= if_v, ty_v, if_v)
        return z3.Implies(bound > PRIV, bound <= sig_v)

    # Spec contract: an extend member signature is legal iff every caller who can access BOTH
    # the extended type and the implemented interface (rank <= export_bound) can also access
    # the types exposed in the member's signature (rank <= ext_sig_vis), i.e., export_bound <= ext_sig_vis
    # whenever export_bound > PRIV (private extends cannot leak outside their defining file).
    spec_extend_legal = z3.Implies(export_bound > PRIV, export_bound <= ext_sig_vis)

    prove(
        "vis_extend_export_bound_bidirectional_sound_and_complete",
        [
            valid_access(ext_ty_vis), valid_access(ext_iface_vis), valid_access(ext_sig_vis),
            ext_accepts == extend_check_accepts(ext_ty_vis, ext_iface_vis, ext_sig_vis),
        ],
        z3.And(
            # Soundness: every accepted extend member obeys the spec (no leakage past export_bound)
            z3.Implies(ext_accepts, spec_extend_legal),
            # Completeness: every spec-legal extend member (including `extend PublicType <: ProtectedInterface`
            # using a `protected` type in its public method signature, e.g. `pretty_serialization.cj`) is accepted!
            z3.Implies(spec_extend_legal, ext_accepts),
        ),
        {
            "skip_extend_decl_unsound": [
                valid_access(ext_ty_vis), valid_access(ext_iface_vis), valid_access(ext_sig_vis),
                ext_accepts == extend_check_accepts(ext_ty_vis, ext_iface_vis, ext_sig_vis, skip_extend=True),
            ],
            "ignore_iface_vis_false_positive_on_protected_iface": [
                valid_access(ext_ty_vis), valid_access(ext_iface_vis), valid_access(ext_sig_vis),
                ext_ty_vis == PUB, ext_iface_vis == PROT, ext_sig_vis == PROT,
                ext_accepts == extend_check_accepts(ext_ty_vis, ext_iface_vis, ext_sig_vis, ignore_iface_vis=True),
            ],
        },
    )
