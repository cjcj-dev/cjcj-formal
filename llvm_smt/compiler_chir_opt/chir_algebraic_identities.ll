; Integer identities that follow from single-value and full ranges in CHIR.
; Anchors: ArenaRangeAnalysis.cj Evaluate, ProductBounds and CompareBounds.
; Pairs named *_neg* are negative controls and must have a counterexample.

; The product range of any x with [0, 0] is [0, 0].
define i8 @src(i8 %x) {
  %r = mul i8 %x, 0
  ret i8 %r
}
define i8 @tgt(i8 %x) {
  ret i8 0
}

; x mod 1 is 0 for signed operands, including the minimum.
define i8 @src_srem1(i8 %x) {
  %r = srem i8 %x, 1
  ret i8 %r
}
define i8 @tgt_srem1(i8 %x) {
  ret i8 0
}

; An integer always equals itself.
define i1 @src_eq(i8 %x) {
  %r = icmp eq i8 %x, %x
  ret i1 %r
}
define i1 @tgt_eq(i8 %x) {
  ret i1 true
}

; An integer is never below itself.
define i1 @src_lt(i8 %x) {
  %r = icmp slt i8 %x, %x
  ret i1 %r
}
define i1 @tgt_lt(i8 %x) {
  ret i1 false
}

; Bitwise not reverses the range: [0, 15] becomes [-16, -1].
define i1 @src_not(i8 %x) {
  %a = and i8 %x, 15
  %n = xor i8 %a, -1
  %low = icmp sge i8 %n, -16
  %high = icmp sle i8 %n, -1
  %r = and i1 %low, %high
  ret i1 %r
}
define i1 @tgt_not(i8 %x) {
  ret i1 true
}

; NEGATIVE: wrapping x + 1 is not always above x.
define i1 @src_neg_wrap(i8 %x) {
  %y = add i8 %x, 1
  %r = icmp sgt i8 %y, %x
  ret i1 %r
}
define i1 @tgt_neg_wrap(i8 %x) {
  ret i1 true
}

; NEGATIVE: signed and unsigned order differ when the sign bit is set.
define i1 @src_neg_order(i8 %x) {
  %r = icmp slt i8 %x, 0
  ret i1 %r
}
define i1 @tgt_neg_order(i8 %x) {
  %r = icmp ult i8 %x, 0
  ret i1 %r
}
