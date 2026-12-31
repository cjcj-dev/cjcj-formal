#!/usr/bin/env python3
"""
Unified Runner for Spec-Driven Bidirectional Formal Verification Suite:
  Cangjie Spec Chapter 12 (Exceptions) & Chapter 15 (Concurrency)

Checks:
  1. Anchor verification (anchors.json against CJCJ_ROOT)
  2. TLC model checking of SpecExcConcurrency.tla + .cfg (if /tmp/npt_tlc_dl is available)
     including a TLC negative-control run proving the model catches TranslateFinally's bug
  3. Independent Python BFS of SpecExcConcurrency (positive + 4 negative controls)
  4. Z3 SMT bidirectional Soundness + Completeness suite (check_spec_exc_concurrency_smt.py)
  5. Non-blocking live source-code spec audit against CJCJ_ROOT reporting every verified
     mismatch as [FIND-UNSOUND] or [FIND-FP] with BOTH cangjie_spec section & cjcj file:line.

Usage:
  python3 run_spec_ch12_ch15_exc_concurrency.py [--cjcj /path/to/cjcj]
  CJCJ_ROOT=/path/to/cjcj python3 run_spec_ch12_ch15_exc_concurrency.py
"""

import argparse
from collections import deque
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

SUITE_DIR = Path(__file__).resolve().parent
DEFAULT_CJCJ = "/root/cj_build/wt_010_cjcj"
TLC_DIR = Path("/tmp/npt_tlc_dl")


# =========================================================================
# 1. Anchor Verification
# =========================================================================
def check_anchors(cjcj_root: Path) -> None:
    anchors_path = SUITE_DIR / "anchors.json"
    data = json.loads(anchors_path.read_text(encoding="utf-8"))
    total_files = 0
    total_syms = 0
    missing = []
    for entry in data["anchors"]:
        assert entry["repo"] == "cjcj", f"Unexpected repo {entry['repo']}"
        fpath = cjcj_root / entry["file"]
        total_files += 1
        if not fpath.is_file():
            missing.append(f"MISSING FILE: {entry['file']}")
            continue
        text = fpath.read_text(encoding="utf-8", errors="replace")
        for sym in entry["symbols"]:
            total_syms += 1
            if sym not in text:
                missing.append(f"MISSING SYMBOL in {entry['file']}: {sym}")
    if missing:
        raise AssertionError("Anchor verification failed:\n  " + "\n  ".join(missing))
    print(f"[ANCHORS] PASS — verified {total_syms} symbols across {total_files} files in {cjcj_root}")


# =========================================================================
# 2. TLC Model Checking (+ Negative Control)
# =========================================================================
def run_tlc() -> None:
    java_bin = TLC_DIR / "jre" / "bin" / "java"
    tla_jar = TLC_DIR / "tla2tools.jar"
    if not (java_bin.is_file() and tla_jar.is_file()):
        print("[TLC] SKIP — /tmp/npt_tlc_dl not available (Python BFS still runs)")
        return

    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="tlc_ch12_ch15_") as tmpdir:
        tmp = Path(tmpdir)
        shutil.copy2(SUITE_DIR / "SpecExcConcurrency.tla", tmp / "SpecExcConcurrency.tla")
        shutil.copy2(SUITE_DIR / "SpecExcConcurrency.cfg", tmp / "SpecExcConcurrency.cfg")

        # Positive run
        cmd = [
            str(java_bin), "-XX:+UseParallelGC", "-Xmx512m",
            "-cp", str(tla_jar), "tlc2.TLC",
            "-deadlock", "-workers", "1", "-cleanup",
            "-config", "SpecExcConcurrency.cfg", "SpecExcConcurrency.tla",
        ]
        res = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, timeout=120)
        out = res.stdout + "\n" + res.stderr
        if res.returncode != 0 or "Model checking completed. No error has been found." not in out:
            raise AssertionError(f"[TLC FAIL] rc={res.returncode}\n{out}")

        states_line = next((l.strip() for l in reversed(out.splitlines()) if "distinct states found" in l), "")

        # Negative control in TLC: enable BUG_RETHROW_OVERRIDES_FINALLY = TRUE
        neg_cfg = (SUITE_DIR / "SpecExcConcurrency.cfg").read_text(encoding="utf-8").replace(
            "BUG_RETHROW_OVERRIDES_FINALLY = FALSE",
            "BUG_RETHROW_OVERRIDES_FINALLY = TRUE",
        )
        (tmp / "SpecExcConcurrency_neg.cfg").write_text(neg_cfg, encoding="utf-8")
        cmd_neg = [
            str(java_bin), "-XX:+UseParallelGC", "-Xmx512m",
            "-cp", str(tla_jar), "tlc2.TLC",
            "-deadlock", "-workers", "1", "-cleanup",
            "-config", "SpecExcConcurrency_neg.cfg", "SpecExcConcurrency.tla",
        ]
        res_neg = subprocess.run(cmd_neg, cwd=tmp, capture_output=True, text=True, timeout=120)
        out_neg = res_neg.stdout + "\n" + res_neg.stderr
        if res_neg.returncode == 0 or "Invariant InvFinallyOverride is violated" not in out_neg:
            raise AssertionError(f"[TLC NEG FAIL] expected InvFinallyOverride violation, rc={res_neg.returncode}\n{out_neg}")

    dt = time.monotonic() - t0
    print(f"[TLC] PASS in {dt:.2f}s — {states_line}; negative control caught InvFinallyOverride violation")


# =========================================================================
# 3. Independent Python BFS (+ 4 Negative Controls)
# =========================================================================
EXC_KINDS = {"ExcSub", "ExcBase", "Err", "ExcClose", "ExcCatch", "ExcFin"}
EXC_SUBTYPES = {"ExcSub", "ExcBase", "ExcClose"}


def bfs_verify(
    bug_rethrow_overrides_finally: bool = False,
    bug_fifo_close: bool = False,
    bug_skip_unlock_on_unwind: bool = False,
    bug_close_overrides_body_exc: bool = False,
):
    """Exhaustive BFS mirroring SpecExcConcurrency.tla. Returns (visited_count, violated_inv_or_None)."""
    # State tuple for ExcTWR:
    # (mode, exPhase, acqCount, r1Closed, r2Closed, closeOrder, bodyExc, firstCloseExc,
    #  pendingCtrl, pendingVal, localX, caughtBy, finallyRan, finallyOverride)
    init_exc = (
        "ExcTWR", "Acq1", 0, False, False, (), "None", "None",
        "None", 0, 1, "None", False, False,
    )
    # State tuple for ConcSync:
    # (mode, mainPc, workerPc, mtxOwner, mtxCount, futState, cancelReq, cancelObserved,
    #  sharedVal, workerSawMain, mainSawWorker, spawnHB, joinHB, cancelHB, workerUsedCancel)
    init_conc = (
        "ConcSync", "Start", "Idle", "None", 0, "Unspawned", False, False,
        0, False, False, False, False, False, False,
    )

    def check_inv(st):
        if st[0] == "ExcTWR":
            (_, phase, acq, r1c, r2c, corder, bexc, fcexc, pctrl, pval, lx, cby, fran, fovr) = st
            if phase in {"Catch1", "Catch2", "CatchBody", "Finally", "Done"}:
                if acq == 0 and not (not r1c and not r2c and corder == ()):
                    return "InvLifoCleanup"
                if acq == 1 and not (r1c and not r2c and corder == (1,)):
                    return "InvLifoCleanup"
                if acq == 2 and not (r1c and r2c and corder == (2, 1)):
                    return "InvLifoCleanup"
            if phase == "Done" and not fran:
                return "InvFinallyAlwaysRuns"
            if phase == "Catch1":
                if bexc != "None" and pctrl != bexc:
                    return "InvExceptionPriority"
                if bexc == "None" and fcexc != "None" and pctrl != fcexc:
                    return "InvExceptionPriority"
            if phase == "Done" and fovr and pctrl not in {"Return", "Break", "ExcFin"}:
                return "InvFinallyOverride"
            if phase == "Done" and (not fovr) and pctrl == "Return" and pval != 1:
                return "InvCachedReturnVal"
            if cby == "Catch1" and bexc != "ExcSub":
                return "InvCatchOrderAndWildcard"
            if cby == "Catch2" and (bexc == "ExcSub" or bexc == "Err"):
                return "InvCatchOrderAndWildcard"
        else:
            (_, mpc, wpc, owner, cnt, fstate, creq, cobs, sval, wsaw, msaw, shb, jhb, chb, wuc) = st
            if (cnt == 0) != (owner == "None"):
                return "InvLockMutualExclusionAndUnwind"
            if owner == "Main" and mpc not in {"Lock2", "InSync", "Unlock1"}:
                return "InvLockMutualExclusionAndUnwind"
            if owner == "Worker" and wpc != "InSync":
                return "InvLockMutualExclusionAndUnwind"
            if wpc in {"DoneVal", "DoneExc"} and owner == "Worker":
                return "InvLockMutualExclusionAndUnwind"
            if wpc in {"InSync", "DoneVal", "DoneExc"} and not (shb and wsaw):
                return "InvFuturePropagationAndHB"
            if mpc == "Done" and not (fstate == "DoneVal" and jhb and msaw):
                return "InvFuturePropagationAndHB"
            if mpc == "DoneExc" and not (fstate == "DoneExc" and jhb and msaw):
                return "InvFuturePropagationAndHB"
            if cobs and not (creq and chb):
                return "InvCancelCooperative"
            if wuc and not cobs:
                return "InvCancelCooperative"
        return None

    def next_states(st):
        out = []
        if st[0] == "ExcTWR":
            (_, phase, acq, r1c, r2c, corder, bexc, fcexc, pctrl, pval, lx, cby, fran, fovr) = st
            def mk(**kw):
                vals = dict(
                    phase=phase, acq=acq, r1c=r1c, r2c=r2c, corder=corder, bexc=bexc,
                    fcexc=fcexc, pctrl=pctrl, pval=pval, lx=lx, cby=cby, fran=fran, fovr=fovr,
                )
                vals.update(kw)
                return (
                    "ExcTWR", vals["phase"], vals["acq"], vals["r1c"], vals["r2c"], vals["corder"],
                    vals["bexc"], vals["fcexc"], vals["pctrl"], vals["pval"], vals["lx"],
                    vals["cby"], vals["fran"], vals["fovr"],
                )

            if phase == "Acq1":
                out.append(mk(acq=1, phase="Acq2"))
                out.append(mk(bexc="ExcBase", pctrl="ExcBase", phase="Catch1"))
            elif phase == "Acq2":
                out.append(mk(acq=2, phase="TryBody"))
                out.append(mk(bexc="ExcBase", pctrl="ExcBase", phase="Close1"))
            elif phase == "TryBody":
                nxt = "Close1" if bug_fifo_close else "Close2"
                out.append(mk(pctrl="Normal", phase=nxt))
                out.append(mk(pctrl="Return", pval=lx, phase=nxt))
                out.append(mk(pctrl="Break", phase=nxt))
                for e in ("ExcSub", "ExcBase", "Err"):
                    out.append(mk(bexc=e, pctrl=e, phase=nxt))
            elif phase == "Close2" and acq == 2:
                nxt = "Catch1" if bug_fifo_close else "Close1"
                out.append(mk(r2c=True, corder=corder + (2,), phase=nxt))
                new_fc = "ExcClose" if fcexc == "None" else fcexc
                if bug_close_overrides_body_exc:
                    new_pc = "ExcClose"
                elif bexc != "None":
                    new_pc = bexc
                elif fcexc == "None":
                    new_pc = "ExcClose"
                else:
                    new_pc = pctrl
                out.append(mk(r2c=True, corder=corder + (2,), fcexc=new_fc, pctrl=new_pc, phase=nxt))
            elif phase == "Close1" and acq >= 1:
                nxt = "Close2" if (bug_fifo_close and acq == 2) else "Catch1"
                out.append(mk(r1c=True, corder=corder + (1,), phase=nxt))
                new_fc = "ExcClose" if fcexc == "None" else fcexc
                if bug_close_overrides_body_exc:
                    new_pc = "ExcClose"
                elif bexc != "None":
                    new_pc = bexc
                elif fcexc == "None":
                    new_pc = "ExcClose"
                else:
                    new_pc = pctrl
                out.append(mk(r1c=True, corder=corder + (1,), fcexc=new_fc, pctrl=new_pc, phase=nxt))
            elif phase == "Catch1":
                if pctrl not in EXC_KINDS:
                    out.append(mk(phase="Finally"))
                elif pctrl == "ExcSub":
                    out.append(mk(cby="Catch1", phase="CatchBody"))
                else:
                    out.append(mk(phase="Catch2"))
            elif phase == "Catch2":
                if pctrl in EXC_SUBTYPES:
                    out.append(mk(cby="Catch2", phase="CatchBody"))
                else:
                    out.append(mk(phase="Finally"))
            elif phase == "CatchBody":
                out.append(mk(pctrl="Normal", phase="Finally"))
                out.append(mk(pctrl="ExcCatch", phase="Finally"))
            elif phase == "Finally":
                out.append(mk(lx=2, fran=True, phase="Done"))
                if bug_rethrow_overrides_finally and pctrl in EXC_KINDS:
                    out.append(mk(lx=2, fran=True, fovr=True, phase="Done"))
                    out.append(mk(lx=2, fran=True, fovr=True, phase="Done"))
                else:
                    out.append(mk(lx=2, fran=True, fovr=True, pctrl="Return", pval=2, phase="Done"))
                    out.append(mk(lx=2, fran=True, fovr=True, pctrl="Break", phase="Done"))
                out.append(mk(lx=2, fran=True, fovr=True, pctrl="ExcFin", phase="Done"))
        else:
            (_, mpc, wpc, owner, cnt, fstate, creq, cobs, sval, wsaw, msaw, shb, jhb, chb, wuc) = st
            def mkc(**kw):
                vals = dict(
                    mpc=mpc, wpc=wpc, owner=owner, cnt=cnt, fstate=fstate, creq=creq, cobs=cobs,
                    sval=sval, wsaw=wsaw, msaw=msaw, shb=shb, jhb=jhb, chb=chb, wuc=wuc,
                )
                vals.update(kw)
                return (
                    "ConcSync", vals["mpc"], vals["wpc"], vals["owner"], vals["cnt"], vals["fstate"],
                    vals["creq"], vals["cobs"], vals["sval"], vals["wsaw"], vals["msaw"],
                    vals["shb"], vals["jhb"], vals["chb"], vals["wuc"],
                )

            if mpc == "Start":
                out.append(mkc(sval=1, fstate="Running", wpc="Ready", shb=True, mpc="Lock1"))
            if mpc in {"Lock1", "WaitGet"} and fstate == "Running" and not creq:
                out.append(mkc(creq=True))
            if mpc == "Lock1" and owner in {"None", "Main"}:
                out.append(mkc(owner="Main", cnt=cnt + 1, mpc="Lock2"))
            if mpc == "Lock2" and owner == "Main" and cnt == 1:
                out.append(mkc(cnt=2, mpc="InSync"))
            if mpc == "InSync" and owner == "Main" and cnt == 2:
                out.append(mkc(cnt=1, mpc="Unlock1"))
            if mpc == "Unlock1" and owner == "Main" and cnt == 1:
                out.append(mkc(cnt=0, owner="None", mpc="WaitGet"))
            if wpc == "Ready" and creq and not cobs:
                out.append(mkc(cobs=True, chb=True, wsaw=(sval >= 1)))
            if wpc == "Ready" and cobs:
                out.append(mkc(sval=2, wsaw=(sval >= 1), wuc=True, wpc="DoneVal", fstate="DoneVal"))
            if wpc == "Ready" and owner in {"None", "Worker"}:
                out.append(mkc(owner="Worker", cnt=cnt + 1, wsaw=(sval >= 1), wpc="InSync"))
            if wpc == "InSync" and owner == "Worker" and cnt == 1:
                out.append(mkc(sval=2, cnt=0, owner="None", wpc="DoneVal", fstate="DoneVal"))
                if bug_skip_unlock_on_unwind:
                    out.append(mkc(sval=2, wpc="DoneExc", fstate="DoneExc"))
                else:
                    out.append(mkc(sval=2, cnt=0, owner="None", wpc="DoneExc", fstate="DoneExc"))
            if mpc == "WaitGet" and fstate == "DoneVal":
                out.append(mkc(jhb=True, msaw=(sval == 2), mpc="Done"))
            if mpc == "WaitGet" and fstate == "DoneExc":
                out.append(mkc(jhb=True, msaw=(sval == 2), mpc="DoneExc"))
        return out

    q = deque([init_exc, init_conc])
    seen = {init_exc, init_conc}
    while q:
        st = q.popleft()
        viol = check_inv(st)
        if viol is not None:
            return len(seen), viol
        for nxt in next_states(st):
            if nxt not in seen:
                seen.add(nxt)
                q.append(nxt)
    return len(seen), None


def run_python_bfs() -> None:
    t0 = time.monotonic()
    n_pos, viol = bfs_verify()
    if viol is not None:
        raise AssertionError(f"[BFS FAIL] positive run violated {viol}")

    neg_cases = [
        ("BUG_RETHROW_OVERRIDES_FINALLY", dict(bug_rethrow_overrides_finally=True), "InvFinallyOverride"),
        ("BUG_FIFO_CLOSE", dict(bug_fifo_close=True), "InvLifoCleanup"),
        ("BUG_SKIP_UNLOCK_ON_UNWIND", dict(bug_skip_unlock_on_unwind=True), "InvLockMutualExclusionAndUnwind"),
        ("BUG_CLOSE_OVERRIDES_BODY_EXC", dict(bug_close_overrides_body_exc=True), "InvExceptionPriority"),
    ]
    for label, kwargs, expected_inv in neg_cases:
        _, neg_viol = bfs_verify(**kwargs)
        if neg_viol != expected_inv:
            raise AssertionError(f"[BFS NEG FAIL] {label}: expected {expected_inv}, got {neg_viol}")

    dt = time.monotonic() - t0
    print(f"[BFS] PASS in {dt:.3f}s — {n_pos} distinct states verified; 4/4 negative controls caught expected invariants")


# =========================================================================
# 4. Z3 SMT Runner
# =========================================================================
def run_smt() -> None:
    res = subprocess.run(
        [sys.executable, str(SUITE_DIR / "check_spec_exc_concurrency_smt.py")],
        capture_output=True, text=True, timeout=120,
    )
    if res.returncode != 0:
        raise AssertionError(f"[SMT FAIL] rc={res.returncode}\n{res.stdout}\n{res.stderr}")
    for line in res.stdout.strip().splitlines():
        print(line)


# =========================================================================
# 5. Live Source-Code Spec-vs-Impl Audit (Non-Blocking [FIND-*] Reports)
# =========================================================================
def find_line(path: Path, needle: str) -> int:
    for idx, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if needle in line:
            return idx
    return -1


def audit_cjcj_against_spec(cjcj_root: Path) -> None:
    findings = []

    # FIND-1 [UNSOUND]: TranslateFinally rethrowContext redirects return/break/continue to rethrow
    f_texc = cjcj_root / "packages/chir/src/translate/TranslatorException.cj"
    if f_texc.is_file():
        text = f_texc.read_text(encoding="utf-8", errors="replace")
        ln = find_line(f_texc, "for ((source, _, _) in rethrowContext.exits)")
        if ln > 0 and "emit.CreateGoTo(rethrow, source)" in text:
            findings.append(
                f"[FIND-UNSOUND] TranslateFinally routes `return`/`break`/`continue` in `finally` on the "
                f"exceptional path back to `rethrow` (`RaiseException(caught)`) instead of overriding the "
                f"pending exception | spec: Chapter_12_Exceptions.md §Evaluation Order of a try Expression "
                f"(L278-281, L300-303) | impl: packages/chir/src/translate/TranslatorException.cj:{ln}"
            )

    # FIND-2 [FP]: SynTryExpr drops SynPos.UNUSED and demands LUB instead of typing as Unit
    f_tc = cjcj_root / "packages/sema/src/TypeCheckExpr/TypeChecker.cj"
    f_try = cjcj_root / "packages/sema/src/TypeCheckExpr/TryExpr.cj"
    if f_tc.is_file() and f_try.is_file():
        tc_text = f_tc.read_text(encoding="utf-8", errors="replace")
        ln_tc = find_line(f_tc, "return SynTryExpr(ctx, tryExpr)")
        ln_try = find_line(f_try, "public func SynTryExpr(")
        if ln_tc > 0 and "SynTryExpr(ctx, tryExpr)" in tc_text and "SynPos.UNUSED" not in f_try.read_text(encoding="utf-8", errors="replace").split("public func SynTryExpr(")[-1]:
            findings.append(
                f"[FIND-FP] SynTryExpr ignores `SynPos.UNUSED` (unlike IfExpr.cj:262), requiring try/catch "
                f"branches to have a common supertype and typing unused `try` as `joinedTy` instead of `Unit` "
                f"| spec: Chapter_12_Exceptions.md §Type of a try Expression (L238-252) "
                f"| impl: packages/sema/src/TypeCheckExpr/TypeChecker.cj:{ln_tc}, "
                f"packages/sema/src/TypeCheckExpr/TryExpr.cj:{ln_try}"
            )

    # FIND-3 [UNSOUND]: SynTryWithResourcesExpr omits `isWellTyped = false` when resource != <: Resource
    if f_try.is_file():
        lines = f_try.read_text(encoding="utf-8", errors="replace").splitlines()
        ln_res = find_line(f_try, 'note: "the resource specification should implement interface \'Resource\'"')
        if ln_res > 0:
            window = "\n".join(lines[max(0, ln_res - 3):min(len(lines), ln_res + 5)])
            if "isWellTyped = false" not in window:
                findings.append(
                    f"[FIND-UNSOUND] SynTryWithResourcesExpr sets `resource.SetTy(InvalidTy)` on non-`Resource` "
                    f"spec without setting `isWellTyped = false`, returning valid `Unit` and letting "
                    f"ChkTryExpr/DesugarTryWithResourcesExpr treat the TryExpr as well-typed "
                    f"| spec: Chapter_12_Exceptions.md §try-with-resources Expression (L413-425) "
                    f"| impl: packages/sema/src/TypeCheckExpr/TryExpr.cj:{ln_res - 2}"
                )

    # FIND-4 [UNSOUND]: ChkSyncExpr omits `isWellTyped = false` when `std.sync.Lock` is missing
    f_sync = cjcj_root / "packages/sema/src/TypeCheckExpr/SynchronizedExpr.cj"
    if f_sync.is_file():
        lines = f_sync.read_text(encoding="utf-8", errors="replace").splitlines()
        ln_sync = find_line(f_sync, "sema_use_expr_without_import")
        if ln_sync > 0:
            window = "\n".join(lines[max(0, ln_sync - 3):min(len(lines), ln_sync + 6)])
            if "isWellTyped = false" not in window:
                findings.append(
                    f"[FIND-UNSOUND] ChkSyncExpr emits `sema_use_expr_without_import` when `lockTy == None` "
                    f"without setting `isWellTyped = false`, allowing non-`Lock` types with structural "
                    f"`lock()`/`unlock()` to type-check as valid "
                    f"| spec: Chapter_15_Concurrency.md §synchronized (L404-410, L463-474) "
                    f"| impl: packages/sema/src/TypeCheckExpr/SynchronizedExpr.cj:{ln_sync}"
                )

    # FIND-5 [UNSOUND]: DesugarTryWithResourcesExpr only catches `Exception` into `v-freshExc` (misses `Error`)
    f_dtry = cjcj_root / "packages/sema/src/Desugar/AfterTypeCheck/TryExpr.cj"
    if f_dtry.is_file():
        ln_dtry = find_line(f_dtry, 'private let CLASS_EXCEPTION_NAME: String = "Exception"')
        ln_pat = find_line(f_dtry, "CreateExceptionPattern(exceptionDecl, catchPattern)")
        dtext = f_dtry.read_text(encoding="utf-8", errors="replace")
        if ln_pat > 0 and '"Error"' not in dtext:
            findings.append(
                f"[FIND-UNSOUND] DesugarTryWithResourcesExpr stores `v-freshExc: Option<Exception>` and "
                f"catches only `Exception` (not `Error`); if the try block throws an `Error` and `close()` "
                f"throws an `Exception`, the release exception masks the try block's `Error` "
                f"| spec: Chapter_12_Exceptions.md §try-with-resources Expression (L433-439) & §throw Expression (L535-539) "
                f"| impl: packages/sema/src/Desugar/AfterTypeCheck/TryExpr.cj:{ln_pat}"
            )

    # FIND-6 [FP]: SynThrowExpr rejects `Nothing`-typed operands via `!exprTy.IsClass() && !exprTy.IsGeneric()`
    f_throw = cjcj_root / "packages/sema/src/TypeCheckExpr/ThrowExpr.cj"
    if f_throw.is_file():
        ln_throw = find_line(f_throw, "if (!exprTy.IsClass() && !exprTy.IsGeneric())")
        if ln_throw > 0:
            findings.append(
                f"[FIND-FP] isThrowableClassOrGeneric short-circuits on `!exprTy.IsClass() && !exprTy.IsGeneric()` "
                f"before `IsSubtype`, rejecting `Nothing`-typed operands (e.g. `throw (throw e)` / `throw (return)`) "
                f"even though `Nothing <: Exception` "
                f"| spec: Chapter_12_Exceptions.md §throw Expression (L535-539) "
                f"| impl: packages/sema/src/TypeCheckExpr/ThrowExpr.cj:{ln_throw}"
            )

    print(f"[AUDIT] Completed spec-vs-impl audit on {cjcj_root}: {len(findings)} non-blocking finding(s)")
    for item in findings:
        print(f"  {item}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Ch12/Ch15 Spec-Driven Formal Verification Runner")
    parser.add_argument(
        "--cjcj",
        default=os.environ.get("CJCJ_ROOT", DEFAULT_CJCJ),
        help="Path to cjcj repository root (default: $CJCJ_ROOT or /root/cj_build/wt_010_cjcj)",
    )
    args = parser.parse_args()
    cjcj_root = Path(args.cjcj).resolve()
    if not cjcj_root.is_dir():
        raise SystemExit(f"ERROR: CJCJ_ROOT directory does not exist: {cjcj_root}")

    t_start = time.monotonic()
    print(f"=== Spec Ch12 (Exceptions) & Ch15 (Concurrency) Formal Verification Suite ===")
    check_anchors(cjcj_root)
    run_tlc()
    run_python_bfs()
    run_smt()
    audit_cjcj_against_spec(cjcj_root)
    total_s = time.monotonic() - t_start
    print(f"=== ALL CHECKS PASSED in {total_s:.2f}s (exit 0) ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
