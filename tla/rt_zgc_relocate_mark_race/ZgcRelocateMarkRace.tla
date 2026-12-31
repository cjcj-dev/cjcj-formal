---------------------- MODULE ZgcRelocateMarkRace ----------------------
(* Bounded concurrent ZGC relocate/mark race formal model.
   Actors: 2 mutators ("m1", "m2"), 1 GC worker (marker/relocator) + STW driver.
   Heap:   2 objects {1, 2} on a relocation-set page, heapField (obj1 -> obj2),
           weakRef (-> obj2).
   Phases: Idle -> Mark -> MarkComplete -> Relocate -> Idle (bounded by MaxEpoch).

   Models faithfully from cjcj-runtime (packages/rt_zgc_cycle & packages/rt_zgc):
     - zPauseMarkStart / zFollowWorker / zPreStore (SATB) / zMutatorFlush /
       zClearWeakReferences / zDetachForwardings / zPauseMarkEnd
     - zPauseRelocateStart / zRelocatePage / zForwardObject / zRelocateObject
     - zFwdRetainPage / zFwdReleasePage / zFwdClaimPage / zFreePage
     - ZForwarding.insertIndex CAS linearizability & zBarrierSelfHealLoadGood

   Negative-control fault-injection constants (all FALSE in fixed protocol):
     - BugNoSATB        : omits SATB pre-store enqueue -> violates NoLostMark
     - BugEarlyFree     : omits pageRetainCount = 0 guard -> violates NoPrematureFree
     - BugNonCasForward : non-CAS forwarding overwrite -> violates ForwardingStable
     - BugStaleForward  : omits forwarding-table detach -> violates NoStaleForwarding
*)

EXTENDS Integers, FiniteSets

CONSTANTS BugNoSATB, BugEarlyFree, BugNonCasForward, BugStaleForward, MaxEpoch

VARIABLES phase, epoch,
          markBits, markQueue, satbQueue,
          heapField, weakRef, weakCleared,
          fwdTarget, gcObserved, fwdDone, pageFreed, pageRetainCount,
          relocPC, relocObj,
          mutPC, mutRoot, mutTargetObj, mutDst, mutHealed, mutEpoch

Actors == {"m1", "m2"}
Objects == {1, 2}
Addresses == {0, 1, 2}
DstIds == {0, 1, 2, 3}   \* 0=none, 1=GC worker copy, 2=m1 copy, 3=m2 copy

ActorDst(a) == IF a = "m1" THEN 2 ELSE 3

vars == <<phase, epoch,
          markBits, markQueue, satbQueue,
          heapField, weakRef, weakCleared,
          fwdTarget, gcObserved, fwdDone, pageFreed, pageRetainCount,
          relocPC, relocObj,
          mutPC, mutRoot, mutTargetObj, mutDst, mutHealed, mutEpoch>>

PhaseIdle == 0
PhaseMark == 1
PhaseMarkComplete == 2
PhaseRelocate == 3

RootObjects == {mutRoot[a] : a \in Actors} \ {0}

(* --- Type & structural invariants --- *)
TypeOK ==
    /\ phase \in {PhaseIdle, PhaseMark, PhaseMarkComplete, PhaseRelocate}
    /\ epoch \in 0..MaxEpoch
    /\ markBits \subseteq Objects
    /\ markQueue \subseteq Objects
    /\ satbQueue \subseteq Objects
    /\ heapField \in {0, 2}
    /\ weakRef \in {0, 2}
    /\ weakCleared \in BOOLEAN
    /\ fwdTarget \in [Objects -> DstIds]
    /\ gcObserved \in [Objects -> DstIds]
    /\ fwdDone \in BOOLEAN
    /\ pageFreed \in BOOLEAN
    /\ pageRetainCount \in 0..3
    /\ relocPC \in {"idle", "copying"}
    /\ relocObj \in Addresses
    /\ mutPC \in [Actors -> {"idle", "copying"}]
    /\ mutRoot \in [Actors -> Addresses]
    /\ mutTargetObj \in [Actors -> Addresses]
    /\ mutDst \in [Actors -> DstIds]
    /\ mutHealed \in [Actors -> BOOLEAN]
    /\ mutEpoch \in [Actors -> 0..MaxEpoch]

(* --- Core safety invariants --- *)

(* Every reachable object at MarkComplete must be marked (Yuasa SATB invariant). *)
NoLostMark ==
    phase = PhaseMarkComplete =>
        \A o \in Objects :
            ((\E a \in Actors : mutRoot[a] = o) \/ heapField = o) => o \in markBits

(* Source page is never freed while any mutator is still reading/copying from it. *)
NoPrematureFree ==
    pageFreed => \A a \in Actors : mutPC[a] # "copying"

(* Forwarding table entries are immutable once installed: GC and all healed mutators
   must agree on the single winning destination address (no split-brain / stale target). *)
ForwardingStable ==
    /\ \A o \in Objects :
        (gcObserved[o] # 0 /\ fwdTarget[o] # 0) => gcObserved[o] = fwdTarget[o]
    /\ \A a \in Actors :
        (mutHealed[a] /\ mutRoot[a] \in Objects /\ fwdTarget[mutRoot[a]] # 0) =>
            mutDst[a] = fwdTarget[mutRoot[a]]

(* Previous cycle's forwarding entries are detached before the next MarkComplete / Relocate. *)
NoStaleForwarding ==
    phase = PhaseMarkComplete => \A o \in Objects : fwdTarget[o] = 0

(* Mutator observed epoch never exceeds global cycle epoch. *)
EpochMonotone ==
    \A a \in Actors : mutEpoch[a] <= epoch

(* Surviving weak references after MarkEnd always refer to marked objects. *)
WeakClearedConsistent ==
    (phase \in {PhaseMarkComplete, PhaseRelocate} /\ weakRef \in Objects) =>
        weakRef \in markBits

(* Exact page retain reference-count conservation. *)
RetainCountConsistent ==
    pageRetainCount =
        (IF phase = PhaseRelocate /\ ~fwdDone THEN 1 ELSE 0)
        + Cardinality({a \in Actors : mutPC[a] = "copying"})

(* --- Initial state --- *)
Init ==
    /\ phase = PhaseIdle
    /\ epoch = 0
    /\ markBits = {}
    /\ markQueue = {}
    /\ satbQueue = {}
    /\ heapField = 2
    /\ weakRef = 2
    /\ weakCleared = FALSE
    /\ fwdTarget = [o \in Objects |-> 0]
    /\ gcObserved = [o \in Objects |-> 0]
    /\ fwdDone = FALSE
    /\ pageFreed = FALSE
    /\ pageRetainCount = 0
    /\ relocPC = "idle"
    /\ relocObj = 0
    /\ mutPC = [a \in Actors |-> "idle"]
    /\ mutRoot = [a \in Actors |-> 1]
    /\ mutTargetObj = [a \in Actors |-> 0]
    /\ mutDst = [a \in Actors |-> 0]
    /\ mutHealed = [a \in Actors |-> FALSE]
    /\ mutEpoch = [a \in Actors |-> 0]

(* --- Pre-GC mutation (exercises both live-obj2 and weak-only-obj2 branches) --- *)
MutDropFieldPreGC ==
    /\ phase = PhaseIdle
    /\ epoch = 0
    /\ heapField = 2
    /\ heapField' = 0
    /\ UNCHANGED <<phase, epoch, markBits, markQueue, satbQueue,
                   weakRef, weakCleared,
                   fwdTarget, gcObserved, fwdDone, pageFreed, pageRetainCount,
                   relocPC, relocObj,
                   mutPC, mutRoot, mutTargetObj, mutDst, mutHealed, mutEpoch>>

(* --- STW Driver actions --- *)

(* zPauseMarkStart: stop mutators, bump epoch, scan roots into markBits/markQueue. *)
DriverMarkStart ==
    /\ phase = PhaseIdle
    /\ epoch < MaxEpoch
    /\ \A a \in Actors : mutPC[a] = "idle"
    /\ phase' = PhaseMark
    /\ epoch' = epoch + 1
    /\ markBits' = RootObjects
    /\ markQueue' = RootObjects
    /\ satbQueue' = {}
    /\ weakCleared' = FALSE
    /\ UNCHANGED <<heapField, weakRef,
                   fwdTarget, gcObserved, fwdDone, pageFreed, pageRetainCount,
                   relocPC, relocObj,
                   mutPC, mutRoot, mutTargetObj, mutDst, mutHealed, mutEpoch>>

(* zPauseMarkEnd: flush SATB buffers, clear unmarked weak refs, detach prior forwardings. *)
DriverMarkEnd ==
    /\ phase = PhaseMark
    /\ markQueue = {}
    /\ \A a \in Actors : mutPC[a] = "idle"
    /\ LET finalMarked == markBits \cup satbQueue IN
        /\ phase' = PhaseMarkComplete
        /\ markBits' = finalMarked
        /\ satbQueue' = {}
        /\ weakRef' = IF weakRef \in finalMarked THEN weakRef ELSE 0
        /\ weakCleared' = TRUE
    /\ UNCHANGED <<epoch, markQueue, heapField,
                   fwdTarget, gcObserved, fwdDone, pageFreed, pageRetainCount,
                   relocPC, relocObj,
                   mutPC, mutRoot, mutTargetObj, mutDst, mutHealed, mutEpoch>>

(* zPauseRelocateStart: install fresh forwarding table, refCount = 1 for relocator. *)
DriverRelocStart ==
    /\ phase = PhaseMarkComplete
    /\ \A a \in Actors : mutPC[a] = "idle"
    /\ phase' = PhaseRelocate
    /\ fwdTarget' = [o \in Objects |-> 0]
    /\ gcObserved' = [o \in Objects |-> 0]
    /\ fwdDone' = FALSE
    /\ pageFreed' = FALSE
    /\ pageRetainCount' = 1
    /\ relocPC' = "idle"
    /\ relocObj' = 0
    /\ mutHealed' = [a \in Actors |-> FALSE]
    /\ mutDst' = [a \in Actors |-> 0]
    /\ UNCHANGED <<epoch, markBits, markQueue, satbQueue, heapField, weakRef, weakCleared,
                   mutPC, mutRoot, mutTargetObj, mutEpoch>>

(* zRelocatePage -> zFreePage: reclaim source page once forwarding is done and drained. *)
DriverFreePage ==
    /\ phase = PhaseRelocate
    /\ fwdDone
    /\ ~pageFreed
    /\ (BugEarlyFree \/ pageRetainCount = 0)
    /\ pageFreed' = TRUE
    /\ UNCHANGED <<phase, epoch, markBits, markQueue, satbQueue, heapField, weakRef, weakCleared,
                   fwdTarget, gcObserved, fwdDone, pageRetainCount,
                   relocPC, relocObj,
                   mutPC, mutRoot, mutTargetObj, mutDst, mutHealed, mutEpoch>>

(* End of cycle: return to Idle once page is freed and detach completed forwarding table. *)
DriverCompleteCycle ==
    /\ phase = PhaseRelocate
    /\ pageFreed
    /\ relocPC = "idle"
    /\ \A a \in Actors : mutPC[a] = "idle"
    /\ phase' = PhaseIdle
    /\ fwdTarget' = IF BugStaleForward THEN fwdTarget ELSE [o \in Objects |-> 0]
    /\ gcObserved' = [o \in Objects |-> 0]
    /\ fwdDone' = FALSE
    /\ pageFreed' = FALSE
    /\ pageRetainCount' = 0
    /\ weakCleared' = FALSE
    /\ mutHealed' = [a \in Actors |-> FALSE]
    /\ mutDst' = [a \in Actors |-> 0]
    /\ UNCHANGED <<epoch, markBits, markQueue, satbQueue, heapField, weakRef,
                   relocPC, relocObj, mutPC, mutRoot, mutTargetObj, mutEpoch>>

(* --- Concurrent GC Worker actions (Mark & Relocate) --- *)

(* zFollowWorker / zFollowObject: pop queued object and trace outgoing field. *)
GcTraceObject ==
    /\ phase = PhaseMark
    /\ \E o \in markQueue :
        /\ IF o = 1 /\ heapField \in Objects
           THEN /\ markBits' = markBits \cup {heapField}
                /\ markQueue' = (markQueue \ {o}) \cup (IF heapField \notin markBits THEN {heapField} ELSE {})
           ELSE /\ markBits' = markBits
                /\ markQueue' = markQueue \ {o}
        /\ UNCHANGED <<phase, epoch, satbQueue, heapField, weakRef, weakCleared,
                       fwdTarget, gcObserved, fwdDone, pageFreed, pageRetainCount,
                       relocPC, relocObj,
                       mutPC, mutRoot, mutTargetObj, mutDst, mutHealed, mutEpoch>>

(* zRelocatePage: pick an unforwarded live object to copy. *)
RelocPickObject ==
    /\ phase = PhaseRelocate
    /\ relocPC = "idle"
    /\ ~fwdDone
    /\ \E o \in markBits :
        /\ fwdTarget[o] = 0
        /\ relocObj' = o
        /\ relocPC' = "copying"
        /\ UNCHANGED <<phase, epoch, markBits, markQueue, satbQueue, heapField, weakRef, weakCleared,
                       fwdTarget, gcObserved, fwdDone, pageFreed, pageRetainCount,
                       mutPC, mutRoot, mutTargetObj, mutDst, mutHealed, mutEpoch>>

(* zRelocateObject (worker): install forwarding entry via CAS (or broken overwrite). *)
RelocInsertObject ==
    /\ phase = PhaseRelocate
    /\ relocPC = "copying"
    /\ LET o == relocObj IN
        /\ IF BugNonCasForward \/ fwdTarget[o] = 0
           THEN /\ fwdTarget' = [fwdTarget EXCEPT ![o] = 1]
                /\ gcObserved' = [gcObserved EXCEPT ![o] = 1]
           ELSE /\ fwdTarget' = fwdTarget
                /\ gcObserved' = [gcObserved EXCEPT ![o] = fwdTarget[o]]
        /\ relocPC' = "idle"
        /\ relocObj' = 0
    /\ UNCHANGED <<phase, epoch, markBits, markQueue, satbQueue, heapField, weakRef, weakCleared,
                   fwdDone, pageFreed, pageRetainCount,
                   mutPC, mutRoot, mutTargetObj, mutDst, mutHealed, mutEpoch>>

(* zRelocatePage: mark forwarding done and drop worker's initial retain count. *)
RelocFinishPage ==
    /\ phase = PhaseRelocate
    /\ relocPC = "idle"
    /\ ~fwdDone
    /\ \A o \in markBits : fwdTarget[o] # 0
    /\ fwdDone' = TRUE
    /\ pageRetainCount' = pageRetainCount - 1
    /\ UNCHANGED <<phase, epoch, markBits, markQueue, satbQueue, heapField, weakRef, weakCleared,
                   fwdTarget, gcObserved, pageFreed,
                   relocPC, relocObj,
                   mutPC, mutRoot, mutTargetObj, mutDst, mutHealed, mutEpoch>>

(* --- Concurrent Mutator actions (Mark & Relocate) --- *)

(* Mutator reads obj1.field into its already-scanned root slot during PhaseMark. *)
MutCopyFieldToRoot(a) ==
    /\ phase = PhaseMark
    /\ mutPC[a] = "idle"
    /\ heapField \in Objects
    /\ mutRoot[a] # heapField
    /\ mutRoot' = [mutRoot EXCEPT ![a] = heapField]
    /\ mutEpoch' = [mutEpoch EXCEPT ![a] = epoch]
    /\ UNCHANGED <<phase, epoch, markBits, markQueue, satbQueue, heapField, weakRef, weakCleared,
                   fwdTarget, gcObserved, fwdDone, pageFreed, pageRetainCount,
                   relocPC, relocObj, mutPC, mutTargetObj, mutDst, mutHealed>>

(* zPreStore + zStoreColored: overwrite obj1.field with null, enqueueing old value into SATB. *)
MutOverwriteField(a) ==
    /\ phase = PhaseMark
    /\ mutPC[a] = "idle"
    /\ heapField \in Objects
    /\ heapField' = 0
    /\ satbQueue' = IF BugNoSATB THEN satbQueue ELSE satbQueue \cup {heapField}
    /\ mutEpoch' = [mutEpoch EXCEPT ![a] = epoch]
    /\ UNCHANGED <<phase, epoch, markBits, markQueue, weakRef, weakCleared,
                   fwdTarget, gcObserved, fwdDone, pageFreed, pageRetainCount,
                   relocPC, relocObj, mutPC, mutRoot, mutTargetObj, mutDst, mutHealed>>

(* zMccLoadBarrierOnWeakOopFieldPreloaded: weak read keeps referent alive during PhaseMark. *)
MutWeakRead(a) ==
    /\ phase = PhaseMark
    /\ mutPC[a] = "idle"
    /\ weakRef \in Objects
    /\ mutRoot[a] # weakRef
    /\ mutRoot' = [mutRoot EXCEPT ![a] = weakRef]
    /\ satbQueue' = satbQueue \cup {weakRef}
    /\ mutEpoch' = [mutEpoch EXCEPT ![a] = epoch]
    /\ UNCHANGED <<phase, epoch, markBits, markQueue, heapField, weakRef, weakCleared,
                   fwdTarget, gcObserved, fwdDone, pageFreed, pageRetainCount,
                   relocPC, relocObj, mutPC, mutTargetObj, mutDst, mutHealed>>

(* zForwardObject fast-path hit + zBarrierSelfHealLoadGood. *)
MutLoadFastHeal(a) ==
    /\ phase = PhaseRelocate
    /\ mutPC[a] = "idle"
    /\ ~mutHealed[a]
    /\ mutRoot[a] \in markBits
    /\ fwdTarget[mutRoot[a]] # 0
    /\ mutDst' = [mutDst EXCEPT ![a] = fwdTarget[mutRoot[a]]]
    /\ mutHealed' = [mutHealed EXCEPT ![a] = TRUE]
    /\ mutEpoch' = [mutEpoch EXCEPT ![a] = epoch]
    /\ UNCHANGED <<phase, epoch, markBits, markQueue, satbQueue, heapField, weakRef, weakCleared,
                   fwdTarget, gcObserved, fwdDone, pageFreed, pageRetainCount,
                   relocPC, relocObj, mutPC, mutRoot, mutTargetObj>>

(* zForwardObject slow-path miss -> zFwdRetainPage + object copy. *)
MutRetainAndCopy(a) ==
    /\ phase = PhaseRelocate
    /\ mutPC[a] = "idle"
    /\ ~mutHealed[a]
    /\ mutRoot[a] \in markBits
    /\ fwdTarget[mutRoot[a]] = 0
    /\ ~fwdDone
    /\ pageRetainCount > 0
    /\ mutPC' = [mutPC EXCEPT ![a] = "copying"]
    /\ mutTargetObj' = [mutTargetObj EXCEPT ![a] = mutRoot[a]]
    /\ pageRetainCount' = pageRetainCount + 1
    /\ mutEpoch' = [mutEpoch EXCEPT ![a] = epoch]
    /\ UNCHANGED <<phase, epoch, markBits, markQueue, satbQueue, heapField, weakRef, weakCleared,
                   fwdTarget, gcObserved, fwdDone, pageFreed,
                   relocPC, relocObj, mutRoot, mutDst, mutHealed>>

(* zRelocateObject (mutator): CAS insert into forwarding table + self-heal + zFwdReleasePage. *)
MutInsertAndRelease(a) ==
    /\ phase = PhaseRelocate
    /\ mutPC[a] = "copying"
    /\ LET o == mutTargetObj[a]
           myDst == ActorDst(a) IN
        /\ IF BugNonCasForward \/ fwdTarget[o] = 0
           THEN /\ fwdTarget' = [fwdTarget EXCEPT ![o] = myDst]
                /\ mutDst' = [mutDst EXCEPT ![a] = myDst]
           ELSE /\ fwdTarget' = fwdTarget
                /\ mutDst' = [mutDst EXCEPT ![a] = fwdTarget[o]]
        /\ mutHealed' = [mutHealed EXCEPT ![a] = TRUE]
        /\ mutPC' = [mutPC EXCEPT ![a] = "idle"]
        /\ mutTargetObj' = [mutTargetObj EXCEPT ![a] = 0]
        /\ pageRetainCount' = pageRetainCount - 1
    /\ UNCHANGED <<phase, epoch, markBits, markQueue, satbQueue, heapField, weakRef, weakCleared,
                   gcObserved, fwdDone, pageFreed, relocPC, relocObj, mutRoot, mutEpoch>>

Next ==
    \/ MutDropFieldPreGC
    \/ DriverMarkStart
    \/ DriverMarkEnd
    \/ DriverRelocStart
    \/ DriverFreePage
    \/ DriverCompleteCycle
    \/ GcTraceObject
    \/ RelocPickObject
    \/ RelocInsertObject
    \/ RelocFinishPage
    \/ \E a \in Actors : MutCopyFieldToRoot(a)
    \/ \E a \in Actors : MutOverwriteField(a)
    \/ \E a \in Actors : MutWeakRead(a)
    \/ \E a \in Actors : MutLoadFastHeal(a)
    \/ \E a \in Actors : MutRetainAndCopy(a)
    \/ \E a \in Actors : MutInsertAndRelease(a)

Spec == Init /\ [][Next]_vars

=========================================================================
