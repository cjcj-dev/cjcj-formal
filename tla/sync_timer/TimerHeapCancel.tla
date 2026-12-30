-------------------------- MODULE TimerHeapCancel --------------------------
(***************************************************************************)
(* cjcj-runtime packages/rt_sched/timer_live.cj @ e319d3de, plus the       *)
(* pollIdle / wakeTimerPoller pair in rt_sched/netpoll_live.cj.            *)
(*                                                                         *)
(*   schedLiveTimerTryStop   StopClaim StopPublish                         *)
(*   timerResetAt            ResetClaim ResetInsert ResetPublish           *)
(*                           ResetAdjust ResetWake                         *)
(*   timerTriggerProc        TriggerStart TopAdjust TopMove TriggerCheck   *)
(*                           Callback Relock TriggerEnd TriggerRelease     *)
(*   timerHeapAdjust         AdjustPublish AdjustClear AdjustScan          *)
(*                           AdjustFinish                                  *)
(*   pollIdle                PollClaim PollCompute PollWake                *)
(*                                                                         *)
(* The source has NO per-node heap index: a slot is {node, when} and       *)
(* removal is lazy through the status word. The back-pointer property is   *)
(* therefore HeapSlotConsistent: a heaped node owns exactly one slot, the  *)
(* slot's when equals the node's DEADLINE, and status implies membership.  *)
(*                                                                         *)
(* Steps under the heap lock that no lock-free reader can observe are      *)
(* merged. MOVING is split out for the root node, where TryStop and Reset  *)
(* can see it. A CAS that retries on mismatch is one step. Sequential      *)
(* consistency is assumed. timerHeapDoAdd stands for both TimerNew and a   *)
(* reset of a REMOVED node. Freeing (TimerRelease), buffer growth and the  *)
(* poller's 100ms recovery cap are not modelled; ignoring the cap makes    *)
(* NoLostWakeup stricter than the source needs.                            *)
(***************************************************************************)
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS
  Nodes, Workers, Apis, Periodic, Forks, MaxTime, MaxOps,
  FireClaim,         \* fire only after CAS WAITING -> RUNNING
  ClearBeforeScan,   \* timerHeapAdjust clears ADJUST before scanning
  WakeOnEarlier,     \* reset/add call wakeTimerPoller
  ReadAdjustFirst,   \* timerWakeTime loads ADJUST before DDL0
  SiftOnInsert       \* timerHeapDoAdd runs timerSiftUp

VARIABLE s

Min(a, b) == IF a <= b THEN a ELSE b
D0(h) == IF Len(h) = 0 THEN 0 ELSE h[1][2]
Swap(h, i, j) == [h EXCEPT ![i] = h[j], ![j] = h[i]]
Parent(i) == ((i - 2) \div Forks) + 1

RECURSIVE SiftUp(_, _)
SiftUp(h, i) ==
  IF i = 1 THEN h
  ELSE IF h[i][2] >= h[Parent(i)][2] THEN h
  ELSE SiftUp(Swap(h, i, Parent(i)), Parent(i))

RECURSIVE SiftDown(_, _)
SiftDown(h, i) ==
  LET low == {j \in (Forks * (i - 1) + 2)..Min(Forks * i + 1, Len(h)) :
                h[j][2] < h[i][2]}
  IN IF low = {} THEN h
     ELSE LET b == CHOOSE j \in low : \A k \in low :
                     h[j][2] < h[k][2] \/ (h[j][2] = h[k][2] /\ j <= k)
          IN SiftDown(Swap(h, i, b), b)

RECURSIVE Heapify(_, _)
Heapify(h, p) == IF p = 0 THEN h ELSE Heapify(SiftDown(h, p), p - 1)

Pop(h) == IF Len(h) <= 1 THEN <<>>
          ELSE SiftDown(<<h[Len(h)]>> \o SubSeq(h, 2, Len(h) - 1), 1)

\* timerWakeTime
Combine(adj, top) == IF top = 0 \/ (adj # 0 /\ adj < top) THEN adj ELSE top
\* timerNeedsCompaction
Needs(x) == x.stopped # 0 /\ x.stopped > Len(x.heap) \div 4

Modified == {"MODIFIED_AHEAD", "MODIFIED_DELAYED"}

\* All nodes start REMOVED: each first arm goes through timerHeapDoAdd.
Init == s =
  [ now |-> 0, lock |-> 0, heap |-> <<>>, ddl0 |-> 0, adj |-> 0, stopped |-> 0,
    st |-> [n \in Nodes |-> "REMOVED"],
    dl |-> [n \in Nodes |-> 0], nd |-> [n \in Nodes |-> 0],
    armed |-> [n \in Nodes |-> FALSE], tgt |-> [n \in Nodes |-> 0],
    bad |-> "none",
    wpc |-> [w \in Workers |-> "idle"], wnow |-> [w \in Workers |-> 0],
    wforce |-> [w \in Workers |-> FALSE], wn |-> [w \in Workers |-> 0],
    wret |-> "none", wm |-> 0, wi |-> 0, wk |-> <<>>,
    apc |-> [a \in Apis |-> "idle"], an |-> [a \in Apis |-> 0],
    ad |-> [a \in Apis |-> 0], aold |-> [a \in Apis |-> "none"],
    ops |-> MaxOps,
    ppc |-> "idle", pval |-> 0, until |-> 0, brk |-> FALSE ]

Tick == /\ s.now < MaxTime
        /\ s' = [s EXCEPT !.now = @ + 1]

----------------------------------------------------------------------------
\* Stop

ApiDone(x, a) == [x EXCEPT !.apc[a] = "idle", !.an[a] = 0, !.ad[a] = 0,
                           !.aold[a] = "none"]

StopClaim(a, n) ==
  /\ s.apc[a] = "idle" /\ s.ops > 0
  /\ s.st[n] \in {"WAITING"} \cup Modified
  /\ s' = [s EXCEPT !.ops = @ - 1, !.st[n] = "MODIFYING", !.armed[n] = FALSE,
                    !.apc[a] = "stop", !.an[a] = n]

StopPublish(a) ==
  /\ s.apc[a] = "stop"
  /\ s' = ApiDone([s EXCEPT !.stopped = @ + 1, !.st[s.an[a]] = "STOPPED"], a)

----------------------------------------------------------------------------
\* Reset. A failed stop or reset (RUNNING, MOVING, ...) changes nothing.

ResetClaim(a, n, d) ==
  /\ s.apc[a] = "idle" /\ s.ops > 0
  /\ s.st[n] \in {"WAITING", "STOPPED", "REMOVED"} \cup Modified
  /\ s' = [s EXCEPT !.ops = @ - 1, !.st[n] = "MODIFYING", !.armed[n] = FALSE,
             !.apc[a] = IF s.st[n] = "REMOVED" THEN "insert" ELSE "publish",
             !.an[a] = n, !.ad[a] = d, !.aold[a] = s.st[n]]

ResetInsert(a) ==
  /\ s.apc[a] = "insert" /\ s.lock = 0
  /\ LET n == s.an[a]
         d == s.ad[a]
         h0 == Append(s.heap, <<n, d>>)
         h == IF SiftOnInsert THEN SiftUp(h0, Len(h0)) ELSE h0
         x == [s EXCEPT !.dl[n] = d, !.heap = h, !.ddl0 = D0(h),
                 !.adj = IF Len(s.heap) = 0 THEN 0 ELSE @,
                 !.st[n] = "WAITING", !.armed[n] = TRUE, !.tgt[n] = d]
     IN s' = IF h[1][1] = n THEN [x EXCEPT !.apc[a] = "wake"] ELSE ApiDone(x, a)

ResetPublish(a) ==
  /\ s.apc[a] = "publish"
  /\ LET n == s.an[a]
         d == s.ad[a]
         ahead == d < s.dl[n]
         x == [s EXCEPT !.stopped = IF s.aold[a] = "STOPPED" THEN @ - 1 ELSE @,
                 !.nd[n] = d, !.armed[n] = TRUE, !.tgt[n] = d,
                 !.st[n] = IF ahead THEN "MODIFIED_AHEAD" ELSE "MODIFIED_DELAYED"]
     IN s' = IF ahead THEN [x EXCEPT !.apc[a] = "adjust"] ELSE ApiDone(x, a)

ResetAdjust(a) ==
  /\ s.apc[a] = "adjust"
  /\ s' = IF s.adj # 0 /\ s.adj <= s.ad[a] THEN ApiDone(s, a)
          ELSE [s EXCEPT !.adj = s.ad[a], !.apc[a] = "wake"]

\* wakeTimerPoller: break the poll if it is claimed and would oversleep.
ResetWake(a) ==
  /\ s.apc[a] = "wake"
  /\ s' = ApiDone([s EXCEPT !.brk = @ \/ (/\ WakeOnEarlier /\ s.ppc # "idle"
                                         /\ (s.until = 0 \/ s.ad[a] < s.until))], a)

----------------------------------------------------------------------------
\* timerTriggerProc

BeginAdjust(x, w, ret) ==
  [x EXCEPT !.wret = ret, !.wi = 1,
            !.wpc[w] = IF ClearBeforeScan THEN "adjpub" ELSE "adjscan"]

TriggerStart(w) ==
  /\ s.wpc[w] = "idle" /\ s.lock = 0
  /\ LET wake == Combine(s.adj, s.ddl0)
         x == [s EXCEPT !.lock = w, !.wnow[w] = s.now, !.wforce[w] = Needs(s)]
     IN /\ wake # 0 /\ (wake <= s.now \/ Needs(s))
        /\ s' = IF s.adj # 0 /\ s.adj <= s.now THEN BeginAdjust(x, w, "top")
                ELSE [x EXCEPT !.wpc[w] = "top"]

\* Publish the conservative minimum in DDL0 before dropping the hint.
AdjustPublish(w) ==
  /\ s.wpc[w] = "adjpub"
  /\ s' = IF s.adj = 0 THEN [s EXCEPT !.wpc[w] = "adjscan"]
          ELSE [s EXCEPT !.ddl0 = IF @ = 0 THEN s.adj ELSE Min(@, s.adj),
                         !.wm = s.adj, !.wpc[w] = "adjclear"]

AdjustClear(w) ==
  /\ s.wpc[w] = "adjclear"
  /\ s' = IF s.adj = s.wm
          THEN [s EXCEPT !.adj = 0, !.wm = 0, !.wpc[w] = "adjscan"]
          ELSE [s EXCEPT !.wm = 0, !.wpc[w] = "adjpub"]

AdjustScan(w) ==
  /\ s.wpc[w] = "adjscan" /\ s.wi <= Len(s.heap)
  /\ LET n == s.heap[s.wi][1]
     IN s' = IF s.st[n] = "STOPPED"
             THEN [s EXCEPT !.wi = @ + 1, !.st[n] = "REMOVED", !.stopped = @ - 1]
             ELSE IF s.st[n] \in Modified
             THEN [s EXCEPT !.wi = @ + 1, !.st[n] = "WAITING", !.dl[n] = s.nd[n],
                            !.wk = Append(@, <<n, s.nd[n]>>)]
             ELSE [s EXCEPT !.wi = @ + 1, !.wk = Append(@, s.heap[s.wi])]

AdjustFinish(w) ==
  /\ s.wpc[w] = "adjscan" /\ s.wi > Len(s.heap)
  /\ LET h == Heapify(s.wk, (Len(s.wk) + Forks - 2) \div Forks)
     IN s' = [s EXCEPT !.heap = h, !.ddl0 = D0(h),
                !.adj = IF Len(h) = 0 \/ ~ClearBeforeScan THEN 0 ELSE @,
                !.wk = <<>>, !.wi = 0, !.wpc[w] = s.wret, !.wret = "none"]

TopAdjust(w) ==
  /\ s.wpc[w] = "top"
  /\ IF Len(s.heap) = 0 THEN s' = [s EXCEPT !.wpc[w] = "end"]
     ELSE LET n == s.heap[1][1]
              h == Pop(s.heap)
          IN s' = IF s.st[n] = "STOPPED"
                  THEN [s EXCEPT !.heap = h, !.ddl0 = D0(h), !.st[n] = "REMOVED",
                          !.stopped = @ - 1, !.adj = IF Len(h) = 0 THEN 0 ELSE @]
                  ELSE IF s.st[n] \in Modified
                  THEN [s EXCEPT !.st[n] = "MOVING", !.wpc[w] = "move"]
                  ELSE [s EXCEPT !.wpc[w] = "check"]

TopMove(w) ==
  /\ s.wpc[w] = "move" /\ Len(s.heap) > 0
  /\ LET n == s.heap[1][1]
         h == SiftDown([s.heap EXCEPT ![1] = <<n, s.nd[n]>>], 1)
     IN s' = [s EXCEPT !.dl[n] = s.nd[n], !.heap = h, !.ddl0 = D0(h),
                       !.st[n] = "WAITING", !.wpc[w] = "top"]

Verdict(w, n) == IF s.bad # "none" THEN s.bad
                 ELSE IF ~s.armed[n] THEN "stale"
                 ELSE IF s.tgt[n] > s.wnow[w] THEN "early" ELSE "none"

TriggerCheck(w) ==
  /\ s.wpc[w] = "check" /\ Len(s.heap) > 0
  /\ LET n == s.heap[1][1]
         next == s.dl[n] + 1
         h == IF n \in Periodic
              THEN SiftDown([s.heap EXCEPT ![1] = <<n, next>>], 1)
              ELSE Pop(s.heap)
     IN s' = IF s.dl[n] > s.wnow[w] THEN [s EXCEPT !.wpc[w] = "end"]
             ELSE IF s.st[n] = "WAITING" \/ (~FireClaim /\ s.st[n] # "RUNNING")
             THEN [s EXCEPT !.st[n] = "RUNNING", !.bad = Verdict(w, n),
                     !.heap = h, !.ddl0 = D0(h),
                     !.adj = IF Len(h) = 0 THEN 0 ELSE @,
                     !.dl[n] = IF n \in Periodic THEN next ELSE @,
                     !.tgt[n] = IF n \in Periodic THEN next ELSE @,
                     !.armed[n] = @ /\ n \in Periodic,
                     !.lock = 0, !.wn[w] = n, !.wpc[w] = "callback"]
             ELSE IF s.st[n] \in {"STOPPED"} \cup Modified
             THEN [s EXCEPT !.wpc[w] = "top"]
             ELSE [s EXCEPT !.wpc[w] = "end"]

\* Runs with the heap unlocked. A periodic node is released by CAS here,
\* a one-shot only after the lock has been retaken.
Callback(w) ==
  /\ s.wpc[w] = "callback"
  /\ LET n == s.wn[w]
     IN s' = [s EXCEPT !.wpc[w] = "relock",
                !.st[n] = IF n \in Periodic THEN "WAITING" ELSE @]

Relock(w) ==
  /\ s.wpc[w] = "relock" /\ s.lock = 0
  /\ LET n == s.wn[w]
     IN s' = [s EXCEPT !.lock = w, !.wn[w] = 0, !.wpc[w] = "top",
                !.st[n] = IF n \in Periodic THEN @ ELSE "REMOVED"]

TriggerEnd(w) ==
  /\ s.wpc[w] = "end"
  /\ s' = IF s.wforce[w] /\ Needs(s) THEN BeginAdjust(s, w, "release")
          ELSE [s EXCEPT !.wpc[w] = "release"]

TriggerRelease(w) ==
  /\ s.wpc[w] = "release"
  /\ s' = [s EXCEPT !.lock = 0, !.wpc[w] = "idle", !.wnow[w] = 0,
                    !.wforce[w] = FALSE]

----------------------------------------------------------------------------
\* pollIdle

\* Claims NP_BLOCKING and does timerWakeTime's first load. An empty heap has
\* its TIMER_MASK bit clear and is skipped.
PollClaim ==
  /\ s.ppc = "idle"
  /\ s' = [s EXCEPT !.ppc = IF Len(s.heap) = 0 THEN "empty" ELSE "claimed",
             !.pval = IF Len(s.heap) = 0 THEN 0
                      ELSE IF ReadAdjustFirst THEN s.adj ELSE s.ddl0]

\* Second load, then NP_POLL_UNTIL is published and the poll blocks.
PollCompute ==
  /\ s.ppc \in {"claimed", "empty"}
  /\ LET u == IF s.ppc = "empty" THEN 0
              ELSE IF ReadAdjustFirst THEN Combine(s.pval, s.ddl0)
              ELSE Combine(s.adj, s.pval)
     IN s' = [s EXCEPT !.pval = 0, !.until = u, !.ppc = "blocked"]

PollWake ==
  /\ s.ppc = "blocked"
  /\ s.brk \/ (s.until # 0 /\ s.until <= s.now)
  /\ s' = [s EXCEPT !.ppc = "idle", !.until = 0, !.brk = FALSE]

----------------------------------------------------------------------------
Next ==
  \/ Tick \/ PollClaim \/ PollCompute \/ PollWake
  \/ \E a \in Apis :
       \/ StopPublish(a) \/ ResetInsert(a) \/ ResetPublish(a)
       \/ ResetAdjust(a) \/ ResetWake(a)
       \/ \E n \in Nodes : StopClaim(a, n)
       \/ \E n \in Nodes, d \in 1..MaxTime : ResetClaim(a, n, d)
  \/ \E w \in Workers :
       \/ TriggerStart(w) \/ AdjustPublish(w) \/ AdjustClear(w) \/ AdjustScan(w)
       \/ AdjustFinish(w) \/ TopAdjust(w) \/ TopMove(w) \/ TriggerCheck(w)
       \/ Callback(w) \/ Relock(w) \/ TriggerEnd(w) \/ TriggerRelease(w)

Spec == Init /\ [][Next]_s

----------------------------------------------------------------------------
\* "stale": fired with no live arm (cancelled, superseded, or a second time).
CancelledNeverFires == s.bad # "stale"
NeverFiresEarly == s.bad # "early"

Scanning == s.wi # 0
Slots(n) == {i \in 1..Len(s.heap) : s.heap[i][1] = n}
HeapSlotConsistent ==
  \A n \in Nodes :
    /\ Cardinality(Slots(n)) <= 1
    /\ ~Scanning => \A i \in Slots(n) : s.heap[i][2] = s.dl[n]
    /\ s.st[n] \in {"WAITING", "STOPPED", "MOVING"} \cup Modified => Slots(n) # {}
    /\ (~Scanning /\ s.st[n] = "REMOVED") => Slots(n) = {}
    /\ (s.st[n] = "RUNNING" /\ n \notin Periodic) => Slots(n) = {}

HeapOrdered ==
  /\ \A i \in 2..Len(s.heap) : s.heap[i][2] >= s.heap[Parent(i)][2]
  /\ s.lock = 0 => s.ddl0 = D0(s.heap)

\* A reset that claimed a STOPPED node decrements only when it publishes.
StoppedCountExact ==
  s.stopped = Cardinality({n \in Nodes : s.st[n] = "STOPPED"})
            + Cardinality({a \in Apis : s.aold[a] = "STOPPED" /\ s.apc[a] = "publish"})

\* A resetter that has not yet reached wakeTimerPoller still owes the wake.
Owed(n) == \E a \in Apis : /\ s.apc[a] \in {"adjust", "wake"}
                           /\ s.ad[a] <= s.tgt[n]
Heaped(n) == s.armed[n] /\ s.st[n] \in {"WAITING", "MOVING"} \cup Modified

\* The published wake time never lies beyond a live deadline.
WakeTimeCovers ==
  \A n \in Nodes : Heaped(n) /\ ~Owed(n) =>
    LET wake == Combine(s.adj, s.ddl0) IN wake # 0 /\ wake <= s.tgt[n]

\* A blocked poller never sleeps past a live deadline.
NoLostWakeup ==
  s.ppc = "blocked" /\ ~s.brk =>
    \A n \in Nodes : Heaped(n) /\ ~Owed(n) =>
      s.until # 0 /\ s.until <= s.tgt[n]
=============================================================================
