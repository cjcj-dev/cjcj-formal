# Constant evaluation and annotations

Run `python3 run_spec_ch16_ch17_const_eval_anno.py` from this directory with Python 3 and `z3-solver` (tested with 4.13.3). The checkout is selected by `--cjcj PATH`, then `CJCJ_ROOT`, then `/root/cj_build/wt_010_cjcj`. The runner reads the checkout. It uses the JRE and jar under `/tmp/npt_tlc_dl` when present and reports a skip if Java or the jar is unavailable. TLC, including its trace files, runs in disposable directories under this suite. No compiler build is required. The saved run in [verification.txt](verification.txt) includes all findings and proof outcomes with Z3 4.13.3.

## Rule ledger

Line numbers are one-based in the bilingual Markdown files under `/tmp/cangjie_spec/docs`. Section names follow their English headings. Chapter 16 and Chapter 17 are the primary sources. Arithmetic details have their own source. The rules below are the basis for the reference predicates, including where the checkout behaves differently.

### Chapter 16 · Chapter_16_Constant_Evaluation.md

| Section and lines | Rule |
|---|---|
| `const` Variables 8–20, 39, 59 | A global, local or static member const requires a const initializer at definition. Its type may be inferred and must support the expression. No const variable in an extension or as an instance field. |
| `const` Variables 90, 126 | Read instance members and call non-mut methods in ordinary code. Forbid mut calls and writes through the binding, including arbitrarily nested members. |
| Const Expressions 151–166 | Only the listed forms qualify. Numeric, Bool, Unit, Rune and non-interpolated String literals qualify. Tuple and array literals require constant elements. An array literal must have a type other than Array. |
| Const Expressions 170–182 | Const bindings, const-function parameters and locals, const function names, conforming lambdas and returned function expressions qualify. Calls require a constant function expression, a const callee including constructors, and all constant arguments. Enum constructors allow zero or all constant arguments. |
| Const Expressions 186–202 | Arithmetic, relational and bitwise operators on the listed scalar types require constant operands. Every nested expression in if, match, try, throw, return, is and as must qualify. Allow non-property member access, tuple indexing, this/super in const functions or init, and const instance calls with constant receiver and arguments. |
| Const Contexts 210–216 and Const Functions 224, 251–259 | A const initializer requires compile-time evaluation. Const functions run normally elsewhere, including with nonconstant arguments. Ordinary signature and overload rules apply. Expression eligibility and producing a value are separate checks. |
| Const Functions 230–247 | A declared const function needs its modifier. Restrict its body to declarations, const expressions and the init exception. Local let and const are allowed, var is forbidden. External reads require const bindings. Instance functions and init may additionally read the current type's instance fields. This is the modeled purity restriction. |
| Const Functions 263–267 | Scalar types above and enums support const instance methods. A struct or class needs const init. A struct const method cannot be mut and a class const method cannot be open. |
| Const Functions in Interfaces 305–313 | A const requirement needs a const implementation. An ordinary requirement admits either. Using an interface const member requires a constrained type argument or variable in the generic-constraint setting. |
| `const init` 332–355 | A class must have no instance var. Struct var fields are possible. Instance field defaults must be constant. A superclass requires an explicit const constructor call or an implicit parameterless const one, including Object(). Only instance field assignments are permitted. Their right sides still obey the expression rules. |

### Evaluation results and errors

Chapter 16 §Const Expressions 190 allows try and throw. Chapter 16 §Const Contexts 210–216 requires an evaluated initializer. The model derives failure when an uncaught exception prevents a value. A recovered ordinary exception can produce a value. The chapters specify no interpreter fuel or recursion cutoff.

Chapter 4 `Chapter_04_Expressions.md` §Arithmetic Expressions 2349, 2517–2529, 2588–2600 supplies integer semantics. Division truncates toward zero and remainder is derived from the quotient. Default overflow mode is throwing. The scoped attribute overrides the compiler option. Detectable throwing overflow is a compile-time error. Wrapping reduces modulo the width and saturation clamps. For MIN times −1 in either order and MIN divided by −1, throwing fails, wrapping yields MIN and saturation yields MAX. MIN remainder −1 is zero in every mode. See also §`throw` Expressions 1620 for the zero divisor example. The suite treats uncaught division or remainder by zero as failure to produce a value. Chapter 16 does not prescribe a particular diagnostic string.

Chapter 4 §Increment and Decrement Expressions 2209 and §Coalescing Expressions 3129 explain the assignment and match sugar. Acceptance of an increment on an init field or a constant coalescing expression alone establishes no discrepancy.

### Chapter 17 · Chapter_17_Annotation.md

| Section and lines | Rule |
|---|---|
| Annotations 6, 34–47, 53 | Annotations apply to declarations. Try a macro first, then an annotation. Failure of both is an error. Qualified names are possible. Brackets contain a nonempty positional or named list with optional trailing comma. |
| Custom Annotations 67–85 | The built-in `@Annotation` marks a class only. Exclude abstract, open and sealed. At least one instance const init is required. These lines impose no public-only restriction. |
| Custom Annotations 96–100, 136–151 | Plain `@Foo` is visible by reflection. `@!Foo` is also visible during compilation. Build a valid instance with the selected const init and constant arguments following positional and named binding rules. Omission of brackets is allowed for a parameterless constructor. |
| Custom Annotations 166–172, 194 | Multiple applications on the same target are legal. Preserve occurrences without assuming metadata order. Metadata is local to its declaring type and is not inherited. |
| Custom Annotations 212–265, 269–310 | The named variadic target list is an Array of AnnotationKind. Omission permits all listed categories. An explicit list permits only included categories. The target container is special metadata. Check its elements separately from the ban on ordinary const Array literals. |

The ten custom target categories in the proof have this bit order.

| Bit | AnnotationKind | Declaration |
|---|---|---|
| 0 | Type | class, struct, enum or interface |
| 1 | Parameter | member function, constructor or global function parameter |
| 2 | Init | constructor |
| 3 | MemberProperty | member property |
| 4 | MemberFunction | member function |
| 5 | MemberVariable | member variable |
| 6 | EnumConstructor | enum constructor |
| 7 | GlobalFunction | top-level function |
| 8 | GlobalVariable | top-level variable |
| 9 | Extension | extension |

The Parameter bullet at line 233 names member functions and constructors. The example at 291–303 explicitly allows a top-level parameter, which the model includes. Local function parameters are outside that set. An explicitly empty target list has no members under the literal rule at 310. Even if the empty list were ill-formed, allowing applications everywhere would still exceed that rule. The chapter gives a built-in placement rule for `@Annotation`. It does not define a target table for unrelated compiler attributes. The overflow attributes have the semantics cited in Chapter 4.

## What is verified

* `SpecConstAnno.tla` checks a reference judgment against a two-stage checker. Each input moves from unchecked through shape checking to a terminal decision, including rejected inputs. The terminal self-loop preserves the decision. The config enables both implications. The 1,132 inputs span variable, expression, function, init, annotation definition, application and evaluation cases. Booleans summarize prerequisite subtrees, with absent children contributing true. The target sample includes omission, empty, each singleton, a pair and all targets.
* `state_checks.py` performs queue-based BFS independently, requires both verdicts for each family and compares every reached tuple, phase and verdict with the TLC dump. The normal graph has 3,396 states. Faults 1–4 respectively admit empty targets, drop Parameter, admit properties and reject tuples. Both engines must fail the expected invariant for each fault.
* `check_spec_const_anno_smt.py` asks Z3 separately for checker acceptance with spec rejection (soundness) and spec acceptance with checker rejection (completeness). Each requires UNSAT and also requires SAT for shared positive and negative inputs. Unknown and timeout fail. It checks all 1,024 explicit masks plus omission, an argument-list induction step with the empty prefix initialized to zero failures, and composition of expression legality with declaration and annotation checks. Integer proofs cover signed and unsigned 8/16/32/64-bit addition and subtraction including exact successful results, plus the signed 64-bit MIN and zero-divisor cases. Mutated checks must yield SAT.
* `source_checks.py` reads declarations from `anchors.json`, extracts selected guards and target dispatch names and queries each projected relation in both directions. Exact source lines are resolved at run time. Additional textual checks flag changed source shapes for review. Structural changes can require updating these projections. A missing mandatory anchor, failed proof, bad control or TLC divergence fails the suite. A source mismatch prints `[FIND-UNSOUND]` for excess acceptance or `[FIND-FP]` for excess rejection and leaves the exit status unchanged.

The model assumes resolved, otherwise well-typed syntax. Binding, type support, subtree legality, lambda conformance, constructor selection and successful evaluation are abstract inputs where no individual subproof is composed. The model checks metadata visibility and multiplicity as a contract. It does not execute reflection, prove termination or interpret arbitrary Cangjie programs. Source projections are limited to the named paths. The UNSAT results establish equivalence of the modeled checker and rule predicates within these domains. They do not certify the whole compiler.

## Comparison and reproduction

In `packages/sema/src/TypeCheckExpr/PackageCheck.cj:620–638`, overflow and usage checks precede const checking. Parser checks cover declaration form, modifiers and annotation syntax. `ConstEvaluationChecker.cj:230–282` walks annotations and const declarations. `TypeCheckExpr/TypeCheckAnnotation.cj:106–190` type-checks custom applications as calls and checks the target array. Target membership is deferred to `packages/chir/src/opt/ArenaLatePasses.cj:535–606`.

In `packages/chir/src/bchir/`, `ChirArena2BCHIR.cj:99–124` selects globals, functions and initializers for evaluation. `BCHIRLinker.cj:55–85` links and schedules them. `BCHIRInterpreter.cj:1289–1325,1352–1362` handles zero divisors, delegates arithmetic to `../OverflowChecking.cj` and dispatches throwing overflow. Lines 650–676 report unhandled exceptions. Lines 49–52 and 510–514 enforce implementation limits. The overflow and zero-divisor probes establish rejection by the compiler. Earlier passes can diagnose these cases before BCHIR.

The runner lists the locations for each discrepancy. The following notes explain the interpretation used for borderline cases.

* **Nested const initializers.** Chapter 16 line 170 includes parameters and locals. A runtime call may supply a parameter value unavailable at compilation. The `weak-param` result is conditional on this reading. The paired `param-let` case uses a local bound directly to the literal 1.
* **VArray.** Chapter 16 line 194 lists tuple indexing only. Chapter 2 §VArray Type 2068 allows general indexing without designating it a const expression. For `varray-size`, Chapter 2 §Getting VArray Length 2180 describes size without classifying it as a property. The reported FP assumes intrinsic non-property member access, consistent with lowering to an integer literal. A property classification removes that finding.
* **Extensions.** Chapter 8 §Extension Members 396 treats functions added by an extension as members. The model applies the extended type's instance rules. Compare `extend-read` with `extend-this`.
* **Annotation traversal.** On a const function or constructor the general walker stops at the declaration. The body checker visits parameter defaults but omits their annotations. Compare `bad-regular-param` with `bad-param-anno`, `bad-param-used`, `bad-init-param` and `ctor-arg`. A warning on `nonpublic` leaves the declaration accepted.

The optional `probes.py` contains 61 small programs and a baseline of actual compiler decisions, with 22 accepted and 39 rejected. It checks for changes against that baseline, including existing discrepancies. It uses a separate temporary directory per compilation and runs outside the fast proof command. To reproduce selected observations with the inspected environment, run

```sh
export CJC=/root/cj_build/wt_010_cjcj/target/release/bin/cjc
export CANGJIE_HOME=/root/verify_each_work/sdk
export LD_LIBRARY_PATH="$CANGJIE_HOME/runtime/lib/linux_x86_64_cjnative:$CANGJIE_HOME/lib/linux_x86_64_cjnative"
python3 probes.py bad-regular-param bad-param-anno empty-target wrong-target
```

Omit probe names to replay all cases. An alternate source checkout for the fast runner does not change the separately selected compiler binary.
