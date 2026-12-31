#!/usr/bin/env python3
"""Concrete Z3 SAT witnesses for the discrepancies recorded in FINDINGS.md (real source expressions, 5000 ms)."""
import sys
sys.dont_write_bytecode = True
import run
from engine import *
from models_cc import V, GAB, klass, r_const
def show(name, keys, thm):
    st, n, sol = refute(run.srcs(keys), thm); print(f"[{name}] z3 {st.upper()} {sorted((str(d), str(sol.model()[d])) for d in sol.model().decls()) if st == 'sat' else ''}")
def d1(r):
    i = z3.BitVec("componentIndexReadByLLVM", 64); r.assume(i == cast(r.srcs[0].const("CIT_SUPER") and r.const("CIT_SUPER"), 64).z)
    j = z3.BitVec("componentIndexWrittenByCjcj", 64); r.assume(j == cast(r_const(r, 1, "superTypeInfoIndex"), 64).z); return i == j
show("D1 CIT_SUPER", ("B", "Y"), d1)
def d2(r):
    n = z3.BitVec("length", 64); h = cast(r.text(GAB, r"const uint64_t HeaderBytes = ", DL=V(getPointerSize=lambda a: 4)), 64); seg = cast(r.const("ArrayInitSegmentSize"), 64).z
    act = z3.BitVec("actualBytes", 64); got = z3.BitVec("computedBytes", 64); r.assume(z3.And(z3.ULE(n, 1 << 20), got == h.z + n, act == cast(r.const("CJW_ARRAY_HEADER_SIZE"), 64).z + n)); return z3.Implies(z3.ULE(got, seg), z3.ULE(act, seg))
show("D2 32-bit header", ("B", "T", "W"), d2)
def d3(r): a, i, f, k = klass(r); r.assume(z3.And(z3.Not(a), f & r.const("TYPE_FLAG_HAS_FINALIZER").z != 0)); return B(r.call("isFinalizableAllocation", k))
show("D3 finalizer unknown", ("E", "O"), d3)
