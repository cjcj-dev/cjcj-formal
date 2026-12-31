# Cangjie conformance findings

The workspace compiler accepts ordering comparisons on custom compilation variables and treats an explicitly empty annotation target list as unrestricted. The suite checks both differences as reproducible counterexamples. It also tracks six extra built-in variables and one ambiguity about array literals.

**Verified run.** The command below exited 0 with Z3 5.5.0. It completed 22 proofs, 15 violated-invariant controls, 20 compiler invocations, 36 checked diagnostics and six executable runs.

## Scope and provenance

The chapter numbers follow the files under `/tmp/cangjie_spec/docs`. Chapters 13–17 cover interop, metaprogramming (including `@When`), concurrency, constant evaluation and annotations. Package visibility comes from Chapter 11, included to cover the requested topic. All compiler paths below are relative to `/root/cj_build/wt_010_cjcj`.

`anchors.json` contains the literal bilingual Markdown headings, English clauses, line numbers, compiler symbols and SHA-256 digests of the cited source ranges. The runner checks all 64 clauses against their enclosing headings and all 45 source ranges before solving. Heading names below reproduce the English part of the respective heading.

## GAP-1 — Custom string comparisons permit ordering

**Rule.** `Chapter_14_Metaprogramming.md:1382`, **User-defined Condition Variables**, lines 1396 and 1400. A custom variable is a string and permits only equality and inequality.

**Implementation.** `packages/conditional_compilation/src/ConditionalCompilation.cj:299-303` passes the name to `CheckConditionOp` at line 432. `packages/conditional_compilation/src/ConditionalCompilationTables.cj:76-82` returns true for a name outside the built-in operator table. `packages/conditional_compilation/src/ConditionalCompilation.cj:387-395` implements the resulting string comparisons.

**Witness.** With `--cfg feature=xyz`, the live case `custom-ordering` builds and prints `7`. Each comparison must succeed for the definition to remain available.

```cangjie
@When[feature > "abc" && feature >= "xyz" && feature < "zzz" && feature <= "xyz"]
func value():Int64 {7}
main(){println(value())}
```

For a configured custom name and a string literal, Z3 finds the exact difference over the six comparison operators to be `>`, `>=`, `<` and `<=`. The ordinary `==` and `!=` controls run in `removed-import`. Restricting the fallback to those two operators would preserve the separate version-comparison table.

## GAP-2 — An explicitly empty target list allows every site

**Rule.** `Chapter_17_Annotation.md:56`, **Custom Annotations**, lines 212, 218 and 310. An omitted target permits all listed sites. A supplied list permits only its members. Under that wording, an explicitly empty list has no members.

**Implementation.** `packages/sema/src/TypeCheckExpr/TypeCheckAnnotation.cj:165-190` accepts the target array. `packages/chir/src/opt/ArenaLatePasses.cj:538-545` builds a set of declared targets. At `packages/chir/src/opt/ArenaLatePasses.cj:588-592`, `Check` allows an empty set unconditionally. The check loses the distinction between omission and an explicit empty array.

**Witness.** The case `empty-target` emits an object for both applications. The control `target-mismatch` with `[Type]` rejects the global function at line 2.

```cangjie
@Annotation[target: []] public class Mark {public const init(){}}
@Mark class C {}
@Mark func f():Unit {}
main(){f()}
```

Z3 compares a presence flag and ten-bit set with the CHIR set predicate. For valid constructors and arguments the predicates disagree exactly when the flag is set and the mask is zero. Preserving target presence in metadata would distinguish these cases. If empty is intended to mean unrestricted, the specification needs to say so.

## EXT-1 — Six additional built-in conditions

`Chapter_14_Metaprogramming.md:1273`, **Compiler-built-in Condition Variables**, line 1278 lists seven names. The compiler adds `wasm`, `wasm_stack_switching`, `wasm32_wasi`, `wasm32_wasip2`, `wasm32_wasip3` and `wasm32_js`. See `packages/conditional_compilation/src/ConditionalCompilation.cj:20-25` and `:99-107`, and `packages/conditional_compilation/src/ConditionalCompilationTables.cj:5-19` and `:35-40`. The suite extracts both sets and compiles an OR of all six without custom configuration. On the tested Linux target the guarded missing import disappears. This is a portability extension. The test makes no claim about execution on a WebAssembly target.

## AMB-1 — Meaning of the Array exclusion

`Chapter_16_Constant_Evaluation.md:146`, **Const Expressions**, lines 164–166 describe array literals with constant elements and a parenthetical exclusion for type `Array`. The exclusion could qualify either the literal or its elements. `packages/sema/src/ConstEvaluationChecker.cj:726-734` calls `IsStructArrayExpr` on the literal itself, with the type test in `packages/ast/src/Types.cj:562-568`. The compiler rejects `const a = [1,2]` even though both elements are integers. It accepts `const a:VArray<Int64, $2> = [1,2]` and indexing the second element prints `2`. This agrees with the literal-type reading. The suite records the ambiguity separately from the two rule differences.

## Other checked rules

| Chapter and exact English heading | Rule and evidence | Compiler source |
|---|---|---|
| 11 **Modifying Top-Level Members**, 219–231, 257 | File, package, descendant, other same-module package and external scopes. Two-file tests reject private lookup and accept default internal lookup. | `packages/modules/src/ModulesUtils.cj:57-83`, `packages/modules/src/ImportLookup.cj:513-518`, `packages/sema/src/TypeCheckAccess.cj:96-101` and `:415-419`, `packages/sema/src/LookUpImpl.cj:301-310` |
| 13 **`unsafe` Context**, 35 and **The `foreign` Keyword and `@C`**, 116, 122 | Calls need unsafe context. Named parameters are rejected. | `packages/sema/src/FFI/CFFICheck.cj:409-411` and `:512-536` |
| 13 **Primitive Types**, 390, **`Array` Type**, 544 and **`VArray` Type**, 580, 595 | All 16 single-argument signatures over Int32, Unit, Array of Int32 and VArray of two Int32 elements. Z3 partitions them into four valid and twelve invalid cases. | `packages/sema/src/FFI/CFFICheck.cj:404-421` and `:435-469` |
| 14 **Macro Declarations**, 387–399 and **Macro Scope and Package Imports**, 832–838 | Public one- or two-parameter Tokens form. Check excess arity, missing public, wrong parameter type and exported ordinary function. | `packages/parse/src/ParseDecl.cj:160-162`, `:765-779`, `:820-865` |
| 14 **Nested and Recursive Macros**, 928 | The outer probe returns 42 only after a multi-token inner call reduces to a single token. | `packages/macro/src/MacroEvaluation.cj:339-344` and `:518-542` |
| 14 **Conditional Compilation**, 1252, 1262 and **Multi-condition Compilation**, 1515 | Filter imports before resolution. Reject a directive emitted by a macro. Exercise logical operators with test, debug and custom variables. | `packages/frontend/src/CompileStages.cj:86-92`, `packages/conditional_compilation/src/ConditionalCompilation.cj:226-232` and `:462-478`, `packages/macro/src/MacroExpansion.cj:85-97` |
| 15 **Creating Threads**, 39, 98 and **Generic Class `Future<T>`**, 164 | A mutable local capture fails. A successful spawn constructs and returns the submitted future. Its typed get returns 42. | `packages/sema/src/Diags.cj:126-130`, `packages/sema/src/TypeCheckExpr/SpawnExpr.cj:91-99`, `packages/chir/src/translate/TranslatorExpr.cj:358-372` |
| 15 **`synchronized`**, 430–446 | Acquire before the body and release once on normal exit, return, break, continue or throw. The live return test reacquires the same mutex from the parent. | `packages/sema/src/Desugar/DesugarBeforeTypeCheck.cj:255-279` |
| 15 **Data Race**, 489 and **happens-before**, 511, 532, 560, 599 | Transitive closure orders the child write before a parent read following successful get. The termination edge is a runtime assumption in this model. | `packages/chir/src/translate/TranslatorExpr.cj:370-371` connects the future to the spawn. The runtime ordering is modeled separately. |
| 16 **`const` Variables**, 14, **Const Expressions**, 162, 178, 186, **Const Contexts**, 210–216 and **Const Functions**, 224, 247, 251 | Check nested operands, const calls, local let versus var, interpolated strings and a runtime-only call in a const initializer. | `packages/sema/src/ConstEvaluationChecker.cj:334-345`, `:697-710`, `:737-786`, `packages/chir/src/opt/ArenaConstEval.cj:101-130` |
| 17 **Custom Annotations**, 85, 136, 147, 166, 229–265, 310 | Require a const constructor and const arguments. Permit repeats. Enforce nonempty target lists. | `packages/sema/src/TypeCheckClassLike.cj:81-96`, `packages/sema/src/ConstEvaluationChecker.cj:264-282`, `packages/chir/src/opt/ArenaLatePasses.cj:535-606` |

## Reproduction and proof boundaries

```sh
export TMPDIR=/root/cj_build/.tmp_work
python3 /tmp/wave24_codex_formal/spec_ch13_to_ch17_conformance/run.py
```

The runner requires Python 3 with `z3-solver`. It uses the existing `target/release/bin/cjc` (cjcj 1.2.0-alpha.20260721165458, x86_64 Linux) for both compiler entry points. It links the libraries and tools from `/tmp/final_stack_v5/sdk/cangjie` into a temporary SDK view. Each probe has a fresh working directory under `TMPDIR`. The harness deletes the temporary tree on completion. It does not rebuild the compiler or establish binary reproducibility.

`models.py` extracts the visibility predicates, macro arity limit, condition names and operator table from source. It uses hand-written abstractions for other branches. `machines.py` reads the frontend phase sequence, checks the CHIR future identity and counts unlock calls in the desugared finally block. It proves macro readiness and two-thread lock safety by induction, with unbounded child counts and lock depths. The future model covers four events, a successful untimed get and a four-node memory-order graph. The arithmetic model uses signed 32-bit leaves and Int64 intermediate results. These abstractions cover selected clauses. They do not establish whole-compiler correctness, scheduler fairness or runtime memory ordering.

Every proof first checks satisfiable premises and then requires the negated property to be UNSAT. SAT mutation witnesses demonstrate that weakened checks admit violations. They are synthetic controls. GAP-1 and GAP-2 have separate SAT witnesses and compiler reproductions. Exit zero means the proofs, controls, source checks and observed behavior all match this baseline. Unexpected diagnostics, source drift, solver unknown, missing tools and changed outcomes, including fixes to pinned differences, fail the run.
