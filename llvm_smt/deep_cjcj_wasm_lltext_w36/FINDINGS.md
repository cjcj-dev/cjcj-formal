# Wave 36 source findings

Target `CJCJ_ROOT`. All paths below are relative to that checkout. Each row gives a concrete Z3 SAT witness and a recommended fix. Run `python3 counterexamples.py` to replay the 39 witnesses. These queries use the unmodified source and are separate from the 255 negative controls.

The first tables describe inconsistent output or state under the indicated operations. The boundary tables identify missing checks and caller obligations, including malformed CHIR and direct use of low-level builder APIs. A SAT result establishes the stated model input and violation. It does not establish that every input can arise in a normal compilation. For arithmetic outside the declared width, the reported low bits illustrate loss of representability. Checked arithmetic may raise an exception before producing those bits.

## wasmemit

### Emission and retained state

| ID | Source and symbol | Concrete Z3 SAT counterexample | Recommended fix |
|---|---|---|---|
| W01 | `packages/wasmemit/src/WasmBinary.cj:389` and `:451`, `WasmModuleBuilder.finish`. See `packages/wasmemit/src/ChirToWasm.cj:1001`, `ChirWasmEmitter.internStringData` | A first active segment of 1,047,553 bytes at 1,024 ends at 1,048,577 exclusive. The default 16 pages provide 1,048,576 bytes. Instantiation fails before the allocator can grow memory. | Compute the maximum exclusive segment end in a wider type. Raise the initial page count to cover it or reject an excessive module before serialization. |
| W09a, W09b | `packages/wasmemit/src/ChirToWasm.cj:200`, `ChirWasmEmitter.tableSlotOf` and `:1081`, `ChirWasmEmitter.emitFunctionBody` | Both lookups miss. Returned slot 0 is out of range with zero slots. With one unrelated entry at 0, the same return aliases it. The first declaration pass skips bodies without a root at line 313. | Return an explicit lookup failure, record a diagnostic, and ensure a table exists for emitted indirect calls. |
| W13 | `packages/wasmemit/src/WasmBinary.cj:271`, `WasmModuleBuilder.internType` | Intern a one-parameter signature with byte 127 (i32), then change the retained array element to 126 (i64). The key still names i32 while the stored array now describes i64. This requires mutation through the caller's array alias. | Copy parameter and result arrays when interning or require immutable storage. |

### Builder and malformed-input boundaries

| ID | Source and symbol | Concrete Z3 SAT counterexample | Recommended fix |
|---|---|---|---|
| W02 | `packages/wasmemit/src/WasmBinary.cj:389` and `:390`, `WasmModuleBuilder.finish` | Setting initial pages to 1 and maximum to 0 emits reversed limits. | Check minimum ≤ maximum and the memory32 limit. |
| W03a, W03b | `packages/wasmemit/src/WasmBinary.cj:322` and `:323`, `WasmModuleBuilder.addData` | At cursor 1024, alignment 3 returns 1024, remainder 1. Alignment 0 underflows the subtraction by 1. | Reject zero and non-powers of two before constructing the mask. |
| W04a–c | `packages/wasmemit/src/WasmBinary.cj:332`, `WasmModuleBuilder.currentDataEnd` and `:323`, `:326`, `WasmModuleBuilder.addData` | Cursor 4,294,967,288 plus 15 gives 4,294,967,303. Rounding to 16 or appending 8 bytes at alignment 1 gives an end with low 32 bits zero. | Check padded and final ends using UInt64 before changing the segment list or narrowing. |
| W05 | `packages/wasmemit/src/WasmBinary.cj:40`, `ByteBuf.u32(Int64)`, used at `:89` by `ByteBuf.section` and `:194` by `WasmFuncBuilder.encode` | A length of 4,294,967,296 has low 32 bits zero. The same width boundary applies to vector sizes and index casts at lines 270, 280, 287–288, 294 and 316. | Range-check lengths, counts and sums before conversion. Reject negative lengths too. |
| W06 | `packages/wasmemit/src/WasmBinary.cj:108`, `WasmFuncBuilder.addLocal` | Parameter count 4,294,967,295 plus one prior local needs 33 bits. Low index 0 aliases a parameter. | Bound combined arity and local count before allocation. Check local run counts at line 181 too. |
| W07 | `packages/wasmemit/src/WasmBinary.cj:280`, `WasmModuleBuilder.addImportFunc` and `:287`, `WasmModuleBuilder.addFunc` | Define the first function at 0, then import one function. The import gets 0 and the definition moves to 1. This violates the documented imports-first contract at line 276. | Freeze imports on first definition or relocate recorded references. |
| W08a, W08b | `packages/wasmemit/src/WasmBinary.cj:300` and `:301`, `WasmModuleBuilder.setGlobalI32` | Index 0 with no globals indexes past the list. With an i64 global initialized to 7, reconstruction keeps the kind but resets its i64 initializer to 0. | Validate both index and i32 type before replacement. |
| W10 | `packages/wasmemit/src/ChirToWasm.cj:1177`, `ChirWasmEmitter.blockTargetIndex` | With one block at index 0, a missing target also returns 0 and redirects control to entry. | Diagnose missing successors before constructing the dispatcher. |
| W11a–e | `packages/wasmemit/src/WasmBinary.cj:137` `WasmFuncBuilder.localGet`, `:129` `WasmFuncBuilder.call`, `:131` `WasmFuncBuilder.callIndirect`, `:317` `WasmModuleBuilder.addTableFunc`, `:308` `WasmModuleBuilder.addExport` | Each API accepts index 1 in a space containing only index 0. The export example uses a fresh nonreserved function name. Local setters, global accessors and return calls at lines 133 and 138–141 likewise rely on the caller. | Validate operands against final local, function, type, table and export spaces. Allow forward references until finalization. |
| W12 | `packages/wasmemit/src/WasmBinary.cj:115` `WasmFuncBuilder.block` and `:192` `WasmFuncBuilder.encode` | Start at depth 1, emit a block and omit its end. The single automatic end leaves depth 1. Raw else, end and branch methods at lines 118–126 also assume well-formed nesting. | Track frames, else state and branch depth, or validate the complete instruction stream before serialization. |
| W14 | `packages/wasmemit/src/ChirToWasm.cj:1018` and `:1020`, `ChirWasmEmitter.emitFunctionBody` | CHIR root arity 1 and signature arity 0 map the first parameter to nonexistent parameter slot 0. | Compare the root arity with the lowered signature and diagnose disagreement. |

## lltext

### Printing and retained state

| ID | Source and symbol | Concrete Z3 SAT counterexample | Recommended fix |
|---|---|---|---|
| L01 | `packages/lltext/src/Printer.cj:705`, `LLPrinter.NameAnonymousGlobals` and `packages/lltext/src/Model.cj:225`, `LLSymtab.Add` | Add an anonymous global to an empty module and print. The printer assigns `.lltext.unnamed.0` without registering it. Adding a global of that name at Model.cj:630 succeeds unchanged. The next print has two identical global names. | Use `LLModule.Rename` or keep generated names in a printer-local map without mutating the module. |
| L02 | `packages/lltext/src/Printer.cj:348`, `LLPrinter.Attachments` | A registered kind named `0foo` begins with byte 48. Raw `!0foo` starts like a numbered node. `LLPrinter.EscapeMDName` at line 664 already handles this for named metadata. | Pass attachment kind names through the same escaping function. |
| L04 | `packages/lltext/src/Printer.cj:751`, `LLPrinter.Run` | Module assembly `a\n\nb` has three lines but only two survive splitting. | Preserve interior empty lines when emitting module assembly. |
| L05 | `packages/lltext/src/Context.cj:461` and `:465`, `LLContext.DINode` | For tag T, one raw field k with text `x|q=y` and two fields k=x, q=y produce the same intern key `T|k=x|q=y`. This demonstrates an API-level collision for arbitrary raw field text. Reachability from well-formed debug records is unproven. | Use structured keys with a value-kind tag and length-delimited fields. |

### Layout and input boundaries

| ID | Source and symbol | Concrete Z3 SAT counterexample | Recommended fix |
|---|---|---|---|
| L03a, L03b | `packages/lltext/src/Printer.cj:746` and `:749`, `LLPrinter.Run` | Raw input `x"y` produces `target datalayout = "x"y"` or `target triple = "x"y"`. Both break quoting. | Reject invalid target strings and escape permitted text before insertion. |
| L06a, L06b | `packages/lltext/src/Layout.cj:93`, `LLLayout.AlignTo` | Value 8 and alignment 0 divide by zero. Value 18,446,744,073,709,551,608 and alignment 8 are already aligned, but the first addition reaches 2^64 before subtraction. | Require positive alignment and compute checked padding from the remainder. |
| L07a, L07b | `packages/lltext/src/Layout.cj:59` and `:60`, `LLLayout.ParseNumber` | `3x2` skips byte 120 and parses as 32. Prefix 1,844,674,407,370,955,161 followed by 6 reaches 2^64. | Reject nondigits and check the accumulator before each decimal step. |
| L08 | `packages/lltext/src/Layout.cj:36`, `LLLayout.init` | Malformed `p:7:8` yields a zero-byte pointer because 7 divided by 8 truncates to 0. | Require a positive, supported byte-multiple width and validate alignment fields. |
| L09a, L09b | `packages/lltext/src/Layout.cj:77`, `LLLayout.SizeBits` and `:85`, `LLLayout.StoreSize` | 2^61 elements of one byte require 2^64 bits. The low word is 0. A bit count of 2^64 − 1 plus the ceiling bias 7 has low word 6. | Check size products and sums, including vector and struct sizes. Use quotient plus remainder for ceiling division. |
| L10 | `packages/lltext/src/Layout.cj:160` and `:166`, `LLLayout.ElementAt` | Zero fields return index 0, which has no corresponding element. The scan also lacks a check for an offset past the record. | Reject empty records and out-of-extent offsets or return an optional index. |
| L11 | `packages/lltext/src/Printer.cj:518`, `LLPrinter.AlignText`, with analogous guards in `LLPrinter.GVar` at line 374 and `LLPrinter.Function` at line 419 | A caller-supplied alignment 3 prints `align 3` even though 3 is not a power of two. | Validate nonzero alignments before printing and reserve zero for omitted alignment. |
| L12 | `packages/lltext/src/Printer.cj:665`, `LLPrinter.EscapeMDName` and `:722`, `LLPrinter.Run` | An empty named metadata name passes through unchanged, giving bare `!` before the assignment. | Reject empty names when adding named metadata. |

No discrepancy was found in the modeled canonical integer codecs, float bit transport, emitted section ordering, or the checked helper nesting traces. Start and DataCount are absent from this emitter. Their absence is permitted for the modeled module forms.
