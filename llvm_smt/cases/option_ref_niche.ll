; Alive2 equivalence case: Option<RefType> null-pointer niche round-trip
;
; Source anchors:
;   - cjcj/packages/codegen/src/IRBuilderAggregate.cj:GetOptionLikeReferenceTag
;       Encodes `None` as null (`0`) and `Some(p)` as non-null reference `p`,
;       testing tag via `icmp eq ptr addrspace(1) %enum.niche, null`.
;   - cjcj/packages/codegen/src/OptionNicheLayout_test.cj:
;       classNicheAndIdentityConstruction
;
; Invariant:
;   Because managed heap references are strictly non-null (`is_some => p != 0`),
;   collapsing `{ i1 is_some, i64 ref_payload }` into a single niche word
;   (`None -> 0`, `Some(p) -> p`) preserves both tag extraction (`is_none`)
;   and payload recovery identically.
;
; Negative control (checked in check_z3_bitvec.py):
;   Dropping the non-null reference invariant allows `Some(0)` to collide
;   with `None`, flipping `is_none` from `false` to `true`.

declare void @llvm.assume(i1)

define { i1, i64 } @src(i1 %is_some, i64 %ref_ptr) {
entry:
  ; Non-null invariant on managed RefType payload when variant is Some.
  %is_none_in = xor i1 %is_some, true
  %ref_nonnull = icmp ne i64 %ref_ptr, 0
  %valid = or i1 %is_none_in, %ref_nonnull
  call void @llvm.assume(i1 %valid)

  ; Explicit tagged Option<RefType> round-trip.
  %payload = select i1 %is_some, i64 %ref_ptr, i64 0
  %r0 = insertvalue { i1, i64 } poison, i1 %is_none_in, 0
  %r1 = insertvalue { i1, i64 } %r0, i64 %payload, 1
  ret { i1, i64 } %r1
}

define { i1, i64 } @tgt(i1 %is_some, i64 %ref_ptr) {
entry:
  ; Same non-null invariant as @src.
  %is_none_in = xor i1 %is_some, true
  %ref_nonnull = icmp ne i64 %ref_ptr, 0
  %valid = or i1 %is_none_in, %ref_nonnull
  call void @llvm.assume(i1 %valid)

  ; Null-pointer niche encoding: None == 0, Some(p) == p.
  %niche = select i1 %is_some, i64 %ref_ptr, i64 0
  %is_none_out = icmp eq i64 %niche, 0
  %r0 = insertvalue { i1, i64 } poison, i1 %is_none_out, 0
  %r1 = insertvalue { i1, i64 } %r0, i64 %niche, 1
  ret { i1, i64 } %r1
}
