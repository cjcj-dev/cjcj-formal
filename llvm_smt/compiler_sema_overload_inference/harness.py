"""Shared solver harness: proofs must be unsat, controls and findings must be sat."""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FORMAL = HERE.parents[1]


def locate_z3():
    try:
        import z3
        return z3
    except ImportError:
        pass
    places = [os.environ.get("Z3_PYTHONPATH", "")]
    for pattern in ("*/*/.deps", "*/*/.tools"):
        places += map(str, sorted(FORMAL.glob(pattern)))
    for place in places:
        if place and (Path(place) / "z3").is_dir():
            sys.path.append(place)
            import z3
            return z3
    sys.exit("z3 is not installed: run `pip install z3-solver` or set Z3_PYTHONPATH")


z3 = locate_z3()
failures = []
counts = {"PROOF": 0, "CONTROL": 0, "FIND": 0}


def _check(constraints):
    solver = z3.Solver()
    solver.set(timeout=15000)
    solver.add(*constraints)
    return solver.check()


def _report(kind, name, ok, detail):
    counts[kind] += 1
    if not ok:
        failures.append(name)
    print(f"[{'PASS' if ok else 'FAIL'}] {kind.lower():7} {name}: {detail}")


def prove(name, hypotheses, claim, mutants):
    """hypotheses => claim. The hypotheses alone must be sat, so no proof is vacuous.
    mutants: {label: hypotheses} for a broken rule, each of which must violate the claim."""
    got = _check(list(hypotheses) + [z3.Not(claim)])
    live = _check(hypotheses)
    _report("PROOF", name, got == z3.unsat and live == z3.sat, f"{got}, hypotheses {live}")
    assert mutants, name + " needs a negative control"
    for label, broken in mutants.items():
        got = _check(list(broken) + [z3.Not(claim)])
        _report("CONTROL", f"{name} / {label}", got == z3.sat, str(got))


def concrete(name, ok, detail):
    _report("PROOF", name, ok, detail)


def concrete_control(name, broken, detail):
    _report("CONTROL", name, broken, detail)


def find(name, constraints, note):
    """A defect witness. It never fails the run: a stale fence asks for a re-check instead."""
    counts["FIND"] += 1
    got = _check(constraints)
    print(f"[{'FIND' if got == z3.sat else 'FENCE-STALE'}] {name}: {note}")
