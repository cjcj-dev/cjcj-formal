# Wave 32 · Wasm host import ABI

## Status at v0.0.10

Checked against cjcj `cc2b1bf7f3` and cjcj-runtime `c9732ffd10`: 24 anchors, 123 negative controls, 0 violations.

- wasm32-js imports exactly 15 `cj` host functions and no `wasi_snapshot_preview1` function.
- `cjc-browser-sdk.mjs` and `WasmJsAdapterGenerator.cj` provide the same 15 functions and contain no
  hand-written WASI polyfill. Six controls put a polyfill back and are rejected.
- `wasm_js_host.cj` is linked only for `wasm32-js`. The WASI targets keep standard WASI imports.
- The old audited-SDK exemption and the `--strict` switch are gone: every run is strict.

## Original audit (before the fixes)

Line numbers and results below refer to the revision audited at the time.

> **pins（v0.0.9）对账说明**：本套件最初基于 v0.0.10 集成树编写，正文的符号数量与源码行号沿用原稿；
> `anchors.json` 与 `run.py` 已逐条重绑到 `pins.json` 的 v0.0.9 源码，以二者为准。

The only missing **required** import in the four supported profiles is **`standaloneWasi → wasi_snapshot_preview1.poll_oneoff`**. A module retaining the sleep path can fail at instantiation before it ever sleeps. Both `cj` imports are present. The generated glue and the Node plugin runner cover the entire 14-function Preview 1 command profile.

This audit used `wt_010_int_cjcj` at `fbaf9bd5c785` and `wt_010_int_rt` at `cf6c1e21b698`. Paths under `packages/rt_wasm/` are relative to `RT_ROOT`. Other source paths are relative to `CJCJ_ROOT`.

### Reproduced defect

1. `packages/rt_wasm/wasm_eh_reactor_jspi.cj:182` defines `CJ_MRT_Sleep`. The Preview 3 branch leaves at line 186. The remaining positive-duration path calls `clock_nanosleep` at `packages/rt_wasm/wasm_eh_reactor_jspi.cj:192`.
2. `packages/rt_wasm/wasm_atomics.cj:155` declares the libc function. The runtime links wasi-libc, as shown at `packages/rt_wasm/tests/run_wasm32_test.sh:175`. A local link probe retaining `clock_nanosleep` in wasm32-wasi libc emitted `wasi_snapshot_preview1.poll_oneoff`. The guest ABI is `(in: i32, out: i32, n: i32, nout: i32) → i32`. Searching the runtime for the literal name alone would miss this edge.
3. `sdk/browser-wasm/js/cjc-browser-sdk.mjs:386` defines just `fd_write` and `fd_read`. At `sdk/browser-wasm/js/cjc-browser-sdk.mjs:413`, `standaloneWasi` spreads that object at line 414. Its remaining properties end at line 445 without `poll_oneoff`. The no-glue selection is at `sdk/browser-wasm/js/cjc-browser-sdk.mjs:513`, namespace merge at line 516 and direct instantiation at line 522.
4. A minimal module with a single four-parameter `poll_oneoff` import and an empty `_start` reproduced Node's “function import requires a callable” error via the SDK. Supplying just that callable through the caller's imports made instantiation succeed. This checks linkage only.
5. The existing implementation in `packages/sema/src/NativeFFI/WasmJS/WasmJsAdapterGenerator.cj:614` accepts `input, output, n, count`. It handles one clock subscription, can return 58 for an unsupported wait at line 625, and writes the event count at line 635. The adapter installs it at `packages/sema/src/NativeFFI/WasmJS/WasmJsAdapterGenerator.cj:682`, then merges caller overrides at line 683. The plugin includes it at `packages/frontend/src/WasmPluginHost.cj:317` and delegates at line 326.

**Recommended repair** — supply the four-slot clock-poll implementation in the standalone object with the SDK memory accessor. Preserve the unsupported-wait behavior for browser main threads. A constant success stub would leave the event and count unwritten. No checkout was changed.

### Profile results

| Host | Required keys | Result |
| --- | ---: | --- |
| `standaloneWasi` | 14 | 13 present, missing `poll_oneoff` |
| `glueWasi` | 18 | 14 Preview 1 functions, three fixed JS interop hooks and JS worker spawn present with the corresponding features |
| `pluginHost` | 14 | All present in the Node WASI allowlist and available from the actual Node provider |
| `cjHost` | 2 | Both present, including the defaulted third `print` parameter |

The suite checks the 14 generated functions before merging and the SDK's two stdio overrides independently. `sdk/browser-wasm/js/cjc-browser-sdk.mjs:387` and `sdk/browser-wasm/js/cjc-browser-sdk.mjs:400` override the defaults at `packages/sema/src/NativeFFI/WasmJS/WasmJsAdapterGenerator.cj:592` and line 604. The SDK passes them to glue at `sdk/browser-wasm/js/cjc-browser-sdk.mjs:550`.

The following table records the command profile's sources. A linked program can use any subset.

| Preview 1 functions | Evidence or additional contract |
| --- | --- |
| `args_get`, `args_sizes_get` | Command startup via `packages/rt_wasm/wasm_eh_reactor_jspi.cj:837` and `packages/rt_wasm/tests/run_wasm32_test.sh:175` |
| `environ_get`, `environ_sizes_get`, `proc_exit` | `getenv` and `exit` at `packages/rt_wasm/wasm_atomics.cj:149` and line 157, `_exit` at `packages/rt_wasm/wasm_heap.cj:27` |
| `fd_write` | `write` at `packages/rt_wasm/wasm_atomics.cj:151`, called at line 238 |
| `fd_close`, `fd_fdstat_get`, `fd_seek`, `fd_write` | Stdio closure of test-only `putchar` at `packages/rt_wasm/wasm_alloc_test.cj:4` |
| `clock_time_get`, `poll_oneoff` | `packages/rt_wasm/wasm_atomics.cj:153` and line 155 |
| `sched_yield` | Threaded libc for `pthread_create` and `pthread_detach` at `packages/rt_wasm/wasm_threads.cj:929` and line 933 |
| `fd_read`, `random_get` | Additional stdin and entropy requirements, independent of libc reachability. SDK implementations at `sdk/browser-wasm/js/cjc-browser-sdk.mjs:400` and line 436 |

The standalone JS shims for `fd_seek`, `args_get` and `environ_get` intentionally ignore trailing arguments at `sdk/browser-wasm/js/cjc-browser-sdk.mjs:424`, line 426 and line 428. The suite recognizes those specific bodies. All three are callable. The arguments and environment size calls advertise zero entries. The generated versions use full parameter lists at `packages/sema/src/NativeFFI/WasmJS/WasmJsAdapterGenerator.cj:587` through line 589.

### Complete cross-host differences

These absences matter when mixing targets. The unprojected Z3 checks print them on every run. The browser modes include the SDK's conditional `cjHost`. Caller-supplied imports are excluded.

| Missing from | Keys | Source anchors and scope |
| --- | --- | --- |
| Standalone browser | `wasi_snapshot_preview1.poll_oneoff` | Required defect above |
| Standalone browser and plugin | `env.cjw_host_retain`, `env.cjw_host_release`, `env.cjw_import_release` | `packages/sema/src/NativeFFI/WasmJS/ForeignMembers.cj:65`, lines 68 and 83, `packages/sema/src/NativeFFI/WasmJS/InteropSurface.cj:169` and line 176. Only generated JS installs them at `packages/sema/src/NativeFFI/WasmJS/WasmJsAdapterGenerator.cj:691` and line 692. Standalone merges at `sdk/browser-wasm/js/cjc-browser-sdk.mjs:514`. Plugin restricts namespaces at `packages/frontend/src/WasmPluginHost.cj:324`. |
| Standalone browser and plugin | `env.cjw_thread_spawn` | JS threads only, `packages/rt_wasm/asm/wasm_worker.cj:44` through line 47. Generated worker hook at `packages/sema/src/NativeFFI/WasmJS/WasmJsAdapterGenerator.cj:738` points to `spawn(arg)` at line 838. The shared memory binding is at line 739. |
| All three JS execution paths | `wasi.thread-spawn` | Non-JS threads only, `packages/rt_wasm/asm/wasm_worker.cj:50` through line 53. `packages/rt_wasm/wasm_threads.cj:940` dispatches through the runtime hook or the default at line 944. The separate runtime test runner supplies this namespace at `packages/rt_wasm/tests/run_wasm32_test.sh:132`. The browser objects at `sdk/browser-wasm/js/cjc-browser-sdk.mjs:514` and the worker bindings at `packages/sema/src/NativeFFI/WasmJS/WasmJsAdapterGenerator.cj:737` do not supply it. The plugin rejects it at `packages/frontend/src/WasmPluginHost.cj:324`. |
| Plugin | `cj.print`, `cj.panic` | The plugin accepts only Preview 1 functions at `packages/frontend/src/WasmPluginHost.cj:324` and installs only that namespace at lines 353 and 359. Emitted at `packages/wasmemit/src/WasmRuntimeHelpers.cj:65` and line 70. The SDK supplies them at `sdk/browser-wasm/js/cjc-browser-sdk.mjs:477` and line 482, conditional on the module at lines 512 and 517. |

The plugin additionally allows `clock_res_get`, `fd_prestat_get`, `fd_tell` and `fd_sync` at `packages/frontend/src/WasmPluginHost.cj:317` and line 318. Neither browser object defines these four. No scanned guest edge or audited libc dependency requires them. The plugin's denial stub at line 326 does not count as support. Its optional wrappers are at lines 333, 343 and 350. The native `sigaction` at `packages/frontend/src/WasmPluginHost.cj:54` belongs to the compiler process.

### Linkage boundaries

- Both LLVM paths select `cangjie_js` or `env` and use `binding.symbol` at `packages/codegen/src/WasmJsInteropCodeGen.cj:35`–36 and 58–59. Provider symbols depend on the program. The manifest supplies their names and modules at `packages/sema/src/NativeFFI/WasmJS/InteropSurface.cj:322`, 379, 402 and 406. The adapter emits rows at `packages/sema/src/NativeFFI/WasmJS/WasmJsAdapterGenerator.cj:1069`–1071, then binds providers, callbacks and interfaces at lines 781, 783 and 785. Standalone and plugin modes have no such resolver. The suite checks the binding routes. It cannot establish availability of a particular user provider without that program.
- Runtime functions such as `cjw_jspi_entry` at `packages/codegen/src/WasmJspiCodeGen.cj:113` and `cjw_static_root_table_register` at `packages/codegen/src/WasmRoots.cj:109` resolve inside the guest. Their definitions are at `packages/rt_wasm/asm/wasm_eh_jspi.cj:110` and `packages/rt_wasm/wasm_roots.cj:318`. Preview 3 uses the dispatch table described at `packages/rt_wasm/wasm_wasip3.cj:5`–8.
- The generated adapter also installs an exception tag at `packages/sema/src/NativeFFI/WasmJS/WasmJsAdapterGenerator.cj:688`, extra runtime helpers at lines 695–732 and worker aliases at lines 737–738. These are checked separately from the observed fixed guest imports.
