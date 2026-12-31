# HTTP/2 stream flow and HPACK checks

Run `python3 run_stdx_http2_hpack_deep.py` from this directory. The default
source root is `/tmp/wt_stdx_enc_log`. Use `--stdx PATH` for another checkout.
The runner reads the sources and needs Z3 via its CLI, Python bindings or
shared library. Run `python3 check_http2_hpack_smt.py` for just the proofs.

TLC runs when `tlc` is on PATH or Java and a `tla2tools.jar` are available.
Set `JAVA` and `TLA2TOOLS_JAR` to specify their locations. Use `--require-tlc`
to fail if unavailable. TLC works on temporary copies inside this directory.
The runner never downloads dependencies.

## What a pass establishes

* TLC and Python exhaust two stream slots sharing one connection, starting
  at one credit unit with a ceiling of two. The model abstracts stream IDs,
  push parents, schedules, transport, queues and error recovery. Incoming
  end events track the opposite direction. Positive DATA spends outbound
  credit in both windows. A final DATA debit and END_STREAM are separate
  steps. Closed slots retain their last balances. Rejected frames have no
  successful step.
* The BFS checks labelled transitions and seven mutations. TLC checks
  bounds, direction closure and accounting. The runner compares reachable
  state counts and checks that omitting a debit violates StepSafety.
* Z3 checks the real 31-bit limit, UInt32 addition, signed stream offsets,
  receive accounting, table eviction induction, prefix arithmetic at every
  legal shift and Huffman buffer bounds. Each hypothesis must be satisfiable
  and its counterexample query unsatisfiable within 15,000 ms per query.
  Four controls must have witnesses. Table proofs assume representable field
  sizes and a live FIFO whose size equals the sum of its fields. Ring storage,
  lifetime counters and allocation are out of scope.
* Python exercises ordered SETTINGS and ACK rules, HPACK size changes,
  FIFO eviction against a longest-suffix oracle, integer boundaries and
  byte-trie decoding against a bit decoder. Huffman codes come from the
  checkout. The tests cover every block through two octets and longer
  vectors covering all symbols, EOS, padding, refill and output limits.

The suite checks algorithm models. It does not execute Cangjie or prove
implementation equivalence. Source anchors track identifiers. The runner
reports observed differences as non-blocking `[FIND]` lines when the matching
source statements are present.

## Source review

Paths are relative to `src/stdx/net/http/` in the requested checkout.
The runner recomputes line numbers on each run.

| Location | Observation |
| --- | --- |
| `stream_server2_0.cj:570` | The server unconditionally enters HalfClosedRemote for initial push response headers, even with END_STREAM. Compare the client mirror at `stream_client.cj:1000–1005` and [RFC 9113 §5.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.1). |
| `http_client2_0.cj:1363` | A later SETTINGS frame omitting MAX_CONCURRENT_STREAMS replaces an earlier explicit peer limit with 1000. The admission check reads this value at line 964. |
| `utils2_0.cj:101` | Client validation at `http_client2_0.cj:1341` throws on an unknown identifier. [RFC 9113 §6.5.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5.2) requires ignoring it. |
| `frame.cj:508`, `frame.cj:515`, `frame.cj:774` | Malformed SETTINGS, SETTINGS ACK and WINDOW_UPDATE lengths yield PROTOCOL_ERROR. [§6.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5) and [§6.9](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.9) specify FRAME_SIZE_ERROR. |
| `frame.cj:781` | The reader includes the reserved bit in the increment before applying the limit. [§6.9](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.9) defines a 31-bit increment. |
| `http_client2_0.cj:775`, `stream_client.cj:932` | Client receive debits lack the available-credit checks used by the server at `http_server2_0.cj:418` and `stream_server2_0.cj:214`. The arithmetic proofs require sufficient credit. |
