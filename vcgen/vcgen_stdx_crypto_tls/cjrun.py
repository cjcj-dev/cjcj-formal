"""Cangjie half: Wave 34 front end, applied to the crypto and net/tls trees it excluded."""

import sys

sys.dont_write_bytecode = True
import hashlib
import re
from collections import Counter

from inventory import read, resolve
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

REPO = "cangjie-stdx"


def anchor(rel, lines, row):
    name = row["name"]
    if row["kind"] == "operator func":
        name = row["signature"].split("(")[0]
    elif row["kind"] == "~init":
        name = "~init("
    elif row["kind"] == "primary init":
        name = row["qualified"]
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
        if TARGET is not None and (rel, row["line"], row["qualified"]) not in TARGET:
            stats["already covered"] += 1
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


TARGET = None


def setup(plan):
    global PLAN, SOLVER
    PLAN = plan
    SOLVER = Checks()
