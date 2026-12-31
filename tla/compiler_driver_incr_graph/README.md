# Compiler driver and incremental graph verification

Run `python3 run_compiler_driver_incr_graph.py` from this directory or invoke
the script by absolute path. The default source root is
`/tmp/wt_cjcj_integrated`. Set `CJCJ_ROOT` to check a different checkout.
The runner reads source declarations and control-flow patterns, including
the ordered frontend stages and both sides of the plugin stage mask.
It never builds the compiler, loads plugins or mutates a compiler cache.

Z3 is required through the CLI, z3py or libz3. Each query has a 15,000 ms
timeout. Each proof requires a satisfiable premise, an unsatisfiable
counterexample and a satisfiable counterexample for a mutation. Unknown
results fail the run. The runner also uses TLC when available via
`TLA2TOOLS_JAR` and Java, the local tool cache, or `tlc`. It isolates TLC
files under this directory and compares each distinct state count with BFS.
Missing TLC is printed as a skip. The whole run has a 29 second budget.

## What the models check

* **IncrDepInvalidation** represents a declaration by separate API and body
  events. A worklist follows affected uses, including body-to-API promotion
  for an inferred type and a cycle of optimization effects. Hash comparisons
  supply changes. Package or option fallback seeds every event. TLA+ checks
  the least closed superset, Python checks a precomputed reachability oracle,
  and Z3 compares frontier propagation with Warshall on all five-event graphs.
  The general Z3 step preserves closure for expanded vertices. Initially
  every seed is pending. Each pop expands a fresh vertex, so on a finite
  graph the queue empties and every path from a seed is covered. Completeness
  assumes the affected-use edges were collected correctly.
* **Cache publication** models the single-writer driver path. Analysis
  rollback requests a full rebuild. Compile failure before invalidation can
  preserve the old digest. After invalidation a failure leaves the digest
  absent. Staging has no public effect and a successful atomic replacement
  publishes the new digest only after required tool and copy work. Pending
  means eligible for publication. File removal is best effort. The model
  assumes atomic replacement and excludes process crashes and concurrent
  writers. The standalone frontend has a separate direct writer.
* **PluginPhaseOrder** covers all command-line permutations of three
  registrations with a priority tie, distinct masks, both CJO save orders,
  hook failures, two concurrent preprocess/compile chains, a link barrier
  and draining after failure. Each registration represents one occurrence.
  The model uses a full, single-package compilation. The order guarantee is
  per stage for fixed CLI input. Independent backend tasks may finish in
  either order.
* Python also checks Tarjan component membership and dependency-first order
  against mutual reachability for every four-package graph without self-edges.
  Revision tests compare lazy evaluation against full recomputation over
  three revisions with immutable inputs, stable query definitions, changing
  read sets and early cutoff. Fingerprints are abstract equality keys.
  Option checks cover obfuscation defaults and partition-count precedence
  with abstract target guards.
* **Apply-to globs** are a standalone specification. This checkout exposes
  plugin stage masks and package names but contains no apply-to matcher.
  Matching is case-sensitive over the whole name. A question mark consumes
  one symbol and a star consumes any number, including dots. Z3 checks a
  decreasing sum of remaining lengths, the arbitrary-length star split law,
  and DP equivalence to all possible splits for lengths zero through five.
  Python checks a concrete implementation against `fnmatchcase` on the
  shared syntax.
* **Target bijection** is between canonical hyphen-separated token sequences
  and normalized target records on fresh options. The domain uses x86_64,
  aarch64 and arm with Linux GNU, OHOS or Android API 23 through 10000,
  Windows GNU, Apple Darwin or versioned iOS with optional simulator.
  It also includes wasm32-unknown with wasi, wasip2 or wasip3. Nonempty
  iOS suffixes are opaque atoms. This is a syntactic domain independent of
  backend availability. Input aliases such as wasip1 preclude a bijection
  over raw accepted strings. JS has a separate backend spelling that fails
  CLI round-trip. The suite checks those witnesses separately.

The source anchors guard against drift. These are algorithmic models and
do not establish equivalence to every branch of the Cangjie implementation.
The runner prints source observations as non-blocking `[FIND]` lines.
The model faults `oneHop`, `leak`, `unstable` and `early` must all violate
safety in both BFS and TLC when installed.
