# Binary, conversion and numeric logic audit

Reviewed stdlib revision `114939eb29a9d00899ced18572c54f5220076701`. All source
paths below are relative to `stdlib/libs/std/`. The checks exercise finite
models of the source logic. No Cangjie code was compiled or run.

| Check | Result |
| --- | --- |
| TLC on `BigIntDecimalOps.cfg` | 1,675 initial states, 23,849 generated, 14,379 distinct, depth 4, no errors |
| Python | Exit 0 in under one second locally, all 11 negative controls detected |
| Source anchors | All 8 files and 123 symbol or pattern checks in this manifest passed |

## Findings

The first three examples have explicit witnesses in the Python suite. The last
two compare source branches with their API comments. These observations do
not depend on injected faults.

### [FIND] A large negative BigInt can decode as positive

For `n = -(2^71 + 1)`, the magnitude has upper limb `0x80` and low UInt64
word `1`. The negative branch of `toBytes()` shortens the encoding when
the upper limbs alone look like a power of two. It omits the low word from
the zero test. Nine signed bytes can hold `-2^71`, but this input needs ten.
The model emits `7f ff ff ff ff ff ff ff ff`. The byte constructor reads
the clear sign bit and returns `2^71 - 1`. The adjacent exact power of two
round-trips. The shortening condition would also need to require `int == 0`.

See `math/numeric/big_int.cj:113-143`, `math/numeric/big_int.cj:1372-1417`,
`math/numeric/big_int.cj:2627-2638` and `math/numeric/big_int.cj:2688-2725`.

### [FIND] Division can produce a zero that fails unsigned conversion

For single-word BigInts, `-1 / 2` gives a zero quotient with `negSign = true`.
The remainder from `(-2).divAndMod(2)` has the same representation. The
public sign is zero and both compare equal to ordinary zero. The default
`toUInt8()` checks the stored flag and throws `OverflowException` for either
result. Ordinary zero converts to 0. The standalone `%` path explicitly
clears the sign of a zero remainder. Normalizing both zero outputs of division
would make unsigned conversion consistent across these paths without
changing the arithmetic result.

See `math/numeric/big_int.cj:30-40`, `math/numeric/big_int.cj:86-90`,
`math/numeric/big_int.cj:713-754`, `math/numeric/big_int.cj:1241-1243`,
`math/numeric/big_int.cj:1669-1683`, `math/numeric/big_int.cj:1854-1863`
and `math/numeric/big_int.cj:1944-1955`.

### [FIND] Integer types disagree on zero padding with explicit precision

For 16 and format `010.5x`, Int64 yields five spaces followed by `00010`.
BigInt yields `0000000010`. The fixed-width formatter uses the zero flag
for field width only when precision is absent. BigInt applies precision
first and then pads the field with zeros. This is a consistency issue.
The model records both behaviors without choosing a preferred convention.

See `convert/formattable.cj:1210-1261` and
`math/numeric/big_int_extension.cj:156-219`.

### [FIND] Empty one-byte slices have a distinct exception

The order interfaces describe `IndexOutOfBoundsException` for short buffers.
Both helpers explicitly preserve `IllegalArgumentException` for a one-byte
operation on an empty view, including Bool. Wider short reads and writes
use the documented exception. All these paths reject before byte access.

See `binary/binary.cj:15-49`, `binary/binary.cj:64-104` and
`binary/binary.cj:447-469`.

### [FIND] Decimal zero divisors raise ArithmeticException

The comments for `/`, `divWithPrecision` and `divAndMod` name
`IllegalArgumentException` for zero divisors. With valid precision, both
the context and explicit-precision paths throw `ArithmeticException`.
For example, `1.divAndMod(0)` reaches the latter through `divForRem`.
A negative precision is rejected separately before the divisor check.

See `math/numeric/decimal.cj:730-789`, `math/numeric/decimal.cj:797-819`,
`math/numeric/decimal.cj:1955-1983` and `math/numeric/decimal.cj:2007-2014`.

## Checked properties and bounds

### TLA+

The model aligns two coefficients, computes the arithmetic results, divides
and selects a rounding mode. BigInt operands range from −8 to 8. Decimal
coefficients range from −5 to 5. The rescaling cases use −16 to 16 and divide
by one unit of the target scale. Both scales range from −1 to 1. Powers of ten
express the reference values in common integer units.

- `TypeOK` and `Algebra` check the state domains, alignment, sum, difference,
  inverse identities, product and output scales.
- `ZeroGuard` and `DivisionLaws` check rejection, reconstruction, strict
  remainder bounds, dividend-signed truncation and Euclidean adjustment.
- `RoundingLaws` checks signed error, exact results, directed bounds,
  half-unit error and tie behavior. The rounded ratio represents the integer
  rounding step. The unrounded truncating quotient remains available separately.
- TLC checked deadlocks and eventual completion under weak fairness of the
  steps. Only terminal states have explicit self-loops. In a temporary copy,
  reversing the HalfEven parity test violated `RoundingLaws` on `-7 / -2`
  with result 3 instead of 4.

### Python

**Byte order.** Breadth-first search explored 639 four-byte buffers and
64,530 transitions through depth three, including overlapping writes to
every valid subview. Separate checks cover both orders, widths 1, 2, 4 and 8,
offsets 0–3, lengths 0 through width + 2, signed endpoints and mixed patterns.
All 8- and 16-bit patterns also run at offset one. Checks compare against
Python byte conversions, track every accessed index, preserve surrounding
bytes, verify opposite-order reversal and canonicalize all 256 Bool inputs.
See `binary/binary.cj:69-104`, `binary/binary.cj:106-367` and
`binary/binary.cj:447-469`.

**Text conversion.** For every radix 2–36, all Int8 and UInt8 values have
unique canonical lowercase output, round-trip through the parser and
normalize signed, uppercase or separated aliases. Signed and unsigned
8/16/32/64-bit boundaries include both endpoints, their neighbors and an
extra digit that forces multiplication overflow. Checks include all byte
values in each lane of the eight-digit decoder, the UInt64 twentieth digit,
prefixes, sign-only inputs, invalid digits, underscore placement, padding
and exact Bool spelling. Explicit radix allows leading `+`. The default
parser rejects it and treats the second character after an initial zero as
a possible prefix marker, so `0_1` works only with explicit radix here.

See `convert/base.cj:18-75`, `convert/base.cj:92-137`,
`convert/parsable.cj:112-203`, `convert/parsable.cj:205-436`,
`convert/parsable.cj:1057-1102`, `convert/parsable.cj:1173-1376`,
`convert/parsable.cj:2033-2058`, `convert/formattable.cj:1194-1291`
and `core/to_string.cj:475-491`.

**BigInt.** The 27,225 pairs cover −64 through 64 and signed neighbors of
powers of two at bits 32, 63, 64, 96, 128 and 256. Checks include carry,
borrow, inverses, multiplication, the low-word division split for small
divisors, and both division conventions. For example, `-7` divided by `2`
gives `(-3,-1)` with `divAndMod` and `(-4,1)` with deprecated `quoAndRem`.
Triples over −8 through 8 check associativity and distributivity.
See `math/numeric/big_int.cj:648-818`, `math/numeric/big_int.cj:1944-2005`,
`math/numeric/big_int.cj:3130-3134` and `math/numeric/big_int.cj:3162-3180`.

**Decimal.** Exact fractions check 15,625 pairs of coefficients −12 through
12 and scales −2 through 2. Division and remainder use aligned coefficients
to model integer truncation. Nearest and directed rounding use independent
adjacent-integer oracles for numerators −48 through 48 and nonzero divisors
−12 through 12. Python decimal contexts check Up, Down, Floor, Ceiling,
HalfUp and HalfEven for rescaling to −3 through 3, significant-digit carries,
idempotence and division at precisions 1, 2, 4 and 34. Directed examples
exercise exact versus recurring default division, negative precision, scale
overflow, zero and the large-drop shortcut.

See `math/numeric/decimal.cj:610-703`, `math/numeric/decimal.cj:811-819`,
`math/numeric/decimal.cj:872-891`, `math/numeric/decimal.cj:1310-1345`,
`math/numeric/decimal.cj:1841-1925`, `math/numeric/decimal.cj:1955-1969`,
`math/numeric/decimal.cj:2007-2035`, `math/numeric/decimal.cj:2093-2123`
and `math/numeric/decimal.cj:2193-2202`.

**Negative controls.** Mutations delay the slice guard, reverse byte order,
remove the extra signed MIN magnitude, skip the final digit overflow guard,
fold Bool case, lose a carry, use floor division, skip Euclidean correction,
skip alignment, round every tie away and infer direction from a zero quotient.
Each must break its designated invariant. A surviving mutation or an unrelated
exception fails the run.

**Scope.** These are bounded value and branch checks. The models abstract
limb algorithms, parser dispatch and the internal precision budget of
`divForRem`. They assume valid array views and exact digit counts. They
do not test native memory, floating-point conversions, allocation limits,
compiler behavior or every format string. Anchors detect missing source
references but cannot establish semantic equivalence.

## Reproduction

Run from the formal repository root. The subshell keeps TLC output local.

```sh
python3 scripts/check_source_anchors.py --stdlib /root/cj_build/wt_009_stdlib --no-siblings
(
  set -e
  cd tla/stdlib_binary_convert_math
  python3 -B bfs_stdlib_binary_convert_math.py
  tools=/tmp/npt_tlc_dl
  tmp=$(mktemp -d "$PWD/.check.XXXXXX")
  trap 'find "$tmp" -depth -delete' EXIT
  HOME="$tmp" TMPDIR="$tmp" "$tools/jre/bin/java" -XX:-UsePerfData -XX:+UseParallelGC \
    -Xmx512m -Duser.home="$tmp" -Djava.io.tmpdir="$tmp" -cp "$tools/tla2tools.jar" \
    tlc2.TLC -workers 1 -metadir "$tmp/states" -config BigIntDecimalOps.cfg BigIntDecimalOps.tla
)
```
