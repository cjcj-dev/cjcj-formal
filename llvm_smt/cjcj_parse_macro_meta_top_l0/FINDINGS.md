# Wave 31 · cjcj parser, macro, module and AST verification

The suite checks 35 properties and rejects 35 implementation mutants. **Five independent defect witnesses** also reproduce against the prebuilt compiler libraries in the pinned worktree. The probe below exercises parser and AST APIs directly. It does not compile a user program through all compiler phases.

## Reproduced defects

### 1. A macro call at the base of an optional access escapes collection

Compare these two inputs.

```cj
func f() { let y = @M()?.x }
func f() { let y = (@M())?.x }
```

Both parse with zero errors. The walker visits a macro expression in each tree. The collection pass records **zero calls for the first and one for the second**. This happens before macro lookup, so the test needs no definition of M.

- `packages/parse/src/ParseExpr.cj:567-574` places the first call in `OptionalExpr.baseExpr`. The walker visits that child at `packages/ast/src/Walker.cj:1358-1362`.
- `packages/macro/src/MacroExpansion.cj:42-49` collects calls through their parents. `packages/macro/src/MacroUpdateInfo.cj:283-375` registers the parenthesized operand at lines 302–303 but lacks a corresponding optional-base arm.
- The replacement path already handles this field at `packages/macro/src/MacroUpdateInfo.cj:174-178`. Rank 4 compares the writable fields with the collector registrations. Field 14 is missing and the control field 10 is present.

Register the optional base with `updateExprField`. The same comparison shows no direct registrations for fields 15 and 35. Their reachability on valid inputs was not established here.

### 2. A parameter macro loses the third same-line parameter

Set the parent of a `MacroExpandParam` invocation to a `FuncParamList` and call the scope overload of `ParseNodes` with `a: Int64, b: Int64, c: Int64`. The result contains **a and b, with one diagnostic**. Three ordinary comma-separated parameters should survive.

At `packages/parse/src/ParseMacro.cj:599-621`, parameter lists begin with comma mode off. Before b, line 615 consumes the comma and enables comma mode. Before c, line 610 consumes its comma, then line 615 tries to consume another one and clears comma mode. With no newline or semicolon, lines 619–621 diagnose and break. `Skip` consumes on success at `packages/parse/src/Parser.cj:307-313`. The parameter parser only records the comma position at `packages/parse/src/ParseDecl.cj:1909-1911`.

Rank 31 replays the three transitions. Consume the separator once per iteration and keep the result for the subsequent boundary check.

### 3. An expression clone retains the semicolon flag but loses its position

Parse `1;` at position (1, 1, 1), set the literal's type to Int64 and call `ASTCloner.Clone`. The input has `hasSemi=true` at column 2. The clone has **hasSemi=true with a zero position**.

`packages/parse/src/ParseExpr.cj:176-178` writes the pair. `packages/ast/src/Clone.cj:223-229` takes the specialized expression path, which constructs a new literal at line 1322 and copies only the flag at line 1636. The position defaults to invalid at `packages/ast/src/ExprNodes.cj:89`. The generic copy at `packages/ast/src/Clone.cj:1776` does copy the position, but this path returns before reaching it. The consistency check at `packages/parse/src/ASTChecker.cj:257-262` requires a position if the flag is set.

Copy the position next to the flag in `CloneExpr`. Rank 8 models the fresh literal and default visitor.

### 4. A function's source span excludes its leading annotation

```cj
@Deprecated
func f() {}
```

The parser reports zero errors. The declaration retains the annotation on **line 1 but begins on line 2**. This contradicts the attempted begin-position adjustment at `packages/parse/src/ParseDecl.cj:421` and the earlier-position rule at `packages/parse/src/ParserUtils.cj:970-972`.

`ParseFuncDecl` starts at the keyword at `packages/parse/src/ParseDecl.cj:639-640` and copies annotations at lines 708–711. Line 394 clears the input list before line 421 passes it to the helper, which requires a nonempty list at lines 3339–3343. Rank 6 models the case without modifiers or a mode suffix. Compare the earliest retained annotation with the current begin position before clearing the input.

### 5. The dedicated macro parameter printer is unreachable

Set the invocation full name on a new `MacroExpandParam` to M and call `PrintNode`. Output begins with **FuncParam** and omits the macro invocation. The dedicated printer at `packages/ast/src/PrintNode.cj:596-600` would label it `MacroExpandParam: M` and print the invocation.

`packages/ast/src/MacroNodes.cj:97-103` declares the subtype. The successful base-class cast returns at `packages/ast/src/PrintNode.cj:36`, before the subtype test on line 37. Rank 2 reconstructs the cast order. Test the subtype first.

## Scope and replay

Run `python3 /tmp/wave31_formal/cjcj_parse_macro_meta_top_l0/run.py` with Python 3 and z3-solver. The executable reads the manifest alongside itself and compiler files only from `/root/cj_build/wt_010_cjcj`. It checks source digests and declaration locations before replay.

The compiler-wide top 50 in `cjcj-formal/engines/symbol_coverage_engine/SYMBOL_COVERAGE_REPORT.md` contains only ten entries from these packages. The matching `/root/cj_build/.tmp_work/coverage_summary.json` reports 25,054 cjcj symbols, 21,950 at L0. Filtering that inventory to L0 in the four packages and sorting by descending decision count, then path, line, column and qualified name, yields 15 AST, 9 modules, 8 parse and 3 macro declarations in 25 files. Rank 35 has 29 decisions. Rank 36 has 28. The selected symbols contain 1,621 decision points, a ranking measure only.

Each model requires a satisfiable domain, an UNSAT negated property and a SAT violation under a named mutation with the same domain and postcondition. Any mismatch or unknown result fails replay. Each solver gets 5,000 ms. The five SAT findings are separate checks of observed defects, excluded from the mutant count.

| Ranks | Scope of the proofs |
|---|---|
| 1–4, 11, 14–15, 17–18, 22 | Extracted dispatch, names, indices and replacement slots. Printer proof covers ordinary variable and parameter types. The macro comparison checks the 32 registered fields and the replacement fallback. |
| 5, 7–8, 12, 21, 28–29 | Paired-cast field projections for MemberAccess, ImportSpec, OptionType, ResumeExpr, TypePattern and IfExpr, plus fresh expression map links. Clone helpers are uninterpreted functions. The field helpers are checked locally without assuming public entry-point reachability. |
| 9–10, 13, 32 | Sparse write guards, extra call-child stop propagation, lexer-accepted suffix widths after conversion, and one tokenizer step with a bounded identifier run. |
| 6, 24, 27, 30–31, 35 | Mode diagnostics, ordinary bodyless members, active JS placement, expression context, non-parameter separators and the rest-parameter diagnostic fold. |
| 16, 20 | Extracted short-circuit verifier chains against independent field layouts. Primitive check results are symbolic. The proof covers composition and prerequisite ordering. |
| 19, 23, 25–26, 33–34 | Alias insertion, jump links, import failure accumulation on normal returns, ArkTS option markers, writer-shaped try vectors and variable mode inheritance after successful type loading. |

The transition models abstract subcalls and use mathematical integers for counts and positions. They establish the listed properties only. Source hashes guard against replaying a model on changed code. The probes below give separate execution evidence for the five findings.

## Optional compiled reproduction

Save the first block as `probe.cj` in a temporary directory outside any repository. Run the Bash block there. These are the probe and build commands used on this host. They use the worktree's existing release libraries and object files. The SMT runner has no SDK dependency.

```cj
import cjcj::macro_pkg.{MacroCollector, UpdateMacroInfo}
import cjcj::ast.*
import cjcj::basic.{Position, SourceManager, DiagnosticEngine}
import cjcj::parse.{Parser, ScopeKind as PS}
main() {
    let m = MacroExpandParam()
    m.invocation.macroCallDiagInfo.fullName = "M"
    println(PrintNode(m))
    let x = Parser("1;", DiagnosticEngine(), SourceManager(), pos: Position(1, 1, 1)).ParseExpr()
    x.SetTy(PrimitiveTy(TypeKind.TYPE_INT64))
    println("original semi=${x.hasSemi} col=${x.semiPos.column}")
    let y = (ASTCloner.Clone(x) as Expr).getOrThrow()
    println("clone semi=${y.hasSemi} zero=${y.semiPos.IsZero()}")
    m.invocation.parent = Some(FuncParamList())
    let p = Parser("a: Int64, b: Int64, c: Int64", DiagnosticEngine(), SourceManager())
    let v = p.EnableCustomAnno().ParseNodes(PS.TOPLEVEL, m)
    println("params=${v.size}")
    println("errors=${p.GetDiagnosticEngine().GetErrorCount()}")
    for (node in v) { println((node as FuncParam).getOrThrow().identifier.Val()) }
    let parser = Parser("@Deprecated\nfunc f() {}", DiagnosticEngine(), SourceManager())
    let d = parser.ParseTopLevel().decls[0]
    println("begin=${d.begin.line} anno=${d.annotations[0].begin.line}")
    println("errors=${parser.GetDiagnosticEngine().GetErrorCount()}")
    for (code in ["func f() { let y = @M()?.x }", "func f() { let y = (@M())?.x }"]) {
        let reader = Parser(code, DiagnosticEngine(), SourceManager())
        let tree = reader.ParseTopLevel()
        let collector = MacroCollector()
        println("${code} errors=${reader.GetDiagnosticEngine().GetErrorCount()}")
        Walker(tree, visitPre: { node: Node =>
            println(ASTKindName(node.astKind))
            UpdateMacroInfo(node, collector)
            return if (node.IsMacroCallNode()) { VisitAction.SKIP_CHILDREN } else { VisitAction.WALK_CHILDREN }
        }).Walk()
        println("collected=${collector.macCalls.size}")
    }
}
```

```bash
set -eu
export CANGJIE_HOME=/root/verify_each_work/sdk
export LD_LIBRARY_PATH=$CANGJIE_HOME/runtime/lib/linux_x86_64_cjnative:$CANGJIE_HOME/tools/lib:$CANGJIE_HOME/lib/linux_x86_64_cjnative
export TMPDIR=$PWD
rel=/root/cj_build/wt_010_cjcj/target/release
args=()
for pkg in macro_pkg modules mangle conditional_compilation parse ast lex option basic utils flatbuffers; do
  args+=(--import-path "$rel/$pkg@cjcj" -L "$rel/$pkg@cjcj" -l"$pkg@cjcj")
done
"$CANGJIE_HOME/bin/cjc" --version
"$CANGJIE_HOME/bin/cjc" probe.cj "${args[@]}" --link-option "$rel/../../runtime_shim/cjc_runtime_config.o" -L "$rel/../../runtime_shim" -lcjselfhost_support -o probe
./probe
```
