# LSP document synchronization and cjcov line mapping

The models follow the tools checkout at `e48eb1be331c42bc75a2b0bd6d42eb46c82cce69`. Source paths below are relative to its `packages/` directory. These are bounded safety checks over pure transitions. They do not run Cangjie, the language server, or llvm-cov.

## Results

| Check | Bound and result |
| --- | --- |
| TLC | 4 generations, versions 1–3, one URI, one deferred request. All 7 invariants passed. 95,709 states generated, 37,971 distinct, depth 18, queue empty. |
| UTF-16 and edits | 259 short texts, 309,756 batches, 248,413 rejections with the old snapshot preserved. |
| Python worker BFS | 4 generations, 2 distinct FIFO requests, 9,524 states, 25,891 transitions. |
| cjcov | 117,649 ordered pairs of runs over three physical rows. |
| Negative controls | 16 deliberately faulty models and 7 probes of stronger contracts all produced their designated counterexamples. The Python suite exited 0 in 1.1–1.4 s across timed runs. |
| Source anchors | All 9 entries in this manifest passed, covering 75 symbols and patterns. |

## Checked properties

**Document snapshots.** A successful change advances the version, including gaps. Close removes the overlay and reopening can reuse a version. The parser holds the exact snapshot, and a shared semantic view retains the current editor snapshot even when reusing compiler state. See `lsp/protocol/src/Documents.cj:53-91`, `lsp/src/Documents.cj:8-20` and `lsp/src/Semantics.cj:101-125`.

TLC represents an open buffer by a surrogate pair and one BMP unit. It explores every ordered pair of valid unit boundaries for deletion or replacement by one BMP unit, including insertions. A closed buffer has empty text and model version zero. Rejected edits do not generate transitions. Python compares the byte scan and splice with a separate UTF-16LE prefix and Unicode scalar oracle. It checks canonical byte round trips, negative positions, CR, LF, CRLF, offsets within UTF-8 characters, split surrogate pairs, and clamping beyond EOL or EOF. Range order is checked **after** conversion, so distinct positions clamped to the same byte form an empty range. See `lsp/protocol/src/Documents.cj:7-14,26-51,76-91,94-118` and `lsp/src/Semantics.cj:202-208,391-398`.

The single-edit corpus uses all strings of length 0–3 over ASCII, two- and three-byte BMP characters, a supplementary scalar, CR and LF. For two-change batches, four starting texts, six positions, full replacements, four replacement strings and three candidate versions exercise sequential rebasing and atomic rejection. The new version and text become visible only after the last valid edit.

**Worker ordering.** One pending slot holds the newest generation. Older analysis may finish, but cannot commit or publish after supersession. Each diagnostic send rechecks the ticket under the mutex. Closing schedules invalidation and clears diagnostics with the old version. The invariant records freshness at send time, allowing a later edit before replacement diagnostics arrive. See `lsp/server/src/main.cj:252-254,332-356,374-376,615-623,659-661,721` and `lsp/server/src/Worker.cj:43-54,188-209,220-243`.

Deferred work checks generation at dequeue and at the reply decision. Supersession yields `-32801`. Shutdown takes ownership of outstanding IDs for `-32800`, preventing duplicate decisions. The Python search separates a success decision from its send. The client cancellation bit only records an observed notification. See `lsp/server/src/Worker.cj:77-92,110-112,246-274,304-319` and `lsp/server/src/main.cj:309-310`.

**Coverage.** The positive domain uses one canonical file, line-zero noncode metadata and seven choices per source row, including missing rows, test declarations and branch records. A separate per-row oracle checks disjoint classes with covered taking precedence over uncovered, then noncode. Branches inherit the preceding line and counts add by line and branch ID across runs. Totals exclude noncode. HTML rows start at one, and JSON lists sorted covered source numbers even if some earlier rows are absent. See `cjcov/src/core/parsecov.cj:40-71,199-212,324-370,373-378,445-500`, `cjcov/src/util/common.cj:111-132`, `cjcov/src/core/genreports.cj:258-301,343-349,492-498` and `cjcov/src/core/json.cj:12-30`.

## Findings

These witnesses use the source rules. The stronger expectations are stated explicitly. They are separate from the intentionally broken negative controls.

### [FIND] A client cancel does not withdraw a deferred request

Open version 1, queue a rename, cancel its ID, then finish analysis. The worker can still claim success. The dispatcher returns immediately on `$/cancelRequest` without inspecting the ID. The cancellation callback checks only shutdown or a newer generation. Clients cannot rely on cancellation suppressing work or producing a cancellation error. This is a limitation of the implemented policy. See `lsp/server/src/main.cj:309-311` and `lsp/server/src/Worker.cj:82-89,110-112,257-272`.

### [FIND] A deferred success can reach output after a newer submission

The worker clears the active ID and samples generation under the mutex, then releases it before calling `response`. A close can submit the next generation and send its clear between these operations. The already claimed success can follow the clear. This violates freshness at output under a stronger contract, while freshness at the decision still holds. Diagnostic publication itself retains the generation lock through the send. See `lsp/server/src/Worker.cj:220-224,263-272` and `lsp/server/src/main.cj:127-134,350-355`.

### [FIND] Coverage totals can include records with no rendered row

For three source rows, `1:4:x` or `#####:0:x` adds one executable line but colors no row. A leading `branch 0 taken 1` gets line -1. The parser initializes the current line to -1 and only rejects that sentinel when parsing an explicit line field. Merging preserves the keys. This matters for malformed input or mismatched source and coverage files. See `cjcov/src/core/parsecov.cj:49-69,199-212,324-360,462-499` and `cjcov/src/core/genreports.cj:263-268,289-298,343-349`.

### [FIND] Numeric zero enters the covered set

The accepted record `0:1:x` becomes a hit because the numeric branch tests parse success and never requires a positive count. This probe concerns accepted input. The ordinary uncovered marker `#####` follows a different path. See `cjcov/src/core/parsecov.cj:347-357` and `cjcov/src/core/genreports.cj:289-294`.

### [FIND] A string literal can exclude executable code

The record `1:1:println("@Test")` becomes noncode because the test filter matches the entire record before interpreting the hit count. The line disappears from both numerator and denominator. See `cjcov/src/core/parsecov.cj:45-59,347-357`.

## Scope and reproduction

The models treat a reader update and submission as one transition. Freshness is measured against the submitted generation. They assume well-paired opens and closes, successful analysis and transport, and distinct request IDs. They exclude scheduler fairness, compiler failures, physical teardown, multiple URIs and fast queries that can deliberately use the latest completed view (`lsp/server/src/Worker.cj:90-107`). Coverage uses parsed record shapes and bounded counts, without filesystem resolution, integer overflow or a complete gcov grammar.

Run from the formal repository root with Java 17 and `TLA2TOOLS_JAR` pointing to the v1.8.0 jar. This checkout has no `tla/run_tla.py`. The repository locates TLC in `scripts/verify_all.py:85-100` and pins its release in `.github/workflows/formal.yml`.

```sh
python3 tla/tools_lsp_lint_fmt/bfs_tools_lsp_lint_fmt.py
(
  cd tla/tools_lsp_lint_fmt || exit 1
  tmp=$(mktemp -d "$PWD/.check.XXXXXX") || exit 1
  trap 'rm -rf "$tmp"' EXIT
  java -XX:-UsePerfData -XX:+UseParallelGC -Xmx512m \
    -Djava.io.tmpdir="$tmp" -Duser.home="$tmp" -cp "$TLA2TOOLS_JAR" \
    tlc2.TLC -workers 2 -metadir "$tmp/meta" LspDocumentSync
)
python3 scripts/check_source_anchors.py --tools /tmp/wt_tools_009_lsp
python3 scripts/check_source_anchors.py --tools /tmp/wt_tools_009_lsp --no-siblings -v
```

The default anchor command also discovered mismatched compiler and runtime siblings and exited 1 with 93 failures outside this suite. The tools-only run exited 0 with all tools entries passing. The checker verifies symbol and pattern presence. It cannot establish semantic equivalence.

Python fails if a positive invariant breaks, a negative control survives, or the wrong invariant fires. Its mutations cover scalar counting, CRLF splitting, partial commits, stale batch coordinates, version checks, worker commit, publication, request ownership, generation reuse, row indexing, merge precedence and branch mapping. In separate temporary TLC copies, permitting split pairs, non-increasing versions, stale commits, stale publication and unchecked active successes each violated the corresponding invariant.
