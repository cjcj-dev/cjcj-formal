--------------------------- MODULE Http1WsProtocol ---------------------------
(*
 * Formal TLA+ specification of cangjie-stdx HTTP/1.1 optimized single-slab
 * parser, chunked transfer encoding, Expect: 100-continue, keep-alive
 * pipelining, response writev staging/drain lifecycle, and WebSocket RFC 6455
 * framing/masking/fragmentation/UTF-8/close state machine.
 *
 * Production anchors (repo: stdx, src/stdx/net/http/):
 *   - buffered_conn.cj: NativeBuf, NativeBufPool, BufferedReader
 *     (tryRequestHead, scanField, waitForByte, releaseWindow),
 *     BufferedWriter (sendResponse, writeChunk)
 *   - http_server1_1.cj: HttpServer1 (serve, process, keepAlive),
 *     HttpEngineConn1 (readRequest, checkHeaderFields, consumeRequest,
 *     writeResponse, detachForUpgrade), ResponseBuffer
 *   - http_body.cj: HttpNormalBodyProvider, HttpChunkedBodyProvider,
 *     HttpExpectBodyProvider
 *   - utils.cj, message_utils.cj: checkClAndTe, checkTe, checkCl
 *   - websocket.cj, websocket_frame.cj, websocket_utf8.cj: WebSocket
 *     (read, writeDataFrames, writeFrame, writeCloseFrame, upgradeFromServer,
 *     upgradeFromClient, validateUpgradeResponse, responseAndThrows),
 *     Utf8Validator
 *)
EXTENDS Integers, FiniteSets

CONSTANTS
    MaxReqs,                  \* Bounded HTTP/1.1 pipelined exchanges (e.g., 3)
    MaxWsFrames,              \* Bounded WebSocket frame operations (e.g., 4)
    \* --- 15 Protection toggles (all TRUE in nominal fixed model) ---
    RejectAmbiguousClTe,      \* RFC 9112 §6.3: reject CL+TE & conflicting dup CL
    RejectClTrailingComma,    \* Reject trailing-comma CL ("5,") [FIND: message_utils.cj:246]
    PreservePipelinedBytes,   \* Never drop buffered bytes on waitForRequest/upgrade
    DrainAndLatchBody,        \* Drain unread body & latch failed body provider
    HonorResponseClose,       \* Close keep-alive when responseClose or shouldClose
    Skip100OnReject,          \* RFC 9110 §10.1.1: no 100 Continue on rejection [FIND: http_server1_1.cj:151]
    ReleaseGrownWritevBuf,    \* ResponseBuffer.reset releases grown native window
    CloseOnFailedUpgrade,     \* Close socket on failed WS upgrade [FIND: websocket.cj:1100]
    RejectEmptyAccept,        \* Reject vacuous empty Accept/Upgrade [FIND: websocket.cj:869,887]
    EnforceWsMasking,         \* RFC 6455 §5.1: C->S masked, S->C unmasked
    EnforceWsLengthAndCtrl,   \* RFC 6455 §5.2/5.5: minimal len, MSB=0, ctrl<=125 & FIN=1
    EnforceWsFragmentation,   \* RFC 6455 §5.4/5.6: fragment state & interleaved ctrl
    EnforceWsUtf8Complete,    \* RFC 6455 §8.1: reject incomplete UTF-8 on TEXT FIN=1
    AtomicFragWrite,          \* Serialize fragmented writeDataFrames [FIND: websocket.cj:464]
    EnforceWsCloseHandshake   \* RFC 6455 §5.5.1: no data after close sent; no read after close rcvd

VARIABLES
    mode,              \* "HTTP1" | "WS" | "CLOSED"
    h1Phase,           \* "IDLE" | "PARTIAL_HDR" | "HANDLER" | "RESPOND"
    slabState,         \* "NONE" | "LIVE" | "WAIT_BYTE"
    remBytes,          \* 0..2 buffered unread bytes in BufferedReader
    framing,           \* "NONE" | "CL" | "CHUNKED"
    expectState,       \* "NONE" | "PENDING" | "SENT_100"
    handlerReject,     \* BOOLEAN: handler chose 4xx/5xx rejection without reading body
    bodyRem,           \* 0..1 unread HTTP request body units
    bodyFailed,        \* BOOLEAN: HttpNormalBodyProvider/HttpChunkedBodyProvider.failed
    respClose,         \* BOOLEAN: HttpEngineConn1.responseClose
    shouldClose,       \* BOOLEAN: HttpEngineConn1.shouldClose
    writevState,       \* "IDLE" | "INLINE" | "GROWN" | "WRITEV_2IOV"
    grownBufLeaked,    \* BOOLEAN: grown ResponseBuffer native window not released
    leakedSocket,      \* BOOLEAN: unowned open socket left after failed upgrade
    wsCloseState,      \* "OPEN" | "CLOSE_SENT" | "CLOSE_RCVD" | "BOTH_CLOSED"
    wsFragKind,        \* "NONE" | "TEXT" | "BINARY"
    wsUtf8Pending,     \* BOOLEAN: split multi-byte UTF-8 sequence pending across TEXT fragments
    wsTxWriter,        \* "IDLE" | "WRITING_FRAG"
    wsWireViolation,   \* BOOLEAN: any RFC 6455 framing/masking/UTF-8/close violation
    h1Violation,       \* BOOLEAN: any HTTP/1.1 smuggling/slab/drain/100-continue violation
    reqCount,          \* 0..MaxReqs
    wsFrames           \* 0..MaxWsFrames

vars == <<mode, h1Phase, slabState, remBytes, framing, expectState,
          handlerReject, bodyRem, bodyFailed, respClose, shouldClose,
          writevState, grownBufLeaked, leakedSocket, wsCloseState,
          wsFragKind, wsUtf8Pending, wsTxWriter, wsWireViolation,
          h1Violation, reqCount, wsFrames>>

TypeOK ==
    /\ mode \in {"HTTP1", "WS", "CLOSED"}
    /\ h1Phase \in {"IDLE", "PARTIAL_HDR", "HANDLER", "RESPOND"}
    /\ slabState \in {"NONE", "LIVE", "WAIT_BYTE"}
    /\ remBytes \in 0..2
    /\ framing \in {"NONE", "CL", "CHUNKED"}
    /\ expectState \in {"NONE", "PENDING", "SENT_100"}
    /\ handlerReject \in BOOLEAN
    /\ bodyRem \in 0..1
    /\ bodyFailed \in BOOLEAN
    /\ respClose \in BOOLEAN
    /\ shouldClose \in BOOLEAN
    /\ writevState \in {"IDLE", "INLINE", "GROWN", "WRITEV_2IOV"}
    /\ grownBufLeaked \in BOOLEAN
    /\ leakedSocket \in BOOLEAN
    /\ wsCloseState \in {"OPEN", "CLOSE_SENT", "CLOSE_RCVD", "BOTH_CLOSED"}
    /\ wsFragKind \in {"NONE", "TEXT", "BINARY"}
    /\ wsUtf8Pending \in BOOLEAN
    /\ wsTxWriter \in {"IDLE", "WRITING_FRAG"}
    /\ wsWireViolation \in BOOLEAN
    /\ h1Violation \in BOOLEAN
    /\ reqCount \in 0..MaxReqs
    /\ wsFrames \in 0..MaxWsFrames

Init ==
    /\ mode = "HTTP1"
    /\ h1Phase = "IDLE"
    /\ slabState = "NONE"
    /\ remBytes = 0
    /\ framing = "NONE"
    /\ expectState = "NONE"
    /\ handlerReject = FALSE
    /\ bodyRem = 0
    /\ bodyFailed = FALSE
    /\ respClose = FALSE
    /\ shouldClose = FALSE
    /\ writevState = "IDLE"
    /\ grownBufLeaked = FALSE
    /\ leakedSocket = FALSE
    /\ wsCloseState = "OPEN"
    /\ wsFragKind = "NONE"
    /\ wsUtf8Pending = FALSE
    /\ wsTxWriter = "IDLE"
    /\ wsWireViolation = FALSE
    /\ h1Violation = FALSE
    /\ reqCount = 0
    /\ wsFrames = 0

\* ============================================================================
\* Part 1: HTTP/1.1 Single-Slab Buffer, Framing, Pipelining & Writev Lifecycle
\* ============================================================================

H1IdleWaitForByte ==
    /\ mode = "HTTP1"
    /\ h1Phase = "IDLE"
    /\ reqCount < MaxReqs
    /\ IF remBytes = 0
       THEN /\ slabState' = "WAIT_BYTE"
            /\ remBytes' = 1
            /\ h1Phase' = "PARTIAL_HDR"
            /\ h1Violation' = h1Violation
       ELSE /\ ~PreservePipelinedBytes
            /\ slabState' = "WAIT_BYTE"
            /\ remBytes' = 0
            /\ h1Phase' = "PARTIAL_HDR"
            /\ h1Violation' = TRUE
    /\ UNCHANGED <<mode, framing, expectState, handlerReject, bodyRem, bodyFailed,
                   respClose, shouldClose, writevState, grownBufLeaked, leakedSocket,
                   wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                   wsWireViolation, reqCount, wsFrames>>

H1PartialHeaderSegment ==
    /\ mode = "HTTP1"
    /\ h1Phase = "IDLE"
    /\ reqCount < MaxReqs
    /\ remBytes = 0
    /\ slabState' = "LIVE"
    /\ remBytes' = 1
    /\ h1Phase' = "PARTIAL_HDR"
    /\ UNCHANGED <<mode, framing, expectState, handlerReject, bodyRem, bodyFailed,
                   respClose, shouldClose, writevState, grownBufLeaked, leakedSocket,
                   wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                   wsWireViolation, h1Violation, reqCount, wsFrames>>

H1ParseRequest(kind, hasExpect, nextRem) ==
    /\ mode = "HTTP1"
    /\ h1Phase \in {"IDLE", "PARTIAL_HDR"}
    /\ reqCount < MaxReqs
    /\ kind \in {"NONE", "CL", "CHUNKED", "AMBIG_CL_TE", "DUP_CL_DIFF", "CL_TRAILING_COMMA"}
    /\ hasExpect \in BOOLEAN
    /\ nextRem \in 0..1
    /\ (hasExpect => kind \in {"CL", "CHUNKED"})
    /\ IF kind \in {"AMBIG_CL_TE", "DUP_CL_DIFF"}
       THEN IF RejectAmbiguousClTe
            THEN /\ mode' = "CLOSED"
                 /\ slabState' = "NONE"
                 /\ remBytes' = 0
                 /\ h1Phase' = "IDLE"
                 /\ writevState' = "IDLE"
                 /\ UNCHANGED <<framing, expectState, handlerReject, bodyRem, bodyFailed,
                                respClose, shouldClose, grownBufLeaked, leakedSocket,
                                wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                wsWireViolation, h1Violation, reqCount, wsFrames>>
            ELSE /\ h1Violation' = TRUE
                 /\ h1Phase' = "HANDLER"
                 /\ slabState' = "LIVE"
                 /\ remBytes' = nextRem
                 /\ framing' = "CL"
                 /\ expectState' = "NONE"
                 /\ handlerReject' = FALSE
                 /\ bodyRem' = 1
                 /\ reqCount' = reqCount + 1
                 /\ UNCHANGED <<mode, bodyFailed, respClose, shouldClose, writevState,
                                grownBufLeaked, leakedSocket, wsCloseState, wsFragKind,
                                wsUtf8Pending, wsTxWriter, wsWireViolation, wsFrames>>
       ELSE IF kind = "CL_TRAILING_COMMA"
            THEN IF RejectClTrailingComma
                 THEN /\ mode' = "CLOSED"
                      /\ slabState' = "NONE"
                      /\ remBytes' = 0
                      /\ h1Phase' = "IDLE"
                      /\ writevState' = "IDLE"
                      /\ UNCHANGED <<framing, expectState, handlerReject, bodyRem, bodyFailed,
                                     respClose, shouldClose, grownBufLeaked, leakedSocket,
                                     wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                     wsWireViolation, h1Violation, reqCount, wsFrames>>
                 ELSE /\ h1Violation' = TRUE
                      /\ h1Phase' = "HANDLER"
                      /\ slabState' = "LIVE"
                      /\ remBytes' = nextRem
                      /\ framing' = "CL"
                      /\ expectState' = "NONE"
                      /\ handlerReject' = FALSE
                      /\ bodyRem' = 1
                      /\ reqCount' = reqCount + 1
                      /\ UNCHANGED <<mode, bodyFailed, respClose, shouldClose, writevState,
                                     grownBufLeaked, leakedSocket, wsCloseState, wsFragKind,
                                     wsUtf8Pending, wsTxWriter, wsWireViolation, wsFrames>>
            ELSE /\ h1Phase' = "HANDLER"
                 /\ slabState' = "LIVE"
                 /\ remBytes' = nextRem
                 /\ framing' = kind
                 /\ expectState' = IF hasExpect THEN "PENDING" ELSE "NONE"
                 /\ handlerReject' = FALSE
                 /\ bodyRem' = IF kind = "NONE" THEN 0 ELSE 1
                 /\ bodyFailed' = FALSE
                 /\ respClose' = FALSE
                 /\ shouldClose' = FALSE
                 /\ writevState' = "IDLE"
                 /\ reqCount' = reqCount + 1
                 /\ UNCHANGED <<mode, grownBufLeaked, leakedSocket, wsCloseState,
                                wsFragKind, wsUtf8Pending, wsTxWriter, wsWireViolation,
                                h1Violation, wsFrames>>

\* Handler reads body (triggering 100-continue if pending), either succeeding or failing.
H1HandlerReadBody(ok) ==
    /\ mode = "HTTP1"
    /\ h1Phase = "HANDLER"
    /\ bodyRem = 1
    /\ ~bodyFailed
    /\ ~handlerReject
    /\ expectState' = IF expectState = "PENDING" THEN "SENT_100" ELSE expectState
    /\ IF ok
       THEN /\ bodyRem' = 0
            /\ UNCHANGED <<bodyFailed, shouldClose>>
       ELSE /\ bodyFailed' = TRUE
            /\ shouldClose' = IF DrainAndLatchBody THEN TRUE ELSE shouldClose
            /\ UNCHANGED bodyRem
    /\ UNCHANGED <<mode, h1Phase, slabState, remBytes, framing, handlerReject,
                   respClose, writevState, grownBufLeaked, leakedSocket,
                   wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                   wsWireViolation, h1Violation, reqCount, wsFrames>>

\* Handler chooses an immediate rejection (e.g. 401/403/413) without reading Expect body.
H1HandlerReject ==
    /\ mode = "HTTP1"
    /\ h1Phase = "HANDLER"
    /\ expectState = "PENDING"
    /\ ~handlerReject
    /\ handlerReject' = TRUE
    /\ UNCHANGED <<mode, h1Phase, slabState, remBytes, framing, expectState,
                   bodyRem, bodyFailed, respClose, shouldClose, writevState,
                   grownBufLeaked, leakedSocket, wsCloseState, wsFragKind,
                   wsUtf8Pending, wsTxWriter, wsWireViolation, h1Violation,
                   reqCount, wsFrames>>

\* Handler initiates HTTP/1.1 -> WebSocket upgrade (succeeds or fails).
H1UpgradeToWs(validReq, validClientAccept) ==
    /\ mode = "HTTP1"
    /\ h1Phase = "HANDLER"
    /\ framing = "NONE"
    /\ bodyRem = 0
    /\ IF ~validReq
       THEN IF CloseOnFailedUpgrade
            THEN /\ mode' = "CLOSED"
                 /\ slabState' = "NONE"
                 /\ remBytes' = 0
                 /\ h1Phase' = "IDLE"
                 /\ writevState' = "IDLE"
                 /\ UNCHANGED <<framing, expectState, handlerReject, bodyRem, bodyFailed,
                                respClose, shouldClose, grownBufLeaked, leakedSocket,
                                wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                wsWireViolation, h1Violation, reqCount, wsFrames>>
            ELSE /\ mode' = "CLOSED"
                 /\ slabState' = "NONE"
                 /\ remBytes' = 0
                 /\ leakedSocket' = TRUE
                 /\ h1Phase' = "IDLE"
                 /\ writevState' = "IDLE"
                 /\ UNCHANGED <<framing, expectState, handlerReject, bodyRem, bodyFailed,
                                respClose, shouldClose, grownBufLeaked,
                                wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                wsWireViolation, h1Violation, reqCount, wsFrames>>
       ELSE IF ~validClientAccept
            THEN IF RejectEmptyAccept
                 THEN /\ mode' = "CLOSED"
                      /\ slabState' = "NONE"
                      /\ remBytes' = 0
                      /\ h1Phase' = "IDLE"
                      /\ writevState' = "IDLE"
                      /\ UNCHANGED <<framing, expectState, handlerReject, bodyRem, bodyFailed,
                                     respClose, shouldClose, grownBufLeaked, leakedSocket,
                                     wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                     wsWireViolation, h1Violation, reqCount, wsFrames>>
                 ELSE /\ mode' = "WS"
                      /\ wsWireViolation' = TRUE
                      /\ slabState' = "NONE"
                      /\ h1Phase' = "IDLE"
                      /\ writevState' = "IDLE"
                      /\ UNCHANGED <<remBytes, framing, expectState, handlerReject, bodyRem,
                                     bodyFailed, respClose, shouldClose, grownBufLeaked,
                                     leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending,
                                     wsTxWriter, h1Violation, reqCount, wsFrames>>
            ELSE /\ mode' = "WS"
                 /\ slabState' = "NONE"
                 /\ h1Phase' = "IDLE"
                 /\ writevState' = "IDLE"
                 /\ IF ~PreservePipelinedBytes /\ remBytes > 0
                    THEN /\ remBytes' = 0
                         /\ h1Violation' = TRUE
                    ELSE UNCHANGED <<remBytes, h1Violation>>
                 /\ UNCHANGED <<framing, expectState, handlerReject, bodyRem, bodyFailed,
                                respClose, shouldClose, grownBufLeaked, leakedSocket,
                                wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                wsWireViolation, reqCount, wsFrames>>

\* consumeRequest drains unread request body before writing response.
H1DrainRequestBody ==
    /\ mode = "HTTP1"
    /\ h1Phase = "HANDLER"
    /\ h1Phase' = "RESPOND"
    /\ IF handlerReject /\ expectState = "PENDING"
       THEN IF Skip100OnReject
            THEN \* RFC 9110 §10.1.1: do NOT send 100 Continue; close conn after final rejection
                 /\ respClose' = TRUE
                 /\ shouldClose' = TRUE
                 /\ bodyRem' = 0
                 /\ UNCHANGED <<expectState, h1Violation>>
            ELSE \* Real bug [http_server1_1.cj:151]: consumeRequest emits 100 Continue on rejection!
                 /\ expectState' = "SENT_100"
                 /\ bodyRem' = 0
                 /\ h1Violation' = TRUE
                 /\ UNCHANGED <<respClose, shouldClose>>
       ELSE IF bodyFailed
            THEN /\ IF DrainAndLatchBody
                    THEN /\ shouldClose' = TRUE
                         /\ respClose' = TRUE
                    ELSE UNCHANGED <<shouldClose, respClose>>
                 /\ UNCHANGED <<expectState, bodyRem, h1Violation>>
            ELSE IF bodyRem > 0
                 THEN /\ IF DrainAndLatchBody
                         THEN bodyRem' = 0
                         ELSE UNCHANGED bodyRem
                      /\ UNCHANGED <<expectState, shouldClose, respClose, h1Violation>>
                 ELSE UNCHANGED <<expectState, bodyRem, shouldClose, respClose, h1Violation>>
    /\ UNCHANGED <<mode, slabState, remBytes, framing, handlerReject, bodyFailed,
                   writevState, grownBufLeaked, leakedSocket, wsCloseState,
                   wsFragKind, wsUtf8Pending, wsTxWriter, wsWireViolation,
                   reqCount, wsFrames>>

\* ResponseBuffer.begin + staging in INLINE / GROWN / WRITEV_2IOV mode.
H1StageResponse(wmode, setClose) ==
    /\ mode = "HTTP1"
    /\ h1Phase = "RESPOND"
    /\ writevState = "IDLE"
    /\ wmode \in {"INLINE", "GROWN", "WRITEV_2IOV"}
    /\ setClose \in BOOLEAN
    /\ writevState' = wmode
    /\ respClose' = (respClose \/ setClose)
    /\ UNCHANGED <<mode, h1Phase, slabState, remBytes, framing, expectState,
                   handlerReject, bodyRem, bodyFailed, shouldClose,
                   grownBufLeaked, leakedSocket, wsCloseState, wsFragKind,
                   wsUtf8Pending, wsTxWriter, wsWireViolation, h1Violation,
                   reqCount, wsFrames>>

\* BufferedWriter.sendResponse + ResponseBuffer.reset + keepAlive decision.
H1SendResponseAndDecideKeepAlive ==
    /\ mode = "HTTP1"
    /\ h1Phase = "RESPOND"
    /\ writevState \in {"INLINE", "GROWN", "WRITEV_2IOV"}
    /\ LET leakNow == (writevState = "GROWN" /\ ~ReleaseGrownWritevBuf)
           mustClose == IF HonorResponseClose
                        THEN (respClose \/ shouldClose)
                        ELSE FALSE
       IN /\ grownBufLeaked' = (grownBufLeaked \/ leakNow)
          /\ IF mustClose
             THEN /\ mode' = "CLOSED"
                  /\ slabState' = "NONE"
                  /\ remBytes' = 0
                  /\ h1Phase' = "IDLE"
                  /\ writevState' = "IDLE"
                  /\ UNCHANGED <<framing, expectState, handlerReject, bodyRem,
                                 bodyFailed, respClose, shouldClose, leakedSocket,
                                 wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                 wsWireViolation, h1Violation, reqCount, wsFrames>>
             ELSE /\ h1Phase' = "IDLE"
                  /\ writevState' = "IDLE"
                  /\ framing' = "NONE"
                  /\ expectState' = "NONE"
                  /\ handlerReject' = FALSE
                  /\ h1Violation' = (h1Violation \/ bodyRem > 0 \/ bodyFailed \/ respClose \/ shouldClose)
                  /\ UNCHANGED <<mode, slabState, remBytes, bodyRem, bodyFailed,
                                 respClose, shouldClose, leakedSocket, wsCloseState,
                                 wsFragKind, wsUtf8Pending, wsTxWriter, wsWireViolation,
                                 reqCount, wsFrames>>

\* ============================================================================
\* Part 2: WebSocket RFC 6455 Framing, Masking, Fragmentation, UTF-8 & Close
\* ============================================================================

WsReceiveFrame(ftype, fin, maskedOk, lenCtrlOk, utf8Split) ==
    /\ mode = "WS"
    /\ wsFrames < MaxWsFrames
    /\ ftype \in {"TEXT", "BINARY", "CONT", "PING", "CLOSE"}
    /\ fin \in BOOLEAN
    /\ maskedOk \in BOOLEAN
    /\ lenCtrlOk \in BOOLEAN
    /\ utf8Split \in BOOLEAN
    \* Only TEXT and CONT carry meaningful split-UTF-8 state
    /\ (utf8Split => ftype \in {"TEXT", "CONT"})
    /\ wsFrames' = wsFrames + 1
    /\ IF wsCloseState \in {"CLOSE_RCVD", "BOTH_CLOSED"}
       THEN IF EnforceWsCloseHandshake
            THEN /\ mode' = "CLOSED"
                 /\ UNCHANGED <<wsCloseState, wsFragKind, wsUtf8Pending, wsWireViolation>>
            ELSE /\ wsWireViolation' = TRUE
                 /\ UNCHANGED <<mode, wsCloseState, wsFragKind, wsUtf8Pending>>
       ELSE IF ~maskedOk
            THEN IF EnforceWsMasking
                 THEN /\ mode' = "CLOSED"
                      /\ wsCloseState' = "BOTH_CLOSED"
                      /\ UNCHANGED <<wsFragKind, wsUtf8Pending, wsWireViolation>>
                 ELSE /\ wsWireViolation' = TRUE
                      /\ UNCHANGED <<mode, wsCloseState, wsFragKind, wsUtf8Pending>>
            ELSE IF ~lenCtrlOk \/ (ftype \in {"PING", "CLOSE"} /\ ~fin)
                 THEN IF EnforceWsLengthAndCtrl
                      THEN /\ mode' = "CLOSED"
                           /\ wsCloseState' = "BOTH_CLOSED"
                           /\ UNCHANGED <<wsFragKind, wsUtf8Pending, wsWireViolation>>
                      ELSE /\ wsWireViolation' = TRUE
                           /\ UNCHANGED <<mode, wsCloseState, wsFragKind, wsUtf8Pending>>
                 ELSE IF (ftype = "CONT" /\ wsFragKind = "NONE") \/
                         (ftype \in {"TEXT", "BINARY"} /\ wsFragKind # "NONE")
                      THEN IF EnforceWsFragmentation
                           THEN /\ mode' = "CLOSED"
                                /\ wsCloseState' = "BOTH_CLOSED"
                                /\ UNCHANGED <<wsFragKind, wsUtf8Pending, wsWireViolation>>
                           ELSE /\ wsWireViolation' = TRUE
                                /\ UNCHANGED <<mode, wsCloseState, wsFragKind, wsUtf8Pending>>
                      ELSE \* Valid framing; check incremental UTF-8 completion on TEXT/CONT FIN=1
                           LET isTextFrame == (ftype = "TEXT") \/ (ftype = "CONT" /\ wsFragKind = "TEXT")
                               nextPending == IF isTextFrame THEN utf8Split ELSE wsUtf8Pending
                           IN IF isTextFrame /\ fin /\ nextPending
                              THEN \* Incomplete multi-byte UTF-8 at end of TEXT message (RFC 6455 §8.1)
                                   IF EnforceWsUtf8Complete
                                   THEN /\ mode' = "CLOSED"
                                        /\ wsCloseState' = "BOTH_CLOSED"
                                        /\ UNCHANGED <<wsFragKind, wsUtf8Pending, wsWireViolation>>
                                   ELSE /\ wsWireViolation' = TRUE
                                        /\ wsFragKind' = "NONE"
                                        /\ wsUtf8Pending' = FALSE
                                        /\ UNCHANGED <<mode, wsCloseState>>
                              ELSE /\ wsFragKind' = CASE ftype = "TEXT"   -> IF fin THEN "NONE" ELSE "TEXT"
                                                      [] ftype = "BINARY" -> IF fin THEN "NONE" ELSE "BINARY"
                                                      [] ftype = "CONT"   -> IF fin THEN "NONE" ELSE wsFragKind
                                                      [] OTHER            -> wsFragKind
                                   /\ wsUtf8Pending' = IF isTextFrame
                                                       THEN (IF fin THEN FALSE ELSE utf8Split)
                                                       ELSE wsUtf8Pending
                                   /\ wsCloseState' = IF ftype = "CLOSE"
                                                      THEN (IF wsCloseState = "CLOSE_SENT"
                                                            THEN "BOTH_CLOSED" ELSE "CLOSE_RCVD")
                                                      ELSE wsCloseState
                                   /\ UNCHANGED <<mode, wsWireViolation>>
    /\ UNCHANGED <<h1Phase, slabState, remBytes, framing, expectState,
                   handlerReject, bodyRem, bodyFailed, respClose, shouldClose,
                   writevState, grownBufLeaked, leakedSocket, wsTxWriter,
                   h1Violation, reqCount>>

WsSendDataStart(fragmented) ==
    /\ mode = "WS"
    /\ wsFrames < MaxWsFrames
    /\ fragmented \in BOOLEAN
    /\ wsFrames' = wsFrames + 1
    /\ IF wsCloseState \in {"CLOSE_SENT", "BOTH_CLOSED"}
       THEN IF EnforceWsCloseHandshake
            THEN UNCHANGED <<wsTxWriter, wsWireViolation>>
            ELSE /\ wsWireViolation' = TRUE
                 /\ UNCHANGED wsTxWriter
       ELSE IF wsTxWriter = "WRITING_FRAG"
            THEN IF AtomicFragWrite
                 THEN UNCHANGED <<wsTxWriter, wsWireViolation>>
                 ELSE /\ wsWireViolation' = TRUE
                      /\ UNCHANGED wsTxWriter
            ELSE /\ wsTxWriter' = IF fragmented THEN "WRITING_FRAG" ELSE "IDLE"
                 /\ UNCHANGED wsWireViolation
    /\ UNCHANGED <<mode, h1Phase, slabState, remBytes, framing, expectState,
                   handlerReject, bodyRem, bodyFailed, respClose, shouldClose,
                   writevState, grownBufLeaked, leakedSocket, wsCloseState,
                   wsFragKind, wsUtf8Pending, h1Violation, reqCount>>

WsSendDataFinish ==
    /\ mode = "WS"
    /\ wsTxWriter = "WRITING_FRAG"
    /\ wsFrames < MaxWsFrames
    /\ wsFrames' = wsFrames + 1
    /\ IF wsCloseState \in {"CLOSE_SENT", "BOTH_CLOSED"}
       THEN IF EnforceWsCloseHandshake
            THEN /\ wsTxWriter' = "IDLE"
                 /\ UNCHANGED wsWireViolation
            ELSE /\ wsWireViolation' = TRUE
                 /\ wsTxWriter' = "IDLE"
       ELSE /\ wsTxWriter' = "IDLE"
            /\ UNCHANGED wsWireViolation
    /\ UNCHANGED <<mode, h1Phase, slabState, remBytes, framing, expectState,
                   handlerReject, bodyRem, bodyFailed, respClose, shouldClose,
                   writevState, grownBufLeaked, leakedSocket, wsCloseState,
                   wsFragKind, wsUtf8Pending, h1Violation, reqCount>>

WsSendClose ==
    /\ mode = "WS"
    /\ wsCloseState \in {"OPEN", "CLOSE_RCVD"}
    /\ wsFrames < MaxWsFrames
    /\ wsFrames' = wsFrames + 1
    /\ wsCloseState' = IF wsCloseState = "CLOSE_RCVD" THEN "BOTH_CLOSED" ELSE "CLOSE_SENT"
    /\ UNCHANGED <<mode, h1Phase, slabState, remBytes, framing, expectState,
                   handlerReject, bodyRem, bodyFailed, respClose, shouldClose,
                   writevState, grownBufLeaked, leakedSocket, wsFragKind,
                   wsUtf8Pending, wsTxWriter, wsWireViolation, h1Violation,
                   reqCount>>

WsCloseConn ==
    /\ mode = "WS"
    /\ wsCloseState = "BOTH_CLOSED"
    /\ mode' = "CLOSED"
    /\ remBytes' = 0
    /\ wsTxWriter' = "IDLE"
    /\ UNCHANGED <<h1Phase, slabState, framing, expectState, handlerReject,
                   bodyRem, bodyFailed, respClose, shouldClose, writevState,
                   grownBufLeaked, leakedSocket, wsCloseState, wsFragKind,
                   wsUtf8Pending, wsWireViolation, h1Violation, reqCount, wsFrames>>

CloseIdle ==
    /\ mode = "HTTP1"
    /\ h1Phase = "IDLE"
    /\ mode' = "CLOSED"
    /\ slabState' = "NONE"
    /\ remBytes' = 0
    /\ writevState' = "IDLE"
    /\ UNCHANGED <<h1Phase, framing, expectState, handlerReject, bodyRem,
                   bodyFailed, respClose, shouldClose, grownBufLeaked,
                   leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending,
                   wsTxWriter, wsWireViolation, h1Violation, reqCount, wsFrames>>

Next ==
    \/ H1IdleWaitForByte
    \/ H1PartialHeaderSegment
    \/ \E kind \in {"NONE", "CL", "CHUNKED", "AMBIG_CL_TE", "DUP_CL_DIFF", "CL_TRAILING_COMMA"},
          hasExpect \in BOOLEAN, nextRem \in 0..1 : H1ParseRequest(kind, hasExpect, nextRem)
    \/ \E ok \in BOOLEAN : H1HandlerReadBody(ok)
    \/ H1HandlerReject
    \/ \E validReq \in BOOLEAN, validAccept \in BOOLEAN : H1UpgradeToWs(validReq, validAccept)
    \/ H1DrainRequestBody
    \/ \E wmode \in {"INLINE", "GROWN", "WRITEV_2IOV"}, setClose \in BOOLEAN :
          H1StageResponse(wmode, setClose)
    \/ H1SendResponseAndDecideKeepAlive
    \/ \E ftype \in {"TEXT", "BINARY", "CONT", "PING", "CLOSE"},
          fin \in BOOLEAN, maskedOk \in BOOLEAN, lenCtrlOk \in BOOLEAN, utf8Split \in BOOLEAN :
          WsReceiveFrame(ftype, fin, maskedOk, lenCtrlOk, utf8Split)
    \/ \E fragmented \in BOOLEAN : WsSendDataStart(fragmented)
    \/ WsSendDataFinish
    \/ WsSendClose
    \/ WsCloseConn
    \/ CloseIdle

Spec == Init /\ [][Next]_vars

\* ============================================================================
\* Safety Invariants
\* ============================================================================

NoHttp1SmugglingOrSlabBug == ~h1Violation

NoLeakedUpgradeSocket == ~leakedSocket

NoGrownWritevLeak == ~grownBufLeaked

NoSlabLeakOnClose ==
    (mode = "CLOSED") => (slabState = "NONE" /\ writevState = "IDLE")

NoWsProtocolViolation == ~wsWireViolation

Utf8PendingOnlyInTextFrag ==
    wsUtf8Pending => (wsFragKind = "TEXT")

WritevOnlyInRespond ==
    (writevState # "IDLE") => (mode = "HTTP1" /\ h1Phase = "RESPOND")

=============================================================================
