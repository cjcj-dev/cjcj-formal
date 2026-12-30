--------------------------- MODULE SortInvariant ---------------------------
EXTENDS Naturals

\* sort_util.cj:75-85,306-335. Use [lo,hi) instead of inclusive end.
\* a[i] is the original index of the item at i. keys never move.
CONSTANTS MaxLen, Keys
VARIABLES n, keys, desc, lo, hi, a, cursor, left, right
fixed == <<n, keys, desc, lo, hi>>
vars == <<fixed, a, cursor, left, right>>
Ids == 0..(n-1)
Before(i, j) == IF desc THEN keys[a[i]] > keys[a[j]]
                        ELSE keys[a[i]] < keys[a[j]]

Init ==
    /\ n \in 0..MaxLen
    /\ keys \in [Ids -> Keys]
    /\ desc \in BOOLEAN
    /\ lo \in 0..n
    /\ hi \in lo..n
    /\ a = [i \in Ids |-> i]
    /\ cursor = IF lo = hi THEN lo ELSE lo+1
    /\ left = lo
    /\ right = cursor

\* First strictly greater item. Equal keys stay left of the new point.
Probe ==
    /\ cursor < hi /\ left < right
    /\ LET mid == left + ((right-left) \div 2)
       IN IF Before(cursor, mid)
          THEN /\ right' = mid /\ UNCHANGED left
          ELSE /\ left' = mid+1 /\ UNCHANGED right
    /\ UNCHANGED <<fixed, a, cursor>>

Insert ==
    /\ cursor < hi /\ left = right
    /\ a' = [i \in Ids |-> CASE i = left -> a[cursor]
                             [] left < i /\ i <= cursor -> a[i-1]
                             [] OTHER -> a[i]]
    /\ cursor' = cursor + 1
    /\ left' = lo /\ right' = cursor + 1
    /\ UNCHANGED fixed

Done == cursor = hi
Step == Probe \/ Insert
Next == Step \/ (Done /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars /\ WF_vars(Step)

Bounds ==
    /\ n \in 0..MaxLen /\ lo \in 0..n /\ hi \in lo..n
    /\ cursor \in lo..hi /\ left \in lo..cursor /\ right \in left..cursor
    /\ keys \in [Ids -> Keys] /\ desc \in BOOLEAN /\ a \in [Ids -> Ids]
    /\ \A i \in Ids : (i < lo \/ i >= cursor) => a[i] = i
Permutation == {a[i] : i \in Ids} = Ids
Stability ==
    \A i,j \in Ids : (i < j /\ keys[a[i]] = keys[a[j]]) => a[i] < a[j]
Partition ==
    cursor < hi =>
        /\ \A i \in lo..(left-1) : ~Before(cursor, i)
        /\ \A i \in right..(cursor-1) : Before(cursor, i)
SortedTo(stop) == \A i,j \in lo..(stop-1) : i < j => ~Before(j, i)
SortedPrefix == SortedTo(cursor)
SortedResult == Done => SortedTo(hi)
Terminates == <>Done
=============================================================================
