#!/usr/bin/env python3
"""Replay all remaining stdx declarations against the frozen contracts."""

import sys

sys.dont_write_bytecode = True
import time

START = time.monotonic()
import argparse
import json
from collections import Counter
from pathlib import Path

from extract import program
from inventory import HERE, ROOT, SUITE, anchor, baselines, files, model_id, read
from vcgen import Checks, project

# isort: split
# Import after inventory adds the formal engine directory to sys.path.
from symbol_coverage import digest, production


def describe(row, code, post, law):
    if law:
        return law
    if row["kind"] == "operator func":
        return "refEq returns true exactly for equal identities"
    if len(code) == 1:
        return f"{code[0][1]} returns to normal continuation, no calls or writes"
    events = post[0]["events"]
    labels = [name for name, _ in events]
    return f"{len(events)} ordered effects, {', '.join(labels[:3])}, {post[0]['finish']} exit"


def generate(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--generate", action="store_true", help="replace frozen contracts and manifests")
    opt = args.parse_args()
    contract_file = HERE / "contracts.json"
    plan = None if opt.generate else json.loads(contract_file.read_text())
    baseline = baselines()
    checker = Checks()
    counts = Counter()
    anchors, ledger, log = [], [], []
    contracts, hashes = {}, {}
    for rel in files():
        if not production(Path(rel)):
            raise ValueError("nonproduction file " + rel)
        src, rows, remaining, stats = read(rel, baseline[rel])
        hashes[rel] = digest(ROOT / rel)
        counts.update(stats)
        for row in remaining:
            a = anchor(rel, row, rows, src)
            model = model_id(rel, row)
            anchors.append(a)
            ledger.append(dict(file=rel, model=model, status="anchored", **row))
            if model in contracts:
                raise ValueError("duplicate " + model)
            try:
                code = program(src, row)
                post = list(project(code)) if opt.generate else plan[model]["paths"]
                change, _, law = checker.prove(code, post, row["qualified"])
                contracts[model] = {"paths": post, "mutation": change, "law": law}
                if opt.generate:
                    continue
                summary = describe(row, code, post, law)
                log.extend(
                    [
                        f"[PASS] {model}/fixed: z3 UNSAT (L{row['line']} {summary})",
                        f"[PASS] {model}/neg: z3 SAT ({change})",
                    ]
                )
            except Exception as e:
                raise RuntimeError(model) from e
    manifest = {"suite": SUITE, "repo": "cangjie-stdx", "anchors": anchors, "source_sha256": hashes}
    inventory = {"counts": dict(counts), "declarations": ledger}
    if not anchors or len(contracts) != counts["bodies"] - counts["covered"]:
        raise RuntimeError(counts)
    if opt.generate:
        generate(contract_file, contracts)
        generate(HERE / "anchors.json", manifest)
        generate(HERE / "inventory.json", inventory)
        print(counts, len(anchors), "anchored", len(ledger) - len(anchors), "uncredited")
        return
    if (
        plan != contracts
        or manifest != json.loads((HERE / "anchors.json").read_text())
        or json.loads(json.dumps(inventory)) != json.loads((HERE / "inventory.json").read_text())
    ):
        raise RuntimeError("contract, source, anchor or inventory drift")
    n = len(log) // 2
    print("\n".join(log), flush=True)
    print(
        f"PASS {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({time.monotonic() - START:.3f}s)"
    )


if __name__ == "__main__":
    main()
