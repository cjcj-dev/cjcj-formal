#!/usr/bin/env python3
"""Check every anchor with the unmodified check_source_anchors.py and with symbol_coverage.resolve(). Read-only."""
import json
import os
import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
from paired_smt import FORMAL, source_root
sys.path[:0] = [str(FORMAL / "scripts"), str(FORMAL / "engines/symbol_coverage_engine")]
import check_source_anchors as check  # noqa: E402
import symbol_coverage as cov  # noqa: E402

STDLIB = source_root("stdlib")
check.ROOT, check.SCAN_DIRS = HERE.parent, (HERE.name,)
sys.argv = ["check_source_anchors.py", "--no-siblings", "--require-all", "--stdlib", str(STDLIB)]
rc = check.main() or 0
rows, cache, bad, files = json.loads((HERE / "anchors.json").read_text())["anchors"], {}, [], Counter()
l0 = set()
for a in rows:
    p = STDLIB / a["file"]
    if p not in cache:
        t = p.read_text(encoding="utf-8-sig")
        cache[p] = t.splitlines(), cov.extract_symbols(t, native=p.suffix != ".cj")
    lines, syms = cache[p]
    hits, why = cov.resolve(syms, a["symbol"], {a["line"]})
    if why != "matched" or len(hits) != 1 or not hits[0]["has_body"] or hits[0]["line"] != a["line"] or a["pattern"] not in lines[a["line"] - 1]:
        bad.append((a["model"], why, len(hits)))
    elif a["model"].startswith("l0_"):
        l0.add((a["file"], hits[0]["line"], hits[0]["qualified"]))
for b in bad[:20]:
    print("BAD", b)
print(f"check_source_anchors exit={rc}; symbol_coverage resolved {len(rows) - len(bad)}/{len(rows)}")
sys.exit(bool(rc or bad))
