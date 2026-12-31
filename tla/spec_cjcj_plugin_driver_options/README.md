# Plugin and driver verification at a406e35d

Run from this directory with Python 3 and z3-solver 4.13.3 or later.

```sh
python3 run_spec_cjcj_plugin_driver_options.py
python3 run_spec_cjcj_plugin_driver_options.py --cjcj /root/cj_build/wt_010_cjcj
CJCJ_ROOT=/root/cj_build/wt_010_cjcj python3 run_spec_cjcj_plugin_driver_options.py
python3 check_spec_plugin_driver_smt.py
```

The flag takes precedence over the environment variable. The default checkout is
`/root/cj_build/wt_010_cjcj`. The runner reads source from the selected checkout and
runs TLC using `/tmp/npt_tlc_dl/{jre/bin/java,tla2tools.jar}`. All generated fixtures,
binaries, TLC dumps, and traces go into a temporary subdirectory here. Use a trusted
checkout since the probes compile and run selected source bodies.

The live probes use Node, wat2wasm, and the Linux x86-64 Cangjie SDK at
`/root/verify_each_work/sdk` (override with `PROBE_SDK`). Missing probe tools
produce an explicit skip. The formal checks and source anchors are mandatory.
Unexpected solver results including unknown, surviving mutants, anchor drift and
failed replay checks cause a nonzero exit. Source findings remain non-blocking.
No probe tools were skipped on the pinned checkout.

## What a pass means

For each modeled input, soundness requires every implementation observation to be
allowed. Completeness requires every specified observation to occur. The Z3 script
looks for an element of each set difference under the same domain. It requires
UNSAT in both directions, then SAT for two faulty variants per relation. Each query
has a 15,000 ms timeout. There are 25 pairs of proofs and 50 negative controls.

TLC checks the operational model against separately expressed obligations. Each
nonterminal step advances a bounded phase or request counter. Terminal states
self-loop. The Python BFS constructs its own graph with a planned stage sequence,
recursive glob matching, request-log replay, spelling-based resolution, dictionary
updates and argv scanning. The runner compares the entire state dump in both
directions and the generated-state count. On the pinned model the counts are
16,053 distinct and 18,578 generated. TLC must exhibit the expected invariant
violation for each mutant. BFS must both gain and lose reachable states.

| Mutant | Change | Expected violation |
|---|---|---|
| 1 | Ignore package selection | Soundness |
| 2 | Omit a registered sema hook | Completeness |
| 3 | Keep a worker after timeout | Soundness |
| 4 | Lose the second metadata key | Completeness |

The models describe a bounded contract. They do not prove the complete compiler
correct. Five component graphs keep independent input domains separate.

* Lifecycle covers a v2 descriptor with masks 0 through 16, four package names,
  four selectors, five output paths, plus failures at each hook on an all-stage
  plugin. Each successful hook represents one metadata bit. The pipeline
  distinguishes early and deferred publication, CHIR and raw cutoffs, closure,
  native code generation and toolchain execution. CHIR result publication and
  teardown are grouped in one step. This assumes source input and successful
  unrelated frontend work. Z3 separately checks three registrations, stable
  priority ties, incremental veto, path sharing and stopping on errors.
* Worker histories have up to three operations per runner. Epoch numbers stand
  for process identities. Success, malformed frame, timeout and close are distinct.
  The model assumes serialized calls and successful launches. Z3 also checks
  framing and the describe-only Wasmtime fallback predicate. Scheduling and
  operating-system timeout accuracy are outside the proof.
* Target resolution exercises eleven spelling classes, three root choices, three
  feature cases and six output modes plus an invalid mode. The TLA+ cases assume
  experimental modes enabled, an available Apple SDK and a Unix default root.
  Z3 checks the experimental gate, object defaults, target aliases, Android API
  bounds and Wasm feature combinations separately.
* Metadata abstracts two keys, two nonempty value classes and absence. The
  mutation guard covers reserved keys and imported declarations. Z3 also uses
  arbitrary integer key and value identities. Path policy checks when to normalize.
  Byte-level escaping is exercised in the source probe.
* Tokenization covers all 216 three-token streams over six token classes.
  Separated options consume their operand before the next token is interpreted.
  Semantic validation follows tokenization. Z3 checks plugin argument grammar
  up to seven bytes in four byte classes, plus scoped repeated assignments.

## Source evidence and assumptions

The manifest anchors 142 declarations and 114 patterns in 38 production files.
The runner checks stage indices, stage bits, both JSON codecs, frame limits and
output actions against source. The Cangjie probe combines SDK sources, the actual
option table, selected action and driver bodies, the stage scheduler, and the
declaration metadata writer, FlatBuffer builder and reader. It supplies logging
stage callbacks, simple option and declaration holders, diagnostics stubs, Unix
path operations, a decimal integer adapter and synthetic directory availability.
The metadata test uses a declaration as the FlatBuffer root with only its metadata
slot populated. It checks empty and non-ASCII values as well as a tab in a span
filename. The scheduler is replayed for 16 stop points, both lowering settings and
17 outcomes including initialization failure. The Node probe runs the embedded
worker with five framed requests. Its guest closes stdin and would trap if reused.

The pinned run produces eight findings. Lines below are relative to `packages/`.
The runner computes locations from the checkout on each run.

| Location | Observation |
|---|---|
| frontend/src/CompilerPlugins.cj:173 | Requested feature gap. Stage-only dispatch has no apply-to field or flag. |
| modules/src/CjoDeclWriter.cj:66 | The span decoder turns the encoder's tab escape into literal u0009 in the basename. |
| option/src/Option.cj:884 | Verbose command reconstruction loses joined time-trace and emit-chir values. |
| option/src/Option.cj:879 | The same command loses the end-of-options boundary for a dash-prefixed input. |
| driver/src/GCCPathScanner.cj:199 | MachO directory filtering misses aarch64-apple-darwin. |
| driver/src/GCCPathScanner.cj:199 | MinGW directory filtering misses x86_64-w64-mingw32. |
| option/src/OptionAction.cj:1205 | The parser maps x86_64-linux-mingw32 to Linux GNU. |
| option/src/OptionAction.cj:1231 | The parser accepts x86_64-darwin-android23. |

The glob contract is a proposed interpretation of the requested feature. An absent
selector permits every package. A literal matches one whole component, `*` matches
one component and `**` matches zero or more. Z3 checks up to four components on
each side with two distinct literals. The stage-only host corresponds to mutant 1.
No existing CLI syntax for this feature is assumed.

The target consistency findings assume that MinGW denotes Windows and Android
requires Linux. They concern parsing. The directory findings concern the direct
`AddCRuntimeLibraryPaths` call sites. Other search paths may still find libraries.
The verbose output findings concern command reconstruction only. The driver
passes options to its in-process frontend separately.
