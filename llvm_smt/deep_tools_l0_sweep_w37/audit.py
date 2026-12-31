#!/usr/bin/env python3
"""Replay, run the official checker and score the receipts in isolation."""

import sys

sys.dont_write_bytecode = True
import json
import re
import subprocess
import tempfile
import time
from argparse import Namespace
from collections import Counter
from pathlib import Path

from inventory import FORMAL, HERE, ROOT, inventory, sc

sys.path.insert(0, str(FORMAL / "scripts"))
import check_source_anchors as checker
from build_evidence import paired


def audit():
    baseline = inventory()["repos"]["cjcj-tools"]
    remaining = json.loads((HERE / "remaining.json").read_text())
    manifest = json.loads((HERE / "anchors.json").read_text())
    suite = "llvm_smt/" + manifest["suite"]
    anchors = manifest["anchors"]
    names = {a["model"] for a in anchors}
    assert len(names) == len(anchors)
    for a in anchors:
        rows, reason = sc.resolve(baseline["by_file"][a["file"]]["symbols"], a["symbol"], {a["line"]})
        assert reason == "matched" and len(rows) == 1 and rows[0]["has_body"], a
        code = (ROOT / a["file"]).read_text()
        assert a["pattern"] in code.splitlines()[a["line"] - 1]
    findings = (HERE / "FINDINGS.md").read_text()
    for name in json.loads((HERE / "counterexamples.json").read_text()):
        assert f"`{name}`" in findings, name
    sites = re.findall(r"`(packages/[^:`]+):([0-9]+)`", findings)
    for file, line in sites:
        assert (ROOT / file).read_text().splitlines()[int(line) - 1].strip(), (file, line)
    print("Documented source sites", len(sites))
    start = time.monotonic()
    replay = subprocess.run(
        [sys.executable, str(HERE / "run.py")], capture_output=True, text=True, timeout=155
    )
    elapsed = time.monotonic() - start
    if replay.returncode:
        raise RuntimeError(replay.stderr)
    print(replay.stdout.splitlines()[-1])
    pairs = paired(suite, names, replay.stdout)
    assert set(pairs) == names and len(replay.stdout.splitlines()) == 2 * len(names) + 1
    print("Current inventory", dict(baseline["implementations_by_level"]))
    with tempfile.TemporaryDirectory(prefix="w37-") as work:
        root = Path(work)
        folder = root / suite
        folder.mkdir(parents=True)
        (folder / "anchors.json").symlink_to(HERE / "anchors.json")
        # Only redirect discovery. All source, word and pattern checks run
        # unchanged with the official script, no skips or special cases.
        checker.ROOT = root
        sys.argv = ["check_source_anchors.py", "--no-siblings", "--require-all", "--tools", str(ROOT)]
        if checker.main() != 0:
            raise RuntimeError("checker failed")
        for p in HERE.iterdir():
            if p.is_file() and p.name != "anchors.json":
                (folder / p.name).symlink_to(p)
        assert sc.fingerprint(folder) == sc.fingerprint(HERE)
        files = {("tools", f): v for f, v in baseline["by_file"].items()}
        evidence = root / "replay.json"
        run = dict(exit_code=replay.returncode, models=pairs, suite_hash=sc.fingerprint(folder))
        sources = {"tools/" + a["file"]: sc.digest(ROOT / a["file"]) for a in anchors}
        evidence.write_text(json.dumps(dict(runs={suite: run}, sources=sources)))
        scored = sc.score(files, Namespace(formal=root, evidence=evidence, wave24=None, wave25=None))
        counts = scored["suites"][suite]["counts"]
        assert counts == dict(entries=len(anchors), in_inventory=len(anchors), matched=len(anchors)), counts
        for a in anchors:
            (row,) = sc.resolve(files["tools", a["file"]]["symbols"], a["symbol"], {a["line"]})[0]
            assert dict(level="L2", suite=suite, scope=a["model"]) in row["evidence"]
    covered = {(a["file"], a["symbol"], a["line"]) for a in anchors if a["model"].startswith("sweep_")}
    deep = [a for a in anchors if not a["model"].startswith("sweep_")]
    hits = [s for s in remaining if (s["file"], s["qualified"], s["line"]) in covered]
    assert len(hits) * 10 >= len(remaining) * 9 and len(deep) >= 120
    print(
        "Coverage",
        len(hits),
        "/",
        len(remaining),
        "deep",
        len(deep),
        "distinct deep symbols",
        len({(a["file"], a["line"], a["symbol"]) for a in deep}),
    )
    print("Deep by package", dict(Counter(a["file"].split("/")[1] for a in deep)))
    print("Exact matches", len(anchors), "ambiguous 0, line mismatch 0, paired receipts", len(pairs))
    print(f"run.py exit 0, external wall {elapsed:.3f}s")


if __name__ == "__main__":
    audit()
