# C-TV2 · Standalone CHIR to LLVM translation validation

**One backend diagnostic bug was found.** All 54 public functions and both struct
constructors preserved the modeled return values, memory effects, exception
classes and CHIR control flow. One of the 56 definitions, `leftU`, fails the
additional check for the reason reported by a compiler-generated exception
branch. All 25 planted bugs were rejected with concrete SMT witnesses.

## Unsigned shift counts receive the wrong error message

The input `leftU(0u32, 128u8)` is a Z3 counterexample. See [tv.cj](tv.cj#L42),
[final CHIR](artifacts/tv/final.chirtxt#L2056) and
[final LLVM](artifacts/tv/final.ll#L762). The function is
`@_CN2tv5leftUHjh`. Its CHIR operation is `LShift %0, %1` with types
`UInt32` and `UInt8`.

| Condition | Evaluation for count 0x80 |
| --- | --- |
| CHIR count ≥ 32 | true |
| CHIR count < 0 | false |
| LLVM `icmp uge i8 %y, 32` | true |
| LLVM `icmp slt i8 %y, 0` | true, interpreting 0x80 as −128 |

The second LLVM comparison takes `shift.negative` and calls the helper for
`Overshift: Negative shift count!`. The reason should be that the count is at
least the operand width. Both arms throw `ArithmeticException`. The valid shift
result and the decision to throw are correct. CHIR has no explicit message
literal here. The diagnostic check derives the reason from the operand type
and the shift width, then decodes the emitted helper's constant string.

Z3 proved that the set of misdiagnosed inputs is **exactly 128 through 255
inclusive**, for every left operand. The XOR of the message mismatch predicate
and that interval is unsatisfiable. This explains two differing outgoing
edge predicates and one differing diagnostic per IR stage. The implementation
in `packages/codegen/src/ArithmeticOpImpl.cj`, function `EmitShiftCountGuard`
(lines 259–289), builds a signed less-than test after the unsigned range
guard without receiving the CHIR count signedness. A possible repair is to
carry that signedness into the helper and take the too-large arm directly
for an out-of-range unsigned count. No compiler code was modified.

I also linked [reproduce.cj](reproduce.cj) against the compiled wrapping
library. The [captured runtime output](artifacts/reproduction.txt) confirms
that count 31 returns 0, counts 32 and 127 give the width diagnostic, and
counts 128 and 255 give the negative-count diagnostic. This independent
runtime check is separate from the SMT run. To repeat it from this
directory in a shell with the SDK loaded, use the following commands.

```sh
export TMPDIR=/root/cj_build/.tmp_work
source /tmp/final_stack_v5/sdk/cangjie/envsetup.sh
CJC=/root/cj_build/wt_010_cjcj/target/release/bin/cjc
(
    work=$(mktemp -d "$PWD/replay-XXXXXXXX") || exit 1
    cd "$work" || exit 1
    "$CJC" ../tv.cj -O2 --int-overflow wrapping --output-type=staticlib &&
    "$CJC" ../reproduce.cj -O0 -L. -ltv -o reproduce &&
    ./reproduce
)
```

## Reproduction and interpretation

Run the following command from any working directory on this host.

```sh
TMPDIR=/root/cj_build/.tmp_work python3 /tmp/wave29_step_abc/chir_to_llvm_tv/run.py
```

The runner uses the requested release compiler and SDK directly, builds in
temporary subdirectories here and installs no hooks or dependencies. It adds
no work to normal compilations. Running the verifier itself costs two separate
module compilations, LLVM processing and the solver queries.

The suite returns zero when every core obligation passes, all negative controls
produce SAT counterexamples, and the only permitted diagnostic discrepancy is
the specific unsigned-count issue above with the proven interval. A fixed
compiler may also pass with no discrepancy. The strict single-function CLI
returns 1 on this finding. From this directory, run

```sh
python3 chir_llvm_tv.py artifacts/tv/final.chirtxt artifacts/tv/final.ll --mode wrapping --function leftU
```

Omit `--function` to verify all local definitions in a pair of dumps. Use
`--mode throwing` for the checked module. The compiler invocation supplies the
overflow mode because this human-readable CHIR format omits the strategy.
The usage here assumes a uniform policy in each module.

| Per stage | Finalized IR | After SDK mem2reg |
| --- | ---: | ---: |
| Definitions checked | 56 | 56 |
| Fully proved including diagnostics | 55 | 55 |
| LLVM blocks | 213 | 213 |
| LLVM edges checked | 188 | 188 |
| Infeasible LLVM edges | 7 | 7 |
| Equal edge predicates | 186 | 186 |
| Switch instructions | 4 | 4 |
| Phi instructions | 0 | 16 |
| UNSAT mismatch queries | 583 | 583 |
| SAT mismatch queries | 3 | 3 |

The same definitions were checked twice. The [report](report.json) records
compiler and solver versions, commands, artifact hashes, per-function opcode
counts, layouts, path counts, each edge and each obligation. SAT witnesses
include exact-width input values, the two paths, accesses, results and errors.
The 7 infeasible edges include defaults outside exhaustive enum domains and
impossible failed tests after all valid cases have been covered.

## What was verified

* Each invocation uses `--dump-chir --dump-ir --save-temps . -O2 --output-type=staticlib`.
  The final numerically ordered CHIR dump is `21_CFFIFuncWrapper.chirtxt`.
  The paired LLVM text comes from `0_FinalizedIR/0-<package>.ll` in that same
  invocation. The saved original bitcode is retained. The second check runs
  SDK `opt -S -passes=mem2reg` on the finalized text to exercise actual SSA
  phi nodes. Source inventory, CHIR definitions and LLVM symbols must agree.
* Separate symbolic interpreters enumerate finite CFG paths. They relate
  formal arguments by ABI position and pair functions by full mangled names.
  CHIR block numbers map to LLVM `bbN` labels. The specification expands
  generated guards for checked arithmetic, narrowing, division and shifts.
  A solver checks the XOR of the predicates reaching each labeled edge,
  including unconditional branches, each switch case and default. It checks
  terminal coverage, undefined operations, exception classes, returned bits
  and ordered memory accesses over every intersecting pair of paths.
* Bit-vectors cover all input bit patterns under the stated type constraints.
  Wrapping arithmetic is modular. Signed minimum divided by −1 wraps to the
  minimum. Division by zero and invalid shifts throw. Checked add, subtract
  and multiply use a double-width representability test on the CHIR side and
  LLVM overflow predicates on the IR side. The checker rejects reachable
  uninitialized loads, invalid shifts, division UB, modeled poison, illegal
  alignment and invalid discriminant range metadata.
* Layout is an explicit x86-64 little-endian ABI assumption derived from
  CHIR field types, declaration order and enum cases. The text dump does
  not contain a complete byte layout. Sizes, alignments and field offsets
  are checked structurally against the LLVM type definitions. Z3 then checks
  the actual GEP and load/store behavior on symbolic byte images with
  unconstrained padding and symbolic aligned base addresses. Constructor
  effects include each leaf copied into the nested struct.
* `Leaf` has offsets 0, 8, 16 and size 24. `Tree.leaf` starts at 8, so
  `Tree.leaf.c` starts at 24. Both records have alignment 8. `Token` is a
  12-byte, alignment-1 union with a 32-bit tag and packed payload beginning
  at byte 4. `Color` uses an i32 tag. Only legal discriminants are inputs.
  `Option<Int64>` and `Option<Int32>` have a canonical Boolean tag at zero
  and payloads at 8 and 4 respectively. `Option<Object>` relates an abstract
  None bit and non-null payload to a nullable address-space-1 pointer.

## Negative controls and limits

Each [mutation patch](artifacts/mutations/) edits a real function in a full
module. The SDK assembler must accept the edited IR. A parser failure or
solver timeout cannot count as a rejection. The controls cover conversions,
signedness, width, shifts, branch inversion, switch targets, a phi input,
GEP offsets, alignment, enum and Option representations, overflow poison,
division and checked arithmetic. The exact witnesses are under
`negative_controls.tests` in the report.

The proof is for this acyclic corpus and the identified compiler ABI.
It excludes compiler-generated runtime glue, imported library bodies,
GC behavior, arbitrary aliasing, loops, general calls, floating point,
saturating arithmetic and subsequent native optimization. Exception helpers
are modeled by their exception class and, for arithmetic errors, the
corresponding emitted message. The interpreter conservatively rejects
reachable unsupported or undefined operations. It is a translation validator
for this subset and does not establish correctness of the entire backend.
