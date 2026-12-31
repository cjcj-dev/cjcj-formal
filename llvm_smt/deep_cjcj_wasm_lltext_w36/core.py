"""Read-only declaration lookup and paired counterexample queries."""

from paired_smt import FORMAL, source_root, check_z3
import json
import os
import re
import sys
from functools import lru_cache
from pathlib import Path

import z3 as z

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SUITE = "deep_cjcj_wasm_lltext_w36"
ROOT = source_root("cjcj")
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import symbol_coverage as coverage


@lru_cache(None)
def source(unit):
    pkg = "wasmemit" if unit in ("WasmBinary", "WasmRuntimeHelpers", "ChirToWasm") else "lltext"
    path = f"packages/{pkg}/src/{unit}.cj"
    raw = (ROOT / path).read_text()
    return path, raw, coverage.extract_symbols(raw, native=False)


@lru_cache(None)
def decl(ref):
    unit, qname = ref.split(":", 1)
    path, raw, rows = source(unit)
    qname, _, overload = qname.partition("#")
    matches = [r for r in rows if r["qualified"] == qname and overload in r["signature"]]
    (row,) = matches
    if not row["has_body"]:
        raise ValueError(ref)
    lines = raw.splitlines()[row["line"] - 1 : row["end_line"]]
    return dict(
        repo="cjcj", file=path, line=row["line"], symbol=qname, pattern=lines[0].strip()[:88]
    ), re.sub(r"//[^\n]*", "", "\n".join(lines))


def body(ref):
    return decl(ref)[1]


def need(text, *pieces):
    for part in pieces:
        if part not in text:
            raise ValueError(f"Expected {part!r} in {text[:100]}")


def groups(rx, text):
    m = re.search(rx, text, re.S)
    if not m:
        raise ValueError(f"Cannot extract {rx!r} in {text[:100]}")
    return m.groups()


def num(rx, text):
    (s,) = groups(rx, text)
    return int(s, 0)


def bv(n, w=32):
    return z.BitVecVal(n, w)


def select(items, i, default):
    out = default
    for k, val in reversed(list(enumerate(items))):
        out = z.If(i == k, val, out)
    return out


def cmp(a, op, b):
    return {
        "==": lambda: a == b,
        "!=": lambda: a != b,
        "<": lambda: z.ULT(a, b),
        ">": lambda: z.UGT(a, b),
        "<=": lambda: z.ULE(a, b),
        ">=": lambda: z.UGE(a, b),
    }[op]()


manifest = dict(suite=SUITE, repo="cjcj", anchors=[])
ids = set()


def check(ref, name, summary, mutation, bad):
    """bad(False) and bad(True) describe violations of the same specification."""
    if name in ids or not re.fullmatch(r"\w+", name):
        raise ValueError(name)
    ids.add(name)
    solver = z.Solver()
    solver.set(timeout=5000)
    manifest["anchors"].append(dict(model=name, **decl(ref)[0]))
    for mut, label, expected, explanation in [
        (False, "fixed", z.unsat, summary),
        (True, "neg", z.sat, mutation),
    ]:
        query = bad(mut)
        if not z.is_bool(query):
            raise TypeError(name)
        solver.push()
        solver.add(z.simplify(query, mul2concat=True))
        result = check_z3(solver)
        if result != expected:
            detail = solver.model() if result == z.sat else solver.reason_unknown()
            raise RuntimeError(f"{name}/{label} got {result} {detail}\n{query}")
        solver.pop()
        print(f"[PASS] {name}/{label}: z3 {str(result).upper()} ({explanation})")


def verify_sources():
    """Pin unmodeled surrounding control flow as well as parsed expressions."""
    import hashlib

    for path, expected in json.loads((HERE / "sources.json").read_text()).items():
        if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Source changed, review extraction before replay: {path}")
