#!/usr/bin/env python3
"""Replay every contract from current production sources. `--generate` freezes contracts for uncovered bodies."""
import sys

sys.dont_write_bytecode = True
import time

START = time.monotonic()
import hashlib
import json
import multiprocessing
import os
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import z3 as z

import cfront
import cjrun
import laws
import native
from inventory import FORMAL, ROOT, read, resolve

HERE = Path(__file__).resolve().parent
SUITE, REPO = "vcgen_stdx_crypto_tls", "cangjie-stdx"


@lru_cache(None)
def loaded(rel):
    src, rows = read(rel)
    return src, src.split("\n"), rows


def anchor(rel, row):
    _, lines, rows = loaded(rel)
    a = cjrun.anchor(rel, lines, row)
    a["model"] = re.sub(r"_cj$", "", a["model"]) if rel.endswith(".cj") else a["model"].replace("cj_", "c_", 1)[:-3]
    if row["kind"] == "native":
        for name in (row["name"], row["qualified"]):
            if resolve(rows, name, {row["line"]}) == ([row], "matched"):
                a["symbol"] = name
                break
    if resolve(rows, a["symbol"], {a["line"]}) != ([row], "matched"):
        raise LookupError("ambiguous selector " + a["model"])
    return a


# ---- primary constructors: `let`/`var` parameters are implicit field stores
def members(rel, row, drop=None):
    src, lines, _ = loaded(rel)
    text = re.sub(r"//[^\n]*", "", "\n".join(lines[row["line"] - 1:row["end_line"]]))
    owner = row["qualified"].split(".")[-2]
    i = text.index("(", re.search(r"\b" + owner + r"\b", text).start())
    d, cur, out = 0, "", []
    for ch in text[i:]:
        d += (ch in "([{<") - (ch in ")]}") - (ch == ">" and not cur.endswith("-"))
        if d == 0:
            break
        if ch == "," and d == 1:
            out.append(cur)
            cur = ""
        elif not (ch == "(" and d == 1 and not cur):
            cur += ch
    out.append(cur)
    found = []
    for p in out:
        m = re.match(r"\s*(?:(?:public|private|protected|internal)\s+)?(let|var)?\s*(\w+)!?\s*:\s*(.+?)\s*$", p, re.S)
        if m:
            found.append([m[2], bool(m[1]) and m[2] != drop, " ".join(m[3].split())])
    return found


def primary(rel, row, contract):
    """Object state is an array over field identities. Every stored parameter lands in its own field; others are framed."""
    fields = [n for n, stored, _ in contract["parameters"] if stored]
    idx = {n: i for i, n in enumerate(sorted(fields))}

    def bad(params):
        obj0 = obj = z.Array("object", z.BitVecSort(16), z.BitVecSort(64))
        for n, stored, _ in params:
            if stored:
                obj = z.Store(obj, z.BitVecVal(idx.get(n, len(idx) + 1), 16), z.BitVec("arg_" + n, 64))
        other = z.BitVec("other", 16)
        return z.Or(*[z.Select(obj, z.BitVecVal(i, 16)) != z.BitVec("arg_" + n, 64) for n, i in idx.items()],
                    z.And(z.UGE(other, len(idx)), z.Select(obj, other) != z.Select(obj0, other)))

    source = members(rel, row)
    if source != contract["parameters"] or native.solve(bad(source))[0] != z.unsat:
        raise RuntimeError("primary constructor drift")
    if native.solve(bad(members(rel, row, contract["drop"])))[0] != z.sat:
        raise RuntimeError("surviving mutant")


# ---- workers
def setup(plan, targets):
    global PLAN
    PLAN = plan
    cjrun.setup(None if plan is None else {k + "_cj": v for k, v in plan.items() if v["kind"] not in ("native", "law", "primary")})
    cjrun.TARGET = targets


def text(c):
    if c["kind"] == "law":
        return laws.SPEC[c["name"]][0], "source operator mutation " + " ".join(map(str, c["mutant"]))
    if c["kind"] == "primary":
        return "each let/var parameter is stored in its own field and other state is framed", f"parameter {c['drop']} loses its field"
    return native.summary(c), f"{c['mutant'][0]} #{c['mutant'][1]}"


def ast(rel, row):
    return cfront.function(loaded(rel)[0], row, rel)


def finder(rel):
    return lambda name: ast(rel, next(s for s in loaded(rel)[2] if s["name"] == name and s["has_body"]))


def work(task):
    rel, picks = task
    out, stats, notes = [], Counter(), []
    if picks is None:
        stats, data = cjrun.analyze(rel)
        for a, c, summary, change in data:
            a["model"] = a["model"][:-3]
            out.append((a, c, summary, change))
        return out, stats, notes
    rows = {(s["line"], s["qualified"]): s for s in loaded(rel)[2]}
    for key in picks:
        row = rows[tuple(key)]
        a = anchor(rel, row)
        c = PLAN[a["model"]] if PLAN is not None else None
        try:
            if row["kind"] == "primary init":
                if c is None:
                    ps = members(rel, row)
                    c = dict(kind="primary", parameters=ps, drop=next(n for n, s, _ in ps if s))
                primary(rel, row, c)
            elif c["kind"] == "law" if c else row["name"] in laws.SPEC:
                m = laws.verify(row["name"], *ast(rel, row), finder(rel), c and c["mutant"])
                c = c or dict(kind="law", name=row["name"], mutant=m)
            elif c is None:
                c, why, opened, leaks = native.generate(*ast(rel, row))
                if c is None:
                    raise ValueError(why)
            else:
                native.verify(*ast(rel, row), c)
        except Exception as e:
            if PLAN is not None:
                raise RuntimeError(f"{a['model']}: {e!r}") from e
            notes.append([rel, row["line"], row["qualified"], repr(e)[:160]])
            continue
        stats[c["kind"]] += 1
        out.append((a, c, *text(c)))
    return out, stats, notes


def targets():
    """Bodied L0/L1 declarations in the installed coverage summary."""
    data = json.loads((FORMAL / "engines/symbol_coverage_engine/coverage_summary.json").read_text())
    for rel, f in data["repos"][REPO]["by_file"].items():
        for s in f["symbols"]:
            if s["has_body"] and s["level"] in ("L0", "L1"):
                yield rel, s


def tasks(items):
    """items: (rel, line, qualified, kind). Heavy native files are split so the pool stays busy."""
    cj, rest = set(), defaultdict(list)
    for rel, line, q, engine in items:
        if engine == "cj":
            cj.add(rel)
        else:
            rest[rel].append((line, q))
    out = [(r, v[i:i + 4]) for r, v in sorted(rest.items()) for i in range(0, len(v), 4)]
    return out + [(r, None) for r in sorted(cj)]


def main():
    generate = sys.argv[1:] == ["--generate"]
    if not generate and sys.argv[1:]:
        raise SystemExit("usage: run.py [--generate]")
    if generate:
        held = {(h["anchor"]["file"], h["anchor"]["line"]) for h in json.loads((HERE / "held_back.json").read_text())}
        plan, todo = None, [(r, s) for r, s in targets() if (r, s["line"]) not in held]
        want = {(r, s["line"], s["qualified"]) for r, s in todo}
        items = [(r, s["line"], s["qualified"], "cj" if r.endswith(".cj") else "native") for r, s in todo]
        old = None
    else:
        plan, want = json.loads((HERE / "contracts.json").read_text()), None
        old = json.loads((HERE / "anchors.json").read_text())
        items = [(a["file"], a["line"], c["qualified"] if "qualified" in c else None, "cj" if c["kind"] not in ("native", "law", "primary") else "native")
                 for a in old["anchors"] for c in [plan[a["model"]]]]
    files = sorted({i[0] for i in items})
    digest = lambda: {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in files}
    before, found, stats, notes = digest(), {}, Counter(), []

    def collect(results):
        for data, counts, missed in results:
            stats.update(counts)
            notes.extend(missed)
            for a, c, summary, change in data:
                if a["model"] in found:
                    raise RuntimeError("duplicate model " + a["model"])
                found[a["model"]] = a, c, summary, change

    with multiprocessing.Pool(min(24, os.cpu_count() or 1), setup, (plan, want)) as pool:
        collect(pool.imap_unordered(work, tasks(items), chunksize=1))
        if generate:  # Second pass: empty primary constructors the statement front end cannot describe.
            done = {(a["file"], a["line"]) for a, *_ in found.values()}
            left = [(r, s["line"], s["qualified"], "primary") for r, s in todo if s["kind"] == "primary init" and (r, s["line"]) not in done]
            collect(pool.imap_unordered(work, tasks(left), chunksize=1))
    if digest() != before:
        raise RuntimeError("source changed during replay")
    order = sorted(found, key=lambda m: (found[m][0]["file"], found[m][0]["line"], m))
    if generate:
        names = {(r, s["line"]): s["qualified"] for r, s in todo}
        for m in order:
            a, c = found[m][:2]
            if c["kind"] in ("native", "law", "primary"):
                c["qualified"] = names[a["file"], a["line"]]
        used = {found[m][0]["file"] for m in order}
        manifest = dict(suite=SUITE, repo=REPO, anchors=[found[m][0] for m in order], source_sha256={p: h for p, h in before.items() if p in used})
        (HERE / "anchors.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
        (HERE / "contracts.json").write_text("{\n" + ",\n".join(json.dumps(m) + ": " + json.dumps(found[m][1], ensure_ascii=False) for m in order) + "\n}\n")
        done = {(found[m][0]["file"], found[m][0]["line"]) for m in order}
        why = {(n[0], n[1]): n[3] for n in notes}
        gap = [[r, s["line"], s["qualified"], s["branches"], why.get((r, s["line"]), "no obligation in the Cangjie front end")] for r, s in todo if (r, s["line"]) not in done]
        (HERE / "uncovered.json").write_text(json.dumps(gap, indent=1) + "\n")
        print(len(order), "contracts;", len(gap), "uncovered;", dict(stats), f"{time.monotonic() - START:.1f}s")
        return
    if set(found) != set(plan) or [found[m][0] for m in order] != old["anchors"] or before != old["source_sha256"]:
        raise RuntimeError("anchor, contract or source mismatch")
    for m in order:
        if found[m][1] != plan[m]:
            raise RuntimeError("contract mismatch " + m)
    print("\n".join(line for m in order for line in (f"[PASS] {m}/fixed: z3 UNSAT ({found[m][2]})", f"[PASS] {m}/neg: z3 SAT ({found[m][3]})")))
    print(f"PASS {SUITE}: {len(order)} proofs UNSAT, {len(order)} negative controls caught ({time.monotonic() - START:.3f}s)", flush=True)


if __name__ == "__main__":
    main()
