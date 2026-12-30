------------------------ MODULE HttpCoroutinePool -------------------------
(***************************************************************************)
(* CoroutinePool / Worker / ClosableBlockingQueue of cangjie-stdx (HEAD    *)
(* 47d317e6), src/stdx/net/http/coroutine_pool.cj + collection_extend.cj.  *)
(*                                                                         *)
(* Each task has its own submitter. RejectPolicy.Block is modelled: it is  *)
(* the policy that reaches the blocking enqueue (a full queue seen by      *)
(* workerIsFree() reaches it under every policy).                          *)
(*                                                                         *)
(* All flags TRUE is the fixed protocol checked by the .cfg.               *)
(*   EnqueueRechecksClose  a submitter blocked in queue.add re-checks      *)
(*                         close; HEAD adds to the closed, already drained *)
(*                         queue and reports success      [FIND POOL-1]    *)
(*   ClaimChecksClose      runTask re-checks isClosed after publishing     *)
(*                         runningTask; HEAD runs a dequeued task that the *)
(*                         concurrent close() never saw   [FIND POOL-2]    *)
(*   CatchTaskError        a throwing task does not kill its worker; at    *)
(*                         HEAD the coroutine dies and keeps its           *)
(*                         workerCount slot               [FIND POOL-3]    *)
(* The remaining flags hold at HEAD; FALSE is a negative control.          *)
(*   CapacityLocked      capacity check and creation share workersMutex    *)
(*   ExitRecheck         an idle worker re-polls the queue under           *)
(*                       workersMutex before it exits                      *)
(*   CloseDrains         close() cancels the queued tasks                  *)
(*   NodeClearedOnClose  close() clears selfNode, so workerCount is not    *)
(*                       decremented twice                                 *)
(***************************************************************************)
EXTENDS Integers, FiniteSets

CONSTANTS MaxWorkers, QueueCap, NumTasks,
          EnqueueRechecksClose, ClaimChecksClose, CatchTaskError,
          CapacityLocked, ExitRecheck, CloseDrains, NodeClearedOnClose

VARIABLES
  tpc,     \* submitter: new / create / start / block / add / ensure / ret / rej
  loc,     \* task: none / assigned / queue / hand / running / done / closed
  sig,     \* close() / closeGracefully() was delivered to the task
  queue,   \* taskQueue contents
  wst,     \* worker: off / start / idle / wait / hand / run / timeout / dead
  wtask,   \* task held by the worker, 0 if none
  node,    \* worker.selfNode is set
  count,   \* workerCount
  closed,  \* pool.closed and taskQueue.quit
  cpc,     \* closer: open / signal / done
  snap     \* activeWorkers still to be signalled by the closer

vars == <<tpc, loc, sig, queue, wst, wtask, node, count, closed, cpc, snap>>

Tasks == 1..NumTasks
Workers == 1..(MaxWorkers + 1)
LiveW == {w \in Workers : wst[w] \notin {"off", "dead"}}
HasSlot == \E w \in Workers : wst[w] = "off"
FreeSlot == CHOOSE w \in Workers :
              wst[w] = "off" /\ \A v \in Workers : v < w => wst[v] # "off"

Init ==
  /\ tpc = [t \in Tasks |-> "new"]
  /\ loc = [t \in Tasks |-> "none"]
  /\ sig = [t \in Tasks |-> FALSE]
  /\ queue = {}
  /\ wst = [w \in Workers |-> "off"]
  /\ wtask = [w \in Workers |-> 0]
  /\ node = [w \in Workers |-> FALSE]
  /\ count = 0
  /\ closed = FALSE
  /\ cpc = "open"
  /\ snap = {}

(* Worker(task, this) + workers.addLast + workerCount.fetchAdd *)
Create(t) ==
  /\ wst' = [wst EXCEPT ![FreeSlot] = "start"]
  /\ wtask' = [wtask EXCEPT ![FreeSlot] = t]
  /\ node' = [node EXCEPT ![FreeSlot] = TRUE]
  /\ count' = count + 1
  /\ loc' = [loc EXCEPT ![t] = "assigned"]
  /\ tpc' = [tpc EXCEPT ![t] = "start"]

(* submit, inside synchronized(workersMutex) *)
Submit(t) ==
  /\ tpc[t] = "new"
  /\ IF t = 1 THEN TRUE ELSE tpc[t - 1] # "new"
  /\ IF closed
       THEN /\ tpc' = [tpc EXCEPT ![t] = "rej"]
            /\ UNCHANGED <<loc, queue, wst, wtask, node, count>>
     ELSE IF count < MaxWorkers
       THEN IF CapacityLocked
              THEN HasSlot /\ Create(t) /\ UNCHANGED queue
              ELSE /\ tpc' = [tpc EXCEPT ![t] = "create"]
                   /\ UNCHANGED <<loc, queue, wst, wtask, node, count>>
     ELSE IF Cardinality(queue) < QueueCap
       THEN /\ queue' = queue \cup {t}
            /\ loc' = [loc EXCEPT ![t] = "queue"]
            /\ tpc' = [tpc EXCEPT ![t] = "ret"]
            /\ UNCHANGED <<wst, wtask, node, count>>
       ELSE /\ tpc' = [tpc EXCEPT ![t] = "block"]
            /\ UNCHANGED <<loc, queue, wst, wtask, node, count>>
  /\ UNCHANGED <<sig, closed, cpc, snap>>

(* only without CapacityLocked: creation after the lock was dropped *)
CreateLate(t) ==
  /\ tpc[t] = "create" /\ HasSlot
  /\ Create(t)
  /\ UNCHANGED <<sig, queue, closed, cpc, snap>>

(* Worker.start: runningTask was published by the constructor *)
StartWorker(w) ==
  /\ wst[w] = "start"
  /\ wst' = [wst EXCEPT ![w] = "run"]
  /\ loc' = [loc EXCEPT ![wtask[w]] = "running"]
  /\ tpc' = [tpc EXCEPT ![wtask[w]] = "ret"]
  /\ UNCHANGED <<sig, queue, wtask, node, count, closed, cpc, snap>>

(* ClosableBlockingQueue.enqueue: tryAdd under stateMtx, then isClosed *)
BlockTry(t) ==
  /\ tpc[t] = "block"
  /\ IF closed
       THEN tpc' = [tpc EXCEPT ![t] = "rej"] /\ UNCHANGED <<loc, queue>>
     ELSE IF Cardinality(queue) < QueueCap
       THEN /\ queue' = queue \cup {t}
            /\ loc' = [loc EXCEPT ![t] = "queue"]
            /\ tpc' = [tpc EXCEPT ![t] = "ensure"]
       ELSE tpc' = [tpc EXCEPT ![t] = "add"] /\ UNCHANGED <<loc, queue>>
  /\ UNCHANGED <<sig, wst, wtask, node, count, closed, cpc, snap>>

(* ClosableBlockingQueue.enqueue: queue.add(element), outside stateMtx *)
BlockAdd(t) ==
  /\ tpc[t] = "add"
  /\ ~(EnqueueRechecksClose /\ closed)
  /\ Cardinality(queue) < QueueCap
  /\ queue' = queue \cup {t}
  /\ loc' = [loc EXCEPT ![t] = "queue"]
  /\ tpc' = [tpc EXCEPT ![t] = "ensure"]
  /\ UNCHANGED <<sig, wst, wtask, node, count, closed, cpc, snap>>

BlockAbort(t) ==
  /\ tpc[t] = "add" /\ EnqueueRechecksClose /\ closed
  /\ tpc' = [tpc EXCEPT ![t] = "rej"]
  /\ UNCHANGED <<loc, sig, queue, wst, wtask, node, count, closed, cpc, snap>>

EnsureWorker(t) ==
  /\ tpc[t] = "ensure"
  /\ tpc' = [tpc EXCEPT ![t] = "ret"]
  /\ IF ~closed /\ count = 0 /\ queue # {} /\ HasSlot
       THEN /\ wst' = [wst EXCEPT ![FreeSlot] = "idle"]
            /\ node' = [node EXCEPT ![FreeSlot] = TRUE]
            /\ count' = count + 1
       ELSE UNCHANGED <<wst, node, count>>
  /\ UNCHANGED <<loc, sig, queue, wtask, closed, cpc, snap>>

(* Unlink the worker: only a worker whose selfNode is set is counted *)
Unlink(w) ==
  /\ wst' = [wst EXCEPT ![w] = "off"]
  /\ node' = [node EXCEPT ![w] = FALSE]
  /\ count' = IF node[w] THEN count - 1 ELSE count

(* Worker.run: while (!pool.isClosed()) *)
LoopHead(w) ==
  /\ wst[w] = "idle"
  /\ IF closed
       THEN Unlink(w)
       ELSE wst' = [wst EXCEPT ![w] = "wait"] /\ UNCHANGED <<node, count>>
  /\ UNCHANGED <<tpc, loc, sig, queue, wtask, closed, cpc, snap>>

Take(w, t) ==
  /\ queue' = queue \ {t}
  /\ loc' = [loc EXCEPT ![t] = "hand"]
  /\ wtask' = [wtask EXCEPT ![w] = t]
  /\ wst' = [wst EXCEPT ![w] = "hand"]

Dequeue(w) ==
  /\ wst[w] = "wait"
  /\ \E t \in queue : Take(w, t)
  /\ UNCHANGED <<tpc, sig, node, count, closed, cpc, snap>>

(* taskQueue.dequeue(Duration.second * 5) returned None *)
IdleTimeout(w) ==
  /\ wst[w] = "wait" /\ queue = {}
  /\ wst' = [wst EXCEPT ![w] = "timeout"]
  /\ UNCHANGED <<tpc, loc, sig, queue, wtask, node, count, closed, cpc, snap>>

(* the synchronized(pool.workersMutex) block after a timeout *)
IdleExit(w) ==
  /\ wst[w] = "timeout"
  /\ IF ~closed /\ ExitRecheck /\ queue # {}
       THEN (\E t \in queue : Take(w, t)) /\ UNCHANGED <<node, count>>
       ELSE Unlink(w) /\ UNCHANGED <<loc, queue, wtask>>
  /\ UNCHANGED <<tpc, sig, closed, cpc, snap>>

(* runTask: publish runningTask under taskMutex *)
RunTask(w) ==
  /\ wst[w] = "hand"
  /\ IF ClaimChecksClose /\ closed
       THEN /\ loc' = [loc EXCEPT ![wtask[w]] = "closed"]
            /\ sig' = [sig EXCEPT ![wtask[w]] = TRUE]
            /\ wst' = [wst EXCEPT ![w] = "idle"]
            /\ wtask' = [wtask EXCEPT ![w] = 0]
       ELSE /\ loc' = [loc EXCEPT ![wtask[w]] = "running"]
            /\ wst' = [wst EXCEPT ![w] = "run"]
            /\ UNCHANGED <<sig, wtask>>
  /\ UNCHANGED <<tpc, queue, node, count, closed, cpc, snap>>

FinishTask(w) ==
  /\ wst[w] = "run"
  /\ loc' = [loc EXCEPT ![wtask[w]] = "done"]
  /\ wst' = [wst EXCEPT ![w] = "idle"]
  /\ wtask' = [wtask EXCEPT ![w] = 0]
  /\ UNCHANGED <<tpc, sig, queue, node, count, closed, cpc, snap>>

(* task.run() throws: try/finally without catch in start and runTask.      *)
(* With CatchTaskError this step coincides with FinishTask.                *)
ThrowTask(w) ==
  /\ wst[w] = "run" /\ ~CatchTaskError
  /\ loc' = [loc EXCEPT ![wtask[w]] = "done"]
  /\ wst' = [wst EXCEPT ![w] = "dead"]
  /\ wtask' = [wtask EXCEPT ![w] = 0]
  /\ UNCHANGED <<tpc, sig, queue, node, count, closed, cpc, snap>>

(* close / closeGracefully, inside synchronized(workersMutex) *)
ClosePool ==
  /\ cpc = "open"
  /\ closed' = TRUE
  /\ cpc' = "signal"
  /\ snap' = {w \in Workers : node[w]}
  /\ count' = 0
  /\ node' = IF NodeClearedOnClose THEN [w \in Workers |-> FALSE] ELSE node
  /\ IF CloseDrains
       THEN /\ queue' = {}
            /\ loc' = [t \in Tasks |-> IF t \in queue THEN "closed" ELSE loc[t]]
            /\ sig' = [t \in Tasks |-> sig[t] \/ t \in queue]
       ELSE UNCHANGED <<queue, loc, sig>>
  /\ UNCHANGED <<tpc, wst, wtask>>

(* Worker.close: read runningTask under taskMutex, close it if present *)
SignalWorker(w) ==
  /\ cpc = "signal" /\ w \in snap
  /\ snap' = snap \ {w}
  /\ sig' = IF wst[w] \in {"start", "run"}
              THEN [sig EXCEPT ![wtask[w]] = TRUE] ELSE sig
  /\ UNCHANGED <<tpc, loc, queue, wst, wtask, node, count, closed, cpc>>

CloseDone ==
  /\ cpc = "signal" /\ snap = {}
  /\ cpc' = "done"
  /\ UNCHANGED <<tpc, loc, sig, queue, wst, wtask, node, count, closed, snap>>

Next ==
  \/ \E t \in Tasks : \/ Submit(t) \/ CreateLate(t) \/ BlockTry(t)
                      \/ BlockAdd(t) \/ BlockAbort(t) \/ EnsureWorker(t)
  \/ \E w \in Workers : \/ StartWorker(w) \/ LoopHead(w) \/ Dequeue(w)
                        \/ IdleTimeout(w) \/ IdleExit(w) \/ RunTask(w)
                        \/ FinishTask(w) \/ ThrowTask(w) \/ SignalWorker(w)
  \/ ClosePool \/ CloseDone

Spec == Init /\ [][Next]_vars

---------------------------------------------------------------------------
TypeOK ==
  /\ tpc \in [Tasks -> {"new", "create", "start", "block", "add", "ensure",
                        "ret", "rej"}]
  /\ loc \in [Tasks -> {"none", "assigned", "queue", "hand", "running",
                        "done", "closed"}]
  /\ wst \in [Workers -> {"off", "start", "idle", "wait", "hand", "run",
                          "timeout", "dead"}]
  /\ queue \subseteq Tasks /\ Cardinality(queue) <= QueueCap
  /\ snap \subseteq Workers

WorkerBound ==
  0 <= count /\ count <= MaxWorkers /\ Cardinality(LiveW) <= MaxWorkers

(* A queued task always has somebody who will take it: a live worker (or a *)
(* submitter about to create one) while open, and after close only a       *)
(* worker still parked in dequeue                                          *)
NoLostTask ==
  \/ queue = {}
  \/ ~closed /\ (LiveW # {} \/ \E t \in Tasks : tpc[t] = "ensure")
  \/ closed /\ \E w \in Workers : wst[w] = "wait"

(* When close() has returned, no task runs that was never told to close *)
ShutdownSignalsAll ==
  cpc = "done" => \A t \in Tasks : loc[t] = "running" => sig[t]

Quiescent ==
  /\ cpc = "done"
  /\ \A w \in Workers : wst[w] = "off"
  /\ \A t \in Tasks : tpc[t] \in {"ret", "rej"}

(* Shutdown never leaves a worker or a submitter blocked forever *)
NoShutdownDeadlock == Quiescent \/ ENABLED Next
===========================================================================
