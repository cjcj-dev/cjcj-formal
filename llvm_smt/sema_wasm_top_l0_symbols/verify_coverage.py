#!/usr/bin/env python3
"""Optional, isolated real replay and engine scoring on the 14 anchored declarations.

The engine knows wave24/wave25 roots. Use its wave25 input slot for the local
suite root. Only receipt and transcript files in this directory are written.
"""

import json
import os
import subprocess
import sys
from types import SimpleNamespace

sys.dont_write_bytecode = True
os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())
from core import HERE, ROOT, manifest, require, rows

sys.path.insert(0, str(HERE.parent / "symbol_coverage_engine"))
import symbol_coverage as engine
from build_evidence import paired


def main():
    key = "wave25/" + HERE.name
    before = engine.fingerprint(HERE)
    result = subprocess.run(
        [sys.executable, str(HERE / "run.py")],
        cwd=HERE,
        text=True,
        capture_output=True,
        check=False,
        timeout=155,
    )
    if result.returncode:
        sys.exit(result.stdout + result.stderr)
    require(before == engine.fingerprint(HERE), "suite changed during replay")
    models = paired(key, set(rows), result.stdout)
    require(set(models) == set(rows), ("unpaired", set(rows) - set(models)))
    files = {}
    sources = {}
    for repo, path, scope, row in engine.entries(manifest):
        f = ROOT / path
        sha = engine.digest(f)
        require(repo == "cjcj" and sha == row["sha256"], path)
        sources[repo + "/" + path] = sha
        if (repo, path) not in files:
            symbols = engine.extract_symbols(f.read_text())
            for item in symbols:
                item["level"] = "L0"
            files[repo, path] = {"sha256": sha, "symbols": symbols}
        for ref, lines in engine.references(row):
            matched, why = engine.resolve(files[repo, path]["symbols"], ref, lines)
            require(len(matched) == 1 and matched[0]["branches"] == row["decisions"], (ref, why))
    receipt = {
        "sources": sources,
        "runs": {key: {"exit_code": result.returncode, "suite_hash": before, "models": models}},
    }
    # .txt and .log are outside the engine's fingerprint. Do not rewrite its
    # global receipt book or scan report.
    evidence = HERE / "replay_evidence.txt"
    evidence.write_text(json.dumps(receipt, indent=2) + "\n")
    (HERE / "replay.log").write_text(result.stdout)
    args = SimpleNamespace(
        wave25=HERE.parent, wave24=HERE / "unused", formal=HERE / "unused", evidence=evidence
    )
    audit = engine.score(files, args)
    detail = audit["suites"][key]
    hits = [s for f in files.values() for s in f["symbols"] if s["level"] == "L2"]
    require(detail["counts"]["matched"] == len(hits) == 14, detail)
    for hit in hits:
        print("L2", hit["qualified"], hit["line"], hit["branches"])
    print(
        "Verified",
        len(models),
        "receipt pairs,",
        sum(s["branches"] for s in hits),
        "source decision points",
    )


if __name__ == "__main__":
    main()
