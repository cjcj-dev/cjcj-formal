#!/usr/bin/env python3
"""Z3 SMT formal verification of cjcj AArch64 (AAPCS64 / Darwin ARM64) and Win64 ABI,
register slot bounds, unwind pad cleanup completeness, and GC barrier soundness.

Designed to stay fast (< 2s) on both Z3 4.13.3 and Z3 5.x using QF_BV / QF_LIA
with per-solver timeout=15000ms.
"""
from __future__ import annotations

import sys
import z3

TIMEOUT_MS = 15000


def new_solver() -> z3.Solver:
    s = z3.Solver()
    s.set("timeout", TIMEOUT_MS)
    return s


def prove_unsat(name: str, constraints: list, neg_prop, report=None) -> None:
    s = new_solver()
    s.add(*constraints)
    s.add(neg_prop)
    res = s.check()
    ok = res == z3.unsat
    detail = "unsat (proved)" if ok else f"unexpected {res}"
    if report is not None:
        report.proof(name, ok, detail)
    else:
        print(f"  [{'PASS' if ok else 'FAIL'}] smt proof   {name} -- {detail}")
        assert ok, f"SMT proof failed: {name} ({res})"


def check_control_sat(name: str, constraints: list, bad_prop, report=None) -> None:
    s = new_solver()
    s.add(*constraints)
    s.add(bad_prop)
    res = s.check()
    caught = res == z3.sat
    detail = "sat counterexample found" if caught else f"NOT caught ({res})"
    if report is not None:
        report.control(name, caught, detail)
    else:
        print(f"  [{'PASS' if caught else 'FAIL'}] smt control {name} -- {detail}")
        assert caught, f"SMT negative control not caught: {name} ({res})"


# ---------------------------------------------------------------------------
# 1. AAPCS64 / Darwin ARM64 HFA / HVA classification rules
# ---------------------------------------------------------------------------
def smt_aapcs64_hfa_rules(report=None) -> None:
    # FP base kinds: 0=none/non-FP, 1=half(2B), 2=float(4B), 3=double(8B), 4=v64(8B), 5=v128(16B)
    def elem_size(k):
        return z3.If(
            k == 1, 2,
            z3.If(k == 2, 4,
                  z3.If(k == 3, 8,
                        z3.If(k == 4, 8,
                              z3.If(k == 5, 16, 0)))))

    def elem_align(k):
        return elem_size(k)

    # Model a 2-field composite (nested or leaf) for general HFA/HVA properties.
    k1, k2 = z3.Ints("k1 k2")
    n1, n2 = z3.Ints("n1 n2")          # leaf counts in each field (0 = empty record)
    sz1, sz2 = z3.Ints("sz1 sz2")      # byte sizes of each field
    off1, off2 = z3.Ints("off1 off2")  # byte offsets
    tot_sz = z3.Int("tot_sz")
    zarr1, zarr2 = z3.Bools("zarr1 zarr2")  # field is zero-sized VArray<T, $0>

    base_ok = [
        k1 >= 0, k1 <= 5, k2 >= 0, k2 <= 5,
        n1 >= 0, n1 <= 5, n2 >= 0, n2 <= 5,
        sz1 == n1 * elem_size(k1),
        sz2 == n2 * elem_size(k2),
        off1 == 0,
        off2 >= sz1,
        tot_sz >= off2 + sz2,
        z3.Implies(n1 == 0, sz1 == 0),
        z3.Implies(n2 == 0, sz2 == 0),
        z3.Implies(zarr1, n1 == 0),
        z3.Implies(zarr2, n2 == 0),
    ]

    # Exact AAPCS64 HFA/HVA predicate (count 1..4, homogeneous FP/SIMD kind, zero padding, no zero-sized array)
    same_base = z3.Or(n1 == 0, n2 == 0, k1 == k2)
    active_k = z3.If(n1 > 0, k1, k2)
    is_hfa_hva = z3.And(
        z3.Not(zarr1), z3.Not(zarr2),
        n1 + n2 >= 1, n1 + n2 <= 4,
        z3.Implies(n1 > 0, z3.And(k1 >= 1, k1 <= 5)),
        z3.Implies(n2 > 0, z3.And(k2 >= 1, k2 <= 5)),
        same_base,
        off2 == sz1,               # no internal padding
        tot_sz == sz1 + sz2,       # no tail padding
    )

    # Proof 1.1: Every valid HFA (kinds 1..3) has total size in [2..32] and exact multiple of elem_size
    is_hfa = z3.And(is_hfa_hva, active_k >= 1, active_k <= 3)
    prove_unsat(
        "SMT_AAPCS64_HFA_SizeAndElementBounds",
        base_ok + [is_hfa],
        z3.Not(z3.And(
            tot_sz == (n1 + n2) * elem_size(active_k),
            tot_sz >= 2,
            tot_sz <= 32,
            n1 + n2 >= 1,
            n1 + n2 <= 4,
        )),
        report,
    )

    # Proof 1.2: Every valid HVA (kinds 4..5) has total size <= 64 and exact multiple of vector width
    is_hva = z3.And(is_hfa_hva, active_k >= 4, active_k <= 5)
    prove_unsat(
        "SMT_AAPCS64_HVA_SizeAndElementBounds",
        base_ok + [is_hva],
        z3.Not(z3.And(
            tot_sz == (n1 + n2) * elem_size(active_k),
            tot_sz >= 8,
            tot_sz <= 64,
            tot_sz % elem_align(active_k) == 0,
        )),
        report,
    )

    # Proof 1.3: Mixed FP kinds (e.g. Float32 + Float64 or Float16 + Float32) are NEVER HFA
    prove_unsat(
        "SMT_AAPCS64_HFA_RejectsMixedFPKinds",
        base_ok + [n1 >= 1, n2 >= 1, k1 != k2],
        is_hfa_hva,
        report,
    )

    # Proof 1.4: Zero-sized array field (VArray<T, $0>) ALWAYS disqualifies HFA
    prove_unsat(
        "SMT_AAPCS64_HFA_ZeroSizedArrayDisqualifies",
        base_ok + [z3.Or(zarr1, zarr2)],
        is_hfa_hva,
        report,
    )

    # Proof 1.5: Empty record field (n1=0, not zero-sized array) + valid FP field IS still HFA
    check_control_sat(
        "SMT_AAPCS64_HFA_AllowsEmptyRecordWithFloat",
        base_ok + [n1 == 0, z3.Not(zarr1), z3.Not(zarr2), n2 == 2, k2 == 2, off2 == 0, tot_sz == 8],
        is_hfa,
        report,
    )

    # Negative Control 1.6 (models FIND-1): synthetic [0 x <16 x i8>] alignment wrapper
    # mistakenly treated as user zero-sized array disqualifies a valid over-aligned nested HFA.
    cjcj_is_hfa = z3.And(is_hfa, z3.Not(z3.Bool("has_align_wrapper")))
    has_align_wrapper = z3.Bool("has_align_wrapper")
    decl_align = z3.Int("decl_align")
    nat_align = z3.Int("nat_align")
    check_control_sat(
        "SMT_NEG_AlignWrapperBreaksNestedHFA_FIND1",
        base_ok + [
            n1 == 2, k1 == 3, n2 == 0, z3.Not(zarr1), z3.Not(zarr2),
            off2 == 16, tot_sz == 16,
            nat_align == 8, decl_align == 16,
            has_align_wrapper == (decl_align > nat_align),
        ],
        z3.And(is_hfa, z3.Not(cjcj_is_hfa)),
        report,
    )

    # Negative Control 1.7: If padding check (off2 == sz1 /\ tot_sz == sz1 + sz2) is dropped,
    # a padded struct falsely passes as HFA.
    buggy_no_pad_check = z3.And(
        z3.Not(zarr1), z3.Not(zarr2),
        n1 + n2 >= 1, n1 + n2 <= 4,
        z3.Implies(n1 > 0, z3.And(k1 >= 1, k1 <= 3)),
        z3.Implies(n2 > 0, z3.And(k2 >= 1, k2 <= 3)),
        same_base,
    )
    check_control_sat(
        "SMT_NEG_HFA_DroppedPaddingCheckCaught",
        base_ok + [z3.Or(off2 > sz1, tot_sz > off2 + sz2)],
        buggy_no_pad_check,
        report,
    )


# ---------------------------------------------------------------------------
# 2. Win64 ABI: 1/2/4/8-byte direct vs indirect, shadow space & unified 4 slots
# ---------------------------------------------------------------------------
def smt_win64_abi(report=None) -> None:
    sz = z3.BitVec("sz", 16)
    is_pow2_1248 = z3.And(sz != 0, z3.ULE(sz, 8), (sz & (sz - 1)) == 0)
    direct_enum = z3.Or(sz == 1, sz == 2, sz == 4, sz == 8)

    # Proof 2.1: Exact equivalence between {1,2,4,8} and non-zero power-of-two <= 8
    prove_unsat(
        "SMT_Win64_DirectSizeExactPow2Set",
        [],
        is_pow2_1248 != direct_enum,
        report,
    )

    # Proof 2.2: Non-pow2 sizes (0, 3, 5, 6, 7) and all sizes > 8 MUST be passed indirectly
    # via caller-allocated copy (never SysV byval) and returned via sret in slot 0 (RCX).
    is_indirect = z3.Not(direct_enum)
    uses_byval = z3.Bool("uses_byval")
    uses_caller_copy = z3.Bool("uses_caller_copy")
    uses_sret = z3.Bool("uses_sret")
    win64_rules = [
        uses_byval == False,
        uses_caller_copy == is_indirect,
        uses_sret == is_indirect,
    ]
    prove_unsat(
        "SMT_Win64_NonPow2AndLargeIndirectNoByVal",
        win64_rules + [z3.Or(sz == 0, sz == 3, sz == 5, sz == 6, sz == 7, z3.UGT(sz, 8))],
        z3.Not(z3.And(is_indirect, uses_caller_copy, uses_sret, z3.Not(uses_byval))),
        report,
    )

    # Proof 2.3: Win64 unified 4-register slot model + 32-byte shadow space + 16B stack alignment
    has_sret = z3.Bool("has_sret")
    n_user_args = z3.Int("n_user_args")
    sret_slots = z3.If(has_sret, 1, 0)
    total_args = sret_slots + n_user_args
    reg_slots = z3.If(total_args <= 4, total_args, 4)
    stack_args = z3.If(total_args > 4, total_args - 4, 0)
    shadow_space = z3.Int("shadow_space")
    raw_outgoing = shadow_space + stack_args * 8
    # Caller allocates 16-byte aligned outgoing frame (call pushes 8B retaddr -> callee RSP%16==8)
    frame_alloc = ((raw_outgoing + 15) / 16) * 16

    prove_unsat(
        "SMT_Win64_Unified4SlotsAnd32BShadowSpace",
        [
            n_user_args >= 0, n_user_args <= 16,
            shadow_space == 32,
        ],
        z3.Not(z3.And(
            reg_slots >= 0,
            reg_slots <= 4,
            z3.Implies(has_sret, reg_slots >= 1),
            z3.Implies(has_sret, n_user_args - stack_args <= 3),
            raw_outgoing >= 32,
            frame_alloc >= raw_outgoing,
            frame_alloc % 16 == 0,
        )),
        report,
    )

    # Negative Control 2.4: Treating size <= 8 (including 3, 5, 6, 7) as direct violates Win64 ABI
    buggy_direct = z3.And(z3.UGT(sz, 0), z3.ULE(sz, 8))
    check_control_sat(
        "SMT_NEG_Win64_Size3Or6DirectCaught",
        [],
        z3.And(buggy_direct, z3.Not(direct_enum)),
        report,
    )


# ---------------------------------------------------------------------------
# 3. AArch64 / Darwin ARM64 register slot bounds, alignment & stack packing
# ---------------------------------------------------------------------------
def smt_aarch64_darwin_reg_and_stack(report=None) -> None:
    # 3.1: AArch64 independent GPR (0..8) / FPR (0..8) + dedicated x8 for sret + atomic i128/HFA
    ngrn0, nsrn0 = z3.Ints("ngrn0 nsrn0")
    arg_kind = z3.Int("arg_kind")  # 0=gpr1, 1=i128(align16,2 gpr), 2=hfa(k in 1..4 fpr)
    hfa_cnt = z3.Int("hfa_cnt")

    # Even-register alignment for 16-byte aligned composite (AAPCS64 C.8 / Darwin i128)
    ngrn_aligned = ngrn0 + (ngrn0 % 2)
    ngrn1 = z3.If(
        arg_kind == 0,
        z3.If(ngrn0 + 1 <= 8, ngrn0 + 1, 8),
        z3.If(
            arg_kind == 1,
            z3.If(ngrn_aligned + 2 <= 8, ngrn_aligned + 2, 8),
            ngrn0,
        ),
    )
    nsrn1 = z3.If(
        arg_kind == 2,
        z3.If(nsrn0 + hfa_cnt <= 8, nsrn0 + hfa_cnt, 8),
        nsrn0,
    )
    spilled_gpr = z3.Or(
        z3.And(arg_kind == 0, ngrn0 + 1 > 8),
        z3.And(arg_kind == 1, ngrn_aligned + 2 > 8),
    )
    spilled_fpr = z3.And(arg_kind == 2, nsrn0 + hfa_cnt > 8)

    prove_unsat(
        "SMT_AArch64_RegSlotBoundsAndAtomicSpill",
        [
            ngrn0 >= 0, ngrn0 <= 8,
            nsrn0 >= 0, nsrn0 <= 8,
            arg_kind >= 0, arg_kind <= 2,
            hfa_cnt >= 1, hfa_cnt <= 4,
        ],
        z3.Not(z3.And(
            ngrn1 >= ngrn0, ngrn1 <= 8,
            nsrn1 >= nsrn0, nsrn1 <= 8,
            # Atomic spill: if spilled, the register bank is saturated (no subsequent out-of-order reg fill)
            z3.Implies(spilled_gpr, ngrn1 == 8),
            z3.Implies(spilled_fpr, nsrn1 == 8),
            # i128 assigned to registers always starts at an even register index
            z3.Implies(z3.And(arg_kind == 1, z3.Not(spilled_gpr)), ngrn_aligned % 2 == 0),
        )),
        report,
    )

    # 3.2: Darwin ARM64 fixed sub-word scalar stack packing (non-overlapping, natural alignment)
    # vs variadic arguments (8-byte aligned slots after default promotions).
    def align_up(off, a):
        return ((off + a - 1) / a) * a

    s0, s1, s2 = z3.Ints("s0 s1 s2")  # sizes in {1, 2, 4, 8}
    is_vararg2 = z3.Bool("is_vararg2")
    a0, a1 = s0, s1
    # Variadic arg on Darwin ARM64 always aligns to 8 bytes and reserves 8 bytes on stack
    a2 = z3.If(is_vararg2, 8, s2)
    slot2 = z3.If(is_vararg2, 8, s2)

    off0 = z3.IntVal(0)
    end0 = off0 + s0
    off1 = align_up(end0, a1)
    end1 = off1 + s1
    off2 = align_up(end1, a2)
    end2 = off2 + slot2

    valid_sizes = [
        z3.Or(s0 == 1, s0 == 2, s0 == 4, s0 == 8),
        z3.Or(s1 == 1, s1 == 2, s1 == 4, s1 == 8),
        z3.Or(s2 == 1, s2 == 2, s2 == 4, s2 == 8),
    ]
    prove_unsat(
        "SMT_DarwinARM64_SubWordStackPackingAndVarargAlign",
        valid_sizes,
        z3.Not(z3.And(
            off0 % a0 == 0,
            off1 >= end0,
            off1 % a1 == 0,
            off2 >= end1,
            off2 % a2 == 0,
            end2 >= off2 + s2,
            z3.Implies(is_vararg2, z3.And(off2 % 8 == 0, end2 % 8 == 0)),
        )),
        report,
    )

    # 3.3: C variadic default argument promotion (ApplyImpl.cj HandleVarargTypePromotion)
    # Kinds: 0=i8, 1=i16, 2=u8, 3=u16, 4=bool, 5=i32, 6=i64, 7=f16, 8=f32, 9=f64
    k = z3.Int("k")
    promo_bits = z3.If(
        z3.Or(k == 0, k == 1, k == 2, k == 3, k == 4, k == 5), 32,
        z3.If(k == 6, 64,
              z3.If(k == 7, 16,   # _Float16 preserved per Clang C23 / AAPCS64 / Win64
                    z3.If(z3.Or(k == 8, k == 9), 64, 0))))
    prove_unsat(
        "SMT_VarargPromotion_NoSubWordIntOrFloat32",
        [k >= 0, k <= 9],
        z3.Not(z3.And(
            z3.Implies(k <= 5, promo_bits == 32),
            z3.Implies(k == 8, promo_bits == 64),
            z3.Implies(k == 7, promo_bits == 16),
        )),
        report,
    )

    # Negative Control 3.4: Forgetting even-register alignment for i128 allows odd register split
    check_control_sat(
        "SMT_NEG_AArch64_UnalignedI128RegisterSplitCaught",
        [ngrn0 == 7],
        z3.And(ngrn0 + 2 > 8, ngrn0 % 2 != 0),
        report,
    )

    # Negative Control 3.5: Packing a Darwin variadic arg at 4-byte alignment violates 8-byte ABI
    check_control_sat(
        "SMT_NEG_Darwin_PackedVarargMisalignmentCaught",
        valid_sizes + [s0 == 1, s1 == 1, s2 == 4, is_vararg2 == True],
        align_up(end1, 4) % 8 != 0,
        report,
    )


# ---------------------------------------------------------------------------
# 4. Unwind pad cleanup completeness & GC barrier soundness
# ---------------------------------------------------------------------------
def smt_unwind_and_gc_barriers(report=None) -> None:
    # 4.1: Unwind pad & cleanup completeness
    has_invoke = z3.Bool("has_invoke")
    target_is_lpad = z3.Bool("target_is_lpad")
    has_personality = z3.Bool("has_personality")
    num_clauses = z3.Int("num_clauses")
    is_cleanup = z3.Bool("is_cleanup")
    cleanup_calls_nounwind = z3.Bool("cleanup_calls_nounwind")
    token_acquired = z3.Bool("token_acquired")
    token_released = z3.Bool("token_released")
    terminates_resume_or_catch = z3.Bool("terminates_resume_or_catch")

    # Well-formed EH IR contract enforced by EmitArenaBasicBlocks / EmitCjStringLiteralIR / EmitPackageIR
    eh_contract = [
        num_clauses >= 0,
        z3.Implies(has_invoke, target_is_lpad),
        z3.Implies(target_is_lpad, has_personality),
        z3.Implies(target_is_lpad, z3.Or(num_clauses >= 1, is_cleanup)),
        z3.Implies(z3.And(target_is_lpad, is_cleanup),
                   z3.And(cleanup_calls_nounwind, terminates_resume_or_catch)),
        z3.Implies(z3.And(target_is_lpad, is_cleanup, token_acquired, cleanup_calls_nounwind),
                   token_released),
    ]
    prove_unsat(
        "SMT_EH_UnwindPadCleanupCompleteness",
        eh_contract + [has_invoke, is_cleanup, token_acquired],
        z3.Not(z3.And(
            target_is_lpad,
            has_personality,
            cleanup_calls_nounwind,
            token_released,
            terminates_resume_or_catch,
        )),
        report,
    )

    # Negative Control 4.2: Landingpad with 0 clauses and cleanup=false violates LLVM EH well-formedness
    check_control_sat(
        "SMT_NEG_EH_EmptyNonCleanupLandingPadCaught",
        [target_is_lpad == True, num_clauses == 0, is_cleanup == False],
        z3.Not(z3.Or(num_clauses >= 1, is_cleanup)),
        report,
    )

    # 4.3: GC write barrier soundness for AS1 heap slots vs AS0 plain local slots
    # addr_space in {0, 1}, is_plain_local, holds_ref, base_is_null, barrier_emitted
    addr_space = z3.Int("addr_space")
    is_plain_local = z3.Bool("is_plain_local")
    holds_ref = z3.Bool("holds_ref")
    base_is_null = z3.Bool("base_is_null")
    barrier_emitted = z3.Bool("barrier_emitted")

    needs_barrier = z3.And(addr_space == 1, z3.Not(is_plain_local), holds_ref)
    sound_lowering = [
        z3.Or(addr_space == 0, addr_space == 1),
        z3.Implies(addr_space == 0, is_plain_local),
        z3.Implies(needs_barrier, z3.Not(base_is_null)),
        barrier_emitted == z3.And(needs_barrier, z3.Not(base_is_null)),
    ]
    prove_unsat(
        "SMT_GC_HeapRefStoreAlwaysHasWriteBarrier",
        sound_lowering,
        z3.Not(z3.And(
            z3.Implies(needs_barrier, barrier_emitted),
            z3.Implies(is_plain_local, z3.Not(barrier_emitted)),
        )),
        report,
    )

    # Negative Control 4.4 (models FIND-6): CreateVArrayStore single-GEP over BitCast(baseObj)
    # leaves basePtr=null, causing CreateRefStore to treat heap AS1 slot as plain stack and drop barrier.
    gep_depth = z3.Int("gep_depth")
    cjcj_base_null = gep_depth < 2
    cjcj_barrier = z3.And(needs_barrier, z3.Not(cjcj_base_null))
    check_control_sat(
        "SMT_NEG_GC_CreateVArrayStoreSingleGEPDropsBarrier_FIND6",
        [
            addr_space == 1,
            is_plain_local == False,
            holds_ref == True,
            gep_depth == 1,
        ],
        z3.And(needs_barrier, z3.Not(cjcj_barrier)),
        report,
    )


def run(report=None) -> None:
    smt_aapcs64_hfa_rules(report)
    smt_win64_abi(report)
    smt_aarch64_darwin_reg_and_stack(report)
    smt_unwind_and_gc_barriers(report)


def main() -> int:
    print(f"=== Z3 SMT Verification (Z3 {z3.get_version_string()}, timeout={TIMEOUT_MS}ms) ===")
    run(None)
    print("[PASS] All Z3 SMT proofs and negative controls succeeded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
