#!/usr/bin/env python3
"""Wave 30 suite 1: branch models for 33 cjcj-runtime functions. Writes nothing here."""
import os
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
import models_zgc, models_loader, models_sched


def repro(fid, cons, text):
    r, m = solve(cons)
    out(r == sat, "%s reproduction: z3 %s — %s — %s" % (fid, str(r).upper(), show(m) if m else "", text))


def findings():
    byte, tag = B("byte", 8), B("returned", 32)
    r, _ = solve([tag == ZeroExt(24, byte), Or(tag < 0, tag > 255, Extract(7, 0, tag) != byte)])
    out(r == unsat, "F1 fixed: z3 %s  reflect_runtime.cj:508 zero-extends every tag byte" % str(r).upper())
    r, _ = solve([byte == 0x80, tag == SignExt(24, byte), tag < 0])
    out(r == sat, "F1 before-fix control: z3 %s  sign extension turned tag byte 128 negative" % str(r).upper())
    ds, ss, st, sib = B("dstSize"), B("srcSize"), B("structCopied"), B("siblingCopied")
    repro("F2", [ds == 16, ss == 24, st == If(UGT(ss, ds), V(0), ss), sib == If(ULT(ss, ds), ss, ds), st != sib],
          "z_mcc_barriers.cj:1129 copies nothing where the raw and reference paths clamp")
    size, stride, last = B("size", 32), B("stride", 32), B("lastOff", 32)
    repro("F3", [size == 20, stride == 8, last == UDiv(size - 1, stride) * stride, UGT(last + stride, size)],
          "z_mcc_barriers.cj:1160 backward copy ends at lastOff+stride=24")
    arg, stored = B("argSize", 32), B("stored", 8)
    r, _ = solve([ULE(arg, 255), stored == Extract(7, 0, arg), ZeroExt(24, stored) != arg])
    out(r == unsat, "narrowing candidate ruled out: z3 %s — the caller rejects argSize>255 at type_info_manager.cj:1325"
        % str(r).upper())
    repro("F5", [arg == 300, stored == Extract(7, 0, arg), ZeroExt(24, stored) != arg],
          "a byte-sized argument count turns a VArray length of 300 into 44")
    A, C, off = B("srcField"), B("dstField"), B("offset")
    repro("F6", [A == 0x1000, C == 0x9000, off == 0x200, C + off != A + off],
          "type_info_manager.cj:1093 failed allocation leaves the old self-relative offset")


bind()
if not fails:
    models_zgc.run()
    models_loader.run()
    models_sched.run()
    findings()
print("SUMMARY positive=%d rejected_controls=%d functions=%d failures=%d" % (STAT["pos"], STAT["neg"], len(BODY), len(fails)))
sys.exit(1 if fails else 0)
