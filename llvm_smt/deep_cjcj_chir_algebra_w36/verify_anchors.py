#!/usr/bin/env python3
"""Run both formal validators without placing a manifest or bytecode in either repo."""

import sys

sys.dont_write_bytecode = True
import json
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from core import FORMAL, HERE, ROOT, SUITE, coverage, require, source


def main():
    manifest = HERE / "anchors.json"
    data = json.loads(manifest.read_text())
    require(data["suite"] == SUITE and data["repo"] == "cjcj", "unexpected suite")
    # The checker scans directories relative to its own script and takes no
    # manifest path. Give an unchanged copy its own tree containing just this suite.
    with TemporaryDirectory() as tmp:
        staging = Path(tmp)
        checker = staging / "scripts/check_source_anchors.py"
        checker.parent.mkdir()
        shutil.copyfile(FORMAL / "scripts" / checker.name, checker)
        target = staging / "llvm_smt" / SUITE
        target.mkdir(parents=True)
        shutil.copyfile(manifest, target / manifest.name)
        subprocess.run(
            [sys.executable, "-B", str(checker), "--no-siblings", "--require-all", "--cjcj", str(ROOT)],
            check=True,
        )
    seen = set()
    declarations = set()
    for repo, file, name, row in coverage.entries(data):
        require(repo == "cjcj" and file.startswith("packages/chir/src/") and name not in seen, str(row))
        seen.add(name)
        lines, rows = source(file)
        ((ref, at),) = coverage.references(row)
        hits, reason = coverage.resolve(rows, ref, at)
        require(reason == "matched" and len(hits) == 1, f"{name}: {reason}")
        h = hits[0]
        require(
            h["qualified"] == ref
            and h["has_body"]
            and at == {h["line"]}
            and row["pattern"] in lines[h["line"] - 1],
            f"{name}: declaration drift",
        )
        declarations.add((file, ref, h["line"]))
    require(len(seen) == len(data["anchors"]) and len(seen) >= 220, "unparsed anchors")
    print(
        f"[PASS] symbol_coverage.py: {len(seen)}/{len(seen)} matched, "
        f"{len(declarations)} declarations, 0 ambiguous, 0 line_mismatch, 0 unresolved"
    )


if __name__ == "__main__":
    main()
