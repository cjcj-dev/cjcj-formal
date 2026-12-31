# deep_stdlib_l0_w36: findings

Source: `STDLIB_ROOT` at 9343ef9de3, read only. Paths below are relative to `stdlib/libs/std/`.
Reproduce every witness with `python3 findings.py`; it re-derives them from the live source (SAT = defect present).
No binary was built or run, so these are source-level results. Severity is my judgement.

## Defects

### F1. `runtime/native/runtime_ffi.c:27` `CJ_OS_ProcessorCount` returns the sysconf error value as a count (medium)
The Linux arm returns `sysconf(_SC_NPROCESSORS_ONLN)` unchecked. The other arm clamps to at least 1.
- Z3 SAT: `ret_sysconf = -1`, so the function returns -1.
- Reach: `runtime/runtime_processorInfo.cj:51` returns it from public `getProcessorCount()`. `unittest/parallel.cj:22,45,48` and `unittest/bench_executor.cj:297` use it as a worker count with no lower bound on that line.
- Fix: `long n = sysconf(_SC_NPROCESSORS_ONLN); return n < 1 ? 1 : n;`

### F2. `time/native/time.c:26` and `:43` discard `clock_gettime` failure (low)
`CJ_TIME_Now` and `CJ_TIME_MonotonicNow` report failure as `nanosec = -1` only under `__wasi__`. Elsewhere the result is cast to void.
- Z3 SAT: `ret_clock_gettime = -1`, `tv_nsec = 0`. The caller receives a normal-looking clock value.
- Effect: the `nanosec < 0` checks in `time/utils_cjnative.cj` (`systemNow`, `monoNow`) cannot detect a failure outside WASI, and the time reads as the epoch.
- Fix: use the `__wasi__` arm on every platform.

### F3. `net/native/net_wasi.c:187` `CJ_RawAddressLenGet` dereferences null (low, hardening)
- Z3 SAT: `addrPtr = 0`. The same function in `net_wasip2.c:600` and `net_wasip3.c:1185` returns 0 for null.
- I found no Cangjie caller in this file's configuration, so reachability is not shown.
- Fix: `return addrPtr ? ((struct SockAddr*)addrPtr)->addrLen : 0;`

### F4. `net/native/net_wasip2.c:563` and `net_wasip3.c:1148` `CJ_GetOptionInt` is ambiguous (low, API)
- Z3 SAT: `ret_CJ_SockOptionGet = 0`, `value = -1`. Success with value -1 equals the error result.
- Whether any supported option can hold -1 was not checked.
- Fix: return status separately from the value.

### F5. `process/native/process_impl_macos.c:57` `GetSystemTimeOrUserTime` accepts unknown kinds on iOS (low)
- Z3 SAT: `kind = 0`, `ret_getrusage = 0`. The iOS arm returns system time; the macOS arm returns -1 for the same input.
- Callers passing another kind were not found.
- Fix: test `TIMEKIND_SYSTEM` explicitly and return the error value otherwise.

## Examined and rejected
- `core/string_builder.cj:260` `UInt64(-n)` for `Int64.Min`: the function is `@OverflowWrapping`, so the result is right.
- `math/math_funcs_cjnative.cj:770` `0u64 - UInt64(exponent)`: `pow` is `@OverflowWrapping`.
- `math/math_funcs.cj` `rotate`: a zero rotation returns early, so no shift by the full width.
- `fs/native/file_system_win.c:417` `CJ_FS_Exists` looks inverted, but `fs/native.cj:70` documents 0 as true.

## Per package
| Package | Invariants | New defects from them |
|---|---|---|
| collection | 29 | none |
| sync | 12 | none |
| time | 22 | none (F2 is from the native proofs) |
| fs | 5 | none |
| io | 5 | none |
| regex | 3 | none |
| math | 7 | none |
| unicode | 3 | none |
| sort | 3 | none |
| reflect | 6 | none |
| core | 30 | none |

Wave 34 already reported `Array.copyTo`, `getPreviousFromUtf8` and four regex defects. They are not repeated as new here.

## Coverage and limits
- `symbol_coverage.py` lists 86 bodied L0 symbols and 0 bodied L1 symbols in cangjie-runtime. The other 1,083 L0 and 61 L1 rows have no body.
- All 86 are proved. 14 of them are empty or no-op bodies, where only "no effect" can be stated. Counting only the other 72 gives 72/86 = 83.7%.
- The 125 invariants cover symbols already at L2 or above. They do not add to the 86.
- Official levels are unchanged: L2 needs a receipt inside `cjcj-formal`, which this task may not modify. Promotion is projected, not measured.
- Each native proof enumerates every path of the live body in the listed `#if` configurations. Callees are opaque: a fresh result, and any object whose address is passed is havocked.
- `Mix` (wyhash) treats each 32x32 partial product as an unknown bounded by (2^32-1)^2. The four `Float32`/`Float64` operators are proved equal to one IEEE operation on the converted byte.
- Each invariant covers one live expression under the stated precondition, not its whole function. Preconditions come from reading the class and are not proved here. The sync rows prove counter and guard arithmetic, not interleavings.
- The contracts in `specs.py` accept the current F1-F5 behaviour, so `run.py` passes with those defects present. `findings.py` shows them.
- Path corrections: the tools are at `engines/symbol_coverage_engine/symbol_coverage.py` and `scripts/check_source_anchors.py`, not under `tools/`.
- Each solver call has an initial 5,000 ms timeout. Only unknown results get one 15,000 ms retry. A second unknown fails the run.
