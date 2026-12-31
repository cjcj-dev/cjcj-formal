------------------------- MODULE RtSyncPrimitives -------------------------
(***************************************************************************)
(* Formal TLA+ specification of cjcj-runtime synchronization primitives:   *)
(*   - packages/rt_sync/src/sync_primitives.cj (CJMutex, semAcquireImpl,   *)
(*     semRelease, condWaitOnNode, condNotifyNode, futexWaitMaybeTimed)    *)
(*   - packages/rt_sync/src/sync_saferegion.cj (syncEnterSaferegion,       *)
(*     syncLeaveSaferegion, syncGcPauseBegin, syncGcPauseEnd)              *)
(*   - packages/rt_mem/src/locks.cj (FutexMutex 3-state Drepper mutex)     *)
(*   - packages/rt_sys/src/{futex,platform_darwin,platform_windows}.cj     *)
(*                                                                         *)
(* Scenarios (Threads = 1..3):                                             *)
(*   "mutex_starve"    : 3 mutators on CJMutex (SPINNING=1, STARVING=2,    *)
(*                       LOCKED=4, WAITER_UNIT=8), starvedPtr priority,    *)
(*                       spurious futex wakeup retry, saferegion + GC.     *)
(*   "monitor_cond_one": 2 waiters (reentrant depth 2 & 1, timed) + 1      *)
(*                       notifier (notify) + saferegion + predicate.       *)
(*   "monitor_cond_all": 2 waiters (reentrant depth 2 & 1, timed) + 1      *)
(*                       notifier (notifyAll) + saferegion + predicate.    *)
(*   "saferegion_gc"   : 2 mutators (nested enter/leave + leaveHook) +     *)
(*                       1 GC STW coordinator (Dekker pause gate).         *)
(*   "drepper_futex"   : 3 threads on rt_mem FutexMutex (0/1/2) + wake.    *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS
  BugSkipStarvingGuard,   \* Neg1: allow barging when STARVING is set
  BugSkipPostBeforeCheck, \* Neg2: semRelease checks sleepers before posting sem
  BugSkipSeqBeforeUnlock, \* Neg3: condWaitOnNode samples seq after unlock
  BugSkipSaferegionPark,  \* Neg4: park in futex without entering saferegion
  BugDrepperSkipContended,\* Neg5: Drepper FutexMutex parks without CONTENDED=2
  BugRestoreDepth,        \* Neg6: condWaitOnNode restores ownCount=1 not saved
  BugLeaveHookBeforeGate, \* FIND-4: syncLeaveSaferegion calls leaveHook before GC gate
  BugUnbalancedLeave,     \* FIND-5: outer syncLeaveSaferegion omits depth > 0 guard
  BugEarlyTimeoutBreak    \* FIND-3: condWaitOnNode breaks on clamped WaitOnAddress timeout

VARIABLE s

Threads == 1..3
Mutators2 == 1..2

\* CJMutex.state bit constants (`sync_primitives.cj:71-74`)
SPINNING == 1
STARVING == 2
LOCKED   == 4
UNIT     == 8

\* Drepper FutexMutex states (`rt_mem/src/locks.cj:201-203`)
D_UNLOCKED  == 0
D_LOCKED    == 1
D_CONTENDED == 2

Has(w, b)   == (w \div b) % 2 = 1
Clear(w, b) == IF Has(w, b) THEN w - b ELSE w
Set(w, b)   == IF Has(w, b) THEN w ELSE w + b
Waiters(w)  == w \div UNIT

At(t, p) == s.pc[t] = p

Scenarios == {"mutex_starve", "monitor_cond_one", "monitor_cond_all",
              "saferegion_gc", "drepper_futex"}

StartPc(sc, t) ==
  CASE sc = "mutex_starve" -> "mtry"
    [] sc \in {"monitor_cond_one", "monitor_cond_all"} ->
         IF t \in {1, 2} THEN "cw_lock" ELSE "cn_lock"
    [] sc = "saferegion_gc" ->
         IF t \in {1, 2} THEN "sr_idle" ELSE "gc_idle"
    [] sc = "drepper_futex" -> "dtry"

Init ==
  \E sc \in Scenarios :
    s = [
      sc          |-> sc,
      pc          |-> [t \in Threads |-> StartPc(sc, t)],
      \* CJMutex state (`sync_primitives.cj`)
      word        |-> 0,
      owner       |-> 0,
      ownCount    |-> 0,
      mops        |-> [t \in Threads |-> IF t = 1 THEN 2 ELSE 1],
      spinner     |-> [t \in Threads |-> FALSE],
      starved     |-> [t \in Threads |-> FALSE],
      \* Off-heap SyncWaitNode semaphore (`semAcquireImpl` / `semRelease`)
      sem         |-> 0,
      semWaiters  |-> 0,
      semWakes    |-> 0,
      starvedCnt  |-> 0,
      spurious    |-> 0,
      \* Monitor / CondVar (`condWaitOnNode` / `condNotifyNode`)
      bcast       |-> (sc = "monitor_cond_all"),
      condReady   |-> FALSE,
      seq         |-> 0,
      condWaiters |-> 0,
      seqb        |-> [t \in Threads |-> 0],
      savedCnt    |-> [t \in Threads |-> IF t = 1 THEN 2 ELSE 1],
      clock       |-> 0,
      deadline    |-> [t \in Threads |-> 2],
      res         |-> [t \in Threads |-> "none"],
      \* Saferegion & Dekker GC STW pause (`sync_saferegion.cj`)
      inSafe      |-> [t \in Threads |-> FALSE],
      srDepth     |-> [t \in Threads |-> 0],
      srEnters    |-> [t \in Threads |-> 0],
      srLeaves    |-> [t \in Threads |-> 0],
      gcPause     |-> 0,
      gcStwActive |-> FALSE,
      gcCycles    |-> 0,
      hookInStw   |-> FALSE,
      \* Drepper 3-state FutexMutex (`rt_mem/src/locks.cj`)
      dstate      |-> D_UNLOCKED,
      dwake       |-> 0
    ]

----------------------------------------------------------------------------
\* Scenario 1: CJMutex + Starvation Handoff + Futex Semaphore + Saferegion

\* Fast or slow uncontended/barge acquire (`syncMutexLockCount` / `mutexLockContended:398`)
MutexAcquire(t) ==
  /\ s.sc = "mutex_starve"
  /\ At(t, "mtry")
  /\ ~Has(s.word, LOCKED)
  /\ (~Has(s.word, STARVING) \/ BugSkipStarvingGuard)
  /\ LET w1 == IF s.spinner[t] THEN Clear(s.word, SPINNING) ELSE s.word
     IN s' = [s EXCEPT
          !.word = Set(w1, LOCKED),
          !.owner = t,
          !.ownCount = 1,
          !.spinner[t] = FALSE,
          !.pc[t] = "mcs"]

\* Contended enqueue (`mutexLockContended:410-415`): updates CJMutex.state + starvedPtr
MutexEnqueue(t) ==
  /\ s.sc = "mutex_starve"
  /\ At(t, "mtry")
  /\ (Has(s.word, LOCKED) \/ Has(s.word, STARVING))
  /\ LET w0 == IF s.spinner[t] THEN Clear(s.word, SPINNING) ELSE s.word
         w1 == w0 + UNIT
         w2 == IF s.starved[t] /\ Has(s.word, LOCKED) THEN Set(w1, STARVING) ELSE w1
     IN s' = [s EXCEPT
          !.word = w2,
          !.spinner[t] = FALSE,
          !.starvedCnt = IF s.starved[t] THEN @ + 1 ELSE @,
          !.pc[t] = "msem_reg"]

\* semAcquireImpl:142-151: fast take OR publish sleeper (wPtr++) then recheck
MutexSemReg(t) ==
  /\ s.sc = "mutex_starve"
  /\ At(t, "msem_reg")
  /\ IF s.sem > 0 /\ (s.starved[t] \/ s.starvedCnt = 0)
     THEN s' = [s EXCEPT
            !.sem = @ - 1,
            !.starvedCnt = IF s.starved[t] THEN @ - 1 ELSE @,
            !.pc[t] = "mwoken"]
     ELSE s' = [s EXCEPT
            !.semWaiters = @ + 1,
            !.pc[t] = "msem_chk"]

MutexSemCheckOrPark(t) ==
  /\ s.sc = "mutex_starve"
  /\ At(t, "msem_chk")
  /\ IF s.sem > 0 /\ (s.starved[t] \/ s.starvedCnt = 0)
     THEN s' = [s EXCEPT
            !.sem = @ - 1,
            !.semWaiters = @ - 1,
            !.starvedCnt = IF s.starved[t] THEN @ - 1 ELSE @,
            !.pc[t] = "mwoken"]
     ELSE IF BugSkipSaferegionPark
     THEN s' = [s EXCEPT !.pc[t] = "mpark"]
     ELSE s' = [s EXCEPT
            !.inSafe[t] = TRUE,
            !.srDepth[t] = 1,
            !.srEnters[t] = @ + 1,
            !.pc[t] = "mpark"]

\* Spurious wakeup (`EINTR`/`EAGAIN`) while parked in osAddrWait32: rechecks sem and stays parked
MutexSpuriousWake(t) ==
  /\ s.sc = "mutex_starve"
  /\ At(t, "mpark")
  /\ s.spurious < 1
  /\ s' = [s EXCEPT !.spurious = @ + 1]

\* Wake from futex when permit is available AND woken (semWakes > 0 or sem was posted after reg)
MutexSemWake(t) ==
  /\ s.sc = "mutex_starve"
  /\ At(t, "mpark")
  /\ s.sem > 0
  /\ s.semWakes > 0
  /\ (s.starved[t] \/ s.starvedCnt = 0)
  /\ s' = [s EXCEPT
       !.sem = @ - 1,
       !.semWakes = @ - 1,
       !.semWaiters = @ - 1,
       !.pc[t] = IF BugSkipSaferegionPark THEN "mwoken_dec" ELSE "mleave_sr"]

\* Leave saferegion via Dekker gate (`syncLeaveSaferegion:387-403`): blocked while gcPause > 0
MutexLeaveSaferegion(t) ==
  /\ s.sc = "mutex_starve"
  /\ At(t, "mleave_sr")
  /\ s.gcPause = 0
  /\ s' = [s EXCEPT
       !.inSafe[t] = FALSE,
       !.srDepth[t] = 0,
       !.srLeaves[t] = @ + 1,
       !.pc[t] = "mwoken_dec"]

MutexDecStarved(t) ==
  /\ s.sc = "mutex_starve"
  /\ At(t, "mwoken_dec")
  /\ s' = [s EXCEPT
       !.starvedCnt = IF s.starved[t] THEN @ - 1 ELSE @,
       !.pc[t] = "mwoken"]

\* Woken waiter checks STARVING (`mutexLockContended:422-438`)
MutexWokenNormal(t) ==
  /\ s.sc = "mutex_starve"
  /\ At(t, "mwoken")
  /\ ~Has(s.word, STARVING)
  /\ \E st \in {s.starved[t], TRUE} :
       s' = [s EXCEPT
         !.starved[t] = st,
         !.spinner[t] = TRUE,
         !.pc[t] = "mtry"]

MutexWokenStarving(t) ==
  /\ s.sc = "mutex_starve"
  /\ At(t, "mwoken")
  /\ Has(s.word, STARVING)
  /\ LET clearSt == (~s.starved[t]) \/ (Waiters(s.word) < 2)
         dec     == (UNIT - LOCKED) + (IF clearSt THEN STARVING ELSE 0)
     IN /\ s.word >= dec
        /\ s' = [s EXCEPT
             !.word = @ - dec,
             !.owner = t,
             !.ownCount = 1,
             !.pc[t] = "mcs"]

\* Unlock (`syncMutexUnlockCount:464-480`)
MutexAfterUnlock(t) == IF s.mops[t] > 1 THEN "mtry" ELSE "mdone"
MutexNextOps(t) == IF s.mops[t] > 1 THEN s.mops[t] - 1 ELSE 0

MutexUnlockSub(t) ==
  /\ s.sc = "mutex_starve"
  /\ At(t, "mcs")
  /\ s.owner = t
  /\ LET rem == s.word - LOCKED
     IN IF rem < UNIT
        THEN s' = [s EXCEPT !.word = rem, !.owner = 0, !.ownCount = 0,
                            !.mops[t] = MutexNextOps(t), !.pc[t] = MutexAfterUnlock(t)]
        ELSE IF Has(rem, STARVING)
        THEN s' = [s EXCEPT !.word = rem, !.owner = 0, !.ownCount = 0, !.pc[t] = "mrel_post"]
        ELSE s' = [s EXCEPT !.word = rem, !.owner = 0, !.ownCount = 0, !.pc[t] = "munlock_res"]

MutexUnlockReserve(t) ==
  /\ s.sc = "mutex_starve"
  /\ At(t, "munlock_res")
  /\ IF Waiters(s.word) = 0 \/ Has(s.word, LOCKED) \/ Has(s.word, SPINNING) \/ Has(s.word, STARVING)
     THEN s' = [s EXCEPT !.mops[t] = MutexNextOps(t), !.pc[t] = MutexAfterUnlock(t)]
     ELSE s' = [s EXCEPT
            !.word = Set(@ - UNIT, SPINNING),
            !.pc[t] = "mrel_post"]

\* semRelease:199-203: post permit before checking sleepers (Neg2 swaps order!)
MutexSemPost(t) ==
  /\ s.sc = "mutex_starve"
  /\ At(t, "mrel_post")
  /\ s' = [s EXCEPT
       !.sem = @ + 1,
       !.semWakes = IF s.semWaiters > 0 /\ (\E u \in Threads : At(u, "mpark")) THEN @ + 1 ELSE @,
       !.mops[t] = MutexNextOps(t),
       !.pc[t] = MutexAfterUnlock(t)]

\* Notice: when BugSkipPostBeforeCheck is TRUE, a sleeper that passes semWaiters++ AFTER
\* semRelease read semWaiters==0 can still miss the wake if sem was posted AFTER the sleeper
\* read sem==0! We model that exact split step explicitly below:
MutexSemPostBugSplit1(t) ==
  /\ BugSkipPostBeforeCheck
  /\ s.sc = "mutex_starve"
  /\ At(t, "mrel_post")
  /\ s.semWaiters = 0
  /\ s' = [s EXCEPT !.pc[t] = "mrel_post_nowake"]

MutexSemPostBugSplit2(t) ==
  /\ BugSkipPostBeforeCheck
  /\ s.sc = "mutex_starve"
  /\ At(t, "mrel_post_nowake")
  /\ s' = [s EXCEPT !.sem = @ + 1, !.mops[t] = MutexNextOps(t), !.pc[t] = MutexAfterUnlock(t)]

\* Concurrent GC STW pause during mutex contention (proves parked mutators don't stall GC)
MutexGcBegin ==
  /\ s.sc = "mutex_starve"
  /\ s.gcPause = 0
  /\ s.gcCycles < 1
  /\ \E t \in Threads : At(t, "mpark")
  /\ s' = [s EXCEPT !.gcPause = 1, !.gcCycles = @ + 1]

MutexGcEnterStw ==
  /\ s.sc = "mutex_starve"
  /\ s.gcPause = 1
  /\ ~s.gcStwActive
  /\ \A t \in Threads : s.inSafe[t] \/ At(t, "mdone")
  /\ s' = [s EXCEPT !.gcStwActive = TRUE]

MutexGcEnd ==
  /\ s.sc = "mutex_starve"
  /\ s.gcPause = 1
  /\ s' = [s EXCEPT !.gcPause = 0, !.gcStwActive = FALSE]

----------------------------------------------------------------------------
\* Scenario 2: Monitor / CondVar Wait + Notify / NotifyAll + Timed Wait + Saferegion

CondWaiterLock(w) ==
  /\ s.sc \in {"monitor_cond_one", "monitor_cond_all"}
  /\ w \in Mutators2
  /\ At(w, "cw_lock")
  /\ ~Has(s.word, LOCKED)
  /\ s' = [s EXCEPT
       !.word = Set(@, LOCKED),
       !.owner = w,
       !.ownCount = s.savedCnt[w],
       !.pc[w] = "cw_reg"]

\* condWaitOnNode: check monitor predicate; if ready, finish without waiting;
\* otherwise sample seqBefore and unlock mutex (Neg3 unlocks BEFORE sampling seq!)
CondWaiterRegAndUnlock(w) ==
  /\ s.sc \in {"monitor_cond_one", "monitor_cond_all"}
  /\ w \in Mutators2
  /\ At(w, "cw_reg")
  /\ IF s.condReady
     THEN s' = [s EXCEPT
            !.word = Clear(@, LOCKED),
            !.owner = 0,
            !.ownCount = 0,
            !.res[w] = "ready",
            !.pc[w] = "cdone"]
     ELSE IF BugSkipSeqBeforeUnlock
     THEN \* Buggy: unlock first, sample seq later
          s' = [s EXCEPT
            !.word = Clear(@, LOCKED),
            !.owner = 0,
            !.ownCount = 0,
            !.pc[w] = "cw_seqlate"]
     ELSE s' = [s EXCEPT
            !.seqb[w] = s.seq,
            !.condWaiters = @ + 1,
            !.word = Clear(@, LOCKED),
            !.owner = 0,
            !.ownCount = 0,
            !.pc[w] = "cw_check"]

CondWaiterSeqLate(w) ==
  /\ s.sc \in {"monitor_cond_one", "monitor_cond_all"}
  /\ w \in Mutators2
  /\ At(w, "cw_seqlate")
  /\ s' = [s EXCEPT
       !.seqb[w] = s.seq,
       !.condWaiters = @ + 1,
       !.pc[w] = "cw_check"]

CondWaiterCheckOrPark(w) ==
  /\ s.sc \in {"monitor_cond_one", "monitor_cond_all"}
  /\ w \in Mutators2
  /\ At(w, "cw_check")
  /\ IF s.seq # s.seqb[w]
     THEN s' = [s EXCEPT !.condWaiters = @ - 1, !.res[w] = "notified", !.pc[w] = "cw_reacq"]
     ELSE IF s.clock >= s.deadline[w]
     THEN s' = [s EXCEPT !.condWaiters = @ - 1, !.res[w] = "timeout", !.pc[w] = "cw_reacq"]
     ELSE IF BugSkipSaferegionPark
     THEN s' = [s EXCEPT !.pc[w] = "cpark"]
     ELSE s' = [s EXCEPT
            !.inSafe[w] = TRUE,
            !.srDepth[w] = 1,
            !.srEnters[w] = @ + 1,
            !.pc[w] = "cpark"]

\* Wake by notification (`seq # seqb[w]`)
CondWaiterNotified(w) ==
  /\ s.sc \in {"monitor_cond_one", "monitor_cond_all"}
  /\ w \in Mutators2
  /\ At(w, "cpark")
  /\ s.seq # s.seqb[w]
  /\ s' = [s EXCEPT
       !.res[w] = "notified",
       !.pc[w] = IF BugSkipSaferegionPark THEN "cw_unreg" ELSE "cw_leave_sr"]

\* Wake by timeout: either real deadline reached, or FIND-3 early clamped timeout break
CondWaiterTimeout(w) ==
  /\ s.sc \in {"monitor_cond_one", "monitor_cond_all"}
  /\ w \in Mutators2
  /\ At(w, "cpark")
  /\ s.seq = s.seqb[w]
  /\ (s.clock >= s.deadline[w] \/ (BugEarlyTimeoutBreak /\ s.clock = 1 /\ s.clock < s.deadline[w]))
  /\ s' = [s EXCEPT
       !.res[w] = "timeout",
       !.pc[w] = IF BugSkipSaferegionPark THEN "cw_unreg" ELSE "cw_leave_sr"]

CondWaiterLeaveSr(w) ==
  /\ s.sc \in {"monitor_cond_one", "monitor_cond_all"}
  /\ w \in Mutators2
  /\ At(w, "cw_leave_sr")
  /\ s.gcPause = 0
  /\ s' = [s EXCEPT
       !.inSafe[w] = FALSE,
       !.srDepth[w] = 0,
       !.srLeaves[w] = @ + 1,
       !.pc[w] = "cw_unreg"]

CondWaiterUnreg(w) ==
  /\ s.sc \in {"monitor_cond_one", "monitor_cond_all"}
  /\ w \in Mutators2
  /\ At(w, "cw_unreg")
  /\ s' = [s EXCEPT !.condWaiters = @ - 1, !.pc[w] = "cw_reacq"]

CondWaiterReacquire(w) ==
  /\ s.sc \in {"monitor_cond_one", "monitor_cond_all"}
  /\ w \in Mutators2
  /\ At(w, "cw_reacq")
  /\ ~Has(s.word, LOCKED)
  /\ s' = [s EXCEPT
       !.word = Set(@, LOCKED),
       !.owner = w,
       !.ownCount = IF BugRestoreDepth THEN 1 ELSE s.savedCnt[w],
       !.pc[w] = "cafter"]

CondWaiterFinish(w) ==
  /\ s.sc \in {"monitor_cond_one", "monitor_cond_all"}
  /\ w \in Mutators2
  /\ At(w, "cafter")
  /\ s.owner = w
  /\ s' = [s EXCEPT
       !.word = Clear(@, LOCKED),
       !.owner = 0,
       !.ownCount = 0,
       !.pc[w] = "cdone"]

\* Notifier thread (t = 3): acquires mutex, sets condReady, bumps seq, unlocks mutex
CondNotifierLock ==
  /\ s.sc \in {"monitor_cond_one", "monitor_cond_all"}
  /\ At(3, "cn_lock")
  /\ ~Has(s.word, LOCKED)
  /\ s' = [s EXCEPT !.word = Set(@, LOCKED), !.owner = 3, !.ownCount = 1, !.pc[3] = "cn_notify"]

CondNotifierNotify ==
  /\ s.sc \in {"monitor_cond_one", "monitor_cond_all"}
  /\ At(3, "cn_notify")
  /\ s.owner = 3
  /\ s' = [s EXCEPT
       !.condReady = TRUE,
       !.seq = @ + 1,
       !.word = Clear(@, LOCKED),
       !.owner = 0,
       !.ownCount = 0,
       !.pc[3] = "cdone"]

\* Monotonic clock tick (0 -> 1 -> 2)
CondClockTick ==
  /\ s.sc \in {"monitor_cond_one", "monitor_cond_all"}
  /\ s.clock < 2
  /\ \E w \in Mutators2 : At(w, "cpark")
  /\ s' = [s EXCEPT !.clock = @ + 1]

----------------------------------------------------------------------------
\* Scenario 3: Saferegion Nesting + leaveHook + Dekker GC STW Gate

SrEnterOuter(t) ==
  /\ s.sc = "saferegion_gc"
  /\ t \in Mutators2
  /\ At(t, "sr_idle")
  /\ s' = [s EXCEPT
       !.inSafe[t] = TRUE,
       !.srDepth[t] = 1,
       !.srEnters[t] = @ + 1,
       !.pc[t] = "sr_in1"]

SrEnterNested(t) ==
  /\ s.sc = "saferegion_gc"
  /\ t \in Mutators2
  /\ At(t, "sr_in1")
  /\ s' = [s EXCEPT !.srDepth[t] = 2, !.pc[t] = "sr_in2"]

SrLeaveNested(t) ==
  /\ s.sc = "saferegion_gc"
  /\ t \in Mutators2
  /\ At(t, "sr_in2")
  /\ s' = [s EXCEPT !.srDepth[t] = 1, !.pc[t] = "sr_in1_done"]

\* Outer leave: FIND-4 calls leaveHook BEFORE Dekker gcPause gate!
SrLeaveOuterHook(t) ==
  /\ s.sc = "saferegion_gc"
  /\ t \in Mutators2
  /\ At(t, "sr_in1") \/ At(t, "sr_in1_done")
  /\ IF BugLeaveHookBeforeGate
     THEN s' = [s EXCEPT
            !.hookInStw = (@ \/ s.gcPause > 0),
            !.pc[t] = "sr_dekker"]
     ELSE s' = [s EXCEPT !.pc[t] = "sr_dekker"]

\* Dekker exit gate (`syncLeaveSaferegion:387-406`): only exits when gcPause = 0
SrLeaveOuterGate(t) ==
  /\ s.sc = "saferegion_gc"
  /\ t \in Mutators2
  /\ At(t, "sr_dekker")
  /\ s.gcPause = 0
  /\ s' = [s EXCEPT
       !.inSafe[t] = FALSE,
       !.srDepth[t] = 0,
       !.srLeaves[t] = @ + 1,
       !.pc[t] = "sr_left"]

\* Redundant outer leave on depth = 0 (`sync_saferegion.cj:366-406`): FIND-5
SrDoubleLeave(t) ==
  /\ s.sc = "saferegion_gc"
  /\ t \in Mutators2
  /\ At(t, "sr_left")
  /\ IF BugUnbalancedLeave
     THEN s' = [s EXCEPT !.srLeaves[t] = @ + 1, !.pc[t] = "sr_done"]
     ELSE s' = [s EXCEPT !.pc[t] = "sr_done"]

GcPauseBegin ==
  /\ s.sc = "saferegion_gc"
  /\ At(3, "gc_idle")
  /\ s' = [s EXCEPT !.gcPause = 1, !.pc[3] = "gc_wait"]

GcPauseObserveSafe ==
  /\ s.sc = "saferegion_gc"
  /\ At(3, "gc_wait")
  /\ \A t \in Mutators2 : s.inSafe[t] \/ At(t, "sr_done")
  /\ s' = [s EXCEPT !.gcStwActive = TRUE, !.pc[3] = "gc_stw"]

GcPauseEnd ==
  /\ s.sc = "saferegion_gc"
  /\ At(3, "gc_stw")
  /\ s' = [s EXCEPT !.gcPause = 0, !.gcStwActive = FALSE, !.pc[3] = "sr_done"]

----------------------------------------------------------------------------
\* Scenario 4: Drepper 3-State FutexMutex (`rt_mem/src/locks.cj:201-278`)

DrepperTryFast(t) ==
  /\ s.sc = "drepper_futex"
  /\ At(t, "dtry")
  /\ IF s.dstate = D_UNLOCKED
     THEN s' = [s EXCEPT !.dstate = D_LOCKED, !.pc[t] = "dcs"]
     ELSE s' = [s EXCEPT !.pc[t] = "dcont"]

DrepperSetContended(t) ==
  /\ s.sc = "drepper_futex"
  /\ At(t, "dcont")
  /\ IF BugDrepperSkipContended
     THEN \* Buggy: does NOT mark CONTENDED (2), parks directly if locked
          IF s.dstate = D_UNLOCKED
          THEN s' = [s EXCEPT !.dstate = D_LOCKED, !.pc[t] = "dcs"]
          ELSE s' = [s EXCEPT !.pc[t] = "dpark"]
     ELSE \* atomicExchangeU32(state, D_CONTENDED)
          IF s.dstate = D_UNLOCKED
          THEN s' = [s EXCEPT !.dstate = D_CONTENDED, !.pc[t] = "dcs"]
          ELSE s' = [s EXCEPT !.dstate = D_CONTENDED, !.pc[t] = "dpark"]

\* osAddrWait32 wakes on explicit wake token (`dwake > 0`) or spurious wakeup
DrepperWake(t) ==
  /\ s.sc = "drepper_futex"
  /\ At(t, "dpark")
  /\ (s.dwake > 0 \/ s.spurious < 1)
  /\ IF s.dwake > 0
     THEN IF BugDrepperSkipContended
          THEN IF s.dstate = D_UNLOCKED
               THEN s' = [s EXCEPT !.dstate = D_LOCKED, !.dwake = @ - 1, !.pc[t] = "dcs"]
               ELSE s' = [s EXCEPT !.dwake = @ - 1]
          ELSE IF s.dstate = D_UNLOCKED
               THEN s' = [s EXCEPT !.dstate = D_CONTENDED, !.dwake = @ - 1, !.pc[t] = "dcs"]
               ELSE s' = [s EXCEPT !.dstate = D_CONTENDED, !.dwake = @ - 1]
     ELSE \* spurious wakeup
          IF BugDrepperSkipContended
          THEN IF s.dstate = D_UNLOCKED
               THEN s' = [s EXCEPT !.dstate = D_LOCKED, !.spurious = @ + 1, !.pc[t] = "dcs"]
               ELSE s' = [s EXCEPT !.spurious = @ + 1]
          ELSE IF s.dstate = D_UNLOCKED
               THEN s' = [s EXCEPT !.dstate = D_CONTENDED, !.spurious = @ + 1, !.pc[t] = "dcs"]
               ELSE s' = [s EXCEPT !.dstate = D_CONTENDED, !.spurious = @ + 1]

\* futexMutexUnlock: exchange to UNLOCKED; only wake kernel if prev == CONTENDED (2)
DrepperUnlock(t) ==
  /\ s.sc = "drepper_futex"
  /\ At(t, "dcs")
  /\ LET hadWaiter == (s.dstate = D_CONTENDED)
         anyParked == (\E u \in Threads : At(u, "dpark"))
     IN s' = [s EXCEPT
          !.dstate = D_UNLOCKED,
          !.dwake = IF hadWaiter /\ anyParked THEN @ + 1 ELSE @,
          !.pc[t] = "ddone"]

----------------------------------------------------------------------------
\* Terminal stuttering (prevents spurious TLC deadlock on completed runs)

AllDone ==
  \A t \in Threads : s.pc[t] \in {"mdone", "cdone", "sr_done", "ddone"}

DoneStutter ==
  /\ AllDone
  /\ s.gcPause = 0
  /\ UNCHANGED s

Next ==
  \/ (\E t \in Threads :
        MutexAcquire(t) \/ MutexEnqueue(t) \/ MutexSemReg(t) \/ MutexSemCheckOrPark(t) \/
        MutexSpuriousWake(t) \/ MutexSemWake(t) \/
        MutexLeaveSaferegion(t) \/ MutexDecStarved(t) \/
        MutexWokenNormal(t) \/ MutexWokenStarving(t) \/
        MutexUnlockSub(t) \/ MutexUnlockReserve(t) \/ MutexSemPost(t) \/
        MutexSemPostBugSplit1(t) \/ MutexSemPostBugSplit2(t) \/
        CondWaiterLock(t) \/ CondWaiterRegAndUnlock(t) \/ CondWaiterSeqLate(t) \/
        CondWaiterCheckOrPark(t) \/ CondWaiterNotified(t) \/ CondWaiterTimeout(t) \/
        CondWaiterLeaveSr(t) \/ CondWaiterUnreg(t) \/
        CondWaiterReacquire(t) \/ CondWaiterFinish(t) \/
        SrEnterOuter(t) \/ SrEnterNested(t) \/ SrLeaveNested(t) \/
        SrLeaveOuterHook(t) \/ SrLeaveOuterGate(t) \/ SrDoubleLeave(t) \/
        DrepperTryFast(t) \/ DrepperSetContended(t) \/ DrepperWake(t) \/ DrepperUnlock(t))
  \/ MutexGcBegin \/ MutexGcEnterStw \/ MutexGcEnd
  \/ CondNotifierLock \/ CondNotifierNotify \/ CondClockTick
  \/ GcPauseBegin \/ GcPauseObserveSafe \/ GcPauseEnd
  \/ DoneStutter

Spec == Init /\ [][Next]_s

----------------------------------------------------------------------------
\* Safety & Liveness-via-Safety Invariants

TypeOK ==
  /\ s.sc \in Scenarios
  /\ s.word \in Nat
  /\ s.owner \in 0..3
  /\ s.ownCount \in 0..4
  /\ s.sem \in Nat
  /\ s.semWaiters \in 0..3
  /\ s.semWakes \in Nat
  /\ s.starvedCnt \in 0..3
  /\ s.condWaiters \in 0..2
  /\ s.gcPause \in 0..1
  /\ s.dstate \in {D_UNLOCKED, D_LOCKED, D_CONTENDED}

MutexMutualExclusion ==
  /\ Cardinality({t \in Threads : At(t, "mcs")}) <= 1
  /\ (\A t \in Threads : At(t, "mcs") => Has(s.word, LOCKED) /\ s.owner = t /\ s.ownCount >= 1)
  /\ Cardinality({t \in Threads : At(t, "cw_reg") \/ At(t, "cafter") \/ At(t, "cn_notify")}) <= 1
  /\ Cardinality({t \in Threads : At(t, "dcs")}) <= 1
  /\ (\A t \in Threads : At(t, "dcs") => s.dstate \in {D_LOCKED, D_CONTENDED})

StarvingHandoffSafe ==
  (s.sc = "mutex_starve" /\ Has(s.word, STARVING) /\ ~Has(s.word, LOCKED)) =>
    (/\ \A t \in Threads : ~At(t, "mcs")
     /\ ~Has(s.word, SPINNING)
     /\ Waiters(s.word) >= 1)

NoLostWakeup ==
  /\ (s.sc = "mutex_starve") =>
       ~((\A t \in Threads : At(t, "mpark") \/ At(t, "mdone"))
         /\ (\E t \in Threads : At(t, "mpark"))
         /\ (s.sem = 0 \/ s.semWakes = 0)
         /\ ~Has(s.word, LOCKED))
  /\ (s.sc \in {"monitor_cond_one", "monitor_cond_all"}) =>
       ~(At(3, "cdone")
         /\ s.clock < 2
         /\ IF s.bcast
            THEN (\E w \in Mutators2 : At(w, "cpark") /\ s.seq = s.seqb[w])
            ELSE (\A w \in Mutators2 : At(w, "cpark") /\ s.seq = s.seqb[w]))
  /\ (s.sc = "drepper_futex") =>
       ~((\A t \in Threads : At(t, "dpark") \/ At(t, "ddone"))
         /\ (\E t \in Threads : At(t, "dpark"))
         /\ s.dstate = D_UNLOCKED
         /\ s.dwake = 0)

MonitorDepthPreserved ==
  (s.sc \in {"monitor_cond_one", "monitor_cond_all"}) =>
    \A w \in Mutators2 : At(w, "cafter") => (s.owner = w /\ s.ownCount = s.savedCnt[w])

ParkedMutatorInSaferegion ==
  \A t \in Threads : (At(t, "mpark") \/ At(t, "cpark")) => (s.inSafe[t] /\ s.srDepth[t] >= 1)

GcStwMutualExclusion ==
  s.gcStwActive =>
    \A t \in Threads :
      (s.sc = "mutex_starve" => (s.inSafe[t] \/ At(t, "mdone")))
      /\ (s.sc = "saferegion_gc" /\ t \in Mutators2 => (s.inSafe[t] \/ At(t, "sr_done")))

LeaveHookNotInStw ==
  ~s.hookInStw

SaferegionBalanced ==
  \A t \in Threads :
    /\ s.srLeaves[t] <= s.srEnters[t]
    /\ (s.srDepth[t] = 0 => s.srLeaves[t] = s.srEnters[t])
    /\ (s.srDepth[t] > 0 => s.srLeaves[t] + 1 = s.srEnters[t])

TimedWaitHonorsDeadline ==
  \A w \in Mutators2 :
    (s.res[w] = "timeout") => (s.clock >= s.deadline[w])

=============================================================================
