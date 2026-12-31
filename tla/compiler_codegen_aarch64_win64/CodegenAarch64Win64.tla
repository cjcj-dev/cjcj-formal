------------------------- MODULE CodegenAarch64Win64 -------------------------
(***************************************************************************)
(* Pure-algorithmic TLA+ specification of cjcj AArch64 (Linux/OHOS/Android *)
(* AAPCS64, Darwin/iOS ARM64) and Windows x64 (Win64 ABI) codegen lowering:*)
(*   1. Return sret reservation (AArch64 dedicated x8 vs Win64 RCX slot 0) *)
(*      and Win64 32-byte home/shadow space.                               *)
(*   2. Parameter classification (HFA/HVA FP regs, Win64 {1,2,4,8}-byte    *)
(*      direct vs indirect caller-copy with no SysV byval, Darwin ARM64    *)
(*      fixed sub-word stack packing vs 8-byte aligned variadic slots).    *)
(*   3. Exception handling landingpad / personality / unwind-scope stack   *)
(*      and cleanup-pad completion without self-reentry.                   *)
(*   4. GC statepoint & write-barrier discipline for AS1 heap ref/VArray   *)
(*      stores vs AS0 plain local stack stores.                            *)
(***************************************************************************)
EXTENDS Integers

CONSTANT Fault

VARIABLES
    target,             \* "aapcs64" | "darwin_arm64" | "win64"
    phase,              \* "init" | "ret_classified" | "params_lowering" |
                        \* "call_emitted" | "unwind_active" |
                        \* "cleanup_running" | "gc_store_done" | "done"
    hasSret,            \* BOOLEAN: indirect aggregate return
    sretInX8,           \* BOOLEAN: sret passed in dedicated x8 (AArch64/Darwin)
    gprUsed,            \* 0..9: GPRs (AArch64/Darwin) or unified reg slots (Win64)
    fprUsed,            \* 0..9: FPRs (AArch64/Darwin) or FP slots within Win64 4
    stackOff,           \* 0..64: outgoing stack argument offset in bytes
    shadowBytes,        \* 0 or 32: Win64 shadow/home space
    paramIdx,           \* 0..3: parameter lowering cursor
    aggKind,            \* "none" | "hfa2" | "indirect_agg" | "direct_pow2"
    usedByVal,          \* BOOLEAN: SysV byval attribute emitted
    copiedIndirect,     \* BOOLEAN: caller-side arg.copy alloca + memcpy emitted
    varargAligned,      \* BOOLEAN: Darwin variadic stack slot 8-byte aligned
    hasPersonality,     \* BOOLEAN: __cj_personality_v0$ attached to function
    hasLandingPad,      \* BOOLEAN: landingpad instruction emitted
    inTryScope,         \* BOOLEAN: CodeGenUnwindBlockScope active on stack
    cleanupTokenLive,   \* BOOLEAN: cleanup token acquired and not yet released
    cleanupSelfInvoke,  \* BOOLEAN: cleanup called invoke back to same pad
    gcStoreKind,        \* "none" | "plain_local" | "heap_ref" | "heap_varray"
    gcBarrierEmitted    \* BOOLEAN: GC write barrier emitted for store

vars == <<
    target, phase, hasSret, sretInX8, gprUsed, fprUsed, stackOff,
    shadowBytes, paramIdx, aggKind, usedByVal, copiedIndirect,
    varargAligned, hasPersonality, hasLandingPad, inTryScope,
    cleanupTokenLive, cleanupSelfInvoke, gcStoreKind, gcBarrierEmitted
>>

Targets == {"aapcs64", "darwin_arm64", "win64"}
Phases == {
    "init", "ret_classified", "params_lowering", "call_emitted",
    "unwind_active", "cleanup_running", "gc_store_done", "done"
}
AggKinds == {"none", "hfa2", "indirect_agg", "direct_pow2"}
StoreKinds == {"none", "plain_local", "heap_ref", "heap_varray"}

AlignUp(val, align) == ((val + align - 1) \div align) * align

TypeOK ==
    /\ target \in Targets
    /\ phase \in Phases
    /\ hasSret \in BOOLEAN
    /\ sretInX8 \in BOOLEAN
    /\ gprUsed \in 0..9
    /\ fprUsed \in 0..9
    /\ stackOff \in 0..64
    /\ shadowBytes \in {0, 32}
    /\ paramIdx \in 0..3
    /\ aggKind \in AggKinds
    /\ usedByVal \in BOOLEAN
    /\ copiedIndirect \in BOOLEAN
    /\ varargAligned \in BOOLEAN
    /\ hasPersonality \in BOOLEAN
    /\ hasLandingPad \in BOOLEAN
    /\ inTryScope \in BOOLEAN
    /\ cleanupTokenLive \in BOOLEAN
    /\ cleanupSelfInvoke \in BOOLEAN
    /\ gcStoreKind \in StoreKinds
    /\ gcBarrierEmitted \in BOOLEAN

Init ==
    /\ target \in Targets
    /\ phase = "init"
    /\ hasSret \in BOOLEAN
    /\ sretInX8 = FALSE
    /\ gprUsed = 0
    /\ fprUsed = 0
    /\ stackOff = 0
    /\ shadowBytes = 0
    /\ paramIdx = 0
    /\ aggKind = "none"
    /\ usedByVal = FALSE
    /\ copiedIndirect = FALSE
    /\ varargAligned = TRUE
    /\ hasPersonality = FALSE
    /\ hasLandingPad = FALSE
    /\ inTryScope = FALSE
    /\ cleanupTokenLive = FALSE
    /\ cleanupSelfInvoke = FALSE
    /\ gcStoreKind = "none"
    /\ gcBarrierEmitted = FALSE

\* Step 1: Classify return type and reserve sret + Win64 shadow space.
ClassifyReturn ==
    /\ phase = "init"
    /\ phase' = "ret_classified"
    /\ shadowBytes' = IF target = "win64" THEN 32 ELSE 0
    /\ IF hasSret THEN
           IF target = "win64" THEN
               /\ sretInX8' = FALSE
               /\ gprUsed' = 1
           ELSE IF Fault = "aarch64_sret_takes_gpr" THEN
               /\ sretInX8' = FALSE
               /\ gprUsed' = 1
           ELSE
               /\ sretInX8' = TRUE
               /\ gprUsed' = 0
       ELSE
           /\ sretInX8' = FALSE
           /\ gprUsed' = 0
    /\ UNCHANGED <<
        target, hasSret, fprUsed, stackOff, paramIdx, aggKind,
        usedByVal, copiedIndirect, varargAligned, hasPersonality,
        hasLandingPad, inTryScope, cleanupTokenLive, cleanupSelfInvoke,
        gcStoreKind, gcBarrierEmitted >>

\* Step 2a: Lower parameter 0 (aggregate: HFA2, indirect aggregate, or 8B direct).
LowerParamAgg ==
    /\ phase = "ret_classified"
    /\ paramIdx = 0
    /\ \E kind \in {"hfa2", "indirect_agg", "direct_pow2"} :
        /\ aggKind' = kind
        /\ paramIdx' = 1
        /\ phase' = "params_lowering"
        /\ IF kind = "hfa2" THEN
               IF target = "win64" THEN
                   \* 16-byte struct on Win64 is indirect caller-copy, 1 unified slot.
                   /\ gprUsed' = gprUsed + 1
                   /\ fprUsed' = fprUsed
                   /\ IF Fault = "win64_byval_no_copy" THEN
                          /\ usedByVal' = TRUE
                          /\ copiedIndirect' = FALSE
                      ELSE
                          /\ usedByVal' = FALSE
                          /\ copiedIndirect' = TRUE
               ELSE
                   \* AAPCS64 / Darwin ARM64: 2x Float64 HFA takes 2 FPRs atomically.
                   /\ gprUsed' = gprUsed
                   /\ fprUsed' = fprUsed + 2
                   /\ usedByVal' = FALSE
                   /\ copiedIndirect' = FALSE
           ELSE IF kind = "indirect_agg" THEN
               \* Indirect aggregate (>16B on AArch64/Darwin or non-pow2 like 3B on Win64).
               /\ gprUsed' = gprUsed + 1
               /\ fprUsed' = fprUsed
               /\ IF target = "win64" /\ Fault = "win64_byval_no_copy" THEN
                      /\ usedByVal' = TRUE
                      /\ copiedIndirect' = FALSE
                  ELSE
                      /\ usedByVal' = FALSE
                      /\ copiedIndirect' = TRUE
           ELSE
               \* Direct 8-byte struct (i64) in 1 GPR/unified slot.
               /\ gprUsed' = gprUsed + 1
               /\ fprUsed' = fprUsed
               /\ usedByVal' = FALSE
               /\ copiedIndirect' = FALSE
    /\ UNCHANGED <<
        target, hasSret, sretInX8, stackOff, shadowBytes, varargAligned,
        hasPersonality, hasLandingPad, inTryScope, cleanupTokenLive,
        cleanupSelfInvoke, gcStoreKind, gcBarrierEmitted >>

\* Step 2b: Lower parameter 1 (fixed narrow scalar i8 on outgoing stack).
LowerParamFixedSubWord ==
    /\ phase = "params_lowering"
    /\ paramIdx = 1
    /\ paramIdx' = 2
    \* Darwin ARM64 packs fixed sub-word scalars on the stack by natural align (1B).
    \* Linux/OHOS/Android AAPCS64 and Win64 allocate minimum 8-byte stack slots.
    /\ stackOff' = IF target = "darwin_arm64" THEN stackOff + 1 ELSE stackOff + 8
    /\ UNCHANGED <<
        target, phase, hasSret, sretInX8, gprUsed, fprUsed, shadowBytes,
        aggKind, usedByVal, copiedIndirect, varargAligned, hasPersonality,
        hasLandingPad, inTryScope, cleanupTokenLive, cleanupSelfInvoke,
        gcStoreKind, gcBarrierEmitted >>

\* Step 2c: Lower parameter 2 (variadic promoted i32 on outgoing stack).
LowerParamVararg ==
    /\ phase = "params_lowering"
    /\ paramIdx = 2
    /\ paramIdx' = 3
    /\ phase' = "call_emitted"
    /\ IF target = "darwin_arm64" THEN
           IF Fault = "darwin_vararg_packed" THEN
               /\ stackOff' = AlignUp(stackOff, 4) + 4
               /\ varargAligned' = FALSE
           ELSE
               /\ stackOff' = AlignUp(stackOff, 8) + 8
               /\ varargAligned' = TRUE
       ELSE
           /\ stackOff' = AlignUp(stackOff, 8) + 8
           /\ varargAligned' = TRUE
    /\ UNCHANGED <<
        target, hasSret, sretInX8, gprUsed, fprUsed, shadowBytes,
        aggKind, usedByVal, copiedIndirect, hasPersonality,
        hasLandingPad, inTryScope, cleanupTokenLive, cleanupSelfInvoke,
        gcStoreKind, gcBarrierEmitted >>

\* Step 3a: Normal non-throwing path skips landingpad directly to cleanup_running.
CallNormalPath ==
    /\ phase = "call_emitted"
    /\ phase' = "cleanup_running"
    /\ inTryScope' = FALSE
    /\ cleanupTokenLive' = FALSE
    /\ UNCHANGED <<
        target, hasSret, sretInX8, gprUsed, fprUsed, stackOff, shadowBytes,
        paramIdx, aggKind, usedByVal, copiedIndirect, varargAligned,
        hasPersonality, hasLandingPad, cleanupSelfInvoke, gcStoreKind,
        gcBarrierEmitted >>

\* Step 3b: Throwing invoke inside try scope transfers control to landingpad.
InvokeUnwindPath ==
    /\ phase = "call_emitted"
    /\ phase' = "unwind_active"
    /\ inTryScope' = TRUE
    /\ cleanupTokenLive' = TRUE
    /\ hasLandingPad' = TRUE
    /\ hasPersonality' = (Fault /= "lpad_no_personality")
    /\ UNCHANGED <<
        target, hasSret, sretInX8, gprUsed, fprUsed, stackOff, shadowBytes,
        paramIdx, aggKind, usedByVal, copiedIndirect, varargAligned,
        cleanupSelfInvoke, gcStoreKind, gcBarrierEmitted >>

\* Step 4: Execute cleanup landingpad (pop unwind scope before noexcept fail call, then resume).
RunCleanupPad ==
    /\ phase = "unwind_active"
    /\ phase' = "cleanup_running"
    /\ IF Fault = "cleanup_self_unwind" THEN
           /\ inTryScope' = TRUE
           /\ cleanupSelfInvoke' = TRUE
           /\ cleanupTokenLive' = TRUE
       ELSE
           /\ inTryScope' = FALSE
           /\ cleanupSelfInvoke' = FALSE
           /\ cleanupTokenLive' = FALSE
    /\ UNCHANGED <<
        target, hasSret, sretInX8, gprUsed, fprUsed, stackOff, shadowBytes,
        paramIdx, aggKind, usedByVal, copiedIndirect, varargAligned,
        hasPersonality, hasLandingPad, gcStoreKind, gcBarrierEmitted >>

\* Step 5: Emit a reference or VArray store and check GC write-barrier discipline.
EmitGCStore ==
    /\ phase = "cleanup_running"
    /\ \E kind \in {"plain_local", "heap_ref", "heap_varray"} :
        /\ gcStoreKind' = kind
        /\ phase' = "gc_store_done"
        /\ IF kind = "plain_local" THEN
               gcBarrierEmitted' = FALSE
           ELSE IF kind = "heap_ref" THEN
               gcBarrierEmitted' = TRUE
           ELSE
               \* heap_varray: models CreateVArrayStore single-GEP barrier discipline
               gcBarrierEmitted' = (Fault /= "drop_heap_barrier")
    /\ UNCHANGED <<
        target, hasSret, sretInX8, gprUsed, fprUsed, stackOff, shadowBytes,
        paramIdx, aggKind, usedByVal, copiedIndirect, varargAligned,
        hasPersonality, hasLandingPad, inTryScope, cleanupTokenLive,
        cleanupSelfInvoke >>

\* Step 6: Complete function lowering.
Finish ==
    /\ phase = "gc_store_done"
    /\ phase' = "done"
    /\ UNCHANGED <<
        target, hasSret, sretInX8, gprUsed, fprUsed, stackOff, shadowBytes,
        paramIdx, aggKind, usedByVal, copiedIndirect, varargAligned,
        hasPersonality, hasLandingPad, inTryScope, cleanupTokenLive,
        cleanupSelfInvoke, gcStoreKind, gcBarrierEmitted >>

Stutter ==
    /\ phase = "done"
    /\ UNCHANGED vars

Next ==
    \/ ClassifyReturn
    \/ LowerParamAgg
    \/ LowerParamFixedSubWord
    \/ LowerParamVararg
    \/ CallNormalPath
    \/ InvokeUnwindPath
    \/ RunCleanupPad
    \/ EmitGCStore
    \/ Finish
    \/ Stutter

Spec == Init /\ [][Next]_vars

(***************************************************************************)
(* Safety Invariants                                                       *)
(***************************************************************************)

InvRegSlotBounds ==
    /\ (target \in {"aapcs64", "darwin_arm64"} =>
            gprUsed <= 8 /\ fprUsed <= 8 /\ shadowBytes = 0)
    /\ (target = "win64" =>
            gprUsed + fprUsed <= 4 /\ (phase /= "init" => shadowBytes = 32))
    /\ ((phase /= "init" /\ hasSret /\ target \in {"aapcs64", "darwin_arm64"}) =>
            sretInX8 /\ (paramIdx = 0 => gprUsed = 0))
    /\ ((phase /= "init" /\ hasSret /\ target = "win64") =>
            ~sretInX8 /\ gprUsed >= 1)

InvWin64IndirectNoByVal ==
    /\ ~usedByVal
    /\ ((target = "win64" /\ aggKind \in {"hfa2", "indirect_agg"}) => copiedIndirect)
    /\ ((target \in {"aapcs64", "darwin_arm64"} /\ aggKind = "indirect_agg") => copiedIndirect)

InvDarwinVarargAlignment ==
    /\ (target = "darwin_arm64" => varargAligned)
    /\ ((target = "darwin_arm64" /\ paramIdx = 3) => (stackOff % 8 = 0))

InvLandingPadPersonality ==
    hasLandingPad => hasPersonality

InvCleanupCompleteness ==
    /\ ~cleanupSelfInvoke
    /\ (phase \in {"cleanup_running", "gc_store_done", "done"} =>
            ~cleanupTokenLive /\ ~inTryScope)

InvGCBarrierSoundness ==
    /\ (gcStoreKind \in {"heap_ref", "heap_varray"} => gcBarrierEmitted)
    /\ (gcStoreKind = "plain_local" => ~gcBarrierEmitted)

=============================================================================
