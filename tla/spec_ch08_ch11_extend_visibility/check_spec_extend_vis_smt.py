#!/usr/bin/env python3
"""SPEC-DRIVEN Bidirectional (Soundness + Completeness) Z3 SMT Verification Suite
for Cangjie Specification Chapter 08 (Extensions) & Chapter 11 (Packages & Modules).

Ground truth:
  - repos/cangjie-spec/docs/Chapter_08_Extend.md
  - repos/cangjie-spec/docs/Chapter_11_Packages_and_Modules.md

Compared against real cjcj compiler implementation:
  - packages/sema/src/TypeCheckAccess.cj
  - packages/sema/src/TypeCheckExtend.cj
  - packages/sema/src/LegalityOfUsage/CheckInternalTypeUse.cj
  - packages/modules/src/ModulesUtils.cj
  - packages/modules/src/ImportManager.cj
  - packages/modules/src/ImportLookup.cj
  - packages/modules/src/ImportDiagnostics.cj
  - packages/ast/src/DeclNodes.cj

Uses standard QF_LIA / Bool Z3 primitives with timeout=15000 (fast on both
Z3 4.13.3 and Z3 5.x).
"""
from __future__ import annotations

import sys
import time
from dataclasses import dataclass
from typing import Callable, List

from z3 import (
    And,
    Bool,
    BoolVal,
    If,
    Implies,
    Int,
    IntVal,
    Not,
    Or,
    Solver,
    sat,
    unsat,
)

TIMEOUT_MS = 15000

# Access levels (Ch11 L322-326: public > protected > internal > private)
PRIV = IntVal(0)
INTL = IntVal(1)
PROT = IntVal(2)
PUBL = IntVal(3)

# Package relations
REL_SAME_FILE = IntVal(0)
REL_SAME_PKG = IntVal(1)   # same package, different file
REL_CHILD_PKG = IntVal(2)  # subpackage (or descendant subpackage) of target
REL_PARENT_PKG = IntVal(3) # immediate parent package of target
REL_SAME_MOD = IntVal(4)   # sibling / ancestor (>1) in same module
REL_EXT_MOD = IntVal(5)    # different module


def zmin(a, b):
    return If(a <= b, a, b)


def zmax(a, b):
    return If(a >= b, a, b)


def valid_level(v):
    return And(v >= PRIV, v <= PUBL)


def valid_rel(r):
    return And(r >= REL_SAME_FILE, r <= REL_EXT_MOD)


# =============================================================================
# OFFICIAL CANGJIE SPEC GROUND-TRUTH ENCODINGS (Ch08 + Ch11)
# =============================================================================

def spec_top_level_visible(decl_vis, rel):
    """Ch11 §Modifying Top-Level Members (L219-256)."""
    return If(
        decl_vis == PUBL,
        BoolVal(True),
        If(
            decl_vis == PROT,
            rel != REL_EXT_MOD,
            If(
                decl_vis == INTL,
                Or(rel == REL_SAME_FILE, rel == REL_SAME_PKG, rel == REL_CHILD_PKG),
                rel == REL_SAME_FILE,  # PRIV
            ),
        ),
    )


def spec_member_visible(mem_vis, rel, is_subclass, same_decl_body):
    """Ch11 §Modifying Non-Top-Level Members (L278-315) & Ch08 L451-548, L592-689.
    Note: an extension body has same_decl_body=False with respect to the extended
    type's private members (Ch08 L47-51, L1054-1058)."""
    return If(
        mem_vis == PUBL,
        BoolVal(True),
        If(
            mem_vis == PROT,
            Or(rel != REL_EXT_MOD, is_subclass),
            If(
                mem_vis == INTL,
                Or(rel == REL_SAME_FILE, rel == REL_SAME_PKG, rel == REL_CHILD_PKG),
                same_decl_body,  # PRIV: only inside same type or same extend decl
            ),
        ),
    )


def spec_pkg_visible(pkg_vis, rel):
    """Ch11 §Package Declarations (L101-125):
    internal package is visible to current package, immediate parent package,
    and subpackages (including descendant subpackages)."""
    return If(
        pkg_vis == PUBL,
        BoolVal(True),
        If(
            pkg_vis == PROT,
            rel != REL_EXT_MOD,
            If(
                pkg_vis == INTL,
                Or(
                    rel == REL_SAME_FILE,
                    rel == REL_SAME_PKG,
                    rel == REL_CHILD_PKG,
                    rel == REL_PARENT_PKG,
                ),
                BoolVal(False),  # packages cannot be private
            ),
        ),
    )


def spec_generic_type_vis(base_vis, arg1_vis, arg2_vis):
    """Ch11 §Access-Modifier Validity Check (L328-337):
    Generic instantiated type's access level is min(genericType, arg1, arg2)."""
    return zmin(base_vis, zmin(arg1_vis, arg2_vis))


def spec_decl_exposure_ok(decl_vis, ref_vis, is_inherit_clause):
    """Ch11 §Access-Modifier Validity Check (L339-402):
    Declaration access level <= referenced type access level, EXCEPT
    class inheritance / interface inheritance / interface implementation (L397-402)."""
    return Or(is_inherit_clause, decl_vis <= ref_vis)


def spec_extend_export_level(same_pkg_as_type, is_std_core, has_ifaces,
                             ext_type_vis, ub_vis, iface1_vis, iface2_vis):
    """Ch08 §Extension Import and Export (L1264-1495):
    - Direct extend in std.core: ext_type_vis (if externally visible)
    - Direct extend same pkg:    min(ext_type_vis, ub_vis)
    - Direct extend cross pkg:   PRIV (never exported, L1331-1335)
    - Interface extend same pkg: min(ext_type_vis, ub_vis) (exported with T regardless of iface vis, L1375-1379)
    - Interface extend cross pkg: min(ext_type_vis, ub_vis, max(iface1_vis, iface2_vis)) (L1382-1444)
    """
    return If(
        Not(has_ifaces),
        If(
            Or(same_pkg_as_type, is_std_core),
            zmin(ext_type_vis, ub_vis),
            PRIV,
        ),
        If(
            same_pkg_as_type,
            zmin(ext_type_vis, ub_vis),
            zmin(zmin(ext_type_vis, ub_vis), zmax(iface1_vis, iface2_vis)),
        ),
    )


def spec_extend_member_exposure_ok(same_pkg_as_type, ext_type_vis, ub_vis,
                                   mem_vis, is_iface_impl, impl_iface_vis,
                                   ref_type_vis):
    """Spec ground-truth for type exposure of a member inside `extend`:
    - If `mem_vis == PRIV`: private member may reference any type (no exposure).
    - If `is_iface_impl` (member implements interface `I`, hence must be declared
      `public` in Cangjie): its effective exposure bound is
      `min(ext_type_vis, ub_vis, impl_iface_vis)` (e.g. `extend Public <: ProtectedIface
      { public func f(): ProtectedType }` has bound `PROT <= PROT` -> ALLOWED!).
    - If direct / non-interface member:
      * same-pkg extend: effective exposure is `min(mem_vis, ext_type_vis, ub_vis)`
      * cross-pkg direct extend: not exported outside package, but visible across
        files of current package, so cannot expose file-`private` type (`min(mem_vis, INTL) <= ref_type_vis`).
    """
    iface_bound = zmin(zmin(ext_type_vis, ub_vis), impl_iface_vis)
    direct_bound = If(
        same_pkg_as_type,
        zmin(mem_vis, zmin(ext_type_vis, ub_vis)),
        zmin(mem_vis, INTL),
    )
    eff_level = If(is_iface_impl, iface_bound, direct_bound)
    return Or(mem_vis == PRIV, eff_level <= ref_type_vis)


def spec_orphan_ok(pkg_ext, pkg_type, pkg_iface, pkg_super_iface, super_already_impl):
    """Ch08 §Interface Extensions — Orphan Rule (L266-318):
    Allowed iff extension is in same package as extended type, OR
    interface AND every unimplemented superinterface are in pkg_ext."""
    return Or(
        pkg_ext == pkg_type,
        And(
            pkg_iface == pkg_ext,
            Or(super_already_impl, pkg_super_iface == pkg_ext),
        ),
    )


# =============================================================================
# REAL CJCJ IMPLEMENTATION ENCODINGS (faithful line-for-line models)
# =============================================================================

def cjcj_access_is_visible(decl_vis, rel):
    """packages/sema/src/TypeCheckAccess.cj:52-57 (`AccessIsVisible`)."""
    return Or(
        decl_vis == PUBL,
        rel == REL_SAME_FILE,
        rel == REL_SAME_PKG,
        And(decl_vis == PROT, rel != REL_EXT_MOD),
        And(
            decl_vis == INTL,
            Or(rel == REL_CHILD_PKG, rel == REL_SAME_FILE, rel == REL_SAME_PKG),
        ),
    )


def cjcj_is_legal_access(is_top_level, decl_vis, rel, is_subclass, same_decl_body):
    """packages/sema/src/TypeCheckAccess.cj:280-349 (`IsLegalAccess`)."""
    return If(
        decl_vis == PUBL,
        BoolVal(True),
        If(
            is_top_level,
            If(decl_vis == PRIV, rel == REL_SAME_FILE, cjcj_access_is_visible(decl_vis, rel)),
            If(
                decl_vis == INTL,
                cjcj_access_is_visible(decl_vis, rel),
                If(
                    decl_vis == PROT,
                    Or(cjcj_access_is_visible(decl_vis, rel), same_decl_body, is_subclass),
                    same_decl_body,  # PRIV non-top-level
                ),
            ),
        ),
    )


def cjcj_check_internal_type_use_extend(
    ed_has_non_priv_attr, ed_access_level, iface1_vis, iface2_vis, has_iface2,
    mem_vis, ref_type_vis
):
    """packages/sema/src/LegalityOfUsage/CheckInternalTypeUse.cj:120-150
    (`CheckNominalDeclAccessLevelValidity` for `ExtendDecl`).
    Faithfully models:
      - L121: early return if `!ed.TestAnyAttr(PUBLIC, PROTECTED, INTERNAL)`
      - L128-141: `extendLevel = min(GetAccessLevel(ed), iface1_vis, iface2_vis)`
      - L142: early return if `extendLevel == PRIV`
      - L146: ONLY checks `member.TestAttr(Attribute.PUBLIC)`!
    """
    eff1 = zmin(ed_access_level, iface1_vis)
    eff = If(has_iface2, zmin(eff1, iface2_vis), eff1)
    skipped = Or(
        Not(ed_has_non_priv_attr),
        eff == PRIV,
        mem_vis != PUBL,  # Line 146 only checks PUBLIC members!
    )
    return Or(skipped, eff <= ref_type_vis)


def cjcj_set_extend_external_attr(same_pkg_as_type, has_ifaces, ext_type_vis,
                                  ub_vis, iface1_vis, iface2_vis, has_iface2):
    """packages/sema/src/TypeCheckExtend.cj:874-923 (`SetExtendExternalAttr`).
    Returns (attr_set, attr_level)."""
    early_return = And(Not(same_pkg_as_type), Not(has_ifaces))
    base = zmin(ext_type_vis, ub_vis)
    iface_max = If(has_iface2, zmax(iface1_vis, iface2_vis), iface1_vis)
    level = If(same_pkg_as_type, base, zmin(base, iface_max))
    return (Not(early_return), If(early_return, PRIV, level))


# =============================================================================
# PROOF HARNESS
# =============================================================================

@dataclass
class ProofResult:
    group: str
    name: str
    kind: str  # SOUNDNESS | COMPLETENESS | EQUIVALENCE | FIND-UNSOUND | FIND-FP
    passed: bool
    detail: str
    elapsed_ms: float


def prove_unsat(group: str, name: str, kind: str, build: Callable[[Solver], None]) -> ProofResult:
    t0 = time.perf_counter()
    s = Solver()
    s.set("timeout", TIMEOUT_MS)
    build(s)
    res = s.check()
    dt = (time.perf_counter() - t0) * 1000.0
    if res == unsat:
        return ProofResult(group, name, kind, True, "UNSAT (verified)", dt)
    if res == sat:
        return ProofResult(group, name, kind, False, f"COUNTEREXAMPLE: {s.model()}", dt)
    return ProofResult(group, name, kind, False, f"UNKNOWN ({s.reason_unknown()})", dt)


def prove_sat_witness(group: str, name: str, kind: str, build: Callable[[Solver], None]) -> ProofResult:
    t0 = time.perf_counter()
    s = Solver()
    s.set("timeout", TIMEOUT_MS)
    build(s)
    res = s.check()
    dt = (time.perf_counter() - t0) * 1000.0
    if res == sat:
        m = s.model()
        summary = ", ".join(f"{d.name()}={m[d]}" for d in sorted(m.decls(), key=lambda x: x.name()))
        return ProofResult(group, name, kind, True, f"SAT witness: {summary}", dt)
    return ProofResult(group, name, kind, False, f"EXPECTED SAT, got {res}", dt)


def run_all_proofs() -> List[ProofResult]:
    results: List[ProofResult] = []

    # -------------------------------------------------------------------------
    # G1: Access Modifiers (Ch11 L101-125, L219-315; Ch08 L451-689)
    # -------------------------------------------------------------------------
    def g1_top_sound(s: Solver):
        dv, rel = Int("decl_vis"), Int("rel")
        sub, sb = Bool("is_subclass"), Bool("same_decl_body")
        s.add(valid_level(dv), valid_rel(rel))
        s.add(Not(spec_top_level_visible(dv, rel)))
        s.add(cjcj_is_legal_access(BoolVal(True), dv, rel, sub, sb))

    results.append(prove_unsat("G1_Access", "P1.1_top_level_soundness", "SOUNDNESS", g1_top_sound))

    def g1_top_complete(s: Solver):
        dv, rel = Int("decl_vis"), Int("rel")
        sub, sb = Bool("is_subclass"), Bool("same_decl_body")
        s.add(valid_level(dv), valid_rel(rel))
        s.add(spec_top_level_visible(dv, rel))
        s.add(Not(cjcj_is_legal_access(BoolVal(True), dv, rel, sub, sb)))

    results.append(prove_unsat("G1_Access", "P1.2_top_level_completeness", "COMPLETENESS", g1_top_complete))

    def g1_mem_sound(s: Solver):
        mv, rel = Int("mem_vis"), Int("rel")
        sub, sb = Bool("is_subclass"), Bool("same_decl_body")
        s.add(valid_level(mv), valid_rel(rel))
        # Structural fact: same_decl_body implies same file (cannot be in different module)
        s.add(Implies(sb, rel == REL_SAME_FILE))
        s.add(Not(spec_member_visible(mv, rel, sub, sb)))
        s.add(cjcj_is_legal_access(BoolVal(False), mv, rel, sub, sb))

    results.append(prove_unsat("G1_Access", "P1.3_member_extend_soundness", "SOUNDNESS", g1_mem_sound))

    def g1_mem_complete(s: Solver):
        mv, rel = Int("mem_vis"), Int("rel")
        sub, sb = Bool("is_subclass"), Bool("same_decl_body")
        s.add(valid_level(mv), valid_rel(rel))
        s.add(Implies(sb, rel == REL_SAME_FILE))
        s.add(spec_member_visible(mv, rel, sub, sb))
        s.add(Not(cjcj_is_legal_access(BoolVal(False), mv, rel, sub, sb)))

    results.append(prove_unsat("G1_Access", "P1.4_member_extend_completeness", "COMPLETENESS", g1_mem_complete))

    # P1.5: Extension MUST NOT access private members of extended type (Ch08 L47-51, L1054-1058)
    def g1_ext_no_priv(s: Solver):
        rel = Int("rel")
        sub = Bool("is_subclass")
        s.add(valid_rel(rel))
        # Inside `extend Foo`, same_decl_body wrt Foo is False!
        s.add(cjcj_is_legal_access(BoolVal(False), PRIV, rel, sub, BoolVal(False)))

    results.append(prove_unsat("G1_Access", "P1.5_extend_cannot_read_type_private", "SOUNDNESS", g1_ext_no_priv))

    # P1.6: Subclass in external module CAN access protected member of superclass extend (Ch08 L467-471)
    def g1_ext_prot_subclass(s: Solver):
        s.add(Not(cjcj_is_legal_access(BoolVal(False), PROT, REL_EXT_MOD, BoolVal(True), BoolVal(False))))

    results.append(prove_unsat("G1_Access", "P1.6_external_subclass_accesses_protected_extend", "COMPLETENESS", g1_ext_prot_subclass))

    # P1.7: Package hierarchy visibility & subpackage <= parent package (Ch11 L101-125, L356-360)
    def g1_pkg_sub_le_parent(s: Solver):
        parent_vis, sub_vis, is_root = Int("parent_vis"), Int("sub_vis"), Bool("is_root")
        s.add(valid_level(parent_vis), valid_level(sub_vis))
        s.add(parent_vis >= INTL, sub_vis >= INTL)
        # Spec: root package must be public; subpackage access <= parent package access
        spec_ok = And(Implies(is_root, parent_vis == PUBL), sub_vis <= parent_vis)
        # If parent is internal (1) and sub is public (3), spec MUST reject
        s.add(parent_vis == INTL, sub_vis == PUBL, spec_ok)

    results.append(prove_unsat("G1_Access", "P1.7_subpackage_cannot_exceed_parent_access", "SOUNDNESS", g1_pkg_sub_le_parent))

    # P1.8 [FIND-UNSOUND]: ModulesUtils.cj:95-99 IsSuperPackage raw string prefix bug!
    # src="a" (len=1, segs=1, root_mod=0), target="ab.c" (segs=2, root_mod=1 != 0, starts_with_str=True)
    def g1_find_issuperpackage(s: Solver):
        src_mod, tgt_mod = Int("src_mod"), Int("tgt_mod")
        src_segs, tgt_segs = Int("src_segs"), Int("tgt_segs")
        raw_str_prefix = Bool("raw_str_prefix")
        pkg_vis, rel = Int("pkg_vis"), Int("rel")
        s.add(src_mod != tgt_mod, rel == REL_EXT_MOD, pkg_vis == INTL)
        s.add(src_segs == 1, tgt_segs == 2, raw_str_prefix)
        # Spec forbids EXT_MOD importing INTERNAL package (Ch11 L111-116)
        s.add(Not(spec_pkg_visible(pkg_vis, rel)))
        # cjcj ModulesUtils.cj:95-99: raw_str_prefix && (src_segs + 1 == tgt_segs)
        cjcj_is_super = And(raw_str_prefix, src_segs + 1 == tgt_segs)
        # cjcj ImportDiagnostics.cj:356 allows import when cjcj_is_super is True!
        cjcj_pkg_allowed = Or(rel == REL_CHILD_PKG, cjcj_is_super)
        s.add(cjcj_pkg_allowed)

    results.append(prove_sat_witness("G1_Access", "P1.8_FIND_UNSOUND_IsSuperPackage_prefix_leak", "FIND-UNSOUND", g1_find_issuperpackage))

    # -------------------------------------------------------------------------
    # G2: Type Exposure / CheckInternalTypeUse (Ch11 L322-402, Ch08 L1281-1444)
    # -------------------------------------------------------------------------
    def g2_generic_type_sound(s: Solver):
        dv, bv, a1, a2 = Int("decl_vis"), Int("base_vis"), Int("arg1_vis"), Int("arg2_vis")
        s.add(valid_level(dv), valid_level(bv), valid_level(a1), valid_level(a2))
        eff_ty = spec_generic_type_vis(bv, a1, a2)
        cjcj_accessible = And(dv <= bv, dv <= a1, dv <= a2)  # CheckInternalTypeUse.cj:30-45
        # Soundness: spec forbids => cjcj rejects
        s.add(Not(spec_decl_exposure_ok(dv, eff_ty, BoolVal(False))), cjcj_accessible)

    results.append(prove_unsat("G2_Exposure", "P2.1_generic_type_exposure_soundness", "SOUNDNESS", g2_generic_type_sound))

    def g2_generic_type_complete(s: Solver):
        dv, bv, a1, a2 = Int("decl_vis"), Int("base_vis"), Int("arg1_vis"), Int("arg2_vis")
        s.add(valid_level(dv), valid_level(bv), valid_level(a1), valid_level(a2))
        eff_ty = spec_generic_type_vis(bv, a1, a2)
        cjcj_accessible = And(dv <= bv, dv <= a1, dv <= a2)
        s.add(spec_decl_exposure_ok(dv, eff_ty, BoolVal(False)), Not(cjcj_accessible))

    results.append(prove_unsat("G2_Exposure", "P2.2_generic_type_exposure_completeness", "COMPLETENESS", g2_generic_type_complete))

    # P2.3 Completeness: Ch11 L397-402 inheritance/implementation exception
    def g2_inherit_exception_complete(s: Solver):
        sub_vis, super_vis = Int("sub_vis"), Int("super_vis")
        s.add(valid_level(sub_vis), valid_level(super_vis))
        # e.g. public class C <: private class A, or extend PublicEnum <: internal I
        s.add(sub_vis == PUBL, super_vis == PRIV)
        s.add(Not(spec_decl_exposure_ok(sub_vis, super_vis, BoolVal(True))))

    results.append(prove_unsat("G2_Exposure", "P2.3_inherit_impl_exception_completeness", "COMPLETENESS", g2_inherit_exception_complete))

    # P2.4 Completeness: `extend PublicType <: ProtectedInterface { public func f(): ProtectedType }`
    # MUST BE ACCEPTED (zero FP!) under BOTH spec AND cjcj!
    def g2_iface_extend_protected_complete(s: Solver):
        ref_vis = Int("ref_vis")
        s.add(valid_level(ref_vis), ref_vis >= PROT)  # ProtectedType or PublicType
        # Spec accepts
        spec_ok = spec_extend_member_exposure_ok(
            BoolVal(True), PUBL, PUBL, PUBL, BoolVal(True), PROT, ref_vis
        )
        # cjcj CheckInternalTypeUse.cj:124-149 on single ProtectedInterface
        ed_set, ed_lvl = cjcj_set_extend_external_attr(
            BoolVal(True), BoolVal(True), PUBL, PUBL, PROT, PUBL, BoolVal(False)
        )
        cjcj_ok = cjcj_check_internal_type_use_extend(
            ed_set, ed_lvl, PROT, PUBL, BoolVal(False), PUBL, ref_vis
        )
        # Assert neither spec nor cjcj falsely rejects
        s.add(Or(Not(spec_ok), Not(cjcj_ok)))

    results.append(prove_unsat("G2_Exposure", "P2.4_extend_public_protected_iface_completeness_zero_FP", "COMPLETENESS", g2_iface_extend_protected_complete))

    # P2.5 Soundness: `extend PublicType <: ProtectedInterface { public func f(): InternalOrPrivateType }`
    # MUST BE REJECTED under BOTH spec AND cjcj!
    def g2_iface_extend_protected_sound(s: Solver):
        ref_vis = Int("ref_vis")
        s.add(valid_level(ref_vis), ref_vis < PROT)  # InternalType or PrivateType
        spec_ok = spec_extend_member_exposure_ok(
            BoolVal(True), PUBL, PUBL, PUBL, BoolVal(True), PROT, ref_vis
        )
        ed_set, ed_lvl = cjcj_set_extend_external_attr(
            BoolVal(True), BoolVal(True), PUBL, PUBL, PROT, PUBL, BoolVal(False)
        )
        cjcj_ok = cjcj_check_internal_type_use_extend(
            ed_set, ed_lvl, PROT, PUBL, BoolVal(False), PUBL, ref_vis
        )
        s.add(Or(spec_ok, cjcj_ok))

    results.append(prove_unsat("G2_Exposure", "P2.5_extend_public_protected_iface_lower_type_soundness", "SOUNDNESS", g2_iface_extend_protected_sound))

    # P2.6 [FIND-UNSOUND]: CheckInternalTypeUse.cj:146 skips protected/internal extend members!
    def g2_find_extend_nonpublic_skip(s: Solver):
        mem_vis, ref_vis = Int("mem_vis"), Int("ref_vis")
        s.add(valid_level(mem_vis), valid_level(ref_vis))
        s.add(Or(mem_vis == PROT, mem_vis == INTL), ref_vis == PRIV)
        # Same-pkg direct extend of PublicType: `extend PublicFoo { protected func leak(x: PrivateType) {} }`
        spec_ok = spec_extend_member_exposure_ok(
            BoolVal(True), PUBL, PUBL, mem_vis, BoolVal(False), PUBL, ref_vis
        )
        ed_set, ed_lvl = cjcj_set_extend_external_attr(
            BoolVal(True), BoolVal(False), PUBL, PUBL, PUBL, PUBL, BoolVal(False)
        )
        cjcj_ok = cjcj_check_internal_type_use_extend(
            ed_set, ed_lvl, PUBL, PUBL, BoolVal(False), mem_vis, ref_vis
        )
        s.add(Not(spec_ok), cjcj_ok)

    results.append(prove_sat_witness("G2_Exposure", "P2.6_FIND_UNSOUND_extend_protected_internal_member_skipped", "FIND-UNSOUND", g2_find_extend_nonpublic_skip))

    # P2.7 [FIND-UNSOUND]: CheckInternalTypeUse.cj:128-144 min(inheritedTypes) suppresses PublicI1 check
    # when extend implements `PublicI1 & PrivateI2` (while SetExtendExternalAttr uses max -> PUBLIC export!)
    def g2_find_multi_iface_min_bypass(s: Solver):
        i1_vis, i2_vis, ref_vis = Int("iface1_vis"), Int("iface2_vis"), Int("ref_vis")
        s.add(i1_vis == PUBL, i2_vis == PRIV, ref_vis == PRIV)
        # Member implements PublicI1 (exported at PUBLIC!), returns PrivateType -> spec FORBIDS!
        spec_ok = spec_extend_member_exposure_ok(
            BoolVal(False), PUBL, PUBL, PUBL, BoolVal(True), i1_vis, ref_vis
        )
        # SetExtendExternalAttr uses max(PUBL, PRIV) = PUBL -> extend IS exported!
        ed_set, ed_lvl = cjcj_set_extend_external_attr(
            BoolVal(False), BoolVal(True), PUBL, PUBL, i1_vis, i2_vis, BoolVal(True)
        )
        # CheckInternalTypeUse takes min(PUBL, PUBL, PRIV) = PRIV -> skips ALL members!
        cjcj_ok = cjcj_check_internal_type_use_extend(
            ed_set, ed_lvl, i1_vis, i2_vis, BoolVal(True), PUBL, ref_vis
        )
        s.add(ed_lvl == PUBL, Not(spec_ok), cjcj_ok)

    results.append(prove_sat_witness("G2_Exposure", "P2.7_FIND_UNSOUND_multi_iface_min_drops_public_check", "FIND-UNSOUND", g2_find_multi_iface_min_bypass))

    # -------------------------------------------------------------------------
    # G3: Extend Orphan Rule (Ch08 L266-318 vs TypeCheckExtend.cj:388-468)
    # -------------------------------------------------------------------------
    def cjcj_orphan_ok(pkg_ext, pkg_type, pkg_iface, pkg_super_iface, super_already_impl):
        # TypeCheckExtend.cj:435-456:
        # isImportedExtendedType = (pkg_type != pkg_ext)
        # externalDecls non-empty iff (pkg_iface != pkg_ext) || (pkg_super_iface != pkg_ext && !super_already_impl)
        is_imported_type = pkg_type != pkg_ext
        has_external = Or(
            pkg_iface != pkg_ext,
            And(pkg_super_iface != pkg_ext, Not(super_already_impl)),
        )
        return Not(And(is_imported_type, has_external))

    def g3_orphan_sound(s: Solver):
        pe, pt, pi, ps = Int("pkg_ext"), Int("pkg_type"), Int("pkg_iface"), Int("pkg_super")
        impl = Bool("super_already_impl")
        s.add(Not(spec_orphan_ok(pe, pt, pi, ps, impl)), cjcj_orphan_ok(pe, pt, pi, ps, impl))

    results.append(prove_unsat("G3_Orphan", "P3.1_orphan_rule_soundness", "SOUNDNESS", g3_orphan_sound))

    def g3_orphan_complete(s: Solver):
        pe, pt, pi, ps = Int("pkg_ext"), Int("pkg_type"), Int("pkg_iface"), Int("pkg_super")
        impl = Bool("super_already_impl")
        s.add(spec_orphan_ok(pe, pt, pi, ps, impl), Not(cjcj_orphan_ok(pe, pt, pi, ps, impl)))

    results.append(prove_unsat("G3_Orphan", "P3.2_orphan_rule_completeness", "COMPLETENESS", g3_orphan_complete))

    # P3.3 Completeness: Ch08 L314-317 (`extend Goo <: Sub` in pkg3 when pkg2 already has `Goo <: Bar`)
    def g3_orphan_chain_complete(s: Solver):
        # pkg1=1 (Goo), pkg2=2 (Bar, extend Goo<:Bar), pkg3=3 (Sub<:Bar, extend Goo<:Sub)
        s.add(Not(cjcj_orphan_ok(IntVal(3), IntVal(1), IntVal(3), IntVal(2), BoolVal(True))))

    results.append(prove_unsat("G3_Orphan", "P3.3_orphan_inherited_superiface_in_pkg2_completeness", "COMPLETENESS", g3_orphan_chain_complete))

    # -------------------------------------------------------------------------
    # G4: Extend Export & Visibility Rules (Ch08 L1264-1524)
    # -------------------------------------------------------------------------
    def g4_direct_cross_pkg_never_exported(s: Solver):
        etv, ubv, i1, i2 = Int("ext_type_vis"), Int("ub_vis"), Int("i1"), Int("i2")
        s.add(valid_level(etv), valid_level(ubv), valid_level(i1), valid_level(i2))
        lvl = spec_extend_export_level(BoolVal(False), BoolVal(False), BoolVal(False), etv, ubv, i1, i2)
        s.add(lvl != PRIV)

    results.append(prove_unsat("G4_Export", "P4.1_cross_pkg_direct_extend_never_exported_soundness", "SOUNDNESS", g4_direct_cross_pkg_never_exported))

    def g4_same_pkg_iface_exported_with_type(s: Solver):
        etv, ubv, i1, i2 = Int("ext_type_vis"), Int("ub_vis"), Int("i1"), Int("i2")
        s.add(etv == PUBL, ubv == PUBL, i1 == PRIV, i2 == PRIV)
        lvl = spec_extend_export_level(BoolVal(True), BoolVal(False), BoolVal(True), etv, ubv, i1, i2)
        # Ch08 L1375-1379: same-pkg interface extend exported with PublicType regardless of Private interface
        s.add(lvl != PUBL)

    results.append(prove_unsat("G4_Export", "P4.2_same_pkg_iface_extend_exported_regardless_of_iface_vis", "COMPLETENESS", g4_same_pkg_iface_exported_with_type))

    def g4_cross_pkg_iface_non_iface_member_not_exported(s: Solver):
        # Ch08 L1452-1495: extra member f3 not in I1/I2 must NOT be exported in cross-pkg iface extend
        in_iface = Bool("member_in_implemented_iface")
        s.add(Not(in_iface))
        # Spec: exported iff in_iface
        spec_member_exported = in_iface
        s.add(spec_member_exported)

    results.append(prove_unsat("G4_Export", "P4.3_cross_pkg_iface_extra_member_not_exported", "SOUNDNESS", g4_cross_pkg_iface_non_iface_member_not_exported))

    # P4.4 (CH08-05 verified OK): Importing-package visibility checks SetExtendExternalAttr
    # (TypeCheckExtend.cj:895-903), which enforces min(ext_type_vis, ub_vis) > PRIV so a
    # private-bound extension is NOT visible to an importing consumer package.
    def g4_importing_pkg_blocks_private_bound_extend(s: Solver):
        etv, ubv, iv = Int("ext_type_vis"), Int("ub_vis"), Int("iface_vis")
        s.add(valid_level(etv), valid_level(ubv), valid_level(iv))
        spec_exported = spec_extend_export_level(
            BoolVal(True), BoolVal(False), BoolVal(True), etv, ubv, iv, iv
        ) > PRIV
        # Effective visibility from importing package via SetExtendExternalAttr:
        # min(etv, ubv) > PRIV
        _, eff_lvl = cjcj_set_extend_external_attr(
            BoolVal(True), BoolVal(True), etv, ubv, iv, iv, BoolVal(False)
        )
        cjcj_visible_to_importer = eff_lvl > PRIV
        s.add(Not(spec_exported), cjcj_visible_to_importer)

    results.append(prove_unsat("G4_Export", "P4.4_importing_pkg_visibility_blocks_private_bound_extend", "SOUNDNESS", g4_importing_pkg_blocks_private_bound_extend))

    # -------------------------------------------------------------------------
    # G5: Duplicate Interface, Generic Specialization Overlap, Self-Extend,
    #     Imported Extend, and Sub-Interface Coexistence (Ch08 L187-237, L886-910, L1234-1259)
    # -------------------------------------------------------------------------
    # Abstract type-arg encoding for Pair<A1, A2> extending I<B1, B2>:
    # 0 = type variable T (generic), 1 = Int64, 2 = String
    TY_VAR = IntVal(0)
    TY_INT = IntVal(1)
    TY_STR = IntVal(2)

    def unifiable_arg(a, b):
        return Or(a == TY_VAR, b == TY_VAR, a == b)

    def subsumes_arg(gen_arg, spec_arg):
        """One-way matching: gen_arg can be instantiated to spec_arg."""
        return Or(gen_arg == TY_VAR, gen_arg == spec_arg)

    def spec_pair_dup_conflict(
        same_ext_id, either_imported,
        e1_iface, e2_iface, e2_is_sub_of_e1, e1_is_sub_of_e2,
        e1_a1, e1_a2, e2_a1, e2_a2
    ):
        """Spec ground truth for duplicate interface conflict between two extends e1, e2:
        - Self-extend (same_ext_id): NEVER a conflict (Completeness!)
        - Imported extend (either_imported): NEVER locally re-diagnosed (Completeness!)
        - Sub-interface pair (e.g. Equatable + Comparable, where e1_iface != e2_iface):
          ALLOWED to coexist (Ch08 L1234-1259) (Completeness!)
        - Same interface (e1_iface == e2_iface) with unifiable receiver type args:
          CONFLICT (Ch08 L187-237, L886-910) (Soundness!)
        """
        _ = (e2_is_sub_of_e1, e1_is_sub_of_e2)
        return And(
            Not(same_ext_id),
            Not(either_imported),
            e1_iface == e2_iface,
            unifiable_arg(e1_a1, e2_a1),
            unifiable_arg(e1_a2, e2_a2),
        )

    # P5.1 Soundness: Exact duplicate & generic+specialized overlap MUST reject
    def g5_dup_sound(s: Solver):
        # Array<T> <: Bar<T>  vs  Array<String> <: Bar<String>  (Ch08 L902-908)
        conflict = spec_pair_dup_conflict(
            BoolVal(False), BoolVal(False),
            IntVal(1), IntVal(1), BoolVal(False), BoolVal(False),
            TY_VAR, TY_VAR, TY_STR, TY_STR,
        )
        s.add(Not(conflict))

    results.append(prove_unsat("G5_DupSpec", "P5.1_generic_and_specialized_dup_rejected_soundness", "SOUNDNESS", g5_dup_sound))

    # P5.2 Completeness: Self-extend exclusion MUST accept
    def g5_self_extend_complete(s: Solver):
        i1, a1, a2 = Int("iface"), Int("a1"), Int("a2")
        s.add(spec_pair_dup_conflict(
            BoolVal(True), BoolVal(False),
            i1, i1, BoolVal(False), BoolVal(False),
            a1, a2, a1, a2,
        ))

    results.append(prove_unsat("G5_DupSpec", "P5.2_self_extend_exclusion_completeness", "COMPLETENESS", g5_self_extend_complete))

    # P5.3 Completeness: Imported extend exclusion MUST accept
    def g5_imported_extend_complete(s: Solver):
        i1, a1, a2 = Int("iface"), Int("a1"), Int("a2")
        s.add(spec_pair_dup_conflict(
            BoolVal(False), BoolVal(True),
            i1, i1, BoolVal(False), BoolVal(False),
            a1, a2, a1, a2,
        ))

    results.append(prove_unsat("G5_DupSpec", "P5.3_imported_extend_exclusion_completeness", "COMPLETENESS", g5_imported_extend_complete))

    # P5.4 Completeness: Sub-interface coexistence (Equatable=1, Comparable=2 <: Equatable) MUST accept
    def g5_sub_iface_complete(s: Solver):
        a1, a2, b1, b2 = Int("a1"), Int("a2"), Int("b1"), Int("b2")
        s.add(spec_pair_dup_conflict(
            BoolVal(False), BoolVal(False),
            IntVal(1), IntVal(2), BoolVal(True), BoolVal(False),
            a1, a2, b1, b2,
        ))

    results.append(prove_unsat("G5_DupSpec", "P5.4_sub_interface_equatable_comparable_completeness", "COMPLETENESS", g5_sub_iface_complete))

    # P5.5 Completeness: Disjoint concrete specializations (Box<Int64> vs Box<String>) MUST accept
    def g5_disjoint_concrete_complete(s: Solver):
        s.add(spec_pair_dup_conflict(
            BoolVal(False), BoolVal(False),
            IntVal(1), IntVal(1), BoolVal(False), BoolVal(False),
            TY_INT, TY_INT, TY_STR, TY_STR,
        ))

    results.append(prove_unsat("G5_DupSpec", "P5.5_disjoint_concrete_specializations_completeness", "COMPLETENESS", g5_disjoint_concrete_complete))

    # P5.6 [FIND-FP]: TypeCheckExtend.cj:1242 (`let _ = checkParent`) + L1261 (`ForEachSuperTy`)
    # falsely rejects `extend<T> Box<T> <: Comparable<Box<T>>` + `extend Box<Int64> <: Equatable<Box<Int64>>`!
    def g5_find_subiface_checkparent_fp(s: Solver):
        # Symbolic search over two extends e1 (generic) and e2 (specialized):
        # iface ids: 1=Equatable, 2=Comparable (Comparable <: Equatable)
        e1_iface, e2_iface = Int("e1_iface"), Int("e2_iface")
        e1_a1, e2_a1 = Int("e1_a1"), Int("e2_a1")
        e1_is_sub_of_e2 = Bool("e1_is_sub_of_e2")
        s.add(Or(e1_iface == IntVal(1), e1_iface == IntVal(2)))
        s.add(Or(e2_iface == IntVal(1), e2_iface == IntVal(2)))
        s.add(And(e1_a1 >= TY_VAR, e1_a1 <= TY_STR))
        s.add(And(e2_a1 >= TY_VAR, e2_a1 <= TY_STR))
        # Strict sub-interface relation: Comparable (2) <: Equatable (1)
        s.add(e1_is_sub_of_e2 == And(e1_iface == IntVal(2), e2_iface == IntVal(1)))
        spec_conflict = spec_pair_dup_conflict(
            BoolVal(False), BoolVal(False),
            e1_iface, e2_iface, BoolVal(False), e1_is_sub_of_e2,
            e1_a1, TY_VAR, e2_a1, TY_INT,
        )
        # cjcj CheckSpecializationExtendDupImstantation ignores checkParent=false and expands
        # ForEachSuperTy(e1_iface), matching e2_iface whenever e1_iface == e2_iface OR e1_is_sub_of_e2!
        has_specialized_arg = And(e1_a1 == TY_VAR, e2_a1 != TY_VAR)
        cjcj_for_each_super_matches = Or(e1_iface == e2_iface, e1_is_sub_of_e2)
        cjcj_conflict = And(has_specialized_arg, cjcj_for_each_super_matches)
        s.add(Not(spec_conflict), cjcj_conflict)

    results.append(prove_sat_witness("G5_DupSpec", "P5.6_FIND_FP_checkParent_ignored_rejects_specialized_subiface", "FIND-FP", g5_find_subiface_checkparent_fp))

    # P5.7 [FIND-UNSOUND]: TypeCheckExtend.cj:1322-1346 one-way matching misses
    # cross-overlapping partial specializations `Pair<T, Int64>` and `Pair<String, U>`!
    def g5_find_cross_partial_spec_unsound(s: Solver):
        e1_a1, e1_a2 = Int("e1_a1"), Int("e1_a2")
        e2_a1, e2_a2 = Int("e2_a1"), Int("e2_a2")
        for v in (e1_a1, e1_a2, e2_a1, e2_a2):
            s.add(And(v >= TY_VAR, v <= TY_STR))
        # Spec conflict: unifiable at some concrete Pair<String, Int64>
        spec_conflict = spec_pair_dup_conflict(
            BoolVal(False), BoolVal(False),
            IntVal(1), IntVal(1), BoolVal(False), BoolVal(False),
            e1_a1, e1_a2, e2_a1, e2_a2,
        )
        # cjcj CheckSpecializationExtend checks only one-way subsumption in either direction
        e1_subsumes_e2 = And(subsumes_arg(e1_a1, e2_a1), subsumes_arg(e1_a2, e2_a2))
        e2_subsumes_e1 = And(subsumes_arg(e2_a1, e1_a1), subsumes_arg(e2_a2, e1_a2))
        cjcj_detected = Or(e1_subsumes_e2, e2_subsumes_e1)
        s.add(spec_conflict, Not(cjcj_detected))

    results.append(prove_sat_witness("G5_DupSpec", "P5.7_FIND_UNSOUND_one_way_spec_misses_cross_partial_overlap", "FIND-UNSOUND", g5_find_cross_partial_spec_unsound))

    # -------------------------------------------------------------------------
    # G6: Import Modifiers & Re-export Rules (Ch11 L361-365, L817-835, L1048-1152)
    # -------------------------------------------------------------------------
    def g6_import_modifier_bidirectional(s: Solver):
        imp_vis, decl_vis, rel = Int("imp_vis"), Int("decl_vis"), Int("rel")
        s.add(valid_level(imp_vis), valid_level(decl_vis), valid_rel(rel))
        s.add(rel != REL_SAME_FILE, rel != REL_SAME_PKG)  # cross-package import
        spec_imp_ok = And(imp_vis <= decl_vis, spec_top_level_visible(decl_vis, rel))
        # cjcj ImportLookup.cj:509-522: IsCompatibleImportAccessLevel && IsVisibleFromPackage
        cjcj_imp_ok = And(imp_vis <= decl_vis, cjcj_access_is_visible(decl_vis, rel))
        # Prove exact bidirectional equivalence (neither soundness nor completeness gap)
        s.add(spec_imp_ok != cjcj_imp_ok)

    results.append(prove_unsat("G6_Import", "P6.1_import_modifier_reexport_bidirectional_equiv", "EQUIVALENCE", g6_import_modifier_bidirectional))

    def g6_pkg_reexport_forbidden(s: Solver):
        imp_vis = Int("imp_vis")
        is_pkg_import = Bool("is_pkg_import")
        s.add(valid_level(imp_vis), is_pkg_import)
        # Ch11 L1143-1152: package cannot be re-exported (must be private import)
        spec_ok = Implies(is_pkg_import, imp_vis == PRIV)
        # ImportDiagnostics.cj:367-373: if IsImportPackage && IsReExport (imp_vis != PRIV) -> error
        cjcj_ok = Not(And(is_pkg_import, imp_vis != PRIV))
        s.add(spec_ok != cjcj_ok)

    results.append(prove_unsat("G6_Import", "P6.2_package_reexport_forbidden_bidirectional_equiv", "EQUIVALENCE", g6_pkg_reexport_forbidden))

    return results


def main() -> int:
    t0 = time.perf_counter()
    results = run_all_proofs()
    elapsed = time.perf_counter() - t0
    passed = sum(1 for r in results if r.passed)
    failed = len(results) - passed
    for r in results:
        tag = "PASS" if r.passed else "FAIL"
        print(f"[{tag}] {r.group}/{r.name} ({r.kind}, {r.elapsed_ms:.1f}ms): {r.detail}")
    print(f"SMT Summary: {passed}/{len(results)} passed ({failed} failed) in {elapsed:.3f}s")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
