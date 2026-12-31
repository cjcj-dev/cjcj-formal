#!/usr/bin/env python3
"""Wave 35 cross-repo compiler-to-runtime ABI & lifetime invariant suite."""
import json, multiprocessing as mp, sys, time
from pathlib import Path
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import engine as E, models_z, models_obj, models_cc
SUITE = "deep_gc_safepoint_abi"
SETS = {"Z": ("cjcj-runtime", ["packages/rt_zgc/src/z_address.cj", "packages/rt_zgc/src/z_barrier.cj"]), "O": ("cjcj-runtime", ["packages/rt_obj/object_header.cj"]),
        "W": ("cjcj-runtime", ["packages/rt_wasm/wasm_heap.cj"]), "G": ("cjcj-runtime", ["packages/rt_wasm/wasm_gc.cj", "packages/rt_wasm/wasm_runtime.cj", "packages/rt_wasm/wasm_heap.cj"]), "P": ("cjcj-runtime", ["packages/rt_mem/src/raw_ptr.cj"]),
        "H": ("cjcj", ["packages/codegen/src/HomePlan.cj", "packages/codegen/src/IRBuilderCall.cj"]), "V": ("cjcj", ["packages/codegen/src/OverflowDispatcher.cj"]), "Y": ("cjcj", ["packages/codegen/src/RuntimeLayout.cj"]),
        "L": ("cjcj", ["llvm_passes/lib/CJGCLiveAnalysis.cpp"]), "E": ("cjcj", ["llvm_passes/lib/Transforms/IPO/CJPartialEscapeAnalysis.cpp", "llvm_passes/include/cjcj/Transforms/Scalar/CJFillMetadata.h"]),
        "R": ("cjcj", ["llvm_passes/lib/Transforms/Scalar/CJSimpleRangeAnalysis.cpp"]), "S": ("cjcj-llvm", ["llvm/lib/CodeGen/SelectionDAG/StatepointLowering.cpp"]),
        "B": ("cjcj-llvm", ["llvm/lib/CodeGen/CJBarrierLowering.cpp"]), "I": ("cjcj", ["packages/codegen/src/ArenaCGTypeInfos.cj"]), "T": ("cjcj-llvm", ["llvm/include/llvm/CodeGen/CangjieRuntimeLayout.h"])}
ALL = models_z.MODELS + models_obj.MODELS + models_cc.MODELS
def srcs(keys, mut=None): return [E.Source(*SETS[k], mut=mut[1:] if mut and mut[0] == k else None) for k in keys]
def work(i):
    t0 = time.time(); id, keys, thm, mut, say = ALL[i]; res = {"id": id, "say": say, "mut": f"{mut[1]}: {mut[2].strip()!r} -> {mut[3].strip()!r}"}
    try:
        s = srcs(keys); res["fixed"], res["paths"], sol = E.refute(s, thm)
        res["anchors"] = [dict(model=id, repo=f.repo, file=f.file, line=f.row["line"], symbol=f.row["qualified"], pattern=E.rows(f.repo, f.file)[0].split("\n")[f.row["line"] - 1].strip()[:92]) for x in s for f in x.used]
        if res["fixed"] == "sat": res["cex"] = str(sol.model())[:300]
    except Exception as e: res["fixed"] = f"error {type(e).__name__}: {e}"
    res["t"] = time.time() - t0
    try:
        s = srcs(keys, mut); res["neg"], _, sol = E.refute(s, thm)
        if not any(x.hit for x in s): res["neg"] = "mutation not reached"
    except Exception as e: res["neg"] = f"error {type(e).__name__}: {e}"
    return res
def main():
    t = time.time(); assert len({m[0] for m in ALL}) == len(ALL), "duplicate model id"
    for k in {k for m in ALL for k in m[1]}:
        for f in SETS[k][1]: E.rows(SETS[k][0], f)
    print(f"sources indexed in {time.time() - t:.1f}s", file=sys.stderr)
    with mp.get_context("fork").Pool(min(16, mp.cpu_count())) as p: res = p.map(work, range(len(ALL)), chunksize=1)
    print("slowest proofs: " + ", ".join(f"{r['id']} {r['t']:.2f}s" for r in sorted(res, key=lambda r: -r["t"])[:4]), file=sys.stderr)
    n = m = 0
    for r in res:
        a, b = r["fixed"] == "unsat" and bool(r.get("anchors")), r["neg"] == "sat"; n += a; m += b
        l1 = f"[{'PASS' if a else 'FAIL'}] {r['id']}/fixed: z3 {r['fixed'].upper() if a else r['fixed']} ({r['say']}; {r.get('paths', 0)} paths{'; cex ' + r['cex'] if 'cex' in r else ''})"
        l2 = f"[{'PASS' if b else 'FAIL'}] {r['id']}/neg: z3 {r['neg'].upper() if b else r['neg']} ({r['mut']})"
        print(" ".join(l1.split())); print(" ".join(l2.split()))
    if "--anchors" in sys.argv:
        (HERE / "anchors.json").write_text(json.dumps({"suite": SUITE, "repo": "cross", "anchors": [a for r in res for a in r.get("anchors", [])]}, indent=1) + "\n")
    ok = n == m == len(ALL) and n >= 150
    print(f"{'PASS' if ok else 'FAIL'} {SUITE}: {n} proofs UNSAT, {m} negative controls caught ({time.time() - t:.1f}s)")
    return 0 if ok else 1
if __name__ == "__main__": sys.exit(main())
