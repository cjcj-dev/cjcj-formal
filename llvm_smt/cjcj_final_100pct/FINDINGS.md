# Wave 27 compiler verification

**91 new files bring production file anchoring from 706/797 (88.58%) to 797/797.** Two compiler defects were reproduced end to end, two more in compiled helper code. The checks also identified two profiling issues and one unreachable branch. The compiler checkout was left unchanged.

File coverage counts a source file once if a manifest anchors it. A proof concerns the selected decision or data invariant. The percentage does not measure statement coverage, the fraction of all functions proved correct, or whole-compiler correctness.

## Reproduce

```sh
export TMPDIR=/root/cj_build/.tmp_work
python3 /tmp/wave25_codex_formal/cjcj_final_100pct/run.py
python3 /tmp/wave25_codex_formal/cjcj_final_100pct/run.py --list
python3 /tmp/wave25_codex_formal/cjcj_final_100pct/run.py --probes
```

The default run and the compiled probes exited **0**. The default needs Python 3.10+, z3-solver (tested with Z3 5.5.0), the source checkout and prior manifests at the paths below. The runner sets TMPDIR internally. It audits all file and symbol sites before running the models. The optional probes use the checkout's `target/release/bin/cjc` and the Linux x86-64 SDK at `/root/cj_build/v010_work/v5_build/stage1_sdk/cangjie` (override with `WAVE27_SDK`). All probe writes go to a temporary directory. For helper probes, the runner copies three files into a common package and supplies the external `strtod` declaration used by an unrelated helper. The two compiler probes use the existing compiler binary directly.

There are **22 model groups, 39 SMT proofs, 23 rejected controls, 94,291 finite checks and 14 finite state machines** covering 4,745 reachable states and 14,407 transitions. Every proof requires satisfiable premises and an unsatisfiable negation. Each control also requires a satisfying input that breaks the mutated contract, then checks that the original cannot produce the mutated output on replay. Unexpected solver results fail the run. The state explorer checks invariants and dead ends and, for terminating protocols, reverse reachability from completion. This checks the existence of completion paths without assuming scheduler fairness.

A discrepancy is recorded separately from a mutation. A successful run confirms that the observed discrepancy still reproduces. After a compiler fix, update the affected fingerprint, model and witness together.

## Findings

Paths are relative to `/root/cj_build/wt_010_cjcj` at `b95b8ae0e8b6bfb694856bd3b7fbf73b275d6863`.

### 1. Float16 diagnostics disagree with emitted bits

**Compiler reproduction.** The following program builds and runs.

```cj
main() { println(65520.0f16.toBits()); println(0.00000004f16.toBits()) }
```

| Literal | Diagnostic helper | Compiled result | Observed warning |
| --- | --- | --- | --- |
| `65520.0f16` | `0x7bff`, largest finite half | `0x7c00`, infinity | None |
| `0.00000004f16` | `0x0000`, zero | `0x0001`, smallest positive subnormal | Too small |

The exponent gate at `packages/utils/src/FloatFormat.cj:11` misses values that round up into the next exponent. The shifts at `packages/utils/src/FloatFormat.cj:18` and `packages/utils/src/FloatFormat.cj:21` discard low bits without rounding. The caller at `packages/sema/src/CalcConstExpr.cj:35` removes the sign and uses zero and infinity tests at `packages/sema/src/CalcConstExpr.cj:44` and `packages/sema/src/CalcConstExpr.cj:53`. The helper also maps `1.0009f32` to `0x3c00` where nearest-even gives `0x3c01`. The SMT model checks the sign and exact truncation thresholds over finite binary32 bit patterns. Python's binary16 packing provides a separate check for these concrete values. Use the same rounded conversion for diagnostics and emission, including carries and subnormal ties.

### 2. A valid source filename can break JSON diagnostics

**Compiler reproduction.** Compile `func foo(): Int64 { true }` with `--diagnostic-format json --output-type=staticlib`. With filename `ab.cj`, stderr parses as JSON. With the single byte 0x1b between the letters a and b, the compiler exits 1 for the same type error and emits a raw ESC in the File field. Python's JSON parser rejects it at the exact byte. The probe constructs this filename programmatically.

`packages/basic/src/DiagnosticJsonFormatter.cj:153` routes the path through `packages/basic/src/DiagnosticJsonFormatter.cj:9`. The cases at `packages/basic/src/StringConvertor.cj:78`–87 cover only five C0 controls. The fallback at `packages/basic/src/StringConvertor.cj:276` copies each other byte unchanged. Exhausting ASCII with the extracted escape table found all 27 remaining C0 values cause invalid JSON. Encode these as `\u00XX`, as the trace formatter already does at `packages/basic/src/TimeTrace.cj:191`.

### 3. Valid two-byte UTF-8 sequences are classified as GBK

**Compiled helper reproduction.** `StringConvertor.GetStringEncoding("é")` reports GBK and `NormalizeStringToUTF8("é")` returns None. The bytes are C3 A9. The leading-one count is two, rejected at `packages/basic/src/StringConvertor.cj:168`. The detector then falls through from `packages/basic/src/StringConvertor.cj:377` to the GBK check at `packages/basic/src/StringConvertor.cj:380`. The conversion at `packages/basic/src/StringConvertor.cj:408` reaches the non-ASCII failure at `packages/basic/src/StringConvertor.cj:391`.

All 1,920 individual scalars U+0080 through U+07FF satisfy this failure pattern. The Windows paths at `packages/codegen/src/CHIRSplitter.cj:75` and `packages/codegen/src/CHIRSplitter.cj:90` assert on conversion failure at lines 80 and 95, then fall back to the input in non-debug builds. Windows was not exercised. Reuse the scalar-validating logic that accepts C2–DF at `packages/basic/src/Display.cj:280` and rejects overlong and out-of-range encodings.

### 4. The virtual filesystem permits a file to become its own child's directory

**Compiled helper reproduction.** Call `VfsWriteFile("/a", [1u8])` and then `VfsWriteFile("/a/b", [2u8])`. Both `VfsIsFile("/a")` and `VfsIsDir("/a")` return true. The target check at `packages/basic/src/Vfs.cj:82` considers only the full destination. The parent loop at `packages/basic/src/Vfs.cj:73`–75 inserts missing directory names without checking existing files. Validate the full ancestor chain under the lock before changing either collection. The probe exercises the in-memory API on Linux, without a browser host.

### 5. Profiling issues found by source analysis

- **JSON keys.** `packages/utils/src/UserCodeInfo.cj:28`, `packages/utils/src/UserTimer.cj:87` and `packages/utils/src/UserTimer.cj:91`, and `packages/utils/src/UserMemoryUsage.cj:80` and `packages/utils/src/UserMemoryUsage.cj:85` append keys without escaping. The modeled output for item `a"b` and value 1 fails JSON parsing. This concerns the recorder API. No CLI route to a quoted key was established. Reuse a complete JSON string encoder for every key.
- **RSS scaling.** `packages/utils/src/UserMemoryUsage.cj:115`–116 multiplies the resident page count by a fixed 4 KiB. For 1,024 resident pages on a 16 KiB system this reports 4 MiB instead of 16 MiB. Z3 proves the scale agrees for positive counts exactly when pages are 4 KiB. This is a portability issue derived from the arithmetic. No 16 KiB host was used. Query the host page size.

### 6. Dead mock-accessor branch

The filter at `packages/sema/src/Test/MockUtils.cj:183`–184 admits only function and property declarations. The variable check at `packages/sema/src/Test/MockUtils.cj:186` is unreachable. Its intended treatment of field accessors needs clarification before changing behavior. No end-user failure is claimed for this branch.

## Coverage audit

The baseline is a union of normalized `cjcj` file paths, intersected with existing production files. The runner uses `scripts/check_source_anchors.py` from `/root/cj_build/cjcj-formal` at `98e34b5bf9d6c3b39450e29fa419ed9ce79fe8ee`. It recomputes the difference on every run and excludes its own manifest. Prior symbol proofs were not rerun.

| Input | Manifests | Additional production paths |
| --- | ---: | ---: |
| `/root/cj_build/cjcj-formal/**/anchors.json` | 158 | 379 |
| `/tmp/wave24_codex_formal/*/anchors.json` | 10 | 175 |
| `/tmp/wave25_codex_formal/*/anchors.json` before this suite | 7 | 152 |
| Wave 27 | 1 | 91 |

The exact pre-wave gap is the sorted `anchors[].file` list in `anchors.json`, also printed by `--list`. All 91 paths are new. All **195/195 listed symbol sites** pass the repository symbol check and a line-specific check against SHA-256-pinned sources. They comprise 183 declarations, 10 public re-exports and two namespace declarations. `packages/plugin/src/Package.cj:2` and `packages/incremental_compilation/src/CachedASTFormatStructs.cj:1` contain only a package declaration and comments. They have structural checks against the plugin root and API, and the 13 matching cached AST reader/writer tables. No executable function is attributed to either file.

**Denominators.** Production means `packages/*/src/**/*.cj` passing the repository's `is_prod_source`, excluding the compiler unit-test package and three test-only CHIR support files gated by `@When[test]`. The compiler's mock implementation under capitalized `sema/src/Test` and the macro test-entry generator are production features. The 17 core packages defined in `coverage_report.py` move from **681/707 to 707/707** on that basis.

Using the report's filename filter alone across all package directories gives **709/841 before and 800/841 after** (95.12%). Its core-only count for .cj files is **710/741** after this wave. The 41 remaining paths under the broader filter are 38 testdata fixtures, two compiler unit-test files and one generated plugin test runner. They are listed individually under `baseline.report_only_uncovered`. That filter also counts the three already anchored test-only CHIR files. No tests were added to inflate production coverage.

| Package | Prior | Wave 27 | Production |
| --- | ---: | ---: | ---: |
| ast | 47 | 0 | 47 |
| basic | 4 | 30 | 34 |
| browser | 1 | 0 | 1 |
| chir | 116 | 0 | 116 |
| cjc | 0 | 3 | 3 |
| codegen | 85 | 0 | 85 |
| conditional_compilation | 3 | 1 | 4 |
| driver | 35 | 1 | 36 |
| flatbuffers | 3 | 1 | 4 |
| frontend | 25 | 0 | 25 |
| frontend_tool | 4 | 0 | 4 |
| incremental_compilation | 18 | 1 | 19 |
| lex | 6 | 0 | 6 |
| lltext | 6 | 2 | 8 |
| macro | 25 | 1 | 26 |
| mangle | 8 | 3 | 11 |
| meta_transformation | 4 | 0 | 4 |
| modules | 32 | 0 | 32 |
| option | 9 | 6 | 15 |
| parse | 28 | 2 | 30 |
| plugin | 6 | 1 | 7 |
| sema | 235 | 13 | 248 |
| utils | 3 | 26 | 29 |
| wasmemit | 3 | 0 | 3 |
| **All packages** | **706** | **91** | **797** |

## Model boundaries

Each anchor's `model` names a function in `run.py`. The runner requires the model to consume the corresponding pinned file. It combines source extraction and structural checks with hand-written abstractions of selected branches. Source hashes detect drift but do not prove equivalence between the compiler and these abstractions.

| Groups | Selected invariants and limits |
| --- | --- |
| `diagnostics`, `formats`, `tags` | All 1,069 diagnostic IDs, ordered names, severity and warning arrays, bilingual template slots including positional placeholders, synchronized publication for three callers, warning update locality, locale priority, ANSI framing and distinct numeric tags. Translation quality is outside scope. |
| `positions`, `encoding`, `unicode`, `half` | Floor search over subsets of eight keys, line clamping, bit-vector UTF-8 payload reconstruction, ASCII JSON escaping, width-table bounds, XID and NFC range separation, decomposition and composition lookups, Hangul arithmetic and binary16 diagnostic thresholds. |
| `bindings`, `contexts`, `mock`, `entries` | Public re-export resolution through forwarding chains, package and schema consistency, FFI context fields and separator placement, mock eligibility and ownership, nullary registration, entry selection and demangler metadata. These checks do not execute foreign runtimes. |
| `options`, `commands`, `cache`, `llvm` | Host triples and suffix selection, help entries, toolchain identity constraints, CLI dispatch, four-result collection with first exception retention, conditional-expression keys through depth two with NUL-free fields, intrinsic lookup and signature grammar, JSPI routing and a three-function worklist. |
| `buffers`, `paths`, `ownership`, `rollback` | Downward reallocation and close, complete writes, eight-byte reader bounds, five-segment normalized paths, VFS ancestor conflict, optional casts, single transfer and one-frame PSet rollback/replay through five edits over three keys. The hash function itself is opaque. |
| `workers`, `signals`, `profiles` | Local permits for three contenders, five tasks and two workers with success/failure and single consumption, signal status and one-shot gate, recorder masks, three distinct span keys, repeat close, log fallback through four writes and profile serialization. Atomic steps abstract locks, with no claim about OS scheduling or asynchronous signal safety. |

