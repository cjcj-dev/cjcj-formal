; GC pointer bitmaps built by CJStructTypeGCInfo.cpp (64-bit targets, PtrSize = 8).
;
;   fillBMInfo      BMStr[BaseOff / PtrSize] = '1' for every reference field
;   insertBitMapU64 fewer than 64 slots: bit I of an i64, bit 63 is the "inline" tag
;   insertBitMapGV  otherwise: body byte I / 8, bit I % 8
; run_llvm_passes_smt.py additionally runs the recursive walk itself over an exhaustive set of types.
;
; *_neg* pairs must have a counterexample.

declare void @llvm.assume(i1)

; Byte offset -> slot index -> byte offset is the identity on aligned offsets ...
define i64 @src(i64 %off) {
  %low = and i64 %off, 7
  %aligned = icmp eq i64 %low, 0                          ; assert(BaseOff % PtrSize == 0)
  call void @llvm.assume(i1 %aligned)
  ret i64 %off
}
define i64 @tgt(i64 %off) {
  %idx = udiv i64 %off, 8
  %r = shl i64 %idx, 3
  ret i64 %r
}

; ... and slot index -> byte offset -> slot index is too, so the map is a bijection.
define i64 @src_index(i32 %idx) {
  %r = zext i32 %idx to i64
  ret i64 %r
}
define i64 @tgt_index(i32 %idx) {
  %i64 = zext i32 %idx to i64
  %off = shl i64 %i64, 3
  %r = udiv i64 %off, 8
  ret i64 %r
}

; A reference that lies inside the object has its bit inside BMStr, whose length is
; (ObjSize + PtrSize - 1) / PtrSize.
define i1 @src_in_bounds(i64 %off, i64 %size) {
  %low = and i64 %off, 7
  %aligned = icmp eq i64 %low, 0
  call void @llvm.assume(i1 %aligned)
  %u32 = icmp ult i64 %size, 4294967296                   ; ObjSize is uint32_t
  call void @llvm.assume(i1 %u32)
  %u32o = icmp ult i64 %off, 4294967296
  call void @llvm.assume(i1 %u32o)
  %end = add i64 %off, 8
  %in = icmp ule i64 %end, %size
  call void @llvm.assume(i1 %in)
  ret i1 true
}
define i1 @tgt_in_bounds(i64 %off, i64 %size) {
  %idx = udiv i64 %off, 8
  %up = add i64 %size, 7
  %len = udiv i64 %up, 8
  %r = icmp ult i64 %idx, %len
  ret i1 %r
}

; insertBitMapU64: the tag does not disturb any of the 63 slot bits.
define i1 @src_inline_bits(i64 %slots, i6 %idx) {
  %ok = icmp ult i6 %idx, 63                              ; BMStr.length() < 64
  call void @llvm.assume(i1 %ok)
  %amt = zext i6 %idx to i64
  %s = lshr i64 %slots, %amt
  %r = trunc i64 %s to i1
  ret i1 %r
}
define i1 @tgt_inline_bits(i64 %slots, i6 %idx) {
  %word = or i64 %slots, -9223372036854775808             ; 1 << 63
  %amt = zext i6 %idx to i64
  %s = lshr i64 %word, %amt
  %r = trunc i64 %s to i1
  ret i1 %r
}

; insertBitMapGV: (I / 8, I % 8) names exactly slot I.
define i32 @src_gv_split(i32 %idx) {
  ret i32 %idx
}
define i32 @tgt_gv_split(i32 %idx) {
  %byte = udiv i32 %idx, 8
  %bit = and i32 %idx, 7
  %hi = shl i32 %byte, 3
  %r = or i32 %hi, %bit
  ret i32 %r
}

; Array elements advance CurSize by the element allocation size. For [n x { i64, ref }] at an aligned
; base, element k sets slot base/8 + 2k + 1.
define i64 @src_array_stride(i32 %base, i32 %k) {
  %low = and i32 %base, 7
  %aligned = icmp eq i32 %low, 0
  call void @llvm.assume(i1 %aligned)
  %b = zext i32 %base to i64
  %bslot = lshr i64 %b, 3
  %k64 = zext i32 %k to i64
  %k2 = shl i64 %k64, 1
  %s = add i64 %bslot, %k2
  %r = add i64 %s, 1
  ret i64 %r
}
define i64 @tgt_array_stride(i32 %base, i32 %k) {
  %b = zext i32 %base to i64
  %k64 = zext i32 %k to i64
  %adv = shl i64 %k64, 4
  %elem = add i64 %b, %adv
  %off = add i64 %elem, 8
  %r = udiv i64 %off, 8
  ret i64 %r
}

; { i32, ref, i8, ref }: references at 8 and 24, padding at 4..7 and 17..23. Bitmap 0b1010.
; For every aligned offset the bit is set exactly when a reference starts there.
define i1 @src_padding(i6 %off) {
  %low = and i6 %off, 7
  %aligned = icmp eq i6 %low, 0
  call void @llvm.assume(i1 %aligned)
  %in = icmp ult i6 %off, 32
  call void @llvm.assume(i1 %in)
  %a = icmp eq i6 %off, 8
  %b = icmp eq i6 %off, 24
  %r = or i1 %a, %b
  ret i1 %r
}
define i1 @tgt_padding(i6 %off) {
  %o = zext i6 %off to i64
  %idx = udiv i64 %o, 8
  %s = lshr i64 -9223372036854775798, %idx                ; 1 << 63 | 0b1010
  %r = trunc i64 %s to i1
  ret i1 %r
}

; [2 x { i64, ref, [2 x { i8, ref }] }]: references at 8 + 16j for j < 6. Bitmap 0xAAA.
define i1 @src_nested(i7 %off) {
  %low = and i7 %off, 7
  %aligned = icmp eq i7 %low, 0
  call void @llvm.assume(i1 %aligned)
  %in = icmp ult i7 %off, 96
  call void @llvm.assume(i1 %in)
  %phase = and i7 %off, 15
  %r = icmp eq i7 %phase, 8
  ret i1 %r
}
define i1 @tgt_nested(i7 %off) {
  %o = zext i7 %off to i64
  %idx = udiv i64 %o, 8
  %s = lshr i64 -9223372036854773078, %idx                ; 1 << 63 | 0xAAA
  %r = trunc i64 %s to i1
  ret i1 %r
}

; NEGATIVE: without the alignment assertion (a packed <{ i8, ref }>) the slot loses the byte offset.
define i64 @src_neg_unaligned(i64 %off) {
  ret i64 %off
}
define i64 @tgt_neg_unaligned(i64 %off) {
  %idx = udiv i64 %off, 8
  %r = shl i64 %idx, 3
  ret i64 %r
}

; NEGATIVE: the inline form with 64 slots (length() <= 64). The tag reads as a reference in slot 63.
define i1 @src_neg_inline_64(i64 %slots, i6 %idx) {
  %amt = zext i6 %idx to i64
  %s = lshr i64 %slots, %amt
  %r = trunc i64 %s to i1
  ret i1 %r
}
define i1 @tgt_neg_inline_64(i64 %slots, i6 %idx) {
  %word = or i64 %slots, -9223372036854775808
  %amt = zext i6 %idx to i64
  %s = lshr i64 %word, %amt
  %r = trunc i64 %s to i1
  ret i1 %r
}

; NEGATIVE: "1 << I" in 32 bits instead of (uint64_t)1 << I.
define i64 @src_neg_shift32(i6 %idx) {
  %amt = zext i6 %idx to i64
  %r = shl i64 1, %amt
  ret i64 %r
}
define i64 @tgt_neg_shift32(i6 %idx) {
  %amt = zext i6 %idx to i32
  %bit = shl i32 1, %amt
  %r = zext i32 %bit to i64
  ret i64 %r
}
