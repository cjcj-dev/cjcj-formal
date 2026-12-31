# Wave 36 developer tools verification

Use Python 3.10+ with z3-solver. Tested with Z3 5.5.0.

```sh
python3 run.py
python3 audit.py
```

Set `TOOLS_ROOT` to the pinned checkout and run from this directory with Python 3 and Z3. The coverage engine is loaded from `FORMAL_ROOT`, which defaults to this repository. Z3 retries an unknown result once with a 15,000 ms timeout. A second unknown fails the run.

## Inventory

| Package | Paired models | Verified slices |
|---|---:|---|
| cjpm | 112 | Numeric versions, ranges, candidate intersection, pins, bans, dependency graphs, workspace membership, lock ordering and cache keys |
| cjfmt | 38 | AST and token guards, normalized comments, directive lines, region, indentation and layout |
| cjlint | 23 | Single-line and region suppression, nested directives, configured filters, ordered exclusions and glob boundaries |
| lsp | 53 | UTF coordinates, immutable span edits, declaration binding, plaintext hover and diagnostic mirrors |
| Total | 226 | 70 distinct anchored declarations in 17 production files |

The existing coverage summary listed 200 L0 and 7 L1 symbols in cjcj-tools. File digests matched the target. Only `Rebuilder.init` among these had a body containing decisions. This suite includes it. Most requested algorithms already had prior evidence. Multiple properties can share a declaration.

There is no cjdoc production package in this checkout. `cjdoc_spec.py` checks six prospective contracts for unique package-qualified links and escaping printable ASCII in Markdown link labels. The main replay includes them silently and excludes them from production totals, anchors and receipts. Run that module directly for a separate summary. Production symbol binding is checked in LSP.

## How replay works

1. `vcgen.py` reads source and resolves qualified function spans with the coverage engine. It checks ordered operations and captures constants, operators, indices, field order and control-flow fragments. The expression lowerer replaces named calls and reads with symbolic inputs and translates supported Boolean, comparison and arithmetic AST nodes to Z3. Unsupported forms fail closed.
2. `versions.py`, `build.py`, `formatting.py`, `controls.py` and `protocol.py` specify contracts, abstractions, bounded loops and mutations by hand. Complex branches use explicit transition models tied to checked source fragments. The suite verifies slices of production behavior without executing the whole Cangjie program.
3. Each query asks whether the precondition permits a postcondition violation. The production query must be UNSAT. The mutated operation under the same precondition and postcondition must give SAT, establishing feasibility. Solver scopes use push/pop with a 5000 ms timeout. Unknown results fail replay.
4. `anchors.json` and `slices.json` pin declarations and body digests. Source drift stops a normal run. After reviewing and updating a model for an intentional change, `run.py --generate` refreshes these two files.
5. `run.py --witnesses` prints the SAT assignments for [FINDINGS.md](FINDINGS.md) on stderr and ordinary evidence on stdout.
6. `audit.py` stages a temporary `llvm_smt/` tree with an unchanged copy of the anchor checker, whose scan root is relative to its script. It runs with `--require-all`, pairs the transcript via `build_evidence.paired`, and checks the anchored files through `symbol_coverage.resolve` and `score`. It also verifies that changing a guard in a temporary source copy breaks replay. Receipts stay temporary.

## Proof boundaries

- SemVer here means three nonnegative Int64 components. Comparison uses three unsigned 63-bit fields. Rank and range calculations use bounded components and mathematical integers. Resolution prefers a usable lock, enforces v1 pins, then selects the highest eligible version. The three-candidate model includes a witness against minimal selection. Prerelease metadata and global solver convergence are outside this slice.
- DAG insertion requires existing predecessors. Tests cover rank extension and four-node closure with up to two removed nodes. Workspace checks use eight-bit membership masks and representative canonical path components. Filesystem canonicalization is assumed.
- Small symbolic sorting networks model ordered keys. Lock checks cover field associations, ordering and selector bytes. Cache checks track pre-hash material, distinct task identifiers, bounded framing examples and validation results. Hash injectivity, complete build provenance and arbitrary TOML byte equality remain outside scope.
- Formatter and linter proofs abstract parser, lexer and rule lookup results. They concern individual indices or transitions, two nested directives and up to three path rules. Layout arithmetic assumes representable Int64 intermediates.
- Coordinate tests assume correct UTF-8 decoding, check a four-scalar symbolic line and line-ending transitions, and exclude byte interiors, surrogate interiors and the middle of CRLF from the inverse domain. Splices use arbitrary indexed byte arrays with valid endpoints. Publication checks include a two-change batch. Deduplication addresses the plugin and frontend mirror pair.
