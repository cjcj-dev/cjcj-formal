"""Strict proof bookkeeping: a proof must be unsat, a negative control must be sat.

`unknown` (including a timeout) fails in both directions.
"""
import z3

TIMEOUT_MS = 15000


class Suite:
    def __init__(self):
        self.failures = []
        self.counts = {"proof": 0, "control": 0, "fence": 0, "bounded": 0}

    def _solve(self, constraints):
        solver = z3.Solver()
        solver.set("timeout", TIMEOUT_MS)
        solver.add(*constraints)
        return solver.check(), solver

    def _record(self, kind, name, ok, detail):
        self.counts[kind] += 1
        print(f"[{'PASS' if ok else 'FAIL'}] {kind:7} {name}: {detail}")
        if not ok:
            self.failures.append(name)

    def prove(self, name, hypotheses, goal):
        """hypotheses must be satisfiable (no vacuous proof) and entail goal."""
        live, _ = self._solve(hypotheses)
        result, solver = self._solve([*hypotheses, z3.Not(goal)])
        detail = f"{result} (hypotheses {live})"
        if result == z3.sat:
            detail += f" counterexample {solver.model()}"
        self._record("proof", name, result == z3.unsat and live == z3.sat, detail)

    def control(self, name, hypotheses, goal):
        """The same goal over a broken rule must have a counterexample."""
        result, _ = self._solve([*hypotheses, z3.Not(goal)])
        self._record("control", name, result == z3.sat, f"{result} on the mutated rule")

    def fence(self, name, hypotheses, goal, finding):
        """A known defect: the transcribed rule itself has a counterexample."""
        result, solver = self._solve([*hypotheses, z3.Not(goal)])
        self._record("fence", name, result == z3.sat, f"{result}")
        if result == z3.sat:
            print(f"[FIND] {finding}")
            print(f"       model: {solver.model()}")

    def check(self, kind, name, ok, detail):
        self._record(kind, name, ok, detail)
