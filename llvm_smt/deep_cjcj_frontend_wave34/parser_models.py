"""Token tables, speculative parse and recovery transitions."""

import json
import re
from z3 import And, Bool, Bools, If, Implies, Int, Ints, Not, Or
from core import check, condition, finding, one, path_for, pick, source, squash, unit, within

tok = unit("lex", "Tokens")
expr = unit("parse", "ParseExpr")
util = unit("parse", "ParserUtils")
atom = unit("parse", "ParseAtom")
parser = unit("parse", "Parser")


def names(s):
    return re.findall(r"TokenKind\.(\w+)", s)


T = {k: int(v) for k, v in re.findall(r"case TokenKind\.(\w+) => (\d+)", tok("TokenKindIndex"))}
tables = source(path_for("lex", "Tokens"))
prec = list(
    map(int, re.findall(r"(\d+)u8", tables.split("let TOKEN_TO_OPERATOR_PRECEDENCE:")[1].split("]")[0]))
)
spelling = json.loads("[" + tables.split("let TOKENS:")[1].split("[", 1)[1].split("\n]")[0] + "]")


def kinds(ns):
    return [T[k] for k in ns]


def precedence():
    p = expr("Precedence", "return TokenPrecedence(kind)")
    tok("TokenPrecedence", "TOKEN_TO_OPERATOR_PRECEDENCE[TokenKindIndex(kind)]")
    groups = {
        16: "EXP",
        15: "MUL MOD DIV",
        14: "ADD SUB",
        13: "LSHIFT RSHIFT",
        11: "RANGEOP CLOSEDRANGEOP",
        10: "LT GT LE GE IS AS",
        9: "EQUAL NOTEQ",
        8: "BITAND",
        7: "BITXOR",
        6: "BITOR",
        5: "AND",
        3: "OR",
        2: "COALESCING",
        1: "QUEST COMPOSITION PIPELINE",
    }
    spec = {T[k]: v for v, g in groups.items() for k in g.split()}
    actual = {i: prec[i] for i in T.values() if prec[i]}
    x, y = Ints("outer inner")
    domain = within(x, 0, max(T.values()))
    check(
        p,
        "parse_binding_table",
        "every token agrees with the operator hierarchy",
        "raise addition to multiplication rank",
        domain,
        lambda m: pick(x, {**actual, T["ADD"]: 15 if m else actual[T["ADD"]]}, 0) == pick(x, spec, 0),
    )
    assign = expr("IsAssignment", "case _ => false")
    assigns = kinds(names(assign))
    check(
        assign,
        "parse_assignment_class",
        "assignment classifier covers precisely assignment spellings at rank zero",
        "drop shift assignment",
        domain,
        lambda m: (
            one(x, assigns[:-1] if m else assigns)
            == And(
                pick(x, actual, 0) == 0,
                one(x, [i for k, i in T.items() if k == "ASSIGN" or k.endswith("_ASSIGN")]),
            )
        ),
    )
    parse = expr(
        "ParseExpr",
        "if (preP > curP) { return base }",
        "else if (preP == curP)",
        "CheckLeftExpression(preT, base, tok)",
        "preT.Begin().IsZero() && Precedence(tok.kind) == INVALID_PRECEDENCE",
        line=583,
    )
    right = kinds(re.findall(r"tok.kind != TokenKind\.(\w+)", parse.split("CheckLeftExpression")[1]))
    ops = actual.keys() | set(assigns)

    def bp(x):
        return pick(x, actual, 0)

    def consume(x, y, initial=False, drop=False, weak=False):
        return And(
            bp(x) <= bp(y) if not weak else bp(x) < bp(y),
            Or(bp(x) != bp(y), one(y, right[1:] if drop else right), And(initial, bp(y) == 0)),
        )

    # Quantify over actual tokens, compress equal ranks for comparisons.
    check(
        parse,
        "parse_right_ties",
        "only power and coalescing recurse on equal real ranks",
        "remove coalescing exception",
        one(x, ops),
        lambda m: consume(x, x, drop=m) == one(x, kinds(["EXP", "COALESCING"])),
    )
    check(
        parse,
        "parse_initial_assignment",
        "rank zero assignments start only under the initial sentinel",
        "treat nested predecessor as initial",
        one(y, assigns),
        lambda m: And(consume(T["DOT"], y, True), Not(consume(T["ASSIGN"], y, m))),
    )
    check(
        parse,
        "parse_binding_direction",
        "unequal ranks recurse exactly on the tighter operator",
        "reverse precedence comparison",
        And(one(x, ops), one(y, ops), bp(x) != bp(y)),
        lambda m: (consume(y, x) if m else consume(x, y)) == (bp(y) > bp(x)),
    )
    non = unit("parse", "ParserDiag")("IsNoneAssociative", "let prec = Precedence(kind)")
    ranks = [prec[T[k]] for k in names(non)]
    left = expr(
        "CheckLeftExpression", "IsNoneAssociative(tok.kind) && !base.hasBroken", "DiagNoneAssociativeOp"
    )
    check(
        left,
        "parse_chain_diagnostics",
        "nonassociative equal ranks stop and diagnose unbroken chains",
        "omit relational rank",
        one(x, ops),
        lambda m: (
            And(one(bp(x), ranks[:-1] if m else ranks), Not(consume(x, x)))
            == one(x, assigns + kinds("LT GT LE GE IS AS RANGEOP CLOSEDRANGEOP EQUAL NOTEQ".split()))
        ),
    )
    see = expr(
        "SeeingExprOperator",
        "newlineSkipped &&",
        "IsCompoundAssign(token.kind)",
        "token.kind == TokenKind.ASSIGN",
    )
    excluded = kinds(names(see.split("return false")[0]))
    nl = Bool("skipped")
    check(
        see,
        "parse_newline_gate",
        "ordinary operators except minus and question survive a line break",
        "ignore second newline exception",
        And(domain, nl),
        lambda m: (
            And(Not(one(x, excluded[:1] if m else excluded)), Or(bp(x) != 0, one(x, assigns)))
            == one(x, ops - {T["QUEST"], T["SUB"]})
        ),
    )
    pattern = Bool("letPattern")
    parse.require(
        "curP < Precedence(TokenKind.RANGEOP) && tok.kind != TokenKind.AND && tok.kind != TokenKind.OR"
    )
    check(
        parse,
        "parse_let_cut",
        "let-pattern expression stops below range while condition permits logical joins",
        "also stop at range",
        one(x, ops),
        lambda m: (
            And(bp(x) < prec[T["RANGEOP"]] + int(m), Or(pattern, Not(one(x, kinds(["AND", "OR"])))))
            == And(pick(x, spec, 0) < 11, Or(pattern, Not(one(x, kinds(["AND", "OR"])))))
        ),
    )


def combined():
    body = util("CombinedKind")
    cases = [
        (kinds(names(seq)), T[name])
        for seq, name in re.findall(r"SeeingCombinator\(\[(.*?)\]\)\)\s*\{\s*return TokenKind\.(\w+)", body)
    ]
    a, b, c = seq = Ints("a b c")

    def choose(m):
        result = -1
        for prefix, op in reversed(sorted(cases, key=lambda e: len(e[0])) if m else cases):
            result = If(And(*[x == k for x, k in zip(seq, prefix)]), op, result)
        return result

    check(
        body,
        "parse_combined_priority",
        "longest matching greater-than operator wins",
        "try short prefix first",
        a == T["GT"],
        lambda m: And(
            *[
                Implies(
                    And(*[x == k for x, k in zip(seq, pr)]),
                    pick(choose(m), {op: len(p) for p, op in cases}) >= len(pr),
                )
                for pr, _ in cases
            ]
        ),
    )
    skip = util("SkipAmbiguousToken", "while (index < consumed)", "Next()", "index++")
    long, short = skip.nums(r"=> (\d)")
    tok("Len", "TOKENS[TokenKindIndex(tokenKind)].size")
    check(
        skip,
        "parse_combined_width",
        "consumed token count matches lexer spelling and combinator sequence",
        "truncate triple to a pair",
        choose(False) != -1,
        lambda m: And(
            *[
                Implies(
                    choose(False) == op,
                    And(
                        If(op == T["RSHIFT_ASSIGN"], long - int(m), short) == len(pr),
                        len(pr) == len(spelling[op]),
                    ),
                )
                for pr, op in cases
            ]
        ),
    )
    sc = util(
        "SeeingCombinator",
        "ahead.size + 1 < kinds.size",
        "token.Begin().line != previous.Begin().line",
        "previous = token",
    )
    stride = sc.num(r"previous.Begin\(\).column \+ (\d)")
    l0, l1, l2 = Ints("line0 line1 line2")
    check(
        sc,
        "parse_combinator_contiguous",
        "three-token acceptance implies a contiguous single line",
        "omit second line test",
        And(l0 == l1, b == a + stride, c == b + stride),
        lambda m: Implies(Or(m, l2 == l1), And(l2 == l0, c == a + 2)),
    )
    check(
        sc,
        "parse_combinator_probe",
        "every chained lookahead index fits the fetched suffix",
        "allow one missing token",
        And(a >= 1, b >= 0, c >= 1, c < a),
        lambda m: Implies(b + 1 + int(m) >= a, within(c - 1, 0, b - 1)),
    )


def generic():
    follow = expr(
        "IsLegFollowForGenArgInExprWithComma",
        "Seeing(followedCommas[1])",
        "newlineSkipped && SeeingAny",
        "CombinedKind().isSome()",
    )
    ban, allow = [kinds(names(s)) for s in re.findall(r"SeeingAny\(\s*\[(.*?)\]", follow)]
    args = atom(
        "ParseTypeArguments",
        "!Skip(TokenKind.GT) && !out.isEmpty()",
        "ty.astKind == ASTKind.INVALID_TYPE",
        "IsExprFollowedComma(ek) && TypeArgsMaybeConfusedWithExprWithComma(out) && !IsLegFollowForGenArgInExprWithComma(ek)",
        line=414,
    )
    cnt = expr("TypeArgsMaybeConfusedWithExprWithComma", "return false")
    threshold = cnt.num(r"typeArgs.size <= (\d)")
    t, n = Ints("next argc")
    nl, comma, confused, gt, bad, combined = Bools("nl comma ambiguous closed invalid combined")
    rank = pick(t, {i: prec[i] for i in T.values() if prec[i]}, 0)

    def legal(m=False):
        return Or(
            t == T["RPAREN"], And(Not(And(nl, one(t, ban), not m)), Or(one(t, allow), combined, rank != 0))
        )

    def accept(delta=0, no_gt=False):
        clause = squash(args).split("if (IsExprFollowedComma")[1].split(") {")[0]
        ambiguous = condition(
            "IsExprFollowedComma" + clause,
            {
                "IsExprFollowedComma(ek)": comma,
                "TypeArgsMaybeConfusedWithExprWithComma(out)": And(n > threshold + delta, confused),
                "IsLegFollowForGenArgInExprWithComma(ek)": legal(),
            },
        )
        return And(Or(gt, no_gt), n > 0, Not(bad), Not(ambiguous))

    check(
        follow,
        "parse_generic_newline",
        "newline veto dominates postfix and operator follow sets",
        "run allow list before veto",
        And(nl, one(t, ban)),
        lambda m: Not(legal(m)),
    )
    check(
        cnt,
        "parse_single_generic",
        "single valid argument is independent of comma lookahead",
        "apply ambiguity test at one",
        And(n == 1, gt, Not(bad), comma),
        lambda m: accept(-int(m)),
    )
    check(
        args,
        "parse_missing_angle",
        "nonempty generic candidates require closing angle and valid types",
        "commit without greater-than",
        And(n >= 1, Or(Not(gt), bad)),
        lambda m: Not(accept(no_gt=m)),
    )
    ref = atom(
        "ParseRefExpr",
        "if (!Seeing(TokenKind.LT))",
        "if (parsed[0])",
        "diag.Commit()",
        "diag.ClearTransaction()",
        "scope.ResetParserScope()",
        line=380,
    )
    x, y = Ints("checkpoint after")
    check(
        ref,
        "parse_less_rollback",
        "ambiguous comma list without legal follow restores less-than cursor",
        "omit scope reset",
        And(y > x, comma, n > 1, confused, Not(legal()), gt, Not(bad)),
        lambda m: If(Or(accept(), m), y, x) == x,
    )
    member = expr(
        "ParseMemberAccess",
        "if (parsed[0])",
        "diag.Commit()",
        "diag.ClearTransaction()",
        "scope.ResetParserScope()",
    )
    # Commit only when the shared parser accepts a nonempty candidate.
    check(
        member,
        "parse_member_commit",
        "member and bare-reference speculation commit under identical follow conditions",
        "ignore ambiguity on member access",
        And(gt, Not(bad), n >= 1, y > x),
        lambda m: If(Or(m, accept()), y, x) == If(accept(), y, x),
    )
    commaTable = util("LookupExprsFollowedCommas")
    contexts = re.findall(r"Some\(\(TokenKind\.(\w+), TokenKind\.(\w+)\)\)", commaTable)
    opens = {
        T[a]: T[b]
        for b, a in re.findall(
            r"kind == TokenKind\.(\w+)\) \{\s*return TokenKind\.(\w+)", util("LookupMatchingOpenBracket")
        )
    }
    check(
        commaTable,
        "parse_generic_context",
        "every generic comma context terminates at the matching bracket",
        "terminate arrays with a parenthesis",
        within(x, 0, len(contexts) - 1),
        lambda m: (
            pick(pick(x, {i: T[a] for i, (a, b) in enumerate(contexts)}), opens)
            == pick(x, {i: T["RPAREN" if m and a == "LSQUARE" else b] for i, (a, b) in enumerate(contexts)})
        ),
    )
    reset = parser(
        "ResetParserScope", "ref.lexer.Reset()", "ref.bracketsStack.clear()", "ref.bracketsStack.add(bracket)"
    )
    fields = re.findall(r"ref\.(\w+) = (\w+)", reset)
    init = parser("ParserScope.init", "parser.lexer.SetResetPoint()")
    save = dict(re.findall(r"(old\w+) = parser\.(\w+)", init))
    old = {k: Int(k) for k, _ in fields}
    # Distinct abstract field IDs mapped to arbitrary before/after states.
    # Query an arbitrary field through the actual two assignment tables.
    field = Int("field")

    def restore(m):
        return pick(
            field,
            {i: old[save[v] if not m or k != "lookView" else "lastView"] for i, (k, v) in enumerate(fields)},
        )

    check(
        reset,
        "parse_snapshot",
        "scope restores lookahead and both token histories with newline state",
        "restore last token into lookahead",
        within(field, 0, 3),
        lambda m: (
            restore(m)
            == If(
                field == 0,
                old["lookView"],
                If(field == 1, old["lastView"], If(field == 2, old["lastNonNLView"], old["newlineSkipped"])),
            )
        ),
    )
    parser("PeekView", "firstNLPosition = lookView.Begin()")
    if "firstNLPosition" in reset or "firstNLPosition" in init:
        raise ValueError("recheck newline witness")
    finding(
        "speculative_newline",
        And(x == 2, y == 4, nl, If(nl, y, x) != x),
        oldLine=x,
        restoredLine=y,
        newlineSkipped=nl,
    )


def brackets():
    pairs = util("LookupMatchingOpenBracket", "return TokenKind.ILLEGAL")
    table = {
        T[a]: T[b] for a, b in re.findall(r"kind == TokenKind\.(\w+)\) \{\s*return TokenKind\.(\w+)", pairs)
    }
    skip = util("SkipPairedBrackets")
    reverse = {
        T[a]: T[b]
        for a, b in re.findall(
            r"Seeing\(TokenKind\.(\w+)\).*?ConsumeUntil\(TokenKind\.(\w+), targetTokenConsumed: false",
            skip,
            re.S,
        )
    }
    x, y, z, i, n = Ints("top middle bottom i size")
    check(
        skip,
        "parse_bracket_inverse",
        "all recovery targets invert the opener table",
        "send square to paren",
        one(x, reverse),
        lambda m: pick(pick(x, {**reverse, T["LSQUARE"]: T["RPAREN"] if m else T["RSQUARE"]}), table) == x,
    )
    peek = parser(
        "PeekView",
        "bracketsStack.add(lookView.kind)",
        "matchingBracket == bracketsStack[bracketsStack.size - 1]",
        "bracketsStack.remove(at: bracketsStack.size - 1)",
    )
    opens = kinds(names(peek.split("bracketsStack.add")[0])[1:])
    check(
        peek,
        "parse_stack_balance",
        "open followed by matching close restores depth and mismatch never pops",
        "pop on every closing token",
        And(one(x, reverse), one(y, table), n >= 0),
        lambda m: (
            n + If(one(x, opens), 1, 0) - If(Or(m, pick(y, table) == x), 1, 0)
            == If(y == pick(x, reverse), n, n + 1)
        ),
    )
    r = util(
        "CanMatchBracketInStack",
        "bracketIndex--",
        "bracketsStack.size > bracketIndex",
        "bracketsStack.remove(at: bracketIndex)",
    )
    target = Int("wanted")

    def depth(m):
        j = If(x == target, 2, If(y == target, 1, If(z == target, 0, -1)))
        return If(j < 0, 3, j + int(m))

    check(
        r,
        "parse_recovery_nearest",
        "three-deep recovery removes through nearest match or preserves stack",
        "leave matched opener",
        And(*[one(v, reverse) for v in (x, y, z, target)]),
        lambda m: And(
            *[
                Implies(
                    depth(m) == j,
                    And(
                        *[v != target for v in [z, y, x][j + 1 :]],
                        ([z, y, x][j] == target if j < 3 else And(x != target, y != target, z != target)),
                    ),
                )
                for j in range(4)
            ]
        ),
    )
    common = util(
        "ConsumeCommon",
        "Seeing(TokenKind.END)",
        "return (false, resultFlag)",
        "SkipPairedBrackets()",
        "Next()",
        "return (true, resultFlag)",
    )
    before, after = Ints("before afterNested")
    check(
        common,
        "parse_recovery_rank",
        "each continuing recovery step reduces remaining input even after nested skip",
        "omit outer advance",
        And(before > 0, within(after, 0, before)),
        lambda m: If(after > 0, after - 1 + int(m), 0) < before,
    )
    probe = util(
        "TryConsumeUntilAny",
        "index == 0",
        "ahead[index - 1]",
        "location = index",
        "while (location > 0)",
        "location--",
    )
    limit = probe.num(r"LookAheadViewsSkipNL\((\d)\)")
    check(
        probe,
        "parse_recovery_lookahead",
        "bounded search finds first target and cannot over-consume",
        "keep last match",
        And(one(x, [0, 1]), one(y, [0, 1]), one(z, [0, 1]), x + y + z > 0),
        lambda m: (
            If(And(m, z == 1), limit, If(x == 1, 0, If(y == 1, 1, limit)))
            == If(x + y == 0, 2, If(x == 0, 1, 0))
        ),
    )
    control = util(
        "TargetTokenConsumedControl",
        "if (seeingNL)",
        "else if (targetTokenConsumed)",
        "newlineSkipped = true",
    )
    flag, nl, take = Bools("previousNL nl take")
    check(
        control,
        "parse_recovery_newline",
        "target newline consumed once even when requested twice and remembered",
        "make branches independent",
        n > 0,
        lambda m: And(
            If(nl, 1, 0) + If(And(take, Or(m, Not(nl))), 1, 0) == If(Or(nl, take), 1, 0),
            If(nl, True, flag) == Or(nl, flag),
        ),
    )


def prove():
    precedence()
    combined()
    generic()
    brackets()
