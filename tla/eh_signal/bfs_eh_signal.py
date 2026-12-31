#!/usr/bin/env python3
"""Exhaustive explicit-state checks for the EH and signal protocols of cjcj-runtime.

Pure Python 3, no dependencies.  Mirrors SignalStackGuard.tla and
ExceptionUnwindRoot.tla action for action.

  PASS  a protocol kept every invariant over its whole reachable state space, can
        always finish and reached its witnesses; or a negative control violated
        exactly the invariant named for it; or a consistency check held
  FIND  the model of what the source does today violates an invariant.  Printed
        with its shortest trace, but not a failure
  SKIP  a check that needs the runtime checkout, which is absent
  FAIL  anything else; exit status 1

usage: bfs_eh_signal.py [--rt DIR] [-v]     (-v also prints the control traces)

Findings in e319d3de.  They come from reading the source and from these models;
none was reproduced on a running binary.

F1  Standalone M:N loses every preempt request.
    schedTrampThreadEntry (packages/rt_sched/sched_live.cj) points
    THR_OFF_PREEMPT_FLAG / _REQ at the worker's TLD.  dispatchSlot
    (rt_sched/standalone.cj) and MN_DISPATCH (rt_api/src/rt_mn.cj) then make the
    task's own TLD current and do not move the pointers.  schmonCheckProcPreempt
    and schmonPreemptProcessor keep writing to the worker's TLD, which the task
    never reads.  In addition nothing in rt_api calls schedLivePreemptResched:
    rtSafepoint and MN_POLL only poll the collector.  A task that never blocks
    keeps its processor.  Fixing the address alone is not enough.
F2  The guard can be re-armed while StackOverflowError is being built.
    rtSafepoint and MN_POLL call ehReArmStackGuard, whose only test is
    SP > saved guard.  A large frame overflows with SP still above the guard, so
    a poll inside the raiser re-arms it and the next prologue raises a second,
    nested StackOverflowError.  dispatchSlot (cjtEffectiveGuard) does the same
    after a park.  Effect: a redundant nested raise.  The safety invariants the
    suite was asked for still hold, and this script checks that they do.
F3  ehWalk (rt_eh/src/exception_throw.cj) has no monotonicity test.
    ehPrepareTransfer rejects next <= fa; ehWalk, used when a C++ EhFrameTable is
    bound, follows the chain through ehUnwindMachineFrame until the anchor.  It
    needs a corrupt frame-pointer chain to loop, so this is hardening.
"""
import argparse
import json
import os
import re
import sys
import time
from collections import deque, namedtuple
from itertools import product

HERE = os.path.dirname(os.path.abspath(__file__))
MAX_STATES = 3_000_000
VERBOSE = False
results = {"PASS": 0, "FAIL": 0, "SKIP": 0, "FIND": 0}


def report(kind, name, detail):
    results[kind] += 1
    print(f"[{kind}] {name}: {detail}", flush=True)


class SignalStackGuard:
    CONSTANTS = dict(MaxSof=2, MaxReq=2, MaxSig=2, MaxNest=2, SharedWord=False,
                     PublishToTask=True, SaveIfNonzero=True, RearmOnCatch=True,
                     RearmInConstruct=False, SemFirst=False)
    State = namedtuple("State", "pc sp guard saved stack taskFlag owed gc nsof nreq "
                                "pend sem npc dpc dcur nsig")
    ACTIONS = ("Overflow NestedOverflow Save Disarm ConstructDone Take Transfer BeginCatch "
               "EndCatch Poll Switch RequestPreempt ArmGc NotifyA NotifyB DLoad DCas DBlock").split()
    INVARIANTS = ("TypeOK PreemptNotLost GuardRearmed NestedSofSane ConstructUnguarded "
                  "SignalNotStranded").split()
    MANAGED = ("run", "construct", "handler")
    G = 1

    def __init__(self, **over):
        assert set(over) <= set(self.CONSTANTS), over
        self.__dict__.update({**self.CONSTANTS, **over})

    def init(self):
        yield self.State("run", 2, self.G, 0, (), False, False, False, 0, 0,
                         0, 0, "idle", "load", 0, 0)

    def rearm(self, s, on):
        return s.saved if on and s.guard == 0 and s.saved != 0 else s.guard

    def may_rearm(self, s):
        return s.sp > 0 and (s.pc != "construct" or self.RearmInConstruct)

    def Overflow(self, s):
        if s.pc in ("run", "handler") and s.guard == self.G and s.nsof < self.MaxSof:
            for sp in (0, 1):
                yield s._replace(pc="save", sp=sp, nsof=s.nsof + 1)

    def NestedOverflow(self, s):
        if s.pc == "construct" and len(s.stack) < self.MaxNest:
            yield s._replace(stack=s.stack + (s.sp,), sp=0, pc="save")

    def Save(self, s):
        if s.pc == "save":
            keep = self.SaveIfNonzero and s.guard == 0
            yield s._replace(saved=s.saved if keep else s.guard, pc="disarm")

    def Disarm(self, s):
        if s.pc == "disarm":
            yield s._replace(guard=0, taskFlag=False if self.SharedWord else s.taskFlag, pc="construct")

    def ConstructDone(self, s):
        if s.pc == "construct":
            yield s._replace(pc="take")

    def Take(self, s):
        if s.pc == "take":
            if len(s.stack) == 0:
                yield s._replace(pc="unwind")
            else:
                yield s._replace(sp=s.stack[-1], stack=s.stack[:-1])

    def Transfer(self, s):
        if s.pc == "unwind":
            yield s._replace(sp=2, guard=self.rearm(s, self.RearmOnCatch), pc="land")

    def BeginCatch(self, s):
        if s.pc == "land":
            yield s._replace(guard=self.rearm(s, self.RearmOnCatch), pc="handler")

    def EndCatch(self, s):
        if s.pc == "handler":
            yield s._replace(guard=self.rearm(s, self.RearmOnCatch), pc="run")

    def Poll(self, s):
        if s.pc in self.MANAGED and (s.gc or s.taskFlag):
            yield s._replace(guard=self.rearm(s, self.may_rearm(s)), gc=False, taskFlag=False,
                             owed=False if s.taskFlag else s.owed)

    def Switch(self, s):
        if s.pc in self.MANAGED:
            yield s._replace(guard=self.G if self.may_rearm(s) else 0, saved=self.G)

    def RequestPreempt(self, s):
        if s.nreq < self.MaxReq:
            yield s._replace(nreq=s.nreq + 1, owed=True,
                             taskFlag=True if self.PublishToTask else s.taskFlag)

    def ArmGc(self, s):
        if not s.gc:
            yield s._replace(gc=True)

    def NotifyA(self, s):
        if s.npc == "idle" and s.nsig < self.MaxSig:
            yield s._replace(nsig=s.nsig + 1, npc="second",
                             pend=s.pend if self.SemFirst else s.pend + 1,
                             sem=s.sem + 1 if self.SemFirst else s.sem)

    def NotifyB(self, s):
        if s.npc == "second":
            yield s._replace(npc="idle", pend=s.pend + 1 if self.SemFirst else s.pend,
                             sem=s.sem if self.SemFirst else s.sem + 1)

    def DLoad(self, s):
        if s.dpc == "load":
            yield s._replace(dcur=s.pend, dpc="cas" if s.pend > 0 else "block")

    def DCas(self, s):
        if s.dpc == "cas":
            hit = s.pend == s.dcur
            yield s._replace(pend=s.pend - 1 if hit else s.pend, dpc="load" if hit else "block", dcur=0)

    def DBlock(self, s):
        if s.dpc == "block" and s.sem > 0:
            yield s._replace(sem=s.sem - 1, dpc="load")

    def TypeOK(self, s):
        return (s.pc in ("run", "save", "disarm", "construct", "take", "unwind", "land", "handler")
                and s.sp in (0, 1, 2) and s.guard in (0, self.G) and s.saved in (0, self.G)
                and len(s.stack) <= self.MaxNest and s.npc in ("idle", "second")
                and s.dpc in ("load", "cas", "block"))

    def PreemptNotLost(self, s):
        return not s.owed or s.taskFlag

    def GuardRearmed(self, s):
        return s.pc not in ("run", "handler") or s.guard == self.G

    def NestedSofSane(self, s):
        return ((s.guard != 0 or s.saved == self.G)
                and (s.pc not in ("run", "handler", "unwind", "land") or len(s.stack) == 0))

    def ConstructUnguarded(self, s):
        return s.pc != "construct" or s.guard == 0

    def SignalNotStranded(self, s):
        return not (s.dpc == "block" and s.sem == 0 and s.npc == "idle") or s.pend == 0

    def finished(self, s):
        return (s.pc == "run" and s.guard == self.G and not s.owed and not s.gc
                and s.npc == "idle" and s.dpc == "block" and s.pend == 0 and s.sem == 0)

    WITNESSES = {
        "nested raise during construction": lambda s: s.pc == "construct" and len(s.stack) == 2,
        "preempt requested while the guard is down": lambda s: s.owed and s.taskFlag and s.guard == 0,
        "GC trap armed while the error is built": lambda s: s.gc and s.pc == "construct",
        "second overflow after the first was caught": lambda s: s.pc == "construct" and s.nsof == 2,
        "signal published while the guard is down": lambda s: s.pend > 0 and s.guard == 0,
        "caught with the guard armed again": lambda s: s.pc == "handler" and s.nsof > 0,
    }


class ExceptionUnwindRoot:
    CONSTANTS = dict(Depth=3, MaxEx=3, DrainAtPad=True, ClearOnCatch=True,
                     PollInRuntime=False, CheckMonotone=True)
    State = namedtuple("State", "pc cur slot fin top cursor prevc pad link owed freed nex")
    ACTIONS = ("Throw ImplicitRaise RaiserDone Take Record WalkStep Uncaught Land PostThrow Spill "
               "InnerThrow InnerCatch InnerFinally InnerDone Rethrow Gc Finish").split()
    INVARIANTS = ("TypeOK RootVisible InflightAlive OuterNotOrphaned SlotClean CursorMonotone").split()
    RAW = ("throwing", "held", "raised")
    PCS = RAW + ("run", "walk", "land", "cleanup", "raiser", "inner", "term", "done")

    def __init__(self, **over):
        assert set(over) <= set(self.CONSTANTS), over
        self.__dict__.update({**self.CONSTANTS, **over})

    def init(self):
        n = self.Depth
        links = [tuple(f + 1 for f in range(1, n + 1))]
        links += [tuple(1 if f == b else f + 1 for f in range(1, n + 1)) for b in range(1, n + 1)]
        for pad in product(("none", "cleanup", "catch"), repeat=n):
            for link in links:
                yield self.State("run", 0, 0, (), 1, 0, 0, pad, link, frozenset(), frozenset(), 0)

    def roots(self, s):
        return {s.slot} | set(s.fin)

    def at_safepoint(self, s):
        return s.pc in ("run", "cleanup", "raiser", "term") or (self.PollInRuntime and s.pc in self.RAW)

    @staticmethod
    def last_fin(s):
        return s.fin[-1] if s.fin else 0

    def Throw(self, s):
        if s.pc in ("run", "cleanup") and s.nex < self.MaxEx:
            e = s.nex + 1
            yield s._replace(nex=e, cur=e, owed=frozenset({e}), fin=(), pc="throwing")

    def ImplicitRaise(self, s):
        if s.pc in ("run", "cleanup") and s.nex < self.MaxEx:
            yield s._replace(slot=0, pc="raiser")

    def RaiserDone(self, s):
        if s.pc == "raiser":
            e = s.nex + 1
            yield s._replace(nex=e, cur=e, slot=e, owed=s.owed | {e}, pc="raised")

    def Take(self, s):
        if s.pc == "raised":
            yield s._replace(slot=0, owed=frozenset({s.cur}), fin=(), pc="throwing")

    def Record(self, s):
        if s.pc == "throwing":
            yield s._replace(slot=s.cur, cur=0, cursor=s.top, prevc=0, pc="walk")

    def WalkStep(self, s):
        if s.pc == "walk" and s.cursor <= self.Depth and s.pad[s.cursor - 1] == "none":
            nxt = s.link[s.cursor - 1]
            if self.CheckMonotone and nxt <= s.cursor:
                yield s._replace(pc="term")
            else:
                yield s._replace(cursor=nxt, prevc=s.cursor)

    def Uncaught(self, s):
        if s.pc == "walk" and s.cursor == self.Depth + 1:
            yield s._replace(pc="term")

    def Land(self, s):
        if s.pc == "walk" and s.cursor <= self.Depth and s.pad[s.cursor - 1] != "none":
            yield s._replace(pc="land")

    def PostThrow(self, s):
        if s.pc == "land":
            if s.pad[s.cursor - 1] == "cleanup" and not self.DrainAtPad:
                yield s._replace(pc="cleanup", fin=(0,), top=s.cursor + 1)
            else:
                yield s._replace(pc="held", cur=s.slot, slot=0 if self.ClearOnCatch else s.slot)

    def Spill(self, s):
        if s.pc == "held":
            if s.pad[s.cursor - 1] == "cleanup":
                yield s._replace(top=s.cursor + 1, pc="cleanup", fin=(s.cur,), cur=0)
            else:
                yield s._replace(top=s.cursor + 1, pc="run", fin=(), owed=s.owed - {s.cur}, cur=0)

    def InnerThrow(self, s):
        if s.pc == "cleanup" and s.nex < self.MaxEx:
            e = s.nex + 1
            yield s._replace(nex=e, slot=e, owed=s.owed | {e}, pc="inner")

    def InnerCatch(self, s):
        if s.pc == "inner":
            yield s._replace(owed=s.owed - {s.slot}, slot=0 if self.ClearOnCatch else s.slot, pc="cleanup")

    def InnerFinally(self, s):
        if s.pc == "inner" and len(s.fin) < 2:
            yield s._replace(fin=s.fin + (s.slot,), slot=0 if self.ClearOnCatch else s.slot, pc="cleanup")

    def InnerDone(self, s):
        if s.pc == "cleanup" and len(s.fin) == 2:
            yield s._replace(owed=s.owed - {self.last_fin(s)}, fin=s.fin[:1])

    def Rethrow(self, s):
        if s.pc == "cleanup":
            e = self.last_fin(s) or s.slot
            yield s._replace(cur=e, owed=frozenset({e}), fin=(), pc="throwing")

    def Gc(self, s):
        if self.at_safepoint(s):
            yield s._replace(freed=s.freed | (s.owed - self.roots(s)))

    def Finish(self, s):
        if s.pc == "run":
            yield s._replace(pc="done")

    def TypeOK(self, s):
        return (s.pc in self.PCS and 0 <= s.cur <= self.MaxEx and 0 <= s.slot <= self.MaxEx
                and len(s.fin) <= 2 and 1 <= s.top <= self.Depth + 1
                and 0 <= s.cursor <= self.Depth + 1 and 0 <= s.nex <= self.MaxEx)

    def RootVisible(self, s):
        return not self.at_safepoint(s) or s.owed <= self.roots(s)

    def InflightAlive(self, s):
        return not s.owed & s.freed

    def OuterNotOrphaned(self, s):
        return s.owed <= self.roots(s) | ({s.cur} if s.pc in self.RAW else set())

    def SlotClean(self, s):
        return s.pc not in ("run", "cleanup", "raiser", "done") or s.slot == 0

    def CursorMonotone(self, s):
        return s.pc not in ("walk", "land") or s.cursor > s.prevc

    def finished(self, s):
        return s.pc in ("done", "term")

    WITNESSES = {
        "outer exception kept across an inner one": lambda s: s.pc == "inner" and len(s.fin) == 1,
        "two finally bodies active": lambda s: len(s.fin) == 2,
        "implicit raise inside a finally body": lambda s: s.pc == "raiser" and len(s.fin) > 0,
        "rethrow after cleanup": lambda s: s.pc == "throwing" and s.top > 1 and s.cur == 1,
        "uncaught exception": lambda s: s.pc == "term" and s.cursor == 4,
        "corrupt chain rejected": lambda s: s.pc == "term" and s.cursor < 4,
        "third exception caught": lambda s: s.pc == "run" and s.nex == 3 and not s.owed,
    }


def explore(m, invariants, stop):
    """Breadth-first search.  Returns (states, {invariant: trace}, parent, preds)."""
    parent, preds, bad = {}, {}, {}
    acts = [(n, getattr(m, n)) for n in m.ACTIONS]
    checks = [(n, getattr(m, n)) for n in invariants]
    queue = deque()

    def add(s, how):
        parent[s] = how
        queue.append(s)
        for n, f in checks:
            if n not in bad and not f(s):
                bad[n] = s

    for s in m.init():
        if s not in parent:
            add(s, None)
    while queue and not (stop and bad):
        s = queue.popleft()
        for n, f in acts:
            for t in f(s):
                if t not in parent:
                    add(t, (s, n))
                if not stop:
                    preds.setdefault(t, []).append(s)
        if len(parent) > MAX_STATES:
            raise RuntimeError("state space larger than expected")
    return parent, {n: trace(parent, s) for n, s in bad.items()}, preds


def trace(parent, s):
    out = [(s, "")]
    while parent[s] is not None:
        prev, name = parent[s]
        out[-1] = (s, name)
        s = prev
        out.append((s, "Init"))
    return out[::-1]


def show(tr):
    old = None
    for s, name in tr:
        d = s._asdict()
        diff = d if old is None else {k: v for k, v in d.items() if v != old[k]}
        text = " ".join(f"{k}={sorted(v) if isinstance(v, frozenset) else v}" for k, v in diff.items())
        print(f"         {name:<15} {text}")
        old = d


def holds(name, m, invariants=None):
    t0 = time.time()
    parent, bad, preds = explore(m, invariants or m.INVARIANTS, False)
    if bad:
        inv = min(bad, key=lambda k: len(bad[k]))
        report("FAIL", name, f"{inv} violated after {len(bad[inv]) - 1} steps")
        show(bad[inv])
        return
    todo = [s for s in parent if m.finished(s)]
    ok = set(todo)
    while todo:
        for p in preds.get(todo.pop(), ()):
            if p not in ok:
                ok.add(p)
                todo.append(p)
    stuck = next((s for s in parent if s not in ok), None)
    if stuck is not None:
        report("FAIL", name, "a reachable state can never finish")
        show(trace(parent, stuck))
        return
    missing = [w for w, f in m.WITNESSES.items() if not any(map(f, parent))]
    if missing:
        report("FAIL", name, f"witnesses not reached: {missing}")
        return
    report("PASS", name, f"{len(parent)} states, {len(invariants or m.INVARIANTS)} invariants, "
                         f"can always finish, {len(m.WITNESSES)} witnesses, {time.time() - t0:.1f}s")


def violates(kind, name, m, invariant, text=""):
    _, bad, _ = explore(m, [invariant], True)
    if invariant not in bad:
        report("FAIL", name, f"{invariant} was expected to be violated but holds")
        return
    tr = bad[invariant]
    path = " -> ".join(n for _, n in tr[1:])
    report(kind, name, f"{text}{invariant} violated in {len(tr) - 1} steps: {path}")
    if VERBOSE or kind == "FIND":
        show(tr)


def cfg_value(text):
    return {"TRUE": True, "FALSE": False}.get(text) if text in ("TRUE", "FALSE") else int(text)


def check_consistency(cls):
    name = cls.__name__
    errs = []
    with open(os.path.join(HERE, name + ".tla"), encoding="utf-8") as f:
        raw = f.read()
    with open(os.path.join(HERE, name + ".cfg"), encoding="utf-8") as f:
        cfg = f.read()
    tla = re.sub(r"\\\*[^\n]*", "", re.sub(r"\(\*.*?\*\)", "", raw, flags=re.S))
    if not re.match(r"-{4,} MODULE " + name + r" -{4,}\n", raw) or not raw.rstrip().endswith("===="):
        errs.append("module header or footer")

    def names(kw):
        block = re.search(r"^" + kw + r"\b(.*?)\n\n", tla, re.S | re.M).group(1)
        return re.findall(r"\w+", block)

    variables, constants = names("VARIABLES"), names("CONSTANTS")
    if tuple(variables) != cls.State._fields:
        errs.append("VARIABLES differ from the Python state")
    if constants != list(cls.CONSTANTS):
        errs.append("CONSTANTS differ from the Python constants")
    assigned = {k: cfg_value(v) for k, v in re.findall(r"^\s+(\w+) = (\w+)$", cfg, re.M)}
    if assigned != cls.CONSTANTS:
        errs.append("cfg constants differ from the Python defaults")
    defs = {k: body for k, body in re.findall(r"^(\w+)(?:\(\w+\))? ==(.*?)(?=^\w+(?:\(\w+\))? ==|\Z)", tla, re.S | re.M)}
    if re.findall(r"^INVARIANT (\w+)$", cfg, re.M) != cls.INVARIANTS:
        errs.append("cfg invariants differ from the Python invariants")
    if re.findall(r"\\/ (\w+)", defs.get("Next", "")) != cls.ACTIONS:
        errs.append("Next differs from the Python actions")
    for n in cls.INVARIANTS + cls.ACTIONS:
        if n not in defs:
            errs.append(f"{n} is not defined in the module")
        if not callable(getattr(cls, n, None)):
            errs.append(f"{n} is not defined in Python")
    groups = {k: re.findall(r"\w+", v) for k, v in defs.items() if k.endswith("ars")}
    for n in cls.ACTIONS:
        body = defs.get(n, "")
        used = set(re.findall(r"\b(\w+)'", body))
        for tup, one in re.findall(r"UNCHANGED (?:<<(.*?)>>|(\w+))", body, re.S):
            for v in re.findall(r"\w+", tup or one):
                used |= set(groups.get(v, [v]))
        if used != set(variables):
            errs.append(f"{n} does not frame {sorted(set(variables) ^ used)}")
    if errs:
        report("FAIL", f"{name} tla/cfg/python", "; ".join(errs))
    else:
        report("PASS", f"{name} tla/cfg/python",
               f"{len(variables)} variables, {len(constants)} constants, {len(cls.ACTIONS)} actions "
               f"(each frames every variable), {len(cls.INVARIANTS)} invariants")


class Source:
    def __init__(self, root):
        self.root = root

    def text(self, path):
        with open(os.path.join(self.root, path), encoding="utf-8") as f:
            return f.read()

    def func(self, path, name):
        m = re.search(r"^[^\n/]*\bfunc " + name + r"\(.*?^\}", self.text(path), re.S | re.M)
        if m is None:
            raise LookupError(f"{path}: func {name}")
        return m.group(0)


def ordered(text, *parts):
    pos = 0
    for p in parts:
        pos = text.find(p, pos)
        if pos < 0:
            return False
        pos += len(p)
    return True


EH = "packages/rt_eh/src/"
SCHED = "packages/rt_sched/"
API = "packages/rt_api/src/"


def check_anchors(src):
    with open(os.path.join(HERE, "anchors.json"), encoding="utf-8") as f:
        data = json.load(f)
    missing, count = [], 0
    for a in data["anchors"]:
        try:
            text = src.text(a["file"])
        except OSError:
            missing.append(a["file"])
            continue
        for sym in a["symbols"]:
            count += 1
            if not re.search(r"\b" + re.escape(sym) + r"\b", text):
                missing.append(f"{a['file']}:{sym}")
    models = {a["model"] for a in data["anchors"]}
    if data.get("suite") != "tla/eh_signal" or models != {"SignalStackGuard", "ExceptionUnwindRoot"}:
        missing.append("suite or model names")
    report("FAIL" if missing else "PASS", "anchors", "; ".join(missing) or f"{count} symbols found")


def check_facts(src):
    """The source properties that the fixed constants stand for."""
    save = "if (curGuard != 0u64) { rawWriteU64(tls + "
    prep = src.func(EH + "eh_api.cj", "ehPrepareTransfer")
    facts = {
        "SaveIfNonzero (rtStackGrow)": save in src.func(API + "rt_transition.cj", "rtStackGrow"),
        "SaveIfNonzero (standalone throw)": save in src.func(EH + "eh_api.cj", "ehThrowStackOverflowStandalone"),
        "RearmOnCatch (transfer)": "EH_TLD_PROTECT_ADDR, savedGuard" in prep,
        "RearmOnCatch (begin)": "ehReArmStackGuard(" in src.func(EH + "eh_api.cj", "ehMccPostThrowException"),
        "RearmOnCatch (end)": "ehReArmStackGuard(" in src.func(EH + "exception_state.cj", "ehEndCatch"),
        "SemFirst = FALSE": ordered(src.func(SCHED + "signal_live.cj", "notifyPendingSignal"),
                                    "g_sigPending", "atomicSaturatingIncrementU32", "g_sigSemWord", "atomicSaturatingIncrementU32",
                                    "signalWake"),
        "ClearOnCatch": ordered(src.func(EH + "eh_api.cj", "ehMccPostThrowException"),
                                "let exRef", "ehClearWrapper(wrapper)", "return exRef"),
        "CheckMonotone": "next <= fa" in prep,
        "EX_REF is a root": "Z_EH_SLOT_OFF_EX_REF" in src.func("packages/rt_zgc_cycle/src/z_mcc_runtime.cj",
                                                              "zVisitEhTableRoots"),
    }
    wrong = [k for k, v in facts.items() if not v]
    report("FAIL" if wrong else "PASS", "source facts behind the fixed constants",
           "no longer true: " + "; ".join(wrong) if wrong else f"{len(facts)} hold")


def find_f1(src):
    entry = src.func(SCHED + "sched_live.cj", "schedTrampThreadEntry")
    api = os.path.join(src.root, API)
    called = any("schedLivePreemptResched" in src.text(API + f) for f in os.listdir(api) if f.endswith(".cj"))
    moved = any("PREEMPT" in t for t in (src.func(SCHED + "standalone.cj", "dispatchSlot"),
                                         src.text(API + "rt_mn.cj")))
    return "THR_OFF_PREEMPT_FLAG, tls +" in entry and not called and not moved


def find_f2(src):
    return ("ehReArmStackGuard(tls)" in src.func(API + "rt_carrier.cj", "rtSafepoint")
            and "INIT_RETURN" not in src.func(EH + "eh_api.cj", "ehReArmStackGuard")
            and "asmCallFn3WithTls(raiser" in src.func(EH + "eh_api.cj", "ehImplicitObject"))


def f2_repaired(src):
    """The re-arm returns before its write while an implicit exception is being
    constructed, and the raiser runs inside the INIT_RETURN window."""
    return (ordered(src.func(EH + "eh_api.cj", "ehReArmStackGuard"),
                    "EH_SLOT_OFF_INIT_RETURN", "return", "rawWriteU64(tls + EH_TLD_PROTECT_ADDR, savedGuard)")
            and ordered(src.func(EH + "eh_api.cj", "ehImplicitObject"),
                        "EH_SLOT_OFF_INIT_RETURN, boundary", "asmCallFn3WithTls(raiser",
                        "EH_SLOT_OFF_INIT_RETURN, prevInit"))


def find_f3(src):
    return "<=" not in "".join(src.func(EH + f, n) for f, n in (
        ("exception_throw.cj", "ehWalk"), ("exception_throw.cj", "ehStepToCaller"),
        ("frame_unwind.cj", "ehUnwindMachineFrame"), ("frame_unwind.cj", "ehContextUnwind")))


def find(src, name, probe, m, invariant, text):
    if src is not None and not probe(src):
        report("SKIP", name, "the source no longer matches this finding; review it")
        return
    violates("FIND", name, m, invariant, text)


def main():
    global VERBOSE
    ap = argparse.ArgumentParser(description="EH and signal protocol model checks")
    ap.add_argument("--rt", default="/root/cj_build/wt_009_rt", help="cjcj-runtime checkout")
    ap.add_argument("-v", action="store_true", help="print the traces of the negative controls")
    args = ap.parse_args()
    VERBOSE = args.v
    S, E = SignalStackGuard, ExceptionUnwindRoot

    check_consistency(S)
    check_consistency(E)
    src = Source(args.rt) if os.path.isdir(os.path.join(args.rt, "packages")) else None
    if src is None:
        report("SKIP", "source checks", f"no runtime checkout at {args.rt}")
    else:
        check_anchors(src)
        try:
            check_facts(src)
        except (LookupError, OSError) as e:
            report("FAIL", "source facts behind the fixed constants", str(e))

    holds("SignalStackGuard fixed protocol", S())
    holds("ExceptionUnwindRoot fixed protocol", E())

    for name, m, inv in (
        ("control: preempt request shares the guard word", S(SharedWord=True), "PreemptNotLost"),
        ("control: catch does not re-arm", S(RearmOnCatch=False), "GuardRearmed"),
        ("control: nested raise saves a zero guard", S(SaveIfNonzero=False), "NestedSofSane"),
        ("control: poll re-arms during construction", S(RearmInConstruct=True), "ConstructUnguarded"),
        ("control: semaphore before pending count", S(SemFirst=True), "SignalNotStranded"),
        ("control: runtime polls with a raw reference", E(PollInRuntime=True), "RootVisible"),
        ("control: raw reference across a collection", E(PollInRuntime=True), "InflightAlive"),
        ("control: finally leaves the outer in EX_REF", E(DrainAtPad=False), "OuterNotOrphaned"),
        ("control: catch does not clear EX_REF", E(ClearOnCatch=False), "SlotClean"),
        ("control: walk accepts any caller frame", E(CheckMonotone=False), "CursorMonotone"),
    ):
        violates("PASS", name, m, inv)

    try:
        find(src, "F1 preempt request goes to the worker TLD (standalone M:N)", find_f1,
             S(PublishToTask=False), "PreemptNotLost",
             "rt_sched/sched_live.cj schedTrampThreadEntry + rt_sched/standalone.cj dispatchSlot; ")
        if src is not None and f2_repaired(src):
            clean = "ConstructUnguarded" not in explore(S(), ["ConstructUnguarded"], True)[1]
            report("PASS" if clean else "FAIL", "F2 repaired: no re-arm inside the StackOverflowError raiser",
                   "ehReArmStackGuard returns while INIT_RETURN is set")
        else:
            find(src, "F2 poll re-arms the guard inside the StackOverflowError raiser", find_f2,
                 S(RearmInConstruct=True), "ConstructUnguarded",
                 "rt_eh/src/eh_api.cj ehReArmStackGuard via rt_api/src/rt_carrier.cj rtSafepoint; ")
        find(src, "F3 ehWalk follows a corrupt frame chain (hardening)", find_f3,
             E(CheckMonotone=False), "CursorMonotone",
             "rt_eh/src/exception_throw.cj ehWalk; ")
    except (LookupError, OSError) as e:
        report("FAIL", "finding probes", str(e))
    holds("F2 impact: all other invariants with the early re-arm", S(RearmInConstruct=True),
          [i for i in S.INVARIANTS if i != "ConstructUnguarded"])

    print(", ".join(f"{k} {v}" for k, v in results.items()))
    return 1 if results["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
