# Algorithm checks for cjfmt, cjlint, cjcov and cjprof

## Status at v0.0.10

The report tie order is now a reversal of raw emissions followed by a stable sort. Repeated normalization no longer flips ties, so that finding is fixed.

Run the complete suite from this directory.

```sh
python3 run_tools_fmt_lint_cov_prof.py
python3 run_tools_fmt_lint_cov_prof.py --tools /tmp/neon_formal_wave15/_tools_src
```

The runner resolves the checkout from `--tools`, then `TOOLS_ROOT`, then the path above. It reads the source anchors and computes each finding's line number from a unique fragment. Missing anchors and failed checks are fatal. The models use synthetic data and never invoke the four tools. Source anchors check correspondence at selected sites. They cannot establish equivalence with the compiled implementations.

Python needs `z3-solver`. The SMT script also searches the shared environment in `/tmp/cjcj_ext_tools/v`. For TLC, set `JAVA` and `TLA2TOOLS_JAR` if necessary. The runner also recognizes the JRE and jar in `/tmp/npt_tlc_dl`. It runs TLC on private copies inside this directory and deletes the copies, traces and state files on exit. Without Java or the jar, it prints a TLC skip. Run `python3 check_tools_fmt_cov_smt.py` for just the symbolic obligations.

## Verified bounds

| Check | Result on the supplied checkout |
|---|---|
| TLC | 9 invariants, 52,768 generated states, 26,849 distinct states, depth 14, empty queue |
| Python BFS | 116,749 states over eight searches |
| Z3 | 13 unsatisfiable negations, each with a satisfiable premise and a 15,000 ms timeout |
| Negative controls | 13 Python mutations, 4 satisfiable SMT counterexamples and a TLC violation of FlameOK |
| Source correspondence | 13 files, 126 symbols and patterns |

TLC selects one of seven independent jobs at initialization. Every terminal state stutters. The Python searches use larger or more concrete input domains. The counts across the two engines measure different state spaces.

**Formatting.** TLC emits a six-item block twice, feeding first-pass gaps into the second pass. Python renders and reparses two-call chains with ordinary and interpolated receivers, inline and multiline comments, LF or CRLF, three indentation widths, three line widths and three chain modes. Z3 checks the acceptance guard on arbitrary sequences, ordered emission and per-gap fixed points assuming a stable AST, layout classes, measured widths, options and normalized comment spelling. This excludes general parser behavior, dynamic fill planning, region formatting and macros.

One-pass idempotence fails outside those assumptions. At `packages/cjfmt/src/Layout.cj:68` a decorative final star disappears. The first result is now whitespace-only inside the delimiters. The next pass takes the empty-comment branch at line 58. The spelling `/*\r\n**/` becomes `/*\n */` and then `/* */`. Eight distinct spelling and line-ending pairs show this behavior. All generated comment keys survive and the third pass matches the second.

**Lint.** Python explores histories of up to five comment events, four path rules and five diagnostics. It compares a LIFO stack to nesting-depth searches, reverse glob selection to file masks, and first-occurrence sorting to reversed position groups. Lexer classification and normalized base paths are inputs. A zero position bypasses deduplication. The CLI normalizes once, so the tie reversal finding concerns repeated calls.

**Coverage.** Positive checks merge up to four run observations over two lines and two branch IDs. A covered row wins over an uncovered one, which wins over noncode. Edge execution counts sum by key across runs. Each present key contributes once to the denominator and at most once to the numerator. Z3 checks sum bounds and nearest-tenth rounding including empty totals under the default zero policy. The Float64 model allows relative error up to 2^-52 per normal operation. Aggregate counters must fit their source types.

**Profiles.** Python checks big-endian lengths, bounded subrecords, metadata and ID widths for both profile versions. It round-trips sample streams of length up to four and explores up to four weighted stacks with recursion and shared prefixes. TLC checks version 2 heap instance and CPU table sizes, including empty heaps. Z3 proves the prefix update and checks a concrete tree shape with symbolic weights. Exclusive weight is the inclusive count minus immediate child counts, including endpoints at internal nodes. Conservation starts at successfully decoded samples with representable totals.

## Reading the findings

Each run prints 19 non-blocking `[FIND]` records with exact checkout-relative source locations. They include direct discrepancies, malformed-input and overflow cases, and observations about stronger contracts. For example, `sameProgram` cannot detect every comment movement by itself. The renderer is checked separately for placement. Duplicate profile entries lose mass under additive input semantics because the parser keeps the last count. A flat recursive Children percentage above 100% is separate from flamegraph conservation. The negative controls deliberately change model behavior and are reported separately.
