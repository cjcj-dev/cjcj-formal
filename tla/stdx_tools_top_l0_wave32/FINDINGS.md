# Wave 32 verification findings

> **pins（v0.0.9）对账说明**：本套件最初基于 v0.0.10 集成树编写，正文的符号数量与源码行号沿用原稿；
> `anchors.json` 与 `run.py` 已逐条重绑到 `pins.json` 的 v0.0.9 源码，以二者为准。

The suite checks 25 stdx and 25 tools declarations. It proves one local property per declaration and rejects one mutant per property. Four source discrepancies have five separate SAT witnesses. Each witness describes the behavior of the indicated function. No production binaries were executed.

## Source discrepancies

### S14 · An empty authority defeats duplicate detection

At `src/stdx/net/http/stream_server2_0.cj:792` the request builder passes the leading pseudo-headers to this check. Consider the ordered list

```text
[(":method", "GET"), (":scheme", "https"), (":path", "/"),
 (":authority", ""), (":authority", "x")]
```

The local authority starts empty at `src/stdx/net/http/stream_server2_0.cj:818`. The check at `src/stdx/net/http/stream_server2_0.cj:839-845` uses a nonempty value to detect a prior occurrence. After the first assignment it still sees an empty string. The second assignment succeeds and stores `x`. The method, scheme and path satisfy the final checks at `src/stdx/net/http/stream_server2_0.cj:874-891`. The duplicate should trigger the function's own duplicate-field error. Track presence independently of the stored value.

### S22 · A final dot segment survives path normalization

The stated purpose at `src/stdx/net/http/utils.cj:99` includes removing dot segments. With `/a/..`, the first dot is at index 3 and the byte length is 5. The parent check at `src/stdx/net/http/utils.cj:109-117` requires another slash and tests `3 + 2 < 5`. It returns the input unchanged. The equivalent path with a trailing slash, `/a/../`, takes the slow path and yields `/`. The expected normalized path for both is `/`.

The slow path also copies an unterminated tail verbatim at `src/stdx/net/http/utils.cj:142-145`. Treat end of input as a segment boundary in both paths. The differing strings matter for route keys at `src/stdx/net/http/http_distributor.cj:30` and `src/stdx/net/http/http_distributor.cj:42`.

### T17 · Array recursion drops an owner's generic scope

Consider a fresh HLE scan of this TypeScript declaration with no cached entry and no global type named `T`.

```ts
interface Box<T> {
    rows: { value: T, label: string }[]
}
```

The property scan passes the owner's parameter set at `packages/hle/src/tool/global_config.cj:206-214`. The array arm at `packages/hle/src/tool/global_config.cj:349-355` calls the scanner on the element without forwarding that set. The default in `packages/hle/src/tool/global_config.cj:338` is empty. The membership test at `packages/hle/src/tool/global_config.cj:405-409` therefore misses `T`, even though the property retains its type reference.

The generated object and reference at `packages/hle/src/tool/global_config.cj:426-438` have zero parameters where one is needed. The same literal directly on the owner captures `T`. Forward the owner's generic parameters when descending into the array element. The witness concerns the scanner's output before any downstream code generation.

### T24 · The TOML lexer accepts two misspelled float tokens

Use `x = ian` or `x = nnf`. At `packages/cjpm/src/toml/lex_state.cj:395-400`, either initial rune admits either suffix. On `ian`, the failed test for `n` backs up one rune and the `an` test succeeds. On `nnf`, the `nf` test succeeds immediately. Both emit `ITEMTYPE.FLOAT`. The backup behavior is at `packages/cjpm/src/toml/lexer.cj:157-163`.

The corresponding signed-number branch at `packages/cjpm/src/toml/lex_state.cj:747-761` pairs `i` with `nf` and `n` with `an`. Use those same pairings here. The witnesses establish token misclassification only. The parser separately calls `Float64.parse` at `packages/cjpm/src/toml/parser.cj:330-336`.

## Selection and replay

The cached coverage summary predates Wave 31. I rescored its declaration inventory in memory with the coverage engine, current formal manifests and `verification_evidence.json`. Rendering that result reproduced `engines/symbol_coverage_engine/SYMBOL_COVERAGE_REPORT.md` byte for byte. The report digest is in `anchors.json`. Ranks 1–25 in each L0 table cover 556 stdx and 618 tools decision points. Ties follow report order. No selected declaration resolved to an existing manifest entry in the integration worktrees.

The integration roots supply all implementation text. Five declaration starts moved between the report and these roots.

| Model | Declaration | Report line | Integration line |
|---|---|---:|---:|
| S02 | tryParseJsonIntFast, ordinary parser | 487 | 492 |
| S06 | CHIRSerializerImpl.convertToMemoryData | 1486 | 1483 |
| S22 | canonicalPath | 94 | 100 |
| T13 | parseFile | 421 | 442 |
| T17 | GlobalConfig.scanTypeForAnonymousInterface | 382 | 338 |

The separate `exclave` parser overload already has Wave 31 coverage. Each manifest entry records the qualified name, signature, rank, both locations and a digest of the integration declaration from `line` through `end`, inclusive, with LF separators and no trailing LF. The operator selector for S13 is `operator func ==`. The two tools entry points are distinguished by file.

Run with Python 3 and the `z3-solver` package.

```sh
python3 tla/stdx_tools_top_l0_wave32/run.py
```

`STDX_ROOT` and `TOOLS_ROOT` override the default read-only integration roots. The runner checks source digests, requires a satisfiable domain, proves the negated postcondition UNSAT and requires a SAT counterexample for the same postcondition on the mutant. Each solver has a 5,000 ms timeout. Source drift, a surviving mutant, an unexpected result including unknown, or a missing finding witness fails the run. The five finding queries are separate from the 50 mutants.

## Proof scope

The models combine extracted case tables with hand-translated control flow. They use mathematical integers with explicit bounds where needed, symbolic branch predicates for helper results, and finite input shapes where indicated. Digests detect changes to the modeled declarations. They do not prove that each hand translation matches every behavior of the compiler or its dependencies. Decision counts measure selection priority only.

| Rank | stdx property | tools property |
|---:|---|---|
| 1 | Value-pass membership and 1-based wire indexing | Four parsed octets versus packed address intervals |
| 2 | Final decimal digit at signed Int64 bounds | Saturating inclusive ELF end and prefix maximum |
| 3 | Buffer suffix copy and left padding geometry | Three-member union after removing null and undefined |
| 4 | Binary token to operator mapping | Primary target among three sorted, counted targets |
| 5 | Indexed operand accesses for valid expression arities | Wasm async, world, WIT and PGO option compatibility |
| 6 | Four paired table counts, offset holes and zero value kinds | Six sequence fields and empty fallback lengths |
| 7 | Operator span from symbolic token sizes | Minimal output width for four decimal digits |
| 8 | First eligible sibling among two candidates | Store tracking under environment and binding filters |
| 9 | One case-binding candidate through commit or abort | Two single-edge sequences and inversion report order |
| 10 | Zero ID, type cache hit or wire lookup | Wasm PGO option removal and token consumption |
| 11 | Formatted write cursor on error, truncation or success | TOML item display classes including shared labels |
| 12 | Basic type constructor selection with modal forwarding | First failure of three C binding futures |
| 13 | Tar tag and unknown payload equality | ArkTS suffix validation and JSON availability |
| 14 | Final mandatory fields after individual field checks | LSP error, help, version and SDK start precedence |
| 15 | Arbitrary child guide mark and head bit | Direct log reference under active and position guards |
| 16 | Builtin kind membership | Assignment emission on direct and desugared calls |
| 17 | Hop budget through two queued segments | Fresh anonymous literal with two direct type references |
| 18 | Tar display label and unknown byte identity | One assignment's effect on log purification |
| 19 | Known tar flag inverse and unknown byte preservation | Restricted syntax labels and unknown fallback |
| 20 | One optional certificate field's tag order and version gates | Constructor and deserialize assignment warning interaction |
| 21 | Two parsed multipart parameters and duplicate rejection | Cached, recursive and local function effect summaries |
| 22 | Slash-terminated dot segments after a canonical prefix | One escaped ASCII rune inside double quotes |
| 23 | Atomic type to token mapping | Report argument count and default path selection |
| 24 | Atomic token to type mapping | Exact three-letter float token language at end of input |
| 25 | Byte provenance through IPv6 ellipsis expansion | Long option resolution, arity and consumption |
