------------------------- MODULE ZgcPageAllocator -------------------------
(* rt_zgc_cycle page allocator, page cache and page-table publication.     *)
(*                                                                         *)
(* One ZH_ALLOC_LOCK section is one step. The unlocked windows stay apart: *)
(*   zAllocatePage  take | commit syscall | write descriptor | insert each *)
(*   zFreePage      remove each granule | zDescFree + cache insert         *)
(* Extents are maximal runs of equal granule state, because zExtentInsert  *)
(* always coalesces. "free" is the VMEM list plus the unused virtual top.  *)
(* The observer is either a barrier (zPageOf on a reachable object, so the *)
(* driver cannot select that page) or a page walk (zPageStartingAt).       *)
(*                                                                         *)
(* [FIND] WalkerExcluded = FALSE is what HEAD e319d3de does in             *)
(* z_mcc_runtime.cj zMccDumpCJHeapData: it walks the table with no lock    *)
(* and no pause while zFreePage runs concurrently with mutators. Shortest  *)
(* trace: allocate a page, FreeBegin, WalkLoad, FreeRemove, WalkCheck,     *)
(* FreeCache; the walker now reads a freed descriptor. The pool stays      *)
(* mapped until heap teardown, so this is a stale record, not a fault.     *)
EXTENDS Integers, FiniteSets

CONSTANTS
  NumGranules,
  NumDescs,
  MaxCap,
  LockedTake,       \* cache lookup and removal share one lock section
  UnmapFirst,       \* page-table remove precedes the cache insert
  LiveGuard,        \* a page with a reachable object is never freed
  Rollback,         \* commit failure returns the range to the VMEM list
  WalkerExcluded    \* page walks and zFreePage never overlap

VARIABLES
  gran, table, dst, dstart, dsize, used, cached, cap,  \* shared heap state
  apc, ast, asz, ad, ak,                               \* two allocators
  fpc, fd, fs, fz, fk,                                 \* the freeing driver
  opc, og, od, oref                                    \* the observer

heapVars == <<gran, table, dst, dstart, dsize, used, cached, cap>>
allocVars == <<apc, ast, asz, ad, ak>>
freeVars == <<fpc, fd, fs, fz, fk>>
obsVars == <<opc, og, od, oref>>
vars == <<heapVars, allocVars, freeVars, obsVars>>

Granules == 0..(NumGranules - 1)
Descs == 1..NumDescs
Procs == 1..2
Range(a, z) == a..(a + z - 1)
InState(x) == {g \in Granules : gran[g] = x}
FreeDescs == {d \in Descs : dst[d] = "free"}
NextDesc == CHOOSE d \in FreeDescs : \A e \in FreeDescs : d <= e
Fits(z, pool) == {a \in Granules : Range(a, z) \subseteq pool}
Max(a, b) == IF a > b THEN a ELSE b

Init ==
  /\ gran = [g \in Granules |-> "free"]
  /\ table = [g \in Granules |-> 0]
  /\ dst = [d \in Descs |-> "free"]
  /\ dstart = [d \in Descs |-> NumGranules]
  /\ dsize = [d \in Descs |-> 0]
  /\ used = 0 /\ cached = 0 /\ cap = 0
  /\ apc = [p \in Procs |-> "idle"]
  /\ ast = [p \in Procs |-> 0]
  /\ asz = [p \in Procs |-> 0]
  /\ ad = [p \in Procs |-> 0]
  /\ ak = [p \in Procs |-> 0]
  /\ fpc = "idle" /\ fd = 0 /\ fs = 0 /\ fz = 0 /\ fk = 0
  /\ opc = "idle" /\ og = 0 /\ od = 0 /\ oref = 0

(* zExtentRemove + zDescAlloc + ZH_USED, inside the lock. *)
Reserve(p, a, z, harvested, pc) ==
  /\ FreeDescs # {}
  /\ gran' = [g \in Granules |-> IF g \in Range(a, z) THEN "used"
                                 ELSE IF g \in harvested THEN "free" ELSE gran[g]]
  /\ dst' = [dst EXCEPT ![NextDesc] = "resv"]
  /\ dstart' = [dstart EXCEPT ![NextDesc] = a]
  /\ dsize' = [dsize EXCEPT ![NextDesc] = z]
  /\ used' = used + z
  /\ apc' = [apc EXCEPT ![p] = pc]
  /\ ast' = [ast EXCEPT ![p] = a]
  /\ asz' = [asz EXCEPT ![p] = z]
  /\ ad' = [ad EXCEPT ![p] = NextDesc]
  /\ UNCHANGED <<table, ak, freeVars, obsVars>>

GoIdle(p) ==
  /\ apc' = [apc EXCEPT ![p] = "idle"]
  /\ ast' = [ast EXCEPT ![p] = 0]
  /\ asz' = [asz EXCEPT ![p] = 0]
  /\ ad' = [ad EXCEPT ![p] = 0]
  /\ ak' = [ak EXCEPT ![p] = 0]

AllocTake(p) ==
  /\ apc[p] = "idle" /\ FreeDescs # {}
  /\ \E z \in 1..2 : \E a \in Fits(z, InState("cached")) :
       IF LockedTake
       THEN /\ Reserve(p, a, z, {}, "init")
            /\ cached' = cached - z
            /\ UNCHANGED cap
       ELSE /\ apc' = [apc EXCEPT ![p] = "peek"]
            /\ ast' = [ast EXCEPT ![p] = a]
            /\ asz' = [asz EXCEPT ![p] = z]
            /\ UNCHANGED <<heapVars, ad, ak, freeVars, obsVars>>

(* Only reachable without the lock: the extent may already be gone. *)
AllocGrab(p) ==
  /\ apc[p] = "peek"
  /\ Reserve(p, ast[p], asz[p], {}, "init")
  /\ cached' = cached - asz[p]
  /\ UNCHANGED cap

(* zReserveNewLocked: uncommit cached memory when capacity would overflow. *)
AllocReserve(p) ==
  /\ apc[p] = "idle"
  /\ \E z \in 1..2 :
       /\ Fits(z, InState("cached")) = {}
       /\ LET need == Max(0, cap + z - MaxCap) IN
          \E h \in {u \in SUBSET InState("cached") : Cardinality(u) = need} :
          \E a \in Fits(z, InState("free") \cup h) :
            /\ Reserve(p, a, z, h, "commit")
            /\ cached' = cached - need
            /\ cap' = cap - need + z

CommitOk(p) ==
  /\ apc[p] = "commit"
  /\ apc' = [apc EXCEPT ![p] = "init"]
  /\ UNCHANGED <<heapVars, ast, asz, ad, ak, freeVars, obsVars>>

CommitFail(p) ==
  /\ apc[p] = "commit"
  /\ gran' = IF Rollback
             THEN [g \in Granules |-> IF g \in Range(ast[p], asz[p]) THEN "free" ELSE gran[g]]
             ELSE gran
  /\ used' = used - asz[p]
  /\ cap' = cap - asz[p]
  /\ dst' = [dst EXCEPT ![ad[p]] = "free"]
  /\ dstart' = [dstart EXCEPT ![ad[p]] = NumGranules]
  /\ dsize' = [dsize EXCEPT ![ad[p]] = 0]
  /\ GoIdle(p)
  /\ UNCHANGED <<table, cached, freeVars, obsVars>>

AllocInit(p) ==
  /\ apc[p] = "init"
  /\ dst' = [dst EXCEPT ![ad[p]] = "page"]
  /\ apc' = [apc EXCEPT ![p] = "insert"]
  /\ UNCHANGED <<gran, table, dstart, dsize, used, cached, cap, ast, asz, ad, ak,
                 freeVars, obsVars>>

(* ZGranuleMap.releasePutRange stores one slot at a time. *)
AllocInsert(p) ==
  /\ apc[p] = "insert"
  /\ table' = [table EXCEPT ![ast[p] + ak[p]] = ad[p]]
  /\ IF ak[p] + 1 = asz[p]
     THEN GoIdle(p)
     ELSE /\ ak' = [ak EXCEPT ![p] = ak[p] + 1]
          /\ UNCHANGED <<apc, ast, asz, ad>>
  /\ UNCHANGED <<gran, dst, dstart, dsize, used, cached, cap, freeVars, obsVars>>

Mapped(d) ==
  /\ dst[d] = "page"
  /\ \A g \in Range(dstart[d], dsize[d]) : table[g] = d

FreeBegin ==
  /\ fpc = "idle"
  /\ \E d \in Descs :
       /\ Mapped(d)
       /\ LiveGuard => oref # d
       /\ WalkerExcluded => opc \notin {"check", "read"}
       /\ fpc' = IF UnmapFirst THEN "remove" ELSE "cache"
       /\ fd' = d /\ fs' = dstart[d] /\ fz' = dsize[d]
  /\ UNCHANGED <<heapVars, allocVars, fk, obsVars>>

FreeRemove ==
  /\ fpc = "remove"
  /\ table' = [table EXCEPT ![fs + fk] = 0]
  /\ IF fk + 1 < fz
     THEN fk' = fk + 1 /\ UNCHANGED <<fpc, fd, fs, fz>>
     ELSE IF UnmapFirst
     THEN fpc' = "cache" /\ fk' = 0 /\ UNCHANGED <<fd, fs, fz>>
     ELSE fpc' = "idle" /\ fd' = 0 /\ fs' = 0 /\ fz' = 0 /\ fk' = 0
  /\ UNCHANGED <<gran, dst, dstart, dsize, used, cached, cap, allocVars, obsVars>>

FreeCache ==
  /\ fpc = "cache"
  /\ gran' = [g \in Granules |-> IF g \in Range(fs, fz) THEN "cached" ELSE gran[g]]
  /\ used' = used - fz
  /\ cached' = cached + fz
  /\ dst' = [dst EXCEPT ![fd] = "free"]
  /\ dstart' = [dstart EXCEPT ![fd] = NumGranules]
  /\ dsize' = [dsize EXCEPT ![fd] = 0]
  /\ IF UnmapFirst
     THEN fpc' = "idle" /\ fd' = 0 /\ fs' = 0 /\ fz' = 0 /\ fk' = 0
     ELSE fpc' = "remove" /\ UNCHANGED <<fd, fs, fz, fk>>
  /\ UNCHANGED <<table, cap, allocVars, obsVars>>

TrimCache ==
  /\ \E g \in InState("cached") : gran' = [gran EXCEPT ![g] = "free"]
  /\ cached' = cached - 1
  /\ cap' = cap - 1
  /\ UNCHANGED <<table, dst, dstart, dsize, used, allocVars, freeVars, obsVars>>

(* A barrier holds a reference into a page that is not being freed. *)
ReadPick ==
  /\ opc = "idle"
  /\ \E d \in Descs :
       /\ Mapped(d) /\ fd # d
       /\ \E g \in Range(dstart[d], dsize[d]) : og' = g
       /\ oref' = d
  /\ opc' = "load"
  /\ UNCHANGED <<heapVars, allocVars, freeVars, od>>

ReadLoad ==
  /\ opc = "load"
  /\ od' = table[og]
  /\ opc' = "deref"
  /\ UNCHANGED <<heapVars, allocVars, freeVars, og, oref>>

ReadDeref ==
  /\ opc = "deref"
  /\ opc' = "idle" /\ og' = 0 /\ od' = 0 /\ oref' = 0
  /\ UNCHANGED <<heapVars, allocVars, freeVars>>

WalkLoad ==
  /\ opc = "idle"
  /\ WalkerExcluded => fpc = "idle"
  /\ \E g \in Granules : table[g] # 0 /\ og' = g /\ od' = table[g]
  /\ opc' = "check"
  /\ UNCHANGED <<heapVars, allocVars, freeVars, oref>>

(* zPageStartingAt compares ZP_START after loading the slot. *)
WalkCheck ==
  /\ opc = "check"
  /\ IF dstart[od] = og
     THEN opc' = "read" /\ UNCHANGED <<og, od, oref>>
     ELSE opc' = "idle" /\ og' = 0 /\ od' = 0 /\ oref' = 0
  /\ UNCHANGED <<heapVars, allocVars, freeVars>>

WalkRead ==
  /\ opc = "read"
  /\ opc' = "idle" /\ og' = 0 /\ od' = 0 /\ oref' = 0
  /\ UNCHANGED <<heapVars, allocVars, freeVars>>

Next ==
  \/ \E p \in 1..2 :
       \/ AllocTake(p) \/ AllocGrab(p) \/ AllocReserve(p) \/ CommitOk(p)
       \/ CommitFail(p) \/ AllocInit(p) \/ AllocInsert(p)
  \/ FreeBegin \/ FreeRemove \/ FreeCache \/ TrimCache
  \/ ReadPick \/ ReadLoad \/ ReadDeref
  \/ WalkLoad \/ WalkCheck \/ WalkRead

Spec == Init /\ [][Next]_vars

---------------------------------------------------------------------------
LiveDescs == {d \in Descs : dst[d] # "free"}
DescRange(d) == Range(dstart[d], dsize[d])

TypeOK ==
  /\ gran \in [Granules -> {"free", "cached", "used"}]
  /\ table \in [Granules -> 0..NumDescs]

NoOverlap ==
  \A d, e \in LiveDescs : d # e => DescRange(d) \cap DescRange(e) = {}

NoFreeWhileReferenced ==
  /\ \A g \in Granules : table[g] # 0 =>
       dst[table[g]] = "page" /\ g \in DescRange(table[g])
  /\ opc = "deref" => od = oref /\ dst[od] = "page"

GranuleConservation ==
  /\ used = Cardinality(InState("used"))
  /\ cached = Cardinality(InState("cached"))
  /\ cap = used + cached /\ cap <= MaxCap
  /\ used + cached + Cardinality(InState("free")) = NumGranules
  /\ UNION {DescRange(d) : d \in LiveDescs} = InState("used")

NoStaleDescriptorRead ==
  opc = "read" => dst[od] = "page" /\ dstart[od] = og
===========================================================================
