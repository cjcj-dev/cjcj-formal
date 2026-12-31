# Wave 37 compiler verification

The suite covers 307 model pairs on 260 distinct production declarations in 46 files. It requires Python 3 with Z3 and the local cjcj-formal scripts. Set `CJCJ_ROOT` to the pinned compiler checkout or use sibling discovery. The suite never writes into a checkout.

## Replay

```sh
cd llvm_smt/deep_cjcj_plugin_inc_w37
log=$(mktemp)
python3 run.py > "$log"
python3 validate.py "$log"
rm "$log"
python3 findings.py
```

The runner checks `sources.sha256`, extracts declarations and their bodies through the pinned symbol engine, and compares all emitted anchors to `anchors.json`. Five isolated workers reuse their own Z3 solver with push/pop and a 5000 ms timeout on each check. An unknown result triggers one retry at 15000 ms. A second unknown, source drift, surviving mutants and duplicate models fail replay.

The anchor script discovers manifests relative to itself. `validate.py` runs a byte-identical copy inside a temporary discovery tree, with sibling discovery off and all repositories required. It then calls the original symbol engine's `entries`, `references`, `extract_symbols` and `resolve`. Supplying the transcript also checks the original `build_evidence.paired` parser in the `llvm_smt/` namespace.

## Scope

| Package | Proof pairs | Examples |
| --- | ---: | --- |
| conditional_compilation | 34 | Boolean laws, target snapshots, version comparisons, evaluation cache |
| incremental_compilation | 77 | Revision cutoff, dependency propagation, hash inputs, AST differences, eviction and fallback |
| plugin | 29 | SDK registration, hook selection, frame encoding, diagnostic serialization |
| frontend | 70 | Host priority ties, AST and CHIR edits, stage ordering, first-error gates |
| frontend_tool | 36 | Strategy selection, artifact validation, rollback and publication |
| macro | 54 | Overload dispatch, readiness, batching, worker correlation and cache generation |
| modules | 3 | Package manager called by the frontend |
| basic | 4 | Diagnostic emission and error budget used by the frontend |

No distinct Compose subsystem was found in the requested packages. Composition is checked through actual ordered plugin registration, diagnostic accumulation, incremental vetoes, and AST and CHIR hook execution. The output budget suppresses further printing. Phase failures and diagnostic-count tests separately stop work.

## Reading the models

`engine.py` translates selected expressions, branches and dispatch tables. Each model asks for a counterexample to an independent contract, then changes a source fragment in memory and repeats the query. Only UNSAT followed by SAT passes. In the schema, `fixed` denotes the pinned original slice. It implies no change to production code.

The checks are local or bounded. Fields, option presence, opaque call results and callback outcomes are symbolic inputs. Equality-only values use abstract identities. Numeric guards use bit vectors, signed or unsigned as appropriate. Aggregate models unroll small sequences, including three dependencies, three hooks, the full 15-stage pipeline, and all 64 directed graphs without self-edges on three packages. The graph model checks dependency order between components and equal rank within a component. It permits any valid order between unrelated packages. Fingerprint combination uses an arbitrary deterministic function. No hash uniqueness assumption, compiler execution, arbitrary-size graph proof or scheduling guarantee is implied.

`FINDINGS.md` records 17 separate SAT witnesses from `findings.py`, including malformed-input and API-boundary cases. None count toward the proof or mutation totals.
