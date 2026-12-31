# Wave 26 mathematical verification of stdx

## Reproduce

```sh
export TMPDIR=/root/cj_build/.tmp_work
python3 /tmp/wave25_codex_formal/stdx_remaining_100pct/run.py
```

The run used Python 3 and Z3 5.5.0. It passed 40 SMT obligations, rejected 19 deliberately broken variants and exhausted 11 finite transition systems covering 10,288 states and 76,473 edges. The runner also counted 27,561 enumerated examples in its case groups.

A pass requires a satisfiable domain followed by an unsatisfiable negated invariant for every proof. Every negative control must produce a concrete counterexample on the same domain. Undecided solver results, stale source hashes, missing symbols, unused files, coverage drift and unexpected model failures stop the run. The four source observations below have separate regression checks. A pass means the observed discrepancies reproduced in these models.

## Coverage

The checkout is `/root/cj_build/wt_010_perf_stdx` at `653bf585dcad6b2ffefadc3166d8816c0b7ac142`. Source paths below are relative to that root.

The runner scans all `anchors.json` files under `/root/cj_build/cjcj-formal` (revision `98e34b5bf9d6c3b39450e29fa419ed9ce79fe8ee`) and `/tmp/wave24_codex_formal/stdx_protocols_codecs_actors/anchors.json`. Their 145 and 93 distinct stdx source paths overlap by 57, giving 181 previously covered files. Each manifest entry records its model, file hash, symbols, declaration lines and whether it is absent from both inventories.

| Source area | Newly anchored files | Supporting files |
|---|---:|---:|
| syntax | 6 | 9 |
| net/http | 0 | 10 |
| encoding/json and encoding/url | 0 | 6 |
| string_intern | 8 | 6 |
| fuzz | 4 | 2 |
| aspect_cj | 0 | 3 |
| serialization/serialization | 0 | 2 |
| chir | 25 | 0 |
| plugin | 4 | 0 |
| contract/macros | 11 | 0 |
| unittest/data | 2 | 0 |
| **Total** | **60** | **38** |

All 18 previously uncovered files with modelable declarations in the requested areas are included. `src/stdx/serialization/serialization.cj:9` only declares a package and is excluded. The remaining 42 new files cover the CHIR and plugin machinery used by aspectCJ, syntax consumers in contract macros, and serialization-based data providers. The manifest covers 98 files and 260 declarations. The directory name does not imply complete library verification.

## Findings

### 1. A token list can erase a preceding macro callee rewrite

For an expression of the form `@M(x)`, consider a rewriter that replaces only the callee with a new reference `N` of the same kind and leaves the enclosing expression unchanged. The constructor puts the callee before the parenthesized token list at `src/stdx/syntax/syntax_node_impl_creator.cj:2033` and `src/stdx/syntax/syntax_node_impl_creator.cj:2058`. The collector visits the callee and skips parenthesized input tokens at `src/stdx/syntax/ast_rewriter.cj:538` and `src/stdx/syntax/ast_rewriter.cj:541`.

The ordinary child sets the change flag at `src/stdx/syntax/ast_rewriter.cj:78`. The next special child overwrites it at `src/stdx/syntax/ast_rewriter.cj:73`. Its helper starts with false at `src/stdx/syntax/ast_rewriter.cj:102`, appends the token list unchanged at `src/stdx/syntax/ast_rewriter.cj:113` and returns false at `src/stdx/syntax/ast_rewriter.cj:116`. The rebuild decision at `src/stdx/syntax/ast_rewriter.cj:87` thus falls through to the original node at `src/stdx/syntax/ast_rewriter.cj:92`.

The modeled flag sequence is false, true, true, false, false. The expected parent contains `N`, while the selected parent still contains `M`. A repair would evaluate the helper unconditionally, then OR its result into the prior flag so that appending the special child still happens.

### 2. The redirect counter admits an eleventh hop

`src/stdx/net/http/client.cj:536` starts the count at zero. With automatic redirection enabled, valid single Location headers and successful requests, the guard at `src/stdx/net/http/client.cj:556` admits count 10. The increment at `src/stdx/net/http/client.cj:559` and dispatch at `src/stdx/net/http/client.cj:560` follow redirect 11. Only an attempted twelfth redirect triggers the exception at `src/stdx/net/http/client.cj:557`.

The caller can therefore get a successful response after 11 redirects, one beyond the ten suggested by the diagnostic. The initial request is excluded from that count. If ten is the intended cap, the pre-increment test should use `>= 10`. The SMT proof checks the actual bound of 11.

### 3. HTTP/2 stream allocation can exceed the limit under concurrent selection

`src/stdx/net/http/constants.cj:83` sets the maximum to 2,147,483,647. Selection checks the current ID at `src/stdx/net/http/http_client2_0.cj:168`. The caller selects an engine and then executes the request in separate steps at `src/stdx/net/http/http_client2_0.cj:102` and `src/stdx/net/http/http_client2_0.cj:103`. Allocation later checks closing, quit and connection status at `src/stdx/net/http/http_client2_0.cj:981`, increments by two at `src/stdx/net/http/http_client2_0.cj:986` and inserts at `src/stdx/net/http/http_client2_0.cj:989`. The final-ID GOAWAY occurs during receive at `src/stdx/net/http/http_client2_0.cj:1052`.

Assume a live engine at maximum minus two, quota for two requests, and no intervening receive or close. Both callers can select the same engine before either sends. The locked sends then allocate 2,147,483,647 and 2,147,483,649. Four of the six orderings preserving each caller's select-before-send order have this result. Rechecking exhaustion inside the allocation lock and rolling back the active reservation would close this gap.

This is a conditional table-level trace near ID exhaustion. The suite does not simulate a billion earlier requests or establish what reaches the wire.

### 4. The native parse result size check is weaker than the slice precondition

`src/stdx/syntax/ffi.cj:29` specifies a four-byte header. After reading the declared size at `src/stdx/syntax/ffi.cj:78`, the guard at `src/stdx/syntax/ffi.cj:79` excludes only nonpositive lengths. The copy at `src/stdx/syntax/ffi.cj:86` uses the declared length, and `src/stdx/syntax/ffi.cj:91` starts the payload slice at byte four. Declared lengths 1, 2 and 3 pass the guard but leave the slice start past the copied array. A minimum length of four suffices for the slice boundary alone.

The model assumes a readable native header. It establishes a local precondition gap, with no evidence that a normal native producer returns such a length.

## What the models establish

| Model | Property and scope |
|---|---|
| Syntax | Symbolic line and rune-column composition with newline reset, ordered spans, tuple indexing, optional macro input traversal and 3,120 parse/print cases. The grammar covers identifiers, wildcards and nested tuple patterns with whitespace variations. Positions assume representable arithmetic. |
| HTTP/1 pool | Independent active and combined idle quotas, atomic reservations, creation failure, stale removal, reuse, return, eviction and close. Four socket slots and quota two, with completed operations treated as atomic. |
| Cookies | [RFC 6265 §4.1.1](https://datatracker.ietf.org/doc/html/rfc6265#section-4.1.1) octets, source token lookup, name/value splitting, selected attributes, signed decimal saturation, month mapping, year crossover, domain and path boundaries from [§5](https://datatracker.ietf.org/doc/html/rfc6265#section-5). Printable ASCII path examples, selected hosts and header cases. No full cookie jar or public-suffix model. |
| HTTP/2 | Separate request and push counts, purge, admission rollback, monotonically decreasing GOAWAY cutoff and server classification of live, closed and historical IDs. Request IDs 1, 3, 5, 7 and push IDs 2, 4 with a two-entry closed-ID ring. Over-limit server close is a single completed transition. Normal ID progression assumes room for the next ID. |
| Redirect and retry | HEAD, POST and PUT starts, status classes represented by 301, 302, 303, 307 and 308, missing or multiple locations, trailer removal, one negotiation fallback, and closing/dead-engine retry flags. Four call attempts per hop is a conservative upper bound in the abstraction. |
| JSON, URL, serialization | UTF-16 surrogate reconstruction, byte escape widths, form and component encoding, hexadecimal validation, allocation bounds, scalar tags, safe integer cutoffs, field-index threshold and exposure, CSV row width and JSON provider order. Byte-level checks assume valid input strings and sufficient machine arithmetic range. |
| Intern and fuzz | FIFO/LRU map and list agreement over three keys with capacity two, positive-capacity spool bounds, resident identity under serialized insertion without intervening eviction, provider consumption and terminal callback branches. The callback assumes initialized targets, normal copying and successful reporting. |
| aspectCJ, plugins and CHIR | Argument counts, annotation compatibility, wrapper flags, ordered plugin success fold, visitor actions, operand users, typed annotation updates, constructor tags, signature formatting and debug location widths. Six encoder/decoder tables contain 495 explicit inverse mappings. |
| Contract macros | Length-delimited token keys, half-open shadow intervals, type substitutions, clause-name scope, label renames and conforming precondition diagnostics. The finite name machine tracks one representative name across eight accessor and clause-kind pairs. |

These are source-linked mathematical abstractions, direct table comparisons and bounded examples. The runner reads the Cangjie files and checks declarations, hashes and selected branches. It does not compile Cangjie, execute native callbacks or prove full parser equivalence, network liveness, or arbitrary thread interleavings. Product sources were left unchanged.

