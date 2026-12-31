# Wave 37 CHIR types and specialization

Set `CJCJ_ROOT` to the pinned checkout and run from this directory with Python 3 and Z3. The coverage engine is loaded from `FORMAL_ROOT`, which defaults to this repository. Z3 retries an unknown result once with a 15,000 ms timeout. A second unknown fails the run.

```sh
python3 run.py
python3 audit.py
python3 counterexamples.py
```

`run.py` prints paired results. `audit.py` checks the manifest and declarations. [FINDINGS.md](FINDINGS.md) describes the separate source witnesses.

## Verification boundary

The checkout implements CHIR types in the root of `packages/chir/src`. Translation and monomorphization are in `translate`, with dispatch and table construction in `opt`. There is no separate ExtendTable implementation in the paths modeled here. The suite follows extension indexing, receiver bindings and VTable merging. Physical niche selection and LLVM reference propagation live in codegen.

| Primary anchor | Models |
| --- | ---: |
| CHIR | 193 |
| Sema | 114 |
| Codegen layout consumers | 32 |
| Total | 339 |

The manifest identifies 122 distinct declarations in 22 files. A declaration can support multiple laws. The solver checks 339 distinct formula pairs. `sources.json` also pins helper bodies. The loader imports the official symbol extractor, uses exact declaration spans and verifies body digests on replay. It decodes selected comparisons, conditions, constructor calls, field lists, flags, thresholds and index shifts. Loops and other control flow use hand-written symbolic translations with source checks. The proof scope is limited to those translations and their stated preconditions.

Each fixed query asks whether the precondition can hold and the law fail. Each mutant query requires the same input to satisfy the original law and violate the mutated one. A persistent unknown answer, drift or unexpected result fails the run. The solver uses isolated push/pop scopes with a 5000 ms timeout per check.

- **Keys** model descriptor products, guard sequences, collision chains, ordered argument slices and three-element multisets. Hash mixing is opaque for congruence. No collision freedom is assumed.
- **Substitution** uses two child classes for the structural induction step, three-binder chains, direct and renamed bindings, and a three-bit set of free variable occurrences for composition. The subtype variance model uses subset inclusion. Other callee predicates are symbolic inputs. Closure requires complete, concrete bindings for the free variables under consideration.
- **Cycles** compare Tarjan output with independent nonempty-path closure on all 512 directed graphs of three vertices, including self loops. The tests include acyclic singletons and reachability after removing a boxed vertex.
- **Layouts** cover bounded payloads, valid signature lengths, storage classes, unboxing, zero sizes, reference propagation and niche gates. The non-null prefix check focuses on a single resolved field. Backend facts such as offsets and address spaces are symbolic inputs.
- **Dispatch** checks table and method-index operations at symbolic indices, two-candidate first-match behavior, specialization gates and clone signature closure. It assumes valid input tables and verified call payloads. A passing local check does not imply that all earlier stages enforce its preconditions.

The stock source checker scans fixed directories under its own root. `audit.py` redirects only discovery to this external suite in memory and invokes the installed checker with an explicit checkout, no sibling discovery and all repositories required. It then runs the installed `references` and `resolve` for every entry, checking the exact line and verbatim pattern. The optional `--record` flag regenerates local manifests after reviewed source changes. Normal runs are read-only.
