-------------------------- MODULE SpecStdxFormats --------------------------
EXTENDS Integers, Sequences, FiniteSets
CONSTANTS Bound, Fault
VARIABLE s
\* s = <<machine, input prefix, observable result>>. Keep rejected inputs
\* reachable too. This is a disjoint union, not a product of unrelated APIs.
Bad == <<-1>>
Alphabet(k) == CASE k = 1 -> 1..7 [] k = 2 -> 1..7
                 [] k = 3 -> 1..3 [] k = 4 -> 1..5 [] OTHER -> 1..7
Prefix(t) == SubSeq(t, 1, Len(t)-1)
Last(t) == t[Len(t)]
Before(t,i) == SubSeq(t, 1, i-1)
Where(t,A) == {i \in DOMAIN t : t[i] \in A}
Latest(t,A) == LET J == Where(t,A)
               IN IF J = {} THEN 0 ELSE CHOOSE i \in J : \A j \in J : i >= j

\* Absolute path segments: a, empty, %2E, %2F, dot, dot-dot, bad escape.
\* The contract validates raw syntax before elimination. Reverse cancellation
\* counts parents still owed, independently of the forward stack.
RECURSIVE Reverse(_, _)
Reverse(t, debt) ==
  IF t = <<>> THEN <<>>
  ELSE LET a == Last(t) p == Prefix(t)
       IN CASE a = 5 -> Reverse(p,debt)
            [] a = 6 -> Reverse(p,debt+1)
            [] a < 5 /\ debt > 0 -> Reverse(p,debt-1)
            [] OTHER -> Append(Reverse(p,0),a)
UrlRef(t) ==
  IF Where(t,{7}) # {} THEN Bad
  ELSE <<0, Reverse(t,0) \o (IF t # <<>> /\ Last(t) \in {5,6} THEN <<2>> ELSE <<>>)>>
UrlStep(p, a, t) ==
  IF a = 7 THEN Bad
  ELSE LET st == IF t # <<>> /\ Last(t) \in {5,6} THEN Prefix(p[2]) ELSE p[2]
           top == IF a = 6 /\ st # <<>> THEN Prefix(st) ELSE st
       IN <<0, Append(top, IF a \in {5,6} THEN 2 ELSE a)>>

\* 1/2 file (dir/f or ../f), 3/4 local PAX path (p or ../p),
\* 5 corrupt checksum, 6 size over archive bound, 7 global uid.
\* Result is global uid, pending override, block cursor, last file path.
TarStep(p,a) ==
  LET declared == IF a = 6 THEN 1025 ELSE IF a <= 2 THEN 513 ELSE 12
      stored == IF a = 5 THEN 1257 ELSE 1256
      path == IF p[2] = 0 THEN a ELSE p[2]
      blocks == p[3]+1+(declared+511) \div 512
  IN IF stored # 1000+8*32 \/ declared > 1024 THEN Bad
     ELSE IF a <= 2 THEN IF path \in {2,4} THEN Bad ELSE <<p[1],0,blocks,path>>
     ELSE IF a = 7 THEN <<1,p[2],blocks,p[4]>>
     ELSE <<p[1],a,blocks,p[4]>>
PathAt(t,i) == LET j == Latest(Before(t,i),{1,2,3,4})
               IN IF j > 0 /\ t[j] \in {3,4} THEN t[j] ELSE t[i]
TarRef(t) ==
  LET files == Where(t,{1,2}) f == Latest(t,{1,2}) x == Latest(t,{3,4})
  IN IF Where(t,{5,6}) # {} \/ (\E i \in files : PathAt(t,i) \in {2,4}) THEN Bad
     ELSE <<IF Where(t,{7}) = {} THEN 0 ELSE 1, IF x > f THEN t[x] ELSE 0,
            2*Len(t)+Cardinality(files), IF f=0 THEN 0 ELSE PathAt(t,f)>>

\* Output wrappers. 1 emits one unit, 2 drains, 3 closes (Finish only
\* for deflate), 4 inflate emits its final unit, 5 native error.
\* phase 0 open, 1 stream end, 2 closed. Terminal errors stop this trace.
StreamStep(k,p,a) ==
  IF a = 3 THEN IF k = 4 /\ p[1] = 0 THEN Bad ELSE <<2,0,p[2]+p[3]>>
  ELSE IF p[1] = 2 \/ a = 5 THEN Bad
  ELSE IF a = 2 THEN <<p[1],0,p[2]+p[3]>>
  ELSE IF p[1] = 1 THEN Bad
  ELSE <<IF a = 4 THEN 1 ELSE 0,p[2]+1,p[3]>>
StreamRef(k,t) ==
  LET ends == Where(t,{4}) closes == Where(t,{3}) writes == Where(t,{1,4})
      drain == Latest(t,{2,3})
      left == Cardinality({i \in writes : i > drain})
  IN IF Where(t,{5}) # {} \/ (\E i \in ends : \E j \in writes : j > i)
        \/ (\E i \in closes : (k=4 /\ ~ (\E j \in ends : j < i))
                           \/ (\E j \in DOMAIN t : j > i /\ t[j] # 3))
     THEN Bad
     ELSE <<IF closes # {} THEN 2 ELSE IF ends # {} THEN 1 ELSE 0,
            left, Cardinality(writes)-left>>

\* Canonical None, false, Int64(-1), Int64(1), Float64(1), String("1").
\* 7 represents an incompatible input tag. Struct events alternate keys
\* by token parity. Replacement does not append a duplicate field.
Wire == << <<0,0>>, <<1,0>>, <<2,-1>>, <<2,1>>, <<3,1>>, <<4,1>>, <<5,1>> >>
ReadDM(w) == CASE w[1]=0 -> 1 [] w[1]=1 -> 2 [] w[1]=2 -> IF w[2]<0 THEN 3 ELSE 4
               [] w[1]=3 -> 5 [] w[1]=4 -> 6 [] OTHER -> -1
DmStep(k,p,a) ==
  LET v == ReadDM(Wire[a])
  IN IF v < 0 THEN Bad ELSE IF k=5 THEN <<0,Append(p[2],v)>>
     ELSE [p EXCEPT ![2+(a % 2)] = v]
Lookup(t,A) == LET i == Latest(t,A) IN IF i=0 THEN 0 ELSE t[i]
DmRef(k,t) == IF Where(t,{7}) # {} THEN Bad ELSE IF k=5 THEN <<0,t>>
              ELSE <<0,Lookup(t,{2,4,6}),Lookup(t,{1,3,5})>>

Oracle(k,t) == CASE k=1 -> UrlRef(t) [] k=2 -> TarRef(t)
                 [] k \in {3,4} -> StreamRef(k,t) [] OTHER -> DmRef(k,t)
Start(k) == CASE k \in {1,5} -> <<0,<<>>>> [] k=2 -> <<0,0,0,0>> [] OTHER -> <<0,0,0>>
Step(k,t,p,a) ==
  IF p=Bad THEN Bad ELSE
  CASE k=1 -> UrlStep(p,a,t)
    [] k=2 -> TarStep(p,a)
    [] k \in {3,4} -> StreamStep(k,p,a)
    [] OTHER -> DmStep(k,p,a)
Trial(k,t,p,a) ==
  CASE Fault=1 /\ k=1 /\ a=7 -> p
    [] Fault=2 /\ k=3 /\ a=2 -> Bad
    [] OTHER -> Step(k,t,p,a)

Init == \E k \in 1..6 : s = <<k,<<>>,Start(k)>>
Next == LET k == s[1] t == s[2] p == s[3]
        IN IF Len(t)=Bound THEN UNCHANGED s
           ELSE \E a \in Alphabet(k) : s' = <<k,Append(t,a),Trial(k,t,p,a)>>
TypeOK == /\ s[1] \in 1..6 /\ Len(s[2]) <= Bound
          /\ \A i \in DOMAIN s[2] : s[2][i] \in Alphabet(s[1])
Soundness == s[3] # Bad => s[3] = Oracle(s[1],s[2])
Completeness == LET r == Oracle(s[1],s[2]) IN r # Bad => s[3] = r
=============================================================================
