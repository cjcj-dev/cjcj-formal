-------------------------- MODULE ZgcRelocateClaim --------------------------
(* z_relocate.cj: page claim, forwarding publication, epoch/waiters futex.  *)
(* Threads 1,2 are GC workers, 3,4 mutators; one page of NumObjs objects.   *)
(* CAS retry loops are one step.  rc is signed: negative = claimed.         *)
EXTENDS Integers, FiniteSets
CONSTANTS NumObjs, 
          AtomicClaim,   \* zClaimPage is a fetch-add
          CopyFirst,     \* object copied before its forwarding CAS
          Recheck,       \* waiter re-reads its condition after waiters++
          Fence,         \* FALSE = that re-read may run before waiters++
          Drain          \* claimant waits for retainers (rc = -1)
VARIABLES rc, done, epoch, waiters, fwdt, copied, freed, nxt, pc, ix, kd, sn, res
page == <<rc, done, freed, nxt>>
tab == <<fwdt, copied>>
wait == <<epoch, waiters>>
loc == <<ix, kd, sn, res>>
vars == <<page, tab, wait, pc, loc>>
Workers == {1, 2}
Mutators == {3, 4}
Threads == Workers \cup Mutators
InPlace == 5
Retained == {"alloc", "copy", "ins", "rel"}

Init == /\ rc = 1 /\ done = FALSE /\ epoch = 0 /\ waiters = 0 /\ freed = FALSE /\ nxt = 0
        /\ fwdt = [o \in 1..NumObjs |-> 0] /\ copied = {}
        /\ pc = [t \in Threads |-> IF t \in Workers THEN "fetch" ELSE "start"]
        /\ ix = [t \in Threads |-> IF t \in Workers THEN 1 ELSE 0]
        /\ kd = [t \in Threads |-> "none"] /\ sn = [t \in Threads |-> 0]
        /\ res = [t \in Threads |-> 0]

At(t, p) == pc[t] = p
Go(t, p) == pc' = [pc EXCEPT ![t] = p]
Entry(t) == IF ix[t] \in 1..NumObjs THEN fwdt[ix[t]] ELSE 0
Cond(t) == IF t \in Workers THEN rc = -1 ELSE done
After(t) == IF t \in Workers THEN "fin" ELSE IF res[t] # 0 THEN "end" ELSE "wait"
Again(t) == IF t \in Workers THEN "drain" ELSE "find"
Owned(k) == IF k = "ip" THEN "slide" ELSE "rel"
Adv(t) == ix' = [ix EXCEPT ![t] = @ + 1]
(* worker *)
FetchPage(t) == AtomicClaim /\ At(t, "fetch") /\ nxt' = 1
  /\ Go(t, IF nxt = 0 THEN "scan" ELSE "end") /\ UNCHANGED <<rc, done, freed, tab, wait, loc>>
FetchLoad(t) == ~AtomicClaim /\ At(t, "fetch") /\ sn' = [sn EXCEPT ![t] = nxt]
  /\ Go(t, "fetchStore") /\ UNCHANGED <<page, tab, wait, ix, kd, res>>
FetchStore(t) == At(t, "fetchStore") /\ nxt' = 1 /\ sn' = [sn EXCEPT ![t] = 0]
  /\ Go(t, IF sn[t] = 0 THEN "scan" ELSE "end") /\ UNCHANGED <<rc, done, freed, tab, wait, ix, kd, res>>
ScanDone(t) == At(t, "scan") /\ ix[t] > NumObjs /\ Go(t, "markdone") /\ UNCHANGED <<page, tab, wait, loc>>
ScanSkip(t) == At(t, "scan") /\ Entry(t) # 0 /\ Adv(t) /\ UNCHANGED <<pc, page, tab, wait, kd, sn, res>>
WorkerAlloc(t) == At(t, "scan") /\ ix[t] <= NumObjs /\ Entry(t) = 0
  /\ Go(t, IF CopyFirst THEN "copy" ELSE "ins") /\ UNCHANGED <<page, tab, wait, loc>>
WorkerAllocFail(t) == At(t, "scan") /\ ix[t] <= NumObjs /\ Entry(t) = 0
  /\ kd' = [kd EXCEPT ![t] = "ip"] /\ Go(t, "claim") /\ UNCHANGED <<page, tab, wait, ix, sn, res>>
MarkDone(t) == At(t, "markdone") /\ done' = TRUE /\ Go(t, "cas10") /\ UNCHANGED <<rc, freed, nxt, tab, wait, loc>>
DetachFast(t) == At(t, "cas10") /\ rc = 1 /\ rc' = 0 /\ Go(t, "loadw") /\ UNCHANGED <<done, freed, nxt, tab, wait, loc>>
DetachSlow(t) == At(t, "cas10") /\ rc # 1 /\ kd' = [kd EXCEPT ![t] = "td"] /\ Go(t, "claim")
  /\ UNCHANGED <<page, tab, wait, ix, sn, res>>
ClaimPage(t) == At(t, "claim") /\ rc' = -rc
  /\ Go(t, IF rc = 1 \/ ~Drain THEN Owned(kd[t]) ELSE "drain") /\ UNCHANGED <<done, freed, nxt, tab, wait, loc>>
DrainDone(t) == At(t, "drain") /\ rc = -1 /\ Go(t, Owned(kd[t])) /\ UNCHANGED <<page, tab, wait, loc>>
DrainWait(t) == At(t, "drain") /\ rc # -1 /\ Go(t, "epoch") /\ UNCHANGED <<page, tab, wait, loc>>
SlideDone(t) == At(t, "slide") /\ ix[t] > NumObjs /\ Go(t, "ipdone") /\ UNCHANGED <<page, tab, wait, loc>>
SlideSkip(t) == At(t, "slide") /\ Entry(t) # 0 /\ Adv(t) /\ UNCHANGED <<pc, page, tab, wait, kd, sn, res>>
SlideCopy(t) == At(t, "slide") /\ ix[t] <= NumObjs /\ Entry(t) = 0 /\ copied' = copied \cup {<<ix[t], InPlace>>}
  /\ Go(t, "slideins") /\ UNCHANGED <<page, fwdt, wait, loc>>
SlideInsert(t) == At(t, "slideins") /\ fwdt' = [fwdt EXCEPT ![ix[t]] = InPlace] /\ Adv(t) /\ Go(t, "slide")
  /\ UNCHANGED <<page, copied, wait, kd, sn, res>>
MarkDoneInPlace(t) == At(t, "ipdone") /\ done' = TRUE /\ Go(t, "rel") /\ UNCHANGED <<rc, freed, nxt, tab, wait, loc>>
FreePage(t) == At(t, "fin") /\ kd[t] # "ip" /\ freed' = TRUE /\ Go(t, "end") /\ UNCHANGED <<rc, done, nxt, tab, wait, loc>>
KeepPage(t) == At(t, "fin") /\ kd[t] = "ip" /\ Go(t, "end") /\ UNCHANGED <<page, tab, wait, loc>>
(* copy + forwarding CAS, both roles *)
CopyObject(t) == At(t, "copy") /\ copied' = copied \cup {<<ix[t], t>>}
  /\ Go(t, IF CopyFirst THEN "ins" ELSE IF t \in Workers THEN "scan" ELSE "rel")
  /\ (IF ~CopyFirst /\ t \in Workers THEN Adv(t) ELSE ix' = ix) /\ UNCHANGED <<page, fwdt, wait, kd, sn, res>>
Inserted(t, win) == /\ Go(t, IF ~CopyFirst THEN "copy" ELSE IF t \in Workers THEN "scan" ELSE "rel")
  /\ (IF CopyFirst /\ t \in Workers THEN Adv(t) ELSE ix' = ix)
  /\ res' = (IF t \in Mutators THEN [res EXCEPT ![t] = win] ELSE res) /\ UNCHANGED <<page, copied, wait, kd, sn>>
InsertWon(t) == At(t, "ins") /\ Entry(t) = 0 /\ fwdt' = [fwdt EXCEPT ![ix[t]] = t] /\ Inserted(t, t)
InsertLost(t) == At(t, "ins") /\ Entry(t) # 0 /\ fwdt' = fwdt /\ Inserted(t, Entry(t))
(* mutator *)
MutatorLoad(t) == At(t, "start") /\ (\E o \in 1..NumObjs : ix' = [ix EXCEPT ![t] = o]) /\ Go(t, "find")
  /\ UNCHANGED <<page, tab, wait, kd, sn, res>>
FindHit(t) == At(t, "find") /\ Entry(t) # 0 /\ res' = [res EXCEPT ![t] = Entry(t)] /\ Go(t, "end")
  /\ UNCHANGED <<page, tab, wait, ix, kd, sn>>
FindMiss(t) == At(t, "find") /\ Entry(t) = 0 /\ Go(t, "chkdone") /\ UNCHANGED <<page, tab, wait, loc>>
CheckDone(t) == At(t, "chkdone") /\ Go(t, IF done THEN "find2" ELSE "retain") /\ UNCHANGED <<page, tab, wait, loc>>
FindFinal(t) == At(t, "find2") /\ res' = [res EXCEPT ![t] = IF Entry(t) # 0 THEN Entry(t) ELSE -1] /\ Go(t, "end")
  /\ UNCHANGED <<page, tab, wait, ix, kd, sn>>
RetainPage(t) == At(t, "retain") /\ rc > 0 /\ rc' = rc + 1 /\ Go(t, "alloc") /\ UNCHANGED <<done, freed, nxt, tab, wait, loc>>
RetainRefused(t) == At(t, "retain") /\ rc <= 0 /\ Go(t, "wait") /\ UNCHANGED <<page, tab, wait, loc>>
MutatorAlloc(t) == At(t, "alloc") /\ Go(t, IF CopyFirst THEN "copy" ELSE "ins") /\ UNCHANGED <<page, tab, wait, loc>>
MutatorAllocFail(t) == At(t, "alloc") /\ Go(t, "rel") /\ UNCHANGED <<page, tab, wait, loc>>
WaitDone(t) == At(t, "wait") /\ Go(t, IF done THEN "find" ELSE "epoch") /\ UNCHANGED <<page, tab, wait, loc>>
(* waiting and waking, both roles *)
LoadEpoch(t) == At(t, "epoch") /\ sn' = [sn EXCEPT ![t] = epoch] /\ Go(t, IF Fence THEN "inc" ELSE "recheck")
  /\ UNCHANGED <<page, tab, wait, ix, kd, res>>
IncWaiters(t) == At(t, "inc") /\ waiters' = waiters + 1 /\ Go(t, IF Fence /\ Recheck THEN "recheck" ELSE "futex")
  /\ UNCHANGED <<page, tab, epoch, loc>>
Recheck_(t) == IF Fence THEN (IF Cond(t) THEN "dec" ELSE "futex") ELSE (IF Cond(t) THEN Again(t) ELSE "inc")
RecheckCond(t) == At(t, "recheck") /\ Go(t, Recheck_(t)) /\ UNCHANGED <<page, tab, wait, loc>>
FutexSleep(t) == At(t, "futex") /\ epoch = sn[t] /\ Go(t, "sleep") /\ UNCHANGED <<page, tab, wait, loc>>
FutexStale(t) == At(t, "futex") /\ epoch # sn[t] /\ Go(t, "dec") /\ UNCHANGED <<page, tab, wait, loc>>
DecWaiters(t) == At(t, "dec") /\ waiters' = waiters - 1 /\ sn' = [sn EXCEPT ![t] = 0] /\ Go(t, Again(t))
  /\ UNCHANGED <<page, tab, epoch, ix, kd, res>>
ReleasePage(t) == At(t, "rel") /\ rc' = (IF rc > 0 THEN rc - 1 ELSE rc + 1)
  /\ Go(t, IF rc \in {1, -1, -2} THEN "loadw" ELSE After(t)) /\ UNCHANGED <<done, freed, nxt, tab, wait, loc>>
LoadWaiters(t) == At(t, "loadw") /\ Go(t, IF waiters # 0 THEN "bump" ELSE After(t)) /\ UNCHANGED <<page, tab, wait, loc>>
BumpEpoch(t) == At(t, "bump") /\ epoch' = epoch + 1 /\ Go(t, "wake") /\ UNCHANGED <<page, tab, waiters, loc>>
WakeAll(t) == At(t, "wake") /\ UNCHANGED <<page, tab, wait, loc>>
  /\ pc' = [u \in Threads |-> IF u = t THEN After(t) ELSE IF pc[u] = "sleep" THEN "dec" ELSE pc[u]]

Next == \E t \in Threads :
  \/ FetchPage(t) \/ FetchLoad(t) \/ FetchStore(t) \/ ScanDone(t) \/ ScanSkip(t) \/ WorkerAlloc(t)
  \/ WorkerAllocFail(t) \/ MarkDone(t) \/ DetachFast(t) \/ DetachSlow(t) \/ ClaimPage(t) \/ DrainDone(t)
  \/ DrainWait(t) \/ SlideDone(t) \/ SlideSkip(t) \/ SlideCopy(t) \/ SlideInsert(t) \/ MarkDoneInPlace(t)
  \/ FreePage(t) \/ KeepPage(t) \/ CopyObject(t) \/ InsertWon(t) \/ InsertLost(t) \/ MutatorLoad(t)
  \/ FindHit(t) \/ FindMiss(t) \/ CheckDone(t) \/ FindFinal(t) \/ RetainPage(t) \/ RetainRefused(t)
  \/ MutatorAlloc(t) \/ MutatorAllocFail(t) \/ WaitDone(t) \/ LoadEpoch(t) \/ IncWaiters(t) \/ RecheckCond(t)
  \/ FutexSleep(t) \/ FutexStale(t) \/ DecWaiters(t) \/ ReleasePage(t) \/ LoadWaiters(t) \/ BumpEpoch(t) \/ WakeAll(t)

AtMostOneClaimant == Cardinality({t \in Workers : pc[t] \notin {"fetch", "fetchStore", "end"}}) <= 1
NoPartialTable == /\ \A o \in 1..NumObjs : fwdt[o] # 0 => <<o, fwdt[o]>> \in copied
                  /\ done => \A o \in 1..NumObjs : fwdt[o] # 0
                  /\ \A t \in Mutators : res[t] # 0 => res[t] = fwdt[ix[t]]
ExclusiveInPlace == (\E t \in Workers : pc[t] \in {"slide", "slideins", "ipdone"})
                    => rc = -1 /\ \A t \in Mutators : pc[t] \notin Retained
FreedQuiescent == freed => rc = 0 /\ \A t \in Mutators : pc[t] \notin Retained
Owes == {"cas10", "claim", "drain", "epoch", "inc", "recheck", "futex", "sleep", "dec", "rel", "loadw", "bump", "wake"}
NoLostWakeup ==
  /\ \A t \in Workers : pc[t] = "sleep" /\ rc = -1 => \E u \in Mutators : pc[u] \in {"loadw", "bump", "wake"}
  /\ \A t \in Mutators : pc[t] = "sleep" /\ done => \E u \in Workers : pc[u] \in Owes
CanFinish == <>(\A t \in Threads : pc[t] = "end")    \* under WF_vars(Next); BFS checks AG EF
=============================================================================
