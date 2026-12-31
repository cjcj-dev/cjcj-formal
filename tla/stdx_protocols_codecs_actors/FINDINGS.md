# stdx protocol, codec and actor verification

The suite covers **95 source files and 255 symbols** in `cangjie-stdx` at `653bf585dcad6b2ffefadc3166d8816c0b7ac142`. Of these, **37 files** were absent from the existing source anchors. To determine that count, I compared repository-relative paths against all 158 committed `anchors.json` files in `cjcj-formal` at `98e34b5bf9d6c3b39450e29fa419ed9ce79fe8ee`, using its `scripts/check_source_anchors.py` parser to normalize schemas and repository aliases. The manifest records this snapshot in `new_to_baseline`. Coverage here means that at least one named behavior or contract in the file has a model or source check.

The requested core implementations already had substantial anchor coverage. The new paths include HTTP dispatch and queues, actor macro validation, JSON adapters, logger interfaces, the zlib foreign interface, related gzip archive code and transport helpers. No package-only stubs count toward the total.

## Reproduction

Run from any directory with Python 3.10+, the Python `z3-solver` package, a C compiler named `cc`, and the zlib development headers and library.

```sh
export TMPDIR=/root/cj_build/.tmp_work
python3 /tmp/wave24_codex_formal/stdx_protocols_codecs_actors/run.py
```

The default source root is `/root/cj_build/wt_010_perf_stdx`. Set `STDX_ROOT` to another copy of the same revision if needed. Every run verifies the recorded file digests, symbols and line numbers. The baseline count is a recorded comparison, so running the proofs does not require the separate formal repository.

Each positive SMT obligation first requires satisfiable premises and then requires the negated claim to be unsatisfiable. Each negative check requires a satisfiable counterexample and evaluates the failed invariant in that model. Unknown results, missing witnesses, source drift, failed graph invariants and failed native tests cause a nonzero exit. The fixed-point searches exhaust their stated finite abstractions.

## Protocol and API findings

Paths below are relative to the source repository. The Cangjie findings come from source inspection and executable models. Only the zlib C adapter runs as compiled implementation code.

### WebSocket close completion depends on the caller

`src/stdx/net/http/websocket.cj:176-180` records a received Close and returns the frame. A successful outgoing Close sets the sent flag at `src/stdx/net/http/websocket.cj:517-525`. Neither transition closes the transport automatically. Both orders reach the state with both flags true and the connection still open. The data-write guard at `src/stdx/net/http/websocket.cj:499-504` prevents sending further data after a local Close.

For a TCP WebSocket, [RFC 6455 §5.5.1](https://www.rfc-editor.org/rfc/rfc6455.html#section-5.5.1) requires a reply if one has not been sent and immediate server transport closure once both frames have been exchanged. Callers must arrange the reply and invoke `closeConn` at `src/stdx/net/http/websocket.cj:613-619`. The model establishes a caller obligation. It cannot tell whether a particular application fulfills it.

### HTTP/2 window policies differ by endpoint

* A stream window of 2,147,483,647 plus one produces an error on both paths. The client checks first and throws a connection error at `src/stdx/net/http/stream_client.cj:1052-1055`. The server adds first and throws a stream error at `src/stdx/net/http/stream_server2_0.cj:333-336`. The stronger invariant that both paths preserve the original counter on error fails. The arithmetic proof covers successful updates. [RFC 9113 §6.9.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.9.1) describes stream and connection errors, and [§5.4.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.4.1) permits escalation. No inference about subsequent use of an errored stream is needed.
* `src/stdx/net/http/client.cj:260-261` rejects an initial window of zero, while `src/stdx/net/http/utils2_0.cj:88-92` accepts it on the wire. This restricts local configuration. A SETTINGS reduction can legitimately make a live stream window negative under [RFC 9113 §6.9.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.9.2).

### HTTP/1.1 chunk-size spelling and line endings

`src/stdx/net/http/http_body.cj:491-503` splits off extensions and passes the size to `src/stdx/net/http/utils.cj:58-66`. The latter rejects more than 16 hexadecimal digits, even 17 zeros. The [RFC 9112 §7.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-7.1) last-chunk grammar allows any positive count of zeros. This is a representation limit even when the numerical value fits.

The request direction requires CRLF. The response direction permits a bare LF at `src/stdx/net/http/http_body.cj:460-462` and `src/stdx/net/http/buffered_conn.cj:1140-1148`. The wire round trips exercise canonical CRLF emission. They do not require both readers to accept identical languages.

### JSON streaming accepts a broader language on some paths

* Explicit nested-container calls can advance without a separator. For example, the model trace for `[[] []]` uses an outer array, a completed empty array and another array start. `src/stdx/encoding/json/stream/json_reader.cj:235-237` invokes `afterRead`, whose fallback at `src/stdx/encoding/json/stream/json_reader.cj:339-357` restores the neutral peek state. The next `startArray` accepts that state at `src/stdx/encoding/json/stream/json_reader.cj:200-217`. This differs from the comma rule in [RFC 8259 §5](https://www.rfc-editor.org/rfc/rfc8259.html#section-5). The separate generic `readValue` path has additional checks at `src/stdx/encoding/json/stream/json_reader.cj:90-98`. This observation concerns explicit calls.
* `src/stdx/encoding/json/stream/json_reader.cj:1101-1120` handles binary, octal, hexadecimal and prefixed decimal integers. These Cangjie extensions exceed the [JSON number grammar](https://www.rfc-editor.org/rfc/rfc8259.html#section-6). [RFC 8259 §9](https://www.rfc-editor.org/rfc/rfc8259.html#section-9) permits parsers to accept extensions.
* Both stacks count a root sentinel. The constant 100 allows 99 nested containers, as shown by `src/stdx/encoding/json/stream/json_token.cj:73-87`, `src/stdx/encoding/json/stream/json_writer.cj:38-41` and `src/stdx/encoding/json/stream/json_writer.cj:211-215`.

### Serialization and logging boundaries

* `Some(None)` and `None` both become JSON `null` at `src/stdx/encoding/json/stream/json_serializable.cj:186-193`. Reading that token returns outer `None` at `src/stdx/encoding/json/stream/json_deserializable.cj:35-42`. The separate DataModel representation preserves the distinction by incrementing and decrementing `nullDepth` at `src/stdx/serialization/serialization/serializable.cj:562-570` and `src/stdx/serialization/serialization/serializable.cj:581-590`.
* `OFF` has value 2,147,483,647 at `src/stdx/log/log_level.cj:13-14`. The inclusive comparison at `src/stdx/log/logger.cj:40-41` means that `enabled(OFF)` is true even at that threshold. All six ordinary levels are suppressed. A base lazy overload may evaluate an OFF-valued message at `src/stdx/log/logger.cj:49-53`. The no-op overloads discard it at `src/stdx/log/noop_logger.cj:20-24`.

### Compression wrapper boundaries

`src/stdx/compress/zlib/zutil.cj:111-118` selects raw DEFLATE with window bits −15 or gzip with 31. The [gzip CRC-32 and ISIZE](https://www.rfc-editor.org/rfc/rfc1952.html#section-2.3.1) checks apply to gzip members. Raw DEFLATE has no wrapper trailer. [Adler-32](https://www.rfc-editor.org/rfc/rfc1950.html#section-2.2) is tested separately as a reference recurrence.

An initially empty decompression input returns zero at `src/stdx/compress/zlib/zlib_stream.cj:375-379` and `src/stdx/compress/zlib/zlib_stream.cj:404-409`. Closing a decompression output with no data throws at `src/stdx/compress/zlib/zlib_stream.cj:569-576`. The models distinguish an empty source from a valid compressed member whose decoded payload is empty.

## Proof scope

| Module | What was checked | Bound or assumption |
| --- | --- | --- |
| `protocols.py` | WebSocket framing, role, UTF-8 scalar bounds, fragmentation, Close, HTTP/2 debits, SETTINGS and returned credit | Completed I/O and serialized transitions. No scheduling or transport liveness theorem |
| `protocols.py` | [HPACK eviction](https://www.rfc-editor.org/rfc/rfc7541.html#section-4.4), dynamic indexes, size updates, chunk splitting and parsing | Symbolic arithmetic plus 3,630 eviction cases through four prior entries, a four-byte chunk state bound and 250 wire cases through 8 KiB per chunk |
| `protocols.py` | HTTP dispatch, connection keys, queues and transport helpers | Canonical routes as keys, snapshot queues, two lazy producers without explicit replacement |
| `formats.py` | [RFC 4648](https://www.rfc-editor.org/rfc/rfc4648.html) Base64 and hex, URL component and form octets | Bijective on canonical output. Hex additionally accepts upper case and whitespace at `src/stdx/encoding/hex/hex_string.cj:27-36`. URL string composition assumes valid UTF-8 |
| `formats.py` | JSON token grammar, reader state, typed adapters, numeric and string emission | Writer and independent grammar compared through five nested containers. Separate depth checks at 99 and 100. Valid scalar tokens and compatible date formats assumed |
| `compression.py` | Four stream lifecycles, successful FFI accounting, checksum steps, native wrapper round trips, tar framing and timestamp arithmetic | Four data vectors in each mode, 17-byte output buffers. Native zlib internals and filesystem operations remain outside the proofs |
| `services.py` | Actor posting, semaphore accounting, dispatcher drain, priorities and futures | Unbounded FIFO sequence laws under the queue contract, four tickets and capacity three in the graph, no new posts during cancellation drain, single consumer |
| `services.py` | DataModel scalar, array and option round trips, threshold filtering and log event order | Representable integers, immutable payloads during conversion, stable logger binding |

The 13 expected SAT checks comprise nine deliberately changed rules and four over-strong claims about the modeled source. The four concern stream error mutation, explicit JSON array separators, nested JSON options and OFF-valued messages. A successful run requires every counterexample. These are hand-written abstractions, finite checks and targeted native tests. They do not establish whole-program correctness or prove that the Cangjie compiler preserves the models.
