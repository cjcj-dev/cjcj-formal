# cjpm dependency and build audit

Reviewed `cjcj-tools` at `e48eb1be331c42bc75a2b0bd6d42eb46c82cce69`.
All source paths below are relative to `packages/cjpm/src/`. The traces are
source-level counterexamples. I ran TLC and the Python checker, without
compiling or modifying cjpm. An arrow between package names means “requires”.

## Findings

### [FIND] A rejected registry candidate can add a dependency to the lock

`implement/dep_engine.cj` — `DepAnalysisEngine.doStateProcessing` (237–259),
`resetState` (289–293), `backjump` (274–285), `DepAnalysisState` (863–891).
`implement/dep_model.cj` — `DepModel.resolve` (168–176).

The engine adds names to `replacedModuleSet` outside the saved solver state.
Both rollback paths restore the queue, records and assignments while retaining
those names. The final resolver consumes the whole set.

Minimal trace — the root allows A1 and A2 and specifies a Git replacement for X.
Try A2. Visit its requirement X first, then a requirement with no matching
version. Reset, ban A2, and choose A1, which has no dependencies. Resolution
still fetches X. A successful fetch can put X in `getDepMap` (554–581) and
`implement/check.cj`'s `resolve` (33–35, 62–67) writes it to the lock. A failed
fetch can reject a viable solution. Visiting the conflicting requirement first
avoids the insertion. Snapshot the set or recompute it from winning versions.
The `retain-replacement` control catches this leak.

The file writer itself orders names and deduplicates and sorts dependency
lists in `config/lock.cj`, `serializeLockDep` and `writeLockSection` (152–192).
The counterexample changes membership before serialization.

### [FIND] Binary cycles can disappear from the dependency order

`implement/topological_sorting.cj` — `packageReruiresSort` (309–351) and
`topoSort` (15–20, 54–65). `implement/dep_model.cj` —
`buildCheckBinDependencies` (597–604). `config/history.cj` — `BinDeps.isEmpty` (78–80).

Minimal trace — supply binary metadata A → B → A alongside an independent
source package S. Both binary indegrees are one. The binary queue starts empty,
the returned order is empty, and the caller drops the table as empty but returns
success. The main sort inserts blank `ResolveItem` objects for A and B and sees
no cycle. S can pass resolution. With a self-edge the same defect needs only
one binary. This is a missing rejection at the metadata boundary. An actual
source import can also fail later with a different diagnostic. Check the
emitted binary count and preserve binary edges for joint cycle detection.

For the source graph, `dependencyAnalysis` (134–181) drains sorted layers and
`topoSort` checks the count before scheduling. I found no infinite loop in
that Kahn pass. `cyclicSearch` bounds recursion by the current path.

### [FIND] An exception can strand the scan semaphore

`implement/dep_model.cj` — `processAllPkgs` (1182–1230), `runPackageTask`
(1241–1244), `getPackageInfo` (1386–1389), `scanPkgInfo` (872–878).
The same pattern occurs in `processPkgOption` (648–664) and
`processPathOption` (678–704), reaching `scanCjoInfo` (759–760).

Minimal trace — set `-j1` and queue two packages. The first worker acquires
the only permit via the submitter. An I/O exception reading a listed source
escapes before line 1221. The submitter blocks acquiring the permit for package
two and cannot reach the failed future's `get()`. A removed CJO can likewise
throw during the file stat. Release each permit in `finally` and join all
submitted futures, as in `DepAnalysisEngine.downloadRepoDeps` (467–524).
This hang precedes topological sorting and needs no dependency cycle.

### [FIND] A binary scan can reuse obsolete dependency metadata

`implement/dep_model.cj` — `scanCjoInfo` (759–773, 800–804),
`loadDepIncrementalCache` and `updateDepIncrementalCache` (940–975).

Minimal trace — scan A.cjo with no imports at second t and persist the entry.
Replace it with A.cjo importing B at the same path and modification second.
The next scan returns the old empty dependency list before invoking the
compiler. The cache also omits the `--test` mode. Key scans on content and
scan arguments, following the source scan at lines 868–901.

### [FIND] A changed prebuilt library can leave an executable stale

`implement/build_parallel.cj` — `createPackageCompileTasks` (1563–1587),
`registerReadCompilerOptionsTask` (532–565), `persistentDependencies`
(1269–1280), `processAskedTasks` (1346–1366). `implement/build.cj` —
`constructCjcInvocation` (533–554) and `getBuildArgs` (1144–1150).
`implement/package_link.cj` — `getLinkOptionForBindep` (117–156).

Minimal trace — incrementally link E against prebuilt static B from
`bin-dependencies`. Replace only B's archive with different code at the same
path, leaving the CJO, E's sources, options and outputs unchanged. Run the
incremental build again. B has no registered producer, so the dependency loop
continues. The actual invocation adds the generated link arguments, but the
options task fingerprints only explicit link inputs and other selected flags.
There is no changed task hash. E can hit the cache with the old linked code.
This also applies to generated FFI link inputs. Track resolved external
libraries and CJOs as fingerprinted inputs. The `omit-binary` control
reproduces the missing dependency independently of the scanner defect.

### [FIND] Large explicit link inputs rely on metadata alone

`implement/build.cj` — `MAX_LINK_INPUT_CONTENT_HASH_BYTES` (588),
`fingerprintLinkInputFile` (720–736), `collectLinkInputCacheOptions` (798–801).

Minimal trace — link with an explicit archive larger than 32 MiB. Substitute
different bytes of the same length and restore the original mtime, including
nanoseconds. Rebuild incrementally. The stored size and time match, so the
changed input is invisible. Stream the content hash or disable reuse for
inputs whose contents have not been checked.

### [FIND] Existence-only output checks accept a damaged executable

`implement/build_parallel.cj` — `createArtifactGroup` (488–505),
`Artifact.incHash` (915–920), `Task.readValidCachedValue` (1226–1239).

Minimal trace — cache a normal native executable, truncate it in place while
retaining its CJO, then build incrementally without changing inputs. The
primary hash is still zero because the path exists. The group can pass
validation. Ordinary native dynamic libraries use the same policy. This is
an intentional cost tradeoff that leaves content integrity unchecked.
Validate the primary bytes if cache consistency must cover damaged outputs.

### [FIND] Parallel workers race on a shared warning set

`implement/build.cj` — global `FIXED_SUBPACKAGE` (22), `appendImportPaths`
(843–868), `getDepSet` (1306–1326), `printSuperPkgWarn` (1345–1350).
`implement/build_parallel.cj` — `registerCompilerCallTaskWithDeps` (580–592)
and `Rebuilder.startTask` (1928–1940).

Minimal trace — two independent native tasks require the same binary
subpackage mapped to its combined root. Worker 1 observes the name absent.
Worker 2 also observes it absent. Both add and warn. The plain global
`HashSet` also admits overlapping writes. Use a synchronized insert and
warn only for the first insertion. The scheduler mutex protects results and
indegrees, but workers build command lines outside it.

### [FIND] Duplicate binary providers are selected by completion order

`implement/dep_model.cj` — `processPathOption` (681–700) and
`collectCjoInfo` (746–755).

Minimal trace — two configured directories contain different providers of A.
With two permits, the first scan to acquire `packageMtx` installs its path.
The other only warns. Reverse the two completions and the chosen library
changes with identical configuration. The lock prevents concurrent writes
but leaves precedence unspecified. Merge scan results in declared order or
reject ambiguous providers.

### [FIND] Parallel profiling can lose a source-set mapping

`implement/build_parallel.cj` — `moveCjcProfToCjpmDir` (2450–2458),
`prepareSourceSetPerformPath` (2496–2518), `writeDataToMapping` (2521–2540).

Minimal trace — enable profiling for two independent source sets of one
multiplatform module. Each creates its own directory. Both see the shared
`mapping.json` missing. The first writes [A], then the second writes [B].
A is lost. A read-modify-write on an existing file has the same race.
Serialize the entire update per root or aggregate after joining the workers.

### [FIND] Reverse traversal can do exponential work on an acyclic graph

`util/graph.cj` — `DAG.traverseReverse` (163–176), `incomingClosure`
(183–189). `implement/build_parallel.cj` — `persistentDependencies`
(1276–1279) and `Rebuilder.depsToWaitFor` (2041–2049).

Minimal trace — a link L requires A and B, both requiring C. The queue goes
[L] → [A,B] → [B,C] → [C,C]. Both copies visit and expand C. Each successive
two-node layer fully connected to the next doubles the queued copies before
the next layer is visited. The result set deduplicates only after the work.
Mark nodes at enqueue time or skip already visited dequeues.

### [FIND] Pipeline mode violates the requested full-completion rule by design

`implement/lto_combine_mode.cj` — `compileTaskRequiresOnlyTypeInfo`
(171–174). `implement/build_parallel.cj` — `createPackageCompileTasks`
(1577–1585), `registerMonitorTask` (627–660), `Rebuilder.startTask`
(1931–1940), `completeTask` (1943–1956) and `depsToWaitFor` (2041–2055).

Minimal trace — with two workers and type-only B → A, start A, publish A.cjo
and finish its monitor, then start B while A is still running. This is the
`early-monitor` counterexample. It establishes a contract difference, not
evidence of an unsafe link. Link tasks wait for the dirty transitive closure.
For strict package completion, keep the producer edge through compiler exit.
A model of the pipeline's weaker contract would instead require availability
of each consumed artifact.

## What the checks establish

* `Resolve` abstracts a single registry choice with two candidates, a
  conflicting child, rollback, and v1 identity checks. `getNextAvailable`
  (806–823) enforces a v1 pin and `checkRegistryLock` (527–546) checks source
  and checksum before the download shortcut. Git selection, unrestricted
  version search, platform expansion and file serialization remain source
  audit topics. The model uses normalized package imports with one explicit
  alternate-name case and one unresolved name.
* Cold cases enumerate all 512 labeled three-vertex graphs, including loops.
  Warm cases cover all 64 three-vertex graphs without self-edges with all
  eight edit sets and all 16 edit sets on a four-vertex diamond. Additional
  cases exercise failures, binaries, pins, alternate names and cutoff.
  Positive-length reachability uses two relation squarings in TLA+ and a
  separate DFS in Python. Bounded reachability suffices for four vertices.
* `Peel` drains the smallest name in the current sorted layer. `EndSort`
  rejects residual vertices. `CycleAlwaysRejected` forbids escape from a
  cyclic graph into build phases. TLC also checks `Terminates` under weak
  fairness of nonstuttering steps. Python checks for dead ends and requires
  a strictly increasing bounded rank on every nonterminal edge. Only terminal
  self-loops are allowed. This assumes external operations eventually return.
* `CheckCache` models a previous successful build plus one current build.
  Fingerprints are collision-free changes relative to the previous inputs.
  Edits normally change the visible output. A missing artifact forces repair.
  A changed archive with unchanged CJO marks the whole chain dirty, permits
  cutoff of the static middle package, and still relinks the executable.
  Hits and validated external binaries count as completed. A failed chain
  evicts unfinished work. The model assumes stable files during the run.
* The fixed protocol rolls back replacements, keeps binary edges, fingerprints
  prebuilt inputs, and waits for full producer completion. Outstanding edges
  model indegrees. Dispatch explores every ready choice with two workers,
  abstracting FIFO order and combining successful compiler stages per package.
  Publication can precede completion. Scan permits, file races, jobserver
  internals, diagnostics and unbounded graph costs are outside this proof.
  Negative controls include both observed behaviors and synthetic regressions.

## Reproduction

Run from this directory with a Java runtime and the TLC jar available for
the second command. The Python checker uses only the standard library.

```sh
python3 bfs_cjpm_resolver.py --tools /tmp/wt_tools_009_lsp
java -Xmx768m -XX:+UseParallelGC -cp "$TLA2TOOLS_JAR" tlc2.TLC -workers 1 -config CjpmBuildGraph.cfg CjpmBuildGraph.tla
```

TLC 2.19 on Java 17 and Python BFS both reached **1,057 initial states,
7,921 distinct states and 10,927 generated states** including terminal
self-loops. TLC completed the temporal check with no errors in under two
seconds on the audit host. Python reached 22 witnesses and detected all
10 negative controls. Symbol checks validate source anchors. They do not
prove equivalence between the model and arbitrary revisions of cjpm.
