------------------------- MODULE RtApiMemAsm -------------------------
EXTENDS Naturals, Sequences, FiniteSets
CONSTANT Fault
VARIABLE s
\* Disjoint initial states check independent components without constructing
\* their Cartesian product. Stuttering includes rejected operations.
\* Fault 1..5: busy shutdown, stale CAS, lost free link, wrong bank, guard.
P == 1..2
\* 4096-byte pages, 32-byte header and fixed strides 4064, 2032 or 1352.
Chains == {<<32>>, <<32,2064>>, <<32,1384,2736>>}
Elems(q) == {q[i] : i \in DOMAIN q}
Zero == [p \in P |-> 0]
Cold == [kind |-> "api", phase |-> "off", users |-> 0, holds |-> {},
         probe |-> FALSE, active |-> 0, tls |-> 0, saved |-> Zero, reg |-> 0]
Arena == [kind |-> "bump", cur |-> 4056, snap |-> Zero, log |-> <<>>]
Slab(q) == [kind |-> "slab", slots |-> q, partial |-> <<>>, full |-> {}, pages |-> 0,
         chain |-> [p \in P |-> <<>>], count |-> Zero, live |-> {}]
Config == [kind |-> "mn", kb |-> 0, guard |-> FALSE, ready |-> FALSE]
Init == s \in {Cold,Arena,Config} \cup {Slab(q) : q \in Chains}

\* 5 represents RT_TRANSITION. Two retainers plus the bootstrap owner
\* and shutdown's temporary reference fit below the sentinel.
Api ==
  CASE s.phase = "off" -> s' = [s EXCEPT !.phase = "build", !.users = 5]
    [] s.phase = "build" -> s' \in {Cold, [s EXCEPT !.phase = "up", !.users = 1]}
    [] s.phase = "drain" -> s' = Cold
    [] OTHER ->
      \/ /\ ~s.probe
         /\ s' = [s EXCEPT !.probe = TRUE, !.users = @ + 1]
      \/ /\ s.probe
         /\ \/ s' = [s EXCEPT !.probe = FALSE, !.users = @ - 1]
            \/ /\ s.users = 2 \/ Fault = 1
               /\ s' = [s EXCEPT !.phase = "drain", !.users = 5, !.probe = FALSE]
      \/ \E p \in P :
           \/ /\ p \notin s.holds
              /\ s' = [s EXCEPT !.holds = @ \cup {p}, !.users = @ + 1,
                              !.saved[p] = p]
           \/ /\ p \in s.holds /\ s.active # p
              /\ s' = [s EXCEPT !.holds = @ \ {p}, !.users = @ - 1,
                              !.saved[p] = 0]
           \* Dispatch restores the task's register token, return saves it.
           \/ /\ p \in s.holds /\ s.active = 0
              /\ s' = [s EXCEPT !.active = p, !.tls = p,
                              !.reg = s.saved[IF Fault = 4 THEN 3-p ELSE p]]
           \/ /\ s.active = p
              /\ s' = [s EXCEPT !.active = 0, !.tls = 0, !.reg = 0, !.saved[p] = s.reg]

ApiOK ==
  /\ IF s.phase = "up"
        THEN s.users = 1 + Cardinality(s.holds) + (IF s.probe THEN 1 ELSE 0)
        ELSE /\ s.users = (IF s.phase = "off" THEN 0 ELSE 5)
             /\ s.holds = {} /\ ~s.probe
  /\ s.active \in s.holds \cup {0}
  /\ s.tls = s.active /\ s.reg = s.active
  /\ \A p \in P : s.saved[p] = (IF p \in s.holds THEN p ELSE 0)

\* Actual KiB boundaries, after environment precedence and parsing.
Mn ==
  \E k \in {0,1,16,127,128,8192,1048576,1048577}, g,h \in BOOLEAN :
    LET d == IF k = 0 \/ k > 1048576 THEN (IF g THEN 16 ELSE 8192) ELSE k
    IN s' = [s EXCEPT !.guard = h, !.ready = TRUE,
                     !.kb = IF h /\ d < 128 /\ Fault # 5 THEN 128 ELSE d]
MnOK == ~s.ready \/ (s.kb \in 1..1048576 /\ (~s.guard \/ s.kb >= 128))

\* Last 40 bytes of a page, one 8-byte and one 12-byte producer.
Bump ==
  \E p \in P :
    LET c == s.snap[p]
        a == 8*p
        lo == ((c+a-1) \div a)*a
        hi == lo + 4 + 4*p
    IN IF c = 0 THEN s' = [s EXCEPT !.snap[p] = s.cur]
       ELSE IF (c # s.cur /\ Fault # 2) \/ hi > 4096
            THEN s' = [s EXCEPT !.snap[p] = 0]
            ELSE s' = [s EXCEPT !.snap[p] = 0, !.cur = hi,
                         !.log = Append(@, <<lo,hi,a>>)]
BumpOK ==
  /\ s.cur <= 4096
  /\ s.cur = (IF s.log = <<>> THEN 4056 ELSE s.log[Len(s.log)][2])
  /\ \A i \in DOMAIN s.log :
       /\ s.log[i][1] % s.log[i][3] = 0
       /\ s.log[i][1] < s.log[i][2]
       /\ i = 1 \/ s.log[i-1][2] <= s.log[i][1]

\* Each slab operation is one locked critical section. Free requires a
\* uniquely owned live slot. Destroy requires quiescence. Mapping succeeds.
Mapped == Elems(s.partial) \cup s.full
Take(p) ==
  LET fresh == p \notin Mapped
      q == IF fresh THEN s.slots ELSE s.chain[p]
      left == IF fresh THEN Len(s.slots)-1 ELSE s.count[p]-1
  IN /\ IF s.partial = <<>> THEN fresh ELSE p = Head(s.partial)
     /\ s' = [s EXCEPT !.pages = IF fresh THEN @+1 ELSE @,
              !.partial = IF left = 0 THEN (IF fresh THEN <<>> ELSE Tail(@)) ELSE IF fresh THEN <<p>> ELSE @,
              !.full = IF left = 0 THEN @ \cup {p} ELSE @,
              !.count[p] = left, !.chain[p] = Tail(q),
              !.live = @ \cup {<<p,Head(q)>>}]
Give(p,x) ==
  LET n == s.count[p]+1
      last == n = Len(s.slots)
  IN /\ <<p,x>> \in s.live
     /\ s' = [s EXCEPT !.live = @ \ {<<p,x>>},
              !.full = @ \ {p},
              !.partial = IF last THEN SelectSeq(@, LAMBDA v : v # p)
                          ELSE IF n = 1 THEN <<p>> \o @ ELSE @,
              !.pages = IF last THEN @-1 ELSE @,
              !.count[p] = IF last THEN 0 ELSE n,
              !.chain[p] = IF last \/ Fault = 3 THEN <<>> ELSE <<x>> \o @]
SlabStep == (\E p \in P : Take(p)) \/ (\E p \in P, x \in Elems(s.slots) : Give(p,x))
SlabOK ==
  /\ s.pages = Cardinality(Mapped)
  /\ Cardinality(Elems(s.partial)) = Len(s.partial)
  /\ s.full \cap Elems(s.partial) = {}
  /\ \A p \in P :
       LET q == s.chain[p]
           used == {x \in Elems(s.slots) : <<p,x>> \in s.live}
       IN /\ s.count[p] = Len(q) /\ Len(q) = Cardinality(Elems(q))
          /\ Elems(q) \cap used = {}
          /\ Elems(q) \cup used = (IF p \in Mapped THEN Elems(s.slots) ELSE {})
          /\ (p \in s.full) = (used = Elems(s.slots))
          /\ (p \in Elems(s.partial)) = (Len(q) > 0 /\ Len(q) < Len(s.slots))
Next == CASE s.kind = "api" -> Api [] s.kind = "mn" -> Mn
          [] s.kind = "bump" -> Bump [] s.kind = "slab" -> SlabStep
Safety == CASE s.kind = "api" -> ApiOK [] s.kind = "mn" -> MnOK
            [] s.kind = "bump" -> BumpOK [] s.kind = "slab" -> SlabOK
Spec == Init /\ [][Next]_s
=====================================================================
