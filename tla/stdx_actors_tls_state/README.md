# stdx actor and TLS state checks

Run from this directory with Python 3 and Z3. The solver adapter uses the
`z3` executable, Python bindings, or system `libz3`. Each solver query
has a 15,000 ms timeout. Unknown results and unexpected control results fail.

```sh
python3 run_stdx_actors_tls_state.py
python3 check_actors_tls_smt.py
```

The runner reads `/tmp/wt_stdx_enc_log` by default. Use `--stdx DIR` for
another checkout. It checks the manifest and selected control flow. No
Cangjie build, TLS connection or native crypto call is needed. Anchors
detect source drift but cannot establish equivalence to compiled code.

TLC runs automatically when available. Supply `tlc` on PATH or set
`TLA2TOOLS_JAR` and optionally `JAVA` to the Java executable. Use
`--require-tlc` to fail if unavailable. The runner creates temporary TLC
working directories under this directory and removes them on exit.

## Checked scope

| Machine | Abstraction and obligations |
| --- | --- |
| ActorFutureMailbox | Three ordered posts, capacity two per lane, FIFO or priorities 1/2/1. Check item conservation, FIFO ties, highest priority dispatch, publication and shutdown ordering. |
| ActorFuture | One waiter on job 1 can resume before or after publication. Readiness wins even after expiry. Timeout ends that call only. SMT also covers blocking nonpositive durations. |
| SessionStore | Three byte-array keys, two holders, two FIFO slots and two ticks to expiry. Remove leaves queue entries behind. The map and live-key set follow key-based eviction. Separate witnesses check whether replacements survive old entries. |
| ContextCache | Two round-robin slots. Snapshots vary role, session reference and ALPN identity. Other fields are fixed. The final locked lookup checks freshness independently of sweep. Hits do not refresh creation time. |
| ALPN | Three names, up to three offers including repeats, two server preferences. The empty selection represents omission for empty offers or fatal negotiation failure for disjoint nonempty offers. |
| Logging | Compare six message levels against all eight built-in thresholds. Compare nested object and array writer traces through depth two against directly formatted values. |

The actor model combines queue add and signal, and assumes a stable priority
scan during remove. It excludes races between individual scan iterations.
Thread cancellation is an external request. A removal already past the loop
check may still run one closure. The model makes no assumption that
finalization is reachable with queued posts, and proves no fairness or
eventual completion. The TLS machines form a disjoint union. Timer scheduling,
FFI lifetime and concurrent cache construction are outside the state space.

## Proof boundaries

- [RFC 7301 §3.1](https://www.rfc-editor.org/rfc/rfc7301#section-3.1) defines
  the ALPN vector. The SMT proof covers the inner encoding on valid byte
  names of length 1–255 with at most 65,535 total bytes. The empty list and
  empty wire are the base case. Octet conversion, arbitrary payload and
  tail indices, reconstruction and strict decrease establish both directions
  by induction on the remaining vector. The outer TLS envelope is excluded.
- [RFC 6125 §6.4.3](https://www.rfc-editor.org/rfc/rfc6125#section-6.4.3)
  permits a choice on partial wildcards. This reference policy supports
  a whole leftmost wildcard with a nonempty suffix. The proof uses tokens
  for ASCII-folded DNS labels and a separate IP branch. stdx strips trailing
  dots and delegates verification to the native library. The policy check
  excludes native flags, IDNA conversion and certificate parsing.
- [RFC 6234 §4](https://www.rfc-editor.org/rfc/rfc6234#section-4) supplies
  the byte-aligned padding contract behind the SHA-256 and SHA-512 wrappers.
  The proof checks streaming conservation, minimal zero fill and alignment
  for 64/128-byte blocks and 8/16-byte length fields. It assumes the original
  bit length fits the field and excludes compression and hash values.

## Verification record

With Java 21, TLC and Z3 4.13.3, the full runner exited 0 in 2.65 seconds.
TLC and Python each visited 4,469 actor states and 1,281 TLS states
(757 session, 302 context and 222 ALPN). TLC rejected expiry-first observation
at `WaitResult` and a shortened prefix at `Framing`. Python rejected nine
mutants. Z3 discharged 29 negated claims as UNSAT and accepted 11 SAT
witnesses plus a satisfiable domain check per group.

The five non-blocking `[FIND]` lines identify source statements in the
supplied checkout. The session examples require reuse of the same key after
removal. The ALPN examples describe helper output before native validation.
The formatter example requires a writer call without a preceding key.
