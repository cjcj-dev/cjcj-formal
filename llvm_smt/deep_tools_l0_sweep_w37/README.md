# Wave 37 tools verification

Set `TOOLS_ROOT` to the pinned checkout and run from this directory with Python 3 and Z3. The coverage engine is loaded from `FORMAL_ROOT`, which defaults to this repository. Z3 retries an unknown result once with a 15,000 ms timeout. A second unknown fails the run.

```sh
python3 run.py
python3 audit.py
```

## Coverage and interoperability

`inventory.py` runs the official engine's `analyze()` with just its tools repository entry, the default formal manifests and the engine's existing evidence. `remaining.json` records every residual bodied declaration, including file, signature, qualified name, start, end, level and decision counts. The baseline has 3,246 bodies, with 3,132 L2, 112 L0 and 2 L1. The sweep checks all 114 residual bodies. The two L1 entries are the non-debug assertion overloads at lines 54 and 58 of `packages/cjpm/src/util/errors.cj`.

`anchors.json` contains all 114 sweep targets and 151 additional invariants. The checker resolves the 17 primary constructors whose files have no standalone `init` using the exact qualified name and declaration line. `audit.py` checks the frozen targets against the live declarations, replays the suite and scores the paired results in a temporary directory.

## Proof scope

`vc.py` locates each declaration with the engine's extractor and resolver, matches its body delimiters, and lowers selected source expressions through a restricted AST. Calls, tags and state variables are explicitly bound by each model. Source fragments, ordered operations, anchors and digests guard against drift. `sweep.py` parses constructor parameters and direct writes, checks arbitrary field projections on the supplied-argument path, and checks selected default state, exception forwarding and Unit exits. Empty bodies have narrow return or initialization contracts. The engine span for `FeatureMapping.init` in `config/cjmp.cj` starts at the preceding static initializer on line 93. The parser uses the final parameter list in that span.

Each model checks satisfiable assumptions, then asserts the transition and the negated postcondition against a fresh observable. Z3 must return UNSAT for the production model and SAT under the same contract for a changed guard, update, return or state transition. The incremental solver uses push/pop with an explicit 5,000 ms timeout. Unknown, drift, unexpected SAT, missed mutations and infeasible preconditions fail replay.

| Hand-written models | Count | Selected scope |
|---|---:|---|
| HLE | 27 | Header order, alias and generic dispatch, scanner entry, rune windows, surrogate reconstruction |
| CJPM | 55 | TOML state, target and profile merges, workspace membership, numeric version triples, graph processing |
| CJFmt | 21 | Token intervals, comment placement, wrap costs, suffix accounting and fallback |
| CJLint | 19 | AST traversal, side effects, comparisons, mutex tracking and nesting |
| LSP | 29 | URI encoding, position conversion, changes, rename, completion and framing |

The 151 deep invariants cover 97 distinct declarations and are counted separately from the sweep. The analysis models selected paths and loop steps. Numeric sizes use mathematical integers with domain assumptions, including explicit Int64 bounds where overflow is in scope. Opaque values use bit vectors, Boolean predicates or uninterpreted functions. Version arithmetic uses the nonnegative signed Int64 triple domain and radix 2^63. The graph equivalence checks all 512 directed graphs on three vertices assuming complete dependency data. It excludes subsequent package policy checks. TOML float models cover lexical checks and dispatch to conversion. No IEEE rounding or runtime library internals are proved.

`FINDINGS.md` distinguishes direct paths from conditional cases and lists the source witnesses in `counterexamples.json`. These checks are independent of the mutants.
