"""Small source slicer and VC harness for the pinned Cangjie checkout."""

import hashlib
import json
import operator
import os
import re
import sys
from functools import lru_cache
from pathlib import Path

from z3 import (
    And,
    BitVec,
    BitVecVal,
    Bools,
    BoolVal,
    If,
    Ints,
    Not,
    Or,
    Solver,
    eq,
    is_expr,
    sat,
    unknown,
    unsat,
)

HERE = Path(__file__).resolve().parent
ROOT = Path(os.getenv("CJCJ_ROOT", "/root/cj_build/wt_010_int_cjcj"))
FORMAL = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import symbol_coverage as coverage

suite = "deep_driver_build_wave35"
manifest = {"suite": suite, "repo": "cjcj", "anchors": []}
hashes = {}
witnesses = {}
ids = set()


@lru_cache(None)
def source(rel):
    text = (ROOT / rel).read_text()
    hashes[rel] = hashlib.sha256(text.encode()).hexdigest()
    return text, coverage.extract_symbols(text, native=False)


def one(s, regex, i=1):
    m = re.search(regex, s, re.DOTALL)
    if m is None:
        raise ValueError(f"missing {regex} in {s[:120]}")
    return m[i]


def need(s, *pieces):
    for p in pieces:
        if p not in s:
            raise ValueError(f"expected {p!r} in {s[:120]}")
    return s


def compact(s):
    return " ".join(re.sub(r"//[^\n]*", "", s).split())


class Body(str):
    def __new__(cls, key, name, line=None):
        pkg, file = key.split("/")
        rel = f"packages/{pkg}/src/{file}.cj"
        text, rows = source(rel)
        matches = [
            r
            for r in rows
            if r["has_body"] and name in (r["qualified"], r["name"]) and (line is None or r["line"] == line)
        ]
        if len(matches) != 1:
            raise ValueError((key, name, [r["qualified"] + str(r["line"]) for r in matches]))
        (row,) = matches
        start = row["line"]
        lines = text.splitlines()
        raw = "\n".join(lines[start - 1 : row["end_line"]])
        obj = super().__new__(cls, compact(raw))
        obj.anchor = {
            "repo": "cjcj",
            "file": rel,
            "line": start,
            "symbol": row["qualified"],
            "pattern": lines[start - 1].strip()[:80],
        }
        return obj

    def guard(self, needle, index=0):
        matches = [g for g in re.findall(r"\b(?:if|while)\s*\((.*?)\)\s*\{", self) if needle in g]
        if not matches:
            raise ValueError((self.anchor, needle))
        return matches[index]

    def ret(self):
        return self.rsplit("return ", 1)[1].split(" }")[0]


def B(*names):
    return Bools(" ".join(names))


def I(*names):
    return Ints(" ".join(names))


def enum(x):
    if x not in tags:
        tags[x] = len(tags) + 1
    return tags[x]


tags = {}


def tag(x):
    return BitVecVal(enum(x), 16)


def field(x):
    return BitVec(x, 16)


def member(x, names):
    return Or(*[x == tag(n) for n in names.split()])


def lookup(key, pairs, default=None):
    v = tag("invalid") if default is None else default
    for k, r in reversed(list(pairs.items())):
        v = If(key == tag(k), tag(r) if isinstance(r, str) else r, v)
    return v


# Parse precedence and parentheses. Calls and indexing are opaque leaves unless
# bound to a transfer function or a typed value by the caller.
@lru_cache(None)
def split_top(s, ops):
    depth = 0
    for i, c in enumerate(s):
        if c in "([":
            depth += 1
        if c in ")]":
            depth -= 1
        if depth == 0:
            for op in ops:
                if s.startswith(op, i):
                    return s[:i].strip(), op, s[i + len(op) :].strip()
    return None


def expr(s, env=None):
    env = {} if env is None else env
    s = s.strip()
    if s in env:
        return env[s]
    for ops in [("||",), ("&&",), ("==", "!=", ">=", "<=", ">", "<")]:
        t = split_top(s, ops)
        if t:
            l, op, r = t
            a, b = expr(l, env), expr(r, env)
            return {
                "&&": And,
                "||": Or,
                "==": operator.eq,
                "!=": operator.ne,
                ">=": operator.ge,
                "<=": operator.le,
                "<": operator.lt,
                ">": operator.gt,
            }[op](a, b)
    if s.startswith("!"):
        return Not(expr(s[1:], env))
    if s.startswith("(") and s.endswith(")"):
        return expr(s[1:-1], env)
    if s in ("true", "false"):
        return BoolVal(s == "true")
    if re.fullmatch(r"-?\d+(?:[ui]\d+)?", s):
        return int(re.split("[ui]", s)[0])
    if re.fullmatch(r'[A-Z]\w*\.\w+|".*"', s):
        return tag(s.strip('"'))
    raise ValueError("unbound Cangjie expression: " + s)


def mutate(s):
    # Change the outer connective/comparison, or negate a unary test.
    for ops in [("||",), ("&&",), ("==", "!=", ">=", "<=", ">", "<")]:
        t = split_top(s, ops)
        if t:
            l, op, r = t
            return (
                "("
                + l
                + ") "
                + {
                    "||": "&&",
                    "&&": "||",
                    "==": "!=",
                    "!=": "==",
                    ">=": ">",
                    "<=": "<",
                    ">": ">=",
                    "<": "<=",
                }[op]
                + " ("
                + r
                + ")"
            )
    return "!(" + s + ")"


solver = Solver()
solver.set(timeout=5000)


def query(*constraints):
    solver.push()
    try:
        solver.add(*constraints)
        status = solver.check()
        if status == unknown:
            raise RuntimeError(solver.reason_unknown())
        return status, solver.model() if status == sat else None
    finally:
        solver.pop()


def check(body, name, actual, mutant, expected, summary, mutation, pre=True):
    if name in ids:
        raise ValueError(name)
    ids.add(name)
    if not is_expr(actual) or not is_expr(mutant):
        raise TypeError(name)
    if is_expr(expected) and eq(actual, expected):
        raise ValueError("identical ASTs: " + name)
    for side, value, target in [("fixed", actual, unsat), ("neg", mutant, sat)]:
        result, model = query(pre, value != expected)
        if result != target:
            raise ValueError((name, side, result, model, actual, expected, mutant))
    manifest["anchors"].append(dict(model=name, **body.anchor))
    print(f"[PASS] {name}/fixed: z3 UNSAT ({summary})")
    print(f"[PASS] {name}/neg: z3 SAT ({mutation})")


def guard(body, name, s, expected, summary, env=None, pre=True, change=None):
    bad = change or mutate(s)
    if change:
        detail = "change guard to " + bad
    else:
        root = next(
            (
                t
                for ops in [("||",), ("&&",), ("==", "!=", ">=", "<=", ">", "<")]
                if (t := split_top(s, ops))
            ),
            None,
        )
        detail = (
            ("replace outer " + root[1] + " with " + bad[len(root[0]) + 3 :].split()[0])
            if root
            else "negate branch predicate"
        )
    check(body, name, expr(s, env), expr(bad, env), expected, summary, detail, pre)


def finding(name, constraints, **fields):
    result, m = query(*constraints)
    if result != sat:
        raise ValueError(name)
    witnesses[name] = {k: str(m.eval(v, model_completion=True)) for k, v in fields.items()}


def finish(generate):
    if len(ids) < 150:
        raise RuntimeError(f"only {len(ids)} cases")
    for file, data in [
        ("anchors.json", manifest),
        ("sources.json", hashes),
        ("counterexamples.json", witnesses),
    ]:
        path = HERE / file
        if generate:
            path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        elif json.loads(path.read_text()) != data:
            raise ValueError(f"{file} drift")
