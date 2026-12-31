# Source findings for cjcj-tools

The 18 Z3 SAT cases check the relevant source expressions, bind concrete inputs or API outcomes and ask whether the error state is possible. These are local counterexamples, separate from the killed mutants. A passing anchor covers one property and can coexist with an error in another part of the same symbol.

The pinned standard library checks UTF-8 endpoints in `stdlib/libs/std/core/string.cj` lines 3182–3188. A range can be within the byte length and still throw when an endpoint points at a continuation byte. File read semantics come from `stdlib/libs/std/fs/file.cj` lines 293–304.

## HLE scanner

| Location and symbol | Z3 SAT counterexample | Recommended change |
|---|---|---|
| `packages/hle/src/tool/type_parser.cj:80` · `Scanner.nextToken` | Input `a` gives first rune 97, length 1. After `pos++`, the identifier test reads index 1. | Put `pos < s.size` before the entire continuation predicate. |
| `packages/hle/src/tool/type_parser.cj:87` · `Scanner.nextToken` | Input `7` gives first rune 55, length 1 and digit lookahead index 1. | Check the extent before calling `isDigit`. |
| `packages/hle/src/tool/type_parser.cj:93` · `Scanner.nextToken` | A lone double quote gives first rune 34 and a read at 1 in a one-rune buffer. | Stop at end of input and report an unterminated string before consuming a closing quote. |
| `packages/hle/src/tool/type_parser.cj:85` · `Scanner.nextToken` | On `9223372036854775808)`, the accumulator reaches 922337203685477580. The next digit 8 yields 9223372036854775808 in widened arithmetic, above Int64.Max. | Check the accumulator against `(Int64.Max - digit) / 10` and return a parse error before scaling. |
| `packages/hle/src/tool/type_parser.cj:81` · `Scanner.nextToken` | For scanner input `"é" a)`, the identifier has rune span [4,5). Byte 4 is the space (32) and the intended letter a (97) begins at byte 5. | Build identifiers from the rune array as the string-token branch does, or maintain byte offsets. |

## cjpm TOML

| Location and symbol | Z3 SAT counterexample | Recommended change |
|---|---|---|
| `packages/cjpm/src/toml/str_ext.cj:57` · `String.stripRight` | For `é` and an ASCII whitespace suffix set, size is 2 and `size - 1` is 1, pointing to byte A9. The slice throws before membership is tested. `Parser.stripEscapedNewlines` calls this helper on lines 630 and 632. | Trim a sequence of runes or compare the final byte against ASCII whitespace before slicing. |
| `packages/cjpm/src/toml/str_ext.cj:45` · `String.split` | Splitting `é,` at the comma yields rune span [0,1). As a byte range it ends inside C3 A9. The counterexample is for the helper. The numeric call site in `valueFloat` normally uses ASCII. | Track UTF-8 byte positions or construct parts from the rune array. |
| `packages/cjpm/src/toml/parser.cj:641` · `Parser.stripEscapedNewlines` | Line bytes [92,110,120,92] followed by LF have one trailing backslash and an earlier escape. Counting the whole line gives `actual_fold=False` while counting the trailing run gives `suffix_fold=True`. | Stop the backward scan at the first byte other than a backslash. |
| `packages/cjpm/src/toml/parser.cj:633` · `Parser.stripEscapedNewlines` | Three lines containing a followed by a backslash, then b, then c give `line_index=1, escNL=True, emits_lf=False`. Only the first newline is escaped. The method drops the newline after b too. | Clear continuation state once the first non-whitespace content on a subsequent line is consumed and preserve that line’s ordinary terminator. |

## CLI option parsing

| Location and symbol | Z3 SAT counterexample | Recommended change |
|---|---|---|
| `packages/cjfmt/src/Options.cj:40` · `parseArguments` | `-é` passes the hyphen and length checks. Its three bytes are 2D C3 A9. The end of `arg[..2]` is byte 2, a continuation byte. | Reject a non-ASCII option letter before slicing, with the normal invalid-option diagnostic. |
| `packages/cjprof/src/cli.cj:61` · `parseCli` | With `["heap","-é"]`, the short option cursor is 1, size is 3 and the slice ends at byte 2. | Validate the letter byte before extracting each short option, including clustered arguments. |

## cjtrace-recover file input

Both cases are in `packages/cjtrace-recover/src/cjtrace-recover.cj:152` · `getFileContent`.

* **Empty file.** Z3 SAT gives `size=0, close_reached=False`. The empty buffer causes `File.read` to throw. The catch returns failure and skips the explicit close on line 153. This loses deterministic cleanup. Finalization could still reclaim the handle. Handle the empty input separately and put close in a finally block or use scoped file access.
* **Short read.** Z3 SAT gives `size=4, read=2, unread=2`. A file shortened after the size query can produce this result. The return path treats the two zero-filled bytes as file contents. Loop until the requested count is read or handle early EOF explicitly.

## Input contracts and arithmetic limits

These witnesses identify missing local validation. End-to-end reachability through normal callers has not been established.

* `packages/cjpm/src/implement/depot.cj:259` and `packages/cjpm/src/implement/depot.cj:260` · `Depot.updateIndexWithOutput`. Z3 SAT for `name="a"` gives length 1 with requested end 2. For `name="ab"`, length 2 passes the first slice and the second slice requests end 3.
* `packages/cjpm/src/implement/depot.cj:374` and `packages/cjpm/src/implement/depot.cj:375` · `Depot.getIndex`. The same two SAT cases occur independently. Both methods should validate a registry name before slicing or accept a validated name type. `checkBundleName` already requires at least three bytes.
* `packages/cjprof/src/analysis.cj:7` · `align8`. Z3 SAT gives `n=18446744073709551615` and a modular sum of 6 for `n + 7`. The addition exceeds UInt64 before division. Checked arithmetic can trap. Validate `n <= UInt64.Max - 7` before rounding and check products feeding the helper. The positive alignment VC explicitly requires that domain.

## Other packages and limits

No confirmed defect from the checked regions of **cjcompat**, **cjcov**, **cjhead**, **cjlint**, or **lsp**. The suite does not establish their absence. Missing caller invariants, unconstrained external results and incomplete local paths can all produce spurious SAT states during candidate selection. These were excluded from defect counts. There is no claim of exhaustive defect discovery or of a full execution of the Cangjie binaries.
