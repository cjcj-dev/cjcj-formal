---------------------------- MODULE SpecExtendVis ----------------------------
(*
 * SPEC-DRIVEN Bidirectional (Soundness + Completeness) TLA+ Model of
 * Cangjie Language Specification:
 *   - Chapter 08: Extensions (Chapter_08_Extend.md)
 *       * S8.1.2 Interface Extensions, Duplicate Interface, Orphan Rule (L156-318)
 *       * S8.2   Extension Members & Modifiers (L451-689)
 *       * S8.3   Generic Extensions & Specialization Overlap (L755-960)
 *       * S8.5   Extension Inheritance & Sub-Interface Ordering (L1234-1259)
 *       * S8.6   Extension Import & Export (L1264-1524)
 *   - Chapter 11: Packages and Modules (Chapter_11_Packages_and_Modules.md)
 *       * S11.1.1 Package Declarations & Visibility (L101-125)
 *       * S11.1.3 Access Modifiers: Top-Level & Non-Top-Level (L219-315)
 *       * S11.1.3 Access-Modifier Validity / Type Exposure (L322-402)
 *
 * Verifies BOTH:
 *   - Soundness:    spec-forbidden program MUST be rejected
 *   - Completeness: spec-allowed program MUST be accepted (zero false positives
 *                   on interface-extend with protected interface, self-extend,
 *                   imported extend, and Equatable/Comparable sub-interface pairs)
 *)
EXTENDS Integers, Sequences

CONSTANT MODE
(* MODE \in {"SOUND", "NEG_VIS_LEAK", "NEG_EXTEND_SKIP",
             "NEG_IFACE_PROTECTED_FP", "NEG_SUBIFACE_FP"} *)

PRIV == 0
INTL == 1
PROT == 2
PUBL == 3
Levels == {PRIV, INTL, PROT, PUBL}

PkgRels == {"SAME_FILE", "SAME_PKG", "CHILD_PKG", "PARENT_PKG", "SAME_MOD", "EXT_MOD"}
DeclKinds == {"TOP_DECL", "PKG_DECL", "MEM_DECL", "EXT_IFACE_MEM"}
DupKinds == {"NONE", "SELF_EXTEND", "IMPORTED_EXTEND", "SUB_IFACE_PAIR", "EXACT_DUP", "SPEC_OVERLAP"}
Phases == {"READY", "CHECK_ACCESS", "CHECK_EXPOSURE", "CHECK_ORPHAN", "CHECK_DUP", "CHECK_COUPLED", "DONE"}

Min2(a, b) == IF a <= b THEN a ELSE b
Max2(a, b) == IF a >= b THEN a ELSE b

VARIABLES
    phase,
    pkg_rel,
    decl_kind,
    decl_vis,
    is_subclass,
    same_decl_body,
    ext_same_pkg,
    iface_local_unimpl,
    iface_vis,
    ext_type_vis,
    ref_type_vis,
    dup_kind,
    spec_access_ok,
    impl_access_ok,
    spec_exposure_ok,
    impl_exposure_ok,
    spec_orphan_ok,
    impl_orphan_ok,
    spec_dup_ok,
    impl_dup_ok

vars == <<
    phase, pkg_rel, decl_kind, decl_vis, is_subclass, same_decl_body,
    ext_same_pkg, iface_local_unimpl, iface_vis, ext_type_vis, ref_type_vis,
    dup_kind, spec_access_ok, impl_access_ok, spec_exposure_ok,
    impl_exposure_ok, spec_orphan_ok, impl_orphan_ok, spec_dup_ok, impl_dup_ok
>>

(* --- Official Spec Ground-Truth Predicates --- *)

(* Ch11 L101-125, L219-315, Ch08 L451-548 *)
SpecAccessAllowed(dk, dv, rel, sub, same_body) ==
    IF dk = "TOP_DECL" THEN
        CASE dv = PUBL -> TRUE
          [] dv = PROT -> rel \in {"SAME_FILE", "SAME_PKG", "CHILD_PKG", "PARENT_PKG", "SAME_MOD"}
          [] dv = INTL -> rel \in {"SAME_FILE", "SAME_PKG", "CHILD_PKG"}
          [] dv = PRIV -> rel = "SAME_FILE"
    ELSE IF dk = "PKG_DECL" THEN
        (* Package decl cannot be private; internal pkg visible to same, immediate parent, and child *)
        CASE dv = PUBL -> TRUE
          [] dv = PROT -> rel \in {"SAME_FILE", "SAME_PKG", "CHILD_PKG", "PARENT_PKG", "SAME_MOD"}
          [] dv = INTL -> rel \in {"SAME_FILE", "SAME_PKG", "CHILD_PKG", "PARENT_PKG"}
          [] dv = PRIV -> FALSE
    ELSE
        (* MEM_DECL / EXT_IFACE_MEM: private only inside same decl; protected in module or subclass *)
        CASE dv = PUBL -> TRUE
          [] dv = PROT -> (rel \in {"SAME_FILE", "SAME_PKG", "CHILD_PKG", "PARENT_PKG", "SAME_MOD"}) \/ sub
          [] dv = INTL -> rel \in {"SAME_FILE", "SAME_PKG", "CHILD_PKG"}
          [] dv = PRIV -> same_body

(* Ch11 L322-402 & Ch08 L1281-1444:
 * For EXT_IFACE_MEM (e.g. `extend PublicType <: ProtectedIface { public func f(): ProtectedType }`),
 * Cangjie requires `public` on interface-impl methods while export level is bounded by
 * min(extendedType, interface), so effective exposure check level is min(ext_type_vis, iface_vis).
 * For non-interface members (TOP_DECL / MEM_DECL), effective level is decl_vis itself. *)
SpecExposureAllowed(dk, dv, ext_tv, if_v, ref_tv) ==
    IF dk = "EXT_IFACE_MEM" THEN
        Min2(ext_tv, if_v) <= ref_tv
    ELSE IF dk = "PKG_DECL" THEN
        TRUE
    ELSE
        dv <= ref_tv

(* Ch08 L266-318: Orphan rule *)
SpecOrphanAllowed(same_pkg, local_unimpl) ==
    same_pkg \/ local_unimpl

(* Ch08 L187-237, L886-910, L1234-1259:
 * Self-extend, imported extend, and Equatable/Comparable sub-interface pairs MUST be accepted;
 * exact duplicate interfaces and generic specialization overlaps MUST be rejected. *)
SpecDupAllowed(dk) ==
    dk \in {"NONE", "SELF_EXTEND", "IMPORTED_EXTEND", "SUB_IFACE_PAIR"}

(* --- Modeled Checker Predicates (with Negative-Control Fault Injection) --- *)

ImplAccessAllowed(dk, dv, rel, sub, same_body) ==
    IF MODE = "NEG_VIS_LEAK" /\ dk = "PKG_DECL" /\ dv = INTL /\ rel = "EXT_MOD" THEN
        TRUE  (* Models ModulesUtils.cj:95 IsSuperPackage("a","ab.c") prefix leak *)
    ELSE
        SpecAccessAllowed(dk, dv, rel, sub, same_body)

ImplExposureAllowed(dk, dv, ext_tv, if_v, ref_tv) ==
    IF MODE = "NEG_EXTEND_SKIP" /\ dk = "MEM_DECL" /\ dv \in {INTL, PROT} /\ ref_tv = PRIV THEN
        TRUE  (* Models CheckInternalTypeUse.cj:146 skipping non-public extend members *)
    ELSE IF MODE = "NEG_IFACE_PROTECTED_FP" /\ dk = "EXT_IFACE_MEM" THEN
        PUBL <= ref_tv  (* Models naive checker ignoring min(extendedType, iface) bound -> FP *)
    ELSE
        SpecExposureAllowed(dk, dv, ext_tv, if_v, ref_tv)

ImplOrphanAllowed(same_pkg, local_unimpl) ==
    SpecOrphanAllowed(same_pkg, local_unimpl)

ImplDupAllowed(dk) ==
    IF MODE = "NEG_SUBIFACE_FP" /\ dk = "SUB_IFACE_PAIR" THEN
        FALSE  (* Models TypeCheckExtend.cj:1236 `let _ = checkParent` FP *)
    ELSE
        SpecDupAllowed(dk)

(* --- Initial State & Transitions --- *)

Init ==
    /\ phase = "READY"
    /\ pkg_rel = "SAME_FILE"
    /\ decl_kind = "TOP_DECL"
    /\ decl_vis = PUBL
    /\ is_subclass = FALSE
    /\ same_decl_body = TRUE
    /\ ext_same_pkg = TRUE
    /\ iface_local_unimpl = TRUE
    /\ iface_vis = PUBL
    /\ ext_type_vis = PUBL
    /\ ref_type_vis = PUBL
    /\ dup_kind = "NONE"
    /\ spec_access_ok = TRUE
    /\ impl_access_ok = TRUE
    /\ spec_exposure_ok = TRUE
    /\ impl_exposure_ok = TRUE
    /\ spec_orphan_ok = TRUE
    /\ impl_orphan_ok = TRUE
    /\ spec_dup_ok = TRUE
    /\ impl_dup_ok = TRUE

StepAccess ==
    /\ phase = "READY"
    /\ \E dk \in {"TOP_DECL", "PKG_DECL", "MEM_DECL"},
          dv \in Levels,
          rel \in PkgRels,
          sub \in BOOLEAN,
          sb \in BOOLEAN :
        /\ (dk # "PKG_DECL" \/ dv # PRIV)
        /\ (rel = "EXT_MOD" => ~sb)
        /\ (dk # "MEM_DECL" => (~sub /\ ~sb))
        /\ pkg_rel' = rel
        /\ decl_kind' = dk
        /\ decl_vis' = dv
        /\ is_subclass' = sub
        /\ same_decl_body' = sb
        /\ spec_access_ok' = SpecAccessAllowed(dk, dv, rel, sub, sb)
        /\ impl_access_ok' = ImplAccessAllowed(dk, dv, rel, sub, sb)
        /\ phase' = "CHECK_ACCESS"
    /\ UNCHANGED <<ext_same_pkg, iface_local_unimpl, iface_vis, ext_type_vis,
                   ref_type_vis, dup_kind, spec_exposure_ok, impl_exposure_ok,
                   spec_orphan_ok, impl_orphan_ok, spec_dup_ok, impl_dup_ok>>

StepExposure ==
    /\ phase = "READY"
    /\ \E dk \in {"TOP_DECL", "MEM_DECL", "EXT_IFACE_MEM"},
          dv \in Levels,
          etv \in Levels,
          ifv \in Levels,
          rtv \in Levels :
        /\ (dk = "EXT_IFACE_MEM" => dv = PUBL)
        /\ (dk # "EXT_IFACE_MEM" => (etv = PUBL /\ ifv = PUBL))
        /\ decl_kind' = dk
        /\ decl_vis' = dv
        /\ ext_type_vis' = etv
        /\ iface_vis' = ifv
        /\ ref_type_vis' = rtv
        /\ spec_exposure_ok' = SpecExposureAllowed(dk, dv, etv, ifv, rtv)
        /\ impl_exposure_ok' = ImplExposureAllowed(dk, dv, etv, ifv, rtv)
        /\ phase' = "CHECK_EXPOSURE"
    /\ UNCHANGED <<pkg_rel, is_subclass, same_decl_body, ext_same_pkg,
                   iface_local_unimpl, dup_kind, spec_access_ok, impl_access_ok,
                   spec_orphan_ok, impl_orphan_ok, spec_dup_ok, impl_dup_ok>>

StepOrphan ==
    /\ phase = "READY"
    /\ \E sp \in BOOLEAN, lu \in BOOLEAN :
        /\ ext_same_pkg' = sp
        /\ iface_local_unimpl' = lu
        /\ spec_orphan_ok' = SpecOrphanAllowed(sp, lu)
        /\ impl_orphan_ok' = ImplOrphanAllowed(sp, lu)
        /\ phase' = "CHECK_ORPHAN"
    /\ UNCHANGED <<pkg_rel, decl_kind, decl_vis, is_subclass, same_decl_body,
                   iface_vis, ext_type_vis, ref_type_vis, dup_kind,
                   spec_access_ok, impl_access_ok, spec_exposure_ok,
                   impl_exposure_ok, spec_dup_ok, impl_dup_ok>>

StepDup ==
    /\ phase = "READY"
    /\ \E dpk \in DupKinds :
        /\ dup_kind' = dpk
        /\ spec_dup_ok' = SpecDupAllowed(dpk)
        /\ impl_dup_ok' = ImplDupAllowed(dpk)
        /\ phase' = "CHECK_DUP"
    /\ UNCHANGED <<pkg_rel, decl_kind, decl_vis, is_subclass, same_decl_body,
                   ext_same_pkg, iface_local_unimpl, iface_vis, ext_type_vis,
                   ref_type_vis, spec_access_ok, impl_access_ok,
                   spec_exposure_ok, impl_exposure_ok, spec_orphan_ok, impl_orphan_ok>>

(* Coupled end-to-end interface-extend pipeline: orphan + exposure + access + dup *)
StepCoupledExtend ==
    /\ phase = "READY"
    /\ \E sp \in BOOLEAN,
          lu \in BOOLEAN,
          etv \in {INTL, PROT, PUBL},
          ifv \in {INTL, PROT, PUBL},
          rtv \in {INTL, PROT, PUBL},
          dpk \in {"NONE", "SUB_IFACE_PAIR", "SPEC_OVERLAP"} :
        /\ decl_kind' = "EXT_IFACE_MEM"
        /\ decl_vis' = PUBL
        /\ ext_same_pkg' = sp
        /\ iface_local_unimpl' = lu
        /\ ext_type_vis' = etv
        /\ iface_vis' = ifv
        /\ ref_type_vis' = rtv
        /\ dup_kind' = dpk
        /\ spec_orphan_ok' = SpecOrphanAllowed(sp, lu)
        /\ impl_orphan_ok' = ImplOrphanAllowed(sp, lu)
        /\ spec_exposure_ok' = SpecExposureAllowed("EXT_IFACE_MEM", PUBL, etv, ifv, rtv)
        /\ impl_exposure_ok' = ImplExposureAllowed("EXT_IFACE_MEM", PUBL, etv, ifv, rtv)
        /\ spec_dup_ok' = SpecDupAllowed(dpk)
        /\ impl_dup_ok' = ImplDupAllowed(dpk)
        /\ phase' = "CHECK_COUPLED"
    /\ UNCHANGED <<pkg_rel, is_subclass, same_decl_body, spec_access_ok, impl_access_ok>>

StepFinish ==
    /\ phase \in {"CHECK_ACCESS", "CHECK_EXPOSURE", "CHECK_ORPHAN", "CHECK_DUP", "CHECK_COUPLED"}
    /\ phase' = "DONE"
    /\ UNCHANGED <<pkg_rel, decl_kind, decl_vis, is_subclass, same_decl_body,
                   ext_same_pkg, iface_local_unimpl, iface_vis, ext_type_vis,
                   ref_type_vis, dup_kind, spec_access_ok, impl_access_ok,
                   spec_exposure_ok, impl_exposure_ok, spec_orphan_ok,
                   impl_orphan_ok, spec_dup_ok, impl_dup_ok>>

StutterDone ==
    /\ phase = "DONE"
    /\ UNCHANGED vars

Next ==
    \/ StepAccess
    \/ StepExposure
    \/ StepOrphan
    \/ StepDup
    \/ StepCoupledExtend
    \/ StepFinish
    \/ StutterDone

Spec == Init /\ [][Next]_vars

(* --- Bidirectional Invariants (Soundness + Completeness) --- *)

TypeInvariant ==
    /\ phase \in Phases
    /\ pkg_rel \in PkgRels
    /\ decl_kind \in DeclKinds
    /\ decl_vis \in Levels
    /\ is_subclass \in BOOLEAN
    /\ same_decl_body \in BOOLEAN
    /\ ext_same_pkg \in BOOLEAN
    /\ iface_local_unimpl \in BOOLEAN
    /\ iface_vis \in Levels
    /\ ext_type_vis \in Levels
    /\ ref_type_vis \in Levels
    /\ dup_kind \in DupKinds

InvAccessSound == impl_access_ok => spec_access_ok
InvAccessComplete == spec_access_ok => impl_access_ok

InvTypeExposureSound == impl_exposure_ok => spec_exposure_ok
InvTypeExposureComplete == spec_exposure_ok => impl_exposure_ok

InvOrphanBidirectional == impl_orphan_ok <=> spec_orphan_ok

InvDupSound == impl_dup_ok => spec_dup_ok
InvDupComplete == spec_dup_ok => impl_dup_ok

=============================================================================
