# Wave 32 · BrowserCompiler Re-entrancy & ArenaMethodIndex Refinement Findings

> **pins（v0.0.9）对账说明**：本套件最初基于 v0.0.10 集成树编写，正文的符号数量与源码行号沿用原稿；
> `anchors.json` 与 `run.py` 已逐条重绑到 `pins.json` 的 v0.0.9 源码，以二者为准。`OptRemarks.cj` 在 v0.0.9 不存在，已移入 `deferred_v0_0_10`，相关见证不再涉及它（实际 36 个锚点）。

Target snapshot: `CJCJ_ROOT` (default `../cjcj`, strictly read-only).
Verification command:

```sh
python3 llvm_smt/browser_reentrancy_and_index_refinement/run.py
```

Summary of machine-checked results:
- **Source anchors**: 37 files verified (schema-compatible with `cjcj-formal/scripts/check_source_anchors.py`), 190 live non-test mutable-global candidates scanned across all 8 target packages (`browser`: 3, `lltext`: 11, `codegen`: 21, `chir`: 15, `sema`: 77, `frontend`: 9, `modules`: 21, `basic`: 33).
- **Proved theorems**: **15 UNSAT** properties (with explicit 5000 ms Z3 per-solver timeout).
- **Negative-control mutants**: **32 SAT** rejected mutants (all violating their unchanged contracts on the exact same domain).
- **Concrete SAT counterexample findings**: **19 SAT witnesses** (`14` in Part 1 browser multi-request re-entrancy + `5` in Part 2 method-index refinement & wasm32 key layout).

---

## Part 1 · Stateful Multi-Request Re-entrancy Audit (`BrowserCompiler`)

### 1.1 Complete Audited Mutable-Global Cross-Check vs `BrowserCompiler.compile()`

`BrowserCompiler.compile(requestJson)` (`packages/browser/src/BrowserCompiler.cj:158-337`) resets only its three top-level artifact variables (`lastWasmArtifact`, `lastMjsArtifact`, `lastLlArtifact` at lines 160-162) and sets `VfsSetCwd("/work")` (line 165). No other cross-request global reset is invoked on entry or exit/error.

| Pkg | File:Line | Mutable Global / Singleton | Reset in `BrowserCompiler.compile()`? | Multi-Request Equivalence Status |
|---|---|---|---|---|
| `browser` | `packages/browser/src/BrowserCompiler.cj:27-29` | `lastWasmArtifact`, `lastMjsArtifact`, `lastLlArtifact` | **Yes** (`BrowserCompiler.cj:160-162`) | **Safe** (proved in `T01`) |
| `basic` | `packages/basic/src/Vfs.cj:17-20` | `vfsFiles`, `vfsDirs`, `vfsTempCounter`, `vfsCwd` | **No** (only `VfsSetCwd("/work")`; `/work/*` never cleaned) | **Violated** (`FIND-R1a`, `FIND-R1b`) |
| `sema` | `packages/sema/src/OverrideFunctionResolver.cj:48` | `OverrideFunctionResolver.memberCache` (`HashMap<ResolverCacheKey, MemberFuncsWithInstTys>`) | **Partial / Missing on Error** (`ClearCache()` only in `DestroyASTResources()` at `CompilerInstance.cj:225` and `PerformGenericInstantiation()` at `CompilerInstance.cj:475`; never called by `BrowserCompiler`) | **Violated** (`FIND-R2`) — collides on static singleton `Ty.objectId` (`TypeManager.cj:862-866`) |
| `sema` | `packages/sema/src/NativeFFI/ObjC/InteropLibBridge.cj:70-126` | 55 `private static var` AST declaration caches (`mutexLock`, `forwarderMutexDecl`, ..., `objectGetClassDecl`) | **No** (no reset method exists anywhere in repo) | **Violated** (`FIND-R3`) |
| `lltext` | `packages/lltext/src/Handles.cj:111-112,133-137` | `LLNames.ids`, `LLNames.names` (`ArrayList<String>`) | **No** (process-wide append-only; unchecked `names[Int64(id) - 1]`) | **Violated** (`FIND-R4a`, `FIND-R4b`) — exact `Invalid index N: size is 0` vs `size is 34` vector |
| `lltext` | `packages/lltext/src/Intrinsics.cj:158,183-189` | `LLIntrinsics.index` + `INTRINSIC_SIGNATURES[Int64(id) - 1]` | Read-only table, **unchecked `id == 0`** | **Violated** (`FIND-R4c`) |
| `lltext` | `packages/lltext/src/Handles.cj:23-27,67-86`; `Context.cj:16-22` | `LLHandles.{chunks,next,firstLiveChunk,liveContexts}` | **Partial / Leaky** (`firstLiveChunk = last + 1` never wraps to `0`; `LLContext.Dispose()` lacks `disposed` guard) | **Violated** (`FIND-R5a`, `FIND-R5b`, `FIND-R5c`) |
| `codegen` | `packages/codegen/src/LLVMTextShim.cj:22` | `txStrings: HashMap<String, CString>` | **No** (`LibC.mallocCString` never freed) | **Unbounded wasm32 linear-memory leak** |
| `codegen` | `packages/codegen/src/LLVM.cj:952`; `IRAttribute.cj:11`; `IRBuilderIntrinsic.cj:225`; `LLVMMetadata.cj:11` | `metadataKindsByContext`, `attributeKinds`, `intrinsicIDs`, `globalMetadataKindIDs` | `metadataKindsByContext` removed on owned `close()` (`T05`); 3 `LLVMNameIDCache`s append-only | Safe if `LLNames` monotonic; unbounded on dynamic names |
| `codegen` | `packages/codegen/src/IncrementalGen.cj:38` | `lastCGUObjectCacheStats` | **No** (`ResetLastCGUObjectCacheStats()` unused in browser) | Stale stats across requests |
| `sema` | `packages/sema/src/NativeFFI/Java/{JClassCache,JFieldIdCache,JMethodIdCache}.cj:10` | 3 `private static var nextId: Int64 = 0` counters | **No** (`Clear()` only clears instance `cache`) | **Violated** (`FIND-R6`) — symbol name drift |
| `sema` | `packages/sema/src/Interop/ArkTSDeclarations.cj:12-15`; `ArkTSLowering.cj:31-37` | `arktsSupportRefs`, `experimentalEnabled`, `targetSupported`, `enumTables`, `attaching` | **Partial** (`ResetState()` clears maps, NOT `experimentalEnabled`/`targetSupported`) | **Violated** (`FIND-R7`) |
| `basic` | `packages/basic/src/OptRemarks.cj:25-29`; `TimeTrace.cj:50-57`; `I18n.cj:28` | `OptRemarks.*`, `TimeTrace.*`, `activeLocale` | **No** (`OptRemarks.Reset()`/`TimeTrace.Reset()` only in tests) | **Violated** (`FIND-R8a`) |
| `frontend` | `packages/frontend/src/CompilerInstance.cj:1505-1507`; `CodeGenBridge.cj:178` | `astDumpDir`, `astDumpDirInitialized`, `astDumpFileNum`, `ToCHIR.clearDumpDir` | **No** (latched on first request) | **Violated** (`FIND-R8a`) |
| `chir` | `packages/chir/src/DebugLocation.cj:100-128` | `debugPaths`, `debugScopes`, `pathCache`, `indirectIds` | **No** (process-wide append-only intern tables) | **Violated** (`FIND-R8b`) — `PackDebugIds` spills at `>= 0x8000` |
| `modules` | `packages/modules/src/CjoReader.cj:264` | `CJO_EXPORT_EPOCH: AtomicInt64` | Monotonic invalidation epoch | **Safe** (proved in `T02`) |
| `chir`/`sema` | `packages/chir/src/ChirTypeArena.cj:382`; `ParallelBodies.cj:83` | `optWorker`, `bodySemaObserver` (`ThreadLocal`) | Restored in `finally` blocks | **Safe** (proved in `T03`) |

---

### 1.2 Concrete SAT Counterexample Witnesses (Part 1)

1. **`FIND-R1a` & `FIND-R1b` — VFS `/work` Contamination Across Requests**
   - Anchors: `packages/basic/src/Vfs.cj:17-20`, `packages/browser/src/BrowserCompiler.cj:135-169, 304-318`.
   - Mechanism: `collectBrowserSources` writes each request's sources under `/work/` and falls back to `VfsList("/work")` when `req.files` is empty; LLVM mode writes `/work/module_${idx}.ll` and never deletes them.
   - Z3 SAT witnesses:
     - `FIND-R1a`: `req1_writes_work=True, req2_has_files=False` → `req2` compiles `req1`'s leftover `/work/*.cj` instead of returning `E_NO_INPUT`.
     - `FIND-R1b`: `req1_emits_ll=2, req2_emits_ll=1` → stale `/work/module_1.ll` persists after `compile(req2)`.

2. **`FIND-R2` — Stale Cross-Request AST Hit in `OverrideFunctionResolver.memberCache`**
   - Anchors: `packages/sema/src/OverrideFunctionResolver.cj:48, 80-118`, `packages/sema/src/TypeManager.cj:862-866`, `packages/frontend/src/CompilerInstance.cj:225, 475, 742`, `packages/frontend/src/CodeGenBridge.cj:198, 342-357`, `packages/browser/src/BrowserCompiler.cj:228-262`.
   - Mechanism: `TypeManager` holds process-wide static singleton `Ty` objects (`theInvalidTy`, `theAnyTy`, `theQuestTy`, `theCStringTy`, `primitiveTys`), so their `ty.objectId` is constant across every `BrowserCompiler.compile()` request. `OverrideFunctionResolver.memberCache` is keyed by `ResolverCacheKey(instBaseTy.objectId, identifier)`. If `req1` populates `memberCache` for a builtin/primitive extension and fails during Sema or throws before `ToCHIR.ClearASTResources()` (or skips `DestroyASTResources()` under `outputMode == CHIR` / incremental / plugin lowering), `BrowserCompiler.compile()` never calls `OverrideFunctionResolver.ClearCache()`. On `req2`, `PerformSema` executes *before* `PerformGenericInstantiation` (`CompilerInstance.cj:475`) and hits `req1`'s stale `FuncDecl` from the previous AST!
   - Z3 SAT witness: `req1_sema_prim_ext=True, req1_fails_before_clear_ast=True, req2_queries_prim_ext=True` → `obs_override_decl_origin=1` (stale `req1` AST) vs `2` (fresh `req2` AST).

3. **`FIND-R3` — 55 Permanently Un-reset Static Caches in `ObjC/InteropLibBridge`**
   - Anchors: `packages/sema/src/NativeFFI/ObjC/InteropLibBridge.cj:70-126`.
   - Mechanism: All 55 `private static var` fields cache `FuncDecl`/`StructDecl`/`TypeAliasDecl`/`ClassDecl`/`InterfaceDecl`/`VarDecl` (including negative `Some(None)` lookups) with zero reset API.
   - Z3 SAT witness: `req1_uses_objc=True, req2_uses_objc=True` → `obs_objc_decl_origin=1` vs `2`.

4. **`FIND-R4a`, `FIND-R4b`, `FIND-R4c` — Unchecked `LLNames.Name(id)` & `LLIntrinsics.BaseName(id)` Array Indexing (`Invalid index '48': size is '0'` vs `size is '34'`)**
   - Anchors: `packages/lltext/src/Handles.cj:109-137`, `packages/lltext/src/Context.cj:477-488`, `packages/lltext/src/Printer.cj:348`, `packages/codegen/src/LLVMTextShim.cj:1046-1048, 2467-2510`, `packages/lltext/src/Intrinsics.cj:166-189`.
   - Mechanism: `LLNames.names` (`ArrayList<String>`) starts at `size == 0` on a fresh instance and grows monotonically across requests without reset (e.g. `size == 34` after prior requests intern 34 enum-attribute / metadata-kind names). `LLNames.Name(id)` executes `return names[Int64(id) - 1]` with **no lower or upper bounds check**.
   - Z3 SAT witnesses:
     - `FIND-R4a`: `kind_id=49, names_size_fresh=0, names_size_seq=34` → `names[48]` produces **`Invalid index '48': size is '0'`** on fresh `compile(req2)` and **`Invalid index '48': size is '34'`** after `compile(req1)` populates 34 names — exactly matching the browser failure signature reported in `cjcj-browser-compiler.md`!
     - `FIND-R4b`: `kind_id=0, names_size_seq=34` → `LLNames.AttrId(nonEnum)` returning `0` or empty MD kind passed into `EnumAttr` / `LLVMGetEnumAttributeAtIndex` / `LLVMRemoveEnumAttributeAtIndex` / `LLPrinter` indexes `names[-1]`.
     - `FIND-R4c`: `intrinsic_id=0` → `LLIntrinsics.Lookup(unknown) == 0` passed into `BaseName`/`TypeOf`/`Declare` indexes `INTRINSIC_SIGNATURES[-1]` (`size == 144`).

5. **`FIND-R5a`, `FIND-R5b`, `FIND-R5c` — `LLHandles` Exhaustion, Double-Dispose Underflow, and Exception Leak**
   - Anchors: `packages/lltext/src/Handles.cj:15-86`, `packages/lltext/src/Context.cj:16-22`, `packages/codegen/src/LLVMTextShim.cj:22`.
   - Z3 SAT witnesses:
     - `FIND-R5a`: `handles_per_req=1, req_count=262145` → `ContextDisposed()` sets `firstLiveChunk = last + 1` monotonically without resetting to `0`, burning `>= 1` chunk per request until `chunkIndex >= MAX_CHUNKS (262144)` throws `"lltext: handle table exhausted"`.
     - `FIND-R5b`: `live_before=1, live_after_first=0, live_after_second=-1` → `LLContext.Dispose()` has no `disposed: Bool` idempotence guard; double disposal drives `liveContexts = -1`, permanently preventing `liveContexts == 0` reclamation.
     - `FIND-R5c`: `ctx_leaked_on_throw=True, live_after_exception_leak=1, live_after_subsequent_req=1` → any leaked `LLContext` on a CodeGen exception leaves `liveContexts >= 1` forever, permanently disabling chunk reclamation.

6. **`FIND-R6`, `FIND-R7`, `FIND-R8a`, `FIND-R8b` — Remaining Cross-Request State Drift**
   - `FIND-R6` (`JClassCache.cj:10`, `JFieldIdCache.cj:10`, `JMethodIdCache.cj:10`): `req1_uses_java_classes=1, req2_uses_java=True` → `nextId` emits `1` instead of `0`.
   - `FIND-R7` (`ArkTSDeclarations.cj:14-15`, `ArkTSLowering.cj:34-37`): `req1_enables_arkts=True, req2_checks_arkts=True` → `experimentalEnabled`/`targetSupported` stay enabled across requests.
   - `FIND-R8a` (`OptRemarks.cj:25-29`, `TimeTrace.cj:50-57`, `CompilerInstance.cj:1505-1507`, `CodeGenBridge.cj:178`): `req1_enables_remarks=True, req1_enables_trace=True, req1_dumps_ast=True, req2_runs_opt=True, req2_dumps_ast=True` → telemetry/dump state leaks into `req2`.
   - `FIND-R8b` (`DebugLocation.cj:100-135`): `dbg_paths_req1=32768, dbg_paths_req2=1` → `PackDebugIds` crosses the `0x8000` inline threshold into `indirectIds`.

---

## Part 2 · Method-Index vs Linear-Scan Refinement & Wasm32 Key-Layout Proof

### 2.1 Proved Refinement Conditions (`T08`–`T15`)

Under Z3 verification (`T08`–`T15`), `TranslatorMember.LookupReceiverMethod` (`TranslatorMember.cj:439-446`) fast-path early return (`index.Candidates(key).isNone() => None`) **strictly refines** `ArenaGetExpectedFunc` linear scan (`ArenaTypeQueries.cj:963-996`) **if and only if**:
1. `typeArena` is frozen via `WithReadOnlyTypes` (which calls `PublishAllMethods()` before setting `phase.readOnly = true`, blocking `AddDefMethod` / `SetDefinition` / `SetFunction` / `ReserveDefinition`),
2. `pkg.wireMetadata.funcs` (`WrappedRawMethod`) is not mutated after `ArenaMethodIndex(pkg)` is constructed,
3. `owner < types.DefinitionCount()` at index construction,
4. `pool.ReadType(signature).argLen` agrees with `types.ReadType(signature).argLen` (guaranteed when `types === pool`, as in `LookupReceiverMethod`; `ModalBounds` in `ArenaLocalInternPool.ReadType` only adjusts `auxLen`), and
5. `ArenaMethodKey` hash/equality (`T08`), `HashMap.mixHash` non-zero low-byte fingerprint & bucket bounds (`T09`), and 32-bit `wasm32` struct layout (`T14`) are preserved end-to-end by codegen.

### 2.2 Exact 32-Bit `wasm32` vs 64-Bit `x86_64` Layout Proof (`T14`, `FIND-M5`)

`ArenaMethodKey` (`packages/chir/src/ArenaMethodIndex.cj:6-7`):
`struct ArenaMethodKey(let owner: DefId, let name: String, let isStatic: Bool, let arity: Int64, let params: Int64)`
where `String = { myData: RawArray<UInt8> (ptr), start: UInt32, length: UInt32 }` (`stdlib/core/string.cj:32-35`) and `HashMapSlot<K, V> = { hash: Int64, key: K, value: V }` (`stdlib/collection/hash_map.cj:72-76`).

| Type / Field | `wasm32` (ptr = 4B, align 4) | `x86_64` (ptr = 8B, align 8) |
|---|---|---|
| `String` | offsets `[0, 4, 8]`, **size 12B**, align 4 | offsets `[0, 8, 12]`, **size 16B**, align 8 |
| `ArenaMethodKey.owner` (`UInt32`) | offset **0** (4B) | offset **0** (4B, +4B pad) |
| `ArenaMethodKey.name` (`String`) | offset **4** (12B) | offset **8** (16B) |
| `ArenaMethodKey.isStatic` (`Bool`) | offset **16** (1B, +7B pad at `17..23`) | offset **24** (1B, +7B pad at `25..31`) |
| `ArenaMethodKey.arity` (`Int64`) | offset **24** (8B) | offset **32** (8B) |
| `ArenaMethodKey.params` (`Int64`) | offset **32** (8B) | offset **40** (8B) |
| `ArenaMethodKey` total | **40B**, align 8 (`TryReorderStructFields`: `40 >= 40` → **no reorder**) | **48B**, align 8 (`TryReorderStructFields`: `40 < 48` → reorders if enabled) |
| `ClassifyWasmAggregate` (`ArenaCGCFunctionType.cj:693`) | **`Indirect`** (5 non-zero fields) | SysV `Indirect` (>16B) |
| `HashMapSlot<ArenaMethodKey, ArrayList<...>>` | offsets `[0, 8, 48]`, **stride 56B**, align 8 (4B tail pad at `52..55`; GC refs at `+12` and `+48`) | offsets `[0, 8, 56]`, **stride 64B**, align 8 |

### 2.3 Concrete SAT Counterexample Witnesses (Part 2)

1. **`FIND-M1` — `ChirTypeArena.SetDefinitionLocked` Silently Drops Pending `methodBuilders` Entries**
   - Anchors: `packages/chir/src/ChirTypeArena.cj:350-352, 415, 550, 1012-1021, 1059-1067`.
   - Mechanism: `AddDefMethod(def, m)` appends `m` to `methodBuilders[def].ids` without publishing into `defs[def].methods`. If any caller holds a `DefSlot` snapshot read prior to `AddDefMethod` (`row.methods == oldSpan`) and calls `SetDefinition(def, row)`, `SetDefinitionLocked` tests `!builder.Holds(row.methods)`. Because `Holds` requires `Int64(methods.len) == ids.size`, `Holds` returns `false` whenever `added >= 1`, executing `methodBuilders.remove(id)` and **silently discarding every unpublished `AddDefMethod` addition** before `PublishAllMethods()` runs at `WithMethodIndex` entry!
   - Z3 SAT witness: `old_methods_len=0, added_methods=1, stale_set_definition_called=True` → final published method count is `0` instead of `1`.

2. **`FIND-M2` — Unprotected `pkg.wireMetadata` (`WrappedRawMethod`) Mutation Under Active `methodIndex`**
   - Anchors: `packages/chir/src/ChirArenaPackage.cj:52-54, 94-104`, `packages/chir/src/ArenaMethodIndex.cj:40-44`, `packages/chir/src/translate/TranslatorMember.cj:443-446`.
   - Mechanism: Unlike `ChirTypeArena`, `pkg.wireMetadata.funcs` and `pkg.wireMetadata.annotations` are **not** guarded by `typeArena.IsReadOnly()` (`RequireWritable()`). Mutating `WrappedRawMethod(id)` after `ArenaMethodIndex(this)` construction leaves the index keyed by the stale `raw.sourceName` while `ArenaGetExpectedFunc`'s linear scan reads the live `WrappedRawMethod(id)`.
   - Z3 SAT witness: `m0_has_wrap=True, m0_raw_src_name=1, m0_wrap_mutated=True, m0_new_raw_name=2, q_name=2` → `LookupReceiverMethod` fast-path early return yields `-1` (`None`), while `ArenaGetExpectedFunc` linear scan yields `m0` (`11`/`10`).

3. **`FIND-M3` — Redundant O(N) Linear Scan Fallthrough in `ArenaGetExpectedFunc`**
   - Anchors: `packages/chir/src/ArenaTypeQueries.cj:966-995`.
   - Mechanism: Even when `pkg.methodIndex` is `Some(index)`, if `index.Candidates(key)` returns `None` or returns `Some(candidates)` none of which satisfy `ArenaMethodAccepts`, `ArenaGetExpectedFunc` does **not** return `None` — it falls through to the full O(N) linear scan over `owner.methods`. Under frozen `typeArena` + `wireMetadata` that fallthrough is provably dead (`None`); under unfrozen `wireMetadata` it creates an observable divergence from `LookupReceiverMethod`'s early return.
   - Z3 SAT witness: `m0_arg_len=2, m0_arity=0, m0_src_name=2, q_arg_len=2, q_arity=0, q_name=2, m0_accepts_relaxed=False` → candidate list non-empty, all rejected, falls through to O(N) linear scan returning `-1`.

4. **`FIND-M4` — Provisional `signature` `ChirTypeId` Substitutability Hazard (`ChirTypeArena.ReadType` vs `ArenaLocalInternPool.ReadType`)**
   - Anchors: `packages/chir/src/ChirTypeArena.cj:515-522`, `packages/chir/src/ArenaLocalInternPool.cj:149-153`, `packages/chir/src/translate/ArenaAST2CHIR.cj:2183-2205`.
   - Mechanism: During `TranslateFunctionBodies`, `ctx.pool` allocates provisional `ChirTypeId`s (`bit 31 = 1`, e.g. `0x80000000 = 2147483648`) while `typeArena.optWorker` is `None`. `LookupReceiverMethod` safely passes `pool`, so `pool.ReadType(signature).argLen` succeeds; however, passing a provisional `signature` to `ArenaGetExpectedFunc(pkg.typeArena, ...)` while `readOnly == true` and `optWorker == None` throws `NoneValueException` at `ChirTypeArena.cj:517`.
   - Z3 SAT witness: `sig_id=2147483648 (0x80000000), type_arena_read_only=True, opt_worker_present=False`.

5. **`FIND-M5` — 32-Bit `wasm32` vs 64-Bit `x86_64` `ArenaMethodKey` / `HashMapSlot` Layout Asymmetry**
   - Anchors: `packages/chir/src/ArenaMethodIndex.cj:6-25`, `packages/codegen/src/ArenaCGTypeLayouts.cj:414-438`, `packages/codegen/src/ArenaCGCFunctionType.cj:693-722`.
   - Mechanism: On `wasm32`, `ArenaMethodKey` is 40B (`arity` at offset `24`, `params` at `32`, 7B internal pad at `17..23`, `TryReorderStructFields` inactive because `40 >= 40`) and `HashMapSlot` is 56B; on `x86_64`, `ArenaMethodKey` is 48B (`arity` at offset `32`, `params` at `40`, `TryReorderStructFields` shrinks `48 -> 40`) and `HashMapSlot` is 64B. Any host/target 64-bit pointer or GEP-stride mislowering on `HashMapSlot<ArenaMethodKey, V>` (as existed in v0.0.9 prior to wasm32 GEP/barrier fixes `4157fc3c5b` / `1d9f68e9e8` / `3428e5e901`) causes `index.Candidates(key)` to return `None` while the scalar linear scan finds `String.sameStorage` directly.
   - Z3 SAT witness: `writer_off_arity=24 (wasm32), reader_off_arity=32 (x86_64)`.

---

## Recommended Remediation Checklist

1. **BrowserCompiler per-request hygiene (`packages/browser/src/BrowserCompiler.cj`)**:
   - Clear `/work` (or isolate per-request workdir) and reset `vfsTempCounter` on request entry/exit.
   - Wrap compilation in `try / finally` calling `instance.DestroyASTResources()` and `OverrideFunctionResolver.ClearCache()`, plus `OptRemarks.Reset()`, `TimeTrace.Reset()`, `ArkTS.ResetState()` (extending it to reset `experimentalEnabled`/`targetSupported`), and new reset hooks for `ObjC.InteropLibBridge` (55 static vars) and Java `J{Class,FieldId,MethodId}Cache.nextId`.
2. **lltext safety (`packages/lltext/src/Handles.cj`, `Context.cj`, `Intrinsics.cj`)**:
   - Add bounds checking in `LLNames.Name(id)` (`id == 0 || Int64(id) > names.size`) and `LLIntrinsics.{BaseName,TypeOf,Declare}` (`id == 0 || Int64(id) > INTRINSIC_SIGNATURES.size`).
   - Add `private var disposed: Bool = false` idempotence guard to `LLContext.Dispose()`.
   - When `liveContexts == 0` in `LLHandles.ContextDisposed()`, reset `firstLiveChunk = 0; next = 1` (or recycle safely) so long-lived browser instances cannot exhaust `MAX_CHUNKS`.
   - Ensure `LLVMTextShim` / `txStrings` frees or scopes C strings per session in browser builds.
3. **CHIR method index & builder invariants (`packages/chir/src/ChirTypeArena.cj`, `ChirArenaPackage.cj`, `ArenaTypeQueries.cj`)**:
   - In `ChirTypeArena.SetDefinitionLocked`, publish or preserve pending `methodBuilders[id]` entries when `row.methods == builder.span` instead of silently deleting `methodBuilders[id]`.
   - Guard `wireMetadata` mutations with `typeArena.IsReadOnly()` (or freeze `wireMetadata` during `WithMethodIndex`).
   - In `ArenaGetExpectedFunc`, return `None` directly when `pkg.methodIndex` is present instead of falling through to the dead O(N) linear scan.
