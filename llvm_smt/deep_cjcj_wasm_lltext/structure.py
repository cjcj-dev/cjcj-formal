"""Project concrete append calls and lowering traces onto Wasm invariants."""

from binary import BUF, FB
from core import body, bv, check, groups, need, num, re, select, source, z

MOD = "WasmBinary:WasmModuleBuilder."
CHIR = "ChirToWasm:ChirWasmEmitter."
HELP = "WasmRuntimeHelpers:"


def sections():
    ref = MOD + "finish"
    t = body(ref)
    # IDs are not ranks. 8 and 12 are optional and currently never emitted.
    order = [1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 10, 11]
    names = "type import function table memory global export start element code data datacount".split()
    vectors = [
        "typeList",
        "imports",
        "funcs",
        "tableEntries",
        None,
        "globals",
        "exports",
        None,
        "tableEntries",
        "funcs",
        "dataSegments",
    ]
    sizes = {v: z.BitVec(v, 32) for v in vectors if v}
    rows = []
    prev = 0
    for call in re.finditer(r"out.section\((\d+)u8, (\w+)\)", t):
        chunk = t[prev : call.start()]
        prev = call.end()
        sid = int(call[1])
        guard = re.findall(r"if \(!([a-zA-Z]+).isEmpty\(\)\)", chunk)
        live = sizes[guard[0]] != 0 if guard else z.BoolVal(True)
        (count,) = groups(call[2] + r"\.u32\((\w+(?:\.size)?)\)", chunk)
        count = sizes[count[:-5]] if count.endswith(".size") else bv(int(count.removesuffix("u32")))
        rows.append((sid, live, count, chunk))
    by_id = {r[0]: r for r in rows}
    if set(by_id) != set(order) - {8, 12}:
        raise ValueError("unexpected section inventory")

    # Duplicate the Element ID at Code, including the case of absent Export.
    def monotone(m):
        rank = bv(0, 8)
        invalid = []
        for sid, live, _, _ in rows:
            here = 1 + order.index(9 if m and sid == 10 else sid)
            invalid.append(z.And(live, z.UGE(rank, here)))
            rank = z.If(live, bv(here, 8), rank)
        return z.Or(*invalid)

    check(
        ref,
        "section_order",
        "strict spec ranks for every subset of present vectors",
        "replace Code ID with Element ID",
        monotone,
    )
    for sid, live, count, chunk in rows:
        v = vectors[sid - 1]
        expected = sizes[v] if sid not in (4, 5, 9) else bv(1)
        present = sizes[v] != 0 if v else z.BoolVal(True)
        if sid not in (4, 5, 9):
            (collection,) = groups(r"for \([^\n]+ in (\w+)\)", chunk)
            issued = sizes[collection]
        else:
            issued = bv(
                len(
                    re.findall(
                        {
                            4: r"s.byte\(WASM_FUNCREF\)",
                            5: r"memSec.byte\(0x01u8\)",
                            9: r"s.byte\(0x00u8\)",
                        }[sid],
                        chunk,
                    )
                )
            )
        check(
            ref,
            "section_" + names[sid - 1],
            "presence and vector count agree with emitted records",
            "increment vector count",
            lambda m: z.Or(
                live != present, z.And(live, z.Or(count + int(m) != expected, count + int(m) != issued))
            ),
        )
    check(
        ref,
        "section_code_pairs",
        "function and code vectors share cardinality and presence",
        "invert code guard",
        lambda m: z.Or(
            by_id[3][1] != (z.Not(by_id[10][1]) if m else by_id[10][1]), by_id[3][2] != by_id[10][2]
        ),
    )
    entries = sizes["tableEntries"]

    def table(m):
        fields = [groups(r"s.u32\((\w+).size\)", by_id[k][3])[0] for k in (4, 9)]
        return z.And(
            entries != 0, z.Or(sizes[fields[0]] != entries, sizes[fields[1]] + int(m) != entries)
        )

    check(
        ref,
        "table_capacity",
        "active element count equals minimum table length",
        "increment element count",
        table,
    )
    (header,) = groups(r"out.bytes\(\[(.*?)\]\)", t)
    magic = [bv(int(h, 0), 8) for h in re.findall(r"(0x\w+)u8", header)]
    i = z.BitVec("pos", 8)
    check(
        ref,
        "wasm_header",
        "magic and v1 little-endian header at each position",
        "reverse version bytes",
        lambda m: (
            select(magic[:4] + magic[4:][::-1] if m else magic, i, bv(255, 8))
            != select([bv(c, 8) for c in b"\0asm\1\0\0\0"], i, bv(255, 8))
        ),
    )
    ref = BUF + "section"
    t = body(ref)
    zero = num(r"body.size\(\) == (\d+)", t)
    need(t, "{ return }", "byte(id)\n        u32(body.size())\n        bytes(body.toArray())")
    size = z.BitVec("body_size", 32)
    check(
        ref,
        "section_omit",
        "omit exactly zero-byte bodies",
        "increase empty threshold",
        lambda m: (size == zero + int(m)) != (size == 0),
    )
    ref = BUF + "u32#Int64"
    cast = num(r"u32\(UInt(\d+)\(v\)\)", body(ref))
    n = z.BitVec("size64", 64)
    check(
        ref,
        "section_size_cast",
        "u32-representable lengths survive narrowing",
        "narrow to half width",
        lambda m: z.And(
            z.ULE(n, 0xFFFFFFFF), z.ZeroExt(64 - (cast >> m), z.Extract((cast >> m) - 1, 0, n)) != n
        ),
    )


def indexes():
    for method, container in [
        ("internType", "typeList"),
        ("addImportFunc", "imports"),
        ("addFunc", "funcs"),
        ("addTableFunc", "tableEntries"),
        ("addGlobal", "globals"),
    ]:
        ref = MOD + method
        t = body(ref)
        (expr,) = groups(r"let (?:idx|slot) = UInt32\(([^)]+)\)", t)
        need(
            t,
            container + ".add(",
            "return "
            + ("slot" if method == "addTableFunc" else "(idx, fb)" if method == "addFunc" else "idx"),
        )
        sizes = {
            k: z.BitVec(k, 33) for k in ["typeList", "imports", "funcs", "tableEntries", "globals"]
        }
        total = sizes[container] + (sizes["imports"] if method == "addFunc" else 0)
        index = sum(sizes[v.removesuffix(".size")] for v in expr.split(" + "))
        guard = z.And(*[z.ULE(v, 0xFFFFFFFF) for v in sizes.values()], z.ULT(total, 0xFFFFFFFF))
        check(
            ref,
            "index_" + method,
            "fresh index is last in representable post-append space",
            "return successor index",
            lambda m: z.And(guard, z.ZeroExt(1, z.Extract(31, 0, index + int(m))) + 1 != total + 1),
        )
    ref = MOD + "addFunc"
    t = body(ref)
    need(t, "let ty = internType(params, results)", "funcs.add(fb)")
    typ, which = groups(r"WasmFuncBuilder\((\w+), UInt32\((\w+).size\)\)", t)
    need(body(FB + "init"), "this.typeIdx = typeIdx", "this.paramCount = paramCount")
    p, r = z.BitVecs("params results", 32)
    index, types = z.BitVecs("ty types", 32)
    check(
        ref,
        "function_param_count",
        "builder parameter base equals signature arity",
        "pass result count",
        lambda m: ({"params": p, "results": r}["results" if m else which]) != p,
    )
    check(
        ref,
        "function_type_bound",
        "interned type index remains in bounds in function record",
        "move to next type",
        lambda m: z.And(z.ULT(index, types), z.UGE(z.BitVec(typ, 32) + int(m), types)),
    )
    ref = MOD + "internType"
    need(body(ref), "if (let Some(idx) <- typeMap.get(key)) { return idx }", "typeMap[key] = idx")
    old, count = z.BitVecs("old count", 32)
    check(
        ref,
        "type_reuse",
        "type cache preserves valid index on hit",
        "return index plus one",
        lambda m: z.And(z.ULT(old, count), z.UGE(old + int(m), count)),
    )
    ref = FB + "addLocal"
    need(
        body(ref), "let idx = paramCount + UInt32(localTypes.size)", "localTypes.add(ty)", "return idx"
    )
    p, l = z.BitVecs("params locals", 32)
    total = z.ZeroExt(1, p) + z.ZeroExt(1, l)
    check(
        ref,
        "local_fresh",
        "local follows parameters and prior locals without overlap",
        "omit paramCount",
        lambda m: z.And(z.ULT(total, 0xFFFFFFFF), z.ZeroExt(1, l if m else p + l) != total),
    )
    ref = FB + "encode"
    t = body(ref)
    need(
        t,
        "!groups.isEmpty() && groups[groups.size - 1][1] == ty",
        "body.u32(groups.size)",
        "body.u32(cnt)",
        "body.byte(ty)",
    )
    step = num(r"last\[0\] \+ (\d+)u32", t)
    initial = num(r"groups.add\(\((\d+)u32", t)
    last, ty = z.BitVecs("last ty", 8)
    merge = z.And(count != 0, last == ty)
    check(
        ref,
        "local_rle_mass",
        "one new local increases total run length by one",
        "double merge increment",
        lambda m: z.And(
            count != 0xFFFFFFFF, z.If(merge, count + step + int(m), count + initial) != count + 1
        ),
    )
    check(
        ref,
        "local_rle_split",
        "start new run iff empty or type changes",
        "ignore previous type",
        lambda m: z.Not(count != 0 if m else merge) != z.Or(count == 0, last != ty),
    )
    lastop = num(r"body.byte\((0x\w+)u8\)", t)
    depth = z.BitVec("depth", 16)
    check(
        ref,
        "function_end",
        "implicit frame consumed after balanced code",
        "emit nop instead of end",
        lambda m: z.And(
            depth == 1, depth - z.If(bv(1 if m else lastop, 8) == 11, bv(1, 16), bv(0, 16)) != 0
        ),
    )
    ref = MOD + "addExport"
    need(
        body(ref),
        'name == "memory" && kind != WASM_EXPORT_MEMORY',
        "if (!exportedNames.add(name)) { return }",
    )
    reserved, seen = z.Bools("reserved seen")
    kind = z.BitVec("kind", 8)
    memory = num(r"WASM_EXPORT_MEMORY: UInt8 = (0x\w+)u8", source("WasmBinary")[1])
    check(
        ref,
        "reserved_export",
        "reserved memory name accepts only first memory entry",
        "switch reserved kind",
        lambda m: (
            z.And(z.Not(z.And(reserved, kind != memory + int(m))), z.Not(seen))
            != z.And(z.Not(seen), z.Or(z.Not(reserved), kind == 2))
        ),
    )
    ref = MOD + "addData"
    need(body(ref), "(nextDataOffset + mask) & (!mask)")
    delta = num(r"mask = align - (\d+)u32", body(ref))
    off, align = z.BitVecs("off align", 32)

    def aligned(m):
        mask = align - delta + int(m)
        out = (off + mask) & ~mask
        return z.And(
            align != 0,
            align & (align - 1) == 0,
            z.ULE(off, -align),
            z.Or(out & (align - 1) != 0, z.ULT(out, off), z.UGE(out - off, align)),
        )

    check(
        ref,
        "data_alignment",
        "minimal monotone offset for representable power-of-two alignment",
        "use align as mask",
        aligned,
    )
    ref = MOD + "currentDataEnd"
    a, b = groups(r"nextDataOffset \+ (\d+)u32\) & \(!(\d+)u32", body(ref))
    check(
        ref,
        "heap_alignment",
        "data end rounds up to 16",
        "decrement rounding bias",
        lambda m: z.And(
            z.ULE(off, 0xFFFFFFF0), ((off + int(a) - int(m)) & ~int(b)) != z.UDiv(off + 15, 16) * 16
        ),
    )


def dispatch():
    ref = CHIR + "emitFunctionBody"
    t = body(ref)
    need(
        t,
        "if (blockOrder.isEmpty())",
        "f.loop()",
        "for (_ in 0..nBlocks) { f.block() }",
        "i => UInt32(i)",
        "for (bi in 0..nBlocks) {",
        "valToLocal[pid] = i",
        "for (i in 0..params.len)",
    )
    default = num(r"brTable\(targets, UInt32\(nBlocks - (\d+)", t)
    bias = num(r"UInt32\(nBlocks - (\d+) - bi\)", t)
    n, i = z.BitVecs("n i", 32)
    valid = z.And(z.UGT(n, 0), z.ULE(n, 0x7FFFFFFF), z.ULT(i, n))
    check(
        ref,
        "param_index",
        "each lowered argument uses a parameter slot for matching signature",
        "shift parameter index",
        lambda m: z.And(z.ULT(i, n), z.UGE(i + int(m), n)),
    )
    check(
        ref,
        "dispatch_table",
        "br_table targets including default land inside block stack",
        "omit default decrement",
        lambda m: z.And(valid, z.Or(z.UGE(n - default + int(m), n), z.UGE(i, n))),
    )
    check(
        ref,
        "dispatch_backedge",
        "loop target equals remaining nested blocks after end",
        "decrement target depth",
        lambda m: z.And(valid, n - bias - i - int(m) != n - (i + 1)),
    )
    trace = re.findall(r"f\.(loop|block|end)\(\)", t)
    if trace != ["loop", "block", "end", "end"]:
        raise ValueError(trace)

    def delta(op):
        oc = num(r"code.byte\((0x\w+)u8", body(FB + op))
        return {2: 1, 3: 1, 11: -1}[oc]

    a, b, c, d = map(delta, trace)
    check(
        ref,
        "dispatch_balance",
        "dispatch closes n blocks and one loop for all supported counts",
        "drop loop end",
        lambda m: z.And(valid, a + b * n + c * n + (0 if m else d) != 0),
    )
    ref = CHIR + "emitTerminator"
    extra = num(r"f.br\(loopDepth \+ (\d+)u32\)", body(ref))
    need(body(ref), "f.ifOp()", "f.end()")
    check(
        ref,
        "dispatch_nested_branch",
        "multibranch skips one extra if frame",
        "omit extra frame",
        lambda m: z.And(valid, n - bias - i + extra - int(m) != n - i),
    )


def helpers():
    # The emitter functions here have straight-line host CFGs. Parse target
    # instructions only, never flatten host branches into a fabricated trace.
    codes = {
        op: num(r"code.byte\((0x\w+)u8", body(FB + op))
        for op in ("block", "loop", "ifOp", "elseOp", "end", "br", "brIf")
    }
    for row in source("WasmRuntimeHelpers")[2]:
        name = row["qualified"]
        if not name.startswith("emit"):
            continue
        ref = HELP + name
        t = body(ref)
        if re.search(r"\b(if|for|while|match)\s*\(", t):
            raise ValueError(name)
        (params,) = groups(r"mod.addFunc\(\[([^\]]*)\]", t)
        p = len([x for x in params.split(",") if x])
        bindings = {k: int(v) for k, v in re.findall(r"let (\w+) = (\d+)u32", t)}
        local = re.findall(r"let (\w+) = f.addLocal\(", t)
        bindings.update({k: p + j for j, k in enumerate(local)})
        args = re.findall(r"f.local(?:Get|Set|Tee)\((\w+)\)", t)
        if args:
            indexes = [int(x[:-3]) if x.endswith("u32") else bindings[x] for x in args]
            i = z.BitVec("use", 16)

            def invalid(m):
                values = [bv(v, 32) for v in indexes]
                if m:
                    values[-1] = bv(p + len(local))
                return z.And(z.ULT(i, len(args)), z.UGE(select(values, i, bv(-1)), p + len(local)))

            check(
                ref,
                name + "_locals",
                "all local.get/set/tee operands fit concrete parameter plus local count",
                "use first unallocated slot at last access",
                invalid,
            )
        ops = re.findall(r"f\.(block|loop|ifOp|elseOp|end|brIf|br)\(([^)]*)\)", t)
        if not ops:
            continue

        def balance(m):
            stack = []
            start = z.BitVec("outer", 16)
            depth = start
            errors = []
            for j, (call, arg) in enumerate(ops):
                op = codes[call]
                if m and j == len(ops) - 1:
                    op = 1
                if op in (2, 3, 4):
                    stack.append(op)
                    depth += 1
                elif op == 5:
                    errors.append(z.BoolVal(not stack or stack[-1] != 4))
                    if stack:
                        stack[-1] = 5
                elif op == 11:
                    errors.append(z.ULE(depth, start))
                    if stack:
                        stack.pop()
                    depth -= 1
                elif op in (12, 13):
                    target = int(arg.removesuffix("u32"))
                    errors.append(z.UGE(bv(target, 16), depth - start))
                    if target < len(stack):
                        errors.append(z.BoolVal(stack[-1 - target] != (3 if op == 12 else 2)))
                else:
                    errors.append(z.BoolVal(op != 1))
            return z.And(z.ULE(start, 65535 - len(ops)), z.Or(depth != start, *errors))

        check(
            ref,
            name + "_frames",
            "all prefixes balanced, else unique on if, branches target loop or exit block",
            "drop final end",
            balance,
        )


def control_wire():
    opcodes = {}
    for name in ("ifOp", "block", "loop", "elseOp", "end"):
        opcodes[name] = num(r"code.byte\((0x\w+)u8", body(FB + name))
    # Validate the two frame transitions, including end after else.
    frame = z.BitVec("open_opcode", 8)
    for name in ("elseOp", "end"):
        ref = FB + name
        depth = z.BitVec("nesting", 32)
        expected = 5 if name == "elseOp" else 11

        def invalid(m):
            op = bv(opcodes[name] if not m else (11 if expected == 5 else 5), 8)
            pre = frame == 4 if expected == 5 else z.Or(*[frame == k for k in (2, 3, 4, 5)])
            legal = z.Or(z.And(op == 5, frame == 4), op == 11)
            after = z.If(op == 11, depth - 1, depth)
            return z.And(depth != 0, pre, z.Or(z.Not(legal), after != depth - int(expected == 11)))

        check(
            ref,
            "control_" + name,
            "legal frame transition and exact change in nesting",
            "exchange else and end",
            invalid,
        )
    ref = FB + "brTable"
    t = body(ref)
    op = num(r"code.byte\((0x\w+)u8", t)
    need(t, "code.u32(targets.size)", "for (t in targets) { code.u32(t) }", "code.u32(defaultTarget)")
    n, j = z.BitVecs("targets_count position", 32)
    default = z.BitVec("defaultTarget", 32)
    targets = z.Array("targets", z.BitVecSort(32), z.BitVecSort(32))

    def invalid(m):
        # Position j counts labels following the vector length.
        emitted = z.If(z.ULT(j, n) if not m else z.ULE(j, n), targets[j], default)
        return z.And(z.ULE(j, n), z.Or(bv(op, 8) != 14, emitted != z.If(j == n, default, targets[j])))

    check(
        ref,
        "branch_vector",
        "default follows every target, including empty vector",
        "iterate one label too far",
        invalid,
    )
    ref = CHIR + "tableSlotOf"
    need(
        body(ref),
        "if (let Some(slot) <- funcTableSlot.get(fid)) { return slot }",
        "mod.addTableFunc(wIdx)",
        "funcTableSlot[fid] = slot",
    )
    hit = z.Bool("cached")
    check(
        ref,
        "table_slot_known",
        "resolved function uses cached slot or appends within updated table",
        "return next slot on miss",
        lambda m: z.And(
            n != 0xFFFFFFFF,
            z.Implies(hit, z.ULT(j, n)),
            z.UGE(z.If(hit, j, n + int(m)), z.If(hit, n, n + 1)),
        ),
    )


def prove():
    sections()
    indexes()
    dispatch()
    control_wire()
    helpers()
