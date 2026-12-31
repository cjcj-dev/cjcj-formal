#!/usr/bin/env python3
"""Replay only. Never infer or update the expected postconditions here."""

import sys

sys.dont_write_bytecode = True
import time

START = time.monotonic()
import json
import multiprocessing as mp
import os
from collections import defaultdict
from inventory import HERE, REPO, SUITE, resolve, scan
from vcgen import Checker, parse
from invariants import extra


def width_set(row, model):
    if (
        "Native" in row["qualified"] + row["signature"]
        or row["kind"] == "native"
        or any(term in str(model) for term in ("'in'", "'un'"))
    ):
        return (32, 64)
    return (64,)


def describe(m):
    if "tests" in m:
        return m["kind"] + " routing, " + str(len(m["actions"])) + " edges to " + m["actions"][0][:42]
    dest = ",".join(d for d, _ in m["values"])[:42]
    source = m["values"][0][1][0][:36]
    if m["kind"] in ("return", "get"):
        return dest + " " + source + " and frame"
    return m["kind"] + " " + dest + " from " + source + " and frame"


def verify_one(checker, src, rel, r, m, c, baseline=False):
    widths = width_set(r, m)
    mutation = checker.verify(m, c, widths)
    extra_name = extra(checker, src, rel, r, m)
    law = extra_name[0] if extra_name else None
    if baseline and law:
        c["law"] = law
    elif c.get("law") != law:
        raise ValueError("changed independent law")
    summary = r["qualified"] + " L" + str(m["site"]) + " " + describe(m)
    if len(widths) > 1:
        summary += " ABI32+64"
    if extra_name:
        summary += ", " + extra_name[0]
        mutation += ", " + extra_name[1]
    return " ".join(summary.split()), " ".join(mutation.split())


def replay(item):
    rel, anchors = item
    src, rows, pkg = scan(rel)
    lines = src.split("\n")
    checker = Checker()
    output = []
    for a in anchors:
        label = a["model"]
        rs, reason = resolve(rows, a["symbol"], {a["line"]})
        if (
            len(rs) != 1
            or reason != "matched"
            or not rs[0]["has_body"]
            or a["pattern"] not in lines[a["line"] - 1]
        ):
            raise RuntimeError((label, rel, reason))
        r = rs[0]
        try:
            m = parse(src, r)
            summary, mutation = verify_one(checker, src, rel, r, m, CONTRACTS[label])
        except Exception as ex:
            raise RuntimeError(f"{label} {rel}:{a['line']} {r['qualified']}: {ex}") from ex
        output.append(
            f"[PASS] {label}/fixed: z3 UNSAT ({summary})\n[PASS] {label}/neg: z3 SAT ({mutation} killed)"
        )
    return output


def pool():
    return mp.get_context("fork").Pool(min(20, len(os.sched_getaffinity(0))))


def main():
    global CONTRACTS
    meta = json.loads((HERE / "anchors.json").read_text())
    CONTRACTS = json.loads((HERE / "contracts.json").read_text())
    if meta["suite"] != SUITE or meta["repo"] != REPO:
        raise ValueError("suite identity")
    groups = defaultdict(list)
    seen = set()
    for a in meta["anchors"]:
        key = a["file"], a["line"], a["symbol"]
        if key in seen or a["repo"] != REPO:
            raise ValueError(key)
        seen.add(key)
        groups[a["file"]].append(a)
    n = len(seen)
    if set(CONTRACTS) != {a["model"] for a in meta["anchors"]} or len(CONTRACTS) != n or not n:
        raise ValueError("manifest and contracts disagree")
    with pool() as workers:
        batches = workers.map(replay, sorted(groups.items(), key=lambda g: -len(g[1])), chunksize=1)
    if sum(map(len, batches)) != n:
        raise RuntimeError("incomplete replay")
    for batch in batches:
        print("\n".join(batch))
    print(
        f"PASS {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({time.monotonic() - START:.3f}s)"
    )


if __name__ == "__main__":
    main()
