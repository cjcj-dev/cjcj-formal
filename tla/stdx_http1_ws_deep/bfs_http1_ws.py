#!/usr/bin/env python3
"""Exact Python BFS model checker + 15 negative controls for Http1WsProtocol.tla.

Mirrors Http1WsProtocol.tla state-for-state and transition-for-transition so
TLC (when available) and Python BFS explore the exact same reachable state graph.
"""
from collections import deque
from dataclasses import dataclass

MAX_REQS = 3
MAX_WS_FRAMES = 4


@dataclass(frozen=True)
class Config:
    reject_ambiguous_cl_te: bool = True
    reject_cl_trailing_comma: bool = True
    preserve_pipelined_bytes: bool = True
    drain_and_latch_body: bool = True
    honor_response_close: bool = True
    skip_100_on_reject: bool = True
    release_grown_writev_buf: bool = True
    close_on_failed_upgrade: bool = True
    reject_empty_accept: bool = True
    enforce_ws_masking: bool = True
    enforce_ws_length_and_ctrl: bool = True
    enforce_ws_fragmentation: bool = True
    enforce_ws_utf8_complete: bool = True
    atomic_frag_write: bool = True
    enforce_ws_close_handshake: bool = True


INIT_STATE = (
    "HTTP1",   # 0: mode
    "IDLE",    # 1: h1Phase
    "NONE",    # 2: slabState
    0,         # 3: remBytes
    "NONE",    # 4: framing
    "NONE",    # 5: expectState
    False,     # 6: handlerReject
    0,         # 7: bodyRem
    False,     # 8: bodyFailed
    False,     # 9: respClose
    False,     # 10: shouldClose
    "IDLE",    # 11: writevState
    False,     # 12: grownBufLeaked
    False,     # 13: leakedSocket
    "OPEN",    # 14: wsCloseState
    "NONE",    # 15: wsFragKind
    False,     # 16: wsUtf8Pending
    "IDLE",    # 17: wsTxWriter
    False,     # 18: wsWireViolation
    False,     # 19: h1Violation
    0,         # 20: reqCount
    0,         # 21: wsFrames
)


def check_invariants(st):
    (mode, h1Phase, slabState, remBytes, framing, expectState, handlerReject,
     bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
     leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
     wsWireViolation, h1Violation, reqCount, wsFrames) = st

    if h1Violation:
        return "NoHttp1SmugglingOrSlabBug"
    if leakedSocket:
        return "NoLeakedUpgradeSocket"
    if grownBufLeaked:
        return "NoGrownWritevLeak"
    if mode == "CLOSED" and not (slabState == "NONE" and writevState == "IDLE"):
        return "NoSlabLeakOnClose"
    if wsWireViolation:
        return "NoWsProtocolViolation"
    if wsUtf8Pending and wsFragKind != "TEXT":
        return "Utf8PendingOnlyInTextFrag"
    if writevState != "IDLE" and not (mode == "HTTP1" and h1Phase == "RESPOND"):
        return "WritevOnlyInRespond"
    return None


def successors(st, cfg: Config):
    (mode, h1Phase, slabState, remBytes, framing, expectState, handlerReject,
     bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
     leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
     wsWireViolation, h1Violation, reqCount, wsFrames) = st
    out = []

    if mode == "HTTP1":
        # H1IdleWaitForByte
        if h1Phase == "IDLE" and reqCount < MAX_REQS:
            if remBytes == 0:
                out.append((
                    mode, "PARTIAL_HDR", "WAIT_BYTE", 1, framing, expectState, handlerReject,
                    bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                    leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                    wsWireViolation, h1Violation, reqCount, wsFrames
                ))
            elif not cfg.preserve_pipelined_bytes:
                out.append((
                    mode, "PARTIAL_HDR", "WAIT_BYTE", 0, framing, expectState, handlerReject,
                    bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                    leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                    wsWireViolation, True, reqCount, wsFrames
                ))

        # H1PartialHeaderSegment
        if h1Phase == "IDLE" and reqCount < MAX_REQS and remBytes == 0:
            out.append((
                mode, "PARTIAL_HDR", "LIVE", 1, framing, expectState, handlerReject,
                bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                wsWireViolation, h1Violation, reqCount, wsFrames
            ))

        # H1ParseRequest
        if h1Phase in ("IDLE", "PARTIAL_HDR") and reqCount < MAX_REQS:
            for kind in ("NONE", "CL", "CHUNKED", "AMBIG_CL_TE", "DUP_CL_DIFF", "CL_TRAILING_COMMA"):
                exp_opts = (False, True) if kind in ("CL", "CHUNKED") else (False,)
                for has_exp in exp_opts:
                    for next_rem in (0, 1):
                        if kind in ("AMBIG_CL_TE", "DUP_CL_DIFF"):
                            if cfg.reject_ambiguous_cl_te:
                                out.append((
                                    "CLOSED", "IDLE", "NONE", 0, framing, expectState, handlerReject,
                                    bodyRem, bodyFailed, respClose, shouldClose, "IDLE", grownBufLeaked,
                                    leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                    wsWireViolation, h1Violation, reqCount, wsFrames
                                ))
                            else:
                                out.append((
                                    mode, "HANDLER", "LIVE", next_rem, "CL", "NONE", False,
                                    1, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                                    leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                    wsWireViolation, True, reqCount + 1, wsFrames
                                ))
                        elif kind == "CL_TRAILING_COMMA":
                            if cfg.reject_cl_trailing_comma:
                                out.append((
                                    "CLOSED", "IDLE", "NONE", 0, framing, expectState, handlerReject,
                                    bodyRem, bodyFailed, respClose, shouldClose, "IDLE", grownBufLeaked,
                                    leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                    wsWireViolation, h1Violation, reqCount, wsFrames
                                ))
                            else:
                                out.append((
                                    mode, "HANDLER", "LIVE", next_rem, "CL", "NONE", False,
                                    1, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                                    leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                    wsWireViolation, True, reqCount + 1, wsFrames
                                ))
                        else:
                            out.append((
                                mode, "HANDLER", "LIVE", next_rem, kind,
                                "PENDING" if has_exp else "NONE", False,
                                0 if kind == "NONE" else 1,
                                False, False, False, "IDLE", grownBufLeaked,
                                leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                wsWireViolation, h1Violation, reqCount + 1, wsFrames
                            ))

        # H1HandlerReadBody
        if h1Phase == "HANDLER" and bodyRem == 1 and not bodyFailed and not handlerReject:
            n_exp = "SENT_100" if expectState == "PENDING" else expectState
            # ok = True
            out.append((
                mode, h1Phase, slabState, remBytes, framing, n_exp, handlerReject,
                0, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                wsWireViolation, h1Violation, reqCount, wsFrames
            ))
            # ok = False
            out.append((
                mode, h1Phase, slabState, remBytes, framing, n_exp, handlerReject,
                bodyRem, True, respClose, True if cfg.drain_and_latch_body else shouldClose,
                writevState, grownBufLeaked, leakedSocket, wsCloseState, wsFragKind,
                wsUtf8Pending, wsTxWriter, wsWireViolation, h1Violation, reqCount, wsFrames
            ))

        # H1HandlerReject
        if h1Phase == "HANDLER" and expectState == "PENDING" and not handlerReject:
            out.append((
                mode, h1Phase, slabState, remBytes, framing, expectState, True,
                bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                wsWireViolation, h1Violation, reqCount, wsFrames
            ))

        # H1UpgradeToWs
        if h1Phase == "HANDLER" and framing == "NONE" and bodyRem == 0:
            for valid_req in (False, True):
                for valid_accept in (False, True):
                    if not valid_req:
                        out.append((
                            "CLOSED", "IDLE", "NONE", 0, framing, expectState, handlerReject,
                            bodyRem, bodyFailed, respClose, shouldClose, "IDLE", grownBufLeaked,
                            leakedSocket if cfg.close_on_failed_upgrade else True,
                            wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                            wsWireViolation, h1Violation, reqCount, wsFrames
                        ))
                    elif not valid_accept:
                        if cfg.reject_empty_accept:
                            out.append((
                                "CLOSED", "IDLE", "NONE", 0, framing, expectState, handlerReject,
                                bodyRem, bodyFailed, respClose, shouldClose, "IDLE", grownBufLeaked,
                                leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                wsWireViolation, h1Violation, reqCount, wsFrames
                            ))
                        else:
                            out.append((
                                "WS", "IDLE", "NONE", remBytes, framing, expectState, handlerReject,
                                bodyRem, bodyFailed, respClose, shouldClose, "IDLE", grownBufLeaked,
                                leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                True, h1Violation, reqCount, wsFrames
                            ))
                    else:
                        if (not cfg.preserve_pipelined_bytes) and remBytes > 0:
                            n_rem, n_h1v = 0, True
                        else:
                            n_rem, n_h1v = remBytes, h1Violation
                        out.append((
                            "WS", "IDLE", "NONE", n_rem, framing, expectState, handlerReject,
                            bodyRem, bodyFailed, respClose, shouldClose, "IDLE", grownBufLeaked,
                            leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                            wsWireViolation, n_h1v, reqCount, wsFrames
                        ))

        # H1DrainRequestBody
        if h1Phase == "HANDLER":
            if handlerReject and expectState == "PENDING":
                if cfg.skip_100_on_reject:
                    n_exp, n_br, n_rc, n_sc, n_h1v = expectState, 0, True, True, h1Violation
                else:
                    n_exp, n_br, n_rc, n_sc, n_h1v = "SENT_100", 0, respClose, shouldClose, True
            elif bodyFailed:
                n_exp, n_br, n_h1v = expectState, bodyRem, h1Violation
                n_sc = True if cfg.drain_and_latch_body else shouldClose
                n_rc = True if cfg.drain_and_latch_body else respClose
            elif bodyRem > 0:
                n_exp, n_rc, n_sc, n_h1v = expectState, respClose, shouldClose, h1Violation
                n_br = 0 if cfg.drain_and_latch_body else bodyRem
            else:
                n_exp, n_br, n_rc, n_sc, n_h1v = expectState, bodyRem, respClose, shouldClose, h1Violation
            out.append((
                mode, "RESPOND", slabState, remBytes, framing, n_exp, handlerReject,
                n_br, bodyFailed, n_rc, n_sc, writevState, grownBufLeaked,
                leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                wsWireViolation, n_h1v, reqCount, wsFrames
            ))

        # H1StageResponse
        if h1Phase == "RESPOND" and writevState == "IDLE":
            for wmode in ("INLINE", "GROWN", "WRITEV_2IOV"):
                for set_close in (False, True):
                    out.append((
                        mode, h1Phase, slabState, remBytes, framing, expectState, handlerReject,
                        bodyRem, bodyFailed, respClose or set_close, shouldClose, wmode, grownBufLeaked,
                        leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                        wsWireViolation, h1Violation, reqCount, wsFrames
                    ))

        # H1SendResponseAndDecideKeepAlive
        if h1Phase == "RESPOND" and writevState in ("INLINE", "GROWN", "WRITEV_2IOV"):
            n_gbl = grownBufLeaked or (writevState == "GROWN" and not cfg.release_grown_writev_buf)
            must_close = (respClose or shouldClose) if cfg.honor_response_close else False
            if must_close:
                out.append((
                    "CLOSED", "IDLE", "NONE", 0, framing, expectState, handlerReject,
                    bodyRem, bodyFailed, respClose, shouldClose, "IDLE", n_gbl,
                    leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                    wsWireViolation, h1Violation, reqCount, wsFrames
                ))
            else:
                n_h1v = h1Violation or (bodyRem > 0) or bodyFailed or respClose or shouldClose
                out.append((
                    mode, "IDLE", slabState, remBytes, "NONE", "NONE", False,
                    bodyRem, bodyFailed, respClose, shouldClose, "IDLE", n_gbl,
                    leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                    wsWireViolation, n_h1v, reqCount, wsFrames
                ))

        # CloseIdle
        if h1Phase == "IDLE":
            out.append((
                "CLOSED", h1Phase, "NONE", 0, framing, expectState, handlerReject,
                bodyRem, bodyFailed, respClose, shouldClose, "IDLE", grownBufLeaked,
                leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                wsWireViolation, h1Violation, reqCount, wsFrames
            ))

    elif mode == "WS":
        if wsFrames < MAX_WS_FRAMES:
            nf = wsFrames + 1
            for ftype in ("TEXT", "BINARY", "CONT", "PING", "CLOSE"):
                utf8_opts = (False, True) if ftype in ("TEXT", "CONT") else (False,)
                for fin in (False, True):
                    for masked_ok in (False, True):
                        for len_ctrl_ok in (False, True):
                            for utf8_split in utf8_opts:
                                if wsCloseState in ("CLOSE_RCVD", "BOTH_CLOSED"):
                                    if cfg.enforce_ws_close_handshake:
                                        out.append((
                                            "CLOSED", h1Phase, slabState, remBytes, framing, expectState, handlerReject,
                                            bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                                            leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                            wsWireViolation, h1Violation, reqCount, nf
                                        ))
                                    else:
                                        out.append((
                                            mode, h1Phase, slabState, remBytes, framing, expectState, handlerReject,
                                            bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                                            leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                            True, h1Violation, reqCount, nf
                                        ))
                                elif not masked_ok:
                                    if cfg.enforce_ws_masking:
                                        out.append((
                                            "CLOSED", h1Phase, slabState, remBytes, framing, expectState, handlerReject,
                                            bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                                            leakedSocket, "BOTH_CLOSED", wsFragKind, wsUtf8Pending, wsTxWriter,
                                            wsWireViolation, h1Violation, reqCount, nf
                                        ))
                                    else:
                                        out.append((
                                            mode, h1Phase, slabState, remBytes, framing, expectState, handlerReject,
                                            bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                                            leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                            True, h1Violation, reqCount, nf
                                        ))
                                elif (not len_ctrl_ok) or (ftype in ("PING", "CLOSE") and not fin):
                                    if cfg.enforce_ws_length_and_ctrl:
                                        out.append((
                                            "CLOSED", h1Phase, slabState, remBytes, framing, expectState, handlerReject,
                                            bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                                            leakedSocket, "BOTH_CLOSED", wsFragKind, wsUtf8Pending, wsTxWriter,
                                            wsWireViolation, h1Violation, reqCount, nf
                                        ))
                                    else:
                                        out.append((
                                            mode, h1Phase, slabState, remBytes, framing, expectState, handlerReject,
                                            bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                                            leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                            True, h1Violation, reqCount, nf
                                        ))
                                elif (ftype == "CONT" and wsFragKind == "NONE") or (
                                    ftype in ("TEXT", "BINARY") and wsFragKind != "NONE"
                                ):
                                    if cfg.enforce_ws_fragmentation:
                                        out.append((
                                            "CLOSED", h1Phase, slabState, remBytes, framing, expectState, handlerReject,
                                            bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                                            leakedSocket, "BOTH_CLOSED", wsFragKind, wsUtf8Pending, wsTxWriter,
                                            wsWireViolation, h1Violation, reqCount, nf
                                        ))
                                    else:
                                        out.append((
                                            mode, h1Phase, slabState, remBytes, framing, expectState, handlerReject,
                                            bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                                            leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                                            True, h1Violation, reqCount, nf
                                        ))
                                else:
                                    is_text = (ftype == "TEXT") or (ftype == "CONT" and wsFragKind == "TEXT")
                                    next_pend = utf8_split if is_text else wsUtf8Pending
                                    if is_text and fin and next_pend:
                                        if cfg.enforce_ws_utf8_complete:
                                            out.append((
                                                "CLOSED", h1Phase, slabState, remBytes, framing, expectState, handlerReject,
                                                bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                                                leakedSocket, "BOTH_CLOSED", wsFragKind, wsUtf8Pending, wsTxWriter,
                                                wsWireViolation, h1Violation, reqCount, nf
                                            ))
                                        else:
                                            out.append((
                                                mode, h1Phase, slabState, remBytes, framing, expectState, handlerReject,
                                                bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                                                leakedSocket, wsCloseState, "NONE", False, wsTxWriter,
                                                True, h1Violation, reqCount, nf
                                            ))
                                    else:
                                        if ftype == "TEXT":
                                            n_fk = "NONE" if fin else "TEXT"
                                        elif ftype == "BINARY":
                                            n_fk = "NONE" if fin else "BINARY"
                                        elif ftype == "CONT":
                                            n_fk = "NONE" if fin else wsFragKind
                                        else:
                                            n_fk = wsFragKind
                                        n_u8 = (False if fin else utf8_split) if is_text else wsUtf8Pending
                                        if ftype == "CLOSE":
                                            n_cs = "BOTH_CLOSED" if wsCloseState == "CLOSE_SENT" else "CLOSE_RCVD"
                                        else:
                                            n_cs = wsCloseState
                                        out.append((
                                            mode, h1Phase, slabState, remBytes, framing, expectState, handlerReject,
                                            bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                                            leakedSocket, n_cs, n_fk, n_u8, wsTxWriter,
                                            wsWireViolation, h1Violation, reqCount, nf
                                        ))

            # WsSendDataStart
            for fragmented in (False, True):
                if wsCloseState in ("CLOSE_SENT", "BOTH_CLOSED"):
                    out.append((
                        mode, h1Phase, slabState, remBytes, framing, expectState, handlerReject,
                        bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                        leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                        wsWireViolation if cfg.enforce_ws_close_handshake else True,
                        h1Violation, reqCount, nf
                    ))
                elif wsTxWriter == "WRITING_FRAG":
                    out.append((
                        mode, h1Phase, slabState, remBytes, framing, expectState, handlerReject,
                        bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                        leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, wsTxWriter,
                        wsWireViolation if cfg.atomic_frag_write else True,
                        h1Violation, reqCount, nf
                    ))
                else:
                    out.append((
                        mode, h1Phase, slabState, remBytes, framing, expectState, handlerReject,
                        bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                        leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending,
                        "WRITING_FRAG" if fragmented else "IDLE",
                        wsWireViolation, h1Violation, reqCount, nf
                    ))

            # WsSendDataFinish
            if wsTxWriter == "WRITING_FRAG":
                n_wsv = wsWireViolation or (
                    wsCloseState in ("CLOSE_SENT", "BOTH_CLOSED") and not cfg.enforce_ws_close_handshake
                )
                out.append((
                    mode, h1Phase, slabState, remBytes, framing, expectState, handlerReject,
                    bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                    leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, "IDLE",
                    n_wsv, h1Violation, reqCount, nf
                ))

            # WsSendClose
            if wsCloseState in ("OPEN", "CLOSE_RCVD"):
                n_cs = "BOTH_CLOSED" if wsCloseState == "CLOSE_RCVD" else "CLOSE_SENT"
                out.append((
                    mode, h1Phase, slabState, remBytes, framing, expectState, handlerReject,
                    bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                    leakedSocket, n_cs, wsFragKind, wsUtf8Pending, wsTxWriter,
                    wsWireViolation, h1Violation, reqCount, nf
                ))

        # WsCloseConn
        if wsCloseState == "BOTH_CLOSED":
            out.append((
                "CLOSED", h1Phase, slabState, 0, framing, expectState, handlerReject,
                bodyRem, bodyFailed, respClose, shouldClose, writevState, grownBufLeaked,
                leakedSocket, wsCloseState, wsFragKind, wsUtf8Pending, "IDLE",
                wsWireViolation, h1Violation, reqCount, wsFrames
            ))

    return out


def run_bfs(cfg: Config, stop_on_violation: bool = False):
    visited = {INIT_STATE}
    queue = deque([INIT_STATE])
    edges = 0
    while queue:
        st = queue.popleft()
        viol = check_invariants(st)
        if viol is not None:
            return len(visited), edges, viol
        for nxt in successors(st, cfg):
            edges += 1
            if nxt not in visited:
                visited.add(nxt)
                if stop_on_violation:
                    v = check_invariants(nxt)
                    if v is not None:
                        return len(visited), edges, v
                queue.append(nxt)
    return len(visited), edges, None


MUTANTS = [
    ("RejectAmbiguousClTe=FALSE", Config(reject_ambiguous_cl_te=False), "NoHttp1SmugglingOrSlabBug"),
    ("RejectClTrailingComma=FALSE", Config(reject_cl_trailing_comma=False), "NoHttp1SmugglingOrSlabBug"),
    ("PreservePipelinedBytes=FALSE", Config(preserve_pipelined_bytes=False), "NoHttp1SmugglingOrSlabBug"),
    ("DrainAndLatchBody=FALSE", Config(drain_and_latch_body=False), "NoHttp1SmugglingOrSlabBug"),
    ("HonorResponseClose=FALSE", Config(honor_response_close=False), "NoHttp1SmugglingOrSlabBug"),
    ("Skip100OnReject=FALSE", Config(skip_100_on_reject=False), "NoHttp1SmugglingOrSlabBug"),
    ("ReleaseGrownWritevBuf=FALSE", Config(release_grown_writev_buf=False), "NoGrownWritevLeak"),
    ("CloseOnFailedUpgrade=FALSE", Config(close_on_failed_upgrade=False), "NoLeakedUpgradeSocket"),
    ("RejectEmptyAccept=FALSE", Config(reject_empty_accept=False), "NoWsProtocolViolation"),
    ("EnforceWsMasking=FALSE", Config(enforce_ws_masking=False), "NoWsProtocolViolation"),
    ("EnforceWsLengthAndCtrl=FALSE", Config(enforce_ws_length_and_ctrl=False), "NoWsProtocolViolation"),
    ("EnforceWsFragmentation=FALSE", Config(enforce_ws_fragmentation=False), "NoWsProtocolViolation"),
    ("EnforceWsUtf8Complete=FALSE", Config(enforce_ws_utf8_complete=False), "NoWsProtocolViolation"),
    ("AtomicFragWrite=FALSE", Config(atomic_frag_write=False), "NoWsProtocolViolation"),
    ("EnforceWsCloseHandshake=FALSE", Config(enforce_ws_close_handshake=False), "NoWsProtocolViolation"),
]


def check_model():
    states, edges, viol = run_bfs(Config(), stop_on_violation=False)
    assert viol is None, f"Nominal model violated {viol}"
    print(f"[PASS] Http1WsProtocol BFS nominal: {states} distinct states, {edges} transitions, 0 violations")

    for label, cfg, expected_inv in MUTANTS:
        m_states, _, m_viol = run_bfs(cfg, stop_on_violation=True)
        assert m_viol == expected_inv, f"Mutant {label}: expected {expected_inv}, got {m_viol}"
        print(f"[PASS] negative control {label:<30} -> caught {m_viol} ({m_states} states)")
    return states, edges, len(MUTANTS)


if __name__ == "__main__":
    check_model()
