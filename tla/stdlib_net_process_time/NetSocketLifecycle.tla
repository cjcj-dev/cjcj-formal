------------------------- MODULE NetSocketLifecycle -------------------------
(***************************************************************************)
(* SocketHolder<NS>: stdlib/libs/std/net/socket_holder.cj, with the packed  *)
(* word of socket_state.cj (use counter, state code, reader/writer bits).   *)
(* TCP, TCP server (accept = read session), UDP and Unix sockets all go     *)
(* through this holder via SocketCommon (socket_impl_common.cj).            *)
(*                                                                          *)
(* Each load+compareAndSwap retry loop is one atomic step: the decision     *)
(* depends only on the loaded value, and a failed CAS changes nothing.      *)
(* The non-atomic gaps kept separate are state_ reads/writes, native        *)
(* create/shutdown/dispose, fetchSub -> store(Terminal) -> dispose.         *)
(* An "io" step may end at any time: data, timeout or cancellation.         *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS Readers, Writers, Closers, MaxOps,
          CloserHoldsRef,       \* tryClose useCounter++ (:448); FALSE = control
          ExclusiveFlags,       \* startReading/Writing bit test; FALSE = control
          RecheckAfterPublish   \* FALSE = production; TRUE = proposed fix

VARIABLES cnt, st, rd, wr, cell, lock, native, disposes, pc, ops, bad
vars == <<cnt, st, rd, wr, cell, lock, native, disposes, pc, ops, bad>>

Users == Readers \cup Writers
Procs == Users \cup Closers
Closing == st \in {"closing", "disposed"}   \* disposedOrShuttingDown

Init == /\ cnt = 0 /\ st = "new" /\ rd = FALSE /\ wr = FALSE
        /\ cell = "NotCreated" /\ lock = "free" /\ native = "none"
        /\ disposes = 0 /\ bad = "ok"
        /\ pc = [p \in Procs |-> "idle"] /\ ops = [u \in Users |-> 0]

Go(p, l) == pc' = [pc EXCEPT ![p] = l]
AfterOp(u) == IF ops[u] < MaxOps THEN "idle" ELSE "done"
After(p) == IF p \in Closers THEN "done" ELSE AfterOp(p)

\* startReading :237 / startWriting :306
Enter(u) ==
  /\ pc[u] = "idle"
  /\ ops' = [ops EXCEPT ![u] = @ + 1]
  /\ LET next == IF ops[u] + 1 < MaxOps THEN "idle" ELSE "done"
         busy == ExclusiveFlags /\ (IF u \in Readers THEN rd ELSE wr)
     IN IF Closing \/ busy
        THEN Go(u, next) /\ UNCHANGED <<cnt, rd, wr>>
        ELSE /\ cnt' = cnt + 1
             /\ rd' = (rd \/ u \in Readers)
             /\ wr' = (wr \/ u \in Writers)
             /\ Go(u, "check")
  /\ UNCHANGED <<st, cell, lock, native, disposes, bad>>

\* fast path :259/:328 and ensureSocket :356
Check(u) == /\ pc[u] = "check"
            /\ Go(u, CASE cell = "Ready" -> "io"
                       [] cell = "Disposed" -> "leave"
                       [] OTHER -> "lock")
            /\ UNCHANGED <<cnt, st, rd, wr, cell, lock, native, disposes, ops, bad>>

\* tryCreate :370, double check under socketCreationLock
Lock(u) == /\ pc[u] = "lock" /\ lock = "free"
           /\ IF cell = "NotCreated"
              THEN lock' = u /\ Go(u, "create")
              ELSE UNCHANGED lock /\ Go(u, IF cell = "Ready" THEN "io" ELSE "leave")
           /\ UNCHANGED <<cnt, st, rd, wr, cell, native, disposes, ops, bad>>

Create(u) == /\ pc[u] = "create"
             /\ \/ native' = "open" /\ Go(u, "recheck") /\ UNCHANGED lock
                \/ UNCHANGED native /\ Go(u, "leave") /\ lock' = "free"  \* throws
             /\ UNCHANGED <<cnt, st, rd, wr, cell, disposes, ops, bad>>

\* :378 state.disposedOrShuttingDown
Recheck(u) == /\ pc[u] = "recheck"
              /\ IF Closing
                 THEN /\ cell' = "Disposed" /\ native' = "closed"
                      /\ disposes' = disposes + 1 /\ lock' = "free" /\ Go(u, "leave")
                 ELSE Go(u, "publish") /\ UNCHANGED <<cell, native, disposes, lock>>
              /\ UNCHANGED <<cnt, st, rd, wr, ops, bad>>

Publish(u) == /\ pc[u] = "publish" /\ cell' = "Ready" /\ Go(u, "mark")   \* :385
              /\ UNCHANGED <<cnt, st, rd, wr, lock, native, disposes, ops, bad>>

\* markCreated :92 (no effect once closing), then unlock
Mark(u) == /\ pc[u] = "mark"
           /\ st' = IF st = "new" THEN "prepared" ELSE st
           /\ native' = IF RecheckAfterPublish /\ Closing THEN "shut" ELSE native
           /\ lock' = "free" /\ Go(u, "io")
           /\ UNCHANGED <<cnt, rd, wr, cell, disposes, ops, bad>>

IO(u) == /\ pc[u] = "io" /\ Go(u, "leave")
         /\ bad' = IF native = "closed" THEN "use_after_dispose" ELSE bad
         /\ UNCHANGED <<cnt, st, rd, wr, cell, lock, native, disposes, ops>>

\* leaveWithDelta :416
Leave(p) == /\ pc[p] = "leave"
            /\ IF p \in Closers /\ ~CloserHoldsRef
               THEN Go(p, "done") /\ UNCHANGED <<cnt, rd, wr>>
               ELSE /\ cnt' = cnt - 1
                    /\ rd' = (rd /\ p \notin Readers)
                    /\ wr' = (wr /\ p \notin Writers)
                    /\ Go(p, IF Closing /\ cnt = 1 THEN "term" ELSE After(p))
            /\ UNCHANGED <<st, cell, lock, native, disposes, ops, bad>>

Term(p) == /\ pc[p] = "term" /\ Go(p, "dispose")               \* :420
           /\ cnt' = 0 /\ st' = "disposed" /\ rd' = FALSE /\ wr' = FALSE
           /\ UNCHANGED <<cell, lock, native, disposes, ops, bad>>

Dispose(p) == /\ pc[p] = "dispose" /\ Go(p, After(p))          \* :482, :491
              /\ cell' = "Disposed"
              /\ IF cell = "Ready"
                 THEN native' = "closed" /\ disposes' = disposes + 1
                 ELSE UNCHANGED <<native, disposes>>
              /\ UNCHANGED <<cnt, st, rd, wr, lock, ops, bad>>

\* tryClose :426
Close(c) == /\ pc[c] = "idle"
            /\ IF Closing THEN Go(c, "done") /\ UNCHANGED <<cnt, st, rd, wr>>
               ELSE IF cnt = 0
               THEN Go(c, "dispose") /\ st' = "disposed" /\ rd' = FALSE
                    /\ wr' = FALSE /\ UNCHANGED cnt
               ELSE /\ st' = "closing" /\ Go(c, "readcell")
                    /\ cnt' = IF CloserHoldsRef THEN cnt + 1 ELSE cnt
                    /\ UNCHANGED <<rd, wr>>
            /\ UNCHANGED <<cell, lock, native, disposes, ops, bad>>

\* doShutdown :463
ReadCell(c) == /\ pc[c] = "readcell"
               /\ Go(c, IF cell = "Ready" THEN "shutdown" ELSE "leave")
               /\ UNCHANGED <<cnt, st, rd, wr, cell, lock, native, disposes, ops, bad>>

Shutdown(c) == /\ pc[c] = "shutdown" /\ Go(c, "leave")
               /\ native' = IF native = "open" THEN "shut" ELSE native
               /\ bad' = IF native = "closed" THEN "shutdown_after_dispose" ELSE bad
               /\ UNCHANGED <<cnt, st, rd, wr, cell, lock, disposes, ops>>

AllDone == \A p \in Procs : pc[p] = "done"
Terminated == AllDone /\ UNCHANGED vars

Next == \/ \E u \in Users : Enter(u) \/ Check(u) \/ Lock(u) \/ Create(u) \/ Recheck(u)
                            \/ Publish(u) \/ Mark(u) \/ IO(u)
        \/ \E c \in Closers : Close(c) \/ ReadCell(c) \/ Shutdown(c)
        \/ \E p \in Procs : Leave(p) \/ Term(p) \/ Dispose(p)
        \/ Terminated

Spec == Init /\ [][Next]_vars /\ WF_vars(Next)

InSession(p) == pc[p] \in {"check", "lock", "create", "recheck", "publish", "mark", "io", "leave"}

TypeOK == /\ cnt \in 0..Cardinality(Procs) /\ st \in {"new", "prepared", "closing", "disposed"}
          /\ native \in {"none", "open", "shut", "closed"}
          /\ cell \in {"NotCreated", "Ready", "Disposed"}
NoUseAfterDispose == /\ bad = "ok"
                     /\ \A u \in Users : pc[u] = "io" => native \in {"open", "shut"}
SingleDispose == disposes <= 1
OneReaderOneWriter == /\ Cardinality({u \in Readers : InSession(u)}) <= 1
                      /\ Cardinality({u \in Writers : InSession(u)}) <= 1
NoLeak == AllDone => /\ st = "disposed" /\ cnt = 0
                     /\ native \in {"none", "closed"} /\ cell = "Disposed"
CloseTerminates == <>AllDone

\* [FIND] NET-1: violated with RecheckAfterPublish = FALSE. Every close() has
\* returned, yet a session still runs on a socket that was never shut down,
\* and no creator is left at markCreated that could still shut it down.
CloseCancelsSessions ==
  ~ /\ st = "closing" /\ native = "open"
    /\ \A c \in Closers : pc[c] = "done"
    /\ \E u \in Users : pc[u] = "io"
    /\ \A u \in Users : pc[u] # "mark"
=============================================================================
