"""Verification primitives. Neither Python -O nor solver unknown can turn errors into passes."""
from collections import deque
from itertools import groupby
from pathlib import Path
import os
import re
import z3 as z

HERE = Path(__file__).resolve().parent
ROOT = Path(os.getenv("RT_ROOT", "/root/cj_build/wt_010_perf_rt_v10"))
sources = {}
proofs, machines, mutants, findings = [], {}, [], []


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def number(src, name):
    m = re.search(r"\bconst " + name + r"(?:\s*:\s*\w+)?\s*=\s*(0x[\da-fA-F_]+|[\d_]+)", src)
    require(m, "missing numeric declaration " + name)
    return int(m[1], 0)


def prove(name, assumptions, invariant, mutant=None):
    """Check admissibility, refute a violation and optionally require a mutant witness."""
    require(name not in proofs, "duplicate " + name)
    s = z.Solver()
    s.set(timeout=30000)
    s.add(*assumptions)
    require(s.check() == z.sat, name + " has no confirmed admissible input")
    s.push()
    s.add(z.Not(invariant))
    result = s.check()
    if result != z.unsat:
        raise RuntimeError(f"{name}: {s.model() if result == z.sat else s.reason_unknown()}")
    proofs.append(name)
    if mutant is not None:
        s.pop()
        s.add(z.Not(mutant))
        require(s.check() == z.sat, "mutation escaped: " + name)
        mutants.append(name)
        print(f"  REJECT {name}  {str(s.model()).replace(chr(10),' ')}")


def witness(name, conditions):
    s = z.Solver()
    s.set(timeout=30000)
    s.add(*conditions)
    require(s.check() == z.sat, "missing known witness " + name)
    findings.append(name)
    print("  FIND", name, str(s.model()).replace("\n", " "))


def explore(name, initial, successors, violation, faults=(), known=()):
    """Enumerate the entire finite graph, with shortest traces for named failures.

    successors(state, fault) yields labelled edges. violation returns None or
    a property name. Each negative run must fail the specified property.
    """
    def walk(fault):
        queue = deque([initial])
        seen = {initial: ()}
        while queue:
            state = queue.popleft()
            bad = violation(state)
            if bad:
                return bad, seen[state], state
            for action, nxt in successors(state, fault):
                if nxt not in seen:
                    seen[nxt] = (*seen[state], action)
                    queue.append(nxt)
        return None, len(seen), None

    bad, count, state = walk(None)
    require(not bad, f"{name} violates {bad} after {count} at {state}")
    require(count > 1 and name not in machines, "vacuous or duplicate model " + name)
    machines[name] = count
    print(f"  BFS {name}  {count} states")
    for fault, expected in (*faults, *known):
        bad, trace, state = walk(fault)
        require(bad == expected, f"{name}/{fault}: expected {expected}, got {bad} ({trace})")
        label = name + "/" + expected
        observed = (fault, expected) in known
        (findings if observed else mutants).append(label)
        compact = []
        for action, group in groupby(trace):
            n = len(list(group))
            compact.append(action if n == 1 else f"{action} x{n}")
        print("  FIND" if observed else "  REJECT", label, " -> ".join(compact))
