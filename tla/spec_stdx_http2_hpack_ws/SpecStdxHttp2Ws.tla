------------------------ MODULE SpecStdxHttp2Ws ------------------------
EXTENDS Integers, Sequences, FiniteSets
CONSTANT Fault
VARIABLE node

\* Each projection explores all finite traces independently. An intermediate
\* node records the action so even loops and parallel edges survive DOT export.
\* An absent edge is a rejection. Each edge is <<input, resulting state>>.
\* RFC 9113 section 5.1. 0 idle, 1/2 reserved local/remote, 3 open,
\* 4/5 half closed local/remote, 6 closed. Orient around the acting end.
Flip(s) == <<0,2,1,3,5,4,6>>[s+1]
Orient(s,d) == IF d=0 THEN s ELSE Flip(s)
\* PUSH reserves the promised stream. HEADERS and DATA each have a FIN form.
StreamStep(s,a) ==
  CASE a=1 -> IF s=0 THEN 1 ELSE -1
    [] a=6 -> IF s \in 1..5 THEN 6 ELSE -1
    [] a \in {2,3} /\ s \in {0,1,3,5} ->
         IF s \in {1,5} THEN (IF a=3 THEN 6 ELSE 5)
                        ELSE (IF a=3 THEN 4 ELSE 3)
    [] a \in {4,5} /\ s \in {3,5} -> IF a=4 THEN s ELSE (IF s=3 THEN 4 ELSE 6)
    [] OTHER -> -1
Stream(s) ==
  LET D == {p \in ((0..1) \X (1..6)) : StreamStep(Orient(s,p[1]),p[2]) >= 0}
  IN {<<10*d+a,Orient(StreamStep(Orient(s,d),a),d)>> : <<d,a>> \in D}
StreamRFC(s) ==
  CASE s=0 -> {<<1,1>>,<<11,2>>,<<2,3>>,<<12,3>>,<<3,4>>,<<13,5>>}
    [] s=6 -> {}
    [] OTHER -> {<<6,6>>,<<16,6>>} \cup
       CASE s=1 -> {<<2,5>>,<<3,6>>}
         [] s=2 -> {<<12,4>>,<<13,6>>}
         [] s=3 -> {<<2,3>>,<<3,4>>,<<4,3>>,<<5,4>>,
                     <<12,3>>,<<13,5>>,<<14,3>>,<<15,5>>}
         [] s=4 -> {<<12,4>>,<<13,6>>,<<14,4>>,<<15,6>>}
         [] s=5 -> {<<2,5>>,<<3,6>>,<<4,5>>,<<5,6>>}

\* Incoming field blocks. Per stream id i, tags 0/1 open/complete a
\* HEADERS or PUSH_PROMISE, 2/3 continue/end it. 1 is other traffic.
Block(s) ==
  LET D == {p \in ({1,3} \X (0..3)) :
               IF s=0 THEN p[2]<2 ELSE p[1]=s /\ p[2]>=2}
  IN {<<10*i+k,IF k%2=0 THEN i ELSE 0>> : <<i,k>> \in D}
     \cup (IF s=0 THEN {<<1,0>>} ELSE {})
BlockRFC(s) ==
  CASE s=0 -> {<<1,0>>,<<10,1>>,<<11,0>>,<<30,3>>,<<31,0>>}
    [] s=1 -> {<<12,1>>,<<13,0>>}
    [] s=3 -> {<<32,3>>,<<33,0>>}

\* One active stream, sender credit <<connection,stream,initial>>.
\* DATA payload includes padding. Zero length END_STREAM takes no credit.
MaxW == 3
Flow(c,w,b) ==
  {<<n,<<c-n,w-n,b>>>> : n \in {k \in 0..MaxW : k=0 \/ (k<=c /\ k<=w)}}
  \cup {<<10+n,<<c+n,w,b>>>> : n \in 1..(MaxW-c)}
  \cup {<<20+n,<<c,w+n,b>>>> : n \in {k \in 1..MaxW : w+k<=MaxW}}
  \cup {<<30+n,<<c,w+n-b,n>>>> : n \in {k \in 0..MaxW : w+k-b<=MaxW}}
FlowRFC(c,w,b) ==
  LET debt == b-w
      spent == MaxW-c
      Account(x,y,z) == <<MaxW-x,z-y,z>>
  IN {<<0,<<c,w,b>>>>}
     \cup {<<n,Account(spent+n,debt+n,b)>> :
             n \in {k \in 1..MaxW : spent+k<=MaxW /\ debt+k<=b}}
     \cup {<<10+n,Account(spent-n,debt,b)>> : n \in 1..spent}
     \cup {<<20+n,Account(spent,debt-n,b)>> :
             n \in {k \in 1..MaxW : debt-k>=b-MaxW}}
     \cup {<<30+n,Account(spent,debt,n)>> :
             n \in {k \in 0..MaxW : debt>=k-MaxW}}

\* HPACK entries oldest first. 32 octets overhead plus name/value.
Caps == {0,33,34,66,67,68,102}
Sizes == {33,34,103}
RECURSIVE Cost(_), Trim(_,_)
Cost(q) == IF q= <<>> THEN 0 ELSE Head(q)+Cost(Tail(q))
Trim(q,c) == IF Cost(q)<=c THEN q ELSE Trim(Tail(q),c)
Keep(q,c) ==
  LET Suff(i) == SubSeq(q,i+1,Len(q))
      fits == {i \in 0..Len(q) : Cost(Suff(i))<=c}
  IN Suff(CHOOSE i \in fits : \A j \in fits : i<=j)
Table(c,q) ==
  {<<n,<<c,IF n>c THEN <<>> ELSE Append(Trim(q,c-n),n)>>>> : n \in Sizes}
  \cup {<<200+n,<<n,Trim(q,n)>>>> : n \in Caps}
TableRFC(c,q) ==
  {<<n,<<c,Keep(Append(q,n),c)>>>> : n \in Sizes}
  \cup {<<200+n,<<n,Keep(q,n)>>>> : n \in Caps}

\* Saturated 5-bit HPACK integer. State = accumulated value and weight.
\* Two continuation octets, representative 7-bit digits, stop returns idle.
Digits == {0,1,127}
IntStep(v,m) ==
  IF m=0 THEN {<<n,<<n,-1>>>> : n \in 0..30} \cup {<<31,<<31,1>>>>}
  ELSE IF m<0 THEN {<<256,<<0,0>>>>}
  ELSE {<<d,<<v+d*m,-1>>>> : d \in Digits}
       \cup (IF m=1 THEN {<<128+d,<<v+d,m*128>>>> : d \in Digits} ELSE {})
IntRFC(v,m) ==
  CASE m=0 -> {<<n,<<n,IF n=31 THEN 1 ELSE -1>>>> : n \in 0..31}
    [] m=1 -> {<<128,<<31,128>>>>,<<129,<<32,128>>>>,<<255,<<158,128>>>>,
               <<0,<<31,-1>>>>,<<1,<<32,-1>>>>,<<127,<<158,-1>>>>}
    [] m=128 -> {<<0,<<v,-1>>>>,<<1,<<128+v,-1>>>>,<<127,<<16256+v,-1>>>>}
    [] OTHER -> {<<256,<<0,0>>>>}

\* HPACK bit offset after whole symbol codes (5, 6 or 30 bits).
\* Labels 100+p finish a string with p EOS-prefix bits. EOS itself absent.
Huff(s) == {<<k,(s+k)%8>> : k \in {5,6,30}} \cup {<<100+((8-s)%8),0>>}
HuffRFC(s) ==
  {<<5,(s+5)%8>>,<<6,(s+6)%8>>,<<30,(s+6)%8>>}
  \cup {<<100+p,0>> : p \in {k \in 0..7 : (s+k)%8=0}}

\* WebSocket receive state 0 ready, 1 text, 2 binary, 3 close received.
\* Label 10*opcode+FIN for data. Ping/Pong/Close include payload class.
\* Class 0 empty, 1 single, 2 valid 125, 3 oversized, 4 reserved status.
WS(s) ==
  IF s=3 THEN {} ELSE
  LET D == {p \in ((0..2) \X (0..1)) : (p[1]=0) = (s#0)}
      C == {p \in ((8..10) \X (0..1) \X (0..4)) :
               p[2]=1 /\ p[3]#3 /\ (p[1]#8 \/ p[3] \in {0,2})}
  IN {<<10*o+f,IF f=1 THEN 0 ELSE (IF o=0 THEN s ELSE o)>> : <<o,f>> \in D}
     \cup {<<100*o+10*f+k,IF o=8 THEN 3 ELSE s>> : <<o,f,k>> \in C}
WSRFC(s) ==
  IF s=3 THEN {} ELSE
    {<<810,3>>,<<812,3>>} \cup {<<i,s>> : i \in {910,911,912,914,1010,1011,1012,1014}}
    \cup (IF s=0 THEN {<<10,1>>,<<11,0>>,<<20,2>>,<<21,0>>}
          ELSE {<<0,s>>,<<1,0>>})

\* Cookie pair DFA after trimming. 1 tchar, 2 '=', 3 quote, 4 other
\* cookie-octet, 5 end. tchar is a subset of cookie-octet.
Cookie(s) ==
  CASE s=0 -> {<<1,1>>}
    [] s=1 -> {<<1,1>>,<<2,2>>}
    [] s=2 -> {<<3,3>>,<<5,0>>} \cup {<<i,4>> : i \in {1,2,4}}
    [] s=3 -> {<<3,5>>} \cup {<<i,3>> : i \in {1,2,4}}
    [] s=4 -> {<<5,0>>} \cup {<<i,4>> : i \in {1,2,4}}
    [] s=5 -> {<<5,0>>}
CookieRFC(s) ==
  (IF s<=1 THEN {<<1,1>>} ELSE {})
  \cup (IF s=1 THEN {<<2,2>>} ELSE {})
  \cup (IF s \in {2,3,4} THEN {<<i,IF s=3 THEN 3 ELSE 4>> : i \in {1,2,4}} ELSE {})
  \cup (IF s \in {2,3} THEN {<<3,2*s-1>>} ELSE {})
  \cup (IF s \in {2,4,5} THEN {<<5,0>>} ELSE {})
\* MIME boundary length and space flag. Token 3 terminates the value.
Boundary(n,t) ==
  (IF n<70 THEN {<<1,<<n+1,0>>>>,<<2,<<n+1,1>>>>} ELSE {})
  \cup (IF n>0 /\ t=0 THEN {<<3,<<0,0>>>>} ELSE {})
BoundaryRFC(n,t) ==
  {<<k,<<n+1,k-1>>>> : k \in {i \in 1..2 : n+1 \in 1..70}}
  \cup (IF n \in 1..70 /\ t#1 THEN {<<3,<<0,0>>>>} ELSE {})

Start == <<0,0,<<3,3,3>>,<<68,<<>>>>,<<0,0>>,0,0,0,<<0,0>>>>
Tag == node[1]
S == node[2]
Edges ==
  CASE Tag=1 -> Stream(S)
    [] Tag=2 -> Block(S)
    [] Tag=3 -> Flow(S[1],S[2],S[3])
    [] Tag=4 -> Table(S[1],S[2])
    [] Tag=5 -> IntStep(S[1],S[2])
    [] Tag=6 -> Huff(S)
    [] Tag=7 -> WS(S)
    [] Tag=8 -> Cookie(S)
    [] Tag=9 -> Boundary(S[1],S[2])
Reference ==
  CASE Tag=1 -> StreamRFC(S)
    [] Tag=2 -> BlockRFC(S)
    [] Tag=3 -> FlowRFC(S[1],S[2],S[3])
    [] Tag=4 -> TableRFC(S[1],S[2])
    [] Tag=5 -> IntRFC(S[1],S[2])
    [] Tag=6 -> HuffRFC(S)
    [] Tag=7 -> WSRFC(S)
    [] Tag=8 -> CookieRFC(S)
    [] Tag=9 -> BoundaryRFC(S[1],S[2])
Checked ==
  IF Fault=1 /\ Tag=7 /\ S=0 THEN Edges \cup {<<1,0>>}
  ELSE IF Fault=2 /\ Tag=1 /\ S=3 THEN Edges \ {<<5,4>>}
  ELSE Edges
Init == \E i \in DOMAIN Start : node = <<i,Start[i],-1>>
Next ==
  IF node[3]# -1 THEN node'= <<Tag,S,-1>>
  ELSE \/ \E e \in Checked : node'= <<Tag,e[2],e[1]>>
       \/ Checked={} /\ UNCHANGED node
Spec == Init /\ [][Next]_node
Soundness == node[3]# -1 \/ Checked \subseteq Reference
Completeness == node[3]# -1 \/ Reference \subseteq Checked
Bounds ==
  CASE Tag=1 -> S \in 0..6
    [] Tag=2 -> S \in {0,1,3}
    [] Tag=3 -> S[1] \in 0..MaxW /\ S[3] \in 0..MaxW /\ S[2] \in (S[3]-MaxW)..MaxW
    [] Tag=4 -> S[1] \in Caps /\ Cost(S[2])<=S[1] /\ Len(S[2])<=3
    [] Tag=5 -> S[1] \in 0..16414 /\ S[2] \in {-1,0,1,128}
    [] Tag=6 -> S \in 0..7
    [] Tag=7 -> S \in 0..3
    [] Tag=8 -> S \in 0..5
    [] Tag=9 -> S[1] \in 0..70 /\ S[2] \in 0..1
=========================================================================
