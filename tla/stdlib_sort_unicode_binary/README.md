# Sort, Unicode and binary verification

Run from this directory with Python 3.10 or newer and Z3. The checker uses
system libz3, the z3 command or the z3-solver Python package, in that order.

```sh
python3 run_stdlib_sort_unicode_binary.py
python3 run_stdlib_sort_unicode_binary.py --stdlib /root/cj_build/wt_010_stdlib
STDLIB_ROOT=/root/cj_build/wt_010_stdlib python3 run_stdlib_sort_unicode_binary.py
python3 check_sort_unicode_binary_smt.py
```

The flag takes priority over the environment and the default checkout.
The package files in this revision are directly under `stdlib/libs/std/<package>/`.
Inputs are read-only. The runner needs no network or Cangjie compiler.
It validates the source anchors and selected branch conditions before running
the models. A source mismatch, failed invariant, solver unknown, unexpected
counterexample or surviving mutant fails the run. Each `[FIND]` is a
non-blocking source discrepancy with a witness and a repository-relative
location. Missing rows are attributed to the table declaration. Counts group
related inputs by source location, operation and API.

## Verification record

[verified.txt](verified.txt) captures the complete run with Z3 4.13.3 and
TLC 2.19 from [TLA+ tools 1.7.4](https://github.com/tlaplus/tlaplus/releases/tag/v1.7.4)
on Java 17. TLC and the independent Python BFS both reached 2,596 distinct
states. Seven BFS mutations, a TLC merge mutation and four SMT mutations
were detected. Each SMT query has a 15,000 ms timeout. See the log for
the 93 proofs and the 27 finding groups, including two locations for the
same duplicate-compaction heuristic.

To repeat TLC, put `tlc` on PATH or provide Java and set `TLA2TOOLS_JAR` to
the jar path. The runner also recognizes `.tools/tla2tools.jar` and a local
`.tools/jre/jdk4py/java-runtime/bin/java`. It checks the spec and a temporary
mutant in a scratch directory here. Without TLC it explicitly reports a skip
and still runs BFS, its controls, source checks and SMT. Java and TLC are
external tools and are excluded from the deliverables.

## What the checks establish

* The TLA+ machines cover four tagged positions over three keys, both PDQ
  predicates, stable two-by-two merge, a run budget of 18, interval search,
  two base-four digits, signed three-bit arithmetic and four-bit sampling.
  Exhaustive state exploration checks safety within these bounds.
* The sort models assume a consistent total order. Python enumerates small
  inputs and exercises larger deterministic cases around source thresholds.
  It checks the IntroSort pivot and duplicate partition, PDQ ninther and
  cyclic block exchange, heap sifting, stable run detection, both merge
  directions and descending 32-element merge passes. Retained PDQ blocks
  are rescanned. Gallops are represented as sequences of scalar picks.
  The minimum collapsed stack lengths bound the next push for all positive
  Int64 sizes. SMT checks local steps with mathematical indices and explicit
  machine-size premises where doubling is needed. This leaves whole-program
  recursion, comparator violations and physically unallocatable sizes outside
  the proof. The large pivot-count witness uses a compressed input.
* Endian proofs cover every 8/16/32/64-bit pattern and arbitrary byte tuples
  in both directions. Signed wrappers preserve the same bits. Arithmetic
  uses an arbitrary mathematical result, its low word and sign extension.
  Add, subtract, multiply, increment, decrement, negation, quotient, remainder
  and shift counts have operation-specific checks. Division requires a
  nonzero divisor. Checked remainder rejects a nonrepresentable quotient
  even when the remainder is zero, as in the checkedMod(Int64) example in
  the checkout. Compiler intrinsics are contracts. No compiler backend or
  machine code is executed.
* Sampling assumes independent uniform raw words. Signed negative draws are
  rejected. For maximum M and positive upper bound u, the inclusive accepted
  interval has exactly floor((M+1)/u) preimages for each residue. Only the
  proof uses M+1. The source's intermediate sum is bounded by u. No claim
  is made about the distribution of generator states or individual seeds.
* The Unicode checker parses all 16 source tables, partitions the scalar
  domain at interval boundaries, and compares lookup to union membership.
  It compares simple Rune mappings and full single-character String mappings
  to Unicode 13, with additional context witnesses for sigma, Turkish,
  Azeri and Lithuanian. Version-specific differences are reported against
  the version named at unicode_extension.cj line 38. The checkout has no
  XID or grapheme tables in std.unicode. XID properties and the 602 extended
  grapheme vectors exercise independent reference models. They do not verify
  the external lexer or a stdlib grapheme API.

The offline [Unicode 13 data](https://www.unicode.org/Public/zipped/13.0.0/UCD.zip)
in `ucd13.zip` contains unmodified selected UCD files, ReadMe.txt and the
[Unicode license](https://www.unicode.org/license.txt). The original UCD.zip
SHA-256 is `2f76973b4d36ae45584f5a45ec65b47138932d777dd23a5669c89535ef3da951`.
