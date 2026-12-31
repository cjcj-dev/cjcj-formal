-------------------------- MODULE SpecRtZgcBarriers --------------------------
(*
 * Bidirectional (Soundness + Completeness) TLA+ specification of the
 * Cangjie runtime ZGC colored-pointer barrier, lock-free relocation
 * forwarding table CAS protocol, and concurrent suspended-cjthread stack
 * scanning with StackMap live-ref root invariants.
 *
 * Source anchors (/root/cj_build/wt_010_rt):
 *   - packages/rt_obj/object_header.cj (StateWord 48b TypeInfo* + 16b ObjectState)
 *   - packages/rt_zgc/src/z_address.cj (ZColorState 4-epoch remap masks, good/bad masks)
 *   - packages/rt_zgc/src/z_barrier.cj (load fast-path, zBarrierSelfHealLoadGood)
 *   - packages/rt_zgc/src/z_forwarding.cj (ZForwardingEntry, findIndex/insertIndex CAS)
 *   - packages/rt_zgc_cycle/src/z_relocate.cj (zMakeLoadGood, zForwardObject, zRelocatePage,
 *       zFwdRetainPage/Release/Claim, zPruneForwardings, zDetachForwardings)
 *   - packages/rt_zgc_cycle/src/z_roots_live.cj (zClaimStack even/odd watermark, zStackWorker)
 *   - packages/rt_zgc_cycle/src/z_mutator.cj (zSwitchStack, zScanStack, zRepinStack)
 *   - packages/rt_obj/stackmap.cj (decodeFrameEntryInPlace, StackSlotStream)
 *)
EXTENDS Naturals

CONSTANTS
    MaxCycles,            \* Number of GC relocation cycles (2 exercises full ABA/epoch wrap)
    BugWeakMask,          \* Soundness mutant: bad-colored pointer takes fast-path
    BugSpuriousTrap,      \* Completeness mutant: good-colored pointer takes slow-path
    BugNonCasForward,     \* Soundness mutant: forwarding insert overwrites without CAS
    BugBypassWatermark,   \* Soundness mutant: resume/commit without scanning suspended stack
    BugStaleForwardReuse, \* Soundness mutant: stale forwarding entry survives into next cycle
    BugEarlyPageFree,     \* Soundness mutant: source page freed before retainCount=0 / done
    BugSkipPrunePinned    \* Soundness mutant: StackMap-pinned page not pruned before CONC_RELOC

VARIABLES
    gcPhase,              \* "IDLE", "RELOC_PAUSE1", "RELOC_SWEEP", "RELOC_PAUSE2", "CONC_RELOC"
    cycle,                \* 0..MaxCycles
    colorEpoch,           \* 0..3 (4-state ZGC remapped color 00, 01, 10, 11)
    stackEpoch,           \* Even watermark epoch: 0, 2, 4, ... (2*MaxCycles)
    slotColor,            \* 0..3 (color currently stored in heap ref slot *p)
    slotLoc,              \* "SRC" | "W1" | "W2" (address currently stored in *p)
    barrierVerdict,       \* "NONE" | "FAST_GOOD" | "SLOW_BAD" | "FAST_BAD_ERR" | "SLOW_GOOD_ERR"
    fwdInstalled,         \* BOOLEAN: forwarding table installed for current cycle
    fwdEpoch,             \* 0..MaxCycles: epoch stamp of installed forwarding entry
    fwdSlot,              \* "EMPTY" | "W1" | "W2"
    fwdWinner,            \* "NONE" | "W1" | "W2" (linearized first CAS winner)
    fwdDone,              \* BOOLEAN: Z_FWD_DONE_OFFSET release-published
    srcPageFreed,         \* BOOLEAN: source page freed
    retainCount,          \* 0..2: Z_FWD_REF_COUNT_OFFSET (1=worker + up to 1=mutator)
    mutRetained,          \* BOOLEAN: mutator W2 holds a retain on source page
    taskState,            \* "SUSPENDED" | "SCANNING" | "RUNNING"
    taskWatermark,        \* Even = completed epoch; Odd = epoch+1 (in-progress zClaimStack lock)
    taskHoldsRoot,        \* BOOLEAN: suspended/running task holds raw StackMap live-ref root
    stackRootPinned,      \* BOOLEAN: ZP_STACK_PIN set by exact StackMap or fail-closed scan
    stackRootDangled      \* BOOLEAN: TRUE if SRC moved/freed while taskHoldsRoot & ~stackRootPinned

vars == <<
    gcPhase, cycle, colorEpoch, stackEpoch,
    slotColor, slotLoc, barrierVerdict,
    fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
    srcPageFreed, retainCount, mutRetained,
    taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled
>>

Phases == {"IDLE", "RELOC_PAUSE1", "RELOC_SWEEP", "RELOC_PAUSE2", "CONC_RELOC"}
Locs == {"SRC", "W1", "W2"}
FwdSlots == {"EMPTY", "W1", "W2"}
Winners == {"NONE", "W1", "W2"}
Verdicts == {"NONE", "FAST_GOOD", "SLOW_BAD", "FAST_BAD_ERR", "SLOW_GOOD_ERR"}
TaskStates == {"SUSPENDED", "SCANNING", "RUNNING"}

Init ==
    /\ gcPhase = "IDLE"
    /\ cycle = 0
    /\ colorEpoch = 0
    /\ stackEpoch = 0
    /\ slotColor = 0
    /\ slotLoc = "SRC"
    /\ barrierVerdict = "NONE"
    /\ fwdInstalled = FALSE
    /\ fwdEpoch = 0
    /\ fwdSlot = "EMPTY"
    /\ fwdWinner = "NONE"
    /\ fwdDone = FALSE
    /\ srcPageFreed = FALSE
    /\ retainCount = 0
    /\ mutRetained = FALSE
    /\ taskState = "SUSPENDED"
    /\ taskWatermark = 0
    /\ taskHoldsRoot = TRUE
    /\ stackRootPinned = FALSE
    /\ stackRootDangled = FALSE

(* -------------------------------------------------------------------------- *)
(* 1. GC Cycle Start & Relocate Pause 1 (zSelectRelocationSet + zStartStackEpoch) *)
(* -------------------------------------------------------------------------- *)
GcStartRelocPause1 ==
    /\ gcPhase = "IDLE"
    /\ cycle < MaxCycles
    /\ taskState /= "SCANNING"
    /\ gcPhase' = "RELOC_PAUSE1"
    /\ cycle' = cycle + 1
    /\ stackEpoch' = stackEpoch + 2
    /\ fwdInstalled' = TRUE
    /\ fwdEpoch' = IF BugStaleForwardReuse /\ cycle > 0 THEN cycle ELSE cycle + 1
    /\ fwdSlot' = IF BugStaleForwardReuse /\ cycle > 0 THEN fwdSlot ELSE "EMPTY"
    /\ fwdWinner' = IF BugStaleForwardReuse /\ cycle > 0 THEN fwdWinner ELSE "NONE"
    /\ fwdDone' = FALSE
    /\ srcPageFreed' = FALSE
    /\ retainCount' = 1
    /\ mutRetained' = FALSE
    /\ stackRootPinned' = FALSE
    \* Running carrier scanned inside pause 1 (zProcessCarrier): marks watermark = stackEpoch'
    /\ taskWatermark' = IF taskState = "RUNNING" THEN stackEpoch + 2 ELSE taskWatermark
    /\ UNCHANGED <<colorEpoch, slotColor, slotLoc, barrierVerdict, taskState,
                   taskHoldsRoot, stackRootDangled>>

GcLeavePause1ToSweep ==
    /\ gcPhase = "RELOC_PAUSE1"
    /\ gcPhase' = "RELOC_SWEEP"
    /\ UNCHANGED <<cycle, colorEpoch, stackEpoch, slotColor, slotLoc, barrierVerdict,
                   fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                   srcPageFreed, retainCount, mutRetained,
                   taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled>>

(* -------------------------------------------------------------------------- *)
(* 2. Concurrent Suspended-CJThread Stack Scanning (zClaimStack + StackMap)   *)
(*    zStackWorker claims suspended task via odd-bit CAS (epoch -> epoch|1),  *)
(*    decodes exact StackMap slots (or fail-closed fallback), pins page if    *)
(*    live root present, then release-publishes even epoch.                   *)
(* -------------------------------------------------------------------------- *)
WorkerClaimSuspendedStack ==
    /\ gcPhase = "RELOC_SWEEP"
    /\ taskState = "SUSPENDED"
    /\ taskWatermark < stackEpoch
    /\ (taskWatermark % 2) = 0
    /\ taskState' = "SCANNING"
    /\ taskWatermark' = stackEpoch + 1
    /\ UNCHANGED <<gcPhase, cycle, colorEpoch, stackEpoch, slotColor, slotLoc, barrierVerdict,
                   fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                   srcPageFreed, retainCount, mutRetained,
                   taskHoldsRoot, stackRootPinned, stackRootDangled>>

WorkerFinishSuspendedStack ==
    /\ gcPhase = "RELOC_SWEEP"
    /\ taskState = "SCANNING"
    /\ taskWatermark = stackEpoch + 1
    /\ taskState' = "SUSPENDED"
    /\ taskWatermark' = stackEpoch
    /\ stackRootPinned' = (stackRootPinned \/ taskHoldsRoot)
    /\ UNCHANGED <<gcPhase, cycle, colorEpoch, stackEpoch, slotColor, slotLoc, barrierVerdict,
                   fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                   srcPageFreed, retainCount, mutRetained,
                   taskHoldsRoot, stackRootDangled>>

(* -------------------------------------------------------------------------- *)
(* 3. Carrier Dispatch / Park (zSwitchStack)                                  *)
(*    Dispatching a SUSPENDED task MUST bring TASK_WATERMARK to stackEpoch    *)
(*    (scanning & repinning if needed) before entering RUNNING.               *)
(*    Parking a RUNNING task during RELOC_SWEEP repins its saved stack.       *)
(* -------------------------------------------------------------------------- *)
CarrierDispatchTask ==
    /\ gcPhase \in {"IDLE", "RELOC_SWEEP", "CONC_RELOC"}
    /\ taskState = "SUSPENDED"
    /\ (taskWatermark % 2) = 0
    /\ IF BugBypassWatermark /\ taskWatermark < stackEpoch
       THEN /\ taskState' = "RUNNING"
            /\ taskWatermark' = taskWatermark
            /\ stackRootPinned' = stackRootPinned
       ELSE /\ taskState' = "RUNNING"
            /\ taskWatermark' = stackEpoch
            /\ stackRootPinned' = IF (gcPhase = "RELOC_SWEEP" /\ taskWatermark < stackEpoch)
                                  THEN (stackRootPinned \/ taskHoldsRoot)
                                  ELSE stackRootPinned
    /\ UNCHANGED <<gcPhase, cycle, colorEpoch, stackEpoch, slotColor, slotLoc, barrierVerdict,
                   fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                   srcPageFreed, retainCount, mutRetained,
                   taskHoldsRoot, stackRootDangled>>

CarrierParkTask ==
    /\ gcPhase \in {"IDLE", "RELOC_SWEEP", "CONC_RELOC"}
    /\ taskState = "RUNNING"
    /\ taskState' = "SUSPENDED"
    \* zSwitchStack on switch-out repins newly saved stack during Z_STACK_REPIN
    /\ stackRootPinned' = IF gcPhase = "RELOC_SWEEP"
                          THEN (stackRootPinned \/ taskHoldsRoot)
                          ELSE stackRootPinned
    /\ UNCHANGED <<gcPhase, cycle, colorEpoch, stackEpoch, slotColor, slotLoc, barrierVerdict,
                   fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                   srcPageFreed, retainCount, mutRetained,
                   taskWatermark, taskHoldsRoot, stackRootDangled>>

\* While RUNNING outside a pause, a task may drop or acquire a raw ref root on its stack
TaskToggleRoot ==
    /\ gcPhase \in {"IDLE", "RELOC_SWEEP"}
    /\ taskState = "RUNNING"
    /\ taskHoldsRoot' = ~taskHoldsRoot
    /\ UNCHANGED <<gcPhase, cycle, colorEpoch, stackEpoch, slotColor, slotLoc, barrierVerdict,
                   fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                   srcPageFreed, retainCount, mutRetained,
                   taskState, taskWatermark, stackRootPinned, stackRootDangled>>

(* -------------------------------------------------------------------------- *)
(* 4. Relocate Pause 2 Commit (zVisitCarriers + zPruneForwardings + ColorFlip) *)
(* -------------------------------------------------------------------------- *)
GcPause2Commit ==
    /\ gcPhase = "RELOC_SWEEP"
    /\ taskState /= "SCANNING"
    /\ (BugBypassWatermark \/ taskWatermark = stackEpoch)
    \* Second carrier visit repins any currently running task
    /\ LET finalPinned == stackRootPinned \/ (taskState = "RUNNING" /\ taskHoldsRoot)
       IN /\ stackRootPinned' = finalPinned
          /\ gcPhase' = "RELOC_PAUSE2"
          /\ colorEpoch' = (colorEpoch + 1) % 4
          \* zPruneForwardings removes forwarding for any stack-pinned page!
          /\ fwdInstalled' = IF finalPinned /\ ~BugSkipPrunePinned THEN FALSE ELSE fwdInstalled
          /\ retainCount' = IF finalPinned /\ ~BugSkipPrunePinned THEN 0 ELSE retainCount
          \* If page was NOT pruned (BugBypassWatermark or BugSkipPrunePinned while task held root)
          /\ stackRootDangled' = (stackRootDangled \/ ((~finalPinned \/ BugSkipPrunePinned) /\ taskHoldsRoot))
          /\ barrierVerdict' = "NONE"
    /\ UNCHANGED <<cycle, stackEpoch, slotColor, slotLoc,
                   fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                   srcPageFreed, mutRetained, taskState, taskWatermark, taskHoldsRoot>>

GcStartConcReloc ==
    /\ gcPhase = "RELOC_PAUSE2"
    /\ gcPhase' = "CONC_RELOC"
    /\ UNCHANGED <<cycle, colorEpoch, stackEpoch, slotColor, slotLoc, barrierVerdict,
                   fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                   srcPageFreed, retainCount, mutRetained,
                   taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled>>

(* -------------------------------------------------------------------------- *)
(* 5. 3-Instruction Inline Load Barrier Fast-Path / Slow-Path Gating          *)
(*    mov (%slot), %reg; test loadBadMask(%tld), %reg; jnz slow_path          *)
(* -------------------------------------------------------------------------- *)
\* Fast path on GOOD-colored slot (or BugWeakMask erroneously allowing BAD-colored slot)
InlineLoadBarrierFastPath ==
    /\ gcPhase \in {"IDLE", "RELOC_SWEEP", "CONC_RELOC"}
    /\ IF slotColor = colorEpoch
       THEN /\ IF BugSpuriousTrap
               THEN barrierVerdict' = "SLOW_GOOD_ERR"
               ELSE barrierVerdict' = "FAST_GOOD"
            /\ UNCHANGED <<slotColor, slotLoc>>
       ELSE /\ BugWeakMask
            /\ barrierVerdict' = "FAST_BAD_ERR"
            /\ UNCHANGED <<slotColor, slotLoc>>
    /\ UNCHANGED <<gcPhase, cycle, colorEpoch, stackEpoch,
                   fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                   srcPageFreed, retainCount, mutRetained,
                   taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled>>

\* Slow path on BAD-colored slot: remaps via forwarding table (or keeps SRC if not forwarded)
\* and CAS self-heals slotColor' = colorEpoch!
InlineLoadBarrierSlowHeal ==
    /\ gcPhase \in {"IDLE", "RELOC_SWEEP", "CONC_RELOC"}
    /\ slotColor /= colorEpoch
    /\ (~fwdInstalled \/ fwdSlot /= "EMPTY")
    /\ barrierVerdict' = "SLOW_BAD"
    /\ slotColor' = colorEpoch
    /\ slotLoc' = IF fwdInstalled THEN fwdSlot ELSE slotLoc
    /\ UNCHANGED <<gcPhase, cycle, colorEpoch, stackEpoch,
                   fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                   srcPageFreed, retainCount, mutRetained,
                   taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled>>

(* -------------------------------------------------------------------------- *)
(* 6. Lock-Free Relocation Forwarding Table CAS Protocol (W1 worker vs W2 mut) *)
(* -------------------------------------------------------------------------- *)
\* Mutator W2 retains source page on slow-path miss (zFwdRetainPage)
MutatorRetainForReloc ==
    /\ gcPhase = "CONC_RELOC"
    /\ fwdInstalled
    /\ ~fwdDone
    /\ fwdSlot = "EMPTY"
    /\ ~mutRetained
    /\ retainCount > 0
    /\ retainCount' = retainCount + 1
    /\ mutRetained' = TRUE
    /\ UNCHANGED <<gcPhase, cycle, colorEpoch, stackEpoch, slotColor, slotLoc, barrierVerdict,
                   fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                   srcPageFreed, taskState, taskWatermark, taskHoldsRoot,
                   stackRootPinned, stackRootDangled>>

\* Mutator W2 copies & CAS-inserts "W2" into forwarding table, then releases retain
MutatorCasForward ==
    /\ gcPhase = "CONC_RELOC"
    /\ fwdInstalled
    /\ mutRetained
    /\ ~srcPageFreed
    /\ IF fwdSlot = "EMPTY"
       THEN /\ fwdSlot' = "W2"
            /\ fwdWinner' = IF fwdWinner = "NONE" THEN "W2" ELSE fwdWinner
            /\ slotColor' = colorEpoch
            /\ slotLoc' = "W2"
            /\ barrierVerdict' = "SLOW_BAD"
       ELSE IF BugNonCasForward
            THEN /\ fwdSlot' = "W2"
                 /\ fwdWinner' = fwdWinner
                 /\ slotColor' = colorEpoch
                 /\ slotLoc' = "W2"
                 /\ barrierVerdict' = "SLOW_BAD"
            ELSE /\ fwdSlot' = fwdSlot
                 /\ fwdWinner' = fwdWinner
                 /\ slotColor' = colorEpoch
                 /\ slotLoc' = fwdSlot
                 /\ barrierVerdict' = "SLOW_BAD"
    /\ retainCount' = retainCount - 1
    /\ mutRetained' = FALSE
    /\ UNCHANGED <<gcPhase, cycle, colorEpoch, stackEpoch,
                   fwdInstalled, fwdEpoch, fwdDone, srcPageFreed,
                   taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled>>

\* GC Worker W1 copies & CAS-inserts "W1" into forwarding table
WorkerCasForward ==
    /\ gcPhase = "CONC_RELOC"
    /\ fwdInstalled
    /\ ~fwdDone
    /\ ~srcPageFreed
    /\ IF fwdSlot = "EMPTY"
       THEN /\ fwdSlot' = "W1"
            /\ fwdWinner' = IF fwdWinner = "NONE" THEN "W1" ELSE fwdWinner
       ELSE IF BugNonCasForward
            THEN /\ fwdSlot' = "W1"
                 /\ fwdWinner' = fwdWinner
            ELSE /\ fwdSlot' = fwdSlot
                 /\ fwdWinner' = fwdWinner
    /\ UNCHANGED <<gcPhase, cycle, colorEpoch, stackEpoch, slotColor, slotLoc, barrierVerdict,
                   fwdInstalled, fwdEpoch, fwdDone, srcPageFreed, retainCount, mutRetained,
                   taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled>>

\* GC Worker W1 publishes fwdDone (zForwardingMarkDoneAtomic) and drains retainCount -> 0
WorkerMarkDoneAndFree ==
    /\ gcPhase = "CONC_RELOC"
    /\ fwdInstalled
    /\ ~srcPageFreed
    /\ fwdSlot /= "EMPTY"
    /\ (BugEarlyPageFree \/ ~mutRetained)
    /\ fwdDone' = TRUE
    /\ srcPageFreed' = TRUE
    /\ retainCount' = IF mutRetained THEN retainCount - 1 ELSE 0
    /\ UNCHANGED <<gcPhase, cycle, colorEpoch, stackEpoch, slotColor, slotLoc, barrierVerdict,
                   fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, mutRetained,
                   taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled>>

\* Finish relocation cycle: heal/detach forwarding table before returning to IDLE
GcFinishRelocCycle ==
    /\ gcPhase = "CONC_RELOC"
    /\ (~fwdInstalled \/ (srcPageFreed /\ ~mutRetained))
    \* After next mark end, all live slots are healed and forwarding table is detached
    /\ gcPhase' = "IDLE"
    /\ slotColor' = colorEpoch
    /\ slotLoc' = IF fwdInstalled THEN fwdSlot ELSE slotLoc
    /\ fwdInstalled' = IF BugStaleForwardReuse THEN fwdInstalled ELSE FALSE
    /\ fwdSlot' = IF BugStaleForwardReuse THEN fwdSlot ELSE "EMPTY"
    /\ fwdWinner' = IF BugStaleForwardReuse THEN fwdWinner ELSE "NONE"
    /\ fwdDone' = FALSE
    /\ srcPageFreed' = FALSE
    /\ retainCount' = 0
    /\ mutRetained' = FALSE
    /\ barrierVerdict' = "NONE"
    /\ UNCHANGED <<cycle, colorEpoch, stackEpoch,
                   fwdEpoch, taskState, taskWatermark, taskHoldsRoot,
                   stackRootPinned, stackRootDangled>>

Next ==
    \/ GcStartRelocPause1
    \/ GcLeavePause1ToSweep
    \/ WorkerClaimSuspendedStack
    \/ WorkerFinishSuspendedStack
    \/ CarrierDispatchTask
    \/ CarrierParkTask
    \/ TaskToggleRoot
    \/ GcPause2Commit
    \/ GcStartConcReloc
    \/ InlineLoadBarrierFastPath
    \/ InlineLoadBarrierSlowHeal
    \/ MutatorRetainForReloc
    \/ MutatorCasForward
    \/ WorkerCasForward
    \/ WorkerMarkDoneAndFree
    \/ GcFinishRelocCycle

Spec == Init /\ [][Next]_vars

(* ========================================================================== *)
(* Bidirectional Invariants (Soundness + Completeness)                        *)
(* ========================================================================== *)

TypeOK ==
    /\ gcPhase \in Phases
    /\ cycle \in 0..MaxCycles
    /\ colorEpoch \in 0..3
    /\ stackEpoch \in {0, 2, 4}
    /\ slotColor \in 0..3
    /\ slotLoc \in Locs
    /\ barrierVerdict \in Verdicts
    /\ fwdInstalled \in BOOLEAN
    /\ fwdEpoch \in 0..MaxCycles
    /\ fwdSlot \in FwdSlots
    /\ fwdWinner \in Winners
    /\ fwdDone \in BOOLEAN
    /\ srcPageFreed \in BOOLEAN
    /\ retainCount \in 0..2
    /\ mutRetained \in BOOLEAN
    /\ taskState \in TaskStates
    /\ taskWatermark \in 0..5
    /\ taskHoldsRoot \in BOOLEAN
    /\ stackRootPinned \in BOOLEAN
    /\ stackRootDangled \in BOOLEAN

\* Soundness: no bad-colored pointer ever slips through the inline fast path,
\* and a good-colored slot in an active relocated page always names the winning target.
BarrierSoundness ==
    /\ barrierVerdict /= "FAST_BAD_ERR"
    /\ (gcPhase = "CONC_RELOC" /\ fwdInstalled /\ slotColor = colorEpoch /\ fwdWinner /= "NONE")
       => (slotLoc = fwdWinner)

\* Completeness: no good-colored pointer ever triggers a spurious slow-path trap.
BarrierCompleteness ==
    barrierVerdict /= "SLOW_GOOD_ERR"

\* Soundness: lock-free CAS guarantees a unique, immutable forwarding winner.
ForwardingUniqueWinner ==
    fwdWinner /= "NONE" => fwdSlot = fwdWinner

\* Soundness (ABA/Epoch): installed forwarding always belongs to the active cycle,
\* and IDLE has no lingering forwarding entries.
ForwardingEpochFresh ==
    /\ (fwdInstalled => fwdEpoch = cycle)
    /\ (gcPhase = "IDLE" => ~fwdInstalled)

\* Soundness: source page is never freed while retained by any concurrent relocator.
NoPrematurePageFree ==
    srcPageFreed => (fwdDone /\ retainCount = 0 /\ ~mutRetained)

\* Soundness: even/odd TASK_WATERMARK CAS lock enforces mutual exclusion between
\* concurrent stack scanner and carrier dispatch.
SuspendedStackWatermarkMutex ==
    /\ (taskState = "SCANNING" => (taskWatermark % 2 = 1 /\ taskWatermark = stackEpoch + 1))
    /\ (taskState = "RUNNING" => (taskWatermark % 2 = 0 /\ taskWatermark = stackEpoch))

\* Bidirectional StackMap Root Invariant: no suspended CJThread root ever dangles
\* across relocation, and any stack-pinned page is pruned before CONC_RELOC.
StackMapRootPreserved ==
    /\ ~stackRootDangled
    /\ (gcPhase = "CONC_RELOC" /\ stackRootPinned) => ~fwdInstalled

=============================================================================
