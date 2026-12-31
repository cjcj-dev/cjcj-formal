------------------------ MODULE SqlPoolTxLifecycle ------------------------
EXTENDS Naturals, FiniteSets

(*
  ResourcePool with fixed limits. Slots are entry identities, with a spare
  for a destructor still running after entryCount--. Queue order is hidden.
  Close abstracts the idle drain. A sweep is a complete quiescent timer pass.
  An acquire already reserved can finish across close. Failed requests, proxy
  CAS retries and waits with no effect stutter. See the companion BFS for
  source counterexamples outside the well-disciplined caller contract.

  Transaction is an interface. Model successful driver operations with one
  savepoint. The two independent outcome sets remember the current epoch
  until the next begin or return. Callers finish transactions before return.
*)
CONSTANTS Slots, MaxOpen, MaxIdle
ASSUME /\ MaxOpen \in 1..Cardinality(Slots)
       /\ MaxIdle \in Nat
VARIABLES phase, count, closed, swept, committed, rolled
vars == <<phase, count, closed, swept, committed, rolled>>

Phases == {"free","reserved","out","tx","saved","idle","old","destroy"}
At(p) == {i \in Slots : phase[i] = p}
Idle == At("idle") \cup At("old")
Live == Slots \ (At("free") \cup At("destroy"))
Active == At("tx") \cup At("saved")

Init ==
    /\ phase = [i \in Slots |-> "free"]
    /\ count = 0 /\ closed = FALSE /\ swept = TRUE
    /\ committed = {} /\ rolled = {}

Move(i,p) == phase' = [phase EXCEPT ![i] = p]
Forget(i) == /\ committed' = committed \ {i}
             /\ rolled' = rolled \ {i}

Reserve(i) ==
    /\ ~closed /\ Idle = {} /\ count < MaxOpen /\ phase[i] = "free"
    /\ Move(i,"reserved") /\ count' = count + 1
    /\ UNCHANGED <<closed,swept,committed,rolled>>

Create(i,ok) ==
    /\ phase[i] = "reserved"
    /\ Move(i, IF ok THEN "out" ELSE "free")
    /\ count' = IF ok THEN count ELSE count - 1
    /\ UNCHANGED <<closed,swept,committed,rolled>>

Checkout(i) ==
    /\ ~closed /\ i \in Idle /\ Move(i,"out")
    /\ UNCHANGED <<count,closed,swept,committed,rolled>>

Begin(i) ==
    /\ phase[i] = "out" /\ Move(i,"tx") /\ Forget(i)
    /\ UNCHANGED <<count,closed,swept>>

Savepoint(i) ==
    /\ \/ /\ phase[i] = "tx" /\ Move(i,"saved")
       \/ /\ phase[i] = "saved" /\ Move(i,"tx")
    /\ UNCHANGED <<count,closed,swept,committed,rolled>>

Finish(i,isCommit) ==
    /\ i \in Active /\ Move(i,"out")
    /\ committed' = IF isCommit THEN committed \cup {i} ELSE committed
    /\ rolled' = IF isCommit THEN rolled ELSE rolled \cup {i}
    /\ UNCHANGED <<count,closed,swept>>

ReturnEntry(i,valid) ==
    /\ phase[i] = "out" /\ Forget(i)
    /\ IF closed \/ ~valid
          THEN /\ Move(i,"destroy") /\ count' = count - 1 /\ UNCHANGED swept
          ELSE /\ Move(i,"idle") /\ UNCHANGED count /\ swept' = FALSE
    /\ UNCHANGED closed

Age(i) ==
    /\ phase[i] = "idle" /\ Move(i,"old")
    /\ UNCHANGED <<count,closed,swept,committed,rolled>>

Destroy(i) ==
    /\ phase[i] = "destroy" /\ Move(i,"free")
    /\ UNCHANGED <<count,closed,swept,committed,rolled>>

Drain(victims) ==
    /\ phase' = [i \in Slots |-> IF i \in victims THEN "destroy" ELSE phase[i]]
    /\ count' = count - Cardinality(victims)
    /\ swept' = TRUE /\ UNCHANGED <<committed,rolled>>

Min2(x,y) == IF x < y THEN x ELSE y

Sweep ==
    /\ ~closed /\ UNCHANGED closed
    /\ \E kept \in SUBSET At("idle") :
         /\ Cardinality(kept) = Min2(Cardinality(At("idle")),MaxIdle)
         /\ Drain(Idle \ kept)

ClosePool == /\ ~closed /\ closed' = TRUE /\ Drain(Idle)

Next ==
    \/ ClosePool \/ Sweep
    \/ \E i \in Slots :
        \/ Reserve(i) \/ Checkout(i) \/ Age(i) \/ Destroy(i)
        \/ Begin(i) \/ Savepoint(i)
        \/ \E b \in BOOLEAN : Create(i,b) \/ ReturnEntry(i,b) \/ Finish(i,b)
    \/ /\ closed /\ At("free") = Slots /\ UNCHANGED vars

TypeOK == /\ phase \in [Slots -> Phases] /\ count \in Nat
          /\ closed \in BOOLEAN /\ swept \in BOOLEAN
          /\ committed \subseteq Slots /\ rolled \subseteq Slots
Accounting == count = Cardinality(Live)
OpenBound == count <= MaxOpen
IdleBound == swept => Cardinality(Idle) <= MaxIdle
ClosedDrain == closed => Idle = {}
ClosedMonotone == [][closed => (closed' /\ count' <= count)]_vars
TxExclusive == committed \cap rolled = {}
TxOwnership == (committed \cup rolled) \subseteq At("out")
=============================================================================
