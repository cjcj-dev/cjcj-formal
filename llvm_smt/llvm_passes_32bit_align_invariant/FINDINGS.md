# Wave 32D: llvm_passes alignment on 32-bit targets

## Status at v0.0.10

Checked against cjcj `cc2b1bf7f3` with `--strict`: 39 of 39 negative controls rejected, 0 open.

- The `CJBarrierOpt.cpp` defect is fixed: copies use `getBarrierCopyAlign`, which returns 8 only on
  64-bit targets. `KNOWN_OPEN` is empty.
- `replaceWithAlloca` raises the alloca to at least `ObjectHeadSize` and reduces the alignment used for
  the payload. The proof requires both.

## Original audit (before the fixes)

Line numbers and results below refer to the revision audited at the time.

Audited tree: `/root/cj_build/wt_010_int_cjcj` at `fbaf9bd5c7`. Nothing in it was modified.

### Open defect: `CJBarrierOpt.cpp` hardcodes `Align(8)`

`createStoreOrMems` (lines 91-92 and 98-99) lowers struct barriers to `memcpy` and
array-copy barriers to `memmove`, with `Align(8)` on both operands. Neither the function
nor its caller `replaceBarrier` checks the target.

- x86_64: sound. An aggregate that holds a reference has ABI alignment 8, so its offsets
  are multiples of 8 (proved).
- wasm32: unsound. The same aggregate has ABI alignment 4. `ArenaMethodKey.name` is a
  12-byte `String` at +4, and element 1 of an `Array<String>` is at +28. Z3 gives a
  concrete misaligned address for each.

An overstated alignment is undefined behaviour in LLVM IR: later passes may fold low
address bits or widen accesses. Wasm itself tolerates misaligned accesses. This suite works
on source and a model; it did not compile a program that miscompiles.

Suggested fix: derive each operand's alignment from its pointer, as `getAccessAlign` in
`CJPartialEscapeAnalysis.cpp` does on Wasm (`commonAlignment(AI->getAlign(), Off)`, else
`getKnownAlignment`). Then remove the entry from `KNOWN_OPEN` in `run.py`.

### Conditional: two memsets in `CJGCLiveAnalysis.cpp`

`initializeAlloca` (839) and `insertInitializerAfterLifetime` (858) use `Align(8)` on
struct allocas, which are only 4-aligned by default on wasm32. They are sound only if
`insertStackCheck` in `CJSpecificOpt` raised the alloca first. The audit checks that the
raise exists and runs before `CJRewriteStatepoint`. It does not check that every alloca is
covered: `insertStackCheck` skips JIT mode and `gc-leaf-function` functions, and only visits
the entry block. `AI->getAlign()` would remove the dependency. These are printed on every
run but do not fail `--strict`, which covers non-alloca pointers as requested.

### Justified uses of 8

| Site | Reason |
|---|---|
| `typeInfoPtrLoad`, `storeSyncField`, `replaceCangjieLeafCall` | reached only through a 64-bit x86_64/AArch64 guard |
| TIGOT cell and its load/store; 8-byte `PtrSize` constants in `CJSpecificOpt` | 64-bit-only pass; the cell global is itself 8-aligned |
| `getAccessAlign` returning 8 | non-Wasm branch. ARM32 also takes it and is not modelled here |
| `setAlignment(Align(8))` on allocas, `ObjAlign` | raises the alignment of its own storage |
| `commonAlignment(Align(8), HeaderSize)` | reduced from an 8-aligned object start |

Guards are re-read from the source on each run, and every caller chain of the leaf helpers is
followed to the guarded function. Removing a guard, or calling a helper from outside it, turns
its sites into findings.

### What is proved

For wasm32 and x86_64, over symbolic base, offset and power-of-two alignments:

- `op <= commonAlignment(BA, off)` is sufficient and necessary for the access to be aligned.
- Eight emission rules satisfy it: aggregate memcpy, `Array<String>` memmove,
  `ArenaMethodKey.name`, barrier-split chunks, payload memset, PEA memset, stack memset and
  reference load/store. Nine source expressions are bound to these rules; if one changes,
  the run fails.

Limits: the proofs cover the rules, not each C++ call site. The other scanned calls are
classified by text as derived, literal or unresolved (`--inventory` lists them). Rules assume
heap objects start 8-aligned.

`packages/codegen` coverage is narrow: a text scan for a literal `8u32` passed to
`LLVMSetAlignment`, `LLVMBuildMem*` or `CreateMem*`, which finds none. Pointer-width
assumptions there are not checked. Two other uses of 8 were seen but not classified: the
`align = 8u64` byval defaults in `IRAttribute.cj:410,415` and
`alignStacks.add((index, 8u64))` in `ArenaCGCFunctionType.cj:241`.

### Negative controls

39 mutants, all killed: 16 alignment and 3 pointer-width mutants in Z3, and 20 source
mutants applied to in-memory copies.

### Running

```
python3 run.py             # exit 0 now; fails on proofs, drift or a new finding
python3 run.py --strict    # exit 1 now, until CJBarrierOpt.cpp is fixed
CJCJ_ROOT=/path/to/cjcj python3 run.py
```

On a scratch copy with the four `CJBarrierOpt.cpp` alignments changed to `Align(1)`,
`--strict` exits 0. With `Align(8)` put into `CJBarrierSplit.cpp`, the default mode exits 1.
