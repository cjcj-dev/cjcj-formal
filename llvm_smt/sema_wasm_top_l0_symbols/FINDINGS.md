# Wave 30 · Symbol & Branch Formal Suite 3

The local coverage engine scored **14 of 14 declarations at L2**. They account for **1,725 source decision points** in the Wave 29 inventory. The suite discharged **539 Z3 obligations**, visited **16,712 finite states** across its machines, and **rejected 32 negative controls**. The 27 additional SAT witnesses include expected exclusions and conditional cases. They do not represent 27 confirmed defects.

The most actionable results are the missing function-entry flags in clones, a macro parameter lost on a specialized clone path, unobserved AST children, conflicting explicit assembly registers, and differences between Wasm casts and the CHIR interpreter. No compiler sources were changed.

## Replay and evidence

Run from any directory with Python 3 and z3-solver. The verified run used Z3 5.5.0 and checkout `224797475024658c3b0921d0011720694ea41111`. Paths below are relative to `/root/cj_build/wt_010_cjcj`. The manifest binds exact declaration lines and file digests, including supporting definitions.

```sh
export TMPDIR=/root/cj_build/.tmp_work
python3 /tmp/wave29_step_abc/sema_wasm_top_l0_symbols/run.py
python3 /tmp/wave29_step_abc/sema_wasm_top_l0_symbols/verify_coverage.py
```

The first command is read-only. A failed invariant, missing SAT witness, surviving control, solver timeout, unknown result, changed source or incomplete model fails the run. Each `MODEL` block has its own positive and negative evidence. `[FIND]` marks expected SAT witnesses for the audited snapshot. `REJECT` marks counterexamples to deliberately faulty behavior.

The second command runs the first in a subprocess and uses the sibling engine's `build_evidence.paired`, `extract_symbols`, `resolve`, `fingerprint` and `score`. It refreshes [replay.log](replay.log) and [replay_evidence.txt](replay_evidence.txt), a JSON receipt book. It checks the 12 target files with initial level L0 and verifies the exact decision counts and 14 L2 hits. The engine discovers external suites through Wave 24 and Wave 25 roots. This check passes the suite's parent through the Wave 25 input slot, hence the receipt key `wave25/sema_wasm_top_l0_symbols`. The shared engine, inventory and global evidence book are unchanged. Default scans require a configured discovery root and matching receipts to credit a new suite.

L2 measures properties of source-linked models. Decision counts describe the size of the source functions. They are neither executed-branch counts nor a claim of equivalence for arbitrary Cangjie programs. The suite extracts dispatch tables, guarded visits, field lists, builder instructions and runtime signatures. Priority rules, semantic helper contracts and numeric semantics also use hand-written models bound to the reviewed sources. It does not run a compiler, instantiate Wasm or link a runtime. Model states are summed across independent explorations. All solver input and witnesses are in the local Python files and log.

## AST and parsing

### Clone data loss

* **Entry flags disappear.** `ASTCloner.copyDecl` at `packages/ast/src/Clone.cj:1967` handles `FuncDecl` at lines 2066–2088. It copies neighboring flags at lines 2084–2087 but omits `isMainInvoke` and `isTestEntry`. Both default to false at `packages/ast/src/DeclNodes.cj:1014-1015`. The constructor at `packages/ast/src/Clone.cj:673-678` creates a fresh declaration. Z3 independently reproduces `source=true, clone=false` for each flag with an unmodified visitor. The flags are set at `packages/sema/src/TypeCheckExpr/ProgramEntry.cj:32` and `packages/macro/src/TestEntryConstructor.cj:447`. Entry selection reads them at `packages/chir/src/translate/DeclTranslator.cj:672`. Copy both flags for a faithful clone, or document a deliberate reset for generated entries. The model checks all 24 paired subtype guards, 109 field transfers, list and optional child behavior, inherited blocks and the body owner repair at line 2071.
* **Macro parameter lost before the factory.** `ASTCloner.makeNode` at `packages/ast/src/Clone.cj:1653-1768` has 111 concrete arms for 117 AST kinds. Only the six base tags `DECL CLASS_LIKE_DECL PATTERN TYPE EXPR NODE` fall back to `InvalidExpr`. Its macro parameter arm at line 1765 is correct. But `MacroExpandParam` extends `FuncParam` at `packages/ast/src/MacroNodes.cj:97-102`, so the declaration route at `packages/ast/src/Clone.cj:231-235` wins before line 313. `CloneDecl` at lines 587–609 lacks that tag. Z3 gives `tag=17, factory=17, clone=23` (InvalidDecl). The `as FuncParam` filter at line 2038 then drops that element. This is a concrete structural failure when cloning an unexpanded macro parameter. Add a dedicated declaration arm and retain the invocation copy at lines 2677–2678. The separate `ThisParam` specialization at lines 650–655 is present.

### Missing hash inputs

`ASTHasherImpl.Hash` at `packages/parse/src/ASTHasher.cj:980-1079` dispatches 80 tags. The model checks the cast and helper identity, custom exclave and assembly feeds, and the default assertion. Changing a field that never enters the hash gives an identical input sequence. The Z3 witnesses use equal common fields, including positions, and distinct child payloads 0 and 1. They do not depend on finding a collision in the hash algorithm.

| Input | Dispatch and omitted field | SAT result |
|---|---|---|
| Try expression | `packages/parse/src/ASTHasher.cj:1060` calls lines 712–723. Catch and finally data are included. Effect handlers from `packages/ast/src/ExprNodes.cj:574-576` are absent. | `tag=78, handlers 0→1, same hash` |
| Quote | `packages/parse/src/ASTHasher.cj:1031` calls lines 636–639. It hashes the common expression and quote position, omitting `exprs` at `packages/ast/src/ExprNodes.cj:395`. | `tag=77, exprs 0→1, same hash` |
| Parameter list | `packages/parse/src/ASTHasher.cj:1000` calls lines 417–422. The receiver modal at `packages/ast/src/DeclNodes.cj:829` affects `GetReceiverMode` at `packages/ast/src/ASTModalInfo.cj:78-80`. | `tag=99, NOT→FULL, same hash` |
| Direct command pattern | No `COMMAND_TYPE_PATTERN` arm. `packages/parse/src/ASTHasher.cj:1075-1078` calls `CJC_ASSERT(false)` then returns the accumulator in release builds. See `packages/utils/src/CheckUtils.cj:24-27`. | `tag=32, prior=7, after=7` in release. Debug asserts. |

These are structural omissions. A stale incremental build depends on the caller using the affected hash without another invalidator. Direct hashing of the command pattern may require a new caller when adding handler traversal. Other unmatched tags include base kinds, nodes handled outside this body hash and parser intermediates. Their absence alone does not establish a defect.

### Comment traversal

`CNodeWalker.VisitChildren` at `packages/parse/src/AttachComment.cj:120-1039` has 98 explicit cases, 426 guarded visitor calls, 19 indexed loops and 35 collection loops. The model checks tag/cast agreement, optional and alternate paths, child and separator bounds, broken-node and missing-position suppression, and the event sequence within one iteration. A missing case ends at `packages/parse/src/AttachComment.cj:1037`. With an unbroken parent and a present child, each of these yields `route=-1`.

| Tag | Skipped child source |
|---|---|
| 114 EXCLAVE_EXPR | Block at `packages/ast/src/ExprNodes.cj:614-621` |
| 115 INLINE_ASM_EXPR | Input and distinct output expressions at `packages/ast/src/InlineAsmNodes.cj:179-193` |
| 116 GLOBAL_ASM_DECL | Operand inputs at `packages/ast/src/InlineAsmNodes.cj:248-255` |
| 92 IF_AVAILABLE_EXPR | Argument and lambdas at `packages/ast/src/NodeX.cj:12-17` |

There is a separate omission at `packages/parse/src/AttachComment.cj:186-194`. With `thisParam=true, ordinaryParams=0` the walker emits only the parenthesis tokens. The receiver is stored separately at `packages/ast/src/DeclNodes.cj:827-832`. The effect on comments depends on whether that receiver is present during attachment. The skipped descendants cannot enter the candidate list through this parent. No particular final comment placement was assumed.

## Sema

Mode values follow `packages/ast/src/ASTModalInfo.cj:17-25`. The model uses 0 for NOT, 1 for FULL, 2 for HALF, −1 for unknown and −2 for an empty accumulator.

* **Different branch joins.** `CallSiteModeQuery.Evaluate` at `packages/sema/src/TypeCheckCall.cj:1349` joins all returning branches at lines 1513–1520. The later walk at `packages/sema/src/TypeCheckExpr/LocalModeAnalysis.cj:349-355` uses the copy-aware join in `packages/sema/src/ModalValue.cj:18-40`. A nonexternal non-Copyable FULL contributor and a Copyable NOT contributor yield `query=2, lifetime=1`. A FULL slot distinguishes them at `packages/sema/src/TypeCheckCall.cj:1608-1616` when neither the argument nor the matched parameter receives the Copyable exemption. This is a policy difference. Reachability requires a compatible common branch type.
* **External cast result.** `packages/sema/src/TypeCheckCall.cj:1523-1526` forwards the operand. `packages/sema/src/TypeCheckExpr/LocalModeAnalysis.cj:970-976` widens an external non-Copyable FULL operand. Z3 gives `operand=1, query=1, lifetime=2`. Early overload filtering may be more permissive. The later pass has additional region information, so this does not by itself prove a lifetime violation.
* **Cycle handling passed.** The 23 expression families plus the general tail cover 91 feasible priority paths. The suite checks modal overrides, constructors and callee types, property/receiver/setter precedence, type annotations, initializers, aliases, coalescing, Nothing, missing branches, lowered expressions and copy fallback. The two-declaration DFS machine and epoch invariant check `packages/sema/src/TypeCheckCall.cj:1422-1431`. A back edge dirties active frames and prevents caching their answers. Epoch arithmetic assumes no Int64 overflow.
* **Synthesis fallback is conditional.** `TypeChecker.Synthesize` at `packages/sema/src/TypeCheckExpr/TypeChecker.cj:280-566` covers 40 tags in two switches. Checks include broken/cache precedence, unsolved variables, early dispatch, desugaring, every typed handler, match bookkeeping, lambda failure, type lookups and the open name-reference fallback. A standalone `OptionalExpr` (tag 53, `packages/ast/src/ExprNodes.cj:1987-1990`) with no cache hit reaches lines 560–565. Debug aborts. In release `CJC_ABORT` is empty at `packages/utils/src/CheckUtils.cj:43-49`. The witness `storedType=false` then reaches a failing unwrap. Fresh nodes ordinarily have an initial type at `packages/ast/src/Node.cj:188`, and the enclosing optional chain has its own route at lines 484–488 of TypeChecker. No valid-input crash was established.
* **Conflicting assembly inputs.** `TypeChecker.SynthesizeInlineAsmExpr` at `packages/sema/src/TypeCheckExpr/InlineAsmExpr.cj:935-1267` records bound groups at lines 1068–1078 without checking duplicate insertion. Lines 1173–1181 independently add both input constraints. Lines 1211–1216 only deduplicate clobbers. For safe, well-typed, independent Int64 inputs in an unsafe context, both pinned to rax, with valid template and no options, Z3 gives `first=1, second=2, result=Unit`. The simultaneous constraints `rax=1 ∧ rax=2` are UNSAT. Check overlapping live inputs before emitting constraints, preserving legal late-output reuse. This is a missing semantic check irrespective of downstream diagnostics.
* **Unsupported target fallback.** At `packages/sema/src/TypeCheckExpr/InlineAsmExpr.cj:144-149` every non-AArch64 target uses the x86 resolver. Lines 936–937, 1013 and 1068 allow the model state `WASM32, ptr=32, in("rax"), result=Unit`. This is conditional on the target reaching the routine. A separate upstream exclusion could prevent it. The model also checks all seven options, sticky invalidity, CONST/SYM decisions, managed-reference and register gates, mutable lvalues, split types, ties, ABI clobbers, flags, memory, dialect, template success and invalid/Unit/Nothing results. Constraint ordering is enumerated for zero through three operands with symbolic prefix ranks for arbitrary lengths.

## Wasm32

### Numeric lowering

`ChirWasmEmitter.emitNumericCast` at `packages/wasmemit/src/ChirToWasm.cj:2041-2205` uses ten integer kinds including native Int/UInt, and Float16/32/64. This gives 169 numeric pairs. Rune and Boolean also participate in the carrier fallback. The models check all five strategy codes, the never-overflow override, width/sign tables, shift and mask narrowing, and all fallback opcode pairs.

All 100 integer pairs agree with a signed 65-bit reference over the complete source bit ranges, assuming canonical narrow inputs. CHECKED and THROWING panic outside the target range, SATURATING clamps, and NA and WRAPPING retain low bits. The panic helper ends in `unreachable` at `packages/wasmemit/src/WasmRuntimeHelpers.cj:926-930`. Metadata claiming no overflow is trusted by the emitter at lines 2050–2054. Its soundness at the producer is outside this proof.

For float-to-integer conversion the IEEE model checks NaN, infinities, truncation toward zero, exact powers-of-two limits and the native conversion's defined domain for arbitrary binary64 inputs. This includes promoted f32. The integer quotient model checks output bounds and panic selection. For integer-to-float and float-width conversions the suite checks RNE opcode selection at the physical carrier width. The following disagreements prevent an unconditional language-level proof.

| SAT input | Observed behavior and source |
|---|---|
| Float64 128.0 → Int8, WRAPPING | Wasm returns **127**. BCHIR returns **−128**. `packages/wasmemit/src/ChirToWasm.cj:2131-2143,2162-2170` uses the clamp path for all nonthrowing strategies. `packages/chir/src/bchir/BCHIRInterpreter.cj:728-730,1611-1624` wraps modulo the destination width. |
| Float64 +∞ → UInt64, WRAPPING | Same paths give **18446744073709551615** versus **0**. The LLVM path at `packages/codegen/src/TypeCastImpl.cj:846-865` also uses saturation outside THROWING. Resolve the cross-backend contract before changing one side. |
| Float64 127.5 → Int8, THROWING | Wasm truncates to **127**, no panic at `packages/wasmemit/src/ChirToWasm.cj:2143,2162-2177`. BCHIR checks the raw value at `packages/chir/src/bchir/BCHIRInterpreter.cj:1550-1556` and dispatches overflow at line 732. LLVM's upper bound at `packages/codegen/src/TypeCastImpl.cj:28,835-843` is 128. |
| Float32 2049 → Float16 | Wasm leaves **2049** in f32 at `packages/wasmemit/src/ChirToWasm.cj:707,2185-2188`. IEEE binary16 RNE gives **2048**. The Wasm scalar store also uses f32 at line 1180. This is a precision gap if binary16 rounding is required. The native type path distinguishes 16 bits at `packages/codegen/src/TypeCastImpl.cj:726-727`. |

### External ABI

`ChirWasmEmitter.emitExternalCall` at `packages/wasmemit/src/ChirToWasm.cj:2355-2684` has 42 ordered name guards plus an unsupported fallback. The suite evaluates each exact name and representative prefix/substring families. **66 name and arity contracts** generate **124 typed builder traces**. The stack machine reads the helper signatures in `packages/wasmemit/src/WasmRuntimeHelpers.cj` and primitive codes from `packages/mangle/src/MangleUtils.cj:86-106`. It checks argument order, extensions, float promotion, descriptors, local types, helper calls, result disposition, string and array offsets, checked and unchecked accesses and the fill loop. Unit-like results use either a conditional i32 dummy or no result. Generic payloads cover all four physical carriers. The checks assume declared argument shapes, valid backing views, and in-range indices for unchecked accesses.

* **Overbroad match.** The predicate at `packages/wasmemit/src/ChirToWasm.cj:2374-2378` takes `_CNat10ErrorMeter6<init>Hv` to route 1 purely because it contains Error and the constructor token. It emits the receiver, bypassing unsupported-call reporting at line 2680. This shows a classifier false positive for an unrelated imported constructor with that spelling. Actual exposure depends on the symbol reaching the external path at lines 2234–2238.
* **Result stack precondition.** With `_CNat6Object6<init>Hv, validID=true, void=true`, lines 2376–2377 push one value. The callback at `packages/wasmemit/src/ChirToWasm.cj:1199-1207` consumes zero. Z3 gives `stack delta=+1`. The same precondition applies to unconditional value-producing routes. A valid nonvoid receiver result balances the stack. No production void signature was assumed to exist.
* **Large lengths are excluded by the current memory cap.** For `len=2147483648, stride=1, base=65536`, the raw end 2147549192 fits 32 bits. The signed comparison at `packages/wasmemit/src/ChirToWasm.cj:2593-2596` exits the fill at zero. The signed extension at line 2523 reports String.size as −2147483648. Z3 also proves both cases impossible for a valid allocation under the default 1,024-page limit at `packages/wasmemit/src/WasmBinary.cj:261,385-391`. Growth failure traps at `packages/wasmemit/src/WasmRuntimeHelpers.cj:286-287`. These are conditional risks if the limit rises above 2 GiB.

## Tables and symbol names

| Audited declaration | Result |
|---|---|
| `AttributeIndex` at `packages/ast/src/AttributePack.cj:117-229` | 109 distinct ordinal codes, 0 through 108. No aliases or missing cases. Word/bit addressing fits two 64-bit words. |
| `CjoSignatureMaterializer.FlatAttributeByIndex` at `packages/modules/src/CjoDeclLoader.cj:308-419` | **107 flat attributes form a two-sided bijection**. The 128-bit packing proof preserves precisely the supported mask. Both out-of-domain integers and the two reserved values decode to None. |
| `IDIndex` at `packages/option/src/OptionEnums.cj:180-381` | All 198 IDs map uniquely. Unassigned codes are 45, 46, 59, 60, 168, 193 and 194. Declaration position is not the code. LTO_STATICLIB_FORMAT is ordinal 30 and code 167 at line 345. |
| `IntrinsicRuntimeFunctionName` at `packages/codegen/src/IRBuilderIntrinsic.cj:16-129` | 108 unique runtime strings over 387 kinds. Checked CHIR spelling and explicit aliases, including CJ_MRT_Sleep and lowercase CJ_MCC_getTypeByQualifiedName at lines 38 and 57. Other kinds return None. Export availability is a separate link-time question. |
| `IsReflectIntrinsic` at `packages/codegen/src/IntrinsicsDispatcher.cj:404-492` | Exactly 87 kinds strictly between the markers at `packages/chir/src/IntrinsicKind.cj:32,56`. Both flags are excluded. Every accepted kind has a runtime mapping. |

An unrestricted 109-tag flat inverse is false. The SAT witnesses are `AST_ATTR_END → 97 → None` and `ARKTS → 98 → None` at `packages/ast/src/AttributePack.cj:216-217` and `packages/modules/src/CjoDeclLoader.cj:406-407,417`. Both exclusions are intentional per `packages/modules/src/CjoWireAttrBits_test.cj:31-41`. The writer clears the ArkTS bit and uses an annotation at `packages/modules/src/CjoDeclWriter.cj:199,961-965`, restored at `packages/modules/src/CjoDeclLoader.cj:149-163`. Encoding those two tags as ordinary flat attributes would break this contract.
