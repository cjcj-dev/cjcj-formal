--------------------------- MODULE RegexMatcher ----------------------------
EXTENDS Integers, Sequences

\* Group-enabled search loop (regex.cj:414-455,493-499,708-737).
\* Model (a)?(b*) and (a)?(b+) with explicit candidate and greedy steps.
\* 0 = a, 1 = b, 2 = other lead or ASCII, 3 = continuation.
CONSTANT MaxBytes
VARIABLES n, data, utf, plus, offset, start, finish, phase, groups, previous
fixed == <<n, data, utf, plus>>
vars == <<fixed, offset, start, finish, phase, groups, previous>>
Unset == <<-1,-1>>
Layout ==
    \A i \in 0..(n-1) : data[i] = 3 =>
        \E j \in 0..(i-1) :
            /\ i-j <= 3 /\ data[j] = 2
            /\ \A k \in (j+1)..i : data[k] = 3
Boundary(p) == p = n \/ (p \in 0..(n-1) /\ (~utf \/ data[p] # 3))
Ahead(p) == {q \in (p+1)..(n+1) : Boundary(q) \/ q = n+1}
Advance(p) == CHOOSE q \in Ahead(p) : \A r \in Ahead(p) : q <= r
IsA(p) == p < n /\ data[p] = 0
IsB(p) == p < n /\ data[p] = 1
Split(p) == IF IsA(p) THEN p+1 ELSE p

Init ==
    /\ n \in 0..MaxBytes
    /\ data \in [0..(n-1) -> 0..3] /\ Layout
    /\ utf \in BOOLEAN /\ plus \in BOOLEAN
    /\ offset = 0 /\ start = 0 /\ finish = 0 /\ previous = -1
    /\ phase = "try" /\ groups = <<>>

Try ==
    /\ phase = "try" /\ start <= n
    /\ finish' = Split(start)
    /\ phase' = "run"
    /\ UNCHANGED <<fixed, offset, start, groups, previous>>

Consume ==
    /\ phase = "run" /\ IsB(finish)
    /\ finish' = finish+1
    /\ UNCHANGED <<fixed, offset, start, phase, groups, previous>>

Close == phase = "run" /\ ~IsB(finish)
Miss == plus /\ finish = Split(start)
Retry ==
    /\ Close /\ Miss
    /\ start' = Advance(start) /\ finish' = start'
    /\ phase' = "try"
    /\ UNCHANGED <<fixed, offset, groups, previous>>

\* Group 2 always participates, even if empty. The missing first pair
\* therefore survives in the copied vector as UNSET, rather than vanishing.
Emit ==
    /\ Close /\ ~Miss
    /\ groups' = << <<start,finish>>,
                     IF IsA(start) THEN <<start,start+1>> ELSE Unset,
                     <<Split(start),finish>> >>
    /\ previous' = offset
    /\ offset' = IF finish = start THEN Advance(finish) ELSE finish
    /\ start' = offset' /\ finish' = offset' /\ phase' = "try"
    /\ UNCHANGED fixed

Done == phase = "try" /\ start > n
Step == Try \/ Consume \/ Retry \/ Emit
Next == Step \/ (Done /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars /\ WF_vars(Step)

CursorBounds ==
    /\ phase \in {"try","run"}
    /\ offset \in 0..(n+1) /\ start \in offset..(n+1)
    /\ finish \in start..(n+1)
    /\ \A p \in {offset,start,finish} : Boundary(p) \/ p = n+1
    /\ phase = "try" => finish = start
    /\ phase = "run" => (start <= n /\ finish \in Split(start)..n)
Progress ==
    /\ previous < offset
    /\ IF groups = <<>> THEN offset = 0 /\ previous = -1
       ELSE LET s == groups[1][1]
                e == groups[1][2]
            IN /\ previous <= s
               /\ IF s = e THEN offset > e /\ (\A i \in (e+1)..(offset-1) : ~Boundary(i))
                  ELSE offset = e
Valid(pair) == Boundary(pair[1]) /\ Boundary(pair[2]) /\ pair[1] <= pair[2]
Captures ==
    groups # <<>> =>
        LET s == groups[1][1]
            e == groups[1][2]
            b == groups[3][1]
        IN /\ Len(groups) = 3 /\ Valid(groups[1]) /\ Valid(groups[3])
           /\ groups[3][2] = e /\ ~IsB(e)
           /\ plus => b < e
           /\ \A i \in b..(e-1) : IsB(i)
           /\ IF groups[2] = Unset THEN b = s /\ ~IsA(s)
              ELSE Valid(groups[2]) /\ groups[2] = <<s,b>> /\ b = s+1 /\ IsA(s)
\* Every skipped start really was impossible. This also covers exhaustion.
Leftmost == \A i \in offset..(start-1) :
                Boundary(i) => (plus /\ ~IsB(Split(i)))
Terminates == <>Done
=============================================================================
