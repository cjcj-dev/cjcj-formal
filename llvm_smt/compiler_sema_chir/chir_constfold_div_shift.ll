; Shift-count guard and MIN / -1 handling that CHIR folding must agree with.
; Anchors: ArenaConstAnalysis.cj FoldInteger, ArithmeticOpImpl.cj EmitShiftCountGuard.
; Pairs named *_neg* are negative controls and must have a counterexample.

; One unsigned compare rejects negative and too-large counts.
define i1 @src(i64 %n) {
  %neg = icmp slt i64 %n, 0
  %big = icmp sge i64 %n, 64
  %trap = or i1 %neg, %big
  ret i1 %trap
}
define i1 @tgt(i64 %n) {
  %trap = icmp uge i64 %n, 64
  ret i1 %trap
}

; Wrapping division by -1 is negation, including Int64.Min / -1 = Int64.Min.
define i64 @src_wrapdiv(i64 %x) {
  %ismin = icmp eq i64 %x, -9223372036854775808
  %safe = select i1 %ismin, i64 0, i64 %x
  %q = sdiv i64 %safe, -1
  %r = select i1 %ismin, i64 -9223372036854775808, i64 %q
  ret i64 %r
}
define i64 @tgt_wrapdiv(i64 %x) {
  %r = sub i64 0, %x
  ret i64 %r
}

; NEGATIVE: a signed compare alone accepts a negative count.
define i1 @src_neg_signed(i64 %n) {
  %trap = icmp uge i64 %n, 64
  ret i1 %trap
}
define i1 @tgt_neg_signed(i64 %n) {
  %trap = icmp sge i64 %n, 64
  ret i1 %trap
}
