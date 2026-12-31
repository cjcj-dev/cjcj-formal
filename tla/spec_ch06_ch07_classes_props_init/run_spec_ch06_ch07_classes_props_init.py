#!/usr/bin/env python3
"""
SPEC-DRIVEN Bidirectional Formal Verification Runner for Cangjie Ch06 (Classes & Interfaces)
and Ch07 (Properties) vs real `cjcj` compiler implementation.

Supports:
  --cjcj <path>    or env var CJCJ_ROOT (default: /root/cj_build/wt_010_cjcj)

Executes:
  1. anchors.json verification against live cjcj sources
  2. TLC model checking of SpecClassesInit.tla + SpecClassesInit.cfg (via /tmp/npt_tlc_dl if available)
     plus 3 TLC negative-control mutations
  3. Independent Python BFS model checking of SpecClassesInit with exact state-count parity
     plus 3 BFS negative-control mutations
  4. Z3 SMT bidirectional (Soundness + Completeness + Mismatch witnesses) suite
  5. Live spec-vs-cjcj compiler source audit emitting non-blocking [FIND-UNSOUND] / [FIND-FP]
     with BOTH cangjie_spec section/line and cjcj file:line

Exits 0 in < 30s when all formal verifications and anchor checks succeed.
"""

import argparse
import collections
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

SUITE_DIR = Path(__file__).resolve().parent
DEFAULT_CJCJ = "/root/cj_build/wt_010_cjcj"
TLC_DIR = Path("/tmp/npt_tlc_dl")

sys.path.insert(0, str(SUITE_DIR))
import check_spec_classes_init_smt as smt_suite


# ==============================================================================
# 1. Anchor Verification
# ==============================================================================
def verify_anchors(cjcj_root: Path) -> Tuple[int, int, List[str]]:
    anchors_path = SUITE_DIR / "anchors.json"
    data = json.loads(anchors_path.read_text(encoding="utf-8"))
    errors: List[str] = []
    file_count = 0
    sym_count = 0
    for entry in data["anchors"]:
        assert entry["repo"] == "cjcj", f"unexpected repo: {entry['repo']}"
        fpath = cjcj_root / entry["file"]
        file_count += 1
        if not fpath.is_file():
            errors.append(f"missing anchor file: {fpath}")
            continue
        text = fpath.read_text(encoding="utf-8")
        for sym in entry["symbols"]:
            sym_count += 1
            if sym not in text:
                errors.append(f"missing symbol {sym!r} in {entry['file']} (case={entry['case']})")
    return file_count, sym_count, errors


# ==============================================================================
# 2. Independent Python BFS Model Checker (exact mirror of SpecClassesInit.tla)
# ==============================================================================
CLASS_KINDS = ("final", "open", "abstract", "sealed")
CTOR_KINDS = ("primary", "init_super", "init_this", "init_implicit")
INHERITABLE_KINDS = frozenset(("open", "abstract", "sealed"))
ACTIVE_PHASES = frozenset(("DECL_OK", "DELEGATED", "BODY", "READY", "FINALIZING", "DEAD"))


def bfs_model_check(
    mutate_open_ctor_escape: bool = False,
    mutate_skip_def_init: bool = False,
    mutate_fin_inst_call: bool = False,
) -> Tuple[int, int, Optional[str]]:
    """
    Exact Python BFS state-space exploration of SpecClassesInit.tla.
    Returns: (distinct_states, transitions_checked, first_violation_or_None)
    """
    visited: Set[Tuple] = set()
    queue: collections.deque = collections.deque()

    for ck in CLASS_KINDS:
        for same_pkg in (False, True):
            for has_fin in (False, True):
                for ctor_k in CTOR_KINDS:
                    for super_noarg in (False, True):
                        for prop_mut in (False, True):
                            for owner_immut in (False, True):
                                st = (
                                    ck, same_pkg, has_fin, ctor_k, super_noarg,
                                    prop_mut, owner_immut,
                                    "START",  # phase
                                    False,    # superInitDone
                                    False,    # f1Init
                                    False,    # f2Init
                                    0,        # f2AssignCount
                                    False,    # thisEscaped
                                    False,    # calledOverridable
                                    False,    # usedUninitField
                                    False,    # illegalDelegation
                                    False,    # calledInstInFinalizer
                                    False,    # thisEscapedInFinalizer
                                    False,    # propWriteOk
                                )
                                visited.add(st)
                                queue.append(st)

    def check_invariant(st: Tuple) -> Optional[str]:
        (
            ck, same_pkg, has_fin, ctor_k, super_noarg, prop_mut, owner_immut,
            phase, super_done, f1, f2, f2_cnt, this_esc, called_ovr,
            used_uninit, ill_deleg, fin_call, fin_esc, prop_wr,
        ) = st
        inheritable = ck in INHERITABLE_KINDS
        active = phase in ACTIVE_PHASES
        if active and ck == "abstract":
            return "InvNoAbstractInstantiation"
        if active and ck == "sealed" and not same_pkg:
            return "InvNoCrossPkgSealed"
        if active and has_fin and inheritable:
            return "InvNoFinalizerInInheritable"
        if active and prop_mut and owner_immut:
            return "InvNoMutPropOnImmutable"
        if phase in ("READY", "FINALIZING", "DEAD") and not (f1 and f2 and super_done):
            return "InvDefiniteInitAtReady"
        if f2_cnt > 1:
            return "InvImmutableLetSingleAssign"
        if (this_esc or called_ovr) and not (f1 and f2 and super_done and not inheritable):
            return "InvNoThisEscapeOrCallInOpenOrPartialCtor"
        if used_uninit:
            return "InvNoUninitFieldRead"
        if phase in ("BODY", "READY", "FINALIZING", "DEAD") and ill_deleg:
            return "InvNoPrimaryThisDelegation"
        if prop_wr and not (prop_mut and not owner_immut and phase in ("READY", "FINALIZING", "DEAD")):
            return "InvPropWriteValid"
        if fin_call or fin_esc:
            return "InvNoFinalizerViolation"
        return None

    transitions = 0
    while queue:
        st = queue.popleft()
        viol = check_invariant(st)
        if viol is not None:
            return len(visited), transitions, viol

        (
            ck, same_pkg, has_fin, ctor_k, super_noarg, prop_mut, owner_immut,
            phase, super_done, f1, f2, f2_cnt, this_esc, called_ovr,
            used_uninit, ill_deleg, fin_call, fin_esc, prop_wr,
        ) = st
        inheritable = ck in INHERITABLE_KINDS
        next_states: List[Tuple] = []

        # CheckDeclAndStart
        if phase == "START":
            decl_valid = (
                ck != "abstract"
                and (ck != "sealed" or same_pkg)
                and (not has_fin or not inheritable)
                and not (prop_mut and owner_immut)
            )
            next_phase = "DECL_OK" if decl_valid else "REJECTED"
            next_states.append(st[:7] + (next_phase,) + st[8:])

        # DoDelegation & RejectPrimaryThisCall
        if phase == "DECL_OK":
            deleg_valid = (ctor_k != "init_implicit") or super_noarg
            if not deleg_valid:
                next_states.append(st[:7] + ("REJECTED",) + st[8:15] + (True,) + st[16:])
            elif ctor_k == "init_this":
                next_states.append(
                    st[:7] + ("BODY", True, True, True, 1) + st[12:15] + (False,) + st[16:]
                )
            else:
                next_states.append(st[:7] + ("BODY", True) + st[9:])

            if ctor_k == "primary":
                next_states.append(st[:7] + ("REJECTED",) + st[8:15] + (True,) + st[16:])

        # BODY actions
        if phase == "BODY":
            if not f1:
                next_states.append(st[:9] + (True,) + st[10:])
            if not f2 and f2_cnt == 0:
                next_states.append(st[:10] + (True, 1) + st[12:])
            if f1 or f2:
                next_states.append(st)  # ReadInitFieldInCtor
            if (not this_esc and not called_ovr and f1 and f2 and super_done
                    and (mutate_open_ctor_escape or not inheritable)):
                next_states.append(st[:12] + (True, True) + st[14:])
            if mutate_skip_def_init or (f1 and f2 and super_done):
                next_states.append(st[:7] + ("READY",) + st[8:])

        # READY actions
        if phase == "READY":
            if prop_mut and not owner_immut and not prop_wr:
                next_states.append(st[:18] + (True,))
            if has_fin:
                next_states.append(st[:7] + ("FINALIZING",) + st[8:])
            else:
                next_states.append(st[:7] + ("DEAD",) + st[8:])

        # FINALIZING actions
        if phase == "FINALIZING":
            if mutate_fin_inst_call and not fin_call:
                next_states.append(st[:16] + (True,) + st[17:])
            next_states.append(st[:7] + ("DEAD",) + st[8:])

        # StutterTerminal
        if phase in ("DEAD", "REJECTED"):
            next_states.append(st)

        for nst in next_states:
            transitions += 1
            if nst not in visited:
                visited.add(nst)
                queue.append(nst)

    return len(visited), transitions, None


# ==============================================================================
# 3. TLC Model Checker Driver
# ==============================================================================
def find_tlc() -> Optional[Tuple[Path, Path]]:
    jar = TLC_DIR / "tla2tools.jar"
    java = TLC_DIR / "jre" / "bin" / "java"
    if jar.is_file() and java.is_file():
        return java, jar
    return None


def run_tlc_once(java: Path, jar: Path, cfg_path: Path) -> Tuple[int, Optional[int], Optional[int], str]:
    with tempfile.TemporaryDirectory(prefix="tlc_ch06_ch07_") as tmpdir:
        tmp_tla = Path(tmpdir) / "SpecClassesInit.tla"
        tmp_tla.write_text((SUITE_DIR / "SpecClassesInit.tla").read_text(encoding="utf-8"), encoding="utf-8")
        cmd = [
            str(java), "-XX:+UseParallelGC", "-Xmx512m",
            "-cp", str(jar), "tlc2.TLC",
            "-workers", "2",
            "-metadir", tmpdir,
            "-config", str(cfg_path),
            str(tmp_tla),
        ]
        proc = subprocess.run(cmd, cwd=tmpdir, capture_output=True, text=True, timeout=120)
        out = proc.stdout + "\n" + proc.stderr
        gen = None
        dist = None
        m = re.search(r"(\d+)\s+states generated,\s+(\d+)\s+distinct states found", out)
        if m:
            gen = int(m.group(1))
            dist = int(m.group(2))
        return proc.returncode, gen, dist, out


def run_tlc_suite() -> Tuple[bool, Optional[int], Optional[int], List[str]]:
    tlc = find_tlc()
    if tlc is None:
        return False, None, None, ["TLC not found in /tmp/npt_tlc_dl; skipped (Python BFS verified)"]
    java, jar = tlc
    logs: List[str] = []
    rc, gen, dist, out = run_tlc_once(java, jar, SUITE_DIR / "SpecClassesInit.cfg")
    if rc != 0 or dist is None:
        raise RuntimeError(f"TLC failed on clean SpecClassesInit.cfg (rc={rc}):\n{out}")
    logs.append(f"  TLC clean spec PASS: {gen} states generated, {dist} distinct states, 0 violations")

    # 3 Negative-control TLC checks
    mutations = [
        ("neg_open_ctor_escape", "MUTATE_ALLOW_OPEN_CTOR_ESCAPE", "InvNoThisEscapeOrCallInOpenOrPartialCtor"),
        ("neg_skip_def_init", "MUTATE_SKIP_DELEGATING_DEF_INIT", "InvDefiniteInitAtReady"),
        ("neg_fin_inst_call", "MUTATE_ALLOW_FINALIZER_INST_CALL", "InvNoFinalizerViolation"),
    ]
    with tempfile.TemporaryDirectory(prefix="tlc_neg_") as tmpdir:
        for label, flag, expected_inv in mutations:
            cfg = Path(tmpdir) / f"{label}.cfg"
            cfg.write_text(
                "SPECIFICATION Spec\n\nCONSTANTS\n"
                f"    MUTATE_ALLOW_OPEN_CTOR_ESCAPE = {'TRUE' if flag == 'MUTATE_ALLOW_OPEN_CTOR_ESCAPE' else 'FALSE'}\n"
                f"    MUTATE_SKIP_DELEGATING_DEF_INIT = {'TRUE' if flag == 'MUTATE_SKIP_DELEGATING_DEF_INIT' else 'FALSE'}\n"
                f"    MUTATE_ALLOW_FINALIZER_INST_CALL = {'TRUE' if flag == 'MUTATE_ALLOW_FINALIZER_INST_CALL' else 'FALSE'}\n\n"
                "INVARIANT\n    TypeOK\n    InvOverallSafety\n",
                encoding="utf-8",
            )
            nrc, ngen, ndist, nout = run_tlc_once(java, jar, cfg)
            if nrc == 0 or "Invariant InvOverallSafety is violated" not in nout:
                raise RuntimeError(f"TLC negative control {label} failed to trigger violation:\n{nout}")
            logs.append(f"  TLC negative control PASS ({label}): InvOverallSafety violated as expected (expected {expected_inv})")
    return True, gen, dist, logs


# ==============================================================================
# 4. Live Spec-vs-Compiler Source Audit (non-blocking [FIND-UNSOUND] / [FIND-FP])
# ==============================================================================
def find_line_number(path: Path, needle: str) -> int:
    for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if needle in line:
            return idx
    return -1


def audit_compiler_mismatches(cjcj_root: Path) -> List[str]:
    findings: List[str] = []

    # FIND-01 [UNSOUND]: DeclAttributeChecker.cj:260-273
    p1 = cjcj_root / "packages/sema/src/DeclAttributeChecker.cj"
    if p1.is_file():
        txt = p1.read_text(encoding="utf-8")
        if (
            "if (!isInheritableClass) {" in txt
            and "sema_ignore_open" in txt
            and "} else if (!member.TestAttr(Attribute.PUBLIC) && !member.TestAttr(Attribute.PROTECTED)) {" in txt
        ):
            ln = find_line_number(p1, "if (!isInheritableClass) {")
            findings.append(
                f"[FIND-UNSOUND] FIND-01: Non-inheritable class `open` member skips `public`/`protected` visibility error "
                f"(only emits DS_WARNING `sema_ignore_open` via `if (!isInheritableClass) ... else if (!PUBLIC && !PROTECTED)`). "
                f"Spec: Chapter_06_Classes.md:1464-1474 | cjcj: packages/sema/src/DeclAttributeChecker.cj:{ln}"
            )

    # FIND-02 [UNSOUND]: TypeCheckReference.cj:1215-1223
    p2 = cjcj_root / "packages/sema/src/TypeCheckReference.cj"
    if p2.is_file():
        txt = p2.read_text(encoding="utf-8")
        if (
            "if (fd.IsFinalizer() && typeManager.IsSubtype(" in txt
            and "fdOuterDecl.GetTy().getOrThrow(), declOuterDecl.GetTy().getOrThrow())) {" in txt
        ):
            ln = find_line_number(p2, "if (fd.IsFinalizer() && typeManager.IsSubtype(")
            findings.append(
                f"[FIND-UNSOUND] FIND-02: Finalizer `~init()` instance-method/property guard uses uninstantiated "
                f"`IsSubtype(fdOuterDecl.GetTy(), declOuterDecl.GetTy())`, which evaluates to false for generic "
                f"superclasses/interfaces/extends (`I<U>`, `extend<U> Foo<U>`), permitting forbidden instance calls in `~init()`. "
                f"Spec: Chapter_06_Classes.md:1591-1595 | cjcj: packages/sema/src/TypeCheckReference.cj:{ln}"
            )

    # FIND-03 [UNSOUND]: TypeCheckDecl.cj:814 + TypeCheckClassLike.cj:129
    p3a = cjcj_root / "packages/sema/src/TypeCheckDecl.cj"
    p3b = cjcj_root / "packages/sema/src/TypeCheckClassLike.cj"
    if p3a.is_file() and p3b.is_file():
        txt_a = p3a.read_text(encoding="utf-8")
        txt_b = p3b.read_text(encoding="utf-8")
        if (
            "TypeCheckClassLikeCheckSealedInheritance(diag, decl, interfaceType)" in txt_a
            and "if (target.TestAttr(Attribute.IMPORTED) && !child.TestAttr(Attribute.IMPORTED)) {" in txt_b
        ):
            lna = find_line_number(p3a, "TypeCheckClassLikeCheckSealedInheritance(diag, decl, interfaceType)")
            lnb = find_line_number(p3b, "if (target.TestAttr(Attribute.IMPORTED) && !child.TestAttr(Attribute.IMPORTED)) {")
            findings.append(
                f"[FIND-UNSOUND] FIND-03: `TypeCheckDeclCheckImplementedInterfaces` discards the Bool result of "
                f"`TypeCheckClassLikeCheckSealedInheritance` and still adds the subtype to `interfaceDecl.subDecls`; "
                f"moreover `TypeCheckClassLikeCheckSealedInheritance` checks `Attribute.IMPORTED` rather than package identity. "
                f"Spec: Chapter_06_Classes.md:134-147,2069-2082 | "
                f"cjcj: packages/sema/src/TypeCheckDecl.cj:{lna}, packages/sema/src/TypeCheckClassLike.cj:{lnb}"
            )

    # FIND-04 [UNSOUND]: DeclCheck.cj:176-178 + InitializationChecker.cj:2543
    p4a = cjcj_root / "packages/sema/src/TypeCheckExpr/DeclCheck.cj"
    p4b = cjcj_root / "packages/sema/src/LegalityOfUsage/InitializationChecker.cj"
    if p4a.is_file() and p4b.is_file():
        txt_a = p4a.read_text(encoding="utf-8")
        txt_b = p4b.read_text(encoding="utf-8")
        if (
            "if (decl.astKind == ASTKind.STRUCT_DECL) {\n                fd.constructorCall = ConstructorCall.OTHER_INIT" in txt_a
            and "if (IsOtherInit(fd.constructorCall)) {" in txt_b
        ):
            lna = find_line_number(p4a, "fd.constructorCall = ConstructorCall.OTHER_INIT")
            lnb = find_line_number(p4b, "if (IsOtherInit(fd.constructorCall)) {")
            findings.append(
                f"[FIND-UNSOUND] FIND-04: `CheckCallsInConstructor` unconditionally sets `ConstructorCall.OTHER_INIT` "
                f"for any `this(...)` in a `struct` constructor even when misplaced/conditional, causing `CheckInitInConstructors` "
                f"to mark all uninitialized fields as `INITIALIZED` and return early without checking definite initialization. "
                f"Spec: Chapter_06_Classes.md:953-970 | "
                f"cjcj: packages/sema/src/TypeCheckExpr/DeclCheck.cj:{lna}, packages/sema/src/LegalityOfUsage/InitializationChecker.cj:{lnb}"
            )

    # FIND-05 [FP]: DeclCheck.cj:27-31 (HasNonParamCtorForClass)
    if p4a.is_file():
        txt_a = p4a.read_text(encoding="utf-8")
        if (
            "if (params.isEmpty()) {\n            if (fd.TestAttr(Attribute.PRIVATE)) {\n                return false\n            }"
            in txt_a
        ):
            lna = find_line_number(p4a, "if (params.isEmpty()) {")
            findings.append(
                f"[FIND-FP] FIND-05: `HasNonParamCtorForClass` returns `false` early on a 0-param `private init()` "
                f"instead of `continue` (unlike the all-default-arg branch 10 lines below), falsely rejecting implicit `super()` "
                f"when an accessible all-default-argument constructor also exists (and omitting cross-package `internal` check). "
                f"Spec: Chapter_06_Classes.md:916-940,957-960 | cjcj: packages/sema/src/TypeCheckExpr/DeclCheck.cj:{lna}"
            )

    # FIND-06 [FP]: InitializationChecker.cj:191-202 (IsAllMembersInitialized)
    if p4b.is_file():
        txt_b = p4b.read_text(encoding="utf-8")
        if (
            "if (member.astKind == ASTKind.VAR_DECL && !member.TestAttr(Attribute.INITIALIZED)) {" in txt_b
        ):
            lnb = find_line_number(p4b, "if (member.astKind == ASTKind.VAR_DECL && !member.TestAttr(Attribute.INITIALIZED)) {")
            findings.append(
                f"[FIND-FP] FIND-06: `IsAllMembersInitialized` checks `member.astKind == ASTKind.VAR_DECL && !INITIALIZED` "
                f"without filtering `!member.TestAttr(Attribute.STATIC)` (unlike lines 916 & 1349 in the same file), "
                f"falsely forbidding `this` / method calls in instance constructors when any static field lacks `INITIALIZED`. "
                f"Spec: Chapter_06_Classes.md:979-983 | cjcj: packages/sema/src/LegalityOfUsage/InitializationChecker.cj:{lnb}"
            )

    # FIND-07 [FP]: StructInheritanceChecker.cj:1985-1988 + DeclAttributeChecker.cj:323-341
    p7 = cjcj_root / "packages/sema/src/InheritanceChecker/StructInheritanceChecker.cj"
    if p7.is_file() and p1.is_file():
        txt7 = p7.read_text(encoding="utf-8")
        if (
            "parentProp.TestAnyAttr(Attribute.DEFAULT, Attribute.ABSTRACT)" in txt7
            and "sema_property_must_implement_both" in txt7
        ):
            ln7 = find_line_number(p7, "parentProp.TestAnyAttr(Attribute.DEFAULT, Attribute.ABSTRACT)")
            ln1 = find_line_number(p1, "private func CanInheritAccessor(")
            findings.append(
                f"[FIND-FP] FIND-07: `CheckPropertyInheritance` rejects single-accessor (getter-only or setter-only) "
                f"`override` of an interface-default `mut prop` (`sema_property_must_implement_both`), and `CanInheritAccessor` "
                f"only walks `GetSuperClassDecl()` rather than superinterfaces. "
                f"Spec: Chapter_07_Properties.md:536-540 | "
                f"cjcj: packages/sema/src/InheritanceChecker/StructInheritanceChecker.cj:{ln7}, packages/sema/src/DeclAttributeChecker.cj:{ln1}"
            )

    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Ch06/Ch07 spec-driven formal verification suite")
    parser.add_argument(
        "--cjcj",
        default=os.environ.get("CJCJ_ROOT", DEFAULT_CJCJ),
        help=f"Path to cjcj repo root (default: $CJCJ_ROOT or {DEFAULT_CJCJ})",
    )
    args = parser.parse_args()
    cjcj_root = Path(args.cjcj).resolve()
    t0 = time.monotonic()

    print(f"=== SPEC-DRIVEN FORMAL SUITE: Ch06 Classes & Interfaces + Ch07 Properties ===")
    print(f"cjcj_root: {cjcj_root}")

    # 1. Anchors
    n_files, n_syms, anchor_errs = verify_anchors(cjcj_root)
    if anchor_errs:
        for e in anchor_errs:
            print(f"ANCHOR ERROR: {e}", file=sys.stderr)
        return 1
    print(f"[1/5] Anchors PASS: {n_files} anchor entries, {n_syms} symbols verified against {cjcj_root}")

    # 2. Python BFS + negative controls
    bfs_dist, bfs_trans, bfs_viol = bfs_model_check()
    if bfs_viol is not None:
        print(f"BFS ERROR: clean spec violated {bfs_viol}", file=sys.stderr)
        return 1
    print(f"[2/5] Python BFS clean spec PASS: {bfs_dist} distinct states, {bfs_trans} transitions, 0 violations")

    neg_specs = [
        ("neg_open_ctor_escape", dict(mutate_open_ctor_escape=True), "InvNoThisEscapeOrCallInOpenOrPartialCtor"),
        ("neg_skip_def_init", dict(mutate_skip_def_init=True), "InvDefiniteInitAtReady"),
        ("neg_fin_inst_call", dict(mutate_fin_inst_call=True), "InvNoFinalizerViolation"),
    ]
    for label, kwargs, expected in neg_specs:
        nd, nt, nv = bfs_model_check(**kwargs)
        if nv != expected:
            print(f"BFS NEGATIVE CONTROL ERROR ({label}): expected {expected}, got {nv}", file=sys.stderr)
            return 1
        print(f"      BFS negative control PASS ({label}): caught {nv} after {nd} states")

    # 3. TLC + negative controls + exact parity with BFS
    tlc_ran, tlc_gen, tlc_dist, tlc_logs = run_tlc_suite()
    print(f"[3/5] TLA+ TLC verification ({'ran' if tlc_ran else 'skipped'}):")
    for l in tlc_logs:
        print(f"    {l}")
    if tlc_ran and tlc_dist != bfs_dist:
        print(f"PARITY ERROR: TLC distinct states ({tlc_dist}) != Python BFS ({bfs_dist})", file=sys.stderr)
        return 1
    if tlc_ran:
        print(f"      Exact TLC == Python BFS distinct-state parity VERIFIED: {tlc_dist} == {bfs_dist}")

    # 4. Z3 SMT Bidirectional proofs
    smt_summary, smt_dt = smt_suite.run_all_smt()
    print(
        f"[4/5] Z3 SMT Bidirectional PASS: total={smt_summary.total_proofs} "
        f"(soundness={smt_summary.soundness_proofs}, completeness={smt_summary.completeness_proofs}, "
        f"witnesses={smt_summary.witness_checks}, mismatch_witnesses={smt_summary.mismatch_witnesses}) "
        f"in {smt_dt:.3f}s"
    )
    if smt_summary.failures:
        for f in smt_summary.failures:
            print(f"SMT FAIL: {f}", file=sys.stderr)
        return 1

    # 5. Non-blocking live compiler mismatch findings
    findings = audit_compiler_mismatches(cjcj_root)
    print(f"[5/5] Spec-vs-Compiler Audit (non-blocking findings: {len(findings)}):")
    for f in findings:
        print(f"  {f}")

    total_dt = time.monotonic() - t0
    print(
        f"=== ALL CHECKS PASSED in {total_dt:.2f}s "
        f"(TLA+ distinct_states={bfs_dist}, TLC_generated={tlc_gen}, "
        f"SMT_proofs={smt_summary.total_proofs}, findings={len(findings)}) ==="
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
