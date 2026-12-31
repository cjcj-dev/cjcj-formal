# Wave 36 stdlib findings

Paths are relative to `STDLIB_ROOT`. Run `python3 counterexamples.py` from this suite to replay the eight Z3 SAT witnesses below. They use the unmodified source, with a 5000 ms timeout per solver. They are separate from the 360 proof and mutant pairs in `run.py`.

The clearest functional discrepancy is a valid date rejected at the lower year boundary. Other witnesses identify arithmetic outside the signed 64-bit range. For unannotated operations, the checks establish the mathematical overflow only. They do not assume a particular runtime exception or wrapping policy.

## A valid date rejected before nanosecond normalization

**`DateTime.+(Duration)`** calls `checkSecAdd` at `stdlib/libs/std/time/date_time.cj:827`. The lower-bound test at `stdlib/libs/std/time/date_time.cj:1137` throws before the carry at `stdlib/libs/std/time/date_time.cj:830`.

Z3 returns SAT for local January 1 of year −999999999 at 00:00:00.000000001 with a fixed offset of +93599 seconds, plus a duration of −1 ns. The fixed-zone constructor accepts this offset at `stdlib/libs/std/time/timezone.cj:196`. The limit is defined at `stdlib/libs/std/time/constants.cj:110`. `DateTime.ofUnchecked` subtracts the offset at `stdlib/libs/std/time/date_time.cj:991`.

- The stored time is `(sec, ns) = (-31556952000093599, 1)` and the duration is `(-1, 999999999)`. The latter can be constructed as `Duration.Zero - Duration.nanosecond` via `stdlib/libs/std/core/duration.cj:310`.
- The raw seconds sum is `-31556952000093600`, one below `MIN_UTC_SECS`. The nanoseconds sum to exactly 1000000000. Carrying one second gives local seconds `-31556952000000000` and zero nanoseconds, exactly midnight on the first supported day.
- Compute the carry first and check the normalized sum with overflow-safe arithmetic. The proof `time_duration_add` covers inputs that passed the raw guard, so it cannot detect this early rejection.

## Arithmetic boundaries reachable with small objects

Seconds below use the stored AD 1 origin. Each offset is in seconds and can be supplied by a fixed zone.

| Source and symbol | Concrete Z3 SAT witness | Recommended change |
|---|---|---|
| `stdlib/libs/std/time/date_time.cj:800` · `DateTime.addSeconds` | `d.sec=0`, offset 0, `n=-9223372036854775808`. The addition passes line 796. Subtracting the Unix origin gives `-9223372098990372608` before lookup. | Reject seconds outside the possible UTC range before translating to Unix seconds. |
| `stdlib/libs/std/time/date_time.cj:801` · `DateTime.addSeconds` | `d.sec=0`, offset +1, `n=9223372036854775807`. Lookup input fits, but the argument to `checkResultYear` is `9223372036854775808`. | Apply the same UTC range guard before lookup and retain the final local year check. |
| `stdlib/libs/std/time/date_time.cj:749` · `DateTime.addDays` | `d.sec=55808`, offset −1, `n=106751991167300`. The product is `9223372036854720000`. Both checks at line 746 pass. The leftmost sum is `9223372036854775808`, although the checked grouping gives `9223372036854775807`. | Evaluate `d.sec + (seconds + offset)` in the order already checked. Validate the year before decoding. |
| `stdlib/libs/std/collection/array_deque.cj:226` · `ArrayDeque.reserve` | An empty deque of capacity 8 has 7 free slots. Requesting `9223372036854775807` additional elements reaches `grow` argument evaluation with a sentinel-inclusive requirement of `9223372036854775808`. | Reject `additional > Int64.Max - size - 1` before forming the argument. |

The time inputs in this table have out-of-range target years. The defect is that an intermediate can overflow before the intended year rejection. The deque proof `deque_reserve` assumes the sentinel-inclusive request fits.

## Conditional limits on hypothetical backing arrays

These are SAT in the source index arithmetic. Allocation of arrays this large has not been established. No runtime failure on an allocatable array is claimed.

- **`ArrayDeque.grow`** at `stdlib/libs/std/collection/array_deque.cj:157` computes `oldCapacity + (oldCapacity >> 1)`. With capacity `6148914691236517206` and minimum `6148914691236517207`, the computed growth is `9223372036854775809`. Saturate before adding, as in `ArrayList.grow` at `stdlib/libs/std/collection/array_list.cj:2023`.
- **`ArrayDeque.addFirst` and `ArrayDeque.addLast`** at `stdlib/libs/std/collection/array_deque.cj:94` and `stdlib/libs/std/collection/array_deque.cj:113` request one extra slot under wrapping arithmetic. A capacity of `9223372036854775807` and size `9223372036854775806` give a mathematical minimum of `9223372036854775808`. Check the capacity limit before mutating the full buffer.
- **`Array.heapify`** recomputes the left child at `stdlib/libs/std/sort/sort_util.cj:198`, `stdlib/libs/std/sort/sort_util.cj:688` and `stdlib/libs/std/collection/array_list.cj:3538`. With start 0 and parent equal to the last index `4611686018427387904`, `2 * parent + 1` wraps to `-9223372036854775807`. This passes the upper-bound-only loop tests at lines 176, 666 and 3517 respectively. Stop at a leaf by checking `parent < length / 2` before computing child indices.

## Other checks and scope

No additional source discrepancy was confirmed in the modeled math, numeric, overflow, conversion, Unicode, hash or ordered-search paths. Arithmetic intrinsic implementations are opaque to these models. The suite checks wrapper dispatch and arithmetic contracts, plus local invariants for the algorithms it samples.

The original `hash_empty/neg` was an equivalent mutation on legal control bytes. At `stdlib/libs/std/collection/hash_map.cj:113`, `swarMatchEmpty` tests bit 6. Bit 5 gives the same result for both markers. The new mutant tests bit 0 and misclassifies `0xFE` as empty. This is a test correction only.
