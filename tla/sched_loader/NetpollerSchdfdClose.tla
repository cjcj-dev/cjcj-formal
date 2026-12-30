------------------------ MODULE NetpollerSchdfdClose ------------------------
(* packages/rt_net/src/schdfd.cj with rt_sched/netpoll_live.cj.             *)
(* a*: one waiter per direction (1 read, 2 write) in schdfdPin,             *)
(* schdfdWaitUntil and schedSocketPollWait. d*: two concurrent netSockClose *)
(* callers through netSchdfdDeregister and closeEntry. s*: one              *)
(* netSchdfdWakeAll. PollReady is pollUnblock for an I/O event, which may   *)
(* never arrive. A waitqueue-lock section and each CAS are one step.        *)
(* Not modelled: deadlines, fd-lock queues (SchedWorkStealingPark covers    *)
(* that queue), re-registration of the same fd, and io_uring operations,    *)
(* whose issuer rescans the CLOSING bit after waits of at most 1 ms.        *)
EXTENDS Naturals

CONSTANTS ClaimCAS,             \* LIVE -> BUSY is a CAS
          CloseWakes,           \* closeEntry cancels both directions
          CloseDrains,          \* the OS close waits for the last reference
          DrainCheckUnderLock,  \* schdfdDrained runs under the waitqueue lock
          FlagRecheck           \* PD_FLAGS is read after publishing PD_WAIT

VARIABLES act, ref, closing, flag, p, woken, apc, ev, dpc, cqq, cqw, spc,
          attached, closes, bad

vars == <<act, ref, closing, flag, p, woken, apc, ev, dpc, cqq, cqw, spc,
          attached, closes, bad>>
ent == <<act, ref, closing>>
pd == <<flag, p, woken>>
cq == <<cqq, cqw>>
osv == <<attached, closes, bad>>
DS == 1..2

Init ==
  /\ act = "live" /\ ref = 1 /\ closing = FALSE
  /\ flag = [d \in DS |-> FALSE] /\ p = [d \in DS |-> "nowait"]
  /\ woken = [d \in DS |-> FALSE] /\ apc = [d \in DS |-> "a0"]
  /\ \E n \in {0, 1} : ev = [d \in DS |-> n]
  /\ dpc = [c \in DS |-> "d0"] /\ cqq = 0 /\ cqw = [c \in DS |-> FALSE]
  /\ spc = "s0" /\ attached = TRUE /\ closes = 0 /\ bad = FALSE

CanPin == act = "live" /\ ref > 0 /\ ~closing
(* pollUnblock: whoever replaces the parked pointer enqueues the task once. *)
Unblock(d, nxt) ==
  IF p[d] \in {"ready", nxt} THEN UNCHANGED <<p, woken>>
  ELSE /\ p' = [p EXCEPT ![d] = nxt]
       /\ woken' = (IF p[d] = "parked" THEN [woken EXCEPT ![d] = TRUE] ELSE woken)
(* schedLiveWaitqueueWakeOne(entry + FD_CLOSE_QUEUE) *)
DropWake == IF cqq = 0 THEN UNCHANGED cq
            ELSE cqq' = 0 /\ cqw' = [cqw EXCEPT ![cqq] = TRUE]

(* ---- waiters ---- *)
GoA(d, x) == apc' = [apc EXCEPT ![d] = x]
Pin(d) ==
  /\ apc[d] = "a0"
  /\ IF CanPin THEN ref' = ref + 1 /\ GoA(d, "a2")
               ELSE GoA(d, "ad") /\ UNCHANGED ref
  /\ UNCHANGED <<act, closing, pd, ev, dpc, cq, spc, osv>>
PinRecheck(d) ==
  /\ apc[d] = "a2" /\ GoA(d, IF act = "live" THEN "a3" ELSE "a8")
  /\ UNCHANGED <<ent, pd, ev, dpc, cq, spc, osv>>
CheckClosing(d) ==
  /\ apc[d] = "a3" /\ GoA(d, IF closing THEN "a8" ELSE "a4")
  /\ UNCHANGED <<ent, pd, ev, dpc, cq, spc, osv>>
PublishWait(d) ==
  /\ apc[d] = "a4"
  /\ IF p[d] = "ready"
       THEN GoA(d, "a8") /\ p' = [p EXCEPT ![d] = "nowait"]
       ELSE GoA(d, "a5") /\ p' = [p EXCEPT ![d] = "wait"]
  /\ UNCHANGED <<ent, flag, woken, ev, dpc, cq, spc, osv>>
RecheckFlag(d) ==
  /\ apc[d] = "a5"
  /\ IF FlagRecheck /\ flag[d]
       THEN /\ GoA(d, "a8")
            /\ p' = [p EXCEPT ![d] = IF p[d] = "wait" THEN "nowait" ELSE p[d]]
       ELSE GoA(d, "a6") /\ UNCHANGED p
  /\ UNCHANGED <<ent, flag, woken, ev, dpc, cq, spc, osv>>
ParkWaiter(d) ==
  /\ apc[d] = "a6"
  /\ IF p[d] = "wait" THEN GoA(d, "a7") /\ p' = [p EXCEPT ![d] = "parked"]
                      ELSE GoA(d, "a7r") /\ UNCHANGED p
  /\ UNCHANGED <<ent, flag, woken, ev, dpc, cq, spc, osv>>
ResumeWaiter(d) ==
  /\ apc[d] = "a7" /\ woken[d] /\ GoA(d, "a7r")
  /\ woken' = [woken EXCEPT ![d] = FALSE]
  /\ UNCHANGED <<ent, flag, p, ev, dpc, cq, spc, osv>>
ConsumeReady(d) ==
  /\ apc[d] = "a7r" /\ GoA(d, "a8")
  /\ p' = [p EXCEPT ![d] = IF p[d] = "ready" THEN "nowait" ELSE p[d]]
  /\ UNCHANGED <<ent, flag, woken, ev, dpc, cq, spc, osv>>
DropRef(d) ==
  /\ apc[d] = "a8" /\ ref' = ref - 1
  /\ GoA(d, IF closing /\ ref = 2 THEN "a9" ELSE "ad")
  /\ UNCHANGED <<act, closing, pd, ev, dpc, cq, spc, osv>>
WakeCloser(d) ==
  /\ apc[d] = "a9" /\ GoA(d, "ad") /\ DropWake
  /\ UNCHANGED <<ent, pd, ev, dpc, spc, osv>>
PollReady(d) ==
  /\ ev[d] = 1 /\ attached /\ ev' = [ev EXCEPT ![d] = 0] /\ Unblock(d, "ready")
  /\ UNCHANGED <<ent, flag, apc, dpc, cq, spc, osv>>

(* ---- netSockClose ---- *)
GoD(c, x) == dpc' = [dpc EXCEPT ![c] = x]
ClaimClose(c) ==
  /\ dpc[c] = "d0"
  /\ IF act # "live" THEN GoD(c, "dd") /\ UNCHANGED act
     ELSE IF ClaimCAS THEN GoD(c, "d1") /\ act' = "busy"
     ELSE GoD(c, "d0b") /\ UNCHANGED act
  /\ UNCHANGED <<ref, closing, pd, apc, ev, cq, spc, osv>>
ClaimStore(c) ==
  /\ dpc[c] = "d0b" /\ GoD(c, "d1") /\ act' = "busy"
  /\ UNCHANGED <<ref, closing, pd, apc, ev, cq, spc, osv>>
MarkClosing(c) ==
  /\ dpc[c] = "d1" /\ closing' = TRUE
  /\ GoD(c, IF closing \/ ~CloseWakes THEN "d4" ELSE "d2r")
  /\ UNCHANGED <<act, ref, pd, apc, ev, cq, spc, osv>>
FlagClosing(c) ==
  /\ \/ /\ dpc[c] = "d2r" /\ GoD(c, "d3r") /\ flag' = [flag EXCEPT ![1] = TRUE]
     \/ /\ dpc[c] = "d2w" /\ GoD(c, "d3w") /\ flag' = [flag EXCEPT ![2] = TRUE]
  /\ UNCHANGED <<ent, p, woken, apc, ev, cq, spc, osv>>
CancelWaiter(c) ==
  /\ \/ dpc[c] = "d3r" /\ GoD(c, "d2w") /\ Unblock(1, "nowait")
     \/ dpc[c] = "d3w" /\ GoD(c, "d4") /\ Unblock(2, "nowait")
  /\ UNCHANGED <<ent, flag, apc, ev, cq, spc, osv>>
DrainCheck(c) ==
  /\ dpc[c] = "d4" /\ GoD(c, IF ref <= 1 \/ ~CloseDrains THEN "d7" ELSE "d5")
  /\ UNCHANGED <<ent, pd, apc, ev, cq, spc, osv>>
ParkCloser(c) ==
  /\ dpc[c] = "d5"
  /\ \/ DrainCheckUnderLock /\ ref <= 1 /\ GoD(c, "d4") /\ UNCHANGED cqq
     \/ /\ ~(DrainCheckUnderLock /\ ref <= 1) /\ cqq = 0
        /\ GoD(c, "d6") /\ cqq' = c
  /\ UNCHANGED <<ent, pd, apc, ev, cqw, spc, osv>>
ResumeCloser(c) ==
  /\ dpc[c] = "d6" /\ cqw[c] /\ GoD(c, "d4") /\ cqw' = [cqw EXCEPT ![c] = FALSE]
  /\ UNCHANGED <<ent, pd, apc, ev, cqq, spc, osv>>
Detach(c) ==
  /\ dpc[c] = "d7" /\ GoD(c, "d8") /\ attached' = FALSE
  /\ ref' = 0 /\ act' = "free"
  /\ UNCHANGED <<closing, pd, apc, ev, cq, spc, closes, bad>>
OsClose(c) ==
  /\ dpc[c] = "d8" /\ GoD(c, "dd") /\ closes' = closes + 1
  /\ bad' = (bad \/ \E d \in DS : apc[d] \notin {"a0", "a9", "ad"})
  /\ UNCHANGED <<ent, pd, apc, ev, cq, spc, attached>>

(* ---- netSchdfdWakeAll ---- *)
WakeAllPin ==
  /\ spc = "s0"
  /\ IF CanPin THEN ref' = ref + 1 /\ spc' = "s1"
               ELSE spc' = "sd" /\ UNCHANGED ref
  /\ UNCHANGED <<act, closing, pd, apc, ev, dpc, cq, osv>>
WakeAllMark ==
  /\ spc = "s1" /\ closing' = TRUE /\ spc' = (IF closing THEN "s8" ELSE "s2")
  /\ UNCHANGED <<act, ref, pd, apc, ev, dpc, cq, osv>>
WakeAllFlag ==
  /\ \/ spc = "s2" /\ spc' = "s3" /\ flag' = [flag EXCEPT ![1] = TRUE]
     \/ spc = "s4" /\ spc' = "s5" /\ flag' = [flag EXCEPT ![2] = TRUE]
  /\ UNCHANGED <<ent, p, woken, apc, ev, dpc, cq, osv>>
WakeAllCancel ==
  /\ \/ spc = "s3" /\ spc' = "s4" /\ Unblock(1, "nowait")
     \/ spc = "s5" /\ spc' = "s8" /\ Unblock(2, "nowait")
  /\ UNCHANGED <<ent, flag, apc, ev, dpc, cq, osv>>
WakeAllDrop ==
  /\ spc = "s8" /\ ref' = ref - 1
  /\ spc' = (IF closing /\ ref = 2 THEN "s9" ELSE "sd")
  /\ UNCHANGED <<act, closing, pd, apc, ev, dpc, cq, osv>>
WakeAllWakeCloser ==
  /\ spc = "s9" /\ spc' = "sd" /\ DropWake
  /\ UNCHANGED <<ent, pd, apc, ev, dpc, osv>>

Step ==
  \/ \E d \in DS :
       \/ Pin(d) \/ PinRecheck(d) \/ CheckClosing(d) \/ PublishWait(d)
       \/ RecheckFlag(d) \/ ParkWaiter(d) \/ ResumeWaiter(d) \/ ConsumeReady(d)
       \/ DropRef(d) \/ WakeCloser(d) \/ PollReady(d)
  \/ \E c \in DS :
       \/ ClaimClose(c) \/ ClaimStore(c) \/ MarkClosing(c) \/ FlagClosing(c)
       \/ CancelWaiter(c) \/ DrainCheck(c) \/ ParkCloser(c) \/ ResumeCloser(c)
       \/ Detach(c) \/ OsClose(c)
  \/ WakeAllPin \/ WakeAllMark \/ WakeAllFlag \/ WakeAllCancel \/ WakeAllDrop
  \/ WakeAllWakeCloser

AllDone == /\ \A d \in DS : apc[d] = "ad" /\ dpc[d] = "dd"
           /\ spc = "sd" /\ closes >= 1
Next == Step \/ (AllDone /\ UNCHANGED vars)

NoDoubleClose == closes <= 1
NoCloseWhileReferenced == ~bad
WaitqueueConsistent ==
  /\ \A d \in DS : (p[d] = "parked") <=> (apc[d] = "a7" /\ ~woken[d])
  /\ \A c \in DS : (cqq = c) <=> (dpc[c] = "d6" /\ ~cqw[c])
NoWaiterHangs == ~(ENABLED Step) => AllDone
=============================================================================
