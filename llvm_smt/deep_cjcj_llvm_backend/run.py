#!/usr/bin/env python3
"""Wave 35 deep cjcj-llvm backend suite.  Usage: run.py [--anchors] [--only SUBSTR]"""
import sys, os, json, time, multiprocessing as mp, traceback
from paired_smt import check_z3
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import cxxvc, z3
import models_encode
try: import models_lower
except ModuleNotFoundError as e:
    if e.name != "models_lower": raise
SUITE = "deep_cjcj_llvm_backend"; MODELS = models_encode.ALL

def solve(x, mutant):
    m = cxxvc.M(x["file"], x["sym"], x["mut"] if mutant else None, x["line"])
    goal = x["build"](m)
    if mutant and not m.hit: return "MUTATION-NOT-APPLIED", ""
    s = z3.Solver(); s.set("timeout", 5000); s.add(*m.pre)
    if not mutant and check_z3(s) != z3.sat: return "VACUOUS", ""
    s.add(z3.Not(goal))
    for case in getattr(m, "split", [z3.BoolVal(True)]):  # exhaustive case split, 5000 ms each
        s.push(); s.add(case); r = check_z3(s)
        if r != z3.unsat: break
        s.pop()
    w = ""
    if r == z3.sat:
        md = s.model(); w = ", ".join(sorted(f"{d.name()}={md[d]}" for d in md.decls())[:4])
    return str(r), w[:150]
def work(i):
    x = MODELS[i]; out = [x["id"]]
    for mu in (False, True):
        try: out.append(solve(x, mu))
        except Exception as e: out.append(("ERROR " + type(e).__name__ + ": " + str(e)[:200], ""))
    return out
def anchors():
    a = []
    for x in MODELS:
        r = cxxvc.symbol(x["file"], x["sym"], x["line"]); line = cxxvc.source(x["file"])[0][r["line"]-1].strip()
        a.append(dict(model=x["id"], repo="cjcj-llvm", file=x["file"], line=r["line"], symbol=r["qualified"], pattern=line))
    return dict(suite=SUITE, repo="cjcj-llvm", revision="ec186bcc40e2f5428cfcdce14e279ccca4b73b9c", anchors=a)
def main():
    t0 = time.time(); ids = [x["id"] for x in MODELS]
    assert len(set(ids)) == len(ids), "duplicate model ids"
    if "--anchors" in sys.argv:
        json.dump(anchors(), open(os.path.join(HERE, "anchors.json"), "w"), indent=1); print(len(ids), "anchors"); return 0
    only = sys.argv[sys.argv.index("--only")+1] if "--only" in sys.argv else ""
    todo = [i for i, n in enumerate(ids) if only in n]; good = bad = fail = 0
    for f in {x["file"] for x in MODELS}: cxxvc.source(f)
    with mp.get_context("fork").Pool(min(16, os.cpu_count() or 4)) as pool:
        for i, (n, p, q) in zip(todo, pool.imap(work, todo, 1)):
            x = MODELS[i]
            if p[0] == "unsat": good += 1; print(f"[PASS] {n}/fixed: z3 UNSAT ({x['vc']})")
            else: fail += 1; print(f"[FAIL] {n}/fixed: {p[0]} {p[1]} ({x['vc']})")
            if q[0] == "sat": bad += 1; print(f"[PASS] {n}/neg: z3 SAT ({x['mvc']}; {q[1]})")
            else: fail += 1; print(f"[FAIL] {n}/neg: {q[0]} ({x['mvc']})")
    print(f"{'FAIL' if fail else 'PASS'} {SUITE}: {good} proofs UNSAT, {bad} negative controls caught ({time.time()-t0:.2f}s)")
    return 1 if fail else 0
if __name__ == "__main__": sys.exit(main())
