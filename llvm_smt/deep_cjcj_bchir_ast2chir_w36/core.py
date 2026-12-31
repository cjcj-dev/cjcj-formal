"""Declaration selection, restricted source expression reader, and paired VC runner."""

from paired_smt import FORMAL, source_root, check_z3
from pathlib import Path
from functools import lru_cache
import ast, json, os, re, sys
import z3 as z

HERE = Path(__file__).resolve().parent
SUITE = "deep_cjcj_bchir_ast2chir_w36"
ROOT = source_root("cjcj")
sys.dont_write_bytecode = True
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import symbol_coverage as sc

VM = "bchir/BCHIRInterpreter"
BC = "bchir/BCHIR"
LK = "bchir/BCHIRLinker"
EM = "bchir/ChirArena2BCHIR"
ST = "bchir/InterpreterStack"
ENV = "bchir/InterpreterEnv"
IV = "bchir/InterpreterValue"
UT = "bchir/InterpreterValueUtils"
CE = "opt/ArenaConstEval"
CL = "opt/ArenaClosureConversion"
CO = "translate/TranslatorCondition"
LO = "translate/TranslatorLoop"
MA = "translate/TranslatorMatch"
EX = "translate/TranslatorException"


@lru_cache(None)
def source(file):
    return (ROOT / "packages/chir/src" / (file + ".cj")).read_text()


@lru_cache(None)
def symbols(file):
    return sc.extract_symbols(source(file), native=False)


def grab(pattern, s, group=1):
    m = re.search(pattern, s)
    if not m:
        raise ValueError(f"missing {pattern!r} in {s[:110]}")
    return m.group(group)


def require(s, *tokens):
    """Ordered path skeleton. Refuse to interpret unrecognized CFGs."""
    pos = 0
    for t in tokens:
        if t not in s[pos:]:
            raise ValueError(f"expected {t!r} in {s[pos:pos+150]}")
        pos = s.index(t, pos) + len(t)


class Body(str):
    def __new__(cls, file, name, signature=""):
        (row,) = [
            r
            for r in symbols(file)
            if (r["name"] == name or r["qualified"] == name) and signature in r["signature"] and r["has_body"]
        ]
        lines = source(file).splitlines()[row["line"] - 1 : row["end_line"]]
        code = re.sub(r"//[^\n]*", "", "\n".join(lines))
        self = super().__new__(cls, " ".join(code.split()))
        self.anchor = dict(
            repo="cjcj",
            file=f"packages/chir/src/{file}.cj",
            line=row["line"],
            symbol=row["qualified"],
            pattern=lines[0].strip()[:85],
        )
        self.lines = lines
        return self


def calc(text, **env):
    """Evaluate only these source operators, always on supplied symbolic values."""
    text = re.sub(r"(?<=\d)(u|i)(8|16|32|64)\b", "", text)
    text = text.replace("&&", " and ").replace("||", " or ")
    text = re.sub("!(?!=)", " not ", text).strip()

    def visit(n):
        if isinstance(n, ast.Name):
            return env[n.id]
        if isinstance(n, ast.Constant) and type(n.value) == int:
            return n.value
        if isinstance(n, ast.UnaryOp):
            v = visit(n.operand)
            return {ast.Not: z.Not, ast.USub: lambda a: -a}[type(n.op)](v)
        if isinstance(n, ast.BoolOp):
            return (z.And if isinstance(n.op, ast.And) else z.Or)(*[visit(a) for a in n.values])
        if isinstance(n, ast.Compare):
            (op,) = n.ops
            (rhs,) = n.comparators
        else:
            op, rhs = n.op, n.right
        a, b = visit(n.left), visit(rhs)
        return {
            ast.Add: lambda: a + b,
            ast.Sub: lambda: a - b,
            ast.Mult: lambda: a * b,
            ast.Lt: lambda: a < b,
            ast.LtE: lambda: a <= b,
            ast.Gt: lambda: a > b,
            ast.GtE: lambda: a >= b,
            ast.Eq: lambda: a == b,
            ast.NotEq: lambda: a != b,
            ast.BitAnd: lambda: a & b,
            ast.BitOr: lambda: a | b,
            ast.BitXor: lambda: a ^ b,
            ast.LShift: lambda: a << b,
            ast.RShift: lambda: a >> b,
        }[type(op)]()

    return visit(ast.parse(text, mode="eval").body)


def bit(b):
    return z.If(b, 1, 0)


def choose(i, items, default=-1):
    out = default
    for j, v in reversed(list(enumerate(items))):
        out = z.If(i == j, v, out)
    return out


class Checks:
    def __init__(self):
        self.rows = {}
        self.solver = z.Solver()
        self.solver.set(timeout=5000)

    def check(self, b, name, domain, actual, reference, mutant, summary, change):
        if name in self.rows or not re.fullmatch("[a-z0-9_]+", name):
            raise ValueError(name)
        self.rows[name] = dict(model=name, **b.anchor)
        s = self.solver
        s.push()
        s.add(*domain)
        for label, impl, want, desc in [("fixed", actual, z.unsat, summary), ("neg", mutant, z.sat, change)]:
            s.push()
            if isinstance(impl, (list, tuple)):
                if len(impl) != len(reference):
                    raise ValueError(name)
                diff = z.Or(*[a != r for a, r in zip(impl, reference)])
            else:
                diff = impl != reference
            s.add(diff)
            result = check_z3(s)
            if result != want:
                detail = (
                    s.model()
                    if result == z.sat
                    else s.reason_unknown() if result == z.unknown else "surviving mutant"
                )
                raise RuntimeError(f"{name}/{label} {result} {detail}")
            print(f"[PASS] {name}/{label}: z3 {str(result).upper()} ({desc})")
            s.pop()
        s.pop()

    def manifest(self):
        return dict(suite=SUITE, repo="cjcj", anchors=list(self.rows.values()))
