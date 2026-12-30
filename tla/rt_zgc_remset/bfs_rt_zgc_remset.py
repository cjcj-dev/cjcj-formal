#!/usr/bin/env python3
"""Exhaustive BFS mirror of ZgcRemsetBarrier.tla and ZgcAllocStallCycle.tla.

Pure Python 3, no dependencies. Exit 0 iff every expected verdict holds:
the fixed protocols pass, each negative control fails with the expected
invariant, witnesses are reachable, and identifiers/anchors are consistent.
[FIND] probes describe HEAD e319d3de defects and never affect the exit code.
"""
import argparse
import json
import os
import re
import sys
import time
from collections import deque, namedtuple

HERE = os.path.dirname(os.path.abspath(__file__))


def bfs(init, step, invariants, witnesses=(), terminal=None):
    """Returns (violated invariant or None, trace, state count, witnesses hit)."""
    parent, queue, hit = {}, deque(), set()

    def trace(s):
        out = []
        while s is not None:
            prev, label = parent[s]
            out.append((label, s))
            s = prev
        return out[::-1]

    def check(s):
        for name, fn in witnesses:
            if name not in hit and fn(s):
                hit.add(name)
        for name, fn in invariants:
            if not fn(s):
                return name
        return None

    for s in init:
        if s not in parent:
            parent[s] = (None, "Init")
            queue.append(s)
            bad = check(s)
            if bad:
                return bad, trace(s), len(parent), hit
    while queue:
        s = queue.popleft()
        n = 0
        for label, t in step(s):
            n += 1
            if t not in parent:
                parent[t] = (s, label)
                bad = check(t)
                if bad:
                    return bad, trace(t), len(parent), hit
                queue.append(t)
        if n == 0 and terminal and not terminal(s):
            return "NoStuckWaiter", trace(s), len(parent), hit
    return None, None, len(parent), hit


# --------------------------------------------------------------------------
# ZgcRemsetBarrier
# --------------------------------------------------------------------------
R = namedtuple("R", "markP remapP cycle gpc map ghost atStart bits fld tgt val col fOld mpc buf tmp")
REMSET_CONST = dict(Mutators=2, MaxCycles=3, PromoteCycle=1, AtomicBitSet=True, FlushBeforeFlip=True,
                    ForceStoreBad=True, RecolorAtPromotion=True)
SLOTS = (0, 1)  # "f", "g": two fields whose bits share one bitmap word
E = frozenset()


def put(t, i, v):
    return t[:i] + (v,) + t[i + 1:]


def remset_model(c):
    muts = range(c["Mutators"])

    def is_old(s, x):
        return x == 1 or s.fOld

    def both(s):
        return (0, s.remapP, True)  # 'm' is irrelevant once both remembered bits are set

    def store_good(s, x):
        return s.col[x] == (s.markP, s.remapP, False)

    def remember(s, xs, idx=None):
        cur = s.markP if idx is None else idx
        return s._replace(map=put(s.map, cur, s.map[cur] | xs), ghost=s.ghost | xs)

    def flush_all(s):
        xs = frozenset(x for b in s.buf for x in b if is_old(s, x))
        return remember(s, xs)._replace(buf=(E,) * len(muts))

    def init():
        yield R(0, 0, 0, "idle", (E, E), E, E, E, 0, "O", ("O", "O"), ((0, 0, False), (0, 0, True)),
                False, ("idle",) * len(muts), (E,) * len(muts), (E,) * len(muts))

    def step(s):
        cur, prev = s.markP, 1 - s.markP
        for m in muts:
            pc = s.mpc[m]
            if pc == "idle":
                for x in SLOTS:
                    b = s.buf if store_good(s, x) else put(s.buf, m, s.buf[m] | {x})
                    yield "MCheck(m%d,%s)%s" % (m + 1, "fg"[x], "[fast path]" if store_good(s, x) else "[buffered]"), \
                        s._replace(mpc=put(s.mpc, m, "storef" if x == 0 else "storeg"), buf=b)
                    if s.col[x][1] != s.remapP:
                        yield "MLoad(m%d,%s)" % (m + 1, "fg"[x]), s._replace(col=put(s.col, x, both(s)))
                for x in s.buf[m]:
                    if c["AtomicBitSet"]:
                        t = s._replace(buf=put(s.buf, m, s.buf[m] - {x}))
                        yield "MFlush(m%d,%s)" % (m + 1, "fg"[x]), remember(t, frozenset([x])) if is_old(s, x) else t
                    elif is_old(s, x):
                        yield "MFlushRead(m%d,%s)" % (m + 1, "fg"[x]), s._replace(
                            mpc=put(s.mpc, m, "rmwf" if x == 0 else "rmwg"), tmp=put(s.tmp, m, s.map[cur]))
            elif pc[:3] == "rmw":
                x = 0 if pc == "rmwf" else 1
                yield "MFlushWrite(m%d,%s)" % (m + 1, "fg"[x]), s._replace(
                    map=put(s.map, cur, s.tmp[m] | {x}), ghost=s.ghost | {x}, tmp=put(s.tmp, m, E),
                    mpc=put(s.mpc, m, "idle"), buf=put(s.buf, m, s.buf[m] - {x}))
            else:
                x = 0 if pc == "storef" else 1
                for v in ("Y", "O"):
                    yield "MStore(m%d,%s:=%s)" % (m + 1, "fg"[x], v), s._replace(
                        val=put(s.val, x, v), col=put(s.col, x, (s.markP, s.remapP, False)),
                        mpc=put(s.mpc, m, "idle"))
        safe = all(p == "idle" for p in s.mpc)
        g = s.gpc
        if g == "idle" and s.cycle < c["MaxCycles"] and safe:
            t = flush_all(s) if c["FlushBeforeFlip"] else s
            t = t._replace(markP=prev, cycle=s.cycle + 1, gpc="scanload", ghost=E,
                           atStart=frozenset(x for x in SLOTS if is_old(s, x) and s.val[x] == "Y"))
            yield "MarkStart", t if c["FlushBeforeFlip"] else flush_all(t)
        elif g == "scanload":
            yield "ScanLoad", s._replace(bits=s.map[prev], gpc="scanclear", atStart=E)
        elif g == "scanclear":
            yield "ScanClear", s._replace(map=put(s.map, prev, E), gpc="scanfield")
        elif g == "scanfield":
            if not s.bits:
                yield "ScanDone", s._replace(gpc="markend")
            for x in s.bits:
                col = s.col if s.col[x][1] == s.remapP else put(s.col, x, both(s))
                yield "ScanMark(%s)" % "fg"[x], s._replace(col=col, tgt=s.val[x], fld=x, gpc="scanact")
        elif g == "scanact":
            t = s._replace(bits=s.bits - {s.fld}, gpc="scanfield", fld=0, tgt="O")
            if s.tgt == "Y":
                t = remember(t, frozenset([s.fld]))
            elif c["ForceStoreBad"]:
                t = t._replace(col=put(s.col, s.fld, (0, s.col[s.fld][1], True)))
            yield "ScanAct(%s)" % "fg"[s.fld], t
        elif g == "markend" and safe:
            yield "MarkEnd", flush_all(s)._replace(gpc="prepare")
        elif g == "prepare":
            t = s._replace(gpc="relstart")
            if s.cycle == c["PromoteCycle"]:
                t = t._replace(col=put(s.col, 0, both(s)))
            yield "Prepare", t
        elif g == "relstart" and safe:
            yield "RelocStart", flush_all(s)._replace(
                remapP=1 - s.remapP, gpc="promo", fOld=s.fOld or s.cycle == c["PromoteCycle"])
        elif g == "promo":
            t = s._replace(gpc="idle")
            if s.cycle == c["PromoteCycle"]:
                if s.val[0] == "Y":
                    t = remember(t, frozenset([0]))
                elif c["RecolorAtPromotion"]:
                    t = t._replace(col=put(s.col, 0, (0, s.col[0][1], True)))
            yield "PromoFields", t

    def no_missed(s):
        if s.gpc == "scanload" and not s.atStart <= s.map[1 - s.markP]:
            return False
        for x in SLOTS:
            if is_old(s, x) and s.val[x] == "Y" and not (
                    x in s.map[s.markP] or x in s.bits or any(x in b for b in s.buf)
                    or (s.gpc == "scanload" and x in s.map[1 - s.markP])
                    or (s.gpc == "promo" and x == 0 and s.cycle == c["PromoteCycle"])):
                return False
        return True

    invariants = [("NoBitmapWordCorruption", lambda s: s.map[s.markP] == s.ghost),
                  ("NoMissedRemsetRef", no_missed)]
    witnesses = [
        ("store races scan", lambda s: s.gpc in ("scanfield", "scanact") and any(p[:5] == "store" for p in s.mpc)),
        ("re-remembered field", lambda s: s.gpc == "scanfield" and s.map[s.markP] and s.buf == (E,) * len(muts)),
        ("promoted slot remembered", lambda s: s.fOld and s.val[0] == "Y" and 0 in s.map[s.markP]),
        ("epoch wrap window (third mark)", lambda s: s.cycle == 3 and s.fOld and s.gpc == "scanload"),
    ]
    return list(init()), step, invariants, witnesses, None


# --------------------------------------------------------------------------
# ZgcAllocStallCycle
# --------------------------------------------------------------------------
A = namedtuple("A", "free live gY gO request active drv lock pro pc delta maj dbl prog armed full left")
ALLOC_CONST = dict(Allocators=2, MaxPages=2, MaxAllocs=2, FutexCompares=True, InlineUnderLock=True,
                   OomNeedsMajor=True, BusyDoubleWait=True)
WAITING = ("await", "fwait", "asleep")
STALLED = WAITING + ("collect",)


def alloc_model(c):
    al = range(c["Allocators"])
    n = len(al)

    def progress(s):
        return s._replace(prog=(True,) * n)

    def reclaim(s, major):
        k = s.gY + (s.gO if major else 0)
        t = s._replace(free=s.free + k, gY=0, gO=0 if major else s.gO)
        return progress(t) if k else t

    def reset(s, a, pc):
        return s._replace(pc=put(s.pc, a, pc), delta=put(s.delta, a, 0), maj=put(s.maj, a, False),
                          dbl=put(s.dbl, a, False), prog=put(s.prog, a, False),
                          armed=put(s.armed, a, False), full=put(s.full, a, False))

    def init():
        p = c["MaxPages"]
        for live in range(p + 1):
            for gY in range(p + 1 - live):
                for drv in ("off", "idle"):
                    yield A(0, live, gY, p - live - gY, 0, 0, drv, 0, True, ("try",) * n, (0,) * n,
                            (False,) * n, (False,) * n, (False,) * n, (False,) * n, (False,) * n,
                            (c["MaxAllocs"],) * n)

    def step(s):
        on = s.drv != "off"
        for a in al:
            pc, tag = s.pc[a], "(a%d)" % (a + 1)
            if pc in ("try", "retry") and s.free:
                for keep in (True, False):
                    left = s.left[a] - 1
                    t = progress(s)._replace(free=s.free - 1, live=s.live + keep, gY=s.gY + (not keep),
                                             left=put(s.left, a, left))
                    yield "AllocOk" + tag, reset(t, a, "try" if left else "done")
            elif pc == "try":
                yield "AllocFail" + tag, reset(s, a, "collect")
            elif pc == "retry":
                yield "RetryFail" + tag, s._replace(pc=put(s.pc, a, "decide"))
            elif pc == "decide":
                may = s.maj[a] or not c["OomNeedsMajor"]
                if may and not s.prog[a] and s.active == 0:
                    yield "Decide" + tag, s._replace(pc=put(s.pc, a, "oom"))
                else:
                    yield "Decide" + tag, s._replace(pc=put(s.pc, a, "collect"), maj=put(s.maj, a, True),
                                                     prog=put(s.prog, a, False))
            elif pc == "collect" and on and s.lock == 0:
                busy = s.active != 0
                want = 2 if s.maj[a] else 1
                req = max(s.request, want) if (s.maj[a] or not busy) else s.request
                yield "Collect" + tag, s._replace(
                    pc=put(s.pc, a, "await"), delta=put(s.delta, a, 0), request=req,
                    dbl=put(s.dbl, a, s.maj[a] and busy and c["BusyDoubleWait"]))
            elif pc == "collect" and not on and (s.lock == 0 or not c["InlineUnderLock"]):
                yield "InlineBegin" + tag, s._replace(pc=put(s.pc, a, "inline"),
                                                      lock=a + 1 if c["InlineUnderLock"] else 0)
            elif pc == "inline":
                t = reclaim(s, s.maj[a])
                yield "InlineEnd" + tag, t._replace(pc=put(s.pc, a, "retry"), lock=0,
                                                    full=put(s.full, a, s.full[a] or s.maj[a]))
            elif pc == "await":
                if s.delta[a] == 0:
                    yield "Await" + tag, s._replace(pc=put(s.pc, a, "fwait"))
                elif s.dbl[a] and s.delta[a] == 1:
                    yield "Await" + tag, s._replace(delta=put(s.delta, a, 0), dbl=put(s.dbl, a, False))
                else:
                    yield "Await" + tag, s._replace(pc=put(s.pc, a, "retry"), delta=put(s.delta, a, 0),
                                                    dbl=put(s.dbl, a, False))
            elif pc == "fwait":
                sleep = s.delta[a] == 0 or not c["FutexCompares"]
                yield "FutexWait" + tag, s._replace(pc=put(s.pc, a, "asleep" if sleep else "await"))
        if s.drv == "off":
            yield "DriverStart", s._replace(drv="idle")
        elif s.drv == "idle":
            if s.request and s.lock == 0:
                armed = tuple(s.armed[a] or (s.request == 2 and s.pc[a] in STALLED) for a in al)
                yield "DriverTake", s._replace(active=s.request, request=0, drv="run", armed=armed)
            if s.pro and s.request == 0 and s.lock == 0:
                yield "PostProactive", s._replace(request=1, pro=False)
        elif s.drv == "run":
            yield "DriverReclaim", reclaim(s, s.active == 2)._replace(drv="finish")
        elif s.drv == "finish" and s.lock == 0:
            yield "DriverFinish", s._replace(
                active=0, drv="wake", armed=(False,) * n,
                full=tuple(s.full[a] or s.armed[a] for a in al),
                delta=tuple(min(2, s.delta[a] + 1) if s.pc[a] in WAITING else s.delta[a] for a in al))
        elif s.drv == "wake":
            yield "DriverWake", s._replace(drv="idle", pc=tuple("await" if p == "asleep" else p for p in s.pc))

    def no_lost(s):
        for a in al:
            if s.pc[a] in WAITING and s.delta[a] == 0 and not (s.drv != "off" and (s.active or s.request)):
                return False
            if s.pc[a] == "asleep" and s.delta[a] and s.drv != "wake":
                return False
        return True

    invariants = [
        ("NoLostAllocWakeup", no_lost),
        ("SingleActiveCycle", lambda s: (s.drv in ("run", "finish")) + sum(p == "inline" for p in s.pc) <= 1),
        ("OomOnlyAfterFullGC", lambda s: all(s.full[a] for a in al if s.pc[a] == "oom")),
        ("PageConservation", lambda s: s.free + s.live + s.gY + s.gO == c["MaxPages"]),
    ]
    witnesses = [
        ("OOM after full GC", lambda s: "oom" in s.pc),
        ("two allocators asleep on one epoch", lambda s: s.pc == ("asleep", "asleep")),
        ("stalled allocator later succeeds", lambda s: "done" in s.pc and "oom" not in s.pc),
        ("major request joins a busy cycle", lambda s: any(s.dbl)),
        ("inline collection without driver", lambda s: "inline" in s.pc and s.drv == "off"),
    ]
    terminal = lambda s: all(p in ("done", "oom") for p in s.pc)
    return list(init()), step, invariants, witnesses, terminal


# --------------------------------------------------------------------------
MODELS = {
    "ZgcRemsetBarrier": (remset_model, REMSET_CONST, [
        (dict(ForceStoreBad=False), "NoMissedRemsetRef", "dropped old-to-old edge keeps a one-epoch colour"),
        (dict(FlushBeforeFlip=False), "NoMissedRemsetRef", "store buffers flushed after the remset flip"),
        (dict(AtomicBitSet=False), "NoBitmapWordCorruption", "plain read-modify-write bit set"),
        (dict(RecolorAtPromotion=False), "NoMissedRemsetRef", "HEAD promotion path (see [FIND])"),
    ]),
    "ZgcAllocStallCycle": (alloc_model, ALLOC_CONST, [
        (dict(FutexCompares=False), "NoLostAllocWakeup", "wait does not re-compare the completion word"),
        (dict(InlineUnderLock=False), "SingleActiveCycle", "driverless collection without ZH_REQUEST_LOCK"),
        (dict(OomNeedsMajor=False), "OomOnlyAfterFullGC", "exhaustion reported after a minor or joined cycle"),
        (dict(BusyDoubleWait=False), "OomOnlyAfterFullGC", "major request satisfied by the cycle already running"),
    ]),
}


def run(name, **override):
    factory, const, _ = MODELS[name]
    init, step, inv, wit, term = factory(dict(const, **override))
    bad, trace, count, hit = bfs(init, step, inv, wit, term)
    return bad, trace, count, hit, [w for w, _ in wit], [i for i, _ in inv]


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def check_identifiers(fail):
    """TLA+, cfg and Python must agree on constants, invariants and action names."""
    source = read(os.path.abspath(__file__))
    for name, (factory, const, _) in MODELS.items():
        tla, cfg = read(os.path.join(HERE, name + ".tla")), read(os.path.join(HERE, name + ".cfg"))
        if not re.search(r"^-+ MODULE %s -+" % name, tla, re.M):
            fail("%s.tla: module header mismatch" % name)
        given = dict(re.findall(r"^\s*(\w+)\s*=\s*(.+?)\s*$", cfg, re.M))
        declared = set(re.findall(r"\w+", re.search(r"^CONSTANTS(.*?)^\s*$", tla, re.M | re.S).group(1)))
        if not set(given) == declared == set(const):
            fail("%s: constants differ: cfg=%s tla=%s py=%s" % (name, sorted(given), sorted(declared), sorted(const)))
        for k, v in const.items():
            got = given.get(k, "")
            want = {True: "TRUE", False: "FALSE"}[v] if isinstance(v, bool) else str(v)
            if got.startswith("{"):
                got = str(len(got.split(",")))
            if got != want:
                fail("%s: constant %s cfg=%s py=%s" % (name, k, given.get(k), v))
        invs = set(re.findall(r"^INVARIANT\s+(\w+)", cfg, re.M)) - {"TypeOK"}
        py = {i for i, _ in factory(dict(const))[2]}
        if invs != py:
            fail("%s: invariants differ: cfg=%s py=%s" % (name, sorted(invs), sorted(py)))
        for i in invs | {"TypeOK"}:
            if not re.search(r"^%s ==" % i, tla, re.M):
                fail("%s.tla: %s is not defined" % (name, i))
        body = source[source.index("def " + factory.__name__):]
        body = body[:body.index("\n# ----")]
        actions = set(re.findall(r'yield "(\w+)', body))
        nxt = re.search(r"^Next ==(.*?)^\s*$", tla, re.M | re.S).group(1)
        used = {w for w in re.findall(r"\b([A-Z]\w+)\b", nxt)} - declared - {"Slots", "E", "A"}
        if used != actions:
            fail("%s: actions differ: only tla=%s only py=%s" % (name, sorted(used - actions), sorted(actions - used)))


def check_anchors(rt, fail):
    doc = json.loads(read(os.path.join(HERE, "anchors.json")))
    if doc.get("suite") != "tla/rt_zgc_remset":
        fail("anchors.json: wrong suite")
    seen, total = set(), 0
    for a in doc["anchors"]:
        seen.add(a["model"])
        path = os.path.join(rt, a["file"])
        if not os.path.isfile(path):
            fail("anchor file missing: " + path)
            continue
        text = read(path)
        for sym in a["symbols"]:
            total += 1
            if not re.search(r"\b(?:func|const|struct|let|var)\s+%s\b" % re.escape(sym), text):
                fail("anchor symbol %s not defined in %s" % (sym, a["file"]))
    if seen != set(MODELS):
        fail("anchors.json: models %s" % sorted(seen))
    return total


def head_has_promotion_window(rt):
    """True while HEAD neither recolours in zRememberPromotedFields nor prepares inside the pause."""
    text = read(os.path.join(rt, "packages/rt_zgc_cycle/src/z_relocate.cj"))
    body = text[text.index("func zRememberPromotedFields"):]
    body = body[:body.index("\n}\n")]
    return not re.search(r"CasU64|CasValU64|REMEMBERED_MASK|zLoadBarrier|zMakeLoadGood", body)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rt", default="/root/cj_build/wt_009_rt", metavar="DIR", help="cjcj-runtime checkout")
    args = ap.parse_args()
    failures = []

    def fail(msg):
        failures.append(msg)
        print("  FAIL " + msg)

    print("== identifiers and anchors")
    check_identifiers(fail)
    print("  %d anchor symbols checked under %s" % (check_anchors(args.rt, fail), args.rt))
    for name, (_, _, controls) in MODELS.items():
        print("== " + name)
        t0 = time.time()
        bad, trace, count, hit, wits, invs = run(name)
        if bad:
            fail("%s violates %s" % (name, bad))
            for label, s in trace:
                print("      %-28s %s" % (label, s))
        else:
            print("  PASS fixed protocol: %d states, %.1fs, %s" % (count, time.time() - t0, ", ".join(invs)))
        for w in wits:
            if w in hit:
                print("  PASS witness: " + w)
            elif not bad:
                fail("witness unreachable: " + w)
        for override, expected, why in controls:
            bad, trace, count, _, _, _ = run(name, **override)
            if bad == expected:
                print("  PASS negative control %s: %s in %d steps (%s)" % (override, bad, len(trace) - 1, why))
            else:
                fail("negative control %s: expected %s, got %s" % (override, expected, bad))

    print("== HEAD probes (non-fatal)")
    if head_has_promotion_window(args.rt):
        bad, trace, _, _, _, _ = run("ZgcRemsetBarrier", RecolorAtPromotion=False)
        print("[FIND] z_relocate.cj zPreparePromotion/zRememberPromotedFields: %s" % bad)
        print("       zPreparePromotion forces both remembered bits concurrently, before the relocate-start pause.")
        print("       A store of an old target in between leaves a one-epoch colour on a slot that then becomes old;")
        print("       zRememberPromotedFields skips it. Two young cycles later the colour is store-good again, so")
        print("       zPreStore skips the remembered set for an old-to-young store. Shortest trace (f = promoted slot):")
        for i, (label, s) in enumerate(trace):
            print("       %2d %-26s cycle=%d gc=%-9s f=%s colour(mark,remap,both)=%s" % (
                i, label, s.cycle, s.gpc, s.val[0], tuple(int(v) for v in s.col[0])))
    else:
        print("  promotion window: source pattern no longer present, probe skipped")
    print("RESULT: %s" % ("FAIL (%d)" % len(failures) if failures else "PASS"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
