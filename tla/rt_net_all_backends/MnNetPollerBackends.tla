------------------------ MODULE MnNetPollerBackends ------------------------
(* One fd-table slot, one direction, one coroutine at a time, successive fd  *)
(* incarnations.  Every action is one atomic access of the production code   *)
(* (rt_sched/netpoll_live.cj, netpoll_darwin.cj, netpoll_windows.cj,         *)
(* rt_net/src/schdfd.cj, iouring_worker.cj).                                 *)
(* epoll and kqueue share the READY/WAIT/CJT slot protocol; epoll may also   *)
(* raise a token without data (one event wakes both directions).             *)
(* iocp waits for the packet of one OVERLAPPED; uring for CQE refs to drain. *)
EXTENDS Naturals
CONSTANTS Backends, MaxGen,
  GenCheck,    \* pinSocketEvent compares the harvested cookie
  KeepReady,   \* reserve consumes READY (FALSE: overwrites it)
  WinRepark,   \* schedWinAwait parks again after CancelIoEx
  DrainTimer,  \* schedDrainDeadline waits for a running callback
  URefs,       \* task readied only when op and cancel CQE both arrived
  WaitOnly,    \* caller waits again after TIMEOUT without retrying I/O
  HonourReady  \* proposed fix: a consumed READY beats the timeout mask
VARIABLE s
None == 99

Init == \E b \in Backends : s =
  [be |-> b, slot |-> "NOWAIT", pc |-> "idle", gen |-> 0, st |-> "LIVE",
   cookie |-> 0, pin |-> FALSE, closing |-> FALSE, mask |-> FALSE,
   data |-> FALSE, edge |-> FALSE, ev |-> None, refs |-> 0, timed |-> FALSE,
   got |-> FALSE, timer |-> "off", firing |-> 0, stale |-> FALSE,
   op |-> "none", ccq |-> FALSE, canc |-> FALSE, cpc |-> "none", bad |-> "ok"]

Poll == s.be \in {"epoll", "kqueue"}
Unblock(r, ready) ==
  LET nx == IF ready THEN "READY" ELSE "NOWAIT" IN
  IF r.slot = "READY" \/ r.slot = nx THEN r
  ELSE [r EXCEPT !.slot = nx,
         !.pc  = IF r.slot = "CJT" THEN "resumed" ELSE @,
         !.bad = IF r.slot = "CJT" /\ r.pc # "parked" THEN "doublewake" ELSE @]

(* ---- coroutine ---- *)
Pin == /\ s.pc = "idle" /\ s.st = "LIVE" /\ ~s.closing
       /\ s' = [s EXCEPT !.pc = "try", !.refs = 1]
TryPoll == /\ s.pc = "try" /\ Poll
           /\ s' = IF s.data THEN [s EXCEPT !.data = FALSE, !.pc = "fin"]
                              ELSE [s EXCEPT !.pc = "arm"]
TryIocp == /\ s.pc = "try" /\ s.be = "iocp"
           /\ \/ s' = [s EXCEPT !.pc = "fin"]          \* skip-on-success
              \/ s' = [s EXCEPT !.op = "pending", !.canc = FALSE, !.pc = "arm"]
TryUring == /\ s.pc = "try" /\ s.be = "uring"
            /\ s' = [s EXCEPT !.op = "pending", !.canc = FALSE, !.pc = "uwait"]
Arm == /\ s.pc = "arm"
       /\ \/ s' = [s EXCEPT !.timed = FALSE, !.pc = "reserve"]
          \/ /\ s.slot = "READY" /\ Poll               \* schedSocketPollConsume
             /\ s' = [s EXCEPT !.slot = "NOWAIT", !.pc = "try"]
          \/ /\ s.slot # "READY" \/ ~Poll
             /\ s' = [s EXCEPT !.timed = TRUE, !.mask = FALSE,
                               !.timer = "armed", !.pc = "reserve"]
Reserve == /\ s.pc = "reserve"
           /\ s' = IF s.slot = "READY" /\ KeepReady
                   THEN [s EXCEPT !.slot = "NOWAIT", !.pc = "after",
                                  !.got = ~s.closing \/ ~Poll]
                   ELSE [s EXCEPT !.slot = "WAIT", !.pc = "check"]
Check == /\ s.pc = "check"
         /\ s' = IF ~s.canc /\ (s.closing \/ (s.timed /\ s.mask))
                 THEN [s EXCEPT !.slot = IF @ = "WAIT" THEN "NOWAIT" ELSE @,
                                !.got = FALSE, !.pc = "after"]
                 ELSE [s EXCEPT !.pc = "park"]
Park == /\ s.pc = "park"
        /\ s' = IF s.slot = "WAIT" THEN [s EXCEPT !.slot = "CJT", !.pc = "parked"]
                                   ELSE [s EXCEPT !.pc = "resumed"]
Resume == /\ s.pc = "resumed"
          /\ s' = [s EXCEPT !.got = s.slot = "READY" /\ (~s.closing \/ ~Poll),
                            !.slot = IF @ = "READY" THEN "NOWAIT" ELSE @,
                            !.pc = "after"]
After == /\ s.pc = "after"
         /\ s.firing = 0 \/ ~DrainTimer
         /\ s' = [s EXCEPT !.timer = "off", !.stale = @ \/ s.firing # 0,
                           !.pc = "ret"]
TimedOut == s.timed /\ s.mask
Ret == /\ s.pc = "ret"
       /\ s' = IF s.be = "iocp"
               THEN IF s.got       \* schedWinAwait returns only on READY
                    THEN [s EXCEPT !.op = IF @ = "done" THEN "none" ELSE @,
                                   !.canc = FALSE, !.pc = "fin"]
                    ELSE IF (s.closing \/ TimedOut) /\ ~s.canc
                    THEN [s EXCEPT !.canc = TRUE, !.timed = FALSE,
                                   !.pc = IF WinRepark THEN "reserve" ELSE "fin"]
                    ELSE [s EXCEPT !.pc = "reserve"]
               ELSE IF s.closing THEN [s EXCEPT !.pc = "fin"]
               ELSE IF HonourReady /\ s.got THEN [s EXCEPT !.pc = "try"]
               ELSE IF TimedOut
                    THEN [s EXCEPT !.pc = IF WaitOnly THEN "arm" ELSE "try"]
               ELSE IF s.got THEN [s EXCEPT !.pc = "try"]
               ELSE [s EXCEPT !.bad = "falseclose", !.pc = "fin"]
Fin == /\ s.pc = "fin"
       /\ s' = [s EXCEPT !.refs = 0, !.timed = FALSE, !.got = FALSE, !.pc = "idle"]
Coroutine == Pin \/ TryPoll \/ TryIocp \/ TryUring \/ Arm \/ Reserve \/ Check
             \/ Park \/ Resume \/ After \/ Ret \/ Fin

(* ---- kernel ---- *)
Arrive == /\ Poll /\ s.st = "LIVE"
          /\ s' = [s EXCEPT !.data = TRUE, !.edge = TRUE]
Spurious == /\ s.be = "epoll" /\ s.st = "LIVE" /\ s' = [s EXCEPT !.edge = TRUE]
IocpDone == /\ s.be = "iocp" /\ s.op = "pending" /\ s' = [s EXCEPT !.op = "packet"]
OpCqe == /\ s.be = "uring" /\ s.op = "pending"
         /\ s' = [s EXCEPT !.op = "none",
                           !.pc = IF ~s.ccq \/ ~URefs THEN "fin" ELSE @]
CancelCqe == /\ s.ccq
             /\ s' = [s EXCEPT !.ccq = FALSE,
                               !.pc = IF s.op = "none" /\ @ = "uwait" THEN "fin" ELSE @]
UCancel == /\ s.pc = "uwait" /\ s.op = "pending" /\ ~s.canc   \* close or deadline
           /\ s' = [s EXCEPT !.canc = TRUE, !.ccq = TRUE]

(* ---- poller ---- *)
Harvest == /\ s.ev = None
           /\ \/ /\ Poll /\ s.edge /\ s.cookie # None
                 /\ s' = [s EXCEPT !.edge = FALSE, !.ev = s.cookie]
              \/ /\ s.op = "packet" /\ s' = [s EXCEPT !.op = "harv", !.ev = s.gen]
PinEv == /\ s.ev # None /\ ~s.pin
         /\ s' = IF s.cookie = s.ev THEN [s EXCEPT !.pin = TRUE]
                 ELSE IF GenCheck THEN [s EXCEPT !.ev = None]
                 ELSE [s EXCEPT !.pin = TRUE, !.bad = "staleevent"]
Dispatch == /\ s.pin
            /\ s' = Unblock([s EXCEPT !.pin = FALSE, !.ev = None,
                              !.op = IF @ = "harv" THEN "done" ELSE @], TRUE)
Poller == Harvest \/ PinEv \/ Dispatch

(* ---- timer ---- *)
Fire == s.timer = "armed" /\ s' = [s EXCEPT !.timer = "off", !.firing = 1]
SetMask == /\ s.firing = 1
           /\ s' = [s EXCEPT !.mask = TRUE, !.firing = 2,
                             !.bad = IF s.stale THEN "latetimer" ELSE @]
TimerWake == /\ s.firing = 2
             /\ s' = Unblock([s EXCEPT !.firing = 0, !.stale = FALSE], FALSE)
Timer == SetMask \/ TimerWake

(* ---- netSchdfdDeregister, then close(2) and fd reuse ---- *)
CloseStart == /\ s.st = "LIVE" /\ ~s.closing
              /\ s' = [s EXCEPT !.closing = TRUE, !.st = "BUSY", !.cpc = "wake"]
CloseWake == s.cpc = "wake" /\ s' = Unblock([s EXCEPT !.cpc = "drain"], FALSE)
CloseDrain == s.cpc = "drain" /\ s.refs = 0 /\ s' = [s EXCEPT !.cpc = "del"]
CloseDel == s.cpc = "del" /\ ~s.pin /\ s' = [s EXCEPT !.cookie = None, !.cpc = "os"]
CloseOs == /\ s.cpc = "os"
           /\ s' = [s EXCEPT !.cpc = "none", !.st = "FREE", !.closing = FALSE,
                     !.slot = "NOWAIT", !.data = FALSE, !.edge = FALSE,
                     !.mask = FALSE]
Reopen == /\ s.st = "FREE" /\ s.gen < MaxGen
          /\ s' = [s EXCEPT !.st = "LIVE", !.gen = @ + 1, !.cookie = s.gen + 1]
Closer == CloseWake \/ CloseDrain \/ CloseDel \/ CloseOs

Next == Coroutine \/ Arrive \/ Spurious \/ IocpDone \/ OpCqe \/ CancelCqe \/ UCancel
        \/ Poller \/ Fire \/ Timer \/ CloseStart \/ Closer \/ Reopen
Spec == Init /\ [][Next]_s
        /\ WF_s(Coroutine) /\ WF_s(Poller) /\ WF_s(Timer) /\ WF_s(Closer)
        /\ WF_s(IocpDone /\ s.canc) /\ WF_s(OpCqe) /\ WF_s(CancelCqe)

(* ---- properties ---- *)
TypeOK == /\ s.slot \in {"NOWAIT", "READY", "WAIT", "CJT"}
          /\ s.refs \in 0..1 /\ s.gen \in 0..MaxGen /\ s.firing \in 0..2
          /\ s.op \in {"none", "pending", "packet", "harv", "done"}
NoStaleEvent == s.bad # "staleevent"
SingleWake   == s.bad # "doublewake" /\ (s.slot = "CJT" <=> s.pc = "parked")
NoLateTimer  == s.bad # "latetimer"
NoFalseClose == s.bad # "falseclose"
WakeComing == s.firing # 0 \/ s.timer = "armed" \/ s.cpc = "wake"
NoLostWakeup ==
  s.pc = "parked" =>
    /\ (Poll /\ s.data) => (s.edge \/ s.ev = s.gen \/ WakeComing)
    /\ s.be = "iocp" => s.op \in {"pending", "packet", "harv"}
    /\ (s.closing /\ ~s.canc) => s.cpc = "wake"
    /\ (s.timed /\ s.mask /\ ~s.canc) => s.firing # 0
UringWaitLive == s.pc = "uwait" => (s.op = "pending" \/ s.ccq)
BufferOwned == s.pc \in {"fin", "idle"} => (s.op = "none" /\ ~s.ccq)
IocpReadyIsPacket == (s.be = "iocp" /\ s.pc = "ret" /\ s.got) => s.op = "done"
CloseAfterDrain == s.cpc \in {"del", "os"} => s.refs = 0
CloseCompletes == s.closing ~> ~s.closing
=============================================================================
