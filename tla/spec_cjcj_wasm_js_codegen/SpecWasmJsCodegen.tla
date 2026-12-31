----------------------- MODULE SpecWasmJsCodegen -----------------------
EXTENDS Integers, Sequences
CONSTANT Mutant
VARIABLE st
\* st = <<family,input,phase,result>>. -1 is rejection, <> is a valid
\* empty post-stack. The checked lowering is a contract. Source deviations
\* are replayed separately so a known compiler bug cannot weaken an invariant.
No == <<-1>>
Ty == 1..4  \* i32, i64, f32, f64
\* opcodes in decimal. The last two calls use (i64,i32)->i32.
Ops == {106,124,146,160,81,167,173,40,55,16,17,27,26}
Sig(o) == CASE o = 106 -> <<1,1>> [] o = 124 \/ o = 81 -> <<2,2>>
            [] o = 146 -> <<3,3>> [] o = 160 -> <<4,4>>
            [] o = 167 -> <<2>> [] o \in {173,40} -> <<1>>
            [] o = 55 -> <<1,2>> [] o = 16 -> <<2,1>>
            [] o = 17 -> <<2,1,1>>
Post(o) == CASE o = 55 -> <<>> [] o \in {124,173} -> <<2>>
             [] o = 146 -> <<3>> [] o = 160 -> <<4>> [] OTHER -> <<1>>
StackRef(o,s) ==
  LET n == Len(s) IN
  IF o = 26 THEN IF n = 0 THEN No ELSE SubSeq(s,1,n-1)
  ELSE IF o = 27 THEN
    IF n < 3 THEN No ELSE
    IF s[n] = 1 /\ s[n-1] = s[n-2] THEN SubSeq(s,1,n-2) ELSE No
  ELSE LET m == n - Len(Sig(o)) IN
    IF m < 0 THEN No ELSE
    IF SubSeq(s,m+1,n) = Sig(o) THEN SubSeq(s,1,m) \o Post(o) ELSE No

\* Pop by depth, in reverse operand order. Type 0 denotes underflow.
StackImpl(o,s) ==
  LET n == Len(s)
      a == IF n >= 1 THEN s[n] ELSE 0
      b == IF n >= 2 THEN s[n-1] ELSE 0
      c == IF n >= 3 THEN s[n-2] ELSE 0
      pop(i) == SubSeq(s,1,n-i)
      bin(t,r) == IF a = t /\ b = t THEN Append(pop(2),r) ELSE No
  IN CASE o = 26 -> IF a = 0 THEN No ELSE pop(1)
       [] o = 27 -> IF a = 1 /\ b = c /\ c # 0 THEN Append(pop(3),b) ELSE No
       [] o = 55 -> IF a = 2 /\ b = 1 THEN pop(2) ELSE No
       [] o = 16 -> IF a = 1 /\ b = 2 THEN Append(pop(2),1) ELSE No
       [] o = 17 -> IF a = 1 /\ b = 1 /\ c = 2 THEN Append(pop(3),1) ELSE No
       [] o = 40 -> IF a = 1 THEN s ELSE No
       [] o = 167 -> IF a = 2 THEN Append(pop(1),1) ELSE No
       [] o = 173 -> IF a = 1 THEN Append(pop(1),2) ELSE No
       [] o = 106 -> bin(1,1) [] o = 124 -> bin(2,2) [] o = 81 -> bin(2,1)
       [] o = 146 -> bin(3,3) [] o = 160 -> bin(4,4)

\* One typed catch, an outer label at depth zero and an i32 tag.
\* Core permits either dialect in isolation. Components require try_table.
EHRef(x) ==
  IF x[2] = 2 \/ (x[1] # 0 /\ x[2] # 0) \/ x[4] # 1 \/ x[5] # 0
  THEN No ELSE <<x[3],x[3]>>
EHImpl(x) ==
  LET table == x[2] = 0 /\ x[5] < 1
      legacy == x[2] = 1 /\ x[1] = 0 /\ x[5] = 0
  IN IF (table \/ legacy) /\ x[4] = 1
     THEN IF x[3] = 0 THEN <<0,0>> ELSE <<1,x[4]>> ELSE No

Runes == {-1,0,36,127,128,2047,2048,55295,55296,57343,57344,65535,
          65536,128512,1114111,1114112}
Cont(r) == 128 + (r % 64)
Utf(r) ==
  IF r < 0 \/ r > 1114111 \/ (r >= 55296 /\ r - 55296 < 2048) THEN No
  ELSE IF r < 128 THEN <<r>>
  ELSE IF r < 2048 THEN <<192 + r \div 64,Cont(r)>>
  ELSE IF r < 65536 THEN <<224 + r \div 4096,Cont(r \div 64),Cont(r)>>
  ELSE <<240 + r \div 262144,Cont(r \div 4096),Cont(r \div 64),Cont(r)>>
\* Independent canonical-length and inverse decoding relation.
Scalar(r) == r \in 0..55295 \/ r \in 57344..1114111
Decodes(r,y) ==
  LET n == Len(y) IN
  IF n = 1 THEN r < 128 /\ y[1] = r
  ELSE /\ n \in 2..4
       /\ \A i \in 2..n : y[i] \in 128..191
       /\ CASE n = 2 -> /\ r >= 128 /\ y[1] \in 194..223
                         /\ r = (y[1]-192)*64+y[2]-128
            [] n = 3 -> /\ r >= 2048 /\ y[1] \in 224..239
                         /\ r = (y[1]-224)*4096+(y[2]-128)*64+y[3]-128
            [] OTHER -> /\ r >= 65536 /\ y[1] \in 240..244
                         /\ r = (y[1]-240)*262144+(y[2]-128)*4096+(y[3]-128)*64+y[4]-128

Limit == 67108864
Bases == {4096,4097,65528,65536,Limit-8,Limit}
Sizes == {0,1,7,8,9,65535,65536,Limit}
Alloc(p,n) ==
  LET a == IF n = 0 THEN 8 ELSE n + ((8 - (n % 8)) % 8)
      e == p+a
  IN IF p % 8 # 0 \/ a > Limit-p THEN No
     ELSE <<p,e,(e \div 65536) + (IF e % 65536 = 0 THEN 0 ELSE 1)>>
MemRef(p,n) ==
  LET e == p + 8 * (IF n < 8 THEN 1 ELSE (n+7) \div 8)
  IN IF 8*(p \div 8) = p /\ e <= Limit THEN <<p,e,(e+65535) \div 65536>> ELSE No

\* Token classes after lexing. 1=JSExport, 2=aliased JSExport,
\* 3=@!APILevel[...], 4=modifier, 5=barrier, 6=trivia.
\* Identifier 0 is malformed, 1 plain, 2 quoted. Both normalize to id 1.
Scan(p,t) == IF t \in {1,2} THEN t ELSE IF t = 5 THEN 0 ELSE p
Name(x) == IF x[3] = 0 \/ x[2] = 5 THEN No
           ELSE IF x[1] \in {1,2} THEN <<1,x[1]>> ELSE No
\* WIT scalar ordinal in wire order, actual core type, arity, function sort.
Flat == <<1,1,1,1,1,1,1,2,2,3,4,1>>
Lift(x) ==
  LET t == CASE x[1] \in 8..9 -> 2 [] x[1] = 10 -> 3
             [] x[1] = 11 -> 4 [] OTHER -> 1
  IN IF x[4] = 1 /\ x[3] <= 16 /\ t = x[2] THEN <<127-(x[1]-1),t>> ELSE No
\* JS thunk arity, Unit+sret slot, trailing owner, managed count.
Thunk(x) ==
  LET last == x[1]+x[2] IN
  IF x[4] = last+x[3] THEN <<x[4]-x[2]-x[3],last-x[2]>> ELSE No
\* Plugin frame length fields (bytes) and total bytes received.
Frame(x) ==
  LET endJson == 4+x[1] IN
  IF x[1] > 16777216 \/ x[2] > 268435456 \/ x[3] < endJson+4
     \/ x[3]-endJson-4 # x[2] THEN No ELSE <<endJson,endJson+4>>


\* Initializers leave one i32 each. Model the full wrapper fallthrough
\* after a known main-result adaptation to i64. One drop per call at most.
Wrap(x) ==
  LET first == x[1]-x[2]
      second == first+x[3]-x[4]
  IN IF first < 0 \/ second # 0 \/ x[4] > x[3] THEN No ELSE <<2>>
\* The segment must fit before instantiation; the bump allocator runs later.
Segment(x) ==
  LET pages == (x[1]+x[2]+65535) \div 65536
  IN IF pages > x[3] THEN No ELSE <<pages>>
\* Command interface name already matched. Check instance, run member and type.
Command(x) ==
  IF x[1] # 5 THEN No ELSE IF x[2] # 1 THEN No
  ELSE IF x[3] = 1 THEN <<5,1>> ELSE No

Inputs(k) == CASE k = 1 -> {<<o>> : o \in Ops}
 [] k = 2 -> (0..2) \X (0..2) \X (0..1) \X (1..2) \X (0..1)
 [] k = 3 -> {<<r>> : r \in Runes}
 [] k = 4 -> Bases \X Sizes
 [] k = 5 -> (0..2) \X (3..6) \X (0..2)
 [] k = 6 -> (1..12) \X Ty \X {0,16,17} \X (0..1)
 [] k = 7 -> (0..3) \X (0..1) \X (0..1) \X (0..5)
 [] k = 8 -> {0,2,16777216,16777217} \X {0,1,268435456,268435457}
             \X {0,8,10,11,12,16777224,285212680}
 [] k = 9 -> (0..1) \X (0..1) \X (0..1) \X (0..1)
 [] k = 10 -> {1024,1118,65535} \X {1,2,1047458,1047459} \X {1,16,17}
 [] k = 11 -> {1,3,5} \X {0,1,3} \X (0..1)

Lower(k,x,y) == CASE k = 1 -> StackImpl(Head(x),Tail(x))
 [] k = 2 -> EHImpl(x) [] k = 3 -> Utf(x[1]) [] k = 4 -> Alloc(x[1],x[2])
 [] k = 5 -> IF y[1] = 0 \/ x[3] = 0 THEN No ELSE <<1,y[1]>>
 [] k = 6 -> Lift(x) [] k = 7 -> Thunk(x) [] k = 8 -> Frame(x)
 [] k = 9 -> Wrap(x) [] k = 10 -> Segment(x) [] k = 11 -> Command(x)
Reference(k,x) == CASE k = 1 -> StackRef(Head(x),Tail(x))
 [] k = 2 -> EHRef(x) [] k = 4 -> MemRef(x[1],x[2]) [] k = 5 -> Name(x)
 [] k = 6 -> IF x[4] = 0 \/ x[3] > 16 \/ Flat[x[1]] # x[2] THEN No ELSE <<128-x[1],x[2]>>
 [] k = 7 -> IF x[4]-x[3]-x[2] = x[1] THEN <<x[1],x[1]>> ELSE No
 [] k = 8 -> IF x[3] = x[1]+x[2]+8 /\ x[1] <= 16777216 /\ x[2] <= 268435456
             THEN <<x[1]+4,x[1]+8>> ELSE No
 [] k = 9 -> IF x[1] = x[2] /\ x[3] = x[4] THEN <<2>> ELSE No
 [] k = 10 -> IF x[1]+x[2] <= 65536*x[3] THEN <<1+((x[1]+x[2]-1) \div 65536)>> ELSE No
 [] k = 11 -> IF x = <<5,1,1>> THEN <<5,1>> ELSE No

Init == st = <<0,<<>>,0,<<>>>>
K == st[1]
X == st[2]
Phase == st[3]
Y == st[4]
Finish ==
  LET v == IF K = 3 /\ Mutant = 1 /\ X[1] = 55296 THEN <<237,160,128>>
           ELSE IF K = 3 /\ Mutant = 2 /\ X[1] = 65536 THEN No
           ELSE Lower(K,X,Y)
  IN st' = <<K,X,3,v>>
Next ==
  IF K = 0 THEN \E k \in 1..11 : \E x \in Inputs(k) : st' = <<k,x,0,<<>>>>
  ELSE IF Phase = 3 THEN st' = st
  ELSE IF K = 5 /\ Phase < 2 THEN
    st' = <<5,X,Phase+1,<<Scan(IF Phase = 0 THEN 0 ELSE Y[1],X[Phase+1])>>>>
  ELSE \/ Finish
       \/ /\ K = 1 /\ Len(X) < 4
          /\ \E t \in Ty : st' = <<1,Append(X,t),0,<<>>>>

TypeOK == K \in 0..11 /\ Phase \in 0..3 /\ (Phase \in 1..2 => K = 5)
Soundness == Phase # 3 \/ Y = No \/
  (IF K = 3 THEN Scalar(X[1]) /\ Decodes(X[1],Y) ELSE Reference(K,X) = Y)
Completeness == Phase # 3 \/
  (IF K = 3 THEN ~Scalar(X[1]) \/ (Y # No /\ Decodes(X[1],Y))
   ELSE Reference(K,X) = No \/ Reference(K,X) = Y)
=========================================================================
