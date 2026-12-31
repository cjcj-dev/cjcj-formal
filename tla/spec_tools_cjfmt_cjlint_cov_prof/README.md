# Tools quality contracts

Run the complete fast suite from this directory with Python 3 and the Z3 Python bindings.

```sh
python3 run_spec_tools_cjfmt_cjlint_cov_prof.py
python3 run_spec_tools_cjfmt_cjlint_cov_prof.py --tools /root/cj_build/wt_010_tools
TOOLS_ROOT=/root/cj_build/wt_010_tools python3 run_spec_tools_cjfmt_cjlint_cov_prof.py
```

The command-line path takes precedence. The default checkout is `/root/cj_build/wt_010_tools`. Its observed HEAD was `985f9bad`, which lacks the two new cjlint modules. When HEAD differs, the suite reads **all** anchored files with Git at `6ec7cd576a8ce07c1e1dde414445d4a1e1cc2a96`. Line numbers refer to that revision. For a checkout at the pin or an exported tree it reads the files directly. It checks 100 declarations and 55 patterns across 19 files, then compares source and fixture hashes with the native record. Missing Git objects, changed inputs, proof failures, solver unknowns, surviving mutants and state mismatches fail the run. Reported source findings leave the exit status unchanged.

The default Java and TLC locations are `/tmp/npt_tlc_dl/jre/bin/java` and `/tmp/npt_tlc_dl/tla2tools.jar`. Override them with `JAVA` and `TLA2TOOLS_JAR`. Each TLC process uses a private temporary directory inside the suite. Run `python3 check_spec_tools_quality_smt.py` or `python3 bfs.py` for individual checks.

## Meaning of a pass

The proofs cover abstract algorithms under the bounds below. They do not establish correctness of the Cangjie implementation. In particular, the models can receive normalized inputs that the real parser or name resolver fails to produce. Native test results expose discrepancies separately.

Soundness requires every observed fact to be justified. Completeness requires every specified fact to appear. Counts are multiplicities, with order encoded by position for formatted tokens and trace frames. In source diagnostics, `[FIND-UNSOUND]` identifies a missed obligation, silent misattribution or broken preservation guarantee. `[FIND-FP]` identifies a spurious diagnostic, count or rejection. Reporting the wrong lint rule can produce both labels for a single defect.

| Domain | TLC and independent BFS | Z3 |
| --- | --- | --- |
| cjlint | Three helpers, four graphs including recursion and multi-target calls, three assertion seed strengths, lexical sleep and skip. Reference uses intersection of closed sets in TLA+ and simple proof trees in Python. | Four helpers with arbitrary directed edges, guarded calls, in-place iteration versus finite proof trees, stable fixed point and independent rule selection. G.TST.02 counts executing test sites, including spawn, and excludes dormant declarations. |
| Ratchet | Three current rows, two buckets, 0–2 credits each, both flag aliases and disabled mode. Check ordered residuals, unused credits and failure. | Five rows, three buckets and unbounded credits. A separate induction step covers arbitrary nonnegative batch sizes. Greedy matching checks normalized file, rule and description identity independent of line shifts. |
| cjfmt | Three lexical atoms from nine spellings, whole or middle selection, including local polarity, multiline interpolation, comments and an opaque literal. Repeat normalization on the result. | Four ordered tokens with arbitrary payload IDs, region, parse validity and local mode. A separate check compares backward attachment of an ignore directive to physical line numbers. |
| cjcov | Three events, two lines and two branch IDs. A toy saturation cap of three makes overflow reachable. | Four records, symbolic line and branch classes relative to a queried bucket, independent line and branch hit counts, Int64 saturation and denominator membership. |
| cjprof | Three leaf-first samples of depth one or two, symbol self counts, inclusive sample counts and ordered flame paths. | Three weighted stacks of depth three, prefix counts, cache generation changes and three possibly overlapping half-open ELF intervals. |
| cjtrace-recover | Three records from six classes, including filtered, mapped, decorated, unknown and repeated frames. | Four symbolic records. Compare a compacting array writer against order by surviving input rank. |

TLC checks `TypeOK`, `Conservation`, `Soundness`, `Completeness`, `Idempotence` and eventual completion with weak fairness. The runner compares all 11,016 distinct state contents, including intermediate accumulators, against the independently enumerated Python graph. Eight TLC faults must produce the intended invariant violation and a trace. BFS independently kills six mutants. Each SMT group checks a satisfiable domain, two UNSAT counterexample searches and SAT controls. Each Z3 query has a 15,000 ms timeout.

## Native evidence and reproduction

The fast path reads `native.json`. To rebuild the pinned programs and compare the resulting record, run the following slower command.

```sh
python3 replay_native.py
```

This optional Linux replay needs Git objects, Bubblewrap, a compatible Cangjie SDK (default `/root/verify_each_work/sdk`) and built frontend libraries (default `/tmp/wt_cjcj_integrated`, tested at `5c5686f4`). Paths can be changed with `--sdk`, `--frontend` and `--tools`. Only `--record` replaces the local transcript. The compiler and test programs run with read-only system mounts and a writable temporary build directory under this suite.

- The replay builds cjlint and cjfmt from the pinned package sources. It stages cjtrace-recover with a package declaration for CJPM. It records rule IDs and test names, gate summaries and exit codes, both formatter passes and trace input/output.
- `aggregation_probe.cj` runs the pinned cjcov parser, merger and coverage methods alongside cjprof classes. The replay extracts the relevant declarations verbatim to avoid building unrelated reporting dependencies. It simulates map replacement and feeds an overlapping symbol table directly. It exercises neither live process sampling nor the full reporting CLIs.
- `lint_cases.cj` targets the pre-semantic test rules. These are parser-level fixtures. Runtime execution of the tests is unnecessary for this stage.
- The formatter checks include a width-20 non-idempotent function and two trailing line comments that cause reparse failure. The safety fallback retains the original bytes in those two cases. A separate cjlint → cjfmt → cjlint test shows a same-line ignore directive losing effect.
- The contracts assume distinct logical source roots, exact mapping keys before underscore fallback, bare CR as a trace line boundary and inclusive flat percentages measured once per sample per symbol. These choices matter when interpreting findings. Flame paths retain recursive frames. Malformed records should be rejected or explicitly distinguished from valid zero counts.

The runner prints the individual source locations and observations. The 28 observations include paired effects of the same underlying error. No target fixes are applied.
