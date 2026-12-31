#!/usr/bin/env python3
"""Replay fixed postconditions against live sources. Generation is opt-in."""
import sys
sys.dont_write_bytecode=True
import json
import argparse
import time
from collections import Counter
from inventory import HERE, SUITE, REPO, candidates
from transfers import materialize
from extract import extract, Unsupported
from vcgen import projection, generate, Checks


def load(name):
    return json.loads((HERE/name).read_text())


def main():
    start=time.monotonic()
    args=argparse.ArgumentParser()
    args.add_argument("--generate",action="store_true",help="replace the reviewed contract and anchor snapshots")
    args.add_argument("--smt",metavar="MODEL")
    args.add_argument("--mutant",action="store_true")
    opt=args.parse_args()
    if opt.generate and opt.smt:
        args.error("choose generation or SMT export")
    manifest=dict(suite=SUITE,repo=REPO,anchors=[])
    contracts={} if opt.generate else load("contracts.json")
    expected=None if opt.generate else load("anchors.json")
    checks=Checks()
    seen=set()
    skipped=Counter()
    for anchor,row,body in candidates():
        model=anchor["model"]
        if opt.smt and opt.smt!=model:
            continue
        if not opt.generate and model not in contracts:
            continue
        if model in seen or not anchor["symbol"]:
            raise ValueError(anchor)
        try:
            reg=materialize(extract(row,body),row["qualified"])
        except Unsupported as e:
            if not opt.generate:
                raise
            skipped[str(e)]+=1
            continue
        seen.add(model)
        manifest["anchors"].append(anchor)
        if opt.generate:
            contracts[model]=projection(reg)
        try:
            vc=generate(reg,contracts[model],row["qualified"])
            change,mutant=checks.prove(vc)
        except Exception:
            print(f"FAILED {anchor}",file=sys.stderr)
            raise
        if opt.smt:
            import z3
            s=z3.Solver()
            s.set(timeout=5000)
            s.add(mutant if opt.mutant else vc.fixed)
            print("(set-option :timeout 5000)")
            print(s.to_smt2())
            return
        print(f"[PASS] {model}/fixed: z3 UNSAT ({vc.summary})")
        print(f"[PASS] {model}/neg: z3 SAT ({change})")
    n=len(seen)
    if opt.smt:
        args.error("no such model")
    if n<550 or contracts.keys()!=seen:
        raise ValueError("incomplete coverage or missing models")
    if opt.generate:
        print("Excluded:",skipped,file=sys.stderr)
        (HERE/"anchors.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n")
        (HERE/"contracts.json").write_text("{\n"+",\n".join(json.dumps(k)+": "+json.dumps(v,ensure_ascii=False) for k,v in contracts.items())+"\n}\n")
    elif manifest!=expected:
        raise ValueError("anchor drift")
    print(f"PASS {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({time.monotonic()-start:.3f}s)")


if __name__=="__main__":
    main()
