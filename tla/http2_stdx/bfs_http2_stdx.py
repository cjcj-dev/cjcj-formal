#!/usr/bin/env python3
"""Exhaustive BFS mirror of Http2StreamFlowControl.tla and HttpCoroutinePool.tla.

usage: bfs_http2_stdx.py [--stdx DIR]      (default /tmp/wt_stdx_enc_log)

Checks, with the standard library only:
  1. both fixed protocols: every invariant of the .cfg over the full state
     space, the distinct-state count TLC reports, action coverage, witnesses;
  2. negative controls: each broken guard violates its own invariant;
  3. [FIND] probes (never fatal): the behaviour of the sources at HEAD 47d317e6;
  4. TLA+ / cfg / Python identifiers and the source anchors agree.
Exit status: 0 pass, 1 failure.
"""
import argparse
import json
import re
import sys
import time
from collections import deque, namedtuple
from pathlib import Path

HERE = Path(__file__).resolve().parent


def upd(tup, i, v):
    """tup with the 1-based element i replaced by v."""
    return tup[:i - 1] + (v,) + tup[i:]


# ------------------------------------------------- Http2StreamFlowControl.tla
H = namedtuple("H", "st everClosed buf puts hpc strWin strGrant strSent connWin "
                    "peerConn q wpc wcur ctl peerNeeds setpc remoteInit goaway "
                    "quit err bad")
LIVE = ("open", "halfLocal", "halfRemote")


def h2_init(c):
    n = c["NumStreams"]
    return H(("idle",) * n, (False,) * n, ("none",) * n, (0,) * n, ("none",) * n,
             (0,) * n, (0,) * n, (0,) * n, c["ConnInit"], c["ConnInit"], (0,) * n,
             "idle", 0, False, False, "idle", c["InitWin"], False, False, "none",
             False)


def h2_stopped(x, s):
    return x.st[s - 1] == "closed" or x.quit


def h2_close(x, c, targets):
    st, ever, buf, puts = list(x.st), list(x.everClosed), list(x.buf), list(x.puts)
    for s in targets:
        i = s - 1
        if st[i] not in LIVE:
            continue
        st[i], ever[i] = "closed", True
        if buf[i] == "held" or (not c["RecycleGuard"] and buf[i] != "none"):
            buf[i] = "pooled"
            puts[i] += 1
    return x._replace(st=tuple(st), everClosed=tuple(ever), buf=tuple(buf),
                      puts=tuple(puts))


def h2_read_update(x, c, streams):
    if c["CheckOverflow"] and x.connWin + 1 > c["MaxWindow"]:
        return h2_close(x, c, streams)._replace(err="flow", quit=True)
    return x._replace(connWin=x.connWin + 1)


def h2_app_leave(x, c, s):
    return c["WakeOnClose"] and x.hpc[s - 1] == "wait" and h2_stopped(x, s)


def h2_writer_wake(x, c):
    return x.wpc == "parked" and (
        x.connWin > 0 or (c["WakeOnClose"] and h2_stopped(x, x.wcur)))


def h2_next(x, c):
    streams = range(1, c["NumStreams"] + 1)
    for s in streams:
        i = s - 1
        st, live = x.st[i], x.st[i] in LIVE
        if st == "idle" and not x.goaway and not x.quit and (s == 1 or x.st[i - 1] != "idle"):
            yield "OpenStream(%d)" % s, x._replace(
                st=upd(x.st, s, "open"), hpc=upd(x.hpc, s, "wait"),
                strWin=upd(x.strWin, s, x.remoteInit))
        if (x.hpc[i] == "wait" and not x.quit and st in ("open", "halfRemote")
                and x.strWin[i] > 0):
            yield "AppSend(%d)" % s, x._replace(
                hpc=upd(x.hpc, s, "done"), strWin=upd(x.strWin, s, x.strWin[i] - 1),
                strSent=upd(x.strSent, s, x.strSent[i] + 1), q=upd(x.q, s, 1))
        if h2_app_leave(x, c, s):
            yield "AppLeave(%d)" % s, x._replace(hpc=upd(x.hpc, s, "done"))
        if x.wpc == "idle" and x.q[i] == 1:
            if live and not x.quit:
                if x.connWin > 0 or not c["CheckWindow"]:
                    y = x._replace(
                        st=upd(x.st, s, "closed" if st == "halfRemote" else "halfLocal"),
                        everClosed=upd(x.everClosed, s, x.everClosed[i] or st == "halfRemote"),
                        q=upd(x.q, s, 0), peerConn=x.peerConn - 1)
                    if c["DebitBeforeWrite"]:
                        y = y._replace(connWin=x.connWin - 1)
                    else:
                        y = y._replace(wpc="debit", wcur=s)
                    yield "WriteData(%d)" % s, y
                elif not c["WriterSkipsBlocked"]:
                    yield "WriterPark(%d)" % s, x._replace(wpc="parked", wcur=s)
            if h2_stopped(x, s):
                yield "DropData(%d)" % s, x._replace(q=upd(x.q, s, 0))
        if not x.quit and live and x.strGrant[i] == 0 and x.strWin[i] < c["MaxWindow"]:
            yield "GrantStream(%d)" % s, x._replace(
                strGrant=upd(x.strGrant, s, 1), strWin=upd(x.strWin, s, x.strWin[i] + 1))
        if not x.quit and st in ("open", "halfLocal"):
            if x.buf[i] == "none":
                yield "PeerData(%d)" % s, x._replace(buf=upd(x.buf, s, "held"))
            yield "PeerEnd(%d)" % s, x._replace(
                st=upd(x.st, s, "halfRemote" if st == "open" else "closed"),
                everClosed=upd(x.everClosed, s, x.everClosed[i] or st == "halfLocal"))
        if x.buf[i] == "held":
            yield "Consume(%d)" % s, x._replace(
                buf=upd(x.buf, s, "pooled"), puts=upd(x.puts, s, x.puts[i] + 1))
        if not x.quit and live:
            yield "RstStream(%d)" % s, h2_close(x, c, [s])
        if not c["ReopenGuard"] and not x.quit and st == "closed":
            yield "LateHeaders(%d)" % s, x._replace(st=upd(x.st, s, "open"))
    if x.setpc == "idle" and not x.quit:
        delta = c["NewInit"] - x.remoteInit
        y = x._replace(strWin=tuple(w + delta if x.st[k] in LIVE else w
                                    for k, w in enumerate(x.strWin)))
        yield "SettingsApply", (y._replace(remoteInit=c["NewInit"], setpc="done")
                                if c["SettingsAtomic"] else y._replace(setpc="publish"))
    if x.setpc == "publish":
        yield "SettingsPublish", x._replace(remoteInit=c["NewInit"], setpc="done")
    if x.wpc == "idle" and x.ctl and not x.quit:
        yield "WriteControl", x._replace(ctl=False, peerNeeds=False)
    if x.wpc == "debit":
        yield "WriteDebit", x._replace(connWin=x.connWin - 1, wpc="idle", wcur=0)
    if h2_writer_wake(x, c):
        yield "WriterWake", x._replace(wpc="idle", wcur=0)
    if x.quit:
        return
    if not x.peerNeeds:
        yield "PeerStall", x._replace(peerNeeds=True, ctl=True)
        if x.peerConn < c["MaxWindow"]:
            yield "GrantConn", h2_read_update(
                x._replace(peerConn=x.peerConn + 1), c, streams)
    if not x.bad and x.peerConn == c["MaxWindow"]:
        yield "BadGrant", h2_read_update(x._replace(bad=True), c, streams)
    if not x.goaway:
        yield "Goaway", h2_close(x, c, [s for s in streams if s > c["LastGoodId"]]
                                 )._replace(goaway=True)
    yield "Shutdown", h2_close(x, c, streams)._replace(quit=True)


def h2_type_ok(x, c, succ):
    return (set(x.st) <= {"idle", "closed", *LIVE} and set(x.buf) <= {"none", "held", "pooled"}
            and set(x.hpc) <= {"none", "wait", "done"} and set(x.q) <= {0, 1}
            and x.wpc in ("idle", "parked", "debit") and 0 <= x.wcur <= c["NumStreams"])


def h2_converged(x, c, succ):
    return x.setpc != "done" or all(
        x.st[i] not in LIVE or x.strWin[i] == c["NewInit"] + x.strGrant[i] - x.strSent[i]
        for i in range(c["NumStreams"]))


def h2_no_stranded(x, c, succ):
    for s in range(1, c["NumStreams"] + 1):
        if x.hpc[s - 1] == "wait" and h2_stopped(x, s) and not h2_app_leave(x, c, s):
            return False
    return not (x.wpc == "parked" and h2_stopped(x, x.wcur) and not h2_writer_wake(x, c))


H2 = dict(
    name="Http2StreamFlowControl", state=H, init=h2_init, next=h2_next, tlc_distinct=73864,
    config=dict(NumStreams=2, MaxWindow=2, ConnInit=1, InitWin=1, NewInit=0, LastGoodId=1,
                DebitBeforeWrite=True, WriterSkipsBlocked=True, SettingsAtomic=True,
                CheckOverflow=True, CheckWindow=True, WakeOnClose=True,
                RecycleGuard=True, ReopenGuard=True),
    invariants=dict(
        TypeOK=h2_type_ok,
        NoSilentOverflow=lambda x, c, n: x.connWin <= c["MaxWindow"]
        and all(w <= c["MaxWindow"] for w in x.strWin),
        NoNegativeSend=lambda x, c, n: x.connWin >= 0 and x.peerConn >= 0,
        NoSpuriousFlowError=lambda x, c, n: x.err != "flow" or x.bad,
        SettingsConverged=h2_converged,
        ClosedIsFinal=lambda x, c, n: all(
            not e or s == "closed" for e, s in zip(x.everClosed, x.st)),
        NoDoubleRecycle=lambda x, c, n: max(x.puts) <= 1,
        NoStrandedWaiter=h2_no_stranded,
        NoCircularWait=lambda x, c, n: not (
            x.wpc == "parked" and x.connWin <= 0 and x.ctl and x.peerNeeds)),
    actions="OpenStream AppSend AppLeave WriteData WriterPark DropData GrantStream PeerData "
            "PeerEnd Consume RstStream LateHeaders SettingsApply SettingsPublish WriteControl "
            "WriteDebit WriterWake PeerStall GrantConn BadGrant Goaway Shutdown".split(),
    mode_only={"WriterPark", "WriterWake", "WriteDebit", "SettingsPublish", "LateHeaders"},
    witnesses={
        "connection window reaches MaxWindow": lambda x: x.connWin == 2,
        "over-granting peer is rejected": lambda x: x.err == "flow" and x.bad,
        "DATA blocked at window 0 while a control frame is pending":
            lambda x: 1 in x.q and x.connWin == 0 and x.ctl,
        "SETTINGS drives a stream window negative": lambda x: min(x.strWin) < 0,
        "producer waits for window on a stream closed by RST/GOAWAY":
            lambda x: any(h == "wait" and s == "closed" for h, s in zip(x.hpc, x.st)),
        "GOAWAY keeps stream 1 alive and rejects stream 2":
            lambda x: x.goaway and x.st[0] in LIVE and x.st[1] == "closed",
        "both payloads recycled exactly once": lambda x: x.puts == (1, 1),
        "all streams closed cleanly without shutdown":
            lambda x: set(x.st) == {"closed"} and not x.quit},
    controls=[
        ("CheckOverflow", "NoSilentOverflow"), ("CheckWindow", "NoNegativeSend"),
        ("WakeOnClose", "NoStrandedWaiter"), ("RecycleGuard", "NoDoubleRecycle"),
        ("ReopenGuard", "ClosedIsFinal")])


# ------------------------------------------------------ HttpCoroutinePool.tla
P = namedtuple("P", "tpc loc sig queue wst wtask node count closed cpc snap")


def pool_init(c):
    t, w = c["NumTasks"], c["MaxWorkers"] + 1
    return P(("new",) * t, ("none",) * t, (False,) * t, frozenset(), ("off",) * w,
             (0,) * w, (False,) * w, 0, False, "open", frozenset())


def pool_create(x, t):
    w = x.wst.index("off") + 1
    return x._replace(wst=upd(x.wst, w, "start"), wtask=upd(x.wtask, w, t),
                      node=upd(x.node, w, True), count=x.count + 1,
                      loc=upd(x.loc, t, "assigned"), tpc=upd(x.tpc, t, "start"))


def pool_queue(x, t, pc):
    return x._replace(queue=x.queue | {t}, loc=upd(x.loc, t, "queue"), tpc=upd(x.tpc, t, pc))


def pool_unlink(x, w):
    return x._replace(wst=upd(x.wst, w, "off"), node=upd(x.node, w, False),
                      count=x.count - 1 if x.node[w - 1] else x.count)


def pool_take(x, w, t):
    return x._replace(queue=x.queue - {t}, loc=upd(x.loc, t, "hand"),
                      wtask=upd(x.wtask, w, t), wst=upd(x.wst, w, "hand"))


def pool_next(x, c):
    room = len(x.queue) < c["QueueCap"]
    for t in range(1, c["NumTasks"] + 1):
        pc = x.tpc[t - 1]
        if pc == "new" and (t == 1 or x.tpc[t - 2] != "new"):
            name = "Submit(%d)" % t
            if x.closed:
                yield name, x._replace(tpc=upd(x.tpc, t, "rej"))
            elif x.count < c["MaxWorkers"]:
                if not c["CapacityLocked"]:
                    yield name, x._replace(tpc=upd(x.tpc, t, "create"))
                elif "off" in x.wst:
                    yield name, pool_create(x, t)
            elif room:
                yield name, pool_queue(x, t, "ret")
            else:
                yield name, x._replace(tpc=upd(x.tpc, t, "block"))
        elif pc == "create" and "off" in x.wst:
            yield "CreateLate(%d)" % t, pool_create(x, t)
        elif pc == "block":
            yield "BlockTry(%d)" % t, (
                x._replace(tpc=upd(x.tpc, t, "rej")) if x.closed
                else pool_queue(x, t, "ensure") if room
                else x._replace(tpc=upd(x.tpc, t, "add")))
        elif pc == "add":
            if c["EnqueueRechecksClose"] and x.closed:
                yield "BlockAbort(%d)" % t, x._replace(tpc=upd(x.tpc, t, "rej"))
            elif room:
                yield "BlockAdd(%d)" % t, pool_queue(x, t, "ensure")
        elif pc == "ensure":
            y = x._replace(tpc=upd(x.tpc, t, "ret"))
            if not x.closed and x.count == 0 and x.queue and "off" in x.wst:
                w = x.wst.index("off") + 1
                y = y._replace(wst=upd(x.wst, w, "idle"), node=upd(x.node, w, True),
                               count=x.count + 1)
            yield "EnsureWorker(%d)" % t, y
    for w in range(1, c["MaxWorkers"] + 2):
        ws, t = x.wst[w - 1], x.wtask[w - 1]
        if ws == "start":
            yield "StartWorker(%d)" % w, x._replace(
                wst=upd(x.wst, w, "run"), loc=upd(x.loc, t, "running"), tpc=upd(x.tpc, t, "ret"))
        elif ws == "idle":
            yield "LoopHead(%d)" % w, (pool_unlink(x, w) if x.closed
                                       else x._replace(wst=upd(x.wst, w, "wait")))
        elif ws == "wait":
            for k in sorted(x.queue):
                yield "Dequeue(%d)" % w, pool_take(x, w, k)
            if not x.queue:
                yield "IdleTimeout(%d)" % w, x._replace(wst=upd(x.wst, w, "timeout"))
        elif ws == "timeout":
            if not x.closed and c["ExitRecheck"] and x.queue:
                for k in sorted(x.queue):
                    yield "IdleExit(%d)" % w, pool_take(x, w, k)
            else:
                yield "IdleExit(%d)" % w, pool_unlink(x, w)
        elif ws == "hand":
            if c["ClaimChecksClose"] and x.closed:
                yield "RunTask(%d)" % w, x._replace(
                    loc=upd(x.loc, t, "closed"), sig=upd(x.sig, t, True),
                    wst=upd(x.wst, w, "idle"), wtask=upd(x.wtask, w, 0))
            else:
                yield "RunTask(%d)" % w, x._replace(
                    loc=upd(x.loc, t, "running"), wst=upd(x.wst, w, "run"))
        elif ws == "run":
            y = x._replace(loc=upd(x.loc, t, "done"), wtask=upd(x.wtask, w, 0))
            yield "FinishTask(%d)" % w, y._replace(wst=upd(x.wst, w, "idle"))
            if not c["CatchTaskError"]:
                yield "ThrowTask(%d)" % w, y._replace(wst=upd(x.wst, w, "dead"))
        if x.cpc == "signal" and w in x.snap:
            yield "SignalWorker(%d)" % w, x._replace(
                snap=x.snap - {w}, sig=upd(x.sig, t, True) if ws in ("start", "run") else x.sig)
    if x.cpc == "open":
        y = x._replace(closed=True, cpc="signal", count=0,
                       snap=frozenset(w for w, n in enumerate(x.node, 1) if n))
        if c["NodeClearedOnClose"]:
            y = y._replace(node=(False,) * len(x.node))
        if c["CloseDrains"]:
            y = y._replace(
                queue=frozenset(),
                loc=tuple("closed" if k in x.queue else v for k, v in enumerate(x.loc, 1)),
                sig=tuple(v or k in x.queue for k, v in enumerate(x.sig, 1)))
        yield "ClosePool", y
    if x.cpc == "signal" and not x.snap:
        yield "CloseDone", x._replace(cpc="done")


def pool_live(x):
    return sum(w not in ("off", "dead") for w in x.wst)


def pool_no_lost(x, c, succ):
    if not x.queue:
        return True
    return "wait" in x.wst if x.closed else pool_live(x) > 0 or "ensure" in x.tpc


def pool_quiescent(x):
    return x.cpc == "done" and set(x.wst) == {"off"} and set(x.tpc) <= {"ret", "rej"}


POOL = dict(
    name="HttpCoroutinePool", state=P, init=pool_init, next=pool_next, tlc_distinct=7789,
    config=dict(MaxWorkers=2, QueueCap=1, NumTasks=4, EnqueueRechecksClose=True,
                ClaimChecksClose=True, CatchTaskError=True, CapacityLocked=True,
                ExitRecheck=True, CloseDrains=True, NodeClearedOnClose=True),
    invariants=dict(
        TypeOK=lambda x, c, n: len(x.queue) <= c["QueueCap"]
        and set(x.tpc) <= {"new", "create", "start", "block", "add", "ensure", "ret", "rej"}
        and set(x.loc) <= {"none", "assigned", "queue", "hand", "running", "done", "closed"}
        and set(x.wst) <= {"off", "start", "idle", "wait", "hand", "run", "timeout", "dead"},
        WorkerBound=lambda x, c, n: 0 <= x.count <= c["MaxWorkers"] >= pool_live(x),
        NoLostTask=pool_no_lost,
        ShutdownSignalsAll=lambda x, c, n: x.cpc != "done" or all(
            s or v != "running" for s, v in zip(x.sig, x.loc)),
        NoShutdownDeadlock=lambda x, c, n: bool(n) or pool_quiescent(x)),
    actions="Submit CreateLate BlockTry BlockAdd BlockAbort EnsureWorker StartWorker LoopHead "
            "Dequeue IdleTimeout IdleExit RunTask FinishTask ThrowTask SignalWorker ClosePool "
            "CloseDone".split(),
    mode_only={"CreateLate", "ThrowTask"},
    witnesses={
        "all workers busy": lambda x: x.wst.count("run") == 2,
        "submitter blocked on a full queue": lambda x: "add" in x.tpc,
        "submitter still blocked when the pool closes": lambda x: "add" in x.tpc and x.closed,
        "close with one worker running and one parked":
            lambda x: x.cpc == "signal" and "run" in x.wst and "wait" in x.wst,
        "queued task cancelled by close": lambda x: x.cpc == "done" and "closed" in x.loc,
        "worker idles out while the pool is open":
            lambda x: not x.closed and x.count == 0 and "done" in x.loc,
        "all four tasks run to completion": lambda x: set(x.loc) == {"done"},
        "clean shutdown": pool_quiescent},
    controls=[
        ("CapacityLocked", "WorkerBound"), ("ExitRecheck", "NoLostTask"),
        ("CloseDrains", "NoLostTask"), ("NodeClearedOnClose", "WorkerBound")])

# ---------------------------------------------------------------- [FIND] probes
SRC = "src/stdx/net/http/"
WRITE_THEN_DEBIT = (r"frame\.writeTo\(conn\.bufferedWriter\)\s*"
                    r"remoteWindow\.fetchSub\(frame\.payloadLen\)")
ADD_UNLOCKED = r"if \(isClosed\(\)\) \{\s*return false\s*\}\s*queue\.add\(element\)"
RUN_TASK = (r"private func runTask\(task: Task\): Unit \{(?:(?!%s)[\s\S])*?"
            r"private func run\(\)")
FINDS = [
    dict(id="H2-1", model=H2, off=["DebitBeforeWrite"], breaks="NoSpuriousFlowError",
         where="http_client2_0.cj HttpClientEngine2.parseFrame (DataFrame) / onWindowUpdateRead",
         file="http_client2_0.cj", pattern=WRITE_THEN_DEBIT,
         text="DATA is written and flushed before remoteWindow is debited. A WINDOW_UPDATE that "
              "answers it can be read first, so a legal update is judged against a stale window "
              "and the connection is closed with FLOW_CONTROL_ERROR 'Window overflow.'",
         reach="needs a peer that keeps the connection window within one payload of 2^31-1 and a "
               "writer descheduled between flush and fetchSub. Server writeFrame debits first."),
    dict(id="H2-2", model=H2, off=["WriterSkipsBlocked"], breaks="NoCircularWait",
         where="http_client2_0.cj HttpClientEngine2.waitWindow, called by sendRequestFrames",
         file="http_client2_0.cj", pattern=r"waitWindow\(stream, frame\.payloadLen\)",
         text="the only writer coroutine waits for connection window while our own WINDOW_UPDATE, "
              "PING/SETTINGS ACK and other streams' frames stay queued behind it. A peer whose "
              "response waits for that WINDOW_UPDATE never re-opens our window: circular wait.",
         reach="large request body against a peer that streams its response while reading (echo or "
               "proxy). Ends only by RST/GOAWAY/shutdown or the request writeTimeout (default "
               "15 s). Server writeQueuedFrames skips blocked DATA instead."),
    dict(id="H2-3", model=H2, off=["SettingsAtomic"], breaks="SettingsConverged",
         where="http_client2_0.cj HttpClientEngine2.onSettingsRead / setActiveStreamWindow / send",
         file="http_client2_0.cj",
         pattern=r"setActiveStreamWindow\(v\)[\s\S]{0,260}?remoteSettings\.add\(k, v\)",
         text="live streams are adjusted under streamsLock, but remoteSettings is updated after the "
              "lock is released. A stream created in between starts from the old initial window and "
              "misses the delta for good: it over-sends (peer FLOW_CONTROL_ERROR) or under-sends.",
         reach="needs a mid-connection SETTINGS_INITIAL_WINDOW_SIZE change racing a new request."),
    dict(id="POOL-1", model=POOL, off=["EnqueueRechecksClose"], breaks="NoLostTask",
         where="collection_extend.cj ClosableBlockingQueue.enqueue, called by "
               "coroutine_pool.cj CoroutinePool.taskEnqueue",
         file="collection_extend.cj", pattern=ADD_UNLOCKED,
         text="queue.add runs outside stateMtx. close() drains the queue, which frees the slot the "
              "submitter is blocked on: the task enters the closed queue, submit reports success, "
              "and the task is neither run nor closed (FutureTask.get() spins forever).",
         reach="needs the blocking enqueue: RejectPolicy.Block, or a full queue while workerIsFree() "
               "holds. Server uses the default Reject policy, so it only has the second path."),
    dict(id="POOL-1b", model=POOL, off=["EnqueueRechecksClose"], breaks="NoShutdownDeadlock",
         config=dict(MaxWorkers=1),
         where="same defect with two blocked submitters",
         file="collection_extend.cj", pattern=ADD_UNLOCKED,
         text="the first late add refills the closed queue and the second submitter stays blocked in "
              "queue.add forever, because nobody dequeues after shutdown.",
         reach="as POOL-1, with QueueCap + 1 submitters blocked at close."),
    dict(id="POOL-2", model=POOL, off=["ClaimChecksClose"], breaks="ShutdownSignalsAll",
         where="coroutine_pool.cj Worker.run / runTask against CoroutinePool.close, closeGracefully",
         file="coroutine_pool.cj", pattern=RUN_TASK % r"isClosed",
         text="between dequeue and runTask a task is in neither taskQueue nor runningTask. close() in "
              "that window sees nothing to cancel and returns; the task then runs without ever "
              "getting close()/closeGracefully().",
         reach="latent for Server: its task re-checks Server.quit first and closes the connection."),
    dict(id="POOL-3", model=POOL, off=["CatchTaskError"], breaks="NoLostTask",
         where="coroutine_pool.cj Worker.start / runTask / run",
         file="coroutine_pool.cj", pattern=RUN_TASK % r"catch",
         text="task.run() has finally but no catch. A throwing task ends the coroutine without "
              "unlinking the worker, so workerCount keeps the slot; after `capacity` such tasks no "
              "worker is left and queued tasks are never run.",
         reach="latent for Server: its task catches Exception, so only an Error gets this far."),
]


# ---------------------------------------------------------------------- engine
class Failure(Exception):
    pass


def need(cond, msg):
    if not cond:
        raise Failure(msg)


def config_of(model, off=(), extra=None):
    c = dict(model["config"], **(extra or {}))
    c.update({flag: False for flag in off})
    return c


def bfs(model, c, invariants, stop=True):
    """Return (states, transitions, fired, violated, first, parent)."""
    checks = [(n, model["invariants"][n]) for n in invariants]
    init = model["init"](c)
    parent, todo = {init: None}, deque([init])
    fired, violated, edges, first = set(), set(), 0, None
    while todo:
        x = todo.popleft()
        succ = list(model["next"](x, c))
        for name, fn in checks:
            if not fn(x, c, succ):
                violated.add(name)
                first = first or (name, x)
        if first and stop:
            break
        edges += len(succ)
        for act, y in succ:
            fired.add(act.split("(")[0])
            if y not in parent:
                parent[y] = (x, act)
                todo.append(y)
    return parent.keys(), edges, fired, violated, first, parent


def trace(parent, x):
    acts = []
    while parent[x]:
        x, act = parent[x]
        acts.append(act)
    return acts[::-1]


def show(x):
    def fmt(v):
        if isinstance(v, frozenset):
            return "{" + ",".join(map(str, sorted(v))) + "}"
        if isinstance(v, tuple):
            return "<" + ",".join(map(str, v)) + ">"
        return str(v)
    return " ".join("%s=%s" % (k, fmt(v)) for k, v in zip(x._fields, x))


def check_fixed(model):
    t0 = time.time()
    states, edges, fired, violated, first, parent = bfs(
        model, config_of(model), model["invariants"])
    if first:
        raise Failure("%s: fixed protocol violates %s: %s" % (
            model["name"], first[0], " > ".join(trace(parent, first[1]))))
    need(len(states) == model["tlc_distinct"], "%s: %d distinct states, TLC reports %d" % (
        model["name"], len(states), model["tlc_distinct"]))
    want = set(model["actions"]) - model["mode_only"]
    need(fired == want, "%s: action coverage differs: %s" % (model["name"], fired ^ want))
    for text, pred in model["witnesses"].items():
        need(any(map(pred, states)), "%s: witness unreachable: %s" % (model["name"], text))
    print("[PASS] %s fixed: %d states (= TLC), %d transitions, %d invariants, %d actions, "
          "%d witnesses, %.1fs" % (model["name"], len(states), edges, len(model["invariants"]),
                                   len(fired), len(model["witnesses"]), time.time() - t0))


def check_controls(model):
    """Each broken guard must violate the invariant it protects."""
    for flag, expected in model["controls"]:
        c = config_of(model, [flag])
        _, _, _, _, first, parent = bfs(model, c, model["invariants"])
        note = ""
        if first and first[0] != expected:
            note = " (%s trips earlier)" % first[0]
            _, _, _, _, first, parent = bfs(model, c, [expected])
        need(first, "%s: control %s=FALSE does not violate %s" % (
            model["name"], flag, expected))
        print("[PASS] control %s=FALSE -> %s in %d steps%s" % (
            flag, expected, len(trace(parent, first[1])), note))


def check_head(model):
    """All HEAD deviations together break only what the finds account for."""
    finds = [f for f in FINDS if f["model"] is model]
    off = sorted({flag for f in finds for flag in f["off"]})
    states, _, _, violated, _, _ = bfs(
        model, config_of(model, off), model["invariants"], stop=False)
    known = {f["breaks"] for f in finds}
    need(violated <= known, "%s at HEAD also violates %s" % (model["name"], violated - known))
    print("[INFO] %s at HEAD: %d states; violated: %s; all other invariants hold" % (
        model["name"], len(states), ", ".join(sorted(violated)) or "none"))


def probe_finds(stdx):
    """Report the defects of the current sources; never fatal."""
    for f in FINDS:
        c = config_of(f["model"], f["off"], f.get("config"))
        _, _, _, _, first, parent = bfs(f["model"], c, [f["breaks"]])
        if not first:
            print("[NOTE] %s no longer reproduces in the model" % f["id"])
            continue
        path = stdx / SRC / f["file"] if stdx else None
        if path is None or not path.is_file():
            src = "source not checked"
        elif re.search(f["pattern"], path.read_text(encoding="utf-8")):
            src = "source still has this code"
        else:
            src = "SOURCE CHANGED, re-check this probe"
        acts = trace(parent, first[1])
        print("[FIND] %s %s\n       %s\n       reach: %s\n       %s=FALSE%s violates %s (%s)\n"
              "       trace (%d): %s\n       state: %s" % (
                  f["id"], f["where"], f["text"], f["reach"], ", ".join(f["off"]),
                  "".join(", %s=%s" % kv for kv in f.get("config", {}).items()),
                  f["breaks"], src, len(acts), " > ".join(acts), show(first[1])))


def check_identifiers(model):
    name = model["name"]
    tla = (HERE / (name + ".tla")).read_text(encoding="utf-8")
    cfg = (HERE / (name + ".cfg")).read_text(encoding="utf-8")
    need(re.search(r"-+ MODULE %s -+" % name, tla), name + ": MODULE name differs")
    body = re.sub(r"\\\*[^\n]*", "", re.sub(r"\(\*.*?\*\)", "", tla, flags=re.S))

    def names(pattern):
        return re.findall(r"\w+", re.search(pattern, body, re.S).group(1))
    constants = names(r"\bCONSTANTS\b(.*?)\bVARIABLES\b")
    variables = names(r"\bVARIABLES\b(.*?)\n\s*\n")
    values = {k: {"TRUE": True, "FALSE": False}.get(v) if v in ("TRUE", "FALSE") else int(v)
              for k, v in re.findall(r"^\s+(\w+) = (\w+)\s*$", cfg, re.M)}
    need(values == model["config"], name + ": cfg constants differ from Python")
    need(set(constants) == set(values), name + ": CONSTANTS differ from the cfg")
    need(tuple(variables) == model["state"]._fields, name + ": VARIABLES differ from Python")
    invs = re.findall(r"^INVARIANT (\w+)", cfg, re.M)
    need(invs == list(model["invariants"]), name + ": cfg invariants differ from Python")
    defined = set(re.findall(r"^(\w+)(?:\([\w, ]*\))? ==", body, re.M))
    missing = (set(invs) | set(model["actions"]) | {"Init", "Next"}) - defined
    need(not missing, "%s: undefined in TLA+: %s" % (name, missing))
    nxt = re.search(r"^Next ==(.*?)^Spec ==", body, re.S | re.M).group(1)
    used = set(re.findall(r"\b[A-Z]\w+", nxt)) - {"Streams", "Tasks", "Workers"}
    need(used == set(model["actions"]), "%s: Next differs: %s" % (
        name, used ^ set(model["actions"])))
    print("[PASS] %s identifiers: %d constants, %d variables, %d actions, %d invariants" % (
        name, len(constants), len(variables), len(used), len(invs)))


def check_anchors(stdx):
    data = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    need(data["suite"] == "tla/http2_stdx", "anchors.json: wrong suite")
    need({a["model"] for a in data["anchors"]} == {H2["name"], POOL["name"]},
         "anchors.json: model names differ")
    if stdx is None:
        print("[SKIP] source anchors: --stdx directory not found")
        return
    total = 0
    for a in data["anchors"]:
        path = stdx / a["file"]
        need(path.is_file(), "anchor file missing: %s" % path)
        text = path.read_text(encoding="utf-8")
        for symbol in a["symbols"]:
            need(re.search(r"\b%s\b" % re.escape(symbol), text),
                 "anchor missing: %s in %s" % (symbol, a["file"]))
            total += 1
    print("[PASS] %d source anchors found in %s" % (total, stdx))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--stdx", type=Path, default=Path("/tmp/wt_stdx_enc_log"),
                    help="cangjie-stdx checkout")
    args = ap.parse_args()
    stdx = args.stdx if args.stdx.is_dir() else None
    try:
        check_anchors(stdx)
        for model in (H2, POOL):
            check_identifiers(model)
            check_fixed(model)
            check_controls(model)
            check_head(model)
        probe_finds(stdx)
    except Failure as e:
        print("[FAIL] %s" % e)
        return 1
    print("[PASS] http2_stdx: %d models, %d negative controls, %d find probes" % (
        2, len(H2["controls"]) + len(POOL["controls"]), len(FINDS)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
