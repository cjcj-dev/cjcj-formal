------------------------- MODULE StdSyncPrimitives -------------------------
EXTENDS Integers, FiniteSets
CONSTANTS RestoreDepth, WriterGuard, ClampRelease
VARIABLE mode, s
vars == <<mode,s>>
T == 1..3
Zero == [i \in T |-> 0]
Depth == 2

\* ReentrantMutex and Monitor share a carrier. Successful lock and tryLock
\* have the same effect; rejected calls and invalid unlocks leave no change.
\* Native wait is assumed to release all levels, then reacquire before return.
\* owed tracks the client's outstanding locks, independently of the carrier.
MonitorInit ==
  /\ mode = "monitor"
  /\ s = [owner |-> 0, depth |-> 0, owed |-> Zero, saved |-> Zero,
          parked |-> {}, ready |-> {}]
MonitorNext ==
  \/ \E i \in T \ (s.parked \cup s.ready) :
       \/ /\ s.owner \in {0,i} /\ s.depth < Depth
          /\ s' = [s EXCEPT !.owner = i, !.depth = @+1, !.owed[i] = @+1]
       \/ /\ s.owner = i
          /\ s' = [s EXCEPT !.owner = IF s.depth = 1 THEN 0 ELSE i,
                     !.depth = @-1, !.owed[i] = @-1]
       \/ /\ s.owner = i
          /\ s' = [s EXCEPT !.owner = 0, !.depth = 0, !.saved[i] = s.depth,
                     !.parked = @ \cup {i}]
  \/ \E j \in s.parked :
       \* timeout can wake one independently; notify and notifyAll need ownership.
       \E wake \in (IF s.owner = 0 THEN {{j}} ELSE {{j},s.parked}) :
         s' = [s EXCEPT !.parked = @ \ wake, !.ready = @ \cup wake]
  \/ \E i \in s.ready :
       /\ s.owner = 0
       /\ s' = [s EXCEPT !.ready = @ \ {i}, !.owner = i, !.saved[i] = 0,
                  !.depth = IF RestoreDepth THEN s.saved[i] ELSE 1]
MutexOwnership ==
  mode = "monitor" =>
    /\ s.owner \in 0..3 /\ s.depth \in 0..Depth
    /\ (s.owner = 0) = (s.depth = 0)
    /\ s.owner \notin s.parked \cup s.ready
    /\ s.parked \cap s.ready = {}
MonitorDepth ==
  mode = "monitor" =>
    \A i \in T :
      /\ (s.saved[i] > 0) = (i \in s.parked \cup s.ready)
      /\ s.owed[i] = IF s.owner = i THEN s.depth ELSE s.saved[i]

\* ReadWriteLockImpl at successful CAS/owner boundaries. Failed CAS retries
\* stutter. Blocked writers counted for fairness only when waiting on readers.
RWInit ==
  /\ mode = "rw"
  /\ \E fair \in BOOLEAN :
       s = [fair |-> fair, r |-> Zero, shared |-> 0, w |-> 0, depth |-> 0,
            readers |-> {}, writers |-> {}, counted |-> {},
            retryR |-> {}, retryW |-> {}]
Blocked(t) == t.readers \cup t.writers
Admit(i) == s.w = i \/ (s.w = 0 /\ (s.r[i] > 0 \/ ~s.fair \/ s.counted = {}))
WakeOne(t,i) == [t EXCEPT !.writers = @ \ {i}, !.retryW = @ \cup {i}]
SignalWriter(t) ==
  IF t.writers = {} THEN s' = t ELSE \E i \in t.writers : s' = WakeOne(t,i)
Read(i) ==
  \/ /\ s.r[i] < Depth
     /\ (Admit(i) \/ (s.w = 0 /\ i \notin s.retryR))  \* tryReadLock may bypass fairness
     /\ s' = [s EXCEPT !.shared = @+1, !.r[i] = @+1, !.retryR = @ \ {i}]
  \/ /\ ~Admit(i)
     /\ s' = [s EXCEPT !.readers = @ \cup {i}, !.retryR = @ \ {i}]
  \/ /\ s.r[i] > 0
     /\ LET t == [s EXCEPT !.shared = @-1, !.r[i] = @-1]
        IN IF s.shared = 1 /\ s.w = 0 THEN SignalWriter(t) ELSE s' = t
Write(i) ==
  \/ /\ s.w = i /\ s.depth < Depth
     /\ s' = [s EXCEPT !.depth = @+1]
  \/ /\ s.w # i /\ s.r[i] = 0  \* no upgrade
     /\ IF s.w = 0 /\ (s.shared = 0 \/ ~WriterGuard)
        THEN s' = [s EXCEPT !.w = i, !.depth = 1, !.retryW = @ \ {i}, !.counted = @ \ {i}]
        ELSE s' = [s EXCEPT !.writers = @ \cup {i}, !.retryW = @ \ {i},
                    !.counted = IF s.w = 0 THEN @ \cup {i} ELSE @ \ {i}]
  \/ /\ s.w = i /\ s.depth > 1
     /\ s' = [s EXCEPT !.depth = @-1]
  \/ /\ s.w = i /\ s.depth = 1
     /\ LET t == [s EXCEPT !.depth = 0, !.w = 0]
            wake == [t EXCEPT !.readers = {}, !.retryR = @ \cup s.readers]
        IN IF s.shared > 0 THEN s' = wake
           ELSE SignalWriter(IF s.fair \/ s.writers = {} THEN wake ELSE t)
RWNext ==
  \E i \in T \ Blocked(s) :
    \/ i \notin s.retryW /\ Read(i)
    \/ i \notin s.retryR /\ Write(i)
RWExclusion ==
  mode = "rw" =>
    /\ (s.depth = 0) = (s.w = 0)
    /\ s.shared = s.r[1]+s.r[2]+s.r[3]
    /\ s.depth \in 0..Depth /\ s.r \in [T -> 0..Depth]
    /\ \A i \in T : s.r[i] > 0 => s.w \in {0,i}
WaitQueues ==
  mode = "rw" =>
    /\ s.readers \cap s.writers = {} /\ s.counted \subseteq s.writers \cup s.retryW
    /\ (s.retryR \cup s.retryW) \cap Blocked(s) = {}
    /\ s.retryR \cap s.retryW = {}
    /\ s.w \notin Blocked(s) /\ Blocked(s) # T
    /\ \A i \in Blocked(s) : s.r[i] = 0

\* Semaphore.acquire, tryAcquire, release under the monitor. Two consumers
\* and a separate releaser. A notified thread is still a waiter until it
\* resumes and rechecks the while guard (semaphore.cj:53-61).
Clients == 1..2
SemInit ==
  /\ mode = "sem"
  /\ \E n \in 0..2 :
       s = [limit |-> n, count |-> n, need |-> <<0,0>>, ready |-> {},
            waiters |-> 0]
Waiting == {i \in Clients : s.need[i] > 0}
SemNext ==
  \/ \E a \in 0..s.limit :
       s' = [s EXCEPT !.count = IF ClampRelease /\ a > s.limit - s.count
                                 THEN s.limit ELSE @+a,
                  !.ready = IF s.waiters > 0 THEN Waiting ELSE @]
  \/ \E i \in Clients \ Waiting, a \in 0..s.limit :
       IF a <= s.count THEN s' = [s EXCEPT !.count = @-a]
       ELSE s' = [s EXCEPT !.need[i] = a, !.waiters = @+1]
  \/ \E i \in s.ready :
       LET t == [s EXCEPT !.ready = @ \ {i}]
       IN IF s.count < s.need[i] THEN s' = t
          ELSE s' = [t EXCEPT !.count = @-s.need[i], !.need[i] = 0, !.waiters = @-1]
PermitBounds == mode = "sem" => s.count \in 0..s.limit
WaiterAccounting ==
  mode = "sem" =>
    /\ s.waiters = Cardinality(Waiting) /\ s.ready \subseteq Waiting
    /\ \A i \in Waiting \ s.ready : s.need[i] > s.count

Init == MonitorInit \/ RWInit \/ SemInit
Next == /\ UNCHANGED mode
        /\ CASE mode = "monitor" -> MonitorNext
             [] mode = "rw" -> RWNext
             [] mode = "sem" -> SemNext
=============================================================================
