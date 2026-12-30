; ZGC read/store barrier fast paths emitted by CJBarrierLowering.cpp.
;
; A heap slot holds (address << 16) | color, color < 2^16 (ZPointerFixedAddressShift = 16).
;   read : cmpTaggedPointer  (tag & mask) == 0 ? uncolor(tag) = tag >> 16 : slow stub
;   store: storeBarrierFast  zext(i16 prev) & (i32)StoreBadMask == 0, then color(new) = (new << 16) | good
; The two-way branch and its phi are written as a select. Runtime stubs are inputs constrained
; only by their contract, so nothing is assumed about how they work.
;
; @src* is the specification, @tgt* the lowered code. *_neg* pairs must have a counterexample.

declare void @llvm.assume(i1)

; Read: a good color yields the address itself, a bad color yields the stub result. The address bits
; never influence the test and the color bits never influence the address.
define i64 @src(i64 %addr, i16 %color, i16 %badmask, i64 %stub) {
  %fits = icmp ult i64 %addr, 281474976710656            ; 1 << 48
  call void @llvm.assume(i1 %fits)
  %hit = and i16 %color, %badmask
  %good = icmp eq i16 %hit, 0
  %r = select i1 %good, i64 %addr, i64 %stub
  ret i64 %r
}
define i64 @tgt(i64 %addr, i16 %color, i16 %badmask, i64 %stub) {
  %up = shl i64 %addr, 16
  %c64 = zext i16 %color to i64
  %tag = or i64 %up, %c64
  %mask = zext i16 %badmask to i64
  %bad = and i64 %tag, %mask
  %cmpeq = icmp eq i64 %bad, 0
  %plain = lshr i64 %tag, 16
  %r = select i1 %cmpeq, i64 %plain, i64 %stub
  ret i64 %r
}

; A raw null slot takes the fast path under every mask and reads as null.
define i64 @src_null(i64 %mask, i64 %stub) {
  ret i64 0
}
define i64 @tgt_null(i64 %mask, i64 %stub) {
  %bad = and i64 0, %mask
  %cmpeq = icmp eq i64 %bad, 0
  %plain = lshr i64 0, 16
  %r = select i1 %cmpeq, i64 %plain, i64 %stub
  ret i64 %r
}

; storeBarrierFast loads 16 bits of the slot and 32 bits of the mask. That equals the 64-bit test
; because ZPointerStoreMetadataMask < 65536 (the comment in storeBarrierFast).
define i1 @src_store_narrow_test(i64 %prev, i64 %mask) {
  %meta = icmp ult i64 %mask, 65536
  call void @llvm.assume(i1 %meta)
  %bad = and i64 %prev, %mask
  %r = icmp eq i64 %bad, 0
  ret i1 %r
}
define i1 @tgt_store_narrow_test(i64 %prev, i64 %mask) {
  %low = trunc i64 %prev to i16
  %low32 = zext i16 %low to i32
  %mask32 = trunc i64 %mask to i32
  %bad = and i32 %low32, %mask32
  %r = icmp eq i32 %bad, 0
  ret i1 %r
}

; color(): the stored word keeps the whole new address ...
define i64 @src_store_address(i64 %new, i16 %good) {
  %fits = icmp ult i64 %new, 281474976710656
  call void @llvm.assume(i1 %fits)
  ret i64 %new
}
define i64 @tgt_store_address(i64 %new, i16 %good) {
  %up = shl i64 %new, 16
  %g64 = zext i16 %good to i64
  %colored = or i64 %up, %g64
  %r = lshr i64 %colored, 16
  ret i64 %r
}

; ... and its low 16 bits are exactly StoreGoodMask.
define i16 @src_store_color(i64 %new, i64 %good) {
  %r = trunc i64 %good to i16
  ret i16 %r
}
define i16 @tgt_store_color(i64 %new, i64 %good) {
  %up = shl i64 %new, 16
  %colored = or i64 %up, %good
  %r = trunc i64 %colored to i16
  ret i16 %r
}

; color() returns Good unchanged for a constant null: same word as the general path.
define i64 @src_store_null(i64 %good) {
  %up = shl i64 0, 16
  %colored = or i64 %up, %good
  ret i64 %colored
}
define i64 @tgt_store_null(i64 %good) {
  ret i64 %good
}

; Store then load without an epoch change: the read barrier stays on its fast path (the stub value
; is unconstrained) and returns the stored reference.
define i64 @src_store_then_load(i64 %new, i16 %good, i16 %loadbad, i64 %stub) {
  %fits = icmp ult i64 %new, 281474976710656
  call void @llvm.assume(i1 %fits)
  %clash = and i16 %good, %loadbad
  %sep = icmp eq i16 %clash, 0
  call void @llvm.assume(i1 %sep)
  ret i64 %new
}
define i64 @tgt_store_then_load(i64 %new, i16 %good, i16 %loadbad, i64 %stub) {
  %up = shl i64 %new, 16
  %g64 = zext i16 %good to i64
  %word = or i64 %up, %g64
  %mask = zext i16 %loadbad to i64
  %bad = and i64 %word, %mask
  %cmpeq = icmp eq i64 %bad, 0
  %plain = lshr i64 %word, 16
  %r = select i1 %cmpeq, i64 %plain, i64 %stub
  ret i64 %r
}

; Store barrier buffer: 32 entries of 16 bytes, filled downwards. A non-zero cursor always leaves
; room for one aligned entry, so the append never writes outside the buffer.
define i1 @src_buffer_append(i64 %current) {
  %low = and i64 %current, 15
  %aligned = icmp eq i64 %low, 0
  call void @llvm.assume(i1 %aligned)
  %cap = icmp ule i64 %current, 512
  call void @llvm.assume(i1 %cap)
  %room = icmp ne i64 %current, 0                        ; the Slow edge is taken when current == 0
  call void @llvm.assume(i1 %room)
  ret i1 true
}
define i1 @tgt_buffer_append(i64 %current) {
  %next = sub i64 %current, 16
  %end = add i64 %next, 16
  %inside = icmp ule i64 %end, 512
  %nowrap = icmp ult i64 %next, 512
  %low = and i64 %next, 15
  %aligned = icmp eq i64 %low, 0
  %a = and i1 %inside, %nowrap
  %r = and i1 %a, %aligned
  ret i1 %r
}

; NEGATIVE: no mask test, every load uncolors directly. A stale address escapes.
define i64 @src_neg_no_test(i64 %addr, i16 %color, i16 %badmask, i64 %stub) {
  %fits = icmp ult i64 %addr, 281474976710656
  call void @llvm.assume(i1 %fits)
  %hit = and i16 %color, %badmask
  %good = icmp eq i16 %hit, 0
  %r = select i1 %good, i64 %addr, i64 %stub
  ret i64 %r
}
define i64 @tgt_neg_no_test(i64 %addr, i16 %color, i16 %badmask, i64 %stub) {
  %up = shl i64 %addr, 16
  %c64 = zext i16 %color to i64
  %tag = or i64 %up, %c64
  %plain = lshr i64 %tag, 16
  ret i64 %plain
}

; NEGATIVE: uncolor with shift 15 leaks the top color bit into the address.
define i64 @src_neg_shift(i64 %new, i16 %good) {
  %fits = icmp ult i64 %new, 281474976710656
  call void @llvm.assume(i1 %fits)
  ret i64 %new
}
define i64 @tgt_neg_shift(i64 %new, i16 %good) {
  %up = shl i64 %new, 16
  %g64 = zext i16 %good to i64
  %word = or i64 %up, %g64
  %r = lshr i64 %word, 15
  ret i64 %r
}

; NEGATIVE: the narrow store test without the "mask < 65536" ABI guarantee.
define i1 @src_neg_wide_mask(i64 %prev, i64 %mask) {
  %bad = and i64 %prev, %mask
  %r = icmp eq i64 %bad, 0
  ret i1 %r
}
define i1 @tgt_neg_wide_mask(i64 %prev, i64 %mask) {
  %low = trunc i64 %prev to i16
  %low32 = zext i16 %low to i32
  %mask32 = trunc i64 %mask to i32
  %bad = and i32 %low32, %mask32
  %r = icmp eq i32 %bad, 0
  ret i1 %r
}
