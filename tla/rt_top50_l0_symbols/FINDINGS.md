# rt_top50_l0_symbols: findings

## Status at v0.0.10

F1 and F7 are fixed. F1 is now proved for every KIND2 tag byte, and the old sign extension is kept as a
rejected control. F7 is checked by its source line only. The text below describes the code before these fixes.

Scope: 33 functions (36 definitions with overloads) in cjcj-runtime at 414c053.

**No runtime bug is confirmed.** One latent decoding defect (F1) is certain from the source, but no
reachable trigger is known. The other items need malformed sizes, an allocation failure, or a test that
has not been run.

The models are hand translations of the source, not proofs of the compiled code. Nothing here ran the
runtime. `run.py` checks function lines, key snippets and cited finding lines, and fails if they move.

## The question about reflect_runtime.cj:507

Yes, the cast sign-extends. Line 508 returns `Int32(Int8(rawReadU8(obj + 8)))`. The function is
`@OverflowWrapping`, so byte 128 becomes -128 and byte 255 becomes -1. Z3 witness: `byte=128,
returned=4294967168` (-128 as Int32). Z3 also shows that every byte from 128 to 255 decodes negative.

It is latent as far as I can tell. The compiler gives option-like non-reference enums a Boolean tag
(`ArenaCGTypeInfos.cj:368-371`, cjcj), so the byte is 0 or 1. I did not find where the compiler sets the
KIND2 modifier, so I cannot rule out another layout. `Int32(rawReadU8(obj + 8))` would remove the risk.
The source comment says the code mirrors C++ `FieldInfo.cpp:654-687`; I did not have that file.

## Findings

Basis: **Z3** = witness printed by run.py. **Inspection** = my reading of the source only.

| ID | Location | What happens | Trigger | Basis |
|---|---|---|---|---|
| F1 | **FIXED in v0.0.10.** Before: `packages/rt_loader/src/reflect_runtime.cj:508` | Tag bytes 128..255 come back negative | KIND2 enum with a tag >= 128; none known | Z3: byte=128 -> -128 |
| F2 | `packages/rt_zgc_cycle/src/z_mcc_barriers.cj:1129` | Copies nothing when srcSize > dstSize; the raw and reference paths clamp to the smaller size. Generic forwards sizes unclamped at 1214 | Unequal sizes; no in-repo caller seen passing them | Z3: src=24, dst=16 -> 0 bytes vs 16 |
| F3 | `packages/rt_zgc_cycle/src/z_mcc_barriers.cj:1160` | Backward copy rounds the last element up and writes past srcSize; the forward loop drops the partial tail | srcSize not a multiple of the element size | Z3: size=20, stride=8 -> ends at 24 |
| F4 | `packages/rt_zgc_cycle/src/z_mcc_barriers.cj:1149` | Raw move without barriers although the component has references | gctib is 0; timCalculateGcTib leaves it 0 if allocation fails | Inspection |
| F5 | `packages/rt_loader/src/type_info_manager.cj:1325` and cjcj `ArenaCGTypeInfos.cj:175` | A VArray passes its length as the argument count. The compiler stores that count in one byte and the runtime rejects more than 255 | Generic `VArray<T, $N>` with N > 255 | Z3: 300 -> 44 for the byte only; path by inspection |
| F6 | `packages/rt_loader/src/type_info_manager.cj:1093` (also 1060) | If the constructor table cannot be allocated, the copied self-relative offset is published and resolves to a wrong address | Allocation failure | Z3: 0x1000+0x200 vs 0x9000+0x200 |
| F7 | **FIXED in v0.0.10** (returns 0 when `state` is null). Before: `packages/rt_loader/src/type_info_manager.cj:1253` | If `state` cannot be allocated, layout, bitmap, super and reflection setup are skipped, yet the TypeInfo is returned as valid | Allocation failure | Inspection |
| F8 | `packages/rt_loader/src/type_info_manager.cj:1862` | A failed recursive update is ignored, so the interface default can be published instead of the superclass override | Allocation failure | Inspection |
| F9 | `packages/rt_zgc_cycle/src/z_mcc_barriers.cj:1292` | Swap keeps the color read before the store barrier; compare-and-swap re-reads it at 1377 | A color flip between 1292 and 1306; not shown possible | Exhaustive model: stale color |
| F10 | `packages/rt_loader/src/dynamic_loader.cj:1710` | A child package is silently left out of the result | anonMap failure | Inspection |
| F11 | `packages/rt_wasm/wasm_gc.cj:283` | Later failure returns abandon the static block, and nothing is cached, so repeated calls leak | Unsupported field layout | Inspection |
| F12 | `packages/rt_net/src/iouring_worker.cj:821` | The descriptor entry is used without the null check that socketCompletion has at 217 | Missing entry; probably unreachable | Inspection |

Worth testing first: F5 (compile a generic `VArray<T, $300>`), then F2 and F3 if callers can pass unequal
or partial sizes. Those two only need the caller's size guarantee written down or asserted.

## Candidates ruled out

- `type_info_manager.cj:1228` narrowing the argument count to UInt8: the only caller rejects more than 255
  at line 1325. Z3 finds no loss within that limit.
- `type_info_manager.cj:1215` over-reading a one-element VArray argument list: the compiler emits N copies
  of the element type (`ArenaCGTypeInfos.cj:333-334`).
- `zCopySmallFast` overlap test and `zTryCopyFixed` ordering: both match memmove in the models.

## Open questions

- Native `loaderUpdateVMT` does not search inherited interfaces for a source table, but wasm
  `tryUpdateExtData` does (942-969). Without the C++ reference I cannot say which is intended.
- `zMccNewAndInitEnumTupleObject` keeps the raw argument-array address across the allocation at line 474.
  It is safe only if that frame is scanned conservatively and pinned; I did not verify this.
- `netSockConnectTimeout` treats only EINPROGRESS as pending (597), and `netPalConnect` on Linux does not
  retry EINTR. I did not check whether a non-blocking connect can hit that here.

## What each model covers

Not every decision branch is modelled. Each model targets the property most likely to hide a real bug.
Every name below has at least two rejected controls.

| Function | Modelled | Not modelled |
|---|---|---|
| zMccNewArrayGeneric | Full kind dispatch, parsed from source, 256 kinds | Null and non-array guards |
| zMccArrayCopyStruct | Both element loops, 1..4 elements; raw/barrier choice | Heap/local selection |
| zMccArrayCopyGeneric | Length and path choice | Callee behavior |
| zCopySmallFast | Overlap test, 16-byte path | 1/4/8-byte loads |
| zCopyMaybeLocalStructImpl | Both directions, up to 6 words | Bitmap stream decoding |
| zMccAtomicCompareSwapReference | Heap field, 3 retries, races, marking | Static-field path |
| zMccAtomicSwapReference | Heap field, one racing write | Static-field path |
| zMarkObject | Phase guard, two racing markers, push rule | Page statistics, stack publication |
| zVisitRuntimeRoots | Pending ring only, capacity 8 | Other root tables, lock order |
| zMccNewAndInitEnumTupleObject | View bounds, size limit, field limit | Per-field write choice |
| zTryCopyFixed | Accepted shapes and overlaps | Heap-limit check |
| loaderGetEnumTag | Decode choice, two constructors | Parent and null guards |
| methodResolveGenericType | Array view and inline-argument bounds | Recursion, reflection fallback |
| timParseEnumInfo | Offset rebasing, copy size | Method table copies |
| timBuildNewTypeInfo | Field and argument counts | Layout and super setup |
| loaderUpdateVMT | Two updaters, lock bits, allocation failure | Source-table selection |
| loaderCollectSubPackagesPinned | 4 packages, 3 libraries, growth failure | Snapshot path |
| buildFunctionRanges | Record bounds, signed offsets | Sort, duplicate removal |
| isSubTypeLocked | Class, tuple, one-parameter function types | Interface and unsupported kinds |
| tryUpdateExtData | Table copy bounds | Source-table search |
| ensureGCTibDepth | Slot and bitmap bounds | Recursion, field walk |
| streamWait | Deadline and limit arithmetic | Ownership and parking |
| socketCompletion | Slot release, result mapping | List linking |
| netSockAcceptTimeout | Lock and descriptor balance, 3 iterations | Real errno values |
| netSockRecvTimeout | Lock balance, deadline, 4 iterations | epoll fast path |
| netSockConnectTimeout | Lock balance, SO_ERROR | UDP path |
| schedLiveCJThreadNewCore | Registration, stack size (4 KiB page) | Queueing and wake-up |
| schedTryStackGrowForCJThread | Address ranges (4 KiB page) | Poison fill, thread-local updates |
| widthResolveCgroupDir | Paths up to 6 bytes | Buffer capacity |
| widthParseCgroupCpuMax | Up to 5 tokens, overflow | - |
| widthParsePsiSomeAvg10Bp | Up to 5 tokens | - |
| lsdaMatchActionChain | Tables up to 5 single-byte fields | Multi-byte SLEB, 4096-step limit |
| dmStdPkg | Every literal, parsed from source; key uniqueness | Allocation failure |

Paths longer than the stated iteration limits are cut off, not proved.

## Coverage promotion

`symbol_coverage.py` does not scan this directory, so the official report still shows these functions at L0.

In a temporary copy, with the suite under `cjcj-formal/llvm_smt/` and a matching evidence entry added by
hand, all 36 definitions moved from L0 to L2. The same run dropped three unrelated symbols from L2 to L1
(`zStaticBucket`, `GetOptionLikeReferenceTag`, `GetAlign`), because a new folder changes the hash of the
parent `llvm_smt` suite. So promotion needs the suite installed there **and** the evidence rebuilt with
`replay.py` and `build_evidence.py`.

The engine's receipt parser (`paired` in `build_evidence.py`) finds a positive and a negative line for all
33 models in the real `run.py` output. The full `replay.py` and `build_evidence.py` pipeline was not run.
