#!/usr/bin/env python3
import sys, time
sys.dont_write_bytecode = True
t0 = time.time()
from engine import *
import abi
try: import rest
except ModuleNotFoundError as e:
    if e.name != "rest": raise
import vfs, findings
doc = {"suite": NAME, "repo": "cjcj", "anchors": anchors}
if "--write" in sys.argv: (HERE / "anchors.json").write_text(json.dumps(doc, indent=1) + "\n")
elif json.loads((HERE / "anchors.json").read_text()) != doc: failures.append("anchors.json is stale")
n, m, dt = counts["fixed"], counts["neg"], time.time() - t0
if failures or n < 150:
    print(f"FAIL {NAME}: {n} proofs, {m} controls, {dt:.1f}s, failures: {failures}"); sys.exit(1)
print(f"PASS {NAME}: {n} proofs UNSAT, {m} negative controls caught ({dt:.1f}s)")
