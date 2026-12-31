# Wave 32: chir + sema top-50 L0 symbols

> **pins（v0.0.9）对账说明**：本套件最初基于 v0.0.10 集成树编写，正文的符号数量与源码行号沿用原稿；
> `anchors.json` 与 `run.py` 已逐条重绑到 `pins.json` 的 v0.0.9 源码，以二者为准。

Source: cjcj worktree `wt_010_int_cjcj` (commit in `anchors.json`), read only.
`run.py` proves guard-level properties: each theorem models a named fragment of the
symbol, not the whole function. The fragment must still occur in the symbol's span, or
the run fails. Every mutant is a changed version of that fragment and must be refuted.
Witnesses below are printed by `run.py`. None of the findings was reproduced by running cjcj.

## F1 (medium) Leading-zero register numbers are accepted in asm constraints
- `packages/sema/src/TypeCheckExpr/InlineAsmExpr.cj:50-58`: `ParseSmallNonNegInt` accepts leading zeros.
- `packages/sema/src/TypeCheckExpr/InlineAsmExpr.cj:103` (r8-r15) and `:111` (xmm0-15) use it.
- Witness: `SAT F1: digit0=0, digit1=0, parsed=0`, i.e. `xmm00`. The same holds for `xmm01` and `r08d`.
- Effect: sema accepts a register LLVM does not know. Checked with llc on hand-written IR:
  `could not allocate input reg for constraint '{xmm01}'` and `'{r08d}'`; `xmm1` and `r8d` compile.
- The xmm conflict group is the spelling itself, so by reading, `xmm1` with `xmm01` also passes
  the duplicate check (`:154-163`).

## F2 (medium) Non-ASCII bytes in asm templates are re-encoded
- `packages/sema/src/TypeCheckExpr/InlineAsmExpr.cj:901`: `out.append(Rune(UInt32(ch)))` for each UTF-8 byte.
- Witness: `SAT F2: input_byte=195, output_len=2, output_byte0=195`. Byte C3 becomes C3 83.
- Effect: a template containing `é` (C3 A9), for example in `.ascii`, emits C3 83 C2 A9.
  Module-level asm uses the same function. Bytes below 0x80 are proved unchanged.

## F3 (low) Integer `!` is rejected in asm `const` operands
- `packages/sema/src/TypeCheckExpr/InlineAsmExpr.cj:512-516`: only SUB, ADD and BITNOT are evaluated.
- `packages/parse/src/ParseExpr.cj:346`: unary expressions start only with SUB or NOT.
- `packages/sema/src/TypeCheckUtil.cj:154`: NOT is allowed on integers.
- Witness: `SAT F3: parsed_unary_token=1` (NOT).
- Effect: a constant such as `!1` is reported as not being a compile-time integer constant, and the
  BITNOT case is not reached from that parser path.

## F4 (medium) Layout lower bound assumes 8-byte pointers
- `packages/sema/src/Utils.cj:284` (IntNative/UIntNative) and `:324-327` (pointers) return 8 on every target;
  the limit is at `:10`.
- `packages/codegen/src/ArenaCGTypeLayouts.cj:1150-1153` treats ARM32 and WASM32 separately.
- Witness: `SAT F4: elements=268435456, estimated=2147483648, actual_wasm32=1073741824`.
- Effect: the value is documented as a lower bound but exceeds the real size on 32-bit targets, so a
  VArray of 2^28 native integers counts as over the limit although it needs 1 GiB.

## F5 (medium) CHIR std mangling table lacks `std.interop.arkts`
- `packages/mangle/src/StdPkg.cj:77` maps it to `cs`.
- `packages/chir/src/ArenaAST2CHIR.cj:4252-4322` has no such entry; the other std entries agree.
- Witness: `SAT F5: package="std.interop.arkts", canonical="cs", chir=None`.
- Effect: CHIR falls back to the length-prefixed name (`17std.interop.arkts`) for package init symbols,
  so the two manglers disagree. No link failure was demonstrated.

## F6 (low) `IsFieldOperator` contains `%/` instead of `%=`
- `packages/sema/src/TypeCheckUtil.cj:525`; the token is `%=` at `packages/lex/src/Tokens.cj:388`.
- Witness: `SAT F6: operator=%=`.
- Effect: `%=` is not classified as an operator name. No user-visible failure was demonstrated.
