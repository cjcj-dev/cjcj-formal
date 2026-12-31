"""Small, fail-closed VC generator for the Cangjie slices in this suite."""

from paired_smt import FORMAL, source_root
import ast
import hashlib
import operator
import os
import re
import sys
from functools import lru_cache
from pathlib import Path
from z3 import (
    And,
    Or,
    Not,
    If,
    BoolVal,
    Sum,
)

HOME = Path(__file__).resolve().parent
ROOT = source_root("tools")
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import symbol_coverage as engine

SUITE = "deep_tools_w36"
REPO = "cjcj-tools"
cases = {}
bodies = {}
findings = {}


def norm(x):
    return " ".join(x.split())


@lru_cache(None)
def read(file):
    text = (ROOT / file).read_text(encoding="utf-8-sig")
    return text.splitlines(), engine.extract_symbols(text, native=False)


def conjunction(xs):
    return And(*xs) if isinstance(xs, (list, tuple)) else xs


def bind(actual, expected):
    if callable(expected):
        return expected(actual)
    if isinstance(expected, (list, tuple)):
        return And([bind(x, y) for x, y in zip(actual, expected, strict=True)])
    return actual == expected


class Source:
    def __init__(self, path, name, line=None):
        file = "packages/" + path + ".cj"
        lines, rows = read(file)
        found, reason = engine.resolve(rows, name, {line} if line else set())
        if len(found) != 1 or not found[0]["has_body"]:
            raise ValueError((file, name, reason))
        sym = found[0]
        a, b = sym["line"], sym["end_line"]
        self.anchor = dict(
            repo=REPO, file=file, line=a, symbol=sym["qualified"], pattern=lines[a - 1].strip()[:88]
        )
        self.raw = "\n".join(lines[a - 1 : b])
        self.key = f"{file}:{a}"
        bodies[self.key] = hashlib.sha256(self.raw.encode()).hexdigest()
        # Omit standalone comments. Require exact body digests on replay too.
        self.text = norm("\n".join(x for x in lines[a - 1 : b] if not x.lstrip().startswith("//")))
        self.used = False

    def need(self, *steps):
        """Match an ordered transition skeleton. Reject missing or reordered steps."""
        start = 0
        for step in steps:
            pos = self.text.find(norm(step), start)
            if pos < 0:
                raise ValueError(f"{self.key} missing step {step}")
            start = pos + len(norm(step))
        self.used = True
        return self

    def capture(self, pattern):
        m = re.search(pattern, self.text)
        if not m:
            raise ValueError((self.key, pattern))
        self.used = True
        return m.groups()

    def expr(self, fragment, env):
        self.need(fragment)
        i = self.text.index(norm(fragment))
        return Expr(self, self.text[i : i + len(norm(fragment))], env)

    def v(self, name, pre, fixed, mutant, spec, mutation):
        if not self.used or name in cases or not re.fullmatch("[a-z0-9_]+", name):
            raise ValueError((name, self.key))
        cases[name] = (
            dict(model=name, **self.anchor),
            conjunction(pre),
            Not(bind(fixed, spec)),
            Not(bind(mutant, spec)),
            mutation,
        )

    def discrepancy(self, name, line, fragment, constraints, witness):
        lines, _ = read(self.anchor["file"])
        if fragment not in lines[line - 1] or fragment not in self.raw:
            raise ValueError((name, fragment))
        findings[name] = (self.anchor["file"], line, self.anchor["symbol"], constraints, witness)


OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.Gt: operator.gt,
    ast.Lt: operator.lt,
    ast.GtE: operator.ge,
    ast.LtE: operator.le,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
}


class Expr:
    """Lower pure source expressions, abstracting calls and indexed reads by name."""

    def __init__(self, source, text, env):
        self.s, self.text, self.env = source, text, env
        self.val = self()

    def __call__(self, old=None, new=None, updates=None):
        text = self.text
        if old is not None:
            if old not in text:
                raise ValueError((old, text))
            text = text.replace(old, new, 1)
        env = {**self.env, **(updates or {}), "true": BoolVal(True), "false": BoolVal(False)}
        names = sorted(env, key=len, reverse=True)
        rx = r"(?<!\w)(?:" + "|".join(map(re.escape, names)) + r")(?!\w)"
        text = re.sub(rx, lambda m: "v" + str(names.index(m[0])), text)
        text = re.sub("!(?!=)", " not ", text.replace("&&", " and ").replace("||", " or "))

        def lower(node):
            if isinstance(node, ast.Name) and re.fullmatch("v[0-9]+", node.id):
                return env[names[int(node.id[1:])]]
            if isinstance(node, ast.Constant) and isinstance(node.value, int):
                return node.value
            if isinstance(node, ast.BoolOp):
                return (And if isinstance(node.op, ast.And) else Or)([lower(x) for x in node.values])
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
                return Not(lower(node.operand))
            if isinstance(node, ast.Compare) and len(node.ops) == 1:
                return OPS[type(node.ops[0])](lower(node.left), lower(node.comparators[0]))
            if isinstance(node, ast.BinOp):
                return OPS[type(node.op)](lower(node.left), lower(node.right))
            raise ValueError((text, ast.dump(node)))

        return lower(ast.parse(text.strip(), mode="eval").body)

    def case(self, name, pre, goal, old, new):
        self.s.v(name, pre, self.val, self(old, new), goal, f"{old} -> {new}")


def in_range(x, lo, hi):
    return And(x >= lo, x <= hi)


def count(bs):
    return Sum([If(b, 1, 0) for b in bs])


def ordered(xs):
    return And([a <= b for a, b in zip(xs, xs[1:])])


def swap_sort(values, key=lambda x: x):
    """Unroll a sorting network for the abstract sort primitive."""
    out = list(values)
    for i in range(1, len(out)):
        for j in range(i, 0, -1):
            x, y = out[j - 1 : j + 1]
            c = key(x) <= key(y)
            out[j - 1 : j + 1] = [If(c, x, y), If(c, y, x)]
    return out
