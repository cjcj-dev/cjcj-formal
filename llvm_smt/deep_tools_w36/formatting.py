"""Formatter acceptance, token spans, comment retention and layout transitions."""

from z3 import And, Bool, Bools, If, Implies, Ints, Not, Or, StringVal
from vcgen import Source

FRONT = "cjfmt/src/Frontend"
LAY = "cjfmt/src/Layout"
DOC = "cjfmt/src/Document"
REG = "cjfmt/src/Region"
s = Source(FRONT, "Syntax.sameProgram")
s.need(
    "if (!other.valid)",
    "shape.size != other.shape.size",
    "shape[i] != other.shape[i]",
    "commentsBefore.add(commentKey(t.text))",
    "commentsAfter.add(commentKey(t.text))",
    "commentsBefore.size != commentsAfter.size",
    "commentsBefore[i] != commentsAfter[i]",
    "directiveLines() != other.directiveLines()",
    "before.size != after.size",
    "return true",
)
valid = Bool("parsed")
# Each indexed inequality represents a witness at an arbitrary common index.
diffs = [
    "shape.size != other.shape.size",
    "shape[i] != other.shape[i]",
    "commentsBefore.size != commentsAfter.size",
    "commentsBefore[i] != commentsAfter[i]",
    "directiveLines() != other.directiveLines()",
    "before.size != after.size",
    "before[i].token.kind != after[i].token.kind",
    "tokenKey(before[i]) != other.tokenKey(after[i])",
]
changes = [Ints("old%d new%d" % (i, i)) for i in range(len(diffs))]
guards = [s.expr("!other.valid", {"other.valid": valid}).val]
for text, (old, new) in zip(diffs, changes):
    l, r = text.split(" != ")
    guards.append(s.expr(text, {l: old, r: new}).val)
assert s.text.count("return false") == 8
s.need(diffs[-2] + " || " + diffs[-1])


def accepts(skip=-1):
    return Not(Or([g for i, g in enumerate(guards) if i != skip]))


for i, label in enumerate(
    [
        "reparse",
        "ast_cardinality",
        "ast_kind",
        "comment_cardinality",
        "comment_sequence",
        "directive_attachment",
        "token_cardinality",
        "token_kind",
        "token_key",
    ]
):
    spec = valid if i == 0 else changes[i - 1][0] == changes[i - 1][1]
    s.v(
        "format_accept_requires_" + label,
        [],
        accepts(),
        accepts(i),
        lambda ok: Implies(ok, spec),
        "delete " + ("parse guard" if i == 0 else diffs[i - 1]),
    )
# Splitting tokens by kind loses relative placement for ordinary comments.
pos1, pos2 = Ints("beforeSlot afterSlot")
s.discrepancy(
    "ordinary_comment_slot",
    379,
    "commentsBefore.add",
    [accepts(), pos1 == 0, pos2 == 1, pos1 != pos2],
    dict(before=pos1, after=pos2, accepted=accepts()),
)
s = Source(FRONT, "Syntax.directiveLines")
n, i, j, k, l = Ints("size index previous current following")
left = s.expr(
    "first > 0 && tokens[first - 1].token.End().line == line",
    {"first": i, "tokens[first - 1].token.End().line": j, "line": k},
)
right = s.expr(
    "last + 1 < tokens.size && tokens[last + 1].token.Begin().line == line",
    {"last": i, "tokens.size": n, "tokens[last + 1].token.Begin().line": l, "line": k},
)
left.case("directive_left_bound", [i == 0], False, ">", ">=")
right.case("directive_right_bound", [i == n - 1, n > 0], False, "<", "<=")
s.v(
    "directive_single_line",
    [j < k, l > k, i > 0, i + 1 < n],
    Or(left.val, right.val),
    Or(left("==", "<="), right.val),
    False,
    "cross left line boundary",
)

s = Source(FRONT, "commentKey").need(
    'if (value.startsWith("//")) { return value.trimAsciiEnd() }',
    'if (body.contains("/*")) { return value }',
    "key.trimAscii()",
)
doc, star = Bools("docPrefix star")
isdoc = s.expr(
    'value.startsWith("/**") && value.size > 4', {'value.startsWith("/**")': doc, "value.size": n}
)
isdoc.case("comment_empty_block_kind", [doc, n == 4], False, ">", ">=")
strip = s.expr('i > 0 && line.startsWith("*")', {"i": i, 'line.startsWith("*")': star})
strip.case("comment_first_star_preserved", [i == 0, star], False, ">", ">=")
strip.case("comment_body_without_decoration", [i > 0, Not(star)], False, "&&", "||")
documentation, regular = s.capture(r'return \(if \(doc\) \{ "([^"]+)" \} else \{ "([^"]+)" \}')
docKey = StringVal(documentation) + StringVal("a")
blockKey = StringVal(regular) + StringVal("*a")
s.discrepancy(
    "comment_kind_collision",
    435,
    "key.trimAscii()",
    [docKey == blockKey],
    dict(doc=docKey, ordinary=blockKey),
)

s = Source(LAY, "Layout.comment")
s.need(
    't.text.startsWith("//")',
    "trimAsciiEnd()",
    't.text[2..t.text.size - 2].contains("/*")',
    "return text(t.text)",
    'if (line.startsWith("*"))',
    "docs.add(hard())",
)
block, nested = Bools("block nested")
keep = s.expr(
    '!t.text.startsWith("/*") || t.text.size < 4 || t.text[2..t.text.size - 2].contains("/*")',
    {
        't.text.startsWith("/*")': block,
        "t.text.size": n,
        't.text[2..t.text.size - 2].contains("/*")': nested,
    },
)
keep.case("comment_nested_verbatim", [block, n >= 8, nested], True, "|| t.text[", "&& t.text[")
keep.case("comment_short_no_slice", [block, n == 3, Not(nested)], True, "< 4", "< 3")
s = Source(LAY, "Layout.separator")
lf, cr, slash = Bools("lf cr slash")
br = s.expr(
    r'lines > 0 || gap.contains("\n") || gap.contains("\r")',
    {"lines": n, r'gap.contains("\n")': lf, r'gap.contains("\r")': cr},
)
gap = s.expr('a.startsWith("//") || lineBreak', {'a.startsWith("//")': slash, "lineBreak": br.val})
gap.case("comment_line_cannot_swallow_next", [slash], True, "||", "&&")
br.case("comment_cr_only_break", [n == 0, Not(lf), cr], True, r'gap.contains("\r")', "false")
s = Source(LAY, "commentGap")
(cut,) = s.capture(r"if \(lines < (\d+)\) \{ return hard\(\) \}")
breaks = s.text.count("docs.add(hard())")
s.v(
    "comment_blank_line_cap",
    [n >= 1],
    If(n < int(cut), 1, breaks),
    If(n <= int(cut), 1, breaks),
    If(n > 2, 2, n),
    "strict threshold becomes inclusive",
)

s = Source(LAY, "Layout.tokenAt")
lo, hi, off, start = Ints("lo hi offset middleStart")
mid = s.expr("begin + (end - begin) / 2", {"begin": lo, "end": hi})
lt = s.expr(
    "syntax.tokens[middle].first < offset", {"syntax.tokens[middle].first": start, "offset": off}
)
step = s.expr("middle + 1", {"middle": mid.val})
active = [lo >= 0, lo < hi]
s.v(
    "token_search_midpoint",
    active,
    mid.val,
    mid("/ 2", "/ 1"),
    lambda m: And(lo <= m, m < hi),
    "divide by one",
)
s.v(
    "token_search_termination",
    active,
    If(lt.val, hi - step.val, mid.val - lo),
    If(lt.val, hi - mid.val, mid.val - lo),
    lambda size: And(size >= 0, size < hi - lo),
    "do not advance past smaller token",
)
lt.case("token_search_lower_bound_equal", active + [start == off], False, "<", "<=")
s = Source(REG, "RegionFormattingTracker.ExpandToInclude")
l, r, a, b = Ints("left right begin end")
hit = s.expr(
    "!(shouldFormatBegin > node.end || shouldFormatEnd < begin)",
    {"shouldFormatBegin": l, "shouldFormatEnd": r, "node.end": b, "begin": a},
)
hit.case("format_region_closed_end", [l <= r, a <= b, r == a], True, "<", "<=")
s.need(
    "if (begin < shouldFormatBegin) { shouldFormatBegin = begin }",
    "if (node.end > shouldFormatEnd) { shouldFormatEnd = node.end }",
)
pre = [l <= r, a <= b, hit.val]
s.v(
    "format_expansion_covers_both",
    pre,
    [If(a < l, a, l), If(b > r, b, r)],
    [l, If(b > r, b, r)],
    lambda p: And(p[0] <= l, p[0] <= a, p[1] >= r, p[1] >= b),
    "omit begin update",
)
s = Source(LAY, "formatSource")
partial = s.expr(
    "syntax.tokens[first].first < begin || syntax.tokens[last - 1].last > end",
    {"syntax.tokens[first].first": l, "begin": a, "syntax.tokens[last - 1].last": r, "end": b},
)
partial.case(
    "format_partial_literal_indivisible", [l <= r, a <= b], Not(And(a <= l, r <= b)), "||", "&&"
)
depth, amt, w, col, body, tail = Ints("depth amount width column body tail")
ind = s.expr("level * options.indentWidth", {"level": depth, "options.indentWidth": amt})
s.v(
    "format_region_depth_step",
    [depth >= 0, amt > 0],
    ind(updates={"level": depth + 1}) - ind.val,
    ind("*", "+") - ind.val,
    amt,
    "use addition for region indent",
)
s = Source(DOC, "Renderer.render")
s.need(
    "case 2 => render(doc.children[0], indent + doc.amount",
    "case 5 => breakLine(indent)",
    "case 7 =>",
    "breakLine(indent + doc.amount)",
)
nest = s.expr("indent + doc.amount", {"indent": depth, "doc.amount": amt})
nest.case("indent_nesting_monotone", [depth >= 0, amt > 0], lambda i: i > depth, "+", "-")
s.v(
    "indent_two_levels_compose",
    [depth >= 0, amt > 0, w > 0],
    nest(updates={"indent": nest.val, "doc.amount": w}),
    nest.val,
    depth + amt + w,
    "omit inner indent",
)
flat, literal, force, auto = Bools("flat literal force auto")
fit = s.expr(
    "flat || flatSize(doc.children[0], remaining) + inlineWidth(suffix) <= remaining",
    {
        "flat": flat,
        "flatSize(doc.children[0], remaining)": body,
        "inlineWidth(suffix)": tail,
        "remaining": w,
    },
)
fit.case(
    "format_suffix_budget",
    [Not(flat), body <= w, body + tail > w, body >= 0],
    False,
    "inlineWidth(suffix)",
    "0",
)
fit.case("format_exact_fit", [Not(flat), w == body + tail, body > 0, tail >= 0], True, "<=", "<")
choice = s.expr(
    'current + 1 + first > width && !(doc.value == "literal" && first > width)',
    {"current": col, "first": body, "width": w, 'doc.value == "literal"': literal},
)
choice.case("indent_choice_separator", [col >= 0, body > 0, col + body == w], True, "+ 1", "+ 0")
choice.case("indent_unbreakable_literal", [col >= 0, w > 0, body > w, literal], False, "!", "")
chain = s.expr(
    'doc.value == "force" || (!flat && doc.value == "auto" && current + flatSize(concat(rest), width) + inlineWidth(suffix) > width)',
    {
        'doc.value == "force"': force,
        "flat": flat,
        'doc.value == "auto"': auto,
        "current": col,
        "flatSize(concat(rest), width)": body,
        "inlineWidth(suffix)": tail,
        "width": w,
    },
)
chain.case("indent_forced_chain", [force, Not(auto)], True, "||", "&&")
chain.case(
    "indent_flat_chain", [flat, auto, Not(force), col + body > w, tail >= 0], False, "!flat", "flat"
)
s = Source(DOC, "Renderer.append")
tab = s.expr("(column / 8 + 1) * 8", {"column": col})
tab.case("indent_tab_strict_progress", [col >= 0], lambda x: And(x > col, x <= col + 8), "+ 1", "+ 0")
tab.case("indent_tab_alignment", [col >= 0], lambda x: x % 8 == 0, "* 8", "* 7")
s = Source(DOC, "FillCollector.collect")
f = s.expr(
    'Renderer(width, "\\n").flatSize(doc, width) + indent <= width',
    {'Renderer(width, "\\n").flatSize(doc, width)': body, "indent": depth, "width": w},
)
large, small = map(int, s.capture(r"<= width\) \{ (\d+) \} else \{ (\d+) \}"))
s.v(
    "indent_nested_fit_penalty",
    [body >= 0, depth >= 0, w > 0],
    If(f.val, large, small),
    If(f("+", "-"), large, small),
    lambda p: (p > 100) == (body <= w - depth),
    "subtract indent from occupied width",
)
