------------------------ MODULE StringBuilderFormat ------------------------
EXTENDS Integers, Sequences
CONSTANTS Bound, StringMax, Bug
\* Only the initialized prefix of the backing array is observable.
\* snapshot is the saved value. A live view reads from buf until replacement.
VARIABLES buf, used, cap, expected, snapshot, live, reserveOK
vars == <<buf, used, cap, expected, snapshot, live, reserveOK>>
Max(a,b) == IF a > b THEN a ELSE b
Fill(n,c) == [i \in 1..n |-> c]
Default == 32

\* A finite alphabet of complete UTF-8 encodings, including a byte slice.
Runes == {<<65>>, <<195,169>>, <<226,130,172>>, <<240,159,152,128>>}
Slice == <<65,195,169>>
\* Single flag, width, precision, sign, prefix, digits, expected bytes.
Cases == { <<"0",4,-1,<<45>>,<<>>,<<49>>,<<45,48,48,49>>>>,
           <<"0",4,2,<<>>,<<>>,<<49>>,<<32,32,48,49>>>>,
           <<"-",3,-1,<<>>,<<>>,<<49>>,<<49,32,32>>>>,
           <<"+",2,-1,<<43>>,<<>>,<<49>>,<<43,49>>>>,
           <<"#",3,-1,<<>>,<<48,120>>,<<102>>,<<48,120,102>>>> }
Format(c) ==
    LET h == c[4] \o c[5]
        m == IF c[1] = "0" /\ (c[3] = -1 \/ Bug = "precision")
             THEN c[2] - Len(h) ELSE c[3]
        body == h \o Fill(Max(0,m-Len(c[6])),48) \o c[6]
        pad == Fill(Max(0,c[2]-Len(body)),32)
    IN IF c[1] = "-" THEN body \o pad ELSE pad \o body

Init == /\ buf = <<>> /\ used = 0 /\ cap = 1 /\ expected = <<>>
        /\ snapshot = <<>> /\ live = FALSE /\ reserveOK = TRUE

\* expand and appendGrowing double, while reserve adds half. All sums
\* here are small. Int64 wrapping and checked arithmetic are separate SMT VCs.
Put(bytes,ref) ==
    LET need == used + Len(bytes)
        bigger == need > cap
    IN /\ need <= Bound
       /\ cap' = IF bigger THEN (IF Bug = "grow" THEN 2*cap ELSE Max(2*cap,need)) ELSE cap
       /\ buf' = (IF bigger /\ Bug = "copy" THEN <<>> ELSE buf) \o bytes
       /\ used' = IF Bug = "rune" /\ Len(bytes) > 1 THEN used+1 ELSE need
       /\ expected' = expected \o ref
       /\ live' = (live /\ ~bigger)
       /\ UNCHANGED <<snapshot,reserveOK>>

Reserve(n) ==
    LET bigger == cap-used < n
        target == IF Bug = "reserve" THEN n ELSE used+n
    IN /\ cap' = IF bigger THEN Max(cap + (cap \div 2),target) ELSE cap
       /\ reserveOK' = (cap' >= cap /\ cap' - used >= n /\ (bigger \/ cap' = cap))
       /\ live' = (live /\ ~bigger)
       /\ UNCHANGED <<buf,used,expected,snapshot>>

Reset(n) == /\ cap' = n /\ used' = 0 /\ buf' = <<>> /\ expected' = <<>>
            /\ live' = (live /\ Bug = "alias") /\ UNCHANGED <<snapshot,reserveOK>>
ToString == /\ used <= StringMax
            /\ snapshot' = expected /\ live' = TRUE
            /\ UNCHANGED <<buf,used,cap,expected,reserveOK>>
Reject == UNCHANGED vars
Next == \/ \E r \in Runes : Put(r,r)
        \/ Put(Slice,Slice)
        \/ Put(buf,expected)
        \/ \E c \in Cases : Put(Format(c),c[7])
        \/ \E n \in {-1,0,1,3} : Reserve(n)
        \/ \E n \in {1,Default} : Reset(n)
        \/ ToString
        \/ (used > StringMax /\ Reject)
        \* Truncated UTF-8 must fail before grow or copy.
        \/ IF Bug = "utf8" THEN Put(<<195>>,<<>>) ELSE Reject

Capacity == /\ used \in 0..Bound /\ cap \in 1..Max(Default,2*Bound+3)
            /\ used <= cap /\ used = Len(buf)
Content == buf = expected
View == /\ Len(snapshot) <= StringMax
        /\ (live => (Len(snapshot) <= used /\ SubSeq(buf,1,Len(snapshot)) = snapshot))
Layout == \A c \in Cases : Format(c) = c[7]
ReserveSpace == reserveOK
=============================================================================
