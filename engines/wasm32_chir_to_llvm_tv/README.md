# CHIR-to-LLVM translation validation for wasm32-js

[corpus.cj](corpus.cj) has 63 public functions. The suite compares each optimized CHIR body with the corresponding finalized LLVM definition. It adds three checks starting at raw closure bodies and one for the compiler-emitted specialization of `HashMap.contains`. [FINDINGS.md](FINDINGS.md) records the results.

## Run

From this directory, use Python 3.10+ and a Z3 executable on PATH.

```sh
python3 -S run.py --offline
```

Offline is the default. It needs only Python's standard library, the Z3 CLI and this directory. It supports a read-only checkout and an arbitrary working directory. The runner derives the expected files and outcomes from the Cangjie inventory and [controls.py](controls.py), checks the source, control, dump and query hashes, and submits all 101 SMT files to Z3. Each batch uses a fresh SMT context per file. Stored verdicts and models are discarded before replay. A missing, extra or modified file, solver error, unknown result, timeout or unexpected verdict fails the run.

A GitHub Actions job on Ubuntu can run these steps after checkout with Python on PATH. Adjust the relative directory if the suite moves.

```yaml
- run: python3 -m pip install z3-solver==4.13.4.0
- run: python3 -S engines/wasm32_chir_to_llvm_tv/run.py --offline
```

For live regeneration, activate a compatible Linux Cangjie SDK with wasm32-js modules and its bundled LLVM tools. Install the Python `z3-solver` package as well. The runner accepts `CJC` for the executable, otherwise it uses `CANGJIE_HOME/bin/cjc` or searches PATH. It infers the SDK root from the resolved compiler if `CANGJIE_HOME` is unset.

```sh
python3 run.py --live
python3 -B -m unittest -v test_tv
```

Live mode copies the corpus to temporary directories under the suite. It runs three static library builds with `--target=wasm32-js --int-overflow wrapping` and uses `-O0 --emit-chir=raw`, `-O2 --emit-chir=opt` and `-O2 --dump-ir`. The checked arithmetic functions have explicit throwing annotations. It checks the compiler hash before and after compilation and validation, requires the wasm32 triple and data layout, and verifies the LLVM module and all 34 independently mutated modules with the SDK's `llvm-as`. A successful replay refreshes `artifacts/`, `smt2/` and [report.json](report.json). A failed live run exits nonzero without falling back to saved answers. No compiler source tree, hook, wrapper or compiler modification is needed. Different compiler builds may require changes to the supported syntax or single-site edits.

## Evidence and scope

| Area | Examples | Comparison |
|---|---|---|
| Native widths and aggregate arguments | `wordIndex`, `nativeHigh`, `ticketFlags`, `labelWidth`, `cellRead` | i32 native words, extensions, nested offsets, typed copies, aligned loads and object headers |
| Hashing and key lookup | `ticketHash`, `hashPair`, `lookupNext`, `containsKey`, `mapProbe` | Inlined Hashable implementation, hasher state, key and receiver, Option return storage, specialized map probing |
| Strings | `byteLength`, `sameBytes`, `sameSize` | Byte count, length guard, SIMD dispatch and helper arguments |
| 64-bit arithmetic | `signedHigh`, `unsignedHigh`, `joinHalves`, `blendWide` | Exact signed and unsigned shifts, mixed widths, guards, bitwise operations |
| Variants | `optTest`, `nicheFlip`, `sigValue`, `phaseScore` | Boolean and null tags, packed payloads and switches |
| Control flow | `steps`, `coupled`, `stopBit`, `twice`, `maskClosure` | Complete bounded loops, lambda environments, repeated application and inlining |
| Definedness and exceptions | `tryQuot`, `tryTwice`, `tryLeft`, `checkedDelta` | Exceptional edges, landing pads, catch dispatch, cleanup, overflow and division |

The implementation adapts the external `chir_to_llvm_tv` and `chir_alive2_tv_v2` engines, including their CR01 reader, interpreters, replay pattern and selected corpus examples. All inputs needed for this target are local. [wire.py](wire.py) decodes package-wide SSA IDs, type definitions, nested lambdas and control flow. [chir.py](chir.py) interprets CHIR values and field paths. [llvm_ir.py](llvm_ir.py) separately executes LLVM instructions, stack memory and pointer arithmetic. The source text supplies names and line numbers only. The compressed dumps in `artifacts/` are the original compiler outputs, including incidental build paths in debug metadata.

[abi.py](abi.py) relates arguments using little-endian byte images, symbolic aligned 32-bit bases and non-overlapping by-value allocations. It checks layouts computed from CHIR against LLVM types. Pointer and native integer widths are 32 bits. Constant offsets use wasm32 index semantics, with bounds, address wrap and alignment checks. The map's dynamic GEP uses the actual i64-to-i32 truncation and a 32-bit byte displacement. Enums have legal tags, Option tags are canonical and nullable Some references are nonzero. Live generation checks that constrained domains are satisfiable.

[proof.py](proof.py) asks Z3 for a counterexample to `CHIR ⊑ LLVM_IR(wasm32-js)` using quantifier-free bit-vectors and uninterpreted functions. The query is

```text
domain AND (src.invalid OR dst.invalid OR src.class != dst.class OR
            (src.class = 0 AND dst.class = 0 AND src.value != dst.value))
```

Classes 0, 1, 2 and 3 denote a return, ArithmeticException, OverflowException and incomplete execution. Invalidity covers missing terminal paths, uninitialized stack reads, invalid payload projections, out-of-bounds or misaligned accesses, modeled poison and division UB. The checks conservatively reject executed poison-producing operations. A reachable visit cutoff fails the proof. The six public loops have bounds in the program and the interpreters allow 16 visits per block. Integer inputs span all bit patterns. A mutant requires a safe source and a completed target path, so a cutoff alone cannot reject it. The report includes the edits and SAT witnesses.

### Library boundary

[contracts.py](contracts.py) models deterministic, normally returning helpers. String equality follows the emitted branches with a symbolic SIMD flag. The two comparison routines are separate arbitrary functions of both string descriptors. Hasher writes are an arbitrary transition on the old state and 64-bit word. The caller checks for `get` and `contains` use a symbolic Option result indexed by map address and key. These assumptions allow the proof to cover every such interpretation. A SAT witness involving a library contract describes one possible interpretation.

[probe.py](probe.py) additionally executes both real `HashMap<Int64,Int32>.contains` bodies on a stable eight-slot image with zero or one occupied bucket, start zero and shift 61. The stored key, hash and bucket can vary independently. It checks empty, hit, miss, collision and wraparound paths, including hash mixing, the array header and 24-byte slot stride. A third probe is a proof failure. The two map-body mutants require a matching key with its correct hash in its home bucket. The string control requires a reflexive one-byte comparison. These extra constraints apply only to controls.

The scope ends at finalized LLVM IR. It excludes machine code, runtime memory management, library implementations behind the shared contracts, arbitrary map sizes and mutation, escaping closures, exception text, allocation failures and unbounded induction.

## Inspect a result

```sh
gzip -dc artifacts/final.ll.gz | head -30
z3 smt2/llvm/labelWidth.smt2
z3 smt2/closures/twice.smt2
z3 smt2/library/mapProbe.smt2
z3 smt2/controls/native_guard.smt2
```

The first three solver calls should print `unsat`. The final call should print `sat` and a model.
