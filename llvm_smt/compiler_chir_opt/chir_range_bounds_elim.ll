; Bounds and overflow checks that CHIR range analysis removes.
; Anchors: ArenaRangeAnalysis.cj IndexTarget, ArenaRangePropagation.cj ProvesNoOverflow.
; Pairs named *_neg* are negative controls and must have a counterexample.
; An i1 result is true when the check fails; -1 stands for a taken trap.

; index = x & 7 is in [0, 7], so a check against length 8 never fails.
define i1 @src(i8 %x) {
  %i = and i8 %x, 7
  %neg = icmp slt i8 %i, 0
  %big = icmp sge i8 %i, 8
  %trap = or i1 %neg, %big
  ret i1 %trap
}
define i1 @tgt(i8 %x) {
  ret i1 false
}

; The range is above the length, so the check always fails.
define i1 @src_always(i8 %x) {
  %low = and i8 %x, 7
  %i = or i8 %low, 8
  %trap = icmp uge i8 %i, 8
  ret i1 %trap
}
define i1 @tgt_always(i8 %x) {
  ret i1 true
}

; Both operands are in [0, 63], so the throwing add cannot overflow and may carry nsw.
define i8 @src_add(i8 %x, i8 %y) {
  %a = and i8 %x, 63
  %b = and i8 %y, 63
  %s = add i8 %a, %b
  %da = xor i8 %a, %s
  %db = xor i8 %b, %s
  %d = and i8 %da, %db
  %ov = icmp slt i8 %d, 0
  %r = select i1 %ov, i8 -1, i8 %s
  ret i8 %r
}
define i8 @tgt_add(i8 %x, i8 %y) {
  %a = and i8 %x, 63
  %b = and i8 %y, 63
  %s = add nsw i8 %a, %b
  ret i8 %s
}

; NEGATIVE: an upper bound alone does not rule out a negative index.
define i1 @src_neg_sign(i8 %x) {
  %neg = icmp slt i8 %x, 0
  ret i1 %neg
}
define i1 @tgt_neg_sign(i8 %x) {
  ret i1 false
}

; NEGATIVE: [0, 127] + [0, 127] does overflow.
define i8 @src_neg_add(i8 %x, i8 %y) {
  %a = and i8 %x, 127
  %b = and i8 %y, 127
  %s = add i8 %a, %b
  %ov = icmp slt i8 %s, 0
  %r = select i1 %ov, i8 -1, i8 %s
  ret i8 %r
}
define i8 @tgt_neg_add(i8 %x, i8 %y) {
  %a = and i8 %x, 127
  %b = and i8 %y, 127
  %s = add nsw i8 %a, %b
  ret i8 %s
}
