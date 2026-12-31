#!/usr/bin/env python3
"""Exercise the original checker and coverage engine outside their checkout."""

import sys

sys.dont_write_bytecode = True
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace
from vcgen import engine, HOME, ROOT, FORMAL, SUITE, REPO
from build_evidence import paired


def audit(base):
    os.environ["FORMAL_ROOT"] = str(FORMAL)
    suite = "llvm_smt/" + SUITE
    folder = base / suite
    shutil.copytree(HOME, folder, ignore=shutil.ignore_patterns("__pycache__", ".ruff_cache"))
    (base / "scripts").mkdir()
    checker = shutil.copy2(FORMAL / "scripts/check_source_anchors.py", base / "scripts")
    subprocess.run(
        [sys.executable, "-B", checker, "--tools", ROOT, "--no-siblings", "--require-all"], check=True
    )
    data = json.loads((folder / "anchors.json").read_text())
    anchors = data["anchors"]
    names = {a["model"] for a in anchors}
    if len(names) != len(anchors) or data["repo"] != REPO or data["suite"] != SUITE:
        raise ValueError("bad manifest")
    result = subprocess.run(
        [sys.executable, "-B", folder / "run.py", "--witnesses"],
        check=True,
        text=True,
        capture_output=True,
    )
    findings = (folder / "FINDINGS.md").read_text()
    witnesses = result.stderr.splitlines()
    for record in witnesses:
        path, line, symbol, name, model = record.split(" ", 4)
        if f"{path}:{line}" not in findings or symbol not in findings or f"`{name}`" not in findings:
            raise ValueError(("undocumented finding", record))
    print(f"Replayed and located {len(witnesses)} SAT findings")
    receipts = paired(suite, names, result.stdout)
    if receipts.keys() != names or len(result.stdout.splitlines()) != 2 * len(names) + 1:
        raise ValueError("missing evidence")
    print(result.stdout.splitlines()[-1])
    files = {}
    hits = set()
    for key, rel, model, row in engine.entries(data):
        if key != "tools" or not engine.production(Path(rel)):
            raise ValueError(rel)
        if (key, rel) not in files:
            p = ROOT / rel
            rows = engine.extract_symbols(p.read_text(encoding="utf-8-sig"), native=False)
            for sym in rows:
                sym["level"] = "L0"
            files[key, rel] = dict(symbols=rows, sha256=engine.digest(p))
        refs = list(engine.references(row))
        if refs != [(row["symbol"], {row["line"]})]:
            raise ValueError(row)
        matched, reason = engine.resolve(files[key, rel]["symbols"], *refs[0])
        if reason != "matched" or len(matched) != 1 or not matched[0]["has_body"]:
            raise ValueError((model, reason))
        hits.add((rel, row["line"], row["symbol"]))
    evidence = base / "replay.json"
    run = dict(suite_hash=engine.fingerprint(folder), exit_code=result.returncode, models=receipts)
    sources = {k + "/" + r: f["sha256"] for (k, r), f in files.items()}
    evidence.write_text(json.dumps(dict(sources=sources, runs={suite: run})))
    audit = engine.score(
        files, SimpleNamespace(formal=base, wave24=None, wave25=None, evidence=evidence)
    )
    counts = audit["suites"][suite]["counts"]
    if (
        counts != dict(entries=len(names), in_inventory=len(names), matched=len(names))
        or audit["ambiguous_or_stale"]
    ):
        raise ValueError(counts)
    if len(hits) != sum(s["level"] == "L2" for f in files.values() for s in f["symbols"]):
        raise ValueError("coverage replay mismatch")
    print(
        f"symbol_coverage.py matched {len(names)}/{len(anchors)} anchors, {len(hits)} distinct declarations in {len(files)} files, 0 ambiguous, 0 line_mismatch"
    )
    print(f"build_evidence.py paired {len(receipts)}/{len(names)} models")

    # Exercise the ordinary TOOLS_ROOT override without touching a checkout.
    shadow = base / "shadow"
    paths = {key.rsplit(":", 1)[0] for key in json.loads((folder / "slices.json").read_text())}
    paths.add("packages/cjlint/src/Reference.cj")
    for rel in paths:
        (shadow / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, shadow / rel)
    env = dict(os.environ, TOOLS_ROOT=str(shadow))
    cmd = [sys.executable, "-B", folder / "run.py"]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, env=env)
    document = shadow / "packages/lsp/protocol/src/Documents.cj"
    guard = "version <= previous.version"
    document.write_text(document.read_text().replace(guard, "version < previous.version", 1))
    drift = subprocess.run(cmd, text=True, capture_output=True, env=env)
    if drift.returncode == 0 or guard not in drift.stderr:
        raise ValueError("source guard drift went undetected")
    print("Source copy replay passed, changed version guard rejected")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="w36audit-") as d:
        audit(Path(d))
