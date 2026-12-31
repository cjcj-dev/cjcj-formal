# Wave 33 compiler findings

## Status at v0.0.10

Checked against cjcj `cc2b1bf7f3`: 50 theorems, 50 rejected mutants, 0 open defects.

- F1 and F2 are fixed. Each now has a theorem for the repaired branch (UNSAT) and a before-fix control (SAT).
- F3a, F3b and F4 are unchanged in the source. They are printed as `[API-NOTE]`: the public helpers can
  still throw when called with their default arguments. They are caller preconditions, not counted as
  open defects, and their witnesses are still SAT.

## Original audit (before the fixes)

Line numbers and results below refer to the revision audited at the time.

The suite found **two source-level defects** and **two public helper APIs that can throw with their default arguments**. Five SAT witnesses reproduce these paths in Z3. The models describe selected source branches. I did not build or execute the compiler, run a sanitizer hook, or establish a command-line crash.

All paths below are relative to `/root/cj_build/wt_010_int_cjcj` at `7e9596a05b2724a77855085d83eda6554b15bd3b`. The witnesses use the original branches. The 50 deliberately changed models are separate negative controls.

### F1. The comparison hook can receive a length beyond the second string

The flag `--sanitizer-coverage-trace-memcmp` sets `traceMemCmp` at `packages/option/src/Options.cj:384` and `packages/option/src/OptionAction.cj:337`. The coverage pass dispatches to the comparison tracer at `packages/chir/src/opt/ArenaLatePasses.cj:629-630` and `packages/chir/src/opt/ArenaLatePasses.cj:672-676`.

For an eligible `APPLY` of `std.core.String.==`, the tracer checks the argument types at `packages/chir/src/opt/ArenaLatePasses.cj:911-914`. It computes both start pointers at `packages/chir/src/opt/ArenaLatePasses.cj:937-954`. It takes field 2 of **only the first string** at `packages/chir/src/opt/ArenaLatePasses.cj:956-961` and emits the hook before the actual comparison at `packages/chir/src/opt/ArenaLatePasses.cj:968-972`.

```text
[FIND] F1 SAT  traceMemCmp=True, same_type=True, left=2, right=1, hook_bytes=2
```

For example, the byte ranges of `"ab"` and `"a"` overlap in length for only one byte. The hook receives two. A hook reading the advertised range could read beyond the second string's logical end. Whether it reads outside allocated storage depends on the backing array and runtime implementation. Bound the trace by both available lengths. The s16 theorem checks a separate property of the array byte-count calculation.

### F2. A failed interpolation invalidates a later valid block

String synthesis reaches this loop through `packages/sema/src/TypeCheckExpr/TypeChecker.cj:528-533` and `packages/sema/src/TypeCheckExpr/LitConstExpr.cj:335-338`. The literal-wide flag is initialized once at `packages/sema/src/TypeCheckExpr/LitConstExpr.cj:208`. A block outside the `ToString` interface clears it at `packages/sema/src/TypeCheckExpr/LitConstExpr.cj:218-225`.

The next block receives its own synthesized type at `packages/sema/src/TypeCheckExpr/LitConstExpr.cj:215-217`. Even when that type implements `ToString` and is not `Nothing`, the earlier failure causes `packages/sema/src/TypeCheckExpr/LitConstExpr.cj:234-237` to overwrite both the block and interpolation types with the invalid type.

```text
[FIND] F2 SAT  first_toString=False, second_toString=True, second_keeps_type=False, literal_valid=False
```

The enclosing literal should still fail, as checked by s47. The extra loss is the later block's type during error recovery. A per-part validity flag can control the block write while a cumulative flag controls the literal result at `packages/sema/src/TypeCheckExpr/LitConstExpr.cj:239-242`.

### F3. Flow synthesis unwraps two optional arguments

The public overload at `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:1409-1411` defaults both context and synthesizer to `None`. The overload at `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:1523-1527` forwards those defaults. With both operands present and no cached desugared type, a pipeline or composition operator reaches `ctx.getOrThrow()` at `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:1511-1512`. The operator test is at `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:316-318`. Supplying only the context exposes a second unwrap of the synthesizer at `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:934-937`.

```text
[FIND] F3a SAT  cached=False, lhs=True, rhs=True, flow=True, ctx=False, synth=False
[FIND] F3b SAT  cached=False, lhs=True, rhs=True, flow=True, ctx=True, synth=False
```

These are public helper calls. The normal checker dispatch at `packages/sema/src/TypeCheckExpr/TypeChecker.cj:396` uses the separate method at `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:1687`. Require both inputs for the flow path or handle missing inputs before dispatch.

### F4. Static function reference inference unwraps an optional import manager

`packages/sema/src/TypeCheckReference.cj:926-933` defaults the manager to `None`. Take one ordinary static function with no explicit type arguments, no extension restriction, and a non-generic base. It survives the filters at `packages/sema/src/TypeCheckReference.cj:938-979`. A standalone reference with no expected type selects inference at `packages/sema/src/TypeCheckReference.cj:980-990` and passes the generic-base check at `packages/sema/src/TypeCheckReference.cj:991-999`. Argument evaluation then unwraps the missing manager at `packages/sema/src/TypeCheckReference.cj:1002-1003`.

```text
[FIND] F4 SAT  static=True, expected_type=False, alone=True, call=False, flow=False, pattern=False, manager=False
```

The helper can throw even for a single unambiguous target. The checker passes `impl.importManager` at `packages/sema/src/TypeCheckExpr/MemberAccess.cj:75-76`, which is optional at `packages/sema/src/TypeCheckerImpl.cj:151`. The witness exercises the public default. It does not establish that a fully configured compiler omits the manager. Make the dependency required or defer the lookup to the diagnostic path that uses it.

### Selection and replay

The published table covers the entire compiler and stops at 50. I used its coverage engine and `verification_evidence.json` with only the requested compiler checkout, filtered L0 declarations to the three requested packages, and sorted by decreasing decision count, then path, line, column and qualified name. I checked existing manifests, direct probe references, and the Wave 31 and 32 working manifests by file and symbol even when declaration lines had moved. The Wave 30 suites are included in the formal tree. I also excluded `SameMonoType` because `llvm_smt/chir_remaining_100pct/run.py:54` explicitly checks its declaration.

The first 40 selected symbols appear in the printed table. The other ten continue the same ranking. The 50 declarations span 34 files, with 25 CHIR and 25 sema symbols and 1,666 decision points. No eligible codegen declaration ranked above the cutoff at `packages/chir/src/opt/ArenaLatePasses.cj:353` (30 points). The count describes source complexity, not executed branches. The manifest includes the report and evidence digests, prior exclusions encountered before the cutoff, and the original report positions where available.

Run with Python 3 and `z3-solver`. Set `CJCJ_ROOT` to override the default checkout. The runner checks declaration spans, signatures, SHA-256 digests and branch text before accepting results. Each model checks a selected property under its stated abstractions. Loops use a step invariant or a bounded example as indicated in the code. A proof requires UNSAT for the negated contract. Its changed implementation must produce SAT under the same constraints, which also checks that the domain is inhabited. A source mismatch, unknown result, timeout or unexpected solver result fails the run.

```sh
TMPDIR=/root/cj_build/.tmp_work python3 /tmp/wave33/cjcj_top_l0_wave33/run.py
```
