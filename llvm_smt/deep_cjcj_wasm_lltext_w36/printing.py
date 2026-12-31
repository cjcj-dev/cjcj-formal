"""Local transducer proofs and compositional LLVM syntax checks."""

import ast

from core import body, bv, check, cmp, groups, need, num, re, select, source, z

P = "Printer:LLPrinter."
C = "Context:LLContext."
S = z.StringVal


def strings(t):
    return [ast.literal_eval(v) for v in re.findall(r'"(?:\\.|[^"\\])*"', t)]


def escape():
    t = body(P + "AppendHex")
    bias, stride, mask = map(int, groups(r"i - (\d+)\) \* (\d+)\)\) & (\d+)", t))
    need(t, "for (i in digits..0 : -1)", "HEX[nibble..nibble + 1]")
    (hexchars,) = groups(r'const HEX: String = "(\w+)"', source("Printer")[1])

    def digit(x, mut=False):
        return select([bv(ord(c), 8) for c in hexchars], x & (mask - int(mut)), bv(255, 8))

    def unhex(c):
        return z.If(z.ULE(c, 57), c - 48, c - 55)

    x, y = z.BitVecs("x y", 8)
    check(
        P + "AppendHex",
        "hex_alphabet",
        "uppercase hexadecimal digits exactly encode nibbles",
        "clear mask low bit",
        lambda m: z.And(z.ULT(x, 16), digit(x, m) != z.If(z.ULT(x, 10), x + 48, x + 55)),
    )
    for digits in (2, 4, 16):
        val = z.BitVec("value", digits * 4)

        def roundtrip(m):
            decoded = []
            for i in range(digits, 0, -1):
                piece = z.Extract(7, 0, z.LShR(val, (i - bias) * (stride + int(m))))
                decoded.append(z.Extract(3, 0, unhex(digit(piece))))
            return z.Concat(*decoded) != val

        check(
            P + "AppendHex",
            f"hex_{digits}_roundtrip",
            "big-endian hex text decodes to original bit pattern",
            "increase shift stride",
            roundtrip,
        )

    ref = P + "Escape"
    t = body(ref)
    guards = re.findall(r"if \(b < (\d+) \|\| b > (\d+) \|\| b == b'([^']+)' \|\| b == b'([^']+)'\)", t)
    need(
        t, "clean = false", "if (clean)", "return String.fromUtf8(bytes)", "sb.append(Rune(UInt32(b)))"
    )
    (slash,) = strings(t[t.index("sb.append") :])
    digits = num(r"AppendHex\(sb, UInt64\(b\), (\d+)\)", t)

    def unsafe(b, j, mut=False):
        lo, hi, q, esc = guards[j]
        return z.Or(
            z.ULT(b, int(lo) + int(mut)),
            z.UGT(b, int(hi)),
            b == ord(q),
            b == ord(ast.literal_eval("'" + esc + "'")),
        )

    def token(b, mut=False):
        high = digit(z.LShR(b, (digits - bias) * stride))
        low = digit(z.LShR(b, (1 - bias) * stride), mut)
        return z.If(unsafe(b, 1), z.Concat(bv(ord(slash), 8), high, low), z.Concat(b, bv(0, 16)))

    check(
        ref,
        "escape_fast_path",
        "scan and encoding hazards agree for every byte",
        "raise scanner lower threshold",
        lambda m: unsafe(x, 0, m) != unsafe(x, 1),
    )
    check(
        ref,
        "escape_printable",
        "raw bytes are precisely printable ASCII except quote and slash",
        "exclude space",
        lambda m: unsafe(x, 1, m) != z.Or(z.ULE(x, 31), z.UGE(x, 127), x == 34, x == 92),
    )

    def decode(m):
        a = token(x, m)
        head = z.Extract(23, 16, a)
        decoded = z.If(head == 92, (unhex(z.Extract(15, 8, a)) << 4) | unhex(z.Extract(7, 0, a)), head)
        return decoded != x

    check(
        ref,
        "literal_roundtrip",
        "LLVM hex decoder inverts one step including NUL and non-ASCII",
        "clear low hex mask bit",
        decode,
    )

    def collision(m):
        a, b = token(x, m), token(y, m)
        # Distinct code words must differ within their shorter length.
        return z.And(
            x != y,
            z.Extract(23, 16, a) == z.Extract(23, 16, b),
            z.Or(z.Not(unsafe(x, 1)), z.Not(unsafe(y, 1)), a == b),
        )

    check(
        ref,
        "escape_prefix_free",
        "distinct bytes have prefix-incomparable encodings",
        "erase last nibble bit",
        collision,
    )

    def delimiter(m):
        a = token(x)
        head = z.Extract(23, 16, a)
        return z.Or(
            z.If(z.And(x == 34, m), x, head) == 34,
            z.And(unsafe(x, 1), z.Or(z.Extract(15, 8, a) == 34, z.Extract(7, 0, a) == 34)),
        )

    check(
        ref, "escape_delimiter", "no unescaped quote in output token", "pass quote through", delimiter
    )

    def allowed(b, expr, mut=False):
        ranges = re.findall(r"b >= b'(.)' && b <= b'(.)'", expr)
        singles = re.findall(r"b == b'(.)'", expr)
        if len(ranges) != 3 or len(singles) != 4:
            raise ValueError(expr)
        return z.Or(
            *[z.And(z.UGE(b, ord(lo)), z.ULE(b, ord(hi))) for lo, hi in ranges],
            *[b == ord(c) for c in singles[: len(singles) - int(mut)]],
        )

    spec = lambda b: z.Or(
        z.And(z.UGE(b, 65), z.ULE(b, 90)),
        z.And(z.UGE(b, 97), z.ULE(b, 122)),
        *[b == c for c in b"-.$_"],
    )
    decimal = lambda b: z.And(z.UGE(b, 48), z.ULE(b, 57))
    ref = P + "QuoteName"
    t = body(ref)
    lo, hi = groups(r"name\[0\] >= b'(.)' && name\[0\] <= b'(.)'", t)
    (ok,) = groups(r"let ok = (.*?)if \(!ok\)", t)
    need(t, "name.size > 0", "plain = false", "if (plain) { name }", "Escape(name.toArray())")
    first = lambda b, m: z.And(
        allowed(b, ok), z.Not(z.And(z.UGE(b, ord(lo) + int(m)), z.ULE(b, ord(hi))))
    )
    check(
        ref,
        "ssa_start",
        "bare names start only with LLVM non-digit identifier byte",
        "let zero start a bare name",
        lambda m: first(x, m) != spec(x),
    )
    check(
        ref,
        "ssa_rest",
        "identifier tail admits digits and LLVM punctuation",
        "remove last punctuation",
        lambda m: allowed(x, ok, m) != z.Or(spec(x), decimal(x)),
    )
    left, right = strings(t)
    check(
        ref,
        "ssa_partition",
        "plain and quoted names have disjoint first bytes",
        "open quotes with underscore",
        lambda m: z.And(first(x, False), x == ord("_" if m else left)),
    )

    def quoted(b, m):
        return z.If(
            first(b, False),
            z.Concat(b, bv(0, 32)),
            z.Concat(bv(ord(left), 8), token(b, m), bv(ord(right), 8)),
        )

    check(
        ref,
        "ssa_injective",
        "QuoteName injective on single-byte names including branch crossings",
        "use lossy low nibble",
        lambda m: z.And(x != y, quoted(x, m) == quoted(y, m)),
    )
    # Induction step for equal plain/quoted branch: first differing input
    # position cannot share a token. Framing handles different branch choices.
    quoted_mode = z.Bool("quoted_mode")
    check(
        ref,
        "ssa_first_difference",
        "in a shared quote mode the differing byte cannot have equal output",
        "mask raw low bit",
        lambda m: z.And(
            x != y,
            z.If(quoted_mode, token(x) == token(y), (x & (255 - int(m))) == (y & (255 - int(m)))),
        ),
    )

    # A second check builds the actual variable-length wire image for
    # 0..2 bytes. Pad on the right with NUL, which Escape never emits raw.
    def frame(size, one, two, m):
        def piece(b):
            return z.Concat(token(b, m), bv(0, 40))

        start = z.Concat(bv(ord(left), 8), bv(0, 56))
        stop = z.Concat(bv(ord(right), 8), bv(0, 56))
        shift1 = z.If(unsafe(one, 1), bv(24, 64), bv(8, 64))
        shift2 = z.If(unsafe(two, 1), bv(24, 64), bv(8, 64))
        plain = z.And(size != 0, first(one, False), z.Or(size == 1, allowed(two, ok)))
        raw = z.Concat(one, z.If(size == 1, bv(0, 8), two), bv(0, 48))
        suffix = z.If(size == 2, piece(two) | z.LShR(stop, shift2), stop)
        middle = z.If(size == 0, stop, piece(one) | z.LShR(suffix, shift1))
        return z.If(plain, raw, start | z.LShR(middle, 8))

    def alias(m):
        n, k = z.BitVecs("n k", 2)
        u, v = z.BitVecs("u v", 8)
        distinct = z.Or(n != k, z.And(n != 0, x != u), z.And(n == 2, y != v))
        return z.And(z.ULE(n, 2), z.ULE(k, 2), distinct, frame(n, x, y, m) == frame(k, u, v, m))

    check(
        ref,
        "ssa_wire_injective",
        "exact quoted or plain wire images distinguish names of 0 to 2 bytes",
        "drop low nibble bit",
        alias,
    )
    ref = P + "EscapeMDName"
    t = body(ref)
    scan, emit = re.findall(r"let ok = (.*?)if \(!?ok\)", t, re.S)
    fence = num(r"i > (\d+) && b >=", emit)
    need(t, "name[0] < b'0' || name[0] > b'9'", "AppendHex(sb, UInt64(b), 2)")
    i = z.BitVec("position", 64)
    check(
        ref,
        "md_scan",
        "fast scan accepts exactly identifier tail alphabet",
        "drop underscore",
        lambda m: allowed(x, scan, m) != z.Or(spec(x), decimal(x)),
    )
    check(
        ref,
        "md_digit",
        "digit emitted raw only after first byte",
        "change digit position threshold",
        lambda m: (
            z.And(allowed(x, emit), z.Or(z.Not(decimal(x)), z.UGT(i, fence + int(m))))
            != z.Or(spec(x), z.And(i != 0, decimal(x)))
        ),
    )


def types():
    n = z.BitVec("arity", 64)
    packed, vararg, opaque = z.Bools("packed vararg opaque")
    elem, ret, fields, count = z.Strings("elem ret fields count")
    for method, start, end in [("ArrayOf", "[", "]"), ("VectorOf", "<", ">")]:
        ref = C + method
        a, b = strings(body(ref))
        (sep,) = strings(body(C + "Sequence"))
        need(body(C + "Sequence"), "open + count.toString() +", "+ elem.text + close")
        check(
            ref,
            "type_" + method,
            "count, x, element and paired delimiters",
            "swap closing delimiter",
            lambda m: (
                z.Concat(S(a), count, S(sep), elem, S(a if m else b))
                != z.Concat(S(start), count, S(" x "), elem, S(end))
            ),
        )
    ref = C + "Ptr"
    plain, opening, close = strings(body(ref))
    zero = num(r"space == (\d+)", body(ref))
    space = z.BitVec("space", 32)
    check(
        ref,
        "pointer_syntax",
        "address space zero alone uses bare ptr",
        "change zero test",
        lambda m: (
            z.If(space == zero + int(m), S(plain), z.Concat(S(opening), count, S(close)))
            != z.If(space == 0, S("ptr"), z.Concat(S("ptr addrspace("), count, S(")")))
        ),
    )
    ref = C + "Int"
    (prefix,) = strings(body(ref))
    need(body(ref), "bits.toString()")
    check(
        ref,
        "integer_syntax",
        "i followed by width text",
        "replace integer prefix",
        lambda m: z.Concat(S("u" if m else prefix), count) != z.Concat(S("i"), count),
    )
    for ref, var in [
        (C + "Join", "parts.size"),
        (P + "TypedList", "values.size"),
        (P + "PhiText", "i.ops.size"),
        (P + "CallText", "i.argCount"),
        (P + "Function", "f.args.size"),
        (P + "MDBody", "m.ops.size"),
        (P + "Run", "n.ops.size"),
    ]:
        t = body(ref)
        it, start, threshold, sep = groups(
            r"for \((\w+) in (\d+)\.\."
            + re.escape(var)
            + r'\) \{\s+if \(\1 > (\d+)\) \{\s+\w+.append\("([^"]+)"\)',
            t,
        )
        i = z.BitVec("index", 64)
        check(
            ref,
            "comma_" + ref.split(".")[-1],
            "list iteration separates successive elements without leading comma",
            "delay separator one position",
            lambda m: z.And(
                z.ULT(i, n),
                z.Or(
                    z.ULT(i, int(start)),
                    z.If(z.UGT(i, int(threshold) + int(m)), S(sep), S(""))
                    != z.If(i != 0, S(", "), S("")),
                ),
            ),
        )
    ref = C + "StructOf"
    empty, l, r, pl, pr = strings(body(ref))
    zero = num(r"elems.size == (\d+)", body(ref))
    need(body(ref), "Join(elems)", "if (packed)")

    def struct(m):
        inner = z.If(n == zero + int(m), S(empty), z.Concat(S(l), fields, S(r)))
        return z.If(packed, z.Concat(S(pl), inner, S(pr)), inner)

    inner = z.If(n == 0, S("{}"), z.Concat(S("{ "), fields, S(" }")))
    expected = z.If(packed, z.Concat(S("<"), inner, S(">")), inner)
    check(
        ref,
        "struct_syntax",
        "empty, nonempty and packed aggregate forms",
        "change empty arity",
        lambda m: struct(m) != expected,
    )
    ref = P + "Run"
    (segment,) = groups(r"for \(t in structs\) \{(.*?)head.append\(t.text", body(ref))
    e, l, r, o, pl, pr = strings(segment)
    need(segment, "if (t.isOpaque)", "else if (t.packed)", "t.elems.size == 0")
    nested = z.If(n == 0, S(e), z.Concat(S(l), fields, S(r)))
    check(
        ref,
        "named_struct_body",
        "opaque takes priority, otherwise same syntax as literal struct",
        "invert opaque flag",
        lambda m: (
            z.If(
                z.Not(opaque) if m else opaque,
                S(o),
                z.If(packed, z.Concat(S(pl), nested, S(pr)), nested),
            )
            != z.If(opaque, S("opaque"), expected)
        ),
    )
    ref = C + "FuncOf"
    a, b, c, l, r = strings(body(ref))
    zero = num(r"params.size == (\d+)", body(ref))
    need(body(ref), "if (!vararg)", "ret.text +", "Join(params) + dots")
    dots = z.If(vararg, z.If(n == 0, S("..."), S(", ...")), S(""))
    check(
        ref,
        "varargs",
        "ellipsis and separator by arity and vararg flag",
        "invert vararg flag",
        lambda m: z.If(vararg if m else z.Not(vararg), S(a), z.If(n == zero, S(b), S(c))) != dots,
    )
    check(
        ref,
        "function_syntax",
        "return type then parenthesized parameters and dots",
        "omit closing parenthesis",
        lambda m: (
            z.Concat(ret, S(l), fields, dots, S("" if m else r))
            != z.Concat(ret, S(" ("), fields, dots, S(")"))
        ),
    )
    ref = P + "Function"
    a, b = groups(r'f.args.size > \d+\) \{ "([^"]+)" \} else \{ "([^"]+)"', body(ref))
    boundary = num(r"f.args.size > (\d+)", body(ref))
    check(
        ref,
        "function_varargs",
        "declaration suffix agrees with FuncOf",
        "change positive arity guard",
        lambda m: z.If(vararg, z.If(z.UGT(n, boundary + int(m)), S(a), S(b)), S("")) != dots,
    )


def metadata():
    ref = P + "M"
    t = body(ref)
    threshold = num(r"m.slot < (\d+)", t)
    need(t, "m.slot = mdQueue.size", "mdQueue.add(m)")
    slot, n = z.BitVecs("slot queue", 64)
    valid = z.And(n >= 0, n < 2**63 - 1, slot >= -1, slot < n)

    def assign(s, q, m):
        new = s < threshold + int(m)
        return z.If(new, q, s), z.If(new, q + 1, q)

    def repeat(m):
        first, length = assign(slot, n, m)
        second, end = assign(first, length, m)
        return z.And(valid, z.Or(first != second, end != length))

    check(
        ref,
        "md_idempotent",
        "second reference neither renumbers nor requeues",
        "treat slot zero as unseen",
        repeat,
    )
    check(
        ref,
        "md_fresh",
        "new metadata precedes next queued node",
        "use next slot plus one",
        lambda m: z.And(n >= 0, n < 2**63 - 1, assign(bv(-1, 64), n, False)[0] + int(m) != n),
    )
    ref = P + "Run"
    t = body(ref)
    gate, step = groups(r"while \(next (\S+) mdQueue.size\).*?mdQueue\[next\].*?next(\+\+|--)", t)
    inc = 1 if step == "++" else -1
    check(
        ref,
        "md_worklist",
        "visit exactly pending nodes against live queue size",
        "include one past end",
        lambda m: z.And(n >= 0, slot >= 0, cmp(slot, "<=" if m else gate, n) != (slot < n)),
    )
    check(
        ref,
        "md_progress",
        "next cursor advances to adjacent slot",
        "skip one node",
        lambda m: z.And(slot >= 0, slot < n, slot + inc + int(m) != slot + 1),
    )
    reset = num(r"finally.*?m.slot = (-?\d+)", t)
    check(
        ref,
        "md_reprint",
        "finally restores unseen state on next print",
        "reset to slot zero",
        lambda m: z.And(slot >= 0, slot < n, bv(reset + int(m), 64) >= threshold),
    )
    for prefix, method, expr in [
        ("LLAttrs", "Remove", "a.isString == isString && a.key == key"),
        ("LLMDAttach", "Erase", "e[0] == kind"),
    ]:
        ref = "Model:" + prefix + "." + method
        need(body(ref), "removeIf", expr)
        a, b = z.BitVecs("oldkey newkey", 32)
        sa, sb = z.Bools("oldString newString")
        same = z.And(a == b, sa == sb) if prefix == "LLAttrs" else a == b
        check(
            ref,
            "replace_" + prefix,
            "remove exactly matching keys before replacement",
            "ignore string kind" if prefix == "LLAttrs" else "reverse key test",
            lambda m: (same if not m else (a == b if prefix == "LLAttrs" else a != b)) != same,
        )
        ref = "Model:" + prefix + (".Add" if prefix == "LLAttrs" else ".Set")
        t = body(ref)
        at = t.index(method + "(")
        append = t.index(".add(")
        present = z.Bool("present") if prefix == "LLMDAttach" else z.BoolVal(True)
        if prefix == "LLMDAttach":
            need(t, "if (let Some(m) <- node)")
        check(
            ref,
            "append_" + prefix,
            "replacement follows retained entries and survives erase",
            "move erase after append",
            lambda m: z.And(
                present,
                z.If(same, z.BoolVal((append < at) if m else (at < append)), z.BoolVal(True))
                != present,
            ),
        )
    # Both printer loops consume their lists in increasing position order.
    for method, collection, add in [
        ("Attrs", "list", "sb.append(Attr(a))"),
        ("Attachments", "mds.items", "M(m)"),
    ]:
        ref = P + method
        t = body(ref)
        need(t, " in " + collection + ")", add)
        n, left, right = z.BitVecs("len left right", 64)
        check(
            ref,
            "stable_" + method,
            "forward iteration preserves order of distinct list positions",
            "traverse in reverse",
            lambda m: z.And(
                z.ULT(left, right),
                z.ULT(right, n),
                z.UGE(n - 1 - left if m else left, n - 1 - right if m else right),
            ),
        )
    ref = P + "Attr"
    t = body(ref)
    shift, hi, lo, sentinel = map(
        lambda v: int(v, 0),
        groups(
            r"elem = \(a.intValue >> (\d+)\) & (0x\w+)u64\s+let num = a.intValue & (0x\w+)u64\s+if \(num == (0x\w+)u64",
            t,
        ),
    )
    v = z.BitVec("packedAttr", 64)
    check(
        ref,
        "allocsize_fields",
        "element and count indexes recover packed halves",
        "shift by one less",
        lambda m: z.Or(
            z.LShR(v, shift - int(m)) & hi != z.ZeroExt(32, z.Extract(63, 32, v)),
            v & lo != z.ZeroExt(32, z.Extract(31, 0, v)),
        ),
    )
    check(
        ref,
        "allocsize_absent",
        "all-ones low word selects single-index syntax",
        "decrement sentinel",
        lambda m: (v & lo == sentinel - int(m)) != (z.Extract(31, 0, v) == -1),
    )
    ref = P + "MemoryText"
    t = body(ref)
    shift, mask, numloc, stride, othermask = map(
        int,
        groups(
            r"other = \(value >> (\d+)\) & (\d+).*?for \(i in 0\.\.(\d+)\).*?i \* (\d+)\)\) & (\d+)", t
        ),
    )
    labels = strings(groups(r"let names = (\[.*?\])", t)[0])
    need(t, "if (bits != other)", "names[i]")
    other = z.LShR(v, shift) & mask
    for i, label in enumerate(["argmem", "inaccessiblemem", "errnomem"]):

        def wrong(m):
            bits = z.LShR(v, i * stride + int(m)) & othermask
            expected = z.Extract(2 * i + 1, 2 * i, v)
            return z.Or(
                z.BoolVal(i >= numloc or labels[i] != label),
                bits != z.ZeroExt(62, expected),
                (bits != other) != (expected != z.Extract(7, 6, v)),
            )

        check(
            ref,
            "memory_" + label,
            "ordered location override iff different from default",
            "shift location field",
            wrong,
        )
    ref = P + "ModRef"
    tokens = strings(body(ref))
    mask = num(r"bits & (\d+)", body(ref))
    check(
        ref,
        "memory_modes",
        "low two bits select correct memory mode",
        "drop write bit",
        lambda m: (
            select(list(map(S, tokens)), v & (1 if m else mask), S("?"))
            != select(list(map(S, ["none", "read", "write", "readwrite"])), z.Extract(1, 0, v), S("?"))
        ),
    )
    for method, fields in {
        "Function": [
            "f.attrs.At(0)",
            "T(f.valueTy.elem",
            'V(f) + "("',
            "f.attrs.At(UInt32(i + 1))",
            "f.attrs.At(0xFFFFFFFF)",
            "ComdatText(f)",
            "f.align.toString()",
            "f.personality.value",
            "f.subprogram",
            'Attachments(" ", f.mds)',
        ],
        "Instruction": ["V(i) +", "InstText(i)", "M(d)", "Attachments("],
        "CallText": [
            "i.attrs.At(0)",
            "let fnTy",
            "V(i.callee)",
            "i.attrs.At(UInt32(n + 1))",
            "i.attrs.At(0xFFFFFFFF)",
            '" unwind "',
        ],
        "GVar": [
            "Visibility(g)",
            "DllStorage(g)",
            "Unnamed(g)",
            "T(g.valueTy)",
            "g.section.toArray()",
            "ComdatText(g)",
            "g.align.toString()",
            "Attachments(",
            "Attrs(",
        ],
        "Run": [
            "source_filename",
            "target datalayout",
            "target triple",
            "module asm",
            't.text + " = type',
            '" = comdat',
            "head.append(body.toString())",
        ],
    }.items():
        ref = P + method
        t = body(ref)
        # Source positions for ordered fields on the definition path. Optional
        # fields correspond to a subsequence, never a permutation.
        positions = [t.rindex(f) for f in fields]
        left, right = z.BitVecs("left right", 8)

        def disorder(m):
            pos = list(positions)
            if m:
                pos[-1], pos[-2] = pos[-2], pos[-1]
            return z.And(
                z.ULT(left, right),
                z.ULT(right, len(pos)),
                select(pos, left, -1) >= select(pos, right, -1),
            )

        check(
            ref,
            "order_" + method,
            "every pair of emitted fields respects grammar order",
            "swap last two fields",
            disorder,
        )
    for method, var in [("Function", "i"), ("CallText", "n")]:
        ref = P + method
        bias = num(r"attrs.At\(UInt32\(" + var + r" \+ (\d+)\)", body(ref))
        arg = z.BitVec("arg", 32)
        check(
            ref,
            "attr_index_" + method,
            "one-based argument attribute slots avoid return and function sentinels",
            "select zero-based index",
            lambda m: z.And(
                z.ULT(arg, 0xFFFFFFFE),
                z.Or(
                    arg + bias - int(m) == 0, arg + bias - int(m) == -1, arg + bias - int(m) != arg + 1
                ),
            ),
        )


def operands():
    ref = P + "V"
    t = body(ref)
    need(
        t,
        "case Inst | Arg | Block =>",
        "if (v.name.isEmpty()) { v.num.toString() } else { QuoteName(v.name) }",
        "case Func | GVar =>",
        "Escape(v.bytes)",
    )
    local, glob = groups(r'case Inst .*?=>\s*"([^"]+)".*?case Func .*?=> "([^"]+)"', t)
    a, b = z.Strings("name number")
    empty = z.Bool("empty")
    check(
        ref,
        "ssa_reference",
        "unnamed slot or quoted name receives local sigil",
        "use global sigil",
        lambda m: (
            z.Concat(S(glob if m else local), z.If(empty, b, a))
            != z.If(empty, z.Concat(S("%"), b), z.Concat(S("%"), a))
        ),
    )
    check(
        ref,
        "ssa_namespaces",
        "local and global references remain distinct for arbitrary suffixes",
        "use local sigil globally",
        lambda m: z.Concat(S(local), a) == z.Concat(S(local if m else glob), b),
    )
    for key, branch, opening in [
        ("bytes", "case CStr =>", 'c"'),
        ("metadata", "case 0 => return", '!"'),
    ]:
        ref = P + ("V" if key == "bytes" else "M")
        expr = next(line for line in body(ref).splitlines() if branch in line)
        need(expr, "Escape(")
        start, end = strings(expr)
        check(
            ref,
            "literal_" + key,
            "escaped payload has correct context delimiter and closing quote",
            "omit closing quote",
            lambda m: z.Concat(S(start), a, S("" if m else end)) != z.Concat(S(opening), a, S('"')),
        )
    ref = P + "Function"
    t = body(ref)
    need(
        t,
        "if (arg.name.isEmpty())",
        "arg.num = num",
        "if (b.name.isEmpty())",
        "b.num = num",
        "i.name.isEmpty() && i.ty.kind != TK_VOID",
        "i.num = num",
    )
    void = num(r"TK_VOID: Int32 = (\d+)", source("Model")[1])
    n = z.BitVec("counter", 64)
    ty = z.BitVec("kind", 32)
    unnamed = z.Bool("unnamed")
    check(
        ref,
        "ssa_void_numbering",
        "only unnamed nonvoid instructions advance slot numbering",
        "count unnamed void instructions",
        lambda m: (
            z.If(z.And(unnamed, z.Or(m, ty != void)), n + 1, n)
            != z.If(z.Or(z.Not(unnamed), ty == 0), n, n + 1)
        ),
    )
    ref = P + "Instruction"
    need(body(ref), "i.ty.kind != TK_VOID", 'body.append(V(i) + " = ")')
    check(
        ref,
        "ssa_assignment",
        "void instructions omit result assignment",
        "invert void predicate",
        lambda m: (ty == void if m else ty != void) != (ty != 0),
    )


def prove():
    escape()
    types()
    metadata()
    operands()
