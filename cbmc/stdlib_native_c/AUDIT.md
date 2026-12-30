# Audit: std time / convert / core native C helpers

Source: `/root/cj_build/wt_009_stdlib` at `58b58b32f2`. Paths are relative to that repository.
Every harness `#include`s the unmodified production `.c` file.

## Scope: three files are not what the task brief described

| File | Brief | Actual content |
|---|---|---|
| `stdlib/libs/std/time/native/timezone.c` | TZif v1/v2/v3 parser | One getter, `CJ_TIME_GetLocalTimeZoneProperty` (:24), with Android, OHOS and "return NULL" variants |
| `stdlib/libs/std/convert/native/floatparse.c` | Decimal/hex parser | Length-delimited wrapper around libc `strtod_l`/`strtof_l` (:42); no digit, exponent or mantissa code |
| `stdlib/libs/std/core/native/string_utf8.c` | Decoder/validator | Encoder only, `CJ_CORE_FromCharToUtf8` (:36) |

**The TZif parser is Cangjie code, `stdlib/libs/std/time/zone_info_read.cj`. It is not covered here**: header counts, transition
and type arrays, leap seconds and the POSIX footer remain unverified by this suite.

## Findings

Severity reflects whether current code can reach the defect. No memory-safety defect was found that valid
Cangjie strings can trigger in the checked bounds. FIND builds are reported by the runner and never gate.

| Define | Location | Counterexample | Effect | Reachability |
|---|---|---|---|---|
| [FIND] `FIND_LASTINDEX_MISS` | `stdlib/libs/std/core/native/string_strstr.c:128` | `LastIndexOfByte({1}, 1, 2)` | `start--` forms `orgStr - 1` and compares it: undefined behaviour (C11 6.5.6p8). CBMC only; no wrong result seen from GCC or Clang | Any one-byte `LastIndexOfString` that misses with `start == 0` (`stdlib/libs/std/core/native/string.c:166`) |
| [FIND] `FIND_LASTINDEX_NULL` | `stdlib/libs/std/core/native/string_strstr.c:126` | `LastIndexOfByte(NULL, 0, 0)` | `NULL - 1 >= NULL` holds, so `:129` reads an invalid address and crashes | Direct callers only: `stdlib/libs/std/core/native/string.c:161` rejects it, since a one-byte needle needs a non-empty haystack |
| [FIND] `FIND_EMPTY_NEEDLE_NULL` | `stdlib/libs/std/core/native/string_strstr.c:98` (same code at :71) | `RabinKarpR({1}, 1, NULL, 0)` | NULL passed to `memcmp`, declared nonnull: undefined behaviour | `LastIndexOfString` with `subSize == 0` and `subStr == NULL` (`stdlib/libs/std/core/native/string.c:161-173` has no NULL check) |
| [FIND] `FIND_COUNTINDEX_OVERFLOW` | `stdlib/libs/std/core/native/string_strstr.c:181` | `orgSize = INT64_MAX` | `orgSize + 1` overflows inside the overflow guard itself | Not with a real string |
| [FIND] `FIND_HASHREV_OVERFLOW` | `stdlib/libs/std/core/native/string_strstr.c:41` | `strSize = INT64_MIN` | `strSize - 1` overflows; the wrapped index is then dereferenced | Not reachable: `stdlib/libs/std/core/native/string.c:161` rejects negative sizes |
| [FIND] `FIND_SURROGATE` | `stdlib/libs/std/core/native/string_utf8.c:45` | `c = 0xD800` | Returns 3 and writes `ED A0 80`, which is ill-formed UTF-8, instead of -1 | Only if a caller passes a non-scalar value; `Rune` excludes surrogates (`stdlib/libs/std/core/native/print.c:141`) |
| [FIND] `FIND_STRTOD_EMPTY` | `stdlib/libs/std/convert/native/floatparse.c:97` | `CJ_STRTOD("")` | Returns a heap `0.0`; `CJ_STRTOD_LEN` rejects empty input | Declared at `stdlib/libs/std/convert/parsable.cj:19`, no caller in this tree |

No `.cj` file in this tree calls the `CJ_CORE_*String` entry points; they are kept as exported ABI.

Build note: GCC cannot assemble `stdlib/libs/std/core/native/string_strstr.c:167,169`, because it emits the `std.core:...` alias labels
unquoted. Clang builds them. The harness undefines `__ELF__` for GCC only, which hides just those aliases.

Suggested fixes: loop on an index, `for (int64_t i = orgSize; i-- > 0;)`, which removes both `LastIndexOfByte`
defects; return early when `sub->size == 0`; test `orgSize >= SIZE_MAX / sizeof(int64_t)` without adding 1;
return -1 for surrogates; reject `*str == '\0'` in `CJ_STRTOD`.

## What is checked

| Harness | CBMC bounds | Sanitizer run (GCC and Clang) |
|---|---|---|
| timezone | Android lengths error, 0, 1, 2, 47, 90, 91; OHOS lengths 0, 1, 32, 62, 63; every failure path; content concrete | 60,000 rounds, all lengths, random content |
| floatparse | Free bytes, len 1, 2, 5; len 511, 512, 513 across the stack/heap switch; malloc and `newlocale` failure | 40,000 rounds against direct libc calls, plus hex, NaN, Inf, exponent and embedded-NUL cases |
| UTF-8 encoder | Every 32-bit input except surrogates | Whole codespace, surrogates excluded |
| Search | Haystack up to 5 and needle up to 3 bytes; hash collisions; every size pair that must be rejected | 60,000 rounds against naive oracles, haystack up to 39 bytes |
| Byte search/count | 0 to 3 free bytes | Up to 4,999 bytes, including the `>= 1024` path (:145) |

Properties: bounds, pointer validity, signed overflow, exact results, untouched output on reject, and heap and
`dlopen` balance.

## Limits

- libc float parsing is modelled in CBMC (any stop point, any value). It runs for real only under the sanitizers.
- Needles of 2+ bytes are proved over a two-symbol alphabet; free bytes made SAT exceed 25 s. The sanitizer runs
  use wider byte ranges.
- The `>= 1024` counting path has no CBMC proof.
- `--unsigned-overflow-check` is off: the Rabin-Karp `uint32_t` hash wraps by design.
- Locale initialisation is checked single-threaded only.
- Platform getters are stubs assumed to NUL-terminate. If `OH_TimeService_GetTimeZone` filled all 64 bytes, the
  `strdup` at `stdlib/libs/std/time/native/timezone.c:49` would over-read; the timezone negative control demonstrates this.

## Evidence

- CBMC 5.95.1 and 6.4.1: 57 proofs and 3 negative controls pass, 19/19 gating checks, slowest proof 3.0 s, about
  18 s in total on 4 cores.
- Mutation check on temporary copies: 15 of 15 seeded faults in the four production files are caught by both the
  sanitizers and CBMC. One initially survived (dropping `memcmp` at `stdlib/libs/std/core/native/string_strstr.c:80`), which led to the
  hash-collision case.

## Running

    python3 cbmc/stdlib_native_c/run_cbmc_stdlib_native_c.py [--require-cbmc] [--cbmc PATH] [--stdlib DIR]

Without `cbmc` the runner says so, runs the sanitizer checks only and still exits 0. CI should pass `--require-cbmc`.
