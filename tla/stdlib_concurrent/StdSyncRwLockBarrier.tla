---- MODULE StdSyncRwLockBarrier ----
(***************************************************************************)
(* std.sync ReadWriteLock and Barrier.                                     *)
(*                                                                         *)
(* read_write_lock.cj delegates to ReadWriteLockImpl in                    *)
(* reentrant_read_write_mutex.cj. barrier.cj delegates to SyncCounter in   *)
(* sync_counter.cj. Both park threads on SyncList in sync_list.cj.         *)
(*                                                                         *)
(* Init picks mode "rw" (fair or unfair, three threads, any mix of roles)  *)
(* or mode "bar" (three parties). Roles: R read, W write, D write then     *)
(* downgrade to read, U read then attempt an upgrade, B barrier party.     *)
(*                                                                         *)
(* sh and wc are the two halves of the state word, ww is waitingWriters.   *)
(* lst, hw and mu are a SyncList's waiters, hasWaiters flag and mutex:     *)
(* list 0 readers, 1 writers, 2 barrier. ns queues a thread's pending      *)
(* notifications; "oneWR" is notifyOne on writers, else notifyAll readers. *)
(* rd and wr are ghost holds, arr and psd ghost barrier arrivals/passes.   *)
(*                                                                         *)
(* Barrier is NOT cyclic in the source: SyncCounter never resets and has   *)
(* no generation field. The only generation transition is count > 0 to     *)
(* count = 0, so the shipped cfg uses Rounds = 1. Rounds = 2 reuses the    *)
(* spent counter and violates BarrierNoPhaseLeak.                          *)
(*                                                                         *)
(* Abstractions: a CAS that fails only because sh changed counts as a      *)
(* success; readUnlock's CAS loop is one step; timeouts and reentrant      *)
(* counts above one are not modelled.                                      *)
(***************************************************************************)
EXTENDS Integers, Sequences, FiniteSets
CONSTANTS
  Rounds,              \* Barrier.wait calls per party
  RecheckUnderLock,    \* waitIf re-evaluates pred after hasWaiters.store(true)
  FairNotifiesWriter,  \* fair writeUnlock also notifies one writer
  LastReaderNotifies,  \* the last readUnlock notifies one writer
  LastArrivalNotifies, \* the dec() that reaches zero calls notifyAll
  ReaderCas,           \* readLock takes its share with compareAndSwap
  UpgradeRejected      \* writeLock throws while the caller holds a read lock
VARIABLES s
vars == <<s>>

T == 0..2
Lists == 0..2
RoleOf == <<"R", "W", "D", "U">>
All(v) == [t \in T |-> v]

Blank(m, f, r, p, n) ==
  [mode |-> m, fair |-> f, role |-> r, pc |-> p, bc |-> n, kind |-> All(""), ns |-> All(<<>>),
   sh |-> 0, wc |-> 0, ww |-> 0, rd |-> All(0), wr |-> All(0),
   lst |-> [q \in Lists |-> <<>>], hw |-> [q \in Lists |-> FALSE], mu |-> [q \in Lists |-> 0],
   arr |-> All(0), psd |-> All(0)]
Init ==
  \/ \E f \in BOOLEAN, x \in [T -> 1..4] :
       /\ x[0] <= x[1] /\ x[1] <= x[2]
       /\ s = Blank("rw", f, [t \in T |-> RoleOf[x[t]]],
                    [t \in T |-> IF RoleOf[x[t]] \in {"R", "U"} THEN "rl" ELSE "wl"], 0)
  \/ s = Blank("bar", FALSE, All("B"), All("dec"), 3)

(* ---- SyncList.waitIf ---- *)
ListOf(k) == IF k \in {"Rwc", "Rww"} THEN 0 ELSE IF k = "Bbc" THEN 2 ELSE 1
Resume(k) ==
  CASE k \in {"Rwc", "Rww"} -> "rl" [] k = "Wwc" -> "wl" [] k = "Wsc" -> "wd" [] OTHER -> "bp"
Pred(k) ==
  CASE k \in {"Rwc", "Wwc"} -> s.wc > 0 [] k = "Rww" -> s.ww > 0
    [] k = "Wsc" -> s.sh > 0 [] OTHER -> s.bc > 0
Wait(st, t, k) == [st EXCEPT !.kind[t] = k, !.pc[t] = "wp"]
Back(t) == [s EXCEPT !.pc[t] = Resume(s.kind[t]), !.kind[t] = ""]

WaitIf(t) ==
  LET k == s.kind[t]
      q == ListOf(k)
  IN \/ /\ s.pc[t] = "wp"
        /\ s' = IF Pred(k) THEN [s EXCEPT !.pc[t] = "wm"] ELSE Back(t)
     \/ /\ s.pc[t] = "wm" /\ s.mu[q] = 0
        /\ s' = [s EXCEPT !.pc[t] = "wq", !.mu[q] = t + 1, !.hw[q] = TRUE]
     \/ /\ s.pc[t] = "wq"
        /\ s' = IF RecheckUnderLock /\ ~Pred(k)
                THEN [Back(t) EXCEPT !.mu[q] = 0, !.hw[q] = (s.lst[q] # <<>>)]
                ELSE [s EXCEPT !.pc[t] = "pk", !.mu[q] = 0, !.lst[q] = <<t>> \o @]

(* ---- SyncList.notifyOne / notifyAll ---- *)
NotifyList(op) == CASE op = "allR" -> 0 [] op = "allB" -> 2 [] OTHER -> 1
\* Start the queued notifications, or continue past the release.
NotifyOrGo(st, t, q) ==
  IF q # <<>> THEN [st EXCEPT !.ns[t] = q, !.pc[t] = "n1"]
  ELSE IF st.mode = "bar" THEN Wait([st EXCEPT !.ns[t] = <<>>], t, "Bbc")
  ELSE [st EXCEPT !.ns[t] = <<>>, !.pc[t] = IF st.rd[t] = 1 THEN "ru" ELSE "dn"]
FinishNotify(st, t, notified) ==
  NotifyOrGo(st, t, IF Head(st.ns[t]) = "oneWR" /\ ~notified THEN <<"allR">> ELSE Tail(st.ns[t]))

Notify(t) ==
  \/ /\ s.pc[t] = "n1"  \* if (!hasWaiters.load()) return false
     /\ s' = IF s.hw[NotifyList(Head(s.ns[t]))] THEN [s EXCEPT !.pc[t] = "n2"]
             ELSE FinishNotify(s, t, FALSE)
  \/ /\ s.pc[t] = "n2"  \* synchronized(m): unlink waiters and latch NotifyOnce
     /\ LET op == Head(s.ns[t])
            q == NotifyList(op)
            n == IF op \in {"allR", "allB"} THEN Len(s.lst[q])
                 ELSE IF s.lst[q] = <<>> THEN 0 ELSE 1
            woken == {s.lst[q][j] : j \in 1..n}
            rest == SubSeq(s.lst[q], n + 1, Len(s.lst[q]))
        IN /\ s.mu[q] = 0
           /\ s' = FinishNotify(
                [s EXCEPT !.pc = [u \in T |-> IF u \in woken THEN Resume(s.kind[u]) ELSE @[u]],
                          !.kind = [u \in T |-> IF u \in woken THEN "" ELSE @[u]],
                          !.lst[q] = rest, !.hw[q] = (rest # <<>>)], t, n > 0)

(* ---- ReadWriteLockImpl ---- *)
Read(t) ==
  \/ /\ s.pc[t] = "rl"
     /\ s' = IF s.wc > 0 THEN Wait(s, t, "Rwc")
             ELSE IF s.fair /\ s.ww > 0 THEN Wait(s, t, "Rww")
             ELSE [s EXCEPT !.pc[t] = "rc"]
  \/ /\ s.pc[t] = "rc"
     /\ s' = IF s.wc = 0 \/ ~ReaderCas THEN [s EXCEPT !.pc[t] = "rh", !.sh = @ + 1, !.rd[t] = 1]
             ELSE [s EXCEPT !.pc[t] = "rl"]
  \/ /\ s.pc[t] = "rh"
     /\ s' = [s EXCEPT !.pc[t] = IF s.role[t] = "U" /\ ~UpgradeRejected THEN "wl" ELSE "ru"]
  \/ /\ s.pc[t] = "ru"
     /\ s' = NotifyOrGo([s EXCEPT !.sh = @ - 1, !.rd[t] = 0], t,
               IF s.sh = 1 /\ s.wc = 0 /\ LastReaderNotifies THEN <<"oneW">> ELSE <<>>)

Write(t) ==
  \/ /\ s.pc[t] = "wl"
     /\ s' = IF s.wc > 0 THEN Wait(s, t, "Wwc")
             ELSE IF s.sh > 0 THEN Wait([s EXCEPT !.ww = @ + 1], t, "Wsc")
             ELSE [s EXCEPT !.pc[t] = "wx"]
  \/ /\ s.pc[t] = "wx"
     /\ s' = IF s.sh = 0 /\ s.wc = 0 THEN [s EXCEPT !.pc[t] = "wh", !.wc = 1, !.wr[t] = 1]
             ELSE [s EXCEPT !.pc[t] = "wl"]
  \/ s.pc[t] = "wd" /\ s' = [s EXCEPT !.pc[t] = "wl", !.ww = @ - 1]
  \/ /\ s.pc[t] = "wh"
     /\ s' = IF s.role[t] = "D" THEN [s EXCEPT !.pc[t] = "wu", !.sh = @ + 1, !.rd[t] = 1]
             ELSE [s EXCEPT !.pc[t] = "wu"]
  \/ /\ s.pc[t] = "wu"
     /\ s' = NotifyOrGo([s EXCEPT !.wc = 0, !.wr[t] = 0], t,
               IF s.sh > 0 THEN <<"allR">>
               ELSE IF ~s.fair THEN <<"oneWR">>
               ELSE IF FairNotifiesWriter THEN <<"allR", "oneW">> ELSE <<"allR">>)

(* ---- Barrier.wait: SyncCounter.dec, then waitUntilZero ---- *)
Barrier(t) ==
  \/ /\ s.pc[t] = "dec"
     /\ s' = NotifyOrGo([s EXCEPT !.arr[t] = @ + 1, !.bc = IF @ > 0 THEN @ - 1 ELSE 0], t,
               IF s.bc = 1 /\ LastArrivalNotifies THEN <<"allB">> ELSE <<>>)
  \/ /\ s.pc[t] = "bp"
     /\ s' = [s EXCEPT !.psd[t] = @ + 1, !.pc[t] = IF s.psd[t] + 1 < Rounds THEN "dec" ELSE "dn"]

Finished == \A t \in T : s.pc[t] = "dn"
Next == (\E t \in T : Read(t) \/ Write(t) \/ Barrier(t) \/ WaitIf(t) \/ Notify(t))
        \/ (Finished /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars

(* ---- safety ---- *)
MutualExclusion ==
  \A t, u \in T : (t # u /\ s.wr[t] = 1) => (s.wr[u] = 0 /\ s.rd[u] = 0)
StateWordConsistent ==
  s.sh = Cardinality({t \in T : s.rd[t] = 1}) /\ s.wc = Cardinality({t \in T : s.wr[t] = 1})
\* No state where someone is parked and nobody is left to wake them.
NoLostWakeup == (\E t \in T : s.pc[t] = "pk") => (\E t \in T : s.pc[t] \notin {"pk", "dn"})
SyncListCoherent == \A q \in Lists : s.lst[q] # <<>> => s.hw[q]
\* Passing wait number n requires every party to have arrived at wait number n.
BarrierNoPhaseLeak == \A t, u \in T : s.psd[t] <= s.arr[u]
====
