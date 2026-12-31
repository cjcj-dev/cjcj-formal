# Wave 36 Wasm and textual LLVM verification

Set `CJCJ_ROOT` to the pinned checkout and run from this directory with Python 3 and Z3. The coverage engine is loaded from `FORMAL_ROOT`, which defaults to this repository. Z3 retries an unknown result once with a 15,000 ms timeout. A second unknown fails the run.

```sh
python3 run.py
python3 verify_anchors.py
python3 counterexamples.py
```

`run.py` checks 255 model IDs across 119 declarations. Four worker processes run the proof groups independently and return their results in manifest order. `core.py` uses the coverage engine's source spans, parses expressions and validates surrounding code. Each solver has a 5000 ms timeout and uses separate push/pop scopes for the original and mutated queries. A persistent unknown result, unexpected SAT/UNSAT result or manifest mismatch fails the run. The label `fixed` denotes the production model under its stated assumptions. No source patch is applied.

`verify_anchors.py` calls the installed `check_source_anchors.py` main function with its search directory set to this suite, then uses `symbol_coverage.py` to resolve each qualified name and line against the extracted declarations. It additionally checks that every pattern occurs literally on the cited line. This keeps verification outside the formal repository.

## Scope of the proofs

- **Wasm binary** covers all u32, i32 and i64 bit patterns. A separate decoder specifies minimal LEB words with proper extension and continuation bits. Nonminimal encodings are outside the right-inverse domain. Floating checks preserve all raw IEEE encodings, including NaN payloads. They assume the input bits supplied by `toBits`. Instruction schemas compare typed append events and use the primitive codec results.
- **Structure** ranks sections by IDs `1 2 3 4 5 6 7 8 9 12 10 11`. Start and DataCount are absent. The proof checks the subsequence actually produced under symbolic collection sizes. Index proofs assume representable counts, imports before definitions, consistent caches and matching parameter arity. Dispatch proofs use positive block counts through Int32.Max. Helper proofs inspect all local operands and structured control events in straight-line emitter bodies. They do not establish general Wasm operand-stack typing or validate arbitrary user-built streams.
- **Text** checks each escape token over all byte values. The prefix and delimiter lemmas support concatenation by induction. There is also an explicit wire-image collision query for names of zero through two bytes. Type and declaration checks use symbolic child text and canonical decimal rendering as inputs. Pairwise order checks concern co-emitted fields on the indicated path. The model does not run an LLVM parser.
- **Layout** uses valid nonnegative sizes and representable intermediates where required. AlignTo is checked at powers of two from 2 to 128 bytes. Integer alignment selection checks a two-candidate reduction. Header formatting assumes validated text. See `FINDINGS.md` for failures beyond the guarded domains.

`counterexamples.py` runs separate SAT queries for unmodified source boundaries. The counterexamples cover individual source operations and short state transitions, with no claim of whole-compiler reachability.
