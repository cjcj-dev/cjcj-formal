#!/usr/bin/env python3
"""Suite 1B: exhaustive BFS for the scheduler / loader / netpoller protocols.

Mirrors SchedWorkStealingPark.tla, LoaderDlopenUnload.tla and
NetpollerSchdfdClose.tla: transition labels, constants and invariant names are
the TLA+ identifiers, and check_specs() enforces that.  Standard library only.

Three kinds of run:
  FIXED    the intended protocol; every invariant holds, every witness is hit.
  CONTROL  one guard removed; the named invariant must be violated.
  FINDING  one constant set to what cjcj-runtime HEAD c7c74817 really does; the
           violation is a defect found by inspection of HEAD, not a control.
A FIXED pass of LoaderDlopenUnload therefore does NOT mean HEAD is clean.

"NoLostWakeup", "NoWaiterHangs" and "Progress" are checked as: every reachable
state can still reach AllDone.  The TLA+ files state the weaker quiescent form
(no enabled step => AllDone).  Memory is sequentially consistent throughout.
"""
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


class Result:
    def __init__(self):
        self.states = 0
        self.violated = {}
        self.witnesses = set()
        self.labels = set()


def explore(model, const):
    """Full reachability. Exploration continues past a violation."""
    res = Result()
    parent, order, preds = {}, [], {}
    todo = deque()
    for s in model.init(const):
        if s not in parent:
            parent[s] = None
            todo.append(s)

    def trace(s):
        path = []
        while parent[s] is not None:
            s, label = parent[s]
            path.append(label)
        return path[::-1]

    while todo:
        s = todo.popleft()
        order.append(s)
        for name, pred in model.SAFETY.items():
            if name not in res.violated and not pred(s, const):
                res.violated[name] = trace(s)
        for label, wit, t in model.step(s, const):
            res.labels.add(label)
            if wit:
                res.witnesses.add(wit)
            if t not in parent:
                parent[t] = (s, label)
                todo.append(t)
                if len(parent) > MAX_STATES:
                    raise RuntimeError("state cap exceeded: " + model.NAME)
            preds.setdefault(t, []).append(s)
    good = {s for s in order if model.all_done(s, const)}
    if good:
        res.witnesses.add("all_done")
    stack = list(good)
    while stack:
        for p in preds.get(stack.pop(), ()):
            if p not in good:
                good.add(p)
                stack.append(p)
    for s in order:
        if s not in good:
            res.violated[model.LIVE] = trace(s)
            break
    res.states = len(order)
    return res


# --------------------------------------------------------------------------
# 1. SchedWorkStealingPark
# --------------------------------------------------------------------------
Sched = namedtuple("Sched", "fl wql nw q wst wpc cj kpc rn rq xT "
                            "cur cpc idle spin need free sem")


class SchedModel:
    NAME = "SchedWorkStealingPark"
    LIVE = "NoLostWakeup"
    FIXED = dict(NullGuard=True, ParkRollback=True, CheckUnderLock=True,
                 RetireRechecks=True, StealCAS=True)

    @staticmethod
    def init(k):
        for cj in (True, False):
            yield Sched(True, "-", 0, False, "run", "w0" if cj else "w2", cj,
                        "k0", False, (), 0, ("W" if cj else "-", "-", "-"),
                        ("run" if cj else "next", "next", "slp"), 0,
                        (False,) * 3, False, (False, False, True), (False,) * 3)

    @staticmethod
    def elect(s):
        """elect(sch, 0): yields the state after the idle-lock section."""
        if any(s.spin) or s.need:
            return [(None, s)]
        if s.idle == 0:
            return [("elect_need", s._replace(need=True))]
        return [("elect_started", s._replace(
            idle=s.idle - 1, need=False, spin=put(s.spin, c, True),
            free=put(s.free, c, False), sem=put(s.sem, c, True)))
            for c in range(3) if s.free[c]]

    @classmethod
    def step(cls, s, k):
        out = []

        def add(label, t, wit=None):
            out.append((label, wit, t))

        def elect_then(label, **kw):
            for wit, t in cls.elect(s):
                add(label, t._replace(**kw), wit)

        c = s.cur.index("W") if "W" in s.cur else None
        enter = "w2" if k["CheckUnderLock"] else "wc"
        if not s.cj or (c is not None and s.cpc[c] == "run"):
            pc = s.wpc
            if pc == "w0":
                add("SpawnTask", s._replace(rn=True, wpc="w1"))
            elif pc == "w1":
                elect_then("WakeAfterSpawn", wpc=enter)
            elif pc == "wc":
                add("EarlyCheck", s._replace(wpc="w2" if s.fl else "w7"))
            elif pc == "w2":
                if not s.cj and k["NullGuard"]:
                    add("NullGuardReturn", s._replace(wpc="w7"), "null_cjthread")
                elif s.wql == "-":
                    add("WqLock", s._replace(wql="w", wpc="w3"))
            elif pc == "w3":
                add("WqCount", s._replace(nw=s.nw + 1, wpc="w4"))
            elif pc == "w4":
                if k["CheckUnderLock"] and not s.fl:
                    add("WqCallback", s._replace(nw=s.nw - 1, wql="-", wpc="w7"),
                        "callback_true_rollback")
                else:
                    add("WqCallback", s._replace(wpc="w5"))
            elif pc == "w5":
                add("WqLink", s._replace(q=True, wpc="w6"))
            elif pc == "w6":
                if s.cj:
                    add("Park", s._replace(wst="pending", wpc="wp",
                                           cur=put(s.cur, c, "-"),
                                           cpc=put(s.cpc, c, "unl")))
                elif k["ParkRollback"]:
                    add("ParkFails", s._replace(q=False, nw=s.nw - 1, wql="-",
                                                wpc="w7"))
                else:
                    add("ParkFails", s._replace(wpc="w7"))
            elif pc == "wp":
                add("Resume", s._replace(wst="run", wpc="w7"), "waiter_resumed")
            elif pc == "w7":
                if s.fl:
                    add("TryLock", s._replace(wpc=enter))
                elif s.cj:
                    add("TryLock", s._replace(fl=True, wpc="wd",
                                              cur=put(s.cur, c, "-"),
                                              cpc=put(s.cpc, c, "next")))
                else:
                    add("TryLock", s._replace(fl=True, wpc="wd"))

        if s.kpc == "k0":
            add("Release", s._replace(fl=False, kpc="k1"))
        elif s.kpc == "k1":
            add("ReadNwait", s._replace(kpc="k2" if s.nw else "kd"),
                "wake_between_nwait_and_park"
                if s.nw and s.wpc in ("w4", "w5", "w6") else None)
        elif s.kpc == "k2" and s.wql == "-":
            add("WakeLock", s._replace(wql="k", kpc="k3"))
        elif s.kpc == "k3":
            if s.q:
                add("WakePop", s._replace(q=False, nw=s.nw - 1, wql="-", kpc="k4"))
            else:
                add("WakePop", s._replace(wql="-", kpc="kd"), "wake_found_empty")
        elif s.kpc == "k4":
            if s.wst == "pending":
                add("Ready", s._replace(wst="ready", rq=s.rq + ("W",), kpc="k5"))
            else:
                add("Ready", s._replace(kpc="kd"))
        elif s.kpc == "k5":
            elect_then("WakeElect", kpc="kd")

        work = bool(s.rq) or s.rn
        for c in range(3):
            pc = s.cpc[c]

            def go(npc, **kw):
                return s._replace(cpc=put(s.cpc, c, npc), **kw)

            def take(task, **kw):
                return go("rs" if s.spin[c] else "run", cur=put(s.cur, c, task),
                          spin=put(s.spin, c, False), **kw)

            if pc == "unl":
                add("ParkUnlock", go("next", wql="-"))
            elif pc == "next":
                if c == 0 and s.rn:
                    add("TakeLocal", take("T", rn=False))
                elif s.rq:
                    add("TakeGlobal", take(s.rq[0], rq=s.rq[1:]))
                else:
                    add("NoLocalWork", go("srch"))
            elif pc == "srch":
                if any(s.spin) and not s.spin[c]:
                    add("BeginSearch", go("ret"))
                else:
                    add("BeginSearch", go("stl" if s.rn else "ret", need=False,
                                          spin=put(s.spin, c, True)))
            elif pc == "stl":
                if s.rn:
                    add("Steal", take("T", rn=False), "steal_succeeded")
                elif k["StealCAS"]:
                    add("Steal", go("ret"), "steal_lost_race")
                else:
                    add("Steal", take("T"))
            elif pc == "rs":
                elect_then("ResetSpinning", cpc=put(s.cpc, c, "run"))
            elif pc == "run" and s.cur[c] == "T":
                add("RunTask", go("next", cur=put(s.cur, c, "-"), xT=s.xT + 1))
            elif pc == "ret":
                if not s.spin[c] and s.need:
                    add("TryRetire", go("next", need=False,
                                        spin=put(s.spin, c, True)), "need_consumed")
                elif (c == 0 and s.rn) or (k["RetireRechecks"] and s.rq):
                    add("TryRetire", go("next"))
                else:
                    add("TryRetire", go("probe", idle=s.idle + 1,
                                        spin=put(s.spin, c, False)))
            elif pc == "probe":
                if not (k["RetireRechecks"] and work) or any(s.spin) or s.need:
                    add("Probe", go("fl"))
                elif s.idle == 0:
                    add("Probe", go("fl", need=True))
                else:
                    add("Probe", go("next", idle=s.idle - 1,
                                    spin=put(s.spin, c, True)), "probe_recovers_work")
            elif pc == "fl":
                add("JoinFreeList", go("rechk", free=put(s.free, c, True)))
            elif pc == "rechk":
                if k["RetireRechecks"] and work:
                    elect_then("Recheck", cpc=put(s.cpc, c, "slp"))
                else:
                    add("Recheck", go("slp"))
            elif pc == "slp" and s.sem[c]:
                add("Awaken", go("next", sem=put(s.sem, c, False)))
        return out

    @staticmethod
    def all_done(s, k):
        return (s.wpc == "wd" and s.kpc == "kd" and not s.rn and not s.rq
                and s.xT == (1 if s.cj else 0) and s.wql == "-" and s.nw == 0
                and not s.need and s.cpc == ("slp",) * 3 and not any(s.sem))

    OWNS_P = ("run", "next", "srch", "stl", "rs", "ret", "unl")
    SAFETY = {
        "LockReleasedOnReturn": lambda s, k: not (
            s.wpc in ("w7", "wd") and s.wql == "w"),
        "NwaitMatchesQueue": lambda s, k: s.wql != "-" or s.nw == int(s.q),
        "NoDoubleExecution": lambda s, k: (
            s.xT + int(s.rn) + s.cur.count("T") <= 1
            and s.rq.count("W") + s.cur.count("W") <= 1),
        "ProcessorConservation": lambda s, k: s.idle + sum(
            1 for c in range(3)
            if s.cpc[c] in SchedModel.OWNS_P or s.sem[c]) == 2,
    }
    WITNESSES = {"wake_between_nwait_and_park", "callback_true_rollback",
                 "null_cjthread", "waiter_resumed", "elect_need", "elect_started",
                 "need_consumed", "steal_succeeded", "steal_lost_race",
                 "probe_recovers_work", "all_done"}
    CONTROLS = [
        ("null CJThread park: no guard, no rollback",
         dict(NullGuard=False, ParkRollback=False), "LockReleasedOnReturn"),
        ("condition checked before NWAIT is published",
         dict(CheckUnderLock=False), "NoLostWakeup"),
        ("carrier retires without the last work check",
         dict(RetireRechecks=False), "NoLostWakeup"),
        ("runnext steal without CAS", dict(StealCAS=False), "NoDoubleExecution"),
    ]
    VARIANTS = [("park rollback alone is sufficient", dict(NullGuard=False))]
    FINDINGS = []


# --------------------------------------------------------------------------
# 2. LoaderDlopenUnload
# --------------------------------------------------------------------------
Load = namedtuple("Load", "ex refs inst regd pins pkl ini busy lpc cap upc "
                          "exC pinC regC mapC cpc tr rpc rs red gpc cur slab1 ed bad")


class LoaderModel:
    NAME = "LoaderDlopenUnload"
    LIVE = "Progress"
    FIXED = dict(ReVerify=True, PinSnapshot=True, PurgeDrains=True,
                 GrowDrains=True, BindWaitsForClosing=True,
                 BindDropsDuplicate=True, PinSnapshotChildren=True,
                 Loaders=2, ChildUnload=True, TimActors=True)

    @staticmethod
    def init(k):
        lpc = tuple("l0" if i < k["Loaders"] else "ld" for i in range(2))
        for loaded in (False, True):
            n = int(loaded)
            yield Load(n, n, n, loaded, 0, False, False, False, lpc, (0, 0), "u0",
                       1, 0, True, True, "c0" if k["ChildUnload"] else "cd",
                       0, "r0" if k["TimActors"] else "rd", 0, 0,
                       "g0" if k["TimActors"] else "gd", 1, True, (n, 0),
                       frozenset())

    @staticmethod
    def step(s, k):
        out = []

        def add(label, t, wit=None):
            out.append((label, wit, t))

        def bad(cond, what):
            return s.bad | {what} if cond else s.bad

        def reg(inst):
            """loaderLibraryOnLoad if the image slot is missing."""
            return {} if s.regd else dict(regd=True, ed=put(s.ed, s.cur - 1, inst))

        for i in range(2):
            pc = s.lpc[i]

            def go(npc, **kw):
                return s._replace(lpc=put(s.lpc, i, npc), **kw)

            if pc == "l0":
                npc = "l1" if s.ex == 0 else "ld" if s.ex == 2 or s.pkl else "l3"
                add("CheckCatalog", go(npc))
            elif pc == "l1":
                inst = s.inst + (1 if s.refs == 0 else 0)
                add("Dlopen", go("l2", refs=s.refs + 1, inst=inst, **reg(inst)),
                    "dlopen_during_unload" if s.ex == 2 else None)
            elif pc == "l2":
                if s.ex == 0:
                    add("Bind", go("l3", ex=1, pkl=False, ini=False, **reg(s.inst)))
                elif s.ex == 1:
                    add("Bind", go("l3", refs=s.refs - int(k["BindDropsDuplicate"]),
                                   **reg(s.inst)), "duplicate_bind")
                elif not k["BindWaitsForClosing"]:
                    add("Bind", go("l3", bad=bad(True, "bind"), **reg(s.inst)))
            elif pc == "l3":
                add("Relookup", go("l4", cap=put(s.cap, i, s.inst))
                    if s.ex != 0 and s.regd else go("ld"))
            elif pc == "l4":
                if s.ex != 1:
                    add("InitBegin", go("ld"), "init_sees_closed_entry")
                elif s.ini:
                    add("InitBegin", go("l6"))
                elif not s.busy:
                    add("InitBegin", go("l5", busy=True))
            elif pc == "l5":
                add("InitEnd", go("l6", ini=True, busy=False,
                                  bad=bad(s.refs == 0, "uaf")))
            elif pc == "l6":
                if k["ReVerify"] and (s.ex != 1 or s.cap[i] != s.inst):
                    add("Reverify", go("ld"), "reverify_rejects")
                else:
                    add("Reverify", go("l7", pkl=True,
                                       pins=s.pins + int(k["PinSnapshot"]),
                                       bad=bad(s.ex != 1, "slot")))
            elif pc == "l7":
                b = bad(s.refs == 0 or s.cap[i] != s.inst, "uaf")
                wit = "snapshot_while_unload_drains" if s.upc == "u1" else None
                if k["PinSnapshotChildren"]:
                    if s.exC == 1:
                        add("SnapshotRoot", go("l8", pinC=s.pinC + 1, bad=b), wit)
                    else:
                        add("SnapshotRoot", go("l9", bad=b), wit)
                else:
                    add("SnapshotRoot", go("l8" if s.regC else "l9", bad=b), wit)
            elif pc == "l8":
                add("SnapshotChild", go("l9", bad=bad(not s.mapC, "uaf"),
                                        pinC=s.pinC - int(k["PinSnapshotChildren"])),
                    "child_unload_waits" if s.cpc == "c1" else None)
            elif pc == "l9":
                add("Unpin", go("ld", pins=max(0, s.pins - int(k["PinSnapshot"]))),
                    "snapshot_done")

        if s.upc == "u0":
            if s.ex == 1 and not s.busy:
                add("UnloadBegin", s._replace(ex=2, upc="u1"))
            else:
                add("UnloadBegin", s._replace(upc="ud"))
        elif s.upc == "u1" and s.pins == 0:
            add("UnloadDrain", s._replace(upc="u2"))
        elif s.upc == "u2":
            add("PurgeImage", s._replace(regd=False, ed=put(s.ed, s.cur - 1, 0),
                                         upc="u3"))
        elif s.upc == "u3" and (s.tr == 0 or not k["PurgeDrains"]):
            add("PurgeDrain", s._replace(upc="u4"))
        elif s.upc == "u4":
            held = ((s.rpc == "r3" and s.red == s.inst)
                    or any(s.lpc[i] in ("l7", "l8", "l9") and s.cap[i] == s.inst
                           for i in range(2)))
            add("Dlclose", s._replace(refs=s.refs - 1, upc="u5",
                                      bad=bad(s.refs == 1 and held, "unmap")),
                "unmapped" if s.refs == 1 else "dlclose_keeps_mapping")
        elif s.upc == "u5":
            add("RetireEntry", s._replace(ex=0, pins=0, pkl=False, ini=False,
                                          upc="ud"))

        if s.cpc == "c0":
            add("ChildCloseBegin", s._replace(exC=2, cpc="c1"))
        elif s.cpc == "c1" and s.pinC == 0:
            add("ChildDrain", s._replace(cpc="c2"))
        elif s.cpc == "c2":
            add("ChildUnregister", s._replace(regC=False, cpc="c3"))
        elif s.cpc == "c3":
            add("ChildUnmap", s._replace(exC=0, mapC=False, cpc="cd",
                                         bad=bad("l8" in s.lpc, "child")))

        if s.rpc == "r0":
            add("TimPin", s._replace(tr=1, rpc="r1"))
        elif s.rpc == "r1":
            add("TimLoadList", s._replace(rs=s.cur, rpc="r2"))
        elif s.rpc == "r2":
            red = s.ed[s.rs - 1]
            add("TimReadSlab", s._replace(red=red, rpc="r3" if red else "r4",
                                          bad=bad(s.rs == 1 and not s.slab1, "uaf")),
                "reader_overlaps_growth" if s.rs != s.cur else None)
        elif s.rpc == "r3":
            add("TimDeref", s._replace(rpc="r4", bad=bad(
                s.refs == 0 or s.red != s.inst, "uaf")),
                "purge_waits_for_reader" if s.upc == "u3" else None)
        elif s.rpc == "r4":
            add("TimUnpin", s._replace(tr=0, rpc="rd"))

        if s.gpc == "g0":
            add("GrowOuterSlab", s._replace(cur=2, ed=(s.ed[0], s.ed[0]), gpc="g1"))
        elif s.gpc == "g1" and (s.tr == 0 or not k["GrowDrains"]):
            add("GrowDrain", s._replace(gpc="g2"))
        elif s.gpc == "g2":
            add("UnmapRetiredSlab", s._replace(
                slab1=False, gpc="gd",
                bad=bad(s.rpc == "r2" and s.rs == 1, "slab")), "slab_unmapped")
        return out

    @staticmethod
    def all_done(s, k):
        return (s.lpc == ("ld", "ld") and s.upc == "ud" and s.cpc == "cd"
                and s.rpc == "rd" and s.gpc == "gd")

    SAFETY = {
        "NoUnmapWhilePinned": lambda s, k: "unmap" not in s.bad,
        "NoChildUnmapDuringSnapshot": lambda s, k: "child" not in s.bad,
        "RetiredSlabNotUnmappedWhileRead": lambda s, k: "slab" not in s.bad,
        "NoFlagWriteToRetiredSlot": lambda s, k: "slot" not in s.bad,
        "NoBindToClosingEntry": lambda s, k: "bind" not in s.bad,
        "NoUseAfterUnmap": lambda s, k: "uaf" not in s.bad,
        "NoLeakedHandle": lambda s, k: (
            not LoaderModel.all_done(s, k) or s.refs == int(s.ex == 1)),
    }
    WITNESSES = {"dlopen_during_unload", "duplicate_bind", "init_sees_closed_entry",
                 "reverify_rejects", "snapshot_while_unload_drains",
                 "child_unload_waits", "snapshot_done", "unmapped",
                 "dlclose_keeps_mapping", "reader_overlaps_growth",
                 "purge_waits_for_reader", "slab_unmapped", "all_done"}
    NOTIM = dict(TimActors=False)
    ONE = dict(Loaders=1, ChildUnload=False)
    CONTROLS = [
        ("LoadPackage writes PKG_LOADED without re-lookup",
         dict(ReVerify=False, **NOTIM), "NoFlagWriteToRetiredSlot"),
        ("LoadPackage snapshots without a reader pin",
         dict(PinSnapshot=False, **NOTIM), "NoUnmapWhilePinned"),
        ("purge does not drain TIM_OFF_READERS",
         dict(PurgeDrains=False, **ONE), "NoUnmapWhilePinned"),
        ("retired outer slab unmapped without draining",
         dict(GrowDrains=False, **ONE), "RetiredSlabNotUnmappedWhileRead"),
    ]
    VARIANTS = []
    FINDINGS = [
        ("F1 loaderBindLibraryImage binds onto a CLOSING entry",
         dict(BindWaitsForClosing=False, ChildUnload=False, **NOTIM),
         "NoBindToClosingEntry"),
        ("F2 buildPackageSnapshot reads sub-packages of unpinned libraries",
         dict(PinSnapshotChildren=False, Loaders=1, **NOTIM),
         "NoChildUnmapDuringSnapshot"),
        ("F3 concurrent loads leak the duplicate dlopen reference",
         dict(BindDropsDuplicate=False, ChildUnload=False, **NOTIM),
         "NoLeakedHandle"),
    ]


# --------------------------------------------------------------------------
# 3. NetpollerSchdfdClose
# --------------------------------------------------------------------------
Net = namedtuple("Net", "act ref closing flag p woken apc ev dpc cqq cqw spc "
                        "attached closes bad")


class NetModel:
    NAME = "NetpollerSchdfdClose"
    LIVE = "NoWaiterHangs"
    FIXED = dict(ClaimCAS=True, CloseWakes=True, CloseDrains=True,
                 DrainCheckUnderLock=True, FlagRecheck=True)

    @staticmethod
    def init(k):
        for ev in (0, 1):  # readiness may never arrive
            yield Net("live", 1, False, (False, False), ("nowait",) * 2,
                      (False, False), ("a0",) * 2, (ev, ev), ("d0",) * 2, None,
                      (False, False), "s0", True, 0, False)

    @staticmethod
    def step(s, k):
        out = []

        def add(label, t, wit=None):
            out.append((label, wit, t))

        def pin():
            return s.act == "live" and s.ref > 0 and not s.closing

        def unblock(t, d, ready):
            """pollUnblock: the CAS winner owns the parked task."""
            nxt = "ready" if ready else "nowait"
            if t.p[d] in ("ready", nxt):
                return t
            woken = put(t.woken, d, True) if t.p[d] == "parked" else t.woken
            return t._replace(p=put(t.p, d, nxt), woken=woken)

        def drop_wake(t):
            """schedLiveWaitqueueWakeOne(entry + FD_CLOSE_QUEUE)."""
            if t.cqq is None:
                return t
            return t._replace(cqq=None, cqw=put(t.cqw, t.cqq, True))

        for d in range(2):
            pc = s.apc[d]

            def go(npc, **kw):
                return s._replace(apc=put(s.apc, d, npc), **kw)

            if pc == "a0":
                add("Pin", go("a2", ref=s.ref + 1) if pin() else go("ad"),
                    None if pin() else "pin_rejected")
            elif pc == "a2":
                add("PinRecheck", go("a3" if s.act == "live" else "a8"),
                    None if s.act == "live" else "pin_lost_to_close")
            elif pc == "a3":
                add("CheckClosing", go("a8" if s.closing else "a4"))
            elif pc == "a4":
                if s.p[d] == "ready":
                    add("PublishWait", go("a8", p=put(s.p, d, "nowait")),
                        "ready_before_wait")
                else:
                    add("PublishWait", go("a5", p=put(s.p, d, "wait")))
            elif pc == "a5":
                if k["FlagRecheck"] and s.flag[d]:
                    p = "nowait" if s.p[d] == "wait" else s.p[d]
                    add("RecheckFlag", go("a8", p=put(s.p, d, p)),
                        "close_seen_after_publish")
                else:
                    add("RecheckFlag", go("a6"))
            elif pc == "a6":
                if s.p[d] == "wait":
                    add("ParkWaiter", go("a7", p=put(s.p, d, "parked")))
                else:
                    add("ParkWaiter", go("a7r"), "park_aborted")
            elif pc == "a7" and s.woken[d]:
                add("ResumeWaiter", go("a7r", woken=put(s.woken, d, False)),
                    "woken_by_close" if s.p[d] == "nowait" else "woken_by_ready")
            elif pc == "a7r":
                p = "nowait" if s.p[d] == "ready" else s.p[d]
                add("ConsumeReady", go("a8", p=put(s.p, d, p)))
            elif pc == "a8":
                last = s.closing and s.ref == 2
                add("DropRef", go("a9" if last else "ad", ref=s.ref - 1))
            elif pc == "a9":
                add("WakeCloser", drop_wake(go("ad")),
                    "closer_woken" if s.cqq is not None else None)
            if s.ev[d] and s.attached:
                add("PollReady", unblock(s._replace(ev=put(s.ev, d, 0)), d, True))

        for c in range(2):
            pc = s.dpc[c]

            def go(npc, **kw):
                return s._replace(dpc=put(s.dpc, c, npc), **kw)

            if pc == "d0":
                if s.act != "live":
                    add("ClaimClose", go("dd"), "second_close_rejected")
                elif k["ClaimCAS"]:
                    add("ClaimClose", go("d1", act="busy"))
                else:
                    add("ClaimClose", go("d0b"))
            elif pc == "d0b":
                add("ClaimStore", go("d1", act="busy"))
            elif pc == "d1":
                if s.closing or not k["CloseWakes"]:
                    add("MarkClosing", go("d4", closing=True))
                else:
                    add("MarkClosing", go("d2r", closing=True))
            elif pc in ("d2r", "d2w"):
                d = 0 if pc == "d2r" else 1
                add("FlagClosing", go("d3r" if d == 0 else "d3w",
                                      flag=put(s.flag, d, True)))
            elif pc in ("d3r", "d3w"):
                d = 0 if pc == "d3r" else 1
                add("CancelWaiter", unblock(go("d2w" if d == 0 else "d4"), d, False),
                    "close_hits_unparked_wait" if s.p[d] == "wait" else None)
            elif pc == "d4":
                if s.ref <= 1 or not k["CloseDrains"]:
                    add("DrainCheck", go("d7"))
                else:
                    add("DrainCheck", go("d5"))
            elif pc == "d5":
                if k["DrainCheckUnderLock"] and s.ref <= 1:
                    add("ParkCloser", go("d4"), "drain_callback_true")
                elif s.cqq is None:
                    add("ParkCloser", go("d6", cqq=c))
            elif pc == "d6" and s.cqw[c]:
                add("ResumeCloser", go("d4", cqw=put(s.cqw, c, False)))
            elif pc == "d7":
                add("Detach", go("d8", attached=False, ref=0, act="free"))
            elif pc == "d8":
                held = any(x not in ("a0", "a9", "ad") for x in s.apc)
                add("OsClose", go("dd", closes=s.closes + 1, bad=s.bad or held))

        if s.spc == "s0":
            add("WakeAllPin", s._replace(ref=s.ref + 1, spc="s1") if pin()
                else s._replace(spc="sd"))
        elif s.spc == "s1":
            add("WakeAllMark", s._replace(closing=True,
                                          spc="s8" if s.closing else "s2"))
        elif s.spc in ("s2", "s4"):
            add("WakeAllFlag", s._replace(flag=put(s.flag, int(s.spc == "s4"), True),
                                          spc="s3" if s.spc == "s2" else "s5"))
        elif s.spc in ("s3", "s5"):
            add("WakeAllCancel", unblock(
                s._replace(spc="s4" if s.spc == "s3" else "s8"),
                int(s.spc == "s5"), False), "shutdown_wakes")
        elif s.spc == "s8":
            last = s.closing and s.ref == 2
            add("WakeAllDrop", s._replace(ref=s.ref - 1, spc="s9" if last else "sd"))
        elif s.spc == "s9":
            add("WakeAllWakeCloser", drop_wake(s._replace(spc="sd")))
        return out

    @staticmethod
    def all_done(s, k):
        return (s.apc == ("ad", "ad") and s.dpc == ("dd", "dd") and s.spc == "sd"
                and s.closes >= 1)

    SAFETY = {
        "NoDoubleClose": lambda s, k: s.closes <= 1,
        "NoCloseWhileReferenced": lambda s, k: not s.bad,
        "WaitqueueConsistent": lambda s, k: (
            all((s.p[d] == "parked") == (s.apc[d] == "a7" and not s.woken[d])
                for d in range(2))
            and all((s.cqq == c) == (s.dpc[c] == "d6" and not s.cqw[c])
                    for c in range(2))),
    }
    WITNESSES = {"pin_rejected", "pin_lost_to_close", "ready_before_wait",
                 "close_seen_after_publish", "park_aborted", "woken_by_close",
                 "woken_by_ready", "closer_woken", "second_close_rejected",
                 "close_hits_unparked_wait", "drain_callback_true",
                 "shutdown_wakes", "all_done"}
    CONTROLS = [
        ("close does not wake parked waiters", dict(CloseWakes=False),
         "NoWaiterHangs"),
        ("LIVE -> BUSY claimed without CAS", dict(ClaimCAS=False), "NoDoubleClose"),
        ("OS close without draining references", dict(CloseDrains=False),
         "NoCloseWhileReferenced"),
        ("closer parks without rechecking the reference count",
         dict(DrainCheckUnderLock=False), "NoWaiterHangs"),
        ("waiter does not recheck closing after publishing WAIT",
         dict(FlagRecheck=False), "NoWaiterHangs"),
    ]
    VARIANTS = []
    FINDINGS = []


# --------------------------------------------------------------------------
# Specification and anchor consistency
# --------------------------------------------------------------------------
MODELS = (SchedModel, LoaderModel, NetModel)


def strip_comments(text):
    text = re.sub(r"\(\*.*?\*\)", " ", text, flags=re.S)
    return re.sub(r"\\\*[^\n]*", " ", text)


def check_specs(model, labels):
    """cfg <-> tla <-> python identifier agreement. Returns a list of errors."""
    errors = []
    base = os.path.join(HERE, model.NAME)
    try:
        with open(base + ".tla") as f:
            tla = f.read()
        with open(base + ".cfg") as f:
            cfg = strip_comments(f.read())
    except OSError as e:
        return [str(e)]
    if not re.search(r"^-{4,} MODULE " + model.NAME + r" -{4,}$", tla, re.M):
        errors.append("module header")
    if not re.search(r"^={4,}$", tla, re.M):
        errors.append("module terminator")
    tla = strip_comments(tla)
    defs = set(re.findall(r"^(\w+)(?:\([^)]*\))?\s*==", tla, re.M))

    def names(kw):
        m = re.search(r"^" + kw + r"S?\s+(.*?)(?=\n\s*\n|\n\w+(?:\([^)]*\))?\s*==)",
                      tla, re.M | re.S)
        return set(re.findall(r"\w+", m.group(1))) if m else set()

    consts, variables = names("CONSTANT"), names("VARIABLE")
    given = dict(re.findall(r"^\s+(\w+)\s*=\s*(\S+)", cfg, re.M))
    if set(given) != consts:
        errors.append("cfg constants %s != tla %s" % (sorted(given), sorted(consts)))
    want = {n: str(v).upper() for n, v in model.FIXED.items()}
    if given != want:
        errors.append("cfg constants %s != python %s" % (given, want))
    for kw in ("INIT", "NEXT"):
        m = re.search(r"^" + kw + r"\s+(\w+)", cfg, re.M)
        if not m or m.group(1) not in defs:
            errors.append(kw + " undefined")
    invs = set(re.findall(r"^INVARIANT\s+(\w+)", cfg, re.M))
    if invs - defs - {""}:
        errors.append("undefined invariants %s" % sorted(invs - defs))
    if invs != set(model.SAFETY) | {model.LIVE}:
        errors.append("cfg invariants %s differ from python" % sorted(invs))
    if labels - defs:
        errors.append("python actions missing in tla %s" % sorted(labels - defs))
    m = re.search(r"^vars\s*==\s*<<(.*?)>>", tla, re.M | re.S)
    if not m or set(re.findall(r"\w+", m.group(1))) != variables:
        errors.append("vars tuple != VARIABLES")
    code = re.sub(r"\(\*.*?\*\)|\\\*[^\n]*", "", tla, flags=re.S)
    if "*)" in code or "(*" in code:
        errors.append("comment closed early or left open")
    for a, b in ("()", "[]", "{}"):
        if tla.count(a) != tla.count(b):
            errors.append("unbalanced " + a + b)
    if tla.count("<<") != tla.count(">>"):
        errors.append("unbalanced << >>")
    errors += frame_errors(tla, defs, variables)
    return errors


def frame_errors(tla, defs, variables):
    """Every atomic action must prime or frame each variable."""
    chunks = re.split(r"^(?=\w+(?:\([^)]*\))?\s*==)", tla, flags=re.M)
    body = {}
    for c in chunks:
        m = re.match(r"(\w+)(?:\([^)]*\))?\s*==", c)
        if m:
            body[m.group(1)] = c[m.end():]

    def expand(name, seen=()):  # tuple definitions may nest
        words, got = set(re.findall(r"\w+", body[name])), set()
        for w in (words & defs) - set(seen) - {name}:
            got |= expand(w, seen + (name,))
        return got | (words & variables)

    def assigned(name, seen=()):
        text, got = body[name], set()
        got |= set(re.findall(r"\b(\w+)'", text)) & variables
        for u in re.findall(r"UNCHANGED\s*(<<.*?>>|\w+)", text, re.S):
            for w in re.findall(r"\w+", u):
                if w in variables:
                    got.add(w)
                elif w in body:
                    got |= expand(w)
        for w in set(re.findall(r"\b\w+\b", text)) & defs - set(seen) - {name}:
            if "'" in body[w] or "UNCHANGED" in body[w]:
                got |= assigned(w, seen + (name,))
        return got

    errors = []
    step = body.get("Step", "")
    sets = set(re.findall(r"\\in\s+(\w+)", step))
    actions = (set(re.findall(r"\b\w+\b", step)) & defs) - sets
    if not actions:
        errors.append("Step lists no actions")
    for a in sorted(actions):
        missing = variables - assigned(a)
        if missing:
            errors.append("action %s does not frame %s" % (a, sorted(missing)))
    return errors


def check_anchors():
    errors = []
    with open(os.path.join(HERE, "anchors.json")) as f:
        data = json.load(f)
    if set(data["models"]) != {m.NAME for m in MODELS}:
        errors.append("anchors.json model set")
    root = os.environ.get("CJ_RUNTIME_SRC", data["source_root"])
    if not os.path.isdir(root):
        return errors, "source tree absent, function grep skipped"
    count = 0
    for name, entry in data["models"].items():
        for a in entry["anchors"]:
            path = os.path.join(root, a["file"])
            if not os.path.isfile(path):
                errors.append("%s: missing %s" % (name, a["file"]))
                continue
            with open(path, encoding="utf-8") as f:
                text = f.read()
            for fn in a["functions"]:
                count += 1
                if not re.search(r"\bfunc " + re.escape(fn) + r"\(", text):
                    errors.append("%s: no func %s in %s" % (name, fn, a["file"]))
            for sym in a.get("symbols", ()):
                count += 1
                if not re.search(r"\b" + re.escape(sym) + r"\b", text):
                    errors.append("%s: no symbol %s in %s" % (name, sym, a["file"]))
    return errors, "%d anchors resolved" % count


def main():
    failures = 0

    def report(ok, text):
        nonlocal failures
        failures += not ok
        print(("PASS " if ok else "FAIL ") + text, flush=True)

    findings = []
    for model in MODELS:
        print("== " + model.NAME)
        labels = set()
        runs = [("FIXED", "protocol", {}, None)]
        runs += [("FIXED", n, o, None) for n, o in model.VARIANTS]
        runs += [("CONTROL", n, o, inv) for n, o, inv in model.CONTROLS]
        runs += [("FINDING", n, o, inv) for n, o, inv in model.FINDINGS]
        for kind, name, override, expect in runs:
            start = time.time()
            r = explore(model, dict(model.FIXED, **override))
            labels |= r.labels
            info = "%s %s: %d states, %.1fs" % (kind, name, r.states,
                                                time.time() - start)
            if expect is None:
                missing = (model.WITNESSES - r.witnesses) if not override else set()
                ok = not r.violated and not missing
                report(ok, info + ("" if ok else " violated=%s missing=%s" % (
                    r.violated, sorted(missing))))
            else:
                ok = expect in r.violated
                report(ok, info + ", %s %s (all: %s)" % (
                    expect, "violated as expected" if ok else "NOT violated",
                    ", ".join(sorted(r.violated)) or "none"))
                if ok and kind == "FINDING":
                    findings.append((name, expect, r.violated[expect]))
        errs = check_specs(model, labels)
        report(not errs, "SPEC tla/cfg/python identifiers" +
               ("" if not errs else ": " + "; ".join(errs)))
    print("== anchors")
    try:
        errs, note = check_anchors()
    except (OSError, ValueError, KeyError) as e:
        errs, note = [repr(e)], ""
    report(not errs, "ANCHORS " + note + "; ".join(errs))
    print("\nFINDINGS in cjcj-runtime HEAD c7c74817 (by inspection, not reproduced "
          "at runtime):")
    for name, inv, path in findings:
        print("  %s\n    violates %s; shortest trace: %s" % (
            name, inv, " -> ".join(path)))
    print("\nThe FIXED loader model assumes fixes for these; HEAD does not have them.")
    print("RESULT: " + ("100% PASS" if not failures else "%d FAILED" % failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
