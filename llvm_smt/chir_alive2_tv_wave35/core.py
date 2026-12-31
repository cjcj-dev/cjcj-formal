"""Source spans and construction of counterexample queries."""

import hashlib
import operator
import os
import re
import sys
from functools import lru_cache
from pathlib import Path

import z3 as z

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
NAME = "chir_alive2_tv_wave35"
ROOT = Path(os.environ.get("CJCJ_ROOT", "/root/cj_build/wt_010_int_cjcj"))
FORMAL = HERE.parents[1]
sys.path[:0] = [str(FORMAL / "engines/symbol_coverage_engine"), str(FORMAL / "scripts")]
import symbol_coverage as sc


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


@lru_cache(None)
def source(rel):
    raw = (ROOT / rel).read_text(encoding="utf-8-sig")
    return raw.splitlines(), sc.extract_symbols(raw, native=False)


spans = {}


@lru_cache(None)
def fn(file, name):
    pkg, tail = file.split("/", 1)
    rel = f"packages/{pkg}/src/{tail}.cj"
    lines, rows = source(rel)
    hits = [r for r in rows if name in (r["name"], r["qualified"]) and r["has_body"]]
    require(len(hits) == 1, (file, name, len(hits)))
    r = hits[0]
    line = r["line"]
    body = "\n".join(lines[line - 1 : r["end_line"]])
    anchor = {
        "repo": "cjcj",
        "file": rel,
        "line": line,
        "symbol": r["qualified"],
        "pattern": lines[line - 1].strip().split("(")[0] + "(",
    }
    require(anchor["pattern"] in lines[line - 1], anchor)
    spans[f"{rel}:{line}"] = {
        "symbol": r["qualified"],
        "end": r["end_line"],
        "sha256": hashlib.sha256(body.encode()).hexdigest(),
    }
    return anchor, re.sub(r"//[^\n]*", "", body)


def grab(rx, s):
    m = re.search(rx, s, re.DOTALL)
    require(m, (rx, s[:140]))
    return m.group(1) if len(m.groups()) == 1 else m.groups()


def need(s, *pieces):
    for piece in pieces:
        require(piece in s, (piece, s[:110]))


def arm(text, key):
    for labels, expr in re.findall(r"\bcase\s+(.*?)\s*=>\s*(.*?)(?=\bcase\s+|\Z)", text, re.DOTALL):
        if key in [x.strip().split(".")[-1] for x in labels.split("|")]:
            return expr.strip()
    raise ValueError((key, text[:100]))


def number(s):
    return (
        {"Int64.Min": -(1 << 63), "Int64.Max": (1 << 63) - 1, "UInt64.Max": (1 << 64) - 1}[s]
        if "." in s
        else int(s.split("u")[0], 0)
    )


def limits(n, sg):
    return (-(1 << (n - 1)), (1 << (n - 1)) - 1) if sg else (0, (1 << n) - 1)


B = z.BitVecVal


def resize(x, n, sg=False):
    d = n - x.size()
    if d == 0:
        return x
    if d < 0:
        return z.Extract(n - 1, 0, x)
    return (z.SignExt if sg else z.ZeroExt)(d, x)


def op(k, x, y):
    return {
        "ADD": operator.add,
        "SUB": operator.sub,
        "MUL": operator.mul,
        "SDIV": operator.truediv,
        "UDIV": z.UDiv,
        "SREM": z.SRem,
        "UREM": z.URem,
        "SHL": operator.lshift,
        "ASHR": operator.rshift,
        "LSHR": z.LShR,
        "AND": operator.and_,
        "OR": operator.or_,
        "XOR": operator.xor,
        "SLT": operator.lt,
        "SGT": operator.gt,
        "SGE": operator.ge,
        "SLE": operator.le,
        "ULT": z.ULT,
        "UGT": z.UGT,
        "UGE": z.UGE,
        "ULE": z.ULE,
        "EQ": operator.eq,
        "NE": operator.ne,
    }[k.upper()](x, y)


def clamp(v, n, sg):
    lo, hi = limits(n, sg)
    return z.If(v < lo, B(lo, n), z.If(v > hi, B(hi, n), resize(v, n)))


def diff(a, b):
    if isinstance(a, tuple):
        require(len(a) == len(b), "outcome arity")
        return z.Or(*[diff(x, y) for x, y in zip(a, b)])
    return a != b


models = {}
findings = {}


def check(key, src, summary, mutation, fixed, neg):
    require(key not in models and re.fullmatch(r"\w+", key), key)
    require(z.is_bool(fixed) and z.is_bool(neg) and not fixed.eq(neg), key)
    models[key] = (dict(model=key, **src[0]), summary, mutation, fixed, neg)


def eq(key, src, summary, mutation, actual, ref, mut, guard=None, *, witness=None):
    def vc(a):
        d = diff(a, ref)
        return d if guard is None else z.And(guard, d)

    # A known input can speed SAT search, never restrict the positive domain.
    neg = vc(mut)
    check(key, src, summary, mutation, vc(actual), neg if witness is None else z.And(witness, neg))


def finding(key, condition, **values):
    require(key not in findings, key)
    findings[key] = z.And(condition, *[z.Const(k, v.sort()) == v for k, v in values.items()])


OV = "chir/OverflowChecking"
RA = "chir/opt/ArenaRangeAnalysis"
CA = "chir/opt/ArenaConstAnalysis"
BC = "chir/bchir/BCHIRInterpreter"
OD = "codegen/OverflowDispatcher"
IR = "codegen/IRBuilderArithmetic"
TC = "codegen/TypeCastImpl"
AO = "codegen/ArithmeticOpImpl"
CL = "codegen/ArenaCGTypeLayouts"
WA = "wasmemit/ChirToWasm"
LL = "lltext/Layout"
WIDTHS = (8, 16, 32, 64)
TARGETS = {"x86_64": 64, "aarch64": 64, "wasm32-js": 32, "wasm32-wasi": 32}


def kind(sg, n):
    return "TYPE_" + ("" if sg else "U") + "INT" + str(n)


def typename(sg, n):
    return ("Int" if sg else "UInt") + str(n)


def llvm_width(sg, n, arch=None):
    a = arm(fn(CL, "PrimitiveLLVMLayout")[1], kind(sg, n))
    if arch:
        tag = "WASM32" if arch.startswith("wasm") else arch.upper()
        a = grab(r"ArchType\." + tag + r"\b[^{}]+\{([^}]+)", a)
    return int(grab(r"LLVMInt(\d+)TypeInContext", a))


def native_widths():
    for sg in (True, False):
        src = fn(OV, "SignedWidth" if sg else "UnsignedWidth")
        lab = kind(sg, "_NATIVE")
        for target, n in TARGETS.items():
            a = arm(src[1], lab)
            small, large = map(int, grab(r"if \(is32BitPointer\) \{ (\d+) \} else \{ (\d+) \}", a))
            w = small if n == 32 else large
            l = llvm_width(sg, "_NATIVE", target)
            t = arm(fn(CA, "IntegerWidth")[1], lab)
            p, q = map(int, grab(r"\{ (\d+)u64 \} else \{ (\d+)u64 \}", t))
            vals = [w, l, p if n == 32 else q]
            if n == 32:
                vals.append(int(arm(fn(WA, "intBitWidth")[1], lab)))
            require(all(v == n for v in vals), (target, lab, vals))
