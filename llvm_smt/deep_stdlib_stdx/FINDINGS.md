# Findings: deep stdlib and stdx

Sources (read-only): cangjie-runtime `9343ef9de3`, cangjie-stdx `dcdb1b6ea8`.
`python3 run.py` proves 61 models UNSAT, shows 61 mutants SAT, and prints a Z3 SAT witness for each finding below.
The witnesses come from models of the source. None of these defects has been reproduced by running the libraries.

| ID | Location | Symbol | Counterexample | Priority |
|---|---|---|---|---|
| F3 | stdx `src/stdx/net/tls/native/provider_signature.c:1110` | `KeylessEcdsaSign` | `caller_capacity=0`, `max_need=72`, effective 72, `got=8` | High |
| F1 | stdlib `stdlib/libs/std/time/timezone.cj:722` | `parseTZOffset` | `hours=50` | Medium |
| F2 | stdlib `stdlib/libs/std/time/timezone.cj:775-776` | `parseTZRule` | `offset=-3600` | Medium |
| F4 | stdx `src/stdx/net/tls/native/provider_asymcipher.c:337`, `:601` | `KeylessAcDecryptInit`, `KeylessAcEncryptInit` | old key references 2 before, 2 after | Medium |
| F5 | stdx `src/stdx/net/tls/native/provider_signature.c:1139` | `KeylessEcdsaSign` | `siglen=NULL` on success | Low |

## F3: zero ECDSA signature capacity

`sigsize == 0` becomes `max_need`. NULL-buffer size queries have already returned, so a real buffer with capacity zero passes the size check and receives the signature.
**Fix:** delete the replacement, so that `got > sigsize` rejects the call.

## F4: key reference leak in asymmetric cipher init

Both functions take a reference to the new key and overwrite `c->keyData` without releasing the old one. `KeylessSigInitInternal` (`provider_signature.c:608`) does release it first.
The leak needs a second init on the same provider context. Whether OpenSSL's public API reuses a context this way was not checked.
**Fix:** take the new reference, call `KeylessKeyFreeExtern` on the old key if set, then assign.

## F5: ECDSA output leak

The success path calls `free(out)` only inside `if (siglen)`. The API comment says `siglen` must not be NULL, yet the function tolerates it and then leaks.
**Fix:** move `free(out)` before the `if`, or reject NULL on entry.

## F1: transition hours above 24

RFC 8536 version 3 footers allow transition hours from -167 to 167. The Asia/Gaza footer `EET-2EEST,M3.4.4/50,M10.4.4/50` is rejected.
**Fix:** accept up to 167 for transition times, and keep 24 for UTC offsets.

## F2: negative transition times

`parseTZRule` rejects negative times. The America/Nuuk footer `<-02>2<-01>,M3.5.0/-1,M10.5.0/0` needs `/-1`.
**Fix:** accept signed transition times and apply them as signed seconds.

## Model corrections made while finishing this suite

- `hashset_probe` and `hashmap_get_refl` used mutants equivalent to the original. Both now use mutants that change behaviour.
- One model used `gw - 2` where the source has `nw - 2`.
- `wasip3_connect` now matches the current busy check, and `scan_byte` includes the loop-exit condition from the source.
