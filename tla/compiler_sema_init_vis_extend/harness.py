"""Shared Z3 SMT harness for compiler_sema_init_vis_extend.

Proofs must be unsat (with sat hypotheses so no proof is vacuous).
Negative controls remove/mutate a guard and must be sat.
[FIND] lines record Z3-witnessed real compiler soundness defects (non-blocking).
"""
import glob
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def locate_z3():
    try:
        import z3  # noqa: F401
        return z3
    except ImportError:
        pass
    candidates = []
    if os.environ.get("Z3_PYTHONPATH"):
        candidates.append(os.environ["Z3_PYTHONPATH"])
    candidates.append(str(HERE / ".deps"))
    candidates.append(str(HERE / ".tools"))
    # Check parent cjcj-formal tree if integrated under llvm_smt/
    if len(HERE.parents) >= 2:
        formal = HERE.parents[1]
        for pattern in ("*/*/.deps", "*/*/.tools"):
            candidates.extend(sorted(str(p) for p in formal.glob(pattern)))
    # Check local formal toolchain venvs
    candidates.extend(sorted(glob.glob("/tmp/cjcj_ext_tools/v/lib/python*/site-packages")))
    for place in candidates:
        if place and (Path(place) / "z3").is_dir():
            if place not in sys.path:
                sys.path.insert(0, place)
            import z3
            return z3
    sys.stderr.write("z3 is not installed: run `pip install z3-solver` or set Z3_PYTHONPATH\n")
    sys.exit(3)


z3 = locate_z3()
failures = []
counts = {"PROOF": 0, "CONTROL": 0, "FIND": 0}
findings = []


def _check(constraints):
    solver = z3.Solver()
    solver.set(timeout=15000)
    solver.add(*constraints)
    res = solver.check()
    model = solver.model() if res == z3.sat else None
    return res, model


def _report(kind, name, ok, detail):
    counts[kind] += 1
    if not ok:
        failures.append(name)
    print(f"[{'PASS' if ok else 'FAIL'}] {kind.lower():7} {name}: {detail}")


def prove(name, hypotheses, claim, mutants):
    """Prove hypotheses => claim (unsat), verify hypotheses are sat, and verify each mutant breaks claim (sat)."""
    hyps = list(hypotheses)
    got, _ = _check(hyps + [z3.Not(claim)])
    live, _ = _check(hyps)
    _report("PROOF", name, got == z3.unsat and live == z3.sat, f"{got}, hypotheses {live}")
    assert mutants, f"{name} needs at least one negative control"
    for label, broken in mutants.items():
        mgot, _ = _check(list(broken) + [z3.Not(claim)])
        _report("CONTROL", f"{name} / {label}", mgot == z3.sat, str(mgot))


def find(name, constraints, cite, note):
    """Record a non-blocking real compiler defect witness. Must be sat to confirm witness."""
    counts["FIND"] += 1
    got, model = _check(list(constraints))
    tag = "FIND" if got == z3.sat else "FENCE-STALE"
    findings.append((name, cite, note, tag))
    print(f"[{tag}] {name} ({cite}): {note}")
    return model
