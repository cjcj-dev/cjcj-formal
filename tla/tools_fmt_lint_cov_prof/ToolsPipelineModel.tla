------------------------- MODULE ToolsPipelineModel -------------------------
EXTENDS Integers, Sequences, FiniteSets, TLC
CONSTANT Bound
VARIABLES job, s
vars == <<job, s>>
\* Independent jobs avoid a cross product of unrelated inputs.
Zero(keys) == [k \in keys |-> 0]
Bit(b) == IF b THEN 1 ELSE 0

\* AST-marked block, multiline receiver, attached comment and two members.
\* Each item is <<semantic key, preceding physical breaks, indentation>>.
\* The receiver's final column and inline suffix are measured after rendering.
Source(c,g) == << <<"{",0,0>>, <<"triple",0,0>>, <<c,g,0>>,
                 <<".a",0,0>>, <<".b",1,0>>, <<"}",0,0>> >>
FmtInit ==
    /\ job = "format"
    /\ \E c \in {"//","/*"}, g \in 0..3, w \in {9,10}, m \in {"auto","force","flat"} :
        s = [orig |-> Source(c,g), input |-> Source(c,g), out |-> <<>>,
             pass |-> 1, width |-> w, mode |-> m]
Emit ==
    LET i == Len(s.out)+1
        x == s.input
        expand == x[3][1] = "//" \/ s.mode = "force" \/
                  (s.mode = "auto" /\ 5+4+1 > s.width)
        gap == CASE i = 1 -> 0
                 [] i = 3 -> IF x[i][2] > 1 THEN 2 ELSE x[i][2]
                 [] i \in {4,5} -> Bit(expand)
                 [] OTHER -> 1
        pad == IF gap = 0 \/ i = 6 THEN 0 ELSE IF i \in {4,5} THEN 4 ELSE 2
    IN s' = [s EXCEPT !.out = Append(@, <<x[i][1],gap,pad>>)]
FmtNext ==
    IF Len(s.out) < 6 THEN Emit
    ELSE IF s.pass = 1 THEN s' = [s EXCEPT !.input = s.out, !.out = <<>>, !.pass = 2]
    ELSE UNCHANGED s
TokensPreserved == job = "format" =>
    /\ \A i \in DOMAIN s.out : s.out[i][1] = s.orig[i][1]
    /\ \A i \in DOMAIN s.input : s.input[i][1] = s.orig[i][1]
LayoutOK == job = "format" =>
    /\ (Len(s.out) >= 3 => s.out[3][2] <= 2)
    /\ (Len(s.out) >= 4 /\ s.orig[3][1] = "//" => s.out[4][2] = 1)
    /\ (Len(s.out) >= 5 => s.out[4][2] = s.out[5][2])
    /\ (Len(s.out) = 6 => s.out[6][3] = 0 /\ s.out[2][3] = 2)
Idempotent == job = "format" =>
    (s.pass = 2 /\ Len(s.out) = 6 => s.out = s.input)

\* One lexer event per line. Two rule IDs, start-inclusive/end-exclusive.
LintInit == /\ job = "lint"
            /\ s = [events |-> <<>>, stack |-> <<>>, hidden |-> {}]
LintStep(e) ==
    LET i == Len(s.events)+1
        n == Len(s.stack)
        close == e = 0 /\ n > 0
        st == IF e \in {1,2} THEN Append(s.stack, i)
              ELSE IF close THEN SubSeq(s.stack,1,n-1) ELSE s.stack
        mask == IF close THEN {<<k,s.events[s.stack[n]]>> : k \in s.stack[n]..(i-1)}
                ELSE IF e = 3 THEN {<<i,1>>} ELSE {}
    IN s' = [events |-> Append(s.events,e), stack |-> st, hidden |-> s.hidden \cup mask]
\* For each opener find its first balanced suffix by counting, without a stack.
Delta(x,i,j) == Cardinality({k \in i..j : x[k] \in {1,2}})
                - Cardinality({k \in i..j : x[k] = 0})
Closed(x,i,k) == \E j \in (k+1)..Len(x) :
    /\ Delta(x,i,j) = 0
    /\ \A h \in i..(j-1) : Delta(x,i,h) > 0
SuppressionOK == job = "lint" =>
    LET x == s.events IN
    s.hidden = {p \in (DOMAIN x) \X {1,2} :
        (x[p[1]] = 3 /\ p[2] = 1) \/
        (\E i \in 1..p[1] : x[i] = p[2] /\ Closed(x,i,p[1]))}

\* PathExclusion after matching. Files m.cj, a/m.cj, a/n.cj and
\* outside-base m.cj. Rules *.cj, !m.cj, a/, /m.cj, !**/n.cj.
Files == 1..4
Matches == <<{1,2,3}, {1,2}, {2,3}, {1}, {3}>>
PathInit == /\ job = "paths"
            /\ s = [rules |-> <<>>, blocked |-> {}, selected |-> Files]
PathStep(r) ==
    LET targets == Matches[r]
        blocked == IF r = 3 THEN s.blocked \cup targets ELSE s.blocked
        keep == IF r \in {2,5} THEN (s.selected \cup targets) \ blocked
                ELSE s.selected \ targets
    IN s' = [rules |-> Append(s.rules,r), blocked |-> blocked, selected |-> keep]
\* Reverse lookup oracle. Directory inclusions are probed separately in Python.
Chosen(x,f) ==
    LET ids == {i \in DOMAIN x : f \in Matches[x[i]]}
    IN ids = {} \/ (\E i \in ids :
        /\ x[i] \in {2,5}
        /\ \A j \in ids : j <= i /\ x[j] # 3)
SelectionOK == job = "paths" => s.selected = {f \in Files : Chosen(s.rules,f)}

\* Report IDs encode two descriptions at position 1, one at 2, and zero.
Pos(d) == <<0,1,1,2>>[d]
ReportInit == /\ job = "report"
              /\ s = [raw |-> <<>>, order |-> <<>>]
ReportStep(d) ==
    LET n == Len(s.raw)+1
        seen == Pos(d) # 0 /\ (\E i \in DOMAIN s.raw : s.raw[i] = d)
        before == SelectSeq(s.order, LAMBDA i : Pos(s.raw[i]) < Pos(d))
        after == SelectSeq(s.order, LAMBDA i : Pos(s.raw[i]) >= Pos(d))
    IN s' = [raw |-> Append(s.raw,d), order |-> IF seen THEN s.order ELSE before \o <<n>> \o after]
ReportOK == job = "report" =>
    LET x == s.raw
        y == s.order
        want == {i \in DOMAIN x : Pos(x[i]) = 0 \/ (\A j \in 1..(i-1) : x[i] # x[j])}
    IN /\ {y[k] : k \in DOMAIN y} = want
       /\ Len(y) = Cardinality(want)
       /\ \A i,j \in DOMAIN y : i < j =>
            LET a == Pos(x[y[i]]) b == Pos(x[y[j]]) IN a < b \/ (a = b /\ y[i] > y[j])

\* Merge observations from different runs. Line status 0/1/2 means
\* noncode/miss/hit. Distinguish a present zero-count edge from absence.
Lines == 1..2
Edges == Lines \X {0,1}
\* The optional edge is absent at -1. A hit line can have an untaken edge.
Observations == {<<0,-1>>, <<1,-1>>, <<2,-1>>, <<1,0>>, <<2,0>>, <<2,1>>, <<2,2>>}
CovInit == /\ job = "coverage"
           /\ s = [runs |-> <<>>, noncode |-> {}, hit |-> {}, miss |-> {},
                   edges |-> {}, counts |-> Zero(Edges)]
CovStep(l,b,obs) ==
    LET e == <<l,b>>
        n == obs[2]
        hit == IF obs[1] = 2 THEN s.hit \cup {l} ELSE s.hit
        miss == IF obs[1] = 1 THEN s.miss \cup {l} ELSE s.miss
        other == IF obs[1] = 0 THEN s.noncode \cup {l} ELSE s.noncode
    IN s' = [runs |-> Append(s.runs,<<e,obs[1],n>>), hit |-> hit, miss |-> miss \ hit,
             noncode |-> other \ (hit \cup miss),
             edges |-> IF n < 0 THEN s.edges ELSE s.edges \cup {e},
             counts |-> IF n < 0 THEN s.counts ELSE [s.counts EXCEPT ![e] = @ + n]]
Tenths(k,t) == IF t = 0 THEN 0 ELSE (2000*k+t) \div (2*t)
Bounded(a,b) == Cardinality(a) <= Cardinality(b) /\
                 Tenths(Cardinality(a),Cardinality(b)) \in 0..1000
CoverageOK == job = "coverage" =>
    LET x == s.runs
        all == {x[i][1][1] : i \in {j \in DOMAIN x : x[j][2] > 0}}
        present == {i \in DOMAIN x : x[i][3] >= 0}
        taken == {e \in s.edges : s.counts[e] > 0}
        freq(e,n) == Cardinality({i \in DOMAIN x : x[i][1] = e /\ x[i][3] = n})
    IN /\ s.hit \cap s.miss = {} /\ s.hit \cup s.miss = all
       /\ s.noncode = {x[i][1][1] : i \in DOMAIN x} \ all
       /\ s.hit = {l \in all : \E i \in DOMAIN x : x[i][1][1] = l /\ x[i][2] = 2}
       /\ s.edges = {x[i][1] : i \in present}
       /\ \A e \in Edges : s.counts[e] = freq(e,1) + 2*freq(e,2)
       /\ Bounded(s.hit,all) /\ Bounded(taken,s.edges)

\* After recordEnd: one heap instance (tag 33) or one CPU table.
\* Heap header includes subtag, object ID, class ID and reference count.
FrameInit ==
    /\ job = "frame"
    /\ \E kind \in {12,13}, w \in {4,8}, n \in 0..2, size \in 0..35 :
        s = [kind |-> kind, header |-> IF kind = 12 THEN 9+w ELSE 8,
             stride |-> IF kind = 12 THEN w ELSE 8,
             count |-> n, size |-> size, pos |-> 0, phase |-> "header"]
FrameNext ==
    CASE s.phase = "header" ->
             IF s.kind = 12 /\ s.size = 0 THEN s' = [s EXCEPT !.phase = "accept"]
             ELSE IF s.size < s.header THEN s' = [s EXCEPT !.phase = "reject"]
             ELSE s' = [s EXCEPT !.phase = "body", !.pos = s.header]
      [] s.phase = "body" ->
             IF s.count > (s.size-s.pos) \div s.stride THEN s' = [s EXCEPT !.phase = "reject"]
             ELSE s' = [s EXCEPT !.pos = @ + s.count*s.stride, !.phase = "end"]
      [] s.phase = "end" -> s' = [s EXCEPT !.phase = IF s.pos = s.size THEN "accept" ELSE "reject"]
      [] OTHER -> UNCHANGED s
FrameOK == job = "frame" =>
    /\ s.pos <= s.size
    /\ (s.phase \in {"accept","reject"} =>
        (s.phase = "accept") = ((s.kind = 12 /\ s.size = 0) \/
                                 s.header + s.count*s.stride = s.size))

\* Leaf-first sample keys A, B, AA, BA. A can also be an internal endpoint.
Paths == {"A","B","AA","BA"}
FoldInit == /\ job = "flame"
            /\ s = [n |-> 0, total |-> 0, root |-> 0, a |-> 0, b |-> 0,
                    aa |-> 0, ab |-> 0, self |-> Zero(Paths)]
FoldStep(p,w) ==
    s' = [s EXCEPT !.n = @+1, !.total = @+w, !.root = @+w,
                   !.a = @+w*Bit(p # "B"), !.b = @+w*Bit(p = "B"),
                   !.aa = @+w*Bit(p = "AA"), !.ab = @+w*Bit(p = "BA"),
                   !.self[p] = @+w]
FlameOK == job = "flame" =>
    /\ s.root = s.total /\ s.root = s.a + s.b
    /\ s.a = s.self["A"] + s.aa + s.ab /\ s.a >= s.self["A"]
    /\ s.b = s.self["B"] /\ s.aa = s.self["AA"] /\ s.ab = s.self["BA"]
    /\ s.total = s.self["A"] + s.self["B"] + s.self["AA"] + s.self["BA"]

Init == FmtInit \/ LintInit \/ PathInit \/ ReportInit \/ CovInit \/ FrameInit \/ FoldInit
Next == /\ UNCHANGED job
        /\ CASE job = "format" -> FmtNext
             [] job = "lint" -> IF Len(s.events) < Bound THEN \E e \in 0..4 : LintStep(e) ELSE UNCHANGED s
             [] job = "paths" -> IF Len(s.rules) < Bound THEN \E r \in 1..5 : PathStep(r) ELSE UNCHANGED s
             [] job = "report" -> IF Len(s.raw) < Bound THEN \E d \in 1..4 : ReportStep(d) ELSE UNCHANGED s
             [] job = "coverage" -> IF Len(s.runs) < 3 THEN
                    \E l \in Lines, b \in 0..1, obs \in Observations : CovStep(l,b,obs)
                    ELSE UNCHANGED s
             [] job = "frame" -> FrameNext
             [] job = "flame" -> IF s.n < Bound THEN \E p \in Paths, w \in 0..2 : FoldStep(p,w) ELSE UNCHANGED s
Spec == Init /\ [][Next]_vars
=============================================================================
