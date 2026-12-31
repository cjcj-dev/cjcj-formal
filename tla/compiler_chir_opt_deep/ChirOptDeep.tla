---------------------------- MODULE ChirOptDeep ----------------------------
EXTENDS Integers, FiniteSets

\* Finite refinement model. Each input describes one function. The mark
\* and escape worklists can run in either order. Only commit after BOTH
\* reach a fixed point. Fault=0 is the contract, 1..8 remove one safeguard.
CONSTANT Fault
VARIABLES p, live, escaped, result
vars == <<p, live, escaped, result>>
Inputs == [x : {-4, 1, 3}, mode : {"throw", "wrap", "sat"},
           hierarchy : 0..3, publish : BOOLEAN, alias : BOOLEAN, index : -1..1]

\* Signed three-bit TRY_ADD(x,2). 9 denotes keeping a throwing operation.
Overflow == p.x > 1
Trap == p.mode = "throw" /\ Overflow
Fold == IF Trap /\ Fault # 1 THEN 9
        ELSE IF Overflow /\ p.mode = "sat" THEN 3
        ELSE ((p.x + 6) % 8) - 4

\* Resolve compares (method, declaring receiver), not just method IDs.
\* The last hierarchy has an unenumerated overriding implementation.
Known == CASE p.hierarchy = 1 -> {<<1,1>>, <<2,1>>}
           [] p.hierarchy = 2 -> {<<1,1>>, <<1,2>>}
           [] OTHER -> {<<1,1>>}
Runtime == IF p.hierarchy = 3 THEN Known \cup {<<2,2>>} ELSE Known
Resolve == IF p.hierarchy # 3 /\
              (Cardinality(Known) = 1 \/ (Fault = 2 /\ p.hierarchy = 2))
           THEN {<<1,1>>} ELSE {}

\* Blocks 0..6 contain branch, TRY_ADD, TRY_INVOKE, store, handler,
\* exit and unreachable code. 7,8 are SSA definitions, 9 a volatile
\* read, 10 a pure unused value. Block 3 has a feasible loop backedge.
Succ(b) == CASE b = 0 -> IF p.x < 0 THEN {2} ELSE {1}
             [] b = 1 -> IF Fold = 9 THEN {4} ELSE {3}
             [] b = 2 -> IF Fault = 3 THEN {3} ELSE {3,4}
             [] b = 3 -> {0,5}
             [] b = 4 -> {5}
             [] OTHER -> {}
Uses(b) == CASE b = 0 /\ Fault # 4 -> {9}
             [] b \in {3,4} -> {7}
             [] b = 7 -> {8}
             [] OTHER -> {}
Mark == live \cup UNION {Succ(b) \cup Uses(b) : b \in live}

\* An escaping environment holds a box containing another allocation.
\* 3 is a separate fixed-layout local. All slots have distinct addresses.
Seeds == IF p.publish THEN {0} ELSE {}
Children(i) == IF i < 2 THEN {i+1} ELSE {}
Propagate == IF Fault = 5 THEN escaped
             ELSE escaped \cup UNION {Children(i) : i \in escaped}

\* Store 1, then a possibly aliasing write of 2 and a load. A mutable
\* capture is boxed before the write. VArray shape [2,1], index [1,i].
Memory == IF p.alias THEN 2 ELSE 1
Commit == [literal |-> Fold, direct |-> Resolve, stack |-> (0..3) \ escaped,
           load |-> IF Fault = 6 \/ ~p.alias THEN 1 ELSE Memory,
           skip |-> Fault = 7 \/ (0 <= p.index /\ p.index < 1),
           captured |-> IF Fault = 8 THEN 1 ELSE Memory]
Pending == [literal |-> 0, direct |-> {}, stack |-> {}, load |-> 0,
            skip |-> FALSE, captured |-> 0]
Init == /\ p \in Inputs
        /\ live = {0} /\ escaped = Seeds /\ result = Pending
Next == \/ /\ live # Mark /\ live' = Mark /\ UNCHANGED <<p, escaped, result>>
        \/ /\ escaped # Propagate /\ escaped' = Propagate
           /\ UNCHANGED <<p, live, result>>
        \/ /\ live = Mark /\ escaped = Propagate
           /\ result' = Commit /\ UNCHANGED <<p, live, escaped>>

Done == result # Pending
TypeOK == /\ p \in Inputs /\ live \subseteq 0..10 /\ escaped \subseteq 0..3
          /\ result.literal \in (-4..3) \cup {9} /\ result.stack \subseteq 0..3
          /\ result.direct \subseteq Runtime /\ result.skip \in BOOLEAN
          /\ result.load \in 0..2 /\ result.captured \in 0..2
FoldOK == Done => result.literal =
    (IF Trap THEN 9 ELSE IF p.x + 2 <= 3 THEN p.x + 2
     ELSE IF p.mode = "wrap" THEN p.x - 6 ELSE 3)
DispatchOK == Done => (result.direct = {} \/ result.direct = Runtime)
\* Independent semantic oracle for all feasible paths and dependencies.
Paths == IF p.x < 0 THEN {0,2,3,4,5}
         ELSE IF Trap THEN {0,1,4,5} ELSE {0,1,3,5}
EdgesOK == Done => live \cap (0..6) = Paths
EffectsOK == Done => ({7,8,9} \subseteq live /\ 10 \notin live)
LifetimeOK == Done => (3 \in result.stack /\
    (p.publish => result.stack \cap {0,1,2} = {}))
LoadOK == Done => result.load = Memory
BoundsOK == Done => (result.skip => p.index = 0)
CaptureOK == Done => result.captured = Memory
=============================================================================
