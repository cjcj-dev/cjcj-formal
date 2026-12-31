# Wave 34 runtime findings

The replay against `RT_ROOT` passed 1,962 proofs (UNSAT) and caught 1,962 mutants (SAT). Both anchor checks resolved 1,962/1,962 distinct declarations in 113 files. The anchored set covers 40.54% of the 4,840 scanned declarations, of which 4,537 have bodies.

| Selected obligation | Count |
| --- | ---: |
| Non-null base | 823 |
| Alignment given an aligned base | 446 |
| Subtraction | 272 |
| Narrowing conversion | 178 |
| Addition | 158 |
| Shift | 70 |
| Division | 13 |
| Multiplication | 2 |

## Interpretation

Each anchor represents one selected obligation with a feasible path and a SAT counterexample after a source-level mutation. Other operations in the same function may still have open obligations. Unknown calls, memory reads and loop-carried values can be unconstrained, and caller guarantees may be absent. Reachability in production requires separate confirmation.

No production defect was confirmed during this replay.
