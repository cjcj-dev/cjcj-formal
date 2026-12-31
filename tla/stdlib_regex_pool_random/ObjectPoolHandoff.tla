------------------------ MODULE ObjectPoolHandoff ------------------------
EXTENDS Naturals, Sequences, FiniteSets
CONSTANT Fault
\* Two representative shards, two slots each. The actor is a client, so
\* get and put may run on different threads. One shard per operation.
Workers == 1..2
Shards == 1..2
Slots == 1..4
First(s) == 2*s-1
Empty == 0
Writing == 1
Full == 2
Reading == 3
VARIABLES state, item, queue, client, issued
vars == <<state, item, queue, client, issued>>
C(p, i, x, b) == [pc |-> p, slot |-> i, obj |-> x, clean |-> b]
Idle == C("idle",0,0,FALSE)
Init ==
    \* Cold start or a reachable preloaded shard, including overflow.
    /\ issued \in {0,3}
    /\ item = IF issued = 0 THEN <<0,0,0,0>> ELSE <<1,2,0,0>>
    /\ state = [i \in Slots |-> IF item[i] = 0 THEN Empty ELSE Full]
    /\ queue = <<IF issued = 0 THEN <<>> ELSE <<3>>, <<>>>>
    /\ client = <<Idle,Idle>>

\* One CAS per probe. Failed primary and secondary probes are separate
\* steps. The secondary load/CAS can also miss if another client wins.
Probe(w,s,second,put) ==
    LET i == IF second THEN 2*s ELSE First(s)
        x == client[w].obj
        hit == state[i] = (IF put THEN Empty ELSE Full)
        phase == IF hit THEN (IF put THEN "write" ELSE "read")
                 ELSE IF put THEN (IF second THEN "putQ" ELSE "put2")
                      ELSE IF second THEN "getQ" ELSE "get2"
    IN /\ client[w].pc = (IF put THEN (IF second THEN "put2" ELSE "use")
                           ELSE IF second THEN "get2" ELSE "idle")
       /\ second => client[w].slot = First(s)
       /\ state' = IF hit THEN [state EXCEPT ![i] = IF put THEN Writing ELSE Reading]
                   ELSE state
       /\ client' = [client EXCEPT ![w] = C(phase,i,x,FALSE)]
       /\ UNCHANGED <<item,queue,issued>>

SlotStep(w) ==
    LET c == client[w]
        i == c.slot
    IN /\ UNCHANGED <<queue,issued>>
       /\ CASE c.pc = "write" ->
                 /\ item' = [item EXCEPT ![i] = c.obj]
                 /\ client' = [client EXCEPT ![w] = C("publish",i,0,FALSE)]
                 /\ UNCHANGED state
            [] c.pc = "publish" ->
                 /\ state' = [state EXCEPT ![i] = Full]
                 /\ client' = [client EXCEPT ![w] = Idle]
                 /\ UNCHANGED item
            [] c.pc = "read" ->
                 /\ client' = [client EXCEPT ![w] = C("release",i,item[i],FALSE)]
                 /\ item' = IF Fault = "stale" THEN item ELSE [item EXCEPT ![i] = 0]
                 /\ UNCHANGED state
            [] c.pc = "release" ->
                 /\ state' = [state EXCEPT ![i] = Empty]
                 /\ client' = [client EXCEPT ![w] = C("reset",0,c.obj,FALSE)]
                 /\ UNCHANGED item
            [] c.pc = "reset" ->
                 /\ client' = [client EXCEPT ![w] = C("use",0,c.obj,Fault # "skipReset")]
                 /\ UNCHANGED <<state,item>>
            [] OTHER -> FALSE

\* Abstract concurrent queue at its linearization points. A miss beyond
\* the three tracked identities represents a fresh get/reset/use/discard
\* whose object never enters the tracked pool.
Slow(w,s) ==
    LET c == client[w]
        q == queue[s]
        fresh == q = <<>>
        x == IF fresh THEN issued+1 ELSE Head(q)
    IN /\ c.slot = 2*s
       /\ UNCHANGED <<state,item>>
       /\ \/ /\ c.pc = "putQ"
             /\ queue' = [queue EXCEPT ![s] = Append(q,c.obj)]
             /\ client' = [client EXCEPT ![w] = Idle]
             /\ UNCHANGED issued
          \/ /\ c.pc = "getQ"
             /\ queue' = IF fresh THEN queue ELSE [queue EXCEPT ![s] = Tail(q)]
             /\ issued' = IF fresh /\ issued < 3 THEN issued+1 ELSE issued
             /\ client' = [client EXCEPT ![w] = IF x > 3 THEN Idle ELSE C("reset",0,x,FALSE)]

Next == \E w \in Workers :
    \/ SlotStep(w)
    \/ \E s \in Shards :
          \/ Slow(w,s)
          \/ \E second,put \in BOOLEAN : Probe(w,s,second,put)

\* Once a CAS succeeds, only the owner can finish this slot. Weak
\* fairness here assumes that an owner eventually executes its local steps.
Spec == Init /\ [][Next]_vars /\ (\A w \in Workers : WF_vars(SlotStep(w)))
Reclamation == \A i \in Slots :
    /\ (state[i] = Reading) ~> (state[i] = Empty)
    /\ (state[i] = Writing) ~> (state[i] = Full)

Own(i,phases) == {w \in Workers : client[w].slot = i /\ client[w].pc \in phases}
SlotProtocol ==
    \A i \in Slots :
        /\ state[i] \in Empty..Reading
        /\ Cardinality(Own(i,{"write","publish"})) = (IF state[i] = Writing THEN 1 ELSE 0)
        /\ Cardinality(Own(i,{"read","release"})) = (IF state[i] = Reading THEN 1 ELSE 0)
        /\ (item[i] # 0) <=> (state[i] = Full \/ Own(i,{"publish","read"}) # {})
ResetBeforeReuse ==
    \A w \in Workers :
        LET c == client[w] IN
        /\ (c.pc = "use" => c.clean)
        /\ (c.obj # 0) <=> (c.pc \in {"release","reset","use","put2","putQ","write"})
Conservation ==
    LET all == item \o queue[1] \o queue[2] \o <<client[1].obj,client[2].obj>>
    IN /\ issued \in 0..3
       /\ \A j \in DOMAIN all : all[j] \in 0..issued
       /\ \A x \in 1..issued : Cardinality({j \in DOMAIN all : all[j] = x}) = 1
=============================================================================
