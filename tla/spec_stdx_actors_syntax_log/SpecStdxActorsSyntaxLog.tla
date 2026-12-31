-------------------- MODULE SpecStdxActorsSyntaxLog --------------------
EXTENDS Naturals, Sequences, FiniteSets
CONSTANTS N, Capacity, Mutant
VARIABLES a, test
vars == <<a, test>>

\* Linearization at queue insertion. IDs are admission tickets, not thread IDs.
\* 0 pending, 1 Okay, 2 Exc, 3 Err. Cancellation belongs to the worker.
Empty == [n |-> 0, q |-> <<>>, busy |-> {}, done |-> <<>>, phase |-> 0, results |-> <<>>]
Actor == <<0,0,0>>
Posted == 1..a.n
Finished == DOMAIN a.done
Queued == {a.q[j] : j \in DOMAIN a.q}
Idle == a.busy = {}
Post == <<1,a.n+1>>
Take(i) == <<2,i>>
Cancel == <<6,0>>
Stop == <<7,0>>
Publish == (3..5) \X a.busy
Poll == {<<8+a.results[i],i>> : i \in Posted}

\* Concrete mailbox, worker and future observations. Poll is read-only.
Offered ==
    (IF a.phase = 0 /\ a.n < N /\ Len(a.q) < Capacity THEN {Post} ELSE {})
    \cup (IF Idle /\ Len(a.q) > 0 THEN {Take(Head(a.q))} ELSE {})
    \cup Publish \cup Poll
    \cup (IF a.phase = 0 THEN {Cancel} ELSE {})
    \cup (IF a.phase = 1 /\ Idle /\ a.q = <<>> THEN {Stop} ELSE {})
Impl ==
    IF Mutant = 1 /\ Idle /\ Len(a.q) > 1 THEN Offered \cup {Take(a.q[2])}
    ELSE IF Mutant = 2 THEN Offered \ {Cancel}
    ELSE Offered

\* Abstract history uses a completed prefix and at most one outstanding start.
d == Len(a.done)
started == d + Cardinality(a.busy)
Required ==
    (IF a.phase = 0 /\ a.n < N /\ a.n < started+Capacity THEN {Post} ELSE {})
    \cup (IF started = d /\ d < a.n THEN {Take(d+1)} ELSE {})
    \cup ((3..5) \X ((d+1)..started))
    \cup ({8} \X ((d+1)..a.n))
    \cup {<<8+a.done[i],i>> : i \in 1..d}
    \cup (IF a.phase = 0 THEN {Cancel} ELSE {})
    \cup (IF a.phase = 1 /\ d = a.n THEN {Stop} ELSE {})
Step(e) ==
    CASE e[1] = 1 -> [a EXCEPT !.n = @+1, !.q = Append(@,e[2]), !.results = Append(@,0)]
      [] e[1] = 2 -> [a EXCEPT !.busy = @ \cup {e[2]}, !.q = Tail(@)]
      [] e[1] \in 3..5 -> [a EXCEPT !.busy = @ \ {e[2]}, !.done = Append(@,e[1]-2),
                          !.results[e[2]] = IF Mutant=3 THEN 0 ELSE e[1]-2]
      [] OTHER -> [a EXCEPT !.phase = @+1]

\* Independent finite input families. Each result is a set of permitted
\* observations, including the empty set for invalid inputs.
Grid(k,xs,ys) == {k} \X xs \X ys
Cases ==
    Grid(1,0..5,0..5)       \* column 1+x, y=0 newline else rune count
    \cup Grid(2,0..5,0..6)  \* adjacent token intervals
    \cup Grid(3,1..3,2..7)  \* precedence Add, Mul, Exp, side bit
    \cup Grid(4,0..7,0..5)  \* threshold ALL..OFF vs TRACE..FATAL
    \cup Grid(5,0..255,0..1) \* text/JSON escape width and low digit
    \cup Grid(6,0..1,0..1)  \* first/subsequent, root/nested separator
    \cup Grid(7,0..7,0..1)  \* three case bits, 4 default or 5 parent
    \cup Grid(8,0..64,0..2) \* final sextet (64 invalid), padding
    \cup Grid(9,0..15,0..15) \* hex pair
    \cup Grid(10,0..3,0..3) \* intern length, pool limit (0 disabled)
    \cup Grid(11,0..11,0..11) \* priorities of two queued jobs
Guard(b,v) == IF b THEN {v} ELSE {}
Short == {8,9,10,12,13,34,92}
\* Text uses upper-case digits, the JSON stream uses lower-case ones.
Digit(n,mode) == IF n<10 THEN 48+n ELSE (IF mode=0 THEN 55 ELSE 87)+n
Calc(k,x,y) ==
    CASE k=1 -> {IF y=0 THEN <<2,1>> ELSE <<1,1+x+y>>}
      [] k=2 -> Guard(~(1+x > y),y)
      [] k=3 -> {IF x < y\div 2 THEN TRUE ELSE
                   x = y\div 2 /\ (IF x=3 THEN y%2=0 ELSE y%2=1)}
      [] k=4 -> Guard(IF Mutant=5 THEN x < y+1 ELSE x <= y+1,y)
      [] k=5 -> {IF x<32 \/ x \in {34,92,127} THEN
                   (IF x \in Short THEN <<2,0>> ELSE <<6,Digit(x%16,y)>>) ELSE <<1,x>>}
      [] k=6 -> {<<(IF x=0 THEN 0 ELSE IF y=0 THEN 32 ELSE 44),
                    (IF y=0 THEN 61 ELSE 58)>>}
      [] k=7 -> {IF x>=4 THEN 3 ELSE IF x>=2 THEN 2 ELSE IF x=1 THEN 1 ELSE y+4}
      [] k=8 -> Guard(x<64 /\ (y=0 \/ (y=1 /\ x%4=0) \/ (y=2 /\ (Mutant=4 \/ x%16=0))),3-y)
      [] k=9 -> {16*x+y}
      [] k=10 -> Guard(y#0 /\ x#0 /\ ~(x>y),x)
      [] k=11 -> Guard(x>0 /\ y>0 /\ x<=10 /\ y<=10, IF y>x THEN 2 ELSE 1)
Contract(k,x,y) ==
    CASE k=1 -> {IF y=0 THEN <<2,1>> ELSE <<1,1+Cardinality(1..(x+y))>>}
      [] k=2 -> Guard(y>x,y)
      [] k=3 -> {2*x < y-1 \/ (x<3 /\ y=2*x+1) \/ (x=3 /\ y=6)}
      [] k=4 -> Guard(x \in 0..(y+1),y)
      [] k=5 -> LET digits == IF y=0 THEN <<65,66,67,68,69,70>> ELSE <<97,98,99,100,101,102>>
                    lo == x%16
                IN {IF x \in {8,9,10,12,13,34,92} THEN <<2,0>> ELSE
                    IF x \in 32..126 \/ x>=128 THEN <<1,x>> ELSE
                    <<6,IF lo<=9 THEN 48+lo ELSE digits[lo-9]>>}
      [] k=6 -> {<< << <<0,32>>,<<0,44>> >>[y+1][x+1], <<61,58>>[y+1] >>}
      [] k=7 -> LET hits == {i \in 1..3 : (x \div (2^(i-1)))%2=1}
                IN {IF hits={} THEN 4+y ELSE CHOOSE j \in hits : \A i \in hits : i<=j}
      [] k=8 -> Guard(x \in {i*(4^y) : i \in 0..(63 \div (4^y))},3-y)
      [] k=9 -> {v \in (16*x)..(16*x+15) : v%16=y}
      [] k=10 -> Guard(x \in 1..y,x)
      [] k=11 -> Guard(<<x,y>> \in (1..10) \X (1..10), IF x>=y THEN 1 ELSE 2)
Observed == IF test=Actor THEN Impl ELSE Calc(test[1],test[2],test[3])
Allowed == IF test=Actor THEN Required ELSE Contract(test[1],test[2],test[3])
Soundness == Observed \subseteq Allowed
Completeness == Allowed \subseteq Observed
Mutex == Cardinality(a.busy) <= 1
FIFO == /\ a.busy = (d+1)..started
        /\ a.n = started+Len(a.q)
        /\ \A j \in DOMAIN a.q : a.q[j] = started+j
Future == /\ DOMAIN a.results = Posted
          /\ \A i \in Finished : a.results[i] = a.done[i]
          /\ \A i \in Posted \ Finished : a.results[i] = 0
          /\ \A i \in Finished : a.done[i] \in 1..3
          /\ Finished \cup Queued \cup a.busy = Posted
          /\ Finished \cap (Queued \cup a.busy) = {}
Lifecycle == /\ a.phase \in 0..2 /\ a.n \in 0..N /\ Len(a.q)<=Capacity
             /\ (a.phase=2 => d=a.n)
Init == a=Empty /\ test \in Cases \cup {Actor}
Work == /\ test=Actor /\ a.phase#2
        /\ \E e \in Impl : e[1]<8 /\ a'=Step(e)
        /\ UNCHANGED test
Next == Work \/ ((test#Actor \/ a.phase=2) /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars /\ WF_vars(Work)
Drain == (test=Actor /\ a.phase=1) ~> (a.phase=2 /\ d=a.n)
=============================================================================
