------------------------- MODULE WorkDequeChaseLev -------------------------
(***************************************************************************)
(* cjcj-runtime packages/rt_sched/work_deque.cj + cjthread.cj              *)
(*                                                                         *)
(* fam (chosen in Init, so families are a union, not a product):           *)
(*   "lifo"  pushBottom / popBottom / stealTop / dequeGrowWithDesc.        *)
(*           This is the rt_api run queue (processorPopLocal).             *)
(*   "fifo"  pushBottom+runqPutBatch / runqGrab by owner AND thieves.      *)
(*           This is the live scheduler (procEnqueue, procStealFrom).      *)
(*   "mixed" popBottom + runqGrab on one deque.  Forbidden by the comment  *)
(*           above runqGrab; used only as a negative control.              *)
(*   "cjt"   CJThread state word: spawn / dispatch / park / unpark /       *)
(*           recycle, PENDING->READY arbitrated by CAS.                    *)
(*                                                                         *)
(* Memory model: x86-TSO.  Every owner store enters the FIFO buffer sb;    *)
(* the SEQ_CST fence and each CAS require sb to be empty.  Thieves perform *)
(* no plain stores.  Reorderings weaker than TSO are NOT covered.          *)
(* Each shared load / CAS is one action; loads of words that only the      *)
(* owner writes are merged into the owner's adjacent action.               *)
(***************************************************************************)
EXTENDS Integers, Sequences, FiniteSets

CONSTANTS NTasks, Thieves, Families, Bug

VARIABLES
    fam,                  \* operation family of this behaviour
    top, bottom,          \* deque +128 / +256 as seen in memory
    ringPtr, buf,         \* published ring id, slots of both rings
    sb,                   \* owner's TSO store buffer
    obot, oring,          \* owner's program-order view of bottom / ringPtr
    opc, ot, on,          \* owner pc, loaded top, requested batch
    pushed,               \* tasks 1..pushed were accepted
    tpc, tt, tcnt, tring, titems, \* per-thief locals
    taken,                \* ghost: who consumed each task (0 = garbage slot)
    cst, rq               \* CJThread.state, number of run-queue entries

owner == <<obot, oring, opc, ot, on, pushed>>
thief == <<tpc, tt, tcnt, tring, titems>>
cjt   == <<cst, rq>>
vars  == <<fam, top, bottom, ringPtr, buf, sb, owner, thief, taken, cjt>>

DequeFams == {"lifo", "fifo", "mixed"}
Cap(r) == IF r = 1 THEN 2 ELSE 4
Slot(r, i) == i % Cap(r)                       \* dequeSlotPtr: idx & mask
Min(a, b) == IF a < b THEN a ELSE b
GrabLimit == 2

OwnerSlot(i) ==                                \* owner load with forwarding
    LET idx  == Slot(oring, i)
        hits == {k \in 1..Len(sb) : /\ sb[k][1] = "s"
                                    /\ sb[k][2] = oring
                                    /\ sb[k][3] = idx}
    IN IF hits = {} THEN buf[oring][idx]
       ELSE sb[CHOOSE k \in hits : \A j \in hits : j <= k][4]

Take(tk, i, who) ==
    [tk EXCEPT ![i] = IF @ = "none" THEN who
                      ELSE IF @ = "both" \/ @ # who THEN "both"
                      ELSE "twice"]

RECURSIVE TakeSeq(_, _)
TakeSeq(tk, s) == IF Len(s) = 0 THEN tk
                  ELSE TakeSeq(Take(tk, Head(s), "thief"), Tail(s))

Init ==
    /\ fam \in Families
    /\ top = 0 /\ bottom = 0
    /\ ringPtr = (IF fam = "lifo" THEN 1 ELSE 2)
    /\ buf = [r \in 1..2 |-> [i \in 0..3 |-> 0]]
    /\ sb = <<>>
    /\ obot = 0 /\ oring = ringPtr
    /\ opc = "idle" /\ ot = 0 /\ on = 0 /\ pushed = 0
    /\ tpc = [t \in Thieves |-> "idle"]
    /\ tt = [t \in Thieves |-> 0]
    /\ tcnt = [t \in Thieves |-> 0]
    /\ tring = [t \in Thieves |-> 0]
    /\ titems = [t \in Thieves |-> <<>>]
    /\ taken = [i \in 0..NTasks |-> "none"]
    /\ cst = "IDLE" /\ rq = 0

---------------------------------------------------------------------------
Flush ==
    /\ Len(sb) > 0
    /\ LET e == IF Len(sb) = 0 THEN <<"b", bottom, 0, 0>> ELSE Head(sb) IN
         /\ bottom'  = IF e[1] = "b" THEN e[2] ELSE bottom
         /\ ringPtr' = IF e[1] = "r" THEN e[2] ELSE ringPtr
         /\ buf' = IF e[1] = "s" THEN [buf EXCEPT ![e[2]][e[3]] = e[4]] ELSE buf
    /\ sb' = IF Len(sb) = 0 THEN sb ELSE Tail(sb)
    /\ UNCHANGED <<fam, top, owner, thief, taken, cjt>>

OwnerIdle == opc' = "idle" /\ ot' = 0 /\ on' = 0

PushLoadTop ==                                 \* pushBottom / runqPutBatch
    /\ fam \in DequeFams /\ opc = "idle" /\ pushed < NTasks
    /\ ot' = top
    /\ on' \in {n \in (IF fam = "fifo" THEN {1, 2} ELSE {1}) : n <= NTasks - pushed}
    /\ opc' = "push"
    /\ UNCHANGED <<fam, top, bottom, ringPtr, buf, sb, obot, oring, pushed, thief, taken, cjt>>

PushCommit ==
    /\ opc = "push"
    /\ LET room  == Cap(oring) - (obot - ot)
           n     == Min(on, room)
           slots == [k \in 1..n |-> <<"s", oring, Slot(oring, obot + k - 1), pushed + k>>]
           bot   == << <<"b", obot + n, 0, 0>> >>
       IN IF room <= 0
          THEN /\ opc' = IF oring = 1 THEN "grow" ELSE "idle"
               /\ ot' = 0 /\ on' = 0
               /\ UNCHANGED <<sb, obot, pushed>>
          ELSE /\ sb' = IF Bug = "BottomBeforeSlot" THEN sb \o bot \o slots
                                                    ELSE sb \o slots \o bot
               /\ obot' = obot + n /\ pushed' = pushed + n
               /\ OwnerIdle
    /\ UNCHANGED <<fam, top, bottom, ringPtr, buf, oring, thief, taken, cjt>>

Grow ==                                        \* dequeGrowWithDesc
    /\ opc = "grow"
    /\ LET cnt    == IF obot > top THEN obot - top ELSE 0
           copies == [k \in 1..cnt |->
                        <<"s", 2, Slot(2, top + k - 1), OwnerSlot(top + k - 1)>>]
       IN sb' = sb \o copies \o << <<"r", 2, 0, 0>> >>
    /\ oring' = 2
    /\ OwnerIdle
    /\ UNCHANGED <<fam, top, bottom, ringPtr, buf, obot, pushed, thief, taken, cjt>>

PopReserve ==                                  \* popBottom: bottom = b
    /\ fam \in {"lifo", "mixed"} /\ opc = "idle"
    /\ obot' = obot - 1
    /\ sb' = Append(sb, <<"b", obot - 1, 0, 0>>)
    /\ opc' = IF Bug = "NoFence" THEN "popTop" ELSE "popFence"
    /\ UNCHANGED <<fam, top, bottom, ringPtr, buf, oring, ot, on, pushed, thief, taken, cjt>>

PopFence ==                                    \* atomicFence(SEQ_CST)
    /\ opc = "popFence" /\ Len(sb) = 0
    /\ opc' = "popTop"
    /\ UNCHANGED <<fam, top, bottom, ringPtr, buf, sb, obot, oring, ot, on, pushed, thief, taken, cjt>>

PopTop ==
    /\ opc = "popTop"
    /\ IF top < obot \/ (Bug = "LastItemNoCas" /\ top = obot)
       THEN /\ taken' = Take(taken, OwnerSlot(obot), "owner")
            /\ OwnerIdle /\ UNCHANGED <<sb, obot>>
       ELSE IF top = obot
       THEN /\ ot' = top /\ opc' = "popCas"
            /\ UNCHANGED <<sb, obot, on, taken>>
       ELSE /\ sb' = Append(sb, <<"b", obot + 1, 0, 0>>)
            /\ obot' = obot + 1
            /\ OwnerIdle /\ UNCHANGED taken
    /\ UNCHANGED <<fam, top, bottom, ringPtr, buf, oring, pushed, thief, cjt>>

PopCas ==                                      \* single-item arbitration
    /\ opc = "popCas" /\ Len(sb) = 0
    /\ IF top = ot
       THEN top' = top + 1 /\ taken' = Take(taken, OwnerSlot(obot), "owner")
       ELSE UNCHANGED <<top, taken>>
    /\ sb' = Append(sb, <<"b", obot + 1, 0, 0>>)
    /\ obot' = obot + 1
    /\ OwnerIdle
    /\ UNCHANGED <<fam, bottom, ringPtr, buf, oring, pushed, thief, cjt>>

OwnerGrabLoad ==                               \* owner runqGrab(dq, local, 1)
    /\ fam = "fifo" /\ opc = "idle" /\ obot > top
    /\ ot' = top /\ opc' = "grabCas"
    /\ UNCHANGED <<fam, top, bottom, ringPtr, buf, sb, obot, oring, on, pushed, thief, taken, cjt>>

OwnerGrabCas ==
    /\ opc = "grabCas" /\ Len(sb) = 0
    /\ IF top = ot
       THEN top' = top + 1 /\ taken' = Take(taken, OwnerSlot(ot), "owner")
       ELSE UNCHANGED <<top, taken>>
    /\ OwnerIdle
    /\ UNCHANGED <<fam, bottom, ringPtr, buf, sb, obot, oring, pushed, thief, cjt>>

---------------------------------------------------------------------------
ThiefIdle(t) ==
    /\ tpc' = [tpc EXCEPT ![t] = "idle"] /\ tt' = [tt EXCEPT ![t] = 0]
    /\ tcnt' = [tcnt EXCEPT ![t] = 0]    /\ tring' = [tring EXCEPT ![t] = 0]
    /\ titems' = [titems EXCEPT ![t] = <<>>]

StealRingEarly(t) ==                           \* negative control only
    /\ Bug = "RingBeforeBottom" /\ fam \in DequeFams /\ tpc[t] = "idle"
    /\ tring' = [tring EXCEPT ![t] = ringPtr]
    /\ tpc' = [tpc EXCEPT ![t] = "ringed"]
    /\ UNCHANGED <<fam, top, bottom, ringPtr, buf, sb, owner, tt, tcnt, titems, taken, cjt>>

StealLoadTop(t) ==
    /\ fam \in DequeFams
    /\ tpc[t] = (IF Bug = "RingBeforeBottom" THEN "ringed" ELSE "idle")
    /\ tt' = [tt EXCEPT ![t] = top]
    /\ tpc' = [tpc EXCEPT ![t] = "bot"]
    /\ UNCHANGED <<fam, top, bottom, ringPtr, buf, sb, owner, tcnt, tring, titems, taken, cjt>>

StealLoadBottom(t) ==
    /\ tpc[t] = "bot"
    /\ IF bottom <= tt[t]
       THEN ThiefIdle(t)                       \* DEQUE_STEAL_EMPTY
       ELSE /\ tcnt' = [tcnt EXCEPT ![t] = bottom - tt[t]]
            /\ tpc' = [tpc EXCEPT ![t] = "ring"]
            /\ UNCHANGED <<tt, tring, titems>>
    /\ UNCHANGED <<fam, top, bottom, ringPtr, buf, sb, owner, taken, cjt>>

StealLoadRing(t) ==
    /\ tpc[t] = "ring"
    /\ LET r    == IF Bug = "RingBeforeBottom" THEN tring[t] ELSE ringPtr
           grab == fam \in {"fifo", "mixed"}
       IN IF grab /\ tcnt[t] > Cap(r)
          THEN ThiefIdle(t)                    \* runqGrab: continue
          ELSE /\ tring' = [tring EXCEPT ![t] = r]
               /\ tcnt' = [tcnt EXCEPT ![t] =
                     IF grab THEN Min((tcnt[t] + 1) \div 2, GrabLimit) ELSE 1]
               /\ tpc' = [tpc EXCEPT ![t] = "item"]
               /\ UNCHANGED <<tt, titems>>
    /\ UNCHANGED <<fam, top, bottom, ringPtr, buf, sb, owner, taken, cjt>>

StealLoadItem(t) ==
    /\ tpc[t] = "item"
    /\ LET k == Len(titems[t]) IN
         /\ titems' = [titems EXCEPT ![t] =
                         Append(@, buf[tring[t]][Slot(tring[t], tt[t] + k)])]
         /\ tpc' = [tpc EXCEPT ![t] = IF k + 1 = tcnt[t] THEN "cas" ELSE "item"]
    /\ UNCHANGED <<fam, top, bottom, ringPtr, buf, sb, owner, tt, tcnt, tring, taken, cjt>>

StealCas(t) ==
    /\ tpc[t] = "cas"
    /\ IF top = tt[t]
       THEN top' = top + tcnt[t] /\ taken' = TakeSeq(taken, titems[t])
       ELSE UNCHANGED <<top, taken>>           \* DEQUE_STEAL_ABORT / retry
    /\ ThiefIdle(t)
    /\ UNCHANGED <<fam, bottom, ringPtr, buf, sb, owner, cjt>>

---------------------------------------------------------------------------
deque == <<top, bottom, ringPtr, buf, sb>>

CjtSpawn ==
    /\ fam = "cjt" /\ cst = "IDLE" /\ cst' = "READY" /\ rq' = rq + 1
    /\ UNCHANGED <<fam, deque, owner, thief, taken>>

CjtDispatch ==
    /\ fam = "cjt" /\ rq > 0 /\ cst' = "RUNNING" /\ rq' = rq - 1
    /\ UNCHANGED <<fam, deque, owner, thief, taken>>

CjtPark ==
    /\ fam = "cjt" /\ cst = "RUNNING" /\ cst' = "PENDING"
    /\ UNCHANGED <<fam, deque, owner, thief, taken, rq>>

CjtRecycle ==
    /\ fam = "cjt" /\ cst = "RUNNING" /\ cst' = "IDLE"
    /\ UNCHANGED <<fam, deque, owner, thief, taken, rq>>

CjtUnpark(t) ==                                \* CAS PENDING -> READY
    /\ fam = "cjt" /\ tpc[t] = "idle" /\ cst = "PENDING"
    /\ IF Bug = "BlindUnpark"
       THEN tpc' = [tpc EXCEPT ![t] = "blind"] /\ UNCHANGED cst
       ELSE tpc' = [tpc EXCEPT ![t] = "enq"] /\ cst' = "READY"
    /\ UNCHANGED <<fam, deque, owner, tt, tcnt, tring, titems, taken, rq>>

CjtUnparkBlind(t) ==                           \* negative control only
    /\ tpc[t] = "blind" /\ cst' = "READY"
    /\ tpc' = [tpc EXCEPT ![t] = "enq"]
    /\ UNCHANGED <<fam, deque, owner, tt, tcnt, tring, titems, taken, rq>>

CjtUnparkEnq(t) ==
    /\ tpc[t] = "enq" /\ rq' = rq + 1
    /\ tpc' = [tpc EXCEPT ![t] = "idle"]
    /\ UNCHANGED <<fam, deque, owner, tt, tcnt, tring, titems, taken, cst>>

---------------------------------------------------------------------------
Next ==
    \/ Flush \/ PushLoadTop \/ PushCommit \/ Grow
    \/ PopReserve \/ PopFence \/ PopTop \/ PopCas
    \/ OwnerGrabLoad \/ OwnerGrabCas
    \/ CjtSpawn \/ CjtDispatch \/ CjtPark \/ CjtRecycle
    \/ \E t \in Thieves :
         \/ StealRingEarly(t) \/ StealLoadTop(t) \/ StealLoadBottom(t)
         \/ StealLoadRing(t) \/ StealLoadItem(t) \/ StealCas(t)
         \/ CjtUnpark(t) \/ CjtUnparkBlind(t) \/ CjtUnparkEnq(t)

Spec == Init /\ [][Next]_vars

---------------------------------------------------------------------------
NoDuplicateTake == \A i \in 1..NTasks : taken[i] \notin {"both", "twice"}

(* The owner pop and a thief steal never both obtain the same task.        *)
LastItemExclusive == \A i \in 1..NTasks : taken[i] # "both"

(* No consumer ever returns an unwritten slot.                             *)
NoGarbageTake == taken[0] = "none"

(* With the owner between operations and its stores drained, an accepted   *)
(* task is in the live window [top, bottom) exactly once iff not consumed. *)
NoLostTask ==
    (fam \in DequeFams /\ opc = "idle" /\ Len(sb) = 0) =>
        \A i \in 1..pushed :
            Cardinality({k \in top..(bottom - 1) :
                            buf[ringPtr][Slot(ringPtr, k)] = i})
              = (IF taken[i] = "none" THEN 1 ELSE 0)

(* A CJThread is running, queued or about to be queued at most once.       *)
CJThreadSingleActivation ==
    fam = "cjt" =>
        rq + Cardinality({t \in Thieves : tpc[t] = "enq"})
           + (IF cst = "RUNNING" THEN 1 ELSE 0) <= 1
=============================================================================
