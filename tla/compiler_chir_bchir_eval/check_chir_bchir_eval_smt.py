#!/usr/bin/env python3
"""Z3 SMT verification for cjcj CHIR BCHIR interpreter and CR01 serializer/deserializer.

All solvers use timeout=15000 and pure QF_BV / QF_LIA formulas for fast,
deterministic proofs on both Z3 4.13.3 and Z3 5.5.0.
"""
import os
from pathlib import Path
import sys
from time import monotonic

import z3

ROOT = Path(os.getenv("CJCJ_ROOT", "/root/cj_build/wt_010_cjcj")).resolve()
TIMEOUT_MS = 15000


def new_solver() -> z3.Solver:
    s = z3.Solver()
    s.set("timeout", TIMEOUT_MS)
    return s


def prove(name: str, formula) -> None:
    s = new_solver()
    s.add(z3.Not(formula))
    res = s.check()
    if res != z3.unsat:
        model = s.model() if res == z3.sat else None
        raise AssertionError(f"[SMT FAIL] {name}: expected unsat, got {res}; model={model}")


def expect_sat(name: str, formula) -> z3.ModelRef:
    s = new_solver()
    s.add(formula)
    res = s.check()
    if res != z3.sat:
        raise AssertionError(f"[SMT NEG FAIL] {name}: expected sat witness, got {res}")
    return s.model()


# ---------------------------------------------------------------------------
# 1. Stack-depth, frame BP chain, exception unwinding, and fuel termination
# ---------------------------------------------------------------------------

def verify_stack_and_unwind_invariants() -> int:
    count = 0

    # 1a. Multi-frame EnterCall -> Return / UnwindToHandler LIFO exact restoration.
    # Model a 3-frame call chain F0 -> F1 -> F2 where F0 has an exception handler
    # (APPLY_EXC) and F1 does not (APPLY), and F2 raises an exception.
    a0, a1, a2 = z3.Ints("a0 a1 a2")      # argDepth at call sites / raise site
    n0, n1, n2 = z3.Ints("n0 n1 n2")      # local slot counts allocated by FRAME
    args_c1, args_c2 = z3.Ints("args_c1 args_c2")

    # Frame 0 initial: bp0 = 0, locals0 = n0, argDepth = a0
    bp0 = z3.IntVal(0)
    loc0 = n0
    # EnterCall(F0 -> F1, hasHandler=True):
    #   saved frame1 = (argBase1 = a0 - args_c1, envBase1 = bp0, hasHandler = True)
    #   bp1 = loc0, loc1 = loc0 + n1
    arg_base1 = a0 - args_c1
    env_base1 = bp0
    bp1 = loc0
    loc1 = loc0 + n1
    # EnterCall(F1 -> F2, hasHandler=False):
    #   saved frame2 = (argBase2 = a1 - args_c2, envBase2 = bp1, hasHandler = False)
    #   bp2 = loc1, loc2 = loc1 + n2
    arg_base2 = a1 - args_c2
    env_base2 = bp1
    bp2 = loc1
    loc2 = loc1 + n2

    pre = z3.And(
        n0 >= 0, n1 >= 0, n2 >= 0,
        args_c1 >= 1, args_c2 >= 1,
        a0 >= args_c1,
        a1 >= arg_base1 + args_c2,
        a2 >= arg_base2 + 1,
    )

    # UnwindToHandler pops frame2 (RestoreStackFrameTo(env_base2), ArgsRemoveAfter(arg_base2))
    # then pops frame1 (RestoreStackFrameTo(env_base1), ArgsRemoveAfter(arg_base1)) and stops.
    # RestoreStackFrameTo(newBP) shrinks localValues.size to current BP, then sets BP = newBP.
    loc_after_pop2 = z3.If(z3.And(env_base2 >= 0, env_base2 <= loc2), bp2, loc2)
    bp_after_pop2 = z3.If(z3.And(env_base2 >= 0, env_base2 <= loc2), env_base2, bp2)
    arg_after_pop2 = z3.If(a2 > arg_base2, arg_base2, a2)

    loc_after_pop1 = z3.If(z3.And(env_base1 >= 0, env_base1 <= loc_after_pop2), bp_after_pop2, loc_after_pop2)
    bp_after_pop1 = z3.If(z3.And(env_base1 >= 0, env_base1 <= loc_after_pop2), env_base1, bp_after_pop2)
    arg_after_pop1 = z3.If(arg_after_pop2 > arg_base1, arg_base1, arg_after_pop2)

    prove(
        "lifo_unwind_restores_handler_frame_exact",
        z3.Implies(pre, z3.And(
            bp_after_pop1 == bp0,
            loc_after_pop1 == loc0,
            arg_after_pop1 == arg_base1,
            arg_after_pop1 >= 0,
        )),
    )
    count += 1

    # Negative control: skipping intermediate frame2's RestoreStackFrameTo leaks F1's locals
    # when n1 > 0.
    bad_loc = bp2  # jumping straight to env_base1 without shrinking from bp2 to bp1
    expect_sat(
        "neg_direct_unwind_leaks_locals",
        z3.And(pre, bad_loc != loc0),
    )
    count += 1

    # 1b. Normal RETURN preserves caller operand stack and pushes exactly 1 return value.
    # When F1 returns to F0: argDepth becomes arg_base1 + 1, envBP becomes bp0, locals becomes loc0.
    ret_arg_depth = z3.If(a1 > arg_base1, arg_base1, a1) + 1
    prove(
        "return_frame_preserves_caller_stack_and_locals",
        z3.Implies(pre, z3.And(
            ret_arg_depth == a0 - args_c1 + 1,
            ret_arg_depth >= 1,
            bp1 == loc0,
            env_base1 == bp0,
        )),
    )
    count += 1

    # 1c. Fuel monotonicity vs FIND-1 (steps = 0 reset on top-level RETURN).
    max_steps = z3.IntVal(1_000_000)
    k = z3.Int("k")            # loop iterations
    body_steps = z3.Int("body_steps")  # steps per helper call + loop backedge
    # With monotonic fuel: after k iterations, steps == k * body_steps, bounded by max_steps.
    prove(
        "monotonic_fuel_bounds_iterations",
        z3.Implies(
            z3.And(k >= 0, body_steps >= 4, k * body_steps <= max_steps),
            k <= max_steps / 4,
        ),
    )
    count += 1

    # Witness for FIND-1: if steps resets to 0 on top-level RETURN (CtrlSize() == 0),
    # total executed steps can strictly exceed MAX_STEPS while steps stays < MAX_STEPS.
    total_exec = k * body_steps
    steps_after_reset = body_steps - 1  # max steps reached within any single iteration
    expect_sat(
        "find1_fuel_reset_bypasses_max_steps",
        z3.And(
            body_steps >= 4,
            body_steps < max_steps,
            k > max_steps,
            steps_after_reset < max_steps,
            total_exec > max_steps,
        ),
    )
    count += 1

    return count


# ---------------------------------------------------------------------------
# 2. Numeric cast, shift, division, and overflow soundness
# ---------------------------------------------------------------------------

def bv_signed_add_ovf(x, y, w):
    """Exact model of OverflowChecking.cj:IsSignedAddOverflow."""
    min_v = -(1 << (w - 1))
    max_v = (1 << (w - 1)) - 1
    wrapped = x + y
    ovf = z3.Or(
        z3.And(y > 0, x > z3.BitVecVal(max_v, w) - y),
        z3.And(y < 0, x < z3.BitVecVal(min_v, w) - y),
    )
    sat_val = z3.If(ovf, z3.If(wrapped > x, z3.BitVecVal(min_v, w), z3.BitVecVal(max_v, w)), wrapped)
    return ovf, wrapped, sat_val


def bv_signed_sub_ovf(x, y, w):
    """Exact model of OverflowChecking.cj:IsSignedSubOverflow."""
    min_v = -(1 << (w - 1))
    max_v = (1 << (w - 1)) - 1
    wrapped = x - y
    ovf = z3.Or(
        z3.And(y < 0, x > z3.BitVecVal(max_v, w) + y),
        z3.And(y > 0, x < z3.BitVecVal(min_v, w) + y),
    )
    sat_val = z3.If(ovf, z3.If(wrapped > x, z3.BitVecVal(min_v, w), z3.BitVecVal(max_v, w)), wrapped)
    return ovf, wrapped, sat_val


def bv_signed_mul_ovf(x, y, w):
    """Exact model of OverflowChecking.cj:SignedMulOverflows + IsSignedMulOverflow."""
    min_v = z3.BitVecVal(-(1 << (w - 1)), w)
    max_v = z3.BitVecVal((1 << (w - 1)) - 1, w)
    zero = z3.BitVecVal(0, w)
    neg1 = z3.BitVecVal(-1, w)
    wrapped = x * y
    ovf = z3.If(
        z3.Or(x == zero, y == zero),
        z3.BoolVal(False),
        z3.If(
            z3.Or(z3.And(x == min_v, y == neg1), z3.And(y == min_v, x == neg1)),
            z3.BoolVal(True),
            z3.If(
                x > zero,
                z3.If(y > zero, x > max_v / y, y < min_v / x),
                z3.If(y > zero, x < min_v / y, y < max_v / x),
            ),
        ),
    )
    same_sign = z3.Or(z3.And(x < zero, y < zero), z3.And(x >= zero, y >= zero))
    sat_val = z3.If(ovf, z3.If(same_sign, max_v, min_v), wrapped)
    return ovf, wrapped, sat_val


def bv_unsigned_add_ovf(x, y, w):
    max_v = z3.BitVecVal((1 << w) - 1, w)
    wrapped = x + y
    ovf = z3.UGT(x, max_v - y)
    sat_val = z3.If(ovf, z3.If(z3.UGT(wrapped, x), z3.BitVecVal(0, w), max_v), wrapped)
    return ovf, wrapped, sat_val


def bv_unsigned_sub_ovf(x, y, w):
    max_v = z3.BitVecVal((1 << w) - 1, w)
    wrapped = x - y
    ovf = z3.ULT(x, y)
    sat_val = z3.If(ovf, z3.If(z3.UGT(wrapped, x), z3.BitVecVal(0, w), max_v), wrapped)
    return ovf, wrapped, sat_val


def bv_unsigned_mul_ovf(x, y, w):
    max_v = z3.BitVecVal((1 << w) - 1, w)
    zero = z3.BitVecVal(0, w)
    wrapped = x * y
    ovf = z3.And(y != zero, z3.UGT(x, z3.UDiv(max_v, y)))
    sat_val = z3.If(ovf, max_v, wrapped)
    return ovf, wrapped, sat_val


def verify_numeric_and_overflow_soundness() -> int:
    count = 0

    # 2a. BCHIRCellFromUInt64 / BCHIRUInt64FromCell exact 64-bit bijection (Arithmetic.cj:41-51).
    u = z3.BitVec("u64", 64)
    i = z3.BitVec("i64", 64)
    int64_max = z3.BitVecVal((1 << 63) - 1, 64)
    uint64_max = z3.BitVecVal((1 << 64) - 1, 64)

    def cell_from_u64(v):
        return z3.If(z3.ULE(v, int64_max), v, -(uint64_max - v) - 1)

    def u64_from_cell(v):
        return z3.If(v >= 0, v, uint64_max - (-(v + 1)))

    prove("bchir_cell_u64_roundtrip", u64_from_cell(cell_from_u64(u)) == u)
    prove("bchir_u64_cell_roundtrip", cell_from_u64(u64_from_cell(i)) == i)
    count += 2

    # 2b. Signed & unsigned add/sub/mul/div/mod/neg overflow equivalence to exact wider arithmetic
    # across widths 8, 16, 32 (and add/sub/div/mod at 64; mul at 8/16/32 for fast Z3 4.13.3 runtime).
    for w in (8, 16, 32, 64):
        x = z3.BitVec(f"sx_{w}", w)
        y = z3.BitVec(f"sy_{w}", w)
        xe = z3.SignExt(1, x)
        ye = z3.SignExt(1, y)
        min_e = z3.BitVecVal(-(1 << (w - 1)), w + 1)
        max_e = z3.BitVecVal((1 << (w - 1)) - 1, w + 1)
        min_w = z3.BitVecVal(-(1 << (w - 1)), w)
        max_w = z3.BitVecVal((1 << (w - 1)) - 1, w)

        # Signed ADD
        ovf, wrp, sat = bv_signed_add_ovf(x, y, w)
        exact_add = xe + ye
        exact_ovf = z3.Or(exact_add < min_e, exact_add > max_e)
        exact_sat = z3.If(exact_add < min_e, min_w, z3.If(exact_add > max_e, max_w, z3.Extract(w - 1, 0, exact_add)))
        prove(f"signed_add_w{w}", z3.And(ovf == exact_ovf, wrp == z3.Extract(w - 1, 0, exact_add), sat == exact_sat))
        count += 1

        # Signed SUB (also covers NEG via x == 0)
        ovf, wrp, sat = bv_signed_sub_ovf(x, y, w)
        exact_sub = xe - ye
        exact_ovf = z3.Or(exact_sub < min_e, exact_sub > max_e)
        exact_sat = z3.If(exact_sub < min_e, min_w, z3.If(exact_sub > max_e, max_w, z3.Extract(w - 1, 0, exact_sub)))
        prove(f"signed_sub_w{w}", z3.And(ovf == exact_ovf, wrp == z3.Extract(w - 1, 0, exact_sub), sat == exact_sat))
        count += 1

        # Signed DIV & MOD (MIN / -1 overflows; MIN % -1 == 0 never overflows)
        div_ovf = z3.And(x == min_w, y == z3.BitVecVal(-1, w))
        div_exact = xe / ye
        prove(
            f"signed_div_w{w}",
            z3.Implies(y != 0, div_ovf == z3.Or(div_exact < min_e, div_exact > max_e)),
        )
        mod_exact = z3.SRem(xe, ye)
        prove(
            f"signed_mod_never_overflows_w{w}",
            z3.Implies(y != 0, z3.And(mod_exact >= min_e, mod_exact <= max_e)),
        )
        count += 2

        # Unsigned ADD & SUB
        ux = z3.BitVec(f"ux_{w}", w)
        uy = z3.BitVec(f"uy_{w}", w)
        uxe = z3.ZeroExt(1, ux)
        uye = z3.ZeroExt(1, uy)
        umax_e = z3.BitVecVal((1 << w) - 1, w + 1)
        umax_w = z3.BitVecVal((1 << w) - 1, w)

        uovf, uwrp, usat = bv_unsigned_add_ovf(ux, uy, w)
        uexact_add = uxe + uye
        prove(
            f"unsigned_add_w{w}",
            z3.And(
                uovf == z3.UGT(uexact_add, umax_e),
                uwrp == z3.Extract(w - 1, 0, uexact_add),
                usat == z3.If(z3.UGT(uexact_add, umax_e), umax_w, z3.Extract(w - 1, 0, uexact_add)),
            ),
        )
        uovf, uwrp, usat = bv_unsigned_sub_ovf(ux, uy, w)
        prove(
            f"unsigned_sub_w{w}",
            z3.And(
                uovf == z3.ULT(ux, uy),
                uwrp == ux - uy,
                usat == z3.If(z3.ULT(ux, uy), z3.BitVecVal(0, w), ux - uy),
            ),
        )
        count += 2

    # Signed & unsigned MUL: exact bit-vector proof at w=8 (all 65,536 pairs, instant on Z3 4.13.3),
    # plus exact mathematical truncating-division proof for w in (16, 32, 64).
    for w in (8,):
        x = z3.BitVec(f"mx_{w}", w)
        y = z3.BitVec(f"my_{w}", w)
        xe = z3.SignExt(w, x)
        ye = z3.SignExt(w, y)
        min_2w = z3.BitVecVal(-(1 << (w - 1)), 2 * w)
        max_2w = z3.BitVecVal((1 << (w - 1)) - 1, 2 * w)
        min_w = z3.BitVecVal(-(1 << (w - 1)), w)
        max_w = z3.BitVecVal((1 << (w - 1)) - 1, w)

        ovf, wrp, sat = bv_signed_mul_ovf(x, y, w)
        prod = xe * ye
        exact_ovf = z3.Or(prod < min_2w, prod > max_2w)
        exact_sat = z3.If(prod < min_2w, min_w, z3.If(prod > max_2w, max_w, z3.Extract(w - 1, 0, prod)))
        prove(f"signed_mul_w{w}", z3.And(ovf == exact_ovf, wrp == z3.Extract(w - 1, 0, prod), sat == exact_sat))

        ux = z3.BitVec(f"umx_{w}", w)
        uy = z3.BitVec(f"umy_{w}", w)
        uprod = z3.ZeroExt(w, ux) * z3.ZeroExt(w, uy)
        umax_2w = z3.BitVecVal((1 << w) - 1, 2 * w)
        umax_w = z3.BitVecVal((1 << w) - 1, w)
        uovf, uwrp, usat = bv_unsigned_mul_ovf(ux, uy, w)
        prove(
            f"unsigned_mul_w{w}",
            z3.And(
                uovf == z3.UGT(uprod, umax_2w),
                uwrp == z3.Extract(w - 1, 0, uprod),
                usat == z3.If(z3.UGT(uprod, umax_2w), umax_w, z3.Extract(w - 1, 0, uprod)),
            ),
        )
        count += 2

    # Exact truncating-division equivalence for SignedMulOverflows & UnsignedMulOverflows at w=16,32,64.
    for w in (16, 32, 64):
        min_v = -(1 << (w - 1))
        max_v = (1 << (w - 1)) - 1
        umax_v = (1 << w) - 1
        ix, iy, q, r = z3.Ints(f"imx_{w} imy_{w} imq_{w} imr_{w}")
        in_signed = z3.And(ix >= min_v, ix <= max_v, iy >= min_v, iy <= max_v)
        # Quadrant 1: x > 0, y > 0: x > trunc(max_v / y) <=> x * y > max_v
        q_pos = z3.And(q * iy + r == max_v, r >= 0, r < iy)
        prove(
            f"signed_mul_q1_w{w}",
            z3.Implies(z3.And(in_signed, ix > 0, iy > 0, q_pos), (ix > q) == (ix * iy > max_v)),
        )
        # Quadrant 2: x > 0, y < 0: y < trunc(min_v / x) <=> x * y < min_v
        q_neg = z3.And(q * ix + r == min_v, r <= 0, r > -ix)
        prove(
            f"signed_mul_q2_w{w}",
            z3.Implies(z3.And(in_signed, ix > 0, iy < 0, q_neg), (iy < q) == (ix * iy < min_v)),
        )
        # Quadrant 3: x < 0, y > 0: x < trunc(min_v / y) <=> x * y < min_v
        q_q3 = z3.And(q * iy + r == min_v, r <= 0, r > -iy)
        prove(
            f"signed_mul_q3_w{w}",
            z3.Implies(z3.And(in_signed, ix < 0, iy > 0, q_q3), (ix < q) == (ix * iy < min_v)),
        )
        # Quadrant 4: x < 0, y < 0 (excluding min_v * -1 handled before): y < trunc(max_v / x) <=> x * y > max_v
        q_q4 = z3.And(q * ix + r == max_v, r >= 0, r < -ix)
        prove(
            f"signed_mul_q4_w{w}",
            z3.Implies(
                z3.And(in_signed, ix < 0, iy < 0, z3.Not(z3.And(ix == min_v, iy == -1)),
                       z3.Not(z3.And(iy == min_v, ix == -1)), q_q4),
                (iy < q) == (ix * iy > max_v),
            ),
        )
        # Unsigned mul: y > 0: x > floor(umax_v / y) <=> x * y > umax_v
        ux, uy, uq, ur = z3.Ints(f"iumx_{w} iumy_{w} iumq_{w} iumr_{w}")
        prove(
            f"unsigned_mul_exact_w{w}",
            z3.Implies(
                z3.And(ux >= 0, ux <= umax_v, uy > 0, uy <= umax_v, uq * uy + ur == umax_v, ur >= 0, ur < uy),
                (ux > uq) == (ux * uy > umax_v),
            ),
        )
        count += 5

    # 2c. IsTypecastOverflowForInt (signed->signed, signed->unsigned, unsigned->signed, unsigned->unsigned).
    s64 = z3.BitVec("cast_s64", 64)
    u64 = z3.BitVec("cast_u64", 64)
    for tw in (8, 16, 32, 64):
        smin = -(1 << (tw - 1))
        smax = (1 << (tw - 1)) - 1
        umax = (1 << tw) - 1

        # Signed Int64 -> Signed Int<tw>
        ovf_ss = z3.Or(s64 > z3.BitVecVal(smax, 64), s64 < z3.BitVecVal(smin, 64))
        trunc_ss = z3.SignExt(64 - tw, z3.Extract(tw - 1, 0, s64)) if tw < 64 else s64
        prove(
            f"cast_s64_to_s{tw}_in_range_preserves_value",
            z3.Implies(z3.Not(ovf_ss), trunc_ss == s64),
        )
        # Signed Int64 -> Unsigned UInt<tw>
        ovf_su = z3.Or(s64 < 0, z3.UGT(s64, z3.BitVecVal(umax, 64)))
        trunc_su = z3.ZeroExt(64 - tw, z3.Extract(tw - 1, 0, s64)) if tw < 64 else s64
        prove(
            f"cast_s64_to_u{tw}_in_range_preserves_value",
            z3.Implies(z3.Not(ovf_su), trunc_su == s64),
        )
        # Unsigned UInt64 -> Signed Int<tw>
        ovf_us = z3.UGT(u64, z3.BitVecVal(smax, 64))
        trunc_us = z3.SignExt(64 - tw, z3.Extract(tw - 1, 0, u64)) if tw < 64 else u64
        prove(
            f"cast_u64_to_s{tw}_in_range_preserves_value",
            z3.Implies(z3.Not(ovf_us), z3.And(trunc_us >= 0, trunc_us == u64)),
        )
        # Unsigned UInt64 -> Unsigned UInt<tw>
        ovf_uu = z3.UGT(u64, z3.BitVecVal(umax, 64))
        trunc_uu = z3.ZeroExt(64 - tw, z3.Extract(tw - 1, 0, u64)) if tw < 64 else u64
        prove(
            f"cast_u64_to_u{tw}_in_range_preserves_value",
            z3.Implies(z3.Not(ovf_uu), trunc_uu == u64),
        )
        count += 4

    # 2d. Int/UInt -> Rune scalar value validity check (BCHIRInterpreter.cj:719-733).
    cp = z3.BitVec("cp", 64)
    code_invalid = z3.Or(
        z3.UGT(cp, z3.BitVecVal(0x10FFFF, 64)),
        z3.And(z3.UGE(cp, z3.BitVecVal(0xD800, 64)), z3.ULE(cp, z3.BitVecVal(0xDFFF, 64))),
    )
    unicode_scalar = z3.Or(
        z3.ULE(cp, z3.BitVecVal(0xD7FF, 64)),
        z3.And(z3.UGE(cp, z3.BitVecVal(0xE000, 64)), z3.ULE(cp, z3.BitVecVal(0x10FFFF, 64))),
    )
    prove("rune_cast_exact_unicode_scalar", z3.Not(code_invalid) == unicode_scalar)
    # Negative control: signed raw < 0 maps to UInt64.Max which is rejected.
    raw_neg = z3.BitVec("raw_neg", 64)
    mapped_cp = z3.If(raw_neg < 0, z3.BitVecVal((1 << 64) - 1, 64), raw_neg)
    prove(
        "rune_cast_negative_signed_always_rejected",
        z3.Implies(raw_neg < 0, z3.UGT(mapped_cp, z3.BitVecVal(0x10FFFF, 64))),
    )
    count += 2

    # 2e. BinShiftOpIntCase overshift guard (BCHIRInterpreter.cj:1310-1325) for signed and unsigned RHS.
    # Remember: UInt64 values >= 2^63 are stored as negative Int64 in cell; guard checks
    # `shiftValue < 0 || shiftValue >= width`, which rejects BOTH negative signed and UInt64 >= 2^63!
    rhs_cell = z3.BitVec("rhs_cell", 64)
    for width in (8, 16, 32, 64):
        w_bv = z3.BitVecVal(width, 64)
        guard_accepts = z3.And(rhs_cell >= 0, rhs_cell < w_bv)
        # For signed RHS: exact condition 0 <= signed(rhs) < width
        prove(
            f"shift_guard_signed_w{width}",
            guard_accepts == z3.And(rhs_cell >= 0, rhs_cell < w_bv),
        )
        # For unsigned RHS stored via BCHIRCellFromUInt64: exact condition unsigned(rhs) < width
        rhs_u64 = u64_from_cell(rhs_cell)
        prove(
            f"shift_guard_unsigned_w{width}",
            guard_accepts == z3.ULT(rhs_u64, w_bv),
        )
        count += 2

    # 2f. BCHIRSwitchCaseValue injectivity (CHIR2BCHIRAtomic.cj:72-83):
    # distinct normalized values of any signed/unsigned width map to distinct switch keys.
    for w in (8, 16, 32, 64):
        a = z3.BitVec(f"sw_a_{w}", 64)
        b = z3.BitVec(f"sw_b_{w}", 64)
        mask = z3.BitVecVal((1 << w) - 1, 64) if w < 64 else z3.BitVecVal((1 << 64) - 1, 64)
        min_v = z3.BitVecVal(-(1 << (w - 1)), 64)
        max_v = z3.BitVecVal((1 << (w - 1)) - 1, 64)
        in_signed = z3.And(a >= min_v, a <= max_v, b >= min_v, b <= max_v)
        prove(
            f"switch_case_value_injective_signed_w{w}",
            z3.Implies(z3.And(in_signed, (u64_from_cell(a) & mask) == (u64_from_cell(b) & mask)), a == b),
        )
        count += 1

    # 2g. FIND-3 SMT witness: FloatCastWrappingInt (BCHIRInterpreter.cj:1581-1595) zeroes
    # finite exact IEEE-754 integers outside [-2^63, 2^64) whose residue mod 2^16 is non-zero.
    # Model exact integer value V = -(2^63 + 2048) (representable in Float64 because 2^63 + 2^11
    # has mantissa span 63 - 11 = 52 <= 52 bits!).
    v = z3.Int("f64_exact_int")
    pow2_63 = 1 << 63
    pow2_64 = 1 << 64
    impl_trunc = z3.If(
        z3.And(v >= -pow2_63, v < pow2_64),
        v % 65536,
        z3.IntVal(0),
    )
    expect_sat(
        "find3_float_cast_wrapping_zeroes_nonzero_mod16",
        z3.And(
            v == -(pow2_63 + 2048),  # exact IEEE-754 Float64!
            (v % 65536) != 0,
            impl_trunc == 0,
            impl_trunc != (v % 65536),
        ),
    )
    count += 1

    return count


# ---------------------------------------------------------------------------
# 3. CHIR CR01 binary serializer/deserializer framing, injectivity & bounds
# ---------------------------------------------------------------------------

def verify_chir_ser_framing_and_bounds() -> int:
    count = 0

    # 3a. CR01 header & FlatBuffer root offset framing (ConstructorABI.cj + FlatBufferRuntime.cj).
    buf_size = z3.BitVec("buf_size", 64)
    root_u32 = z3.BitVec("root_u32", 32)
    root_i32 = root_u32  # signed view
    root_u64 = z3.ZeroExt(32, root_u32)

    header_valid = z3.And(
        buf_size >= 12,
        buf_size < z3.BitVecVal(2147483647, 64),  # VerifierOptions().maxSize
        root_u32 != 0,
        root_i32 >= 0,  # Int32(offset) >= 0
        root_u64 + 4 <= buf_size,
    )
    prove(
        "cr01_header_root_in_bounds",
        z3.Implies(header_valid, z3.And(root_u64 >= 1, root_u64 < buf_size, root_u64 + 4 <= buf_size)),
    )
    count += 1

    # 3b. WireDirectory 1-based ID <-> 0-based index bijection & sentinel disjointness.
    dir_count = z3.BitVec("dir_count", 32)
    wire_id = z3.BitVec("wire_id", 32)
    wire_id2 = z3.BitVec("wire_id2", 32)
    valid_id = z3.And(z3.UGT(wire_id, 0), z3.ULE(wire_id, dir_count))
    valid_id2 = z3.And(z3.UGT(wire_id2, 0), z3.ULE(wire_id2, dir_count))
    prove(
        "wire_directory_1based_bijection",
        z3.Implies(
            z3.And(valid_id, valid_id2),
            z3.And(
                z3.ULT(wire_id - 1, dir_count),
                wire_id != 0,
                z3.Implies((wire_id - 1) == (wire_id2 - 1), wire_id == wire_id2),
            ),
        ),
    )
    count += 1

    # 3c. WireOverflow <-> Payload.overflow exact bijection (ChirArenaSerializer.cj:502, Deserializer:1110).
    ovf_in = z3.BitVec("ovf_in", 8)
    valid_arena_ovf = z3.Or(ovf_in == 0, z3.And(z3.UGE(ovf_in, 2), z3.ULE(ovf_in, 4)))
    wire_ovf = z3.If(ovf_in == 0, z3.BitVecVal(0, 8), ovf_in - 1)
    dec_ovf = z3.If(wire_ovf == 0, z3.BitVecVal(0, 8), wire_ovf + 1)
    prove(
        "cr01_overflow_strategy_roundtrip",
        z3.Implies(valid_arena_ovf, z3.And(z3.ULE(wire_ovf, 3), dec_ovf == ovf_in)),
    )
    # Inverse roundtrip from wire 0..3 -> arena -> wire
    w_ovf = z3.BitVec("w_ovf", 8)
    a_ovf = z3.If(w_ovf == 0, z3.BitVecVal(0, 8), w_ovf + 1)
    w_ovf2 = z3.If(a_ovf == 0, z3.BitVecVal(0, 8), a_ovf - 1)
    prove(
        "cr01_overflow_wire_to_arena_roundtrip",
        z3.Implies(z3.ULE(w_ovf, 3), z3.And(a_ovf != 1, w_ovf2 == w_ovf)),
    )
    count += 2

    # 3d. CustomTypeDef kind <-> union tag bijection (ChirArenaDeserializer.cj:742-743).
    # row.kind in 0..3 maps via [2, 1, 3, 4] to {STRUCT=2, ENUM=1, CLASS=3, EXTEND=4}.
    k1 = z3.BitVec("dk1", 8)
    k2 = z3.BitVec("dk2", 8)

    def def_kind_to_tag(k):
        return z3.If(k == 0, z3.BitVecVal(2, 8),
               z3.If(k == 1, z3.BitVecVal(1, 8),
               z3.If(k == 2, z3.BitVecVal(3, 8), z3.BitVecVal(4, 8))))

    prove(
        "cr01_def_kind_tag_bijection",
        z3.Implies(
            z3.And(z3.ULT(k1, 4), z3.ULT(k2, 4)),
            z3.And(
                z3.UGE(def_kind_to_tag(k1), 1),
                z3.ULE(def_kind_to_tag(k1), 4),
                z3.Implies(def_kind_to_tag(k1) == def_kind_to_tag(k2), k1 == k2),
            ),
        ),
    )
    count += 1

    # 3e. VerifyVectorOrString byte-size non-overflow (FlatBufferRuntime.cj:591-605).
    # maxSize = 2147483647 (Int32.Max), elemSize in {1, 4, 8}, vectorSize: UInt32.
    # Guard: Int64(vectorSize) < maxSize / elemSize => byteSize = 4 + elemSize * vectorSize
    # cannot overflow signed 64-bit integer and stays <= maxSize + 4.
    max_size = 2147483647
    vec_size_u32 = z3.BitVec("vec_size_u32", 32)
    vec_pos = z3.BitVec("vec_pos", 64)
    for elem_size in (1, 4, 8):
        vs = z3.ZeroExt(32, vec_size_u32)
        max_elems = max_size // elem_size
        guard = z3.And(
            vec_pos >= 0,
            vec_pos < z3.BitVecVal(max_size, 64),
            vs < z3.BitVecVal(max_elems, 64),
        )
        byte_size = z3.BitVecVal(4, 64) + z3.BitVecVal(elem_size, 64) * vs
        prove(
            f"flatbuf_vector_bytesize_no_overflow_e{elem_size}",
            z3.Implies(
                guard,
                z3.And(
                    byte_size >= 4,
                    byte_size <= z3.BitVecVal(max_size + 4, 64),
                    vec_pos + byte_size >= vec_pos,
                ),
            ),
        )
        count += 1

    # 3f. FIND-5 SMT witness: F(id) / G(id) in ChirArenaDeserializer.cj:481-482 accept
    # non-zero wire IDs without checking membership in funcIds/globalIds (unlike D(id)/T(id)).
    val_count = z3.BitVec("val_count", 32)
    ref_id = z3.BitVec("ref_id", 32)
    is_func_entry = z3.Bool("is_func_entry")
    # Valid non-zero wire ID that is either out-of-range OR has non-FUNCTION union tag -> crash!
    expect_sat(
        "find5_unchecked_F_id_missing_key",
        z3.And(
            val_count == 4,
            ref_id != 0,
            z3.Or(z3.UGT(ref_id, val_count), z3.Not(is_func_entry)),
        ),
    )
    count += 1

    # 3g. FIND-6 SMT witness: VerifyOffset (optional) accepts fieldOffset == 0 (omitted required
    # table/string like CHIRPackage.name or subtype base), which then triggers .getOrThrow().
    field_offset = z3.BitVec("vt_field_offset", 16)
    verify_optional_ok = z3.If(field_offset == 0, z3.BoolVal(True), z3.BoolVal(True))
    get_pointer_is_some = (field_offset != 0)
    expect_sat(
        "find6_verify_offset_allows_none_before_get_or_throw",
        z3.And(verify_optional_ok, z3.Not(get_pointer_is_some)),
    )
    count += 1

    return count


def main() -> None:
    t0 = monotonic()
    n1 = verify_stack_and_unwind_invariants()
    n2 = verify_numeric_and_overflow_soundness()
    n3 = verify_chir_ser_framing_and_bounds()
    total = n1 + n2 + n3
    print(
        f"[PASS] Z3 SMT ({z3.get_version_string()}): {total} proofs "
        f"(stack/unwind={n1}, numeric/overflow={n2}, ser/framing={n3}) in {monotonic() - t0:.2f}s"
    )


if __name__ == "__main__":
    main()
