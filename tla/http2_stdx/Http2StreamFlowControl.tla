---------------------- MODULE Http2StreamFlowControl ----------------------
(***************************************************************************)
(* HTTP/2 stream lifecycle, send-side flow control and pooled receive      *)
(* buffers of cangjie-stdx (HEAD 47d317e6), src/stdx/net/http.             *)
(*                                                                         *)
(* One endpoint with a request/handler coroutine per stream, ONE writer    *)
(* coroutine and ONE reader coroutine, talking to a peer that keeps its    *)
(* own ledger (peerConn) of the connection credit it has granted.          *)
(* Every DATA frame is one unit; MaxWindow stands for 2^31-1.              *)
(*                                                                         *)
(* All flags TRUE is the fixed protocol checked by the .cfg.               *)
(*   DebitBeforeWrite    server writeFrame debits remoteWindow, then       *)
(*                       writes; client parseFrame writes (and flushes),   *)
(*                       then debits                          [FIND H2-1]  *)
(*   WriterSkipsBlocked  server writeQueuedFrames skips a blocked DATA     *)
(*                       frame; client waitWindow blocks the only writer   *)
(*                                                            [FIND H2-2]  *)
(*   SettingsAtomic      apply SETTINGS_INITIAL_WINDOW_SIZE to the live    *)
(*                       streams and publish it in one critical section;   *)
(*                       HEAD publishes after streamsLock is released      *)
(*                                                            [FIND H2-3]  *)
(* The remaining flags hold at HEAD; FALSE is a negative control.          *)
(*   CheckOverflow  onWindowUpdateRead rejects a window above MaxWindow    *)
(*   CheckWindow    DATA is written only within the connection window      *)
(*   WakeOnClose    window waiters leave on RST / GOAWAY / shutdown        *)
(*   RecycleGuard   a received payload has one owner when it is recycled   *)
(*   ReopenGuard    HEADERS on a closed stream never re-open it            *)
(***************************************************************************)
EXTENDS Integers, FiniteSets

CONSTANTS NumStreams, MaxWindow, ConnInit, InitWin, NewInit, LastGoodId,
          DebitBeforeWrite, WriterSkipsBlocked, SettingsAtomic,
          CheckOverflow, CheckWindow, WakeOnClose, RecycleGuard, ReopenGuard

VARIABLES
  st,          \* stream state
  everClosed,  \* history: the stream has been closed
  buf,         \* received DATA payload: none / held / pooled
  puts,        \* history: number of ConcurrentRingPool.put calls for it
  hpc,         \* body producer: none / wait (blockForWindowUpdate) / done
  strWin,      \* stream send window (stream.remoteWindow)
  strGrant,    \* stream WINDOW_UPDATE credit received
  strSent,     \* stream credit used
  connWin,     \* connection send window (remoteWindow)
  peerConn,    \* the peer's ledger of the same window
  q,           \* DATA frames in outputQueue / responseQueue
  wpc,         \* writer: idle / parked (waitWindow) / debit
  wcur,        \* stream the writer is working on, 0 if none
  ctl,         \* our own WINDOW_UPDATE is queued behind the writer
  peerNeeds,   \* the peer cannot progress before it receives ctl
  setpc,       \* SETTINGS handling: idle / publish / done
  remoteInit,  \* remoteSettings[SettingsInitialWindowSize]
  goaway, quit, err, bad

sv == <<st, everClosed, buf, puts>>
av == <<hpc, strWin, strGrant, strSent>>
cv == <<connWin, peerConn>>
wv == <<q, wpc, wcur>>
kv == <<ctl, peerNeeds>>
ev == <<setpc, remoteInit>>
gv == <<goaway, quit, err, bad>>
vars == <<sv, av, cv, wv, kv, ev, gv>>

Streams == 1..NumStreams
Live(s) == st[s] \in {"open", "halfLocal", "halfRemote"}
Stopped(s) == st[s] = "closed" \/ quit

Init ==
  /\ st = [s \in Streams |-> "idle"]
  /\ everClosed = [s \in Streams |-> FALSE]
  /\ buf = [s \in Streams |-> "none"]
  /\ puts = [s \in Streams |-> 0]
  /\ hpc = [s \in Streams |-> "none"]
  /\ strWin = [s \in Streams |-> 0]
  /\ strGrant = [s \in Streams |-> 0]
  /\ strSent = [s \in Streams |-> 0]
  /\ connWin = ConnInit
  /\ peerConn = ConnInit
  /\ q = [s \in Streams |-> 0]
  /\ wpc = "idle"
  /\ wcur = 0
  /\ ctl = FALSE
  /\ peerNeeds = FALSE
  /\ setpc = "idle"
  /\ remoteInit = InitWin
  /\ goaway = FALSE
  /\ quit = FALSE
  /\ err = "none"
  /\ bad = FALSE

(* Close the live streams of C and drain their receive queue into the pool *)
Drains(s) == IF RecycleGuard THEN buf[s] = "held" ELSE buf[s] # "none"
CloseSet(C) ==
  LET K == {s \in C : Live(s)} IN
  /\ st' = [s \in Streams |-> IF s \in K THEN "closed" ELSE st[s]]
  /\ everClosed' = [s \in Streams |-> everClosed[s] \/ s \in K]
  /\ buf' = [s \in Streams |-> IF s \in K /\ Drains(s) THEN "pooled" ELSE buf[s]]
  /\ puts' = [s \in Streams |-> IF s \in K /\ Drains(s) THEN puts[s] + 1 ELSE puts[s]]

(* HttpClientEngine2.send: ClientStream(..) under streamsLock *)
OpenStream(s) ==
  /\ st[s] = "idle" /\ ~goaway /\ ~quit
  /\ IF s = 1 THEN TRUE ELSE st[s - 1] # "idle"
  /\ st' = [st EXCEPT ![s] = "open"]
  /\ hpc' = [hpc EXCEPT ![s] = "wait"]
  /\ strWin' = [strWin EXCEPT ![s] = remoteInit]
  /\ UNCHANGED <<everClosed, buf, puts, strGrant, strSent, cv, wv, kv, ev, gv>>

(* onSettingsRead -> setActiveStreamWindow, under streamsLock *)
SettingsApply ==
  /\ setpc = "idle" /\ ~quit
  /\ strWin' = [s \in Streams |->
                  IF Live(s) THEN strWin[s] + (NewInit - remoteInit) ELSE strWin[s]]
  /\ IF SettingsAtomic
       THEN remoteInit' = NewInit /\ setpc' = "done"
       ELSE UNCHANGED remoteInit /\ setpc' = "publish"
  /\ UNCHANGED <<sv, hpc, strGrant, strSent, cv, wv, kv, gv>>

(* onSettingsRead: remoteSettings.add(k, v), outside streamsLock *)
SettingsPublish ==
  /\ setpc = "publish"
  /\ remoteInit' = NewInit
  /\ setpc' = "done"
  /\ UNCHANGED <<sv, av, cv, wv, kv, gv>>

(* writeRequest / writeBody: enqueue one DATA frame, debit stream window *)
AppSend(s) ==
  /\ hpc[s] = "wait" /\ ~quit
  /\ st[s] \in {"open", "halfRemote"}
  /\ strWin[s] > 0
  /\ hpc' = [hpc EXCEPT ![s] = "done"]
  /\ strWin' = [strWin EXCEPT ![s] = @ - 1]
  /\ strSent' = [strSent EXCEPT ![s] = @ + 1]
  /\ q' = [q EXCEPT ![s] = 1]
  /\ UNCHANGED <<sv, strGrant, cv, wpc, wcur, kv, ev, gv>>

(* blockForWindowUpdate / waitIfWindowNegative leave on Closed or quit *)
AppLeave(s) ==
  /\ WakeOnClose /\ hpc[s] = "wait" /\ Stopped(s)
  /\ hpc' = [hpc EXCEPT ![s] = "done"]
  /\ UNCHANGED <<sv, strWin, strGrant, strSent, cv, wv, kv, ev, gv>>

WriteControl ==
  /\ wpc = "idle" /\ ctl /\ ~quit
  /\ ctl' = FALSE
  /\ peerNeeds' = FALSE
  /\ UNCHANGED <<sv, av, cv, wv, ev, gv>>

(* The frame carries END_STREAM: open -> halfLocal, halfRemote -> closed *)
WriteData(s) ==
  /\ wpc = "idle" /\ q[s] = 1 /\ Live(s) /\ ~quit
  /\ connWin > 0 \/ ~CheckWindow
  /\ st' = [st EXCEPT ![s] = IF @ = "halfRemote" THEN "closed" ELSE "halfLocal"]
  /\ everClosed' = [everClosed EXCEPT ![s] = @ \/ st[s] = "halfRemote"]
  /\ q' = [q EXCEPT ![s] = 0]
  /\ peerConn' = peerConn - 1
  /\ IF DebitBeforeWrite
       THEN connWin' = connWin - 1 /\ UNCHANGED <<wpc, wcur>>
       ELSE wpc' = "debit" /\ wcur' = s /\ UNCHANGED connWin
  /\ UNCHANGED <<buf, puts, av, kv, ev, gv>>

(* client parseFrame: remoteWindow.fetchSub after frame.writeTo *)
WriteDebit ==
  /\ wpc = "debit"
  /\ connWin' = connWin - 1
  /\ wpc' = "idle"
  /\ wcur' = 0
  /\ UNCHANGED <<sv, av, peerConn, q, kv, ev, gv>>

(* client waitWindow *)
WriterPark(s) ==
  /\ ~WriterSkipsBlocked /\ CheckWindow
  /\ wpc = "idle" /\ q[s] = 1 /\ Live(s) /\ ~quit /\ connWin <= 0
  /\ wpc' = "parked"
  /\ wcur' = s
  /\ UNCHANGED <<sv, av, cv, q, kv, ev, gv>>

WriterWake ==
  /\ wpc = "parked"
  /\ connWin > 0 \/ (WakeOnClose /\ Stopped(wcur))
  /\ wpc' = "idle"
  /\ wcur' = 0
  /\ UNCHANGED <<sv, av, cv, q, kv, ev, gv>>

DropData(s) ==
  /\ wpc = "idle" /\ q[s] = 1 /\ Stopped(s)
  /\ q' = [q EXCEPT ![s] = 0]
  /\ UNCHANGED <<sv, av, cv, wpc, wcur, kv, ev, gv>>

(* The peer's response is blocked on OUR receive window; we have consumed  *)
(* the data and queued the WINDOW_UPDATE it waits for.                     *)
PeerStall ==
  /\ ~peerNeeds /\ ~quit
  /\ peerNeeds' = TRUE
  /\ ctl' = TRUE
  /\ UNCHANGED <<sv, av, cv, wv, ev, gv>>

(* onWindowUpdateRead on the connection *)
ReadConnUpdate ==
  IF CheckOverflow /\ connWin + 1 > MaxWindow
    THEN /\ err' = "flow" /\ quit' = TRUE
         /\ CloseSet(Streams)
         /\ UNCHANGED connWin
    ELSE /\ connWin' = connWin + 1
         /\ UNCHANGED <<err, quit, sv>>

(* A conforming peer never grants beyond MaxWindow in its own ledger *)
GrantConn ==
  /\ ~quit /\ ~peerNeeds /\ peerConn < MaxWindow
  /\ peerConn' = peerConn + 1
  /\ ReadConnUpdate
  /\ UNCHANGED <<av, wv, kv, ev, goaway, bad>>

(* A misbehaving peer does *)
BadGrant ==
  /\ ~quit /\ ~bad /\ peerConn = MaxWindow
  /\ bad' = TRUE
  /\ ReadConnUpdate
  /\ UNCHANGED <<av, peerConn, wv, kv, ev, goaway>>

GrantStream(s) ==
  /\ ~quit /\ Live(s) /\ strGrant[s] = 0 /\ strWin[s] < MaxWindow
  /\ strGrant' = [strGrant EXCEPT ![s] = 1]
  /\ strWin' = [strWin EXCEPT ![s] = @ + 1]
  /\ UNCHANGED <<sv, hpc, strSent, cv, wv, kv, ev, gv>>

PeerData(s) ==
  /\ ~quit /\ st[s] \in {"open", "halfLocal"} /\ buf[s] = "none"
  /\ buf' = [buf EXCEPT ![s] = "held"]
  /\ UNCHANGED <<st, everClosed, puts, av, cv, wv, kv, ev, gv>>

PeerEnd(s) ==
  /\ ~quit /\ st[s] \in {"open", "halfLocal"}
  /\ st' = [st EXCEPT ![s] = IF @ = "open" THEN "halfRemote" ELSE "closed"]
  /\ everClosed' = [everClosed EXCEPT ![s] = @ \/ st[s] = "halfLocal"]
  /\ UNCHANGED <<buf, puts, av, cv, wv, kv, ev, gv>>

(* The user reads the body: payload copied out, recyclePayload *)
Consume(s) ==
  /\ buf[s] = "held"
  /\ buf' = [buf EXCEPT ![s] = "pooled"]
  /\ puts' = [puts EXCEPT ![s] = @ + 1]
  /\ UNCHANGED <<st, everClosed, av, cv, wv, kv, ev, gv>>

RstStream(s) ==
  /\ ~quit /\ Live(s)
  /\ CloseSet({s})
  /\ UNCHANGED <<av, cv, wv, kv, ev, gv>>

Goaway ==
  /\ ~quit /\ ~goaway
  /\ goaway' = TRUE
  /\ CloseSet({s \in Streams : s > LastGoodId})
  /\ UNCHANGED <<av, cv, wv, kv, ev, quit, err, bad>>

Shutdown ==
  /\ ~quit
  /\ quit' = TRUE
  /\ CloseSet(Streams)
  /\ UNCHANGED <<av, cv, wv, kv, ev, goaway, err, bad>>

(* HEADERS / PRIORITY_UPDATE arriving late on a closed stream *)
LateHeaders(s) ==
  /\ ~ReopenGuard /\ ~quit /\ st[s] = "closed"
  /\ st' = [st EXCEPT ![s] = "open"]
  /\ UNCHANGED <<everClosed, buf, puts, av, cv, wv, kv, ev, gv>>

Next ==
  \/ \E s \in Streams :
       \/ OpenStream(s) \/ AppSend(s) \/ AppLeave(s) \/ WriteData(s)
       \/ WriterPark(s) \/ DropData(s) \/ GrantStream(s) \/ PeerData(s)
       \/ PeerEnd(s) \/ Consume(s) \/ RstStream(s) \/ LateHeaders(s)
  \/ SettingsApply \/ SettingsPublish \/ WriteControl \/ WriteDebit
  \/ WriterWake \/ PeerStall \/ GrantConn \/ BadGrant \/ Goaway \/ Shutdown

Spec == Init /\ [][Next]_vars

---------------------------------------------------------------------------
TypeOK ==
  /\ st \in [Streams -> {"idle", "open", "halfLocal", "halfRemote", "closed"}]
  /\ buf \in [Streams -> {"none", "held", "pooled"}]
  /\ hpc \in [Streams -> {"none", "wait", "done"}]
  /\ q \in [Streams -> 0..1]
  /\ wpc \in {"idle", "parked", "debit"}
  /\ wcur \in 0..NumStreams

(* A window above 2^31-1 is never accepted silently *)
NoSilentOverflow ==
  connWin <= MaxWindow /\ \A s \in Streams : strWin[s] <= MaxWindow

(* DATA never exceeds the connection credit. (A STREAM window may be       *)
(* negative after SETTINGS, RFC 9113 6.9.2; AppSend then waits.)           *)
NoNegativeSend == connWin >= 0 /\ peerConn >= 0

(* FLOW_CONTROL_ERROR is raised only against a peer that over-granted *)
NoSpuriousFlowError == err = "flow" => bad

(* Once SETTINGS is processed every live window matches the peer's view *)
SettingsConverged ==
  setpc = "done" =>
    \A s \in Streams : Live(s) => strWin[s] = NewInit + strGrant[s] - strSent[s]

ClosedIsFinal == \A s \in Streams : everClosed[s] => st[s] = "closed"

NoDoubleRecycle == \A s \in Streams : puts[s] <= 1

(* RST / GOAWAY / shutdown releases every blocked window waiter *)
NoStrandedWaiter ==
  /\ \A s \in Streams : (hpc[s] = "wait" /\ Stopped(s)) => ENABLED AppLeave(s)
  /\ (wpc = "parked" /\ Stopped(wcur)) => ENABLED WriterWake

(* The writer never waits for a peer that waits for a frame queued behind  *)
(* that same writer                                                        *)
NoCircularWait == ~(wpc = "parked" /\ connWin <= 0 /\ ctl /\ peerNeeds)
===========================================================================
