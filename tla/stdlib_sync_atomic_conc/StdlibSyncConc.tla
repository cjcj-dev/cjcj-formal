--------------------------- MODULE StdlibSyncConc ---------------------------
EXTENDS Integers, FiniteSets

\* Control switches for negative-control mutation testing (all TRUE in clean spec)
CONSTANTS
    CheckShareOverflow,
    GuardWriterExcl,
    UseFinallyWaiters,
    RecheckPredOnTimeout,
    ClampSemRelease,
    DekkerHasWaiters,
    ExactCancelCount,
    TGSpawnRollback

Threads == {1, 2}
MaxDepth == 2
SemInit == 2
CntInit == 2
TimerIds == {1, 2}

VARIABLES
    mode,
    \* Mode 1: ReadWriteLockImpl (reentrant_read_write_mutex.cj / read_write_lock.cj)
    rwFair, rwShare, rwWrite, rwOwner, rwHold, rwWaitW, rwPc, rwWrapFault,
    \* Mode 2: Monitor / MutexCondition.waitUntil + NotifyOnce (mutex_cjnative.cj / monitor.cj / sync_list.cj)
    monOwner, monDepth, monSaved, condPred, condPc, noNotified, noAbandoned,
    \* Mode 3: Semaphore + SyncCounter + SyncList Dekker (semaphore.cj / sync_counter.cj / sync_list.cj)
    semCount, semWaiters, semPc, cntVal, cntHasWaiters, cntWaiterPc, cntNotifPc,
    \* Mode 4: TimerScheduler cancel/reload/clearCancelledTimers + ThreadGroup (timer.cj / thread_group.cj)
    tmLoc, tmEnabled, tmCancelCnt, tgInFlight, tgQueued, tgUnconsumed

vars == <<
    mode,
    rwFair, rwShare, rwWrite, rwOwner, rwHold, rwWaitW, rwPc, rwWrapFault,
    monOwner, monDepth, monSaved, condPred, condPc, noNotified, noAbandoned,
    semCount, semWaiters, semPc, cntVal, cntHasWaiters, cntWaiterPc, cntNotifPc,
    tmLoc, tmEnabled, tmCancelCnt, tgInFlight, tgQueued, tgUnconsumed
>>

\* ---------------------------------------------------------------------------
\* Helper defaults for inactive modes (keeps total state space = sum of modes)
\* ---------------------------------------------------------------------------
IdleRW ==
    /\ rwFair = FALSE
    /\ rwShare = 0
    /\ rwWrite = 0
    /\ rwOwner = 0
    /\ rwHold = [t \in Threads |-> 0]
    /\ rwWaitW = 0
    /\ rwPc = [t \in Threads |-> "idle"]
    /\ rwWrapFault = FALSE

IdleMon ==
    /\ monOwner = 0
    /\ monDepth = 0
    /\ monSaved = [t \in Threads |-> 0]
    /\ condPred = FALSE
    /\ condPc = [t \in Threads |-> "idle"]
    /\ noNotified = FALSE
    /\ noAbandoned = FALSE

IdleSemCnt ==
    /\ semCount = SemInit
    /\ semWaiters = 0
    /\ semPc = [t \in Threads |-> "idle"]
    /\ cntVal = CntInit
    /\ cntHasWaiters = FALSE
    /\ cntWaiterPc = "idle"
    /\ cntNotifPc = "n_idle"

IdleTimerTG ==
    /\ tmLoc = [i \in TimerIds |-> "queue"]
    /\ tmEnabled = [i \in TimerIds |-> TRUE]
    /\ tmCancelCnt = 0
    /\ tgInFlight = 0
    /\ tgQueued = 0
    /\ tgUnconsumed = 0

UnchangedRW == UNCHANGED <<rwFair, rwShare, rwWrite, rwOwner, rwHold, rwWaitW, rwPc, rwWrapFault>>
UnchangedMon == UNCHANGED <<monOwner, monDepth, monSaved, condPred, condPc, noNotified, noAbandoned>>
UnchangedSemCnt == UNCHANGED <<semCount, semWaiters, semPc, cntVal, cntHasWaiters, cntWaiterPc, cntNotifPc>>
UnchangedTimerTG == UNCHANGED <<tmLoc, tmEnabled, tmCancelCnt, tgInFlight, tgQueued, tgUnconsumed>>

\* ---------------------------------------------------------------------------
\* Init: nondeterministically select one verification mode
\* ---------------------------------------------------------------------------
Init ==
    \/ /\ mode = "rwlock"
       /\ rwFair \in {FALSE, TRUE}
       /\ rwShare = 0
       /\ rwWrite = 0
       /\ rwOwner = 0
       /\ rwHold = [t \in Threads |-> 0]
       /\ rwWaitW = 0
       /\ rwPc = [t \in Threads |-> "idle"]
       /\ rwWrapFault = FALSE
       /\ IdleMon /\ IdleSemCnt /\ IdleTimerTG
    \/ /\ mode = "monitor_cond"
       /\ IdleRW /\ IdleMon /\ IdleSemCnt /\ IdleTimerTG
    \/ /\ mode = "sem_counter"
       /\ IdleRW /\ IdleMon /\ IdleSemCnt /\ IdleTimerTG
    \/ /\ mode = "timer_tg"
       /\ IdleRW /\ IdleMon /\ IdleSemCnt /\ IdleTimerTG

\* ===========================================================================
\* MODE 1: ReadWriteLockImpl (reentrancy, downgrade, fairness, waitingWriters)
\* ===========================================================================
RWReadLockReent(t) ==
    /\ mode = "rwlock"
    /\ rwPc[t] = "idle"
    /\ ((rwOwner = t /\ rwWrite > 0) \/ rwHold[t] > 0)
    /\ IF rwShare < MaxDepth THEN
           /\ rwShare' = rwShare + 1
           /\ rwHold' = [rwHold EXCEPT ![t] = @ + 1]
           /\ rwWrapFault' = rwWrapFault
       ELSE
           \* Models unguarded AtomicUInt64.fetchAdd(SHARE_UNIT) 32-bit wraparound
           /\ ~CheckShareOverflow
           /\ rwShare' = 0
           /\ rwHold' = rwHold
           /\ rwWrapFault' = TRUE
    /\ UNCHANGED <<mode, rwFair, rwWrite, rwOwner, rwWaitW, rwPc>>
    /\ UnchangedMon /\ UnchangedSemCnt /\ UnchangedTimerTG

RWReadLockFresh(t) ==
    /\ mode = "rwlock"
    /\ rwPc[t] = "idle"
    /\ rwOwner /= t
    /\ rwHold[t] = 0
    /\ \/ /\ (GuardWriterExcl => rwWrite = 0)
          /\ (~rwFair \/ rwWaitW = 0)
          /\ rwShare < MaxDepth
          /\ rwShare' = rwShare + 1
          /\ rwHold' = [rwHold EXCEPT ![t] = 1]
          /\ rwPc' = rwPc
       \/ /\ (rwWrite > 0 \/ (rwFair /\ rwWaitW > 0))
          /\ rwPc' = [rwPc EXCEPT ![t] = "r_wait"]
          /\ UNCHANGED <<rwShare, rwHold>>
    /\ UNCHANGED <<mode, rwFair, rwWrite, rwOwner, rwWaitW, rwWrapFault>>
    /\ UnchangedMon /\ UnchangedSemCnt /\ UnchangedTimerTG

RWReadUnlock(t) ==
    /\ mode = "rwlock"
    /\ rwPc[t] = "idle"
    /\ rwHold[t] > 0
    /\ rwShare > 0
    /\ rwShare' = rwShare - 1
    /\ rwHold' = [rwHold EXCEPT ![t] = @ - 1]
    /\ IF rwOwner /= t /\ rwShare = 1 THEN
           \* Last reader wakes waiting writer(s)
           /\ rwPc' = [u \in Threads |-> IF rwPc[u] = "w_wait" THEN "idle" ELSE rwPc[u]]
           /\ rwWaitW' = 0
       ELSE
           /\ UNCHANGED <<rwPc, rwWaitW>>
    /\ UNCHANGED <<mode, rwFair, rwWrite, rwOwner, rwWrapFault>>
    /\ UnchangedMon /\ UnchangedSemCnt /\ UnchangedTimerTG

RWWriteLockReent(t) ==
    /\ mode = "rwlock"
    /\ rwPc[t] = "idle"
    /\ rwOwner = t
    /\ rwWrite > 0
    /\ rwWrite < MaxDepth
    /\ rwWrite' = rwWrite + 1
    /\ UNCHANGED <<mode, rwFair, rwShare, rwOwner, rwHold, rwWaitW, rwPc, rwWrapFault>>
    /\ UnchangedMon /\ UnchangedSemCnt /\ UnchangedTimerTG

RWWriteLockFresh(t) ==
    /\ mode = "rwlock"
    /\ rwPc[t] = "idle"
    /\ rwOwner /= t
    /\ rwHold[t] = 0
    /\ \/ /\ rwWrite = 0
          /\ rwShare = 0
          /\ rwWrite' = 1
          /\ rwOwner' = t
          /\ UNCHANGED <<rwWaitW, rwPc>>
       \/ /\ rwWrite = 0
          /\ rwShare > 0
          /\ rwWaitW' = rwWaitW + 1
          /\ rwPc' = [rwPc EXCEPT ![t] = "w_wait"]
          /\ UNCHANGED <<rwWrite, rwOwner>>
       \/ \* Mutant: exception in waitIf without try/finally leaks waitingWriters
          /\ ~UseFinallyWaiters
          /\ rwWrite = 0
          /\ rwShare > 0
          /\ rwWaitW < 2
          /\ rwWaitW' = rwWaitW + 1
          /\ UNCHANGED <<rwWrite, rwOwner, rwPc>>
    /\ UNCHANGED <<mode, rwFair, rwShare, rwHold, rwWrapFault>>
    /\ UnchangedMon /\ UnchangedSemCnt /\ UnchangedTimerTG

RWWriteUnlock(t) ==
    /\ mode = "rwlock"
    /\ rwPc[t] = "idle"
    /\ rwOwner = t
    /\ rwWrite > 0
    /\ IF rwWrite > 1 THEN
           /\ rwWrite' = rwWrite - 1
           /\ UNCHANGED <<rwOwner, rwWaitW, rwPc>>
       ELSE IF rwShare > 0 THEN
           \* Case 2.1: Lock downgrade (writer keeps read lock, wakes waiting readers)
           /\ rwWrite' = 0
           /\ rwOwner' = 0
           /\ rwPc' = [u \in Threads |-> IF rwPc[u] = "r_wait" THEN "idle" ELSE rwPc[u]]
           /\ UNCHANGED rwWaitW
       ELSE
           \* Case 2.2: Full write release wakes readers & waiting writers
           /\ rwWrite' = 0
           /\ rwOwner' = 0
           /\ rwPc' = [u \in Threads |-> IF rwPc[u] \in {"r_wait", "w_wait"} THEN "idle" ELSE rwPc[u]]
           /\ rwWaitW' = 0
    /\ UNCHANGED <<mode, rwFair, rwShare, rwHold, rwWrapFault>>
    /\ UnchangedMon /\ UnchangedSemCnt /\ UnchangedTimerTG

RWStep ==
    \E t \in Threads :
        \/ RWReadLockReent(t)
        \/ RWReadLockFresh(t)
        \/ RWReadUnlock(t)
        \/ RWWriteLockReent(t)
        \/ RWWriteLockFresh(t)
        \/ RWWriteUnlock(t)

\* ===========================================================================
\* MODE 2: Monitor / MutexCondition.waitUntil + NotifyOnce mutual exclusion
\* ===========================================================================
MonLock(t) ==
    /\ mode = "monitor_cond"
    /\ condPc[t] = "idle"
    /\ \/ /\ monOwner = 0
          /\ monOwner' = t
          /\ monDepth' = 1
       \/ /\ monOwner = t
          /\ monDepth < MaxDepth
          /\ monOwner' = t
          /\ monDepth' = monDepth + 1
    /\ UNCHANGED <<mode, monSaved, condPred, condPc, noNotified, noAbandoned>>
    /\ UnchangedRW /\ UnchangedSemCnt /\ UnchangedTimerTG

MonUnlock(t) ==
    /\ mode = "monitor_cond"
    /\ condPc[t] = "idle"
    /\ monOwner = t
    /\ monDepth > 0
    /\ IF monDepth = 1 THEN
           /\ monOwner' = 0
           /\ monDepth' = 0
       ELSE
           /\ monOwner' = t
           /\ monDepth' = monDepth - 1
    /\ UNCHANGED <<mode, monSaved, condPred, condPc, noNotified, noAbandoned>>
    /\ UnchangedRW /\ UnchangedSemCnt /\ UnchangedTimerTG

CondEnterWait ==
    /\ mode = "monitor_cond"
    /\ monOwner = 1
    /\ monDepth > 0
    /\ condPc[1] = "idle"
    /\ ~condPred
    /\ ~noNotified /\ ~noAbandoned
    /\ monSaved' = [monSaved EXCEPT ![1] = monDepth]
    /\ monOwner' = 0
    /\ monDepth' = 0
    /\ condPc' = [condPc EXCEPT ![1] = "waiting"]
    /\ UNCHANGED <<mode, condPred, noNotified, noAbandoned>>
    /\ UnchangedRW /\ UnchangedSemCnt /\ UnchangedTimerTG

CondSignalByT2 ==
    /\ mode = "monitor_cond"
    /\ monOwner = 2
    /\ ~condPred
    /\ condPred' = TRUE
    /\ IF condPc[1] = "waiting" /\ ~noNotified /\ ~noAbandoned THEN
           /\ noNotified' = TRUE
           /\ condPc' = [condPc EXCEPT ![1] = "notified"]
       ELSE
           /\ UNCHANGED <<noNotified, condPc>>
    /\ UNCHANGED <<mode, monOwner, monDepth, monSaved, noAbandoned>>
    /\ UnchangedRW /\ UnchangedSemCnt /\ UnchangedTimerTG

CondTimeoutT1 ==
    /\ mode = "monitor_cond"
    /\ condPc[1] = "waiting"
    /\ ~noNotified /\ ~noAbandoned
    /\ noAbandoned' = TRUE
    /\ condPc' = [condPc EXCEPT ![1] = "timed_out"]
    /\ UNCHANGED <<mode, monOwner, monDepth, monSaved, condPred, noNotified>>
    /\ UnchangedRW /\ UnchangedSemCnt /\ UnchangedTimerTG

CondReacquireT1 ==
    /\ mode = "monitor_cond"
    /\ monOwner = 0
    /\ condPc[1] \in {"notified", "timed_out"}
    /\ monOwner' = 1
    /\ monDepth' = monSaved[1]
    /\ monSaved' = [monSaved EXCEPT ![1] = 0]
    /\ IF condPc[1] = "notified" THEN
           condPc' = [condPc EXCEPT ![1] = IF condPred THEN "done_true" ELSE "idle"]
       ELSE
           \* On timeout: clean spec re-evaluates predicate(); mutant returns FALSE directly
           condPc' = [condPc EXCEPT ![1] =
               IF RecheckPredOnTimeout /\ condPred THEN "done_true" ELSE "done_false"]
    /\ UNCHANGED <<mode, condPred, noNotified, noAbandoned>>
    /\ UnchangedRW /\ UnchangedSemCnt /\ UnchangedTimerTG

MonStep ==
    \/ (\E t \in Threads : MonLock(t) \/ MonUnlock(t))
    \/ CondEnterWait
    \/ CondSignalByT2
    \/ CondTimeoutT1
    \/ CondReacquireT1

\* ===========================================================================
\* MODE 3: Semaphore permit bounds + SyncCounter/SyncList Dekker handshake
\* ===========================================================================
SemAcquire(t) ==
    /\ mode = "sem_counter"
    /\ semPc[t] = "idle"
    /\ \/ \E amt \in 1..SemInit :
            /\ semCount >= amt
            /\ semCount' = semCount - amt
            /\ UNCHANGED <<semWaiters, semPc>>
       \/ /\ semCount = 0
          /\ semWaiters < 2
          /\ semWaiters' = semWaiters + 1
          /\ semPc' = [semPc EXCEPT ![t] = "wait"]
          /\ UNCHANGED semCount
    /\ UNCHANGED <<mode, cntVal, cntHasWaiters, cntWaiterPc, cntNotifPc>>
    /\ UnchangedRW /\ UnchangedMon /\ UnchangedTimerTG

SemRelease ==
    /\ mode = "sem_counter"
    /\ \E amt \in 1..SemInit :
        /\ IF ClampSemRelease THEN
               semCount' = IF amt > SemInit - semCount THEN SemInit ELSE semCount + amt
           ELSE
               /\ semCount < SemInit + 1
               /\ semCount' = semCount + amt
        /\ IF semWaiters > 0 THEN
               /\ semWaiters' = 0
               /\ semPc' = [u \in Threads |-> "idle"]
           ELSE
               /\ UNCHANGED <<semWaiters, semPc>>
    /\ UNCHANGED <<mode, cntVal, cntHasWaiters, cntWaiterPc, cntNotifPc>>
    /\ UnchangedRW /\ UnchangedMon /\ UnchangedTimerTG

CntWaitOuterCheck ==
    /\ mode = "sem_counter"
    /\ cntWaiterPc = "idle"
    /\ cntVal > 0
    /\ cntWaiterPc' = "checked_pred"
    /\ UNCHANGED <<mode, semCount, semWaiters, semPc, cntVal, cntHasWaiters, cntNotifPc>>
    /\ UnchangedRW /\ UnchangedMon /\ UnchangedTimerTG

CntWaitLockCheck ==
    /\ mode = "sem_counter"
    /\ cntWaiterPc = "checked_pred"
    /\ IF DekkerHasWaiters THEN
           IF cntVal > 0 THEN
               /\ cntHasWaiters' = TRUE
               /\ cntWaiterPc' = "parked"
           ELSE
               /\ cntHasWaiters' = FALSE
               /\ cntWaiterPc' = "woken"
       ELSE
           \* Mutant: fails to publish hasWaiters=TRUE before parking
           /\ cntHasWaiters' = cntHasWaiters
           /\ cntWaiterPc' = "parked"
    /\ UNCHANGED <<mode, semCount, semWaiters, semPc, cntVal, cntNotifPc>>
    /\ UnchangedRW /\ UnchangedMon /\ UnchangedTimerTG

CntDecStep ==
    /\ mode = "sem_counter"
    /\ cntNotifPc = "n_idle"
    /\ cntVal > 0
    /\ cntVal' = cntVal - 1
    /\ cntNotifPc' = IF cntVal = 1 THEN "n_check_flag" ELSE "n_idle"
    /\ UNCHANGED <<mode, semCount, semWaiters, semPc, cntHasWaiters, cntWaiterPc>>
    /\ UnchangedRW /\ UnchangedMon /\ UnchangedTimerTG

CntNotifyCheck ==
    /\ mode = "sem_counter"
    /\ cntNotifPc = "n_check_flag"
    /\ cntNotifPc' = "n_done"
    /\ IF cntHasWaiters THEN
           /\ cntHasWaiters' = FALSE
           /\ cntWaiterPc' = IF cntWaiterPc = "parked" THEN "woken" ELSE cntWaiterPc
       ELSE
           /\ UNCHANGED <<cntHasWaiters, cntWaiterPc>>
    /\ UNCHANGED <<mode, semCount, semWaiters, semPc, cntVal>>
    /\ UnchangedRW /\ UnchangedMon /\ UnchangedTimerTG

SemCntStep ==
    \/ (\E t \in Threads : SemAcquire(t))
    \/ SemRelease
    \/ CntWaitOuterCheck
    \/ CntWaitLockCheck
    \/ CntDecStep
    \/ CntNotifyCheck

\* ===========================================================================
\* MODE 4: Timer cancel/reload/clearCancelledTimers + ThreadGroup accounting
\* ===========================================================================
TmConsume(i) ==
    /\ mode = "timer_tg"
    /\ tmLoc[i] = "queue"
    /\ tmLoc' = [tmLoc EXCEPT ![i] = "heap"]
    /\ UNCHANGED <<mode, tmEnabled, tmCancelCnt, tgInFlight, tgQueued, tgUnconsumed>>
    /\ UnchangedRW /\ UnchangedMon /\ UnchangedSemCnt

TmFire(i) ==
    /\ mode = "timer_tg"
    /\ tmLoc[i] = "heap"
    /\ tmEnabled[i]
    /\ tmLoc' = [tmLoc EXCEPT ![i] = "running"]
    /\ UNCHANGED <<mode, tmEnabled, tmCancelCnt, tgInFlight, tgQueued, tgUnconsumed>>
    /\ UnchangedRW /\ UnchangedMon /\ UnchangedSemCnt

TmPollCancelled(i) ==
    /\ mode = "timer_tg"
    /\ tmLoc[i] = "heap"
    /\ ~tmEnabled[i]
    /\ tmLoc' = [tmLoc EXCEPT ![i] = "done"]
    /\ tmCancelCnt' = IF ExactCancelCount THEN
                          IF tmCancelCnt > 0 THEN tmCancelCnt - 1 ELSE 0
                      ELSE
                          tmCancelCnt - 1
    /\ UNCHANGED <<mode, tmEnabled, tgInFlight, tgQueued, tgUnconsumed>>
    /\ UnchangedRW /\ UnchangedMon /\ UnchangedSemCnt

TmFinishOrReload(i) ==
    /\ mode = "timer_tg"
    /\ tmLoc[i] = "running"
    /\ \/ /\ tmEnabled[i]
          /\ tmLoc' = [tmLoc EXCEPT ![i] = "queue"]
       \/ /\ tmLoc' = [tmLoc EXCEPT ![i] = "done"]
    /\ UNCHANGED <<mode, tmEnabled, tmCancelCnt, tgInFlight, tgQueued, tgUnconsumed>>
    /\ UnchangedRW /\ UnchangedMon /\ UnchangedSemCnt

TmCancel(i) ==
    /\ mode = "timer_tg"
    /\ tmEnabled[i]
    /\ tmEnabled' = [tmEnabled EXCEPT ![i] = FALSE]
    /\ IF ExactCancelCount THEN
           \* Only count timers actually tracked in queue/heap
           tmCancelCnt' = IF tmLoc[i] \in {"queue", "heap"} THEN tmCancelCnt + 1 ELSE tmCancelCnt
       ELSE
           \* Real bug in timer.cj:195: unconditionally increments cancelCount even if running/done
           tmCancelCnt' = tmCancelCnt + 1
    /\ UNCHANGED <<mode, tmLoc, tgInFlight, tgQueued, tgUnconsumed>>
    /\ UnchangedRW /\ UnchangedMon /\ UnchangedSemCnt

TmClearCancelled ==
    /\ mode = "timer_tg"
    /\ \E i \in TimerIds : tmLoc[i] = "heap" /\ ~tmEnabled[i]
    /\ tmLoc' = [i \in TimerIds |-> IF tmLoc[i] = "heap" /\ ~tmEnabled[i] THEN "done" ELSE tmLoc[i]]
    /\ IF ExactCancelCount THEN
           \* Retain count of cancelled timers still in queue
           tmCancelCnt' = Cardinality({i \in TimerIds : tmLoc[i] = "queue" /\ ~tmEnabled[i]})
       ELSE
           \* Real bug in timer.cj:497: blindly zeroes cancelCount while queue holds cancelled timers
           tmCancelCnt' = 0
    /\ UNCHANGED <<mode, tmEnabled, tgInFlight, tgQueued, tgUnconsumed>>
    /\ UnchangedRW /\ UnchangedMon /\ UnchangedSemCnt

TGLaunch ==
    /\ mode = "timer_tg"
    /\ tgInFlight + tgQueued < 2
    /\ \/ /\ tgInFlight' = tgInFlight + 1
          /\ tgUnconsumed' = tgUnconsumed + 1
       \/ \* Real bug in thread_group.cj:60-66: unconsumed++ before spawn with no rollback on spawn failure
          /\ ~TGSpawnRollback
          /\ tgInFlight' = tgInFlight
          /\ tgUnconsumed' = tgUnconsumed + 1
    /\ UNCHANGED <<mode, tmLoc, tmEnabled, tmCancelCnt, tgQueued>>
    /\ UnchangedRW /\ UnchangedMon /\ UnchangedSemCnt

TGComplete ==
    /\ mode = "timer_tg"
    /\ tgInFlight > 0
    /\ tgInFlight' = tgInFlight - 1
    /\ tgQueued' = tgQueued + 1
    /\ UNCHANGED <<mode, tmLoc, tmEnabled, tmCancelCnt, tgUnconsumed>>
    /\ UnchangedRW /\ UnchangedMon /\ UnchangedSemCnt

TGConsume ==
    /\ mode = "timer_tg"
    /\ tgQueued > 0
    /\ tgUnconsumed > 0
    /\ tgQueued' = tgQueued - 1
    /\ tgUnconsumed' = tgUnconsumed - 1
    /\ UNCHANGED <<mode, tmLoc, tmEnabled, tmCancelCnt, tgInFlight>>
    /\ UnchangedRW /\ UnchangedMon /\ UnchangedSemCnt

TimerTGStep ==
    \/ (\E i \in TimerIds : TmConsume(i) \/ TmFire(i) \/ TmPollCancelled(i) \/ TmFinishOrReload(i) \/ TmCancel(i))
    \/ TmClearCancelled
    \/ TGLaunch
    \/ TGComplete
    \/ TGConsume

Next ==
    \/ RWStep
    \/ MonStep
    \/ SemCntStep
    \/ TimerTGStep

Spec == Init /\ [][Next]_vars

\* ===========================================================================
\* SAFETY INVARIANTS
\* ===========================================================================
RWMutualExclusion ==
    (mode = "rwlock" /\ rwWrite > 0) =>
        (rwOwner \in Threads /\ (\A t \in Threads : t /= rwOwner => rwHold[t] = 0))

RWShareConsistent ==
    (mode = "rwlock") => (~rwWrapFault /\ rwShare = rwHold[1] + rwHold[2])

RWWaitersExact ==
    (mode = "rwlock") => (rwWaitW = Cardinality({t \in Threads : rwPc[t] = "w_wait"}))

NotifyOnceExclusive ==
    (mode = "monitor_cond") => ~(noNotified /\ noAbandoned)

WaitUntilNoFalseTimeout ==
    (mode = "monitor_cond") => ~(condPc[1] = "done_false" /\ condPred)

SemPermitBounds ==
    (mode = "sem_counter") => (semCount >= 0 /\ semCount <= SemInit)

CounterBounds ==
    (mode = "sem_counter") => (cntVal >= 0 /\ cntVal <= CntInit)

SyncListNoLostWakeup ==
    (mode = "sem_counter" /\ cntVal = 0 /\ cntNotifPc = "n_done") => (cntWaiterPc /= "parked")

TimerCancelCountValid ==
    (mode = "timer_tg") =>
        (tmCancelCnt >= 0 /\ tmCancelCnt = Cardinality({i \in TimerIds : tmLoc[i] \in {"queue", "heap"} /\ ~tmEnabled[i]}))

ThreadGroupAccounting ==
    (mode = "timer_tg") => (tgUnconsumed = tgInFlight + tgQueued)

=============================================================================
