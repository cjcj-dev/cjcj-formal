# stdx HTTP/1.1 framing and keep-alive audit

## Status at v0.0.10

`fromHexStr` now accepts any number of leading zeros. The parser mirror and its cases were updated to match.

Source: cangjie-stdx `1d65f0de`, `src/stdx/net/http`. Four bugs are open.

Each one was found by reading the source, is a counterexample in the model, and
was reproduced over raw sockets on 2026-12-31 with the prebuilt SDK and stdx in
`/tmp/final_stack_v5` (built 2026-12-30 17:04). The client, server, body and
buffered-connection files last changed in `46286475`, at 16:24 that day, so that
build should match HEAD for this code. HEAD itself was not rebuilt.

## [FIND] H1-1: the client pools a connection that still has unread bytes

`http_client1_1.cj`, `HttpEngine1.returnConn`. It checks `isClosed`, `lifeState`
and `shouldClose`, but never `conn.bufferedReader.remainingData`.

1. `GET /first`. The peer sends, in one write, a `content-length: 0` response
   followed by a second complete response with body `EVIL`.
2. The body is empty, so the connection is pooled with the second response buffered.
3. `GET /second` reuses it and returns `EVIL`.

Observed: `second: 200 [EVIL]`. By the same path, surplus after a HEAD, 204, 304,
Content-Length or chunked response is kept. Plain-HTTP proxy connections are
pooled by proxy address, so the poisoned response can reach another origin's
request.

Fix: close instead of pooling when `remainingData != 0`. Bytes that arrive after
the connection is pooled need a check at checkout as well.

## [FIND] H1-2: the client pools a connection whose request body was never sent

`http_client1_1.cj`, `ConnNode.sendRequestTimeout` and `sendRequestBodyTimeout`.
A final response sets `shouldSendBody` to false. If the body had not started, it
is skipped, but `shouldClose` is not set.

1. `POST /upload` with `content-length: 40` and `expect: 100-continue`.
2. The peer answers `417` with `content-length: 0`. The 40 bytes are never sent.
3. `GET /second` goes out on the same connection.

Observed: the peer received both heads on one connection with no body bytes
between them. A server that is still waiting for the 40 bytes takes the start of
`GET /second` as body. The body coroutine makes the same check without `Expect`,
so an early response can win that race too; only the `Expect` case was reproduced.

Fix: set `shouldClose` whenever a declared body is skipped. `sendBody` failures,
which are caught and only logged, should do the same.

## [FIND] H1-3: the server resumes parsing after a chunked framing error

`http_body.cj`, `HttpChunkedBodyProvider.read` and `getRemainSize`, with
`http_server1_1.cj`, `HttpEngineConn1.closeConn` and `consumeRequest`.

The error path calls `closeConn`, which does nothing on the server, and the
provider does not remember that it failed. If the handler catches the exception
and responds, `consumeRequest` treats the body as usable:

- Bad trailer: `eof` is set before `readTrailer` runs, so nothing is drained.
  `0\r\n` `no colon here\r\n` `GET /smuggled ...`
- Bad chunk size: draining restarts at the next line.
  `zz\r\n` `0\r\n` `\r\n` `GET /smuggled ...`

Observed for both: `400` from the handler with `connection: keep-alive`, then
`/smuggled` was served. This needs a handler that catches the read error; an
uncaught one closes the connection.

Fix: record the failure in the provider, and have `consumeRequest` close when it
is set. Set `eof` only after the trailer has been parsed.

## [FIND] H1-4: the server ignores its own `Connection: close`

`http_server1_1.cj`, `HttpServer1.process` and `keepAlive`. `keepAlive` returns
`request.isPersistent` and never looks at the response.

1. The handler for `/close` sets `connection: close`.
2. The client pipelines another request.

Observed: the response carried `connection: close`, the socket stayed open, and
the second request was served. RFC 9112 section 9.6 requires the server to close
and not to process further requests.

Fix: also stop when the response that was sent contains `close`.

## Checked and found sound

- CL with TE, differing duplicate CL, leading zeros, signs, empty values and a
  final coding other than `chunked` are rejected. CL+TE was confirmed at runtime
  (`400`, then close).
- `Int64.fromHexStr` cannot wrap: at most 16 digits, and the first of 16 is at most 7.
- Unread request bodies are drained before the next request.
- Checkout and return are done under `connLock`, stale timers are defeated by
  `lifeState`, and no pool leak was found.
- `returnConn` tests `isClosed` before taking the lock, so `close()` racing
  `read()` could pool a closed connection. The source documents bodies as
  single-consumer and forbids that race, so this is not counted as a finding.

Not confirmed: `getBodyProvider` cancels the read timer on a 1xx response and it
does not appear to be re-armed, so waiting for the final response may have no timeout.

## What the model covers

Bytes are framing tokens, a chunk holds one byte, and the bounds are 3
connections, 2 requesters, pool size 2 and 3 exchanges. The spec does not model
TLS, proxies, upgrades, HTTP/1.0, timeouts as durations, or responses split
across reads.

| Constant set to FALSE | Invariant violated | At `1d65f0de` |
| --- | --- | --- |
| `CheckResidue` | `NoUnconsumedBodyReuse` | missing, H1-1 |
| `CloseOnSkippedBody` | `NoUnconsumedBodyReuse` | missing, H1-2 |
| `LatchBodyError` | `NoUnconsumedBodyReuse` | missing, H1-3 |
| `HonorResponseClose` | `ClosedConnNeverReused` | missing, H1-4 |
| `RejectAmbiguous` | `NoAmbiguousClTeAccepted` | present |
| `HonorShouldClose` | `ClosedConnNeverReused` | present |
| `DrainBody` | `NoUnconsumedBodyReuse` | present |
| `GuardTimer` | `ClosedConnNeverReused` | present |
| `AtomicPop` | `NoDoubleCheckoutFromPool` | present |

The shipped `.cfg` sets all of them to TRUE, so a passing run describes the fixed
protocol, not HEAD. TLC 2.19 and the Python checker both find 32,517 distinct
states there and 131,496 with the four missing protections off.

    python3 bfs_stdx_http1.py --stdx /tmp/wt_stdx_enc_log

Exit status 0 means the checks passed. Bugs still in the source are printed as
`[FIND]` and do not change it.
