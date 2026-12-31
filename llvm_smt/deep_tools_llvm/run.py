#!/usr/bin/env python3
"""Wave 34 deep_tools_llvm: source-driven Z3 proofs + mutants."""
import importlib.util
import json
import multiprocessing as mp
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import z3  # noqa: E402
from vc import Ctx, P, body_norm  # noqa: E402

SUITE = "deep_tools_llvm"
ROOTS = {"cjcj-tools": Path(os.environ.get("TOOLS_ROOT", Path(__file__).resolve().parents[3] / "cjcj-tools")),
         "cjcj-llvm": Path(os.environ.get("LLVM_ROOT", Path(__file__).resolve().parents[3] / "cjcj-llvm"))}
ENGINE = Path(os.environ.get("SYMBOL_COVERAGE", str(Path(__file__).resolve().parents[2] / "engines/symbol_coverage_engine/symbol_coverage.py")))
TIMEOUT = 5000


def engine():
    spec = importlib.util.spec_from_file_location("symbol_coverage", ENGINE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def all_models():
    from models_tools import MODELS as t
    from models_llvm import MODELS as l
    return t + l


def find(m, anchors):
    a = anchors[m["id"]]
    assert (a["repo"], a["file"], a["symbol"]) == (m["repo"], m["file"], m["sym"]), m["id"]
    return a


class E:
    def __init__(self, parts, x):
        self.t, self.x = parts, x

    def raw(self, k):
        return P(self.t[k], self.x)

    def b(self, k):
        p = self.raw(k)
        return p.b_(p.all())

    def i(self, k):
        p = self.raw(k)
        return p.i_(p.all())

    def on(self, k, var, val):
        return z3.substitute(self.b(k), (self.x.v(var), val))


def solve(spec, parts, kw):
    x = Ctx(kw.get("unsigned", False), kw.get("bools", ()))
    pre, post = spec(E(parts, x), x)
    s = z3.Solver()
    s.set("timeout", TIMEOUT)
    s.add(pre)
    if s.check() != z3.sat:
        raise ValueError("could not establish a feasible precondition")
    s.add(z3.Not(post))
    r = s.check()
    ce = ""
    if r == z3.sat:
        mdl = s.model()
        ce = ", ".join(sorted(f"{d.name()}={mdl[d].as_signed_long() if z3.is_bv(mdl[d]) else mdl[d]}" for d in mdl.decls()))
    return str(r), ce


def body_of(sc, cache, m, line):
    p = ROOTS[m["repo"]] / m["file"]
    if p not in cache:
        src = p.read_text(encoding="utf-8-sig")
        cache[p] = src.split("\n"), sc.extract_symbols(src, p.suffix != ".cj")
    lines, syms = cache[p]
    hits, status = sc.resolve(syms, m["sym"], {line})
    if status != "matched" or len(hits) != 1 or not hits[0]["has_body"] or hits[0]["qualified"] != m["sym"]:
        raise ValueError(f"{m['id']}: declaration moved or ambiguous ({status})")
    bindings = []
    for name in m.get("bindings", ()):
        declaration, = [row for row in lines[:line - 1] if row.startswith(f"let {name} = ")]
        bindings.append(declaration)
    return body_norm("\n".join(bindings + lines[line - 1:hits[0]["end_line"]]))


def work(job):
    m = {q["id"]: q for q in all_models()}[job[0]]
    kw = {k: m[k] for k in ("unsigned", "bools") if k in m}
    try:
        parts = m["parts"](job[1])
        k, old, new = m["mut"]
        if old not in parts[k]:
            raise ValueError(f"mutation site {old!r} missing in {parts[k]!r}")
        fixed, ce = solve(m["spec"], parts, kw)
        neg, _ = solve(m["spec"], parts | {k: parts[k].replace(old, new, 1)}, kw)
        return m["id"], fixed, neg, m["note"], f"`{old}` -> `{new}`", ce
    except Exception as e:  # source drift is a hard failure, reported by main
        return m["id"], "error", "error", f"{type(e).__name__}: {e}", "", ""


def main():
    t0 = time.monotonic()
    sc = engine()
    entries = json.loads((HERE / "anchors.json").read_text())["anchors"]
    anchors = {a["model"]: a for a in entries}
    cache, jobs = {}, []
    models = all_models()
    if {m["id"] for m in models} != set(anchors) or not len(models) == len(anchors) == len(entries):
        raise ValueError("anchors/models differ or contain duplicates")
    for m in models:
        jobs.append((m["id"], body_of(sc, cache, m, find(m, anchors)["line"])))
    with mp.Pool(min(16, os.cpu_count() or 4)) as pool:
        res = pool.map(work, jobs, chunksize=1)
    ok_p = ok_n = 0
    for mid, f, n, note, mut, ce in res:
        ok_p += f == "unsat"
        ok_n += n == "sat"
        print(f"[PASS] {mid}/fixed: z3 UNSAT ({note})" if f == "unsat" else f"[FAIL] {mid}/fixed: z3 {f} ({note}) {ce}")
        print(f"[PASS] {mid}/neg: z3 SAT ({mut})" if n == "sat" else f"[FAIL] {mid}/neg: z3 {n} ({mut})")
    bad = 0
    try:
        from defects import check
        bad = check(sc, ROOTS)
    except ImportError as e:
        if e.name != "defects":
            raise
    wall = time.monotonic() - t0
    good = ok_p == ok_n == len(models) and not bad
    print(f"{'PASS' if good else 'FAIL'} {SUITE}: {ok_p} proofs UNSAT, {ok_n} negative controls caught ({wall:.2f}s)")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
