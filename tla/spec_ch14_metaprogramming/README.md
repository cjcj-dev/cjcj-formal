# Chapter 14 verification

## Normative baseline

All line numbers below refer to `/tmp/cangjie_spec/docs/Chapter_14_Metaprogramming.md`.
Section numbers follow the heading order in Chapter 14. The scope is ordinary
token macros. §14.2.3 Late-stage Macros (728–825) has distinct syntax-node
types and runs after type analysis.

* **§14.1 `quote` Expression and `Tokens` Type**, 23–58, 69–95, 97–113,
  145–174. Require `quote(...)` with at least one parameter. Legal token
  values, interpolations and macro calls form a Tokens sequence. Discard
  comments, non-lexer terminators and non-separating newlines. Preserve
  expression-separating newlines. Balance parentheses at every prefix and at
  the end, ignoring escaped ones. Literal `@` and `$` require a backslash.
  Line 100 forbids consecutive evaluated quotes without interpolation.
  Interpret the explicit four-token example `quote(quote(x))` as quoting
  lexical data, with no second evaluation. Concatenation creates a new sequence.
* **§14.1.1 Code Interpolation**, 176–219, and **§14.1.2 Evaluation Rules
  for `quote` Expressions**, 221–325. Only inside quote, the highest-precedence
  unary prefix `$` introduces interpolation. It has no independent expression
  type. Require a valid expression implementing ToTokens. Use `$(expression)`
  (56–58) and the illustrated `$identifier` shorthand. Splice its toTokens()
  output in source order, preserving ordinary tokens, multiplicity and
  boundaries. Tokens converts by identity. Evaluate interpolations even in
  arguments of quoted calls, deferring those calls until reinsertion.
* **§14.2.1 Macro Declarations**, 348–399, 431–434. Require a named
  `public macro` with exactly one Tokens input or two Tokens parameters
  (attribute first, then input). Result is Tokens even when omitted.
  The body may be a block or `= expression` (354). Macro names cannot be
  reassigned.
* **§14.2.2 Macro Invocations**, 445–524, 529–584, 663–691. Require
  `@name`, matching attribute form and optional attribute delimited by
  square brackets before input. Balance unescaped brackets within attributes
  and unescaped parentheses within parenthesized input. Escape literal `@`.
  Use the explicit nonempty requirements and error examples at 495/499, 612 and
  626–628 over the stars at
  452/479 and empty-call examples such as 859. Parentheses can be omitted
  only for the listed declarations (in legal positions) or a macro call.
  The list covers functions including operators, static initializers, structs,
  classes and their constructors, enum declarations and cases, interfaces,
  variables excluding parameters, properties and extensions.
  Reparse expanded code in its required context, using tokens directly
  for token consumers. Empty output cannot supply a required expression.
* **§14.2.2 Macro Invocations**, 697–725, and **§14.2.5 Nested and
  Recursive Macros**, 922–970. A generated call starts after its generator
  finishes. Argument calls finish before the enclosing call starts. No
  additional scheduling order is specified. Concatenate results in input
  order even if siblings finish out of order. InsideParentContext tests for
  the specified enclosing invocation. AssertParentContext throws on a miss.
  SetItem sends key/value pairs. GetChildMessages(name) receives the maps
  from matching children, without an assumed delivery order. The example
  uses two keys. No duplicate-key policy is inferred. These are the chapter's
  spellings of the assertParentContext, insideParentContext, setItem and
  getChildMessages operations.
* **§14.2.4 Macro Scope and Package Imports**, 832–850, 867–915.
  Define macros only at file top level in a macro package with package-wide
  scope. Only macros may be externally visible there. Ordinary imports use
  general import rules. Re-export of a macro package needs another macro
  package (873). The reverse cross-kind public import is also marked erroneous
  (899). Same name in one package permits one of each attribute form.
* **§14.2.5 Nested and Recursive Macros**, 928, 975–1046, and
  **§14.2.6 Restrictions**, 1053–1083. Same-name nesting of invocations is
  allowed. Self-recursion in a definition needs a token context (summary
  specifies quote) and a terminating case to finish. Otherwise require
  different packages, an import and prior compilation of the definition,
  including for nested calls. Cyclic macro imports are forbidden.

## Running the suite

From this directory with Python 3.10+ and the `z3-solver` package installed, run

```sh
python3 run_spec_ch14_metaprogramming.py
python3 run_spec_ch14_metaprogramming.py --cjcj /root/cj_build/wt_010_cjcj
python3 check_spec_metaprogramming_smt.py
```

The first two commands run the full suite. The last runs just SMT.
The checkout defaults to `/root/cj_build/wt_010_cjcj`. The runner honors
`CJCJ_ROOT`, with `--cjcj DIR` taking precedence. It uses the JRE and
`tla2tools.jar` under `/tmp/npt_tlc_dl`, falling back to Java on PATH.
Missing TLC dependencies produce an explicit skip. Each TLC process works in
a temporary subdirectory of this suite. Source files are only read.

## What the proofs establish

Soundness rules out a reference machine result outside the specification.
Completeness rules out a specification result missing from the machine.
Each Z3 check asks for a counterexample to one inclusion, with the same
free inputs and observable outputs on both sides. Both must be UNSAT.
Every pair also needs SAT witnesses for acceptance, rejection and a faulty
machine in each direction. Timeout is 15,000 ms per query. An unknown result
fails the check.

| Area | Reference semantics and bounds |
|---|---|
| Delimited bodies | TLA+ and Python enumerate 0–2 normalized units in each mode and longer examples through length 5. Escape and hole classifications are inputs here. SMT compares prefix counts with a scanner over five slots, with ignored units available for shorter bodies. It checks raw slash handling and switches matching delimiters by mode. |
| Interpolation | A whole parsed expression is an atom. The TLA+ and BFS scanners enumerate 0–4 symbols plus shorthand and extra nested/closing cases. SMT uses eight slots including trailing padding, up to three parenthesis pairs, a quote-context bit and a ToTokens bit. |
| Preservation | SMT checks the length and token at an arbitrary index for one unit and a three-part append fold. Payload arrays have unbounded lengths. A token ID represents its kind and spelling. Newline classification, valid macro heads, expression validity and conversion payloads are supplied by the abstraction. |
| Expansion | TLA+ and BFS compare enabled calls against the dependency relation at every reachable prefix for two children, their parent, a generated call and an independent call. SMT instead sweeps seven time slots over four calls with symbolic argument and generation edges. A witness requires overlapping siblings. |
| Context | TLA+ observes the outcome of testing each call for parent Outer, then verifies both two-key child maps and input order. Error observations are independent probes. SMT walks up to three ancestors and filters three senders by name, checking membership and either key for arbitrary values. |
| Packages | TLA+ and BFS enumerate declaration and re-export combinations with arity 0–3. SMT checks arbitrary nonnegative arity, attribute form, effective result type, duplicate forms, accessibility, re-export, cross-package use and recursive exceptions. A separate proof compares transitive closure against dependency-first compilation on all three-package import graphs. |

The normal configuration uses `Fault = 0`. The runner also requires matching
invariant failures from TLC and BFS for six independent changes.

| Fault | Change | Expected failure |
|---|---|---|
| 1 | Accept an empty body | Soundness |
| 2 | Reverse a splice | Soundness |
| 3 | Reject ordinary imports | Completeness |
| 4 | Release the parent early | Soundness |
| 5 | Force sibling order | Completeness |
| 6 | Lose child messages | Messages |

## Interpreting the comparison

`audit_cjcj.py` checks the declarations and regex anchors, then probes
specific branches in the selected checkout. The parser records import
modifiers. Package-kind validation is checked at its downstream decision
in `packages/modules/src/ImportDiagnostics.cj`. The audit also follows the
parser's acceptance of `@!` through the later rejection of this prefix on
resolved macro calls.

Each advisory cites a chapter heading, line range, source function and
current source line. `[FIND-UNSOUND]` indicates possible excess acceptance
or a wrong result at the inspected stage. `[FIND-FP]` indicates a possible
rejection of legal input. `[SOURCE-DRIFT]` identifies evidence that needs
review on a changed checkout. These are static observations. Later phases
may affect the final diagnostic. The proofs cover the reference abstractions
above and do not establish whole-compiler conformance, full parsing or
termination of arbitrary macro programs.
