-------------------------- MODULE TlsSessionAlpn --------------------------
EXTENDS Naturals, Sequences, FiniteSets
CONSTANT Capacity, TTL
VARIABLE s
\* Independent machines, combined by disjoint union to avoid irrelevant
\* interleavings. Ages saturate at TTL, with separate tick and cleanup.
Age(a) == IF a < TTL THEN a+1 ELSE TTL

\* SessionStore: map keyed by full byte arrays. FIFO records keep a ghost
\* holder for checking lookups. Explicit remove leaves the FIFO untouched.
Keys == {<<1>>, <<1,2>>, <<2>>}
EmptyStore == [kind |-> "store", q |-> <<>>, live |-> {}, m |-> [k \in Keys |-> 0]]
Put(k,h) ==
    LET full == Len(s.q) = Capacity
        rest == IF full THEN Tail(s.q) ELSE s.q
        evicted == IF full THEN {s.q[1].key} ELSE {}
        kept == IF full THEN [s.m EXCEPT ![Head(s.q).key] = 0] ELSE s.m
    IN s' = [s EXCEPT !.q = Append(rest,[key |-> k, holder |-> h, age |-> 0]),
                      !.live = (s.live \ evicted) \cup {k},
                      !.m = [kept EXCEPT ![k] = h]]
Drain ==
    LET old == {i \in DOMAIN s.q : s.q[i].age >= TTL}
        gone == {s.q[i].key : i \in old}
    IN s' = [s EXCEPT !.q = SubSeq(s.q,Cardinality(old)+1,Len(s.q)),
                      !.live = s.live \ gone,
                      !.m = [k \in Keys |-> IF k \in gone THEN 0 ELSE s.m[k]]]
StoreStep ==
    \/ \E k \in Keys, h \in 1..2 : Put(k,h)
    \/ \E k \in Keys : s' = [s EXCEPT !.m[k] = 0, !.live = s.live \ {k}]
    \/ s' = [s EXCEPT !.q = [i \in DOMAIN s.q |-> [s.q[i] EXCEPT !.age = Age(@)]]]
    \/ Drain
    \/ s' = EmptyStore
Find(k) == s.m[k]
StoreOK == s.kind = "store" =>
    /\ Len(s.q) <= Capacity
    /\ {k \in Keys : Find(k) # 0} = s.live
    /\ \A i,j \in DOMAIN s.q : i < j => s.q[i].age >= s.q[j].age
    /\ \A k \in Keys : Find(k) # 0 =>
        \E i \in DOMAIN s.q :
            /\ s.q[i].key = k /\ s.q[i].holder = Find(k)
            /\ \A j \in DOMAIN s.q : j > i => s.q[j].key # k

\* ContextCache: immutable (role, session reference, ordered ALPN) snapshots.
\* Other fields held equal. Two server session objects have the same name.
Configs == {<<0,0,1>>, <<1,0,1>>, <<1,1,1>>, <<1,2,1>>, <<1,1,2>>}
Slots == 1..Capacity
Empty == [key |-> <<0,0,0>>, age |-> TTL]
EmptyCache == [kind |-> "cache", slot |-> [i \in Slots |-> Empty], next |-> 1]
Matches(a,b) == a[1] = b[1] /\ a[2] = b[2] /\ a[3] = b[3]
Hits(k) == {i \in Slots : s.slot[i].age < TTL /\ Matches(s.slot[i].key,k)}
\* Final locked recheck. Hits and unshared configurations do not mutate slots.
CacheStep ==
    \/ \E k \in Configs :
          IF Hits(k) = {} THEN
              s' = [s EXCEPT !.slot[s.next] = [key |-> k, age |-> 0],
                             !.next = (s.next % Capacity)+1]
          ELSE s' = s
    \/ s' = [s EXCEPT !.slot = [i \in Slots |-> [s.slot[i] EXCEPT !.age = Age(@)]]]
    \/ s' = [s EXCEPT !.slot = [i \in Slots |->
                       IF s.slot[i].age >= TTL THEN Empty ELSE s.slot[i]]]
AtOffset(n) == s.slot[1 + ((s.next-1+n) % Capacity)]
CacheOK == s.kind = "cache" =>
    /\ s.next \in Slots
    /\ \A k \in Configs :
        /\ Hits(k) = {i \in Slots : s.slot[i].key = k /\ s.slot[i].age # TTL}
        /\ Cardinality(Hits(k)) <= 1
    /\ \A i,j \in 0..(Capacity-1) : i < j => AtOffset(i).age >= AtOffset(j).age

\* ALPN inner vector. Client offers up to three names, duplicates allowed.
Names == {<<97>>, <<97,98>>, <<99>>}
Server == << <<97,98>>, <<97>> >>
Start == [kind |-> "alpn", list |-> <<>>, wire |-> <<>>, read |-> <<>>,
          pos |-> 1, phase |-> "offer", choice |-> <<>>]
Encode(p) ==
    s' = [s EXCEPT !.list = Append(@,p), !.wire = @ \o <<Len(p)>> \o p]
Decode ==
    LET n == s.wire[s.pos]
    IN s' = [s EXCEPT !.read = Append(@,SubSeq(s.wire,s.pos+1,s.pos+n)),
                      !.pos = @+1+n]
ChooseProtocol ==
    LET options == SelectSeq(Server,LAMBDA p : \E i \in DOMAIN s.read : p = s.read[i])
    IN s' = [s EXCEPT !.phase = "done",
                      !.choice = IF options = <<>> THEN <<>> ELSE Head(options)]
AlpnStep ==
    \/ /\ s.phase = "offer"
       /\ \/ Len(s.list) < 3 /\ \E p \in Names : Encode(p)
          \/ s' = [s EXCEPT !.phase = "parse"]
    \/ /\ s.phase = "parse"
       /\ IF s.pos <= Len(s.wire) THEN Decode ELSE ChooseProtocol
    \/ s.phase = "done" /\ s' = s
Framing == s.kind = "alpn" =>
    /\ s.pos \in 1..(Len(s.wire)+1)
    /\ s.read = SubSeq(s.list,1,Len(s.read))
    /\ (s.phase = "done" => s.read = s.list)
Preference == (s.kind = "alpn" /\ s.phase = "done") =>
    LET offered == {s.list[i] : i \in DOMAIN s.list}
    IN s.choice = IF Server[1] \in offered THEN Server[1]
                  ELSE IF Server[2] \in offered THEN Server[2] ELSE <<>>

Init == s \in {EmptyStore,EmptyCache,Start}
Next == CASE s.kind = "store" -> StoreStep
          [] s.kind = "cache" -> CacheStep
          [] s.kind = "alpn" -> AlpnStep
Spec == Init /\ [][Next]_s
=============================================================================
