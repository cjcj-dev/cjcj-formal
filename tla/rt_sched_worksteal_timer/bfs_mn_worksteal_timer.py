#!/usr/bin/env python3
"""Independent Python BFS model checker cross-verifying `MnWorkStealTimer.tla`
for `cjcj-runtime` `packages/rt_sched/` M:N work-stealing scheduler & timer heap.

Runs:
  - Clean fixed model (all 12 safety & work-conservation invariants must hold)
  - 4 negative controls (each must fail its exact target invariant)
  - 5 shipped-code [FIND] models (each produces a minimal concrete counterexample trace)

Zero external dependencies; exits 0 when every clean/neg/find expectation matches."""

from collections import deque
import sys
import time

sys.dont_write_bytecode = True

PROCS = (0, 1)
TASKS = (1, 2)
TIMERS = (1, 2)
LOCAL_CAP = 2


def initial_state():
    # Tuple representation for fast hashing in BFS:
    # (schState, procState, idleMask, searching, searchCount, needSpinning,
    #  retryFlag, runnext, localq, globq,
    #  taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
    #  boundTask, boundOnIdleList, boundStranded, foreignState,
    #  timerState, timerDue, timerAutoRel, timerInHeap, timerFireCount,
    #  timerUaf, timerHoLBlocked)
    return (
        "RUNNING",
        ("RUNNING", "IDLE"),
        (False, True),
        (False, False),
        0,
        False,
        False,
        (0, 0),
        ((), ()),
        (),
        ("NEW", "NEW"),
        (-1, -1),
        (0, 0),
        (True, True),
        ("CJT0", "NONE"),
        0,
        False,
        False,
        "RUNNING",
        ("NONE", "NONE"),
        (False, False),
        (False, False),
        (False, False),
        (0, 0),
        False,
        False,
    )


def upd(t, idx, val):
    lst = list(t)
    lst[idx] = val
    return tuple(lst)


def upd2(t, i1, v1, i2, v2):
    lst = list(t)
    lst[i1] = v1
    lst[i2] = v2
    return tuple(lst)


def check_invariants(st):
    (
        schState, procState, idleMask, searching, searchCount, needSpinning,
        retryFlag, runnext, localq, globq,
        taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
        boundTask, boundOnIdleList, boundStranded, foreignState,
        timerState, timerDue, timerAutoRel, timerInHeap, timerFireCount,
        timerUaf, timerHoLBlocked,
    ) = st

    if any(c > 1 for c in taskRunCount):
        return "NoDoubleExec"

    free_cnt = sum(1 for s in procState if s == "IDLE")
    any_local = any(runnext[p] != 0 or len(localq[p]) > 0 for p in PROCS)
    any_due = any(timerInHeap[i] and timerDue[i] and timerState[i] == "WAITING" for i in range(2))
    any_work = len(globq) > 0 or any_local or any_due

    if schState == "RUNNING" and any_work and free_cnt > 0:
        if not (searchCount > 0 or needSpinning or retryFlag):
            return "NoLostWakeup"

    if needSpinning and not (searchCount == 0 and free_cnt == 0):
        return "NeedImpliesNoSearchOrFree"

    for p in PROCS:
        if idleMask[p] and (runnext[p] != 0 or len(localq[p]) > 0):
            return "IdleProcHasNoLocalWork"

    if searchCount != sum(1 for x in searching if x):
        return "SearchCountExact"

    if timerUaf:
        return "NoTimerUseAfterFree"

    for idx in range(2):
        periodic = (idx == 0)
        if not periodic and timerFireCount[idx] > 1:
            return "NoTimerDoubleFire"
        if timerState[idx] == "FREED" and timerInHeap[idx]:
            return "NoTimerDoubleFire"

    if timerHoLBlocked:
        return "NoTimerHeadOfLineDeadlock"

    for idx in range(2):
        if taskState[idx] in ("RUNNING", "DONE") and awaitingFirst[idx]:
            return "AwaitingFirstClearedOnRun"

    for p in PROCS:
        if any(taskState[idx] == "RUNNING" and taskOwner[idx] == p for idx in range(2)):
            if preemptTarget[p] != "TASK":
                return "PreemptTargetsRunningTask"

    if boundOnIdleList or boundStranded:
        return "BoundThreadNeverIdleListed"

    if foreignState == "SELF_DEADLOCK":
        return "NoForeignSelfDeadlock"

    return None


def elect_wake(schState, procState, idleMask, searching, searchCount, needSpinning, retryFlag, preemptTarget, flags):
    if schState == "RUNNING" and searchCount == 0 and not needSpinning:
        free = [p for p in PROCS if procState[p] == "IDLE"]
        if free:
            out = []
            for q in free:
                out.append((
                    upd(procState, q, "RUNNING"),
                    upd(idleMask, q, False),
                    upd(searching, q, True),
                    1,
                    False,
                    False,
                    upd(preemptTarget, q, "CJT0"),
                ))
            return out
        ns = False if flags.get("NEG_DROP_NEED_SPINNING") else True
        return [(procState, idleMask, searching, searchCount, ns, retryFlag, preemptTarget)]
    return [(procState, idleMask, searching, searchCount, needSpinning, retryFlag, preemptTarget)]


def reset_spinning(p, target_mode, procState, idleMask, searching, searchCount, needSpinning, retryFlag, preemptTarget, flags):
    if searching[p]:
        s_after = searchCount - 1
        free = [q for q in PROCS if procState[q] == "IDLE"]
        if s_after == 0 and not needSpinning and free:
            out = []
            for q in free:
                out.append((
                    upd(procState, q, "RUNNING"),
                    upd(idleMask, q, False),
                    upd2(searching, p, False, q, True),
                    1,
                    False,
                    False,
                    upd2(preemptTarget, p, target_mode, q, "CJT0"),
                ))
            return out
        ns = True if (s_after == 0 and not needSpinning and not flags.get("NEG_DROP_NEED_SPINNING")) else needSpinning
        return [(
            procState,
            idleMask,
            upd(searching, p, False),
            s_after,
            ns,
            retryFlag,
            upd(preemptTarget, p, target_mode),
        )]
    return [(
        procState,
        idleMask,
        searching,
        searchCount,
        needSpinning,
        retryFlag,
        upd(preemptTarget, p, target_mode),
    )]


def successors(st, flags):
    (
        schState, procState, idleMask, searching, searchCount, needSpinning,
        retryFlag, runnext, localq, globq,
        taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
        boundTask, boundOnIdleList, boundStranded, foreignState,
        timerState, timerDue, timerAutoRel, timerInHeap, timerFireCount,
        timerUaf, timerHoLBlocked,
    ) = st

    res = []

    def emit(label, nst):
        res.append((label, nst))

    if schState == "RUNNING":
        # 1. SpawnLocal(p, t)
        for p in PROCS:
            if procState[p] != "RUNNING":
                continue
            for ti, t in enumerate(TASKS):
                if taskState[ti] != "NEW":
                    continue
                if t == 2 and taskState[0] == "NEW":
                    continue
                n_ts = upd(taskState, ti, "READY")
                n_af = upd(awaitingFirst, ti, True)
                if runnext[p] == 0:
                    n_rn, n_lq, n_gq = upd(runnext, p, t), localq, globq
                elif len(localq[p]) < LOCAL_CAP:
                    n_rn = upd(runnext, p, t)
                    n_lq = upd(localq, p, localq[p] + (runnext[p],))
                    n_gq = globq
                else:
                    n_rn = upd(runnext, p, t)
                    n_gq = globq + (localq[p][0], runnext[p])
                    n_lq = upd(localq, p, localq[p][1:])
                for (ps, im, sr, sc, ns, rf, pt) in elect_wake(
                    schState, procState, idleMask, searching, searchCount,
                    needSpinning, retryFlag, preemptTarget, flags
                ):
                    emit(f"SpawnLocal(P{p},T{t})", (
                        schState, ps, im, sr, sc, ns, rf, n_rn, n_lq, n_gq,
                        n_ts, taskOwner, taskRunCount, n_af, pt,
                        boundTask, boundOnIdleList, boundStranded, foreignState,
                        timerState, timerDue, timerAutoRel, timerInHeap, timerFireCount,
                        timerUaf, timerHoLBlocked,
                    ))

        # 2. SpawnGlobal(t)
        for ti, t in enumerate(TASKS):
            if taskState[ti] != "NEW":
                continue
            if t == 2 and taskState[0] == "NEW":
                continue
            n_ts = upd(taskState, ti, "READY")
            n_af = upd(awaitingFirst, ti, True)
            n_gq = globq + (t,)
            for (ps, im, sr, sc, ns, rf, pt) in elect_wake(
                schState, procState, idleMask, searching, searchCount,
                needSpinning, retryFlag, preemptTarget, flags
            ):
                emit(f"SpawnGlobal(T{t})", (
                    schState, ps, im, sr, sc, ns, rf, runnext, localq, n_gq,
                    n_ts, taskOwner, taskRunCount, n_af, pt,
                    boundTask, boundOnIdleList, boundStranded, foreignState,
                    timerState, timerDue, timerAutoRel, timerInHeap, timerFireCount,
                    timerUaf, timerHoLBlocked,
                ))

        # 3. DispatchLocal(p)
        mode = "CJT0" if flags.get("FIND_DISPATCH_SLOT_PREEMPT") else "TASK"
        for p in PROCS:
            if procState[p] != "RUNNING" or p in taskOwner:
                continue
            if runnext[p] != 0 or len(localq[p]) > 0:
                t = runnext[p] if runnext[p] != 0 else localq[p][0]
                ti = t - 1
                if not flags.get("NEG_NO_STEAL_CAS") and taskState[ti] != "READY":
                    continue
                if runnext[p] != 0:
                    n_rn, n_lq = upd(runnext, p, 0), localq
                else:
                    n_rn, n_lq = runnext, upd(localq, p, localq[p][1:])
                for (ps, im, sr, sc, ns, rf, pt) in reset_spinning(
                    p, mode, procState, idleMask, searching, searchCount,
                    needSpinning, retryFlag, preemptTarget, flags
                ):
                    emit(f"DispatchLocal(P{p},T{t})", (
                        schState, ps, im, sr, sc, ns, rf, n_rn, n_lq, globq,
                        upd(taskState, ti, "RUNNING"),
                        upd(taskOwner, ti, p),
                        upd(taskRunCount, ti, taskRunCount[ti] + 1),
                        upd(awaitingFirst, ti, False),
                        pt,
                        boundTask, boundOnIdleList, boundStranded, foreignState,
                        timerState, timerDue, timerAutoRel, timerInHeap, timerFireCount,
                        timerUaf, timerHoLBlocked,
                    ))

        # 4. DispatchGlobal(p)
        for p in PROCS:
            if procState[p] != "RUNNING" or p in taskOwner:
                continue
            if runnext[p] == 0 and len(localq[p]) == 0 and len(globq) > 0:
                t = globq[0]
                ti = t - 1
                if taskState[ti] != "READY":
                    continue
                for (ps, im, sr, sc, ns, rf, pt) in reset_spinning(
                    p, mode, procState, idleMask, searching, searchCount,
                    needSpinning, retryFlag, preemptTarget, flags
                ):
                    emit(f"DispatchGlobal(P{p},T{t})", (
                        schState, ps, im, sr, sc, ns, rf, runnext, localq, globq[1:],
                        upd(taskState, ti, "RUNNING"),
                        upd(taskOwner, ti, p),
                        upd(taskRunCount, ti, taskRunCount[ti] + 1),
                        upd(awaitingFirst, ti, False),
                        pt,
                        boundTask, boundOnIdleList, boundStranded, foreignState,
                        timerState, timerDue, timerAutoRel, timerInHeap, timerFireCount,
                        timerUaf, timerHoLBlocked,
                    ))

        # 5. StealFrom(p, v)
        for p in PROCS:
            if procState[p] != "RUNNING" or p in taskOwner:
                continue
            if runnext[p] != 0 or len(localq[p]) > 0 or len(globq) > 0:
                continue
            for v in PROCS:
                if v == p or idleMask[v]:
                    continue
                if runnext[v] == 0 and len(localq[v]) == 0:
                    continue
                t = localq[v][0] if len(localq[v]) > 0 else runnext[v]
                ti = t - 1
                if flags.get("NEG_NO_STEAL_CAS"):
                    n_rn, n_lq = runnext, localq
                elif len(localq[v]) > 0:
                    n_rn, n_lq = runnext, upd(localq, v, localq[v][1:])
                else:
                    n_rn, n_lq = upd(runnext, v, 0), localq
                for (ps, im, sr, sc, ns, rf, pt) in reset_spinning(
                    p, mode, procState, idleMask, searching, searchCount,
                    needSpinning, retryFlag, preemptTarget, flags
                ):
                    emit(f"StealFrom(P{p}<-P{v},T{t})", (
                        schState, ps, im, sr, sc, ns, rf, n_rn, n_lq, globq,
                        upd(taskState, ti, "RUNNING"),
                        upd(taskOwner, ti, p),
                        upd(taskRunCount, ti, taskRunCount[ti] + 1),
                        upd(awaitingFirst, ti, False),
                        pt,
                        boundTask, boundOnIdleList, boundStranded, foreignState,
                        timerState, timerDue, timerAutoRel, timerInHeap, timerFireCount,
                        timerUaf, timerHoLBlocked,
                    ))

        # 6. ResumeAndWaitMraw(p, curT, nextT)
        if boundTask == 0:
            for p in PROCS:
                if procState[p] != "RUNNING":
                    continue
                for ci in range(2):
                    if taskState[ci] != "RUNNING" or taskOwner[ci] != p:
                        continue
                    for ni in range(2):
                        if ni == ci or taskState[ni] != "NEW":
                            continue
                        af_val = True if flags.get("FIND_MRAW_AWAITING_FIRST") else False
                        emit(f"ResumeAndWaitMraw(P{p},T{ci+1}->T{ni+1})", (
                            schState, procState, idleMask, searching, searchCount,
                            needSpinning, retryFlag, runnext, localq, globq,
                            upd2(taskState, ci, "PENDING", ni, "RUNNING"),
                            upd2(taskOwner, ci, -1, ni, p),
                            upd2(taskRunCount, ci, taskRunCount[ci] - 1, ni, taskRunCount[ni] + 1),
                            upd(awaitingFirst, ni, af_val),
                            upd(preemptTarget, p, mode),
                            boundTask, boundOnIdleList, boundStranded, foreignState,
                            timerState, timerDue, timerAutoRel, timerInHeap, timerFireCount,
                            timerUaf, timerHoLBlocked,
                        ))

        # 7. TryRetire(p)
        any_local = any(runnext[q] != 0 or len(localq[q]) > 0 for q in PROCS)
        any_due = any(timerInHeap[i] and timerDue[i] and timerState[i] == "WAITING" for i in range(2))
        any_work = len(globq) > 0 or any_local or any_due
        for p in PROCS:
            if procState[p] != "RUNNING" or p in taskOwner:
                continue
            if not searching[p] and needSpinning:
                emit(f"TryRetireConsumeNeed(P{p})", (
                    schState, procState, idleMask, upd(searching, p, True),
                    searchCount + 1, False, False, runnext, localq, globq,
                    taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                    boundTask, boundOnIdleList, boundStranded, foreignState,
                    timerState, timerDue, timerAutoRel, timerInHeap, timerFireCount,
                    timerUaf, timerHoLBlocked,
                ))
            elif flags.get("NEG_PARK_IDLE_WITH_WORK") or (runnext[p] == 0 and len(localq[p]) == 0 and len(globq) == 0):
                new_search = searchCount - 1 if searching[p] else searchCount
                demand = any_work and new_search == 0
                if demand and not flags.get("NEG_DROP_NEED_SPINNING") and not flags.get("NEG_PARK_IDLE_WITH_WORK"):
                    emit(f"TryRetireReacquire(P{p})", (
                        schState, procState, idleMask, upd(searching, p, True),
                        new_search + 1, False, False, runnext, localq, globq,
                        taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                        boundTask, boundOnIdleList, boundStranded, foreignState,
                        timerState, timerDue, timerAutoRel, timerInHeap, timerFireCount,
                        timerUaf, timerHoLBlocked,
                    ))
                else:
                    emit(f"TryRetirePark(P{p})", (
                        schState, upd(procState, p, "IDLE"), upd(idleMask, p, True),
                        upd(searching, p, False), new_search, needSpinning, retryFlag,
                        runnext, localq, globq,
                        taskState, taskOwner, taskRunCount, awaitingFirst,
                        upd(preemptTarget, p, "NONE"),
                        boundTask, boundOnIdleList, boundStranded, foreignState,
                        timerState, timerDue, timerAutoRel, timerInHeap, timerFireCount,
                        timerUaf, timerHoLBlocked,
                    ))

        # 8. BoundSyscallExitNoIdleP(p, T1)
        if boundTask == 0 and taskState[0] == "RUNNING":
            p = taskOwner[0]
            if p >= 0 and procState[p] == "RUNNING":
                bad = bool(flags.get("FIND_BOUND_SYSCALL_EXIT"))
                emit(f"BoundSyscallExitNoIdleP(P{p},T1)", (
                    schState, procState, idleMask, searching, searchCount,
                    needSpinning, retryFlag, runnext, localq, globq,
                    taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                    1, bad, bad, foreignState,
                    timerState, timerDue, timerAutoRel, timerInHeap, timerFireCount,
                    timerUaf, timerHoLBlocked,
                ))

        # 9. ForeignParkWithTimerOrPoll
        if foreignState == "RUNNING":
            nf = "SELF_DEADLOCK" if flags.get("FIND_FOREIGN_TIMER_PARK") else "SLEEP"
            emit("ForeignParkWithTimerOrPoll", (
                schState, procState, idleMask, searching, searchCount,
                needSpinning, retryFlag, runnext, localq, globq,
                taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                boundTask, boundOnIdleList, boundStranded, nf,
                timerState, timerDue, timerAutoRel, timerInHeap, timerFireCount,
                timerUaf, timerHoLBlocked,
            ))

        # 10. TimerInsert(tm)
        for idx in range(2):
            if timerState[idx] == "NONE" and (idx == 0 or timerState[0] != "NONE"):
                emit(f"TimerInsert(TM{idx+1})", (
                    schState, procState, idleMask, searching, searchCount,
                    needSpinning, retryFlag, runnext, localq, globq,
                    taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                    boundTask, boundOnIdleList, boundStranded, foreignState,
                    upd(timerState, idx, "WAITING"),
                    upd(timerDue, idx, False),
                    upd(timerAutoRel, idx, False),
                    upd(timerInHeap, idx, True),
                    timerFireCount, timerUaf, timerHoLBlocked,
                ))

        # 11. TimerExpire(tm)
        for idx in range(2):
            max_f = 2 if idx == 0 else 1
            if timerInHeap[idx] and timerState[idx] in ("WAITING", "RUNNING") and not timerDue[idx] and timerFireCount[idx] < max_f:
                n_due = upd(timerDue, idx, True)
                for (ps, im, sr, sc, ns, rf, pt) in elect_wake(
                    schState, procState, idleMask, searching, searchCount,
                    needSpinning, retryFlag, preemptTarget, flags
                ):
                    emit(f"TimerExpire(TM{idx+1})", (
                        schState, ps, im, sr, sc, ns, rf, runnext, localq, globq,
                        taskState, taskOwner, taskRunCount, awaitingFirst, pt,
                        boundTask, boundOnIdleList, boundStranded, foreignState,
                        timerState, n_due, timerAutoRel, timerInHeap, timerFireCount,
                        timerUaf, timerHoLBlocked,
                    ))

        # 12. TimerFireStart(p, tm)
        for p in PROCS:
            if procState[p] != "RUNNING":
                continue
            for idx in range(2):
                max_f = 2 if idx == 0 else 1
                if timerInHeap[idx] and timerDue[idx] and timerState[idx] == "WAITING" and timerFireCount[idx] < max_f:
                    hol = bool(flags.get("FIND_PERIODIC_TIMER_HOL")) and idx == 1 and timerState[0] == "RUNNING" and timerDue[0]
                    if hol:
                        emit(f"TimerFireStartHoLBlocked(P{p},TM2)", (
                            schState, procState, idleMask, searching, searchCount,
                            needSpinning, retryFlag, runnext, localq, globq,
                            taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                            boundTask, boundOnIdleList, boundStranded, foreignState,
                            timerState, timerDue, timerAutoRel, timerInHeap, timerFireCount,
                            timerUaf, True,
                        ))
                    else:
                        n_in = timerInHeap if idx == 0 else upd(timerInHeap, idx, False)
                        n_due = timerDue if idx == 0 else upd(timerDue, idx, False)
                        emit(f"TimerFireStart(P{p},TM{idx+1})", (
                            schState, procState, idleMask, searching, searchCount,
                            needSpinning, retryFlag, runnext, localq, globq,
                            taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                            boundTask, boundOnIdleList, boundStranded, foreignState,
                            upd(timerState, idx, "RUNNING"),
                            n_due, timerAutoRel, n_in,
                            upd(timerFireCount, idx, timerFireCount[idx] + 1),
                            timerUaf, False,
                        ))

        # 13. TimerStop(tm)
        for idx in range(2):
            if timerState[idx] == "WAITING":
                emit(f"TimerStop(TM{idx+1})", (
                    schState, procState, idleMask, searching, searchCount,
                    needSpinning, retryFlag, runnext, localq, globq,
                    taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                    boundTask, boundOnIdleList, boundStranded, foreignState,
                    upd(timerState, idx, "STOPPED"), upd(timerDue, idx, False),
                    timerAutoRel, timerInHeap, timerFireCount, timerUaf, timerHoLBlocked,
                ))
            elif timerState[idx] == "RUNNING" and idx == 0:
                emit(f"TimerStopRunningPeriodic(TM1)", (
                    schState, procState, idleMask, searching, searchCount,
                    needSpinning, retryFlag, runnext, localq, globq,
                    taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                    boundTask, boundOnIdleList, boundStranded, foreignState,
                    upd(timerState, idx, "RUNNING_STOPPED"), timerDue,
                    timerAutoRel, timerInHeap, timerFireCount, timerUaf, timerHoLBlocked,
                ))

        # 14. TimerCompact(tm)
        for idx in range(2):
            if timerInHeap[idx] and timerState[idx] == "STOPPED":
                nst_tm = "FREED" if timerAutoRel[idx] else "REMOVED"
                emit(f"TimerCompact(TM{idx+1})", (
                    schState, procState, idleMask, searching, searchCount,
                    needSpinning, retryFlag, runnext, localq, globq,
                    taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                    boundTask, boundOnIdleList, boundStranded, foreignState,
                    upd(timerState, idx, nst_tm), timerDue,
                    timerAutoRel, upd(timerInHeap, idx, False),
                    timerFireCount, timerUaf, timerHoLBlocked,
                ))

        # 15. ScheduleShutdown
        if all(s != "RUNNING" for s in taskState) and all(s not in ("RUNNING", "RUNNING_STOPPED") for s in timerState):
            n_tm_st = tuple("FREED" if timerInHeap[i] else timerState[i] for i in range(2))
            emit("ScheduleShutdown", (
                "EXITED", ("EXITING", "EXITING"), (False, False), (False, False),
                0, False, False, runnext, localq, globq,
                taskState, taskOwner, taskRunCount, awaitingFirst, ("NONE", "NONE"),
                boundTask, boundOnIdleList, boundStranded, foreignState,
                n_tm_st, (False, False), timerAutoRel, (False, False),
                timerFireCount, timerUaf, timerHoLBlocked,
            ))

    # 16. TaskFinish(p, t)
    for ti in range(2):
        if taskState[ti] == "RUNNING":
            p = taskOwner[ti]
            if p >= 0 and procState[p] == "RUNNING":
                nb = 0 if boundTask == ti + 1 else boundTask
                emit(f"TaskFinish(P{p},T{ti+1})", (
                    schState, procState, idleMask, searching, searchCount,
                    needSpinning, retryFlag, runnext, localq, globq,
                    upd(taskState, ti, "DONE"), upd(taskOwner, ti, -1),
                    upd(taskRunCount, ti, taskRunCount[ti] - 1),
                    awaitingFirst, upd(preemptTarget, p, "CJT0"),
                    nb, boundOnIdleList, boundStranded, foreignState,
                    timerState, timerDue, timerAutoRel, timerInHeap, timerFireCount,
                    timerUaf, timerHoLBlocked,
                ))

    # 17. ForeignWake
    if foreignState == "SLEEP":
        emit("ForeignWake", (
            schState, procState, idleMask, searching, searchCount,
            needSpinning, retryFlag, runnext, localq, globq,
            taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
            boundTask, boundOnIdleList, boundStranded, "DONE",
            timerState, timerDue, timerAutoRel, timerInHeap, timerFireCount,
            timerUaf, timerHoLBlocked,
        ))

    # 18. TimerFireFinish(tm)
    for idx in range(2):
        if timerState[idx] in ("RUNNING", "RUNNING_STOPPED"):
            if idx == 0:
                nst_tm = "WAITING" if timerState[idx] == "RUNNING" else "STOPPED"
                emit(f"TimerFireFinish(TM1->{nst_tm})", (
                    schState, procState, idleMask, searching, searchCount,
                    needSpinning, retryFlag, runnext, localq, globq,
                    taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                    boundTask, boundOnIdleList, boundStranded, foreignState,
                    upd(timerState, idx, nst_tm), upd(timerDue, idx, False),
                    timerAutoRel, timerInHeap, timerFireCount, timerUaf, timerHoLBlocked,
                ))
            else:
                nst_tm = "FREED" if timerAutoRel[idx] else "REMOVED"
                emit(f"TimerFireFinish(TM2->{nst_tm})", (
                    schState, procState, idleMask, searching, searchCount,
                    needSpinning, retryFlag, runnext, localq, globq,
                    taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                    boundTask, boundOnIdleList, boundStranded, foreignState,
                    upd(timerState, idx, nst_tm), timerDue,
                    timerAutoRel, timerInHeap, timerFireCount, timerUaf, timerHoLBlocked,
                ))

    # 19. TimerRelease(tm)
    for idx in range(2):
        if timerState[idx] not in ("NONE", "FREED") and not timerAutoRel[idx]:
            n_ar = upd(timerAutoRel, idx, True)
            if flags.get("NEG_TIMER_NO_LOCK_RELEASE") and timerState[idx] in ("REMOVED", "RUNNING"):
                emit(f"TimerRelease(TM{idx+1})", (
                    schState, procState, idleMask, searching, searchCount,
                    needSpinning, retryFlag, runnext, localq, globq,
                    taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                    boundTask, boundOnIdleList, boundStranded, foreignState,
                    upd(timerState, idx, "FREED"), timerDue, n_ar, timerInHeap,
                    timerFireCount, timerState[idx] == "RUNNING", timerHoLBlocked,
                ))
            elif timerState[idx] == "REMOVED":
                emit(f"TimerRelease(TM{idx+1})", (
                    schState, procState, idleMask, searching, searchCount,
                    needSpinning, retryFlag, runnext, localq, globq,
                    taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                    boundTask, boundOnIdleList, boundStranded, foreignState,
                    upd(timerState, idx, "FREED"), timerDue, n_ar, timerInHeap,
                    timerFireCount, timerUaf, timerHoLBlocked,
                ))
            else:
                emit(f"TimerRelease(TM{idx+1})", (
                    schState, procState, idleMask, searching, searchCount,
                    needSpinning, retryFlag, runnext, localq, globq,
                    taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                    boundTask, boundOnIdleList, boundStranded, foreignState,
                    timerState, timerDue, n_ar, timerInHeap,
                    timerFireCount, timerUaf, timerHoLBlocked,
                ))

    return res


def run_bfs(name, flags, expected_violation):
    init = initial_state()
    seen = {init: None}
    q = deque([init])
    violation = None
    trace = []

    v0 = check_invariants(init)
    if v0 is not None:
        violation = v0
    else:
        while q:
            cur = q.popleft()
            for label, nxt in successors(cur, flags):
                if nxt in seen:
                    continue
                seen[nxt] = (cur, label)
                v = check_invariants(nxt)
                if v is not None:
                    violation = v
                    node = nxt
                    while seen[node] is not None:
                        prev, lbl = seen[node]
                        trace.append(lbl)
                        node = prev
                    trace.reverse()
                    q.clear()
                    break
                q.append(nxt)

    ok = violation == expected_violation
    tag = "BFS" if ok else "FAIL"
    extra = f" trace={' -> '.join(trace)}" if trace else ""
    print(f"[{tag}] {name}: {violation or 'clean'}, {len(seen)} states{extra}")
    return ok, len(seen)


CASES = [
    ("MnWorkStealTimer (clean)", {}, None),
    ("Neg_DropNeedSpinning", {"NEG_DROP_NEED_SPINNING": True}, "NoLostWakeup"),
    ("Neg_NoStealCas", {"NEG_NO_STEAL_CAS": True}, "NoDoubleExec"),
    ("Neg_ParkIdleWithWork", {"NEG_PARK_IDLE_WITH_WORK": True}, "IdleProcHasNoLocalWork"),
    ("Neg_TimerNoLockRelease", {"NEG_TIMER_NO_LOCK_RELEASE": True}, "NoTimerUseAfterFree"),
    ("Find_BoundSyscallExit", {"FIND_BOUND_SYSCALL_EXIT": True}, "BoundThreadNeverIdleListed"),
    ("Find_DispatchSlotPreempt", {"FIND_DISPATCH_SLOT_PREEMPT": True}, "PreemptTargetsRunningTask"),
    ("Find_ForeignTimerParkDeadlock", {"FIND_FOREIGN_TIMER_PARK": True}, "NoForeignSelfDeadlock"),
    ("Find_PeriodicTimerHoL", {"FIND_PERIODIC_TIMER_HOL": True}, "NoTimerHeadOfLineDeadlock"),
    ("Find_MrawAwaitingFirst", {"FIND_MRAW_AWAITING_FIRST": True}, "AwaitingFirstClearedOnRun"),
]


if __name__ == "__main__":
    t0 = time.time()
    all_ok = True
    total_states = 0
    for name, flags, want in CASES:
        ok, n = run_bfs(name, flags, want)
        all_ok &= ok
        total_states += n
    dt = time.time() - t0
    print(f"[BFS-SUMMARY] {len(CASES)} models, {total_states} total distinct states, {dt:.2f}s")
    sys.exit(0 if all_ok else 1)
