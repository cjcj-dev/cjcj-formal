; Safepoint liveness and root pairing in CJStackPointerInserter.cpp.
;
; A 64-bit word is a set of 64 stack slots, one bit each, so every bitwise theorem holds for any
; number of slots. run_llvm_passes_smt.py runs the worklist itself over all small CFGs.
;
; *_neg* pairs must have a counterexample.

declare void @llvm.assume(i1)

; computeStackLiveness: LiveIn = (LiveOut - KillSet) + LiveSet, with KillSet the union of all kills and
; LiveSet the upward-exposed uses, equals stepping backwards through the block one instruction at a time.
define i64 @src(i64 %out, i64 %use1, i64 %kill1, i64 %use2, i64 %kill2) {
  %nk2 = xor i64 %kill2, -1
  %t2 = and i64 %out, %nk2
  %mid = or i64 %t2, %use2
  %nk1 = xor i64 %kill1, -1
  %t1 = and i64 %mid, %nk1
  %in = or i64 %t1, %use1
  ret i64 %in
}
define i64 @tgt(i64 %out, i64 %use1, i64 %kill1, i64 %use2, i64 %kill2) {
  %kill = or i64 %kill1, %kill2
  %nk1 = xor i64 %kill1, -1
  %exposed = and i64 %use2, %nk1
  %gen = or i64 %use1, %exposed
  %nk = xor i64 %kill, -1
  %pass = and i64 %out, %nk
  %in = or i64 %pass, %gen
  ret i64 %in
}

; The transfer function is monotone, so comparing set sizes is a valid convergence test.
define i64 @src_monotone(i64 %old, i64 %more, i64 %kill, i64 %gen) {
  ret i64 0
}
define i64 @tgt_monotone(i64 %old, i64 %more, i64 %kill, i64 %gen) {
  %new = or i64 %old, %more
  %nk = xor i64 %kill, -1
  %a = and i64 %old, %nk
  %in_old = or i64 %a, %gen
  %b = and i64 %new, %nk
  %in_new = or i64 %b, %gen
  %n = xor i64 %in_new, -1
  %lost = and i64 %in_old, %n
  ret i64 %lost
}

; snapshotStatepointLiveness: a tracked slot is dropped only if it is analyzable, not address-taken and
; not live, neither at its offset nor through a load at an unknown offset. No live root is lost.
define i64 @src_snapshot(i64 %tracked, i64 %live, i64 %anylive, i64 %taken, i64 %opaque) {
  ret i64 0
}
define i64 @tgt_snapshot(i64 %tracked, i64 %live, i64 %anylive, i64 %taken, i64 %opaque) {
  %k1 = or i64 %live, %anylive
  %k2 = or i64 %taken, %opaque
  %keep = or i64 %k1, %k2
  %recorded = and i64 %tracked, %keep
  %needed = or i64 %k1, %taken
  %must = and i64 %tracked, %needed
  %n = xor i64 %recorded, -1
  %lost = and i64 %must, %n
  ret i64 %lost
}

; filterGCPointer: no location is reported both as a GC pointer and as a stack pointer ...
define i64 @src_filter_disjoint(i64 %sp, i64 %gc) {
  ret i64 0
}
define i64 @tgt_filter_disjoint(i64 %sp, i64 %gc) {
  %n = xor i64 %gc, -1
  %left = and i64 %sp, %n
  %twice = and i64 %left, %gc
  ret i64 %twice
}
; ... and every location is still reported once.
define i64 @src_filter_total(i64 %sp, i64 %gc) {
  %r = or i64 %sp, %gc
  ret i64 %r
}
define i64 @tgt_filter_total(i64 %sp, i64 %gc) {
  %n = xor i64 %gc, -1
  %left = and i64 %sp, %n
  %r = or i64 %left, %gc
  ret i64 %r
}

; Base/derived pairing: moving a derived pointer by its base's displacement keeps its interior offset.
define i64 @src_derived_pair(i64 %base, i64 %derived, i64 %newbase) {
  %interior = sub i64 %derived, %base
  %r = add i64 %newbase, %interior
  ret i64 %r
}
define i64 @tgt_derived_pair(i64 %base, i64 %derived, i64 %newbase) {
  %delta = sub i64 %newbase, %base
  %r = add i64 %derived, %delta
  ret i64 %r
}

; canAlignStackPtrSlot: a slot it accepts has a frame offset that StackMaps can encode.
define i1 @src_aligned_slot(i64 %object, i64 %byte) {
  %bl = and i64 %byte, 7
  %b = icmp eq i64 %bl, 0
  call void @llvm.assume(i1 %b)
  %ol = and i64 %object, 7                                ; object aligned to 8 by setObjectAlignment
  %o = icmp eq i64 %ol, 0
  call void @llvm.assume(i1 %o)
  ret i1 true
}
define i1 @tgt_aligned_slot(i64 %object, i64 %byte) {
  %off = add i64 %object, %byte
  %low = and i64 %off, 7
  %r = icmp eq i64 %low, 0
  ret i1 %r
}

; overlapsTrackedSlot: any byte shared by an access and an 8-byte slot is detected. The shared byte is
; byte %j of the slot and byte %k of the access.
define i1 @src_overlap(i32 %slot, i3 %j, i32 %k, i32 %width) {
  %inside = icmp ult i32 %k, %width
  call void @llvm.assume(i1 %inside)
  ret i1 true
}
define i1 @tgt_overlap(i32 %slot, i3 %j, i32 %k, i32 %width) {
  %s = zext i32 %slot to i64
  %j64 = zext i3 %j to i64
  %k64 = zext i32 %k to i64
  %w = zext i32 %width to i64
  %shared = add i64 %s, %j64
  %access = sub i64 %shared, %k64
  %aend = add i64 %access, %w
  %send = add i64 %s, 8
  %p = icmp slt i64 %s, %aend
  %q = icmp sgt i64 %send, %access
  %r = and i1 %p, %q
  ret i1 %r
}

; NEGATIVE: kills applied after uses. A slot read and then overwritten in one block looks dead.
define i64 @src_neg_kill_last(i64 %out, i64 %gen, i64 %kill) {
  %nk = xor i64 %kill, -1
  %a = and i64 %out, %nk
  %r = or i64 %a, %gen
  ret i64 %r
}
define i64 @tgt_neg_kill_last(i64 %out, i64 %gen, i64 %kill) {
  %a = or i64 %out, %gen
  %nk = xor i64 %kill, -1
  %r = and i64 %a, %nk
  ret i64 %r
}

; NEGATIVE: ignoring loads at an unknown offset (getAnySlotOffset) drops live roots.
define i64 @src_neg_ignore_any(i64 %tracked, i64 %live, i64 %anylive) {
  ret i64 0
}
define i64 @tgt_neg_ignore_any(i64 %tracked, i64 %live, i64 %anylive) {
  %recorded = and i64 %tracked, %live
  %needed = or i64 %live, %anylive
  %must = and i64 %tracked, %needed
  %n = xor i64 %recorded, -1
  %lost = and i64 %must, %n
  ret i64 %lost
}

; NEGATIVE: base and derived swapped in the pair.
define i64 @src_neg_swapped_pair(i64 %base, i64 %derived, i64 %newbase) {
  %interior = sub i64 %derived, %base
  %r = add i64 %newbase, %interior
  ret i64 %r
}
define i64 @tgt_neg_swapped_pair(i64 %base, i64 %derived, i64 %newbase) {
  %delta = sub i64 %newbase, %derived
  %r = add i64 %base, %delta
  ret i64 %r
}

; NEGATIVE: an align-4 object without the setObjectAlignment(8) fix-up.
define i1 @src_neg_align4(i64 %object, i64 %byte) {
  %bl = and i64 %byte, 7
  %b = icmp eq i64 %bl, 0
  call void @llvm.assume(i1 %b)
  %ol = and i64 %object, 3
  %o = icmp eq i64 %ol, 0
  call void @llvm.assume(i1 %o)
  ret i1 true
}
define i1 @tgt_neg_align4(i64 %object, i64 %byte) {
  %off = add i64 %object, %byte
  %low = and i64 %off, 7
  %r = icmp eq i64 %low, 0
  ret i1 %r
}
