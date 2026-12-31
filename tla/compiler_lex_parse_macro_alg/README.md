# Compiler frontend algorithm checks

Run `python3 run_compiler_lex_parse_macro_alg.py` from this directory. The script
also accepts an absolute invocation from any working directory. It reads the
checkout at `/tmp/wt_cjcj_integrated` or `CJCJ_ROOT`. It never invokes the compiler.

Z3 is required as an executable, Python package or shared library. Run
`python3 check_lex_parse_macro_smt.py` for the proofs alone. Each solver check has
a 15,000 ms timeout. A proof requires satisfiable assumptions and an unsatisfiable
negated claim. The solver must also find witnesses for the seeded mistakes.
Unknown results fail the run.

TLC runs when a launcher or Java and a tools jar are available. Set `JAVA` and
`TLA2TOOLS_JAR` to select them explicitly. The runner confines generated files to
a temporary directory here. It checks the distinct state count against Python BFS
and requires a Safety violation for each of six faulty models.

## Scope

- **LexParseRecovery** explores seven context-sensitive events. The stack tracks
  comment nesting, raw delimiters of one or two hashes, quotes, braces, splice
  parentheses and recovery brackets. END unwinds outstanding recovery calls.
  An active state's rank is twice the remaining event count plus stack depth
  plus one. Terminal states have rank zero. A retained semicolon ends the call,
  and a newline is always consumed. Escapes are atomic.
- **Lexing** uses ASCII witnesses for delimiter overlap, surplus hashes and
  unsuffixed integers. The hash proof covers positive UInt32 opening counts
  and consumes exactly that many closing hashes. The comment induction covers
  ordinary steps before diagnosis. The newline failure path is checked separately.
- **Parsing** reads the compiler's indexed precedence table. Recursive expression
  descent strictly increases the pair of precedence and input position. Equal
  levels are allowed for exponentiation, coalescing and the initial assignment
  dispatch. The rank assumes finite input and returning atom and type parsers.
  The tree comparison omits the type RHS of IS and AS. Generic speculation
  covers reference and primitive arguments, nested lists, trailing commas,
  comma-sensitive followers and transactional rollback.
- **Macros** treat parenthesized splice payloads as balanced token streams.
  SMT checks index preservation across a replacement, including deletion.
  Formatter checks compare token spellings after re-lexing all triples from a
  17-token vocabulary, erasing horizontal whitespace and retaining newlines.

The results concern these algorithm models. Source anchors and extracted tables
check correspondence with the checkout. Each `[FIND]` is a non-blocking witness
from a source path outside the successful invariant or roundtrip domain.
