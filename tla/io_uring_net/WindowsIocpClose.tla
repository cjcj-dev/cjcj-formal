------------------------- MODULE WindowsIocpClose -------------------------
(***************************************************************************)
(* rt_sched/netpoll_windows.cj + rt_net/schdfd_windows.cj, with the shared *)
(* parts they call in schdfd.cj, net_pal.cj and netpoll_live.cj (e319d3de).*)
(* One SOCKET, its Schdfd slot with one embedded OVERLAPPED per direction, *)
(* one IOCP consumer, two racing netSockClose callers, one slot recycle.   *)
(*                                                                         *)
(* Each direction's task owns the direction lock, so direction = task.     *)
(* Init picks a workload: two reads in turn, or one read beside one write. *)
(* Reads have a deadline.  Closer 2 arrives after closer 1 (symmetry).     *)
(* A packet is <<direction, operation number, generation>>.  The operation *)
(* number is a ghost: the real packet carries only the cookie (generation) *)
(* and the OVERLAPPED address.  Memory is sequentially consistent.         *)
(* WarnQueuesPacket = TRUE is an unconfirmed NT behaviour, reported as the *)
(* conditional [FIND] W1 by bfs_io_uring_net.py.                           *)
(***************************************************************************)
EXTENDS Integers, FiniteSets

CONSTANTS ClaimCAS,           \* Deregister: CAS LIVE -> BUSY
          CloseDrains,        \* Deregister waits for schdfdDrained
          DelWaitsPin,        \* SchdpollDel spins while the cookie is pinned
          AwaitAfterCancel,   \* schedWinAwait parks again after CancelIoEx
          ReserveBeforeCheck, \* PD_WAIT is stored before the flags are read
          DeliverCancelled,   \* pollOwned delivers aborted packets
          WarnQueuesPacket    \* synchronous WSAEMSGSIZE also queues a packet

VARIABLES task, num, slot, flag, mask, cancelled, timer,   \* per direction
          kov, kcan, port,                                 \* kernel
          poll, stage, cookie, pinned,                     \* IOCP consumer
          active, gen, closing, refs, closer, nclose,      \* Schdfd slot
          skip, early                                      \* mode, ghost

tV == <<task, num, cancelled>>
sV == <<slot, flag, mask, timer>>
kV == <<kov, kcan, port>>
pV == <<poll, stage>>
cV == <<cookie, pinned>>
fV == <<active, gen, closing, refs, closer, nclose>>
gV == <<skip, early>>
vars == <<tV, sV, kV, pV, cV, fV, gV>>

Dirs == {"R", "W"}
Closers == {1, 2}
MaxOps(d) == IF d = "R" THEN 2 ELSE 1
NONE == <<"-", 0, 0>>
InAwait == {"submitted", "await", "reserved", "checked", "parked"}

Init ==
  /\ \/ task = [d \in Dirs |-> "idle"]
        /\ num = [d \in Dirs |-> IF d = "R" THEN 1 ELSE 0]
     \/ task = [d \in Dirs |-> IF d = "R" THEN "idle" ELSE "done"]
        /\ num = [d \in Dirs |-> 0]
  /\ slot = [d \in Dirs |-> "NOWAIT"] /\ flag = [d \in Dirs |-> FALSE]
  /\ mask = [d \in Dirs |-> FALSE] /\ cancelled = [d \in Dirs |-> FALSE]
  /\ timer = [d \in Dirs |-> "off"]
  /\ kov = [d \in Dirs |-> FALSE] /\ kcan = [d \in Dirs |-> FALSE]
  /\ port = {} /\ poll = NONE /\ stage = "none"
  /\ cookie = 1 /\ pinned = FALSE
  /\ active = "LIVE" /\ gen = 1 /\ closing = FALSE /\ refs = 1
  /\ closer = [c \in Closers |-> "open"] /\ nclose = 0
  /\ skip \in BOOLEAN /\ early = FALSE

(* pollUnblock(pd, ev, ioReady): one CAS transition of the waiter slot. *)
Unblock(d, io) ==
  /\ slot' = [slot EXCEPT ![d] =
       IF @ = "READY" \/ io THEN "READY" ELSE "NOWAIT"]
  /\ task' = (IF slot[d] = "TASK" THEN [task EXCEPT ![d] = "await"] ELSE task)

(* ---------------- submitting task -------------------------------------- *)
Begin(d) ==                               \* schdfdLockEntry + winBegin
  /\ task[d] = "idle" /\ gen = 1
  /\ IF closing \/ active # "LIVE"
     THEN task' = [task EXCEPT ![d] = "done"] /\ UNCHANGED <<num, refs>>
     ELSE /\ task' = [task EXCEPT ![d] = "begun"]
          /\ num' = [num EXCEPT ![d] = @ + 1] /\ refs' = refs + 1
  /\ UNCHANGED <<cancelled, sV, kV, pV, cV, active, gen, closing, closer,
                 nclose, gV>>

Submit(d, result) ==                      \* WSARecv/WSASend/AcceptEx/...
  /\ task[d] = "begun"
  /\ kov' = [kov EXCEPT ![d] = (result = "pending")]
  /\ port' = (IF \/ result = "success" /\ ~skip
                 \/ result = "warning" /\ WarnQueuesPacket
              THEN port \cup {<<d, num[d], gen>>} ELSE port)
  /\ task' = [task EXCEPT ![d] =
       IF result = "pending" \/ (result = "success" /\ ~skip)
       THEN "submitted" ELSE "returned"]
  /\ UNCHANGED <<num, cancelled, sV, kcan, pV, cV, fV, gV>>

Arm(d) ==                                 \* winComplete before the await
  /\ task[d] = "submitted" /\ task' = [task EXCEPT ![d] = "await"]
  /\ mask' = [mask EXCEPT ![d] = FALSE]
  /\ timer' = [timer EXCEPT ![d] = IF d = "R" THEN "armed" ELSE "off"]
  /\ flag' = [flag EXCEPT ![d] = @ \/ closing]
  /\ UNCHANGED <<num, cancelled, slot, kV, pV, cV, fV, gV>>

Cancel(d) ==                              \* CancelIoEx; NOT_FOUND is ignored
  IF ~cancelled[d] /\ (flag[d] \/ mask[d])
  THEN /\ cancelled' = [cancelled EXCEPT ![d] = TRUE]
       /\ kcan' = [kcan EXCEPT ![d] = kov[d]]
  ELSE UNCHANGED <<cancelled, kcan>>

Reserve(d) ==                             \* schedWinAwait loop head
  /\ task[d] = "await"
  /\ IF slot[d] = "READY"
     THEN /\ slot' = [slot EXCEPT ![d] = "NOWAIT"]
          /\ task' = [task EXCEPT ![d] = "returned"]
          /\ early' = (early \/ kov[d])
          /\ UNCHANGED <<cancelled, kcan>>
     ELSE /\ task' = [task EXCEPT ![d] = "reserved"] /\ UNCHANGED early
          /\ IF ReserveBeforeCheck
             THEN /\ slot' = [slot EXCEPT ![d] = "WAIT"]
                  /\ UNCHANGED <<cancelled, kcan>>
             ELSE Cancel(d) /\ UNCHANGED slot
  /\ UNCHANGED <<num, flag, mask, timer, kov, port, pV, cV, fV, skip>>

Check(d) ==
  /\ task[d] = "reserved"
  /\ IF ReserveBeforeCheck
     THEN /\ Cancel(d)
          /\ IF ~AwaitAfterCancel /\ cancelled'[d]
             THEN /\ task' = [task EXCEPT ![d] = "returned"]
                  /\ slot' = [slot EXCEPT ![d] = "NOWAIT"]
                  /\ early' = (early \/ kov[d])
             ELSE /\ task' = [task EXCEPT ![d] = "checked"]
                  /\ UNCHANGED <<slot, early>>
     ELSE /\ UNCHANGED <<cancelled, kcan, early>>
          /\ IF slot[d] = "NOWAIT"
             THEN /\ slot' = [slot EXCEPT ![d] = "WAIT"]
                  /\ task' = [task EXCEPT ![d] = "checked"]
             ELSE task' = [task EXCEPT ![d] = "await"] /\ UNCHANGED slot
  /\ UNCHANGED <<num, flag, mask, timer, kov, port, pV, cV, fV, skip>>

Park(d) ==                                \* schedTrampPollWaitPark CAS
  /\ task[d] = "checked"
  /\ IF slot[d] = "WAIT"
     THEN /\ slot' = [slot EXCEPT ![d] = "TASK"]
          /\ task' = [task EXCEPT ![d] = "parked"]
     ELSE task' = [task EXCEPT ![d] = "await"] /\ UNCHANGED slot
  /\ UNCHANGED <<num, cancelled, flag, mask, timer, kV, pV, cV, fV, gV>>

Finish(d) ==            \* schedDrainDeadline, result, unlock and drop the ref
  /\ task[d] = "returned" /\ timer[d] # "fired"
  /\ timer' = [timer EXCEPT ![d] = "off"]
  /\ cancelled' = [cancelled EXCEPT ![d] = FALSE]
  /\ refs' = refs - 1
  /\ task' = [task EXCEPT ![d] = IF num[d] < MaxOps(d) THEN "idle" ELSE "done"]
  /\ UNCHANGED <<num, slot, flag, mask, kV, pV, cV, active, gen, closing,
                 closer, nclose, gV>>

(* ---------------- deadline callback ------------------------------------ *)
TimerFire(d) ==
  /\ timer[d] = "armed" /\ timer' = [timer EXCEPT ![d] = "fired"]
  /\ mask' = [mask EXCEPT ![d] = TRUE]
  /\ UNCHANGED <<tV, slot, flag, kV, pV, cV, fV, gV>>
TimerWake(d) ==
  /\ timer[d] = "fired" /\ timer' = [timer EXCEPT ![d] = "off"]
  /\ Unblock(d, FALSE)
  /\ UNCHANGED <<num, cancelled, flag, mask, kV, pV, cV, fV, gV>>

(* ---------------- kernel and IOCP consumer ----------------------------- *)
Complete(d) ==                            \* success, failure or abort
  /\ kov[d] /\ kov' = [kov EXCEPT ![d] = FALSE]
  /\ kcan' = [kcan EXCEPT ![d] = FALSE]
  /\ port' = port \cup {<<d, num[d], gen>>}
  /\ UNCHANGED <<tV, sV, pV, cV, fV, gV>>

PollTake ==
  /\ stage = "none" /\ \E p \in port : poll' = p /\ port' = port \ {p}
  /\ stage' = "taken"
  /\ UNCHANGED <<tV, sV, kov, kcan, cV, fV, gV>>
PollPin ==                                \* pinSocketEvent
  /\ stage = "taken"
  /\ IF cookie = poll[3] /\ ~pinned
     THEN pinned' = TRUE /\ stage' = "pinned" /\ UNCHANGED poll
     ELSE poll' = NONE /\ stage' = "none" /\ UNCHANGED pinned
  /\ UNCHANGED <<tV, sV, kV, cookie, fV, gV>>
PollPost ==
  /\ stage = "pinned" /\ stage' = "posted"
  /\ IF DeliverCancelled \/ ~cancelled[poll[1]]
     THEN Unblock(poll[1], TRUE) ELSE UNCHANGED <<slot, task>>
  /\ UNCHANGED <<num, cancelled, flag, mask, timer, kV, poll, cV, fV, gV>>
PollRelease ==
  /\ stage = "posted" /\ stage' = "none" /\ poll' = NONE /\ pinned' = FALSE
  /\ UNCHANGED <<tV, sV, kV, cookie, fV, gV>>

(* ---------------- netSockClose: Deregister, SchdpollDel, closesocket ---- *)
Goto(c, s) == closer' = [closer EXCEPT ![c] = s]
Claim(c) ==
  /\ closer[c] = "open" /\ (c = 2 => closer[1] # "open")
  /\ IF active = "LIVE" \/ (~ClaimCAS /\ active = "BUSY")
     THEN active' = "BUSY" /\ Goto(c, "claimed")
     ELSE Goto(c, "lost") /\ UNCHANGED active
  /\ UNCHANGED <<tV, sV, kV, pV, cV, gen, closing, refs, nclose, gV>>
Mark(c) ==
  /\ closer[c] = "claimed" /\ closing' = TRUE
  /\ Goto(c, IF closing THEN "drain" ELSE "flagR")
  /\ UNCHANGED <<tV, sV, kV, pV, cV, active, gen, refs, nclose, gV>>
SetFlag(c, d) ==                          \* schedSocketPollCancel, first half
  /\ closer[c] = (IF d = "R" THEN "flagR" ELSE "flagW")
  /\ Goto(c, IF d = "R" THEN "wakeR" ELSE "wakeW")
  /\ flag' = [flag EXCEPT ![d] = TRUE]
  /\ UNCHANGED <<tV, slot, mask, timer, kV, pV, cV, active, gen, closing,
                 refs, nclose, gV>>
Wake(c, d) ==
  /\ closer[c] = (IF d = "R" THEN "wakeR" ELSE "wakeW")
  /\ Goto(c, IF d = "R" THEN "flagW" ELSE "drain") /\ Unblock(d, FALSE)
  /\ UNCHANGED <<num, cancelled, flag, mask, timer, kV, pV, cV, active, gen,
                 closing, refs, nclose, gV>>
Drained(c) ==
  /\ closer[c] = "drain" /\ (CloseDrains => refs = 1) /\ Goto(c, "del")
  /\ UNCHANGED <<tV, sV, kV, pV, cV, active, gen, closing, refs, nclose, gV>>
Del(c) ==
  /\ closer[c] = "del" /\ (DelWaitsPin => ~pinned) /\ Goto(c, "free")
  /\ cookie' = 0
  /\ UNCHANGED <<tV, sV, kV, pV, pinned, active, gen, closing, refs, nclose,
                 gV>>
Free(c) ==
  /\ closer[c] = "free" /\ active' = "FREE" /\ Goto(c, "sock")
  /\ UNCHANGED <<tV, sV, kV, pV, cV, gen, closing, refs, nclose, gV>>
CloseSocket(c) ==
  /\ closer[c] = "sock" /\ nclose' = nclose + 1 /\ Goto(c, "done")
  /\ UNCHANGED <<tV, sV, kV, pV, cV, active, gen, closing, refs, gV>>
Reopen ==                                 \* the SOCKET value and slot recycle
  /\ gen = 1 /\ \E c \in Closers : closer[c] = "done"
  /\ \A c \in Closers : closer[c] \in {"done", "lost"}
  /\ gen' = 2 /\ cookie' = 2 /\ active' = "LIVE" /\ closing' = FALSE
  /\ refs' = 1 /\ slot' = [d \in Dirs |-> "NOWAIT"]
  /\ flag' = [d \in Dirs |-> FALSE] /\ mask' = [d \in Dirs |-> FALSE]
  /\ UNCHANGED <<tV, timer, kV, pV, pinned, closer, nclose, gV>>

Results == {"pending", "success", "error", "warning"}
Next ==
  \/ \E d \in Dirs : \/ Begin(d) \/ Arm(d) \/ Reserve(d) \/ Check(d)
                     \/ Park(d) \/ Finish(d) \/ TimerFire(d) \/ TimerWake(d)
                     \/ Complete(d)
                     \/ \E result \in Results : Submit(d, result)
  \/ PollTake \/ PollPin \/ PollPost \/ PollRelease
  \/ \E c \in Closers : \/ Claim(c) \/ Mark(c) \/ Drained(c) \/ Del(c)
                        \/ Free(c) \/ CloseSocket(c)
                        \/ \E d \in Dirs : SetFlag(c, d) \/ Wake(c, d)
  \/ Reopen

Spec == Init /\ [][Next]_vars

(* ---------------- invariants ------------------------------------------- *)
Packets == port \cup (IF stage \in {"taken", "pinned"} THEN {poll} ELSE {})
SlotReleased == gen = 2 \/ active = "FREE"
                  \/ \E c \in Closers : closer[c] \in {"free", "sock", "done"}

(* While the kernel or the port refers to an OVERLAPPED, its frame, buffer *)
(* and Schdfd slot stay with the submitting operation.                     *)
OverlappedOwned ==
  /\ \A d \in Dirs : kov[d] => task[d] \in InAwait /\ ~SlotReleased
  /\ \A p \in Packets :
       p[2] = num[p[1]] /\ task[p[1]] \in InAwait /\ ~SlotReleased
(* The await never returns while the kernel still owns the OVERLAPPED. *)
NoEarlyReturn == ~early
(* A dispatch in progress pins the slot against recycling. *)
DispatchPinsSlot == stage \in {"pinned", "posted"} => ~SlotReleased
ClosesocketOnce == nclose <= 1
(* A parked task is published, will get a packet, and after a close or     *)
(* deadline has finished waking it, its cancellation has been requested.   *)
NoLostWakeup ==
  \A d \in Dirs : task[d] = "parked" =>
    /\ slot[d] = "TASK"
    /\ kov[d] \/ \E p \in Packets : p[1] = d /\ p[2] = num[d] /\ cookie = p[3]
    /\ (\/ \E c \in Closers : closer[c] = "drain" /\ flag[d]
        \/ mask[d] /\ timer[d] = "off")
         => cancelled[d] /\ (kov[d] => kcan[d])
=============================================================================
