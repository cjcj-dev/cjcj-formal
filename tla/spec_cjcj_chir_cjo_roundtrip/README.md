# CJO, CHIR and incremental cache verification

Reviewed against cjcj `1f4868f626de75f5fd4a7fce0c2055cd6af5b94e`. This revision implements CJO in `packages/modules/src` and `packages/flatbuffers/src`. It has no `packages/cjo/src` directory.

## Run

```sh
cd /tmp/wave21_formal/spec_cjcj_chir_cjo_roundtrip
python3 run_spec_cjcj_chir_cjo_roundtrip.py
python3 run_spec_cjcj_chir_cjo_roundtrip.py --cjcj /root/cj_build/wt_010_cjcj
CJCJ_ROOT=/root/cj_build/wt_010_cjcj python3 run_spec_cjcj_chir_cjo_roundtrip.py
```

The CLI flag takes precedence over the environment variable. The default root is the path above. The runner uses Python 3.10+, z3-solver 4.13.3+ and the JRE and TLC jar under `/tmp/npt_tlc_dl`. It reads the checkout, checks the source anchors and runs TLC in temporary directories inside this suite. It removes those directories on completion. Run `python3 bfs_roundtrip.py` and `python3 check_spec_chir_cjo_roundtrip_smt.py` for the independent Python checks.

A passing run requires clean baseline exploration, matching TLC and BFS generated counts, distinct counts and depth, and the expected invariant violation for each mutation in **both** engines. Each SMT counterexample query must be UNSAT and each feasibility or negative-control query must be SAT. Unknown, timeout, missing tools, failed source checks and surviving mutants fail the run. Source findings are advisory.

## What is proved

For a gate, soundness excludes an accepted invalid input. Completeness excludes a rejected valid input. For reversible rows, Z3 checks both compositions over independent symbolic source and canonical wire inputs, including domain preservation. Equality is semantic after normalizing IDs, absent modes and export policy. The proof covers the following projections.

* **CJO** checks the four identifier bytes, buffer bounds, required version, major 2, unsigned minor through 3 and arbitrary patch. It models two external packages with potentially equal export IDs, ordered generic parameters, a bound, two argument types, return type, inherited types, member and declaration kind. The local-mode model covers receiver, two parameter slots and return, including omitted all-default vectors. Body checks concern exportable, non-instantiated top-level inline and const functions, with availability, typing, inline assembly and import/export gates. Body references stand for interned expressions.
* **CHIR** checks CR01, package fields, the globals-before-functions reservation order, both initializer IDs, directory lengths, one-based references, result-local back-references, two ordered operands, attribute words, overflow strategy and merged interface membership. The SMT opcode gate samples add, branch and both invoke families. The runner reconstructs all 81 canonical opcode mappings from the checkout, checks the two static aliases and compares 23 package and expression writer fields with reader schema offsets. Static dispatch fidelity assumes canonical RTTI operands.
* **Incremental** models one cache-writing driver transaction per path. The old generation is invalidated before artifact replacement. A pending file and a same-directory temporary copy are invisible to readers. Only successful backend completion, nonempty read, write and atomic replacement publish the new generation. Abort and crash are possible at each active step. Progress means a successful successor is enabled and a fault-free path reaches commit. No scheduling fairness or power-loss durability is assumed.
* **Collision and invalidation** distinguish the 64-bit path key, package input hash and relevant imported signature/body hashes. The object cache's separate 128-bit digest is outside the model. The reduced no-change path assumes all represented dependencies matter. Z3 proves the target decision under a pairwise no-alias assumption, and proves unconditional rejection of aliases for a strengthened policy with independent identity checks. The TLA+ baseline uses that stronger policy. SAT cases show the logical gap when an equal digest hides a different input. They do not demonstrate a collision in a concrete hash function.

The TLA+ search covers six package profiles crossed with fifteen transport cases and thirteen independent cache requests. Its paired transport scenario succeeds only when both artifacts pass. The independent BFS uses a compact byte representation and a separate expected-result table. Both searches visit 486 distinct states, generate 733 states including duplicates and reach depth 8. Mutations remove magic or tag checks, erase modes, reject older versions, trust a colliding hash, force a cache miss, publish early or lose the commit.

These are finite and symbolic contract checks with source consistency checks. FlatBuffer structure verification, interned strings, body contents, and unmodeled compiler phases are abstract inputs. The suite does not build the compiler, execute its Cangjie code or establish a refinement proof for every implementation path.

## Findings at the reviewed revision

The runner resolves source lines from the selected tree. The following are source-level observations and modeled failure scenarios.

| Location | Observation |
| --- | --- |
| `packages/modules/src/ASTSerialization.cj:129` | Public header-only `ASTLoader` delegates to a generated verifier without the CJOF check. Replacing just the identifier on an otherwise valid writer buffer leaves its checks unchanged. The normal signature materializer uses the stricter reader. |
| `packages/frontend/src/CompilerInstance.cj:975`, `packages/driver/src/Driver.cj:111` | Writers sharing a final path also share one pending path. With overlapping driver invocations, A can commit B's staged bytes before B finishes. |
| `packages/frontend_tool/src/FrontendTool.cj:138`, `packages/utils/src/FileUtil.cj:1012` | The standalone frontend writes the final cache file through `File.writeTo`, bypassing the driver's temporary-file replacement. Interruption safety depends on that underlying write. |
| `packages/option/src/Option.cj:253` | Sorted source names are concatenated without framing. Two distinct input lists in the runner produce the same path key before hashing. Later invalidation checks can still prevent stale reuse. |
