# Wave 31 external translation validation

The suite checks 77 new public functions on x86-64 Linux. All 77 have separate raw-to-optimized CHIR and optimized-CHIR-to-LLVM obligations. An additional 11 obligations check the loops after LLVM promotes stack slots to SSA. The 59 functions in the original `chir_alive2_tv` corpus and these 77 have disjoint names, giving **136 distinct functions**. This runner executes Wave 31 only. It does not count methods, constructors, multiple stages or mutants as new functions.

## Run

From any working directory, with Python 3.10+ and the Z3 executable on PATH, run

```sh
python3 /tmp/wave31_formal/chir_alive2_tv_v2/run.py
python3 /tmp/wave31_formal/chir_alive2_tv_v2/run.py --live
python3 -S /tmp/wave31_formal/chir_alive2_tv_v2/run.py --offline
```

* The default selects live mode when the compiler exists and offline otherwise. An explicit `--live` requires the compiler. A failed live build never falls back to saved results.
* Live mode also needs the Python `z3-solver` package and the SDK's `llvm-as` and `opt`. It defaults to `CANGJIE_HOME=/tmp/final_stack_v5/sdk/cangjie` and `$CANGJIE_HOME/bin/cjc`. Set `CJC` to an absolute path to select another compatible compiler. The runner supplies the SDK library paths to its subprocesses. It builds in a fresh temporary directory, checks the compiler hash before and after the builds, and replaces the generated `artifacts/`, `smt2/`, `report.json` and `FINDINGS.md` in this directory. There is no compiler patch, installation, wrapper or dependency on the v1 working tree.
* Offline mode (also `--replay`) uses the Python standard library and the Z3 CLI. It works in a read-only checkout without the SDK or z3py. A minimal replay copy contains `run.py`, `controls.py`, `wave.cj`, `report.json` and `smt2/`. This mode checks source, mutation and query hashes and derives the expected file set and solver outcomes independently of recorded results. It replays the files in batches via `z3 -in`, with an SMT `reset` between each pair of files. No previous SAT/UNSAT answer counts as a replay.
* Nonzero exit means a missing or changed input, unsupported operation, compiler or solver error, inconclusive result, real counterexample or missed mutation. Check the first error and [FINDINGS.md](FINDINGS.md). Wall time depends on host load. The runner reports its elapsed time.

To inspect individual results from this directory, run

```sh
z3 smt2/chir/phaseScore.smt2
z3 smt2/llvm/tryTwice.smt2
z3 smt2/ssa/coupled.smt2
z3 smt2/controls/phi_backedge.smt2
z3 smt2/controls/shift_guard.smt2
python3 -B -m unittest -v test_tv
```

The first three queries should return UNSAT. The two planted bugs should return SAT with models. The regression tests use z3py and the saved artifacts. They also exercise incomplete exploration, incorrect exception classes, caught division by zero, unknown instructions and corrupted offline inventories.

## What is checked

| Area | Examples | Evidence |
|---|---|---|
| Counted loops | `steps`, `coupled`, `innerCount`, `stopBit` | Signed and unsigned bounds, strides, early exits, nested and simultaneous recurrences. The 11 promoted functions contain 30 phi nodes. |
| Pattern matching | `phaseScore`, `sigScale`, `optPair`, `nicheTwo` | Branch chains and switches, associated values, Boolean Option tags and nullable references. |
| Generic calls | `duoMin`, `cellClamp`, `duoCell` | 12 callers with 18 raw calls to local generic method bodies. The optimized callers contain inlined selections and field accesses. |
| Exceptions | `tryPath`, `tryTwice`, `tryEscape`, `tryReturn` | Nine functions with real exception handlers. The validator follows normal and exceptional successors, subtype tests, rethrows, return slots and cleanup. |
| Integer operations | `crossShift`, `divTest`, `remBias`, `checkedQuot`, `checkedDelta` | Count width, negative and excessive shifts, division by zero, signed minimum divided by −1, signed remainder, overflow and narrowing. |
| Projections | `tupleDeep`, `bundleSum`, `recordPack` | Nested field paths, byte offsets, padding, alignment and signed extension. |

[generate.py](generate.py) compiles the same source three times with the wrapping policy and explicit checked annotations in [wave.cj](wave.cj). It reads `-O0 --emit-chir=raw` and `-O2 --emit-chir=opt` CR01 binaries, then the `0_FinalizedIR` dump from a separate `-O2 --dump-ir` invocation. The lowering check spans all intervening passes. It does not isolate a particular pass. The SDK's `opt -passes=mem2reg` supplies the additional SSA target. The runner checks package, phase, inventory, mangled symbols, signatures, type definitions and ABI layouts. Source text supplies the inventory and line numbers only.

[wire.py](wire.py) extends the v1 `chir_alive2_tv` CR01 reader with element paths, exception types and unit/null literals. [chir.py](chir.py) uses SSA IDs, actual return slots, path-local memory and call continuations. [llvm_ir.py](llvm_ir.py) adapts the v1 `chir_to_llvm_tv` LLVM interpreter and layout primitives. The interpreter follows the emitted CFG and selects phi inputs simultaneously from the predecessor state. Arithmetic and overflow exception helpers are modeled as nonreturning throws. An invoke transfers to its actual unwind destination. The two interpreters share an [input relation](abi.py), bit-vector primitives and a trace representation.

### Reading the proof

[proof.py](proof.py) emits one quantifier-free bit-vector counterexample query per comparison. For every legal input it defines the two terminal classes, return values and invalidity flags. Z3 searches for

```text
src.invalid OR dst.invalid OR src.class != dst.class OR
(src.class = 0 AND dst.class = 0 AND src.value != dst.value)
```

Class 0 means return, 1 means ArithmeticException, 2 means OverflowException and 3 means missing terminal coverage. Invalidity includes class 3, reachable uninitialized memory, inactive CHIR payload projections, invalid address or range assumptions, modeled LLVM poison and division UB. Every path still live after 16 visits to the same block is a proof failure. The loop bounds are in the programs. There is no solver assumption restricting the trip count or input integers. Live generation separately checks the satisfiability of constrained input domains.

Integer arguments range over all bit patterns. [abi.py](abi.py) interprets CHIR fields by declaration order and LLVM memory as little-endian symbolic byte images with aligned symbolic bases. It checks emitted layouts against the expected ABI. Class data follows an eight-byte header. Signal uses a packed 32-bit discriminant followed by a shared payload at offset four. Only declared enum tags and canonical Option tag bytes are legal. For `Option<Object>`, None maps to null and Some to a symbolic nonzero pointer. The reference itself is opaque.

[controls.py](controls.py) specifies 14 edits to fresh optimized CHIR bodies, 17 to finalized LLVM and two to promoted LLVM. Each edit must match exactly once. The SDK assembler must accept every edited LLVM module. A rejection needs a SAT witness with a valid reference execution and a completed target path. For example, `shift_guard` allows a count of 64 on a 64-bit value and exposes LLVM poison. The report includes each replacement and solver model.

### Limits and provenance

The proof covers terminating, deterministic functions in the modeled subset. It observes returned bits and escaping exception classes. It assumes the SDK ABI, well-formed immutable inputs and the documented runtime helper behavior. It excludes exception messages, arbitrary user exceptions, GC and allocation failures, external calls, recursion, general heap writes, dynamic generic dispatch, floating point, unbounded induction and native machine code. It does not verify the compiler universally.

[report.json](report.json) records compiler and solver identity, build commands, hashes of the uncompressed dumps and replay files, per-function operators, path counts, layouts, mutation sites and models. The `artifacts/` directory contains gzip-compressed raw CHIR, optimized CHIR, finalized LLVM and promoted LLVM. For example, `gzip -dc artifacts/ssa.ll.gz | less` opens the promoted module.
