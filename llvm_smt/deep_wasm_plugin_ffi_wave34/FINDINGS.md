# Wave 34 findings

Run `python3 findings.py` to replay the Z3 SAT cases below. The IDs refer to the **unmodified** sources in `CJCJ_ROOT`. Each location is relative to that checkout. The runner repeats these checks separately from the 183 proof pairs. A SAT witness establishes a discrepancy in the stated model. For conditional findings the caller, resource limit or scheduling assumption matters. No compiler binary or compiler repository was changed.

The most consequential limits are D1, B1 and F1. The verifier filters preview1 function imports, the browser resets artifacts on serial entry, and the adapter preserves tested scalar lanes. Stronger claims fail for memory imports, overlapping compilations and nested options.

## Driver

| ID and location | Concrete Z3 SAT witness and effect | Recommended fix |
|---|---|---|
| D1 · `packages/driver/src/WasmP3Component.cj:368` and `:372` · `CoreSurface.ReadImports` · `packages/driver/src/WasmExportVerify.cj:197` · `VerifyWasmJsHostImports` | Module `wasi_snapshot_preview1`, field `m`, kind 2, min 1 page. The reader consumes the memory limits but records only kind 0 in the verifier's input. A forbidden namespace can therefore survive. The same projection omits tables, globals and tags. | Preserve the namespace and kind for every import. Apply the preview1 prohibition before projecting functions. |
| D2 · `packages/driver/src/WasmExportVerify.cj:179` and `:184` · `VerifyWasmFunctionExports` | Expected `f(i32)`, actual `f()`, kind 0. The required name exists and the failure list is empty despite expected arity 1 and actual 0. This function implements a name and kind check only. | At publication, use the core function index and compare the complete lowered type, including hidden slots, with the manifest. |
| D3 · `packages/driver/src/WasmExportVerify.cj:107` · `ParseWasmExports` | Two entries named `f` yield two rows and one distinct name. Export payload `02 01 66 00 00 01 66 00 01` passes the local size, kind and consumption checks. This is a malformed input case. | Check a set of export names or require Wasm validation before treating the projection as proof of module validity. |

The P3 library search deliberately falls back to P2 if P3 libc is absent at `packages/driver/src/Wasm_CJNATIVE.cj:29` in `Wasm_CJNATIVE.WasiSysrootLibPath`. The component selection proof covers encoder isolation. It allows that fallback. No ordering mismatch was found for the driver's runtime and libc arguments in the modeled modes.

## Standalone Wasm emission

| ID and location | Concrete Z3 SAT witness and effect | Recommended fix |
|---|---|---|
| W1 · `packages/wasmemit/src/ChirToWasm.cj:1001` · `ChirWasmEmitter.internStringData` · `packages/wasmemit/src/WasmBinary.cj:389` and `:451` · `WasmModuleBuilder.finish` | The first segment at 1,024 with 1,047,553 bytes ends at 1,048,577. The default 16 pages hold 1,048,576 bytes. An active segment extends one byte beyond initial memory. Heap growth happens too late for instantiation. | Compute the required initial pages from the highest data end before encoding memory. Reject layouts beyond the maximum. |
| W2 · `packages/wasmemit/src/WasmBinary.cj:322` · `WasmModuleBuilder.addData` | At cursor 1,024, alignment 3 gives offset 1,024, remainder 1. The mask assumes a positive power of two. Observed internal callers use valid alignments. | Validate alignment before subtracting one or implement general rounding. |
| W3 · `packages/wasmemit/src/WasmBinary.cj:326` · `WasmModuleBuilder.addData` | Cursor 1,024 plus 4,294,966,272 bytes gives 4,294,967,296, outside UInt32. This is an arithmetic boundary case. A checked operation can fail before returning a cursor. | Check cursor padding and extent in a wider type before recording a segment. Include the 15-byte rounding allowance used by `currentDataEnd` at line 332. |
| W4 · `packages/wasmemit/src/WasmBinary.cj:280` · `WasmModuleBuilder.addImportFunc` and `:287` · `WasmModuleBuilder.addFunc` | With zero imports and definitions, define a function and then add an import. Both calls return index 0. The comment at line 276 requires imports first. The public builder does not enforce that precondition. | Seal the import list on the first definition or defer assigning final indices. |

No discrepancy was found in the tested LEB128 codecs, stack-height contracts or guarded allocator arithmetic.

## Browser and virtual filesystem

| ID and location | Concrete Z3 SAT witness and effect | Recommended fix |
|---|---|---|
| B1 · `packages/browser/src/BrowserCompiler.cj:176`, `:334`, `:362` · `browserCompileImpl` | Fast reset at 0, LLVM reset at 1, LLVM commit at 2, fast commit at 3. Both LL and Wasm slots are live. This requires overlapping entry into one instance. The schedule does not establish that a serial browser host can re-enter. | Reject overlapping calls with a finally-cleared busy flag or isolate VFS, compiler caches and publication by session. |
| B2a · `packages/browser/src/BrowserCompiler.cj:879` · `parseCompileRequest` and `:161` · `collectBrowserSources` | `[]` begins with byte 91. With one prior work source, the default request has no parse error and can trigger fallback to that source. | Require an object before allowing the empty-request fallback. |
| B2b · `packages/browser/src/BrowserCompiler.cj:909` · `parseCompileRequest` | `{}!` consumes 2 of 3 bytes without reporting trailing data. | Skip whitespace and require end of input. |
| B2c · `packages/browser/src/BrowserCompiler.cj:843` · `JsonCursor.skipValue` and `:776` · `JsonCursor.readString` | `{"x":bad}` has a nonempty invalid word of length 3. A raw byte 1 inside a quoted string also passes the ordinary-byte branch. | Validate JSON literal and number syntax in skipped fields and reject unescaped bytes below 32. |
| B2d · `packages/browser/src/BrowserCompiler.cj:838` · `JsonCursor.skipValue` | An ignored field containing 10,000 nested arrays around 0 entails 10,000 recursive descents. No depth gate precedes them. This models stack demand, without assuming a particular stack limit. | Bound recursion or use an iterative parser. |
| B3 · `packages/browser/src/BrowserCompiler.cj:154` and `:157` · `collectBrowserSources` | `a.cj` and `./a.cj` produce two compiler inputs but one VFS file. Later bytes replace earlier ones while both contents contribute to the export scan. | Deduplicate canonical paths before writing or scanning. Report conflicting contents. |
| B4 · `packages/browser/src/BrowserCompiler.cj:225` and `:242` · `browserCompileImpl` · `packages/frontend/src/CompilerInvocation.cj:15` · `CompilerInvocation.ParseArgs` | If argument parsing returns false and subsequent setup succeeds, the compile call is reached with the original global options. The witness uses parse success 0 and compile reached 1. | Return a structured argument error on a false result. |
| B5 · `packages/browser/src/BrowserCompiler.cj:581` · `jsonEscape` | Byte 1 and space 32 both serialize to a space. Distinct VFS names or diagnostics can become indistinguishable. | Emit a JSON Unicode escape for every remaining control character. |
| B6 and B6b · `packages/browser/src/BrowserCompiler.cj:325`, `:334`, `:341` · `browserCompileImpl` | With two generated modules, two files are removed and one artifact is retrievable. With a present but empty list, zero are retrievable and the success path remains open. A missing read also falls back to empty bytes. These cases depend on the codegen and VFS results. | Expose each module or combine them. Require a nonempty module list and successful reads before publication. |
| B7 · `packages/browser/src/BrowserCompiler.cj:895` · `parseCompileRequest` and `:174` · `browserCompileImpl` | Two otherwise identical requests with entry IDs 1 and 2 yield the same compiler arguments. The parsed field has zero uses in the compile body. | Implement entry selection or explicitly reject unsupported nonempty entries. |
| B8 · `packages/browser/src/BrowserCompiler.cj:154` · `collectBrowserSources` · `packages/basic/src/Vfs.cj:40` · `VfsNormalize` | One parent segment at work depth 1 reaches depth 0. Relative `../sdk/x.cj` becomes `/sdk/x.cj`. Normalization clamps at the VFS root. This matters for embedders expecting work-directory isolation. | Make the permitted roots explicit and check canonical paths against them when isolation is required. |

## LLVM text layout

| ID and location | Concrete Z3 SAT witness and effect | Recommended fix |
|---|---|---|
| L1 and L1b · `packages/lltext/src/Layout.cj:93` · `LLLayout.AlignTo` | Value 18,446,744,073,709,551,615 and alignment 1 overflow the intermediate addition even though the rounded result fits. Value 1 and alignment 0 reach division by zero. Zero alignment is outside normal parsed layouts. | Require positive alignment and add checked remainder-based padding. |
| L2 · `packages/lltext/src/Layout.cj:77` · `LLLayout.SizeBits` | An array of 2,305,843,009,213,693,952 one-byte elements needs 18,446,744,073,709,551,616 bits. The UInt64 product cannot represent that count. | Validate products and the target address-space limit before computing layout. |
| L3 · `packages/lltext/src/Layout.cj:160` · `LLLayout.ElementAt` | An empty struct at offset 0 returns index 0 although there are no fields. This assumes a caller asks about an empty aggregate. | Reject empty or out-of-range lookups or return an optional index. |

No mismatch was found for the tested wasm32 field placement, packed ABI, preferred alignment and array stride cases.

## Plugin library and compiler host

| ID and location | Concrete Z3 SAT witness and effect | Recommended fix |
|---|---|---|
| P1 · `packages/plugin/src/plugin/Runtime.cj:105` · `PluginRuntime.dispatch` | A describe request carrying ABI 2 reaches registration under ABI 1 because dispatch reads only the stage here. The bundled host sends ABI 1. | Check the request ABI before registration and define how missing versions are handled. |
| P2 · `packages/frontend/src/WasmPluginHost.cj:708` · `ProtocolPlugin.describe` | Valid ID and version, protocol 3, ABI 1, stages 1, priority 0. The descriptor passes the numeric guards and selects legacy behavior. | Enumerate supported protocols and reject unknown explicit versions. Preserve the intended absent-version fallback. |
| P3 · `packages/plugin/src/plugin/Runtime.cj:74` · `writeField` | A hypothetical 4,294,967,296-byte payload has a four-byte length of zero. This requires a producer capable of constructing that payload. The input limits do not check serialized output. | Enforce host frame limits and UInt32 representability before writing the header. |

## NativeFFI

| ID and location | Concrete Z3 SAT witness and effect | Recommended fix |
|---|---|---|
| J1 · `packages/sema/src/NativeFFI/Utils.cj:56` · `GetParamTys` · `packages/sema/src/NativeFFI/Java/JavaMemberSignature.cj:98` · `JavaMemberSignature.FromConstructor` | For two parameters with type presence [true, false], the constructor receives one type. The helper silently shortens incomplete ASTs. | Require complete typing or propagate an error before building the descriptor. |
| O1 · `packages/sema/src/NativeFFI/ObjC/TypeMapper.cj:39` · `MangleTypedefName` | Helper inputs `a_b` and `a.1b` both become `a_1b`. This is a collision on strings. Reachability of both strings through `MangleSemaType` remains unestablished. | Use separate escapes for dot and underscore or enforce an input grammar that excludes the collision. |
| F1 · `packages/sema/src/NativeFFI/WasmJS/ManagedValues.cj:13` · `copiedValue` · `packages/sema/src/NativeFFI/WasmJS/WasmJsAdapterGenerator.cj:251` and `:301` · generated `lower` and `lift` | `Option<Option<Int32>>` with outer present and inner absent lifts to null, as does outer absent. Lowering null sets the outer tag to zero. | Use an explicit tagged representation at nested levels or reject nested option signatures. |
| F2 · `packages/sema/src/NativeFFI/WasmJS/ManagedValues.cj:437` · `buildDescriptorWrite` · `packages/sema/src/NativeFFI/WasmJS/WasmJsAdapterGenerator.cj:299` · generated `lift` | Allocation failure can return pointer 0. In one page with byte zero equal to 0, the 16-byte region passes bounds checking and decodes as absent. | Reject null option descriptors before reading the tag. Propagate allocation failure separately from absence. |
| F3 · `packages/sema/src/NativeFFI/WasmJS/WasmJsAdapterGenerator.cj:493` · generated `hostBinding` | A manifest with one parameter and zero raw arguments maps an empty vector and calls the host with arity 0. This requires a disagreement between the imported core type and the manifest. | Verify the imported signature and check raw arity, including the optional receiver, before conversion. |

No additional discrepancy was found in the modeled ArkTS descriptor, optional-tail or rest-argument paths. Injectivity of scalar spellings is scoped to the concrete alphabets in the proofs. Ideal-type aliases, generic erasure and arbitrary user names are outside that guarantee.
