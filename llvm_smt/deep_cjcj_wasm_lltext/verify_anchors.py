#!/usr/bin/env python3
import sys

sys.dont_write_bytecode = True
from core import FORMAL, HERE, ROOT, Path, coverage, json, source

sys.path.insert(0, str(FORMAL / "scripts"))
import check_source_anchors as checker

# Only change discovery roots. The checker normally scans its own checkout.
checker.ROOT = HERE
checker.SCAN_DIRS = (".",)
sys.argv = [checker.__file__, "--no-siblings", "--require-all", "--cjcj", str(ROOT)]
if checker.main():
    sys.exit(1)
data = json.loads((HERE / "anchors.json").read_text())
seen = set()
for row in data["anchors"]:
    path, raw, rows = source(Path(row["file"]).stem)
    [(sym, lines)] = list(coverage.references(row))
    matches, status = coverage.resolve(rows, sym, lines)
    if (
        status != "matched"
        or len(matches) != 1
        or path != row["file"]
        or matches[0]["qualified"] != sym
        or lines != {matches[0]["line"]}
        or row["pattern"] not in raw.splitlines()[row["line"] - 1]
        or row["model"] in seen
    ):
        raise ValueError((row, status))
    seen.add(row["model"])
print(
    f"[PASS] symbol_coverage.py: {len(seen)}/{len(data['anchors'])} matched, 0 ambiguous, 0 line_mismatch, 0 unresolved"
)
