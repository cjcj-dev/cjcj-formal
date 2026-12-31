# Findings: stdx crypto and TLS

Source: cangjie-stdx `dcdb1b6ea8`. Paths are relative to `src/stdx/net/tls/native/`.
`python3 findings.py` checks the quoted lines, then solves each model with a 5000 ms Z3 limit: current code SAT, recommended fix UNSAT.
The models are handwritten from the quoted lines. None of these defects has been reproduced by running the library.

| ID | Location | Symbol | Defect | Priority |
|---|---|---|---|---|
| W4 | `provider_signature.c:973` | `KeylessRsaSign` | Zero output capacity is treated as sufficient | High |
| W5 | `provider_signature.c:829`, `:1358` | `KeylessRsaDigestMessage`, `KeylessSigDigestSign` | A raw message as long as the digest is signed without hashing | High |
| W3 | `provider_keymgt.c:119` | `KeylessImportRsa` | `bnN` leaks when the exponent conversion fails | Medium |
| W1 | `provider_asymcipher.c:118` | `CtLtSizeT` | Wrong unsigned comparison for operands 2^63 or more apart | Low |
| W2 | `provider_asymcipher.c:145` | `CtSelectSizeT` | Only bit 0 of the mask is used | Low |

## W4: zero RSA signature capacity

- **Counterexample:** `caller_capacity=0`, `modlen=256`, effective capacity 256.
- **Cause:** line 973 replaces `sigsize == 0` with `modlen`, so the `sigsize < modlen` check passes. `sig == NULL` size queries have already returned by then, so `sig` is a real buffer here. `KeylessSigSign` (line 1225) forwards `sigsize` unchanged.
- **Effect:** up to 256 bytes can be written to a buffer whose stated capacity is zero.
- **Fix:** delete the replacement and return 0 when `sigsize < modlen`. F3 below is the ECDSA counterpart.

## W5: raw message mistaken for a digest

- **Counterexample:** `message_length=32`, `digest_length=32`, `digest_sign_raw_message=True`.
- **Cause:** `KeylessSigDigestSign` is registered as `OSSL_FUNC_SIGNATURE_DIGEST_SIGN`, whose input is a message. It forwards that input to `KeylessSigSign`, and `KeylessRsaDigestMessage` skips hashing whenever the length equals the digest length.
- **Effect:** the RSA signature of a 32-byte message under SHA-256 covers the message bytes, not their hash. Standard verification fails, and the caller chooses the value used as the digest.
- **Reach:** any provider caller that signs a message of exactly digest length. The comment at line 1357 says callers are expected to pre-hash, which does not match the registered operation. I did not establish that the stdx TLS handshake produces such a length.
- **Fix:** record the operation in the context. Always hash for digest-sign; for plain sign, require `tbslen == hashLen`.
- **Check separately:** the ECDSA path passes `tbs` to the callback without hashing. Whether the callback hashes was not determined.

## W3: BIGNUM leak in RSA import

- **Counterexample:** `get_BN(pN)=true`, `get_BN(pE)=false`.
- **Cause:** the `&&` at line 119 allocates `bnN`, then falls through to the octet-string path. That path returns at every exit without freeing it.
- **Reach:** needs parameters where N is an integer and E is not convertible.
- **Fix:** call `DYN_BN_free` on `bnN` and `bnE` before the fallback.

## W1: `CtLtSizeT`

- **Counterexample:** `a=2^63`, `b=0` returns `0xFFFFFFFF`, meaning `a < b`.
- **Cause:** the top bit of `a - b` is the unsigned borrow only when the operands differ by less than 2^63.
- **Reach:** the only caller (line 207) compares a separator index with 10, so realistic buffer sizes do not trigger it. The suite's law proves the function correct for operands below 2^63.
- **Fix:** use the top bit of `a ^ ((a ^ b) | ((a - b) ^ b))`.

## W2: `CtSelectSizeT`

- **Counterexample:** `mask=2`, `a=1`, `b=0` returns 0. The comment promises `a` for every non-zero mask.
- **Reach:** the two callers (lines 198 and 215) appear to pass all-zero or all-one masks, so this is a contract mismatch.
- **Fix:** derive the bit from `(mask | (0u - mask)) >> 31`, or document that masks must be 0 or all ones.

## Related findings in the same files

F3, F4 and F5 are described with their counterexamples in `llvm_smt/deep_stdlib_stdx/FINDINGS.md`:
`KeylessEcdsaSign` zero capacity (`provider_signature.c:1110`), key reference leak on repeated init (`provider_asymcipher.c:337` and `:601`), and an output leak when `siglen` is NULL (`provider_signature.c:1139`).
