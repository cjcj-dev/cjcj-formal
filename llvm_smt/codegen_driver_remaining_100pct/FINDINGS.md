# Wave 26 compiler verification

The runner verifies **65 newly anchored implementation files** plus 18 newly anchored test fixtures. It also uses 27 previously anchored implementation dependencies. The 110 files contain 250 pinned symbol locations at cjcj revision `b95b8ae0e8b6bfb694856bd3b7fbf73b275d6863`.

## Reproduce

```sh
export TMPDIR=/root/cj_build/.tmp_work
python3 /tmp/wave25_codex_formal/codegen_driver_remaining_100pct/run.py
```

Python 3 and the `z3` module are required. The default read-only checkout is `/root/cj_build/wt_010_cjcj`. Set `CJCJ_ROOT` to check an identical tree elsewhere. The runner verifies file digests and declaration lines before evaluating any proof. The reference run exited 0 with 61 SMT proofs, five finite state machines and 34 rejected controls.

## Discrepancies

### 1. Greater-than scope filters always reject

`packages/ast/src/Query.cj:213` accepts a comparator. The matcher at `packages/ast/src/Query.cj:219-231` implements EQ, LT and LE, then returns false. The printer at `packages/ast/src/Query.cj:239-240` renders GT and GE. The indexed path at `packages/ast/src/Searcher.cj:732-736` also returns an empty set for both.

For a symbol whose node has scope level 2, a programmatically constructed query with threshold 1 prints `scope_level>1` or `scope_level>=1`. Both predicates should hold under the printed comparison. Neither matcher accepts the symbol. The text parser at `packages/ast/src/Query.cj:549-550` uses the default equality comparator, so this example concerns callers setting the comparator directly. Implement both directions in both paths or restrict the accepted comparators.

### 2. Five recognized type names lose their spelling

`packages/ast/src/TypeKind.cj:166-170` parses `Any`, `Intersection`, `Union`, `Quest` and `Initial`. The name switch ends at `packages/ast/src/TypeKind.cj:128-129` with a fallback of `UnknownType`. Parsing that fallback reaches `TYPE_INVALID` at `packages/ast/src/TypeKind.cj:171`.

For example, starting with `Any` gives `TYPE_ANY`, then `UnknownType`, then `TYPE_INVALID`. The runner computes the five exceptions from the two switches. This affects the name conversion API. The numeric CJO mapping separately documents its handling of internal kinds at `packages/modules/src/CjoWireMapping.cj:92-94`. The suite found no mismatch in the 29 supported numeric type mappings.

### 3. Compiler-added dependency rows retain map traversal order

`packages/incremental_compilation/src/DependencySerialization.cj:70-75` sorts the dependencies of each declaration but appends the rows in outer map order. The adjacent relation writer sorts its outer keys at `packages/incremental_compilation/src/DependencySerialization.cj:82-86`. The serialization path puts both results into vectors at `packages/incremental_compilation/src/CompilationCacheSerialization.cj:99-103`.

With entries `a → {y,x}` and `b → {z}`, the two possible traversals give row sequences `[(a,[x,y]),(b,[z])]` and `[(b,[z]),(a,[x,y])]`. The runner enumerates both orders. This establishes sensitivity to iteration order if the supplying map traverses equivalent entries differently. It does not establish that a particular compiler run changes order, misses a cache hit, or computes a wrong result. Sorting the outer declaration names would remove this dependency.

These three observations have explicit checks. A source change requires reviewing the corresponding finding and updating the pinned manifest. The synthetic negative controls are counted separately.

## Coverage and evidence

The inventory used `check_source_anchors.extract_entries` and a conservative scan for literal package source paths in the 158 manifests under `/root/cj_build/cjcj-formal` and 10 under `/tmp/wave24_codex_formal`. Other available Wave 25 manifests were also excluded from new coverage. The runner uses the recorded baseline classification so it can run independently after integration.

| Package | New implementation | New fixtures | Prior dependencies |
|---|---:|---:|---:|
| codegen | 7 | 2 | 7 |
| driver | 9 | 5 | 5 |
| incremental_compilation | 5 | 5 | 5 |
| ast | 23 | 2 | 2 |
| parse | 6 | 1 | 1 |
| modules | 7 | 3 | 7 |
| frontend | 8 | 0 | 0 |
| Total | 65 | 18 | 27 |

Each entry's `model` names the function in `run.py`. The runner checks that each entry is consulted by its assigned model. The repository anchor checker independently accepted all 110 entries.

| Area | Properties and limits |
|---|---|
| Lowering and closures | Constant and unary dispatch, unordered float inequality, ASCII digit recognition over Unicode scalars, integer wrapping, 16 math intrinsic names and call shapes, array arity, generic zero initialization, closure spawn and wrapper identity, payload preservation and generic slot rotation. Wrapper traversal assumes finite acyclic chains. Payload proofs abstract allocation and typed stores as heap operations. |
| Driver | Toolchain branch priority, Linux interpreter paths, CPU lists, Darwin host plugin selection and archive sequencing, CRT escaping, response threshold and argument indexing, WebAssembly export kinds and ULEB32. This models argument construction and dispatch without invoking a linker. |
| Incremental computation | Stable inputs within each revision, fixed query functions and no revision overflow. Lazy cutoff is checked against eager evaluation of a parity query and its dependent. Six-file hit masks and all miss completion orders preserve merge order. The tuple checks compare structural events. The hash checks cover deterministic combination of equal component streams and plugin field framing. No universal uniqueness assumption is made for fingerprints. |
| Serialization | 13 CAST writer/reader pairs and 65 field slots, identifier and version gates, CJO reservation before recursion, one-based IDs, position layout, annotation masks, sorted bit traversal, 116 bidirectional mapping entries and 117 AST cast pairs. Position packing uses the test helper. The target-mask proof covers the ten declared targets and the all-targets sentinel. |
| Supporting AST and frontend | Symbol IDs, type slots, semantic bucket clearing, body ownership and publication, scope spelling, import identity, parser annotation gates, plugin buffer lifetime and diagnostic coordinates. |

The runner first requires satisfiable proof assumptions. Each invariant must have an unsatisfiable negation. Each deliberately broken variant must instead yield a concrete counterexample under the same assumptions. A solver timeout, unknown result, surviving mutation, failed source check or violated state invariant fails the run. The finite state searches exhaust the reachable states of their abstractions.

| Machine | Reachable states | Transitions |
|---|---:|---:|
| Darwin LTO archive | 7 | 6 |
| Lazy revision chain | 20 | 100 |
| CJO reservation and publication for three declarations | 226 | 954 |
| Body delta publication | 5 | 5 |
| Plugin input and result ownership | 5 | 21 |

The models combine source-extracted tables, operation-order checks, fixture data, hand-translated SMT formulas and bounded enumeration. The suite does not compile Cangjie, run the original test binaries or establish end-to-end compiler correctness. The directory name carries no claim of complete coverage.
