---------------------------- MODULE ChirBchirEval ----------------------------
(*
 * Pure-algorithmic TLA+ specification of the cjcj CHIR binary serialization /
 * deserialization pipeline (ChirArenaSerializer / ChirArenaDeserializer /
 * WireDirectory) feeding into the BCHIR const-eval bytecode interpreter
 * (BCHIRInterpreter / InterpreterStack / InterpreterEnv / InterpreterArena).
 *
 * Models:
 *   1. CR01 header/directory framing, structural type acyclicity, and 1-based
 *      symbol/type/block ID bounds checking before evaluation begins.
 *   2. Stack/frame/envBP discipline across APPLY/INVOKE/RETURN and
 *      in-frame vs cross-frame exception unwinding (RAISE / TryDispatchBuiltinException).
 *   3. Monotonic step-limit (fuel) termination and recursion depth bounds.
 *   4. Heap/arena allocation and exception-object handoff (GET_EXCEPTION).
 *)
EXTENDS Integers, Sequences, TLC

CONSTANTS
    MaxDepth,      \* Bounded call stack depth (models MAX_CALL_DEPTH)
    MaxSteps,      \* Bounded step budget (models MAX_STEPS)
    MaxArgDepth,   \* Abstract bound on operand stack depth
    MaxHeap,       \* Abstract bound on arena allocations
    Fault          \* "none" or injected fault name for negative control

VARIABLES
    serPhase,      \* "idle" | "verified" | "decoded" | "rejected"
    serHeaderOk,   \* CR01 magic + size >= 12 + root offset verified
    serDirLenMatch,\* tags.size == offsets.size for all 4 union directories
    serTypeCycle,  \* Whether a structural type cycle exists in wire input
    serRefsInBounds,\* Whether all wire IDs (T/D/F/G/entryBlock) are in bounds
    status,        \* "idle" | "running" | "done" | "exc_abort" | "fuel_limit" | "depth_limit"
    argDepth,      \* Current operand stack depth (InterpreterStack.ArgsSize)
    ctrlStack,     \* Seq of [argBase |-> Int, envBase |-> Int, hasHandler |-> BOOLEAN]
    envBP,         \* Current InterpreterEnv basePointer
    localCount,    \* Current InterpreterEnv localValues.size
    steps,         \* Step counter checked against MaxSteps
    totalSteps,    \* Ghost monotonic count of executed steps (detects fuel resets)
    excPending,    \* Whether currentException is Some(...)
    heapCount      \* Allocated arena entries (InterpreterArena.values.size)

vars == <<serPhase, serHeaderOk, serDirLenMatch, serTypeCycle, serRefsInBounds,
          status, argDepth, ctrlStack, envBP, localCount, steps, totalSteps,
          excPending, heapCount>>

-----------------------------------------------------------------------------
(* Helper operators *)

TopArgBase ==
    IF Len(ctrlStack) = 0 THEN 0 ELSE ctrlStack[Len(ctrlStack)].argBase

\* Index of nearest enclosing frame with hasHandler = TRUE, or 0 if none.
RECURSIVE FindHandler(_)
FindHandler(s) ==
    IF Len(s) = 0 THEN 0
    ELSE IF s[Len(s)].hasHandler THEN Len(s)
    ELSE FindHandler(SubSeq(s, 1, Len(s) - 1))

\* Exact localCount after LIFO RestoreStackFrameTo across popped frames down to idx.
RestoredLocalCount(idx) ==
    IF idx = Len(ctrlStack) THEN envBP
    ELSE ctrlStack[idx + 1].envBase

-----------------------------------------------------------------------------
(* Initial state *)

Init ==
    /\ serPhase = "idle"
    /\ serHeaderOk = FALSE
    /\ serDirLenMatch = FALSE
    /\ serTypeCycle = FALSE
    /\ serRefsInBounds = FALSE
    /\ status = "idle"
    /\ argDepth = 0
    /\ ctrlStack = <<>>
    /\ envBP = 0
    /\ localCount = 1         \* Root FRAME allocates 1 local slot
    /\ steps = 0
    /\ totalSteps = 0
    /\ excPending = FALSE
    /\ heapCount = 0

-----------------------------------------------------------------------------
(* Phase 1-2: CR01 serialization / deserialization framing *)

SerVerify(headerOk, dirOk, hasCycle, refsOk) ==
    /\ serPhase = "idle"
    /\ serHeaderOk' = headerOk
    /\ serDirLenMatch' = dirOk
    /\ serTypeCycle' = hasCycle
    /\ serRefsInBounds' = refsOk
    /\ serPhase' = IF headerOk /\ dirOk THEN "verified" ELSE "rejected"
    /\ UNCHANGED <<status, argDepth, ctrlStack, envBP, localCount, steps, totalSteps,
                   excPending, heapCount>>

SerDecode ==
    /\ serPhase = "verified"
    /\ LET cyclePass == (~serTypeCycle) \/ (Fault = "ser_cycle_accept")
           refsPass  == serRefsInBounds \/ (Fault = "ser_oob_ref")
       IN IF cyclePass /\ refsPass
          THEN /\ serPhase' = "decoded"
               /\ status' = "running"
          ELSE /\ serPhase' = "rejected"
               /\ status' = "idle"
    /\ UNCHANGED <<serHeaderOk, serDirLenMatch, serTypeCycle, serRefsInBounds,
                   argDepth, ctrlStack, envBP, localCount, steps, totalSteps,
                   excPending, heapCount>>

-----------------------------------------------------------------------------
(* Phase 3: BCHIR interpreter transitions *)

FuelExceeded ==
    /\ status = "running"
    /\ steps >= MaxSteps
    /\ status' = "fuel_limit"
    /\ UNCHANGED <<serPhase, serHeaderOk, serDirLenMatch, serTypeCycle, serRefsInBounds,
                   argDepth, ctrlStack, envBP, localCount, steps, totalSteps,
                   excPending, heapCount>>

ConsumeStep ==
    /\ status = "running"
    /\ steps < MaxSteps
    /\ steps' = steps + 1
    /\ totalSteps' = totalSteps + 1

PushConst ==
    /\ ConsumeStep
    /\ ~excPending
    /\ argDepth < MaxArgDepth
    /\ argDepth' = argDepth + 1
    /\ UNCHANGED <<serPhase, serHeaderOk, serDirLenMatch, serTypeCycle, serRefsInBounds,
                   status, ctrlStack, envBP, localCount, excPending, heapCount>>

AllocHeap ==
    /\ ConsumeStep
    /\ ~excPending
    /\ heapCount < MaxHeap
    /\ argDepth < MaxArgDepth
    /\ heapCount' = heapCount + 1
    /\ argDepth' = argDepth + 1
    /\ UNCHANGED <<serPhase, serHeaderOk, serDirLenMatch, serTypeCycle, serRefsInBounds,
                   status, ctrlStack, envBP, localCount, excPending>>

EnterCall(hasHandler) ==
    /\ ConsumeStep
    /\ ~excPending
    /\ argDepth > TopArgBase
    /\ IF Len(ctrlStack) >= MaxDepth /\ Fault /= "depth_bypass"
       THEN /\ status' = "depth_limit"
            /\ UNCHANGED <<argDepth, ctrlStack, envBP, localCount, excPending, heapCount>>
       ELSE /\ Len(ctrlStack) <= MaxDepth
            /\ ctrlStack' = Append(ctrlStack,
                                   [argBase |-> argDepth - 1,
                                    envBase |-> envBP,
                                    hasHandler |-> hasHandler])
            /\ envBP' = localCount
            /\ localCount' = localCount + 1
            /\ UNCHANGED <<status, argDepth, excPending, heapCount>>
    /\ UNCHANGED <<serPhase, serHeaderOk, serDirLenMatch, serTypeCycle, serRefsInBounds>>

ReturnFrame ==
    /\ status = "running"
    /\ ~excPending
    /\ steps < MaxSteps
    /\ argDepth > TopArgBase
    /\ totalSteps' = totalSteps + 1
    /\ IF Len(ctrlStack) = 0
       THEN /\ status' = "done"
            /\ steps' = steps + 1
            /\ UNCHANGED <<argDepth, ctrlStack, envBP, localCount, excPending, heapCount>>
       ELSE LET frame == ctrlStack[Len(ctrlStack)]
                rest  == SubSeq(ctrlStack, 1, Len(ctrlStack) - 1)
            IN /\ ctrlStack' = rest
               /\ envBP' = frame.envBase
               /\ localCount' = envBP
               /\ argDepth' = frame.argBase + 1
               /\ steps' = IF Fault = "fuel_reset" /\ Len(rest) = 0
                           THEN 0
                           ELSE steps + 1
               /\ UNCHANGED <<status, excPending, heapCount>>
    /\ UNCHANGED <<serPhase, serHeaderOk, serDirLenMatch, serTypeCycle, serRefsInBounds>>

\* Normal binary op (add/sub/mul/div/shift/cmp) pops 2 and pushes 1.
BinOpSuccess ==
    /\ ConsumeStep
    /\ ~excPending
    /\ argDepth >= TopArgBase + 2
    /\ argDepth' = argDepth - 1
    /\ UNCHANGED <<serPhase, serHeaderOk, serDirLenMatch, serTypeCycle, serRefsInBounds,
                   status, ctrlStack, envBP, localCount, excPending, heapCount>>

BinOpOrFault(inFrameHandler) ==
    /\ ConsumeStep
    /\ ~excPending
    /\ argDepth >= TopArgBase + 2
    /\ IF inFrameHandler
       THEN /\ argDepth' = argDepth - 2
            /\ excPending' = TRUE
            /\ UNCHANGED <<status, ctrlStack, envBP, localCount, heapCount>>
       ELSE LET idx == FindHandler(ctrlStack)
            IN IF idx = 0
               THEN /\ status' = "exc_abort"
                    /\ ctrlStack' = <<>>
                    /\ envBP' = 0
                    /\ localCount' = 1
                    /\ argDepth' = 0
                    /\ excPending' = FALSE
                    /\ UNCHANGED heapCount
               ELSE LET frame == ctrlStack[idx]
                    IN /\ ctrlStack' = SubSeq(ctrlStack, 1, idx - 1)
                       /\ envBP' = frame.envBase
                       /\ localCount' = IF Fault = "unwind_skip_restore"
                                        THEN localCount
                                        ELSE RestoredLocalCount(idx)
                       /\ argDepth' = frame.argBase
                       /\ excPending' = TRUE
                       /\ UNCHANGED <<status, heapCount>>
    /\ UNCHANGED <<serPhase, serHeaderOk, serDirLenMatch, serTypeCycle, serRefsInBounds>>

RaiseExplicit ==
    /\ ConsumeStep
    /\ ~excPending
    /\ argDepth > TopArgBase
    /\ LET idx == FindHandler(ctrlStack)
       IN IF idx = 0
          THEN /\ status' = "exc_abort"
               /\ ctrlStack' = <<>>
               /\ envBP' = 0
               /\ localCount' = 1
               /\ argDepth' = 0
               /\ excPending' = FALSE
               /\ UNCHANGED heapCount
          ELSE LET frame == ctrlStack[idx]
               IN /\ ctrlStack' = SubSeq(ctrlStack, 1, idx - 1)
                  /\ envBP' = frame.envBase
                  /\ localCount' = IF Fault = "unwind_skip_restore"
                                   THEN localCount
                                   ELSE RestoredLocalCount(idx)
                  /\ argDepth' = frame.argBase
                  /\ excPending' = TRUE
                  /\ UNCHANGED <<status, heapCount>>
    /\ UNCHANGED <<serPhase, serHeaderOk, serDirLenMatch, serTypeCycle, serRefsInBounds>>

GetException ==
    /\ ConsumeStep
    /\ excPending
    /\ argDepth < MaxArgDepth
    /\ argDepth' = argDepth + 1
    /\ excPending' = FALSE
    /\ UNCHANGED <<serPhase, serHeaderOk, serDirLenMatch, serTypeCycle, serRefsInBounds,
                   status, ctrlStack, envBP, localCount, heapCount>>

-----------------------------------------------------------------------------
Terminated ==
    /\ (serPhase = "rejected" \/ status \in {"done", "exc_abort", "fuel_limit", "depth_limit"})
    /\ UNCHANGED vars

Next ==
    \/ \E h, d, c, r \in BOOLEAN : SerVerify(h, d, c, r)
    \/ SerDecode
    \/ FuelExceeded
    \/ PushConst
    \/ AllocHeap
    \/ \E h \in BOOLEAN : EnterCall(h)
    \/ ReturnFrame
    \/ BinOpSuccess
    \/ \E h \in BOOLEAN : BinOpOrFault(h)
    \/ RaiseExplicit
    \/ GetException
    \/ Terminated

Spec == Init /\ [][Next]_vars

-----------------------------------------------------------------------------
(* Safety invariants *)

TypeOK ==
    /\ serPhase \in {"idle", "verified", "decoded", "rejected"}
    /\ status \in {"idle", "running", "done", "exc_abort", "fuel_limit", "depth_limit"}
    /\ argDepth \in 0..MaxArgDepth
    /\ envBP \in 0..(MaxDepth + 2)
    /\ localCount \in 1..(MaxDepth + 2)
    /\ steps \in 0..MaxSteps
    /\ totalSteps \in 0..(MaxSteps + 4)
    /\ excPending \in BOOLEAN
    /\ heapCount \in 0..MaxHeap

StackAndFrameInv ==
    /\ argDepth >= TopArgBase
    /\ envBP < localCount
    /\ Len(ctrlStack) = 0 => (envBP = 0 /\ localCount = 1)
    /\ Len(ctrlStack) > 0 =>
         /\ \A i \in 1..Len(ctrlStack) :
              /\ ctrlStack[i].argBase >= 0
              /\ ctrlStack[i].envBase >= 0
              /\ ctrlStack[i].envBase < envBP
         /\ \A i \in 1..(Len(ctrlStack) - 1) :
              /\ ctrlStack[i].argBase <= ctrlStack[i + 1].argBase
              /\ ctrlStack[i].envBase < ctrlStack[i + 1].envBase
         /\ localCount = Len(ctrlStack) + 1

CallDepthBounded ==
    Len(ctrlStack) <= MaxDepth

FuelSoundness ==
    /\ steps <= MaxSteps
    /\ totalSteps <= MaxSteps
    /\ steps = totalSteps

ExceptionStateInv ==
    excPending => status \in {"running", "fuel_limit"}

SerDecodeSoundness ==
    /\ (serPhase = "decoded") =>
         /\ serHeaderOk
         /\ serDirLenMatch
         /\ ~serTypeCycle
         /\ serRefsInBounds
    /\ (status /= "idle") => (serPhase = "decoded")

Safety ==
    /\ TypeOK
    /\ StackAndFrameInv
    /\ CallDepthBounded
    /\ FuelSoundness
    /\ ExceptionStateInv
    /\ SerDecodeSoundness

=============================================================================
