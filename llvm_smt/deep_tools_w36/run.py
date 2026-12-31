#!/usr/bin/env python3
from paired_smt import check_z3
import sys

sys.dont_write_bytecode = True
if not __debug__:
    raise RuntimeError("Source shape assertions require Python without -O")
import time

start = time.monotonic()
import json
from z3 import Solver, sat, unsat
from vcgen import HOME, REPO, SUITE, bodies, cases, findings

# Loading each model module registers its VCs against actual source spans.
import versions, build, formatting, controls, protocol  # noqa: F401
import cjdoc_spec


def replay():
    cjdoc_spec.verify()
    if len(cases) < 150:
        raise ValueError("incomplete proof inventory")
    manifest = dict(suite=SUITE, repo=REPO, anchors=[r[0] for r in cases.values()])
    for file, data in [("anchors.json", manifest), ("slices.json", bodies)]:
        p = HOME / file
        if sys.argv[1:] == ["--generate"]:
            p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        elif json.loads(p.read_text()) != data:
            raise ValueError(file + " drifted. Review source, symbols and VC lowering.")
    solver = Solver()
    solver.set(timeout=5000)
    for name, (anchor, pre, bad, control, mutation) in cases.items():
        solver.push()
        solver.add(pre)
        for suffix, vc, expected, desc in [
            ("fixed", bad, unsat, name.replace("_", " ")),
            ("neg", control, sat, mutation),
        ]:
            solver.push()
            solver.add(vc)
            result = check_z3(solver)
            if result != expected:
                print(
                    f"[FAIL] {name}/{suffix} {result}",
                    solver.model() if result == sat else solver.reason_unknown(),
                    file=sys.stderr,
                )
                return 1
            print(f"[PASS] {name}/{suffix}: z3 {str(result).upper()} ({desc})")
            solver.pop()
        solver.pop()
    for name, (file, line, symbol, pre, fields) in findings.items():
        solver.push()
        solver.add(*pre)
        if check_z3(solver) != sat:
            raise ValueError("counterexample drift " + name)
        if "--witnesses" in sys.argv:
            print(
                file,
                line,
                symbol,
                name,
                {k: str(solver.model().eval(v, model_completion=True)) for k, v in fields.items()},
                file=sys.stderr,
            )
        solver.pop()
    n = len(cases)
    print(
        f"PASS {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({time.monotonic() - start:.3f}s)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(replay())
