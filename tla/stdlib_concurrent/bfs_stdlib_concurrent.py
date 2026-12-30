#!/usr/bin/env python3
"""Exhaustive BFS mirror of the TLA+ specs in tla/stdlib_concurrent.

usage: bfs_stdlib_concurrent.py [--stdlib DIR]     (pure Python 3, no dependencies)

  ConcurrentHashMapResize  concurrent_hash_map.cj (HNode/Bucket/ConcurrentHashMap)
  NonBlockingQueue         non_blocking_queue.cj  (Block/ConcurrentLinkedQueue)
  StdSyncRwLockBarrier     read_write_lock.cj -> reentrant_read_write_mutex.cj
                           (ReadWriteLockImpl), sync_list.cj, barrier.cj ->
                           sync_counter.cj

Every model uses the same variables and step granularity as its .tla file, so
the distinct-state count printed here equals the one TLC prints.

  PASS  invariants hold / witness reached / negative control caught / lint clean
  FAIL  anything else (exit 1)
  FIND  the CURRENT source has the modelled defect (non-fatal)
  NOTE  documented behaviour that differs from what a caller may assume (non-fatal)

Memory model: every modelled shared access is a Cangjie Atomic* operation
(SeqCst) or is made under a Mutex, so interleaving semantics apply.
"""
import argparse
import json
import re
import sys
import time
from collections import deque, namedtuple
from itertools import combinations_with_replacement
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
    check_deadlock = only is None or "Deadlock" in only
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
        if dead and check_deadlock and not model.final(s):
            return Result(len(parent), "Deadlock", trace(s), seen)
    return Result(len(parent), None, [], seen)


class Model:
    defaults = {}

    def __init__(self, **kw):
        unknown = set(kw) - set(self.defaults)
        if unknown:
            raise ValueError(f"unknown constants {unknown}")
        self.c = {**self.defaults, **kw}

    def __getattr__(self, name):
        if name != "c" and name in self.c:
            return self.c[name]
        raise AttributeError(name)


# --------------------------------------------------------------------------
# 1. ConcurrentHashMapResize
#    t0: predecessor table (one bucket, keys 0 and 1 collide); t1: successor
#    (two buckets, key k lives in bucket k). A bucket is None or a tuple of
#    (key, value). l0/l1 are the per-generation stripe mutexes.
# --------------------------------------------------------------------------
H = namedtuple("H", "head t0 fz t1 pre l0 l1 cur wpc wop wtab went rkey rpc rtab res seen mpc")
SCRIPT = ((("put", 0, 2),), (("rem", 1, 0), ("put", 1, 3)))


def find(lst, k):
    for kk, v in lst or ():
        if kk == k:
            return v
    return 0


def put(lst, k, v):
    if any(e[0] == k for e in lst or ()):
        return tuple((k, v) if e[0] == k else e for e in lst)
    return (lst or ()) + ((k, v),)


class ConcurrentHashMapResize(Model):
    defaults = dict(FreezeTakesLock=True, DropNeedsNoPre=True, MigrateFilters=True,
                    RecheckAfterDetach=True)

    def init(self):
        for t0 in (((0, 1), (1, 1)), ((1, 1),)):
            for rkey in (0, 1):
                yield H(0, t0, False, (None, None), True, 0, (0, 0),
                        (find(t0, 0), find(t0, 1)), ("load", "load"), (0, 0), (0, 0),
                        (None, None), rkey, "start", 0, 0, frozenset(), "pub")

    def migrated(self, s, i):
        if self.MigrateFilters:
            return tuple(e for e in s.t0 if e[0] == i)
        return s.t0

    def next(self, s):
        for w in (0, 1):
            if s.wop[w] < len(SCRIPT[w]):
                yield from self.writer(s, w)
        yield from self.reader(s)
        yield from self.resizer(s)

    def writer(self, s, w):
        kind, k, v = SCRIPT[w][s.wop[w]]
        me, pc, tab = w + 1, s.wpc[w], s.wtab[w]
        who = f"W{me}.{'add' if kind == 'put' else 'remove'}(k{k})"
        go = lambda p: up(s.wpc, w, p)
        if pc == "load":  # curHT = head.load()
            yield f"{who} head.load=T{s.head}", s._replace(wpc=go("fz"), wtab=up(s.wtab, w, s.head))
        elif pc == "fz":  # freezePrevious(index) -> p.freeze(preIndex)
            if tab == 1 and s.t1[k] is None and s.pre:
                if not self.FreezeTakesLock or s.l0 == 0:
                    yield f"{who} freeze T0", s._replace(wpc=go("lock"), fz=True)
            else:
                yield f"{who} no freeze needed", s._replace(wpc=go("lock"))
        elif pc == "lock":  # lockG.lock(index)
            if tab == 0 and s.l0 == 0:
                yield f"{who} lock T0", s._replace(wpc=go("chk"), l0=me)
            elif tab == 1 and s.l1[k] == 0:
                yield f"{who} lock T1[{k}]", s._replace(wpc=go("chk"), l1=up(s.l1, k, me))
        elif pc == "chk":  # freezeFlags[index], then buckets[index].refList()
            if tab == 0 and s.fz:
                yield f"{who} T0 frozen, retry", s._replace(wpc=go("load"), l0=0, wtab=up(s.wtab, w, 0))
            else:
                ent = s.t0 if tab == 0 else s.t1[k]
                nxt = "mig" if ent is None and tab == 1 else "commit"
                yield f"{who} read bucket", s._replace(wpc=go(nxt), went=up(s.went, w, ent))
        elif pc == "mig":  # on-demand buckets[index].migrate(pre bucket)
            if s.pre and s.t0 is not None:
                lst = self.migrated(s, k)
                yield f"{who} migrate T1[{k}]", s._replace(
                    wpc=go("commit"), went=up(s.went, w, lst), t1=up(s.t1, k, lst))
            else:
                yield f"{who} nothing to migrate", s._replace(wpc=go("commit"))
        else:  # commit: copyPutWith / copyRemoveWith store, then unlock
            ent = s.went[w]
            if kind == "put":
                new = put(ent, k, v)
            elif ent is None:
                new = None
            else:
                new = tuple(e for e in ent if e[0] != k)
                drop = tab == 0 or not s.pre or not self.DropNeedsNoPre
                if drop and not new:
                    new = None
            n = s._replace(wpc=go("load"), wop=up(s.wop, w, s.wop[w] + 1), wtab=up(s.wtab, w, 0),
                           went=up(s.went, w, None), cur=up(s.cur, k, v))
            n = (n._replace(t0=new, l0=0) if tab == 0
                 else n._replace(t1=up(s.t1, k, new), l1=up(s.l1, k, 0)))
            if s.rkey == k and s.rpc not in ("start", "done"):
                n = n._replace(seen=s.seen | {v})
            yield f"{who} store T{tab} and unlock", n

    def reader(self, s):
        k, pc = s.rkey, s.rpc
        done = lambda r: s._replace(rpc="done", res=r, rtab=0)
        if pc == "start":  # get(): head.load()
            yield f"R.get(k{k}) head.load=T{s.head}", s._replace(
                rpc="b1", rtab=s.head, seen=frozenset([s.cur[k]]))
        elif pc == "b1":  # buckets[index].refList()
            b = s.t0 if s.rtab == 0 else s.t1[k]
            if b is not None or s.rtab == 0:  # version == 0: definitive miss
                yield "R bucket load", done(find(b, k))
            else:
                yield "R bucket None", s._replace(rpc="pre")
        elif pc == "pre":  # getFromPrevious: pre.load()
            if s.pre:
                yield "R pre.load=T0", s._replace(rpc="old")
            elif self.RecheckAfterDetach:
                yield "R pre.load=None", s._replace(rpc="re")
            else:
                yield "R pre.load=None, report absent", done(0)
        elif pc == "old":
            yield "R read T0 fallback", done(find(s.t0, k))
        elif pc == "re":
            yield "R recheck T1", done(find(s.t1[k], k))

    def resizer(self, s):
        pc = s.mpc
        if pc == "pub":  # head.store(HNode(sz << 1, Some(curHT), ...))
            yield "M publish T1", s._replace(head=1, mpc="fz0")
        elif pc in ("fz0", "fz1"):
            i = int(pc[2])
            if s.t1[i] is None and s.pre:
                if not self.FreezeTakesLock or s.l0 == 0:
                    yield f"M freeze T0 for T1[{i}]", s._replace(fz=True, mpc=f"lk{i}")
            else:
                yield f"M T1[{i}] already migrated", s._replace(mpc=f"lk{i}")
        elif pc in ("lk0", "lk1"):
            i = int(pc[2])
            if s.l1[i] == 0:
                yield f"M lock T1[{i}]", s._replace(l1=up(s.l1, i, 3), mpc=f"cp{i}")
        elif pc in ("cp0", "cp1"):
            i = int(pc[2])
            t1 = s.t1
            if t1[i] is None and s.t0 is not None:
                t1 = up(t1, i, self.migrated(s, i))
            yield f"M migrate T1[{i}] and unlock", s._replace(
                t1=t1, l1=up(s.l1, i, 0), mpc="fz1" if i == 0 else "det")
        elif pc == "det":  # curHT.pre.store(None) by the elected publisher
            yield "M detach pre", s._replace(pre=False, mpc="done")

    def final(self, s):
        return (all(s.wop[w] == len(SCRIPT[w]) for w in (0, 1))
                and s.rpc == "done" and s.mpc == "done")

    @staticmethod
    def lookup(s, k):
        b = s.t0 if s.head == 0 else s.t1[k]
        if s.head == 1 and b is None and s.pre:
            b = s.t0
        return find(b, k)

    @staticmethod
    def no_dup(s):
        a = [e[0] for e in s.t0 or ()]
        b = [e[0] for t in s.t1 for e in t or ()]
        return len(a) == len(set(a)) and len(b) == len(set(b))

    def invariants(self):
        return {
            "NoLostAckedWrite": lambda s: all(self.lookup(s, k) == s.cur[k] for k in (0, 1)),
            "NoDuplicateKey": self.no_dup,
            "ReaderNeverHalfMigrated": lambda s: s.rpc != "done" or s.res in s.seen,
        }

    def witnesses(self):
        return {
            "reader falls back to pre": lambda s: s.rpc == "old",
            "reader rechecks after detach and finds key":
                lambda s: s.rpc == "re" and find(s.t1[s.rkey], s.rkey) != 0,
            "writer still on T0 after T1 is published":
                lambda s: s.head == 1 and any(p == "commit" and t == 0 for p, t in zip(s.wpc, s.wtab)),
            "writer meets frozen T0": lambda s: s.fz and any(
                p == "chk" and t == 0 for p, t in zip(s.wpc, s.wtab)),
            "emptied T1 bucket dropped to None":
                lambda s: not s.pre and s.t1[1] is None and s.cur[1] == 0,
        }


# --------------------------------------------------------------------------
# 2. NonBlockingQueue: linked list of Cap-slot blocks
# --------------------------------------------------------------------------
Q = namedtuple("Q", "work fr re al cm rs nx ex buf sv ppc pn pt pi cpc cn ch ci cc snap tk got fe")
CAP, NBLK = 2, 3
# (adds by P1, adds by P2, removes by C1, removes by C2); Init picks one row.
WORK = ((2, 1, 2, 1), (2, 2, 1, 0))


class NonBlockingQueue(Model):
    defaults = dict(CheckInFlight=True, ReserveCas=True,
                    ExtendCas=True, WaitTail=True)

    def init(self):
        z, empty = (0,) * NBLK, ((0,) * CAP,) * NBLK
        for work in range(len(WORK)):
            yield Q(work, 0, 0, z, z, z, (False,) * NBLK, (False,) * NBLK, empty, empty,
                ("ld", "ld"), (0, 0), (0, 0), (0, 0),
                ("st", "st"), (0, 0), (0, 0), (0, 0), (0, 0), ((0, 0), (0, 0)), (), (), False)

    def next(self, s):
        for p in (0, 1):
            if s.pn[p] < WORK[s.work][p]:
                yield from self.producer(s, p)
        for c in (0, 1):
            if s.cn[c] < WORK[s.work][2 + c]:
                yield from self.consumer(s, c)

    def producer(self, s, p):
        pc, t, item = s.ppc[p], s.pt[p], 10 * (p + 1) + s.pn[p]
        who = f"P{p + 1}.add({item})"
        go = lambda x: up(s.ppc, p, x)
        if pc == "ld":  # tailBlock = rear.load()
            yield f"{who} rear.load=B{s.re}", s._replace(ppc=go("chk"), pt=up(s.pt, p, s.re))
        elif pc == "chk":  # allocated.load() >= BUF_SIZE
            yield f"{who} check allocated", s._replace(ppc=go("ex" if s.al[t] >= CAP else "fa"))
        elif pc == "fa":  # index = allocated.fetchAdd(1)
            i = s.al[t]
            n = s._replace(al=up(s.al, t, i + 1))
            if i >= CAP:
                yield f"{who} block full", n._replace(ppc=go("ex"))
            else:
                yield f"{who} allocate B{t}[{i}]", n._replace(ppc=go("wr"), pi=up(s.pi, p, i))
        elif pc == "wr":  # buffer[index] = element
            i = s.pi[p]
            yield f"{who} write slot", s._replace(
                ppc=go("cm"), buf=up(s.buf, t, up(s.buf[t], i, item)), sv=up(s.sv, t, up(s.sv[t], i, item)))
        elif pc == "cm":  # committed.fetchAdd(1); return true
            yield f"{who} commit", s._replace(ppc=go("ld"), cm=up(s.cm, t, s.cm[t] + 1),
                                              pn=up(s.pn, p, s.pn[p] + 1), pt=up(s.pt, p, 0), pi=up(s.pi, p, 0))
        elif pc == "ex":  # newBlock: isExtended.compareAndSwap(false, true)
            if s.ex[t] and self.ExtendCas:
                yield f"{who} lost isExtended", s._replace(ppc=go("wt"))
            else:
                yield f"{who} won isExtended", s._replace(ppc=go("nx"), ex=up(s.ex, t, True))
        elif pc == "wt":  # spin until next is published
            if s.nx[t]:
                yield f"{who} next published", s._replace(ppc=go("ld"), pt=up(s.pt, p, 0))
        elif pc == "nx":  # tailBlock.next.store(Block(version + 1))
            b, z = t + 1, (0,) * CAP
            yield f"{who} next.store(B{b})", s._replace(
                ppc=go("tl"), nx=up(s.nx, t, True), al=up(s.al, b, 0), cm=up(s.cm, b, 0),
                rs=up(s.rs, b, 0), buf=up(s.buf, b, z))
        elif pc == "tl":  # tail.store(newBlock)
            yield f"{who} rear.store(B{t + 1})", s._replace(ppc=go("ld"), re=t + 1, pt=up(s.pt, p, 0))

    @staticmethod
    def taken_values(s):
        return {s.sv[b][i] for b, i in s.tk}

    def finish(self, s, c, value):
        """remove() returns: None (value 0 from the empty path) or an element."""
        n = s._replace(cpc=up(s.cpc, c, "st"), cn=up(s.cn, c, s.cn[c] + 1), ch=up(s.ch, c, 0),
                       ci=up(s.ci, c, 0), cc=up(s.cc, c, 0), snap=up(s.snap, c, (0, 0)))
        if value is not None:
            return n._replace(got=s.got + (value,))
        acked = {10 * (p + 1) + j for p in (0, 1) for j in range(s.snap[c][p])}
        return n._replace(fe=s.fe or not acked <= self.taken_values(s))

    def consumer(self, s, c):
        pc, h, i = s.cpc[c], s.ch[c], s.ci[c]
        who = f"C{c + 1}.remove()"
        go = lambda x: up(s.cpc, c, x)
        if pc in ("st", "ld"):  # headBlock = front.load()
            yield f"{who} front.load=B{s.fr}", s._replace(
                cpc=go("rs"), ch=up(s.ch, c, s.fr), snap=up(s.snap, c, s.pn) if pc == "st" else s.snap)
        elif pc == "rs":  # index = reserved.load()
            j = s.rs[h]
            yield f"{who} reserved={j}", s._replace(cpc=go("nb" if j >= CAP else "cm"),
                                                    ci=up(s.ci, c, 0 if j >= CAP else j))
        elif pc == "cm":  # currentCommitted = committed.load()
            x = s.cm[h]
            full = x == CAP or not self.CheckInFlight
            if full and x == i:
                yield f"{who} empty", self.finish(s, c, None)
            else:
                yield f"{who} committed={x}", s._replace(cpc=go("cas" if full else "al"), cc=up(s.cc, c, x))
        elif pc == "al":  # committed != allocated -> retry; index == committed -> NoEntry
            if s.cc[c] != s.al[h]:
                yield f"{who} in-flight sender, retry", s._replace(
                    cpc=go("rs"), ci=up(s.ci, c, 0), cc=up(s.cc, c, 0))
            elif s.cc[c] == i:
                yield f"{who} empty", self.finish(s, c, None)
            else:
                yield f"{who} settled", s._replace(cpc=go("cas"))
        elif pc == "cas":  # reserved.compareAndSwap(index, index + 1)
            if s.rs[h] == i or not self.ReserveCas:
                yield f"{who} reserve B{h}[{i}]", s._replace(
                    cpc=go("tk"), rs=up(s.rs, h, i + 1), tk=s.tk + ((h, i),), cc=up(s.cc, c, 0))
            else:
                yield f"{who} reserve lost", s._replace(cpc=go("rs"), ci=up(s.ci, c, 0), cc=up(s.cc, c, 0))
        elif pc == "tk":  # takeSlot: read, then clear
            v = s.buf[h][i]
            yield f"{who} returns {v}", self.finish(s, c, v)._replace(buf=up(s.buf, h, up(s.buf[h], i, 0)))
        elif pc == "nb":  # nextBlock: head.load() !== headBlock
            yield f"{who} block done", s._replace(cpc=go("ld" if s.fr != h else "nn"))
        elif pc == "nn":  # headBlock.next.load()
            if s.nx[h]:
                yield f"{who} next is Some", s._replace(cpc=go("sp" if self.WaitTail else "hd"))
            else:
                yield f"{who} no next block", self.finish(s, c, None)
        elif pc == "sp":  # while (refEq(headBlock, tail.load())) {}
            if s.re != h:
                yield f"{who} tail moved", s._replace(cpc=go("hd"))
        elif pc == "hd":  # head.compareAndSwap(headBlock, next)
            yield f"{who} front.CAS", s._replace(cpc=go("ld"), fr=h + 1 if s.fr == h else s.fr)

    def final(self, s):
        return s.pn + s.cn == WORK[s.work]

    @staticmethod
    def fifo(s):
        if any(slot != (n // CAP, n % CAP) for n, slot in enumerate(s.tk)):
            return False
        vals = [v for b in s.sv for v in b]
        for p in (1, 2):
            mine = [v for v in vals if v // 10 == p]
            if mine != sorted(mine):
                return False
        return True

    @staticmethod
    def no_lost(s):
        pending = {s.sv[s.ch[c]][s.ci[c]] for c in (0, 1) if s.cpc[c] == "tk"}
        taken = set(s.tk)
        for p in (0, 1):
            for j in range(s.pn[p]):
                item = 10 * (p + 1) + j
                live = any(s.buf[b][i] == item and b >= s.fr and i >= s.rs[b] and (b, i) not in taken
                           for b in range(NBLK) for i in range(CAP))
                if not (live or item in s.got or item in pending):
                    return False
        return True

    def invariants(self):
        return {
            "FifoOrder": self.fifo,
            "NoLostElement": self.no_lost,
            "NoDuplicateDequeue": lambda s: len(set(s.tk)) == len(s.tk) and len(set(s.got)) == len(s.got),
            "NoUnwrittenDequeue": lambda s: 0 not in s.got,
            "TailNotBehindHead": lambda s: s.re >= s.fr,
            "NoFalseEmpty": lambda s: not s.fe,
        }

    def witnesses(self):
        return {
            "all elements dequeued across two blocks": lambda s: len(s.got) == 3 and s.fr == 1,
            "consumer retries on in-flight sender": lambda s: any(
                s.cpc[c] == "al" and s.cc[c] != s.al[s.ch[c]] for c in (0, 1)),
            "consumer waits for rear to leave the block": lambda s: any(
                s.cpc[c] == "sp" and s.re == s.ch[c] for c in (0, 1)),
            "producer loses isExtended race": lambda s: "wt" in s.ppc,
            "reservation CAS lost": lambda s: any(
                s.cpc[c] == "cas" and s.rs[s.ch[c]] != s.ci[c] for c in (0, 1)),
        }


# --------------------------------------------------------------------------
# 3. StdSyncRwLockBarrier: Init picks either the RW lock or the barrier, so the
#    state space is the sum of both. Roles: R read, W write, D write+downgrade,
#    U read then attempt an upgrade, B barrier party.
# --------------------------------------------------------------------------
S = namedtuple("S", "mode fair role pc kind ns sh wc ww rd wr lst hw mu bc arr psd")
LIST_OF = {"Rwc": 0, "Rww": 0, "Wwc": 1, "Wsc": 1, "Bbc": 2}
RESUME = {"Rwc": "rl", "Rww": "rl", "Wwc": "wl", "Wsc": "wd", "Bbc": "bp"}
NOTIFY_LIST = {"allR": 0, "oneW": 1, "oneWR": 1, "allB": 2}
NT = 3


class StdSyncRwLockBarrier(Model):
    defaults = dict(Rounds=1, RecheckUnderLock=True, FairNotifiesWriter=True,
                    LastReaderNotifies=True, LastArrivalNotifies=True, ReaderCas=True,
                    UpgradeRejected=True)

    def init(self):
        z = (0,) * NT
        blank = dict(kind=("",) * NT, ns=((),) * NT, sh=0, wc=0, ww=0, rd=z, wr=z,
                     lst=((), (), ()), hw=(False,) * 3, mu=(0,) * 3, arr=z, psd=z)
        for fair in (False, True):
            for role in combinations_with_replacement("RWDU", NT):
                yield S(mode="rw", fair=fair, role=role, bc=0,
                        pc=tuple("rl" if r in "RU" else "wl" for r in role), **blank)
        yield S(mode="bar", fair=False, role=("B",) * NT, bc=NT, pc=("dec",) * NT, **blank)

    @staticmethod
    def pred(s, kind):
        return {"Rwc": s.wc, "Rww": s.ww, "Wwc": s.wc, "Wsc": s.sh, "Bbc": s.bc}[kind] > 0

    def next(self, s):
        for t in range(NT):
            for label, n in self.step(s, t):
                yield f"T{t + 1}({s.role[t]}) {label}", n

    def notify_or_go(self, s, t, ns):
        """Start the queued notifications, or continue past the release."""
        if ns:
            return s._replace(ns=up(s.ns, t, ns), pc=up(s.pc, t, "n1"))
        s = s._replace(ns=up(s.ns, t, ()))
        if s.mode == "bar":
            return s._replace(kind=up(s.kind, t, "Bbc"), pc=up(s.pc, t, "wp"))
        return s._replace(pc=up(s.pc, t, "ru" if s.rd[t] else "dn"))

    def finish_notify(self, s, t, notified):
        op, rest = s.ns[t][0], s.ns[t][1:]
        if op == "oneWR" and not notified:  # if (!writerSyncList.notifyOne()) readers.notifyAll()
            rest = ("allR",)
        return self.notify_or_go(s, t, rest)

    def step(self, s, t):
        pc = s.pc[t]
        go = lambda x: up(s.pc, t, x)
        wait = lambda k: dict(kind=up(s.kind, t, k), pc=go("wp"))
        if pc == "rl":  # readLock loop: state.load(), waitingWriters.load()
            if s.wc > 0:
                yield "readLock sees writer", s._replace(**wait("Rwc"))
            elif s.fair and s.ww > 0:
                yield "readLock yields to waiting writer", s._replace(**wait("Rww"))
            else:
                yield "readLock state free", s._replace(pc=go("rc"))
        elif pc == "rc":  # state.compareAndSwap(currState, currState + SHARE_UNIT)
            if s.wc == 0 or not self.ReaderCas:
                yield "read acquired", s._replace(pc=go("rh"), sh=s.sh + 1, rd=up(s.rd, t, 1))
            else:
                yield "read CAS lost", s._replace(pc=go("rl"))
        elif pc == "rh":
            if s.role[t] == "U" and not self.UpgradeRejected:
                yield "upgrade: writeLock while reading", s._replace(pc=go("wl"))
            else:
                yield "reading", s._replace(pc=go("ru"))
        elif pc == "ru":  # readUnlock
            n = s._replace(sh=s.sh - 1, rd=up(s.rd, t, 0))
            last = s.sh == 1 and s.wc == 0
            yield "readUnlock", self.notify_or_go(
                n, t, ("oneW",) if last and self.LastReaderNotifies else ())
        elif pc == "wl":  # writeLock loop: state.load()
            if s.wc > 0:
                yield "writeLock sees writer", s._replace(**wait("Wwc"))
            elif s.sh > 0:
                yield "writeLock sees readers, waitingWriters++", s._replace(ww=s.ww + 1, **wait("Wsc"))
            else:
                yield "writeLock state free", s._replace(pc=go("wx"))
        elif pc == "wx":  # state.compareAndSwap(0, WRITE_UNIT)
            if s.sh == 0 and s.wc == 0:
                yield "write acquired", s._replace(pc=go("wh"), wc=1, wr=up(s.wr, t, 1))
            else:
                yield "write CAS lost", s._replace(pc=go("wl"))
        elif pc == "wd":
            yield "waitingWriters--", s._replace(pc=go("wl"), ww=s.ww - 1)
        elif pc == "wh":
            if s.role[t] == "D":
                yield "readLock while writing", s._replace(pc=go("wu"), sh=s.sh + 1, rd=up(s.rd, t, 1))
            else:
                yield "writing", s._replace(pc=go("wu"))
        elif pc == "wu":  # writeUnlock
            n = s._replace(wc=0, wr=up(s.wr, t, 0))
            if s.sh > 0:
                ns = ("allR",)
            elif s.fair:
                ns = ("allR", "oneW") if self.FairNotifiesWriter else ("allR",)
            else:
                ns = ("oneWR",)
            yield "writeUnlock", self.notify_or_go(n, t, ns)
        elif pc == "n1":  # notifyOne/notifyAll: if (!hasWaiters.load()) return false
            op = s.ns[t][0]
            if s.hw[NOTIFY_LIST[op]]:
                yield f"{op} hasWaiters", s._replace(pc=go("n2"))
            else:
                yield f"{op} no waiters", self.finish_notify(s, t, False)
        elif pc == "n2":  # synchronized(m): unlink and latch NotifyOnce
            op = s.ns[t][0]
            q = NOTIFY_LIST[op]
            if s.mu[q] == 0:
                woken = s.lst[q] if op.startswith("all") else s.lst[q][:1]
                rest = s.lst[q][len(woken):]
                pcs, kinds = s.pc, s.kind
                for u in woken:
                    pcs, kinds = up(pcs, u, RESUME[kinds[u]]), up(kinds, u, "")
                n = s._replace(pc=pcs, kind=kinds, lst=up(s.lst, q, rest), hw=up(s.hw, q, bool(rest)))
                yield f"{op} wakes {[u + 1 for u in woken]}", self.finish_notify(n, t, bool(woken))
        elif pc in ("wp", "wm", "wq"):
            k = s.kind[t]
            q = LIST_OF[k]
            back = dict(pc=go(RESUME[k]), kind=up(s.kind, t, ""))
            if pc == "wp":  # waitIf: unlocked pred()
                yield ("waitIf pred true", s._replace(pc=go("wm"))) if self.pred(s, k) else (
                    "waitIf pred false", s._replace(**back))
            elif pc == "wm":  # m.lock(); hasWaiters.store(true)
                if s.mu[q] == 0:
                    yield "waitIf hasWaiters=true", s._replace(
                        pc=go("wq"), mu=up(s.mu, q, t + 1), hw=up(s.hw, q, True))
            elif self.RecheckUnderLock and not self.pred(s, k):
                yield "waitIf recheck false", s._replace(
                    mu=up(s.mu, q, 0), hw=up(s.hw, q, bool(s.lst[q])), **back)
            else:  # addWaiter (LIFO), unlock m, park on NotifyOnce
                yield "parks", s._replace(pc=go("pk"), mu=up(s.mu, q, 0),
                                          lst=up(s.lst, q, (t,) + s.lst[q]))
        elif pc == "dec":  # SyncCounter.dec()
            n = s._replace(arr=up(s.arr, t, s.arr[t] + 1), bc=max(s.bc - 1, 0))
            yield f"Barrier.wait dec to {n.bc}", self.notify_or_go(
                n, t, ("allB",) if s.bc == 1 and self.LastArrivalNotifies else ())
        elif pc == "bp":
            yield "passes barrier", s._replace(
                psd=up(s.psd, t, s.psd[t] + 1), pc=go("dec" if s.psd[t] + 1 < self.Rounds else "dn"))

    def final(self, s):
        return all(p == "dn" for p in s.pc)

    def invariants(self):
        return {
            "MutualExclusion": lambda s: sum(s.wr) <= 1 and all(
                not (s.wr[t] and s.rd[u]) for t in range(NT) for u in range(NT) if u != t),
            "StateWordConsistent": lambda s: s.sh == sum(s.rd) and s.wc == sum(s.wr),
            "NoLostWakeup": lambda s: "pk" not in s.pc or any(p not in ("pk", "dn") for p in s.pc),
            "SyncListCoherent": lambda s: all(s.hw[q] or not s.lst[q] for q in range(3)),
            "BarrierNoPhaseLeak": lambda s: max(s.psd) <= min(s.arr),
        }

    def witnesses(self):
        return {
            "two readers share the lock": lambda s: sum(s.rd) >= 2,
            "writer parked behind readers": lambda s: any(
                p == "pk" and k == "Wsc" for p, k in zip(s.pc, s.kind)),
            "fair reader parked behind waiting writer": lambda s: any(
                p == "pk" and k == "Rww" for p, k in zip(s.pc, s.kind)),
            "downgrade holds read after writeUnlock": lambda s: any(
                s.role[t] == "D" and s.rd[t] and not s.wr[t] for t in range(NT)),
            "all parties pass the barrier": lambda s: s.mode == "bar" and min(s.psd) == 1,
            "recheck under m prevents a sleep": lambda s: any(
                s.pc[t] == "wq" and not self.pred(s, s.kind[t]) for t in range(NT)),
        }


# --------------------------------------------------------------------------
# 4. Probe: ConcurrentHashMap.counts is updated after the stripe is unlocked
# --------------------------------------------------------------------------
C = namedtuple("C", "present count add rem")


class SizeCounterProbe(Model):
    """T1.add(k) and T2.remove(k) on an absent key; Resident other keys stay in the map."""
    defaults = dict(Resident=0, CountUnderLock=False)

    def init(self):
        yield C(False, self.Resident, "store", "store")

    def next(self, s):
        d = 1 if self.CountUnderLock else 0
        if s.add == "store":
            yield "T1.add(k): store bucket, unlock stripe", s._replace(
                present=True, add="done" if d else "count", count=s.count + d)
        elif s.add == "count":
            yield "T1.add(k): counts.fetchAdd(1)", s._replace(add="done", count=s.count + 1)
        if s.rem == "store":
            if s.present:
                yield "T2.remove(k): store bucket, unlock stripe", s._replace(
                    present=False, rem="done" if d else "count", count=s.count - d)
            else:
                yield "T2.remove(k): absent", s._replace(rem="done")
        elif s.rem == "count":
            yield "T2.remove(k): counts.fetchSub(1)", s._replace(rem="done", count=s.count - 1)

    def final(self, s):
        return s.add == s.rem == "done"

    def invariants(self):
        return {"SizeNonNegative": lambda s: s.count >= 0,
                "IsEmptySound": lambda s: self.Resident == 0 or s.count != 0}

    def witnesses(self):
        return {}


# --------------------------------------------------------------------------
# Lint and driver
# --------------------------------------------------------------------------
def lint(cls):
    mod, errs = cls.__name__, []
    tla_path, cfg_path = HERE / f"{mod}.tla", HERE / f"{mod}.cfg"
    if not tla_path.is_file() or not cfg_path.is_file():
        return [f"missing {mod}.tla/.cfg"]
    tla, cfg = tla_path.read_text(), cfg_path.read_text()
    if not re.search(rf"^-+ MODULE {mod} -+$", tla, re.M) or not re.search(r"^=+$", tla, re.M):
        errs.append("bad module header/footer")
    names = re.findall(r"^(?:INIT|NEXT|INVARIANT)\s+(\w+)", cfg, re.M)
    for name in names:
        if not re.search(rf"^{name}\s*==", tla, re.M):
            errs.append(f"{name} not defined in spec")
    if set(re.findall(r"^INVARIANT\s+(\w+)", cfg, re.M)) != set(cls().invariants()):
        errs.append("cfg invariants differ from python")
    m = re.search(r"^CONSTANTS(.*?)^VARIABLES(.*?)^vars ==", tla, re.M | re.S)
    if not m:
        return errs + ["no CONSTANTS/VARIABLES block"]
    strip = lambda text: set(re.findall(r"\w+", re.sub(r"\\\*.*", "", text)))
    values = {"TRUE": True, "FALSE": False}
    assigned = {k: values.get(v, v) for k, v in re.findall(r"^\s+(\w+)\s*=\s*(\w+)", cfg, re.M)}
    assigned = {k: int(v) if isinstance(v, str) else v for k, v in assigned.items()}
    if strip(m.group(1)) != set(cls.defaults):
        errs.append("spec constants differ from python")
    if assigned != cls.defaults:
        errs.append("cfg constant values differ from python defaults")
    fields = {"ConcurrentHashMapResize": H, "NonBlockingQueue": Q, "StdSyncRwLockBarrier": S}[mod]._fields
    used = set(re.findall(r"(?:\bst?|!)\.(\w+)", re.sub(r"\\\*.*", "", tla)))
    declared = set(re.findall(r"(\w+)\s*\|->", tla))
    if strip(m.group(2)) != {"s"} or used != set(fields) or not set(fields) <= declared:
        errs.append("spec state record differs from python state: "
                    f"{sorted((used ^ set(fields)) | (set(fields) - declared))}")
    return errs


def code_of(path):
    text = re.sub(r"/\*.*?\*/", "", path.read_text(), flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def check_anchors(stdlib):
    errs = []
    for a in json.loads((HERE / "anchors.json").read_text())["anchors"]:
        path = stdlib / a["file"]
        if not path.is_file():
            errs.append(f"missing {a['file']}")
            continue
        code = code_of(path)
        errs += [f"{a['file']}: {sym}" for sym in a["symbols"] if not re.search(rf"\b{sym}\b", code)]
    return errs


# Ordered source fragments each model relies on; drift here means "re-derive the model".
SHAPES = [
    ("concurrent_hash_map.cj", "freeze", r"lockG\.lock\(index\)\s*freezeFlags\[index\] = true\s*lockG\.unlock"),
    ("concurrent_hash_map.cj", "allowDrop", r"let allowDrop = curHT\.pre\.load\(\)\.isNone\(\)"),
    ("concurrent_hash_map.cj", "detach before publish", r"curHT\.pre\.store\(None.*?head\.store\(HNode"),
    ("non_blocking_queue.cj", "in-flight check", r"currentCommitted != allocated\.load\(\)"),
    ("non_blocking_queue.cj", "publish next then rear", r"tailBlock\.next\.store\(newBlock\)\s*tail\.store\(newBlock\)"),
    ("non_blocking_queue.cj", "wait for rear", r"while \(refEq\(headBlock, tail\.load\(\)\)\)"),
    ("sync_list.cj", "publish then recheck", r"hasWaiters\.store\(true\)\s*if \(!pred\(\)\)"),
    ("reentrant_read_write_mutex.cj", "fair release",
     r"if \(isFair\) \{\s*readerSyncList\.notifyAll\(\)\s*writerSyncList\.notifyOne\(\)"),
    ("sync_counter.cj", "zero is terminal", r"if \(cur <= 0\) \{\s*return"),
    ("barrier.cj", "wait", r"syncCounter\.dec\(\)\s*syncCounter\.waitUntilZero"),
]


def check_shapes(stdlib):
    std, errs = stdlib / "stdlib/libs/std", []
    for name, what, rx in SHAPES:
        path = std / ("collection/concurrent" if "hash" in name or "queue" in name else "sync") / name
        if not path.is_file() or not re.search(rx, code_of(path), re.S):
            errs.append(f"{name}: {what}")
    return errs


CONTROLS = [
    (ConcurrentHashMapResize, dict(FreezeTakesLock=False), "NoLostAckedWrite", "freeze without the old stripe lock"),
    (ConcurrentHashMapResize, dict(DropNeedsNoPre=False), "NoLostAckedWrite", "emptied bucket dropped while pre is set"),
    (ConcurrentHashMapResize, dict(MigrateFilters=False), "NoDuplicateKey", "migrate ignores the bucket mask"),
    (ConcurrentHashMapResize, dict(RecheckAfterDetach=False), "ReaderNeverHalfMigrated", "no recheck after pre detaches"),
    (NonBlockingQueue, dict(CheckInFlight=False), "NoUnwrittenDequeue", "pop ignores in-flight senders"),
    (NonBlockingQueue, dict(ReserveCas=False), "NoDuplicateDequeue", "reserved advanced by a plain store"),
    (NonBlockingQueue, dict(ReserveCas=False), "FifoOrder", "reserved advanced by a plain store"),
    (NonBlockingQueue, dict(ExtendCas=False), "NoLostElement", "two producers both extend a block"),
    (NonBlockingQueue, dict(WaitTail=False), "TailNotBehindHead", "front advances before rear"),
    (StdSyncRwLockBarrier, dict(ReaderCas=False), "MutualExclusion", "reader increments without CAS"),
    (StdSyncRwLockBarrier, dict(RecheckUnderLock=False), "NoLostWakeup", "waitIf parks without a recheck"),
    (StdSyncRwLockBarrier, dict(FairNotifiesWriter=False), "NoLostWakeup", "fair writeUnlock skips the writer"),
    (StdSyncRwLockBarrier, dict(LastReaderNotifies=False), "NoLostWakeup", "last reader does not notify"),
    (StdSyncRwLockBarrier, dict(UpgradeRejected=False), "NoLostWakeup", "read-to-write upgrade is allowed to wait"),
    (StdSyncRwLockBarrier, dict(LastArrivalNotifies=False), "NoLostWakeup", "last barrier arrival does not notify"),
    (StdSyncRwLockBarrier, dict(Rounds=2), "BarrierNoPhaseLeak", "one-shot counter reused for a second phase"),
]


def main():
    ap = argparse.ArgumentParser(description="BFS model checker for std concurrent collections and sync")
    ap.add_argument("--stdlib", type=Path, default=Path(DEFAULT_STDLIB), help="cangjie-runtime checkout")
    stdlib = ap.parse_args().stdlib
    start = time.time()
    models = (ConcurrentHashMapResize, NonBlockingQueue, StdSyncRwLockBarrier)

    print("== 1. Protocols as written in the source")
    for cls in models:
        t0, model = time.time(), cls()
        r = explore(model)
        if r.broken:
            report("FAIL", cls.__name__, f"{r.broken}: " + " > ".join(r.trace))
            continue
        report("PASS", cls.__name__, f"{r.states} states, {len(model.invariants())} invariants, "
                                     f"no deadlock, {time.time() - t0:.1f}s")
        for w in model.witnesses():
            report("PASS" if w in r.seen else "FAIL", f"  reached: {w}")

    print("== 2. Negative controls")
    for cls, change, inv, text in CONTROLS:
        r = explore(cls(**change), only=(inv,))
        flags = ", ".join(f"{k}={v}" for k, v in change.items())
        if r.broken == inv:
            report("PASS", f"{cls.__name__} {flags}", f"{text}: {inv} violated in {len(r.trace)} steps")
        else:
            report("FAIL", f"{cls.__name__} {flags}", f"expected {inv}, got {r.broken}")

    print("== 3. Source probes")
    if stdlib.is_dir():
        errs = check_anchors(stdlib)
        report("FAIL" if errs else "PASS", "source anchors", "; ".join(errs) or f"all symbols exist in {stdlib}")
        errs = check_shapes(stdlib)
        report("FAIL" if errs else "PASS", "source shapes", "; ".join(errs) or f"{len(SHAPES)} modelled fragments match")
        chm = stdlib / "stdlib/libs/std/collection/concurrent/concurrent_hash_map.cj"
        code = code_of(chm) if chm.is_file() else ""
        late_count = re.search(r"func putInternal.*?lockG\.unlock\(index\).*?countInc\(ret, hash\)", code, re.S)
        raw_sum = re.search(r"cnt \+= counts\[i\]\.load\(\)\s*\}\s*return cnt\b", code)
        for resident, inv, text in (
                (0, "SizeNonNegative", "ConcurrentHashMap.size returns -1"),
                (1, "IsEmptySound", "ConcurrentHashMap.isEmpty() returns true while an untouched key is present")):
            r = explore(SizeCounterProbe(Resident=resident), only=(inv,))
            ok = explore(SizeCounterProbe(Resident=resident, CountUnderLock=True), only=(inv,))
            if r.broken != inv or ok.broken:
                report("FAIL", f"size probe {inv}", f"got {r.broken}, counting under the lock got {ok.broken}")
            elif late_count and raw_sum:
                report("FIND", "concurrent_hash_map.cj putInternal/removeInternal/size",
                       f"{text}, because counts[] is updated after the stripe is unlocked: "
                       + " > ".join(r.trace) + " > T3 reads size")
            else:
                report("PASS", f"size probe {inv}", "source no longer has the late counter update")
    else:
        report("SKIP" if str(stdlib) == DEFAULT_STDLIB else "FAIL", "source probes", f"{stdlib} not found")
    r = explore(StdSyncRwLockBarrier(Rounds=2), only=("BarrierNoPhaseLeak",))
    report("NOTE", "barrier.cj Barrier.wait", "one-shot, not cyclic: SyncCounter never resets, so a reused "
           "Barrier does not block (the doc comment says a zero count has no effect): " + " > ".join(r.trace[-4:]))

    print("== 4. TLA+ / cfg / python consistency")
    for cls in models:
        errs = lint(cls)
        report("FAIL" if errs else "PASS", f"lint {cls.__name__}", "; ".join(errs) or "identifiers and values agree")

    print("== " + ", ".join(f"{v} {k}" for k, v in results.items()) + f" in {time.time() - start:.1f}s")
    return 1 if results["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
