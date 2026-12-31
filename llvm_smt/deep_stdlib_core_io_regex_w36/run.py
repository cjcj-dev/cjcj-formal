#!/usr/bin/env python3
import sys
import time

sys.dont_write_bytecode = True
start = time.perf_counter()
import json
from engine import HERE, SUITE, manifest, pins, models, verify
import core, algebra, streams, formatting, regex_models, arguments, reflection  # noqa: F401 - register models

for name, data in [("anchors.json", manifest), ("source_sha256.json", pins)]:
    path = HERE / name
    if sys.argv[1:] == ["--generate"]:
        path.write_text(json.dumps(data, indent=2) + "\n")
    elif json.loads(path.read_text()) != data:
        raise RuntimeError(f"{name} drift, review source projections before regenerating")
if len(models) < 220:
    raise RuntimeError("incomplete suite")
witnesses = verify()
if sys.argv[1:] == ["--generate"]:
    (HERE / "mutants.json").write_text(json.dumps(witnesses, indent=2) + "\n")
print(
    f"PASS {SUITE}: {len(models)} proofs UNSAT, {len(models)} negative controls caught ({time.perf_counter() - start:.3f}s)"
)
