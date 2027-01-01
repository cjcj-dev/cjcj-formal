"""Bit-exact, loop-unrolled codecs. The reference decoder accepts canonical words."""

from core import body, bv, check, groups, need, num, re, select, z

BUF = "WasmBinary:ByteBuf."
FB = "WasmBinary:WasmFuncBuilder."


def leb(kind):
    ref = BUF + kind + ("#UInt32" if kind == "u32" else "")
    t = body(ref)
    signed = kind.startswith("i")
    width = int(kind[1:])
    limit = (width + 6) // 7
    shift = num(r"x = x >> (\d+)", t)
    mask = num(r"x & (0x\w{2})", t)
    more = num(r"b \| (0x\w{2})u8", t)
    need(t, "while (true)", "var x = " + ("Int64(v)" if kind == "i32" else "v"))
    if signed:
        a, positive, b, negative = groups(
            r"done = \(x == (-?\d+) && \(b & (0x\w+)u8\) == 0u8\) \|\| "
            r"\(x == (-?\d+) && \(b & (0x\w+)u8\) != 0u8\)",
            t,
        )
        need(t, "data.add(if (done) { b } else { b |", "if (done) { break }")
    else:
        need(t, "if (x != 0u32) { b = b |", "data.add(b)", "if (x == 0u32) { break }")

    def encode(value, step=shift, payload=mask, flag=more):
        x = z.SignExt(64 - width, value) if signed else value
        live = z.BoolVal(True)
        length = bv(0, 8)
        out = []
        for j in range(limit):
            low = z.Extract(7, 0, x & payload)
            x = x >> step if signed else z.LShR(x, step)
            done = (
                z.Or(
                    z.And(x == int(a), low & int(positive, 0) == 0),
                    z.And(x == int(b), low & int(negative, 0) != 0),
                )
                if signed
                else x == 0
            )
            out.append(z.If(done, low, low | flag))
            length = z.If(live, bv(j + 1, 8), length)
            live = z.And(live, z.Not(done))
        return length, live, out

    def extend(word, w):
        n = w - word.size()
        return (z.SignExt if signed else z.ZeroExt)(n, word) if n >= 0 else z.Extract(w - 1, 0, word)

    def fits(v, k):
        if k == 0:
            return z.BoolVal(False)
        if k * 7 >= width:
            return z.BoolVal(True)
        return extend(z.Extract(7 * k - 1, 0, v), width) == v

    def decoded(out, k):
        parts = [z.Extract(6, 0, i) for i in out[:k]]
        return extend(parts[0] if k == 1 else z.Concat(*reversed(parts)), width)

    v = z.BitVec(kind, width)
    normal = encode(v)
    slow = encode(v, step=shift - 2)
    lossy = encode(v, payload=mask & ~1)
    check(
        ref,
        kind + "_termination",
        f"loop terminates within {limit} bytes",
        "reduce right shift",
        lambda m: (slow if m else normal)[1],
    )

    def left(m):
        n, live, out = lossy if m else normal
        return z.Or(live, *[z.And(n == k, decoded(out, k) != v) for k in range(1, limit + 1)])

    check(
        ref,
        kind + "_left_inverse",
        "decode emitted word recovers all input bits",
        "clear low payload bit",
        left,
    )

    # A canonical input is a minimal sequence with correct flag and extension
    # bits. Represent its entire payload by one unconstrained 7*limit-bit word.
    word = z.BitVec("wire", 7 * limit)

    def right(m):
        failures = []
        for k in range(1, limit + 1):
            raw = z.Extract(7 * k - 1, 0, word)
            val = extend(raw, width)
            n, live, out = encode(val, flag=more if not m else 0)
            diffs = [
                out[j] != z.Concat(bv(int(j < k - 1), 1), z.Extract(7 * j + 6, 7 * j, raw))
                for j in range(k)
            ]
            failures.append(
                z.And(extend(val, 7 * k) == raw, z.Not(fits(val, k - 1)), z.Or(n != k, live, *diffs))
            )
        return z.Or(*failures)

    check(
        ref,
        kind + "_right_inverse",
        "canonical wire word survives decode then encode",
        "omit continuation flag",
        right,
    )

    for k in range(1, limit + 1):

        def size(m):
            n, live, _ = slow if m else normal
            return z.And(fits(v, k), z.Not(fits(v, k - 1)), z.Or(live, n != k))

        check(
            ref,
            f"{kind}_length_{k}",
            f"exact minimal {k}-byte range",
            "shift by two bits less per iteration",
            size,
        )

    def alias(m):
        second = z.BitVec("other_" + kind, width)
        n, _, out = lossy if m else normal
        n2, _, out2 = encode(second, payload=mask & ~1 if m else mask)
        equal = [z.Implies(z.UGT(n, j), a == b) for j, (a, b) in enumerate(zip(out, out2))]
        return z.And(v != second, n == n2, *equal)

    check(
        ref,
        kind + "_injective",
        "distinct inputs never share length and all live bytes",
        "clear payload bit zero",
        alias,
    )

    def flags(m):
        n, _, out = encode(v, flag=more ^ (128 if m else 0))
        return z.Or(
            *[
                z.And(z.UGT(n, j), (z.Extract(7, 7, b) == 1) != z.UGT(n, j + 1))
                for j, b in enumerate(out)
            ]
        )

    check(ref, kind + "_framing", "only final byte clears bit 7", "toggle marker mask", flags)

    def padding(m):
        n, _, out = encode(v, payload=mask & ~64 if m else mask)
        top = out[-1]
        valid = width - 7 * (limit - 1)
        ext = z.Extract(6, valid, top)
        expected = z.If(v < 0, bv(-1, 7 - valid), bv(0, 7 - valid)) if signed else bv(0, 7 - valid)
        return z.And(n == limit, ext != expected)

    # A shift error can expose real high payload bits in unsigned padding.
    if signed:
        check(
            ref, kind + "_padding", "final spare bits replicate sign", "drop high payload bit", padding
        )
    else:
        check(
            ref,
            kind + "_padding",
            "final spare bits are zero",
            "shift by five",
            lambda m: z.And(
                (slow if m else normal)[0] == limit,
                z.Extract(6, 4, (slow if m else normal)[2][-1]) != 0,
            ),
        )


def floating(w):
    kind = "f" + str(w)
    ref = BUF + kind + "Bits"
    t = body(ref)
    if w == 32:
        parts = re.findall(r"data.add\(UInt8\(\(?bits(?: >> (\d+)\))? & (0x\w+)u32\)\)", t)
        lanes = [(int(s or 0), int(mask, 0)) for s, mask in parts]
    else:
        start, end, stride, mask = groups(
            r"for \(i in (\d+)\.\.(\d+)\).*?data.add\(UInt8\(\(bits >> \(i \* (\d+)\)\) & (0x\w+)u64", t
        )
        lanes = [(i * int(stride), int(mask, 0)) for i in range(int(start), int(end))]
    x = z.BitVec(kind, w)

    def out(bits, m):
        return [z.Extract(7, 0, z.LShR(bits, s + int(m)) & mask) for s, mask in lanes]

    check(
        ref,
        kind + "_left_inverse",
        "little-endian load restores IEEE bits including NaNs",
        "shift each lane one extra bit",
        lambda m: z.Concat(*reversed(out(x, m))) != x,
    )
    wire = [z.BitVec("byte" + str(j), 8) for j in range(w // 8)]
    check(
        ref,
        kind + "_right_inverse",
        "load and store preserve arbitrary byte vector",
        "advance each byte extraction",
        lambda m: z.Or(*[a != b for a, b in zip(out(z.Concat(*reversed(wire)), m), wire, strict=True)]),
    )
    base = z.BitVec("base", 64)
    check(
        ref,
        kind + "_extent",
        f"append advances cursor by exactly {w // 8} bytes",
        "omit last append",
        lambda m: base + len(lanes) - int(m) != base + w // 8,
    )
    for j, (shift, mask) in enumerate(lanes):
        check(
            ref,
            f"{kind}_lane_{j}",
            f"wire byte {j} equals little-endian slice",
            "clear lane high bit",
            lambda m: (
                z.Extract(7, 0, z.LShR(x, shift) & (mask ^ (128 if m else 0)))
                != z.Extract(j * 8 + 7, j * 8, x)
            ),
        )


# Model the append log as (codec, argument) events. For immediates these
# compose with the separately checked byte codecs above.
def instructions():
    patterns = {
        "block": (2, "byte:bt"),
        "loop": (3, "byte:bt"),
        "ifOp": (4, "byte:bt"),
        "br": (12, "u32:depth"),
        "brIf": (13, "u32:depth"),
        "call": (16, "u32:funcIdx"),
        "callIndirect": (17, "u32:typeIdx", "u32:tableIdx"),
        "returnCall": (18, "u32:funcIdx"),
        "localGet": (32, "u32:idx"),
        "localSet": (33, "u32:idx"),
        "localTee": (34, "u32:idx"),
        "globalGet": (35, "u32:idx"),
        "globalSet": (36, "u32:idx"),
        "i32Const": (65, "i32:v"),
        "i64Const": (66, "i64:v"),
        "f32Const": (67, "f32:v"),
        "f64Const": (68, "f64:v"),
        "f64ConstBits": (68, "f64Bits:bits"),
        "memorySize": (63, "byte:0"),
        "memoryGrow": (64, "byte:0"),
        "memoryCopy": (252, "u32:10", "byte:0", "byte:0"),
        "memoryFill": (252, "u32:11", "byte:0"),
    }
    for name, expected in patterns.items():
        ref = FB + name
        events = re.findall(r"code\.(\w+)\((\w+)\)", body(ref))

        def event(codec, arg):
            literal = re.fullmatch(r"(0x[\dA-F]+|\d+)(?:u\d+)?", arg)
            value = bv(int(literal[1], 0), 64) if literal else z.BitVec(arg, 64)
            return z.Concat(
                bv(["byte", "u32", "i32", "i64", "f32", "f64", "f64Bits"].index(codec), 8), value
            )

        spec = [event("byte", str(expected[0]))] + [event(*s.split(":")) for s in expected[1:]]
        actual = [event(*s) for s in events]
        i = z.BitVec("event", 8)
        check(
            ref,
            "instr_" + name,
            "opcode and immediate codec order at every append",
            "flip opcode low bit",
            lambda m: (
                select([actual[0] ^ int(m)] + actual[1:], i, bv(-1, 72)) != select(spec, i, bv(-1, 72))
            ),
        )
    need(body(FB + "memOp"), "code.byte(op); code.u32(align); code.u32(offset)")
    for start, names, widths in [
        (
            40,
            "i32Load i64Load f32Load f64Load i32Load8S i32Load8U i32Load16S i32Load16U",
            [4, 8, 4, 8, 1, 1, 2, 2],
        ),
        (54, "i32Store i64Store f32Store f64Store i32Store8 i32Store16", [4, 8, 4, 8, 1, 2]),
    ]:
        for j, (name, size) in enumerate(zip(names.split(), widths, strict=True)):
            ref = FB + name
            op, exponent, arg = groups(r"memOp\((0x\w+)u8, (\d+)u32, (\w+)\)", body(ref))
            offset = z.BitVec("offset", 32)
            check(
                ref,
                "mem_" + name,
                "opcode, natural width and unchanged offset",
                "increment alignment exponent",
                lambda m: (
                    z.Concat(
                        bv(int(op, 0), 8), bv(1, 32) << (int(exponent) + int(m)), z.BitVec(arg, 32)
                    )
                    != z.Concat(bv(start + j, 8), bv(size), offset)
                ),
            )


def prove():
    for k in ("u32", "i32", "i64"):
        leb(k)
    for w in (32, 64):
        floating(w)
    instructions()
