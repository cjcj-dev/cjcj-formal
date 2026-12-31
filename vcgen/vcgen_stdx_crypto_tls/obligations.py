"""Domain properties separate from the frozen regression contracts.

Match token trees or their lossless (modulo trivia) rendering, binding actual
operators, operands and constants. Shape changes are fatal on replay.
"""

import re
import operator
from functools import lru_cache
from pathlib import Path

import z3 as z

from inventory import ROOT
from syntax import render, statements, walk, words
from vcgen import VC, compare, number


def bind(pattern, text):
    m = re.fullmatch(pattern, text)
    if not m:
        raise ValueError(("unexpected source shape", pattern, text[:300]))
    return m.groups()


@lru_cache(None)
def constants(rel):
    text = (ROOT / rel).read_text()
    return {k: number(v) for k, v in re.findall(r"(?m)^const (\w+)(?:: \w+)? = (-?\w+)\s*$", text)}


def law(bad, change, summary, mutant, domain=(), live=()):
    return VC(list(domain), bad, change, list(live), summary, mutant)


def swar(body, const):
    # Reconstruct the actual wrapping word expression from nested token groups.
    word, safe = z.BitVec("word", 64), z.Bool("htmlSafe")
    yes, no = bind(r"let amps=if\(htmlSafe\)\{(\w+)\}else\{(\w+)\}", render(next(statements(body))))
    env = dict(
        const, word=word, amps=z.If(safe, z.BitVecVal(const[yes], 64), z.BitVecVal(const[no], 64))
    )
    (guard,) = [
        block[i + 1].parts
        for block in walk(body)
        for i, node in enumerate(block)
        if node.word == "if" and render(block[i + 2].parts) == "break"
    ]

    def compile_bv(ns, mutate):
        w = words(ns)
        for op in ("!=", "==", "|", "^", "&", "+", "-"):
            if op in w:
                k = len(w) - 1 - w[::-1].index(op)
                a, b = compile_bv(ns[:k], mutate), compile_bv(ns[k + 1 :], mutate)
                return {
                    "!=": operator.ne,
                    "==": operator.eq,
                    "|": operator.or_,
                    "^": operator.xor,
                    "&": operator.and_,
                    "+": operator.add,
                    "-": operator.sub,
                }[op](a, b)
        if w[0] == "!":
            return ~compile_bv(ns[1:], mutate)
        if len(ns) != 1:
            raise ValueError(w)
        if w == ["()"]:
            return compile_bv(ns[0].parts, mutate)
        if w == ["SWAR_HIGHS"] and mutate:
            return env[w[0]] & ~0x80
        return env[w[0]] if w[0] in env else int(w[0])

    def dirty(b):
        return z.Or(z.ULT(b, 32), b == 127, b == 34, b == 92, z.And(safe, b == 38))

    needs_escape = z.Or(*[dirty(z.Extract(i + 7, i, word)) for i in range(0, 64, 8)])

    # Extra flags are allowed. The scalar table handles any false positives.
    def miss(m):
        return z.And(needs_escape, z.Not(compile_bv(guard, m)))

    return law(
        miss(False),
        miss(True),
        "SWAR never skips a word requiring JSON escaping",
        "clear low lane in SWAR_HIGHS",
        live=[needs_escape, z.Not(compile_bv(guard, False))],
    )


def tape(t, name, const):
    h = z.BitVec("head", 64)
    if name == "tapeKind":
        shift, mask = map(number, bind(r"\(head>>(\d+)\)&(\w+)", t))
        want = z.ZeroExt(60, z.Extract(35, 32, h))
        return law(
            (z.LShR(h, shift) & mask) != want,
            (z.LShR(h, shift - 1) & mask) != want,
            "tape kind is bits 35..32",
            "decrease tag shift",
        )
    if name == "tapeOffset":
        (key,) = bind(r"Int64\(head&(\w+)\)", t)
        want = z.ZeroExt(32, z.Extract(31, 0, h))
        return law(
            h & const[key] != want,
            h & (const[key] ^ 1) != want,
            "tape byte offset is unsigned low word",
            "toggle offset mask bit zero",
        )
    scale, extra = bind(r"tape.nodes\[at\*(\d+)(?:\+(\d+))?\]", t)
    i, n = z.BitVecs("at node_count", 64)

    def bad(k):
        j = i * k + int(extra or 0)
        return z.Or(j < 0, j >= 2 * n, j >> 1 != i, j & 1 != int(name.endswith("payload")))

    return law(
        bad(int(scale)),
        bad(int(scale) - 1),
        "valid node maps to correct in-bounds tape lane",
        "decrement node stride",
        [i >= 0, i < n, n <= 2**62 - 1],
        [i == 1],
    )


def network_word(t, width):
    terms = t.removeprefix("return").split("+")
    fields = [bind(r"(?:\()?UInt" + str(width) + r"\(([a-d])\)(?:<<(\d+)\))?", s) for s in terms]
    params = {c: z.BitVec(c, 8) for c in "abcd"[: width // 8]}
    expected = z.Concat(*params.values())

    def pack(delta):
        return sum(
            z.ZeroExt(width - 8, params[c]) << (int(k or 0) + (delta if not i else 0))
            for i, (c, k) in enumerate(fields)
        )

    return law(
        pack(0) != expected,
        pack(-1) != expected,
        f"network byte order UInt{width} equals concatenation",
        "decrement leading shift",
    )


def flags(t, masks):
    bit = dict(headerEnd=2, streamEnd=0, padded=3, hasPriority=5, ack=0)
    assignments = [bind(r"this\.(\w+)=\(this.flags&(\w+)\)==(\w+)", x) for x in t.split()]
    f = z.BitVec("flags", 8)

    def bad(delta):
        return z.Or(
            *[
                ((f & (masks[a] ^ (delta if not i else 0))) == masks[b])
                != (z.Extract(bit[dst], bit[dst], f) == 1)
                for i, (dst, a, b) in enumerate(assignments)
            ]
        )

    return law(
        bad(0),
        bad(1),
        "HTTP/2 decoded flag fields equal wire bits",
        "toggle bit zero of first field mask",
    )


def span(t):
    op, limit, args = bind(r"if\(end-start([><=]+)(\w+)\)\{return None\}return FieldSpan\((.*)\)", t)
    names = ["colon", "beg", "last", "end"]
    start, *xs = z.BitVecs("start colon beg last end", 64)
    vals = dict(zip(names, xs, strict=True))
    fields = [bind(r"UInt(\d+)\((\w+)-start\)", x) for x in args.split(",")[:-1]]
    if len(fields) != 4:
        raise ValueError(t)

    def bad(maximum):
        reject = compare(op, xs[-1] - start, maximum)
        wrong = [
            z.ZeroExt(64 - int(w), z.Extract(int(w) - 1, 0, vals[a] - start)) != v - start
            for (w, a), v in zip(fields, xs, strict=True)
        ]
        return z.Or(reject != (xs[-1] - start >= 65536), z.And(z.Not(reject), z.Or(*wrong)))

    dom = [start >= 0] + [a <= b for a, b in zip([start] + xs[:-1], xs, strict=True)]
    return law(
        bad(number(limit)),
        bad(number(limit) + 1),
        "ordered HTTP offsets round-trip iff 16-bit span fits",
        "raise accepted span by one",
        dom,
        [xs[-1] - start == k for k in (65535, 65536)],
    )


def url_mask(t):
    zero, low, ix, high, shift, iy = map(
        int,
        bind(
            r"if\(c==(\d+)\)\{return false\}if\(c<(\d+)\)\{return\(\(1<<c\)&maskTuple\[(\d)\]\)!=0\}"
            r"if\(c<=(\d+)\)\{return\(\(1<<\(c-(\d+)\)\)&maskTuple\[(\d)\]\)!=0\}return false",
            t,
        ),
    )
    x = z.BitVec("byte", 8)
    c = z.ZeroExt(56, x)
    m = z.BitVecs("low high", 64)
    want = z.And(x != 0, z.Extract(0, 0, z.LShR(z.Concat(m[1], m[0]), z.ZeroExt(120, x))) == 1)

    def member(k):
        return z.And(
            c != zero,
            z.If(c < low, ((1 << c) & m[ix]) != 0, z.And(c <= high, ((1 << (c - k)) & m[iy]) != 0)),
        )

    return law(
        member(shift) != want,
        member(shift - 1) != want,
        "two URL masks implement 128-bit membership excluding NUL",
        "decrement upper-bank bias",
    )


def route(t):
    # Values are handler identities. A lookup of an unchanged canonical path
    # must agree with the direct lookup in the same stable map.
    direct, op, second, a, b = bind(
        r"if\(let Some\(handler\)<-map.get\((\w+)\)\)\{return handler\}"
        r"let distribute=canonicalPath\(path\)if\(distribute(==|!=)path\)\{return NotFoundHandler\(\)\}"
        r"return match\(map.get\((\w+)\)\)\{case Some\(handler\)=>(handler|NotFoundHandler\(\))"
        r" *case None=>(handler|NotFoundHandler\(\))\}",
        t,
    )
    same = z.Bool("path_is_canonical")
    hit, fallback = z.Bools("direct_hit canonical_hit")
    left, right, missing = z.BitVecs("raw_handler canonical_handler not_found", 64)
    data = {"path": (hit, left), "distribute": (fallback, right)}
    h, v = data[direct]
    f, w = data[second]
    ret = {"handler": w, "NotFoundHandler()": missing}
    expected = z.If(hit, left, z.If(fallback, right, missing))

    def bad(skip):
        return z.If(h, v, z.If(skip, missing, z.If(f, ret[a], ret[b]))) != expected

    guard = same if op == "==" else z.Not(same)
    return law(
        bad(guard),
        bad(z.Not(guard)),
        "route prefers direct hit, then canonical hit, else not found",
        "invert canonical path test",
        [z.Implies(same, z.And(hit == fallback, left == right))],
        [hit, z.And(z.Not(hit), fallback), z.And(z.Not(hit), z.Not(fallback))],
    )


def publish(body):
    (block,) = [
        b[i + 2]
        for b in walk(body)
        for i, n in enumerate(b)
        if n.word == "synchronized" and render(b[i + 1].parts) == "mtx"
    ]
    order = [render(x) for x in statements(block.parts)]

    def bad(events):
        outcome, old = z.BitVecs("outcome pending", 64)
        ready, result = z.BoolVal(False), old
        errors = []
        for event in events:
            if event == "this.result=outcome":
                result = outcome
            elif event == "isReady.store(true)":
                ready = z.BoolVal(True)
                errors.append(result != outcome)
            elif event == "cond.notifyAll()":
                errors.extend([z.Not(ready), result != outcome])
            else:
                raise ValueError(event)
        return z.Or(*errors, z.Not(ready), result != outcome)

    if sorted(order) != sorted(["this.result=outcome", "isReady.store(true)", "cond.notifyAll()"]):
        raise ValueError(order)
    return law(
        bad(order),
        bad([order[1], order[0], order[2]]),
        "future publishes result before ready and notification under mtx",
        "exchange first two stores",
    )


def special(rel, row, body):
    """Selected library laws take precedence over general regression VCs."""
    file = Path(rel).name
    q, name = row["qualified"], row["name"]

    def sibling(file):
        return constants(str(Path(rel).with_name(file)))

    if file == "json_deserializable.cj" and re.fullmatch(r"U?Int(8|16|32)\.fromJson", q):
        return narrowing(render(body), q, constants(rel))
    if file == "hex_string.cj" and name == "decodeHexBytes":
        return hex_step(render(body))
    if file == "hex_string.cj" and name == "encode":
        shift, mask = re.search(
            r"digits\[Int64\(b>>(\d+)\)\]chs\[index\+1\]=digits\[Int64\(b&(\w+)\)\]", render(body)
        ).groups()
        x = z.BitVec("byte", 8)

        def bad(k):
            hi, lo = z.LShR(x, k), x & number(mask)
            return z.Or(z.UGE(hi, 16), z.UGE(lo, 16), hi * 16 + lo != x)

        return law(
            bad(int(shift)),
            bad(int(shift) - 1),
            "hex digit indices fit and reconstruct byte",
            "decrement high shift",
        )
    if file == "write_buffer.cj" and name == "cleanWordsEnd":
        return swar(body, constants(rel))
    if file == "json_tape.cj" and q in (
        "tapeKind",
        "tapeOffset",
        "JsonTapeValue.head",
        "JsonTapeValue.payload",
    ):
        return tape(render(body), q, constants(rel))
    if file == "actor_future.cj" and q == "ActorFuture.execute":
        return publish(body)
    if file == "http_distributor.cj" and q == "DirectDistributor.distribute":
        return route(render(body))
    if file == "http_header.cj" and q == "FieldSpan.of":
        return span(render(body))
    if file == "frame.cj" and name == "parseFlag":
        return flags(render(body), sibling("utils2_0.cj"))
    if file == "utils2_0.cj" and name in ("convertUInt32", "convertUInt16"):
        return network_word(render(body), int(name[-2:]))
    if file == "utils2_0.cj" and name == "isPushStream":
        divisor, rem = map(int, bind(r"return id%(\d+)==(\d+)", render(body)))
        x = z.BitVec("id", 32)
        want = z.Extract(0, 0, x) == 0
        return law(
            (z.URem(x, divisor) == rem) != want,
            (z.URem(x, divisor) != rem) != want,
            "HTTP push stream parity",
            "invert remainder comparison",
        )
    if file == "url_util.cj" and name == "isByteInSet":
        return url_mask(render(body))
    if file == "native.cj" and name in ("isHighSurrogate", "isLowSurrogate"):
        lo, hi = map(number, bind(r"return num>=(\w+)&&num<=(\w+)", render(body)))
        x = z.BitVec("num", 32)
        prefix = z.Extract(31, 10, x) == (54 if name == "isHighSurrogate" else 55)
        return law(
            z.And(z.UGE(x, lo), z.ULE(x, hi)) != prefix,
            z.And(z.UGE(x, lo), z.ULT(x, hi)) != prefix,
            "UTF-16 surrogate range equals ten-bit payload class",
            "make upper endpoint exclusive",
        )
    if file == "json_serializable.cj" and re.fullmatch(r"U?Int(8|16|32)\.toJson", q):
        signed, width = bind(r"(U?)Int(\d+)\(this\).toJson\(w\)", render(body))
        bits = int(re.search(r"\d+", q)[0])
        x = z.BitVec("this", bits)
        ext = z.SignExt if not signed else z.ZeroExt
        wide = ext(int(width) - bits, x)

        # Compare sign and value via extensions to a common signed 65-bit sort.
        def mismatch(v):
            result = ext(65 - v.size(), v)
            return result != (z.ZeroExt if q.startswith("U") else z.SignExt)(65 - bits, x)

        return law(
            mismatch(wide),
            mismatch(wide ^ 1),
            "JSON widening preserves integer value",
            "toggle low bit before delegation",
        )
    if file == "tar_reader.cj" and name == "calculateDataBlockPadding":
        names = bind(r"return\((\w+)-\(size%(\w+)\)\)%(\w+)", render(body))
        a, b, c = [sibling("tar_header_buffer.cj")[k] for k in names]
        x = z.BitVec("size", 64)

        def bad(k):
            p = z.URem(k - z.URem(x, b), c)
            return z.Or(z.UGE(p, 512), (x + p) & 511 != 0)

        return law(
            bad(a),
            bad(a - 1),
            "minimal tar padding to a 512-byte block",
            "decrement block minuend",
            [x >= 0],
            [x == 512, x == 1],
        )
    if file == "hpack_quick_huffman.cj" and name == "bytesSize":
        bias, shift = map(int, bind(r"return\(bitsLen\+(\d+)\)>>(\d+)", render(body)))
        x = z.BitVec("bitsLen", 64)

        def bad(k):
            extra = (((x + k) >> shift) << 3) - x
            return z.UGT(extra, 7)

        return law(
            bad(bias),
            bad(bias - 1),
            "byte allocation leaves zero to seven padding bits",
            "reduce rounding bias",
            [x >= 0, x <= 2**63 - 1 - bias],
        )
    if file == "hpack_quick_huffman.cj" and name == "codeMSB":
        (mask,) = bind(r"return CODES\[Int64\(sym\)\]&(\w+)", render(body))
        x = z.BitVec("entry", 64)
        want = z.Concat(z.Extract(63, 32, x), z.BitVecVal(0, 32))
        return law(
            x & number(mask) != want,
            x & (number(mask) ^ 1) != want,
            "code preserves upper half and clears length bits",
            "change mask low bit",
        )
    if q in ("AttributeInfo.appendAttrs", "Value.appendAttributesFrom"):
        lhs, op, rhs = bind(r"([\w.]+)([|&])=([\w.]+)", render(body))
        a, b = z.BitVecs(lhs + " " + rhs, 64)

        def bad(v):
            return z.Or(v & a != a, v & b != b, v & ~a & ~b != 0)

        return law(
            bad(a | b if op == "|" else a & b),
            bad(a & b),
            "CHIR attribute union retains both inputs and adds no flags",
            "replace union with intersection",
        )
    if q in ("Function.generateBlockGroupId", "Function.generateBlockId", "Function.generateLocalId"):
        field, op = bind(r"let tmp=(\w+) \1(\+\+|--)return tmp", render(body))
        x = z.BitVec(field, 64)
        y = x + (1 if op == "++" else -1)

        def bad(new):
            return z.Or(z.ULE(new, x), new - x != 1)

        return law(
            bad(y),
            bad(x - 1),
            "CHIR fresh ID is successor of returned ID",
            "decrement stored counter",
            [x != -1],
        )
    if q in ("BufferedReader.remainingData", "BytesIOStream.remainCapacity"):
        left, op, right = bind(r"get\(\)\{(?:return )?([\w.]+)([+-])([\w.]+)\}", render(body))
        end, used = z.BitVecs(left + " " + right, 64)

        def bad(rem):
            return z.Or(rem < 0, rem > end, rem + used != end)

        return law(
            bad(end - used if op == "-" else end + used),
            bad(end + used),
            "remaining length nonnegative and conserves total",
            "replace subtraction by addition",
            [used >= 0, used <= end],
        )

    if q == "functionHasBody" and file == "contract_macro.cj":
        op, zero, fallback = bind(
            r"try\{owner.block.toTokens\(\).size(!=|==)(\d+)\}catch\(_:ASTException\)\{(false|true)\}",
            render(body),
        )
        x, caught = z.BitVec("tokens", 64), z.Bool("ast_exception")
        expected = z.And(z.Not(caught), x > 0)

        def bad(default):
            return z.If(caught, z.BoolVal(default), compare(op, x, int(zero))) != expected

        return law(
            bad(fallback == "true"),
            bad(fallback != "true"),
            "body iff positive token count without ASTException",
            "negate catch result",
            [x >= 0],
            [caught, expected],
        )
    if q == "ConcurrentRing.size":
        lock, field = bind(r"get\(\)\{synchronized\((\w+)\)\{(\w+)\}\}", render(body))
        old, current = z.BitVecs("before_lock count", 64)
        during = z.BitVec(field, 64)
        held = z.Bool("held_" + lock)
        return law(
            z.If(held, during, old) != current,
            z.If(z.Not(held), during, old) != current,
            "size samples count under lock",
            "invert lock-state selection",
            [held, old >= 0, current >= 0],
            [old != current],
        )
    if q == "HttpTimeoutWheel.nowMillis":
        (key,) = bind(r"nowNanos\(\)/(\w+)", render(body))
        (scale,) = re.search(
            r"private const " + key + r": UInt64 = (\w+)", (ROOT / rel).read_text()
        ).groups()
        ticks = z.BitVec("nanoseconds", 64)

        # Unit conversion is exact at the first millisecond boundary.
        def bad(d):
            return (z.UDiv(ticks, d) == 0) != z.ULT(ticks, 1000000)

        return law(
            bad(number(scale)),
            bad(number(scale) + 1),
            "submillisecond inputs and only those map to zero",
            "raise divisor by one",
        )
    if q in (
        "FuncCallContext.setArg",
        "FuncCallContext.setInstTypeArg",
        "Native.setMode",
        "decodeTapeString",
        "Server.increaseConnId",
        "JsonStateStack.pop",
        "HttpTimeoutWheel.growSlots",
        "FlatbufferNodeTranslator.moveCursorColumn",
        "QuickHuffman.addChar",
        "QuickHuffman.addEOS",
    ):
        return more_laws(q, render(body))


def narrowing(t, q, table):
    reader, upper_op, upper_cast, limit, lower_op, low, dst, width = bind(
        r"let\(res,overflow\)=r.read(U?Int)\(\)if\(overflow\|\|res(>=?)(U?Int64)\((\w+)\)"
        r'(?:\|\|res(<=?)Int64\((\w+)\))?\)\{throw OverflowException\(".*"\)\}'
        r"return (U?Int)(\d+)\(res\)",
        t,
    )
    n = int(width)
    x, overflow = z.BitVec("decoded", 64), z.Bool("overflow")
    unsigned = reader == "UInt"
    if dst != reader or upper_cast != reader + "64" or q != dst + width + ".fromJson":
        raise ValueError(t)
    wide = (z.ZeroExt if unsigned else z.SignExt)(64 - n, z.Extract(n - 1, 0, x))
    want = z.Or(overflow, x != wide)

    def reject(op):
        tests = [overflow, compare(op, x, table[limit], unsigned)]
        if low:
            tests.append(compare(lower_op, x, table[low]))
        return z.Or(*tests)

    return law(
        reject(upper_op) != want,
        reject(">=") != want,
        f"JSON {dst}{n} rejects iff overflow or lossy narrowing",
        "reject upper endpoint",
        live=[want, z.Not(want)],
    )


def hex_step(t):
    # One iteration of the unrolled four-pair fast path.
    predicate, cutoff, stores, step, advance = re.search(
        r"if\(\(([d0-7|]+)\)>=(\w+)\)\{break\}(out\[outIdx.*?)(?: outIdx\+=)(\d+) i\+=(\d+)", t
    ).groups()
    values = {f"d{i}": z.BitVec(f"d{i}", 8) for i in range(8)}
    mask = z.BitVecVal(0, 8)
    for d in predicate.split("|"):
        mask |= values[d]
    reject = z.UGE(mask, number(cutoff))
    invalid = z.Or(*[z.UGE(v, 16) for v in values.values()])
    fields = [bind(r"out\[outIdx(?:\+(\d+))?\]=\((d\d)<<(\d+)\)\|(d\d)", x) for x in stores.split()]
    if len(fields) != 4 or step != "4" or advance != "8":
        raise ValueError(t)

    def bad(delta):
        errors = []
        for offset, a, shift, b in fields:
            j = 2 * int(offset or 0)
            result = (values[a] << (int(shift) + delta)) | values[b]
            want = z.Concat(*[z.Extract(3, 0, values[f"d{k}"]) for k in (j, j + 1)])
            errors.append(result != want)
        return z.Or(reject != invalid, z.And(z.Not(reject), z.Or(*errors)))

    return law(
        bad(0),
        bad(-1),
        "hex fast path rejects non-nibbles and packs four exact pairs",
        "decrement nibble shifts",
        live=[reject, z.Not(reject)],
    )


def more_laws(q, t):
    if q in ("FuncCallContext.setArg", "FuncCallContext.setInstTypeArg"):
        array, idx, val = bind(r"(\w+)\[(\w+)\]=(\w+)", t)
        i, n, j = z.BitVecs("index length probe", 64)
        data = z.Function(array, z.BitVecSort(64), z.BitVecSort(64))
        x = z.BitVec(val, 64)

        def bad(k):
            after = z.If(j == k, x, data(j))
            return z.Or(z.And(i == j, after != x), z.And(i != j, after != data(j)))

        if (idx, val) != ("index", "arg"):
            raise ValueError(t)
        return law(
            bad(i),
            bad(i + 1),
            "indexed store updates exactly the selected entry",
            "increment write index",
            [i >= 0, i < n, j >= 0, j < n],
            [i == j, i != j],
        )
    if q == "Native.setMode" and t.startswith("const"):
        mask, op = bind(
            r"const CAN_WRITE_MASK:Int32=(0o\d+) FileInfo\(path\).setWritable\(\(mode&CAN_WRITE_MASK\)(!=|==)0\)",
            t,
        )
        x = z.BitVec("mode", 32)
        want = z.Extract(7, 7, x) == 1

        def test(m):
            return compare(op, x & m, 0) != want

        return law(
            test(int(mask, 8)),
            test(int(mask, 8) >> 1),
            "Windows tar write permission reflects owner write bit",
            "shift permission mask",
        )
    if q == "decodeTapeString":
        sign, step = bind(
            r"parser.offset=start([+-])(\d+) parser.strCache.clear\(\)return parseJsonRawString\(parser\)",
            t,
        )
        x = z.BitVec("start", 64)

        def bad(y):
            return z.Or(y < 0, y + 1 != x)

        return law(
            bad(x + int(sign + step)),
            bad(x + int(step)),
            "tape string cursor backs up to opening quote",
            "add offset instead of subtracting",
            [x >= 1],
        )
    if q in ("Server.increaseConnId", "JsonStateStack.pop"):
        field, op = bind(r"(\w+)(\+\+|--)", t)
        x = z.BitVec(field, 64)
        dy = 1 if op == "++" else -1
        if q.startswith("Server"):

            def bad(y):
                return z.If(x == -1, y != 0, z.Or(z.ULE(y, x), y - x != 1))

            return law(
                bad(x + dy),
                bad(x - dy),
                "wrapping connection counter advances including at UInt64.Max",
                "reverse increment",
                live=[x == -1, x == 0],
            )

        def bad(y):
            return z.Or(y < 1, y >= x, y + 1 != x)

        return law(
            bad(x + dy),
            bad(x - dy),
            "pop removes one level and preserves sentinel at depth >= 2",
            "reverse decrement",
            [x >= 2],
        )
    if q == "HttpTimeoutWheel.growSlots":
        (k,) = re.match(r"let oldSize=callbacks.size let newSize=oldSize<<(\d+) ", t).groups()
        x = z.BitVec("oldSize", 64)

        def bad(shift):
            y = x << shift
            return z.Or(y <= x, y - x != x)

        return law(
            bad(int(k)),
            bad(int(k) - 1),
            "slot capacity doubles on representable positive sizes",
            "decrease shift",
            [x > 0, x < 2**62],
        )
    if q == "FlatbufferNodeTranslator.moveCursorColumn":
        x = z.BitVec("column", 32)
        if t.startswith("("):
            sign, width = bind(
                r"\(cursorLine,cursorColumn\)=\(pos.line,pos.column([+-])Int(\d+)\(offset\)\)", t
            )
            d = z.BitVec("offset", 64)
            inc = z.Extract(int(width) - 1, 0, d)
        else:
            (sign,) = bind(r"cursorColumn([+-])=col", t)
            inc = z.BitVec("col", 32)
            d = z.SignExt(32, inc)
        expected = z.SignExt(32, x) + d

        def bad(y):
            return z.SignExt(32, y) != expected

        return law(
            bad(x + inc if sign == "+" else x - inc),
            bad(x - inc),
            "cursor advance agrees with 64-bit sum",
            "reverse column advance",
            [x >= 0, d >= 0, d <= 2**31 - 1, expected <= 2**31 - 1],
        )
    if q in ("QuickHuffman.addChar", "QuickHuffman.addEOS"):
        (width,) = re.search(
            r"let codeMSB=codeLSB<<\((\d+)-bitsLen\)addLeaf\(root,sym,codeMSB,bitsLen\)", t
        ).groups()
        x, n = z.BitVecs("codeLSB bitsLen", 64)

        def bad(k):
            msb = x << (k - n)
            return z.Or(z.LShR(msb, 64 - n) != x, z.Extract(31, 0, msb) != 0)

        return law(
            bad(int(width)),
            bad(int(width) - 1),
            "Huffman code of 1..32 bits left-aligns without loss",
            "decrease alignment width",
            [n >= 1, n <= 32, z.LShR(x, n) == 0],
            [x != 0],
        )
