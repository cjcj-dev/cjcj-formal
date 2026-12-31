--------------------------- MODULE MnWorkStealTimer ---------------------------
\* Formal TLA+ specification of the cjcj-runtime M:N work-stealing scheduler,
\* 4-ary timer heap lifecycle, and carrier/preemption/binding invariants
\* (`packages/rt_sched/{sched_live,work_deque,timer_live,standalone,netpoll_live}.cj`).
\*
\* Covers:
\*   1. Lock-free local runqueue (`runnext` + Chase-Lev/FIFO ring `runqGrab`/
\*      `runqPutBatch`) + global runqueue batching + idle-P parking/unparking
\*      (`spinning` / `needSpinning` / `retry` handoff, lost-wakeup freedom).
\*   2. Timer heap insert / cancel / fire / periodic re-arm / `TimerRelease`
\*      serialization / concurrent wakeup / shutdown drain.
\*   3. `CJT_FLAG_AWAITING_FIRST`, standalone `dispatchSlot`/`returnFromTask`
\*      preemption target, OS-thread-bound `SyscallExit`, and `SCHD_TYPE_FOREIGN`
\*      `ParkInForeign` self-deadlock freedom.

EXTENDS Integers, Sequences, FiniteSets

CONSTANTS
    PROCS,          \* e.g. {0, 1}
    TASKS,          \* e.g. {1, 2}
    TIMERS,         \* e.g. {1, 2}
    LOCAL_CAP,      \* e.g. 2 (ring capacity per P)
    \* Negative-control toggles (all FALSE in clean model)
    NEG_DROP_NEED_SPINNING,
    NEG_NO_STEAL_CAS,
    NEG_PARK_IDLE_WITH_WORK,
    NEG_TIMER_NO_LOCK_RELEASE,
    \* Shipped-code [FIND] reproduction toggles (all FALSE in clean model)
    FIND_BOUND_SYSCALL_EXIT,
    FIND_DISPATCH_SLOT_PREEMPT,
    FIND_FOREIGN_TIMER_PARK,
    FIND_PERIODIC_TIMER_HOL,
    FIND_MRAW_AWAITING_FIRST

VARIABLES
    \* --- Scheduler & Processor state ---
    schState,       \* "RUNNING" | "EXITED"
    procState,      \* [PROCS -> "IDLE" | "RUNNING" | "EXITING"]
    idleMask,       \* [PROCS -> BOOLEAN]
    searching,      \* [PROCS -> BOOLEAN]
    searchCount,    \* Nat (SCH_OFF_THR_SEARCH_NUM)
    needSpinning,   \* BOOLEAN (SCH_NEED_SPINNING)
    retryFlag,      \* BOOLEAN (SCH_RETRY)
    runnext,        \* [PROCS -> TASKS \cup {0}]
    localq,         \* [PROCS -> Seq(TASKS)]
    globq,          \* Seq(TASKS)
    \* --- Task & Carrier state ---
    taskState,      \* [TASKS -> "NEW" | "READY" | "RUNNING" | "PENDING" | "DONE"]
    taskOwner,      \* [TASKS -> PROCS \cup {-1}]
    taskRunCount,   \* [TASKS -> Nat]
    awaitingFirst,  \* [TASKS -> BOOLEAN] (CJT_FLAG_AWAITING_FIRST)
    preemptTarget,  \* [PROCS -> "NONE" | "CJT0" | "TASK"]
    \* --- OS-thread binding & Foreign park sub-protocol ---
    boundTask,      \* TASKS \cup {0}
    boundOnIdleList,\* BOOLEAN
    boundStranded,  \* BOOLEAN
    foreignState,   \* "RUNNING" | "SLEEP" | "DONE" | "SELF_DEADLOCK"
    \* --- 4-ary Timer Heap state ---
    timerState,     \* [TIMERS -> "NONE"|"WAITING"|"RUNNING"|"RUNNING_STOPPED"|"STOPPED"|"REMOVED"|"FREED"]
    timerPeriodic,  \* [TIMERS -> BOOLEAN]
    timerDue,       \* [TIMERS -> BOOLEAN]
    timerAutoRel,   \* [TIMERS -> BOOLEAN]
    timerInHeap,    \* [TIMERS -> BOOLEAN]
    timerFireCount, \* [TIMERS -> Nat]
    timerUaf,       \* BOOLEAN
    timerHoLBlocked \* BOOLEAN

vars == <<
    schState, procState, idleMask, searching, searchCount, needSpinning,
    retryFlag, runnext, localq, globq,
    taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
    boundTask, boundOnIdleList, boundStranded, foreignState,
    timerState, timerPeriodic, timerDue, timerAutoRel, timerInHeap,
    timerFireCount, timerUaf, timerHoLBlocked
>>

FreeProcs == { p \in PROCS : procState[p] = "IDLE" }
FreeCount == Cardinality(FreeProcs)
SearchProcs == { p \in PROCS : searching[p] }

ProcHasLocalWork(p) == runnext[p] # 0 \/ Len(localq[p]) > 0
AnyLocalWork == \E p \in PROCS : ProcHasLocalWork(p)
AnyDueTimer == \E tm \in TIMERS : timerInHeap[tm] /\ timerDue[tm] /\ timerState[tm] = "WAITING"
AnyRunnableWork == Len(globq) > 0 \/ AnyLocalWork \/ AnyDueTimer

Init ==
    /\ schState = "RUNNING"
    /\ procState = [p \in PROCS |-> IF p = 0 THEN "RUNNING" ELSE "IDLE"]
    /\ idleMask = [p \in PROCS |-> p # 0]
    /\ searching = [p \in PROCS |-> FALSE]
    /\ searchCount = 0
    /\ needSpinning = FALSE
    /\ retryFlag = FALSE
    /\ runnext = [p \in PROCS |-> 0]
    /\ localq = [p \in PROCS |-> <<>>]
    /\ globq = <<>>
    /\ taskState = [t \in TASKS |-> "NEW"]
    /\ taskOwner = [t \in TASKS |-> -1]
    /\ taskRunCount = [t \in TASKS |-> 0]
    /\ awaitingFirst = [t \in TASKS |-> TRUE]
    /\ preemptTarget = [p \in PROCS |-> IF p = 0 THEN "CJT0" ELSE "NONE"]
    /\ boundTask = 0
    /\ boundOnIdleList = FALSE
    /\ boundStranded = FALSE
    /\ foreignState = "RUNNING"
    /\ timerState = [tm \in TIMERS |-> "NONE"]
    /\ timerPeriodic = [tm \in TIMERS |-> (tm = 1)]
    /\ timerDue = [tm \in TIMERS |-> FALSE]
    /\ timerAutoRel = [tm \in TIMERS |-> FALSE]
    /\ timerInHeap = [tm \in TIMERS |-> FALSE]
    /\ timerFireCount = [tm \in TIMERS |-> 0]
    /\ timerUaf = FALSE
    /\ timerHoLBlocked = FALSE

\* Atomic `elect(sch, 0)` helper (`sched_live.cj:3113-3144`).
ElectWake ==
    IF schState = "RUNNING" /\ searchCount = 0 /\ ~needSpinning THEN
        IF FreeCount > 0 THEN
            \E q \in FreeProcs :
                /\ procState' = [procState EXCEPT ![q] = "RUNNING"]
                /\ idleMask' = [idleMask EXCEPT ![q] = FALSE]
                /\ searching' = [searching EXCEPT ![q] = TRUE]
                /\ searchCount' = 1
                /\ needSpinning' = FALSE
                /\ retryFlag' = FALSE
                /\ preemptTarget' = [preemptTarget EXCEPT ![q] = "CJT0"]
        ELSE
            /\ UNCHANGED <<procState, idleMask, searching, searchCount, retryFlag, preemptTarget>>
            /\ needSpinning' = IF NEG_DROP_NEED_SPINNING THEN FALSE ELSE TRUE
    ELSE
        UNCHANGED <<procState, idleMask, searching, searchCount, needSpinning, retryFlag, preemptTarget>>

\* `resetSpinning(sch, thr)` on dispatch (`sched_live.cj:2855-2858,3521-3522`):
\* Drops p's search credit and immediately calls `elect(sch, 0)` if searchCount reaches 0.
ResetSpinningOnDispatch(p, targetMode) ==
    IF searching[p] THEN
        LET sAfter == searchCount - 1
        IN
        IF sAfter = 0 /\ ~needSpinning /\ FreeCount > 0 THEN
            \E q \in FreeProcs :
                /\ procState' = [procState EXCEPT ![q] = "RUNNING"]
                /\ idleMask' = [idleMask EXCEPT ![q] = FALSE]
                /\ searching' = [searching EXCEPT ![p] = FALSE, ![q] = TRUE]
                /\ searchCount' = 1
                /\ needSpinning' = FALSE
                /\ retryFlag' = FALSE
                /\ preemptTarget' = [preemptTarget EXCEPT ![p] = targetMode, ![q] = "CJT0"]
        ELSE
            /\ UNCHANGED <<procState, idleMask, retryFlag>>
            /\ searching' = [searching EXCEPT ![p] = FALSE]
            /\ searchCount' = sAfter
            /\ needSpinning' = IF sAfter = 0 /\ ~needSpinning /\ ~NEG_DROP_NEED_SPINNING
                               THEN TRUE ELSE needSpinning
            /\ preemptTarget' = [preemptTarget EXCEPT ![p] = targetMode]
    ELSE
        /\ UNCHANGED <<procState, idleMask, searching, searchCount, needSpinning, retryFlag>>
        /\ preemptTarget' = [preemptTarget EXCEPT ![p] = targetMode]

\* ---------------------------------------------------------------------------
\* 1. Work-Stealing Scheduler Actions
\* ---------------------------------------------------------------------------

SpawnLocal(p, t) ==
    /\ schState = "RUNNING"
    /\ procState[p] = "RUNNING"
    /\ taskState[t] = "NEW"
    /\ (t = 1 \/ taskState[1] # "NEW")
    /\ taskState' = [taskState EXCEPT ![t] = "READY"]
    /\ awaitingFirst' = [awaitingFirst EXCEPT ![t] = TRUE]
    /\ IF runnext[p] = 0 THEN
           /\ runnext' = [runnext EXCEPT ![p] = t]
           /\ UNCHANGED <<localq, globq>>
       ELSE IF Len(localq[p]) < LOCAL_CAP THEN
           /\ runnext' = [runnext EXCEPT ![p] = t]
           /\ localq' = [localq EXCEPT ![p] = Append(@, runnext[p])]
           /\ UNCHANGED globq
       ELSE
           /\ runnext' = [runnext EXCEPT ![p] = t]
           /\ globq' = Append(Append(globq, Head(localq[p])), runnext[p])
           /\ localq' = [localq EXCEPT ![p] = Tail(localq[p])]
    /\ ElectWake
    /\ UNCHANGED <<schState, taskOwner, taskRunCount, boundTask, boundOnIdleList,
                   boundStranded, foreignState, timerState, timerPeriodic, timerDue,
                   timerAutoRel, timerInHeap, timerFireCount, timerUaf, timerHoLBlocked>>

SpawnGlobal(t) ==
    /\ schState = "RUNNING"
    /\ taskState[t] = "NEW"
    /\ (t = 1 \/ taskState[1] # "NEW")
    /\ taskState' = [taskState EXCEPT ![t] = "READY"]
    /\ awaitingFirst' = [awaitingFirst EXCEPT ![t] = TRUE]
    /\ globq' = Append(globq, t)
    /\ ElectWake
    /\ UNCHANGED <<schState, runnext, localq, taskOwner, taskRunCount, boundTask,
                   boundOnIdleList, boundStranded, foreignState, timerState,
                   timerPeriodic, timerDue, timerAutoRel, timerInHeap,
                   timerFireCount, timerUaf, timerHoLBlocked>>

DispatchLocal(p) ==
    /\ schState = "RUNNING"
    /\ procState[p] = "RUNNING"
    /\ \A t \in TASKS : taskOwner[t] # p
    /\ ProcHasLocalWork(p)
    /\ LET t == IF runnext[p] # 0 THEN runnext[p] ELSE Head(localq[p])
           mode == IF FIND_DISPATCH_SLOT_PREEMPT THEN "CJT0" ELSE "TASK"
       IN
       /\ (NEG_NO_STEAL_CAS \/ taskState[t] = "READY")
       /\ IF runnext[p] # 0 THEN
              /\ runnext' = [runnext EXCEPT ![p] = 0]
              /\ UNCHANGED localq
          ELSE
              /\ UNCHANGED runnext
              /\ localq' = [localq EXCEPT ![p] = Tail(@)]
       /\ taskState' = [taskState EXCEPT ![t] = "RUNNING"]
       /\ taskOwner' = [taskOwner EXCEPT ![t] = p]
       /\ taskRunCount' = [taskRunCount EXCEPT ![t] = @ + 1]
       /\ awaitingFirst' = [awaitingFirst EXCEPT ![t] = FALSE]
       /\ ResetSpinningOnDispatch(p, mode)
    /\ UNCHANGED <<schState, globq, boundTask, boundOnIdleList, boundStranded,
                   foreignState, timerState, timerPeriodic, timerDue, timerAutoRel,
                   timerInHeap, timerFireCount, timerUaf, timerHoLBlocked>>

DispatchGlobal(p) ==
    /\ schState = "RUNNING"
    /\ procState[p] = "RUNNING"
    /\ \A t \in TASKS : taskOwner[t] # p
    /\ ~ProcHasLocalWork(p)
    /\ Len(globq) > 0
    /\ LET t == Head(globq)
           mode == IF FIND_DISPATCH_SLOT_PREEMPT THEN "CJT0" ELSE "TASK"
       IN
       /\ (NEG_NO_STEAL_CAS \/ taskState[t] = "READY")
       /\ globq' = Tail(globq)
       /\ taskState' = [taskState EXCEPT ![t] = "RUNNING"]
       /\ taskOwner' = [taskOwner EXCEPT ![t] = p]
       /\ taskRunCount' = [taskRunCount EXCEPT ![t] = @ + 1]
       /\ awaitingFirst' = [awaitingFirst EXCEPT ![t] = FALSE]
       /\ ResetSpinningOnDispatch(p, mode)
    /\ UNCHANGED <<schState, runnext, localq, boundTask, boundOnIdleList,
                   boundStranded, foreignState, timerState, timerPeriodic, timerDue,
                   timerAutoRel, timerInHeap, timerFireCount, timerUaf, timerHoLBlocked>>

StealFrom(p, v) ==
    /\ schState = "RUNNING"
    /\ procState[p] = "RUNNING"
    /\ p # v
    /\ \A t \in TASKS : taskOwner[t] # p
    /\ ~ProcHasLocalWork(p)
    /\ Len(globq) = 0
    /\ ~idleMask[v]
    /\ ProcHasLocalWork(v)
    /\ LET t == IF Len(localq[v]) > 0 THEN Head(localq[v]) ELSE runnext[v]
           mode == IF FIND_DISPATCH_SLOT_PREEMPT THEN "CJT0" ELSE "TASK"
       IN
       /\ IF NEG_NO_STEAL_CAS THEN
              UNCHANGED <<runnext, localq>>
          ELSE IF Len(localq[v]) > 0 THEN
              /\ localq' = [localq EXCEPT ![v] = Tail(@)]
              /\ UNCHANGED runnext
          ELSE
              /\ runnext' = [runnext EXCEPT ![v] = 0]
              /\ UNCHANGED localq
       /\ taskState' = [taskState EXCEPT ![t] = "RUNNING"]
       /\ taskOwner' = [taskOwner EXCEPT ![t] = p]
       /\ taskRunCount' = [taskRunCount EXCEPT ![t] = @ + 1]
       /\ awaitingFirst' = [awaitingFirst EXCEPT ![t] = FALSE]
       /\ ResetSpinningOnDispatch(p, mode)
    /\ UNCHANGED <<schState, globq, boundTask, boundOnIdleList, boundStranded,
                   foreignState, timerState, timerPeriodic, timerDue, timerAutoRel,
                   timerInHeap, timerFireCount, timerUaf, timerHoLBlocked>>

TaskFinish(p, t) ==
    /\ procState[p] = "RUNNING"
    /\ taskState[t] = "RUNNING"
    /\ taskOwner[t] = p
    /\ taskState' = [taskState EXCEPT ![t] = "DONE"]
    /\ taskOwner' = [taskOwner EXCEPT ![t] = -1]
    /\ taskRunCount' = [taskRunCount EXCEPT ![t] = @ - 1]
    /\ preemptTarget' = [preemptTarget EXCEPT ![p] = "CJT0"]
    /\ IF boundTask = t THEN boundTask' = 0 ELSE UNCHANGED boundTask
    /\ UNCHANGED <<schState, procState, idleMask, searching, searchCount,
                   needSpinning, retryFlag, runnext, localq, globq, awaitingFirst,
                   boundOnIdleList, boundStranded, foreignState, timerState,
                   timerPeriodic, timerDue, timerAutoRel, timerInHeap,
                   timerFireCount, timerUaf, timerHoLBlocked>>

ResumeAndWaitMraw(p, curT, nextT) ==
    /\ schState = "RUNNING"
    /\ procState[p] = "RUNNING"
    /\ taskState[curT] = "RUNNING" /\ taskOwner[curT] = p
    /\ curT # nextT
    /\ taskState[nextT] = "NEW"
    /\ boundTask = 0
    /\ taskState' = [taskState EXCEPT ![curT] = "PENDING", ![nextT] = "RUNNING"]
    /\ taskOwner' = [taskOwner EXCEPT ![curT] = -1, ![nextT] = p]
    /\ taskRunCount' = [taskRunCount EXCEPT ![curT] = @ - 1, ![nextT] = @ + 1]
    /\ awaitingFirst' = [awaitingFirst EXCEPT ![nextT] =
           IF FIND_MRAW_AWAITING_FIRST THEN TRUE ELSE FALSE]
    /\ preemptTarget' = [preemptTarget EXCEPT ![p] =
           IF FIND_DISPATCH_SLOT_PREEMPT THEN "CJT0" ELSE "TASK"]
    /\ UNCHANGED <<schState, procState, idleMask, searching, searchCount,
                   needSpinning, retryFlag, runnext, localq, globq,
                   boundTask, boundOnIdleList, boundStranded, foreignState,
                   timerState, timerPeriodic, timerDue, timerAutoRel, timerInHeap,
                   timerFireCount, timerUaf, timerHoLBlocked>>

TryRetire(p) ==
    /\ schState = "RUNNING"
    /\ procState[p] = "RUNNING"
    /\ \A t \in TASKS : taskOwner[t] # p
    /\ IF ~searching[p] /\ needSpinning THEN
           /\ searching' = [searching EXCEPT ![p] = TRUE]
           /\ searchCount' = searchCount + 1
           /\ needSpinning' = FALSE
           /\ retryFlag' = FALSE
           /\ UNCHANGED <<procState, idleMask, preemptTarget>>
       ELSE
           /\ (NEG_PARK_IDLE_WITH_WORK \/ (~ProcHasLocalWork(p) /\ Len(globq) = 0))
           /\ LET newSearch == IF searching[p] THEN searchCount - 1 ELSE searchCount
                  demand == AnyRunnableWork /\ (newSearch = 0)
              IN
              IF demand /\ ~NEG_DROP_NEED_SPINNING /\ ~NEG_PARK_IDLE_WITH_WORK THEN
                  /\ searching' = [searching EXCEPT ![p] = TRUE]
                  /\ searchCount' = newSearch + 1
                  /\ needSpinning' = FALSE
                  /\ retryFlag' = FALSE
                  /\ UNCHANGED <<procState, idleMask, preemptTarget>>
              ELSE
                  /\ procState' = [procState EXCEPT ![p] = "IDLE"]
                  /\ idleMask' = [idleMask EXCEPT ![p] = TRUE]
                  /\ searching' = [searching EXCEPT ![p] = FALSE]
                  /\ searchCount' = newSearch
                  /\ preemptTarget' = [preemptTarget EXCEPT ![p] = "NONE"]
                  /\ UNCHANGED <<needSpinning, retryFlag>>
    /\ UNCHANGED <<schState, runnext, localq, globq, taskState, taskOwner,
                   taskRunCount, awaitingFirst, boundTask, boundOnIdleList,
                   boundStranded, foreignState, timerState, timerPeriodic,
                   timerDue, timerAutoRel, timerInHeap, timerFireCount,
                   timerUaf, timerHoLBlocked>>

\* ---------------------------------------------------------------------------
\* 2. Bound-OS-Thread SyscallExit & Foreign Park
\* ---------------------------------------------------------------------------

BoundSyscallExitNoIdleP(p, t) ==
    /\ schState = "RUNNING"
    /\ procState[p] = "RUNNING"
    /\ taskState[t] = "RUNNING" /\ taskOwner[t] = p
    /\ boundTask = 0 /\ t = 1
    /\ boundTask' = t
    /\ IF FIND_BOUND_SYSCALL_EXIT THEN
           /\ boundOnIdleList' = TRUE
           /\ boundStranded' = TRUE
       ELSE
           /\ boundOnIdleList' = FALSE
           /\ boundStranded' = FALSE
    /\ UNCHANGED <<schState, procState, idleMask, searching, searchCount,
                   needSpinning, retryFlag, runnext, localq, globq,
                   taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                   foreignState, timerState, timerPeriodic, timerDue, timerAutoRel,
                   timerInHeap, timerFireCount, timerUaf, timerHoLBlocked>>

ForeignParkWithTimerOrPoll ==
    /\ schState = "RUNNING"
    /\ foreignState = "RUNNING"
    /\ IF FIND_FOREIGN_TIMER_PARK THEN
           foreignState' = "SELF_DEADLOCK"
       ELSE
           foreignState' = "SLEEP"
    /\ UNCHANGED <<schState, procState, idleMask, searching, searchCount,
                   needSpinning, retryFlag, runnext, localq, globq,
                   taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                   boundTask, boundOnIdleList, boundStranded,
                   timerState, timerPeriodic, timerDue, timerAutoRel, timerInHeap,
                   timerFireCount, timerUaf, timerHoLBlocked>>

ForeignWake ==
    /\ foreignState = "SLEEP"
    /\ foreignState' = "DONE"
    /\ UNCHANGED <<schState, procState, idleMask, searching, searchCount,
                   needSpinning, retryFlag, runnext, localq, globq,
                   taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                   boundTask, boundOnIdleList, boundStranded,
                   timerState, timerPeriodic, timerDue, timerAutoRel, timerInHeap,
                   timerFireCount, timerUaf, timerHoLBlocked>>

\* ---------------------------------------------------------------------------
\* 3. 4-Ary Timer Heap Lifecycle Actions (`timer_live.cj`)
\* ---------------------------------------------------------------------------

TimerInsert(tm) ==
    /\ schState = "RUNNING"
    /\ timerState[tm] = "NONE"
    /\ (tm = 1 \/ timerState[1] # "NONE")
    /\ timerState' = [timerState EXCEPT ![tm] = "WAITING"]
    /\ timerInHeap' = [timerInHeap EXCEPT ![tm] = TRUE]
    /\ timerDue' = [timerDue EXCEPT ![tm] = FALSE]
    /\ timerAutoRel' = [timerAutoRel EXCEPT ![tm] = FALSE]
    /\ UNCHANGED <<schState, procState, idleMask, searching, searchCount,
                   needSpinning, retryFlag, runnext, localq, globq,
                   taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                   boundTask, boundOnIdleList, boundStranded, foreignState,
                   timerPeriodic, timerFireCount, timerUaf, timerHoLBlocked>>

TimerExpire(tm) ==
    /\ schState = "RUNNING"
    /\ timerInHeap[tm]
    /\ timerState[tm] \in {"WAITING", "RUNNING"}
    /\ ~timerDue[tm]
    /\ timerFireCount[tm] < (IF timerPeriodic[tm] THEN 2 ELSE 1)
    /\ timerDue' = [timerDue EXCEPT ![tm] = TRUE]
    /\ ElectWake
    /\ UNCHANGED <<schState, runnext, localq, globq, taskState, taskOwner,
                   taskRunCount, awaitingFirst, boundTask, boundOnIdleList,
                   boundStranded, foreignState, timerState, timerPeriodic,
                   timerAutoRel, timerInHeap, timerFireCount, timerUaf, timerHoLBlocked>>

TimerFireStart(p, tm) ==
    /\ schState = "RUNNING"
    /\ procState[p] = "RUNNING"
    /\ timerInHeap[tm] /\ timerDue[tm] /\ timerState[tm] = "WAITING"
    /\ timerFireCount[tm] < (IF timerPeriodic[tm] THEN 2 ELSE 1)
    /\ IF FIND_PERIODIC_TIMER_HOL /\
          \E tm1 \in TIMERS : tm1 # tm /\ timerPeriodic[tm1] /\
                              timerState[tm1] = "RUNNING" /\ timerDue[tm1] THEN
           /\ timerHoLBlocked' = TRUE
           /\ UNCHANGED <<timerState, timerInHeap, timerDue, timerFireCount>>
       ELSE
           /\ timerHoLBlocked' = FALSE
           /\ timerState' = [timerState EXCEPT ![tm] = "RUNNING"]
           /\ timerFireCount' = [timerFireCount EXCEPT ![tm] = @ + 1]
           /\ IF timerPeriodic[tm] THEN
                  UNCHANGED <<timerInHeap, timerDue>>
              ELSE
                  /\ timerInHeap' = [timerInHeap EXCEPT ![tm] = FALSE]
                  /\ timerDue' = [timerDue EXCEPT ![tm] = FALSE]
    /\ UNCHANGED <<schState, procState, idleMask, searching, searchCount,
                   needSpinning, retryFlag, runnext, localq, globq,
                   taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                   boundTask, boundOnIdleList, boundStranded, foreignState,
                   timerPeriodic, timerAutoRel, timerUaf>>

TimerFireFinish(tm) ==
    /\ timerState[tm] \in {"RUNNING", "RUNNING_STOPPED"}
    /\ IF timerPeriodic[tm] THEN
           IF timerState[tm] = "RUNNING" THEN
               /\ timerState' = [timerState EXCEPT ![tm] = "WAITING"]
               /\ timerDue' = [timerDue EXCEPT ![tm] = FALSE]
               /\ UNCHANGED timerUaf
           ELSE
               /\ timerState' = [timerState EXCEPT ![tm] = "STOPPED"]
               /\ timerDue' = [timerDue EXCEPT ![tm] = FALSE]
               /\ UNCHANGED timerUaf
       ELSE
           IF timerAutoRel[tm] THEN
               /\ timerState' = [timerState EXCEPT ![tm] = "FREED"]
               /\ UNCHANGED <<timerDue, timerUaf>>
           ELSE
               /\ timerState' = [timerState EXCEPT ![tm] = "REMOVED"]
               /\ UNCHANGED <<timerDue, timerUaf>>
    /\ UNCHANGED <<schState, procState, idleMask, searching, searchCount,
                   needSpinning, retryFlag, runnext, localq, globq,
                   taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                   boundTask, boundOnIdleList, boundStranded, foreignState,
                   timerPeriodic, timerAutoRel, timerInHeap, timerFireCount,
                   timerHoLBlocked>>

TimerStop(tm) ==
    /\ schState = "RUNNING"
    /\ IF timerState[tm] = "WAITING" THEN
           /\ timerState' = [timerState EXCEPT ![tm] = "STOPPED"]
           /\ timerDue' = [timerDue EXCEPT ![tm] = FALSE]
       ELSE IF timerState[tm] = "RUNNING" /\ timerPeriodic[tm] THEN
           /\ timerState' = [timerState EXCEPT ![tm] = "RUNNING_STOPPED"]
           /\ UNCHANGED timerDue
       ELSE
           FALSE
    /\ UNCHANGED <<schState, procState, idleMask, searching, searchCount,
                   needSpinning, retryFlag, runnext, localq, globq,
                   taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                   boundTask, boundOnIdleList, boundStranded, foreignState,
                   timerPeriodic, timerAutoRel, timerInHeap, timerFireCount,
                   timerUaf, timerHoLBlocked>>

TimerCompact(tm) ==
    /\ schState = "RUNNING"
    /\ timerInHeap[tm] /\ timerState[tm] = "STOPPED"
    /\ timerInHeap' = [timerInHeap EXCEPT ![tm] = FALSE]
    /\ timerState' = [timerState EXCEPT ![tm] =
           IF timerAutoRel[tm] THEN "FREED" ELSE "REMOVED"]
    /\ UNCHANGED <<schState, procState, idleMask, searching, searchCount,
                   needSpinning, retryFlag, runnext, localq, globq,
                   taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                   boundTask, boundOnIdleList, boundStranded, foreignState,
                   timerPeriodic, timerDue, timerAutoRel, timerFireCount,
                   timerUaf, timerHoLBlocked>>

TimerRelease(tm) ==
    /\ timerState[tm] \notin {"NONE", "FREED"}
    /\ ~timerAutoRel[tm]
    /\ timerAutoRel' = [timerAutoRel EXCEPT ![tm] = TRUE]
    /\ IF NEG_TIMER_NO_LOCK_RELEASE THEN
           IF timerState[tm] \in {"REMOVED", "RUNNING"} THEN
               /\ timerState' = [timerState EXCEPT ![tm] = "FREED"]
               /\ timerUaf' = (timerState[tm] = "RUNNING")
           ELSE
               UNCHANGED <<timerState, timerUaf>>
       ELSE
           IF timerState[tm] = "REMOVED" THEN
               /\ timerState' = [timerState EXCEPT ![tm] = "FREED"]
               /\ UNCHANGED timerUaf
           ELSE
               UNCHANGED <<timerState, timerUaf>>
    /\ UNCHANGED <<schState, procState, idleMask, searching, searchCount,
                   needSpinning, retryFlag, runnext, localq, globq,
                   taskState, taskOwner, taskRunCount, awaitingFirst, preemptTarget,
                   boundTask, boundOnIdleList, boundStranded, foreignState,
                   timerPeriodic, timerDue, timerInHeap, timerFireCount,
                   timerHoLBlocked>>

ScheduleShutdown ==
    /\ schState = "RUNNING"
    /\ \A t \in TASKS : taskState[t] # "RUNNING"
    /\ \A tm \in TIMERS : timerState[tm] \notin {"RUNNING", "RUNNING_STOPPED"}
    /\ schState' = "EXITED"
    /\ procState' = [p \in PROCS |-> "EXITING"]
    /\ idleMask' = [p \in PROCS |-> FALSE]
    /\ searching' = [p \in PROCS |-> FALSE]
    /\ searchCount' = 0
    /\ needSpinning' = FALSE
    /\ retryFlag' = FALSE
    /\ preemptTarget' = [p \in PROCS |-> "NONE"]
    /\ timerInHeap' = [tm \in TIMERS |-> FALSE]
    /\ timerDue' = [tm \in TIMERS |-> FALSE]
    /\ timerState' = [tm \in TIMERS |->
           IF timerInHeap[tm] THEN "FREED" ELSE timerState[tm]]
    /\ UNCHANGED <<runnext, localq, globq, taskState, taskOwner, taskRunCount,
                   awaitingFirst, boundTask, boundOnIdleList, boundStranded,
                   foreignState, timerPeriodic, timerAutoRel, timerFireCount,
                   timerUaf, timerHoLBlocked>>

Next ==
    \/ \E p \in PROCS, t \in TASKS : SpawnLocal(p, t)
    \/ \E t \in TASKS : SpawnGlobal(t)
    \/ \E p \in PROCS : DispatchLocal(p)
    \/ \E p \in PROCS : DispatchGlobal(p)
    \/ \E p \in PROCS, v \in PROCS : StealFrom(p, v)
    \/ \E p \in PROCS, t \in TASKS : TaskFinish(p, t)
    \/ \E p \in PROCS, c \in TASKS, n \in TASKS : ResumeAndWaitMraw(p, c, n)
    \/ \E p \in PROCS : TryRetire(p)
    \/ \E p \in PROCS, t \in TASKS : BoundSyscallExitNoIdleP(p, t)
    \/ ForeignParkWithTimerOrPoll
    \/ ForeignWake
    \/ \E tm \in TIMERS : TimerInsert(tm)
    \/ \E tm \in TIMERS : TimerExpire(tm)
    \/ \E p \in PROCS, tm \in TIMERS : TimerFireStart(p, tm)
    \/ \E tm \in TIMERS : TimerFireFinish(tm)
    \/ \E tm \in TIMERS : TimerStop(tm)
    \/ \E tm \in TIMERS : TimerCompact(tm)
    \/ \E tm \in TIMERS : TimerRelease(tm)
    \/ ScheduleShutdown

Spec == Init /\ [][Next]_vars

\* ---------------------------------------------------------------------------
\* Safety & Work-Conservation Invariants
\* ---------------------------------------------------------------------------

NoDoubleExec ==
    \A t \in TASKS : taskRunCount[t] <= 1

NoLostWakeup ==
    (schState = "RUNNING" /\ AnyRunnableWork /\ FreeCount > 0) =>
        (searchCount > 0 \/ needSpinning \/ retryFlag)

NeedImpliesNoSearchOrFree ==
    needSpinning => (searchCount = 0 /\ FreeCount = 0)

IdleProcHasNoLocalWork ==
    \A p \in PROCS : idleMask[p] => ~ProcHasLocalWork(p)

SearchCountExact ==
    searchCount = Cardinality(SearchProcs)

NoTimerDoubleFire ==
    \A tm \in TIMERS :
        /\ (~timerPeriodic[tm] => timerFireCount[tm] <= 1)
        /\ (timerState[tm] = "FREED" => ~timerInHeap[tm])

NoTimerUseAfterFree ==
    ~timerUaf

NoTimerHeadOfLineDeadlock ==
    ~timerHoLBlocked

AwaitingFirstClearedOnRun ==
    \A t \in TASKS : taskState[t] \in {"RUNNING", "DONE"} => ~awaitingFirst[t]

PreemptTargetsRunningTask ==
    \A p \in PROCS : (\E t \in TASKS : taskState[t] = "RUNNING" /\ taskOwner[t] = p)
                     => preemptTarget[p] = "TASK"

BoundThreadNeverIdleListed ==
    ~boundOnIdleList /\ ~boundStranded

NoForeignSelfDeadlock ==
    foreignState # "SELF_DEADLOCK"

=============================================================================
