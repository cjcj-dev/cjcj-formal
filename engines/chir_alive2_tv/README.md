# Step C-TV1 · Standalone CHIR translation validation

Run from any directory with Python 3.10+, the z3-solver Python module, and the z3 executable on PATH. The compiler and SDK paths are pinned in run.py.

~~~sh
TMPDIR=/root/cj_build/.tmp_work python3 /tmp/wave29_step_abc/chir_alive2_tv/run.py
~~~

The runner builds stress.cj twice, checks phase IDs and the full function inventory, verifies all pairs, injects one change per negative control, then replays each SMT-LIB2 file with Z3. A real counterexample, missed control, unsupported reachable instruction, missing function, inconclusive solver result or incomplete exploration fails the run. All compiler outputs go under pre/ and post/. No compiler patch, hook, wrapper or rebuild is required.

To repeat one check or run the regression tests after building, use the following commands.

~~~sh
cd /tmp/wave29_step_abc/chir_alive2_tv
export TMPDIR=/root/cj_build/.tmp_work
python3 chir_tv.py pre/tv.chir post/tv.chir --function reverseBce
python3 -m unittest -v test_tv
z3 smt2/real/reverseBce.smt2
z3 smt2/controls/hoist_division.smt2
~~~

The CLI accepts repeated --function arguments or selects all matching package-level functions in the raw dump. The two example queries return unsat and sat respectively. A SAT query includes get-model. Z3 may choose a different satisfying input on replay.

## Compiler evidence

* packages/option/src/Options.cj lines 304–316 registers --dump-chir, --dump-all, --dump-to-screen and --emit-chir. The build advertises raw and opt through --help. The spelling --chir-dump is absent.
* packages/frontend/src/CodeGenBridge.cj lines 203–239 emits raw after canonicalization and opt after the CHIR pass pipeline. The runner uses -O0 --emit-chir=raw and -O2 --emit-chir=opt with --output-type=staticlib and --dump-chir. Each tv_CHIR/ directory records intermediate readable stages. The optimized stage list includes function inlining, range propagation, devirtualization and optimization. The proof compares endpoints. It does not isolate the effect of each pass.
* packages/chir/src/ChirArenaPrinter.cj lines 103–145 and 174–187 explains why tv_Emit_Debug.chirtxt alone loses information. Inlined functions can repeat printed names. Overflow modes are absent. wire.py decodes the companion tv.chir binary according to schema/StdxChirFormat.fbs and packages/chir/src/ser/ChirArenaSerializer.cj. It follows CR01 one-based directories for types, values, definitions and expressions and reads the actual return slot, successors, overflow strategy and annotations. The Cangjie source is used for the inventory and locations only.
* In the optimized dump, inlineCall contains the addition from plusTwo. colorId dispatches with MultiBranch. lastItem and reverseBce use unchecked loads after bounds-check elimination. The three reverseBce iterations each have a separate proof for the removed check.

## Proof and scope

For each shared legal input let T denote an exceptional termination and V the normal return. Z3 searches for an input satisfying

~~~text
unsafe_post OR (T_pre XOR T_post) OR
(!T_pre AND !T_post AND V_pre != V_post)
~~~

UNSAT proves both directions of exceptional versus normal behavior and exact return equality on normal paths. Fault classes and messages are diagnostic only. Invalid unchecked reads fail independently, even when the original would throw. The saved real query also disjoins incomplete coverage, an unsafe source, unfinished paths and all failed branch obligations.

* The executor forks SSA environments and local slot memories at control-flow edges. It handles primitive Bool and 8/16/32/64-bit integers. Throwing addition, subtraction, negation and multiplication compare a widened result with the extended low bits. NeverOverflow can remove the check in the optimized expression. Div and Mod distinguish unsigned operations from signed truncation and signed remainder. Signed MIN % -1 gives zero. Signed MIN / -1 depends on overflow mode. Zero divisors and invalid shift counts are exceptional. Count checks use the original RHS width. See packages/codegen/src/OverflowDispatcher.cj lines 42–50 and 610–679, BinaryExprDispatcher.cj lines 10–23 and ArithmeticOpImpl.cj lines 255–314.
* Read-only Array<Int64> inputs have unconstrained BV64-indexed contents and nonnegative Int64 start and length with a representable sum. The two raw SDK summaries implement size and checked indexing. Optimized field extraction, casts, explicit guards, offset arithmetic and unchecked reads execute as separate instructions. The outlined bounds helper is recognized by its raising body. Option<Int64> uses the Some/None tag and symbolic payload. The closed Color enum uses the constructor count and order from the two packages.
* Every visit records the exact input predicate of each outgoing edge. Z3 checks correspondence in both directions by equality of reachable edge domains. A case-chain edge may correspond to a union of switch cases. A folded decision requires all discarded edges to be infeasible. The maps_to entries contain the opposite expression ID and zero-based edge index or list of indices. Branch edge 0 is true. MultiBranch edge 0 is the default. For the raw indexing summary edge 0 means out of bounds. The branches_checked metric counts distinct reachable raw Branch and MultiBranch instructions. Optimized instructions and implicit index checks have separate counts. Visits do not inflate any of these counts.
* Loops have statically small trip limits in this corpus. A guard of 16 visits per block prevents runaway exploration. The validator proves that no legal input reaches the cutoff or an uninitialized exit. No input length bound is imposed to force loop termination.
* The scope is this pure CHIR subset. It excludes arbitrary calls, recursion, general heap writes, floating point, exception handlers, native lowering and unbounded loop induction. It trusts the SDK summaries and the CR01 layout. Unmatched nonconstant branch partitions cause an inconclusive failure even if final values agree. The validator does not claim a universal proof about the compiler.

## Files

report.json includes the compiler hash, source and dump hashes, flags, stages, solver versions, exact counts, per-function branch evidence and concrete inputs for all controls. Arguments are numbered from zero in signature order. Array data is serialized as a Z3 array expression. real_misoptimizations counts real SAT results and real_counterexamples holds their details. FINDINGS.md summarizes the run. controls.py applies changes to fresh decoded bodies without modifying the compiler or dump files.
