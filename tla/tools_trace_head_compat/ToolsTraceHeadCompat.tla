-------------------- MODULE ToolsTraceHeadCompat --------------------
EXTENDS Naturals, Sequences, FiniteSets
VARIABLE s
vars == <<s>>

\* Four disjoint searches avoid a Cartesian product of unrelated tools.
\* getMapping: rows are <<key,original,path>>, zero denotes absent.
\* Original 2 represents the needFilt set. Row key 0 is malformed.
Rows == {<<1,1,0>>, <<1,1,1>>, <<1,1,2>>, <<1,2,0>>,
         <<2,1,2>>, <<2,2,0>>, <<0,0,0>>}
Empty == [k \in 0..2 |-> <<0,0>>]
TraceInit == [job |-> "trace", hist |-> <<>>, tab |-> Empty,
              bad |-> FALSE, pos |-> 0, out |-> <<>>]
Load(r) ==
    LET k == r[1]
        a == s.tab[k]
        fail == k = 0 \/ (a[1] # 0 /\ (a[1] # r[2] \/
                (a[2] # 0 /\ r[3] # 0 /\ a[2] # r[3])))
        keep == fail \/ (a[1] # 0 /\ r[3] = 0)
    IN s' = [s EXCEPT !.hist = Append(@, r), !.bad = fail,
             !.tab[k] = IF keep THEN @ ELSE <<r[2], r[3]>>]

\* Parsed nonempty lines after whole-line matching and one '_' removal.
\* Key 0 = passthrough. Track source indices even for repeated frames.
Keys == <<0,1,2,1,0,2>>
Lines == <<0,17,0,0,0,7>>
Frame(i) ==
    LET a == s.tab[Keys[i]]
    IN <<i, a[1], a[2], IF a[1] # 0 /\ Lines[i] = 0 THEN "omit" ELSE "keep">>
Recover ==
    LET i == s.pos + 1
    IN s' = [s EXCEPT !.pos = i, !.out =
           IF s.tab[Keys[i]][1] = 2 THEN @ ELSE Append(@, Frame(i))]
TraceNext ==
    IF s.bad \/ s.pos = Len(Keys) THEN UNCHANGED s
    ELSE IF Len(s.hist) < 3 THEN \E r \in Rows : Load(r)
    ELSE Recover
Names(k) == {s.hist[i][2] : i \in {j \in DOMAIN s.hist : s.hist[j][1] = k}}
Paths(k) == {s.hist[i][3] : i \in {j \in DOMAIN s.hist : s.hist[j][1] = k}} \ {0}
MappingSound ==
    s.job = "trace" =>
      /\ s.bad = (Names(0) # {} \/ \E k \in 1..2 :
                    Cardinality(Names(k)) > 1 \/ Cardinality(Paths(k)) > 1)
      /\ (s.bad => s.pos = 0)
      /\ (~s.bad => \A k \in 0..2 :
          /\ Names(k) = ({s.tab[k][1]} \ {0})
          /\ Paths(k) = ({s.tab[k][2]} \ {0}))
FrameOrder ==
    s.job = "trace" =>
      LET seen == {i \in 1..s.pos : 2 \notin Names(Keys[i])}
      IN /\ Cardinality(seen) = Len(s.out)
         /\ \A j \in DOMAIN s.out :
              /\ s.out[j][1] \in seen
              /\ LET i == s.out[j][1]
                     k == Keys[i]
                 IN /\ Names(k) = ({s.out[j][2]} \ {0})
                    /\ Paths(k) = ({s.out[j][3]} \ {0})
                    /\ s.out[j][4] = IF Names(k) # {} /\ Lines[i] = 0 THEN "omit" ELSE "keep"
              /\ (j > 1 => s.out[j-1][1] < s.out[j][1])

\* Separate specification extension. Actual symbolMap has no ranges.
\* Closed positive ranges, per key. Zero is the unknown line sentinel.
Intervals == {x \in ((1..2) \X (1..3) \X (1..3)) : x[2] <= x[3]}
RangeInit == [job |-> "range", table |-> {}]
Insertable(x) == \A y \in s.table :
    y[1] # x[1] \/ y[3] < x[2] \/ x[3] < y[2]
RangeNext ==
    \/ \E x \in Intervals : Insertable(x) /\ s' = [s EXCEPT !.table = @ \cup {x}]
    \/ UNCHANGED s
Hits(k,n) == {x \in s.table : x[1] = k /\ x[2] <= n /\ n <= x[3]}
Lookup(k,n) ==
    LET before == {x \in s.table : x[1] = k /\ x[2] <= n}
        last == {x \in before : \A y \in before : y[2] <= x[2]}
    IN {x \in last : n <= x[3]}
NonOverlap ==
    s.job = "range" => \A x,y \in s.table :
        x # y /\ x[1] = y[1] => (x[2]..x[3]) \cap (y[2]..y[3]) = {}
UniqueLookup ==
    s.job = "range" => \A k \in 1..2, n \in 0..4 :
        Cardinality(Hits(k,n)) <= 1 /\ Lookup(k,n) = Hits(k,n)

\* PackageVisibility: 1,2,3 are wildcards, 4 is just package 3's X.
\* A named import cannot seed traversal of the entire package.
Edges == {<<1,2>>, <<2,3>>, <<3,2>>, <<1,4>>}
HeadInit(e) == [job |-> "head", edges |-> e, vis |-> {1}, pos |-> 0, out |-> {}]
Expand(v) == v \cup {e[2] : e \in {p \in s.edges : p[1] \in v}}
\* Candidate 1 public, 2 sealed, 3 local, 4 generated, 5 private,
\* 6 assembly, 7 in internal package, 8 public in package 2.
EmitDecl(i) ==
    /\ IF i = 8 THEN 2 \in s.vis ELSE 3 \in s.vis \/ (i = 1 /\ 4 \in s.vis)
    /\ i # 7 /\ i \in {1,2,3,4,6,7,8}
    /\ i \notin {3,4,6}
HeadNext ==
    IF Expand(s.vis) # s.vis THEN
        \E k \in Expand(s.vis) \ s.vis : s' = [s EXCEPT !.vis = @ \cup {k}]
    ELSE IF s.pos < 8 THEN
        LET i == s.pos + 1
        IN s' = [s EXCEPT !.pos = i, !.out = IF EmitDecl(i) THEN @ \cup {i} ELSE @]
    ELSE UNCHANGED s
HeaderSound ==
    s.job = "head" =>
      LET mid == <<1,2>> \in s.edges
          leaf == mid /\ <<2,3>> \in s.edges
          named == <<1,4>> \in s.edges
          want == (IF leaf THEN {1,2} ELSE IF named THEN {1} ELSE {})
                  \cup (IF mid THEN {8} ELSE {})
          closure == Expand(Expand(Expand({1})))
      IN /\ s.vis \subseteq closure
         /\ (s.pos > 0 => s.vis = closure)
         /\ s.out = want \cap (1..s.pos)

\* One visible function pair, old C and STD_CALL both absent.
\* Change flags: 1 loses access, 2 changes arity, 3 adds C,
\* 4 adds STD_CALL, 5 unsafe on both sides.
\* Repeat the convention check as for a visible foreign declaration.
Modes == {{"api"}, {"abi"}, {"api","abi"}}
CompatInit(d,m) == [job |-> "compat", delta |-> d, mode |-> m, pos |-> 0, out |-> <<>>]
Checks == <<"access","arity","C","conv","conv">>
Bad(i) == CASE i <= 2 -> i \in s.delta
            [] i = 3 -> 3 \in s.delta /\ 5 \notin s.delta
            [] OTHER -> 3 \in s.delta \/ 4 \in s.delta
CompatNext ==
    IF s.pos = Len(Checks) THEN UNCHANGED s ELSE
    LET i == s.pos + 1
        rule == Checks[i]
        enabled == "abi" \in s.mode \/ ("api" \in s.mode /\ rule # "conv")
        fresh == \A j \in DOMAIN s.out : s.out[j] # rule
    IN s' = [s EXCEPT !.pos = i, !.out =
         IF Bad(i) /\ enabled /\ fresh THEN Append(@,rule) ELSE @]
RuleSound ==
    s.job = "compat" =>
      LET actual == {s.out[i] : i \in DOMAIN s.out}
          want == (IF 1 \in s.delta /\ s.pos >= 1 THEN {"access"} ELSE {})
            \cup (IF 2 \in s.delta /\ s.pos >= 2 THEN {"arity"} ELSE {})
            \cup (IF 3 \in s.delta /\ 5 \notin s.delta /\ s.pos >= 3 THEN {"C"} ELSE {})
            \cup (IF s.delta \cap {3,4} # {} /\ s.mode # {"api"} /\ s.pos >= 4
                  THEN {"conv"} ELSE {})
      IN actual = want /\ Cardinality(actual) = Len(s.out)

Init == \/ s = TraceInit
        \/ s = RangeInit
        \/ \E e \in SUBSET Edges : s = HeadInit(e)
        \/ \E d \in SUBSET (1..5), m \in Modes : s = CompatInit(d,m)
Next == CASE s.job = "trace" -> TraceNext
          [] s.job = "range" -> RangeNext
          [] s.job = "head" -> HeadNext
          [] s.job = "compat" -> CompatNext
TypeOK == CASE s.job = "trace" -> Len(s.hist) <= 3 /\ s.pos \in 0..Len(Keys) /\ s.bad \in BOOLEAN
            [] s.job = "range" -> s.table \subseteq Intervals
            [] s.job = "head" -> s.pos \in 0..8 /\ s.vis \subseteq 1..4
            [] s.job = "compat" -> s.pos \in 0..Len(Checks) /\ s.mode \in Modes
Spec == Init /\ [][Next]_vars
====================================================================
