"""Bit-precise codecs and Wasm section / index-space contracts."""

from engine import *

BIN = "wasmemit/src/WasmBinary"
P3 = "driver/src/WasmP3Component"
EXP = "driver/src/WasmExportVerify"


def leb(tag, width, signed):
    b = body(BIN, "ByteBuf." + tag, 29 if tag == "u32" else None)
    mask, step = numbers(b, r"UInt8\(x & (0x\w{2}).*?x = x >> (\d+)")
    (cont,) = numbers(b, r"b \| (0x\w{2})u8")
    if signed:
        sign, sign2 = numbers(
            b,
            r"let done = \(x == 0 && \(b & (0x\w{2})u8\) == 0u8\) \|\| \(x == -1 && \(b & (0x\w{2})u8\) != 0u8\)",
        )
        b.need("if (done) { b } else { b |", "if (done) { break }")
    else:
        b.need("if (x != 0u32)", "data.add(b)", "if (x == 0u32) { break }")
    n = (width + 6) // 7
    x = BitVec(tag, width)

    def run(kind):
        rest = SignExt(64 - width, x) if signed else x
        active = BoolVal(True)
        payload = BitVecVal(0, 7 * n)
        incorrect = []
        for i in range(n):
            part = Extract(7, 0, rest & (mask >> 1 if kind == "mask" else mask))
            rest = rest >> step if signed else LShR(rest, step)
            done = (
                Or(And(rest == 0, part & sign == 0), And(rest == -1, part & sign2 != 0))
                if signed
                else rest == 0
            )
            if kind == "termination":
                done = Or(rest == 0, rest == -1) if signed else ULE(rest, 1)
            byte = If(done, part, part | (0 if kind == "continuation" else cont))
            bits = 7 * (i + 1)
            # Independent decoder sign-extends the last seven-bit group.
            raw = Extract(6, 0, byte)
            group = SignExt(7 * n - 7, raw) if signed else ZeroExt(7 * n - 7, raw)
            decoded = payload | (group << (7 * i))
            payload = payload | (ZeroExt(7 * n - 7, raw) << (7 * i))
            fits = (
                BoolVal(True)
                if bits >= width
                else (SignExt(width - bits, Extract(bits - 1, 0, x)) == x if signed else ULT(x, 1 << bits))
            )
            violation = {
                "roundtrip": And(done, Extract(width - 1, 0, decoded) != x),
                "minimal": done != fits,
                "framing": ((byte & 128) == 0) != done,
            }[mode]
            incorrect.append(And(active, violation))
            active = And(active, Not(done))
        return Or(active, *incorrect)

    for mode, mutation, desc in [
        ("roundtrip", "mask", "decode preserves all input bits"),
        ("minimal", "termination", f"first representable length in 1..{n}"),
        ("framing", "continuation", "continuation iff another group follows"),
    ]:
        prove(
            b, "leb_" + tag + "_" + mode, desc, "corrupt " + mutation, lambda m: run(mutation if m else "")
        )


def readers():
    b = body(EXP, "readExportUleb128")
    limit, final, high, mask, top, step = numbers(
        b,
        r"pos < limit && shift < (\d+).*?shift == (\d+) && \(b & (0x\w+)\) != 0.*?result \|= \(b & (0x\w+)\) << shift.*?\(b & (0x\w+)\) == 0.*?shift \+= (\d+)",
    )
    data = [BitVec("byte" + str(i), 8) for i in range(5)]
    count = Int("available")

    def read(m):
        live = BoolVal(True)
        errors = []
        val = BitVecVal(0, 64)
        for i, v in enumerate(data):
            sh = i * step
            val |= ZeroExt(56, v & mask) << sh
            valid = And(live, i < count, sh < limit, Or(sh != final, v & (high & 0xE0 if m else high) == 0))
            errors.append(And(valid, v & top == 0, UGT(val, 0xFFFFFFFF)))
            live = And(valid, v & top != 0)
        return Or(errors)

    prove(
        b,
        "export_uleb_u32",
        "successful bounded reads lose no bits at UInt32 conversion",
        "accept bit 32 in fifth group",
        read,
        count >= 0,
        count <= 5,
    )
    b = body(P3, "WasmReader.Unsigned")
    n, k, end, last, term = numbers(
        b, r"0\.\.(\d+) : (\d+).*?shift == (\d+) && value > (0x\w+).*?if \(value < (0x\w+)\)"
    )
    v = data[-1]
    prove(
        b,
        "component_u32_tail",
        "after four continuations accept precisely a four-bit tail",
        "double tail cap",
        lambda m: (
            And(4 * k < n, Or(4 * k != end, ULE(v, last * 2 if m else last)), ULT(v, term))
            != (Extract(7, 4, v) == 0)
        ),
    )
    b = body(P3, "WriteSleb33")
    cut, mask, flag, k = numbers(b, r"rest >= (0x\w+).*?rest & (0x\w+)\) \| (0x\w+).*?rest >>= (\d+)")
    x = BitVec("index", 32)

    def signed(m):
        r = ZeroExt(3, x)
        prefix = BitVecVal(0, 35)
        live = BoolVal(True)
        errors = []
        for i in range(5):
            more = UGE(r, cut * 2 if m else cut)
            byte = If(more, (r & mask) | flag, r)
            dec = prefix | (SignExt(28, Extract(6, 0, byte)) << (7 * i))
            errors.append(And(live, byte & 128 == 0, dec != ZeroExt(3, x)))
            prefix |= (byte & 127) << (7 * i)
            live = And(live, byte & 128 != 0)
            r = LShR(r, k)
        return Or(live, *errors)

    prove(
        b,
        "component_s33_index",
        "unsigned type indices survive signed s33 decoding in five bytes",
        "stop at ULEB threshold",
        signed,
    )
    b = body(P3, "WasmReader.SignedS33")
    n, mask, k, term, sign, lo, hi = numbers(
        b,
        r"0\.\.(\d+).*?last & (0x\w+).*?shift \+= (\d+).*?last < (0x\w+).*?last & (0x\w+).*?result < (-\d+) \|\| result > (\d+)",
    )
    # Four continuation groups then one terminal byte.
    low = BitVec("low28", 28)
    z = ZeroExt(36, low) | (ZeroExt(56, v & mask) << (k * (n - 1)))
    dec = If(v & sign != 0, z | (-1 << (k * n)), z)
    prove(
        b,
        "reader_s33_padding",
        "accept iff terminal padding repeats bit 32",
        "omit upper bound",
        lambda m: And(dec >= lo, Or(m, dec <= hi)) != Or(ULE(v, 15), UGE(v, 112)),
        ULT(v, term),
    )
    b = body(P3, "WasmReader.Take").need("position..position + size", "position += size")
    pos, size, total = Ints("pos size total")
    guard(
        b,
        "component_slice",
        "accepted slices end within input",
        r"if \((.*?)\) \{ throw",
        {
            "size > data.size - position": size > total - pos,
            "size >= data.size - position": size >= total - pos,
        },
        pos + size > total,
        (">", ">="),
        pos >= 0,
        total >= pos,
        size >= 0,
    )


def binary():
    for tag, w, s in [("i32", 32, True), ("i64", 64, True), ("u32", 32, False)]:
        leb(tag, w, s)
    readers()
    for w in (32, 64):
        b = body(BIN, "ByteBuf.f%dBits" % w)
        if w == 32:
            shifts = [0] + list(map(int, re.findall(r"bits >> (\d+)", b)))
            masks = [int(a, 16) for a in re.findall(r"& (0x\w{2})u32", b)]
        else:
            n, k, mask = numbers(b, r"0\.\.(\d+).*?i \* (\d+).*?& (0x\w{2})u64")
            shifts = [i * k for i in range(n)]
            masks = [mask] * n
        x = BitVec("bits", w)
        prove(
            b,
            f"float{w}_wire",
            "little endian reconstruction preserves NaN payloads and signed zero",
            "shift last byte by one extra bit",
            lambda m: (
                Concat(
                    *reversed(
                        [
                            Extract(7, 0, LShR(x, a + int(m and i == len(shifts) - 1)) & c)
                            for i, (a, c) in enumerate(zip(shifts, masks))
                        ]
                    )
                )
                != x
            ),
        )
    b = body(BIN, "WasmModuleBuilder.addData")
    (k,) = numbers(b, r"align - (\d+)u32")
    b.need(
        "(nextDataOffset + mask) & (!mask)",
        "if (!bytes.isEmpty())",
        "nextDataOffset = off + UInt32(bytes.size)",
    )
    p, n = BitVecs("cursor length", 32)
    al = BitVec("alignment", 32)

    def off(m):
        return (p + al - k - int(m)) & ~(al - k)

    legal = Or(*[al == 2**i for i in range(5)])
    prove(
        b,
        "data_first_aligned",
        "least aligned offset at or after cursor",
        "reduce rounding bias",
        lambda m: Or(ULT(off(m), p), UGE(off(m) - p, al), off(m) & (al - 1) != 0),
        legal,
        ULE(p, 0xFFFFFFF0),
    )

    def end(m):
        return If(n == 0, p, off(False) + (n - 1 if m else n))

    prove(
        b,
        "data_cursor",
        "empty insertion is inert and nonempty range ends before next segment",
        "shorten advance by one",
        lambda m: Or(ULT(end(m), p), And(n != 0, ULT(end(m) - off(False), n)), And(n == 0, end(m) != p)),
        legal,
        ULE(p, 0xFFFFFFF0),
        ULE(n, ~off(False)),
    )
    b = body(BIN, "WasmModuleBuilder.currentDataEnd")
    a, c = numbers(b, r"nextDataOffset \+ (\d+)u32\) & \(!(\d+)u32")
    prove(
        b,
        "heap_data_gap",
        "heap start rounds to next 16-byte boundary",
        "clear only three low bits",
        lambda m: (
            ((p + a) & ~(c >> 1 if m else c)) != ((LShR(p, 4) + If(p & 15 == 0, BitVecVal(0, 32), 1)) * 16)
        ),
        ULE(p, 0xFFFFFFF0),
    )
    b = body(BIN, "WasmModuleBuilder.addExport").need(
        "if (!exportedNames.add(name)) { return }", "exports.add("
    )
    reserved, mem = Bools("reserved is_memory")
    guard(
        b,
        "reserve_memory",
        "only memory kind may occupy reserved name",
        r"if \((.*?)\) \{ return",
        {'name == "memory"': reserved, "kind != WASM_EXPORT_MEMORY": Not(mem)},
        And(reserved, Not(mem)),
        ("&&", "||"),
    )
    b = body(BIN, "WasmModuleBuilder.addFunc")
    x, y = Ints("imports functions")
    terms = grab(b, r"idx = UInt32\((.*?)\)").split(" + ")
    prove(
        b,
        "index_function",
        "next defined index follows every import and prior definition",
        "drop import prefix",
        lambda m: sum({"imports.size": x, "funcs.size": y}[t] for t in terms[int(m) :]) != x + y,
        x >= 0,
        y >= 0,
        x + y < 2**32,
    )
    b = body(BIN, "WasmFuncBuilder.encode")
    inc, first = numbers(b, r"last\[0\] \+ (\d+)u32.*?groups.add\(\((\d+)u32")
    b.need(
        "!groups.isEmpty() && groups[groups.size - 1][1] == ty",
        "body.u32(groups.size)",
        "body.u32(cnt)",
        "body.byte(ty)",
    )
    same = Bool("same")
    prove(
        b,
        "local_rle_step",
        "one local increases decoded run sum by one with no empty runs",
        "zero initial run length",
        lambda m: If(same, x + inc, x + (0 if m else first)) != x + 1,
        x >= 0,
        x < 2**32 - 1,
        Implies(same, x > 0),
    )
    b = body(BIN, "WasmModuleBuilder.finish")
    ids = list(map(int, re.findall(r"out.section\((\d+)u8", b)))
    i, j = Ints("earlier later")
    prove(
        b,
        "module_section_order",
        "any present subsequence respects canonical section order",
        "exchange function and table",
        lambda m: lookup(i, ids[:2] + ids[2:4][::-1] + ids[4:] if m else ids) >= lookup(j, ids),
        i >= 0,
        i < j,
        j < len(ids),
    )
    guards = re.findall(r"if \(!(\w+).isEmpty\(\)\) \{ let s = ByteBuf\(\)", b)
    g = {k: Bool(k) for k in guards}
    pairs = dict(zip([u for u in ids if u != 5], guards))
    prove(
        b,
        "module_index_sections",
        "code and function sections co-occur as do elements and tables",
        "guard code on globals",
        lambda m: Or(g[pairs[3]] != g[pairs[6 if m else 10]], g[pairs[4]] != g[pairs[9]]),
    )
    # Interpret actual memarg opcode, natural alignment exponent and unsigned offset.
    body(BIN, "WasmFuncBuilder.memOp").need("code.byte(op); code.u32(align); code.u32(offset)")
    ops = "i32Load i64Load f32Load f64Load i32Load8S i32Load8U i32Load16S i32Load16U i32Store i64Store f32Store f64Store i32Store8 i32Store16".split()
    for name, opcode, width in zip(
        ops, [*range(40, 48), *range(54, 60)], [4, 8, 4, 8, 1, 1, 2, 2, 4, 8, 4, 8, 1, 2]
    ):
        b = body(BIN, "WasmFuncBuilder." + name)
        code, exp = numbers(b, r"memOp\((0x\w{2})u8, (\d+)u32, offset\)")
        # Aligned effective addresses may be offset from a misaligned base.
        base, offset = Ints("base offset")
        addr = base + offset
        # Compare the decoded access span with an independent footprint.
        # The mutation shifts a legal natural alignment into an over-promise.
        # No assumption of natural alignment is imposed on actual Wasm access.
        widths = {
            0x28: 4,
            0x29: 8,
            0x2A: 4,
            0x2B: 8,
            0x2C: 1,
            0x2D: 1,
            0x2E: 2,
            0x2F: 2,
            0x36: 4,
            0x37: 8,
            0x38: 4,
            0x39: 8,
            0x3A: 1,
            0x3B: 2,
        }
        limit = Int("memory_bytes")

        def violation(m):
            hint = 1 << (exp + int(m))
            fits = addr + widths[code] <= limit
            spec = And(addr <= limit, limit - addr >= width)
            return Or(
                BitVecVal(code, 8) != opcode,
                fits != spec,
                And(fits, (addr % hint == 0) != (addr % width == 0)),
            )

        prove(
            b,
            "memarg_" + name.lower(),
            f"{name} {width}-byte footprint and natural alignment at unsigned effective address",
            "increase alignment exponent",
            violation,
            limit >= 0,
            limit <= 2**32,
            base >= 0,
            offset >= 0,
            base < 2**32,
            offset < 2**32,
        )
