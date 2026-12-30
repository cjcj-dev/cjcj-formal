# stdx fuzz / net / crypto C: audit

The harnesses `#include` the production C files; nothing is transcribed.

    python3 cbmc/stdx_fuzz_net_c/run_cbmc_stdx_fuzz_net_c.py --stdx <stdx> [--cbmc PATH] [--require-cbmc]

Exit status: 0 pass, 1 failure, 2 setup error. `[FIND]` probes never affect it.
Without cbmc on the machine the proofs are skipped and the runner says so;
`--require-cbmc` makes that an error.

## Finding

**[FIND] `FIND_CTX_LEAK`: `src/stdx/net/tls/native/ciphers.c:74-76`.**
`CJ_TLS_DYN_GetAllCipherSuites` returns NULL without `DYN_SSL_CTX_free(ctx)`
when `SSL_CTX_get_ciphers` yields NULL (failure or unresolved symbol). The later
error returns (lines 81 and 86) do free it. Impact: one `SSL_CTX` leaked per
failing call; no memory corruption. Fix: free `ctx` before that return.
Reproduced by the native build and by CBMC; with the fix applied to a scratch
copy, neither reproduces it and the suite still passes.

## What is checked

"Native" is gcc and clang with ASan+UBSan and exact-size heap buffers. Every
CBMC job uses unwinding assertions and must finish within 15 s.

| File | CBMC bounds | Native |
|---|---|---|
| `crypto_wasm.c` | 38 jobs, below | 4532 cipher round trips, GB/T 32907 and RFC 8998 GCM vectors, corrupted data, forged tags, nonce reuse |
| `utf8_fix.c` | every input of length 1-6: consumed count in range, tail is an untouched truncated sequence, repaired prefix is well-formed (RFC 3629), valid input unchanged, idempotent | 13,177,742 inputs |
| `ciphers.c`, `versions.c` | suite counts -1..3 with any allocation or lookup failing: no leak (except the finding), no bad access; protocol values up to INT_MAX | 222,368 failure patterns, protocol values 0x80000000 and 0xFFFFFFFF |
| `utils.c` (JSON) | `CJ_ReadString` on every input of length 1-6 against an independent scanner; `CJ_JSON_FloatPrint` with destSize 1, 8, 32 | 17,143,008 scans, 100,000 floats |

`crypto_wasm.c` jobs:

- PKCS#7 `CheckPadding` on any block; `RandomBytes` for lengths 0, 1, 256, 257, 600 with any `getentropy` request failing.
- The real `ExpandKey`, `CryptBlock` and `MultiplyHash`: memory safety.
- ECB/CBC update with exactly-sized output, input lengths 1, 16, 17; ECB/CBC final with a 16-byte buffer.
- CTR/OFB/CFB update, lengths 1 and 17.
- GCM with nonce sizes 1, 12, 16, 17, 128: text limit, single use of a nonce; GCM ctrl for any type and argument.
- Argument and not-ready rejection in every mode.

## Limits

- The brief mentions AES, HMAC and PBKDF2. `crypto_wasm.c` has none of them: it holds secure random and SM4 in ECB/CBC/CTR/OFB/CFB/GCM.
- Cipher update/final proofs are single steps from any context satisfying `check_context`. They replace the three primitives above with contracts (operands accessible, result arbitrary), so CBMC proves memory safety and state handling, not SM4 or GHASH correctness. Correctness rests on the native vectors and round trips.
- The oversize check is proven for every rejected int64 in CTR/OFB/CFB/GCM. In ECB/CBC only INT64_MIN, -1, INT32_MAX-15 and INT64_MAX are checked.
- Unsigned-overflow checking is off for `crypto_wasm.c`, which wraps deliberately.
- OpenSSL, libc formatting and locale calls are stubs under CBMC. OpenSSL is a stub natively too; no real TLS library is exercised.
- Not covered: timing side channels, concurrency.

## Do the checks detect faults?

Negative controls, run every time, natively and under CBMC: final buffer one
byte short, UTF-8 and JSON reads past the allocation, a TLS caller that forgets
to free the names. All are caught.

One-off seeded faults in scratch copies, run through `--stdx`; all six were caught:

| Seeded fault | Native | CBMC |
|---|---|---|
| GCM nonce limit off by one | missed | caught |
| decrypt never holds back the last block | caught | caught |
| UTF-8 truncation bound off by one | caught | caught |
| cipher array one element short | caught | caught |
| suite struct not freed on name failure | caught | caught |
| JSON `\u` bound off by one | caught | caught |

## Observations from reading (no probe)

- `utils.c:34,131-132`: if `newlocale` fails, `CJ_JSON_FloatPrint` formats in the current locale; a comma-decimal locale would then produce invalid JSON.
- `CJ_TLS_DYN_GetAllCipherSuites` silently omits suites whose allocation or name lookup fails, so callers cannot tell a short list from a complete one.
- `ciphers.c:79`: `ciphersCount + 1` overflows only for a count of INT_MAX, which the stub does not produce.
