# Wave 36 BCHIR and lowering findings

Each witness is a separate Z3 SAT query on the source behavior. Run `python3 findings.py` to replay and check this document. These queries do not count toward the paired proof total. The listed inputs are concrete local states, with counts in cells or elements. Unless stated otherwise, reachability from a well-typed Cangjie program has not been established. In particular, malformed definitions and manual interpreter API calls are separate from ordinary compiler output.

## BCHIR interpreter, storage and linker

### 1. Negative trim depth can stall the stack loop

`packages/chir/src/bchir/InterpreterStack.cj:66` in `InterpreterStack.ArgsRemoveAfter` and `packages/chir/src/bchir/InterpreterStack.cj:41` in `InterpreterStack.ArgsPopBack`.

The public trim helper can repeat forever on an empty stack. The checked call-entry path saves nonnegative depths, so this witness concerns the helper API.

Z3 SAT with `height=0, count=-1, next_height=0, loop_guard=True`.

**Recommended fix**  Reject a negative depth before entering the loop.

### 2. A short stack silently changes aggregate arity

`packages/chir/src/bchir/BCHIRInterpreter.cj:106` in `BCHIRInterpreter.Run` and `packages/chir/src/bchir/InterpreterStack.cj:49` in `InterpreterStack.ArgsPop`.

TUPLE accepts a partial pop. ARRAY, VARRAY and raw-array-literal allocation use the same truncating helper. Empty scalar pops also produce an invalid value instead of a stack error.

Z3 SAT with `height=1, count=2, tuple_length=1`.

**Recommended fix**  Check nonnegative arity and available operands before consuming any values. Fail the instruction on underflow.

### 3. A missing branch condition silently selects false

`packages/chir/src/bchir/BCHIRInterpreter.cj:224` in `BCHIRInterpreter.Run` and `packages/chir/src/bchir/InterpreterStack.cj:32` in `InterpreterStack.ArgsPopIVal` and `packages/chir/src/bchir/InterpreterValueUtils.cj:100` in `IValUtils.IsTruthy`.

BRANCH consumes an invalid sentinel from an empty stack. IsTruthy maps it to false and control transfers through the false operand.

Z3 SAT with `height=0, pc=0, size=3, selected_operand=2`.

**Recommended fix**  Require a present, valid condition before choosing a successor.

### 4. An in-range opcode does not guarantee its operand span

`packages/chir/src/bchir/BCHIRInterpreter.cj:63` in `BCHIRInterpreter.Run` and `packages/chir/src/bchir/BCHIR.cj:57` in `BCHIRDefinition.Get8Bytes` and `packages/chir/src/bchir/BCHIR.cj:52` in `BCHIRDefinition.Get`.

An INT64 with one payload cell reaches the second indexed read. The bytecode accessors use CJC_ASSERT, which aborts in debug and discards the condition in release (`packages/utils/src/CheckUtils.cj:18` and `packages/utils/src/CheckUtils.cj:25`). Neither path reports a BCHIR decoding error. The same assumption affects single-cell reads and linker traversal.

Z3 SAT with `pc=0, size=2, last_read=2`.

**Recommended fix**  Validate the full fixed and variable instruction spans with checked arithmetic before decoding or linking.

### 5. Switch size arithmetic exceeds the cell domain

`packages/chir/src/bchir/BCHIRInterpreter.cj:1163` in `BCHIRInterpreter.InterpretSwitchWithType` and `packages/chir/src/bchir/BCHIRLinker.cj:322` in `BCHIRLinker.GetLinkedInstructionSize`.

The negative-count check admits positive counts whose key vector cannot fit in Int64. The linker also forms a linear size before checking the remaining cells.

Z3 SAT with `pc=0, count=4611686018427387904, mathematical_default_index=9223372036854775811`.

**Recommended fix**  Require a complete header and bound count by the remaining payload divided by three before multiplying.

### 6. Invalid path lengths can stop linker progress

`packages/chir/src/bchir/BCHIRLinker.cj:331` in `BCHIRLinker.GetLinkedInstructionSize` and `packages/chir/src/bchir/BCHIRLinker.cj:216` in `BCHIRLinker.TraverseAndLink` and `packages/chir/src/bchir/BCHIRInterpreter.cj:281` in `BCHIRInterpreter.Run`.

GETREF, STOREINREF and FIELD_TPL share this stride. The copy loop skips the negative-length payload and traversal can repeat the same opcode. Negative SYSCALL and CAPPLY counts similarly invalidate their strides.

Z3 SAT with `pc=0, size=2, count=-2, next_pc=0`.

**Recommended fix**  Reject negative lengths and require a strictly increasing next index within the definition.

### 7. A jump outside code can return a stale true value

`packages/chir/src/bchir/BCHIRInterpreter.cj:58` in `BCHIRInterpreter.Run` and `packages/chir/src/bchir/BCHIRInterpreter.cj:487` in `BCHIRInterpreter.Run` and `packages/chir/src/opt/ArenaConstEval.cj:119` in `ArenaConstEval.EvaluateInitializers`.

With expectsReturn enabled, BOOL true followed by a bad JUMP bypasses the intended terminal BOOL true and EXIT. A clean Boolean result alone cannot establish that the initializer sequence completed. This is a local linked-code state.

Z3 SAT with `size=7, pc=2, target=8, height=1, fallthrough_success=True`.

**Recommended fix**  Validate all control targets and require the designated completion PC before committing initializer results.

### 8. Interpreter reuse retains abandoned call frames

`packages/chir/src/bchir/BCHIRInterpreter.cj:43` in `BCHIRInterpreter.Run` and `packages/chir/src/bchir/BCHIRInterpreter.cj:517` in `BCHIRInterpreter.EnterCall` and `packages/chir/src/bchir/BCHIRInterpreter.cj:477` in `BCHIRInterpreter.Run`.

A nested interpreter failure can return IException directly. A second Run on the same object clears arguments but retains control frames and locals. A later RETURN can resume an earlier invocation. ArenaConstEval constructs a fresh interpreter for each sequence.

Z3 SAT with `depth=0, depth_at_restart=1`.

**Recommended fix**  Reset per-run control, environment and error state, or enforce single use explicitly.

### 9. Negative local offsets alias caller slots

`packages/chir/src/bchir/InterpreterEnv.cj:19` in `InterpreterEnv.SetLocal` and `packages/chir/src/bchir/InterpreterEnv.cj:46` in `InterpreterEnv.GetLocal`.

Both paths validate the absolute slot. A malformed local operand can select a slot below the active base pointer.

Z3 SAT with `bp=1, index=-1, size=2, resolved_slot=0`.

**Recommended fix**  Reject negative frame-relative indices before checked addition and constrain accesses to the declared frame.

### 10. Frame restoration accepts a base above the retained storage

`packages/chir/src/bchir/InterpreterEnv.cj:69` in `InterpreterEnv.RestoreStackFrameTo` and `packages/chir/src/bchir/InterpreterEnv.cj:75` in `InterpreterEnv.RestoreStackFrameTo`.

An invalid saved base passes the pre-trim length check and lies beyond the post-trim size. Valid nested calls save monotone bases.

Z3 SAT with `bp=1, size=2, target=2, retained_length=1`.

**Recommended fix**  Require the saved base to be at most the current base before removing locals.

### 11. Array path minus one reaches the length header

`packages/chir/src/bchir/BCHIRInterpreter.cj:892` in `BCHIRInterpreter.PathElementIndex` and `packages/chir/src/bchir/BCHIRInterpreter.cj:857` in `BCHIRInterpreter.ReadValuePath` and `packages/chir/src/bchir/BCHIRInterpreter.cj:883` in `BCHIRInterpreter.WriteValuePath` and `packages/chir/src/bchir/BCHIRInterpreter.cj:1074` in `BCHIRInterpreter.InterpretArrayGetUnchecked`.

For header-prefixed arrays the path conversion shifts before validating. Both read and write paths accept slot zero. The unchecked intrinsic has the same behavior if its caller violates the index precondition.

Z3 SAT with `index=-1, size=2, physical_slot=0`.

**Recommended fix**  Validate the logical element index against the payload length before adding one. Route intentional header access through a distinct operation.

### 12. One-past arithmetic overflows before resizing

`packages/chir/src/bchir/InterpreterEnv.cj:40` in `InterpreterEnv.SetGlobal` and `packages/chir/src/bchir/InterpreterEnv.cj:23` in `InterpreterEnv.SetLocal` and `packages/chir/src/bchir/BCHIRInterpreter.cj:994` in `BCHIRInterpreter.RawArrayInitByValue` and `packages/chir/src/bchir/BCHIR.cj:57` in `BCHIRDefinition.Get8Bytes`.

A nonnegative maximal Int64 passes the sign guard. Array length checks and two-cell reads also form the successor before establishing representability.

Z3 SAT with `index=9223372036854775807, required_size=9223372036854775808`.

**Recommended fix**  Bound sizes by capacity before incrementing and use checked index arithmetic throughout.

### 13. Allocation work can exceed remaining evaluation fuel

`packages/chir/src/bchir/BCHIRInterpreter.cj:169` in `BCHIRInterpreter.Run` and `packages/chir/src/bchir/BCHIRInterpreter.cj:181` in `BCHIRInterpreter.Run` and `packages/chir/src/bchir/InterpreterEnv.cj:30` in `InterpreterEnv.AllocateLocalVarsForFrame` and `packages/chir/src/bchir/InterpreterEnv.cj:40` in `InterpreterEnv.SetGlobal`.

Unlike raw-array allocation, struct, class and FRAME loops do not charge element work. Sparse local or global writes can also grow storage without a charge. The dispatch limit alone bounds neither allocation work nor total memory.

Z3 SAT with `steps=999999, count=2, remaining_after_dispatch=0, loop_iterations=2`.

**Recommended fix**  Charge checked growth before entering allocation loops, including sparse writes, and reject negative field counts.

### 14. Unmapped pool indices can acquire unrelated meanings

`packages/chir/src/bchir/BCHIRLinker.cj:470` in `BCHIRLinker.MapIndex` and `packages/chir/src/bchir/BCHIRLinker.cj:234` in `BCHIRLinker.LinkInstructionArguments` and `packages/chir/src/bchir/BCHIR.cj:307` in `BCHIR.GetString`.

With an empty local pool and one previously linked string, the fallback resolves an invalid local reference to the other pool. An index still out of range becomes the empty string. Type and file mappings also use MapIndex.

Z3 SAT with `index=0, size=0, count=1, linked_index=0`.

**Recommended fix**  Return a checked mapping result and reject unmapped mandatory operands. Retain only documented optional sentinels.

### 15. Superclass linking can revisit an unfinished class

`packages/chir/src/bchir/BCHIRLinker.cj:369` in `BCHIRLinker.LinkClass` and `packages/chir/src/bchir/BCHIRLinker.cj:378` in `BCHIRLinker.LinkClass` and `packages/chir/src/bchir/BCHIRLinker.cj:403` in `BCHIRLinker.LinkClass`.

With a self-parent serialized class, the recursive call precedes publication. ClassExists remains false for the same ID. This affects malformed metadata during linking, before interpreter fuel applies.

Z3 SAT with `index=1, size=1, published=False, recursive_id=1, published_at_recursive_call=False`.

**Recommended fix**  Mark names in progress before walking superclasses and reject a back edge.

### 16. Cyclic superclass metadata admits recursion without a smaller state

`packages/chir/src/bchir/BCHIRInterpreter.cj:1020` in `BCHIRInterpreter.IsSubclass` and `packages/chir/src/bchir/BCHIRLinker.cj:505` in `BCHIRLinker.AddUniqueClassId`.

For an already populated class table, a self-parent class with ID 1 and query class 2 recurs with the same arguments. The dispatch fuel and call-depth counters do not apply inside this helper. Normal acyclic class hierarchies exclude this case.

Z3 SAT with `index=1, target=2, size=1, next_class=1`.

**Recommended fix**  Reject cyclic metadata or use a visited set in the subclass walk.

## Constant evaluation and materialization

### 17. Fixed-array reconstruction omits the declared length

`packages/chir/src/opt/ArenaConstEval.cj:749` in `ArenaInitializerValue.Sequence` and `packages/chir/src/ChirTypeArena.cj:280` in `ChirTypeInterner.GetVArrayTy`.

An IARRAY with one convertible element passes Sequence for a VArray declared with two elements. Only tuple reconstruction checks arity.

Z3 SAT with `tuple=False, size=1, count=2, accepted=True`.

**Recommended fix**  Compare VArray content length with the type’s auxBits before converting any elements.

### 18. A null interpreter value bypasses tuple validation

`packages/chir/src/opt/ArenaConstEval.cj:710` in `ArenaInitializerValue.Scalar` and `packages/chir/src/opt/ArenaConstEval.cj:718` in `ArenaInitializerValue.Convert`.

For a declared tuple, the nonnumeric fallback creates a NULL scalar before Convert reaches Sequence.

Z3 SAT with `index=17, expected_tuple_tag=20`.

**Recommended fix**  Restrict null materialization to types with a null representation and check IUNIT explicitly.

### 19. Unit materialization discards an incompatible value

`packages/chir/src/opt/ArenaConstEval.cj:732` in `ArenaInitializerValue.Convert`.

A declared Unit with an incoming IBOOL misses Scalar. The unconditional Unit conversion then fabricates a successful result. This is a type-consistency gap for mismatched imported values.

Z3 SAT with `index=15, materialized_tag=16`.

**Recommended fix**  Require IUNIT in this arm or document and enforce the language conversion that permits discarding the input.

### 20. String conversion trusts byte validity

`packages/chir/src/opt/ArenaConstEval.cj:775` in `ArenaInitializerValue.StringValue` and `packages/chir/src/opt/ArenaConstEval.cj:769` in `ArenaInitializerValue.StringValue`.

With a valid header, offset zero, size one and a UInt8 payload of 0xff, all shape checks pass. A one-byte UTF-8 string requires ASCII. This requires inconsistent backing data.

Z3 SAT with `size=2, count=1, index=255, valid_single_byte_utf8=False`.

**Recommended fix**  Use checked UTF-8 conversion when provenance is unknown and decline the fold on invalid data.

### 21. Generic equality distinguishes separately allocated string tuples

`packages/chir/src/bchir/BCHIRInterpreter.cj:526` in `BCHIRInterpreter.InterpretString` and `packages/chir/src/bchir/BCHIRInterpreter.cj:1274` in `BCHIRInterpreter.BinOp` and `packages/chir/src/bchir/InterpreterValueUtils.cj:54` in `IValUtils.Equals`.

Two executions of STRING for the same text (for example "a") allocate roots 0 and 1. Direct BIN_EQUAL falls through to structural tuple comparison and fails on the first field. The ISTRING branch compares text. This is a bytecode-level representation difference. Source string operators may call a library equality implementation instead.

Z3 SAT with `index=0, size=1, tuple_pointer_equal=False`.

**Recommended fix**  Normalize string representations for string equality, or reject direct tuple BIN_EQUAL when string-content semantics are required.

### 22. An oversized byte count narrows in the string header

`packages/chir/src/bchir/BCHIRInterpreter.cj:539` in `BCHIRInterpreter.InterpretString` and `packages/chir/src/bchir/InterpreterValue.cj:252` in `NormalizeIntegerForKind`.

If a host string larger than UInt32 is admitted, the backing array uses the full size and the tuple length wraps. This is a representability boundary, without a claim that a source literal can reach this size.

Z3 SAT with `size=4294967296, stored_length=0`.

**Recommended fix**  Reject lengths outside UInt32 or enforce the upper bound at the producer.

## AST lowering and closure conversion

No concrete discrepancy was established in the inspected `translate` control-flow paths or in `opt/ArenaClosureConversion.cj` under the stated well-formed arena assumptions. Bounded traces do not establish correctness for all programs.
