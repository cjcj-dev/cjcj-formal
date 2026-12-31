#!/usr/bin/env python3
"""Regenerate implementation VCs from live files on every replay."""

import sys

sys.dont_write_bytecode = True
import time

START = time.monotonic()
import multiprocessing as mp
import os, json
from collections import Counter
from inventory import HERE, REPO, SUITE, paths, scan, remaining, index, anchor
from frontend import extract
from vcgen import Checker, freeze, check, summary


def setup(prior, contracts):
    global solver, base, plan
    solver = Checker()
    base = prior
    plan = contracts


def analyze(rel):
    src, rows, pkg = scan(rel)
    lines = src.split("\n")
    left = remaining(rows, base.get(rel, []))
    res = []
    for r in left:
        a = anchor(rel, r, rows, lines)
        if not a:
            if r["kind"] != "operator func" or not r["signature"].startswith(
                ("operator func+", "operator func-")
            ):
                raise ValueError((rel, r))
            continue
        model = a["model"]
        try:
            m = extract(src, r)
            c = freeze(m) if plan is None else plan[model]
            check(solver, m, c)
            res.append((a, c, summary(m)))
        except Exception as exc:
            raise RuntimeError(model) from exc
    return len(left), res


def main():
    generate = sys.argv[1:] == ["--generate"]
    if sys.argv[1:] and not generate:
        raise SystemExit("usage: run.py [--generate]")
    prior = index()
    path = HERE / "contracts.json"
    manifest = HERE / "anchors.json"
    plan = None if generate else json.loads(path.read_text())
    files = [p for p in paths() if p.endswith(".cj")]
    anchors = []
    new = {}
    log = []
    count = 0
    with mp.get_context("fork").Pool(min(os.cpu_count() or 1, 12), setup, (prior, plan)) as pool:
        for size, results in pool.imap(analyze, files):
            count += size
            for a, c, desc in results:
                name = a["model"]
                if name in new:
                    raise ValueError(name)
                new[name] = c
                anchors.append(a)
                log.extend(
                    [
                        f"[PASS] {name}/fixed: z3 UNSAT ({desc})",
                        f"[PASS] {name}/neg: z3 SAT (L{c['site']} {c['mutation']})",
                    ]
                )
    n = len(new)
    if count != 1679 or n != count - 10:
        raise RuntimeError(("inventory drift", count, n))
    obj = dict(suite=SUITE, repo=REPO, anchors=anchors)
    if generate:
        path.write_text(
            "{\n"
            + ",\n".join(json.dumps(k) + ": " + json.dumps(v) for k, v in new.items())
            + "\n}\n"
        )
        manifest.write_text(json.dumps(obj, indent=2) + "\n")
        print(n, Counter(c["kind"] for c in new.values()))
        return
    if plan != new or obj != json.loads(manifest.read_text()):
        raise RuntimeError("manifest drift")
    print("\n".join(log), flush=True)
    print(
        f"PASS {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({time.monotonic()-START:.3f}s)"
    )


if __name__ == "__main__":
    main()
