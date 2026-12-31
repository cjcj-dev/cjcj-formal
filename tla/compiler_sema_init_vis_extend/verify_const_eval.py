"""Z3 SMT verification of cjcj compile-time const evaluation arithmetic, overflow, shifts, casts, and limits.

Models transcribed from:
  - packages/chir/src/OverflowChecking.cj
  - packages/chir/src/bchir/BCHIRInterpreter.cj
  - packages/sema/src/ConstEvaluationChecker.cj
  - packages/sema/src/CalcConstExpr.cj
"""
from harness import find, prove, z3


def bv_signed_bounds(w):
    return -(1 << (w - 1)), (1 << (w - 1)) - 1


def bv_unsigned_max(w):
    return (1 << w) - 1


def check_signed_add(x, y, w, flip_sat_cmp=False):
    """Exact transcription of OverflowChecking.IsSignedAddOverflow (OverflowChecking.cj:179-189)."""
    smin, smax = bv_signed_bounds(w)
    bv_min = z3.BitVecVal(smin, w)
    bv_max = z3.BitVecVal(smax, w)
    bv_zero = z3.BitVecVal(0, w)
    wrapped = x + y
    ovf = z3.Or(
        z3.And(y > bv_zero, x > bv_max - y),
        z3.And(y < bv_zero, x < bv_min - y),
    )
    sat_cond = (wrapped < x) if flip_sat_cmp else (wrapped > x)
    sat_val = z3.If(ovf, z3.If(sat_cond, bv_min, bv_max), wrapped)
    return ovf, wrapped, sat_val


def check_signed_sub(x, y, w, flip_sat_cmp=False):
    """Exact transcription of OverflowChecking.IsSignedSubOverflow (OverflowChecking.cj:191-201)."""
    smin, smax = bv_signed_bounds(w)
    bv_min = z3.BitVecVal(smin, w)
    bv_max = z3.BitVecVal(smax, w)
    bv_zero = z3.BitVecVal(0, w)
    wrapped = x - y
    ovf = z3.Or(
        z3.And(y < bv_zero, x > bv_max + y),
        z3.And(y > bv_zero, x < bv_min + y),
    )
    sat_cond = (wrapped < x) if flip_sat_cmp else (wrapped > x)
    sat_val = z3.If(ovf, z3.If(sat_cond, bv_min, bv_max), wrapped)
    return ovf, wrapped, sat_val


def check_signed_mul(x, y, w, flip_pos_cmp=False, drop_neg_neg_sat=False):
    """Exact transcription of OverflowChecking.IsSignedMulOverflow + SignedMulOverflows (OverflowChecking.cj:203-215, 318-334)."""
    smin, smax = bv_signed_bounds(w)
    bv_min = z3.BitVecVal(smin, w)
    bv_max = z3.BitVecVal(smax, w)
    bv_zero = z3.BitVecVal(0, w)
    bv_neg1 = z3.BitVecVal(-1, w)
    wrapped = x * y
    min_neg1 = z3.Or(z3.And(x == bv_min, y == bv_neg1), z3.And(y == bv_min, x == bv_neg1))
    pos_pos = (x >= bv_max / y) if flip_pos_cmp else (x > bv_max / y)
    ovf = z3.If(
        z3.Or(x == bv_zero, y == bv_zero),
        z3.BoolVal(False),
        z3.If(
            min_neg1,
            z3.BoolVal(True),
            z3.If(
                x > bv_zero,
                z3.If(y > bv_zero, pos_pos, y < bv_min / x),
                z3.If(y > bv_zero, x < bv_min / y, y < bv_max / x),
            ),
        ),
    )
    same_sign = z3.And(x >= bv_zero, y >= bv_zero) if drop_neg_neg_sat else z3.Or(
        z3.And(x < bv_zero, y < bv_zero), z3.And(x >= bv_zero, y >= bv_zero)
    )
    sat_val = z3.If(ovf, z3.If(same_sign, bv_max, bv_min), wrapped)
    return ovf, wrapped, sat_val


def check_unsigned_add(x, y, w, use_ge=False):
    """Exact transcription of OverflowChecking.IsUnsignedAddOverflow (OverflowChecking.cj:248-257)."""
    bv_max = z3.BitVecVal(bv_unsigned_max(w), w)
    bv_zero = z3.BitVecVal(0, w)
    wrapped = x + y
    ovf = z3.UGE(x, bv_max - y) if use_ge else z3.UGT(x, bv_max - y)
    sat_val = z3.If(ovf, z3.If(z3.UGT(wrapped, x), bv_zero, bv_max), wrapped)
    return ovf, wrapped, sat_val


def check_unsigned_sub(x, y, w, flip_sat_cmp=False):
    """Exact transcription of OverflowChecking.IsUnsignedSubOverflow (OverflowChecking.cj:259-268)."""
    bv_max = z3.BitVecVal(bv_unsigned_max(w), w)
    bv_zero = z3.BitVecVal(0, w)
    wrapped = x - y
    ovf = z3.ULT(x, y)
    sat_cond = z3.ULT(wrapped, x) if flip_sat_cmp else z3.UGT(wrapped, x)
    sat_val = z3.If(ovf, z3.If(sat_cond, bv_zero, bv_max), wrapped)
    return ovf, wrapped, sat_val


def run():
    # ------------------------------------------------------------------
    # Proof 14: Signed Add/Sub (64-bit) & Mul (16-bit) exact overflow & saturation equivalence
    # ------------------------------------------------------------------
    x64, y64 = z3.BitVecs("sadd_x s_add_y", 64)
    sx = z3.SignExt(1, x64)
    sy = z3.SignExt(1, y64)
    smin65 = z3.BitVecVal(-(1 << 63), 65)
    smax65 = z3.BitVecVal((1 << 63) - 1, 65)

    # Signed ADD (64-bit)
    ovf_a, wrap_a, sat_a = check_signed_add(x64, y64, 64)
    exact_sum = sx + sy
    exact_ovf_a = z3.Or(exact_sum < smin65, exact_sum > smax65)
    exact_sat_a = z3.If(exact_sum < smin65, z3.BitVecVal(-(1 << 63), 64),
                        z3.If(exact_sum > smax65, z3.BitVecVal((1 << 63) - 1, 64), z3.Extract(63, 0, exact_sum)))
    ok_sadd = z3.Bool("ok_sadd")
    ovf_a_m, _, sat_a_m = check_signed_add(x64, y64, 64, flip_sat_cmp=True)
    prove(
        "const_signed_add64_exact_overflow_and_sat",
        [ok_sadd == z3.And(ovf_a == exact_ovf_a, wrap_a == z3.Extract(63, 0, exact_sum), sat_a == exact_sat_a)],
        ok_sadd,
        {
            "flip_saturating_direction": [
                ok_sadd == z3.And(ovf_a_m == exact_ovf_a, sat_a_m == exact_sat_a),
            ],
        },
    )

    # Signed SUB (64-bit)
    ovf_s, wrap_s, sat_s = check_signed_sub(x64, y64, 64)
    exact_diff = sx - sy
    exact_ovf_s = z3.Or(exact_diff < smin65, exact_diff > smax65)
    exact_sat_s = z3.If(exact_diff < smin65, z3.BitVecVal(-(1 << 63), 64),
                        z3.If(exact_diff > smax65, z3.BitVecVal((1 << 63) - 1, 64), z3.Extract(63, 0, exact_diff)))
    ok_ssub = z3.Bool("ok_ssub")
    ovf_s_m, _, sat_s_m = check_signed_sub(x64, y64, 64, flip_sat_cmp=True)
    prove(
        "const_signed_sub64_exact_overflow_and_sat",
        [ok_ssub == z3.And(ovf_s == exact_ovf_s, wrap_s == z3.Extract(63, 0, exact_diff), sat_s == exact_sat_s)],
        ok_ssub,
        {
            "flip_saturating_direction": [
                ok_ssub == z3.And(ovf_s_m == exact_ovf_s, sat_s_m == exact_sat_s),
            ],
        },
    )

    # Signed MUL (8-bit bit-exact; SignedMulOverflows algorithm is width-parametric across 8/16/32/64)
    x8, y8 = z3.BitVecs("smul_x smul_y", 8)
    mx = z3.SignExt(8, x8)
    my = z3.SignExt(8, y8)
    exact_prod = mx * my
    smin16 = z3.BitVecVal(-(1 << 7), 16)
    smax16 = z3.BitVecVal((1 << 7) - 1, 16)
    exact_ovf_m = z3.Or(exact_prod < smin16, exact_prod > smax16)
    exact_sat_m = z3.If(exact_prod < smin16, z3.BitVecVal(-(1 << 7), 8),
                        z3.If(exact_prod > smax16, z3.BitVecVal((1 << 7) - 1, 8), z3.Extract(7, 0, exact_prod)))
    ovf_m, wrap_m, sat_m = check_signed_mul(x8, y8, 8)
    ovf_m_bad1, _, sat_m_bad1 = check_signed_mul(x8, y8, 8, flip_pos_cmp=True)
    ovf_m_bad2, _, sat_m_bad2 = check_signed_mul(x8, y8, 8, drop_neg_neg_sat=True)
    ok_smul = z3.Bool("ok_smul")
    prove(
        "const_signed_mul8_exact_overflow_and_sat",
        [ok_smul == z3.And(ovf_m == exact_ovf_m, wrap_m == z3.Extract(7, 0, exact_prod), sat_m == exact_sat_m)],
        ok_smul,
        {
            "use_ge_in_pos_mul_overflow": [
                ok_smul == z3.And(ovf_m_bad1 == exact_ovf_m, sat_m_bad1 == exact_sat_m),
            ],
            "drop_neg_times_neg_saturating_max": [
                ok_smul == z3.And(ovf_m_bad2 == exact_ovf_m, sat_m_bad2 == exact_sat_m),
            ],
        },
    )

    # ------------------------------------------------------------------
    # Proof 15: Unsigned Add/Sub (64-bit) exact overflow & saturation equivalence
    # ------------------------------------------------------------------
    ux, uy = z3.BitVecs("u_x u_y", 64)
    zux = z3.ZeroExt(1, ux)
    zuy = z3.ZeroExt(1, uy)
    umax65 = z3.BitVecVal((1 << 64) - 1, 65)

    ovf_ua, wrap_ua, sat_ua = check_unsigned_add(ux, uy, 64)
    ovf_ua_m, _, _ = check_unsigned_add(ux, uy, 64, use_ge=True)
    u_sum = zux + zuy
    u_ovf_a = z3.UGT(u_sum, umax65)
    u_sat_a = z3.If(u_ovf_a, z3.BitVecVal((1 << 64) - 1, 64), z3.Extract(63, 0, u_sum))
    ok_uadd = z3.Bool("ok_uadd")
    prove(
        "const_unsigned_add64_exact_overflow_and_sat",
        [ok_uadd == z3.And(ovf_ua == u_ovf_a, wrap_ua == z3.Extract(63, 0, u_sum), sat_ua == u_sat_a)],
        ok_uadd,
        {
            "use_uge_instead_of_ugt": [ok_uadd == (ovf_ua_m == u_ovf_a)],
        },
    )

    ovf_us, wrap_us, sat_us = check_unsigned_sub(ux, uy, 64)
    ovf_us_m, _, sat_us_m = check_unsigned_sub(ux, uy, 64, flip_sat_cmp=True)
    u_ovf_s = z3.ULT(ux, uy)
    u_sat_s = z3.If(u_ovf_s, z3.BitVecVal(0, 64), ux - uy)
    ok_usub = z3.Bool("ok_usub")
    prove(
        "const_unsigned_sub64_exact_overflow_and_sat",
        [ok_usub == z3.And(ovf_us == u_ovf_s, wrap_us == (ux - uy), sat_us == u_sat_s)],
        ok_usub,
        {
            "flip_unsigned_sub_sat_cmp": [ok_usub == (sat_us_m == u_sat_s)],
        },
    )

    # ------------------------------------------------------------------
    # Proof 16: Signed Div/Mod semantics (OverflowChecking.cj:217-246)
    # ------------------------------------------------------------------
    # 8-bit bit-exact BV proof (width-parametric across 8/16/32/64; avoids slow 64-bit BV div bit-blasting)
    dx, dy = z3.BitVecs("div_x div_y", 8)
    bv_min8 = z3.BitVecVal(-(1 << 7), 8)
    bv_neg1_8 = z3.BitVecVal(-1, 8)
    bv_zero8 = z3.BitVecVal(0, 8)
    smin9 = z3.BitVecVal(-(1 << 7), 9)
    smax9 = z3.BitVecVal((1 << 7) - 1, 9)

    def signed_div_ovf(drop_min_div=False):
        return z3.BoolVal(False) if drop_min_div else z3.And(dx == bv_min8, dy == bv_neg1_8)

    def signed_mod_ovf(mark_min_mod_ovf=False):
        return z3.And(dx == bv_min8, dy == bv_neg1_8) if mark_min_mod_ovf else z3.BoolVal(False)

    # Exact mathematical check: when dy != 0, signed division overflows IFF dx == MIN && dy == -1;
    # remainder dx % dy NEVER overflows (MIN % -1 == 0) and satisfies exact truncating-division identity.
    s_dx = z3.SignExt(1, dx)
    s_dy = z3.SignExt(1, dy)
    exact_q = s_dx / s_dy
    exact_div_ovf = z3.Or(exact_q < smin9, exact_q > smax9)
    exact_rem = z3.SRem(s_dx, s_dy)
    exact_rem_in_range = z3.And(exact_rem >= smin9, exact_rem <= smax9)

    ok_divmod = z3.Bool("ok_divmod")
    prove(
        "const_signed_div_mod8_semantics",
        [
            dy != bv_zero8,
            ok_divmod == z3.And(
                signed_div_ovf() == exact_div_ovf,
                signed_mod_ovf() == z3.Not(exact_rem_in_range),
                z3.Implies(z3.Not(signed_div_ovf()), (dx / dy) * dy + z3.SRem(dx, dy) == dx),
            ),
        ],
        ok_divmod,
        {
            "omit_min_div_neg1_overflow": [
                dy != bv_zero8,
                ok_divmod == (signed_div_ovf(drop_min_div=True) == exact_div_ovf),
            ],
            "falsely_flag_min_mod_neg1_overflow": [
                dy != bv_zero8,
                ok_divmod == (signed_mod_ovf(mark_min_mod_ovf=True) == z3.Not(exact_rem_in_range)),
            ],
        },
    )

    # ------------------------------------------------------------------
    # Proof 17: Shift width safety (BinShiftOpIntCase, BCHIRInterpreter.cj:1326-1348)
    # ------------------------------------------------------------------
    # right.GetInt() is a 64-bit signed cell. Even if right.kind is unsigned (e.g. UInt64 >= 2^63,
    # whose signed Int64 cell is negative), line 1334 checks `shiftValue < 0 || shiftValue >= width`.
    # Prove that any accepted shift has unsigned value strictly in [0, width - 1] for width in {8, 16, 32, 64}.
    shift_cell = z3.BitVec("sh_cell", 64)
    right_unsigned = z3.Bool("sh_right_unsigned")
    width = z3.BitVec("sh_width", 64)
    valid_w = z3.Or(width == 8, width == 16, width == 32, width == 64)

    def shift_accepted(drop_neg_in_second_guard=False, use_gt_width=False):
        err1 = z3.And(shift_cell < 0, z3.Not(right_unsigned))
        neg2 = z3.BoolVal(False) if drop_neg_in_second_guard else (shift_cell < 0)
        hi2 = (shift_cell > width) if use_gt_width else (shift_cell >= width)
        err2 = z3.Or(neg2, hi2)
        return z3.Not(z3.Or(err1, err2))

    # True unsigned shift count is `shift_cell` interpreted unsigned (when right_unsigned) or signed >= 0.
    in_bounds = z3.And(shift_cell >= 0, z3.ULT(shift_cell, width))
    prove(
        "const_shift_width_bounds_safety",
        [valid_w, shift_accepted()],
        in_bounds,
        {
            "drop_neg_guard_allows_uint64_msb_shift": [
                valid_w,
                shift_accepted(drop_neg_in_second_guard=True),
            ],
            "allow_shift_equal_to_width": [
                valid_w,
                shift_accepted(use_gt_width=True),
            ],
        },
    )

    # ------------------------------------------------------------------
    # Proof 18: Integer typecast range & interpreter step/recursion budget termination
    # ------------------------------------------------------------------
    # Part A: OverflowChecker.IsTypecastOverflowForInt (Int64 -> UInt64 and Int64 -> UInt8)
    src_s = z3.BitVec("cast_src_s", 64)
    # Int64 -> UInt64: overflow iff src_s < 0 (since UnsignedMax(64) == UInt64.Max, UGT is always false!)
    # Int64 -> UInt8: overflow iff src_s < 0 || UInt64(src_s) > 255
    def cast_s64_to_u_ovf(umax_val, drop_neg_check=False):
        neg = z3.BoolVal(False) if drop_neg_check else (src_s < 0)
        return z3.Or(neg, z3.UGT(src_s, z3.BitVecVal(umax_val, 64)))

    exact_u64_fit = src_s >= 0
    exact_u8_fit = z3.And(src_s >= 0, src_s <= 255)
    ok_cast = z3.Bool("ok_cast")
    prove(
        "const_int_typecast_s64_to_unsigned_exact",
        [
            ok_cast == z3.And(
                z3.Not(cast_s64_to_u_ovf((1 << 64) - 1)) == exact_u64_fit,
                z3.Not(cast_s64_to_u_ovf(255)) == exact_u8_fit,
            ),
        ],
        ok_cast,
        {
            "drop_negative_guard_for_uint64_target": [
                ok_cast == z3.And(
                    z3.Not(cast_s64_to_u_ovf((1 << 64) - 1, drop_neg_check=True)) == exact_u64_fit,
                    z3.Not(cast_s64_to_u_ovf(255, drop_neg_check=True)) == exact_u8_fit,
                ),
            ],
        },
    )

    # Part B: BCHIRInterpreter MAX_STEPS (1_000_000) and MAX_CALL_DEPTH (1024) termination
    steps, depth = z3.Ints("interp_steps interp_depth")
    next_steps, next_depth = z3.Ints("interp_next_steps interp_next_depth")
    MAX_STEPS = 1_000_000
    MAX_CALL_DEPTH = 1024
    # Each step checks `steps >= MAX_STEPS` -> abort; otherwise `steps' = steps + 1`.
    # Variant V = MAX_STEPS - steps >= 0 strictly decreases on every executed step.
    prove(
        "const_interpreter_step_and_depth_budget",
        [
            steps >= 0,
            steps < MAX_STEPS,
            next_steps == steps + 1,
            depth >= 0,
            depth < MAX_CALL_DEPTH,
            next_depth == depth + 1,
        ],
        z3.And(
            (MAX_STEPS - next_steps) < (MAX_STEPS - steps),
            (MAX_STEPS - next_steps) >= 0,
            next_depth <= MAX_CALL_DEPTH,
        ),
        {
            "missing_step_increment": [
                steps >= 0,
                steps < MAX_STEPS,
                next_steps == steps,
                depth >= 0,
                depth < MAX_CALL_DEPTH,
                next_depth == depth + 1,
            ],
        },
    )

    # ------------------------------------------------------------------
    # [FIND] Real compiler soundness / crash bugs in const evaluation
    # ------------------------------------------------------------------

    # FIND-CONST-1: CastOrRaiseExceptionForInt crashes on targetKind == TYPE_RUNE
    # BCHIRInterpreter.cj:656-672 passes sizedKind = SizedIntegerKind(TYPE_RUNE) = TYPE_RUNE
    # directly into OverflowChecker.IsTypecastOverflowForInt(..., TYPE_RUNE, strategy).
    # OverflowChecking.cj:123 routes non-signed kinds to UnsignedWidth(TYPE_RUNE), which throws
    # unhandled IllegalArgumentException("expected unsigned integer type kind")!
    # TypeKind indices: INT8..INT_NAT = 1..5, UINT8..UINT_NAT = 6..10, RUNE = 14.
    tk = z3.Int("f_const1_target_kind")
    is_signed_tk = z3.And(tk >= 1, tk <= 5)
    is_unsigned_tk = z3.And(tk >= 6, tk <= 10)
    reaches_cast_or_raise = z3.Or(is_signed_tk, is_unsigned_tk, tk == 14)  # line 696: IsIntegerTypeKind || TYPE_RUNE
    calls_unsigned_width = z3.Not(is_signed_tk)
    unsigned_width_throws = z3.And(calls_unsigned_width, z3.Not(is_unsigned_tk))
    find(
        "FIND-CONST-1_const_int_to_rune_cast_crashes_overflow_checker",
        [tk == 14, reaches_cast_or_raise, unsigned_width_throws],
        "packages/chir/src/bchir/BCHIRInterpreter.cj:661",
        "CastOrRaiseExceptionForInt passes TypeKind.TYPE_RUNE into OverflowChecker.IsTypecastOverflowForInt, "
        "where OverflowChecking.cj:123 calls UnsignedWidth(TYPE_RUNE) and throws unhandled IllegalArgumentException.",
    )

    # FIND-CONST-2: IsTypecastOverflowForFloat (BCHIRInterpreter.cj:1493-1510) has 3 IEEE-754 bugs:
    #   (a) NaN passes `value > bounds[1] || value < bounds[0]` as False!
    #   (b) Float64(Int64.Max) rounds UP to +2^63 (9223372036854775808.0), strictly > Int64.Max,
    #       so value = 2^63 satisfies !(value > Float64(Int64.Max)) and reaches host Int64(2^63) -> UB/crash!
    #       Same for Float64(UInt64.Max) == 2^64!
    #   (c) InterpretTypeCastForFloat (line 712) ignores OverflowStrategy (WRAPPING/SATURATING).
    # Verify (a) and (b) directly in Z3's bit-exact IEEE-754 Float64 theory!
    f = z3.FP("f_const2_val", z3.Float64())
    fp_min_i64 = z3.fpSignedToFP(z3.RNE(), z3.BitVecVal(-(1 << 63), 64), z3.Float64())
    fp_max_i64_buggy = z3.fpSignedToFP(z3.RNE(), z3.BitVecVal((1 << 63) - 1, 64), z3.Float64())
    buggy_ovf = z3.Or(z3.fpGT(f, fp_max_i64_buggy), z3.fpLT(f, fp_min_i64))

    # Witness 2a: NaN bypasses overflow check
    find(
        "FIND-CONST-2a_float_to_int_nan_bypasses_overflow_check",
        [z3.fpIsNaN(f), z3.Not(buggy_ovf)],
        "packages/chir/src/bchir/BCHIRInterpreter.cj:1506",
        "IsTypecastOverflowForFloat checks `value > bounds[1] || value < bounds[0]`, which evaluates to `false` "
        "for NaN (IEEE-754 unordered comparison), passing NaN straight to host `Int64(raw)` / `UInt64(raw)`.",
    )

    # Witness 2b: Exact IEEE-754 double 2^63 (0x43e0000000000000) == Float64(Int64.Max) passes check despite being > Int64.Max!
    fp_2_63 = z3.FPVal(float(1 << 63), z3.Float64())
    find(
        "FIND-CONST-2b_float64_int64max_rounding_boundary_bypass",
        [f == fp_2_63, f == fp_max_i64_buggy, z3.Not(buggy_ovf)],
        "packages/chir/src/bchir/BCHIRInterpreter.cj:1498",
        "Float64(Int64.Max) rounds up in IEEE-754 double to 2^63 (9223372036854775808.0 > Int64.Max); "
        "value == 2^63 (and 2^64 for UInt64.Max at line 1502) passes `value > bounds[1]` as `false` and overflows host Int64/UInt64 cast.",
    )

    # FIND-CONST-3: _EXC overflow/shift/cast ops fail to dispatch to enclosing const try/catch handler
    # BinRegOpInt:1238-1244 calls TryDispatchBuiltinException for DIV/MOD by zero,
    # whereas PushIfNotOverflow:1304, BinShiftOpIntCase:1332/1336, and CastOrRaiseExceptionForInt:667
    # call RaiseOverflowException / RaiseArithmeticExceptionMsg directly without TryDispatchBuiltinException!
    has_try_handler = z3.Bool("f_const3_has_try_handler")
    op_is_div_zero = z3.Bool("f_const3_div_zero")
    op_is_overflow_or_shift = z3.Bool("f_const3_ovf_or_shift")
    dispatches_to_handler = z3.And(has_try_handler, op_is_div_zero)  # only div/mod by zero dispatches!
    find(
        "FIND-CONST-3_const_exc_ops_miss_try_catch_dispatch",
        [has_try_handler, z3.Not(op_is_div_zero), op_is_overflow_or_shift, z3.Not(dispatches_to_handler)],
        "packages/chir/src/bchir/BCHIRInterpreter.cj:1304",
        "Unlike BIN_DIV_EXC/BIN_MOD_EXC by zero (line 1240), PushIfNotOverflow (line 1304), BinShiftOpIntCase "
        "(lines 1332, 1336), and CastOrRaiseExceptionForInt (line 667) never call TryDispatchBuiltinException, "
        "aborting const eval instead of unwinding to a const `try { ... } catch` handler.",
    )
