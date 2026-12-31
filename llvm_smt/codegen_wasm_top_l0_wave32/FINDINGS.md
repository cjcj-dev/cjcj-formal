# Wave 32: cjcj codegen, wasmemit, lltext and browser

> **pins（v0.0.9）对账说明**：本套件最初基于 v0.0.10 集成树编写，正文的符号数量与源码行号沿用原稿；
> `anchors.json` 与 `run.py` 已逐条重绑到 `pins.json` 的 v0.0.9 源码，以二者为准。`scanRuntimeImportNeeds`、`HomePlan_PlanBlock` 在 v0.0.9 不存在，已移入 `deferred_v0_0_10`，不运行也不计入覆盖率（实际 48 个模型）。`SplitCallGraph_Assign` 在 v0.0.9 没有剩余容量上限，故只证明 slack 界，并给出超出 `CGU_MAX_WEIGHTED_OPS` 的 SAT 见证；`ComputeAdaptiveSplitNumFromStats` 按 v0.0.9 保留 `target > 1` 条件。

Reading the 50 anchored symbols turned up seven source-level defects. `run.py`
reproduces them with ten SAT witnesses (`[FIND]`). Three are in the browser
request parser and can be reached from its exported `compile` function.

The witnesses are about models of the source. No Cangjie code was compiled or
run for this wave, so runtime consequences below are inferred unless a command
is shown.

| ID | Where | Effect | Reachability |
|---|---|---|---|
| F1 | browser request parser | malformed JSON loops forever | exported entry point |
| F2 | browser string parser | wrong text for `\u` escapes | exported entry point |
| F3 | browser boolean parser | any word starting with `t` is true | exported entry point |
| F4 | LLVM text printer | invalid IR for a metadata name starting with a digit | no such name found; callers not fully traced |
| F5 | CPU startup gate | missing or excess CPU requirements | accepted `znver4`; feature list not traced |
| F6 | fresh-allocation check | a zero fill can be dropped at a negative offset | no caller traced |
| F7 | small aggregate copy | `bfloat` fields miss a fast path | missed optimization only |

## F1. Malformed request JSON never finishes parsing

The object loop at `packages/browser/src/BrowserCompiler.cj:770` stops only at
`}` or end of input. On `]`, each step leaves the cursor in place:
`readString` returns early (`packages/browser/src/BrowserCompiler.cj:680`), `eat` does not match, and `skipValue`
breaks on the delimiter. The loops at lines 740, 751, 775, 779 and 812 of the
same file have the same shape.

- Witness F1a: `byte=93` (`]`) in the object loop, for example `{]`.
- Witness F1b: `byte=125` (`}`) in the files loop, for example `{"files":[}`.
- `run.py` also steps a Python port of the cursor. `{]`, `{"files":[}`,
  `{"flags":{]` and `{"x":[}` were all stuck after 1000 loop iterations. A valid
  request finished.

`packages/browser/src/BrowserCompiler.cj:171` calls the parser before any other
request check, so one bad request would hang the calling thread.

**Fix:** report a parse error when an iteration does not move `pos`.

## F2. `\u` escapes can decode to the wrong text

- **Surrogate pairs:** `packages/browser/src/BrowserCompiler.cj:698-718` encodes
  each `\uXXXX` on its own. Witness F2a is `hi=55357, lo=56832`
  (`\uD83D\uDE00`, U+1F600). It becomes two three-byte sequences starting with
  `ED`, which is not valid UTF-8, and is passed to `String.fromUtf8` at line 726.
  I did not check whether that call throws or substitutes.
- **Bad hex digits:** line 705 turns any other byte into 0. Witness F2b is
  `hex_byte=71` (`G`), so `\u00G1` is read as `\u0001`.

Clients that send characters above U+FFFF as raw UTF-8 avoid the first case.

**Fix:** combine valid surrogate pairs, and reject lone surrogates and bad digits.

## F3. Any value starting with `t` enables a flag

`packages/browser/src/BrowserCompiler.cj:730-731` checks only the first byte and
then skips four or five bytes. Witness F3 is `c1=121, c2=112, c3=111`, so
`{"flags":{"jspi":typo}}` enables JSPI. Because the skip is fixed, short words
can also consume the following delimiter.

This helper is outside the 50 anchored symbols. It is called by the anchored
`parseCompileRequest`, and `run.py` pins the line.

**Fix:** compare the complete words `true` and `false`.

## F4. Metadata names starting with a digit print as invalid IR

`packages/lltext/src/Printer.cj:663-686` treats digits as safe in every position.
Witness F4 is `byte=48` (`0`). LLVM requires the first digit to be escaped:

```
$ printf '!0foo = !{!1}\n!1 = !{i32 1}\n' > a.ll && llvm-as-20 a.ll -o /dev/null
llvm-as-20: a.ll:1:3: error: expected '=' here
```

`llvm-as-15` rejects it too, and both accept `!\30foo`. The fixed name I checked,
`pkg_init_func`, does not start with a digit, so this may be latent.

**Fix:** escape a digit when it is the first byte.

## F5. The CPU gate can disagree with the selected target

- **Unlisted CPUs:** `packages/codegen/src/EmitPackageIR.cj:96-106` lists eleven
  x86-64 CPU names. Any other name adds no requirement. `znver4` is accepted at
  `packages/driver/src/TargetCPUs.cj:17` but is not listed, so no gate call is
  emitted at `packages/codegen/src/EmitPackageIR.cj:1385`. In witness F5a,
  `cpu=5` is the model's code for `znver4`. A program built for it may hit an
  illegal instruction on an older CPU instead of failing at the gate.
- **Disabled features:** `packages/codegen/src/EmitPackageIR.cj:111` skips every
  entry that does not start with `+`. Witness F5b is `+avx2,-avx2`
  (`first_enables_avx2=True, last_enables_avx2=False`), which still requires
  AVX2 and could stop a program that does not need it.

I did not check whether option parsing already normalizes the feature list.

**Fix:** derive the bits from LLVM's resolved feature set, applying entries in order.

## F6. A negative 32-bit offset looks like fresh payload

`packages/codegen/src/IRBuilderMemory.cj:496` reads GEP indices with zero
extension, while LLVM sign-extends them. On a 64-bit target, witness F6 is
`i32_index=4294967288`, which is -8. It passes the limit and the header-size
check, although the comment at lines 474-475 says negative offsets are rejected.
The caller at lines 545-548 would then drop a zero fill that targets the header.

An `i64` negative index is rejected correctly. I did not find or rule out a
caller that builds a negative `i32` index.

**Fix:** use the sign-extended value and reject it when negative.

## F7. The scalar kind check names the wrong LLVM kind

`packages/codegen/src/IRBuilderAggregate.cj:208` accepts kind 16. In the LLVM C
API, 16 is `LLVMTokenTypeKind` and `LLVMBFloatTypeKind` is 18. Witness F7 is
`kind=18`: a struct with a `bfloat` field falls back to the general path. The
result is still correct.

**Fix:** use 18, through a named constant.

## Checked and not reported

- **Large `Array(len, repeat:)` lengths:** `packages/wasmemit/src/ChirToWasm.cj:2745`
  narrows the length to 32 bits, but the allocator traps first at
  `packages/wasmemit/src/WasmRuntimeHelpers.cj:343-344`. The suite proves the
  fill count then matches the recorded length.

These differences need a decision about intended behavior before they count as defects:

- `packages/wasmemit/src/ChirToWasm.cj:2442-2450` rejects the CHECKED strategy for invoke.
- Lines 2266-2323 of that file saturate float-to-int casts even when the strategy is WRAPPING.
- Lines 2341-2343 apply no range check when casting `Int64` to `Rune`.

## Scope of the proofs

- Each model covers one decision or arithmetic step of its symbol, not the whole
  function. Several are small Boolean guards, notably `GenerateApply`,
  `GenerateGetElementRef`, `TryEmitStringComparison` and `JspiOwnerThreader.rewrite`.
- `run.py` pins the SHA-256 of all 50 bodies and checks selected source fragments,
  so it fails when the source changes. The link from source to model was made by hand.
- Constant folding, signed division and GEP accumulation use 8-bit operands.
  Cache accounting uses four shards.

## Run

```sh
CJCJ_ROOT=/path/to/cjcj python3 run.py
```

`CJCJ_ROOT` defaults to `../cjcj`. Each solver has a
5000 ms timeout, and `unknown` counts as failure. A pass includes reproducing all
ten witnesses, so fixing a defect requires updating its model.
