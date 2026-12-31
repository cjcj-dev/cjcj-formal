-------------------------- MODULE Coordinator --------------------------
EXTENDS Naturals, FiniteSets
CONSTANT Reclaim
VARIABLES pc, slot, mapped, initialized, answer
Callers == 1..2
Init == /\ pc = [i \in Callers |-> "load"]
        /\ slot = 0 /\ mapped = {} /\ initialized = {}
        /\ answer = [i \in Callers |-> 0]
Load(i) ==
    /\ pc[i] = "load"
    /\ pc' = [pc EXCEPT ![i] = IF slot = 0 THEN "map" ELSE "done"]
    /\ answer' = [answer EXCEPT ![i] = slot]
    /\ UNCHANGED <<mapped, initialized, slot>>
Map(i) ==
    /\ pc[i] = "map"
    /\ pc' = [pc EXCEPT ![i] = "init"]
    /\ mapped' = mapped \cup {i}
    /\ UNCHANGED <<answer, initialized, slot>>
OOM(i) ==
    /\ pc[i] = "map"
    /\ pc' = [pc EXCEPT ![i] = "failed"]
    /\ UNCHANGED <<answer, initialized, slot, mapped>>
Prepare(i) ==
    /\ pc[i] = "init"
    /\ initialized' = initialized \cup {i}
    /\ pc' = [pc EXCEPT ![i] = "cas"]
    /\ UNCHANGED <<mapped, answer, slot>>
Publish(i) ==
    /\ pc[i] = "cas"
    /\ slot' = IF slot = 0 THEN i ELSE slot
    /\ answer' = [answer EXCEPT ![i] = slot']
    /\ pc' = [pc EXCEPT ![i] = "done"]
    /\ mapped' = IF Reclaim /\ slot # 0 THEN mapped \ {i} ELSE mapped
    /\ UNCHANGED initialized
Next == \E i \in Callers : Load(i) \/ Map(i) \/ OOM(i) \/ Prepare(i) \/ Publish(i)
PublishedReady == slot = 0 \/ slot \in (mapped \cap initialized)
Agreement == \A i \in Callers : pc[i] = "done" => answer[i] = slot /\ slot # 0
NoOrphan == \A i \in mapped : pc[i] = "done" => i = slot
=============================================================================
