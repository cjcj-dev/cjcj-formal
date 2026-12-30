; Alive2 equivalence case: TypeInfo.align widening (zext vs sext)
;
; Source anchors:
;   - cjcj/packages/codegen/src/IRBuilderTypeInfo.cj:GetAlign
;       Loads `ti.align` as `i8` from TypeInfo (offset 36 / alignIndex 7)
;       and widens it to target integer width with `CreateZExt`.
;   - cjcj/tests/calign/calign_layout.cj
;       Exercises `@C[align: 64]` and `@C[align: 128]` structs.
;
; Invariant:
;   Alignment values stored in `uint8_t TypeInfo::align` span [0, 255],
;   including 128 (0x80) for `@C[align: 128]`. Zero-extension preserves
;   the exact unsigned value across all 256 byte values.
;
; Negative control (checked in check_z3_bitvec.py):
;   `sext i8 %ti_align to i64` maps 128 (0x80) -> -128 (0xffffffffffffff80),
;   corrupting generic allocation alignment calculations.

define i64 @src(i8 %ti_align) {
entry:
  %wide32 = zext i8 %ti_align to i32
  %masked = and i32 %wide32, 255
  %res = zext i32 %masked to i64
  ret i64 %res
}

define i64 @tgt(i8 %ti_align) {
entry:
  %res = zext i8 %ti_align to i64
  ret i64 %res
}
