# CHIR closure boxing / exception CFG / fold / DCE audit

Source: `/tmp/wt_cjcj_integrated` at `5c5686f4f7`, read-only. Paths are relative to `packages/chir/src/`.
Run `python3 run_compiler_chir_closure_eh_cfg.py [--cjcj DIR]`; it takes 2 to 6 s.

## Result

**No confirmed `[FIND]`.** One hardening note and one refuted suspicion are below.

## What this proves, and what it does not

The models are hand-written from the cited lines, not extracted from the compiler. The controls break the
models, not the compiler, which was neither rebuilt nor run. The runner also checks every cited `file:line`,
so a source change fails the run until the model is re-read.

## Invariants

| Case | Source | Invariant |
|---|---|---|
| closure.mutable_box_aliasing | opt/ArenaClosureConversion.cj:1570, :1632, :2204-2207 | Frame, lambda and nested lambda read the last write by any of them (4 symbolic accesses) |
| closure.immutable_snapshot | opt/ArenaClosureConversion.cj:2169 | A captured SSA value is unaffected by later stores |
| closure.box_per_iteration | opt/ArenaClosureConversion.cj:2194 | Closures from two loop iterations do not share a cell |
| closure.return_slot_copy | opt/ArenaClosureConversion.cj:2228 | A boxed return slot holds the last value at EXIT (plain ALLOCATE) |
| eh.result_not_live_on_exception_edge | translate/TranslatorCall.cj:331-334 | If the throwing block is reachable, its pad is reachable without the result being defined |
| eh.edge_dominance_implies_defined | opt/ArenaDominators.cj:46-56 | `EdgeDominates` plus dominance means every path took the normal edge |
| eh.block_split_preserves_dominance | opt/ArenaClosureConversion.cj:1231-1232 | Splitting an inlined block at a throwing op keeps its uses dominated |
| eh.folded_terminator_keeps_dominance | opt/ArenaConstAnalysis.cj:675 | TRY_* to GOTO success cannot break dominance |
| eh.initialized_slot_edge_facts | opt/ArenaConstAnalysis.cj:649-685 | An initialiser's slot fact holds on the normal edge only |
| fold.{add,sub,neg,mul,div,mod}.* | opt/ArenaConstAnalysis.cj:169-216, OverflowChecking.cj:179-342 | A fold is exact, or wraps / clamps only under WRAPPING / SATURATING; it never hides a trap |
| fold.{shl,shr}.* | opt/ArenaConstAnalysis.cj:187-190 | Folded exactly when 0 <= count < width; every other count traps |
| fold.shortcuts.* | opt/ArenaConstAnalysis.cj:514-537 | x-x, x*0 and x%1 cannot trap |
| trap_edge.* | opt/ArenaConstAnalysis.cj:585-600, :676 | The handler edge is chosen only when the exception is certain |
| dce.dead_expression_is_unobservable | opt/ArenaSmallOpts.cj:851-874 | A deleted expression has no user, no effect and cannot throw |

CHIR has no `ApplyWithException` or `AllocateWithException` opcode. The equivalents are `TRY_APPLY`, `TRY_ALLOCATE`
and the other `TRY_*` terminators: first successor normal, second exceptional.

## Hardening note

`ChirArenaVerifier.cj:172` (`VerifyExpr`) checks operand ownership, successor counts, predecessors and definition
backlinks. The file has no SSA dominance check, so a pass that used a `TRY_*` result on its exception edge would not
be caught there. Nor does it require the exception successor to be a landing pad. No pass was found that does either,
so this is not reported as a defect.

## Open question: CHECKED division

The `trap_edge` proofs for DIV and MOD assume the strategy is not CHECKED. That assumption is not established:

- `KnownIntegerTrap` (opt/ArenaConstAnalysis.cj:598-599) sends `TRY_DIV` of MIN / -1 to the handler for every strategy but NA.
- Codegen handles CHECKED separately and avoids the machine division on MIN / -1 (`packages/codegen/src/OverflowDispatcher.cj:566`).
- `packages/utils/src/Utils.cj:17` accepts the strategy name `checked`, and the translator builds `TRY_DIV` for any strategy.

If a scalar CHECKED `TRY_DIV` can reach constant propagation, the fold would raise where codegen may not. Whether sema
or option parsing lets that happen was not traced, so this is not a `[FIND]`.

## Suspicion refuted

**`IntNative` folded at 64 bits for 32-bit targets.** `IntegerWidth` (opt/ArenaConstAnalysis.cj:126) returns 64 for native
integers, but `opt/ArenaRulesCleanup.cj:414` skips every body that has one when the target is not 64-bit.
`compiler_chir_closure_devirt` reached the same result.

## Limits

- CFG proofs cover every graph of up to 5 blocks, not arbitrary sizes.
- MUL, DIV and MOD are proved at 8 bits only (MUL also in a 10-bit register). ADD, SUB, NEG and shifts are proved at 8, 32 and
  64 bits. The 16-bit types are not run separately.
- The DIV and MOD overflow values (MIN, MAX, 0) match the non-CHECKED lowering in `packages/codegen/src/OverflowDispatcher.cj:663-675`,
  which was read, not modelled.
- Not modelled: EXP and NUMERIC_CAST folding, float folding, `TRY_ALLOCATE` retry in `ReturnCopyPoints`, class and raw-array
  captures, environment sharing, and the lattice fixpoint. `compiler_chir_closure_devirt` covers casts, the retry and the join.
- DCE models `IsDead` for 12 expression kinds, with arithmetic at 8 bits. It assumes LOAD cannot fault.
