"""Common source selectors and small expression translator for source checks."""

from paired_smt import FORMAL, source_root
import ast
import os
import re
import sys
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import z3 as z

HERE = Path(__file__).resolve().parent
SUITE = "deep_cjcj_chir_algebra"
ROOT = source_root("cjcj")
sys.dont_write_bytecode = True
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import symbol_coverage as coverage

CONST = "opt/ArenaConstAnalysis"
RANGE = "opt/ArenaRangeAnalysis"
OVER = "OverflowChecking"
DOM = "opt/ArenaDominators"
SMALL = "opt/ArenaSmallOpts"
TYPE = "opt/ArenaTypeAnalysis"
DEVIRT = "opt/ArenaDevirtualization"


def require(condition, message):
    if not condition:
        raise ValueError(message)


@cache
def source(file):
    text = (ROOT / file).read_text(encoding="utf-8")
    return text.splitlines(), coverage.extract_symbols(text, native=False)


@dataclass(frozen=True)
class Body:
    file: str
    symbol: str
    line: int
    pattern: str
    code: str

    def need(self, *pieces):
        for piece in pieces:
            require(piece in self.code, f"{self.symbol} missing source rule {piece!r}")
        return self

    def read(self, regex):
        m = re.search(regex, self.code)
        require(m, f"{self.symbol} missing source expression {regex!r}")
        return m.group(1) if m.lastindex == 1 else m.groups()

    def arms(self):
        out = {}
        for labels, expr in re.findall(
            r"case ((?:ExprKind\.\w+|_)(?: \| ExprKind\.\w+)*) => (.*?)(?= case |$)", self.code
        ):
            for label in labels.split(" | "):
                out[label.removeprefix("ExprKind.")] = expr
        return out

    def anchor(self, model):
        return {
            "model": model,
            "repo": "cjcj",
            "file": self.file,
            "line": self.line,
            "symbol": self.symbol,
            "pattern": self.pattern,
        }


@cache
def body(unit, symbol, line=None):
    file = f"packages/chir/src/{unit}.cj"
    lines, rows = source(file)
    hits, reason = coverage.resolve(rows, symbol, {line} if line else set())
    require(reason == "matched" and len(hits) == 1, f"{file} {symbol}: {reason}")
    row = hits[0]
    require(row["has_body"] and row["qualified"] == symbol, str(row))
    start = row["line"]
    raw = "\n".join(lines[start - 1 : row["end_line"]])
    raw = re.sub(r"//[^\n]*|/\*.*?\*/", "", raw, flags=re.DOTALL)
    code = " ".join(raw[raw.index("{") + 1 : raw.rindex("}")].split())
    return Body(file, symbol, start, lines[start - 1].strip()[:85], code)


def relation(op, a, b, signed=False):
    if op == "==":
        return a == b
    if op == "!=":
        return a != b
    if signed or not (z.is_bv(a) or z.is_bv(b)):
        return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]
    return {"<": z.ULT, "<=": z.ULE, ">": z.UGT, ">=": z.UGE}[op](a, b)


def minimum(a, b):
    return z.If(z.ULE(a, b), a, b)


def maximum(a, b):
    return z.If(z.UGE(a, b), a, b)


@cache
def parse(expr):
    expr = re.sub(r"(?<=\d)[ui](?:8|16|32|64)\b", "", expr)
    expr = re.sub(r"!(?!=)", " not ", expr.replace("&&", " and ").replace("||", " or "))
    return ast.parse(expr.strip(), mode="eval").body


def cj(expr, env, signed=False):
    """Lower only the expression subset used below. Field/call leaves need explicit bindings."""

    def lower(n):
        if isinstance(n, ast.Constant):
            return n.value
        if isinstance(n, ast.BoolOp):
            return (z.And if isinstance(n.op, ast.And) else z.Or)(*[lower(v) for v in n.values])
        if isinstance(n, ast.UnaryOp):
            return {ast.Not: z.Not, ast.USub: lambda a: -a}[type(n.op)](lower(n.operand))
        if isinstance(n, ast.Compare) and len(n.ops) == 1:
            op = {ast.Lt: "<", ast.Gt: ">", ast.LtE: "<=", ast.GtE: ">=", ast.Eq: "==", ast.NotEq: "!="}
            return relation(op[type(n.ops[0])], lower(n.left), lower(n.comparators[0]), signed)
        if isinstance(n, ast.BinOp):
            a, b = lower(n.left), lower(n.right)
            return {
                ast.BitOr: lambda: a | b,
                ast.BitAnd: lambda: a & b,
                ast.BitXor: lambda: a ^ b,
                ast.Add: lambda: a + b,
                ast.Sub: lambda: a - b,
                ast.Mult: lambda: a * b,
                ast.LShift: lambda: a << b,
                ast.RShift: lambda: a >> b if signed else z.LShR(a, b),
                ast.Div: lambda: a / b if signed else z.UDiv(a, b),
                ast.Mod: lambda: z.SRem(a, b) if signed else z.URem(a, b),
            }[type(n.op)]()
        if isinstance(n, ast.Call) and ast.unparse(n.func) in ("min", "max"):
            return (minimum if n.func.id == "min" else maximum)(*map(lower, n.args))
        key = ast.unparse(n)
        if key in ("true", "false"):
            return z.BoolVal(key == "true")
        return env[key]

    return lower(parse(expr))


@dataclass
class Case:
    src: Body
    name: str
    claim: str
    mutation: str
    fixed_bad: z.BoolRef
    mutant_bad: z.BoolRef


def check(src, name, claim, mutation, pre, correct, mutated):
    """The same assumptions and specification must admit a witness after mutation."""
    return Case(src, name, claim, mutation, z.And(pre, z.Not(correct)), z.And(pre, z.Not(mutated)))


def solver():
    s = z.Solver()
    s.set(timeout=5000)
    return s
