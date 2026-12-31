#!/usr/bin/env python3
"""Check the normative recognizers, independently of empirical cjcj results."""

import sys

sys.dont_write_bytecode = True
import z3 as z

from grammar import CONTEXT, ESCAPES, FLT_SUFFIX, HARD, INT_SUFFIX, LAYERS, RANK

A, O, N, I = z.And, z.Or, z.Not, z.If
checked = controls = 0


def member(x, values):
    return O(*[x == v for v in values])


def query(label, expected, *facts):
    s = z.Solver()
    s.set(timeout=15000)
    s.add(*facts)
    result = s.check()
    if result != expected:
        detail = s.model() if result == z.sat else s.reason_unknown()
        raise AssertionError(f"{label} expected {expected}, got {result} {detail}")


def prove(name, spec, scan, domain=True, *, loose=None, strict=None):
    global checked, controls
    # Nonempty positive and negative regions. Unknown is never a pass.
    query(name + " positive", z.sat, domain, spec)
    query(name + " negative", z.sat, domain, N(spec))
    query(name + " Soundness", z.unsat, domain, scan, N(spec))
    query(name + " Completeness", z.unsat, domain, spec, N(scan))
    checked += 1
    for mutation, direction, violation in ((loose, "unsound", N(spec)), (strict, "FP", spec)):
        if mutation is not None:
            query(
                name + " mutant " + direction,
                z.sat,
                domain,
                violation,
                mutation if direction == "unsound" else N(mutation),
            )
            controls += 1
    print(f"[SMT] {name}  Soundness UNSAT  Completeness UNSAT")


def names():
    # Complete-word IDs, 0 = other. XID membership and NFC are Unicode oracles.
    words = sorted(HARD | CONTEXT)
    ids = {w: i + 1 for i, w in enumerate(words)}
    word, first, tail, bad = z.Ints("word first tail bad")
    left, right = z.Bools("backtickLeft backtickRight")
    dom = A(
        word >= 0,
        word <= len(words),
        first >= 0,
        first <= 2,
        tail >= 0,
        bad >= 0,
        bad <= tail,
        z.Implies(word != 0, A(first == 1, tail > 0, bad == 0)),
    )
    ident = A(O(first == 1, A(first == 2, tail > 0)), bad == 0)
    hard = member(word, [ids[w] for w in sorted(HARD)])
    ctx = member(word, [ids[w] for w in sorted(CONTEXT)])
    valid = N(O(first == 0, A(first == 2, tail == 0), bad > 0))
    token_id = O(word == 0, ctx)
    prove(
        "Ident / RawIdent",
        A(ident, O(A(left, right), A(N(left), N(right), N(hard)))),
        A(left == right, valid, O(left, token_id)),
        dom,
        loose=A(valid, left == right),
        strict=A(valid, token_id, left == right),
    )
    prove("ContextIdent in identifier position", O(N(hard), ctx), token_id, dom, strict=word == 0)
    prove(
        "booleanLiteral",
        member(word, [ids["true"], ids["false"]]),
        member(word, [i for w, i in ids.items() if w in ("false", "true")]),
        dom,
    )
    # Same spelling relation after removing matched ticks, for valid names.
    x, y = z.Ints("body1 body2")
    nfc = z.Function("NFC15", z.IntSort(), z.IntSort())
    prove(
        "canonical name keys (given NFC)",
        nfc(x) == nfc(y),
        I(x == y, True, nfc(x) == nfc(y)),
        loose=O(x != y, nfc(x) == nfc(y)),
        strict=x == y,
    )


def numbers():
    # A fragment's first digit and greatest subsequent non-'_' digit suffice.
    # -1 means absent, 16 means invalid. Count includes all following underscores.
    radix, head, high, rest, width, kind = z.Ints("radix head high rest width kind")
    domain = A(
        member(radix, [2, 8, 10, 16]),
        head >= -1,
        head <= 16,
        rest >= 0,
        high >= -1,
        high <= 16,
        z.Implies(rest == 0, high == -1),
        kind >= 0,
        kind <= 3,
        width >= 0,
        (kind == 0) == (width == 0),
    )
    suffix = O(kind == 0, *[A(kind == (1 if s[0] == "i" else 2), width == int(s[1:])) for s in INT_SUFFIX])

    def digits(b):
        return A(head >= 0, head < b, high < b)

    dec = O(A(head == 0, high == -1), A(head > 0, digits(10)))
    integer = O(A(radix == 10, dec), *[A(radix == b, digits(b)) for b in (2, 8, 16)])
    width_ok = O(kind == 0, A(kind != 3, member(width, [8, 16, 32, 64])))
    digits_ok = N(O(head < 0, head >= radix, high >= radix))
    leading = A(radix == 10, head == 0)
    prove(
        "IntegerLiteral",
        A(integer, suffix),
        A(digits_ok, width_ok, N(A(leading, high >= 0))),
        domain,
        loose=A(digits_ok, width_ok),
        strict=A(integer, suffix, rest == 0),
    )

    # dot and exponent marker are independent of the following digit runs.
    dot = z.Bool("dot")
    fh, ft, marker, sign, eh, et, suf = z.Ints("frac maxFrac marker sign exp maxExp floatSuffix")
    dom = A(
        domain,
        member(radix, [10, 16]),
        z.Implies(head == -1, rest == 0),
        *[A(v >= -1, v <= 16) for v in (fh, ft, eh, et)],
        z.Implies(N(dot), A(fh == -1, ft == -1)),
        marker >= 0,
        marker <= 3,
        sign >= 0,
        sign <= 2,
        suf >= 0,
        z.Implies(marker == 0, A(eh == -1, et == -1, sign == 0)),
    )
    exp = A(sign != 2, eh >= 0, eh < 10, et < 10)  # none/minus/other
    de = A(marker == 1, exp)
    df = A(dot, fh >= 0, fh < 10, ft < 10)
    hf = A(dot, fh >= 0, fh < 16, ft < 16)
    whole = A(dec, O(head != 0, rest == 0))
    decimal = A(
        radix == 10,
        member(suf, [0] + [int(s[1:]) for s in FLT_SUFFIX]),
        O(A(whole, N(dot), de), A(O(head == -1, whole), df, O(marker == 0, de))),
    )
    hexa = A(
        radix == 16, suf == 0, marker == 2, exp, O(A(digits(16), N(dot)), A(hf, O(head == -1, digits(16))))
    )

    def scan(allow_plus=False, force_whole=False):
        return N(
            O(
                A(head == -1, O(N(dot), force_whole)),
                A(head != -1, N(digits_ok)),
                A(leading, rest > 0),
                A(dot, O(fh < 0, fh >= radix, ft >= radix)),
                I(
                    radix == 16,
                    O(marker != 2, suf != 0),
                    O(marker > 1, N(member(suf, [0, 16, 32, 64])), A(N(dot), marker == 0)),
                ),
                A(marker != 0, O(A(sign == 2, not allow_plus), eh < 0, eh > 9, et > 9)),
            )
        )

    prove(
        "FloatLiteral decimal / hex",
        O(decimal, hexa),
        scan(),
        dom,
        loose=scan(allow_plus=True),
        strict=scan(force_whole=True),
    )


def strings():
    code, size, peak = z.Ints("escapeCode hexCount maxHex")
    braces = z.Bool("braces")
    short = member(code, list(map(ord, ESCAPES)))
    uni = A(code == 117, braces, member(size, range(1, 9)), peak <= 15)
    scan = O(
        member(code, [116, 98, 114, 110, 39, 34, 92, 102, 118, 48, 36]),
        A(code == ord("u"), braces, size > 0, size < 9, peak < 16),
    )
    prove(
        "EscapeSeq / UniCharacterLiteral",
        O(short, uni),
        scan,
        A(size >= 0, peak >= 0),
        loose=O(scan, A(code == 117, size == 0)),
        strict=short,
    )
    quote, close, count = z.Ints("quote close chars")
    prefix, valid, newline = z.Bools("rPrefix allCharsOrEscapes newline")
    rune = A(prefix, count == 1, valid, N(newline), O(A(quote == 1, close == 1), A(quote == 2, close == 2)))
    delim = A(member(quote, [1, 2]), close == quote)
    prove(
        "RuneLiteral",
        rune,
        N(O(N(prefix), N(delim), count < 1, count > 1, N(valid), newline)),
        count >= 0,
        loose=A(prefix, delim, valid),
        strict=A(rune, quote == 1),
    )

    # Appendix BNF 288-322. Byte-escape width differs from Rune.
    raw_char = z.Int("byteChar")
    plain = A(raw_char >= 0, raw_char <= 127, N(member(raw_char, [10, 13, 34, 39, 92])))
    ranges = [(0, 9), (11, 12), (14, 33), (35, 38), (40, 91), (93, 127)]
    byte_grammar = O(*[A(raw_char >= lo, raw_char <= hi) for lo, hi in ranges])
    prove("SingleCharByte", byte_grammar, plain, loose=A(raw_char >= 0, raw_char <= 127))
    byte_spec = O(
        member(code, list(map(ord, ESCAPES[:-1]))),
        A(code == 117, braces, O(size == 1, size == 2), peak <= 15),
    )
    prove(
        "ByteEscapeSeq",
        byte_spec,
        A(scan, code != 36, O(code != 117, size < 3)),
        A(size >= 0, peak >= 0),
        loose=scan,
        strict=A(byte_spec, code != 117),
    )

    # Body atoms are opaque text, escape, invalid escape, NL, hole, invalid
    # hole, or the first matching unescaped delimiter (single or triple).
    xs = [z.Int(f"body{i}") for i in range(5)]
    dom = A(*[A(x >= 0, x <= 6) for x in xs])
    length = z.Int("literalLength")
    for multi in (False, True):
        allowed = [0, 1, 4] + ([3] if multi else [])
        spec = A(
            delim,
            xs[0] == 3 if multi else True,
            O(
                *[
                    A(length == n + 1, xs[n] == 6, *[member(x, allowed) for x in xs[:n]])
                    for n in range(len(xs))
                ]
            ),
        )
        state = z.IntVal(2 if multi else 0)  # 2 awaiting NL, 0 text, 1 closed, -1 failed
        for i, x in enumerate(xs):
            move = I(
                state == 2,
                I(x == 3, 0, -1),
                I(O(state != 0, x == 2, x == 5, A(x == 3, not multi)), -1, I(x == 6, 1, 0)),
            )
            state = I(i < length, move, state)
        prove(
            "multiLineStringLiteral" if multi else "lineStringLiteral",
            spec,
            A(delim, state == 1),
            A(dom, length >= 0, length <= len(xs)),
            loose=O(spec, A(delim, length == 5, xs[-1] == 6)),
            strict=A(spec, O(length < 2, xs[1] != 4)),
        )
    # Hash counts at two possible close sites, surplus hashes remain outside.
    h, k1, k2, q1 = z.Ints("hashes run1 run2 firstQuote")
    match1 = A(quote == q1, k1 >= h)
    raw = A(delim, h > 0, N(match1), k2 == h)
    remaining = I(quote == q1, h - k1, h)
    prove(
        "MultiLineRawStringLiteral / first close",
        raw,
        A(h >= 1, remaining > 0, delim, h - k2 == 0),
        A(k1 >= 0, k2 >= 0),
        loose=A(delim, h > 0, k2 == h),
        strict=A(raw, h == 1),
    )
    # 0 empty padding, 1 expressionOrDeclaration, 2 SEMI, 3 NL, 4 invalid.
    multi = z.Bool("multi")
    valid_sep = lambda x: O(x == 2, A(multi, x == 3))
    grammar = A(
        O(*[x == 1 for x in xs]),
        *[O(x == 0, x == 1, valid_sep(x)) for x in xs],
        *[
            z.Implies(A(xs[i] == 1, xs[j] == 1), O(*map(valid_sep, xs[i + 1 : j])))
            for i in range(len(xs))
            for j in range(i + 1, len(xs))
        ],
    )
    seen, need_sep, good = False, False, True
    for x in xs:
        good = A(good, x < 4, O(multi, x != 3), N(A(need_sep, x == 1)))
        need_sep = I(x == 0, need_sep, x == 1)
        seen = O(seen, x == 1)
    prove(
        "line / multiline interpolation",
        grammar,
        A(good, seen),
        dom,
        loose=good,
        strict=A(good, seen, N(multi)),
    )


def delimiters():
    # After the outer opener, +1 nested open, -1 close, 0 opaque text.
    xs = [z.Int(f"delta{i}") for i in range(7)]
    dom = A(*[A(x >= -1, x <= 1) for x in xs])
    grammar = A(z.Sum(xs) == -1, *[z.Sum(xs[:i]) >= 0 for i in range(1, len(xs))])
    depth = z.IntVal(1)
    for x in xs:
        depth = I(depth <= 0, -1, I(x == 1, depth + 1, I(x == -1, depth - 1, depth)))
    prove(
        "DelimitedComment / balanced hole braces",
        grammar,
        depth == 0,
        dom,
        loose=z.Sum(xs) == -1,
        strict=A(depth == 0, *[x != 1 for x in xs]),
    )
    c = z.Int("lineChar")
    prove("LineComment body", N(member(c, [10, 13])), A(c != ord("\n"), c != ord("\r")), loose=c != 10)
    first, second = z.Ints("nlFirst nlSecond")  # -1 indicates end of input
    prove(
        "NL token",
        O(A(first == 10, second == -1), A(first == 13, second == 10)),
        I(first == 13, second == 10, A(first == 10, second < 0)),
        A(first >= 0, second >= -1),
        loose=member(first, [10, 13]),
        strict=A(first == 10, second == -1),
    )
    # context = ordinary, unary, call, index, dollar; can_extend supplied by syntax.
    context = z.Int("context")
    semi, more = z.Bools("semicolon canExtend")
    prove(
        "end / longest match",
        O(semi, N(more), member(context, [1, 2, 3, 4])),
        N(A(N(semi), context == 0, more)),
        A(context >= 0, context <= 4),
        loose=O(semi, context >= 0),
        strict=O(semi, N(more)),
    )


def binding():
    # Candidate tree for identifier op identifier op identifier, **without**
    # parentheses. Type operands are atomic. Tie direction isn't set by '*'.
    a, b = z.Ints("firstTier secondTier")
    right = z.Bool("rightNested")
    typed = z.Bool("firstIsAs")
    domain = A(a >= 0, b >= 0, a < len(LAYERS), b < len(LAYERS), z.Implies(typed, a == RANK["as"]))
    parent, child = I(right, a, b), I(right, b, a)
    repeat = [1, 2, 3, 4, 6, 7, 8, 11, 12, 13, 14]
    # Expand each candidate root production. Assignment has no binary LHS;
    # is/as has no binary RHS. '?' and nonrecursive productions cannot chain.
    productions = O(*[A(parent == i, O(child > i, A(child == i, i in repeat))) for i in range(len(LAYERS))])
    spec = A(productions, O(right, b != 0), N(A(right, typed)))

    def climb(bad_tie=False):
        return I(
            a == b,
            N(member(a, [0, 5, 9] if bad_tie else [0, 5, 9, 10])),
            I(a > b, A(N(right), b != 0), A(right, N(typed))),
        )

    prove(
        "BNF infix grouping / associativity",
        spec,
        climb(),
        domain,
        loose=climb(True),
        strict=A(climb(), a != b),
    )
    # In addition to tiers, verify operator family membership symbolically.
    ops = sorted(RANK)
    x, y = z.Ints("operator1 operator2")

    def level(k):
        return z.Sum([I(member(k, [ops.index(op) for op in layer]), i, 0) for i, layer in enumerate(LAYERS)])

    # Tight to loose, independently encoded parser dispatch order.
    dispatch = (
        "**",
        "* / %",
        "+ -",
        "<< >>",
        "< > <= >= is as",
        "== !=",
        "&",
        "^",
        "|",
        ".. ..=",
        "&&",
        "||",
        "??",
        "|> ~>",
        "= += -= *= /= %= **= <<= >>= &= ^= |= &&= ||=",
    )

    def priority(k):
        return z.Sum([I(k == ops.index(op), i, 0) for i, s in enumerate(dispatch) for op in s.split()])

    prove(
        "operator spelling to precedence",
        level(x) < level(y),
        priority(x) > priority(y),
        A(x >= 0, y >= 0, x < len(ops), y < len(ops)),
    )
    # A step is a bitwiseDisjunctionExpression. Its outermost infix
    # operator (if present) can be any strictly tighter layer than range.
    colon, step = z.Bools("colon step")
    tier = z.Int("stepRoot")  # 15 represents an atomic operand
    step_spec = O(A(N(colon), N(step)), A(colon, step, member(tier, range(6, 16))))
    prove(
        "rangeExpression optional step",
        step_spec,
        A(colon == step, O(N(step), tier > RANK[".."])),
        A(tier >= 0, tier <= 15),
        loose=colon == step,
        strict=A(step_spec, N(colon)),
    )
    wild, tup, compound, assignable = z.Bools("wild tuple compound assignable")
    prove(
        "assignment LHS",
        O(assignable, A(N(compound), O(wild, tup))),
        I(compound, assignable, O(wild, tup, assignable)),
        loose=O(wild, tup, assignable),
    )
    # prefix*, postfix*, optional INC/DEC, in surface order.
    xs = [z.Int(f"unary{i}") for i in range(4)]
    spec = A(*[xs[i] <= xs[i + 1] for i in range(3)], xs[-2] != 2)
    phase = z.IntVal(0)
    for x in xs:
        phase = I(O(phase >= 2, A(phase == 1, x == 0)), 3, x)
    prove(
        "prefixUnary / postfix / incAndDec",
        spec,
        phase != 3,
        A(*[A(x >= 0, x <= 2) for x in xs]),
        loose=xs[-2] != 2,
    )


def source_precedence(actual):
    """Project both failed strict-order inclusions onto source operator pairs.

    Unlike prove(), SAT here is data for the non-gating cjcj report. Block
    each pair until UNSAT so no order mismatch hides behind another one.
    """
    operators = sorted(actual)

    def lookup(index, specified, observed):
        return O(
            *[A(index == i, specified == RANK[op], observed == actual[op]) for i, op in enumerate(operators)]
        )

    x, y, sx, sy, cx, cy = z.Ints("x y specX specY sourceX sourceY")
    for direction, difference in (("UNSOUND", A(cx < cy, sx >= sy)), ("FP", A(sx < sy, cx >= cy))):
        solver = z.Solver()
        solver.set(timeout=15000)
        solver.add(lookup(x, sx, cx), lookup(y, sy, cy), difference)
        while True:
            result = solver.check()
            if result == z.unsat:
                break
            if result == z.unknown:
                raise RuntimeError(solver.reason_unknown())
            m = solver.model()
            i, j = m[x].as_long(), m[y].as_long()
            yield direction, operators[i], operators[j]
            solver.add(O(x != i, y != j))


if __name__ == "__main__":
    print(f"Z3 {z.get_version_string()} timeout=15000 ms/query")
    names()
    numbers()
    strings()
    delimiters()
    binding()
    print(f"[PASS] {checked} bidirectional SMT checks, {controls} SAT negative controls")
