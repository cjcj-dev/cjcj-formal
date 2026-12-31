# Wave 35 compiler driver verification

Run from any directory with Python 3 and Z3 installed.

```sh
TMPDIR=/root/cj_build/.tmp_work python3 llvm_smt/deep_driver_build_wave35/run.py
```

`CJCJ_ROOT` defaults to `/root/cj_build/wt_010_int_cjcj`. The checkout is a read-only input. Verification requires no build or repository writes.

| Primary anchor package | Proofs | SAT mutants | Distinct declarations |
|---|---:|---:|---:|
| option | 72 | 72 | 35 |
| driver | 67 | 67 | 44 |
| frontend | 38 | 38 | 24 |
| frontend_tool | 30 | 30 | 20 |
| Total | 207 | 207 | 123 |

## Evidence

- Each model has one primary declaration in `anchors.json`. Different invariants can cite the same function. The runner imports the official coverage extractor, selects exact bodies and reconstructs the manifest. It also checks the SHA-256 digests in `sources.json` for all files read, including supporting callees in basic, parse and utils.
- `engine.py` parses selected guard expressions, parameters, assignments and tables. Each model supplies its domain, path conditions and specification. A fixed query asks whether the implementation differs from the specification. A second query asks the same question under a changed guard, update, arithmetic expression, dispatch or control-flow edge. The constraints must be UNSAT and SAT respectively. The solver uses push/pop and a 5000 ms timeout per check. Unknown, mismatch and duplicate IDs fail the run.
- The suite anchors are checked by the repository-wide `scripts/check_source_anchors.py` and resolved to declarations by `engines/symbol_coverage_engine/symbol_coverage.py`.
- `FINDINGS.md` explains the separate source discrepancies. The production SAT probes in `driver.py` and `findings.py` must reproduce `counterexamples.json`. They do not contribute to the proof or mutant totals.
- Normal runs compare the evidence files without rewriting them. The optional `--generate` mode rebuilds all three JSON files in the suite after the solver checks. Review source changes before updating the pinned evidence.

## Scope and assumptions

These are source-derived verification conditions for selected behaviors. Their scope is narrower than verification of the entire compiler. In particular, the extractor is a slicer for the pinned Cangjie code. It does not implement the complete language.

- `cli.py` models flag actions and normalization, grammar predicates, target serialization, optimizer selection and diagnostic routing. Enumerated spellings use interned 16-bit tags. Unknown spellings follow the modeled default branch. Validation inside a conditional block assumes the enclosing branch has been reached. Action-level cases can exercise internal states excluded by the public option table.
- `driver.py` models tool lookup over directory classes, stable order on UInt64 indices, selected append events, CRT slash-run encoding, scheduling and cleanup. Link ordering projects away unrelated arguments. Response encoding assumes representable lengths and an already normalized tool basename. Scheduler properties use transition invariants, a two-child poll and repeated future observations. They assume well-formed task IDs and normal return of modeled waits. No scheduler fairness or filesystem reliability is assumed or proved.
- `pipeline.py` follows all 15 stage slots, the sentinel, and the two-call plugin branch with symbolic stage results. Lexing is lazy within parsing. CHIR optimization runs inside the lowering pipeline. Ordinary frontend execution requests the CHIR cutoff and separately decides whether to call codegen. CJO checks cover stage reachability, ordering and publication gates. They do not compare serialized AST bytes from two compiler runs.
- External operations such as a file read, a callback, a successful process launch or completion of a compiler pass may be symbolic rather than executed. Arithmetic uses explicit bit widths for machine-level cases and mathematical integers for counts and range checks. Cache replay means the no-change backend path or the incremental argument to package codegen. An independent content-addressed object cache may still exist.
