------------------------- MODULE DequeListTreeOps -------------------------
EXTENDS Integers, Sequences, FiniteSets
CONSTANT Fault
VARIABLE x
\* Disjoint state spaces, with small capacities and degree 2. Zero denotes
\* an unused cell, null node or absent separator. q is a sequence oracle.
Keys == 1..4
Values == 1..2
Take(a,n) == SubSeq(a,1,n)
Drop(a,n) == SubSeq(a,n+1,Len(a))
Rev(a) == [i \in DOMAIN a |-> a[Len(a)+1-i]]
Elems(a) == {a[i] : i \in DOMAIN a}
First(a) == IF a = <<>> THEN 0 ELSE Head(a)
Last(a) == IF a = <<>> THEN 0 ELSE a[Len(a)]
Blank(n) == [i \in 0..(n-1) |-> 0]
Grow(c,need) == IF c + (c \div 2) < need THEN need ELSE c + (c \div 2)

\* ArrayQueue restricts the ring to addLast and removeFirst.
Ring == [kind |-> "ring", c |-> 3, h |-> 0, t |-> 0, a |-> Blank(3), q |-> <<>>]
Size(s) == IF s.h > s.t THEN s.c-s.h+s.t ELSE s.t-s.h
Inc(i,c) == IF i = c-1 THEN 0 ELSE i+1
Dec(i,c) == IF i = 0 THEN c-1 ELSE i-1
Resize(s,n,need) ==
    LET cap == Grow(s.c,need)
        span == s.c-s.h
        src(j) == IF s.h < s.t \/ j < span THEN s.h+j
                  ELSE IF Fault = "copy" THEN 0 ELSE j-span
    IN [s EXCEPT !.h = 0, !.t = n, !.c = cap,
        !.a = [j \in 0..(cap-1) |-> IF j < n THEN s.a[src(j)] ELSE 0]]
Push(s,v,front) ==
    LET i == IF front THEN Dec(s.h,s.c) ELSE s.t
        u == [s EXCEPT !.a[i] = v, !.h = IF front THEN i ELSE @,
                !.t = IF front THEN @ ELSE Inc(@,s.c),
                !.q = IF front THEN <<v>> \o @ ELSE Append(@,v)]
    IN IF u.h = u.t THEN Resize(u,s.c,s.c+1) ELSE u
Pop(s,front) ==
    LET i == IF front THEN s.h ELSE Dec(s.t,s.c)
    IN [s EXCEPT !.a[i] = 0, !.h = IF front THEN Inc(@,s.c) ELSE @,
         !.t = IF front THEN @ ELSE i,
         !.q = IF front THEN Tail(@) ELSE Take(@,Len(@)-1)]
RingNext ==
    \/ /\ Len(x.q) < 4
       /\ \E v \in Values, f \in BOOLEAN : x' = Push(x,v,f)
    \/ /\ x.h # x.t
       /\ \E f \in BOOLEAN : x' = Pop(x,f)
    \/ /\ x.c < 6
       /\ x' = Resize(x,Size(x),x.c+1)
    \/ x' = [x EXCEPT !.a = Blank(x.c), !.h = 0, !.t = 0, !.q = <<>>]
RingInv ==
    /\ x.c \in {3,4,6} /\ DOMAIN x.a = 0..(x.c-1)
    /\ x.h \in DOMAIN x.a /\ x.t \in DOMAIN x.a
    /\ Size(x) = Len(x.q) /\ Size(x) < x.c
    /\ \A j \in 0..(x.c-1) :
         x.a[(x.h+j) % x.c] = IF j < Len(x.q) THEN x.q[j+1] ELSE 0

Stack == [kind |-> "stack", c |-> 3, a |-> Blank(3), n |-> 0, q |-> <<>>]
StackNext ==
    \/ /\ x.n < 4
       /\ \E v \in Values :
            LET c == IF x.n = x.c THEN Grow(x.c,x.n+1) ELSE x.c
            IN x' = [x EXCEPT !.c = c, !.n = @+1, !.q = <<v>> \o @,
                 !.a = [i \in 0..(c-1) |-> IF i = x.n THEN v ELSE x.a[i]]]
    \/ /\ x.n > 0
       /\ x' = [x EXCEPT !.n = @-1, !.a[x.n-1] = 0, !.q = Tail(@)]
StackInv ==
    /\ x.n = Len(x.q) /\ x.n \in 0..x.c /\ DOMAIN x.a = 0..(x.c-1)
    /\ \A i \in DOMAIN x.a : x.a[i] = IF i < x.n THEN x.q[x.n-i] ELSE 0

\* LinkedList. Only live pointers matter after detach. A snapshot may be
\* refreshed at any time. Bound the number of changes between snapshots.
Ids == 1..3
Nil == [i \in Ids |-> 0]
List0 == [kind |-> "list", h |-> 0, t |-> 0, p |-> Nil, n |-> Nil,
          live |-> {}, q |-> <<>>, version |-> 0, stale |-> FALSE, splitOK |-> TRUE]
Links(h,t,p,n,live,q) ==
    /\ h = First(q) /\ t = Last(q)
    /\ live = Elems(q) /\ Cardinality(live) = Len(q)
    /\ \A i \in DOMAIN q :
         /\ p[q[i]] = (IF i = 1 THEN 0 ELSE q[i-1])
         /\ n[q[i]] = (IF i = Len(q) THEN 0 ELSE q[i+1])
Put(a,i,v) == IF i = 0 THEN a ELSE [a EXCEPT ![i] = v]
Link(v,f) ==
    LET a == IF f THEN 0 ELSE x.t
        b == IF f THEN x.h ELSE 0
    IN [x EXCEPT !.h = IF a = 0 THEN v ELSE @, !.t = IF b = 0 THEN v ELSE @,
        !.p = Put(Put(@,b,v),v,a), !.n = Put(Put(@,a,v),v,b),
        !.live = @ \cup {v}, !.q = IF f THEN <<v>> \o @ ELSE Append(@,v)]
Unlink(i) ==
    LET v == x.q[i]
        a == x.p[v]
        b == x.n[v]
    IN [x EXCEPT !.h = IF a = 0 THEN b ELSE @, !.t = IF b = 0 THEN a ELSE @,
        !.p = Put(@,b,a), !.n = Put(@,a,b), !.live = @ \ {v},
        !.q = Take(@,i-1) \o Drop(@,i)]
Split(i) ==
    LET v == x.q[i]
        a == x.p[v]
        suffix == Drop(x.q,i-1)
        p == Put(x.p,v,0)
        n == Put(x.n,a,0)
    IN [x EXCEPT !.h = IF a = 0 THEN 0 ELSE @, !.t = a, !.p = p, !.n = n,
       !.live = @ \ Elems(suffix), !.q = Take(@,i-1),
       !.splitOK = Links(v,x.t,p,n,Elems(suffix),suffix)]
Reverse == [x EXCEPT !.p = IF Fault = "prev" THEN @ ELSE x.n,
                     !.n = x.p, !.h = x.t, !.t = x.h, !.q = Rev(@)]
Change(s) == x' = [s EXCEPT !.version = IF Fault = "version" THEN @ ELSE @+1,
                            !.stale = TRUE]
ListNext ==
    \/ x' = [x EXCEPT !.version = 0, !.stale = FALSE]
    \/ /\ x.version < 3
       /\ \/ \E v \in Ids \ x.live, f \in BOOLEAN : Change(Link(v,f))
          \/ \E i \in DOMAIN x.q : Change(Unlink(i)) \/ Change(Split(i))
          \/ Change(Reverse)
ListInv ==
    /\ Links(x.h,x.t,x.p,x.n,x.live,x.q) /\ x.splitOK
    /\ (x.stale <=> x.version # 0)

\* B-tree of minimum degree two on four keys. At most one separator.
\* Insertion splits a full root before checking for replacement.
Leaf(a) == [l |-> a, mid |-> 0, r |-> <<>>]
Tree0 == [kind |-> "tree", b |-> Leaf(<<>>), keys |-> {}]
Ordered(b) == IF b.mid = 0 THEN b.l ELSE b.l \o <<b.mid>> \o b.r
Less(a,k) == SelectSeq(a,LAMBDA v : v < k)
More(a,k) == SelectSeq(a,LAMBDA v : v > k)
Ins(a,k) == Less(a,k) \o <<k>> \o More(a,k)
Del(a,k) == Less(a,k) \o More(a,k)
Insert(b,k) ==
    LET u == IF b.mid = 0 /\ Len(b.l) = 3
             THEN [l |-> <<b.l[1]>>, mid |-> b.l[2], r |-> <<b.l[3]>>] ELSE b
    IN IF u.mid = 0 \/ k < u.mid THEN [u EXCEPT !.l = Ins(@,k)]
       ELSE IF k = u.mid THEN u ELSE [u EXCEPT !.r = Ins(@,k)]
Repair(b) ==
    IF b.l = <<>> /\ Len(b.r) > 1 THEN
       [l |-> <<b.mid>>, mid |-> IF Fault = "rotate" THEN b.mid ELSE Head(b.r), r |-> Tail(b.r)]
    ELSE IF b.r = <<>> /\ Len(b.l) > 1 THEN
       [l |-> Take(b.l,Len(b.l)-1), mid |-> Last(b.l), r |-> <<b.mid>>]
    ELSE IF b.l = <<>> \/ b.r = <<>> THEN Leaf(Ordered(b)) ELSE b
Delete(b,k) ==
    IF b.mid = 0 THEN Leaf(Del(b.l,k))
    ELSE Repair(IF b.mid = k THEN [b EXCEPT !.mid = Last(b.l), !.l = Take(@,Len(@)-1)]
                ELSE IF k < b.mid THEN [b EXCEPT !.l = Del(@,k)]
                ELSE [b EXCEPT !.r = Del(@,k)])
TreeNext ==
    \E k \in Keys :
       \/ x' = [x EXCEPT !.b = Insert(@,k), !.keys = @ \cup {k}]
       \/ x' = [x EXCEPT !.b = Delete(@,k), !.keys = @ \ {k}]
Succ(b,k) == IF b.mid = 0 THEN First(More(b.l,k))
             ELSE IF k >= b.mid THEN First(More(b.r,k))
             ELSE First(More(b.l,k) \o <<b.mid>>)
Pred(b,k) == IF b.mid = 0 THEN Last(Less(b.l,k))
             ELSE IF k <= b.mid THEN Last(Less(b.l,k))
             ELSE Last(<<b.mid>> \o Less(b.r,k))
TreeInv ==
    LET b == x.b
        a == Ordered(b)
    IN /\ Len(b.l) <= 3 /\ Len(b.r) <= 3
       /\ IF b.mid = 0 THEN b.r = <<>> ELSE Len(b.l) > 0 /\ Len(b.r) > 0
       /\ Elems(a) = x.keys
       /\ \A i \in 2..Len(a) : a[i-1] < a[i]
       /\ \A k \in Keys :
            /\ Succ(b,k) = First(More(a,k)) /\ Pred(b,k) = Last(Less(a,k))
            /\ \A j \in Keys :
                 Elems(Less(More(a,k),j)) = {v \in x.keys : k < v /\ v < j}

Set0 == [kind |-> "set", a |-> {}, b |-> {}]
SetNext == \E k \in Keys :
    \/ x' = [x EXCEPT !.a = @ \cup {k}]
    \/ x' = [x EXCEPT !.b = @ \cup {k}]
SetInv ==
    LET a == x.a
        b == x.b
        common == {k \in a : k \in b}
        diff == {k \in a : k \notin b}
        both == {k \in Keys : k \in a \/ k \in b}
    IN /\ both = a \cup b /\ common = a \cap b /\ diff = a \ b
       /\ (a \subseteq b <=> diff = {}) /\ common \cup diff = a
       /\ Cardinality(both)+Cardinality(common) = Cardinality(a)+Cardinality(b)

Init == x \in {Ring,Stack,List0,Tree0,Set0}
Next == CASE x.kind = "ring" -> RingNext
          [] x.kind = "stack" -> StackNext
          [] x.kind = "list" -> ListNext
          [] x.kind = "tree" -> TreeNext
          [] x.kind = "set" -> SetNext
Safety == CASE x.kind = "ring" -> RingInv
            [] x.kind = "stack" -> StackInv
            [] x.kind = "list" -> ListInv
            [] x.kind = "tree" -> TreeInv
            [] x.kind = "set" -> SetInv
=============================================================================
