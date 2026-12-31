# stdlib numeric, conversion and regex verification

Run the complete suite from this directory.

```sh
python3 run_spec_stdlib_math_convert_regex.py
python3 run_spec_stdlib_math_convert_regex.py --stdlib /root/cj_build/wt_010_stdlib
STDLIB_ROOT=/root/cj_build/wt_010_stdlib python3 run_spec_stdlib_math_convert_regex.py
```

The CLI option takes priority over the environment and then the default shown above.
Use the repository root containing `stdlib/libs/std`. The model targets
`46d54b403971e542b4b195b7a75364a9ee703507`. A different HEAD produces a warning.
The driver checks anchor symbols, critical branch patterns, all fixed-width
integer limits, both native-width cases and every Float64 power-of-five table entry.

Dependencies are Python 3.11+, z3-solver 4.13.3 or newer, git, GCC, pthreads,
PCRE2-8 development headers and library, and the JRE and tla2tools.jar in
`/tmp/npt_tlc_dl`. Run `python3 check_spec_stdlib_math_conv_regex_smt.py`
for Z3 alone. The driver builds native code and runs TLC in disposable
subdirectories of this suite. The checkout is read only.

## Meaning of a pass

For each modeled input, let I contain successful implementation outputs
and R contain allowed outputs. Rejection or no match gives an empty set.
Soundness excludes I without R. Completeness excludes R without I.
Wrong values can violate both. Neither direction asserts scheduler fairness
or eventual termination. Each Z3 pair requires a satisfiable reference case
and two UNSAT counterexample queries. Timeouts, unknown results, missed
controls, anchor drift, unexpected native behavior, and TLC or BFS failures
cause a nonzero exit. The Z3 timeout is 15,000 ms per query.

The baseline uses canonical remainder reduction. The target has an equality
defect, so the suite checks that behavior separately. The green baseline
describes the intended contract. Source findings remain visible and
non-blocking. The Cangjie implementation is represented by hand-translated
branches and checked anchors. The driver executes the selected C sources
directly against the host PCRE2 and C libraries.

## Coverage and limits

| Component | Obligations and bounds |
| --- | --- |
| TLA+ and BFS | Disjoint input families, iterative exponentiation, concurrent cache transitions. The independent Python explorer uses decimal arithmetic and byte regexes as oracles. Both engines must agree on generated and distinct state counts and depth. Baseline counts are 6,007 generated, 3,023 distinct and depth 12. |
| BigInt | Symbolic signed magnitudes, add/subtract/multiply, carry, borrow, canonical zero, truncating and Euclidean division at six divisor magnitudes, signed shifts across 32/64-bit boundaries. TLC uses bases −3 through 3, exponents 0 through 5 and moduli −4 through 4. SMT checks three exponent bits, seven bases and six modulus choices including no modulus. Limb kernels and Montgomery multiplication are abstracted as exact arithmetic. |
| Decimal | All six rounding modes over arbitrary absolute quotients, remainders and positive divisors. Signed Int32 scale checks, tiny-result shortcut, truncation at selected powers of ten, signed and unsigned 8/16/32/64-bit conversion under Throwing, Wrapping and Saturating. For scale ≤ −width the integer contains a factor of 10^width. The symbolic coefficient includes any further power of ten. |
| Integer conversion | All byte codes, radices 2 through 36, symbolic per-digit overflow and inverse formatting steps, 20th UInt64 digit, short separator sequences, sign admission, signed minimum magnitude and format limits. |
| Floating point | Float64 exponent cutoffs, 19-digit guard, exact table reconstruction, Float32 reparse gate, binary16 midpoint masks, adjacent encodings and tie correction given exact comparison. Python checks all 31,744 positive binary16 midpoint encodings including the overflow edge. SMT covers both signs, widening zero, fixed rounding at selected shifts and sign position for zero-padded negative NaN when the C formatter emits a minus. Native tests cover parsing fallback and formatting, including negative zero. These checks assume correctly rounded primitive casts and do not verify the complete decimal/hex token comparator or every Float64 fast-path operation. |
| Regex | Two concurrent workers, two representative shared slots, three semantic keys including a collision, one projected TLS entry per worker and reference counts aggregated by key. Locked lookup and publication are atomic, with compilation between them. SMT checks the concrete 64-slot, eight-stripe mapping, byte/length/flag equality and replacement accounting. Scanner proofs use three-byte finite subjects in TLC and arbitrary four-byte subjects in Z3, selected literal prefixes, LF-sensitive dot, star and ASCII word runs. Native checks compare whole spans, batches and bounded counts and exercise cache eviction with four threads. JIT internals, allocation failures and general PCRE2 semantics are outside the proof. |

## Controls and source findings

The runner replays three alternate TLC configurations without editing the
baseline. Fault 1 ignores options on a colliding cache lookup. Fault 2
rejects the maximum valid byte. Fault 3 restores the target's equality
branch for the exponentiation witness. Python must detect the same
violated direction. Z3 also requires 25 SAT mutation witnesses.

* **[FIND-UNSOUND]** `stdlib/libs/std/math/numeric/big_int.cj:3519`.
  The helper at line 4611 uses ≥. When the square of 2 equals modulus 4,
  modOption retains 4. Multiplication by the accumulator 1 retains it again.
  Congruence still holds, but the canonical remainder is 0. TLC, BFS and
  Z3 reproduce the discrepancy.
* **[FIND-FP]** `stdlib/libs/std/math/numeric/decimal.cj:1194`.
  With coefficient 1 and scale Int32.Min, sqrtWithPrecision(1) has a
  representable result at scale −1073741824. The code negates the Int32
  scale before dividing by two and widening. Other branches share this expression.
* **[FIND-FP]** `stdlib/libs/std/math/numeric/decimal.cj:1244`.
  The same input to toString requires 2147483648 trailing zeros. The count
  fits Int64, but negation overflows before widening. This is a checked
  arithmetic witness. The suite never allocates the multi-gigabyte string.

The Decimal findings assume overflow-throwing Int32 arithmetic. They follow
from the typed source expressions and Z3 bounds. No Cangjie binary is run.
