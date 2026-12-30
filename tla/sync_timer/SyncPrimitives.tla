--------------------------- MODULE SyncPrimitives ---------------------------
(***************************************************************************)
(* cjcj-runtime packages/rt_sync/src/sync_primitives.cj @ e319d3de, plus   *)
(* the scheduler waitqueue it parks on (rt_sched/sched_live.cj).           *)
(*                                                                         *)
(* Modelled source steps (one action per shared-memory linearization):     *)
(*   mutexLockContended    LockAcquire SpinClaim LockEnqueue Woken Handoff *)
(*   syncMutexUnlockCount  UnlockSub UnlockReserve                         *)
(*   semAcquire            SemFast SemRegister SemCheck SemPark SemRetry   *)
(*                         SemUnregister                                   *)
(*   semRelease            SemPost SemPostCheck SemWakeOne                 *)
(*   condWaitOnNode        CriticalSection CondRegister CondLoop CondPark  *)
(*                         CondTimeout CondUnregister                      *)
(*   condNotifyNode        CriticalSection NotifyCheck NotifyWake          *)
(*   syncFutureWait        FutureEnter FutureInitQueue FutureCheck         *)
(*                         FutureLoadSeq FutureRecheck FuturePark ...      *)
(*   syncFutureNotifyAll   FutureComplete FutureCheckInit FutureBump       *)
(*   schedTrampWqTimerCb   TimerFire TimerCallback                         *)
(*                                                                         *)
(* word is the real CJMutex.state bit layout: SPINNING=1 STARVING=2        *)
(* LOCKED=4 WAITER_UNIT=8, updated with the source's own arithmetic.       *)
(* A load followed by a CAS that retries on mismatch is one atomic step.   *)
(* parkOnSequence evaluates sequenceChanged and links the node under the   *)
(* waitqueue lock, so the park is one step. Elapsed time (the 1ms          *)
(* STARVING threshold, wait deadlines, spin tries) is nondeterministic.    *)
(* Assumes sequential consistency and scheduler-worker waiters (the native *)
(* futex branch has the same compare-and-sleep contract). notify runs      *)
(* with the monitor's mutex held. Node allocation failure, GC relocation   *)
(* of the mutex and reentrancy counts are not modelled.                    *)
(***************************************************************************)
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS
  MaxOps,                  \* lock/unlock rounds per plain locker
  StarvingExcludesBarging, \* STARVING blocks acquisition with LOCKED clear
  PostBeforeWaiterCheck,   \* semRelease posts the permit, then reads WAITERS
  ParkRechecks,            \* sequenceChanged runs under the waitqueue lock
  SeqBeforeUnlock,         \* condWaitOnNode samples the generation first
  TimerClaim,              \* wakers skip nodes whose TryStop failed
  FutureSeqBeforeRecheck   \* syncFutureWait samples seq, rechecks COMPLETE

VARIABLE s

Threads == 1..3
SPINNING == 1
STARVING == 2
LOCKED == 4
UNIT == 8

\* L locker, W timed cond waiter, N notify, B notifyAll, A semAcquire,
\* R two semRelease calls, F future waiter, C future completer.
Scenarios == { <<"L","L","L">>, <<"W","N","L">>, <<"W","W","N">>,
               <<"W","W","B">>, <<"A","A","R">>, <<"F","F","C">> }

Has(w, b) == (w \div b) % 2 = 1
Clear(w, b) == IF Has(w, b) THEN w - b ELSE w
Set(w, b) == IF Has(w, b) THEN w ELSE w + b

StartPc(r) == CASE r = "A" -> "semfast"
                [] r = "R" -> "post"
                [] r = "F" -> "fenter"
                [] r = "C" -> "fcomplete"
                [] OTHER   -> "try"
StartOps(r) == CASE r = "L" -> MaxOps
                 [] r \in {"W", "R"} -> 2
                 [] OTHER -> 1

Init == \E p \in Scenarios :
  s = [ prog |-> p,
        pc |-> [t \in Threads |-> StartPc(p[t])],
        ops |-> [t \in Threads |-> StartOps(p[t])],
        word |-> 0, sem |-> 0, semw |-> 0, mq |-> <<>>,
        spinner |-> [t \in Threads |-> FALSE],
        starved |-> [t \in Threads |-> FALSE],
        seq |-> 0, condw |-> 0, cq |-> <<>>,
        seqb |-> [t \in Threads |-> 0],
        gen |-> [t \in Threads |-> 0],
        timer |-> [t \in Threads |-> "none"],
        res |-> [t \in Threads |-> "none"],
        fdone |-> FALSE, wqinit |-> FALSE, bad |-> FALSE ]

At(t, p) == s.pc[t] = p
Role(t) == s.prog[t]

\* Where a thread continues once an unlock or a semRelease has returned.
Cont(t) == CASE Role(t) = "W" /\ s.ops[t] = 1 ->
                  (IF SeqBeforeUnlock THEN "cloop" ELSE "cseqlate")
             [] Role(t) = "L" /\ s.ops[t] > 0 -> "try"
             [] Role(t) = "R" /\ s.ops[t] > 0 -> "post"
             [] OTHER -> "done"

----------------------------------------------------------------------------
\* Mutex

LockAcquire(t) ==
  /\ At(t, "try")
  /\ ~Has(s.word, LOCKED)
  /\ ~Has(s.word, STARVING) \/ ~StarvingExcludesBarging
  /\ s' = [s EXCEPT
       !.word = Set(IF s.spinner[t] THEN Clear(@, SPINNING) ELSE @, LOCKED),
       !.spinner[t] = FALSE, !.starved[t] = FALSE, !.pc[t] = "cs"]

SpinClaim(t) ==
  /\ At(t, "try")
  /\ Has(s.word, LOCKED) /\ ~Has(s.word, STARVING)
  /\ ~s.spinner[t] /\ s.word >= UNIT /\ ~Has(s.word, SPINNING)
  /\ s' = [s EXCEPT !.word = @ + SPINNING, !.spinner[t] = TRUE]

LockEnqueue(t) ==
  /\ At(t, "try")
  /\ Has(s.word, LOCKED) \/ (Has(s.word, STARVING) /\ StarvingExcludesBarging)
  /\ LET base == (IF s.spinner[t] THEN Clear(s.word, SPINNING) ELSE s.word) + UNIT
     IN s' = [s EXCEPT
          !.word = IF s.starved[t] /\ Has(s.word, LOCKED)
                   THEN Set(base, STARVING) ELSE base,
          !.spinner[t] = FALSE, !.pc[t] = "semfast"]

\* Permit consumed: STARVING clear means a normal wake, else direct handoff.
Woken(t) ==
  /\ At(t, "woken")
  /\ \E late \in {s.starved[t], TRUE} :
       IF ~Has(s.word, STARVING)
       THEN s' = [s EXCEPT !.starved[t] = late, !.spinner[t] = TRUE,
                           !.pc[t] = "try"]
       ELSE s' = [s EXCEPT !.starved[t] = late,
                           !.pc[t] = IF ~late \/ s.word < 2 * UNIT
                                     THEN "handlast" ELSE "hand"]

Handoff(t) ==
  /\ s.pc[t] \in {"hand", "handlast"}
  /\ s' = [s EXCEPT
       !.word = (@ + LOCKED) - (UNIT + (IF At(t, "handlast") THEN STARVING ELSE 0)),
       !.starved[t] = FALSE, !.pc[t] = "cs"]

UnlockSub(t) ==
  /\ At(t, "unlock")
  /\ LET rem == s.word - LOCKED
     IN s' = [s EXCEPT !.word = rem,
          !.pc[t] = IF rem < UNIT THEN Cont(t)
                    ELSE IF Has(rem, STARVING) THEN "post"
                    ELSE IF Has(rem, SPINNING) THEN Cont(t)
                    ELSE "reserve"]

UnlockReserve(t) ==
  /\ At(t, "reserve")
  /\ IF s.word < UNIT \/ Has(s.word, LOCKED) \/ Has(s.word, SPINNING)
        \/ Has(s.word, STARVING)
     THEN s' = [s EXCEPT !.pc[t] = Cont(t)]
     ELSE s' = [s EXCEPT !.word = (@ - UNIT) + SPINNING, !.pc[t] = "post"]

----------------------------------------------------------------------------
\* Futex semaphore

AfterPermit(t) == IF Role(t) = "A" THEN "done" ELSE "woken"

SemFast(t) ==
  /\ At(t, "semfast")
  /\ IF s.sem > 0
     THEN s' = [s EXCEPT !.sem = @ - 1, !.pc[t] = AfterPermit(t)]
     ELSE s' = [s EXCEPT !.pc[t] = "semreg"]

SemRegister(t) ==
  /\ At(t, "semreg")
  /\ s' = [s EXCEPT !.semw = @ + 1, !.pc[t] = "semcheck"]

SemCheck(t) ==
  /\ At(t, "semcheck")
  /\ IF s.sem > 0
     THEN s' = [s EXCEPT !.sem = @ - 1, !.pc[t] = "semunreg"]
     ELSE s' = [s EXCEPT !.pc[t] = "sempark"]

SemPark(t) ==
  /\ At(t, "sempark")
  /\ IF s.sem > 0 /\ ParkRechecks
     THEN s' = [s EXCEPT !.pc[t] = "semretry"]
     ELSE s' = [s EXCEPT !.mq = Append(@, t), !.pc[t] = "parked"]

SemRetry(t) ==
  /\ At(t, "semretry")
  /\ IF s.sem > 0
     THEN s' = [s EXCEPT !.sem = @ - 1, !.pc[t] = "semunreg"]
     ELSE s' = [s EXCEPT !.pc[t] = "sempark"]

SemUnregister(t) ==
  /\ At(t, "semunreg")
  /\ s' = [s EXCEPT !.semw = @ - 1, !.pc[t] = AfterPermit(t)]

SemPost(t) ==
  /\ s.pc[t] \in {"post", "postwake", "postquiet"}
  /\ IF At(t, "post") /\ ~PostBeforeWaiterCheck
     THEN s' = [s EXCEPT !.pc[t] = IF s.semw > 0 THEN "postwake" ELSE "postquiet"]
     ELSE s' = [s EXCEPT !.sem = @ + 1,
                  !.ops[t] = IF Role(t) = "R" THEN @ - 1 ELSE @,
                  !.pc[t] = IF At(t, "post") THEN "postcheck"
                            ELSE IF At(t, "postwake") THEN "wakeone"
                            ELSE IF Role(t) = "R" /\ s.ops[t] > 1 THEN "post"
                            ELSE IF Role(t) = "R" THEN "done"
                            ELSE Cont(t)]

SemPostCheck(t) ==
  /\ At(t, "postcheck")
  /\ s' = [s EXCEPT !.pc[t] = IF s.semw > 0 THEN "wakeone" ELSE Cont(t)]

SemWakeOne(t) ==
  /\ At(t, "wakeone")
  /\ IF Len(s.mq) = 0
     THEN s' = [s EXCEPT !.pc[t] = Cont(t)]
     ELSE s' = [s EXCEPT !.mq = Tail(@),
                  !.pc = [@ EXCEPT ![Head(s.mq)] = "semretry", ![t] = Cont(t)]]

----------------------------------------------------------------------------
\* Monitor wait / notify, entered with the mutex held

CriticalSection(t) ==
  /\ At(t, "cs")
  /\ CASE Role(t) = "L" ->
            s' = [s EXCEPT !.ops[t] = @ - 1, !.pc[t] = "unlock"]
       [] Role(t) = "W" /\ s.ops[t] = 2 ->
            s' = [s EXCEPT !.ops[t] = 1, !.gen[t] = s.seq, !.seqb[t] = s.seq,
                           !.pc[t] = "creg"]
       [] Role(t) = "W" /\ s.ops[t] < 2 ->
            s' = [s EXCEPT !.pc[t] = "unlock"]
       [] OTHER ->
            s' = [s EXCEPT !.ops[t] = 0, !.seq = @ + 1, !.pc[t] = "ncheck"]

CondRegister(t) ==
  /\ At(t, "creg")
  /\ s' = [s EXCEPT !.condw = @ + 1, !.pc[t] = "unlock"]

\* Only reachable with SeqBeforeUnlock = FALSE.
CondSeqLate(t) ==
  /\ At(t, "cseqlate")
  /\ s' = [s EXCEPT !.seqb[t] = s.seq, !.pc[t] = "cloop"]

CondLoop(t) ==
  /\ At(t, "cloop")
  /\ IF s.seq # s.seqb[t]
     THEN s' = [s EXCEPT !.res[t] = "notified", !.pc[t] = "cunreg"]
     ELSE \/ s' = [s EXCEPT !.pc[t] = "cpark"]
          \/ s' = [s EXCEPT !.res[t] = "timeout", !.pc[t] = "cunreg"]

CondPark(t) ==
  /\ At(t, "cpark")
  /\ IF s.seq # s.seqb[t] /\ ParkRechecks
     THEN s' = [s EXCEPT !.pc[t] = "cloop"]
     ELSE s' = [s EXCEPT !.cq = Append(@, t), !.timer[t] = "armed",
                         !.pc[t] = "cparked"]

TimerFire(t) ==
  /\ s.timer[t] = "armed"
  /\ s' = [s EXCEPT !.timer[t] = "running"]

\* Unlinks and frees the node; a node someone else already freed is a UAF.
TimerCallback(t) ==
  /\ s.timer[t] = "running"
  /\ IF At(t, "cparked")
     THEN LET Keep(x) == x # t
          IN s' = [s EXCEPT !.cq = SelectSeq(@, Keep), !.timer[t] = "none",
                            !.pc[t] = "ctimeout"]
     ELSE s' = [s EXCEPT !.timer[t] = "none", !.bad = TRUE]

CondTimeout(t) ==
  /\ At(t, "ctimeout")
  /\ s' = [s EXCEPT !.res[t] = IF s.seq # s.seqb[t] THEN "notified" ELSE "timeout",
                    !.pc[t] = "cunreg"]

CondUnregister(t) ==
  /\ At(t, "cunreg")
  /\ s' = [s EXCEPT !.condw = @ - 1, !.ops[t] = 0, !.pc[t] = "try"]

AfterNotify(t) == IF Role(t) = "C" THEN "done" ELSE "unlock"

NotifyCheck(t) ==
  /\ At(t, "ncheck")
  /\ s' = [s EXCEPT !.pc[t] = IF s.condw > 0 THEN "nwake" ELSE AfterNotify(t)]

NotifyWake(t) ==
  /\ At(t, "nwake")
  /\ LET ok == {i \in 1..Len(s.cq) :
                  s.timer[s.cq[i]] # "running" \/ ~TimerClaim}
         first == {i \in ok : \A j \in ok : i <= j}
         out == {s.cq[i] : i \in (IF Role(t) = "N" THEN first ELSE ok)}
         Keep(x) == x \notin out
     IN s' = [s EXCEPT
          !.cq = SelectSeq(@, Keep),
          !.timer = [u \in Threads |->
             IF u \in out /\ s.timer[u] = "armed" THEN "none" ELSE s.timer[u]],
          !.pc = [u \in Threads |->
             IF u \in out THEN (IF Role(u) = "W" THEN "cloop" ELSE "funreg")
             ELSE IF u = t THEN AfterNotify(t) ELSE s.pc[u]]]

----------------------------------------------------------------------------
\* Future

FutureEnter(t) ==
  /\ At(t, "fenter")
  /\ s' = [s EXCEPT !.pc[t] = IF s.fdone THEN "done" ELSE "finit"]

FutureInitQueue(t) ==
  /\ At(t, "finit")
  /\ s' = [s EXCEPT !.wqinit = TRUE, !.pc[t] = "fcheck"]

FutureCheck(t) ==
  /\ At(t, "fcheck")
  /\ s' = [s EXCEPT !.pc[t] = IF s.fdone THEN "done"
             ELSE IF FutureSeqBeforeRecheck THEN "fseq" ELSE "frecheck"]

FutureLoadSeq(t) ==
  /\ At(t, "fseq")
  /\ s' = [s EXCEPT !.seqb[t] = s.seq,
             !.pc[t] = IF FutureSeqBeforeRecheck THEN "frecheck" ELSE "fpark"]

FutureRecheck(t) ==
  /\ At(t, "frecheck")
  /\ IF s.fdone THEN s' = [s EXCEPT !.pc[t] = "done"]
     ELSE s' = [s EXCEPT !.condw = @ + 1,
                  !.pc[t] = IF FutureSeqBeforeRecheck THEN "fpark" ELSE "fseq"]

FuturePark(t) ==
  /\ At(t, "fpark")
  /\ IF s.seq # s.seqb[t] /\ ParkRechecks
     THEN s' = [s EXCEPT !.pc[t] = "funreg"]
     ELSE s' = [s EXCEPT !.cq = Append(@, t), !.pc[t] = "fparked"]

FutureUnregister(t) ==
  /\ At(t, "funreg")
  /\ s' = [s EXCEPT !.condw = @ - 1, !.pc[t] = "fcheck"]

FutureComplete(t) ==
  /\ At(t, "fcomplete")
  /\ s' = [s EXCEPT !.fdone = TRUE, !.pc[t] = "fcheckinit"]

FutureCheckInit(t) ==
  /\ At(t, "fcheckinit")
  /\ s' = [s EXCEPT !.pc[t] = IF s.wqinit THEN "fbump" ELSE "done"]

FutureBump(t) ==
  /\ At(t, "fbump")
  /\ s' = [s EXCEPT !.seq = @ + 1, !.pc[t] = "ncheck"]

----------------------------------------------------------------------------
Next == \E t \in Threads :
  \/ LockAcquire(t) \/ SpinClaim(t) \/ LockEnqueue(t) \/ Woken(t) \/ Handoff(t)
  \/ UnlockSub(t) \/ UnlockReserve(t)
  \/ SemFast(t) \/ SemRegister(t) \/ SemCheck(t) \/ SemPark(t) \/ SemRetry(t)
  \/ SemUnregister(t) \/ SemPost(t) \/ SemPostCheck(t) \/ SemWakeOne(t)
  \/ CriticalSection(t) \/ CondRegister(t) \/ CondSeqLate(t) \/ CondLoop(t)
  \/ CondPark(t) \/ TimerFire(t) \/ TimerCallback(t) \/ CondTimeout(t)
  \/ CondUnregister(t) \/ NotifyCheck(t) \/ NotifyWake(t)
  \/ FutureEnter(t) \/ FutureInitQueue(t) \/ FutureCheck(t) \/ FutureLoadSeq(t)
  \/ FutureRecheck(t) \/ FuturePark(t) \/ FutureUnregister(t)
  \/ FutureComplete(t) \/ FutureCheckInit(t) \/ FutureBump(t)

Spec == Init /\ [][Next]_s /\ WF_s(Next)

----------------------------------------------------------------------------
Count(P(_)) == Cardinality({t \in Threads : P(t)})
B2N(b) == IF b THEN 1 ELSE 0
Mutexed == s.prog[1] \in {"L", "W"}

Holds(t) == \/ s.pc[t] \in {"cs", "creg", "unlock"}
            \/ s.pc[t] \in {"ncheck", "nwake"} /\ Role(t) # "C"
MutualExclusion == Count(Holds) <= 1
LockBitMatchesHolder == Has(s.word, LOCKED) <=> Count(Holds) = 1

\* Each waiter owns exactly one waiter unit or one permit in flight.
InSemWait(t) == s.pc[t] \in {"semfast", "semreg", "semcheck", "sempark", "parked",
                             "semretry", "semunreg", "woken", "hand", "handlast"}
Granted(t) == s.pc[t] \in {"post", "semunreg", "woken"}
Handing(t) == s.pc[t] \in {"hand", "handlast"}
Spins(t) == s.spinner[t]
Tokens == s.sem + Count(Granted)
PermitConservation ==
  IF Mutexed
  THEN IF Has(s.word, STARVING)
       THEN /\ s.word \div UNIT = Count(InSemWait)
            /\ Tokens + Count(Handing) = B2N(~Has(s.word, LOCKED))
            /\ ~Has(s.word, SPINNING)
       ELSE /\ s.word \div UNIT + Tokens = Count(InSemWait)
            /\ Tokens + Count(Spins) = B2N(Has(s.word, SPINNING))
  ELSE s.prog[1] = "A" =>
         s.sem + Count(LAMBDA t : Role(t) = "A" /\ s.pc[t] \in {"semunreg", "done"})
           + s.ops[3] = 2

SemWaiting(t) == s.pc[t] \in {"semcheck", "sempark", "parked", "semretry", "semunreg"}
CondWaiting(t) ==
  \/ Role(t) = "W" /\ s.ops[t] = 1 /\ s.pc[t] # "creg"
  \/ s.pc[t] \in {"fpark", "fparked", "funreg"}
  \/ s.pc[t] = "fseq" /\ ~FutureSeqBeforeRecheck
Elems(q) == {q[i] : i \in 1..Len(q)}
WaitqueueConsistent ==
  /\ Cardinality(Elems(s.mq)) = Len(s.mq)
  /\ Cardinality(Elems(s.cq)) = Len(s.cq)
  /\ Elems(s.mq) = {t \in Threads : At(t, "parked")}
  /\ Elems(s.cq) = {t \in Threads : s.pc[t] \in {"cparked", "fparked"}}
  /\ \A t \in Threads : At(t, "cparked") => s.timer[t] # "none"
  /\ s.semw = Count(SemWaiting)
  /\ s.condw = Count(CondWaiting)

NoDoubleWake == ~s.bad

\* Nobody sleeps untimed once every other thread has finished.
AllDone == \A t \in Threads : At(t, "done")
NoLostWakeup ==
  (\A t \in Threads : s.pc[t] \in {"done", "parked", "fparked"}) => AllDone

\* gen is the generation when the waiter still held the mutex. A notify after
\* it must reach some earlier waiter; a broadcast must reach all of them.
Missed(t) == /\ At(t, "cparked") /\ s.timer[t] = "armed" /\ s.gen[t] # s.seq
Reached(t) == /\ Role(t) = "W" /\ s.gen[t] # s.seq
              /\ \/ s.res[t] = "notified"
                 \/ s.ops[t] = 1 /\ ~Missed(t)
NoLostNotify ==
  (\A u \in Threads : s.pc[u] \notin {"ncheck", "nwake"}) =>
    \A t \in Threads : Missed(t) =>
      /\ "B" \notin {s.prog[u] : u \in Threads}
      /\ \E u \in Threads : Reached(u)

Termination == <>AllDone

\* NOT an invariant of e319d3de (see [FIND] SYNC-1 in bfs_sync_timer.py):
\* the starved waiter woken for the handoff finds its permit taken by an
\* arrival that never slept, and that arrival has already cleared STARVING.
StarvingHandoffNotStolen ==
  ~ \E t, u \in Threads :
      /\ t # u /\ s.starved[t] /\ At(t, "semretry") /\ s.sem = 0
      /\ At(u, "cs") /\ ~Has(s.word, STARVING)
=============================================================================
