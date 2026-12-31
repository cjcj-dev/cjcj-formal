----------------------- MODULE SpecStdxHttpTimerJson -----------------------
(* stdx e03488a9: HTTP/1.1 head parser, HttpTimeoutWheel, JSON SWAR.
   Five independent sub-models share one state space; `mode` is fixed in Init.
     line  - parseRequestHeadBytes/scanField field-line scan vs RFC 9112 grammar
     frame - CL/TE/Host framing decision + headerMask vs RFC 9112 6.3
     timer - TimerWheel + HttpTimeoutWheel worker (popHead choice is
             nondeterministic, a superset of the FIFO order in the code)
     swar  - lane-by-lane borrow automaton; covers all 2^64 words
     scan  - 16/8/1 loop structure and tail
   Mutant = "none" is the code; other values are negative controls.        *)
EXTENDS Integers, Sequences, FiniteSets
CONSTANTS Mutant, Modes, MaxLine, MaxFields, MaxScan, MaxNow, Delays, Ids, Slots,
          TrackOrder, AllowError
VARIABLES mode, s
vars == <<mode, s>>
Min(S) == CHOOSE x \in S : \A y \in S : x <= y
Max2(a, b) == IF a > b THEN a ELSE b

(* ------------------------------ line ------------------------------ *)
(* T tchar, C colon, S SP/HTAB, R CR, L LF, X other CTL/DEL, O obs-text, D other VCHAR *)
Sym == {"T","C","S","R","L","X","O","D"}
FV == {"T","C","S","O","D"}
FirstNot(q, i, K) == Min({j \in i..(Len(q)+1) : j = Len(q)+1 \/ q[j] \notin K})
Bad == [r |-> "none", colon |-> 0, beg |-> 0, last |-> 0, end |-> 0]
ScanField(q) ==
  IF Len(q) < 2 THEN Bad
  ELSE IF q[1] = "R" /\ q[2] = "L" THEN [Bad EXCEPT !.r = "end"]
  ELSE LET start == IF Mutant = "obsFold" THEN FirstNot(q, 1, {"S"}) ELSE 1
           colon == FirstNot(q, start, {"T"})
       IN IF colon = start \/ colon > Len(q) THEN Bad
          ELSE IF q[colon] # "C" THEN Bad
          ELSE LET beg == FirstNot(q, colon+1, {"S"})
                   end == FirstNot(q, beg, FV)
                   lf  == IF Mutant = "bareLF" THEN end <= Len(q) /\ q[end] = "L" ELSE FALSE
               IN IF ~lf /\ (end + 1 > Len(q)) THEN Bad
                  ELSE IF ~lf /\ ~(q[end] = "R" /\ q[end+1] = "L") THEN Bad
                  ELSE [r |-> "field", colon |-> colon, beg |-> beg, end |-> end,
                        last |-> Min({j \in beg..end : \A k \in j..(end-1) : q[k] = "S"})]
(* RFC 9112 5: field-line = 1*tchar ":" OWS field-value OWS CRLF *)
Grammar(q) == \E c \in 2..Len(q), e \in 3..Len(q) :
   /\ c < e /\ e + 1 <= Len(q) /\ q[c] = "C" /\ q[e] = "R" /\ q[e+1] = "L"
   /\ \A k \in 1..(c-1) : q[k] = "T"
   /\ \A k \in (c+1)..(e-1) : q[k] \in FV
LineNext == Len(s.q) < MaxLine /\ \E y \in Sym : s' = [q |-> Append(s.q, y)]
LineSound    == mode = "line" => (ScanField(s.q).r = "field" => Grammar(s.q))
LineComplete == mode = "line" => (Grammar(s.q) => ScanField(s.q).r = "field")
LineSlices == mode = "line" => LET f == ScanField(s.q) IN f.r = "field" =>
   /\ 1 < f.colon /\ f.colon < f.beg /\ f.beg <= f.last /\ f.last <= f.end /\ f.end + 1 <= Len(s.q)
   /\ \A k \in (f.colon+1)..(f.beg-1) : s.q[k] = "S"
   /\ \A k \in f.last..(f.end-1) : s.q[k] = "S"
   /\ (f.beg < f.last => s.q[f.beg] # "S" /\ s.q[f.last-1] # "S")

(* ------------------------------ frame ------------------------------ *)
Kinds == {"H","CL5","CL55","CL56","CL6","CLneg","CLe","TEc","TEgc","TEcc","TEe","O"}
ClVals(k) == CASE k = "CL5" -> <<5>> [] k = "CL55" -> <<5,5>> [] k = "CL56" -> <<5,6>>
               [] k = "CL6" -> <<6>> [] k = "CLneg" -> <<-1>> [] OTHER -> <<>>
TeVals(k) == CASE k = "TEc" -> <<"chunked">> [] k = "TEgc" -> <<"gzip","chunked">>
               [] k = "TEcc" -> <<"chunked","chunked">> [] OTHER -> <<>>
RECURSIVE Cat(_, _)
Cat(q, w) == IF q = <<>> THEN <<>>
             ELSE (IF w = "cl" THEN ClVals(Head(q)) ELSE TeVals(Head(q))) \o Cat(Tail(q), w)
Has(q, K) == \E i \in 1..Len(q) : q[i] \in K
CLK == {"CL5","CL55","CL56","CL6","CLneg","CLe"}
TEK == {"TEc","TEgc","TEcc","TEe"}
HostCount(q) == Cardinality({i \in 1..Len(q) : q[i] = "H"})
(* addField -> checkHost -> checkClAndTe (checkTe, conflict, checkCl) *)
Accept(q) ==
  LET cl == Cat(q, "cl")  te == Cat(q, "te") IN
  /\ ~Has(q, {"CLe","TEe"})
  /\ HostCount(q) = 1
  /\ te # <<>> => /\ te[Len(te)] = "chunked"
                  /\ \A i \in 1..(Len(te)-1) : te[i] # "chunked"
                  /\ Len(te) = 1
  /\ Mutant = "clte" \/ ~(te # <<>> /\ cl # <<>>)
  /\ cl # <<>> => /\ cl[1] >= 0
                  /\ Mutant = "dupcl" \/ \A i \in 1..Len(cl) : cl[i] = cl[1]
(* independent statement: exactly one framing, unambiguous for every recipient *)
Unambiguous(q) ==
  LET C == {Cat(q,"cl")[i] : i \in 1..Len(Cat(q,"cl"))} IN
  /\ HostCount(q) = 1 /\ ~Has(q, {"CLe","TEe","CLneg"})
  /\ ~(Has(q, CLK) /\ Has(q, TEK))
  /\ Cardinality(C) <= 1
  /\ Cat(q,"te") \in {<<>>, <<"chunked">>}
Bit(k) == CASE k = "H" -> 0 [] k \in CLK -> 2 [] k \in TEK -> 3 [] OTHER -> 63
FrameNext == Len(s.q) < MaxFields /\ \E k \in Kinds :
   s' = [q |-> Append(s.q, k),
         mask |-> s.mask \cup {Bit(k)}
                  \cup (IF k = "H" /\ 0 \in s.mask /\ Mutant # "duphost" THEN {62} ELSE {})]
FrameSound    == mode = "frame" => (Accept(s.q) => Unambiguous(s.q))
FrameComplete == mode = "frame" => (Unambiguous(s.q) => Accept(s.q))
MaskExact == mode = "frame" =>
   /\ (2 \in s.mask) = Has(s.q, CLK) /\ (3 \in s.mask) = Has(s.q, TEK)
   /\ (0 \in s.mask) = Has(s.q, {"H"}) /\ (62 \in s.mask) = (HostCount(s.q) >= 2)

(* ------------------------------ timer ------------------------------ *)
TK == 2     (* ms per tick; code 250 *)
LZ == 2     (* L0 buckets; code 64 *)
LO == 2     (* L1 buckets; code 64 *)
OVF == LZ + LO
NoB == 99
L1(x) == x \div LZ
L2(x) == x \div (LZ * LO)
BucketFor(c, d) == LET x == d \div TK IN
  IF x <= c THEN c % LZ
  ELSE IF L1(x) = L1(c) THEN x % LZ
  ELSE IF L2(x) = L2(c) THEN LZ + (L1(x) % LO)
  ELSE OVF
Armed(b) == {i \in Slots : b[i] # NoB}
Rebucket(b, S, c) == [i \in Slots |-> IF i \in S THEN BucketFor(c, s.due[i]) ELSE b[i]]
RECURSIVE Loop(_, _)
Loop(c, b) ==
  LET now == s.now  nt == now \div TK  A == Armed(b) IN
  IF A = {} THEN [cur |-> c, bkt |-> b, cand |-> {}]
  ELSE LET m == Min({b[i] : i \in A})
           S == {i \in A : b[i] = m}
           D == {i \in S : s.due[i] <= now}
           none(cc) == [cur |-> cc, bkt |-> b, cand |-> {}]
           pop(cc, P) == [cur |-> cc, bkt |-> b, cand |-> P]
       IN IF m < LZ
          THEN LET bt == L1(c) * LZ + m IN
               IF m = c % LZ THEN pop(c, IF bt < nt THEN S ELSE D)
               ELSE IF bt > nt THEN none(c)
               ELSE pop(bt, IF bt < nt THEN S ELSE D)
          ELSE IF m < OVF
          THEN LET b1 == L2(c) * LO + (m - LZ) IN
               IF b1 > L1(nt) THEN none(Max2(c, nt))
               ELSE IF b1 < L1(nt) THEN pop(c, S)
               ELSE IF Mutant = "noCascade" THEN none(c)
               ELSE Loop(b1 * LZ, Rebucket(b, S, b1 * LZ))
          ELSE IF L2(nt) <= L2(c) THEN none(c)
          ELSE LET m2 == L2(Min({s.due[i] : i \in S}) \div TK) IN
               IF L2(nt) < m2 THEN none(Max2(c, nt))
               ELSE Loop(L2(nt) * LZ * LO, Rebucket(b, S, L2(nt) * LZ * LO))
PopDue ==
  LET nt == s.now \div TK  A == Armed(s.bkt) IN
  IF A = {} THEN [cur |-> s.cur, bkt |-> s.bkt, cand |-> {}]
  ELSE IF s.spc /\ nt < s.cur /\ Mutant # "noRewind"
  THEN Loop(nt, Rebucket(s.bkt, {i \in A : s.bkt[i] # OVF}, nt))
  ELSE Loop(s.cur, s.bkt)

Free == {i \in Slots : s.bkt[i] = NoB}
TimerInit == [now |-> 0, cur |-> 0, spc |-> FALSE,
  due |-> [i \in Slots |-> 0], bkt |-> [i \in Slots |-> NoB], gen |-> [i \in Slots |-> 0],
  own |-> [i \in Slots |-> 0],
  hs |-> [k \in Ids |-> 0], hg |-> [k \in Ids |-> 0], dl |-> [k \in Ids |-> 0],
  st |-> [k \in Ids |-> "new"], fires |-> [k \in Ids |-> 0], ret |-> [k \in Ids |-> FALSE],
  late |-> FALSE, inv |-> FALSE, ld |-> 0, badpop |-> FALSE,
  batch |-> <<>>, phase |-> "off", wake |-> 1000]
Locked == s.phase = "drain"
Arm(k, d) ==
  /\ ~Locked /\ s.st[k] = "new" /\ \A j \in Ids : j < k => s.st[j] # "new"
  /\ Free # {}
  /\ LET i  == Min(Free)
         du == s.now + d
         e  == Armed(s.bkt) = {}
         c  == IF e THEN du \div TK ELSE s.cur
         g  == s.gen[i] + 1
         notify == s.phase # "off" /\ du < s.wake /\ Mutant # "noNotify"
     IN s' = [s EXCEPT !.cur = c, !.spc = IF e THEN TRUE ELSE @,
          !.due[i] = du, !.bkt[i] = BucketFor(c, du), !.gen[i] = g, !.own[i] = k,
          !.hs[k] = i, !.hg[k] = g, !.dl[k] = du, !.st[k] = "armed",
          !.wake = IF s.phase = "off" \/ notify THEN du ELSE @,
          !.phase = IF s.phase = "off" \/ (notify /\ s.phase = "sleep") THEN "run" ELSE @]
Clear(r, i) == [r EXCEPT !.bkt[i] = NoB, !.due[i] = 0, !.own[i] = 0, !.gen[i] = @ + 1]
Cancel(k) ==
  /\ ~Locked /\ s.st[k] # "new" /\ ~s.ret[k]
  /\ LET i == s.hs[k]  hit == s.gen[i] = s.hg[k] \/ (Mutant = "noGen" /\ s.own[i] # 0)
         v == s.own[i]
         r == [s EXCEPT !.ret[k] = TRUE]
     IN s' = IF hit THEN [Clear(r, i) EXCEPT !.st[v] = IF v = k THEN "cancelled" ELSE "lost"] ELSE r
Tick == /\ ~Locked /\ s.now < MaxNow /\ s' = [s EXCEPT !.now = @ + 1]
Lock == /\ s.phase = "run" /\ s' = [s EXCEPT !.phase = "drain", !.ld = 0]
Pop ==
  /\ Locked
  /\ LET p == PopDue IN
     IF p.cand # {}
     THEN \E i \in p.cand : LET k == s.own[i]  r == Clear(s, i) IN
        s' = [r EXCEPT !.cur = p.cur, !.spc = FALSE,
              !.bkt = [p.bkt EXCEPT ![i] = NoB],
              !.badpop = @ \/ s.due[i] > s.now,
              !.inv = TrackOrder /\ (@ \/ s.due[i] < s.ld),
              !.ld = IF TrackOrder THEN s.due[i] ELSE 0,
              !.st[k] = "collected", !.batch = Append(@, k)]
     ELSE s' = [s EXCEPT !.cur = p.cur, !.bkt = p.bkt,
              !.spc = IF Armed(s.bkt) = {} THEN @ ELSE FALSE,
              !.phase = IF s.batch # <<>> THEN "cb" ELSE IF Armed(p.bkt) = {} THEN "off" ELSE "sleep",
              !.wake = IF s.batch # <<>> THEN @
                       ELSE IF Armed(p.bkt) = {} THEN 1000 ELSE Min({s.due[i] : i \in Armed(p.bkt)})]
Callback ==
  /\ s.phase = "cb"
  /\ IF s.batch = <<>> THEN s' = [s EXCEPT !.phase = "run"]
     ELSE LET k == Head(s.batch) IN
       \/ s' = [s EXCEPT !.batch = Tail(@), !.fires[k] = @ + 1, !.st[k] = "fired",
                         !.late = @ \/ (AllowError /\ s.ret[k])]
       \/ AllowError /\ s' = [s EXCEPT !.batch = <<>>, !.phase = "dead"]
Wake == s.phase = "sleep" /\ s.now >= s.wake /\ s' = [s EXCEPT !.phase = "run"]
TimerNext == \/ \E k \in Ids, d \in Delays : Arm(k, d)
             \/ \E k \in Ids : Cancel(k)
             \/ Tick \/ Lock \/ Pop \/ Callback \/ Wake
T == mode = "timer"
TPopSound     == T => ~s.badpop                       (* never fired before its due ms *)
TPopComplete  == T => (Locked /\ PopDue.cand = {} => \A i \in Armed(s.bkt) : s.due[i] > s.now)
TBucketExact  == T => \A i \in Armed(s.bkt) : s.bkt[i] = BucketFor(s.cur, s.due[i])
TCurBehindNow == T => (~s.spc /\ Armed(s.bkt) # {} => s.cur <= s.now \div TK)
TFirstMin     == T => LET A == Armed(s.bkt) IN A # {} =>
   Min({s.due[i] : i \in A}) = Min({s.due[i] : i \in {j \in A : s.bkt[j] = Min({s.bkt[l] : l \in A})}})
TNoDouble     == T => \A k \in Ids : s.fires[k] <= 1
TCancelWins   == T => \A k \in Ids : s.st[k] = "cancelled" => s.fires[k] = 0
TNoLost       == T => /\ \A k \in Ids : s.st[k] # "lost"
                      /\ \A k \in Ids : s.st[k] = "armed" => \E i \in Slots : s.own[i] = k /\ s.bkt[i] # NoB
TNoLostWakeup == T => /\ (s.phase = "sleep" => \A i \in Armed(s.bkt) : s.wake <= s.due[i])
                      /\ (s.phase = "off" => Armed(s.bkt) = {})
(* after a full drain at `now`, everything collected is due and everything left is not *)
TBatchMonotone == T => (Locked /\ PopDue.cand = {} =>
   \A n \in 1..Len(s.batch), i \in Armed(s.bkt) : s.dl[s.batch[n]] <= s.now /\ s.now < s.due[i])
(* properties the code does NOT have; checked with an expected counterexample *)
XStrictDueOrder        == T => ~s.inv
XNoFireAfterCancelRet  == T => ~s.late
XWorkerSurvivesError   == T => (s.phase = "dead" => Armed(s.bkt) = {})

(* ------------------------------ swar ------------------------------ *)
RECURSIVE XorN(_, _, _)
XorN(a, b, n) == IF n = 0 THEN 0
  ELSE (IF a % 2 = b % 2 THEN 0 ELSE 1) + 2 * XorN(a \div 2, b \div 2, n - 1)
Byte == 0..255
XQ == [v \in Byte |-> XorN(v, 34, 8)]
XB == [v \in Byte |-> XorN(v, 92, 8)]
Fold == [v \in Byte |-> IF (v \div 32) % 2 = 1 THEN v ELSE v + 32]
XL == [v \in Byte |-> XorN(Fold[v], 123, 8)]
XR == [v \in Byte |-> XorN(Fold[v], 125, 8)]
Sub(x, k, bin) == LET r == x - k - bin IN [r |-> r % 256, b |-> IF r < 0 THEN 1 ELSE 0]
Hi(x, k, bin) == Sub(x, k, bin).r >= 128 /\ (Mutant = "swarNoNot" \/ x < 128)
Variants == {"json", "ascii", "struct"}
Scalar(v) == CASE s.va = "json"  -> v \in {34, 92} \/ v < 32
               [] s.va = "ascii" -> v \in {34, 92} \/ v < 32 \/ v >= 128
               [] OTHER          -> v \in {34, 92, 91, 93, 123, 125}
Flag(v) == \/ Hi(XQ[v], 1, s.q) \/ Hi(XB[v], 1, s.b)
           \/ s.va = "struct" /\ (Hi(XL[v], 1, s.l) \/ Hi(XR[v], 1, s.r))
           \/ s.va # "struct" /\ Hi(v, 32, s.c)
           \/ s.va = "ascii" /\ v >= 128
SwarNext == s.i < 8 /\ \E v \in Byte :
  s' = [s EXCEPT !.i = @ + 1, !.q = Sub(XQ[v], 1, s.q).b, !.b = Sub(XB[v], 1, s.b).b,
        !.c = IF s.va = "struct" THEN 0 ELSE Sub(v, 32, s.c).b,
        !.l = IF s.va = "struct" THEN Sub(XL[v], 1, s.l).b ELSE 0,
        !.r = IF s.va = "struct" THEN Sub(XR[v], 1, s.r).b ELSE 0,
        !.fs = IF s.fs = 8 /\ Scalar(v) THEN s.i ELSE @,
        !.fw = IF s.fw = 8 /\ Flag(v) THEN s.i ELSE @]
SwarNoFalseNeg == mode = "swar" => s.fw <= s.fs
SwarNoFalsePos == mode = "swar" => s.fw >= s.fs

(* ------------------------------ scan ------------------------------ *)
(* bytes [0,n); first stop byte at hit (hit = n: none) *)
ScanNext == s.ret = -1 /\ s' =
  LET w == IF s.pos + 16 <= s.n /\ s.width = 16 THEN 16
           ELSE IF s.pos + (IF Mutant = "tail" THEN 7 ELSE 8) <= s.n /\ s.width >= 8 THEN 8 ELSE 1
      e == IF s.pos + w > s.n THEN s.n ELSE s.pos + w
  IN IF s.pos >= s.n THEN [s EXCEPT !.ret = s.n]
     ELSE IF s.hit < e THEN [s EXCEPT !.ret = s.hit, !.rd = Max2(@, s.pos + w)]
     ELSE [s EXCEPT !.pos = @ + w, !.width = w, !.rd = Max2(@, s.pos + w)]
ScanExact  == mode = "scan" => (s.ret # -1 => s.ret = s.hit)
ScanBounds == mode = "scan" => s.rd <= s.n /\ s.pos <= s.hit

(* reachability probes: each must be VIOLATED, otherwise the model is vacuous *)
RScanTail   == ~(mode = "scan" /\ s.n = 31 /\ s.pos = 30 /\ s.width = 1 /\ s.ret = -1)
RSwarFalseLane == ~(mode = "swar" /\ s.va = "json" /\ s.i = 7 /\ s.fs = 0 /\ s.fw = 0 /\ s.b = 1)
ROverflow   == T => \A i \in Slots : s.bkt[i] # OVF
RCascaded   == T => ~(Locked /\ Armed(s.bkt) # {} /\ (LET p == PopDue IN p.cand # {} /\ L2(p.cur) > L2(s.cur)))
RStaleCancel == T => ~(\E k \in Ids : s.ret[k] /\ s.st[k] = "fired" /\ s.own[s.hs[k]] # 0)
Init == /\ mode \in Modes
        /\ CASE mode = "line"  -> s = [q |-> <<>>]
             [] mode = "frame" -> s = [q |-> <<>>, mask |-> {}]
             [] mode = "timer" -> s = TimerInit
             [] mode = "swar"  -> \E va \in Variants : s = [va |-> va, i |-> 0, q |-> 0, b |-> 0,
                                      c |-> 0, l |-> 0, r |-> 0, fs |-> 8, fw |-> 8]
             [] mode = "scan"  -> \E n \in 0..MaxScan : \E f \in 0..n : \E x \in f..n :
                                      s = [n |-> n, pos |-> f, hit |-> x, ret |-> -1, width |-> 16, rd |-> 0]
Next == /\ mode' = mode
        /\ CASE mode = "line" -> LineNext [] mode = "frame" -> FrameNext [] mode = "timer" -> TimerNext
             [] mode = "swar" -> SwarNext [] mode = "scan" -> ScanNext
Spec == Init /\ [][Next]_vars
=============================================================================
