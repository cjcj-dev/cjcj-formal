#!/usr/bin/env python3
"""Run the pinned anchor checker with an isolated discovery tree, then resolve every declaration."""

import sys

sys.dont_write_bytecode = True
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from collections import Counter
from engine import ROOT, HERE, FORMAL, SUITE, sc, source, require


def validate():
    manifest = HERE / "anchors.json"
    data = json.loads(manifest.read_text())
    with tempfile.TemporaryDirectory(prefix="formal_") as root:
        folder = Path(root) / "llvm_smt" / SUITE
        folder.mkdir(parents=True)
        shutil.copyfile(manifest, folder / manifest.name)
        script = FORMAL / "scripts/check_source_anchors.py"
        # The checker derives its scan root from its own __file__ and has no
        # --manifest option. Run a byte-for-byte copy against just this suite.
        dest = Path(root) / "scripts" / script.name
        dest.parent.mkdir()
        shutil.copyfile(script, dest)
        require(dest.read_bytes() == script.read_bytes(), "checker copy mismatch")
        subprocess.run(
            [sys.executable, "-B", str(dest), "--no-siblings", "--require-all", "--cjcj", str(ROOT)],
            check=True,
        )
    counts = Counter()
    unique = set()
    ids = set()
    for repo, path, model, row in sc.entries(data):
        require(repo == "cjcj" and sc.production(Path(path)) and model not in ids, row)
        ids.add(model)
        lines, rows = source(path)
        require(row["pattern"] in lines[row["line"] - 1], row)
        for name, where in sc.references(row):
            hits, status = sc.resolve(rows, name, where)
            counts[status] += 1
            require(
                status == "matched"
                and len(hits) == 1
                and hits[0]["has_body"]
                and hits[0]["qualified"] == name
                and where == {hits[0]["line"]},
                row,
            )
            unique.add((path, row["line"], name))
    if len(sys.argv) > 1:
        from build_evidence import paired

        text = Path(sys.argv[1]).read_text()
        receipt = paired("llvm_smt/" + SUITE, ids, text)
        require(set(receipt) == ids and len(text.splitlines()) == 2 * len(ids) + 1, "incomplete transcript")
        print(f"build_evidence.py: {len(receipt)} complete pairs")
    require(counts == Counter(matched=len(data["anchors"])) and len(ids) == counts["matched"], counts)
    print(
        f"symbol_coverage.py: {len(ids)} matched, {len(unique)} distinct declarations, {counts['ambiguous']} ambiguous, {counts['line_mismatch']} line_mismatch, {counts['unresolved']} unresolved"
    )


if __name__ == "__main__":
    validate()
