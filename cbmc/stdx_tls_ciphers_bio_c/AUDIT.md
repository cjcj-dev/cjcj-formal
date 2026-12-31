# stdx TLS native code: buffer BIO, ALPN, sessions

The harnesses `#include` the production files from the stdx checkout and replace only OpenSSL (and, for `tls_bio.c`, the
exception helpers of `errors.c`). Paths below are relative to `src/stdx/net/tls/native/`.

| Harness | Production source | CBMC proofs |
| --- | --- | --- |
| `harness_tls_bio.c` | `tls_bio.c` | 10 |
| `harness_alpn.c` | `alpn.c` | 8 |
| `harness_sessions.c` | `sessions.c` | 5 |

No other `cbmc/stdx_*` suite includes these files. `ciphers.c` is not here because `cbmc/stdx_fuzz_net_c` already covers it.
`cbmc/harnesses/harness_tls_sessions.c` already covers `SetSession` and `AddSession`; the callbacks, the id functions and the
id-context functions of `sessions.c` are new.

Run `python3 cbmc/stdx_tls_ciphers_bio_c/run_cbmc_stdx_tls_ciphers_bio_c.py`. It uses gcc and clang with ASan+UBSan and CBMC
from `/tmp/cjcj_ext_tools`, then `$PATH`. A missing CBMC is an error, not a skip. Limits: 15 s per proof, 40 s in total.

## Verified properties

**tls_bio.c**
- A `BIO_METHOD` is returned only with all six callbacks registered. Every failure is reported and frees the half-built method,
  is not cached, and releases the lock.
- `BioRead` and `BioWrite` move exactly min(request, remainder) bytes in order and touch nothing else, also for a request of
  `INT_MAX`. Mapped sizes 0, 1, 4 and 8 with every request size 0 to 8.
- End of file is reported only when flagged; otherwise an empty or full mapping asks for the matching retry.
- `Unmap` returns the bytes moved and drops the pointer, so the caller may free its buffer. A rejected `Map` changes nothing.
- `BioData` is freed exactly once. NULL BIOs, BIOs without data and negative lengths are refused.

**alpn.c**
- The context owns an exact copy of the server list. It is freed exactly once on every failure path, on replacement and on
  context teardown. Lengths 0 and `INT_MAX` or more are refused before any read.
- The selection callback answers OK only for a negotiated protocol, which points into the context's list. No match is fatal and
  leaves the output alone; no server list means NOACK.
- OpenSSL's inverted result of `SSL_CTX_set_alpn_protos` is translated correctly.

**sessions.c**
- Session references and DER buffers balance on every path of every function. The caller keeps its own reference.
- The user callbacks only see ids of 1 to 32 bytes (0 to 32 for a client's new session). Lengths 0, 1, 32 and 33 are tried.
- The lookup callback returns a private copy, releases the reference it got from `find`, and clears OpenSSL's copy flag.
- The stateless mode turns the cache off and installs no callbacks. A missing symbol installs nothing.

## Findings

None is reachable through the current callers (`stream.cj` maps fixed buffers of `BUFFER_SIZE`). All are latent, reproduced by a
`-DFIND_*` build, and never affect the exit code. Statements about what OpenSSL 3 itself does were not tested here.

| Probe | Where | What |
| --- | --- | --- |
| `FIND_UNMAP_TRUNCATION` | `tls_bio.c:277` | `(int)data->position`: after more than 2 GiB in one mapping the count is negative and `tls-impl.c:208`, `:214` drop it. The harness sets the position directly. |
| `FIND_DESTROY_RESULT` | `tls_bio.c:61`, `:51` | `BioDestroy` returns 0 on success and 1 for NULL, the inverse of the `BIO_METHOD` convention. OpenSSL 3 ignores the value. |
| `FIND_PUTS_NULL` | `tls_bio.c:182` | `strlen(text)` without the NULL check `BioWrite` has. Nothing calls `BIO_puts` on this BIO. |
| `FIND_CLEAR_DANGLING` | `alpn.c:135-139` | The old list is freed before its slot is cleared. If the clear failed, `SSL_CTX_free` would use and free it again (`alpn.c:51`). OpenSSL 3 cannot fail to overwrite a slot in use. |
| `FIND_UPREF_IGNORED` | `sessions.c:128` | `CJ_TLS_DYN_IncrementUse` ignores a failed `SSL_SESSION_up_ref` and returns void, so the caller would release a reference it never got. |

Seen while reading, not tested: `CopySession` lets `SetSession` and `AddSession` install a session OpenSSL has marked as not
resumable, because that mark is not part of the DER encoding. This looks intended, but it also covers sessions ended by a fatal
alert, which TLS 1.2 says must not be resumed.

## How the checks are checked

- `-DNEGATIVE_CONTROL` removes one production cleanup per file and must fail with "every object released exactly once".
- `-DREACHABILITY` must fail at the end of every CBMC scenario, so no proof is vacuous.
- With OpenSSL headers installed, each harness is also compiled against the real `opensslSymbols.h`.
- 32 one-line mutants of the production files were tried by hand on a copy; all are caught. They are not part of the runner.

## Limits

- Everything runs in one thread. Lock balance is checked; the double-checked initialisation in `tls_bio.c` and `alpn.c` is not
  checked for races, and CBMC treats atomics as plain accesses.
- OpenSSL is modelled, not executed. The ALPN matching itself (`SSL_select_next_proto`) is a stub with an arbitrary result.
- CBMC runs `alpn.c` with a fresh index each time. Natively the index is cached for the process, so its failure is tried once.
