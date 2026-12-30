; Stack slot and register encoding of StackMaps.cpp (64-bit targets, SlotSize = 8).
;
;   calculateStackSlots  BaseOffset = max offset, BitIdx = (MaxOffset - Offset) / SlotSize
;   addItemInfo          BaseOffset is written in getMinBytesForInt() bytes, RegBit |= 1u << Loc.Reg
;   setPrologueInfo      callee-save offsets are written as |offset| / SlotSize
; Sign extension is written as (x ^ signbit) - signbit. run_llvm_passes_smt.py additionally runs the
; slot encoder over exhaustive sets of offsets.
;
; *_neg* pairs must have a counterexample. *_neg_find_* pairs compare the required behaviour with
; what HEAD does: their counterexample is a defect in the source, not a broken variant of it.

declare void @llvm.assume(i1)

; (BaseOffset, BitIdx) gives back the signed frame offset.
define i64 @src(i64 %base, i64 %off) {
  %bl = and i64 %base, 7
  %ba = icmp eq i64 %bl, 0
  call void @llvm.assume(i1 %ba)
  %ol = and i64 %off, 7
  %oa = icmp eq i64 %ol, 0
  call void @llvm.assume(i1 %oa)
  %max = icmp sle i64 %off, %base                         ; base is the maximum
  call void @llvm.assume(i1 %max)
  %diff = sub i64 %base, %off
  %frame = icmp ult i64 %diff, 34359738368                ; BitIdx is uint32_t
  call void @llvm.assume(i1 %frame)
  ret i64 %off
}
define i64 @tgt(i64 %base, i64 %off) {
  %diff = sub i64 %base, %off
  %q = udiv i64 %diff, 8
  %bitidx = trunc i64 %q to i32
  %i = zext i32 %bitidx to i64
  %back = shl i64 %i, 3
  %r = sub i64 %base, %back
  ret i64 %r
}

; SlotBit[BitIdx / 64], bit BitIdx % 64 names exactly BitIdx.
define i32 @src_word_split(i32 %bitidx) {
  ret i32 %bitidx
}
define i32 @tgt_word_split(i32 %bitidx) {
  %word = udiv i32 %bitidx, 64
  %bit = and i32 %bitidx, 63
  %hi = shl i32 %word, 6
  %r = or i32 %hi, %bit
  ret i32 %r
}

; BaseOffset survives an n-byte signed field when it is in the n-byte signed range.
define i64 @src_base_1byte(i64 %base) {
  %lo = icmp sge i64 %base, -128
  call void @llvm.assume(i1 %lo)
  %hi = icmp sle i64 %base, 127
  call void @llvm.assume(i1 %hi)
  ret i64 %base
}
define i64 @tgt_base_1byte(i64 %base) {
  %f = trunc i64 %base to i8
  %z = zext i8 %f to i64
  %x = xor i64 %z, 128
  %r = sub i64 %x, 128
  ret i64 %r
}
define i64 @src_base_2byte(i64 %base) {
  %lo = icmp sge i64 %base, -32768
  call void @llvm.assume(i1 %lo)
  %hi = icmp sle i64 %base, 32767
  call void @llvm.assume(i1 %hi)
  ret i64 %base
}
define i64 @tgt_base_2byte(i64 %base) {
  %f = trunc i64 %base to i16
  %z = zext i16 %f to i64
  %x = xor i64 %z, 32768
  %r = sub i64 %x, 32768
  ret i64 %r
}
define i64 @src_base_4byte(i64 %base) {
  %lo = icmp sge i64 %base, -2147483648
  call void @llvm.assume(i1 %lo)
  %hi = icmp sle i64 %base, 2147483647
  call void @llvm.assume(i1 %hi)
  ret i64 %base
}
define i64 @tgt_base_4byte(i64 %base) {
  %f = trunc i64 %base to i32
  %z = zext i32 %f to i64
  %x = xor i64 %z, 2147483648
  %r = sub i64 %x, 2147483648
  ret i64 %r
}

; RegBit: DWARF register q is reported exactly when q is the recorded register (numbers 0..31).
define i1 @src_reg(i5 %reg, i5 %q) {
  %r = icmp eq i5 %reg, %q
  ret i1 %r
}
define i1 @tgt_reg(i5 %reg, i5 %q) {
  %a = zext i5 %reg to i32
  %b = zext i5 %q to i32
  %bits = shl i32 1, %a
  %s = lshr i32 %bits, %b
  %r = trunc i32 %s to i1
  ret i1 %r
}

; Dropping the sign loses nothing when callee-save slots lie below the frame base (assumed here).
define i64 @src_callee_save(i64 %off) {
  %low = and i64 %off, 7
  %aligned = icmp eq i64 %low, 0
  call void @llvm.assume(i1 %aligned)
  %neg = icmp slt i64 %off, 0
  call void @llvm.assume(i1 %neg)
  %int = icmp sgt i64 %off, -2147483648
  call void @llvm.assume(i1 %int)
  ret i64 %off
}
define i64 @tgt_callee_save(i64 %off) {
  %mag = sub i64 0, %off
  %n = udiv i64 %mag, 8
  %back = shl i64 %n, 3
  %r = sub i64 0, %back
  ret i64 %r
}

; NEGATIVE: an unaligned offset, which calculateStackSlots rejects with report_fatal_error.
define i64 @src_neg_misaligned(i64 %base, i64 %off) {
  %max = icmp sle i64 %off, %base
  call void @llvm.assume(i1 %max)
  %diff = sub i64 %base, %off
  %frame = icmp ult i64 %diff, 34359738368
  call void @llvm.assume(i1 %frame)
  ret i64 %off
}
define i64 @tgt_neg_misaligned(i64 %base, i64 %off) {
  %diff = sub i64 %base, %off
  %q = udiv i64 %diff, 8
  %back = shl i64 %q, 3
  %r = sub i64 %base, %back
  ret i64 %r
}

; NEGATIVE: field width chosen from the unsigned magnitude. +200 fits 8 bits but reads back as -56.
define i64 @src_neg_unsigned_width(i64 %base) {
  %fits = icmp ult i64 %base, 256
  call void @llvm.assume(i1 %fits)
  ret i64 %base
}
define i64 @tgt_neg_unsigned_width(i64 %base) {
  %f = trunc i64 %base to i8
  %z = zext i8 %f to i64
  %x = xor i64 %z, 128
  %r = sub i64 %x, 128
  ret i64 %r
}

; NEGATIVE: decoding BaseOffset with zero extension.
define i64 @src_neg_zero_extend(i64 %base) {
  %lo = icmp sge i64 %base, -128
  call void @llvm.assume(i1 %lo)
  %hi = icmp sle i64 %base, 127
  call void @llvm.assume(i1 %hi)
  ret i64 %base
}
define i64 @tgt_neg_zero_extend(i64 %base) {
  %f = trunc i64 %base to i8
  %r = zext i8 %f to i64
  ret i64 %r
}

; NEGATIVE (FIND): parseStatepointOpers parses deopt operands with parseOperand(MOI, CSInfo, false), so
; parseRegOperand / parseImmOperand append them to RefPairs next to the GC base/derived pairs.
; Required: a location is a GC root exactly when it is a GC operand.
define i1 @src_neg_find_deopt_root(i1 %gc_operand, i1 %deopt_operand) {
  %both = and i1 %gc_operand, %deopt_operand
  %one = xor i1 %both, true
  call void @llvm.assume(i1 %one)
  ret i1 %gc_operand
}
define i1 @tgt_neg_find_deopt_root(i1 %gc_operand, i1 %deopt_operand) {
  %r = or i1 %gc_operand, %deopt_operand
  ret i1 %r
}

; NEGATIVE (FIND): parseAllocaOperand walks getAllocatedType() once and never reads getArraySize().
; For "alloca { i64, ref }, i32 n" the references are at 8 + 16k for k < n; HEAD reports only 8.
define i1 @src_neg_find_array_alloca(i16 %off, i16 %n) {
  %some = icmp uge i16 %n, 1
  call void @llvm.assume(i1 %some)
  %few = icmp ule i16 %n, 1024
  call void @llvm.assume(i1 %few)
  %o = zext i16 %off to i32
  %c = zext i16 %n to i32
  %size = shl i32 %c, 4
  %in = icmp ult i32 %o, %size
  %phase = and i32 %o, 15
  %ref = icmp eq i32 %phase, 8
  %r = and i1 %in, %ref
  ret i1 %r
}
define i1 @tgt_neg_find_array_alloca(i16 %off, i16 %n) {
  %r = icmp eq i16 %off, 8
  ret i1 %r
}
