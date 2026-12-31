# Compiler branch mutation results

**34 of 50 mutants were killed (68.00%). 16 survived.** Each mutant changes one decision at a distinct source line.

Unit cases alone caught 8, bounded probes alone caught 12, and both caught 14. The five unmodified packages passed 132 unit cases and 8 bounded probes. Each mutant ran both groups for its own package.

## Coverage

Across seven files, 2,342 of 8,286 LLVM branch edges were taken (28.26%). Among the sampled decisions, 50 were evaluated and 36 had both outcomes. The sample covered 86 of 100 possible outcomes (86.00%). Unit tests exercised 73 outcomes and the probes added 13 more.

| Source | LLVM edges taken | Sample outcomes | Killed | Survived |
|---|---:|---:|---:|---:|
| CheckInternalTypeUse.cj | 53/134 (39.55%) | 15/18 | 5 | 4 |
| InitializationChecker.cj | 212/2104 (10.08%) | 11/16 | 3 | 5 |
| ConstEvaluationChecker.cj | 75/746 (10.05%) | 10/12 | 5 | 1 |
| ArenaFlatForIn.cj | 59/108 (54.63%) | 13/14 | 6 | 1 |
| ArenaRangeAnalysis.cj | 1005/2566 (39.17%) | 16/16 | 5 | 3 |
| ArenaLatePasses.cj | 130/1086 (11.97%) | 8/8 | 4 | 0 |
| CHIRSplitter.cj | 808/1542 (52.40%) | 13/16 | 6 | 2 |

The SDK emitted gcov counters with `cjc --coverage`. The edge counts come from `llvm-cov gcov -b -c` on unmutated sources, including short-circuit and generated control flow. Separate builds wrapped each selected Boolean expression once and recorded the first occurrence of each outcome per test group. The targeted sample overrepresents exercised paths.

## Surviving mutations

Outcomes refer to the original condition. Survival shows what these tests failed to distinguish. It does not establish that a branch is dead. Equivalence arguments below apply to the specific edit.

### M02 · `packages/sema/src/LegalityOfUsage/CheckInternalTypeUse.cj:32`

`remove guard` on `!visited.add(tyValue.objectId)`  
Observed **false**. The visited set prevents repeated traversal. Exercise shared type arguments and recursive aliases under a timeout. Acyclic inputs can hide the cost of removing this guard.

### M05 · `packages/sema/src/LegalityOfUsage/CheckInternalTypeUse.cj:140`

`< -> <=` on `AccessRank(ifaceLevel) < AccessRank(extendLevel)`  
Observed **true**. Equivalent for the current rank mapping. The extra assignment on equality writes the same access level because each level has a distinct rank.

### M06 · `packages/sema/src/LegalityOfUsage/CheckInternalTypeUse.cj:151`

`<= -> <` on `AccessRank(extendLevel) <= AccessRank(AccessLevel.INTERNAL)`  
Observed **false and true**. Likely redundant fast path. At INTERNAL the minimum of the member and extension ranks cannot pass the later check at line 163. A traversal counter could distinguish the extra work.

### M07 · `packages/sema/src/LegalityOfUsage/CheckInternalTypeUse.cj:155`

`&& -> ||` on `!member.TestAttr(Attribute.PRIVATE) && !member.TestAttr(Attribute.FROM_COMMON_PART)`  
Observed **false and true**. Use a public member from the common part with a private return type. A private member alone is screened again by its low rank.

### M11 · `packages/sema/src/LegalityOfUsage/InitializationChecker.cj:872`

`== -> !=` on `member.astKind == ASTKind.VAR_DECL && !member.TestAttr(Attribute.INITIALIZED)`  
Observed **false and true**. Empty constructors leave fields unset regardless of tracking. Test writes on one path and on every normal exit, including an early return.

### M12 · `packages/sema/src/LegalityOfUsage/InitializationChecker.cj:926`

`!= -> ==` on `member.astKind != ASTKind.VAR_DECL || member.TestAttr(Attribute.STATIC)`  
Observed **false and true**. Probe a constructor with a conditional assignment and an early return. Check the recorded completion state after restoring the outer scope.

### M14 · `packages/sema/src/LegalityOfUsage/InitializationChecker.cj:2502`

`|| -> &&` on `initFunc.TestAttr(Attribute.INITIALIZATION_CHECKED) || (initFunc.TestAttr(Attribute.COMMON) && !initFunc.TestAttr(Attribute.COMMON_WITH_DEFAULT))`  
Observed **false**. The current common constructors all have default bodies. Include a bodyless common constructor and one already marked as checked.

### M15 · `packages/sema/src/LegalityOfUsage/InitializationChecker.cj:2533`

`remove guard` on `opts.compileCjd`  
Observed **false**. Exercise declaration-only compilation with compileCjd enabled. The ordinary constructor probes use the default mode.

### M17 · `packages/sema/src/LegalityOfUsage/InitializationChecker.cj:2598`

`force false` on `funcDecl.TestAttr(Attribute.CONSTRUCTOR)`  
Observed **true**. All tested classes are common. When no constructor is collected, the fallback at line 2456 can emit the same error on the field. Check a non-common class and assert the diagnostic location as well as its kind.

### M20 · `packages/sema/src/ConstEvaluationChecker.cj:301`

`remove guard` on `!vd.isConst`  
Observed **false**. The top-level checker already selects constant declarations. Test a nonconstant local binding inside a constant function and inspect context membership.

### M27 · `packages/chir/src/ArenaFlatForIn.cj:132`

`== -> !=` on `first == 0`  
Observed **false and true**. The successor tests do not assert the source kind stored in the branch payload. Check OTHER for closed ranges and FOR_IN_EXPR for the other two loop forms.

### M34 · `packages/chir/src/opt/ArenaRangeAnalysis.cj:60`

`< -> <=` on `r.lo >= sign && Bits(r.hi) < length`  
Observed **false and true**. The prior rejection handles singleton indices equal to length. At length 4, the interval [3, 4] includes both a valid index and an invalid one. Require an undecided result, since the mutant incorrectly accepts the whole interval.

### M37 · `packages/chir/src/opt/ArenaRangeAnalysis.cj:128`

`< -> <=` on `widen && rhs.lo < old.lo`  
Observed **false and true**. The singleton inputs cannot extend the upper bound while tying the lower one. Widen [2, 3] with [2, 4] and require the lower bound to stay at 2.

### M38 · `packages/chir/src/opt/ArenaRangeAnalysis.cj:129`

`> -> >=` on `widen && rhs.hi > old.hi`  
Observed **false and true**. Widen [2, 3] with [1, 3]. The upper bound should stay at 3. A singleton cannot lower the minimum while tying the old maximum.

### M43 · `packages/codegen/src/CHIRSplitter.cj:228`

`remove guard` on `names.contains(name)`  
Observed **false**. Insert the same function twice into one partition. Assert that the second insertion returns false and the owner list stays unique.

### M50 · `packages/codegen/src/CHIRSplitter.cj:690`

`> -> >=` on `splitNum > bodyFuncCount`  
Observed **false**. Equivalent for this assignment. At equality, assigning bodyFuncCount to splitNum leaves its value unchanged.

## Scope and reproduction

Run `python3 /tmp/wave29_step_abc/cjcj_branch_mutation/branch_mutator.py`. Use `--jobs 1` for serial builds. Each invocation creates a new isolated batch under `/root/cj_build/.tmp_work/cjcj_mut/`. The runner copies source, prebuilt dependencies and native shims from the checkout. It compiles all production files of the affected package with `cjc -O0 --test` and excludes its original archive from the link.

The bounded probes enumerate visibility pairs, constructor field counts, constant reference flags, loop flags, signed-byte indices, join and widening cases, sanitizer settings and split partitions. They exercise the compiled implementation over finite domains. They provide no general proof of equivalence. Selected Phase5B cases and fixtures are extracted from the upstream tests so loop lowering can be tested directly and unrelated serialization helpers are unnecessary.

A failing case or test error after a clean baseline counts as a kill. Incomplete runs, timeouts and compilation failures block publication. The raw rate includes potentially equivalent mutants.

See `mutation_report.json` for file hashes, failing cases and outcomes by test group. `evidence.zip` contains the source diffs, command arguments, build logs, test logs and annotated gcov output.

For other packages, `--scan FILE_OR_DIRECTORY` prints one JSON record per candidate. `--emit FILE INDEX` writes a single mutated file to stdout. The index is one-based within that file. The scanner handles balanced parenthesized if conditions, skips pattern bindings and uses a heuristic for generic type arguments. Compile candidates before scoring them. The default build plan and probes are specific to this checkout.
