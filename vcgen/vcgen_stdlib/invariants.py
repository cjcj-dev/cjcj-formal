"""Source-linked domain contracts, independent of the mined path/transfer specs."""

import re
import z3 as z
from frontend import groups, statements, Parser, TYPES, spelling
from inventory import ROOT, PREFIX
from vcgen import Lower, resize, bits


def obligation(checker, description, pre, bad, mutant, change):
    if checker.query(pre) != z.sat:
        raise ValueError("empty precondition: " + description)
    if checker.query(pre, bad) != z.unsat:
        raise ValueError("failed law: " + description)
    if checker.query(pre, mutant) != z.sat:
        raise ValueError("surviving mutant: " + description)
    return description, change


def bv(k, n=64):
    return z.BitVecVal(k, n)


def v(k, n=64):
    return z.BitVec(k, n)


def constant(src, name):
    raw = re.search(r"\bconst\s+" + name + r"\s*:\s*\w+\s*=\s*(\w+)", src)[1]
    return int(re.sub(r"u\d+$", "", raw), 0)


def rhs(ts, name):
    for a in statements(ts):
        if "=" in a and name in a[: a.index("=")]:
            return a[a.index("=") + 1 :]
    raise ValueError("missing assignment " + name)


def branch(ts):
    j = ts.index("if")
    if ts[j + 1 : j + 5] != ["()", "{}", "else", "{}"]:
        raise ValueError("branch structure")
    return [ts[j + i].children for i in (1, 2, 4)]


def index_law(check, m, q):
    lower = Lower(64)
    idx = v("index")
    lower.env["index"] = idx
    size = v("size")
    if q.startswith("Array."):
        size = lower.spec(["fn:field:len", "i64", ["v:this", "v"]])
    elif q == "String.get":
        size = z.ZeroExt(32, v("length", 32))
    lower.env.update(length=size, mySize=size, size=size)
    fail = lower.spec(m["tests"][0])
    valid = z.And(idx >= 0, idx <= size if "Insert" in q else idx < size)
    return obligation(
        check,
        "signed index interval",
        size >= 0,
        fail == valid,
        z.Not(fail) == valid,
        "reverse rejection",
    )


def extra(check, src, rel, r, m):
    q = r["qualified"]
    file = rel.split("/std/")[-1]
    body = src[slice(*r["span"])]
    if file.startswith("overflow/") and m["kind"] == "return":
        operation = re.fullmatch(
            r"(checked|wrapping|throwing|carrying|saturating)(Add|Sub|Mul|Div|Mod|Inc|Dec|Neg)",
            r["name"],
        )
        if operation and q.split(".")[0] in TYPES:
            return arithmetic(check, r, m, operation.groups())
    l = Lower(64)
    if file in ("core/array.cj", "core/string.cj", "collection/array_list.cj") and m["kind"] == "if":
        if (
            q
            in (
                "Array.get",
                "Array.[]",
                "String.[]",
                "String.get",
                "ArrayList.get",
                "checkIndexInRange",
                "checkIndexInInsertRange",
                "ArrayList.checkRange",
                "ArrayList.checkRangeInsert",
            )
            and "index: Int64" in r["signature"]
        ):
            return index_law(check, m, q)
        if q == "Array.slice":
            length = l.spec(["fn:field:len", "i64", ["v:this", "v"]])
            a, b = v("start"), v("len")
            l.env.update(start=a, len=b)
            reject = l.spec(m["tests"][0])
            valid = z.And(a >= 0, b >= 0, z.ULE(z.ZeroExt(1, a) + z.ZeroExt(1, b), z.ZeroExt(1, length)))
            return obligation(
                check,
                "65-bit slice endpoint",
                length >= 0,
                reject == valid,
                z.Not(reject) == valid,
                "swap accept/throw",
            )
        if q == "String.[]" and "range:" in r["signature"]:
            # At the normalized endpoint checks, test both byte loads and their
            # short-circuit conditions. Byte inputs are arbitrary, even for empty strings.
            ts = groups(body, 1)
            checks = [
                ts[i + 1].children
                for i, t in enumerate(ts)
                if t == "if" and "arrayGetUnchecked" in spelling([ts[i + 1]])
            ]
            if len(checks) != 2:
                raise ValueError("UTF-8 endpoint guards")
            start, end, size = v("start"), v("end"), v("size")
            pre = z.And(start >= 0, start <= end, end <= size)
            bad = []
            neg = []
            for guard, name, x in zip(checks, ("start", "end"), (start, end)):
                p = Parser({name: "i64", "size": "i64"})
                ast = p.guard(guard)
                # Resolve the return type of the checked array load.
                load = ast[3][2][2]
                if ast[0] != "&&" or not load[0].startswith("fn:arrayGetUnchecked"):
                    raise ValueError("byte load")
                load[1] = ast[3][2][1] = ast[3][3][1] = ast[3][2][3][1] = "u8"
                l.env.update(start=start, end=end, size=size)
                byte = l.spec(load)
                expected = z.And(x != size, z.UGE(byte, 128), z.ULE(byte, 191))
                bad.extend([l.spec(ast) != expected, l.spec(ast[2]) != (x != size)])
                ast[3][2][3] = ["#5", "u8"]
                neg.append(l.spec(ast) != expected)
            return obligation(
                check,
                "UTF-8 continuation bytes and load guards",
                pre,
                z.Or(*bad),
                z.Or(*neg),
                "shift by 5",
            )
        if q == "flatMapCapacity":
            ts = groups(body, 1)
            p = Parser({"capacity": "i64", "growth": "i64", "needed": "i64", "grown": "i64"})
            c, d = v("capacity"), v("needed")
            l.env.update(capacity=c, needed=d)
            l.env["growth"] = l.spec(p.expr(rhs(ts, "growth")))
            l.env["grown"] = l.spec(p.expr(rhs(ts, "grown")))
            guard = l.spec(m["tests"][0])
            yes = l.spec(p.expr(ts[ts.index("if") + 2].children[1:]))
            args = branch(list(statements(ts))[-1])
            test, a, b = [l.spec(p.expr(part)) for part in args]
            no = z.If(test, a, b)
            wide = z.ZeroExt(1, c) + z.LShR(z.ZeroExt(1, c), 1) + 1
            # Unsigned ordering in the widened domain.
            expected = z.If(
                z.Or(z.UGT(wide, (1 << 63) - 1), z.ULT(wide, z.ZeroExt(1, d))), d, z.Extract(63, 0, wide)
            )
            return obligation(
                check,
                "growth with 65-bit overflow fallback",
                z.And(c >= 0, d > c),
                z.If(guard, yes, no) != expected,
                z.If(guard, no, yes) != expected,
                "swap overflow path",
            )
    if file == "collection/array_deque.cj" and q.split(".")[-1] in (
        "addFirst",
        "addLast",
        "removeFirst",
        "removeLast",
    ):
        dest, cur, capacity = {
            "addFirst": ("_head", "_head", "_data.size"),
            "addLast": ("newTail", "tail", "capacity"),
            "removeFirst": ("_head", "_head", "_data.size"),
            "removeLast": ("_tail", "_tail", "_data.size"),
        }[r["name"]]
        p = Parser({cur: "i64", "capacity": "i64"})
        test, yes, no = [p.expr(t) for t in branch(rhs(groups(body, 1), dest))]
        i = v(cur)
        l.env[cur] = i
        size = l.spec(p.expr(groups(capacity, 1), "i64"))
        cond, a, b = map(l.spec, (test, yes, no))
        pre = z.And(i >= 0, i < size, size >= 2)

        def wrong(x):
            return z.Or(
                x < 0,
                x >= size,
                z.Not(
                    z.Or(x == i + 1, z.And(x == 0, i == size - 1))
                    if r["name"] in ("addLast", "removeFirst")
                    else z.Or(x == i - 1, z.And(i == 0, x == size - 1))
                ),
            )

        return obligation(
            check,
            "circular successor/predecessor",
            pre,
            wrong(z.If(cond, a, b)),
            wrong(z.If(cond, b, a)),
            "swap wrap path",
        )
    if file == "collection/tree_map.cj" and q == "Node.searchEntry":
        ts = groups(body, 1)
        j = ts.index("while")
        loop = ts[j + 2].children
        p = Parser({"begin": "i64", "end": "i64", "mid": "i64"})
        mid = p.expr(rhs(loop, "mid"))
        a, b = v("begin"), v("end")
        l.env.update(begin=a, end=b)
        guard = l.spec(p.guard(ts[j + 1].children))
        if "entries[mid]" not in spelling(loop):
            raise ValueError("midpoint use")
        pre = z.And(a >= 0, a <= b, guard)

        def wrong(x):
            return z.Or(x < a, x >= b, x + 1 <= a, x + 1 > b)

        good = l.spec(mid)
        mid[3][3] = ["#0", "i64"]
        return obligation(
            check,
            "midpoint range and strict progress",
            pre,
            wrong(good),
            wrong(l.spec(mid)),
            "omit halving",
        )
    if file == "collection/hash_map.cj":
        if q == "HashMapTable.init" and "cap: Int64" in r["signature"]:
            ts = groups(body, 1)
            p = Parser({"cap": "i64", "nw": "i64", "HASHMAP_MIN_CAPACITY": "i64"})
            cap = v("cap")
            l.env.update(cap=cap, HASHMAP_MIN_CAPACITY=bv(constant(src, "HASHMAP_MIN_CAPACITY")))

            def ite(name):
                e = rhs(ts, name)
                return z.If(*(l.spec(p.expr(x)) for x in branch(e)))

            nw = l.env["nw"] = ite("nw")
            mask = ite("g2Mask")
            pre = z.And(cap >= 8, cap < constant(src, "HASHMAP_MAX_CAPACITY"), (cap & (cap - 1)) == 0)
            h = v("arbitrary_probe")

            def wrong(k):
                g = h & k
                return z.Or(g < 0, g + 1 >= nw, (g & 1) != 0, nw < 2, (nw & (nw - 1)) != 0)

            return obligation(
                check,
                "SwissTable aligned word pair in power-of-two table",
                pre,
                wrong(mask),
                wrong(mask + 1),
                "increase mask",
            )
        if q == "swarFirstLane":
            mask = v("lane_mask")
            l.env.update(mask=mask, SWAR_LANE_MUL=bv(constant(src, "SWAR_LANE_MUL")))
            ast = m["values"][0][1]
            lane = l.spec(ast)
            pre = z.And(mask != 0, mask & ~bv(constant(src, "SWAR_HIGH")) == 0)
            expected = bv(8)
            for i in reversed(range(8)):
                expected = z.If(mask & (128 << (8 * i)) != 0, bv(i), expected)
            return obligation(
                check,
                "lowest occupied high-bit lane 0..7",
                pre,
                lane != expected,
                lane + 1 != expected,
                "increment lane",
            )
    if file == "overflow/wrapping_op.cj" and r["name"] in ("wrappingShl", "wrappingShr"):
        return shifts(check, r, body)
    if file == "core/native/string_utf8.c" and q == "CJ_CORE_FromCharToUtf8":
        # C scalar classification versus the Unicode scalar ranges.
        defs = {k: int(d, 0) for k, d in re.findall(r"(?m)^#define (\w+) (\w+)", src)}
        values = [
            int(x) if x.startswith("-") else defs[x] for x in re.findall(r"return ([-\w]+);", body)
        ]
        c = v("scalar", 32)
        l.env.update({k: bv(x, 32) for k, x in defs.items()})
        l.env["c"] = c
        expected = z.If(
            z.Or(z.UGT(c, 0x10FFFF), z.And(z.UGE(c, 0xD800), z.ULE(c, 0xDFFF))),
            -1,
            z.If(z.ULT(c, 128), 1, z.If(z.ULT(c, 2048), 2, z.If(z.ULT(c, 65536), 3, 4))),
        )
        if len(m["tests"]) != 5 or len(values) != 6:
            raise ValueError("UTF-8 decision chain")

        def length(neg):
            length = values[-1]
            for i in reversed(range(5)):
                g = l.spec(m["tests"][i])
                length = z.If(z.Not(g) if neg and i == 0 else g, values[i], length)
            return length

        return obligation(
            check,
            "Unicode scalar length and surrogate rejection",
            z.BoolVal(True),
            length(False) != expected,
            length(True) != expected,
            "reverse surrogate branch",
        )
    if file == "checked_buffer.h" and q == "CJStdCopy":
        for n in (32, 64):
            l = Lower(n)
            dest, cap = v("dest", n), v("capacity", n)
            l.env.update(dest=dest, capacity=cap)
            reject = l.spec(m["tests"][0])
            valid = z.And(dest != 0, cap > 0, z.ULE(cap, (1 << 31) - 1))
            ans = obligation(
                check,
                "nonnull destination and positive i32 capacity",
                z.BoolVal(True),
                reject == valid,
                z.Not(reject) == valid,
                "invert first early return",
            )
        return ans
    if file == "core/duration.cj" and q == "toSecNsBase":
        # Divide the full UInt64 into base-10^9 digits. Use a widened
        # Euclidean quotient/remainder relation to avoid variable division.
        ts = groups(body, 1)
        base = constant(src, "DUR_BASE")
        p = Parser({"num": "u64", "DUR_BASE": "u64"})
        stages = [p.expr(rhs(ts, "res" + str(i))) for i in range(3)]
        num = v("num", 96)
        pre = [z.ULT(num, 1 << 64)]

        def euclid(x):
            q, r = v("q" + str(len(pre)), 96), v("r" + str(len(pre)), 96)
            pre.extend([z.ULT(q, 1 << 64), z.ULT(r, base), x == q * base + r])
            return q, r

        q0, r0 = euclid(num)
        q1, r1 = euclid(q0)

        def digit(e):
            if e[0] == "v:num":
                return num
            if e[0] not in ("/", "%") or e[3][0] != "v:DUR_BASE":
                raise ValueError("duration digit")
            x = digit(e[2])
            pair = (q0, r0) if x is num else (q1, r1) if x is q0 else None
            if not pair:
                raise ValueError("duration quotient")
            return pair[e[0] == "%"]

        low, mid, hi = map(digit, stages)

        def wrong(x):
            return z.Or(
                z.UGE(x, base), z.UGE(mid, base), z.UGE(hi, 1 << 32), x + base * (mid + base * hi) != num
            )

        return obligation(
            check,
            "base 1e9 division/remainder and UInt32 fit",
            z.And(*pre),
            wrong(low),
            wrong(q0),
            "mod to div",
        )
    if (
        file.endswith(("random_primitives.cj", "random_source.cj"))
        and r["name"] in ("nextIntNative", "nextUIntNative", "suggestIntNative", "suggestUIntNative")
        and m["kind"] == "return"
    ):
        expr = m["values"][0][1]
        if expr[0] == "cast" and expr[1] in ("in", "un") and expr[2][1] in ("i64", "u64"):
            for n in (32, 64):
                l = Lower(n)
                original = l.spec(expr[2])
                result = l.spec(expr)
                fits = (
                    z.And(original >= -(1 << (n - 1)), original <= (1 << (n - 1)) - 1)
                    if expr[1] == "in"
                    else z.ULE(original, (1 << n) - 1)
                )

                def wrong(x):
                    return resize(x, 64, expr[1] == "in") != original

                ans = obligation(
                    check,
                    "native cast roundtrip on representable inputs",
                    fits,
                    wrong(result),
                    wrong(result ^ 1),
                    "flip low bit",
                )
            return ans


def shifts(check, r, body):
    ty = TYPES[r["qualified"].split(".")[0]]
    ts = groups(body, 1)
    native = ty.endswith("n")
    config = (ROOT / PREFIX / "overflow/checked_op.cj").read_text()
    p = Parser({"this": ty, "y": "u64", "shiftMask": "u64", "nativeWidth": "u64"})
    for n in (32, 64) if native else (64,):
        w = bits(ty, n)
        l = Lower(n)
        x, y = v("x", w), v("y")
        l.env.update(this=x, y=y)
        if native:
            if "nativeShiftConfig()" not in spelling(ts):
                raise ValueError("native config")
            cfg = config.split("func nativeShiftConfig()", 1)[1].split("public interface", 1)[0]
            pairs = re.findall(r"\((NATIVE_\w+),\s*(NATIVE_\w+)\)", cfg)
            width, mask = pairs[int(w == 32)]
            l.env.update(nativeWidth=bv(constant(config, width)), shiftMask=bv(constant(config, mask)))
        if "if" in ts:
            j = ts.index("if")
            c = l.spec(p.guard(ts[j + 1].children))
            left = ts[j + 2].children
            right = ts[j + 4].children if ts[j + 3] == "else" else ts[j + 3 :]
            arms = [p.expr(a[int(a[0] == "return") :]) for a in (left, right)]
        else:
            c = z.BoolVal(True)
            arms = [p.expr(list(statements(ts))[-1])] * 2
        amount = z.If(c, *(l.spec(a[3]) for a in arms))
        actual = z.If(c, *(l.spec(a) for a in arms))
        k = resize(z.URem(y, bv(w)), w)
        expected = x << k if r["name"] == "wrappingShl" else (z.LShR(x, k) if ty[0] == "u" else x >> k)
        bad = z.Or(z.UGE(amount, w), actual != expected)
        mutant = [a[:3] + [["v:y", "u64"]] for a in arms]
        badmut = z.If(c, *(l.spec(a) for a in mutant)) != expected
        ans = obligation(
            check,
            "masked shift count and modulo-width value",
            z.BoolVal(True),
            bad,
            badmut,
            "remove count mask",
        )
    return ans


def arithmetic(check, r, m, parts):
    """API contract vs the parsed intrinsic application, for normal arithmetic.

    Intrinsic policy is assumed, not verified inside the compiler. For add/sub
    operations the implementation uses sign/carry bits, while the oracle uses
    a widened signed domain with explicit lower and upper bounds.
    """
    family, op = parts
    owner = r["qualified"].split(".")[0]
    t = TYPES[owner]
    signed = t.startswith("i")
    expr = m["values"][0][1]
    carry = family == "carrying"
    if carry:
        if expr[0] != "fn:tuple" or expr[2][0] != "not" or expr[2][2][0] != "fn:some":
            raise ValueError("expected (isNone, value)")
        sites = [("checked", expr[2][2][2]), ("wrapping", expr[3])]
    else:
        sites = [(family, expr)]
    for n in (32, 64) if t.endswith("n") else (64,):
        width = bits(t, n)
        l = Lower(n)
        x, y = v("receiver", width), v("operand", width)
        l.env.update(this=x, y=y)
        low = -(1 << (width - 1)) if signed else 0
        high = (1 << (width - int(signed))) - 1
        widen = z.SignExt if signed else z.ZeroExt
        a, b = widen(2, x), widen(2, y)
        pre = z.BoolVal(True)
        if op in ("Div", "Mod", "Mul"):
            # Exact laws on the nonnegative half-domain, including odd dividends.
            pre = z.And(y == 2, z.ULT(x, 1 << (width - 2)))
            ref = {"Div": z.LShR(a, 1), "Mod": a & 1, "Mul": a + a}[op]
        else:
            ref = {"Add": a + b, "Sub": a - b, "Neg": -a, "Inc": a + 1, "Dec": a - 1}[op]
        overflow = z.Or(ref < low, ref > high)
        residue = z.Extract(width - 1, 0, ref)
        if family == "saturating":
            expected = z.If(ref < low, bv(low, width), z.If(ref > high, bv(high, width), residue))
        else:
            expected = residue
        fixed_zero = family == "saturating" and not signed and op == "Neg"

        def mismatch(flip):
            bad = []
            for j, (policy, site) in enumerate(sites):
                expected_name = "fn:" + ("." if carry and policy == "checked" else "") + policy + op
                if not carry:
                    expected_name += "<" + owner + ">"
                if site[0].split("@")[0] != expected_name:
                    raise ValueError("unexpected intrinsic dispatch")
                args = [l.spec(arg) for arg in site[2:]]
                left = (
                    args[0] ^ 1
                    if flip
                    and j == len(sites) - 1
                    and not fixed_zero
                    and op not in ("Div", "Mul", "Mod")
                    else args[0]
                )
                right = args[1] if len(args) > 1 else bv(1, width)
                if op == "Neg":
                    left, right = bv(0, width), left
                if op in ("Div", "Mod", "Mul"):
                    result = {
                        "Div": left / right if signed else z.UDiv(left, right),
                        "Mod": z.SRem(left, right) if signed else z.URem(left, right),
                        "Mul": left * right,
                    }[op]
                    if flip and j == len(sites) - 1:
                        result = result ^ 1
                    # Incoming arguments must agree with the API even when
                    # different operands happen to give equal rounded results.
                    bad.extend([left != x, right != y, result != expected])
                    continue
                sub = op in ("Sub", "Dec", "Neg")
                result = left - right if sub else left + right
                if signed:
                    sign_changed = (left < 0) != (result < 0)
                    operand_diff = (left < 0) != (right < 0)
                    flag = z.And(sign_changed, operand_diff if sub else z.Not(operand_diff))
                    bound = z.If(left < 0, bv(low, width), bv(high, width))
                else:
                    flag = z.ULT(left, right) if sub else z.ULT(result, left)
                    bound = bv(low if sub else high, width)
                if policy in ("throwing", "checked"):
                    bad.extend([flag != overflow, z.And(z.Not(flag), result != expected)])
                elif policy == "saturating":
                    output = z.If(flag, bound, result)
                    bad.append((output ^ 1 if fixed_zero and flip else output) != expected)
                else:
                    bad.append(result != expected)
            return z.Or(*bad)

        desc = (
            "intrinsic operand and doubling/halving law"
            if op in ("Div", "Mod", "Mul")
            else "intrinsic policy vs widened " + op
        )
        # Saturating unsigned negation is identically zero, so use a
        # return-value mutant instead of perturbing its argument.
        mutant = (
            "toggle result bit 0"
            if fixed_zero or op in ("Div", "Mod", "Mul")
            else "toggle receiver bit 0"
        )
        ans = obligation(check, desc, pre, mismatch(False), mismatch(True), mutant)
    return ans
