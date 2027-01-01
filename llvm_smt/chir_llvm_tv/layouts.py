"""Parse target data layouts and compare offset recurrences to independent ABI models."""

import re

import z3 as z

from core import (
    CG,
    LAY,
    LL,
    WASM,
    body,
    bv,
    capture,
    check,
    extend,
    low,
    need,
    refinement,
    require,
)

TRIPLE = "packages/option/src/Triple.cj"


def data_layout(arch, os):
    need(body(TRIPLE, "ArchToString").code, f'ArchType.{arch} => "{arch.lower()}"')
    need(body(TRIPLE, "OSToString").code, f'OSType.{os} => "{os.lower()}"')
    need(body(TRIPLE, "IsWasm").code, "return arch == ArchType.WASM32")
    code = body(CG + "CGModule.cj", "GetDataLayoutString").code
    if arch == "WASM32":
        text = capture(code, r'if \(target.IsWasm\(\)\) { return "([^"]+)"')
    elif arch == "AARCH64":
        text = capture(
            code,
            r'if \(target.arch == ArchType.AARCH64 \|\| target.arch == ArchType.ARM64\) { return "([^"]+)"',
        )
    else:
        text = capture(code, r'} return "([^"]+)" }$')
    init = body(LL, "LLLayout.init").code
    ptr = int(capture(init, r"ptrBytes\[0\] = \((\d+),"))
    align = {int(k): int(a) for k, a in re.findall(r"intAlign\[(\d+)\] = LLAlignment\((\d+),", init)}
    unit = int(capture(body(LL, "ParseAlignment").code, r"ParseNumber\(fields\[index\]\) / (\d+)"))
    need(
        init,
        "ParseNumber(fields[1]) / 8",
        "intAlign[UInt32(ParseNumber(head[1..]))] = ParseAlignment(fields, 1)",
    )
    for item in text.split("-"):
        kind, *args = item.split(":")
        if kind == "p":
            ptr = int(args[0]) // 8
            require(int(args[1]) // unit == ptr, "unsupported pointer alignment")
        elif re.fullmatch("i[0-9]+", kind):
            align[int(kind[1:])] = max(1, int(args[0]) // unit)
    return ptr, align


def llvm():
    align = body(LL, "AlignTo")
    delta = int(capture(align.code, r"return \(value \+ align - (\d+)\) / align \* align"))

    def place(v, a):
        return z.UDiv(v + a - delta, a) * a

    v = z.BitVec("size", 64)
    store = body(LL, "StoreSize")
    bias, unit = map(int, capture(store.code, r"\(SizeBits\(ty\) \+ (\d+)\) / (\d+)"))
    check(
        store,
        "store_bytes",
        z.LShR(v, 3) + z.If((v & 7) == 0, bv(0, 64), bv(1, 64)),
        z.UDiv(v + bias, unit),
        z.UDiv(v, unit),
        "least bytes for arbitrary bit length",
        "round down partial byte",
        z.ULE(v, -8),
    )
    for a in (2, 4, 8, 16):
        check(
            align,
            f"align_{a}",
            v + ((-v) & (a - 1)),
            place(v, a),
            z.UDiv(v, a) * a,
            "least aligned address above or equal to input",
            "drop ceiling adjustment",
            z.ULE(v, -a),
        )
    site = body(LL, "StructLayout")
    need(
        site.code,
        "if (!ty.packed) { offset = AlignTo(offset, Align(ty.elems[i])) }",
        "offsets[i] = offset offset += AllocSize(ty.elems[i])",
        "AlignTo(offset, FieldAlignment(ty))",
    )
    need(body(LL, "FieldAlignment").code, "if (!ty.packed)", "max(a, Align(e))")
    need(body(LL, "AllocSize").code, "AlignTo(StoreSize(ty), Align(ty))")
    need(body(LL, "Align").code, "Alignment(ty).abi")
    native = body(LAY, "PrimitiveLLVMLayout")
    clause = native.code.split("TYPE_UINT_NATIVE =>")[1].split("case TypeKind.TYPE_FLOAT16")[0]
    widths = {
        arch: int(w)
        for cond, w in re.findall(r"if (.*?) { generated = unsafe { LLVMInt(\d+)TypeInContext", clause)
        for arch in re.findall(r"ArchType\.(\w+)", cond)
    }
    # Independent target records. Field zero is a variable-sized byte array.
    targets = [
        ("X86_64", "LINUX", 8, ["p", 8, 64]),
        ("AARCH64", "LINUX", 8, [16, "p", 8]),
        ("WASM32", "JS", 4, ["p", 32, 32]),
        ("WASM32", "WASI", 4, ["p", 64, 64]),
    ]
    for arch, os, p, fields in targets:
        ptr, table = data_layout(arch, os)
        label = arch.lower() + ("_" + os.lower() if arch == "WASM32" else "")
        n = widths[arch]
        x, y = z.BitVecs("x y", 64)
        if arch == "X86_64":
            ref, res, bad = (
                low(extend(x, 65) + extend(y, 65), 64),
                extend(low(x, n) + low(y, n), 64),
                extend(low(x, n // 2) + low(y, n // 2), 64),
            )
        elif arch == "AARCH64":
            ref, res, bad = (
                extend(z.Extract(63, 5, x), 64, True),
                extend(low(x, n) >> 5, 64, True),
                extend(low(x, n // 2) >> 5, 64, True),
            )
        elif os == "JS":
            ref, res, bad = (x + y) & 0xFFFFFFFF, extend(low(x, n) + low(y, n), 64), x + y
        else:
            ref, res, bad = (
                z.ULT(x & 0xFFFFFFFF, y & 0xFFFFFFFF),
                z.ULT(low(x, n), low(y, n)),
                z.ULT(x, y),
            )
        check(
            native,
            "native_" + label,
            ref,
            res,
            bad,
            "native-width operation versus target ABI",
            "use other pointer width",
        )

        def layout(oracle=False, skip=False, fields=fields, ptr=ptr, table=table, p=p):
            off = v
            offsets = []
            largest = 1
            for field in fields:
                size = (p if oracle else ptr) if field == "p" else field // 8
                a = size if oracle or field == "p" else table[field]
                largest = max(largest, a)
                off = (off + a - 1) & (-a) if oracle else off if skip else place(off, a)
                offsets.append(off)
                off += size if oracle else place(bv(size, 64), a)
            total = (off + largest - 1) & (-largest) if oracle else place(off, largest)
            return z.Concat(*offsets, total)

        check(
            site,
            "record_" + label,
            layout(True),
            layout(),
            layout(skip=True),
            "all member offsets and tail padding after byte prefix",
            "treat fields as packed",
            z.ULE(v, 2 ** (8 * p) - 64),
        )
    element = body(LL, "ElementAt")
    need(element.code, "offsets[i] <= offset", "found = i")
    a, b, c = z.BitVecs("middle last at", 64)

    def scan(strict):
        found = 0
        for i, offset in enumerate((bv(0, 64), a, b)):
            found = z.If((z.ULT if strict else z.ULE)(offset, c), i, found)
        return found

    check(
        element,
        "field_lookup",
        z.If(z.ULT(c, a), 0, z.If(z.ULT(c, b), 1, 2)),
        scan(False),
        scan(True),
        "last containing field including equal offsets",
        "use strict start comparison",
        z.ULE(a, b),
    )


def niche():
    site = body(LAY, "EnumLayout")
    need(
        site.code,
        "ctors.len == 2 && nonempty == 1",
        "if (args == 2) { payload = arg; payloadIndex = i }",
        "CanUseStructNiche(ty, def, arg, elem, payloadIndex)",
        "ArenaCGTypeLayout(elem.valueType, elem.layoutType, elem.knownSize, elem.knownAlignment",
        "EXHAUSTIVE_ASSOCIATED_OPTION_LIKE_STRUCT_NICHE",
    )
    need(
        body(LAY, "CanUseStructNiche").code,
        "!options.disableReflection",
        "ty.row.argLen != 0",
        "HasNonNullRefAtStart(payload, layout)",
    )
    need(
        body(LAY, "HasNonNullRefAtStart").code,
        "GetOffsetOfElement(layout.valueType, physical) != 0u64",
        "LLVMGetPointerAddressSpace(field.valueType) } != 1u32",
    )
    tag = body(CG + "IRBuilderAggregate.cj", "GetOptionLikeReferenceTag")
    need(
        tag.code,
        "CreateLoad(ArenaCGType.GetRefType(GetLLVMContext()), value",
        "IsAntiOptionLike()) { CallIntrinsicIsNonNull(reference) } else { CallIntrinsicIsNull(reference) }",
    )
    anti = int(capture(body(LAY, "IsAntiOptionLike").code, r"GetAssociatedPayloadIndex\(\) == (\d+)"))
    alloc = CG + "IRBuilderMemory.cj"
    need(
        body(alloc, "CreateEntryAlloca", "cgType: ArenaCGType").code,
        "CreateEntryAlloca(allocatedType, name: name)",
    )
    need(
        body(alloc, "CreateEntryAlloca", "valueType: LLVMTypeRef").code,
        "IsTypeContainsRef(valueType)",
        "LLVMConstNull(valueType)",
        "CreateStore(nullVal, result)",
    )
    make = body(CG + "TupleExprImpl.cj", "GenerateStructNicheEnum")
    cutoff = int(capture(make.code, r"OperandCount\(\) <= (\d+)"))
    need(make.code, 'name: "enum.none"', "chirExpr.Operand(1)", "CreateStore(payload, storage)")
    for w in (32, 64):
        ref, tail = z.BitVecs("ptr data", w)
        some, second = z.Bools("some second")
        value = z.Concat(tail, ref)
        count = z.If(some, 2, 1)
        storage = z.If(count <= cutoff, bv(0, 2 * w), value)

        def decode(p, second=second):
            return z.If(z.If(second, 1, 0) == anti, p != 0, p == 0)

        check(
            tag,
            f"niche_selector_{w}",
            some == second,
            decode(low(storage, w)),
            decode(z.Extract(2 * w - 1, w, storage)),
            "selector round trip for both constructor orders",
            "read next field as reference",
            ref != 0,
        )
        check(
            site,
            f"niche_payload_{w}",
            z.If(some, value, bv(0, 2 * w)),
            storage,
            z.If(count < cutoff, bv(0, 2 * w), value),
            "niche value preserves full payload or zeroed storage",
            "strict empty arity test",
            ref != 0,
        )
    reorder = body(LAY, "TryReorderStructFields")
    need(
        reorder.code,
        "reorderedSize >= originalSize",
        "HasNonNullRefAtStart(ty, ArenaCGTypeLayout(original",
        "!HasNonNullRefAtStart(ty, ArenaCGTypeLayout(reordered",
    )
    old, new = z.BitVecs("old new", 64)
    before, after = z.Bools("before after")
    accept = z.And(new < old, z.Not(z.And(before, z.Not(after))))
    refinement(
        reorder,
        "retain_niche",
        z.Implies(before, after),
        accept,
        new < old,
        "smaller record retains existing offset-zero reference",
        "ignore displaced reference",
    )


def wasm():
    site = body(WASM, "layoutOfDef")
    need(site.code, "(off + al - 1u32) & (!(al - 1u32))", "offsets.add(off)", "off += sz")
    header = int(capture(site.code, r"def.kind == 2u8\) { (\d+)u32 } else { 0u32 }"))
    floor, bias = map(
        int, capture(site.code, r"if \(off < (\d+)u32\) { \d+u32 } else { \(off \+ (\d+)u32\)")
    )
    v = z.BitVec("prefix", 32)
    for cls in (False, True):
        for a in (2, 4, 8):
            start = v + (header if cls else 0)
            offset = (start + a - 1) & (-a)

            def pack(loc, a=a):
                end = loc + a
                return z.Concat(loc, z.If(z.ULT(end, floor), bv(floor, 32), (end + bias) & ~bias))

            ref = z.UDiv(v + (4 if cls else 0) + a - 1, a) * a
            check(
                site,
                f"wasm_{'class' if cls else 'struct'}_align{a}",
                z.Concat(ref, z.UDiv(ref + a + 7, 8) * 8),
                pack(offset),
                pack(start),
                "aligned scalar after byte fields and minimum eight-byte allocation",
                "omit field rounding",
                z.ULE(v, -32),
            )
    sizes = body(WASM, "byteSizeOf")
    field = body(WASM, "fieldOffsetAndType")
    need(sizes.code, "row.auxBits > UInt64(UInt32.Max / stride)", "UInt32(row.auxBits) * stride")
    need(field.code, "idx < 0 || idx > Int64(UInt32.Max / stride)", "UInt32(idx) * stride")
    count = z.BitVec("count", 64)
    # Split by the actual storage sizes to keep the divisions constant.
    for n in (1, 2, 4, 8):
        ref = z.ULE(extend(count, 68) * n, 0xFFFFFFFF)
        bound = 0xFFFFFFFF // n
        check(
            sizes,
            f"varray_size_{n}",
            ref,
            z.ULE(count, bound),
            z.ULT(count, bound),
            "wasm32 allocation fits before narrowing count",
            "reject largest valid count",
        )
    base, delta, mul = map(int, capture(field.code, r"UInt32\((\d+) \+ \(idx - (\d+)\) \* (\d+)\)"))
    need(sizes.code, "8u32 + 8u32 * maxP")
    i, n = z.BitVecs("field payloads", 32)
    off = base + (i - delta) * mul
    refinement(
        field,
        "wasm_enum_offset",
        z.ULE(off + 8, 8 + 8 * n),
        z.ULE(i, n),
        z.ULE(i, n + 1),
        "one-based payload slot fits reserved enum bytes",
        "allow one past payload",
        z.UGT(i, 0),
        z.ULT(n, 0x1FFFFFFD),
        z.UGE(n, 3),
    )


def build():
    llvm()
    niche()
    wasm()
