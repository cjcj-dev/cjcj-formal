# Wave 28 · stdx file-level verification

The combined inventories cover **297 of 297 production files**. Wave 28 adds exactly **56** files and verifies **145 of 145 listed symbol names** against their source declarations. Seven of those names are package declarations. The other 49 files have a modeled behavior, data layout or interface contract.

## Reproduction

Run with Python 3.10+ and the Python `z3-solver` package. The source tree and the three earlier anchor collections must be available at the paths below.

```sh
export TMPDIR=/root/cj_build/.tmp_work
python3 /tmp/wave25_codex_formal/stdx_final_100pct/run.py
```

The run exited **0** with Z3 5.5.0. It discharged **33 SMT obligations**, rejected **24 deliberately violated invariants**, and explored **11 finite state machines** to closure over **369 states and 654 edges**. The suite separately checks all 1,024 forward graphs on five ordered vertices.

Each SMT domain must be satisfiable. The solver must then find the negated claim unsatisfiable. For each control it must produce a model satisfying the original claim and violating the changed claim on the same domain. An unknown answer fails the run. The three `OBSERVE` lines are regression checks for the discrepancies below. They count separately from the negative controls.

In isolated checks, a changed symbol, a removed entry and an incorrect digest each produced exit 1 identifying only `src/stdx/unittest/concurrent/dpor_pop.cj`. Substituting the correct PEM line step for its broken variant also produced exit 1. The unchanged control run returned 0.

## Inventory and interpretation

Source root `/root/cj_build/wt_010_perf_stdx` was read at revision `653bf585dcad6b2ffefadc3166d8816c0b7ac142`. The formal repository was at `98e34b5bf9d6c3b39450e29fa419ed9ce79fe8ee`.

| Anchor collection, in subtraction order | Distinct production paths | Additional paths | Cumulative |
|---|---:|---:|---:|
| `/root/cj_build/cjcj-formal/**/anchors.json` | 145 | 145 | 145 |
| `/tmp/wave24_codex_formal/*/anchors.json` | 93 | 36 | 181 |
| `/tmp/wave25_codex_formal/*/anchors.json` excluding this suite | 98 | 60 | 241 |
| Wave 28 | 56 | 56 | 297 |

The runner uses the formal repository's `scripts/check_source_anchors.py` parser to normalize schemas and repository aliases. It intersects those paths with the production tree, then checks exact set equality between the remainder and the new entries. The sorted `anchors` array in `anchors.json` is the full difference. It records the model, repository, path, source SHA-256, symbol names and declaration lines, including repeated names. Each run rebuilds this information in memory and compares it with the saved manifest. The earlier suites provide the baseline inventory. Their proofs were not rerun.

All 297 files under `src/stdx/` qualify. No paths matched the test directory or test suffix exclusions. The `stdx.unittest` package implements the library's testing framework and ships as production code. No crypto files were excluded. The seven package-only files declare `stdx.compress`, `stdx.crypto`, `stdx.effect.unused`, `stdx.encoding`, `stdx.net`, `stdx.serialization` and `stdx.unittest`. The runner checks each exact declaration against its directory, checks its place in the package tree and requires that no executable statements remain after comments are removed.

File coverage counts one or more anchored contracts per file. Symbol verification checks that every listed name is declared at the recorded location. These results leave other symbols, branches and runtime behavior outside the proof. The models are hand translations with source checks. No Cangjie binary or native library was executed.

## Discrepancies

Paths are relative to the source root. The witnesses describe local source behavior under the model assumptions.

### DER tag class changes on a round trip

`src/stdx/crypto/x509/der.cj:99-110` selects a class in 0–3 and shifts it left **two** bits before adding the constructed bit. The next shift at `src/stdx/crypto/x509/der.cj:113` or `src/stdx/crypto/x509/der.cj:117` moves that result five more places. In an eight-bit byte the recovered class is therefore `2 * (class & 1)`. The parser reads the high two bits at `src/stdx/crypto/x509/der_parser.cj:70-72` and maps them to classes at `src/stdx/crypto/x509/der_parser.cj:81-89`.

For the constructed context-specific tag zero in `src/stdx/crypto/x509/der_type.cj:35`, the first byte is `0x20`. The parser reads Universal. A class-preserving first byte would be `0xA0`. Z3 proves that the existing short-tag round trip preserves exactly class zero and separately proves that shifting by one at line 110 preserves every class, both primitive flags and identifiers 0–30. This is a local encoder/parser mismatch. The suite does not establish which public callers re-encode a non-universal field.

### An optional PEM body cannot always round-trip

`src/stdx/crypto/common/pem_entry.cj:19-24` admits an absent body. Encoding a single entry at `src/stdx/crypto/common/pem_entry.cj:43-44` uses the collection formatter at `src/stdx/crypto/common/pem.cj:20-21`. With an empty header list the formatter emits the opening and closing lines alone for an absent body at `src/stdx/crypto/common/pem_formatter.cj:25-29` and `src/stdx/crypto/common/pem_formatter.cj:41-49`. An empty byte array has the same representation because `src/stdx/encoding/base64/base64_string.cj:125-129` returns an empty string and the loop at `src/stdx/crypto/common/pem_formatter.cj:63` never runs.

Decoding goes through `src/stdx/crypto/common/pem.cj:28-29`. The parser rejects the empty payload at `src/stdx/crypto/common/pem_parser.cj:46-48`. The witness uses the label `CERTIFICATE` and no headers. Both inputs yield the same text and neither decodes. Round-trip checks therefore assume nonempty payloads.

The documentation at `src/stdx/crypto/common/pem.cj:18` also describes operating-system-dependent line endings. The formatter fixes LF at `src/stdx/crypto/common/pem_formatter.cj:13` and uses it at lines 29, 36, 38, 49 and 66. This is a source documentation difference. No cross-platform run was performed.

### One setup exception contributes two reported failures

If reset or state construction throws, `src/stdx/unittest/concurrent/scenario_engine.cj:56-63` calls `failedIterationResult`. The runner records the exception on a synthetic actor and sets `failedAfter` at `src/stdx/unittest/concurrent/scenario_runner.cj:68-79`. The actor fails its success test at `src/stdx/unittest/concurrent/scenario_result.cj:26-27`.

The counter adds one for the flag and another for the actor at `src/stdx/unittest/concurrent/scenario_result.cj:147-158`. Aggregation at `src/stdx/unittest/concurrent/scenario_result.cj:221-227` and rendering at `src/stdx/unittest/concurrent/scenario_result.cj:286-288` therefore display two failures for one setup exception in a single iteration. The failed verdict is consistent. The numeric summary counts two indicators of the same event.

## Model scope

| Runner group | Files | Properties and bounds |
|---|---:|---|
| `packages` | 7 | Package identity, tree membership and declaration-only contents |
| `path_setup` | 1 | Ordered path canonicalization, diagnostic state on failure and return code |
| `kits` | 6 | Interface and implementation signatures, certificate type, sequential registration and role-compatible dispatch |
| `pem` | 5 | Line progress, label grammar, header filtering, builder capacity and headerless framing with 13 labels and payload lengths 1–145 using Python Base64 |
| `wrappers` | 10 | PEM label categories, first matching entry through three entries, byte-count rounding and diagnostic ownership |
| `der` | 6 | Short tag classes, short lengths and 1–7 long length octets, OID leading arcs and first field lookup for 22 identifiers |
| `x509` | 8 | CSR offsets and slicing, equality and wrapping hash induction, serial display width, IP grouping and native status codes |
| `tls` | 6 | Three balanced bridge registrations sharing one store, callback presence only, serialized context release, setter order, four-item chain projection and three-token signature lists |
| `dpor` | 2 | Bitset addressing, graph closure and adjacency, grant budget, guide cases and ordered race deduplication |
| `pct` | 2 | Three-actor handoff and abort, initial actor cleanup and two contenders for one installation slot |
| `scenarios` | 3 | Validation, failure counting and artifact retention through five results including early callback termination |

The arithmetic assumes representable intermediate values unless the model specifies a wrapping bit vector. The state machines assume the indicated atomic transitions, valid native inputs, successful cleanup and stable data across passes. They establish local invariants within their finite domains. Cryptographic operations and callback data stay opaque. The suite makes no claims about cryptographic strength, randomness quality, native implementation correctness or scheduler liveness.
