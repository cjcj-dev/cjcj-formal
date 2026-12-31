# deep_wasm_browser_e2e findings

Sources: cjcj f0dec7396361, runtime c9732ffd10f1, stdlib 9343ef9de3e5. All repositories were only read.

## Result

182 theorems are UNSAT and 182 mutants are SAT. Each query has a 5000 ms timeout. Ten discrepancies were found, F1 to F10. `run.py` prints a `[FINDING]` line with a Z3 SAT model for each one, extracted from the current source. If a finding stops reproducing, `run.py` fails so that this file can be updated.

None of the findings was reproduced by running a compiled module or a browser. They come from source reading plus the solver model.

## Defects

### F1. A long JSPI sleep returns early (medium)
- Location: `packages/sema/src/NativeFFI/WasmJS/WasmJsAdapterGenerator.cj:670-673`, template emitted by `WasmJsAdapterGenerator.Generate` (line 1043).
- `setTimeout(resolve, Number(ms), 0)` receives an i64 count, but a browser timer delay is an int32.
- Counterexample: `ms = 2147483664`. The delay becomes `ms mod 2^32` read as signed, and a negative value fires at once. Every sleep longer than 2147483647 ms (about 24.8 days) is affected, including `Duration.Max`-style waits.
- Fix: loop over chunks of at most 2147483647 ms until the full time has passed.

### F2. `poll_oneoff` can succeed with zero events (low)
- Location: `packages/rt_wasm/wasm_js_host.cj:304`, `__wasi_poll_oneoff`, second pass at line 320; `jsPollDelay` at line 286.
- The delay of an absolute deadline is computed twice. If the wall clock steps back between the two passes, the second value exceeds the minimum and no subscription is selected.
- Counterexample: `deadline=1800000001000000000, wall_first=1800000000000000000, wall_second=1799999999997790720` (ns). The call still sleeps, then returns success with `ready = 0`.
- Fix: read each clock once per call and use that value in both passes.

### F3. `Thread` sleep silently does nothing when the host cannot sleep (medium)
- Location: `packages/rt_wasm/wasm_eh_reactor_jspi.cj:197-199`, `hostSleep`.
- `let _ = jsSleepNs(...)` discards the result. On a browser main thread without JSPI the host returns -58 (`sdk/browser-wasm/js/cjc-browser-sdk.mjs:435`).
- Counterexample: `host_rc = 0xFFFFFFC6` (-58). `poll_oneoff` reports the same error correctly.
- Fix: report the failure from `CJ_MRT_Sleep` with a diagnostic, or document that sleep is a no-op there.

### F4. The SDK `threads` flag is dropped by the native compiler (medium)
- Location: `packages/browser/src/BrowserCompiler.cj:861-871`, `parseRequestFlags`. SDK side: `cjc-browser-sdk.mjs:29` and `:181`.
- The SDK offers `threads` and adds `+atomics` to the LLVM features. The native parser skips the key, argv has no `--wasm-threads`, and `buildWasmJsLdArgs` has no shared-memory options.
- Counterexample: `slot = 6` (`threads`).
- Fix: reject `threads` in the SDK until the browser pipeline supports it, or carry it through all three places.

### F5. A request that is not a JSON object is accepted (low)
- Location: `packages/browser/src/BrowserCompiler.cj:879`, `parseCompileRequest`.
- It returns an empty request with `parseError` unset. `browserCompileImpl` then compiles any `.cj` files already in `/work`, or reports `E_NO_INPUT` instead of `E_BAD_REQUEST`.
- Counterexample: first byte `48` (decimal character code). Text after the closing `}` is also not checked.
- Fix: set `parseError` when the first byte is not `{` and when input remains after the object.

### F6. Request keys `args`, `jsAssets` and `abi` are ignored (medium)
- Location: `packages/browser/src/BrowserCompiler.cj:904-905`, `parseCompileRequest`. SDK side: `cjc-browser-sdk.mjs:816-817`.
- `extraArgs` and JS assets that a caller passes to the SDK have no effect on a native browser compile, with no diagnostic. An ABI version mismatch is not detected by this parser either.
- Counterexample: `slot = 0` (`args`).
- Fix: consume the keys, or return an error for values the browser compiler cannot honour.

### F7. Unknown options silently select defaults (low)
- Location: `packages/browser/src/BrowserCompiler.cj:209` and `:214`, `browserCompileImpl`.
- An unknown `optLevel` becomes `-O0` and an unknown `outputType` becomes `exe`. The SDK rejects an unknown `optLevel` (`cjc-browser-sdk.mjs:160`), so this affects direct callers.
- Counterexample: `level=6, mode=3` (outside the listed values).
- Fix: return `E_BAD_REQUEST`.

### F8. The host import verifier rejects only one WASI namespace (low)
- Location: `packages/driver/src/WasmExportVerify.cj:198` and `:202`, `VerifyWasmJsHostImports`.
- Modules such as `wasi_unstable`, or component names starting with `wasi:`, pass because any module other than `cj` is skipped.
- Counterexample: `module = 1` (1 is `wasi_unstable`, 2 is `wasi`).
- The verifier runs only through `VerifyWasmJsExports` in the native driver (`Wasm_CJNATIVE.cj:419`), so browser compiles are not checked. No matching check rejects `cj.*` imports on wasi, wasip2 or wasip3. Those targets rely on the `@When` gates, which this suite proves.
- Fix: reject every module that starts with `wasi`, call the check in the browser pipeline, and add the inverse check for WASI targets.

### F9. A browser `staticlib` request exports `_start` (low)
- Location: `packages/browser/src/BrowserCompiler.cj:552-555`, `buildWasmJsLdArgs`.
- Every mode except `dylib` gets `--export=_start`. The native driver restricts it to `EXECUTABLE` (`Wasm_CJNATIVE.cj:295`).
- Counterexample: `dylib=False, freestanding=False, mode=2` (mode 2 is `staticlib`).
- Fix: export `_start` only for `exe`, and archive or reject `staticlib`.

### F10. Diagnostics lose control characters (low)
- Location: `packages/browser/src/BrowserCompiler.cj:581`, `jsonEscape`.
- Every control character other than newline, carriage return and tab becomes a space, so the original text cannot be recovered.
- Counterexample: `char_a=0, char_b=4`.
- Fix: emit `\u00XX`.

## Observations, not defects

- The "15-function" ABI is 14 imports in `rt_wasm` plus `print`, which only `packages/wasmemit/src/WasmRuntimeHelpers.cj:65` imports. All 15 signatures agree.
- The SDK rejects a path that climbs above the root, while `VfsNormalize` stops at the root. Every path the SDK accepts means the same file natively (`vfs_sdk_native_same_path`).
- `jsTransfer` trusts the host not to return more bytes than requested. The shipped host obeys this, but a host that a user supplies could make `left -= n` wrap.
- `WasmModuleBuilder.addData` has no check for a data offset above 4 GiB. The proof assumes data below 2 GiB.
- Allocator exports differ. `buildWasmJsLdArgs` exports `malloc` and `free` for every non-freestanding module (`BrowserCompiler.cj:549-550`), while the native driver does so only when `WasmJsNeedsHostAllocatorExports` holds (`Wasm_CJNATIVE.cj:472`). `browser_runtime_init_exports` proves only what the browser side does.
- `collectBrowserSources` (`BrowserCompiler.cj:144`) clears old `.cj` and `.ll` files only under `/work`. A request can name an absolute path elsewhere, and that file stays in the VFS across compiles. It is not compiled again unless a request names it.
- `jsTransfer` reads the host's byte count as an i32. A single transfer of 2^31 bytes or more would look like an error.
- No theorem ties the wasm `__cpp_exception` tag type to the `WebAssembly.Tag` in the JS adapter. By reading, both use one i32.

## Proof limits

- Loops are proved by one symbolic step or a fixed unrolling: LEB128 up to five bytes, VFS paths up to five segments, `poll_oneoff` with two clocks.
- Array sizes use symbolic counts with element sizes 1 to 127 bytes. The heap-limit theorem uses one byte elements.
- Several theorems compare tables or signatures over a finite index. They are finite checks expressed in Z3, not arithmetic results.
- The JSPI proofs execute the assembly text of both exception dialects. They cover a callee that returns and one that throws. The runtime helpers they call (`cjw_fiber_*`) are assumed to return.
- Import gating is proved at source level. No linked module was inspected.

## Packages without findings

`packages/lltext` layout, `packages/wasmemit` encoding, `wasm_heap.cj`, `wasm_atomics.cj`, `wasm_wasip3.cj` `cabi_realloc`, and both JSPI exception dialects had no discrepancy in the modelled properties.
