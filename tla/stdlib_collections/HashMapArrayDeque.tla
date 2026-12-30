----------------------- MODULE HashMapArrayDeque -----------------------
EXTENDS Integers, Sequences, FiniteSets

\* The objects share no state. Check each projection from its initial
\* state instead of constructing the irrelevant Cartesian product.
CONSTANT MapCap, RingCap
VARIABLES mode, table, ref, version, dirty, cursor, ring, fifo
Keys == 1..4
Values == {1, 2}
Zero(n) == [i \in 1..n |-> 0]
Blank(n) == [b |-> Zero(n), pool |-> <<>>, free |-> <<>>, count |-> 0]
Cap(t) == Len(t.b)
Load(n) == n - (n \div 4)
\* 1-based buckets and entry positions. 0 represents an empty ctrl byte.
\* High bits of mixed hashes, with identical full hashes for 1 and 2.
Hash(k) == <<7, 7, 0, 6>>[k]
Home(k, n) == 1 + (Hash(k)*n) \div 8
Succ(i, n) == (i % n) + 1
Dist(i, j, n) == (i + n - j) % n
RECURSIVE Probe(_, _, _)
Probe(t, k, i) ==
    IF t.b[i] = 0 THEN i
    ELSE IF t.pool[t.b[i]][1] = k THEN i
    ELSE Probe(t, k, Succ(i, Cap(t)))
Find(t, k) == Probe(t, k, Home(k, Cap(t)))

\* pool omits the unused suffix. free represents the LIFO linked list.
Insert(t, i, entry) ==
    LET fresh == Len(t.free) = 0
        pos == IF fresh THEN t.count+1 ELSE t.free[1]
    IN [b |-> [t.b EXCEPT ![i] = pos],
        pool |-> IF fresh THEN Append(t.pool, entry) ELSE [t.pool EXCEPT ![pos] = entry],
        free |-> IF Len(t.free) = 0 THEN <<>> ELSE Tail(t.free),
        count |-> t.count+1]

RECURSIVE CopyLive(_, _, _)
CopyLive(old, dest, i) ==
    IF dest.count = old.count THEN dest
    ELSE LET e == old.pool[i]
             u == IF e[1] = 0 THEN dest ELSE Insert(dest, Find(dest, e[1]), e)
         IN CopyLive(old, u, i+1)
Rehash(t) == CopyLive(t, Blank(2*Cap(t)), 1)

\* The home swap applies only if the second bucket is vacant and no
\* growth is needed. Rehash reinserts in pool order without that swap.
Add(t, k, v) ==
    LET i == Find(t, k)
        h == Home(k, Cap(t))
        pos == t.b[h]
        e == <<k, v>>
    IN IF t.b[i] # 0 THEN [t EXCEPT !.pool[t.b[i]] = e]
       ELSE IF t.count >= Load(Cap(t)) THEN
           LET u == Rehash(t) IN Insert(u, Find(u, k), e)
       ELSE IF i = Succ(h, Cap(t)) /\ Hash(t.pool[pos][1]) = Hash(k) THEN
           LET u == Insert(t, i, t.pool[pos]) IN [u EXCEPT !.pool[pos] = e]
       ELSE Insert(t, i, e)

\* Algorithm R may skip an at-home bucket before filling the hole.
RECURSIVE Shift(_, _, _)
Shift(t, hole, i) ==
    LET n == Cap(t)
        pos == t.b[i]
    IN IF pos = 0 THEN [t EXCEPT !.b[hole] = 0]
       ELSE IF Dist(i, Home(t.pool[pos][1], n), n) >= Dist(i, hole, n)
            THEN Shift([t EXCEPT !.b[hole] = pos], i, Succ(i, n))
            ELSE Shift(t, hole, Succ(i, n))

Erase(t, i) ==
    LET pos == t.b[i]
        u == Shift(t, i, Succ(i, Cap(t)))
    IN [u EXCEPT !.pool[pos] = <<0, 0>>, !.free = <<pos>> \o @, !.count = @-1]

\* Normalize lockVersion to 0 when an iterator is taken. Saturate the
\* nonnegative modCount difference at 2 (no machine counter overflow).
\* Discard unreachable cursor data on mismatch. The ghost dirty flag
\* follows the abstract operation, independently of version increments.
Change(u, r, inc, structural) ==
    /\ table' = u /\ ref' = r
    /\ version' = IF version + inc >= 2 THEN 2 ELSE version + inc
    /\ dirty' = (dirty \/ structural)
    /\ cursor' = IF inc = 0 THEN cursor ELSE 1

Put(k, v) ==
    LET inc == IF table.b[Find(table, k)] # 0 THEN 0
               ELSE IF table.count >= Load(Cap(table)) THEN 2 ELSE 1
    IN Change(Add(table, k, v), [ref EXCEPT ![k] = v], inc, ref[k] = 0)
Remove(k) ==
    LET i == Find(table, k)
        hit == table.b[i] # 0
    IN Change(IF hit THEN Erase(table, i) ELSE table,
              [ref EXCEPT ![k] = 0], IF hit THEN 1 ELSE 0, ref[k] # 0)
ReserveMap == Cap(table) = MapCap /\ Change(Rehash(table), ref, 1, TRUE)

RECURSIVE Scan(_, _)
Scan(s, i) ==
    IF i > Len(s) THEN 0 ELSE IF s[i][1] # 0 THEN i ELSE Scan(s, i+1)
\* -1 denotes ConcurrentModificationException, 0 exhaustion.
NextResult == IF version # 0 THEN -1 ELSE Scan(table.pool, cursor)
Iterator ==
    /\ UNCHANGED <<table, ref>>
    /\ version' = 0 /\ dirty' = FALSE /\ cursor' = 1
Advance ==
    /\ UNCHANGED <<table, ref, version, dirty>>
    /\ cursor' = IF NextResult > 0 THEN NextResult+1 ELSE cursor

MapStep ==
    /\ UNCHANGED <<mode, ring, fifo>>
    /\ \/ \E k \in Keys : (\E v \in Values : Put(k, v)) \/ Remove(k)
       \/ ReserveMap \/ Iterator \/ Advance

\* ArrayDeque uses zero-based indices. A full buffer with head = tail
\* is transient and must copy both spans, unlike an empty reserve.
Ring(s, h, t) == [data |-> s, head |-> h, tail |-> t]
Width(r) == Len(r.data)
Size(r) == Dist(r.tail, r.head, Width(r))
Grow(r, full) ==
    LET n == Width(r)
        m == IF full THEN n ELSE Size(r)
        a == IF r.head < r.tail THEN SubSeq(r.data, r.head+1, r.tail)
             ELSE IF m = 0 THEN <<>>
             ELSE SubSeq(r.data, r.head+1, n) \o SubSeq(r.data, 1, r.tail)
    IN Ring(a \o Zero(n + n \div 2 - m), 0, m)
Push(x, front) ==
    LET n == Width(ring)
        h == IF front THEN (ring.head+n-1) % n ELSE ring.head
        t == IF front THEN ring.tail ELSE (ring.tail+1) % n
        i == IF front THEN h ELSE ring.tail
        r == Ring([ring.data EXCEPT ![i+1] = x], h, t)
    IN /\ h # t \/ n = RingCap
       /\ ring' = IF h = t THEN Grow(r, TRUE) ELSE r
       /\ fifo' = IF front THEN <<x>> \o fifo ELSE Append(fifo, x)
Pop(front) ==
    LET n == Width(ring)
        i == IF front THEN ring.head ELSE (ring.tail+n-1) % n
        h == IF front THEN (ring.head+1) % n ELSE ring.head
        t == IF front THEN ring.tail ELSE i
    IN /\ ring.head # ring.tail
       /\ ring' = Ring([ring.data EXCEPT ![i+1] = 0], h, t)
       /\ fifo' = IF Len(fifo) = 0 THEN <<>> ELSE
                      IF front THEN Tail(fifo) ELSE SubSeq(fifo, 1, Len(fifo)-1)
ReserveRing == Width(ring) = RingCap /\ ring' = Grow(ring, FALSE) /\ UNCHANGED fifo
RingStep ==
    /\ UNCHANGED <<mode, table, ref, version, dirty, cursor>>
    /\ \/ \E front \in BOOLEAN : (\E x \in Values : Push(x, front)) \/ Pop(front)
       \/ ReserveRing

Init ==
    /\ mode \in {"map", "ring"}
    /\ table = Blank(MapCap) /\ ref = Zero(4)
    /\ version = 0 /\ dirty = FALSE /\ cursor = 1
    /\ ring = Ring(Zero(RingCap), 0, 0) /\ fifo = <<>>
Next == IF mode = "map" THEN MapStep ELSE RingStep

BijectionPreservedAcrossRehash ==
    LET used == {i \in DOMAIN table.b : table.b[i] # 0}
        live == {i \in DOMAIN table.pool : table.pool[i][1] # 0}
        holes == {table.free[i] : i \in DOMAIN table.free}
        wanted == {k \in Keys : ref[k] # 0}
    IN /\ table.count <= Load(Cap(table))
       /\ table.count = Cardinality(used)
       /\ table.count = Cardinality(live)
       /\ table.count = Cardinality(wanted)
       /\ {table.b[i] : i \in used} = live
       /\ holes = (DOMAIN table.pool) \ live
       /\ Cardinality(holes) = Len(table.free)
       /\ \A k \in wanted :
            LET pos == table.b[Find(table, k)]
            IN IF pos = 0 THEN FALSE ELSE table.pool[pos] = <<k, ref[k]>>

IteratorDetectsConcurrentMod ==
    /\ (NextResult = -1) = dirty
    /\ cursor \in 1..(Len(table.pool)+1)
RingIndicesInBounds ==
    /\ Width(ring) \in {RingCap, RingCap + RingCap \div 2}
    /\ {ring.head, ring.tail} \subseteq 0..(Width(ring)-1)
FifoDequeOrder ==
    /\ Size(ring) = Len(fifo)
    /\ \A i \in DOMAIN fifo :
         ring.data[1 + ((ring.head+i-1) % Width(ring))] = fifo[i]
=============================================================================
