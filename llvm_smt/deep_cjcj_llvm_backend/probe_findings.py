#!/usr/bin/env python3
"""Z3 counterexamples for FINDINGS.md.  The arithmetic here is transcribed by hand; each quoted source line is asserted first."""
import os, sys
from z3 import *
ROOT = os.environ.get("LLVM_ROOT", os.path.join(os.path.dirname(__file__), "../../cjcj-llvm"))
def src(f, line, text):
    got = open(f"{ROOT}/llvm/{f}", errors="replace").read().split("\n")[line-1]
    assert text in got, f"{f}:{line}: {got!r}"
def probe(name, cs, show):
    s = Solver(); s.set("timeout", 5000); s.add(cs); r = s.check(); assert r == sat, (name, r)
    m = s.model(); print(f"[SAT] {name}: " + ", ".join(f"{k}={m.eval(v, True).as_signed_long() if sg else hex(m.eval(v, True).as_long())}" for k, v, sg in show))
X = "lib/Target/X86/CangjieX86MCInstLower.cpp"; SM = "lib/CodeGen/StackMaps.cpp"
src(X, 186, "+ 8"); src(X, 188, "AllocaSize = FrameSize - NumBytes"); src(X, 190, "AllocaSize % 16"); src(X, 191, "+= 8"); src(X, 196, "NumBytes = FrameSize - AllocaSize")
st, nb = BitVecs("StackSize NumBytes", 64); a0 = st + 8 - nb; a = If(SRem(a0, 16) != 0, a0 + 8, a0); out = Extract(31, 0, st + 8 - a)
probe("F1 emitStackGrow unwind wraps", [st == 16, nb >= 0, nb <= st, UGT(out, 0x7fffffff)], [("StackSize", st, 1), ("NumBytes-CalleeSave", nb, 1), ("AllocaSize", a, 1), ("unwind NumBytes(u32)", out, 0)])
src("lib/CodeGen/CJMetadata.cpp", 467, "atoi(NumStr.c_str())")
d = BitVec("digits", 64); probe("F2 atoi out of int range", [d == 4294967297, d > 2**31-1, Extract(31, 0, d) != 0], [("decimal", d, 1), ("low32 (glibc result)", Extract(31, 0, d), 1)])
src(X, 630, "MOV64mi32"); src(X, 636, "addImm(CallFrameSize)")
c = BitVec("CallFrameSize", 32); probe("F3 MOV64mi32 sign-extends", [SignExt(32, c) != ZeroExt(32, c), c & 0x7fffffff == 0], [("CallFrameSize", c, 0), ("stored", SignExt(32, c), 0), ("intended", ZeroExt(32, c), 0)])
src("lib/Target/AArch64/AArch64InstrInfo.cpp", 134, "> 0xffff"); src("lib/Target/AArch64/CangjieAArch64AsmPrinter.cpp", 311, "unsigned CallFrameSize ="); src("lib/Target/AArch64/CangjieAArch64AsmPrinter.cpp", 274, ">> 16) & 0xffff")
v = BitVec("Metadata", 64); probe("F4 MOVK size disagreement", [UGT(v, 0xffff), LShR(Extract(31, 0, v), 16) == 0, ULE(v, 1 << 32)], [("metadata", v, 0), ("emitter sees", Extract(31, 0, v), 0)])
src(SM, 1562, "CS.second / Data.SlotSize")
o = BitVec("offset", 64); probe("F5 inexact callee-save offset", [o == -12, SRem(o, 8) != 0], [("offset", o, 1), ("recorded slot", -(o/8), 1), ("decoded magnitude", -(o/8)*8, 1)])
