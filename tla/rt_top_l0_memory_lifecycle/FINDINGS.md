# Formal Verification Findings (`rt_top_l0_memory_lifecycle`)

## Status at v0.0.10

Checked against cjcj-runtime `c9732ffd10`: 52 theorems, 92 rejected mutants, 0 open.

Twelve regression pairs cover ten repairs: `fixed` proves the repaired branch (UNSAT) and `neg:before_fix` shows the old branch still violates
the property (SAT). Source anchors bind the repaired code. These are models of selected branches; the
runtime was not executed.

- argv_lifetime: the old argv slab goes to a retired list and stays mapped, so it is never unmapped under a reader.
- epoll_rollback: the rollback `EV_DELETE` result is ignored by the source. The proof assumes that delete succeeds.

## Original audit (before the fixes)

Line numbers and results below refer to the revision audited at the time.

Read-only analysis of the next Top-40 uncovered `L0` symbols (ranks 1–40 in `cjcj-runtime` from `SYMBOL_COVERAGE_REPORT.md`) against `repos/cjcj-runtime`.

All 10 findings below are backed by exact `file:line` source anchors (verified on every run by `run.py`) and reproducible Z3 SMT `SAT` witnesses.

---

### operator_prefix · `dmByPrefix` shadows 13 of 20 mangled operators behind `dmIsPrimitive`

- **Anchor**: `packages/rt_eh/src/demangler.cj:966-973` (`dmByPrefix`), `packages/rt_eh/src/demangle_text.cj:353-376` (`dmOperator`), `packages/rt_eh/src/demangler.cj:231-248` (`dmIsOperatorName`, `dmIsPrimitive`)
- **Category**: EH / Demangler logic defect
- **Root Cause**: `dmByPrefix` tests `if (dmIsPrimitive(ch))` (line 966) *before* `if (dmIsOperatorName(cx))` (line 969). Thirteen of the twenty 2-byte operator codes in `dmOperator` begin with a primitive type letter:
  - `'i'`: `ix` (`[]`)
  - `'n'`: `nt` (`!`), `ng` (`-`), `ne` (`!=`)
  - `'m'`: `ml` (`*`)
  - `'d'`: `dv` (`/`)
  - `'r'`: `rm` (`%`), `rs` (`>>`)
  - `'l'`: `ls` (`<<`), `lt` (`<`), `le` (`<=`)
  - `'a'`: `an` (`&`)
  - `'c'`: `cl` (`()`)
  Even though `dmIsOperatorName(cx)` checks a strict 3-byte lookahead (`next == 'I' || next == 'H' || next == 'K'` plus valid 2-byte operator key), those 13 operators can never reach line 969: `dmIsPrimitive(ch)` fires first, misinterpreting the first byte as a primitive type (`Int32`, `Nothing`, `UInt64`, `Float64`, `UIntNative`, `Int64`, `Int8`, `Rune`) and leaving the second operator byte unconsumed.
- **Z3 SAT Witness** (`run.py` `operator_prefix`): `a=105 ('i'), b=120 ('x')` (`"ix"` = `[]`) satisfies both `is_operator(a, b)` and `is_primitive(a)`.
- **Fix**: Check `if (dmIsOperatorName(cx))` *before* `if (dmIsPrimitive(ch))` in `dmByPrefix`.

---

### nested_components · `dmNested` drops 16 prior components when 17th component is a lambda (`L`) or extend (`X`)

- **Anchor**: `packages/rt_eh/src/demangler.cj:687-706, 742-754` (`dmNested`)
- **Category**: EH / Demangler data loss
- **Root Cause**: `slots` is a 16-slot ring buffer (`DM_MAX_ARGS = 16`). Normal declaration components check `if (i != 0u64 && i % DM_MAX_ARGS == 0u64)` at lines 742–745 to flush `slots[0..15]` into `result` before overwriting `slots[0]`. However, the `'L'` (lambda, lines 687–693) and `'X'` (extend, lines 694–706) branches write directly to `slots[i % 16]`, increment `i`, and execute `continue` without flushing. When `i == 16` and the 17th component is `'L'` or `'X'`, `slots[0]` is overwritten while `result` remains empty; on exit (line 754), `remaining = (17 - 1) % 16 + 1 = 1`, emitting only component 16 and silently dropping components `0..15`.
- **Z3 SAT Witness** (`run.py` `nested_components`): `i=17, flushed=0, remaining=1 => flushed + remaining = 1 < 17`.
- **Fix**: Perform the `i != 0u64 && i % DM_MAX_ARGS == 0u64` flush at the top of the `while (dmNotEnd(cx))` loop (before writing to `slot` in any branch).

---

### timeout_deadline · `rtApiLiveGetTaskRetWithTimeout` deadline wraps under `@OverflowWrapping`, causing immediate spurious `RT_E_TIMEOUT`

- **Anchor**: `packages/rt_api/src/rt_live_api.cj:953-986` (`rtApiLiveGetTaskRetWithTimeout`)
- **Category**: Scheduler / Timing arithmetic overflow
- **Root Cause**: Line 954 computes `let deadline = startNs + UInt64(timeoutNs)` under `@OverflowWrapping` without saturation (unlike `rt_net`'s `fdDeadline` at `packages/rt_net/src/schdfd.cj:518`, which explicitly saturates on overflow). When `startNs + UInt64(timeoutNs) >= 2^64` (for instance `timeoutNs = Int64.Max` with a monotonic clock value `>= 2^63 + 1`), `deadline` wraps modulo `2^64` to a value `<= startNs`, causing line 968 (`if (nowNs >= deadline)`) to immediately return `RT_E_TIMEOUT` after 0 ns. In addition, on a kernel wait timeout (`w == -SYS_ETIMEDOUT`, lines 979–986), transitioning to `TASK_STATE_RELEASED` returns `RT_E_TIMEOUT` instead of `RT_E_ARGS` (inconsistent with lines 963–966).
- **Z3 SAT Witness** (`run.py` `timeout_deadline`): `startNs = 0x8000_0000_0000_0001, timeoutNs = 0x7FFF_FFFF_FFFF_FFFF => deadline = 0 <= startNs`.
- **Fix**: Saturate `deadline = if (UInt64(timeoutNs) >= !0u64 - startNs) { !0u64 } else { startNs + UInt64(timeoutNs) }`, and check `TASK_STATE_RELEASED` on the `-SYS_ETIMEDOUT` path.

---

### argv_lifetime · `schedLiveSetCJCommandLineArgs` / `schedLiveGetCommandLineArgs` concurrent premature slab unmapping

- **Anchor**: `packages/rt_sched/sched_live.cj:6136-6139, 6180-6191, 6204-6206` (`schedLiveSetCJCommandLineArgs`, `schedLiveGetCommandLineArgs`)
- **Category**: Concurrency / Memory lifecycle race
- **Root Cause**: `schedLiveGetCommandLineArgs` (line 6204) returns the raw `g_rtCmdArgvPtr` slab address via a lock-free atomic acquire load with no reference count, epoch pin, or grace period. Meanwhile, `schedLiveSetCJCommandLineArgs` swaps `g_rtCmdArgvPtr` under `g_rtCmdLock` and immediately calls `vmemRelease(oldAddr, oldBytes)` (`munmap`) at line 6190 (and at line 6137 when `argc <= 0`). A concurrent reader that loads `oldAddr` before the swap and dereferences it after `vmemRelease` accesses an unmapped virtual memory region (`SIGSEGV`).
- **Z3 SAT Witness** (`run.py` `argv_lifetime`): Total-order interleaving `t_load < t_swap < t_unmap < t_deref` where the reader dereferences `oldAddr` after `vmemRelease`.
- **Fix**: Either retain retired command-line slabs until runtime teardown (process-lifetime append-only/leak-safe table) or protect reads with an epoch/QSBR grace period before calling `vmemRelease`.

---

### socket_name · `netSockStrToNetType` reads past NUL terminator on short strings and accepts invalid trailing suffixes

- **Anchor**: `packages/rt_net/src/sock_core.cj:138-163` (`netSockStrToNetType`)
- **Category**: Net / Memory boundary & input validation defect
- **Root Cause**:
  1. Lines 143–145 unconditionally load `netStr[0]`, `netStr[1]`, and `netStr[2]` without checking for a NUL terminator first. Passing an empty 1-byte C string `""` (`netStr[0] == 0`) or 2-byte string `"a"` reads 1–2 bytes beyond the allocation boundary.
  2. Lines 147–156 omit the trailing NUL check (`rawReadU8(netStr + 3u64) == 0u8` for `"tcp"`/`"udp"`/`"raw"` and `+6u64` for `"domain"`), silently accepting malformed protocol names such as `"tcp!"`, `"udp_bad"`, `"rawx"`, or `"domain99"` instead of returning `NET_TYPE_BUTT` with `ERRNO_SOCK_NOT_SUPPORTED`.
- **Z3 SAT Witnesses** (`run.py` `socket_name_bounds`, `socket_name_exact`):
  - `socket_name_bounds`: `b0=0, strLen=1` -> unconditional read at offset `2 > strLen - 1`.
  - `socket_name_exact`: `b0='t', b1='c', b2='p', b3='!'` -> returns `NET_TYPE_TCP` despite `b3 != 0`.
- **Fix**: Read byte-by-byte short-circuiting on mismatch/NUL, and verify the terminating NUL byte (`+3` or `+6`) matches `0u8`.

---

### epoll_control · `darwinEpollCtlCompat` leaks `EVFILT_READ` on `EVFILT_WRITE` failure and accepts unknown `op` codes as `EPOLL_CTL_ADD`

- **Anchor**: `packages/rt_sys/src/platform_darwin.cj:1603-1645` (`darwinEpollCtlCompat`)
- **Category**: Platform / kqueue state consistency & ABI validation
- **Root Cause**:
  1. When both `read` (`EPOLLIN | EPOLLRDHUP | EPOLLPRI`) and `write` (`EPOLLOUT`) are requested, line 1635 registers `DARWIN_EVFILT_READ` first. If line 1639's `DARWIN_EVFILT_WRITE` registration fails, the function returns the error without rolling back the newly added `DARWIN_EVFILT_READ` filter, leaving the kqueue in a partially registered state.
  2. Lines 1604–1644 check only `op == EPOLL_CTL_DEL` and `op == EPOLL_CTL_MOD`; any invalid `op` value other than `DEL`/`MOD`/`ADD` falls through and executes as `EPOLL_CTL_ADD` instead of returning `-SYS_EINVAL`.
- **Z3 SAT Witnesses** (`run.py` `epoll_rollback`, `epoll_invalid_op`):
  - `epoll_rollback`: `addReadOk=True, addWriteOk=False => kqReadInstalled=True && retErr=True`.
  - `epoll_invalid_op`: `op=99` (`!= ADD, DEL, MOD`) falls through without `-SYS_EINVAL`.
- **Fix**: Validate `op == EPOLL_CTL_ADD || op == EPOLL_CTL_MOD` (returning `-SYS_EINVAL` otherwise), and on `EPOLL_CTL_ADD` rollback `DARWIN_EVFILT_READ` via `sysDarwinKqueueDel` if `DARWIN_EVFILT_WRITE` fails (or submit both kevents in a single `kevent()` batch).

---

### varray_reference_stride · Wasm `typeSize` (`CJW_KIND_VARRAY`) ignores pointer alignment (`4`) for reference component types

- **Anchor**: `packages/rt_wasm/wasm_typeinfo.cj:182, 190-204, 515` (`typeSize`)
- **Category**: Wasm ABI / Layout size mismatch
- **Root Cause**: For `CJW_KIND_STRUCT`/`TUPLE`/`ENUM` (line 182) and generic instantiation layout (line 515), reference fields (`fk < 0i8`) override alignment to `4u32`: `let fa = if (fk < 0i8) { 4u32 } else { UInt32(wasmReadU8(f + CJW_TI_ALIGN_OFFSET)) }`, because wasm32 references are 4-byte pointers regardless of the referenced class's instance alignment. In `CJW_KIND_VARRAY` (line 196), `let a = UInt32(wasmReadU8(comp + CJW_TI_ALIGN_OFFSET))` omits the `cjwTiKind(comp) < 0i8` override while line 197 computes `csize = typeSize(comp) = 4u32`. For any reference component `TypeInfo` whose recorded alignment is `8` (e.g., a compiler-emitted static class with `Int64`/`Float64` fields), `VArray<C, $N>` computes `8 * N` bytes instead of `4 * N` bytes.
- **Z3 SAT Witness** (`run.py` `varray_reference_stride`): `compKind=-128 (CLASS), compAlign=8, csize=4, n=3 => actual_sz=24 != expected_sz=12`.
- **Fix**: Use `let a = if (cjwTiKind(comp) < 0i8) { 4u32 } else { UInt32(wasmReadU8(comp + CJW_TI_ALIGN_OFFSET)) }` at line 196.

---

### finalizer_capacity · `cjw_finalizer_register` 32-bit doubling loop wraps to `0` and loops forever when `need > 0x8000_0000`

- **Anchor**: `packages/rt_wasm/wasm_gc.cj:602-625` (`cjw_finalizer_register`)
- **Category**: Wasm GC / Non-termination & allocation wrap
- **Root Cause**: Under `@OverflowWrapping`, lines 613–616 compute `let need = g_npending + g_nfinalizers + 1u32` and `while (cap < need) { cap *= 2u32 }`. Whenever `need > 0x8000_0000u32`, `cap` reaches `0x8000_0000u32 < need`, doubles to `0u32` modulo `2^32`, and enters an infinite loop (`0u32 < need`, `0u32 * 2u32 == 0u32`). Similarly, line 603 (`g_capFinalizers * 2u32`) wraps to `0u32` at `g_capFinalizers == 0x8000_0000u32`, passing size `0` to `realloc`.
- **Z3 SAT Witness** (`run.py` `finalizer_capacity`): `cap0=0x40000000, need=0x80000001 => cap1=0x80000000 < need, cap2=0 < need, cap2*2 == cap2`.
- **Fix**: Check `need > 0x2000_0000u32` (since wasm32 byte size `cap * 4` must also fit in `UInt32`) and fail cleanly with `CJW_ERR_OOM` before doubling.

---

### tuple_barrier_base · `loaderIsTupleTypeOf` lacks null table guards and passes an interior pointer to `LOADER_HOOK_OOP_LOAD` on nested tuples

- **Anchor**: `packages/rt_loader/src/type_info_manager.cj:2076-2106` (`loaderIsTupleTypeOf`) vs `packages/rt_wasm/wasm_typeinfo.cj:1149-1169` (`isTupleTypeOfImpl`)
- **Category**: Loader / GC barrier ABI & null safety
- **Root Cause**:
  1. When `fieldNum > 0`, lines 2076–2083 dereference `offsets`, `fields`, and `targetFields` without checking for `0u64` (whereas `isTupleTypeOfImpl` explicitly checks all three pointers and each `fTi`/`fTgt`).
  2. For nested tuples (line 2103), `loaderIsTupleTypeOf(obj + off, fieldTi, targetFieldTi)` replaces `obj` with the interior address `obj + off`. When the inner tuple contains a reference field, line 2091 invokes `LOADER_HOOK_OOP_LOAD(obj + off, slotAddr, 0)` (= `zMccReadRefField(obj + off, slotAddr)`), supplying an interior tuple offset rather than the enclosing heap object base.
  3. Line 2085 rejects `Func`-typed fields against non-`Func` reference targets (such as `Any`, which is an interface), whereas `isTupleTypeOfImpl` (`wasm_typeinfo.cj:1161`) permits `CJW_KIND_FUNC` for any reference target.
- **Z3 SAT Witness** (`run.py` `tuple_barrier_base`): `obj=0x10000, outerOff=16, innerOff=8 => barrierBase=0x10010 != obj`.
- **Fix**: Add null guards matching `isTupleTypeOfImpl`, thread the original `baseObj` separately from the tuple `dataPtr` across recursive calls, and align the `Func` -> interface (`Any`) check.

---

### survivor_ratio · `zUpdateDynamicTenuring` shift overflow on `currSum << 2u64` and omitted age-15 bucket

- **Anchor**: `packages/rt_zgc_cycle/src/z_relocate.cj:545-568` (`zUpdateDynamicTenuring`)
- **Category**: ZGC / Heuristic arithmetic overflow & off-by-one scan
- **Root Cause**:
  1. Line 557 compares `if (prevSum >= (currSum << 2u64))` under `@OverflowWrapping` (and similarly `currSum << 1u64`, `prevSum << 1u64` at lines 559, 563). When `currSum >= 2^62`, `currSum << 2u64` wraps modulo `2^64` to a small value (e.g., `0`), causing `prevSum >= (currSum << 2u64)` to evaluate true and spuriously *increase* the tenuring threshold by `+3` even when `currSum >> prevSum`.
  2. Line 545 loops `while (a < 15)` over `liveByAge: VArray<UInt64, $16>` (valid indices `0..15`), so `liveByAge[15]` is never sampled.
- **Z3 SAT Witness** (`run.py` `survivor_ratio`): `prevSum=1, currSum=0x4000_0000_0000_0000 => currSum > prevSum` yet `(currSum << 2) == 0 <= prevSum`.
- **Fix**: Replace `prevSum >= (currSum << 2u64)` with `(prevSum >> 2u64) >= currSum` (and `(prevSum >> 1u64) >= currSum`, `(currSum >> 1u64) >= prevSum`), which cannot overflow under `@OverflowWrapping`, and confirm whether index `15` should be scanned (`a < 16`).
