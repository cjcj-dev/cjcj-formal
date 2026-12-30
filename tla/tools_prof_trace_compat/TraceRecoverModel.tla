------------------------- MODULE TraceRecoverModel -------------------------
EXTENDS Naturals, Sequences, FiniteSets

\* Nonempty mapping lines in file order. Bad stands for a wrong field count.
\* Frames use SOURCE:0 and successful identity demangling. A token in
\* the output is <<display name, path>>, or <<raw input, "raw">> on a miss.
CONSTANTS MaxRows, MaxLines
Keys == {"x", "y"}
Names == {"A", "B", "user.main"}
Paths == {"", "p", "q"}
Rows == [orig : Names, key : Keys, path : Paths]
Bad == [orig |-> "", key |-> "", path |-> ""]
Lines == {"x", "_x", "y", "z", "text"}
Empty == <<"", "">>

VARIABLES phase, rows, inverse, input, output
vars == <<phase, rows, inverse, input, output>>

Init ==
    /\ phase = "load"
    /\ rows = <<>>
    /\ inverse = [k \in Keys |-> Empty]
    /\ input = <<>> /\ output = <<>>

\* getMapping updates one slot, keeping an earlier path on an empty repeat.
Load(r) ==
    /\ rows' = Append(rows, r)
    /\ UNCHANGED <<input, output>>
    /\ IF r = Bad THEN
           /\ phase' = "error" /\ UNCHANGED inverse
       ELSE LET old == inverse[r.key]
                conflict == old # Empty /\
                    (old[1] # r.orig \/
                     (old[2] # "" /\ r.path # "" /\ old[2] # r.path))
            IN /\ phase' = IF conflict THEN "error" ELSE "load"
               /\ inverse' = IF conflict \/ (old # Empty /\ r.path = "")
                             THEN inverse
                             ELSE [inverse EXCEPT ![r.key] = <<r.orig, r.path>>]

Scan(s) ==
    LET k == IF s = "_x" THEN "x" ELSE s
        hit == IF k \in Keys THEN inverse[k] ELSE Empty
    IN /\ input' = Append(input, s)
       /\ output' = IF hit = Empty THEN Append(output, <<s, "raw">>)
                    ELSE IF hit[1] = "user.main" THEN output
                    ELSE Append(output, hit)
       /\ UNCHANGED <<phase, rows, inverse>>

Next ==
    \/ /\ phase = "load" /\ Len(rows) < MaxRows
       /\ \E r \in Rows \cup {Bad} : Load(r)
    \/ /\ phase = "load" /\ phase' = "scan"
       /\ UNCHANGED <<rows, inverse, input, output>>
    \/ /\ phase = "scan" /\ Len(input) < MaxLines
       /\ \E s \in Lines : Scan(s)
    \/ /\ (phase = "error" \/ (phase = "scan" /\ Len(input) = MaxLines))
       /\ UNCHANGED vars

\* Specification by sets of candidates, independent of insertion order.
AllRows(n) == {rows[i] : i \in 1..n}
ForKey(n,k) == {r \in AllRows(n) : r.key = k}
Originals(n,k) == {r.orig : r \in ForKey(n,k)}
Sources(n,k) == {r.path : r \in ForKey(n,k)} \ {""}
Valid(n) ==
    /\ Bad \notin AllRows(n)
    /\ \A k \in Keys : Cardinality(Originals(n,k)) <= 1 /\
                       Cardinality(Sources(n,k)) <= 1
Accepted == IF phase = "error" THEN Len(rows)-1 ELSE Len(rows)

TypeOK ==
    /\ phase \in {"load", "scan", "error"}
    /\ Len(rows) <= MaxRows /\ AllRows(Len(rows)) \subseteq Rows \cup {Bad}
    /\ inverse \in [Keys -> (Names \X Paths) \cup {Empty}]
    /\ Len(input) <= MaxLines /\ \A i \in DOMAIN input : input[i] \in Lines
    /\ Len(output) <= Len(input)
RejectExactly ==
    /\ (phase = "error") <=> ~Valid(Len(rows))
    /\ Valid(Accepted)
NoEarlyRecovery == phase # "scan" => (input = <<>> /\ output = <<>>)
ExactInverse ==
    \A k \in Keys :
        LET v == inverse[k]
        IN /\ Originals(Accepted,k) = ({v[1]} \ {""})
           /\ Sources(Accepted,k) = ({v[2]} \ {""})

\* Rank each surviving line by the number of surviving input positions.
Matches(i) == {k \in Keys : input[i] = k \/ (k = "x" /\ input[i] = "_x")}
Keep(i) == \A k \in Matches(i) : inverse[k][1] # "user.main"
Rank(i) == Cardinality({j \in 1..i : Keep(j)})
OrderedRecovery ==
    /\ Len(output) = Rank(Len(input))
    /\ \A i \in DOMAIN input :
        Keep(i) =>
            LET hits == {inverse[k] : k \in Matches(i)} \ {Empty}
            IN IF hits = {} THEN output[Rank(i)] = <<input[i], "raw">>
               ELSE hits = {output[Rank(i)]}
=============================================================================
