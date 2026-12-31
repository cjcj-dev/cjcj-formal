#!/usr/bin/env python3
"""Compile from production sources on every replay; fail closed on drift."""

import sys

sys.dont_write_bytecode = True
import time

START = time.monotonic()
import hashlib
import json
import multiprocessing
import os
import re
from collections import Counter
from pathlib import Path

from inventory import files, read, resolve, ROOT
from obligations import special
from flow import flows, trace, flatten
from syntax import bodies
from vcgen import (
    Checks,
    decisions,
    dispatch,
    protected,
    safety,
    specification,
    transfer,
    transfers,
)

HERE = Path(__file__).resolve().parent
SUITE = "vcgen_stdx_cj"
REPO = "cangjie-stdx"


def anchor(rel, lines, row):
    name = row["name"]
    if row["kind"] == "operator func":
        name = row["signature"].split("(")[0]
    elif row["kind"] == "~init":
        name = "~init("
    slug = re.sub(r"\W", "_", row["qualified"])
    key = hashlib.sha256(rel.encode()).hexdigest()[:10]
    return dict(
        model=f"cj_{key}_{row['line']}_{slug}_cj",
        repo=REPO,
        file=rel,
        line=row["line"],
        symbol=name,
        pattern=lines[row["line"] - 1].strip()[:80],
    )


def options(rel, row, body, old):
    vc = special(rel, row, body)
    if vc:
        yield dict(kind="spec", property=vc.summary), vc
        return
    for c in protected(body):
        if old is None or old == c:
            yield c, safety(row, c)
    for region in decisions(row, body):
        k, line, _, _ = region
        if old is not None and (k != old["kind"] or line != old["line"]):
            continue
        c = old or specification(region)
        yield c, dispatch(row, region, c)
    for actual in transfers(row, body):
        if old is not None and old["kind"] != actual["kind"]:
            continue
        c = old or actual
        yield c, transfer(row, actual, c)
    for actual in flows(body):
        if old is not None and (old["kind"] != "flow" or old["line"] != actual["line"]):
            continue
        c = old or dict(kind="flow", line=actual["line"], events=flatten(actual["ops"]))
        yield c, trace(actual, c)


def analyze(rel):
    src, rows = read(rel)
    lines = src.splitlines()
    data = []
    stats = Counter(total=len(rows))
    for row, body in bodies(src, rows):
        stats["bodies"] += 1
        # A primary constructor is spelled by the class name. Its synthetic
        # engine name 'init' has no lexical anchor on the declaration.
        if row["kind"] == "primary init":
            stats["unspelled primary init"] += 1
            continue
        a = anchor(rel, lines, row)
        model = a["model"]
        matches, status = resolve(rows, a["symbol"], {a["line"]})
        if status != "matched" or matches != [row]:
            stats[status] += 1
            continue
        if PLAN is not None and model not in PLAN:
            continue
        old = PLAN.get(model) if PLAN is not None else None
        for c, vc in options(rel, row, body, old):
            reason = SOLVER.prove(vc)
            if reason == "proved":
                stats[c["kind"]] += 1
                data.append((a, c, vc.summary, vc.change))
                break
            if old is not None or c["kind"] == "spec":
                raise RuntimeError((model, reason, c))
            stats["rejected " + reason] += 1
        else:
            if old is not None:
                raise RuntimeError(("missing VC", model))
    return stats, data


def setup(plan):
    global PLAN, SOLVER
    PLAN = plan
    SOLVER = Checks()


def main():
    generate = sys.argv[1:] == ["--generate"]
    if not generate and sys.argv[1:]:
        raise SystemExit("usage: run.py [--generate]")
    manifest = HERE / "anchors.json"
    contracts = HERE / "contracts.json"
    plan = None if generate else json.loads(contracts.read_text())
    paths = list(files())
    snapshots = {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in paths}
    stats = Counter()
    new = {}
    anchors = []
    lines = []
    with multiprocessing.Pool(min(12, os.cpu_count() or 1), setup, (plan,)) as pool:
        for counts, entries in pool.imap(analyze, paths):
            stats.update(counts)
            for a, c, summary, change in entries:
                model = a["model"]
                if model in new:
                    raise RuntimeError(model)
                new[model] = c
                anchors.append(a)
                lines.extend(
                    [
                        f"[PASS] {model}/fixed: z3 UNSAT ({summary})",
                        f"[PASS] {model}/neg: z3 SAT ({change})",
                    ]
                )
    if any(hashlib.sha256((ROOT / p).read_bytes()).hexdigest() != v for p, v in snapshots.items()):
        raise RuntimeError("source changed during replay")
    obj = dict(suite=SUITE, repo=REPO, anchors=anchors, source_sha256=snapshots)
    n = len(anchors)
    if generate:
        print(stats, file=sys.stderr)
        manifest.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")
        contracts.write_text(
            "{\n"
            + ",\n".join(
                json.dumps(k) + ": " + json.dumps(v, ensure_ascii=False) for k, v in new.items()
            )
            + "\n}\n"
        )
        print(f"Generated {n} contracts", file=sys.stderr)
        return
    if obj != json.loads(manifest.read_text()) or new != plan or n < 5572:
        raise RuntimeError(("anchor, coverage or contract mismatch", n, stats))
    print("\n".join(lines), flush=True)
    print(
        f"PASS {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({time.monotonic() - START:.3f}s)"
    )


if __name__ == "__main__":
    main()
