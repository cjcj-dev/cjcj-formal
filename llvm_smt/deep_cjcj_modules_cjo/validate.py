#!/usr/bin/env python3
"""Run the unmodified upstream checker in an isolated scan root and resolve all anchors."""

import sys
import json

sys.dont_write_bytecode = True
import shutil, subprocess, tempfile
from collections import Counter
from core import HERE, FORMAL, ROOT, SUITE, coverage, source


def validate():
    path = HERE / "anchors.json"
    manifest = json.loads(path.read_text())
    rows = manifest["anchors"]
    if (
        set(manifest) != {"suite", "repo", "anchors"}
        or manifest["suite"] != SUITE
        or manifest["repo"] != "cjcj"
    ):
        raise ValueError("invalid manifest")
    with tempfile.TemporaryDirectory(dir=HERE, prefix=".scan-") as temp:
        # check_source_anchors.py has a fixed scan root relative to __file__.
        # A byte-identical copy avoids writing to either repository.
        dest = HERE / temp / "scripts" / "check_source_anchors.py"
        target = HERE / temp / "llvm_smt" / SUITE / path.name
        for src, dst in [(FORMAL / "scripts" / dest.name, dest), (path, target)]:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            if dst.read_bytes() != src.read_bytes():
                raise RuntimeError(src)
        subprocess.run(
            [sys.executable, "-B", str(dest), "--cjcj", str(ROOT), "--no-siblings", "--require-all"],
            check=True,
        )
    inventory = {}
    seen = set()
    counts = Counter()
    unique = set()
    for repo, rel, model, row in coverage.entries(manifest):
        if (
            repo != "cjcj"
            or model in seen
            or set(row) != {"model", "repo", "symbol", "file", "line", "pattern"}
        ):
            raise ValueError(row)
        seen.add(model)
        if rel not in inventory:
            s = source(rel.removesuffix(".cj"))
            inventory[rel] = (coverage.extract_symbols(s, native=False), s.splitlines())
        symbols, lines = inventory[rel]
        [(name, loc)] = coverage.references(row)
        matches, status = coverage.resolve(symbols, name, loc)
        counts[status] += 1
        if status != "matched" or len(matches) != 1:
            raise ValueError((row, status))
        r = matches[0]
        if (
            r["line"] != row["line"]
            or r["qualified"] != name
            or not r["has_body"]
            or row["pattern"] not in lines[r["line"] - 1]
            or "_test.cj" in rel
        ):
            raise ValueError(row)
        unique.add((rel, name, r["line"]))
    if len(seen) != len(rows) or len(rows) < 200:
        raise ValueError(counts)
    print(
        f"[PASS] symbol_coverage.py resolve: {counts['matched']}/{len(rows)} matched, {len(unique)} declarations in {len(inventory)} files, 0 ambiguous, 0 line_mismatch, 0 unresolved"
    )


if __name__ == "__main__":
    validate()
