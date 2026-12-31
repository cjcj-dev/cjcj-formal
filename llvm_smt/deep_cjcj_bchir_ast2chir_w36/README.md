# Wave 36 BCHIR, constant evaluation and lowering

Set `CJCJ_ROOT` to the pinned checkout and run from this directory with Python 3 and Z3. The coverage engine is loaded from `FORMAL_ROOT`, which defaults to this repository. Z3 retries an unknown result once with a 15,000 ms timeout. A second unknown fails the run.

```sh
python3 run.py
python3 verify_anchors.py
python3 findings.py
python3 sensitivity.py
```

## What the results mean

Each fixed query asks whether a symbolic prestate satisfying the stated domain can produce a result different from the independent contract. The negative query changes one part of the modeled execution under the same domain. Each pair requires UNSAT then SAT. Persistent unknowns and unexpected answers fail the run. The solver uses nested push/pop scopes and an explicit 5000 ms timeout. The `fixed` label follows the Wave 34 protocol. The suite makes no source fixes.

| Module | Pairs | Contracts |
| --- | ---: | --- |
| machine.py | 145 | Stack and PC transitions, operand spans, pool and backing storage, frames, exception handlers, relocation |
| folding.py | 111 | Fuel, commit gates, numeric representation and arithmetic, diagnostics, string and tuple conversion |
| lowering.py | 49 | Lazy branches, decision chains and tables, loop targets, delayed exits, catch and finally routing |
| closure.py | 21 | Free operands, duplicate suppression, capture order, direct calls and environment layout |
| Total | 326 | One manifest entry and two solver queries per model |

The checkout groups interpreter code under `packages/chir/src/bchir`, AST lowering under `translate`, and constant evaluation and closure conversion under `opt`. Several contracts share a declaration. The manifest records the primary declaration for each model. Cross-stage contracts also read helpers such as `OpCodes.cj`, `OverflowChecking.cj`, `ArenaIds.cj` and `ChirArenaClone.cj`.

## Extraction and assumptions

- `core.py` uses the coverage engine's declaration and end lines. It reads the corresponding production text, checks ordered control-flow fragments, and translates selected expressions, match arms, counts and successor names. These are hand-written models of selected source paths. They do not execute the compiler or automatically translate arbitrary Cangjie syntax. The sensitivity test changes source fragments in memory and requires 13 fixed queries to become SAT.
- Instruction steps assume a complete instruction, representable index arithmetic, sufficient arguments, compatible kinds and a successful selected path. Integer operations use bit vectors. Counts, PCs, abstract block IDs and mathematical ranks use integers. Stack cells outside the active prefix model retained storage. The saved caller BP is monotone, with a balanced callee prologue and body. INVOKE has an extra dummy operand consumed by DROP. Bounds checks on assertions describe their predicates, irrespective of whether assertions are enabled.
- Integer contracts compare folded values with machine semantics. Addition and subtraction check overflow and saturation at 8, 16, 32 and 64 bits. Full operand-pair comparisons for multiply, division and remainder use 8 bits. The suite checks zero divisors separately on 64-bit cells. Native widths use both pointer modes. Floating-point checks cover kind and layout only. String round trips assume valid UTF-8 and a representable byte count. Tuple conversion assumes successful element conversions.
- End-to-end match lookup, ordered guards and structural equality use up to four entries, with separate symbolic index, progress and one-step invariants. Catch alternatives use three symbolic predicates. Loop and finally models assume well-formed nesting and use arbitrary depths under the documented arithmetic bounds. Capture induction checks an arbitrary operand and set member. The nested trace uses four operands in two owned groups. Ordering assumes an acyclic arena, valid SSA definitions and disjoint capture and original parameter IDs.
- Dispatch fuel bounds executed instructions and charged raw-array elements. It does not establish termination for all helpers on malformed input. [FINDINGS.md](FINDINGS.md) separates stronger contracts falsified by source behavior from the deliberate mutants. Those witnesses are outside the paired counts.

## Source and evidence checks

`verify_anchors.py` calls `entries`, `production`, `extract_symbols`, `references` and `resolve` from the actual coverage engine. It also requires a literal pattern on the exact declaration line. Because the anchor checker discovers suites relative to its own file, the verifier runs an unchanged copy in an isolated temporary tree beneath this directory, with only this manifest and the specified compiler checkout. It never stages files in a repository.

`run.py --manifest` regenerates the local manifest after solving. `findings.py --write` regenerates the report after replaying the source witnesses. Normal invocations compare against the existing files. The stored logs capture the validated run and the separate checks.
