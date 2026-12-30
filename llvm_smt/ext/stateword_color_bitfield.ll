; StateWord and ZGC colored-pointer bitfields do not interfere.
;
; Anchors:
;   cjcj-runtime packages/rt_obj/object_header.cj
;     StateWord = TypeInfo address (bits 0-47) | ObjectState (bits 48-63), INVISIBLE = bit 50.
;   cjcj-runtime packages/rt_zgc/src/z_address.cj
;     colored pointer = address << 16 | metadata. Metadata is the LOW 16 bits.
;
; Bits 48-49 held the 2-bit ObjectStateCode (FORWARDED = 3). object_header.cj records that
; it was removed: ZGC keeps forwarding off-heap in ZForwardingTable. The state-code pairs
; below therefore cover the reserved, legacy lane, not a live runtime write.
;
; Pairs named *_neg* are negative controls and must have a counterexample.

declare void @llvm.assume(i1)

; Writing any state code keeps every other bit: the address and INVISIBLE.
define i64 @src(i64 %word, i2 %state) {
  %rest = and i64 %word, -844424930131969        ; ~(3 << 48)
  ret i64 %rest
}
define i64 @tgt(i64 %word, i2 %state) {
  %clear = and i64 %word, -844424930131969
  %s64 = zext i2 %state to i64
  %lane = shl i64 %s64, 48
  %new = or i64 %clear, %lane
  %rest = and i64 %new, -844424930131969
  ret i64 %rest
}

; The code reads back exactly, including FORWARDED = 3.
define i64 @src_readback(i64 %word, i2 %state) {
  %s64 = zext i2 %state to i64
  ret i64 %s64
}
define i64 @tgt_readback(i64 %word, i2 %state) {
  %clear = and i64 %word, -844424930131969
  %s64 = zext i2 %state to i64
  %lane = shl i64 %s64, 48
  %new = or i64 %clear, %lane
  %down = lshr i64 %new, 48
  %code = and i64 %down, 3
  ret i64 %code
}

; uncolor(color(addr, meta)) == addr for every 48-bit address and any metadata.
define i64 @src_color(i64 %addr, i16 %meta) {
  %fits = icmp ult i64 %addr, 281474976710656    ; 1 << 48
  call void @llvm.assume(i1 %fits)
  ret i64 %addr
}
define i64 @tgt_color(i64 %addr, i16 %meta) {
  %up = shl i64 %addr, 16
  %m64 = zext i16 %meta to i64
  %ptr = or i64 %up, %m64
  %raw = lshr i64 %ptr, 16
  ret i64 %raw
}

; The address never leaks into the metadata bits that the barrier masks test.
define i16 @src_metadata(i64 %addr, i16 %meta) {
  ret i16 %meta
}
define i16 @tgt_metadata(i64 %addr, i16 %meta) {
  %up = shl i64 %addr, 16
  %m64 = zext i16 %meta to i64
  %ptr = or i64 %up, %m64
  %low = trunc i64 %ptr to i16
  ret i16 %low
}

; NEGATIVE: FORWARDED = 3 at bits 48-49 of a colored pointer. Those are address bits 32-33.
define i64 @src_neg(i64 %addr, i16 %meta) {
  %fits = icmp ult i64 %addr, 281474976710656
  call void @llvm.assume(i1 %fits)
  ret i64 %addr
}
define i64 @tgt_neg(i64 %addr, i16 %meta) {
  %up = shl i64 %addr, 16
  %m64 = zext i16 %meta to i64
  %ptr = or i64 %up, %m64
  %fwd = or i64 %ptr, 844424930131968            ; 3 << 48
  %raw = lshr i64 %fwd, 16
  ret i64 %raw
}

; NEGATIVE: state lane shifted by one (49), so FORWARDED sets INVISIBLE (bit 50).
define i64 @src_neg_shift(i64 %word, i2 %state) {
  %inv = and i64 %word, 1125899906842624         ; 1 << 50
  ret i64 %inv
}
define i64 @tgt_neg_shift(i64 %word, i2 %state) {
  %clear = and i64 %word, -844424930131969
  %s64 = zext i2 %state to i64
  %lane = shl i64 %s64, 49
  %new = or i64 %clear, %lane
  %inv = and i64 %new, 1125899906842624
  ret i64 %inv
}
