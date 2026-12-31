#!/usr/bin/env python3
"""Relational checks of the lowering contract. Run directly with z3-solver>=4.13.3."""

import z3 as z

TIMEOUT = 15000
A, O, N, I = z.And, z.Or, z.Not, z.If
checks = []


def query(label, expected, *facts):
    s = z.Solver()
    s.set(timeout=TIMEOUT)
    s.add(*facts)
    got = s.check()
    if got != expected:
        detail = s.model() if got == z.sat else s.reason_unknown() if got == z.unknown else ""
        raise RuntimeError(f"{label} expected {expected}, got {got} {detail}")
    return s.model() if got == z.sat else None


def prove(label, domain, ref, impl, permissive, restrictive):
    """Check inclusion of graphs, including output values, in both directions."""
    query(label + " nonempty", z.sat, domain, ref, impl)
    query(label + " soundness", z.unsat, domain, impl, N(ref))
    query(label + " completeness", z.unsat, domain, ref, N(impl))
    query(label + " extra", z.sat, domain, permissive, N(ref))
    query(label + " missing", z.sat, domain, ref, N(restrictive))
    checks.append(label)
    print(f"[SMT] {label} Soundness UNSAT, Completeness UNSAT, controls SAT/SAT")


def one(v, *items):
    return O(*(v == i for i in items))


def stack():
    # A bounded stack, top first. All live slots below consumed arguments are preserved.
    op, h, after, align = z.Ints("opcode height after align")
    a, b, c, _d = top = z.Ints("a b c d")
    post = z.Ints("out0 out1 out2 out3")
    domain = A(h >= 0, h <= 4, align >= 0, align <= 4, *[A(v >= 1, v <= 4) for v in top])
    # Spec rule: remove a suffix and concatenate the declared results.
    rules = [
        (0x6A, (1, 1), (1,)),
        (0x7C, (2, 2), (2,)),
        (0x92, (3, 3), (3,)),
        (0xA0, (4, 4), (4,)),
        (0x51, (2, 2), (1,)),
        (0xA7, (2,), (1,)),
        (0xAD, (1,), (2,)),
        (0x10, (2, 1), (1,)),
        (0x11, (2, 1, 1), (1,)),
    ]
    rules += [(0x1A, (i,), ()) for i in range(1, 5)]
    rules += [(0x1B, (i, i, 1), (i,)) for i in range(1, 5)]
    widths = [2, 3, 2, 3, 0, 0, 1, 1, 2, 3, 2, 3, 0, 1]
    for i, t in enumerate([1, 2, 3, 4, 1, 1, 1, 1, 1, 2, 3, 4, 1, 1]):
        rules.append((0x28 + i, (1,), (t,)) if i < 8 else (0x36 + i - 8, (1, t), ()))

    def spec(code, args, res):
        n = len(args)
        idx = code - 0x28 if code < 0x36 else code - 0x36 + 8
        mem = 0x28 <= code <= 0x2F or 0x36 <= code <= 0x3B
        return A(
            op == code,
            align <= widths[idx] if mem else True,
            h >= n,
            after == h - n + len(res),
            *[top[i] == t for i, t in enumerate(reversed(args))],
            *[z.Implies(i < after, post[i] == v) for i, v in enumerate(list(res) + top[n:])],
        )

    ref = O(*(spec(*row) for row in rules))
    # Independent opcode decoder. Check pops in order, then write one result or none.
    ld, st = A(op >= 40, op <= 47), A(op >= 54, op <= 59)
    short = one(op, 44, 45, 58)
    half = one(op, 46, 47, 59)
    ty = I(one(op, 41, 55, 124, 81), 2, I(one(op, 42, 56, 146), 3, I(one(op, 43, 57, 160), 4, 1)))
    exp = I(short, 0, I(half, 1, I(one(ty, 2, 4), 3, 2)))
    limit = z.Implies(O(ld, st), align <= exp)
    cases = []

    def emit(cond, n, result=None):
        slots = ([] if result is None else [result]) + top[n:]
        cases.append(
            A(
                cond,
                h >= n,
                after == h - n + int(result is not None),
                *[O(after <= i, post[i] == v) for i, v in enumerate(slots)],
            )
        )

    emit(A(one(op, 106, 124, 146, 160, 81), a == ty, b == ty), 2, I(op == 81, 1, ty))
    emit(A(op == 167, a == 2), 1, 1)
    emit(A(op == 173, a == 1), 1, 2)
    emit(A(op == 16, a == 1, b == 2), 2, 1)
    emit(A(op == 17, a == 1, b == 1, c == 2), 3, 1)
    emit(A(op == 27, a == 1, b == c), 3, b)
    emit(op == 26, 1)
    emit(A(ld, a == 1), 1, ty)
    emit(A(st, a == ty, b == 1), 2)
    impl = A(limit, O(*cases))
    prove("Wasm32 stack + memarg", domain, ref, impl, O(*cases), A(impl, op != 17))


def exceptions():
    # opcodes 0x1f try_table, 0x06 legacy try. Two catch forms:
    # catch(tag) has the tag payload, catch_all has an empty payload.
    target, opcode, depth, nlabels, payload, label, result, edge = z.Ints(
        "target opcode depth labels payload label result edge"
    )
    thrown, mixed, catchall, matched = z.Bools("thrown mixed catchall matched")
    domain = A(
        target >= 0,
        target <= 2,
        depth >= 0,
        nlabels > 0,
        payload >= 1,
        payload <= 4,
        label >= 0,
        label <= 4,
    )
    fmt = O(opcode == 31, A(target == 0, opcode == 6))
    handler = O(A(catchall, label == 0), A(N(catchall), label == payload))
    route = O(
        A(N(thrown), edge == 0, result == 0),
        A(thrown, O(catchall, matched), edge == 1, result == label),
        A(thrown, N(catchall), N(matched), edge == 2, result == 0),
    )
    ref = A(fmt, N(mixed), handler, route, I(opcode == 31, depth < nlabels, depth == 0))
    selected = I(N(thrown), 0, I(O(catchall, matched), 1, 2))
    core = A(
        N(mixed), label == I(catchall, 0, payload), edge == selected, result == I(edge == 1, label, 0)
    )
    table = A(opcode == 0x1F, depth <= nlabels - 1)
    old = A(opcode == 6, depth == 0)
    impl = A(core, O(table, A(old, target < 1)))
    prove("try_table / legacy / propagation", domain, ref, impl, A(core, O(table, old)), A(impl, table))


def utf8():
    # All 2^32 bit patterns, including surrogate and negative bit patterns.
    r, y = z.BitVecs("rune bytes", 32)
    n = z.Int("length")
    b = [z.ZeroExt(24, z.Extract(8 * i + 7, 8 * i, y)) for i in range(4)]
    valid = A(z.ULE(r, 0x10FFFF), z.UGE(r - 0xD800, 0x800))

    def pack(size):
        if size == 1:
            return r
        value = z.LShR(r, 6 * (size - 1)) | [0, 0, 192, 224, 240][size]
        for j in range(1, size):
            value |= ((z.LShR(r, 6 * (size - 1 - j)) & 63) | 128) << (8 * j)
        return value

    length = I(z.ULT(r, 128), 1, I(z.ULT(r, 2048), 2, I(z.ULT(r, 65536), 3, 4)))
    body = A(n == length, O(*(A(n == j, y == pack(j)) for j in range(1, 5))))
    # Oracle decodes the bytes, enforcing shortest form, prefix and zero padding.
    options = []
    for j, (low, prefix, mask) in enumerate(
        [(0, 0, 127), (128, 192, 31), (2048, 224, 15), (65536, 240, 7)], 1
    ):
        v = b[0] & mask
        for byte in b[1:j]:
            v = (v << 6) | (byte & 63)
        options.append(
            A(
                n == j,
                (b[0] & ~mask) == prefix,
                r == v,
                z.UGE(r, low),
                *[(x & 192) == 128 for x in b[1:j]],
                *[x == 0 for x in b[j:]],
            )
        )
    ref = A(O(z.ULT(r, 0xD800), A(z.UGE(r, 0xE000), z.ULT(r, 0x110000))), O(*options))
    impl = A(valid, body)
    prove("Rune UTF-8 bytes", True, ref, impl, A(body, z.ULE(r, 0x10FFFF)), A(impl, n < 4))


def memory():
    p, n, cap, end, pages = z.BitVecs("ptr size capacity end pages", 32)
    domain = A((p & 7) == 0, (cap & 65535) == 0, z.UGE(cap, p))
    # Mathematical calculation in widened precision, independent of i32 wrap.
    wide = lambda v: z.ZeroExt(2, v)
    units = I(n == 0, z.BitVecVal(1, 34), z.LShR(wide(n) + 7, 3))
    e = wide(p) + (units << 3)
    ref = A(z.ULE(e, wide(cap)), wide(end) == e, wide(pages) == z.LShR(e + 65535, 16))
    a = (n + 7) & -8
    delta = I(z.ULT(a, 8), z.BitVecVal(8, 32), a)
    base = A(
        z.ULE(n, 0xFFFFFFF8),
        end == p + delta,
        z.ULE(end, cap),
        pages == z.LShR(end, 16) + I((end & 65535) == 0, z.BitVecVal(0, 32), z.BitVecVal(1, 32)),
    )
    impl = A(base, z.ULE(delta, ~p))
    prove("bump alignment + grow", domain, ref, impl, base, A(impl, z.ULT(end, cap)))
    # Static data / field alignment for all supported powers of two.
    off, start = z.BitVecs("offset start", 32)
    alignment = z.BitVec("alignment", 32)
    mask = alignment - 1
    domain = one(alignment, 1, 2, 4, 8, 16)
    aligned = A((start & mask) == 0, z.UGE(start, off), z.ULT(start - off, alignment))
    rounded = start == ((off + mask) & ~mask)
    impl = A(z.ULE(off, ~mask), rounded)
    prove("static alignment", domain, aligned, impl, rounded, A(impl, alignment != 1))


def scanner():
    # Annotation payloads are balanced token groups. Between the annotation
    # and func: 0 trivia, 1 modifier, 2 @!, 3 other annotation, 4 barrier.
    gaps = z.Ints("g0 g1 g2 g3")
    kind, raw, key, val = z.Ints("annotation raw key val")
    domain = A(one(kind, 0, 1, 2), one(raw, 0, 1, 2), *[A(t >= 0, t <= 4) for t in gaps])
    ref = A(kind > 0, raw > 0, key == 1, val == kind, *[t != 4 for t in gaps])

    def scan(preserve, leak=False):
        pending = kind
        for t in gaps:
            pending = I(O(t == 0, t == 1, A(t == 2, preserve), t == 3, leak), pending, 0)
        return A(pending != 0, raw != 0, key == I(raw == 2, raw - 1, raw), val == pending)

    prove("JSExport / backticks / @!", domain, ref, scan(True), scan(True, True), scan(False))
    # One lexer step in the bracket skipper. Depth is unbounded.
    depth, tok, nxt, visible = z.Ints("depth tok nextDepth visible")
    domain = A(depth >= 1, one(tok, 0, 1, 2, 3))  # other, [, ], END
    ref = A(
        visible == 0,
        O(A(tok == 0, nxt == depth), A(tok == 1, nxt == depth + 1), A(tok == 2, nxt == depth - 1)),
    )
    step = A(visible == 0, nxt == depth + I(tok == 1, 1, I(tok == 2, -1, 0)))
    prove("nested annotation skip", domain, ref, A(step, tok != 3), step, A(step, tok == 0))


def abi():
    # One arbitrary slot; equality per slot extends pointwise to the whole signature.
    k, wire, actual, count = z.Ints("wit wire core count")
    func = z.Bool("isFunction")
    domain = A(k >= 0, k <= 11, count >= 0)
    table = [127] * 7 + [126, 126, 125, 124, 127]
    ref = A(func, count <= 16, O(*(A(k == i, wire == 127 - i, actual == t) for i, t in enumerate(table))))
    slot = A(wire == 127 - k, actual == I(one(k, 7, 8), 126, I(k == 9, 125, I(k == 10, 124, 127))))
    impl = A(slot, func, count < 17)
    prove("WIT scalar direct lift", domain, ref, impl, A(slot, func), A(impl, count < 16))
    argc, managed, public, pos, slot, out = z.Ints("argc managed public pos slot out")
    unit, sret, owner, cls = z.Bools("unit sret owner classArg")
    domain = A(
        argc >= 0,
        managed >= 0,
        pos >= 0,
        pos < argc,
        z.Implies(sret, unit),
        one(actual, 124, 125, 126, 127, 128),
        cls == (actual == 128),
    )
    offset = I(A(unit, sret), 1, 0)
    last = argc + offset
    extra = I(owner, 1, 0)
    ref = A(
        managed - extra - I(sret, 1, 0) == argc,
        public == argc,
        slot == pos + I(sret, 1, 0),
        O(A(cls, out == 127), A(N(cls), out == actual)),
    )
    body = A(managed == last + extra, slot - offset == pos, out == I(cls, 127, actual))
    impl = A(body, public == managed - offset - extra)
    prove(
        "JSPI sret / owner / handle",
        domain,
        ref,
        impl,
        A(body, public == managed - offset),
        A(impl, N(owner)),
    )
    fields, size, align, ss, sa = z.Ints("leaves size alignment scalarSize scalarAlign")
    domain = A(fields >= 0, size > 0, one(align, 1, 2, 4, 8, 16), one(ss, 1, 2, 4, 8), sa == ss)
    ref = A(fields == 1, size == ss, align <= sa)
    impl = A(fields > 0, fields < 2, size == ss, N(align > sa))
    prove("wasm C singleton direct", domain, ref, impl, A(fields == 1, size == ss), A(impl, align < sa))
    j, b, total, start = z.Ints("json binary total payload")
    domain = A(j >= 0, b >= 0, total >= 0, j < 2**32, b < 2**32)
    ref = A(j <= 2**24, b <= 2**28, total == j + b + 8, start == j + 8)
    body = A(
        total >= 4,
        j <= 16777216,
        j <= total - 4,
        start == 4 + j + 4,
        total >= start,
        b <= 268435456,
        b <= total - start,
    )
    impl = A(body, start + b == total)
    prove("WASI plugin frame", domain, ref, impl, body, A(impl, b > 0))
    version, engine, stage = z.Ints("version engine stage")
    failed, eh = z.Bools("failed eh")
    domain = A(one(version, 1, 65549, 0), one(stage, 0, 1))
    ref = O(
        A(one(version, 1, 65549), N(failed), engine == 1),
        A(version == 1, failed, stage == 0, eh, engine == 2),
    )
    fallback = A(stage == 0, eh, engine == 2)
    impl = A(one(version, 1, 65549), I(failed, A(version != 65549, fallback), engine == 1))
    prove(
        "WASI core/component EH fallback",
        domain,
        ref,
        impl,
        O(impl, A(failed, fallback)),
        A(impl, engine == 1),
    )


def boundaries():
    # Candidate wrapper instruction sequence: one optional drop immediately
    # after each reachable init call. Unit has a concrete i32 representation.
    call1, call2, drop1, drop2 = z.Bools("literalInit packageInit dropLiteral dropPackage")
    ty, opcode = z.Ints("mainResult adaptation")
    domain = A(ty >= 0, ty <= 4, z.Implies(drop1, call1), z.Implies(drop2, call2))
    # Unit initializers must be consumed, then main must yield exactly i64.
    correct = O(*(A(ty == i, opcode == op) for i, op in enumerate([66, 172, 1, 174, 176])))
    ref = A(z.Implies(call1, drop1), z.Implies(call2, drop2), correct)
    leftovers = I(call1, 1, 0) - I(drop1, 1, 0) + I(call2, 1, 0) - I(drop2, 1, 0)
    convert = opcode == I(ty == 0, 0x42, I(ty == 1, 0xAC, I(ty == 3, 0xAE, I(ty == 4, 0xB0, 1))))
    impl = A(leftovers + 1 == 1, convert)
    prove("main wrapper fallthrough", domain, ref, impl, convert, A(impl, N(call1)))

    # Active data is installed before the guest allocator can grow memory.
    start, size, pages = z.Ints("segment bytes initialPages")
    domain = A(start >= 0, start < 2**32, size > 0, size < 2**32, pages >= 0, pages <= 65536)
    ref = start + size <= pages * 65536
    impl = (start + size + 65535) / 65536 <= pages
    prove(
        "active data fits initial pages",
        domain,
        ref,
        impl,
        (start + size) / 65536 <= pages,
        start + size < pages * 65536,
    )

    # The command interface is an instance (sort 5) containing a run
    # function (sort 1); a name alone cannot satisfy either obligation.
    export, member = z.Ints("exportSort memberSort")
    named, run, signature = z.Bools("interfaceName runName signature")
    domain = A(export >= 1, export <= 5, member >= 1, member <= 5)
    ref = A(named, export == 5, run, member == 1, signature)
    instance = I(export == 5, A(run, signature, member == 1), False)
    impl = A(named, instance)
    # Unrelated valid exports must not prevent recognizing the command.
    extra = z.Bool("alsoExportsLibrary")
    prove("WASI command shape", domain, ref, impl, named, A(impl, N(extra)))

    # llvm.abs(x,false) uses wrapping abs, including the signed minimum.
    for width in (32, 64):
        x, y = z.BitVecs("absInput absOutput", width)
        spec = y == I(x < 0, -x, x)
        sign = x >> (width - 1)
        impl = y == ((x ^ sign) - sign)
        prove(f"i{width} absolute value", True, spec, impl, y == x, A(impl, x >= 0))


def main():
    checks.clear()
    print(f"Z3 {z.get_version_string()} timeout={TIMEOUT} ms per query")
    for suite in (stack, exceptions, utf8, memory, scanner, abi, boundaries):
        suite()
    print(f"[PASS] {len(checks)} bidirectional relations, {2 * len(checks)} SAT negative controls")


if __name__ == "__main__":
    main()
