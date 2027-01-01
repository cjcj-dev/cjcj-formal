"""Macro scopes, tokens, span arithmetic, cache coherence and lowering."""

from harness import *

ME = "@MacroEvaluation"
MX = "@MacroExpansion"
MP = "@MacroProcess"
MC = "@MacroCommon"
CACHE = "@MacroExpansionCache"
WIRE = "@TokenSerialization"
D = "Desugar/AfterTypeCheck/"
x, y, z, u, v, w, i, n, m, j = bv("x y z u v w i n m j")
a, b, c, d, e, f, g, h, r = bits("a b c d e f g h r")
p = Site(ME, 24)
p.check(
    "token_slice_clipping",
    "a range scan stops at the earlier of finish and the end of input",
    "idx <",
    ("&&", "||"),
    lambda take: Implies(And(i >= 0, i >= x), take(i, y, i, n) == And(i < If(y < n, y, n), i >= x)),
)
p = Site(ME, 34)


def splice(s):
    hit = expr(next(q for q in guards(s) if "start" in q))
    # After replacing a four-token invocation, output j>=start+1 reads j+3.
    pos = If(hit(i, x), i + 4, i + 1)
    return Implies(
        And(x >= 0, n >= 4, x <= n - 4, i >= 0, i < n),
        And(
            Implies(i == x, pos == x + 4),
            Implies(i < x, pos <= x),
            Implies(i >= x + 4, pos - 3 == i - 2),
        ),
    )


p.block(
    "token_splice_frontier",
    "a four-token replacement advances over exactly its own span and leaves outside steps unchanged",
    ("idx == start", "idx >= start"),
    splice,
)
p = Site(ME, 50)
p.check(
    "escape_lookahead",
    "a nonterminal escape always has a next token",
    "idx ==",
    ("==", ">"),
    lambda last: Implies(And(i >= 0, i < n, Not(last(i, n))), And(i + 1 >= 0, i + 1 < n)),
)
p = Site(ME, 68)
p.check(
    "escape_locality",
    "in a single file only listed coordinates are escaped independent of list order",
    "escapePos ==",
    ("==", "!="),
    lambda hit: Or(hit(x, z), hit(y, z)) == member(z, [y, x]),
)
p = Site(ME, 77)
p.check(
    "macro_invocation_head",
    "a macro probe needs both the sigil and a readable following name",
    "curIndex >=",
    ("||", "&&"),
    lambda reject: Implies(And(i >= 0, n >= 0, Not(reject(i, n, x, y))), And(i + 1 < n, x == y)),
)
p = Site(ME, 121)
p.check(
    "bracket_depth_stop",
    "bracket walking stops exactly at depth zero or exhaustion",
    "depth >",
    ("&&", "||"),
    lambda step: Implies(And(n >= 0, i >= 0, i <= n, x >= 0), Not(step(i, n, x)) == Or(n == i, x == 0)),
)
p = Site(ME, 164)
p.test(
    "token_end_boundary",
    "adjacent end and begin matches give the same exclusive slice cut",
    "idx + 1",
    ("+", "-"),
    lambda end: Implies(And(0 <= i, i < n), And(end(i) <= n, end(i) - i == 1)),
)


def table(s):
    return dict(re.findall(r"case ScopeKind\.(\w+) => (?:Eval)?ParsedScopeKind\.(\w+)", s))


p = Site(ME, 195)


def scope_injection(s):
    entries = table(s)
    domain = sorted(entries)
    require(len(domain) == 16, "scope count")
    codes = [domain.index(entries[key]) for key in domain]
    return Implies(And(i >= 0, i < 16, j >= 0, j < 16, pick(codes, i, -1) == pick(codes, j, -1)), i == j)


p.block(
    "parser_scope_injection",
    "all sixteen evaluation scopes remain distinguishable after conversion",
    ("EvalParsedScopeKind.CLASS_BODY", "EvalParsedScopeKind.STRUCT_BODY"),
    scope_injection,
)
p = Site(MX, 124)


def agree(s):
    eval_map, parse_map = table(Site(ME, 195).body), table(s)
    domain = sorted(eval_map)
    return Implies(
        And(i >= 0, i < len(domain)),
        pick([domain.index(eval_map[k]) for k in domain], i, -1)
        == pick([domain.index(parse_map[k]) for k in domain], i, -1),
    )


p.block(
    "scope_phase_agreement",
    "expansion and evaluation dispatch to the same parser scope",
    ("ParsedScopeKind.PROP_MEMBER_GETTER_BODY", "ParsedScopeKind.PROP_MEMBER_SETTER_BODY"),
    agree,
)
p = Site(ME, 216)
p.check(
    "primary_parameter_hygiene",
    "unrelated nodes or distinct begin positions cannot select primary-parameter scope",
    "ASTKindEquals",
    ("&&", "||"),
    lambda matches: Implies(matches(a, x, y), And(a, x - y == 0)),
)
p = Site(ME, 141)
p.check(
    "interpolation_parent",
    "interpolation is transparent to the parent chain while an ordinary call opens a scope",
    "isForInterpolation",
    ("call.is", "!call.is"),
    lambda skip: Implies(x != y, And((If(skip(a), x, y) == x) == a, (If(skip(a), x, y) == y) == Not(a))),
)
p = Site("@MacroCall", 642)
p.check(
    "ancestor_context",
    "parent traversal matches a full name in either ancestor and excludes siblings",
    "GetFullName",
    ("==", "!="),
    lambda hit: Implies(Distinct(x, y, z), And(Or(hit(x, y), hit(y, y)), Not(Or(hit(x, z), hit(y, z))))),
)
p = Site(MC, 202)
p.check(
    "modal_pair_lookahead",
    "a candidate modal pair needs two in-bounds nontrivia slots",
    "pair + 1",
    (">=", ">"),
    lambda fail: Implies(And(i >= 0, i <= n, n < 2**63 - 1, Not(fail(i, n, a))), And(n - i >= 2, a)),
)
p.test(
    "modal_adjacency",
    "requiring adjacent specifiers preserves touching pairs and excludes spaced ones",
    "!requireAdjacent || tokens[pair].End() == tokens[pair + 1].Begin()",
    ("||", "&&"),
    lambda ok: And(ok(False, x, y), ok(True, x, y) == (x - y == 0)),
)
p = Site(ME, 667)
p.check(
    "retokenization_gap",
    "zero gap is reserved for doubled question marks and modal pairs",
    "TokenKind.QUEST &&",
    ("&&", "||"),
    lambda touch: If(touch(x, z, y, z, i, a), 0, 1) == If(Or(And(x == y, y == z), And(i >= 0, a)), 0, 1),
)
p = Site(ME, 1563)


def combined(s):
    clauses = re.findall(r"if \(token.kind == TokenKind\.(\w+)\) \{ (.*?) \}", s)
    checks = []
    for kind, body in clauses:
        if kind == "IDENTIFIER":
            continue
        length = {"RSHIFT_ASSIGN": 3, "RSHIFT": 2, "COALESCING": 2, "GE": 2}[kind]
        offsets = re.findall(r"token.Begin\(\)(?: \+ (\d+))?", body)
        pts = [x + int(num or 0) for num in offsets]
        require(len(pts) == length * 2, kind)
        for k in range(length):
            checks.extend([pts[2 * k] == x + k, pts[2 * k + 1] - pts[2 * k] == 1])
        checks.append(pts[-1] == x + length)
    return Implies(And(x >= 0, x <= 2**63 - 4), And(*checks))


p.block(
    "combined_span_partition",
    "split punctuation tiles the original two- or three-column span exactly once",
    ("+ 3", "+ 2"),
    combined,
)
p = Site(MP, 116)


def translation(s):
    x, y, z, u, v, w = Ints("sourceLine sourceCol baseLine baseCol destLine destCol")
    line = expr(grab(r"let line = (.*?) var column", s))
    col = expr(grab(r"\{ column = (.*?) \}", s))
    same_line = expr(next(guards(s)))

    def move(pt, base, to):
        return line(pt[0], to[0], base[0]), If(
            same_line(pt[0], base[0]), col(pt[1], to[1], base[1]), pt[1]
        )

    point, src, dst = (x, y), (z, u), (v, w)
    return Implies(
        And(*[And(q >= 0, q < 2**60) for q in [x, y, z, u, v, w]]),
        same(move(move(point, src, dst), dst, src), point),
    )


p.block(
    "interpolation_translation",
    "moving interpolation coordinates to a new start and back restores bounded coordinates",
    ("start.line -", "start.line +"),
    translation,
)
p = Site(MP, 188)
p.check(
    "position_map_first_writer",
    "the first nontrivia occurrence owns the original position key",
    "!hasPosition64",
    ("&&", "||"),
    lambda insert: Implies(
        And(x != y, y != z, x != z),
        And(insert(x, y, x, z, False), Not(insert(x, y, x, z, True)), Not(insert(y, y, y, z, False))),
    ),
)
p.test(
    "expanded_span_chain",
    "two consecutive synthetic spans conserve combined width plus the optional gap",
    "lastColumn + getTokenLengthForMap(token)",
    ("+", "-"),
    lambda end: Implies(
        And(x >= 0, x < 2**60, y >= 0, y < 2**60, z >= 0, z < 2**60),
        And(
            end(x, y) >= x,
            end(end(x, y) + If(a, BitVecVal(1, 64), BitVecVal(0, 64)), z) - x
            == y + z + If(a, BitVecVal(1, 64), BitVecVal(0, 64)),
        ),
    ),
)
p = Site(MC, 87)
p.test(
    "raw_delimiter_width",
    "each additional hash delimiter contributes exactly two columns",
    "originalSize + (Int64(delimiterNum) + 1) * 2",
    ("* 2", "* 1"),
    lambda width: Implies(
        And(i >= 0, i < 2**32 - 1, x >= 0, x < 2**62),
        And(width(x, i + 1) - width(x, i) == 2, width(x, i) > x),
    ),
)
p = Site(WIRE, 21)


def wire(s):
    guard = next(guards(s))
    # First comparison is unsigned. Remaining bounds are signed.
    fileop, rest = guard.split(" || ", 1)
    rel = {">": UGT, ">=": UGE}[grab(r"file (\S+) UInt64", fileop)]
    reject = Or(rel(x, 2**32 - 1), expr(rest)(y, -(2**31), y, 2**31 - 1, z, -(2**31), z, 2**31 - 1))
    back = lambda q: SignExt(32, Extract(31, 0, q))
    return Not(reject) == And(x == ZeroExt(32, Extract(31, 0, x)), back(y) == y, back(z) == z)


p.block(
    "wire_position_domain",
    "position guard accepts exactly lossless unsigned-file and signed-coordinate round trips",
    ("file >", "file >="),
    wire,
)
p = Site(CACHE, 81)
p.test(
    "macro_cache_isolation",
    "any observed context, parent, child, report or interpolation excludes reuse",
    p.body.removeprefix("return "),
    ("&&", "||"),
    lambda free: (
        free(a, b, c, d, e, f, g, h, r)
        == Not(Or(a, Not(b), Not(c), Not(d), Not(e), Not(f), Not(g), Not(h), r))
    ),
)
p = Site(CACHE, 106)
p.check(
    "library_cache_epoch",
    "different or absent library versions cannot share an expansion",
    "version.isEmpty",
    ("||", "&&"),
    lambda reject: Implies(Not(reject(x == 0, x, y)), And(x == y, y != 0)),
)
p = Site(CACHE, 138)
p.check(
    "macro_clear_barrier",
    "clearing the cache blocks stale in-flight inserts even into an empty slot",
    "generation !=",
    ("||", "&&"),
    lambda reject: And(reject(i + 1, i, False), reject(i, i, True), Not(reject(i, i, False))),
)
p = Site(CACHE, 52)


def spans(s):
    fields = re.findall(r"keyPosition\(key, token\.(\w+)\(\)\)", s)

    def key(lo, hi):
        return Concat(*[{"Begin": lo, "End": hi}[q] for q in fields])

    return (key(x, y) == key(u, v)) == And(x == u, y == v)


p.block(
    "cache_token_span_identity",
    "the length-delimited key includes both token endpoints under injective field encoding",
    ("token.End()", "token.Begin()"),
    spans,
)
p = Site(D + "Coalescing", 54)


def coalesce(s):
    cases = re.findall(r"matchCases.add\((\w+)\)", s)
    value = z
    for case in reversed(cases):
        value = If(a, x, value) if case == "valCase" else y
    return value == If(a, x, y)


p.block(
    "coalesce_first_match",
    "Some returns its bound value and only None selects the fallback",
    ("add(valCase)", "add(wildMatchCase)"),
    coalesce,
)
p = Site(D + "Coalescing", 93)
p.check(
    "coalesce_lowering_domain",
    "only a parameterized core Option can reach extraction of the payload type",
    "leftTy.IsCoreOptionType",
    ("||", "&&"),
    lambda skip: Implies(And(n >= 0, Not(skip(a, n == 0))), And(a, n > 0)),
)
p = Site(D + "IfExpr", 6)


def unit(s):
    skip = expr(next(q for q in guards(s) if "IsSubtype" in q))
    once = If(skip(a), i, i + 1)
    return Implies(
        And(i > 0, i < 2**63 - 2), And(If(skip(True), once, once + 1) == once, once == If(a, i, i + 1))
    )


p.block(
    "unit_insertion_idempotent",
    "after setting the then-branch type to Unit a second pass adds no node",
    ("if (typeManager.IsSubtype", "if (!typeManager.IsSubtype"),
    unit,
)
p = Site(D + "RangeExpr", 13)


def range_flags(s):
    args = re.findall(r"LitConstKind.BOOL, (\w+), boolTy", s)

    def encode(*values):
        env = dict(zip(["hasStartText", "hasStopText", "isClosedText"], values))
        return [env[k] for k in args]

    return same(encode(a, b, c), encode(d, e, f)) == same([a, b, c], [d, e, f])


p.block(
    "range_lowering_flags",
    "lowered calls preserve start and stop presence independently of closedness",
    ("BOOL, hasStopText", "BOOL, hasStartText"),
    range_flags,
)
p = Site(D + "BinaryExpr", 33)


def pipeline(s):
    events = re.findall(r"nodes.add\((\w+)\)", s)
    initialized = BoolVal(False)
    # A variable reference selects the pre-existing binding only if the
    # temporary has not been initialized or it names a different variable.
    for event in events:
        if event == "varDecl":
            initialized = True
        else:
            observed = If(And(initialized, i == j), x, y)
    return Implies(i == j, observed == x)


p.block(
    "pipeline_evaluation_order",
    "the pipeline initializes its temporary before the inner call reads it",
    ("nodes.add(varDecl) nodes.add(desugar)", "nodes.add(desugar) nodes.add(varDecl)"),
    pipeline,
)
