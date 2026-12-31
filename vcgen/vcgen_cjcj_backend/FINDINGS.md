# Wave 34 compiler backend findings

The replay against `CJCJ_ROOT` passed 7,980 proofs (UNSAT) and caught 7,980 mutants (SAT). Both anchor checks resolved 7,980/7,980 distinct declarations in 298 files. This covers 74.72% of the 10,680 declarations with bodies in the scanned backend trees.

## What the checks establish

| Obligation | Count | Interpretation |
| --- | ---: | --- |
| Guard implications | 920 | Feasible path facts establish 477 non-null, 398 index, 23 option, 14 divisor and 8 shift obligations. Removing guards permits a counterexample. |
| Decisions | 4,976 | Branch, dispatch, coalescing and loop outcomes agree with the frozen contracts. |
| Values | 2,084 | Arguments, returns, fields and setter values agree with the frozen contracts. |

No production defect was confirmed during replay. The 7,060 checks against `contracts.json` detect behavioral changes in selected expressions. Agreement alone cannot establish that the baseline implements the intended behavior. The other 2,700 declarations with bodies have no paired proof in this manifest.

The replay used the existing contracts and anchors without regeneration.
