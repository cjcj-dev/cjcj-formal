# stdx native code: zlib, tar metadata, X.509

The harnesses `#include` the production files from the stdx checkout and model only what those files call: zlib, the system calls
and OpenSSL behind `dynamicLoader`. No other `cbmc/stdx_*` suite includes these three files.

| Harness | Production source | CBMC proofs |
| --- | --- | --- |
| `harness_zlib.c` | `src/stdx/compress/zlib/native/zlib.c` | 9 |
| `harness_tar.c` | `src/stdx/compress/tar/native/tar_native_unix.c` | 4 |
| `harness_der_cert.c` | `src/stdx/crypto/x509/native/der_cert.c` | 29 |

Run `python3 cbmc/stdx_crypto_compress_c/run_cbmc_stdx_crypto_compress_c.py`. It uses gcc and clang with ASan+UBSan and CBMC from
`/tmp/cjcj_ext_tools`, then `$PATH`. Each proof also has a reachability run that must fail, so that it cannot pass vacuously.
Limits: 15 s per proof, 40 s in total.

## Verified properties

**zlib.c**: init arguments arrive in order; the remainders are exact and never grow; 32-bit lengths are not truncated; zlib gets only
the caller's ranges; the state and the stream are released once, also after a failed init; NULL and uninitialised streams are refused
where the code checks for them. Buffers of 0, 1, 4 and 8 bytes, two steps and a flush.

**tar_native_unix.c** (the non-WASI half): permission bits, uid and gid are exact or -1; an owner setter changes one id of the link and
nothing else; a failed call changes nothing; bad arguments are refused before any system call, except for the time setters.

**der_cert.c**: every object is released exactly once with its own destructor, for any combination of failing calls and missing symbols;
a returned certificate is complete and signed last; SAN and key-usage lists are exact copies; only roots become trust anchors; the
result of a verification is success only if the verifier said so at the requested time; keys and names with trailing data are refused.
Lists of 3 entries, up to 3 roots and 3 intermediates.

In all three, a call in which nothing was made to fail has to succeed. 13 hand-made source mutations (off-by-one bounds, removed releases,
swapped fields, `lstat` replaced by `stat`, ignored results), run on a copy of the checkout, all made the runner fail.

## Findings

The `FIND_*` builds reproduce them; the runner prints file and line. They never change the exit code.

| Probe | Status |
| --- | --- |
| `FIND_CHMOD_FOLLOWS_LINK` | most serious: the C function and the kernel were checked on real files, the path through `tar.cj` only by reading |
| `FIND_TIME_TRUNCATED` | real, also seen on real files |
| `FIND_EKU_UNKNOWN_DROPPED` | real, a caller cannot tell "unknown purposes only" from "no restriction" |
| `FIND_STATIC_NAME` | real for threads that build tar entries at the same time; the probe shows the shared buffer, not the race |
| `FIND_SAN_OOM_SILENT` | real, but needs memory exhaustion |
| `FIND_DEVICE_SIGN`, `FIND_TIME_NULL_PATH`, `FIND_STALE_BUFFERS`, `FIND_OUTPARAM_NULL`, `FIND_SETTERS_NULL`, `FIND_EKU_RESULT_NULL`, `FIND_CONTENT_ADVANCED`, `FIND_EXT_STRING_NULL` | latent, not reached by the current Cangjie callers |

## Limits

- None of the three files wipes a secret itself. The suite proves that a refused private key goes through `EVP_PKEY_free`; that this
  wipes the key is an assumption about OpenSSL.
- zlib, OpenSSL and the kernel are models. The runner checks the stub declarations and constants against the installed headers.
- Release functions are assumed to resolve. If `dynamicLoader` cannot find one, the object leaks.
- The WASI half of the tar file and `tar_native_win.c` are not covered.
