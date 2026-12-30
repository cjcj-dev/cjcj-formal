; Alive2 equivalence case: ZGC 3-instruction fast-path good-color bitmask test
;
; Source anchors:
;   - cjcj-llvm/llvm/lib/CodeGen/CJBarrierLowering.cpp:
;       ZPointerFixedAddressShift = 16
;       ReadBarrier::cmpTaggedPointer (and + icmp eq 0)
;       ReadBarrier::uncolor (lshr i64 %ptr, 16)
;   - cjcj-runtime/packages/rt_zgc/src/z_address.cj:
;       Z_POINTER_FIXED_ADDRESS_SHIFT = 16
;       Z_POINTER_LOAD_METADATA_MASK  = 0xF000 (bits 12..15: Remapped[00..11])
;       loadBadMask = loadGoodMask ^ Z_POINTER_LOAD_METADATA_MASK
;       isLoadBad: (ptr & loadBadMask) != 0
;
; Invariant:
;   Under a valid one-hot `load_good_mask` in bits 12..15 (0xF000) and a
;   well-formed colored pointer whose remapped nibble is either 0 (null) or
;   one-hot in 0xF000, the 3-instruction fast path:
;     1. %bad = and i64 %colored, (%load_good_mask ^ 0xF000)
;     2. %ok  = icmp eq i64 %bad, 0
;     3. %addr = lshr i64 %colored, 16
;   is bit-for-bit equivalent to explicitly extracting the remapped nibble,
;   checking `(remapped == 0 || remapped == load_good_mask)`, and uncoloring.
;
; Negative control (checked in check_z3_bitvec.py):
;   A broken mask (e.g. omitting bit 15 via 0x7000, or testing against
;   `load_good_mask` directly) admits bad-colored pointers onto the fast path.

declare void @llvm.assume(i1)

define i64 @src(i64 %colored, i64 %load_good_mask) {
entry:
  ; Domain invariant 1: %load_good_mask is a non-zero one-hot bit within 0xF000.
  %g_in_range = and i64 %load_good_mask, 61440
  %g_only_nibble = icmp eq i64 %g_in_range, %load_good_mask
  %g_nz = icmp ne i64 %load_good_mask, 0
  %g_minus1 = add i64 %load_good_mask, -1
  %g_pop = and i64 %load_good_mask, %g_minus1
  %g_onehot = icmp eq i64 %g_pop, 0
  %g_ok1 = and i1 %g_only_nibble, %g_nz
  %g_valid = and i1 %g_ok1, %g_onehot
  call void @llvm.assume(i1 %g_valid)

  ; Domain invariant 2: remapped color nibble of %colored is 0 or one-hot.
  %remapped = and i64 %colored, 61440
  %r_minus1 = add i64 %remapped, -1
  %r_pop = and i64 %remapped, %r_minus1
  %r_valid = icmp eq i64 %r_pop, 0
  call void @llvm.assume(i1 %r_valid)

  ; Reference specification: fast path taken iff remapped == 0 || remapped == good.
  %is_zero_color = icmp eq i64 %remapped, 0
  %is_good_color = icmp eq i64 %remapped, %load_good_mask
  %fast_ok = or i1 %is_zero_color, %is_good_color
  %uncolored = lshr i64 %colored, 16
  %res = select i1 %fast_ok, i64 %uncolored, i64 -1
  ret i64 %res
}

define i64 @tgt(i64 %colored, i64 %load_good_mask) {
entry:
  ; Same domain assumptions as @src.
  %g_in_range = and i64 %load_good_mask, 61440
  %g_only_nibble = icmp eq i64 %g_in_range, %load_good_mask
  %g_nz = icmp ne i64 %load_good_mask, 0
  %g_minus1 = add i64 %load_good_mask, -1
  %g_pop = and i64 %load_good_mask, %g_minus1
  %g_onehot = icmp eq i64 %g_pop, 0
  %g_ok1 = and i1 %g_only_nibble, %g_nz
  %g_valid = and i1 %g_ok1, %g_onehot
  call void @llvm.assume(i1 %g_valid)

  %remapped = and i64 %colored, 61440
  %r_minus1 = add i64 %remapped, -1
  %r_pop = and i64 %remapped, %r_minus1
  %r_valid = icmp eq i64 %r_pop, 0
  call void @llvm.assume(i1 %r_valid)

  ; 3-instruction ZGC fast-path barrier (CJBarrierLowering.cpp):
  ;   load_bad_mask = load_good_mask ^ 0xF000
  ;   (1) bad = colored & load_bad_mask
  ;   (2) ok  = (bad == 0)
  ;   (3) uncolored = colored >> 16
  %load_bad_mask = xor i64 %load_good_mask, 61440
  %bad = and i64 %colored, %load_bad_mask
  %fast_ok = icmp eq i64 %bad, 0
  %uncolored = lshr i64 %colored, 16
  %res = select i1 %fast_ok, i64 %uncolored, i64 -1
  ret i64 %res
}
