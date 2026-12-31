# deep_cjcj_llvm_backend findings

Source: cjcj-llvm `ec186bcc40e2f5428cfcdce14e279ccca4b73b9c`. Paths are relative to `llvm/`.
Counterexamples come from `probe_findings.py`, which checks the quoted source lines and then solves hand-transcribed
arithmetic. None was reproduced by compiling a Cangjie program. "Latent" means the source does not
enforce the precondition at that point and no reaching input was found.

| # | Location | Symbol | Status |
|---|---|---|---|
| F1 | `lib/Target/X86/CangjieX86MCInstLower.cpp:196` | `X86AsmPrinter::emitStackGrow` | latent |
| F2 | `lib/CodeGen/CJMetadata.cpp:467` | `splitStr` | UB; appears reachable from long digit runs in symbol names |
| F3 | `lib/Target/X86/CangjieX86MCInstLower.cpp:630` | `X86AsmPrinter::extendStackAndInsertFFIInfoForJmp` | latent (needs a frame of 2 GiB or more) |
| F4 | `lib/Target/AArch64/AArch64InstrInfo.cpp:134` and `CangjieAArch64AsmPrinter.cpp:311` | `getCangjieSpecificCallInstSizeInBytes` / FFI stub emitter | latent (needs metadata of 2^32 or more) |
| F5 | `lib/CodeGen/StackMaps.cpp:1562` | `setPrologueInfo` | latent |

## F1: unwind size can wrap to about 4 GiB
`AllocaSize` is rounded up by 8 (line 191), then `unsigned NumBytes = FrameSize - AllocaSize` is tested with `> 0`.
If nothing beyond the callee saves was reserved and `StackSize + 8` is not 16-byte aligned, the difference is -8.
**SAT:** `StackSize=16, NumBytes-CalleeSave=0` gives `AllocaSize=32` and `NumBytes=0xfffffff8`, so an `add rsp` with that immediate is emitted.
Fix: assert or check `FrameSize >= AllocaSize` before the subtraction. The precondition at line 180 is also assert-only.

## F2: `atoi` on an unbounded digit run
The loop collects every consecutive digit, then calls `atoi`, whose behaviour is undefined when the value exceeds `INT_MAX`.
**SAT:** decimal `4294967297` has low 32 bits `1`, the value glibc is expected to return. It passes both the zero and the remaining-length checks, so the string is split at the wrong place.
From reading the code, the pieces still concatenate to the original text, so the expected effect is worse compression, not a corrupted name.
Fix: use `StringRef::getAsInteger` and treat overflow like an over-long identifier.

## F3: x86 FFI frame size is sign-extended
`MOV64mi32` sign-extends its 32-bit immediate, while `CallFrameSize` is `unsigned`. AArch64 rebuilds the value zero-extended.
**SAT:** `CallFrameSize=0x80000000` stores `0xffffffff80000000`.

## F4: AArch64 size estimate and emitter read different widths
The size estimate tests the 64-bit metadata value (`> 0xffff` adds 4 bytes). The emitter first narrows it to `unsigned` and tests the high half.
**SAT:** metadata `0x100000000`: the estimate includes a MOVK, the emitter sees `0` and emits none.
The metadata presence check at lines 308-310 is also assert-only.

## F5: callee-save offset division has no remainder check
`CS.second / Data.SlotSize` truncates. `calculateStackSlots` rejects misaligned offsets, this path does not.
**SAT:** offset `-12` with 8-byte slots is recorded as slot `1`, which decodes to magnitude `8`.

## Scope of the theorems
- `cxxvc.py` parses the listed function bodies and either executes them symbolically or evaluates extracted expressions. Mutants edit the extracted source text.
- It is a custom C++ subset, not Clang; calls it does not model are free variables.
- Some theorems carry range limits, visible in `models_*.py`. Examples: `slots_raw31_index_in_vector` covers frames up to 64 KiB, and `enc_bitvec_exact_width` covers widths 65-260.
- `enc_write_read_roundtrip` is solved as 64 cases, each with its own 5000 ms timeout.
- 9 of the anchored functions are also anchored by `llvm_cangjie_upstream_passes`. Models on the same clause as that suite were removed; the rest check other properties of those functions. This comparison used anchor clauses, not that suite's formulas.
