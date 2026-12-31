#!/usr/bin/env python3
"""Executable, source-pinned refinement checks. See FINDINGS.md for proof domains."""

import os

os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())
import hashlib
import json
import re
from collections import Counter, deque
from itertools import combinations, product
from pathlib import Path

import z3 as z

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("CJCJ_ROOT", "/root/cj_build/wt_010_cjcj"))
SRC = {}
COUNTS = Counter()
GROUPS = set()


def require(ok, why):
    if not ok:
        raise AssertionError(why)


def load_sources():
    manifest = json.loads((HERE / "anchors.json").read_text())
    require(manifest["repo"] == "cjcj", "wrong repository")
    uncovered = Counter()
    symbols = 0
    for a in manifest["anchors"]:
        parts = Path(a["file"]).parts
        require(
            len(parts) == 4
            and parts[0] == "packages"
            and parts[2] == "src"
            and a["repo"] == "cjcj"
            and a["model"] == "run.py",
            a,
        )
        name = parts[1] + "/" + Path(parts[3]).stem
        require(name not in SRC and not name.endswith("_test"), name)
        raw = (ROOT / a["file"]).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == a["sha256"], f"source drift: {name}")
        SRC[name] = raw.decode()
        lines = SRC[name].splitlines()
        require(a["symbols"] and set(a["symbols"]) == set(a["lines"]), name)
        for sym, line in a["lines"].items():
            pattern = r"\b(?:func|enum|interface|class|struct|let|const)\s+" + re.escape(sym) + r"\b"
            require(re.search(pattern, lines[line - 1]), f"{name}:{line} {sym}")
            symbols += 1
        GROUPS.add(a["proof"])
        if a["previously_uncovered"]:
            uncovered[parts[1]] += 1
    require(
        set(uncovered) == {"lex", "parse", "ast", "macro", "frontend", "driver", "modules"}
        and sum(uncovered.values()) >= 40,
        uncovered,
    )
    print(
        f"[anchors] {len(SRC)} files, {symbols} declarations, {sum(uncovered.values())} new", dict(uncovered)
    )


def ordered(key, *terms):
    """Check branch/statement order against the pinned source."""
    start = 0
    for term in terms:
        i = SRC[key].find(term, start)
        require(i >= 0, f"{key}: missing or reordered {term!r}")
        start = i + len(term)


def table(key, typ):
    entries = re.findall(r"case " + typ + r"\.(\w+) => (\d+)\b", SRC[key])
    result = {k: int(v) for k, v in entries}
    require(entries and sorted(result.values()) == list(range(len(entries))), typ)
    return result


def check(name, domain, invariant, kind="proof", show=()):
    """Nonempty domain and UNSAT negation, or a required concrete SAT witness."""
    s = z.Solver()
    s.set(timeout=10000)
    s.add(domain)
    require(s.check() == z.sat, name + " empty/unknown domain")
    s.add(z.Not(invariant))
    answer = s.check()
    if kind == "proof":
        require(
            answer == z.unsat,
            f"{name}: {answer} " + (str(s.model()) if answer == z.sat else s.reason_unknown()),
        )
        print("[UNSAT]", name)
    else:
        require(answer == z.sat, name + " expected a violation, got " + str(answer))
        m = s.model()
        print(f"[SAT {kind}]", name, {str(v): str(m.eval(v, model_completion=True)) for v in show})
    COUNTS[kind] += 1


def mutant(name, domain, prop, *variables):
    check(name, domain, prop, "mutant", variables)


def finding(name, domain, prop, *variables):
    check(name, domain, prop, "finding", variables)


def explore(name, initial, successors, invariant, targets, broken=False):
    """Exhaust a finite transition relation. Keep shortest traces for counterexamples."""
    q = deque([initial])
    seen = {initial: ()}
    hits = set()
    edges = 0
    while q:
        state = q.popleft()
        trace = seen[state]
        if not invariant(state):
            require(broken, (name, state, trace))
            print("[trace mutant]", name, " -> ".join(trace))
            COUNTS["mutant"] += 1
            return
        for label, test in targets.items():
            if test(state):
                hits.add(label)
        for event, nxt in successors(state):
            edges += 1
            if nxt not in seen:
                seen[nxt] = trace + (event,)
                q.append(nxt)
    require(
        not broken and hits == set(targets) and edges, (name, "missing witnesses", targets.keys() - hits)
    )
    print(f"[BFS] {name} {len(seen)} states, {edges} edges, {len(hits)} targets")
    COUNTS["machines"] += 1


def operators():
    idx = table("lex/Tokens", "TokenKind")
    src = SRC["lex/Tokens"]
    prec = [
        int(x) for x in re.findall(r"(\d+)u8", src.split("TOKEN_TO_OPERATOR_PRECEDENCE:")[1].split("]")[0])
    ]
    tokens = re.findall(r'"([^"]*)"', src.split("let TOKENS:")[1].split("\n]")[0])
    require(len(prec) >= len(idx) and len(tokens) == len(idx) < 256, "token domains")
    ann = table("lex/AnnotationToken", "AnnotationTokenKind")
    literals = re.findall(r'"(\w*)"', SRC["lex/AnnotationToken"].split("let ANNOTATION_TOKENS:")[1])
    require(
        all(literals[i] == (k.lower() if k != "ILLEGAL" else "") for k, i in ann.items()),
        "annotation spelling",
    )
    ctx = table("parse/ParserTypes", "ExprKind")
    require(len({ctx[k] for k in ("ALL", "LET_PATTERN", "VAR_INIT", "INDEX_EXPR")}) == 4, "context alias")
    ordered(
        "parse/Token",
        "kind == TokenKind.END",
        "'<EOF>'",
        "kind == TokenKind.NL",
        "'<NL>'",
        "TokenKindLiteral(kind)",
        "kind == TokenKind.AS || kind == TokenKind.IS",
    )
    ordered(
        "parse/ParseExpr",
        "curP < Precedence(TokenKind.RANGEOP)",
        "preP > curP",
        "preP == curP",
        "CheckLeftExpression",
        "tok.kind != TokenKind.COALESCING && tok.kind != TokenKind.EXP",
        "preT.Begin().IsZero()",
        "ParseExprWithRightExprOrType",
        "ParseExpr(tok, ek: ek)",
        "expr.end = rightExpr.end",
    )
    # Independent spelling ladder, weakest first. AS/IS consume types, QUEST has a
    # special suffix path. Only check their table entries, not binary trees.
    ladder = {
        1: "|> ~> ?",
        2: "??",
        3: "||",
        5: "&&",
        6: "|",
        7: "^",
        8: "&",
        9: "!= ==",
        10: "< > <= >= is as",
        11: ".. ..=",
        13: "<< >>",
        14: "+ -",
        15: "* % /",
        16: "**",
    }
    spec = {op: level for level, ops in ladder.items() for op in ops.split()}
    require({tokens[i]: prec[i] for i in idx.values() if prec[i]} == spec, "operator ladder")
    assignments = re.findall(
        r"TokenKind\.(\w+)", SRC["parse/ParseExpr"].split("func IsAssignment(")[1].split("=> true")[0]
    )
    require(
        set(assignments) == {k for k in idx if k.endswith("ASSIGN")} and len(assignments) == 14,
        "assignment family",
    )
    for k in assignments:
        require(prec[idx[k]] == 0, k)
        spec[tokens[idx[k]]] = 0
    non = re.findall(
        r"Precedence\(TokenKind\.(\w+)\)",
        SRC["parse/ParserDiag"].split("func IsNoneAssociative")[1].split("}")[0],
    )
    levels = {prec[idx[k]] for k in non}
    require(levels == {0, 9, 10, 11}, levels)
    ops = [
        (k, tokens[i], prec[i])
        for k, i in idx.items()
        if tokens[i] in spec and k not in ("AS", "IS", "QUEST")
    ]
    for (_, a, p), (bkind, b, q) in product(ops, repeat=2):
        # Decision in ParseExpr(a) on lookahead b, valid LHS, nonzero operator position.
        decision = (
            "diag"
            if p == q and q in levels
            else ("return" if p > q or (p == q and bkind not in ("EXP", "COALESCING")) else "shift")
        )
        expected = "shift" if spec[a] < spec[b] else "return"
        if spec[a] == spec[b]:
            expected = "diag" if spec[b] in (0, 9, 10, 11) else "shift" if b in ("**", "??") else "return"
        require(decision == expected, (a, b))
    print("[finite]", len(ops) ** 2, "ordered operator pairs and", len(ann), "annotation tokens")
    # The condition and let-pattern barriers precede the usual climbing test.
    conditions = re.findall(
        r"ExprKind\.(\w+)", SRC["parse/ParseExpr"].split("func IsConditionExpr(")[1].split("}")[0]
    )
    require(set(conditions) == {k for k in ctx if "COND" in k}, conditions)
    for context, (kind, op, priority), destructor in product(ctx, ops, (False, True)):
        barrier = priority < prec[idx["RANGEOP"]] and (
            context == "LET_PATTERN" or (context in conditions and destructor and kind not in ("AND", "OR"))
        )
        allowed = spec[op] >= 11
        if context != "LET_PATTERN":
            allowed |= "COND" not in context or not destructor or op in ("&&", "||")
        require(barrier != allowed, (context, op))
    p, q = z.Ints("parent incoming")
    right, root = z.Bools("right_assoc initial_dot")
    domain = z.And(p >= 0, p <= 16, q >= 0, q <= 16, right == z.Or(q == 16, q == 2), z.Implies(root, p == 0))
    shift = z.Not(z.Or(p > q, z.And(p == q, z.Not(right), z.Not(z.And(root, q == 0)))))
    check(
        "climbing including initial assignment exception",
        domain,
        shift == z.Or(root, p < q, z.And(p == q, right)),
    )
    mutant("make exponentiation left associative", z.And(domain, p == 16, q == 16), (p < q) == shift, p, q)
    # Macro splitting and parser recombination on adjacent byte tokens.
    comb = re.findall(
        r"SeeingCombinator\(\[(.*?)\]\)\) \{\s*return TokenKind\.(\w+)",
        SRC["parse/ParserUtils"].split("func CombinedKind")[1].split("func CombinedView")[0],
    )
    split = SRC["macro/MacroEvaluation"].split("func ProcessCombinedToken")[1]
    require(len(comb) == 4 and comb[0][1] == "RSHIFT_ASSIGN", "longest match")
    for parts, key in comb:
        fields = re.findall(r"TokenKind\.(\w+)", parts)
        body = split.split("token.kind == TokenKind." + key + ")")[1].split("}")[0]
        pieces = re.findall(
            r'newTokens.add\(Token\(TokenKind\.(\w+), "(.)", token.Begin\(\)(?: \+ (\d))?, token.Begin\(\) \+ (\d)',
            body,
        )
        require(
            pieces == [(k, tokens[idx[k]], str(i) if i else "", str(i + 1)) for i, k in enumerate(fields)]
            and "".join(t[1] for t in pieces) == tokens[idx[key]],
            key,
        )


def interpolation():
    ordered(
        "lex/Lexer",
        "func ScanStringOrJString",
        "ProcessEscape(",
        "&& !isJString",
        "ProcessStringInterpolation(",
        "func ScanInterpolationString(",
        "interpolations.add(",
        "interpolations.remove(",
        "func ScanInterpolationStringLiteralHoleBalancedTextString",
        "ScanMultiLineString(pCurrent, needStringParts: false)",
        "ScanMultiLineRawString(pCurrent, allowNewline: allowNewline)",
        "Int64(b'{')",
        "Int64(endingChar)",
        "ProcessInterpolationStringLiteralLineBreak",
        "ScanInterpolationStringLiteralHoleComment",
        "StringPartKind.EXPR, input[begin..pCurrent + 1]",
        "begin = pCurrent + 1",
        "func ScanMultiLineComment",
        "lex_unterminated_block_comment",
    )
    ordered("lex/LexerDiag", "range: BasicRange", "DiagnoseRefactor(kind, range).Emit()")
    ordered(
        "parse/ParseAtom",
        "if (!hasInterpolation)",
        "strExpr.strParts.add(part)",
        "strExpr.strPartExprs.add(partLit)",
        "strExpr.strPartExprs.add(ParseInterpolationExpr(part))",
        "lit.siExpr = strExpr",
        "ret.dollarPos = part.begin",
    )
    restore = re.findall(
        r"(lexer|newlineSkipped|lastNonNLView|lastView|lookView) = (\w+)",
        SRC["parse/ParseAtom"].split("let currentLexer = lexer")[1].split("let block = ret.block")[0],
    )
    saved = [
        ("lexer", "currentLexer"),
        ("newlineSkipped", "hasSkippedNewline"),
        ("lastNonNLView", "currentLastNoneNLToken"),
        ("lastView", "currentLastToken"),
        ("lookView", "currentLookahead"),
    ]
    require(restore[1:] == saved * 2, "parser state restoration")
    # Single-byte text, escapes and complete ASCII holes. The oracle locates
    # unescaped holes by slash parity instead of consuming escape pairs.
    ordered(
        "parse/ParseAtom",
        "token.kind == TokenKind.STRING_LITERAL || token.kind == TokenKind.MULTILINE_STRING",
        "return ProcessStringInterpolation",
        "StringKind.JSTRING",
        "StringKind.MULTILINE_RAW",
    )
    marker = "$" + "{x}"
    for atoms in product(("a", chr(92), marker), repeat=5):
        content = "".join(atoms) + "z"
        for mode in ("string", "multiline", "J", "raw"):
            parts, holes = [], []
            i = begin = 0
            while i < len(content):
                if content[i] == chr(92) and mode != "raw":
                    i += 2
                elif mode in ("string", "multiline") and content.startswith(marker, i):
                    if i > begin or (mode == "multiline" and i == 0):
                        parts.append((begin, i))
                    holes.append(i)
                    parts.append((i, i + len(marker)))
                    i += len(marker)
                    begin = i
                else:
                    i += 1
            parts.append((begin, len(content)))
            oracle = [
                j
                for j in range(len(content))
                if content.startswith(marker, j) and (j - len(content[:j].rstrip(chr(92)))) % 2 == 0
            ]
            require(holes == ([] if mode in ("J", "raw") else oracle), (mode, content))
            require("".join(content[a:b] for a, b in parts) == content, parts)
            # A normalized literal with a siExpr is rejected as an asm template.
            require((not holes) == (mode in ("J", "raw") or not oracle), "asm template")

    # Each atom is one completed subscan. D contains the outer opening brace.
    # A quoted brace consumes source bytes without contributing to balance.
    def step(s, broken):
        multi, d, bal, left, block, result = s
        if result:
            return
        yield "EOF", (multi, d, bal, left, block, "error")
        if not left:
            return
        for atom in ("{", "}", "quoted }", "raw }", "/*", "*/", "NL", "text"):
            b, new, outcome = block, d, ""
            if atom == "NL" and not multi:
                outcome = "error"
            elif atom == "/*":
                b += 1
            elif block:
                b -= int(atom == "*/")
            elif atom == "{":
                new += 1
            elif atom == "}" or (broken and atom == "quoted }"):
                new -= 1
                if new == 0:
                    outcome = "closed"
            ghost = bal + (int(atom == "{") - int(atom == "}")) * int(block == 0)
            yield atom, (multi, new, ghost, left - 1, b, outcome)

    for multi in (False, True):
        init = (multi, 1, 1, 7, 0, "")
        valid = lambda s: s[1] == s[2] and s[1] >= 0 and (s[5] == "closed") == (s[2] == 0)
        explore(
            "hole multiline=" + str(multi),
            init,
            lambda s: step(s, False),
            valid,
            {
                "nested": lambda s: s[1] > 2 and s[4] > 1,
                "closed": lambda s: s[5] == "closed",
                "unterminated": lambda s: s[5] == "error" and s[4] > 0,
            },
        )
    explore("count quoted closing brace", init, lambda s: step(s, True), valid, {}, True)
    start, dollar, close, limit, depth, delta = z.Ints("start dollar close limit depth delta")
    span = z.And(0 <= start, start <= dollar, dollar + 2 <= close, close < limit)
    end = close + 1
    check(
        "STR plus EXPR partitions bytes, including empty prefix",
        span,
        z.And(
            dollar - start + end - dollar == end - start,
            end <= limit,
            limit - end < limit - start,
            end - dollar >= 3,
        ),
    )
    check(
        "recursive brace balance inductive step",
        z.And(depth >= 1, delta >= -1, delta <= 1),
        z.And(depth + delta >= 0, (depth + delta == 0) == z.And(depth == 1, delta == -1)),
    )
    mutant(
        "exclude closing brace from EXPR",
        span,
        dollar - start + close - dollar == end - start,
        dollar,
        close,
    )
    # The single-line policy reaches raw strings but not triple-quoted literals.
    nl, triple, outer_multi = z.Bools("contains_nl triple outer_multiline")
    accepted = z.Or(outer_multi, z.Not(nl), triple)
    finding(
        "F1 nested literal newline policy",
        z.And(nl, z.Not(outer_multi)),
        z.Not(accepted),
        triple,
        nl,
        outer_multi,
    )
    kinds = table("ast/ASTKind", "ASTKind")
    checks = re.findall(r"checkFuncMap.add\(\{ node: Node => Check(\w+)\(", SRC["parse/ASTChecker"])
    for k, number in kinds.items():
        if number < len(checks):
            require(checks[number].upper().replace("TRAILING", "TRAIL") == k.replace("_", ""), k)
    for k, fn in (
        ("INTERPOLATION_EXPR", "InterpolationExpr"),
        ("STR_INTERPOLATION_EXPR", "StrInterpolationExpr"),
        ("BINARY_EXPR", "BinaryExpr"),
        ("MACRO_EXPAND_EXPR", "MacroExpandExpr"),
    ):
        ordered("ast/Walker", f"case {kinds[k]}u8 => walk{fn}Children")
    missing = {k for k, n in kinds.items() if n >= len(checks)}
    require(missing == {"EXCLAVE_EXPR", "INLINE_ASM_EXPR", "GLOBAL_ASM_DECL"}, missing)
    ast_index = z.Int("ast_index")
    finding(
        "F2 AST checker dispatch coverage",
        z.And(ast_index >= 0, ast_index < len(kinds)),
        ast_index < len(checks),
        ast_index,
    )
    ordered(
        "ast/Walker",
        "interpolation.block",
        "strInterpolation.strPartExprs",
        "walkChild(exprValue)",
        "wkI46 += 1",
    )
    ordered(
        "parse/AttachComment",
        "VisitToken(e.dollarPos)",
        "VisitChild(e.block)",
        "for (part in e.strPartExprs)",
        "VisitChild(part)",
    )
    ordered(
        "parse/ASTHasher",
        "SuperHash(ie.dollarPos",
        "SuperHash(ie.block",
        "SuperHash(sie.strParts",
        "SuperHash(sie.strPartExprs",
    )
    n, i, j = z.Ints("parts visited child_count")
    check(
        "part/AST zip and traversal rank (fixed list)",
        z.And(i >= 0, i < n, j == i),
        z.And(j + 1 == i + 1, n - (i + 1) >= 0, n - (i + 1) < n - i),
    )


def recovery():
    ordered(
        "parse/Parser", "func Next()", "PeekView()", "lexer.NextView()", "lookView.kind = TokenKind.SENTINEL"
    )
    ordered(
        "parse/ParserUtils",
        "func SkipPairedBrackets",
        "Next()",
        "ConsumeUntil(TokenKind.RPAREN",
        "func ConsumeCommon",
        "Seeing(TokenKind.END)",
        "return (false,",
        "SkipPairedBrackets()",
        "Next()",
        "func ConsumeUntil(",
        "ConsumeCommon(flag)",
        "func ConsumeUntilAny(",
        "ConsumeCommon(flag)",
    )
    ordered(
        "parse/ParseModifiers",
        "while (SeeingModifier()",
        "DiagDuplicatedModifier",
        "modifiers.add",
        "Next()",
    )
    ordered(
        "parse/ParseInlineAsm",
        "lit.siExpr.isNone()",
        "func SkipToNextAsmItem",
        "TokenKind.COMMA",
        "TokenKind.RPAREN",
        "TokenKind.END",
        "Next()",
    )
    # Unwind ConsumeUntil as a stack machine. Each open consumes one token
    # before pushing. EOF unwinds without advancing. A target returns to its
    # caller, whose Next consumes the matched delimiter (or stays at EOF).
    r, d, trivia = z.Ints("remaining frames skipped_trivia")
    live = z.And(r > 0, d >= 1, trivia >= 0, trivia < r)
    rank = 2 * r + d
    check(
        "consume, skip trivia or descend",
        live,
        z.And(
            *[
                z.And(2 * (r - 1 - trivia) + d + k >= 0, 2 * (r - 1 - trivia) + d + k < rank)
                for k in (0, 1, -1)
            ]
        ),
    )
    check(
        "EOF and non-consuming return",
        z.And(r >= 0, d >= 1),
        z.And(2 * r + d - 1 >= 0, 2 * r + d - 1 < rank),
    )
    mutant("retry without Next", live, 2 * r + d < rank, r, d)

    def moves(s):
        remaining, stack = s
        if not stack:
            return
        if not remaining:
            yield "end", (0, stack[:-1])
            return
        for c in "(){}[]x,;":
            if c == stack[-1]:
                yield "match", (remaining - int(len(stack) > 1), stack[:-1])
            elif c in "({[":
                yield "push", (remaining - 1, stack + (dict(zip("({[", ")}]"))[c],))
            else:
                yield "advance", (remaining - 1, stack)

    def transitions(s):
        for event, t in moves(s):
            require(2 * t[0] + len(t[1]) < 2 * s[0] + len(s[1]), (s, t))
            yield event, t

    explore(
        "ConsumeUntil(';', false)",
        (7, (";",)),
        transitions,
        lambda s: s[0] >= 0,
        {
            "stop": lambda s: not s[1] and s[0] > 0,
            "EOF": lambda s: not s[1] and not s[0],
            "deep": lambda s: len(s[1]) == 8,
        },
    )
    flags = {
        k: 1 << int(v)
        for k, v in re.findall(r"const ASM_OPT_(\w+): UInt32\s+= 1u32 << (\d+)", SRC["ast/InlineAsmNodes"])
    }
    opts = dict(re.findall(r'case "(\w+)" => ASM_OPT_(\w+)', SRC["parse/ParseInlineAsm"]))
    require(
        len(opts) == len(flags) == 7 and all(k.upper() == v for k, v in opts.items()), "asm option names"
    )
    for bits in product((False, True), repeat=len(opts)):
        mask = 0
        for on, flag in zip(bits, opts.values()):
            if on:
                mask |= flags[flag]
        require(tuple(bool(mask & flags[f]) for f in opts.values()) == bits, bits)


def spans():
    ordered(
        "lex/TokenStream",
        "line <= 0xffff",
        "column <= 0xffff",
        "UInt64(line) << 16",
        "(begin.compact() << 32) | end.compact()",
        "EXTENDED_SPAN",
        "span.begin.position()",
        "row.packedSpan >> 32",
    )
    ordered("lex/Token", "func SetValuePos", "begin = be", "end = en", "return end.column - begin.column")
    ordered("ast/NodeId", "UInt64(id) << 32", "UInt64(nextLocal)", "identity & 0xFFFF_FFFFu64")
    points = z.BitVecs("line1 col1 line2 col2", 16)
    packed = z.Concat(*points)
    check(
        "compact endpoint order and masks",
        True,
        z.And(*[z.Extract(15, 0, z.LShR(packed, shift)) == p for p, shift in zip(points, (48, 32, 16, 0))]),
    )
    owner, local, owner2, local2 = z.BitVecs("pkg local other_pkg other_local", 32)
    identity = lambda a, b: (z.ZeroExt(32, a) << 32) | z.ZeroExt(32, b)
    check(
        "package owner and local index are recoverable",
        True,
        z.And(
            z.Extract(31, 0, identity(owner, local)) == local,
            z.Implies(
                identity(owner, local) == identity(owner2, local2), z.And(owner == owner2, local == local2)
            ),
        ),
    )
    ordered(
        "macro/MacroProcess",
        "func shiftedPosition",
        "pos.line + start.line - tokenBegin.line",
        "pos.column + start.column - tokenBegin.column",
        "func RefreshNewTokensPos",
        "lastColumn++",
        "collectMacroDebugPosition(invocation",
        "lastColumn + getTokenLengthForMap(token)",
        "token.SetValuePos",
        "lastColumn = end.column",
    )
    ordered(
        "macro/MacroCommon",
        "let doubleQuotesSize: Int64 = 2",
        "let multiQuotesSize: Int64 = 6",
        "originalSize + (Int64(delimiterNum) + 1) * 2",
    )
    col, gap, size, delim, k = z.Ints("last gap bytes delimiters kind")
    length = z.If(
        k == 0, 1, size + z.If(k == 1, 2, z.If(k == 2, 3, z.If(k == 3, 6, z.If(k == 4, 2 * (delim + 1), 0))))
    )
    b = col + gap
    e = b + length
    domain = z.And(col >= 0, size >= 0, delim >= 0, gap >= 0, gap <= 1, k >= 0, k <= 5, e < 2**63)
    check(
        "nondecreasing macro debug keys and synthetic length",
        domain,
        z.And(col <= b, b <= e, e - b == length),
    )
    mutant("start before previous token end", z.And(domain, col > 0), col - gap >= col, col, gap)
    l0, c0, l1, c1, ls, cs = z.Ints("token_line token_col part_line part_col new_line new_col")
    shifted_l = l1 + ls - l0
    shifted_c = z.If(l1 == l0, c1 + cs - c0, c1)
    check(
        "shiftedPosition inverse on same or subsequent line",
        z.And(l1 >= l0, z.Implies(l1 == l0, c1 >= c0)),
        z.And(shifted_l + l0 - ls == l1, z.If(shifted_l == ls, shifted_c + c0 - cs, shifted_c) == c1),
    )
    ordered(
        "ast/NodeDiagnostics", "node.GetMacroCallPos(begin", "node.GetMacroCallPos(end, isLowerBound: true)"
    )
    ordered("ast/Node", "func GetEnd()", "beginPos.fileID != endPos.fileID", "endPos = beginPos + 1")
    ordered("macro/MacroCompatibility", "return BasicMakeRange(begin, end)", "return TokenKindLiteral(kind)")
    cross = z.Bool("cross_file")
    check(
        "GetEnd clamps cross-file mapping to one column",
        z.And(c0 >= 0, z.Or(cross, c1 >= c0)),
        z.If(cross, c0 + 1, c1) >= c0,
    )
    # Compare actual writer table slots with read vtable offsets.
    writer = (
        SRC["macro/MacroMsgFormatWriteBindings"]
        .split("func CreateToken(")[1]
        .split("return builder.EndTable")[0]
    )
    slots = {field: int(slot) for slot, field in re.findall(r"builder.Add\w+\((\d+), (\w+)", writer)}
    reader = SRC["macro/MacroMsgFormatReadBindings"].split("public func Verify")[0]
    offsets = {
        k: int(v)
        for k, v in re.findall(
            r"public func (\w+)\(\).*?Get(?:Pointer|Field|Struct)\((\d+)u16", reader, re.DOTALL
        )
    }
    offsets["singleQuote"] = int(
        re.search(r"token.isSingleQuote = entry.GetField\((\d+)u16", SRC["macro/MacroWorkerProtocol"])[1]
    )
    require(
        len(slots) == 6
        and set(slots.values()) == set(range(6))
        and offsets == {k: 4 + 2 * v for k, v in slots.items()},
        (slots, offsets),
    )
    tags = dict(re.findall(r"MsgContent_(\w+): UInt8 = (\d+)u8", SRC["macro/MacroMsgFormatSchema"]))
    require(
        tags == {"NONE": "0", "defLib": "1", "multiCalls": "2", "macroResult": "3", "exitTask": "4"}, tags
    )
    ordered(
        "macro/MacroWorkerProtocol",
        "UInt32(pos.fileID), Int32(pos.line), Int32(pos.column)",
        "positionBytes(token.Begin()), positionBytes(token.End())",
        "workerPosition(entry.begin()",
        "workerPosition(entry.end()",
    )
    ordered(
        "macro/NodeSerialization",
        "UInt32(pos.fileID)",
        "UInt32(Int32(pos.line))",
        "UInt32(Int32(pos.column))",
        "SerializeExpr(binaryExpr.leftExpr)",
        "SerializeExpr(binaryExpr.rightExpr)",
        "FlatPosCreateHelper(binaryExpr.operatorPos)",
        "leftExpr, rightExpr, UInt16(TokenKindIndex(binaryExpr.op))",
    )
    ordered(
        "macro/NodeFormat",
        "func CreateBinaryExpr",
        "AddStruct(4, operator_pos",
        "AddOffset(2, right_expr)",
        "AddOffset(1, left_expr)",
        "AddU16(3, operator_kind)",
    )
    ordered("macro/MacroMsgFormatStructs", "pos, 0u32", "pos + 4, 0i32", "pos + 8, 0i32")
    words = z.BitVecs("file line column", 64)
    admissible = z.And(z.ULE(words[0], 2**32 - 1), *[z.And(x >= -(2**31), x < 2**31) for x in words[1:]])
    wire = [z.Extract(7, 0, z.LShR(x, s)) for x in words for s in (0, 8, 16, 24)]
    read = lambda i: z.Concat(*reversed(wire[i : i + 4]))
    decoded = [z.ZeroExt(32, read(0)), z.SignExt(32, read(4)), z.SignExt(32, read(8))]
    roundtrip = z.And(*[a == b for a, b in zip(words, decoded)])
    check("12-byte worker and AST position round trip", admissible, roundtrip)
    mutant("swap line and column on wire", admissible, words[1] == decoded[2], *words)
    finding("F3 unbounded AST file ID round trip", words[0] == 2**32, words[0] == decoded[0], words[0])


def expansion():
    ordered(
        "macro/MacroUpdateInfo",
        "func updateDeclContainer",
        "replaceLoc.loc = idx",
        "collector.macCalls.add",
        "idx++",
    )
    ordered("macro/MacroCall", "begin = node.begin", "func GetBeginPos", "return begin")
    ordered(
        "macro/MacroExpansion",
        "leftPos.fileID < rightPos.fileID",
        "leftPos < rightPos",
        "stable: true",
        "func Execute(pkg:",
        "CollectMacros(pkg)",
        "EvaluateMacros()",
        "ProcessPackageMacros(this, pkg)",
        "ReplaceAST(pkg)",
        "sortMacroCalls(macroCollector.macCalls)",
        "func ReplaceAST",
        "ReplaceEachMacro(macroCollector.macCalls[idx])",
        "idx--",
    )
    ordered(
        "frontend/CompileStrategy",
        "func MacroExpand",
        "beforeErrCnt",
        "expansion.Execute(ci.srcPkgs)",
        "beforeErrCnt == ci.diag.GetErrorCount()",
    )
    ordered(
        "macro/MacroEvaluation",
        "func IsMacroCallReadyForEval",
        "child.status == MacroEvalStatus.SUCCESS",
        "successCount++",
        "child.status == MacroEvalStatus.FAIL",
        "successCount == macCall.children.size",
        "refreshMacroCallArgs",
        "func EvalMacros",
        "CollectMacroLibs()",
        "CreateMacroCallsTree()",
        "EvalMacroCalls()",
        "ReEvalAfterEvalMacroCalls()",
    )
    # States per call: waiting, evaluating, success, failure. Two leaf siblings,
    # their parent and an independent call from the other file.
    children = ((), (), (0, 1), ())

    def events(s, bypass=False):
        for i, state in enumerate(s):
            deps = [s[c] for c in children[i]]
            if state == 0:
                outcomes = (3,) if 3 in deps else (1,) if bypass or all(v == 2 for v in deps) else ()
            else:
                outcomes = (2, 3) if state == 1 else ()
            for out in outcomes:
                yield f"call{i}={['-', 'run', 'ok', 'fail'][out]}", s[:i] + (out,) + s[i + 1 :]

    safe = lambda s: s[2] not in (1, 2) or s[:2] == (2, 2)
    explore(
        "macro readiness",
        (0,) * 4,
        events,
        safe,
        {
            "ok": lambda s: s == (2,) * 4,
            "fail": lambda s: s[0] == s[2] == 3,
            "parallel": lambda s: s[:2] == (1, 1),
        },
    )
    explore("parent bypasses children", (0,) * 4, lambda s: events(s, True), safe, {}, True)
    i, j, n, width = z.Ints("left right vector_size replacement_size")
    dom = z.And(0 <= i, i < j, j < n, width >= 0)
    after = lambda at, slot: z.If(slot < at, slot, slot + width - 1)
    check("descending splice preserves pending index", dom, z.And(after(j, i) == i, i < n + width - 1))
    mutant("splice forward", dom, after(i, j) == j, i, j, width)
    # Concrete check against simultaneous flattening, including deletion,
    # expansion, equal source positions and interleaved files.
    for lens in product(range(3), repeat=6):
        original = [[(f, i) for i in range(3)] for f in range(2)]
        out = [v[:] for v in original]
        calls = [(f, i) for i in range(3) for f in (1, 0)]
        parts = {(f, i): [(f, i, j) for j in range(lens[f * 3 + i])] for f, i in calls}
        in_source_order = sorted(calls, key=lambda c: (c[0], c[1] // 2))
        for f, i in reversed(in_source_order):
            out[f][i : i + 1] = parts[f, i]
        require(out == [[x for call in row for x in parts[call]] for row in original], lens)
    ordered(
        "ast/MacroNodes",
        "func GetLambda",
        "invocation.nodes.size > i",
        "invocation.nodes[i + 1]",
        "func Decompose",
    )
    i, n = z.Ints("lambda_index node_count")
    finding("F4 GetLambda last index", z.And(n > 0, i >= 0, n > i), i + 1 < n, n, i)
    check("offset-aware lambda bound", z.And(i >= 0, n >= 0, i < n - 1), z.And(i + 1 > 0, i + 1 < n))


def libraries():
    ordered("modules/MacroHost", "GetImportedPkgsForMacro", "GetGlobalOptions", "GetRuntimeLibPath")
    ordered(
        "frontend/MacroHostAdapter",
        "return ci.invocation.globalOptions",
        "return ci.invocation.GetRuntimeLibPath()",
        "return ci.importManager.getOrThrow()",
    )
    ordered(
        "modules/ImportManager",
        "func UpdateMacroPackageUsage",
        "!importedPkg.TestAttr(Attribute.TOOL_ADD)",
        "importedPkg.isMacroPackage",
        "directMacroDeps[",
        "func GetImportedPkgsForMacro",
    )
    ordered(
        "modules/PackageDependencies",
        "func GetDirectDependencyPackageDecls",
        "collected.add(pkgDecl)",
        "tmpQueue.add(pkgDecl)",
        "!collected.add(reExportPkgDecl)",
        "tmpQueue.add(reExportPkgDecl)",
        "packageDecls.add(reExportPkgDecl)",
    )
    ordered(
        "macro/MacroEvaluation",
        "synchronized(msger.sessionMutex)",
        "CreateMacroSrvProcess(this)",
        "EvalMacros()",
        "finally",
        "SendExitStgTaskToServer()",
        "func CollectMacroLibs",
        "LoadWorkerLibraries(files)",
    )
    ordered(
        "macro/MacroWorkerPosix",
        "version.isEmpty() || macroLibraryVersion(path) != version",
        "func Stop",
        "libraries.clear()",
        "!worker.Exited()",
        "worker.compiler == compiler",
        "worker.parallel == evaluation.enableParallelMacro && worker.LibrariesCurrent()",
        "msger.Launch",
    )
    ordered(
        "macro/InvokeUtil",
        "func RecordWorkerLibrary(path",
        "previous != stamp",
        "AbortWorker(",
        "worker.libraries[path] = stamp",
        "func AbortWorker",
        "pipeError.store(true)",
        "worker.Stop()",
        "func Launch",
        "worker.Stop()",
        "pipeError.store(false)",
    )
    ordered(
        "macro/MacroEvaluationClient",
        "func IsResultForMacCall",
        "id !=",
        "pos !=",
        "pos.fileID !=",
        "workerExitFrame(false)",
        "func LoadWorkerLibraries",
        "RecordWorkerLibrary(file)",
        "SendMacroDefTaskToServer",
        "response !=",
        "msger.AbortWorker",
    )
    ordered(
        "macro/MacroWorkerProtocol",
        "func installSdkResult",
        "IsResultForMacCall",
        "if (call.isDataReady) { return false }",
        "call.usedContext = true",
        "call.isDataReady = true",
    )
    name_eq, loc_eq, delivered = z.Bools("same_identifier same_line_and_column delivered")
    reply, target = z.Ints("reply_file target_file")
    accept = z.And(name_eq, loc_eq, reply == target, z.Not(delivered))
    published = z.Or(delivered, accept)
    check(
        "worker replies are file-qualified and single delivery",
        True,
        z.And(
            z.Implies(reply != target, z.Not(accept)),
            z.Implies(accept, z.Not(z.And(name_eq, loc_eq, reply == target, z.Not(published)))),
        ),
    )
    mutant(
        "route by name and coordinates alone",
        z.And(name_eq, loc_eq, z.Not(delivered), reply >= 0, target >= 0),
        z.And(name_eq, loc_eq, z.Not(delivered)) == accept,
        reply,
        target,
    )
    # Two package requests, sharing a library and each using one private path.
    # Stamp changes between stages. Config is (compiler, parallel). Empty stamp
    # is allowed within a request but must invalidate reuse on next admission.
    # State = phase, owner, worker config, disk stamps, recorded, loaded, last owner, reused.
    empty = (-1,) * 3
    init = ("idle", -1, -1, (1, 1, 1), empty, empty, -1, False)

    def successors(s, ignore_stamp=False):
        phase, owner, cfg, disk, recorded, loaded, last, reuse = s
        if phase == "idle":
            for j in range(3):
                newer = disk[:j] + ((disk[j] + 1) % 3,) + disk[j + 1 :]
                yield f"change path {j}", (phase, owner, cfg, newer, recorded, loaded, last, False)
            current = all(v == -1 or (v and v == disk[j]) for j, v in enumerate(recorded))
            for pkg, newcfg in product(range(2), range(2)):
                keep = cfg == newcfg and (ignore_stamp or current)
                yield (
                    f"start P{pkg} cfg{newcfg}",
                    (
                        "request",
                        pkg,
                        newcfg,
                        disk,
                        recorded if keep else empty,
                        loaded if keep else empty,
                        last,
                        keep,
                    ),
                )
            if cfg >= 0:
                yield "exit", ("idle", -1, -1, disk, empty, empty, -1, False)
            return
        yield "abort", ("idle", -1, -1, disk, empty, empty, -1, False)
        if phase == "request":
            stamps = tuple(disk[i] if i in (0, owner + 1) else v for i, v in enumerate(recorded))
            yield "record", ("sent", owner, cfg, disk, stamps, loaded, last, reuse)
        if phase == "sent":
            yield "load ACK", ("running", owner, cfg, disk, recorded, recorded, last, reuse)
        if phase == "running":
            yield "stage reset sent", ("idle", -1, cfg, disk, recorded, loaded, owner, False)

    def valid(s):
        phase, owner, cfg, disk, rec, loaded, _last, reuse = s
        if cfg < 0:
            return rec == loaded == empty and phase == "idle"
        if (owner < 0) != (phase == "idle"):
            return False
        if (
            phase == "request"
            and reuse
            and any(v != -1 and (not v or disk[i] != v) for i, v in enumerate(loaded))
        ):
            return False
        return phase != "running" or all(loaded[i] == disk[i] for i in (0, owner + 1))

    explore(
        "POSIX package sessions",
        init,
        successors,
        valid,
        {
            "share": lambda s: s[0] == "running" and s[1] == 1 and s[6:] == (0, True),
            "invalidate": lambda s: s[0] == "request" and s[6] == 0 and not s[7] and s[4] == empty,
            "unknown": lambda s: s[0] == "running" and s[4][0] == 0,
        },
    )
    explore("reuse ignores stamps", init, lambda s: successors(s, True), valid, {}, True)
    old, new = z.Ints("recorded observed")
    abort = z.And(old != -1, old != new)
    check(
        "mid-stage re-record detects changed shared library",
        z.And(old >= -1, new >= 0, z.Not(abort)),
        z.Or(old == -1, old == new),
    )
    ordered(
        "macro/InvokeUtilCJNative",
        "OpenMacroLibrary(libPath)",
        "!handle.opened",
        "libraryVersion = handle.libraryVersion",
        "SetOpenedLibHandles(handle)",
        "EnsureMacroHostDispatchRegistered()",
        "GetMethodPointer(handle, methodName)",
    )
    ordered(
        "macro/InvokeUtil",
        "func CloseSymbolTable",
        "!handle.opened",
        "handle.retain",
        "handle.runtimeManaged",
        "UnloadCJLibrary",
        "closeNativeLibrary(handle.raw)",
        "ret != 0",
        "handle.opened = false",
        "func SubmitTask",
        "closing || !initRuntime",
        "outstandingTasks++",
        "func CompleteTask",
        "taskFailure = Some(e)",
        "outstandingTasks--",
        "func CloseRuntime",
        "outstandingTasks != 0",
        "if (let Some(e) <- taskFailure)",
        "if (ownsInitializedRuntime)",
        "FinishRuntime(",
    )
    opened, retain, managed, ok = z.Bools("opened retain managed close_ok")
    close = z.And(opened, z.Not(retain))
    still = z.And(opened, z.Or(retain, z.Not(ok)))
    check(
        "native and managed close exclusive, retained stays open",
        True,
        z.And(
            z.Xor(z.And(close, managed), z.And(close, z.Not(managed))) == close,
            z.Implies(z.And(close, ok), z.Not(still)),
            z.Implies(z.And(opened, retain), still),
        ),
    )

    def runtime(s, skip_wait=False):
        mode, tasks, owned, failed, fini = s
        if mode == "new":
            for own in (True, False):
                yield "initialize", ("open", 0, own, False, 0)
        if mode == "open":
            if tasks < 2:
                yield "submit", (mode, tasks + 1, owned, failed, fini)
            yield "close", ("closing", tasks, owned, failed, fini)
        if tasks and mode in ("open", "closing") and not failed:
            yield "complete", (mode, tasks - 1, owned, False, fini)
            yield "wait failed", (mode, tasks, owned, True, fini)
        if mode == "closing":
            if failed:
                yield "propagate", ("error", tasks, owned, True, 0)
            elif tasks == 0 or skip_wait:
                yield "finish", ("closed", tasks, owned, False, int(owned))

    safe = lambda s: (s[0] != "closed" or (not s[1] and not s[3])) and s[4] == int(s[0] == "closed" and s[2])
    initial = ("new", 0, False, False, 0)
    explore(
        "native task lifetime",
        initial,
        runtime,
        safe,
        {
            "owned": lambda s: s[4],
            "borrowed": lambda s: s[0] == "closed" and not s[2],
            "blocked": lambda s: s[0] == "error",
        },
    )
    explore("close skips drain", initial, lambda s: runtime(s, True), safe, {}, True)
    ordered(
        "macro/MacroEvaluationCJNative",
        "mInvoke.isDataReady || kind > 4",
        "kind == 0",
        "typeLength != 0 || messageLength != 0",
        "mInvoke.failure = Some(MacroResetFailure",
        "mInvoke.isDataReady = true",
    )
    ready = z.Bool("already_ready")
    k, t, m = z.Ints("reset_kind type_len msg_len")
    reject = z.Or(ready, k > 4, z.And(k == 0, z.Or(t != 0, m != 0)), z.And(z.Or(k == 1, k == 2), t == 0))
    check(
        "reset success requires unique empty kind-zero notification",
        z.And(k >= 0, t >= 0, m >= 0),
        z.Not(z.Or(reject, k != 0)) == z.And(z.Not(ready), k == 0, t == 0, m == 0),
    )


def pipeline():
    key = "frontend/CompileStages"
    idx = table(key, "CompileStage")
    sequence = re.findall(r"CompileStage\.(\w+)", SRC[key].split("let pipeline = [")[1].split("]")[0])
    expected = [
        "LOAD_PLUGINS",
        "PARSE",
        "CONDITION_COMPILE",
        "IMPORT_PACKAGE",
        "MACRO_EXPAND",
        "AST_DIFF",
        "SEMA",
        "DESUGAR_AFTER_SEMA",
        "GENERIC_INSTANTIATION",
        "OVERFLOW_STRATEGY",
        "MANGLING",
        "SAVE_CJO",
        "CHIR",
        "CODEGEN",
        "SAVE_RESULTS",
    ]
    require(
        sequence == expected
        and [idx[x] for x in sequence] == list(range(15))
        and idx["COMPILE_STAGE_NUMBER"] == 15,
        idx,
    )
    dispatch = dict(re.findall(r"case CompileStage\.(\w+) => stages.Perform(\w+)\(\)", SRC[key]))
    require(
        [dispatch[x] for x in sequence]
        == [
            "PluginLoad",
            "Parse",
            "ConditionCompile",
            "ImportPackage",
            "MacroExpand",
            "IncrementalScopeAnalysis",
            "Sema",
            "DesugarAfterSema",
            "GenericInstantiation",
            "OverflowStrategy",
            "Mangling",
            "CjoSaving",
            "CHIRCompilation",
            "CodeGen",
            "ResultsSaving",
        ],
        dispatch,
    )
    ordered(
        key,
        "finally",
        "core.plugins.close()",
        "!stages.InitCompilerInstance()",
        "while (idx <= endStageNum)",
        "CompileStage.SAVE_CJO && core.plugins.lowering",
        "PerformCHIRCompilation() && stages.PerformCjoSaving()",
        "if (!success) { break }",
        "idx += 2",
        "if (!PerformStage",
    )
    ordered(
        "frontend/CompilerInstance",
        "RunCompileStages(this, this, stage)",
        "plugins.load",
        "getCompileStrategy().ImportPackages()",
        "getCompileStrategy().MacroExpand() && plugins.parse(this)",
        "if (ret)",
        "ReindexSourcePackagesAfterMacroExpand",
    )
    # End sentinel, initialization failure, every possible stage failure and both plugin modes.
    count = 0
    for stop, lower, failure in product(range(16), (False, True), [None, "init"] + sequence):
        schedule = expected[: stop + 1]
        if lower and "SAVE_CJO" in schedule:
            schedule = schedule[:11] + ["CHIR", "SAVE_CJO"] + schedule[13:]
        spec = ["init"] + schedule
        want = spec[: spec.index(failure) + 1] if failure in spec else spec
        pc, trace = 0, ["init"]
        while pc <= min(stop, 14) and trace[-1] != failure:
            if lower and sequence[pc] == "SAVE_CJO":
                trace.append("CHIR")
                if trace[-1] != failure:
                    trace.append("SAVE_CJO")
                pc += 2
            else:
                trace.append(sequence[pc])
                pc += 1
        require(trace == want and len(set(trace)) == len(trace), (stop, lower, failure, trace))
        count += 1
    print("[finite]", count, "pipeline traces including SAVE_CJO lowering override")
    ordered(
        "driver/Driver",
        "func ExecuteCompilation",
        "driverOptions.showUsage",
        "printVersionOnly",
        "!ExecuteFrontendPhase(this)",
        "DiscardPendingCachedAst()",
        "OutputMode.CJO",
        "frontendOutputFiles.isEmpty()",
        "OutputMode.CHIR",
        "InvokeCompileToolchain()",
        "return CommitPendingCachedAst()",
        "finally",
        "DiscardPendingCachedAst()",
        "if (!job.Assemble",
        "return job.Execute()",
    )
    ordered(
        "driver/Backend",
        "!GenerateToolChain()",
        "None <- TC",
        "InitializeLibraryPaths()",
        "!PrepareDependencyPath()",
        '== "cjo"',
        "return ProcessGeneration()",
    )
    ordered(
        "frontend/FrontendOptions",
        "func PlanFinalizedBitcode",
        "inProcessBackendConfig.isNone() || objectReady.isNone()",
        "func PublishFinalizedBitcode",
        "if (!saved)",
        "finalizedStreamFailed = true",
        "if (finalizedStreamFailed)",
        "if (!ready(file))",
        "finalizedStreamFailed = true",
    )
    ordered(
        "driver/FrontendBridge",
        "func ExecuteFrontendPhase",
        "if (!ExecuteFrontendByDriver",
        "if (frontendGlobalOptions.FinalizedStreamFailed())",
        "ApplyFrontendOutputs(",
        "PublishFrontendCjoOutputs(",
    )
    ordered(
        "frontend/CHIRData",
        "func ClearArenaPackages",
        "curArenaPackage = None",
        "arenaPackages.clear()",
        "if (curArenaPackage.isSome())",
        "arenaPackages.isEmpty()",
        "Some(arenaPackages[0])",
    )
    ordered(
        "frontend/CodeGenBackend",
        "func WithCodeGenBackend",
        "let saved = registeredBackend",
        "registeredBackend = backend",
        "body()",
        "finally",
        "registeredBackend = previous",
    )

    # Override and CHIR teardown are independent operations. Writers serialize
    # across the override body. Read events can occur at every exposed step.
    def scope_events(s):
        phase, original, backend, saved, arena, active = s
        if phase == "initial":
            for old in (None, 0, 1):
                yield "register", ("idle", old, old, None, (), None)
        if phase == "idle":
            for new in (None, 0, 1):
                yield "override", ("body", original, new, backend, (), None)
        if phase == "body":
            if not arena:
                yield "install", (phase, original, backend, saved, (0, 1), None)
            if arena and active is None:
                yield "select second", (phase, original, backend, saved, arena, 1)
            for outcome in ("return", "throw"):
                yield outcome, (outcome, original, saved, None, arena, active)
        if phase in ("return", "throw"):
            yield "clear arena", ("cleared", original, backend, None, (), None)

    def scope_invariant(s):
        phase, original, backend, saved, arena, active = s
        selected = active if active is not None else next(iter(arena), None)
        return (
            (saved if phase == "body" else backend) == original
            and (selected in arena if arena else selected is None)
            and (phase != "cleared" or selected is None)
        )

    explore(
        "backend override and arena lifetime",
        ("initial", None, None, None, (), None),
        scope_events,
        scope_invariant,
        {"exception": lambda s: s[0] == "throw" and s[-1] == 1, "cleared": lambda s: s[0] == "cleared"},
    )
    failed, saved, ack = z.Bools("stream_failed saved ack")
    notified = z.And(saved, z.Not(failed))
    latched = z.Or(failed, z.Not(saved), z.And(notified, z.Not(ack)))
    check(
        "stream failure sticks and suppresses publication",
        True,
        z.And(z.Implies(failed, z.Not(notified)), z.Not(latched) == z.And(z.Not(failed), saved, ack)),
    )
    info, source, stream, inputs, cjo, chir, emit, tool, tc, paths, ext, job = z.Bools(
        "info frontend_ok stream_error inputs cjo chir emit toolchain tc paths cjo_ext job"
    )
    front = z.And(z.Not(info), source, z.Not(stream))
    invoke = z.And(front, inputs, z.Not(z.Or(cjo, chir, emit)))
    generate = z.And(invoke, tool, tc, paths, z.Not(ext))
    commit = z.And(front, z.Or(z.Not(invoke), z.And(generate, job)))
    check(
        "cache commit gated by frontend and required backend",
        z.Not(z.And(cjo, chir)),
        z.And(
            z.Implies(commit, front),
            z.Implies(z.And(commit, invoke), z.And(generate, job)),
            z.Implies(z.Or(cjo, chir, emit, info), z.Not(generate)),
        ),
    )
    mutant("commit despite backend failure", z.And(invoke, z.Not(job)), front == commit, job, source, inputs)


def options():
    ordered(
        "driver/Main",
        'executableName == "cjc-frontend"',
        "ExecuteFrontendShim(args, executablePath)",
        "HasDiffOptFlag(args)",
        "driver.ParseArgs()",
        "driver.ExecuteCompilation()",
        "finally",
        "DeleteTempFiles()",
        "CloseRuntime()",
        "diag.close()",
    )
    ordered("driver/MainFrontend", "return ExecuteFrontend(cjcPath, args, StringifyEnvironment())")
    ordered(
        "frontend/CompilerInvocation",
        "CreateOptionTable(frontendMode: true)",
        "!optionTable.ParseArgs",
        "frontendOptions.SetFrontendMode()",
        "!frontendOptions.ParseFromArgs",
        "globalOptions = frontendOptions",
    )
    ordered(
        "frontend/FrontendOptions",
        "OptionID.DUMP_DEPENDENT_PACKAGE",
        "scanDepPkg = true",
        "DumpAction.DUMP_DEP_PKG",
    )
    ordered(
        "driver/FrontendBridge",
        "if (compilerInvocation.globalOptions.scanDepPkg)",
        "DumpAction.DUMP_DEP_PKG",
    )
    ids = re.findall(r"\|\s*(\w+)", SRC["driver/DriverModel"].split("public enum ToolID {")[1].split("}")[0])
    names = re.findall(r'case ToolID\.(\w+) => "([^"]+)"', SRC["driver/Tools"])
    require(
        len(names) == 2 * len(ids) == 38
        and [k for k, _ in names] == ids * 2
        and all(a[1] == b[1] + ".exe" for a, b in zip(names, names[len(ids) :])),
        "Windows tool names",
    )
    ordered(
        "driver/DiffOpt",
        'arg == "--diff-opt"',
        'arg == "--"',
        'var level = "-O2"',
        'arg == "--"',
        "level = arg",
        'args[i] == "--"',
        'args[i] == "--diff-opt"',
        "result.add(level)",
        'result.add("-o")',
    )
    levels = re.findall(
        r'arg == "(-O.)"', SRC["driver/DiffOpt"].split("func DiffOptLevel")[1].split("return level")[0]
    )
    require(levels == ["-O1", "-O2", "-O3", "-Os", "-Oz"], levels)
    alphabet = levels + ["-O0", "--diff-opt", "--", "f.cj"]
    for argv in product(alphabet, repeat=4):
        enabled, level, copy = False, "-O2", []
        for arg in argv:
            if arg == "--":
                break
            if arg == "--diff-opt":
                enabled = True
                continue
            copy.append(arg)
            if arg in levels:
                level = arg
        prefix = argv[: argv.index("--")] if "--" in argv else argv
        require(
            enabled == ("--diff-opt" in prefix)
            and level == next((v for v in reversed(prefix) if v in levels), "-O2")
            and copy == [a for a in prefix if a != "--diff-opt"],
            argv,
        )
    print("[finite]", len(alphabet) ** 4, "diff option vectors,", len(ids), "tool IDs")
    ordered(
        "driver/Tool",
        "func GetFullArgs",
        "full.add(name)",
        "ExpandArgs()",
        "func AppendArgIfAtExecution",
        "deferredCondition = Some((args.size, condition))",
        "func ExpandArgs",
        "index == pos && !condition()",
    )
    a, b = z.Bools("guard_A guard_B")

    def expand_guards(guards):
        args = []
        for guard in guards:
            deferred = (len(args), guard)
            args.append(len(args))
        index, condition = deferred
        return [z.Or(index != pos, condition) for pos in args]

    check("single deferred argument matches its guard", True, expand_guards([a])[0] == a)
    included = expand_guards([a, b])
    finding(
        "F5 two deferred CLI guards, last slot wins", True, z.And(included[0] == a, included[1] == b), a, b
    )
    ordered(
        "driver/DriverOptions",
        "linkStaticStd ?? (outputMode != OutputMode.SHARED_LIB)",
        "if (emitRelocs",
        "target.os != OSType.LINUX || stripSymbolTable",
        "CheckStaticOption()",
        "linkStatic && outputMode != OutputMode.EXECUTABLE",
        "linkStatic = false",
        "(linkStaticStd ?? true) == false && linkStatic",
    )
    mode, std, env = z.Ints("mode std_flag backend_override")
    linux, supported, static, strip, relocs, lto, visibility, has_target, other, normal = z.Bools(
        "linux supported_static static strip relocs lto visibility target other_exclusions normal_inputs"
    )
    exe, shared, cjo, chir = [mode == i for i in range(4)]
    domain = z.And(mode >= 0, mode <= 4, std >= -1, std <= 1, env >= -1, env <= 1)
    effective = z.And(static, supported, exe)
    static_std = z.If(std == -1, z.Not(shared), std == 1)
    accepted = z.Not(
        z.Or(z.And(effective, std == 0), z.And(relocs, z.Or(z.Not(linux), strip, z.Not(z.Or(exe, shared)))))
    )
    check(
        "static normalization and emit-relocs postconditions",
        z.And(domain, accepted),
        z.And(
            z.Implies(effective, static_std),
            z.Implies(relocs, z.And(linux, z.Not(strip), z.Or(exe, shared))),
        ),
    )
    mutant("omit static/dynamic-std conflict", z.And(domain, effective), static_std, mode, std)
    ordered(
        "driver/DriverLLVM",
        "func ShouldApplyElfLtoPackageVisibility",
        "IsLTOEnabled()",
        "OutputMode.SHARED_LIB",
        "OSType.LINUX",
    )
    ordered(
        "driver/FrontendBridge",
        "func ShouldUseInProcessBackend",
        "opts.IsLTOEnabled()",
        "OutputMode.CJO",
        "OutputMode.CHIR",
        "if (!hasTarget",
        "CJCJ_INPROCESS_BACKEND",
    )
    hide = z.And(lto, shared, linux, visibility)
    ip = z.And(z.Not(z.Or(lto, cjo, chir, other)), has_target, z.If(env == -1, normal, env == 1))
    check(
        "forced backend cannot bypass hard exclusions",
        domain,
        z.Implies(ip, z.And(z.Not(hide), has_target, z.Not(z.Or(cjo, chir, lto)))),
    )


def tarjan(graph):
    """Importer -> dependency. Components are emitted at pop time."""
    indices, low, stack, on, result = {}, {}, [], set(), []

    def visit(u):
        indices[u] = low[u] = len(indices) + 1
        stack.append(u)
        on.add(u)
        for v in graph[u]:
            if v not in indices:
                visit(v)
                low[u] = min(low[u], low[v])
            elif v in on:
                low[u] = min(low[u], indices[v])
        if low[u] == indices[u]:
            group = []
            while True:
                v = stack.pop()
                on.remove(v)
                group.append(v)
                if v == u:
                    break
            result.append(group)

    for v in range(len(graph)):
        if v not in indices:
            visit(v)
    return result


def closure(graph):
    # Positive-length paths only. A bit on the diagonal is a cycle.
    paths = [sum(1 << j for j in row) for row in graph]
    for k in range(len(graph)):
        for i in range(len(graph)):
            if paths[i] & (1 << k):
                paths[i] |= paths[k]
    return paths


def demand(graph, roots, macro, reexport, ast):
    # Assume all names resolve to a unique valid loader. Project away byte IO.
    queue, loaded, order, weights = deque(roots), set(), [], sum(map(len, graph))
    while queue:
        before = len(queue) + weights
        u = queue.popleft()
        if u not in loaded:
            loaded.add(u)
            order.append(u)
            weights -= len(graph[u])
            for v in graph[u]:
                if (
                    u != v
                    and v not in loaded
                    and (u not in macro or v in macro or v == ast or (u, v) in reexport)
                ):
                    queue.append(v)
        require(len(queue) + weights < before, "loader ranking function")
    return order


def modules():
    ordered(
        "frontend/ModuleBindings",
        "class ImportManager <: ModuleImports",
        "class CjoSignatureMaterializer <: ModuleLoader",
        "super(packageName, pkg, filesByIndex, idToFileMap, importedPackages, packageDecls",
        "recordDecodeJobs: recordDecodeJobs",
    )
    ordered(
        "ast/ImportPackageNodes",
        "func GetPossiblePackageNames",
        "prefixPaths.isEmpty()",
        "kind == ImportKind.IMPORT_ALL",
        'out.add(prefix + "::" + identifier.Val())',
        'out.add(prefix + "." + identifier.Val())',
        "out.add(prefix)",
    )
    ordered(
        "modules/ImportResolution",
        "func GetPackageCjo",
        "GetPossiblePackageNames()",
        "FindCjoPath(cjoPackageName)",
        "func NeedCollectDependency",
        "depName == curName || AlreadyLoaded(depName)",
        "!isCurMacro || isDepMacro",
        "func LoadPackageDeclsOnDemand",
        "head++",
        "!AddLoadedPackages(pkgName)",
        "loader.GetDependentPackageNames()",
        "NeedCollectDependency",
        "queue.add(depInfo)",
        "RunAndWaitForAllTasksCompleted()",
        "CompleteImports(loaders)",
    )
    ordered(
        "modules/CjoSignatureMaterializer",
        "func GetDependentPackageNames",
        "if (importItem != packageName)",
        "dep.add(importItem)",
    )
    ordered(
        "modules/CjoPrefetch",
        "8 * 1024 * 1024",
        "GetPossiblePackageNames()",
        "GetPackage(name).isSome()",
        "FindCjoPath(name)",
        "prefetchedCjoBytes -= data.size",
        "size > IMPORTED_CJO_PREFETCH_BYTES - prefetchedCjoBytes",
        "prefetchedCjoBytes += size",
    )
    ordered(
        "modules/PackageManager",
        "ret = ret && component.size == 1",
        "func CollectDepsInFile",
        "AddUniqueInfo(pkgInfo.deps, found)",
        "packageToOtherSccMap",
        "func TarjanForSCC",
        "TarjanForSCC(ctx, stack, w)",
        "childLow",
        "ctx.onStack.contains",
        "childIndex",
        "orderedPackageInfos.add(infos)",
    )
    # Candidate order in a stable namespace. The earlier in-group binding wins
    # over a later filename. Prefetch stops at the first existing binding.
    for candidates in (("n",), ("p",), ("p::n",), ("p.n", "p"), ("m::p.n", "m::p")):
        for flags in product(range(4), repeat=len(candidates)):
            bound = {x for x, f in zip(candidates, flags) if f & 1}
            paths = {x for x, f in zip(candidates, flags) if f & 2}
            in_group = None
            for name in candidates:
                if not in_group and name in bound:
                    in_group = name
                if name in paths:
                    break
            resolved = in_group or name
            first = next((x for x in candidates if x in bound or x in paths), None)
            speculative_file = None
            for candidate in candidates:
                if candidate in bound:
                    break
                if candidate in paths:
                    speculative_file = candidate
                    break
            require(resolved == (first or candidates[-1]) and speculative_file in (None, resolved), flags)
    used, size = z.Ints("reserved incoming_bytes")
    cap = 8 * 1024 * 1024
    check(
        "shared speculative CJO byte budget",
        z.And(used >= 0, used <= cap, size > 0, size <= cap - used),
        z.And(used + size <= cap, used + size - size == used),
    )
    q, w, d, k = z.Ints("pending unused_edge_budget degree enqueued")
    check(
        "queue length plus unvisited outdegrees decreases",
        z.And(q > 0, w >= d, d >= k, k >= 0),
        z.And(q - 1 + k + w - d >= 0, q - 1 + k + w - d < q + w),
    )
    # Test the policy for macro-only dependencies against an independent
    # least-fixed-point reachability oracle, including cyclic re-exports.
    n = 3
    for mask in range(1 << 6):
        edges = [(i, j) for i in range(n) for j in range(n) if i != j]
        graph = [tuple(j for b, (u, j) in enumerate(edges) if i == u and mask >> b & 1) for i in range(n)]
        for flags in range(8):
            macro = {i for i in range(n) if flags >> i & 1}
            for reexport, ast in product((set(), {(0, 1), (1, 2)}), (None, 2)):
                seen = {0}
                for _ in range(n):
                    seen |= {
                        v
                        for u in seen
                        for v in graph[u]
                        if u not in macro or v in macro or (u, v) in reexport or v == ast
                    }
                loaded = demand(graph, [0, 0], macro, reexport, ast)
                require(set(loaded) == seen and len(loaded) == len(seen), (graph, loaded))
                direct = set(graph[0])
                queue = deque(direct & macro)
                marked = direct.copy()
                returned = direct.copy()
                while queue:
                    u = queue.popleft()
                    for v in graph[u]:
                        if (u, v) in reexport and v not in marked:
                            marked.add(v)
                            if v in macro:
                                queue.append(v)
                            else:
                                returned.add(v)
                for injected in (set(), {1}):
                    require(
                        (returned & macro) - injected == (direct & macro) - injected,
                        "transitive macro leaked",
                    )
    # All 2^16 directed graphs, including loops, not just DAGs. Cross-check
    # Tarjan's partition and emission order against Warshall reachability.
    n = 4
    vertices = range(n)
    rows = [tuple(v for v in vertices if row >> v & 1) for row in range(1 << n)]
    dags = false_positive = 0
    for graph in product(rows, repeat=n):
        path = closure(graph)
        groups = tarjan(graph)
        rank = {v: i for i, g in enumerate(groups) for v in g}
        require(len(rank) == n and sum(map(len, groups)) == n, "not a partition")
        for u, v in combinations(vertices, 2):
            mutual = bool(path[u] >> v & 1 and path[v] >> u & 1)
            require((rank[u] == rank[v]) == mutual, (u, v, graph))
        require(all(rank[v] <= rank[u] for u in vertices for v in graph[u]), ("component order", graph))
        singleton = all(len(g) == 1 for g in groups)
        no_loop = all(u not in graph[u] for u in vertices)
        dag = all(not (path[u] >> u & 1) for u in vertices)
        require((singleton and no_loop) == dag, graph)
        if dag:
            dags += 1
            require(all(rank[v] < rank[u] for u in vertices for v in graph[u]), graph)
        elif singleton:
            false_positive += 1
    require(dags == 543 and false_positive == 8145, (dags, false_positive))
    print(f"[finite] 65536 graphs, {dags} DAGs, {false_positive} singleton-only cyclic graphs")
    # Independent symbolic check. n simultaneous max-relaxations give candidate
    # dependency heights. A strict rank exists iff positive closure has no cycle.
    v = range(4)
    edge = [[z.Bool(f"e{i}{j}") for j in v] for i in v]
    reach = edge
    height = [z.IntVal(0) for _ in v]
    for pivot in v:
        reach = [[z.Or(reach[i][j], z.And(reach[i][pivot], reach[pivot][j])) for j in v] for i in v]
        nxt = []
        for i in v:
            best = z.IntVal(0)
            for j in v:
                best = z.If(z.And(edge[i][j], height[j] + 1 > best), height[j] + 1, best)
            nxt.append(best)
        height = nxt
    acyclic = z.And(*[z.Not(reach[i][i]) for i in v])
    strict = z.And(*[z.Implies(edge[i][j], height[i] > height[j]) for i in v for j in v])
    check("CJO strict rank certificate iff no cycle (four vertices)", True, strict == acyclic)
    singletons = z.And(*[z.Not(z.And(reach[i][j], reach[j][i])) for i, j in combinations(v, 2)])
    loops = z.Or(*[edge[i][i] for i in v])
    mutant(
        "omit reciprocal-edge check",
        z.And(z.Not(loops), edge[0][1], edge[1][0]),
        acyclic,
        edge[0][1],
        edge[1][0],
    )
    finding("F6 singleton component with a self-edge", z.And(singletons, edge[0][0]), acyclic, edge[0][0])
    cycle = [(1,), (0,)]
    loaded = demand(cycle, [0], set(), set(), None)
    require(loaded == [0, 1] and len(tarjan(cycle)[0]) == 2, "CJO cycle witness")
    finding(
        "F7 completed worklist does not certify a DAG",
        z.And(*[edge[i][j] == (i < 2 and j in cycle[i]) for i in v for j in v]),
        acyclic,
        edge[0][1],
        edge[1][0],
    )


def main():
    load_sources()
    proofs = (operators, interpolation, recovery, spans, expansion, libraries, pipeline, options, modules)
    require(GROUPS == {p.__name__ for p in proofs}, "manifest proof groups differ")
    for proof in proofs:
        print(f"\n== {proof.__name__} ==")
        proof()
    require(COUNTS == Counter(proof=26, mutant=14, machines=7, finding=7), COUNTS)
    print("\nPASS", dict(COUNTS), "Z3", z.get_version_string())


if __name__ == "__main__":
    main()
