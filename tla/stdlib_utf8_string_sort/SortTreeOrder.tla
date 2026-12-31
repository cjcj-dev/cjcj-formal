--------------------------- MODULE SortTreeOrder ---------------------------
EXTENDS Integers, Sequences, FiniteSets

(*
Four independent kernels. Item IDs are original positions, so comparing
equal keys cannot hide a stability or permutation error. Rank abstracts a
total comparator and its reverse. Runs are already sorted on entry.
Partition starts after pivot selection, with the pivot at the end. Its
optional equal-key compaction and the recursive driver are checked in Python.

TreeMap is a degree-6 B-tree. Model a root separator and two siblings after
one deletion, including the internal-node case. The child sequences denote
opaque subtrees at the same height, numbered by inorder position.
*)
CONSTANTS N, Degree, AvlKeys
VARIABLES mode, s
Ids == 1..N
Items == [i \in Ids |-> i]
Values(q) == {q[i] : i \in DOMAIN q}
Permutation(q) == Len(q) = N /\ Values(q) = Ids
Rank(a, rev, i) == IF rev THEN 2 - a[i] ELSE a[i]
Key(i) == Rank(s.a, s.rev, i)
Stable(a, rev, q) ==
    \A i, j \in DOMAIN q : i < j =>
        \/ Rank(a, rev, q[i]) < Rank(a, rev, q[j])
        \/ /\ a[q[i]] = a[q[j]]
           /\ q[i] < q[j]

MergeInit ==
    /\ mode = "merge"
    /\ \E a \in [Ids -> 0..2], rev \in BOOLEAN, k \in 1..(N-1) :
        LET l == SubSeq(Items, 1, k)
            r == SubSeq(Items, k+1, N)
        IN  /\ Stable(a, rev, l) /\ Stable(a, rev, r)
            /\ s = [a |-> a, rev |-> rev, l |-> l, r |-> r, out |-> <<>>]

TakeLeft ==
    IF s.l = <<>> THEN FALSE
    ELSE IF s.r = <<>> THEN TRUE
    ELSE Key(Head(s.l)) <= Key(Head(s.r))

Merge ==
    IF Len(s.out) = N THEN s' = s
    ELSE IF TakeLeft
         THEN s' = [s EXCEPT !.l = Tail(@), !.out = Append(@, Head(s.l))]
         ELSE s' = [s EXCEPT !.r = Tail(@), !.out = Append(@, Head(s.r))]

MergeOrder == mode = "merge" =>
    /\ Permutation(s.out \o s.l \o s.r)
    /\ Stable(s.a, s.rev, s.out \o s.l)
    /\ Stable(s.a, s.rev, s.out \o s.r)

PartInit ==
    /\ mode = "pivot"
    /\ \E a \in [Ids -> 0..2], rev \in BOOLEAN :
        s = [a |-> a, rev |-> rev, q |-> Items, b |-> 1, e |-> N-1, done |-> FALSE]

Swap(q,i,j) == [k \in DOMAIN q |-> IF k = i THEN q[j] ELSE IF k = j THEN q[i] ELSE q[k]]
Pivot == Key(N)
Part ==
    IF s.done THEN s' = s
    ELSE IF s.b < s.e THEN
        IF Key(s.q[s.b]) <= Pivot THEN s' = [s EXCEPT !.b = @ + 1]
        ELSE IF Key(s.q[s.e]) > Pivot THEN s' = [s EXCEPT !.e = @ - 1]
        ELSE s' = [s EXCEPT !.q = Swap(@,s.b,s.e), !.b = @ + 1, !.e = @ - 1]
    ELSE LET k == IF Key(s.q[s.b]) <= Pivot THEN s.b+1 ELSE s.b
         IN s' = [s EXCEPT !.q = Swap(@,k,N), !.b = k, !.e = k, !.done = TRUE]

PartitionOrder == mode = "pivot" =>
    /\ Permutation(s.q)
    /\ s.b \in Ids /\ s.e \in Ids /\ s.b <= s.e + 1
    /\ \A i \in 1..(s.b-1) : Key(s.q[i]) <= Pivot
    /\ IF s.done
       THEN /\ s.q[s.b] = N
            /\ \A i \in (s.b+1)..N : Key(s.q[i]) > Pivot
            /\ s.b - 1 < N /\ N - s.b < N
       ELSE /\ s.q[N] = N
            /\ \A i \in (s.e+1)..(N-1) : Key(s.q[i]) > Pivot

MinKeys == Degree - 1
MaxKeys == 2*Degree - 1
RangeSeq(a,b) == [i \in 1..(b-a+1) |-> i+a-1]
DropLast(q) == SubSeq(q,1,Len(q)-1)
LastItem(q) == q[Len(q)]
TreeInit ==
    /\ mode = "tree"
    /\ \E l, r \in (MinKeys-1)..MaxKeys, inner \in BOOLEAN :
        /\ (l = MinKeys-1) # (r = MinKeys-1)
        /\ s = [l |-> RangeSeq(1,l), sep |-> <<l+1>>, r |-> RangeSeq(l+2,l+r+1),
                lc |-> IF inner THEN RangeSeq(1,l+1) ELSE <<>>,
                rc |-> IF inner THEN RangeSeq(l+2,l+r+2) ELSE <<>>,
                inner |-> inner, total |-> l+r+1, done |-> FALSE]

Repair ==
    IF s.done THEN s' = s
    ELSE IF Len(s.l) > MinKeys THEN
        s' = [s EXCEPT !.l = DropLast(@), !.sep = <<LastItem(s.l)>>, !.r = s.sep \o @,
                       !.lc = IF s.inner THEN DropLast(@) ELSE @,
                       !.rc = IF s.inner THEN <<LastItem(s.lc)>> \o @ ELSE @,
                       !.done = TRUE]
    ELSE IF Len(s.r) > MinKeys THEN
        s' = [s EXCEPT !.l = @ \o s.sep, !.sep = <<Head(s.r)>>, !.r = Tail(@),
                       !.lc = IF s.inner THEN Append(@,Head(s.rc)) ELSE @,
                       !.rc = IF s.inner THEN Tail(@) ELSE @, !.done = TRUE]
    ELSE s' = [s EXCEPT !.l = @ \o s.sep \o s.r, !.r = <<>>, !.sep = <<>>,
                        !.lc = @ \o s.rc, !.rc = <<>>, !.done = TRUE]

TreeOrder == mode = "tree" =>
    /\ s.l \o s.sep \o s.r = RangeSeq(1,s.total)
    /\ IF s.inner THEN
           /\ s.lc \o s.rc = RangeSeq(1,s.total+1)
           /\ Len(s.lc) = Len(s.l)+1
           /\ Len(s.rc) = Len(s.r)+Len(s.sep)
       ELSE s.lc = <<>> /\ s.rc = <<>>
    /\ s.done => IF s.sep = <<>>
                 THEN Len(s.l) \in 1..MaxKeys /\ s.r = <<>>
                 ELSE Len(s.l) \in MinKeys..MaxKeys /\ Len(s.r) \in MinKeys..MaxKeys

\* Independent AVL reference, not an implementation claim about TreeMap.
\* Insert each key at most once, including LL, LR, RL and RR cases.
Node(k,l,r) == <<k,l,r>>
RECURSIVE Height(_), Walk(_), Balanced(_), Insert(_,_)
Height(t) ==
    IF t = <<>> THEN 0
    ELSE LET l == Height(t[2])
             r == Height(t[3])
         IN 1 + (IF l > r THEN l ELSE r)
Walk(t) ==
    IF t = <<>> THEN <<>> ELSE Walk(t[2]) \o <<t[1]>> \o Walk(t[3])
Balanced(t) ==
    IF t = <<>> THEN TRUE
    ELSE /\ Height(t[2]) - Height(t[3]) \in (-1)..1
         /\ Balanced(t[2]) /\ Balanced(t[3])
RotateLeft(t) ==
    LET p == t[3] IN Node(p[1],Node(t[1],t[2],p[2]),p[3])
RotateRight(t) ==
    LET p == t[2] IN Node(p[1],p[2],Node(t[1],p[3],t[3]))
Insert(t,x) ==
    IF t = <<>> THEN Node(x,<<>>,<<>>)
    ELSE LET k == t[1]
             l == IF x < k THEN Insert(t[2],x) ELSE t[2]
             r == IF x > k THEN Insert(t[3],x) ELSE t[3]
             d == Height(l) - Height(r)
         IN IF d > 1 THEN RotateRight(Node(k,IF x > l[1] THEN RotateLeft(l) ELSE l,r))
            ELSE IF d < -1 THEN RotateLeft(Node(k,l,IF x < r[1] THEN RotateRight(r) ELSE r))
            ELSE Node(k,l,r)
AvlInit == mode = "avl" /\ s = [tree |-> <<>>, keys |-> {}]
AvlStep ==
    IF s.keys = 1..AvlKeys THEN s' = s
    ELSE \E x \in (1..AvlKeys) \ s.keys :
        s' = [s EXCEPT !.tree = Insert(@,x), !.keys = @ \cup {x}]
AvlOrder == mode = "avl" =>
    LET q == Walk(s.tree)
    IN /\ Balanced(s.tree)
       /\ Values(q) = s.keys
       /\ \A i \in 1..(Len(q)-1) : q[i] < q[i+1]

Init == AvlInit \/ MergeInit \/ PartInit \/ TreeInit
Next == /\ UNCHANGED mode
        /\ CASE mode = "merge" -> Merge
             [] mode = "pivot" -> Part
             [] mode = "tree" -> Repair
             [] mode = "avl" -> AvlStep
=============================================================================
