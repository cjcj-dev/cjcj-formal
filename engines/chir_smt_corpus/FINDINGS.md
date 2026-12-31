# Step C3: Live Real-CHIR Corpus Z3 Branch & VC Prover — Findings Report

**Workspace:** `/tmp/wave29_step_abc/chir_smt_corpus/` (zero repository files modified)
**Runner:** `TMPDIR=/root/cj_build/.tmp_work python3 /tmp/wave29_step_abc/chir_smt_corpus/run.py` (`exit 0`, 9.623s)
**Report JSON:** `/tmp/wave29_step_abc/chir_smt_corpus/report.json`
**Solver:** Z3 `QF_ABV` (`z3.SolverFor('QF_ABV')`), exact bit-vector + array semantics on raw pre-optimization CHIR (`ToCHIRPhase: raw`, `cjc --dump-chir -O0 --lto=full --output-type=staticlib`).

---

## 1. Executive Summary

| Metric | Production Corpus (11 real modules) | Controls (12 negative + 1 positive) |
|---|---:|---:|
| Functions analyzed | **87** | **13** |
| CHIR branch arms (`Branch` + `MultiBranch`) | **320** | **46** |
| Branch arms proved reachable (concrete SAT witness) | **320** (100%) | **44** |
| Branch arms proved dead (UNSAT) | **0** | **2** (`deadAnd` `#4/true`, `deadNested` `#3/true`) |
| Verification conditions (VCs) total | **92** | **15** |
| VCs proved safe (UNSAT across all feasible paths) | **84** | **5** (`safeGuards` 4/4 + `zeroRem` 1/2) |
| VCs with concrete Z3 counterexample | **8** | **10** (10/10 planted VC bugs caught) |
| Reachable loop cuts | **3** (`stealStride` only; 86/87 unbounded) | **0** |
| Negative controls caught | — | **12 / 12** (100%) |
| Positive controls passed (0 false positives) | — | **1 / 1** (`safeGuards`: 10/10 arms, 4/4 VCs) |

### Triage Verdict on All 8 Production Counterexamples
- **True reachable bugs from public entrypoints:** **0**
- **Dead branches in production corpus:** **0** (all 320/320 CHIR branch arms proved reachable with concrete SAT models)
- **Caller-precondition internal helpers:** **8 / 8** (`F-01`..`F-08` across 5 non-public helpers: `rt_sched::stealStride`, `std.collection::HashMapTable.position`, `std.math.numeric::arrIndexAndU32Index`, `std.math.numeric::shiftLeftUInt64`, `std.math.numeric::getAbsBit`). Every single caller of each helper was audited in `.cj` source and confirmed to enforce the exact precondition required to exclude the Z3 counterexample.

### Engine Fixes Applied in `checker.py`
1. Switched `Engine.solver` from generic `z3.Solver()` to `z3.SolverFor('QF_ABV')`: resolved the >15s timeout (`canceled`) on 64-iteration `std.math.numeric::countOnes` (`UInt64`) and `countZero` (`UInt64`), discharging both in <0.02s per query while keeping full bit-vector + array soundness across all 100 functions.
2. Filtered loop-bound cuts by SAT-feasibility (`if self.solve(prev.pc) is not None`): proved `rt_zgc::zForwardingNEntries`'s iteration-66 cut is UNSAT (`0` reachable cuts — loop provably terminates in <= 62 iterations), leaving `stealStride` (Euclid GCD loop at depth bound 3, 3 SAT cuts) as the sole bounded function.

---

## 2. Per-Module Production Corpus Summary

| Module | Package | Dump SHA-256 (prefix) | Funcs | Branch Arms | Reachable | Dead | VCs Total | VCs Proved | Counterexamples | Reachable Cuts |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `rt_zgc` | `rt_zgc` | `18131f3e0b9a` | 14 | 40 | 40 | 0 | 8 | 8 | 0 | 0 |
| `rt_mem` | `rt_mem` | `d6abd8415bba` | 3 | 0 | 0 | 0 | 2 | 2 | 0 | 0 |
| `rt_obj` | `rt_obj` | `cb5a6ba905f6` | 13 | 58 | 58 | 0 | 6 | 6 | 0 | 0 |
| `rt_sync` | `rt_sync` | `bb32adbe394a` | 2 | 2 | 2 | 0 | 1 | 1 | 0 | 0 |
| `rt_sched` | `rt_sched` | `10bf4bc041eb` | 14 | 28 | 28 | 0 | 4 | 3 | 1 | 3 |
| `core` | `std.core` | `3be443606953` | 2 | 18 | 18 | 0 | 1 | 1 | 0 | 0 |
| `collection` | `std.collection` | `6093cbe72f3a` | 6 | 22 | 22 | 0 | 24 | 22 | 2 | 0 |
| `numeric` | `std.math.numeric` | `d360468a4b2c` | 11 | 26 | 26 | 0 | 33 | 28 | 5 | 0 |
| `chir` | `cjcj::chir` | `aa39b8836a6d` | 7 | 55 | 55 | 0 | 8 | 8 | 0 | 0 |
| `sema` | `cjcj::sema` | `49acd86f9e75` | 6 | 27 | 27 | 0 | 0 | 0 | 0 | 0 |
| `utils` | `cjcj::utils` | `728a0dfab836` | 9 | 44 | 44 | 0 | 5 | 5 | 0 | 0 |
| **Total** | **11 modules** | — | **87** | **320** | **320** | **0** | **92** | **84** | **8** | **3** |

### Notable Unconditionally Proved Production Properties
- **`cjcj::chir::SignedMulOverflows`** (`OverflowChecking.cj:337-354`): all 18 branch arms proved reachable; all 4 signed divisions (`maxValue / y`, `minValue / x`, `minValue / y`, `maxValue / x`) proved divisor non-zero across all paths.
- **`rt_zgc::zForwardingNEntries`** (`z_forwarding.cj:140-150`): all 6 branch arms reachable, both shifts (`1u64 << 61u64`, `cap << 1u64`) proved in-range, loop proved to terminate with 0 reachable cuts (`objectCountUpperBound <= 1 << 61` bounds doubling to <= 61 steps).
- **`std.math.numeric::countOnes` & `countZero`** (`big_int.cj:2314-2356`, both `UInt64` and `UInt32` overloads): all 64/32 loop iterations proved free of signed `Int64` addition overflow and shift-range faults without `@OverflowWrapping`.
- **`std.core::Range<Int64>.last` & `isEmpty`** (`range.cj:40-80`): under `Range.init`'s `step != 0` invariant, all 18 branch arms proved reachable and `gap % UInt64(absStep)` proved divisor non-zero (even when `step == Int64.Min`, since `@OverflowWrapping` yields `UInt64(-Int64.Min) == 2^63 != 0`).
- **`std.collection::shiftForCap` & `tableSizeForCapacity`** (`hash_map.cj:33-72`): all 18 branch arms proved reachable and all 18 shift/division VCs proved safe.

---

## 3. Detailed Triage of All 8 Production Z3 Counterexamples

### F-01 — `rt_sched::stealStride` (`division_by_zero`)
- **Location:** `/root/cj_build/wt_010_rt/packages/rt_sched/sched_live.cj:3369`
- **Symbol:** `@_CN8rt_sched11stealStrideHmm` (package-internal `func stealStride(seed: UInt64, n: UInt64): UInt64`, `@OverflowWrapping`)
- **CHIR SSA:** `%10: UInt64 = Mod %0, %9` (blocks `[0, 1]`, arms `[]`)
- **Z3 Counterexample Model:** `{'seed': 0, 'n': 1}` -> `operands = [0, 0]` (`n - 1u64 == 0u64`)
- **Classification:** `caller_precondition_internal_helper`
- **Source Verification:**
  ```cangjie
  func stealStride(seed: UInt64, n: UInt64): UInt64 {
      var stride = 1u64 + seed % (n - 1u64)   // sched_live.cj:3369
  ```
  Sole caller is `sched_live.cj:3482` (`let stride = stealStride(seed >> 24u64, pnum)`), strictly inside `if (pnum > 1u64 && beginSearch(sch, thr))` (`sched_live.cj:3477`). Therefore `n >= 2` holds on every live call path. The inner GCD modulo `x % y` (`sched_live.cj:3374`, `%28`) is guarded by `while (y != 0u64)` and proved safe within the loop bound (`bound=3`, 3 SAT cuts).

---

### F-02 & F-03 — `std.collection::HashMapTable.position` (`bounds`)
- **Locations:**
  - `F-02`: `/root/cj_build/wt_010_stdlib/stdlib/libs/std/collection/hash_map.cj:206` (`%7: UInt32 = Apply @_CNat5ArrayIG_E12getUncheckedHl, %6, %1`, blocks `[0, 1, 2]`, arms `[]`)
  - `F-03`: `/root/cj_build/wt_010_stdlib/stdlib/libs/std/collection/hash_map.cj:210` (`%24: UInt32 = Apply @_CNat5ArrayIG_E12getUncheckedHl, %20, %23`, blocks `[0, 1, 2, 3, 6]`, arms `['#2/false']`)
- **Symbol:** `@_CNac12HashMapTableIG_G0_E8positionHl` (package-internal method on internal `HashMapTable<K, V>`)
- **Solver Assumptions:** `HashMapTable` capacity `this.size` is a power of two in `[8, 2^62)`, with `this.buckets.size == (size if size <= 2^24 else size * 2)`.
- **Z3 Counterexample Models:**
  - `F-02` (`hash_map.cj:206`): `{'this.size': 2305843009213693952, 'this.buckets.size': 4611686018427387904, 'idx': -9223372036854775808}` -> `idx = -9223372036854775808`, `buckets.size = 4611686018427387904` (negative index OOB)
  - `F-03` (`hash_map.cj:210`): `{'this.size': 2305843009213693952, 'this.buckets.size': 4611686018427387904, 'idx': 2305843009213693953}` -> `size + idx = 4611686018427387905 >= buckets.size = 4611686018427387904` (upper-bound OOB on wide table)
- **Classification:** `caller_precondition_internal_helper`
- **Source Verification:**
  ```cangjie
  func position(idx: Int64): Int64 {
      let word = Int64(unsafe { buckets.getUnchecked(idx) })             // hash_map.cj:206
      if (size <= HASHMAP_NARROW_LIMIT) {
          return word & (HASHMAP_NARROW_LIMIT - 1)
      }
      return word | (Int64(unsafe { buckets.getUnchecked(size + idx) }) << 32) // hash_map.cj:210
  }
  ```
  All callers in `hash_map.cj` (`bucketFor` L232, `erase` L319/L331, `get`/probe loops L1108..L2985) initialize `idx = Int64(UInt64(h) >> (shift & 63u64))` where `shift = shiftForCap(size) = 64 - log2(size)` (so `0 <= idx < size`) and step via `(idx + 1) & (size - 1)`. Under `0 <= idx < size`, both `idx` and `size + idx` are strictly within `buckets`.

---

### F-04 — `std.math.numeric::arrIndexAndU32Index` (`wrap`)
- **Location:** `/root/cj_build/wt_010_stdlib/stdlib/libs/std/math/numeric/big_int.cj:2552`
- **Symbol:** `@_CNco19arrIndexAndU32IndexHl` (package-internal `func arrIndexAndU32Index(index: Int64): (Int64, Int64)`, checked arithmetic)
- **CHIR SSA:** `%4: Int64 = Sub %0, %3` (blocks `[0, 1]`, arms `[]`)
- **Z3 Counterexample Model:** `{'index': -9223372036854775808}` -> `operands = [-9223372036854775808, 64]` (signed `Int64` subtraction underflow when `index < Int64.Min + 64`)
- **Classification:** `caller_precondition_internal_helper`
- **Source Verification:**
  ```cangjie
  func arrIndexAndU32Index(index: Int64): (Int64, Int64) {
      return ((index - 64) >> 5, (index - 64) & 0x1F)   // big_int.cj:2552
  }
  ```
  All 6 call sites in `big_int.cj` (`L370`, `L449`, `L458`, `L496`, `L2525`, `L2543`) first reject negative arguments and short-circuit `index < 64` (or `bitLen <= 64`), guaranteeing `index >= 64`. Note that both constant shifts (`>> 5`) and the second `index - 64` on the non-trapping continuation are proved safe.

---

### F-05, F-06, F-07 — `std.math.numeric::shiftLeftUInt64` (`shift_range`)
- **Locations:**
  - `F-05`: `/root/cj_build/wt_010_stdlib/stdlib/libs/std/math/numeric/big_int.cj:2565` (`%15: UInt64 = RShift %0, %14`, blocks `[0, 1, 3]`, arms `['#1/true']`)
  - `F-06`: `/root/cj_build/wt_010_stdlib/stdlib/libs/std/math/numeric/big_int.cj:2568` (`%30: UInt32 = LShift %27, %29`, blocks `[0, 1, 3]`, arms `['#1/true']`)
  - `F-07`: `/root/cj_build/wt_010_stdlib/stdlib/libs/std/math/numeric/big_int.cj:2575` (`%44: UInt64 = LShift %0, %1`, blocks `[0, 1, 4, 7, 5]`, arms `['#1/false', '#4/false']`)
- **Symbol:** `@_CNco15shiftLeftUInt64Hml` (package-internal `func shiftLeftUInt64(int: UInt64, shift64: Int64): (UInt32, UInt32, UInt32)`)
- **Z3 Counterexample Models:**
  - `F-05` (`big_int.cj:2565`): `{'int': 0, 'shift64': 4323455642275676190}` -> `64 - shift64 = -4323455642275676126` (negative shift count when `shift64 > 64`)
  - `F-06` (`big_int.cj:2568`): `{'int': 0, 'shift64': 64}` -> `shift64 - 32 = 32` (exact off-by-one boundary on `UInt32` left shift after non-trapping continuation of line 2565 constrains `1 <= shift64 <= 64`)
  - `F-07` (`big_int.cj:2575`): `{'int': 0, 'shift64': -9223372036854775806}` -> `shift64 < 0` (negative shift count on `int << shift64`)
- **Classification:** `caller_precondition_internal_helper`
- **Source Verification:**
  ```cangjie
  func shiftLeftUInt64(int: UInt64, shift64: Int64): (UInt32, UInt32, UInt32) {
      if (shift64 >= 32) {
          let carry64 = int >> (64 - shift64)                         // big_int.cj:2565 (F-05)
          ...
          left = UInt32(int & 0xFFFF_FFFF) << (shift64 - 32)          // big_int.cj:2568 (F-06)
      } else {
          carry = if (shift64 > 0) { UInt32(int >> (64 - shift64)) }  // big_int.cj:2571 (PROVED SAFE)
                  else { 0 }
          let left64 = int << shift64                                 // big_int.cj:2575 (F-07)
  ```
  Sole caller is `shiftLeftInSitu` at `big_int.cj:3373`, which computes `let shift64 = shift & 0x3F` at `big_int.cj:3346`, strictly guaranteeing `0 <= shift64 <= 63`. Under `0 <= shift64 <= 63`: `shift64 >= 32` gives `1 <= 64 - shift64 <= 32` and `0 <= shift64 - 32 <= 31`; `shift64 < 32` gives `0 <= shift64 <= 31`. Notably, Z3 proved `big_int.cj:2571` (`int >> (64 - shift64)`) and all constant shifts (`>> 32`) unconditionally safe even without the caller precondition.

---

### F-08 — `std.math.numeric::getAbsBit` (`shift_range`)
- **Location:** `/root/cj_build/wt_010_stdlib/stdlib/libs/std/math/numeric/big_int.cj:3735`
- **Symbol:** `@_CNcoUbig_int$9getAbsBitHmRNat5ArrayIjEl` (`private func getAbsBit(vInt: UInt64, vArr: Array<UInt32>, bit: Int64): Bool`, `@OverflowWrapping`)
- **CHIR SSA:** `%10: UInt64 = RShift %0, %9` (blocks `[0, 1, 3]`, arms `['#1/true']`)
- **Z3 Counterexample Model:** `{'vInt': 0, 'vArr.size': 3, 'bit': -9223372036854775808}` -> `UInt64(bit) = 9223372036854775808 >= 64`
- **Classification:** `caller_precondition_internal_helper`
- **Source Verification:**
  ```cangjie
  @OverflowWrapping
  private func getAbsBit(vInt: UInt64, vArr: Array<UInt32>, bit: Int64): Bool {
      if (bit < 64) {
          return ((vInt >> UInt64(bit)) & 1u64) != 0u64   // big_int.cj:3735 (F-08)
      }
      let limbIdx = (bit - 64) >> 5
      if (limbIdx >= vArr.size) { return false }
      let limbBit = UInt32((bit - 64) & 31)
      return ((unsafe { vArr.getUnchecked(limbIdx) } >> limbBit) & 1u32) != 0u32 // L3742 (PROVED SAFE)
  }
  ```
  All 3 callers in `big_int.cj` maintain `bit >= 0`:
  1. `big_int.cj:941`: `var bit = 0; while (bit < totalBits) { ...; bit += 1 }` (`bit >= 0`).
  2. `big_int.cj:4449`: `var bitPos = totalBits - 2; while (bitPos >= 0) { ...; bitPos -= 1 }` (`bitPos >= 0`).
  3. `big_int.cj:3750` (`getAbsBits4`, called from `L4423` & `L4431` under `totalBits >= 32`): first window reads `totalBits - 1` down to `totalBits - firstWidth >= 28 >= 0`; subsequent loop has `bitPos ≡ 3 (mod 4)` with `bitPos >= 0`, so `bitPos >= 3` and `bitPos - i >= 0` for `i in 0..3`.
  Additionally, Z3 proved both the `unsafe { vArr.getUnchecked(limbIdx) }` bounds check and `>> limbBit` shift on `big_int.cj:3742` unconditionally safe for all `bit >= 64`.

---

## 4. Negative & Positive Control Calibration (13 Real Cangjie Programs)

Every control program in `/tmp/wave29_step_abc/chir_smt_corpus/controls/` was compiled through `cjc --dump-chir -O0` and analyzed with the exact same `checker.py` engine.

| Control | Type | Expected Defect | Result | Concrete Z3 Counterexample / Proof |
|---|---|---|---|---|
| `zeroDiv.cj:2` | Negative | `division_by_zero` | **CAUGHT** | `{'x': 10, 'y': 0}` (`x / y`) |
| `zeroRem.cj:2` | Negative | `division_by_zero` | **CAUGHT** | `{'x': 7}` (`29 % (x - 7)`) |
| `indexEnd.cj:2` | Negative | `bounds` | **CAUGHT** | `{'a.size': 8288936391614660608, 'i': 8288936391614660608}` (`i == a.size`) |
| `indexNeg.cj:2` | Negative | `bounds` | **CAUGHT** | `{'a.size': 1, 'i': -9223372036854775808}` (`i < 0`) |
| `shiftHigh.cj:2` | Negative | `shift_range` | **CAUGHT** | `{'x': 0, 'n': 64}` (`x << 64`) |
| `shiftRight.cj:2` | Negative | `shift_range` | **CAUGHT** | `{'x': 0, 'n': 65}` (`x >> 65`) |
| `deadAnd.cj:2` | Negative | `dead_true` | **CAUGHT** | `#4/true` proved UNSAT (`x < 2 && x > 3`) |
| `deadNested.cj:2` | Negative | `dead_true` | **CAUGHT** | `#3/true` proved UNSAT (`x >= 12` then `x == 11`) |
| `addWrap.cj:2` | Negative | `wrap` | **CAUGHT** | `{'x': 9223372036854775807}` (`Int64.Max + 1`) |
| `subWrap.cj:2` | Negative | `wrap` | **CAUGHT** | `{'x': -9223372036854775808}` (`Int64.Min - 1`) |
| `unsignedWrap.cj:2` | Negative | `wrap` | **CAUGHT** | `{'x': 0}` (`0u64 - 1u64`) |
| `unwrapNone.cj:2` | Negative | `unwrap` | **CAUGHT** | `{'x.some': False, 'x.value': 0}` (`x.getOrThrow()`) |
| `safeGuards.cj:2` | Positive | none (safe) | **PASSED** | 10/10 branch arms reachable, 4/4 VCs (`index`, `>>`, `/`, `getOrThrow`) proved safe |
