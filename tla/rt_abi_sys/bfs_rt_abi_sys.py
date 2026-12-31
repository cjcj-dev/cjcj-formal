#!/usr/bin/env python3
"""Exhaustive BFS of AsmTransitionAbi.tla and DarwinKqueueClose.tla.

Python 3 standard library only.  Output lines:
  [PASS]   the fixed protocol holds, or a source / spec check succeeded
  [NEG]    a broken variant violates the invariant it is meant to violate
  [FIND]   what cjcj-runtime HEAD 1e9787ce does; reported, never fatal
  [FAIL]   anything unexpected; the exit status is then 1

usage: bfs_rt_abi_sys.py [--rt DIR]      (default /root/cj_build/wt_009_rt)
"""
import argparse
import json
import re
import sys
import time
from collections import namedtuple
from pathlib import Path

HERE = Path(__file__).resolve().parent


def put(t, i, v):
    return t[:i] + (v,) + t[i + 1:]


# ---------------------------------------------------------------------------
class DarwinKqueueClose:
    """Directions are 0 = R and 1 = W; an event is (dir, generation, sock)."""
    NAME = "DarwinKqueueClose"
    FIXED = dict(MaxSock=3, MaxArrivals=2, GenCookie=True,
                 PublishBeforeAdd=True, DelWaitsPin=True, CloseDrains=True,
                 StickyReady=True, BumpOnFail=True, OneShot=False)
    TLC_STATES = 405000
    S = namedtuple("S", "pc sock gen cookie pinned closing word reg kev data "
                        "batch stage task arrivals fails stale")
    CONTROLS = [
        ("udata is the raw fd", dict(GenCookie=False), "NoStaleKeventDelivery"),
        ("cookie published after EV_ADD", dict(PublishBeforeAdd=False), "NoLostReadWriteWakeup"),
        ("Del ignores a pinned dispatch", dict(DelWaitsPin=False), "CloseDrainsBeforeReuse"),
        ("Deregister does not drain references", dict(CloseDrains=False), "CloseDrainsBeforeReuse"),
        ("an edge without a waiter is dropped", dict(StickyReady=False), "NoLostReadWriteWakeup"),
        ("EV_ONESHOT without rearming", dict(OneShot=True), "NoLostReadWriteWakeup"),
    ]
    FINDINGS = [("K1", dict(BumpOnFail=False), "NoStaleKeventDelivery", """\
stale kevent accepted after a failed attach (live Darwin path)
  where : packages/rt_net/src/schdfd.cj registerEntry: when attachEntry fails it
          stores FD_OFF_ACTIVE = gen, the same generation, while
          netSchdfdDeregister stores gen + 4.  Reached on Darwin only, through
          packages/rt_sched/netpoll_darwin.cj kqWatch / pollAddFailed: kevent()
          can attach EVFILT_READ and then fail EVFILT_WRITE (e.g. ENOMEM).
  effect: a READ event already copied out by the poller carries udata equal to
          the next socket's cookie on that fd; pinSocketEvent accepts it and the
          new socket's reader gets PD_READY.  This is a spurious wake: callers
          that retry on EAGAIN recover, netSchdfdWait reports false readiness.
  fix   : store gen + 4 on that error path, as netSchdfdDeregister does.""")]

    @classmethod
    def init(cls, k):
        F, N = (False, False), ("NOWAIT", "NOWAIT")
        yield cls.S("open", 0, 1, 0, False, F, N, (0, 0), F, F, (), "idle",
                    ("off", "off"), 0, 0, False)

    @staticmethod
    def unblock(s, d, io, k):
        w = s.word[d]
        if io:
            nw = "NOWAIT" if w == "NOWAIT" and not k["StickyReady"] else "READY"
        else:
            nw = "READY" if w == "READY" else "NOWAIT"
        return put(s.word, d, nw), put(s.task, d, "woken") if w == "TASK" else s.task

    @classmethod
    def step(cls, s, k):
        r, pc = s._replace, s.pc
        if pc == "open" and s.sock < k["MaxSock"]:
            yield "Register", r(
                pc="addR", sock=s.sock + 1, closing=(False, False),
                word=("NOWAIT", "NOWAIT"), data=(False, True),
                cookie=s.gen if k["PublishBeforeAdd"] else s.cookie)
        elif pc == "addR":
            yield "AddRead", r(pc="addW", reg=put(s.reg, 0, s.gen), kev=put(s.kev, 0, s.data[0]))
        elif pc == "addW":
            yield "AddWrite", r(pc="live", reg=put(s.reg, 1, s.gen), kev=put(s.kev, 1, s.data[1]),
                                cookie=s.cookie if k["PublishBeforeAdd"] else s.gen)
            if s.fails == 0:
                yield "AddWriteFails", r(pc="rollback", fails=1)
        elif pc == "rollback":
            yield "Rollback", r(pc="failClear", reg=put(s.reg, 0, 0), kev=put(s.kev, 0, False))
        elif pc == "failClear":
            if not s.pinned:
                yield "FailClear", r(pc="open", cookie=0, gen=s.gen + (1 if k["BumpOnFail"] else 0))
        elif pc == "live":
            yield "CloseMark", r(pc="wakeR")
        elif pc in ("wakeR", "wakeW"):
            d = 0 if pc == "wakeR" else 1
            word, task = cls.unblock(s, d, False, k)
            yield "CloseWake", r(pc="drain" if d else "wakeW", word=word, task=task,
                                 closing=put(s.closing, d, True))
        elif pc == "drain":
            if not k["CloseDrains"] or s.task == ("off", "off"):
                yield "CloseDrained", r(pc="clear")
        elif pc == "clear":
            if not k["DelWaitsPin"] or not s.pinned:
                yield "CloseClear", r(pc="del", cookie=0)
        elif pc == "del":
            yield "CloseDelete", r(pc="bump", reg=(0, 0), kev=(False, False))
        elif pc == "bump":
            yield "CloseBump", r(pc="open", gen=s.gen + 1)

        if not s.batch:
            if s.kev[0] or s.kev[1]:
                reg = tuple(0 if k["OneShot"] and s.kev[d] else s.reg[d] for d in (0, 1))
                yield "Kevent", r(batch=tuple((d, s.reg[d], s.sock) for d in (0, 1) if s.kev[d]),
                                  kev=(False, False), reg=reg)
        else:
            d, cookie, sock = s.batch[0]
            if s.stage == "idle":
                if s.cookie and not s.pinned and (not k["GenCookie"] or s.cookie == cookie):
                    yield "PinOrDrop", r(pinned=True, stage="pinned")
                else:
                    yield "PinOrDrop", r(batch=s.batch[1:])
            elif s.stage == "pinned":
                word, task = cls.unblock(s, d, True, k)
                yield "Deliver", r(stage="unpin", word=word, task=task,
                                   stale=s.stale or sock != s.sock or pc == "open")
            else:
                yield "Unpin", r(stage="idle", pinned=False, batch=s.batch[1:],
                                 cookie=cookie if k["GenCookie"] else s.cookie)

        for d in (0, 1):
            t, w = s.task[d], s.word[d]
            if pc != "open" and not s.data[d] and s.arrivals < k["MaxArrivals"]:
                yield "Arrive", r(arrivals=s.arrivals + 1, data=put(s.data, d, True),
                                  kev=put(s.kev, d, s.reg[d] != 0))
            if t == "off":
                if pc == "live":
                    yield "TaskStart", r(task=put(s.task, d, "try"))
                    yield "TaskStart", r(task=put(s.task, d, "reserve"))
            elif t == "try":
                yield "TaskTry", r(task=put(s.task, d, "off" if s.data[d] else "reserve"),
                                   data=put(s.data, d, False))
            elif t == "reserve":
                if w == "NOWAIT":
                    yield "TaskReserve", r(word=put(s.word, d, "WAIT"), task=put(s.task, d, "check"))
                elif w == "READY":
                    yield "TaskReserve", r(word=put(s.word, d, "NOWAIT"),
                                           task=put(s.task, d, "off" if s.closing[d] else "try"))
            elif t == "check":
                if s.closing[d]:
                    yield "TaskCheck", r(word=put(s.word, d, "NOWAIT" if w == "WAIT" else w),
                                         task=put(s.task, d, "off"))
                else:
                    yield "TaskCheck", r(task=put(s.task, d, "park"))
            elif t == "park":
                if w == "WAIT":
                    yield "TaskPark", r(word=put(s.word, d, "TASK"), task=put(s.task, d, "parked"))
                else:
                    yield "TaskPark", r(task=put(s.task, d, "woken"))
            elif t == "woken":
                ready = w == "READY"
                yield "TaskWoken", r(word=put(s.word, d, "NOWAIT") if ready else s.word,
                                     task=put(s.task, d, "try" if ready and not s.closing[d] else "off"))

    @staticmethod
    def no_lost(s, k):
        for d in (0, 1):
            if s.task[d] != "parked":
                continue
            if s.word[d] != "TASK" or s.closing[d]:
                return False
            if s.data[d] and not s.kev[d] and not any(
                    e[0] == d and e[1] == s.cookie and (i > 0 or s.stage != "unpin")
                    for i, e in enumerate(s.batch)):
                return False
        return True

    @staticmethod
    def drained(s, k):
        if s.pc in ("clear", "del", "bump", "open") and s.task != ("off", "off"):
            return False
        if s.pc in ("del", "bump", "open") and (s.pinned or s.cookie):
            return False
        return s.pc != "open" or (s.reg == (0, 0) and s.kev == (False, False))

    INVARIANTS = {
        "NoStaleKeventDelivery": lambda s, k: not s.stale,
        "NoLostReadWriteWakeup": lambda s, k: DarwinKqueueClose.no_lost(s, k),
        "CloseDrainsBeforeReuse": lambda s, k: DarwinKqueueClose.drained(s, k),
    }
    WITNESSES = {
        "both directions parked": lambda s: s.task == ("parked", "parked"),
        "a parked waiter is woken by close": lambda s: s.pc == "wakeW" and s.task[0] == "woken" and s.word[0] == "NOWAIT",
        "close races a pinned dispatch": lambda s: s.pc == "clear" and s.pinned,
        "an old event meets a recycled fd": lambda s: s.stage == "idle" and s.batch and s.cookie
        and s.batch[0][1] != s.cookie and s.pc == "live",
        "an event is in the batch during rollback": lambda s: s.pc == "rollback" and s.batch,
        "READ and WRITE in one batch": lambda s: len(s.batch) == 2,
        "the last socket goes live after a failed attach": lambda s: s.sock == 3 and s.fails == 1 and s.pc == "live",
    }


# ---------------------------------------------------------------------------
class AsmTransitionAbi:
    """Frames are (kind, csr, saved, pinned) with the innermost frame first."""
    NAME = "AsmTransitionAbi"
    FIXED = dict(MaxDepth=5, CtxBeforeSafe=True, RestoresCalleeSaved=True,
                 SaveBeforePublish=True, PinBalanced=True, GrowInPlace=True,
                 LoserFreesOwn=True, CommitChecked=True, KernelValueCheck=True,
                 WaiterRechecks=True, SkipUncommitted=True, HeaderPrivate=True,
                 WriteInSaferegion=True)
    TLC_STATES = 2258
    S = namedtuple("S", "mode gcs pc stk ctx insafe pin reg tcb stable moved grown cpuok "
                        "slot map vpc buf uaf arena apc word wpc kpc posts thief phantom "
                        "prof cnt tag sess rpc ridx rsess cpc n torn hbuf hpc hbad")
    CONTROLS = [
        ("saferegion entered before the context is stored", dict(CtxBeforeSafe=False), "NoCorruptedSavedContext"),
        ("epilogue skips callee-saved registers", dict(RestoresCalleeSaved=False), "NoCorruptedSavedContext"),
        ("task published before its context is saved", dict(SaveBeforePublish=False), "NoCorruptedSavedContext"),
        ("N2C exit leaves the stack pinned", dict(PinBalanced=False), "StackPinPreservedAcrossN2C"),
        ("growth relocates a stable stack", dict(GrowInPlace=False), "StackPinPreservedAcrossN2C"),
        ("the CAS loser unmaps the published buffer", dict(LoserFreesOwn=False), "VmemNoUseAfterRelease"),
        ("a failed commit is ignored", dict(CommitChecked=False), "VmemNoUseAfterRelease"),
        ("FUTEX_WAIT without the value check", dict(KernelValueCheck=False), "FutexNoLostWake"),
        ("a futex return is taken as ownership", dict(WaiterRechecks=False), "FutexReturnIsOnlyAHint"),
    ]
    LATENT = """
  reach : latent.  No in-tree caller outside packages/rt_diag/tests: CMakeLists
          routes MCC_Start/StopCpuProfiling to rt_api's apiHook and
          MCC_DumpCJHeapData to rt_zgc_cycle."""
    FINDINGS = [
        ("D1", dict(SkipUncommitted=False), "DiagNoTornSample", """\
Stop exports a reserved but unwritten CPU sample
  where : packages/rt_diag/src/diag.cj diagRecordCpuSample bumps
          g_diagSampleCountWord before its two rawWriteU64 stores, and
          diagStopCpuProfiling writes that many slots without a commit check.
  effect: the profile holds a zero, half-written or previous-session (pc, tid).""" + LATENT),
        ("D2", dict(HeaderPrivate=False), "DiagHeaderNotTorn", """\
concurrent dumps overwrite each other's header
  where : packages/rt_diag/src/diag.cj diagWriteHeader / diagWriteU64 format into
          the one shared diagBuffer() page, and diagDumpHeap takes no claim.
  effect: a heap dump can be written with kind 2 (CPU profile), or the reverse.""" + LATENT),
        ("D3", dict(WriteInSaferegion=False), "DiagNeverBlocksSafepoint", """\
a diagnostic write can hold up a stop-the-world
  where : packages/rt_diag/src/diag.cj diagWrite loops on raw sysWrite and never
          calls syncEnterSaferegion; the CalleeSavedRegistersStub entries do not
          either.
  effect: called from managed code with a full pipe, the thread stays unsafe
          until the reader drains it, and the GC waits as long.""" + LATENT),
    ]

    @classmethod
    def init(cls, k):
        two = (0, 0)
        for mode in ("xfer", "vmem", "futex", "diag", "dump"):
            for stable in ((False, True) if mode == "xfer" else (True,)):
                for cpuok in ((False, True) if mode == "xfer" else (True,)):
                    yield cls.S(mode, "idle", "gate", (), 0, False, 0, 0, 99, stable, False, False, cpuok,
                                0, ("none", "none"), ("load", "load"), two, False, "none", "reserve",
                                0, "load", "post", 0, False, False,
                                0, 0, two, 0, "idle", 0, 0, "off", 0, False,
                                two, ("fill", "fill"), False)

    @staticmethod
    def c2n_top(stk):
        for i, f in enumerate(stk):
            if f[0] == "c2n":
                return len(stk) - i
        return 0

    @classmethod
    def step(cls, s, k):
        r = s._replace
        if s.mode in ("xfer", "diag") and s.gcs == "idle":
            yield "GcRequest", r(gcs="req")
        if s.gcs == "req":
            if s.mode == "xfer":
                ok = s.insafe or s.pc in ("parked", "switched", "halt")
            else:
                ok = s.cpc != "write" or k["WriteInSaferegion"]
            if ok:
                yield "GcStop", r(gcs="stopped")
        if s.gcs == "stopped":
            yield "GcResume", r(gcs="idle", pc="managed" if s.pc == "parked" else s.pc)
        yield from getattr(cls, s.mode)(s, k, r)

    @classmethod
    def xfer(cls, s, k, r):
        pc, stk, depth = s.pc, s.stk, len(s.stk)
        top = stk[0] if stk else ("none", 0, 0, False)
        popped = top[1] if k["RestoresCalleeSaved"] else s.reg
        go = s.gcs != "stopped"
        if pc == "gate":
            yield "CpuGate", r(pc="managed" if s.cpuok else "halt")
        elif pc == "managed":
            if depth < k["MaxDepth"]:
                yield "C2nCall", r(stk=(("c2n", s.reg, 0, False),) + stk, reg=depth + 1, pc="c2nEnter1")
            if top[0] == "n2c":
                yield "N2cLeave1", r(pc="n2cLeave2", stk=(put(top, 3, False),) + stk[1:],
                                     pin=s.pin - 1 if top[3] and k["PinBalanced"] else s.pin)
            if s.stable and not s.grown:
                yield "Grow", r(grown=True, moved=not k["GrowInPlace"] and any(f[0] == "n2c" for f in stk))
            yield "Preempt", r(pc="switched", tcb=s.reg if k["SaveBeforePublish"] else s.tcb)
            if s.gcs == "req":
                yield "SafepointPoll", r(pc="parked")
        elif pc == "c2nEnter1":
            yield "C2nEnter1", (r(pc="c2nEnter2", ctx=depth) if k["CtxBeforeSafe"]
                                else r(pc="c2nEnter2", insafe=True))
        elif pc == "c2nEnter2":
            yield "C2nEnter2", r(pc="native", ctx=depth, insafe=True)
        elif pc == "native":
            if top[0] == "c2n" and go:
                yield "C2nLeave1", r(pc="c2nLeave2", insafe=False)
            if depth < k["MaxDepth"]:
                yield "N2cCall", r(stk=(("n2c", s.reg, 0, False),) + stk, reg=depth + 1, pc="n2cEnter1")
        elif pc == "c2nLeave2":
            yield "C2nLeave2", r(pc="managed", ctx=0, reg=popped, stk=stk[1:])
        elif pc == "n2cEnter1":
            if go:
                yield "N2cEnter1", r(pc="n2cEnter2", insafe=False)
        elif pc == "n2cEnter2":
            yield "N2cEnter2", r(pc="n2cEnter3", ctx=0, stk=(put(top, 2, s.ctx),) + stk[1:])
        elif pc == "n2cEnter3":
            yield "N2cEnter3", r(pc="managed", pin=s.pin if s.stable else s.pin + 1,
                                 stk=(put(top, 3, not s.stable),) + stk[1:])
        elif pc == "n2cLeave2":
            yield "N2cLeave2", (r(pc="n2cLeave3", ctx=top[2]) if k["CtxBeforeSafe"]
                                else r(pc="n2cLeave3", insafe=True))
        elif pc == "n2cLeave3":
            yield "N2cLeave3", r(pc="native", ctx=top[2], insafe=True, reg=popped, stk=stk[1:])
        elif pc == "switched" and go:
            yield "Resume", r(pc="managed", reg=s.tcb, tcb=99)

    @staticmethod
    def vmem(s, k, r):
        for i in (0, 1):
            v, me = s.vpc[i], i + 1
            if v == "load":
                yield "BufLoad", r(buf=put(s.buf, i, s.slot), vpc=put(s.vpc, i, "use" if s.slot else "commit"))
            elif v == "commit":
                yield "BufCommit", r(map=put(s.map, i, "rw"), vpc=put(s.vpc, i, "cas"))
            elif v == "cas":
                won = s.slot == 0
                yield "BufPublish", r(slot=me if won else s.slot, buf=put(s.buf, i, me if won else s.slot),
                                      vpc=put(s.vpc, i, "use" if won else "lose"))
            elif v == "lose":
                victim = i if k["LoserFreesOwn"] else s.slot - 1
                yield "BufLose", r(map=put(s.map, victim, "gone"), vpc=put(s.vpc, i, "use"))
            elif v == "use":
                yield "BufUse", r(uaf=s.uaf or s.map[s.buf[i] - 1] != "rw", vpc=put(s.vpc, i, "done"))
        if s.apc == "reserve":
            yield "ArenaReserve", r(apc="commit", arena="reserved")
        elif s.apc == "commit":
            yield "ArenaCommit", r(arena="rw", apc="touch")
            yield "ArenaCommit", r(arena="reserved", apc="release" if k["CommitChecked"] else "touch")
        elif s.apc == "touch":
            yield "ArenaTouch", r(apc="release", uaf=s.uaf or s.arena != "rw")
        elif s.apc == "release":
            yield "ArenaRelease", r(apc="end", arena="gone")

    @staticmethod
    def futex(s, k, r):
        if s.wpc == "load":
            yield "WaitLoad", r(wpc="got" if s.word else "wait", word=0)
        elif s.wpc == "wait":
            yield "WaitSyscall", r(wpc="back" if k["KernelValueCheck"] and s.word else "asleep")
        elif s.wpc == "asleep":
            yield "WaitInterrupted", r(wpc="back")
        elif s.wpc == "back":
            yield "WaitReturn", r(wpc="load" if k["WaiterRechecks"] else "got", phantom=not k["WaiterRechecks"])
        if s.kpc == "post" and s.posts < 2:
            yield "WakePost", r(word=1, posts=s.posts + 1, kpc="wake")
        elif s.kpc == "wake":
            yield "WakeSyscall", r(kpc="post", wpc="back" if s.wpc == "asleep" else s.wpc)
        if s.word and not s.thief:
            yield "Steal", r(word=0, thief=True)

    @staticmethod
    def diag(s, k, r):
        if s.gcs == "stopped":
            return
        if s.cpc == "off":
            if s.sess < 2:
                yield "ProfStart", r(prof=1, sess=s.sess + 1, cpc="reset")
        elif s.cpc == "reset":
            yield "ProfReset", r(cnt=0, cpc="on")
        elif s.cpc == "on":
            yield "ProfStop", r(prof=0, cpc="count")
        elif s.cpc == "count":
            yield "ProfCount", r(n=min(s.cnt, 2), cpc="write")
        elif s.cpc == "write":
            bad = not k["SkipUncommitted"] and any(t != s.sess for t in s.tag[:s.n])
            yield "ProfWrite", r(cpc="off", torn=s.torn or bad)
        if s.rpc == "idle":
            if s.prof:
                yield "SampleCheck", r(rpc="reserve")
        elif s.rpc == "reserve":
            cnt = min(s.cnt + 1, 3)
            yield "SampleReserve", (r(cnt=cnt, rpc="pc", ridx=s.cnt + 1, rsess=s.sess) if s.cnt < 2
                                    else r(cnt=cnt, rpc="idle", ridx=0, rsess=0))
        elif s.rpc == "pc":
            yield "SampleWritePc", r(rpc="tid", tag=put(s.tag, s.ridx - 1, 0))
        elif s.rpc == "tid":
            yield "SampleWriteTid", r(rpc="idle", tag=put(s.tag, s.ridx - 1, s.rsess), ridx=0, rsess=0)

    @staticmethod
    def dump(s, k, r):
        for i in (0, 1):
            h = i if k["HeaderPrivate"] else 0
            if s.hpc[i] == "fill":
                yield "HeaderFill", r(hbuf=put(s.hbuf, h, i + 1), hpc=put(s.hpc, i, "emit"))
            elif s.hpc[i] == "emit":
                yield "HeaderEmit", r(hbad=s.hbad or s.hbuf[h] != i + 1, hpc=put(s.hpc, i, "done"))

    @staticmethod
    def context_ok(s, k):
        depth = len(s.stk)
        if s.insafe and s.ctx != AsmTransitionAbi.c2n_top(s.stk):
            return False
        if s.pc in ("managed", "parked", "switched") and s.ctx != 0:
            return False
        if s.pc in ("managed", "parked", "native") and s.reg != depth:
            return False
        for i, f in enumerate(s.stk):
            entering = i == 0 and s.pc in ("n2cEnter1", "n2cEnter2")
            if f[0] == "n2c" and not entering and f[2] != depth - i - 1:
                return False
        return s.pc in ("gate", "halt") or s.cpuok

    @staticmethod
    def pin_ok(s, k):
        if s.moved or s.pin != sum(f[3] for f in s.stk):
            return False
        return s.pc != "managed" or all(s.stable or f[3] for f in s.stk if f[0] == "n2c")

    INVARIANTS = {
        "NoCorruptedSavedContext": lambda s, k: AsmTransitionAbi.context_ok(s, k),
        "StackPinPreservedAcrossN2C": lambda s, k: AsmTransitionAbi.pin_ok(s, k),
        "VmemNoUseAfterRelease": lambda s, k: not s.uaf,
        "VmemLoserDoesNotLeak": lambda s, k: s.vpc != ("done", "done") or s.map.count("rw") == 1,
        "FutexNoLostWake": lambda s, k: not (s.wpc == "asleep" and s.word) or s.kpc == "wake",
        "FutexReturnIsOnlyAHint": lambda s, k: not s.phantom,
        "DiagNeverBlocksSafepoint": lambda s, k: not (
            s.gcs == "req" and s.cpc == "write" and not k["WriteInSaferegion"]),
        "DiagNoTornSample": lambda s, k: not s.torn,
        "DiagHeaderNotTorn": lambda s, k: not s.hbad,
    }
    WITNESSES = {
        "world stopped above two nested N2C entries": lambda s: s.gcs == "stopped" and s.insafe
        and sum(f[0] == "n2c" for f in s.stk) == 2,
        "two pins held": lambda s: s.pin == 2,
        "a stable stack grows under an N2C entry": lambda s: s.grown and s.stk and s.stk[0][0] == "n2c",
        "preempted inside an N2C entry": lambda s: s.pc == "switched" and len(s.stk) >= 2,
        "the CPU gate rejects": lambda s: s.pc == "halt",
        "a publication loser unmaps its candidate": lambda s: "gone" in s.map and s.slot,
        "a commit fails and is skipped": lambda s: s.apc == "release" and s.arena == "reserved",
        "ABA: asleep after a posted word was stolen": lambda s: s.wpc == "asleep" and s.thief and s.word == 0,
        "the kernel value check refuses to sleep": lambda s: s.wpc == "back" and s.word and s.kpc == "wake",
        "world stopped during a diagnostic write": lambda s: s.mode == "diag" and s.gcs == "stopped" and s.cpc == "write",
        "Stop counts an unwritten sample": lambda s: s.cpc == "write" and any(t != s.sess for t in s.tag[:s.n]),
        "the sample buffer overflows": lambda s: s.cnt == 3,
        "both headers are written": lambda s: s.hpc == ("done", "done"),
    }


# ---------------------------------------------------------------------------
def explore(model, const, target=None):
    """BFS.  Returns (states, actions, witnesses, violated invariant, trace)."""
    invs = [(target, model.INVARIANTS[target])] if target else list(model.INVARIANTS.items())
    wanted = {} if target else dict(model.WITNESSES)
    parent, order, actions, seen_wit = {}, [], set(), set()
    for s in model.init(const):
        if s not in parent:
            parent[s] = None
            order.append(s)
    for s in order:     # grows while iterating: a FIFO queue
        for name, ok in invs:
            if not ok(s, const):
                trace, cur = [], s
                while parent[cur]:
                    cur, label = parent[cur]
                    trace.append(label)
                return len(order), actions, seen_wit, name, trace[::-1]
        for w in [w for w, p in wanted.items() if p(s)]:
            seen_wit.add(w)
            del wanted[w]
        for label, t in model.step(s, const):
            actions.add(label)
            if t not in parent:
                parent[t] = (s, label)
                order.append(t)
    return len(order), actions, seen_wit, None, []


# ---------------------------------------------------------------------------
MODELS = (AsmTransitionAbi, DarwinKqueueClose)
FAILURES = []


def report(ok, text):
    if not ok:
        FAILURES.append(text)
    print(("[PASS] " if ok else "[FAIL] ") + text, flush=True)


def check_spec(model, fired):
    """The .tla, the .cfg and this file must name the same things."""
    tla = (HERE / (model.NAME + ".tla")).read_text(encoding="utf-8")
    cfg = (HERE / (model.NAME + ".cfg")).read_text(encoding="utf-8")
    tla = re.sub(r"\(\*.*?\*\)", "", tla, flags=re.S)
    tla = re.sub(r"\\\*[^\n]*", "", tla)
    values = {"TRUE": True, "FALSE": False}
    const = {n: values[v] if v in values else int(v)
             for n, v in re.findall(r"^\s*(\w+)\s*=\s*(\w+)\s*$", cfg, re.M)}
    errors = []
    if const != model.FIXED:
        errors.append("cfg constants")
    if set(re.findall(r"^INVARIANT\s+(\w+)", cfg, re.M)) != set(model.INVARIANTS):
        errors.append("cfg invariants")
    declared = re.search(r"^CONSTANTS?\b(.*?)(?=^\s*$)", tla, re.M | re.S)
    if not declared or set(re.findall(r"\w+", declared.group(1))) != set(model.FIXED):
        errors.append("CONSTANTS")
    declared = re.search(r"^VARIABLES\b(.*?)(?=^\s*$)", tla, re.M | re.S)
    if not declared or tuple(re.findall(r"\w+", declared.group(1))) != model.S._fields:
        errors.append("VARIABLES")
    defined = set(re.findall(r"^(\w+)(?:\([^)]*\))?\s*==", tla, re.M))
    missing = set(model.INVARIANTS) - defined
    if missing:
        errors.append("undefined invariants %s" % sorted(missing))
    body = re.search(r"^Next ==(.*?)^Spec", tla, re.M | re.S)
    disjuncts = set(re.findall(r"\w+", body.group(1))) & defined if body else set()
    disjuncts -= {"Two", "Dirs"}
    if disjuncts != fired:
        errors.append("actions differ: %s" % sorted(disjuncts ^ fired))
    return errors


def check_anchors(rt):
    data = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    errors, count = [], 0
    if data["suite"] != "tla/rt_abi_sys":
        errors.append("suite name")
    if {a["model"] for a in data["anchors"]} != {m.NAME for m in MODELS}:
        errors.append("model set")
    for pkg in ("rt_asm", "rt_sys", "rt_diag", "rt_sched"):
        if not any(a["file"].startswith("packages/%s/" % pkg) for a in data["anchors"]):
            errors.append("no anchor in " + pkg)
    for a in data["anchors"]:
        path = rt / a["file"]
        if not path.is_file():
            errors.append("missing " + a["file"])
            continue
        text = path.read_text(encoding="utf-8")
        for sym in a["symbols"]:
            count += 1
            if not re.search(r"(?<!\w)%s(?!\w)" % re.escape(sym), text):
                errors.append("%s not in %s" % (sym, a["file"]))
    return errors, count


N2C_CALLS = ["LeaveSaferegion", "SaveTopManagedContextToN2CStub", "SetNativeStackPin",
             "SetNativeStackPin", "RestoreTopManagedContextFromN2CStub", "EnterSaferegion"]


def check_asm(rt):
    """Stub facts the model assumes: call order, alignment, red-zone reads."""
    base = rt / "packages/rt_asm/src/asm"
    for name in ("rt_stubs_x86_64.cj", "rt_stubs_aarch64.cj", "x86_64_win.cj"):
        text = (base / name).read_text(encoding="utf-8")
        body = re.search(
            r"(?:^CJ_MCC_N2CStub:|^\s*(?:AlignedFunc|Func|A64Entry|Proc)\s+CJ_MCC_N2CStub\b)(.*?)(?:^\.L_n2c_range_end:|^\s*(?:EndFunc|A64End|EndProc)\b)",
            text, re.M | re.S,
        )
        calls = re.findall(r"^\s*(?:callq|bl|A64Call)\s+MRT_(\w+)", body.group(1), re.M) if body else []
        report([c for c in calls if c in N2C_CALLS] == N2C_CALLS,
               "%s: N2C call order is leave, save, pin / unpin, restore, enter" % name)
        sizes = re.findall(r"\.equ \.L((?:C2N|N2C|I2N)\w*(?:FRAME_SIZE|FrameSize)), \((\d+) \* (\d+)\)", text)
        report(len(sizes) >= 3 and all(int(a) * int(b) % 16 == 0 for _, a, b in sizes),
               "%s: %s keep sp 16-byte aligned" % (
                   name, ", ".join("%s=%d" % (n, int(a) * int(b)) for n, a, b in sizes)))
    text = (base / "rt_stubs_x86_64.cj").read_text(encoding="utf-8")
    # Epilogues reload callee-saved registers after rsp has become rbp + 16.
    reads = []
    for tail in re.findall(r"^\s*addq\s+\$16, %rsp\n(.*?)^\s*(?:retq|jmp|Leave|\.endm)\b", text, re.M | re.S):
        reads += [int(o) + 16 for o in re.findall(r"movq\s+-(\d+)\(%rbp\), +%r", tail)]
        for o in re.findall(r"RestoreCallee\s+-(\d+)", tail):
            base_off = int(o)
            reads += [base_off + 8 * k + 16 for k in range(5)]
    report(len(reads) >= 10 and max(reads) <= 128,
           "rt_stubs_x86_64.cj: epilogue reloads reach %d bytes below rsp (red zone 128)"
           % max(reads or [0]))


def function(text, name):
    m = re.search(r"\bfunc %s\b.*?(?=\n[^\n/]*\bfunc |\Z)" % name, text, re.S)
    return m.group(0) if m else ""


def source_shows(rt):
    """Does the checkout still contain the code each finding describes?"""
    schdfd = (rt / "packages/rt_net/src/schdfd.cj").read_text(encoding="utf-8")
    diag = (rt / "packages/rt_diag/src/diag.cj").read_text(encoding="utf-8")
    record = function(diag, "diagRecordCpuSample")
    return {
        "K1": bool(re.search(r"atomicStoreReleaseU32\(actPtr, gen\)", function(schdfd, "registerEntry"))),
        "D1": 0 <= record.find("g_diagSampleCountWord") < record.find("rawWriteU64"),
        "D2": "diagBuffer()" in function(diag, "diagWriteHeader") + function(diag, "diagWriteU64"),
        "D3": "sysWrite" in function(diag, "diagWrite") and "nterSaferegion" not in diag,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rt", type=Path, default=Path("/root/cj_build/wt_009_rt"),
                    help="cjcj-runtime checkout")
    rt = ap.parse_args().rt
    start = time.time()

    for model in MODELS:
        print("== %s ==" % model.NAME)
        count, fired, seen, bad, trace = explore(model, model.FIXED)
        report(bad is None, "%s: %s over %d states" % (
            model.NAME, "all %d invariants hold" % len(model.INVARIANTS) if bad is None
            else "%s violated: %s" % (bad, " > ".join(trace)), count))
        report(count == model.TLC_STATES, "state count equals TLC's %d" % model.TLC_STATES)
        missing = sorted(set(model.WITNESSES) - seen)
        report(not missing, "%d coverage witnesses reached%s" % (
            len(seen), "; missing: %s" % missing if missing else ""))
        errors = check_spec(model, fired)
        report(not errors, "%d actions, constants, variables, invariants match .tla/.cfg%s" % (
            len(fired), ": " + "; ".join(errors) if errors else ""))
        for title, flip, inv in model.CONTROLS:
            _, _, _, bad, trace = explore(model, dict(model.FIXED, **flip), inv)
            if bad:
                print("[NEG]  %s -> %s in %d steps\n         %s" % (title, inv, len(trace), " > ".join(trace)))
            else:
                report(False, "%s does not violate %s" % (title, inv))

    print("== source checks ==")
    if rt.is_dir():
        errors, count = check_anchors(rt)
        report(not errors, "%d anchored symbols%s" % (count, ": " + "; ".join(errors) if errors else ""))
        check_asm(rt)
        present = source_shows(rt)
    else:
        report(False, "no runtime checkout at %s" % rt)
        present = {}

    print("== findings (cjcj-runtime HEAD 1e9787ce, non-fatal) ==")
    for model in MODELS[::-1]:
        for key, flip, inv, text in model.FINDINGS:
            _, _, _, bad, trace = explore(model, dict(model.FIXED, **flip), inv)
            if bad and present.get(key, True):
                print("[FIND] %s %s\n  model : %s with %s violates %s; shortest trace (%d steps):\n          %s" % (
                    key, text, model.NAME, ", ".join("%s = %s" % (n, str(v).upper()) for n, v in flip.items()),
                    inv, len(trace), " > ".join(trace)))
            else:
                print("[NOTE] %s not reproduced: %s" % (
                    key, "the source no longer has this pattern" if bad else "the model holds"))

    print("RESULT: %s (%d failures, %.1f s)" % (
        "FAIL" if FAILURES else "PASS", len(FAILURES), time.time() - start))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
