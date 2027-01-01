"""DataLayout parsing, byte arithmetic and printed alignment fields."""

from core import body, bv, check, cmp, groups, need, num, z
from printing import P, S, strings

L = "Layout:LLLayout."


def rounding():
    ref = L + "AlignTo"
    t = body(ref)
    unit = num(r"\(value \+ align - (\d+)\) / align \* align", t)
    v = z.BitVec("value", 64)
    for a in [2, 4, 8, 16, 32, 64, 128]:

        def bad(m):
            # Exclude overflow of the first addition too, even if -1
            # would have restored the mathematical result.
            out = z.UDiv(v + a - unit - int(m), a) * a
            return z.And(z.ULE(v, -1 - a), z.Or(z.ULT(out, v), z.UGE(out - v, a), out & (a - 1) != 0))

        check(
            ref,
            f"align_to_{a}",
            f"least enclosing {a}-byte boundary, no intermediate overflow",
            "subtract two before division",
            bad,
        )
    ref = L + "StoreSize"
    bias, unit = map(int, groups(r"SizeBits\(ty\) \+ (\d+)\) / (\d+)", body(ref)))

    def cover(m):
        size = z.UDiv(v + bias - int(m), unit)
        return z.And(z.ULE(v, -8), z.Or(z.ULT(size * 8, v), z.UGE(size * 8 - v, 8)))

    check(ref, "storage_ceil", "minimum byte extent covering all bits", "lower ceil bias", cover)
    ref = L + "SizeBits"
    t = body(ref)
    for k, width in [(1, 16), (2, 32), (3, 64)]:
        actual = num(r"case " + str(k) + r" => (\d+)u64", t)
        check(
            ref,
            f"float_size_{width}",
            "floating storage stride in bits",
            "double width",
            lambda m: v * (actual << m) != v * width,
        )
    stride = num(r"PtrSize\(ty.bits\) \* (\d+)", t)
    check(
        ref,
        "pointer_units",
        "pointer byte width becomes bit width",
        "use four bits per byte",
        lambda m: z.And(z.ULE(v, 1 << 32), v * (stride >> m) != v << 3),
    )
    need(
        t,
        "case 11 => AllocSize(ty.elem.getOrThrow()) * ty.count *",
        "case 13 => SizeBits(ty.elem.getOrThrow()) * ty.count",
    )
    stride = num(r"ty.count \* (\d+)", t)
    extent = z.BitVec("alloc_size_times_count", 64)
    check(
        ref,
        "array_stride",
        "array of padded elements has allocation stride in bits",
        "halve bits per byte",
        lambda m: z.And(z.ULE(extent, 0x1FFFFFFFFFFFFFFF), extent * (stride >> m) != extent << 3),
    )
    ref = L + "FieldAlignment"
    seed = num(r"a = (\d+)u64", body(ref))
    need(body(ref), "if (!ty.packed)", "a = max(a, Align(e))")
    packed = z.Bool("packed")
    a, b = z.BitVecs("a b", 64)
    largest = z.If(z.UGE(a, b), a, b)
    check(
        ref,
        "packed_fields",
        "packed ignores even strongly aligned fields",
        "invert packed predicate",
        lambda m: z.And(
            a != 0,
            b != 0,
            z.If(z.Not(packed) if m else packed, bv(seed, 64), largest)
            != z.If(packed, bv(1, 64), largest),
        ),
    )
    ref = L + "Alignment"
    t = body(ref)
    minimum = num(r"LLAlignment\(if \(ty.packed\) \{ (\d+)u64", t)
    need(t, "max(fields, aggregate.abi)", "max(fields, aggregate.preferred)")
    pref = z.BitVec("preferred", 64)
    check(
        ref,
        "struct_align_pair",
        "preferred alignment dominates ABI even for packed structs",
        "replace preferred max with min",
        lambda m: z.And(
            a != 0,
            b != 0,
            z.UGE(pref, b),
            z.ULT(
                z.If(z.UGT(a, pref), pref if m else a, a if m else pref),
                z.If(packed, bv(minimum, 64), largest),
            ),
        ),
    )
    ref = L + "IntAlign"
    t = body(ref)
    lower, upper, default = groups(r"width (\S+) bits && width (\S+) \(best \?\? (0x\w+)u32", t)
    limit = int(default, 0)
    target, w1, w2 = z.BitVecs("target w1 w2", 32)

    def choose(x, y, m):
        best = bv(limit)
        for w in (x, y):
            best = z.If(z.And(cmp(w, lower, target), cmp(w, ">" if m else upper, best)), w, best)
        return z.If(best == limit, z.If(z.UGT(x, y), x, y), best)

    check(
        ref,
        "integer_alignment_choice",
        "least sufficient width or widest fallback for two candidates",
        "reverse improvement test",
        lambda m: z.And(
            z.ULT(w1, w2), w2 != limit, choose(w2, w1, m) != z.If(z.ULE(target, w1), w1, w2)
        ),
    )
    ref = L + "ElementAt"
    (op,) = groups(r"offsets\[i\] (\S+) offset", body(ref))
    need(body(ref), "found = i")
    check(
        ref,
        "element_boundary",
        "greatest qualifying index wins including equal offsets",
        "strict comparison",
        lambda m: z.And(
            z.ULE(a, b), z.ULE(a, v), z.If(cmp(b, "<" if m else op, v), 1, 0) != z.If(z.UGE(v, b), 1, 0)
        ),
    )


def parse():
    ref = L + "ParseNumber"
    t = body(ref)
    lo, hi, radix, base = groups(
        r"b >= b'(.)' && b <= b'(.)'.*?value \* (\d+) \+ UInt64\(b - b'(.)'\)", t
    )
    c = z.BitVec("ascii", 8)
    v = z.BitVec("acc", 64)
    ok = z.And(z.UGE(c, ord(lo)), z.ULE(c, ord(hi)))
    check(
        ref,
        "layout_digit",
        "only ASCII decimal updates ParseNumber",
        "raise last digit",
        lambda m: z.And(z.UGE(c, ord(lo)), z.ULE(c, ord(hi) + int(m))) != z.ULT(c - 48, 10),
    )
    check(
        ref,
        "layout_radix",
        "decimal accumulation under representability bound",
        "increase radix",
        lambda m: z.And(
            ok,
            z.ULE(v, 1844674407370955160),
            v * (int(radix) + int(m)) + z.ZeroExt(56, c - ord(base))
            != (v << 3) + (v << 1) + z.ZeroExt(56, c) - 48,
        ),
    )
    ref = L + "ParseAlignment"
    t = body(ref)
    floor, div, op, delta, preferred_div = groups(
        r"max\((\d+)u64, ParseNumber\(fields\[index\]\) / (\d+)\).*?fields.size (\S+) index \+ (\d+).*?\]\) / (\d+)",
        t,
    )
    need(t, "else { abi }", "max(abi, preferred)")
    pref, index, size = z.BitVecs("pref index fields", 64)
    idx = z.Or(index == 1, index == 2)
    check(
        ref,
        "layout_preferred_index",
        "read optional preferred field only when present",
        "make bound inclusive",
        lambda m: z.And(
            idx,
            z.UGT(size, index),
            cmp(size, ">=" if m else op, index + int(delta)) != z.ULT(index + 1, size),
        ),
    )
    abi = z.UDiv(v, int(div))
    check(
        ref,
        "layout_abi_floor",
        "zero aggregate alignment contributes one byte",
        "lower minimum",
        lambda m: (
            z.If(z.ULT(abi, int(floor) - int(m)), bv(int(floor) - int(m), 64), abi)
            != z.If(z.ULT(v, 8), bv(1, 64), z.LShR(v, 3))
        ),
    )
    av = z.If(z.ULT(abi, int(floor)), bv(int(floor), 64), abi)
    pv = z.If(cmp(size, op, index + int(delta)), z.UDiv(pref, int(preferred_div)), av)
    check(
        ref,
        "layout_preferred_max",
        "preferred byte alignment is at least ABI",
        "select minimum",
        lambda m: z.And(
            idx, z.UGT(size, index), z.ULT(z.If(z.ULT(av, pv), av if m else pv, pv if m else av), av)
        ),
    )
    ref = L + "init"
    t = body(ref)
    need(t, 'text.split("-")', 'part.split(":")')
    guard = num(r"fields.size < (\d+)", t)
    ptr = num(r'head.startsWith\("p"\) && fields.size >= (\d+)', t)
    check(
        ref,
        "layout_head_guard",
        "skip components without second field",
        "lower field count guard",
        lambda m: z.ULT(size, guard - int(m)) != z.ULE(size, 1),
    )
    check(
        ref,
        "layout_pointer_guard",
        "pointer size and ABI fields in bounds",
        "accept incomplete pointer",
        lambda m: z.And(z.UGE(size, guard), z.UGE(size, ptr - int(m)) != z.UGT(size, 2)),
    )
    unit = num(r"ParseNumber\(fields\[1\]\) / (\d+)", t)
    check(
        ref,
        "layout_pointer_scale",
        "byte-multiple pointer widths round-trip through byte units",
        "double divisor",
        lambda m: z.And(v & 7 == 0, z.UDiv(v, unit << m) * 8 != v),
    )


def formatting():
    ref = P + "AlignText"
    t = body(ref)
    gate = num(r"a == (\d+)", t)
    absent, lead = strings(t)
    need(t, "a.toString()")
    a = z.BitVec("alignment", 32)
    val = z.String("decimal")
    check(
        ref,
        "align_text",
        "omit zero, print comma align and decimal otherwise",
        "move omission threshold",
        lambda m: (
            z.If(a == gate + int(m), S(absent), z.Concat(S(lead), val))
            != z.If(a == 0, S(""), z.Concat(S(", align "), val))
        ),
    )
    for method, prefix in [("Function", " align "), ("GVar", ", align ")]:
        ref = P + method
        gap, token = groups(
            r'\.align != (\d+)\) \{\s*body.append\("([^"]+)" \+ \w.align.toString\(\)', body(ref)
        )
        check(
            ref,
            "align_" + method,
            "alignment guard and context-specific separator",
            "print zero instead of one",
            lambda m: (
                z.If(a != int(gap) + int(m), z.Concat(S(token), val), S(""))
                != z.If(a != 0, z.Concat(S(prefix), val), S(""))
            ),
        )
    ref = P + "AccessTail"
    t = body(ref)
    gate = num(r"i.align != (\d+)", t)
    need(
        t,
        "i.ordering == 0",
        "return AlignText(i.align)",
        "UInt32(mod.layout.StoreSize(ty))",
        "Ordering(i.ordering) + AlignText(align)",
    )
    size = z.BitVec("atomic_bytes", 32)
    check(
        ref,
        "atomic_align",
        "nonzero explicit alignment overrides atomic store width",
        "invert explicit alignment choice",
        lambda m: z.And(
            size != 0, z.If(a == gate if m else a != gate, a, size) != z.If(a == 0, size, a)
        ),
    )
    ref = P + "Run"
    t = body(ref)
    for key, attr in [("datalayout", "layoutText"), ("triple", "triple")]:
        (line,) = groups(r"if \(!mod\." + attr + r"\.isEmpty\(\)\) \{\s*head.append\(([^\n]+)\)", t)
        left, right = strings(line)
        need(line, "+ mod." + attr + " +")
        raw = z.String("header")
        check(
            ref,
            "header_" + key,
            "nonempty validated header text receives quotes and newline",
            "drop closing quote",
            lambda m: (
                z.If(z.Length(raw) > 0, z.Concat(S(left), raw, S("\n" if m else right)), S(""))
                != z.If(raw == S(""), S(""), z.Concat(S("target " + key + ' = "'), raw, S('"\n')))
            ),
        )


def prove():
    rounding()
    parse()
    formatting()
