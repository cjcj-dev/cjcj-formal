# Semantic analysis verification

The suite found one apparent const-checking violation, one conservative rejection and one misplaced diagnostic. The four SAT witnesses below describe the observed compiler behavior. The two const operations share a cause. The runner checks these witnesses separately from the correctness properties and negative controls.

## Reproduce

```sh
export TMPDIR=/root/cj_build/.tmp_work
python3 /tmp/wave24_codex_formal/sema_flow_patterns_generics/run.py
python3 /tmp/wave24_codex_formal/sema_flow_patterns_generics/probes/check.py
```

The first command after setup needs Python 3 and `z3-solver` (tested with 5.5.0). It checks 51 production files and 103 declaration locations, then runs the mathematical models. It requires satisfiable premises and an unsatisfiable negation for each of 41 SMT obligations. For each of 25 mutations it requires a SAT counterexample, rechecks feasibility of its input and requires UNSAT when the intact rule is forced to give the mutant's output. Unexpected results, including solver timeouts, fail the run. The explicit state and finite enumeration checks also fail on the first mismatch.

The second command is an optional integration test. All 19 cases matched the recorded outcomes with the checkout's `target/release/bin/cjc` reporting `1.2.0-alpha.20260721165458 (cjcj)`. It uses `--output-type=staticlib`, isolated work directories under `TMPDIR` and SDK `/root/cj_build/v010_work/v5_build/stage1_sdk/cangjie`. Set `SEMA_SDK` to select a compatible SDK. The probes compile source without executing the resulting libraries. Their expectations include the discrepancies. A compiler fix should change the corresponding expectation and model.

The default `CJCJ_ROOT` is `/root/cj_build/wt_010_cjcj`, revision `b95b8ae0e8b6bfb694856bd3b7fbf73b275d6863`. Paths beginning with `packages/` refer to that root. Spec references use `/tmp/cangjie_spec` revision `06fecbb8e697f70925eaee9b29ed5fbb7ad052d8`. The coverage baseline is `/root/cj_build/cjcj-formal` at `98e34b5bf9d6c3b39450e29fa419ed9ce79fe8ee`. I normalized all existing manifests in its four scan directories using `scripts/check_source_anchors.py` and compared unique `cjcj` paths. Of 51 files, **39 were absent** from those manifests and are marked `new`. The other 12 include the main checkers. Each entry maps to an executed function in `run.py`. The runner checks exact source hashes and declaration lines. The new-file classification is a snapshot.

## C1. A const constructor accepts writes through a mutable global

**Apparent acceptance bug.** The external variable restriction in `docs/Chapter_16_Constant_Evaluation.md:237` permits const externals and adds access to instance fields of the current type for const constructors. The assignment exception at `docs/Chapter_16_Constant_Evaluation.md:347` permits initializing instance fields. In these probes, evaluating the receiver requires accessing a mutable global variable.

* `probes/constwrite.cj:7` assigns `globalCell.n = k`. The compiler exits 0.
* `probes/constinc.cj:7` increments `globalCell.n++`. The compiler exits 0.
* `probes/constread.cj:7` reads the same field into `this.n`. The compiler exits 1 with “expected 'const' expression” at column 18.

At `packages/sema/src/ConstEvaluationChecker.cj:938` the assignment check tests membership of the resolved field declaration and at `packages/sema/src/ConstEvaluationChecker.cj:939` it checks the RHS. The increment check returns success after the same membership test at `packages/sema/src/ConstEvaluationChecker.cj:952`–953. Both receivers resolve to the same field declaration. The read path checks the base expression at `packages/sema/src/ConstEvaluationChecker.cj:885`. The ordinary receiver test at `packages/sema/src/TypeCheckExpr/IncOrDecExpr.cj:22` accepts a reference root.

The witnesses `C1.write` and `C1.increment` distinguish the current instance from a mutable global of the same struct. Check the receiver's eligibility before applying the field exception. The probes establish acceptance of the declarations only. They make no claim about a global side effect during constant evaluation.

## G1. A guarded all-wildcard tuple loses definite initialization

**Conservative rejection.** The first case of `probes/guard.cj:4` matches every `(Bool, Bool)`. Both branches of its guard initialize `x`. A false guard reaches the next case after the assignment. This follows from ordered matching, wildcard semantics, tuple structure and guard evaluation in `docs/Chapter_04_Expressions.md:463`, `docs/Chapter_04_Expressions.md:656`, `docs/Chapter_04_Expressions.md:763` and `docs/Chapter_04_Expressions.md:1024`. The read and single-assignment rules are at `docs/Chapter_03_Names_Scope_and_Variables.md:925` and `docs/Chapter_03_Names_Scope_and_Variables.md:945`.

The compiler rejects the read at `probes/guard.cj:5:19` as uninitialized. Changing only `(_, _)` to `_` in `probes/guardwild.cj:4` produces exit 0. At `packages/sema/src/LegalityOfUsage/InitializationChecker.cj:2404` only top-level wildcard and variable patterns suppress the mismatch edge. At `packages/sema/src/LegalityOfUsage/InitializationChecker.cj:2408` the tuple therefore merges the pre-guard state with the guard-false state. The intersection at `packages/sema/src/LegalityOfUsage/InitializationChecker.cj:522` loses `x`.

The matrix reports an empty mismatch set for the tuple. Witness `G1.tuple_guard` shows the added edge changes must-initialized from true to false. A recursive irrefutability test on well-typed tuple components would remove that edge. Guarded rows still must not contribute unconditional coverage, as implemented at `packages/sema/src/PatternUsefulness.cj:999`. The spec does not prescribe a precise flow algorithm, so this is a precision finding.

## D1. Equal type arguments misdirect a constraint error

**Diagnostic only.** In `probes/bound.cj:2` only the second formal, `B`, has the interface bound. Both `Box<Int64, Int64>` and `Box<Bool, Int64>` are correctly rejected under `docs/Chapter_09_Generics.md:43` and `docs/Chapter_09_Generics.md:49`. With identical arguments the diagnostic highlights `probes/bound.cj:3:15` (first argument) instead of column 22 (second argument). With distinct arguments it highlights `probes/distinct.cj:3:21` (second argument).

The bound test uses the instantiated argument at `packages/sema/src/TypeCheckGeneric.cj:865`. The diagnostic call at `packages/sema/src/TypeCheckGeneric.cj:868` passes a type value. The search at `packages/sema/src/TypeCheckGeneric.cj:287` returns the first non-synthetic equal type at `packages/sema/src/TypeCheckGeneric.cj:290`–291. Witness `D1.argument_span` shows how equality loses the formal index. Retain the formal position when a written argument exists. The spec does not prescribe underline positions.

## Proof scope and limits

These are mathematical refinements of selected decisions and state transitions. Source hashes detect drift. They do not establish that the entire compiler implements each model. The separate probes exercise representative compiled paths.

| Model in run.py | Domain and evidence |
| --- | --- |
| `matrix` | Recursive constructor specialization and witness reconstruction checked against direct membership. All coverage subsets of seven finite sorts, ordered OR alternatives, guarded rows, open-enum remainder, raw overlapping rows and selectorless defaults. 111,240 guarded or unguarded transitions. See `docs/Chapter_04_Expressions.md:487` and `docs/Chapter_04_Expressions.md:947`. |
| `lowering`, `operands` | Type-test dispatch, safe casts, coalescing, iteration guards and jump ownership. Literal, tuple, VArray, range, conversion, option, parenthesis and unary checks use restricted operand shapes. |
| `flow` | Every pair of concrete path sets over two bits, short-circuit paths, normal and abrupt exits, zero-trip loops, finally replay and return lowering. Loop closure is checked for monotone write-only bodies. The symbolic join and write laws use eight-bit sets. |
| `constructors`, `constants` | All reachable states of a derived constructor with two initially unset immutable fields, implicit or explicit super calls, delegation to a valid constructor, early escape and exit checks. See `docs/Chapter_06_Classes.md:935`, `docs/Chapter_06_Classes.md:939` and `docs/Chapter_06_Classes.md:947`. Const receiver checks use the two receivers in C1. |
| `graphs` | Three-color DFS compared with transitive closure for all 512 three-node directed graphs. Initializer dependencies checked against all legal declaration orders. Alias chains use declaration identity even when arguments grow. Termination follows from finite roots, edges and frames, with at most one push per declaration. See `docs/Chapter_02_Types.md:3090` and `packages/sema/src/TypeCheck.cj:388`. |
| `variance`, `bounds` | Canonical finite subtype sets, ordinary equal-mode function types, tuple covariance, generic invariance, dependent and multiple upper bounds, inherited substitution and enum candidates. See `docs/Chapter_09_Generics.md:170`, `docs/Chapter_09_Generics.md:192`, `docs/Chapter_09_Generics.md:200`, `docs/Chapter_09_Generics.md:208` and `docs/Chapter_09_Generics.md:242`. |
| `solve`, `cache` | Zero-indegree ordering, 32 two-variable systems on a four-element diamond, 41 solutions, symbolic interval laws, candidate rollback, fresh scopes and unresolved-type filters. Joint enumeration of residual cycles is a reference solver. It does not certify the production cycle heuristic. |

The suite excludes general recursive value spaces, arbitrary guard reasoning, full AST traversal, foreign constructors, all possible boxing conversions and unbounded compiler inference. The selectorless model follows the implementation's explicit-default rule at `packages/sema/src/TypeCheckMatchExpr.cj:253`. The compiler probes also confirm that the guarded final arm in `probes/partial.cj` leaves exactly `(One(true), true)` uncovered and the repeated arm in `probes/unreachable.cj:4` warns.
