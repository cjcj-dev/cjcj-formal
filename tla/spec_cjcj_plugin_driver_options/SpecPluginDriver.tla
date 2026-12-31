-------------------------- MODULE SpecPluginDriver --------------------------
EXTENDS Integers, Sequences, FiniteSets
CONSTANT Mutant
VARIABLE x
\* Disjoint component graphs. Each initial tuple fixes one environment.
\* Life: tag, SDK stages, output, pattern, package, failing hook, pc,
\*       event set (bits), saved metadata mask (-1 absent), live, failed.
\* PCs 0 describe, 1 parse, 2 sema, 3 early CJO, 4 pre, 5 post,
\* 6 publication/teardown, 7 codegen, 8 toolchain, 9 cleanup, 10 terminal.
\* Outputs 0 native, 1 interface, 2 CHIR, 3 emit raw, 4 emit opt.
\* Pattern 0 absent, 1 a, 2 a.*, 3 a.**. Packages a, a.b, a.b.c, ab.
\* Glob semantics are a proposed contract, see README.
Packages == << <<1>>, <<1,2>>, <<1,2,3>>, <<4>> >>
Match(p,q) ==
    LET s == Packages[q] IN
    p = 0 \/ (Head(s) = 1 /\ (p = 3 \/ Len(Tail(s)) = p - 1))
Allowed(p) == CASE p = 0 -> 1..4 [] p = 1 -> {1} [] p = 2 -> {2} [] p = 3 -> 1..3
Has(m,b) == (m \div b) % 2 = 1
Bits(m) == {b \in {1,2,4,8,16,32,64}: Has(m,b)}
Life(m,o,p,q,f) == <<1,m,o,p,q,f,0,0,-1,0,0>>
LifeInit ==
    { Life(m,o,p,q,0) : m \in 0..16, o \in 0..4, p \in 0..3, q \in 1..4 }
    \cup { Life(15,o,0,1,f) : o \in 0..4, f \in {1,2,4,8} }

LifeStep ==
  LET m == x[2]  o == x[3]  pc == x[7]
      lower == m >= 4
      hit == Match(x[4], x[5])
      bit == CASE pc = 1 -> 1 [] pc = 2 -> 2 [] pc = 4 -> 4 [] OTHER -> 8
      run == ((hit \/ Mutant = 1) /\ Has(m,bit) /\ ~(Mutant = 2 /\ bit = 2))
      advance == [x EXCEPT ![7] = @ + 1]
      save == [advance EXCEPT ![8] = @ + 16, ![9] = x[8] % 16]
  IN x' = CASE
      pc = 0 -> IF m \in 1..15 THEN [advance EXCEPT ![10] = 1]
                ELSE [x EXCEPT ![7] = 9, ![11] = 1]
   [] pc \in {1,2,4,5} ->
        IF ~run \/ (pc = 5 /\ o \in {2,3}) THEN advance
        ELSE IF bit = x[6] THEN [x EXCEPT ![7] = 9, ![11] = 1]
        ELSE [advance EXCEPT ![8] = @ + bit]
   [] pc = 3 -> IF lower \/ o = 2 THEN advance
                ELSE IF o = 1 THEN [save EXCEPT ![7] = 9] ELSE save
   [] pc = 6 -> LET done == IF lower \/ o = 2 THEN save ELSE advance
                IN [done EXCEPT ![10] = 0]
   [] pc \in {7,8} -> IF o = 0 THEN [advance EXCEPT ![8] = @ + (IF pc = 7 THEN 32 ELSE 64)]
                      ELSE [x EXCEPT ![7] = 9]
   [] pc = 9 -> [advance EXCEPT ![10] = 0]
   [] OTHER -> x

\* Independent obligation set for the terminal trace. A throwing hook
\* doesn't commit its edit. With only AST hooks all failures precede save.
Expected ==
    LET m == x[2]  o == x[3]  f == x[6]
        eligible == IF m \in 1..15 /\ x[5] \in Allowed(x[4]) THEN
                      {b \in 1..8 : b \in Bits(m) /\ (b # 8 \/ o \notin {2,3})}
                    ELSE {}
        bad == f \in eligible \/ m \notin 1..15
        hooks == IF bad THEN {b \in eligible : b < f} ELSE eligible
        outputs == IF bad THEN {} ELSE IF o = 0 THEN {16,32,64} ELSE {16}
    IN hooks \cup outputs
\* Worker: tag, persistent, history in base 5 (1 ok, 2 bad frame,
\* 3 timeout, 4 close), request count incl. closes, pid, sequence, launches.
WorkerInit == {<<2,p,0,0,0,0,0>> : p \in 0..1}
WorkerStep ==
  IF x[4] = 3 THEN x' = x ELSE
  \E e \in 1..4 :
    LET launch == e # 4 /\ x[5] = 0
        n == IF launch THEN x[7]+1 ELSE x[7]
        keep == x[2] = 1 /\ (e = 1 \/ (Mutant = 3 /\ e = 3))
    IN x' = <<2,x[2],5*x[3]+e,x[4]+1, IF keep THEN n ELSE 0,
                IF keep THEN x[6]+1 ELSE 0,n>>
Digit(i) == (x[3] \div (5^(x[4]-i))) % 5
Alive(i) == IF i = 0 THEN FALSE ELSE x[2] = 1 /\ Digit(i) = 1
Launches == Cardinality({i \in 1..x[4]: Digit(i) # 4 /\ ~Alive(i-1)})
SeqNo == Cardinality({i \in 1..x[4]: \A j \in i..x[4]: Alive(j)})
WorkerExpected == <<IF Alive(x[4]) THEN Launches ELSE 0,SeqNo,Launches>>

\* CLI: tag, target spelling class, sysroot (default/custom/missing),
\* feature (none/threads/async), output index, pc, arch, OS, root, accept.
\* arch x86=1 aarch64=2 wasm=3. OS linux, windows, darwin, ios, wasi,
\* wasip2, wasip3, js. First and last spelling are invalid and wasip1.
Arch == <<0,1,2,1,2,2,3,3,3,3,3>>
OS == <<0,1,1,2,3,4,5,6,7,8,5>>
CliInit == {<<3,t,r,f,o,0,0,0,0,0>> : t \in 1..11, r \in 0..2, f \in 0..2, o \in 0..6}
CliStep ==
  LET a == x[7]  s == x[8] r == x[3] f == x[4]
      root == IF r = 1 THEN 1 ELSE IF s \in {3,4} THEN 2 ELSE 0
      bad == a = 0 \/ x[5] = 6 \/ (s \in {6,7} /\ r = 2)
             \/ (f = 1 /\ (a # 3 \/ s \in {6,7})) \/ (f = 2 /\ s # 7)
  IN x' = CASE x[6] = 0 -> [x EXCEPT ![6]=1, ![7]=Arch[x[2]], ![8]=OS[x[2]]]
            [] x[6] = 1 -> [x EXCEPT ![6]=2, ![9]=root, ![10]=IF bad THEN 0 ELSE 1]
            [] OTHER -> x
CliOK == x[2] \in 2..11 /\ x[5] < 6 /\ (x[3] # 2 \/ x[2] \notin {8,9})
         /\ (x[4] = 0 \/ (x[4] = 1 /\ x[2] \in {7,10,11}) \/ (x[4] = 2 /\ x[2] = 9))
CliRoot == IF x[3] # 1 /\ x[2] \in {5,6} THEN 2 ELSE IF x[3]=1 THEN 1 ELSE 0

\* Two independent keys with values 1,2 (0 absent). Write, encode
\* sorted offset vector in base 3, then load. k=3 reserved, i=1 imported.
MetaInit == {<<4,a,b,k,i,v,0,a,b,0>> : a \in 0..2,b \in 0..2,k \in 1..3,i \in 0..1,v \in 1..2}
MetaStep ==
  LET step == [x EXCEPT ![7]=@+1] IN
  x' = CASE x[7] = 0 -> IF x[5]=1 \/ x[4]=3 THEN step
                         ELSE [step EXCEPT ![7+x[4]]=x[6]]
         [] x[7] = 1 -> [step EXCEPT ![10]=3*x[8]+x[9], ![8]=0, ![9]=0]
         [] x[7] = 2 -> [step EXCEPT ![8]=x[10] \div 3, ![9]=IF Mutant=4 THEN 0 ELSE x[10]%3]
         [] OTHER -> x
Pairs(a,b) == {i \in 1..2 : <<a,b>>[i] # 0}
Entries(a,b) == {<<i,<<a,b>>[i]>> : i \in Pairs(a,b)}
Wanted == IF x[5]=1 \/ x[4]=3 THEN Entries(x[2],x[3]) ELSE
          {p \in Entries(x[2],x[3]): p[1] # x[4]} \cup {<<x[4],x[6]>>}
Have == Entries(x[8],x[9])

\* Lexical scan of three argv tokens, before semantic validation.
\* 0 input, 1 --, 2 separated --target, 3 joined --plugin-arg=...,
\* 4 boolean --wasm-threads, 5 unknown. pc, positional-only, error.
ArgInit == {<<5,a,b,c,1,0,0>> : a \in 0..5,b \in 0..5,c \in 0..5}
ArgStep ==
  LET pc == x[5] IN
  IF pc=4 THEN x'=x ELSE
  LET token == x[pc+1]
      move == [x EXCEPT ![5]=pc+1]
  IN x' = CASE x[6]=1 -> move
            [] token=1 -> [move EXCEPT ![6]=1]
            [] token=5 \/ (token=2 /\ pc=3) -> [x EXCEPT ![5]=4,![7]=1]
            [] token=2 -> [x EXCEPT ![5]=pc+2]
            [] OTHER -> move
ArgLanguage ==
  LET single == {0,3,4} last == single \cup {1}
      a == x[2] b == x[3] c == x[4]
  IN a=1 \/ (a=2 /\ c \in last)
     \/ (a \in single /\ (b \in {1,2} \/ (b \in single /\ c \in last)))

Resolved ==
  LET arch == CASE x[2]=1 -> 0 [] x[2] \in {2,4} -> 1 [] x[2] >= 7 -> 3 [] OTHER -> 2
      sys == CASE x[2]=1 -> 0 [] x[2] \in {2,3} -> 1 [] x[2]=11 -> 5 [] OTHER -> x[2]-2
  IN x[7]=arch /\ x[8]=sys

Init == x \in ArgInit \cup LifeInit \cup WorkerInit \cup CliInit \cup MetaInit
Next == CASE x[1]=1 -> LifeStep [] x[1]=2 -> WorkerStep [] x[1]=3 -> CliStep [] x[1]=4 -> MetaStep [] x[1]=5 -> ArgStep
Soundness ==
  CASE x[1]=1 -> /\ Bits(x[8]) \subseteq Expected
                 /\ (x[7] \in {7,8,10} => x[10]=0)
                 /\ (x[9] # -1 => x[9]=x[8]%16)
                 /\ (x[11]=1 => 16 \notin Expected)
    [] x[1]=2 -> /\ x[5] <= WorkerExpected[1] /\ x[6] <= SeqNo /\ x[7] <= Launches
    [] x[1]=3 -> /\ (x[6]>0 => Resolved)
                 /\ (x[10]=1 => CliOK /\ x[9]=CliRoot)
    [] x[1]=4 -> x[7] \in {1,3} => Have \subseteq Wanted
    [] x[1]=5 -> (x[5]=4 /\ x[7]=0) => ArgLanguage
Completeness ==
  CASE x[1]=1 -> x[7]=10 => /\ Expected \subseteq Bits(x[8])
                             /\ (16 \in Expected => x[9] # -1)
                             /\ (16 \notin Expected => x[11]=1)
    [] x[1]=2 -> /\ x[5] >= WorkerExpected[1] /\ x[6] >= SeqNo /\ x[7] >= Launches
    [] x[1]=3 -> (x[6]=2 /\ CliOK) => x[10]=1 /\ x[9]=CliRoot
    [] x[1]=4 -> x[7] \in {1,3} => Wanted \subseteq Have
    [] x[1]=5 -> (x[5]=4 /\ ArgLanguage) => x[7]=0
=============================================================================
