--------------------- MODULE SpecStdlibMathConvRegex ---------------------
EXTENDS Integers, Sequences, FiniteSets
CONSTANT Fault
VARIABLE s

\* Disjoint components avoid an irrelevant Cartesian product. Each observable
\* is a set of successful results. Rejection / no match is the empty set.
Abs(x) == IF x < 0 THEN -x ELSE x
Signed(x,n) == IF x < 0 THEN -n ELSE n
Max(x,y) == IF x > y THEN x ELSE y
Bit(b) == IF b THEN 1 ELSE 0
Trunc(x,d) == Signed(x, Abs(x) \div d)

\* Square and multiply, least significant bit first. m=0 is rejected.
\* Fault 3 replays modOption's strict comparison at HEAD 46d54b40.
Reduce(v,m) == IF m = 0 \/ (Fault = 3 /\ v = m) THEN v ELSE v % m
PowStart == {<<"pow",x,n,m,n,1,Reduce(Abs(x),Abs(m))>> :
               x \in -3..3, n \in 0..5, m \in -4..4}
PowStep ==
    LET m == Abs(s[4])
        e == s[5]
        a == s[6]
        p == s[7]
    IN s' = [s EXCEPT ![5] = e \div 2,
                     ![6] = IF e % 2 = 1 THEN Reduce(a*p,m) ELSE a,
                     ![7] = Reduce(p*p,m)]
PowResult(ref) ==
    LET x == s[2]
        n == s[3]
        m == Abs(s[4])
    IN IF m = 0 \/ s[5] # 0 THEN {}
       ELSE IF ref THEN
         LET v == IF n = 0 THEN 1 ELSE x^n
         IN {v - m * Trunc(v,m)}
       ELSE IF m = 1 THEN {0} ELSE {Signed(IF n % 2 = 1 THEN x ELSE 1, s[6])}

Arith(x,y,n,ref) ==
    LET a == Abs(x)
        b == Abs(y)
        p == 2^n
        same == (x < 0) = (y < 0)
        plus == IF same THEN Signed(x,a+b) ELSE Signed(x,a-b)
        right == IF x < 0 THEN -(((a-1) \div p)+1) ELSE a \div p
        qr == IF y = 0 THEN {} ELSE
              IF ref THEN {<<q,x-q*y>> : q \in
                   {k \in -5..5 : Abs(x-k*y) < b /\ (x-k*y)*x >= 0}}
              ELSE {<<Signed(x*y,a \div b), Signed(x,a % b)>>}
    IN IF ref THEN {<<x+y,x*y,x*p,x \div p,qr>>}
       ELSE {<<plus,Signed(x*y,a*b),Signed(x,a*p),right,qr>>}

\* Modes 0..5 are Up, Down, Ceiling, Floor, HalfUp, HalfEven.
Round(x,mode,ref) ==
    LET q == Abs(x) \div 10
        r == Abs(x) % 10
        carry == r # 0 /\ (mode = 0 \/ (mode = 2 /\ x > 0)
                 \/ (mode = 3 /\ x < 0) \/ (mode = 4 /\ r >= 5)
                 \/ (mode = 5 /\ (r > 5 \/ (r = 5 /\ q % 2 = 1))))
        lo == x \div 10
        hi == -((-x) \div 10)
        away == IF x < 0 THEN lo ELSE hi
        near == IF x < 0 THEN hi ELSE lo
        best == CASE mode = 0 -> away [] mode = 1 -> near
                    [] mode = 2 -> hi [] mode = 3 -> lo
                    [] mode >= 4 /\ x-10*lo < 10*hi-x -> lo
                    [] mode >= 4 /\ x-10*lo > 10*hi-x -> hi
                    [] mode = 4 /\ x-10*lo = 10*hi-x -> away
                    [] OTHER -> IF lo % 2 = 0 THEN lo ELSE hi
    IN {IF ref THEN best ELSE Signed(x,q+Bit(carry))}

\* Signed 8-bit target. policy = Throwing, Wrapping, Saturating.
Convert(x,k,policy,ref) ==
    LET v == IF k < 0 THEN x * (10^(-k)) ELSE Trunc(x,10^k)
        huge == x # 0 /\ k <= -8
        ok == IF ref THEN v \in -128..127
              ELSE ~huge /\ Abs(v) <= (IF v < 0 THEN 128 ELSE 127)
        wrap == IF ref THEN ((v+128) % 256)-128
                ELSE IF huge THEN 0 ELSE IF v % 256 > 127
                     THEN (v % 256)-256 ELSE v % 256
    IN IF ok THEN {v} ELSE CASE policy = 0 -> {}
       [] policy = 1 -> {wrap} [] OTHER -> {IF v < 0 THEN -128 ELSE 127}

Digit(b,a,d,ref) ==
    LET v == a*b+d
        ok == IF ref THEN b \in 2..36 /\ d \in 0..(b-1) /\ v <= 255
              ELSE b >= 2 /\ b <= 36 /\ d < b /\ a <= 255 \div b
                   /\ (IF Fault = 2 THEN d < 255-a*b ELSE d <= 255-a*b)
    IN IF ok THEN {v} ELSE {}

\* Lower adjacent binary16 magnitude encoding, exact comparison to midpoint,
\* and sign. Includes transitions at zero, min normal and infinity.
Half(low,cmp,neg,ref) ==
    LET upper == cmp > 0 \/ (cmp = 0 /\ low % 2 = 1)
        candidates == {i \in low..(low+1) :
              IF cmp = 0 THEN i % 2 = 0 ELSE (2*i-2*low-1)*cmp > 0}
    IN IF ref THEN {neg*32768+i : i \in candidates}
       ELSE {neg*32768+low+Bit(upper)}

\* Three bytes, 0=LF, 1=a, 2=b. Pattern 0..3 = a, a., ab*, \w+.
\* Scanner skips failed starts, then extends the greedy suffix.
Eligible(t,i,p) == IF i > 3 THEN FALSE ELSE
    IF p = 3 THEN t[i] # 0 ELSE t[i] = 1 /\
       (IF p = 1 THEN i < 3 /\ t[i+1] # 0 ELSE TRUE)
Extend(t,i,p) == i <= 3 /\ ((p = 2 /\ t[i] = 2) \/ (p = 3 /\ t[i] # 0))
Scan(t,o,p) ==
    LET i == IF Eligible(t,o,p) THEN o ELSE IF Eligible(t,o+1,p)
             THEN o+1 ELSE IF Eligible(t,o+2,p) THEN o+2 ELSE 4
        j == IF p = 1 THEN i+2 ELSE IF ~Extend(t,i+1,p) THEN i+1
             ELSE IF Extend(t,i+2,p) THEN i+3 ELSE i+2
    IN IF i = 4 THEN {} ELSE {<<i,j>>}
Language(t,i,j,p) ==
    CASE p = 0 -> j = i+1 /\ t[i] = 1
      [] p = 1 -> j = i+2 /\ t[i] = 1 /\ t[i+1] \in {1,2}
      [] p = 2 -> t[i] = 1 /\ \A k \in (i+1)..(j-1) : t[k] = 2
      [] OTHER -> \A k \in i..(j-1) : t[k] \in {1,2}
Matches(t,o,p) ==
    LET spans == {v \in (o..3) \X (2..4) : v[1]<v[2] /\ Language(t,v[1],v[2],p)}
    IN {v \in spans : \A w \in spans :
         v[1] < w[1] \/ (v[1] = w[1] /\ v[2] >= w[2])}

\* Two workers. Keys 1 and 2 collide (same pattern, different flags),
\* 3 uses another stripe. Project TLS onto its most recent entry.
\* s = tag, slots, TLS, request (negative while compiling), held, refs.
\* Refs count owners by semantic key, including private compiled candidates.
Workers == 1..2
Keys == 1..3
Slot(k) == IF k = 3 THEN 2 ELSE 1
Hit(old,k) == old = k \/ (Fault = 1 /\ old # 0 /\ Slot(old) = Slot(k))
Empty == <<"cache",<<0,0>>,<<0,0>>,<<0,0>>,<<0,0>>,<<0,0,0>>>>
Delta(r,new,old) == [k \in Keys |-> r[k]+Bit(new=k)-Bit(old=k)]
CacheStep(w,k) ==
    LET g == s[2]
        t == s[3]
        q == s[4]
        h == s[5]
        r == s[6]
        i == Slot(k)
        tls == q[w] = 0 /\ Hit(t[w],k)
        global == Hit(g[i],k)
        got == IF tls THEN t[w] ELSE IF global THEN g[i] ELSE k
        publish == ~tls /\ ~global
        r1 == IF publish THEN Delta(r,got,g[i]) ELSE r
        r2 == Delta(r1,got,t[w])
    IN CASE q[w] > 0 ->
             s' = [s EXCEPT ![4][w] = 0, ![5][w] = 0, ![6] = Delta(r,0,h[w])]
          [] q[w] = 0 /\ publish ->
             s' = [s EXCEPT ![4][w] = -k, ![6] = Delta(r,k,0)]
          [] OTHER ->
             s' = <<"cache", IF publish THEN [g EXCEPT ![i] = got] ELSE g,
                   [t EXCEPT ![w] = got], [q EXCEPT ![w] = k],
                   [h EXCEPT ![w] = got], Delta(r2,got,Max(0,-q[w]))>>
Owners(k) ==
    Cardinality({i \in 1..2 : s[2][i] = k}) +
    Cardinality({w \in Workers : s[3][w] = k}) +
    Cardinality({w \in Workers : s[4][w] = -k}) +
    Cardinality({w \in Workers : s[5][w] = k})

Init ==
    \/ s = Empty
    \/ s \in (IF Fault = 3 THEN {<<"pow",2,2,4,2,1,2>>} ELSE PowStart)
    \/ s \in {"arith"} \X (-5..5) \X (-3..3) \X (0..3)
    \/ s \in {"round"} \X (-25..25) \X (0..5)
    \/ s \in {"convert"} \X {-129,-128,-13,-1,0,1,13,127,128} \X {-1,0,1,2} \X (0..2)
    \/ s \in {"convert"} \X {-1,0,1} \X {-8} \X (0..2)
    \/ s \in {"digit"} \X {1,2,10,16,36,37} \X {0,7,15,25,26,127,128} \X {0,1,5,6,15,35,36}
    \/ s \in {"half"} \X {0,1,1023,1024,15360,31743} \X (-1..1) \X (0..1)
    \/ s \in {"scan"} \X [1..3 -> 0..2] \X (1..4) \X (0..3)
Next ==
    CASE s[1] = "cache" -> \E w \in Workers :
             \E k \in (IF s[4][w] = 0 THEN Keys ELSE {Abs(s[4][w])}) : CacheStep(w,k)
      [] s[1] = "pow" /\ s[4] # 0 /\ s[5] > 0 -> PowStep
      [] OTHER -> UNCHANGED s

Observe(ref) ==
    CASE s[1] = "cache" -> {<<w,IF ref THEN s[4][w] ELSE s[5][w]>> :
                              w \in {i \in Workers : s[4][i] > 0}}
      [] s[1] = "pow" -> PowResult(ref)
      [] s[1] = "arith" -> Arith(s[2],s[3],s[4],ref)
      [] s[1] = "round" -> Round(s[2],s[3],ref)
      [] s[1] = "convert" -> Convert(s[2],s[3],s[4],ref)
      [] s[1] = "digit" -> Digit(s[2],s[3],s[4],ref)
      [] s[1] = "half" -> Half(s[2],s[3],s[4],ref)
      [] s[1] = "scan" -> IF ref THEN Matches(s[2],s[3],s[4]) ELSE Scan(s[2],s[3],s[4])
Power(b,e) == IF e = 0 THEN 1 ELSE b^e
PowInvariant ==
    IF s[1] # "pow" \/ s[4] = 0 THEN TRUE
    ELSE /\ s[5] \in 0..s[3]
         /\ (s[6]*Power(s[7],s[5])) % Abs(s[4]) = Power(Abs(s[2]),s[3]) % Abs(s[4])
Soundness == Observe(FALSE) \subseteq Observe(TRUE)
Completeness == Observe(TRUE) \subseteq Observe(FALSE)
CacheInvariant == s[1] # "cache" \/
    ((\A k \in Keys : s[6][k] = Owners(k)) /\
     (\A i \in Workers : (s[2][i] = 0 \/ Slot(s[2][i]) = i) /\
                         (s[4][i] > 0) = (s[5][i] # 0)))
=============================================================================
