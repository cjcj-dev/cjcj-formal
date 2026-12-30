#!/usr/bin/env python3
"""Exhaustive BFS mirror of WorkDequeChaseLev.tla and RtMemLocksArena.tla.

Pure Python 3, no dependencies.  Exit 0 iff
  * the shipped protocols satisfy every invariant and reach every witness,
  * every negative control violates exactly the invariant it targets,
  * TLA+ / cfg / Python identifiers and constants agree,
  * every anchored symbol exists in the runtime checkout (--rt).
[FIND] lines report defects of the real source and never affect the exit code.
"""
import argparse
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_RT = "/root/cj_build/wt_009_rt"


# --------------------------------------------------------------------------
# Generic explorer
# --------------------------------------------------------------------------
def explore(inits, successors, invariants):
    """BFS. Returns (n_states, labels_seen, violation|None).

    violation = (invariant name, [(label, state), ...] shortest trace).
    """
    parent = {}
    labels = set()

    def trace(state):
        out = []
        while state is not None:
            prev, label = parent[state]
            out.append((label, state))
            state = prev
        return out[::-1]

    frontier = []
    for s in inits:
        if s not in parent:
            parent[s] = (None, "Init")
            for name, holds in invariants:
                if not holds(s):
                    return len(parent), labels, (name, trace(s))
            frontier.append(s)
    while frontier:
        nxt = []
        for s in frontier:
            for label, n in successors(s):
                labels.add(label)
                if n in parent:
                    continue
                parent[n] = (s, label)
                for name, holds in invariants:
                    if not holds(n):
                        return len(parent), labels, (name, trace(n))
                nxt.append(n)
        frontier = nxt
    return len(parent), labels, None


# --------------------------------------------------------------------------
# Model 1: WorkDequeChaseLev
# --------------------------------------------------------------------------
# State: (fam, top, bottom, ringPtr, buf, sb, obot, oring, opc, ot, on,
#         pushed, thieves, taken, cst, rq)
#   buf     = 8 slots, ring r slot i at (r-1)*4+i
#   thieves = ((tpc, tt, tcnt, tring, titems), ...)
# Labels are "Action" or "Action:outcome".
DEQUE_FAMS = ("lifo", "fifo", "mixed")
CAP = (0, 2, 4)
GRAB_LIMIT = 2
T_IDLE = ("idle", 0, 0, 0, ())


def take(taken, item, who):
    old = taken[item]
    if old == "none":
        new = who
    elif old == "both" or old != who:
        new = "both"
    else:
        new = "twice"
    return taken[:item] + (new,) + taken[item + 1:]


def owner_slot(buf, sb, oring, i):
    idx = i % CAP[oring]
    for e in reversed(sb):
        if e[0] == "s" and e[1] == oring and e[2] == idx:
            return e[3]
    return buf[(oring - 1) * 4 + idx]


def deque_init(c):
    out = []
    for fam in c["Families"]:
        r = 1 if fam == "lifo" else 2
        out.append((fam, 0, 0, r, (0,) * 8, (), 0, r, "idle", 0, 0, 0,
                    (T_IDLE,) * len(c["Thieves"]),
                    ("none",) * (c["NTasks"] + 1), "IDLE", 0))
    return out


def deque_successors(c):
    ntasks, bug = c["NTasks"], c["Bug"]

    def cjt_steps(s):
        th, cst, rq = s[12], s[14], s[15]
        head = s[:12]
        taken = s[13]
        if cst == "IDLE":
            yield "CjtSpawn", head + (th, taken, "READY", rq + 1)
        if rq > 0:
            yield "CjtDispatch", head + (th, taken, "RUNNING", rq - 1)
        if cst == "RUNNING":
            yield "CjtPark", head + (th, taken, "PENDING", rq)
            yield "CjtRecycle", head + (th, taken, "IDLE", rq)
        for i, t in enumerate(th):
            def put(pc):
                return th[:i] + ((pc,) + t[1:],) + th[i + 1:]
            if t[0] == "idle" and cst == "PENDING":
                if bug == "BlindUnpark":
                    yield "CjtUnpark", head + (put("blind"), taken, cst, rq)
                else:
                    yield "CjtUnpark", head + (put("enq"), taken, "READY", rq)
            elif t[0] == "blind":
                yield "CjtUnparkBlind", head + (put("enq"), taken, "READY", rq)
            elif t[0] == "enq":
                yield "CjtUnparkEnq", head + (put("idle"), taken, cst, rq + 1)

    def steps(s):
        if s[0] == "cjt":
            yield from cjt_steps(s)
            return
        (fam, top, bottom, ring, buf, sb, obot, oring, opc, ot, on, pushed,
         th, taken, cst, rq) = s
        tail = (cst, rq)

        def owner(top=top, sb=sb, obot=obot, oring=oring, opc="idle", ot=0,
                  on=0, pushed=pushed, taken=taken):
            return (fam, top, bottom, ring, buf, sb, obot, oring, opc, ot, on,
                    pushed, th, taken) + tail

        if sb:
            e, rest = sb[0], sb[1:]
            nb, nr, nbuf = bottom, ring, buf
            if e[0] == "b":
                nb = e[1]
            elif e[0] == "r":
                nr = e[1]
            else:
                k = (e[1] - 1) * 4 + e[2]
                nbuf = buf[:k] + (e[3],) + buf[k + 1:]
            yield "Flush", (fam, top, nb, nr, nbuf, rest) + s[6:]

        if opc == "idle":
            if pushed < ntasks:
                for n in ((1, 2) if fam == "fifo" else (1,)):
                    if n <= ntasks - pushed:
                        yield "PushLoadTop", owner(opc="push", ot=top, on=n)
            if fam != "fifo":
                yield "PopReserve", owner(
                    obot=obot - 1, sb=sb + (("b", obot - 1, 0, 0),), ot=ot, on=on,
                    opc="popTop" if bug == "NoFence" else "popFence")
            elif obot > top:
                yield "OwnerGrabLoad", owner(opc="grabCas", ot=top, on=on)
        elif opc == "push":
            room = CAP[oring] - (obot - ot)
            n = min(on, room)
            if room <= 0:
                if oring == 1:
                    yield "PushCommit:full_grow", owner(opc="grow")
                else:
                    yield "PushCommit:full_reject", owner()
            else:
                slots = tuple(("s", oring, (obot + k) % CAP[oring], pushed + k + 1)
                              for k in range(n))
                bot = (("b", obot + n, 0, 0),)
                add = bot + slots if bug == "BottomBeforeSlot" else slots + bot
                lab = ("PushCommit:batch" if n > 1 else
                       "PushCommit:wrap" if obot >= CAP[oring] else "PushCommit")
                yield lab, owner(sb=sb + add, obot=obot + n, pushed=pushed + n)
        elif opc == "grow":
            copies = tuple(("s", 2, i % 4, owner_slot(buf, sb, oring, i))
                           for i in range(top, obot))
            yield "Grow", owner(sb=sb + copies + (("r", 2, 0, 0),), oring=2)
        elif opc == "popFence":
            if not sb:
                yield "PopFence", owner(opc="popTop", ot=ot, on=on)
        elif opc == "popTop":
            if top < obot or (bug == "LastItemNoCas" and top == obot):
                item = owner_slot(buf, sb, oring, obot)
                yield "PopTop:fast", owner(taken=take(taken, item, "owner"))
            elif top == obot:
                yield "PopTop:last", owner(opc="popCas", ot=top, on=on)
            else:
                yield "PopTop:empty", owner(sb=sb + (("b", obot + 1, 0, 0),),
                                            obot=obot + 1)
        elif opc == "popCas":
            if not sb:
                add = (("b", obot + 1, 0, 0),)
                if top == ot:
                    item = owner_slot(buf, sb, oring, obot)
                    yield "PopCas:won", owner(top=top + 1, sb=add, obot=obot + 1,
                                              taken=take(taken, item, "owner"))
                else:
                    yield "PopCas:lost", owner(sb=add, obot=obot + 1)
        elif opc == "grabCas":
            if not sb:
                if top == ot:
                    item = owner_slot(buf, sb, oring, ot)
                    yield "OwnerGrabCas:won", owner(
                        top=top + 1, taken=take(taken, item, "owner"))
                else:
                    yield "OwnerGrabCas:lost", owner()

        early = bug == "RingBeforeBottom"
        grab = fam != "lifo"
        for i, (pc, tt, cnt, tr, items) in enumerate(th):
            def thief(new, top=top, taken=taken):
                return (fam, top) + s[2:12] + (
                    th[:i] + (new,) + th[i + 1:], taken) + tail
            if pc == "idle" and early:
                yield "StealRingEarly", thief(("ringed", tt, cnt, ring, items))
            elif pc == ("ringed" if early else "idle"):
                yield "StealLoadTop", thief(("bot", top, cnt, tr, items))
            elif pc == "bot":
                if bottom <= tt:
                    yield ("StealLoadBottom:reserved" if bottom < tt or
                           opc in ("popTop", "popCas") else
                           "StealLoadBottom:empty"), thief(T_IDLE)
                else:
                    yield "StealLoadBottom", thief(("ring", tt, bottom - tt, tr, items))
            elif pc == "ring":
                r = tr if early else ring
                if grab and cnt > CAP[r]:
                    yield "StealLoadRing:retry", thief(T_IDLE)
                else:
                    k = min((cnt + 1) // 2, GRAB_LIMIT) if grab else 1
                    yield ("StealLoadRing:grown" if fam == "lifo" and r == 2
                           else "StealLoadRing"), thief(("item", tt, k, r, items))
            elif pc == "item":
                k = len(items)
                v = buf[(tr - 1) * 4 + (tt + k) % CAP[tr]]
                yield "StealLoadItem", thief(
                    ("cas" if k + 1 == cnt else "item", tt, cnt, tr, items + (v,)))
            elif pc == "cas":
                if top == tt:
                    nt = taken
                    for v in items:
                        nt = take(nt, v, "thief")
                    yield ("StealCas:batch" if cnt > 1 else "StealCas:won"), thief(
                        T_IDLE, top=top + cnt, taken=nt)
                else:
                    yield "StealCas:abort", thief(T_IDLE)

    return steps


def NoDuplicateTake(s):
    return "both" not in s[13][1:] and "twice" not in s[13][1:]


def LastItemExclusive(s):
    return "both" not in s[13][1:]


def NoGarbageTake(s):
    return s[13][0] == "none"


def NoLostTask(s):
    if s[0] == "cjt" or s[8] != "idle" or s[5]:
        return True
    base, cap, buf = (s[3] - 1) * 4, CAP[s[3]], s[4]
    window = [buf[base + k % cap] for k in range(s[1], s[2])]
    return all(window.count(i) == (1 if s[13][i] == "none" else 0)
               for i in range(1, s[11] + 1))


def CJThreadSingleActivation(s):
    if s[0] != "cjt":
        return True
    return (s[15] + sum(t[0] == "enq" for t in s[12]) + (s[14] == "RUNNING")) <= 1


DEQUE = {
    "spec": "WorkDequeChaseLev",
    "init": deque_init,
    "successors": deque_successors,
    "invariants": [NoDuplicateTake, LastItemExclusive, NoGarbageTake,
                   NoLostTask, CJThreadSingleActivation],
    "control_only": {"StealRingEarly", "CjtUnparkBlind"},
    "witnesses": [
        "PushCommit:full_grow", "PushCommit:wrap", "PushCommit:batch",
        "PopTop:fast", "PopTop:empty", "PopCas:won", "PopCas:lost",
        "OwnerGrabCas:won", "OwnerGrabCas:lost", "StealLoadBottom:reserved",
        "StealLoadRing:grown", "StealCas:won", "StealCas:batch",
        "StealCas:abort"],
    # (Bug, constant overrides, invariant that must be violated, meaning)
    "controls": [
        ("NoFence", {"Families": ("lifo",), "NTasks": 2}, "NoDuplicateTake",
         "popBottom without the SEQ_CST fence (store buffering)"),
        ("LastItemNoCas", {"Families": ("lifo",), "NTasks": 1}, "LastItemExclusive",
         "popBottom fast path taken for t == b (no CAS on top)"),
        ("BottomBeforeSlot", {"Families": ("lifo",), "NTasks": 1}, "NoGarbageTake",
         "pushBottom publishes bottom before the slot payload"),
        ("RingBeforeBottom", {"Families": ("lifo",), "NTasks": 3}, "NoDuplicateTake",
         "stealTop loads ringPtr before top/bottom (stale ring after grow)"),
        ("MixedGrab", {"Families": ("mixed",), "NTasks": 3}, "LastItemExclusive",
         "runqGrab batch CAS mixed with popBottom on one deque"),
        ("BlindUnpark", {"Families": ("cjt",)}, "CJThreadSingleActivation",
         "unpark stores READY without CAS from PENDING"),
    ],
}


# --------------------------------------------------------------------------
# Model 2: RtMemLocksArena
# --------------------------------------------------------------------------
# State: (mode, pc, word, loc, tkNext, tkServ, mapped, free, listed,
#         mappedPages, held, cursor, units, arg)
REQUESTS = ((1, 1), (1, 2), (2, 2))  # (size, alignment)
HOLDING = ("cs", "csw", "rel", "tcs", "trel", "scs")


def put(tup, i, v):
    return tup[:i] + (v,) + tup[i + 1:]


def without(seq, x):
    return tuple(y for y in seq if y != x)


def mem_init(c):
    n = len(c["Threads"])
    return [(mode, ("idle",) * n, 0, (0,) * n, 0, 0, frozenset(),
             ((),) * c["NPages"], (), 0, (0,) * n, 0, (0,) * c["BumpCap"],
             ((0, 0),) * n) for mode in c["Modes"]]


def mem_successors(c):
    bug, slots, npages = c["Bug"], c["SlotsPerPage"], c["NPages"]
    tmod, bcap, n = c["TicketMod"], c["BumpCap"], len(c["Threads"])
    whole = bug == "WholeStructWrite"
    body = "csw" if whole else "cs"

    def futex(s, t):
        mode, pc, word, loc = s[:4]
        rest, p = s[4:], pc[t]

        def st(np, w=word, l=None):
            return (mode, put(pc, t, np), w,
                    loc if l is None else put(loc, t, l)) + rest

        if p == "idle":
            if word == 0:
                if bug == "LockNotAtomic":
                    yield "FutexFast", st("store1")
                else:
                    yield "FutexFast:uncontended", st("cs", 1)
                yield "FutexTry", st("tryCas")
            else:
                yield "FutexFast:contended", st("spin" if word == 1 else "wait", l=word)
        elif p == "store1":
            yield "FutexStoreOne", st("cs", 1)
        elif p == "tryCas":
            if word == 0:
                yield "FutexTryCas:won", st("cs", 1)
            else:
                yield "FutexTryCas:lost", st("idle")
        elif p == "spin":
            if word == 0:
                yield "FutexSpin", st("spinCas")
            elif word == 1:
                yield "FutexSpin", s
            else:
                yield "FutexSpin:saw_contended", st("wait", l=2)
            yield "FutexSpinExit", st("xchg")
        elif p == "spinCas":
            if word == 0:
                yield "FutexSpinCas:won", st("cs", 1, 0)
            else:
                yield "FutexSpinCas:lost", st("spin" if word == 1 else "wait", l=word)
        elif p == "xchg":
            w = 1 if bug == "WokenCasOne" and word == 0 else 2
            if word == 0:
                yield "FutexXchg:acquired", st("cs", w, 0)
            else:
                yield "FutexXchg:park", st("wait", w, 2)
        elif p == "wait":
            if word == 2:
                yield "FutexWait:sleep", st("sleep")
            else:
                yield "FutexWait:eagain", st("xchg")
        elif p == "rel":
            wake = word == 2 and bug != "UnlockNoWake"
            yield "FutexUnlock", st("wake" if wake else "idle", 0, 0)
        elif p == "wake":
            sleepers = [i for i in range(n) if pc[i] == "sleep"]
            if not sleepers:
                yield "FutexWake:none", st("idle")
            for i in sleepers:
                yield "FutexWake:one", (
                    (mode, put(put(pc, t, "idle"), i, "xchg")) + s[2:])
        if whole and p == "cs":
            yield "SlabSnapshot", st("csw", l=word)
        if p == body:
            yield slab_body(s, t)

    def slab_body(s, t):
        (mode, pc, word, loc, tn, ts, mapped, free, listed, npm, held) = s[:11]
        h = held[t]
        if h == 0:
            fresh = not listed
            if not fresh:
                p = listed[0]
                fl = free[p - 1]
            else:
                avail = [q for q in range(1, npages + 1) if q not in mapped]
                p = avail[0] if avail else 0
                fl = tuple((p - 1) * slots + i for i in range(1, slots + 1)) if p else ()
            if not fl:
                label = "SlabAlloc:exhausted"
            else:
                base = (p,) if fresh else listed
                label = ("SlabAlloc:page_full" if len(fl) == 1 else
                         "SlabAlloc:commit" if fresh else "SlabAlloc")
                held = put(held, t, fl[0])
                free = put(free, p - 1, fl[1:])
                mapped = mapped | {p}
                npm += fresh
                listed = without(base, p) if len(fl) == 1 else base
        else:
            sl = abs(h)
            p = (sl - 1) // slots + 1
            old = free[p - 1]
            fl = (sl,) + old
            base = listed if old else (p,) + listed
            last = len(fl) == slots
            label = ("SlabFree:release_page" if last else
                     "SlabFree:relist" if not old else "SlabFree")
            held = put(held, t, -sl if bug == "CallerDoubleFree" and h > 0 else 0)
            free = put(free, p - 1, () if last else fl)
            listed = without(base, p) if last and bug != "SkipUnlink" else base
            if last:
                mapped = mapped - {p}
                npm -= 1
        return label, (mode, put(pc, t, "rel"), loc[t] if whole else word, loc,
                       tn, ts, mapped, free, listed, npm, held) + s[11:]

    def ticket(s, t):
        pc, loc, tn, ts = s[1], s[3], s[4], s[5]
        p, my = pc[t], loc[t]

        def st(np, l=my, a=tn, b=ts):
            return (s[0], put(pc, t, np), s[2], put(loc, t, l), a, b) + s[6:]

        if p == "idle":
            if bug == "TicketNotAtomic":
                yield "TicketTake", st("tstore", tn)
            else:
                yield "TicketTake", st("twait", tn, (tn + 1) % tmod)
            if tn == ts:
                yield "TicketTry", st("ttry", tn)
        elif p == "tstore":
            yield "TicketStore", st("twait", a=(my + 1) % tmod)
        elif p == "twait":
            if ts == my:
                yield "TicketEnter", st("tcs")
        elif p == "ttry":
            if tn == my and ts == my:
                yield "TicketTryCas:won", st("tcs", a=(my + 1) % tmod)
            else:
                yield "TicketTryCas:lost", st("idle", 0)
        elif p == "tcs":
            yield "TicketRelLoad", st("trel", ts)
        elif p == "trel":
            nxt = (my + 1) % tmod
            yield ("TicketRelStore:wrap" if nxt == 0 else "TicketRelStore"), st(
                "idle", 0, b=nxt)

    def spin(s, t):
        pc, word = s[1], s[2]

        def st(np, w=word):
            return (s[0], put(pc, t, np), w) + s[3:]

        if pc[t] == "idle":
            if word == 0:
                yield "SpinLoad", st("scas")
        elif pc[t] == "scas":
            if word == 0 or bug == "SpinNoCas":
                yield "SpinCas:won", st("scs", 1)
            else:
                yield "SpinCas:lost", st("idle")
        elif pc[t] == "scs":
            yield "SpinRelease", st("idle", 0)

    def bump(s, t):
        pc, loc, cur, units, arg = s[1], s[3], s[11], s[12], s[13]
        if pc[t] == "idle":
            for size, align in REQUESTS:
                start = (cur + align - 1) // align * align
                if start + size <= bcap:
                    yield ("BumpLoad:aligned" if start != cur else "BumpLoad"), (
                        (s[0], put(pc, t, "bcas"), s[2], put(loc, t, cur)) + s[4:13]
                        + (put(arg, t, (start, start + size)),))
        elif pc[t] == "bcas":
            lo, hi = arg[t]
            won = cur == loc[t] or bug == "BumpNoCas"
            if won:
                units = tuple(u + 1 if lo <= i < hi else u for i, u in enumerate(units))
                cur = hi
            yield ("BumpCas:won" if won else "BumpCas:lost"), (
                (s[0], put(pc, t, "idle"), s[2], put(loc, t, 0)) + s[4:11]
                + (cur, units, put(arg, t, (0, 0))))

    family = {"slab": futex, "ticket": ticket, "spin": spin, "bump": bump}

    def steps(s):
        gen = family[s[0]]
        for t in range(n):
            yield from gen(s, t)

    return steps


def MutualExclusion(s):
    return sum(p in HOLDING for p in s[1]) <= 1


def NoLostWakeup(s):
    pc = s[1]
    return "sleep" not in pc or s[2] == 2 or any(
        p in ("wake", "xchg", "wait") for p in pc)


def make_mem_invariants(c):
    slots = c["SlotsPerPage"]

    def NoLiveSlotReuse(s):
        mapped, free, held = s[6], s[7], s[10]
        for h in held:
            if h > 0:
                p = (h - 1) // slots + 1
                if p not in mapped or h in free[p - 1] or held.count(h) != 1:
                    return False
        return True

    def NoDoubleFree(s):
        return all(len(set(f)) == len(f) for f in s[7])

    def PageListConsistent(s):
        mapped, free, listed = s[6], s[7], s[8]
        return (len(set(listed)) == len(listed)
                and set(listed) == {p for p in mapped if free[p - 1]}
                and s[9] == len(mapped))

    def BumpDisjoint(s):
        return max(s[12]) <= 1

    return [MutualExclusion, NoLostWakeup, NoLiveSlotReuse, NoDoubleFree,
            PageListConsistent, BumpDisjoint]


MEM = {
    "spec": "RtMemLocksArena",
    "init": mem_init,
    "successors": mem_successors,
    "invariants": make_mem_invariants,
    "control_only": {"FutexStoreOne", "SlabSnapshot", "TicketStore"},
    "witnesses": [
        "FutexFast:contended", "FutexTryCas:lost", "FutexSpin:saw_contended",
        "FutexSpinCas:won", "FutexSpinCas:lost", "FutexXchg:acquired",
        "FutexWait:sleep", "FutexWait:eagain", "FutexWake:one", "FutexWake:none",
        "SlabAlloc:commit", "SlabAlloc:page_full", "SlabFree:relist",
        "SlabFree:release_page", "TicketTryCas:won", "TicketTryCas:lost",
        "TicketRelStore:wrap", "SpinCas:won", "SpinCas:lost",
        "BumpLoad:aligned", "BumpCas:won", "BumpCas:lost"],
    "controls": [
        ("LockNotAtomic", {"Modes": ("slab",)}, "MutualExclusion",
         "futexMutexLock fast path as load + store"),
        ("UnlockNoWake", {"Modes": ("slab",)}, "NoLostWakeup",
         "futexMutexUnlock ignores prev == CONTENDED"),
        ("WokenCasOne", {"Modes": ("slab",)}, "NoLostWakeup",
         "woken waiter relocks with 1 instead of xchg(2)"),
        ("WholeStructWrite", {"Modes": ("slab",)}, "NoLostWakeup",
         "slab updated by whole-struct read/write, clobbering lock.state"),
        ("CallerDoubleFree", {"Modes": ("slab",)}, "NoLiveSlotReuse",
         "caller frees a stale slot twice (mmapSlabFree has no guard)"),
        ("CallerDoubleFree", {"Modes": ("slab",), "SlotsPerPage": 3}, "NoDoubleFree",
         "caller double free leaves a duplicate free-list entry"),
        ("SkipUnlink", {"Modes": ("slab",)}, "PageListConsistent",
         "released page left on nonFullPages"),
        ("TicketNotAtomic", {"Modes": ("ticket",)}, "MutualExclusion",
         "ticket taken with load + store instead of fetchAdd"),
        ("SpinNoCas", {"Modes": ("spin",)}, "MutualExclusion",
         "spin lock acquired by a store after the relaxed load"),
        ("BumpNoCas", {"Modes": ("bump",)}, "BumpDisjoint",
         "bump cursor advanced by a store instead of CAS"),
    ],
}


# --------------------------------------------------------------------------
# [FIND] probes (non-fatal): defects of the real source, not of the specs
# --------------------------------------------------------------------------
def spawn_probe(capacity, spill):
    """rtApiSpawnTask over processorEnqueueLocal, single owner, no races.

    State: (next id, runnext, deque, accepted, rejected, delivered/global).
    spill=False is HEAD: the displaced task returned on overflow is dropped.
    spill=True hands it to another queue, as procEnqueue does.
    """
    def steps(s):
        nid, nxt, dq, acc, rej, out = s
        if nid <= capacity + 3:
            if nxt == 0:
                yield "rtApiSpawnTask(T%d) -> true" % nid, (
                    nid + 1, nid, dq, acc | {nid}, rej, out)
            elif len(dq) < capacity:
                yield "rtApiSpawnTask(T%d) -> true" % nid, (
                    nid + 1, nid, dq + (nxt,), acc | {nid}, rej, out)
            elif spill:
                yield "rtApiSpawnTask(T%d) -> true [T%d spilled]" % (nid, nxt), (
                    nid + 1, nid, dq, acc | {nid}, rej, out | {nxt})
            else:
                yield "rtApiSpawnTask(T%d) -> false [T%d returned and dropped]" % (
                    nid, nxt), (nid + 1, nid, dq, acc, rej | {nid}, out)
        if nxt:
            yield "rtApiPopLocalTask() -> T%d" % nxt, (nid, 0, dq, acc, rej, out | {nxt})
        elif dq:
            yield "rtApiPopLocalTask() -> T%d" % dq[-1], (
                nid, 0, dq[:-1], acc, rej, out | {dq[-1]})

    def AcceptedTaskNotLost(s):
        return s[3] <= s[5] | set(s[2]) | {s[1]}

    e = frozenset()
    _, _, bad = explore([(1, 0, (), e, e, e)], steps,
                        [("AcceptedTaskNotLost", AcceptedTaskNotLost)])
    return bad


def destroy_probe(slots):
    """mmapSlabDestroy in every quiescent slab state: which pages survive?"""
    c = dict(Threads=(1, 2, 3), Modes=("slab",), NPages=2, SlotsPerPage=slots,
             TicketMod=4, BumpCap=1, Bug="none")

    def DestroyReleasesAllPages(s):
        return any(p != "idle" for p in s[1]) or s[6] <= set(s[8])

    return explore(mem_init(c), mem_successors(c),
                   [("DestroyReleasesAllPages", DestroyReleasesAllPages)])[2]


def func_body(rt, rel, name):
    path = os.path.join(rt, rel)
    if not os.path.isfile(path):
        return ""
    with open(path, encoding="utf-8") as f:
        m = re.search(r"func %s\(.*?\n\}" % re.escape(name), f.read(), re.S)
    return m.group(0) if m else ""


def report_finds(rt):
    api, cjt = "packages/rt_api/src/rt_entrypoints.cj", "packages/rt_sched/cjthread.cj"
    arena = "packages/rt_mem/src/mmap_arena.cj"
    spawn = func_body(rt, api, "rtApiSpawnTask")
    enq = func_body(rt, cjt, "processorEnqueueLocal")
    in_src = ("return overflow == 0u64" in spawn and "return toPush" in enq
              and "atomicExchangeU64(prunqNextPtr(rq), taskAddr)" in enq)
    bad, fixed = spawn_probe(2, False), spawn_probe(2, True)
    assert bad and not fixed, "spawn probe no longer discriminates"
    print("[FIND] F1 rtApiSpawnTask drops an already accepted task on overflow (%s)"
          % ("pattern present in source" if in_src else "pattern NOT found in this --rt"))
    print("       %s:rtApiSpawnTask, %s:processorEnqueueLocal" % (api, cjt))
    print("       processorEnqueueLocal(isResched=false) returns the DISPLACED runnext"
          " task; the caller treats it as 'new task rejected' and discards it.")
    print("       %s violated, shortest trace at capacity 2 (capacity+2 spawns; "
          "RT_API_RUNQUEUE_CAPACITY=256 needs 258):" % bad[0])
    for label, _ in bad[1][1:]:
        print("         " + label)
    print("       T3 is lost; T4 was reported rejected but sits in runnext and will run.")
    print("       Spilling the displaced task (as procEnqueue does) passes the same check.")

    destroy = func_body(rt, arena, "mmapSlabDestroy")
    alloc = func_body(rt, arena, "mmapSlabAlloc")
    in_src = ("intrusiveListPopFirst" in destroy
              and re.search(r"newFreeCount == 0u16\) \{\s*let _ = intrusiveListRemove", alloc)
              is not None)
    bad = destroy_probe(1)
    assert bad and destroy_probe(2), "destroy probe no longer discriminates"
    print("[FIND] F2 mmapSlabDestroy leaks every full page (%s)"
          % ("pattern present in source" if in_src else "pattern NOT found in this --rt"))
    print("       %s:mmapSlabDestroy, %s:mmapSlabAlloc" % (arena, arena))
    print("       A page with no free slot is unlinked from nonFullPages; destroy walks only"
          " that list, then stores mappedPages = 0.")
    print("       Applies when destroy runs with live slots (pages with none are already"
          " released). Shortest trace, one slot per page (slot > 2032 B):")
    print("         " + " -> ".join(l for l, _ in bad[1][1:])
          + " -> mmapSlabDestroy: page %s still mapped" % sorted(bad[1][-1][1][6]))


# --------------------------------------------------------------------------
# TLA+ / cfg / Python / source consistency
# --------------------------------------------------------------------------
def read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


def parse_cfg(text):
    consts = {}
    for name, val in re.findall(r"^\s*(\w+)\s*=\s*(.+?)\s*$", text, re.M):
        items = re.findall(r'"[^"]*"|-?\d+', val)
        vals = tuple(v[1:-1] if v[0] == '"' else int(v) for v in items)
        consts[name] = vals if val.startswith("{") else vals[0]
    block = re.search(r"INVARIANTS?\s+(.*?)(?=CHECK_DEADLOCK|\Z)", text, re.S).group(1)
    return consts, block.split()


def check_identifiers(model, consts, cfg_invs, py_invs, labels, errors):
    spec = model["spec"]
    tla = read(spec + ".tla")
    if re.search(r"MODULE (\w+)", tla).group(1) != spec:
        errors.append("%s: module name mismatch" % spec)
    declared = re.search(r"^CONSTANTS (.*)$", tla, re.M).group(1)
    if {x.strip() for x in declared.split(",")} != set(consts):
        errors.append("%s: CONSTANTS differ between tla and cfg" % spec)
    if consts.get("Bug") != "none":
        errors.append("%s: shipped cfg must use Bug = \"none\"" % spec)
    if cfg_invs != py_invs:
        errors.append("%s: invariants differ: cfg %s / python %s" % (spec, cfg_invs, py_invs))
    for name in cfg_invs:
        if not re.search(r"^%s ==" % name, tla, re.M):
            errors.append("%s: invariant %s not defined in tla" % (spec, name))
    nxt = re.search(r"^Next ==(.*?)^Spec ==", tla, re.S | re.M).group(1)
    tla_actions = set(re.findall(r"\\/ ([A-Z]\w+)", nxt))
    py_actions = {l.split(":")[0] for l in labels} - {"Init"}
    if py_actions & model["control_only"]:
        errors.append("%s: control-only action reached with Bug = none" % spec)
    if tla_actions != py_actions | model["control_only"]:
        errors.append("%s: actions differ: %s" % (
            spec, sorted(tla_actions ^ (py_actions | model["control_only"]))))
    tla_bugs = set(re.findall(r'Bug [=#] "(\w+)"', tla))
    py_bugs = {b for b, over, _, _ in model["controls"]
               if over.get("Families") != ("mixed",)}
    if tla_bugs != py_bugs:
        errors.append("%s: Bug names differ: %s" % (spec, sorted(tla_bugs ^ py_bugs)))


def check_anchors(rt, explicit, errors):
    data = json.loads(read("anchors.json"))
    if data.get("suite") != "tla/rt_sched_mem":
        errors.append("anchors.json: wrong suite")
    if {a["model"] for a in data["anchors"]} != {DEQUE["spec"], MEM["spec"]}:
        errors.append("anchors.json: models differ from specs")
    if not os.path.isdir(rt):
        if explicit:
            errors.append("--rt %s is not a directory" % rt)
        print("[anchors] SKIP: %s not found" % rt)
        return
    count = 0
    for a in data["anchors"]:
        path = os.path.join(rt, a["file"])
        if not os.path.isfile(path):
            errors.append("anchor file missing: " + a["file"])
            continue
        with open(path, encoding="utf-8") as f:
            src = f.read()
        for sym in a["symbols"]:
            count += 1
            if not re.search(r"\b%s\b" % re.escape(sym), src):
                errors.append("anchor symbol %s missing in %s" % (sym, a["file"]))
    print("[anchors] %d symbols checked in %s" % (count, rt))


# --------------------------------------------------------------------------
def named_invariants(model, consts):
    invs = model["invariants"]
    if callable(invs):
        invs = invs(consts)
    return [(f.__name__, f) for f in invs]


def run_model(model, errors, extra=()):
    spec = model["spec"]
    consts, cfg_invs = parse_cfg(read(spec + ".cfg"))
    invs = named_invariants(model, consts)
    t0 = time.time()
    n, labels, bad = explore(model["init"](consts), model["successors"](consts), invs)
    if bad:
        errors.append("%s: %s violated" % (spec, bad[0]))
        print("[%s] FAIL %s: %s" % (spec, bad[0], " -> ".join(l for l, _ in bad[1])))
        return
    print("[%s] PASS %d distinct states, %d invariants, %.1fs"
          % (spec, n, len(invs), time.time() - t0))
    missing = [w for w in model["witnesses"] if w not in labels]
    if missing:
        errors.append("%s: witnesses not reached: %s" % (spec, missing))
    print("[%s] witnesses %d/%d" % (
        spec, len(model["witnesses"]) - len(missing), len(model["witnesses"])))
    check_identifiers(model, consts, cfg_invs, [k for k, _ in invs], labels, errors)

    for title, over, witness in extra:
        c = dict(consts, **over)
        n, seen, bad = explore(model["init"](c), model["successors"](c),
                               named_invariants(model, c))
        ok = bad is None and witness in seen
        print("[%s] %s %s: %d states" % (spec, "PASS" if ok else "FAIL", title, n))
        if not ok:
            errors.append("%s: extra run '%s' failed" % (spec, title))

    for bug, over, target, meaning in model["controls"]:
        c = dict(consts, Bug=bug, **over)
        only = [kv for kv in named_invariants(model, c) if kv[0] == target]
        n, _, bad = explore(model["init"](c), model["successors"](c), only)
        caught = bad is not None and bad[0] == target
        print("[%s] control %-17s %s %s (%s)" % (
            spec, bug, "caught by" if caught else "NOT CAUGHT by", target, meaning))
        if caught:
            print("      %d steps: %s" % (
                len(bad[1]) - 1, " -> ".join(l for l, _ in bad[1][1:])))
        else:
            errors.append("%s: control %s not caught by %s" % (spec, bug, target))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rt", default=None, help="cjcj-runtime checkout (default %s)" % DEFAULT_RT)
    args = ap.parse_args()
    rt = args.rt or DEFAULT_RT
    errors = []
    run_model(DEQUE, errors, extra=[
        ("runqGrab ring wrap (fifo, 6 tasks, 1 thief)",
         {"Families": ("fifo",), "NTasks": 6, "Thieves": (1,)}, "PushCommit:wrap")])
    run_model(MEM, errors)
    check_anchors(rt, args.rt is not None, errors)
    report_finds(rt)
    for e in errors:
        print("ERROR: " + e)
    print("RESULT: %s" % ("FAIL" if errors else "PASS"))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
