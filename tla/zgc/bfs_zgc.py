#!/usr/bin/env python3
"""Exhaustive explicit-state checks for the ZGC protocols of cjcj-runtime (Suite 1A).

Pure Python 3, no dependencies.  Mirrors ZgcRelocateClaim.tla, ZgcLocalRegion.tla
and ZgcSafepointHandshake.tla action for action.

  PASS  a protocol satisfied every invariant over its whole reachable state space,
        can always finish (AG EF done, so no lost wakeup) and reached its witnesses;
        or a negative control violated exactly the invariant named for it
  FIND  the model of the CURRENT source violates an invariant once a named
        environment assumption is lifted.  Reported, but not a test failure
  FAIL  anything else; exit status 1

usage: bfs_zgc.py [-v]        (-v prints the shortest counterexample traces)
env:   CJCJ_RUNTIME_SRC       runtime checkout for anchor checks
                              (default /root/cj_build/wt_009_rt; skipped if absent)
"""
import json
import os
import re
import sys
import time
from collections import namedtuple

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get("CJCJ_RUNTIME_SRC", "/root/cj_build/wt_009_rt")
VERBOSE = "-v" in sys.argv[1:]
MAX_STATES = 3_000_000
results = {"PASS": 0, "FAIL": 0, "SKIP": 0, "FIND": 0}


def report(kind, name, detail):
    results[kind] += 1
    print(f"[{kind}] {name}: {detail}", flush=True)


def put(tup, i, v):
    return tup[:i] + (v,) + tup[i + 1:]


# ---------------------------------------------------------------- BFS engine
Result = namedtuple("Result", "states edges actions broken trace")


def explore(model, only=None):
    """Whole reachable state space; stops at the first (shortest) violation.

    After an invariant-clean run it also checks CanFinish: from every reachable
    state some continuation reaches model.done.  A stranded sleeper breaks it.
    """
    invs = {n: f for n, f in model.invariants.items() if only is None or n in only}
    init = model.init()
    index, order, parent = {init: 0}, [init], [None]
    preds, actions, edges = [[]], set(), 0

    def trace(i):
        out = []
        while parent[i] is not None:
            i, label = parent[i]
            out.append(label)
        return out[::-1]

    def broken(s):
        return next((n for n, inv in invs.items() if not inv(s)), None)

    if broken(init):
        return Result(1, 0, actions, broken(init), [])
    at = 0
    while at < len(order):
        for label, t in model.next(order[at]):
            edges += 1
            actions.add(label.split("(")[0])
            j = index.get(t)
            if j is None:
                j = index[t] = len(order)
                order.append(t)
                parent.append((at, label))
                preds.append([])
                bad = broken(t)
                if bad:
                    return Result(len(order), edges, actions, bad, trace(j))
                if j > MAX_STATES:
                    raise RuntimeError("state space bound exceeded")
            preds[j].append(at)
        at += 1
    if only is None or "CanFinish" in only:
        ok = [False] * len(order)
        work = [i for i, s in enumerate(order) if model.done(s)]
        for i in work:
            ok[i] = True
        while work:
            for i in preds[work.pop()]:
                if not ok[i]:
                    ok[i] = True
                    work.append(i)
        if not all(ok):
            return Result(len(order), edges, actions, "CanFinish", trace(ok.index(False)))
    return Result(len(order), edges, actions, None, [])


class Model:
    def __init__(self, **over):
        unknown = set(over) - set(self.params)
        assert not unknown, unknown
        self.__dict__.update(self.params)
        self.__dict__.update(over)


# --------------------------------------------------- 1. ZgcRelocateClaim.tla
# Threads 1,2 are GC workers, 3,4 mutators.  One page holding NumObjs live objects.
R = namedtuple("R", "rc done epoch waiters fwdt copied freed nxt pc ix kd sn res")
INPLACE = 5
RETAINED = {"alloc", "copy", "ins", "rel"}
OWES_DONE = {"cas10", "claim", "drain", "epoch", "inc", "recheck", "futex", "sleep",
             "dec", "rel", "loadw", "bump", "wake"}


class RelocateClaim(Model):
    spec = "ZgcRelocateClaim"
    params = dict(NumObjs=2, AtomicClaim=True, CopyFirst=True, Recheck=True,
                  Fence=True, Drain=True)
    witnesses = {"DetachFast", "DetachSlow", "DrainDone", "RetainRefused", "SlideInsert",
                 "FutexSleep", "FutexStale", "WakeAll", "InsertLost", "FreePage",
                 "MutatorAllocFail", "FindFinal"}

    def __init__(self, **over):
        super().__init__(**over)
        self.invariants = {
            "AtMostOneClaimant": self.one_claimant,
            "NoPartialTable": self.no_partial,
            "ExclusiveInPlace": self.exclusive,
            "FreedQuiescent": lambda s: not s.freed or (
                s.rc == 0 and not any(p in RETAINED for p in s.pc[2:])),
            "NoLostWakeup": self.no_lost_wakeup}

    def init(self):
        return R(1, 0, 0, 0, (0,) * self.NumObjs, frozenset(), 0, 0,
                 ("fetch", "fetch", "start", "start"), (1, 1, 0, 0),
                 ("none",) * 4, (0,) * 4, (0,) * 4)

    @staticmethod
    def done(s):
        return all(p == "end" for p in s.pc)

    @staticmethod
    def one_claimant(s):
        return sum(p not in ("fetch", "fetchStore", "end") for p in s.pc[:2]) <= 1

    @staticmethod
    def no_partial(s):
        return (all(e == 0 or (o + 1, e) in s.copied for o, e in enumerate(s.fwdt))
                and (not s.done or all(s.fwdt))
                and all(s.res[t] == 0 or s.res[t] == s.fwdt[s.ix[t] - 1] for t in (2, 3)))

    @staticmethod
    def exclusive(s):
        return not any(p in ("slide", "slideins", "ipdone") for p in s.pc[:2]) or (
            s.rc == -1 and not any(p in RETAINED for p in s.pc[2:]))

    @staticmethod
    def no_lost_wakeup(s):
        for t, p in enumerate(s.pc):
            if p != "sleep":
                continue
            if t < 2 and s.rc == -1 and not any(q in ("loadw", "bump", "wake") for q in s.pc[2:]):
                return False
            if t >= 2 and s.done and not any(q in OWES_DONE for q in s.pc[:2]):
                return False
        return True

    def next(self, s):
        out = []
        for t, p in enumerate(s.pc):
            if p in ("end", "sleep"):
                continue
            w, i = t < 2, s.ix[t]

            def go(label, pc, shared=None, **mine):
                k = dict(shared or {})
                k["pc"] = put(k.get("pc", s.pc), t, pc)
                for f, v in mine.items():
                    k[f] = put(getattr(s, f), t, v)
                out.append((f"{label}({t+1})", s._replace(**k)))

            after = "fin" if w else ("end" if s.res[t] else "wait")
            owned = "slide" if s.kd[t] == "ip" else "rel"
            entry = s.fwdt[i - 1] if 1 <= i <= self.NumObjs else 0
            cond = s.rc == -1 if w else bool(s.done)
            if p == "fetch":
                if self.AtomicClaim:
                    go("FetchPage", "end" if s.nxt else "scan", {"nxt": 1})
                else:
                    go("FetchLoad", "fetchStore", sn=s.nxt)
            elif p == "fetchStore":
                go("FetchStore", "end" if s.sn[t] else "scan", {"nxt": 1}, sn=0)
            elif p == "scan":
                if i > self.NumObjs:
                    go("ScanDone", "markdone")
                elif entry:
                    go("ScanSkip", "scan", ix=i + 1)
                else:
                    go("WorkerAlloc", "copy" if self.CopyFirst else "ins")
                    go("WorkerAllocFail", "claim", kd="ip")
            elif p == "copy":
                go("CopyObject", "ins" if self.CopyFirst else ("scan" if w else "rel"),
                   {"copied": s.copied | {(i, t + 1)}}, **({} if self.CopyFirst or not w else {"ix": i + 1}))
            elif p == "ins":                                # forwarding CAS
                win = entry or t + 1
                k = {} if entry else {"fwdt": put(s.fwdt, i - 1, win)}
                nxt = "copy" if not self.CopyFirst else ("scan" if w else "rel")
                mine = {"res": win} if not w else ({"ix": i + 1} if self.CopyFirst else {})
                go("InsertLost" if entry else "InsertWon", nxt, k, **mine)
            elif p == "slide":
                if i > self.NumObjs:
                    go("SlideDone", "ipdone")
                elif entry:
                    go("SlideSkip", "slide", ix=i + 1)
                else:
                    go("SlideCopy", "slideins", {"copied": s.copied | {(i, INPLACE)}})
            elif p == "slideins":
                go("SlideInsert", "slide", {"fwdt": put(s.fwdt, i - 1, INPLACE)}, ix=i + 1)
            elif p == "ipdone":
                go("MarkDoneInPlace", "rel", {"done": 1})
            elif p == "markdone":
                go("MarkDone", "cas10", {"done": 1})
            elif p == "cas10":
                if s.rc == 1:
                    go("DetachFast", "loadw", {"rc": 0})
                else:
                    go("DetachSlow", "claim", kd="td")
            elif p == "claim":
                go("ClaimPage", owned if s.rc == 1 or not self.Drain else "drain", {"rc": -s.rc})
            elif p == "drain":
                if s.rc == -1:
                    go("DrainDone", owned)
                else:
                    go("DrainWait", "epoch")
            elif p == "epoch":
                go("LoadEpoch", "inc" if self.Fence else "recheck", sn=s.epoch)
            elif p == "inc":
                go("IncWaiters", "recheck" if self.Fence and self.Recheck else "futex",
                   {"waiters": s.waiters + 1})
            elif p == "recheck":
                if self.Fence:
                    go("RecheckCond", "dec" if cond else "futex")
                else:           # StoreLoad reordering: the load ran before the increment
                    go("RecheckCond", ("drain" if w else "find") if cond else "inc")
            elif p == "futex":
                if s.epoch == s.sn[t]:
                    go("FutexSleep", "sleep")
                else:
                    go("FutexStale", "dec")
            elif p == "dec":
                go("DecWaiters", "drain" if w else "find", {"waiters": s.waiters - 1}, sn=0)
            elif p == "rel":
                go("ReleasePage", "loadw" if s.rc in (1, -1, -2) else after,
                   {"rc": s.rc - 1 if s.rc > 0 else s.rc + 1})
            elif p == "loadw":
                go("LoadWaiters", "bump" if s.waiters else after)
            elif p == "bump":
                go("BumpEpoch", "wake", {"epoch": s.epoch + 1})
            elif p == "wake":
                go("WakeAll", after, {"pc": tuple("dec" if q == "sleep" else q for q in s.pc)})
            elif p == "fin":
                go("FreePage" if s.kd[t] != "ip" else "KeepPage", "end",
                   {"freed": int(s.kd[t] != "ip")})
            elif p == "start":
                for o in range(1, self.NumObjs + 1):
                    go("MutatorLoad", "find", ix=o)
            elif p == "find":
                if entry:
                    go("FindHit", "end", res=entry)
                else:
                    go("FindMiss", "chkdone")
            elif p == "chkdone":
                go("CheckDone", "find2" if s.done else "retain")
            elif p == "find2":                              # -1: caller keeps the old address
                go("FindFinal", "end", res=entry or -1)
            elif p == "retain":
                if s.rc > 0:
                    go("RetainPage", "alloc", {"rc": s.rc + 1})
                else:
                    go("RetainRefused", "wait")
            elif p == "alloc":
                go("MutatorAlloc", "copy" if self.CopyFirst else "ins")
                go("MutatorAllocFail", "rel")
            elif p == "wait":
                go("WaitDone", "find" if s.done else "epoch")
        return out


# ----------------------------------------------------- 2. ZgcLocalRegion.tla
# act    ghost: regions the program considers open, (fa, pushed)
# frames (fa, snapChunk, snapTop, snapFin, snapRoot); chunks: bump top per chunk
# objs   (id, fa of its region, live, chunk, offset, holds a heap ref)
L = namedtuple("L", "act frames cap gen ovf chunks roots fins objs pc ctx bad")
FOREIGN = 9


class LocalRegion(Model):
    spec = "ZgcLocalRegion"
    params = dict(
        InitCap=1, MaxDepth=3, MaxObjs=2, MaxFins=2, ChunkCap=2,
        # shape of the implementation
        Growable=True, TrackOverflow=True, CheckOwner=True, RootsAfterFinalizers=True,
        RootByOwner=False, ReloadFrame=False, DrainLoop=False, EndOnUnwind=False,
        # environment assumptions; FALSE = assumed not to happen
        StoreToOuter=False, FinalizerOpens=False, FinalizerRegisters=False,
        ExceptionUnwinds=False, TaskInterleaves=False)
    witnesses = {"StartPush", "StartGrow", "StartOom", "StartOverflow", "EndOverflow", "EndMatch",
                 "EndMismatch", "EndForeign", "RunFinalizer", "RemoveFinalizer", "FinishEnd",
                 "GcScan", "DetachThread", "StoreRef", "AllocNewChunk"}

    def __init__(self, **over):
        super().__init__(**over)
        self.invariants = {
            "NoOuterPop": lambda s: all(
                not pushed or any(f[0] == fa for f in s.frames) for fa, pushed in s.act),
            "LiveRefsVisible": lambda s: all(
                not (o[2] and o[5]) or o[0] in s.roots for o in s.objs),
            "NoPrematureRelease": lambda s: s.bad != "premature",
            "RootsMapped": lambda s: all(any(o[0] == r for o in s.objs) for r in s.roots),
            "NoStaleFrameRead": lambda s: s.bad != "stale",
            "NoDroppedFinalizer": lambda s: s.bad != "dropped",
            "NoStrandedFrame": lambda s: all(any(a[0] == f[0] for a in s.act) for f in s.frames)}

    def init(self):
        return L((), (), self.InitCap, 0, 0, (), (), (), (), "run", (0, 0, 0), "none")

    @staticmethod
    def done(s):
        return not s.act and s.pc == "run"

    def close(self, s, fa):
        """The program no longer uses region fa."""
        return s._replace(
            act=tuple(a for a in s.act if a[0] != fa),
            objs=tuple(o[:2] + (0,) + o[3:] if o[1] == fa else o for o in s.objs))

    def pop(self, s, fa):
        """Steps 2 and 3 of zMccEndLocalRegion for the top frame."""
        _, ch, top, fin, root = s.frames[-1]
        gone = {o[0] for o in s.objs if o[3] > ch or (o[3] == ch and o[4] >= top)}
        bad = s.bad
        if any(o[0] in gone and o[2] and o[1] != fa for o in s.objs):
            bad = "premature"
        roots = tuple(r for r in s.roots if r not in gone) if self.RootByOwner else s.roots[:root]
        s = s._replace(frames=s.frames[:-1], bad=bad, roots=roots, fins=s.fins[:fin],
                       chunks=() if ch < 0 else s.chunks[:ch] + (top,),
                       objs=tuple(o for o in s.objs if o[0] not in gone))
        return self.close(s, fa)

    def end(self, s, fa, foreign=False):
        gone = s if foreign else self.close(s, fa)
        if self.TrackOverflow and s.ovf > 0:
            return "EndOverflow", gone._replace(ovf=s.ovf - 1)
        if not s.frames:
            return "EndEmpty", gone
        if self.CheckOwner and s.frames[-1][0] != fa:
            return "EndMismatch", gone
        t = s._replace(pc="fin", ctx=(0 if foreign else fa, s.gen, len(s.fins)))
        if not self.RootsAfterFinalizers:
            t = t._replace(roots=s.roots[:s.frames[-1][4]])
        return "EndMatch", t

    def next(self, s):
        out = []
        if s.pc == "fin":
            fa, gen, i = s.ctx
            snap = s.frames[-1][3]
            if i > snap:
                obj, st = s.fins[i - 1]
                t = s._replace(fins=put(s.fins, i - 1, (obj, 1)), ctx=(fa, gen, i - 1))
                out.append(("RunFinalizer", t))
                if st == 0 and self.FinalizerOpens:         # nested Start/End inside the upcall
                    full = len(s.frames) >= s.cap
                    out.append(("FinalizerOpen", t._replace(
                        cap=s.cap * 2 if full else s.cap, gen=s.gen + int(full))))
                if st == 0 and self.FinalizerRegisters and len(s.fins) < self.MaxFins:
                    out.append(("FinalizerRegister", t._replace(fins=t.fins + ((obj, 0),))))
                return out
            pending = any(f[1] == 0 for f in s.fins[snap:])
            if pending and self.DrainLoop:
                return [("DrainAgain", s._replace(ctx=(fa, gen, len(s.fins))))]
            bad = "dropped" if pending else s.bad
            if s.gen != gen and not self.ReloadFrame:
                bad = "stale"
            return [("FinishEnd", self.pop(s._replace(pc="run", ctx=(0, 0, 0), bad=bad), fa))]

        used = {a[0] for a in s.act} | {f[0] for f in s.frames}
        free = [f for f in range(1, self.MaxDepth + 1) if f not in used]
        if free and len(s.act) < self.MaxDepth:
            fa = free[0]
            untracked = s._replace(act=s.act + ((fa, 0),))
            frame = (fa, len(s.chunks) - 1, s.chunks[-1] if s.chunks else 0, len(s.fins), len(s.roots))
            push = s._replace(act=s.act + ((fa, 1),), frames=s.frames + (frame,))
            if self.TrackOverflow and s.ovf > 0:
                out.append((f"StartOverflow({fa})", untracked._replace(ovf=s.ovf + 1)))
            elif len(s.frames) < s.cap:
                out.append((f"StartPush({fa})", push))
            elif self.Growable:
                out.append((f"StartGrow({fa})", push._replace(cap=s.cap * 2, gen=s.gen + 1)))
                out.append((f"StartOom({fa})", untracked._replace(ovf=s.ovf + int(self.TrackOverflow))))
            else:
                out.append((f"StartDropped({fa})", untracked))
        out.append(("EndForeign", self.end(s, FOREIGN, True)[1]))
        if s.act:
            tops = [a[0] for a in s.act] if self.TaskInterleaves else [s.act[-1][0]]
            for fa in tops:
                label, t = self.end(s, fa)
                out.append((f"{label}({fa})", t))
            ids = [i for i in range(1, self.MaxObjs + 1) if all(o[0] != i for o in s.objs)]
            for fa in tops if ids else ():
                if s.chunks and s.chunks[-1] < self.ChunkCap:
                    ch, off, name = len(s.chunks) - 1, s.chunks[-1], "AllocBump"
                    chunks = s.chunks[:-1] + (off + 1,)
                else:
                    ch, off, name, chunks = len(s.chunks), 0, "AllocNewChunk", s.chunks + (1,)
                out.append((f"{name}({fa})", s._replace(
                    chunks=chunks, objs=s.objs + ((ids[0], fa, 1, ch, off, 0),))))
            for k, o in enumerate(s.objs):
                if not o[2]:
                    continue
                if not o[5] and (o[1] == s.act[-1][0] or self.StoreToOuter):
                    out.append((f"StoreRef({o[0]})", s._replace(
                        objs=put(s.objs, k, o[:5] + (1,)),
                        roots=s.roots if o[0] in s.roots else s.roots + (o[0],))))
                if (o[1] == s.act[-1][0] and len(s.fins) < self.MaxFins
                        and all(f[0] != o[0] for f in s.fins)):
                    out.append((f"AddFinalizer({o[0]})", s._replace(fins=s.fins + ((o[0], 0),))))
            for k, f in enumerate(s.fins):
                if f[1] == 0:
                    out.append((f"RemoveFinalizer({f[0]})", s._replace(fins=put(s.fins, k, (f[0], 1)))))
            if self.ExceptionUnwinds and len(s.act) > 1:    # callee frames vanish, no End emitted
                top = s.act[-1][0]
                out.append(("ExceptionUnwind", self.end(s, top)[1] if self.EndOnUnwind else self.close(s, top)))
        if s.roots:
            out.append(("GcScan", s))                       # visits exactly s.roots
        out.append(("DetachThread", self.init()))
        return out


# ---------------------------------------------- 3. ZgcSafepointHandshake.tla
# Two mutators; slots[0] is the primary table, slots[1] an overflow slab slot.
# hs = HandshakeState.inSafe (observed by the driver), slot = (tid, depth, inSafe).
H = namedtuple("H", "armed carrier lock pause dpc dk rounds spc sk pc hs nest ret slots")


class SafepointHandshake(Model):
    spec = "ZgcSafepointHandshake"
    params = dict(MaxRounds=2, UseDriver=True, UseSyncGate=False, Recheck=True,
                  ArmFirst=True, InnerKeeps=True, ValueCheck=True, BalanceDetach=True)
    witnesses = {"ArmPause", "ObserveSafe", "PauseEnd", "Reenter", "CarrierSleep", "WakeCarriers",
                 "EnterNested", "LeaveInner", "LeaveOuter", "ClaimOverflow", "ClaimPrimary",
                 "DetachBalance", "DetachDone", "Attach", "PollPark"}

    def __init__(self, **over):
        super().__init__(**over)
        self.invariants = {
            "HandshakeSound": lambda s: not (s.dpc == "paused" or s.spc == "paused")
            or "run" not in s.pc,
            "NestedLeaveSafe": lambda s: all(
                p != "native" or (s.hs[m] and any(
                    x == (m + 1, s.nest[m], 1) for x in s.slots)) for m, p in enumerate(s.pc)),
            "FreeSlotClean": lambda s: all(x[0] or x == (0, 0, 0) for x in s.slots),
            "NoLostWakeup": lambda s: ("csleep" not in s.pc or s.carrier or s.dpc == "wake")
            and ("ssleep" not in s.pc or s.pause or s.spc == "wake")}

    def init(self):
        on = self.UseSyncGate
        return H(0, 0, 0, 0, "idle" if self.UseDriver else "end", 0, 0, "idle" if on else "end", 0,
                 ("run",) * 2 if on else ("off",) * 2, (0, 0) if on else (1, 1), (0, 0),
                 ("run", "run"), ((1, 0, 0), (2, 0, 0)) if on else ((0, 0, 0),) * 2)

    @staticmethod
    def done(s):
        return s.dpc == "end" and s.spc == "end" and all(p in ("run", "native", "off") for p in s.pc)

    def next(self, s):
        out = []

        def add(label, **k):
            out.append((label, s._replace(**k)))
        d, first = s.dpc, "observe" if not self.ArmFirst else "arm"
        if d == "idle":
            if s.rounds == self.MaxRounds:
                add("DriverStop", dpc="end")
            elif not s.lock:
                add("LockRegistry", dpc=first, dk=0, lock=1)
        elif d == "arm":
            add("ArmPause", armed=1, dpc="armCarrier")
        elif d == "armCarrier":
            add("ArmCarrier", carrier=1, dpc="observe" if self.ArmFirst else "paused")
        elif d == "observe":
            if s.dk == 2:
                add("AllObserved", dpc="paused" if self.ArmFirst else "arm")
            elif s.hs[s.dk]:
                add("ObserveSafe", dk=s.dk + 1)
        elif d == "paused":
            add("PauseEnd", armed=0, dpc="disarm")
        elif d == "disarm":
            add("DisarmCarrier", carrier=0, dpc="wake")
        elif d == "wake":
            add("WakeCarriers", pc=tuple("wait" if p == "csleep" else p for p in s.pc),
                dpc="idle", lock=0, rounds=s.rounds + 1)
        g = s.spc
        if g == "idle":
            add("SyncPauseBegin", pause=1, spc="observe", sk=0)
        elif g == "observe":
            if s.sk == 2:
                add("SyncAllObserved", spc="paused")
            elif s.slots[s.sk][0] == 0 or s.slots[s.sk][2]:
                add("SyncObserve", sk=s.sk + 1)
        elif g == "paused":
            add("SyncPauseEnd", pause=0, spc="wake")
        elif g == "wake":
            add("SyncWakeAll", pc=tuple("sgate" if p == "ssleep" else p for p in s.pc), spc="end")
        for m, p in enumerate(s.pc):
            tid = m + 1
            at = next((i for i, x in enumerate(s.slots) if x[0] == tid), None)

            def go(label, pc, slot=None, idx=None, **mine):
                k = {"pc": put(s.pc, m, pc)}
                for f, v in mine.items():
                    k[f] = put(getattr(s, f), m, v)
                if slot is not None:
                    k["slots"] = put(s.slots, at if idx is None else idx, slot)
                out.append((f"{label}({tid})", s._replace(**k)))
            depth, safe = s.slots[at][1:] if at is not None else (0, 0)
            if p == "off":
                if not s.lock:                      # zRuntimeAttach runs under the registry lock
                    go("Attach", "run", hs=0)
            elif p == "run":
                if s.armed or s.carrier:
                    go("PollPark", "wait", hs=1, ret="run")
                go("EnterBegin", "claim")
                if not self.UseSyncGate:
                    go("DetachActive", "park", (0,) + s.slots[at][1:] if at is not None else None)
            elif p == "claim":
                if at is not None:
                    go("ClaimOwn", "enter")
                else:
                    i = next(i for i, x in enumerate(s.slots) if x[0] == 0)
                    go("ClaimOverflow" if i else "ClaimPrimary", "enter", (tid,) + s.slots[i][1:], i)
            elif p == "enter":
                if depth > 0:
                    go("EnterInherited", "native", (tid, depth + 1, safe), nest=1)
                else:
                    go("EnterPublish", "enterDepth", (tid, 0, 1))
            elif p == "enterDepth":
                go("EnterDepth", "enterHook", (tid, 1, safe))
            elif p == "enterHook":
                go("EnterHook", "native", hs=1, nest=1)
            elif p == "native":
                if s.nest[m] < 2:
                    go("EnterNested", "native", (tid, depth + 1, safe), nest=2)
                    go("LeaveOuter", "wait", ret="leave")
                elif self.InnerKeeps:
                    go("LeaveInner", "native", (tid, depth - 1 if depth > 1 else depth, safe), nest=1)
                else:
                    go("LeaveInner", "native", (tid, 0, 0), nest=1, hs=0)
                if not self.UseSyncGate:
                    go("DetachBalance", "park",
                       (0, 0, 0) if self.BalanceDetach else (0, depth, safe), nest=0)
            elif p == "wait":                       # zWaitDisarmed
                if s.carrier:
                    go("CarrierLoaded", "cwait")
                elif not s.armed:
                    go("Disarmed", "unsafe")
            elif p == "cwait":                      # futex compares the word atomically
                if s.carrier or not self.ValueCheck:
                    go("CarrierSleep", "csleep")
                else:
                    go("CarrierStale", "wait")
            elif p == "unsafe":
                go("LeaveSafe", "recheck", hs=0)
            elif p == "recheck":
                if self.Recheck and (s.armed or s.carrier):
                    go("Reenter", "wait", hs=1)
                else:
                    go("Resumed", "run" if s.ret[m] == "run" else "sgate")
            elif p == "sgate":
                go("GateUnsafe", "scheck", (tid, depth, 0))
            elif p == "scheck":
                go("GateLoad", "sback" if s.pause else "leaveDepth")
            elif p == "sback":
                go("GateBack", "sfutex", (tid, depth, 1))
            elif p == "sfutex":
                go("GateSleep" if s.pause else "GateStale", "ssleep" if s.pause else "sgate")
            elif p == "leaveDepth":
                go("LeaveDepth", "run", (tid, 0, safe), nest=0, ret="run")
            elif p == "park":
                go("DetachPark", "retire", hs=1)
            elif p == "retire":
                if not s.lock:                      # zRuntimeDetach waits out the pause
                    go("DetachDone", "off")
        return out


# ------------------------------------------------------------------- checks
def passes(name, model, witnesses=None, only=None):
    t0 = time.time()
    r = explore(model, only)
    want = model.witnesses if witnesses is None else witnesses
    missing = want - r.actions
    info = f"{r.states} states, {r.edges} edges, {time.time()-t0:.1f}s"
    if r.broken:
        report("FAIL", name, f"{r.broken} violated: {' > '.join(r.trace)}")
    elif missing:
        report("FAIL", name, f"witnesses never reached: {sorted(missing)}")
    else:
        report("PASS", name, info)


def catches(name, model, invariant, kind="PASS", text=""):
    r = explore(model, (invariant,))
    if r.broken != invariant:
        report("FAIL", name, f"expected {invariant} violation, model is clean")
        return
    report(kind, name, f"{text or 'caught'} [{invariant}, {len(r.trace)} steps]")
    if VERBOSE:
        print("    " + " > ".join(r.trace))


def body(path, func):
    text = open(os.path.join(SRC, path), encoding="utf-8").read()
    m = re.search(r"func " + func + r"\(.*?\n}", text, re.S)
    return m.group(0) if m else ""


LOCAL = "packages/rt_zgc_cycle/src/z_mcc_local.cj"


def finding(name, func, evidence, model, invariant, text):
    """A probe is tied to the source: skipped when absent, FAIL when the code moved on."""
    if not os.path.isdir(SRC):
        report("SKIP", name + " source check", "runtime checkout absent")
    elif not re.search(evidence, body(LOCAL, func), re.S):
        report("FAIL", name, f"{func} changed; re-derive this probe")
        return
    catches(name, model, invariant, "FIND", text)


def consistency(cls):
    read = lambda ext: open(os.path.join(HERE, cls.spec + ext), encoding="utf-8").read()
    tla, cfg = re.sub(r"\\\*.*|\(\*.*?\*\)", "", read(".tla")), read(".cfg")
    defs = set(re.findall(r"^(\w+)(?:\(.*?\))?\s*==", tla, re.M))
    consts = set(re.findall(r"\w+", re.search(r"^CONSTANTS?(.*?)^VARIABLES?", tla, re.S | re.M).group(1)))
    given = dict(re.findall(r"^\s+(\w+) = (\w+)", cfg, re.M))
    invs = set(re.findall(r"^INVARIANT (\w+)", cfg, re.M))
    mine = {k: str(v).upper() for k, v in cls.params.items()}
    model = cls()
    errs = []
    if f"MODULE {cls.spec} " not in tla:
        errs.append("module name")
    if consts != set(given) or given != mine:
        errs.append(f"constants {sorted(set(given.items()) ^ set(mine.items()) | (consts ^ set(given)))}")
    if invs != set(model.invariants):
        errs.append(f"invariants {sorted(invs ^ set(model.invariants))}")
    seen = explore(model).actions
    lost = (invs | seen | cls.witnesses | {"Init", "Next"}) - defs
    if lost:
        errs.append(f"undefined in .tla: {sorted(lost)}")
    report("FAIL" if errs else "PASS", cls.spec + " tla/cfg/py consistency", "; ".join(errs) or
           f"{len(consts)} constants, {len(invs)} invariants, {len(seen)} actions agree")


def anchors():
    data = json.load(open(os.path.join(HERE, "anchors.json"), encoding="utf-8"))
    if not os.path.isdir(SRC):
        return report("SKIP", "anchors", "runtime checkout absent")
    bad, n = [], 0
    for spec, files in data["models"].items():
        for path, funcs in files.items():
            text = open(os.path.join(SRC, path), encoding="utf-8").read()
            for f in funcs:
                n += 1
                if not re.search(r"func " + f + r"\b", text):
                    bad.append(f"{path}:{f}")
    report("FAIL" if bad else "PASS", "anchors", f"missing {bad}" if bad else f"{n} functions found")


def main():
    RC, LR, SH = RelocateClaim, LocalRegion, SafepointHandshake
    passes("ZgcRelocateClaim", RC())
    catches("neg: non-atomic page claim", RC(AtomicClaim=False), "AtMostOneClaimant")
    catches("neg: entry published before copy", RC(CopyFirst=False), "NoPartialTable")
    catches("neg: waiter without recheck", RC(Recheck=False), "NoLostWakeup")
    catches("neg: waiter without fence", RC(Fence=False), "NoLostWakeup")
    catches("neg: waiter without fence never finishes", RC(Fence=False), "CanFinish")
    catches("neg: claim does not drain retainers", RC(Drain=False), "ExclusiveInPlace")

    passes("ZgcLocalRegion", LR())
    cap = dict(Growable=False, TrackOverflow=False, CheckOwner=False)
    catches("neg: fixed cap, ownerFA ignored", LR(**cap), "NoOuterPop")
    catches("neg: fixed cap frees live chunk", LR(**cap), "NoPrematureRelease")
    catches("neg: ownerFA ignored", LR(CheckOwner=False), "NoOuterPop")
    catches("neg: roots dropped before finalizers", LR(RootsAfterFinalizers=False), "LiveRefsVisible")

    zgc = SH()
    passes("ZgcSafepointHandshake", zgc)
    passes("ZgcSafepointHandshake sync gate", SH(UseDriver=False, UseSyncGate=True),
           {"SyncPauseEnd", "GateBack", "GateSleep", "SyncWakeAll", "LeaveInner"})
    catches("neg: premature inner leave", SH(InnerKeeps=False), "NestedLeaveSafe")
    catches("neg: resume without recheck", SH(Recheck=False), "HandshakeSound")
    catches("neg: observe before arming", SH(ArmFirst=False), "HandshakeSound")
    catches("neg: futex without value check", SH(ValueCheck=False), "NoLostWakeup")
    catches("neg: detach leaves depth behind", SH(BalanceDetach=False), "FreeSlotClean")

    finding("F1 callee store into caller's local object", "zLocalAddRoot",
            r"count \* ZLROOT_ENTRY_BYTES(?!.*[Ff]rame)", LR(StoreToOuter=True), "LiveRefsVisible",
            "root is filed under the innermost region, its End drops it while the object lives")
    finding("F2 finalizer grows the frame stack", "zMccEndLocalRegion",
            r"zRunFinalizersFrom\(.*?zLd\(frame \+ ZLF_SNAP_ROOT", LR(FinalizerOpens=True),
            "NoStaleFrameRead", "End reads its frame pointer after Start released the old array")
    finding("F3 finalizer registers a finalizer", "zRunFinalizersFrom",
            r"let count = .*ZLT_FIN_COUNT, fromIdx", LR(FinalizerRegisters=True),
            "NoDroppedFinalizer", "the late finalizer is discarded without running")
    finding("F4 exception skips an inner End", "zMccEndLocalRegion",
            r"ZLF_OWNER_FA\) != ownerFA\) \{[^}]*return 0u64", LR(ExceptionUnwinds=True),
            "NoStrandedFrame", "the dead frame stays on top, so outer Ends never match again")
    finding("F5 tasks interleave on one carrier", "zLocalThreadData", r"sysCarrierTid\(\)",
            LR(TaskInterleaves=True), "NoPrematureRelease",
            "conditional: one task's End frees another task's live local object")
    catches("F6 both pause gates raised together", SH(UseSyncGate=True), "CanFinish", "FIND",
            "latent deadlock: syncGcPauseBegin has no production caller today")

    fix = dict(StoreToOuter=True, FinalizerOpens=True, FinalizerRegisters=True, ExceptionUnwinds=True,
               RootByOwner=True, ReloadFrame=True, DrainLoop=True, EndOnUnwind=True)
    passes("ZgcLocalRegion repaired, F1-F4 environment", LR(**fix), {"FinalizerOpen", "FinalizerRegister",
           "ExceptionUnwind", "DrainAgain"})
    for cls in (RC, LR, SH):
        try:
            consistency(cls)
        except (OSError, AttributeError) as e:
            report("FAIL", cls.spec + " consistency", repr(e))
    anchors()
    print("summary: " + ", ".join(f"{v} {k}" for k, v in results.items()))
    return 1 if results["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
