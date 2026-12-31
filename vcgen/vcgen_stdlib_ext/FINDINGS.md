# Source findings

The eight original-source SAT queries below reproduce four groups of discrepancies. These checks use the production source and independent expectations. They are separate from the injected mutant results, and contribute no additional L2 hits. Paths below are relative to `stdlib/libs/std/`. No checkout was changed.

## Unix descriptor zero is rejected

- `fs/native/file_system_unix.c:1115–1119`, `CJ_FS_OpenFileInto`, reports a successful open for any nonnegative descriptor. `fs/utils.cj:22,101–103`, `isHandleValid`, uses a sentinel of −1 but requires a strictly positive descriptor.
- `fs/file.cj:677,711`, both `File.openFile` variants, copy the handle and gate success at lines 696 and 730. Both destructors `File.~init` at lines 107 and 115 gate cleanup on the same predicate. Explicit close also skips this handle at lines 415 and 429.
- Z3 finds `fd = 0, accepted = false, cleanup = false` for both 32- and 64-bit IntNative. An open can reuse descriptor zero when standard input has been closed. The code can report failure and leave the open descriptor behind. The proof concerns the shown open and cleanup paths.
- Use `fileHandle >= 0` on Unix. Exercise open and cleanup in a subprocess with descriptor zero available. Keep the Windows validity check separate.

## Custom check results change variant during decoding

- `unittest/check_result.cj:233–241`, `CustomCheckResult.serializeInternal` and `CustomCheckResult.tryToDeserialize`. The decoder declares `?DiffCheckResult` and calls `DiffCheckResult`. The ordered decoder in `CheckResult.deserialize` starts at line 35.
- With only `kind` and `custom` present, the first matching decoder accepts a custom payload but returns tag 6 (Diff) instead of 7 (Custom) in dispatch order. For example, use Assert and an empty valid PrettyText. The SAT query extracts every decoder's required keys, constructor and priority. It assumes each present value has the correct type. Re-encoding uses `diffMessage` in place of `custom`.
- Return `?CustomCheckResult` and construct `CustomCheckResult`. Test that both the variant and field names survive a round trip.

## Diagnostic slices can exceed a string or split UTF-8

- `unittest/diff/collections.cj:136–140`, `AssertPrintableMap.prepareKey`. A newline alone selects the 20-byte slice. A key consisting of one newline has byte length 1, so the exclusive end 20 exceeds the input. `runIfToStringOrPlaceholder` at line 319 passes the string through its ToString implementation.
- The same key formatter and `PrettyPrinter.pprintTrimmedValue` at `unittest/diff/collections.cj:226–228` accept 19 ASCII “a” characters followed by “€”. Z3 confirms that length 22 selects truncation and byte 20 is 0x82, a continuation byte. In both places the end cuts through the euro sign.
- `core/string.cj:3161`, `String.[]`, rejects these endpoints at lines 3179–3180 and 3186–3187, respectively. The formatter may throw while reporting a test difference.
- Replace newlines separately. Clamp the byte count to the available length, retreat to a code point boundary, and add the ellipsis only on actual truncation. Test both strings in the formatter.

## A zero-bit shift merges the halves of UInt128

- `net/uint128.cj:33–40,46–53`, `UInt128.checkedShl` and `UInt128.checkedShr`, use a cross-word shift of `64 - shiftcount`. `overflow/wrapping_op.cj:393–406`, `UInt64.wrappingShl` and `UInt64.wrappingShr`, reduce 64 to zero by masking the count with 63.
- With count 0, shifting (hi, lo) = (0, 1) left produces (1, 1). Shifting (1, 0) right produces (1, 1). Z3 confirms that each changed half equals 1 instead of 0. These helpers were inspected as dependencies and have no new anchors. All-ones receivers used by the IPv6 mask routines hide this discrepancy.
- Return `this` immediately at count zero in both functions. Include unequal halves at counts 0, 1, 63, 64, 127 and test rejection at 128.

## Scope

No additional discrepancy was confirmed in the other packages. The source-derived regression checks can preserve an existing defect. For example, the destructor model checks the dispatch and reset **under the shipped handle predicate**. The separate cross-file check above asks whether that predicate accepts every successful Unix open.
