#!/usr/bin/env python3
"""Exhaustive BFS mirror of TypeInfoCacheUnload.tla and RuntimeInitShutdownApi.tla.

Standard library only. Exit status 0 means: identifiers, frames and anchors are
consistent, both fixed protocols satisfy every cfg invariant and reach their
witnesses, and every negative control trips its named invariant. [FIND] probes
describe the e319d3de behaviour and never change the exit status.
"""
import argparse
import json
import os
import re
import sys
import time
from collections import deque, namedtuple

HERE = os.path.dirname(os.path.abspath(__file__))
FAILURES = []
T = (1, 2)


def check(ok, text):
    print(("  ok    " if ok else "  FAIL  ") + text)
    if not ok:
        FAILURES.append(text)
    return ok


def up(tup, i, v):
    """[tup EXCEPT ![i] = v] for 1-based functions."""
    return tup[:i - 1] + (v,) + tup[i:]


# --------------------------------------------------------------------------
# TypeInfoCacheUnload
# --------------------------------------------------------------------------
L = namedtuple("L", "epoch gen img lock readers invalidated tab active freed fast "
                    "kind stamp val pc re rg rt res late bad ppc gpc reg")
D, G, BUSY = 1, 2, 1  # D and G index the dispatch and generic caches
L_FIXED = dict(PurgeDrains=True, PinReaders=True, StampSampledEpoch=True,
               InvalidateAfterClear=True, GrowHoldsLock=True, CopyBeforePublish=True,
               GrowDrains=True, HitPins=False)
L_INIT = [L(2, 1, "live", "none", 0, False, (frozenset(["img"]), frozenset()), 1,
           (False, False), "none", kinds, (0, 0), ("none",) * 2, ("idle",) * 2, (0, 0), (0, 0), (1, 1),
           ("none",) * 2, (False,) * 2, (False,) * 2, "idle", "idle", False)
          for kinds in ((1, 1), (1, 2), (2, 1), (2, 2))]


def Start(s, c, r):
    if s.pc[r - 1] == "idle":
        return dict(readers=s.readers + (c["HitPins"] and s.kind[r - 1] == D), re=up(s.re, r, s.epoch),
                    late=up(s.late, r, s.invalidated), pc=up(s.pc, r, "hit"))


def Hit(s, c, r):
    if s.pc[r - 1] == "hit":
        k = s.kind[r - 1] - 1
        ok = s.stamp[k] == s.re[r - 1] and s.val[k] == "img"
        return dict(res=up(s.res, r, "img" if ok else "none"),
                    pc=up(s.pc, r, "recheck" if ok else "miss"),
                    readers=s.readers - (not ok and c["HitPins"] and s.kind[r - 1] == D))


def Recheck(s, c, r):
    if s.pc[r - 1] == "recheck":
        ok = s.stamp[s.kind[r - 1] - 1] == s.re[r - 1]
        return dict(res=up(s.res, r, "img" if ok else "none"),
                    pc=up(s.pc, r, "done" if ok else "miss"),
                    bad=up(s.bad, r, ok and s.kind[r - 1] == D and s.img == "unmapped"),
                    readers=s.readers - (c["HitPins"] and s.kind[r - 1] == D))


def MissPin(s, c, r):
    if s.kind[r - 1] == D and s.pc[r - 1] == "miss":
        return dict(readers=s.readers + c["PinReaders"], pc=up(s.pc, r, "epoch"))


def MissEpoch(s, c, r):
    if s.pc[r - 1] == "epoch":
        return dict(re=up(s.re, r, s.epoch), pc=up(s.pc, r, "load"))


def MissLoadTable(s, c, r):
    if s.pc[r - 1] == "load":
        return dict(rt=up(s.rt, r, s.active), pc=up(s.pc, r, "probe"))


def MissProbe(s, c, r):
    if s.pc[r - 1] == "probe":
        found = "img" in s.tab[s.rt[r - 1] - 1]
        return dict(res=up(s.res, r, "img" if found else "none"),
                    pc=up(s.pc, r, "fill" if found else "unpin"))


def GenEpoch(s, c, r):
    if s.kind[r - 1] == G and s.pc[r - 1] == "miss":
        return dict(re=up(s.re, r, s.epoch), pc=up(s.pc, r, "gen"))


def GenSample(s, c, r):
    if s.pc[r - 1] == "gen":
        return dict(rg=up(s.rg, r, s.gen), pc=up(s.pc, r, "gprobe"))


def GenProbe(s, c, r):
    if s.pc[r - 1] == "gprobe":
        return dict(res=up(s.res, r, s.fast), pc=up(s.pc, r, "gcheck"))


def GenCheck(s, c, r):
    if s.pc[r - 1] == "gcheck":
        ok = s.res[r - 1] == "img" and s.gen == s.rg[r - 1]
        return dict(res=up(s.res, r, "img" if ok else "none"),
                    pc=up(s.pc, r, "fill" if ok else "insert"))


def GenInsert(s, c, r):
    if s.pc[r - 1] == "insert" and s.lock == "none":
        ok = s.img == "live"
        return dict(fast="img" if ok else s.fast, res=up(s.res, r, "img" if ok else "none"),
                    pc=up(s.pc, r, "fill" if ok else "unpin"))


def FillClaim(s, c, r):
    if s.pc[r - 1] == "fill":
        e, k = s.re[r - 1], s.kind[r - 1]
        ok = s.stamp[k - 1] != BUSY and s.stamp[k - 1] < e and (s.kind[r - 1] != D or s.epoch == e)
        return dict(stamp=up(s.stamp, k, BUSY) if ok else s.stamp, pc=up(s.pc, r, "publish" if ok else "unpin"))


def FillPublish(s, c, r):
    if s.pc[r - 1] == "publish":
        k = s.kind[r - 1]
        return dict(val=up(s.val, k, s.res[r - 1]), pc=up(s.pc, r, "unpin"),
                    stamp=up(s.stamp, k, s.re[r - 1] if c["StampSampledEpoch"] else s.epoch))


def Unpin(s, c, r):
    if s.pc[r - 1] == "unpin":
        return dict(readers=s.readers - (c["PinReaders"] and s.kind[r - 1] == D), pc=up(s.pc, r, "done"))


def PurgeLock(s, c):
    if s.ppc == "idle" and s.lock == "none":
        return dict(lock="purge", ppc="clear", epoch=s.epoch + (not c["InvalidateAfterClear"]))


def PurgeClear(s, c):
    if s.ppc == "clear":
        return dict(tab=up(s.tab, s.active, s.tab[s.active - 1] - {"img"}), fast="none",
                    img="detached", ppc="gen")


def PurgeGeneration(s, c):
    if s.ppc == "gen":
        return dict(gen=s.gen + 1, ppc="inv")


def PurgeInvalidate(s, c):
    if s.ppc == "inv":
        return dict(epoch=s.epoch + c["InvalidateAfterClear"], invalidated=True,
                    lock="none", ppc="drain")


def PurgeUnmap(s, c):
    if s.ppc == "drain" and (not c["PurgeDrains"] or s.readers == 0):
        return dict(img="unmapped", ppc="done")


def GrowLock(s, c):
    if s.gpc == "idle" and (not c["GrowHoldsLock"] or s.lock == "none"):
        return dict(lock="grow" if c["GrowHoldsLock"] else s.lock, gpc="copy")


def GrowCopy(s, c):
    if s.gpc == "copy":
        early = c["CopyBeforePublish"]
        return dict(tab=up(s.tab, 2, s.tab[0]) if early else s.tab,
                    active=s.active if early else 2, gpc="pub")


def GrowPublish(s, c):
    if s.gpc == "pub":
        src = s.tab[1] if c["CopyBeforePublish"] else s.tab[0]
        return dict(tab=up(s.tab, 2, src | {"grown"}), active=2, epoch=s.epoch + 1,
                    lock="none" if c["GrowHoldsLock"] else s.lock, gpc="drain")


def GrowRelease(s, c):
    if s.gpc == "drain" and (not c["GrowDrains"] or s.readers == 0):
        return dict(freed=up(s.freed, 1, True), gpc="done")


def Register(s, c):
    if not s.reg and s.lock == "none":
        return dict(tab=up(s.tab, s.active, s.tab[s.active - 1] | {"late"}), reg=True,
                    epoch=s.epoch + 1)


def l_lost(s):
    t = s.tab[s.active - 1]
    return ((s.img != "live" or "img" in t) and (not s.reg or "late" in t) and
            (s.gpc not in ("drain", "done") or "grown" in t))


L_INV = {
    "TypeOK": lambda s: 2 <= s.epoch <= 5 and s.gen in (1, 2) and 0 <= s.readers <= 2
    and s.active in T and s.img in ("live", "detached", "unmapped") and all(0 <= x <= 5 for x in s.stamp),
    "NoStaleTypeInfo": lambda s: all(not (s.pc[i] == "done" and s.late[i]) or s.res[i] != "img"
                                     for i in (0, 1)),
    "NoUseAfterUnmap": lambda s: s.img != "unmapped" or not any(
        s.kind[i] == D and s.res[i] == "img" and s.pc[i] in ("fill", "publish", "unpin")
        for i in (0, 1)),
    "NoRetiredTableUse": lambda s: not any(s.pc[i] == "probe" and s.freed[s.rt[i] - 1]
                                           for i in (0, 1)),
    "NoLostEntry": l_lost,
}
L_PROBE = {"StrictReturnResident": lambda s: not any(s.bad)}
L_WIT = {
    "dispatch cache hit on a live image": lambda s: s.pc[0] == "recheck" and s.kind[0] == D
    and s.img == "live",
    "generic insert then fill": lambda s: s.val[1] == "img" and s.fast == "img",
    "purge waits for a pinned reader": lambda s: s.ppc == "drain" and s.readers > 0,
    "growth waits for a reader of the old slab": lambda s: s.gpc == "drain" and s.readers > 0
    and s.pc[0] == "probe" and s.rt[0] == 1,
    "late lookup after unmap misses": lambda s: s.pc[0] == "done" and s.late[0]
    and s.img == "unmapped",
    "late fill carries an old epoch": lambda s: s.val[0] == "img" and 1 < s.stamp[0] < s.epoch,
    "all actors finish": lambda s: s.pc == ("done", "done") and s.ppc == s.gpc == "done" and s.reg,
}
L_ACT = [(f, True) for f in (Start, Hit, Recheck, MissPin, MissEpoch, MissLoadTable, MissProbe,
                             GenEpoch, GenSample, GenProbe, GenCheck, GenInsert, FillClaim,
                             FillPublish, Unpin)]
L_ACT += [(f, False) for f in (PurgeLock, PurgeClear, PurgeGeneration, PurgeInvalidate,
                               PurgeUnmap, GrowLock, GrowCopy, GrowPublish, GrowRelease, Register)]

# --------------------------------------------------------------------------
# RuntimeInitShutdownApi
# --------------------------------------------------------------------------
R = namedtuple("R", "users gs boot dbl fin worker pc mut ctx safe root blk obj badScan")
TRANS = 9
F2 = (False, False)
R_FIXED = dict(InitCAS=True, ShutdownCasTwo=True, BootOnly=True, DetachBeforeRelease=True,
               JoinFinalizer=True, StopWorkers=True, C2NSavesFirst=True, RootBeforeCall=True,
               UnregisterBeforeFree=True)
R_INIT = [R(0, "none", 0, False, "none", "none", ("out",) * 2, F2, ("managed",) * 2,
           F2, F2, F2, F2, False)]
IN_CALL = ("c1", "c2", "c3", "c4", "c5")


def retainable(s):
    return s.users not in (0, TRANS)


def InitCas(s, c, t):
    if c["InitCAS"] and s.pc[t - 1] == "out" and s.users == 0:
        return dict(users=TRANS, gs="building", dbl=s.dbl or s.gs != "none",
                    pc=up(s.pc, t, "build"))


def InitLoad(s, c, t):
    if not c["InitCAS"] and s.pc[t - 1] == "out" and s.users == 0:
        return dict(pc=up(s.pc, t, "chk"))


def InitStore(s, c, t):
    if s.pc[t - 1] == "chk":
        return dict(users=TRANS, gs="building", dbl=s.dbl or s.gs != "none",
                    pc=up(s.pc, t, "build"))


def BuildOk(s, c, t):
    if s.pc[t - 1] == "build":
        return dict(users=1, gs="up", boot=t, mut=up(s.mut, t, True), pc=up(s.pc, t, "home"))


def BuildFail(s, c, t):
    if s.pc[t - 1] == "build":
        return dict(users=0, gs="none", pc=up(s.pc, t, "out"))


def Attach(s, c, t):
    if s.pc[t - 1] == "out" and retainable(s):
        return dict(users=s.users + 1, mut=up(s.mut, t, True), pc=up(s.pc, t, "home"))


def Detach(s, c, t):
    if s.pc[t - 1] == "home" and s.boot != t:
        first = c["DetachBeforeRelease"]
        return dict(mut=up(s.mut, t, False) if first else s.mut,
                    users=s.users if first else s.users - 1, pc=up(s.pc, t, "det"))


def Release(s, c, t):
    if s.pc[t - 1] == "det":
        return dict(mut=up(s.mut, t, False), pc=up(s.pc, t, "out"),
                    users=s.users - 1 if c["DetachBeforeRelease"] else s.users)


def ApplyRegister(s, c, t):
    if s.pc[t - 1] == "home":
        return dict(root=up(s.root, t, c["RootBeforeCall"]), blk=up(s.blk, t, True),
                    obj=up(s.obj, t, True), pc=up(s.pc, t, "c1"))


def C2NSave(s, c, t):
    if s.pc[t - 1] == "c1":
        first = c["C2NSavesFirst"]
        return dict(ctx=up(s.ctx, t, "native") if first else s.ctx,
                    safe=s.safe if first else up(s.safe, t, True), pc=up(s.pc, t, "c2"))


def C2NEnter(s, c, t):
    if s.pc[t - 1] == "c2":
        return dict(ctx=up(s.ctx, t, "native"), safe=up(s.safe, t, True), pc=up(s.pc, t, "c3"))


def C2NLeave(s, c, t):
    if s.pc[t - 1] == "c3":
        return dict(safe=up(s.safe, t, False), pc=up(s.pc, t, "c4"))


def C2NDelete(s, c, t):
    if s.pc[t - 1] == "c4":
        return dict(ctx=up(s.ctx, t, "managed"), pc=up(s.pc, t, "c5"))


def ApplyUnregister(s, c, t):
    if s.pc[t - 1] == "c5":
        first = c["UnregisterBeforeFree"]
        return dict(root=up(s.root, t, False) if first else s.root,
                    blk=s.blk if first else up(s.blk, t, False), pc=up(s.pc, t, "c6"))


def ApplyFree(s, c, t):
    if s.pc[t - 1] == "c6":
        return dict(root=up(s.root, t, False), blk=up(s.blk, t, False),
                    obj=up(s.obj, t, False), pc=up(s.pc, t, "home"))


def Gc(s, c):
    if s.gs == "up":
        return dict(obj=tuple(s.obj[i] and (s.root[i] or s.pc[i] == "c6") for i in (0, 1)),
                    badScan=s.badScan or any(s.root[i] and not s.blk[i] for i in (0, 1)))


def ShutRetain(s, c, t):
    if s.pc[t - 1] == "home" and retainable(s):
        return dict(users=s.users + 1, pc=up(s.pc, t, "sd1"))


def ShutCas(s, c, t):
    if s.pc[t - 1] == "sd1":
        ok = (not c["BootOnly"] or s.boot == t) and (not c["ShutdownCasTwo"] or s.users == 2)
        return dict(users=TRANS if ok else s.users - 1, gs="tearing" if ok else s.gs,
                    dbl=s.dbl or (ok and s.gs != "up"), pc=up(s.pc, t, "sd2" if ok else "home"))


def ShutDrain(s, c, t):
    if s.pc[t - 1] == "sd2":
        return dict(fin="none" if c["JoinFinalizer"] else s.fin,
                    worker="none" if c["StopWorkers"] else s.worker, pc=up(s.pc, t, "sd3"))


def ShutTear(s, c, t):
    if s.pc[t - 1] == "sd3":
        return dict(users=0, gs="none", boot=0, mut=up(s.mut, t, False), pc=up(s.pc, t, "out"))


def FinalizerStart(s, c):
    if s.gs == "up" and s.fin == "none" and retainable(s):
        return dict(fin="run")


def WorkerStart(s, c):
    if s.gs == "up" and s.worker == "none":
        return dict(worker="run")


def WorkerExit(s, c):
    if s.worker == "run":
        return dict(worker="none")


R_INV = {
    "TypeOK": lambda s: 0 <= s.users <= 9 and s.boot in (0, 1, 2)
    and s.gs in ("none", "building", "up", "tearing"),
    "NoDoubleLifecycle": lambda s: not s.dbl,
    "ShutdownDrains": lambda s: s.gs != "none" or
    (not any(s.mut) and s.fin == "none" and s.worker == "none"),
    "RetainCoversMutators": lambda s: s.gs != "up" or s.users >= sum(s.mut),
    "SafeImpliesNativeContext": lambda s: all(not s.safe[i] or s.ctx[i] == "native" for i in (0, 1)),
    "RootPinnedAcrossCall": lambda s: all(s.pc[i] not in IN_CALL or s.obj[i] for i in (0, 1)),
    "NoFreedRootScan": lambda s: not s.badScan,
}
R_WIT = {
    "runtime up with a foreign carrier": lambda s: s.gs == "up" and all(s.mut),
    "both threads inside native calls": lambda s: all(s.safe),
    "shutdown refused while retained": lambda s: s.users == 3 and s.boot
    and s.pc[s.boot - 1] == "sd1",
    "shutdown starts with finalizer and worker live": lambda s: s.gs == "tearing"
    and s.fin == s.worker == "run",
    "collection drops a boxed result root": lambda s: "c6" in s.pc and s.gs == "up",
    "non-bootstrap thread attempts shutdown": lambda s: any(
        s.pc[i] == "sd1" and s.boot == 2 - i for i in (0, 1)),
}
R_ACT = [(f, True) for f in (InitCas, InitLoad, InitStore, BuildOk, BuildFail, Attach, Detach,
                             Release, ApplyRegister, C2NSave, C2NEnter, C2NLeave, C2NDelete,
                             ApplyUnregister, ApplyFree, ShutRetain, ShutCas, ShutDrain, ShutTear)]
R_ACT += [(f, False) for f in (Gc, FinalizerStart, WorkerStart, WorkerExit)]


# --------------------------------------------------------------------------
# Search
# --------------------------------------------------------------------------
def bfs(init, acts, consts, invs, wits=None, writes=None):
    """Return (states, violated invariant or None, shortest trace, witnesses)."""
    wits, seen = wits or {}, set()
    parent, queue = {s: None for s in init}, deque(init)
    while queue:
        s = queue.popleft()
        for name, w in wits.items():
            if name not in seen and w(s):
                seen.add(name)
        for name, inv in invs.items():
            if not inv(s):
                trace = []
                while parent[s]:
                    s, label = parent[s]
                    trace.append(label)
                return len(parent), name, trace[::-1], seen
        for fn, indexed in acts:
            for args in (((1,), (2,)) if indexed else ((),)):
                d = fn(s, consts, *args)
                if d is None:
                    continue
                if writes is not None:
                    writes.setdefault(fn.__name__, set()).update(d)
                n = s._replace(**d)
                if n not in parent:
                    parent[n] = (s, fn.__name__ + ("(%d)" % args if args else ""))
                    queue.append(n)
    return len(parent), None, [], seen


# --------------------------------------------------------------------------
# TLA+/cfg/Python consistency
# --------------------------------------------------------------------------
def names(text):
    return [x.strip() for x in text.replace("\n", " ").split(",") if x.strip()]


def split_top(text):
    out, depth, cur, i = [], 0, "", 0
    while i < len(text):
        two = text[i:i + 2]
        if two in ("<<", ">>"):
            depth += 1 if two == "<<" else -1
            cur, i = cur + two, i + 2
            continue
        if text[i] == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += text[i]
        i += 1
    return [x.strip() for x in out + [cur] if x.strip()]


def consistency(model, fields, consts, acts, invs, probes, writes):
    print("[consistency] " + model)
    with open(os.path.join(HERE, model + ".tla")) as f:
        raw = f.read()
    with open(os.path.join(HERE, model + ".cfg")) as f:
        cfg = re.sub(r"\\\*.*", "", f.read())
    check(re.search(r"^-{4,} MODULE %s -{4,}$" % model, raw, re.M) is not None
          and raw.rstrip().endswith("=" * 20), "module header and footer")
    src = re.sub(r"\(\*.*?\*\)", "", raw, flags=re.S)
    balanced = all(src.count(a) == src.count(b) for a, b in ("()", "[]", "{}", ("<<", ">>")))
    check(balanced, "balanced brackets")
    tconst = names(re.search(r"^CONSTANTS(.*?)^\s*$", src, re.M | re.S).group(1))
    tvars = names(re.search(r"^VARIABLES(.*?)^\s*$", src, re.M | re.S).group(1))
    check(set(tvars) == set(fields) and len(tvars) == len(fields), "variables match (%d)" % len(tvars))
    ccfg = dict(re.findall(r"^\s+(\w+) = (TRUE|FALSE)\s*$", cfg, re.M))
    check(set(tconst) == set(consts) and
          {k: v == "TRUE" for k, v in ccfg.items()} == consts, "constants and cfg values match")
    heads = list(re.finditer(r"^(\w+)(\(\w+\))? ==", src, re.M))
    defs = {m.group(1): src[m.end():heads[i + 1].start() if i + 1 < len(heads) else len(src)]
            for i, m in enumerate(heads)}
    cinv = re.findall(r"^INVARIANT (\w+)\s*$", cfg, re.M)
    check(set(cinv) == set(invs) and set(cinv) | set(probes) <= set(defs), "invariants match (%d)" % len(cinv))
    pyacts = [f.__name__ for f, _ in acts]
    nxt = set(re.findall(r"\\/\s+(\w+)(?:\(\w+\))?", defs["Next"]))
    check(nxt == set(pyacts), "Next disjuncts match (%d)" % len(pyacts))
    groups = {k: re.search(r"<<(.*)>>", v, re.S).group(1) for k, v in defs.items()
              if re.fullmatch(r"\w*v(ars)?", k) and "<<" in v}

    def expand(items):
        out = []
        for x in items:
            out += expand(split_top(groups[x])) if x in groups else [x]
        return out
    broken = []
    for a in pyacts:
        body = defs.get(a, "")
        m = re.search(r"UNCHANGED <<(.*?)>>", body, re.S)
        same = expand(split_top(m.group(1))) if m else []
        primed = set(re.findall(r"\b(\w+)'", body))
        if primed & set(same) or primed | set(same) != set(tvars) or len(same) != len(set(same)):
            broken.append(a + " frame")
        if not writes.get(a, set()) <= primed:
            broken.append(a + " writes")
    check(not broken, "every action frames all variables and covers Python writes %s" % (broken or ""))


def anchors(rt):
    print("[anchors] " + rt)
    with open(os.path.join(HERE, "anchors.json")) as f:
        data = json.load(f)
    check(set(data) == {"suite", "anchors"} and data["suite"] == "tla/rt_loader_api", "schema")
    missing = []
    for a in data["anchors"]:
        if set(a) != {"model", "repo", "file", "symbols"}:
            missing.append("bad keys")
            continue
        try:
            with open(os.path.join(rt, a["file"]), encoding="utf-8") as f:
                text = f.read()
        except OSError:
            missing.append(a["file"])
            continue
        missing += [a["file"] + ":" + x for x in a["symbols"] if not re.search(r"\b%s\b" % x, text)]
    check(not missing, "all symbols present in source %s" % (missing or ""))


def body_has(rt, path, func, pattern):
    """None if func cannot be read, else whether its body matches pattern."""
    try:
        with open(os.path.join(rt, path), encoding="utf-8") as f:
            m = re.search(r"^public func %s\(.*?^}" % func, f.read(), re.M | re.S)
    except OSError:
        return None
    return bool(re.search(pattern, m.group(0))) if m else None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rt", default="/root/cj_build/wt_009_rt", help="cjcj-runtime checkout")
    rt = ap.parse_args().rt
    begin = time.time()
    models = (
        ("TypeInfoCacheUnload", L_INIT, L_ACT, L_FIXED, L_INV, L_PROBE, L_WIT, (
            ({"PurgeDrains": False}, "NoUseAfterUnmap"),
            ({"PinReaders": False}, "NoUseAfterUnmap"),
            ({"PinReaders": False}, "NoRetiredTableUse"),
            ({"StampSampledEpoch": False}, "NoStaleTypeInfo"),
            ({"InvalidateAfterClear": False}, "NoStaleTypeInfo"),
            ({"GrowHoldsLock": False}, "NoLostEntry"),
            ({"CopyBeforePublish": False}, "NoLostEntry"),
            ({"GrowDrains": False}, "NoRetiredTableUse"))),
        ("RuntimeInitShutdownApi", R_INIT, R_ACT, R_FIXED, R_INV, {}, R_WIT, (
            ({"InitCAS": False}, "NoDoubleLifecycle"),
            ({"ShutdownCasTwo": False}, "ShutdownDrains"),
            ({"BootOnly": False, "ShutdownCasTwo": False}, "NoDoubleLifecycle"),
            ({"DetachBeforeRelease": False}, "ShutdownDrains"),
            ({"JoinFinalizer": False}, "ShutdownDrains"),
            ({"StopWorkers": False}, "ShutdownDrains"),
            ({"C2NSavesFirst": False}, "SafeImpliesNativeContext"),
            ({"RootBeforeCall": False}, "RootPinnedAcrossCall"),
            ({"UnregisterBeforeFree": False}, "NoFreedRootScan"))),
    )
    anchors(rt)
    for name, init, acts, fixed, invs, probes, wits, controls in models:
        writes = {}
        t0 = time.time()
        n, bad, trace, seen = bfs(init, acts, fixed, invs, wits, writes)
        print("[fixed] %s: %d states, %.1fs" % (name, n, time.time() - t0))
        check(bad is None, "all cfg invariants hold %s" % ((bad, trace) if bad else ""))
        for w in wits:
            check(w in seen, "witness: " + w)
        for change, target in controls:
            n, bad, trace, _ = bfs(init, acts, dict(fixed, **change), {target: invs[target]}, None, writes)
            check(bad == target, "control %s trips %s (%d steps)" % (
                ",".join("%s=%s" % kv for kv in sorted(change.items())), target, len(trace)))
        consistency(name, init[0]._fields, fixed, acts, invs, probes, writes)

    # The bootstrap reference already fails the CAS on 2 for any other thread, so
    # the bootstrap-TLS test alone is redundant; the combined control needs both.
    _, bad, _, _ = bfs(R_INIT, R_ACT, dict(R_FIXED, BootOnly=False), R_INV)
    check(bad is None, "BootOnly=False alone stays safe (redundant guard)")
    print("[probes] e319d3de behaviour, not counted in the exit status")
    _, bad, trace, _ = bfs(R_INIT, R_ACT, dict(R_FIXED, StopWorkers=False), R_INV)
    stops = body_has(rt, "packages/rt_api/src/rt_runtime_state.cj", "rtApiStateShutdown",
                     r"ScheduleStop|MN_JOIN|schedLiveFini")
    if bad and stops is False:
        print("  [FIND] rt_runtime_state.cj rtApiStateShutdown: M:N worker mutators are not drained.")
        print("         rtWorkerStart (rt_mn.cj) binds a mutator without rtRetainRuntime, and shutdown")
        print("         neither stops the schedule nor joins workers. Violates %s." % bad)
        print("         trace: " + " -> ".join(trace))
    else:
        print("  worker drain gap not present in this checkout (source check: %s)" % stops)
    _, bad, trace, _ = bfs(L_INIT, L_ACT, L_FIXED, L_PROBE)
    pins = body_has(rt, "packages/rt_loader/src/type_lookup_cache.cj", "loaderGetMTableAndOuterTI",
                    r"TIM_OFF_READERS")
    if bad and pins is False:
        print("  [FIND] (conditional) type_lookup_cache.cj loaderGetMTableAndOuterTI: a hit checks the")
        print("         slot against the epoch sampled at entry and takes no TIM_OFF_READERS pin, so an")
        print("         overlapping hit can return image memory after unload unmaps it. This is a defect")
        print("         only if callers do not themselves keep the providing image alive.")
        print("         trace: " + " -> ".join(trace))
    n, bad, _, _ = bfs(L_INIT, L_ACT, dict(L_FIXED, HitPins=True), dict(L_INV, **L_PROBE))
    print("  candidate HitPins=True: %s (%d states)" % (bad or "all invariants and the probe hold", n))

    print("[result] %s in %.1fs" % ("FAIL: %d" % len(FAILURES) if FAILURES else "PASS", time.time() - begin))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
