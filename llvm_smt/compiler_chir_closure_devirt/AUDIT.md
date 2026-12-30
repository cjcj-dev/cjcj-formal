# CHIR closure / devirtualization / inline / fold audit

Source: `/tmp/wt_cjcj_integrated` at `22ab17cb0b`, read-only. Paths are relative to
`packages/chir/src/opt/` unless noted.

## Result

**No confirmed `[FIND]`.** The suite therefore has no finding fence. Two suspicions were
investigated and refuted (below).

The runner has 18 bounded models and 66 negative controls. Each control disables or inverts
one guard of the same model function, and the run fails if any control finds no witness.

## What this proves, and what it does not

These are hand-written models of the cited code, checked exhaustively over small domains.
They are not extracted from the compiler and are not a proof about the whole pass.
`anchors.json` detects drift in the text the models were written from; it does not check that a
model is faithful. The mutants change the models, not the compiler, which was not rebuilt.

## Verified invariants

| Model | Source | Invariant |
|---|---|---|
| fold_integer_exact | ArenaConstAnalysis.cj:169-216 | A fold equals the language result; traps are never folded |
| fold_numeric_cast_exact | ArenaConstAnalysis.cj:191-196 | Same, for all 8/16/32/64-bit integer casts |
| native_width_target_guard | ArenaRulesCleanup.cj:405-414 | 64-bit native-integer facts are not used on 32-bit targets |
| native_switch_both_widths | ArenaConstAnalysis.cj:558-582 | A native switch folds only if both widths pick the same arm |
| algebraic_identities | ArenaConstAnalysis.cj:509-539 | Integer-only identities are not applied to NaN/Inf; 0\*\*0 is 1 |
| sccp_join_and_trap_edges | ArenaConstAnalysis.cj:33, :585-606, :678-691 | Exception edges are chosen only for concrete, certain traps |
| instanceof_narrowing | ArenaTypeNarrowing.cj:171-200, :265-340 | Sound with invisible superclasses and hidden interface extensions |
| branch_edge_facts | ArenaTypeNarrowing.cj:234-262 | Type facts follow NOT chains and hold only on dominating edges |
| resolve_unique_target | ArenaDevirtualization.cj:338-394, :724-740 | No unseen subclass can bypass a direct call |
| non_overridable_member | ArenaDevirtualization.cj:403-416 | Only members that cannot be redefined bind in an open world |
| guarded_dispatch | ArenaDevirtualization.cj:442-515, :1098-1180 | An unconditional last arm needs a closed, fully covered hierarchy |
| throwing_form | ArenaFunctionInline.cj:1520-1583 | Anything that can throw gets a handler edge or blocks inlining |
| inline_cfg_clone | ArenaFunctionInline.cj:1352-1470, :1506 | Results, exceptions and by-value parameters match the call |
| inline_fuel_bound | ArenaInlineFuel.cj:54-85 | Mutually recursive expansion stops within budget |
| box_mutable_capture | ArenaClosureConversion.cj:2162-2235 | Outer, lambda and nested writes share one cell |
| throwing_return_box_retry | ArenaClosureConversion.cj:2062-2160 | An exit copies only the latest successful allocation |
| nested_capture_collection | ArenaClosureConversion.cj:1322-1490 | The environment is exactly the free variables |
| generic_box_instantiation | ArenaClosureConversion.cj:2174-2181, :1865 | Box fields substitute correctly; generic environments are not shared |

## Suspicions refuted

1. **`IntNative` folded at 64 bits for wasm32.** `IntegerWidth` returns 64 for native integers, and
   `OverflowChecker` picks its width from the compiler's host architecture. This would fold
   `2147483647 + 1` where a 32-bit target must throw. `ArenaRulesCleanup.cj:414` prevents it by
   skipping any body with native integers when the target is not 64-bit, and `:416` is the only
   non-test construction of the analysis. Repro: `repro/intnative_wasm32.cj`. Expected
   `exception` on all five lines; observed exactly that at wasm32 -O0 and -O1. At -O2 the final CHIR
   still had the operations unfolded.
2. **Non-throwing float casts inlined into `try`.** `ArenaFunctionInline.cj:1567` keeps a cast
   without a handler edge unless its strategy is THROWING. That is sound: `packages/codegen/src/TypeCastImpl.cj:846-865`
   lowers the other strategies to saturating casts. Repro: `repro/float_cast_try.cj` (1e30, NaN,
   +Inf, -Inf); O0 and O2 output is identical, with the casts inlined at O2.

## Limits

- `ArenaInstanceOfFold.cj` does not exist; only `ArenaInstanceOfFold_test.cj` does. Type-test folding
  lives in `ArenaTypeNarrowing.cj` and `ArenaConstAnalysis.cj:442`, which were audited instead.
- `ArenaConstEval.cj` was only partly read (`Scalar`, `Convert`) and has no model.
- Not modelled: EXP overflow, float folding and rounding, the inliner's cost heuristics,
  `InterfaceGuardTargets`, `ExactSetGuardTargets`, environment sharing beyond the generic check, and
  the refusal of generic / `This` type-test targets, nullable type tests, the direct-recursion refusal
  at `ArenaFunctionInline.cj:403` (the fuel model covers mutual recursion), and return narrowing
  after devirtualization.
- Refutation 1 covers `ArenaConstAnalysis` only. The host-width question was not checked for the
  `ArenaConstEval` interpreter (`sizedKind` in `BCHIRInterpreter.cj`) or for the other
  `OverflowChecker` callers (`ArenaRangeAnalysis.cj`, `ArenaRulesChecking.cj:649`).
- `OverflowChecker` and `EdgeDominates` are modelled by contract (exact arithmetic; unique
  predecessor), not line by line.
- The `targetPtrBits` defaults in `ArenaRangeAnalysis.cj` use the host width. That pass is outside
  this suite and its callers were not checked.
- The repros ran on `/root/verify_each_work/sdk` (cjcj 0.0.9), which is not proven to be built from the
  audited commit. The two compilers named in the task were not present.
- wasm32 -O2 was not run end to end: that SDK's `opt.real` crashed in `cangjie-o2`. The cause was not
  investigated and is not attributed to these passes.
- Z3 is not installed here, so its optional cross-check was skipped. All counts come from enumeration.

## Run

    python3 llvm_smt/compiler_chir_closure_devirt/run_compiler_chir_closure_devirt.py
    python3 scripts/check_source_anchors.py --cjcj /tmp/wt_cjcj_integrated

The second command currently exits 1 because of other suites' manifests; it reports nothing for this one.
