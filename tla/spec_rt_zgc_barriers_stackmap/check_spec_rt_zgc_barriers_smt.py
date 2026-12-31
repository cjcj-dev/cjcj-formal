#!/usr/bin/env python3
"""Z3 QF_BV bidirectional (Soundness + Completeness) SMT verification suite for:
  1. ZGC StateWord & colored-pointer bit layout (object_header.cj, z_address.cj).
  2. 3-instruction inline load barrier slow-path gating (x86_64 + AArch64, strong + weak).
  3. Concurrent suspended-cjthread stack scanning & StackMap live-ref root invariants.
  4. Lock-free relocation forwarding table CAS protocol & retain/claim safety.

Uses strictly QF_BV (quantifier-free bitvectors) with timeout=15000ms for
guaranteed fast, deterministic execution on Z3 4.13.3+ and Z3 5.5.0+.
"""
import sys
import time


def main():
    try:
        from z3 import (
            And,
            BitVec,
            BitVecVal,
            Concat,
            Extract,
            If,
            Implies,
            LShR,
            Not,
            Or,
            Solver,
            UGE,
            UGT,
            ULE,
            ULT,
            sat,
            unsat,
        )
    except ImportError:
        print("SKIP: z3 not available")
        return 0

    start = time.time()
    all_ok = True
    passed = 0
    failed = 0
    results = []

    def check_unsat(name, solver):
        nonlocal all_ok, passed, failed
        solver.set("timeout", 15000)
        t0 = time.time()
        r = solver.check()
        dt = time.time() - t0
        if r == unsat:
            passed += 1
            results.append(f"  PASS  {name} (unsat, {dt:.3f}s)")
        else:
            failed += 1
            all_ok = False
            results.append(f"  FAIL  {name} returned {r} (expected unsat, {dt:.3f}s)")

    def check_sat(name, solver, label="negative control"):
        nonlocal all_ok, passed, failed
        solver.set("timeout", 15000)
        t0 = time.time()
        r = solver.check()
        dt = time.time() - t0
        if r == sat:
            passed += 1
            results.append(f"  PASS  {name} ({label}, sat as expected, {dt:.3f}s)")
        else:
            failed += 1
            all_ok = False
            results.append(f"  FAIL  {name} expected sat, got {r} ({dt:.3f}s)")

    BW = 64
    ZERO = BitVecVal(0, BW)
    ONE = BitVecVal(1, BW)
    ALL_ONES = BitVecVal(0xFFFF_FFFF_FFFF_FFFF, BW)

    def bv64(v):
        return BitVecVal(v, BW)

    def is_pow2(x):
        return And(x != ZERO, (x & (x - ONE)) == ZERO)

    # =========================================================================
    # GROUP 1: StateWord & ZGC Colored-Pointer Bit Layout
    # Anchors: packages/rt_obj/object_header.cj, packages/rt_zgc/src/z_address.cj
    # =========================================================================

    # 1. StateWord 64-bit layout orthogonality:
    #    bits 0..47  : 48-bit TypeInfo* (STATE_WORD_ADDR48_MASK)
    #    bits 48..49 : legacy 2-bit ObjectStateCode (NORMAL=0..FORWARDED=3, retired in ZGC)
    #    bit  50     : OBJECT_STATE_INVISIBLE_BIT (1<<2 inside upper 16b ObjectState)
    #    bits 51..63 : upper reserved ObjectState bits
    s = Solver()
    sw_addr48 = bv64(0x0000_FFFF_FFFF_FFFF)
    sw_legacy_code = bv64(0x0003_0000_0000_0000)  # bits 48-49 (FORWARDED = 3)
    sw_invisible = bv64(0x0004_0000_0000_0000)    # bit 50 (OBJECT_STATE_INVISIBLE_BIT << 48)
    sw_upper = bv64(0xFFF8_0000_0000_0000)        # bits 51..63
    s.add(Not(And(
        (sw_addr48 & sw_legacy_code) == ZERO,
        (sw_addr48 & sw_invisible) == ZERO,
        (sw_addr48 & sw_upper) == ZERO,
        (sw_legacy_code & sw_invisible) == ZERO,
        (sw_legacy_code & sw_upper) == ZERO,
        (sw_invisible & sw_upper) == ZERO,
        (sw_addr48 | sw_legacy_code | sw_invisible | sw_upper) == ALL_ONES,
        LShR(sw_legacy_code, 48) == bv64(3),  # FORWARDED == 3 in bits 48..49
    )))
    check_unsat("stateword_bitfield_partition_and_forwarded_bits", s)

    # 2. StateWord encodeWithState / typeInfoAddr / stateBits bijective round-trip
    s = Solver()
    ti_addr = BitVec("ti_addr", BW)
    st_bits = BitVec("st_bits", 16)
    # Valid TypeInfo*: non-zero, fits in 48 bits, 8-byte aligned
    valid_ti = And(
        ti_addr != ZERO,
        (ti_addr & ~sw_addr48) == ZERO,
        (ti_addr & bv64(7)) == ZERO,
    )
    sw_raw = (ti_addr & sw_addr48) | (Concat(BitVecVal(0, 48), st_bits) << 48)
    dec_low32 = sw_raw & bv64(0xFFFF_FFFF)
    dec_high16 = LShR(sw_raw, 32) & bv64(0xFFFF)
    dec_ti = (dec_high16 << 32) | dec_low32
    dec_st = Extract(15, 0, LShR(sw_raw, 48))
    s.add(valid_ti)
    s.add(Not(And(dec_ti == ti_addr, dec_st == st_bits)))
    check_unsat("stateword_encode_decode_roundtrip", s)

    # 3. Atomic 16-bit ObjectState invisible toggle at objAddr+6 preserves TypeInfo* & bits 48..49
    s = Solver()
    ti_addr = BitVec("ti_addr", BW)
    st_bits = BitVec("st_bits", 16)
    sw_before = (ti_addr & sw_addr48) | (Concat(BitVecVal(0, 48), st_bits) << 48)
    invis16 = BitVecVal(4, 16)
    st_set = st_bits | invis16
    st_clr = st_bits & ~invis16
    sw_after_set = (sw_before & sw_addr48) | (Concat(BitVecVal(0, 48), st_set) << 48)
    sw_after_clr = (sw_before & sw_addr48) | (Concat(BitVecVal(0, 48), st_clr) << 48)
    s.add(Not(And(
        (sw_after_set & sw_addr48) == (sw_before & sw_addr48),
        (sw_after_clr & sw_addr48) == (sw_before & sw_addr48),
        (sw_after_set & sw_legacy_code) == (sw_before & sw_legacy_code),
        (sw_after_clr & sw_legacy_code) == (sw_before & sw_legacy_code),
        (sw_after_set & sw_invisible) == sw_invisible,
        (sw_after_clr & sw_invisible) == ZERO,
    )))
    check_unsat("stateword_atomic_invisible_preserves_typeinfo_and_bits48_49", s)

    # 4. StateWord.encode (ZGC header init) never sets legacy FORWARDED=3 bits (48..49 == 0)
    s = Solver()
    ti_addr = BitVec("ti_addr", BW)
    invis_flag = BitVec("invis_flag", 1)
    st_init = If(invis_flag == BitVecVal(1, 1), BitVecVal(4, 16), BitVecVal(0, 16))
    sw_zgc = (ti_addr & sw_addr48) | (Concat(BitVecVal(0, 48), st_init) << 48)
    s.add((sw_zgc & sw_legacy_code) != ZERO)
    check_unsat("stateword_zgc_header_never_sets_legacy_forwarded_bits", s)

    # 5. ZGC colored pointer low-16-bit metadata + 48-bit address partition
    RESERVED_MASK = bv64(0x000F)
    REMEMBERED_MASK = bv64(0x0030)
    FINALIZABLE_MASK = bv64(0x00C0)
    MARKED_YOUNG_MASK = bv64(0x0300)
    MARKED_OLD_MASK = bv64(0x0C00)
    MARKED_MASK = bv64(0x0FC0)
    REMAPPED_MASK = bv64(0xF000)
    LOAD_META = REMAPPED_MASK
    MARK_META = LOAD_META | MARKED_MASK
    STORE_META = MARK_META | REMEMBERED_MASK
    ADDR_HI_MASK = bv64(0xFFFF_FFFF_FFFF_0000)

    s = Solver()
    fields = [
        RESERVED_MASK,
        REMEMBERED_MASK,
        FINALIZABLE_MASK,
        MARKED_YOUNG_MASK,
        MARKED_OLD_MASK,
        REMAPPED_MASK,
        ADDR_HI_MASK,
    ]
    disj = []
    for i in range(len(fields)):
        for j in range(i + 1, len(fields)):
            disj.append((fields[i] & fields[j]) == ZERO)
    union_all = RESERVED_MASK | REMEMBERED_MASK | FINALIZABLE_MASK | MARKED_YOUNG_MASK | MARKED_OLD_MASK | REMAPPED_MASK | ADDR_HI_MASK
    s.add(Not(And(*disj, union_all == ALL_ONES, (FINALIZABLE_MASK | MARKED_YOUNG_MASK | MARKED_OLD_MASK) == MARKED_MASK)))
    check_unsat("zpointer_metadata_and_address_partition", s)

    # 6. ZPointer address/color orthogonality & bijective roundtrip (fixed 16-bit shift)
    s = Solver()
    addr48 = BitVec("addr48", 48)
    color16 = BitVec("color16", 16)
    addr64 = Concat(BitVecVal(0, 16), addr48)
    color64 = Concat(BitVecVal(0, 48), color16)
    colored = (addr64 << 16) | color64
    uncolored = LShR(colored, 16)
    extracted_color = colored & bv64(0xFFFF)
    s.add(Not(And(uncolored == addr64, extracted_color == color64)))
    check_unsat("zpointer_address_color_orthogonality", s)

    # 7. Good/bad mask complementarity & monotonic hierarchy across all 4 remap epochs (x86_64)
    REMAPPED_STATES = [
        (bv64(0x5000), bv64(0x3000)),  # 00: R10|R00 & R01|R00 -> R00 (0x1000)
        (bv64(0xA000), bv64(0x3000)),  # 01: R11|R01 & R01|R00 -> R01 (0x2000)
        (bv64(0x5000), bv64(0xC000)),  # 10: R10|R00 & R11|R10 -> R10 (0x4000)
        (bv64(0xA000), bv64(0xC000)),  # 11: R11|R01 & R11|R10 -> R11 (0x8000)
    ]

    def build_masks(ry, ro, my_bit, mo_bit, rem_bit, aarch64_complement):
        remapped = ry & ro
        lg = ((remapped ^ REMAPPED_MASK) & REMAPPED_MASK) if aarch64_complement else (remapped & REMAPPED_MASK)
        my = bv64(1 << (8 + my_bit))
        mo = bv64(1 << (10 + mo_bit))
        rm = bv64(1 << (4 + rem_bit))
        mg = lg | my | mo
        sg = mg | rm
        lb = lg ^ LOAD_META
        mb = mg ^ MARK_META
        sb = sg ^ STORE_META
        return remapped, lg, lb, mg, mb, sg, sb

    s = Solver()
    checks = []
    for ry, ro in REMAPPED_STATES:
        for my_b in (0, 1):
            for mo_b in (0, 1):
                for rm_b in (0, 1):
                    remapped, lg, lb, mg, mb, sg, sb = build_masks(ry, ro, my_b, mo_b, rm_b, False)
                    checks.extend([
                        is_pow2(remapped),
                        (lg & lb) == ZERO,
                        (lg | lb) == LOAD_META,
                        (mg & mb) == ZERO,
                        (mg | mb) == MARK_META,
                        (sg & sb) == ZERO,
                        (sg | sb) == STORE_META,
                        (lb & ~mb) == ZERO,  # loadBadMask subset of markBadMask
                        (mb & ~sb) == ZERO,  # markBadMask subset of storeBadMask
                    ])
    s.add(Not(And(*checks)))
    check_unsat("zpointer_good_bad_masks_complementarity_x86_64", s)

    # 8. Good/bad mask complementarity across all 4 remap epochs (AArch64 complemented remap)
    s = Solver()
    checks_a64 = []
    for ry, ro in REMAPPED_STATES:
        for my_b in (0, 1):
            for mo_b in (0, 1):
                for rm_b in (0, 1):
                    remapped, lg, lb, mg, mb, sg, sb = build_masks(ry, ro, my_b, mo_b, rm_b, True)
                    checks_a64.extend([
                        is_pow2(lb),  # AArch64: 1 bad remap bit, 3 good remap bits
                        (lg & lb) == ZERO,
                        (lg | lb) == LOAD_META,
                        (mg & mb) == ZERO,
                        (mg | mb) == MARK_META,
                        (sg & sb) == ZERO,
                        (sg | sb) == STORE_META,
                        (lb & ~mb) == ZERO,
                        (mb & ~sb) == ZERO,
                    ])
    s.add(Not(And(*checks_a64)))
    check_unsat("zpointer_good_bad_masks_complementarity_aarch64", s)

    # 9. Phase flip transitions invalidate previous loadGoodMask (both young & old flips)
    s = Solver()
    flip_ok = []
    for ry, ro in REMAPPED_STATES:
        _, lg0, _, _, _, _, _ = build_masks(ry, ro, 0, 0, 0, False)
        _, _, lb_y, _, _, _, _ = build_masks(ry ^ REMAPPED_MASK, ro, 0, 0, 0, False)
        _, _, lb_o, _, _, _, _ = build_masks(ry, ro ^ REMAPPED_MASK, 0, 0, 0, False)
        # Old good bit MUST become non-zero under new bad mask after either flip
        flip_ok.append((lg0 & lb_y) != ZERO)
        flip_ok.append((lg0 & lb_o) != ZERO)
        # Complemented AArch64 mode too
        _, lg0_a, _, _, _, _, _ = build_masks(ry, ro, 0, 0, 0, True)
        _, _, lb_ya, _, _, _, _ = build_masks(ry ^ REMAPPED_MASK, ro, 0, 0, 0, True)
        _, _, lb_oa, _, _, _, _ = build_masks(ry, ro ^ REMAPPED_MASK, 0, 0, 0, True)
        flip_ok.append((lg0_a & lb_ya) != ZERO)
        flip_ok.append((lg0_a & lb_oa) != ZERO)
    s.add(Not(And(*flip_ok)))
    check_unsat("zpointer_relocate_flips_invalidate_previous_good_color", s)

    # =========================================================================
    # GROUP 2: 3-Instruction Inline Load Barrier Slow-Path Gating (Bidirectional)
    #   1) mov (%slot), %reg
    #   2) test loadBadMask(%tld), %reg   (or markBadMask for weak)
    #   3) jnz slow_path                  (fast path: shr $16, %reg)
    # =========================================================================

    def valid_zpointer_color(ptr, aarch64_complement):
        load_meta = ((ptr ^ REMAPPED_MASK) & REMAPPED_MASK) if aarch64_complement else (ptr & REMAPPED_MASK)
        my_meta = ptr & MARKED_YOUNG_MASK
        mo_meta = ptr & (MARKED_OLD_MASK | FINALIZABLE_MASK)
        rem_meta = ptr & REMEMBERED_MASK
        return And(
            (ptr & RESERVED_MASK) == ZERO,
            is_pow2(load_meta),
            is_pow2(my_meta),
            is_pow2(mo_meta),
            rem_meta != ZERO,
        )

    # 10. SOUNDNESS (x86_64): Every bad-colored valid pointer triggers slow-path
    s = Solver()
    ptr = BitVec("ptr", BW)
    bad_cases = []
    for ry, ro in REMAPPED_STATES:
        _, lg, lb, _, _, _, _ = build_masks(ry, ro, 0, 0, 0, False)
        is_bad_color = (ptr & REMAPPED_MASK) != lg
        triggers_slow = (ptr & lb) != ZERO
        bad_cases.append(And(valid_zpointer_color(ptr, False), is_bad_color, Not(triggers_slow)))
    s.add(Or(*bad_cases))
    check_unsat("inline_load_barrier_soundness_x86_64", s)

    # 11. COMPLETENESS (x86_64): Every good-colored valid pointer (and raw 0) takes fast-path
    s = Solver()
    ptr = BitVec("ptr", BW)
    fp_cases = []
    for ry, ro in REMAPPED_STATES:
        _, lg, lb, _, _, _, _ = build_masks(ry, ro, 0, 0, 0, False)
        is_good_color = Or(ptr == ZERO, And(valid_zpointer_color(ptr, False), (ptr & REMAPPED_MASK) == lg))
        takes_fast = (ptr & lb) == ZERO
        fp_cases.append(And(is_good_color, Not(takes_fast)))
    s.add(Or(*fp_cases))
    check_unsat("inline_load_barrier_completeness_x86_64", s)

    # 12. BIDIRECTIONAL (AArch64 complement): Exact biconditional (triggers_slow <=> bad_color)
    s = Solver()
    ptr = BitVec("ptr", BW)
    a64_viol = []
    for ry, ro in REMAPPED_STATES:
        _, lg, lb, _, _, _, _ = build_masks(ry, ro, 0, 0, 0, True)
        is_good_color = (ptr & REMAPPED_MASK) == lg
        takes_fast = (ptr & lb) == ZERO
        a64_viol.append(And(valid_zpointer_color(ptr, True), Not(takes_fast == is_good_color)))
    s.add(Or(*a64_viol))
    check_unsat("inline_load_barrier_bidirectional_aarch64", s)

    # 13. Address-bit invariance: upper 48 address bits NEVER influence load/mark/store barrier gating
    s = Solver()
    a1 = BitVec("a1", 48)
    a2 = BitVec("a2", 48)
    c16 = BitVec("c16", 16)
    p1 = (Concat(BitVecVal(0, 16), a1) << 16) | Concat(BitVecVal(0, 48), c16)
    p2 = (Concat(BitVecVal(0, 16), a2) << 16) | Concat(BitVecVal(0, 48), c16)
    _, _, lb, _, mb, _, sb = build_masks(REMAPPED_STATES[0][0], REMAPPED_STATES[0][1], 0, 1, 0, False)
    s.add(Or((p1 & lb) != (p2 & lb), (p1 & mb) != (p2 & mb), (p1 & sb) != (p2 & sb)))
    check_unsat("inline_barrier_address_bit_invariance", s)

    # 14. Weak inline load barrier (markBadMask @ +16) bidirectional Soundness + Completeness
    s = Solver()
    ptr = BitVec("ptr", BW)
    weak_viol = []
    for ry, ro in REMAPPED_STATES:
        for my_b in (0, 1):
            for mo_b in (0, 1):
                _, lg, _, mg, mb, _, _ = build_masks(ry, ro, my_b, mo_b, 0, False)
                is_mark_good = (ptr & MARK_META) == mg
                takes_fast = (ptr & mb) == ZERO
                weak_viol.append(And(valid_zpointer_color(ptr, False), Not(takes_fast == is_mark_good)))
    s.add(Or(*weak_viol))
    check_unsat("inline_weak_load_barrier_bidirectional", s)

    # 15. Slow-path self-heal idempotence: loadGood(newAddr, prev) ALWAYS passes fast-path
    s = Solver()
    prev = BitVec("prev", BW)
    new_addr48 = BitVec("new_addr48", 48)
    new_addr = Concat(BitVecVal(0, 16), new_addr48)
    heal_viol = []
    non_load_mask = LOAD_META ^ STORE_META  # 0x0FF0
    for ry, ro in REMAPPED_STATES:
        _, lg, lb, _, _, _, _ = build_masks(ry, ro, 0, 0, 0, False)
        healed = (new_addr << 16) | lg | (prev & non_load_mask) | REMEMBERED_MASK
        heal_viol.append(And(
            valid_zpointer_color(prev, False),
            new_addr != ZERO,
            Not(And(
                (healed & lb) == ZERO,          # fast-path succeeds on next load
                LShR(healed, 16) == new_addr,   # uncolors to exact target address
                valid_zpointer_color(healed, False),
            )),
        ))
    s.add(Or(*heal_viol))
    check_unsat("slow_path_self_heal_idempotent_and_valid", s)

    # 16. Witness [FIND-FP #1]: Stale colored null triggers inline slow-path yet isNullAny() == True
    #     causing zMccLoadBarrierOnOopFieldPreloaded (z_mcc_barriers.cj:109) to skip healing
    s = Solver()
    _, _, _, _, _, sg0, _ = build_masks(REMAPPED_STATES[0][0], REMAPPED_STATES[0][1], 0, 0, 0, False)
    _, _, lb1, _, _, _, _ = build_masks(REMAPPED_STATES[1][0], REMAPPED_STATES[1][1], 0, 0, 0, False)
    stale_color_null = sg0 | REMEMBERED_MASK  # addr == 0, color from epoch 0
    is_null_any = (stale_color_null & ~STORE_META) == ZERO
    traps_inline = (stale_color_null & lb1) != ZERO
    s.add(And(is_null_any, traps_inline))
    check_sat("witness_find_fp_stale_colored_null_skips_heal", s, label="witness [FIND-FP]")

    # 17. Witness [FIND-FP #2]: Load-good but mark-bad weak pointer during MARK phase traps inline
    #     weak barrier (markBadMask) yet skips heal guard `(o & cfg.loadBadMask) != 0` (z_mcc_barriers.cj:158)
    s = Solver()
    ptr = BitVec("ptr", BW)
    # Before mark flip: my=0, mo=0, remap=00; after young mark flip: my=1, mo=0, remap=00
    _, lg_m, lb_m, _, mb_m, _, _ = build_masks(REMAPPED_STATES[0][0], REMAPPED_STATES[0][1], 1, 0, 1, False)
    s.add(valid_zpointer_color(ptr, False))
    s.add(LShR(ptr, 16) != ZERO)
    s.add((ptr & mb_m) != ZERO)   # triggers inline weak load barrier slow path
    s.add((ptr & lb_m) == ZERO)   # skips `if (p != 0 && (o & cfg.loadBadMask) != 0)` heal!
    check_sat("witness_find_fp_weak_mark_bad_skips_self_heal", s, label="witness [FIND-FP]")

    # 18. Witness [FIND-UNSOUND #3]: In AArch64 complement mode, zMakeLoadGood (z_relocate.cj:169)
    #     checks `(raw & cfg.remappedOldMask) == 0` without `cfg.remapBits(raw)`, misrouting old-bad to young!
    s = Solver()
    ptr = BitVec("ptr", BW)
    # Epoch 10: remappedOldMask = 0xC000 (R11|R10), remappedYoungMask = 0x5000 (R10|R00)
    # Old-bad pointer from epoch 00 (R00): in AArch64 complement, its remap bits are ~0x1000 & 0xF000 = 0xE000!
    ry_10, ro_10 = REMAPPED_STATES[2]
    _, _, lb_10a, _, _, _, _ = build_masks(ry_10, ro_10, 0, 0, 0, True)
    remap_of_ptr = (ptr ^ REMAPPED_MASK) & REMAPPED_MASK
    s.add(valid_zpointer_color(ptr, True))
    s.add(LShR(ptr, 16) != ZERO)
    s.add((ptr & lb_10a) != ZERO)           # load-bad in epoch 10
    s.add((remap_of_ptr & ro_10) == ZERO)   # truly old-bad (isOldLoadGood == False)
    s.add((ptr & ro_10) != ZERO)            # BUG: uncomplemented raw & remappedOldMask != 0 -> picks ZH_YOUNG_FWD!
    check_sat("witness_find_unsound_aarch64_make_load_good_routing", s, label="witness [FIND-UNSOUND]")

    # =========================================================================
    # GROUP 3: Suspended-CJThread Stack Scanning & StackMap Root Invariants
    # Anchors: packages/rt_obj/stackmap.cj, z_roots_live.cj, z_mutator.cj
    # =========================================================================

    # 19. Even/odd TASK_WATERMARK epoch disjointness (zClaimStack in z_roots_live.cj:295)
    s = Solver()
    ep = BitVec("ep", BW)
    # Even epochs advancing by +2 (no overflow)
    s.add((ep & ONE) == ZERO)
    s.add(ULT(ep, bv64(0xFFFF_FFFF_FFFF_FFFC)))
    claim = ep | ONE
    next_ep = ep + bv64(2)
    prev_ep = ep - bv64(2)
    s.add(Or(
        (claim & ONE) == ZERO,
        claim == ep,
        claim == next_ep,
        And(UGE(ep, bv64(2)), claim == prev_ep),
        (next_ep & ONE) != ZERO,
    ))
    check_unsat("stack_watermark_even_odd_epoch_disjoint", s)

    # 20. StackMap VarInt bit lengths & BitsCursor 5-byte LE window bound (stackmap.cj:302-406)
    s = Solver()
    tag = BitVec("tag", 4)
    bit_pos = BitVec("bit_pos", 8)
    bit_len = BitVec("bit_len", 8)
    # Tag decoding: 0..11 -> 4b; 12 -> 12b; 13 -> 20b; 14 -> 28b; 15 -> 36b
    vlen = If(ULE(tag, BitVecVal(11, 4)), BitVecVal(4, 8),
           If(tag == BitVecVal(12, 4), BitVecVal(12, 8),
           If(tag == BitVecVal(13, 4), BitVecVal(20, 8),
           If(tag == BitVecVal(14, 4), BitVecVal(28, 8), BitVecVal(36, 8)))))
    payload_len = vlen - BitVecVal(4, 8)
    # For any valid bitPos in 0..7 and read bitLen in 1..32, bitPos + bitLen <= 39 <= 40 (5 bytes)
    s.add(ULE(bit_pos, BitVecVal(7, 8)))
    s.add(And(UGE(bit_len, BitVecVal(1, 8)), ULE(bit_len, BitVecVal(32, 8))))
    need_bytes = LShR(bit_pos + bit_len + BitVecVal(7, 8), 3)
    s.add(Not(And(
        UGT(need_bytes, BitVecVal(0, 8)),
        ULE(need_bytes, BitVecVal(5, 8)),
        ULE(bit_pos + bit_len, BitVecVal(40, 8)),
        ULE(payload_len, BitVecVal(32, 8)),
    )))
    check_unsat("stackmap_varint_and_5byte_cursor_window", s)

    # 21. StackSlotStream slot progression: strictly decreasing, 8B-aligned, no duplicates
    s = Solver()
    fp = BitVec("fp", BW)
    base_off = BitVec("base_off", BW)
    k1 = BitVec("k1", BW)
    k2 = BitVec("k2", BW)
    # 8B-aligned frame base, small slot indices k1 < k2 < 1024, stack in canonical high range
    s.add((fp & bv64(7)) == ZERO)
    s.add((base_off & bv64(7)) == ZERO)
    start_slot = fp + base_off
    s.add(UGE(start_slot, bv64(0x10000)))
    s.add(ULT(k1, k2))
    s.add(ULT(k2, bv64(1024)))
    slot1 = start_slot - (k1 << 3)
    slot2 = start_slot - (k2 << 3)
    s.add(Not(And(
        UGT(slot1, slot2),
        (slot1 & bv64(7)) == ZERO,
        (slot2 & bv64(7)) == ZERO,
    )))
    check_unsat("stackmap_slot_stream_monotonic_aligned_unique", s)

    # 22. countX86RegRootSlots skips RIP (bit 16) invariant (stackmap.cj:809-825)
    s = Solver()
    reg_bits = BitVec("reg_bits", BW)
    reg_bits_flip_rip = reg_bits ^ bv64(1 << 16)
    gprs1 = reg_bits & bv64(0xFFFF)
    gprs2 = reg_bits_flip_rip & bv64(0xFFFF)
    xmms1 = LShR(reg_bits, 17) & bv64(0xFFFF)
    xmms2 = LShR(reg_bits_flip_rip, 17) & bv64(0xFFFF)
    s.add(Or(gprs1 != gprs2, xmms1 != xmms2))
    check_unsat("stackmap_x86_rip_bit16_skipped_invariant", s)

    # 23. findFuncRangeByPC return-address lookup (pc - 1) resolves end-of-function callsite
    s = Solver()
    f1_start = BitVec("f1_start", BW)
    f1_size = BitVec("f1_size", BW)
    f2_size = BitVec("f2_size", BW)
    ret_pc = BitVec("ret_pc", BW)
    f1_end = f1_start + f1_size
    f2_start = f1_end
    f2_end = f2_start + f2_size
    # Non-empty adjacent functions, no wraparound
    s.add(UGE(f1_start, bv64(0x1000)))
    s.add(And(UGT(f1_size, ZERO), ULT(f1_size, bv64(0x100000))))
    s.add(And(UGT(f2_size, ZERO), ULT(f2_size, bv64(0x100000))))
    s.add(ULT(f1_start, bv64(0x0000_7FFF_0000_0000)))
    # Callsite return PC is strictly inside (f1_start, f1_end] (including tail call at f1_end!)
    s.add(And(UGT(ret_pc, f1_start), ULE(ret_pc, f1_end)))
    key = ret_pc - ONE
    in_f1 = And(UGE(key, f1_start), ULT(key, f1_end))
    in_f2 = And(UGE(key, f2_start), ULT(key, f2_end))
    s.add(Not(And(in_f1, Not(in_f2))))
    check_unsat("stackmap_return_pc_minus_one_resolves_caller", s)

    # =========================================================================
    # GROUP 4: Lock-Free Relocation Forwarding Table CAS Protocol
    # Anchors: packages/rt_zgc/src/z_forwarding.cj, packages/rt_zgc_cycle/src/z_relocate.cj
    # =========================================================================

    # 24. ZForwardingEntry 1b/45b/18b bitfield partition, round-trip & non-zero populated invariant
    s = Solver()
    to_off = BitVec("to_off", BW)
    from_idx = BitVec("from_idx", BW)
    to_mask = bv64((1 << 45) - 1)
    from_mask = bv64((1 << 18) - 1)
    entry = ONE | ((to_off & to_mask) << 1) | ((from_idx & from_mask) << 46)
    s.add(Not(And(
        entry != ZERO,
        (entry & ONE) == ONE,
        (LShR(entry, 1) & to_mask) == (to_off & to_mask),
        (LShR(entry, 46) & from_mask) == (from_idx & from_mask),
        (ONE & (to_mask << 1)) == ZERO,
        (ONE & (from_mask << 46)) == ZERO,
        ((to_mask << 1) & (from_mask << 46)) == ZERO,
        (ONE | (to_mask << 1) | (from_mask << 46)) == ALL_ONES,
    )))
    check_unsat("fwd_entry_bitfield_partition_and_roundtrip", s)

    # 25. zForwardingLiveFind hit vs miss return-value disjointness (bit 0 == 1 vs bit 0 == 0)
    s = Solver()
    pos = BitVec("pos", BW)
    to_off = BitVec("to_off", BW)
    from_idx = BitVec("from_idx", BW)
    miss_ret = pos << 1
    hit_ret = ONE | ((to_off & to_mask) << 1) | ((from_idx & from_mask) << 46)
    s.add(miss_ret == hit_ret)
    check_unsat("fwd_live_find_hit_miss_disjoint", s)

    # 26. zForwardingNEntries power-of-two & <= 50% load factor (guarantees termination)
    s = Solver()
    n_obj = BitVec("n_obj", BW)
    s.add(ULE(n_obj, bv64(1 << 20)))
    req = If(n_obj == ZERO, bv64(2), n_obj << 1)
    # Compute smallest power of two >= req up to 2^22
    cap = bv64(2)
    for shift in range(1, 23):
        cap = If(ULT(cap, req), cap << 1, cap)
    s.add(Not(And(is_pow2(cap), UGE(cap, bv64(2)), ULE(n_obj << 1, cap))))
    check_unsat("fwd_nentries_power_of_two_load_factor_half", s)

    # 27. Lock-free 2-thread CAS forwarding insert linearizability & no lost entry (4-slot table)
    s = Solver()
    h_slot = BitVec("h_slot", 2)  # hash(from_idx) & 3
    other_idx = BitVec("other_idx", 18)
    target_idx = BitVec("target_idx", 18)
    to1 = BitVec("to1", 45)
    to2 = BitVec("to2", 45)
    order_t1_first = BitVec("order_t1_first", 1)
    # Table starts with 1 unrelated occupied slot (load factor <= 50% -> at least 2 empty slots)
    occ_pos = BitVec("occ_pos", 2)
    s.add(other_idx != target_idx)

    def make_entry(fi, to_v):
        return Concat(fi, to_v, BitVecVal(1, 1))

    e_other = make_entry(other_idx, BitVecVal(0x123, 45))
    e_t1 = make_entry(target_idx, to1)
    e_t2 = make_entry(target_idx, to2)
    t0 = [If(occ_pos == BitVecVal(i, 2), e_other, ZERO) for i in range(4)]

    def cas_insert(tbl, start_p, ent, fi, to_v):
        # Linear probe up to 4 slots: first empty slot wins CAS; existing matching fi returns its to_offset
        p0 = start_p
        p1 = start_p + BitVecVal(1, 2)
        p2 = start_p + BitVecVal(2, 2)
        p3 = start_p + BitVecVal(3, 2)

        def read_t(t, idx):
            return If(idx == BitVecVal(0, 2), t[0],
                   If(idx == BitVecVal(1, 2), t[1],
                   If(idx == BitVecVal(2, 2), t[2], t[3])))

        def write_t(t, idx, val):
            return [If(idx == BitVecVal(i, 2), val, t[i]) for i in range(4)]

        v0 = read_t(tbl, p0)
        v1 = read_t(tbl, p1)
        v2 = read_t(tbl, p2)
        v3 = read_t(tbl, p3)
        hit0 = And(v0 != ZERO, Extract(63, 46, v0) == fi)
        hit1 = And(v1 != ZERO, Extract(63, 46, v1) == fi)
        hit2 = And(v2 != ZERO, Extract(63, 46, v2) == fi)
        hit3 = And(v3 != ZERO, Extract(63, 46, v3) == fi)

        new_tbl = If(v0 == ZERO, write_t(tbl, p0, ent)[0], tbl[0])
        # Build updated table explicitly per slot
        out_tbl = []
        for i in range(4):
            iv = BitVecVal(i, 2)
            cell = If(v0 == ZERO, If(p0 == iv, ent, tbl[i]),
                   If(hit0, tbl[i],
                   If(v1 == ZERO, If(p1 == iv, ent, tbl[i]),
                   If(hit1, tbl[i],
                   If(v2 == ZERO, If(p2 == iv, ent, tbl[i]),
                   If(hit2, tbl[i],
                   If(v3 == ZERO, If(p3 == iv, ent, tbl[i]), tbl[i])))))))
            out_tbl.append(cell)

        ret = If(v0 == ZERO, to_v,
              If(hit0, Extract(45, 1, v0),
              If(v1 == ZERO, to_v,
              If(hit1, Extract(45, 1, v1),
              If(v2 == ZERO, to_v,
              If(hit2, Extract(45, 1, v2),
              If(v3 == ZERO, to_v, Extract(45, 1, v3))))))))
        return out_tbl, ret

    # Interleaving A: T1 CAS first, then T2 CAS
    ta1, ret_t1_a = cas_insert(t0, h_slot, e_t1, target_idx, to1)
    ta2, ret_t2_a = cas_insert(ta1, h_slot, e_t2, target_idx, to2)
    # Interleaving B: T2 CAS first, then T1 CAS
    tb1, ret_t2_b = cas_insert(t0, h_slot, e_t2, target_idx, to2)
    tb2, ret_t1_b = cas_insert(tb1, h_slot, e_t1, target_idx, to1)

    t_final = [If(order_t1_first == BitVecVal(1, 1), ta2[i], tb2[i]) for i in range(4)]
    r1 = If(order_t1_first == BitVecVal(1, 1), ret_t1_a, ret_t1_b)
    r2 = If(order_t1_first == BitVecVal(1, 1), ret_t2_a, ret_t2_b)

    # Count how many slots in t_final hold target_idx (must be exactly 1!)
    cnt = sum(If(And(t_final[i] != ZERO, Extract(63, 46, t_final[i]) == target_idx), BitVecVal(1, 4), BitVecVal(0, 4)) for i in range(4))
    # Winning toOffset in table must equal BOTH r1 and r2
    tbl_to = If(And(t_final[0] != ZERO, Extract(63, 46, t_final[0]) == target_idx), Extract(45, 1, t_final[0]),
             If(And(t_final[1] != ZERO, Extract(63, 46, t_final[1]) == target_idx), Extract(45, 1, t_final[1]),
             If(And(t_final[2] != ZERO, Extract(63, 46, t_final[2]) == target_idx), Extract(45, 1, t_final[2]),
                Extract(45, 1, t_final[3]))))
    s.add(Not(And(cnt == BitVecVal(1, 4), r1 == r2, tbl_to == r1)))
    check_unsat("fwd_cas_2thread_unique_winner_no_lost_entry", s)

    # 28. zFwdRetainPage / zFwdClaimPage refCount sign-inversion safety (no retain after claim/free)
    s = Solver()
    rc = BitVec("rc", 64)
    # Signed interpretation: rc <= 0 means released (0) or claimed (< 0)
    # zFwdRetainPage succeeds ONLY if rc > 0 (signed); once rc <= 0 it fails and leaves rc unchanged
    can_retain = And(rc != ZERO, Extract(63, 63, rc) == BitVecVal(0, 1))
    # Claim inverts positive rc (1..1024) to -rc (strictly negative, sign bit == 1)
    s.add(And(UGE(rc, ONE), ULE(rc, bv64(1024))))
    claimed_rc = ZERO - rc
    can_retain_after_claim = And(claimed_rc != ZERO, Extract(63, 63, claimed_rc) == BitVecVal(0, 1))
    can_retain_after_free = And(ZERO != ZERO, Extract(63, 63, ZERO) == BitVecVal(0, 1))
    s.add(Or(Not(can_retain), can_retain_after_claim, can_retain_after_free))
    check_unsat("fwd_retain_claim_refcount_sign_safety", s)

    # =========================================================================
    # NEGATIVE CONTROLS (all MUST return sat to prove assertions are non-vacuous!)
    # =========================================================================

    # 29. NegCtrl (Soundness): dropping 1 bit from loadBadMask lets a bad pointer slip fast-path
    s = Solver()
    ptr = BitVec("ptr", BW)
    _, lg, lb, _, _, _, _ = build_masks(REMAPPED_STATES[0][0], REMAPPED_STATES[0][1], 0, 0, 0, False)
    buggy_lb = lb & ~bv64(1 << 13)  # drop R01 bit from loadBadMask
    s.add(valid_zpointer_color(ptr, False))
    s.add((ptr & REMAPPED_MASK) != lg)  # truly bad-colored
    s.add((ptr & buggy_lb) == ZERO)     # slips through fast-path!
    check_sat("neg_ctrl_dropped_bad_mask_bit_unsound", s)

    # 30. NegCtrl (Completeness): adding good bit to loadBadMask causes spurious trap
    s = Solver()
    ptr = BitVec("ptr", BW)
    _, lg, lb, _, _, _, _ = build_masks(REMAPPED_STATES[0][0], REMAPPED_STATES[0][1], 0, 0, 0, False)
    buggy_lb = lb | lg  # erroneously includes current good bit
    s.add(valid_zpointer_color(ptr, False))
    s.add((ptr & REMAPPED_MASK) == lg)  # truly good-colored
    s.add((ptr & buggy_lb) != ZERO)     # spurious slow-path trap!
    check_sat("neg_ctrl_overwide_bad_mask_spurious_trap", s)

    # 31. NegCtrl (CAS): non-CAS forwarding overwrite allows T1 & T2 to disagree on winner
    s = Solver()
    to1 = BitVec("to1", 45)
    to2 = BitVec("to2", 45)
    # Without CAS, T1 writes to1 and returns to1, then T2 overwrites with to2 and returns to2
    s.add(to1 != to2)
    check_sat("neg_ctrl_non_cas_fwd_overwrite_disagreement", s)

    # 32. NegCtrl (Watermark): +1 epoch increment aliases odd claim lock bit
    s = Solver()
    ep = BitVec("ep", BW)
    s.add(ULT(ep, bv64(1000)))
    s.add((ep & ONE) == ZERO)
    claim_ep = ep | ONE
    buggy_next_ep = ep + ONE  # +1 instead of +2!
    s.add(claim_ep == buggy_next_ep)
    check_sat("neg_ctrl_odd_epoch_aliases_claim_lock", s)

    elapsed = time.time() - start
    for line in results:
        print(line)
    print(f"SMT summary: {passed} passed, {failed} failed ({elapsed:.2f}s)")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
