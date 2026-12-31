# concurrency_bmc_wave34 findings

**No confirmed production defect came out of this suite.** All 161 theorems are UNSAT on the unmodified source bodies, and all 161 in-memory mutants are SAT.

## What is covered

- 161 bounded models (2-3 threads, 4-8 steps, all interleavings symbolic) over 95 declarations in the runtime, std and stdx repositories named in `anchors.json`.
- Areas: standard-library synchronization, actors, scheduler, runtime parking/safe-regions, and GC protocol models.
- `mutants.json` holds the Z3 SAT trace of each negative control. Those traces come from deliberately broken source text. They show that the checks have teeth; they are not runtime defects.

## Corrections made to the suite while finishing it

- `standard.py:83`: removed an unmatched `)` that stopped the suite from importing.
- `standard.py`, `rw_tryReadLock_unit`: the old claim only applied when two readers were present, which its own mutant could never reach, so the mutant survived. The claim now ties the lock word to the reader count at every step.
- `anchors.json` and `sources.json` were stale (164 entries for 161 models) and were regenerated.

## Limits

- Proofs are bounded. They say nothing about longer executions, more threads, or liveness beyond the stated progress claims.
- Models use sequentially consistent interleavings; memory-order arguments are only checked where a model tracks publication explicitly.
- `sem_try_linearization` and `fifo_return` lower to the same formula, so there are 160 distinct formulas.
