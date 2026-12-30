; llvm.cj.atomic.load keeps its C11 ordering through barrier lowering.
;
; Anchor: cjcj-llvm llvm/lib/CodeGen/CJBarrierLowering.cpp
;   decodeC11LoadAtomicOrdering: C11 code -> std::optional<AtomicOrdering>
;   loadTaggedPointer:           if (Order) Load->setAtomic(*Order)
; Encodings (AtomicOrdering.h):
;   C11 code  relaxed 0, consume 1, acquire 2, release 3, acq_rel 4, seq_cst 5
;   LLVM      NotAtomic 0, Unordered 1, Monotonic 2, Acquire 4, SequentiallyConsistent 7
; An i32 result is that LLVM value, or -1 for std::nullopt (runtime slow path).
; run_smt_ext.py also compares @tgt with the table parsed from the C++ source.
;
; Pairs named *_neg* are negative controls and must have a counterexample.

; C11 rule: only relaxed, consume, acquire and seq_cst are load orderings, and consume
; is promoted to acquire. @tgt is the lowering's table as a packed byte lookup.
define i32 @src(i64 %c11) {
  %relaxed = icmp eq i64 %c11, 0
  %consume = icmp eq i64 %c11, 1
  %acquire = icmp eq i64 %c11, 2
  %seqcst = icmp eq i64 %c11, 5
  %acq = or i1 %consume, %acquire
  %r0 = select i1 %seqcst, i32 7, i32 -1
  %r1 = select i1 %acq, i32 4, i32 %r0
  %r2 = select i1 %relaxed, i32 2, i32 %r1
  ret i32 %r2
}
define i32 @tgt(i64 %c11) {
  %known = icmp ult i64 %c11, 6
  %safe = select i1 %known, i64 %c11, i64 3
  %bit = shl i64 %safe, 3
  %shifted = lshr i64 7696581657602, %bit        ; bytes 02 04 04 00 00 07, 0 = nullopt
  %byte = trunc i64 %shifted to i8
  %has = icmp ne i8 %byte, 0
  %val = zext i8 %byte to i32
  %out = select i1 %has, i32 %val, i32 -1
  ret i32 %out
}

; Fast-path load: the decoded ordering reaches the LoadInst, then the value is uncolored.
define i64 @src_load(ptr addrspace(1) %slot) {
  %bits = load atomic i64, ptr addrspace(1) %slot acquire, align 8
  %addr = lshr i64 %bits, 16
  ret i64 %addr
}
define i64 @tgt_load(ptr addrspace(1) %slot) {
  %bits = load atomic i64, ptr addrspace(1) %slot acquire, align 8
  %addr = lshr i64 %bits, 16
  ret i64 %addr
}

; NEGATIVE: ordering dropped. The optional is ignored and every load is NotAtomic.
define i32 @src_neg(i64 %c11) {
  %relaxed = icmp eq i64 %c11, 0
  %consume = icmp eq i64 %c11, 1
  %acquire = icmp eq i64 %c11, 2
  %seqcst = icmp eq i64 %c11, 5
  %acq = or i1 %consume, %acquire
  %r0 = select i1 %seqcst, i32 7, i32 -1
  %r1 = select i1 %acq, i32 4, i32 %r0
  %r2 = select i1 %relaxed, i32 2, i32 %r1
  ret i32 %r2
}
define i32 @tgt_neg(i64 %c11) {
  ret i32 0
}

; NEGATIVE: C11 code cast straight to llvm::AtomicOrdering, so relaxed 0 becomes
; NotAtomic and acquire 2 becomes Monotonic.
define i32 @src_neg_rawcast(i64 %c11) {
  %relaxed = icmp eq i64 %c11, 0
  %consume = icmp eq i64 %c11, 1
  %acquire = icmp eq i64 %c11, 2
  %seqcst = icmp eq i64 %c11, 5
  %acq = or i1 %consume, %acquire
  %r0 = select i1 %seqcst, i32 7, i32 -1
  %r1 = select i1 %acq, i32 4, i32 %r0
  %r2 = select i1 %relaxed, i32 2, i32 %r1
  ret i32 %r2
}
define i32 @tgt_neg_rawcast(i64 %c11) {
  %out = trunc i64 %c11 to i32
  ret i32 %out
}

; NEGATIVE: the same dropped ordering on a real LoadInst.
define i64 @src_neg_load(ptr addrspace(1) %slot) {
  %bits = load atomic i64, ptr addrspace(1) %slot acquire, align 8
  %addr = lshr i64 %bits, 16
  ret i64 %addr
}
define i64 @tgt_neg_load(ptr addrspace(1) %slot) {
  %bits = load i64, ptr addrspace(1) %slot, align 8
  %addr = lshr i64 %bits, 16
  ret i64 %addr
}
