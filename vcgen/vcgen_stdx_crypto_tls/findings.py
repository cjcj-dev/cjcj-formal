#!/usr/bin/env python3
"""Z3 witnesses for the source defects in FINDINGS.md.

Each entry pins the quoted source text to its line, then solves a small handwritten model of that text:
the current code must have a counterexample (SAT) and the recommended fix must have none (UNSAT).
"""
import sys
from pathlib import Path

import z3 as z

from inventory import ROOT

SRC = ROOT / "src/stdx/net/tls/native"
W = 64
bv = lambda n, w=W: z.BitVec(n, w)
ones = z.BitVecVal(0xFFFFFFFF, 32)


def ctlt():
    a, b = bv("a"), bv("b")
    want = z.If(z.ULT(a, b), ones, z.BitVecVal(0, 32))
    cur = 0 - z.Extract(31, 0, z.LShR(a - b, 63) & 1)
    fix = 0 - z.Extract(31, 0, z.LShR(a ^ ((a ^ b) | ((a - b) ^ b)), 63) & 1)
    return [a == 1 << 63, b == 0, cur != want], [fix != want], [a, b, cur]


def ctselect():
    m, a, b = bv("mask", 32), bv("a"), bv("b")
    want = z.If(m != 0, a, b)
    sel = lambda bit: ((0 - z.ZeroExt(32, bit)) & a) | (~(0 - z.ZeroExt(32, bit)) & b)
    cur, fix = sel(m & 1), sel(z.LShR(m | (0 - m), 31))
    return [m == 2, a == 1, b == 0, cur != want], [fix != want], [m, a, b, cur]


def import_rsa():
    n_ok, e_ok, fix = z.Bools("get_BN_N_ok get_BN_E_ok freed_on_fallback")
    owned = z.And(n_ok, z.Not(z.And(n_ok, e_ok)), z.Not(fix))  # live bnN on the octet-string fallback
    return [z.Not(fix), owned], [fix, owned], [n_ok, e_ok]


def rsa_capacity():
    cap, mod = bv("caller_capacity"), bv("modlen")
    eff = z.If(cap == 0, mod, cap)
    pre = z.UGT(mod, 0)
    return [pre, mod == 256, z.UGE(eff, mod), z.ULT(cap, mod)], [pre, z.UGE(cap, mod), z.ULT(cap, mod)], [cap, mod, eff]


def prehash():
    n, h = bv("message_length"), bv("digest_length")
    raw, skip = z.Bool("digest_sign_raw_message"), n == h
    return [raw, h == 32, skip], [raw, z.And(z.Not(raw), skip)], [n, h, raw]


CASES = [
    ("W1_ct_lt_size_t", ctlt, [("provider_asymcipher.c", 118, "size_t diff = a - b;"), ("provider_asymcipher.c", 119, "diff >> (sizeof(size_t) * 8 - 1)")]),
    ("W2_ct_select_mask", ctselect, [("provider_asymcipher.c", 145, "(size_t)(mask & 1u)")]),
    ("W3_import_rsa_bn_leak", import_rsa, [("provider_keymgt.c", 119, "DYN_OSSL_PARAM_get_BN(pN, &bnN, dynMsg) && DYN_OSSL_PARAM_get_BN(pE, &bnE, dynMsg)")]),
    ("W4_rsa_zero_capacity", rsa_capacity, [("provider_signature.c", 973, "if (sigsize == 0)"), ("provider_signature.c", 974, "sigsize = modlen;")]),
    ("W5_rsa_digest_sign_prehash", prehash, [("provider_signature.c", 829, "if (tbslen == expectedLen)"), ("provider_signature.c", 1358, "return KeylessSigSign(vctx, sig, siglen, sigsize, data, datalen);")]),
]


def check(cs):
    s = z.Solver()
    s.set(timeout=5000)
    s.add(*cs)
    return s.check(), s


def main():
    bad = 0
    for name, model, quotes in CASES:
        for f, line, text in quotes:
            rows = (SRC / f).read_text().split("\n")
            if text not in rows[line - 1]:
                bad += 1
                print(f"[FAIL] {name}: {f}:{line} is not {text!r}; found at {[i + 1 for i, r in enumerate(rows) if text in r]}")
        cur, fix, show = model()
        r, s = check(cur)
        q, _ = check(fix)
        bad += r != z.sat or q != z.unsat
        vals = ", ".join(f"{v if z.is_const(v) else 'result'}={s.model().eval(v, True)}" for v in show) if r == z.sat else "-"
        print(f"[FINDING] {name}: current z3 {r} [{vals}]; recommended fix z3 {q}")
    print("PASS" if not bad else f"FAIL {bad}")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
