---------------------- MODULE SpecStdlibCollections ----------------------
EXTENDS Integers, Sequences, FiniteSets, TLC
CONSTANT Fault
VARIABLES kind, x

\* Disjoint state spaces. Each transition updates concrete storage and a
\* logical oracle. Compare sets of enabled, labelled observations both ways.
Bits == 0..1
Max(a,b) == IF a > b THEN a ELSE b
DropLast(q) == SubSeq(q,1,Len(q)-1)
Grow(c,m) == Max(c + (c \div 2),m)

\* Degree six. Quotient ordered keys by rank. A root leaf or a separator
\* between two leaves suffices to exercise both rotations and root shrink.
Tree(l,r,n) == [l |-> l, r |-> r, n |-> n]
Adjust(l,r,n) ==
    IF l < 5 THEN IF r > 5 THEN Tree(l+1,r-1,n) ELSE Tree(l+1+r,-1,n)
    ELSE IF r < 5 THEN IF l > 5 THEN Tree(l-1,r+1,n) ELSE Tree(l+1+r,-1,n)
    ELSE Tree(l,r,n)
TreeStep(d,side) ==
    LET l == x.l
        r == x.r
        n == x.n+d
        dl == IF side = 0 THEN d ELSE 0
        dr == d-dl
    IN /\ n \in 0..17
       /\ IF r = -1 THEN
             x' = (IF n <= 11 THEN Tree(n,-1,n) ELSE Tree(5+dl,5+dr,n))
          ELSE /\ l+dl <= 11 /\ r+dr <= 11
               /\ x' = Adjust(l+dl,r+dr,n)
\* Rank 0-based. Crossing a leaf boundary visits the separator; from
\* the separator descend to the extreme entry of the adjacent child.
Neighbor(i,d) ==
    IF x.r = -1 THEN i+d
    ELSE IF i = x.l THEN IF d = 1 THEN x.l+1 ELSE x.l-1
    ELSE IF i = x.l-d THEN x.l
    ELSE IF i > x.l THEN (i-x.l-1+d)+x.l+1 ELSE i+d
TreeObs ==
    {<<i,Neighbor(i,d)>> : i \in 0..(x.n-1), d \in {-1,1}}
TreeSpec == {<<i,j>> \in (0..(x.n-1)) \X (-1..x.n) : i=j+1 \/ j=i+1}

\* A decoded leaf path with sparse keys; both TreeSet and TreeMap use
\* these inclusive/exclusive marks. A version mismatch precedes exhaustion.
Keys == {0,2,4}
RangeObs ==
    LET delta == IF x.inc THEN 0 ELSE 1
        limit == x.mark + x.dir*delta
    IN IF x.ver # 0 THEN {-9}
       ELSE {i \in x.keys : (i-limit)*x.dir >= 0}
RangeSpec ==
    IF x.changed THEN {-9}
    ELSE {i \in x.keys : (i=x.mark /\ x.inc) \/
            (IF x.dir=1 THEN i>x.mark ELSE i<x.mark)}

\* ArrayList storage with a distinguished unused slot, logical sequence q.
Pad(q,c) == [i \in 1..c |-> IF i<=Len(q) THEN q[i] ELSE -1]
ListAdd(v) ==
    LET n == Len(x.q)+1
        c == IF n>x.c THEN Grow(x.c,n) ELSE x.c
        buf == [i \in 1..c |-> IF i=n THEN v ELSE IF i<=x.c THEN x.buf[i] ELSE -1]
    IN /\ n<=4 /\ x'=[q |-> Append(x.q,v), c |-> c, buf |-> buf]
Compact(v) ==
    LET kept == SelectSeq(x.buf, LAMBDA i: i # v /\ i # -1)
    IN x'=[x EXCEPT !.q=SelectSeq(x.q,LAMBDA i: i # v), !.buf=Pad(kept,x.c)]
ListObs ==
    LET n == Len(x.q)
        clone == SubSeq(x.buf,1,n)
    IN {<<i,j,SubSeq(clone,i+1,j)>> : i \in 0..n, j \in 0..n}
ListSpec ==
    LET n == Len(x.q)
    IN {<<i,j,[a \in 1..(j-i) |-> x.q[a+i]]>> : i \in 0..n, j \in 0..n}
\* Only ordered endpoints yield public slices (see ListSlices below).
ListSlices(S) == {e \in S : e[1]<=e[2]}

\* ArrayDeque. Reduced minimum capacity 3. Equal head/tail after writing
\* means full; copying the suffix then the prefix must happen immediately.
Ring(q,h,t,b) == [q |-> q,h |-> h,t |-> t,b |-> b]
Push(v,front) ==
    LET c == Len(x.b)
        h == IF front THEN (x.h+c-1)%c ELSE x.h
        t == IF front THEN x.t ELSE (x.t+1)%c
        i == IF front THEN h ELSE x.t
        b == [x.b EXCEPT ![i+1]=v]
        q == IF front THEN <<v>> \o x.q ELSE Append(x.q,v)
        moved == SubSeq(b,h+1,c) \o SubSeq(b,1,t)
    IN /\ Len(q)<=3
       /\ x'=(IF h=t THEN Ring(q,0,c,Pad(moved,Grow(c,c+1))) ELSE Ring(q,h,t,b))
Pop(front) ==
    LET c == Len(x.b)
        h == IF front THEN (x.h+1)%c ELSE x.h
        t == IF front THEN x.t ELSE (x.t+c-1)%c
        i == IF front THEN x.h ELSE t
    IN /\ x.h # x.t
       /\ x'=Ring(IF front THEN Tail(x.q) ELSE DropLast(x.q),h,t,[x.b EXCEPT ![i+1]=-1])
RingSize == IF x.h>x.t THEN Len(x.b)-x.h+x.t ELSE x.t-x.h
RingObs ==
    LET shift == IF Fault=1 /\ x.h>x.t THEN 1 ELSE 0
    IN {<<i,x.b[1+((x.h+i-1+shift)%Len(x.b))]>> : i \in 1..RingSize}
RingSpec == {<<i,x.q[i]>> : i \in 1..Len(x.q)}

\* LinkedList. Node 0 stands for both list endpoints. A detached node
\* has no owner and its private stale links cannot be dereferenced.
Nodes == 1..3
At(q,i) == IF i \in DOMAIN q THEN q[i] ELSE 0
Owned == {x.q[i] : i \in DOMAIN x.q}
Insert(i,v) ==
    LET l == At(x.q,i)
        r == x.next[l]
        q == SubSeq(x.q,1,i) \o <<v>> \o SubSeq(x.q,i+1,Len(x.q))
    IN x'=[q |-> q, next |-> [x.next EXCEPT ![l]=v, ![v]=r],
           prev |-> [x.prev EXCEPT ![r]=v, ![v]=l]]
Unlink(i) ==
    LET v == x.q[i]
        l == x.prev[v]
        r == x.next[v]
    IN x'=[q |-> SelectSeq(x.q,LAMBDA j: j # v),
           next |-> [x.next EXCEPT ![l]=r, ![v]=0],
           prev |-> [x.prev EXCEPT ![r]=l, ![v]=0]]
LinkObs == {<<v,x.next[v]>> : v \in Owned \cup {0}} \cup
           {<<x.prev[v],v>> : v \in Owned \cup {0}}
LinkSpec == {<<At(x.q,i),At(x.q,i+1)>> : i \in 0..Len(x.q)}

\* Two writers compete for one stripe. Other stripes are independent.
\* p=1 inside fn, p=2 retry after reentrant migration, p=3 committed.
\* -1 denotes an unmigrated cell. Inner insert sets sibling bit 2.
View(p,owner,old,cell,calls,q) ==
    [p |-> p,owner |-> owner,old |-> old,cell |-> cell,calls |-> calls,q |-> q]
Read == IF x.cell = -1 THEN x.old ELSE x.cell
ViewStep ==
    \/ /\ x.owner=0 /\ x.p=0
       /\ x'=View(1,1,x.old,x.cell,1,x.q)
    \/ /\ x.owner=0
       /\ x'=[x EXCEPT !.owner=2]
    \/ /\ x.owner=2
       /\ x'=[x EXCEPT !.owner=0, !.cell=2+(Read%2), !.q=2+(x.q%2)]
    \/ /\ x.owner=1 /\ x.p=1
       /\ x'=View(2,0,Read,2+(Read%2),x.calls,2+(x.q%2))
    \/ /\ (x.owner=1 /\ x.p=1) \/ (x.owner=0 /\ x.p=2)
       /\ x'=View(3,0,x.old,Read-(Read%2)+1,x.calls,IF x.q>=2 THEN 3 ELSE 1)
    \/ /\ x.owner=0 /\ x.cell = -1
       /\ x'=[x EXCEPT !.cell=x.old]
ViewObs == {<<Read%2,Read \div 2,x.calls>>}
ViewSpec == {<<IF x.q \in {1,3} THEN 1 ELSE 0, IF x.q<2 THEN 0 ELSE 1,
                IF x.p=0 THEN 0 ELSE 1>>}

\* Independent red-black insertion repair reference, NOT the source tree.
\* Four orientations of a black grandparent with two consecutive red
\* descendants. Child order includes all four black-height h fringes.
RBStep ==
    /\ x.stage=0
    /\ LET a == x.path[1]
           b == x.path[2]
           c == x.path[3]
           mid == IF (a<b)=(b<c) THEN b ELSE c
           lo == IF a<mid THEN a ELSE IF b<mid THEN b ELSE c
           hi == IF a>mid THEN a ELSE IF b>mid THEN b ELSE c
       IN x'=[x EXCEPT !.path= <<mid,lo,hi>>, !.stage=1,
                !.heights= <<x.h+1,x.h+1>>, !.colors= <<0,1,1>>]
RBObs == IF x.stage=0 THEN {} ELSE {<<x.path,x.colors,x.heights>>}
RBSpec == IF x.stage=0 THEN {} ELSE {<<<<2,1,3>>,<<0,1,1>>,<<1+x.h,1+x.h>>>>}

\* Two stripes, two writers. An old writer finishes before freeze. No
\* writer can enter a frozen predecessor. Each helper claims one stripe.
\* done includes a stripe only after the copy. A failed round never detaches.
Acquire(i,t) ==
    /\ x.owner[i]=0 /\ t \notin {x.owner[j]:j \in Bits}
    /\ i \notin x.frozen
    /\ x'=[x EXCEPT !.owner[i]=t]
Release(i) ==
    /\ x.owner[i] # 0
    /\ x'=[x EXCEPT !.owner[i]=0, !.old[i]=1-@, !.q[i]=1-@]
Migrate(i) ==
    \/ /\ i \notin x.claim /\ ~x.failed
       /\ x'=[x EXCEPT !.claim=@ \cup {i}]
    \/ /\ i \in x.claim \ x.frozen /\ x.owner[i]=0
       /\ x'=[x EXCEPT !.frozen=@ \cup {i}]
    \/ /\ i \in x.frozen \ x.done
       /\ x'=[x EXCEPT !.done=@ \cup {i}, !.new[i]=x.old[i]]
    \/ /\ i \in x.claim \ x.done
       /\ x'=[x EXCEPT !.failed=TRUE]
    \/ /\ i \in x.done
       /\ x'=[x EXCEPT !.new[i]=1-@, !.q[i]=1-@]
StripeStep ==
    \/ \E i \in Bits: Release(i) \/ Migrate(i) \/ (\E t \in 1..2: Acquire(i,t))
    \/ /\ Cardinality(x.done)=2 /\ ~x.failed
       /\ x'=[x EXCEPT !.detached=TRUE]
StripeObs == {<<i, IF x.new[i] # -1 THEN x.new[i] ELSE
                   IF x.detached THEN -1 ELSE x.old[i]>> : i \in Bits}
StripeSpec == {<<i,x.q[i]>> : i \in Bits}
StripeInv ==
    /\ x.done \subseteq x.frozen /\ x.frozen \subseteq x.claim
    /\ (x.detached => x.done=Bits /\ ~x.failed)
    /\ (\A i \in x.frozen: x.owner[i]=0)
    /\ (x.owner[0]=0 \/ x.owner[0] # x.owner[1])

Init ==
    \/ /\ kind="stripes"
       /\ x=[owner |-> [i \in Bits |-> 0], claim |-> {}, frozen |-> {}, done |-> {},
             failed |-> FALSE, detached |-> FALSE, old |-> [i \in Bits |-> i],
             q |-> [i \in Bits |-> i], new |-> [i \in Bits |-> -1]]
    \/ /\ kind="tree" /\ x=Tree(0,-1,0)
    \/ /\ kind="range"
       /\ x \in [keys: SUBSET Keys, mark: -1..5, dir: {-1,1}, inc: BOOLEAN, ver: {0}, changed: {FALSE}]
    \/ /\ kind="list" /\ x=[q |-> <<>>, c |-> 0, buf |-> <<>>]
    \/ /\ kind="ring" /\ x=Ring(<<>>,0,0,<<-1,-1,-1>>)
    \/ /\ kind="link" /\ x=[q |-> <<>>,next |-> [i \in 0..3 |-> 0],prev |-> [i \in 0..3 |-> 0]]
    \/ /\ kind="view" /\ \E a \in Bits: x=View(0,0,a,-1,0,a)
    \/ /\ kind="rb"
       /\ x \in [stage: {0},h: 0..2,path: {<<3,2,1>>,<<3,1,2>>,<<1,3,2>>,<<1,2,3>>},
                  colors: {<<0,1,1>>}, heights: {<<>>}]
Next ==
    /\ UNCHANGED kind
    /\ CASE kind="stripes" -> StripeStep
         [] kind="tree" -> \E d \in {-1,1}, i \in Bits: TreeStep(d,i)
         [] kind="range" -> x'=[x EXCEPT !.ver=1, !.changed=TRUE]
         [] kind="list" -> \E v \in Bits: ListAdd(v) \/ Compact(v)
         [] kind="ring" -> \E f \in BOOLEAN: Pop(f) \/ (\E v \in Bits: Push(v,f))
         [] kind="link" -> (\E i \in DOMAIN x.q: Unlink(i)) \/
               (\E i \in 0..Len(x.q), v \in Nodes \ Owned: Insert(i,v))
         [] kind="view" -> ViewStep
         [] kind="rb" -> RBStep \/ (x.stage=1 /\ UNCHANGED x)
Representation ==
    CASE kind="stripes" -> StripeInv
      [] kind="tree" -> IF x.r = -1 THEN x.n=x.l /\ x.l \in 0..11
                        ELSE x.l \in 5..11 /\ x.r \in 5..11 /\ x.l+x.r+1=x.n
      [] kind="ring" -> RingSize=Len(x.q) /\ RingSize<Len(x.b) /\ x.h \in 0..(Len(x.b)-1)
                         /\ x.t \in 0..(Len(x.b)-1)
      [] kind="list" -> x.c>=Len(x.q) /\ x.buf=Pad(x.q,x.c)
      [] kind="link" -> Cardinality(Owned)=Len(x.q) /\
             (\A v \in Owned \cup {0}: x.prev[x.next[v]]=v /\ x.next[x.prev[v]]=v)
      [] kind="view" -> (x.p=1)=(x.owner=1) /\ x.calls<=1 /\ (x.p=2 => x.cell # -1)
      [] OTHER -> TRUE
Actual == CASE kind="stripes" -> StripeObs
            [] kind="tree" -> TreeObs
            [] kind="range" -> IF Fault=2 /\ x.changed THEN {} ELSE RangeObs
            [] kind="list" -> ListSlices(ListObs)
            [] kind="ring" -> RingObs
            [] kind="link" -> LinkObs
            [] kind="view" -> ViewObs
            [] kind="rb" -> RBObs
Legal == CASE kind="stripes" -> StripeSpec
           [] kind="tree" -> TreeSpec
           [] kind="range" -> RangeSpec
           [] kind="list" -> ListSlices(ListSpec)
           [] kind="ring" -> RingSpec
           [] kind="link" -> LinkSpec
           [] kind="view" -> ViewSpec
           [] kind="rb" -> RBSpec
Soundness == Actual \subseteq Legal
Completeness == Legal \subseteq Actual
=============================================================================
