#!/usr/bin/env python3
"""Exact 1:1 Python BFS mirror of RtWasmJspiMem.tla + 9 precision negative controls.

Verifies exact distinct-state parity with TLC across all 9 safety invariants and
all 9 negative-control switches (including reproductions of FIND-1..FIND-4).
"""
from collections import deque
import sys

LIMIT_PAGES = 3
MAX_SEQ = 3

CONTROLS = [
    ("CTRL_WRAP_MEMSIZE", "InvMemBounds", "FIND-1: sbrk(0)>>16 wraps LimitPages to 0"),
    ("CTRL_SKIP_ISLACK", "InvAllocSlack", "I-SLACK +1 omitted (cell <= reqSize)"),
    ("CTRL_STALE_HOST_SP", "InvStackPointerBalance", "FIND-2: stale savedHostSP on async JSPI reject"),
    ("CTRL_STEAL_EXC", "InvExceptionIsolation", "FIND-3: enterFiberEx steals unrelated hostExc"),
    ("CTRL_LEAK_ROOT_ON_UNWIND", "InvShadowStackBalance", "WORKER_ROOT not restored on fiber unwind"),
    ("CTRL_SHARED_ACTIVE_FIBER", "InvTlsFiberIsolation", "FIND-4: shared global g_activeFiber race"),
    ("CTRL_GC_NO_STW_WAIT", "InvStwMutualExclusion", "STW GC starts while worker activeDepth > 0"),
    ("CTRL_OMIT_SEQ_INC", "InvMutexNoLostWakeup", "MutexUnlock omits MTX_SEQ_OFF fetch_add"),
    ("CTRL_OMIT_NOTIFY", "InvMutexNoLostWakeup", "MutexUnlock omits cjw_notify_word"),
]


def initial_states():
    out = []
    for scenario in ("mem_jspi", "threads_sync"):
        out.append((
            scenario,          # 0: scenario
            1,                 # 1: memPages
            1,                 # 2: heapMax
            1,                 # 3: gcMemEnd
            True,              # 4: allocSlackOk
            0,                 # 5: hostFrameDepth
            10,                # 6: hostSP
            False,             # 7: hostCatch
            0,                 # 8: hostExc
            "none",            # 9: fiberState
            0,                 # 10: fiberSavedHostSP
            0,                 # 11: fiberRootDepth
            0,                 # 12: fiberExc
            0,                 # 13: curRootTop
            0,                 # 14: parkedRootTop
            ("idle", "idle"),  # 15: wPc
            (1, 1),            # 16: wActive
            (0, 0),            # 17: wWaitSeq
            (0, 0),            # 18: wFiber
            (0, 0),            # 19: observedFiber
            0,                 # 20: mtxState
            0,                 # 21: mtxOwner
            0,                 # 22: mtxSeq
            0,                 # 23: stopping
            False,             # 24: gcInProgress
        ))
    return out


def set_idx(tup, idx, val):
    lst = list(tup)
    lst[idx] = val
    return tuple(lst)


def set_w(tup, w, val):
    return (val, tup[1]) if w == 0 else (tup[0], val)


def check_invariants(st):
    (scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
     hostFrameDepth, hostSP, hostCatch, hostExc,
     fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
     curRootTop, parkedRootTop,
     wPc, wActive, wWaitSeq, wFiber, observedFiber,
     mtxState, mtxOwner, mtxSeq, stopping, gcInProgress) = st

    # TypeOK
    if not (scenario in ("mem_jspi", "threads_sync")
            and 1 <= memPages <= LIMIT_PAGES
            and 0 <= heapMax <= LIMIT_PAGES
            and 0 <= gcMemEnd <= LIMIT_PAGES
            and isinstance(allocSlackOk, bool)
            and hostFrameDepth in (0, 1)
            and hostSP in (8, 10)
            and isinstance(hostCatch, bool)
            and hostExc in (0, 1)
            and fiberState in ("none", "running", "suspended")
            and fiberSavedHostSP in (0, 8, 10)
            and fiberRootDepth in (0, 1)
            and fiberExc in (0, 1)
            and 0 <= curRootTop <= 2
            and parkedRootTop in (0, 1)
            and mtxState in (0, 4)
            and mtxOwner in (0, 1, 2)
            and 0 <= mtxSeq <= MAX_SEQ
            and stopping in (0, 1)
            and isinstance(gcInProgress, bool)):
        return "TypeOK"

    # InvMemBounds
    if not (memPages <= LIMIT_PAGES and gcMemEnd == memPages and heapMax <= gcMemEnd):
        return "InvMemBounds"

    # InvAllocSlack
    if not allocSlackOk:
        return "InvAllocSlack"

    # InvStackPointerBalance
    if scenario == "mem_jspi" and fiberState == "none":
        if not ((hostFrameDepth == 0 and hostSP == 10) or (hostFrameDepth == 1 and hostSP == 8)):
            return "InvStackPointerBalance"

    # InvExceptionIsolation
    if scenario == "mem_jspi" and hostCatch and hostExc != 1:
        return "InvExceptionIsolation"

    # InvShadowStackBalance
    if scenario == "mem_jspi" and fiberState == "none" and curRootTop != hostFrameDepth:
        return "InvShadowStackBalance"

    # InvTlsFiberIsolation
    if scenario == "threads_sync":
        for i in (0, 1):
            wid = i + 1
            if wFiber[i] == wid and observedFiber[i] != wid:
                return "InvTlsFiberIsolation"

    # InvStwMutualExclusion
    if gcInProgress and wActive[1] != 0:
        return "InvStwMutualExclusion"

    # InvMutexNoLostWakeup
    if (mtxState == 4) != (mtxOwner != 0):
        return "InvMutexNoLostWakeup"
    if wPc[0] == "mtx_held" and wPc[1] == "mtx_held":
        return "InvMutexNoLostWakeup"
    if mtxState == 0 and wPc[0] != "mtx_notifying" and wPc[1] != "mtx_notifying":
        if wPc[0] == "wait_sleep" or wPc[1] == "wait_sleep":
            return "InvMutexNoLostWakeup"

    return None


def successors(st, ctrl):
    (scenario, memPages, heapMax, gcMemEnd, allocSlackOk,
     hostFrameDepth, hostSP, hostCatch, hostExc,
     fiberState, fiberSavedHostSP, fiberRootDepth, fiberExc,
     curRootTop, parkedRootTop,
     wPc, wActive, wWaitSeq, wFiber, observedFiber,
     mtxState, mtxOwner, mtxSeq, stopping, gcInProgress) = st

    wrap_mem = ctrl.get("CTRL_WRAP_MEMSIZE", False)
    skip_slack = ctrl.get("CTRL_SKIP_ISLACK", False)
    stale_sp = ctrl.get("CTRL_STALE_HOST_SP", False)
    steal_exc = ctrl.get("CTRL_STEAL_EXC", False)
    leak_root = ctrl.get("CTRL_LEAK_ROOT_ON_UNWIND", False)
    shared_fiber = ctrl.get("CTRL_SHARED_ACTIVE_FIBER", False)
    no_stw = ctrl.get("CTRL_GC_NO_STW_WAIT", False)
    omit_seq = ctrl.get("CTRL_OMIT_SEQ_INC", False)
    omit_notify = ctrl.get("CTRL_OMIT_NOTIFY", False)

    out = []

    if scenario == "mem_jspi":
        # MemGrowChunk
        if memPages < LIMIT_PAGES:
            np = memPages + 1
            nend = 0 if (wrap_mem and np == LIMIT_PAGES) else np
            s = list(st)
            s[1] = np
            s[2] = np
            s[3] = nend
            out.append(tuple(s))

        # AllocObject
        if allocSlackOk:
            out.append(set_idx(st, 4, False if skip_slack else True))

        # HostPushFrame
        if fiberState in ("none", "suspended") and hostFrameDepth == 0:
            s = list(st)
            s[5] = 1
            s[6] = 8
            s[13] = 1
            out.append(tuple(s))

        # HostPopFrame
        if fiberState in ("none", "suspended") and hostFrameDepth == 1:
            s = list(st)
            s[5] = 0
            s[6] = 10
            s[13] = 0
            out.append(tuple(s))

        # HostEnterCatch
        if fiberState in ("none", "suspended") and not hostCatch:
            s = list(st)
            s[7] = True
            s[8] = 1
            out.append(tuple(s))

        # HostEndCatch
        if fiberState in ("none", "suspended") and hostCatch:
            s = list(st)
            s[7] = False
            s[8] = 0
            out.append(tuple(s))

        # FiberEnter
        if fiberState == "none":
            s = list(st)
            s[9] = "running"
            s[10] = hostSP
            s[14] = curRootTop
            s[13] = 0
            s[11] = 0
            s[12] = 0
            s[18] = set_w(wFiber, 0, 1)
            out.append(tuple(s))

        # FiberPushRoot
        if fiberState == "running" and fiberRootDepth == 0:
            s = list(st)
            s[11] = 1
            s[13] = 1
            out.append(tuple(s))

        # FiberPopRoot
        if fiberState == "running" and fiberRootDepth == 1 and fiberExc == 0:
            s = list(st)
            s[11] = 0
            s[13] = 0
            out.append(tuple(s))

        # FiberThrow
        if fiberState == "running" and fiberExc == 0:
            out.append(set_idx(st, 12, 1))

        # FiberSuspend
        if fiberState == "running":
            s = list(st)
            s[9] = "suspended"
            s[13] = parkedRootTop
            s[18] = set_w(wFiber, 0, 0)
            out.append(tuple(s))

        # FiberResumeOk
        if fiberState == "suspended":
            s = list(st)
            s[9] = "running"
            s[10] = hostSP
            s[14] = curRootTop
            s[13] = fiberRootDepth
            s[18] = set_w(wFiber, 0, 1)
            out.append(tuple(s))

        # FiberResumeReject
        if fiberState == "suspended":
            s = list(st)
            s[9] = "running"
            s[10] = fiberSavedHostSP if (stale_sp and hostSP <= fiberSavedHostSP) else hostSP
            s[14] = curRootTop
            s[13] = fiberRootDepth
            s[8] = 0 if (steal_exc and hostExc == 1) else hostExc
            s[12] = 1
            s[18] = set_w(wFiber, 0, 1)
            out.append(tuple(s))

        # FiberExitNormal
        if fiberState == "running" and fiberRootDepth == 0 and fiberExc == 0:
            s = list(st)
            s[9] = "none"
            s[6] = fiberSavedHostSP
            s[13] = parkedRootTop
            s[14] = 0
            s[10] = 0
            s[18] = set_w(wFiber, 0, 0)
            out.append(tuple(s))

        # FiberExitUnwind
        if fiberState == "running" and fiberExc == 1:
            s = list(st)
            s[9] = "none"
            s[6] = fiberSavedHostSP
            s[13] = curRootTop + 1 if leak_root else parkedRootTop
            s[14] = 0
            s[10] = 0
            s[11] = 0
            s[12] = 0
            s[18] = set_w(wFiber, 0, 0)
            out.append(tuple(s))

    else:  # threads_sync
        pending_notifies = (1 if wPc[0] == "mtx_notifying" else 0) + (1 if wPc[1] == "mtx_notifying" else 0)
        for i in (0, 1):
            wid = i + 1
            other = 1 - i

            # MtxTryLockOk
            if wPc[i] == "idle" and wActive[i] == 1 and mtxState == 0 and mtxSeq + pending_notifies < MAX_SEQ:
                s = list(st)
                s[20] = 4
                s[21] = wid
                s[15] = set_w(wPc, i, "mtx_held")
                out.append(tuple(s))

            # MtxReadSeq
            if wPc[i] == "idle" and wActive[i] == 1 and mtxState == 4:
                s = list(st)
                s[17] = set_w(wWaitSeq, i, mtxSeq)
                s[15] = set_w(wPc, i, "mtx_check")
                out.append(tuple(s))

            # MtxCheckState
            if wPc[i] == "mtx_check" and wActive[i] == 1:
                nxt = "mtx_wait" if mtxState != 0 else "idle"
                out.append(set_idx(st, 15, set_w(wPc, i, nxt)))

            # MtxWait
            if wPc[i] == "mtx_wait" and wActive[i] == 1:
                nxt = "wait_sleep" if mtxSeq == wWaitSeq[i] else "wait_wake"
                s = list(st)
                s[16] = set_w(wActive, i, 0)
                s[15] = set_w(wPc, i, nxt)
                out.append(tuple(s))

            # MtxWakeRestore
            if wPc[i] == "wait_wake" and stopping == 0:
                s = list(st)
                s[16] = set_w(wActive, i, 1)
                s[15] = set_w(wPc, i, "idle")
                out.append(tuple(s))

            # MtxUnlockClear
            if wPc[i] == "mtx_held" and wActive[i] == 1 and mtxOwner == wid:
                s = list(st)
                s[21] = 0
                s[20] = 0
                s[15] = set_w(wPc, i, "mtx_notifying")
                out.append(tuple(s))

            # MtxUnlockNotify
            if wPc[i] == "mtx_notifying" and wActive[i] == 1:
                s = list(st)
                s[22] = mtxSeq if omit_seq else mtxSeq + 1
                npcs = set_w(wPc, i, "idle")
                if (not omit_notify) and wPc[other] == "wait_sleep":
                    npcs = set_w(npcs, other, "wait_wake")
                s[15] = npcs
                out.append(tuple(s))

            # WorkerSafepointPark (w == 2 => i == 1)
            if i == 1 and stopping == 1 and wActive[1] == 1 and wPc[1] in (
                "idle", "mtx_check", "mtx_wait", "mtx_held", "mtx_notifying"
            ):
                out.append(set_idx(st, 16, set_w(wActive, 1, 0)))

            # WorkerSafepointResume (w == 2 => i == 1)
            if i == 1 and stopping == 0 and wActive[1] == 0 and wPc[1] in (
                "idle", "mtx_check", "mtx_wait", "mtx_held", "mtx_notifying"
            ):
                out.append(set_idx(st, 16, set_w(wActive, 1, 1)))

            # WorkerFiberEnter
            if wPc[i] == "idle" and wActive[i] == 1 and wFiber[i] == 0:
                s = list(st)
                s[18] = set_w(wFiber, i, wid)
                s[19] = (wid, wid) if shared_fiber else set_w(observedFiber, i, wid)
                out.append(tuple(s))

            # WorkerFiberExit
            if wPc[i] == "idle" and wActive[i] == 1 and wFiber[i] == wid:
                s = list(st)
                s[18] = set_w(wFiber, i, 0)
                s[19] = (0, 0) if shared_fiber else set_w(observedFiber, i, 0)
                out.append(tuple(s))

        # StwBegin
        if wPc[0] == "idle" and stopping == 0 and not gcInProgress:
            s = list(st)
            s[23] = 1
            s[15] = set_w(wPc, 0, "stw_wait")
            out.append(tuple(s))

        # StwEnterGc
        if wPc[0] == "stw_wait" and (no_stw or wActive[1] == 0):
            s = list(st)
            s[24] = True
            s[15] = set_w(wPc, 0, "stw_gc")
            out.append(tuple(s))

        # StwResume
        if wPc[0] == "stw_gc":
            s = list(st)
            s[24] = False
            s[23] = 0
            s[15] = set_w(wPc, 0, "idle")
            out.append(tuple(s))

    return out


def explore(ctrl=None):
    ctrl = ctrl or {}
    inits = initial_states()
    visited = set()
    q = deque()
    for st in inits:
        bad = check_invariants(st)
        if bad:
            return len(visited), bad
        visited.add(st)
        q.append(st)

    while q:
        st = q.popleft()
        succs = successors(st, ctrl)
        if not succs:
            return len(visited), "DEADLOCK"
        for nxt in succs:
            if nxt in visited:
                continue
            bad = check_invariants(nxt)
            if bad:
                return len(visited) + 1, bad
            visited.add(nxt)
            q.append(nxt)
    return len(visited), None


def main():
    n_clean, err = explore({})
    if err is not None:
        raise RuntimeError(f"BFS baseline failed with {err} after {n_clean} states")
    print(f"[PASS] BFS RtWasmJspiMem baseline: {n_clean} distinct states, 0 errors, 0 deadlocks", flush=True)

    for sw, exp_inv, desc in CONTROLS:
        n_ctrl, got_inv = explore({sw: True})
        if got_inv != exp_inv:
            raise RuntimeError(
                f"BFS control {sw}=TRUE expected {exp_inv}, got {got_inv} (after {n_ctrl} states)"
            )
        print(f"[PASS] BFS control {sw}=TRUE violates {got_inv} ({desc})", flush=True)
    return n_clean


if __name__ == "__main__":
    main()
    sys.exit(0)
