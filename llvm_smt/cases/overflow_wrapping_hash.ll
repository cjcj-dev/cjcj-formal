; Alive2 equivalence case: power-of-two mask & wrapping hash arithmetic without poison/UB
;
; Source anchors:
;   - cjcj-runtime/packages/rt_zgc_cycle/src/z_mcc_runtime.cj:zStaticBucket
;       @OverflowWrapping multiplicative hash (0x9e3779b97f4a7c15u64) +
;       open-addressing probe `(i + 1u64) & mask`.
;   - cjcj-runtime/packages/rt_loader/src/type_info_fast_map.cj:
;       `hash & (capacity - 1u64)` and `(slot + 1u64) & (capacity - 1u64)`
;   - cjcj-runtime/packages/rt_loader/src/type_lookup_cache.cj:timCacheHash
;
; Invariant:
;   For every 64-bit key and every power-of-two capacity `cap`
;   (`cap != 0 && (cap & (cap - 1)) == 0`), replacing `urem cap` with
;   `and (cap - 1)` on wrapping (no `nsw`/`nuw`) Fibonacci-hash and probe
;   arithmetic is bit-for-bit identical and never produces poison/UB.
;
; Negative control (checked in check_z3_bitvec.py):
;   Adding `nsw` to the hash multiply or probe increment creates signed-overflow
;   poison/UB for inputs whose product or sum crosses INT64_MAX.

declare void @llvm.assume(i1)

define i64 @src(i64 %key, i64 %cap) {
entry:
  ; Power-of-two capacity invariant: cap != 0 && (cap & (cap - 1)) == 0.
  %cap_nz = icmp ne i64 %cap, 0
  %cap_m1 = add i64 %cap, -1
  %cap_and = and i64 %cap, %cap_m1
  %cap_pow2 = icmp eq i64 %cap_and, 0
  %valid = and i1 %cap_nz, %cap_pow2
  call void @llvm.assume(i1 %valid)

  ; Wrapping multiplicative mix (no nsw/nuw) + exact unsigned remainder.
  %h0 = lshr i64 %key, 3
  %h0_s = lshr i64 %h0, 16
  %h1 = xor i64 %h0, %h0_s
  %h2 = mul i64 %h1, -7046029254386353131
  %h2_s = lshr i64 %h2, 32
  %h3 = xor i64 %h2, %h2_s
  %slot = urem i64 %h3, %cap
  %next_raw = add i64 %slot, 1
  %next = urem i64 %next_raw, %cap
  ret i64 %next
}

define i64 @tgt(i64 %key, i64 %cap) {
entry:
  ; Same power-of-two capacity invariant as @src.
  %cap_nz = icmp ne i64 %cap, 0
  %cap_m1 = add i64 %cap, -1
  %cap_and = and i64 %cap, %cap_m1
  %cap_pow2 = icmp eq i64 %cap_and, 0
  %valid = and i1 %cap_nz, %cap_pow2
  call void @llvm.assume(i1 %valid)

  ; Wrapping multiplicative mix (no nsw/nuw) + power-of-two bitmask.
  %h0 = lshr i64 %key, 3
  %h0_s = lshr i64 %h0, 16
  %h1 = xor i64 %h0, %h0_s
  %h2 = mul i64 %h1, -7046029254386353131
  %h2_s = lshr i64 %h2, 32
  %h3 = xor i64 %h2, %h2_s
  %slot = and i64 %h3, %cap_m1
  %next_raw = add i64 %slot, 1
  %next = and i64 %next_raw, %cap_m1
  ret i64 %next
}
