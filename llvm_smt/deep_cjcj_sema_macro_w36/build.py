"""Author tool: freeze contracts.json and anchors.json from the pinned source. run.py never calls this.

usage: build.py <remain.json>   (rows of symbol_coverage.py that are bodied and at L0/L1)
"""
from paired_smt import source_root
import json
import os
import re
import sys
from collections import Counter
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import front, sem

ROOT = source_root("cjcj")
KEEP = "file pkg name qualified kind line column end_line signature branches level".split()


def freeze(r):
    f = front.File(open(os.path.join(ROOT, r["file"]), encoding="utf-8").read())
    fn = f.function(r)
    T, u = sem.contract(fn)
    zero, mem0 = T.mk("c", 0), T.mk("k", "mem0")
    paths = [p for t in u.values() for p in t]
    if all(not pc and o[:3] == [zero, zero, mem0] for pc, o in paths):
        cls = "noop"
    elif r["branches"] or len(paths) > len(u):
        cls = "guarded"
    elif "init" in r["kind"]:
        cls = "state_init"
    else:
        cls = "effect_trace"
    row = {k: r[k] for k in KEEP if k in r}
    return {**row, "class": cls, "terms": T.t, "units": u}


if __name__ == "__main__":
    rows = json.load(open(sys.argv[1]))
    with Pool() as p:
        out = p.map(freeze, rows, chunksize=4)
    names = Counter()
    for r in out:
        r["model"] = re.sub(r"\W+", "_", f"vc_{r['file'].split('/')[1]}_{r['qualified']}_L{r['line']}")
        names[r["model"]] += 1
    assert max(names.values()) == 1, [n for n, c in names.items() if c > 1]
    json.dump(out, open(os.path.join(HERE, "contracts.json"), "w"), separators=(",", ":"))
    import invariants
    extra = json.load(open(os.path.join(HERE, "extra_rows.json")))
    by = {(r["qualified"], r["line"]): r for r in out + extra}
    lines = {}
    anchors = []
    for model, r in [(r["model"], r) for r in out] + [("inv_" + i.id, by[i.qualified, i.line]) for i in invariants.ALL]:
        src = lines.setdefault(r["file"], open(os.path.join(ROOT, r["file"]), encoding="utf-8").read().split("\n"))
        anchors.append({"model": model, "repo": "cjcj", "file": r["file"], "line": r["line"], "symbol": r["qualified"], "pattern": src[r["line"] - 1].strip()})
    assert len({a["model"] for a in anchors}) == len(anchors)
    json.dump({"suite": "deep_cjcj_sema_macro_w36", "repo": "cjcj", "anchors": anchors}, open(os.path.join(HERE, "anchors.json"), "w"), indent=1)
    print(len(anchors), "anchors")
    print(len(out), "contracts", dict(Counter(r["class"] for r in out)), len(invariants.ALL), "invariants")
