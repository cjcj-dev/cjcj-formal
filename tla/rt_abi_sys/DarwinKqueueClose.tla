------------------------- MODULE DarwinKqueueClose -------------------------
(***************************************************************************)
(* rt_sched/netpoll_darwin.cj (kqWatch, pollAddFailed) + the shared        *)
(* netpoll_live.cj / rt_net schdfd.cj code it plugs into, HEAD 1e9787ce.   *)
(*                                                                         *)
(* One fd number, one Schdfd slot, one kqueue consumer.  "sock" is a ghost *)
(* naming the kernel socket that currently owns the fd number; "gen" is    *)
(* the generation in FD_OFF_ACTIVE, which goes into the kevent udata.      *)
(* Directions R and W each have one waiter (Schdfd serializes them).       *)
(* An event is <<direction, udata generation, ghost socket>>.              *)
(*                                                                         *)
(* kevent() applies a two-entry changelist one entry at a time, so the     *)
(* consumer can harvest the READ edge before the WRITE EV_ADD fails.       *)
(*                                                                         *)
(* The cfg describes the FIXED protocol.  HEAD differs in one constant:    *)
(* registerEntry restores the same generation when attachEntry fails, i.e. *)
(* BumpOnFail = FALSE ([FIND] K1 in bfs_rt_abi_sys.py).                    *)
(* OneShot = TRUE (EV_ONESHOT) is a control: HEAD's netpoller registers    *)
(* with EV_ADD | EV_CLEAR only.                                            *)
(* Not modelled: EVFILT_USER break events, deadlines, generation wrap,     *)
(* weak memory (sequential consistency is assumed).                        *)
(***************************************************************************)
EXTENDS Integers, Sequences

CONSTANTS MaxSock,           \* kernel sockets that reuse the fd number
          MaxArrivals,       \* readiness edges after registration
          GenCookie,         \* udata carries the generation, not just the fd
          PublishBeforeAdd,  \* PD_COOKIE is stored before EV_ADD
          DelWaitsPin,       \* SchdpollDel spins while the cookie is pinned
          CloseDrains,       \* Deregister waits for schdfdDrained
          StickyReady,       \* an edge with no waiter is kept as PD_READY
          BumpOnFail,        \* a failed attach retires its generation
          OneShot            \* EV_ONESHOT instead of EV_CLEAR

VARIABLES pc,        \* descriptor owner: register / close sequence
          sock, gen, cookie, pinned,
          closing,   \* PD_FLAGS closing bit per direction
          word,      \* PD_OFF_READ_W / PD_OFF_WRITE_W
          reg, kev,  \* knote udata generation (0 = none), knote active
          data,      \* the socket is ready in this direction
          batch, stage,
          task, arrivals, fails, stale

vars == <<pc, sock, gen, cookie, pinned, closing, word, reg, kev, data,
          batch, stage, task, arrivals, fails, stale>>

Dirs == {"R", "W"}

Init ==
  /\ pc = "open" /\ sock = 0 /\ gen = 1 /\ cookie = 0 /\ pinned = FALSE
  /\ closing = [d \in Dirs |-> FALSE]
  /\ word = [d \in Dirs |-> "NOWAIT"]
  /\ reg = [d \in Dirs |-> 0]
  /\ kev = [d \in Dirs |-> FALSE]
  /\ data = [d \in Dirs |-> FALSE]
  /\ batch = <<>> /\ stage = "idle"
  /\ task = [d \in Dirs |-> "off"]
  /\ arrivals = 0 /\ fails = 0 /\ stale = FALSE

(* pollUnblock: next word, and whether a published task is taken.          *)
UnblockWord(w, io) ==
  IF io THEN (IF w = "NOWAIT" /\ ~StickyReady THEN "NOWAIT" ELSE "READY")
  ELSE IF w = "READY" THEN "READY" ELSE "NOWAIT"
UnblockTask(d) == IF word[d] = "TASK" THEN "woken" ELSE task[d]

(******************* registerEntry -> attachEntry -> kqWatch ***************)
Register ==
  /\ pc = "open" /\ sock < MaxSock
  /\ pc' = "addR" /\ sock' = sock + 1
  /\ closing' = [d \in Dirs |-> FALSE]
  /\ word' = [d \in Dirs |-> "NOWAIT"]
  /\ data' = [d \in Dirs |-> d = "W"]
  /\ cookie' = IF PublishBeforeAdd THEN gen ELSE cookie
  /\ UNCHANGED <<gen, pinned, reg, kev, batch, stage, task, arrivals, fails, stale>>

AddRead ==
  /\ pc = "addR"
  /\ pc' = "addW"
  /\ reg' = [reg EXCEPT !["R"] = gen]
  /\ kev' = [kev EXCEPT !["R"] = data["R"]]
  /\ UNCHANGED <<sock, gen, cookie, pinned, closing, word, data, batch, stage, task, arrivals, fails, stale>>

AddWrite ==
  /\ pc = "addW"
  /\ pc' = "live"
  /\ reg' = [reg EXCEPT !["W"] = gen]
  /\ kev' = [kev EXCEPT !["W"] = data["W"]]
  /\ cookie' = IF PublishBeforeAdd THEN cookie ELSE gen
  /\ UNCHANGED <<sock, gen, pinned, closing, word, data, batch, stage, task, arrivals, fails, stale>>

AddWriteFails ==
  /\ pc = "addW" /\ fails = 0
  /\ pc' = "rollback" /\ fails' = 1
  /\ UNCHANGED <<sock, gen, cookie, pinned, closing, word, reg, kev, data, batch, stage, task, arrivals, stale>>

Rollback ==
  /\ pc = "rollback"
  /\ pc' = "failClear"
  /\ reg' = [reg EXCEPT !["R"] = 0]
  /\ kev' = [kev EXCEPT !["R"] = FALSE]
  /\ UNCHANGED <<sock, gen, cookie, pinned, closing, word, data, batch, stage, task, arrivals, fails, stale>>

(* pollAddFailed -> SchdpollDel(state 0), registerEntry's error exit, and  *)
(* the caller's netPalClose.                                               *)
FailClear ==
  /\ pc = "failClear" /\ ~pinned
  /\ pc' = "open" /\ cookie' = 0
  /\ gen' = IF BumpOnFail THEN gen + 1 ELSE gen
  /\ UNCHANGED <<sock, pinned, closing, word, reg, kev, data, batch, stage, task, arrivals, fails, stale>>

(************** netSchdfdDeregister -> SchdpollDel -> netPalClose **********)
CloseMark ==
  /\ pc = "live"
  /\ pc' = "wakeR"
  /\ UNCHANGED <<sock, gen, cookie, pinned, closing, word, reg, kev, data, batch, stage, task, arrivals, fails, stale>>

CloseWake(d) ==
  /\ pc = IF d = "R" THEN "wakeR" ELSE "wakeW"
  /\ pc' = IF d = "R" THEN "wakeW" ELSE "drain"
  /\ closing' = [closing EXCEPT ![d] = TRUE]
  /\ word' = [word EXCEPT ![d] = UnblockWord(word[d], FALSE)]
  /\ task' = [task EXCEPT ![d] = UnblockTask(d)]
  /\ UNCHANGED <<sock, gen, cookie, pinned, reg, kev, data, batch, stage, arrivals, fails, stale>>

CloseDrained ==
  /\ pc = "drain"
  /\ CloseDrains => \A d \in Dirs : task[d] = "off"
  /\ pc' = "clear"
  /\ UNCHANGED <<sock, gen, cookie, pinned, closing, word, reg, kev, data, batch, stage, task, arrivals, fails, stale>>

CloseClear ==
  /\ pc = "clear"
  /\ DelWaitsPin => ~pinned
  /\ pc' = "del" /\ cookie' = 0
  /\ UNCHANGED <<sock, gen, pinned, closing, word, reg, kev, data, batch, stage, task, arrivals, fails, stale>>

CloseDelete ==
  /\ pc = "del"
  /\ pc' = "bump"
  /\ reg' = [d \in Dirs |-> 0]
  /\ kev' = [d \in Dirs |-> FALSE]
  /\ UNCHANGED <<sock, gen, cookie, pinned, closing, word, data, batch, stage, task, arrivals, fails, stale>>

CloseBump ==
  /\ pc = "bump"
  /\ pc' = "open" /\ gen' = gen + 1
  /\ UNCHANGED <<sock, cookie, pinned, closing, word, reg, kev, data, batch, stage, task, arrivals, fails, stale>>

(*********************************** kernel ********************************)
Arrive(d) ==
  /\ pc # "open" /\ ~data[d] /\ arrivals < MaxArrivals
  /\ arrivals' = arrivals + 1
  /\ data' = [data EXCEPT ![d] = TRUE]
  /\ kev' = [kev EXCEPT ![d] = reg[d] # 0]
  /\ UNCHANGED <<pc, sock, gen, cookie, pinned, closing, word, reg, batch, stage, task, fails, stale>>

(* EV_CLEAR: harvesting deactivates the knote, the next edge rearms it.    *)
Harvest(d) == IF kev[d] THEN <<<<d, reg[d], sock>>>> ELSE <<>>
Kevent ==
  /\ Len(batch) = 0 /\ \E d \in Dirs : kev[d]
  /\ batch' = Harvest("R") \o Harvest("W")
  /\ kev' = [d \in Dirs |-> FALSE]
  /\ reg' = [d \in Dirs |-> IF OneShot /\ kev[d] THEN 0 ELSE reg[d]]
  /\ UNCHANGED <<pc, sock, gen, cookie, pinned, closing, word, data, stage, task, arrivals, fails, stale>>

(***************************** pollOwned dispatch **************************)
First == IF Len(batch) = 0 THEN <<"R", 0, 0>> ELSE Head(batch)
Rest == IF Len(batch) = 0 THEN <<>> ELSE Tail(batch)

PinOrDrop ==
  /\ Len(batch) > 0 /\ stage = "idle"
  /\ IF cookie # 0 /\ ~pinned /\ (GenCookie => cookie = First[2])
       THEN pinned' = TRUE /\ stage' = "pinned" /\ batch' = batch
       ELSE pinned' = pinned /\ stage' = "idle" /\ batch' = Rest
  /\ UNCHANGED <<pc, sock, gen, cookie, closing, word, reg, kev, data, task, arrivals, fails, stale>>

Deliver ==
  /\ Len(batch) > 0 /\ stage = "pinned"
  /\ stage' = "unpin"
  /\ LET d == First[1] IN
       /\ word' = [word EXCEPT ![d] = UnblockWord(word[d], TRUE)]
       /\ task' = [task EXCEPT ![d] = UnblockTask(d)]
  /\ stale' = (stale \/ First[3] # sock \/ pc = "open")
  /\ UNCHANGED <<pc, sock, gen, cookie, pinned, closing, reg, kev, data, batch, arrivals, fails>>

Unpin ==
  /\ Len(batch) > 0 /\ stage = "unpin"
  /\ stage' = "idle" /\ pinned' = FALSE /\ batch' = Rest
  /\ cookie' = IF GenCookie THEN First[2] ELSE cookie
  /\ UNCHANGED <<pc, sock, gen, closing, word, reg, kev, data, task, arrivals, fails, stale>>

(********** a waiter: it holds a Schdfd reference while not "off" **********)
(* "try" is recv/send first; "reserve" waits first (connect, SchdfdWait).  *)
TaskStart(d) ==
  /\ pc = "live" /\ task[d] = "off"
  /\ \E s \in {"try", "reserve"} : task' = [task EXCEPT ![d] = s]
  /\ UNCHANGED <<pc, sock, gen, cookie, pinned, closing, word, reg, kev, data, batch, stage, arrivals, fails, stale>>

TaskTry(d) ==
  /\ task[d] = "try"
  /\ task' = [task EXCEPT ![d] = IF data[d] THEN "off" ELSE "reserve"]
  /\ data' = [data EXCEPT ![d] = FALSE]
  /\ UNCHANGED <<pc, sock, gen, cookie, pinned, closing, word, reg, kev, batch, stage, arrivals, fails, stale>>

TaskReserve(d) ==
  /\ task[d] = "reserve" /\ word[d] \in {"NOWAIT", "READY"}
  /\ IF word[d] = "NOWAIT"
       THEN /\ word' = [word EXCEPT ![d] = "WAIT"]
            /\ task' = [task EXCEPT ![d] = "check"]
       ELSE /\ word' = [word EXCEPT ![d] = "NOWAIT"]
            /\ task' = [task EXCEPT ![d] = IF closing[d] THEN "off" ELSE "try"]
  /\ UNCHANGED <<pc, sock, gen, cookie, pinned, closing, reg, kev, data, batch, stage, arrivals, fails, stale>>

TaskCheck(d) ==
  /\ task[d] = "check"
  /\ IF closing[d]
       THEN /\ word' = [word EXCEPT ![d] = IF word[d] = "WAIT" THEN "NOWAIT" ELSE word[d]]
            /\ task' = [task EXCEPT ![d] = "off"]
       ELSE word' = word /\ task' = [task EXCEPT ![d] = "park"]
  /\ UNCHANGED <<pc, sock, gen, cookie, pinned, closing, reg, kev, data, batch, stage, arrivals, fails, stale>>

TaskPark(d) ==
  /\ task[d] = "park"
  /\ IF word[d] = "WAIT"
       THEN /\ word' = [word EXCEPT ![d] = "TASK"]
            /\ task' = [task EXCEPT ![d] = "parked"]
       ELSE word' = word /\ task' = [task EXCEPT ![d] = "woken"]
  /\ UNCHANGED <<pc, sock, gen, cookie, pinned, closing, reg, kev, data, batch, stage, arrivals, fails, stale>>

TaskWoken(d) ==
  /\ task[d] = "woken"
  /\ word' = [word EXCEPT ![d] = IF word[d] = "READY" THEN "NOWAIT" ELSE word[d]]
  /\ task' = [task EXCEPT ![d] = IF word[d] = "READY" /\ ~closing[d] THEN "try" ELSE "off"]
  /\ UNCHANGED <<pc, sock, gen, cookie, pinned, closing, reg, kev, data, batch, stage, arrivals, fails, stale>>

Next ==
  \/ Register \/ AddRead \/ AddWrite \/ AddWriteFails \/ Rollback \/ FailClear
  \/ CloseMark \/ CloseDrained \/ CloseClear \/ CloseDelete \/ CloseBump
  \/ Kevent \/ PinOrDrop \/ Deliver \/ Unpin
  \/ \E d \in Dirs :
       \/ CloseWake(d) \/ Arrive(d) \/ TaskStart(d) \/ TaskTry(d)
       \/ TaskReserve(d) \/ TaskCheck(d) \/ TaskPark(d) \/ TaskWoken(d)

Spec == Init /\ [][Next]_vars

(******************************** invariants *******************************)
(* An event taken from a closed or recycled descriptor never changes the   *)
(* waiter words of the socket that owns the slot now.                      *)
NoStaleKeventDelivery == ~stale

InFlight(d) ==
  \/ kev[d]
  \/ \E i \in 1..Len(batch) :
       /\ batch[i][1] = d /\ batch[i][2] = cookie
       /\ i > 1 \/ stage # "unpin"

(* A parked waiter is published, a ready socket has an edge on its way to  *)
(* it, and it does not outlive the close wake of its direction.            *)
NoLostReadWriteWakeup ==
  \A d \in Dirs : task[d] = "parked" =>
    /\ word[d] = "TASK"
    /\ data[d] => InFlight(d)
    /\ ~closing[d]

(* References drain before the cookie is cleared; no dispatch is pinned    *)
(* and no knote is left once the fd number can be reused.                  *)
CloseDrainsBeforeReuse ==
  /\ pc \in {"clear", "del", "bump", "open"} => \A d \in Dirs : task[d] = "off"
  /\ pc \in {"del", "bump", "open"} => ~pinned /\ cookie = 0
  /\ pc = "open" => \A d \in Dirs : reg[d] = 0 /\ ~kev[d]
=============================================================================
