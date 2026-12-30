# stdx TLS native code: keys/certificates, DH parameters, errors, provider helper

The harnesses `#include` the production files from the stdx checkout and replace only OpenSSL. Paths below are relative to
`src/stdx/net/tls/native/`.

| Harness | Production source | CBMC proofs |
| --- | --- | --- |
| `harness_tls_keys_certs.c` | `tls_keys_certs.c` (and `StdXCopyBytes` in `native_memory.h`) | 12 |
| `harness_dhparam_errors.c` | `dhparam.c` and `errors.c` in one unit | 7 |
| `harness_provider_rootca.c` | `provider_helper.c` | 4 |

`crypto/x509/native/rootca.c` is entirely inside `#ifdef _WIN32`, so on Linux it is an empty unit. **It is not verified here.**

Run `python3 cbmc/stdx_tls_impl_c/run_cbmc_stdx_tls_impl_c.py`. It uses gcc and clang with ASan+UBSan, and CBMC from `$PATH`
or `/tmp/cjcj_ext_tools`. A missing CBMC is an error, not a skip.

## Verified properties

Every OpenSSL call that can report failure, and every production `malloc`/`calloc`, may fail. The exception is listed under
Limits.

**tls_keys_certs.c**
- BIO, X509, EVP_PKEY, EVP_PKEY_CTX, BIGNUM, X509_SIG, secure buffers, DER buffers and heap blocks are released exactly once on
  every path. References handed to `SSL_CTX` and `X509_STORE` balance after teardown.
- A certificate or key is installed if and only if 1 is returned. A failure is recorded in the exception or in `DynMsg.found`.
- Certificates: NULL, empty and `INT_MAX` or longer input is rejected before any read. Private keys: NULL, empty and
  `SIZE_MAX`. Input is never read past its length.
- A key recognised as encrypted PKCS#8 is never decoded as a plain key.
- The keyless path accepts RSA and EC only, terminates its parameter list and restores the thread `DynMsg` on every path.
- `CJ_TLS_DYN_GetPeerCertificate`: count and chain agree, every entry is initialised, more than 256 entries are refused.
- `CJ_TLS_DYN_VerifyCallback` fails closed: it accepts only when the user callback ran and accepted.
- `CJ_TLS_DYN_SetClientVerifyMode` never drops `SSL_VERIFY_PEER` when verification or a client certificate was requested.

**dhparam.c, errors.c**
- The parsed parameters are owned by `SSL_CTX` on success and freed on failure. Defaults apply only without user parameters.
- `message` is the only owned part of an exception: exactly one allocation is live while it is set, and none after clearing.
- The 16-byte code buffer always fits, because the reason is masked to 12 bits. BIO data is copied by length, so a failed
  terminator write is harmless.
- `HandleError` always leaves a message. Native runs compare the exact text, including the cut-off at 100 queued errors.

**provider_helper.c**
- The key id is 64 lower-case hex digits of the digest plus a NUL. Other buffer sizes are refused and failure writes nothing.
- Issuer and serial are both hashed. Certificate, DER buffers and the returned id have one owner on every path.
- Accessors expose the modulus for RSA only and accept NULL. Curve names map to 256, 384, 521 or 0 for any 15-byte name.

## Findings

Each has a non-blocking `-DFIND_*` probe that fails natively and under CBMC on the current source. With a trial fix applied to a
scratch copy, every probe stopped failing and the main suite still passed.

| Probe | Location | Finding | Severity |
| --- | --- | --- | --- |
| [FIND] `FIND_EMPTY_KEYLESS_ID` | `tls_keys_certs.c:441` | The result of `CertIssuerSerialSha256Hex` is ignored. If it fails, the keyless key is installed with an empty `KEYLESS_ID` and 1 is returned, so configuration succeeds with a key id that does not identify the certificate. Fix: free the buffer, report, return 0. | medium |
| [FIND] `FIND_TRUST_ALL_REF_LEAK` | `tls_keys_certs.c:529-530` | `X509_up_ref` runs even if `sk_insert` failed or the chain could not be allocated. The peer certificate leaks once per affected handshake. Fix: take the reference only after a successful insert. | low, needs allocation failure |
| [FIND] `FIND_LOST_ERROR` | `errors.c:103`, `errors.c:144` | If copying the text fails, or no BIO is available for an alert, `CheckNotNull`, `CheckOrFillException` and `HandleAlertError` can leave the exception empty; a failed copy also drops an earlier message. `HandleError` has a fallback. Cangjie then shows only its generic text. | low |
| [FIND] `FIND_STALE_KEY_ERROR` | `tls_keys_certs.c:151` | If the PKCS#8 probe cannot create or fill its BIO, it records an error, decoding continues, and 1 is returned with the error still set. `handshake.cj` checks only the return value. | low |
| [FIND] `FIND_PASSWORD_NUL` | `tls_keys_certs.c:37-39` | `CjPemPasswordCb` counts the terminating NUL, so OpenSSL would use a password one byte too long. | latent, every caller passes NULL |
| [FIND] `FIND_CUSTOM_VERIFY_NULL_CTX` | `tls_keys_certs.c:739` | `CJ_TLS_DYN_SetCustomVerifyMode` lacks the NULL context check that its siblings have. | latent |
| [FIND] `FIND_DH_NULL_DYNMSG` | `dhparam.c:25`, `dhparam.c:45` | `dynMsg->found` is read without the NULL check that `InitBioWithPem` has. | latent, callers pass one |

Documentation only: `provider_helper.c:88` says `CertIssuerSerialSha256Hex` returns 0 on success. It returns 1.

## Controls

- **Negative:** each harness is rebuilt with one production cleanup call removed (`X509_free`, `EVP_PKEY_free`,
  `OPENSSL_secure_free`). gcc, clang and CBMC must all report the leak.
- **Reachability:** every CBMC scenario is repeated with a false assertion at its end, which must fail.
- **Stub drift:** if the OpenSSL headers are installed, each harness is also compiled against the real `opensslSymbols.h`.

## Limits

- Bounded: inputs up to 8 bytes, chains of up to 2 entries, up to 2 queued errors, 3-byte passwords. Native runs go up to
  256 entries, 150 errors and 5000-byte passwords. The proofs say nothing beyond the bounds.
- Private key lengths from `INT_MAX` to `LONG_MAX` are not exercised.
- OpenSSL behaviour is a model. Parsing, key and certificate matching, and thread safety are not covered.
- In CBMC the text written to a BIO is abstracted to its length; the text itself is checked natively only.
- `errors.c` and the digest helper are modelled in the keys harness, and `InitBioWithPem` in the DH harness. Each is verified
  in the harness that includes it.
- In verify callbacks `X509_up_ref` is assumed to succeed. `DynMsg` is NULL there, so unresolved symbols are not modelled.
