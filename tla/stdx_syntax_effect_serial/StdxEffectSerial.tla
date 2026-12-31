------------------------- MODULE StdxEffectSerial -------------------------
EXTENDS Integers, Sequences, FiniteSets
VARIABLE s
\* The four independent machines share no mutable state. Use their disjoint
\* union so TLC explores each schedule once, without unrelated interleavings.
Min(a,b) == IF a < b THEN a ELSE b
Prefix(a,n) == SubSeq(a,1,n)
Elems(a) == {a[i] : i \in DOMAIN a}

\* to_json.cj. One level of a finite tree. Positions stand for distinct
\* field names in a struct. Model a possible reversed HashMap iteration.
Atoms == {"null","bool","int","float","string"}
J(v) == CASE v="null" -> 0 [] v="bool" -> 1 [] v="int" -> 2
          [] v="float" -> 3 [] v="string" -> 4
D(v) == <<"null","bool","int","float","string">>[v+1]
SerialInit ==
    \E n \in 0..2 : \E a \in [1..n -> Atoms], obj \in BOOLEAN :
      s = [kind |-> "serial", obj |-> obj, input |-> a, wire |-> <<>>, out |-> <<>>]
SerialNext ==
    LET n == Len(s.input)
        i == Len(s.wire)+1
        j == Len(s.out)+1
    IN IF i <= n THEN
         LET pair == <<i,J(s.input[i])>>
         IN s' = [s EXCEPT !.wire = IF s.obj THEN <<pair>> \o @ ELSE Append(@,pair)]
       ELSE IF j <= n THEN
         LET pair == s.wire[j]
         IN s' = [s EXCEPT !.out = Append(@,<<pair[1],D(pair[2])>>)]
       ELSE UNCHANGED s
SerialOK ==
    /\ Len(s.out) <= Len(s.wire) /\ Len(s.wire) <= Len(s.input)
    /\ \A j \in DOMAIN s.out :
          LET k == s.out[j][1]
          IN /\ k \in DOMAIN s.input /\ s.out[j][2] = s.input[k]
             /\ s.obj \/ k = j
    /\ Cardinality({s.out[j][1] : j \in DOMAIN s.out}) = Len(s.out)

\* Frames are identified by depth (fresh, per thread). Cases in registration
\* order: first, second, extra[0], extra[1]. Command 4 falls through.
Cases == << <<1,2,3,1>>, <<2,2,3,3>>, <<3,3,3,3>> >>
Matches(d,c) == {p \in 1..(4*d) : Cases[((p-1) \div 4) + 1][((p-1)%4)+1]=c}
Owner(p) == ((p-1) \div 4) + 1
EffectInit ==
    s = [kind |-> "effect", pc |-> "start", depth |-> 0, active |-> 0,
         cmd |-> 0, pos |-> 0, uses |-> 0, rejected |-> FALSE,
         outcome |-> "none", log |-> <<>>]
EffectNext ==
    CASE s.pc = "start" ->
        \/ /\ s.depth < Len(Cases)
           /\ s' = [s EXCEPT !.depth = @+1, !.active = @+1]
        \/ \E c \in 1..4 :
             s' = [s EXCEPT !.cmd=c, !.pos=4*s.depth, !.pc="search"]
    [] s.pc = "search" ->
        IF s.pos = 0 THEN s' = [s EXCEPT !.pc="unwind", !.outcome="default"]
        ELSE IF Cases[Owner(s.pos)][((s.pos-1)%4)+1] = s.cmd
             THEN s' = [s EXCEPT !.pc="handler", !.active=Owner(s.pos)-1]
             ELSE s' = [s EXCEPT !.pos=@-1]
    \* Abstract one-shot contract associated with DoubleResumeException.
    \* An early exit can also discard the continuation without consuming it.
    [] s.pc = "handler" ->
        \/ \E r \in {"Result","Exc","Err"} :
             s' = [s EXCEPT !.pc="used", !.uses=@+1, !.outcome=r]
        \/ s' = [s EXCEPT !.pc="restore", !.outcome="exit"]
    [] s.pc = "used" ->
        \/ s' = [s EXCEPT !.pc="restore", !.rejected=TRUE]
        \/ s' = [s EXCEPT !.pc="restore"]
    [] s.pc = "restore" -> s' = [s EXCEPT !.active=s.depth, !.pc="unwind"]
    [] s.pc = "unwind" ->
        IF s.active=0 THEN UNCHANGED s
        ELSE s' = [s EXCEPT !.active=@-1, !.pc="finally"]
    [] s.pc = "finally" ->
        s' = [s EXCEPT !.log=Append(@,s.active+1), !.pc="unwind"]
EffectOK ==
    LET m == Matches(s.depth,s.cmd)
    IN /\ s.uses \in 0..1 /\ (s.rejected => s.uses=1)
       /\ (s.uses=1) = (s.outcome \in {"Result","Exc","Err"})
       /\ s.active \in 0..s.depth
       /\ (s.pc="search" => \A p \in m : p <= s.pos)
       /\ (s.outcome="default" => m={})
       /\ (s.pc \in {"handler","used","restore"} =>
              /\ s.pos \in m /\ (\A p \in m : p <= s.pos)
              /\ s.active=Owner(s.pos)-1)
       /\ (s.pc \notin {"handler","used","restore"} =>
              s.active + Len(s.log) + (IF s.pc="finally" THEN 1 ELSE 0) = s.depth)
       /\ (\A i \in DOMAIN s.log : s.log[i]=s.depth-i+1)

\* Two callers, split get/put, then an unlocked size sample followed by
\* locked release(chunk=2). A coherent size sample is assumed. The map and
\* recency list are updated separately in the model expression under one lock.
Move(k,q) == <<k>> \o SelectSeq(q,LAMBDA x: x # k)
PoolInit ==
    \E c \in 1..2, req \in [1..2 -> 1..4] :
      s = [kind |-> "pool", cap |-> c, keys |-> 1..c, q |-> [i \in 1..c |-> i],
           req |-> req, pc |-> <<"get","get">>]
PoolStep(t) ==
    LET k == s.req[t] IN
    CASE s.pc[t]="get" ->
       IF k \in s.keys THEN s' = [s EXCEPT !.q=Move(k,@), !.pc[t]="done"]
       ELSE s' = [s EXCEPT !.pc[t]="put"]
    [] s.pc[t]="put" ->
       s' = [s EXCEPT !.keys=@ \cup {k}, !.q=Move(k,@), !.pc[t]="size"]
    [] s.pc[t]="size" ->
       s' = [s EXCEPT !.pc[t]=IF Cardinality(s.keys)>s.cap THEN "release" ELSE "done"]
    [] s.pc[t]="release" ->
       LET n == Len(s.q) - Min(2,Len(s.q))
       IN s' = [s EXCEPT !.keys=@ \ Elems(SubSeq(s.q,n+1,Len(s.q))),
                         !.q=Prefix(@,n), !.pc[t]="done"]
    [] OTHER -> UNCHANGED s
PoolOK ==
    LET pending == {i \in 1..2 : s.pc[i] \in {"size","release"}}
    IN /\ Elems(s.q)=s.keys /\ Len(s.q)=Cardinality(s.keys)
       /\ Len(s.q) <= s.cap + Cardinality(pending)
       /\ (pending={} => Len(s.q) <= s.cap)

\* FuzzDataProvider. 'fix' scans the cloned slice. Width is selected
\* nondeterministically from possible lead-byte classes, including truncated
\* tails. Writes are local to the clone; no cursor movement until commit.
N == 6
FuzzInit ==
    s = [kind |-> "fuzz", pc |-> "read", off |-> 0, rem |-> N,
         peek |-> 0, used |-> 0, writes |-> {}]
FuzzNext ==
    CASE s.pc="read" ->
        \/ \E n \in -1..7, w \in {1,2,4,8} :
              IF n>=0 /\ n<=s.rem \div w
              THEN s' = [s EXCEPT !.off=@+n*w, !.rem=@-n*w]
              ELSE UNCHANGED s
        \/ \E n \in 0..2 :
              s' = [s EXCEPT !.pc="fix", !.peek=Min(s.rem,3*n)]
    [] s.pc="fix" ->
        \E w \in 1..4 :
          IF s.used+w <= s.peek
          THEN s' = [s EXCEPT !.writes=@ \cup (s.used..(s.used+w-1)), !.used=@+w]
          ELSE s' = [s EXCEPT !.pc="read", !.off=@+s.used, !.rem=@-s.used,
                              !.used=0, !.peek=0, !.writes={}]
FuzzOK ==
    /\ s.off \in 0..N /\ s.off+s.rem=N
    /\ s.used \in 0..s.peek /\ s.peek <= s.rem
    /\ s.writes \subseteq 0..(s.peek-1)

Init == SerialInit \/ EffectInit \/ PoolInit \/ FuzzInit
Next == CASE s.kind="serial" -> SerialNext
        [] s.kind="effect" -> EffectNext
        [] s.kind="pool" -> \E t \in 1..2 : PoolStep(t)
        [] s.kind="fuzz" -> FuzzNext
Safety == CASE s.kind="serial" -> SerialOK
          [] s.kind="effect" -> EffectOK
          [] s.kind="pool" -> PoolOK
          [] s.kind="fuzz" -> FuzzOK
Spec == Init /\ [][Next]_s
=============================================================================
