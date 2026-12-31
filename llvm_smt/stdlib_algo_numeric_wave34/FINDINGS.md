# Wave 34 standard library algorithms and numeric findings

The replay against `STDLIB_ROOT` passed 163 proofs (UNSAT) and caught 163 mutants (SAT). Both anchor checks passed 163/163. The anchors identify 117 distinct declarations in 19 files. Several functions have separate models for different operations.

## Radix case folding

The surviving mutant exposed a gap in the test for `decodeDigit` at `stdlib/libs/std/convert/base.cj:55–65`. Line 60 sets the ASCII lowercase bit with `b | 0x20u8`. Changing `|` to `&` makes both uppercase and lowercase letters take the invalid-digit return at line 64. Equality between the two results still holds.

The revised check keeps the original mutant. For every uppercase ASCII byte, both cases must decode to the same independently computed value in 10–35. With `A` (65) and `a` (97), the source returns 10 for each. The mutant returns 100 for each. Z3 reports UNSAT for a source violation and SAT for this mutant.

## Scope

| Area | Models |
| --- | ---: |
| Collections | 53 |
| Math and numeric operations | 48 |
| Sorting | 23 |
| Binary encoding | 16 |
| Radix conversion and parsing | 10 |
| Core string and character operations | 8 |
| Unicode | 5 |

No production defect was confirmed in these checks. Each proof concerns a selected property under its stated input conditions. For example, the triangular probe checks use bounded table sizes, and the sorting models check local ordering and progress properties.
