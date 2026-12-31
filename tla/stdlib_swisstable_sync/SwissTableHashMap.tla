------------------------- MODULE SwissTableHashMap -------------------------
EXTENDS Integers, Sequences, FiniteSets
CONSTANTS ShiftOnErase, RebaseCurrent, HonorVisited
VARIABLE mode, s
vars == <<mode, s>>

\* Independent components use disjoint initial states. HashMap is the scalar
\* ctrl-byte implementation in hash_map.cj:126,318,1081,1237,2890. Project
\* a bucket's pool index to the key it names. Keep pool order and LIFO holes.
Keys == 1..7
Fixed == 5..7
Limit(c) == c - (c \div 4)
\* Top four bits and low byte of mixed hashes. 1 and 2 have identical
\* hashes, 3 collides on tag, 4 can sit in the middle at its own home.
Prefix == <<15,15,14,0,4,6,8>>
Tag == <<1,1,1,255,5,7,9>>
Home(k,c) == Prefix[k] \div (16 \div c)
Dist(a,b,c) == (c + b - a) % c
Blank(c) == [cap |-> c, b |-> [i \in 0..(c-1) |-> 0],
             ctrl |-> [i \in 0..(c-1) |-> 0], pool |-> <<>>, free |-> <<>>]

RECURSIVE Probe(_,_,_,_)
Probe(t,k,i,left) ==
  IF left = 0 THEN -1
  ELSE IF t.ctrl[i] = 0 \/ (t.ctrl[i] = Tag[k] /\ t.b[i] = k)
       THEN i ELSE Probe(t,k,(i+1)%t.cap,left-1)
Find(t,k) == Probe(t,k,Home(k,t.cap),t.cap)

Place(t,k,i) ==
  [t EXCEPT !.ctrl[i] = Tag[k], !.b[i] = k,
    !.pool = IF t.free = <<>> THEN Append(@,k)
             ELSE [p \in 1..Len(t.pool) |-> IF p = Head(t.free) THEN k ELSE t.pool[p]],
    !.free = IF @ = <<>> THEN @ ELSE Tail(@)]

RECURSIVE CopyLive(_,_,_)
CopyLive(t,q,j) ==
  IF j > Len(q) THEN t
  ELSE LET k == q[j] IN
       CopyLive(IF k = 0 THEN t ELSE Place(t,k,Find(t,k)),q,j+1)
Grow(t) == CopyLive(Blank(2*t.cap),t.pool,1)

\* tryHomeSwapInsert only on equal full hashes with an empty next bucket.
Insert(t,k) ==
  LET h == Home(k,t.cap)
      i == Find(t,k)
      old == t.b[h]
  IN IF {old,k} = {1,2} /\ i = (h+1)%t.cap
     THEN LET p == CHOOSE j \in 1..Len(t.pool) : t.pool[j] = old
              u == [t EXCEPT !.b[h] = k, !.pool[p] = k]
          IN Place(u,old,i)
     ELSE Place(t,k,i)

\* A transient hole is carried until an empty byte. No ctrl tombstones.
RECURSIVE Repair(_,_,_,_)
Repair(t,hole,i,left) ==
  IF t.ctrl[i] = 0 \/ ~ShiftOnErase \/ left = 0
  THEN [t EXCEPT !.ctrl[hole] = 0, !.b[hole] = 0]
  ELSE LET k == t.b[i]
           move == Dist(Home(k,t.cap),i,t.cap) >= Dist(hole,i,t.cap)
           u == IF move THEN [t EXCEPT !.ctrl[hole] = t.ctrl[i], !.b[hole] = k] ELSE t
       IN Repair(u,IF move THEN i ELSE hole,(i+1)%t.cap,left-1)
Erase(t,k) ==
  LET p == CHOOSE j \in 1..Len(t.pool) : t.pool[j] = k
      i == Find(t,k)
      u == [t EXCEPT !.pool[p] = 0, !.free = <<p>> \o @]
  IN Repair(u,i,(i+1)%t.cap,t.cap)

HashInit ==
  /\ mode = "hash"
  /\ s = [tab |-> CopyLive(Blank(8),<<5,6,7>>,1), live |-> Fixed]
Toggle ==
  \E k \in Keys \ Fixed :
    IF k \in s.live
    THEN s' = [tab |-> Erase(s.tab,k), live |-> s.live \ {k}]
    ELSE LET full == Cardinality(s.live) = Limit(s.tab.cap)
             t == IF full THEN Grow(s.tab) ELSE s.tab
         IN s' = [tab |-> IF full THEN Place(t,k,Find(t,k)) ELSE Insert(t,k),
                  live |-> s.live \cup {k}]
HashNext ==
  \/ Toggle
  \* reserve to seven entries can compact a non-full table with holes.
  \/ /\ s.tab.cap = 8 /\ Cardinality(s.live) < 6
     /\ s' = [s EXCEPT !.tab = Grow(s.tab)]
CtrlAndLoad ==
  mode = "hash" =>
    LET t == s.tab
        used == {i \in DOMAIN t.b : t.ctrl[i] # 0}
    IN /\ t.cap \in {8,16}
       /\ Cardinality(used) = Cardinality(s.live)
       /\ Cardinality(used) <= Limit(t.cap)
       /\ \A i \in DOMAIN t.b :
           IF t.b[i] = 0 THEN t.ctrl[i] = 0
           ELSE t.b[i] \in s.live /\ t.ctrl[i] = Tag[t.b[i]] /\ t.ctrl[i] % 2 = 1
ProbeReachable ==
  mode = "hash" =>
    \A k \in Keys :
      LET i == Find(s.tab,k)
      IN i >= 0 /\ (s.tab.b[i] = k) = (k \in s.live)
FreeList ==
  mode = "hash" =>
    LET q == s.tab.pool
        f == s.tab.free
    IN /\ Len(q) = Cardinality(s.live) + Len(f)
       /\ Len(q) <= Limit(s.tab.cap)
       /\ {q[i] : i \in DOMAIN q} \ {0} = s.live
       /\ {f[i] : i \in DOMAIN f} = {j \in DOMAIN q : q[j] = 0}
       /\ Cardinality({f[i] : i \in DOMAIN f}) = Len(f)

\* ArrayList.reserve and grow. Size and requested slack are independent.
ListInit == mode = "list" /\ \E c \in {0,1,16} : s = [n |-> 0, cap |-> c, need |-> 0]
ListNext ==
  \/ \E a \in {1,3}, append \in BOOLEAN :
       LET want == s.n + a
           geo == s.cap + (s.cap \div 2)
           c == IF want <= s.cap THEN s.cap ELSE IF geo < want THEN want ELSE geo
       IN /\ want <= 18
          /\ s' = [n |-> IF append THEN want ELSE s.n, cap |-> c, need |-> want]
  \/ s.n > 0 /\ s' = [s EXCEPT !.n = @-1, !.need = 0]
ListCapacity == mode = "list" => s.n \in 0..s.cap /\ s.need <= s.cap

\* ConcurrentHashMap: project a 16 -> 32 split to hashes 0,32,16.
\* Two relevant stripes (concurrencyLevel 32); other stripes abstracted
\* as complete. Start before head publication with an old-table view
\* holding its stripe. A nested operation can freeze it reentrantly.
\* 0 = absent. A copied empty bucket must mask stale pre entries.
K == 1..3
Parts == {0,1}
Part(k) == IF k = 3 THEN 1 ELSE 0
Present(v) == IF v = 0 THEN 0 ELSE 1
Read(t,k) == IF Part(k) \in t.copied THEN t.cur[k] ELSE IF t.pre THEN t.old[k] ELSE 0
Migrate(t,i) ==
  IF i \in t.copied THEN t
  ELSE [t EXCEPT !.frozen = TRUE, !.copied = @ \cup {i},
         !.cur = [k \in K |-> IF Part(k) = i THEN t.old[k] ELSE t.cur[k]]]
Put(t,k,v) ==
  [t EXCEPT !.cur[k] = v, !.logical[k] = v,
     !.count = @ + Present(v) - Present(t.cur[k])]
ConcurrentInit ==
  /\ mode = "chm"
  /\ \E result \in 0..2 :
     s = [old |-> <<1,0,1>>, cur |-> <<0,0,0>>, copied |-> {}, frozen |-> FALSE,
          logical |-> <<1,0,1>>, count |-> 2, head |-> 0, pre |-> TRUE, reports |-> {},
          failed |-> FALSE, pub |-> "idle", view |-> "enter",
          calls |-> 0, result |-> result]
View ==
  \/ /\ s.view = "enter"
     /\ s' = [s EXCEPT !.view = "callback", !.calls = @+1]
  \/ /\ s.view = "callback"
     /\ s.head = 0
     \* Nested sibling insert, or remove the target, before the view returns.
     /\ \E k \in {1,2} :
          LET v == IF k = 1 THEN 0 ELSE 2 IN
            s' = [s EXCEPT !.old[k] = v, !.logical[k] = v,
                   !.count = @ + Present(v) - Present(s.old[k])]
  \/ /\ s.view = "callback"
     /\ s.head = 1
     /\ \E k \in {1,2} : s' = Put(Migrate(s,0),k,IF k = 1 THEN 0 ELSE 2)
  \/ /\ s.view = "callback"
     /\ IF s.frozen THEN s' = [s EXCEPT !.view = "retry"]
        ELSE s' = [s EXCEPT !.old[1] = s.result, !.logical[1] = s.result,
                      !.count = @ + Present(s.result) - Present(s.old[1]), !.view = "done"]
  \/ /\ s.view = "retry"
     /\ LET t == Migrate(s,0)
            u == IF RebaseCurrent THEN t ELSE [t EXCEPT !.cur[2] = 0]
        IN s' = [Put(u,1,s.result) EXCEPT !.view = "done",
                    !.calls = IF HonorVisited THEN @ ELSE @+1]
ConcurrentNext ==
  \/ View
  \/ s.head = 0 /\ s' = [s EXCEPT !.head = 1]
  \* freezePrevious for the other child must acquire the old stripe,
  \* even when the callback already froze it reentrantly.
  \/ /\ s.head = 1
     /\ s.view \in {"retry","done"}
     /\ \/ \E v \in {0,2} : s' = Put(Migrate(s,1),3,v)
        \/ \E i \in Parts \ s.reports :
              s' = [Migrate(s,i) EXCEPT !.reports = @ \cup {i}]
        \/ s.reports # Parts /\ ~s.failed /\ s' = [s EXCEPT !.failed = TRUE]
  \* A successful election detaches pre. Allocation failure rolls back CAS.
  \/ /\ s.reports = Parts /\ ~s.failed /\ s.pub = "idle"
     /\ s' = [s EXCEPT !.pre = FALSE, !.pub = "elected"]
  \/ /\ s.pub = "elected"
     /\ \E p \in {"idle","published"} : s' = [s EXCEPT !.pub = p]
ResizeSafety ==
  mode = "chm" =>
    /\ (s.head = 0 => s.copied = {} /\ ~s.frozen /\ s.pre)
    /\ s.reports \subseteq s.copied
    /\ (s.copied # {} => s.frozen)
    /\ (~s.pre \/ s.pub # "idle" => s.reports = Parts /\ ~s.failed)
    /\ \A k \in K : Read(s,k) = s.logical[k]
EntryView ==
  mode = "chm" =>
    /\ s.calls = (IF s.view = "enter" THEN 0 ELSE 1)
    /\ (s.view = "done" => Read(s,1) = s.result)
    /\ s.count = Cardinality({k \in K : s.logical[k] # 0})

Init == HashInit \/ ListInit \/ ConcurrentInit
Next == /\ UNCHANGED mode
        /\ CASE mode = "hash" -> HashNext
             [] mode = "list" -> ListNext
             [] mode = "chm" -> ConcurrentNext
=============================================================================
