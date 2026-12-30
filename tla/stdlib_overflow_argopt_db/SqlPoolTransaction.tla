------------------------- MODULE SqlPoolTransaction -------------------------
EXTENDS Naturals, FiniteSets, Sequences

CONSTANTS Clients, Entries, Capacity, Handles, Names
ASSUME /\ Capacity \in Nat \ {0}
       /\ Entries \subseteq Nat \ {0}
       /\ Capacity <= Cardinality(Entries)

\* Fixed capacity. Entry identities are fresh until the finite supply runs
\* out. An admitted constructor can complete on either side of Close.
VARIABLES closed, count, pending, live, idle, lease, destroys, phase, points
vars == <<closed, count, pending, live, idle, lease, destroys, phase, points>>

Items(q) == {q[i] : i \in 1..Len(q)}
Borrowed == {lease[c] : c \in Clients} \ {0}
Unused == {e \in Entries \ live : destroys[e] = 0}
Available(c) == lease[c] = 0 /\ c \notin pending
Active(c) == {h \in Handles : phase[c][h] = "Active"}
EmptyTx == [h \in Handles |-> "New"]
Retire(es) ==
    /\ live' = live \ es
    /\ count' = count - Cardinality(es)
    /\ destroys' = [e \in Entries |-> IF e \in es THEN destroys[e]+1 ELSE destroys[e]]

Init ==
    /\ closed = FALSE /\ count = 0 /\ pending = {}
    /\ live = {} /\ idle = <<>>
    /\ lease = [c \in Clients |-> 0]
    /\ destroys = [e \in Entries |-> 0]
    /\ phase = [c \in Clients |-> EmptyTx]
    /\ points = [c \in Clients |-> <<>>]

\* resource_pool.cj:187-220. Count includes constructors outside mux.
Reserve(c) ==
    /\ ~closed /\ Available(c) /\ idle = <<>> /\ count < Capacity
    /\ pending' = pending \cup {c} /\ count' = count+1
    /\ UNCHANGED <<closed, live, idle, lease, destroys, phase, points>>

Create(c) ==
    /\ c \in pending /\ pending' = pending \ {c}
    /\ \E e \in Unused :
        /\ live' = live \cup {e}
        /\ lease' = [lease EXCEPT ![c] = e]
    /\ UNCHANGED <<closed, count, idle, destroys, phase, points>>

FailCreate(c) ==
    /\ c \in pending /\ pending' = pending \ {c} /\ count' = count-1
    /\ UNCHANGED <<closed, live, idle, lease, destroys, phase, points>>

Reuse(c) ==
    /\ ~closed /\ Available(c) /\ idle # <<>>
    /\ lease' = [lease EXCEPT ![c] = Head(idle)] /\ idle' = Tail(idle)
    /\ UNCHANGED <<closed, count, pending, live, destroys, phase, points>>

\* Proxy CAS permits a single return. Client discipline requires completing
\* transactions first. An expired or invalid return goes to discard.
Release(c) ==
    /\ lease[c] # 0 /\ Active(c) = {}
    /\ lease' = [lease EXCEPT ![c] = 0]
    /\ phase' = [phase EXCEPT ![c] = EmptyTx]
    /\ UNCHANGED <<closed, pending, points>>
    /\ \/ /\ ~closed /\ idle' = Append(idle, lease[c])
          /\ UNCHANGED <<count, live, destroys>>
       \/ /\ Retire({lease[c]}) /\ UNCHANGED idle

\* Abstract timeout, age or excess idle as eviction. Queue order survives.
Evict ==
    /\ \E e \in Items(idle) :
        /\ idle' = SelectSeq(idle, LAMBDA v : v # e)
        /\ Retire({e})
    /\ UNCHANGED <<closed, pending, lease, phase, points>>

Close ==
    /\ ~closed /\ closed' = TRUE
    /\ Retire(Items(idle)) /\ idle' = <<>>
    /\ UNCHANGED <<pending, lease, phase, points>>

\* transaction.cj:151-202 is a driver contract. Each handle is single-use
\* within this lease. A single active handle owns the ordered savepoints.
PoolVars == <<closed, count, pending, live, idle, lease, destroys>>
Begin(c,h) ==
    /\ lease[c] # 0 /\ phase[c][h] = "New" /\ Active(c) = {}
    /\ phase' = [phase EXCEPT ![c][h] = "Active"]
    /\ UNCHANGED <<PoolVars, points>>

Finish(c,h) ==
    /\ h \in Active(c)
    /\ \E outcome \in {"Committed","RolledBack"} :
        phase' = [phase EXCEPT ![c][h] = outcome]
    /\ points' = [points EXCEPT ![c] = <<>>]
    /\ UNCHANGED PoolVars

Savepoints(c) ==
    /\ Active(c) # {}
    /\ UNCHANGED <<PoolVars, phase>>
    /\ \/ \E n \in Names \ Items(points[c]) :
              points' = [points EXCEPT ![c] = Append(@,n)]
       \/ \E i \in 1..Len(points[c]) :
              \* Roll back to i (keep i) or release i (drop i and later).
              \E k \in {i,i-1} :
                  points' = [points EXCEPT ![c] = SubSeq(@,1,k)]

Next ==
    \/ \E c \in Clients :
        \/ Reserve(c) \/ Create(c) \/ FailCreate(c) \/ Reuse(c) \/ Release(c)
        \/ \E h \in Handles : Begin(c,h) \/ Finish(c,h)
        \/ Savepoints(c)
    \/ Evict \/ Close
    \/ closed /\ count = 0 /\ UNCHANGED vars

Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ closed \in BOOLEAN /\ count \in Nat /\ pending \subseteq Clients
    /\ live \subseteq Entries /\ idle \in Seq(Entries)
    /\ lease \in [Clients -> Entries \cup {0}]
    /\ destroys \in [Entries -> Nat]
    /\ phase \in [Clients -> [Handles -> {"New","Active","Committed","RolledBack"}]]
    /\ points \in [Clients -> Seq(Names)]

Accounting ==
    /\ count <= Capacity
    /\ count = Cardinality(live) + Cardinality(pending)
    /\ \A c \in pending : lease[c] = 0

Ownership ==
    /\ live = Items(idle) \cup Borrowed
    /\ Items(idle) \cap Borrowed = {}
    /\ Len(idle) = Cardinality(Items(idle))
    /\ Cardinality(Borrowed) = Cardinality({c \in Clients : lease[c] # 0})

CloseSafety == closed => idle = <<>>
DiscardOnce == \A e \in Entries :
    destroys[e] <= 1 /\ (e \in live => destroys[e] = 0)

TransactionSafety == \A c \in Clients :
    /\ Cardinality(Active(c)) <= 1
    /\ lease[c] = 0 => phase[c] = EmptyTx
    /\ Active(c) = {} => points[c] = <<>>
    /\ Len(points[c]) = Cardinality(Items(points[c]))

\* After shutdown, previously reserved connections may still appear.
\* There can be no new admissions or increase in the outstanding count.
Shutdown == [][closed => (closed' /\ pending' \subseteq pending /\ count' <= count)]_vars

\* Only a proxy return can reset a terminal handle.
LegalTransition ==
    \A c \in Clients, h \in Handles :
        LET before == phase[c][h]
            after == phase'[c][h]
        IN \/ before = after
           \/ before = "New" /\ after = "Active" /\ lease[c] # 0
           \/ before = "Active" /\ after \in {"Committed","RolledBack"}
           \/ before \in {"Committed","RolledBack"} /\ after = "New" /\ lease'[c] = 0
TransactionOrder == [][LegalTransition]_vars
=============================================================================
