# Numeric verification

Run `python3 run_stdlib_math_numeric_bigint.py` from this directory. The runner
requires Python 3 and `z3-solver`. For TLC, provide a `tlc` launcher or Java
and `TLA2TOOLS_JAR`. All TLC scratch files are temporary and local to this
directory. Set `STDLIB_ROOT` to select the repository containing
`stdlib/libs/std`. The default checkout is `wt_009_stdlib` beside this repo.

The reviewed stdlib revision was `114939eb29a9d00899ced18572c54f5220076701`.
The checks operate on arithmetic models. Anchors check source names, selected
branches, constants and table lengths. No Cangjie code is built or executed.

## Coverage

- TLC and Python BFS explore 2,514 independent input jobs and 8,912 distinct
  states. The runner compares state counts, requires BFS completion for every
  job, and checks ten Python mutants plus a TLC run omitting Euclidean
  correction. Each mutant must violate an invariant.
- The TLA+ model uses base-4 limbs, one or two signed bytes, small signed
  dividends and divisors, and modular powers with exponents 0 through 6.
  Public division truncates toward zero. Euclidean correction produces
  a remainder in `[0, abs(divisor))`. Modular power follows the sign of the
  unreduced power for nonzero residues.
- The larger Python cases exercise paired 32-bit schoolbook products,
  balanced and chunked Karatsuba, single-word division, and binary and
  four-bit Montgomery exponentiation. Scratch storage, Knuth quotient
  estimation and native code are outside the model.
- Z3 checks satisfiability of the assumptions before refuting each of 185
  claims. Unknown results and timeouts fail the run. Byte proofs use
  symbolic signed words up to 24 bits with a fitting width. The Python
  probes separately model the large negative width decision below.
- Decimal checks include scale alignment, checked Int32 narrowing and
  Int64/UInt64 boundaries. Monotonicity uses signed truncating quotient
  and remainder pairs ordered lexicographically for any shared positive
  divisor. The five modes include `Down`, the stdlib name for truncation.
- Integer radix bijection applies to lowercase canonical spellings for
  bases 2 through 36. Z3 proves inverse digit steps, guard equivalence,
  descent and complete byte-sized round trips. Prefix signs, underscores
  and case variants can map to the same value. Float checks cover decimal
  dispatch, exponent and table bounds, fixed-point rounding and padding.
  Hex float and long-mantissa inputs stop at the native fallback boundary.
- Stable insertion and forward/backward merge checks use original indices
  to distinguish equal keys. Transitivity is checked for ascending and
  descending integer comparators. Arbitrary user comparators must satisfy
  the ordering contract.

## Non-blocking source findings

Both witnesses come from source-shaped models, independently of the mutants.
Paths below are relative to `stdlib/libs/std/`.

- **[FIND]** `math/numeric/big_int.cj:1409` checks the upper limbs alone
  before shortening a negative encoding. For `-(2^71+1)` the low UInt64
  is 1. The nine emitted bytes start with 0x7f, so the byte constructor
  reads `2^71-1`. A signed representation needs ten bytes.
- **[FIND]** `math/numeric/big_int.cj:1862` and
  `math/numeric/big_int.cj:1953` preserve a negative flag on the quotient
  of `-1 / 2` and the remainder of `(-2).divAndMod(2)`, respectively.
  Both values compare equal to zero. The flag test at
  `math/numeric/big_int.cj:1775` rejects them in default `toUInt64()`.
