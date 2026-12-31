"""Shared obligations. A failed proof, vacuity or missing witness is fatal."""

import hashlib
import json
import os
import re
from collections import deque
from pathlib import Path

import z3 as z

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("STDX_ROOT", "/root/cj_build/wt_010_perf_stdx"))
SRC = ROOT / "src/stdx"
counts = {"proofs": 0, "graphs": 0, "violations": 0, "checks": 0}


def require(ok, detail):
    if not ok:
        raise AssertionError(detail)


def check(name, ok):
    require(ok, name)
    counts["checks"] += 1
    print("  PASS", name)


def solver(pre):
    s = z.Solver()
    s.set(timeout=12000)
    s.add(*pre)
    return s


def prove(name, pre, claim):
    s = solver(pre)
    require(s.check() == z.sat, f"{name}: empty or unknown domain")
    s.add(z.Not(claim))
    result = s.check()
    if result != z.unsat:
        detail = s.model() if result == z.sat else s.reason_unknown()
        raise AssertionError(f"{name}: {result} {detail}")
    counts["proofs"] += 1
    print("  UNSAT", name)


def violate(name, pre, invariant, *terms):
    s = solver(pre)
    s.add(z.Not(invariant))
    require(s.check() == z.sat, f"{name}: missing counterexample")
    m = s.model()
    require(z.is_false(m.eval(invariant, model_completion=True)), name)
    counts["violations"] += 1
    print("  SAT violated", name, ", ".join(f"{t}={m.eval(t)}" for t in terms))


def graph(name, initial, edges, invariant, goals):
    """Fixed point over reachable states, checking every enabled edge."""
    seen, todo, n = {initial}, deque([initial]), 0
    while todo:
        a = todo.popleft()
        require(invariant(a), (name, a))
        for action, b in edges(a):
            require(invariant(b), (name, a, action, b))
            n += 1
            if b not in seen:
                seen.add(b)
                todo.append(b)
    require(n and all(any(goal(x) for x in seen) for goal in goals), name + " reachability")
    counts["graphs"] += 1
    print(f"  FIXPOINT {name}: {len(seen)} states, {n} edges")
    return seen


def source(path):
    return (SRC / path).read_text()


def anchors(groups):
    data = json.loads((HERE / "anchors.json").read_text())
    require(data["repo"] == "cangjie-stdx", "repository")
    paths, models, new, symbols = set(), set(), 0, 0
    for item in data["anchors"]:
        f = item["file"]
        path = ROOT / f
        require(path.resolve().is_relative_to(SRC.resolve()) and f not in paths, f)
        require(item["repo"] == data["repo"] and item["symbols"], f)
        raw = path.read_bytes()
        require(hashlib.sha256(raw).hexdigest() == item["sha256"], "source drift: " + f)
        lines = raw.decode().splitlines()
        for symbol in item["symbols"]:
            line = item["lines"][symbol]
            require(
                1 <= line <= len(lines)
                and re.search(r"\b" + re.escape(symbol) + r"\b", lines[line - 1]),
                (f, line, symbol),
            )
            symbols += 1
        paths.add(f)
        models.add(item["model"])
        new += item["new_to_baseline"]
    require(models == set(groups) and new >= 35, (models, new))
    print(f"Anchors verified: {len(paths)} files, {new} new to baseline, {symbols} symbols")
