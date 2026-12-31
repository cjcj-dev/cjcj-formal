# Wave 36: remaining L0/L1 symbols of cjcj

Source: `CJCJ_ROOT` (read only). Run `run.py`; it exits 0 only if every proof is UNSAT, every
model has a caught mutant and all model IDs match the manifest. The initial timeout is 5,000 ms. An unknown result gets one 15,000 ms retry.

## Finding 1: IsASCIIIdStart accepts non-ASCII characters

- Location: `packages/utils/src/Unicode.cj:373`, symbol `IsASCIIIdStart`; reached from `IsASCIIIdContinue` (line 379)
  and `IsCangjieIdentifier` (lines 418 and 422).
- Defect: `let c1 = c & 0xffu32` tests only the low byte, so any code point whose low byte is a letter or `_` passes.
- Z3 SAT counterexample (`python3 witness.py`): `c = 0x375` (low byte 0x75, `u`). It is the smallest code point above
  0x7f that `IsASCIIIdStart` accepts and that is in neither `XID_START_RANGES` nor `XID_CONTINUE_RANGES`.
- Effect: `IsCangjieIdentifier` takes U+0375 as a first or later character. `FileUtil.IsIdentifier` exposes this, and
  `packages/sema/src/NativeFFI/ArkTS/ArkTSLowering.cj:237` and `:239` use it to check names. The lexer is not affected:
  `packages/lex/src/Lexer.cj` checks for 0..127 before it calls these functions.
- Fix: `if (c > 0x7fu32) { return false }` before the range tests, or compare `c` itself.
- Status: shown by Z3 on the source. The compiler was not run on it, and the C++ version was not compared.

## Observations that are not proven bugs

- `packages/codegen/src/CGUtils.cj:60` `GenNameForBB`: `extraInfo` has no effect, both branches return `name`.
- `packages/basic/src/DiagnosticEngine.cj:415` `EmitCategoryDiagnosticInfos` and `:428` `GetCategoryDiagnostic`:
  both branches return an empty array, so the category is ignored. They are `open`, so this may be a base-class stub.
- `packages/parse/src/ASTChecker.cj:19-53` and `:1097-1117`: the null, zero-position and empty-string helpers and
  many `Check*` functions only discard their arguments, so those checks never report anything.

For the first two items, Z3 proves that negating the branch changes nothing (UNSAT). That is the evidence for them.

## Results by package

| package | state_init | effect_trace | guarded | noop | implicit init | result |
|---|---|---|---|---|---|---|
| ast | 37 | 12 | 3 | 4 | 0 | nothing found |
| basic | 10 | 7 | 4 | 8 | 0 | observation |
| chir | 25 | 56 | 2 | 11 | 0 | nothing found |
| codegen | 6 | 79 | 27 | 13 | 2 | observation |
| conditional_compilation | 1 | 0 | 0 | 0 | 0 | nothing found |
| driver | 4 | 4 | 2 | 5 | 2 | nothing found |
| flatbuffers | 4 | 2 | 0 | 0 | 0 | nothing found |
| frontend | 14 | 9 | 2 | 4 | 5 | nothing found |
| frontend_tool | 0 | 9 | 0 | 0 | 0 | nothing found |
| incremental_compilation | 20 | 1 | 1 | 0 | 0 | nothing found |
| lex | 4 | 1 | 0 | 0 | 0 | nothing found |
| lltext | 16 | 5 | 0 | 0 | 2 | nothing found |
| macro | 8 | 10 | 3 | 2 | 0 | nothing found |
| mangle | 3 | 0 | 1 | 1 | 0 | nothing found |
| meta_transformation | 5 | 1 | 0 | 6 | 0 | nothing found |
| modules | 5 | 5 | 0 | 1 | 0 | nothing found |
| option | 9 | 4 | 1 | 2 | 2 | nothing found |
| parse | 3 | 6 | 1 | 27 | 0 | observation |
| plugin | 15 | 4 | 0 | 0 | 11 | nothing found |
| sema | 58 | 33 | 11 | 7 | 4 | nothing found |
| utils | 9 | 9 | 6 | 6 | 0 | Finding 1 |
| wasmemit | 0 | 1 | 0 | 0 | 0 | nothing found |
| total | 256 | 258 | 64 | 97 | 28 | |

- `state_init`: field initialisers and constructor parameters. `effect_trace`: straight-line calls and stores.
  `guarded`: branches or loops. `noop`: an empty body or only `let _ = x`; its mutant is an injected effect.

## What is proved

- `vc_*` (675): the live source, lowered from its AST, equals the path table frozen in `contracts.json`. The tables
  were extracted from this same source. They catch later changes; they do not show that today's code is correct.
- `inv_*` (135): handwritten properties of the live source, each with a source edit that breaks it. These are the independent
  specifications. By topic: lexical 10, chir_lowering 64, cache_replace 5, macro 11, sema_typecheck 16, visibility 9, generic_constraints 4, parser_recovery 16.
  18 of the functions they use were already at L2, because few constraint-solving, visibility and parser-recovery functions remained.

## Limits

- Calls are uninterpreted functions. A property holds for the function body, not for what its callees do.
- Calls listed in `sem.QUERY` are assumed not to change state.
- Loops are proved per iteration with an arbitrary state on entry, not as a whole.
- Exceptions thrown inside a call are not modelled outside `try`. `==` on objects is handle equality.
- Both sides of a `vc_*` proof use the same front end (`front.py`, `sem.py`), so a translation error could hide in both.
- 7 of 256 decision mutants survive because they do not change behaviour: 4 replace a discarded `match` arm value in
  `HomePlan.cj` (lines 99, 199, 218, 236) and 3 are the identical branches listed above.

## Anchors

All 810 models have anchors. For 28 primary constructors written as `Type(...)`, the checker resolves `Type.init` against the declaration at the recorded line.

## Files

`cjparse.py` is an unmodified copy of `cjcj-formal/vcgen/vcgen_cjcj_ext/cjparse.py`. `front.py` extends it, `sem.py` lowers to Z3,
`mutate.py` makes the AST mutants, `invariants.py` has the handwritten table and `build.py` regenerates the frozen tables.
