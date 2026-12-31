"""Arithmetic portions use widened wire words, with the Int32.Max buffer limit."""

from core import (
    BUILD,
    CJO,
    MOD,
    RT,
    SCHEMA,
    bv,
    constants,
    fn,
    functions,
    norm,
    prove,
    re,
    source,
    translate,
    val,
    wide,
    z,
)


def bounds():
    p, n, w, i = [wide(bv(k)) for k in ("pos", "size", "width", "i")]
    f = fn(RT, "VerifierTemplate.Verify", "elemLen")
    expr = f.capture(r"return Check\((.*)\)$")

    def accept(p, w, n, m=False):
        return translate(expr.replace("<=", "<") if m else expr, {"elem": p, "elemLen": w, "size_": n})

    prove(
        f,
        "fb_extent",
        "positive-start range equivalence including exact end",
        "make end strict",
        z.And(p > 0, n > 0),
        lambda m: accept(p, w, n, m) != (p + w <= n),
    )
    g = fn(MOD + "CjoReader", "IsInBounds")
    prove(
        g,
        "cjo_extent",
        "reader and verifier agree on positive-position spans",
        "add one to required reader width",
        z.And(p > 0, n > 0),
        lambda m: g.guard("return ", {"pos": p, "width": w + int(m), "data.size": n}) != accept(p, w, n),
    )
    g = fn(RT, "CheckScalarBounds")
    prove(
        g,
        "fb_scalar",
        "scalar guard admits exactly complete reads",
        "subtract a byte from scalar width",
        z.And(w >= 1, w <= 8),
        lambda m: g.guard("if (", {"pos": p, "width": w - int(m), "data.size": n}) != (p + w > n),
    )
    g = fn(RT, "VerifierTemplate.VerifyOffset", "start: Int64")
    g.need(
        "Verify<UInt32>(start)",
        "offset != 0u32",
        "Int32(offset) >= 0",
        "Verify(start + Int64(offset), 1)",
        "return Int64(offset)",
    )
    d = bv("displacement")
    prove(
        g,
        "fb_forward",
        "successful uoffset advances to a byte inside the buffer",
        "drop nonzero test",
        z.And(accept(p, 4, n), n < 2**31, p % 4 == 0),
        lambda m: z.And(
            z.Or(m, d != 0), d >= 0, accept(p + wide(d), 1, n), z.Or(p + wide(d) <= p, p + wide(d) >= n)
        ),
    )
    g = fn(RT, "VerifyVectorOrString")
    g.need(
        "Verify<UInt32>(vec)",
        "opts.maxSize / elemSize",
        "Int64(vectorSize) < maxElems",
        "return Verify(vec, byteSize)",
    )
    header = g.num(r"byteSize = (\d+) \+ elemSize \* Int64\(vectorSize\)")
    # Linear lifting is exact here. Products and sums are below 2^36.
    p, n, i, count = z.Ints("vector length index count")
    for size in [1, 2, 4, 8]:
        prove(
            g,
            "fb_extent_stride" + str(size),
            f"accepted stride {size} covers any indexed element",
            "shrink vector header allowance by one byte",
            z.And(i >= 0, n < 2**31, accept(p, 4, n), p % 4 == 0, count < (2**31 - 1) // size, i < count),
            lambda m: z.And(accept(p, header - int(m) + count * size, n), p + 4 + (i + 1) * size > n),
        )
    p, n, i, count = [wide(bv(k)) for k in ("pos", "size", "i", "count")]
    g = fn(CJO, "verifyElements")
    g.need(
        "VerifyVectorOrString(vec, 4)",
        "tags != 0 && ReadScalar(data, tags, 0u32) != count",
        "for (i in 0..Int64(count))",
        "VerifyOffset(pos)",
        "offset == 0",
        "data[tags + 4 + i]",
    )
    h, s = map(int, re.search(r"pos = vec \+ (\d+) \+ i \* (\d+)", g.body).groups())
    prove(
        g,
        "cjo_parallel_slots",
        "successive offset slots are disjoint and cover four bytes each",
        "shorten offset stride",
        i + 1 < count,
        lambda m: p + h + i * (s - int(m)) + 4 != p + 4 + (i + 1) * 4,
    )
    tag_count = wide(bv("tag_count"))
    prove(
        g,
        "cjo_tag_zip",
        "each constant has a corresponding tag at the same index",
        "remove count equality",
        i < count,
        lambda m: z.And(z.Or(m, tag_count == count), i >= tag_count),
    )
    g = fn(CJO, "verifyTable")
    g.need(
        "vtSize < 4",
        "size < 4 || !verifier.Verify(pos, size)",
        "slot < vtSize",
        "offset < 4 || !verifyField(pos + offset, size - offset",
    )
    base, step = map(int, re.search(r"slot = (\d+) \+ i \* (\d+)", g.body).groups())
    vt = wide(bv("vtSize", 16))
    fn(RT, "VerifierTemplate.VerifyTableStart").need(
        "vtableSize & 1u16) == 0u16", "Verify(vtable, Int64(vtableSize))"
    )
    slot = base + i * step
    prove(
        g,
        "cjo_vtable",
        "every readable slot covers a complete voffset in an even vtable",
        "allow slot equal to vtable size",
        z.And(vt >= 4, vt % 2 == 0),
        lambda m: z.And(slot <= vt if m else slot < vt, z.Or(slot < 4, slot + 2 > vt)),
    )
    off = wide(bv("field_offset", 16))
    g = fn(CJO, "verifyField")
    g.need(
        "width <= available && verifier.VerifyAlignment(pos, alignment)",
        "available < 4",
        "offset == 0",
        "let target = pos + offset",
    )
    prove(
        g,
        "cjo_inline",
        "inline extent is contained in the enclosing object",
        "overstate available bytes",
        z.And(off >= 4, w >= 1, w <= 40, n < 65536),
        lambda m: z.And(w <= n - off + int(m), p + off + w > p + n),
    )
    g = fn(RT, "VerifyAlignment")
    mask = g.num(r"elem & \(align - (\d+)\)")
    g.need("== 0 || !opts.checkAlignment")
    enabled = z.Bool("check")
    prove(
        g,
        "fb_alignment",
        "enabled alignment matches divisibility for all supported sizes",
        "use alignment as mask",
        True,
        lambda m: z.Or(
            *[
                z.Or(z.Not(enabled), (p & (a - mask + int(m))) == 0) != z.Implies(enabled, p % a == 0)
                for a in (1, 2, 4, 8)
            ]
        ),
    )
    g = fn(RT, "VerifyComplexity")
    g.need("depth < opts.maxDepth && numTables < opts.maxTables", "depth++", "numTables++")
    depth, tables, dm, tm = [bv(k) for k in ["depth", "tables", "maxDepth", "maxTables"]]
    allowed = z.And(z.ULT(depth, dm), z.ULT(tables, tm))
    prove(
        g,
        "fb_enter",
        "successful entry consumes one unit of each budget without wrap",
        "allow table count equality",
        True,
        lambda m: z.And(
            z.ULT(depth, dm),
            z.ULE(tables, tm) if m else z.ULT(tables, tm),
            z.Or(
                wide(depth + 1) != wide(depth) + 1,
                wide(tables + 1) != wide(tables) + 1,
                z.UGT(tables + 1, tm),
                z.UGT(depth + 1, dm),
            ),
        ),
    )
    g = fn(RT, "EndTable").need("depth > 0u32", "depth--")
    prove(
        g,
        "fb_leave",
        "exit restores entry depth and preserves cumulative count",
        "skip decrement at depth one",
        allowed,
        lambda m: z.If(z.UGT(depth + 1, int(m)), depth, depth + 1) != depth,
    )


def builder():
    n, i, p, t, total = [wide(bv(k)) for k in ("n", "i", "p", "target", "total")]
    prep = fn(BUILD, "Prep")
    prep.need(
        "alignment > minAlign",
        "minAlign = alignment",
        "(buffer.size + additionalBytes) % alignment",
        "remainder != 0",
        "buffer.fill(alignment - remainder)",
    )

    def pad(x, a, m=False):
        rem = x % a
        return z.If(rem == 0, val(0, 64), a - rem - int(m))

    prove(
        prep,
        "fb_pad",
        "padding is minimal and aligns pending bytes",
        "subtract one from nonzero padding",
        True,
        lambda m: z.Or(
            *[
                z.Or((p + n + pad(p + n, a, m)) % a != 0, pad(p + n, a, m) >= a, pad(p + n, a, m) < 0)
                for a in [1, 2, 4, 8]
            ]
        ),
    )
    start = fn(BUILD, "StartVector")
    a = start.num(r"Prep\((\d+), elementSize \* elementCount\)")
    start.need("Prep(alignment, elementSize * elementCount)")

    def vector_align(m):
        def bad(w):
            x = p + n * w
            y = x + pad(x, a)
            end = y + (0 if m else pad(y, w))
            return z.Or((end + 4) % 4 != 0, end % w != 0)

        return z.Or(*[bad(w) for w in (1, 2, 4, 8)])

    prove(
        start,
        "fb_vector_align",
        "both length word and first element are aligned",
        "omit element alignment pass",
        True,
        vector_align,
    )
    f = fn(BUILD, "PrependUOffset")
    delta = f.num(r"buffer.size - Int64\(target\) \+ (\d+)")
    prove(
        f,
        "fb_refer",
        "relative word recovers original target after arbitrary prefix growth",
        "omit offset word width",
        z.And(t > 0, t <= p, p + 4 <= total, total < 2**31, p % 4 == 0),
        lambda m: total - p - 4 + wide(z.Extract(31, 0, p - t + (0 if m else delta))) != total - t,
    )
    f = fn(BUILD, "EndTable")
    f.need(
        "vtableUse = candidate",
        "VTableEquals(candidate, previous, vtableSize)",
        "vtableUse = previous",
        "Int32(UInt32(vtableUse)) - Int32(tableOffset)",
    )
    fn(RT, "TableView.GetVTable").need("pos - Int64(ReadScalar(data, pos, 0i32))")
    prove(
        f,
        "fb_signed_vtable",
        "new and reused vtables resolve on either side of a table",
        "read displacement as unsigned",
        z.And(p > 0, t > 0, total < 2**31, p <= total, t <= total),
        lambda m: total - p - (z.ZeroExt if m else z.SignExt)(32, z.Extract(31, 0, t - p)) != total - t,
    )
    f = fn(BUILD, "Slot")
    f.need(
        "field < 0 || field >= fieldCount",
        "fieldLocations[field] = buffer.size",
        "field > highestField",
        "highestField = field",
    )
    hi = bv("high", 64)
    prove(
        f,
        "fb_slot_fold",
        "the new highest field covers the old and new slot",
        "reverse comparison",
        z.And(i < n, hi >= -1, hi < n),
        lambda m: z.If(i < hi if m else i > hi, i, hi) < z.If(hi >= i, hi, i),
    )
    for ty, sz in [("Offsets", 4), ("Bool", 1), ("I32", 4), ("U32", 4), ("U64", 8)]:
        f = fn(BUILD, "CreateVector" + ty)
        width = f.num(r"StartVector\((\d+), values.size")
        dec = f.num(r"idx = values.size - (\d+)")
        f.need("while (idx >= 0)", "values[idx]", "idx--", "PrependU32(UInt32(values.size))")
        # After i prepends, the next write ends i widths before the tail.
        prove(
            f,
            "fb_reverse_" + ty,
            "reverse prepend places each " + ty + " element at its original index",
            "start reverse loop one index earlier",
            z.And(i < n, n * sz < 2**31),
            lambda m: n * width - (i + 1) * width != (n - dec - int(m) - i) * sz,
        )
    for bits in [16, 32, 64]:
        f = fn(BUILD, "pushSmall", "value: UInt" + str(bits))
        x = bv("scalar", bits)
        lanes = re.findall(
            r"storage.write\(start(?: \+ (\d+))?, UInt8\(\(?value(?: >> (\d+)\))? & 0xffu", f.body
        )

        def bad(m):
            bytes_ = {
                int(j or 0): z.Extract(7, 0, z.LShR(x, int(shift or 0) - (8 if m and j == "1" else 0)))
                for j, shift in lanes
            }
            return z.Concat(*[bytes_[i] for i in reversed(range(bits // 8))]) != x

        prove(
            f,
            "fb_little_" + str(bits),
            "native little-endian reconstruction of every " + str(bits) + "-bit word",
            "duplicate low byte in lane one",
            True,
            bad,
        )


def vectors():
    head = fn(RT, "Vector.Data").num(r"pos \+ (\d+)")
    n, i, p = z.Ints("count index pos")
    for f in functions(RT):
        if f.name != "Vector.Get" or "defaultval" not in f.sig:
            continue
        ty = f.sig.split(": ")[-1]
        width = 1 if ty == "Bool" else 4 if ty == "Rune" else int(re.search(r"\d+", ty)[0]) // 8
        f.need("CJC_ASSERT(i < size())", "ReadScalar(data, Data() + Int64(i)")
        stride = int(f.capture(r"Int64\(i\) \* (\d+)")) if "*" in f.body else 1
        prove(
            f,
            "fb_get_" + ty,
            ty + " read is aligned and confined to its element",
            "increase address stride",
            z.And(0 <= i, 0 <= p, i < n, (p + 4) % width == 0, p + 4 + n * width < 2**31),
            lambda m: z.Or(
                (p + head + i * (stride + int(m))) % width != 0,
                p + head + i * (stride + int(m)) + width > p + 4 + n * width,
            ),
        )
    f = fn(RT, "Vector.GetOffset")
    f.need("CJC_ASSERT(i < size())", "return elementPos + Int64(ReadScalar(data, elementPos, 0u32))")
    s = f.num(r"Int64\(i\) \* (\d+)")
    d = z.Int("delta")
    prove(
        f,
        "fb_offset_base",
        "offset target is relative to indexed element",
        "add displacement to vector data base",
        z.And(i < n, d > 0),
        lambda m: p + head + (0 if m else i * s) + d != p + 4 + i * 4 + d,
    )


def run():
    bounds()
    builder()
    vectors()
    cjo_layouts()


def cjo_layouts():
    f = fn(CJO, "verifyField")
    f.need(
        "if (previous == 0) { 0 } else { Int64(data[previous]) }",
        "tag == 0 || tag > layouts.size || verifyTable(target, layouts[tag - 1])",
    )
    bias = f.num(r"layouts\[tag - (\d+)\]")
    c = constants(SCHEMA)
    for name, prefix in [
        ("declInfo", "DECL_INFO"),
        ("semaTyInfo", "SEMA_TY_INFO"),
        ("exprInfo", "EXPR_INFO"),
    ]:
        literal = norm(source(CJO)).split("let " + name + " = TableUnion([", 1)[1].split("])", 1)[0]
        # Count nested layout arrays at the outermost level only.
        depth = 0
        length = 0
        for ch in literal:
            if ch == "[":
                if not depth:
                    length += 1
                depth += 1
            elif ch == "]":
                depth -= 1
        if depth or length < 1:
            raise ValueError(name)
        tags = [v for k, v in c.items() if k.startswith("MF_" + prefix + "_") and v != 0]
        tag = bv("tag", 8)
        known = z.Or(*[tag == v for v in tags])

        def bad(m):
            opaque = z.Or(tag == 0, z.UGT(tag, length))
            idx = tag - bias + int(m)
            return z.Or(known == opaque, z.And(z.Not(opaque), z.Or(z.UGE(idx, length), idx + 1 != tag)))

        prove(
            f,
            "cjo_layout_" + name,
            f"{length} compact layouts cover exactly the known nonzero {name} tags",
            "use one-based tag as array index",
            True,
            bad,
        )
