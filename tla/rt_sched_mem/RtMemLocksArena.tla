-------------------------- MODULE RtMemLocksArena --------------------------
(***************************************************************************)
(* cjcj-runtime packages/rt_mem/src/locks.cj + mmap_arena.cj               *)
(*                                                                         *)
(* mode (chosen in Init, a union rather than a product):                   *)
(*   "slab"   FutexMutex guarding mmapSlabAlloc / mmapSlabFree, including  *)
(*            page commit, full-page unlinking and release of free pages   *)
(*   "ticket" TicketLock acquire / tryLock / release, tickets mod TicketMod*)
(*   "spin"   SpinLock TTAS acquire / release                              *)
(*   "bump"   MmapBumpArena lock-free CAS cursor                           *)
(*                                                                         *)
(* locks.cj has NO reader/writer lock at this revision: all three locks    *)
(* are exclusive.  Every holder is therefore a writer, and the             *)
(* writer/writer and reader/writer exclusion requirements both reduce to   *)
(* MutualExclusion.  No reader-count protocol is invented here.            *)
(*                                                                         *)
(* Each atomic access is one action.  Slab metadata is only touched while  *)
(* the mutex is held, so one critical section body is one action.  The     *)
(* spin budget of futexMutexLock is abstracted to a nondeterministic exit. *)
(* The free list is modelled by content; freeCount is its length.          *)
(***************************************************************************)
EXTENDS Integers, Sequences, FiniteSets

CONSTANTS Threads, Modes, NPages, SlotsPerPage, TicketMod, BumpCap, Bug

VARIABLES
    mode, pc,
    word,                         \* FutexMutex.state / SpinLock.state
    loc,                          \* loaded value: c, myTicket, cur
    tkNext, tkServ,               \* packedTickets low / high halves
    mapped, free, listed, mappedPages, \* pages, free lists, nonFullPages
    held,                         \* live slot per thread (<0: stale pointer)
    cursor, units, arg            \* bump cursor, ghost owners, pending range

slab  == <<mapped, free, listed, mappedPages, held>>
tick  == <<tkNext, tkServ>>
bump  == <<cursor, units, arg>>
vars  == <<mode, pc, word, loc, tick, slab, bump>>

Pages == 1..NPages
PageOf(s) == ((s - 1) \div SlotsPerPage) + 1   \* alignDown(slot, page size)
Range(s) == {s[i] : i \in 1..Len(s)}
Without(s, x) == SelectSeq(s, LAMBDA y : y # x)
Go(t, p) == pc' = [pc EXCEPT ![t] = p]
SetLoc(t, v) == loc' = [loc EXCEPT ![t] = v]

Init ==
    /\ mode \in Modes
    /\ pc = [t \in Threads |-> "idle"]
    /\ word = 0
    /\ loc = [t \in Threads |-> 0]
    /\ tkNext = 0 /\ tkServ = 0
    /\ mapped = {} /\ free = [p \in Pages |-> <<>>]
    /\ listed = <<>> /\ mappedPages = 0
    /\ held = [t \in Threads |-> 0]
    /\ cursor = 0 /\ units = [u \in 0..(BumpCap - 1) |-> 0]
    /\ arg = [t \in Threads |-> <<0, 0>>]

---------------------------------------------------------------------------
\* FutexMutex: 0 = UNLOCKED, 1 = LOCKED, 2 = CONTENDED

FutexFast(t) ==                                \* CAS(0 -> 1)
    /\ mode = "slab" /\ pc[t] = "idle"
    /\ IF word = 0
       THEN IF Bug = "LockNotAtomic"
            THEN Go(t, "store1") /\ UNCHANGED <<word, loc>>
            ELSE word' = 1 /\ Go(t, "cs") /\ UNCHANGED loc
       ELSE SetLoc(t, word) /\ Go(t, IF word = 1 THEN "spin" ELSE "wait")
                            /\ UNCHANGED word
    /\ UNCHANGED <<mode, tick, slab, bump>>

FutexStoreOne(t) ==                            \* negative control only
    /\ pc[t] = "store1" /\ word' = 1 /\ Go(t, "cs")
    /\ UNCHANGED <<mode, loc, tick, slab, bump>>

FutexTry(t) ==                                 \* futexMutexTryLock load
    /\ mode = "slab" /\ pc[t] = "idle" /\ word = 0
    /\ Go(t, "tryCas")
    /\ UNCHANGED <<mode, word, loc, tick, slab, bump>>

FutexTryCas(t) ==
    /\ pc[t] = "tryCas"
    /\ IF word = 0 THEN word' = 1 /\ Go(t, "cs")
                   ELSE Go(t, "idle") /\ UNCHANGED word
    /\ UNCHANGED <<mode, loc, tick, slab, bump>>

FutexSpin(t) ==                                \* relaxed probe
    /\ pc[t] = "spin"
    /\ IF word = 0 THEN Go(t, "spinCas") /\ UNCHANGED loc
       ELSE IF word = 1 THEN UNCHANGED <<pc, loc>>
       ELSE Go(t, "wait") /\ SetLoc(t, 2)      \* c = 2 skips the exchange
    /\ UNCHANGED <<mode, word, tick, slab, bump>>

FutexSpinCas(t) ==
    /\ pc[t] = "spinCas"
    /\ IF word = 0 THEN word' = 1 /\ Go(t, "cs") /\ SetLoc(t, 0)
       ELSE /\ SetLoc(t, word) /\ UNCHANGED word
            /\ Go(t, IF word = 1 THEN "spin" ELSE "wait")
    /\ UNCHANGED <<mode, tick, slab, bump>>

FutexSpinExit(t) ==                            \* budget exhausted, c = 1
    /\ pc[t] = "spin" /\ Go(t, "xchg")
    /\ UNCHANGED <<mode, word, loc, tick, slab, bump>>

FutexXchg(t) ==                                \* c = xchg(CONTENDED)
    /\ pc[t] = "xchg"
    /\ word' = IF Bug = "WokenCasOne" /\ word = 0 THEN 1 ELSE 2
    /\ IF word = 0 THEN Go(t, "cs") /\ SetLoc(t, 0)
                   ELSE Go(t, "wait") /\ SetLoc(t, 2)
    /\ UNCHANGED <<mode, tick, slab, bump>>

FutexWait(t) ==                                \* kernel compare-and-sleep
    /\ pc[t] = "wait"
    /\ Go(t, IF word = 2 THEN "sleep" ELSE "xchg")
    /\ UNCHANGED <<mode, word, loc, tick, slab, bump>>

FutexUnlock(t) ==                              \* prev = xchg(UNLOCKED)
    /\ pc[t] = "rel" /\ word' = 0
    /\ Go(t, IF word = 2 /\ Bug # "UnlockNoWake" THEN "wake" ELSE "idle")
    /\ SetLoc(t, 0)
    /\ UNCHANGED <<mode, tick, slab, bump>>

FutexWake(t) ==                                \* osAddrWakeOne32
    /\ pc[t] = "wake"
    /\ LET S == {s \in Threads : pc[s] = "sleep"} IN
       IF S = {} THEN Go(t, "idle")
       ELSE \E s \in S : pc' = [pc EXCEPT ![t] = "idle", ![s] = "xchg"]
    /\ UNCHANGED <<mode, word, loc, tick, slab, bump>>

---------------------------------------------------------------------------
\* Slab critical section

SlabSnapshot(t) ==                             \* negative control only
    /\ Bug = "WholeStructWrite" /\ pc[t] = "cs"
    /\ SetLoc(t, word) /\ Go(t, "csw")
    /\ UNCHANGED <<mode, word, tick, slab, bump>>

InBody(t) == pc[t] = (IF Bug = "WholeStructWrite" THEN "csw" ELSE "cs")
BodyDone(t) ==
    /\ Go(t, "rel")
    /\ word' = IF Bug = "WholeStructWrite" THEN loc[t] ELSE word
    /\ UNCHANGED <<mode, loc, tick, bump>>

SlabAlloc(t) ==
    /\ InBody(t) /\ held[t] = 0
    /\ LET fresh == Len(listed) = 0
           avail == Pages \ mapped
           p     == IF ~fresh THEN Head(listed)
                    ELSE IF avail = {} THEN 0
                    ELSE CHOOSE x \in avail : \A y \in avail : x <= y
           fl    == IF p = 0 THEN <<>>
                    ELSE IF fresh
                    THEN [i \in 1..SlotsPerPage |-> (p - 1) * SlotsPerPage + i]
                    ELSE free[p]
           base  == IF fresh THEN <<p>> ELSE listed
       IN IF Len(fl) = 0 THEN UNCHANGED slab   \* vmemCommitAnon failed
          ELSE /\ held' = [held EXCEPT ![t] = Head(fl)]
               /\ free' = [free EXCEPT ![p] = Tail(fl)]
               /\ mapped' = mapped \cup {p}
               /\ mappedPages' = mappedPages + (IF fresh THEN 1 ELSE 0)
               /\ listed' = IF Len(fl) = 1 THEN Without(base, p) ELSE base
    /\ BodyDone(t)

SlabFree(t) ==
    /\ InBody(t) /\ held[t] # 0
    /\ LET s    == IF held[t] < 0 THEN -held[t] ELSE held[t]
           p    == PageOf(s)
           fl   == <<s>> \o free[p]
           base == IF Len(free[p]) = 0 THEN <<p>> \o listed ELSE listed
           last == Len(fl) = SlotsPerPage
       IN /\ held' = [held EXCEPT ![t] =
                        IF Bug = "CallerDoubleFree" /\ held[t] > 0 THEN -s ELSE 0]
          /\ free' = [free EXCEPT ![p] = IF last THEN <<>> ELSE fl]
          /\ listed' = IF last /\ Bug # "SkipUnlink" THEN Without(base, p) ELSE base
          /\ mapped' = IF last THEN mapped \ {p} ELSE mapped
          /\ mappedPages' = mappedPages - (IF last THEN 1 ELSE 0)
    /\ BodyDone(t)

---------------------------------------------------------------------------
TicketTake(t) ==                               \* fetchAdd(next, 1)
    /\ mode = "ticket" /\ pc[t] = "idle"
    /\ SetLoc(t, tkNext)
    /\ IF Bug = "TicketNotAtomic"
       THEN Go(t, "tstore") /\ UNCHANGED tkNext
       ELSE Go(t, "twait") /\ tkNext' = (tkNext + 1) % TicketMod
    /\ UNCHANGED <<mode, word, tkServ, slab, bump>>

TicketStore(t) ==                              \* negative control only
    /\ pc[t] = "tstore" /\ tkNext' = (loc[t] + 1) % TicketMod /\ Go(t, "twait")
    /\ UNCHANGED <<mode, word, loc, tkServ, slab, bump>>

TicketEnter(t) ==
    /\ pc[t] = "twait" /\ tkServ = loc[t] /\ Go(t, "tcs")
    /\ UNCHANGED <<mode, word, loc, tick, slab, bump>>

TicketTry(t) ==                                \* packed 64-bit load
    /\ mode = "ticket" /\ pc[t] = "idle" /\ tkNext = tkServ
    /\ SetLoc(t, tkNext) /\ Go(t, "ttry")
    /\ UNCHANGED <<mode, word, tick, slab, bump>>

TicketTryCas(t) ==                             \* packed 64-bit CAS
    /\ pc[t] = "ttry"
    /\ IF tkNext = loc[t] /\ tkServ = loc[t]
       THEN tkNext' = (loc[t] + 1) % TicketMod /\ Go(t, "tcs") /\ UNCHANGED loc
       ELSE Go(t, "idle") /\ SetLoc(t, 0) /\ UNCHANGED tkNext
    /\ UNCHANGED <<mode, word, tkServ, slab, bump>>

TicketRelLoad(t) ==
    /\ pc[t] = "tcs" /\ SetLoc(t, tkServ) /\ Go(t, "trel")
    /\ UNCHANGED <<mode, word, tick, slab, bump>>

TicketRelStore(t) ==
    /\ pc[t] = "trel" /\ tkServ' = (loc[t] + 1) % TicketMod
    /\ Go(t, "idle") /\ SetLoc(t, 0)
    /\ UNCHANGED <<mode, word, tkNext, slab, bump>>

---------------------------------------------------------------------------
SpinLoad(t) ==                                 \* TTAS relaxed load
    /\ mode = "spin" /\ pc[t] = "idle" /\ word = 0 /\ Go(t, "scas")
    /\ UNCHANGED <<mode, word, loc, tick, slab, bump>>

SpinCas(t) ==
    /\ pc[t] = "scas"
    /\ IF word = 0 \/ Bug = "SpinNoCas" THEN word' = 1 /\ Go(t, "scs")
       ELSE Go(t, "idle") /\ UNCHANGED word
    /\ UNCHANGED <<mode, loc, tick, slab, bump>>

SpinRelease(t) ==
    /\ pc[t] = "scs" /\ word' = 0 /\ Go(t, "idle")
    /\ UNCHANGED <<mode, loc, tick, slab, bump>>

---------------------------------------------------------------------------
Requests == {<<1, 1>>, <<1, 2>>, <<2, 2>>}     \* <<size, alignment>>

BumpLoad(t) ==
    /\ mode = "bump" /\ pc[t] = "idle"
    /\ \E r \in Requests :
         LET start == ((cursor + r[2] - 1) \div r[2]) * r[2] IN
         /\ start + r[1] <= BumpCap            \* otherwise returns 0
         /\ arg' = [arg EXCEPT ![t] = <<start, start + r[1]>>]
    /\ SetLoc(t, cursor) /\ Go(t, "bcas")
    /\ UNCHANGED <<mode, word, tick, slab, cursor, units>>

BumpCas(t) ==
    /\ pc[t] = "bcas"
    /\ IF cursor = loc[t] \/ Bug = "BumpNoCas"
       THEN /\ cursor' = arg[t][2]
            /\ units' = [u \in DOMAIN units |->
                  IF u >= arg[t][1] /\ u < arg[t][2] THEN units[u] + 1 ELSE units[u]]
       ELSE UNCHANGED <<cursor, units>>
    /\ Go(t, "idle") /\ SetLoc(t, 0)
    /\ arg' = [arg EXCEPT ![t] = <<0, 0>>]
    /\ UNCHANGED <<mode, word, tick, slab>>

---------------------------------------------------------------------------
Next == \E t \in Threads :
    \/ FutexFast(t) \/ FutexStoreOne(t) \/ FutexTry(t) \/ FutexTryCas(t)
    \/ FutexSpin(t) \/ FutexSpinCas(t) \/ FutexSpinExit(t) \/ FutexXchg(t)
    \/ FutexWait(t) \/ FutexUnlock(t) \/ FutexWake(t)
    \/ SlabSnapshot(t) \/ SlabAlloc(t) \/ SlabFree(t)
    \/ TicketTake(t) \/ TicketStore(t) \/ TicketEnter(t) \/ TicketTry(t)
    \/ TicketTryCas(t) \/ TicketRelLoad(t) \/ TicketRelStore(t)
    \/ SpinLoad(t) \/ SpinCas(t) \/ SpinRelease(t)
    \/ BumpLoad(t) \/ BumpCas(t)

Spec == Init /\ [][Next]_vars

---------------------------------------------------------------------------
Holding == {"cs", "csw", "rel", "tcs", "trel", "scs"}

MutualExclusion == Cardinality({t \in Threads : pc[t] \in Holding}) <= 1

(* A sleeper is always covered by a CONTENDED word, a pending wake, or an  *)
(* awake waiter that will itself store CONTENDED.                          *)
NoLostWakeup ==
    (\E t \in Threads : pc[t] = "sleep") =>
        \/ word = 2
        \/ \E t \in Threads : pc[t] \in {"wake", "xchg", "wait"}

(* A live slot is on a mapped page, on no free list, and has one owner.    *)
NoLiveSlotReuse ==
    \A t \in Threads : held[t] > 0 =>
        /\ PageOf(held[t]) \in mapped
        /\ held[t] \notin Range(free[PageOf(held[t])])
        /\ \A u \in Threads \ {t} : held[u] # held[t]

NoDoubleFree == \A p \in Pages : Cardinality(Range(free[p])) = Len(free[p])

(* nonFullPages is exactly the mapped pages with a free slot.              *)
PageListConsistent ==
    /\ Cardinality(Range(listed)) = Len(listed)
    /\ Range(listed) = {p \in mapped : Len(free[p]) > 0}
    /\ mappedPages = Cardinality(mapped)

BumpDisjoint == \A u \in DOMAIN units : units[u] <= 1
=============================================================================
