"""CR01 directories, rebasing, ownership, and bidirectional dispatch checks."""

from core import CH, DEC, ENC, bv, constants, fn, lookup, prove, re, source, val, wide, z

SC = CH + "CHIRFlatBufferSchema"
CHROOT = CH.removesuffix("ser/")


def directories():
    n, id, i = [bv(k) for k in ["rows", "id", "idx"]]
    f = fn(ENC, "WireUnionRows.Reserve")
    f.need("tags.add(0)", "offsets.add(0)", "return UInt32(tags.size)")
    step = f.body.count("tags.add(")
    prove(
        f,
        "wire_reserve",
        "the two directories advance together and issue a nonzero fresh ID",
        "return pre-insertion length",
        z.ULT(n, 0xFFFFFFFF),
        lambda m: z.Or(z.ULE(n + step - int(m), n), n + step - int(m) != n + f.body.count("offsets.add(")),
    )
    f = fn(ENC, "WireUnionRows.Set")
    k = f.num(r"tags\[Int64\(id\) - (\d+)\] = entry\[0\]")
    o = f.num(r"offsets\[Int64\(id\) - (\d+)\] = entry\[1\]")
    pre = z.And(z.UGT(id, 0), z.ULE(id, n))
    for name, kind, delta in [("Kind", "tags", k), ("Pos", "offsets", o)]:
        g = fn(DEC, "WireDirectory." + name)
        g.need("ArenaRequire(id > 0 && id <= count", "return")
        bias = g.num(kind + r"\.Get\(id - (\d+)")
        payload = bv("payload", 8 if name == "Kind" else 32)
        mem = z.Array("directory_" + kind, id.sort(), payload.sort())
        prove(
            g,
            "wire_" + kind,
            "Set and " + name + " select the same in-range directory item and preserve other rows",
            "read next row",
            pre,
            lambda m: z.Or(
                z.UGE(id - bias + int(m), n),
                z.Store(mem, id - delta, payload)[id - bias + int(m)] != payload,
                z.And(i != id - bias, z.Store(mem, id - delta, payload)[i] != mem[i]),
            ),
        )
    f = fn(DEC, "WireDirectory.init")
    f.need(
        "tags.isSome() && offsets.isSome()",
        "count = this.tags.size()",
        "count == this.offsets.size()",
        "0..count",
        "tag > 0 && tag <= maxTag",
    )
    prove(
        f,
        "wire_zip",
        "directory length equality makes tag and payload iteration coextensive",
        "allow shorter offsets",
        True,
        lambda m: z.And(z.UGE(n, id) if m else n == id, z.ULT(i, n) != z.ULT(i, id)),
    )
    c = constants(SC)
    for key, alias in re.findall(r"const (\w+_MAX): UInt8 = (CHIRFB_\w+)", source(SC)):
        c[key] = c[alias]
    g = fn(DEC, "ArenaWireDecoder.init")
    tag = bv("directory_tag", 8)
    for group, constant in re.findall(r"(\w+) = WireDirectory\(.*?, (CHIRFB_\w+_MAX), verifier\)", g.body):
        known = [v for name, v in c.items() if name.startswith(constant[:-3]) and name != constant and v > 0]
        prove(
            g,
            "wire_domain_" + group,
            "directory guard admits exactly the declared non-null " + group + " tags",
            "make maximum tag exclusive",
            True,
            lambda m: (
                z.And(z.UGT(tag, 0), z.ULE(tag, c[constant] - int(m))) != z.Or(*[tag == v for v in known])
            ),
        )
    f = fn(DEC, "ArenaWireDecoder.D")
    bias = f.num(r"defIds\[Int64\(id - (\d+)\)")
    step = fn(DEC, "ArenaWireDecoder.Run").num(r"ReserveDefinition\(UInt32\(i\) \+ (\d+)\)")
    prove(
        f,
        "wire_def_rebase",
        "reserve-definition ordinal agrees with D lookup",
        "forget definition bias",
        z.ULT(i, n),
        lambda m: z.Or(i + step == 0, i + step - bias + int(m) != i),
    )
    invalid = int(re.search(r"ARENA_INVALID_ID: UInt32 = (0x[\w_]+)u32", source(CHROOT + "ArenaIds"))[1], 16)
    f = fn(ENC, "WireId").need("if (id == ARENA_INVALID_ID) { return 0 }", "ids.get(id) ?? throw")
    fn(DEC, "WireBodyDecoder.V").need(
        "if (wire == 0) { return ARENA_INVALID_ID }", "values.get(wire)", "return v"
    )
    mapping = z.Array("decode", id.sort(), i.sort())

    def bad(m):
        wire = z.If(i == invalid, val(int(m)), id)
        return z.If(wire == 0, val(invalid), z.Store(mapping, id, i)[wire]) != i

    prove(
        f,
        "wire_value_null",
        "sentinel and present value survive a directory round trip under inverse registration",
        "encode null as row one",
        pre,
        bad,
    )
    f = fn(ENC, "ArenaWireWriter.T")
    f.need(
        "id != types.invalidType && id < types.TypeCount()",
        "typeIds.get(id)",
        "return wire",
        "let wire = ts.Reserve()",
        "typeIds[id] = wire",
        "typeOrder.add(id)",
    )
    prove(
        f,
        "wire_type_intern",
        "a repeat type reference returns the reserved ID even after further reservations",
        "reserve a fresh row on a hit",
        z.And(pre, z.ULT(n, 0xFFFFFFFF)),
        lambda m: (n + 1 if m else z.Store(mapping, i, id)[i]) != id,
    )
    f = fn(DEC, "ArenaWireDecoder.T")
    f.need(
        "id > 0 && id <= wireTypes.count",
        "typeIds.get(id)",
        "return t",
        "!pendingTypes.contains(id)",
        "pendingTypes.add(id)",
        "args.map({ arg => T(arg) })",
        "typeIds[id] = t",
        "pendingTypes.remove(id)",
    )
    active = z.Array("pending", id.sort(), z.BoolSort())
    prove(
        f,
        "wire_type_cycle",
        "a pending structural row cannot be re-entered via another unfinished argument",
        "remove active marker before mapping children",
        z.And(pre, i != id, z.Not(active[id])),
        lambda m: z.Not(z.Store(z.Store(active, id, not m), i, True)[id]),
    )


def bodies():
    f = fn(DEC, "ReserveGroup")
    f.need(
        "!values.contains(wire)",
        "raw.GetOwnedExpression() == parent && raw.GetOwnedFunc() == (if (parent == 0) { owner } else { 0u32 })",
        "block.GetParentGroup() == wire && !values.contains(b)",
        "dec.liveBlocks.add(b)",
        "Register(b, body.ReadBlock(id).value",
        "base.GetOwner() == b && dec.liveExpressions.add(e)",
        "exprs[e] = UInt32(order.size)",
        "order.add((id, e))",
        "ArenaValueTag(entryVal) == ARENA_BLOCK",
        "body.ReadBlock(entryBlock).group == g",
        "body.SetGroupEntry(g, entryBlock)",
    )
    enc = fn(ENC, "BodyValue")
    enc.need(
        "CreateBlockDirect(b, base, ids.Group(block.group)",
        "ids.Block(v)",
        "CreateBlockGroupDirect(b, base, ids.Block(g.entry)",
        "if (g.ownerExpr == ARENA_INVALID_ID) { F(body.FunctionId()) } else { 0u32 }, ids.E(g.ownerExpr)",
    )
    parent, owner, block, group, other = [bv(k) for k in ("parent", "owner", "block", "group", "other")]
    prove(
        enc,
        "wire_group_owner",
        "exactly one of function and expression owns a group",
        "emit function owner for nested group",
        owner != 0,
        lambda m: z.Not(z.Xor(parent != 0, z.If(z.Or(m, parent == 0), owner, val(0)) != 0)),
    )
    mem = z.Array("blockmap", block.sort(), block.sort())
    seen = z.Array("seen", block.sort(), z.BoolSort())
    prove(
        f,
        "wire_block_unique",
        "registration forbids reuse of any block in another group",
        "omit global live-block insertion",
        z.And(block != 0, z.Not(seen[block])),
        lambda m: z.Not(z.Store(seen, block, not m)[block]),
    )
    actual = z.Store(z.Store(mem, block, group), other, group + 1)
    prove(
        f,
        "wire_group_entry",
        "entry belongs to the indicated group after both block registrations",
        "select sibling group block",
        z.And(block != other, group != 0),
        lambda m: actual[other if m else block] != group,
    )
    g = fn(DEC, "WireBodyDecoder.Run").need(
        "ReserveGroup(wire, parent)", "for ((block, wire) in order) { DecodeExpr(block, wire) }"
    )
    fn(DEC, "DecodeExpr").need("let id = body.AppendExpr", "id == exprs[wire]")
    prove(
        g,
        "wire_expr_order",
        "two successive live expression reservations agree with append order",
        "decode second before first",
        z.And(block != other, z.ULT(group, 0xFFFFFFFE)),
        lambda m: z.Store(z.Store(mem, block, group), other, group + 1)[other if m else block] != group,
    )
    g = fn(DEC, "CheckPredecessors")
    g.need(
        "preds.size == Int64(row.predLen)",
        "expected.add(body.Predecessor(id, i))",
        "body.ReadBlock(pred).group == row.group && expected.remove(pred)",
        "ordered[Int64(i)] != body.Predecessor(id, i)",
        "reordered = true",
        "predecessorOrder[(UInt64(body.FunctionId()) << 32) | UInt64(id)] = ordered",
    )
    a, b = bv("p"), bv("q")

    def valid(m):
        match = lambda x: z.Or(x == block, x == other)
        return z.And(match(a), match(b), z.Or(m, b != a))

    prove(
        g,
        "wire_pred_permutation",
        "two distinct predecessor rows accept exactly their permutations",
        "keep matched predecessor in expected set",
        block != other,
        lambda m: valid(m) != z.Or(z.And(a == block, b == other), z.And(a == other, b == block)),
    )
    enc.need(
        "predecessorOrder.get",
        "if (let Some(saved) <- order) { saved[Int64(i)] } else { body.Predecessor(row.meta, i) }",
    )
    prove(
        enc,
        "wire_pred_order",
        "saved predecessor permutation survives re-serialization",
        "discard saved order",
        z.And(block != other, valid(False)),
        lambda m: z.If(z.And(a != block, z.Not(m)), z.Concat(a, b), z.Concat(block, other)) != z.Concat(a, b),
    )
    shift = g.num(r"UInt64\(body.FunctionId\(\)\) << (\d+)")
    key = lambda x, y, m: (wide(x) << (shift - int(m))) | wide(y)
    prove(
        g,
        "wire_pred_key",
        "function and block pair is injective across all 32-bit components",
        "shift function ID by one bit too few",
        z.Or(a != block, b != other),
        lambda m: key(a, b, m) == key(block, other, m),
    )
    g = fn(DEC, "DecodeOperands")
    g.need(
        "firstSuccessor = wire.size",
        "firstSuccessor > 0 && dec.values.Kind(wire[firstSuccessor - 1]) == CHIRFB_VALUE_ELEM_BLOCK",
        "firstSuccessor--",
        "0..firstSuccessor",
        "firstSuccessor..wire.size",
        "operands[i] = values.get(wire[i])",
    )

    def suffix(m):
        boundary = val(4, 8)
        for j in range(4):
            boundary = z.If(z.And(z.UGT(boundary, int(m)), z.UGT(boundary, cut)), boundary - 1, boundary)
        return boundary != cut

    cut = bv("operand_count", 8)
    prove(
        g,
        "wire_successor_suffix",
        "scan partitions all four-operand block suffix lengths including repeated blocks",
        "stop at one remaining operand",
        z.ULE(cut, 4),
        suffix,
    )
    g = fn(DEC, "DecodeExpr")
    g.need("value.GetAssociatedExpr() == wire && body.ReadValue(result).typeId == resultTy")
    fn(ENC, "ExpressionEntry").need(
        "ids.Block(body.ReadLink(id).parent), ids.V(row.result)", "T(body.ReadValue(row.result).typeId)"
    )
    prove(
        g,
        "wire_result",
        "local result requires both the defining expression and declared result type",
        "drop type comparison",
        True,
        lambda m: z.And(a == owner, z.Or(m, b == other)) != (z.Concat(a, b) == z.Concat(owner, other)),
    )


def dispatch():
    c = constants(SC)
    f = fn(ENC, "ArenaWireOpcode")
    g = fn(DEC, "BuildReadWireOpcodes")
    g.need(
        "1..ExprKindIndex(ExprKind.INLINE_ASM) + 1",
        "ArenaExprKind(UInt8(i))",
        "continue",
        "ArenaWireOpcode(kind)",
        "result[wire] = (kind, tag)",
    )
    skip = set(re.findall(r"kind == ExprKind\.(\w+)", g.body))
    indices = {
        k: int(i)
        for k, i in re.findall(r"case ExprKind\.(\w+) => (\d+)", fn(CHROOT + "Enums", "ExprKindIndex").body)
    }
    order = re.findall(
        r"ExprKind\.(\w+)",
        source(CHROOT + "ChirFuncArena").split("let arenaExprKinds:", 1)[1].split("]", 1)[0],
    )
    wire = {}
    for kinds, opcode, tag in re.findall(
        r"case (ExprKind\.[A-Z0-9_ |.a-z]+?) => \((CHIRFB_\w+), (CHIRFB_\w+)\)", f.body
    ):
        for name in re.findall(r"ExprKind\.(\w+)", kinds):
            wire[name] = (c[opcode], c[tag])
    rows = [k for k in order[1 : indices["INLINE_ASM"] + 1] if k not in skip]
    if len(rows) < 75:
        raise ValueError(rows)
    x = bv("ordinal", 8)
    # Build the decoder dictionary in loop order, including overwrite
    # semantics. Quantify over the ordinal instead of sampling opcodes.
    read = {wire[k][0]: (indices[k], wire[k][1]) for k in rows}
    encoded = [(j, wire[k][0]) for j, k in enumerate(order) if k in rows]
    source_tags = [(j, wire[k][1]) for j, k in enumerate(order) if k in rows]

    def inverse(m):
        opcode = lookup(x, encoded, val(0, 8)) + int(m)
        pair = lookup(opcode, [(op, (kind << 8) | tag) for op, (kind, tag) in read.items()], val(0, 16))
        return pair != z.Concat(x, lookup(x, source_tags, val(0, 8)))

    prove(
        f,
        "wire_opcode_inverse",
        f"{len(rows)} canonical opcode and tag pairs invert to the source ordinal",
        "advance writer opcodes",
        z.Or(*[x == i for i, _ in encoded]),
        inverse,
    )
    g = fn(DEC, "ArenaReadWireOpcode").need(
        "readWireOpcodes.get(opcode) ?? throw", "expected == tag", "return kind"
    )
    tag = bv("tag", 8)
    routes = [(wire[k][0], wire[k][1]) for k in rows]
    expected = lookup(x, routes, val(0, 8))
    prove(
        g,
        "wire_opcode_tag",
        "known opcode accepts its own union tag only",
        "skip pair equality",
        expected != 0,
        lambda m: z.Or(m, tag == expected) != z.Or(*[z.And(x == o, tag == t) for o, t in routes]),
    )
    f = fn(ENC, "TypeEntry")
    g = fn(DEC, "ArenaWireDecoder.T")
    flags = bv("flags", 16)
    a, b = map(
        int,
        re.search(
            r"CreateFuncType\(b, base, \(row.flags & (\d+)\) != 0, \(row.flags & (\d+)\)", f.body
        ).groups(),
    )
    v, cfn = map(
        int, re.search(r"GetHasVarArg\(\)\) { (\d+)u16 .*?GetIsCFuncType\(\)\) { (\d+)u16", g.body).groups()
    )
    prove(
        f,
        "wire_function_type",
        "C function and variadic flags survive type row translation",
        "test C bit for variadic flag",
        True,
        lambda m: (
            (
                z.If((flags & a) != 0, val(cfn, 16), val(0, 16))
                | z.If((flags & (a if m else b)) != 0, val(v, 16), val(0, 16))
            )
            != (flags & 3)
        ),
    )

    def type_routes(text):
        result = {}
        for arms, body in re.findall(r"case (TypeKind\.\w+(?: \| TypeKind\.\w+)*) => (.*?)(?= case )", text):
            t = re.search(r"CHIRFB_TYPE_ELEM_\w+", body)
            if t:
                for k in re.findall(r"TypeKind\.(\w+)", arms):
                    result[k] = c[t[0]]
        return result

    out = type_routes(f.body)
    inp = type_routes(g.body.split("let expected = match", 1)[1].split("ArenaRequire(tag == expected", 1)[0])
    names = sorted(set(out) | set(inp))
    if len(names) != 7:
        raise ValueError((out, inp))
    prove(
        g,
        "wire_type_tags",
        "specialized type constructors agree with the decoder tag guard",
        "omit first specialized constructor",
        z.ULT(x, len(names)),
        lambda m: (
            lookup(x, list(enumerate(out.get(k, 0) for k in names))[int(m) :], val(0, 8))
            != lookup(x, enumerate(inp.get(k, 0) for k in names), val(0, 8))
        ),
    )


def run():
    directories()
    bodies()
    dispatch()
