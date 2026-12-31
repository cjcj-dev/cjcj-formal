# Wave 36 semantic verification

Set `CJCJ_ROOT` to the pinned checkout and run from this directory with Python 3 and Z3. The coverage engine is loaded from `FORMAL_ROOT`, which defaults to this repository. Z3 retries an unknown result once with a 15,000 ms timeout. A second unknown fails the run.

```sh
python3 run.py
python3 audit.py
python3 counterexamples.py
```

## Evidence

The 360 models cover 345 sema and 15 macro anchors across 25 production files. They resolve to 277 distinct declarations. Separate properties can share a declaration. Every model has a unique source mutation. The runner checks bad states with a 5000 ms Z3 timeout, isolates queries with push/pop, rejects persistent unknown results, and reevaluates each SAT witness. The official paired transcript contains only proofs and negative controls. The six production counterexamples are reported separately in [FINDINGS.md](FINDINGS.md).

`audit.py` times a fresh process with a 155-second deadline, checks every pair with `build_evidence.paired`, runs the official `check_source_anchors.py` entry point with all repositories required for this manifest, and invokes `symbol_coverage.py` through its extraction, resolution and scoring APIs. A temporary LLVM/SMT tree isolates this manifest because the checker has no manifest path flag. The script sets the discovery root in memory and deletes temporary replay data after checking. The L2 score is local to this audit. No repository reports or evidence files are updated.

## What the proofs cover

* `semantic.py` defines 109 semantic and arithmetic properties. The models combine extracted tests, selected state transitions and explicitly modeled helper results. Canonical ground types form a flat lattice with six ordinary atoms. Tuple products have three fields. Function conversion uses fixed boxing context, contravariant inputs and covariant results. Override admission separately requires exact input signatures. Option walks cover up to four payload edges.
* The direct-bound DFS is compared with independent transitive closure over all directed four-node graphs, including self-edges. Generic substitution covers four variable slots and four terminal types. Idempotence uses forward acyclic mappings. A separate cycle model checks the first repeated key.
* Specificity uses a non-constructor receiver and two argument modes. The order includes incomparable NOT and FULL below HALF. Pairwise elimination is checked over three signatures before interface and ordinary-mode tie breaks. The 64-bit default-argument test covers the diagnostic arity gate. It alone cannot establish correct binding of named arguments.
* Match models use three arms, three enum constructors and an open-world witness. The compiler compares integer and Rune literals as singletons and keeps an uncovered residual. The suite partitions signed and unsigned 64-bit domains and canonical 21-bit Unicode scalars around those singletons. The interval split is a verification technique. The target has no general interval-pattern splitter in `PatternUsefulness.cj`.
* Flow facts are symbolic per declaration. The models cover live and dead predecessors, snapshot prefixes, conditional writes, finally deltas, assignment restrictions and optional-chain presence. Visibility covers package relations, nominal owners, test access, inheritance and extension import gates.
* `contracts.py` defines 251 additional local guard contracts. Each manually specified set of sufficient conditions yields a decision table and an ordered decision diagram. The production side parses the actual Boolean expression, including short-circuit evaluation. Z3 checks both the outcome and the set of operands read. A mutant must change the outcome to count. Calls and casts are abstract observations, so a local counterexample may be unreachable from a full program.

`engine.py` uses exact declarations and source lines. It checks the manifest and pins all consumed function bodies in `bodies.json`, including supporting functions. After intentional source changes, review the input bindings, line numbers and assumptions before using `run.py --refresh` to regenerate local metadata. These are source-slice proofs with bounded semantic models. They do not prove correctness of the entire compiler.
