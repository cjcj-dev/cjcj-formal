------------------------- MODULE SpecToolsQuality -------------------------
EXTENDS Naturals, Sequences, FiniteSets, TLC
CONSTANT Fault
VARIABLES task, x, i, a
vars == <<task,x,i,a>>
N == 1..3
K == 1..2
Rows(S) == [N -> S]
Zero(S) == [k \in S |-> 0]
Pos(s) == {<<j,s[j]>> : j \in DOMAIN s}
Units(f) == UNION {{<<k,j>> : j \in 1..f[k]} : k \in DOMAIN f}
Min2(u,v) == IF u < v THEN u ELSE v
Max2(u,v) == IF u > v THEN u ELSE v

\* Helper 1 is the test. One call site per helper with zero or more targets.
\* Seeds are none, conditional, guaranteed. Sleep sites are lexical in the
\* executing test. @Skip suppresses only the two assertion diagnostics.
Graphs == {<<{2},{3},{}>>, <<{2},{3},{1}>>, <<{2,3},{},{2}>>, <<{1},{},{}>>}
LintInit == /\ task = "lint" /\ x \in Graphs \X Rows(0..2) \X BOOLEAN \X BOOLEAN
            /\ a = <<{},{}>>
Grow(s,m) == s \cup {j \in N :
   IF m THEN x[2][j] = 2 \/ (x[1][j] # {} /\ x[1][j] \subseteq s)
   ELSE x[2][j] > 0 \/ x[1][j] \cap s # {}}
\* Independent declarative semantics: intersection of all pre-fixed points.
Closed(s,m) == \A j \in N \ s :
    IF m THEN x[2][j] # 2 /\ (x[1][j] = {} \/ \E k \in x[1][j] : k \notin s)
    ELSE x[2][j] = 0 /\ \A k \in x[1][j] : k \notin s
Least(m) == {j \in N : \A s \in SUBSET N : Closed(s,m) => j \in s}
LintFacts(y,z,r) == {<<"any",j>> : j \in y} \cup {<<"must",j>> : j \in z}
                   \cup {<<"G.TST",j>> : j \in r}
LintOut == LintFacts(a[1],a[2],
     (IF x[3] /\ Fault # "sleep" THEN {2} ELSE {}) \cup
     (IF x[4] THEN {} ELSE IF 1 \notin a[1] THEN {1}
      ELSE IF 1 \notin a[2] THEN {3} ELSE {}))
LintRef == LET y == Least(FALSE)   z == Least(TRUE)
           IN LintFacts(y,z,{j \in N : CASE j = 1 -> ~x[4] /\ 1 \notin y
                                            [] j = 2 -> x[3]
                                            [] j = 3 -> ~x[4] /\ 1 \in y \ z})

\* Two normalized (file,rule,description) buckets. 1 and 2 denote the
\* equivalent flags. 0 disables the gate but still outputs every row.
GateInit == /\ task = "gate" /\ x \in [K -> 0..2] \X Rows(K) \X (0..2)
            /\ a = <<IF x[3]=0 THEN Zero(K) ELSE x[1],{}>>
GateNext == LET k == x[2][i+1]
            IN IF a[1][k] = 0 THEN <<a[1], a[2] \cup {i+1}>>
               ELSE IF Fault = "reuse" THEN a
               ELSE <<[a[1] EXCEPT ![k] = @-1],a[2]>>
Seen(k,j) == Cardinality({p \in 1..j : x[2][p] = k})
Credit(k) == IF x[3]=0 THEN 0 ELSE x[1][k]
GateFacts(r,b,fail) == {<<"new",j>> : j \in r} \cup
    {<<"left",u>> : u \in Units(b)} \cup (IF fail THEN {<<"fail",0>>} ELSE {})
GateRef == GateFacts({j \in N : Seen(x[2][j],j) > Credit(x[2][j])},
    [k \in K |-> Max2(Credit(k),Seen(k,3))-Seen(k,3)],
    x[3] # 0 /\ \E k \in K : Seen(k,3) > x[1][k])

\* Lexical atoms carry exact payloads. Even codes are canonical. An opaque
\* literal cannot be changed. A trailing // must end BEFORE the closing brace.
Atoms == <<"//c  ","//c","@local !","@local!","@local ?","@local?",
           "${a+b //c\n}","${a + b //c\n}","raw  text">>
FmtInit == /\ task = "fmt" /\ x \in Rows(1..9) \X {{1,2,3},{2}}
           /\ a = <<>>
Layout(t) == CASE t=1 -> 2 [] t=2 /\ Fault="drift" -> 1 [] t=3 -> 4 [] t=5 -> 6
                  [] t=7 -> IF Fault="literal" THEN 9 ELSE 8 [] OTHER -> t
FmtNext == Append(a,IF i+1 \in x[2] THEN Layout(x[1][i+1]) ELSE x[1][i+1])
FmtRef == Pos([j \in N |-> Atoms[IF j \notin x[2] \/ x[1][j]=9 THEN x[1][j]
                              ELSE 2*((x[1][j]+1) \div 2)]])
Stable == IF task="fmt" THEN \A j \in x[2] : Layout(a[j])=a[j] ELSE TRUE

\* Coverage event: line, priority (noncode/miss/hit), branch (0 absent), count.
Events == {<<1,0,0,0>>,<<1,1,1,0>>,<<1,2,1,2>>,<<1,2,2,1>>,
           <<2,1,0,0>>,<<2,2,1,1>>}
B == K \X K
CovInit == /\ task="cov" /\ x \in Rows(Events)
           /\ a= <<Zero(K),{},Zero(B)>>
CovNext == LET e == x[i+1]   key == <<e[1],e[3]>>
               line == [a[1] EXCEPT ![e[1]]=Max2(@,e[2])]
           IN IF e[3]=0 THEN <<line,a[2],a[3]>>
              ELSE <<line, a[2] \cup {key}, [a[3] EXCEPT ![key]=
                  IF Fault="overwrite" THEN e[4] ELSE Min2(3,@+e[4])]>>
CovFacts(l,b,c) == {<<"line",u>> : u \in Units(l)} \cup
                   {<<"branch",k>> : k \in b} \cup {<<"count",u>> : u \in Units(c)}
Mass(k,j) == IF <<x[j][1],x[j][3]>> = k THEN x[j][4] ELSE 0
CovRef == CovFacts([k \in K |-> IF \E j \in N : x[j][1]=k /\ x[j][2]=2 THEN 2
                                ELSE IF \E j \in N : x[j][1]=k /\ x[j][2]=1 THEN 1 ELSE 0],
   {k \in B : \E j \in N : k= <<x[j][1],x[j][3]>>},
   [k \in B |-> Min2(3,Mass(k,1)+Mass(k,2)+Mass(k,3))])

\* Leaf first. 0 represents a missing caller. Keep repeated frames in
\* root-first flame paths but count a symbol only once per inclusive sample.
Stacks == K \X (0..2)
ProfInit == /\ task="prof" /\ x \in Rows(Stacks)
            /\ a= <<Zero(K),Zero(K),Zero(Stacks)>>
ProfNext == LET l == x[i+1][1]   c == x[i+1][2]
                p == IF c=0 THEN <<l,0>> ELSE <<c,l>>
            IN <<[a[1] EXCEPT ![l]=@+1],
                 [k \in K |-> a[2][k]+(IF k=l \/ k=c THEN 1 ELSE 0)
                       +(IF Fault="recursion" /\ k=l /\ k=c THEN 1 ELSE 0)],
                 [a[3] EXCEPT ![p]=@+1]>>
ProfFacts(f,g,h) == {<<"self",u>> : u \in Units(f)} \cup
    {<<"inclusive",u>> : u \in Units(g)} \cup {<<"path",u>> : u \in Units(h)}
ProfRef == ProfFacts([k \in K |-> Cardinality({j \in N : x[j][1]=k})],
    [k \in K |-> Cardinality({j \in N : k \in {x[j][1],x[j][2]}})],
    [p \in Stacks |-> Cardinality({j \in N : x[j]=
                    IF p[2]=0 THEN p ELSE <<p[2],p[1]>>})])

\* Trace atoms: message, unknown frame, mapped, exact underscore mapping,
\* runtime frame, decorated alias. Preserve order and repeated occurrences.
TraceInit == /\ task="trace" /\ x \in Rows(1..6) /\ a= <<>>
TraceNext == LET t == x[i+1] IN
    IF t=5 THEN a ELSE Append(a,CASE t=3 \/ t=6 -> 7
                               [] t=4 /\ Fault # "underscore" -> 8 [] OTHER -> t)
TraceRef == Pos(SelectSeq([j \in N |-> <<1,2,7,8,5,7>>[x[j]]],LAMBDA v : v # 5))

Init == i=0 /\ (LintInit \/ GateInit \/ FmtInit \/ CovInit \/ ProfInit \/ TraceInit)
Step == /\ i<3 /\ i'=i+1 /\ UNCHANGED <<task,x>>
        /\ a' = CASE task="lint" -> IF Fault="early" /\ i=2 THEN a ELSE <<Grow(a[1],FALSE),Grow(a[2],TRUE)>>
                  [] task="gate" -> GateNext [] task="fmt" -> FmtNext
                  [] task="cov" -> CovNext [] task="prof" -> ProfNext
                  [] task="trace" -> TraceNext
Next == Step \/ (i=3 /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars /\ WF_vars(Step)
Done == <>(i=3)
Observed == CASE task="lint" -> LintOut
              [] task="gate" -> GateFacts(a[2],a[1],x[3] # 0 /\ a[2] # {})
              [] task="fmt" -> Pos([j \in DOMAIN a |-> Atoms[a[j]]])
              [] task="cov" -> CovFacts(a[1],a[2],a[3])
              [] task="prof" -> ProfFacts(a[1],a[2],a[3])
              [] task="trace" -> Pos(a)
Expected == CASE task="lint" -> LintRef [] task="gate" -> GateRef
              [] task="fmt" -> FmtRef [] task="cov" -> CovRef
              [] task="prof" -> ProfRef [] task="trace" -> TraceRef
Soundness == i=3 => Observed \subseteq Expected
Completeness == i=3 => Expected \subseteq Observed
Idempotence == i=3 => Stable
TypeOK ==
    /\ i \in 0..3
    /\ CASE task="lint" -> a[2] \subseteq a[1] /\ a[1] \subseteq N
         [] task="gate" -> a[1] \in [K -> 0..2] /\ a[2] \subseteq 1..i
         [] task="fmt" -> Len(a)=i /\ \A j \in 1..i : a[j] \in 1..9
         [] task="cov" -> a[1] \in [K -> 0..2] /\ a[2] \subseteq B /\ a[3] \in [B -> 0..3]
         [] task="prof" -> a[1] \in [K -> 0..i] /\ a[2] \in [K -> 0..i] /\ a[3] \in [Stacks -> 0..i]
         [] task="trace" -> Len(a)<=i /\ \A j \in DOMAIN a : a[j] \in {1,2,7,8}
Conservation ==
    CASE task="gate" -> \A k \in K :
             Credit(k) + Cardinality({j \in a[2] : x[2][j]=k}) = Seen(k,i) + a[1][k]
      [] task="prof" -> Cardinality(Units(a[1])) = i /\ Cardinality(Units(a[3])) = i
      [] task="cov" -> \A k \in B : a[3][k]>0 => k \in a[2] /\ a[1][k[1]]=2
      [] task="trace" -> Len(a) = Cardinality({j \in 1..i : x[j] # 5})
      [] task="fmt" -> \A j \in (1..i) \ x[2] : x[1][j]=a[j]
      [] task="lint" -> i<3 \/ (Closed(a[1],FALSE) /\ Closed(a[2],TRUE))
=============================================================================
