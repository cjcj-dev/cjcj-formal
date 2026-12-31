# Wave 37 sema expression and flow verification

Run from this directory with Python 3 and z3-solver installed.

```sh
python3 run.py
python3 verify.py
python3 counterexamples.py
```

Set `CJCJ_ROOT` to the pinned compiler checkout or use sibling discovery. The suite locates `FORMAL_ROOT` from its own path by default. All source access is read-only. The manifest identifies 335 separate obligations on 167 declarations in 26 files. Multiple effects can belong to one function.

## What is proved

* The 271 policies in `policies.txt` specify necessary and sufficient conditions for reaching particular effects. Each row names a source line, an optional first line for a local slice, a model, a Boolean requirement and the predicate to invert. The input letters refer to the named, pinned predicates in `bindings.json`. The operators are complement `~`, conjunction `&` and disjunction `|`. For example, the local-read policy requires a diagnosable, uninitialized read with no earlier forward-reference rejection, cross-function capture or lvalue exemption.
* `source.py` extracts each enclosing declaration with the official coverage engine. It reconstructs nested decisions, else arms and prior abrupt exits. The model starts at the recorded slice entry, within one iteration, case or callback when applicable. Other loops, callback results, helper calls and local data values are abstract inputs. Unmodeled statements must complete normally. Shared Option presence, tag tests and literal size comparisons are encoded where recognized. The solver checks both outcomes of each original policy for reachability, then searches for disagreement with the requirement before and after guard inversion.
* `semantics.py` adds 64 relational checks. It parses production operands, type tags, return values, state operations and AST construction order. Each negative control changes a source fragment in memory and uses the same translator and property. The checks cover flow facts for arbitrary nonnegative signed 64-bit indices, set operations, pending exits, type joins, numeric dispatch, payloads, and evaluation order. The subtype model uses subsets of four abstract inhabitants, with union as visible LUB. Direct candidate selection and match aggregation use three inputs. Nested boxing uses three wrappers. Trace checks bound interpolation to two parts, a tuple swap to two slots, and primary construction to one member and one residual statement. Other operations are checked at a single transfer or by an induction step.
* This checkout handles initialization in `LegalityOfUsage`. For `if let` and `while let`, the contract compares condition-flow facts with the successful and failed edges of pattern matching. The suite does not assert a separate sema AST rewrite for those constructs. Results apply to these abstractions and do not establish full compiler correctness.

## Evidence and maintenance

A fixed query searches for a violation. UNSAT proves the stated contract under its assumptions. SAT for the corresponding mutation demonstrates sensitivity. Solver scopes are isolated with push and pop. Queries start with a 5000 ms timeout and retry once at 15000 ms on unknown. A second unknown fails the check. Original-source SAT findings are listed separately in `FINDINGS.md`.

`verify.py` imports the official anchor checker and points its discovery root and scan directory at this standalone suite in memory. It runs the checker's main entry point with the required cjcj checkout and independently checks every qualified symbol and declaration line with `extract_symbols` and `resolve`. The verifier checks for drift by default. The authoring option `--write` rebuilds the local manifest, predicate bindings and source fingerprints. Review the policies and translators before refreshing pins against a different revision.
