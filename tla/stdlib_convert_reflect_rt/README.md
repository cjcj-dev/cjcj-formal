# ConvertReflectRt

Run the suite with Python 3.10+ and the z3-solver Python package.

```sh
./run_stdlib_convert_reflect_rt.py
./run_stdlib_convert_reflect_rt.py --stdlib /root/cj_build/wt_010_stdlib
STDLIB_ROOT=/root/cj_build/wt_010_stdlib ./run_stdlib_convert_reflect_rt.py
```

The argument overrides the environment variable. Both name the repository checkout.
The default is `/root/cj_build/wt_010_stdlib`. Source paths in the report are relative to this checkout.
This tree uses flat package directories. Timer lives in `std/sync`, ThreadGroup in
`std/concurrent`, and the decimal and Bool renderers in `std/core`.

The runner reads the anchored files and checks symbols, guard expressions and
selected constants and tables. It never builds the stdlib, calls its native
functions or starts real timers. TLC uses the JRE and jar in `/tmp/npt_tlc_dl`,
with a PATH fallback for Java. The runner creates and removes a private scratch
directory here for each TLC run. Missing TLC tools produce an explicit skip.
Source drift, a failed invariant, a missed mutation or an unexpected solver
result (including unknown) fails the run. A `[FIND]` is informational.

## What is checked

* The TLA+ model takes the disjoint union of seven independent graphs. Python
  explores them separately and checks the combined generated and distinct
  counts against TLC. Terminal states are intentional. These are safety checks
  without fairness or callback completion guarantees.
* Parsing explores prefixes of up to three symbols in bases 2 and 3 with three
  reduced magnitude bounds. Z3 covers all 35 bases and eight fixed-width types.
  The proof uses decreasing quotient and canonical prefix induction. At each
  step the recovered remainder is a valid digit, the prefix is smaller, and
  both machine overflow checks agree with the mathematical bound. The base
  case is one digit. Sign restoration includes the minimum signed value.
  The bijection uses lowercase digits with no padding, separators, plus sign
  or negative zero. The executable models also exercise noncanonical forms.
* Reflection separates package visibility, exact signature lookup, qualified
  name equality for owners and subtype tests at invocation. A generic type
  check is an input from the runtime. Instance invocation rejects a missing
  entry in combination with abstractness. Constructors and static functions
  have different guards. Python also explores two competing cache publishers.
* Timer uses a bounded clock (0 through 4), one-unit delay and interval, and
  one to three callbacks. A run commits at the last enabled load in the worker.
  Cancellation may race with enqueue or an already committed callback. There
  is no claim about the first user instruction relative to cancellation.
  Z3 generalizes the count and admission invariants to positive Int64 counts.
  Per-timer successful CAS counts are separate from the scheduler cleanup
  heuristic. ThreadGroup exploration assumes one result per launched task
  and a single consumer, with at most three launches.
* The remaining graphs exercise heap-size errors, original-spelling fallback
  for long floats, Unicode scalar bounds and descriptor cleanup. Additional
  source checks exercise GC and processor forwarding, packed decimal parsing,
  formatting, 651 power-table entries, fixed rounding and four-way heaps.

## Reading results

Fault 0 runs the unmodified model. Faults 1 through 8 remove an overflow
check, bypass arity, admit a cancelled worker, exceed the repeat count,
misclassify a memory error, bypass float fallback, accept surrogates and
omit cleanup on failure, respectively. Each must violate Safety in TLC and
Python. Python additionally tests returning a losing cache publication and
missing cancellation after launch. Z3 checks negated claims for UNSAT and
requires SAT for witness and mutation queries.

Findings are source-level witnesses under the modeled contracts. They include
the actual line in the selected checkout. Float16 comparisons assume direct
nearest-even binary16 rounding and a C parser accepting NaN. The interface
self-edge check assumes self exclusion. Skip assumes coalescing missed ticks,
and repeatDuring compares the computed reload deadline to the period cutoff.
The overflow and scheduler counter cases describe mathematical edge cases
and possible interleavings. They do not establish frequency or runtime impact.
Anchors guard against drift but cannot establish equivalence between the
handwritten models and compiled Cangjie or native code.
