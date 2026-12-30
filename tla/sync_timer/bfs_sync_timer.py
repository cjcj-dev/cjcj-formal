#!/usr/bin/env python3
"""Exhaustive BFS mirror of SyncPrimitives.tla and TimerHeapCancel.tla.

Runs the committed .cfg bounds through a pure-Python port of both specs,
checks every invariant and coverage witness, requires each negative control to
break its invariant, and prints non-fatal [FIND] probes for the real source.

usage: bfs_sync_timer.py [--rt DIR]
exit:  0 all checks pass, 1 on any failure
"""
import argparse
import json
import re
import sys
import time
from collections import namedtuple
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent


def put(t, i, v):
    return t[:i] + (v,) + t[i + 1:]


# --------------------------------------------------------------- SyncPrimitives
SPINNING, STARVING, LOCKED, UNIT = 1, 2, 4, 8
Sync = namedtuple("Sync", "prog pc ops word sem semw mq spinner starved seq condw cq "
                          "seqb gen timer res fdone wqinit bad")
SCENARIOS = ("LLL", "WNL", "WWN", "WWB", "AAR", "FFC")
T3 = (0, 1, 2)


def sync_init(c, scenarios=SCENARIOS):
    pc = {"A": "semfast", "R": "post", "F": "fenter", "C": "fcomplete"}
    ops = {"L": c["MaxOps"], "W": 2, "R": 2}
    f3, z3, n3 = (False,) * 3, (0,) * 3, ("none",) * 3
    return [Sync(p, tuple(pc.get(r, "try") for r in p), tuple(ops.get(r, 1) for r in p),
                 0, 0, 0, (), f3, f3, 0, 0, (), z3, z3, n3, n3, False, False, False)
            for p in scenarios]


def sync_next(s, c):
    out = []
    for t in T3:
        pc, role, w, ops = s.pc[t], s.prog[t], s.word, s.ops[t]
        if s.timer[t] == "armed":
            out.append((f"TimerFire({t+1})", s._replace(timer=put(s.timer, t, "running"))))
        elif s.timer[t] == "running":
            tm = put(s.timer, t, "none")
            out.append((f"TimerCallback({t+1})", s._replace(
                cq=tuple(x for x in s.cq if x != t), timer=tm, pc=put(s.pc, t, "ctimeout"))
                if pc == "cparked" else s._replace(timer=tm, bad=True)))
        if pc in ("done", "parked", "cparked", "fparked"):
            continue

        def go(name, to, **kw):
            out.append((f"{name}({t+1})", s._replace(pc=put(s.pc, t, to), **kw)))

        if role == "W" and ops == 1:
            cont = "cloop" if c["SeqBeforeUnlock"] else "cseqlate"
        else:
            cont = "done" if ops == 0 else {"L": "try", "R": "post"}.get(role, "done")
        granted = "done" if role == "A" else "woken"
        notified = "done" if role == "C" else "unlock"

        if pc == "try":
            base = w & ~SPINNING if s.spinner[t] else w
            nospin, barge = put(s.spinner, t, False), c["StarvingExcludesBarging"]
            if not w & LOCKED and (not w & STARVING or not barge):
                go("LockAcquire", "cs", word=base | LOCKED, spinner=nospin,
                   starved=put(s.starved, t, False))
            if w & LOCKED and not w & STARVING and not s.spinner[t] and w >= UNIT and not w & SPINNING:
                go("SpinClaim", "try", word=w + SPINNING, spinner=put(s.spinner, t, True))
            if w & LOCKED or (w & STARVING and barge):
                nw = base + UNIT
                if s.starved[t] and w & LOCKED:
                    nw |= STARVING
                go("LockEnqueue", "semfast", word=nw, spinner=nospin)
        elif pc == "woken":
            for late in {s.starved[t], True}:
                sv = put(s.starved, t, late)
                if not w & STARVING:
                    go("Woken", "try", starved=sv, spinner=put(s.spinner, t, True))
                else:
                    go("Woken", "handlast" if not late or w < 2 * UNIT else "hand", starved=sv)
        elif pc in ("hand", "handlast"):
            go("Handoff", "cs", word=w + LOCKED - UNIT - (STARVING if pc == "handlast" else 0),
               starved=put(s.starved, t, False))
        elif pc == "unlock":
            r = w - LOCKED
            go("UnlockSub", cont if r < UNIT else "post" if r & STARVING else
               cont if r & SPINNING else "reserve", word=r)
        elif pc == "reserve":
            if w < UNIT or w & (LOCKED | SPINNING | STARVING):
                go("UnlockReserve", cont)
            else:
                go("UnlockReserve", "post", word=w - UNIT + SPINNING)
        elif pc == "semfast":
            if s.sem:
                go("SemFast", granted, sem=s.sem - 1)
            else:
                go("SemFast", "semreg")
        elif pc == "semreg":
            go("SemRegister", "semcheck", semw=s.semw + 1)
        elif pc in ("semcheck", "semretry"):
            name = "SemCheck" if pc == "semcheck" else "SemRetry"
            if s.sem:
                go(name, "semunreg", sem=s.sem - 1)
            else:
                go(name, "sempark")
        elif pc == "sempark":
            if s.sem and c["ParkRechecks"]:
                go("SemPark", "semretry")
            else:
                go("SemPark", "parked", mq=s.mq + (t,))
        elif pc == "semunreg":
            go("SemUnregister", granted, semw=s.semw - 1)
        elif pc in ("post", "postwake", "postquiet"):
            if pc == "post" and not c["PostBeforeWaiterCheck"]:
                go("SemPost", "postwake" if s.semw else "postquiet")
            else:
                to = ("postcheck" if pc == "post" else "wakeone" if pc == "postwake" else
                      cont if role != "R" else "post" if ops > 1 else "done")
                go("SemPost", to, sem=s.sem + 1, ops=put(s.ops, t, ops - 1) if role == "R" else s.ops)
        elif pc == "postcheck":
            go("SemPostCheck", "wakeone" if s.semw else cont)
        elif pc == "wakeone":
            if not s.mq:
                go("SemWakeOne", cont)
            else:
                out.append((f"SemWakeOne({t+1})", s._replace(
                    mq=s.mq[1:], pc=put(put(s.pc, s.mq[0], "semretry"), t, cont))))
        elif pc == "cs":
            if role == "L":
                go("CriticalSection", "unlock", ops=put(s.ops, t, ops - 1))
            elif role == "W" and ops == 2:
                go("CriticalSection", "creg", ops=put(s.ops, t, 1), gen=put(s.gen, t, s.seq),
                   seqb=put(s.seqb, t, s.seq))
            elif role == "W":
                go("CriticalSection", "unlock")
            else:
                go("CriticalSection", "ncheck", ops=put(s.ops, t, 0), seq=s.seq + 1)
        elif pc == "creg":
            go("CondRegister", "unlock", condw=s.condw + 1)
        elif pc == "cseqlate":
            go("CondSeqLate", "cloop", seqb=put(s.seqb, t, s.seq))
        elif pc == "cloop":
            if s.seq != s.seqb[t]:
                go("CondLoop", "cunreg", res=put(s.res, t, "notified"))
            else:
                go("CondLoop", "cpark")
                go("CondLoop", "cunreg", res=put(s.res, t, "timeout"))
        elif pc == "cpark":
            if s.seq != s.seqb[t] and c["ParkRechecks"]:
                go("CondPark", "cloop")
            else:
                go("CondPark", "cparked", cq=s.cq + (t,), timer=put(s.timer, t, "armed"))
        elif pc == "ctimeout":
            go("CondTimeout", "cunreg",
               res=put(s.res, t, "notified" if s.seq != s.seqb[t] else "timeout"))
        elif pc == "cunreg":
            go("CondUnregister", "try", condw=s.condw - 1, ops=put(s.ops, t, 0))
        elif pc == "ncheck":
            go("NotifyCheck", "nwake" if s.condw else notified)
        elif pc == "nwake":
            ok = [x for x in s.cq if s.timer[x] != "running" or not c["TimerClaim"]]
            if role == "N":
                ok = ok[:1]
            npc, tm = list(s.pc), list(s.timer)
            npc[t] = notified
            for x in ok:
                npc[x] = "cloop" if s.prog[x] == "W" else "funreg"
                if tm[x] == "armed":
                    tm[x] = "none"
            out.append((f"NotifyWake({t+1})", s._replace(
                cq=tuple(x for x in s.cq if x not in ok), pc=tuple(npc), timer=tuple(tm))))
        elif pc == "fenter":
            go("FutureEnter", "done" if s.fdone else "finit")
        elif pc == "finit":
            go("FutureInitQueue", "fcheck", wqinit=True)
        elif pc == "fcheck":
            go("FutureCheck", "done" if s.fdone else
               "fseq" if c["FutureSeqBeforeRecheck"] else "frecheck")
        elif pc == "fseq":
            go("FutureLoadSeq", "frecheck" if c["FutureSeqBeforeRecheck"] else "fpark",
               seqb=put(s.seqb, t, s.seq))
        elif pc == "frecheck":
            if s.fdone:
                go("FutureRecheck", "done")
            else:
                go("FutureRecheck", "fpark" if c["FutureSeqBeforeRecheck"] else "fseq",
                   condw=s.condw + 1)
        elif pc == "fpark":
            if s.seq != s.seqb[t] and c["ParkRechecks"]:
                go("FuturePark", "funreg")
            else:
                go("FuturePark", "fparked", cq=s.cq + (t,))
        elif pc == "funreg":
            go("FutureUnregister", "fcheck", condw=s.condw - 1)
        elif pc == "fcomplete":
            go("FutureComplete", "fcheckinit", fdone=True)
        elif pc == "fcheckinit":
            go("FutureCheckInit", "fbump" if s.wqinit else "done")
        elif pc == "fbump":
            go("FutureBump", "ncheck", seq=s.seq + 1)
        else:
            raise AssertionError(pc)
    return out


SEMWAIT = {"semcheck", "sempark", "parked", "semretry", "semunreg"}
INWAIT = SEMWAIT | {"semfast", "semreg", "woken", "hand", "handlast"}


def holders(s):
    return sum(p in ("cs", "creg", "unlock") or (p in ("ncheck", "nwake") and r != "C")
               for p, r in zip(s.pc, s.prog))


def permit_conservation(s, c):
    if s.prog[0] in "LW":
        tokens = s.sem + sum(p in ("post", "semunreg", "woken") for p in s.pc)
        wait = sum(p in INWAIT for p in s.pc)
        if s.word & STARVING:
            handing = sum(p in ("hand", "handlast") for p in s.pc)
            return (s.word // UNIT == wait and not s.word & SPINNING
                    and tokens + handing == (0 if s.word & LOCKED else 1))
        return (s.word // UNIT + tokens == wait
                and tokens + sum(s.spinner) == (s.word & SPINNING))
    if s.prog[0] == "A":
        return 2 == s.sem + s.ops[2] + sum(
            r == "A" and p in ("semunreg", "done") for p, r in zip(s.pc, s.prog))
    return True


def waitqueue_consistent(s, c):
    def cw(t):
        return ((s.prog[t] == "W" and s.ops[t] == 1 and s.pc[t] != "creg")
                or s.pc[t] in ("fpark", "fparked", "funreg")
                or (s.pc[t] == "fseq" and not c["FutureSeqBeforeRecheck"]))
    return (sorted(s.mq) == [t for t in T3 if s.pc[t] == "parked"]
            and sorted(s.cq) == [t for t in T3 if s.pc[t] in ("cparked", "fparked")]
            and all(s.pc[t] != "cparked" or s.timer[t] != "none" for t in T3)
            and s.semw == sum(p in SEMWAIT for p in s.pc)
            and s.condw == sum(map(cw, T3)))


def no_lost_notify(s, c):
    if "ncheck" in s.pc or "nwake" in s.pc:
        return True
    missed = [s.pc[t] == "cparked" and s.timer[t] == "armed" and s.gen[t] != s.seq for t in T3]
    if not any(missed):
        return True
    return "B" not in s.prog and any(
        s.prog[t] == "W" and s.gen[t] != s.seq
        and (s.res[t] == "notified" or (s.ops[t] == 1 and not missed[t])) for t in T3)


def handoff_not_stolen(s):
    return s.word & STARVING or s.sem or not any(
        s.starved[t] and s.pc[t] == "semretry" and s.pc[u] == "cs" for t in T3 for u in T3 if t != u)


SYNC_INV = {
    "MutualExclusion": lambda s, c: holders(s) <= 1,
    "LockBitMatchesHolder": lambda s, c: bool(s.word & LOCKED) == (holders(s) == 1),
    "PermitConservation": permit_conservation,
    "WaitqueueConsistent": waitqueue_consistent,
    "NoDoubleWake": lambda s, c: not s.bad,
    "NoLostWakeup": lambda s, c: s.pc == ("done",) * 3
    or not all(p in ("done", "parked", "fparked") for p in s.pc),
    "NoLostNotify": no_lost_notify,
}
SYNC_COVER = {
    "handoff-keeps-starving": lambda s: "hand" in s.pc,
    "handoff-ends-starving": lambda s: "handlast" in s.pc,
    "spinner-suppresses-wake": lambda s: "unlock" in s.pc and s.word & SPINNING and s.word >= UNIT,
    "two-permits-available": lambda s: s.sem == 2,
    "permit-posted-before-park": lambda s: "sempark" in s.pc and s.sem,
    "woken-waiter-lost-permit": lambda s: "semretry" in s.pc and not s.sem,
    "notify-skips-expiring-node": lambda s: "nwake" in s.pc and "running" in s.timer,
    "notify-races-timeout": lambda s: any(p == "ctimeout" and s.seq != b for p, b in zip(s.pc, s.seqb)),
    "wait-timed-out": lambda s: "timeout" in s.res,
    "broadcast-two-sleepers": lambda s: s.prog == "WWB" and "nwake" in s.pc and len(s.cq) == 2,
    "future-wakes-two": lambda s: s.prog == "FFC" and "nwake" in s.pc and len(s.cq) == 2,
}
SYNC_NEG = [("StarvingExcludesBarging", "MutualExclusion"), ("PostBeforeWaiterCheck", "NoLostWakeup"),
            ("ParkRechecks", "NoLostWakeup"), ("SeqBeforeUnlock", "NoLostNotify"),
            ("TimerClaim", "NoDoubleWake"), ("FutureSeqBeforeRecheck", "NoLostWakeup")]

# -------------------------------------------------------------- TimerHeapCancel
Timer = namedtuple("Timer", "now lock heap ddl0 adj stopped st dl nd armed tgt bad wpc wnow wforce "
                            "wn wret wm wi wk apc an ad aold ops ppc pval until brk")
MODIFIED = ("MODIFIED_AHEAD", "MODIFIED_DELAYED")


def sift_up(h, i, forks):
    h = list(h)
    while i > 0 and h[i][1] < h[(i - 1) // forks][1]:
        p = (i - 1) // forks
        h[i], h[p], i = h[p], h[i], p
    return tuple(h)


def sift_down(h, i, forks):
    h = list(h)
    while True:
        b = i
        for j in range(forks * i + 1, min(forks * i + forks + 1, len(h))):
            if h[j][1] < h[b][1]:
                b = j
        if b == i:
            return tuple(h)
        h[i], h[b], i = h[b], h[i], b


def heap_pop(h, forks):
    return sift_down((h[-1],) + h[1:-1], 0, forks) if len(h) > 1 else ()


def heapify(h, forks):
    for p in reversed(range((len(h) + forks - 2) // forks)):
        h = sift_down(h, p, forks)
    return h


def d0(h):
    return h[0][1] if h else 0


def combine(adj, top):
    return adj if top == 0 or (adj and adj < top) else top


def needs(s):
    return s.stopped != 0 and s.stopped > len(s.heap) // 4


def timer_init(c):
    n, w, a = len(c["Nodes"]), len(c["Workers"]), len(c["Apis"])
    return [Timer(0, 0, (), 0, 0, 0, ("REMOVED",) * n, (0,) * n, (0,) * n, (False,) * n, (0,) * n,
                  "none", ("idle",) * w, (0,) * w, (False,) * w, (0,) * w, "none", 0, 0, (),
                  ("idle",) * a, (0,) * a, (0,) * a, ("none",) * a, c["MaxOps"], "idle", 0, 0, False)]


def timer_next(s, c):
    out, F, per = [], c["Forks"], c["Periodic"]

    def add(name, x):
        out.append((name, x))

    if s.now < c["MaxTime"]:
        add("Tick", s._replace(now=s.now + 1))
    if s.ppc == "idle":
        add("PollClaim", s._replace(ppc="claimed" if s.heap else "empty",
                                    pval=0 if not s.heap else s.adj if c["ReadAdjustFirst"] else s.ddl0))
    elif s.ppc != "blocked":
        u = (0 if s.ppc == "empty" else combine(s.pval, s.ddl0) if c["ReadAdjustFirst"]
             else combine(s.adj, s.pval))
        add("PollCompute", s._replace(pval=0, until=u, ppc="blocked"))
    elif s.brk or (s.until and s.until <= s.now):
        add("PollWake", s._replace(ppc="idle", until=0, brk=False))
    for a, pc in enumerate(s.apc):
        def fin(x):
            return x._replace(apc=put(x.apc, a, "idle"), an=put(x.an, a, 0), ad=put(x.ad, a, 0),
                              aold=put(x.aold, a, "none"))
        n, d = s.an[a] - 1, s.ad[a]
        if pc == "idle":
            for n, st in enumerate(s.st if s.ops else ()):
                if st not in ("WAITING", "STOPPED", "REMOVED") + MODIFIED:
                    continue
                x = s._replace(ops=s.ops - 1, st=put(s.st, n, "MODIFYING"),
                               armed=put(s.armed, n, False), an=put(s.an, a, n + 1))
                if st not in ("STOPPED", "REMOVED"):
                    add(f"StopClaim({a+1},{n+1})", x._replace(apc=put(s.apc, a, "stop")))
                for d in range(1, c["MaxTime"] + 1):
                    add(f"ResetClaim({a+1},{n+1},{d})", x._replace(
                        apc=put(s.apc, a, "insert" if st == "REMOVED" else "publish"),
                        ad=put(s.ad, a, d), aold=put(s.aold, a, st)))
        elif pc == "stop":
            add(f"StopPublish({a+1})", fin(s._replace(stopped=s.stopped + 1, st=put(s.st, n, "STOPPED"))))
        elif pc == "insert" and s.lock == 0:
            h = s.heap + ((n + 1, d),)
            if c["SiftOnInsert"]:
                h = sift_up(h, len(h) - 1, F)
            x = s._replace(dl=put(s.dl, n, d), heap=h, ddl0=d0(h), adj=s.adj if s.heap else 0,
                           st=put(s.st, n, "WAITING"), armed=put(s.armed, n, True), tgt=put(s.tgt, n, d))
            add(f"ResetInsert({a+1})", x._replace(apc=put(s.apc, a, "wake")) if h[0][0] == n + 1 else fin(x))
        elif pc == "publish":
            ahead = d < s.dl[n]
            x = s._replace(stopped=s.stopped - (s.aold[a] == "STOPPED"), nd=put(s.nd, n, d),
                           armed=put(s.armed, n, True), tgt=put(s.tgt, n, d),
                           st=put(s.st, n, MODIFIED[0] if ahead else MODIFIED[1]))
            add(f"ResetPublish({a+1})", x._replace(apc=put(s.apc, a, "adjust")) if ahead else fin(x))
        elif pc == "adjust":
            add(f"ResetAdjust({a+1})", fin(s) if s.adj and s.adj <= d
                else s._replace(adj=d, apc=put(s.apc, a, "wake")))
        elif pc == "wake":
            add(f"ResetWake({a+1})", fin(s._replace(brk=s.brk or (
                c["WakeOnEarlier"] and s.ppc != "idle" and (s.until == 0 or d < s.until)))))
    scan = "adjpub" if c["ClearBeforeScan"] else "adjscan"
    for w, pc in enumerate(s.wpc):
        def go(name, to, x=s, **kw):
            add(f"{name}({w+1})", x._replace(wpc=put(s.wpc, w, to), **kw))

        if pc == "idle":
            wake = combine(s.adj, s.ddl0)
            if s.lock == 0 and wake and (wake <= s.now or needs(s)):
                x = s._replace(lock=w + 1, wnow=put(s.wnow, w, s.now), wforce=put(s.wforce, w, needs(s)))
                if s.adj and s.adj <= s.now:
                    go("TriggerStart", scan, x, wret="top", wi=1)
                else:
                    go("TriggerStart", "top", x)
        elif pc == "adjpub":
            if not s.adj:
                go("AdjustPublish", "adjscan")
            else:
                go("AdjustPublish", "adjclear", ddl0=min(s.ddl0, s.adj) if s.ddl0 else s.adj, wm=s.adj)
        elif pc == "adjclear":
            if s.adj == s.wm:
                go("AdjustClear", "adjscan", adj=0, wm=0)
            else:
                go("AdjustClear", "adjpub", wm=0)
        elif pc == "adjscan" and s.wi <= len(s.heap):
            slot = s.heap[s.wi - 1]
            n, x = slot[0] - 1, s._replace(wi=s.wi + 1)
            if s.st[n] == "STOPPED":
                x = x._replace(st=put(s.st, n, "REMOVED"), stopped=s.stopped - 1)
            elif s.st[n] in MODIFIED:
                x = x._replace(st=put(s.st, n, "WAITING"), dl=put(s.dl, n, s.nd[n]),
                               wk=s.wk + ((n + 1, s.nd[n]),))
            else:
                x = x._replace(wk=s.wk + (slot,))
            add(f"AdjustScan({w+1})", x)
        elif pc == "adjscan":
            h = heapify(s.wk, F)
            go("AdjustFinish", s.wret, heap=h, ddl0=d0(h), wk=(), wi=0, wret="none",
               adj=s.adj if h and c["ClearBeforeScan"] else 0)
        elif pc == "top":
            n = s.heap[0][0] - 1 if s.heap else None
            if n is None:
                go("TopAdjust", "end")
            elif s.st[n] == "STOPPED":
                h = heap_pop(s.heap, F)
                go("TopAdjust", "top", heap=h, ddl0=d0(h), st=put(s.st, n, "REMOVED"),
                   stopped=s.stopped - 1, adj=s.adj if h else 0)
            elif s.st[n] in MODIFIED:
                go("TopAdjust", "move", st=put(s.st, n, "MOVING"))
            else:
                go("TopAdjust", "check")
        elif pc == "move":
            n = s.heap[0][0] - 1
            h = sift_down(((n + 1, s.nd[n]),) + s.heap[1:], 0, F)
            go("TopMove", "top", dl=put(s.dl, n, s.nd[n]), heap=h, ddl0=d0(h), st=put(s.st, n, "WAITING"))
        elif pc == "check":
            n = s.heap[0][0] - 1
            st, p = s.st[n], n + 1 in per
            if s.dl[n] > s.wnow[w]:
                go("TriggerCheck", "end")
            elif st == "WAITING" or (not c["FireClaim"] and st != "RUNNING"):
                bad = (s.bad if s.bad != "none" else "stale" if not s.armed[n] else
                       "early" if s.tgt[n] > s.wnow[w] else "none")
                nxt = s.dl[n] + 1
                h = sift_down(((n + 1, nxt),) + s.heap[1:], 0, F) if p else heap_pop(s.heap, F)
                go("TriggerCheck", "callback", st=put(s.st, n, "RUNNING"), bad=bad, heap=h, ddl0=d0(h),
                   adj=s.adj if h else 0, dl=put(s.dl, n, nxt) if p else s.dl,
                   tgt=put(s.tgt, n, nxt) if p else s.tgt,
                   armed=put(s.armed, n, s.armed[n] and p), lock=0, wn=put(s.wn, w, n + 1))
            else:
                go("TriggerCheck", "top" if st == "STOPPED" or st in MODIFIED else "end")
        elif pc == "callback":
            n = s.wn[w]
            go("Callback", "relock", st=put(s.st, n - 1, "WAITING") if n in per else s.st)
        elif pc == "relock" and s.lock == 0:
            n = s.wn[w]
            go("Relock", "top", lock=w + 1, wn=put(s.wn, w, 0),
               st=s.st if n in per else put(s.st, n - 1, "REMOVED"))
        elif pc == "end":
            if s.wforce[w] and needs(s):
                go("TriggerEnd", scan, wret="release", wi=1)
            else:
                go("TriggerEnd", "release")
        elif pc == "release":
            go("TriggerRelease", "idle", lock=0, wnow=put(s.wnow, w, 0), wforce=put(s.wforce, w, False))
    return out


def heap_slot_consistent(s, c):
    for n, st in enumerate(s.st):
        slots = [x[1] for x in s.heap if x[0] == n + 1]
        if len(slots) > 1 or (not s.wi and slots and slots[0] != s.dl[n]):
            return False
        if not slots and (st in ("WAITING", "STOPPED", "MOVING") or st in MODIFIED):
            return False
        if slots and ((not s.wi and st == "REMOVED") or (st == "RUNNING" and n + 1 not in c["Periodic"])):
            return False
    return True


def oversleeps(s, bound):
    """`bound` lies beyond a live heaped deadline that nobody owes a wake for."""
    return any(s.armed[n] and (st in ("WAITING", "MOVING") or st in MODIFIED)
               and (not bound or bound > s.tgt[n])
               and not any(p in ("adjust", "wake") and d <= s.tgt[n] for p, d in zip(s.apc, s.ad))
               for n, st in enumerate(s.st))


TIMER_INV = {
    "CancelledNeverFires": lambda s, c: s.bad != "stale",
    "NeverFiresEarly": lambda s, c: s.bad != "early",
    "HeapSlotConsistent": heap_slot_consistent,
    "HeapOrdered": lambda s, c: all(s.heap[i][1] >= s.heap[(i - 1) // c["Forks"]][1]
                                    for i in range(1, len(s.heap))) and (s.lock or s.ddl0 == d0(s.heap)),
    "StoppedCountExact": lambda s, c: s.stopped == s.st.count("STOPPED") + sum(
        o == "STOPPED" and p == "publish" for o, p in zip(s.aold, s.apc)),
    "WakeTimeCovers": lambda s, c: not oversleeps(s, combine(s.adj, s.ddl0)),
    "NoLostWakeup": lambda s, c: s.ppc != "blocked" or s.brk or not oversleeps(s, s.until),
}
TIMER_COVER = {
    "one-shot-running": lambda s: s.st[0] == "RUNNING",
    "periodic-running": lambda s: s.st[1] == "RUNNING",
    "stopped-node-heaped": lambda s: "STOPPED" in s.st,
    "reset-ahead": lambda s: MODIFIED[0] in s.st,
    "reset-delayed": lambda s: MODIFIED[1] in s.st,
    "moving-root": lambda s: "MOVING" in s.st,
    "compaction-scan": lambda s: s.wi > 1,
    "due-root-claimed-by-api": lambda s: "check" in s.wpc and s.st[s.heap[0][0] - 1] == "MODIFYING",
    "poll-broken": lambda s: s.brk,
    "callbacks-overlap": lambda s: s.wpc.count("callback") == 2,
}
TIMER_NEG = [("FireClaim", "CancelledNeverFires"), ("ClearBeforeScan", "WakeTimeCovers"),
             ("WakeOnEarlier", "NoLostWakeup"), ("ReadAdjustFirst", "NoLostWakeup"),
             ("SiftOnInsert", "HeapOrdered")]
MODELS = {"SyncPrimitives": (sync_init, sync_next, SYNC_INV, SYNC_COVER, SYNC_NEG),
          "TimerHeapCancel": (timer_init, timer_next, TIMER_INV, TIMER_COVER, TIMER_NEG)}


# ----------------------------------------------------------------------- engine
def bfs(init, nxt, c, invs=(), cover=(), goal=None):
    """hit is (name, shortest trace, state) for a broken invariant or the goal."""
    seen, order = {}, []
    parent, labels, pending, edges = [None] * len(init), set(), dict(cover), 0
    for s in init:
        seen[s] = len(order)
        order.append(s)
    hit, i = None, 0
    while i < len(order) and not hit:
        s = order[i]
        name = next((k for k in invs if not invs[k](s, c)), "goal" if goal and goal(s) else None)
        if name:
            steps, k = [], i
            while parent[k]:
                k, lab = parent[k]
                steps.append(lab)
            hit = (name, steps[::-1], s)
            break
        for k in [k for k, f in pending.items() if f(s)]:
            del pending[k]
        succ = nxt(s, c)
        edges += len(succ)
        for lab, x in succ:
            if x not in seen:
                seen[x] = len(order)
                order.append(x)
                parent.append((i, lab))
            if cover:
                labels.add(lab.split("(")[0])
        i += 1
    return {"hit": hit, "states": len(order), "edges": edges, "missing": sorted(pending), "labels": labels}


def read_cfg(model):
    text, const = (HERE / f"{model}.cfg").read_text(), {}
    for k, v in re.findall(r"^\s+(\w+)\s*=\s*(.+?)\s*$", text, re.M):
        const[k] = (v == "TRUE" if v in ("TRUE", "FALSE") else
                    tuple(map(int, re.findall(r"\d+", v))) if v.startswith("{") else int(v))
    return const, re.findall(r"^INVARIANT\s+(\w+)", text, re.M)


def job(spec):
    kind, model, extra = spec
    init, nxt, invs, cover, _ = MODELS[model]
    c, t0 = read_cfg(model)[0], time.time()
    if kind == "fixed":
        r = bfs(init(c), nxt, c, invs, cover)
    elif kind == "negative":
        c[extra[0]] = False
        r = bfs(init(c), nxt, c, {extra[1]: invs[extra[1]]})
    elif extra == "SYNC-1":
        r = bfs(init(c, ("LLL",)), nxt, c, goal=lambda s: not handoff_not_stolen(s))
    elif extra == "TIMER-1":
        r = bfs(init(c), nxt, c, goal=lambda s: s.st[1] == "RUNNING" and s.ops and set(s.apc) == {"idle"})
        # The failed stop changes nothing; run on with no further API calls.
        s = r["hit"][2]._replace(ops=0)
        again = bfs([s], nxt, c, goal=lambda x: x.st[1] == "RUNNING" and x.tgt[1] > s.tgt[1])["hit"]
        r["hit"] = again and ("goal", r["hit"][1] + ["schedLiveTimerStop(2)=-1"] + again[1], None)
    else:
        r = bfs(init(c), nxt, c, goal=lambda s: "MOVING" in s.st and s.ops and set(s.apc) == {"idle"})
        r["hit"] = ("goal", r["hit"][1] + ["schedLiveTimerReset=-1"], None)
    r["hit"], r["secs"] = r["hit"] and r["hit"][:2], time.time() - t0
    return spec, r


# --------------------------------------------------------------- static checks
def check_heap_ops():
    """The 4-ary sifts on up to 7 nodes, deeper than the 2-node model reaches."""
    n = 0
    for size in range(1, 8):
        for ds in product((1, 2, 3), repeat=size):
            slots, h = tuple(enumerate(ds)), ()
            for x in slots:
                h = sift_up(h + (x,), len(h), 4)
            for g in (h, heapify(slots, 4)):
                popped = []
                while g:
                    popped.append(g[0][1])
                    g = heap_pop(g, 4)
                if popped != sorted(ds):
                    return 0
                n += 1
    return n


def check_identifiers(labels):
    bad = []
    for model, (_, _, invs, _, _) in MODELS.items():
        body = re.sub(r"\(\*.*?\*\)|\\\*[^\n]*", "", (HERE / f"{model}.tla").read_text(), flags=re.S)
        defs = set(re.findall(r"^(\w+)(?:\([^)]*\))?\s*==", body, re.M))
        const, cfg_invs = read_cfg(model)
        declared = set(re.findall(r"\w+", body[body.index("CONSTANTS") + 9:body.index("VARIABLE")]))
        if declared != set(const):
            bad.append(f"{model}: constants differ {sorted(declared ^ set(const))}")
        if cfg_invs != list(invs):
            bad.append(f"{model}: cfg invariants differ from python: {cfg_invs}")
        bad += [f"{model}: {x} undefined in TLA+" for x in sorted((set(invs) | labels[model]) - defs)]
        # CondSeqLate exists only for the SeqBeforeUnlock negative control.
        acts = set(re.findall(r"\w+", body[body.index("\nNext =="):body.index("\nSpec ==")])) & defs
        never = acts - labels[model] - {"Next", "Threads", "CondSeqLate"}
        bad += [f"{model}: action {x} never taken" for x in sorted(never)]
    return bad


def check_anchors(rt):
    bad, n = [], 0
    for a in json.loads((HERE / "anchors.json").read_text())["anchors"]:
        path = rt / a["file"]
        words = set(re.findall(r"\w+", path.read_text(errors="replace"))) if path.is_file() else set()
        n += len(a["symbols"])
        bad += [f"{a['file']}: {x} missing" for x in a["symbols"] if x not in words]
    return n, bad


FINDS = {
    "SYNC-1": "sync_primitives.cj semAcquire/mutexLockContended: a new arrival's semTryDec fast path "
              "steals the STARVING handoff permit and clears STARVING; the starved waiter parks again, "
              "so the handoff does not bound its wait (fairness only, mutual exclusion holds)",
    "TIMER-1": "timer_live.cj schedLiveTimerStop/schedLiveTimerTryStop: stop during a periodic callback "
               "returns -1 and the timer fires again (latent: no in-tree caller arms a period)",
    "TIMER-2": "timer_live.cj timerResetAt: reset of a live timer fails when it meets the transient "
               "MOVING state that TryStop waits out (latent: schedLiveTimerReset has no in-tree caller)",
}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rt", default="/root/cj_build/wt_009_rt", type=Path)
    args, failed, labels = ap.parse_args(), [], {}

    def report(ok, msg, details=()):
        if not ok:
            failed.append(msg)
        print("\n       ".join([f"[{'PASS' if ok else 'FAIL'}] {msg}", *details]), flush=True)

    jobs = [("fixed", m, None) for m in MODELS]
    jobs += [("negative", m, x) for m in MODELS for x in MODELS[m][4]]
    jobs += [("find", "SyncPrimitives" if k[0] == "S" else "TimerHeapCancel", k) for k in FINDS]
    with ProcessPoolExecutor() as pool:
        for (kind, model, extra), r in pool.map(job, jobs):
            hit = r["hit"]
            trace = [f"{hit[0]}: " + " -> ".join(hit[1])] if hit else []
            if kind == "fixed":
                labels[model] = r["labels"]
                report(not hit and not r["missing"],
                       f"{model} fixed: {r['states']} states, {r['edges']} transitions, "
                       f"{len(MODELS[model][2])} invariants, {len(MODELS[model][3])} witnesses ({r['secs']:.0f}s)",
                       trace + [f"witness not reached: {x}" for x in r["missing"]])
            elif kind == "negative":
                report(bool(hit), f"{model} negative {extra[0]}=FALSE " + (
                    f"breaks {extra[1]} in {len(hit[1])} steps" if hit else f"does NOT break {extra[1]}"))
            elif hit:
                print(f"[FIND] {extra} {FINDS[extra]}\n       {' -> '.join(hit[1])}", flush=True)
            else:
                print(f"[INFO] {extra} no longer reproduces in the model", flush=True)
    n = check_heap_ops()
    report(n > 0, f"4-ary push/pop/heapify ordered on {n} heaps of up to 7 nodes")
    bad = check_identifiers(labels)
    report(not bad, "TLA+/cfg/python identifiers consistent", bad)
    n, bad = check_anchors(args.rt)
    report(not bad, f"{n} source anchors present in {args.rt}", bad)
    print(f"{'FAIL' if failed else 'PASS'}: tla/sync_timer, {len(failed)} failure(s)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
