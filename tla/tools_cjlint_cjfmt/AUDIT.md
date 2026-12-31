# cjfmt and cjlint bounded logic audit

## Status at v0.0.10

The report tie order is now a reversal of raw emissions followed by a stable sort. Repeated normalization no longer flips ties, so that finding is fixed.

The block formatter reached a fixed point after one pass in both models. A separate multiline comment search found **eight input and line-ending combinations that need a second pass**. The lint model also found a case where the diagnostic language changes suppression.

These pure logic checks use synthetic inputs. They do not run the Cangjie compiler or either tool. Source paths are relative to `packages/` in `/tmp/wt_tools_009_lsp` at `3ae7f9fddb918f5ca9e46c512bd18443931cb1c8`. Both source directories have identical Git tree IDs at this checkout and the tools pin `e48eb1be331c42bc75a2b0bd6d42eb46c82cce69`.

## Verified bounds

| Check | Domain and result |
| --- | --- |
| TLC | Seven invariants passed. 2,661 distinct initial states, 51,927 generated states, 38,571 distinct states, depth 11, empty queue. |
| Python formatter BFS | 2,156 balanced words of length 0–5 × three spacing profiles × three indent widths × LF or CRLF. All 38,808 runs passed, with 38,790 changed outputs. |
| Comment search | 430 distinct block spellings × two output line endings. All 860 preserved their keys and satisfied `F³ = F²`. Exactly 852 satisfied `F² = F`. |
| Rule pipeline | 357 preorder forests × four rule selections × four directive histories. All 5,712 results matched the traversal and report oracles. |
| Suppression | 11,111 histories of length 0–4 over ten events, plus 72 configurations and focused boundary cases. |
| Normalization | 11,111 batches of length 0–4 over ten findings, all matching the first-occurrence and position-group oracle. |
| Negative controls | All 21 mutants detected. Python exited 0 in 1.11 s on a timed run. |
| Source anchors | All 12 entries in this manifest passed, covering 90 symbols and patterns. The repository-wide command skips entries for repositories omitted from the invocation. |

## Formatter contract

`FormattingInput` parses the file. `Syntax.collect` merges lexer comments with code by source offset and records AST kinds in preorder. `sameProgram` checks parse success, the kind sequence, ordered noncomment kind/key pairs and ordered comment keys. A failed check restores the original text. See `cjfmt/src/FormattingInput.cj:10-35`, `cjfmt/src/Frontend.cj:71-81,96-124,256-270,348-411` and `cjfmt/src/Main.cj:14-35`.

TLC enumerates every balanced word of length 0–4 over braces, two statement atoms, a line comment and a block comment. Each has a compact or broken input profile and a fixed indent width of 0, 2 or 4. Output items record spelling and either an inline gap or indentation at a line start. `Emit` advances one item. `Commit` feeds the first output into the second pass. Four separate branches perturb validity, AST shape, code or comments one at a time and terminate after the acceptance decision.

* `TypeOK` bounds the state. `LayoutOK` checks depth against independent prefix counts, dedentation before closers, inline empty blocks, line-comment termination and interleaving.
* `TokensPreserved`, `CommentsPreserved` and `ShapePreserved` compare committed projections with the original. `GuardOK` requires acceptance on both clean passes and exact rollback on each perturbation.
* `Idempotent` compares the complete second output with the first, including abstract gaps. Terminal states stutter.

Python renders whitespace, tokenizes the result again and compares full strings on the next pass. Cases include quoted comment markers, invalid brace sequences, empty input, capped blank lines and the final line ending. The separate comment search combines ordinary and doc openers with one to three CRLF-separated rows drawn from empty, space, star, star-space-x, x and double star. It removes duplicate spellings before formatting. See `cjfmt/src/Layout.cj:50-72,140-158,180-187,266-291,309-320`, `cjfmt/src/Document.cj:107-126,249-266,303-308` and `cjfmt/src/Options.cj:124-135`.

The domain is a whole-file fragment with hard line breaks. A statement atom stands for a complete statement and braces stand for AST-marked blocks. The checks do not establish full AST equivalence or cover arbitrary Cangjie syntax, region formatting, macros, interpolation, nested comment lexing or width-driven fill decisions.

## Lint contract

The walk projects two rules onto forests of at most three nodes. Tags represent a public untyped variable, a public untyped function with a bad name, a private function with a bad name, and a neutral node. The parse rule `G.DCL.02` emits at the identifier. The later `G.NAM.04` emits at the function start. Both prune variable children. An ancestor-based oracle checks the preorder cursor. The pipeline adds duplicate emissions and a finding from a non-input path, filters by input and suppression, then normalizes. See `cjlint/src/Rules.cj:63-100,148-157`, `cjlint/src/FrontendPipeline.cj:145-155,181-188,228-232` and `cjlint/src/Main.cj:222-251`.

The suppression model reads only comment tokens, accepts known `!ID` words, replaces tabs, pairs nested regions in LIFO order and tests the finding's start line. Local directives apply on the comment's opening line. Matched regions include the opener and exclude the closer. A separate forward search matches every opener by nesting depth. Focused checks cover same-line pairs, both flags in one comment and a multiline token. Config cases vary the rule, normalized path, line and optional column. See `cjlint/src/Controls.cj:96-104,115-166` and `cjlint/src/Reference.cj:6`.

For a nonzero position, the first finding wins on file ID, path, line, column and description. Kind and end position do not participate. The model uses a tuple for the length-delimited key. Zero positions bypass deduplication and sort first. Remaining positions sort by file ID, path, line and column. All ties reverse emission order. The oracle finds the earliest matching index pairwise and reverses each position group. `IsZero()` is an explicit input flag. See `cjlint/src/Report.cj:50-83`. These checks assume stable per-file source and valid configuration, and abstract away semantic analysis and other rules.

Each negative control checks its baseline against the same expected value. Nine formatter controls omit a guard comparison, lose a token or comment, dedent late, swallow a token after a line comment or accumulate final breaks. Twelve lint controls perturb selection, pruning, stack discipline, lexical context, rule and endpoint matching, config columns, uniqueness, path or description identity, zero positions or tie order. Any surviving mutant or failed baseline raises an error even under Python optimization.

## Logic edge cases

These are model witnesses derived from source inspection. They are separate from the injected faults.

* **[FIND] A decorative star can delay convergence.** With LF output, `/*\r\n**/` becomes `/*\n */\n` and then `/* */\n`. The last star-only row is stripped and discarded. On the next pass the body is whitespace-only, so the empty-comment branch collapses it. All three keys are `/*`, so the guard allows both changes. The eight cases have an empty or space-only first row, one star on the last row, either opener and either output line ending. See `cjfmt/src/Layout.cj:55-72,307-319`, `cjfmt/src/Frontend.cj:396-411` and `cjfmt/src/Main.cj:25-33`.
* **[FIND] The guard cannot establish comment placement.** In the abstract grammar, `x /* a */ y // b` and `/* a */ x y // b` have identical separate projections. The models check renderer interleaving independently. This witness concerns the guard alone. See `cjfmt/src/Frontend.cj:348-368`.
* **[FIND] Suppression can depend on locale.** A message beginning `G.DCL.02：` uses a fullwidth colon. Splitting on ASCII `:` leaves translated text in the lookup key. Both a matching `!G.DCL.02` and an exclusion keyed by that ID miss the finding. See `cjlint/src/Main.cj:53-75`, `cjlint/src/Reference.cj:59-60`, `cjlint/src/Report.cj:13-33` and `cjlint/src/Controls.cj:145-151`.
* **[FIND] Unpaired markers are asymmetric.** An unmatched `-start` stays on the stack and has no effect. An unmatched `-end !G.DCL.02` falls through to a local ignore. A same-line pair pops the start without emitting a range. See `cjlint/src/Controls.cj:125-143`.
* **[FIND] Exclusion paths match substrings.** With matching ID and coordinates, `a.cj` also suppresses `src/data.cj`. The check uses `contains` after a suffix test on the configured path. See `cjlint/src/Controls.cj:159-164`.
* **[FIND] Report normalization is order-sensitive.** Two distinct descriptions at one point reverse on each normalization. The CLI normalizes once. See `cjlint/src/Report.cj:57-83` and `cjlint/src/Main.cj:239-251`.

## Reproduction

Run from the formal repository root. The subshell confines TLC metadata and Java temporary files to this suite.

```sh
python3 tla/tools_cjlint_cjfmt/bfs_tools_cjlint_cjfmt.py
python3 scripts/check_source_anchors.py --tools /tmp/wt_tools_009_lsp --no-siblings
(
  set -e
  cd tla/tools_cjlint_cjfmt
  mkdir .check
  export HOME="$PWD/.check" TMPDIR="$PWD/.check"
  /tmp/npt_tlc_dl/jre/bin/java -XX:-UsePerfData -XX:+UseParallelGC -Xmx768m \
    -Djava.io.tmpdir="$TMPDIR" -Duser.home="$HOME" \
    -cp /tmp/npt_tlc_dl/tla2tools.jar tlc2.TLC -workers 1 \
    -metadir .check/states -config FormatterIdempotence.cfg FormatterIdempotence.tla
  rmdir .check/tlc-* .check/states .check
)
```
