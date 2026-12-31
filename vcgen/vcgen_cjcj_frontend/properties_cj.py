"""Additional independent contracts for source idioms and specific APIs.
All operations under test come from syntax.expr, not precomputed SMT results.
"""

import re

import z3 as z

from regions import TYPES
from syntax import expr, index, lines, spelling, split, text, tokens, var


def rhs(st):
    return expr(st[index(st, "=") + 1 :])


def returned(st):
    return expr(st[int(st[0].op == "return") :])


def walk(ts):
    for i, t in enumerate(ts):
        yield ts, i, t
        if t.kids:
            yield from walk(t.kids)


def specialized(f, r, src):
    a, b = r["span"]
    raw = src[a:b]
    name = r["name"]
    path = f.split("/")[-1]
    if not (
        name.endswith("Index")
        or "high - low" in raw
        or "UIntNative(" in raw
        or ".StartTable(" in raw
        or path
        in (
            "Position.cj",
            "TokenStream.cj",
            "CjoReader.cj",
            "FlatBufferRuntime.cj",
            "OptionSupport.cj",
            "Unicode.cj",
            "CompilerPlugin.cj",
            "MetaTransformPluginManager.cj",
        )
    ):
        return
    body = tokens(raw, r["body_line"])
    top = list(lines(body))
    if not top:
        return
    args = dict(TYPES.findall(r["signature"]))

    def make(kind, t, *values):
        return [kind, t.line, args, *values]

    if path == "CompilerPlugin.cj" and name in ("emitError", "emitNote", "emitWarning"):
        call = expr(top[0])
        if call[:2] == ["call", "emit"] and call[2][:2] == ["call", "PluginDiagnostic"]:
            yield make("diagnostic", top[0][0], call[2][2:], name[4:].upper())
    if path == "MetaTransformPluginManager.cj" and name == "TryRunCHIRMetaTransforms":
        if text(body[:1]) == "try" and body[2].op == "catch":
            success, failure = (returned(list(lines(t.kids))[-1]) for t in (body[1], body[4]))
            yield make("exception", body[0], success, failure)
    if (
        ".StartTable(" in raw
        and top[0][2:3]
        and top[0][2].op == "StartTable"
        and top[0][3].text[1:-1].isdecimal()
    ):
        count = int(top[0][3].text[1:-1])
        writes = []
        for st in top[1:]:
            if (
                len(st) >= 4
                and st[0].op == top[0][0].op
                and st[2].op.startswith("Add")
                and st[3].op == "("
            ):
                part = text(next(split(st[3].kids, ",")))
                if not part.isdecimal():
                    break
                writes.append(int(part))
            elif ".EndTable()" in text(st):
                if writes:
                    yield make("slots", top[0][0], writes, count)
                break
            else:
                break
    if (
        name.endswith("Index")
        and text(body[:1]) == "return"
        and len(body) == 4
        and body[1].op == "match"
    ):
        clauses = list(split(body[3].kids, "case"))[1:]
        if len(clauses) >= 2 and all(
            len(c) == 5 and c[1].op == "." and c[3].op == "=>" and c[4].op.isdecimal()
            for c in clauses
        ):
            typename = clauses[0][0].op
            enum = re.search(r"\benum\s+" + re.escape(typename) + r"\s*\{([^{}]+)\}", src)
            if enum:
                tags = re.findall(r"\|\s*(\w+)", re.sub(r"//[^\n]*", "", enum[1]))
                values = {c[2].op: int(c[4].op) for c in clauses}
                if set(tags) == set(values) and len(tags) == len(clauses):
                    table = [values[t] for t in tags]
                    yield make("ordinal", body[1], table)
                    yield make("unique_index", body[1], table)
    if "high - low" in raw:
        for st in top:
            if len(st) != 3 or st[0].op != "while" or text(st[1].kids) != "low<high":
                continue
            arm = list(lines(st[2].kids))
            if arm and text(arm[0][:3]) == "letmid=" and "[mid]" in text(st[2].kids):
                yield make("midpoint", arm[0][0], expr(st[1].kids), rhs(arm[0]))
    if path == "OptionSupport.cj" and name == "UInt64ToHex":
        loop = next(st for st in top if st[0].op == "while")
        digit, step = lines(loop[2].kids)
        args["current"] = "UInt64"
        yield make("radix", loop[0], expr(loop[1].kids), expr(digit[3].kids), rhs(step))
    if path == "Position.cj" and name == "setCoordinates":
        st = top[0]
        args["bits"] = "UInt64"
        yield make("coordinates", st[0], expr(st[1].kids), rhs(next(lines(st[2].kids))))
    if path == "Position.cj" and name == "positionSignedInt32Bits":
        mod = re.search(r"POSITION_UINT32_MODULUS: Int64 = (\d+)", src)[1]
        mask = re.search(r"POSITION_UINT32_MASK: UInt64 = (0x\w+)u64", src)[1]
        args["remainder"] = "Int64"
        yield make(
            "remainder",
            top[0][0],
            rhs(top[0]),
            expr(top[1][1].kids),
            expr(top[1][2].kids[2:]),
            returned(top[2]),
            int(mod),
            int(mask, 16),
        )
    if path == "TokenStream.cj" and r["qualified"] == "SpanPoint.compact":
        guard = re.search(r"func fits\(fileID: UInt64\): Bool\s*\{\s*return ([^{}]+)\}", src)[1]
        args.update(line="Int64", column="Int64", file="UInt64", fileID="UInt64")
        yield make("span", top[0][0], expr(tokens(guard, 1)), returned(top[0]))
    if path == "FlatBufferRuntime.cj" and name == "CheckScalarBounds":
        if "throwIndexOutOfBoundsException" in text(top[0][2].kids):
            yield make("interval", top[0][0], ["!", expr(top[0][1].kids)])
    if path == "CjoReader.cj" and name == "IsInBounds":
        yield make("interval", top[0][0], returned(top[0]))
    if path in ("FlatBufferRuntime.cj", "CjoReader.cj") and re.fullmatch(
        "Read(Cjo)?U(16|32|64)Unchecked", name
    ):
        yield make("little_endian", top[0][0], returned(top[0]), int(r["signature"][-2:]), name)
    if path == "Unicode.cj" and name in ("IsDigit", "IsAlnum", "IsASCII", "IsLegalUnicode"):
        yield make("charset", top[0][0], returned(top[0]), name)
    if "UIntNative(" in raw:
        for ts, i, t in walk(body):
            if t.op == "UIntNative" and i + 1 < len(ts) and ts[i + 1].op == "(":
                arg = text(ts[i + 1].kids)
                if (
                    args.get(arg) == "Int64"
                    or arg.endswith(".size")
                    and re.fullmatch(r"\w+\.size", arg)
                ):
                    yield make("native_count", t, expr(ts[i : i + 2]))


def independent(s, c):
    k, line, args, x, *rest = c

    def read(v):
        return s.read(v, "i64")

    def proof(pre, bad, mut, change, desc):
        return pre, pre + [bad], pre + [mut], change, desc

    if k == "diagnostic":
        expected = [var("PluginDiagSeverity." + rest[0])] + [
            var(name) for name in ("message", "filePath", "line", "column", "hint")
        ]
        # Observe the constructor fields at the sink boundary.
        i = z.BitVec("member", 8)

        def field(values):
            from vcgen import resize

            out = z.BitVecVal(0, 64)
            for j, e in enumerate(values):
                out = z.If(i == j, resize(s.value(e), "u64"), out)
            return out

        actual = field(x)
        wanted = field(expected)
        swapped = field(x[:3] + [x[4], x[3]] + x[5:])
        return proof(
            [z.ULT(i, 6)],
            actual != wanted,
            swapped != wanted,
            "swap diagnostic line and column",
            "severity " + rest[0] + " and all diagnostic payload fields",
        )
    if k == "exception":
        failed = z.Bool("caught")
        ok = z.If(failed, s.pred(rest[0]), s.pred(x))
        mut = z.If(failed, z.Not(s.pred(rest[0])), s.pred(x))
        return proof(
            [],
            ok == failed,
            mut == failed,
            "invert catch return",
            "returns true iff plugin call completes normally (caught Exception returns false)",
        )
    if k == "slots":
        count = rest[0]
        slot = z.BitVec("slot", 32)

        def wrong(writes):
            hits = sum(z.If(slot == i, z.BitVecVal(1, 16), z.BitVecVal(0, 16)) for i in writes)
            expected = z.If(z.ULT(slot, count), z.BitVecVal(1, 16), z.BitVecVal(0, 16))
            return hits != expected if len(writes) == count else z.UGT(hits, expected)

        return proof(
            [],
            wrong(x),
            wrong([count] + x[1:]),
            "first slot to table length",
            f"slots 0..{count - 1} addressed "
            + ("exactly" if len(x) == count else "at most")
            + " once each",
        )
    if k == "unique_index":
        # Explicit, non-ordinal index tables also implement equality. Show
        # that the full set of cases can be decoded without any alias.
        tag = z.BitVec("tag", 16)

        def mismatch(vals):
            out = z.BitVecVal(-1, 64)
            for i, v in enumerate(vals):
                out = z.If(tag == i, z.BitVecVal(v, 64), out)
            decoded = z.BitVecVal(-1, 16)
            for i, v in enumerate(x):
                decoded = z.If(out == v, z.BitVecVal(i, 16), decoded)
            return decoded != tag

        return proof(
            [z.ULT(tag, len(x))],
            mismatch(x),
            mismatch([x[1]] + x[1:]),
            "duplicate first two codes",
            f"all {len(x)} explicit enum codes round trip",
        )
    if k == "ordinal":
        tag = z.BitVec("tag", 16)
        pre = [z.ULT(tag, len(x))]

        def dispatch(vals):
            out = z.BitVecVal(-1, 64)
            for i, v in enumerate(vals):
                out = z.If(tag == i, z.BitVecVal(v, 64), out)
            return out != z.ZeroExt(48, tag)

        return proof(
            pre,
            dispatch(x),
            dispatch([x[1]] + x[1:]),
            "case 0 returns case 1 value",
            f"all {len(x)} indices equal declaration ordinals",
        )
    if k == "midpoint":
        lo, hi = read("low"), read("high")
        mid = s.value(rest[0])

        def bad(v):
            return z.Or(v < lo, v >= hi, v + 1 <= lo, v + 1 > hi)

        return proof(
            [lo >= 0, s.pred(x)],
            bad(mid),
            bad(mid + 1),
            "mid + 1",
            "Int64 low <= mid < high and both updates progress",
        )
    if k == "radix":
        v = s.read("current", "u64")
        digit, step = rest
        r, q = s.value(digit), s.value(step)

        def bad(d, n):
            return z.Or(
                s.value(digit[2]) == 0,
                s.value(step[2]) == 0,
                z.UGE(d, 16),
                z.UGE(n, v),
                z.Concat(z.Extract(59, 0, n), z.Extract(3, 0, d)) != v,
                z.UGT(n, 2**60 - 1),
            )

        return proof(
            [s.pred(x)],
            bad(r, q),
            bad(s.value(["/", *digit[1:]]), q),
            "remainder to division",
            "UInt64 hex digit in range, exact quotient and decreasing loop",
        )
    if k == "remainder":
        cond, inc, out, mod, mask = rest
        s.env.update(
            POSITION_UINT32_MODULUS=z.BitVecVal(mod, 64), POSITION_UINT32_MASK=z.BitVecVal(mask, 64)
        )
        v = read("value")
        r = s.value(x)
        s.env["remainder"] = r
        g = s.pred(cond)

        def bad(adj):
            n = z.If(g, adj, r)
            s.env["remainder"] = n
            return z.Or(
                s.value(x[2]) == 0, n < 0, n > 0xFFFFFFFF, s.value(out) != z.Extract(31, 0, v)
            )

        delta = s.value(inc)
        return proof(
            [],
            bad(r + delta),
            bad(r - delta),
            "negative adjustment += to -=",
            "signed remainder normalization for Int64 and exact low 32 bits",
        )
    if k in ("coordinates", "span"):
        v = s.value(rest[0])
        if k == "coordinates":
            before = s.read("bits", "u64")
            expected = z.Concat(
                z.Extract(63, 62, before),
                z.Extract(19, 0, s.read("file", "u64")),
                z.Extract(21, 0, read("row")),
                z.Extract(19, 0, read("col")),
            )
            desc = "packed file, row, column and both status flags"
        else:
            expected = z.Concat(
                z.BitVecVal(0, 32), z.Extract(15, 0, read("line")), z.Extract(15, 0, read("column"))
            )
            desc = "lossless 16+16 bit compact span under fits"

        def shift(e):
            if e[0] == "<<":
                return [">>", *e[1:]]
            return [e[0], *[shift(a) if isinstance(a, list) else a for a in e[1:]]]

        changed = s.value(shift(rest[0]))
        return proof([s.pred(x)], v != expected, changed != expected, "reverse left shifts", desc)
    if k == "interval":
        p, w, n = read("pos"), read("width"), read("data.size")
        ok = z.And(p >= 0, w >= 0, z.SignExt(1, p) + z.SignExt(1, w) <= z.SignExt(1, n))

        def swap(e):
            if e[0] == "-":
                return ["+", *e[1:]]
            return [e[0], *[swap(a) if isinstance(a, list) else a for a in e[1:]]]

        return proof(
            [w >= 0] if x[0] == "!" else [],
            s.pred(x) != ok,
            s.pred(swap(x)) != ok,
            "size - width to size + width",
            "interval acceptance iff 65-bit end <= size for nonnegative width",
        )
    if k == "little_endian":
        width, name = rest
        unit = 8 if width < 64 else 32
        data = [z.BitVec("unit" + str(i), unit) for i in range(width // unit)]

        def replace(e):
            if e[0] == "var" and e[1].startswith("this["):
                key = e[1]
                s.env[key] = data[int(key.split("+")[1][:-1]) if "+" in key else 0]
            if e[0] == "call" and e[1] == "this." + name.replace("64", "32"):
                key = spelling(e)
                s.env[key] = data[1 if spelling(e[2]) == "(pos + 4)" else 0]
                return var(key)
            return [e[0], *[replace(a) if isinstance(a, list) else a for a in e[1:]]]

        val = replace(x)
        expected = z.Concat(*reversed(data))
        return proof(
            [],
            s.value(val) != expected,
            s.value(["&", *val[1:]]) != expected,
            "top OR to AND",
            f"UInt{width} little-endian concatenation from UInt{unit} units",
        )
    if k == "charset":
        name = rest[0]
        if name == "IsLegalUnicode":
            v = s.read("c", "u32")
            spec = z.And(z.ULT(v, 0x110000), z.Or(z.ULT(v, 0xD800), z.UGE(v, 0xE000)))
        elif name == "IsASCII":
            spec = z.Extract(31, 7, s.read("v", "u32")) == 0
        else:
            v = read("v")
            spec = z.ULT(v - 48, 10)
            if name == "IsAlnum":
                spec = z.Or(spec, z.ULT((v | 32) - 97, 26))
        return proof(
            [],
            s.pred(x) != spec,
            z.Not(s.pred(x)) != spec,
            "negate classifier",
            "exact membership in " + name[2:] + " domain",
        )
    if k == "native_count":
        checks = []
        mutants = []
        for bits in (32, 64):
            s.native = bits
            n = z.BitVec("count" + str(bits), 64)
            s.env[x[2][1]] = n
            fits = z.And(n >= 0, z.ULE(n, 2**bits - 1))
            checks.append(z.And(fits, z.ZeroExt(64 - bits, s.value(x)) != n))
            narrow = s.value(["cast", "UInt" + str(bits // 2), x[2]])
            mutants.append(z.And(fits, z.ZeroExt(64 - bits // 2, narrow) != n))
        return proof(
            [],
            z.Or(*checks),
            z.And(*mutants),
            "halve each native width",
            "exact UIntNative("
            + spelling(x[2])
            + ") for representable counts on both 32/64-bit targets",
        )
    raise ValueError(k)
