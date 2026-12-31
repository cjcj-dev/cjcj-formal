"""Small-step contracts. Every positive obligation also checks premise feasibility."""

import re

import z3 as z
from z3 import And, BitVec, BitVecVal, Bool, Bools, If, Implies, Int, Ints, Not, Or


def require(cond, msg):
    if not cond:
        raise AssertionError(msg)


class Suite:
    proofs = violations = 0

    def check(self, name, domain, invariant, *witness):
        solver = z.Solver()
        solver.set(timeout=10000)
        solver.add(domain)
        require(solver.check() == z.sat, f"{name} has infeasible/unknown premises")
        solver.add(Not(invariant))
        result = solver.check()
        if result == z.unknown:
            raise RuntimeError(name + " " + solver.reason_unknown())
        if witness:
            require(result == z.sat, f"violation no longer reproducible: {name}")
            m = solver.model()
            print("SAT   ", name, ", ".join(f"{x}={m.eval(x, model_completion=True)}" for x in witness))
            self.violations += 1
        else:
            if result != z.unsat:
                raise AssertionError(f"{name} counterexample {solver.model()}")
            self.proofs += 1
            print("UNSAT ", name)


def number(src, regex):
    return int(re.search(regex, src).group(1))


def up(n, a):
    return ((n + a - 1) / a) * a


def maximum(a, b):
    return If(a < b, b, a)


def layout(s, src):
    n, k, size, addr = Ints("cursor gap size address")
    for a in [1, 2, 4, 8, 16]:
        off = up(n, a)
        s.check(
            f"layout/align {a} minimal, disjoint prefix and bounded tail",
            And(n >= 0, n <= 2**64 - a, size >= 0, k >= 0),
            And(
                off >= n,
                off < n + a,
                off % a == 0,
                off + size >= n + size,
                Implies(k < off - n, (n + k) % a != 0),
                off < 2**64,
            ),
        )
        s.check(
            f"layout/stride {a} and padding including already aligned fields",
            And(n >= 0, n <= 2**64 - a, k >= 0),
            And(n <= off, off < n + a, off == n + (-n) % a, (off * k) % a == 0, off < 2**64),
        )
    a, b, c = Ints("preferred source_align llvm_align")
    valid = lambda x: Or(*[x == v for v in (1, 2, 4, 8, 16)])
    align = maximum(maximum(a, b), c)
    s.check(
        "layout/global alignment honors all three demands",
        And(valid(a), valid(b), valid(c)),
        And(*[align % x == 0 for x in (a, b, c)]),
    )
    # Code pads from the natural size, appends bytes after the final member,
    # then LLVM rounds again. Natural alignment divides the larger request.
    for natural in [1, 2, 4, 8, 16]:
        padded = up(n, natural)
        add = up(padded, 16) - padded
        s.check(f"layout/explicit 16 after natural {natural}", n >= 0, up(n + add, natural) == up(n, 16))
    p, q, r = Ints("physical0 physical1 physical2")
    indices = (p, q, r)
    logical = Int("logical")
    inverse = If(logical == p, 0, If(logical == q, 1, 2))
    fields = z.Array("fields", z.IntSort(), z.IntSort())
    physical = If(inverse == 0, p, If(inverse == 1, q, r))
    domain = And(z.Distinct(*indices), *[And(x >= 0, x < 3) for x in (*indices, logical)])
    s.check(
        "layout/GEP, reflection and GC field identity after reordering",
        domain,
        fields[physical] == fields[logical],
    )
    s.check(
        "mutant/identity GEP on reordered record",
        domain,
        fields[inverse] == fields[logical],
        p,
        q,
        r,
        logical,
    )
    # Include the actual non-identity sort case [byte, i64, byte], and check
    # stable physical order independently in the enumeration in evidence.py.
    lead, item, tail = Ints("lead_field item_bytes tail_field")
    natural = up(up(lead, 8) + item + tail, 8)
    sorted_size = up(item + lead + tail, 8)
    s.check(
        "layout/sorting an 8-byte multiple ahead of two byte fields saves a word",
        And(lead == 1, tail == 1, item > 0, item % 8 == 0),
        natural - sorted_size == 8,
    )
    owner, referent_name, final, load, constructor, receiver = Bools(
        "reference_owner referent_name final load constructor own_receiver"
    )
    referent = And(owner, referent_name)
    weak = If(And(Not(load), referent, constructor, receiver), False, And(referent, Not(final)))
    s.check(
        "layout/resolved direct reference field and constructor exception",
        True,
        And(
            Implies(weak, And(owner, referent_name, Not(final))),
            Implies(And(Not(load), constructor, receiver), Not(weak)),
            Implies(And(load, referent, Not(final)), weak),
        ),
    )
    space, old, target = Ints("addrspace allocation_type target_type")
    ref = Bool("contains_ref")
    new = If(And(space == 0, ref), target, old)
    s.check(
        "layout/typed tuple copy preserves managed stack provenance",
        Or(space == 0, space == 1),
        And(Implies(And(space == 0, new != target), Not(ref)), Implies(space == 1, old == new)),
    )
    other, idx, count = Ints("other_variant index length")
    # Non-reference enums use a byte container and a four-byte tag, unlike
    # the naturally padded {i1, T} representation of a non-reference option.
    s.check(
        "layout/packed enum every payload byte fits largest case",
        And(size > 0, other >= 0, idx >= 0, idx < size, maximum(size, other) < 2**32 - 4),
        And(4 + idx >= 4, 4 + idx < 4 + maximum(size, other), 4 + maximum(size, other) < 2**32),
    )
    s.check(
        "layout/option tag cannot overlap 8-aligned payload",
        And(n >= 0, n % 8 == 0, size > 0),
        And(up(n + 1, 8) == n + 8, up(n + 1 + 7 + size, 8) >= n + 8 + size),
    )
    s.check(
        "layout/zero VArray skips builder and nonempty element ends in bounds",
        And(count >= 0, size > 0, idx >= 0),
        And(
            Implies(count == 0, Not(idx < count)), Implies(idx < count, idx * size + size <= count * size)
        ),
    )
    # Concrete ctor metadata boundary for A(UInt8, Int64) | B(UInt32) | C.
    align = Int("ctor_align")
    ctor = src["EnumCtorTIOrTTGenerator"]
    require("return ComputeLLVMLayout(fields, tiName, className)" in ctor, "enum layout path")
    s.check(
        "layout/packed or padded ctor storage contains last field",
        And(Or(align == 1, align == 8), addr == up(5, align), size == 8, n == up(addr + size, align)),
        addr + size <= n,
    )
    default_size = number(src["EnumCtorTIOrTTGenerator"], r"var size: UInt32 = (\d+)")
    s.check(
        "mutant/default ctor size does not contain last field",
        And(addr == 4 + 1, size == 8, n == default_size),
        addr + size <= n,
        addr,
        size,
        n,
    )
    tag, present, kind = Int("enum_case"), Bool("present"), Int("annotation")
    chosen = If(And(kind == 10, present), tag, -1)
    s.check(
        "layout/valid constructor annotation and boxed dynamic field lookup",
        And(tag >= 0, tag < count, n >= 0, size > 0, n + size <= other),
        And(
            Implies(
                chosen != -1,
                And(chosen < count, chosen >= 0, kind == 10, present, 8 + n + size <= 8 + other),
            ),
            Implies(Or(kind != 10, Not(present)), chosen == -1),
        ),
    )
    s.check("mutant/packed tuple omits natural alignment", And(n == 1, addr == n), addr % 8 == 0, addr)


def abi(s, src):
    code = src["ArenaCGCFunctionType"]
    gp = number(code, r"integerRegs = (\d+)")
    fp = number(code, r"floatRegs = (\d+)")
    limit = number(code, r"if \(size > (\d+)\) \{ return ABIArgInfo.GetIndirect")
    n, leaf, offset = Ints("bytes leaf_width offset")
    misaligned, integer = Bools("misaligned integer")
    fits = And(n <= limit, Not(misaligned))
    s.check(
        "abi/SysV aligned scalar cannot straddle an eightbyte",
        And(
            n > 0,
            fits,
            Or(*[And(leaf == w, offset % w == 0) for w in (1, 2, 4, 8)]),
            offset >= 0,
            offset + leaf <= n,
        ),
        And(offset / 8 == (offset + leaf - 1) / 8, offset / 8 < 2),
    )
    # Class summary of each eightbyte. Empty padding consumes no bank.
    g, f, used_g, used_f = Ints("gpr sse used_gpr used_sse")
    high_int, high_used, sret = Bools("high_int high_used sret")
    gneed = If(integer, 1, 0) + If(And(high_used, high_int), 1, 0)
    fneed = If(integer, 0, 1) + If(And(high_used, Not(high_int)), 1, 0)
    domain = And(
        n >= 1,
        used_g >= 0,
        used_f >= 0,
        g >= 0,
        f >= 0,
        g == gp - used_g - If(sret, 1, 0),
        f == fp - used_f,
        Implies(high_used, n > 8),
    )
    take = And(fits, gneed <= g, fneed <= f)
    ng, nf = If(take, g - gneed, g), If(take, f - fneed, f)
    s.check(
        "abi/SysV sret debit, atomic reservation and rollback",
        domain,
        And(
            ng >= 0,
            nf >= 0,
            ng <= 6,
            nf <= 8,
            Implies(sret, g <= 5),
            take == And(Not(misaligned), n <= 16, g >= gneed, f >= fneed),
            g + f - ng - nf == If(take, If(high_used, 2, 1), 0),
            Implies(Not(take), And(ng == g, nf == f)),
        ),
    )
    s.check(
        "mutant/SysV debit low bank despite spill",
        And(domain, fits, integer, high_used, Not(high_int), g > 0, f == 0),
        g - 1 == ng,
        g,
        f,
        n,
    )
    for ha in (1, 2, 4, 8):
        lo = If(up(leaf, ha) == 8, leaf, 8)
        s.check(
            f"abi/SysV expanded pair high offset (align {ha})", And(leaf >= 1, leaf <= 8), up(lo, ha) == 8
        )
    win_sizes = [
        int(x)
        for x in re.findall(
            r"size != (\d+)",
            code.split("private func Classify(")[1]
            .split("if (target.windows) {")[1]
            .split("return ABIArgInfo.GetIndirect")[0],
        )
    ]
    direct = Or(*[n == w for w in win_sizes])
    win_spec = Or(*[8 * n == bits for bits in [8, 16, 32, 64]])
    s.check("abi/Win64 integer carrier or pointer for nonempty POD", n > 0, direct == win_spec)
    s.check("mutant/Win64 any small record direct", And(n > 0, n <= 8), direct, n)
    count, width, total = Ints("members base_width total")
    same, dense = Bools("same_float contiguous")
    hfa = And(same, dense, count > 0, count <= 4, total == n)
    indirect = And(Not(hfa), n > 16)
    regs = If(hfa, count, If(indirect, 1, (n + 7) / 8))
    dom = And(count > 0, Or(width == 2, width == 4, width == 8), total == count * width, n >= total)
    s.check(
        "abi/AAPCS64 dense HFA precedes size gate, ordinary direct in one or two words",
        dom,
        And(
            regs >= 1,
            regs <= 4,
            Implies(hfa, And(Not(indirect), regs * width == n)),
            Implies(And(Not(hfa), Not(indirect)), And(regs <= 2, regs * 8 >= n, regs * 8 < n + 8)),
            Implies(Or(count > 4, total < n, Not(dense)), Not(hfa)),
        ),
    )
    s.check(
        "mutant/AAPCS64 size before homogeneous test",
        And(dom, hfa),
        (n > 16) == indirect,
        count,
        width,
        n,
    )
    # Flattening nested homogeneous aggregates must preserve the HFA gate.
    m, k = Ints("array_len nested_floats")
    s.check(
        "abi/AAPCS64 recursive HFA array multiplicity gate",
        And(m >= 1, k >= 1, k <= 4),
        And(m <= 4, m * k <= 4) == (m * k <= 4),
    )
    # Bounds on the promise are weaker than the platform temporary rule.
    tmp = Int("copy_address")
    s.check(
        "boundary/Win64 align 8 promise alone cannot guarantee align 16",
        And(tmp > 0, tmp % 8 == 0),
        tmp % 16 == 0,
        tmp,
    )
    mem = z.Array("source", z.IntSort(), z.BitVecSort(8))
    i, container = Ints("byte container")
    copied = If(i < n, mem[i], BitVecVal(0, 8))
    s.check(
        "abi/little-endian narrow AArch64 coercion preserves low bytes and initializes excess",
        And(n >= 1, n < 8, container == up(n, 8), i >= 0, i < container),
        And(Implies(i < n, copied == mem[i]), Implies(i >= n, copied == 0), container == 8),
    )
    prefix, slots = Ints("lowered_prefix slots")
    param = If(sret, 1, 0) + prefix
    bias = number(src["IRAttribute"], r"let idx = paramIdx \+ (\d+)u32")
    shift = number(src["ApplyImpl"], r"AddByValAttribute\(function, UInt32\(paramIdx \+ (\d+)")
    wrapper_start = If(sret, 2, 1)
    s.check(
        "abi/skips, expansions and wrapper function pointer shift byval index",
        And(prefix >= 0, slots >= 0, slots <= 2, param + slots < 2**32 - 2),
        And(
            param + 1 > If(sret, 1, 0),
            param + shift + bias == wrapper_start + prefix + 1,
            param + bias == wrapper_start + prefix,
            (param + slots + 1 == param + 1) == (slots == 0),
        ),
    )
    generic, bare, known, same_ret = Bools("generic_related typevar known_size return_slot")
    mode = If(Not(sret), 4, If(Not(generic), 0, If(bare, 1, If(known, 2, 3))))
    ptr = If(And(same_ret, sret), 0, -1)
    s.check(
        "abi/sret reflection kind and return storage agree for pointer sret",
        Implies(bare, generic),
        And(
            (mode != 4) == sret,
            (ptr == 0) == And(same_ret, mode != 4),
            (mode == 3) == And(sret, generic, Not(bare), Not(known)),
        ),
    )
    cstruct, windows, incremental, debug_on, simple, packed, dynamic = Bools(
        "C windows incremental debug simple packed dynamic"
    )
    candidate = And(
        Not(Or(cstruct, windows, incremental, debug_on, packed, dynamic)),
        simple,
        n > 0,
        n <= 16,
        count >= 1,
        count <= 2,
    )
    s.check(
        "abi/C records and disabled targets cannot enter internal small-record convention",
        And(n > 0, count >= 1),
        Implies(
            candidate, And(n <= 16, count < 3, Not(Or(windows, cstruct, dynamic, debug_on, incremental)))
        ),
    )


def rtti(s, src):
    info = src["ArenaCGTypeInfos"]
    flag = number(info, r"TYPEINFO_MTABLE_INLINE_FLAG: UInt64 = (\d+)")
    limit = number(info, r"MTABLE_INLINE_BITS_LIMIT: Int64 = (\d+)")
    fe = 1 << number(src["Constants"], r"INHERITED_CLASS_NUM_FE_FLAG: UInt64 = 1u64 << (\d+)")
    n, idx, start, end, first, inherited = Ints("count index start sentinel first inherited")
    s.check(
        "rtti/ExtensionData start GEP, methods and outer types have separate halves",
        And(n > 0, n <= 65535, idx >= 0, idx < n, start >= 0, start + n <= end, end < 2**31),
        And(
            start + idx < end, idx < n + idx, n + idx < n * 2, 8 * (n + idx) + 8 <= 16 * n, n * 2 < 2**32
        ),
    )
    s.check(
        "mutant/interleaved method and outer-type indexing",
        And(n >= 2, idx >= 0, idx < n),
        2 * idx + 1 == n + idx,
        n,
        idx,
    )
    inline = And(inherited >= 0, inherited < 2**14, n >= 0, n < limit, first >= 0, first <= n)
    s.check(
        "rtti/adjusted inheritance count leaves FE bit free even for no matches",
        inline,
        And(inherited + first < fe, fe + inherited + first <= 65535),
    )
    # Arbitrary mask of matches after removing the leading gap. Bit 63 is
    # metadata. The gap and all eligible match positions are symbolic.
    mask = BitVec("matches", 64)
    pos = z.Int2BV(idx - first, 64)
    desc = mask | flag
    s.check(
        "rtti/inline bitmap tag independent of all accessible matches",
        And(inline, idx >= first, idx < n),
        And(z.Extract(63, 63, desc) == 1, (z.LShR(desc, pos) & 1) == (z.LShR(mask, pos) & 1)),
    )
    s.check(
        "mutant/consume bit 63 as match",
        And(idx == 63, mask == 0),
        (z.LShR(desc, 63) & 1) == (z.LShR(mask, 63) & 1),
        idx,
        mask,
    )
    s.check(
        "rtti/UInt16 fieldNum preserves VArray length within range",
        And(n >= 0, n <= 65535),
        n % 65536 == n,
    )
    s.check(
        "boundary/VArray i16 length comparison aliases after narrowing",
        And(n >= 0, n <= 65536, idx >= 0, idx < n),
        n % 65536 != idx % 65536,
        n,
        idx,
    )
    # Cache hit is permitted for the same dispatch key. Both PHIs use the
    # same predecessor, and a null method must force uncached dispatch.
    fast, slow, outer, cached, given = Ints("cached_method slow_method outer cached_outer precomputed")
    use, matches, by_name, is_ref = Bools("override implementation_equal name_equal reference")
    dom = And(
        n > 0,
        idx >= 0,
        idx < n,
        matches,
        by_name,
        Implies(use, given == idx),
        Implies(is_ref, fast == 0),
        Implies(fast != 0, And(fast == slow, cached == outer)),
    )
    slot = If(use, given, idx)
    s.check(
        "rtti/resolved MTable slot and LICM cache pair preserve dispatch",
        dom,
        And(
            slot >= 0, slot < n, If(fast == 0, slow, fast) == slow, If(fast == 0, outer, cached) == outer
        ),
    )
    # First matching (implementation, name) wins, including duplicate entries.
    impl, names = (z.Array(key, z.IntSort(), z.IntSort()) for key in ("impl", "names"))
    callee, requested = Ints("callee requested")
    valid = [And(impl[i] == callee, names[i] == requested) for i in range(4)]
    chosen = z.IntVal(-1)
    for i in reversed(range(4)):
        chosen = If(valid[i], i, chosen)
    s.check(
        "rtti/four-slot virtual lookup returns first exact pair or fails",
        True,
        And(
            (chosen == -1) == Not(Or(valid)),
            *[Implies(chosen == i, And(valid[i], Not(Or(valid[:i])))) for i in range(4)],
        ),
    )
    eq, bottom, box1, box2, env = Bools("equal nothing arg_box param_box autoenv_parent")
    accepts = Or(eq, bottom, box1, box2, env)
    s.check(
        "rtti/ordinary method parent equivalence symmetric under boxing",
        And(Not(bottom), Not(env)),
        accepts == Or(eq, box2, box1),
    )
    tuple_id = number(info, r"UG_TUPLE_KIND: UInt64 = (\d+)")
    consumer = number(src["InstanceOfExprImpl"], r"(\d+)u64, 0\)")
    kind, static, header, target = Ints("kind stripped_TI header_TI target_TI")
    any_ty = Bool("dynamic")
    source = If(any_ty, header, static)
    subtype = z.Function("subtype", z.IntSort(), z.IntSort(), z.BoolSort())
    tuple_check = Bool("tuple_test")
    result = If(kind == consumer, tuple_check, subtype(source, target))
    s.check(
        "rtti/tuple-kind PHI and ordered dynamic or static subtype arguments",
        And(kind >= 0, kind < 256),
        result
        == If(
            kind == tuple_id, tuple_check, If(any_ty, subtype(header, target), subtype(static, target))
        ),
    )
    declared, available, local, retained, hidden, used, appending, reserved = Bools(
        "declaration available local retained hidden used appending llvm_name"
    )
    needs_owner = Or(declared, available)
    export = Not(Or(declared, available, local, hidden, appending, reserved))
    erase = And(Or(declared, local), Not(used), Not(retained))
    win, ctor = Bools("windows static_ctor")
    # Generic TI (non-array) is internal on Windows and hidden linkonce_odr
    # on Linux. Static generic constructors are private or linkonce_odr.
    s.check(
        "linkage/export excludes imports, private tables and erasable locals",
        And(Implies(local, Not(available)), Implies(declared, Not(local))),
        And(Implies(export, Not(Or(erase, needs_owner, local))), Implies(retained, Not(erase))),
    )
    a, b, c = Bools("claim0 claim1 claim2")
    current = z.IntVal(-1)
    conflict = z.BoolVal(False)
    for i, claim in enumerate((a, b, c)):
        conflict = Or(conflict, And(claim, current >= 0))
        current = If(claim, i, current)
    s.check(
        "linkage/three CGU owner claims reject duplicate definitions",
        True,
        And(conflict == Or(And(a, b), And(b, c), And(a, c)), (current < 0) == Not(Or(a, b, c))),
    )
    s.check(
        "linkage/generic TI and constructor duplicates are local or coalescible",
        And(
            local == win,
            hidden == And(Not(win), Not(ctor)),
            Not(declared),
            Not(available),
            Not(reserved),
            Not(appending),
        ),
        And(Or(local, Not(win)), export == And(ctor, Not(win))),
    )
    s.check(
        "mutant/erase private llvm.used root", And(local, retained, Not(used)), erase, retained, local
    )
    arity, ty = Ints("arity llvm_kind")
    accepted = And(arity == 1, ty == 10)
    s.check(
        "rtti/layout metadata rejects malformed struct tuple",
        And(arity >= 0, ty >= 0),
        Implies(Or(arity > 1, arity == 0, ty != 10), Not(accepted)),
    )


def eh(s, src):
    arguments, offset, i = Ints("operands first_successor index")
    static, valid, active, marked, cleanup, had_personality = Bools(
        "invoke_static valid active_group pad cleanup personality"
    )
    skip = If(static, 2, 1)
    s.check(
        "eh/arena operand slices keep normal and unwind destinations out of arguments",
        And(offset >= skip, arguments == offset + 2, i >= 0, i < offset - skip),
        And(i + skip < arguments - 2, offset + 1 == arguments - 1),
    )
    block, count, catches, ordinary = Ints("unwind blocks catches normal")
    invoke = And(valid, active, marked)
    clauses = If(cleanup, 0, If(catches == 0, 1, catches))
    personality = Or(had_personality, And(marked, valid))
    # Fresh normal successor is appended, pad is an existing block.
    base = And(valid, active, marked, block >= 0, block < count, ordinary == count, catches >= 0)
    legal = lambda a, b, p, c, k: And(a != b, p, Or(c > 0, k))
    s.check(
        "eh/invoke to precreated pad with personality and catch-all or cleanup",
        base,
        And(
            invoke,
            legal(ordinary, block, personality, clauses, cleanup),
            Implies(And(Not(cleanup), catches > 0), clauses == catches),
        ),
    )
    s.check(
        "mutant/invoke unwinds to normal block",
        base,
        legal(block, block, personality, clauses, cleanup),
        block,
        count,
    )
    s.check(
        "mutant/omit catch-all on empty clause vector",
        And(base, Not(cleanup)),
        legal(ordinary, block, personality, catches, cleanup),
        catches,
    )
    # A fresh normal block gets the invoke result. The unwind path must
    # not see a use of that value, even if it can rejoin a successor.
    normal, exceptional, use = Bools("normal_edge unwind_edge result_store")
    s.check(
        "eh/normal-only materialization excludes unwind uses",
        And(z.Xor(normal, exceptional), use == And(normal, valid)),
        Implies(exceptional, Not(use)),
    )
    phis, stores, term = Ints("phis materializations terminator")
    s.check(
        "eh/landingpad first after PHIs and normal result store precedes branch",
        And(phis >= 0, stores >= 1, term >= phis + 1),
        And(phis < term, term + stores - 1 < term + stores, term + stores - 1 >= phis + 1),
    )
    start, length, next_pc, pc, size, action = Ints("start length next_start pc code_size action")
    spans = And(
        start >= 0,
        length > 0,
        next_pc >= start + length,
        next_pc < size,
        pc >= start,
        pc < start + length,
    )
    s.check(
        "eh/LSDA half-open lookup unique and return PC minus one in range",
        spans,
        And(pc < next_pc, pc < size, start + length - 1 >= start, start + length - 1 < next_pc),
    )
    s.check(
        "mutant/closed right endpoint double match",
        And(spans, next_pc == start + length),
        start + length < next_pc,
        start,
        length,
        next_pc,
    )
    s.check(
        "eh/one-based action displacement indexes after call sites",
        And(action >= 1, action <= length, length > 0, start >= 0),
        And(start + action - 1 >= start, start + action - 1 < start + length),
    )
    status = Int("verifier_status")
    js = Bool("text_shim")
    shim = src["LLVMTextShim"].split("func LLVMVerifyModule(")[1].split("\n}")[0]
    ok = And(valid, If(js, number(shim, r"return (\d+)i32"), status) == 0)
    s.check(
        "eh/native verifier rejects failures and null modules",
        Not(js),
        Implies(ok, And(valid, status == 0)),
    )
    s.check(
        "boundary/text shim success cannot certify native verification",
        And(js, valid, status != 0),
        Implies(ok, status == 0),
        status,
    )


def debug(s, src):
    debug_on, coverage, line, builder, body, mock, declaration = Bools(
        "debug coverage line_info builder body mock declaration"
    )
    loc = And(Or(debug_on, coverage, line), builder)
    definition = And(builder, Or(mock, body), Or(body, Not(declaration)))
    s.check(
        "debug/full debug enables location and definition for each body",
        And(builder, debug_on, Implies(body, Not(declaration))),
        And(loc, Implies(body, definition), Implies(declaration, Not(definition))),
    )
    parent, child, root, other = Ints("parent child lexical_root other_root")
    s.check(
        "debug/lexical parent rank strictly decreases toward subprogram",
        And(root == 0, parent >= root, child == parent + 1),
        And(child > root, child != parent),
    )
    # Tuples keyed by scope root, parent and local scope number.
    _, mk, _ = z.TupleSort("LexicalKey", [z.IntSort()] * 3)
    s.check(
        "debug/same local block number in distinct parents has different key",
        parent != other,
        mk(root, parent, child) != mk(root, other, child),
    )
    off, size, total, align, head = Ints("offset member_size record alignment header")
    valid = And(off >= 0, size >= 1, off + size <= total, Or(head == 0, head == 8))
    s.check(
        "debug/byte to bit conversion and boxed payload bounds",
        valid,
        And(8 * off + head * 8 >= head * 8, 8 * off + head * 8 + 8 * size <= (head + total) * 8),
    )
    s.check(
        "mutant/add byte header to bit offset",
        And(valid, head == 8, off == 0),
        off * 8 + head >= head * 8,
        off,
        head,
    )
    di = src["DIBuilder"]
    # Extract the multiplier, including the implicit factor 1 if omitted.
    rhs = re.search(r"let structAlign = (.*)", di)[1]
    multiplier = int(re.search(r"\* (\d+)", rhs)[1]) if "*" in rhs else 1
    emitted = Int("align_in_bits")
    s.check(
        "debug/struct alignment in bits",
        And(align > 0, emitted == align * multiplier),
        emitted == 8 * align,
    )
    s.check(
        "mutant/byte-valued DI struct alignment fails bit contract",
        And(align == 8, emitted == align),
        emitted == 8 * align,
        align,
        emitted,
    )
