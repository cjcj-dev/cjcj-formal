# Wave 36 verification suite

Run these commands from the suite directory. Python needs the Z3 bindings and the local cjcj-formal scripts.

```sh
python3 run.py
python3 validate.py
python3 counterexamples.py
```

Set `STDLIB_ROOT` to the pinned checkout and run from this directory with Python 3 and Z3. The coverage engine is loaded from `FORMAL_ROOT`, which defaults to this repository. Z3 retries an unknown result once with a 15,000 ms timeout. A second unknown fails the run.

| Package | Proof and mutant pairs | Scope |
| --- | ---: | --- |
| core | 152 | UTF-8 encoders, validation, scans, integer and float formatting, StringBuilder, arrays, ranges, Option, Result, Box and order |
| io | 74 | Buffers, seeks, read and write transitions, UTF-8 and formatting |
| regex | 47 | Region checks, scanner loops, native offsets, captures, limits and replacement |
| argopt | 27 | Token routing, aliases, lookahead and argument consumption |
| reflect | 30 | Metadata, generic and parameter parsing, arity, membership and cache checks |
| deriving | 2 | Result construction and error dispatch |

## What is checked

Each of 332 models has one exact source anchor. Several independent claims can refer to the same declaration. There are 170 distinct declarations. `validate.py` imports the original check_source_anchors.py, scopes only its manifest discovery paths to this folder, and calls main with explicit stdlib, no siblings and require-all. It then uses symbol_coverage.py's entries, references, extract_symbols and resolve, requiring a single qualified declaration with a body at the specified line and literal pattern on that line.

`engine.py` reads symbol spans and parses the selected scalar guards, arithmetic, constant masks and cursor updates. The model modules supply the variable bindings, branch structure, preconditions, call summaries and postconditions. Some branches use explicit pattern matching, including the decimal decision trees and option cases. Source hashes also guard manually projected portions against drift.

For each pair the solver shares a precondition, pushes a negated postcondition for the source transition, pops, then checks the same negated postcondition on a changed transition. Only UNSAT then SAT succeeds. The SAT result also witnesses feasibility of the shared precondition. Each solver uses a 5000 ms timeout. A repeated timeout or unexpected result fails the run. The Wave 34 label `fixed` means the checked production behavior. It does not imply a patch.

- `run.py` records the paired output. `mutants.json` gives the mutation description and one Z3 model per negative control.
- `validate.py` records the two coverage checks.
- `FINDINGS.md` and `counterexamples.py` cover actual source discrepancies and policy differences. These queries do not count toward the mutant total.

## Proof boundaries

These are source-based local proofs. Loops use one-step invariant preservation, ranking arguments, arithmetic partitions or finite symbolic cases. The harness does not execute Cangjie, model a whole heap or verify external libraries. Bit-vectors cover machine-width operations such as UTF-8, sign conversion, packed bytes and narrowing. Integer arithmetic models mathematical lengths, representable transitions and order, with explicit bounds where width matters. It does not establish overflow safety for every unmodeled intermediate.

The stream models assume the InputStream count contract, valid views and successful allocation and downstream calls unless a failure case is explicit. A ByteBuffer seek may move past its logical end. A write appends at the larger of the logical end and cursor, and need not advance the read cursor. Comparison laws use an ordered numeric payload and pure functional transforms. Result coverage uses the private exclusive-scope variants and the deriving macro's Ok/Err fold. No general public Result combinator library was found here.

The byte scanner handles word runs, a repeated trailing word byte and a one-byte dot. The models establish their minimum and available maximum lengths and loop progress. General counted quantifiers are compiled externally by PCRE2 at `stdlib/libs/std/regex/native/regex_match.c:544`. No claim is made about its parser. Native-match consumers assume ordered in-subject spans, stable capture results across retries and the native count contract. Byte spans need not be UTF-8 text boundaries. See R4.
