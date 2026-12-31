"""ABI offset recurrences and Option encodings."""

import re

from core import (
    CL,
    LL,
    TARGETS,
    WA,
    B,
    arm,
    eq,
    fn,
    grab,
    kind,
    need,
    require,
    resize,
    z,
)


def options(n):
    src = fn("codegen/IRBuilderAggregate", "GetOptionLikeReferenceTag")
    anti, normal = grab(
        r"IsAntiOptionLike\(\)\) \{ CallIntrinsicIs(\w+)\(reference\) \}\s*else \{ CallIntrinsicIs(\w+)",
        src[1],
    )
    idx = int(grab(r"GetAssociatedPayloadIndex\(\) == (\d+)", fn(CL, "IsAntiOptionLike")[1]))
    need(
        fn(CL, "HasNonNullRefAtStart")[1],
        "physical) != 0u64",
        "LLVMGetPointerAddressSpace(field.valueType) } != 1u32",
    )
    need(fn(CL, "CanUseStructNiche")[1], "HasNonNullRefAtStart(payload, layout)")
    tag, which = z.Bools("tag payload_constructor_index")

    def decode(p):
        predicates = {"NonNull": p != 0, "Null": p == 0}
        return z.If(which == bool(idx), predicates[anti], predicates[normal])

    for struct in (False, True):
        encoder = fn(
            "codegen/TupleExprImpl", "GenerateStructNicheEnum" if struct else "GenerateOptionLikeRefEnum"
        )
        count = int(grab(r"OperandCount\(\) <= (\d+)", encoder[1]))
        if struct:
            need(
                encoder[1],
                'CreateEntryAlloca(enumType, name: "enum.none")',
                "CreateStore(payload, storage)",
            )
            need(src[1], "CreateLoad(ArenaCGType.GetRefType")
        else:
            need(encoder[1], "LLVMConstNull", "chirExpr.Operand(1)")
        w = 2 * n if struct else n
        key = ("struct_niche_" if struct else "reference_niche_") + str(n)
        value = z.BitVec("payload", w)

        def encode(t, v, threshold=count, w=w):
            nargs = z.If(t == which, 2, 1)
            return z.If(nargs <= threshold, B(0, w), v)

        def unpack(word, upper=False, w=w):
            ref = z.Extract(w - 1, w - n, word) if upper else resize(word, n)
            return decode(ref), word

        word = encode(tag, value)
        eq(
            key + "_decode",
            src,
            "decode constructor order and recover non-null payload",
            "load second word" if struct else "invert null test",
            unpack(word),
            (tag, z.If(tag == which, value, B(0, w))),
            unpack(word, True) if struct else (z.Not(decode(word)), word),
            resize(value, n) != 0,
        )
        raw = z.BitVec("encoded", w)
        valid = z.Or(raw == 0, resize(raw, n) != 0)
        recovered, _ = unpack(raw)
        eq(
            key + "_encode",
            encoder,
            "canonical representations survive decode and re-encode",
            "treat both arities as None",
            encode(recovered, raw),
            raw,
            encode(recovered, raw, count + 1),
            valid,
        )


def abi():
    src = fn("codegen/CGModule", "GetDataLayoutString")
    layouts = re.findall(r'return "(e-[^"]+)"', src[1])
    need(src[1], "if (target.IsWasm())", "ArchType.AARCH64", "ArchType.X86_64")
    # Non-Darwin, non-MinGW data layouts. Address space 0 defaults to 8 bytes.
    text = fn(LL, "LLLayout.init")[1]
    default = int(grab(r"ptrBytes\[0\] = \((\d+),", text))
    scale = int(grab(r"ParseNumber\(fields\[1\]\) / (\d+)", text))
    need(fn(LL, "ParseAlignment")[1], "max(1u64, ParseNumber(fields[index]) / 8)")
    for target, sz in TARGETS.items():
        layout = layouts[3 if sz == 32 else -2 if target == "aarch64" else -1]
        p = re.search(r"-p:(\d+):(\d+)", layout)
        ptr = int(p[1]) // scale if p else default
        alignment = int(p[2]) // scale if p else default
        i64 = int(grab(r"i64:(\d+)", layout)) // 8
        require((ptr, alignment, i64) == (sz // 8, sz // 8, 8), layout)
        yield ptr


def ll_align(v, a):
    delta = int(grab(r"value \+ align - (\d+)\) / align \* align", fn(LL, "AlignTo")[1]))
    return z.UDiv(v + a - delta, a) * a


def round_up(v, a):
    return (v + a - 1) & (-a)


def llvm_records(ptr):
    src = fn(LL, "StructLayout")
    need(
        src[1],
        "if (!ty.packed)",
        "offset = AlignTo(offset, Align(ty.elems[i]))",
        "offsets[i] = offset",
        "offset += AllocSize(ty.elems[i])",
        "AlignTo(offset, FieldAlignment(ty))",
    )
    need(fn(LL, "FieldAlignment")[1], "if (!ty.packed)", "max(a, Align(e))")
    need(fn(LL, "AllocSize")[1], "AlignTo(StoreSize(ty), Align(ty))")
    need(fn(LL, "SizeBits")[1], "AllocSize(ty.elem.getOrThrow()) * ty.count * 8")
    n = 8 * ptr
    # Prefix byte array, pointer, i64 array, suffix byte. The small count
    # leaves headroom for the full allocation on wasm32 as well.
    prefix = resize(z.BitVec("prefix_bytes", 24), 64)
    count = resize(z.BitVec("array_count", 24), 64)
    for packed in (False, True):
        p = 1 if packed else ptr
        a = 1 if packed else 8
        offset = ll_align(prefix, p)
        second = ll_align(offset + ptr, a)
        last = second + count * ll_align(B(8, 64), 8)
        total = ll_align(last + 1, a)
        o = round_up(prefix, p)
        s = round_up(o + ptr, a)
        t = s + (count << 3)
        eq(
            ("packed_" if packed else "unpacked_") + "record_" + str(n),
            src,
            "pointer and array offsets, stride and final size vs mask rounding",
            "use opposite pointer size",
            (offset, second, last, total),
            (o, s, t, round_up(t + 1, a)),
            (ll_align(prefix, 1 if packed else 12 - ptr), ll_align(offset + 12 - ptr, a), last, total),
        )
    src = fn(LL, "ElementAt")
    need(src[1], "offsets[i] <= offset", "found = i")
    byte = z.BitVec("byte", 64)

    def search(cmp):
        result = B(0, 8)
        for i, v in enumerate((offset, second, last), 1):
            result = z.If(cmp(v, byte), B(i, 8), result)
        return result

    # Last offsets above refer to the packed variant. Coincident array
    # and suffix offsets are valid when the count is zero.
    ref = z.If(
        z.ULT(byte, prefix),
        B(0, 8),
        z.If(
            z.ULT(byte, prefix + ptr),
            B(1, 8),
            z.If(z.ULT(byte, prefix + ptr + count * 8), B(2, 8), B(3, 8)),
        ),
    )
    eq(
        "packed_lookup_" + str(n),
        src,
        "offset inversion including zero-length array",
        "strict comparison skips exact field start",
        search(z.ULE),
        ref,
        search(z.ULT),
        z.ULT(byte, total),
    )


def wasm_layout():
    fields = fn(WA, "fieldOffsetAndType")
    size = fn(WA, "byteSizeOf")
    record = fn(WA, "layoutOfDef")
    need(fn(WA, "fieldStorageSize")[1], "return 4u32", "return scalarByteSize(id)")
    for stride in (1, 2, 4, 8):
        elem = fn(WA, "scalarByteSize")[1]
        label = kind(True, stride * 8)
        a = arm(elem, "_" if stride == 4 else label)
        width = int(grab(r"^(\d+)u32", a))
        for is_index in (True, False):
            src = fields if is_index else size
            part = arm(src[1], "TYPE_VARRAY")
            need(
                part,
                "UInt32.Max / stride",
                "UInt32(idx) * stride" if is_index else "UInt32(row.auxBits) * stride",
            )
            num = z.BitVec("index" if is_index else "length", 64)
            v = resize(num, 68, is_index)
            exact = v * stride
            bad = z.Or(v < 0, exact > 0xFFFFFFFF)

            def result(bound, num=num, is_index=is_index, width=width):
                reject = z.Or(z.UGT(num, bound), num < 0 if is_index else False)
                return reject, z.If(reject, B(0, 32), resize(num, 32) * width)

            limit = 0xFFFFFFFF // width
            eq(
                ("varray_offset_" if is_index else "varray_size_") + str(stride),
                src,
                "checked wasm32 multiplication vs exact 68-bit address",
                "decrease maximum legal count",
                result(limit),
                (bad, z.If(bad, B(0, 32), resize(exact, 32))),
                result(limit - 1),
            )
        if stride == 1:
            continue
        before = resize(z.BitVec("previous_end", 30), 32)
        for is_tuple in (True, False):
            src = fields if is_tuple else record
            text = arm(src[1], "TYPE_TUPLE") if is_tuple else src[1]
            correction, mask = map(
                int, grab(r"off = \(off \+ al - (\d+)u32\) & \(!\(al - (\d+)u32", text)
            )
            off = (before + width - correction) & B(~(width - mask), 32)
            ref = z.UDiv(before + stride - 1, stride) * stride
            if is_tuple:
                need(arm(size[1], "TYPE_TUPLE"), "off += sz", "off < 8u32")

                def finish(v):
                    return z.If(z.ULT(v, 8), B(8, 32), v)

                total = finish(off + width)
                expected = finish(ref + stride)
            else:
                pad = int(grab(r"\(off \+ (\d+)u32\) & \(!7u32\)", text))
                total = (off + width + pad) & B(~7, 32)
                expected = z.UDiv(ref + stride + 7, 8) * 8
            eq(
                ("tuple_step_" if is_tuple else "struct_step_") + str(stride),
                src,
                "field placement and object end vs byte-count ceiling",
                "omit field alignment",
                (off, total),
                (ref, expected),
                (before, total),
            )


def build():
    for ptr in sorted(set(abi())):
        options(ptr * 8)
        llvm_records(ptr)
    wasm_layout()
