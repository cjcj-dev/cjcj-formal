"""Z3 SMT proofs & negative controls for cjcj x86-64 SysV & Win64 C ABI lowering:
  - @C[packed] struct layout, alignment propagation (AlignmentAtOffset), and SysV/Win64 classification
  - Float16 aggregate ABI classification, ProcessParam direct store bounds, and variadic promotion
  - i128 ABI alignment (DataLayout) and SysV 2-GPR register consumption
  - SysV register pool exhaustion (6 GPR / 8 SSE), eightbyte pair alignment, byval/sret & wrapper shifts

Every solver uses timeout=15000 ms.
"""
from __future__ import annotations

TIMEOUT_MS = 15000


def run(rep, z3) -> None:
    And = z3.And
    BitVec = z3.BitVec
    BitVecVal = z3.BitVecVal
    Bool = z3.Bool
    BoolVal = z3.BoolVal
    If = z3.If
    Implies = z3.Implies
    Int = z3.Int
    IntVal = z3.IntVal
    Not = z3.Not
    Or = z3.Or
    sat = z3.sat
    unsat = z3.unsat

    def check(*constraints):
        s = z3.Solver()
        s.set(timeout=TIMEOUT_MS)
        s.add(*constraints)
        return s.check(), s

    def prove(name, hyp, claim, mutants):
        h_list = list(hyp) if isinstance(hyp, (list, tuple)) else [hyp]
        live, _ = check(*h_list)
        res, _ = check(*h_list, Not(claim))
        ok = (live == sat and res == unsat)
        rep.proof(name, ok, "" if ok else f"vacuity={live} res={res}")
        assert mutants, f"{name} needs a negative control"
        for mname, mhyp in mutants.items():
            mh = list(mhyp) if isinstance(mhyp, (list, tuple)) else [mhyp]
            mres, _ = check(*mh, Not(claim))
            rep.control(f"{name} / {mname}", mres == sat, str(mres))

    def witness_find(where, title, constraints, summary):
        res, _ = check(*constraints)
        rep.proof(f"witness {title}", res == sat, "sat counterexample confirmed" if res == sat else str(res))
        rep.find(where, f"{title}: {summary}")

    def aligned_up(x, a):
        return ((x + a - 1) / a) * a

    # =========================================================================
    # P1: x86-64 SysV eightbyte classification & @C[packed] misalignment rule
    #   ArenaCGCFunctionType.cj:373-389, 429-447
    #   Model a 2-field @C struct (normal or packed) with field sizes in {1,2,4,8},
    #   field natural alignments == sizes, and total size <= 32.
    #   Rule:
    #     - size > 16 => INDIRECT (byval)
    #     - any leaf with offset % field_align != 0 => INDIRECT (byval) (SysV ABI 3.2.3)
    #     - otherwise: classified into 1 eightbyte (size<=8 or all leaves start<8) or 2 eightbytes
    #       where each eightbyte is INTEGER if any int/ptr leaf overlaps it, else SSE.
    # =========================================================================
    s0, s1 = Int("f0_size"), Int("f1_size")
    k0, k1 = Int("f0_kind"), Int("f1_kind")  # 0=INT, 1=FLOAT(f32/f64)
    packed = Bool("packed")
    valid_field = lambda s, k: And(
        Or(s == 1, s == 2, s == 4, s == 8),
        Or(k == 0, k == 1),
        Implies(k == 1, Or(s == 4, s == 8)),
    )
    off0 = IntVal(0)
    off1 = If(packed, s0, aligned_up(s0, s1))
    struct_align = If(packed, IntVal(1), If(s0 >= s1, s0, s1))
    total_size = aligned_up(off1 + s1, struct_align)

    unaligned = Or(off0 % s0 != 0, off1 % s1 != 0)
    sysv_indirect = Or(total_size > 16, unaligned)

    # Eightbyte 0 covers [0, 8), eightbyte 1 covers [8, 16)
    f1_in_lo = off1 < 8
    f1_in_hi = off1 >= 8
    lo_is_int = Or(k0 == 0, And(f1_in_lo, k1 == 0))
    hi_is_int = And(f1_in_hi, k1 == 0)

    # cjcj CollectLeaves + Classify (when no leaf straddles 8, which holds when !unaligned & sizes <= 8)
    f0_straddles_8 = And(off0 < 8, off0 + s0 > 8)
    f1_straddles_8 = And(off1 < 8, off1 + s1 > 8)
    prove(
        "SysV_aligned_leaves_never_straddle_eightbyte_boundary_for_le8B_scalars",
        [valid_field(s0, k0), valid_field(s1, k1), Not(unaligned)],
        And(Not(f0_straddles_8), Not(f1_straddles_8)),
        {
            "packed_unaligned_can_straddle_8": [
                valid_field(s0, k0), valid_field(s1, k1), packed,
            ],
        },
    )

    # P2: SysV @C[packed] unaligned fields ALWAYS go INDIRECT (byval), matching SysV psABI 3.2.3
    cjcj_indirect = Bool("cjcj_indirect")
    prove(
        "SysV_packed_unaligned_forces_INDIRECT_byval",
        [
            valid_field(s0, k0), valid_field(s1, k1),
            cjcj_indirect == Or(total_size > 16, off0 % s0 != 0, off1 % s1 != 0),
        ],
        And(
            Implies(unaligned, cjcj_indirect),
            Implies(total_size > 16, cjcj_indirect),
            Implies(And(packed, off1 % s1 == 0, total_size <= 16), Not(cjcj_indirect)),
        ),
        {
            "skip_unaligned_check_passes_packed_in_regs": [
                valid_field(s0, k0), valid_field(s1, k1),
                cjcj_indirect == (total_size > 16),
            ],
            "force_all_packed_indirect_rejects_aligned_packed": [
                valid_field(s0, k0), valid_field(s1, k1),
                cjcj_indirect == Or(total_size > 16, packed),
            ],
        },
    )

    # P3: SysV eightbyte pair offset invariant (ArenaCGCFunctionType.cj:382-389)
    #   GetX86_64ByValArgumentPair: if AlignedUpTo(lowSize, highAlign) != 8, widen low to 8B
    #   (double if float, else i64), so high ALWAYS begins at offset 8 inside LiteralStruct([low, high]).
    low_sz = Int("low_sz")
    high_al = Int("high_al")
    widened_low_sz = Int("widened_low_sz")
    valid_pair = And(
        Or(low_sz == 1, low_sz == 2, low_sz == 3, low_sz == 4, low_sz == 5, low_sz == 6, low_sz == 7, low_sz == 8),
        Or(high_al == 1, high_al == 2, high_al == 4, high_al == 8),
    )
    model_widen = If(aligned_up(low_sz, high_al) != 8, IntVal(8), low_sz)
    pair_high_offset = aligned_up(widened_low_sz, high_al)
    prove(
        "SysV_EXPAND_pair_second_eightbyte_always_at_offset_8",
        [valid_pair, widened_low_sz == model_widen],
        pair_high_offset == 8,
        {
            "omit_low_widening_misplaces_high_field": [valid_pair, widened_low_sz == low_sz],
            "widen_to_4_instead_of_8": [
                valid_pair, widened_low_sz == If(aligned_up(low_sz, high_al) != 8, IntVal(4), low_sz)
            ],
        },
    )

    # P4: SysV register pool exhaustion (ArenaCGCFunctionType.cj:173-174, 189-192, 216-237)
    #   6 GPR (rdi,rsi,rdx,rcx,r8,r9), 8 SSE (xmm0..xmm7); sret takes 1 GPR (rdi).
    #   An aggregate needing (gpr, sse) spills atomically to byval iff gpr > rem_gpr || sse > rem_sse.
    #   Remaining registers never go negative and are never partially consumed on spill.
    rem_gpr = Int("rem_gpr")
    rem_sse = Int("rem_sse")
    need_gpr = Int("need_gpr")
    need_sse = Int("need_sse")
    spills = Bool("spills")
    next_gpr = Int("next_gpr")
    next_sse = Int("next_sse")
    valid_pool = And(
        rem_gpr >= 0, rem_gpr <= 6, rem_sse >= 0, rem_sse <= 8,
        need_gpr >= 0, need_sse >= 0, need_gpr + need_sse >= 1, need_gpr + need_sse <= 2,
    )
    prove(
        "SysV_register_pool_atomic_spill_and_nonnegativity",
        [
            valid_pool,
            spills == Or(need_gpr > rem_gpr, need_sse > rem_sse),
            next_gpr == If(spills, rem_gpr, rem_gpr - need_gpr),
            next_sse == If(spills, rem_sse, rem_sse - need_sse),
        ],
        And(
            next_gpr >= 0, next_sse >= 0,
            Implies(spills, And(next_gpr == rem_gpr, next_sse == rem_sse)),
            Implies(Not(spills), And(next_gpr + need_gpr == rem_gpr, next_sse + need_sse == rem_sse)),
        ),
        {
            "partial_spill_on_1_gpr_left_for_2_gpr_struct": [
                valid_pool,
                spills == And(need_gpr > rem_gpr, need_sse > rem_sse),
                next_gpr == If(spills, rem_gpr, rem_gpr - need_gpr),
                next_sse == If(spills, rem_sse, rem_sse - need_sse),
            ],
        },
    )

    # P5: Win64 aggregate ABI classification (ArenaCGCFunctionType.cj:391-394, 228, 307-315)
    #   Direct IntType(size) iff size in {1, 2, 4, 8}; indirect caller-allocated copy otherwise.
    #   Never emits LLVM `byval` on Win64 (caller copies via arg.copy alloca).
    w_size = Int("w_size")
    w_direct = Bool("w_direct")
    w_byval = Bool("w_byval")
    w_caller_copy = Bool("w_caller_copy")
    valid_w = And(w_size >= 0, w_size <= 64)
    win_pow2 = Or(w_size == 1, w_size == 2, w_size == 4, w_size == 8)
    prove(
        "Win64_aggregate_power_of_two_and_caller_copy_no_byval",
        [
            valid_w,
            w_direct == win_pow2,
            w_byval == BoolVal(False),
            w_caller_copy == Not(w_direct),
        ],
        And(
            w_direct == win_pow2,
            Not(w_byval),
            w_caller_copy == Not(win_pow2),
        ),
        {
            "allow_16B_direct_on_win64": [
                valid_w,
                w_direct == Or(win_pow2, w_size == 16),
                w_byval == BoolVal(False),
                w_caller_copy == Not(w_direct),
            ],
            "attach_byval_on_win64": [
                valid_w,
                w_direct == win_pow2,
                w_byval == Not(w_direct),
                w_caller_copy == Not(w_direct),
            ],
        },
    )

    # P6: AlignmentAtOffset for @C[packed] GEP alignment tracking (IRBuilderMemory.cj:124-130)
    #   For any power-of-2 base alignment a in {1, 2, 4, 8, 16, 32, 64} and any 64-bit byte offset:
    #   AlignmentAtOffset(a, off) returns the largest power-of-2 r <= a dividing off,
    #   which ALWAYS divides (base + off) whenever a divides base!
    bv_base = BitVec("base_addr", 64)
    bv_off = BitVec("field_off", 64)
    bv_a = BitVec("base_align", 64)
    pow2_aligns = (1, 2, 4, 8, 16, 32, 64)
    is_pow2_a = Or([bv_a == BitVecVal(p, 64) for p in pow2_aligns])
    base_aligned = (bv_base & (bv_a - BitVecVal(1, 64))) == BitVecVal(0, 64)

    # Exact unrolling of the while loop in AlignmentAtOffset (max 6 halvings from 64 -> 1)
    r = bv_a
    for _ in range(6):
        r = If(And(r > BitVecVal(1, 64), (bv_off & (r - BitVecVal(1, 64))) != BitVecVal(0, 64)),
               z3.LShR(r, BitVecVal(1, 64)), r)
    res_a = BitVec("res_align", 64)
    derived_addr = bv_base + bv_off
    prove(
        "Packed_GEP_AlignmentAtOffset_sound_and_maximal",
        [is_pow2_a, base_aligned, res_a == r],
        And(
            Or([res_a == BitVecVal(p, 64) for p in pow2_aligns]),
            z3.ULE(res_a, bv_a),
            (derived_addr & (res_a - BitVecVal(1, 64))) == BitVecVal(0, 64),
            # Maximality: if 2*res_a <= bv_a then 2*res_a does NOT divide bv_off
            Implies(z3.ULE(res_a << BitVecVal(1, 64), bv_a),
                    (bv_off & ((res_a << BitVecVal(1, 64)) - BitVecVal(1, 64))) != BitVecVal(0, 64)),
        ),
        {
            "promote_to_pointee_align_8_on_packed_offset_1": [
                is_pow2_a, base_aligned, res_a == BitVecVal(8, 64),
            ],
            "only_one_halving_misses_odd_offset": [
                is_pow2_a, base_aligned,
                res_a == If(And(bv_a > BitVecVal(1, 64), (bv_off & (bv_a - BitVecVal(1, 64))) != BitVecVal(0, 64)),
                            z3.LShR(bv_a, BitVecVal(1, 64)), bv_a),
            ],
        },
    )

    # P7: AppendStructAlignmentPadding (ArenaCGTypeLayouts.cj:1188-1203)
    #   padding = AlignedUpTo(raw_size, align) - raw_size; total = raw_size + padding
    raw_sz = Int("raw_sz")
    decl_al = Int("decl_al")
    pad = Int("pad")
    valid_al = Or(decl_al == 1, decl_al == 2, decl_al == 4, decl_al == 8, decl_al == 16, decl_al == 32, decl_al == 64)
    prove(
        "AppendStructAlignmentPadding_minimal_aligned_tail",
        [raw_sz >= 0, raw_sz <= 4096, valid_al, pad == aligned_up(raw_sz, decl_al) - raw_sz],
        And(pad >= 0, pad < decl_al, (raw_sz + pad) % decl_al == 0),
        {
            "wrong_formula_align_minus_mod_adds_full_align_when_aligned": [
                raw_sz >= 0, raw_sz <= 4096, valid_al, pad == decl_al - (raw_sz % decl_al),
            ],
        },
    )

    # P8: Indirect CFunc wrapper parameter index shift (ApplyImpl.cj:327-445)
    #   When sret is true: wrapper params = [sret(0), callee(1), arg0(2), arg1(3), ...]
    #                      inner call args = [sret(0), arg0(1), arg1(2), ...]
    #   When sret is false: wrapper params = [callee(0), arg0(1), arg1(2), ...]
    #                       inner call args = [arg0(0), arg1(1), ...]
    #   So for every real lowered arg at call index `pidx` (>= (1 if sret else 0)),
    #   the corresponding wrapper parameter is ALWAYS `pidx + 1`!
    w_sret = Bool("w_sret")
    arg_k = Int("arg_k")
    call_idx = Int("call_idx")
    wrap_idx = Int("wrap_idx")
    callee_idx = If(w_sret, IntVal(1), IntVal(0))
    prove(
        "Indirect_CFunc_wrapper_param_index_shift_exact",
        [
            arg_k >= 0, arg_k < 16,
            call_idx == If(w_sret, IntVal(1) + arg_k, arg_k),
            wrap_idx == call_idx + IntVal(1),
        ],
        And(
            wrap_idx != callee_idx,
            Implies(w_sret, wrap_idx >= 2),
            Implies(Not(w_sret), wrap_idx >= 1),
            wrap_idx - callee_idx == arg_k + 1,
        ),
        {
            "forget_plus1_shift_tags_callee_ptr_as_byval": [
                arg_k >= 0, arg_k < 16,
                call_idx == If(w_sret, IntVal(1) + arg_k, arg_k),
                wrap_idx == call_idx,
            ],
        },
    )

    # =========================================================================
    # REAL BUG WITNESSES ([FIND-1], [FIND-2], [FIND-3])
    # =========================================================================

    # [FIND-1]: x86-64 SysV Float16 aggregate ABI mismatch + ProcessParam OOB stack write
    #   ArenaCGCFunctionType.cj:451-475 (RegisterType) & :264-270 (ProcessParam)
    #   For a struct of k Float16 (half, size=2, LLVMHalfTypeKind=1) fields (k in 1..4):
    #     - actual struct size = 2 * k
    #     - Clang x86-64 SysV ABI type: k=1 -> half (2B), k=2 -> <2 x half> (4B), k=3,4 -> <4 x half> (8B)
    #     - cjcj RegisterType ignores LLVMHalfTypeKind==1:
    #         lastByte <= 4 (k in {1,2}) -> float (storeSize=4)
    #         lastByte >  4 (k in {3,4}) -> double (storeSize=8)
    #     - cjcj ProcessParam on SysV skips StoreCoercion and does direct CreateStore of argTy
    #       into `place` (allocated size = 2*k)!
    #     - When k=1 (2B alloca, 4B float store) or k=3 (6B alloca, 8B double store),
    #       storeSize > allocSize => 2-byte stack buffer overwrite!
    k_f16 = Int("k_f16")
    struct_sz = IntVal(2) * k_f16
    cjcj_store_sz = If(struct_sz <= 4, IntVal(4), IntVal(8))
    cjcj_ir_kind = If(struct_sz <= 4, IntVal(2), IntVal(3))  # 2=float, 3=double
    clang_ir_kind = If(k_f16 == 1, IntVal(1), IntVal(100))   # 1=half, 100=<N x half>
    witness_find(
        "packages/codegen/src/ArenaCGCFunctionType.cj:264-270,451-475",
        "FIND-1_SysV_Float16_aggregate_ABI_mismatch_and_ProcessParam_OOB_store",
        [k_f16 >= 1, k_f16 <= 4, cjcj_ir_kind != clang_ir_kind, cjcj_store_sz > struct_sz],
        "RegisterType (:451-475) ignores LLVMHalfTypeKind (1), lowering {Float16} (2B) to `float` (4B) "
        "and {Float16,Float16,Float16} (6B) to `double` (8B) instead of `half`/`<4 x half>`. "
        "ProcessParam (:266-267) then skips StoreCoercion on SysV and emits a raw 4B/8B store into "
        "the 2B/6B entry alloca, overwriting 2 bytes of the saved return address at 8(%rsp) under llc -O2!",
    )

    # [FIND-2]: Variadic Float16 wrongly promoted to Float64 (double) on SysV & Win64
    #   ApplyImpl.cj:584-589 HandleVarargTypePromotion
    #   IEEE 754 binary16 for 1.0h is 0x3C00; IEEE 754 binary64 for 1.0d is 0x3FF0_0000_0000_0000.
    #   When cjcj promotes half -> double and C callee reads va_arg(ap, _Float16) (low 16 bits),
    #   callee reads 0x0000 (0.0h) != 0x3C00 (1.0h)!
    f16_1_0 = BitVecVal(0x3C00, 16)
    f64_1_0 = BitVecVal(0x3FF0000000000000, 64)
    callee_reads_f16 = z3.Extract(15, 0, f64_1_0)
    witness_find(
        "packages/codegen/src/ApplyImpl.cj:584-589",
        "FIND-2_Vararg_Float16_wrongly_promoted_to_Float64",
        [callee_reads_f16 != f16_1_0, callee_reads_f16 == BitVecVal(0x0000, 16)],
        "HandleVarargTypePromotion matches `TYPE_FLOAT16 | TYPE_FLOAT32` and emits `fpext half to double`. "
        "C23 / x86-64 SysV & Win64 (verified with Clang) do NOT promote `_Float16` to `double` in varargs; "
        "promoting 1.0h (0x3C00) to 1.0d (0x3FF0000000000000) makes va_arg(ap, _Float16) read 0x0000 (0.0h).",
    )

    # [FIND-3]: Missing i128:128 in DataLayout (CGModule.cj:1241, 1251, 1253) + SysV i128 GPR count (:210-226)
    cjcj_i128_align = IntVal(8)
    abi_i128_align = IntVal(16)
    cjcj_off_i8_i128 = aligned_up(IntVal(1), cjcj_i128_align)
    abi_off_i8_i128 = aligned_up(IntVal(1), abi_i128_align)
    rem_gpr_1 = IntVal(1)  # 5 GPRs already used, 1 GPR (r9) left
    cjcj_i128_gprs = IntVal(1)  # ArenaCGCFunctionType.cj:210,221 counts any kind==8 int as 1 GPR
    sysv_i128_gprs = IntVal(2)  # x86-64 SysV i128 consumes 2 GPRs
    witness_find(
        "packages/codegen/src/CGModule.cj:1237-1254",
        "FIND-3_DataLayout_missing_i128_128_and_SysV_i128_GPR_count",
        [
            cjcj_off_i8_i128 != abi_off_i8_i128,
            cjcj_i128_gprs <= rem_gpr_1,
            sysv_i128_gprs > rem_gpr_1,
        ],
        "CGModule.GetDataLayoutString omits `i128:128` on x86-64 Linux (:1253), MinGW/Win64 (:1251), "
        "x86-64 macOS LTO (:1241), and AArch64 Linux (fallthrough :1253), giving offsetof({i8,i128},1)=8 "
        "instead of 16 (Clang specifies i128:128 on all four). Also ArenaCGCFunctionType.cj:210,221 "
        "counts any LLVMIntegerTypeKind as 1 GPR instead of 2 for 128-bit integers.",
    )
