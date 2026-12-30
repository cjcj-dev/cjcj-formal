#!/usr/bin/env python3
"""Exhaustive BFS mirror of WasmGcShadowStack.tla and WasmJspiSuspendEh.tla.

Pure Python 3, no dependencies.  Checks the fixed protocols, reachability of
key witnesses, negative controls, TLA+/cfg/python identifier consistency and
the source anchors, then runs non-fatal [FIND] probes for HEAD e319d3de.
Exit code 0 when every [PASS]/[FAIL] check passes; [FIND] never fails the run.
"""
import argparse
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
results = {"PASS": 0, "FAIL": 0, "FIND": 0}


def report(kind, name, detail=""):
    results[kind] += 1
    print(f"[{kind}] {name}" + (f": {detail}" if detail else ""), flush=True)


def explore(model, stop_at_violation=True):
    """BFS; returns (states, transitions, violation, witnesses, actions)."""
    init = model.init()
    parent = {init: None}
    frontier = [init]
    witnesses, actions, transitions = set(), set(), 0

    def trace(s):
        out = []
        while parent[s] is not None:
            s, label = parent[s]
            out.append(label)
        return out[::-1]

    while frontier:
        nxt = []
        for s in frontier:
            bad = model.broken(s)
            if bad:
                if stop_at_violation:
                    return len(parent), transitions, (bad, trace(s), s), witnesses, actions
            model.witness(s, witnesses)
            for label, t in model.next(s):
                transitions += 1
                actions.add(label.split("(")[0])
                if t not in parent:
                    parent[t] = (s, label)
                    nxt.append(t)
        frontier = nxt
    return len(parent), transitions, None, witnesses, actions


def put(t, i, v):
    return t[:i] + (v,) + t[i + 1:]


# --------------------------------------------------------------------------
class WasmGcShadowStack:
    VARS = ["kind", "run", "freeHeads", "ptr", "frames", "parked", "globalRoot",
            "boundary", "depth", "mode", "mark", "sweepB", "released"]
    CONSTS = {"NBlocks": 3, "MaxDepth": 2, "TraceParkedChains": True,
              "UnlinkNeighbour": True, "RestoreRootTopOnUnwind": True}
    INVARIANTS = ["NoLiveSweep", "FreeListDisjoint", "FreeListComplete",
                  "HeadersIntact", "ShadowDepthBalanced"]
    ACTIONS = ["PushFrame", "PopFrame", "LoadRef", "StoreRef", "StoreGlobal",
               "EnterBoundary", "LeaveBoundary", "ThrowUnwind", "SuspendStack",
               "ResumeStack", "AllocSmall", "AllocLarge", "AllocTriggersGc",
               "SweepStep", "SweepEnd"]
    WITNESSES = ["parked object survives a sweep that reclaims garbage",
                 "global-only object survives a sweep",
                 "coalesce with both neighbours", "large and small object coexist",
                 "exception unwinds a frame", "heap chain of three objects"]

    def __init__(self, **over):
        self.c = dict(self.CONSTS, **over)
        self.heap_memo = {}
        self.wit = set()

    def init(self):
        n = self.c["NBlocks"]
        # index 0 is a dummy so that block b is at index b
        return (("-",) + ("FREE",) * n,
                (0,) + tuple(n if b in (1, n) else 0 for b in range(1, n + 1)),
                frozenset([1]), (0,) * (n + 1), (), (), 0,
                self.c["MaxDepth"] + 1, 0, "run", frozenset(), 0, 0)

    @staticmethod
    def close(ptr, roots):
        seen, todo = set(), [r for r in roots if r]
        while todo:
            x = todo.pop()
            if x not in seen:
                seen.add(x)
                if ptr[x]:
                    todo.append(ptr[x])
        return seen

    def heap_broken(self, kind, run, heads, quiescent):
        n = self.c["NBlocks"]
        cover = {}
        for h in heads:
            r = run[h]
            if r < 1 or h + r - 1 > n or run[h + r - 1] != r:
                return "FreeListDisjoint"
            for b in range(h, h + r):
                if kind[b] != "FREE" or b in cover:
                    return "FreeListDisjoint"
                cover[b] = h
        if quiescent:
            if any(kind[b] == "FREE" and b not in cover for b in range(1, n + 1)):
                return "FreeListComplete"
            if any(g + run[g] in heads for g in heads):
                return "FreeListComplete"
        for b in range(1, n + 1):
            if kind[b] == "HEAD":
                if b + run[b] - 1 > n or any(
                        kind[b + i] != "CONT" or run[b + i] != i for i in range(1, run[b])):
                    return "HeadersIntact"
            elif kind[b] == "CONT":
                o = run[b]
                if o >= b or kind[b - o] != "HEAD" or run[b - o] <= o:
                    return "HeadersIntact"
        return None

    def broken(self, s):
        kind, run, heads, ptr, frames, parked, glob, _, depth, mode = s[:10]
        for x in self.close(ptr, frames + parked + (glob,)):
            if kind[x] not in ("SMALL", "HEAD"):
                return "NoLiveSweep"
        key = (kind, run, heads, mode == "run")
        if key not in self.heap_memo:
            self.heap_memo[key] = self.heap_broken(*key)
        if self.heap_memo[key]:
            return self.heap_memo[key]
        return None if len(frames) == depth else "ShadowDepthBalanced"

    def witness(self, s, out):
        kind, ptr = s[0], s[3]
        if "SMALL" in kind and "HEAD" in kind:
            out.add("large and small object coexist")
        if any(a and ptr[a] and ptr[ptr[a]] and len({a, ptr[a], ptr[ptr[a]]}) == 3
               for a in range(1, len(ptr))):
            out.add("heap chain of three objects")
        out |= self.wit

    def release(self, kind, run, heads, h, n):
        """releaseRun: merge with FREE neighbours, then linkRun."""
        last = self.c["NBlocks"]
        left = run[h - 1] if h > 1 and kind[h - 1] == "FREE" else 0
        nh, m = h - left, n + left
        right = run[nh + m] if nh + m <= last and kind[nh + m] == "FREE" else 0
        t = m + right
        if left and right:
            self.wit.add("coalesce with both neighbours")
        if self.c["UnlinkNeighbour"]:
            heads = heads - {nh, nh + m}
        r = list(run)
        r[nh] = r[nh + t - 1] = t
        return tuple(r), heads | {nh}

    def next(self, s):
        (kind, run, heads, ptr, frames, parked, glob,
         bound, depth, mode, mark, sb, rel) = s
        n, maxd = self.c["NBlocks"], self.c["MaxDepth"]
        none = maxd + 1
        out = []
        heap, gc = (kind, run, heads, ptr), (mode, mark, sb, rel)

        if mode == "sweep":
            if sb <= n:
                k = kind[sb]
                size = 1 if k == "SMALL" else run[sb]
                if k in ("SMALL", "HEAD") and sb not in mark:
                    k2 = tuple("FREE" if sb <= i < sb + size else kind[i]
                               for i in range(n + 1))
                    if parked and parked[-1]:
                        self.wit.add("parked object survives a sweep that reclaims garbage")
                    if glob and glob not in frames and glob not in parked:
                        self.wit.add("global-only object survives a sweep")
                    out.append((f"SweepStep(free block {sb} x{size})",
                                (k2, run, heads, put(ptr, sb, 0), frames, parked, glob, bound,
                                 depth, mode, mark, sb + size, rel + size)))
                else:
                    r2, h2 = (self.release(kind, run, heads, sb - rel, rel)
                              if rel else (run, heads))
                    out.append((f"SweepStep(keep block {sb} x{size})",
                                (kind, r2, h2, ptr, frames, parked, glob, bound, depth,
                                 mode, mark, sb + size, 0)))
            else:
                r2, h2 = (self.release(kind, run, heads, sb - rel, rel)
                          if rel else (run, heads))
                out.append(("SweepEnd", (kind, r2, h2, ptr, frames, parked, glob, bound,
                                         depth, "run", frozenset(), 0, 0)))
            return out

        nf = len(frames)
        if nf + len(parked) < maxd:
            out.append(("PushFrame", heap + (frames + (0,), parked, glob, bound, depth + 1) + gc))
        if nf > (0 if bound == none else bound):
            out.append(("PopFrame", heap + (frames[:-1], parked, glob, bound, depth - 1) + gc))
        if bound == none:
            out.append(("EnterBoundary", heap + (frames, parked, glob, nf, depth) + gc))
        else:
            if nf == bound:
                out.append(("LeaveBoundary", heap + (frames, parked, glob, none, depth) + gc))
            if nf > bound:
                self.wit.add("exception unwinds a frame")
            f2 = frames[:bound] if self.c["RestoreRootTopOnUnwind"] else frames
            out.append(("ThrowUnwind", heap + (f2, parked, glob, none, bound) + gc))
        if bound == none and parked and not frames:
            out.append(("ResumeStack", heap + (parked, (), glob, bound, len(parked)) + gc))
        if not nf:
            return out
        if bound == none and not parked:
            out.append(("SuspendStack", heap + ((), frames, glob, bound, 0) + gc))
        top = frames[-1]
        for v in {0, glob} | {ptr[x] for x in frames if x}:
            out.append((f"LoadRef({v})", heap + (frames[:-1] + (v,), parked, glob, bound, depth) + gc))
        if top:
            for y in set(frames):
                out.append((f"StoreRef({top}.ref={y})", (kind, run, heads, put(ptr, top, y),
                                                        frames, parked, glob, bound, depth) + gc))
        out.append((f"StoreGlobal({top})", heap + (frames, parked, top, bound, depth) + gc))
        for size, name in ((1, "AllocSmall"), (2, "AllocLarge")):
            fit = [h for h in heads if run[h] >= size]
            for h in fit:
                if run[h] != min(run[o] for o in fit):
                    continue
                rest = run[h] - size
                k2, r2, h2 = list(kind), list(run), heads - {h}
                if rest:
                    r2[h + size] = r2[h + size + rest - 1] = rest
                    h2 = h2 | {h + size}
                k2[h] = "SMALL" if size == 1 else "HEAD"
                if size > 1:
                    r2[h] = size
                    for i in range(1, size):
                        k2[h + i], r2[h + i] = "CONT", i
                out.append((f"{name}(block {h})",
                            (tuple(k2), tuple(r2), h2, put(ptr, h, 0), frames[:-1] + (h,),
                             parked, glob, bound, depth) + gc))
        roots = frames + (glob,) + (parked if self.c["TraceParkedChains"] else ())
        out.append(("AllocTriggersGc", heap + (frames, parked, glob, bound, depth, "sweep",
                                               frozenset(self.close(ptr, roots)), 1, 0)))
        return out


# --------------------------------------------------------------------------
class WasmJspiSuspendEh:
    VARS = ["active", "st", "exc", "parkedTop", "rootTop", "reg", "mode", "leg",
            "recExc", "recTop", "want", "depth", "waiters", "wready", "pending", "joined"]
    CONSTS = {"MaxTop": 2, "SwitchSavesRootTop": True, "UnwindMovesException": True,
              "UnregisterOnDestroy": True, "CancelOnUnwind": True, "LegacyExitMovesExc": True}
    INVARIANTS = ["ContextIsolation", "UnwindOwnFrames", "NoLeakedTaskState", "P3NoLeak"]
    ACTIONS = ["Push", "Pop", "Throw", "Catch", "EndCatch", "StartTask", "SuspendFiber",
               "ResumeFiber", "ResumeFiberUnwind", "CompleteTask", "DestroyUnwind",
               "LegacySuspend", "LegacyResume", "LegacyResumeUnwind",
               "P3Enter", "P3Dispatch", "P3Leave", "P3Unwind"]
    WITNESSES = ["both fibers suspended with distinct exceptions in flight",
                 "import exception unwinds only the resumed fiber",
                 "legacy import exception reaches the task",
                 "legacy suspension saves an in-flight exception",
                 "all tasks completed", "two nested P3 waiters"]
    IMPORT_EXC, TASK = 5, 3

    def __init__(self, **over):
        self.c = dict(self.CONSTS, **over)

    def init(self):
        z = (0, 0, 0, 0)
        return (0, ("-", "none", "none", "none"), z, z, 0, frozenset([0]), ("run",) * 4,
                "none", 0, 0, z, z, (), (False,) * 3, 0, frozenset())

    def broken(self, s):
        (active, st, exc, ptop, root, reg, mode, leg, rexc, rtop,
         want, depth, waiters, wready, pending, joined) = s
        susp = leg == "susp"
        for c in range(4):
            if (rexc if c == 3 and susp else exc[c]) != want[c]:
                return "ContextIsolation"
        for c in range(4):
            top = (rtop if c == 3 else ptop[c]) if susp else (root if c == active else ptop[c])
            if top != depth[c]:
                return "UnwindOwnFrames"
        for t in (1, 2, 3):
            if st[t] in ("none", "done"):
                if t in reg or exc[t] or ptop[t] or mode[t] != "run":
                    return "NoLeakedTaskState"
            elif t not in reg:
                return "NoLeakedTaskState"
        if not susp and (rexc or rtop):
            return "NoLeakedTaskState"
        if joined != frozenset(waiters) or pending != sum(not wready[w] for w in waiters):
            return "P3NoLeak"
        return None

    def witness(self, s, out):
        st, exc, mode = s[1], s[2], s[6]
        if st[1] == st[2] == "suspended" and exc[1] and exc[2] and exc[1] != exc[2]:
            out.add("both fibers suspended with distinct exceptions in flight")
        if exc[1] == 5 and mode[1] == "fly" and st[2] == "suspended" and exc[2] == 3:
            out.add("import exception unwinds only the resumed fiber")
        if exc[3] == 5 and mode[3] == "fly":
            out.add("legacy import exception reaches the task")
        if s[7] == "susp" and s[8]:
            out.add("legacy suspension saves an in-flight exception")
        if st[1:] == ("done",) * 3:
            out.add("all tasks completed")
        if len(s[12]) == 2:
            out.add("two nested P3 waiters")

    def next(self, s):
        (active, st, exc, ptop, root, reg, mode, leg, rexc, rtop,
         want, depth, waiters, wready, pending, joined) = s
        out, a, c = [], active, self.c
        p3 = (waiters, wready, pending, joined)
        rec = (leg, rexc, rtop)

        if leg == "susp":  # jspiExitSuspend
            st2 = put(st, 3, "running")
            out.append(("LegacyResume", (3, st2, put(exc, 3, rexc), ptop, rtop, reg, mode,
                                         "none", 0, 0, want, depth) + p3))
            if c["LegacyExitMovesExc"]:
                e2 = put(exc, 3, 5)
            else:  # HEAD: thrown value stays in the local context's slot
                e2 = put(put(exc, 0, 5), 3, rexc)
            out.append(("LegacyResumeUnwind", (3, st2, e2, ptop, rtop, reg, put(mode, 3, "fly"),
                                               "none", 0, 0, put(want, 3, 5), depth) + p3))
            return out

        host = a == 0 and mode[0] == "run"
        if host and root == 0 and exc[0] == 0 and st[1:] == ("none",) * 3:
            core = s[:12]
            for w in (1, 2):
                if w not in waiters:
                    out.append((f"P3Enter({w})", core + ((w,) + waiters, wready, pending + 1,
                                                         joined | {w})))
            for w in waiters:
                if not wready[w]:
                    out.append((f"P3Dispatch({w})",
                                core + (waiters, put(wready, w, True), pending - 1, joined)))
            if waiters:
                w = waiters[0]
                if wready[w]:
                    out.append((f"P3Leave({w})", core + (waiters[1:], put(wready, w, False),
                                                         pending, joined - {w})))
                elif c["CancelOnUnwind"]:
                    out.append((f"P3Unwind({w})",
                                core + (waiters[1:], wready, pending - 1, joined - {w})))
                else:
                    out.append((f"P3Unwind({w})", core + (waiters[1:], wready, pending, joined)))
        if waiters:
            return out

        def switch(nxt):
            p = put(ptop, a, root if c["SwitchSavesRootTop"] else 0)
            return put(p, nxt, 0), ptop[nxt]

        if mode[a] == "run":
            if root < c["MaxTop"]:
                out.append((f"Push(ctx {a})", (a, st, exc, ptop, root + 1, reg, mode) + rec
                            + (want, put(depth, a, depth[a] + 1)) + p3))
            if root > 0 and depth[a] > 0:
                out.append((f"Pop(ctx {a})", (a, st, exc, ptop, root - 1, reg, mode) + rec
                            + (want, put(depth, a, depth[a] - 1)) + p3))
            if exc[a] == 0:
                out.append((f"Throw(ctx {a}, E{a + 1})",
                            (a, st, put(exc, a, a + 1), ptop, root, reg, put(mode, a, "fly"))
                            + rec + (put(want, a, a + 1), depth) + p3))
            else:
                out.append((f"EndCatch(ctx {a})", (a, st, put(exc, a, 0), ptop, root, reg, mode)
                            + rec + (put(want, a, 0), depth) + p3))
        else:
            out.append((f"Catch(ctx {a})", (a, st, exc, ptop, 0, reg, put(mode, a, "run")) + rec
                        + (want, put(depth, a, 0)) + p3))

        if host:
            for t in (1, 2, 3):
                p, r = switch(t)
                st2 = put(st, t, "running")
                if st[t] == "none" and (t != 3 or exc[0] == 0):
                    out.append((f"StartTask({t})", (t, st2, exc, p, r, reg | {t}, mode) + rec
                                + (want, depth) + p3))
                if t != 3 and st[t] == "suspended":
                    out.append((f"ResumeFiber({t})", (t, st2, exc, p, r, reg, mode) + rec
                                + (want, depth) + p3))
                    if exc[0] == 0:
                        e2 = put(exc, t if c["UnwindMovesException"] else 0, 5)
                        out.append((f"ResumeFiberUnwind({t}, E5)",
                                    (t, st2, e2, p, r, reg, put(mode, t, "fly")) + rec
                                    + (put(want, t, 5), depth) + p3))
        if a in (1, 2) and mode[a] == "run":
            p, r = switch(0)
            out.append((f"SuspendFiber({a})", (0, put(st, a, "suspended"), exc, p, r, reg, mode)
                        + rec + (want, depth) + p3))
        if a == 3 and mode[3] == "run":
            out.append(("LegacySuspend", (0, put(st, 3, "suspended"), put(exc, 3, 0), ptop, 0,
                                          reg, mode, "susp", exc[3], root, want, depth) + p3))
        if a:
            reg2 = reg - {a} if c["UnregisterOnDestroy"] else reg
            p, st2 = put(ptop, 0, 0), put(st, a, "done")
            if mode[a] == "run" and exc[a] == 0 and root == 0 and depth[a] == 0:
                out.append((f"CompleteTask({a})", (0, st2, exc, p, ptop[0], reg2, mode) + rec
                            + (want, depth) + p3))
            if mode[a] == "fly" and exc[0] == 0:
                out.append((f"DestroyUnwind({a})",
                            (0, st2, put(put(exc, 0, exc[a]), a, 0), p, ptop[0], reg2,
                             put(put(mode, 0, "fly"), a, "run")) + rec
                            + (put(put(want, 0, want[a]), a, 0), put(depth, a, 0)) + p3))
        return out


# --------------------------------------------------------------------------
class SameContextLegacyProbe:
    """cjw_jspi_call from the local context (cjw_enter_host returned 0).

    Re-entered exports then share the suspended caller's +16 slot.  State:
    (pc, slot, rec, own) with own = the caller's in-flight exception.
    """

    def __init__(self, fixed):
        self.fixed = fixed

    def init(self):
        return ("run", 0, 0, 0)

    def broken(self, s):
        pc, slot, _, own = s
        return "ContextIsolation" if pc == "resumed" and own and slot != own else None

    def witness(self, s, out):
        pass

    def next(self, s):
        pc, slot, rec, own = s
        if pc == "run":
            if slot == 0:
                yield "CallerThrowsAndCatches(E1, before EndCatch)", ("run", 1, 0, 1)
            yield "jspiEnterSuspend(slot saved and cleared)", ("susp", 0, slot, own)
        elif pc == "susp":
            if slot == 0:
                yield "ReenteredExportThrows(E2, escapes to JS and is dropped)", (pc, 2, rec, own)
            # Import returns normally: jspiExitSuspend restores only an empty slot.
            yield "jspiExitSuspend(unwinding=false)", (
                "resumed", rec if self.fixed or slot == 0 else slot, 0, own)


# --------------------------------------------------------------------------
def check_fixed(cls):
    name = cls.__name__
    t0 = time.time()
    n, tr, bad, wit, acts = explore(cls())
    if bad:
        report("FAIL", f"{name} fixed", f"{bad[0]} via {' -> '.join(bad[1])}")
        return
    report("PASS", f"{name} fixed protocol",
           f"{n} states, {tr} transitions, {len(cls.INVARIANTS)} invariants, {time.time() - t0:.1f}s")
    for w in cls.WITNESSES:
        report("PASS" if w in wit else "FAIL", f"{name} witness", w)
    dead = sorted(set(cls.ACTIONS) ^ acts)
    report("FAIL" if dead else "PASS", f"{name} every action fires", ", ".join(dead))


def check_buggy(cls, toggle, expect):
    _, _, bad, _, _ = explore(cls(**{toggle: False}))
    ok = bad is not None and bad[0] == expect
    detail = f"{bad[0]} in {len(bad[1])} steps: {' -> '.join(bad[1])}" if bad else "not violated"
    report("PASS" if ok else "FAIL", f"negative control {cls.__name__}/{toggle}=FALSE", detail)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def lint_tla(cls):
    name = cls.__name__
    errs = []
    raw = read(os.path.join(HERE, name + ".tla"))
    tla = re.sub(r"\\\*[^\n]*", "", re.sub(r"\(\*.*?\*\)", "", raw, flags=re.S))
    cfg = read(os.path.join(HERE, name + ".cfg"))
    if not re.search(r"^-{4,} MODULE " + name + r" -{4,}$", raw, re.M):
        errs.append("module header")
    if raw.rstrip().rsplit("\n", 1)[-1].strip("=") != "":
        errs.append("module terminator")

    def names(block):
        m = re.search(r"^" + block + r"\s+((?:\w+\s*,\s*)*\w+)", tla, re.M)
        return re.findall(r"\w+", m.group(1)) if m else []

    if names("VARIABLES") != cls.VARS:
        errs.append(f"VARIABLES {names('VARIABLES')} != {cls.VARS}")
    if set(names("CONSTANTS")) != set(cls.CONSTS):
        errs.append("CONSTANTS differ")
    cfg_consts = {k: v == "TRUE" if v in ("TRUE", "FALSE") else int(v)
                  for k, v in re.findall(r"^\s*(\w+)\s*=\s*(\w+)\s*$", cfg, re.M)}
    if cfg_consts != cls.CONSTS:
        errs.append(f"cfg constants {cfg_consts}")
    if re.findall(r"^INVARIANT (\w+)$", cfg, re.M) != cls.INVARIANTS:
        errs.append("cfg INVARIANT list differs")
    m = re.search(r"^Next ==\n(.*?)\n\n", tla, re.M | re.S)
    if not m or re.findall(r"\\/ (\w+)", m.group(1)) != cls.ACTIONS:
        errs.append("Next disjuncts differ")
    for d in cls.INVARIANTS + cls.ACTIONS + ["Init", "Next", "Spec"]:
        if not re.search(r"^" + d + r"\s*==", tla, re.M):
            errs.append(f"{d} undefined")
    report("FAIL" if errs else "PASS", f"{name} TLA+/cfg/python identifiers", "; ".join(errs))


def check_anchors(rt):
    data = json.loads(read(os.path.join(HERE, "anchors.json")))
    missing, count = [], 0
    for a in data["anchors"]:
        path = os.path.join(rt, a["file"])
        text = read(path) if os.path.isfile(path) else ""
        for sym in a["symbols"]:
            count += 1
            if not re.search(r"\b" + re.escape(sym) + r"\b", text):
                missing.append(f"{a['file']}:{sym}")
    report("FAIL" if missing else "PASS", "source anchors",
           "missing " + ", ".join(missing) if missing else f"{count} symbols found")


def func_body(text, name):
    m = re.search(r"^(?:public )?func " + name + r"\(.*?^\}", text, re.M | re.S)
    return m.group(0) if m else ""


def find_probes(rt):
    src = read(os.path.join(rt, "packages/rt_wasm/wasm_eh_reactor_jspi.cj"))
    exit_body = func_body(src, "jspiExitSuspend")
    finish = func_body(src, "finishImportThunk")
    head_shape = (re.search(r",\s*_: Bool\)", finish) is not None
                  and re.search(r"if \(wasmReadU32\(rv\.owner \+ CJW_CTX_IN_FLIGHT_EXC_OFF\) == 0u32\)",
                                exit_body) is not None)
    if not head_shape:
        print("[INFO] jspiExitSuspend/finishImportThunk no longer have the e319d3de shape; "
              "review LegacyExitMovesExc before trusting the probes")
        return
    where = "packages/rt_wasm/wasm_eh_reactor_jspi.cj jspiExitSuspend/finishImportThunk"
    _, _, bad, _, _ = explore(WasmJspiSuspendEh(LegacyExitMovesExc=False))
    if bad:
        exc = bad[2][2]
        report("FIND", "F1 (candidate) legacy JSPI import exception lost and left in the host context",
               f"{where}: {bad[0]} in {len(bad[1])} steps: {' -> '.join(bad[1])}; "
               f"task slot={exc[3]} (expected 5), local-context slot={exc[0]} (expected 0). "
               "Preconditions, not verified against production callers: cjw_jspi_call runs in a "
               "scheduler task context with no active fiber, and a managed exception crosses the import")
    _, _, bad, _, _ = explore(SameContextLegacyProbe(fixed=False))
    _, _, still, _, _ = explore(SameContextLegacyProbe(fixed=True))
    if bad and not still:
        report("FIND", "F2 (candidate, low confidence) re-entered export's exception replaces the suspended caller's",
               f"{where} (hostTop == 0): {bad[0]} in {len(bad[1])} steps: {' -> '.join(bad[1])}; "
               f"slot={bad[2][1]}, caller's own={bad[2][3]}. Precondition, not verified against "
               "production callers: an export re-entered during the suspension lets a managed "
               "exception escape to JS without CJ_MCC_EndCatch")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rt", default="/root/cj_build/wt_009_rt", help="cjcj-runtime checkout")
    args = ap.parse_args()
    start = time.time()
    for cls in (WasmGcShadowStack, WasmJspiSuspendEh):
        lint_tla(cls)
        check_fixed(cls)
    for toggle, inv in (("TraceParkedChains", "NoLiveSweep"),
                        ("UnlinkNeighbour", "FreeListDisjoint"),
                        ("RestoreRootTopOnUnwind", "ShadowDepthBalanced")):
        check_buggy(WasmGcShadowStack, toggle, inv)
    for toggle, inv in (("SwitchSavesRootTop", "UnwindOwnFrames"),
                        ("UnwindMovesException", "ContextIsolation"),
                        ("UnregisterOnDestroy", "NoLeakedTaskState"),
                        ("CancelOnUnwind", "P3NoLeak")):
        check_buggy(WasmJspiSuspendEh, toggle, inv)
    if os.path.isdir(os.path.join(args.rt, "packages/rt_wasm")):
        check_anchors(args.rt)
        find_probes(args.rt)
    else:
        report("FAIL", "runtime checkout", f"no packages/rt_wasm under {args.rt}")
    print(f"{results['PASS']} passed, {results['FAIL']} failed, "
          f"{results['FIND']} findings in {time.time() - start:.1f}s")
    return 1 if results["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
