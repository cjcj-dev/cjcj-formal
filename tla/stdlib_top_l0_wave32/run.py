#!/usr/bin/env python3
"""Wave 32. Replay selected stdlib contracts and deliberate model mutations."""
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

import z3
from z3 import And, Bool, Bools, If, Implies, Int, Ints, Not, Or, Sum

ROOT = Path(os.environ.get("STDLIB_ROOT") or Path(__file__).resolve().parents[3] / "cangjie-runtime")
MANIFEST = Path(__file__).with_name("anchors.json")
RECEIPT = "531c7dcee8ac9c70df1d4a91c065c9526484905a6ab91ca457f96eb36cdeeef6"
rows, bodies, results, support = {}, {}, {}, {}
findings = []


def load_sources():
    data = MANIFEST.read_bytes()
    if hashlib.sha256(data).hexdigest() != RECEIPT:
        raise ValueError("Anchor inventory changed. Reconcile ranks and proofs before replay.")
    files = {}
    for row in json.loads(data)["anchors"]:
        rank, path = row["rank"], row["file"]
        if path not in files:
            raw = (ROOT / path).read_bytes()
            files[path] = hashlib.sha256(raw).hexdigest(), raw.decode("utf-8-sig").splitlines()
        digest, lines = files[path]
        start = row["line"] - 1
        if digest != row["sha256"] or lines[start].strip() != row["signature"]:
            raise ValueError(f"source drift at {path}:{start+1}")
        rows[rank] = row
        bodies[rank] = "\n".join(lines[start:row["end_line"]])
    for row in json.loads(data)["support"]:
        raw = (ROOT / row["file"]).read_bytes()
        if hashlib.sha256(raw).hexdigest() != row["sha256"]:
            raise ValueError(f"source drift in {row['file']}")
        support[Path(row["file"]).name] = raw.decode("utf-8-sig")
    print(f"Checked {len(rows)} declarations in {len(files)} files and {len(support)} support files under {ROOT}")


def solve(name, expected, *clauses):
    solver = z3.Solver()
    solver.set(timeout=5000)
    solver.add(*clauses)
    status = solver.check()
    if status != expected:
        detail = solver.reason_unknown() if status == z3.unknown else (
            solver.model() if status == z3.sat else "infeasible")
        raise RuntimeError(f"{name}: expected {expected}, got {status} {detail}")
    if status == z3.sat:
        model = solver.model()
        return " ".join(f"{d.name()}={model[d]}" for d in sorted(model, key=str))


def verify(rank, domain, contract, actual, mutation, change):
    """Use the same assumptions and postcondition on both sides of each pair."""
    name = rows[rank]["model"]
    if rank in results:
        raise ValueError(f"duplicate model {name}")
    solve(name + " domain", z3.sat, domain)
    solve(name + " theorem", z3.unsat, domain, Not(contract(actual)))
    witness = solve(name + " mutant", z3.sat, domain, Not(contract(mutation)))
    results[rank] = (change, witness)


def finding(rank, title, *constraints):
    witness = solve(rows[rank]["model"] + " " + title, z3.sat, *constraints)
    findings.append((rank, title, witness))


def bit(b):
    return If(b, 1, 0)


def maximum(x, y):
    return If(x > y, x, y)


def between(x, lo, hi):
    return And(x >= lo, x <= hi)


def lookup(key, pairs, default=-1):
    for k, v in reversed(list(pairs)):
        default = If(key == k, v, default)
    return default


def maps():
    # One full-hash candidate after the user equality callback. 'fresh' can
    # differ from 'old' even without a structural change (value replacement).
    eq, changed = Bools("equal modified")
    old, fresh, new = Ints("snapshot fresh new")
    hit, restart, scan = 1, 2, 3

    def read(v):
        action, value = v
        return And((action == hit) == eq, (action == restart) == And(Not(eq), changed),
                   Implies(eq, value == If(changed, old, fresh)))

    action = If(eq, hit, If(changed, restart, scan))
    verify(1, True, read, (action, If(Not(changed), fresh, old)),
           (action, fresh), "reload a structurally invalidated slot")

    def replace(v):
        act, prior = v
        return And((act == restart) == changed, (act == hit) == And(eq, Not(changed)),
                   Implies(act == hit, prior == fresh))

    write = If(eq, If(changed, restart, hit), If(changed, restart, scan))
    verify(11, True, replace, (write, fresh), (write, old), "return pre-callback value")
    empty = Bool("empty_lane")
    miss = 4
    verify(26, True, lambda a: And((a == hit) == eq,
           (a == restart) == And(Not(eq), changed),
           (a == miss) == And(Not(eq), Not(changed), empty)),
           If(eq, hit, If(changed, restart, If(empty, miss, scan))),
           If(eq, hit, If(empty, miss, If(changed, restart, scan))),
           "stop at an empty lane before restarting")

    # Local overloads. Terminal probe with spare growth and no rehash.
    count, threshold, version, tomb, free = Ints("count threshold version tomb free")
    found = Bool("found")
    domain = And(count >= 0, count < threshold, tomb >= -1, free >= 0,
                 Implies(tomb >= 0, tomb != free), Implies(found, count > 0))
    target = If(tomb >= 0, tomb, free)
    for rank, overwrite in [(4, True), (5, False)]:
        def step(on_hit, slot):
            return (If(found, count, count + 1), If(found, version, version + 1),
                    If(found, on_hit, new), If(found, -1, slot), found, old)

        def post(result):
            size, mod, value, inserted, some, prior = result
            return And(size - count == bit(Not(found)), mod - version == size - count,
                       some == found, Implies(some, prior == old),
                       value == If(And(found, not overwrite), old, new),
                       Implies(found, inserted == -1),
                       Implies(Not(found), inserted == If(tomb == -1, free, tomb)))

        verify(rank, domain, post, step(new if overwrite else old, target),
               step(new, free) if overwrite else step(new, target),
               "ignore first tombstone" if overwrite else "overwrite an existing value")


def numbers():
    # Represent a discarded binary tail by its distance from the midpoint.
    # Nearest means minimum distance, with the even quotient winning ties.
    q, half, rem = Ints("quotient half remainder")
    def nearest(delta):
        return lambda n: And(Or(n == q, n == q + 1),
                             Implies(n == q, delta <= 0), Implies(n > q, delta >= 0),
                             Implies(delta == 0, n % 2 == 0))

    odd = q % 2 != 0
    verify(2, And(q >= 0, half >= 4, between(rem, 0, 2*half - 1)), nearest(rem - half),
           q + bit(Or(rem > half, And(rem == half, odd))), q + bit(rem >= half),
           "round all midpoint ties up")
    low = Int("low_word")
    unit = 1 << 64
    up = Or(rem > half, And(rem == half, Or(low != 0, odd)))
    verify(8, And(between(q, 0, 7), Or(half == 1, half == 2, half == 4),
                  between(rem, 0, 2*half - 1), between(low, 0, unit - 1)),
           nearest((rem - half)*unit + low), q + bit(up),
           q + bit(Or(rem > half, And(rem == half, odd))), "discard sticky low word")

    width, digits, precision, flag = Ints("width digits precision flag")
    negative, prefixed = Bools("negative has_radix")
    plus, zero, minus, sharp = (flag == i for i in range(1, 5))
    sign = bit(Or(negative, plus))
    extra = sign + 2*bit(And(sharp, prefixed))
    pre = And(width >= 0, between(digits, 1, 64), precision >= -1, between(flag, 0, 4))
    def integer_layout(pad):
        count = maximum(If(And(zero, precision == -1), pad, precision), digits)
        size = maximum(width, count + extra)
        pos = If(minus, 0, size - count - extra) + extra + (count - digits)
        return size, pos, count - digits

    def fits(layout):
        size, pos, zeros = layout
        return And(zeros >= 0, pos >= extra + zeros, pos + digits <= size,
                   size == maximum(width, extra + maximum(digits, precision)),
                   Implies(Not(minus), pos + digits == size),
                   Implies(And(zero, precision < 0), pos == extra + zeros))

    verify(6, pre, fits, integer_layout(width - extra), integer_layout(width),
           "include sign twice in zero padding")
    # fmtFloat clears the sign request when the converted magnitude
    # already includes a leading minus.
    size, first = Ints("size first_byte")
    has_minus = And(size > 0, first == 45)
    verify(31, And(size >= 0, between(first, 0, 255), precision >= -1),
           lambda v: And(bit(v[0]) + bit(has_minus) == bit(Or(negative, has_minus)),
                         v[1] == If(precision < 0, 6, precision)),
           (If(And(negative, size > 0, first == 45), False, negative),
            If(precision == -1, 6, precision)),
           (negative, If(precision == -1, 6, precision)), "request a second minus")

    def fixed(whole):
        length = whole + 1 + precision
        zeros = If(zero, maximum(0, width - length - bit(negative)), 0)
        body = sign + zeros + length
        spaces = maximum(0, width - body)
        start = If(minus, 0, spaces) + sign + zeros
        return body + spaces, start, start + whole

    def dot_position(layout):
        total, start, dot = layout
        return And(start >= sign, dot - start >= 1, dot + precision < total,
                   dot - start + precision >= digits,
                   total == maximum(width, sign + 1 + maximum(digits, precision + 1)))

    verify(37, And(pre, precision > 0, digits <= 20), dot_position,
           fixed(If(digits > precision, digits - precision, 1)),
           fixed(maximum(0, digits - precision)), "omit the leading zero before the point")

    # Binary lifting finds the leading set bit, including magnitude 2^63.
    x = z3.BitVec("abs_exp", 64)
    def leading(shifts):
        mask, tmp = z3.BitVecVal(1, 64), x
        for shift in shifts:
            take = z3.UGE(tmp, 1 << shift)
            mask = If(take, mask << shift, mask)
            tmp = If(take, z3.LShR(tmp, shift), tmp)
        return mask

    verify(12, And(x != 0, z3.ULE(x, 1 << 63)),
           lambda m: And(m != 0, m & (m - 1) == 0, z3.ULE(m, x), z3.ULT(x - m, m)),
           leading([32, 16, 8, 4, 2, 1]), leading([32, 16, 8, 4, 2]),
           "omit the last leading-bit refinement")

    # Abstract multiplication as addition of powers for finite nonzero
    # bases. C signed division truncates toward zero, including INT_MIN/2.
    y = Int("exponent")
    for rank, bits in [(17, 64), (18, 32)]:
        limit = 1 << (bits - 1)
        h = If(y < 0, -((-y) / 2), y / 2)
        adjustment = If(y % 2 == 0, 0, If(y > 0, 1, -1))
        verify(rank, And(between(y, -limit, limit - 1), y != 0),
               lambda pair: And(z3.Abs(pair[0]) < z3.Abs(y), 2*pair[0] + pair[1] == y),
               (h, adjustment), (h, y % 2) if bits == 64 else (y / 2, adjustment),
               "multiply on negative odd exponent" if bits == 64 else "floor signed division")


def ast():
    i, length = Ints("index length")
    has_key, var, expr = Bools("has_keyword var initializer")
    keyword = If(has_key, If(var, 2, 1), 0)
    verify(7, between(i, 0, length - 1),
           lambda v: And(v[0] == bit(has_key) + bit(And(has_key, var)),
                         v[1] == (i + 1 < length), v[2] == expr),
           (keyword, i != length - 1, expr), (keyword, i != length, expr),
           "append a comma to the last ordinary parameter")

    # 0 = parse failure, 1 = macro, 2 = bare constructor, 3 = parameter list.
    decl, base, node, macro, bare, func, body, params = Bools(
        "decl base node macro bare func body params")
    common = And(decl, base, node)
    complete = And(func, body, params)
    def constructor(required):
        return If(Not(common), 0, If(macro, 1, If(bare, 2, If(required, 3, 0))))

    verify(13, Not(And(macro, bare)),
           lambda k: And((k != 0) == And(common, Or(macro, bare, complete)),
                         (k == 3) == And(common, Not(macro), Not(bare), complete),
                         (k == 1) == And(common, macro)),
           constructor(complete), constructor(And(func, body)), "skip parameter list check")

    # Extract all operator arms, including the token pair and its location.
    operators = ("NOT ADD SUB EXP MUL DIV MOD LT LE GT BITAND BITOR BITXOR "
                 "LSHIFT EQUAL NOTEQ RSHIFT GE LSQUARE LPAREN").split()
    codes = {op: j for j, op in enumerate(operators + ["RSQUARE", "RPAREN"])}
    arms = re.findall(r"case (\w+) => (.*?)(?=\s+case |\s+\})", bodies[14], re.S)
    outputs = {}
    for op, arm in arms:
        if op == "_":
            continue
        tokens = re.findall(r"TokenKind\.(\w+)", arm)
        outputs[codes[op]] = (codes[tokens[0]], codes[tokens[1]] if len(tokens) > 1 else -1,
                              int("pos.column + 1" in arm))
    k = Int("operator")
    actual = tuple(lookup(k, [(j, v[c]) for j, v in outputs.items()]) for c in range(3))
    verify(14, between(k, 0, 19),
           lambda v: And(v[0] == k, v[1] == If(k < 18, -1, k + 2), v[2] == bit(k >= 18)),
           actual, (*actual[:2], 0), "give both delimiters the same column")

    # Scanner step after classifying the current rune or skip helper.
    # 0 plain, 1 open, 2 close, 3 string/block, 4 line comment,
    # 5 newline, 6 unsupported raw delimiter.
    kind, depth, end = Ints("kind depth helper_end")
    allow = Bool("allow_newline")
    skipped = Or(kind == 3, kind == 4)
    fail = Or(kind == 6, And(kind == 3, end < 0),
              And(Not(allow), Or(kind == 4, kind == 5)))
    domain = And(depth > 0, between(kind, 0, 6), between(i, 0, length - 1),
                 Or(between(end, i + 1, length), And(end == -1, kind == 3)))
    def hole(close):
        return (If(fail, -1, If(skipped, end, i+1)),
                If(kind == 1, depth+1, If(kind == 2, close, depth)))

    def step(v):
        cursor, d = v
        return And((cursor == -1) == fail, d == depth + bit(kind == 1) - bit(kind == 2),
                   Implies(Not(fail), And(between(cursor, i+1, length),
                           (d == 0) == And(depth == 1, kind == 2),
                           Implies(skipped, cursor == end))))

    verify(15, domain, step, hole(depth-1), hole(0), "close every nesting level at once")

    # ThisParam after the dummy receiver parse has succeeded.
    trivia, comma, same_kind, same_value = Bools("trivia comma same_kind same_value")
    def receiver(equal):
        return If(trivia, i, If(And(i == length, comma), i,
                  If(Or(i >= length, Not(equal)), -1, i+1)))

    match = And(same_kind, same_value, i < length)
    verify(16, And(length > 0, between(i, 0, length), Implies(Or(comma, trivia), Not(same_kind))),
           lambda j: And((j >= 0) == Or(trivia, And(i == length, comma), match),
                         (j > i) == match, j <= length),
           receiver(And(same_kind, same_value)), receiver(same_kind),
           "accept a changed token spelling")

    # Resolver calls on a function declaration in passes two and three.
    remaining1, remaining2, static, init_token, ident, spelled = Bools(
        "after_first after_second static init_token identifier spelled_init")
    init = Or(init_token, And(ident, spelled))
    def visits(third):
        return If(remaining1, bit(Or(static, init)) + If(remaining2, bit(third), 0), 0)

    verify(20, Not(And(init_token, ident)),
           lambda n: And((n >= 1) == And(remaining1, Or(static, init)),
                         (n == 2) == And(remaining1, remaining2, init)),
           visits(init), visits(Or(static, init)), "revisit ordinary static methods in pass three")

    param, visible = Bools("param visible")
    def dispatch(first):
        return If(first, 1, If(param, 2, 3)), If(first, visible, And(param, visible))

    verify(34, True, lambda v: And((v[0] == 1) == decl, (v[0] == 2) == And(param, Not(decl)),
                                  v[1] == And(visible, Or(decl, param))),
           dispatch(decl), dispatch(And(decl, Not(param))), "let parameter override declaration")

    # '<', '>', ',' after a nonempty identifier. v0.0.9 has no arrow skip, so the
    # theorem excludes "->" and the finding below shows what happens there.
    dots = Int("dots")
    primitive, tuple_name, arrow = Bools("primitive tuple arrow")
    def prefix(exclude_tuple):
        unqualified = And(dots == 0, Not(primitive), Not(exclude_tuple))
        return If(kind == 0, unqualified,
                  If(kind == 1, unqualified, unqualified))

    verify(39, And(dots >= 0, between(kind, 0, 2), Not(arrow)),
           lambda p: Not(p == Or(dots > 0, primitive, tuple_name)),
           prefix(tuple_name), prefix(False), "qualify Tuple as a std.core identifier")

    # Arity passed to createStubCall, before validation of each matcher.
    # call, binary, unary, subscript, member setter, index setter,
    # reference setter, property getter, reference getter.
    args, indices = Ints("args indices")
    def arity(rhs):
        return lookup(kind, enumerate([args, 1, 0, indices, 1, indices + rhs, 1, 0, 0]))

    verify(48, And(between(kind, 0, 8), args >= 0, indices >= 1),
           lambda n: n == If(kind == 0, args, 0) + If(Or(kind == 3, kind == 5), indices, 0)
                     + bit(Or(kind == 1, between(kind, 4, 6))),
           arity(1), arity(0), "drop subscript assignment RHS")

    # Not covered by the theorem above, whose domain needs a nonempty segment.
    # After a nested '>' the cursor already sits on ',', so the segment is
    # empty. The '>' arm checks the previous byte for this; the ',' arm does not.
    last, idx = Ints("lastParseIdx idx")
    finding(39, "function arrow treated as a generic closer (v0.0.9)", kind == 1, arrow, dots == 0,
            Not(primitive), Not(tuple_name), prefix(tuple_name))
    finding(39, "latent: prefix inserted for an empty segment", kind == 2, dots == 0, last == 25, idx == last,
            Not(primitive), Not(tuple_name), Not(arrow), prefix(tuple_name))


def strings():
    # FastStrstr validates the offset returned by StrStrN. Its sentinel
    # contract allows -1. A nonnegative match may end exactly at ol.
    ol, sl, pos = Ints("ol sl candidate")
    verify(19, And(ol >= 0, sl >= 2, pos >= -1),
           lambda r: And((r >= 0) == And(pos >= 0, pos + sl <= ol),
                         Implies(r >= 0, r == pos), r >= -1),
           If(ol < sl, -1, If(pos <= ol-sl, pos, -1)),
           If(ol < sl, -1, If(pos < ol-sl, pos, -1)), "reject a match at the last offset")

    # Compare equal-length strings differing in exactly one position.
    diff = Int("mismatch_index")
    compared = (sl - 2) - 2  # scalar StrStrN passes middle length to MemCmpN
    finding(19, "latent: scalar false match", sl == 17, diff == 14,
            diff != 0, diff != sl-1, diff >= 1 + compared, diff < sl)
    # Literal target 'b'. First-match fold with and without NUL termination.
    a, b, c = Ints("byte0 byte1 byte2")
    hit = -1
    bounded = -1
    for j, byte in reversed(list(enumerate((a, b, c)))):
        hit = If(byte == 98, j, If(byte == 0, -1, hit))
        bounded = If(byte == 98, j, bounded)
    finding(19, "latent: embedded NUL", a == 120, b == 0, c == 98, hit == -1, bounded == 2)

    # One UTF-8 whitespace trim step, assuming a successful decoder.
    begin, end, size, width, byte = Ints("start end size rune_width byte")
    left, white = Bools("left unicode_white")
    ascii_ws = Or(byte == 32, *[byte == j for j in range(9, 14)])
    remove = If(byte < 128, Not(And(byte != 32, Or(byte < 9, byte > 13))), white)
    pre = And(0 <= begin, begin < end, end <= size, between(byte, 0, 255),
              between(width, 1, 4), width <= end-begin, (byte < 128) == (width == 1))
    def trimmed(stride):
        return If(And(left, remove), begin + stride, begin), If(And(Not(left), remove), end-stride, end)

    verify(23, pre, lambda v: And(begin <= v[0], v[0] <= v[1], v[1] <= end,
           end-begin - (v[1]-v[0]) == If(If(width == 1, ascii_ws, white), width, 0),
           If(left, v[1] == end, v[0] == begin)),
           trimmed(width), trimmed(1), "advance one byte for a multibyte whitespace rune")

    # Interpret the range tests from the source and compare to a split,
    # half-open interval representation (including the 303F hole).
    ch = Int("rune")
    ranges = [(int(a, 16), int(b, 16)) for a, b in
              re.findall(r"ch >= (0x\w+) &&\s*\(?ch <= (0x\w+)", bodies[24])]
    points = [int(v, 16) for v in re.findall(r"ch == (0x\w+)", bodies[24])]
    hole, = re.findall(r"ch != (0x\w+)", bodies[24])
    inside = Or(*[between(ch, a, b) for a, b in ranges], *[ch == j for j in points])
    spec = [(0x1100,0x1160), (0x2329,0x232b), (0x2e80,0x303f), (0x3040,0xa4d0),
            (0xac00,0xd7a4), (0xf900,0xfb00), (0xfe10,0xfe1a), (0xfe30,0xfe70),
            (0xff00,0xff61), (0xffe0,0xffe7), (0x20000,0x2fffe), (0x30000,0x3fffe)]
    verify(24, And(between(ch, 0, 0x10ffff), Not(between(ch, 0xd800, 0xdfff))),
           lambda wide: wide == Or(*[And(ch >= a, ch < b) for a, b in spec]),
           And(inside, ch != int(hole, 16)), inside, "fill the U+303F exception")

    # Nonempty prefix. A mismatch must retry from start+1 (overlap).
    start, cursor, matched, length = Ints("start cursor matched prefix_length")
    dot, lf = Bools("dot next_is_lf")
    stop = start + matched
    pre = And(0 <= cursor, cursor <= start, between(length, 1, 16),
              between(matched, 1, length), stop <= size)
    def suffix(reject):
        return If(Or(matched != length, And(dot, reject)), start+1, stop+bit(dot)), \
               Not(Or(matched != length, And(dot, reject)))

    verify(40, pre, lambda v: And(between(v[0], cursor+1, size),
           v[1] == And(matched == length, Or(Not(dot), And(stop < size, Not(lf)))),
           Implies(Not(v[1]), v[0] == start+1)),
           suffix(Or(stop == size, lf)), suffix(lf), "allow dot past input end")

    # Multiline (4+3 delimiters) or raw (equal delimiter lengths).
    # Prove the exact slice error for any valid payload, including ASCII.
    raw = Bool("raw")
    delim, runes, byte_count = Ints("delimiter payload_runes payload_bytes")
    front, back = If(raw, delim, 4), If(raw, delim, 3)
    total = front + runes + back
    limit = front + byte_count + back - back
    verify(50, And(delim >= 2, runes > 0, between(byte_count, runes, 4*runes)),
           lambda hi: And((hi == total - back) == (byte_count == runes),
                          (hi > total) == (byte_count - runes > back),
                          hi - front - runes == byte_count - runes),
           limit, limit+1, "make the exclusive upper bound inclusive")
    for is_raw, char in [(False, "é"), (True, "😀")]:
        finding(50, "reproduced: raw overflow" if is_raw else "reproduced: multiline suffix included",
                raw == is_raw, delim == 2, runes == len(char), byte_count == len(char.encode()),
                limit > total if is_raw else And(limit <= total, limit > total-back))


def sorting():
    # Second partition pass, after both scans stop with b < e.
    b, e, tb, te, pivot = Ints("b e left_value right_value pivot")
    def exchange(v):
        left, right, start, last = v
        return And(left <= pivot, right > pivot, left + right == tb + te,
                   last-start+1 == e-b-1)

    verify(9, And(b >= 0, b < e, tb > pivot, te <= pivot), exchange,
           (te, tb, b+1, e-1), (te, te, b+1, e-1), "overwrite both ends with the right value")

    # Comparator result encoding: GT=1, LT=-1, EQ=0. Zero output means None.
    small, large, observed, probe = Ints("small large observed probe")
    supported = Bool("cast_succeeds")
    usable = And(small >= 0, large >= 0)
    fallback = If(supported, If(probe > 0, 1, If(probe < 0, -1, 0)), 0)
    verify(10, And(between(observed, -1, 1), between(probe, -1, 1)),
           lambda result: And(Implies(And(usable, observed != 0), result == observed),
                              Implies(Or(Not(usable), observed == 0), result == If(supported, probe, 0))),
           If(usable, If(observed == 0, fallback, observed), fallback),
           If(usable, observed, fallback), "suppress the type probe on equal samples")

    # The sqrt probe partitions the insertion *boundaries*, including n.
    # Sortedness gives left <= pivot < right for GT, left < pivot <= right
    # for LT. cut is the true insertion boundary relative to start.
    n, p, cut, candidate, sample = Ints("span probe cut candidate sample")
    right = Bool("from_right")
    index = If(right, n-1-p, p)
    for rank, upper in [(35, True), (36, False)]:
        domain = And(n > 64, between(p, 1, n-1), between(cut, 0, n),
                     (index < cut) == (sample <= candidate if upper else sample < candidate))

        def window(before):
            # Conservative enclosing interval, prior to the offset loop.
            return (If(right, If(before, n-p, 0), If(before, p, 0)),
                    If(right, If(before, n, n-p), If(before, n, p)))

        verify(rank, domain, lambda v: And(0 <= v[0], between(cut, *v), v[1] <= n,
                                          v[1] - v[0] < n),
               window(Not(candidate < sample) if upper else candidate > sample),
               window(candidate > sample if upper else candidate >= sample),
               "exclude equality from upper bound" if upper else "include equality in lower bound")

    # Stable merge chooses the left run first on ties when filling forward,
    # and the right run first when filling backward. Track the gap to the
    # unbuffered cursor as one element is emitted.
    left, right_val, remaining, cursor, dest = Ints("left right buffered cursor dest")
    for rank, forward in [(41, True), (42, False)]:
        direction = 1 if forward else -1
        def emit(gt):
            take_left = Not(gt) if forward else gt
            from_buffer = take_left if forward else Not(take_left)
            return (take_left, If(take_left, left, right_val), dest + direction,
                    cursor + If(from_buffer, 0, direction), remaining - bit(from_buffer))

        def stable(v):
            take_left, value, target, src, rest = v
            return And(value == (If(left < right_val, left, right_val) if forward
                                 else maximum(left, right_val)),
                       Implies(left == right_val, take_left == forward),
                       (src-target)*direction == rest, rest >= 1)

        verify(rank, And(remaining >= 2, (cursor-dest)*direction == remaining), stable,
               emit(left > right_val), emit(left >= right_val), "reverse stable tie priority")


def paths_and_processes():
    out, size, length = Ints("out capacity length")
    absolute = Bool("absolute")
    sep = bit(Or(absolute, out > 0))
    after = out + sep + length
    verify(3, And(size >= 2, between(out, 0, size-1), length > 0),
           lambda ok: ok == (length <= size - out - 1 - If(And(Not(absolute), out == 0), 0, 1)),
           Not(after + 1 > size), Not(after > size), "forget space for the terminator")

    # Both local_mode_api branches use the same loops. Model the end of
    # the segment scan, with i at the separator or at the end of raw.
    i, segments = Ints("offset segments")
    special, unc = Bools("device_prefix unc_marker")
    needed = If(And(special, Not(unc)), 1, 2)
    end_scan = And(between(i, 0, size), between(segments, 0, needed),
                   Or(i == size, segments == needed), Implies(unc, special),
                   Implies(special, i >= 2), Implies(unc, i >= 6), i >= segments)
    def unc_post(root):
        return And(between(root, i, size), (root == i) == (i == size),
                   Implies(i < size, And(segments == needed, root == i+1)))

    actual = If(segments < needed, size, If(i < size, i+1, size))
    verify(21, end_scan, unc_post, actual, If(segments < needed, size, i),
           "omit trailing separator")
    verify(22, end_scan, unc_post, actual, If(segments < 2, size, If(i < size, i+1, size)),
           "require two segments for a device path")

    # Windows root classification after the nonempty-path precondition.
    # Prefix classes are disjoint. Delegates consume at least the prefix.
    family, delegated = Ints("family helper_result")
    drive, slash, double, run, verbatim, extended = range(1, 7)
    third, pure = Bools("drive_slash pure_forward_run")
    minimum = lookup(family, enumerate([1, 2, 1, 2, 3, 4, 8]))
    domain = And(between(family, 0, 6), size >= minimum,
                 between(delegated, minimum, size), Implies(third, size >= 3))
    def root(drive_len, fold):
        return If(family == drive, drive_len,
                  If(Or(family == extended, family == verbatim), delegated,
                     If(family == run, If(fold, 1, delegated),
                        If(family == double, delegated, If(family == slash, 1, 0)))))

    def root_post(r):
        return And(between(r, 0, size), (r == 0) == (family == 0),
                   Implies(family == drive, r == 2 + bit(third)),
                   Implies(Or(family == slash, And(family == run, pure)), r == 1),
                   Implies(And(family >= double, Not(And(family == run, pure))), r == delegated))

    drive_len = If(And(size > 2, third), 3, 2)
    verify(27, domain, root_post, root(drive_len, pure), root(3, pure),
           "include a nonexistent slash in a drive-relative path")
    verify(28, domain, root_post, root(drive_len, pure), root(drive_len, True),
           "collapse mixed UNC separators to a single slash")

    # Successful standard-handle initialization with all three handles
    # supplied. Fresh duplicates have distinct abstract IDs 1, 2 and 3.
    stdin, stdout, stderr = Ints("stdin stdout stderr")
    d_out = If(stdout == stdin, 1, 2)
    d_err = If(stderr == stdin, 1, If(stderr == stdout, d_out, 3))
    verify(32, And(stdin > 0, stdout > 0, stderr > 0),
           lambda d: And((d_out == 1) == (stdin == stdout), (d == 1) == (stdin == stderr),
                         (d == d_out) == (stdout == stderr)),
           d_err, If(stderr == stdin, 1, 3), "skip stdout when deduplicating stderr")

    # A quoted argument encodes a slash run differently before an
    # embedded quote, closing quote, or ordinary character.
    n, following = Ints("slashes following")
    def decodes(encoded):
        return If(following == 0, encoded == n,
                  And(encoded/2 == n, encoded%2 == bit(following == 1)))

    verify(33, And(n >= 0, between(following, 0, 2)), decodes,
           If(following == 1, 2*n+1, If(following == 2, 2*n, n)),
           If(following == 1, 2*n+1, n), "leave trailing slashes undoubled")

    skip, directory, reparse, surrogate = Bools("dot_entry directory reparse surrogate")
    def dispatch(link):
        return If(skip, 0, If(And(directory, reparse, link), 1, If(directory, 2, 3)))

    verify(38, True, lambda a: And((a == 0) == skip,
           (a == 2) == And(Not(skip), directory, Not(And(reparse, surrogate))),
           (a == 3) == And(Not(skip), Not(directory)),
           (a == 1) == And(Not(skip), directory, reparse, surrogate)),
           dispatch(surrogate), dispatch(True), "treat all reparse directories as name surrogates")


def mocks():
    # Both statements match. For a contiguous cardinality interval,
    # decide whether to hand off, reject ambiguity or consume.
    lo, hi, count = Ints("minimum maximum count")
    def check(n):
        return If(n < lo, -1, If(n > hi, 1, 0))

    def overlap(next_count):
        return If(And(check(count) == 0, check(next_count) == 1), 1,
                  If(And(check(count) == 0, check(next_count) == 0), 2, 0))

    verify(25, And(0 <= lo, lo <= hi, between(count, 0, hi)),
           lambda a: And((a == 1) == (count == hi), (a == 2) == between(count, lo, hi-1),
                         (a == 0) == (count < lo)),
           overlap(count+1), overlap(count), "test current count twice")

    # One or two statements. A zero-count deficit is deferred for a
    # multi-statement report. A later hard failure takes precedence.
    ambiguous, exhaustive, unmatched, two = Bools("ambiguous exhaustive unmatched two")
    c2, lo2, hi2 = Ints("count2 minimum2 maximum2")
    def result(check_unmatched):
        tail = If(And(two, c2 > hi2), 3, If(And(two, c2 > 0, c2 < lo2), 4,
                  If(Or(count < lo, And(two, c2 < lo2)), 5, 0)))
        return If(ambiguous, 1, If(And(check_unmatched, unmatched), 2,
                  If(count > hi, 3, If(And(count < lo, Or(count != 0, Not(two))), 4, tail))))

    def outcome(r):
        counts_ok = And(between(count, lo, hi), Implies(two, between(c2, lo2, hi2)))
        return And((r == 0) == And(Not(ambiguous), Or(Not(exhaustive), Not(unmatched)), counts_ok),
                   (r == 1) == ambiguous, (r == 2) == And(Not(ambiguous), exhaustive, unmatched),
                   Implies(r == 5, And(two, Or(And(count == 0, lo > 0), And(c2 == 0, lo2 > 0)))))

    verify(49, And(0 <= lo, lo <= hi, 0 <= lo2, lo2 <= hi2, count >= 0, c2 >= 0),
           outcome, result(exhaustive), result(False), "skip unmatched invocations in exhaustive mode")


def tables():
    # Numbers are the Linux/wasi-libc option values. The pairs are read from
    # the C switch and compared with an independently written allow-list.
    number = {"SO_REUSEADDR": 2, "SO_TYPE": 3, "SO_ERROR": 4, "SO_SNDBUF": 7, "SO_RCVBUF": 8,
              "SO_KEEPALIVE": 9, "SO_ACCEPTCONN": 30, "SO_PROTOCOL": 38, "SO_DOMAIN": 39,
              "TCP_NODELAY": 1, "TCP_KEEPIDLE": 4, "TCP_KEEPINTVL": 5, "TCP_KEEPCNT": 6,
              "IP_TTL": 2, "IPV6_UNICAST_HOPS": 16,
              "CJ_SOL_SOCKET": 1, "IPPROTO_IP": 0, "IPPROTO_TCP": 6, "IPPROTO_IPV6": 41,
              "SOL_SOCKET": 0x7fffffff, "SOL_IP": 0, "SOL_TCP": 6, "SOL_IPV6": 41}
    level, option = Ints("level option")
    body, cases = bodies[29], []
    inner = re.search(r"case CJ_SOL_SOCKET:(.*?)break;", body, re.S).group(1)
    cases.append(("CJ_SOL_SOCKET", re.findall(r"case (SO_\w+):", inner),
                  re.search(r"return (\w+);", inner).group(1)))
    for name, arm in re.findall(r"case (IPPROTO_\w+):(.*?)break;", body, re.S):
        cases.append((name, re.findall(r"option == (\w+)", arm), re.search(r"return (\w+);", arm).group(1)))

    def native(socket_level):
        result = z3.IntVal(-1)
        for name, options, target in cases:
            value = socket_level if target == "SOL_SOCKET" else number[target]
            hit = Or(*[option == number[o] for o in options])
            result = If(And(level == number[name], hit), value, result)
        return result

    allowed = {1: (2, 3, 4, 7, 8, 9, 30, 38, 39), 6: (1, 4, 5, 6), 0: (2,), 41: (16,)}
    valid = Or(*[And(level == k, Or(*[option == o for o in v])) for k, v in allowed.items()])
    word = 1 << 31
    verify(29, And(between(level, -word, word - 1), between(option, -word, word - 1)),
           lambda r: And((r >= 0) == valid, Implies(valid, r == If(level == 1, 0x7fffffff, level))),
           native(number["SOL_SOCKET"]), native(1), "pass the Linux SOL_SOCKET number to wasi-libc")

    # Tightest first, following the language operator table. Everything not
    # listed must rank 0, below every listed operator.
    tiers = ["AT AT_EXCL", "DOT LPAREN RPAREN LSQUARE RSQUARE", "INCR DECR QUEST", "NOT", "EXP",
             "MUL MOD DIV", "ADD SUB", "LSHIFT RSHIFT", "RANGEOP CLOSEDRANGEOP", "LT GT LE GE IS AS",
             "NOTEQ EQUAL", "BITAND", "BITXOR", "BITOR", "AND", "OR", "COALESCING", "PIPELINE COMPOSITION"]
    source = {name: int(rank) for names, rank in re.findall(r"case ([A-Z_ |]+?) => (\d+)", bodies[30])
              for name in names.split(" | ") if name != "_"}
    names = sorted(set(source) | set(" ".join(tiers).split()))
    want = {n: len(tiers) - t for t, tier in enumerate(tiers) for n in tier.split()}
    a, b = Ints("operator_a operator_b")

    def ranks(table):
        return tuple(lookup(x, [(i, table.get(n, 0)) for i, n in enumerate(names)], 0) for x in (a, b))

    wa, wb = ranks(want)
    verify(30, And(between(a, 0, len(names)), between(b, 0, len(names))),
           lambda r: And((r[0] < r[1]) == (wa < wb), (r[0] == 0) == (a == len(names))),
           ranks(source), ranks({**source, "BITXOR": source["BITOR"], "BITOR": source["BITXOR"]}),
           "swap '^' and '|' precedence")

    # Each case must pass its own format letter and limit to the length check.
    limits = dict(y=9, Y=9, M=4, d=2, H=2, h=2, m=2, s=2, S=3, O=4, z=4, Z=4, D=2, a=1, w=4, W=2, G=3)
    letters = dict(FormatYear="y", FormatISOYear="Y", FormatMonth="M", FormatDayOfMonth="d", FormatHourIn24="H",
                   FormatHourIn12="h", FormatMinute="m", FormatSecond="s", FormatSecondFraction="S",
                   FormatOffset="O", FormatZoneInfo="z", FormatGMTOffset="Z", FormatDayOfYear="D",
                   FormatAmPm="a", FormatDayOfWeek="w", FormatISOWeek="W", FormatEra="G")
    arms = {v: (int(limit), ord(ch)) for v, limit, ch in re.findall(
        r"case (\w+)\(length\) => checkFormatLength\(length, (\d+), r'(.)'\)", bodies[43])}
    order = list(letters)
    token, length = Ints("format_token length")
    limit = lookup(token, [(i, arms.get(v, (-1, 0))[0]) for i, v in enumerate(order)])
    letter = lookup(token, [(i, arms.get(v, (0, 0))[1]) for i, v in enumerate(order)])
    expected = lookup(token, [(i, limits[letters[v]]) for i, v in enumerate(order)])
    char = lookup(token, [(i, ord(letters[v])) for i, v in enumerate(order)])
    # Index len(order) is Separator, which has no limit.
    separator = token == len(order)
    verify(43, And(between(token, 0, len(order)), length >= 1),
           lambda v: And(v[0] == Or(separator, length <= expected), Implies(Not(separator), v[1] == char)),
           (Or(separator, Not(length > limit)), letter), (Or(separator, Not(length >= limit)), letter),
           "reject a run of exactly the maximum length")

    # PerfCounter. The native map gives the meaning of each raw identifier.
    def arms_of(rank, pattern):
        return dict(re.findall(r"case (\w+) => " + pattern, bodies[rank]))

    native_map = re.findall(r"PERF_COUNT_(\w+)",
                            re.search(r"COUNTER_MAP\[\] = \{(.*?)\};", support["cpu_counters.c"], re.S).group(1))
    boundary = int(re.search(r"LAST_HW_COUNTER_INDEX (\d+)", support["cpu_counters.c"]).group(1))
    counters = ("HW_CPU_CYCLES HW_INSTRUCTIONS HW_CACHE_REFERENCES HW_CACHE_MISSES HW_BRANCH_INSTRUCTIONS "
                "HW_BRANCH_MISSES HW_BUS_CYCLES HW_STALLED_CYCLES_FRONTEND HW_STALLED_CYCLES_BACKEND "
                "HW_REF_CPU_CYCLES SW_CPU_CLOCK SW_TASK_CLOCK SW_PAGE_FAULTS SW_CONTEXT_SWITCHES "
                "SW_CPU_MIGRATIONS SW_PAGE_FAULTS_MIN SW_PAGE_FAULTS_MAJ SW_EMULATION_FAULTS").split()
    i, j = Ints("counter_i counter_j")
    raw = {k: int(v) for k, v in arms_of(44, r"(\d+)").items()}

    def selected(table):
        ident = lookup(i, [(n, table.get(k, -1)) for n, k in enumerate(counters)])
        # -1 also stands for an out-of-range read of COUNTER_MAP.
        event = lookup(ident, [(n, counters.index(k)) for n, k in enumerate(native_map)])
        return event, ident <= boundary

    verify(44, between(i, 0, len(counters) - 1),
           lambda v: And(v[0] == i, v[1] == Or(*[i == n for n, k in enumerate(counters) if k.startswith("HW_")])),
           selected(raw), selected({**raw, "SW_CPU_CLOCK": raw["HW_REF_CPU_CYCLES"]}),
           "read a hardware event for SW_CPU_CLOCK")

    # Strings are interned, so equal numbers mean equal text. 0 means a missing
    # arm or an empty string.
    interned = {"": 0}
    def intern(text):
        return interned.setdefault(text, len(interned))

    def text_pair(table):
        return tuple(lookup(x, [(n, intern(table.get(k, ""))) for n, k in enumerate(counters)], 0) for x in (i, j))

    pair = And(between(i, 0, len(counters) - 1), between(j, 0, len(counters) - 1))
    distinct = lambda v: And(v[0] != 0, Implies(v[0] == v[1], i == j))
    unit = arms_of(45, r'"([^"]*)"')
    verify(45, pair, distinct, text_pair(unit), text_pair({**unit, "SW_PAGE_FAULTS_MIN": unit["SW_PAGE_FAULTS"]}),
           "label minor faults as all page faults")
    shown = arms_of(46, r'"([^"]*)"')
    symbol = lookup(i, [(n, intern("PERF_COUNT_" + k)) for n, k in enumerate(counters)], 0)
    verify(46, pair, lambda v: v[0] == symbol, text_pair(shown),
           text_pair({**shown, "SW_CPU_CLOCK": "PERF_COUNT_HW_CPU_CLOCK"}), "print a software counter as hardware")
    about = arms_of(47, r'"([^"]*)"')
    verify(47, pair, distinct, text_pair(about),
           text_pair({**about, "HW_STALLED_CYCLES_BACKEND": about["HW_STALLED_CYCLES_FRONTEND"]}),
           "describe backend stalls as frontend stalls")


def main():
    started = time.monotonic()
    try:
        load_sources()
        for group in (maps, numbers, ast, strings, sorting, paths_and_processes, mocks, tables):
            group()
        if set(results) != set(rows) or set(rows) != set(range(1, 51)):
            raise RuntimeError(f"incomplete ranks {sorted(set(range(1, 51)) ^ set(results))}")
    except (OSError, KeyError, ValueError, RuntimeError, AttributeError) as error:
        print(f"FAIL {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    for rank in sorted(results):
        row, (change, witness) = rows[rank], results[rank]
        print(f"PASS {rank:02d} {row['model']} ({row['qualified']}, {row['file']}:{row['line']})")
        print(f"     theorem UNSAT. Mutant SAT: {change} [{witness}]")
    for rank, title, witness in findings:
        print(f"DEFECT WITNESS SAT {rank:02d} {title} [{witness}]")
    print(f"{len(results)} theorems, {len(results)} mutants, {len(findings)} defect witnesses, "
          f"{time.monotonic() - started:.2f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
