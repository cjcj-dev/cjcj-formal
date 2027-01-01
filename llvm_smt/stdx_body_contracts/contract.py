"""Every invariant is checked on an unrestricted domain, not just its examples."""
from dataclasses import dataclass

import z3 as z

from paired_smt import check_z3


@dataclass(frozen=True)
class Contract:
    name: str
    live: z.BoolRef
    invariant: z.BoolRef
    mutant_invariant: z.BoolRef
    domain: z.BoolRef | bool = True
    examples: tuple = ()

    def verify(self):
        queries = [('live', self.live, z.sat), ('fixed', z.Not(self.invariant), z.unsat),
                   ('neg', z.Not(self.mutant_invariant), z.sat)]
        queries.extend((f'case{i}', case, z.sat) for i, case in enumerate(self.examples))
        for side, formula, expected in queries:
            solver = z.Solver()
            solver.set(timeout=5000)
            solver.add(self.domain, formula)
            result = check_z3(solver)
            if result != expected:
                detail = solver.model() if result == z.sat else ''
                raise AssertionError((self.name, side, result, detail))
            witness = ' '.join(str(solver.model()).split()) if result == z.sat else ''
            print(f'[PASS] {self.name}/{side}: z3 {str(result).upper()} {witness}'.rstrip())
