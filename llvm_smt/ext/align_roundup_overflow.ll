; Size and sret alignment round-up at the 2^64 boundary.
;
; Anchor: cjcj packages/codegen/src/CGUtils.cj, AlignedUpTo
;   ((offset + align - 1) / align) * align, used by ArenaCGTypeLayouts and the C ABI code.
; align = 1 << k for every k in [0, 63].
;
; Pairs named *_neg* are negative controls and must have a counterexample.

declare void @llvm.assume(i1)

; The div/mul form in the source equals the mask form, wrapping included.
define i64 @src(i64 %size, i8 %k) {
  %small = icmp ult i8 %k, 64
  call void @llvm.assume(i1 %small)
  %k64 = zext i8 %k to i64
  %align = shl i64 1, %k64
  %sum = add i64 %size, %align
  %biased = sub i64 %sum, 1
  %units = udiv i64 %biased, %align
  %up = mul i64 %units, %align
  ret i64 %up
}
define i64 @tgt(i64 %size, i8 %k) {
  %k64 = zext i8 %k to i64
  %align = shl i64 1, %k64
  %low = sub i64 %align, 1
  %biased = add i64 %size, %low
  %mask = xor i64 %low, -1
  %up = and i64 %biased, %mask
  ret i64 %up
}

; For size <= 2^64 - align the result is aligned, >= size, and pads by less than align.
define i1 @src_boundary(i64 %size, i8 %k) {
  %small = icmp ult i8 %k, 64
  call void @llvm.assume(i1 %small)
  %k64 = zext i8 %k to i64
  %align = shl i64 1, %k64
  %limit = sub i64 0, %align                     ; 2^64 - align
  %fits = icmp ule i64 %size, %limit
  call void @llvm.assume(i1 %fits)
  ret i1 true
}
define i1 @tgt_boundary(i64 %size, i8 %k) {
  %k64 = zext i8 %k to i64
  %align = shl i64 1, %k64
  %low = sub i64 %align, 1
  %biased = add i64 %size, %low
  %mask = xor i64 %low, -1
  %up = and i64 %biased, %mask
  %ge = icmp uge i64 %up, %size
  %pad = sub i64 %up, %size
  %tight = icmp ult i64 %pad, %align
  %rem = and i64 %up, %low
  %aligned = icmp eq i64 %rem, 0
  %a = and i1 %ge, %tight
  %ok = and i1 %a, %aligned
  ret i1 %ok
}

; NEGATIVE: with no size limit the sum wraps and the "rounded up" size is too small.
define i1 @src_neg(i64 %size, i8 %k) {
  %small = icmp ult i8 %k, 64
  call void @llvm.assume(i1 %small)
  ret i1 true
}
define i1 @tgt_neg(i64 %size, i8 %k) {
  %k64 = zext i8 %k to i64
  %align = shl i64 1, %k64
  %low = sub i64 %align, 1
  %biased = add i64 %size, %low
  %mask = xor i64 %low, -1
  %up = and i64 %biased, %mask
  %ge = icmp uge i64 %up, %size
  ret i1 %ge
}
