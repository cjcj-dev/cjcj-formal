------------------------- MODULE IoUringSubmission -------------------------
(***************************************************************************)
(* rt_net/iouring_ring.cj + iouring_worker.cj (e319d3de): one issuer, one  *)
(* ring, one descriptor slot that is closed and recycled once.             *)
(*                                                                         *)
(* Requests.  Ops 1 and 2 are one-shot socketCompletion frames; 3 is the   *)
(* multishot stream slot; 0 is the borrowed flushWithSend buffer.          *)
(* SQE/CQE tags:  o (op), 10+o (its ASYNC_CANCEL), 0 (send), 3 (stream     *)
(* terminal shot), 4 (stream data with F_MORE), 5 (data without F_MORE),   *)
(* 13 (stream cancel).  NIL marks a slot whose entry was already consumed. *)
(*                                                                         *)
(* Ring indices are modulo 2*Cap, as the u32 counters are modulo 2^32.     *)
(* Init picks one of two workloads: ops 1+2+send, or op 1+stream+send.     *)
(* Memory is sequentially consistent.  Not modelled: the provided-buffer   *)
(* ring, accept FIFO, ST_RETIRE migration, worker exit.                    *)
(* OwnerMayBlock = TRUE is the HEAD finding, FALSE the checked protocol.   *)
(***************************************************************************)
EXTENDS Integers, Sequences, FiniteSets

CONSTANTS SqCap, CqCap,
          FullCheck,       \* ringEnqueue: tail - head > mask => FALSE
          RetractSend,     \* flushWithSend takes back an unconsumed SQE
          HeadAfterRead,   \* drainWorker publishes cqHead after the copies
          CancelHoldsRef,  \* OP_REFS = 2 while a cancel is outstanding
          CloseDrains,     \* netSchdfdDeregister waits for schdfdDrained
          EpochAfterBit,   \* closeEntry: CLOSING bit, then g_ioCloseEpoch++
          RetryCancel,     \* a cancel that found the SQ full is retried
          OwnerMayBlock    \* the issuer runs a task that blocks natively

VARIABLES sqHead, sqTail, sqArr, clobbered,
          cqHead, cqPos, cqEnd, cqTail, cqArr, overflow, cqBad, draining,
          kern, wrongGen,
          op, opGen, refs, reason, due, badFrame,
          streamOn, armed, cancel, data, budget, reader,
          send, sendTail,
          gen, closing, fdRefs, closer, epoch, seen, rescan, blocked

sqV  == <<sqHead, sqTail, sqArr, clobbered>>
cqV  == <<cqHead, cqPos, cqEnd, cqTail, cqArr, overflow, cqBad, draining>>
kV   == <<kern, wrongGen>>
opV  == <<op, opGen, refs, reason, due, badFrame>>
stV  == <<streamOn, armed, cancel, data, budget, reader>>
sndV == <<send, sendTail>>
fdV  == <<gen, closing, fdRefs, closer, epoch>>
scV  == <<seen, rescan>>
vars == <<sqV, cqV, kV, opV, stV, sndV, fdV, scV, blocked>>

NIL == -1
Ops == {1, 2}
SqMod == 2 * SqCap
CqMod == 2 * CqCap
SqCount == (sqTail - sqHead + SqMod) % SqMod
CqUnpublished == (cqTail - cqHead + CqMod) % CqMod
CqUnread == (cqTail - cqPos + CqMod) % CqMod

SqPending(t) == \E i \in 0..(SqCount - 1) : sqArr[(sqHead + i) % SqCap] = t
CqHolds(t) == \/ \E i \in 0..(CqUnread - 1) : cqArr[(cqPos + i) % CqCap] = t
              \/ \E i \in 1..Len(overflow) : overflow[i] = t
OpFrameLive(o) == op[o] \in {"parked", "woken"}

Init ==
  /\ sqHead = 0 /\ sqTail = 0 /\ sqArr = [i \in 0..(SqCap - 1) |-> NIL]
  /\ clobbered = FALSE
  /\ cqHead = 0 /\ cqPos = 0 /\ cqEnd = 0 /\ cqTail = 0
  /\ cqArr = [i \in 0..(CqCap - 1) |-> NIL]
  /\ overflow = <<>> /\ cqBad = FALSE /\ draining = FALSE
  /\ kern = {} /\ wrongGen = FALSE
  /\ \/ op = [o \in Ops |-> "idle"] /\ reader = "done"
     \/ op = [o \in Ops |-> IF o = 1 THEN "idle" ELSE "done"] /\ reader = "idle"
  /\ opGen = [o \in Ops |-> 0]
  /\ refs = [o \in Ops |-> 0] /\ reason = [o \in Ops |-> FALSE]
  /\ due = FALSE /\ badFrame = FALSE
  /\ streamOn = FALSE /\ armed = FALSE /\ cancel = FALSE /\ data = FALSE
  /\ budget = 1
  /\ send = "idle" /\ sendTail = 0
  /\ gen = 1 /\ closing = FALSE /\ fdRefs = 1 /\ closer = "open"
  /\ epoch = 0 /\ seen = 0 /\ rescan = FALSE /\ blocked = FALSE

(* The issuer between runtime calls; a send borrows it until it returns. *)
OwnerFree == ~blocked /\ ~draining /\ send \in {"idle", "done"}
SqFree == IF FullCheck THEN SqCap - SqCount ELSE SqCap + 1

(* Write the sequence w at the tail and publish it (ringEnqueue). *)
Enqueue(w) ==
  /\ sqArr' = [i \in 0..(SqCap - 1) |->
       LET hit == {j \in 1..Len(w) : (sqTail + j - 1) % SqCap = i}
       IN IF hit = {} THEN sqArr[i]
          ELSE w[CHOOSE j \in hit : \A k \in hit : k <= j]]
  /\ sqTail' = (sqTail + Len(w)) % SqMod
  /\ clobbered' = (clobbered \/ SqCount + Len(w) > SqCap)
  /\ UNCHANGED sqHead

(* Kernel CQE post.  With NODROP a full CQ spills to the overflow list. *)
Post(c, t) ==
  IF ((c.tail - cqHead + CqMod) % CqMod) >= CqCap \/ Len(c.ovf) > 0
  THEN [c EXCEPT !.ovf = Append(@, t)]
  ELSE [c EXCEPT !.arr = [@ EXCEPT ![c.tail % CqCap] = t],
                 !.tail = (@ + 1) % CqMod,
                 !.bad = @ \/ ((c.tail - cqPos + CqMod) % CqMod) >= CqCap]
CqNow == [arr |-> cqArr, tail |-> cqTail, ovf |-> overflow, bad |-> cqBad]
SetCq(c) == /\ cqArr' = c.arr /\ cqTail' = c.tail
            /\ overflow' = c.ovf /\ cqBad' = c.bad
            /\ UNCHANGED <<cqHead, cqPos, cqEnd, draining>>

(* ---------------- one-shot operation: socketCompletion ----------------- *)
PinOp(o) ==
  /\ op[o] = "idle" /\ closer # "closed" /\ (o = 1 => gen = 1)
  /\ IF closing
     THEN op' = [op EXCEPT ![o] = "done"] /\ UNCHANGED <<opGen, fdRefs>>
     ELSE /\ op' = [op EXCEPT ![o] = "pinned"]
          /\ opGen' = [opGen EXCEPT ![o] = gen] /\ fdRefs' = fdRefs + 1
  /\ UNCHANGED <<sqV, cqV, kV, refs, reason, due, badFrame, stV, sndV,
                 gen, closing, closer, epoch, scV, blocked>>

(* CLOSING check, SQE publication, list link and park are one issuer step. *)
SubmitOp(o) ==
  /\ OwnerFree /\ op[o] = "pinned"
  /\ IF closing \/ SqFree = 0
     THEN /\ op' = [op EXCEPT ![o] = "done"] /\ fdRefs' = fdRefs - 1
          /\ UNCHANGED <<sqV, refs>>
     ELSE /\ Enqueue(<<o>>)
          /\ op' = [op EXCEPT ![o] = "parked"]
          /\ refs' = [refs EXCEPT ![o] = 1] /\ UNCHANGED fdRefs
  /\ UNCHANGED <<cqV, kV, opGen, reason, due, badFrame, stV, sndV,
                 gen, closing, closer, epoch, scV, blocked>>

ResumeOp(o) ==
  /\ op[o] = "woken"
  /\ op' = [op EXCEPT ![o] = "done"] /\ fdRefs' = fdRefs - 1
  /\ UNCHANGED <<sqV, cqV, kV, opGen, refs, reason, due, badFrame, stV, sndV,
                 gen, closing, closer, epoch, scV, blocked>>

(* The IO_NEXT_DEADLINE of op 1 passes. *)
Expire ==
  /\ op[1] = "parked" /\ ~due /\ due' = TRUE
  /\ UNCHANGED <<sqV, cqV, kV, op, opGen, refs, reason, badFrame, stV, sndV,
                 fdV, scV, blocked>>

(* ---------------- multishot stream: streamWait/startStream ------------- *)
StartStream ==
  /\ OwnerFree /\ reader = "idle" /\ gen = 1 /\ closer # "closed"
  /\ IF closing \/ SqFree = 0
     THEN reader' = "done" /\ UNCHANGED <<sqV, streamOn, armed, fdRefs>>
     ELSE /\ Enqueue(<<3>>)
          /\ streamOn' = TRUE /\ armed' = TRUE /\ reader' = "wait"
          /\ fdRefs' = fdRefs + 2
  /\ UNCHANGED <<cqV, kV, opV, cancel, data, budget, sndV,
                 gen, closing, closer, epoch, scV, blocked>>

ResumeReader ==
  /\ reader = "woken" /\ reader' = "done" /\ data' = FALSE
  /\ fdRefs' = fdRefs - 1
  /\ rescan' = (rescan \/ (streamOn /\ ~armed))       \* popStream
  /\ UNCHANGED <<sqV, cqV, kV, opV, streamOn, armed, cancel, budget, sndV,
                 gen, closing, closer, epoch, seen, blocked>>

(* ---------------- flushWithSend ---------------------------------------- *)
SendBegin ==
  /\ OwnerFree /\ send = "idle" /\ SqCount > 0 /\ SqFree > 0
  /\ sendTail' = sqTail /\ Enqueue(<<0>>) /\ send' = "queued"
  /\ UNCHANGED <<cqV, kV, opV, stV, fdV, scV, blocked>>

SendCheck ==
  /\ ~blocked /\ ~draining /\ send = "queued"
  /\ IF sqHead = (sendTail + 1) % SqMod
     THEN send' = "wait" /\ UNCHANGED <<sqV, sendTail>>
     ELSE /\ send' = "done" /\ sendTail' = 0
          /\ IF RetractSend
             THEN /\ sqTail' = sendTail
                  /\ sqArr' = [sqArr EXCEPT ![sendTail % SqCap] = NIL]
                  /\ UNCHANGED <<sqHead, clobbered>>
             ELSE UNCHANGED sqV
  /\ UNCHANGED <<cqV, kV, opV, stV, fdV, scV, blocked>>

SendReturn ==
  /\ ~blocked /\ ~draining /\ send = "got" /\ send' = "done" /\ sendTail' = 0
  /\ UNCHANGED <<sqV, cqV, kV, opV, stV, fdV, scV, blocked>>

(* ---------------- kernel ----------------------------------------------- *)
(* io_uring_enter consumes a prefix; a short submission is fewer steps.    *)
Bound(t) == IF t = 3 THEN 1 ELSE opGen[t]
Enter ==
  /\ ~blocked /\ ~draining /\ send # "got" /\ SqCount > 0
  /\ LET t == sqArr[sqHead % SqCap] IN
     /\ sqHead' = (sqHead + 1) % SqMod
     /\ sqArr' = [sqArr EXCEPT ![sqHead % SqCap] = NIL]
     /\ CASE t \in {1, 2, 3} ->
               /\ kern' = kern \cup {t}
               /\ wrongGen' = (wrongGen \/ Bound(t) # gen
                                        \/ closer = "closed")
               /\ UNCHANGED cqV
          [] t = 0 -> SetCq(Post(CqNow, 0)) /\ UNCHANGED kV
          [] t > 10 /\ (t - 10) \in kern ->
               /\ kern' = kern \ {t - 10} /\ UNCHANGED wrongGen
               /\ \/ SetCq(Post(Post(CqNow, t - 10), t))
                  \/ SetCq(Post(Post(CqNow, t), t - 10))
          [] t > 10 /\ (t - 10) \notin kern ->            \* -ENOENT
               SetCq(Post(CqNow, t)) /\ UNCHANGED kV
          [] OTHER -> UNCHANGED <<cqV, kV>>
  /\ UNCHANGED <<sqTail, clobbered, opV, stV, sndV, fdV, scV, blocked>>

FlushOverflow ==                                 \* enter with GETEVENTS
  /\ ~blocked /\ ~draining /\ Len(overflow) > 0 /\ CqUnpublished < CqCap
  /\ SetCq([Post([CqNow EXCEPT !.ovf = <<>>], Head(overflow))
              EXCEPT !.ovf = Tail(overflow)])
  /\ UNCHANGED <<sqV, kV, opV, stV, sndV, fdV, scV, blocked>>

CompleteOp(o) ==
  /\ o \in kern /\ kern' = kern \ {o} /\ SetCq(Post(CqNow, o))
  /\ UNCHANGED <<sqV, wrongGen, opV, stV, sndV, fdV, scV, blocked>>

StreamShot(t) ==                       \* t = 4 keeps the request in flight
  /\ 3 \in kern /\ budget > 0 /\ budget' = budget - 1
  /\ kern' = (IF t = 4 THEN kern ELSE kern \ {3})
  /\ SetCq(Post(CqNow, t))
  /\ UNCHANGED <<sqV, wrongGen, opV, streamOn, armed, cancel, data, reader,
                 sndV, fdV, scV, blocked>>

(* ---------------- drainWorker ------------------------------------------ *)
DrainBegin ==
  /\ ~blocked /\ ~draining /\ send \in {"idle", "wait", "done"}
  /\ cqTail # cqHead
  /\ draining' = TRUE /\ cqEnd' = cqTail
  /\ cqHead' = (IF HeadAfterRead THEN cqHead ELSE cqTail)
  /\ UNCHANGED <<sqV, cqPos, cqTail, cqArr, overflow, cqBad, kV, opV, stV,
                 sndV, fdV, scV, blocked>>

DropRef(o) ==
  /\ badFrame' = (badFrame \/ ~OpFrameLive(o))
  /\ refs' = [refs EXCEPT ![o] = IF @ > 0 THEN @ - 1 ELSE 0]
  /\ op' = (IF refs[o] = 1 /\ op[o] = "parked"
            THEN [op EXCEPT ![o] = "woken"] ELSE op)
  /\ UNCHANGED <<opGen, reason, due>>
WakeReader == reader' = (IF reader = "wait" THEN "woken" ELSE reader)

DrainOne ==
  /\ draining /\ cqPos # cqEnd /\ ~blocked
  /\ LET t == cqArr[cqPos % CqCap] IN
     /\ cqPos' = (cqPos + 1) % CqMod
     /\ cqArr' = [cqArr EXCEPT ![cqPos % CqCap] = NIL]
     /\ CASE t = 0 ->
               send' = "got" /\ UNCHANGED <<sendTail, sqV, opV, stV, rescan>>
          [] t \in {1, 2, 11, 12} ->
               /\ DropRef(IF t > 10 THEN t - 10 ELSE t)
               /\ UNCHANGED <<sndV, sqV, stV, rescan>>
          [] t = 13 -> /\ cancel' = FALSE /\ rescan' = TRUE
                       /\ UNCHANGED <<sndV, sqV, opV, streamOn, armed, data,
                                      budget, reader>>
          [] t = 3 -> /\ armed' = FALSE /\ rescan' = TRUE
                      /\ UNCHANGED <<sndV, sqV, opV, streamOn, cancel, data,
                                     budget, reader>>
          [] t = 4 -> /\ data' = TRUE /\ WakeReader
                      /\ UNCHANGED <<sndV, sqV, opV, streamOn, armed, cancel,
                                     budget, rescan>>
          [] t = 5 -> /\ data' = TRUE /\ WakeReader
                      /\ IF ~cancel /\ SqFree > 0           \* armStream
                         THEN Enqueue(<<3>>) /\ UNCHANGED <<armed, rescan>>
                         ELSE /\ armed' = FALSE /\ rescan' = TRUE
                              /\ UNCHANGED sqV
                      /\ UNCHANGED <<sndV, opV, streamOn, cancel, budget>>
          [] OTHER -> UNCHANGED <<sndV, sqV, opV, stV, rescan>>
  /\ UNCHANGED <<cqHead, cqEnd, cqTail, overflow, cqBad, draining, kV, fdV,
                 seen, blocked>>

DrainEnd ==
  /\ draining /\ cqPos = cqEnd /\ ~blocked
  /\ draining' = FALSE /\ cqHead' = cqEnd /\ cqEnd' = 0
  /\ UNCHANGED <<sqV, cqPos, cqTail, cqArr, overflow, cqBad, kV, opV, stV,
                 sndV, fdV, scV, blocked>>

(* ---------------- checkCancellations + retireStreams ------------------- *)
WantOp(o) == op[o] = "parked" /\ ~reason[o] /\ (closing \/ (o = 1 /\ due))
Wanted == (IF streamOn /\ armed /\ ~cancel /\ closing THEN <<13>> ELSE <<>>)
          \o (IF WantOp(1) THEN <<11>> ELSE <<>>)
          \o (IF WantOp(2) THEN <<12>> ELSE <<>>)
Scan ==
  /\ OwnerFree /\ (epoch # seen \/ rescan \/ (WantOp(1) /\ due))
  /\ LET k == IF Len(Wanted) < SqFree THEN Len(Wanted) ELSE SqFree
         w == SubSeq(Wanted, 1, k)
         got == {w[j] : j \in 1..k}
         detach == streamOn /\ ~armed /\ ~cancel /\ (closing \/ ~data)
     IN /\ Enqueue(w)
        /\ rescan' = (RetryCancel /\ k < Len(Wanted))
        /\ seen' = epoch
        /\ reason' = [o \in Ops |-> reason[o] \/ (10 + o) \in got]
        /\ refs' = [o \in Ops |->
                      IF (10 + o) \in got /\ CancelHoldsRef THEN 2 ELSE refs[o]]
        /\ cancel' = (cancel \/ 13 \in got)
        /\ streamOn' = (streamOn /\ ~detach)
        /\ data' = (data /\ ~closing)
        /\ reader' = (IF detach /\ reader = "wait" THEN "woken" ELSE reader)
        /\ fdRefs' = (IF detach THEN fdRefs - 1 ELSE fdRefs)
  /\ UNCHANGED <<cqV, kV, op, opGen, due, badFrame, armed, budget, sndV,
                 gen, closing, closer, epoch, blocked>>

(* ---------------- close and descriptor recycling ----------------------- *)
CloseMark ==
  /\ \/ closer = "open" /\ EpochAfterBit /\ closer' = "marked"
     \/ closer = "bumped" /\ closer' = "signalled"
  /\ closing' = TRUE
  /\ UNCHANGED <<sqV, cqV, kV, opV, stV, sndV, gen, fdRefs, epoch, scV,
                 blocked>>
CloseSignal ==
  /\ \/ closer = "marked" /\ closer' = "signalled"
     \/ closer = "open" /\ ~EpochAfterBit /\ closer' = "bumped"
  /\ epoch' = (IF fdRefs > 1 THEN 1 ELSE epoch)
  /\ UNCHANGED <<sqV, cqV, kV, opV, stV, sndV, gen, closing, fdRefs, scV,
                 blocked>>
CloseFd ==
  /\ closer = "signalled" /\ (CloseDrains => fdRefs = 1)
  /\ closer' = "closed"
  /\ UNCHANGED <<sqV, cqV, kV, opV, stV, sndV, gen, closing, fdRefs, epoch,
                 scV, blocked>>
Reopen ==
  /\ closer = "closed" /\ closer' = "recycled"
  /\ gen' = 2 /\ closing' = FALSE /\ fdRefs' = 1
  /\ UNCHANGED <<sqV, cqV, kV, opV, stV, sndV, epoch, scV, blocked>>

(* HEAD: only the issuer may touch the ring, so a native block strands it. *)
OwnerBlock ==
  /\ OwnerMayBlock /\ OwnerFree /\ \E o \in Ops : op[o] = "parked"
  /\ blocked' = TRUE
  /\ UNCHANGED <<sqV, cqV, kV, opV, stV, sndV, fdV, scV>>

Next ==
  \/ \E o \in Ops : PinOp(o) \/ SubmitOp(o) \/ ResumeOp(o) \/ CompleteOp(o)
  \/ Expire \/ StartStream \/ ResumeReader
  \/ SendBegin \/ SendCheck \/ SendReturn
  \/ Enter \/ FlushOverflow \/ StreamShot(3) \/ StreamShot(4) \/ StreamShot(5)
  \/ DrainBegin \/ DrainOne \/ DrainEnd \/ Scan
  \/ CloseMark \/ CloseSignal \/ CloseFd \/ Reopen \/ OwnerBlock

Spec == Init /\ [][Next]_vars

(* ---------------- invariants ------------------------------------------- *)
NoSqOverwrite == ~clobbered
NoCqOverwrite == ~cqBad
(* No I/O starts on, and no CQE is delivered to, another fd generation.    *)
NoWrongGeneration ==
  /\ ~wrongGen
  /\ \A o \in Ops : (SqPending(o) \/ o \in kern \/ CqHolds(o))
                      => opGen[o] = gen /\ closer # "closed"
  /\ (SqPending(3) \/ 3 \in kern \/ CqHolds(3) \/ CqHolds(4) \/ CqHolds(5))
       => gen = 1 /\ closer # "closed"
(* A request slot or borrowed buffer outlives every kernel reference.      *)
SlotOutlivesKernel ==
  /\ ~badFrame
  /\ \A o \in Ops : (SqPending(o) \/ o \in kern \/ CqHolds(o)
                      \/ SqPending(10 + o) \/ CqHolds(10 + o)) => OpFrameLive(o)
  /\ (SqPending(3) \/ 3 \in kern \/ SqPending(13) \/ CqHolds(13)) => streamOn
  /\ SqPending(0) => send = "queued"
  /\ CqHolds(0) => send \in {"queued", "wait"}
(* Every sleeper has a wake source that the running issuer will process.   *)
NoLostWakeup ==
  /\ \A o \in Ops : op[o] = "parked" =>
       /\ ~blocked
       /\ SqPending(o) \/ o \in kern \/ CqHolds(o)
            \/ SqPending(10 + o) \/ CqHolds(10 + o)
       /\ (closing /\ closer = "signalled" /\ ~reason[o])
            => (epoch # seen \/ rescan)
  /\ reader = "wait" => streamOn
  /\ (streamOn /\ armed) => (SqPending(3) \/ 3 \in kern \/ CqHolds(3)
                              \/ CqHolds(5))
  /\ (streamOn /\ cancel) => (SqPending(13) \/ CqHolds(13))
  /\ (streamOn /\ ~cancel /\ closing /\ closer = "signalled")
       => (epoch # seen \/ rescan)
  /\ (streamOn /\ ~armed /\ ~cancel /\ reader = "wait") => rescan
  /\ send = "wait" => CqHolds(0)
=============================================================================
