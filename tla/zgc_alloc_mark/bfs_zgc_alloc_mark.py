#!/usr/bin/env python3
"""Exhaustive BFS for the ZGC page allocator and mark termination protocols.

Mirrors ZgcPageAllocator.tla and ZgcMarkTermination.tla: action labels,
constants and invariant names are the TLA+ identifiers, enforced by
check_specs().  Standard library only.

  FIXED    intended protocol; every invariant holds and every witness is hit.
  CONTROL  one guard removed; the named invariant must be violated.
  FIND     one constant set to what the runtime source really does. The result
           is printed as [FIND] and never changes the exit code.

Bounds are small (3 granules, 2 allocators; 4 objects, 2 workers, 1 mutator)
and memory is sequentially consistent, so a pass is not a proof of the real
code: weak-memory ordering and larger configurations are out of scope.
"""
import argparse
import json
import os
import re
import sys
import time
from collections import deque, namedtuple
from itertools import combinations

HERE = os.path.dirname(os.path.abspath(__file__))
MAX_STATES = 3000000


def put(t, i, v):
    return t[:i] + (v,) + t[i + 1:]


# --- ZgcPageAllocator ------------------------------------------------------

PA = namedtuple("PA", "gran table dst dstart dsize used cached cap "
                      "apc ast asz ad ak fpc fd fs fz fk opc og od oref")


class PageAllocator:
    NAME = "ZgcPageAllocator"
    FIXED = dict(NumGranules=3, NumDescs=3, MaxCap=3, LockedTake=True, UnmapFirst=True,
                 LiveGuard=True, Rollback=True, WalkerExcluded=True)
    INVARIANTS = ("TypeOK", "NoOverlap", "NoFreeWhileReferenced", "GranuleConservation",
                  "NoStaleDescriptorRead")
    WITNESSES = {"CacheHit", "Harvest", "CommitFailure", "MultiGranulePage", "ConcurrentAlloc",
                 "ReaderDeref", "WalkerRead", "AllocDuringFree"}
    CONTROLS = [
        ("cache take without ZH_ALLOC_LOCK", dict(LockedTake=False), "NoOverlap"),
        ("cache extent before page-table remove", dict(UnmapFirst=False), "NoFreeWhileReferenced"),
        ("free a page a barrier still references", dict(LiveGuard=False), "NoFreeWhileReferenced"),
        ("commit failure omits the vmem reinsert", dict(Rollback=False), "GranuleConservation"),
    ]
    FINDINGS = [
        ("z_mcc_runtime.cj zMccDumpCJHeapData walks the page table with no lock or pause",
         dict(WalkerExcluded=False), "NoStaleDescriptorRead"),
    ]

    @staticmethod
    def init(c):
        n, m = c["NumGranules"], c["NumDescs"]
        return [PA(("free",) * n, (0,) * n, ("free",) * m, (n,) * m, (0,) * m, 0, 0, 0,
                   ("idle",) * 2, (0,) * 2, (0,) * 2, (0,) * 2, (0,) * 2,
                   "idle", 0, 0, 0, 0, "idle", 0, 0, 0)]

    @staticmethod
    def next(s, c):
        n = c["NumGranules"]
        G = range(n)
        cachedset = {g for g in G if s.gran[g] == "cached"}
        freeset = {g for g in G if s.gran[g] == "free"}
        freed = [d for d in range(len(s.dst)) if s.dst[d] == "free"]

        def fits(z, pool):
            return [a for a in range(n - z + 1) if all(g in pool for g in range(a, a + z))]

        def reserve(p, a, z, harvested, pc):
            """zExtentRemove + zDescAlloc + ZH_USED, one ZH_ALLOC_LOCK section."""
            d = freed[0]
            gran = tuple("used" if a <= g < a + z else "free" if g in harvested else s.gran[g]
                         for g in G)
            return s._replace(gran=gran, dst=put(s.dst, d, "resv"), dstart=put(s.dstart, d, a),
                              dsize=put(s.dsize, d, z), used=s.used + z, apc=put(s.apc, p, pc),
                              ast=put(s.ast, p, a), asz=put(s.asz, p, z), ad=put(s.ad, p, d + 1))

        def idle(t, p):
            return t._replace(apc=put(t.apc, p, "idle"), ast=put(t.ast, p, 0),
                              asz=put(t.asz, p, 0), ad=put(t.ad, p, 0), ak=put(t.ak, p, 0))

        for p in range(2):
            pc, a, z, d, k = s.apc[p], s.ast[p], s.asz[p], s.ad[p] - 1, s.ak[p]
            if pc == "idle" and freed:
                for z in (1, 2):
                    hits = fits(z, cachedset)
                    for a in hits:
                        if c["LockedTake"]:
                            t = reserve(p, a, z, (), "init")
                            yield "AllocTake", t._replace(cached=s.cached - z)
                        else:
                            yield "AllocTake", s._replace(apc=put(s.apc, p, "peek"),
                                                          ast=put(s.ast, p, a), asz=put(s.asz, p, z))
                    if hits:
                        continue
                    need = max(0, s.cap + z - c["MaxCap"])
                    if need > len(cachedset):
                        continue
                    for u in combinations(sorted(cachedset), need):
                        for a in fits(z, freeset | set(u)):
                            t = reserve(p, a, z, u, "commit")
                            yield "AllocReserve", t._replace(cached=s.cached - need,
                                                             cap=s.cap - need + z)
            elif pc == "peek" and freed:
                t = reserve(p, a, z, (), "init")
                yield "AllocGrab", t._replace(cached=s.cached - z)
            elif pc == "commit":
                yield "CommitOk", s._replace(apc=put(s.apc, p, "init"))
                gran = s.gran
                if c["Rollback"]:
                    gran = tuple("free" if a <= g < a + z else gran[g] for g in G)
                t = s._replace(gran=gran, used=s.used - z, cap=s.cap - z,
                               dst=put(s.dst, d, "free"), dstart=put(s.dstart, d, n),
                               dsize=put(s.dsize, d, 0))
                yield "CommitFail", idle(t, p)
            elif pc == "init":
                yield "AllocInit", s._replace(dst=put(s.dst, d, "page"), apc=put(s.apc, p, "insert"))
            elif pc == "insert":
                t = s._replace(table=put(s.table, a + k, d + 1))
                yield "AllocInsert", (idle(t, p) if k + 1 == z else
                                      t._replace(ak=put(s.ak, p, k + 1)))

        def mapped(d):
            return s.dst[d] == "page" and all(
                s.table[g] == d + 1 for g in range(s.dstart[d], s.dstart[d] + s.dsize[d]))

        if s.fpc == "idle":
            for d in range(len(s.dst)):
                if (mapped(d) and not (c["LiveGuard"] and s.oref == d + 1) and
                        not (c["WalkerExcluded"] and s.opc in ("check", "read"))):
                    yield "FreeBegin", s._replace(
                        fpc="remove" if c["UnmapFirst"] else "cache",
                        fd=d + 1, fs=s.dstart[d], fz=s.dsize[d])
        elif s.fpc == "remove":
            t = s._replace(table=put(s.table, s.fs + s.fk, 0))
            if s.fk + 1 < s.fz:
                t = t._replace(fk=s.fk + 1)
            elif c["UnmapFirst"]:
                t = t._replace(fpc="cache", fk=0)
            else:
                t = t._replace(fpc="idle", fd=0, fs=0, fz=0, fk=0)
            yield "FreeRemove", t
        elif s.fpc == "cache":
            d = s.fd - 1
            t = s._replace(gran=tuple("cached" if s.fs <= g < s.fs + s.fz else s.gran[g] for g in G),
                           used=s.used - s.fz, cached=s.cached + s.fz, dst=put(s.dst, d, "free"),
                           dstart=put(s.dstart, d, n), dsize=put(s.dsize, d, 0))
            if c["UnmapFirst"]:
                t = t._replace(fpc="idle", fd=0, fs=0, fz=0, fk=0)
            else:
                t = t._replace(fpc="remove")
            yield "FreeCache", t
        for g in cachedset:
            yield "TrimCache", s._replace(gran=put(s.gran, g, "free"), cached=s.cached - 1,
                                          cap=s.cap - 1)

        if s.opc == "idle":
            for d in range(len(s.dst)):
                if mapped(d) and s.fd != d + 1:
                    for g in range(s.dstart[d], s.dstart[d] + s.dsize[d]):
                        yield "ReadPick", s._replace(opc="load", og=g, oref=d + 1)
            if not c["WalkerExcluded"] or s.fpc == "idle":
                for g in G:
                    if s.table[g]:
                        yield "WalkLoad", s._replace(opc="check", og=g, od=s.table[g])
        elif s.opc == "load":
            yield "ReadLoad", s._replace(opc="deref", od=s.table[s.og])
        elif s.opc == "check" and s.dstart[s.od - 1] == s.og:
            yield "WalkCheck", s._replace(opc="read")
        else:
            label = {"deref": "ReadDeref", "read": "WalkRead", "check": "WalkCheck"}[s.opc]
            yield label, s._replace(opc="idle", og=0, od=0, oref=0)

    @staticmethod
    def check(s, c):
        n = c["NumGranules"]
        live = [d for d in range(len(s.dst)) if s.dst[d] != "free"]
        cover = [g for d in live for g in range(s.dstart[d], s.dstart[d] + s.dsize[d])]
        bad = []
        if not (all(x in ("free", "cached", "used") for x in s.gran) and
                all(0 <= t <= len(s.dst) for t in s.table)):
            bad.append("TypeOK")
        if len(cover) != len(set(cover)):
            bad.append("NoOverlap")
        ok = all(t == 0 or (s.dst[t - 1] == "page" and
                            s.dstart[t - 1] <= g < s.dstart[t - 1] + s.dsize[t - 1])
                 for g, t in enumerate(s.table))
        if not ok or (s.opc == "deref" and (s.od != s.oref or s.dst[s.od - 1] != "page")):
            bad.append("NoFreeWhileReferenced")
        nused, ncached = s.gran.count("used"), s.gran.count("cached")
        if not (s.used == nused and s.cached == ncached and s.cap == s.used + s.cached and
                s.used + s.cached + s.gran.count("free") == n and s.cap <= c["MaxCap"] and
                set(cover) == {g for g in range(n) if s.gran[g] == "used"}):
            bad.append("GranuleConservation")
        if s.opc == "read" and (s.dst[s.od - 1] != "page" or s.dstart[s.od - 1] != s.og):
            bad.append("NoStaleDescriptorRead")
        return bad

    @staticmethod
    def witness(s, label, t, c):
        if label == "AllocTake":
            yield "CacheHit"
        if label == "AllocReserve" and t.cached < s.cached:
            yield "Harvest"
        if label == "CommitFail":
            yield "CommitFailure"
        if label == "AllocInsert" and t.ak != s.ak:
            yield "MultiGranulePage"
        if "idle" not in t.apc:
            yield "ConcurrentAlloc"
        if label == "ReadDeref":
            yield "ReaderDeref"
        if label == "WalkRead":
            yield "WalkerRead"
        if label in ("AllocTake", "AllocReserve") and s.fpc != "idle":
            yield "AllocDuringFree"


# --- ZgcMarkTermination ----------------------------------------------------

MT = namedtuple("MT", "phase f good regs marked followed cst lst tls wpc cur ln working "
                      "mpc mo mv mprev mcur buf stores dfree")
MUT, WEAK = 2, 4            # tls index of the mutator; object behind the weak field
OBJ = (1, 2, 3, 4)
NONE = frozenset()


class MarkTermination:
    """Chunk capacity is one entry, so a chunk is named by the object it holds."""
    NAME = "ZgcMarkTermination"
    FIXED = dict(MaxStores=2, StoreBarrier=True, WeakMark=True, FinalFlush=True,
                 RecheckStripes=True, PauseStopsMutator=True, RolloverPublishes=True,
                 ClearSlotOnDestroy=True)
    INVARIANTS = ("TypeOK", "MarkCompleteness", "NoLostEntry", "NoDoubleFree", "ChunkOwnership",
                  "ZeroIsTerminal")
    WITNESSES = {"Steal", "Rollover", "IdleReactivated", "LastWorkerRefuses", "CasRetry",
                 "PauseFindsWork", "MarkContinues", "Completed", "WeakLoadMarks", "WeakUnmarked"}
    CONTROLS = [
        ("no SATB pre-store barrier", dict(StoreBarrier=False), "MarkCompleteness"),
        ("weak load does not mark", dict(WeakMark=False), "MarkCompleteness"),
        ("mark end skips the mutator flush", dict(FinalFlush=False), "MarkCompleteness"),
        ("mark end does not recheck stripes", dict(RecheckStripes=False), "MarkCompleteness"),
        ("a storing thread is not stopped by the pause", dict(PauseStopsMutator=False),
         "MarkCompleteness"),
        ("rollover clears the slot without publishing", dict(RolloverPublishes=False),
         "NoLostEntry"),
        ("pop destroys the chunk but keeps the slot", dict(ClearSlotOnDestroy=False),
         "NoDoubleFree"),
    ]
    FINDINGS = []

    @staticmethod
    def init(c):
        return [MT("idle", (2, 3, 0, 0), (True,) * 4, frozenset([1]), NONE, NONE, ("free",) * 4,
                   (NONE,) * 2, ((0, 0),) * 3, ("done",) * 2, (0, 0), (0, 0), 0,
                   "idle", 0, 0, 0, 0, 0, 0, False)]

    @staticmethod
    def fresh(s, objs):
        """Publish one new chunk per object and restart both workers."""
        return s._replace(
            cst=tuple("list" if x in objs else "free" for x in OBJ),
            lst=tuple(frozenset(x for x in objs if x % 2 == i) for i in range(2)),
            wpc=("pop",) * 2, working=2)

    @staticmethod
    def push(s, p, x, c):
        """zMarkTlsPush: a full local chunk is published, then replaced."""
        st = x % 2
        old = s.tls[p][st]
        if old and c["RolloverPublishes"]:
            s = s._replace(cst=put(s.cst, old - 1, "list"), lst=put(s.lst, st, s.lst[st] | {old}))
        elif old:
            s = s._replace(cst=put(s.cst, old - 1, "lost"))
        return s._replace(cst=put(s.cst, x - 1, "tls"), tls=put(s.tls, p, put(s.tls[p], st, x)))

    @staticmethod
    def closure(f, roots):
        seen, todo = set(), list(roots)
        while todo:
            x = todo.pop()
            if x and x not in seen:
                seen.add(x)
                todo.append(f[x - 1])
        return frozenset(seen)

    @classmethod
    def next(cls, s, c):
        if s.phase == "idle":
            yield "MarkStart", cls.fresh(s._replace(phase="mark", good=(False,) * 4,
                                                    marked=s.regs), s.regs)
        if s.phase != "mark":
            return
        pending = bool(s.lst[0] or s.lst[1])

        for w in range(2):
            pc = s.wpc[w]
            if pc == "pop":
                for st in range(2):
                    x = s.tls[w][st]
                    if x:
                        t = s._replace(cst=put(s.cst, x - 1, "free"),
                                       dfree=s.dfree or s.cst[x - 1] == "free")
                        if c["ClearSlotOnDestroy"]:
                            t = t._replace(tls=put(s.tls, w, put(s.tls[w], st, 0)))
                        yield "WorkerPop", t._replace(wpc=put(s.wpc, w, "follow"),
                                                      cur=put(s.cur, w, x))
                    else:
                        for x in s.lst[st]:
                            yield "WorkerSteal", s._replace(
                                cst=put(s.cst, x - 1, "free"), lst=put(s.lst, st, s.lst[st] - {x}),
                                wpc=put(s.wpc, w, "follow"), cur=put(s.cur, w, x))
                if s.tls[w] == (0, 0) and not (s.working == 1 and pending):
                    yield "TermRead", s._replace(wpc=put(s.wpc, w, "cas"),
                                                 ln=put(s.ln, w, s.working))
            elif pc == "follow":
                y = s.f[s.cur[w] - 1]
                t = s._replace(followed=s.followed | {s.cur[w]}, cur=put(s.cur, w, 0),
                               wpc=put(s.wpc, w, "pop"))
                if y and y not in s.marked:
                    t = cls.push(t._replace(marked=s.marked | {y}), w, y, c)
                yield "WorkerFollow", t
            elif pc == "cas":
                t = s._replace(ln=put(s.ln, w, 0))
                if s.working != s.ln[w]:
                    yield "TermCas", t._replace(wpc=put(s.wpc, w, "pop"))
                else:
                    yield "TermCas", t._replace(
                        working=s.working - 1,
                        wpc=put(s.wpc, w, "done" if s.ln[w] == 1 else "idle"))
            elif pc == "idle":
                if s.working == 0:
                    yield "IdleStep", s._replace(wpc=put(s.wpc, w, "done"))
                elif pending:
                    yield "IdleStep", s._replace(wpc=put(s.wpc, w, "pop"), working=s.working + 1)

        if s.mpc == "idle":
            for o in s.regs:
                y = s.f[o - 1]
                if y and y not in s.regs:
                    yield "MutLoad", s._replace(regs=s.regs | {y})
            if WEAK not in s.regs:
                t = s._replace(regs=s.regs | {WEAK})
                if c["WeakMark"] and WEAK not in s.marked:
                    t = cls.push(t._replace(marked=s.marked | {WEAK}), MUT, WEAK, c)
                yield "MutWeakLoad", t
            if s.stores < c["MaxStores"]:
                for o in s.regs:
                    prev = s.f[o - 1]
                    for v in (s.regs | {0}) - {o, prev}:
                        t = s._replace(mpc="store", mo=o, mv=v, stores=s.stores + 1)
                        if c["StoreBarrier"] and prev and not s.good[o - 1]:
                            if s.buf == 0:
                                t = t._replace(buf=prev)
                            else:
                                t = t._replace(mpc="drain", mprev=prev)
                        yield "MutPreStore", t
        elif s.mpc == "store":
            yield "MutStore", s._replace(f=put(s.f, s.mo - 1, s.mv), good=put(s.good, s.mo - 1, True),
                                         mpc="idle", mo=0, mv=0)
        elif s.mpc == "drain":
            if s.buf in s.marked:
                yield "MutDrain", s._replace(buf=0, mpc="flush")
            else:
                yield "MutDrain", s._replace(buf=0, mpc="push", mcur=s.buf,
                                             marked=s.marked | {s.buf})
        elif s.mpc == "push":
            yield "MutPush", cls.push(s, MUT, s.mcur, c)._replace(mcur=0, mpc="flush")
        elif s.mpc == "flush":
            row = s.tls[MUT]
            yield "MutFlush", s._replace(
                buf=s.mprev, mprev=0, mpc="store", tls=put(s.tls, MUT, (0, 0)),
                cst=tuple("list" if x in row else s.cst[x - 1] for x in OBJ),
                lst=tuple(s.lst[i] | (frozenset(row[i:i + 1]) - {0}) for i in range(2)))

        if s.wpc == ("done", "done") and (s.mpc == "idle" or not c["PauseStopsMutator"]):
            work, marked = s.lst[0] | s.lst[1], s.marked
            if c["FinalFlush"]:
                extra = frozenset([s.buf]) - {0} - marked
                work = work | (frozenset(s.tls[MUT]) - {0}) | extra
                marked = marked | extra
            t = s._replace(marked=marked, buf=0, tls=((0, 0),) * 3)
            traced = marked
            if c["RecheckStripes"]:
                # zFollowObject marks through unmarked children only.
                for x in work:
                    y = s.f[x - 1]
                    while y and y not in traced:
                        traced |= {y}
                        y = s.f[y - 1]
            yield "PauseMarkEnd", t._replace(phase="complete", marked=traced, followed=traced,
                                             cst=("free",) * 4, lst=(NONE,) * 2)
            if work and c["RecheckStripes"] and c["PauseStopsMutator"]:
                yield "PauseMarkContinue", cls.fresh(t, work)

    @classmethod
    def check(cls, s, c):
        bad = []
        if not (0 <= s.working <= 2 and s.marked <= frozenset(OBJ) and s.followed <= s.marked):
            bad.append("TypeOK")
        if s.phase == "complete" and not cls.closure(s.f, s.regs) <= s.marked:
            bad.append("MarkCompleteness")
        if s.phase == "mark":
            held = {x for x in OBJ if s.cst[x - 1] in ("tls", "list")} | set(s.cur) | {s.mcur}
            if not (s.marked - s.followed) <= held:
                bad.append("NoLostEntry")
            if s.working != sum(x in ("pop", "follow", "cas") for x in s.wpc):
                bad.append("ZeroIsTerminal")
        if s.dfree:
            bad.append("NoDoubleFree")
        for x in OBJ:
            where = (x in s.lst[x % 2], sum(row[x % 2] == x for row in s.tls))
            if where != {"list": (True, 0), "tls": (False, 1)}.get(s.cst[x - 1], (False, 0)):
                bad.append("ChunkOwnership")
                break
        return bad

    @staticmethod
    def witness(s, label, t, c):
        pending = bool(s.lst[0] or s.lst[1])
        if label == "WorkerSteal":
            yield "Steal"
        if label in ("MutPush", "MutWeakLoad") and t.lst != s.lst:
            yield "Rollover"
        if label == "IdleStep" and t.working > s.working:
            yield "IdleReactivated"
        if s.working == 1 and pending and any(
                s.wpc[w] == "pop" and s.tls[w] == (0, 0) for w in range(2)):
            yield "LastWorkerRefuses"
        if label == "TermCas" and t.working == s.working:
            yield "CasRetry"
        if label == "PauseMarkContinue":
            yield "MarkContinues"
        if label == "PauseMarkEnd":
            yield "Completed"
            if pending:
                yield "PauseFindsWork"
            if WEAK not in t.marked:
                yield "WeakUnmarked"
        if label == "MutWeakLoad" and t.marked != s.marked:
            yield "WeakLoadMarks"


# --- checker ---------------------------------------------------------------

class Result:
    def __init__(self):
        self.states = 0
        self.violated = {}
        self.witnesses = set()
        self.labels = set()


def explore(model, const, until=None):
    """Full reachability, or up to the first (shortest) violation of `until`."""
    res = Result()
    parent, todo = {}, deque()

    def visit(t, origin):
        parent[t] = origin
        todo.append(t)
        for inv in model.check(t, const):
            if inv not in res.violated:
                path, x = [], t
                while parent[x] is not None:
                    x, label = parent[x]
                    path.append(label)
                res.violated[inv] = path[::-1]

    for s in model.init(const):
        visit(s, None)
    while todo and until not in res.violated:
        s = todo.popleft()
        for label, t in model.next(s, const):
            res.labels.add(label)
            res.witnesses.update(model.witness(s, label, t, const))
            if t not in parent:
                visit(t, (s, label))
        if len(parent) > MAX_STATES:
            raise RuntimeError("%s: state bound exceeded" % model.NAME)
    res.states = len(parent)
    return res


def check_specs(model, labels):
    """The TLA+ module, its cfg and this file must agree on every identifier."""
    errors = []
    with open(os.path.join(HERE, model.NAME + ".tla"), encoding="utf-8") as f:
        tla = f.read()
    with open(os.path.join(HERE, model.NAME + ".cfg"), encoding="utf-8") as f:
        cfg = f.read()
    if not re.search(r"-+ MODULE %s -+" % model.NAME, tla):
        errors.append("module name")
    defs = set(re.findall(r"^(\w+)(?:\([^)]*\))? ==", tla, re.M))
    body = tla[tla.index("\nNext =="):]
    actions = set(re.findall(r"\b([A-Z]\w+)\b", body[:body.index("\n\n")])) & defs - {"Next"}
    if actions != labels:
        errors.append("actions differ: %s" % sorted(actions ^ labels))
    errors += ["undefined invariant " + i for i in model.INVARIANTS if i not in defs]
    listed = re.findall(r"^INVARIANT (\w+)", cfg, re.M)
    if sorted(listed) != sorted(model.INVARIANTS):
        errors.append("cfg invariants %s" % listed)
    consts = dict(re.findall(r"^\s+(\w+) = (\w+)", cfg, re.M))
    if consts != {k: str(v).upper() for k, v in model.FIXED.items()}:
        errors.append("cfg constants %s" % consts)
    declared = re.search(r"^CONSTANTS?\s+(.*?)\n\n", tla, re.M | re.S).group(1)
    if set(re.findall(r"\w+", re.sub(r"\\\*.*", "", declared))) != set(model.FIXED):
        errors.append("tla constants")
    return errors


def check_anchors(rt):
    with open(os.path.join(HERE, "anchors.json"), encoding="utf-8") as f:
        manifest = json.load(f)
    errors, count = [], 0
    for a in manifest["anchors"]:
        path = os.path.join(rt, a["file"])
        if not os.path.isfile(path):
            errors.append("missing file " + a["file"])
            continue
        with open(path, encoding="utf-8") as f:
            text = f.read()
        for sym in a["symbols"]:
            count += 1
            if not re.search(r"\b%s\b" % re.escape(sym), text):
                errors.append("%s: no %s in %s" % (a["model"], sym, a["file"]))
    if {a["model"] for a in manifest["anchors"]} != {m.NAME for m in MODELS}:
        errors.append("anchors do not cover both models")
    return errors, count


def dump_is_unguarded(rt):
    """Does zMccDumpCJHeapData still walk pages without a lock or a pause?"""
    path = os.path.join(rt, "packages/rt_zgc_cycle/src/z_mcc_runtime.cj")
    if not os.path.isfile(path):
        return False
    with open(path, encoding="utf-8") as f:
        m = re.search(r"func zMccDumpCJHeapData\(.*?\n}", f.read(), re.S)
    return bool(m) and "zPageStartingAt(" in m.group(0) and not re.search(
        r"\b(zLock|zPauseBegin|zStopMutators|futexMutexLock)\(", m.group(0))


MODELS = [PageAllocator, MarkTermination]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rt", default="/root/cj_build/wt_009_rt", help="cjcj-runtime checkout")
    rt = ap.parse_args().rt
    failures = 0

    def report(ok, text):
        nonlocal failures
        failures += not ok
        print(("PASS " if ok else "FAIL ") + text, flush=True)

    for model in MODELS:
        print("== " + model.NAME)
        start = time.time()
        r = explore(model, model.FIXED)
        missing = model.WITNESSES - r.witnesses
        report(not r.violated and not missing, "FIXED: %d states, %.1fs, %d witnesses%s" % (
            r.states, time.time() - start, len(r.witnesses),
            "" if not r.violated and not missing else
            " violated=%s missing=%s" % (r.violated, sorted(missing))))
        labels = set(r.labels)
        for name, override, inv in model.CONTROLS:
            r = explore(model, dict(model.FIXED, **override), inv)
            labels |= r.labels
            path = r.violated.get(inv)
            report(path is not None, "CONTROL %s: %s %s" % (
                name, inv, "violated in %d steps" % len(path) if path else "NOT violated"))
        errs = check_specs(model, labels)
        report(not errs, "SPEC tla/cfg/python identifiers" + "".join("; " + e for e in errs))
        for name, override, inv in model.FINDINGS:
            r = explore(model, dict(model.FIXED, **override), inv)
            path = r.violated.get(inv)
            if path and dump_is_unguarded(rt):
                print("[FIND] %s\n       violates %s, shortest trace: %s" % (
                    name, inv, " -> ".join(path)))
            else:
                print("NOTE finding no longer applies to this source: " + name)
    errs, count = check_anchors(rt)
    report(not errs, "ANCHORS %d symbols%s" % (count, "".join("; " + e for e in errs)))
    print("RESULT: " + ("PASS" if not failures else "%d FAILED" % failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
