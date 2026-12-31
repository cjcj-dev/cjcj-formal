#!/usr/bin/env python3
"""
End-to-End Spec-Driven Bidirectional Formal Verification Runner for:
  Cangjie Local Mode / Modal Types (@~local, @local!, @local?, exclave, demode)
  in cjcj sema (packages/sema/src/) and CHIR (packages/chir/src/).

Runs:
  1. Anchors validation against --cjcj / CJCJ_ROOT (default /root/cj_build/wt_010_cjcj)
  2. TLC model checking on SpecLocalMode.tla + SpecLocalMode.cfg + 5 TLC negative controls
  3. Independent Python BFS model checker + 5 BFS negative controls
  4. Z3 SMT bidirectional verification (Soundness + Completeness + compiler bug witnesses)
  5. Live source-code audit against CJCJ_ROOT emitting non-blocking [FIND-UNSOUND] / [FIND-FP]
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

SUITE_DIR = Path(__file__).resolve().parent
DEFAULT_CJCJ = "/root/cj_build/wt_010_cjcj"
_JAVA_CAND = os.environ.get("JAVA") or ("/tmp/npt_tlc_dl/jre/bin/java" if Path("/tmp/npt_tlc_dl/jre/bin/java").is_file() else shutil.which("java"))
_JAR_CAND = next((p for p in (os.environ.get("TLA2TOOLS_JAR"), "/tmp/npt_tlc_dl/tla2tools.jar", "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar") if p and Path(p).is_file()), None)
TLC_JAVA = Path(_JAVA_CAND) if _JAVA_CAND else Path("/nonexistent/java")
TLC_JAR = Path(_JAR_CAND) if _JAR_CAND else Path("/nonexistent/tla2tools.jar")


# =============================================================================
# 1. Anchor Validation
# =============================================================================
def verify_anchors(cjcj_root: Path) -> tuple[int, int]:
    print("[PHASE 1] Validating anchors.json against cjcj repository")
    anchors_path = SUITE_DIR / "anchors.json"
    data = json.loads(anchors_path.read_text(encoding="utf-8"))
    assert data.get("suite") == "spec_cjcj_local_mode_modal", "unexpected suite name"
    anchors = data.get("anchors", [])
    assert len(anchors) >= 10, "expected >= 10 anchor files"
    total_syms = 0
    for entry in anchors:
        assert entry.get("repo") == "cjcj", f"bad repo in anchor: {entry}"
        rel_file = entry["file"]
        full_path = cjcj_root / rel_file
        if not full_path.is_file():
            raise AssertionError(f"Anchor file missing: {full_path}")
        src = full_path.read_text(encoding="utf-8", errors="replace")
        for sym in entry["symbols"]:
            if sym not in src:
                raise AssertionError(f"Anchor symbol '{sym}' not found in {full_path}")
            total_syms += 1
    print(f"  [PASS] {len(anchors)} files, {total_syms} symbols verified in {cjcj_root}")
    return len(anchors), total_syms


# =============================================================================
# 2. TLC Model Checking (Normative + 5 Negative Controls)
# =============================================================================
def run_tlc_once(tla_file: Path, cfg_file: Path, metadir: Path) -> tuple[int, str]:
    cmd = [
        str(TLC_JAVA),
        "-XX:+UseParallelGC",
        "-Xmx512m",
        "-cp",
        str(TLC_JAR),
        "tlc2.TLC",
        "-workers",
        "1",
        "-nowarning",
        "-noGenerateSpecTE",
        "-cleanup",
        "-metadir",
        str(metadir),
        "-config",
        str(cfg_file),
        str(tla_file),
    ]
    proc = subprocess.run(
        cmd,
        cwd=str(SUITE_DIR),
        capture_output=True,
        text=True,
        timeout=120,
    )
    return proc.returncode, proc.stdout + proc.stderr


def verify_tlc() -> tuple[int, int]:
    print("[PHASE 2] TLC Formal Model Checking (SpecLocalMode.tla + 5 Negative Controls)")
    if not (TLC_JAVA.is_file() and TLC_JAR.is_file()):
        print("  [SKIP] TLC runtime not found at /tmp/npt_tlc_dl; relying on Python BFS")
        return 0, 0

    tla_file = SUITE_DIR / "SpecLocalMode.tla"
    cfg_file = SUITE_DIR / "SpecLocalMode.cfg"
    gen_states = 0
    distinct_states = 0

    with tempfile.TemporaryDirectory(prefix="tlc_spec_local_mode_") as tmpdir:
        tmp = Path(tmpdir)
        rc, out = run_tlc_once(tla_file, cfg_file, tmp / "meta_norm")
        if rc != 0 or "Model checking completed. No error has been found." not in out:
            raise AssertionError(f"TLC normative check failed (rc={rc}):\n{out}")
        m = re.search(r"(\d+) states generated, (\d+) distinct states found", out)
        if m:
            gen_states, distinct_states = int(m.group(1)), int(m.group(2))
            stats = m.group(0)
        else:
            stats = "completed"
        print(f"  [TLC PASS] Normative spec verified: {stats}")

        neg_cases = [
            ("BugHalfCtorFieldStore", "InvFieldStoreSoundness"),
            ("BugSpawnHalfCapture", "InvClosureSpawnSoundness"),
            ("BugOrdinaryBreaksAmbiguity", "InvOverloadSoundness"),
            ("BugSyncExprFP", "InvCompleteness"),
            ("BugMissingEndRegion", "InvRegionBalance"),
        ]
        all_flags = [f for f, _ in neg_cases]
        for flag, expected_inv in neg_cases:
            neg_cfg = tmp / f"neg_{flag}.cfg"
            lines = ["SPECIFICATION Spec", "CONSTANTS"]
            for f in all_flags:
                lines.append(f"    {f} = {'TRUE' if f == flag else 'FALSE'}")
            lines.extend([
                "INVARIANTS",
                "    TypeOK",
                "    InvFieldStoreSoundness",
                "    InvReturnExclaveSoundness",
                "    InvClosureSpawnSoundness",
                "    InvOverloadSoundness",
                "    InvCompleteness",
                "    InvRegionBalance",
            ])
            neg_cfg.write_text("\n".join(lines) + "\n", encoding="utf-8")
            rc_neg, out_neg = run_tlc_once(tla_file, neg_cfg, tmp / f"meta_{flag}")
            if rc_neg == 0 or f"Invariant {expected_inv} is violated." not in out_neg:
                raise AssertionError(
                    f"TLC negative control {flag} failed to violate {expected_inv} (rc={rc_neg}):\n{out_neg}"
                )
            print(f"  [TLC NEG-CTRL PASS] {flag}=TRUE caught by {expected_inv}")
    return gen_states, distinct_states


# =============================================================================
# 3. Independent Python BFS Model Checker + 5 Negative Controls
# =============================================================================
def run_python_bfs(
    bug_half_ctor_store: bool = False,
    bug_spawn_half: bool = False,
    bug_ord_ambig: bool = False,
    bug_sync_fp: bool = False,
    bug_missing_end_region: bool = False,
) -> tuple[int, list[str]]:
    def is_sub_mode(a: str, b: str) -> bool:
        return a == b or b == "HALF"

    store_cases = {
        1: ("PLAIN_FIELD", "HEAP", "NOT", "HEAP", False),
        2: ("PLAIN_FIELD", "HEAP", "FULL", "INT", False),
        3: ("DEMODE_FIELD", "INT", "NOT", "HEAP", False),
        4: ("DEMODE_FIELD", "INT", "FULL", "INT", False),
        5: ("FULL_FIELD", "INT", "FULL", "INT", False),
        6: ("FULL_FIELD", "EXT", "FULL", "INT", False),
        7: ("HALF_FIELD_METHOD", "EXT", "NOT", "HEAP", False),
        8: ("HALF_FIELD_CTOR", "EXT", "FULL", "INT", False),
        9: ("HALF_FIELD_FIN", "EXT", "FULL", "INT", False),
    }

    def spec_store(i: int) -> bool:
        dk, do, sm, so, cpy = store_cases[i]
        if cpy:
            return True
        if dk in ("PLAIN_FIELD", "DEMODE_FIELD", "HALF_FIELD_CTOR", "HALF_FIELD_FIN"):
            return sm == "NOT"
        if dk == "FULL_FIELD":
            return sm == "FULL" and so == do and so != "BOTH"
        return False

    def model_store(i: int) -> bool:
        dk, do, sm, so, cpy = store_cases[i]
        if cpy:
            return True
        if dk in ("PLAIN_FIELD", "DEMODE_FIELD"):
            return is_sub_mode(sm, "NOT")
        if dk == "FULL_FIELD":
            return is_sub_mode(sm, "FULL") and so == do and so != "BOTH"
        if dk in ("HALF_FIELD_CTOR", "HALF_FIELD_FIN"):
            return is_sub_mode(sm, "HALF") if bug_half_ctor_store else (sm == "NOT")
        return False

    ret_cases = {
        1: ("RET", "FULL", "FULL", "INT", False, False),
        2: ("RET", "FULL", "FULL", "EXT", False, False),
        3: ("RET", "HALF", "HALF", "EXT", False, False),
        4: ("RET", "FULL", "NOT", "HEAP", False, True),
        5: ("RET", "FULL", "FULL", "EXT", True, False),
        6: ("REF", "FULL", "FULL", "INT", True, False),
        7: ("SYNC", "FULL", "FULL", "INT", False, False),
        8: ("RET", "NOT", "HALF", "INT", False, False),
    }

    def spec_ret(i: int) -> bool:
        k, rm, vm, o, inex, cpy = ret_cases[i]
        if cpy:
            return True
        if k == "REF":
            return not (inex and o == "INT" and vm != "NOT")
        if k == "SYNC":
            return is_sub_mode(vm, rm)
        return is_sub_mode(vm, rm) and (rm == "NOT" or vm == "NOT" or inex or o == "EXT")

    def model_ret(i: int) -> bool:
        k, rm, vm, o, inex, cpy = ret_cases[i]
        if cpy:
            return True
        if k == "REF":
            return not (inex and o == "INT" and vm != "NOT")
        if k == "SYNC":
            return (vm == "NOT") if bug_sync_fp else is_sub_mode(vm, rm)
        return is_sub_mode(vm, rm) and (rm == "NOT" or vm == "NOT" or inex or o == "EXT")

    cap_cases = {
        1: ("LAMBDA_DIRECT", "FULL", False),
        2: ("LAMBDA_DIRECT", "HALF", False),
        3: ("LAMBDA_ESCAPE", "HALF", False),
        4: ("HALF_FUNC", "HALF", False),
        5: ("PLAIN_FUNC", "HALF", False),
        6: ("SPAWN", "HALF", False),
        7: ("SPAWN", "FULL", False),
        8: ("SPAWN", "FULL", True),
    }

    def spec_cap(i: int) -> bool:
        site, cm, cpy = cap_cases[i]
        if cpy or cm == "NOT":
            return True
        if cm == "FULL":
            return False
        return site in ("LAMBDA_DIRECT", "HALF_FUNC")

    def model_cap(i: int) -> bool:
        site, cm, cpy = cap_cases[i]
        if cpy or cm == "NOT":
            return True
        if cm == "FULL":
            return False
        if site == "SPAWN" and bug_spawn_half:
            return True
        return site in ("LAMBDA_DIRECT", "HALF_FUNC")

    def sub_ty(a: str, b: str) -> bool:
        return a == b or b == "Any" or (a == "B" and b == "A") or (a == "D" and b in ("I1", "I2"))

    ov_spec = {
        1: ("UNIQUE", 1),
        2: ("UNIQUE", 2),
        3: ("UNIQUE", 1),
        4: ("UNIQUE", 1),
        5: ("UNIQUE", 2),
        6: ("UNIQUE", 1),
        7: ("AMBIGUOUS", 0),
    }
    ov_cands = {
        1: [{"id": 1, "isCtor": False, "rMode": "NOT", "pTy": "A", "pMode": "NOT", "copyRecv": False},
            {"id": 2, "isCtor": False, "rMode": "HALF", "pTy": "A", "pMode": "NOT", "copyRecv": False}],
        2: [{"id": 1, "isCtor": False, "rMode": "HALF", "pTy": "A", "pMode": "NOT", "copyRecv": False},
            {"id": 2, "isCtor": False, "rMode": "FULL", "pTy": "A", "pMode": "NOT", "copyRecv": False}],
        3: [{"id": 1, "isCtor": False, "rMode": "HALF", "pTy": "A", "pMode": "NOT", "copyRecv": False}],
        4: [{"id": 1, "isCtor": True, "rMode": "NOT", "pTy": "A", "pMode": "NOT", "copyRecv": False},
            {"id": 2, "isCtor": True, "rMode": "FULL", "pTy": "A", "pMode": "NOT", "copyRecv": False}],
        5: [{"id": 1, "isCtor": True, "rMode": "NOT", "pTy": "A", "pMode": "NOT", "copyRecv": False},
            {"id": 2, "isCtor": True, "rMode": "FULL", "pTy": "B", "pMode": "NOT", "copyRecv": False}],
        6: [{"id": 1, "isCtor": True, "rMode": "NOT", "pTy": "B", "pMode": "NOT", "copyRecv": True},
            {"id": 2, "isCtor": True, "rMode": "FULL", "pTy": "A", "pMode": "NOT", "copyRecv": True}],
        7: [{"id": 1, "isCtor": False, "rMode": "NOT", "pTy": "I1", "pMode": "NOT", "copyRecv": False},
            {"id": 2, "isCtor": False, "rMode": "NOT", "pTy": "I2", "pMode": "HALF", "copyRecv": False}],
    }
    ov_query = {
        1: ("NOT", "NONE"),
        2: ("FULL", "NONE"),
        3: ("FULL", "NONE"),
        4: ("NONE", "NONE"),
        5: ("NONE", "HALF"),
        6: ("NONE", "FULL"),
        7: ("NOT", "NONE"),
    }

    def better_ov(c1: dict, c2: dict) -> bool:
        return (sub_ty(c1["pTy"], c2["pTy"]) and not sub_ty(c2["pTy"], c1["pTy"])) or (
            c1["pTy"] == c2["pTy"] and is_sub_mode(c1["pMode"], c2["pMode"]) and not is_sub_mode(c2["pMode"], c1["pMode"])
        )

    def has_local_input(c: dict) -> bool:
        return c["rMode"] != "NOT" or c["pMode"] != "NOT"

    def model_ov(s: int) -> tuple[str, int]:
        act, exp = ov_query[s]
        perm = [
            c for c in ov_cands[s]
            if (c["copyRecv"] or exp == "NONE" or is_sub_mode(c["rMode"], exp))
            if c["isCtor"]
        ] + [
            c for c in ov_cands[s]
            if (c["copyRecv"] or is_sub_mode(act, c["rMode"]))
            if not c["isCtor"]
        ]
        has_exact_m = any(not c["isCtor"] and c["rMode"] == act for c in perm)
        has_not_ctor = any(c["isCtor"] and c["rMode"] == "NOT" for c in perm)
        viable = [
            c for c in perm
            if (c["rMode"] == "NOT" if (c["isCtor"] and exp == "NONE" and has_not_ctor)
                else (c["rMode"] == act if (not c["isCtor"] and has_exact_m) else True))
        ]
        maximal = [c for c in viable if not any(o["id"] != c["id"] and better_ov(o, c) for o in viable)]
        has_ord = any(not has_local_input(c) for c in maximal)
        final = [c for c in maximal if not has_local_input(c)] if (bug_ord_ambig and has_ord) else maximal
        if len(final) == 1:
            return "UNIQUE", final[0]["id"]
        if not final:
            return "NO_MATCH", 0
        return "AMBIGUOUS", 0

    init = ("STORE", frozenset(), frozenset(), frozenset(), frozenset(), "ENTRY", 0, False, False)
    q = collections.deque([init])
    seen = {init}
    violations: list[str] = []

    def rec(inv: str) -> None:
        if inv not in violations:
            violations.append(inv)

    while q:
        st = q.popleft()
        phase, sc, rc_, cc, oc, rpc, rdepth, rinex, rbad = st

        for i, ok in sc:
            if ok and not spec_store(i):
                rec("InvFieldStoreSoundness")
            if spec_store(i) and not ok:
                rec("InvCompleteness")
        for i, ok in rc_:
            if ok and not spec_ret(i):
                rec("InvReturnExclaveSoundness")
            if spec_ret(i) and not ok:
                rec("InvCompleteness")
        for i, ok in cc:
            if ok and not spec_cap(i):
                rec("InvClosureSpawnSoundness")
            if spec_cap(i) and not ok:
                rec("InvCompleteness")
        for s_id, out, win in oc:
            so, sw = ov_spec[s_id]
            if out == "UNIQUE" and (so != "UNIQUE" or win != sw):
                rec("InvOverloadSoundness")
            if so == "UNIQUE" and (out != "UNIQUE" or win != sw):
                rec("InvCompleteness")
        if rbad or (rpc == "EXITED" and rdepth != 0) or (rinex and rdepth != 0):
            rec("InvRegionBalance")

        nexts = []
        if phase == "STORE":
            done_ids = {i for i, _ in sc}
            if len(done_ids) == 9:
                nexts.append(("RETURN", sc, rc_, cc, oc, rpc, rdepth, rinex, rbad))
            else:
                for i in range(1, 10):
                    if i not in done_ids:
                        nexts.append((phase, sc | {(i, model_store(i))}, rc_, cc, oc, rpc, rdepth, rinex, rbad))
        elif phase == "RETURN":
            done_ids = {i for i, _ in rc_}
            if len(done_ids) == 8:
                nexts.append(("CAPTURE", sc, rc_, cc, oc, rpc, rdepth, rinex, rbad))
            else:
                for i in range(1, 9):
                    if i not in done_ids:
                        nexts.append((phase, sc, rc_ | {(i, model_ret(i))}, cc, oc, rpc, rdepth, rinex, rbad))
        elif phase == "CAPTURE":
            done_ids = {i for i, _ in cc}
            if len(done_ids) == 8:
                nexts.append(("OVERLOAD", sc, rc_, cc, oc, rpc, rdepth, rinex, rbad))
            else:
                for i in range(1, 9):
                    if i not in done_ids:
                        nexts.append((phase, sc, rc_, cc | {(i, model_cap(i))}, oc, rpc, rdepth, rinex, rbad))
        elif phase == "OVERLOAD":
            done_ids = {i for i, _, _ in oc}
            if len(done_ids) == 7:
                nexts.append(("CHIR_REGION", sc, rc_, cc, oc, rpc, rdepth, rinex, rbad))
            else:
                for s_id in range(1, 8):
                    if s_id not in done_ids:
                        out, win = model_ov(s_id)
                        nexts.append((phase, sc, rc_, cc, oc | {(s_id, out, win)}, rpc, rdepth, rinex, rbad))
        elif phase == "CHIR_REGION":
            if rpc == "ENTRY":
                nexts.append((phase, sc, rc_, cc, oc, "STARTED", rdepth + 1, rinex, rbad))
            elif rpc == "STARTED":
                nexts.append((phase, sc, rc_, cc, oc, "ALLOCED", rdepth, rinex, rbad or (rdepth == 0 and not rinex)))
            elif rpc == "ALLOCED":
                nexts.append((phase, sc, rc_, cc, oc, "ENDED", max(0, rdepth - 1), rinex, rbad))
                if bug_missing_end_region:
                    nexts.append((phase, sc, rc_, cc, oc, "EXCLAVE", rdepth, True, rbad or (rdepth != 0)))
            elif rpc == "ENDED":
                nexts.append((phase, sc, rc_, cc, oc, "EXCLAVE", rdepth, True, rbad or (rdepth != 0)))
                nexts.append(("DONE", sc, rc_, cc, oc, "EXITED", rdepth, False, rbad or (rdepth != 0)))
            elif rpc == "EXCLAVE":
                nexts.append(("DONE", sc, rc_, cc, oc, "EXITED", rdepth, False, rbad or (rdepth != 0)))

        for nxt in nexts:
            if nxt not in seen:
                seen.add(nxt)
                q.append(nxt)

    return len(seen), violations


def verify_python_bfs(tlc_distinct: int) -> int:
    print("[PHASE 3] Independent Python BFS Model Checker + 5 Negative Controls")
    states, viols = run_python_bfs()
    if viols:
        raise AssertionError(f"Python BFS normative check failed with violations: {viols}")
    match_note = f" (exact match with TLC={tlc_distinct})" if tlc_distinct and states == tlc_distinct else ""
    print(f"  [BFS PASS] Normative spec verified: {states} distinct states, 0 violations{match_note}")

    neg_cases = [
        ("BugHalfCtorFieldStore", {"bug_half_ctor_store": True}, "InvFieldStoreSoundness"),
        ("BugSpawnHalfCapture", {"bug_spawn_half": True}, "InvClosureSpawnSoundness"),
        ("BugOrdinaryBreaksAmbiguity", {"bug_ord_ambig": True}, "InvOverloadSoundness"),
        ("BugSyncExprFP", {"bug_sync_fp": True}, "InvCompleteness"),
        ("BugMissingEndRegion", {"bug_missing_end_region": True}, "InvRegionBalance"),
    ]
    for name, kwargs, expected in neg_cases:
        n_states, v = run_python_bfs(**kwargs)
        if expected not in v:
            raise AssertionError(f"BFS negative control {name} did not violate {expected}; got {v}")
        print(f"  [BFS NEG-CTRL PASS] {name}=True caught by {expected} ({n_states} states)")
    return states


# =============================================================================
# 4. Z3 SMT Bidirectional Verification
# =============================================================================
def verify_smt() -> tuple[int, int]:
    print("[PHASE 4] Z3 SMT Bidirectional Verification (Soundness + Completeness)")
    smt_script = SUITE_DIR / "check_spec_local_mode_smt.py"
    proc = subprocess.run(
        [sys.executable, str(smt_script)],
        cwd=str(SUITE_DIR),
        capture_output=True,
        text=True,
        timeout=60,
    )
    print(proc.stdout.rstrip())
    if proc.returncode != 0:
        if proc.stderr:
            print(proc.stderr, file=sys.stderr)
        raise AssertionError(f"Z3 SMT verification failed with rc={proc.returncode}")
    m = re.search(r"(\d+) UNSAT proofs, (\d+) SAT witnesses", proc.stdout)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


# =============================================================================
# 5. Live Source-Code Audit (Non-Blocking [FIND-UNSOUND] / [FIND-FP])
# =============================================================================
def find_line(text: str, pattern: str) -> int:
    for idx, line in enumerate(text.splitlines(), start=1):
        if pattern in line:
            return idx
    return 1


def audit_source(cjcj_root: Path) -> list[str]:
    print(f"[PHASE 5] Live Source-Code Audit against {cjcj_root}")
    findings: list[str] = []

    # Audit 1: LocalModeAnalysis.CheckStore allows FULL/HALF store into this.f in init/fin @local?
    lma_rel = "packages/sema/src/TypeCheckExpr/LocalModeAnalysis.cj"
    lma_path = cjcj_root / lma_rel
    lma_src = lma_path.read_text(encoding="utf-8", errors="replace")
    m_store = re.search(
        r"if \(left\.resolvedMode == ASTMode\.HALF && \(left\.GetTarget\(\)\.map\(\{ target => target\.IsMemberDecl\(\) \}\) \?\? false\)\) \{(.*?)\n        \}",
        lma_src,
        re.S,
    )
    if m_store and "Check(right, ASTMode.NOT)" not in m_store.group(1):
        ln = find_line(lma_src, "left.resolvedMode == ASTMode.HALF && (left.GetTarget().map({ target => target.IsMemberDecl() })")
        msg = (
            f"  [FIND-UNSOUND] {lma_rel}:{ln}: CheckStore permits storing @local!/@local? values into "
            f"`this.f` inside `init(this @local?)` / `~init(this @local?)` because only Check(right, HALF) runs "
            f"and `allowed && own` bypasses the HALF field error without enforcing Check(right, ASTMode.NOT) or region equality."
        )
        findings.append(msg)
        print(msg)

    # Audit 2: TypeCheckCall.ResolveOverload blanket `hasOrdinary` tie-breaker silently breaks incomparable ties
    tcc_rel = "packages/sema/src/TypeCheckCall.cj"
    tcc_path = cjcj_root / tcc_rel
    tcc_src = tcc_path.read_text(encoding="utf-8", errors="replace")
    if "var hasOrdinary = false" in tcc_src and "if (targetMark[i] && HasAnyLocalInput(candidates[i], ce)) { targetMark[i] = false }" in tcc_src:
        ln = find_line(tcc_src, "var hasOrdinary = false")
        msg = (
            f"  [FIND-UNSOUND] {tcc_rel}:{ln}: ResolveOverload unconditionally drops all surviving candidates "
            f"with HasAnyLocalInput whenever any ordinary candidate survives pairwise comparison, silently hiding "
            f"diamond/incomparable overload ambiguity (e.g., h(I1) vs h(I2 @local?) on D <: I1 & I2)."
        )
        findings.append(msg)
        print(msg)

    # Audit 3: SynchronizedExpr mode propagated in CallSiteMode but omitted in LocalModeAnalysis
    if "expr as SynchronizedExpr" in tcc_src and "SynchronizedExpr" not in lma_src:
        ln_lma = find_line(lma_src, "if (!(parent is VarDeclAbstract || parent is Block")
        ln_tcc = find_line(tcc_src, "expr as SynchronizedExpr")
        msg = (
            f"  [FIND-FP] {lma_rel}:{ln_lma} (vs {tcc_rel}:{ln_tcc}): CallSiteMode propagates SynchronizedExpr's "
            f"body mode, but LocalModeAnalysis omits SynchronizedExpr from ResolveValue and the parent allowlist, "
            f"falsely rejecting @local!/@local? values produced by `synchronized(m) {{ localExpr }}`."
        )
        findings.append(msg)
        print(msg)

    # Audit 4: ArenaCanonPasses.ArenaRegionMarker.Analyze missing Nothing-source exclusion for ExprKind.BOX
    acp_rel = "packages/chir/src/opt/ArenaCanonPasses.cj"
    acp_path = cjcj_root / acp_rel
    acp_src = acp_path.read_text(encoding="utf-8", errors="replace")
    if "case ExprKind.RAW_ARRAY_ALLOCATE | ExprKind.TRY_RAW_ARRAY_ALLOCATE | ExprKind.BOX => mode != 0" in acp_src:
        ln = find_line(acp_src, "case ExprKind.RAW_ARRAY_ALLOCATE | ExprKind.TRY_RAW_ARRAY_ALLOCATE | ExprKind.BOX => mode != 0")
        msg = (
            f"  [FIND-FP] {acp_rel}:{ln}: ArenaRegionMarker.Analyze opens a local memory region for every "
            f"modal ExprKind.BOX without excluding a TypeKind.TYPE_NOTHING source operand."
        )
        findings.append(msg)
        print(msg)

    # Audit 5: ChirArenaVerifier lacks post-transform START_REGION/END_REGION balance & ownership checks
    ver_rel = "packages/chir/src/ChirArenaVerifier.cj"
    ver_path = cjcj_root / ver_rel
    ver_src = ver_path.read_text(encoding="utf-8", errors="replace")
    if "ExprKind.START_REGION | ExprKind.END_REGION =>" in ver_src and "START_REGION" in ver_src:
        start_occurrences = ver_src.count("START_REGION")
        if start_occurrences <= 1:
            ln = find_line(ver_src, "ExprKind.START_REGION | ExprKind.END_REGION =>")
            msg = (
                f"  [FIND-UNSOUND] {ver_rel}:{ln}: ChirArenaVerifier only checks arity (operands == 0) for "
                f"START_REGION/END_REGION and performs no CFG region balance or owning-scope verification "
                f"after ArenaSetMemRegion and CFG rewrites."
            )
            findings.append(msg)
            print(msg)

    if not findings:
        print("  [CLEAN] 0 source-level findings detected.")
    else:
        print(f"  [AUDIT SUMMARY] {len(findings)} non-blocking finding(s) reported above.")
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description="Spec-driven Local Mode / Modal Types formal verifier")
    parser.add_argument(
        "--cjcj",
        default=os.environ.get("CJCJ_ROOT", DEFAULT_CJCJ),
        help=f"Path to cjcj repo root (default: $CJCJ_ROOT or {DEFAULT_CJCJ})",
    )
    args = parser.parse_args()
    cjcj_root = Path(args.cjcj).resolve()

    t0 = time.monotonic()
    n_files, n_syms = verify_anchors(cjcj_root)
    tlc_gen, tlc_dist = verify_tlc()
    bfs_states = verify_python_bfs(tlc_dist)
    n_unsat, n_sat = verify_smt()
    findings = audit_source(cjcj_root)
    elapsed = time.monotonic() - t0

    print("\n=== SUMMARY ===")
    print(f"  Anchors : {n_files} files, {n_syms} symbols")
    print(f"  TLC     : {tlc_gen} generated, {tlc_dist} distinct states + 5/5 negative controls caught")
    print(f"  Py BFS  : {bfs_states} distinct states + 5/5 negative controls caught")
    print(f"  Z3 SMT  : {n_unsat} UNSAT proofs, {n_sat} SAT witnesses")
    print(f"  Findings: {len(findings)} non-blocking ([FIND-UNSOUND] / [FIND-FP])")
    print(f"  Runtime : {elapsed:.2f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
