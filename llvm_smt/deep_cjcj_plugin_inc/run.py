#!/usr/bin/env python3
"""Read-only replay. Each worker owns a fresh solver and one package group."""

import sys
import time

sys.dont_write_bytecode = True
start = time.perf_counter()
import contextlib
import io
import json
import multiprocessing
import importlib
import hashlib


def worker(name):
    from engine import manifest

    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        importlib.import_module(name).verify()
    return manifest["anchors"], log.getvalue()


def main():
    from engine import HERE, ROOT, SUITE, require

    # A slice is reviewed in the context of its whole file, including local
    # constants and control flow outside the translated expression.
    pinned = {}
    for line in (HERE / "sources.sha256").read_text().splitlines():
        digest, rel = line.split("  ", 1)
        pinned[rel] = digest
        require(hashlib.sha256((ROOT / rel).read_bytes()).hexdigest() == digest, f"source drift: {rel}")
    modules = ["conditions", "incremental", "plugins", "macros", "frontend"]
    with multiprocessing.get_context("spawn").Pool(len(modules), maxtasksperchild=1) as pool:
        results = pool.map(worker, modules, chunksize=1)
    anchors = [row for rows, _ in results for row in rows]
    require(set(pinned) == {a["file"] for a in anchors}, "incomplete source pins")
    n = len(anchors)
    require(n == len({row["model"] for row in anchors}) and n >= 200, "incomplete or duplicate models")
    require(
        json.loads((HERE / "anchors.json").read_text()) == dict(suite=SUITE, repo="cjcj", anchors=anchors),
        "source or manifest drift",
    )
    for _, log in results:
        sys.stdout.write(log)
    elapsed = time.perf_counter() - start
    print(f"PASS {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({elapsed:.3f}s)")


if __name__ == "__main__":
    main()
