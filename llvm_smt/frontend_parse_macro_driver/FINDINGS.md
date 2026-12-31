# Frontend, parser, macro and driver verification

The suite checks **72 production files and 186 declarations** at cjcj revision `b95b8ae0e8b6bfb694856bd3b7fbf73b275d6863`. Of these files, **49** were absent from the 158 manifests under `/root/cj_build/cjcj-formal`. The baseline uses `scripts/check_source_anchors.py` and its normalized repo and file pairs. The other 23 files supply shared definitions and algorithms.

| Package | Files | Previously uncovered |
|---|---:|---:|
| lex | 6 | 4 |
| parse | 12 | 7 |
| ast | 8 | 7 |
| macro | 19 | 14 |
| frontend | 9 | 6 |
| driver | 11 | 8 |
| modules | 7 | 3 |

Run with Python 3 and the `z3-solver` package. The runner sets `TMPDIR=/root/cj_build/.tmp_work` and reads `/root/cj_build/wt_010_cjcj` by default. Set `CJCJ_ROOT` to use a different checkout of the same sources.

```sh
python3 /tmp/wave24_codex_formal/frontend_parse_macro_driver/run.py
```

A passing run requires 26 Z3 proofs, 7 finite state explorations, the exhaustive comparisons below, 14 detected mutations and 7 expected discrepancy witnesses. Each SMT proof requires a satisfiable domain and an unsatisfiable negated property. Unexpected results, solver unknowns, missing witnesses and source drift fail the run. Mutation traces describe deliberate changes to the Python models. Only F1 through F7 concern the current source.

## Findings

### F1 · Single-line interpolation handles nested multiline literals inconsistently

`packages/lex/src/Lexer.cj:2295` calls the ordinary quoted-string helper without the outer newline policy. At `packages/lex/src/Lexer.cj:2282` it enters the triple-quoted scanner, which accepts a line terminator at `packages/lex/src/Lexer.cj:2353`. The raw-string branch forwards the policy at `packages/lex/src/Lexer.cj:2300` and rejects a newline at `packages/lex/src/Lexer.cj:2450`. The comment at `packages/lex/src/Lexer.cj:2451` states that this rule applies to any nested literal.

I ran the checkout's release compiler with `--experimental --output-type=cjo` on the following program. It exited 0. Changing only the inner delimiters from `"""` to `#"` and `"#` produced “unterminated single-line string” and exit 1. This establishes the behavioral difference. The language policy should determine which branch changes.

```cj
main() {
    let x = "${"""
ok
"""}"
}
```

### F2 · Three AST tags lack a kind-specific checker slot

`packages/ast/src/ASTKind.cj:239`, `packages/ast/src/ASTKind.cj:240` and `packages/ast/src/ASTKind.cj:241` assign 114 through 116 to EXCLAVE_EXPR, INLINE_ASM_EXPR and GLOBAL_ASM_DECL. The checker list ends with NODE at index 113 at `packages/parse/src/ASTChecker.cj:173`. The bounds test at `packages/parse/src/ASTChecker.cj:191` skips indexed dispatch for those tags. Generic checks still run at `packages/parse/src/ASTChecker.cj:184`. All existing 114 slots match their corresponding tags, including both interpolation nodes. Explicit no-op entries would make intentional omissions visible.

### F3 · Wire positions have a narrower domain than AST positions

`packages/macro/src/NodeSerialization.cj:30` enables wrapping and `packages/macro/src/NodeSerialization.cj:33` narrows the file ID. An AST file ID of 4,294,967,296 projects to zero. Lines and columns narrow at `packages/macro/src/NodeSerialization.cj:34` and `packages/macro/src/NodeSerialization.cj:35`. The worker uses the same field widths at `packages/macro/src/MacroWorkerProtocol.cj:12`. Its accessors read UInt32, Int32 and Int32 at `packages/macro/src/MacroMsgFormatStructs.cj:19`, `packages/macro/src/MacroMsgFormatStructs.cj:20` and `packages/macro/src/MacroMsgFormatStructs.cj:21`.

The 12-byte round trip holds for representable coordinates. This is an interface limit. The model does not establish that normal source allocation reaches an out-of-range ID. Validate the representable domain before encoding if callers can provide larger values.

### F4 · GetLambda checks the wrong index

`packages/ast/src/MacroNodes.cj:69` tests `nodes.size > i` and `packages/ast/src/MacroNodes.cj:70` indexes `nodes[i + 1]`. With an IfAvailable invocation, one named argument and `i = 0`, the guard passes and slot 1 is outside the vector. The same error occurs for `i = 2` on the three-element layout in `packages/ast/src/MacroNodes.cj:77`. The SMT check proves that `0 <= i && i < nodes.size - 1` protects the offset access. This is a helper-level counterexample. No compiler call path to the invalid index was assumed.

### F5 · A second deferred tool argument overwrites the first guard

`packages/driver/src/Tool.cj:265` stores one optional condition. Each call replaces it at `packages/driver/src/Tool.cj:339`. Expansion consults only the stored index at `packages/driver/src/Tool.cj:350`. After two guarded appends with both predicates false, the first argument is emitted. A single append satisfies the intended condition. The caller found at `packages/driver/src/Linux_CJNATIVE.cj:145` uses one append. This is a limitation for callers that compose multiple guarded arguments. A per-index map or a checked single-use precondition would address it.

### F6 · Singleton SCCs can contain a self-edge

`packages/modules/src/PackageManager.cj:105` adds an in-group edge without excluding the current package. `packages/modules/src/PackageManager.cj:62` accepts a component based on size alone. The one-vertex graph A → A passes that check and has no strict dependency ranking. On four labeled vertices, 8,145 cyclic graphs have only singleton components. Excluding self-edges makes the singleton test agree exactly with positive-path cycle detection in the enumerated domain.

This concerns the package ordering helper. Other graph builders filter self-edges, including `packages/modules/src/PackageDependencies.cj:242` and `packages/modules/src/CjoSignatureMaterializer.cj:459`. Check the no-self-edge precondition at the ordering boundary or reject a singleton with a self-edge.

### F7 · Finishing imported .cjo discovery does not certify acyclicity

The ordering helper keeps edges outside its input group separately at `packages/modules/src/PackageManager.cj:107`. With ordinary, resolved .cjo dependencies A → B → A and A as the seed, `packages/modules/src/ImportResolution.cj:182` marks A and then B loaded. The filter at `packages/modules/src/ImportResolution.cj:108` suppresses the return to A. The worklist drains in order A, B, while a strict rank would require both rank(A) > rank(B) and rank(B) > rank(A). The already-parsed header path also has a success return at `packages/modules/src/ImportResolution.cj:405` when no macro promotion is needed.

This is a gap in using worklist completion as a DAG certificate. The suite does not claim that the complete compiler accepts a cyclic binary input. If a DAG is required, retain the resolved edges and check a strict ranking or SCCs plus explicit self-edge rejection before relying on topological order.

## Proof scope

The runner reads source tables, dispatch lists and layout offsets directly. It checks selected control-flow fragments in order and validates every anchored file digest and declaration line. The remaining semantics are hand-written abstractions. A changed digest requires review of the corresponding proof group. These checks do not prove equivalence of the entire compiler to the models.

| Group | Domain and checked obligations |
|---|---|
| Operators | All 1,444 pairs of 38 binary and assignment operators on valid operands. Equal precedence diagnoses non-associative chains except at the initial sentinel. Exponentiation and coalescing bind right. Type operands and question suffixes have separate syntax and receive table checks. Context barriers and the four combined operators are checked separately. |
| Interpolation | Four literal modes, escape parity, byte coverage and balanced holes through seven abstract scan events. Completed nested strings are opaque. Nested block comments, EOF and closing braces are explicit. Z3 checks arbitrary nonnegative span lengths and a brace-depth induction step. The mode comparison in F1 is separate. |
| Recovery | A finite token stream with stable END, consuming Next and no rewind. The nonnegative rank 2 × remaining tokens + active frames decreases for consumption, descent and return. The stack search explores seven token positions with all three bracket pairs. The proof covers the modeled recovery loops, excluding resource exhaustion and unrelated parser recursion. |
| Spans | Compact 16-bit endpoint coordinates, owner/local IDs, worker fields and binary expression serialization. Shift inversion uses mathematical integers. Synthetic lengths assume nonnegative sizes and no signed overflow. Ordered debug keys do not imply a bijective source map. |
| Expansion | Successful ordinary child calls gate the parent within a fixed tree. The model explores sibling success and failure schedules and 729 simultaneous replacements in two files. Reverse splicing assumes source order agrees with container order and stable ties. No termination claim for macros that generate new macros indefinitely. |
| Libraries | Two package owners, one shared and two private paths, two configuration classes and three stamp values. Changes occur between sessions, with a separate re-record obligation during evaluation. Reset is modeled as sending the stage message. Native lifetime covers two outstanding tasks, successful completion, failed waits and borrowed versus owned runtime shutdown. |
| Pipeline and options | 544 traces over all stage cutoffs, failure sites and lowering modes. At `packages/frontend/src/CompileStages.cj:101` lowering runs CHIR before SAVE_CJO even for the SAVE_CJO cutoff, then advances twice at `packages/frontend/src/CompileStages.cj:103`. The suite also checks cache and stream gates, 6,561 diff-option vectors, 19 tool IDs, static linking, relocation retention and backend eligibility. |
| Modules | Stable candidate lookup, prefetch budget and the queue rank pending entries + unvisited outdegrees. Three-name macro filtering assumes valid unique loaders. Tarjan is compared with independent positive transitive closure on all 65,536 four-vertex directed graphs including loops. Exactly 543 are DAGs. Z3 separately checks the equivalence between acyclicity and a strict rank built by bounded height relaxation. |
