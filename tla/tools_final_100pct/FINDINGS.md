# Wave 28 · cjcj-tools

**100 newly anchored files close the file-level gap.** The merged inventory covers 223/223 files in `packages/*/src/**`, 231/231 including nested LSP source roots, and 233/233 production Cangjie files across `packages/`. The seven discrepancies below are reproducible counterexamples to stronger claims. A successful run requires each witness to remain observable at this revision.

## Reproduce

```sh
export TMPDIR=/root/cj_build/.tmp_work
python3 /tmp/wave25_codex_formal/tools_final_100pct/run.py
```

The runner uses Python 3 and Z3 (tested with 5.5.0). It reads `/root/cj_build/wt_010_tools` at revision `985f9bad987f898278bec15630207dc1d09b08fa`. Set `CJCJ_TOOLS_ROOT` for another checkout of the same sources. It also reads the two baseline locations below. The default run makes no native builds.

The verified run exited 0 with **88 models, 61 SMT proofs, 11 finite state machines, 6,689 enumerated cases, 39 rejected controls and 7 discrepancy witnesses**. All 139 new file/symbol pairs passed declaration checks. The repository's `check_source_anchors.py`, run separately on a temporary copy of the Wave 28 manifest alone with `--no-siblings --require-all --tools /root/cj_build/wt_010_tools`, reported 100 passed, 0 failed and 0 skipped.

## Exact inventory

The runner uses `scripts/coverage_report.py` from `/root/cj_build/cjcj-formal` at `98e34b5bf9d6c3b39450e29fa419ed9ce79fe8ee`. It selects production `.cj` paths under `packages/`, excluding directories named `test`, `tests` or `unittest`, names starting with `test_` and names ending in `_test.cj`. Both implementations of the production `test.cj` command count.

It normalizes all 158 formal manifests through `check_source_anchors.extract_entries`, including repository aliases, and separately reads `/tmp/wave24_codex_formal/tools_cjpm_lint_fmt_cov_prof/anchors.json`. Intersecting with existing production paths yields 66 files from formal and 93 from Wave 24. They share 26. This leaves 233 − (66 + 93 − 26) = 100. The sorted `anchors.json` entries are the exact set difference. The runner rejects missing, duplicate or extra paths.

| Package | Formal | Wave 24 additions | Wave 28 additions | Total |
|---|---:|---:|---:|---:|
| cjcompat | 9 | 0 | 2 | 11 |
| cjcov | 4 | 2 | 2 | 8 |
| cjfmt | 7 | 1 | 1 | 9 |
| cjhead | 3 | 0 | 2 | 5 |
| cjlint | 6 | 37 | 2 | 45 |
| cjpm | 24 | 25 | 59 | 108 |
| cjprof | 5 | 2 | 10 | 17 |
| cjtrace-recover | 1 | 0 | 0 | 1 |
| hle | 0 | 0 | 18 | 18 |
| lsp | 7 | 0 | 4 | 11 |
| **Total** | **66** | **67** | **100** | **233** |

The 95 direct source additions plus three files in `packages/lsp/server/src/` account for 98. The other two are `packages/cjpm/build.cj` and `packages/cjprof/platform/windows/live.cj`. The checkout has no `packages/cjd`. The existing trace anchor already covers its one production file. At `packages/hle/src/dtsparser/placeholder.cj:7`, the sole declaration is the package itself. Its model checks the namespace and absence of executable declarations.

## What the checks establish

Each new entry ties a named model to declaration lines, exact source patterns and a whole-file SHA-256 digest. The runner verifies those links and requires every model to execute. It checks satisfiable premises before refuting each negated claim. Unknown solver results fail. Every synthetic control must admit a counterexample under the original assumptions. Controls include an off-by-one member index, accepting conflicting installation sources, swapped length bytes, a missing array-stack slot, committing a dump of inconsistent length and dropping an edit ending exactly at a mapped offset.

These are selected contracts on source-pinned abstractions. File coverage measures whether a file has a checked model. Symbol verification measures the listed declarations. Neither metric proves every function or all compiler and runtime behavior. Arithmetic uses mathematical integers unless a bit-vector or an explicit range is present. Filesystem and process results are inputs. Generated HLE code is modeled at the template level. Source-derived checks include the actual XML placeholders, 105 lint signatures, command dispatch table, 24 TOML token codes, type conversions, GN library labels, error codes and HLE declaration-file expression.

The feature model tests all 512 directed graphs on three features against all eight initial sets, comparing traversal to the least closed superset. The FSMs exhaust reachable states of the stated abstractions. Bounds include three release events, three map keys or callback identities, directory walks up to six entries, and LSP option streams up to five tokens. TOML array syntax treats each completed value as one token. The rename proof assumes two disjoint edits in one file and an offset at or beyond the second edit. The interpolation proof assumes valid inner bounds. The cache proof covers 1, 2, 4 and 8 byte writes. The JSON byte check exhausts ASCII.

## Discrepancies

I checked the following cases with Cangjie 0.0.9 (cjcj), x86_64 Linux, using the SDK at `/root/verify_each_work/sdk` and temporary source copies under `TMPDIR`. F2, F3 and F7 used extracted function bodies with the dependencies described below. The automated witnesses in `run.py` use the pinned source and Python models. No production code was changed.

### F1 · A failed pre-build child yields a successful hook

At `packages/cjpm/build.cj:26` the hook records the child status, prints it at `packages/cjpm/build.cj:27` and returns zero at `packages/cjpm/build.cj:30`. The Windows target branch repeats this at `packages/cjpm/build.cj:40` and `packages/cjpm/build.cj:44`. In a temporary directory I compiled the copied hook with `--cfg=target=x86_64-unknown-linux-gnu` and supplied a `build/build.py` that exits 7. Running the hook with `pre-build` printed 7 and exited 0. Propagating the child failure would let the caller stop the build.

### F2 · The publication error overstates the size limit

`packages/cjpm/src/implement/publish.cj:124` checks the signed Int32 maximum. The message at `packages/cjpm/src/implement/publish.cj:125` states 4 GB. Passing 2,147,483,648 to `size2Bytes` with an English translation stub returned None and printed that message, without allocating a large file. The largest accepted nonnegative input is 2,147,483,647. The proof checks byte order for the accepted range. The diagnostic should give the actual bound.

### F3 · Uninstall success can coexist with a failed removal and a failed save

`packages/cjpm/src/implement/uninstall.cj:27` accumulates success with OR. The error branch at `packages/cjpm/src/implement/uninstall.cj:28` leaves earlier successes intact. At `packages/cjpm/src/implement/uninstall.cj:35` the save result is discarded before returning the accumulator at `packages/cjpm/src/implement/uninstall.cj:37`. The save routine can return false at `packages/cjpm/src/implement/install.cj:438`. A compiled probe of `doUninstall` with a successful list load, removal outcomes [true, false] and a false save result printed a removal error and returned true. This is an any-success contract. Callers cannot infer full removal or persistence from true.

### F4 · Indexed insertion leaves a TOML map entry invisible to iteration

`packages/cjpm/src/toml/linkedhashmap.cj:113` writes the backing table directly. The ordinary insertion path updates the order list at `packages/cjpm/src/toml/linkedhashmap.cj:48`. Size and iteration read that list at `packages/cjpm/src/toml/linkedhashmap.cj:17` and `packages/cjpm/src/toml/linkedhashmap.cj:105`. On an empty map, `m["x"] = 7` produced `contains=true size=0 empty=false iterationEmpty=true`. The reachable-state proof starts empty and covers single-key add, remove and clear. Routing indexed writes through add would preserve its invariant. The separate TomlObject setter already calls put at `packages/cjpm/src/toml/toml_value.cj:305`.

### F5 · Left stripping tests the entire suffix

`packages/cjpm/src/toml/str_ext.cj:53` tests whether the supplied prefix contains the remaining suffix. At `packages/cjpm/src/toml/str_ext.cj:56` it also shrinks the string while the loop index advances. A same-package probe of `" abc".stripLeft(" ")` returned the unchanged four bytes. This violates the usual leading-space removal contract. The witness concerns the helper directly. No downstream parsing failure was assumed.

### F6 · An empty error payload loses the error tag

At `packages/cjpm/src/util/result.cj:130` the fold appends error elements. It decides whether any input failed using only the accumulated size at `packages/cjpm/src/util/result.cj:133`. The success branch at `packages/cjpm/src/util/result.cj:136` returns the successful values. A compiled transform over [0, 42] returning `Err(Array<String>())` then `Ok(42)` produced `isOk=true result=[42]`. A separate failure flag would preserve the tag even for an empty error array.

### F7 · An unrelated JSON key can override the TypeScript declaration file

`packages/hle/src/main.cj:397` uses `[types|typings]`, a single-character class. A search can start at the last letter of another key. The first capture is returned at `packages/hle/src/main.cj:400` and used at `packages/hle/src/main.cj:383`. I ran the extracted `getTypeDeclFile` with a real temporary file and adjacent `oh-package.json5` containing `{"status":"wrong.d.ts","types":"api.d.ts"}`. It returned `wrong.d.ts`. Reading the full property name would distinguish the two fields.

## Baseline drift

All 635 distinct prior file/symbol pairs on present production paths pass the formal repository's symbol-presence check. The 139 newly declared pairs bring that total to 774. The baseline also contains ten unmatched regular expressions on four present files. These affect earlier pattern checks independently of the file-set calculation. The runner reports them separately and requires all Wave 28 patterns to match.

| Present source location | Earlier pattern mismatch |
|---|---|
| `packages/cjlint/src/FrontendPipeline.cj:193` | The old test-quality call is absent from the package analysis sequence. |
| `packages/cjlint/src/Main.cj:110`, `packages/cjlint/src/Main.cj:241`, `packages/cjlint/src/Main.cj:255` | Five ratchet/baseline patterns are absent. A sixth expects var where this revision uses let. |
| `packages/cjcov/src/core/parsecov.cj:382` | Two expressions expect startsWith for @Test. This code uses contains. |
| `packages/cjprof/src/elf.cj:68` | The range check has different whitespace. |

Four historical paths are absent from this checkout and therefore outside the denominator. Their references in `cjcj-formal` are `tla/spec_tools_cjfmt_cjlint_cov_prof/anchors.json:9` (TestQualityRules), `tla/spec_tools_cjfmt_cjlint_cov_prof/anchors.json:69` (RatchetDiff), `tla/spec_tools_lsp_cjpm_incremental/anchors.json:222` (command/map) and `tla/spec_tools_lsp_cjpm_incremental/anchors.json:235` (implement/map). Neither baseline was edited.
