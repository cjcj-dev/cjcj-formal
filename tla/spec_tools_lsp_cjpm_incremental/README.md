# LSP and cjpm verification

Run `./run_spec_tools_lsp_cjpm_incremental.py` with Python 3.10+ and
`z3-solver` 4.13.3 or newer. The runner uses the JRE and `tla2tools.jar`
in `/tmp/npt_tlc_dl`. Each TLC process has a private temporary directory
inside this suite. Run `python3 bfs.py` or
`./check_spec_tools_lsp_cjpm_smt.py` for individual checks.

`--tools DIR` takes priority over `TOOLS_ROOT`. The default is
`/root/cj_build/wt_010_tools`. The supplied checkout was at `985f9bad`,
the parent of `6ec7cd57`. The runner reads all ten anchored files from the
requested commit via `git show` when the default HEAD differs. A complete
alternate source tree is read from disk. An alternate Git checkout missing
the map implementation must have the pinned commit available locally.
The first output line identifies the source. No checkout or build is required.

## Scope

TLC checks a disjoint union of five models. Python BFS independently generates
transitions and checks the state count, invariants, deadlocks and non-stuttering
cycles. TLC checks snapshot ordering and recurring quiescence under weak
fairness for internal steps. No edits or shutdown are required for progress.

| Model | Soundness | Completeness and bounds |
| --- | --- | --- |
| LSP | Only current tickets commit and send. Close clears diagnostics, and retirement preserves shared ownership. | One open overlay, up to five submissions including close and reopen. A quiet live worker finishes the latest submission and releases obsolete units. Cancellation is cooperative after a macro returns. |
| Cache | Differences in named inputs, artifact roles, availability or eligibility block reuse. | All 4,096 difference masks, followed on misses by a successful, failed or missing-output build and a second lookup. Clean eligible entries hit. |
| Workers | Five tasks with three roots and two joins. At most two non-monitor jobs run, with completed prerequisites. | Every newly eligible task enters the frontier, and the graph drains. Ready ordering is unrestricted. SMT also checks the default limit of eight. |
| Plugin | Stage and rename a sidecar. Replacement may race the write. The live digest wins over absent, malformed or stale metadata. | Matching metadata supplies the ID. Other manifest fields are anchored to the writer. |
| Map | Positive-length mutual reachability determines cyclic components. Coupling counts distinct cross-package neighbors. | All 512 three-node graphs in TLC. Python compares iterative Tarjan with BFS on 65,536 four-node graphs and checks symbol ranking ties. SMT compares peeling with closure on four nodes. |

The standalone SMT script uses 15,000 ms per query. It reasons over unbounded
integer generations and opaque fingerprints. The cache contract preserves
task identity and output role. Separate queries characterize the ambiguity of
sorted pairs. These checks assume stable input reads and abstract away hash
collisions, integer overflow, compiler internals and filesystem failures
outside the modeled outcomes.

## Interpreting results

A proof failure, unknown result, anchor drift, surviving mutation or TLC error
fails the runner. Eight TLC controls require a trace violating the expected
invariant. Python also exercises fifteen mutations. Positive TLC exploration
uses the full initial state sets. Cache and graph mutants use small witness sets.

Source findings are non-blocking. The runner checks declarations and source
patterns and evaluates small projections of the pinned logic. This is a
bounded contract check with source correspondence. It does not compile or
execute the Cangjie sources.

* `build_parallel.cj:967` sorts the primary and CJO hashes together. Exchanging
  their bytes preserves the hash input at unchanged artifact paths.
* `build_parallel.cj:2444` drops task identities from a dependency fingerprint.
  Swapping two distinct values preserves the key. The witness concerns the key
  itself. A separate dirty-task check can still force execution.
* `map.cj:872` strips an organization qualifier during fallback. If
  `vendor::a` is external and unrelated to local `a`, this can introduce a
  false local edge and hence a false cycle before Tarjan runs.
