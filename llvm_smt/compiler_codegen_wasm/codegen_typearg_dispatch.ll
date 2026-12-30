; Anchor: packages/codegen/src/IRBuilderTypeInfo.cj:GetRuntimeFuncTypeArgIndex
; CHIR stores [params..., ret]; the runtime stores [ret, params...].
; @src is the production form (idx + 1 == n ? 0 : idx + 1).
; @tgt is the specification: the last CHIR argument maps to slot 0, the rest shift by one.
; Both compute on i64 with wrapping add, so they agree for every (idx, n).
define i64 @src(i64 %idx, i64 %n) {
entry:
  %next = add i64 %idx, 1
  %is_ret = icmp eq i64 %next, %n
  %slot = select i1 %is_ret, i64 0, i64 %next
  ret i64 %slot
}

define i64 @tgt(i64 %idx, i64 %n) {
entry:
  %last = sub i64 %n, 1
  %is_ret = icmp eq i64 %idx, %last
  %next = add i64 %idx, 1
  %slot = select i1 %is_ret, i64 0, i64 %next
  ret i64 %slot
}
