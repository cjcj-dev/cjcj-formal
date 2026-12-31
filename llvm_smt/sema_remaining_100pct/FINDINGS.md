# Wave 25 · Semantic analysis

**The compiler accepts an explicitly suffixed numeric literal of the wrong type when the expected type is optional.** In particular, `128i8` passes checking as `?Int64` even though 128 exceeds the range of Int8. A separate array helper skips a length check, but the compiler rejects the corresponding program.

## I1. Option boxing discards the literal suffix

The smallest range witness in the suite is `func test(x: Int64): ?Int64 { 128i8 }`. The parameter allows a variable control with the same declaration shape. The compiler exits 0. Changing only the result type to `Int8` produces a range error.

| Expression | Expected type and observed result | Control | Probe lines |
| --- | --- | --- | --- |
| `1i64` | `?Int8` accepted | `Int8` rejected | `run.py:1700`–1701 |
| `128i8` | `?Int64` accepted | `Int8` rejected as out of range | `run.py:1703`–1704 |
| `1.0f64` | `?Float32` accepted | `Float32` rejected | `run.py:1705`–1706 |
| `1i64` and `1u64` | `??Int8` and `?Int8` respectively accepted | An Int64 variable as `?Int8` is rejected | `run.py:1698`–1699 and `run.py:1702` |
| Unsuffixed integers | `127` accepted as `?Int8` | `128` rejected as out of range | `run.py:1707`–1708 |

**Specification.** The suffix tables at `docs/Chapter_01_Lexical_Structure.md:316`, `:319`, `:390` and `:391` fix the integer and float types in these examples. See also the suffix rules at `docs/Chapter_01_Lexical_Structure.md:251` and `:326`. Int8 ends at 127 under `docs/Chapter_02_Types.md:78`. The same chapter defines the optional spelling at `:1637` and permits supplying a T where Option<T> is expected at `:1648`. Its numeric conversion rule at `:2803` distinguishes contextual inference from implicit numeric conversion. The discrepancy depends on the suffix already specifying the literal type. Contextual typing of unsuffixed literals remains appropriate.

**Implementation.** Paths below start at the cjcj checkout.

1. Direct integer and float checks require an ideal literal or a matching suffix at `packages/sema/src/TypeCheckExpr/LitConstExpr.cj:97` and `packages/sema/src/TypeCheckExpr/LitConstExpr.cj:135`.
2. The boxed integer path at `packages/sema/src/TypeCheckExpr/LitConstExpr.cj:106` calls `IsLitBoxableType`. It descends into Option at `packages/sema/src/TypeManager.cj:2221`–2222 and accepts two integers or two floats at `packages/sema/src/TypeManager.cj:2214`–2216. For a float, the recursive check at `packages/sema/src/TypeCheckExpr/LitConstExpr.cj:37` falls through to that same permissive predicate at `packages/sema/src/TypeCheckExpr/LitConstExpr.cj:44` after a suffix mismatch.
3. `GetInnerNumericType` descends through Option at `packages/sema/src/TypeCheckExpr/LitConstExpr.cj:17` and picks the inner numeric type at `:22`. The assignments at `packages/sema/src/TypeCheckExpr/LitConstExpr.cj:107` and `:145` happen before the range checks at `:345` and `:347`. In the integer case `packages/sema/src/CalcConstExpr.cj:73` uses the newly assigned type. Thus 128 is checked against Int64.

The three SAT witnesses at `run.py:555` cover the two primitive families and the range consequence. Within the modeled domain the SMT proof characterizes the difference by positive boxing depth, a non-ideal suffix, distinct types in one numeric family and a value fitting the destination. Float examples use exactly representable 1.0. A targeted fix would enforce the suffix at the unwrapped numeric target before replacing the literal type. Retain the permissive contextual path for ideal literals.

## A1. The standalone array helper accepts an empty literal at a positive fixed length

**Source-level discrepancy only.** `docs/Chapter_02_Types.md:2102` requires a VArray literal to match its declared length. In the public helper `packages/sema/src/TypeCheckBuiltinExpr.cj:400`–402 an empty array immediately succeeds. The size comparison at `packages/sema/src/TypeCheckBuiltinExpr.cj:416` is unreachable for that case. The modeled witness at `run.py:621` uses zero elements and declared length 2. For valid element types, the two modeled size rules disagree exactly when the literal is empty and the declared length is positive.

The compiler dispatch at `packages/sema/src/TypeCheckExpr/TypeChecker.cj:721` calls the context-taking method, which checks length at `packages/sema/src/TypeCheckExpr/ArrayLit.cj:64` and records failure at `:70`. In the probes at `run.py:1694`–1697, `[]` fails for `VArray<Int8, $2>`, succeeds for `VArray<Int8, $0>` and succeeds for `Array<Int8>`. The two-element literal passes for length 2. I found no user-visible acceptance through the standalone helper. Moving its size check ahead of the early return would align the two implementations.

## Reproduction and coverage

```sh
export TMPDIR=/root/cj_build/.tmp_work
python3 /tmp/wave25_codex_formal/sema_remaining_100pct/run.py
python3 /tmp/wave25_codex_formal/sema_remaining_100pct/run.py --audit --probes
```

The default run needs Python 3.10+ and z3-solver, tested with Z3 5.5.0. It verifies file hashes and function declarations at exact lines in `CJCJ_ROOT`, defaulting to `/root/cj_build/wt_010_cjcj` at `b95b8ae0e8b6bfb694856bd3b7fbf73b275d6863`. Spec citations use `/tmp/cangjie_spec` at `06fecbb8e697f70925eaee9b29ed5fbb7ad052d8`.

The audit recomputes the prior path set with `scripts/check_source_anchors.py` from `/root/cj_build/cjcj-formal` at `98e34b5bf9d6c3b39450e29fa419ed9ce79fe8ee` and reads `/tmp/wave24_codex_formal/sema_flow_patterns_generics/anchors.json`. The default run uses the stored prior path set. Counts follow the production filter in `scripts/coverage_report.py:100` for files under `packages/sema/src/`.

| Coverage | Unique production files |
| --- | ---: |
| Existing formal manifests | 112 |
| Additional Wave 24 files | 39 |
| Additional Wave 25 files | 84 |
| Combined | **235 / 248 (94.76%)** |

The 112 Wave 25 entries cover 239 declarations. The 28 overlaps connect new models to the main checkers. The denominator includes the five files under capitalized `Test/` counted by the repository filter. This suite adds no test files. Coverage measures files with at least one anchored decision. It does not establish full correctness of any file.

The optional integration run uses `target/release/bin/cjc` version `1.2.0-alpha.20260721165458 (cjcj)` and `SEMA_SDK`, defaulting to `/root/cj_build/v010_work/v5_build/stage1_sdk/cangjie`. All 28 compilations matched the recorded exit statuses and expected diagnostic fragments. Each uses a fresh directory under TMPDIR and `--output-type=staticlib`. Expectations include the observed I1 acceptances, so fixing them will require updating both the probes and the implementation model.

## Proof scope

The default run checked **64 SMT obligations, 33 rejected mutations, 21,079 finite comparisons and 29,137 states across seven machines**. Each proof requires satisfiable premises and an unsatisfiable negated claim. Each mutation must violate the contract on a concrete input, then the intact transition must reject that same input and output together. Timeouts, unknown results, missing witnesses and source drift fail the run. The four expected SAT discrepancy witnesses are reported separately. State exploration checks every reachable state, terminal condition and strictly decreasing rank for the specified finite domain.

| Model group | Decisions and bounds |
| --- | --- |
| `operators`, `assignment` | Extracted numeric, comparison, compound and overflow tables. Primitive signature agreement, lexical shadowing, equal-input member preference, speculative rollback, tuple shape, shift bounds and result subtyping. Lvalue traces cover plain, overloaded, external and short-circuit updates. They assume the lowerer honors shared expression identities. |
| `inference`, `aggregates` | Integer range and sign-extension laws for 8, 16, 32 and 64 bits. Two-operand primitive contexts, tuples and arrays through four elements, range endpoint hints, step diagnostics, constant VArray bounds and optional chains through six selectors. |
| `lookup`, `exports` | Four access levels and package relations, instance and static lookup, extension gates, resolved-name priority, inline references, linkage and exported type closure over all 512 three-node directed graphs. |
| `inheritance`, `platform` | Parent lists of length four over five parent categories, including all prefixes. Named parameters, modes, interface return intersections on eight-bit type sets, simultaneous substitution, common and specific declarations and API version gates. |
| `arkts`, `java`, `foreign_types`, `objc`, `wasm` | Selected wrapper and property rules, generated visibility, foreign parent restrictions, interface defaults, array and cast routing, nested types and accessor signatures. These model compiler decisions without executing foreign runtimes. |
| `caches`, `effects`, `workers` | Cache publication for four requests across six keys plus flush, command and resume typing, quote encoding, and four-body schedules with sizes 1, 2, 4 or 6 and budget 4. A small tail task may exceed budget. The scheduling invariant concerns unique claims and exact accounting. |

These are hand-written abstractions with some tables and structural checks read directly from source. They exclude general AST equivalence, complete overload resolution, arbitrary generic constraint solving, floating-point rounding and backend execution. No compiler sources were changed.
