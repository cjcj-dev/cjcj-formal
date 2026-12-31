------------------------- MODULE BigIntDecimalOps -------------------------
EXTENDS Integers, Sequences, FiniteSets

\* Independent jobs keep TLC within signed machine arithmetic. Base 4 models
\* a pair of limbs. Byte jobs use real octets. 64-bit bounds live in SMT.
CONSTANT Fault
VARIABLES job, pc, v
Abs(x) == IF x < 0 THEN -x ELSE x
Signed(x, neg) == IF neg THEN -x ELSE x
Modes == {"HalfEven", "HalfUp", "Ceiling", "Floor", "Down"}
Edges == {-300,-256,-255,-129,-128,-127,-1,0,1,126,127,128,255,256,300}
Jobs ==
    {<<"mul",a,b>> : a \in -15..15, b \in -15..15}
 \cup {<<"div",a,b>> : a \in -15..15, b \in (-6..6 \ {0})}
 \cup {<<"pow",a,n,m>> : a \in -3..3, n \in 0..6, m \in {-5,-1,1,2,4,7}}
 \cup {<<"bits",a,k>> : a \in Edges, k \in {0,1,3,7,8,10}}
 \cup {<<"scale",a,b,s,t>> : a \in -2..2, b \in -2..2, s \in -1..1, t \in -1..1}
 \cup {<<"round",a,m>> : a \in -26..26, m \in Modes}
 \cup {<<"radix",a,b>> : a \in (Edges \cup (-8..8)), b \in {2,3,10,16,36}}
 \cup {<<"sort",keys,dir>> : keys \in [1..4 -> 0..2], dir \in {-1,1}}

Init == job \in Jobs /\ pc = 0 /\ v = <<>>
Kind == job[1]
X == job[2]
Y == job[3]
Done(value) == <<2,value>>
More(value) == <<1,value>>

\* Keep the schoolbook low row and the three Karatsuba subproducts.
MulStep ==
    LET a == Abs(X)   b == Abs(Y)
        lo == a % 4   hi == a \div 4
        u == b % 4    w == b \div 4
        neg == (X < 0) # (Y < 0)
    IN IF pc = 0 THEN More(<<a*u,lo*u,hi*w,(lo+hi)*(u+w)>>)
       ELSE LET cross == v[4]-v[2]-v[3]
                school == v[1]+4*a*w
                kara == v[2]+4*cross+16*v[3]
            IN Done(<<Signed(school,neg),Signed(kara,neg),cross>>)

\* divAndMod truncates. Only euclideanDivAndMod corrects a negative residue.
DivStep ==
    IF pc = 0 THEN
       More(<<Signed(Abs(X) \div Abs(Y),(X<0) # (Y<0)), Signed(Abs(X)%Abs(Y),X<0)>>)
    ELSE IF v[2] < 0 /\ Fault # "skipCorrection"
         THEN Done(<<v[1]-Signed(1,Y<0),v[2]+Abs(Y)>>)
         ELSE Done(v)

Power(a,n) == IF n = 0 THEN 1 ELSE a^n
PowStep ==
    LET m == Abs(job[4])
    IN IF pc = 0 THEN More(<<1%m,Abs(X)%m,Y>>)
       ELSE IF v[3] = 0 THEN Done(<<Signed(v[1],X<0 /\ Y%2=1)>>)
       ELSE More(<<IF v[3]%2=1 THEN (v[1]*v[2])%m ELSE v[1],
                   (v[2]*v[2])%m,v[3] \div 2>>)

Right(x,d) == IF x<0 THEN -(((Abs(x)-1) \div d)+1) ELSE x \div d
ByteStep ==
    LET d == 2^Y
        size == IF X \in -128..127 THEN 256 ELSE 65536
        raw == IF X<0 THEN size-1-Abs(X)+1 ELSE X
    IN IF pc = 0 THEN More(<<raw \div 256,raw%256,size,X*d,Right(X,d)>>)
       ELSE LET word == 256*v[1]+v[2]
            IN Done(<<IF 2*word>=v[3] THEN word-v[3] ELSE word,Right(v[4],d),v[5]>>)

ScaleStep ==
    LET s == job[4]  t == job[5]  top == IF s>t THEN s ELSE t
    IN IF pc = 0 THEN More(<<X*10^(top-s),Y*10^(top-t),top>>)
       ELSE Done(<<v[1]+v[2],v[1]-v[2],v[3],X*Y,s+t>>)

\* reScale by one decimal digit. Down is truncation toward zero.
Carry(q,r,neg) ==
    r # 0 /\ CASE Y="Ceiling" -> ~neg
               [] Y="Floor" -> neg
               [] Y="HalfUp" -> r>=5
               [] Y="HalfEven" -> r>5 \/ (r=5 /\ q%2=1)
               [] OTHER -> FALSE
Rounded(q,r,neg) == Signed(IF Carry(q,r,neg) THEN q+1 ELSE q,neg)
RoundStep ==
    IF pc = 0 THEN More(<<Abs(X) \div 10, Abs(X)%10>>)
    ELSE Done(<<Rounded(v[1],v[2],X<0),
                Rounded(Abs(X+1) \div 10,Abs(X+1)%10,X+1<0)>>)

\* Emit least significant digits first, then parse from the other end.
RadixStep ==
    IF pc = 0 THEN
       LET n == IF v = <<>> THEN Abs(X) ELSE v[1]
           ds == IF v = <<>> THEN <<>> ELSE v[2]
       IN <<IF n<Y THEN 1 ELSE 0, <<n \div Y, <<n%Y>> \o ds>>>>
    ELSE LET acc == v[1]*Y+Head(v[2])
         IN IF Len(v[2])=1 THEN Done(<<Signed(acc,X<0)>>)
            ELSE More(<<acc,Tail(v[2])>>)

\* binaryQueryGT inserts after equal keys. v holds original indices.
Before(i,j) == Y*X[i] < Y*X[j]
SortStep ==
    LET i == Len(v)+1
        k == Cardinality({j \in 1..Len(v) : ~Before(i,v[j])})
        out == Append(SubSeq(v,1,k),i) \o SubSeq(v,k+1,Len(v))
    IN IF i=Len(X) THEN Done(out) ELSE More(out)

Step == CASE Kind="mul" -> MulStep
          [] Kind="div" -> DivStep
          [] Kind="pow" -> PowStep
          [] Kind="bits" -> ByteStep
          [] Kind="scale" -> ScaleStep
          [] Kind="round" -> RoundStep
          [] Kind="radix" -> RadixStep
          [] Kind="sort" -> SortStep
Next == /\ UNCHANGED job
        /\ IF pc=2 THEN UNCHANGED <<pc,v>> ELSE pc' = Step[1] /\ v' = Step[2]

DivisionOK == /\ X = Y*v[1]+v[2] /\ Abs(v[2]) < Abs(Y)
              /\ IF pc=1 THEN X*v[2]>=0 ELSE v[2]>=0
PowerOK ==
    LET m == Abs(job[4])  target == Power(Abs(X),Y)%m
    IN IF pc=1 THEN /\ v[1] \in 0..(m-1) /\ v[2] \in 0..(m-1)
                    /\ (v[1]*Power(v[2],v[3]))%m=target
       ELSE v[1]=Signed(target,X<0 /\ Y%2=1)
ScaleOK ==
    LET a == X*10^(1-job[4])  b == Y*10^(1-job[5])
    IN /\ v[3] = (IF job[4]>job[5] THEN job[4] ELSE job[5])
       /\ v[5] = job[4]+job[5]
       /\ v[1]*10^(1-v[3])=a+b /\ v[2]*10^(1-v[3])=a-b
       /\ v[4]*10^(2-v[5])=a*b
RoundOK ==
    LET e == 10*v[1]-X
    IN /\ v[1]<=v[2]
       /\ CASE Y="Ceiling" -> e \in 0..9
            [] Y="Floor" -> e \in -9..0
            [] Y="Down" -> Abs(e)<10 /\ e*X<=0
            [] Y="HalfUp" -> Abs(e)<=5 /\ (Abs(e)=5 => e*X>0)
            [] Y="HalfEven" -> Abs(e)<=5 /\ (Abs(e)=5 => v[1]%2=0)
Stable ==
    /\ (pc=2) = (Len(v)=Len(X))
    /\ {v[i] : i \in 1..Len(v)} = 1..Len(v)
    /\ \A i,j \in 1..Len(v) : i<j =>
         (Before(v[i],v[j]) \/ (X[v[i]]=X[v[j]] /\ v[i]<v[j]))
    /\ \A i,j,k \in 1..Len(X) : Before(i,j) /\ Before(j,k) => Before(i,k)

RECURSIVE ReadDigits(_,_)
ReadDigits(n,ds) ==
    IF ds = <<>> THEN n ELSE ReadDigits(n*Y+Head(ds),Tail(ds))
RadixOK ==
    IF pc=2 THEN v = <<X>>
    ELSE IF v = <<>> THEN pc=0
    ELSE /\ Len(v[2])>0
         /\ \A i \in 1..Len(v[2]) : v[2][i] \in 0..(Y-1)
         /\ ReadDigits(v[1],v[2])=Abs(X)

Safety ==
    /\ pc \in 0..2
    /\ CASE Kind="sort" -> Stable
         [] Kind="radix" -> RadixOK
         [] Kind="div" -> IF pc=0 THEN TRUE ELSE DivisionOK
         [] Kind="pow" -> IF pc=0 THEN TRUE ELSE PowerOK
         [] Kind="mul" -> IF pc<2 THEN TRUE ELSE v[1]=X*Y /\ v[2]=X*Y /\ v[3]>=0
         [] Kind="bits" -> IF pc<2 THEN TRUE ELSE v = <<X,X,X \div (2^Y)>>
         [] Kind="scale" -> IF pc<2 THEN TRUE ELSE ScaleOK
         [] Kind="round" -> IF pc<2 THEN TRUE ELSE RoundOK
=============================================================================
