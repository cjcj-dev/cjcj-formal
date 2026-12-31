"""Source projection, proof harness and Wave 34 manifest generation."""

from paired_smt import FORMAL, source_root, check_z3
import ast
import hashlib
import os
import re
import sys
from functools import lru_cache
from pathlib import Path
from z3 import (
    And as A,
    Or as O,
    Not as N,
    If as I,
    ULT,
    ULE,
    UGT,
    UGE,
    LShR,
    UDiv,
    URem,
    Solver,
    sat,
    unsat,
    is_bool,
    is_bv,
    is_expr,
)

HERE = Path(__file__).resolve().parent
ROOT = source_root("stdlib")
sys.dont_write_bytecode = True
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import symbol_coverage as coverage

M = (1 << 63) - 1
U = (1 << 32) - 1
SUITE = "deep_stdlib_core_io_regex_w36"
REPO = "cangjie-runtime"
manifest = dict(suite=SUITE, repo=REPO, anchors=[])
pins, models, seen = {}, [], set()


def between(x, lo, hi):
    return A(lo <= x, x <= hi)


def size(*xs):
    return A(*[between(x, 0, M) for x in xs])


def small(*xs):
    return A(*[between(x, 0, U) for x in xs])


def inside(x, n):
    return A(x >= 0, x < n)


def minimum(x, y):
    return I(x < y, x, y)


def maximum(x, y):
    return I(x > y, x, y)


@lru_cache(None)
def source(key):
    rel = Path("stdlib/libs/std") / (key if key.endswith(".c") else key + ".cj")
    if (
        rel.is_absolute()
        or ".." in rel.parts
        or rel.parts[3] not in "core io regex reflect argopt deriving".split()
    ):
        raise ValueError(key)
    data = (ROOT / rel).read_text()
    pins[str(rel)] = hashlib.sha256(data.encode()).hexdigest()
    return str(rel), [""] + data.splitlines(), coverage.extract_symbols(data, native=key.endswith(".c"))


def literal(s):
    return int(re.sub(r"[ui](8|16|32|64)?$", "", s.replace("_", "")), 0)


def constant(key, name):
    lines = source(key)[1]
    return literal(
        next(re.search(r"=\s*([\w]+)", l)[1] for l in lines if re.search(r"\bconst " + name + r"\b", l))
    )


# Parse the scalar fragment after explicit projection of loads/calls. No eval.
# Operand bindings follow first use in the expression. Repeated names share a value.
def expr(s, *args, aliases=None):
    s = s.strip()
    for text, replacement in (aliases or {}).items():
        if text not in s:
            raise ValueError((s, text))
        s = s.replace(text, replacement)
    s = re.sub(r"b'((?:\\.|[^'])+)'", lambda m: str(ord(ast.literal_eval(m[0][1:]))), s)
    s = re.sub(
        r"\b(?:0[xX][a-fA-F0-9_]+|0b[01_]+|[0-9][0-9_]*)(?:[ui](?:64|32|8)?)?\b",
        lambda m: str(literal(m[0])),
        s,
    )
    s = s.replace("Int64.Max", str(M)).replace("UInt32.Max", str(U))
    names = {}

    def bind(m):
        word = m[0]
        if word in ("true", "false"):
            return word.title()
        if word not in names:
            names[word] = "v" + str(len(names))
        return names[word]

    s = re.sub(r"\b[A-Za-z_]\w*(?:\.\w+)*", bind, s)
    if len(names) != len(args):
        raise ValueError((s, names, args))
    s = re.sub("!(?!=)", "~", s.replace("&&", " and ").replace("||", " or "))

    def parse(t):
        if isinstance(t, ast.Name):
            return args[int(t.id[1:])]
        if isinstance(t, ast.Constant):
            return t.value
        if isinstance(t, ast.UnaryOp):
            a = parse(t.operand)
            if isinstance(t.op, ast.USub):
                return -a
            return N(a) if is_bool(a) else ~a
        if isinstance(t, ast.BoolOp):
            return (A if isinstance(t.op, ast.And) else O)(*[parse(x) for x in t.values])
        if isinstance(t, ast.Compare):
            assert len(t.ops) == 1
            a, b = parse(t.left), parse(t.comparators[0])
            bv = is_bv(a) or is_bv(b)
            return {
                ast.Lt: lambda: ULT(a, b) if bv else a < b,
                ast.LtE: lambda: ULE(a, b) if bv else a <= b,
                ast.Gt: lambda: UGT(a, b) if bv else a > b,
                ast.GtE: lambda: UGE(a, b) if bv else a >= b,
                ast.Eq: lambda: a == b,
                ast.NotEq: lambda: a != b,
            }[type(t.ops[0])]()
        a, b = parse(t.left), parse(t.right)
        return {
            ast.Add: lambda: a + b,
            ast.Sub: lambda: a - b,
            ast.Mult: lambda: a * b,
            ast.Div: lambda: UDiv(a, b) if is_bv(a) else a / b,
            ast.Mod: lambda: URem(a, b) if is_bv(a) else a % b,
            ast.RShift: lambda: LShR(a, b) if is_bv(a) else a / (2**b) if is_expr(a) else a >> b,
            ast.LShift: lambda: a << b if is_bv(a) else a * (2**b),
            ast.BitOr: lambda: a | b,
            ast.BitAnd: lambda: a & b,
            ast.BitXor: lambda: a ^ b,
        }[type(t.op)]()

    return parse(ast.parse(s, mode="eval").body)


class Body:
    def __init__(self, key, line):
        self.file, self.lines, rows = source(key)
        hits = [r for r in rows if r["has_body"] and r["line"] == line]
        if len(hits) != 1:
            raise ValueError((key, line, hits))
        self.row = hits[0]
        self.line, self.end = line, self.row["end_line"]
        self.body = "\n".join(self.lines[line : self.end + 1])
        self.reads = set()

    def at(self, line):
        if not self.line <= line <= self.end:
            raise ValueError((self.row, line))
        self.reads.add(line)
        return self.lines[line].split("//")[0].strip()

    def match(self, line, pattern):
        text = self.at(line) if line else self.body
        m = re.search(pattern, text, re.S)
        if not m:
            raise ValueError((self.row["qualified"], line, pattern, text[:140]))
        self.reads.add(line or self.line)
        return m

    def need(self, *parts):
        for part in parts:
            self.match(0, re.escape(part))
        return self

    def g(self, line, *args, **kw):
        s = self.match(line, r"(?:if|while)\s*\((.*?)\)\s*\{")[1]
        return expr(s, *args, **kw)

    def x(self, line, *args, rx=r"(?: = |return )(.+)$", **kw):
        return expr(self.match(line, rx)[1], *args, **kw)

    def step(self, line, old, *args):
        m = self.match(line, r"(\+\+|--|\+=|-=)\s*(.*)")
        val = 1 if m[1] in ("++", "--") else expr(m[2], *args)
        return old + val if m[1][0] == "+" else old - val

    def v(self, name, pre, actual, mutant, post, change):
        if not self.reads or name in seen:
            raise ValueError((self.row, name))
        seen.add(name)
        manifest["anchors"].append(
            dict(
                model=name,
                repo=REPO,
                file=self.file,
                line=self.line,
                symbol=self.row["qualified"],
                pattern=self.lines[self.line].strip()[:90],
            )
        )
        models.append((name, pre, N(post(actual)), N(post(mutant)), change))


def verify():
    witnesses = {}
    for name, pre, fixed, neg, change in models:
        solver = Solver()
        solver.set(timeout=5000)
        solver.add(pre)
        for kind, goal, want in [("fixed", fixed, unsat), ("neg", neg, sat)]:
            solver.push()
            solver.add(goal)
            got = check_z3(solver)
            if got != want:
                detail = (
                    solver.model() if got == sat else solver.reason_unknown() if got != unsat else goal
                )
                raise RuntimeError(f"{name}/{kind} expected {want}, got {got}: {detail}")
            if kind == "neg":
                model = solver.model()
                # Materialize defaults for don't-care operands, including when
                # the mutant violates its contract on every input.
                model.eval(pre, model_completion=True)
                model.eval(goal, model_completion=True)
                witnesses[name] = dict(mutation=change, model=model.sexpr())
            msg = name.replace("_", " ") if kind == "fixed" else change
            print(f"[PASS] {name}/{kind}: z3 {str(got).upper()} ({msg})")
            solver.pop()
    return witnesses
