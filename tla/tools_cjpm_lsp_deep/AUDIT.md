# Formal Verification & Deep Audit: `cjcj-tools` (`cjpm` + `LSPServer`)

Pinned commit: `3ae7f9fddb918f5ca9e46c512bd18443931cb1c8` (`packages/cjpm/` and `packages/lsp/`).

## Verification Summary

- **TLA+ (`CjpmLspConcurrency.tla` + `.cfg`) + Python BFS (`bfs_cjpm_lsp_concurrency.py`) + TLC**:
  - Clean model (`Fault = "none"`): **1,772 distinct states** (3,100 generated in TLC, 3,090 transitions in BFS), exact 1-to-1 state-count agreement between Python BFS and TLC, **0 invariant violations, 0 deadlocks**.
  - **8 negative controls** (4 `cjpm` + 4 `LSPServer`): every mutant violates its designated invariant in both Python BFS and real TLC (`rc=12`, `Invariant Safety is violated`):
    - `cjpm_exceed_cap` -> `CjpmBoundedConcurrency`
    - `cjpm_skip_dep_invalidation` -> `CjpmNoStaleCacheHit`
    - `cjpm_deadlock_no_release` -> `CjpmNoDeadlock`
    - `cjpm_stale_on_missing_hash` -> `CjpmCacheCoherent`
    - `lsp_publish_superseded` -> `LspNoStaleDiag`
    - `lsp_close_drops_invalidation` -> `LspCloseReclaims`
    - `lsp_commit_after_close` -> `LspNoStaleCommitAfterClose`
    - `lsp_deferred_after_close` -> `LspDeferredFreshAtSend`
  - **Exhaustive all-finite-DAG check**: all 64 labeled DAGs on 4 nodes × 4 concurrency caps (`1..4`) = **256 configs, 5,468 states, 0 deadlocks, 0 cap violations**.
- **Z3 SMT (`check_tools_alg_smt.py`, `timeout=15000`)**:
  - **6/6 obligations proved UNSAT** with SAT non-vacuous premises and **6/6 negative-control mutants SAT**:
    1. `cjpm_content_hash_dep_propagation` (5-node arbitrary DAGs, direct CJO + transitive archive link invalidation)
    2. `cjpm_jobserver_concurrency_bounds` (`Rebuilder` worker cap + `Jobserver` `1 implicit + (maxJobs - 1)` token conservation)
    3. `cjpm_plugin_manifest_exclusivity` (`CompilerPluginConfig.parse` source, git-ref, and target/artifact mutual exclusion)
    4. `cjpm_plugin_apply_to_precedence` (`CompilerPluginConfig.matches` dotted prefix non-leakage + `effectivePlugins` workspace member override)
    5. `lsp_utf16_utf8_conversion_bounds` (`ProtocolOffset` / `ProtocolPositionAt` bounds, round-trip bijectivity, strict monotonicity, surrogate-pair / CRLF / UTF-8 split rejection over all 7^4 symbolic documents)
    6. `lsp_indexed_lines_vs_bare_cr_find7` (LF/CRLF `indexedLines` equivalence vs bare-CR divergence witnessing `[FIND-7]`)
- **Source Anchors (`anchors.json`)**: 12 files, 115 symbols, 31 patterns (146 total) verified against `3ae7f9fddb918f5ca9e46c512bd18443931cb1c8`.

## Real Bug Findings (`[FIND]`)

1. **`[FIND]` `packages/cjpm/src/implement/build_parallel.cj:2104` — Missing artifact hash returns `Rebuild` without invalidating stale cache**
   - When `task.compute()` succeeds but `task.tryComputedHash()` returns `None`, `executeTask` returns `Rebuild` early without calling `cache.remove(id)` (`build_parallel.cj:2104-2108`).
   - `Rebuilder.isFailedOrIncomplete` (`build_parallel.cj:1969-1975`) returns `false` for `Some(Rebuild)`, so `executeSubgraph` (`build_parallel.cj:1395-1397`) never removes `id` before `cache.storeCache()`.
   - Downstream tasks calling `cache.forceComputeDepHash` (`build_parallel.cj:2348-2350`) read `id`'s stale pre-rebuild `outputHash` (or silently drop `id` if previously uncached).
2. **`[FIND]` `packages/cjpm/src/implement/build_parallel.cj:504` — Existence-only check (`CheckExists`) for ordinary native `Exe`/`Dynamic` outputs**
   - Ordinary native `Exe` (`build_parallel.cj:504`) and non-macro/non-plugin `Dynamic` (`build_parallel.cj:497`) artifacts use `CheckExists`, whose `Artifact.incHash()` returns `Some(0)` whenever the file exists (`build_parallel.cj:954-956`).
   - Truncating or corrupting a cached native binary in place (leaving `.cjo` unchanged) passes `readValidCachedValue()` and skips relinking on the next incremental build.
3. **`[FIND]` `packages/cjpm/src/implement/compiler_plugins.cj:118` — Malformed `.plugin.json` sidecar aborts plugin resolution**
   - `readPluginArtifact` parses the optional `.plugin.json` sidecar with `JsonValue.fromStr(...).asObject()` and `.asString()` (`compiler_plugins.cj:117-123`) without a `try/catch`.
   - A truncated, corrupt, or non-string sidecar (e.g., `"sha256": null` or `"id": 123`) throws an unhandled `JsonException` that fails `resolveCompilerPlugins` (`compiler_plugins.cj:231-235`), even though the plugin binary's SHA-256 was already computed cleanly.
4. **`[FIND]` `packages/lsp/server/src/Worker.cj:50` — Lock-order data race on `current` and missed `closedPaths` eviction for uncommitted open/close**
   - `AnalysisWorker.submit` reads `current.openedUris.contains(closed)` holding `mutex` without `readers` (`Worker.cj:50`), while `run()`'s `finally` writes `current = empty` holding `readers` without `mutex` (`Worker.cj:168-172`).
   - If package `pkg` contains open file `A` and unopened disk sibling `C` (cached in `current.lastGood[pkg]`), and the client opens `C` (gen 2, not yet committed) and closes `C` (gen 3) after disk `C` becomes broken, `current.openedUris.contains(C)` is `false` (still gen 1), so `closedPaths.add(C)` is skipped and `analyze()` (`main.cj:542-546`) fails to evict `lastGood[pkg]`, serving stale recovery.
5. **`[FIND]` `packages/lsp/server/src/Worker.cj:271` — Deferred request reply releases `mutex` before writing response**
   - `AnalysisWorker.respond` clears `activeRequest` and samples `(stopping, ticket != generation)` under `mutex`, then releases `mutex` before calling `response(targetId, result)` (`Worker.cj:263-271`).
   - A concurrent `textDocument/didClose` on the reader thread can submit a new generation and send `diagnosticsMessage(uri, old.version, [])` (`main.cj:350-355`) before the already-claimed deferred success reaches stdout.
6. **`[FIND]` `packages/lsp/server/src/main.cj:310` — `$/cancelRequest` is a no-op**
   - `Server.receive` immediately returns on `$/cancelRequest` without inspecting `params.id` (`main.cj:310`), so queued or active deferred requests in `AnalysisWorker` are never cancelled by client cancel notifications.
7. **`[FIND]` `packages/lsp/src/Semantics.cj:326` — Bare CR (`\r`) line-number mismatch in `HasErrorAt` and `FailedBody`**
   - `ProtocolOffset`/`ProtocolPositionAt` (`Documents.cj:32-49,94-117`) count bare `\r` as a line break, whereas frontend `Position.line` counts only LF/CRLF (`Semantics.cj:192-196`).
   - `HasErrorAt` (`Semantics.cj:326`) and `FailedBody` (`Semantics.cj:336`) compare frontend 1-based `line` directly against LSP 0-based `point.line + 1`, checking the wrong line whenever any preceding bare `\r` exists (proved by Z3 `lsp_indexed_lines_vs_bare_cr_find7`).
