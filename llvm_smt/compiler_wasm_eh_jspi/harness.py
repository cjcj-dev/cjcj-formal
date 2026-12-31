"""Small proof harness: proof=unsat under satisfiable hypotheses, control=sat, unknown=failure."""
import z3

TIMEOUT_MS = 15000


class Suite:
    def __init__(self, verbose=False):
        self.verbose = verbose
        self.counts = {"proof": 0, "control": 0, "bounded": 0, "fence": 0}
        self.failures = []
        self.findings = []

    def _solve(self, formulas):
        s = z3.Solver()
        s.set("timeout", TIMEOUT_MS)
        s.add(*formulas)
        r = s.check()
        return r, (s.model() if r == z3.sat else None)

    def _record(self, kind, name, ok, detail=""):
        self.counts[kind] += 1
        if not ok:
            self.failures.append(f"{kind} {name}: {detail}")
        if self.verbose or not ok:
            print(f"  [{'ok' if ok else 'FAIL'}] {kind:8} {name}{'' if ok else ' -- ' + detail}")
        return ok

    def prove(self, name, hyps, goal):
        """hyps => goal; the hypotheses must themselves be satisfiable (no vacuous proof)."""
        h, _ = self._solve(hyps)
        if h != z3.sat:
            return self._record("proof", name, False, f"hypotheses are {h}")
        r, m = self._solve([*hyps, z3.Not(goal)])
        return self._record("proof", name, r == z3.unsat, f"{r} {m}")

    def control(self, name, hyps, goal):
        """The weakened hyps/goal must be refuted, showing the proof can fail."""
        r, _ = self._solve([*hyps, z3.Not(goal)])
        return self._record("control", name, r == z3.sat, f"expected sat, got {r}")

    def bounded(self, name, ok, detail=""):
        """Exhaustive finite check done in Python."""
        return self._record("bounded", name, bool(ok), detail or "check is false")

    def reject(self, name, rejected, detail="mutant was accepted"):
        return self._record("control", name, bool(rejected), detail)

    def fence(self, name, reproduced, note):
        """A defect of the shipped code that the model reproduces. Reported, never fatal."""
        self._record("fence", name, reproduced, "defect no longer reproduces; update AUDIT.md")
        if reproduced:
            self.findings.append(note)
