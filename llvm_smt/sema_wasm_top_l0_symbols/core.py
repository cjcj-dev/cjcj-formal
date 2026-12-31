"""Shared fail-closed source bindings, bounded automata and Z3 checks."""

import hashlib
import json
import os
import re
from collections import Counter, deque
from pathlib import Path

import z3 as z

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("CJCJ_ROOT", "/root/cj_build/wt_010_cjcj"))
manifest = json.loads((HERE / "anchors.json").read_text())
rows = {x["model"]: x for x in manifest["anchors"]}
body, source, counts = {}, {}, Counter()


def require(test, msg):
    if not test:
        raise AssertionError(msg)


def read(path):
    return (ROOT / "packages" / path).read_text()


def bind():
    require(len(rows) == 14 and manifest["repo"] == "cjcj", "inventory")
    for m, a in rows.items():
        data = (ROOT / a["file"]).read_bytes()
        require(hashlib.sha256(data).hexdigest() == a["sha256"], "review changed " + a["file"])
        source[m] = data.decode()
        lines = source[m].splitlines()[a["line"] - 1 : a["end"]]
        require(
            "func " + a["symbols"][0].split(".")[-1] + "(" in lines[0] and lines[-1].strip() == "}", m
        )
        body[m] = "\n".join(lines)
    for path, sha in manifest["dependencies"].items():
        require(hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == sha, path)
    print("14 declarations,", sum(x["decisions"] for x in rows.values()), "source decision points")


def enum(src, typ):
    block = src.split("enum " + typ + " {")[1].split("}")[0]
    keys = re.findall(r"\|\s*(\w+)", re.sub("//.*", "", block))
    require(keys and len(keys) == len(set(keys)), typ)
    return keys


def pairs(pattern, src):
    items = re.findall(pattern, src)
    require(items and len(dict(items)) == len(items), pattern)
    return dict(items)


def arms(m):
    return pairs(r"(?ms)^ +case ASTKind\.(\w+) =>(.*?)(?=^ +case |\Z)", body[m])


def one(x, values):
    return z.Or(*[x == i for i in values])


def lookup(x, table, default=-1):
    res = default
    for key, value in reversed(list(table.items())):
        res = z.If(x == key, value, res)
    return res


def solve(*terms):
    s = z.Solver()
    s.set(timeout=10000)
    s.add(*terms)
    status = s.check()
    require(status != z.unknown, "Z3 unknown " + s.reason_unknown())
    return s.model() if status == z.sat else None


def prove(label, prop, *domain):
    if domain:
        require(solve(*domain) is not None, "empty precondition " + label)
    c = solve(*domain, z.Not(prop))
    require(c is None, f"{label} failed {c}")
    counts["proofs"] += 1


def witness(label, formula, values, negative=False):
    c = solve(formula)
    require(c is not None, "lost counterexample " + label)
    fields = " ".join(f"{k}={c.eval(v, model_completion=True)}" for k, v in values.items())
    print("REJECT" if negative else "[FIND]", label, fields)
    counts["controls" if negative else "findings"] += 1


def reject(label, violation, **values):
    witness(label, violation, values, True)


def bfs(start, step, inv):
    todo = deque([start])
    seen = {start}
    while todo:
        s = todo.popleft()
        require(inv(s), str(s))
        for t in step(s):
            if t not in seen:
                seen.add(t)
                todo.append(t)
    counts["states"] += len(seen)
    return seen


def dispatch(table, expected, label, default=-1):
    """Finite Mealy machine, read one tag and emit exactly one action, including default.
    Obligations partition the tag space using the independent specification."""
    require(set(table) <= set(expected), label)
    x = z.Int("tag")
    actual = lookup(x, table, default)
    # Ground finite cases before solving, keeping a symbolic unbounded default complement.
    mismatches = []
    for k, v in expected.items():
        val = z.simplify(z.substitute(actual, (x, z.IntVal(k))))
        mismatches.append(z.And(x == k, val != v))
    prove(label, z.Not(z.Or(*mismatches)))
    prove(label + " default", actual == default, z.Not(one(x, expected)))

    def step(s):
        q, k, _v = s
        if q == 0:
            return [(1, i, default) for i in [*expected, -1]]
        if q == 1:
            return [(2, k, table.get(k, default))]
        return []

    bfs((0, -1, default), step, lambda s: s[0] != 2 or s[2] == expected.get(s[1], default))
    print(label, "cases", len(expected), "explicit", len(table))
    return x, actual


def run_model(name, fn):
    print("MODEL", name, flush=True)
    prev = counts.copy()
    fn()
    delta = counts - prev
    require(all(delta[k] for k in ("proofs", "controls", "states")), name)
    print(f"{delta['proofs']} UNSAT proofs, {delta['states']} reachable states")
