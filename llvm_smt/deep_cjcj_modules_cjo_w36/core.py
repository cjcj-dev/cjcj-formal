"""Shared source extraction, restricted Cangjie expression translation and VC runner."""

from paired_smt import FORMAL, source_root, check_z3
import sys

sys.dont_write_bytecode = True
import os, re, operator
from pathlib import Path
from functools import lru_cache
import z3 as z

HERE = Path(__file__).resolve().parent
ROOT = source_root("cjcj")
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import symbol_coverage as coverage

SUITE = "deep_cjcj_modules_cjo_w36"
MOD, FB, CH, SEM = ("packages/" + s + "/src/" for s in ("modules", "flatbuffers", "chir", "sema"))
CH += "ser/"
READ, SCHEMA = MOD + "ModuleFormatReadBindings", MOD + "ModuleFormatSchema"
RT, BUILD, CJO = FB + "FlatBufferRuntime", FB + "FlatBufferBuilder", FB + "CjoVerifier"
ENC, DEC = CH + "ChirArenaSerializer", CH + "ChirArenaDeserializer"


def norm(s):
    return " ".join(re.sub(r"//[^\n]*", "", s).split())


@lru_cache(None)
def source(path):
    return (ROOT / (path + ".cj")).read_text()


class Function:
    def __init__(self, path, row, lines):
        self.path = path
        self.name = row["qualified"]
        self.line = row["line"]
        self.test_only = self.line > 1 and "@When[test]" in lines[self.line - 2]
        self.sig = row["signature"]
        self.pattern = lines[self.line - 1].strip()[:80]
        raw = "\n".join(lines[self.line - 1 : row["end_line"]])
        self.body = norm(raw[raw.index("{") + 1 : raw.rindex("}")])

    def __repr__(self):
        return f"{self.path}.cj:{self.line} {self.name}"

    def need(self, *chunks):
        start = 0
        for chunk in chunks:
            i = self.body.find(norm(chunk), start)
            if i < 0:
                raise ValueError(f"{self} missing ordered fragment {chunk!r}")
            start = i + len(norm(chunk))
        return self

    def capture(self, rx):
        m = re.search(rx, self.body)
        if not m:
            raise ValueError(f"{self} missing /{rx}/")
        return m[1]

    def num(self, rx):
        return int(self.capture(rx))

    def guard(self, marker, atoms, terminator=") {"):
        self.need(marker)
        s = self.body.split(marker, 1)[1].split(terminator, 1)[0]
        return translate(s, atoms)


@lru_cache(None)
def functions(path):
    s = source(path)
    lines = s.splitlines()
    return [Function(path, r, lines) for r in coverage.extract_symbols(s, native=False) if r["has_body"]]


def fn(path, name, sig=""):
    rows = [f for f in functions(path) if (f.name == name or f.name.endswith("." + name)) and sig in f.sig]
    if len(rows) != 1:
        raise ValueError((path, name, sig, rows))
    return rows[0]


def constants(path):
    return {k: int(v.replace("_", "")) for k, v in re.findall(r"const (\w+): \w+ = ([\d_]+)", source(path))}


# Only translate a closed expression grammar. Calls/attributes are explicitly
# bound to their abstract results by the caller. Fail closed on leftover tokens.
ops = {
    "||": z.Or,
    "&&": z.And,
    "==": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    ">": operator.gt,
    "<=": operator.le,
    ">=": operator.ge,
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
}
prec = {"||": 1, "&&": 2, "==": 3, "!=": 3, "<": 3, ">": 3, "<=": 3, ">=": 3, "+": 4, "-": 4, "*": 5}


def translate(expr, atoms):
    vals = {}
    s = expr
    for i, k in enumerate(sorted(atoms, key=len, reverse=True)):
        v = "§" + str(i) + "§"
        s = s.replace(k, v)
        vals[v] = atoms[k]
    ts = re.findall(r"§\d+§|\d+[ui]\d+|\d+|&&|\|\||!=|==|<=|>=|\S", s)

    def parse(p):
        t = ts.pop(0)
        if t == "(":
            a = parse(0)
            if ts.pop(0) != ")":
                raise ValueError(expr)
        elif t == "!":
            a = z.Not(parse(6))
        elif t in vals:
            a = vals[t]
        elif t[0].isdigit():
            a = int(re.match(r"\d+", t)[0])
        else:
            raise ValueError((expr, s, t))
        while ts and prec.get(ts[0], -1) >= p:
            op = ts.pop(0)
            a = ops[op](a, parse(prec[op] + 1))
        return a

    out = parse(0)
    if ts:
        raise ValueError((expr, ts))
    return out


def bv(n, w=32):
    return z.BitVec(n, w)


def val(n, w=32):
    return z.BitVecVal(n, w)


def wide(x):
    return z.ZeroExt(64 - x.size(), x)


def lookup(x, pairs, default):
    for k, v in reversed(list(pairs)):
        default = z.If(x == k, v, default)
    return default


anchors = []
models = set()
solver = z.Solver()
solver.set(timeout=5000)


def check(formula, expected, label, show=()):
    solver.push()
    try:
        solver.add(formula)
        status = check_z3(solver)
        if status != expected:
            detail = (
                solver.model() if status == z.sat else solver.reason_unknown() if status == z.unknown else ""
            )
            raise RuntimeError(f"{label}: expected {expected}, got {status} {detail}")
        if show:
            return [str(solver.model().eval(x, model_completion=True)) for x in show]
    finally:
        solver.pop()


def prove(f, key, summary, mutation, pre, violation):
    """The same precondition and oracle apply to the source and mutated terms."""
    if key in models or not re.fullmatch("[a-zA-Z0-9_]+", key):
        raise ValueError(key)
    models.add(key)
    anchors.append(
        dict(model=key, repo="cjcj", file=f.path + ".cj", line=f.line, symbol=f.name, pattern=f.pattern)
    )
    for mutant, expected, kind, desc in [(False, z.unsat, "fixed", summary), (True, z.sat, "neg", mutation)]:
        bad = violation(mutant)
        if not z.is_bool(bad):
            raise TypeError((key, bad))
        check(z.And(pre, bad), expected, key + "/" + kind)
        print(f"[PASS] {key}/{kind}: z3 {str(expected).upper()} ({desc})")


def manifest():
    return dict(suite=SUITE, repo="cjcj", anchors=anchors)
