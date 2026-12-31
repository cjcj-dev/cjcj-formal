------------------------- MODULE ZgcPageAllocator -------------------------
(***************************************************************************)
(* cjcj-runtime ZGC page allocator / virtual-memory mapper.                *)
(* Source: packages/rt_zgc_cycle/src/z_page_allocator.cj                   *)
(* Unit = one granule.  An extent is <<start, size>>.                      *)
(*                                                                         *)
(* [0,VIRT) is partitioned into used pages, pages whose commit is in       *)
(* flight (lock dropped after USED += size), cached committed extents,     *)
(* decommitted VMEM extents, and the never-used tail [top,VIRT).           *)
(*                                                                         *)
(* Abstractions (all enlarge the behaviour set):                           *)
(*  - any large-enough extent may be chosen (the code uses size bins);     *)
(*  - zUncommitLocked is one Uncommit step per extent, of any amount, so   *)
(*    a reserve that uncommits part of the cache and then fails is a       *)
(*    prefix of Uncommit steps with no Reserve step;                       *)
(*  - commit and descriptor allocation may fail at any time.               *)
(* Free-list link and bin integrity is checked by the Python BFS.          *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets
CONSTANTS VIRT, MAX, SIZES, BUG
VARIABLES used, pend, cache, vmem, top, cap, usedB, cachedB
vars == <<used, pend, cache, vmem, top, cap, usedB, cachedB>>

Cells(S) == UNION {e[1]..(e[1] + e[2] - 1) : e \in S}

\* zExtentInsert: merge with the left and right neighbours of the same map.
Insert(S, s, n) ==
  IF BUG = "nocoalesce" THEN S \cup {<<s, n>>}
  ELSE LET L == {e \in S : e[1] + e[2] = s}
           R == {e \in S : e[1] = s + n}
           ns == IF L = {} THEN s ELSE (CHOOSE e \in L : TRUE)[1]
           ne == IF R = {} THEN s + n
                 ELSE LET r == CHOOSE e \in R : TRUE IN r[1] + r[2]
       IN (S \ (L \cup R)) \cup {<<ns, ne - ns>>}

\* zExtentRemove: take the front of e, re-insert the tail.
Take(S, e, n) ==
  IF e[2] = n THEN S \ {e}
  ELSE LET ts == IF BUG = "overlap" THEN e[1] + n - 1 ELSE e[1] + n
       IN Insert(S \ {e}, ts, e[2] - n)

Init == /\ used = {} /\ pend = {} /\ cache = {} /\ vmem = {}
        /\ top = 0 /\ cap = 0 /\ usedB = 0 /\ cachedB = 0

\* zAllocatePage, cache hit (memory already committed).
AllocCache(n) == \E e \in {x \in cache : x[2] >= n} :
  /\ cache' = Take(cache, e, n)
  /\ cachedB' = cachedB - n
  /\ used' = used \cup {<<e[1], n>>}
  /\ usedB' = usedB + n
  /\ UNCHANGED <<pend, vmem, top, cap>>

\* zAllocatePage, cache hit but no descriptor: range goes back to the cache.
CacheNoDesc(n) == \E e \in {x \in cache : x[2] >= n} :
  /\ cache' = Insert(Take(cache, e, n), e[1], n)
  /\ UNCHANGED <<used, pend, vmem, top, cap, usedB, cachedB>>

CapOK(n) == BUG = "nocap" \/ cap + n <= MAX
Miss(n)  == \A e \in cache : e[2] < n

\* zReserveNewLocked, then USED += size and the lock is dropped.
ReserveVmem(n) ==
  /\ Miss(n) /\ CapOK(n)
  /\ \E e \in {x \in vmem : x[2] >= n} :
       /\ vmem' = Take(vmem, e, n)
       /\ pend' = pend \cup {<<e[1], n>>}
  /\ cap' = cap + n
  /\ usedB' = usedB + n
  /\ UNCHANGED <<used, cache, top, cachedB>>

ReserveBump(n) ==
  /\ Miss(n) /\ CapOK(n)
  /\ \A e \in vmem : e[2] < n
  /\ n <= VIRT - top
  /\ pend' = pend \cup {<<top, n>>}
  /\ top' = top + n
  /\ cap' = cap + n
  /\ usedB' = usedB + n
  /\ UNCHANGED <<used, cache, vmem, cachedB>>

\* No descriptor after a fresh reserve: CAPACITY undone, range -> VMEM.
ReserveNoDesc(n) ==
  /\ Miss(n) /\ CapOK(n)
  /\ \A e \in vmem : e[2] < n
  /\ n <= VIRT - top
  /\ top' = top + n
  /\ vmem' = Insert(vmem, top, n)
  /\ UNCHANGED <<used, pend, cache, cap, usedB, cachedB>>

CommitOk == \E p \in pend :
  /\ pend' = pend \ {p} /\ used' = used \cup {p}
  /\ UNCHANGED <<cache, vmem, top, cap, usedB, cachedB>>

\* vmemCommitReserved failed: the OOM rollback.
CommitFail == \E p \in pend :
  /\ pend' = pend \ {p}
  /\ vmem' = IF BUG = "leakrange" THEN vmem ELSE Insert(vmem, p[1], p[2])
  /\ usedB' = usedB - p[2]
  /\ cap' = IF BUG = "leakcap" THEN cap ELSE cap - p[2]
  /\ UNCHANGED <<used, cache, top, cachedB>>

\* zFreePage
Free == \E p \in used :
  /\ used' = used \ {p}
  /\ cache' = Insert(cache, p[1], p[2])
  /\ usedB' = usedB - p[2] /\ cachedB' = cachedB + p[2]
  /\ UNCHANGED <<pend, vmem, top, cap>>

\* One iteration of zUncommitLocked: takes k granules from the extent's end.
Uncommit == \E e \in cache : \E k \in 1..e[2] :
  /\ cache' = IF k = e[2] THEN cache \ {e}
              ELSE (cache \ {e}) \cup {<<e[1], e[2] - k>>}
  /\ vmem' = Insert(vmem, e[1] + e[2] - k, k)
  /\ cachedB' = cachedB - k /\ cap' = cap - k
  /\ UNCHANGED <<used, pend, top, usedB>>

Next == \/ \E n \in SIZES : \/ AllocCache(n) \/ CacheNoDesc(n)
                            \/ ReserveVmem(n) \/ ReserveBump(n)
                            \/ ReserveNoDesc(n)
        \/ CommitOk \/ CommitFail \/ Free \/ Uncommit
Spec == Init /\ [][Next]_vars

---------------------------------------------------------------------------
Tagged == {<<1, e>> : e \in used} \cup {<<2, e>> : e \in pend}
          \cup {<<3, e>> : e \in cache} \cup {<<4, e>> : e \in vmem}
Disjoint(a, b) == a[1] + a[2] <= b[1] \/ b[1] + b[2] <= a[1]

NoOverlap == \A x, y \in Tagged : x # y => Disjoint(x[2], y[2])
\* Nothing is lost: everything below top is owned by exactly one set.
VirtualConserved ==
  Cells(used \cup pend \cup cache \cup vmem) = 0..(top - 1)
CapacityBound == cap <= MAX /\ top <= VIRT
Accounting == /\ usedB + cachedB = cap
              /\ usedB = Cardinality(Cells(used \cup pend))
              /\ cachedB = Cardinality(Cells(cache))
Coalesced == \A S \in {cache, vmem} : \A a, b \in S : a[1] + a[2] # b[1]
NoEmptyExtent == \A x \in Tagged : x[2][2] > 0
=============================================================================
