#!/usr/bin/env python3
"""Wave 36: source-driven VCs for the cjcj symbols that were still at L0/L1. See FINDINGS.md."""
from paired_smt import source_root, check_z3
import json
import os
import sys
import time
from collections import Counter
from multiprocessing import Pool

T0 = time.time()
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import z3
import front, invariants, mutate, props, sem

SUITE = "deep_cjcj_sema_macro_w36"
ROOT = source_root("cjcj")
ROWS = json.load(open(os.path.join(HERE, "contracts.json")))
EXTRA = json.load(open(os.path.join(HERE, "extra_rows.json")))  # invariant targets that were already at L2
BY = {(r["qualified"], r["line"]): r for r in ROWS + EXTRA}
LIMIT = 90
FILES = {}


def source(path):
    if path not in FILES:
        FILES[path] = front.File(open(os.path.join(ROOT, path), encoding="utf-8").read())
    return FILES[path]


def contract(r):
    """Live source against its frozen path table, then the AST mutants of the live source."""
    fn = source(r["file"]).function(r)
    frozen = (sem.lower([tuple(t) for t in r["terms"]]), r["units"])
    k, _, where = sem.compare(frozen, sem.merged(fn))
    if k != z3.unsat:
        return [(r["model"], "fixed", False, f"{k} {where}")], 1, 0, 0, []
    first, tried, killed, survivors = None, 0, 0, []
    for decision, line, what, m in mutate.mutants(fn):
        if not decision and first:
            break
        q = sem.compare(frozen, sem.merged(m))[0]
        tried += decision
        killed += decision and q == z3.sat
        if q == z3.sat:
            first = first or f"line {line}: {what}"
        elif decision:
            survivors.append(f"{r['file']}:{line} {what} ({q})")
    n = sum(map(len, r["units"].values()))
    text = f"{r['class']}, {n} paths"
    return [(r["model"], "fixed", True, text), (r["model"], "neg", bool(first), first or "no mutant caught")], n, tried, killed, survivors


def claim(inv, text=None):
    r = BY[inv.qualified, inv.line]
    terms, units = sem.merged(source(r["file"]).function(r, text))
    s = z3.Solver()
    s.set("timeout", 5000)
    s.add(z3.Not(inv.spec(props.Unit(terms, units[inv.unit]))))
    return check_z3(s), s


def invariant(i):
    inv = invariants.ALL[i]
    r = BY[inv.qualified, inv.line]
    f = source(r["file"])
    text = f.src[f.offset(r["line"], r["column"]) :]
    k = claim(inv)[0]
    out = [("inv_" + inv.id, "fixed", k == z3.unsat, inv.says if k == z3.unsat else f"{k}: {inv.says}")]
    if inv.old not in text:
        return out + [("inv_" + inv.id, "neg", False, f"mutation site not found: {inv.old}")], 1, 0, 0, []
    q = claim(inv, text.replace(inv.old, inv.new, 1))[0]
    return out + [("inv_" + inv.id, "neg", q == z3.sat, f"{inv.old!r} -> {inv.new!r}" + ("" if q == z3.sat else f" gave {q}"))], 1, 0, 0, []


def job(j):
    kind, x = j
    try:
        return kind, (contract(ROWS[x]) if kind == "vc" else invariant(x))
    except Exception as e:
        name = ROWS[x]["model"] if kind == "vc" else "inv_" + invariants.ALL[x].id
        return kind, ([(name, "fixed", False, f"{type(e).__name__}: {e}")], 0, 0, 0, [])


def main():
    order = sorted(range(len(ROWS)), key=lambda i: -ROWS[i]["branches"])
    jobs = [("vc", i) for i in order] + [("inv", i) for i in range(len(invariants.ALL))]
    with Pool(min(32, os.cpu_count() or 1)) as p:
        results = p.map(job, jobs, chunksize=1)
    vcs = tried = killed = 0
    good, bad, survivors = Counter(), [], []
    for kind, (lines, n, t, k, s) in results:
        vcs, tried, killed, survivors = vcs + n, tried + t, killed + k, survivors + s
        for model, side, ok, text in lines:
            if ok:
                good[kind, side] += 1
                print(f"[PASS] {model}/{side}: z3 {'UNSAT' if side == 'fixed' else 'SAT'} ({' '.join(text.split())[:LIMIT]})")
            else:
                bad.append(model)
                print(f"[FAIL] {model}/{side}: {' '.join(text.split())[:300]}")
    failed = set(bad)
    ok = Counter(r["class"] for r in ROWS if r["model"] not in failed)
    done = sum(ok.values())
    total = json.load(open(os.path.join(HERE, "scope.json")))["bodied_l0_l1"]
    print(f"coverage: {done}/{total} bodied L0/L1 symbols ({100 * done / total:.1f}%), {done - ok['noop']} ({100 * (done - ok['noop']) / total:.1f}%) without empty bodies; {dict(ok)}")
    expected = [a["model"] for a in json.load(open(os.path.join(HERE, "anchors.json")))["anchors"]]
    actual = [model for _, (lines, *_) in results for model, side, _, _ in lines if side == "fixed"]
    if sorted(actual) != sorted(expected):
        raise ValueError("model manifest drift")
    print(f"decision mutants: {killed}/{tried} caught; survivors:")
    for s in survivors:
        print("  " + s)
    n, m = good["vc", "fixed"] + good["inv", "fixed"], good["vc", "neg"] + good["inv", "neg"]
    wall = time.time() - T0
    print(f"handcrafted invariants: {good['inv', 'fixed']} UNSAT, {good['inv', 'neg']} negative controls")
    if bad or done < 0.8 * total:
        print(f"FAIL {SUITE}: {len(failed)} failed models ({wall:.1f}s)")
        return 1
    print(f"PASS {SUITE}: {n} proofs UNSAT, {m} negative controls caught ({wall:.1f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
