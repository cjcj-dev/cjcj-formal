"""Lexer transitions over bytes, scalar values and byte offsets."""

import re
from z3 import (
    And,
    BitVecVal,
    BitVecs,
    Bool,
    BoolVal,
    Bools,
    Concat,
    Extract,
    If,
    Implies,
    Int,
    Ints,
    Not,
    Or,
    UGE,
    UGT,
    ULE,
    ULT,
    ZeroExt,
)
from core import check, condition, finding, one, path_for, pick, source, squash, unit, within

lex = unit("lex", "Lexer")
constants = {
    k: int(v, 0)
    for k, v in re.findall(r"public let (\w+): U?Int\d+ = (0x[\da-f]+|\d+)", source(path_for("lex", "Lexer")))
}
MAX = (1 << 63) - 1


def utf8():
    d = lex(
        "DecodeUTF8At",
        "index < 0 || index >= bytes.size",
        "first < BYTE_X_FLAG",
        "first < BYTE_2_FLAG",
        "first >= BYTE_5_FLAG",
        "first >= BYTE_4_FLAG",
        "first >= BYTE_3_FLAG",
        "ch >= BYTE_4_BASE && ch <= UTF8_4_MAX",
        "ch >= BYTE_3_BASE && legalScalar",
        "ch >= BYTE_2_BASE",
    )
    c = constants
    terms = re.findall(r"let ch = (.*?)\n\s*(?:return|let legalScalar)", d, re.S)
    expressions = {
        len(t): t for t in [re.findall(r"byte(\d) & (LOW_\d_BIT_MASK)\)(?: << (\d+))?", v) for v in terms]
    }
    b = BitVecs("b0 b1 b2 b3", 8)

    def decode(n, m=False):
        v = BitVecVal(0, 32)
        for i, mask, shift in expressions[n]:
            v |= (ZeroExt(24, b[int(i) - 1]) & (c[mask] - int(m and i == "2"))) << int(shift or 0)
        return v

    def valid(n, m=False):
        v = decode(n)
        lo = c[f"BYTE_{n}_FLAG"]
        hi = c[f"BYTE_{n + 1}_FLAG"]
        for i in range(2, n + 1):
            d.require(f"byte{i} >= UInt32(BYTE_2_FLAG) || byte{i} < UInt32(BYTE_X_FLAG)")
        tails = [And(UGE(x, c["BYTE_X_FLAG"]), ULT(x, c["BYTE_2_FLAG"])) for x in b[1:n]]
        bound = c[f"BYTE_{n}_BASE"]
        ok = UGE(v, 0 if m and n == 2 else bound)
        if n == 3:
            a, z = map(lambda s: int(s, 16), re.findall(r"ch (?:<=|>=) 0x(\w+?)u32", d))
            ok = And(ok, Or(ULE(v, a + int(m)), UGE(v, z)))
        if n == 4:
            ok = And(ok, ULE(v, c["UTF8_4_MAX"] + int(m)))
        return And(UGE(b[0], lo), ULT(b[0], hi), ok, *tails)

    for n in (2, 3, 4):
        payload = Concat(Extract(6 - n, 0, b[0]), *[Extract(5, 0, v) for v in b[1:n]])
        check(
            d,
            f"lex_utf{n}_payload",
            f"{n}-byte scalar preserves every payload bit",
            "clear tail payload bit",
            valid(n),
            lambda m: decode(n, m) == ZeroExt(32 - payload.size(), payload),
        )
        v = decode(n)
        canonical = And(
            UGE(v, [0, 0, 128, 2048, 65536][n]), ULE(v, 0x10FFFF), Or(ULT(v, 0xD800), UGT(v, 0xDFFF))
        )
        check(
            d,
            f"lex_utf{n}_scalar",
            f"{n}-byte acceptance excludes noncanonical scalars",
            ["", "", "allow overlong", "admit first surrogate", "extend Unicode range"][n],
            UGE(b[0], 0xC0),
            lambda m: Implies(valid(n, m), canonical),
        )
    i, size = Ints("cursor length")
    widths = d.nums(r"return \(Int64\(ch\), index \+ (\d)")
    guards = d.nums(r"if \(index \+ (\d) >= bytes.size")

    def safe(m):
        return And(
            *[
                Implies(And(valid(n), i + g < size), And(i + w > i, i + w <= size))
                for n, w, g in zip((4, 3, 2), widths, [guards[1] - int(m), guards[2], guards[0]])
            ]
        )

    check(
        d,
        "lex_decode_window",
        "successful decode strictly advances within input",
        "shorten four-byte lookahead",
        And(i >= 0, i < size, size <= MAX - 3),
        safe,
    )
    finding(
        "utf8_lookahead_width",
        And(size == MAX, i == size - 2, b[0] == 240, b[1] == 128, i + guards[0] < size, i + guards[1] > MAX),
        index=i,
        size=size,
        probe=i + guards[1],
    )
    r = lex(
        "ReadUTF8CharFromMultiBytes", "if (first >= BYTE_5_FLAG)", "CheckIllegalUTF8InStringLiteral(byte2)"
    )
    steps = r.nums(r"pNext \+= (\d)")
    # Edges in source order, with remaining-byte lower bound implied by earlier checks.
    edge = Int("edge")
    avail = [1, 1, 2, 2, 3, 3, 4, 4, 2, 3, 3, 2]
    check(
        r,
        "lex_multibyte_progress",
        "all success and error exits consume a nonempty available prefix",
        "stall on truncated lead",
        And(
            i >= 0,
            size <= MAX,
            within(edge, 0, len(steps) - 1),
            size - i >= pick(edge, dict(enumerate(avail))),
        ),
        lambda m: within(
            i + pick(edge, dict(enumerate([steps[0], 0 if m else steps[1], *steps[2:]]))), i + 1, size
        ),
    )
    a = lex(
        "ReadUTF8Char", "first == b'\\r' && getNextChar(1) == b'\\n'", "pNext++", "TryRegisterLineOffset()"
    )
    adj = lex("IsAdjacent", "first + 1 < bytes.size", "getByte(first + 1) == b'\\n'")
    two, onebyte = adj.nums(r"second - first == (\d)")
    pair = And(b[0] == 13, b[1] == 10)
    check(
        adj,
        "lex_crlf_adjacency",
        "ASCII scanner and adjacency agree even at final byte",
        "test CR alone",
        And(i >= 0, i < size, ULT(b[0], 128), Implies(i + 1 >= size, b[1] == 0)),
        lambda m: (
            If(pair, a.num(r"pNext \+= (\d)"), 1)
            == If(And(i + 1 < size, b[0] == 13 if m else pair), two, onebyte)
        ),
    )


def positions():
    reg = lex(
        "TryRegisterLineOffset",
        "terminateOffset = pNext",
        "terminateOffset > lineOffsetsFromBase",
        "lineOffsetsFromBase.add(terminateOffset)",
    )
    t, last, n = Ints("term last size")
    check(
        reg,
        "lex_offset_append",
        "revisiting a terminator cannot duplicate a line start",
        "append on equality",
        And(last >= 0, t >= 0, n >= last, t <= n),
        lambda m: Implies(t >= last if m else t > last, within(t, last + 1, n)),
    )
    b = lex(
        "lineIndexForOffset", "lo + (hi - lo) / 2", "lineOffsets[mid] <= offset", "hi = mid", "return lo - 1"
    )
    lo, hi, k = Ints("lo hi insertion")
    mid = lo + (hi - lo) / b.num(r"\(hi - lo\) / (\d)")
    step = b.num(r"lo = mid \+ (\d)")
    pre = And(lo >= 1, lo < hi, hi <= MAX, within(k, lo, hi))
    check(
        b,
        "lex_bisect_rank",
        "both branches shrink the binary search interval",
        "omit low increment",
        pre,
        lambda m: And(mid >= lo, mid < hi, If(mid < k, hi - mid - (0 if m else step), mid - lo) < hi - lo),
    )
    check(
        b,
        "lex_bisect_partition",
        "upper bound survives either midpoint decision",
        "skip candidate on right",
        pre,
        lambda m: If(mid < k, within(k, mid + step + int(m), hi), within(k, lo, mid)),
    )
    hint = Int("hint")
    b.require("hint >= 0 && hint < size - 1", "hint >= size - 2 || lineOffsets[hint + 2] > offset")
    check(
        b,
        "lex_hint_bounds",
        "short circuit proves both hint probes safe for arbitrary Int64",
        "relax second probe",
        And(within(hint, -MAX - 1, MAX), within(n, 0, MAX)),
        lambda m: Implies(
            And(hint >= 0, hint < n - 1), And(hint + 1 < n, Implies(hint < n - 2 + int(m), hint + 2 < n))
        ),
    )
    x, y, p, q, base = Ints("x y second third columnBase")
    bounds = And(0 < p, p < q, q < n, n + base <= MAX, base >= 1, within(x, 0, n - 1), within(y, 0, n - 1))

    def lookup(v, m=False):
        slow = If(v < p, 0, If(v < q, 1, 2))
        return If(
            And(hint >= 0, hint < 2, If(hint == 0, 0, p) <= v),
            If(If(hint == 0, p, q) > v - int(m), hint, If(Or(hint >= 1, q > v), hint + 1, slow)),
            slow,
        )

    b.require("lineOffsets[hint] <= offset", "lineOffsets[hint + 1] > offset", "return hint + 1")
    check(
        b,
        "lex_hint_equivalence",
        "hint and upper-bound search agree on three lines",
        "treat next line start as previous",
        bounds,
        lambda m: lookup(x, m) == If(x >= q, 2, If(x >= p, 1, 0)),
    )
    pos = lex(
        "GetPos",
        "loc == 0",
        "columnBase + offset - lineOffsetsFromBase[loc]",
        "posBase.line + loc",
        "loc--",
        "offset--",
    )

    def start(i):
        return If(i == 0, 0, If(i == 1, p, q))

    def col(v, m=False):
        l = lookup(v)
        return If(l == 0, base, 1) + v - (0 if m else start(l))

    check(
        pos,
        "lex_position_inverse",
        "byte columns invert to in-file offsets on three lines",
        "omit line offset",
        bounds,
        lambda m: col(x, m) + start(lookup(x)) - If(lookup(x) == 0, base, 1) == x,
    )
    check(
        pos,
        "lex_position_injective",
        "distinct in-file offsets have distinct line and column pairs",
        "freeze reported line at base",
        And(bounds, x != y),
        lambda m: Or(And(not m, lookup(x) != lookup(y)), col(x) != col(y)),
    )
    line, off = Ints("eofLine eofOffset")
    cr, lf = BitVecs("penultimate lastByte", 8)
    eof = And(n > 0, x == n, line != 0)
    actualLine = If(And(eof, lf == 10), line - 1, line)
    actualOffset = If(And(eof, x >= 2, cr == 13, lf == 10), x - 1, x)
    finding(
        "crlf_alias",
        And(n == 2, x == n, line == 1, cr == 13, lf == 10, actualLine == 0, actualOffset + 1 == (n - 1) + 1),
        length=n,
        lf=n - 1,
        eof=n,
        column=actualOffset + 1,
    )
    finding(
        "line_sum",
        And(base == MAX, line == 1, base + line > MAX),
        base=base,
        lineIndex=line,
        reported=base + line,
    )
    finding(
        "column_intermediate",
        And(n == 3, x == 2, p == 3, base == MAX, x < p, x + base > MAX),
        offset=x,
        firstColumn=base,
        intermediate=x + base,
    )


def raw():
    r = lex(
        "ScanMultiLineRawString",
        "currentChar == quoteChar && getNextChar(0) == b'#'",
        "tmp < bytes.size && bytes[tmp] == b'#' && count > 0u32",
        "count--",
        "tmp++",
        "if (count == 0u32)",
        "ConsumeNChar(delimiterNum)",
        "var delimiterNum: UInt32",
        "delimiterNum++",
    )
    d, t, c, n, beg, end, run = Ints("delimiter tmp count size begin close run")
    pre = And(within(d, 1, 2**32 - 1), within(c, 1, d), t >= 0, t < n, n <= MAX)
    check(
        r,
        "lex_raw_loop",
        "hash scan preserves endpoint and decreases unsigned rank",
        "increment probe twice",
        pre,
        lambda m: And(t + 1 + int(m) + c - 1 == t + c, c - 1 >= 0, c - 1 < c, t + 1 + int(m) <= n),
    )
    match = Bool("sameQuote")

    def closes(m):
        left = If(d <= run, 0, d - run)
        return And(match, run > 0, left <= int(m))

    check(
        r,
        "lex_raw_closure",
        "quote plus sufficient hash run is necessary and sufficient",
        "accept one missing hash",
        And(d > 0, run >= 0),
        lambda m: closes(m) == And(match, run >= d),
    )
    r.require("input[pStart + Int64(delimiterNum) + 1..pCurrent - Int64(delimiterNum)]")
    check(
        r,
        "lex_raw_payload",
        "matching close yields exact half-open body including empty",
        "retain closing quote",
        And(d >= 1, beg >= 0, end >= beg + d + 1, end + d < n, n <= MAX),
        lambda m: And(end + d - d + int(m) == end, beg + d + 1 <= end + d - d + int(m)),
    )
    consume = lex("ConsumeNChar", "while (count < n)", "ReadUTF8Char()", "count++")
    check(
        consume,
        "lex_raw_consume",
        "consuming known hash bytes cannot pass closing run or wrap",
        "use inclusive loop",
        And(within(c, 0, d), d <= 2**32 - 1, d <= run),
        lambda m: Implies(c <= d if m else c < d, And(c + 1 <= run, c + 1 <= 2**32 - 1)),
    )
    finding(
        "raw_counter_width",
        And(d == 2**32 - 1, n == d + 1, n <= MAX, d + 1 > 2**32 - 1),
        hashes=n,
        before=d,
        nextCount=d + 1,
    )


def numbers():
    s = lex("ScanNumberIntegerPart", "prefix != b'd' && currentChar == Int64(b'_') && success")
    groups = re.findall(
        r"currentChar == Int64\(b'(.)'\) \|\| currentChar == Int64\(b'(.)'\).*?base = (\w+_BASE)\s+prefix = b'(.)'",
        s,
        re.S,
    )
    a, d = Ints("prefix digit")
    table = {ord(k): constants[base] for x, y, base, p in groups for k in (x, y)}
    name = {ord(k): ord(p) for x, y, base, p in groups for k in (x, y)}
    base = pick(a, table, 10)
    lower = lex("lowerByte", "value >= b'A' && value <= b'Z'")

    def fold(x, m=False):
        return If(within(x, 65, 90), x + lower.num(r"value \+ (\d+)u8") - int(m), x)

    check(
        s,
        "lex_radix_dispatch",
        "mixed-case zero prefixes select canonical radix and prefix",
        "route octal to decimal",
        one(a, table),
        lambda m: And(
            pick(a, {**table, 79: 10 if m else table[79]}) == pick(fold(a), {120: 16, 98: 2, 111: 8}),
            pick(a, name) == fold(a),
        ),
    )
    digits = lex(
        "ProcessDigits",
        "base <= DEC_BASE && currentChar >= Int64(b'0') + base && success",
        "DiagUnexpectedDigit(base, reasonPoint)",
    )
    check(
        digits,
        "lex_digit_boundary",
        "decimal glyph accepted exactly below selected radix",
        "allow digit equal to radix",
        And(within(a, 0, 127), within(d, 48, 57)),
        lambda m: Not(And(base <= constants["DEC_BASE"], d >= 48 + base + int(m))) == (d - 48 < base),
    )
    exp = lex(
        "ProcessNumberExponentPart",
        "exp == b'e' || exp == b'p'",
        "prefix != b'd' && prefix != b'x'",
        "exp == b'e' && prefix == b'x'",
        "exp == b'p' && prefix == b'd'",
    )
    e = fold(d)
    prefix = pick(a, name, 100)
    guard = squash(exp).split("if (success && ")[1].split(") {")[0]

    def exp_bad(m):
        return condition(
            guard,
            {
                "prefix != b'd'": prefix != 100,
                "prefix != b'x'": prefix != 120,
                "exp == b'e'": e == 101,
                "prefix == b'x'": prefix == 120,
                "exp == b'p'": e == 112,
                "prefix == b'd'": prefix == 100,
                "prefix != b'b'": prefix != 98,
            },
            ("prefix != b'x'", "prefix != b'x' && prefix != b'b'") if m else None,
        )

    check(
        exp,
        "lex_exponent_matrix",
        "exactly decimal e and hexadecimal p pass exponent guard",
        "permit binary exponents",
        And(within(a, 0, 127), one(d, [69, 101, 80, 112])),
        lambda m: Not(exp_bad(m)) == Or(And(base == 10, e == 101), And(base == 16, e == 112)),
    )
    check(
        lower,
        "lex_exponent_case",
        "ASCII folding preserves both exponent equivalence classes",
        "shift uppercase by 31",
        within(d, 0, 255),
        lambda m: And(*[(fold(d, m) == v) == one(d, [v, v - 32]) for v in (101, 112)]),
    )
    x = lex(
        "ProcessXdigit",
        "base != HEX_BASE && (currentChar == Int64(b'e') || currentChar == Int64(b'E'))",
        "return (hasDigit, false)",
    )
    check(
        x,
        "lex_hex_e_partition",
        "e is consumed as a hex digit and left for decimal exponent",
        "stop before uppercase E in hex",
        And(one(base, [10, 16]), one(d, [69, 101])),
        lambda m: Not(Or(base != constants["HEX_BASE"], And(m, d == 69))) == (prefix == 120),
    )
    scan = lex(
        "ScanNumberExponentPart",
        "currentChar == Int64(b'-')",
        "currentChar == Int64(b'_') && success",
        "ProcessDigits(DEC_BASE",
        "!expHasDigit && success",
    )
    sign, sep, has = Bools("minus leadingUnderscore digitPresent")
    check(
        scan,
        "lex_exponent_digits",
        "a minus cannot substitute for decimal exponent digits",
        "count minus as digit",
        BoolVal(True),
        lambda m: Not(Or(sep, Not(Or(has, And(m, sign))))) == And(Not(sep), has),
    )


def prove():
    utf8()
    streaming()
    positions()
    raw()
    numbers()


def streaming():
    consume = lex(
        "ReadUTF8Char",
        "pCurrent = pNext",
        "pNext >= bytes.size",
        "first < BYTE_2_FLAG",
        "ReadUTF8CharFromMultiBytes(first)",
    )
    mult = lex(
        "ReadUTF8CharFromMultiBytes", "first >= BYTE_5_FLAG", "first >= BYTE_4_FLAG", "first >= BYTE_3_FLAG"
    )
    reject = lex("CheckIllegalUTF8InStringLiteral")
    advances = mult.nums(r"pNext \+= (\d)")
    b, c, d, e = BitVecs("first second third fourth", 8)

    def bad(x, m=False):
        cond = squash(reject).split("if (")[1].split(") {")[0]
        return condition(
            cond,
            {
                "byte >= UInt32(BYTE_2_FLAG)": UGE(x, constants["BYTE_2_FLAG"]),
                "byte < UInt32(BYTE_X_FLAG)": ULT(x, constants["BYTE_X_FLAG"]),
            },
            ("||", "&&") if m else None,
        )

    remaining = Int("available")

    # Branches for a valid leading-byte class; scalar validity affects diagnosis, not byte progress.
    def delta(m=False):
        four = If(
            Or(remaining == 2, bad(d, m)),
            advances[3],
            If(Or(remaining == 3, bad(e, m)), advances[5], advances[7]),
        )
        three = If(Or(remaining == 2, bad(d, m)), advances[8], advances[10])
        return If(
            Or(UGE(b, constants["BYTE_5_FLAG"]), remaining == 1, bad(c, m)),
            advances[0],
            If(
                UGE(b, constants["BYTE_4_FLAG"]),
                four,
                If(UGE(b, constants["BYTE_3_FLAG"]), three, advances[-1]),
            ),
        )

    pre = And(remaining >= 1, UGE(b, 192), ULT(b, 248))
    check(
        reject,
        "lex_resync_boundary",
        "invalid second byte is preserved for the next token and any valid continuation consumed",
        "conjoin illegal continuation ranges",
        And(pre, remaining > 1),
        lambda m: (delta(m) == 1) == (Extract(7, 6, c) != 2),
    )
    check(
        consume,
        "lex_rune_progress",
        "streaming read consumes no more than the present source prefix on every branch",
        "treat any CR as a complete pair",
        remaining >= 1,
        lambda m: within(
            If(
                ULT(b, 192),
                If(And(b == 13, Or(m, And(remaining > 1, c == 10))), consume.num(r"pNext \+= (\d)"), 1),
                delta(),
            ),
            1,
            remaining,
        ),
    )
    skip = lex(
        "LookAheadViewsSkipNL",
        "let cached = i < lookAheadCache.size",
        "if (!cached) { lookAheadCache.add(id) }",
        "if (cached || kind != TokenKind.COMMENT) { i++ }",
    )
    i, n = Ints("cursor cacheSize")
    comment = Bool("isComment")
    cached = i < n
    check(
        skip,
        "lex_lookahead_cache",
        "lookahead preserves cache frontier without a hole after skipped or appended tokens",
        "advance after uncached comment",
        And(0 <= i, i <= n),
        lambda m: i + If(Or(m, cached, Not(comment)), 1, 0) <= n + If(And(Not(cached), Not(comment)), 1, 0),
    )
    reset = lex(
        "Reset",
        "lineOffsetsFromBase.remove(resetLineCount..lineOffsetsFromBase.size)",
        "while (comments.size > resetCommentsSize)",
        "comments.remove(at: comments.size - 1)",
    )
    lex("SetResetPoint", "resetLineCount = lineOffsetsFromBase.size", "resetCommentsSize = comments.size")
    lines, comments, ls, cs = Ints("lines comments lineSnapshot commentSnapshot")
    check(
        reset,
        "lex_checkpoint_extents",
        "append-only line and comment buffers contract to saved sizes after speculation",
        "retain one speculative comment",
        And(lines >= ls, ls >= 1, comments >= cs, cs >= 0),
        lambda m: And(
            lines - (lines - ls) == ls, comments - If(comments > cs, comments - cs - int(m), 0) == cs
        ),
    )
