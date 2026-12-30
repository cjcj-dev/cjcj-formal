# Lexer and parser core: audit

Source: `/tmp/wt_cjcj_integrated`, `packages/lex/src` and `packages/parse/src`.

Run `python3 llvm_smt/compiler_frontend_lex_parse/run_compiler_frontend_lex_parse.py` (about 3 s, no Z3).
It exits 0 when every invariant holds and every negative control is caught. `[FIND]` lines never change the exit code.
Result: PASS, 31 negative controls caught, 6 findings.

## Method and limits

The functions below were transcribed by hand into Python. Each model is run on every input of a small finite domain and
compared with an oracle that uses a different algorithm. `anchors.json` pins 70 source lines, and the run fails if one
of them disappears. The precedence values are read from `Tokens.cj`.

- A pass covers the listed domains. It is not a proof for longer inputs, and the Cangjie code itself is not executed.
- Anchors pin selected lines, not whole functions. A change elsewhere in a modelled function is not detected.
- Identifier classes come from Python's Unicode tables, not from the compiler's XID tables.
- Not modelled: diagnostic text, string parts, token values, the lookahead cache, `newlineSkipped`, `ParserScope`
  fields other than the cursor, and AST nodes other than the binary expression tree.
- The speculation model has only type names and nested argument lists. A failed nested list fails the whole speculation.

## Verified invariants

| Invariant | Source | Domain | Oracle | Negative controls |
|---|---|---|---|---|
| Every token advances, the cursor stays in bounds, no byte is skipped, END is absorbing | Lexer.cj:1069-3012 | all streams up to 4 bytes over 4 alphabets (13 to 17 values); 12000 random streams | token spans tile the input | 7 |
| UTF-8 acceptance equals the strict encoding in `ReadUTF8Char` and `DecodeUTF8At` | Lexer.cj:1069, 1149, 1202 | all 1-2 byte sequences, boundary 3-4 byte | Python strict decoder | 2 |
| A block comment ends when the nesting count returns to 0 | Lexer.cj:2443 | bodies up to 8 bytes | bracket count | 2 |
| A raw string closes only on the same quote and `#` count | Lexer.cj:2382 | tails up to 7 bytes | backreference regex | 1 |
| Braces, strings, comments and inner `${}` balance in an interpolation hole | Lexer.cj:2212-2303 | hole texts up to 7 (5 with comments), single-line strings | explicit stack | 2 |
| Integer radix, `_`, leading zero and suffix follow the literal grammar | Lexer.cj:1558-1812 | literals up to 5 bytes, plus a suffix table | regex | 2 |
| 8 hex digits fit the UInt32 escape accumulator | Lexer.cj:55, 1453 | arithmetic | bit width | 1 |
| 15 strictly ordered precedence levels; `**` and `??` are alone in theirs | Tokens.cj:401 | the whole table | level list | 2 |
| The Pratt tree and the chained-operator diagnostic match precedence and associativity | ParseExpr.cj:583-643, ParserDiag.cj:808 | 106980 operator sequences | split at the loosest operator | 3 |
| Generic `<` needs a complete list and a legal follower; otherwise cursor and diagnostics roll back | ParseAtom.cj:380-461, ParseExpr.cj:91-146 | token strings up to 7, comma-list context | regex | 3 |
| Split `>` and `?` recombine by maximal munch, only when adjacent | ParserUtils.cj:328, 499 | strings up to 6 | regex | 2 |
| A `DetectPrematureEnd` loop ends for any body and does not cut valid input | ParserUtils.cj:318, Parser.cj:224 | token strings up to 5, bodies consuming 0 to 2 tokens | position of the closer | 2 |
| `ConsumeUntil` always ends, and stops at the first unnested target | ParserUtils.cj:136-212 | token strings up to 7 | bracket stack | 2 |

The watchdog check assumes the loop tests `Seeing(close)` before `DetectPrematureEnd()`.
For mismatched brackets only termination of `ConsumeUntil` is claimed.

One guard that is easy to lose: `ScanUnicodeIdentifierStart` sets `pNext = pCurrent` (Lexer.cj:1975). That would be a
zero-width token, and is safe only because callers test `isCJXIDStart` first (2942, 2884). A negative control covers it.

## Findings

"Reproduced" means observed with the prebuilt `cjc` in that worktree, run with a hand-assembled runtime library path.
The other findings come from the model and the source text.

1. **[FIND] No nesting bound in the parser. Reproduced.** `let a = (((...1...)))` with 10000 parentheses ends in an uncaught
   `StackOverflowError`; 1000 is fine. The threshold depends on the stack size. ParseAtom.cj:524, ParseExpr.cj:583.
   `SkipPairedBrackets` and `ConsumeUntil` (ParserUtils.cj:136, 192) recurse the same way, by reading only.
2. **[FIND] No nesting bound in the interpolation scanner. Reproduced.** `"${` followed by 100000 `{` overflows the stack in
   `ScanInterpolationStringLiteralHoleBalancedText` (Lexer.cj:2287).
3. **[FIND] A block comment cut by a newline is reported as complete.** In a hole of a single-line string the newline clears
   `success` and leaves the loop at `level > 0`. The test at Lexer.cj:2460 requires `success`, so the function returns true
   and the string continues on the next line. A probe gave a second "unterminated block comment" error, which fits.
4. **[FIND] An unterminated single-line string swallows its newline.** Lexer.cj:2188-2190 returns without `Back()`, while a line
   comment does call it (2476-2478). No NL token follows. Two probes showed no extra diagnostics.
5. **[FIND] `\u` without `{` consumes the next character.** Lexer.cj:1458-1467 returns without `Back()`, so in `"\u"` the closing
   quote is lost and the string runs to the end of the line. `ProcessEscape` does call `Back()` for other bad escapes (1555).
6. **[FIND] Quadratic rescans in quote context.** Each unterminated `#"` scans to the end of input and rewinds to `pStart + 1`
   (Lexer.cj:2421-2424). The model needs 7901 reads for 300 bytes and 30801 for 600.

Suggested fixes: a shared depth counter with a normal diagnostic (1, 2); test `level > 0` separately from `success` (3);
call `Back()` before returning (4, 5); remember that no closer exists after the first failed scan (6).

## Notes

- The lexer and parser do not check integer overflow. That happens in sema (`InitIntLiteral`).
- Repeated and trailing `_` in integers are accepted.
- `is` and `as` take a type on the right and are left out of the associativity check.
