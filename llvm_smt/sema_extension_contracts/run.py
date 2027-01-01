#!/usr/bin/env python3
import sys, time

start = time.monotonic()
sys.dont_write_bytecode = True
from harness import HERE, records, require, evidence, json, files, saved

if sys.argv[1:] != ["--export"]:
    controls = json.loads((HERE / "mutants.json").read_text())
    saved.update({item["model"]: item for item in controls})
    require(len(saved) == len(controls) >= 120, "saved controls")
import generics, inheritance, calls, patterns, macros  # noqa: F401
from discrepancies import verify

witnesses = verify()
n = len(records)
manifest = dict(suite=HERE.name, repo="cjcj", anchors=list(records.values()))
if sys.argv[1:] == ["--export"]:
    for filename, data in [
        ("anchors.json", manifest),
        ("mutants.json", evidence),
        ("source_lock.json", files),
        ("witnesses.json", witnesses),
    ]:
        (HERE / filename).write_text(json.dumps(data, indent=2) + "\n")
else:
    require(
        json.loads((HERE / "witnesses.json").read_text()) == witnesses, "source counterexample drift"
    )
    require(len(saved) == n, "missing control")
    for row in evidence:
        for field in ("edit", "context", "contract"):
            require(saved[row["model"]][field] == row[field], row["model"])
    require(json.loads((HERE / "source_lock.json").read_text()) == files, "source drift")
    require(not sys.argv[1:], "usage: run.py [--export]")
    require(json.loads((HERE / "anchors.json").read_text()) == manifest, "anchor drift")
require(n >= 120, n)
elapsed = time.monotonic() - start
print(f"PASS {HERE.name}: {n} proofs UNSAT, {n} negative controls caught ({elapsed:.3f}s)")
