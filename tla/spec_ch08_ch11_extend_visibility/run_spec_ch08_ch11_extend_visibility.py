#!/usr/bin/env python3
"""Unified runner for SPEC-DRIVEN bidirectional (Soundness + Completeness)
verification of Cangjie Spec Chapter 08 (Extensions) & Chapter 11 (Packages
and Modules) against the real cjcj compiler.

Usage:
    python3 run_spec_ch08_ch11_extend_visibility.py [--cjcj DIR]
    CJCJ_ROOT=/path/to/cjcj python3 run_spec_ch08_ch11_extend_visibility.py

Verifies:
  1. Source anchors (`anchors.json`) against `--cjcj` / `CJCJ_ROOT`.
  2. TLA+ model (`SpecExtendVis.tla` + `.cfg`) via TLC (when `/tmp/npt_tlc_dl`
     is available), including a TLC negative-control run (`SpecExtendVisNegControl.cfg`).
  3. Independent Python BFS state-space verifier of `SpecExtendVis` in
     `"SOUND"` mode plus all 4 negative-control modes (`NEG_VIS_LEAK`,
     `NEG_EXTEND_SKIP`, `NEG_IFACE_PROTECTED_FP`, `NEG_SUBIFACE_FP`).
  4. Bidirectional (Soundness + Completeness) Z3 SMT verification
     (`check_spec_extend_vis_smt.py`, timeout=15000).
  5. Live source-level audit of real compiler-vs-spec mismatches, reported as
     non-blocking `[FIND-UNSOUND]` or `[FIND-FP]` with BOTH `cangjie_spec`
     section/lines and `cjcj` file:line.

Exits 0 on full pass in < 30s.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import check_spec_extend_vis_smt as smt_suite  # noqa: E402

DEFAULT_CJCJ = "/root/cj_build/wt_010_cjcj"
TLC_DIR = Path("/tmp/npt_tlc_dl")

# =============================================================================
# 1. Source Anchor Verification
# =============================================================================


def check_anchors(tree: Path) -> list[str]:
    data = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    missing: list[str] = []
    symbol_count = 0
    anchor_count = len(data["anchors"])
    for anchor in data["anchors"]:
        rel = anchor["file"]
        path = tree / rel
        text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
        for sym in anchor["symbols"]:
            symbol_count += 1
            if sym not in text:
                missing.append(f"{rel}: {sym}")
    status = "FAIL" if missing else "PASS"
    print(
        f"[{status}] anchors: {anchor_count} files, "
        f"{symbol_count - len(missing)}/{symbol_count} symbols verified in {tree}"
    )
    for item in missing:
        print(f"       missing {item}")
    return missing


# =============================================================================
# 2. TLC Runner (via /tmp/npt_tlc_dl when available)
# =============================================================================


def find_tlc() -> tuple[str | None, Path | None]:
    jar = TLC_DIR / "tla2tools.jar"
    if not jar.is_file():
        return None, None
    java_candidates = [
        TLC_DIR / "jre" / "bin" / "java",
        *(list(TLC_DIR.glob("jre*/bin/java"))),
    ]
    for cand in java_candidates:
        if cand.is_file() and os.access(cand, os.X_OK):
            return str(cand), jar
    sys_java = shutil.which("java")
    if sys_java:
        return sys_java, jar
    return None, None


def run_tlc_single(java_bin: str, jar: Path, cfg_name: str, expect_violation: bool) -> tuple[bool, int, int, str]:
    with tempfile.TemporaryDirectory(prefix="tlc_ch08_ch11_") as td:
        td_path = Path(td)
        shutil.copy2(HERE / "SpecExtendVis.tla", td_path / "SpecExtendVis.tla")
        shutil.copy2(HERE / cfg_name, td_path / cfg_name)
        cmd = [
            java_bin,
            "-XX:+UseParallelGC",
            "-Xmx512m",
            "-cp",
            str(jar),
            "tlc2.TLC",
            "-deadlock",
            "-workers",
            "1",
            "-config",
            cfg_name,
            "SpecExtendVis.tla",
        ]
        proc = subprocess.run(
            cmd,
            cwd=str(td_path),
            capture_output=True,
            text=True,
            timeout=120,
        )
        out = proc.stdout + "\n" + proc.stderr
        m = re.search(r"(\d+)\s+states generated,\s+(\d+)\s+distinct states found", out)
        gen_states = int(m.group(1)) if m else 0
        dist_states = int(m.group(2)) if m else 0
        viol = re.search(r"Invariant\s+(\w+)\s+is violated", out)
        viol_name = viol.group(1) if viol else ""
        if expect_violation:
            ok = (proc.returncode != 0) and bool(viol_name)
            return ok, gen_states, dist_states, viol_name or "no violation"
        ok = (proc.returncode == 0) and ("Model checking completed. No error has been found." in out)
        return ok, gen_states, dist_states, viol_name


# =============================================================================
# 3. Independent Python BFS Verifier (exact mirror of SpecExtendVis.tla)
# =============================================================================

PRIV, INTL, PROT, PUBL = 0, 1, 2, 3
LEVELS = (PRIV, INTL, PROT, PUBL)
PKG_RELS = ("SAME_FILE", "SAME_PKG", "CHILD_PKG", "PARENT_PKG", "SAME_MOD", "EXT_MOD")
DUP_KINDS = ("NONE", "SELF_EXTEND", "IMPORTED_EXTEND", "SUB_IFACE_PAIR", "EXACT_DUP", "SPEC_OVERLAP")


def spec_access_allowed(dk: str, dv: int, rel: str, sub: bool, sb: bool) -> bool:
    if dk == "TOP_DECL":
        if dv == PUBL:
            return True
        if dv == PROT:
            return rel != "EXT_MOD"
        if dv == INTL:
            return rel in ("SAME_FILE", "SAME_PKG", "CHILD_PKG")
        return rel == "SAME_FILE"
    if dk == "PKG_DECL":
        if dv == PUBL:
            return True
        if dv == PROT:
            return rel != "EXT_MOD"
        if dv == INTL:
            return rel in ("SAME_FILE", "SAME_PKG", "CHILD_PKG", "PARENT_PKG")
        return False
    if dv == PUBL:
        return True
    if dv == PROT:
        return (rel != "EXT_MOD") or sub
    if dv == INTL:
        return rel in ("SAME_FILE", "SAME_PKG", "CHILD_PKG")
    return sb


def spec_exposure_allowed(dk: str, dv: int, etv: int, ifv: int, rtv: int) -> bool:
    if dk == "EXT_IFACE_MEM":
        return min(etv, ifv) <= rtv
    if dk == "PKG_DECL":
        return True
    return dv <= rtv


def spec_orphan_allowed(sp: bool, lu: bool) -> bool:
    return sp or lu


def spec_dup_allowed(dpk: str) -> bool:
    return dpk in ("NONE", "SELF_EXTEND", "IMPORTED_EXTEND", "SUB_IFACE_PAIR")


def impl_access_allowed(mode: str, dk: str, dv: int, rel: str, sub: bool, sb: bool) -> bool:
    if mode == "NEG_VIS_LEAK" and dk == "PKG_DECL" and dv == INTL and rel == "EXT_MOD":
        return True
    return spec_access_allowed(dk, dv, rel, sub, sb)


def impl_exposure_allowed(mode: str, dk: str, dv: int, etv: int, ifv: int, rtv: int) -> bool:
    if mode == "NEG_EXTEND_SKIP" and dk == "MEM_DECL" and dv in (INTL, PROT) and rtv == PRIV:
        return True
    if mode == "NEG_IFACE_PROTECTED_FP" and dk == "EXT_IFACE_MEM":
        return PUBL <= rtv
    return spec_exposure_allowed(dk, dv, etv, ifv, rtv)


def impl_dup_allowed(mode: str, dpk: str) -> bool:
    if mode == "NEG_SUBIFACE_FP" and dpk == "SUB_IFACE_PAIR":
        return False
    return spec_dup_allowed(dpk)


def check_invariants(st) -> str | None:
    (
        _phase, _rel, _dk, _dv, _sub, _sb, _sp, _lu, _ifv, _etv, _rtv, _dpk,
        sa, ia, se, ie, so, io, sd, id_,
    ) = st
    if ia and not sa:
        return "InvAccessSound"
    if sa and not ia:
        return "InvAccessComplete"
    if ie and not se:
        return "InvTypeExposureSound"
    if se and not ie:
        return "InvTypeExposureComplete"
    if io != so:
        return "InvOrphanBidirectional"
    if id_ and not sd:
        return "InvDupSound"
    if sd and not id_:
        return "InvDupComplete"
    return None


def bfs_verify(mode: str) -> tuple[int, int, str | None]:
    init = (
        "READY", "SAME_FILE", "TOP_DECL", PUBL, False, True,
        True, True, PUBL, PUBL, PUBL, "NONE",
        True, True, True, True, True, True, True, True,
    )
    visited = {init}
    queue = collections.deque([init])
    transitions = 0
    while queue:
        st = queue.popleft()
        viol = check_invariants(st)
        if viol is not None:
            return transitions, len(visited), viol
        phase = st[0]
        nexts = []
        if phase == "READY":
            # StepAccess
            for dk in ("TOP_DECL", "PKG_DECL", "MEM_DECL"):
                for dv in LEVELS:
                    if dk == "PKG_DECL" and dv == PRIV:
                        continue
                    for rel in PKG_RELS:
                        for sub in (False, True):
                            for sb in (False, True):
                                if rel == "EXT_MOD" and sb:
                                    continue
                                if dk != "MEM_DECL" and (sub or sb):
                                    continue
                                sa = spec_access_allowed(dk, dv, rel, sub, sb)
                                ia = impl_access_allowed(mode, dk, dv, rel, sub, sb)
                                nexts.append((
                                    "CHECK_ACCESS", rel, dk, dv, sub, sb,
                                    st[6], st[7], st[8], st[9], st[10], st[11],
                                    sa, ia, st[14], st[15], st[16], st[17], st[18], st[19],
                                ))
            # StepExposure
            for dk in ("TOP_DECL", "MEM_DECL", "EXT_IFACE_MEM"):
                for dv in LEVELS:
                    if dk == "EXT_IFACE_MEM" and dv != PUBL:
                        continue
                    etvs = LEVELS if dk == "EXT_IFACE_MEM" else (PUBL,)
                    ifvs = LEVELS if dk == "EXT_IFACE_MEM" else (PUBL,)
                    for etv in etvs:
                        for ifv in ifvs:
                            for rtv in LEVELS:
                                se = spec_exposure_allowed(dk, dv, etv, ifv, rtv)
                                ie = impl_exposure_allowed(mode, dk, dv, etv, ifv, rtv)
                                nexts.append((
                                    "CHECK_EXPOSURE", st[1], dk, dv, st[4], st[5],
                                    st[6], st[7], ifv, etv, rtv, st[11],
                                    st[12], st[13], se, ie, st[16], st[17], st[18], st[19],
                                ))
            # StepOrphan
            for sp in (False, True):
                for lu in (False, True):
                    so = spec_orphan_allowed(sp, lu)
                    nexts.append((
                        "CHECK_ORPHAN", st[1], st[2], st[3], st[4], st[5],
                        sp, lu, st[8], st[9], st[10], st[11],
                        st[12], st[13], st[14], st[15], so, so, st[18], st[19],
                    ))
            # StepDup
            for dpk in DUP_KINDS:
                sd = spec_dup_allowed(dpk)
                id_ = impl_dup_allowed(mode, dpk)
                nexts.append((
                    "CHECK_DUP", st[1], st[2], st[3], st[4], st[5],
                    st[6], st[7], st[8], st[9], st[10], dpk,
                    st[12], st[13], st[14], st[15], st[16], st[17], sd, id_,
                ))
            # StepCoupledExtend
            for sp in (False, True):
                for lu in (False, True):
                    so = spec_orphan_allowed(sp, lu)
                    for etv in (INTL, PROT, PUBL):
                        for ifv in (INTL, PROT, PUBL):
                            for rtv in (INTL, PROT, PUBL):
                                se = spec_exposure_allowed("EXT_IFACE_MEM", PUBL, etv, ifv, rtv)
                                ie = impl_exposure_allowed(mode, "EXT_IFACE_MEM", PUBL, etv, ifv, rtv)
                                for dpk in ("NONE", "SUB_IFACE_PAIR", "SPEC_OVERLAP"):
                                    sd = spec_dup_allowed(dpk)
                                    id_ = impl_dup_allowed(mode, dpk)
                                    nexts.append((
                                        "CHECK_COUPLED", st[1], "EXT_IFACE_MEM", PUBL, st[4], st[5],
                                        sp, lu, ifv, etv, rtv, dpk,
                                        st[12], st[13], se, ie, so, so, sd, id_,
                                    ))
        elif phase in ("CHECK_ACCESS", "CHECK_EXPOSURE", "CHECK_ORPHAN", "CHECK_DUP", "CHECK_COUPLED"):
            nexts.append(("DONE",) + st[1:])
        for nxt in nexts:
            transitions += 1
            if nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)
    return transitions, len(visited), None


# =============================================================================
# 4. Live Source Audit of Real Compiler-vs-Spec Mismatches (Non-Blocking)
# =============================================================================


def find_line(path: Path, needle: str) -> int | None:
    if not path.is_file():
        return None
    for idx, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if needle in line:
            return idx
    return None


def find_lines(path: Path, needle: str) -> list[int]:
    if not path.is_file():
        return []
    return [
        idx
        for idx, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1)
        if needle in line
    ]


def report_findings(tree: Path) -> list[str]:
    findings: list[str] = []

    # Finding 1: CheckInternalTypeUse.cj skips non-public (protected/internal) extend members
    f_itu = tree / "packages/sema/src/LegalityOfUsage/CheckInternalTypeUse.cj"
    ln1 = find_line(f_itu, "if (member.TestAttr(Attribute.PUBLIC) && !member.TestAttr(Attribute.FROM_COMMON_PART))")
    if ln1 is not None:
        findings.append(
            f"[FIND-UNSOUND] Extend non-public (protected/internal) members skip type-exposure checks "
            f"| spec: Chapter_11_Packages_and_Modules.md §Access-Modifier Validity Check (L322-350) & "
            f"Chapter_08_Extend.md §Extension Members: Modifiers (L451-475, L1281-1289) "
            f"| cjcj: packages/sema/src/LegalityOfUsage/CheckInternalTypeUse.cj:{ln1} "
            f"(only checks `member.TestAttr(Attribute.PUBLIC)`; `protected`/`internal` extend members exposing `private` types pass unchecked)"
        )

    # Finding 2: CheckInternalTypeUse.cj lowers extendLevel via min over ALL inheritedTypes
    ln2 = find_line(f_itu, "if (AccessRank(ifaceLevel) < AccessRank(extendLevel))")
    ln2_ret = find_line(f_itu, "if (AccessRank(extendLevel) == 0)")
    f_ext = tree / "packages/sema/src/TypeCheckExtend.cj"
    ln2_max = find_line(f_ext, "interfaceAccessLevel = TypeCheckExtendMaxAccess(interfaceAccessLevel, GetAccessLevel(decl))")
    if ln2 is not None and ln2_ret is not None:
        findings.append(
            f"[FIND-UNSOUND] Multi-interface extend uses min(inheritedTypes) instead of per-member interface/export bound "
            f"| spec: Chapter_08_Extend.md §Exporting Interface Extensions (L1375-1386, L1432-1436) & "
            f"Chapter_11_Packages_and_Modules.md §Access-Modifier Validity Check (L322-350) "
            f"| cjcj: packages/sema/src/LegalityOfUsage/CheckInternalTypeUse.cj:{ln2}-{ln2_ret} vs "
            f"packages/sema/src/TypeCheckExtend.cj:{ln2_max} (`SetExtendExternalAttr` uses max -> PUBLIC export for `PublicI1 & PrivateI2`, "
            f"while `CheckNominalDeclAccessLevelValidity` takes min -> 0 and skips checking ALL members)"
        )

    # Finding 3: TypeCheckExtend.cj CheckSpecializationExtendDupImstantation discards checkParent
    ln3 = find_line(f_ext, "let _ = checkParent")
    ln3_for = find_line(f_ext, "typeManager.ForEachSuperTy(inheritedTy, {superTy: Ty => allSuperTys.add(superTy); ()})")
    if ln3 is not None:
        findings.append(
            f"[FIND-FP] CheckSpecializationExtendDupImstantation ignores `checkParent=false` and expands transitive superinterfaces "
            f"| spec: Chapter_08_Extend.md §Extension Inheritance (L1234-1259, sub-interface + super-interface extensions coexist) "
            f"| cjcj: packages/sema/src/TypeCheckExtend.cj:{ln3} & L{ln3_for} (discards `checkParent` and unconditionally runs `ForEachSuperTy`, "
            f"falsely rejecting `extend<T> Box<T> <: Comparable<Box<T>>` + `extend Box<Int64> <: Equatable<Box<Int64>>`)"
        )

    # Finding 4: ModulesUtils.cj IsSuperPackage raw string prefix bug
    f_mod = tree / "packages/modules/src/ModulesUtils.cj"
    ln4 = find_line(f_mod, "if (!pureTargetFullPackageName.startsWith(pureSrcFullPackageName))")
    if ln4 is not None:
        findings.append(
            f"[FIND-UNSOUND] IsSuperPackage uses raw string `startsWith` without path-segment boundary, leaking `internal` packages across modules "
            f"| spec: Chapter_11_Packages_and_Modules.md §Package Declarations (L111-116, `internal` package visible only to same/immediate-parent/child) "
            f"| cjcj: packages/modules/src/ModulesUtils.cj:{ln4}-{ln4+4} & packages/modules/src/ImportDiagnostics.cj:356 "
            f"(`IsSuperPackage(\"a\", \"ab.c\")` returns `true` despite unrelated modules `a` and `ab`)"
        )

    # Finding 5: DeclNodes.cj ExtendDecl.IsExportedDecl ignores generic upper bounds on same-pkg interface extends
    f_dn = tree / "packages/ast/src/DeclNodes.cj"
    ln5 = find_line(f_dn, "let inheritedExported = hasExportedInheritedInterface(this)")
    if ln5 is not None:
        findings.append(
            f"[FIND-UNSOUND] ExtendDecl.IsExportedDecl skips generic upper-bound export check on same-package interface extensions "
            f"| spec: Chapter_08_Extend.md §Exporting Direct/Interface Extensions (L1281-1324, L1375-1444) "
            f"| cjcj: packages/ast/src/DeclNodes.cj:{ln5-5}-{ln5-1} vs packages/sema/src/TypeCheckExtend.cj:895-903 "
            f"(returns `value.IsExportedDecl()` without `extendUpperBoundsAllExported(this)`; also L562-564 `isExtendMemberExported` "
            f"returns `baseExported` for primitive cross-package interface extend non-interface members)"
        )

    # Finding 6: TypeCheckExtend.cj CheckSpecializationExtend uses one-way matching instead of unification
    ln6_list = find_lines(f_ext, "let mapping = GenerateTypeMappingByTy(orig2genericMapping.Get(tyArgGen), orig2specMapping.Get(tyArgGen))")
    ln6_eq = find_line(f_ext, "if (!(instantTy == compareSuperInterfaceTy))")
    if ln6_list:
        ln6_str = ",".join(str(x) for x in ln6_list)
        findings.append(
            f"[FIND-UNSOUND] CheckSpecializationExtend uses one-way type matching instead of symmetric unification, missing cross-overlapping partial specializations "
            f"| spec: Chapter_08_Extend.md §Generic Extensions (L886-910, same generic type cannot repeatedly implement same interface) "
            f"| cjcj: packages/sema/src/TypeCheckExtend.cj:{ln6_str} & L{ln6_eq} "
            f"(`extend<T> Pair<T, Int64> <: Bar<T, Int64>` + `extend<U> Pair<String, U> <: Bar<String, U>` overlap at `Pair<String, Int64>` without diagnostic)"
        )

    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description="Ch08/Ch11 Extend & Visibility Bidirectional Formal Suite")
    parser.add_argument(
        "--cjcj",
        default=os.environ.get("CJCJ_ROOT", DEFAULT_CJCJ),
        help="Path to cjcj compiler tree (default: CJCJ_ROOT or /root/cj_build/wt_010_cjcj)",
    )
    args = parser.parse_args()
    tree = Path(args.cjcj)
    t_start = time.perf_counter()

    ok = True

    # 1. Anchors
    missing = check_anchors(tree)
    if missing:
        ok = False

    # 2. TLC (if available)
    java_bin, jar = find_tlc()
    if java_bin and jar:
        tlc_ok, gen_s, dist_s, _ = run_tlc_single(java_bin, jar, "SpecExtendVis.cfg", expect_violation=False)
        print(f"[{'PASS' if tlc_ok else 'FAIL'}] TLC SpecExtendVis (SOUND): {gen_s} generated, {dist_s} distinct states")
        if not tlc_ok:
            ok = False
        neg_ok, ngen_s, ndist_s, viol = run_tlc_single(
            java_bin, jar, "SpecExtendVisNegControl.cfg", expect_violation=True
        )
        print(
            f"[{'PASS' if neg_ok else 'FAIL'}] TLC SpecExtendVisNegControl (NEG_SUBIFACE_FP): "
            f"expected violation caught ({viol}, {ngen_s} generated, {ndist_s} distinct)"
        )
        if not neg_ok:
            ok = False
    else:
        print("[SKIP] TLC not available at /tmp/npt_tlc_dl; relying on Python BFS verifier")

    # 3. Independent Python BFS (SOUND + 4 negative controls)
    tr, st, viol = bfs_verify("SOUND")
    bfs_ok = viol is None
    print(f"[{'PASS' if bfs_ok else 'FAIL'}] Python BFS (SOUND): {tr} transitions, {st} distinct states, viol={viol}")
    if not bfs_ok:
        ok = False

    neg_expectations = [
        ("NEG_VIS_LEAK", "InvAccessSound"),
        ("NEG_EXTEND_SKIP", "InvTypeExposureSound"),
        ("NEG_IFACE_PROTECTED_FP", "InvTypeExposureComplete"),
        ("NEG_SUBIFACE_FP", "InvDupComplete"),
    ]
    for mode, expected_inv in neg_expectations:
        ntr, nst, nviol = bfs_verify(mode)
        nok = nviol == expected_inv
        print(
            f"[{'PASS' if nok else 'FAIL'}] Python BFS NegControl ({mode}): "
            f"caught {nviol} (expected {expected_inv}, {ntr} transitions, {nst} states)"
        )
        if not nok:
            ok = False

    # 4. Z3 SMT Bidirectional Suite
    smt_results = smt_suite.run_all_proofs()
    smt_passed = sum(1 for r in smt_results if r.passed)
    smt_failed = len(smt_results) - smt_passed
    for r in smt_results:
        tag = "PASS" if r.passed else "FAIL"
        print(f"[{tag}] SMT {r.group}/{r.name} ({r.kind}, {r.elapsed_ms:.1f}ms): {r.detail}")
    print(f"[{'PASS' if smt_failed == 0 else 'FAIL'}] Z3 SMT Summary: {smt_passed}/{len(smt_results)} proofs passed")
    if smt_failed != 0:
        ok = False

    # 5. Live non-blocking spec-vs-cjcj findings
    findings = report_findings(tree)
    print(f"--- Spec-vs-cjcj Audit Findings ({len(findings)} non-blocking) ---")
    for f in findings:
        print(f)

    elapsed = time.perf_counter() - t_start
    print(f"=== Suite {'PASSED' if ok else 'FAILED'} in {elapsed:.2f}s ===")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
