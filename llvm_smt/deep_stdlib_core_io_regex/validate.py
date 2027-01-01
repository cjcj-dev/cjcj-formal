#!/usr/bin/env python3
"""Use the unmodified validators, with discovery scoped to this single local suite."""

import sys

sys.dont_write_bytecode = True
import json
from engine import HERE, ROOT, FORMAL, coverage, source, SUITE, REPO

sys.path.insert(0, str(FORMAL / "scripts"))
import check_source_anchors as checker


def main():
    checker.ROOT = HERE.parent
    checker.SCAN_DIRS = (HERE.name,)
    sys.argv = [
        str(FORMAL / "scripts/check_source_anchors.py"),
        "--no-siblings",
        "--require-all",
        "--stdlib",
        str(ROOT),
    ]
    if checker.main() != 0:
        raise SystemExit(1)
    data = json.loads((HERE / "anchors.json").read_text())
    assert (data["suite"], data["repo"]) == (SUITE, REPO)
    matched = set()
    declarations = set()
    for repo, rel, name, item in coverage.entries(data):
        assert repo == "stdlib" and rel.startswith("stdlib/libs/std/")
        key = rel.removeprefix("stdlib/libs/std/").removesuffix(".cj")
        path, lines, rows = source(key)
        assert rel == path and item["pattern"] in lines[item["line"]]
        [(ref, locations)] = coverage.references(item)
        selected, status = coverage.resolve(rows, ref, locations)
        if status != "matched" or len(selected) != 1:
            raise ValueError((name, rel, ref, locations, status))
        row = selected[0]
        assert row["has_body"] and row["qualified"] == ref and row["line"] == item["line"]
        assert name not in matched
        matched.add(name)
        declarations.add((rel, item["line"], ref))
    assert len(matched) == len(data["anchors"]) >= 220
    print(
        f"[PASS] symbol_coverage: {len(matched)} matched, {len(declarations)} distinct declarations, 0 ambiguous, 0 unresolved, 0 line_mismatch"
    )


if __name__ == "__main__":
    main()
