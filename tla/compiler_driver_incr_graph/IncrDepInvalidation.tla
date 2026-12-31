------------------------ MODULE IncrDepInvalidation ------------------------
EXTENDS Naturals, FiniteSets
CONSTANT Fault
VARIABLES seeds, seen, todo, phase, final, pending, artifacts
vars == <<seeds, seen, todo, phase, final, pending, artifacts>>

\* Event i dirties the API of declaration i, i+4 dirties its body.
\* Edges point to affected uses. 1 -> 6 -> 2 models an inferred type,
\* 6 <-> 7 optimization effects. Declaration 4 is isolated.
Events == 1..8
Uses == <<{6,3}, {3}, {5}, {}, {7}, {2,7}, {6}, {}>>
Users(e) == IF Fault = "oneHop" /\ e \notin seeds THEN {} ELSE Uses[e]
\* Independent specification by closed supersets of the seed events.
Closed(s) == \A e \in s : Uses[e] \subseteq s
ClosedSets == {s \in SUBSET Events : Closed(s)}
Closure == {e \in Events : \A s \in ClosedSets : seeds \subseteq s => e \in s}
Terminal == {"error","ok"}

Init == /\ seeds \in (SUBSET {1,5,6,8}) \cup {Events}
        /\ seen = seeds /\ todo = seeds /\ phase = "diff"
        /\ final = "old" /\ pending = FALSE /\ artifacts = "old"

Visit(e) ==
    /\ phase = "diff" /\ e \in todo
    /\ todo' = (todo \ {e}) \cup (Users(e) \ seen)
    /\ seen' = seen \cup Users(e)
    /\ UNCHANGED <<seeds,phase,final,pending,artifacts>>

\* Driver path only. Full fallback starts with all declarations dirty.
Invalidate ==
    /\ phase = "diff" /\ todo = {}
    /\ phase' = "codegen" /\ final' = "absent"
    /\ UNCHANGED <<seeds,seen,todo,pending,artifacts>>
Stage ==
    /\ phase = "codegen" /\ phase' = "backend"
    /\ pending' = TRUE /\ artifacts' = "partial"
    /\ UNCHANGED <<seeds,seen,todo,final>>
FinishBackend ==
    /\ phase = "backend" /\ phase' = "copy"
    /\ UNCHANGED <<seeds,seen,todo,final,pending,artifacts>>
FinishCopies ==
    /\ phase = "copy" /\ phase' = "commit" /\ artifacts' = "new"
    /\ UNCHANGED <<seeds,seen,todo,final,pending>>
Publish ==
    /\ phase = "commit" /\ pending
    /\ phase' = "ok" /\ final' = "new" /\ pending' = FALSE
    /\ UNCHANGED <<seeds,seen,todo,artifacts>>
Abort ==
    /\ phase \notin Terminal /\ todo = {}
    /\ phase' = "error" /\ pending' = FALSE
    /\ final' = IF Fault = "leak" /\ pending THEN "new" ELSE final
    /\ UNCHANGED <<seeds,seen,todo,artifacts>>
Next == (\E e \in Events : Visit(e)) \/ Invalidate \/ Stage \/ FinishBackend
        \/ FinishCopies \/ Publish \/ Abort \/ (phase \in Terminal /\ UNCHANGED vars)

Safety ==
    /\ todo \subseteq seen /\ seeds \subseteq seen /\ seen \subseteq Closure
    /\ (todo = {} => seen = Closure)
    /\ (pending <=> phase \in {"backend","copy","commit"})
    /\ (final = "new" <=> phase = "ok")
    /\ (final = "new" => artifacts = "new")
    /\ (final = "old" => artifacts = "old")
    /\ (phase \in Terminal => ~pending /\ todo = {})
=============================================================================
