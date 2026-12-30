#!/usr/bin/env python3
"""Exhaustive BFS for the io_uring ring and Windows IOCP close protocols.

Mirrors IoUringSubmission.tla and WindowsIocpClose.tla action by action.
State variables, constants, actions and invariants carry the TLA+ names;
check_spec() enforces that, and TLC_STATES pins the distinct-state counts that
real TLC reports for the shipped .cfg files.  Standard library only.

  FIXED    the shipped constants: all invariants hold, all witnesses are hit,
           and (Python only) every state can still reach completion.
  CONTROL  one guard removed: the named invariant must be violated.
  [FIND]   what e319d3de really does (U1), or does if an unconfirmed OS
           behaviour holds (W1).  Printed with its shortest trace, non-fatal.

Findings come from reading the source and from the models.  Neither was
reproduced against a running program.
"""
import argparse
import json
import os
import re
import sys
import time
from collections import deque, namedtuple

HERE = os.path.dirname(os.path.abspath(__file__))
MAX_STATES = 3000000


def put(t, i, v):
    return t[:i] + (v,) + t[i + 1:]


# --------------------------------------------------------------------------
# 1. IoUringSubmission
# --------------------------------------------------------------------------
Ring = namedtuple("Ring", (
    "sqHead sqTail sqArr clobbered cqHead cqPos cqEnd cqTail cqArr overflow "
    "cqBad draining kern wrongGen op opGen refs reason due badFrame streamOn "
    "armed cancel data budget reader send sendTail gen closing fdRefs closer "
    "epoch seen rescan blocked"))
NIL = -1


class IoUringSubmission:
    NAME = "IoUringSubmission"
    TLC_STATES = 122734
    STATE = Ring
    FIXED = dict(SqCap=2, CqCap=2, FullCheck=True, RetractSend=True,
                 HeadAfterRead=True, CancelHoldsRef=True, CloseDrains=True,
                 EpochAfterBit=True, RetryCancel=True, OwnerMayBlock=False)
    CONTROLS = [
        ("ringEnqueue without the full check", dict(FullCheck=False),
         "NoSqOverwrite"),
        ("cqHead published before the CQEs are read",
         dict(HeadAfterRead=False), "NoCqOverwrite"),
        ("close does not wait for schdfdDrained", dict(CloseDrains=False),
         "NoWrongGeneration"),
        ("flushWithSend does not retract", dict(RetractSend=False),
         "SlotOutlivesKernel"),
        ("cancel holds no OP_REFS reference", dict(CancelHoldsRef=False),
         "SlotOutlivesKernel"),
        ("close epoch bumped before the CLOSING bit",
         dict(EpochAfterBit=False), "NoLostWakeup"),
        ("cancel dropped when the SQ is full", dict(RetryCancel=False),
         "NoLostWakeup"),
    ]
    FINDINGS = [("U1", dict(OwnerMayBlock=True), "NoLostWakeup", """\
io_uring completions are stranded while the issuing thread blocks natively.
    files : rt_net/src/iouring_worker.cj  socketCompletion, pumpWorkerRing,
            checkCancellations; rt_sched/standalone.cj workerIO
    cause : SQ, CQ and cancels belong to one OS thread (SINGLE_ISSUER) and
            pumpWorkerRing only runs from that thread's scheduler loop.  In
            POLL mode it returns early on 15 of 16 dispatches, so the SQE may
            not even be submitted.  A task then dispatched on that thread that
            blocks in native code stops completion, timeout and close-cancel
            for every operation the thread issued; netSockClose waits too.
    effect: unbounded delay; deadlock if the native call waits, directly or
            not, for one of those tasks.  Only with the ring forced on.
            The model takes the block to outlast the parked operation."""),
    ]
    WITNESSES = {"sq_full_fallback", "sq_wrapped", "cq_overflow",
                 "send_retracted", "send_completed", "cancel_hit",
                 "cancel_enoent", "cancel_retry", "stream_rearm",
                 "close_woke_op", "op_on_new_generation", "completed"}

    @staticmethod
    def init(k):
        base = Ring(0, 0, (NIL,) * k["SqCap"], False, 0, 0, 0, 0,
                    (NIL,) * k["CqCap"], (), False, False, frozenset(), False,
                    ("idle", "idle"), (0, 0), (0, 0), (False, False), False,
                    False, False, False, False, False, 1, "done", "idle", 0,
                    1, False, 1, "open", 0, 0, False, False)
        yield base
        yield base._replace(op=("idle", "done"), reader="idle")

    @staticmethod
    def count(s, k):
        return (s.sqTail - s.sqHead) % (2 * k["SqCap"])

    @classmethod
    def pending(cls, s, k):
        return {s.sqArr[(s.sqHead + i) % k["SqCap"]]
                for i in range(cls.count(s, k))}

    @staticmethod
    def in_cq(s, k):
        n = (s.cqTail - s.cqPos) % (2 * k["CqCap"])
        return ({s.cqArr[(s.cqPos + i) % k["CqCap"]] for i in range(n)}
                | set(s.overflow))

    @classmethod
    def free(cls, s, k):
        return k["SqCap"] - cls.count(s, k) if k["FullCheck"] else k["SqCap"] + 1

    @classmethod
    def enqueue(cls, s, k, w):
        arr = s.sqArr
        for j, t in enumerate(w):
            arr = put(arr, (s.sqTail + j) % k["SqCap"], t)
        return s._replace(
            sqArr=arr, sqTail=(s.sqTail + len(w)) % (2 * k["SqCap"]),
            clobbered=s.clobbered or cls.count(s, k) + len(w) > k["SqCap"])

    @staticmethod
    def post(s, k, *tags):
        cap, mod = k["CqCap"], 2 * k["CqCap"]
        for t in tags:
            if (s.cqTail - s.cqHead) % mod >= cap or s.overflow:
                s = s._replace(overflow=s.overflow + (t,))
            else:
                s = s._replace(
                    cqArr=put(s.cqArr, s.cqTail % cap, t),
                    cqTail=(s.cqTail + 1) % mod,
                    cqBad=s.cqBad or (s.cqTail - s.cqPos) % mod >= cap)
        return s

    @classmethod
    def step(cls, s, k):
        cap, sqm = k["SqCap"], 2 * k["SqCap"]
        ccap, cqm = k["CqCap"], 2 * k["CqCap"]
        run = not s.blocked
        free = cls.free(s, k)
        owner = run and not s.draining and s.send in ("idle", "done")
        for o in (1, 2):
            st = s.op[o - 1]
            if st == "idle" and s.closer != "closed" and (o != 1 or s.gen == 1):
                if s.closing:
                    yield "PinOp", None, s._replace(op=put(s.op, o - 1, "done"))
                else:
                    yield ("PinOp",
                           "op_on_new_generation" if s.gen == 2 else None,
                           s._replace(op=put(s.op, o - 1, "pinned"),
                                      opGen=put(s.opGen, o - 1, s.gen),
                                      fdRefs=s.fdRefs + 1))
            if owner and st == "pinned":
                if s.closing or free == 0:
                    yield ("SubmitOp",
                           None if s.closing else "sq_full_fallback",
                           s._replace(op=put(s.op, o - 1, "done"),
                                      fdRefs=s.fdRefs - 1))
                else:
                    t = cls.enqueue(s, k, (o,))
                    yield ("SubmitOp", "sq_wrapped" if t.sqTail == 0 else None,
                           t._replace(op=put(s.op, o - 1, "parked"),
                                      refs=put(s.refs, o - 1, 1)))
            if st == "woken":
                yield ("ResumeOp",
                       "close_woke_op" if s.closing and s.reason[o - 1] else None,
                       s._replace(op=put(s.op, o - 1, "done"),
                                  fdRefs=s.fdRefs - 1))
            if o in s.kern:
                t = cls.post(s, k, o)
                yield ("CompleteOp", "cq_overflow" if t.overflow else None,
                       t._replace(kern=s.kern - {o}))
        if s.op[0] == "parked" and not s.due:
            yield "Expire", None, s._replace(due=True)
        if owner and s.reader == "idle" and s.gen == 1 and s.closer != "closed":
            if s.closing or free == 0:
                yield "StartStream", None, s._replace(reader="done")
            else:
                yield "StartStream", None, cls.enqueue(s, k, (3,))._replace(
                    streamOn=True, armed=True, reader="wait", fdRefs=s.fdRefs + 2)
        if s.reader == "woken":
            yield "ResumeReader", None, s._replace(
                reader="done", data=False, fdRefs=s.fdRefs - 1,
                rescan=s.rescan or (s.streamOn and not s.armed))
        n = cls.count(s, k)
        if owner and s.send == "idle" and n > 0 and free > 0:
            yield "SendBegin", None, cls.enqueue(s, k, (0,))._replace(
                sendTail=s.sqTail, send="queued")
        if run and not s.draining and s.send == "queued":
            if s.sqHead == (s.sendTail + 1) % sqm:
                yield "SendCheck", None, s._replace(send="wait")
            elif k["RetractSend"]:
                yield "SendCheck", "send_retracted", s._replace(
                    send="done", sendTail=0, sqTail=s.sendTail,
                    sqArr=put(s.sqArr, s.sendTail % cap, NIL))
            else:
                yield "SendCheck", None, s._replace(send="done", sendTail=0)
        if run and not s.draining and s.send == "got":
            yield "SendReturn", "send_completed", s._replace(send="done",
                                                             sendTail=0)
        if run and not s.draining and s.send != "got" and n > 0:
            t = s.sqArr[s.sqHead % cap]
            u = s._replace(sqHead=(s.sqHead + 1) % sqm,
                           sqArr=put(s.sqArr, s.sqHead % cap, NIL))
            if t in (1, 2, 3):
                bound = 1 if t == 3 else s.opGen[t - 1]
                yield "Enter", None, u._replace(
                    kern=s.kern | {t},
                    wrongGen=s.wrongGen or bound != s.gen or s.closer == "closed")
            elif t == 0:
                yield "Enter", None, cls.post(u, k, 0)
            elif t > 10 and t - 10 in s.kern:
                u = u._replace(kern=s.kern - {t - 10})
                yield "Enter", "cancel_hit", cls.post(u, k, t - 10, t)
                yield "Enter", "cancel_hit", cls.post(u, k, t, t - 10)
            elif t > 10:
                yield "Enter", "cancel_enoent", cls.post(u, k, t)
            else:
                yield "Enter", None, u
        if (run and not s.draining and s.overflow
                and (s.cqTail - s.cqHead) % cqm < ccap):
            yield "FlushOverflow", None, cls.post(
                s._replace(overflow=()), k, s.overflow[0])._replace(
                    overflow=s.overflow[1:])
        if 3 in s.kern and s.budget > 0:
            for t in (3, 4, 5):
                yield "StreamShot", None, cls.post(s, k, t)._replace(
                    budget=s.budget - 1,
                    kern=s.kern if t == 4 else s.kern - {3})
        if (run and not s.draining and s.send in ("idle", "wait", "done")
                and s.cqTail != s.cqHead):
            yield "DrainBegin", None, s._replace(
                draining=True, cqEnd=s.cqTail,
                cqHead=s.cqHead if k["HeadAfterRead"] else s.cqTail)
        if run and s.draining and s.cqPos != s.cqEnd:
            yield cls.drain_one(s, k, free)
        if run and s.draining and s.cqPos == s.cqEnd:
            yield "DrainEnd", None, s._replace(draining=False, cqHead=s.cqEnd,
                                               cqEnd=0)
        want = cls.wanted(s)
        if owner and (s.epoch != s.seen or s.rescan or (11 in want and s.due)):
            m = min(len(want), free)
            got = want[:m]
            detach = (s.streamOn and not s.armed and not s.cancel
                      and (s.closing or not s.data))
            yield "Scan", "cancel_retry" if m < len(want) else None, \
                cls.enqueue(s, k, got)._replace(
                    rescan=k["RetryCancel"] and m < len(want), seen=s.epoch,
                    reason=tuple(s.reason[i] or 11 + i in got for i in (0, 1)),
                    refs=tuple(2 if 11 + i in got and k["CancelHoldsRef"]
                               else s.refs[i] for i in (0, 1)),
                    cancel=s.cancel or 13 in got,
                    streamOn=s.streamOn and not detach,
                    data=s.data and not s.closing,
                    reader="woken" if detach and s.reader == "wait" else s.reader,
                    fdRefs=s.fdRefs - 1 if detach else s.fdRefs)
        c = s.closer
        if c == "open" and k["EpochAfterBit"]:
            yield "CloseMark", None, s._replace(closer="marked", closing=True)
        if c == "bumped":
            yield "CloseMark", None, s._replace(closer="signalled", closing=True)
        if c == "marked" or (c == "open" and not k["EpochAfterBit"]):
            yield "CloseSignal", None, s._replace(
                closer="signalled" if c == "marked" else "bumped",
                epoch=1 if s.fdRefs > 1 else s.epoch)
        if c == "signalled" and (s.fdRefs == 1 or not k["CloseDrains"]):
            yield "CloseFd", None, s._replace(closer="closed")
        if c == "closed":
            yield "Reopen", None, s._replace(closer="recycled", gen=2,
                                             closing=False, fdRefs=1)
        if k["OwnerMayBlock"] and owner and "parked" in s.op:
            yield "OwnerBlock", None, s._replace(blocked=True)

    @staticmethod
    def wanted(s):
        w = (13,) if s.streamOn and s.armed and not s.cancel and s.closing else ()
        for o in (1, 2):
            if (s.op[o - 1] == "parked" and not s.reason[o - 1]
                    and (s.closing or (o == 1 and s.due))):
                w += (10 + o,)
        return w

    @classmethod
    def drain_one(cls, s, k, free):
        cap = k["CqCap"]
        t = s.cqArr[s.cqPos % cap]
        u = s._replace(cqPos=(s.cqPos + 1) % (2 * cap),
                       cqArr=put(s.cqArr, s.cqPos % cap, NIL))
        woken = "woken" if s.reader == "wait" else s.reader
        wit = None
        if t == 0:
            u = u._replace(send="got")
        elif t in (1, 2, 11, 12):
            i = t % 10 - 1
            u = u._replace(
                badFrame=s.badFrame or s.op[i] not in ("parked", "woken"),
                refs=put(s.refs, i, max(s.refs[i] - 1, 0)))
            if s.refs[i] == 1 and s.op[i] == "parked":
                u = u._replace(op=put(s.op, i, "woken"))
        elif t == 13:
            u = u._replace(cancel=False, rescan=True)
        elif t == 3:
            u = u._replace(armed=False, rescan=True)
        elif t == 4:
            u = u._replace(data=True, reader=woken)
        elif t == 5:
            u = u._replace(data=True, reader=woken)
            if not s.cancel and free > 0:
                u, wit = cls.enqueue(u, k, (3,)), "stream_rearm"
            else:
                u = u._replace(armed=False, rescan=True)
        return "DrainOne", wit, u

    @classmethod
    def generation_ok(cls, s, k):
        live = cls.pending(s, k) | s.kern | cls.in_cq(s, k)
        here = s.closer != "closed"
        return (not s.wrongGen
                and all(o not in live or (s.opGen[o - 1] == s.gen and here)
                        for o in (1, 2))
                and (not live & {3, 4, 5} or (s.gen == 1 and here)))

    @classmethod
    def slots_ok(cls, s, k):
        sq, cq = cls.pending(s, k), cls.in_cq(s, k)
        return (not s.badFrame
                and all(s.op[o - 1] in ("parked", "woken")
                        or not ({o, 10 + o} & (sq | cq) or o in s.kern)
                        for o in (1, 2))
                and (s.streamOn or not (sq & {3, 13} or 3 in s.kern or 13 in cq))
                and (0 not in sq or s.send == "queued")
                and (0 not in cq or s.send in ("queued", "wait")))

    @classmethod
    def wakeups_ok(cls, s, k):
        sq, cq = cls.pending(s, k), cls.in_cq(s, k)
        signalled = s.closing and s.closer == "signalled"
        scan = s.epoch != s.seen or s.rescan
        for o in (1, 2):
            if s.op[o - 1] == "parked":
                if (s.blocked or not ({o, 10 + o} & (sq | cq) or o in s.kern)
                        or (signalled and not s.reason[o - 1] and not scan)):
                    return False
        if s.reader == "wait" and not s.streamOn:
            return False
        if s.streamOn:
            if s.armed and not (3 in sq or 3 in s.kern or cq & {3, 5}):
                return False
            if s.cancel and not (13 in sq or 13 in cq):
                return False
            if not s.cancel and signalled and not scan:
                return False
            if (not s.armed and not s.cancel and s.reader == "wait"
                    and not s.rescan):
                return False
        return s.send != "wait" or 0 in cq

    @staticmethod
    def completed(s):
        # An idle task never started and holds nothing.
        return (set(s.op) | {s.reader} <= {"idle", "done"}
                and s.send in ("idle", "done") and not s.streamOn
                and s.closer == "recycled" and not s.draining)


IoUringSubmission.SAFETY = {
    "NoSqOverwrite": lambda s, k: not s.clobbered,
    "NoCqOverwrite": lambda s, k: not s.cqBad,
    "NoWrongGeneration": IoUringSubmission.generation_ok,
    "SlotOutlivesKernel": IoUringSubmission.slots_ok,
    "NoLostWakeup": IoUringSubmission.wakeups_ok,
}


# --------------------------------------------------------------------------
# 2. WindowsIocpClose   (direction 0 = "R", 1 = "W")
# --------------------------------------------------------------------------
Iocp = namedtuple("Iocp", (
    "task num slot flag mask cancelled timer kov kcan port poll stage cookie "
    "pinned active gen closing refs closer nclose skip early"))
NONE = (-1, 0, 0)
IN_AWAIT = ("submitted", "await", "reserved", "checked", "parked")


class WindowsIocpClose:
    NAME = "WindowsIocpClose"
    TLC_STATES = 196986
    STATE = Iocp
    FIXED = dict(ClaimCAS=True, CloseDrains=True, DelWaitsPin=True,
                 AwaitAfterCancel=True, ReserveBeforeCheck=True,
                 DeliverCancelled=True, WarnQueuesPacket=False)
    CONTROLS = [
        ("close does not wait for schdfdDrained", dict(CloseDrains=False),
         "OverlappedOwned"),
        ("await returns right after CancelIoEx", dict(AwaitAfterCancel=False),
         "NoEarlyReturn"),
        ("SchdpollDel ignores the cookie pin", dict(DelWaitsPin=False),
         "DispatchPinsSlot"),
        ("LIVE -> BUSY claimed without CAS", dict(ClaimCAS=False),
         "ClosesocketOnce"),
        ("cancel flags read before PD_WAIT is reserved",
         dict(ReserveBeforeCheck=False), "NoLostWakeup"),
        ("aborted packets are not delivered", dict(DeliverCancelled=False),
         "NoLostWakeup"),
    ]
    FINDINGS = [("W1", dict(WarnQueuesPacket=True), "NoEarlyReturn", """\
CONDITIONAL: a stale packet can end a later overlapped operation early.
    files : rt_net/src/schdfd.cj winComplete, rt_net/src/net_pal.cj
            winTransfer; rt_sched/netpoll_windows.cj schedWinAwait, pollOwned
    needs : a datagram receive whose buffer is too small fails synchronously
            with WSAEMSGSIZE and still queues its completion packet.  NT's
            STATUS_BUFFER_OVERFLOW is a warning, not an error, so this is
            plausible, but it is NOT confirmed here: test it on Windows first.
    cause : winComplete returns every error but WSA_IO_PENDING without
            awaiting a packet.  pollOwned matches a packet by OVERLAPPED
            address and generation only, both the same for the next operation,
            and schedWinAwait trusts PD_READY without checking completion.
    effect: the next receive returns while the kernel still owns its
            OVERLAPPED and buffer (use after return)."""),
    ]
    WITNESSES = {"skipped_packet", "packet_on_success", "cancel_pending",
                 "cancel_not_found", "ready_before_park", "park_aborted",
                 "timeout_woke", "close_woke", "second_close_lost",
                 "second_read", "completed"}

    @staticmethod
    def init(k):
        off = (False, False)
        for skip in (True, False):
            for task, num in ((("idle", "idle"), (1, 0)),
                              (("idle", "done"), (0, 0))):
                yield Iocp(task, num, ("NOWAIT",) * 2, off, off, off,
                           ("off",) * 2, off, off, frozenset(), NONE, "none",
                           1, False, "LIVE", 1, False, 1, ("open",) * 2, 0,
                           skip, False)

    @staticmethod
    def unblock(s, d, io):
        old = s.slot[d]
        return s._replace(
            slot=put(s.slot, d, "READY" if io or old == "READY" else "NOWAIT"),
            task=put(s.task, d, "await") if old == "TASK" else s.task)

    @staticmethod
    def cancel(s, d):
        if s.cancelled[d] or not (s.flag[d] or s.mask[d]):
            return s, None
        return (s._replace(cancelled=put(s.cancelled, d, True),
                           kcan=put(s.kcan, d, s.kov[d])),
                "cancel_pending" if s.kov[d] else "cancel_not_found")

    @classmethod
    def step(cls, s, k):
        for d in (0, 1):
            yield from cls.task_step(s, k, d)
        if s.stage == "none":
            for p in s.port:
                yield "PollTake", None, s._replace(poll=p, port=s.port - {p},
                                                   stage="taken")
        if s.stage == "taken":
            if s.cookie == s.poll[2] and not s.pinned:
                yield "PollPin", None, s._replace(pinned=True, stage="pinned")
            else:
                yield "PollPin", None, s._replace(poll=NONE, stage="none")
        if s.stage == "pinned":
            d = s.poll[0]
            t = s
            if k["DeliverCancelled"] or not s.cancelled[d]:
                t = cls.unblock(s, d, True)
            yield ("PollPost",
                   "ready_before_park" if s.slot[d] in ("NOWAIT", "WAIT") else None,
                   t._replace(stage="posted"))
        if s.stage == "posted":
            yield "PollRelease", None, s._replace(stage="none", poll=NONE,
                                                  pinned=False)
        for c in (0, 1):
            yield from cls.close_step(s, k, c)
        if (s.gen == 1 and "done" in s.closer
                and all(c in ("done", "lost") for c in s.closer)):
            off = (False, False)
            yield "Reopen", None, s._replace(
                gen=2, cookie=2, active="LIVE", closing=False, refs=1,
                slot=("NOWAIT",) * 2, flag=off, mask=off)

    @classmethod
    def task_step(cls, s, k, d):
        st = s.task[d]

        def to(state, t=s):
            return t._replace(task=put(t.task, d, state))

        if st == "idle" and s.gen == 1:
            if s.closing or s.active != "LIVE":
                yield "Begin", None, to("done")
            else:
                yield ("Begin", "second_read" if s.num[d] == 1 else None,
                       to("begun")._replace(num=put(s.num, d, s.num[d] + 1),
                                            refs=s.refs + 1))
        elif st == "begun":
            packet = s.port | {(d, s.num[d], s.gen)}
            yield "Submit(pending)", None, to("submitted")._replace(
                kov=put(s.kov, d, True))
            if s.skip:
                yield "Submit(success)", "skipped_packet", to("returned")
            else:
                yield ("Submit(success)", "packet_on_success",
                       to("submitted")._replace(port=packet))
            yield "Submit(error)", None, to("returned")
            yield "Submit(warning)", None, to("returned")._replace(
                port=packet if k["WarnQueuesPacket"] else s.port)
        elif st == "submitted":
            yield "Arm", None, to("await")._replace(
                mask=put(s.mask, d, False),
                timer=put(s.timer, d, "armed" if d == 0 else "off"),
                flag=put(s.flag, d, s.flag[d] or s.closing))
        elif st == "await":
            if s.slot[d] == "READY":
                yield "Reserve", None, to("returned")._replace(
                    slot=put(s.slot, d, "NOWAIT"), early=s.early or s.kov[d])
            elif k["ReserveBeforeCheck"]:
                yield "Reserve", None, to("reserved")._replace(
                    slot=put(s.slot, d, "WAIT"))
            else:
                t, wit = cls.cancel(s, d)
                yield "Reserve", wit, to("reserved", t)
        elif st == "reserved":
            if k["ReserveBeforeCheck"]:
                t, wit = cls.cancel(s, d)
                if not k["AwaitAfterCancel"] and t.cancelled[d]:
                    yield "Check", wit, to("returned", t)._replace(
                        slot=put(s.slot, d, "NOWAIT"), early=s.early or s.kov[d])
                else:
                    yield "Check", wit, to("checked", t)
            elif s.slot[d] == "NOWAIT":
                yield "Check", None, to("checked")._replace(
                    slot=put(s.slot, d, "WAIT"))
            else:
                yield "Check", None, to("await")
        elif st == "checked":
            if s.slot[d] == "WAIT":
                yield "Park", None, to("parked")._replace(
                    slot=put(s.slot, d, "TASK"))
            else:
                yield "Park", "park_aborted", to("await")
        elif st == "returned" and s.timer[d] != "fired":
            more = s.num[d] < (2 if d == 0 else 1)
            yield "Finish", None, to("idle" if more else "done")._replace(
                timer=put(s.timer, d, "off"),
                cancelled=put(s.cancelled, d, False), refs=s.refs - 1)
        if s.timer[d] == "armed":
            yield "TimerFire", None, s._replace(
                timer=put(s.timer, d, "fired"), mask=put(s.mask, d, True))
        if s.timer[d] == "fired":
            yield ("TimerWake", "timeout_woke" if st == "parked" else None,
                   cls.unblock(s, d, False)._replace(
                       timer=put(s.timer, d, "off")))
        if s.kov[d]:
            yield "Complete", None, s._replace(
                kov=put(s.kov, d, False), kcan=put(s.kcan, d, False),
                port=s.port | {(d, s.num[d], s.gen)})

    @classmethod
    def close_step(cls, s, k, c):
        st = s.closer[c]

        def to(state, t=s):
            return t._replace(closer=put(t.closer, c, state))

        if st == "open" and (c == 0 or s.closer[0] != "open"):
            if s.active == "LIVE" or (not k["ClaimCAS"] and s.active == "BUSY"):
                yield "Claim", None, to("claimed")._replace(active="BUSY")
            else:
                yield "Claim", "second_close_lost", to("lost")
        elif st == "claimed":
            yield "Mark", None, to("drain" if s.closing else "flagR")._replace(
                closing=True)
        elif st in ("flagR", "flagW"):
            d = 0 if st == "flagR" else 1
            yield "SetFlag", None, to(("wakeR", "wakeW")[d])._replace(
                flag=put(s.flag, d, True))
        elif st in ("wakeR", "wakeW"):
            d = 0 if st == "wakeR" else 1
            yield ("Wake", "close_woke" if s.task[d] == "parked" else None,
                   to(("flagW", "drain")[d], cls.unblock(s, d, False)))
        elif st == "drain" and (s.refs == 1 or not k["CloseDrains"]):
            yield "Drained", None, to("del")
        elif st == "del" and (not s.pinned or not k["DelWaitsPin"]):
            yield "Del", None, to("free")._replace(cookie=0)
        elif st == "free":
            yield "Free", None, to("sock")._replace(active="FREE")
        elif st == "sock":
            yield "CloseSocket", None, to("done")._replace(nclose=s.nclose + 1)

    @staticmethod
    def packets(s):
        return s.port | ({s.poll} if s.stage in ("taken", "pinned") else set())

    @staticmethod
    def released(s):
        return (s.gen == 2 or s.active == "FREE"
                or any(c in ("free", "sock", "done") for c in s.closer))

    @classmethod
    def owned_ok(cls, s, k):
        gone = cls.released(s)
        return (all(not s.kov[d] or (s.task[d] in IN_AWAIT and not gone)
                    for d in (0, 1))
                and all(n == s.num[d] and s.task[d] in IN_AWAIT and not gone
                        for d, n, _ in cls.packets(s)))

    @classmethod
    def wakeups_ok(cls, s, k):
        for d in (0, 1):
            if s.task[d] != "parked":
                continue
            if s.slot[d] != "TASK":
                return False
            if not s.kov[d] and not any(
                    p[0] == d and p[1] == s.num[d] and p[2] == s.cookie
                    for p in cls.packets(s)):
                return False
            if (("drain" in s.closer and s.flag[d])
                    or (s.mask[d] and s.timer[d] == "off")):
                if not s.cancelled[d] or (s.kov[d] and not s.kcan[d]):
                    return False
        return True

    @staticmethod
    def completed(s):
        # An idle task never started and holds nothing.
        return (s.gen == 2 and set(s.task) <= {"idle", "done"}
                and s.stage == "none" and not s.port)


WindowsIocpClose.SAFETY = {
    "OverlappedOwned": WindowsIocpClose.owned_ok,
    "NoEarlyReturn": lambda s, k: not s.early,
    "DispatchPinsSlot": lambda s, k: (s.stage not in ("pinned", "posted")
                                      or not WindowsIocpClose.released(s)),
    "ClosesocketOnce": lambda s, k: s.nclose <= 1,
    "NoLostWakeup": WindowsIocpClose.wakeups_ok,
}
MODELS = (IoUringSubmission, WindowsIocpClose)


# --------------------------------------------------------------------------
# Checker
# --------------------------------------------------------------------------
class Result:
    states = 0
    trace = None          # shortest path to the first violation
    violated = None
    stuck = None          # shortest path to a state that cannot complete


def explore(model, const, stop_on=None):
    """BFS.  With stop_on, look for that invariant only and stop there."""
    res = Result()
    res.labels, res.witnesses = set(), set()
    index, states, parent, preds = {}, [], [], []
    checks = ([(stop_on, model.SAFETY[stop_on])] if stop_on
              else list(model.SAFETY.items()))
    for s in model.init(const):
        index[s] = len(states)
        states.append(s)
        parent.append(None)
        preds.append([])

    def path(i):
        out = []
        while parent[i] is not None:
            i, label = parent[i]
            out.append(label)
        return out[::-1]

    todo = deque(range(len(states)))
    while todo:
        i = todo.popleft()
        s = states[i]
        for name, ok in checks:
            if not ok(s, const):
                res.states, res.violated, res.trace = len(states), name, path(i)
                return res
        for label, wit, t in model.step(s, const):
            res.labels.add(label)
            if wit:
                res.witnesses.add(wit)
            j = index.get(t)
            if j is None:
                j = index[t] = len(states)
                if j >= MAX_STATES:
                    raise RuntimeError("state cap exceeded in " + model.NAME)
                states.append(t)
                parent.append((i, label))
                preds.append([])
                todo.append(j)
            preds[j].append(i)
    res.states = len(states)
    good = {i for i, s in enumerate(states) if model.completed(s)}
    if good:
        res.witnesses.add("completed")
    stack = list(good)
    while stack:
        for p in preds[stack.pop()]:
            if p not in good:
                good.add(p)
                stack.append(p)
    bad = next((i for i in range(len(states)) if i not in good), None)
    if bad is not None:
        res.stuck = path(bad)
    return res


def check_spec(model, labels):
    """TLA+, cfg and Python must agree on every shared identifier."""
    errors = []

    def same(what, a, b):
        if set(a) != set(b):
            errors.append("%s differ: %s" % (what, sorted(set(a) ^ set(b))))

    with open(os.path.join(HERE, model.NAME + ".tla"), encoding="utf-8") as f:
        raw = f.read()
    with open(os.path.join(HERE, model.NAME + ".cfg"), encoding="utf-8") as f:
        cfg = f.read()
    if not re.match(r"-+ MODULE %s -+\n" % model.NAME, raw):
        errors.append("module name")
    tla = re.sub(r"\(\*.*?\*\)", "", raw, flags=re.S)
    tla = re.sub(r"\\\*.*", "", tla)
    block = re.search(r"\bCONSTANTS\b(.*?)\bVARIABLES\b(.*?)\n\n", tla, re.S)
    same("constants tla/python", re.findall(r"\w+", block.group(1)), model.FIXED)
    same("variables tla/python", re.findall(r"\w+", block.group(2)),
         model.STATE._fields)
    values = {n: {"TRUE": True, "FALSE": False}.get(v) if v.isalpha() else int(v)
              for n, v in re.findall(r"^  (\w+) = (\w+)$", cfg, re.M)}
    if values != model.FIXED:
        errors.append("cfg constant values")
    same("invariants cfg/python", re.findall(r"^INVARIANT (\w+)$", cfg, re.M),
         model.SAFETY)
    defs = set(re.findall(r"^(\w+)(?:\([^)\n]*\))? ==", tla, re.M))
    missing = set(model.SAFETY) - defs
    if missing:
        errors.append("undefined invariants: %s" % sorted(missing))
    body = re.search(r"^Next ==(.*?)\n\n", tla, re.M | re.S).group(1)
    actions = (set(re.findall(r"[A-Z]\w+", body)) & defs) - {
        "Ops", "Dirs", "Closers", "Results"}
    same("actions tla/python", actions, {x.split("(")[0] for x in labels})
    return errors


def check_anchors(rt):
    with open(os.path.join(HERE, "anchors.json"), encoding="utf-8") as f:
        data = json.load(f)
    errors = []
    if data["suite"] != "tla/io_uring_net":
        errors.append("suite name")
    if {a["model"] for a in data["anchors"]} != {m.NAME for m in MODELS}:
        errors.append("model set")
    if not os.path.isdir(rt):
        return errors + ["no runtime checkout at " + rt], 0
    count = 0
    for a in data["anchors"]:
        path = os.path.join(rt, a["file"])
        if not os.path.isfile(path):
            errors.append("missing " + a["file"])
            continue
        with open(path, encoding="utf-8") as f:
            text = f.read()
        for sym in a["symbols"]:
            count += 1
            if not re.search(r"\b%s\b" % re.escape(sym), text):
                errors.append("%s not in %s" % (sym, a["file"]))
    return errors, count


def main():
    ap = argparse.ArgumentParser(
        description="BFS checks for the io_uring and IOCP close protocols.")
    ap.add_argument("--rt", default="/root/cj_build/wt_009_rt", metavar="DIR",
                    help="cjcj-runtime checkout for the source anchors")
    args = ap.parse_args()
    failures = 0

    def report(ok, text):
        nonlocal failures
        failures += not ok
        print(("[PASS] " if ok else "[FAIL] ") + text, flush=True)

    findings = []
    for model in MODELS:
        print("== " + model.NAME)
        start = time.time()
        r = explore(model, model.FIXED)
        info = "FIXED protocol: %d states, %.1fs" % (r.states,
                                                     time.time() - start)
        if r.violated:
            report(False, "%s, %s violated: %s" % (info, r.violated,
                                                   " -> ".join(r.trace)))
        else:
            missing = sorted(model.WITNESSES - r.witnesses)
            report(not missing, "%s, all %d invariants hold, %d witnesses%s" % (
                info, len(model.SAFETY), len(model.WITNESSES),
                "" if not missing else ", MISSING %s" % missing))
            report(r.stuck is None, "every state can reach completion" + (
                "" if r.stuck is None else ", NOT after " + " -> ".join(r.stuck)))
            report(r.states == model.TLC_STATES,
                   "state count equals TLC's %d" % model.TLC_STATES)
        labels = r.labels
        for name, override, expect in model.CONTROLS:
            r = explore(model, dict(model.FIXED, **override), expect)
            labels |= r.labels
            report(r.violated == expect, "CONTROL %s: %s %s" % (
                name, expect, "violated after %d steps" % len(r.trace)
                if r.violated else "NOT violated"))
        for key, override, expect, text in model.FINDINGS:
            r = explore(model, dict(model.FIXED, **override), expect)
            labels |= r.labels
            findings.append((key, override, expect, text, r))
        errors = check_spec(model, labels)
        report(not errors, "tla/cfg/python identifiers agree" + (
            "" if not errors else ": NO, " + "; ".join(errors)))
    print("== anchors")
    errors, count = check_anchors(args.rt)
    report(not errors, "%d source anchors in %s%s" % (
        count, args.rt, "".join("\n    " + e for e in errors)))
    print("== findings (non-fatal; from source reading and the models, "
          "not reproduced at run time)")
    for key, override, expect, text, r in findings:
        print("[FIND] %s %s" % (key, text))
        print("    model : %s violates %s" % (
            ", ".join("%s=%s" % kv for kv in override.items()), expect)
            if r.violated else "    model : no longer reproduced")
        if r.violated:
            print("    trace : " + " -> ".join(r.trace))
    print("RESULT: " + ("PASS" if not failures else "%d FAILED" % failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
