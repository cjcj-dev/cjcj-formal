# Wave 34 tools and LLVM findings

The replay passed 60 proofs (UNSAT) and caught 60 mutants (SAT). Both anchor checks passed 60/60 across 38 files. The 45 tools models use `TOOLS_ROOT`. The 15 LLVM models use `LLVM_ROOT`.

## HLE scanner

Three issues surfaced while checking `Scanner.nextToken` in `packages/hle/src/tool/type_parser.cj`. Its entry guard at lines 62–65 protects the first rune. The numeric proof covers steps whose mathematical result fits a nonnegative Int64. Subsequent loop reads, handling oversized numbers and converting rune positions to byte offsets are separate operations.

### Lookahead at end of input

At lines 79–80, 86–87 and 92–93 each loop increments `pos` before reading `s[pos]`. The tests read the array before checking for the end. The constructor at lines 45–47 uses the input's rune array without a sentinel.

| Input fragment | Loop | SAT position before increment | Array size | Next index |
| --- | --- | ---: | ---: | ---: |
| `(a` | Identifier | 1 | 2 | 2 |
| `(NumericLiteral 0` | Number | 16 | 17 | 17 |
| `(StringLiteral "` | Quoted string | 15 | 16 | 16 |

Check `pos < s.size` before each lookahead. Let identifiers and numbers end at EOF. For strings, report an unterminated literal before consuming a closing quote.

### Decimal overflow

At line 85 the digit update has no overflow check. For `(NumericLiteral 9223372036854775808)`, Z3 reaches `num = 922337203685477580` and rune 56 (digit 8). The next value is 9,223,372,036,854,775,808, one above Int64.Max. The bit-vector result has its sign bit set. The diagnostic establishes an unrepresentable value without assuming a particular runtime overflow mode.

Reject the digit when `num > (Int64.Max - digit) / 10` and return a numeric range diagnostic.

### Identifier slicing after multibyte text

Line 81 slices `input[start..pos]` using offsets into the rune array. The String range operator in `stdlib/libs/std/core/string.cj:3161–3193` indexes UTF-8 bytes. In `(tuple (StringLiteral "é") (number))`, Z3 gives rune offsets `[28, 34)` and the byte slice `(numbe`. The intended token `number` occupies bytes `[29, 35)`.

Construct the identifier from `String(s[start..pos])` so the positions and the slice use the same unit.

These are local source-based checks, separate from the 60 mutation tests. No source checkout was changed.

## Model corrections

- The scanner now extracts the initializer and loop update separately and uses widened arithmetic for the reference result.
- Four cjlint, cjcov and cjfmt guard extractions previously returned an empty suffix. The models now extract the complete expressions. The gcov model reads the split limit and both indices from the file.
- The cjlint name and package filter now checks both acceptance and rejection. The original one-way implication missed a mutant that rejected legitimate matches.
- The LLVM translator recognizes `isa<PHINode>(...)` as a predicate. The threading check covers both successor blocks. The loop budget uses the zero initializer and the inductive bound of 192 instructions. The operand-count comparison uses unsigned ordering, consistent with `llvm/include/llvm/CodeGen/MachineInstr.h:607`.

No additional source defect was confirmed in the checked cjpm, LSP, cjlint, cjcov, cjfmt or LLVM fragments. The results apply to the modeled expressions and path conditions. Calls and member reads can be symbolic.
