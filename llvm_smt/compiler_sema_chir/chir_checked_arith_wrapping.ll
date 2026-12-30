; Overflow predicates of OverflowChecker against the LLVM overflow intrinsics.
; Anchors: OverflowChecking.cj IsSignedAddOverflow, IsSignedSubOverflow.
; Pairs named *_neg* are negative controls and must have a counterexample.

declare { i64, i1 } @llvm.sadd.with.overflow.i64(i64, i64)
declare { i64, i1 } @llvm.ssub.with.overflow.i64(i64, i64)

define i1 @src(i64 %x, i64 %y) {
  %p = call { i64, i1 } @llvm.sadd.with.overflow.i64(i64 %x, i64 %y)
  %o = extractvalue { i64, i1 } %p, 1
  ret i1 %o
}
define i1 @tgt(i64 %x, i64 %y) {
  %ypos = icmp sgt i64 %y, 0
  %yneg = icmp slt i64 %y, 0
  %maxy = sub i64 9223372036854775807, %y
  %miny = sub i64 -9223372036854775808, %y
  %hi = icmp sgt i64 %x, %maxy
  %lo = icmp slt i64 %x, %miny
  %a = and i1 %ypos, %hi
  %b = and i1 %yneg, %lo
  %o = or i1 %a, %b
  ret i1 %o
}

define i1 @src_sub(i64 %x, i64 %y) {
  %p = call { i64, i1 } @llvm.ssub.with.overflow.i64(i64 %x, i64 %y)
  %o = extractvalue { i64, i1 } %p, 1
  ret i1 %o
}
define i1 @tgt_sub(i64 %x, i64 %y) {
  %ypos = icmp sgt i64 %y, 0
  %yneg = icmp slt i64 %y, 0
  %maxy = add i64 9223372036854775807, %y
  %miny = add i64 -9223372036854775808, %y
  %hi = icmp sgt i64 %x, %maxy
  %lo = icmp slt i64 %x, %miny
  %a = and i1 %yneg, %hi
  %b = and i1 %ypos, %lo
  %o = or i1 %a, %b
  ret i1 %o
}

; NEGATIVE: a throwing add is not a plain wrapping add marked nsw.
define i64 @src_neg_nsw(i64 %x, i64 %y) {
  %r = add i64 %x, %y
  ret i64 %r
}
define i64 @tgt_neg_nsw(i64 %x, i64 %y) {
  %r = add nsw i64 %x, %y
  ret i64 %r
}
