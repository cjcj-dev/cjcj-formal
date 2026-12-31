#!/usr/bin/env python3
"""Replay the frozen source contracts. Run with --generate only to rebaseline."""

import sys

sys.dont_write_bytecode = True
import argparse
import hashlib
import json
import os
import re
import time
from collections import Counter
from itertools import chain
from multiprocessing import Pool

from inventory import FINDING_SITES, HERE, declarations, files, resolve
from properties_cj import specialized
from regions import Unsupported, candidates
from vcgen import contract, verify, z

SUITE = "vcgen_cjcj_frontend"


def init():
    global solver
    solver = z.Solver()
    solver.set(timeout=5000)


def anchor(f, r, rows, lines):
    if r["kind"] == "primary init":
        return None
    for symbol in (r["signature"],) if r["kind"] == "operator func" else (r["name"], r["qualified"], r["signature"]):
        hits, status = resolve(rows, symbol, {r["line"]})
        if status == "matched" and hits == [r]:
            if symbol == r["signature"] and symbol not in lines[r["line"] - 1]:
                continue
            break
    else:
        return
    model = (
        f.split("/")[1]
        + "_"
        + re.sub("[^a-zA-Z0-9_]", "_", r["name"])[:44]
        + "_"
        + hashlib.sha256((f + ":" + str(r["line"]) + ":" + r["qualified"]).encode()).hexdigest()[
            :12
        ]
    )
    return dict(
        model=model,
        repo="cjcj",
        file=f,
        line=r["line"],
        symbol=symbol,
        pattern=lines[r["line"] - 1].strip()[:84],
    )


def clean(s):
    return " ".join(s.split())[:165].replace("(", "[").replace(")", "]")


def process(job):
    f, expected = job
    src, rows = declarations(f)
    lines = src.splitlines()
    counts = Counter()
    output = []
    gen = expected is None
    pending = {} if gen else {a["model"]: (a, p) for a, p in expected}
    for r in rows:
        if not r["has_body"]:
            continue
        counts["concrete"] += 1
        if r["qualified"] in FINDING_SITES.get(f, ()):
            continue
        a = anchor(f, r, rows, lines)
        if a is None:
            continue
        ident = a["model"]
        if not gen and ident not in pending:
            continue
        if not gen:
            old, spec = pending.pop(ident)
            if old != a:
                raise ValueError(("anchor drift", old, a))
            target, k, line, mode, post = spec
        try:
            for i, c in enumerate(chain(specialized(f, r, src), candidates(r, src))):
                if gen and i >= 12:
                    break
                if not gen:
                    if i != target:
                        continue
                    if c[:2] != [k, line]:
                        raise ValueError(("region drift", a, c[:2]))
                else:
                    post = contract(c)
                for m in [1, -1] if gen else [mode]:
                    try:
                        res = verify(solver, c, post, m)
                    except Unsupported:
                        res = "unsupported"
                    if isinstance(res, tuple):
                        summary, mutation = res
                        output.append(
                            (a, [i, c[0], c[1], m, post], clean(summary), clean(mutation))
                        )
                        counts[c[0]] += 1
                        break
                    if not gen:
                        raise ValueError((a, res, c[:2]))
                    counts["attempt_" + res + "_" + c[0]] += 1
                    if res != "survived":
                        break
                if isinstance(res, tuple):
                    break
            else:
                if not gen:
                    raise ValueError(("missing region", a))
        except Unsupported:
            if not gen:
                raise
            counts["unsupported"] += 1
        except Exception as exc:
            raise RuntimeError((f, r["qualified"], r["line"])) from exc
    if pending:
        raise ValueError(("missing declarations", list(pending)[:3]))
    return output, counts


def main():
    start = time.monotonic()
    ap = argparse.ArgumentParser()
    ap.add_argument("--generate", action="store_true", help="replace contracts and anchors")
    ap.add_argument("--jobs", type=int, default=min(12, os.cpu_count() or 1))
    opts = ap.parse_args()
    af = HERE / "anchors.json"
    cf = HERE / "contracts.json"
    jobs = {f: None for f in files()}
    if not opts.generate:
        data = json.loads(af.read_text())
        specs = json.loads(cf.read_text())
        if (data["suite"], data["repo"]) != (SUITE, "cjcj"):
            raise ValueError("wrong suite")
        for a in data["anchors"]:
            f = a["file"]
            if jobs[f] is None:
                jobs[f] = []
            jobs[f].append((a, specs.pop(a["model"])))
        if specs:
            raise ValueError("orphan specifications")
        jobs = {f: batch or [] for f, batch in jobs.items()}
    counts = Counter()
    anchors = []
    specs = {}
    with Pool(opts.jobs, initializer=init) as pool:
        for items, cnt in pool.imap(process, jobs.items(), chunksize=2):
            counts.update(cnt)
            for a, s, desc, mut in items:
                name = a["model"]
                if name in specs:
                    raise ValueError("duplicate model " + name)
                specs[name] = s
                anchors.append(a)
                print(
                    f"[PASS] {name}/fixed: z3 UNSAT ({s[1]} L{s[2]} {desc})\n[PASS] {name}/neg: z3 SAT ({mut})"
                )
    n = len(anchors)
    if opts.generate:
        print(dict(counts), file=sys.stderr)
    if n < 8000 or n * 100 < counts["concrete"] * 65:
        raise ValueError(("coverage", n))
    if opts.generate:
        af.write_text(json.dumps(dict(suite=SUITE, repo="cjcj", anchors=anchors), indent=2) + "\n")
        cf.write_text(
            "{\n"
            + ",\n".join(
                json.dumps(k) + ": " + json.dumps(v, ensure_ascii=False) for k, v in specs.items()
            )
            + "\n}\n"
        )
    elif anchors != data["anchors"]:
        raise ValueError("noncanonical manifest")
    print(
        f"PASS {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({time.monotonic() - start:.3f}s)"
    )


if __name__ == "__main__":
    main()
