# Wasm and JS codegen verification

The reference checkout is cjcj `a406e35d394dde2082eaf6bf903c325e34c054ae`. Run from this directory with Python 3.10+, z3-solver 4.13.3 or newer, Node with Wasm EH support, and the Java/TLC bundle at `/tmp/npt_tlc_dl`.

```sh
python3 run_spec_cjcj_wasm_js_codegen.py
python3 run_spec_cjcj_wasm_js_codegen.py --cjcj /root/cj_build/wt_010_cjcj --native on
CJCJ_ROOT=/root/cj_build/wt_010_cjcj python3 run_spec_cjcj_wasm_js_codegen.py --native off
python3 check_spec_wasm_js_codegen_smt.py
```

The CLI path overrides `CJCJ_ROOT`. The runner places compiler outputs and TLC metadata in temporary subdirectories here. `TLC_HOME` can select another directory containing `tla2tools.jar` and optionally `jre/bin/java`.

## What passes mean

For a reference relation R and a modeled lowering L, soundness excludes any input/output pair in L outside R. Completeness excludes any pair in R missing from L. Both include the actual post-state or encoded bytes. Rejection is distinct from a successful empty result. The proofs concern the specified relations and bounds. The compiler is checked separately against them. A finding documents a difference in the source and does not change the reference relation.

* TLC explores 3,759 states and 1,843 terminal decisions. The Python BFS independently builds the expected state set and compares it with the complete TLC dump. Both acceptance and rejection must occur in each family. TLC must reject a surrogate-accepting mutant on Soundness and a four-byte scalar rejection on Completeness. BFS also checks the direction of each mutation.
* Z3 checks 17 relations with a 15,000 ms timeout per query. Each has a positive witness, two UNSAT inclusion checks, and two SAT mutant checks. An unexpected result or unknown fails the suite.
* Source checks validate all symbols and regular expressions in `anchors.json`, compare CHIR ordinals, opcode tables, memory immediates and ABI mappings, and resolve finding locations from the checkout. The scanner lives in browser, and the EH switches and component encoder live in driver.
* Python replays the straight-line Wasm builder calls in the 27 runtime bodies with independent module and LEB encoders. V8 validates their instruction and stack types, compares every valid scalar against Node UTF-8, checks all surrogate traps, and exercises allocation, page growth and malformed modules. The EH modules are independent witnesses for the dialect rules.
* Native mode compiles the three wasmemit sources, browser token scanner and glue, frontend length helpers and P3 encoder/checker together with `native_probe.cj`. It uses the checkout's existing CHIR, lexer and supporting archives and two runtime shims. It exercises verified CHIR fixtures and actual Wasm outputs, including the wrapper with and without initialization. It also checks all 12 WIT scalar mappings against all four core scalar parameter types. This is a focused harness, without a full browser build or LLVM pipeline run.

Native mode defaults to auto. It requires `cc`, a compatible Linux x86-64 SDK (`CJCJ_PROBE_SDK`, default `/root/verify_each_work/sdk`) and the checkout's `target/release` archives. Auto skips native compilation when the SDK or archives are absent. Use `--native on` to require it or `--native off` for a source-only checkout. Native mode builds and runs code from the selected checkout.

## Scope and limits

| Area | Checked fragment |
| --- | --- |
| Instructions | Four numeric types, representative numeric binary operations and conversions, loads/stores, select, drop, direct and indirect calls with an example signature. TLC stack depth 0–3, SMT 0–4. Wrapper fallthrough must leave one i64. |
| Exceptions | One isolated dialect per function, a typed catch with i32 payload in TLC, typed catch or catch-all and propagation in SMT. Core may use either dialect. WASI component policy selects try_table. The host fallback model starts at a Wasmtime attempt. |
| Text and memory | Full 32-bit Rune input and canonical byte relation in SMT. Alignment at powers of two through 16, nonwrapping bump allocation with aligned incoming heap, 64 KiB pages, active data bounds. TLC samples boundaries at the emitter's 64 MiB maximum. |
| Export scanner | Lexer token classes, one export annotation, modifiers, trivia, intervening annotations, barriers, and normalized quoted names. SMT covers four intervening tokens and the induction step of balanced bracket skipping. Native probes cover real source syntax. |
| ABI | Direct scalar WIT lifts through 16 parameters, command export shape, JS class handles, Unit sret and owner slots, C singleton aggregates, WASI header dispatch and two length-prefixed fields. The models abstract away LLVM internals, component scheduling and general WIT grammar. |

## Findings on the reference checkout

The runner emits one line per discrepancy. `[FIND-UNSOUND]` denotes an accepted wrong result, invalid output or lost control flow. `[FIND-FP]` denotes a missing valid lowering or export within the stated contract. Missing opcode cases describe coverage gaps in the direct backend. The standalone JS checks use the language annotation options as the export contract.

The native harness reproduced 11 discrepancies. They include an extra i32 from a Unit initializer, an active data segment one byte past the initial 16 pages, lost TRY_DIV unwinding, integer ABS returning its input, rejected FABS and TRY_EXP, skipped alias and ignore options, collisions with memory and instance, and acceptance of a type in place of the WASI run interface. Three further checks use source control flow for handled RAISE_EXCEPTION, TRY_INVOKESTATIC, and the VFS-only export path. The runner distinguishes native and static evidence. A passing exit status means the model, controls and harness checks succeeded. It leaves all compiler defects in the checkout untouched.
