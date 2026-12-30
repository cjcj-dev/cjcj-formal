; RawArray / VArray index check: one unsigned compare replaces two signed ones.
;
; Anchor: cjcj packages/codegen/src/IRBuilderArray.cj, EmitIndexCheck
;   nonnegative length: throw = icmp uge idx, len
;   otherwise:          throw = (icmp slt idx, 0) | (icmp sge idx, len)
; RawArray lengths carry !range [0, Int64.Max]; VArray lengths are constants <= Int64.Max.
;
; Pairs named *_neg* are negative controls and must have a counterexample.

declare void @llvm.assume(i1)

; For len >= 0 the two throw conditions agree on every index.
define i1 @src(i64 %idx, i64 %len) {
  %nonneg = icmp sge i64 %len, 0
  call void @llvm.assume(i1 %nonneg)
  %negative = icmp slt i64 %idx, 0
  %past = icmp sge i64 %idx, %len
  %throw = or i1 %negative, %past
  ret i1 %throw
}
define i1 @tgt(i64 %idx, i64 %len) {
  %throw = icmp uge i64 %idx, %len
  ret i1 %throw
}

; An index that passes the check is in [0, len).
define i1 @src_inbounds(i64 %idx, i64 %len) {
  %nonneg = icmp sge i64 %len, 0
  call void @llvm.assume(i1 %nonneg)
  %ok = icmp ult i64 %idx, %len
  call void @llvm.assume(i1 %ok)
  ret i1 true
}
define i1 @tgt_inbounds(i64 %idx, i64 %len) {
  %lo = icmp sge i64 %idx, 0
  %hi = icmp slt i64 %idx, %len
  %in = and i1 %lo, %hi
  ret i1 %in
}

; NEGATIVE: signed compare alone accepts a negative index.
define i1 @src_neg(i64 %idx, i64 %len) {
  %nonneg = icmp sge i64 %len, 0
  call void @llvm.assume(i1 %nonneg)
  %ok = icmp ult i64 %idx, %len
  ret i1 %ok
}
define i1 @tgt_neg(i64 %idx, i64 %len) {
  %ok = icmp slt i64 %idx, %len
  ret i1 %ok
}

; NEGATIVE: without len >= 0 the unsigned form is wrong, so EmitIndexCheck needs both branches.
define i1 @src_neg_unproven_len(i64 %idx, i64 %len) {
  %negative = icmp slt i64 %idx, 0
  %past = icmp sge i64 %idx, %len
  %throw = or i1 %negative, %past
  ret i1 %throw
}
define i1 @tgt_neg_unproven_len(i64 %idx, i64 %len) {
  %throw = icmp uge i64 %idx, %len
  ret i1 %throw
}
