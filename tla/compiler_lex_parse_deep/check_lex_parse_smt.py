#!/usr/bin/env python3
"""Source-parameterized algorithm contracts. Run directly or via the BFS runner.

All integers below are mathematical integers. Byte offsets assume room for
four-byte lookahead in Int64, and raw delimiters fit UInt32. Each proof checks
the domain for satisfiability before checking the negation of its conclusion.
"""

import argparse
import os
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
try:
    import z3 as z
except ModuleNotFoundError:
    # The verification image also provides a separate, read-only tools venv.
    for site in Path("/tmp/cjcj_ext_tools/v/lib").glob("python*/site-packages"):
        if (site / "z3/z3.py").is_file():
            sys.path.append(str(site))
    import z3 as z

HERE = Path(__file__).resolve().parent
LEX = "packages/lex/src/Lexer.cj"
TOK = "packages/lex/src/Tokens.cj"
PAR = "packages/parse/src/"
EXPR = PAR + "ParseExpr.cj"
UTIL = PAR + "ParserUtils.cj"
PARSER = PAR + "Parser.cj"
ATOM = PAR + "ParseAtom.cj"


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cjcj", type=Path, default=os.environ.get("CJCJ_ROOT", "/root/cj_build/wt_010_cjcj")
    )
    return parser.parse_args().cjcj.resolve()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def body(source, name):
    match = re.search(
        r"^(?P<indent> *)(?:\w+ )*func " + re.escape(name) + r"\(.*?\n(?P=indent)}",
        source,
        re.MULTILINE | re.DOTALL,
    )
    require(match, f"Missing body for {name}")
    return match.group()


def tables(src):
    tokens, expr = src[TOK], src[EXPR]
    idx = {k: int(i) for k, i in re.findall(r"case TokenKind\.(\w+) => (\d+)", tokens)}
    values = tokens.split("let TOKEN_TO_OPERATOR_PRECEDENCE:")[1].split("]")[0]
    prec = [int(p) for p in re.findall(r"(\d+)u8", values)]
    require(
        set(idx.values()) == set(range(len(idx))) and len(prec) >= len(idx),
        "Invalid TokenKindIndex or precedence table",
    )
    assignments = set(re.findall(r"TokenKind\.(\w+)", body(expr, "IsAssignment")))
    require(
        assignments == {k for k in idx if k == "ASSIGN" or k.endswith("_ASSIGN")},
        "Assignment operator set changed",
    )
    operators = {k: prec[i] for k, i in idx.items() if prec[i] or k in assignments}
    tie = expr.split("CheckLeftExpression(preT, base, tok)")[1].split("!(preT")[0]
    right = set(re.findall(r"tok.kind != TokenKind\.(\w+)", tie))
    diag = body(src[PAR + "ParserDiag.cj"], "IsNoneAssociative")
    none = {operators[k] for k in re.findall(r"Precedence\(TokenKind\.(\w+)\)", diag)}
    require(
        prec[idx["DOT"]] == 0 and "preT.Begin().IsZero()" in expr, "Initial DOT threshold changed"
    )
    return operators, right, none


class Checks:
    def __init__(self):
        self.proofs = self.controls = 0

    def check(self, name, domain, conclusion, mutant=False):
        s = z.Solver()
        s.set(timeout=15000)
        s.add(domain)
        pre = s.check()
        require(pre == z.sat, f"{name} domain is {pre}: {s.reason_unknown()}")
        s.add(z.Not(conclusion))
        result = s.check()
        if result == z.unknown:
            raise RuntimeError(f"{name} unknown: {s.reason_unknown()}")
        if mutant:
            require(result == z.sat, f"Undetected SMT mutant: {name}")
            self.controls += 1
        else:
            if result != z.unsat:
                raise AssertionError(f"{name} counterexample: {s.model()}")
            self.proofs += 1
        print(f"  {'[NEG] SAT' if mutant else '[SMT] UNSAT'} {name}")


def between(x, a, b):
    return z.And(a <= x, x <= b)


def one(x, values):
    return z.Or(*[x == k for k in sorted(values)])


def decoder(lex, a, b, c, d, rem):
    # ReadUTF8Char advances on errors. DecodeUTF8At is a probe and can stay
    # put. For structurally complete but illegal scalars it returns the end.
    const = {
        k: int(v, 0) for k, v in re.findall(r"public let (\w+): U?Int\d+ = (0x[0-9a-f]+|\d+)", lex)
    }
    x, f2, f3, f4, f5 = [const[f"BYTE_{i}_FLAG"] for i in "X2345"]
    cont = lambda v: between(v, x, f2 - 1)
    width = z.If(a < f2, 1, z.If(a < f3, 2, z.If(a < f4, 3, 4)))

    # For each inspected continuation, leave an unexpected ASCII byte unread.
    def bad(byte, pos):
        return z.If(byte < x, pos, pos + 1)

    step = z.If(
        a < f2,
        z.If(z.And(a == 13, rem >= 2, b == 10), 2, 1),
        z.If(
            a >= f5,
            1,
            z.If(
                rem < 2,
                rem,
                z.If(
                    z.Not(cont(b)),
                    bad(b, 1),
                    z.If(
                        rem < width,
                        rem,
                        z.If(
                            z.And(width >= 3, z.Not(cont(c))),
                            bad(c, 2),
                            z.If(z.And(width == 4, z.Not(cont(d))), bad(d, 3), width),
                        ),
                    ),
                ),
            ),
        ),
    )
    shape = z.And(
        between(a, f2, f5 - 1),
        rem >= width,
        cont(b),
        z.Implies(width >= 3, cont(c)),
        z.Implies(width == 4, cont(d)),
    )
    probe = z.If(a < x, 1, z.If(shape, width, 0))
    return const, width, shape, probe, step


def utf8(lex, check):
    a, b, c, d, rem = z.Ints("lead b c d remaining")
    domain = z.And(rem >= 1, *[between(v, 0, 255) for v in (a, b, c, d)])
    const, width, shape, probe, step = decoder(lex, a, b, c, d, rem)
    check(
        "UTF8 read / CRLF / truncation strictly decrease remaining bytes",
        domain,
        z.And(between(step, 1, 4), rem - step >= 0, rem - step < rem),
    )
    check(
        "UTF8 lookahead bounds and identifier fallback",
        domain,
        z.And(between(probe, 0, rem), between(z.If(probe == 0, 1, probe), 1, rem)),
    )
    # The multibyte reader first checks for byte 2 and validates it.
    # Only the remaining tail is fetched behind the full-width guard.
    second = z.And(a >= const["BYTE_2_FLAG"], a < const["BYTE_5_FLAG"], rem >= 2)
    tail = z.And(second, between(b, 128, 191), rem >= width)
    highest = z.If(tail, width - 1, z.If(second, 1, 0))
    check(
        "last dereferenced UTF8 byte remains in the input",
        domain,
        z.And(highest < rem, highest <= 3, z.Implies(z.And(a == 13, rem == 1), step == 1)),
    )
    check("UTF8 unchecked full-width advance", domain, width <= rem, True)
    for i in (2, 3, 4):
        cp = a % (const[f"LOW_{7 - i}_BIT_MASK"] + 1)
        for v in (b, c, d)[: i - 1]:
            cp = cp * 64 + v % (const["LOW_6_BIT_MASK"] + 1)
        legal = z.And(
            shape,
            width == i,
            cp >= const[f"BYTE_{i}_BASE"],
            z.Or(cp < 0xD800, cp > 0xDFFF),
            cp <= const["UTF8_4_MAX"],
        )
        canonical = z.And(
            rem >= i,
            *[between(v, 128, 191) for v in (b, c, d)[: i - 1]],
            {
                2: between(a, 0xC2, 0xDF),
                3: z.And(
                    between(a, 0xE0, 0xEF),
                    z.Implies(a == 0xE0, b >= 0xA0),
                    z.Implies(a == 0xED, b < 0xA0),
                ),
                4: z.And(
                    between(a, 0xF0, 0xF4),
                    z.Implies(a == 0xF0, b >= 0x90),
                    z.Implies(a == 0xF4, b < 0x90),
                ),
            }[i],
        )
        check(
            f"UTF8 canonical {i}-byte boundaries, scalar and cursor",
            domain,
            z.And(legal == canonical, z.Implies(legal, z.And(step == i, probe == i))),
        )
    start, current, end, size = z.Ints("start current end size")
    # Back() may restore the start of lookahead, never the token start.
    check(
        "scan rank after committed prefix and Back or raw HASH fallback",
        z.And(0 <= start, start < current, current <= end, end <= size),
        z.And(*[between(size - p, 0, size - start - 1) for p in (current, end, start + 1)]),
    )


def stacks(check):
    i, n, level, event = z.Ints("i n level event")
    step = z.If(event == 0, 1, 2)
    domain = z.And(level >= 1, i >= 2 * level, between(event, -1, 1), i + step <= n)
    check(
        "nested comments preserve depth bound and close only outermost",
        domain,
        z.And(
            between(level + event, 0, (i + step) / 2),
            n - i - step < n - i,
            (level + event == 0) == z.And(level == 1, event == -1),
        ),
    )
    check("double comment pop", domain, level + 2 * event >= 0, True)
    # Opening offsets form the stack. Any prefix cell below the current
    # frame must survive both a recursive success and a failed unwind.
    calls = z.Array("calls", z.IntSort(), z.IntSort())
    h, j, nested, close = z.Ints("height j nested close")
    outer = z.Store(calls, h, i)
    inner = z.Store(outer, h + 1, nested)
    bounds = z.And(
        h >= 1,
        between(j, 0, h - 1),
        i > calls[h - 1],
        i >= 0,
        nested >= i + 2,
        close >= nested + 2,
        close < n,
    )
    check(
        "interpolation push, nested brace/string return, prefix restoration",
        bounds,
        z.And(
            inner[j] == calls[j],
            inner[h] == i,
            inner[h + 1] > inner[h],
            between(inner[h] + 2, i + 2, close),
            close + 1 <= n,
        ),
    )
    strings, holes, op = z.Ints("strings holes stack_event")
    # 1=enter string, 2=enter hole, 3=return hole, 4=return string.
    ok = z.And(
        holes >= 0,
        strings >= holes,
        z.Or(
            op == 1,
            z.And(op == 2, strings > holes),
            z.And(op == 3, holes > 0),
            z.And(op == 4, strings > holes),
        ),
    )
    ss = strings + z.If(op == 1, 1, z.If(op == 4, -1, 0))
    hh = holes + z.If(op == 2, 1, z.If(op == 3, -1, 0))
    check(
        "stringStarts and interpolations safe on entry and unwind",
        ok,
        z.And(ss >= hh, hh >= 0, z.Implies(op == 2, ss > 0)),
    )
    check("hole overwrites parent frame", bounds, z.Store(outer, h, nested)[h] == i, True)
    delim, run, tmp, left = z.Ints("delimiter run tmp left")
    # tmp starts just after the matching quote and probes a maximal # run.
    probe = z.And(
        between(delim, 1, 2**32 - 1),
        i >= 1,
        run >= 0,
        i + run <= n,
        tmp == i + delim - left,
        between(left, 0, delim),
        tmp <= i + run,
    )
    check(
        "raw delimiter probe invariant and termination",
        z.And(probe, tmp < i + run, left > 0),
        z.And(tmp + 1 <= n, left - 1 >= 0, tmp + 1 + (left - 1) == i + delim, left - 1 < left),
    )
    check(
        "raw closes iff sufficient hashes, surplus left untouched",
        z.And(probe, z.Or(tmp == i + run, left == 0)),
        z.And((left == 0) == (run >= delim), z.Implies(left == 0, tmp == i + delim)),
    )
    check(
        "raw accepts short fence",
        z.And(probe, tmp == i + run),
        z.Implies(run > 0, run >= delim),
        True,
    )


def numbers(lex, check):
    bases = {
        name: int(val)
        for name, val in re.findall(r"let (BIN|OCT|DEC|HEX)_BASE: Int64 = (\d+)", lex)
    }
    require(bases == {"BIN": 2, "OCT": 8, "DEC": 10, "HEX": 16}, "Radix constants changed")
    base, digit, acc, bits, limit = z.Ints("base digit acc bits limit")
    signed, negative = z.Bools("signed negative")
    widths = {}
    for kind in ("Integer", "Float"):
        widths[kind] = {
            int(s) for s in re.findall(r'suffix == "(\d+)"', body(lex, "Process" + kind + "Suffix"))
        }
    check(
        "integer and float suffix width sets",
        bits >= 0,
        z.And(
            one(bits, widths["Integer"]) == one(bits, [8, 16, 32, 64]),
            one(bits, widths["Float"]) == one(bits, [16, 32, 64]),
        ),
    )
    spelling = z.String("suffix")
    for kind in ("Integer", "Float"):
        raw = re.findall(r'suffix == "(\d+)"', body(lex, "Process" + kind + "Suffix"))
        accepts = one(spelling, raw)
        # Independent grammar, including length: 16, 32, 64 or integer 8.
        first, second = z.SubString(spelling, 0, 1), z.SubString(spelling, 1, 1)
        pair = z.Or(*[z.And(first == a, second == b) for a, b in ("16", "32", "64")])
        grammar = z.Or(
            z.And(z.Length(spelling) == 2, pair),
            z.And(kind == "Integer", z.Length(spelling) == 1, first == "8"),
        )
        check(
            f"{kind} suffix consumes exact spelling, no leading zeros or trailing junk",
            z.BoolVal(True),
            accepts == grammar,
        )
    # The lexer validates spelling and retains text. This is the contract
    # for a checked magnitude fold, not a claim that ProcessDigits folds it.
    limits = z.Or(
        *[
            z.And(bits == w, limit == z.If(signed, 2 ** (w - 1) - z.If(negative, 0, 1), 2**w - 1))
            for w in widths["Integer"]
        ]
    )
    for r in bases.values():
        domain = z.And(limits, between(acc, 0, limit), between(digit, 0, r - 1))
        safe = z.Or(acc < limit / r, z.And(acc == limit / r, digit <= limit % r))
        check(
            f"radix {r} exact overflow guard for u/i8..64 including signed minimum",
            domain,
            safe == (acc * r + digit <= limit),
        )
    check(
        "overflow guard omits remainder",
        z.And(limits, between(acc, 0, limit), between(digit, 0, 9)),
        (acc <= limit / 10) == (acc * 10 + digit <= limit),
        True,
    )
    # ProcessXdigit dispatches e/E and lowercase f before rejecting
    # out-of-base letters. Here digit is a candidate value after dispatch.
    radix = one(base, bases.values())
    bad = z.Or(z.And(base <= 10, digit <= 9, digit >= base), z.And(digit >= 10, base != 16))
    check(
        "digit cutoffs across binary, octal, decimal, hex",
        z.And(radix, between(digit, 0, 15)),
        bad == (digit >= base),
    )
    exp, nxt = z.Ints("folded_exp after_optional_minus")
    rejected = z.Or(
        z.And(base != 10, base != 16), z.And(exp == 101, base == 16), z.And(exp == 112, base == 10)
    )
    allowed = z.And(z.Not(rejected), nxt != 95, between(nxt, 48, 57))
    check(
        "decimal e / hex p, decimal exponent digit required",
        z.And(radix, one(exp, [101, 112]), between(nxt, 0, 127)),
        allowed
        == z.And(
            z.Or(z.And(base == 10, exp == 101), z.And(base == 16, exp == 112)), between(nxt, 48, 57)
        ),
    )
    # Lexical digit loop consumes each underscore or digit. An exponent
    # prefix (with optional minus) commits before the next digit scan.
    remain = z.Int("numeric_remaining")
    minus, extension = z.Bools("minus extension")
    consumed = z.If(extension, z.If(minus, 2, 1), 1)
    check(
        "numeric loop and exponent prefix progress",
        z.And(remain >= 1, z.Implies(z.And(extension, minus), remain >= 2)),
        between(remain - consumed, 0, remain - 1),
    )
    check(
        "eight-nibble UInt32 Unicode escape accumulator",
        z.And(between(acc, 0, 16**7 - 1), between(digit, 0, 15)),
        acc * 16 + digit < 2**32,
    )


def parsing(src, check):
    operators, right, none = tables(src)
    expected = {
        0: "",
        1: "PIPELINE COMPOSITION QUEST",
        2: "COALESCING",
        3: "OR",
        5: "AND",
        6: "BITOR",
        7: "BITXOR",
        8: "BITAND",
        9: "NOTEQ EQUAL",
        10: "LT GT LE GE IS AS",
        11: "RANGEOP CLOSEDRANGEOP",
        13: "LSHIFT RSHIFT",
        14: "ADD SUB",
        15: "MUL MOD DIV",
        16: "EXP",
    }
    reference = {k: p for p, group in expected.items() for k in group.split()}
    reference.update({k: 0 for k in operators if k.endswith("ASSIGN")})
    require(set(operators) == set(reference), "Operator vocabulary changed")
    a, b, c, t = z.Ints("previous incoming third token")
    kinds = list(operators)
    actual = z.Or(*[z.And(t == i, b == operators[k]) for i, k in enumerate(kinds)])
    check(
        f"live TokenKindIndex -> precedence for all {len(kinds)} operators",
        actual,
        z.And(*[z.Implies(t == i, b == reference[k]) for i, k in enumerate(kinds)]),
    )
    rank = lambda v: one(v, set(operators.values()))
    # Operators with the same binding power are equivalent. Total order
    # holds on the quotient by that equivalence, not on distinct spellings.
    check(
        "rank trichotomy, antisymmetry and transitivity",
        z.And(rank(a), rank(b), rank(c)),
        z.And(
            z.PbEq([(a < b, 1), (a == b, 1), (a > b, 1)], 1),
            z.Implies(z.And(a <= b, b <= a), a == b),
            z.Implies(z.And(a <= b, b <= c), a <= c),
        ),
    )
    initial = z.Bool("initial_dot")
    domain = z.And(actual, rank(a), z.Implies(initial, a == 0))
    rhs = one(t, [kinds.index(k) for k in right])
    diag = z.And(a == b, z.Not(initial), one(b, none))
    shift = z.Or(a < b, z.And(a == b, z.Or(rhs, z.And(initial, b == 0))))
    check(
        "Pratt shift, left reduction, non-associative diagnostic and initial DOT",
        domain,
        z.And(
            shift == z.Or(initial, a < b, z.And(a == b, one(b, [2, 16]))),
            diag == z.And(a == b, z.Not(initial), one(b, [0, 9, 10, 11])),
            z.Not(z.And(diag, shift)),
        ),
    )
    check("reduce all equal ranks", domain, shift == (a < b), True)
    nl, semi, prior, sub, quest, combined, usual = z.Bools("nl semi prior sub quest combined usual")
    separator = z.If(z.Or(nl, semi), True, prior)
    sees = z.If(z.And(prior, z.Or(sub, quest)), False, z.Or(combined, usual))
    check(
        "SkipNLOrSemi and newline veto including split ??",
        z.BoolVal(True),
        z.And(
            separator == z.Or(prior, nl, semi),
            z.Implies(z.And(prior, z.Or(sub, quest)), z.Not(sees)),
            z.Implies(z.And(z.Not(prior), combined), sees),
        ),
    )
    check(
        "combine split ?? before the newline veto",
        z.And(prior, quest, combined),
        sees == z.Or(combined, usual),
        True,
    )
    # Scan a run of separators then stop at the first ordinary token.
    # The loop's found bit is sticky even if Next resets newlineSkipped.
    before, count, total = z.Ints("before blanks total")
    first_nl = z.Bool("first_nl")
    found = z.Or(first_nl, count > 0)
    check(
        "separator loop retains the first NL or SEMI and makes progress",
        z.And(before >= 0, count >= 0, before + count < total, z.Or(nl, semi)),
        z.And(
            z.If(z.Or(nl, semi), True, found) == z.Or(first_nl, count + 1 > 0),
            between(total - (before + count + 1), 0, total - (before + count) - 1),
        ),
    )
    gt, empty, valid, multi, comma, confused, follow = z.Bools(
        "gt immediate_gt valid multi comma confused follow"
    )
    saved, probe, end = z.Ints("saved probe end")
    commit = z.Or(empty, z.And(gt, valid, z.Not(z.And(comma, multi, confused, z.Not(follow)))))
    resume = z.If(commit, probe, saved)
    check(
        "LT speculation, diagnosed <> and comparison redispatch",
        z.And(saved >= 0, probe > saved, probe <= end, z.Implies(empty, gt)),
        z.And(
            z.Implies(z.Not(gt), resume == saved),
            z.Implies(z.And(comma, multi, confused, z.Not(follow), z.Not(empty)), resume == saved),
            z.Implies(empty, resume == probe),
            between(z.If(commit, resume, resume + 1), saved + 1, end),
        ),
    )
    check(
        "failed LT probe forgets to rewind",
        z.And(saved >= 0, probe > saved, probe <= end, z.Not(gt), z.Not(empty)),
        probe == resume,
        True,
    )
    left, depth = z.Ints("tokens_left bracket_depth")
    target, consume, opening, closing = z.Bools("target consume opening closing")
    # A retained target leaves the loop. At END nested calls can only
    # unwind. Opening a pair spends a token before the recursive call.
    finished = z.Or(z.And(left == 0, depth == 0), z.And(depth == 0, target))
    delta = z.If(left == 0, -1, z.If(opening, 1, z.If(z.And(depth > 0, closing), -1, 0)))
    spent = z.If(z.And(left > 0, z.Or(z.Not(finished), consume, nl)), 1, 0)
    check(
        "ConsumeCommon, paired recursion, END unwind and retained target",
        z.And(left >= 0, depth >= 0),
        z.And(
            left >= spent,
            z.Implies(
                z.Not(finished),
                z.And(depth + delta >= 0, 2 * (left - spent) + depth + delta < 2 * left + depth),
            ),
            z.Implies(z.And(left > 0, depth == 0, target, nl), spent == 1),
        ),
    )
    # The outer loop has already peeked. With no input motion, its
    # cached lookahead prevents PeekView from resetting deadlocked.
    locked, advanced = z.Bools("deadlocked advanced")
    retry = z.And(left > 0, z.Not(locked))
    check(
        "DetectPrematureEnd allows at most one stationary retry",
        left >= 0,
        z.Implies(
            retry,
            2 * (left - z.If(advanced, 1, 0)) + z.If(advanced, 1, 0)
            < 2 * left + z.If(locked, 0, 1),
        ),
    )
    check(
        "stationary recovery retry without guard",
        left > 0,
        2 * (left - z.If(advanced, 1, 0)) < 2 * left,
        True,
    )


def run(src):
    checks = Checks()
    utf8(src[LEX], checks.check)
    stacks(checks.check)
    numbers(src[LEX], checks.check)
    parsing(src, checks.check)
    print(
        f"[PASS] Z3 {z.get_version_string()}  {checks.proofs} proofs, "
        f"{checks.controls} negative controls, timeout=15000 ms per query"
    )


if __name__ == "__main__":
    root = arguments()
    run(
        {p: (root / p).read_text(encoding="utf-8") for p in (LEX, TOK, EXPR, PAR + "ParserDiag.cj")}
    )
