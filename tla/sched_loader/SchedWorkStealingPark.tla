------------------------ MODULE SchedWorkStealingPark ------------------------
(* packages/rt_sched/sched_live.cj: schedLiveWaitqueuePark / WakeOne racing *)
(* releaseFdLock-style wakers, and the elect / tryRetire / threadStop idle  *)
(* carrier handoff with procEnqueue and procStealFrom.                      *)
(* W is the waiter, K the lock holder that wakes it, T a task W spawns into *)
(* runnext. Two processors, three carriers; carrier 3 starts on the free    *)
(* list (it also stands for a newly created thread).                        *)
(* Atomicity: an idle-lock section and a CAS are one step. Timed waits, the *)
(* overflow spill and schedule exit are not modelled.                       *)
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS NullGuard,        \* return before the lock when there is no CJThread
          ParkRollback,     \* undo link, NWAIT and lock when park fails
          CheckUnderLock,   \* evaluate the callback after NWAIT is published
          RetireRechecks,   \* tryRetire, probeDemand and threadStop look again
          StealCAS          \* runnext is claimed by CAS

VARIABLES fl, wql, nw, q, wst, wpc, cj, kpc, rn, rq, xT, cur, cpc,
          idle, spin, need, free, sem

vars == <<fl, wql, nw, q, wst, wpc, cj, kpc, rn, rq, xT, cur, cpc,
          idle, spin, need, free, sem>>
wqv == <<wql, nw, q>>
sch == <<idle, spin, need, free, sem>>
car == <<cur, cpc>>
runv == <<rn, rq, xT>>
CS == 1..3

Init ==
  /\ cj \in BOOLEAN
  /\ fl = TRUE /\ wql = "-" /\ nw = 0 /\ q = FALSE /\ wst = "run"
  /\ wpc = (IF cj THEN "w0" ELSE "w2") /\ kpc = "k0"
  /\ rn = FALSE /\ rq = <<>> /\ xT = 0
  /\ cur = [c \in CS |-> IF c = 1 /\ cj THEN "W" ELSE "-"]
  /\ cpc = [c \in CS |-> IF c = 1 /\ cj THEN "run"
                         ELSE IF c = 3 THEN "slp" ELSE "next"]
  /\ idle = 0 /\ need = FALSE /\ spin = [c \in CS |-> FALSE]
  /\ free = [c \in CS |-> c = 3] /\ sem = [c \in CS |-> FALSE]

(* elect(sch, 0) *)
Covered == need \/ \E c \in CS : spin[c]
Elect ==
  \/ Covered /\ UNCHANGED sch
  \/ /\ ~Covered /\ idle = 0 /\ need' = TRUE
     /\ UNCHANGED <<idle, spin, free, sem>>
  \/ /\ ~Covered /\ idle > 0
     /\ \E c \in CS :
          /\ free[c] /\ idle' = idle - 1 /\ need' = FALSE
          /\ spin' = [spin EXCEPT ![c] = TRUE]
          /\ free' = [free EXCEPT ![c] = FALSE]
          /\ sem' = [sem EXCEPT ![c] = TRUE]

(* ---- waiter ---- *)
On(x) == wpc = x /\ (cj => \E c \in CS : cur[c] = "W" /\ cpc[c] = "run")
WC == CHOOSE c \in CS : cur[c] = "W"
Enter == IF CheckUnderLock THEN "w2" ELSE "wc"

SpawnTask == /\ On("w0") /\ rn' = TRUE /\ wpc' = "w1"
             /\ UNCHANGED <<fl, wqv, wst, cj, kpc, rq, xT, car, sch>>
WakeAfterSpawn == /\ On("w1") /\ Elect /\ wpc' = Enter
                  /\ UNCHANGED <<fl, wqv, wst, cj, kpc, runv, car>>
EarlyCheck == /\ On("wc") /\ wpc' = (IF fl THEN "w2" ELSE "w7")
              /\ UNCHANGED <<fl, wqv, wst, cj, kpc, runv, car, sch>>
NullGuardReturn == /\ On("w2") /\ ~cj /\ NullGuard /\ wpc' = "w7"
                   /\ UNCHANGED <<fl, wqv, wst, cj, kpc, runv, car, sch>>
WqLock == /\ On("w2") /\ (cj \/ ~NullGuard) /\ wql = "-"
          /\ wql' = "w" /\ wpc' = "w3"
          /\ UNCHANGED <<fl, nw, q, wst, cj, kpc, runv, car, sch>>
WqCount == /\ On("w3") /\ nw' = nw + 1 /\ wpc' = "w4"
           /\ UNCHANGED <<fl, wql, q, wst, cj, kpc, runv, car, sch>>
WqCallback ==
  /\ On("w4")
  /\ IF CheckUnderLock /\ ~fl
       THEN nw' = nw - 1 /\ wql' = "-" /\ wpc' = "w7"
       ELSE wpc' = "w5" /\ UNCHANGED <<nw, wql>>
  /\ UNCHANGED <<fl, q, wst, cj, kpc, runv, car, sch>>
WqLink == /\ On("w5") /\ q' = TRUE /\ wpc' = "w6"
          /\ UNCHANGED <<fl, wql, nw, wst, cj, kpc, runv, car, sch>>
(* PENDING is stored on the scheduler stack, then the trampoline unlocks.   *)
Park == /\ On("w6") /\ cj /\ wst' = "pending" /\ wpc' = "wp"
        /\ cur' = [cur EXCEPT ![WC] = "-"] /\ cpc' = [cpc EXCEPT ![WC] = "unl"]
        /\ UNCHANGED <<fl, wqv, cj, kpc, runv, sch>>
ParkFails ==
  /\ On("w6") /\ ~cj /\ wpc' = "w7"
  /\ IF ParkRollback THEN q' = FALSE /\ nw' = nw - 1 /\ wql' = "-"
                     ELSE UNCHANGED wqv
  /\ UNCHANGED <<fl, wst, cj, kpc, runv, car, sch>>
Resume == /\ On("wp") /\ wst' = "run" /\ wpc' = "w7"
          /\ UNCHANGED <<fl, wqv, cj, kpc, runv, car, sch>>
TryLock ==
  /\ On("w7")
  /\ IF fl THEN wpc' = Enter /\ UNCHANGED <<fl, car>>
     ELSE /\ fl' = TRUE /\ wpc' = "wd"
          /\ IF cj THEN /\ cur' = [cur EXCEPT ![WC] = "-"]
                        /\ cpc' = [cpc EXCEPT ![WC] = "next"]
                   ELSE UNCHANGED car
  /\ UNCHANGED <<wqv, wst, cj, kpc, runv, sch>>

(* ---- waker: unlock, read NWAIT, WakeOne, Ready, elect ---- *)
Release == /\ kpc = "k0" /\ fl' = FALSE /\ kpc' = "k1"
           /\ UNCHANGED <<wqv, wst, wpc, cj, runv, car, sch>>
ReadNwait == /\ kpc = "k1" /\ kpc' = (IF nw # 0 THEN "k2" ELSE "kd")
             /\ UNCHANGED <<fl, wqv, wst, wpc, cj, runv, car, sch>>
WakeLock == /\ kpc = "k2" /\ wql = "-" /\ wql' = "k" /\ kpc' = "k3"
            /\ UNCHANGED <<fl, nw, q, wst, wpc, cj, runv, car, sch>>
WakePop ==
  /\ kpc = "k3" /\ wql' = "-"
  /\ IF q THEN q' = FALSE /\ nw' = nw - 1 /\ kpc' = "k4"
          ELSE kpc' = "kd" /\ UNCHANGED <<q, nw>>
  /\ UNCHANGED <<fl, wst, wpc, cj, runv, car, sch>>
Ready ==
  /\ kpc = "k4"
  /\ IF wst = "pending"
       THEN wst' = "ready" /\ rq' = Append(rq, "W") /\ kpc' = "k5"
       ELSE kpc' = "kd" /\ UNCHANGED <<wst, rq>>
  /\ UNCHANGED <<fl, wqv, wpc, cj, rn, xT, car, sch>>
WakeElect == /\ kpc = "k5" /\ Elect /\ kpc' = "kd"
             /\ UNCHANGED <<fl, wqv, wst, wpc, cj, runv, car>>

(* ---- carriers ---- *)
wk == <<fl, nw, q, wst, wpc, cj, kpc>>
Go(c, x) == cpc' = [cpc EXCEPT ![c] = x]
Take(c, x) == /\ cur' = [cur EXCEPT ![c] = x]
              /\ cpc' = [cpc EXCEPT ![c] = IF spin[c] THEN "rs" ELSE "run"]
              /\ spin' = [spin EXCEPT ![c] = FALSE]
              /\ UNCHANGED <<idle, need, free, sem>>
Work == rn \/ rq # <<>>

ParkUnlock(c) == /\ cpc[c] = "unl" /\ wql' = "-" /\ Go(c, "next")
                 /\ UNCHANGED <<wk, runv, cur, sch>>
TakeLocal(c) == /\ cpc[c] = "next" /\ c = 1 /\ rn /\ rn' = FALSE /\ Take(c, "T")
                /\ UNCHANGED <<wk, wql, rq, xT>>
TakeGlobal(c) == /\ cpc[c] = "next" /\ ~(c = 1 /\ rn) /\ rq # <<>>
                 /\ rq' = Tail(rq) /\ Take(c, Head(rq))
                 /\ UNCHANGED <<wk, wql, rn, xT>>
NoLocalWork(c) == /\ cpc[c] = "next" /\ ~(c = 1 /\ rn) /\ rq = <<>>
                  /\ Go(c, "srch") /\ UNCHANGED <<wk, wql, runv, cur, sch>>
BeginSearch(c) ==
  /\ cpc[c] = "srch"
  /\ IF ~spin[c] /\ \E x \in CS : spin[x]
       THEN Go(c, "ret") /\ UNCHANGED <<spin, need>>
       ELSE /\ Go(c, IF rn THEN "stl" ELSE "ret")
            /\ spin' = [spin EXCEPT ![c] = TRUE] /\ need' = FALSE
  /\ UNCHANGED <<wk, wql, runv, cur, idle, free, sem>>
Steal(c) ==
  /\ cpc[c] = "stl"
  /\ IF rn \/ ~StealCAS THEN rn' = FALSE /\ Take(c, "T")
                        ELSE Go(c, "ret") /\ UNCHANGED <<rn, cur, sch>>
  /\ UNCHANGED <<wk, wql, rq, xT>>
ResetSpinning(c) == /\ cpc[c] = "rs" /\ Elect /\ Go(c, "run")
                    /\ UNCHANGED <<wk, wql, runv, cur>>
RunTask(c) == /\ cpc[c] = "run" /\ cur[c] = "T" /\ xT' = xT + 1
              /\ cur' = [cur EXCEPT ![c] = "-"] /\ Go(c, "next")
              /\ UNCHANGED <<wk, wql, rn, rq, sch>>
TryRetire(c) ==
  /\ cpc[c] = "ret"
  /\ IF ~spin[c] /\ need
       THEN /\ need' = FALSE /\ spin' = [spin EXCEPT ![c] = TRUE]
            /\ Go(c, "next") /\ UNCHANGED idle
     ELSE IF (c = 1 /\ rn) \/ (RetireRechecks /\ rq # <<>>)
       THEN Go(c, "next") /\ UNCHANGED <<need, spin, idle>>
       ELSE /\ idle' = idle + 1 /\ spin' = [spin EXCEPT ![c] = FALSE]
            /\ Go(c, "probe") /\ UNCHANGED need
  /\ UNCHANGED <<wk, wql, runv, cur, free, sem>>
Probe(c) ==
  /\ cpc[c] = "probe"
  /\ IF ~(RetireRechecks /\ Work) \/ Covered
       THEN Go(c, "fl") /\ UNCHANGED <<idle, spin, need>>
     ELSE IF idle = 0
       THEN need' = TRUE /\ Go(c, "fl") /\ UNCHANGED <<idle, spin>>
       ELSE /\ idle' = idle - 1 /\ spin' = [spin EXCEPT ![c] = TRUE]
            /\ Go(c, "next") /\ UNCHANGED need
  /\ UNCHANGED <<wk, wql, runv, cur, free, sem>>
JoinFreeList(c) == /\ cpc[c] = "fl" /\ free' = [free EXCEPT ![c] = TRUE]
                   /\ Go(c, "rechk")
                   /\ UNCHANGED <<wk, wql, runv, cur, idle, spin, need, sem>>
Recheck(c) == /\ cpc[c] = "rechk" /\ Go(c, "slp")
              /\ IF RetireRechecks /\ Work THEN Elect ELSE UNCHANGED sch
              /\ UNCHANGED <<wk, wql, runv, cur>>
Awaken(c) == /\ cpc[c] = "slp" /\ sem[c] /\ sem' = [sem EXCEPT ![c] = FALSE]
             /\ Go(c, "next")
             /\ UNCHANGED <<wk, wql, runv, cur, idle, spin, need, free>>

Step ==
  \/ SpawnTask \/ WakeAfterSpawn \/ EarlyCheck \/ NullGuardReturn \/ WqLock
  \/ WqCount \/ WqCallback \/ WqLink \/ Park \/ ParkFails \/ Resume \/ TryLock
  \/ Release \/ ReadNwait \/ WakeLock \/ WakePop \/ Ready \/ WakeElect
  \/ \E c \in CS :
       \/ ParkUnlock(c) \/ TakeLocal(c) \/ TakeGlobal(c) \/ NoLocalWork(c)
       \/ BeginSearch(c) \/ Steal(c) \/ ResetSpinning(c) \/ RunTask(c)
       \/ TryRetire(c) \/ Probe(c) \/ JoinFreeList(c) \/ Recheck(c) \/ Awaken(c)

AllDone ==
  /\ wpc = "wd" /\ kpc = "kd" /\ ~Work /\ xT = (IF cj THEN 1 ELSE 0)
  /\ wql = "-" /\ nw = 0 /\ ~need
  /\ \A c \in CS : cpc[c] = "slp" /\ ~sem[c]
Next == Step \/ (AllDone /\ UNCHANGED vars)

LockReleasedOnReturn == wpc \in {"w7", "wd"} => wql # "w"
NwaitMatchesQueue == wql = "-" => nw = (IF q THEN 1 ELSE 0)
Holding(x) == Cardinality({c \in CS : cur[c] = x})
NoDoubleExecution ==
  /\ xT + (IF rn THEN 1 ELSE 0) + Holding("T") <= 1
  /\ Len(rq) + Holding("W") <= 1
ProcessorConservation ==
  idle + Cardinality({c \in CS : sem[c] \/ cpc[c] \in
    {"run", "next", "srch", "stl", "rs", "ret", "unl"}}) = 2
(* A quiescent state has parked nobody and run every task exactly once.     *)
NoLostWakeup == ~(ENABLED Step) => AllDone
=============================================================================
