# CHIR algebra verification · Wave 36

The suite contains **408 model pairs** anchored to 42 distinct production declarations in nine files. Every fixed check asks Z3 for a violation. Its negative control changes a guard, operation, branch, bound or return and must admit a witness. The [source findings](FINDINGS.md) have a separate replay so they do not count as killed mutants.

## Replay

Run from the suite directory with Python 3 and the Z3 Python bindings installed.

```sh
python3 run.py
python3 verify_anchors.py
python3 counterexamples.py
```

Set `CJCJ_ROOT` to the pinned checkout and run from this directory with Python 3 and Z3. The coverage engine is loaded from `FORMAL_ROOT`, which defaults to this repository. Z3 retries an unknown result once with a 15,000 ms timeout. A second unknown fails the run.

`core.py` uses the formal engine's `extract_symbols` and `resolve` to locate declarations and body spans. It strips comments and translates selected expressions into Z3, with source pattern checks for the surrounding branches. The models manually encode the relevant control flow, library primitives and domain semantics. The proofs cover these selected rules. End-to-end compilation is outside their scope.

`verify_anchors.py` runs an unchanged copy of `check_source_anchors.py` in a temporary tree containing only this manifest because the checker discovers manifests relative to its own location. It also calls the installed `symbol_coverage.py` directly on each entry, requiring one exact qualified declaration, the declared line, a body and a literal pattern on that line.

## Coverage and bounds

| Module | Pairs | Scope |
| --- | ---: | --- |
| algebra.py | 299 | Typed identities, Boolean folds, comparisons, shifts, overflow, saturation and modular primitives |
| ranges.py | 48 | Rank encodings, interval lattice laws, bit masks, widening, comparisons and feasible branch refinement |
| graphs.py | 26 | Dominance, reverse dominance, initializer bypass, reachability, block sweep and branch selection |
| types_dce.py | 35 | Exact-type joins, cast forwarding, dispatch eligibility, concrete arguments and dead definitions |

- Integer rules range over symbolic 8-, 16-, 32- and 64-bit signed and unsigned operands. Canonical input cells, well-typed SSA and the selected strategy are preconditions. Division and remainder check identities, zero guards, division by two, and signed minimum cases. The multiplication loop check specializes the multiplier to three. Other multiplication checks cover zero and one.
- Interval laws use inclusive UInt64 ranks. The lattice assertions concern the endpoints before widening. The equality meet uses max/min and the raw mask intersection. Masked containment and widening use signed and unsigned eight-bit domains with UInt64 storage. Full masked associativity fails as recorded in the findings.
- CFG edges are symbolic on four blocks. Dominator checks assume one reachable group in traversal order with an earlier predecessor for each nonroot rank. Parent intersections use ancestor sets for four sweeps. A separate six-rank tree check covers the parent-climbing meet. Floyd–Warshall reachability after deleting each vertex supplies the independent path specification. Post-dominance uses the same source equations on reversed edges with original block 3 as the designated exit. CHIR has no separate post-dominator tree in the scanned sources. The initializer traversal separately accounts for cycles that avoid a call.
- Sweep checks assume a single group, no excluded expression, and permission to erase. Dead-value checks assume valid SSA, the source's pure-operation classification and truthful annotations. Type facts cover the complete UInt32 ID space with disjoint Bottom and Top. Dispatch checks examine local guards and agreement between two candidates. Subtype and ownership queries are symbolic inputs.
