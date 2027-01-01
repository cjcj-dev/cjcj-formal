"""Compose independently extracted writer, vtable layout, verifier and getter."""

from core import (
    BUILD,
    CH,
    CJO,
    MOD,
    READ,
    RT,
    SCHEMA,
    bv,
    constants,
    fn,
    functions,
    lookup,
    prove,
    re,
    val,
    z,
)


def canon(s):
    return s.replace("_", "").lower()


def default(c, s):
    if s in c:
        return c[s]
    if s in ("false", "true"):
        return int(s == "true")
    return int(re.sub("[ui]\\d+$", "", s))


def producers(path, chir):
    out = {}
    for f in functions(path):
        if f.test_only:
            continue
        if chir:
            if "Builder.add_" not in f.name:
                continue
            table = f.name.split("Builder.")[0]
            opening = fn(path, table + "Builder.init")
        else:
            if not f.name.startswith("Create"):
                continue
            table = f.name[6:]
            opening = f
        if not re.search(r"builder.StartTable[(][0-9]", opening.body):
            continue
        count = opening.num(r"builder.StartTable\((\d+)\)")
        for kind, slot, name, d in re.findall(
            r"builder\.Add(\w+)\((\d+), \x60?(\w+)\x60?(?:, defaultValue: ([-.\w]+))?\)", f.body
        ):
            if kind == "Float64":
                continue
            key = (table, canon(name))
            if key in out:
                raise ValueError(key)
            out[key] = (kind, int(slot), count, d or "0")
    return out


def field_vcs(part):
    chir = bool(part)
    base = CH + "CHIRFlatBuffer" if chir else MOD + "ModuleFormat"
    readers = base + ("Bindings" + part if chir else "ReadBindings")
    c = constants(base + "Schema")
    writers = producers(base + "WriteBindings" + part, chir)
    end = fn(BUILD, "EndTable")
    head, stride = map(
        int, re.search(r"WriteVTableWord\(candidate, (\d+) \+ idx \* (\d+)", end.body).groups()
    )
    vt0, step, sz = map(
        int, re.search(r"vtableSize = (\d+) \+ \(highestField \+ (\d+)\) \* (\d+)", end.body).groups()
    )
    end.need("let loc = fieldLocations[idx]", "if (loc == 0) { 0 } else { tableOffset - loc }")
    fn(BUILD, "StartTable").need("highestField = -1")
    fn(BUILD, "Slot").need(
        "fieldLocations[field] = buffer.size", "field > highestField", "highestField = field"
    )
    fetch = fn(RT, "TableView.GetOptionalFieldOffset")
    fetch.need("field < vtsize", "vtable + Int64(field)", "else { 0u16 }")
    rel = fn(BUILD, "PrependUOffset").num(r"buffer.size - Int64\(target\) \+ (\d+)")
    fn(RT, "TableView.GetPointer").need(
        "pointerPos = pos + Int64(fieldOffset)",
        "fieldOffset != 0u16",
        "Some(pointerPos + Int64(ReadScalar(data, pointerPos, 0u32)))",
        "None",
    )
    for f in functions(readers):
        if f.test_only:
            continue
        match = re.fullmatch(r"PackageFormat_(\w+)\.Get(\w+)", f.name)
        if not match:
            continue
        table, attr = match.groups()
        key = (table, canon(attr))
        if key not in writers:
            continue
        kind, slot, count, d = writers[key]
        call = re.search(r"Get(Field|Pointer)\((\w+)(?:, ([-.\w]+))?\)", f.body)
        if not call:
            continue
        op, tag, rd = call.groups()
        if op == "Pointer" and ("Some(" not in f.body or "None" not in f.body):
            continue
        off = c[tag]
        verify = fn(readers, "PackageFormat_" + table + ".Verify")
        pointer = kind == "Offset"
        if pointer != (op == "Pointer"):
            raise ValueError((f, kind, op))
        add = fn(BUILD, "Add" + kind, "value: UInt8" if kind == "U8" else "")
        add.need(
            "if (value == " + ("0u32" if pointer else "defaultValue") + ") { return }",
            "Prepend",
            "Slot(field)",
        )
        bits = 32 if pointer else 8 if kind == "Bool" else int(kind[1:])
        wd, rd = default(c, d), default(c, rd or "0")
        if pointer:
            vt = verify.capture(r"VerifyOffset(?:Required)?\(verifier, (" + tag + r")\)")
            f.need("GetPointer(" + tag + ")", "Some(", "None")
            required = "VerifyOffsetRequired(verifier, " + tag + ")" in verify.body
        else:
            ty = f.sig.split(": ")[-1]
            expected = "Bool" if kind == "Bool" else ("UInt" if kind[0] == "U" else "Int") + str(bits)
            if ty != expected:
                raise ValueError((f, ty, expected))
            # MultiBranch has a wire accessor but no corresponding VerifyField.
            # Its getter still participates in the round trip. See findings.py.
            vt = (
                None
                if (table, attr) == ("MultiBranch", "SourceExpr")
                else verify.capture(
                    r"VerifyField(?:Required)?<"
                    + ty
                    + r">\(verifier, ("
                    + tag
                    + "), "
                    + str(bits // 8)
                    + r"\)"
                )
            )
            fn(RT, "TableView.GetField", "defaultval: " + ty).need(
                "fieldOffset != 0u16", "pos + Int64(fieldOffset)", "else { defaultval }"
            )
            required = False
        # Model one arbitrary field with other slots already populated. The
        # tail-relative table and field positions differ by a uint16 voffset.
        # The final base can move after the builder writes additional tables.
        high = bv("other_high", 16)
        x = bv("source", bits)
        distance = bv("field_distance", 16)
        here = bv("tail_after")
        total = bv("length")
        table_tail = here + z.ZeroExt(16, distance)
        present = x != wd
        pre = [
            high >= -1,
            high < count,
            high != slot,
            z.UGE(distance, 4),
            z.ULE(distance, 65535 - bits // 8),
            here >= bits // 8,
            here <= 0x7FFE0000,
            table_tail < total,
            (total - here) % (bits // 8) == 0,
        ]
        if required:
            pre.append(present)
        if kind == "Bool":
            pre.append(z.ULE(x, 1))
        if pointer:
            pre.append(z.Or(x == 0, z.And(x > 0, x <= here - 4)))
            payload = here - 4 - x + rel
            wanted = z.If(x == 0, val(0), total - x)
        else:
            lanes = [z.Extract(i + 7, i, x) for i in range(0, bits, 8)]
            payload = z.Concat(*reversed(lanes)) if bits > 8 else lanes[0]
            wanted = x
        hi = z.If(z.And(present, high < slot), val(slot, 16), high)
        size = vt0 + (hi + step) * sz
        address = val(head + slot * stride, 16)
        # Split the absent path before address arithmetic. Keeping an
        # optional offset inside modular addition defeats cancellation.
        word = z.simplify(z.Extract(15, 0, table_tail - here))
        pos = z.simplify(total - table_tail + z.ZeroExt(16, word))
        decoded = z.simplify(pos + payload if pointer else payload)

        def bad(m):
            read_at = val(off + 2 * int(m), 16)
            covered = z.ULT(read_at, size)
            hit = z.And(present, here != 0, covered, read_at == address, word != 0)
            got = z.If(hit, decoded, val(rd, bits))
            return z.Or(
                got != wanted,
                hit != present,
                z.And(
                    present,
                    z.Or(slot >= count, pos != total - here, False if vt is None else address != c[vt]),
                ),
            )

        prefix = "chir" if chir else "cjo"
        prove(
            f,
            prefix + "_" + table + "_" + attr,
            f"{table}.{attr} slot {slot}, "
            + ("relative pointer" if pointer else f"{bits}-bit value and default")
            + " after vtable trimming",
            f"read {attr} from VT {off + 2} instead of {off}",
            z.And(*pre),
            bad,
        )


def tags():
    # A dispatch result denotes the verifier selected, independently of the
    # result of that verifier. Unknown tags are opaque in these bindings.
    tag = bv("union_tag", 8)
    for part, group, prefix in [
        ("", "DeclInfo", "DECL_INFO"),
        ("", "ExprInfo", "EXPR_INFO"),
        ("", "SemaTyInfo", "SEMA_TY_INFO"),
        ("Core", "TypeElem", "TYPE_ELEM"),
        ("Core", "CustomTypeDefElem", "CUSTOM_TYPE_DEF_ELEM"),
        ("Expression", "ExpressionElem", "EXPRESSION_ELEM"),
        ("Value", "ValueElem", "VALUE_ELEM"),
    ]:
        c = constants(CH + "CHIRFlatBufferSchema" if part else SCHEMA)
        p = ("CHIRFB_" if part else "MF_") + prefix + "_"
        byname = {
            canon(k[len(p) :]): v
            for k, v in c.items()
            if k.startswith(p) and k[len(p) :] not in ("NONE", "MAX") and v
        }
        f = fn(CH + "CHIRFlatBufferBindings" + part if part else READ, "Verify" + group)
        if part:
            cases = re.findall(r"case (\d+)u8 => verifier.VerifyTable.*?PackageFormat_(\w+)\(", f.body)
            f.need("case 0u8 => true", "case _ => true")
        else:
            cases = re.findall(
                r"if \(ty == (\w+)\) { return verifier.VerifyTable.*?PackageFormat_(\w+)\(", f.body
            )
            f.need("return true")
        routes = [(int(t) if part else c[t], byname[canon(name)]) for t, name in cases]

        def bad(m):
            got = lookup(tag, routes[int(m) :], val(0, 8))
            known = z.Or(*[tag == i for i in byname.values()])
            return got != z.If(known, tag, val(0, 8))

        prove(
            f,
            "dispatch_" + group,
            f"{len(byname)} alternatives select their schema verifier over all 256 tags",
            "remove first union arm",
            True,
            bad,
        )
    c = constants(SCHEMA)
    f = fn(READ, "VerifyConstValue")
    routes = [
        (c[t], int(w))
        for t, w in re.findall(
            r"ty == (\w+)\) { return VerifyUnionStruct\(verifier, obj, (\d+), \2\)", f.body
        )
    ]
    f.need(
        "ty == MF_CONST_VALUE_ARRAY_VALUE",
        "PackageFormat_ArrayValue",
        "ty == MF_CONST_VALUE_STRING_VALUE",
        "VerifyString(obj)",
    )
    routes.extend([(c["MF_CONST_VALUE_ARRAY_VALUE"], 11), (c["MF_CONST_VALUE_STRING_VALUE"], 12)])
    g = fn(CJO, "verifyConstant")
    paths = []
    for tags, bits in re.findall(r"case ([\d |]+) => verifier.Verify<UInt(\d+)>", g.body):
        paths.extend((int(i), int(bits) // 8) for i in tags.split("|"))
    paths.extend(
        [
            (g.num(r"case (\d+) => verifyTable\(pos, arrayValue"), 11),
            (g.num(r"case (\d+) => verifyString"), 12),
        ]
    )
    prove(
        g,
        "constant_layout",
        "constant storage classes agree between both verifiers",
        "drop first numeric tag",
        True,
        lambda m: lookup(tag, paths[int(m) :], val(0, 8)) != lookup(tag, routes, val(0, 8)),
    )


def run():
    for part in ("", "Core", "Expression", "Package", "Value"):
        field_vcs(part)
    tags()
