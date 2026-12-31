#!/usr/bin/env python3
"""Z3 proofs of the rt_loader image-format arithmetic: cj_file_header.cj,
dynamic_loader.cj (dynResolveMetadataHeaderSymbol), macho_image.cj,
pe_image.cj and elf_image.cj.

Every lemma proves pre /\\ guard => goal (unsat negation). It also needs
pre /\\ guard to be sat, and pre /\\ ~goal to be sat once `guard` is dropped, so
neither a vacuous precondition nor an unused guard passes. `unknown` fails.
Exit 0 = all proved, 1 = failure, 77 = z3 not installed.
"""
import glob
import multiprocessing
import os
import sys
import time

try:
    import z3
except ImportError:
    for path in [os.environ.get("Z3_SITE_PACKAGES", "")] + sorted(
            glob.glob("/tmp/cjcj_ext_tools/v/lib/python3*/site-packages")):
        if path and os.path.isdir(path):
            sys.path.append(path)
    try:
        import z3
    except ImportError:
        print("[SKIP] z3 python module not available")
        sys.exit(77)

from z3 import (And, Array, BitVec, BitVecSort, BitVecVal, Extract, If, Int,
                Not, Or, Select, ULE, ULT, UGE, UGT, ZeroExt)

BUDGET = 120.0
START = time.time()
FAILED = []
LEMMAS = []
HDR_SIZE, TABLE_COUNT = 336, 19
MAGIC, VERSION = 0x12345678, 0x80000001


def query(*constraints):
    s = z3.Solver()
    s.set(timeout=15000)
    s.add(*constraints)
    return s.check(), s


def lemma(name, pre, guard, goal):
    LEMMAS.append((name, pre, guard, goal))


def solve(i):
    """Runs in a forked worker, which inherits the z3 terms in LEMMAS."""
    _, pre, guard, goal = LEMMAS[i]
    return [str(query(*c)[0]) for c in
            ((*pre, guard, Not(goal)), (*pre, guard), (*pre, Not(goal)))]


def bv(name, bits=64):
    """A field of `bits` bits, zero-extended to 64 as the source does."""
    x = BitVec(name, bits)
    return x if bits == 64 else ZeroExt(64 - bits, x)


# --- cjHeaderIsValid and dynResolveMetadataHeaderSymbol ----------------------
# mem maps an 8-aligned address to its little-endian qword, so one qword holds
# magic (bits 0..31) and version (bits 32..63).
mem = Array("mem", BitVecSort(64), BitVecSort(64))


def aligned(a, n):
    return a & (n - 1) == 0


def fields_ok(a):
    q = Select(mem, a)
    return And(Extract(31, 0, q) == MAGIC, Extract(63, 32, q) == VERSION)


def valid(a):
    return And(a != 0, aligned(a, 8), fields_ok(a))


def resolve(sym, check_target=True):
    target = Select(mem, sym)
    accept = And(target != 0, valid(target)) if check_target else target != 0
    return If(sym == 0, BitVecVal(0, 64),
              If(valid(sym), sym,
                 If(Not(aligned(sym, 8)), BitVecVal(0, 64),
                    If(accept, target, BitVecVal(0, 64)))))


sym, cell, hdr = BitVec("sym", 64), BitVec("cell", 64), BitVec("hdr", 64)
picked = BitVec("picked", 64)
lemma("resolve: result is 0 or a valid header",
      [Or(picked == resolve(sym), picked == resolve(sym, False))],
      picked == resolve(sym), Or(picked == 0, valid(picked)))
darwin = [cell != 0, aligned(cell, 8), Select(mem, cell) == hdr, valid(hdr)]
lemma("resolve: Mach-O cell yields L_CJMetadataHeader (.p2align 4)",
      darwin, aligned(hdr, 16), resolve(cell) == hdr)
lemma("pre-fix path: the raw cell never passes cjHeaderIsValid",
      darwin, aligned(hdr, 16), Not(valid(cell)))
lemma("resolve: ELF symbol is returned unchanged",
      [hdr != 0, aligned(hdr, 8)], fields_ok(hdr), resolve(hdr) == hdr)
lemma("resolve: 8-byte cell load stays inside one 4 KiB page",
      [sym != 0], aligned(sym, 8), ULE((sym & 4095) + 8, 4096))
lemma("header: table range idx lies inside CJ_HDR_SIZE_V2",
      [], ULT(bv("idx"), TABLE_COUNT),
      And(ULE(32 + bv("idx") * 16 + 16, HDR_SIZE), UGE(32 + bv("idx") * 16, 32)))

# --- Mach-O ------------------------------------------------------------------
size, off, vm, vmsize, slide, addr, ssize = (
    bv(n) for n in ("size", "off", "vm", "vmsize", "slide", "addr", "ssize"))
cmds_end, cmdsize = 32 + bv("sizeofcmds", 32), bv("cmdsize", 32)
lemma("Mach-O: sizeofcmds check bounds the load-command area",
      [UGE(size, 32)], ULE(bv("sizeofcmds", 32), size - 32), ULE(cmds_end, size))
lemma("Mach-O: each command stays in bounds and makes progress",
      [ULE(cmds_end, size), UGE(off, 32), ULE(off, cmds_end), ULE(off + 8, cmds_end)],
      And(UGE(cmdsize, 8), ULE(cmdsize, cmds_end - off)),
      And(ULE(off + cmdsize, cmds_end), UGT(off + cmdsize, off)))
c, n, j = Int("c"), Int("nsects"), Int("j")
lemma("Mach-O: section_64[j] stays inside its command (safeSects clamp)",
      [c >= 72, c < 2**32, n >= 0, n < 2**32, j >= 0, j < n],
      j < (c - 72) / 80, 72 + j * 80 + 80 <= c)
start = vm + slide
in_seg = [UGT(ssize, 0), UGE(addr, vm), ULE(ssize, vmsize), ULE(addr - vm, vmsize - ssize)]
lemma("Mach-O: signed slide keeps the section inside its segment",
      in_seg, ULE(start, 0 - vmsize),
      And(UGE(addr + slide, start), ULE(addr + slide - start, vmsize - ssize)))
seg = bv("seg")                             # any vmaddr + slide
lemma("Mach-O: machoContainsAddr accepts only the segment, if it does not wrap",
      [UGT(vmsize, 0), UGE(addr, seg), ULT(addr - seg, vmsize)],
      UGE(seg + (vmsize - 1), seg), ULE(addr, seg + (vmsize - 1)))
lemma("Mach-O: `last < hdr` rejects a wrapping header range",
      [hdr != 0], Not(ULT(hdr + (HDR_SIZE - 1), hdr)),
      And(ULE(hdr, hdr + (HDR_SIZE - 1)), ULE(hdr, BitVecVal(-HDR_SIZE, 64))))

# --- PE32+ -------------------------------------------------------------------
opt = bv("opt", 16)
p_lfa, p_opt, p_nsec, p_sec, p_sz = (Int(n) for n in ("p_lfa", "p_opt", "p_nsec", "p_sec", "p_sz"))
p_table = p_lfa + 24 + p_opt
lemma("PE: every section header read is inside the image",
      [p_lfa >= 64, p_lfa < 2**32, p_opt >= 112, p_opt < 2**16,
       p_nsec >= 0, p_nsec < 2**16, p_sec >= 0, p_sec < p_nsec,
       p_sz >= 0, p_sz < 2**64, p_lfa + 24 <= p_sz, p_table <= p_sz],
      p_table + p_nsec * 40 <= p_sz,
      And(p_table + p_sec * 40 + 40 <= p_sz, p_table + p_sec * 40 >= 176,
          p_table + p_nsec * 40 < 2**64))
lemma("PE: data directory cap stays inside the optional header",
      [], UGE(opt, 112), And(ULE(opt - 112, opt), ULE(112 + z3.LShR(opt - 112, 3) * 8, opt)))
base, vaddr, eff = bv("base"), bv("vaddr", 32), bv("eff", 32)
lemma("PE: accepted metadata section holds a whole V2 header",
      [base != 0, ULE(base, 0 - size), UGT(size, 0), UGE(eff, HDR_SIZE)],
      ULE(vaddr + eff, size),
      And(UGE(base + vaddr, base), ULE(vaddr + HDR_SIZE, size),
          ULE(base + vaddr, base + size - HDR_SIZE)))

# --- ELF ---------------------------------------------------------------------
length, total = bv("len"), bv("total")
lemma("ELF: elfRangeValid excludes wraparound",
      [ULE(length, total - off)], ULE(off, total),
      And(UGE(off + length, off), ULE(off + length, total)))
i, d, ent, sh = Int("i"), Int("d"), Int("shentsize"), Int("shoff")
lemma("ELF: section header i is inside the file",
      [i >= 0, d >= 0, i + 1 + d < 65536, ent >= 0, ent < 65536, sh >= 0,
       sh + (i + 1 + d) * ent <= Int("fsize")],
      ent >= 64, sh + i * ent + 64 <= Int("fsize"))
name_off, name_len = bv("nameOff", 32), bv("nameLen")
lemma("ELF: name compare including its NUL stays in .shstrtab",
      [ULT(name_off, total - name_len)], ULT(name_len, total),
      And(ULT(name_off + name_len, total), UGE(name_off + name_len, name_off)))
at_phdr, p_vaddr, bias = bv("at_phdr"), bv("p_vaddr"), bv("bias")
lemma("ELF: PT_PHDR load bias relocates the header exactly",
      [], at_phdr == p_vaddr + bias, addr + (at_phdr - p_vaddr) == addr + bias)

with multiprocessing.get_context("fork").Pool(min(8, os.cpu_count() or 1)) as workers:
    results = workers.map(solve, range(len(LEMMAS)), chunksize=1)
for (name, *_), (proved, nonvacuous, needed) in zip(LEMMAS, results):
    ok = (proved, nonvacuous, needed) == ("unsat", "sat", "sat")
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: negation={proved} pre={nonvacuous} "
          f"without-guard={needed}")
    if not ok:
        FAILED.append(name)

# --- [FIND] witness: endpoint checks do not imply containment ----------------
s1, l1, s2, l2, mid = (bv(x) for x in ("s1", "l1", "s2", "l2", "mid"))


def contains(a):
    return Or(And(UGE(a, s1), ULT(a - s1, l1)), And(UGE(a, s2), ULT(a - s2, l2)))


last = hdr + (HDR_SIZE - 1)
got, solver = query(ULE(s1, 0 - l1), ULE(s2, 0 - l2), UGT(l1, 0), UGT(l2, 0), aligned(hdr, 16),
                    ULT(hdr, last), contains(hdr), contains(last),
                    ULT(hdr, mid), ULT(mid, last), Not(contains(mid)))
print(f"[{'FIND' if got == z3.sat else 'FAIL'}] Mach-O: header endpoints mapped, middle byte "
      f"unmapped: {got} (macho_image.cj:500)")
if got != z3.sat:
    FAILED.append("endpoint witness")

elapsed = time.time() - START
if elapsed >= BUDGET:
    FAILED.append("time budget")
print(f"z3 {z3.get_version_string()}: {len(FAILED)} failure(s) in {elapsed:.2f}s")
sys.exit(1 if FAILED else 0)
