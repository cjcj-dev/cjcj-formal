#!/usr/bin/env python3
"""Algorithmic contracts for the Cangjie LLVM emitter. Run directly with z3-solver."""
import z3 as z

U32 = 1 << 32
I32 = 1 << 31
REGISTERS = {
    "X86": (3, 12, 13, 14, 15),
    "X86Win": (3, 4, 5, 12, 13, 14, 15, *range(23, 33)),
    "AArch64": (*range(19, 31), *range(72, 80)),
}


def check(name, assumptions, property_, *, mutant=False):
    """Prove universal closure by refutation. Reject empty domains and UNKNOWN."""
    solver = z.Solver()
    solver.set(timeout=15000)
    solver.add(*assumptions)
    if solver.check() != z.sat:
        raise RuntimeError(f"{name} preconditions infeasible or unknown {solver.reason_unknown()}")
    solver.add(z.Not(property_))
    result = solver.check()
    if result != (z.sat if mutant else z.unsat):
        detail = solver.model() if result == z.sat else solver.reason_unknown()
        raise RuntimeError(f"{name} unexpected {result} {detail}")
    print(f"[{'NEG' if mutant else 'SMT'}] {name} {str(result).upper()}")


def signed32(value):
    word = value % U32
    return z.If(word >= I32, word - U32, word)


def metadata():
    # StackMap, size, four trace words, EH, .org flags, trailing Mach-O pad.
    # Addresses are linked byte positions, with one base per section fragment.
    mach, legacy = z.Bools("mach legacy")
    d, e, i, j, pc, end, sm, eh, trace = z.Ints("desc map i j pc end sm eh trace")
    flags = z.If(mach, 32, 28)
    eh_size = z.If(mach, 8, 4)
    stride = flags + 4 + z.If(mach, 4, 0)
    layout = [i >= 0, j > i, d >= 0, d % eh_size == 0, e >= 0, e % 8 == 0]
    for p in (4, 8):
        field = z.If(legacy, p, 4)
        row = 2 * field
        align = z.If(legacy, p, 8)
        check(f"descriptor and function-map disjoint rows p{p}", layout, z.And(
            4 + 4 + 4 * 4 + eh_size == flags,
            stride == z.If(mach, 40, 32),
            (d + i * stride + 24) % eh_size == 0,
            d + i * stride + flags + 4 <= d + j * stride,
            (e + i * row) % align == 0, e + i * row + 2 * field <= e + j * row,
            row == z.If(legacy, 2 * p, 8)))
        check(f"legacy absolute fields p{p}", [pc >= 0, pc < 256**p, d >= 0, d < 256**p],
              z.And(pc % (256**p) == pc, d % (256**p) == d))
    # Nonzero differences for present, sentinel-bearing stackmap and EH fields.
    bounds = [pc >= 0, end > pc, end - pc < U32, eh >= 0, eh < 2**64,
              sm != d, eh != d + 24]
    for delta in (pc-e, d-e, sm-d, trace-d, eh-(d+24)):
        bounds += [delta >= -I32, delta < I32]
    check("V3 signed base, unsigned size, descriptor and EH bases", bounds, z.And(
        e + signed32(pc-e) == pc, e + signed32(d-e) == d,
        pc + (end-pc) % U32 == end, (end-pc) % U32 > 0,
        d + signed32(sm-d) == sm, signed32(sm-d) != 0,
        d + signed32(trace-d) == trace,
        z.If(mach, eh % (2**64), d + 24 + signed32(eh-d-24)) == eh))
    check("using field address at +4 as V3 base", bounds,
          e + signed32(d-e-4) == d, mutant=True)
    check("out-of-range rel32", [d-e == I32], e + signed32(d-e) == d, mutant=True)

    # MethodEntry carries &F. The three append branches are disjoint even if
    # both attributes hold. GCModuleInfo uses the same key in FInfoMap.
    f, g, first, second = z.BitVecs("F G infoF infoG", 64)
    tab = z.K(z.BitVecSort(64), z.BitVecVal(0, 64))
    comdat, init = z.Bools("comdat init")
    branches = (comdat, z.And(z.Not(comdat), init), z.And(z.Not(comdat), z.Not(init)))
    after_f = z.Store(tab, f, first)
    after_g = z.If(after_f[g] == 0, z.Store(after_f, g, second), after_f)
    # Emission position is a permutation of body positions. Neither the
    # asm symbol nor a possible many-to-one name normalization is the key.
    a, b = z.Ints("positionA positionB")
    methods = z.Store(z.Store(z.K(z.IntSort(), z.BitVecVal(0, 64)), a, f), b, g)
    unique = [a != b, f != g, f != 0, g != 0, first != second, first != 0, second != 0]
    check("one bucket, verbatim Function* and GC cache identity", unique, z.And(
        z.Sum([z.If(c, 1, 0) for c in branches]) == 1,
        methods[a] == f, methods[b] == g, methods[a] != methods[b],
        after_g[methods[a]] == first, after_g[methods[b]] == second,
        z.If(after_g[f] == 0, z.Store(after_g, f, second), after_g) == after_g))
    # IR names are strings, not pointers. Mach-O removes SOH for verbatim
    # names and prepends '_' otherwise. Probe old drop_front(1) recovery.
    name = z.String("plain")
    ir = z.Concat("\x01x", name)
    sym = z.SubString(ir, 1, z.Length(ir)-1)
    names = z.Store(z.Store(z.K(z.StringSort(), z.BitVecVal(0, 64)), name, f), ir, g)
    domain = unique + [name == "plain"]
    check("Mach-O verbatim xplain retains its own attributes", domain,
          z.And(names[ir] == methods[b], names[name] == methods[a],
                sym != z.Concat("_", name), names[ir] != names[name]))
    check("reverse lookup drops first symbol byte", domain,
          names[z.SubString(sym, 1, z.Length(sym)-1)] == methods[b], mutant=True)


def lowering():
    """Connect O0 root spills, return polls, and the two levels of map indices."""
    precise, live, out, empty, grow, poll = z.Bools("precise live out empty grow poll")
    ok = z.And(precise, z.Or(empty, grow))
    def word(x):
        return z.BitVecVal(x, 32)
    base = z.If(ok, z.If(z.And(live, out), word(6), word(2)), word(0))
    flags = base | z.If(poll, word(1), word(0))
    check("precise, outgoing and return-poll flag isolation", [], z.And(
        ((flags & 1) != 0) == poll, ((flags & 2) != 0) == ok,
        ((flags & 4) != 0) == z.And(ok, out, live), flags & ~7 == 0))
    simple, ptr, as1, slot1, plain, colored, store = z.Bools(
        "simple pointer as1 slot1 plain colored store")
    managed = z.And(simple, ptr, as1, slot1, z.Not(plain), z.Or(store, z.Not(colored)))
    load_barrier = z.And(z.Not(store), simple, ptr, as1, slot1, z.Not(plain), z.Not(colored))
    store_barrier = z.And(store, simple, ptr, as1, slot1, z.Not(plain))
    check("managed AS1 scalar load/store partition", [],
          z.And(managed == z.Xor(load_barrier, store_barrier),
                z.Implies(z.Or(plain, z.Not(as1)), z.Not(managed))))

    o0, optnone, inline, csr = z.Bools("O0 optnone inlinePoll passCSR")
    budget, poll_budget = z.Ints("budget poll_budget")
    spill = z.Or(o0, optnone)
    limit = z.If(spill, 0, z.If(z.And(inline, budget < poll_budget), poll_budget, budget))
    allowed = z.And(z.Not(spill), z.Or(csr, inline))
    check("CJ O0 spills survive inline poll exception", [budget >= 0, poll_budget >= 0, spill],
          z.And(limit == 0, z.Not(allowed)))

    # A return poll always inserts a callsite even with zero roots. Each
    # managed physical return register contributes a self-pair, irrespective
    # of membership in the normal callee-save set. Only model GPR results.
    reg, probe = z.BitVecs("return_reg queried_reg", 32)
    bit = word(1) << reg
    encoded = z.If(z.And(ptr, as1), bit | bit, word(0))
    check("return-poll GPR self-pair and AS0 exclusion",
          [z.ULT(reg, 29), z.ULT(probe, 32)],
          ((encoded & (word(1) << probe)) != 0) == z.And(ptr, as1, reg == probe))
    # MI operand coordinates include a constant tag and a count. Direct
    # Cangjie frame indices include the retained FI. Both direct and indirect
    # memory records therefore occupy four operands.
    n, g, f, k = z.Ints("allocas gcPairs structPairs fieldIndex")
    gc_count = 1 + n*4 + 1
    field_count = gc_count + 1 + 2*g + 1
    stack_count = field_count + 1 + 2*f + 1
    check("CJ statepoint count and index cursor bounds", [n > 0, g >= 0, f > 0, k >= 0, k < f],
          z.And(stack_count == 6 + 4*n + 2*(g+f), field_count+1+2*k > gc_count+2*g,
                field_count+2+2*k < stack_count-1))
    prefix = z.Int("gcLiveFIcount")
    check("struct index when gc-live contributes no FI", [prefix == 0, k >= 0, k < n],
          1+4*k == 1+4*(2*prefix+k))
    check("mixed gc-live/struct-live prefix", [prefix > 0, k >= 0, k < n],
          1+4*k == 1+4*(2*prefix+k), mutant=True)


def aggregate():
    # Induction step for arbitrary nesting. StructLayout supplies field offsets
    # including padding. Array traversal advances the cursor by alloc size.
    base, rel, width, parent, idx, stride = z.Ints("base rel width parent idx stride")
    check("nested field containment", [base >= 0, rel >= 0, width > 0, rel+width <= parent],
          z.And(base+rel >= base, base+rel+width <= base+parent))
    check("array cursor equals indexed allocation stride", [idx >= 0, stride >= 0],
          base + idx*stride + stride == base + (idx+1)*stride)
    managed, seen, gc = z.Bools("as1 prefix_has_ref cangjie")
    after = z.Or(seen, managed)
    split_allowed = z.Not(z.And(gc, after))
    check("SROA guard preserves any managed descendant", [gc, z.Or(managed, seen)],
          z.Not(split_allowed))
    # CJStackPointerInserter recognizes a pointer of either address space.
    # In a sorted layout it takes the last field start <= Imm, then tests
    # equality at pointer leaves. A query into tail padding must fail.
    begin, next_field, imm, parent_end = z.Ints("begin next_field imm parent_end")
    addr = base+begin
    probe = z.And(imm >= base, imm < base+parent_end, base+next_field > imm,
                  addr == imm)
    check("greedy pointer query accepts only field start",
          [base >= 0, begin >= 0, next_field >= begin+8, parent_end >= next_field],
          probe == (imm == addr))
    disp, count = imm-base, z.Int("elements")
    for step in (16, 24):
        # An array of records containing a packed record that starts at +1
        # with a pointer at its relative +7. Restore the element base from
        # the queried byte, as isPointerInArray does.
        start = base+(disp/step)*step
        check(f"array inverse pointer query stride {step}", [
            count > 0, idx >= 0, idx < count, imm == base+idx*step+8,
            base >= 0], z.And(disp >= 0, disp < count*step, start == base+idx*step,
                               start+1+7 == imm))
    check("bare pointer array query", [count > 0, idx >= 0, idx < count, imm == base+idx*8],
          z.And(disp >= 0, disp < count*8, disp%8 == 0))
    outer, inner, leaf, size, frame, other = z.Ints("outer inner leaf size frame other")
    for p in (4, 8):
        # Packed subobjects may start on any byte. Alignment applies only
        # to the final AS1 address relative to the complete object.
        off = (outer + inner) + leaf
        count = (size+p-1)/p
        slot = off/p
        valid = [outer >= 0, inner >= 0, leaf >= 0, size >= off+p,
                 size <= U32-p, off % p == 0, frame % p == 0]
        check(f"packed byte, GCTib, global and stack offsets p{p}", valid, z.And(
            slot >= 0, slot < count, count*p >= size, count*p < size+p,
            ((size+p-1) % U32)/p == count,
            slot*p == outer+(inner+leaf),
            frame+slot*p == ((frame+outer)+inner)+leaf,
            slot/8 < (count+7)/8, ((slot/8)*8 + slot%8)*p == off))
        check(f"distinct AS1 fields cannot alias bits p{p}",
              valid+[other >= 0, other % p == 0, other != off],
              z.Or(slot/8 != (other/p)/8, slot%8 != (other/p)%8))
        check(f"per-level rounding p{p}", valid+[outer == 1, inner == 1, leaf == p-2],
              (outer/p + inner/p + leaf/p)*p == off, mutant=True)
        # Inductive set equality, queried at an arbitrary byte. Handles
        # duplicate marks and native fields, including padding in the tail.
        old = z.Array("old", z.IntSort(), z.BoolSort())
        marked = z.If(managed, z.Store(old, slot, True), old)
        check(f"pointer map membership after AS1/AS0 step p{p}", valid+[other % p == 0],
              marked[other/p] == z.Or(old[other/p], z.And(managed, other == off)))
    # The tag bit is reserved only in inline form. Padding the body of
    # an external bitmap must not allocate or address a partial byte.
    length, pos = z.Ints("bitmap_length marked_index")
    is32 = z.Bool("arch32")
    inline = z.And(z.Not(is32), length < 64)
    padded = length + (8-length%8)%8
    check("inline tag exclusion and external bitmap capacity",
          [length > 0, pos >= 0, pos < length, length <= 2**30],
          z.And(z.Implies(inline, pos < 63),
                z.Implies(z.Or(is32, length >= 64), z.Not(inline)),
                padded%8 == 0, padded >= length, padded < length+8,
                pos/8 < padded/8))
    check("inline length 64 collides with tag", [length == 64, pos == length-1],
          pos < 63, mutant=True)
    # Actual fixed-width little-bit-first insertions, including bit 63 tag.
    for w, limit in ((8, 8), (64, 63), (64, 64), (32, 31)):
        old, bit, probe = z.BitVecs("payload bit probe", w)
        one = z.BitVecVal(1, w)
        updated = old | (one << bit)
        cond = [z.ULT(bit, limit), z.ULT(probe, limit)]
        claims = [(z.LShR(updated, probe) & one) ==
                  z.If(bit == probe, one, z.LShR(old, probe) & one)]
        if limit == 63:
            tagged = updated | (one << 63)
            claims += [z.LShR(tagged, 63) == 1,
                       z.LShR(tagged, probe) & one == z.LShR(updated, probe) & one]
        check(f"mark one bit, preserve others {limit}/{w}", cond, z.And(*claims))


def frames():
    for arch, regs in REGISTERS.items():
        # CSReg2Stack is sorted by DWARF number. Offsets have no register
        # key on the wire, so ascending mask bits must give that same order.
        a, b = z.Ints("dwarfA dwarfB")
        def bit(r):
            return z.Sum([z.If(r == reg, n, 0) for n, reg in enumerate(regs)])
        check(f"{arch} save mask order and uniqueness",
              [a < b, z.Or([a == r for r in regs]), z.Or([b == r for r in regs])],
              z.And(bit(a) < bit(b), bit(a) >= 0, bit(b) < 32))
    low, high, off, x, y = z.Ints("low high off x y")
    for p in (4, 8):
        valid = [low >= -I32, high < I32, low <= off, off <= high,
                 low % p == 0, high % p == 0, off % p == 0]
        k, last = (high-off)/p, (high-low)/p
        for w in (64, 31):
            check(f"descending stack slots p{p} chunk{w}", valid, z.And(
                k >= 0, k <= last, last < U32, k/w < last/w+1,
                high - (w*(k/w) + k%w)*p == off))
        mag = z.If(off >= 0, off, -off)/p
        check(f"callee-save unsigned magnitude p{p}", valid,
              z.And(mag < U32, z.If(off < 0, -mag*p, mag*p) == off))
        check(f"misaligned save truncates p{p}", [off > 0, off % p != 0],
              mag*p == off, mutant=True)
    frame, cs, arg = z.Ints("frame saves args")
    # Derive alignment from spill construction before using magnitude
    # encoding. Saved RBP is separate from the DWARF mask on x86-64.
    nth, xmm = z.Ints("push_index xmm_index")
    gpr = -8*(nth+1)
    vec = -((cs+15)/16)*16 - 16*(xmm+1)
    check("X86 push and Win64 XMM slots preserve word alignment",
          [cs > 0, cs%8 == 0, nth >= 0, 8*(nth+1) <= cs, xmm >= 0],
          z.And(gpr%8 == 0, vec%16 == 0, vec+16 <= gpr, gpr+8 <= 0,
                -((-gpr)/8)*8 == gpr, -((-vec)/8)*8 == vec))
    # x86 frame here includes RA and saved RBP. Model the SysV release
    # of locals around a runtime call, holding the save area live.
    dom = [cs >= 0, cs % 8 == 0, frame >= cs+16, frame < I32, frame % 16 == 0]
    release = (frame-16-cs)/16*16
    check("SysV push/pop, aligned stack-grow and retained saves", dom, z.And(
        (-frame+release) % 16 == 0, frame-release >= cs+16,
        frame-release < cs+32, -frame+release-release+(frame-16-cs)+cs+8+8 == 0))
    seh = z.If(arg > 128, 128, arg)/16*16
    check("Win64 frame pointer to saved RBP", dom+[arg >= 0, arg <= frame-16],
          z.And(seh % 16 == 0, seh <= 128, -frame + seh + (frame-16-seh) == -16))
    check("X86 recover bit and 31-bit size remain separate", dom,
          z.And((frame+I32) % I32 == frame, (frame+I32)/I32 == 1, frame/I32 == 0))
    fbv, xbv = z.BitVecs("frame_bv x_bv", 64)
    bv_large = z.LShR(fbv, 24)
    bv_mid = z.LShR(fbv, 12) & z.BitVecVal(0xfff, 64)
    bv_small = fbv & z.BitVecVal(0xfff, 64)
    bv_step = ((bv_large << 8) << 16) + (bv_mid << 12) + bv_small
    check("AArch64 MOVZ/ADD split, inverse SUB and pair slots",
          [z.UGE(fbv, 16), z.ULT(fbv, I32), (fbv & 15) == 0, (xbv & 15) == 0],
          z.And(z.ULT(bv_large << 8, 65536), z.ULT(bv_mid, 4096), z.ULT(bv_small, 4096),
                bv_step == fbv, ((xbv + bv_step) & 15) == 0,
                xbv + bv_step - fbv == xbv, xbv + 8 == (xbv + 16) - 8))
    aligned = ((arg+15)/16)*16
    check("FFI 16-byte header and minimal argument rounding", [arg >= 0, arg <= I32-16, x%16 == 0],
          z.And(aligned >= arg, aligned < arg+16, aligned < I32, (x-aligned-16)%16 == 0))
    # Two AArch64 STP/LDP operands address adjacent save slots. Pre-index
    # saves update the base first, post-index loads update it afterwards.
    q, index = z.Ints("pairBytes operand")
    before = x - 2*q
    stored = x + (-2+index)*q
    loaded = before + index*q
    check("AArch64 pre-index save and post-index restore", [
        x%16 == 0, z.Or(q == 8, q == 16), z.Or(index == 0, index == 1)],
        z.And(before%16 == 0, stored == loaded, stored%q == 0, before+2*q == x,
              stored >= before, stored+q <= x))
    # Header writes a 4-bit padding length. Each item has six widths, and
    # the PC is emitted as a separate 32-bit expression before those fields.
    r, s, line, der = z.Ints("reg slot line derived")
    widths = [v >= 1 for v in (r, s, line, der)] + [v <= 32 for v in (r, s, line, der)]
    raw = r+s+line+der+r+s
    pad = (8-raw%8)%8
    hp = (y+64-4)%8
    check("stackmap header and successive PC byte alignment", widths+[y >= 0, y <= 64], z.And(
        (64-y+4+hp)%8 == 0, hp < 8, (32+raw+pad)%8 == 0, pad < 8, s+pad <= 64))
    check("omit SPSlotIdx padding", widths, raw%8 == 0, mutant=True)


def main():
    metadata()
    lowering()
    aggregate()
    frames()


if __name__ == "__main__":
    main()
