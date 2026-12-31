#!/usr/bin/env python3
import sys

sys.dont_write_bytecode = True
import run
from engine import *

sys.path.insert(0, str(FORMAL / "scripts"))
import check_source_anchors as checker

if sys.argv[1:] == ["--record"]:
    for name, data in [("anchors", manifest()), ("sources", pins)]:
        (HERE / (name + ".json")).write_text(json.dumps(data, indent=2) + "\n")
data = json.loads((HERE / "anchors.json").read_text())
assert data == manifest()
# The checker only scans its own fixed subdirectories. Point discovery at this external suite.
checker.ROOT = HERE.parent
checker.SCAN_DIRS = (HERE.name,)
sys.argv = ["check_source_anchors.py", "--no-siblings", "--require-all", "--cjcj", str(ROOT)]
if checker.main():
    raise SystemExit(1)
unique = set()
for a in data["anchors"]:
    lines, rows = read(a["file"])
    ((ref, loc),) = coverage.references(a)
    hits, status = coverage.resolve(rows, ref, loc)
    assert (
        status == "matched" and len(hits) == 1 and hits[0]["qualified"] == ref and hits[0]["has_body"]
    ), a
    assert a["pattern"] in lines[a["line"] - 1]
    unique.add((a["file"], ref, a["line"]))
print(f"{len(models)} exact matches, {len(unique)} distinct declarations, 0 ambiguous, 0 line_mismatch")
