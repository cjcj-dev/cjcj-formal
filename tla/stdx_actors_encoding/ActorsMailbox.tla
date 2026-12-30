-------------------------- MODULE ActorsMailbox --------------------------
EXTENDS Naturals, Sequences, FiniteSets

\* One SequentialDispatcher, two sequential senders (1,2) and (3,4).
\* Capacity per queue is reduced from 1000. In priority mode two occupied
\* levels represent 1 and 10. Sender priorities are stable for strict FIFO.
\* Mixed priorities from one sender are a deliberate counterexample in BFS.
CONSTANT Capacity
Messages == 1..4
Previous(m) == IF m \in {2,4} THEN m - 1 ELSE 0
Outcome(m) == <<"Okay", "Exc", "Err", "Okay">>[m]
Front(s) == IF Len(s) = 0 THEN 0 ELSE Head(s)
Rest(s) == IF Len(s) = 0 THEN <<>> ELSE Tail(s)
Items(s) == {s[i] : i \in 1..Len(s)}

VARIABLES mode, life, submitted, queues, owed, permits, reserved,
          running, history, result, completed
vars == <<mode, life, submitted, queues, owed, permits, reserved,
          running, history, result, completed>>

Level(m) == IF mode = "priority" /\ m > 2 THEN 2 ELSE 1
Size == Len(queues[1]) + Len(queues[2])
Top == IF Len(queues[2]) > 0 THEN 2 ELSE 1
Idle == Len(running) = 0

Init ==
    /\ mode \in {"fifo", "priority"}
    /\ life = "open"
    /\ submitted = {}
    /\ queues = <<<<>>, <<>>>>
    /\ owed = {}
    /\ permits = 0
    /\ reserved = FALSE
    /\ running = <<>>
    /\ history = <<>>
    /\ result = [m \in Messages |-> "Pending"]
    /\ completed = [m \in Messages |-> 0]

\* post linearizes at successful add. A full queue blocks the caller.
\* Priority add publishes the item BEFORE signal. The same sender cannot
\* post again until its previous signal, even if that item already ran.
Enqueue(m) ==
    /\ life = "open" /\ m \notin submitted
    /\ Previous(m) = 0 \/ Previous(m) \in (submitted \ owed)
    /\ Len(queues[Level(m)]) < Capacity
    /\ queues' = [queues EXCEPT ![Level(m)] = Append(@, m)]
    /\ submitted' = submitted \cup {m}
    /\ owed' = IF mode = "priority" THEN owed \cup {m} ELSE owed
    /\ UNCHANGED <<mode, life, permits, reserved, running, history, result, completed>>

Signal(m) ==
    /\ m \in owed
    /\ owed' = owed \ {m}
    /\ permits' = permits + 1
    /\ UNCHANGED <<mode, life, submitted, queues, reserved, running, history, result, completed>>

\* SingleConsumerSemaphore.wait consumes one generic credit. Empty waits,
\* timer expiry/retry and result readers are stuttering observations.
Acquire ==
    /\ life = "open" /\ Idle /\ ~reserved /\ permits > 0
    /\ permits' = permits - 1
    /\ reserved' = TRUE
    /\ UNCHANGED <<mode, life, submitted, queues, owed, running, history, result, completed>>

\* Ascending scan keeps the last nonempty index. With two levels and one
\* consumer we linearize selection at the higher check. Posts after that
\* check may commute past removal of the selected lower head.
Start ==
    LET m == Front(queues[Top]) IN
    /\ life = "open" /\ Idle /\ (mode = "fifo" \/ reserved)
    /\ m # 0
    /\ queues' = [queues EXCEPT ![Top] = Rest(@)]
    /\ reserved' = FALSE
    /\ running' = Append(running, m)
    /\ history' = Append(history, m)
    /\ UNCHANGED <<mode, life, submitted, owed, permits, result, completed>>

\* ActorFuture.execute holds mtx through closure evaluation, including
\* exception/error capture. Representative outcomes do not affect dispatch.
Return ==
    LET m == Front(running) IN
    /\ ~Idle
    /\ result[m] = "Pending"
    /\ result' = [result EXCEPT ![m] = Outcome(m)]
    /\ UNCHANGED <<mode, life, submitted, queues, owed, permits, reserved,
                   running, history, completed>>

\* isReady.store(true), notifyAll and exit from this turn.
Publish ==
    LET m == Front(running) IN
    /\ ~Idle
    /\ result[m] # "Pending"
    /\ completed' = [completed EXCEPT ![m] = @ + 1]
    /\ running' = Rest(running)
    /\ UNCHANGED <<mode, life, submitted, queues, owed, permits, reserved, history, result>>

\* No public close or rejection API. Queued (this, fut.execute) tuples
\* retain the dispatcher. Once unreachable, ~init requests cancellation.
\* An already removed closure can still finish before the next loop check.
Cancel ==
    /\ life = "open" /\ Size = 0 /\ owed = {}
    /\ life' = "cancelling"
    /\ UNCHANGED <<mode, submitted, queues, owed, permits, reserved,
                   running, history, result, completed>>

Stop ==
    /\ life = "cancelling" /\ Idle
    /\ life' = "closed"
    /\ UNCHANGED <<mode, submitted, queues, owed, permits, reserved,
                   running, history, result, completed>>

Work == (\E m \in Messages : Signal(m)) \/ Acquire \/ Start \/ Return \/ Publish \/ Stop
Next == (\E m \in Messages : Enqueue(m)) \/ Work \/ Cancel
        \/ (Idle /\ Size = 0 /\ UNCHANGED vars)
\* Finite submissions, fair worker and signals, terminating handlers.
Spec == Init /\ [][Next]_vars /\ WF_vars(Work)

TypeOK ==
    /\ mode \in {"fifo", "priority"} /\ life \in {"open", "cancelling", "closed"}
    /\ submitted \subseteq Messages /\ owed \subseteq submitted
    /\ queues \in [1..2 -> Seq(Messages)]
    /\ \A i \in 1..2 : Len(queues[i]) <= Capacity
    /\ reserved \in BOOLEAN /\ permits \in 0..4
    /\ running \in Seq(Messages) /\ history \in Seq(Messages)
    /\ result \in [Messages -> {"Pending", "Okay", "Exc", "Err"}]
    /\ completed \in [Messages -> Nat]

SingleTurnIsolation == Len(running) <= 1
FifoMessageOrder ==
    \A i \in 1..Len(history) :
        LET p == Previous(history[i]) IN
        p = 0 \/ \E j \in 1..(i-1) : history[j] = p

PromiseCompletedOnce ==
    /\ Len(history) = Cardinality(Items(history))
    /\ \A m \in Messages :
        /\ completed[m] <= 1
        /\ completed[m] = 1 => result[m] = Outcome(m)
        /\ m \notin Items(history) => result[m] = "Pending"

\* Conservation is safety. Eventual publication is checked separately.
NoLostSubmittedMessage ==
    LET done == {m \in Messages : completed[m] > 0}
        active == Items(running)
    IN /\ submitted = Items(queues[1]) \cup Items(queues[2]) \cup active \cup done
       /\ Cardinality(submitted) = Size + Len(running) + Cardinality(done)
       /\ Items(history) = active \cup done
       /\ life = "closed" => submitted = done

CreditBalance ==
    /\ IF mode = "fifo"
          THEN owed = {} /\ permits = 0 /\ ~reserved /\ Len(queues[2]) = 0
          ELSE Size = permits + Cardinality(owed) + (IF reserved THEN 1 ELSE 0)
    /\ reserved => Idle
    /\ life # "open" => Size = 0 /\ owed = {}

EventualDelivery == \A m \in Messages : (m \in submitted) ~> (completed[m] = 1)
CancellationTerminates == (life = "cancelling") ~> (life = "closed")
=============================================================================
