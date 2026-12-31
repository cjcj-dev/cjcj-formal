# Wave 36 source findings

These are SAT witnesses for the pinned source, separate from the deliberately mutated proof cases. Run `python3 counterexamples.py` to replay them. The identifiers below correspond to its output. Paths are relative to the cangjie-runtime checkout. Indexes and spans use bytes unless otherwise noted. Each witness checks a source path under the stated inputs or call results. None claims a compiled runtime reproduction. The checkout remained read-only.

## std.core

### C1. Invalid UTF-8 leaders pass the public width check

`stdlib/libs/std/core/char_extension.cj:126` and `stdlib/libs/std/core/char_extension.cj:129`, `Rune.utf8Size`, dispatch to `Rune.utf8SizeUnchecked` at lines 136–141. Z3 SAT with index 0 and size 4 gives width 2 for lead 192 (C0) and width 4 for lead 245 (F5). C0–C1 and F5–F7 cannot start a Unicode scalar. The full decoder subsequently rejects them. Reject those ranges in the public guard before width dispatch.

### C2. Reverse lookup starts beyond the view

`stdlib/libs/std/core/char_extension.cj:209` and `stdlib/libs/std/core/char_extension.cj:213`, `Rune.getPreviousFromUtf8`. Z3 SAT with size 1 and index 2 reaches `arr[1]` because the loop tests only the lower bound. The checked Array access raises a bounds exception. The wrapping subtraction can also turn Int64.Min into Int64.Max. Validate the exclusive index in 1 through arr.size before subtracting and report an invalid argument.

### C3. Omitted lower bounds differ between String and Array

`stdlib/libs/std/core/string.cj:3162`, `stdlib/libs/std/core/string.cj:3200` and `stdlib/libs/std/core/string.cj:3238`, `String.[]`, compared with `stdlib/libs/std/core/array.cj:667`, `Array.normalize`. Z3 SAT for a public `Range(1, 2, 1, false, true, false)` over two ASCII bytes gives string start 1 and array start 0. The constructor at `stdlib/libs/std/core/range.cj:24` accepts this payload. Honor hasStart in every String overload or prohibit noncanonical missing bounds at construction.

### C4. Negative reservation is silently ignored

`stdlib/libs/std/core/string_builder.cj:715`, `StringBuilder.reserve`. Z3 SAT with capacity 32, end 0 and additional −1 takes the fast return. This is a policy difference from `ByteBuffer.reserve` at `stdlib/libs/std/io/byte_buffer.cj:258`. The builder has no explicit negative-input contract here. Document the no-op or reject negative counts before checking free space.

## std.io

### I1. EOF masks empty destination validation

`stdlib/libs/std/io/byte_buffer.cj:117` and `stdlib/libs/std/io/byte_buffer.cj:136`, `ByteBuffer.read`, and `stdlib/libs/std/io/buffered_input_stream.cj:70`, `BufferedInputStream.read`. Z3 SAT with destination size 0 and remaining length 0 (ByteBuffer) or availLen −1 (buffered input) returns 0 before checking the empty destination. The public comments at lines 114 and 66 respectively advertise an exception. Check the destination first or document EOF precedence consistently.

### I2. Empty readByte documentation conflicts with Option

`stdlib/libs/std/io/byte_buffer.cj:159` and `stdlib/libs/std/io/byte_buffer.cj:163`, `ByteBuffer.readByte`. Z3 SAT with remaining length 0 returns None despite the documented exception. Describe None as EOF and remove the stale throws clause.

### I3. Writing zero bytes can extend the stream

`stdlib/libs/std/io/byte_buffer.cj:183` and `stdlib/libs/std/io/byte_buffer.cj:187`, `ByteBuffer.writeRange`, called by `ByteBuffer.write` at line 178. Z3 SAT with capacity 4, logical end 1, cursor 3 after seek, remaining −2 and count 0 changes the end to 3. The local write path at line 206 also clamps the remaining length. Return before reserving or changing state on zero count if empty writes should be inert. Otherwise document the extension.

### I4. A failed downstream close skips the closed flag

`stdlib/libs/std/io/buffered_output_stream.cj:163`, `BufferedOutputStream.close`. Z3 SAT with an initially open wrapper and a throwing downstream close leaves _closed false because line 164 is skipped. If the resource still reports open, the wrapper permits another write. Define the failed-close policy. For terminal close, set the flag in a nested finally even on failure.

### I5. StringWriter direct writes bypass underlying closure

`stdlib/libs/std/io/string_writer.cj:183`, `StringWriter.ensureEnoughOutBuf`, and `stdlib/libs/std/io/string_writer.cj:393`, `StringWriter.writeln`, check only the wrapper flag. Compare `BufferedOutputStream.isOutputClosed` at `stdlib/libs/std/io/buffered_output_stream.cj:114`. Z3 SAT with _closed false, underlying resource closed, capacity 4096, position 0 and one byte to write admits buffering while the normal stream rejects writing. Use isOutputClosed on the fast paths, including the check at line 127.

### I6. Capacity arithmetic can reject a representable requested end

`stdlib/libs/std/io/byte_buffer.cj:271` and `stdlib/libs/std/io/byte_buffer.cj:293`, `ByteBuffer.reserve`, call `checkGrowSize` at line 373 with capacity as the base. Z3 SAT for capacity 1, cursor 0, remaining 0 and additional 9223372036854775807 gives required end 9223372036854775807 but chosen minimum 9223372036854775808. This is an arithmetic discrepancy independent of physical allocation feasibility. Check logical write end plus additional first and saturate optional geometric growth.

## std.regex

### R1. Full match uses the entire subject instead of the configured region

`stdlib/libs/std/regex/matcher.cj:46` and `stdlib/libs/std/regex/matcher.cj:52`, `Matcher.fullMatch`. Z3 SAT with input `ab`, region [1,2) and pattern `b` rejects before searching. For region [0,1) and pattern `ab`, span [0,2) passes. Anchor at begin and require the exact region span, with matching constrained to the region end.

### R2. Anchored match can cross the region end

`stdlib/libs/std/regex/matcher.cj:65`, `Matcher.matchStart`. Z3 SAT for subject `ab`, pattern `ab`, region [0,1) and anchored result [0,2) forwards a match beyond the end. Bound the subject region or filter the result with checkBounds.

### R3. Find-all ignores both stored bounds

`stdlib/libs/std/regex/matcher.cj:134`, `Matcher.findAll`, delegates to `Regex.findAll` on the complete input. `BytePattern.findAll` starts at zero at `stdlib/libs/std/regex/regex.cj:194`. Z3 SAT for `ab`, pattern `a`, region [1,2) yields [0,1). The comment at line 131 mentions resetting the region, yet the stored bounds are unchanged. Iterate from begin to end or explicitly reset the region and document a whole-input operation.

### R4. Byte-mode dot can produce an unsliceable span

`stdlib/libs/std/regex/regex.cj:152`, `BytePattern.next`, and `stdlib/libs/std/regex/match_data.cj:40`, `MatchData.matchString`. Z3 SAT for normal byte mode with LF semantics, pattern `a.` and input `aé` (61 C3 A9) gives [0,2) and byte 169 at end. The byte span is in bounds, but `String.[]` at `stdlib/libs/std/core/string.cj:3186` rejects the continuation boundary. Preserve byte semantics by exposing matched bytes and documenting the text conversion failure, or ensure Unicode-mode matches for text-only consumers.

### R5. Zero replacement limit has conflicting documentation

`stdlib/libs/std/regex/regex.cj:586` and `stdlib/libs/std/regex/regex.cj:595`, `Regex.replaceAll`, and `stdlib/libs/std/regex/matcher.cj:217`, `Matcher.replaceAll`. Z3 SAT with limit 0 satisfies the documented non-positive unlimited condition and takes the unchanged-input branch. For `a` replaced with `b`, the result remains `a`. Specify unlimited replacement for negative limits only.

## std.argopt

These findings concern the deprecated ArgOpt and ParserHelper path.

### A1. Short-option key extraction can split a rune

`stdlib/libs/std/argopt/arg_opt.cj:377`, `ParserHelper.doShortParser`. Z3 SAT for `-é` (2D C3 A9) gives size 3, slice end 2 and continuation byte 169 at the cut. The size guard passes, then String rejects the slice before unknown-option handling. Validate the ASCII key byte first or use rune boundaries.

### A2. A format marker becomes an option

`stdlib/libs/std/argopt/arg_opt.cj:378`, `ParserHelper.doShortParser`. Z3 SAT for format `a:` and token `-:` finds colon at index 1, hasArg false and size 2. Line 387 inserts a flag for the separator. Search parsed letter entries and exclude colon markers.

### A3. Required long value consumes another flag

`stdlib/libs/std/argopt/arg_opt.cj:365`, `ParserHelper.doLongParser`. The constructor comment at line 98 excludes dash-prefixed next values. Z3 SAT with specs `testA=`, `testB` and arguments `--testA`, `--testB` consumes index 1 with leading byte 45 as a value. Enforce the documented prefix check or specify that a required value takes precedence.

### A4. The short-option example promises keys the parser skips

`stdlib/libs/std/argopt/arg_opt.cj:386` and `stdlib/libs/std/argopt/arg_opt.cj:393`, `ParserHelper.doShortParser`. Z3 SAT for the line 86 example with format `abc:d:`, token lengths 5 for `-afoo` and `-bofo`, and final `-d` at index 3 of 4 rejects the suffixes and missing value. Lines 88–89 claim the keys are saved. Update the example to use standalone flags and supply the final value.

### A5. The long-option example promises a rejected key

`stdlib/libs/std/argopt/arg_opt.cj:358`, `ParserHelper.doLongParser`. Z3 SAT with spec `testB` and token `--testB=bar` gives split 7, hasArg false and unparsed true. The line 93 example says the key is present. Change the example to `--testB` or declare `testB=`.

## std.reflect

No source discrepancy was established in the modeled lookup, parser, arity or memo paths.

## std.deriving

No source discrepancy was established in the modeled Result creation and dispatch paths.
