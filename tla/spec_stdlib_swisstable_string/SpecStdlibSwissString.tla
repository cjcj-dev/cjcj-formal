----------------------- MODULE SpecStdlibSwissString -----------------------
(***************************************************************************)
(* Abstract model of the 5ef09e7d SwissTable HashMap (hash_map.cj) and of  *)
(* the read plan of String.== (string.cj equalBytes / equalLongBlocks).    *)
(*                                                                         *)
(* Table abstraction: groups of W = 2 slots (code: 16), capacity 4 or 8.   *)
(* Slot content: E (CTRL_EMPTY), D (CTRL_DELETED) or a key.  Keys 1 and 2  *)
(* share the full 64-bit hash (exercises swapSlot); keys 1,2,3 share the   *)
(* home group; keys 4 and 5 start elsewhere, which makes the same-capacity *)
(* tombstone rehash reachable.  Lane arithmetic is proved in the Z3 file.  *)
(* modCount equality is abstracted by "stale": TRUE iff a structural       *)
(* change (modCount++) happened since the version was saved.               *)
(* Soundness    : InvStrSound, InvAbs, InvGrowth, InvIter, InvResult       *)
(* Completeness : InvStrComplete, InvLookup, InvEmptyExists                *)
(***************************************************************************)
EXTENDS Integers, FiniteSets
CONSTANTS Bug, StrMax
VARIABLES sn, G, tab, gl, abs, pend, it, ok
vars == <<sn, G, tab, gl, abs, pend, it, ok>>

W == 2
Keys == 1..5
E == 0
D == -1
HHome == <<0, 0, 0, 2, 1>>
HFull == <<7, 7, 9, 11, 13>>
MinS(S) == CHOOSE x \in S : \A y \in S : x <= y

ASSUME TriangularVisitsAll ==
  \A p \in {1, 2, 4, 8, 16, 32, 64} :
     {((i * (i + 1)) \div 2) % p : i \in 0..(p-1)} = 0..(p-1)

------------------------------------------------------------------ (* String *)
Rng(o, w) == o..(o + w - 1)
Lim2x8 == IF Bug = "StrGap" THEN 18 ELSE 17
Min8 == IF Bug = "StrOob" THEN 7 ELSE 8
Reads(n) ==
  IF n = 0 THEN {}
  ELSE IF n < Lim2x8 THEN
    IF n >= Min8 THEN {<<0, 8>>, <<n - 8, 8>>}
    ELSE IF n >= 4 THEN {<<0, 4>>, <<n - 4, 4>>}
    ELSE {<<0, 1>>, <<n \div 2, 1>>, <<n - 1, 1>>}
  ELSE IF n < 32 THEN {<<0, 8>>, <<8, 8>>, <<n - 16, 8>>, <<n - 8, 8>>}
  ELSE IF n <= 64 THEN {<<0, 32>>, <<n - 32, 32>>}
  ELSE LET full == (n \div 128) * 128
           nt == (n - full + 31) \div 32
       IN {<<32 * j, 32>> : j \in 0..((full \div 32) - 1)}
          \cup {<<IF full + 32 * j > n - 32 THEN n - 32 ELSE full + 32 * j, 32>> :
                 j \in 0..(nt - 1)}
Covered(n) == UNION {Rng(r[1], r[2]) : r \in Reads(n)}

------------------------------------------------------------------- (* Table *)
Cap(g) == g * W
Thr(g) == Cap(g) - (Cap(g) \div 4)
Grp(x) == (x * W)..(x * W + W - 1)
Home(k, g) == HHome[k] \div (4 \div g)
P(k, g, i) == (Home(k, g) + ((i * (i + 1)) \div 2)) % g
HasE(t, x) == \E s \in Grp(x) : t[s] = E
HasFree(t, x) == \E s \in Grp(x) : t[s] <= 0
Cnt(t) == Cardinality({s \in DOMAIN t : t[s] > 0})
NE(t) == Cardinality({s \in DOMAIN t : t[s] = E})
\* probe index at which a lookup stops (first group with an EMPTY)
EndI(k, g, t) == LET S == {i \in 0..(g-1) : HasE(t, P(k, g, i))}
                 IN IF S = {} THEN g - 1 ELSE MinS(S)
Find(k, g, t) ==
  LET S == {s \in UNION {Grp(P(k, g, i)) : i \in 0..EndI(k, g, t)} : t[s] = k}
  IN IF S = {} THEN -1 ELSE MinS(S)
SwapSlot(k, g, t) ==
  LET M(i) == {s \in Grp(P(k, g, i)) : t[s] > 0 /\ HFull[t[s]] = HFull[k]}
      I == {i \in 0..EndI(k, g, t) : M(i) # {}}
  IN IF I = {} THEN -1 ELSE MinS(M(MinS(I)))
FreshSlot(k, g, t) ==
  LET I == {i \in 0..(g-1) : HasFree(t, P(k, g, i))}
  IN MinS({s \in Grp(P(k, g, MinS(I))) : t[s] <= 0})
EmptyTab(g) == [s \in 0..(Cap(g) - 1) |-> E]
RECURSIVE RH(_, _, _, _)
RH(i, t, ng, nt) ==
  IF i \notin DOMAIN t THEN nt
  ELSE IF t[i] > 0 THEN RH(i + 1, t, ng, [nt EXCEPT ![FreshSlot(t[i], ng, nt)] = t[i]])
  ELSE RH(i + 1, t, ng, nt)
Rehash(t, ng) == [G |-> ng, tab |-> RH(0, t, ng, EmptyTab(ng)), gl |-> Thr(ng) - Cnt(t)]
InsFresh(r, k) ==
  LET s == FreshSlot(k, r.G, r.tab)
  IN [G |-> r.G, tab |-> [r.tab EXCEPT ![s] = k],
      gl |-> IF r.tab[s] = E THEN r.gl - 1 ELSE r.gl]
\* add() for an absent key
Insert(k, g, t, l, swap) ==
  LET e == EndI(k, g, t)
      I == {i \in 0..(e-1) : HasFree(t, P(k, g, i))}
      tomb == IF I = {} THEN -1 ELSE MinS({s \in Grp(P(k, g, MinS(I))) : t[s] <= 0})
      sw == IF swap THEN SwapSlot(k, g, t) ELSE -1
      ge == P(k, g, e)
      tgt == IF tomb # -1 THEN tomb ELSE MinS({s \in Grp(ge) : t[s] = E})
      nl == IF tomb # -1 THEN l ELSE l - 1
  IN IF Cnt(t) >= Thr(g) THEN InsFresh(Rehash(t, 2 * g), k)
     ELSE IF tomb = -1 /\ l <= 0 /\ Bug # "NoTombRehash"
          THEN InsFresh(Rehash(t, IF Cnt(t) > Thr(g) - (Cap(g) \div 8) THEN 2 * g ELSE g), k)
     ELSE [G |-> g, gl |-> nl,
           tab |-> IF sw = -1 THEN [t EXCEPT ![tgt] = k]
                   ELSE IF Bug = "SwapLost" THEN [t EXCEPT ![sw] = k]
                   ELSE [t EXCEPT ![tgt] = t[sw], ![sw] = k]]
Erase(s, g, t, l) ==
  IF HasE(t, s \div W) \/ Bug = "EraseEmpty"
  THEN [G |-> g, tab |-> [t EXCEPT ![s] = E], gl |-> IF Bug = "NoRefund" THEN l ELSE l + 1]
  ELSE [G |-> g, tab |-> [t EXCEPT ![s] = D], gl |-> l]
\* the lookup half of add(); the buggy variant stops at the first tombstone
FindForAdd(k) ==
  LET f == Find(k, G, tab)
      T == {i \in 0..EndI(k, G, tab) : \E s \in Grp(P(k, G, i)) : tab[s] = D}
  IN IF Bug = "TombFirst" /\ T # {} /\ f # -1 /\ (f \div W) # P(k, G, MinS(T)) THEN -1 ELSE f

NoP == [kind |-> "none", key |-> 0, slot |-> -1, stale |-> FALSE, was |-> FALSE]
NoI == [on |-> FALSE, off |-> 0, seen |-> {}, stale |-> FALSE, last |-> -1]
StaleI == [NoI EXCEPT !.on = TRUE, !.stale = TRUE]

Set(r) == G' = r.G /\ tab' = r.tab /\ gl' = r.gl
\* Every structural mutation; each one performs modCount++.
Mutate ==
  /\ \/ \E k \in Keys \ abs : Set(Insert(k, G, tab, gl, TRUE)) /\ abs' = abs \cup {k}
     \/ \E k \in abs : Find(k, G, tab) # -1 /\ Set(Erase(Find(k, G, tab), G, tab, gl)) /\ abs' = abs \ {k}
     \/ /\ IF Cnt(tab) > 0 THEN Set([G |-> G, tab |-> EmptyTab(G), gl |-> Thr(G)])
                           ELSE UNCHANGED <<G, tab, gl>>
        /\ abs' = {}
     \/ G = 2 /\ Set(Rehash(tab, 4)) /\ abs' = abs            \* reserve()
  /\ UNCHANGED <<sn, ok>>

Init == /\ sn = 0 /\ G = 2 /\ tab = EmptyTab(2) /\ gl = Thr(2) /\ abs = {}
        /\ pend = NoP /\ it = NoI /\ ok = TRUE
Live == sn = StrMax
Idle == Live /\ pend = NoP /\ it = NoI

StrStep == sn < StrMax /\ sn' = sn + 1 /\ UNCHANGED <<G, tab, gl, abs, pend, it, ok>>

Begin == /\ Idle
         /\ \E kd \in {"get", "add", "remove"}, k \in Keys :
              pend' = [kind |-> kd, key |-> k, stale |-> FALSE, was |-> k \in abs,
                       slot |-> IF kd = "add" THEN FindForAdd(k) ELSE Find(k, G, tab)]
         /\ UNCHANGED <<sn, G, tab, gl, abs, it, ok>>
\* user-defined K.== mutates the same map while the operation is in flight
Reenter == /\ pend # NoP /\ ~pend.stale /\ Mutate
           /\ pend' = [pend EXCEPT !.stale = TRUE] /\ it' = it
Finish ==
  /\ pend # NoP /\ pend' = NoP /\ it' = it /\ sn' = sn
  /\ LET k == pend.key
         re == pend.stale /\ Bug # "NoModCheck"          \* *Reentrant() restart
         f == IF re THEN Find(k, G, tab) ELSE pend.slot
     IN \/ /\ pend.kind = "get"
           \* a match found before the mutation returns the snapshot value
           /\ LET res == pend.slot # -1 \/ f # -1
              IN ok' = (ok /\ (res = pend.was \/ res = (k \in abs)))
           /\ UNCHANGED <<G, tab, gl, abs>>
        \/ /\ pend.kind = "remove"
           /\ ok' = (ok /\ ((f # -1) = (k \in abs)))
           /\ abs' = abs \ {k}
           /\ IF f # -1 /\ f \in DOMAIN tab THEN Set(Erase(f, G, tab, gl)) ELSE UNCHANGED <<G, tab, gl>>
        \/ /\ pend.kind = "add"
           /\ ok' = (ok /\ ((f # -1) = (k \in abs)))
           /\ abs' = abs \cup {k}
           /\ IF f # -1 THEN UNCHANGED <<G, tab, gl>> ELSE Set(Insert(k, G, tab, gl, ~pend.stale))
Direct == Idle /\ Mutate /\ UNCHANGED <<pend, it>>

ItStart == Idle /\ it' = [NoI EXCEPT !.on = TRUE] /\ UNCHANGED <<sn, G, tab, gl, abs, pend, ok>>
ItNext ==
  /\ it.on /\ UNCHANGED <<sn, G, tab, gl, abs, pend>>
  /\ IF it.stale THEN it' = NoI /\ ok' = ok              \* throws CME
     ELSE LET S == {s \in DOMAIN tab : s >= it.off /\ tab[s] > 0}
          IN IF S = {} THEN it' = NoI /\ ok' = (ok /\ it.seen = abs)
             ELSE it' = [it EXCEPT !.off = MinS(S) + 1, !.last = MinS(S),
                                   !.seen = @ \cup {tab[MinS(S)]}] /\ ok' = ok
ItRemove == /\ it.on /\ ~it.stale /\ it.last # -1 /\ tab[it.last] > 0
            /\ Set(Erase(it.last, G, tab, gl))
            /\ abs' = abs \ {tab[it.last]}
            /\ it' = [it EXCEPT !.last = -1, !.seen = @ \ {tab[it.last]}]
            /\ UNCHANGED <<sn, pend, ok>>
ItInterfere == /\ it.on /\ ~it.stale /\ Mutate /\ pend' = pend
               /\ it' = IF Bug = "NoCME" THEN it ELSE StaleI

Next == StrStep \/ Begin \/ Reenter \/ Finish \/ Direct
        \/ ItStart \/ ItNext \/ ItRemove \/ ItInterfere
Spec == Init /\ [][Next]_vars

-------------------------------------------------------------- (* Properties *)
InvStrSound == Covered(sn) \subseteq 0..(sn - 1)
InvStrComplete == 0..(sn - 1) \subseteq Covered(sn)
InvAbs == /\ {tab[s] : s \in {x \in DOMAIN tab : tab[x] > 0}} = abs
          /\ Cnt(tab) = Cardinality(abs)
InvLookup == \A k \in Keys : (Find(k, G, tab) # -1) <=> (k \in abs)
InvGrowth == gl = Thr(G) - (Cap(G) - NE(tab)) /\ gl >= 0 /\ Cnt(tab) <= Thr(G)
InvEmptyExists == 4 * NE(tab) >= Cap(G) /\ NE(tab) >= 1
InvIter == (it.on /\ ~it.stale) =>
             it.seen = {tab[s] : s \in {x \in DOMAIN tab : x < it.off /\ tab[x] > 0}}
InvResult == ok
=============================================================================
