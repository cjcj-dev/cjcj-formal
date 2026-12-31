"""Proof obligations and negative controls, grouped by source file.

prove(name, claim, assume)  -- the claim must hold for all inputs (negation UNSAT). The assumptions
                               are also checked to be satisfiable, so a proof cannot be vacuous.
broken(name, claim, assume) -- a mutated lowering; Z3 must return a counterexample (SAT).
Every claim compares a transcription of the C++ against an independently written definition.
"""
from smt import And, BV, Bool, E, Implies, Ite, Not, Or, bv

GROUPS = []


def group(title):
    def deco(f):
        GROUPS.append((title, f))
        return f
    return deco


M16 = 1 << 16
A48 = 1 << 48


@group("CJBarrierLowering.cpp: ZGC colours, barriers, heap domain")
def barrier(prove, broken):
    addr, good, bits, healed = BV("addr"), BV("good"), BV("bits"), BV("healed")
    color = lambda a, g: (a << 16) | g          # color(), :3288
    uncolor = lambda b: b.lshr(16)              # uncolor(), :3078
    dom = [addr.ult(A48), good.ult(M16)]
    prove("uncolor(color(a, good)) == a", uncolor(color(addr, good)).eq(addr), dom)
    prove("constant null colours to StoreGood", color(bv(0, 64), good).eq(good))
    broken("colour wider than 16 bits corrupts the address", uncolor(color(addr, good)).eq(addr), [addr.ult(A48)])
    broken("arithmetic shift in uncolor", color(addr, good).ashr(16).eq(addr), dom)

    # LoadBad = LoadGood ^ LoadMetadataMask. The definition of "good" is stated per metadata bit.
    meta, i = BV("meta"), BV("i")
    bad = good ^ meta
    masks = [meta.ult(M16), (good & ~meta).eq(0)]
    bit = lambda x: (x.lshr(i) & 1)
    fast = (bits & bad).eq(0)
    prove("load fast path admits only slots with no stale metadata bit",
          Implies(And(fast, i.ult(64), bit(meta).eq(1), bit(good).eq(0)), bit(bits).eq(0)), masks)
    prove("load slow path is entered only for a stale metadata bit",
          Implies(Not(fast), (bits & meta & ~good).ne(0)), masks)
    prove("address bits never influence the load test",
          (((bits & (M16 - 1)) | (addr << 16)) & bad).eq(bits & bad), masks)
    broken("inverted mask (tests the good bits)",
           Implies((bits & good).eq(0), (bits & meta & ~good).eq(0)), masks)
    lost = BV("lost")
    broken("mask that drops one bad bit",
           Implies((bits & (bad & ~lost)).eq(0), (bits & meta & ~good).eq(0)),
           masks + [(lost & (lost - 1)).eq(0), lost.ne(0), (lost & ~bad).eq(0)])

    # splitFastPathAndSlowPath + PHI against the un-lowered barrier.
    spec = Ite((bits & meta & ~good).eq(0), uncolor(bits), healed)
    prove("lowered read (fast/slow/PHI) == barrier semantics", Ite(fast, uncolor(bits), healed).eq(spec), masks)
    prove("elided read after a dominating barrier == barrier semantics", uncolor(bits).eq(spec), masks + [fast])
    broken("read elided without a dominating barrier", uncolor(bits).eq(spec), masks)
    good2 = BV("good2")
    broken("read elided across a phase change (safepoint)",
           uncolor(bits).eq(Ite((bits & (good2 ^ meta)).eq(0), uncolor(bits), healed)),
           masks + [fast, (good2 & ~meta).eq(0)])

    # storeBarrierFast, :3264: i16 slot load, zext to i32, low 32 bits of StoreBad.
    sbad, slot = BV("sbad"), BV("slot")
    narrow = (slot.bits(15, 0).zext(32) & sbad.bits(31, 0)).eq(0)
    prove("i16 store test == 64-bit store test", narrow.eq((slot & sbad).eq(0)), [sbad.ult(M16)])
    broken("i16 store test with a mask of 2^16 or more", narrow.eq((slot & sbad).eq(0)))
    broken("store test on the wrong halfword",
           (slot.bits(31, 16).zext(32) & sbad.bits(31, 0)).eq(0).eq((slot & sbad).eq(0)), [sbad.ult(M16)])
    prove("a slot written by the lowering passes the next store test",
          (color(addr, good).bits(15, 0).zext(32) & sbad.bits(31, 0)).eq(0),
          dom + [sbad.ult(M16), (sbad & good).eq(0)])
    broken("elided store that skips colouring", (addr << 16).bits(15, 0).eq(good.bits(15, 0)), dom)

    # First heap range, :413-424; the scan of the remaining ranges, :341-366.
    p, lo, hi = BV("p"), BV("lo"), BV("hi")
    inr = And(lo.ule(p), p.ult(hi))
    prove("(p - start) u< (end - start) == start <= p < end", (p - lo).ult(hi - lo).eq(inr), [lo.ule(hi)])
    broken("range test with start > end", (p - lo).ult(hi - lo).eq(inr))
    n = BV("n")
    hit = [Bool("h%d" % k) for k in range(6)]
    want = Or(*[And(bv(k, 64).ult(n), hit[k]) for k in range(6)])

    def scan(first):  # do { if (hit[i]) return true; ++i; } while (i < n), guarded by n > first
        r = And(Bool("h0"), Not(Bool("h0")))
        for k in reversed(range(first, 6)):
            r = Or(hit[k], And(bv(k + 1, 64).ult(n), r))
        return Or(hit[0], And(n.ugt(first), r))
    cap = [n.ule(6)]
    empty0 = [Implies(n.eq(0), Not(hit[0]))]
    prove("entry 0 inline + scan of 1..n-1 == any live range (6-entry unrolling)", scan(1).eq(want), cap + empty0)
    broken("scan that starts at entry 2", scan(2).eq(want), cap + empty0)
    broken("entry 0 not empty while count == 0", scan(1).eq(want), cap)

    # Store barrier buffer append, :3382-3393.
    cur, ents = BV("cur"), BV("ents")
    buf = [ents.ule(1 << 20), cur.ule(ents << 4), (cur & 15).eq(0)]
    nxt = cur - 16
    prove("append stays inside the buffer and keeps alignment",
          And(nxt.ult(ents << 4), (nxt & 15).eq(0), nxt.ult(cur)), buf + [cur.ne(0)])
    broken("append without the current == 0 test", nxt.ult(ents << 4), buf)

    # getArrayAllocationBytes, :1334-1337, checked in 128 bits.
    ln = BV("len")
    for sh in (0, 1, 2, 3):
        total = bv(16, 64) + (ln << sh)
        exact = bv(16, 128) + (ln.zext(128) << sh)
        limit = ((1 << 64) - 1 - 16) >> sh
        prove("array byte size cannot wrap, element %d" % (1 << sh), total.zext(128).eq(exact), [ln.ule(limit)])
    broken("array byte size without the bound check", (bv(16, 64) + (ln << 3)).zext(128).eq(bv(16, 128) + (ln.zext(128) << 3)))


@group("CJStackPointerInserter.cpp: live roots and slot encoding")
def stack_pointer(prove, broken):
    s, st, w, b = BV("slot"), BV("store"), BV("width"), BV("byte")
    lim = 1 << 40
    rng = [x.sgt(-lim) for x in (s, st)] + [x.slt(lim) for x in (s, st)] + [w.sgt(0), w.slt(1 << 32)]
    keep = Or(s.sge(st + w), (s + 8).sle(st))                          # eraseOverlappingSlots, :1305
    inslot = lambda x: And(s.sle(x), x.slt(s + 8))
    instore = lambda x: And(st.sle(x), x.slt(st + w))
    first = Ite(s.sgt(st), s, st)
    prove("a kept root shares no byte with the store", Implies(keep, Not(And(inslot(b), instore(b)))), rng)
    prove("an erased root really was overwritten", Implies(Not(keep), And(inslot(first), instore(first))), rng)
    broken("erase test off by one loses an adjacent live root",
           Implies(Not(Or(s.sgt(st + w), (s + 8).slt(st))), And(inslot(first), instore(first))), rng)
    broken("inverted slot offsets",
           Implies(Or(st.sge(s + w), (st + 8).sle(s)), Not(And(inslot(b), instore(b)))), rng)
    partial = Or(st.sgt(s), (st + w).slt(s + 8))                       # :1309
    prove("Precise is cleared exactly for partial overwrites",
          Implies(And(Not(partial), inslot(b)), instore(b)), rng + [Not(keep)])
    broken("full-overwrite test that ignores the tail", Implies(And(Not(st.sgt(s)), inslot(b)), instore(b)), rng + [Not(keep)])
    prove("load overlap test agrees with the erase test",
          And(s.slt(st + w), (s + 8).sgt(st)).eq(Not(keep)), rng)       # overlapsTrackedSlot, :1121

    # Backward liveness for one slot over six instructions. A load is a use and returns early.
    N = 6
    use, dfn, out = [Bool("u%d" % k) for k in range(N)], [Bool("d%d" % k) for k in range(N)], Bool("out")

    def walk(live):
        for k in reversed(range(N)):
            live = Or(use[k], And(live, Not(dfn[k])))
        return live
    false = And(out, Not(out))
    kill, gen = Or(*dfn), walk(false)
    prove("block summary (out - kill) | gen == instruction walk", Or(And(out, Not(kill)), gen).eq(walk(out)))
    broken("kill applied after gen drops a live root", And(Or(out, gen), Not(kill)).eq(walk(out)))
    broken("live-out ignored at the block end drops a live root", gen.eq(walk(out)))

    # calculateStackSlots, StackMaps.cpp:1539; the inserter only admits offsets it can encode.
    mx, off, off2 = BV("mx"), BV("off"), BV("off2")
    al = lambda x: (x & 7).eq(0)
    enc = lambda o: (mx - o).lshr(3).bits(31, 0)
    dec = lambda ix: mx - (ix.zext(64) << 3)
    so = [mx.sgt(-lim), mx.slt(lim), off.sle(mx), (mx - off).ult(1 << 34)]
    prove("slot bit index decodes to the root offset", dec(enc(off)).eq(off), so + [al(mx), al(off)])
    prove("two roots never share a slot bit", Implies(enc(off).eq(enc(off2)), off.eq(off2)),
          so + [off2.sle(mx), (mx - off2).ult(1 << 34), al(mx), al(off), al(off2)])
    broken("under-aligned root offset", dec(enc(off)).eq(off), so)
    broken("inverted slot offset", dec((off - mx).lshr(3).bits(31, 0)).eq(off), so + [al(mx), al(off)])
    obj, bo = BV("obj"), BV("bo")
    prove("canAlignStackPtrSlot (signed %) == low three bits clear",
          (obj + bo).srem(8).eq(0).eq(al(obj + bo)))


@group("CJFrameSymmetryVerifier.cpp: SP/FP dataflow and spill slots")
def frame(prove, broken):
    sp, imm = BV("sp"), BV("imm")
    r = [imm.sge(-64), imm.sle(63)]
    for name, scale in (("X/D", 8), ("Q", 16), ("W/S", 4)):
        slot = lambda second: sp + (imm + second) * scale              # spillSlot, :318
        ea = sp + imm * scale                                          # architectural address
        prove("STP/LDP %s: slots of both registers" % name, And(slot(0).eq(ea), slot(1).eq(ea + scale)), r)
    broken("inverted STP register order", (sp + (imm + 1) * 8).eq(sp + imm * 8), r)
    broken("Q pair scaled like an X pair", (sp + (imm + 1) * 8).eq(sp + imm * 16 + 16), r)
    prove("PUSH slot == POP slot and SP is restored", And((sp - 8).eq(sp + (-8)), ((sp - 8) + 8).eq(sp)))
    # A known merged offset must be right on both incoming paths.
    ka, kb, a, b2 = Bool("ka"), Bool("kb"), BV("a"), BV("b2")
    known = And(ka, kb, a.eq(b2))
    truth, left = BV("truth"), Bool("left")
    reach = [Implies(And(left, ka), a.eq(truth)), Implies(And(Not(left), kb), b2.eq(truth))]
    prove("a merged offset equals the run-time offset", Implies(known, a.eq(truth)), reach)
    broken("merge that keeps the first path", Implies(ka, a.eq(truth)), reach)
    size, saves = BV("size"), BV("saves")
    fr = [size.ult(1 << 31), saves.ult(1 << 10)]
    prove("balanced prologue and epilogue pass the return check", ((bv(0, 64) - saves - size) + size + saves).eq(0), fr)
    broken("epilogue that forgets the callee saves", ((bv(0, 64) - saves - size) + size).eq(0), fr)


@group("CJMetadata.cpp: descriptor layout and 32-bit fields")
def metadata(prove, broken):
    macho = Bool("macho")
    eh = Ite(macho, bv(8, 32), bv(4, 32))                              # emitEHTableOffset, :556
    flags = bv(4 + 4 + 4 * 4, 32) + eh
    want = Ite(macho, bv(32, 32), bv(28, 32))                          # CangjieRuntimeLayout.h:20
    end = flags + 4 + Ite(macho, bv(4, 32), bv(0, 32))
    prove("flags land at +32 on Mach-O and +28 on ELF/COFF", flags.eq(want))
    prove("Mach-O EH pointer and next descriptor stay 8-byte aligned",
          Implies(macho, And(((flags - 8) & 7).eq(0), (end & 7).eq(0))))
    broken("4-byte EH field on Mach-O", (bv(24 + 4, 32)).eq(want))
    broken("Mach-O descriptor without tail padding", Implies(macho, ((flags + 4) & 7).eq(0)))
    # PC-relative fields: target - base in a signed 32-bit word.
    base, tgt = BV("base"), BV("tgt")
    d = tgt - base
    fits = [d.sge(-(1 << 31)), d.slt(1 << 31)]
    prove("32-bit PC-relative field decodes to its target", (base + d.bits(31, 0).sext(64)).eq(tgt), fits)
    broken("PC-relative field beyond 2 GiB", (base + d.bits(31, 0).sext(64)).eq(tgt))
    broken("PC-relative field decoded unsigned", (base + d.bits(31, 0).zext(64)).eq(tgt), fits)
    # ULEB128 of a 32-bit string index, :473-482.
    v = BV("v", 32)

    def uleb(maxlen):
        acc, rest, more = bv(0, 64), v, v.eq(v)
        for k in range(maxlen):
            acc = Ite(more, acc | ((rest & 0x7f).zext(64) << (7 * k)), acc)
            rest = rest.lshr(7)
            more = And(more, rest.ne(0))
        return acc
    prove("ULEB128 round trip in at most five bytes", uleb(5).eq(v.zext(64)))
    broken("ULEB128 cut to four bytes", uleb(4).eq(v.zext(64)))
    # emitStringPoolDictTable, :1035-1055: header count == number of labels emitted.
    cnt, ix = BV("cnt", 32), BV("ix", 32)
    for split, most in ((100, (1 << 32) - 1), (700, 1 << 16)):         # 700 is slow at full width
        nd = (cnt - 1).udiv(split) + 1
        prove("dictionary offsets cover every item, split %d, up to %d items" % (split, most),
              Implies(ix.ult(cnt), ix.udiv(split).ult(nd)), [cnt.ne(0), cnt.ule(most)])
    broken("dictionary count without rounding up", Implies(ix.ult(cnt), ix.udiv(100).ult(cnt.udiv(100))), [cnt.ne(0)])


@group("CangjieAArch64AsmPrinter.cpp: SP adjustment and unsigned checks")
def aarch64(prove, broken):
    sz = BV("sz", 32)
    big, mid, small = sz.lshr(24), sz.lshr(12) & 0xfff, sz & 0xfff     # emitAddSP, :53-90
    total = ((big << 8).zext(64) << 16) + (mid.zext(64) << 12) + small.zext(64)
    prove("ADD SP pieces sum to the frame size", total.eq(sz.zext(64)))
    prove("MOVZ and ADD immediates are encodable", And((big << 8).ult(M16), mid.ult(4096), small.ult(4096)))
    broken("frame of 16 MiB or more without the MOVZ piece", ((mid.zext(64) << 12) + small.zext(64)).eq(sz.zext(64)))
    left = BV("left", 32)
    prove("MOVZ LeftSize is exact below 64 KiB", (left & 0xffff).eq(left), [left.ult(M16)])
    broken("MOVZ LeftSize without that bound", (left & 0xffff).eq(left))
    x, y = BV("x"), BV("y")                                            # emitCJStackCheck uses B.HI
    broken("signed stack check for kernel-half addresses", x.sgt(y).eq(x.ugt(y)))
    # TLAB bump, ADDS/B.HS then CMP/B.HI: slow path iff top + size > limit, exactly.
    top, lim, size = BV("top"), BV("lim"), BV("size")
    bump = top + size
    slow = Or(bump.ult(top), bump.ugt(lim))
    exact = (top.zext(65) + size.zext(65)).ugt(lim.zext(65))
    tl = [top.ule(lim), lim.ult(1 << 56)]
    prove("TLAB carry and limit tests are exact for every size", slow.eq(exact), tl)
    broken("TLAB limit test without the carry test", bump.ugt(lim).eq(exact), tl)
    broken("signed TLAB limit test before v0.0.10", bump.sgt(lim).eq(exact), tl)


@group("CangjieX86MCInstLower.cpp: stack grow alignment")
def x86(prove, broken):
    frame, num = BV("frame"), BV("num")                                # emitStackGrow, :185-241
    base = [frame.ult(1 << 31), num.ule(frame), (num & 7).eq(0)]
    alloca0 = frame - num
    need = (alloca0 & 15).ne(0)
    alloca = Ite(need, alloca0 + 8, alloca0)
    num2 = frame - alloca
    depth = alloca0 + num - Ite(num2.sgt(0), num2, bv(0, 64))          # bytes below CFA at the call
    aligned = [(frame & 15).eq(0)]
    prove("call site is 16-byte aligned and RAX describes it", And((depth & 15).eq(0), depth.eq(alloca)), base + aligned)
    prove("the SUB after the call undoes the ADD", (depth + Ite(num2.sgt(0), num2, bv(0, 64))).eq(frame), base + aligned)
    broken("frame that is not a multiple of 16", And((depth & 15).eq(0), depth.eq(alloca)), base + [(frame & 7).eq(0)])
    broken("rounding dropped", ((frame - num) & 15).eq(0), base + aligned)
    add, saved = BV("add", 32), BV("saved", 32)                        # emitSOFECall, :92-128
    release = (add - saved) & 0xfffffff0
    prove("overflow call never releases callee saves", And(release.ule(add - saved), (release & 15).eq(0)), [saved.ule(add)])
    broken("overflow call when saves exceed the frame", release.ule(add))


@group("WebAssemblyCJLowerLandingPads.cpp: catch_all funclets")
def wasm(prove, broken):
    throws, matches = Bool("throws"), Bool("matches")
    INV, NORMAL, SWITCH, CATCH, BODY, CALLER = [bv(k, 3) for k in range(6)]

    def step(s, accepts):  # one CFG edge after lowering; the same edges back both EH encodings
        r = s
        for frm, to in ((INV, Ite(throws, SWITCH, NORMAL)), (SWITCH, Ite(accepts, CATCH, CALLER)), (CATCH, BODY)):
            r = Ite(s.eq(frm), to, r)
        return r

    def run(accepts):
        s = INV
        for _ in range(3):
            s = step(s, accepts)
        return s
    yes = Or(throws, Not(throws))
    prove("catch-all pad: body entered iff the invoke throws, else the normal edge",
          run(yes).eq(Ite(throws, BODY, NORMAL)))
    broken("catchswitch that unwinds to the caller", run(And(throws, Not(throws))).eq(Ite(throws, BODY, NORMAL)))
    v1, v2, from1, junk = BV("v1"), BV("v2"), Bool("from1"), BV("junk")
    slot = Ite(Not(from1), v2, Ite(from1, v1, junk))                   # one store per incoming edge, in order
    prove("demoted PHI reload == PHI on every unwind edge", slot.eq(Ite(from1, v1, v2)))
    broken("PHI store missing on one unwind edge", Ite(from1, v1, junk).eq(Ite(from1, v1, v2)))
    exc, cur = BV("exc"), BV("current")
    broken("rethrow after the current exception was replaced", cur.eq(exc))
    # The pass never reads the clauses. A typed pad then needs the body to re-test the type.
    native = Ite(throws, Ite(matches, BODY, CALLER), NORMAL)
    recheck = Ite(run(yes).eq(BODY), Ite(matches, BODY, CALLER), run(yes))
    prove("typed pad == native pad if the body re-tests and rethrows", recheck.eq(native))
    broken("typed pad if the body does not re-test", run(yes).eq(native))
