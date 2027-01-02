#!/usr/bin/env python3
"""Merge check for the manifests written by `verify_all.py --manifest`.

A green shard only says that the specs it ran passed. This check proves that
the shards together ran every registered spec exactly once and that each one
passed. `EXPECTED` pins the registry size, so removing a registration also
fails until the count is changed on purpose.

usage: check_shards.py MANIFEST_DIR [--suite SUITE ...]
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from shards import partition  # noqa: E402

EXPECTED = {
    "tla-bfs": 142,
    "tla-tlc": 1,
    "cbmc": 19,
    "llvm": 88,
    "vcgen": 13,
    "abi": 3,
}


def check_suite(suite, registered, expected, manifests):
    """Return the problems found in one suite's shard manifests."""
    problems = []
    if len(registered) != expected:
        problems.append(f"{suite}: {len(registered)} specs registered, expected {expected}")
    if not manifests:
        return problems + [f"{suite}: no shard manifest"]
    counts = {m["shard_count"] for m in manifests}
    if len(counts) != 1:
        return problems + [f"{suite}: shards disagree on the shard count: {sorted(counts)}"]
    count = counts.pop()
    indexes = sorted(m["shard_index"] for m in manifests)
    if indexes != list(range(count)):
        problems.append(f"{suite}: shard indexes {indexes}, expected 0..{count - 1}")

    owners = {}
    plan = partition(registered, count)
    for manifest in manifests:
        index = manifest["shard_index"]
        ran = [result["name"] for result in manifest["results"]]
        for name in ran:
            owners.setdefault(name, []).append(index)
        if 0 <= index < count and ran != plan[index]:
            problems.append(f"{suite}: shard {index} did not run exactly its planned specs")
        for result in manifest["results"]:
            if result["status"] != "PASS":
                problems.append(f"{suite}: {result['name']} is {result['status']} in shard {index}")
    for name in registered:
        if name not in owners:
            problems.append(f"{suite}: {name} was not run by any shard")
    for name, shards in owners.items():
        if name not in registered:
            problems.append(f"{suite}: {name} ran but is not registered")
        elif len(shards) > 1:
            problems.append(f"{suite}: {name} ran {len(shards)} times, in shards {sorted(shards)}")
    return problems


def main(argv=None):
    from verify_all import registered_specs

    parser = argparse.ArgumentParser(description="Check that suite shards ran every spec once.")
    parser.add_argument("manifests", type=Path)
    parser.add_argument("--suite", action="append", choices=sorted(EXPECTED),
                        help="suite to check (default: every suite)")
    args = parser.parse_args(argv)
    loaded = [json.loads(path.read_text()) for path in sorted(args.manifests.rglob("*.json"))]
    failed = False
    for suite in args.suite or EXPECTED:
        registered = registered_specs(suite)
        manifests = [m for m in loaded if m["suite"] == suite]
        problems = check_suite(suite, registered, EXPECTED[suite], manifests)
        for problem in problems:
            print(f"[FAIL] {problem}")
        if problems:
            failed = True
            continue
        sizes = "+".join(str(len(m["results"])) for m in sorted(manifests, key=lambda m: m["shard_index"]))
        print(f"[PASS] {suite}: {EXPECTED[suite]} specs, {len(manifests)} shards ({sizes})")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
