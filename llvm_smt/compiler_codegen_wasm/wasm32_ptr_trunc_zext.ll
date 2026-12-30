; Anchor: packages/wasmemit/src/ChirToWasm.cj (0xAD i64.extend_i32_u, 0xA7 i32.wrap_i64)
; A wasm32 address widened to i64 with zext and narrowed again is unchanged.
define i32 @src(i32 %addr) {
entry:
  %wide = zext i32 %addr to i64
  %narrow = trunc i64 %wide to i32
  ret i32 %narrow
}

define i32 @tgt(i32 %addr) {
entry:
  ret i32 %addr
}
