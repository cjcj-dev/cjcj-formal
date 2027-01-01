# Wasm translation findings

**No wasm32-js lowering discrepancy was found in the checked scope.** The unmodified compiler produced 67 UNSAT counterexample queries. All 34 independently assembled LLVM mutants produced SAT witnesses.

| Check | Result |
|---|---|
| Optimized CHIR to finalized LLVM, distinct public functions | 63 / 63 UNSAT |
| Raw CHIR to finalized LLVM, additional closure checks | 3 / 3 UNSAT |
| Specialized HashMap.contains, bounded map state | 1 / 1 UNSAT |
| Planted LLVM changes | 34 / 34 SAT |

The recorded build used Cangjie Compiler `1.2.0-alpha.20260721165458 (cjcj)` and LLVM 23.1.8. The driver reports an x86-64 host. All three compilations explicitly selected `wasm32-js`. The emitted module has triple `wasm32-unknown-unknown` and data layout `e-m:e-p:32:32-p10:8:8-p20:8:8-i64:64-n32:64-S128-ni:1:10:20`. [report.json](report.json) records the compiler digest, commands, layouts, paths, hashes, verdicts and models.

## Target-specific observations

* `IntNative` and `UIntNative` lower to i32. Both i64 arithmetic and eight-byte i64 alignment remain intact.
* `String` occupies 12 bytes with the data pointer at offset 0, start at 4 and byte length at 8. In `Label`, the nested String starts at 4 and the following Int32 at 16.
* The class payload begins after two four-byte pointer units. The map slot array also has an eight-byte array header. Its first slot begins 16 bytes from the object base.
* `Option<Int64>` places its payload at offset 8. `Option<Object>` uses a null 32-bit reference for None.

## Example negative control

Changing the native shift guard from 32 to 64 lets a count of 32 reach an i32 arithmetic shift. The reference raises ArithmeticException. The edited target produces poison. Replay [native_guard.smt2](smt2/controls/native_guard.smt2) to inspect the witness. The original [wordIndex.smt2](smt2/llvm/wordIndex.smt2) is UNSAT.

The [scope and assumptions](README.md#library-boundary) matter for interpreting these results. In particular, the map implementation check covers a bounded stable table. Several caller checks share deterministic runtime contracts. The results apply to this corpus and compiler build.
