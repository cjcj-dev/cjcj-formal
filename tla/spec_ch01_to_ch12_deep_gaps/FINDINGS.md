# Wave 25 · Chapters 1–12 deep conformance checks

**W25-01 is a reproducible evaluation-order discrepancy.** In ordinary assignment to a property or an indexed location, this compiler can run left-side effects even when the right side throws. Seven output lines across two programs expose the issue.

**Verified exit 0.** The run checked 71 specification passages and 73 declarations in 44 compiler files. All 20 proof obligations returned UNSAT and all 38 violated-invariant controls returned SAT. The 35 compile-only probes yielded 4 expected acceptances, 30 expected rejections and 1 observation. Across 7 executables, 357 of 364 trace lines conformed and 7 reproduced W25-01.

Run from any directory with Python 3 and `z3-solver`.

```sh
python3 /tmp/wave25_codex_formal/spec_ch01_to_ch12_deep_gaps/run.py
```

The runner uses `/root/cj_build/wt_010_cjcj/target/release/bin/cjc`, with libraries and tools from `/root/verify_each_work/sdk`. Builds have independent working directories under `TMPDIR=/root/cj_build/.tmp_work`. The observed target was x86_64-unknown-linux-gnu, compiler 1.2.0-alpha.20260721165458 (cjcj), Z3 5.5.0.

A zero exit verifies the regression baseline. The runner prints every known difference as `XFAIL` and checks the exact line number, specification result and compiler output. A new difference, a missing difference after a compiler fix, an unavailable tool, an unexpected diagnostic, or an inconclusive proof fails the run. Add `--strict` to fail on the known differences too. See `verification.txt` for the recorded run.

## W25-01 · Ordinary assignment executes the receiver or index too soon

All specification paths below are relative to `/tmp/cangjie_spec/docs`. Compiler paths are relative to `/root/cj_build/wt_010_cjcj`.

**Normative derivation.** Chapter 4, *Assignment Expressions*, `Chapter_04_Expressions.md:3301`, puts the right operand before the left operand of ordinary `=`. Within the left operand, *Index-Access Expressions* at line 1940 evaluates the base before the index. *Question-Mark Operator* at lines 2114, 2120 and 2131–2136 expands optional assignment into a match. Only the successful arm executes `v[b] = e2`, so the option test precedes both effects and `e2` precedes `b`. Chapter 10, *Index-Operator Overloading*, `Chapter_10_Overloading.md:1052,1079`, maps the assigned expression to the named `value` parameter. It gives no exception to the ordinary assignment rule.

**Witnesses.** B is the receiver, I the index, V the assigned expression, G the getter and S the setter. R and C are optional root and child lookups. A period marks normal completion and an exclamation mark means the probe caught the exception from V.

| Source location | Operation | Required | Observed |
|---|---|---|---|
| `probes/order.cj:15` | `base()[index()] = value()` | `VBIS.` | `BIVS.` |
| `probes/order.cj:19` | `base().p = value()` | `VBS.` | `BVS.` |
| `probes/order.cj:24` | `Array` element write | `VI.` | `IV.` |
| `probes/order.cj:28` | Throwing value, ordinary subscript | `V!` | `BIV!` |
| `probes/order.cj:30` | Throwing value, present optional subscript | `V!` | `IV!` |
| `probes/options.cj:26` | Both options present, both fallback settings | `RCVIS.` | `RCIVS.` twice |

**Compiler evidence.** The relevant source paths all put left-side work before the assigned expression.

- `packages/sema/src/Desugar/DesugarBeforeTypeCheck.cj:403-406` builds the optional match. `packages/sema/src/Desugar/DesugarInTypeCheck.cj:537-576` constructs a subscript setter call, adding indices at line 560 and appending the right operand as `value` at lines 567–571.
- `packages/chir/src/translate/TranslatorMember.cj:626-650` translates the receiver before calling the argument translator. `packages/chir/src/translate/TranslatorCall.cj:817-831` translates the argument list in sequence.
- The direct setter paths also show this ordering. In `packages/chir/src/translate/TranslatorAssignment.cj:140-148` the property receiver precedes the right operand. Lines 170–191 translate the subscript base, indices and then the right operand. The traces establish the observable behavior independently of which path handles each call.

**Boundary checks.** In the same program, plain field and `VArray` writes evaluate V first, matching `TranslatorAssignment.cj:73-74,256-261`. The absent option skips both I and V. Compound writes correctly evaluate the lvalue once before the right side, as required by *Assignment Expressions* lines 3307 and 3443. The control `setter_lhs_first` produces a SAT counterexample with a present receiver and ordinary assignment. A correction should preserve the option guard and compound-assignment behavior while staging an ordinary assigned value before the receiver and indices within the active arm.

## What Wave 25 adds

I checked the Wave 19 chapter suites under `/root/cj_build/cjcj-formal/tla/spec_ch*`. The table identifies the earlier coverage and the extra distinctions exercised here. `clauses.json` records the exact heading and text of each checked passage.

| Wave 19 coverage | Wave 25 checks and specification locations |
|---|---|
| Ch01 operator grammar and Ch03/04 arithmetic, shift bounds and binary short-circuit rules | Ch01:601 and Ch04:2316,2349,2523–2529,2593–2600,2939–2985. Compare widened arithmetic with consecutive Int8 wrapping operations. Check signed and unsigned fill at widths 8, 16, 32 and 64 with a full-width count guard. Invalid shifts must fail even under wrapping. Live counts include −256, 256 and 2³². |
| Ch03/04 optional lvalue eligibility and a single coalescing expression | Ch04:1987,2013,2114,3123,3636,3673–3678. Check all eight root, child and fallback combinations, including skipped index, getter, setter and final fallback effects. See W25-01 for the successful assignment arm. |
| Ch03/04 receiver mutability and Ch05/10 transitive variable capture | Ch03:261, Ch05:1885,1919,1953–1958, Ch07:384, Ch08:526,604,991. Test implicit fields, a local function, method capture, explicit `this`, struct setters and an extension that shadows a field with a local snapshot. |
| Ch06/07 property declaration and override legality, Ch08/11 general visibility | Ch06:2676,2939,2981, Ch07:392,453,501,561, Ch10:809,1052–1079, Ch11:303. Exercise partial overrides via a base-typed receiver and independently private index overloads. Test write-only and read-only forms, a narrowed override, default `value` and non-Unit setter results. |
| Ch12/15 two-resource cleanup and lock depth | Ch12:423,429,477. Compare nested exception saving with a flat priority rule over three handles. Run 4 acquisition outcomes × 8 close-failure masks × 4 initially closed choices × 2 body outcomes. Each line checks attempts, body entry, all releases, caught message and finally. The model covers `Exception` and one initially closed handle at most. |
| Ch12/15 basic reentry and future completion | Ch04:1699,1707 explicitly refer to Ch15. The supplementary clauses are Ch15:98,164,198,375,430–446. A competing thread calls `tryLock` during return evaluation, after a caught inner throw, and after worker completion. Two calls to `get()` check the same value or exception message. No sleep or scheduler ordering is assumed. |
| Ch02/09 tuple covariance and Ch03/04 match coverage | Ch02:879,1183,2068–2083,2152, Ch04:466,766, Ch09:203. Check nested equality, unavailable function equality, nested binding, arity and constant or enum compatibility. Test VArray length and element identity, snapshot copying, constant bounds, inner-copy assignment and tuple destructuring rejection. |

**VArray equality is an observation.** Chapter 2, *VArray Type* lines 2058–2089, defines type identity and copying. The explicit elementwise value equality rules for tuples and arrays are in *Tuple Type* line 879 and the Array discussion at line 1800. I found no corresponding guarantee for `VArray == VArray`. The compiler rejects the expression in `cases.py` (`varray_equality`). The runner records that baseline separately. See `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:256-273,762-764,829` for the tuple-specific equality handling.

## Evidence and limits

The SMT checks compare hand-written mathematical specifications with independent encodings of the selected rules. Each query first checks that its domain is satisfiable, then asks for a difference. Each negative control changes a rule and must produce a concrete SAT witness. The bit-vector witnesses print raw unsigned bit patterns. Negative signed counts can therefore appear as large positive integers.

The live checks compile each static case separately and require a source diagnostic for an expected rejection. They also build and execute seven programs. The models establish properties within their stated domains. The live executions sample this compiler and SDK, and the declaration anchors check source locations. Neither establishes correctness of every compiler path, target or possible concurrent schedule.
