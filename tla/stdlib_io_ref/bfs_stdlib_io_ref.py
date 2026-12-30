#!/usr/bin/env python3
"""Exhaustive BFS mirror of the TLA+ specs in tla/stdlib_io_ref.

usage: bfs_stdlib_io_ref.py [--stdlib DIR]     (pure Python 3, no dependencies)

  ObjectPoolWeakRef     objectpool.cj (PoolShard/ObjectPool), weak_ref.cj (WeakRef)
  BufferedStreamCursor  buffered_output_stream.cj, byte_buffer.cj,
                        buffered_input_stream.cj, string_reader.cj

Each model has the same variables and steps as its .tla file. A constant that
is TRUE in the .cfg selects the correct protocol; three of the I/O constants
are fixes that the current source does not have (see PROBES).

  PASS  invariants hold / witness reached / negative control caught / lint clean
  FAIL  anything else (exit 1)
  FIND  the CURRENT source has the modelled defect (non-fatal)
  NOTE  behaviour that differs from what a caller may assume (non-fatal)
"""
import argparse
import json
import re
import sys
import time
from collections import deque, namedtuple
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_STDLIB = "/root/cj_build/wt_009_stdlib"
results = {"PASS": 0, "FAIL": 0, "FIND": 0, "NOTE": 0, "SKIP": 0}


def report(kind, name, text=""):
    results[kind] += 1
    print(f"[{kind}] {name}" + (f": {text}" if text else ""), flush=True)


def up(t, i, v):
    return t[:i] + (v,) + t[i + 1:]


Result = namedtuple("Result", "states broken trace seen")


def explore(model, only=None):
    """BFS; stops at the first (hence shortest) invariant violation."""
    invs = {n: f for n, f in model.invariants().items() if only is None or n in only}
    wit = dict(model.witnesses())
    parent, queue, seen = {}, deque(), set()

    def trace(s):
        out = []
        while parent[s] is not None:
            s, label = parent[s]
            out.append(label)
        return out[::-1]

    def visit(s, via):
        parent[s] = via
        queue.append(s)
        for n in [n for n, f in wit.items() if f(s)]:
            seen.add(n)
            del wit[n]
        for n, f in invs.items():
            if not f(s):
                return n
        return None

    for s in model.init():
        if s not in parent:
            bad = visit(s, None)
            if bad:
                return Result(len(parent), bad, trace(s), seen)
    while queue:
        s = queue.popleft()
        dead = True
        for label, n in model.next(s):
            dead = False
            if n not in parent:
                bad = visit(n, (s, label))
                if bad:
                    return Result(len(parent), bad, trace(n), seen)
        if dead and only is None and not model.finished(s):
            return Result(len(parent), "Deadlock", trace(s), seen)
    return Result(len(parent), None, [], seen)


class Model:
    defaults = {}

    def __init__(self, **kw):
        unknown = set(kw) - set(self.defaults)
        if unknown:
            raise ValueError(f"unknown constants {unknown}")
        for k, v in {**self.defaults, **kw}.items():
            setattr(self, k, v)


# ---------------------------------------------------------------------------
# ObjectPoolWeakRef
# ---------------------------------------------------------------------------
P = namedtuple("P", "work st sl s2 i2 ov q nx dt dr pc it rn wr gp lv fr rc rh nu")
# rounds of T1, rounds of T2, pooled objects, callers start with put() of their own objects, GC and WeakRef run
WORK = ((2, 2, 0, 0, 0), (1, 1, 3, 0, 1), (2, 1, 1, 0, 1), (2, 1, 2, 1, 0))
OBJS = 8


class ObjectPoolWeakRef(Model):
    defaults = dict(TakeCas=True, PublishLast=True, OverflowCas=True, ResetOnGet=True,
                    PoolIsStrong=True, WeakLoadChecksMark=True)
    state = P

    def init(self):
        for w, (_, _, fill, own, _) in enumerate(WORK):
            nx = fill + 1 + 2 * own
            dt = tuple(1 <= o < nx for o in range(OBJS))
            yield P(w, 2 if fill >= 1 else 0, 1 if fill >= 1 else 0,
                    2 if fill >= 2 else 0, 2 if fill >= 2 else 0,
                    fill >= 3, (3,) if fill >= 3 else (), nx, dt, (False,) * OBJS,
                    ("us", "us") if own else ("st", "st"), (3, 4) if own else (0, 0), (0, 0), True, 0, False, False, 0, False, False)

    @staticmethod
    def held(s):
        return 1 in s.it or s.rh

    @staticmethod
    def stored(s):
        return s.sl == 1 or s.i2 == 1 or 1 in s.q

    def next(self, s):
        for t in (0, 1):
            if s.rn[t] < WORK[s.work][t]:
                yield from self.thread(s, t)
        if WORK[s.work][4]:
            yield from self.gc(s)
            yield from self.reader(s)

    def thread(self, s, t):
        pc, o, name = s.pc[t], s.it[t], f"T{t + 1}"

        def go(to, **kw):
            return s._replace(pc=up(s.pc, t, to), **kw)
        # get()
        if pc == "st":
            if s.st != 2:
                yield f"{name} get: fast CAS(FULL,READING) fails", go("g4")
            elif self.TakeCas:
                yield f"{name} get: fast CAS(FULL,READING)", go("g1", st=3)
            else:
                yield f"{name} get: sees FULL", go("gx")
        elif pc == "gx":
            yield f"{name} get: stores READING", go("g1", st=3)
        elif pc == "g1":
            yield f"{name} get: reads slotItem", go("g2", it=up(s.it, t, s.sl))
        elif pc == "g2":
            yield f"{name} get: clears slotItem", go("g3", sl=0)
        elif pc == "g3":
            yield f"{name} get: stores EMPTY", go("g4" if o == 0 else "rs", st=0)
        elif pc == "g4":
            yield f"{name} takeSlow: loads secondState", go("g5" if s.s2 == 2 else "g8")
        elif pc == "g5":
            if s.s2 == 2:
                yield f"{name} takeSlow: CAS(FULL,READING)", go("g6", s2=3)
            else:
                yield f"{name} takeSlow: CAS fails", go("g8")
        elif pc == "g6":
            yield f"{name} takeSlow: moves secondItem out", go("g7", it=up(s.it, t, s.i2), i2=0)
        elif pc == "g7":
            yield f"{name} takeSlow: stores EMPTY", go("rs", s2=0)
        elif pc == "g8":
            if len(s.q) == 0:
                yield f"{name} getSlow: newFunc() -> o{s.nx}", go("rs", it=up(s.it, t, s.nx), nx=s.nx + 1)
            else:
                yield f"{name} takeSlow: overflow.remove()", go("rs", it=up(s.it, t, s.q[0]), q=s.q[1:])
        elif pc == "rs":
            if self.ResetOnGet:
                yield f"{name} get: resetFunc(o{o})", go("ow", dt=up(s.dt, o, False))
            else:
                yield f"{name} get: returns o{o} without reset", go("ow")
        elif pc == "ow":
            yield f"{name} uses o{o}", go("us", dt=up(s.dt, o, True))
        elif pc == "us":
            yield f"{name} put(o{o})", go("p0")
            yield (f"{name} drops o{o}",
                   go("st", dr=up(s.dr, o, True), it=up(s.it, t, 0), rn=up(s.rn, t, s.rn[t] + 1)))
        # put()
        elif pc == "p0":
            if s.st == 0:
                yield f"{name} put: fast CAS(EMPTY,WRITING)", go("p1", st=1)
            else:
                yield f"{name} put: fast CAS fails", go("p3")
        elif pc == "p1":
            if self.PublishLast:
                yield f"{name} put: writes slotItem", go("p2", sl=o)
            else:
                yield f"{name} put: stores FULL early", go("p2", st=2)
        elif pc == "p2":
            done = dict(it=up(s.it, t, 0), rn=up(s.rn, t, s.rn[t] + 1))
            if self.PublishLast:
                yield f"{name} put: stores FULL", go("st", st=2, **done)
            else:
                yield f"{name} put: writes slotItem late", go("st", sl=o, **done)
        elif pc == "p3":
            yield f"{name} putSlow: loads secondState", go("p4" if s.s2 == 0 else "p7")
        elif pc == "p4":
            if s.s2 == 0:
                yield f"{name} putSlow: CAS(EMPTY,WRITING)", go("p5", s2=1)
            else:
                yield f"{name} putSlow: CAS fails", go("p7")
        elif pc == "p5":
            yield f"{name} putSlow: writes secondItem", go("p6", i2=o)
        elif pc == "p6":
            yield (f"{name} putSlow: stores FULL",
                   go("st", s2=2, it=up(s.it, t, 0), rn=up(s.rn, t, s.rn[t] + 1)))
        elif pc == "p7":
            yield f"{name} putSlow: loads overflow", go("p9" if s.ov else "p8")
        elif pc == "p8":
            if s.ov and self.OverflowCas:
                yield f"{name} putSlow: overflow CAS fails, uses winner", go("p9")
            else:
                yield f"{name} putSlow: installs overflow queue", go("p9", ov=True, q=())
        elif pc == "p9":
            yield (f"{name} putSlow: overflow.add(o{o})",
                   go("st", q=s.q + (o,), it=up(s.it, t, 0), rn=up(s.rn, t, s.rn[t] + 1)))

    def gc(self, s):
        if s.gp == 0 and s.nx > 1:
            live = self.held(s) or (self.PoolIsStrong and self.stored(s))
            yield f"GC mark end: o1 {'live' if live else 'dead'}, resurrection blocked", s._replace(gp=1, lv=live)
        elif s.gp == 1:
            yield "GC cleans the WeakRef", s._replace(gp=2, wr=s.wr and s.lv)
        elif s.gp == 2:
            yield "GC unblocks resurrection", s._replace(gp=3)
        elif s.gp == 3:
            yield "GC reclaims dead objects", s._replace(gp=4, fr=not s.lv)

    def reader(self, s):
        if s.nx > 1 and s.wr:
            yield "WeakRef.clear()", s._replace(wr=False)
        if s.nx > 1 and s.rc < 2 and not s.rh:
            blocked = s.gp in (1, 2) and self.WeakLoadChecksMark
            if s.wr and (s.lv or not blocked):
                yield "WeakRef.value -> Some(o1)", s._replace(rc=s.rc + 1, rh=True)
            else:
                yield "WeakRef.value -> None", s._replace(rc=s.rc + 1, nu=True)
        if s.rh:
            yield "reader drops o1", s._replace(rh=False)

    def finished(self, s):
        return (all(s.rn[t] == WORK[s.work][t] for t in (0, 1))
                and (not WORK[s.work][4] or s.gp == 4 and s.rc == 2 and not s.rh))

    def invariants(self):
        owner = ("rs", "ow", "us")
        return {
            "NoDoubleCheckout": lambda s: not (s.pc[0] in owner and s.pc[1] in owner and s.it[0] == s.it[1]),
            "ResetBeforeReuse": lambda s: not any(s.pc[t] == "ow" and s.dt[s.it[t]] for t in (0, 1)),
            "ClearedWeakRefNeverResurrected": lambda s: not (s.rh and (s.nu or s.fr)),
            "NoReclaimedInUse": lambda s: not (s.fr and (self.held(s) or self.stored(s))),
            "NoLostPooledObject": lambda s: all(s.dr[o] or o in (s.sl, s.i2) or o in s.it or o in s.q
                                                for o in range(1, s.nx)),
            "SlotStateMatchesItem": lambda s: ((s.st != 2 or s.sl != 0) and (s.st != 0 or s.sl == 0)
                                               and (s.s2 != 2 or s.i2 != 0) and (s.s2 != 0 or s.i2 == 0)),
        }

    def witnesses(self):
        return {
            "all three tiers hold an object": lambda s: s.st == 2 and s.s2 == 2 and len(s.q) > 0,
            "fast-slot object reused": lambda s: s.work == 0 and s.rn[0] == 1 and s.pc[0] == "ow" and s.it[0] < s.nx - 1,
            "both callers own objects": lambda s: s.pc == ("ow", "ow"),
            "overflow queue creation raced": lambda s: s.pc == ("p8", "p8"),
            "GC clears the WeakRef of a dropped object": lambda s: s.gp == 2 and not s.lv,
            "pooled object survives GC with its WeakRef set": lambda s: s.gp == 4 and s.sl == 1 and s.wr,
            "weak load returns None during the blocked phase": lambda s: s.gp == 1 and s.nu and s.wr,
            "reader holds an object that sits in the pool": lambda s: s.rh and s.sl == 1 and s.st == 2,
        }


# ---------------------------------------------------------------------------
# BufferedStreamCursor
# ---------------------------------------------------------------------------
B = namedtuple("B", "sc wn ob op cl wa bd bs bl ib cp al pc rl ub got ft rf bad on")
OCAP, ICAP, NBYTES, NOPS = 2, 3, 5, 4
RSIZE = {1: 1, 2: 3, 5: 1}  # bytes 1 | 2 3 4 | 5: ASCII, a three-byte rune, ASCII


def put_at(buf, pos, data):
    return tuple(data[j - pos] if pos <= j < pos + len(data) else b for j, b in enumerate(buf))


class BufferedStreamCursor(Model):
    defaults = dict(ResetCursorFirst=True, WriteChecksClosed=True, KeepPartialOnThrow=True,
                    FlushOnClose=True, FlushBeforeRefill=True, SeekSubtractsUnread=True,
                    ReserveFromStart=True, SetLengthClears=True)
    state = B

    def init(self):
        for sc in (0, 1):
            yield B(sc, 1, (0,) * OCAP, 0, False, 0, (0,) * 2, 0, 0, (0,) * ICAP, 0, 0,
                    "idle", 0, (), (), 1, (), False, 0)

    # ---- ByteBuffer ----
    @staticmethod
    def grow(s, need):
        cap = max(len(s.bd) + len(s.bd) // 2, need)
        end = s.bs + s.bl
        return s._replace(bd=tuple(s.bd[j] if j < end else 0 for j in range(cap)))

    def bb_reserve(self, s, n):
        if s.bl >= 0 and len(s.bd) - s.bs - s.bl >= n or s.bl < 0 and len(s.bd) - s.bs >= n:
            return s
        return self.grow(s, (len(s.bd) if s.bl >= 0 or not self.ReserveFromStart else s.bs) + n)

    def bb_write(self, s, data):
        length = max(s.bl, 0)
        pos = s.bs + length
        g = self.bb_reserve(s, len(data)) if len(data) > len(s.bd) - pos else s
        if pos + len(data) > len(g.bd):
            return g._replace(bad=True)
        return g._replace(bd=put_at(g.bd, pos, data), bl=length + len(data))

    @staticmethod
    def bb_data(s, n):
        return s.bd[s.bs:s.bs + n]

    @staticmethod
    def bb_take(s, n):
        return s._replace(bs=s.bs + n, bl=s.bl - n)

    def next(self, s):
        if s.sc == 0:
            if s.pc == "idle":
                yield from self.output(s)
            yield from self.input(s)
        elif s.on < NOPS:
            yield from self.buffer_ops(s)

    # ---- BufferedOutputStream over the ByteBuffer ----
    def flushed(self, s):
        return self.bb_write(s, s.ob[:s.op])._replace(op=0) if s.op > 0 else s

    def output(self, s):
        for n in range(1, 4):
            if s.wn + n - 1 > NBYTES:
                break
            data = tuple(range(s.wn, s.wn + n))
            name = f"write({n}B)"
            after = n if s.cl else 0
            if s.cl and self.WriteChecksClosed:
                continue  # throws, nothing changes
            if n < OCAP and n <= OCAP - s.op:
                yield (name + (" after close: accepted into outBuf" if s.cl else ""),
                       s._replace(ob=put_at(s.ob, s.op, data), op=s.op + n, wn=s.wn + n, wa=s.wa + after))
            elif s.cl:
                continue  # delegates to the closed stream, which throws
            else:
                f = self.flushed(s) if self.FlushBeforeRefill else s._replace(op=0)
                f = f._replace(wn=s.wn + n)
                if n >= OCAP:
                    yield name + " bypasses outBuf", self.bb_write(f, data)
                else:
                    yield name + " flushes, then refills", f._replace(ob=put_at(f.ob, 0, data), op=n)
        if not s.cl:
            yield "flush()", self.flushed(s)
            yield "close()", (self.flushed(s) if self.FlushOnClose else s)._replace(cl=True)

    # ---- BufferedInputStream / StringReader over the same ByteBuffer ----
    @staticmethod
    def amounts(s, room):
        """Results a source may return: 0 at the end, else everything or one byte."""
        full = min(max(s.bl, 0), room)
        return sorted({full, min(full, 1)})

    @staticmethod
    def done(s, data):
        return s._replace(pc="idle", rl=0, ub=(), got=s.got + data)

    def filled(self, s, n):
        """fillInBuf() with an underlying read that returned n."""
        if n == 0:
            return s._replace(al=-1)
        return self.bb_take(s, n)._replace(ib=put_at(s.ib, 0, self.bb_data(s, n)), cp=0, al=n)

    def input(self, s):
        if s.pc == "idle":
            for n in range(1, ICAP + 2):
                if s.al == -1:
                    break  # returns 0
                if n <= s.al:
                    yield (f"read({n}B) from inBuf",
                           self.done(s, s.ib[s.cp:s.cp + n])._replace(cp=s.cp + n, al=s.al - n))
                else:
                    yield f"read({n}B) starts", s._replace(pc="ex" if s.al == 0 and n == ICAP else "lp", rl=n)
            unread = max(s.al, 0) if self.SeekSubtractsUnread else 0
            yield "BufferedInputStream.seek(Current(0))", self.bb_take(s, -unread)._replace(cp=0, al=0)
            if s.al > 0:
                yield from self.rune(s)
            else:
                for n in self.amounts(s, ICAP):
                    f = self.filled(s, n)
                    if n == 0:
                        yield "StringReader.read() -> None", f
                    else:
                        yield f"StringReader.read(): fillInBuf gets {n}B", f._replace(pc="ru")
                if s.ft > 0:
                    yield "StringReader.read(): source read throws", s._replace(ft=0)
        elif s.pc == "ru":
            yield from self.rune(s)
        elif s.pc == "ex":
            for n in self.amounts(s, s.rl):
                data = self.bb_data(s, n)
                if n == 0:
                    yield "exact read: end of stream", self.done(s, ())._replace(al=-1)
                elif n == s.rl:
                    yield f"exact read gets {n}B", self.done(self.bb_take(s, n), data)
                else:
                    yield f"exact read gets {n}B", self.bb_take(s, n)._replace(pc="lp", rl=s.rl - n, ub=data)
            if s.ft > 0:
                yield "source read throws", self.done(s, ())._replace(ft=0)
        elif s.pc == "lp":
            if s.rl == 0:
                yield f"read returns {len(s.ub)}B", self.done(s, s.ub)
            elif s.al > 0:
                n = min(s.al, s.rl)
                yield (f"read copies {n}B from inBuf",
                       s._replace(ub=s.ub + s.ib[s.cp:s.cp + n], cp=s.cp + n, al=s.al - n, rl=s.rl - n))
            else:
                direct = s.rl >= ICAP
                for n in self.amounts(s, s.rl - s.rl % ICAP if direct else ICAP):
                    if n == 0:
                        yield "refill: end of stream", self.done(s, s.ub)._replace(al=-1)
                    elif direct:
                        yield (f"read bypasses inBuf with {n}B",
                               self.bb_take(s, n)._replace(ub=s.ub + self.bb_data(s, n), rl=s.rl - n))
                    else:
                        yield f"fillInBuf gets {n}B", self.filled(s, n)
                if s.ft > 0:
                    keep = s.ub if self.KeepPartialOnThrow else ()
                    yield f"source read throws with {len(s.ub)}B already copied", self.done(s, keep)._replace(ft=0)
        elif s.pc == "en":
            if s.rl <= s.al:
                yield (f"StringReader.read() -> rune of {s.rl}B",
                       self.done(s, s.ib[s.cp:s.cp + s.rl])._replace(cp=s.cp + s.rl, al=s.al - s.rl))
            else:
                yield ("ensureAvailable compacts inBuf",
                       s._replace(pc="er", ib=put_at(s.ib, 0, s.ib[s.cp:s.cp + s.al]),
                                  cp=0 if self.ResetCursorFirst else s.cp))
        elif s.pc == "er":
            for n in self.amounts(s, ICAP - s.al):
                if n == 0:
                    yield "ensureAvailable: source is at its end, throws", self.done(s, ())
                else:
                    yield (f"ensureAvailable gets {n}B",
                           self.bb_take(s, n)._replace(pc="en", ib=put_at(s.ib, s.al, self.bb_data(s, n)),
                                                       cp=0, al=s.al + n))
            if s.ft > 0:
                yield "ensureAvailable: source read throws", self.done(s, ())._replace(ft=0)

    def rune(self, s):
        size = RSIZE.get(s.ib[s.cp], 0)
        if size == 0:
            yield "StringReader.read(): invalid lead byte, throws", s._replace(pc="idle")
        else:
            yield f"StringReader.read(): lead byte needs {size}B", s._replace(pc="en", rl=size)

    # ---- ByteBuffer on its own, against the reference contents rf ----
    def buffer_ops(self, s):
        s1 = s._replace(on=s.on + 1)
        end = s.bs + s.bl
        for n in (1, 2):
            data = (s.on + 1,) * n
            yield (f"ByteBuffer.write({n}B)",
                   self.bb_write(s1, data)._replace(rf=s.rf + (0,) * max(s.bs - end, 0) + data))
        for pos in range(5):
            yield f"ByteBuffer.seek(Begin({pos}))", self.bb_take(s1, pos - s.bs)
        if s.bl > 0:
            n = min(s.bl, 2)
            yield (f"ByteBuffer.read({n}B)",
                   self.bb_take(s1, n)._replace(bad=s.bad or self.bb_data(s, n) != s.rf[s.bs:s.bs + n]))
        for n in (0, 1, 3):
            g = self.grow(s1, n) if n > len(s.bd) else s1
            if self.SetLengthClears:
                g = g._replace(bd=tuple(0 if j >= n else b for j, b in enumerate(g.bd)))
            start = min(s.bs, n)
            yield (f"ByteBuffer.setLength({n})",
                   g._replace(bs=start, bl=n - start, rf=tuple(s.rf[j] if j < len(s.rf) else 0 for j in range(n))))
        yield "ByteBuffer.reserve(2)", self.bb_reserve(s1, 2)
        yield ("ByteBuffer.clear()",
               s1._replace(bd=tuple(0 if j < end else b for j, b in enumerate(s.bd)), bs=0, bl=0, rf=()))

    def finished(self, s):
        return s.sc == 1 and s.on == NOPS

    @staticmethod
    def stream(s):
        unread = s.ib[s.cp:s.cp + s.al] if s.al > 0 else ()
        return s.got + unread + s.bd[s.bs:s.bs + max(s.bl, 0)] + s.ob[:s.op]

    def invariants(self):
        return {
            "CursorBoundsValid": lambda s: (0 <= s.op <= OCAP and 0 <= s.cp <= ICAP and s.al >= -1
                                            and s.cp + max(s.al, 0) <= ICAP
                                            and s.bs >= 0 and 0 <= s.bs + s.bl <= len(s.bd) and not s.bad),
            "ByteStreamLossless": lambda s: s.sc != 0 or s.pc != "idle" or (
                self.stream(s) == tuple(range(1, s.wn)) and not (s.cl and s.op > 0)),
            "ClosedStreamRejectsWrites": lambda s: s.wa == 0,
            "ByteBufferMatchesReference": lambda s: s.sc != 1 or (
                s.bd[:s.bs + s.bl] == s.rf and all(b == 0 for b in s.bd[s.bs + s.bl:])),
        }

    def witnesses(self):
        return {
            "closed stream fully drained in order": lambda s: s.cl and s.got == (1, 2, 3, 4, 5),
            "outBuf full": lambda s: s.op == OCAP,
            "large write bypassed outBuf": lambda s: s.wn == 4 and s.op == 0 and s.bl == 3 and s.ob == (0, 0),
            "rune split across a refill": lambda s: s.pc == "er" and s.al == 2,
            "partial count kept when the source throws": lambda s: s.pc == "idle" and s.ft == 0 and len(s.got) > 0,
            "read bypassed inBuf": lambda s: s.pc == "lp" and len(s.ub) == ICAP and s.ib == (0,) * ICAP,
            "end of stream latched, then source grew": lambda s: s.al == -1 and s.bl > 0,
            "ByteBuffer cursor past the end": lambda s: s.sc == 1 and s.bl < 0 and s.bs > len(s.bd),
            "gap after seek past the end is zero filled": lambda s: s.sc == 1 and 0 in s.rf and s.rf[-1] != 0,
            "ByteBuffer grew": lambda s: len(s.bd) > 2,
        }


# ---------------------------------------------------------------------------
# Lint, source checks and driver
# ---------------------------------------------------------------------------
def strip_comments(tla):
    return re.sub(r"\\\*.*", "", re.sub(r"\(\*.*?\*\)", "", tla, flags=re.S))


def lint(cls):
    mod, errs = cls.__name__, []
    tla_path, cfg_path = HERE / f"{mod}.tla", HERE / f"{mod}.cfg"
    if not tla_path.is_file() or not cfg_path.is_file():
        return [f"missing {mod}.tla/.cfg"]
    tla, cfg = tla_path.read_text(), cfg_path.read_text()
    if not re.search(rf"^-+ MODULE {mod} -+$", tla, re.M) or not re.search(r"^=+$", tla, re.M):
        errs.append("bad module header/footer")
    code = strip_comments(tla)
    for name in re.findall(r"^(?:INIT|NEXT|INVARIANT)\s+(\w+)", cfg, re.M):
        if not re.search(rf"^{name}\s*==", code, re.M):
            errs.append(f"{name} not defined in spec")
    if set(re.findall(r"^INVARIANT\s+(\w+)", cfg, re.M)) != set(cls().invariants()):
        errs.append("cfg invariants differ from python")
    m = re.search(r"^CONSTANTS(.*?)^VARIABLES(.*?)^vars ==(.*)", code, re.M | re.S)
    if not m:
        return errs + ["no CONSTANTS/VARIABLES block"]
    constants = set(re.findall(r"\w+", m.group(1)))
    assigned = {k: v == "TRUE" for k, v in re.findall(r"^\s+(\w+)\s*=\s*(TRUE|FALSE)", cfg, re.M)}
    if constants != set(cls.defaults) or assigned != cls.defaults:
        errs.append("constants or their cfg values differ from python")
    errs += [f"constant {c} never used" for c in sorted(constants) if not re.search(rf"\b{c}\b", m.group(3))]
    fields = set(cls.state._fields)
    init = re.search(r"^Init ==(.*?)\n\n", code, re.M | re.S)
    declared = set(re.findall(r"(\w+) \|->", init.group(1))) if init else set()
    used = {a or b for a, b in re.findall(r"\b[a-z]\.([a-z]\w*)|!\.(\w+)", code)}
    if set(re.findall(r"\w+", m.group(2))) != {"s"} or used != fields or not fields <= declared:
        errs.append(f"state record differs from python: {sorted((used ^ fields) | (fields - declared))}")
    text = re.sub(r'"[^"]*"', "", code)
    for a, b in ("()", "[]", "{}"):
        if text.count(a) != text.count(b):
            errs.append(f"unbalanced {a}{b}")
    if text.count("<<") != text.count(">>"):
        errs.append("unbalanced <<>>")
    if "Head(" in text and "IF Len(s.q) = 0" not in text:
        errs.append("Head without an emptiness guard")
    return errs


def code_of(path):
    text = re.sub(r"/\*.*?\*/", "", path.read_text(), flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def check_anchors(root):
    errs = []
    data = json.loads((HERE / "anchors.json").read_text())
    if data["suite"] != "tla/stdlib_io_ref":
        errs.append("wrong suite name")
    for a in data["anchors"]:
        path = root / a["file"]
        if a["model"] not in ("ObjectPoolWeakRef", "BufferedStreamCursor") or not path.is_file():
            errs.append(f"bad anchor {a['model']} {a['file']}")
            continue
        code = code_of(path)
        errs += [f"{a['file']}: {sym}" for sym in a["symbols"] if not re.search(rf"\b{sym}\b", code)]
    return errs


POOL, IO = "stdlib/libs/std/objectpool/objectpool.cj", "stdlib/libs/std/io/"
# Source fragments each model relies on; drift here means "re-derive the model".
SHAPES = [
    (POOL, "get fast path", r"compareAndSwap\(2, 3\)\) \{\s*let item = shard\.slotItem\s*shard\.slotItem = None\s*state\.store\(0\)"),
    (POOL, "put fast path", r"compareAndSwap\(0, 1\)\) \{\s*shard\.slotItem = Some\(item\)\s*state\.store\(2\)"),
    (POOL, "takeSlow", r"compareAndSwap\(SLOT_FULL, SLOT_READING\)\) \{\s*let item = secondItem\s*secondItem = None\s*state\.store\(SLOT_EMPTY\)"),
    (POOL, "putSlow", r"secondItem = Some\(item\)\s*state\.store\(SLOT_FULL\)"),
    (POOL, "overflow creation", r"overflow\.compareAndSwap\(None, Some\(created\)\)"),
    (POOL, "reset on get", r"func getSlow.*?return resetFn\(object\).*?func get\(\).*?return resetFn\(object\)"),
    ("stdlib/libs/std/ref/weak_ref.cj", "clear", r"func clear\(\): Unit \{\s*_value = None"),
    ("runtime/src/Heap/z/zBarrier.cpp", "blocked weak load", r"blocking_load_barrier_on_weak_slow_path\([^)]*\)\s*\{.*?!page->is_object_strongly_live\(addr\)\) \{\s*return zaddress::null"),
    (IO + "byte_buffer.cj", "reserve past the end", r"checkGrowSize\(this\.start, additional\)"),
    (IO + "byte_buffer.cj", "setLength clears", r"myData\[length\.\.size\]\.fill\(0\)"),
    (IO + "byte_buffer.cj", "seek", r"_length \+= this\.start - pos\s*this\.start = pos"),
    (IO + "buffered_input_stream.cj", "relative seek", r"seek\(Current\(offset - unreadLength\(\)\)\)"),
    (IO + "buffered_input_stream.cj", "bypass size", r"let size = len - len % inBuf\.size"),
    (IO + "buffered_output_stream.cj", "write fast path", r"if \(len < outBufSize && len <= outBufSize - curPos\)"),
    (IO + "buffered_output_stream.cj", "close flushes", r"try \{\s*flush\(\)\s*\} finally \{\s*outputStream\.close\(\)"),
]

CONTROLS = [
    (ObjectPoolWeakRef, "TakeCas", "NoDoubleCheckout", "slot claimed by load then store"),
    (ObjectPoolWeakRef, "PublishLast", "SlotStateMatchesItem", "FULL stored before the item"),
    (ObjectPoolWeakRef, "PublishLast", "NoLostPooledObject", "FULL stored before the item"),
    (ObjectPoolWeakRef, "OverflowCas", "NoLostPooledObject", "overflow queue installed by a plain store"),
    (ObjectPoolWeakRef, "ResetOnGet", "ResetBeforeReuse", "get returns without resetFunc"),
    (ObjectPoolWeakRef, "PoolIsStrong", "NoReclaimedInUse", "pool storage is not a strong root"),
    (ObjectPoolWeakRef, "WeakLoadChecksMark", "ClearedWeakRefNeverResurrected", "weak load ignores liveness while resurrection is blocked"),
    (BufferedStreamCursor, "FlushOnClose", "ByteStreamLossless", "close drops outBuf"),
    (BufferedStreamCursor, "FlushBeforeRefill", "ByteStreamLossless", "write overwrites pending bytes"),
    (BufferedStreamCursor, "SeekSubtractsUnread", "ByteStreamLossless", "relative seek ignores read-ahead"),
    (BufferedStreamCursor, "ReserveFromStart", "CursorBoundsValid", "growth ignores a cursor past the end"),
    (BufferedStreamCursor, "SetLengthClears", "ByteBufferMatchesReference", "truncated bytes reappear in a gap"),
    (BufferedStreamCursor, "ResetCursorFirst", "ByteStreamLossless", "curPos reset only after a successful refill"),
    (BufferedStreamCursor, "KeepPartialOnThrow", "ByteStreamLossless", "copied bytes dropped when the source throws"),
    (BufferedStreamCursor, "WriteChecksClosed", "ClosedStreamRejectsWrites", "write does not look at isClosed"),
    (BufferedStreamCursor, "WriteChecksClosed", "ByteStreamLossless", "write does not look at isClosed"),
]


def body(code, func):
    """Text of one Cangjie function, by brace matching."""
    at = code.find(func)
    if at < 0:
        return ""
    depth, i = 0, code.index("{", at)
    for j in range(i, len(code)):
        depth += {"{": 1, "}": -1}.get(code[j], 0)
        if depth == 0:
            return code[i:j + 1]
    return ""


def head_has(io, constant):
    """True when the source still has the defective form selected by constant = FALSE."""
    if constant == "ResetCursorFirst":
        b = body(code_of(io / "string_reader.cj"), "func ensureAvailable(")
        copy, reset, read = b.find("copyTo("), b.find("curPos = 0"), b.find(".read(")
        return 0 <= copy < read < reset
    if constant == "KeepPartialOnThrow":
        b = body(code_of(io / "buffered_input_stream.cj"), "func read(buffer: Array<Byte>)")
        return "inputStream.read(" in b and "catch" not in b and "finally" not in b
    text = code_of(io / "buffered_output_stream.cj")
    b = body(text, "func write(buffer: Array<Byte>)") + body(text, "func writeByte(")
    return "curPos += len" in b and not re.search(r"closed", b, re.I)


PROBES = [
    ("ResetCursorFirst", "ByteStreamLossless", "string_reader.cj StringReader.ensureAvailable",
     "compaction moves the unread bytes to offset 0 but curPos becomes 0 only after a successful refill. If "
     "0 < curPos < availLen and the refill throws (e.g. SocketTimeoutException) or hits the current end of a source "
     "that later grows, the overlapping copy has destroyed the lead byte: for 'A' E4 B8 the next read sees B8 B8. "
     "Affects read(), runes(), readUntil(). Fix: set curPos = 0 right after copyTo"),
    ("KeepPartialOnThrow", "ByteStreamLossless", "buffered_input_stream.cj BufferedInputStream.read",
     "one read() loops over several source reads; if a later one throws, the bytes already taken from the source or "
     "inBuf are in the caller's array but their count is never returned, so a retry skips them. Needs a source that "
     "throws and can be retried (e.g. a socket read timeout). Fix: return count when count > 0"),
    ("WriteChecksClosed", "ClosedStreamRejectsWrites", "buffered_output_stream.cj BufferedOutputStream.write/writeByte",
     "after close(), a write that fits in outBuf (len < outBuf.size) succeeds silently and the bytes are never "
     "written, because close() is a no-op once isClosed(). Writes that reach the closed stream do throw if that "
     "stream throws. StringWriter has the same behaviour. Fix: check a closed flag set by close()"),
]


def main():
    ap = argparse.ArgumentParser(description="BFS model checker for std.objectpool, std.ref and std.io")
    ap.add_argument("--stdlib", type=Path, default=Path(DEFAULT_STDLIB), help="cangjie-runtime checkout")
    root = ap.parse_args().stdlib
    start = time.time()
    models = (ObjectPoolWeakRef, BufferedStreamCursor)

    print("== 1. Correct protocols (I/O model includes the three fixes)")
    for cls in models:
        t0, model = time.time(), cls()
        r = explore(model)
        if r.broken:
            report("FAIL", cls.__name__, f"{r.broken}: " + " > ".join(r.trace))
            continue
        report("PASS", cls.__name__, f"{r.states} states, {len(model.invariants())} invariants, no deadlock, "
                                     f"{time.time() - t0:.1f}s")
        for w in model.witnesses():
            report("PASS" if w in r.seen else "FAIL", f"  reached: {w}")

    print("== 2. Negative controls")
    for cls, constant, inv, text in CONTROLS:
        r = explore(cls(**{constant: False}), only=(inv,))
        ok = r.broken == inv
        report("PASS" if ok else "FAIL", f"{cls.__name__} {constant}=FALSE",
               f"{text}: {inv} violated in {len(r.trace)} steps" if ok else f"expected {inv}, got {r.broken}")
    for cls in models:
        missing = set(cls.defaults) - {c for k, c, _, _ in CONTROLS if k is cls}
        report("FAIL" if missing else "PASS", f"{cls.__name__} controls cover every constant", ", ".join(missing))

    print("== 3. Source probes")
    if root.is_dir():
        errs = check_anchors(root)
        report("FAIL" if errs else "PASS", "source anchors", "; ".join(errs) or f"all symbols exist in {root}")
        errs = [f"{f}: {n}" for f, n, rx in SHAPES
                if not (root / f).is_file() or not re.search(rx, code_of(root / f), re.S)]
        report("FAIL" if errs else "PASS", "source shapes", "; ".join(errs) or f"{len(SHAPES)} modelled fragments match")
        for constant, inv, where, text in PROBES:
            if not head_has(root / IO, constant):
                report("PASS", where, "source no longer has the modelled defect")
                continue
            r = explore(BufferedStreamCursor(**{constant: False}), only=(inv,))
            if r.broken != inv:
                report("FAIL", where, f"probe expected {inv}, got {r.broken}")
            else:
                report("FIND", where, f"{text}. Shortest trace to {inv} (caps {OCAP}/{ICAP}): " + " > ".join(r.trace))
        code = code_of(root / POOL)
        if not re.search(r"WeakRef|evict", code):
            report("NOTE", "objectpool.cj ObjectPool", "has no WeakRef and no eviction: pooled objects are strongly held "
                   "until the pool dies (documented), so GC never races with get/put on a pooled object")
        report("NOTE", "string_reader.cj readln/readUntil", "text accumulated in a local ByteBuffer is also lost when a "
               "later refill throws (read from the source, not modelled)")
        report("NOTE", "buffered_input_stream.cj BufferedInputStream", "end of stream is latched: read/readByte keep "
               "returning 0/None after the source grows, until seek/reset; StringReader polls again")
    else:
        report("SKIP" if str(root) == DEFAULT_STDLIB else "FAIL", "source probes", f"{root} not found")

    print("== 4. TLA+ / cfg / python consistency")
    for cls in models:
        errs = lint(cls)
        report("FAIL" if errs else "PASS", f"lint {cls.__name__}", "; ".join(errs) or "identifiers and values match")

    print("\nsummary: " + ", ".join(f"{k}={v}" for k, v in results.items()) + f", {time.time() - start:.1f}s")
    return 1 if results["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
