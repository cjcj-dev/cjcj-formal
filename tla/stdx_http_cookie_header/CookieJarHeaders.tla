------------------------ MODULE CookieJarHeaders ------------------------
EXTENDS Naturals, Sequences, FiniteSets
CONSTANTS Capacity, Keep, MaxValues, Fault
ASSUME /\ Capacity \in 2..3 /\ Keep \in 1..(Capacity-1)
       /\ MaxValues \in 2..3 /\ Fault \in {"none","age","mru","append"}

\* Keys stand for distinct (domain,path,name) triples after validation.
\* Separate domains here. The concrete domain quota is exercised in Python.
\* Atomic one-cookie batches, with no access-time ties. 0 denotes absent,
\* 1 expires on the next sweep, 2 survives the modeled clock horizon.
Keys == 1..(Capacity+1)
Fields == {"host","x"}
Names == {"Host","host","X","x"}
Fold(n) == IF n \in {"Host","host"} THEN "host" ELSE "x"
Values == {1,2}
\* Max-Age, Expires, expected lifetime. 3 means attribute omitted.
Inputs == {<<1,0,1>>, <<0,2,0>>, <<3,1,1>>, <<3,0,0>>, <<3,3,2>>}
Resolve(a,e) == IF a # 3 /\ Fault # "age" THEN a ELSE IF e # 3 THEN e ELSE 2
Members(s) == {s[i] : i \in DOMAIN s}
Without(s,k) == SelectSeq(s,LAMBDA i : i # k)

VARIABLES recent, ttl, oldest, expected, resolved, first, extra, present, history
Jar == <<recent,ttl,oldest,expected,resolved>>
Headers == <<first,extra,present,history>>
vars == <<Jar, Headers>>
Init ==
    /\ resolved = TRUE
    /\ recent = <<>> /\ oldest = <<>>
    /\ ttl = [k \in Keys |-> 0] /\ expected = ttl
    /\ first = [f \in Fields |-> 0]
    /\ extra = [f \in Fields |-> <<>>] /\ history = extra
    /\ present = FALSE

\* removeExcessCookies is invoked BEFORE replacement at high water.
\* An expired deletion marker never triggers capacity cleanup.
Store(k,t) ==
    LET life == Resolve(t[1],t[2])
        trim == life > 0 /\ Len(recent) >= Capacity
        base == IF ~trim THEN recent ELSE
                  IF Fault = "mru" THEN SubSeq(recent,Len(recent)-Keep+1,Len(recent))
                  ELSE SubSeq(recent,1,Keep)
        rest == Without(base,k)
        \* Independent oracle in ascending access order, using expected TTL.
        keep == IF t[3] # 0 /\ Len(oldest) = Capacity
                THEN SubSeq(oldest,Capacity-Keep+1,Capacity) ELSE oldest
        others == Without(keep,k)
    IN /\ resolved' = (life = t[3])
       /\ recent' = IF life = 0 THEN rest ELSE <<k>> \o rest
       /\ ttl' = [i \in Keys |-> IF i = k THEN life ELSE
                    IF i \in Members(base) THEN ttl[i] ELSE 0]
       /\ oldest' = IF t[3] = 0 THEN others ELSE Append(others,k)
       /\ expected' = [i \in Keys |-> IF i = k THEN t[3] ELSE
                         IF i \in Members(others) THEN expected[i] ELSE 0]
       /\ UNCHANGED Headers

Access(k) ==
    /\ ttl[k] # 0
    /\ recent' = <<k>> \o Without(recent,k)
    /\ oldest' = Append(Without(oldest,k),k)
    /\ UNCHANGED <<ttl,expected,resolved,Headers>>

Sweep ==
    /\ recent' = SelectSeq(recent,LAMBDA k : ttl[k] = 2)
    /\ ttl' = [k \in Keys |-> IF ttl[k] = 1 THEN 0 ELSE ttl[k]]
    /\ oldest' = SelectSeq(oldest,LAMBDA k : expected[k] # 1)
    /\ expected' = [k \in Keys |-> IF k \in Members(oldest') THEN 2 ELSE 0]
    /\ UNCHANGED <<resolved,Headers>>

\* Host represents a named slot with a presence bit. X represents overflow.
\* The public API ignores blank values, a stuttering step. Check a split
\* HeaderValue against a simple per-field history of accepted values.
Lookup(n) ==
    LET f == Fold(n)
    IN IF (IF f = "host" THEN present ELSE first[f] # 0)
       THEN <<first[f]>> \o extra[f] ELSE <<>>
Edit(n,op,v) ==
    LET f == Fold(n)
        more == first[f] # 0 /\ (op = "add" \/ (op = "set" /\ Fault = "append"))
        gone == op = "del"
    IN /\ IF op = "add" THEN Len(history[f]) < MaxValues ELSE TRUE
       /\ first' = [first EXCEPT ![f] = IF gone THEN 0 ELSE IF more THEN @ ELSE v]
       /\ extra' = [extra EXCEPT ![f] = IF more THEN Append(@,v) ELSE <<>>]
       /\ present' = IF f = "host" THEN ~gone ELSE present
       /\ history' = [history EXCEPT ![f] = CASE gone -> <<>>
                          [] op = "set" -> <<v>> [] OTHER -> Append(@,v)]
       /\ UNCHANGED Jar

Next == \/ \E k \in Keys, t \in Inputs : Store(k,t)
        \/ \E k \in Keys : Access(k)
        \/ Sweep
        \/ \E n \in Names, op \in {"add","set","del"}, v \in Values : Edit(n,op,v)
Spec == Init /\ [][Next]_vars

ExpiryOK == resolved
EvictionOK == /\ Len(recent) = Len(oldest)
              /\ \A i \in DOMAIN recent : recent[i] = oldest[Len(recent)+1-i]
JarOK == /\ ttl = expected
         /\ ttl \in [Keys -> 0..2]
         /\ Len(recent) <= Capacity
         /\ Cardinality(Members(recent)) = Len(recent)
         /\ Members(recent) = {k \in Keys : ttl[k] > 0}
HeadersOK == /\ present = (first["host"] # 0)
             /\ \A n \in Names : Lookup(n) = history[Fold(n)]
             /\ \A f \in Fields : /\ Len(history[f]) <= MaxValues
                                  /\ Members(history[f]) \subseteq Values
                                  /\ (first[f] = 0 => extra[f] = <<>>)
=============================================================================
