# Trace recovery, sample accounting and library compatibility

These bounded models follow tools revision `3ae7f9fddb918f5ca9e46c512bd18443931cb1c8`. Citations are relative to its `packages/` directory. The checks run on pure data. They do not execute the Cangjie tools or load an SDK.

**Conservation holds for accepted, parsed samples.** Each unit contributes once to flat Self and once to a stack endpoint in the flame tree. Duplicate input keys and count truncation can change the mass before reporting. The findings below distinguish those cases from failures of the report invariant.

## Results

| Check | Bounded result |
| --- | --- |
| TLC, five invariants | 88,061 states generated, 49,095 distinct, depth 7, queue empty, no errors |
| Trace BFS | 1,447 accepted prefixes including empty, 2,791 rejected prefixes, 100 distinct maps and 2,000 frame cases |
| Profile | 584 nonempty stack keys, 2,801 writer streams and 47,989 parsed sample streams |
| Compatibility | 256 library pairs, 256 signature pairs, 128 parameter cases and 3,616 diagnostic streams in four modes |
| Negative controls | All 12 Python mutants detected. The complete script exited 0 in 0.56 s. |
| Source anchors | All 10 entries in this manifest passed, covering 104 symbols and patterns. The repository-wide command reported zero failures. Other repositories were skipped. |

## Verified properties and bounds

### cjtrace-recover

TLC explores up to three mapping rows and two trace lines. Each row has one of three originals, two obfuscated keys and three paths including empty, or represents malformed input. The five line tokens cover two keys, a prefixed key, a miss and ordinary text. Frames abstract `SOURCE:0` with identity demangling. Successful loading can stop at any prefix. Errors terminate with the previous table intact and no trace output.

- `TypeOK` checks domains and bounds. `RejectExactly` compares the streaming duplicate check with sets of originals and nonempty paths per key. Either set having multiple candidates rejects the mapping, as does a malformed row.
- `ExactInverse` checks that each slot represents exactly the accepted prefix. Repeated rows are harmless, an empty path can be enriched, and it cannot erase a known path. Multiple keys may recover the same original.
- `NoEarlyRecovery` prevents output during loading or after rejection. `OrderedRecovery` checks the position and value of each surviving line by counting prior survivors. It preserves misses and omits filtered originals.

Python checks the same mapping bound against an independent set oracle. It adds space splitting, CR and empty-line handling, ASCII frame matching, one leading underscore, four exact filters, path substitution, zero-line removal and an empty demangle result. Nonmatching nonempty lines survive with normalized line endings. Demangling itself and arbitrary regex replacement strings are outside the model. See `cjtrace-recover/src/cjtrace-recover.cj:135-143,162-181,193-240,242-311,369-377`.

### cjprof

The writer search covers streams of length 0–4 over six nonempty stacks and an empty stack. It compares counts after a tag-13 payload round trip with occurrence counts before writing. Trace IDs are fixed up to renaming. The separate key test covers lengths 1–3 over eight strings including delimiters, NUL, empty text and a multibyte character. See `cjprof/src/sample_writer.cj:7-18,25-37`.

The parser search explores 0–3 single-entry payloads over two periods, six trace IDs and weights 0, 1 and 3. A reverse scan supplies the last weight per key. Separate probes cover duplicates within one payload, truncation, trailing bytes, missing traces, empty stacks, missing frames and zero totals. The model starts at the bounded big-endian sample payload with fixed frame and trace tables. See `cjprof/src/hprof.cj:13-35,132-148,154-166` and `cjprof/src/report.cj:35-53`.

For each successful report, the sum of selected weights equals the sum of flat Self, the flame root count and the sum of terminal weights. Each node's terminal weight is its count minus the sum of immediate child counts. This includes stacks ending at internal nodes. For example, leaf-first stacks `[a]` and `[b,a]` share the path to `a`. Counting only childless nodes would lose the first stack. The checker also compares every terminal path and every symbol's Self and Children with a separate weighted histogram. See `cjprof/src/report.cj:20-33,54-62,76-88`. The bounds avoid arithmetic overflow in report counters and exclude output rendering.

### cjcompat

The version gate uses the compiler's header diagnostic and version-presence predicates. The model assumes other loading steps succeed. The CLI's `-v` prints version information. There is no semantic version ordering in the modeled comparison. Either bad header stops the comparison with exit 1. A completed comparison exits 0 even when incompatible. Changing package name or normalized access short-circuits declaration checks. See `cjcompat/src/Loader.cj:12-14,36-47`, `cjcompat/src/Options.cj:39-43,68`, `cjcompat/src/Main.cj:6-18` and `cjcompat/src/Comparison.cj:218-226,954-974`.

The signature model uses one matched visible non-open function with one positional parameter. Two types implement an interface, one class and one struct, with a fourth unrelated type. Widening a parameter gives an ABI-only finding. Other parameter type changes affect both modes. A class-like covariant return passes, a struct-to-interface subtype relationship on the new return triggers the ABI-only rule, and a non-subtype triggers both. The arity projection distinguishes appending one named defaulted constructor parameter from general count changes. See `cjcompat/src/Comparison.cj:206-216,407-420,442-465,470-487` and `cjcompat/src/FunctionRules.cj:6`.

Diagnostic streams of length 0–3 exercise filtering, first-occurrence order and deduplication by rule plus both node IDs. Default mode equals both flags. Each emitted label equals the intersection of enabled modes and the rule mask. The model uses 11 catalog entries and treats visibility, matching and inherited implementation status as inputs. It excludes compiler graph construction, overload resolution, generics and other rules. See `cjcompat/src/Comparison.cj:192-202,309-312,542-546,870-874,954-965` and `cjcompat/src/Rules.cj:16,28-31,36,40-46,229,245,256`.

## Source behavior at the boundaries

These are executable witnesses in the unmodified logic models. They describe limitations or conventions, distinct from deliberately injected faults.

### [FIND] Leading underscore can select a different valid key

Mappings `A x p` and `B _x q` coexist. The frame `at _x(SOURCE:0)` selects `x` and becomes `at A(p)` under identity demangling. Reaching `_x` requires `__x`. The duplicate check uses literal mapping keys while lookup removes one underscore unconditionally. See `cjtrace-recover/src/cjtrace-recover.cj:221-236,285-295,304-306`.

### [FIND] Repeated sample keys replace earlier counts

For one period and trace, weights 1 then 2 yield 2 instead of the raw sum 3. The parser reuses the period map and assigns the new count, including across records. Distinct periods remain separate. The ordinary writer coalesces repeated stacks before serialization. See `cjprof/src/hprof.cj:154-162`, `cjprof/src/sample_writer.cj:12-18,30-31` and `cjprof/src/report.cj:39-48`.

### [FIND] A large stack count can disappear on serialization

The writer holds a UInt64 count and emits four low bytes. At exactly 2^32 the parser reads zero. A report containing only that stack rejects the zero total. This arithmetic probe does not require billions of transitions. See `cjprof/src/sample_writer.cj:11,18,28-31,36-37`, `cjprof/src/hprof.cj:159-160` and `cjprof/src/report.cj:48-52`.

### [FIND] Recursive Children can exceed 100%

One sample of `[a,a]` adds two to Children for `a` and one to Self. Children includes each occurrence on multi-frame stacks, including the leaf. Only singleton stacks subtract the leaf contribution. The displayed Children percentage can therefore reach 200% here. See `cjprof/src/report.cj:10-12,54-62,70-74`.

### [FIND] A constructor append can mask a positional-to-named change

For an already matched constructor, change positional `x` to named `x` with the same type. Alone this triggers `FUNC_PARAMETER_UNNAMED_TO_NAMED`. Also append named `y` with a default. The prefix test checks identifiers and types only, and the equal-arity block is skipped. The modeled parameter rules now emit only `FUNC_PARAM_ADDED_ABI`, invisible in API-only mode. This is a conditional rule-level witness given matching and no unrelated findings. See `cjcompat/src/Comparison.cj:407-420,442-448` and `cjcompat/src/Rules.cj:36,46`.

## Negative controls and reproduction

Python checks that each normal observation matches its oracle and the corresponding mutant differs. Controls overwrite name or path conflicts, erase paths, strip all underscores, reset stack counts, sum duplicate records, mischarge Self to callers or all frames, ignore flame weights, reverse variance, leak API findings into ABI, or collapse distinct nodes by rule. A separate temporary TLC mutation removed the empty-path preservation guard. `ExactInverse` failed on `A x p` followed by `A x`.

Run from the formal repository root using Python 3.10+ and the local JRE. The temporary directory is scoped to this model.

```sh
python3 scripts/check_source_anchors.py --tools /tmp/wt_tools_009_lsp --no-siblings
cd tla/tools_prof_trace_compat
python3 bfs_tools_prof_trace_compat.py
mkdir .check
HOME="$PWD/.check" TMPDIR="$PWD/.check" /tmp/npt_tlc_dl/jre/bin/java \
  -XX:-UsePerfData -XX:+UseParallelGC -Xmx768m \
  -Djava.io.tmpdir="$PWD/.check" -Duser.home="$PWD/.check" \
  -cp /tmp/npt_tlc_dl/tla2tools.jar tlc2.TLC -metadir .check/states \
  -workers 2 -config TraceRecoverModel.cfg TraceRecoverModel.tla
find .check -depth -type d -empty -delete
```
