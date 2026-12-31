# Wave 25 · CHIR verification

At compiler revision `b95b8ae0e8b6bfb694856bd3b7fbf73b275d6863`, the runner passed **62 Z3 obligations** and rejected **33 invalid cases** in nine groups. The two iterator witnesses and the text-list collision below are expected counterexamples. The runner requires their detection to pass. A pass does not certify the compiler as defect-free.

## Reproduce

Use Python 3.10+ with `z3-solver` (tested with Z3 5.5.0). The default read-only source root is `/root/cj_build/wt_010_cjcj`. Set `CJCJ` to point at another checkout.

```sh
export TMPDIR=/root/cj_build/.tmp_work
python3 /tmp/wave25_codex_formal/chir_remaining_100pct/run.py
```

The observed exit code was **0**. Each SMT obligation requires SAT for the premises and UNSAT for the premises with the negated conclusion. Unknown, timeout, missing source symbols, failed assertions or acceptance of an invalid case fail the run. Each rejection includes a positive control. The checks use explicit exceptions and remain active under Python optimization.

## Discrepancies

### 1. Iterator control flow can enter the body on exhaustion and repeat the same element

The source-derived graph disagrees with ordinary iterator traversal for an effectful body that falls through, with no delayed exit, guard or exception.

* `packages/chir/src/translate/TranslatorLoop.cj:373` orders the groups as body 0, latch 1 and condition 2. Lines 447–456 bind the body pattern. `packages/chir/src/translate/TranslatorLoop.cj:606` evaluates the next selector, line 608 stores its result, and lines 635–639 compute and store availability.
* `packages/chir/src/ArenaFlatForIn.cj:101` passes the order 1, 2, 0. At `packages/chir/src/ArenaFlatForIn.cj:138` the iterator selects the third group (body 0) as the predecessor of the test. Line 139 also selects body 0 as the true destination. Lines 142–148 redirect exits and lines 157–159 emit the branch and entry edge.
* `packages/chir/src/ArenaBodyBuilder.cj:182` calls this flattener. Ordinary exits at `packages/chir/src/ArenaBodyBuilder.cj:336`–337 are distinct from the deferred nonlocal edges at lines 305–316. The existing test at `packages/chir/src/opt/ArenaPhase5B_test.cj:345`–351 explicitly expects the iterator test after the body and the true edge back to the body.

| Input | Expected traversal | Source-derived traversal |
| --- | --- | --- |
| Empty | Fetch none, then exit | Fetch none, enter body, then exit |
| One item | Fetch item, visit once, fetch none, exit | Fetch item, visit, test true, repeat body with no new fetch |

The runner detects the second cycle by revisiting the same program counter, cursor, item and condition. The reference graph runs latch → condition → test, takes true to the body and returns from the body to the latch. Check the iterator-specific test placement against this graph and add execution tests that count both selector and body calls. This is a source-level counterexample. No compiled Cangjie program was executed.

### 2. Test-only list codec loses a single empty element

`packages/chir/src/CHIRSerializationFormat.cj:64`–69 encodes both `[]` and `[""]` as the empty string. `packages/chir/src/Utils.cj:110`–121 joins elements without a length prefix. `packages/chir/src/CHIRSerializationFormat.cj:74`–75 decodes empty input as an empty list. A length or explicit empty-element marker would distinguish the two. The functions have `@When[test]` guards at lines 63 and 72. This finding is confined to that text helper.

### 3. Structural verification leaves SSA ordering to a separate check

`packages/chir/src/ChirArenaVerifier.cj:191`–207 checks operand occurrences, successor domains, target ownership and result backlinks. `packages/chir/src/ChirArenaVerifier.cj:401`–404 and lines 424–431 check definition backlinks and user multiplicities. These checks alone allow a correctly linked local defined in one arm of a diamond and used after the join, or used earlier in its defining block. The suite rejects both using the stronger reachable-block dominance and strict intrablock order rules. `packages/chir/src/opt/ArenaDominators.cj:34`–40 supplies the separate interval predicate. This is a verifier scope gap. It does not establish that the translator emits either invalid body.

## Coverage audit

The baseline came from `/root/cj_build/cjcj-formal/scripts/coverage_report.py` using `collect_anchors()`, repository `cjcj`, and `is_prod_source()` under `packages/chir/src/`. The companion `check_source_anchors.py` functions `extract_entries()` and `symbol_present()` validated 205 declarations and source fragments. The set difference between the filter and the baseline equals this manifest exactly.

| Measure | Files |
| --- | ---: |
| All CHIR .cj files | 206 |
| Excluded by the repository's test filter | 87 |
| Eligible files | 119 |
| Already anchored | 60 |
| Newly anchored | 59 |
| Combined file coverage | 119/119 (100%) |

The count includes three test support files that pass the filename filter (`ArenaTestSupport.cj`, `opt/ArenaTestFixtures.cj`, `translate/ArenaTestFixtures.cj`) and a mixed-use format module. No `*_test.cj` file is claimed. The manifest lists only new files. The runner also checks previously anchored dependencies for drift. Neither repository was changed. The combined percentage measures file anchors, not statement or semantic coverage.

## What each case verifies

The `case` field of each manifest entry names the corresponding Python function. The models are manually written abstractions with source checks. They do not execute the complete Cangjie implementations.

| Case | Main obligations and bounds |
| --- | --- |
| `memory` | Symbolic array loads and stores, reaching-fact induction and joins, 384 transitions with Boolean cell values, write-only views, private field forwarding, and signed/unsigned index ranks at 8, 16, 32 and 64 bits. Assumes accurate escape information and valid memory-effect annotations. |
| `loops` | Range endpoint arithmetic with nonzero stride and Euclidean remainder, all 63,488 signed 5-bit range cases, three flattening permutations, fault-safe header motion, short circuit paths and wrapping integer tail accumulators. Assumes stable object headers and a pure recursive base case. |
| `graphs` | Dominator intervals checked against reachability after vertex removal on every directed three-node graph, all root sets, duplicate use counts, active-stack cycle detection, init pruning and a three-entry work queue. Reference-count elimination conservatively retains unrooted cycles and their descendants. |
| `bindings` | Four-argument live projections, 1,296 evaluation traces with writes and throws, hidden parameters, receiver offsets, detached default helpers, compaction and call payloads. Dead arguments are modeled as unused bindings in grafting/inlining, with effectful evaluations retained. No general public ABI rewrite is assumed. |
| `types` | Worker-local provisional IDs, publication before bound lookup, direct binder substitution, attribute indices and temporary specialization visibility. Name-based fallback for ambiguous generic binders lies outside the proof. |
| `dispatch` | Stable method filtering and override guards, 5,832 lookups and 16,384 three-candidate configurations. The closed-hierarchy proof assumes complete subtype enumeration and requires agreement on both the method and declaring receiver. |
| `wire` | Writer offsets, schema constants, verifier widths and available reader defaults for 39 scalar fields. Structural type decoding checks 1,024 DAGs plus malformed references, cycles, tags and arities. Also checks debug IDs and wire sidecars. This covers a CR01 subset. |
| `text_format` | ASCII escape grammar, 4,681 field vectors, attribute and display conventions, primitive mangling aliases and anonymous name prefixes. |
| `bytecode` | BCHIR 64-bit word splitting, unsigned switch masks, pointer and function identity, disjoint interpreter results, and type memo invalidation across arenas. |
