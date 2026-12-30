#!/usr/bin/env python3
"""Exhaustive BFS over IncrementalCacheSoundness.tla and
ParallelDriverPipeline.tla (pure Python 3, no dependencies).

Every TLA+ action has a function of the same name here.  Constants are read
from the .cfg files; check_specs() enforces that names agree and that each TLA+
action assigns every variable.  Expected failures (negative controls) flip one
constant each.  [FIND] lines describe defects of the real source and do not
change the exit status.

usage: bfs_compiler_pipeline.py [--cjcj DIR]
"""
import argparse
import json
import os
import re
import sys
import time
from collections import deque, namedtuple

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CJCJ = "/tmp/wt_cjcj_integrated"
FAILURES = []


def check(ok, text):
    print("%s %s" % ("[ OK ]" if ok else "[FAIL]", text))
    if not ok:
        FAILURES.append(text)
    return ok


def put(t, i, v):
    return t[:i] + (v,) + t[i + 1:]


# --------------------------------------------------------------------------
# IncrementalCacheSoundness.  Declarations are 0..2 here, 1..3 in TLA+.
Inc = namedtuple("Inc", "phase args sig body cache bcc obj kind polluted todo "
                        "tocopy dirty redundant edits runs")
Digest = namedtuple("Digest", "valid args sig body")


class IncrementalCacheSoundness:
    State = Inc
    DECLS = frozenset(range(3))
    NA = 2
    API_USES = {(0, 1)}
    BODY_USES = {(1, 2)}
    OPT_USES = {(0, 2)}
    DEPS = (frozenset(), frozenset({0}), frozenset({0, 1}))
    SIG_IN = ({0}, {0, 1}, {0, 1, 2})
    BODY_IN = ({0}, {1}, {0, 2})
    NO_ARTIFACT = (2, (2, 2, 2), (2, 2, 2))
    ACTIONS = ("EditSig EditBody EditArgs Analyze CompileDecl FrontendEnd "
               "CopyObj BackendEnd Fail").split()

    @classmethod
    def init(cls, c):
        z = (0, 0, 0)
        none = (cls.NO_ARTIFACT,) * 3
        e = frozenset()
        yield Inc("idle", 0, z, z, Digest(False, 0, z, z), none, none,
                  "INVALID", e, e, e, True, 0, 0, 0)

    @classmethod
    def want(cls, s, d):
        return (s.args,
                tuple(s.sig[e] if e in cls.SIG_IN[d] else 2 for e in range(3)),
                tuple(s.body[e] if e in cls.BODY_IN[d] else 2 for e in range(3)))

    @staticmethod
    def users(rel, group):
        return {v for (u, v) in rel if u in group}

    @classmethod
    def pollution(cls, c, s):
        sigs = {d for d in cls.DECLS if s.cache.sig[d] != s.sig[d]}
        bodies = {d for d in cls.DECLS if s.cache.body[d] != s.body[d]}
        api = set(sigs)
        if c["ApiPropagation"]:
            one = cls.users(cls.API_USES, sigs)
            api |= one | cls.users(cls.API_USES, one)
        out = api | bodies | cls.users(cls.BODY_USES, api)
        if c["OptPropagation"]:
            out |= cls.users(cls.OPT_USES, bodies)
        return frozenset(out)

    @classmethod
    def decision(cls, c, s):
        if not s.cache.valid or (c["ArgsCheck"] and s.cache.args != s.args):
            return "ROLLBACK", cls.DECLS
        dirty = cls.pollution(c, s)
        if dirty:
            return "INCR", dirty
        if all(o[0] != cls.NA for o in s.obj):
            return "NO_CHANGE", frozenset()
        return "ROLLBACK", cls.DECLS

    @staticmethod
    def can_edit(c, s):
        return s.phase in ("idle", "linked") and s.edits < c["MaxEdits"]

    @classmethod
    def EditSig(cls, c, s):
        if cls.can_edit(c, s):
            for d in cls.DECLS:
                yield "decl%d" % (d + 1), s._replace(
                    sig=put(s.sig, d, 1 - s.sig[d]), phase="idle", dirty=True,
                    edits=s.edits + 1)

    @classmethod
    def EditBody(cls, c, s):
        if cls.can_edit(c, s):
            for d in cls.DECLS:
                yield "decl%d" % (d + 1), s._replace(
                    body=put(s.body, d, 1 - s.body[d]), phase="idle",
                    dirty=True, edits=s.edits + 1)

    @classmethod
    def EditArgs(cls, c, s):
        if cls.can_edit(c, s):
            yield "", s._replace(args=1 - s.args, phase="idle", dirty=True,
                                 edits=s.edits + 1)

    @classmethod
    def Analyze(cls, c, s):
        if s.phase in ("idle", "linked") and s.runs < c["MaxRuns"]:
            kind, group = cls.decision(c, s)
            same = kind == "NO_CHANGE"
            yield kind, s._replace(
                kind=kind, polluted=group, todo=group,
                redundant=s.redundant + (0 if s.dirty else len(group)),
                phase="linked" if same else "compiling",
                dirty=False if same else s.dirty, runs=s.runs + 1)

    @classmethod
    def CompileDecl(cls, c, s):
        if s.phase == "compiling":
            for d in s.todo:
                if not c["OrderGuard"] or not (cls.DEPS[d] & s.todo):
                    yield "decl%d" % (d + 1), s._replace(todo=s.todo - {d})

    @classmethod
    def FrontendEnd(cls, c, s):
        if s.phase == "compiling" and not s.todo:
            if c["CommitMode"] == "early":
                cache = Digest(True, s.args, s.sig, s.body)
            elif c["CommitMode"] == "late":
                cache = s.cache
            else:
                cache = s.cache._replace(valid=False)
            bcc = tuple(cls.want(s, d) if d in s.polluted else s.bcc[d]
                        for d in range(3))
            yield "", s._replace(bcc=bcc, cache=cache, phase="backend",
                                 tocopy=cls.DECLS)

    @classmethod
    def CopyObj(cls, c, s):
        if s.phase == "backend":
            for d in s.tocopy:
                yield "decl%d" % (d + 1), s._replace(
                    obj=put(s.obj, d, s.bcc[d]), tocopy=s.tocopy - {d})

    @classmethod
    def BackendEnd(cls, c, s):
        if s.phase == "backend" and not s.tocopy:
            cache = s.cache
            if c["CommitMode"] in ("invalidate", "late"):
                cache = Digest(True, s.args, s.sig, s.body)
            yield "", s._replace(cache=cache, phase="linked", dirty=False)

    @classmethod
    def Fail(cls, c, s):
        if s.phase in ("compiling", "backend"):
            yield "in " + s.phase, s._replace(
                phase="idle", dirty=True, todo=frozenset(), tocopy=frozenset())

    @classmethod
    def TypeOK(cls, c, s, succ):
        return (s.phase in ("idle", "compiling", "backend", "linked")
                and s.todo <= s.polluted <= cls.DECLS and s.tocopy <= cls.DECLS
                and s.redundant >= 0 and 0 <= s.edits <= c["MaxEdits"]
                and 0 <= s.runs <= c["MaxRuns"]
                and s.kind in ("INVALID", "ROLLBACK", "INCR", "NO_CHANGE"))

    @classmethod
    def NoStaleArtifactReuse(cls, c, s, succ):
        if s.phase in ("compiling", "backend") and s.kind == "INCR":
            if any(s.bcc[d] != cls.want(s, d) for d in cls.DECLS - s.polluted):
                return False
        return s.phase != "linked" or all(
            s.obj[d] == cls.want(s, d) for d in cls.DECLS)

    @classmethod
    def DependencyOrderPreserved(cls, c, s, succ):
        return s.phase != "compiling" or not any(
            cls.DEPS[d] & s.todo for d in s.polluted - s.todo)

    @classmethod
    def IdempotentRebuild(cls, c, s, succ):
        return s.redundant == 0

    INVARIANTS = ("TypeOK NoStaleArtifactReuse DependencyOrderPreserved "
                  "IdempotentRebuild").split()
    WITNESSES = {
        "full build linked": lambda s: s.phase == "linked" and s.kind == "ROLLBACK",
        "INCR build linked": lambda s: s.phase == "linked" and s.kind == "INCR",
        "NO_CHANGE reuse linked": lambda s: s.phase == "linked" and s.kind == "NO_CHANGE",
        "decl 3 invalidated only transitively": lambda s: (
            s.phase == "compiling" and s.kind == "INCR" and 2 in s.polluted
            and s.cache.sig[0] != s.sig[0] and s.cache.sig[1:] == s.sig[1:]
            and s.cache.body == s.body),
        "partial INCR keeps a cached decl": lambda s: (
            s.kind == "INCR" and 0 < len(s.polluted) < 3),
        "backend failed after a partial cache copy": lambda s: (
            s.phase == "idle" and len({o[1:] for o in s.obj}) == 3
            and any(s.obj[d] != s.bcc[d] for d in range(3))),
        "args change forces ROLLBACK": lambda s: (
            s.phase == "compiling" and s.kind == "ROLLBACK" and s.args == 1),
        "clean rebuild analysed": lambda s: s.runs >= 2 and s.edits == 0
            and s.kind == "NO_CHANGE",
    }


# --------------------------------------------------------------------------
TOOLS = ("opt1", "opt2", "llc1", "llc2", "copy", "link")
IDX = {t: i for i, t in enumerate(TOOLS)}
Drv = namedtuple("Drv", "fe pc lowering lowered cjo ordered torn runner "
                        "hookAfter drv batch ts free res")


class ParallelDriverPipeline:
    State = Drv
    EARLY_SAVE = ("load", "parse", "sema", "savecjo", "chirpre", "chirpost",
                  "codegen")
    LATE_SAVE = ("load", "parse", "sema", "chirpre", "chirpost", "savecjo",
                 "codegen")
    HOOK_STAGES = ("parse", "sema", "chirpre", "chirpost")
    BATCHES = (("opt1", "opt2"), ("copy",), ("link",))
    SUCC = {"opt1": ("llc1",), "opt2": ("llc2",)}
    INPUTS = {"llc1": ("opt1",), "llc2": ("opt2",), "copy": ("llc1", "llc2"),
              "link": ("llc1", "llc2")}
    LIVE = ("run", "exitok", "exitfail")
    ACTIONS = ("LoadPlugins HookStage SaveCjo CodeGen StageFail ClosePlugins "
               "StartDriver Admit SpawnFail ToolExit ObserveOk ObserveFail "
               "NextBatch JoinDone").split()

    @classmethod
    def init(cls, c):
        for low in (False, True):
            yield Drv("run", 1, low, False, "none", False, False, False, False,
                      "fe", 0, ("new",) * 6, c["Slots"], "none")

    @classmethod
    def stage(cls, c, s):
        pipe = (cls.LATE_SAVE if s.lowering and c["SaveCjoAfterLowering"]
                else cls.EARLY_SAVE)
        return pipe[s.pc - 1] if s.fe == "run" and s.pc <= len(pipe) else None

    @classmethod
    def LoadPlugins(cls, c, s):
        if cls.stage(c, s) == "load":
            yield "", s._replace(ordered=True, pc=s.pc + 1)

    @classmethod
    def HookStage(cls, c, s):
        st = cls.stage(c, s)
        if st in cls.HOOK_STAGES:
            yield st, s._replace(
                runner=s.runner or s.ordered,
                hookAfter=s.hookAfter or (s.ordered and s.torn),
                lowered=s.lowered or st == "chirpost", pc=s.pc + 1)

    @classmethod
    def SaveCjo(cls, c, s):
        if cls.stage(c, s) == "savecjo":
            bad = s.lowering and not s.lowered
            yield "", s._replace(cjo="premature" if bad else "final",
                                 pc=s.pc + 1)

    @classmethod
    def CodeGen(cls, c, s):
        if cls.stage(c, s) == "codegen":
            yield "", s._replace(fe="ok", pc=s.pc + 1)

    @classmethod
    def StageFail(cls, c, s):
        if s.fe == "run":
            yield "", s._replace(fe="fail", runner=False)

    @classmethod
    def ClosePlugins(cls, c, s):
        if not s.torn and (not c["CloseInFinally"] or s.fe != "run"):
            yield "", s._replace(
                torn=True,
                ordered=False if c["CloseClearsOrdered"] else s.ordered,
                runner=False if c["CloseStopsRunner"] else s.runner)

    @classmethod
    def pend(cls, ts, batch):
        for t in cls.BATCHES[batch - 1]:
            ts = put(ts, IDX[t], "pending")
        return ts

    @classmethod
    def StartDriver(cls, c, s):
        if s.drv == "fe" and s.torn and s.fe != "run":
            if s.fe == "ok":
                yield "", s._replace(drv="loop", batch=1, ts=cls.pend(s.ts, 1))
            else:
                yield "", s._replace(drv="ret", res="fail")

    @classmethod
    def each(cls, s, state):
        return [t for t in TOOLS if s.ts[IDX[t]] == state]

    @classmethod
    def Admit(cls, c, s):
        if s.drv == "loop" and s.free > 0:
            for t in cls.each(s, "pending"):
                ts = put(s.ts, IDX[t], "run")
                if not c["ChainOnSuccess"]:
                    for u in cls.SUCC.get(t, ()):
                        ts = put(ts, IDX[u], "pending")
                yield t, s._replace(ts=ts, free=s.free - 1)

    @classmethod
    def SpawnFail(cls, c, s):
        if s.drv == "loop" and s.free > 0:
            for t in cls.each(s, "pending"):
                yield t, s._replace(ts=put(s.ts, IDX[t], "nospawn"),
                                    drv="drain", res="fail")

    @classmethod
    def ToolExit(cls, c, s):
        for t in cls.each(s, "run"):
            for r in ("exitok", "exitfail"):
                yield "%s %s" % (t, r), s._replace(ts=put(s.ts, IDX[t], r))

    @classmethod
    def ObserveOk(cls, c, s):
        if s.drv in ("loop", "drain"):
            for t in cls.each(s, "exitok"):
                ts = put(s.ts, IDX[t], "ok")
                if s.drv == "loop":
                    for u in cls.SUCC.get(t, ()):
                        if ts[IDX[u]] == "new":
                            ts = put(ts, IDX[u], "pending")
                yield t, s._replace(ts=ts, free=s.free + 1)

    @classmethod
    def ObserveFail(cls, c, s):
        if s.drv in ("loop", "drain"):
            stop = c["StopOnFailure"]
            for t in cls.each(s, "exitfail"):
                yield t, s._replace(
                    ts=put(s.ts, IDX[t], "fail"), free=s.free + 1,
                    drv="drain" if stop else s.drv,
                    res="fail" if stop else s.res)

    @classmethod
    def NextBatch(cls, c, s):
        if s.drv == "loop" and not any(
                x in cls.LIVE or x == "pending" for x in s.ts):
            if s.batch < len(cls.BATCHES):
                yield "", s._replace(batch=s.batch + 1,
                                     ts=cls.pend(s.ts, s.batch + 1))
            else:
                yield "", s._replace(drv="ret", res="ok")

    @classmethod
    def JoinDone(cls, c, s):
        if s.drv != "drain":
            return
        if c["JoinOnFailure"] and any(x in cls.LIVE for x in s.ts):
            return
        if c["DrainIgnoresPending"] or "pending" not in s.ts:
            yield "", s._replace(drv="ret")

    @classmethod
    def TypeOK(cls, c, s, succ):
        states = ("new", "pending", "nospawn", "ok", "fail") + cls.LIVE
        return (1 <= s.pc <= 8 and 0 <= s.batch <= 3 and 0 <= s.free <= c["Slots"]
                and all(x in states for x in s.ts)
                and s.drv in ("fe", "loop", "drain", "ret")
                and s.res in ("none", "ok", "fail"))

    @classmethod
    def NoUseBeforeCompile(cls, c, s, succ):
        for t in TOOLS:
            if s.ts[IDX[t]] in cls.LIVE + ("ok", "fail"):
                if s.fe != "ok" or any(s.ts[IDX[i]] not in ("exitok", "ok")
                                       for i in cls.INPUTS.get(t, ())):
                    return False
        return s.cjo != "premature"

    @classmethod
    def PluginLifecycleSafe(cls, c, s, succ):
        return not s.hookAfter and not (s.torn and s.runner)

    @classmethod
    def ErrorPropagated(cls, c, s, succ):
        if s.res == "ok" and s.ts[IDX["link"]] != "ok":
            return False
        if s.drv != "ret":
            return bool(succ)
        if any(x in cls.LIVE for x in s.ts) or s.free != c["Slots"]:
            return False
        failed = s.fe == "fail" or "fail" in s.ts or "nospawn" in s.ts
        return not failed or s.res == "fail"

    INVARIANTS = ("TypeOK NoUseBeforeCompile PluginLifecycleSafe "
                  "ErrorPropagated").split()
    WITNESSES = {
        "successful link": lambda s: s.drv == "ret" and s.res == "ok",
        "frontend failure returned": lambda s: s.drv == "ret" and s.fe == "fail",
        "hooks ran, runner closed": lambda s: s.torn and s.lowered and not s.runner,
        "late CJO save with lowering": lambda s: s.lowering and s.cjo == "final",
        "both slots busy": lambda s: s.ts.count("run") == 2,
        "llc1 runs while opt2 still runs": lambda s: (
            s.ts[IDX["llc1"]] == "run" and s.ts[IDX["opt2"]] == "run"),
        "peer still running during drain": lambda s: s.drv == "drain" and "run" in s.ts,
        "peer failure returned with pending tools dropped": lambda s: (
            s.drv == "ret" and "fail" in s.ts and "pending" in s.ts),
        "spawn failure returned": lambda s: s.drv == "ret" and "nospawn" in s.ts,
    }


# --------------------------------------------------------------------------
class Result:
    def __init__(self):
        self.states = self.transitions = self.depth = 0
        self.violated = None
        self.trace = []
        self.actions = set()
        self.witnesses = set()


def explore(model, const, only=None):
    """BFS; stops at the first (hence shortest) violation."""
    res = Result()
    invariants = [n for n in model.INVARIANTS if only is None or n in only]
    parent = {}
    queue = deque()
    for s in model.init(const):
        if s not in parent:
            parent[s] = (None, "Init", 0)
            queue.append(s)
    while queue:
        s = queue.popleft()
        depth = parent[s][2]
        res.depth = max(res.depth, depth)
        succ = []
        for name in model.ACTIONS:
            for label, t in getattr(model, name)(const, s):
                succ.append((("%s %s" % (name, label)).strip(), t))
                res.actions.add(name)
        res.transitions += len(succ)
        for name in invariants:
            if not getattr(model, name)(const, s, succ):
                res.violated = name
                while s is not None:
                    prev, label, _ = parent[s]
                    res.trace.append((label, s))
                    s = prev
                res.trace.reverse()
                res.states = len(parent)
                return res
        for name, pred in model.WITNESSES.items():
            if name not in res.witnesses and pred(s):
                res.witnesses.add(name)
        for label, t in succ:
            if t not in parent:
                parent[t] = (s, label, depth + 1)
                queue.append(t)
    res.states = len(parent)
    return res


# --------------------------------------------------------------------------
def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def parse_cfg(name):
    const, invariants, section = {}, [], None
    for line in read(os.path.join(HERE, name + ".cfg")).splitlines():
        words = line.split()
        if not words:
            continue
        if words[0] == "CONSTANTS":
            section = "const"
        elif words[0] == "INVARIANT":
            section = None
            invariants.append(words[1])
        elif section == "const" and "=" in line:
            key, value = [x.strip() for x in line.split("=", 1)]
            if value in ("TRUE", "FALSE"):
                const[key] = value == "TRUE"
            elif value.startswith('"'):
                const[key] = value.strip('"')
            else:
                const[key] = int(value)
        else:
            section = None
    return const, invariants


def names(text):
    return [x.strip() for x in text.replace("\n", " ").split(",") if x.strip()]


def check_specs(model, const, invariants):
    name = model.__name__
    text = read(os.path.join(HERE, name + ".tla"))
    check(re.search(r"^-+ MODULE %s -+$" % name, text, re.M) is not None
          and text.rstrip().endswith("===="), "%s: module header and footer" % name)
    code = re.sub(r"\(\*.*?\*\)", "", text, flags=re.S)
    code = re.sub(r"\\\*.*", "", code)
    declared = names(re.search(r"CONSTANTS(.*?)VARIABLES", code, re.S).group(1))
    check(sorted(declared) == sorted(const), "%s: CONSTANTS match the .cfg" % name)
    variables = names(re.search(r"VARIABLES(.*?)\n\n", code, re.S).group(1))
    check(tuple(variables) == model.State._fields,
          "%s: VARIABLES match the Python state" % name)
    defs = {}
    for m in re.finditer(r"^(\w+)(?:\([^)\n]*\))?\s*==(.*?)(?=^\w+(?:\([^)\n]*\))?\s*==|^-{4,}|^={4,})",
                         code, re.S | re.M):
        defs[m.group(1)] = m.group(2)
    actions = re.findall(r"\w+", defs["Next"])
    check(actions == model.ACTIONS, "%s: Next matches the Python actions" % name)
    check(invariants == model.INVARIANTS and all(i in defs for i in invariants),
          "%s: .cfg invariants defined in TLA+ and Python" % name)
    groups = {k: names(re.search(r"<<(.*?)>>", v, re.S).group(1))
              for k, v in defs.items() if k in ("vars", "feVars", "drvVars")}
    check(groups["vars"] == variables, "%s: vars tuple is complete" % name)
    bad = []
    for action in actions:
        body = defs[action]
        assigned = set(re.findall(r"\b(\w+)'", body))
        for tup, single in re.findall(r"UNCHANGED\s+(?:<<(.*?)>>|(\w+))", body, re.S):
            for v in names(tup) if tup else [single]:
                assigned |= set(groups.get(v, [v]))
        if assigned != set(variables):
            bad.append("%s:%s" % (action, sorted(assigned ^ set(variables))))
    check(not bad, "%s: every action assigns every variable %s" % (name, bad or ""))
    check(all(code.count(a) == code.count(b)
              for a, b in (("(", ")"), ("[", "]"), ("{", "}"), ("<<", ">>"))),
          "%s: brackets balanced" % name)


PACKAGES = ("incremental_compilation", "driver", "frontend", "plugin")


def check_anchors(cjcj):
    data = json.loads(read(os.path.join(HERE, "anchors.json")))
    check(data["suite"] == "tla/compiler_pipeline", "anchors.json suite name")
    models = {"IncrementalCacheSoundness", "ParallelDriverPipeline"}
    seen, missing, count = set(), [], 0
    for a in data["anchors"]:
        if a["repo"] != "cjcj" or a["model"] not in models:
            missing.append(str(a))
            continue
        path = os.path.join(cjcj, a["file"])
        if not os.path.isfile(path):
            missing.append(a["file"])
            continue
        seen.add(a["file"].split("/")[1])
        text = read(path)
        for sym in a["symbols"]:
            count += 1
            if not re.search(r"(?<!\w)%s(?!\w)" % re.escape(sym), text):
                missing.append("%s: %s" % (a["file"], sym))
    check(not missing, "anchors: %d symbols resolve in %s %s"
          % (count, cjcj, missing or ""))
    check(set(PACKAGES) <= seen, "anchors: all four packages covered")


# --------------------------------------------------------------------------
def function(text, header):
    """Source text from `header` to the next line closing at its indentation."""
    m = re.search(r"^( *)[^\n]*%s.*?^\1\}" % re.escape(header), text, re.S | re.M)
    return m.group(0) if m else ""


def head_commit_order(cjcj):
    """True if the source still has the early digest commit, None if unknown."""
    try:
        tool = read(os.path.join(cjcj, "packages/frontend_tool/src/FrontendTool.cj"))
        incr = read(os.path.join(
            cjcj, "packages/frontend_tool/src/IncrementalCompilerInstance.cj"))
        drv = read(os.path.join(cjcj, "packages/driver/src/Driver.cj"))
    except OSError:
        return None
    by_driver = function(tool, "func ExecuteFrontendByDriver(")
    guard = function(incr, "func CheckCachedObjFile(")
    run = function(drv, "func ExecuteCompilation(")
    if not (by_driver and guard and run):
        return None
    front, back = run.find("ExecuteFrontendPhase("), run.find("InvokeCompileToolchain(")
    return ("UpdateAndWriteCachedInfoToDisk(" in by_driver
            and "FileExist(objFile)" in guard and 0 <= front < back)


def show(trace):
    for i, (label, _) in enumerate(trace):
        print("         %2d. %s" % (i, label))


def find_probe(const, cjcj):
    c = dict(const, CommitMode="early")
    res = explore(IncrementalCacheSoundness, c)
    present = head_commit_order(cjcj)
    where = {True: "present in the source", False: "NOT present in the source",
             None: "source not recognised"}[present]
    if res.violated is None:
        print("[NOTE] early digest commit no longer violates any invariant")
        return
    print("[FIND] %s violated by the digest commit order (%s)" % (res.violated, where))
    print("       packages/frontend_tool/src/FrontendTool.cj ExecuteFrontendByDriver")
    print("         -> packages/frontend/src/CompilerInstance.cj"
          " UpdateAndWriteCachedInfoToDisk")
    print("       writes the new digests to .cachedast before"
          " packages/driver/src/Job.cj Job.Execute")
    print("       has run opt/llc and the CacheCopy batch.  If that fails, the next"
          " unchanged build is")
    print("       NO_CHANGE and CheckCachedObjFile accepts the old .o because the"
          " file exists.")
    print("       Derived from the source and this model; not reproduced with a"
          " built cjc.")
    print("       shortest trace, %d steps:" % (len(res.trace) - 1))
    show(res.trace)


CONTROLS = {
    IncrementalCacheSoundness: [
        ("CommitMode", "early", "NoStaleArtifactReuse"),
        ("CommitMode", "late", "NoStaleArtifactReuse"),
        ("CommitMode", "never", "IdempotentRebuild"),
        ("ApiPropagation", False, "NoStaleArtifactReuse"),
        ("OptPropagation", False, "NoStaleArtifactReuse"),
        ("ArgsCheck", False, "NoStaleArtifactReuse"),
        ("OrderGuard", False, "DependencyOrderPreserved"),
    ],
    ParallelDriverPipeline: [
        ("CloseInFinally+CloseClearsOrdered", False, "PluginLifecycleSafe"),
        ("CloseStopsRunner", False, "PluginLifecycleSafe"),
        ("SaveCjoAfterLowering", False, "NoUseBeforeCompile"),
        ("ChainOnSuccess", False, "NoUseBeforeCompile"),
        ("StopOnFailure", False, "NoUseBeforeCompile"),
        ("JoinOnFailure", False, "ErrorPropagated"),
        ("DrainIgnoresPending", False, "ErrorPropagated"),
    ],
}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cjcj", default=DEFAULT_CJCJ, metavar="DIR")
    cjcj = ap.parse_args().cjcj
    start = time.time()
    configs = {}
    for model in CONTROLS:
        const, invariants = parse_cfg(model.__name__)
        configs[model] = const
        check_specs(model, const, invariants)
    check_anchors(cjcj)
    for model, controls in CONTROLS.items():
        name = model.__name__
        res = explore(model, configs[model])
        check(res.violated is None, "%s: all invariants hold, %d states, %d "
              "transitions, depth %d" % (name, res.states, res.transitions, res.depth))
        if res.violated:
            print("       violated: %s" % res.violated)
            show(res.trace)
        check(res.actions == set(model.ACTIONS), "%s: every action taken %s" % (
            name, sorted(set(model.ACTIONS) - res.actions) or ""))
        lost = sorted(set(model.WITNESSES) - res.witnesses)
        check(not lost, "%s: %d/%d witnesses reached %s" % (
            name, len(res.witnesses), len(model.WITNESSES), lost or ""))
        for keys, value, expected in controls:
            c = dict(configs[model])
            for key in keys.split("+"):
                c[key] = value
            bad = explore(model, c)
            check(bad.violated == expected, "%s: control %s=%s violates %s "
                  "(got %s, %d steps)" % (name, keys, value, expected, bad.violated,
                                          max(0, len(bad.trace) - 1)))
    find_probe(configs[IncrementalCacheSoundness], cjcj)
    print("%s in %.1fs" % ("FAILED: %d" % len(FAILURES) if FAILURES else "PASS",
                           time.time() - start))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
