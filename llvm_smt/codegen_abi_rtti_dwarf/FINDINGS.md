# Codegen ABI, RTTI, exception and debug checks

The clearest discrepancies are a byte-versus-bit error in debug alignment and three different descriptions of one enum constructor. C interop probes also expose differences in LLVM signatures. No binary call failure was established.

## Reproduction and coverage

```sh
export TMPDIR=/root/cj_build/.tmp_work
python3 /tmp/wave24_codex_formal/codegen_abi_rtti_dwarf/run.py
```

The run uses Python 3.10+, z3-solver, llvm-objdump and, when installed, llvm-dwarfdump. It reads the checkout at `/root/cj_build/wt_010_cjcj` or `CJCJ_ROOT`. The source snapshot is `b95b8ae0e8b6bfb694856bd3b7fbf73b275d6863`. Source locations below are relative to this checkout. Fixture locations are relative to the suite.

The 50 production files contain 104 anchored declarations and 228 checked lines. Of those files, 33 were absent from the existing `cjcj` entries in `/root/cj_build/cjcj-formal/**/anchors.json` at assessment time. The other 17 provide shared implementation details. Each manifest entry records this baseline and names the associated model group.

`models.py` checks that each premise is satisfiable before looking for a counterexample. The expected results are 64 UNSAT negations and 17 SAT violations. The latter include 12 deliberately broken rules, three boundary cases and two observed metadata discrepancies. Unexpected solver answers, source drift or changed fixture expectations fail the run. A successful run means the documented discrepancies are reproducible.

`evidence.py` reads the existing `probe/abi.cj`, `probe/abi.c` examples through their saved target artifacts. The actual inputs to replay are the three targets' `m.ll`, `c.ll`, `abi.o`, the Win64 `abi.s` and the new `nested/nested.ll`. The original snapshots are pre-existing evidence with no independently verified build provenance. The additional nested fixture was compiled here using the checkout's release cjc, the probe SDK, `-g --output-type=obj --save-temps . nested.cj -o nested.o` and `llvm-dis nested.bc -o nested.ll` from the nested directory. Keep these fixture directories beside the Python files. The runner is offline and does not rebuild the compiler.

## Reproduced layout discrepancies

### 1. Debug metadata understates record alignment

`packages/codegen/src/DIBuilder.cj:1345` converts the size to bits. Lines `DIBuilder.cj:1346` and `DIBuilder.cj:1349` forward the byte alignment unchanged to the bit-valued argument at `DIBuilder.cj:1914` and `DIBuilder.cj:1916`. Members use the enclosing record alignment at `DIBuilder.cj:1377` and `DIBuilder.cj:1390`, with bit-valued arguments at `DIBuilder.cj:2116` and `DIBuilder.cj:2122`. Tuple members follow the same pattern at `DIBuilder.cj:994` and `DIBuilder.cj:1003`.

* `probe/x86_64-unknown-linux-gnu/m.ll:91` gives Mixed a size of 16 bytes and alignment of 8 bytes. Line 3501 reports 128 size bits and **8 alignment bits**. The expected alignment is 64 bits. Lines 3503 and 3506 also show identical alignments for differently sized fields.
* `nested/nested.ll:8`, `nested/nested.ll:26` and `nested/nested.ll:53` show an aligned wrapper, a 32-byte record, 16-byte alignment and offsets 0 and 16. Lines 847 and 852 report alignment 16 in bits. The size and second field offset are correct at 256 and 128 bits.

Convert alignment at the debug API boundary and derive member alignment from the member's effective layout, taking packing into account. Structural DWARF verification accepts these objects, so a unit check remains necessary.

### 2. Packed enum constructor size and related type diverge

For `Payload.A(UInt8, Int64)` in `probe/abi.cj:22`, the four-byte tag and nine payload bytes occupy 13 bytes. The three descriptions in `probe/x86_64-unknown-linux-gnu/m.ll` differ.

| Description | Size in bytes | Field offsets in bytes | Lines |
|---|---:|---|---|
| Parent byte storage and constructor debug view | 13 | 0, 4, 5 | 21, 95, 3746, 3748–3750 |
| Constructor TypeInfo | 0 | 0, 4, 5 | 96–97 |
| Constructor RelatedType, naturally laid out | 16 | 0, 4, 8 | 22, 2466 |

`packages/codegen/src/ArenaCGTypeLayouts.cj:277`, `ArenaCGTypeLayouts.cj:315` and `ArenaCGTypeLayouts.cj:317` select byte storage. `ArenaCGTypeLayouts.cj:998` and `ArenaCGTypeLayouts.cj:1002` accumulate packed offsets. `packages/codegen/src/EnumCtorTIOrTTGenerator.cj:10` initializes size to zero. Lines `EnumCtorTIOrTTGenerator.cj:356` through `EnumCtorTIOrTTGenerator.cj:360` only assign the computed non-reference size for Android ARM32. Line 152 emits that size, while lines 146 and 171 attach an ordinary LLVM struct.

The access path at `packages/codegen/src/IRBuilderAggregate.cj:611` and `IRBuilderAggregate.cj:613` uses the packed offsets. The suite establishes disagreement among representations. Whether zero serves as a runtime sentinel needs confirmation before changing this ABI. Consumers should use one explicit storage contract.

## Target ABI observations

The comparison checks eight functions per target, including declarations, calls, scalar extension, mixed register banks and exhaustion. Clang references are the corresponding saved C definitions.

| Target and input | Observed difference | Source and fixture evidence |
|---|---|---|
| SysV x86_64, packed 9-byte record | Cangjie passes byval with align 1. Clang uses align 8. Both use sret align 1. | `packages/codegen/src/ArenaCGCFunctionType.cj:232` and `ArenaCGCFunctionType.cj:548`, `packages/codegen/src/IRAttribute.cj:438`. See `probe/x86_64-unknown-linux-gnu/m.ll:1130`, `m.ll:1318` and `c.ll:60`. |
| AAPCS64, three bytes | The Cangjie return carrier is i64. Clang returns i24. Both arguments use i64. | `packages/codegen/src/ArenaCGCFunctionType.cj:423` and `ArenaCGCFunctionType.cj:436`. See `probe/aarch64-unknown-linux-gnu/m.ll:1316` and `c.ll:37`. |
| AAPCS64, three doubles | Cangjie returns an array and Clang a struct. The array arguments differ in Clang's additional alignstack(8). Both classify as homogeneous floating-point aggregates. | `packages/codegen/src/ArenaCGCFunctionType.cj:239`, `ArenaCGCFunctionType.cj:241` and `ArenaCGCFunctionType.cj:421`. See `probe/aarch64-unknown-linux-gnu/m.ll:1314` and `c.ll:27`. |
| Win64, indirect copies | Several LLVM temporaries promise only 8-byte alignment. All seven sampled frame offsets are multiples of 16. An 8-byte promise alone cannot guarantee the [Microsoft x64 temporary alignment rule](https://learn.microsoft.com/en-us/cpp/build/x64-calling-convention?view=msvc-170#parameter-passing). | `packages/codegen/src/ArenaCGCFunctionType.cj:319`, `packages/codegen/src/IRBuilderMemory.cj:85` and `IRBuilderMemory.cj:88`. See `probe/x86_64-w64-mingw32/m.ll:970`, `m.ll:996`, `abi.s:1890`, `abi.s:1977` and `abi.s:2027`. |

The AArch64 narrow result preserves the meaningful low bytes under the little-endian model. The [AAPCS64 specification](https://github.com/ARM-software/abi-aa/blob/main/aapcs64/aapcs64.rst) describes the register convention. Different LLVM spellings alone do not establish a machine-level fault. No Windows or AArch64 executable was run.

## Other checks and limits

* The finite comparison covers 8,400 ordered records of one to four scalar leaves, natural, packed or aligned to 16 bytes. It checks register classes against per-byte ownership. It excludes arbitrary vectors, x87, bitfields, varargs, nontrivial C++ objects and full platform stack placement. The internal small-record convention is modeled separately from C interop.
* The checked 64-bit layouts are TypeInfo 96 bytes, TypeTemplate 64, ExtensionDef 40 and the version-one class extension 24. ExtensionData is represented by TypeInfo slot 15 at byte 72, its pointer table and ExtensionDef records. Slot 16 at byte 80 carries the MTable descriptor. Method and outer-type halves, inline bitmap tagging, retention, owner conflicts and linkage metadata round trips are checked.
* `packages/codegen/src/ArenaCGTypeInfos.cj:253` places VArray length into the i16 field at `packages/codegen/src/CGCommonDef.cj:218`. The comparison at `packages/codegen/src/InterfaceExtensionDef.cj:297` and `InterfaceExtensionDef.cj:298` also uses i16. Lengths 0 and 65,536 then coincide. This is a conditional narrowing witness. Frontend reachability was not established.
* Each module has 17 invokes. Checks include [LLVM landing-pad ordering](https://llvm.org/docs/LangRef.html#landingpad-instruction), personality, catch type or cleanup, matching resume token and exclusive unwind predecessors. The two Linux objects supply eight ELF LSDAs. The decoder checks ULEB intervals, function bounds, single-filter actions, typed relocations and counts of covered machine calls. At `probe/x86_64-unknown-linux-gnu/abi.s:4053` through line 4056 one range covers two calls. The checker compares counts per function and action kind. It does not prove exact target identity, full unwinder behavior or Windows SEH.
* Debug checks cover compile units, lexical ancestry, function ownership of locations, local argument numbers and selected field extents. The external DWARF verifier passed all three objects. The JS shim returns success unconditionally at `packages/codegen/src/LLVMTextShim.cj:3129`, so its status cannot replace native verification.
* Proofs apply to the modeled transitions, assumptions and bounds. Source checks detect drift in selected expressions. They do not constitute translation validation of every line in the anchored files.

