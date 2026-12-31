#!/usr/bin/env python3
"""Replay against frozen postconditions. --generate is for reviewed rebaselines."""

import sys

sys.dont_write_bytecode = True
import time

START = time.monotonic()
import json
import multiprocessing as mp
import os
import re
from collections import Counter

from inventory import BASE, HERE, FINDING_SITES, SUITE, anchor, files, index, locate, parse, read
from extract import bounded_access, declarations, dispatches, transfer, Unsupported
from laws import LAWS
from cjparse import PErr
import vcgen as vc


def candidates(r, fn, text, decls, old):
    key = r["qualified"]
    if old is None or old["kind"] == "bounds":
        for d in bounded_access(fn, decls, text):
            if old and (d["line"] != old["line"] or d["access"] != old["access"]):
                continue
            yield d, vc.bounds(d)
        if old:
            return
    if key not in LAWS and (old is None or old["kind"] != "transfer"):
        for d in dispatches(fn, decls, text):
            if old and (old["kind"] != d["kind"] or old["line"] != d["line"]):
                continue
            c = old or vc.table(d)
            yield c, vc.dispatch(d, c)
            if old:
                return
    if old is None or old["kind"] == "transfer":
        stores = transfer(fn, decls, text)
        if stores:
            try:
                c = old or vc.project(stores)
                for check in vc.transfer(stores, c, key):
                    yield c, check
            except Unsupported:
                if old:
                    raise


def analyze(rel):
    source, rows, choices = read(rel, prior.get(rel, []))
    lines = source.splitlines()
    nl = [m.start() for m in re.finditer("\n", source)]

    decls = declarations(source, rows)
    counts = Counter(total=len(rows), remaining=len(choices))
    results = []
    for r in choices:
        if r["qualified"] in FINDING_SITES.get(rel, ()):
            counts["known findings"] += 1
            continue
        a = anchor(rel, r, rows, lines)
        if not a:
            counts["no anchor"] += 1
            continue
        model = a["model"]
        if plan is not None and model not in plan:
            continue
        if locate(rows, a) is not r:
            raise RuntimeError(a)
        old = plan[model] if plan is not None else None
        try:
            fn, text = parse(source, r, nl)
        except PErr:
            if old:
                raise RuntimeError(("unsupported syntax", model))
            counts["unsupported syntax"] += 1
            continue
        try:
            for c, check in candidates(r, fn, text, decls, old):
                if old and check.change != old["mutation"]:
                    continue
                if not old and c["kind"] == "bounds" and solver.check(check.fixed) != vc.z.unsat:
                    counts["insufficient local facts"] += 1
                    continue
                why = solver.prove(check)
                if why == "proved":
                    counts["law" if r["qualified"] in LAWS else c["kind"]] += 1
                    results.append((a, dict(c, mutation=check.change), check.summary, check.change))
                    break
                counts[why] += 1
            else:
                if old or r["qualified"] in LAWS:
                    raise RuntimeError("anchored proof or mutation failed")
                counts["unselected"] += 1
        except Exception as exc:
            raise RuntimeError(model) from exc
    return counts, results


def setup(base, contracts):
    global prior, plan, solver
    prior = base
    plan = contracts
    solver = vc.Checks()


def main():
    generate = sys.argv[1:] == ["--generate"]
    if sys.argv[1:] and not generate:
        raise SystemExit("usage: run.py [--generate]")
    baseline = index(BASE)
    path = HERE / "contracts.json"
    manifest = HERE / "anchors.json"
    contracts = None if generate else json.loads(path.read_text())
    inventory = list(files())
    if set(baseline) - set(inventory):
        raise RuntimeError("missing baseline source")
    stats = Counter()
    anchors = []
    new = {}
    log = []
    with mp.Pool(min(20, os.cpu_count() or 1), setup, (baseline, contracts)) as pool:
        for counts, results in pool.imap(analyze, inventory):
            stats.update(counts)
            for a, c, summary, change in results:
                m = a["model"]
                if m in new:
                    raise RuntimeError("duplicate " + m)
                anchors.append(a)
                new[m] = c
                log.extend(
                    [
                        f"[PASS] {m}/fixed: z3 UNSAT ({summary})",
                        f"[PASS] {m}/neg: z3 SAT ({change})",
                    ]
                )
    obj = dict(suite=SUITE, repo="cjcj", anchors=anchors)
    n = len(new)
    base = sum(map(len, baseline.values()))
    if n < 2800 or (base + n) * 10 <= stats["total"] * 9:
        raise RuntimeError(("coverage", base, n, stats))
    if generate:
        print(stats, file=sys.stderr)
        path.write_text(
            "{\n"
            + ",\n".join(json.dumps(k) + ": " + json.dumps(v) for k, v in new.items())
            + "\n}\n"
        )
        manifest.write_text(json.dumps(obj, indent=2) + "\n")
        print("Generated", n, "contracts")
        return
    if contracts != new or obj != json.loads(manifest.read_text()):
        raise RuntimeError("contract or anchor set drift")
    print("\n".join(log), flush=True)
    print(
        f"PASS {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({time.monotonic() - START:.3f}s)"
    )


if __name__ == "__main__":
    main()
