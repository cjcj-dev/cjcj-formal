# Verification results for cjcj-tools

## Status at v0.0.10

F2 is fixed: only raw emissions are reversed, so repeated normalization keeps the tie order. The F2 witness describes the old code. The cjprof line-number change (32-bit to 64-bit) is not reviewed yet, so this suite still fails.

The main discrepancy is **F8**. A valid call takes two formatting passes to reach a fixed point. The non-whitespace tokens survive both passes. The suite verifies idempotence for a stable layout fragment and records a counterexample to the unrestricted claim.

## Reproduction and interpretation

```sh
export TMPDIR=/root/cj_build/.tmp_work
python3 /tmp/wave24_codex_formal/tools_cjpm_lint_fmt_cov_prof/run.py
```

The runner uses Python 3 and `z3-solver` (tested with Z3 5.5.0). It reads `/root/cj_build/wt_010_tools` by default. Use `--repo PATH` or `CJCJ_TOOLS_ROOT` to select another checkout. Source locations refer to revision `985f9bad987f898278bec15630207dc1d09b08fa`.

Exit 0 requires **47 proved SMT obligations, 6 exhaustive finite models, 12 detected mutations and 8 expected discrepancy witnesses** at this revision. Each SMT query checks satisfiability of its premises before testing the negated property. A missing declaration or source pattern, an infeasible premise, solver uncertainty, an unexpected counterexample or a missing expected witness fails the run. Expected witnesses show why the stronger properties cannot be claimed. The 12 mutations are synthetic negative controls.

The manifest links 95 distinct files and 180 declarations to models. The baseline is the local `cjcj-formal` manifest set at HEAD `98e34b5bf9d6c3b39450e29fa419ed9ce79fe8ee`. I used its `scripts/check_source_anchors.py` entry extraction, repository aliases and scan directories. The `new` flag records absence from that snapshot. **67 previously unanchored production .cj files** comprise 25 cjpm, 37 cjlint, one cjfmt, two cjcov and two cjprof files. Two additional Java bindings are new and excluded from that count. The remaining 26 files supply shared definitions and previously covered implementation paths.

The models abstract source behavior. They do not mechanically translate Cangjie or establish compiler equivalence. In addition to the Python run, I tested F3, F4, F6, F7 and F8 using temporary builds from this checkout. Those native checks used the local SDK and compiler dependencies from `wt_010_cjcj`. The default run needs no native build.

## Discrepancies

### F8 · cjfmt changes an already formatted call

**Reproduced with the compiled formatter.** Set `linelimitLength = 16` and `indentWidth = 4`. Use LF and run `cjfmt -f input.cj -o one.cj -c fmt.toml`, then repeat with `one.cj` as input and `two.cj` as output.

Input

```cangjie
main() {
    f(x, abcdefgh)
}
```

Pass one

```cangjie
main() {
    f(x,
        abcdefgh
    )
}
```

Pass two

```cangjie
main() {
    f(
        x,
        abcdefgh
    )
}
```

A third pass was byte-identical to the second. The width and indent are accepted at `packages/cjfmt/src/Options.cj:126` and `packages/cjfmt/src/Options.cj:130`. The fill planner minimizes overflow, break penalty and line count at `packages/cjfmt/src/Document.cj:206` through `packages/cjfmt/src/Document.cj:211`. Of the eight break combinations, the first pass uniquely prefers breaks after the comma and before the closing parenthesis. On reparse, `packages/cjfmt/src/Frontend.cj:147` and `packages/cjfmt/src/Frontend.cj:149` mark the list multiline even with the first argument beside the opener. At `packages/cjfmt/src/Layout.cj:273`, `packages/cjfmt/src/Layout.cj:287` and `packages/cjfmt/src/Layout.cj:289`, this forces both delimiter breaks. The syntax check at `packages/cjfmt/src/Main.cj:29` accepts both layouts. A regression test should compare the first and second outputs for this input.

### F1 · cjpm version grammar admits an out-of-range component

The decimal grammar at `packages/cjpm/src/config/verify.cj:22` allows `9223372036854775808.0.0`. The requirement grammar incorporates that expression at `packages/cjpm/src/config/verify.cj:27`, and the validator accepts a match at `packages/cjpm/src/config/verify.cj:217`. The single-version path at `packages/cjpm/src/config/dep_version.cj:136` reaches `Int64.parse` at `packages/cjpm/src/config/dep_version.cj:35`. The major component exceeds Int64.Max by one. This is a validation-domain mismatch. The model makes no claim about how callers surface the parse failure.

### F2 · cjlint deduplicates but reverses ties on a second normalization

The key at `packages/cjlint/src/Report.cj:61` includes file ID, length-prefixed path, start line, column and rendered description. Two different descriptions at one nonzero point survive. The descending input-index tie breaker at `packages/cjlint/src/Report.cj:79` maps [A, B] to [B, A] and back on a second call. Zero positions bypass deduplication at `packages/cjlint/src/Report.cj:60` and also reverse at `packages/cjlint/src/Report.cj:73`. This behavior follows the reference ordering comment at `packages/cjlint/src/Report.cj:50`. The CLI normalizes once at `packages/cjlint/src/Main.cj:241`. The discrepancy concerns a stronger repeat-normalization property.

### F3 and F4 · cjprof flat percentages differ from inclusive sample counts

**Reproduced with a compiled harness** calling `SampleReport(p).flat()` on a profile containing one sample with a single trace. Its frame ID resolves to symbol F.

| ID | Leaf-first trace | Children | Self | Inclusive fraction of samples containing F |
|---|---|---:|---:|---:|
| F3 | [F, F] | 200.00% | 100.00% | 100.00% |
| F4 | [F] | 0.00% | 100.00% | 100.00% |

`packages/cjprof/src/report.cj:75` adds the weight once to the total. `packages/cjprof/src/report.cj:84` and `packages/cjprof/src/report.cj:85` accumulate every occurrence. `packages/cjprof/src/report.cj:87` credits the leaf and `packages/cjprof/src/report.cj:88` subtracts singleton weight from Children. `packages/cjprof/src/report.cj:100` prints both percentages. The flat report therefore cannot be interpreted as inclusive sample membership. The flame trie uses a different algorithm at `packages/cjprof/src/report.cj:107` and `packages/cjprof/src/report.cj:112`. Its monotonicity proof still holds.

### F5 · cjprof Java binding changes the sign of high-bit line values

`packages/cjprof/src/hprof.cj:144` reads four bytes as an unsigned value. `packages/cjprof/src/analysis.cj:189` prints that value for named files. The wrapping conversion at `packages/cjprof/src/jni.cj:17` and `packages/cjprof/src/jni.cj:18` feeds `packages/cjprof/src/jni.cj:217` and the signed field at `packages/cjprof/java/com/cjprof/jni/model/Frame.java:24`. Bytes 80 00 00 00 yield 2147483648 in the native representation and −2147483648 in Java. The model proves equality up to 2147483647. It does not assign a source position to reserved or sentinel values.

### F6 · cjtrace-recover strips the leading underscore before exact lookup

**Reproduced with the compiled tool.** A mapping row `_CN7default15ordinaryControlHv _control file.cj` is stored under the literal key at `packages/cjtrace-recover/src/cjtrace-recover.cj:236`. The frame `at _control(SOURCE:17)` passes through unchanged because `packages/cjtrace-recover/src/cjtrace-recover.cj:294` removes the underscore before the lookup at `packages/cjtrace-recover/src/cjtrace-recover.cj:297`. With the same mapping, `at __control(SOURCE:17)` recovers as `at default.ordinaryControl()(file.cj:17)`. Looking up the exact symbol before trying the alternate spelling would preserve both cases.

### F7 · cjtrace-recover drops bare carriage returns

**Reproduced with the compiled tool.** The input bytes `first\rsecond\n` produce `firstsecond\n`. At `packages/cjtrace-recover/src/cjtrace-recover.cj:271` the separator is LF. `packages/cjtrace-recover/src/cjtrace-recover.cj:167` starts a new record only for that separator, and `packages/cjtrace-recover/src/cjtrace-recover.cj:172` discards CR. This violates a line-count contract that accepts CR alone. LF and CRLF agree in the finite model.

## Proof boundaries

| Area | Scope and assumptions |
|---|---|
| Resolution and locks | Numeric Int64 triples, open-bound carry and borrow, three candidate ranks, union and intersection, yanked and banned candidates, v0 preferences and v1 identity pins. The two-module search checks 32,768 availability and dependency combinations against exhaustive enumeration. Lock ordering checks every permutation of three symbolic keys and three dependency names. Fixed payload serialization, successful I/O and a common lexical order are assumed. |
| Workspace and rebuilds | Workspace subset checks use 16-bit membership sets. All 65,536 four-vertex directed graphs include self-loops. Kahn release order is compared with transitive closure, then sink relocation is checked. Scan fingerprints use equality of computed content and argument fields. Dirty propagation covers a four-task chain before execution. There are 15,625 six-action cache histories. Hash collisions and post-build cutoff optimization are outside scope. Watcher safety covers one path at a time without a delivery guarantee. |
| Target routing | The runner reads all ten Wasm aliases and compares the equality branches with the declared inventory. It models host-equivalent targets, native cross targets, unsupported Wasm, WASI previews 1–3, JS, Node eligibility, adapters, output suffixes, test directories and configuration gates. |
| Lint | The source inventories supply the 60 rule IDs. The 37 guarded calls are checked over arbitrary selections given their frontend inputs. Handler diagnostics are abstract inputs. Rule algorithms, locale-specific rendering and full JSON parsing are outside scope. Findings alone leave a successful analysis at exit 0. Invalid encoding, configuration errors, exceptions or frontend failure give exit 1 under normal invocation. |
| Formatting | The reparse guard preserves arbitrary sequences of token kind and token key, AST kinds and separately normalized comments. Comment attachment and raw interpolated spelling are outside that equality. The layout induction assumes stable document modes, token widths and options. There are 16,384 retokenized whitespace variations of a two-argument call at a fitting width. F8 separately recomputes multiline classification. |
| Coverage and profiles | Line priority, branch saturation and report addition preserve 0 ≤ covered ≤ total for representable sums. Percentage rounding uses an exact mathematical half-unit error bound, without an IEEE-754 implementation proof. Flame counts use nonnegative weights and representable UInt64 totals. A second check enumerates 2,744 three-stack streams over two symbols at depths 1–3. |
| Trace locations and cjd | Mapping conflicts, path enrichment, positive line preservation, zero suppression, runtime filtering and 1,024 LF/CRLF streams are modeled. The single-frame abstraction assumes a successful match and ordinary decimal locations. This checkout contains no cjd implementation. The cjd obligation only checks a proposed consumer contract mapping a known one-based line to a zero-based row and back. No cjd file or symbol is claimed. |
