---------------------- MODULE RegexMatcherProgress -----------------------
EXTENDS Integers, FiniteSets
CONSTANTS MaxBytes, Fault
\* Independent components use disjoint initial states. A scan models one
\* find-until-None loop between resets. Native UNSET is normalized to n+1.
VARIABLE r
Boundary(p) == p \notin r.cont
After(e) ==
    LET candidates == {i \in (e+1)..(r.n+1) : Boundary(i)}
    IN CHOOSE i \in candidates : \A j \in candidates : i <= j
ScanInit ==
    \E n \in 0..MaxBytes : \E cont \in SUBSET (1..(n-1)),
       begin \in 0..n : \E stop \in begin..n :
       /\ begin \notin cont
       /\ r = [mode |-> "scan", n |-> n, cont |-> cont, stop |-> stop,
               cursor |-> begin, prior |-> -1, start |-> -1, finish |-> -1, done |-> FALSE]
\* Empty continuation set covers byte mode. Otherwise model valid UTF
\* boundaries. An invalid starting offset may instead fail immediately.
Scan ==
    /\ r.mode = "scan" /\ ~r.done
    /\ \/ r' = [r EXCEPT !.done = TRUE]
       \/ \E a \in r.cursor..r.n : \E b \in a..r.n :
            /\ Boundary(a) /\ Boundary(b)
            /\ LET next == IF a # b \/ Fault = "stall" THEN b
                           ELSE IF Fault = "splitUtf" THEN b+1 ELSE After(b)
               IN r' = [r EXCEPT !.prior = r.cursor, !.cursor = next,
                          !.start = a, !.finish = b,
                          !.done = (b > r.stop \/ next > r.n)]
Progress == r.mode = "scan" =>
    /\ r.cursor \in 0..(r.n+1) /\ r.cursor > r.prior
    /\ Boundary(r.cursor)
    /\ r.cursor > r.n => r.done
    /\ r.prior >= 0 =>
          /\ r.prior <= r.start /\ r.start <= r.finish /\ r.finish <= r.n
          /\ r.finish > r.stop => r.done
          /\ IF r.start # r.finish THEN r.cursor = r.finish
             ELSE r.cursor > r.finish /\
                  (\A i \in (r.finish+1)..(r.cursor-1) : ~Boundary(i))

\* rc counts returned pairs including the whole match. A resolved name
\* can address a trailing optional capture beyond the returned vector.
\* The name overload relies on checked array indexing at match_data.cj:106.
GroupInit ==
    \E rc \in {1,2,3,64,65}, enabled, named \in BOOLEAN : \E g \in (-1)..(rc+1) :
        /\ named => enabled /\ g > 0
        /\ r = [mode |-> "group", rc |-> rc, g |-> g, result |-> "ask",
                named |-> named, positions |-> (enabled /\ rc > 1)]
Group ==
    /\ r.mode = "group" /\ r.result = "ask"
    /\ r' = [r EXCEPT !.result =
               IF r.named THEN
                   IF ~r.positions THEN "missing"
                   ELSE IF r.g >= r.rc THEN "arrayBounds" ELSE "read"
               ELSE IF r.g = 0 THEN "whole"
               ELSE IF ~r.positions /\ r.rc > 1 /\ r.g > 0 THEN "disabled"
               ELSE IF r.g < 0 \/ r.g > r.rc \/ (r.g = r.rc /\ Fault # "onePast")
                    THEN "invalid" ELSE "read"]
GroupBounds == r.mode = "group" /\ r.result # "ask" =>
    /\ (r.result = "read") <=> (r.positions /\ r.g \in 1..(r.rc-1))
    /\ (r.result = "whole") <=> (r.g = 0)
    /\ (r.result = "arrayBounds") <=> (r.named /\ r.positions /\ r.g >= r.rc)

\* One direct-mapped collision class of the 64-slot cache, two threads.
\* Handle generations with the same key are distinct after eviction.
\* Collapse locked lookup/recheck and TLS install, counting one reference
\* for each live caller and cache entry. A losing private compile is local.
Threads == 1..2
Handles == 1..6
Key(h) == IF h = 0 THEN 0 ELSE IF h <= 3 THEN 1 ELSE 2
Ref(h,x) == IF h = x THEN 1 ELSE 0
CacheInit ==
    r = [mode |-> "cache", global |-> 0, tls |-> <<0,0>>, user |-> <<0,0>>,
         refs |-> [h \in Handles |-> 0]]
Lookup(t,k) ==
    /\ r.user[t] = 0
    /\ LET local == Key(r.tls[t]) = k
           shared == Key(r.global) = k
           choices == IF local THEN {r.tls[t]} ELSE IF shared THEN {r.global}
                      ELSE {h \in Handles : Key(h) = k /\ r.refs[h] = 0}
       IN \E x \in choices :
            LET delta(h) == Ref(h,x)
                    + (IF local THEN 0 ELSE Ref(h,x)-Ref(h,r.tls[t]))
                    + (IF local \/ shared THEN 0 ELSE Ref(h,x)-
                        (IF Fault = "leak" THEN 0 ELSE Ref(h,r.global)))
            IN r' = [r EXCEPT !.global = IF local THEN r.global ELSE x,
                      !.tls[t] = x, !.user[t] = x,
                      !.refs = [h \in Handles |-> r.refs[h]+delta(h)]]
Cache ==
    /\ r.mode = "cache"
    /\ \E t \in Threads :
         \/ \E k \in 1..2 : Lookup(t,k)
         \/ /\ r.user[t] # 0
            /\ r' = [r EXCEPT !.user[t] = 0, !.refs[r.user[t]] = @-1]
         \/ /\ r.tls[t] # 0 /\ r.user[t] = 0
            /\ r' = [r EXCEPT !.tls[t] = 0, !.refs[r.tls[t]] = @-1]
CacheOwnership == r.mode = "cache" =>
    \A h \in Handles :
        r.refs[h] = Ref(h,r.global) + Cardinality({t \in Threads : r.user[t] = h})
                                    + Cardinality({t \in Threads : r.tls[t] = h})

Init == ScanInit \/ GroupInit \/ CacheInit
Finished == (r.mode = "scan" /\ r.done) \/ (r.mode = "group" /\ r.result # "ask")
Next == Scan \/ Group \/ Cache \/ (Finished /\ UNCHANGED r)
Spec == Init /\ [][Next]_r /\ WF_r(Scan)
Termination == <>(r.mode # "scan" \/ r.done)
=============================================================================
