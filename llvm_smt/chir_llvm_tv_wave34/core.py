"""Read-only declaration extraction, checked source slices and relational VCs."""

import hashlib
import importlib.util
import json
import os
import re
import sys
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import z3 as z

HERE = Path(__file__).resolve().parent
SUITE = "chir_llvm_tv_wave34"
ROOT = Path(os.getenv("CJCJ_ROOT", Path(__file__).resolve().parents[3] / "cjcj"))
FORMAL = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True


def external(name, path):
    spec = importlib.util.spec_from_file_location(name, FORMAL / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


coverage = external("symbol_coverage", "engines/symbol_coverage_engine/symbol_coverage.py")
OPT = "packages/chir/src/opt/"
CG = "packages/codegen/src/"
WASM = "packages/wasmemit/src/ChirToWasm.cj"
LL = "packages/lltext/src/Layout.cj"
LIB = "llvm_passes/lib/"
SC = LIB + "Transforms/Scalar/"
CAST = CG + "TypeCastImpl.cj"
ARITH = CG + "ArithmeticOpImpl.cj"
OV = CG + "OverflowDispatcher.cj"
LAY = CG + "ArenaCGTypeLayouts.cj"
locks = {}


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def capture(src, pattern):
    m = re.search(pattern, src)
    require(m, f"unsupported source fragment, expected {pattern} in {src[:110]}")
    return m[1] if len(m.groups()) == 1 else m.groups()


def need(src, *patterns):
    for p in patterns:
        require(p in src, f"missing {p!r} in {src[:100]}")


@cache
def source(file):
    return (ROOT / file).read_text(encoding="utf8")


@cache
def inventory(file):
    return coverage.extract_symbols(source(file), native=file.endswith(".cpp"))


def clean(raw):
    return " ".join(re.sub(r"//[^\n]*|/\*.*?\*/", " ", raw, flags=re.DOTALL).split())


@dataclass
class Body:
    file: str
    row: dict
    code: str

    def anchor(self, name):
        line = self.row["line"]
        decl = source(self.file).splitlines()[line - 1].strip()
        return {
            "model": name,
            "repo": "cjcj",
            "file": self.file,
            "line": line,
            "symbol": self.row["qualified"],
            "pattern": decl.partition("(")[0] + "(",
        }


@cache
def body(file, name, signature_part=""):
    rows = [
        s
        for s in inventory(file)
        if name in (s["qualified"], s["name"]) and s["has_body"] and signature_part in s["signature"]
    ]
    require(len(rows) == 1, (file, name, [r["qualified"] for r in rows]))
    row = rows[0]
    raw = "\n".join(source(file).splitlines()[row["line"] - 1 : row["end_line"]])
    code = clean(raw)
    # Also pin control flow surrounding the translated expressions (including helpers).
    locks[file + "#" + row["qualified"] + signature_part] = hashlib.sha256(code.encode()).hexdigest()
    return Body(file, row, code)


@dataclass
class Case:
    anchor: dict
    pre: tuple
    fixed: object
    neg: object
    summary: str
    mutation: str
    guard: object = None


cases = []


def check(site, name, reference, lowered, mutant, summary, mutation, *pre):
    """Encode difference in an observable (value, outcome or branch)."""
    cases.append(
        Case(site.anchor(name), pre, reference != lowered, reference != mutant, summary, mutation)
    )


def refinement(site, name, allowed, guard, mutant, summary, mutation, *pre):
    # Guarded replacement: a false guard runs the original code unchanged.
    cases.append(
        Case(
            site.anchor(name),
            pre,
            z.And(guard, z.Not(allowed)),
            z.And(mutant, z.Not(allowed)),
            summary,
            mutation,
            guard,
        )
    )


def validate(write=False):
    manifest = {"suite": SUITE, "repo": "cjcj", "anchors": [c.anchor for c in cases]}
    require(
        len(cases) >= 120 and len({c.anchor["model"] for c in cases}) == len(cases),
        f"count or uniqueness error ({len(cases)})",
    )
    formulas = {(c.fixed.get_id(), *(p.get_id() for p in c.pre)) for c in cases}
    require(len(formulas) == len(cases), "duplicate fixed query and preconditions")
    for a in manifest["anchors"]:
        rows, status = coverage.resolve(inventory(a["file"]), a["symbol"], {a["line"]})
        require(
            status == "matched"
            and len(rows) == 1
            and rows[0]["has_body"]
            and rows[0]["qualified"] == a["symbol"]
            and a["pattern"] in source(a["file"]).splitlines()[a["line"] - 1],
            (a, status),
        )
    for filename, data in [("anchors.json", manifest), ("bodies.json", dict(sorted(locks.items())))]:
        path = HERE / filename
        if write:
            path.write_text(json.dumps(data, indent=2) + "\n")
        require(json.loads(path.read_text()) == data, f"{path} differs from extracted source")


def bv(n, w):
    return z.BitVecVal(n, w)


def low(x, width):
    return z.Extract(width - 1, 0, x)


def extend(x, width, signed=False):
    return (z.SignExt if signed else z.ZeroExt)(width - x.size(), x)


def bounds(w, signed):
    return (-(1 << (w - 1)), (1 << (w - 1)) - 1) if signed else (0, (1 << w) - 1)


def cmp(op, a, b):
    return {
        "ULT": z.ULT,
        "ULE": z.ULE,
        "UGT": z.UGT,
        "UGE": z.UGE,
        "SLT": lambda x, y: x < y,
        "SGT": lambda x, y: x > y,
        "SGE": lambda x, y: x >= y,
        "SLE": lambda x, y: x <= y,
        "EQ": lambda x, y: x == y,
        "NE": lambda x, y: x != y,
    }[op](a, b)


def outcome(trap, value):
    return z.If(trap, bv(1 << value.size(), value.size() + 1), extend(value, value.size() + 1))
