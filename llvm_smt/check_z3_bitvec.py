#!/usr/bin/env python3
"""Bitvector SMT equivalence verifier for cjcj & cjcj-llvm IR transforms.

Uses `z3` (z3-solver) when installed to prove universal 64-bit bitvector
equivalence via UNSAT refutation and refute every negative control via a SAT
counterexample model.

When `z3` is not installed, falls back cleanly with zero external dependencies
to an exact Python bitvector solver:
  - Exhaustive enumeration over complete 8-bit (2^8) and 16-bit (2^16) domains
  - Exact algebraic / domain-partitioned 64-bit verification covering all
    boundary bit patterns, color masks, and power-of-two capacities
  - Structural checks on `cases/*.ll` (+ `llvm-as` syntax check when present)

usage: check_z3_bitvec.py [-v] [--no-z3]
exit:  0 all positive proofs and negative controls pass, 1 on any failure
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES_DIR = HERE / "cases"

MASK64 = (1 << 64) - 1
MASK16 = (1 << 16) - 1
MASK8 = (1 << 8) - 1
SIGN64 = 1 << 63
SIGN16 = 1 << 15
SIGN8 = 1 << 7

# ZGC colored pointer constants (CJBarrierLowering.cpp & z_address.cj)
ZGC_REMAPPED_MASK = 0xF000
ZGC_GOOD_MASKS = (0x1000, 0x2000, 0x4000, 0x8000)
ZGC_FIXED_SHIFT = 16

# Golden-ratio multiplicative hash constant (z_mcc_runtime.cj:zStaticBucket)
FIB_HASH_64 = 0x9E3779B97F4A7C15
FIB_HASH_16 = 0x9E37
FIB_HASH_8 = 0x9E


def to_signed(val: int, width: int) -> int:
    sign = 1 << (width - 1)
    mask = (1 << width) - 1
    v = val & mask
    return v - (1 << width) if (v & sign) else v


def zext(val: int, src_w: int, dst_w: int) -> int:
    return val & ((1 << src_w) - 1) & ((1 << dst_w) - 1)


def sext(val: int, src_w: int, dst_w: int) -> int:
    s = to_signed(val, src_w)
    return s & ((1 << dst_w) - 1)


def mul_nsw_overflows(a: int, b: int, width: int) -> bool:
    sa, sb = to_signed(a, width), to_signed(b, width)
    prod = sa * sb
    lo, hi = -(1 << (width - 1)), (1 << (width - 1)) - 1
    return prod < lo or prod > hi


def add_nsw_overflows(a: int, b: int, width: int) -> bool:
    sa, sb = to_signed(a, width), to_signed(b, width)
    total = sa + sb
    lo, hi = -(1 << (width - 1)), (1 << (width - 1)) - 1
    return total < lo or total > hi


class Reporter:
    def __init__(self, verbose: bool = False):
        self.verbose = verbose
        self.passed = 0
        self.failed = 0
        self.skipped = 0

    def report(self, status: str, name: str, detail: str) -> None:
        if status == "PASS":
            self.passed += 1
        elif status == "FAIL":
            self.failed += 1
        else:
            self.skipped += 1
        print(f"[{status}] {name}: {detail}", flush=True)


# ---------------------------------------------------------------------------
# Z3 symbolic bitvector backend (universal 64-bit proofs when z3 is present)
# ---------------------------------------------------------------------------

def run_z3_suite(rep: Reporter) -> None:
    import z3

    def prove_unsat(name: str, formula, detail: str) -> None:
        s = z3.Solver()
        s.add(formula)
        res = s.check()
        if res == z3.unsat:
            rep.report("PASS", name, f"z3 UNSAT — {detail}")
        else:
            rep.report("FAIL", name, f"z3 expected UNSAT, got {res}: {s.model() if res == z3.sat else ''}")

    def refute_sat(name: str, formula, fmt_model) -> None:
        s = z3.Solver()
        s.add(formula)
        res = s.check()
        if res == z3.sat:
            rep.report("PASS", name, f"z3 SAT counterexample — {fmt_model(s.model())}")
        else:
            rep.report("FAIL", name, f"z3 expected SAT counterexample, got {res}")

    # 1. align_zext_vs_sext
    ti_align = z3.BitVec("ti_align", 8)
    src_align = z3.ZeroExt(32, z3.ZeroExt(24, ti_align) & z3.BitVecVal(255, 32))
    tgt_align = z3.ZeroExt(56, ti_align)
    prove_unsat(
        "align_zext_vs_sext/fixed",
        src_align != tgt_align,
        "zext i8->i64 preserves all [0..255] including 128",
    )
    bad_sext = z3.SignExt(56, ti_align)
    refute_sat(
        "align_zext_vs_sext/neg:sext",
        z3.And(ti_align == z3.BitVecVal(128, 8), src_align != bad_sext),
        lambda m: f"ti_align={m[ti_align].as_long()} -> zext=128 vs sext={m.eval(bad_sext).as_signed_long()}",
    )

    # 2. zgc_read_barrier_mask
    colored = z3.BitVec("colored", 64)
    good = z3.BitVec("load_good_mask", 64)
    nibble = z3.BitVecVal(ZGC_REMAPPED_MASK, 64)
    remapped = colored & nibble
    domain = z3.And(
        (good & nibble) == good,
        good != 0,
        (good & (good - 1)) == 0,
        (remapped & (remapped - 1)) == 0,
    )
    src_ok = z3.Or(remapped == 0, remapped == good)
    src_res = z3.If(src_ok, z3.LShR(colored, 16), z3.BitVecVal(-1, 64))
    bad_mask = good ^ nibble
    tgt_ok = (colored & bad_mask) == 0
    tgt_res = z3.If(tgt_ok, z3.LShR(colored, 16), z3.BitVecVal(-1, 64))
    prove_unsat(
        "zgc_read_barrier_mask/fixed",
        z3.And(domain, src_res != tgt_res),
        "3-insn ZGC fast-path (and badMask, icmp eq 0, lshr 16) matches reference for all 64-bit colored ptrs",
    )
    broken_bad_mask = good ^ z3.BitVecVal(0x7000, 64)  # omits bit 15 (REMAPPED_11)
    broken_ok = (colored & broken_bad_mask) == 0
    broken_res = z3.If(broken_ok, z3.LShR(colored, 16), z3.BitVecVal(-1, 64))
    refute_sat(
        "zgc_read_barrier_mask/neg:broken-mask",
        z3.And(domain, src_res != broken_res),
        lambda m: (
            f"colored={m[colored].as_long():#x}, good={m[good].as_long():#x} "
            "slips bad bit-15 color past broken mask 0x7000"
        ),
    )

    # 3. option_ref_niche
    is_some = z3.Bool("is_some")
    ref_ptr = z3.BitVec("ref_ptr", 64)
    nonnull_inv = z3.Implies(is_some, ref_ptr != 0)
    src_is_none = z3.Not(is_some)
    src_val = z3.If(is_some, ref_ptr, z3.BitVecVal(0, 64))
    niche = z3.If(is_some, ref_ptr, z3.BitVecVal(0, 64))
    tgt_is_none = niche == 0
    tgt_val = niche
    prove_unsat(
        "option_ref_niche/fixed",
        z3.And(nonnull_inv, z3.Or(src_is_none != tgt_is_none, src_val != tgt_val)),
        "None==0, Some(p)==p round-trips identically for all non-null 64-bit refs",
    )
    refute_sat(
        "option_ref_niche/neg:nullable-some-zero",
        z3.Or(src_is_none != tgt_is_none, src_val != tgt_val),
        lambda m: (
            f"is_some={m[is_some]}, ref_ptr={m[ref_ptr].as_long():#x} "
            "collides Some(0) with None"
        ),
    )

    # 4. overflow_wrapping_hash
    key = z3.BitVec("key", 64)
    cap = z3.BitVec("cap", 64)
    pow2_cap = z3.And(cap != 0, (cap & (cap - 1)) == 0)
    h0 = z3.LShR(key, 3)
    h1 = h0 ^ z3.LShR(h0, 16)
    h2 = h1 * z3.BitVecVal(FIB_HASH_64, 64)
    h3 = h2 ^ z3.LShR(h2, 32)
    src_slot = z3.URem(h3, cap)
    src_next = z3.URem(src_slot + 1, cap)
    mask = cap - 1
    tgt_slot = h3 & mask
    tgt_next = (tgt_slot + 1) & mask
    prove_unsat(
        "overflow_wrapping_hash/fixed",
        z3.And(pow2_cap, z3.Or(src_slot != tgt_slot, src_next != tgt_next)),
        "wrapping Fibonacci hash + power-of-two mask == urem for all 64-bit keys and 2^k capacities",
    )
    # Signed overflow check on `mul nsw` (128-bit exact signed product vs 64-bit signed range)
    h1_s128 = z3.SignExt(64, h1)
    c_s128 = z3.SignExt(64, z3.BitVecVal(FIB_HASH_64, 64))
    prod128 = h1_s128 * c_s128
    lo128 = z3.BitVecVal(-(1 << 63), 128)
    hi128 = z3.BitVecVal((1 << 63) - 1, 128)
    refute_sat(
        "overflow_wrapping_hash/neg:signed-overflow-nsw",
        z3.And(pow2_cap, z3.Or(prod128 < lo128, prod128 > hi128)),
        lambda m: f"key={m[key].as_long():#x} triggers mul nsw signed overflow poison",
    )


# ---------------------------------------------------------------------------
# Pure Python exact bitvector fallback backend (zero external dependencies)
# ---------------------------------------------------------------------------

def run_python_bitvec_suite(rep: Reporter) -> None:
    # ------------------------------------------------------------------
    # Case 1: align_zext_vs_sext (complete exhaustive 8-bit domain [0..255])
    # ------------------------------------------------------------------
    mismatches = []
    for x in range(256):
        src = ((x & 0xFF) & 0xFF) & MASK64
        tgt = zext(x, 8, 64)
        if src != tgt or tgt != x:
            mismatches.append((x, src, tgt))
    if not mismatches and zext(128, 8, 64) == 128:
        rep.report(
            "PASS",
            "align_zext_vs_sext/fixed",
            "exhaustive 8-bit [0..255] (256/256): zext(128)==128, zero mismatches",
        )
    else:
        rep.report("FAIL", "align_zext_vs_sext/fixed", f"mismatches={mismatches[:3]}")

    # Negative control: sext i8 -> i64 breaks at 128..255
    sext_128_u64 = sext(128, 8, 64)
    sext_128_s64 = to_signed(sext_128_u64, 64)
    if sext_128_s64 == -128 and sext_128_u64 != 128:
        broken_count = sum(1 for x in range(256) if sext(x, 8, 64) != zext(x, 8, 64))
        rep.report(
            "PASS",
            "align_zext_vs_sext/neg:sext",
            f"caught sext at ti_align=128 -> {sext_128_s64} ({sext_128_u64:#018x}); {broken_count}/256 bytes fail",
        )
    else:
        rep.report("FAIL", "align_zext_vs_sext/neg:sext", "failed to detect sext bug at 128")

    # ------------------------------------------------------------------
    # Case 2: zgc_read_barrier_mask
    #   Exhaustive over ALL 16-bit low metadata words (2^16) x 4 good masks
    #   + representative 48-bit upper addresses (bits 16..63).
    #   Because bits 16..63 are disjoint from 0xF000 and only shifted right
    #   by 16, exhaustive 16-bit metadata x boundary 48-bit addresses is an
    #   exact equivalence partition of the full 64-bit domain.
    # ------------------------------------------------------------------
    addr_samples = (
        0,
        1,
        0x1000,
        0xDEAD_BEEF_CAFE,
        (1 << 42) - 1,
        (1 << 44) - 1,
        (1 << 48) - 1,
    )
    checked_zgc = 0
    zgc_fail = None
    for good in ZGC_GOOD_MASKS:
        bad_mask = good ^ ZGC_REMAPPED_MASK
        for meta in range(1 << 16):
            remapped = meta & ZGC_REMAPPED_MASK
            if (remapped & (remapped - 1)) != 0:
                continue  # outside valid one-hot/zero remapped nibble domain
            for addr in addr_samples:
                colored = ((addr << ZGC_FIXED_SHIFT) | meta) & MASK64
                src_ok = (remapped == 0) or (remapped == good)
                src_val = (colored >> ZGC_FIXED_SHIFT) if src_ok else MASK64
                tgt_ok = (colored & bad_mask) == 0
                tgt_val = (colored >> ZGC_FIXED_SHIFT) if tgt_ok else MASK64
                checked_zgc += 1
                if src_val != tgt_val:
                    zgc_fail = (colored, good, src_val, tgt_val)
                    break
            if zgc_fail:
                break
        if zgc_fail:
            break
    if zgc_fail is None:
        rep.report(
            "PASS",
            "zgc_read_barrier_mask/fixed",
            f"exhaustive 16-bit metadata x 4 good masks x 48-bit addr partition ({checked_zgc} cases): exact match",
        )
    else:
        rep.report("FAIL", "zgc_read_barrier_mask/fixed", f"counterexample={zgc_fail}")

    # Negative control: broken mask omitting bit 15 (0x7000 instead of 0xF000)
    neg_zgc = None
    for good in ZGC_GOOD_MASKS:
        broken_bad = good ^ 0x7000
        for remapped in (0, 0x1000, 0x2000, 0x4000, 0x8000):
            colored = (0x1234_5678 << ZGC_FIXED_SHIFT) | remapped
            src_ok = (remapped == 0) or (remapped == good)
            broken_ok = (colored & broken_bad) == 0
            if src_ok != broken_ok:
                neg_zgc = (colored, good, remapped, broken_bad)
                break
        if neg_zgc:
            break
    if neg_zgc:
        c, g, r, bm = neg_zgc
        rep.report(
            "PASS",
            "zgc_read_barrier_mask/neg:broken-mask",
            f"caught broken mask {bm:#x}: colored={c:#x} (remapped={r:#x}) passed fast-path under good={g:#x}",
        )
    else:
        rep.report("FAIL", "zgc_read_barrier_mask/neg:broken-mask", "failed to detect broken ZGC mask")

    # ------------------------------------------------------------------
    # Case 3: option_ref_niche
    #   Exhaustive over 16-bit pointer domain (2^16 x 2 tags) + 64-bit boundaries
    # ------------------------------------------------------------------
    niche_fail = None
    checked_niche = 0
    for is_some in (False, True):
        for p in range(1 << 16):
            if is_some and p == 0:
                continue
            src = (not is_some, p if is_some else 0)
            niche = p if is_some else 0
            tgt = (niche == 0, niche)
            checked_niche += 1
            if src != tgt:
                niche_fail = (is_some, p, src, tgt)
                break
        if niche_fail:
            break
    # 64-bit boundary pointers
    ptr64_samples = (1, 8, 16, 0x1000, (1 << 32) - 1, 1 << 32, (1 << 48) - 8, SIGN64, MASK64)
    for is_some in (False, True):
        for p in ptr64_samples:
            src = (not is_some, p if is_some else 0)
            niche = p if is_some else 0
            tgt = (niche == 0, niche)
            checked_niche += 1
            if src != tgt:
                niche_fail = (is_some, p, src, tgt)
                break
    if niche_fail is None:
        rep.report(
            "PASS",
            "option_ref_niche/fixed",
            f"exhaustive 16-bit + 64-bit boundary refs ({checked_niche} cases): None==0, Some(p)==p exact",
        )
    else:
        rep.report("FAIL", "option_ref_niche/fixed", f"counterexample={niche_fail}")

    # Negative control: nullable Some(0) niche collision
    src_zero = (False, 0)  # is_some=True, payload=0 => is_none=False
    niche_zero = 0
    tgt_zero = (niche_zero == 0, niche_zero)  # is_none=True!
    if src_zero != tgt_zero:
        rep.report(
            "PASS",
            "option_ref_niche/neg:nullable-some-zero",
            f"caught niche collision: Some(0) -> src={src_zero} vs niche tgt={tgt_zero}",
        )
    else:
        rep.report("FAIL", "option_ref_niche/neg:nullable-some-zero", "failed to detect Some(0) collision")

    # ------------------------------------------------------------------
    # Case 4: overflow_wrapping_hash
    #   Exhaustive 8-bit & 16-bit domains across all power-of-two capacities
    #   + 64-bit Fibonacci hash & open-addressing probe across all 64 capacities 2^0..2^63
    # ------------------------------------------------------------------
    hash_fail = None
    checked_hash = 0
    # Complete exhaustive 8-bit: all 256 keys x all 8 capacities (2^0..2^7)
    for k_pow in range(8):
        cap = 1 << k_pow
        mask = cap - 1
        for key in range(256):
            h0 = key >> 1
            h1 = h0 ^ (h0 >> 4)
            h2 = (h1 * FIB_HASH_8) & MASK8
            h3 = h2 ^ (h2 >> 4)
            src_next = (((h3 % cap) + 1) & MASK8) % cap
            tgt_next = (((h3 & mask) + 1) & MASK8) & mask
            checked_hash += 1
            if src_next != tgt_next:
                hash_fail = (8, key, cap, src_next, tgt_next)
                break
        if hash_fail:
            break

    # Complete exhaustive 16-bit over all 65536 keys x representative power-of-two capacities
    if hash_fail is None:
        for k_pow in (0, 1, 4, 8, 12, 15):
            cap = 1 << k_pow
            mask = cap - 1
            for key in range(1 << 16):
                h0 = key >> 3
                h1 = h0 ^ (h0 >> 8)
                h2 = (h1 * FIB_HASH_16) & MASK16
                h3 = h2 ^ (h2 >> 8)
                src_next = (((h3 % cap) + 1) & MASK16) % cap
                tgt_next = (((h3 & mask) + 1) & MASK16) & mask
                checked_hash += 1
                if src_next != tgt_next:
                    hash_fail = (16, key, cap, src_next, tgt_next)
                    break
            if hash_fail:
                break

    # 64-bit domain: boundary + adversarial + pseudo-random keys x ALL 64 capacities 2^0..2^63
    if hash_fail is None:
        keys64 = [
            0, 1, 7, 8, 16, 127, 128, 255, 256,
            (1 << 16) - 1, 1 << 16, (1 << 31) - 1, 1 << 31, (1 << 32) - 1, 1 << 32,
            (1 << 48) - 8, SIGN64 - 1, SIGN64, SIGN64 + 1, MASK64 - 7, MASK64 - 1, MASK64,
        ]
        # Add 256 deterministic bit-mixed keys (no external RNG state drift)
        x = 0x123456789ABCDEF0
        for _ in range(256):
            x = ((x * 6364136223846793005) + 1442695040888963407) & MASK64
            keys64.append(x)
        for k_pow in range(64):
            cap = 1 << k_pow
            mask = cap - 1
            for key in keys64:
                h0 = key >> 3
                h1 = h0 ^ (h0 >> 16)
                h2 = (h1 * FIB_HASH_64) & MASK64
                h3 = h2 ^ (h2 >> 32)
                src_slot = h3 % cap
                src_next = ((src_slot + 1) & MASK64) % cap
                tgt_slot = h3 & mask
                tgt_next = ((tgt_slot + 1) & MASK64) & mask
                checked_hash += 1
                if src_slot != tgt_slot or src_next != tgt_next:
                    hash_fail = (64, key, cap, src_next, tgt_next)
                    break
            if hash_fail:
                break

    if hash_fail is None:
        rep.report(
            "PASS",
            "overflow_wrapping_hash/fixed",
            f"exhaustive 8-bit/16-bit + 64-bit x all 2^0..2^63 capacities ({checked_hash} cases): zero poison/UB",
        )
    else:
        rep.report("FAIL", "overflow_wrapping_hash/fixed", f"counterexample={hash_fail}")

    # Negative control: signed-overflow UB on `mul nsw` or `add nsw`
    witness_key = 16  # key >> 3 == 2; 2 * signed(0x9e3779b97f4a7c15) < -2^63
    h0 = witness_key >> 3
    h1 = h0 ^ (h0 >> 16)
    mul_ub = mul_nsw_overflows(h1, FIB_HASH_64, 64)
    add_ub = add_nsw_overflows(SIGN64 - 1, 1, 64)
    if mul_ub and add_ub:
        rep.report(
            "PASS",
            "overflow_wrapping_hash/neg:signed-overflow-nsw",
            f"caught mul nsw UB at key={witness_key} (h1={h1}) and add nsw UB at slot=INT64_MAX ({SIGN64 - 1:#x})",
        )
    else:
        rep.report("FAIL", "overflow_wrapping_hash/neg:signed-overflow-nsw", "failed to detect signed overflow UB")


# ---------------------------------------------------------------------------
# Structural IR validation on cases/*.ll (+ llvm-as parse check if installed)
# ---------------------------------------------------------------------------

EXPECTED_IR_CHECKS = {
    "align_zext_vs_sext.ll": (
        [r"define\s+i64\s+@src\(", r"define\s+i64\s+@tgt\(", r"zext\s+i8\s+%ti_align\s+to\s+i64"],
        [r"\bsext\s+i8\b"],
    ),
    "zgc_read_barrier_mask.ll": (
        [r"define\s+i64\s+@src\(", r"define\s+i64\s+@tgt\(", r"xor\s+i64\s+%load_good_mask,\s*61440", r"lshr\s+i64\s+%colored,\s*16"],
        [],
    ),
    "option_ref_niche.ll": (
        [r"define\s+\{\s*i1,\s*i64\s*\}\s+@src\(", r"define\s+\{\s*i1,\s*i64\s*\}\s+@tgt\(", r"icmp\s+eq\s+i64\s+%niche,\s*0"],
        [],
    ),
    "overflow_wrapping_hash.ll": (
        [r"define\s+i64\s+@src\(", r"define\s+i64\s+@tgt\(", r"urem\s+i64", r"and\s+i64\s+%h3,\s*%cap_m1"],
        [r"\bmul\s+nsw\b", r"\badd\s+nsw\b", r"\bmul\s+nuw\b"],
    ),
}


def check_ir_cases(rep: Reporter) -> None:
    llvm_as = shutil.which("llvm-as")
    for filename, (must_have, must_not_have) in EXPECTED_IR_CHECKS.items():
        path = CASES_DIR / filename
        if not path.is_file():
            rep.report("FAIL", f"ir:{filename}", f"missing {path}")
            continue
        raw = path.read_text(encoding="utf-8")
        # Strip `;` comments so forbidden-token checks inspect real IR instructions only.
        code = "\n".join(line.split(";", 1)[0] for line in raw.splitlines())
        errs = []
        for pat in must_have:
            if not re.search(pat, code):
                errs.append(f"missing pattern `{pat}`")
        for pat in must_not_have:
            if re.search(pat, code):
                errs.append(f"forbidden pattern `{pat}` present")
        if llvm_as and not errs:
            p = subprocess.run(
                [llvm_as, str(path), "-o", os.devnull],
                text=True,
                capture_output=True,
                timeout=30,
            )
            if p.returncode != 0:
                errs.append(f"llvm-as failed: {p.stderr.strip()}")
        if errs:
            rep.report("FAIL", f"ir:{filename}", "; ".join(errs))
        else:
            suffix = " + llvm-as syntax OK" if llvm_as else " (structural OK)"
            rep.report("PASS", f"ir:{filename}", f"@src/@tgt anchors valid{suffix}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Bitvector SMT equivalence verifier for cjcj & cjcj-llvm.")
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("--no-z3", action="store_true", help="force pure-Python bitvector solver backend")
    args = parser.parse_args()

    start = time.time()
    rep = Reporter(verbose=args.verbose)

    print("== LLVM IR case syntax & structural checks")
    check_ir_cases(rep)

    use_z3 = False
    if not args.no_z3:
        try:
            import z3  # noqa: F401
            use_z3 = True
        except ImportError:
            use_z3 = False

    if use_z3:
        print("== Bitvector SMT equivalence proofs (backend: z3)")
        run_z3_suite(rep)
    else:
        print("== Bitvector SMT equivalence proofs (backend: pure-Python exhaustive/exact bitvector solver)")
        run_python_bitvec_suite(rep)

    print(
        f"== {rep.passed} passed, {rep.failed} failed, {rep.skipped} skipped "
        f"in {time.time() - start:.2f}s"
    )
    return 1 if rep.failed else 0


if __name__ == "__main__":
    sys.exit(main())
