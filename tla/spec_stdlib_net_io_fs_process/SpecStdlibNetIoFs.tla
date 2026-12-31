------------------------- MODULE SpecStdlibNetIoFs -------------------------
EXTENDS Integers, Sequences

\* Disjoint union of four machines. Each edge is one operation or one
\* internal phase. No fairness assumption on peers, children or readiness.
\* Safety and relative completeness are for valid live ranges, bounded
\* syscall results, representable legal seeks, successful I/O and closes,
\* and serialized wait/cache access. Error edges abstract exceptions.
\* "abandoned" models the required cleanup. Fault 5 reproduces the Unix
\* execute/run timeout discrepancy. Hops is a fixture bound, not a limit
\* enforced by Cangjie. Unix realpath is an external resolver.
CONSTANT Fault
VARIABLE x
Min(a,b) == IF a < b THEN a ELSE b
Batch == 2
Cap == 2
Extent == 4
Hops == 2
Depth == 3

\* Socket tuple: operation, two sizes, offsets, phase, array flag, pins.
\* Raw regions remain caller-owned. A "call" borrows storage, a wait never
\* does. One session spans all nonterminal phases. A read ends on EOF.
N(k,a,b,i,j,p,m,h) == <<k,a,b,i,j,p,m,h>>
NetInit ==
    {N("W",a,b,0,0,"ready",m,0) : a,b \in 0..3, m \in 0..1}
    \cup {N("R",a,0,0,0,"ready",m,0) : a \in 1..3, m \in 0..1}

Net(s,ref) ==
    LET k == s[1]
        a == s[2]
        b == s[3]
        i == s[4]
        j == s[5]
        p == s[6]
        m == s[7]
        n1 == Min(a-i,Batch)
        n2 == Min(b-j,Batch-n1)
        \* The contract consumes a single concatenated byte sequence.
        left == a+b-i-j
        window == IF ref THEN Min(Batch,left) ELSE n1+n2
        pins == IF m = 0 THEN 0 ELSE IF i < a /\ b > 0 THEN 2 ELSE 1
        move(q) == N(k,a,b,i,j,q,m,0)
        send(t) ==
            LET u == IF ref THEN Min(a,i+j+t)
                     ELSE IF t <= n1 THEN i+t ELSE i+n1
                v == IF ref THEN i+j+t-u
                     ELSE IF t <= n1 THEN j
                     ELSE IF Fault = 1 THEN j+t ELSE j+t-n1
            IN N(k,a,b,u,v,"ready",m,0)
        counts == IF ~ref /\ Fault = 2 THEN {window} ELSE 1..window
    IN CASE p = "ready" -> IF left = 0 THEN {move("ok")}
                            ELSE {N(k,a,b,i,j,"call",m,pins)}
         [] p = "call" ->
             {move("wait"),move("error")} \cup
             (IF k = "R" THEN {N(k,a,b,t,0,"ok",m,0) : t \in 0..window}
              ELSE {send(t) : t \in counts})
         [] p = "wait" -> {move("ready"),move("error")}
         [] OTHER -> {s}

NetSafe(s) ==
    /\ s[4] \in 0..s[2] /\ s[5] \in 0..s[3]
    /\ (s[5] > 0 => s[4] = s[2])
    /\ (s[6] = "ok" /\ s[1] = "W" => s[4]+s[5] = s[2]+s[3])
    /\ (s[6] # "call" \/ s[7] = 0 => s[8] = 0)
    /\ (s[6] = "call" /\ s[7] = 1 => s[8] \in 1..2)
    /\ (s[1] = "R" => s[4] <= Batch)

\* Physical cursor, availLen (-1 = EOF) or dirty count, ghost cursor,
\* offset in the input staging array, last operation. Seek targets in
\* 0..Extent represent all legal destinations. Begin/End are absolute
\* after resolving the origin. Current uses a logical displacement.
B(k,p,b,l,c,op) == <<k,p,b,l,c,op>>
BufInit == {B(k,0,0,0,0,"open") : k \in {"I","O"}}
Unread(b) == IF b < 0 THEN 0 ELSE b
Buf(s,ref) ==
    LET k == s[1]
        p == s[2]
        b == s[3]
        l == s[4]
        c == s[5]
        u == Unread(b)
        pos == IF ref THEN l ELSE IF k = "I" THEN p-u
               ELSE IF Fault = 7 THEN p ELSE p+b
        relative(t) ==
            IF ref THEN t
            ELSE IF k = "I" THEN p+((t-l)-(IF Fault = 3 THEN 0 ELSE u))
            ELSE p+b+(t-l)
        seeks == {B(k,relative(t),0,t,0,"current") : t \in 0..Extent}
                 \cup {B(k,t,0,t,0,"absolute") : t \in 0..Extent}
        refill == IF b # 0 THEN {}
                  ELSE IF p = Extent THEN {B(k,p,-1,l,c,"eof")}
                  ELSE {B(k,p+n,n,l,0,"fill") : n \in 1..Min(Cap,Extent-p)}
        bypass == IF b = 0 /\ p < Extent
                  THEN {B(k,p+n,0,l+n,c,"direct") : n \in 1..Min(Cap,Extent-p)}
                  ELSE {}
        take(n) == B(k,IF ref THEN l+n+(b-n) ELSE p,b-n,l+n,c+n,"read")
        write(n) ==
            LET direct == n >= Cap
                fits == n <= Cap-b
                dirty == IF direct THEN 0 ELSE IF fits THEN b+n ELSE n
                phys == IF ref THEN l+n-dirty ELSE IF direct THEN p+b+n
                        ELSE IF fits THEN p ELSE p+b
            IN B(k,phys,dirty,l+n,0,"write")
    IN seeks \cup
       (IF k = "I" THEN
            bypass \cup refill \cup {take(n) : n \in 1..u}
            \cup {B(k,p,b,pos,c,"position")}
        ELSE
            {write(n) : n \in 1..(Extent-l)}
            \cup {B(k,pos,0,l,0,op) : op \in {"flush","position"}})

BufSafe(s) ==
    /\ s[2] \in 0..Extent /\ s[4] \in 0..Extent
    /\ s[5] \in 0..Cap
    /\ IF s[1] = "I" THEN
         /\ s[3] \in (-1)..Cap /\ s[5]+Unread(s[3]) <= Cap
         /\ s[4] = s[2]-Unread(s[3])
         /\ (s[3] = -1 => s[2] = Extent)
       ELSE
         /\ s[3] \in 0..Cap /\ s[4] = s[2]+s[3]
         /\ (s[6] \in {"flush","position","current","absolute"} => s[3] = 0)

\* Lexical Path.normalize does not dereference links. Enumerate both
\* root kinds and every prefix of length <= 3 over dot/empty, a, b, ..
\* Stack representation: an empty relative stack renders as ".".
LexInit == {<<"L",r,<<>>,<<>>>> : r \in 0..1}
Push(r,d,t) ==
    IF t = 0 THEN d
    ELSE IF t # 3 THEN Append(d,t)
    ELSE IF d # <<>> /\ d[Len(d)] # 3 THEN SubSeq(d,1,Len(d)-1)
    ELSE IF r = 1 \/ Fault = 8 THEN d ELSE Append(d,3)
\* Reference: scan from the right, pairing each parent with one name.
RECURSIVE Cancel(_,_,_)
Cancel(r,q,n) ==
    IF q = <<>> THEN IF r = 1 THEN <<>> ELSE [i \in 1..n |-> 3]
    ELSE LET t == q[Len(q)]
             rest == SubSeq(q,1,Len(q)-1)
         IN CASE t = 0 -> Cancel(r,rest,n)
              [] t = 3 -> Cancel(r,rest,n+1)
              [] n > 0 -> Cancel(r,rest,n-1)
              [] OTHER -> Append(Cancel(r,rest,0),t)
Lex(s,ref) ==
    LET r == s[2]
        q == s[3]
        d == s[4]
        add(t) == <<"L",r,Append(q,t),
                    IF ref THEN Cancel(r,Append(q,t),0) ELSE Push(r,d,t)>>
    IN IF Len(q) = 3 THEN {s} ELSE {add(t) : t \in 0..3}
LexSafe(s) ==
    /\ Len(s[4]) <= Len(s[3])
    /\ Cancel(s[2],s[4],0) = s[4]
    /\ \A i \in DOMAIN s[4] : s[4][i] # 0 /\ (s[2] = 1 => s[4][i] # 3)

\* Rooted fixture filesystem. 1,2 are directories, 0 is dot/empty,
\* 3 is parent, 4 -> 1/2, 5 -> /2, 6 -> 6, 7 is absent.
\* Recursive canonicalization delegates the hop budget to the resolver.
\* Each case supplies its expected terminal stack or error independently.
Paths == << <<>>, <<3,1,0,2,3>>, <<4,3>>, <<1,5>>, <<6>>, <<7>>,
            <<4,5>>, <<5,5,4>>, <<1,2,1,2>>, <<1,4,3,3>>, <<5,4>> >>
Answers == << <<>>, <<1>>, <<1>>, <<2>>, <<>>, <<>>,
              <<2>>, <<>>, <<>>, <<1>>, <<2,1,2>> >>
Result(i) == CASE i \in {5,8} -> "loop" [] i = 6 -> "missing"
               [] i = 9 -> "long" [] OTHER -> "ok"
F(i,q,d,h,p) == <<"F",i,q,d,h,p>>
FsInit == {F(i,Paths[i],<<>>,0,"walk") : i \in DOMAIN Paths}
Walk(s) ==
    LET i == s[2]
        q == s[3]
        d == s[4]
        h == s[5]
        stop(p) == F(i,<<>>,d,h,p)
    IN IF s[6] # "walk" THEN s
       ELSE IF q = <<>> THEN stop("ok")
       ELSE LET a == Head(q)
                r == Tail(q)
                step(v) == F(i,r,v,h,"walk")
            IN CASE a = 0 -> step(d)
                 [] a = 3 -> step(IF d = <<>> THEN d ELSE SubSeq(d,1,Len(d)-1))
                 [] a = 7 -> stop("missing")
                 [] a \in {4,5,6} ->
                       IF h >= Hops /\ Fault # 4 THEN stop("loop")
                       ELSE F(i,(CASE a = 4 -> <<1,2>> [] a = 5 -> <<2>>
                                 [] OTHER -> <<6>>) \o r,
                              IF a = 5 THEN <<>> ELSE d,h+1,"walk")
                 [] OTHER -> IF Len(d) >= Depth THEN stop("long")
                             ELSE step(Append(d,a))
FsSafe(s) ==
    /\ s[5] \in 0..Hops /\ Len(s[4]) <= Depth
    /\ \A j \in DOMAIN s[4] : s[4][j] \in {1,2}
    /\ (s[6] = "walk" =>
         3*(Hops-Walk(s)[5])+Len(Walk(s)[3]) < 3*(Hops-s[5])+Len(s[3])
         \/ Walk(s)[6] # "walk")
FsSound(s) ==
    s[6] = "walk" \/ (s[6] = Result(s[2]) /\ (s[6] = "ok" => s[4] = Answers[s[2]]))
FsComplete(s) ==
    IF s[6] = "walk" THEN Walk(s) # s
    ELSE Result(s[2]) # "ok" \/ (s[6] = "ok" /\ s[4] = Answers[s[2]])

\* Unix stdio masks, parent and child ends. Negative status encodes a
\* signal. -1 in the cache means empty. Timeout of a public wait keeps
\* ownership; a private execute timeout must clean up before abandonment.
P(p,a,b,z,c,r) == <<"P",p,a,b,z,c,r>>
ProcInit == {P("pipes",m,m,0,-1,0) : m \in 0..7}
Decode(z) == IF z < 0 THEN -z ELSE z
Drop(m,t) == IF (m \div t) % 2 = 1 THEN m-t ELSE m
Proc(s,ref) ==
    LET p == s[2]
        a == s[3]
        b == s[4]
        z == s[5]
        c == s[6]
        r == s[7]
        live(q) == P(q,a,b,z,c,r)
        closed == IF ref THEN 0 ELSE Drop(Drop(Drop(a,1),2),4)
        timeout == P("abandoned",IF ~ref /\ Fault = 5 THEN a ELSE closed,0,-9,9,1)
        waitError == P("waitError",closed,b,0,-1,0)
        poll == P("reaped",a,0,z,IF ref THEN Decode(z)
                                     ELSE IF z = -9 THEN 9 ELSE z,r+1)
    IN CASE p = "pipes" -> {P("run",a,b,0,-1,0),P("failed",0,0,0,-1,0)}
         [] p \in {"run","timeout"} ->
              {live("timeout"),timeout,waitError} \cup {P("exit",a,0,v,-1,0) : v \in {0,7,255,-9}}
         [] p = "exit" -> {poll}
         [] p = "reaped" ->
              IF a = 0 THEN {P("returned",0,0,z,c,r)}
              ELSE IF ref THEN {P(p,a-(CHOOSE t \in {1,2,4} : a % (2*t) >= t /\
                                            a % t = 0),0,z,c,r)}
                   ELSE {P(p,a-(IF a % 2 = 1 THEN 1 ELSE IF a % 4 = 2 THEN 2 ELSE 4),0,z,c,r)}
         [] p = "returned" -> {P("cached",a,b,z,IF ~ref /\ Fault = 6 THEN -1 ELSE c,r)}
         [] OTHER -> {s}
ProcSafe(s) ==
    /\ s[3] \in 0..7 /\ s[4] \in 0..7 /\ s[7] \in 0..1
    /\ (s[2] \in {"pipes","run","timeout"} => s[3] = s[4])
    /\ (s[2] = "waitError" => s[3] = 0 /\ s[6] = -1 /\ s[7] = 0)
    /\ (s[2] \in {"failed","returned","cached","abandoned"} => s[3] = 0 /\ s[4] = 0)
    /\ IF s[2] \in {"reaped","returned","cached","abandoned"}
       THEN s[7] = 1 /\ s[6] = Decode(s[5]) /\ s[4] = 0
       ELSE s[6] = -1 /\ s[7] = 0

Steps(s,ref) ==
    CASE s[1] \in {"R","W"} -> Net(s,ref)
      [] s[1] \in {"I","O"} -> Buf(s,ref)
      [] s[1] = "L" -> Lex(s,ref)
      [] s[1] = "F" -> {Walk(s)}
      [] s[1] = "P" -> Proc(s,ref)
Init == x \in NetInit \cup BufInit \cup LexInit \cup FsInit \cup ProcInit
Next == x' \in Steps(x,FALSE)
Soundness == IF x[1] = "F" THEN FsSound(x) ELSE Steps(x,FALSE) \subseteq Steps(x,TRUE)
Completeness == IF x[1] = "F" THEN FsComplete(x) ELSE Steps(x,TRUE) \subseteq Steps(x,FALSE)
Safety ==
    CASE x[1] \in {"R","W"} -> NetSafe(x)
      [] x[1] \in {"I","O"} -> BufSafe(x)
      [] x[1] = "L" -> LexSafe(x)
      [] x[1] = "F" -> FsSafe(x)
      [] x[1] = "P" -> ProcSafe(x)
=============================================================================
