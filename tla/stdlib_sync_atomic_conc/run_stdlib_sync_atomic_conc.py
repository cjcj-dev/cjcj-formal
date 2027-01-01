#!/usr/bin/env python3
"""Formal verification runner for Cangjie std.sync and std.concurrent.

Pure-algorithmic verification (never compiles or executes stdlib):
  1. Validates source anchors in anchors.json against --stdlib / STDLIB_ROOT.
  2. Runs exhaustive Python BFS of StdlibSyncConc (clean + 8 negative controls).
  3. Runs Z3 SMT proofs and counterexample witnesses (check_stdlib_sync_conc_smt.py).
  4. Runs real TLC via TLC_HOME (when available), cross-checking exact BFS
     distinct state count and all 8 negative controls.
  5. Reports verified stdlib concurrency/safety defects as non-blocking [FIND]
     entries with exact file:line anchors.
"""
import argparse
from collections import deque
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
DEFAULT_STDLIB = "repos/cjcj-std"
MODEL = "StdlibSyncConc"

CONTROLS = {
    "CheckShareOverflow": "RWShareConsistent",
    "GuardWriterExcl": "RWMutualExclusion",
    "UseFinallyWaiters": "RWWaitersExact",
    "RecheckPredOnTimeout": "WaitUntilNoFalseTimeout",
    "ClampSemRelease": "SemPermitBounds",
    "DekkerHasWaiters": "SyncListNoLostWakeup",
    "ExactCancelCount": "TimerCancelCountValid",
    "TGSpawnRollback": "ThreadGroupAccounting",
}


def require(cond, msg):
    if not cond:
        raise AssertionError(msg)


def check_anchors(stdlib_root: Path):
    data = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    require(data.get("repo") == "cangjie-runtime", f"unexpected repo: {data.get('repo')}")
    sources = {}
    for entry in data["anchors"]:
        require(entry.get("repo") == "cangjie-runtime", f"unexpected anchor repo: {entry}")
        rel = entry["file"]
        full = stdlib_root / rel
        require(full.is_file(), f"missing source file: {full}")
        src = sources[rel] = full.read_text(encoding="utf-8")
        for sym in entry["symbols"]:
            require(re.search(r"\b" + re.escape(sym) + r"\b", src), f"missing symbol {sym} in {rel}")
        for pat in entry.get("patterns", []):
            require(re.search(pat, src), f"missing pattern {pat} in {rel}")
    print(f"[PASS] anchors ({len(data['anchors'])} files verified under {stdlib_root})", flush=True)
    return sources


# =============================================================================
# Exact Python BFS mirror of StdlibSyncConc.tla
# =============================================================================
def bfs_initial_states():
    # Tuple layout matches StdlibSyncConc.tla variables exactly:
    # (mode,
    #  rwFair, rwShare, rwWrite, rwOwner, rwHold, rwWaitW, rwPc, rwWrapFault,
    #  monOwner, monDepth, monSaved, condPred, condPc, noNotified, noAbandoned,
    #  semCount, semWaiters, semPc, cntVal, cntHasWaiters, cntWaiterPc, cntNotifPc,
    #  tmLoc, tmEnabled, tmCancelCnt, tgInFlight, tgQueued, tgUnconsumed)
    idle_rw = (False, 0, 0, 0, (0, 0), 0, ("idle", "idle"), False)
    idle_mon = (0, 0, (0, 0), False, ("idle", "idle"), False, False)
    idle_sc = (2, 0, ("idle", "idle"), 2, False, "idle", "n_idle")
    idle_tm = (("queue", "queue"), (True, True), 0, 0, 0, 0)

    inits = []
    for fair in (False, True):
        inits.append(("rwlock", fair, 0, 0, 0, (0, 0), 0, ("idle", "idle"), False) + idle_mon + idle_sc + idle_tm)
    inits.append(("monitor_cond",) + idle_rw + idle_mon + idle_sc + idle_tm)
    inits.append(("sem_counter",) + idle_rw + idle_mon + idle_sc + idle_tm)
    inits.append(("timer_tg",) + idle_rw + idle_mon + idle_sc + idle_tm)
    return inits


def set_idx(tup, idx, val):
    lst = list(tup)
    lst[idx] = val
    return tuple(lst)


def bfs_check_invariants(s):
    (mode,
     rwFair, rwShare, rwWrite, rwOwner, rwHold, rwWaitW, rwPc, rwWrapFault,
     monOwner, monDepth, monSaved, condPred, condPc, noNotified, noAbandoned,
     semCount, semWaiters, semPc, cntVal, cntHasWaiters, cntWaiterPc, cntNotifPc,
     tmLoc, tmEnabled, tmCancelCnt, tgInFlight, tgQueued, tgUnconsumed) = s

    if mode == "rwlock":
        if rwWrite > 0:
            if rwOwner not in (1, 2):
                return "RWMutualExclusion"
            for t in (1, 2):
                if t != rwOwner and rwHold[t - 1] != 0:
                    return "RWMutualExclusion"
        if rwWrapFault or rwShare != rwHold[0] + rwHold[1]:
            return "RWShareConsistent"
        if rwWaitW != sum(1 for p in rwPc if p == "w_wait"):
            return "RWWaitersExact"
    elif mode == "monitor_cond":
        if noNotified and noAbandoned:
            return "NotifyOnceExclusive"
        if condPc[0] == "done_false" and condPred:
            return "WaitUntilNoFalseTimeout"
    elif mode == "sem_counter":
        if not (0 <= semCount <= 2):
            return "SemPermitBounds"
        if not (0 <= cntVal <= 2):
            return "CounterBounds"
        if cntVal == 0 and cntNotifPc == "n_done" and cntWaiterPc == "parked":
            return "SyncListNoLostWakeup"
    elif mode == "timer_tg":
        expected_cancelled = sum(1 for i in (0, 1) if tmLoc[i] in ("queue", "heap") and not tmEnabled[i])
        if tmCancelCnt < 0 or tmCancelCnt != expected_cancelled:
            return "TimerCancelCountValid"
        if tgUnconsumed != tgInFlight + tgQueued:
            return "ThreadGroupAccounting"
    return None


def bfs_next_states(s, flags):
    (mode,
     rwFair, rwShare, rwWrite, rwOwner, rwHold, rwWaitW, rwPc, rwWrapFault,
     monOwner, monDepth, monSaved, condPred, condPc, noNotified, noAbandoned,
     semCount, semWaiters, semPc, cntVal, cntHasWaiters, cntWaiterPc, cntNotifPc,
     tmLoc, tmEnabled, tmCancelCnt, tgInFlight, tgQueued, tgUnconsumed) = s

    rw_tail = s[9:]
    out = []

    if mode == "rwlock":
        for t in (1, 2):
            ti = t - 1
            # RWReadLockReent
            if rwPc[ti] == "idle" and ((rwOwner == t and rwWrite > 0) or rwHold[ti] > 0):
                if rwShare < 2:
                    out.append((mode, rwFair, rwShare + 1, rwWrite, rwOwner,
                                set_idx(rwHold, ti, rwHold[ti] + 1), rwWaitW, rwPc, rwWrapFault) + rw_tail)
                elif not flags["CheckShareOverflow"]:
                    out.append((mode, rwFair, 0, rwWrite, rwOwner, rwHold, rwWaitW, rwPc, True) + rw_tail)
            # RWReadLockFresh
            if rwPc[ti] == "idle" and rwOwner != t and rwHold[ti] == 0:
                if ((not flags["GuardWriterExcl"]) or rwWrite == 0) and ((not rwFair) or rwWaitW == 0) and rwShare < 2:
                    out.append((mode, rwFair, rwShare + 1, rwWrite, rwOwner,
                                set_idx(rwHold, ti, 1), rwWaitW, rwPc, rwWrapFault) + rw_tail)
                if rwWrite > 0 or (rwFair and rwWaitW > 0):
                    out.append((mode, rwFair, rwShare, rwWrite, rwOwner,
                                rwHold, rwWaitW, set_idx(rwPc, ti, "r_wait"), rwWrapFault) + rw_tail)
            # RWReadUnlock
            if rwPc[ti] == "idle" and rwHold[ti] > 0 and rwShare > 0:
                n_hold = set_idx(rwHold, ti, rwHold[ti] - 1)
                if rwOwner != t and rwShare == 1:
                    n_pc = tuple("idle" if p == "w_wait" else p for p in rwPc)
                    out.append((mode, rwFair, rwShare - 1, rwWrite, rwOwner, n_hold, 0, n_pc, rwWrapFault) + rw_tail)
                else:
                    out.append((mode, rwFair, rwShare - 1, rwWrite, rwOwner, n_hold, rwWaitW, rwPc, rwWrapFault) + rw_tail)
            # RWWriteLockReent
            if rwPc[ti] == "idle" and rwOwner == t and 0 < rwWrite < 2:
                out.append((mode, rwFair, rwShare, rwWrite + 1, rwOwner, rwHold, rwWaitW, rwPc, rwWrapFault) + rw_tail)
            # RWWriteLockFresh
            if rwPc[ti] == "idle" and rwOwner != t and rwHold[ti] == 0:
                if rwWrite == 0 and rwShare == 0:
                    out.append((mode, rwFair, rwShare, 1, t, rwHold, rwWaitW, rwPc, rwWrapFault) + rw_tail)
                if rwWrite == 0 and rwShare > 0:
                    out.append((mode, rwFair, rwShare, rwWrite, rwOwner,
                                rwHold, rwWaitW + 1, set_idx(rwPc, ti, "w_wait"), rwWrapFault) + rw_tail)
                    if not flags["UseFinallyWaiters"] and rwWaitW < 2:
                        out.append((mode, rwFair, rwShare, rwWrite, rwOwner,
                                    rwHold, rwWaitW + 1, rwPc, rwWrapFault) + rw_tail)
            # RWWriteUnlock
            if rwPc[ti] == "idle" and rwOwner == t and rwWrite > 0:
                if rwWrite > 1:
                    out.append((mode, rwFair, rwShare, rwWrite - 1, rwOwner, rwHold, rwWaitW, rwPc, rwWrapFault) + rw_tail)
                elif rwShare > 0:
                    n_pc = tuple("idle" if p == "r_wait" else p for p in rwPc)
                    out.append((mode, rwFair, rwShare, 0, 0, rwHold, rwWaitW, n_pc, rwWrapFault) + rw_tail)
                else:
                    n_pc = tuple("idle" if p in ("r_wait", "w_wait") else p for p in rwPc)
                    out.append((mode, rwFair, rwShare, 0, 0, rwHold, 0, n_pc, rwWrapFault) + rw_tail)

    elif mode == "monitor_cond":
        pre = s[:9]
        post = s[16:]
        for t in (1, 2):
            ti = t - 1
            if condPc[ti] == "idle":
                if monOwner == 0:
                    out.append(pre + (t, 1, monSaved, condPred, condPc, noNotified, noAbandoned) + post)
                elif monOwner == t and monDepth < 2:
                    out.append(pre + (t, monDepth + 1, monSaved, condPred, condPc, noNotified, noAbandoned) + post)
                if monOwner == t and monDepth > 0:
                    if monDepth == 1:
                        out.append(pre + (0, 0, monSaved, condPred, condPc, noNotified, noAbandoned) + post)
                    else:
                        out.append(pre + (t, monDepth - 1, monSaved, condPred, condPc, noNotified, noAbandoned) + post)
        # CondEnterWait
        if monOwner == 1 and monDepth > 0 and condPc[0] == "idle" and not condPred and not noNotified and not noAbandoned:
            out.append(pre + (0, 0, set_idx(monSaved, 0, monDepth), condPred,
                              set_idx(condPc, 0, "waiting"), noNotified, noAbandoned) + post)
        # CondSignalByT2
        if monOwner == 2 and not condPred:
            if condPc[0] == "waiting" and not noNotified and not noAbandoned:
                out.append(pre + (monOwner, monDepth, monSaved, True,
                                  set_idx(condPc, 0, "notified"), True, noAbandoned) + post)
            else:
                out.append(pre + (monOwner, monDepth, monSaved, True, condPc, noNotified, noAbandoned) + post)
        # CondTimeoutT1
        if condPc[0] == "waiting" and not noNotified and not noAbandoned:
            out.append(pre + (monOwner, monDepth, monSaved, condPred,
                              set_idx(condPc, 0, "timed_out"), noNotified, True) + post)
        # CondReacquireT1
        if monOwner == 0 and condPc[0] in ("notified", "timed_out"):
            if condPc[0] == "notified":
                nxt_pc = "done_true" if condPred else "idle"
            else:
                nxt_pc = "done_true" if (flags["RecheckPredOnTimeout"] and condPred) else "done_false"
            out.append(pre + (1, monSaved[0], set_idx(monSaved, 0, 0), condPred,
                              set_idx(condPc, 0, nxt_pc), noNotified, noAbandoned) + post)

    elif mode == "sem_counter":
        pre = s[:16]
        post = s[23:]
        # SemAcquire
        for t in (1, 2):
            ti = t - 1
            if semPc[ti] == "idle":
                for amt in (1, 2):
                    if semCount >= amt:
                        out.append(pre + (semCount - amt, semWaiters, semPc, cntVal, cntHasWaiters, cntWaiterPc, cntNotifPc) + post)
                if semCount == 0 and semWaiters < 2:
                    out.append(pre + (semCount, semWaiters + 1, set_idx(semPc, ti, "wait"),
                                      cntVal, cntHasWaiters, cntWaiterPc, cntNotifPc) + post)
        # SemRelease
        for amt in (1, 2):
            if flags["ClampSemRelease"]:
                nc = 2 if amt > 2 - semCount else semCount + amt
                ok = True
            else:
                ok = semCount < 3
                nc = semCount + amt
            if ok:
                if semWaiters > 0:
                    out.append(pre + (nc, 0, ("idle", "idle"), cntVal, cntHasWaiters, cntWaiterPc, cntNotifPc) + post)
                else:
                    out.append(pre + (nc, semWaiters, semPc, cntVal, cntHasWaiters, cntWaiterPc, cntNotifPc) + post)
        # CntWaitOuterCheck
        if cntWaiterPc == "idle" and cntVal > 0:
            out.append(pre + (semCount, semWaiters, semPc, cntVal, cntHasWaiters, "checked_pred", cntNotifPc) + post)
        # CntWaitLockCheck
        if cntWaiterPc == "checked_pred":
            if flags["DekkerHasWaiters"]:
                if cntVal > 0:
                    out.append(pre + (semCount, semWaiters, semPc, cntVal, True, "parked", cntNotifPc) + post)
                else:
                    out.append(pre + (semCount, semWaiters, semPc, cntVal, False, "woken", cntNotifPc) + post)
            else:
                out.append(pre + (semCount, semWaiters, semPc, cntVal, cntHasWaiters, "parked", cntNotifPc) + post)
        # CntDecStep
        if cntNotifPc == "n_idle" and cntVal > 0:
            n_np = "n_check_flag" if cntVal == 1 else "n_idle"
            out.append(pre + (semCount, semWaiters, semPc, cntVal - 1, cntHasWaiters, cntWaiterPc, n_np) + post)
        # CntNotifyCheck
        if cntNotifPc == "n_check_flag":
            if cntHasWaiters:
                n_wp = "woken" if cntWaiterPc == "parked" else cntWaiterPc
                out.append(pre + (semCount, semWaiters, semPc, cntVal, False, n_wp, "n_done") + post)
            else:
                out.append(pre + (semCount, semWaiters, semPc, cntVal, cntHasWaiters, cntWaiterPc, "n_done") + post)

    elif mode == "timer_tg":
        pre = s[:23]
        for i in (0, 1):
            # TmConsume
            if tmLoc[i] == "queue":
                out.append(pre + (set_idx(tmLoc, i, "heap"), tmEnabled, tmCancelCnt, tgInFlight, tgQueued, tgUnconsumed))
            # TmFire
            if tmLoc[i] == "heap" and tmEnabled[i]:
                out.append(pre + (set_idx(tmLoc, i, "running"), tmEnabled, tmCancelCnt, tgInFlight, tgQueued, tgUnconsumed))
            # TmPollCancelled
            if tmLoc[i] == "heap" and not tmEnabled[i]:
                nc = (tmCancelCnt - 1 if tmCancelCnt > 0 else 0) if flags["ExactCancelCount"] else (tmCancelCnt - 1)
                out.append(pre + (set_idx(tmLoc, i, "done"), tmEnabled, nc, tgInFlight, tgQueued, tgUnconsumed))
            # TmFinishOrReload
            if tmLoc[i] == "running":
                if tmEnabled[i]:
                    out.append(pre + (set_idx(tmLoc, i, "queue"), tmEnabled, tmCancelCnt, tgInFlight, tgQueued, tgUnconsumed))
                out.append(pre + (set_idx(tmLoc, i, "done"), tmEnabled, tmCancelCnt, tgInFlight, tgQueued, tgUnconsumed))
            # TmCancel
            if tmEnabled[i]:
                n_en = set_idx(tmEnabled, i, False)
                if flags["ExactCancelCount"]:
                    nc = tmCancelCnt + 1 if tmLoc[i] in ("queue", "heap") else tmCancelCnt
                else:
                    nc = tmCancelCnt + 1
                out.append(pre + (tmLoc, n_en, nc, tgInFlight, tgQueued, tgUnconsumed))
        # TmClearCancelled
        if any(tmLoc[i] == "heap" and not tmEnabled[i] for i in (0, 1)):
            n_loc = tuple("done" if (tmLoc[i] == "heap" and not tmEnabled[i]) else tmLoc[i] for i in (0, 1))
            if flags["ExactCancelCount"]:
                nc = sum(1 for i in (0, 1) if tmLoc[i] == "queue" and not tmEnabled[i])
            else:
                nc = 0
            out.append(pre + (n_loc, tmEnabled, nc, tgInFlight, tgQueued, tgUnconsumed))
        # TGLaunch
        if tgInFlight + tgQueued < 2:
            out.append(pre + (tmLoc, tmEnabled, tmCancelCnt, tgInFlight + 1, tgQueued, tgUnconsumed + 1))
            if not flags["TGSpawnRollback"]:
                out.append(pre + (tmLoc, tmEnabled, tmCancelCnt, tgInFlight, tgQueued, tgUnconsumed + 1))
        # TGComplete
        if tgInFlight > 0:
            out.append(pre + (tmLoc, tmEnabled, tmCancelCnt, tgInFlight - 1, tgQueued + 1, tgUnconsumed))
        # TGConsume
        if tgQueued > 0 and tgUnconsumed > 0:
            out.append(pre + (tmLoc, tmEnabled, tmCancelCnt, tgInFlight, tgQueued - 1, tgUnconsumed - 1))

    return out


def run_bfs(mutant=None):
    flags = {k: True for k in CONTROLS}
    if mutant:
        flags[mutant] = False
    inits = bfs_initial_states()
    visited = set(inits)
    q = deque(inits)
    for st in inits:
        viol = bfs_check_invariants(st)
        if viol is not None:
            return len(visited), viol
    while q:
        cur = q.popleft()
        for nxt in bfs_next_states(cur, flags):
            if nxt in visited:
                continue
            visited.add(nxt)
            viol = bfs_check_invariants(nxt)
            if viol is not None:
                return len(visited), viol
            q.append(nxt)
    return len(visited), None


# =============================================================================
# Real TLC runner (uses TLC_HOME if available)
# =============================================================================
def find_tlc_tools():
    jar_env = os.environ.get("TLA2TOOLS_JAR")
    candidates = [Path(jar_env)] if jar_env else [
        Path((os.getenv("TLC_JAR") or os.getenv("TLA2TOOLS_JAR") or "tla2tools.jar")),
        HERE / "tla2tools.jar",
        Path("/usr/local/lib/tla2tools.jar"),
        Path("/usr/share/java/tla2tools.jar"),
        Path("/opt/tla2tools.jar"),
        Path((os.getenv("TLC_JAR") or os.getenv("TLA2TOOLS_JAR") or "tla2tools.jar")),
    ]
    jar = next((p.resolve() for p in candidates if p.is_file()), None)
    if jar is None:
        return None
    java = os.environ.get("JAVA") or shutil.which("java")
    if not java:
        java = next(
            (
                str(p)
                for p in (
                    jar.parent / "jre/bin/java",
                    Path((os.getenv("JAVA") or shutil.which("java") or "java")),
                    Path(os.environ.get("JAVA_HOME", "/usr/lib/jvm/default-java")) / "bin/java",
                )
                if os.access(p, os.X_OK)
            ),
            None,
        )
    if not java:
        return None
    return str(Path(java).resolve()), str(jar)


def run_tlc(tools, bfs_count, mutant=None, expected_inv=None):
    java, jar = tools
    cfg_text = (HERE / f"{MODEL}.cfg").read_text(encoding="utf-8")
    if mutant:
        cfg_text, n = re.subn(rf"\b{mutant}\s*=\s*TRUE\b", f"{mutant} = FALSE", cfg_text)
        require(n == 1, f"missing control switch {mutant} in {MODEL}.cfg")
    with TemporaryDirectory(dir=HERE) as tmp:
        shutil.copyfile(HERE / f"{MODEL}.tla", Path(tmp, f"{MODEL}.tla"))
        Path(tmp, f"{MODEL}.cfg").write_text(cfg_text, encoding="utf-8")
        cmd = [
            java, "-XX:-UsePerfData", "-XX:+UseParallelGC", "-Xmx512m",
            f"-Djava.io.tmpdir={tmp}", f"-Duser.home={tmp}",
            "-cp", jar, "tlc2.TLC", "-workers", "1", "-deadlock",
            "-metadir", "meta", MODEL,
        ]
        p = subprocess.run(
            cmd, cwd=tmp, env=dict(os.environ, HOME=tmp, TMPDIR=tmp),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, timeout=60,
        )
    if mutant:
        ok = p.returncode == 12 and f"Invariant {expected_inv} is violated" in p.stdout
        require(ok, f"TLC mutant {mutant}=FALSE expected violation {expected_inv}, rc={p.returncode}\n{p.stdout}")
        print(f"[PASS] TLC control {mutant}=FALSE violates {expected_inv}", flush=True)
    else:
        totals = re.findall(r"([\d,]+) distinct states found, 0 states left", p.stdout)
        require(
            p.returncode == 0 and "No error has been found" in p.stdout and totals,
            f"TLC clean run failed rc={p.returncode}\n{p.stdout}",
        )
        tlc_count = int(totals[-1].replace(",", ""))
        require(
            tlc_count == bfs_count,
            f"TLC distinct state count ({tlc_count}) != Python BFS ({bfs_count})",
        )
        print(f"[PASS] TLC {MODEL} clean: {tlc_count} distinct states (exact match with Python BFS)", flush=True)


# =============================================================================
# Source-level defect audit (non-blocking [FIND] with exact file:line)
# =============================================================================
def line_of(src: str, pattern: str):
    m = re.search(pattern, src)
    if not m:
        return None
    return src[: m.start()].count("\n") + 1


def audit_findings(sources: dict):
    findings = []

    rw_path = "stdlib/libs/std/sync/reentrant_read_write_mutex.cj"
    rw_src = sources[rw_path]
    # FIND 1: incShareCount() lacks MAX_SHARE_COUNT overflow guard
    ln = line_of(rw_src, r"private func incShareCount\(\)")
    if ln and "MAX_SHARE_COUNT" not in rw_src:
        findings.append((
            f"{rw_path}:{ln}",
            "ReadWriteLockImpl.incShareCount() calls state.fetchAdd(SHARE_UNIT) with no 32-bit "
            "MAX_SHARE_COUNT bound check (unlike incWriteCount/MAX_WRITE_COUNT); at shareCount == 0xFFFFFFFF "
            "the upper 32-bit count wraps to 0 while hold.count > 0, breaking RW mutual exclusion "
            "(proved by Z3 rwlock_unguarded_inc_share_wrap_witness and TLA+ CheckShareOverflow=FALSE).",
        ))

    # FIND 2: waitingWriters.fetchAdd(1) ... fetchSub(1) has no try/finally & LIFO SyncList fairness gap
    ln_ww = line_of(rw_src, r"waitingWriters\.fetchAdd\(1\)")
    if ln_ww:
        win = rw_src.splitlines()[ln_ww - 1 : ln_ww + 5]
        if not any("finally" in s for s in win):
            findings.append((
                f"{rw_path}:{ln_ww}",
                "ReadWriteLockImpl.writeLock() Case 4 increments waitingWriters without try/finally around "
                "writerSyncList.waitIf(...); an exception inside waitIf permanently leaks waitingWriters > 0 "
                "and deadlocks fair-mode readers (TLA+ UseFinallyWaiters=FALSE). Moreover, waitingWriters is "
                "decremented before the acquire CAS (and not incremented in Case 3), while SyncList "
                "(sync_list.cj) is LIFO rather than FIFO, permitting reader barging and writer starvation in fair mode.",
            ))

    # FIND 3: Condition.waitUntil(predicate, timeout) returns false on timeout without re-checking predicate()
    mx_path = "stdlib/libs/std/sync/mutex_cjnative.cj"
    mx_src = sources[mx_path]
    ln_mx = line_of(mx_src, r"let success = monitorWait\(monitor, timeoutNanos - spentTime\)")
    if ln_mx and re.search(r"if \(!success\)\s*\{\s*// timeout\s*\n\s*return false", mx_src):
        findings.append((
            f"{mx_path}:{ln_mx}",
            "MutexCondition.waitUntil(predicate, timeout) immediately returns false when monitorWait times out "
            "without re-evaluating predicate() under the re-acquired lock; a concurrent state update before "
            "re-acquiring the mutex causes a false-negative timeout (TLA+ RecheckPredOnTimeout=FALSE).",
        ))

    rwl_path = "stdlib/libs/std/sync/read_write_lock.cj"
    rwl_src = sources[rwl_path]
    ln_rwl = line_of(rwl_src, r"let success = wait\(timeout: timeout - spentTime\)")
    if ln_rwl and re.search(r"if \(!success\)\s*\{\s*// timeout\s*\n\s*return false", rwl_src):
        findings.append((
            f"{rwl_path}:{ln_rwl}",
            "ReadWriteLockCondition.waitUntil(predicate, timeout) immediately returns false on timeout "
            "without re-checking predicate() under the re-acquired write lock (same lost-predicate defect "
            "as MutexCondition.waitUntil), and waitUntil omits checkNoReadLockHeld() when predicate() is initially true.",
        ))

    # FIND 4: TimerScheduler.cancelCount negative underflow & leak across cancel/schedule/clearCancelledTimers
    tm_path = "stdlib/libs/std/sync/timer.cj"
    tm_src = sources[tm_path]
    ln_clr = line_of(tm_src, r"cancelCount\.store\(0\)")
    ln_sub = line_of(tm_src, r"cancelCount\.fetchSub\(1\)")
    ln_can = line_of(tm_src, r"scheduler\.addCancelCount\(\)")
    if ln_clr and ln_sub and ln_can:
        findings.append((
            f"{tm_path}:{ln_clr}",
            f"TimerScheduler.cancelCount race & underflow (cancel at :{ln_can}, poll fetchSub at :{ln_sub}, "
            f"clearCancelledTimers store(0) at :{ln_clr}): cancelling a completed/running timer or racing "
            "cancel() with schedule() leaks +1, while clearCancelledTimers() zeroes cancelCount while "
            "cancelled timers remain in TimerQueue; later polling them drives cancelCount < 0 and suppresses "
            "heap compaction (proved by TLA+ ExactCancelCount=FALSE).",
        ))

    # FIND 5: skipStyleTick off-by-one duplicate immediate firing at exact interval multiples
    ln_skip = line_of(tm_src, r"while \(scheduledTick < currentTime\)")
    if ln_skip:
        findings.append((
            f"{tm_path}:{ln_skip}",
            "skipStyleTick() uses `while (scheduledTick < currentTime)` then sets "
            "`previousTick.value = scheduledTick - interval` and returns Duration.Zero; whenever "
            "currentTime == previousTick + k*interval (k >= 2), scheduledTick == currentTime leaves "
            "previousTick = currentTime - interval, causing the immediate follow-up tick to also return "
            "Duration.Zero (duplicate tick; proved by Z3 timer_skip_style_exact_multiple_dup_tick_witness). "
            "Also spins O(gap/interval) instead of O(1) division.",
        ))

    # FIND 6: TimerScheduler.getScheduler(Int64.Min) negation overflow & Timer deadline catch overflow
    ln_gs = line_of(tm_src, r"schedulers\[\(0 - id\) % SCHEDULER_COUNT\]")
    if ln_gs:
        findings.append((
            f"{tm_path}:{ln_gs}",
            "TimerScheduler.getScheduler(id) computes `(0 - id) % SCHEDULER_COUNT` for id < 0, which "
            "overflows Int64 when id == Int64.Min (proved by Z3 timer_get_scheduler_i64_min_overflow_witness).",
        ))

    ln_fb = line_of(tm_src, r"this\.endTime = MonoTime\.now\(\) \+ realDelay / 2")
    if ln_fb:
        findings.append((
            f"{tm_path}:{ln_fb}",
            "Timer.init / Timer.reload arithmetic-overflow catch fallback computes `MonoTime.now() + realDelay / 2`, "
            "silently halving large delays and still throwing an uncaught ArithmeticException when "
            "MonoTime.now() > Int64.Max - realDelay / 2 (proved by Z3 timer_deadline_fallback_still_overflows_witness).",
        ))

    # FIND 7: TimerScheduler.schedule() calls execute(timer) before heap.poll()
    ln_ex = line_of(tm_src, r"execute\(timer\)\s*\n\s*heap\.poll\(\)")
    if ln_ex:
        findings.append((
            f"{tm_path}:{ln_ex}",
            "TimerScheduler.schedule() spawns the task via execute(timer) before removing it with heap.poll(); "
            "a fast periodic task can call timer.reload() and mutate timer.endTime while timer still occupies heap[0].",
        ))

    # FIND 8: ThreadGroup.launch() increments unconsumed before spawn with no rollback + concurrent nextResult TOCTOU
    tg_path = "stdlib/libs/std/concurrent/thread_group.cj"
    tg_src = sources[tg_path]
    ln_tg = line_of(tg_src, r"unconsumed\.fetchAdd\(1\)\s*\n\s*let future = spawn")
    if ln_tg:
        findings.append((
            f"{tg_path}:{ln_tg}",
            "ThreadGroup.launch() executes unconsumed.fetchAdd(1) before spawn with no exception rollback; "
            "if spawn fails, threadScope's catch calls silentWaitForAll() which blocks forever on completed.remove() "
            "(TLA+ TGSpawnRollback=FALSE). Also nextResult() check-then-act on unconsumed wraps UInt64 under "
            "concurrent consumption (Z3 thread_group_concurrent_next_underflow_witness).",
        ))

    # FIND 9: SyncList LIFO queue order in fair ReadWriteLock
    sl_path = "stdlib/libs/std/sync/sync_list.cj"
    sl_src = sources[sl_path]
    ln_sl = line_of(sl_src, r"node\.next = head")
    if ln_sl and re.search(r"while \(let Some\(current\) <- head\)", sl_src):
        findings.append((
            f"{sl_path}:{ln_sl}",
            "SyncList.addWaiter() pushes to head and notifyOne() pops from head (LIFO stack rather than FIFO queue), "
            "so ReadWriteLock(fair: true) wakes waiting writers in reverse arrival order, allowing writer starvation.",
        ))

    for loc, desc in findings:
        print(f"[FIND] {loc} - {desc}", flush=True)
    print(f"[INFO] Total non-blocking findings reported: {len(findings)}", flush=True)
    return findings


def main():
    t0 = monotonic()
    ap = argparse.ArgumentParser(description="Formal verification suite for std.sync & std.concurrent")
    ap.add_argument(
        "--stdlib",
        default=os.environ.get("STDLIB_ROOT", DEFAULT_STDLIB),
        help=f"Path to stdlib repo root (default: $STDLIB_ROOT or {DEFAULT_STDLIB})",
    )
    args = ap.parse_args()
    stdlib_root = Path(args.stdlib).resolve()

    # 1. Source anchors
    sources = check_anchors(stdlib_root)

    # 2. Python BFS (clean + negative controls)
    bfs_count, viol = run_bfs(mutant=None)
    require(viol is None, f"BFS clean run violated {viol}")
    print(f"[PASS] BFS {MODEL} clean: {bfs_count} distinct states, 0 invariant violations", flush=True)
    for switch, expected_inv in CONTROLS.items():
        _, m_viol = run_bfs(mutant=switch)
        require(
            m_viol == expected_inv,
            f"BFS control {switch}=FALSE expected {expected_inv}, got {m_viol}",
        )
        print(f"[PASS] BFS control {switch}=FALSE violates {expected_inv}", flush=True)

    # 3. Z3 SMT verification
    subprocess.run(
        [sys.executable, "-B", str(HERE / "check_stdlib_sync_conc_smt.py")],
        cwd=HERE,
        check=True,
    )

    # 4. Real TLC verification + exact state count cross-check + negative controls
    tools = find_tlc_tools()
    if tools:
        run_tlc(tools, bfs_count)
        for switch, expected_inv in CONTROLS.items():
            run_tlc(tools, bfs_count, mutant=switch, expected_inv=expected_inv)
    else:
        print("[SKIP] TLC unavailable (set TLA2TOOLS_JAR / JAVA or install TLC_HOME)", flush=True)

    # 5. Non-blocking source defect findings
    audit_findings(sources)

    elapsed = monotonic() - t0
    require(elapsed < 30.0, f"suite exceeded 30s budget: {elapsed:.2f}s")
    print(f"[PASS] stdlib_sync_atomic_conc verified in {elapsed:.2f}s", flush=True)


if __name__ == "__main__":
    main()
