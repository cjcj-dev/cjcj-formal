# stdx JSON, URL and serialization contracts

Run `python3 run_stdx_json_url_ser.py` from this directory with Python 3.10+
and `z3-solver`. For a local installation use
`TMPDIR="$PWD" python3 -m pip install --no-cache-dir --disable-pip-version-check --target .deps z3-solver`.
TLC runs when the runner finds Java with a tools jar or a `tlc` command.
Set `TLA2TOOLS_JAR` to select a jar and `JAVA` to select Java. The local
tool directories `.deps` and `.tools` are ignored by Git.

The checks run offline. They model the algorithms, without compiling stdx
or reading its sources at runtime. `anchors.json` maps the models to the
stdx checkout for the repository's separate source-anchor checker.
`[NEG]` means a deliberately faulty variant or invalid input was caught.
`[FIND]` records a source discrepancy and does not affect the exit code.
A missed negative control, solver unknown, TLC error or differing state
count fails the run.

## Scope

- **JSON** checks one text. The stream model pairs a writer stack and
  pending name with a reader grammar, including a separate peek state.
  Its five frames include the text sentinel. Python tests the real
  stream limit of 100 frames and the tree parser limit of 100 containers.
  The lexer uses decimal RFC 8259 syntax and the stdx scalar policy for
  escapes. Prefix extensions and I/O buffering are outside the model.
  Python tests the 15/17 significant digit algorithm on boundary mantissas
  for every finite binary64 exponent. The check uses binary64 reparsing.
- **URL** explores paths up to four tokens. Each token owns its initial
  slash. This preserves repeated slashes and distinguishes relative paths.
  The BFS compares every path with a separate cursor implementation of
  RFC 3986 §5.2.4. TLC checks termination with weak fairness. Python tests
  §5.4 resolution plus empty delimiters and encoded dots on an ASCII URI
  subset with UTF-8 escapes, reg-names and bracketed IPv6.
- **Serialization** checks typed values, arrays, string-key maps and options
  whose present values serialize to non-null models. The seven tag numbers
  in the proof are local labels for the concrete DataModel classes. Multiple
  Cangjie types can use the same class. There is no numeric wire format
  implied by this proof.

## Z3 obligations

Each counterexample query has a 15,000 ms timeout and a satisfiable domain.
Surrogate decoding and constructor dispatch have both inverse laws. The URL
codec proof covers all octets in both modes. The inverse consumes exactly
one encoded unit, so concatenation gives the byte-string roundtrip. UTF-8
validation is tested separately in Python.

Dot removal uses induction on an arbitrary finite token sequence. Rules A–E
strictly decrease remaining token count. The initially empty stack stays
free of dot segments and only the first token can be bare. This preserves
token boundaries under concatenation. On a second pass every step consumes
one token and copies it to the matching output index. The empty prefix is
unchanged, so the final output equals the first pass for every length.

## Source observations

The runner prints witnesses and exact lines relative to the stdx root.
The JSON witnesses exercise a trailing object comma on peek and a first
object value without a name. The resolution witnesses cover an authority
with an empty base path, an explicitly empty reference authority, and a
rootless path treated as opaque. Nested options lose the distinction
between `Some(None)` and `None` because both produce `DataModelNull`.
