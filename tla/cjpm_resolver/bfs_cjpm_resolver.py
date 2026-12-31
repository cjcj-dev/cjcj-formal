#!/usr/bin/env python3
"""Exhaustive, dependency-free cross-check of the bounded CjpmBuildGraph model."""

import argparse
import itertools
import json
import re
import sys
from collections import Counter, deque
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
MODEL = "CjpmBuildGraph"
WORKERS = 2
EMPTY = frozenset()
OLD = (False, False, EMPTY)
INVARIANTS = ("TypeOK", "TopologicalOrder", "LockConsistent", "NoBuildBeforeDepsReady",
              "CycleAlwaysRejected", "IncrementalCacheConsistent")
ACTIONS = ("Resolve", "Peel", "EndSort", "CheckCache", "Dispatch", "Publish",
           "Complete", "Success")
TERMINAL = {"OK", "Failed", "Missing", "Cycle", "LockError"}
PHASES = ("Resolve", "Sort", "Scan", "Run")
BAD_LOCKS = {"BadVersion", "BadSource", "BadChecksum"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


class Case(NamedTuple):
    kind: str
    deps: tuple
    edit: frozenset = EMPTY


class State(NamedTuple):
    scenario: Case
    phase: str = "Resolve"
    banned: frozenset = EMPTY
    version: int = 0
    usesX: bool = False
    order: tuple = ()
    wave: frozenset = EMPTY
    todo: tuple = ()
    dirty: frozenset = EMPTY
    waiting: frozenset = EMPTY
    running: frozenset = EMPTY
    published: frozenset = EMPTY
    done: frozenset = EMPTY
    hits: frozenset = EMPTY
    changed: frozenset = EMPTY
    cache: tuple = ()


def subsets(n):
    return [frozenset(i + 1 for i in range(n) if bits & (1 << i))
            for bits in range(1 << n)]


PAIR = (EMPTY, frozenset({1}))
CHAIN = PAIR + (frozenset({2}),)
DIAMOND = PAIR + (frozenset({1}), frozenset({2, 3}))
LEAF = frozenset({1})


def cases():
    edits = subsets(3)
    for graph in itertools.product(edits, repeat=3):
        yield Case("Cold", graph)
        if all(i not in ds for i, ds in enumerate(graph, 1)):
            for edit in edits:
                yield Case("Edit", graph, edit)
    for edit in subsets(4):
        yield Case("Edit", DIAMOND, edit)
    for graph in (DIAMOND, (), PAIR, (LEAF,)):
        yield Case("Cold", graph)
    yield Case("Missing", (frozenset({2}),))
    yield Case("Alias", (EMPTY, frozenset({3})), LEAF)
    yield Case("BinaryCycle", (frozenset({2}), LEAF, EMPTY))
    yield Case("Binary", PAIR, LEAF)
    for kind in ("Options", "Archive", "Failure"):
        yield Case(kind, CHAIN, LEAF)
    for kind in ("Artifact", "Pinned", "Fallback", *sorted(BAD_LOCKS)):
        yield Case(kind, CHAIN)


class Graph:
    """Independent oracle via DFS. Use one-based IDs, as in the TLA+ tuples."""

    def __init__(self, case):
        self.case = case
        self.kind = k = case.kind
        self.g = dict(enumerate(case.deps, 1))
        self.nodes = frozenset(self.g)
        if k == "Alias" and 1 in self.nodes:
            self.g[2] = LEAF
        self.binary = {"Binary": LEAF, "BinaryCycle": frozenset({1, 2})}.get(k, EMPTY)
        self.missing = any(ds - self.nodes for ds in self.g.values())
        self.anc = {p: self.ancestors(p) for p in self.nodes}
        self.cyclic = any(p in a for p, a in self.anc.items())
        self.affected = frozenset(p for p in self.nodes if (self.anc[p] | {p}) & case.edit)
        self.expected = {"Cold": self.nodes, "Archive": frozenset({1, 3})}.get(k, self.affected)

    def ancestors(self, p):
        stack, seen = list(self.g[p]), set()
        while stack:
            q = stack.pop()
            if q in self.nodes and q not in seen:
                seen.add(q)
                stack.extend(self.g[q])
        return frozenset(seen)

    def zero(self, left):
        return frozenset(p for p in left if not self.g[p] & left)

    def inputs(self, p, fault=""):
        if self.kind == "Archive" and p == 3 and fault != "direct-only":
            return self.anc[p]
        if fault == "omit-binary":
            return self.g[p] - self.binary
        return self.g[p]

    def key(self, p, delta, fault=""):
        local = p in self.case.edit
        visible = self.inputs(p, fault) & delta
        if self.kind == "Archive" and p == 2:
            visible = EMPTY  # CJO unchanged
        return (local and self.kind != "Options", local and self.kind == "Options", visible)

    def initial(self):
        entry = () if self.kind == "Cold" else OLD
        return State(self.case, cache=(entry,) * len(self.nodes))

    def successors(self, s, fault):
        k, nodes = self.kind, self.nodes
        update = s._replace
        if s.phase == "Resolve":
            allowed = {2} if k == "BadVersion" else {1, 2}
            if k == "Pinned" or k in BAD_LOCKS:
                allowed &= {1}
            candidates = allowed - s.banned
            if not candidates or (k in {"BadSource", "BadChecksum"} and fault != "ignore-lock"):
                yield "Resolve", update(phase="LockError")
            elif k == "Fallback" and 2 in candidates:
                if s.version == 0:
                    yield "Resolve", update(version=2, usesX=True)
                else:
                    yield "Resolve", update(banned=frozenset({2}), version=0,
                                            usesX=fault == "retain-replacement")
            elif self.missing:
                yield "Resolve", update(phase="Missing", version=max(candidates))
            else:
                yield "Resolve", update(phase="Sort", version=max(candidates), wave=self.zero(nodes))
            return
        if s.phase == "Sort":
            left = nodes.difference(s.order)
            if s.wave:
                p = min(s.wave)
                wave = s.wave - {p} or self.zero(left - {p})
                yield "Peel(%d)" % p, update(order=s.order + (p,), wave=wave)
            elif left and fault == "spin":
                yield "EndSort", s
            elif left and fault != "accept-cycle":
                yield "EndSort", update(phase="Cycle")
            else:
                yield "EndSort", update(phase="Scan", todo=s.order)
            return

        def matches(p):
            valid = k != "Artifact" or p != 1 or fault == "ignore-artifact"
            return valid and s.cache[p-1] == self.key(p, s.changed, fault)

        def write(p):
            return s.cache[:p-1] + (self.key(p, s.changed, fault),) + s.cache[p:]

        def retire(p):
            return frozenset(edge for edge in s.waiting if edge[1] != p)

        if s.phase == "Scan":
            if not s.todo:
                edges = frozenset((p, d) for p in s.dirty
                                  for d in self.inputs(p, fault) & s.dirty)
                yield "CheckCache", update(phase="Run", waiting=edges)
                return
            p, rest = s.todo[0], s.todo[1:]
            if p in self.binary:
                nxt = update(todo=rest, done=s.done | {p}, cache=write(p),
                             changed=s.changed | (self.case.edit & {p}))
            elif matches(p) and (fault == "local-only" or not self.g[p] & s.dirty):
                nxt = update(todo=rest, done=s.done | {p}, hits=s.hits | {p})
            else:
                nxt = update(todo=rest, dirty=s.dirty | {p})
            yield "CheckCache(%d)" % p, nxt
            return
        if s.phase in TERMINAL:
            yield "Terminal", s
            return
        if s.done == nodes:
            yield "Success", update(phase="OK")
        blocked = {p for p, _ in s.waiting}
        if len(s.running) < WORKERS:
            for p in sorted(s.dirty - s.done - s.running - blocked):
                if matches(p) and not self.key(p, s.changed, fault)[2]:
                    nxt = update(waiting=retire(p), done=s.done | {p}, hits=s.hits | {p})
                else:
                    nxt = update(running=s.running | {p})
                yield "Dispatch(%d)" % p, nxt
        for p in sorted(s.running):
            if p not in s.published:
                yield "Publish(%d)" % p, update(
                    published=s.published | {p},
                    waiting=retire(p) if fault == "early-monitor" else s.waiting)
            if k == "Failure" and p == 2:
                cache = tuple(() if i in s.dirty - s.done else v
                              for i, v in enumerate(s.cache, 1))
                nxt = update(phase="Failed", running=EMPTY, published=EMPTY,
                             cache=s.cache if fault == "retain-failure" else cache)
            else:
                changed = k == "Cold" or self.key(p, s.changed, fault) != OLD
                nxt = update(waiting=retire(p), running=s.running - {p},
                             published=s.published - {p}, done=s.done | {p},
                             changed=s.changed | {p} if changed else s.changed, cache=write(p))
            yield "Complete(%d)" % p, nxt

    def TypeOK(self, s):
        return (len(self.nodes) <= 4 and (s.phase in PHASES or s.phase in TERMINAL)
                and isinstance(s.usesX, bool) and s.version in range(3) and s.banned <= {2}
                and set(s.order) <= self.nodes and len(set(s.order)) == len(s.order)
                and s.wave <= self.nodes.difference(s.order) and set(s.todo) <= self.nodes
                and s.dirty <= self.nodes - self.binary and s.done <= self.nodes
                and s.running <= s.dirty - s.done and len(s.running) <= WORKERS
                and s.published <= s.running and s.hits <= s.done and s.changed <= s.done
                and all(a in s.dirty and b in s.dirty for a, b in s.waiting)
                and len(s.cache) == len(self.nodes))

    def TopologicalOrder(self, s):
        return (all(self.g[p] <= set(s.order[:i]) for i, p in enumerate(s.order))
                and (s.phase not in {"Scan", "Run", "OK", "Failed"} or set(s.order) == self.nodes)
                and (s.phase != "OK" or s.done == self.nodes)
                and ((s.phase == "Missing") == (self.missing and s.phase != "Resolve")))

    def LockConsistent(self, s):
        if s.phase == "Resolve":
            return not s.usesX or (self.kind == "Fallback" and s.version == 2)
        if s.usesX:
            return False
        if self.kind in BAD_LOCKS:
            return s.phase == "LockError"
        return s.phase != "LockError" and s.version == (1 if self.kind in {"Pinned", "Fallback"} else 2)

    def NoBuildBeforeDepsReady(self, s):
        return all(self.anc[p] <= s.done for p in s.running | s.done)

    def CycleAlwaysRejected(self, s):
        left = self.nodes.difference(s.order)
        return ((not self.cyclic or s.phase in {"Resolve", "Sort", "Cycle"})
                and (s.phase != "Cycle" or (self.cyclic and bool(left) and not self.zero(left))))

    def IncrementalCacheConsistent(self, s):
        return (not s.hits & self.expected
                and (self.kind != "Artifact" or 1 not in s.hits)
                and s.changed == self.expected & s.done
                and all(s.cache[p-1] == self.key(p, self.expected) for p in s.done)
                and (s.phase not in {"Run", "OK", "Failed"} or self.affected - self.binary <= s.dirty)
                and (s.phase != "Failed" or all(s.cache[p-1] == () for p in s.dirty - s.done)))


def rank(s):
    """Every nonterminal move strictly advances a bounded lexicographic rank."""
    stage = len(PHASES) if s.phase in TERMINAL else PHASES.index(s.phase)
    return (stage, len(s.banned), s.version, len(s.order), -len(s.todo), len(s.done),
            len(s.running), len(s.published))


def trace(parent, s):
    path = []
    while parent[s] is not None:
        s, action = parent[s]
        path.append(action)
    return list(reversed(path))


def bfs(case, fault="", observe=None, actions=None):
    """BFS per immutable input partitions the union of all initial states."""
    graph = Graph(case)
    start = graph.initial()
    parent = {start: None}
    queue = deque([start])
    generated = 1
    checks = [(name, getattr(graph, name)) for name in INVARIANTS]
    while queue:
        s = queue.popleft()
        failures = [name for name, check in checks if not check(s)]
        if failures:
            return failures, trace(parent, s), len(parent), generated
        if observe:
            observe(s)
        moves = list(graph.successors(s, fault))
        if not moves:
            return ["Terminates"], trace(parent, s) + ["deadlock"], len(parent), generated
        for action, nxt in moves:
            generated += 1
            if actions is not None:
                actions.add(action.split("(")[0])
            if s.phase not in TERMINAL and rank(nxt) <= rank(s):
                return ["Terminates"], trace(parent, s) + [action], len(parent), generated
            if nxt not in parent:
                parent[nxt] = (s, action)
                queue.append(nxt)
    return [], [], len(parent), generated


WITNESSES = {
    "empty", "self-cycle", "cycle-after-prefix", "binary-cycle", "missing",
    "alias", "parallel", "publication-pending", "fan-in", "warm", "selective",
    "transitive-change", "options", "binary-change", "artifact-repair",
    "archive-relink", "failed-eviction", "pin", "backtrack", *BAD_LOCKS,
}


def observe(s, seen, outcomes):
    k, g, e = s.scenario
    if len(s.running) == WORKERS:
        seen.add("parallel")
    if g == PAIR and s.published == LEAF and 2 not in s.running | s.done:
        seen.add("publication-pending")
    if g == DIAMOND and 4 in s.running and {1, 2, 3} <= s.done:
        seen.add("fan-in")
    if s.phase not in TERMINAL:
        return
    outcomes[s.phase] += 1
    if s.phase == "Cycle":
        if g == (LEAF,):
            seen.add("self-cycle")
        if s.order and k == "Cold":
            seen.add("cycle-after-prefix")
        if k == "BinaryCycle":
            seen.add("binary-cycle")
    elif s.phase == "Missing":
        seen.add("missing")
    elif s.phase == "LockError":
        seen.add(k)
    elif s.phase == "Failed" and s.cache[1:] == ((), ()):
        seen.add("failed-eviction")
    elif s.phase == "OK":
        checks = {
            "empty": not g,
            "alias": k == "Alias" and s.order == (1, 2),
            "warm": k == "Edit" and g == CHAIN and not s.dirty and s.hits == s.done,
            "selective": g == DIAMOND and e == {2} and s.hits == {1, 3} and s.dirty == {2, 4},
            "transitive-change": k == "Edit" and g == CHAIN and e == LEAF and s.changed == s.done,
            "options": k == "Options" and s.changed == s.done,
            "binary-change": k == "Binary" and s.dirty == {2} and s.changed == s.done,
            "artifact-repair": k == "Artifact" and s.hits == {2, 3},
            "archive-relink": k == "Archive" and s.changed == {1, 3} and s.hits == {2},
            "pin": k == "Pinned" and s.version == 1,
            "backtrack": k == "Fallback" and s.banned == {2} and s.version == 1,
        }
        seen.update(key for key, ok in checks.items() if ok)


def controls():
    inc = "IncrementalCacheConsistent"
    loop = Case("Cold", (LEAF,))
    tests = (
        ("early-monitor", Case("Cold", PAIR), "NoBuildBeforeDepsReady"),
        ("accept-cycle", loop, "CycleAlwaysRejected"),
        ("spin", loop, "Terminates"),
        ("retain-replacement", Case("Fallback", CHAIN), "LockConsistent"),
        ("ignore-lock", Case("BadChecksum", CHAIN), "LockConsistent"),
        ("local-only", Case("Edit", CHAIN, LEAF), inc),
        ("direct-only", Case("Archive", CHAIN, LEAF), inc),
        ("omit-binary", Case("Binary", PAIR, LEAF), inc),
        ("ignore-artifact", Case("Artifact", CHAIN), inc),
        ("retain-failure", Case("Failure", CHAIN, LEAF), inc),
    )
    for fault, case, expected in tests:
        failures, path, _, _ = bfs(case, fault)
        require(expected in failures, f"control {fault} expected {expected}, got {failures}")
        print(f"CONTROL {fault} detected by {expected} | {' -> '.join(path)}")


def validate_model(inputs):
    tla = (HERE / (MODEL + ".tla")).read_text(encoding="utf-8")
    tla = re.sub(r"\\\*.*", "", tla)
    cfg = (HERE / (MODEL + ".cfg")).read_text(encoding="utf-8").splitlines()
    expected = ["SPECIFICATION Spec", f"CONSTANT Workers = {WORKERS}",
                *("INVARIANT " + inv for inv in INVARIANTS), "PROPERTY Terminates"]
    require(Counter(" ".join(line.split()) for line in cfg if line.strip()) == Counter(expected),
            "cfg settings differ from Python checks")
    require(re.search(r"^[-]+ MODULE " + MODEL + r" [-]+$", tla, re.M), "wrong TLA+ module")
    require(re.search(r"^CONSTANT Workers$", tla, re.M), "missing Workers")
    definitions = set(re.findall(r"^(\w+)(?:\([^)]*\))?\s*==", tla, re.M))
    required = {"Init", "Next", "Spec", "Terminates", "Cases", "Anc", "Key", "Ready",
                "Terminal", *INVARIANTS, *ACTIONS}
    require(required <= definitions, f"missing TLA+ definitions {required - definitions}")
    next_text = tla.split("Next ==", 1)[1].split("Spec ==", 1)[0]
    require(set(re.findall(r"\b[A-Z]\w*", next_text)) == {*ACTIONS, "E", "P", "Terminal", "UNCHANGED"},
            "Next action set differs from BFS")
    for pattern in (r"VARIABLES\s+(.*?)\s+vars ==", r"vars == <<(.*?)>>"):
        match = re.search(pattern, tla, re.S)
        require(match and tuple(re.findall(r"\w+", match[1])) == State._fields,
                "TLA+ state vector differs from State")
    labels = set(re.findall(r'"(\w+)"', tla))
    require(labels == {c.kind for c in inputs} | set(PHASES) | TERMINAL, "scenario or phase mismatch")
    require(len(inputs) == len(set(inputs)) == 1057, "unexpected case enumeration")


def validate_anchors(tools):
    data = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    require(data["suite"] == "tla/cjpm_resolver" and data["anchors"], "invalid anchor suite")
    count = 0
    files = set()
    for item in data["anchors"]:
        name = item["file"]
        require(item["model"] == MODEL + ".tla" and item["repo"] == "cjcj-tools",
                f"wrong model or repo in {name}")
        require(name.startswith("packages/cjpm/src/") and ".." not in Path(name).parts
                and name.endswith(".cj") and name not in files and item["symbols"],
                f"invalid anchor {name}")
        files.add(name)
        source = (tools / name).read_text(encoding="utf-8")
        source = re.sub(r"/\*.*?\*/|//[^\n]*", "", source, flags=re.S)
        declared = set(re.findall(r"\b(?:func|class|struct|enum|interface)\s+(\w+)", source))
        missing = set(item["symbols"]) - declared
        require(not missing, f"{name} missing declarations {sorted(missing)}")
        count += len(item["symbols"])
    require(len(files) == 12, "incomplete anchor set")
    print(f"PASS model/cfg/Python identifiers and {count} source symbols in {len(files)} files")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools", type=Path, default=Path("/tmp/wt_tools_009_lsp"),
                        help="root of cjcj-tools checkout")
    args = parser.parse_args()
    inputs = list(cases())
    validate_model(inputs)
    if args.tools.is_dir():
        validate_anchors(args.tools)
    else:
        print(f"SKIP source anchors ({args.tools} not present)")
    seen, outcomes, actions = set(), Counter(), set()
    distinct = generated = 0
    for case in inputs:
        failures, path, n, total = bfs(
            case, observe=lambda s: observe(s, seen, outcomes), actions=actions)
        require(not failures, f"{case} failed {failures} via {' -> '.join(path)}")
        distinct += n
        generated += total
    require(actions == {*ACTIONS, "Terminal"}, f"unexpected BFS action set {actions}")
    require(not WITNESSES - seen, f"missing witnesses {sorted(WITNESSES - seen)}")
    require(set(outcomes) == TERMINAL, "unreached terminal phase")
    # Regression checksum from TLC 2.19, including terminal self loops and Init.
    require((distinct, generated) == (7921, 10927),
            f"state counts differ from TLC baseline ({distinct}, {generated})")
    print(f"PASS {len(inputs)} initial, {distinct} distinct, {generated} generated | {dict(outcomes)}")
    print("PASS " + ", ".join((*INVARIANTS, "Terminates")))
    print(f"PASS {len(seen)} witnesses | {', '.join(sorted(seen))}")
    controls()
    print("PASS fixed protocol and all negative controls")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit(f"FAIL {exc}")
