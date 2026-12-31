------------------------- MODULE UrlNormalizeModel -------------------------
EXTENDS Naturals, Sequences
CONSTANTS Bound, LeakParent
VARIABLES todo, out, first, replay, fuel
vars == <<todo, out, first, replay, fuel>>

\* Raw tokens include their leading slash, exactly like url_util.cj case E.
\* "/" is an empty segment. Ordinary names also represent escapes like %2E.
Bare == {"a","b",".",".."}
Slash == {"/a","/b","/","/.","/.."}
Paths == {<<>>} \cup UNION {
    {<<x>> \o xs : x \in Bare \cup Slash, xs \in [1..n -> Slash]}
       : n \in 0..(Bound - 1)}
Init == /\ todo \in Paths /\ out = <<>> /\ first = <<>>
        /\ replay = FALSE /\ fuel = 2 * Len(todo) + 1

\* A drops a following slash too. If that slash has a name it becomes bare.
DropSlash(xs) ==
    IF Head(xs) = "/" THEN Tail(xs)
    ELSE <<CASE Head(xs) = "/." -> "."
             [] Head(xs) = "/.." -> ".."
             [] Head(xs) = "/a" -> "a"
             [] OTHER -> "b">> \o Tail(xs)
Pop(xs) == IF xs = <<>> THEN xs ELSE SubSeq(xs, 1, Len(xs) - 1)
Step ==
    LET x == Head(todo)
        xs == Tail(todo)
        base == IF x = "/.." THEN Pop(out) ELSE out
    IN /\ CASE x \in {".",".."} ->                  \* A, D
                   /\ todo' = IF xs = <<>> THEN xs ELSE DropSlash(xs)
                   /\ out' = out
            \* LeakParent sends "/.." to the ordinary copy branch.
            [] (x = "/." \/ (x = "/.." /\ ~LeakParent)) ->  \* B, C
                   /\ todo' = xs
                   /\ out' = IF xs = <<>> THEN Append(base,"/") ELSE base
            [] OTHER ->                              \* E
                   /\ todo' = xs /\ out' = Append(out,x)
       /\ UNCHANGED <<first, replay>> /\ fuel' = fuel - 1
Restart == /\ replay' = TRUE /\ first' = out /\ todo' = out
           /\ out' = <<>> /\ fuel' = fuel - 1
Next == IF todo # <<>> THEN Step
        ELSE IF ~replay THEN Restart ELSE UNCHANGED vars
Spec == Init /\ [][Next]_vars /\ WF_vars(Next)
Termination == <>(replay /\ todo = <<>>)

\* Each move consumes at least one token and emits at most one. Restart
\* spends one unit, and a clean path must copy exactly on the second pass.
Budget == IF replay THEN Len(todo) <= fuel
          ELSE Len(out) + 2 * Len(todo) + 1 <= fuel
Normal == /\ Len(out) <= Bound
          /\ \A i \in DOMAIN out :
              out[i] \in {"/a","/b","/"} \/ (i = 1 /\ out[i] \in {"a","b"})
Idempotent == replay => out \o todo = first
============================================================================
