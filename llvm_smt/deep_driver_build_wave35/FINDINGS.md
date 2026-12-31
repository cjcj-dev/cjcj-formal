# Wave 35 source findings

The paths below are relative to the pinned cjcj checkout. Each SAT case is a production path in the source model. The runner recomputes the witnesses in `counterexamples.json` separately from the negative controls. Filesystem outcomes, exceptions and process results are symbolic inputs. No compiler execution or injected OS failure is claimed.

## option

### A bare APC request loses to an earlier explicit count

- `packages/option/src/Options.cj:547` (`CreateOptionDefinitions`) declares single occurrence. `packages/option/src/Option.cj:883` (`GlobalOptions.OccurrenceCheck`) promises that the last occurrence wins.
- `packages/option/src/OptionAction.cj:1093` and `:1099` (`parseJobs`) update separate fields. `packages/option/src/Option.cj:1870` (`GlobalOptions.RefactAggressiveParallelCompileOption`) returns on a stored count before the bare form can copy jobs at line 1872.
- Z3 SAT `apc_last_occurrence` uses `--jobs=4 --apc=1 --apc` with at least four available workers and no earlier APC override. The bare flag is true, yet the effective count stays 1 instead of 4.
- Clear the previous numeric value on a bare occurrence and clear the bare marker on a numeric occurrence. Derive the semaphore budget from the final choice.

### Repeated deletion changes the terminal state

- `packages/option/src/TempFileManager.cj:212` (`TempFileManager.DeleteTempFiles`) and `packages/option/src/TempFileManager.cj:235` (`TempFileManager.DeleteTempFilesSignalSafe`) exchange the state unconditionally. `TempFileManager.IsDeleted` at `packages/option/src/TempFileManager.cj:263` spins when it observes DELETING. The normal completion stores DELETED at line 230, the signal path at line 253.
- Z3 SAT `DeleteTempFiles` and `DeleteTempFilesSignalSafe` both start at DELETED (2). With no concurrent writer the exchange installs DELETING (1), the test returns true after its countdown and the early return leaves 1. The spin bound is 1,000,000,000 iterations. A normal sequence is the last `CompileDiffVariant` cleanup at `packages/driver/src/DiffOpt.cj:79`, followed by `RunDriverMain` cleanup at `packages/driver/src/Main.cj:77`.
- Acquire deletion ownership with a conditional transition from NOT_DELETED to DELETING. Leave DELETED unchanged and avoid waiting for an interrupted owner in a signal handler.

### Output type vocabulary differs between the table and action

- `packages/option/src/Options.cj:91` (`optionValues`) supplies the list selected by `CreateOptionDefinitions` at `packages/option/src/Options.cj:472`. `OptionTable.checkValue` at `packages/option/src/OptionTable.cj:293` enforces that closed list. `parseOutputType` at `packages/option/src/OptionAction.cj:454` also handles hot reload.
- Z3 SAT `output_vocabulary` finds `hotreload` with action acceptance true and table acceptance false. This is an unreachable CLI branch. Its intended public status is unclear.
- If internal only, separate the internal action from the CLI vocabulary or document the exclusion. Otherwise add the value with the intended visibility and stability groups.

## driver

### Raw diff-mode scanning consumes option operands

- `RunDriverMain` at `packages/driver/src/Main.cj:54` checks `HasDiffOptFlag` at `packages/driver/src/DiffOpt.cj:38` before ordinary parsing. `DiffCompileArgs` at `packages/driver/src/DiffOpt.cj:60` strips the same raw token. `OptionTable.ParseArgs` at `packages/option/src/OptionTable.cj:384`–395 consumes separated operands, including ones starting with a dash.
- Z3 SAT `diff_operand` gives `cjc main.cj -o --diff-opt`. The token is the output name under normal parsing, triggers diff dispatch and is then removed. `DiffOptLevel` at `packages/driver/src/DiffOpt.cj:48` similarly scans the values of separated options for level flags. Z3 SAT `diff_level_operand` gives `cjc --diff-opt main.cj -o -Oz`, which selects `-Oz` in place of the default `-O2`.
- Use parsed option IDs and operand boundaries for dispatch, optimization selection and reconstruction. Preserve the special program argument suffix after `--`.

### Failed stdin reads are accepted as EOF

- `CopyStdin` at `packages/driver/src/DiffOpt.cj:100` breaks for any nonpositive read and returns true at line 114.
- Z3 SAT `diff_stdin` has a nonterminal input, successful setup and `read = -1`. The EOF branch is taken, so both variants may be compared on truncated input.
- Retry interruptions, fail other negative reads, and reserve EOF for zero.

### Timeout arithmetic can exceed signed Int64

- `ParseTimeout` at `packages/driver/src/DiffOpt.cj:247` accumulates decimal digits without a bound. `RunDiffExecutable` at `packages/driver/src/DiffOpt.cj:173` multiplies seconds by 1000.
- Z3 SAT `diff_decimal` reaches prefix 922337203685477580 and digit 8. The mathematical result is 9223372036854775808. Z3 SAT `diff_milliseconds` uses representable seconds 9223372036854776 and produces 9223372036854776000 milliseconds. Both exceed 9223372036854775807. The probes establish range violations independently of runtime overflow handling.
- Bound the parsed value before every multiply-add using a maximum seconds value that also leaves room for the polling increment.

### Timeout cleanup can leave a child unreaped

- `RunDiffExecutable` at `packages/driver/src/DiffOpt.cj:192` ignores the blocking wait result after killing the child. The adjacent wait-error branch retries interruption at line 185.
- Z3 SAT `diff_timeout_reap` has `waitpid = -1`, `errno = 4`, one attempt and no retry. With an interrupted wait the parent can return without reaping the child.
- Share a retrying reap helper between both paths and report other wait errors.

### Equal infrastructure failures can produce a successful comparison

- `RunDiffExecutable` at `packages/driver/src/DiffOpt.cj:134`, `:141` and `:170` encodes allocation or fork failure as status −1 with empty streams and no timeout. Wait failure also produces −1 at line 200. Child redirection and exec failures use 127 at lines 158 and 164. `RunDiffOpt` at `packages/driver/src/DiffOpt.cj:289` and `:304`–315 checks timeouts and differences, allowing identical failures through.
- Z3 SAT `diff_launch` has both fork results −1, both statuses −1, identical empty stdout and stderr, no simulation and no timeout. The comparison returns 0 though neither program ran.
- Represent harness failures separately from process exit codes. Reject either failed launch or wait before comparing results. Distinguish child setup errors from a real program returning 127.

### Failed output capture aliases empty output

- `ReadText` at `packages/driver/src/DiffOpt.cj:120`–122 maps any read or decoding exception to an empty string. `RunDiffExecutable` at `packages/driver/src/DiffOpt.cj:203` passes this to `RunDiffOpt` at `packages/driver/src/DiffOpt.cj:307`.
- Z3 SAT `diff_capture` models left output `X` with a read exception, right output empty, matching stderr and both exits 0. Both observed strings are empty and the comparison returns 0.
- Compare bytes, propagate capture errors and decode only for rendering a difference.

### Diff variant exceptions skip local cleanup

- `CompileDiffVariant` at `packages/driver/src/DiffOpt.cj:78`–80 performs deletion and diagnostic close after the compile expression. The outer `RunDriverMain` owns a separate diagnostic engine.
- Z3 SAT `diff_variant_close` has a thrown compilation exception and local diagnostic close false. Global cleanup may still remove temporary files. It cannot close that variant's local diagnostic object.
- Use a resource scope for the local diagnostic and a finally block for variant cleanup. Preserve the original exception if cleanup also fails.

## frontend

No additional confirmed source discrepancy was found in the modeled paths. Lexing uses lazy token reads. Condition compilation and macro expansion check the error-count delta, while real Sema checks the absolute count on nonempty input. The plugin lowering branch intentionally moves CHIR ahead of CJO publication.

## frontend_tool

No additional confirmed source discrepancy was found in the modeled paths. The no-change backend decision depends on validated incremental state. Rollback suppresses that replay and passes false for incremental package codegen. This does not imply that every independent object cache is disabled.
