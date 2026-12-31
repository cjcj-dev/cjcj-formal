# CHIR top L0 symbols: audit findings

Source: `/root/cj_build/wt_010_cjcj`, HEAD `224797475024658c3b0921d0011720694ea41111`; file hashes are in `sources.sha256`.

Result: **1 real defect (F1)** and 2 low-severity observations (O1, O2). No repository file was changed.

## F1. A negative integer literal makes `ConstantIntValue` throw

- Where: `packages/chir/src/opt/ArenaTypeAnalysis.cj:875` and `:884`, `Some(Int64(c.bits))`.
- Reached from `ArenaLocalArrayElementTypes.IsFullyInitializedBeforeReads` at lines 909, 933, 942, 1020, 1040, 1041, and through `SameIntValue` (890-891) at 923 and 983.
- Cause: INT literals are stored as two's-complement `UInt64` (`ChirTypeArena.cj:302-305`), but the read uses a checked conversion, which throws for `bits >= 2^63`.
- Z3 counterexample: `literal=-1, bits=18446744073709551615`.
- Checked with cjc (nightly-1.3.0-alpha.20261124001016, -O2): `Int64(u)` returns for `1` and `0x7fffffffffffffff`, and throws `OverflowException` for `0x8000000000000000` and `0xffffffffffffffff`.
- Effect: an uncaught exception in the devirtualization pass instead of "not proved initialized". At line 1020 the `?? -1` fallback does not help, because the throw happens first. No wrong code is produced.
- Trigger: an unresolved dispatch whose receiver traces to a non-escaping local RawArray of class elements with both stores and reads, plus a negative literal in one of the operands above. Entered from `ArenaDevirtualization.cj:929` and `:1274`.
- Suggested fix: use the existing bit-preserving helper `BCHIRCellFromUInt64` (`Arithmetic.cj:41`); the suite proves that conversion total and exact.
- **Reproduced in the real CHIR code** with `f1_repro.patch` (test only), in a scratch copy of the repo. It parameterizes the existing `BuildFormDLoop` fixture's counter start:
  - start `1`: passes (control).
  - start `-1`: `OverflowException: The result would be greater than Int64.Max`, thrown at `ArenaTypeAnalysis.cj:884` via `IsFullyInitializedBeforeReads` and `AnalyzeRawArray` (`:859`).
  - With `BCHIRCellFromUInt64` at both lines, both cases and the 8 existing `ArenaWave2*` tests pass.
- Evidence limits: the repro builds the IR by hand and calls the element-type analysis directly. No Cangjie source program was shown to trigger it, and line 875 was not hit separately. The installed toolchains reject parts of this tree, so the copy also changed `"JS"` to `"iOS"` in `@When` conditions (same branches on Linux), spelled out one `None` default in `sema/src/TypeCheckPattern.cj:963`, and symlinked `runtime_shim` into `packages/chir`.

## O1. Display-name table has holes (low, latent)

`packages/chir/src/util/ToStringUtils.cj:52` throws for 106 of 387 intrinsic kinds. Z3 witness: `kind_ordinal=245` (`STRLEN`).
The only non-test caller found is `packages/codegen/src/IntrinsicsDispatcher.cj:227`, which is already building an error, so a hole would only replace that message. Which hole kinds can reach that line was not checked.

Display names also do not parse back through the wire parser (witness `kind_ordinal=8`, `ARRAY_GET`). This is by design: they are separate vocabularies, and no production code was found feeding one to the other.

## O2. Dead throwing virtual calls get the generic label (low, wording only)

`packages/chir/src/opt/ArenaRulesChecking.cj:970` names `APPLY`, `TRY_APPLY`, `INVOKE` and `INVOKESTATIC`, but not `TRY_INVOKE` or `TRY_INVOKESTATIC`; `PlainExprKind` (`Enums.cj:797`) does not map them either. They report "unreachable expression" instead of "unreachable call". Z3 witness: `call_kind_row=1` (`TRY_INVOKE`).
The C++ compiler labels only `APPLY` as a call (`DeadCodeElimination.cpp:1044-1056`), so this is an inconsistency within the port, not a missed upstream behaviour.

## No defect found in the modelled rules

- `ArenaRangeAnalysis.Evaluate`: arithmetic, comparisons, masks and scalar conversions.
- `AnalyzeRawArray`: use classification, worklist closure, stored-type accumulation.
- `IsFullyInitializedBeforeReads`: Forms A-D, apart from F1.
- `RunOnPackageWithCandidates`: guard selection and chain, budgets, linkage, edit accounting.
- `Replay`: rule and token totality, bounds operand, hint gates, apart from O2.
- Wire-name, opcode, reflection and `ExprKindName` tables.

## Limits

- The models are hand-written from the pinned source; they are not extracted from it. A hash change fails the run.
- "L2" and the decision count come from the local scorer. They do not mean every branch is proved.
- `Int -> Float64` exactness below 2^53 timed out at 64 bits. The same rule is proved for Float16 (p=11), with 9007199254740993 as the p=53 witness. Double rounding for narrower floats is not modelled.
- Form D assumes an out-of-bounds or null `ARRAY_SET` traps. With an unchecked write the state search does find an uninitialized exit.
- The contracts of `GuardTargets` and `ExactSetGuardTargets` were read, not proved.
