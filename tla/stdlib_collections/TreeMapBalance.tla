------------------------- MODULE TreeMapBalance -------------------------
EXTENDS Integers, Sequences, FiniteSets

\* tree_map.cj is a B-tree (DEGREE = 6). Instantiate its algorithm at
\* minimum degree 2, so a node is a 2-, 3- or 4-node with an exact binary
\* red-black expansion. One transition is a whole public call. Parent
\* links are the recursion stack. Updates abstract away only the payload.
CONSTANT KeyLimit
VARIABLES root, size, expected
Keys == 1..KeyLimit
Node(a, c) == [a |-> a, c |-> c]
Empty == Node(<<>>, <<>>)
N(t) == Len(t.a)
Leaf(t) == Len(t.c) = 0
Prefix(s, n) == SubSeq(s, 1, n)
After(s, n) == SubSeq(s, n+1, Len(s))
Drop(s, i) == Prefix(s, i-1) \o After(s, i)
InsertAt(s, i, x) == Prefix(s, i-1) \o <<x>> \o After(s, i-1)
Rank(t, k) == 1 + Cardinality({i \in DOMAIN t.a : t.a[i] < k})
Hit(t, i, k) == IF i > N(t) THEN FALSE ELSE t.a[i] = k
Result(t, d) == [tree |-> t, delta |-> d]

SplitNode(p, i) ==
    LET t == p.c[i]
        l == Node(<<t.a[1]>>, IF Leaf(t) THEN <<>> ELSE Prefix(t.c, 2))
        r == Node(<<t.a[3]>>, After(t.c, 2))
    IN Node(InsertAt(p.a, i, t.a[2]),
            Prefix(p.c, i-1) \o <<l, r>> \o After(p.c, i))

RECURSIVE InsertEntry(_, _)
InsertEntry(t, k) ==
    LET i == Rank(t, k)
    IN IF Hit(t, i, k) THEN Result(t, 0)
       ELSE IF Leaf(t) THEN Result(Node(InsertAt(t.a, i, k), <<>>), 1)
       ELSE LET p == IF N(t.c[i]) = 3 THEN SplitNode(t, i) ELSE t
                j == Rank(p, k)
            IN IF Hit(p, j, k) THEN Result(p, 0)
               ELSE LET u == InsertEntry(p.c[j], k)
                    IN Result([p EXCEPT !.c[j] = u.tree], u.delta)

Add(t, k) ==
    InsertEntry(IF N(t) = 3 THEN SplitNode(Node(<<>>, <<t>>), 1) ELSE t, k)

\* Rotate a separator down, a sibling key up, and transfer the
\* corresponding child if the sibling is internal.
BorrowFromLeftSibling(p, i) ==
    LET l == p.c[i-1]
        t == p.c[i]
        m == IF Leaf(l) THEN 1 ELSE Len(l.c)
        x == Node(Prefix(l.a, N(l)-1), Prefix(l.c, m-1))
        y == Node(<<p.a[i-1]>> \o t.a, After(l.c, m-1) \o t.c)
    IN [p EXCEPT !.a[i-1] = l.a[N(l)], !.c[i-1] = x, !.c[i] = y]

BorrowFromRightSibling(p, i) ==
    LET t == p.c[i]
        r == p.c[i+1]
        x == Node(Append(t.a, p.a[i]), IF Leaf(r) THEN <<>> ELSE Append(t.c, r.c[1]))
        y == Node(After(r.a, 1), After(r.c, 1))
    IN [p EXCEPT !.a[i] = r.a[1], !.c[i] = x, !.c[i+1] = y]

MergeUnderflowNode(p, j) ==
    LET l == p.c[j]
        r == p.c[j+1]
        x == Node(Append(l.a, p.a[j]) \o r.a, l.c \o r.c)
    IN Node(Drop(p.a, j), Prefix(p.c, j-1) \o <<x>> \o After(p.c, j+1))

RebalanceAfterDeleteStep(p, i) ==
    IF N(p.c[i]) >= 1 THEN p
    ELSE IF i > 1 /\ N(p.c[i-1]) > 1 THEN BorrowFromLeftSibling(p, i)
    ELSE IF i <= N(p) /\ N(p.c[i+1]) > 1 THEN BorrowFromRightSibling(p, i)
    ELSE MergeUnderflowNode(p, IF i > 1 THEN i-1 ELSE i)

RECURSIVE Predecessor(_)
Predecessor(t) == IF Leaf(t) THEN t.a[N(t)] ELSE Predecessor(t.c[N(t)+1])

\* Swapping with the predecessor and erasing its old leaf position
\* is equivalent to replacing the separator and deleting that key below.
RECURSIVE DeleteEntry(_, _)
DeleteEntry(t, k) ==
    LET i == Rank(t, k)
        found == Hit(t, i, k)
    IN IF Leaf(t) THEN
           IF found THEN Result(Node(Drop(t.a, i), <<>>), -1) ELSE Result(t, 0)
       ELSE LET v == IF found THEN Predecessor(t.c[i]) ELSE k
                u == DeleteEntry(t.c[i], v)
                a == IF found THEN [t.a EXCEPT ![i] = v] ELSE t.a
                p == Node(a, [t.c EXCEPT ![i] = u.tree])
            IN Result(RebalanceAfterDeleteStep(p, i), u.delta)

Remove(t, k) ==
    LET u == DeleteEntry(t, k)
    IN IF N(u.tree) = 0 /\ ~Leaf(u.tree) THEN Result(u.tree.c[1], u.delta) ELSE u

Init == root = Empty /\ size = 0 /\ expected = {}
Apply(u, e) == root' = u.tree /\ size' = size + u.delta /\ expected' = e
Next == \E k \in Keys :
            \/ Apply(Add(root, k), expected \cup {k})
            \/ Apply(Remove(root, k), expected \ {k})

\* Audit the multiway shape before interpreting one binary node per key.
RECURSIVE Shape(_, _)
Shape(t, top) ==
    /\ N(t) \in (IF top /\ Leaf(t) THEN 0 ELSE 1)..3
    /\ Leaf(t) \/ Len(t.c) = N(t)+1
    /\ \A i \in DOMAIN t.c : Shape(t.c[i], FALSE)

Nil == [color |-> "nil"]
Bin(col, k, l, r) == [color |-> col, key |-> k, left |-> l, right |-> r]
RECURSIVE Expand(_)
Expand(t) ==
    LET child(i) == IF Leaf(t) THEN Nil ELSE Expand(t.c[i])
    IN CASE N(t) = 0 -> Nil
         [] N(t) = 1 -> Bin("B", t.a[1], child(1), child(2))
         [] OTHER -> Bin("B", t.a[2],
                         Bin("R", t.a[1], child(1), child(2)),
                         IF N(t) = 2 THEN child(3)
                         ELSE Bin("R", t.a[3], child(3), child(4)))

RECURSIVE Inorder(_), BlackHeight(_)
Inorder(b) ==
    IF b.color = "nil" THEN <<>>
    ELSE Append(Inorder(b.left), b.key) \o Inorder(b.right)
BlackHeight(b) ==
    IF b.color = "nil" THEN 0
    ELSE LET l == BlackHeight(b.left)
             r == BlackHeight(b.right)
         IN IF l < 0 \/ l # r \/
               (b.color = "R" /\ (b.left.color = "R" \/ b.right.color = "R"))
            THEN -1 ELSE l + (IF b.color = "B" THEN 1 ELSE 0)

BstOrderPreserved ==
    LET s == Inorder(Expand(root))
    IN \A i \in 2..Len(s) : s[i-1] < s[i]
RedBlackBalance ==
    /\ Shape(root, TRUE)
    /\ LET b == Expand(root) IN b.color # "R" /\ BlackHeight(b) >= 0
SizeMatchesNodeCount == size = Len(Inorder(Expand(root)))
KeySetExact ==
    LET s == Inorder(Expand(root)) IN {s[i] : i \in DOMAIN s} = expected
=============================================================================
