# rt_eh: exception, LSDA, signal and unwind audit

Source: `/root/cj_build/wt_009_rt` at 450f72d. Paths below are relative to it. Runtime files were only read.

Run: `python3 -B run_rt_eh_signal_unwind_all.py`. The BFS always runs. TLC needs `tlc`, or `java` (or `$JAVA`)
plus `$TLA2TOOLS_JAR`; the Z3 lemmas need `z3-solver`. Missing tools print `[SKIP]` and do not fail the run.

## What is checked

| Artifact | Result |
| --- | --- |
| `EhSignalUnwind.cfg` (4 frames) | 8 invariants hold; TLC and BFS both find 189,891 states |
| `_neg1_skip_rearm` | violates `GuardRestoredAtPad` |
| `_neg2_early_rearm` | violates `GuardNotRestoredEarly` |
| `_neg3_miss_n2c` | violates `BoundaryStops` |
| `_neg4_drop_root` | violates `ExceptionPreserved` |
| `_find1` | violates `GuardRestoredAfterInit` (FIND 1 below) |
| `_find1_fixed` | holds, 25,164 states in both checkers |
| `check_eh_lsda_smt.py` | 20 lemmas; each has a satisfiable precondition and a failing weakened form |

## What is not proved

- **The signal stage is a model of intended behaviour.** `classifySegvFault` (`packages/rt_eh/src/signal_safepoint.cj:183`)
  is called only from tests. `rtSigRoute` (`packages/rt_api/src/rt_signal_mutator.cj:92`) returns `RT_SIG_ROUTE_PLATFORM`
  for SEGV/FPE, and the platform handler is named only in a comment (`packages/rt_sched/signal_live.cj:9`). I found no code
  that turns a null dereference or a divide trap into a throw. StackOverflowError comes from the stack-grow stubs
  (`packages/rt_api/src/rt_transition.cj:114-133`), not from a signal.
- **The specs are hand-written abstractions.** Anchors detect renamed or edited source lines, not semantic drift.
- `Resume` assumes a cleanup pad continues with the object in the EH slot. The compiler-emitted resume code was not checked.
- The pointer lemmas cover sdata4/sdata8 pc-relative, the 4-byte indirect form and udata4 widening. Which encoding each of
  ELF, Darwin and Win64 emits was not checked.
- The code scans call sites linearly. The binary-search lemma is a property of sorted tables, not of existing code.
- No finding below was reproduced on a running runtime. "Model" means the TLA+/SMT artifact shows it; "reading" means source only.

## Findings (non-blocking)

**[FIND] 1. Guard stays disarmed after an initializer swallows StackOverflowError** (`packages/rt_eh/src/eh_api.cj:438-451`; model `_find1`).
`ehCallInitializer` clears the wrapper and returns 1 without calling `ehReArmStackGuard`, so TLD+40 stays 0.
The window ends at the next `rtSafepoint` (`packages/rt_api/src/rt_carrier.cj:483`), catch or landing pad. Until then an overflow
is not detected by the prologue check. Fix: call `ehReArmStackGuard(tls)` after `INIT_RETURN` is restored.

**[FIND] 2. Win64 stack traces use the wrong frame anchor** (`packages/rt_eh/src/stack_unwind.cj:67-68`; reading).
`unwindCapturePcs` reads the caller FP and return address at `[fp]` and `[fp+8]` on every platform. For managed Win64 frames
`ehPrepareTransfer` uses `fp + frameSize` instead (`eh_api.cj:632-633`, `762`). Traces from `eh_api.cj:189` can therefore be
truncated or wrong, and a plausible garbage FP could be dereferenced. Not run on Windows.

**[FIND] 3. In-flight exception is unrooted while an implicit exception is built** (`packages/rt_eh/src/eh_api.cj:530-537`; reading).
`prevEx` is held in a raw local while `EX_REF` is 0 and the managed raiser runs. If the raiser returns without an exception
after a moving GC, line 537 restores a stale pointer. `_neg4_drop_root` shows the same loss in the model.
It needs an overflow or allocation failure inside a cleanup plus a raiser that produces nothing, so it is probably rare.

**[FIND] 4. `ehRecordThrow` cannot match typed catches** (`packages/rt_eh/src/exception_state.cj:185`; reading, latent).
It passes a null TypeInfo, and `typeInfoIsClassSubTypeEh` returns false for null (`packages/rt_obj/object_header.cj:1166`).
Its only non-test path is `ehMccThrowException` (`eh_api.cj:130`), which has no non-test caller in the `.cj` files.

**[FIND] 5. SLEB128 accepts an out-of-range 10th byte** (`packages/rt_obj/eh_lsda.cj:113-118`; model).
There is no counterpart to the ULEB128 check at line 79. `80 x9, 02` decodes to 0 instead of 2^64 and is reported valid.
Compilers do not emit such action tables, so this only matters for corrupt input.

**[FIND] 6. `lsdaDecode` never skips an encoded LPStart** (`packages/rt_obj/eh_lsda.cj:322-324`; reading, latent).
If `lpStartEncoding` is not 0xFF, the LPStart value is parsed as the type encoding. No producer of such tables was found.

**[FIND] 7. Legacy dispatch lacks two null guards** (`packages/rt_eh/src/exception_throw.cj:291`, `315-318`; reading, latent).
`lastRuntime` is dereferenced without a zero check, and `ehThrowObject` does not check for an unbound frame table.

**[FIND] 8. Demangler recursion is bounded only by name length and scratch size**
(`packages/rt_eh/src/demangle_decompress.cj:511`, `packages/rt_eh/src/demangler.cj:889`; reading, latent).
A name such as `PPPP...` recurses once per character in `@NoStackGrow` code. Names come from loaded binaries, so this needs a crafted one.

## Files read

All of `packages/rt_eh/src/`: `eh_api`, `exception_state`, `exception_throw`, `frame_unwind`, `stack_unwind`, `stack_stream`,
`signal_safepoint`, `demangler`, `demangle_text`, `demangle_decompress`. The operator and package-name tables in `demangle_text.cj`
were only skimmed. Also `rt_obj/eh_lsda.cj`, the prologue parts of `rt_obj/stackmap.cj`, the throw, restore and C2R stubs in
`packages/rt_asm/src/asm/`, and `cjcj_throw` in `src/cjcj_abi_bridge.S`.

By reading, the context layouts agree between `ehPrepareTransfer` and the Linux x86_64/AArch64 `cjcj_throw`, the Darwin arm64
throw and restore stubs, the Win64 throw stub, and the C2R stub offsets used by `ehUnwindC2RStubFrame`.
