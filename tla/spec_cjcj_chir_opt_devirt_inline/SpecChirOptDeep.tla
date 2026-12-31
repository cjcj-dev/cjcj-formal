--------------------------- MODULE SpecChirOptDeep ---------------------------
EXTENDS Integers, Sequences
CONSTANT Fault
VARIABLES p, pc, fact, edit, obs
vars == <<p, pc, fact, edit, obs>>

\* One local rewrite per program. a,b,c,d have pass-specific meanings.
\* 1 two dispatch entries (method*2 + self), dynamic class, proof mode
\* 2 site (ordinary, try, recursive, unsupported, no fuel), first/second
\*   callee faults and caller suffix fault
\* 3 signed 3-bit ADD, policy (throw/wrap/saturate), known operands
\* 4 root (none, user, metadata), op (pure, wrapping, checked, store),
\*   operand and valid no-overflow certificate
\* 5 predecessor definitions (0 unknown, 1/2 stores, 3 load), taken edge,
\*   intervening effect (none, private call, aliasing call, member store)
\* 6 interval, actual first index, second index in a 2 by 2 VArray
D == {1} \X (0..3) \X (0..3) \X (0..1) \X (0..3)
I == {2} \X (0..4) \X (0..1) \X (0..1) \X (0..1)
C == {3} \X (-4..3) \X (-4..3) \X (0..2) \X (0..1)
L == {t \in {4} \X (0..2) \X (0..3) \X (2..3) \X (0..1) :
        t[3] # 2 \/ t[4] < 3 \/ t[5] = 0}
R == {5} \X (0..3) \X (0..3) \X (0..1) \X (0..3)
B == {t \in {6} \X (-1..2) \X (-1..2) \X (-1..2) \X (-1..2) :
        t[2] <= t[4] /\ t[4] <= t[3]}
Programs == D \cup I \cup C \cup L \cup R \cup B

\* Minimal discriminating inputs. 1 weakens safety, 2 suppresses an edit.
Bad == {<<1,0,1,1,1>>, <<2,1,1,1,1>>, <<3,3,1,0,1>>,
        <<4,0,2,3,0>>, <<5,1,1,0,2>>, <<6,0,1,1,2>>}
Miss == {<<1,2,2,1,1>>, <<2,1,0,1,0>>, <<3,3,2,1,1>>,
         <<4,0,1,3,0>>, <<5,3,3,1,1>>, <<6,0,1,1,0>>}
Inputs == CASE Fault = 0 -> Programs [] Fault = 1 -> Bad [] Fault = 2 -> Miss

k == p[1]
a == p[2]
b == p[3]
c == p[4]
d == p[5]
Runtime == IF c = 0 THEN a ELSE b
InRange(x) == x >= 0 /\ x < 2
Wrap(x) == ((x+4) % 8) - 4

\* Observations are result, first exception, dispatch entry, and event
\* trace. Event digits 1/2 are callee sites, 3 suffix, 4 handler, 5 write.
Ok(x) == <<x,0,-1,0>>
Fail(e) == <<0,e,-1,0>>
CallRef ==
    IF b = 1 THEN <<0,1,-1,IF a = 0 THEN 1 ELSE 14>>
    ELSE IF c = 1 THEN <<0,2,-1,IF a = 0 THEN 12 ELSE 124>>
    ELSE IF d = 1 THEN <<0,3,-1,123>> ELSE <<7,0,-1,123>>
AddRef ==
    LET s == a+b IN
    IF s \in -4..3 THEN Ok(s)
    ELSE CASE c = 0 -> Fail(5)
           [] c = 1 -> Ok(IF s < -4 THEN s+8 ELSE s-8)
           [] c = 2 -> Ok(IF s < -4 THEN -4 ELSE 3)
DeadRef ==
    IF b = 3 THEN <<0,0,-1,5>>
    ELSE IF b = 2 /\ c = 3 THEN Fail(5)
    ELSE Ok(IF a = 0 THEN 0 ELSE Wrap(c+1))
LoadRef == Ok(IF d >= 2 THEN 9 ELSE IF Runtime = 0 THEN 8 ELSE Runtime)
ArrayRef == IF ~InRange(c) THEN Fail(6) ELSE IF ~InRange(d) THEN Fail(7)
            ELSE Ok(2*c+d)
Before == CASE k = 1 -> <<Runtime \div 2,0,Runtime,0>>
            [] k = 2 -> CallRef [] k = 3 -> AddRef [] k = 4 -> DeadRef
            [] k = 5 -> LoadRef [] k = 6 -> ArrayRef

\* Facts encode the target, eligibility, literal, liveness, reaching
\* expression or per-dimension check. -99 means no usable proof.
None == -99
Resolve == CASE d = 0 -> Runtime
             [] d = 1 /\ a = b -> a
             [] d = 2 /\ c = 0 -> a  \* exact RTTI hit, miss stays virtual
             [] OTHER -> None
Fold ==
    LET s == a+b IN IF d = 0 THEN None
    ELSE CASE c = 1 -> Wrap(s)
           [] c = 2 -> IF s > 3 THEN 3 ELSE IF s < -4 THEN -4 ELSE s
           [] OTHER -> IF s < -4 \/ s > 3 THEN None ELSE s
Analyze ==
    CASE k = 1 -> Resolve
      [] k = 2 -> IF a < 2 THEN a ELSE None
      [] k = 3 -> Fold
      [] k = 4 -> IF a # 0 \/ b = 3 \/ (b = 2 /\ d = 0) THEN None ELSE 0
      [] k = 5 -> IF a # b \/ a = 0 \/ d \in {2,3} THEN None ELSE a
      [] k = 6 -> IF a >= 0 /\ b < 2 /\ d >= 0 /\ d < 2 THEN 0 ELSE None

\* Mutants lose self agreement, reverse exception priority, wrap a
\* throwing sum, drop a live trap, ignore a kill or skip dimension two.
Unsafe == CASE k = 1 -> a [] k = 2 -> 2 [] k = 3 -> Wrap(a+b)
            [] k = 4 -> 0 [] k = 5 -> a [] k = 6 -> 0
Plan == CASE Fault = 1 -> Unsafe [] Fault = 2 -> None [] OTHER -> fact
Inline ==
    LET first == IF edit = 2 /\ c = 1 THEN 2
                 ELSE IF b = 1 THEN 1 ELSE IF c = 1 THEN 2 ELSE 0
        path == IF first = 1 THEN 1 ELSE 12
    IN IF first # 0 THEN <<0,first,-1,IF edit = 0 THEN path ELSE 10*path+4>>
       ELSE <<IF d = 1 THEN 0 ELSE 7,3*d,-1,10*path+3>>
After == IF edit = None THEN Before
         ELSE CASE k = 1 -> <<edit \div 2,0,edit,0>>
                [] k = 2 -> Inline [] k = 3 -> Ok(edit) [] k = 4 -> Ok(0)
                [] k = 5 -> Ok(edit) [] k = 6 -> Ok(2*c+d)

\* Independent positive obligations. For ranges quantify over all
\* represented values. No assumption about which concrete edge executes.
Must ==
    CASE k = 1 -> d = 0 \/ (d = 1 /\ {a,b} = {a}) \/ (d = 2 /\ c = 0)
      [] k = 2 -> a \in {0,1}
      [] k = 3 -> d = 1 /\ AddRef[2] = 0
      [] k = 4 -> a = 0 /\ (b \in {0,1} \/ (b = 2 /\ d = 1))
      [] k = 5 -> d < 2 /\ \E id \in 1..3 : {a,b} = {id}
      [] k = 6 -> \A i \in a..b : InRange(i) /\ InRange(d)

Init == /\ p \in Inputs /\ pc = 0 /\ fact = None /\ edit = None /\ obs = Ok(0)
Learn == /\ pc = 0 /\ pc' = 1 /\ fact' = Analyze /\ UNCHANGED <<p,edit,obs>>
Rewrite == /\ pc = 1 /\ pc' = 2 /\ edit' = Plan /\ UNCHANGED <<p,fact,obs>>
Run == /\ pc = 2 /\ pc' = 3 /\ obs' = After /\ UNCHANGED <<p,fact,edit>>
Next == Learn \/ Rewrite \/ Run \/ (pc = 3 /\ UNCHANGED vars)
TypeOK == /\ pc \in 0..3 /\ k \in 1..6 /\ Len(p) = 5
          /\ fact \in ({None} \cup (-4..3)) /\ edit \in ({None} \cup (-4..3))
          /\ Len(obs) = 4
Soundness == pc # 3 \/ obs = Before
Completeness == pc # 3 \/ ~Must \/ edit # None
=============================================================================
