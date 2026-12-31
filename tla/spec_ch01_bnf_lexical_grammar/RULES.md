# Chapter 1 and Appendix BNF verification

Run from this directory with Python 3 and the `z3-solver` bindings.

```sh
python3 run_spec_ch01_bnf_lexical_grammar.py
python3 check_spec_lex_bnf_smt.py
```

`--cjcj DIR` overrides `CJCJ_ROOT`, which overrides `/root/cj_build/wt_010_cjcj`.
The outer runner uses `/tmp/npt_tlc_dl/{jre/bin/java,tla2tools.jar}`,
falling back to Java on PATH. It puts TLC metadata, negative-control traces,
compiler output and caches in a temporary subdirectory here. The checkout
supplies read-only source files and prebuilt release libraries. The probe
uses the checkout compiler or the SDK compiler and the runtime under
`CANGJIE_HOME` (default `/root/verify_each_work/sdk`). A missing TLC installation
or missing checkout build artifacts produces an explicit skip for that part.
Source checks, BFS and SMT remain required. No project build runs.

## Normative extraction

**C1** means `/tmp/cangjie_spec/docs/Chapter_01_Lexical_Structure.md`.
**B** means `/tmp/cangjie_spec/docs/Chapter_Appendix_BNF.md`. References use
one-based Markdown lines. `grammar.py` records the complete keyword sets,
numeric suffixes, token regexes and infix layers. The runner checks document
hashes, reads C1 tables and suffixes, and walks B's production references
from `assignmentExpression` to `prefixUnaryExpression`. Compiler constants
supply only the observations.

| Rule | Source and interpretation |
|---|---|
| Identifier | C1 **Identifiers and Keywords** 17–63, B **Identifiers** 355–388 and **Symbols** 89. Unicode 15.0.0 XID_Start plus zero or more XID_Continue, or ASCII underscore plus **one or more** XID_Continue. A lone underscore is WILDCARD. Compare names after NFC. |
| Raw and contextual names | C1 **Identifiers and Keywords** 20–57, 79–126, B **Keywords** 108–184, **Identifiers** 365–392, **Property Declarations** 1034–1037. A matched pair of backticks encloses one Ident, allowing reserved words. The 67 hard words are excluded from ordinary names. The 11 contextual spellings are `abstract open override private protected public redef get set sealed internal`. Property accessors may recognize get/set by spelling. B **Package Declarations and Package Imports** 424–430, 456–462 uses uppercase Identifier for a package prefix, excluding raw forms. |
| Integers | C1 **Integer Literals** 251–305, 314–319, B **Literals** 190–234. Binary 0b/B, octal 0o/O, hexadecimal 0x/X require an immediate radix digit. Then digits and underscores may repeat, including trailing underscores. DecimalLiteral starts nonzero or is a single digit. IntegerLiteral allows further underscores, hence `0__` is valid and `0_1` is invalid. Optional lowercase i or u plus 8, 16, 32 or 64. |
| Floats | C1 **Floating-Point Literals** 326–378, 387–391, B **Literals** 236–258. Decimal has a whole part and exponent, or an optional whole part and fraction with optional exponent. Decimal suffix is absent or f16/f32/f64. Hex needs 0x/X, at least one of whole and fraction, and a p/P exponent, with no suffix in the production. A dot requires following radix digits. Decimal exponents use e/E. Both exponent types use an optional minus and a decimal fragment. Fragments begin with a digit and permit subsequent digits and underscores. |
| Rune and escapes | C1 **Rune Literals** 509–540, B **Literals** 260–286. Lowercase r then matching single or double quotes with one character or escape. No bare CR, LF, delimiter or backslash. Short escape codes are t, b, r, n, both quotes, backslash, f, v, 0 and dollar. Unicode escape is backslash-u followed by braces around 1–8 hex digits. This is a spelling check. |
| Other literals | C1 **Boolean Literals** 398–405, B **Expression Syntax** 1317–1337, 1386–1388. Booleans are true and false. B also lists unit and byte forms. B **Literals** 288–322 gives b-prefixed single-quoted one-byte and double-quoted byte-sequence forms, ASCII excluding CR/LF, both quotes and backslash, or byte escapes without dollar and with 1–2 hex digits for Unicode escapes. |
| Strings | C1 **String Literals** 419–478 and **Semicolons and Newlines** 189–207, B **Symbols** 94–102, **Expression Syntax** 1333–1355. Single or double delimiters, matching first unescaped close, no CR/LF on one line. Triple delimiters require immediate NL and permit further NL. Backslashes introduce escapes. |
| Raw strings | C1 **String Literals** 481–501, B **Literals** 342–349. At least one hash, then a quote. Stop at the first matching quote followed by the opening number of hashes. Extra hashes remain outside the token. Preserve text including backslashes, newlines and interpolation markers. |
| Interpolation | C1 **String Literals** 429–445, 462–478, B **Expression Syntax** 1344–1355, 1562–1574 and **Compilation Units** 404–406. Dollar plus opening brace starts a nonempty sequence of expressions or declarations. One or more separators between items, optional separators at the edges. Line holes use semicolons, multiline holes also accept NL. Match the closing brace at the correct depth, ignoring braces in nested quoted text or comments. |
| Comments | C1 **Comments** 630–650 and **Semicolons and Newlines** 210–213, B **Comments** 8–14. `//` ends before CR or LF. After `/*`, nested openers raise depth and `*/` lowers it. Finish at the first return to zero. EOF with positive depth fails. |
| Termination | C1 **Semicolons and Newlines** 128–183, B **Whitespace and Newlines** 20–24, **Compilation Units** 404–406, **Expression Syntax** 1237–1254, 1271–1293. WS is space, tab or form feed. NL is LF or CRLF. Semicolon terminates. NL continues the longest valid match except across a unary boundary, before call or index delimiters, or between dollar and a constant-pattern identifier. A forced boundary may leave invalid syntax. String and comment interiors have their own rules. |

### Infix binding from B, Expression Syntax

Each row binds more tightly than the previous row. The family definitions are
at B 1651–1705 and spellings at B **Symbols** 30–88 and **Keywords** 154–155.

| Tier | Production lines | Operators | Repetition |
|---|---|---|---|
| 0 | assignmentExpression 1139–1176 | `= += -= **= *= /= %= &&= ||= &= \|= ^= <<= >>=` | one, RHS is flowExpression. Tuple and wildcard require simple assignment |
| 1 | flowExpression 1178–1180 | `\|> ~>` | star |
| 2 | coalescingExpression 1182–1184 | `??` | star |
| 3 | logicDisjunctionExpression 1186–1188 | `\|\|` | star |
| 4 | logicConjunctionExpression 1190–1192 | `&&` | star |
| 5 | rangeExpression 1194–1197 | `.. ..=` | one, optional colon step. Each operand is a bitwiseDisjunctionExpression |
| 6–8 | bitwiseDisjunction, Xor, Conjunction 1199–1209 | `\|` then `^` then `&` | star at each tier |
| 9 | equalityComparisonExpression 1211–1213 | `== !=` | optional once |
| 10 | comparisonOrTypeExpression 1215–1219 | `< > <= >= is as` | optional once, is/as take a type |
| 11 | shiftingExpression 1221–1223 | `<< >>` | star |
| 12 | additiveExpression 1225–1227 | `+ -` | star |
| 13 | multiplicativeExpression 1229–1231 | `* / %` | star |
| 14 | exponentExpression 1233–1235 | `**` | star |

B 1237–1269, 1702–1705 puts repeated prefix `-` and `!` above exponentiation.
Prefixes surround a postfix expression with at most one trailing `++` or `--`.
Member access, calls, indexing and question-mark suffix groups extend a
postfix expression. B 1295–1315 includes macro expressions as atoms.

**Associativity limit.** Optional and nonrecursive tiers exclude chains.
A star produces a flat repetition and leaves the AST fold unspecified.
The TLA+ machine uses a left fold as a representative for equal repeating
tiers. SMT and the compiler comparison admit both folds there. The probe
prints observed folds. In this checkout `ParseExpr.cj` 609–617 recurses on
equal precedence for coalescing and power. C1 **Operators** 543–620 gives
priority without a general tie-breaking rule.

### Conflicts resolved for these checks

* B 1190–1219 governs ranges as requested. C1 **Operators** 576–598 puts them
  above comparisons. The checkout follows that C1 ordering, so the range
  findings are relative to B.
* C1 54–57 and B 367–370 settle the lone underscore despite C1 20. C1 509–516
  supplies the rune prefix and both quote styles despite B 260–262. Treat
  the repeated colon as alternatives and exclude the active delimiter.
* C1 484 explicitly allows both raw quote styles. The narrower recursive
  examples C1 498–501 and B 346–349 show only double quotes.
* C1 344–354 and B 245–246 use DecimalFragment for fractional and exponent
  digits. B 251–252 repeats these names with DecimalLiteral. Use the former,
  permitting leading zeros in these fragments. Use the written FloatLiteral
  alternatives for suffix scope.
* C1 177 supplies the dollar newline restriction. B 1433–1435 lists only
  literalConstant, so the suite makes no positive claim for a dollar pattern.
  C1 419 is applied to physical NL inside a nested literal in a line hole.
  Increment/decrement findings use the syntactic production only. A later
  assignability rule may still rule out a syntactically valid operand.

## What the checks establish

For grammar predicate G and modeled recognizer M, **soundness** excludes
`M and not G` and **completeness** excludes `G and not M`. Each normative
SMT check also requires satisfiable positive and negative grammar regions.
Timeout is 15,000 ms per query. Unknown, a missed mutation, a broken
anchor or a failed invariant fails the run.

* TLC and Python BFS explore all prefixes in 14 modes. Bounds are six events
  after a comment opener, two operator tiers, one termination context and
  four events elsewhere. XID and full-word keyword classes, validated
  digit fragments, quote-relative delimiters and complete hole items are
  abstract events. The raw mode uses a two-hash opener. Negative controls
  close nested comments prematurely and reject raw names.
* SMT uses unbounded integer summaries for lengths, digit maxima and fence
  counts. It considers two candidate raw closes, up to five normal string
  events, five hole slots, seven balanced-delimiter events, four unary or
  postfix categories and two infix operators. XID, NFC, validity of each hole
  item, and syntactic extendibility at an ordinary newline are parameters.
  NFC examples use Python normalization on selected stable spellings.
  The checks do not certify Unicode tables, decoded scalar validity, all
  tokenizations, full expression parsing or subsequent type checking.
* A separate Z3 query enumerates **all** extra and missing strict precedence
  pairs in the checkout table. Python cross-checks that projection. The
  observed keyword audit includes parser treatment of get and set. The
  compiled `Probe.cj` reads complete isolated examples using the selected
  release libraries, checking diagnostics and EOF. It checks literal kinds,
  raw values, name spellings and AST root operator columns. Case generation
  covers all ordered infix pairs. The middle operand after `<` is numeric to
  exclude generic arguments. This empirical layer assumes the libraries
  correspond to their source. It cannot prove unrestricted compiler conformance.

**[FIND-UNSOUND]** records an extra acceptance, role, order or tree.
**[FIND-FP]** records a missing required result. A wrong tree can yield both.
Every line lists the specification section, checkout-relative source line
and all grouped witnesses. Counts include multiple witnesses and independent
table and parser observations of the same issue. They are not counts of
distinct compiler bugs. Findings never change the exit status.

