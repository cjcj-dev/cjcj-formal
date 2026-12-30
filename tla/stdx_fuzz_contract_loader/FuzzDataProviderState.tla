----------------------- MODULE FuzzDataProviderState -----------------------
EXTENDS Integers, Sequences

CONSTANTS Alphabet, MaxCount
VARIABLES data, offset, remaining, last
vars == <<data, offset, remaining, last>>

\* Exhaust short tapes, then exercise exact 8-byte fits and UTF boundaries.
Tapes == (UNION {[1..n -> Alphabet] : n \in 0..2})
         \cup {<<65,66,67>>, <<240,128,128,128>>, <<237,160,128,194>>,
               <<255,248,127,128,0,224,0,0>>, <<0,128,255,127,1,2,3,4>>}
Counts == (-1)..MaxCount
Widths == {1,2,4,8}
Kinds == {"init","uint","int","array","ascii","utf","all","allAscii","allUtf"}
Min(a,b) == IF a < b THEN a ELSE b

\* CJ_fix_to_utf8 consumes a whole unit or stops. Its rewriting happens
\* on a clone. Only the length of the repaired prefix is observable here.
Unit(b) == CASE b < 128 -> 1
             [] b < 224 /\ b >= 128 -> 2
             [] b < 240 /\ b >= 224 -> 3
             [] b < 248 /\ b >= 240 -> 4
             [] OTHER -> 1
RECURSIVE Prefix(_, _)
Prefix(start, limit) ==
    IF limit = 0 THEN 0
    ELSE LET w == Unit(data[start+1])
         IN IF w > limit THEN 0 ELSE w + Prefix(start+w, limit-w)

\* Scalar values are bounded to 16 bits to stay inside TLC arithmetic.
\* Arrays expose the source byte span, independent of host endianness.
Result(k, raw) ==
    CASE k \in {"int","uint"} ->
         LET u == IF Len(raw) = 1 THEN raw[1] ELSE raw[2]*256 + raw[1]
             m == 256^Len(raw)
         IN <<IF k = "int" /\ u >= m \div 2 THEN u-m ELSE u>>
      [] k \in {"ascii","allAscii"} -> [i \in DOMAIN raw |-> raw[i] % 128]
      [] k \in {"utf","allUtf"} -> <<Len(raw)>>
      [] OTHER -> raw

Init ==
    /\ data \in Tapes
    /\ offset = 0
    /\ remaining = Len(data)
    /\ last = [kind |-> "init", n |-> 0, width |-> 1, start |-> 0,
               before |-> remaining, status |-> "ok", result |-> <<>>]

Read(k,n,w) ==
    LET status == IF n < 0 THEN "invalid"
                  ELSE IF k \in {"array","int","uint"} /\ n > remaining \div w
                       THEN "exhausted" ELSE "ok"
        used == IF status # "ok" THEN 0
                ELSE CASE k = "ascii" -> Min(n,remaining)
                       [] k = "utf" -> Prefix(offset,Min(3*n,remaining))
                       [] k = "allUtf" -> Prefix(offset,remaining)
                       [] k \in {"all","allAscii"} -> remaining
                       [] OTHER -> n*w
        raw == SubSeq(data, offset+1, offset+used)
    IN /\ offset' = offset + used
       /\ remaining' = remaining - used
       /\ UNCHANGED data
       /\ last' = [kind |-> k, n |-> n, width |-> w, start |-> offset,
                   before |-> remaining, status |-> status,
                   result |-> IF status = "ok" THEN Result(k,raw) ELSE <<>>]

Next ==
    \/ \E k \in {"uint","int"}, w \in {1,2} : Read(k,1,w)
    \/ \E n \in Counts, w \in Widths : Read("array",n,w)
    \/ \E k \in {"ascii","utf"}, n \in Counts : Read(k,n,1)
    \/ \E k \in {"all","allAscii","allUtf"} : Read(k,0,1)

Spec == Init /\ [][Next]_vars
Used == offset - last.start
TypeOK ==
    /\ data \in Tapes
    /\ offset \in 0..Len(data) /\ remaining \in 0..Len(data)
    /\ last.kind \in Kinds /\ last.n \in Counts /\ last.width \in Widths
    /\ last.status \in {"ok","invalid","exhausted"}
Conservation == offset + remaining = Len(data)
Monotonicity ==
    /\ offset >= last.start /\ remaining <= last.before
    /\ Used = last.before - remaining
RejectionAtomic ==
    /\ (last.status = "invalid" <=> last.n < 0)
    /\ (last.status = "exhausted" <=>
        last.kind \in {"int","uint","array"} /\ last.n * last.width > last.before)
    /\ (last.status # "ok" => Used = 0 /\ last.result = <<>>)
ArraySpan ==
    last.kind \in {"array","all"} /\ last.status = "ok" =>
        /\ Used = (IF last.kind = "all" THEN last.before ELSE last.n * last.width)
        /\ last.result = SubSeq(data,last.start+1,offset)
IntegerRange ==
    last.kind \in {"int","uint"} /\ last.status = "ok" =>
        LET m == 256^last.width
            x == last.result[1]
        IN /\ Used = last.width
           /\ IF last.kind = "uint" THEN x \in 0..(m-1)
              ELSE x \in (0 - (m \div 2))..((m \div 2)-1)
           /\ x % 256 = data[last.start+1]
           /\ (last.width = 2 => (x % m) \div 256 = data[offset])
AsciiBound ==
    last.kind \in {"ascii","allAscii"} /\ last.status = "ok" =>
        /\ Used = (IF last.kind = "ascii" THEN Min(last.n,last.before) ELSE last.before)
        /\ Len(last.result) = Used
        /\ \A i \in 1..Used : last.result[i] \in 0..127
UtfBound ==
    last.kind \in {"utf","allUtf"} /\ last.status = "ok" =>
        LET peek == IF last.kind = "utf" THEN Min(3*last.n,last.before) ELSE last.before
        IN /\ last.result = <<Used>>
           /\ Used \in 0..peek
           /\ Prefix(last.start,Used) = Used
           /\ (Used < peek => Unit(data[offset+1]) > peek-Used)
           /\ (peek > 0 /\ Unit(data[last.start+1]) <= peek => Used > 0)
=============================================================================
