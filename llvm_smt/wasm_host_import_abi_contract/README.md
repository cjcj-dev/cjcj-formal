# Wave 32 · Wasm host import ABI contract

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

Run from any directory with Python 3.10+, the Python Z3 bindings (`z3-solver`) and Node.js with Preview 1 WASI. Tested with Python 3.13, Z3 5.5 and Node 23.11. Node's bundled Acorn parser is accessed via `--expose-internals`, with an installed `acorn` package as fallback. The suite reads source files and never runs checkout code, builds a repository or requires a WASI sysroot.

```sh
python3 llvm_smt/wasm_host_import_abi_contract/run.py
```

The defaults select `wt_010_int_cjcj` and `wt_010_int_rt`. Set `CJCJ_ROOT` and `RT_ROOT` to the **checkout roots** to relocate both. The two supporting sema files listed in `anchors.json` supply the symbols behind dynamic codegen attributes. The manifest uses the `cjcj-formal/scripts/check_source_anchors.py` schema.

- The default run exits 0 on the audited checkout, prints the known SAT witness and requires all controls to pass. Only the exact SDK file fingerprint in `run.py` qualifies for the expected missing `standaloneWasi.poll_oneoff`. An edited SDK must provide the function. A corrected SDK passes without changing the model.
- Use `--strict` to fail on the existing defect too. Use this for continuing enforcement after the SDK is fixed. Strict mode still respects target selection.
- Use `--verbose` for every foreign declaration, provider classification, guest signature, origin, host member and mutant. A parse error, unknown import, unrecognized violation, solver timeout or surviving control exits nonzero.

### What the proof covers

`guests.py` walks runtime Cangjie including test declarations and embedded assembly, and compiler production Cangjie under wasmemit and codegen. It examines both requested template sources, checks the compiler's import encoder, resolves guest-internal runtime calls and traces concrete sema imports. The 40 foreign declarations resolve to 25 libc symbols and 15 assembly definitions. The explicit libc dependency summary was checked using local wasm32-wasi and wasm32-wasi-threads link probes. It is an input to the proof and should be reviewed when the libc changes. Compiler test fixtures are excluded from production emission.

`hosts.cjs` parses the SDK and embedded JavaScript with Acorn. It follows object spreads, return objects, adapter overrides, named functions and the plugin allowlist. It checks the installed Node provider's actual function lengths and the additional stdio wrappers. It inspects defaulted JS parameters syntactically. The adapter's per-program symbols are checked at the routing level.

For each host, a finite bit vector assigns one bit to each distinct module and field pair. `run.py` asks Z3 to find a one-hot guest key in `GuestImports & ~HostExports`, or a witness of incompatible type vector, arity, named operand order or return shape. It blocks each witness until UNSAT. Every solver uses a 5,000 ms timeout. The full-union comparison also lists unsupported target combinations. See [FINDINGS.md](FINDINGS.md) for the explicit mode boundaries and call chain.

The checks cover declared core types and observable JS signature structure. They do not prove JS body semantics, errno handling, wait timing, caller overrides or the contents of arbitrary linked binaries. New declaration forms may require extending the source recognizers.

### Negative controls

A positive baseline is proved for each mode before mutations. Only the standalone control baseline borrows the generated poll signature in memory when absent. The real checks always use the original sources. Every mutant must yield exactly the intended key and reason.

- 48 removals cover every required key in each mode.
- 33 JavaScript source edits are reparsed, including removals from the plugin allowlist and wrong arities for all nine requested functions.
- Four further edits change `cj.print` operand width, `cj.panic` result, clock precision width and poll operand order.

The set of removals grows with the guest profiles.
