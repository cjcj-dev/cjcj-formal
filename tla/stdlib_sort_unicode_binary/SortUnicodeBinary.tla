------------------------ MODULE SortUnicodeBinary ------------------------
EXTENDS Integers, Sequences, FiniteSets
CONSTANT Budget
VARIABLE s
\* Independent machines share a tagged state, avoiding a Cartesian product.
\* Tags are original positions. Keys need only form a total preorder.
D == 1..4
Keys == [D -> 0..2]
Ids == <<1,2,3,4>>
Tags(a) == {a[i] : i \in DOMAIN a}
Swap(a,i,j) == [a EXCEPT ![i] = a[j], ![j] = a[i]]
Left(t,i) == t.k[t.a[i]] < t.k[1] \/ (t.eq /\ t.k[t.a[i]] = t.k[1])
PInit == { [op |-> "partition", k |-> k, a |-> Ids, eq |-> eq,
            l |-> 2, r |-> 5, done |-> FALSE] : k \in Keys, eq \in BOOLEAN }
\* partitionRight and partitionLeft. One scalar iteration, [l,r) unknown.
Partition ==
    IF s.done THEN UNCHANGED s
    ELSE IF s.l = s.r THEN s' = [s EXCEPT !.done = TRUE, !.a = Swap(@,1,s.l-1)]
    ELSE IF Left(s,s.l) THEN s' = [s EXCEPT !.l = @+1]
    ELSE IF ~Left(s,s.r-1) THEN s' = [s EXCEPT !.r = @-1]
    ELSE s' = [s EXCEPT !.l = @+1, !.r = @-1, !.a = Swap(@,s.l,s.r-1)]
PartitionOK ==
    /\ Tags(s.a) = D /\ s.l \in 2..5 /\ s.r \in s.l..5
    /\ IF s.done THEN s.l = s.r /\ s.a[s.l-1] = 1 ELSE s.a[1] = 1
    /\ \A i \in (IF s.done THEN 1..(s.l-2) ELSE 2..(s.l-1)) : Left(s,i)
    /\ \A i \in s.r..4 : ~Left(s,i)

MInit == { [op |-> "merge", k |-> k, i |-> 1, j |-> 3, out |-> <<>>] :
            k \in {x \in Keys : x[1] <= x[2] /\ x[3] <= x[4]} }
Merge ==
    IF s.i = 3 /\ s.j = 5 THEN UNCHANGED s
    ELSE IF s.j = 5 \/ (s.i < 3 /\ s.k[s.i] <= s.k[s.j])
         THEN s' = [s EXCEPT !.out = Append(@,s.i), !.i = @+1]
         ELSE s' = [s EXCEPT !.out = Append(@,s.j), !.j = @+1]
MergeOK ==
    /\ s.i \in 1..3 /\ s.j \in 3..5
    /\ Len(s.out) = s.i + s.j - 4
    /\ Tags(s.out) = 1..(s.i-1) \cup 3..(s.j-1)
    /\ \A x \in Tags(s.out), y \in D \ Tags(s.out) :
           s.k[x] < s.k[y] \/ (s.k[x] = s.k[y] /\ x < y)
    /\ \A p,q \in DOMAIN s.out :
         LET x == s.out[p]  y == s.out[q]
         IN p < q => (s.k[x] < s.k[y] \/ (s.k[x] = s.k[y] /\ x < y))

\* maybeMerge checks two triples. Only a collapsed stack may receive a run.
RECURSIVE Total(_)
Total(a) == IF a = <<>> THEN 0 ELSE Head(a) + Total(Tail(a))
Which(a,force) ==
    LET n == Len(a)
        bad == (n >= 3 /\ a[n-2] <= a[n-1] + a[n])
            \/ (n >= 4 /\ a[n-3] <= a[n-2] + a[n-1])
    IN IF n < 2 THEN 0
       ELSE IF (bad \/ force) /\ n >= 3 /\ a[n-2] < a[n] THEN n-2
       ELSE IF bad \/ force \/ a[n-1] <= a[n] THEN n-1 ELSE 0
Stack ==
    LET a == s.a
        i == Which(a,s.used = Budget)
    IN IF i > 0 THEN
          s' = [s EXCEPT !.a = SubSeq(a,1,i-1) \o <<a[i]+a[i+1]>> \o SubSeq(a,i+2,Len(a))]
       ELSE IF s.used = Budget THEN UNCHANGED s
       ELSE \E n \in 1..(Budget-s.used) :
             s' = [s EXCEPT !.used = @+n, !.a = Append(@,n)]
StackOK ==
    LET a == s.a IN
    /\ Total(a) = s.used /\ s.used \in 0..Budget
    /\ \A i \in DOMAIN a : a[i] > 0
    /\ Which(a,FALSE) = 0 =>
         /\ \A i \in 1..(Len(a)-1) : a[i] > a[i+1]
         /\ \A i \in 1..(Len(a)-2) : a[i] > a[i+1]+a[i+2]

\* First three WHITE_SPACE rows. The runner reads every real interval.
W == << <<9,13>>, <<32,32>>, <<133,133>> >>
Has(c,i) == c \in W[i][1]..W[i][2]
Search ==
    LET m == (s.l + s.r) \div 2
    IN IF s.l = s.r \/ s.hit THEN UNCHANGED s
       ELSE IF s.c < W[m][1] THEN s' = [s EXCEPT !.r = m]
       ELSE IF s.c > W[m][2] THEN s' = [s EXCEPT !.l = m+1]
       ELSE s' = [s EXCEPT !.hit = TRUE]
SearchOK ==
    /\ s.l \in 1..4 /\ s.r \in s.l..4
    /\ \A i \in 1..3 : Has(s.c,i) => i \in s.l..(s.r-1)
    /\ (s.hit \/ s.l = s.r) => (s.hit <=> (\E i \in 1..3 : Has(s.c,i)))

\* Two base-4 digits stand for bytes. Arithmetic uses a signed 3-bit result.
Weight(little,i) == IF little = (i=0) THEN 1 ELSE 4
Codec ==
    IF Len(s.a) < 2 THEN
        s' = [s EXCEPT !.a = Append(@,(s.x \div Weight(s.le,Len(s.a))) % 4)]
    ELSE IF s.i < 2 THEN
        s' = [s EXCEPT !.i = @+1, !.y = @ + s.a[s.i+1]*Weight(s.le,s.i)]
    ELSE UNCHANGED s
CodecOK == /\ s.i \in 0..2 /\ Len(s.a) <= 2
           /\ \A i \in DOMAIN s.a : s.a[i] \in 0..3
           /\ s.i = 2 => s.y = s.x
Arithmetic ==
    LET u == s.x % 8
    IN s' = [s EXCEPT !.done = TRUE, !.w = IF u >= 4 THEN u-8 ELSE u,
             !.ok = s.x \in (-4)..3, !.sat = IF s.x < -4 THEN -4 ELSE IF s.x > 3 THEN 3 ELSE s.x]
ArithmeticOK == s.done =>
    /\ s.w \in (-4)..3 /\ (s.w-s.x) % 8 = 0
    /\ s.ok = (s.x = s.w) /\ s.sat \in (-4)..3
    /\ \A z \in (-4)..3 : (s.sat-s.x)^2 <= (z-s.x)^2

\* Enumerate all nonnegative draws once, retaining the inclusive threshold.
Draw ==
    LET top == 15 - (((15 % s.u) + 1) % s.u)
        b == s.r % s.u
    IN IF s.r = 16 THEN UNCHANGED s
       ELSE IF s.r <= top THEN s' = [s EXCEPT !.r = @+1, !.hist[b] = @+1]
       ELSE s' = [s EXCEPT !.r = @+1]
DrawOK == /\ s.r \in 0..16
          /\ \A i \in 0..(s.u-1) :
                s.hist[i] = Cardinality({x \in 0..(s.r-1) :
                                     x < (16 \div s.u)*s.u /\ x % s.u = i})
          /\ s.r = 16 => (\A i \in 0..(s.u-1) : s.hist[i] = 16 \div s.u)

Init == s \in PInit \cup MInit \cup {[op |-> "stack", a |-> <<>>, used |-> 0]}
    \cup {[op |-> "search", l |-> 1, r |-> 4, hit |-> FALSE, c |-> c] : c \in 0..134}
    \cup {[op |-> "codec", x |-> x, le |-> le, a |-> <<>>, i |-> 0, y |-> 0] :
            x \in 0..15, le \in BOOLEAN}
    \cup {[op |-> "arith", x |-> x, w |-> 0, ok |-> FALSE, sat |-> 0, done |-> FALSE] :
            x \in (-12)..16}
    \cup {[op |-> "draw", u |-> u, r |-> 0, hist |-> [i \in 0..(u-1) |-> 0]] : u \in 1..15}
Next == CASE s.op = "partition" -> Partition [] s.op = "merge" -> Merge
          [] s.op = "stack" -> Stack [] s.op = "search" -> Search
          [] s.op = "codec" -> Codec [] s.op = "arith" -> Arithmetic
          [] s.op = "draw" -> Draw
Safety == CASE s.op = "partition" -> PartitionOK [] s.op = "merge" -> MergeOK
            [] s.op = "stack" -> StackOK [] s.op = "search" -> SearchOK
            [] s.op = "codec" -> CodecOK [] s.op = "arith" -> ArithmeticOK
            [] s.op = "draw" -> DrawOK
=============================================================================
