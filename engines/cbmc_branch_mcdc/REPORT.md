# Step A Part 2 — C branch and MC/DC coverage

**Production C reached 4764/5250 (90.7429%)**, up from 3994/5250 (76.0762%). The extensions covered 770 additional outcomes. LLVM MC/DC increased from 535/962 (55.6133%) to 761/962 (79.1060%). The bounded CBMC profile reached 869/4468 (19.4494%) branch outcomes and 5789/49459 (11.7046%) MC/DC goals.

Clang 20.1.2 ran 46 harnesses in 49 configurations. JSON stream, network strerror and writev each have two variants. Thirty native drivers extended 31 configurations. Each extended executable runs the original main first. All original and extended runs passed, including a separate ASan and UBSan run with leak detection off. No new production C defect was confirmed. A zero counter alone is insufficient evidence of a bug.

The primary denominator is the sum of production .c file summaries per compiled configuration. It counts a source again each time a different harness or variant compiles it. The gate excludes harness code, headers, extra drivers and six model or ABI harnesses. OS, runtime, OpenSSL and other external calls use the suites’ existing mocks. The tar extensions also inject simulated lookup, allocation and open failures.

Across 33 distinct production files, directly mapped source outcomes increased from 3124/3842 (81.3118%) to 3601/3842 (93.7272%). This secondary measure takes the union by file, source span and true/false side. It excludes macro expansions and includes raw folded regions, so its denominator differs from LLVM’s summary.

The runtime coverage comes from C translations of rt_obj, rt_loader and rt_eh code, including proposed guards, plus ABI checks for runtime structures. The writev variants simulate rt_net dispatch. The suite contains no directly compiled rt_api, rt_sys or rt_net implementation C files. These measurements cannot establish coverage of the Cangjie implementations.

CBMC 6.6.0 ran the first positive selector for each configuration, 49 branch and 49 MC/DC jobs. The full suite declares 1,021 selector combinations per criterion. The default coverage profile caps some loop bounds for runtime. See each job’s selectors, unwind and suite_unwind in cbmc_coverage.json. No negative controls or native extensions enter the CBMC profile. The parser checks totalGoals and goalsCovered, then excludes entry points from branch totals. CBMC measures reachability within the chosen bounds. Its MC/DC goals and LLVM’s executed condition independence pairs use different denominators. A dash means no measured goals. The socket reference-count branch job uses --unwind 1 with reset_alloc_tracker.0:5 so its four-slot setup completes. This rerun replaced the initial 0/80 result in the formal aggregate. The MC/DC reruns with longer setup for that harness and a higher bound for X.509 DER timed out. Their completed lower-bound MC/DC results are retained below.

* `harnesses/harness_sockbuf_refcnt.c` reached 52/80 production branches and 0/1039 MC/DC goals. The short unwind bound limits setup and execution.

* `stdlib_io_fs/harness_x509_der.c` reached 27/234 production branches and 0/2558 MC/DC goals. The short unwind bound limits setup and execution.


## Coverage by scope

| Scope | LLVM before | LLVM after | LLVM MC/DC | CBMC branch | CBMC MC/DC |
|---|---:|---:|---:|---:|---:|
| Production C (gate) | 3994/5250 | 4764/5250 (90.7429%) | 761/962 | 869/4468 | 5789/49459 |
| Runtime C models and ABI | 1099/1440 | 1166/1440 (80.9722%) | 136/146 | 131/558 | 1011/5159 |
| All original C including harnesses | 11653/15313 | 12510/15313 (81.6953%) | 1234/1535 | 1748/6972 | 18059/102700 |

## All 46 harnesses

| Harness under cbmc/ | LLVM before | LLVM after | LLVM MC/DC | CBMC branch | CBMC MC/DC |
|---|---:|---:|---:|---:|---:|
| `binary_parsers/harness_elf_parser.c` (model/ABI) | 187/242 | 188/242 (77.6860%) | 22/23 | 30/106 | 113/433 |
| `binary_parsers/harness_macho_parser.c` (model/ABI) | 199/262 | 208/262 (79.3893%) | 35/35 | 23/76 | 117/394 |
| `binary_parsers/harness_pe_parser.c` (model/ABI) | 222/274 | 227/274 (82.8467%) | 32/32 | 49/108 | 523/898 |
| `binary_parsers/harness_stackmap_demangle.c` (model/ABI) | 283/330 | 288/330 (87.2727%) | 27/30 | 17/162 | 89/1825 |
| `cjcj_runtime_c_abi/harness_rt_c_abi.c` (model/ABI) | 27/56 | 27/56 (48.2143%) | 0/4 | — | 29/60 |
| `ext/harness_array_blocking_queue.c` | 3/4 | 3/4 (75.0000%) | 1/2 | 4/4 | 98/190 |
| `ext/harness_json_stream.c` | 82/288 | 198/288 (68.7500%) | 39/70 | 36/148 | 198/2676 |
| `ext/harness_net_strerror.c` | 12/28 | 12/28 (42.8571%) | 0/4 | 12/28 | 28/251 |
| `ext/harness_net_writev.c` | 8/24 | 8/24 (33.3333%) | 2/4 | 8/24 | 69/345 |
| `ext/harness_utf8_fix.c` | 50/50 | 50/50 (100.0000%) | 10/10 | 20/38 | 53/349 |
| `ext_ffi/harness_tls_alpn.c` | 42/60 | 50/60 (83.3333%) | 10/12 | 35/44 | 708/1782 |
| `ext_ffi/harness_tls_bio.c` | 85/104 | 90/104 (86.5385%) | 13/19 | 71/82 | 179/1011 |
| `ext_ffi/harness_tls_hostname.c` | 16/16 | 16/16 (100.0000%) | 4/4 | 7/12 | 20/26 |
| `ext_ffi/harness_zlib_wrapper.c` | 11/12 | 11/12 (91.6667%) | — | 12/12 | 259/620 |
| `harnesses/harness_eh_leb128.c` (model/ABI) | 181/276 | 228/276 (82.6087%) | 20/22 | 12/106 | 140/1549 |
| `harnesses/harness_json_escape.c` | 53/124 | 110/124 (88.7097%) | 16/23 | 22/80 | 773/1671 |
| `harnesses/harness_sockbuf_refcnt.c` | 55/94 | 89/94 (94.6809%) | 14/15 | 52/80 | 0/1039 |
| `harnesses/harness_tls_provider.c` | 65/166 | 155/166 (93.3735%) | 31/35 | 56/126 | 423/1551 |
| `harnesses/harness_tls_sessions.c` | 35/108 | 89/108 (82.4074%) | 30/39 | 30/74 | 61/390 |
| `stdlib_io_fs/harness_fs_unix.c` | 324/512 | 474/512 (92.5781%) | 78/95 | 2/394 | 6/2299 |
| `stdlib_io_fs/harness_tar_unix.c` | 115/162 | 154/162 (95.0617%) | 18/22 | 101/130 | 510/1130 |
| `stdlib_io_fs/harness_x509_der.c` | 248/276 | 248/276 (89.8551%) | 24/38 | 27/234 | 0/2558 |
| `stdlib_native_c/harness_floatparse.c` | 35/44 | 37/44 (84.0909%) | 8/10 | 14/32 | 172/527 |
| `stdlib_native_c/harness_string_utf8_strstr.c` | 100/104 | 104/104 (100.0000%) | 22/22 | 9/86 | 105/1720 |
| `stdlib_native_c/harness_timezone.c` | 6/6 | 6/6 (100.0000%) | — | 1/10 | 3/37 |
| `stdlib_posix_net_proc_c/harness_net_utils.c` | 16/16 | 16/16 (100.0000%) | 2/2 | 7/28 | 23/199 |
| `stdlib_posix_net_proc_c/harness_process_ffi_unix.c` | 267/300 | 271/300 (90.3333%) | 33/49 | 44/252 | 482/2996 |
| `stdlib_posix_net_proc_c/harness_process_impl_linux.c` | 148/182 | 158/182 (86.8132%) | 12/21 | 1/152 | 31/1240 |
| `stdlib_remaining_c/harness_regex_match.c` | 243/282 | 253/282 (89.7163%) | 45/64 | 2/200 | 20/3539 |
| `stdlib_remaining_c/harness_socket_buffer.c` | 86/94 | 90/94 (95.7447%) | 15/15 | 1/82 | 5/1140 |
| `stdlib_remaining_c/harness_time_common.c` | 60/71 | 66/71 (92.9577%) | 18/21 | 7/50 | 62/306 |
| `stdx_crypto/harness_crypto_keys.c` | 208/252 | 230/252 (91.2698%) | 25/35 | 16/218 | 59/1611 |
| `stdx_crypto/harness_digest_wasm.c` | 138/166 | 164/166 (98.7952%) | 23/25 | 4/470 | 139/4052 |
| `stdx_crypto/harness_x509_certs.c` | 8/8 | 8/8 (100.0000%) | 3/3 | 2/2 | 16/16 |
| `stdx_crypto_compress_c/harness_der_cert.c` | 254/268 | 254/268 (94.7761%) | 30/38 | 44/230 | 214/2483 |
| `stdx_crypto_compress_c/harness_tar.c` | 119/162 | 153/162 (94.4444%) | 18/22 | 39/130 | 219/1130 |
| `stdx_crypto_compress_c/harness_zlib.c` | 12/12 | 12/12 (100.0000%) | — | 5/12 | 158/563 |
| `stdx_fuzz_net_c/harness_crypto_wasm.c` | 206/250 | 238/250 (95.2000%) | 46/51 | 2/156 | 20/4053 |
| `stdx_fuzz_net_c/harness_tls_ciphers_json.c` | 142/202 | 191/202 (94.5545%) | 42/47 | 4/134 | 7/1750 |
| `stdx_fuzz_net_c/harness_utf8_fix.c` | 50/50 | 50/50 (100.0000%) | 10/10 | 20/38 | 53/349 |
| `stdx_tls_ciphers_bio_c/harness_alpn.c` | 56/60 | 58/60 (96.6667%) | 12/12 | 4/44 | 18/515 |
| `stdx_tls_ciphers_bio_c/harness_sessions.c` | 104/108 | 107/108 (99.0741%) | 38/39 | 21/74 | 51/390 |
| `stdx_tls_ciphers_bio_c/harness_tls_bio.c` | 93/104 | 98/104 (94.2308%) | 16/19 | 29/82 | 192/872 |
| `stdx_tls_impl_c/harness_dhparam_errors.c` | 85/93 | 89/93 (95.6989%) | 10/13 | 41/82 | 246/582 |
| `stdx_tls_impl_c/harness_provider_rootca.c` | 73/76 | 73/76 (96.0526%) | 21/24 | 22/56 | 47/652 |
| `stdx_tls_impl_c/harness_tls_keys_certs.c` | 281/312 | 281/312 (90.0641%) | 22/28 | 35/338 | 62/849 |

## Production files summed across builds

| Repository and file | LLVM before | LLVM after | LLVM MC/DC | CBMC branch | CBMC MC/DC |
|---|---:|---:|---:|---:|---:|
| `stdlib/stdlib/libs/std/collection/concurrent/native/array_blocking_queue_ffi.c` | 3/4 | 3/4 (75.0000%) | 1/2 | 4/4 | 98/190 |
| `stdlib/stdlib/libs/std/convert/native/floatparse.c` | 35/44 | 37/44 (84.0909%) | 8/10 | 14/32 | 172/527 |
| `stdlib/stdlib/libs/std/core/native/string_strstr.c` | 89/92 | 92/92 (100.0000%) | 20/20 | 0/76 | 0/1513 |
| `stdlib/stdlib/libs/std/core/native/string_utf8.c` | 11/12 | 12/12 (100.0000%) | 2/2 | 9/10 | 105/207 |
| `stdlib/stdlib/libs/std/fs/native/file_system_unix.c` | 324/512 | 474/512 (92.5781%) | 78/95 | 2/394 | 6/2299 |
| `stdlib/stdlib/libs/std/net/native/socket_buffer.c` | 141/188 | 179/188 (95.2128%) | 29/30 | 53/162 | 5/2179 |
| `stdlib/stdlib/libs/std/net/native/utils.c` | 36/68 | 36/68 (52.9412%) | 4/10 | 27/80 | 120/795 |
| `stdlib/stdlib/libs/std/process/native/process_ffi_unix.c` | 267/300 | 271/300 (90.3333%) | 33/49 | 44/252 | 482/2996 |
| `stdlib/stdlib/libs/std/process/native/process_impl_linux.c` | 148/182 | 158/182 (86.8132%) | 12/21 | 1/152 | 31/1240 |
| `stdlib/stdlib/libs/std/regex/native/regex_match.c` | 243/282 | 253/282 (89.7163%) | 45/64 | 2/200 | 20/3539 |
| `stdlib/stdlib/libs/std/time/native/time_common.c` | 60/71 | 66/71 (92.9577%) | 18/21 | 7/50 | 62/306 |
| `stdlib/stdlib/libs/std/time/native/timezone.c` | 6/6 | 6/6 (100.0000%) | — | 1/10 | 3/37 |
| `stdx/src/stdx/compress/tar/native/tar_native_unix.c` | 234/324 | 307/324 (94.7531%) | 36/44 | 140/260 | 729/2260 |
| `stdx/src/stdx/compress/zlib/native/zlib.c` | 23/24 | 23/24 (95.8333%) | — | 17/24 | 417/1183 |
| `stdx/src/stdx/crypto/crypto/native/crypto_wasm.c` | 206/250 | 238/250 (95.2000%) | 46/51 | 2/156 | 20/4053 |
| `stdx/src/stdx/crypto/digest/native/digest_wasm.c` | 138/166 | 164/166 (98.7952%) | 23/25 | 4/470 | 139/4052 |
| `stdx/src/stdx/crypto/keys/native/keys.c` | 208/252 | 230/252 (91.2698%) | 25/35 | 16/218 | 59/1611 |
| `stdx/src/stdx/crypto/x509/native/der_cert.c` | 502/544 | 502/544 (92.2794%) | 54/76 | 71/464 | 214/5041 |
| `stdx/src/stdx/crypto/x509/native/x509_keys_certs.c` | 8/8 | 8/8 (100.0000%) | 3/3 | 2/2 | 16/16 |
| `stdx/src/stdx/encoding/json/native/json_string_escape.c` | 53/124 | 110/124 (88.7097%) | 16/23 | 22/80 | 773/1671 |
| `stdx/src/stdx/encoding/json/stream/native/utils.c` | 169/432 | 333/432 (77.0833%) | 69/105 | 36/236 | 198/4180 |
| `stdx/src/stdx/fuzz/native/utf8_fix.c` | 100/100 | 100/100 (100.0000%) | 20/20 | 40/76 | 106/698 |
| `stdx/src/stdx/net/tls/native/alpn.c` | 98/120 | 108/120 (90.0000%) | 22/24 | 39/88 | 726/2297 |
| `stdx/src/stdx/net/tls/native/ciphers.c` | 31/34 | 32/34 (94.1176%) | 6/6 | 4/28 | 7/131 |
| `stdx/src/stdx/net/tls/native/dhparam.c` | 26/27 | 26/27 (96.2963%) | 2/2 | 24/28 | 49/73 |
| `stdx/src/stdx/net/tls/native/errors.c` | 59/66 | 63/66 (95.4545%) | 8/11 | 17/54 | 197/509 |
| `stdx/src/stdx/net/tls/native/hostname.c` | 16/16 | 16/16 (100.0000%) | 4/4 | 7/12 | 20/26 |
| `stdx/src/stdx/net/tls/native/provider.c` | 39/90 | 86/90 (95.5556%) | 10/11 | 34/70 | 311/899 |
| `stdx/src/stdx/net/tls/native/provider_helper.c` | 99/152 | 142/152 (93.4211%) | 42/48 | 44/112 | 159/1304 |
| `stdx/src/stdx/net/tls/native/sessions.c` | 139/216 | 196/216 (90.7407%) | 68/78 | 51/148 | 112/780 |
| `stdx/src/stdx/net/tls/native/tls_bio.c` | 178/208 | 188/208 (90.3846%) | 29/38 | 100/164 | 371/1883 |
| `stdx/src/stdx/net/tls/native/tls_keys_certs.c` | 281/312 | 281/312 (90.0641%) | 22/28 | 35/338 | 62/849 |
| `stdx/src/stdx/net/tls/native/versions.c` | 24/24 | 24/24 (100.0000%) | 6/6 | 0/18 | 0/115 |

## Branch review and test intent

- Filesystem tests exercise directory removal, link operations, metadata, permission bits, and seek results. Descriptor, heap and directory counts must return to zero. Remaining edges include retry exhaustion, mode restoration, special files and errors the syscall model never returns.
- Socket tests interleave a reference release after a successful increment. Process tests cover interrupted writes, environment copy failures and empty fields. Remaining cases include spurious atomic failure, child-only process paths, descriptor faults and very large allocation limits.
- JSON drivers compare scalar expectations with scans over all byte values around 8- and 16-byte boundaries. They also test integer limits, precision fallback, insufficient capacity and heap-backed parsing. Locale initialization races, allocation and formatting errors remain.
- The tar tests inject ERANGE, EIO, ELOOP, EACCES and allocation failures. Remaining lookup loop exits include paths guarded by earlier returns. Other drivers test malformed time-zone records, nested regex storage and surrogate rejection.
- TLS and native API drivers check session misses, lifecycle and error returns, null arguments, output limits and context cleanup. Remaining edges include unavailable mock return values, lock races, loader failures and large sizes.
- Binary parser and EH drivers test name lengths, missing headers, malformed action chains, catches and cleanup. Negative controls, assertion-failure edges and compile-time ABI checks are left intact.

[Branch review CSV](branch_review.csv) lists every raw LLVM zero counter in either run for each original C file, including macro locations and harness assertions. The expansion location identifies the call site. Folded counters can appear in the raw data even when LLVM excludes them from its summary. The table above always uses LLVM’s own summary. [Native JSON](branch_coverage.json) contains both measurements and the direct-site union. [CBMC JSON](cbmc_coverage.json) includes each uncovered formal branch by goal ID and source line.

## Reproduction and CI

This host had no installed CBMC. The formal run used a private extraction of the Ubuntu 24.04 CBMC 6.6.0 package referenced in .github/workflows/formal.yml. No global installation or repository edit was made. Native mode uses clang --coverage with -fprofile-instr-generate, -fcoverage-mapping and -fcoverage-mcdc, then llvm-profdata merge and llvm-cov export. The formal checkout was at 98e34b5bf9d6c3b39450e29fa419ed9ce79fe8ee. The default source archives come from local git objects for the pins in pins.json.

- stdlib `931bcd90a48d12a71897afc0dde7ee9d049ff8cb`
- stdx `653bf585dcad6b2ffefadc3166d8816c0b7ac142`

Run from this directory on the measurement host.

```sh
export TMPDIR=/root/cj_build/.tmp_work
python3 run_cbmc_branch_coverage.py --mode=auto
python3 run_cbmc_branch_coverage.py --mode=llvm-cov --sanitize --output sanitized.json
python3 run_cbmc_branch_coverage.py --mode=cbmc --cbmc .tools/usr/bin/cbmc --output cbmc_coverage.json
python3 -B -m unittest test_coverage
python3 render_report.py
```

Auto uses CBMC on PATH or an explicit --cbmc argument, otherwise LLVM. Auto exited 0 here. A separate 100% gate exited 1. The proposed defaults are 90% LLVM and 18% CBMC, selected for this snapshot. Override with --min-branch-pct using an exact decimal or fraction. The gate compares integer counts without rounding. Exit 1 means a missed gate or execution failure. Missing tools and invalid arguments also fail the run. CBMC branch timeouts fail the run. MC/DC timeouts are recorded as missing jobs.

After the existing workflow installs CBMC and checks out the pinned dependencies, use the following step with COVERAGE_DIR pointing to this directory in the job. Use --all-cases for the much larger original selector matrix. That profile has different denominators and may need more time and memory.

```sh
COVERAGE_TMPDIR="$RUNNER_TEMP" python3 "$COVERAGE_DIR/run_cbmc_branch_coverage.py" \
  --mode=cbmc --formal "$PWD" --stdlib repos/cangjie-runtime --stdx repos/cangjie-stdx \
  --min-branch-pct 18 --output "$COVERAGE_DIR/cbmc_coverage.json"
```
