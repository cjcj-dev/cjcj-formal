----------------------- MODULE ActorFutureMailbox -----------------------
EXTENDS Naturals, Sequences, FiniteSets

\* One producer, posts numbered in arrival order. Per-lane FIFO. A remove
\* abstracts a stable priority scan. Cancellation is an external thread flag.
CONSTANT Capacity
Jobs == 1..3
Outcomes == {"Okay","Exc","Err"}
VARIABLES priority, posted, queue, pc, running, cutoff, result, ready,
          limit, expired, reply, observed
vars == <<priority,posted,queue,pc,running,cutoff,result,ready,
          limit,expired,reply,observed>>
Lane(j) == IF priority /\ j = 2 THEN 2 ELSE 1
Pending == {queue[i] : i \in DOMAIN queue}
Done == Cardinality(ready)
Cancelled == limit < 5
Init ==
    /\ priority \in BOOLEAN
    /\ posted = 0 /\ queue = <<>> /\ running = 0 /\ cutoff = 0
    /\ pc = "check" /\ limit = 5
    /\ result = [j \in Jobs |-> "Pending"] /\ ready = {}
    /\ expired = FALSE /\ reply = "wait" /\ observed = FALSE

Post ==
    /\ posted < 3
    /\ Cardinality({j \in Pending : Lane(j) = Lane(posted+1)}) < Capacity
    /\ posted' = posted+1 /\ queue' = Append(queue,posted+1)
    /\ UNCHANGED <<priority,pc,running,cutoff,result,ready,limit,expired,reply,observed>>

\* Only the loop head checks cancellation. One remove may already be under way.
Cancel ==
    /\ ~Cancelled
    /\ limit' = Done + (IF pc = "check" THEN 0 ELSE 1)
    /\ UNCHANGED <<priority,posted,queue,pc,running,cutoff,result,ready,expired,reply,observed>>
Check ==
    /\ pc = "check"
    /\ pc' = IF Cancelled THEN "stop" ELSE "remove"
    /\ UNCHANGED <<priority,posted,queue,running,cutoff,result,ready,limit,expired,reply,observed>>
PollTimeout ==
    /\ pc = "remove" /\ queue = <<>> /\ pc' = "check"
    /\ UNCHANGED <<priority,posted,queue,running,cutoff,result,ready,limit,expired,reply,observed>>
Dispatch ==
    /\ pc = "remove" /\ queue # <<>>
    /\ LET high == SelectSeq(queue,LAMBDA j : Lane(j) = 2)
           job == Head(IF high = <<>> THEN queue ELSE high)
       IN /\ running' = job /\ cutoff' = posted
          /\ queue' = SelectSeq(queue,LAMBDA j : j # job)
    /\ pc' = "run"
    /\ UNCHANGED <<priority,posted,result,ready,limit,expired,reply,observed>>
Publish ==
    /\ pc = "run"
    /\ \E outcome \in Outcomes : result' = [result EXCEPT ![running] = outcome]
    /\ ready' = ready \cup {running}
    /\ pc' = "check" /\ running' = 0 /\ cutoff' = 0
    /\ UNCHANGED <<priority,posted,queue,limit,expired,reply,observed>>

\* One positive-duration get on job 1. Expiry is distinct from resumption.
Expire ==
    /\ posted > 0 /\ reply = "wait" /\ ~expired /\ expired' = TRUE
    /\ UNCHANGED <<priority,posted,queue,pc,running,cutoff,result,ready,limit,reply,observed>>
Observe ==
    /\ posted > 0 /\ reply = "wait" /\ (expired \/ 1 \in ready)
    /\ observed' = (1 \in ready)
    /\ reply' = IF 1 \in ready THEN result[1] ELSE "timeout"
    /\ UNCHANGED <<priority,posted,queue,pc,running,cutoff,result,ready,limit,expired>>

Next == Post \/ Cancel \/ Check \/ PollTimeout \/ Dispatch \/ Publish
        \/ Expire \/ Observe \/ (pc = "stop" /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars

Conservation ==
    /\ posted \in 0..3 /\ ready \subseteq Jobs
    /\ (pc = "run") = (running # 0)
    /\ Pending \cup ready \cup ({running} \ {0}) = 1..posted
    /\ Len(queue) + Done + (IF running = 0 THEN 0 ELSE 1) = posted
    /\ \A l \in 1..2 : Cardinality({j \in Pending : Lane(j) = l}) <= Capacity
    /\ \A j \in Jobs : IF j \in ready THEN result[j] \in Outcomes
                       ELSE result[j] = "Pending"
Order ==
    /\ \A i,j \in DOMAIN queue : i < j => queue[i] < queue[j]
    /\ pc = "run" => \A j \in Pending : j <= cutoff =>
          (Lane(j) < Lane(running) \/ (Lane(j) = Lane(running) /\ running < j))
Shutdown ==
    /\ Done + (IF running = 0 THEN 0 ELSE 1) <= limit
    /\ (pc = "stop" => Cancelled)
WaitResult ==
    \/ reply = "wait"
    \/ (reply = "timeout" /\ expired /\ ~observed)
    \/ (observed /\ 1 \in ready /\ reply = result[1])
=============================================================================
