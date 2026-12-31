# Wave 32: 50 highest-decision-point L0 stdlib symbols

> **pins（v0.0.9）对账说明**：本套件最初基于 v0.0.10 集成树编写，正文的符号数量与源码行号沿用原稿；
> `anchors.json` 与 `run.py` 已逐条重绑到 `pins.json` 的 v0.0.9 源码，以二者为准。`generic_prefix` 在 v0.0.9 没有 `->` 跳过逻辑，定理限定于非箭头输入，箭头误判作为 SAT 见证列出。

`run.py` checks 50 theorems (UNSAT), 50 mutants (SAT) and 5 defect witnesses (SAT) against
`cangjie-runtime` commit `9e9504b2e33f`. Two of the witnesses are user-visible defects, both in
`String.toTokens`. The other three are wrong code that no in-tree caller turns into a visible failure.

Paths below are relative to `stdlib/libs/std/`.

## User-visible defects

Both were reproduced with the 2026-12-06 nightly SDK. That is a prebuilt SDK, not a build of the commit above.

### 1. A non-ASCII multiline literal keeps part of its closing delimiter

`ast/totokens.cj:175`, in `String.toTokens` (rank 50)

`charArray` holds runes, but the slice ends at `this.size - 3`, which counts bytes. Each extra UTF-8 byte
moves the end one rune to the right, into the closing `"""`.

- Z3 witness: `raw=False payload_runes=1 payload_bytes=2`. The slice ends inside the array but past the payload.
- Input `"""\né"""` gives the token value `é"`. The expected value is `é`.
- With more than 3 extra bytes the slice goes past the array, as in defect 2.

Fix: use `charArray.size - 3`.

### 2. A non-ASCII raw literal throws

`ast/totokens.cj:199`, in `String.toTokens` (rank 50)

This is the same mistake, in `charArray[fixlen..(this.size - fixlen)]`.

- Z3 witness: `raw=True delimiter=2 payload_runes=1 payload_bytes=4`. The slice end is 6 and the array size is 5.
- Input `#"😀"#` throws `IndexOutOfBoundsException: range is '[2, 6)', but array size is '5'`.
- With fewer extra bytes, the value keeps part of the closing delimiter instead.

Fix: use `charArray.size - fixlen`.

## Latent defects

### 3. The scalar search skips two bytes for needles longer than 16

`core/native/string_SIMD.c:273` and `:277`, with `MemCmpN` at `:125`. Reached from `FastStrstr` (rank 19).

The scalar `StrStrN` passes `sl - 2` to its comparison callback. `MemCmpN` subtracts 2 again, so the bytes at
`sl-3` and `sl-2` are never compared. The SIMD versions pass `sl`.

- Z3 witness: `sl=17 mismatch_index=14`.
- Compiling the scalar branch natively and searching `aaaaaaaaaaaaaaXaa` for 17 `a`s returned 0, a false match.
  The AVX2 branch returned -1.
- Not reached today. The scalar branch is built for Arm32 and for wasm without SIMD.
  `CJ_CORE_CanUseSIMD` returns 0 there, so `core/native/string.c` uses Rabin-Karp instead.
  The wasm build also always passes `-msimd128` (`core/native/CMakeLists.txt:21`).

Fix: pass `sl` at line 277.

### 4. A one-byte search stops at NUL

`core/native/string_SIMD.c:297`, in `FastStrstr` (rank 19)

The one-byte case uses `strchr`, which stops at a NUL byte. It can also read past `ol` when the buffer has no NUL.

- Z3 witness: bytes `120, 0, 98`. The bounded search finds index 2, and `strchr` finds nothing.
- Searching `x\0b` for `b` natively returned -1.
- Not reached today. The callers in `core/native/string.c` handle one-byte needles before calling `FastStrstr`.

Fix: use `memchr(org, sub[0], ol)`.

### 5. `parseGeneric` inserts `std.core.` after a nested generic

`reflect/type_info_cjnative.cj:408`, in `TypeInfo.parseGeneric` (rank 39)

When `,` follows `>`, the segment before the comma is empty. The `>` arm checks for this case and the `,` arm does not.
From the source, `demo.Pair<demo.Box<Int64>,Int64>` becomes `demo.Pair<demo.Box<Int64>std.core.,Int64>`.

- Z3 witness: `kind=2 (',') dots=0 lastParseIdx=25 idx=25`.
- No failure was seen. On the nightly SDK, `TypeInfo.get` finds this type, and also accepts the malformed string.
  The reason it is tolerated was not traced.

Fix: skip the prefix when `lastParseIdx == idx`.

## Cosmetic

`unittest/measurements.cj:444` says "fronted phase". It should say "frontend phase". Z3 does not check this.

## What the proofs cover

- Each theorem covers one decision, step or table of its symbol, not the whole function. Loops are modelled as a single
  step, and helper results are assumptions. `model` in `anchors.json` names the part covered.
- Ranks 14, 24, 29, 30 and 43-47 read their tables from the source. The other models were written by hand from it.
- `anchors.json` pins every file by SHA-256. If one changes, `run.py` stops and the models need another review.
- The theorem for rank 39 assumes a nonempty segment. Defect 5 is the case outside that assumption.
- Rank 50 proves the size of the slice error, not that the slice is correct.
- Rank 29 uses option numbers confirmed against the wasm32-wasip2 sysroot headers, where `SOL_SOCKET` is `0x7fffffff`.

## Run

    STDLIB_ROOT=/path/to/cangjie-runtime python3 run.py

The default root is `../cangjie-runtime`. Each solver call has a 5000 ms limit. Exit status is 0 only if all
50 ranks pass.
