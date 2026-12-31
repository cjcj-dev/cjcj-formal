---------------------------- MODULE Pending -----------------------------
EXTENDS Naturals
CONSTANT Retry
\* One Take with last = 1; initially one signal, two optional increments.
\* No competing consumer: every linearization point must observe work.
VARIABLES pc, pending, sample, added, consumed
Init == /\ pc = "read" /\ pending = 1 /\ sample = 0
        /\ added = 0 /\ consumed = 0
Add == /\ added < 2
       /\ added' = added + 1 /\ pending' = pending + 1
       /\ UNCHANGED <<pc, sample, consumed>>
Read == /\ pc = "read" /\ sample' = pending
        /\ pc' = IF pending = 0 THEN "empty" ELSE "cas"
        /\ UNCHANGED <<pending, added, consumed>>
Compare == /\ pc = "cas"
           /\ IF pending = sample
              THEN /\ pending' = pending - 1 /\ consumed' = 1 /\ pc' = "taken"
              ELSE /\ pc' = IF Retry THEN "read" ELSE "empty"
                   /\ UNCHANGED <<pending, consumed>>
           /\ UNCHANGED <<sample, added>>
Next == Add \/ Read \/ Compare
Conservation == pending + consumed = 1 + added /\ consumed \in 0..1
NoFalseEmpty == pc # "empty"
=============================================================================
