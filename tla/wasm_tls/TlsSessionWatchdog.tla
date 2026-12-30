------------------------- MODULE TlsSessionWatchdog -------------------------
(* SessionStore bounded FIFO queue + single-timer watchdog                  *)
(* (cangjie-stdx: src/stdx/net/tls/sessions.cj).                            *)
(*                                                                          *)
(* Models put (capacity eviction + ensureWatchdog), get (hit/miss),         *)
(* monotonic clock ticks, watchdog timer firing (evictExpiredAndRearm:      *)
(* peek head, evict only age >= Timeout, clear watchdogArmed, re-arm if     *)
(* non-empty).                                                              *)
(*                                                                          *)
(* Negative controls:                                                       *)
(* - SingleWatchdog = FALSE: pre-fix unconditional Timer.after per put,     *)
(*   violating AtMostOneTimer.                                              *)
(* - CheckAgeOnPop = FALSE: pre-fix blind queue.tryRemove() on timer fire,  *)
(*   violating NoPrematureEviction.                                         *)
(* - RearmAfterEvict = FALSE: missing re-arm when queue remains non-empty,  *)
(*   violating WatchdogLive.                                                *)
(* - AtomicExpiredPop = FALSE: models the REAL AS-WRITTEN sessions.cj code  *)
(*   where queue.peek() + age check and queue.tryRemove() are unlocked and  *)
(*   split across concurrent enqueue() capacity eviction, violating         *)
(*   NoPrematureEviction (FINDING).                                         *)
EXTENDS Naturals, Sequences

CONSTANTS
  Capacity,         \* bounded queue capacity (e.g. 2)
  Timeout,          \* expiration age in ticks (e.g. 2)
  MaxTime,          \* monotonic time bound (e.g. 4)
  MaxPuts,          \* bounded total put operations (e.g. 3)
  SingleWatchdog,   \* TRUE = CAS watchdogArmed gate; FALSE = per-put Timer.after
  CheckAgeOnPop,    \* TRUE = check head.age >= Timeout; FALSE = blind tryRemove
  AtomicExpiredPop, \* TRUE = atomic peek+conditional-pop; FALSE = split peek/pop
  RearmAfterEvict   \* TRUE = re-arm after evict if queue non-empty; FALSE = omit

VARIABLES
  now,            \* monotonic clock 0..MaxTime
  nextId,         \* next session id 1..(MaxPuts + 1)
  queue,          \* FIFO sequence of [id |-> Nat, birth |-> Nat]
  sessions,       \* subset of 1..MaxPuts currently stored in ConcurrentHashMap
  armed,          \* watchdogArmed AtomicBool
  timers,         \* number of pending armed timers
  timerDue,       \* scheduled fire time of the armed timer
  wpc,            \* watchdog execution pc: "idle" | "evict" | "pop" | "rearm"
  prematureEvict  \* TRUE if watchdog ever evicted an entry with age < Timeout

vars == <<now, nextId, queue, sessions, armed, timers, timerDue, wpc, prematureEvict>>

RECURSIVE DrainExpired(_, _)
DrainExpired(q, t) ==
  IF Len(q) = 0 THEN <<>>
  ELSE IF t - Head(q).birth >= Timeout THEN DrainExpired(Tail(q), t)
  ELSE q

QueueIds(q) == { q[i].id : i \in 1..Len(q) }

Init ==
  /\ now = 0
  /\ nextId = 1
  /\ queue = <<>>
  /\ sessions = {}
  /\ armed = FALSE
  /\ timers = 0
  /\ timerDue = 0
  /\ wpc = "idle"
  /\ prematureEvict = FALSE

(* SessionStore.put + enqueue (capacity eviction if full) + ensureWatchdog. *)
Put ==
  /\ nextId <= MaxPuts
  /\ LET capEvicted == IF Len(queue) = Capacity THEN Tail(queue) ELSE queue
         q1 == Append(capEvicted, [id |-> nextId, birth |-> now])
     IN IF ~SingleWatchdog
        THEN /\ queue' = q1
             /\ sessions' = QueueIds(q1)
             /\ nextId' = nextId + 1
             /\ armed' = TRUE
             /\ timers' = timers + 1
             /\ timerDue' = IF timers = 0 \/ Head(q1).birth + Timeout < timerDue
                            THEN Head(q1).birth + Timeout
                            ELSE timerDue
             /\ UNCHANGED <<now, wpc, prematureEvict>>
        ELSE IF armed
        THEN /\ queue' = q1
             /\ sessions' = QueueIds(q1)
             /\ nextId' = nextId + 1
             /\ UNCHANGED <<now, armed, timers, timerDue, wpc, prematureEvict>>
        ELSE LET q2 == DrainExpired(q1, now)
             IN /\ queue' = q2
                /\ sessions' = QueueIds(q2)
                /\ nextId' = nextId + 1
                /\ armed' = (Len(q2) > 0)
                /\ timers' = IF Len(q2) > 0 THEN timers + 1 ELSE timers
                /\ timerDue' = IF Len(q2) > 0 THEN Head(q2).birth + Timeout ELSE 0
                /\ UNCHANGED <<now, wpc, prematureEvict>>

(* SessionStore.find / tryGetHolder lookup. *)
GetHit ==
  /\ \E k \in sessions : TRUE
  /\ UNCHANGED vars

GetMiss ==
  /\ \E k \in 1..MaxPuts : k \notin sessions
  /\ UNCHANGED vars

(* Monotonic clock advancement. *)
Tick ==
  /\ now < MaxTime
  /\ now' = now + 1
  /\ UNCHANGED <<nextId, queue, sessions, armed, timers, timerDue, wpc, prematureEvict>>

(* Armed Timer.after callback starts executing evictExpiredAndRearm. *)
TimerFire ==
  /\ timers > 0
  /\ wpc = "idle"
  /\ now >= timerDue
  /\ timers' = timers - 1
  /\ wpc' = "evict"
  /\ UNCHANGED <<now, nextId, queue, sessions, armed, timerDue, prematureEvict>>

(* Pre-fix buggy callback: blind queue.tryRemove() without age check. *)
TimerBlindPop ==
  /\ ~CheckAgeOnPop
  /\ wpc = "evict"
  /\ IF Len(queue) > 0
     THEN /\ prematureEvict' = (prematureEvict \/ (now - Head(queue).birth < Timeout))
          /\ queue' = Tail(queue)
          /\ sessions' = QueueIds(Tail(queue))
     ELSE UNCHANGED <<queue, sessions, prematureEvict>>
  /\ armed' = FALSE
  /\ wpc' = "idle"
  /\ UNCHANGED <<now, nextId, timers, timerDue>>

(* Fixed callback: atomic head age check + conditional pop. *)
TimerEvictAtomic ==
  /\ CheckAgeOnPop /\ AtomicExpiredPop
  /\ wpc = "evict"
  /\ Len(queue) > 0
  /\ now - Head(queue).birth >= Timeout
  /\ queue' = Tail(queue)
  /\ sessions' = QueueIds(Tail(queue))
  /\ UNCHANGED <<now, nextId, armed, timers, timerDue, wpc, prematureEvict>>

(* As-written sessions.cj callback: unlocked peek()+age check, then tryRemove(). *)
TimerPeekExpired ==
  /\ CheckAgeOnPop /\ ~AtomicExpiredPop
  /\ wpc = "evict"
  /\ Len(queue) > 0
  /\ now - Head(queue).birth >= Timeout
  /\ wpc' = "pop"
  /\ UNCHANGED <<now, nextId, queue, sessions, armed, timers, timerDue, prematureEvict>>

TimerPopAfterPeek ==
  /\ CheckAgeOnPop /\ ~AtomicExpiredPop
  /\ wpc = "pop"
  /\ IF Len(queue) > 0
     THEN /\ prematureEvict' = (prematureEvict \/ (now - Head(queue).birth < Timeout))
          /\ queue' = Tail(queue)
          /\ sessions' = QueueIds(Tail(queue))
     ELSE UNCHANGED <<queue, sessions, prematureEvict>>
  /\ wpc' = "evict"
  /\ UNCHANGED <<now, nextId, armed, timers, timerDue>>

(* evictExpiredAndRearm loop exits (empty or head unexpired), clears armed. *)
TimerBreak ==
  /\ CheckAgeOnPop
  /\ wpc = "evict"
  /\ (IF Len(queue) = 0 THEN TRUE ELSE now - Head(queue).birth < Timeout)
  /\ armed' = FALSE
  /\ wpc' = IF RearmAfterEvict THEN "rearm" ELSE "idle"
  /\ UNCHANGED <<now, nextId, queue, sessions, timers, timerDue, prematureEvict>>

(* Post-finally: if queue.peek().isSome() then ensureWatchdog(). *)
TimerRearm ==
  /\ wpc = "rearm"
  /\ IF Len(queue) = 0 \/ armed
     THEN /\ wpc' = "idle"
          /\ UNCHANGED <<now, nextId, queue, sessions, armed, timers, timerDue, prematureEvict>>
     ELSE LET q2 == DrainExpired(queue, now)
          IN /\ queue' = q2
             /\ sessions' = QueueIds(q2)
             /\ armed' = (Len(q2) > 0)
             /\ timers' = IF Len(q2) > 0 THEN timers + 1 ELSE timers
             /\ timerDue' = IF Len(q2) > 0 THEN Head(q2).birth + Timeout ELSE 0
             /\ wpc' = "idle"
             /\ UNCHANGED <<now, nextId, prematureEvict>>

Next ==
  \/ Put
  \/ GetHit
  \/ GetMiss
  \/ Tick
  \/ TimerFire
  \/ TimerBlindPop
  \/ TimerEvictAtomic
  \/ TimerPeekExpired
  \/ TimerPopAfterPeek
  \/ TimerBreak
  \/ TimerRearm

Spec == Init /\ [][Next]_vars

(* ---- Safety Invariants ----------------------------------------------------- *)
(* At most 1 armed watchdog timer at any time (and none pending mid-evict).     *)
AtMostOneTimer ==
  timers <= 1 /\ (wpc \in {"evict", "pop"} => timers = 0)

(* No unexpired session is ever evicted by the watchdog.                        *)
NoPrematureEviction ==
  ~prematureEvict

(* Whenever the store is non-empty and no timer is executing, watchdog is armed.*)
WatchdogLive ==
  (Len(queue) > 0 /\ wpc = "idle") => (armed /\ timers = 1)
=============================================================================
