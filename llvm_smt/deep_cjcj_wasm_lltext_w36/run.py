#!/usr/bin/env python3
"""Replay independent proof groups and preserve deterministic evidence order."""

import sys
import time

start = time.monotonic()
sys.dont_write_bytecode = True
import contextlib
import io
import multiprocessing as mp

import binary
import layout
import printing
import structure
from core import HERE, SUITE, json, manifest, verify_sources

groups = (binary, structure, printing, layout)


def replay(index):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        groups[index].prove()
    return manifest["anchors"], output.getvalue()


def main():
    verify_sources()
    # Isolate solver state, including timeouts, in separate processes.
    with mp.get_context("spawn").Pool(len(groups), maxtasksperchild=1) as pool:
        results = pool.map(replay, range(len(groups)), chunksize=1)
    for anchors, output in results:
        manifest["anchors"].extend(anchors)
        print(output, end="")
    path = HERE / "anchors.json"
    n = len(manifest["anchors"])
    if n < 200 or len({a["model"] for a in manifest["anchors"]}) != n:
        raise ValueError("insufficient or duplicate proofs")
    if sys.argv[1:] == ["--write-anchors"]:
        path.write_text(json.dumps(manifest, indent=2) + "\n")
    elif json.loads(path.read_text()) != manifest:
        raise ValueError("anchor drift")
    print(
        f"PASS {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({time.monotonic() - start:.3f}s)"
    )


if __name__ == "__main__":
    main()
