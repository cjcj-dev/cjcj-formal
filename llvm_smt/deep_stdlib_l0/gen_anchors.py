#!/usr/bin/env python3
"""Generate anchors.json from specs.py and invariants.py, resolving each row with the official symbol extractor."""
from paired_smt import FORMAL
import json
import os
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(FORMAL / "engines/symbol_coverage_engine")]
import run  # noqa: E402
import invariants  # noqa: E402
import specs  # noqa: E402
import symbol_coverage as cov  # noqa: E402

cache = {}


def symbols(rel):
    if rel not in cache:
        p = run.STD / rel
        t = p.read_text(encoding="utf-8-sig")
        cache[rel] = (t.splitlines(), cov.extract_symbols(t, native=p.suffix != ".cj"))
    return cache[rel]


def row(model, rel, line, name=None):
    lines, syms = symbols(rel)
    if name:
        s = next(s for s in syms if s["line"] == line and s["name"] in (name, name.split(".")[-1]) or s["line"] == line and s["qualified"] == name)
    else:
        s = max((s for s in syms if s["line"] <= line <= s["end_line"] and s["has_body"]), key=lambda s: (s["line"], -s["end_line"]))
    return {"model": model, "repo": "cangjie-runtime", "file": f"stdlib/libs/std/{rel}", "line": s["line"], "symbol": s["qualified"], "pattern": lines[s["line"] - 1].strip()}


out = []
for f, line, name, *_ in specs.ROWS:
    mid = "l0_" + re.sub(r"\W+", "_", f"{f.replace('/native', '')}_{line}_") + re.sub(r"\W", lambda m: {"+": "add", "-": "sub"}.get(m[0], "_"), name)
    out.append(row(mid, f, line, name))
for r in invariants.ROWS:
    out.append(row(invariants.model_id(run.STD, r), r[0], invariants.locate(run.STD, r)))
(HERE / "anchors.json").write_text(json.dumps({"suite": run.SUITE, "repo": "cangjie-runtime", "anchors": out}, indent=1, ensure_ascii=False) + "\n")
print(len(out), "anchors")
