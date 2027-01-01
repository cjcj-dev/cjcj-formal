from z3 import And, Bool, Bools, If, Implies, Ints, Not, Or

from vc import src

doc = src("cjfmt/src/Document")
layout_src = src("cjfmt/src/Layout")


def layout():
    l, r, n, i, w, c, t, p, q = Ints("left right count index width column tail penalty old")
    flat, hard, comment, line, lit = Bools("flat hard comment line literal")
    s = layout_src("Layout.tokenAt")
    mid = s.expr("begin + (end - begin) / 2", {"begin": l, "end": r})
    live = And(l >= 0, l < r, r <= n, n < 2**63)
    s.check(
        "fmt_midpoint",
        live,
        mid,
        mid + 1,
        lambda j: And(l <= j, j < r, j < 2**63),
        "binary search midpoint in half-open token range",
        "round singleton up",
    )
    s.need("begin = middle + 1", "end = middle")
    s.check(
        "fmt_search_variant",
        live,
        If(line, r - (mid + 1), mid - l),
        If(line, r - mid, mid - l),
        lambda length: And(length >= 0, length < r - l),
        "both lower-bound branches shrink interval",
        "retain middle on rightward search",
    )
    s = layout_src("Layout.afterLineComment").need("return false", "syntax.tokens[index - 1]")
    zero = s.guard("index == 0", {"index": i})
    s.branch(
        "fmt_previous",
        Not(zero),
        And(i >= 0, i <= n),
        lambda read: Implies(read, And(i - 1 >= 0, i - 1 < n)),
        "predecessor access requires positive token index",
    )
    s = layout_src("Layout.comment")
    short = s.expr("t.text.size < 4", {"t.text.size": n})
    isdoc = s.expr(
        't.text.startsWith("/**") && t.text.size > 4',
        {'t.text.startsWith("/**")': comment, "t.text.size": n},
    )
    begin, end = [int(v) for v in s.find(r"if \(docComment\) \{ (\d+) \} else \{ (\d+) \}").groups()]
    limit = s.expr("t.text.size - 2", {"t.text.size": n})
    s.check(
        "fmt_comment_body",
        And(n >= 0, Not(short)),
        If(isdoc, begin, end),
        If(comment, begin, end),
        lambda j: And(j >= 2, j <= limit, limit < n),
        "doc and ordinary comment slices cannot invert",
        "treat four-byte empty block as doc",
    )
    s.need('if (line.startsWith("*"))', "line[1..]", "if (i == lines.size - 1 && line.isEmpty()) { break }")
    g = s.guard("i == lines.size - 1 && line.isEmpty()", {"i": i, "lines.size": n, "line.isEmpty()": line})
    s.branch(
        "fmt_comment_blank",
        g,
        And(i > 0, i < n),
        lambda stop: Implies(stop, And(i + 1 == n, line)),
        "interior empty lines survive multiline formatting",
        line,
        "stop on any blank",
    )
    s = layout_src("commentGap")
    g = s.guard("lines < 2", {"lines": n})
    count = s.body.count("docs.add(hard())")
    s.check(
        "fmt_comment_gap",
        n >= 0,
        If(g, 1, count),
        If(n <= 2, 1, count),
        lambda j: j == If(n < 1, 1, If(n > 2, 2, n)),
        "comment gap clamps to one or two hard breaks",
        "collapse two-line gap",
    )
    s = layout_src("Layout.separator")
    gap = s.expr(
        r'lines > 0 || gap.contains("\n") || gap.contains("\r")',
        {"lines": n, r'gap.contains("\n")': line, r'gap.contains("\r")': hard},
    )
    g = s.guard('a.startsWith("//") || lineBreak', {'a.startsWith("//")': comment, "lineBreak": gap})
    s.need(
        "if (left.token.kind == TokenKind.COMMENT)",
        "return commentGap(lines)",
        "if (right.token.kind == TokenKind.COMMENT)",
    )
    s.branch(
        "fmt_line_attachment",
        g,
        n >= 0,
        lambda br: Not(br) == And(n == 0, Not(line), Not(hard), Not(comment)),
        "line comments or physical gaps force a break",
        gap,
        "ignore line-comment kind",
    )
    s.branch(
        "fmt_trailing_attachment",
        gap,
        n >= 0,
        lambda br: If(Or(line, hard), br, br == (n > 0)),
        "trailing block comment stays inline only across unbroken gap",
        n > 0,
        "ignore buffer line endings",
    )
    s = layout_src("Layout.sequence")
    g = s.guard("stop > i && stop <= last", {"stop": r, "i": i, "last": n})
    s.branch(
        "fmt_chain_range",
        g,
        And(i >= 0, i < n),
        lambda group: Implies(group, And(r - 1 >= i, r - 1 < n)),
        "group update leaves a live preceding token",
        And(r >= i, r <= n),
        "admit empty chain",
    )
    force = s.guard(
        "end > begin && afterLineComment(end)", {"end": r, "begin": l, "afterLineComment(end)": comment}
    )
    s.need("mustBreak = true", 'if (mustBreak) { "force" }')
    s.branch(
        "fmt_chain_line_comment",
        Or(hard, force),
        And(l < r, comment),
        lambda br: br,
        "line comment at segment boundary overrides chain preference",
        hard,
        "omit forced break",
    )
    s = layout_src("formatSelectedComments")
    selected = s.guard(
        r'token.token.kind == TokenKind.COMMENT && token.text.contains("\n") && token.token.Begin().line <= args.last && token.token.End().line >= args.first',
        {
            "token.token.kind == TokenKind.COMMENT": comment,
            r'token.text.contains("\n")': line,
            "token.token.Begin().line": l,
            "args.last": q,
            "token.token.End().line": r,
            "args.first": p,
        },
    )
    s.branch(
        "fmt_selection",
        selected,
        And(l <= r, p <= q),
        lambda take: take == And(comment, line, Not(Or(l > q, r < p))),
        "inclusive interval intersection selects only multiline comments",
    )
    s = doc("Renderer.append")
    tab = s.expr("(column / 8 + 1) * 8", {"column": c})
    s.check(
        "fmt_tabs",
        And(c >= 0, c <= 2**63 - 9),
        tab,
        tab - 8,
        lambda after: And(after > c, after - c <= 8, after % 8 == 0),
        "next tab stop advances one through eight columns",
        "omit round up",
    )
    s = doc("Renderer.flatSize")
    g = s.guard(
        r'doc.kind == 5 || doc.value.contains("\n") || (doc.kind == 8 && doc.value == "force")',
        {"doc.kind": i, r'doc.value.contains("\n")': line, 'doc.value == "force"': hard},
    )
    over = s.expr("width + 1", {"width": w})
    s.check(
        "fmt_flat_reject",
        And(i != 10, g, w >= 0, r >= 0, r <= w),
        over,
        w,
        lambda size: size > r,
        "hard breaks multiline values and forced chains cannot fit",
        "return exact width",
    )
    s = doc("Renderer.suffixTail").need(
        "tail.add(sibling)",
        "if (hasInlineBreak(sibling)) { open = false; break }",
        "if (open) { tail.add(all: suffix) }",
    )
    g = s.guard("open", {"open": Not(hard)})
    s.check(
        "fmt_suffix_stop",
        And(n >= 1, t > 0),
        If(g, n + t, n),
        n + t,
        lambda size: If(hard, size == n, size > n),
        "outer suffix counted only without sibling break",
        "always append suffix",
    )
    s = doc("Renderer.render")
    fits = s.expr(
        "flat || flatSize(doc.children[0], remaining) + inlineWidth(suffix) <= remaining",
        {"flat": flat, "flatSize(doc.children[0], remaining)": c, "inlineWidth(suffix)": t, "remaining": r},
    )
    s.branch(
        "fmt_group_budget",
        fits,
        And(c >= 0, t >= 0),
        lambda use: If(flat, use, use == (t <= r - c)),
        "flat decision budgets punctuation and comments",
        Or(flat, c <= r),
        "ignore suffix width",
    )
    g = s.guard(
        'current + 1 + first > width && !(doc.value == "literal" && first > width)',
        {"current": c, "first": n, "width": w, 'doc.value == "literal"': lit},
    )
    s.branch(
        "fmt_literal",
        g,
        And(c >= 0, n >= 0, w >= 0),
        lambda br: If(And(lit, n > w), Not(br), br == (w - c <= n)),
        "indivisible oversized literal avoids useless break",
        c + 1 + n > w,
        "drop literal exception",
    )
    s = doc("Renderer.renderFill")
    supported = Bool("supported")
    fallback = s.guard(
        "!collector.supported || items.size < 2", {"collector.supported": supported, "items.size": n}
    )
    s.branch(
        "fmt_dp_entry",
        fallback,
        n >= 0,
        lambda skip: Implies(Not(skip), And(supported, n - 1 > 0)),
        "fill solver requires supported nontrivial list",
        Not(supported),
        "ignore short list",
    )
    s.need(
        "Array<Int64>(count + 1", "for (end in start..count)", "overflow[end + 1]", "ends[start] = end + 1"
    )
    stop = s.expr("end + 1", {"end": r})
    s.check(
        "fmt_dp_progress",
        And(l >= 0, l <= r, r < n),
        stop,
        stop - 1,
        lambda j: And(j > l, j < n + 1),
        "chosen line end progresses within cost table",
        "store inclusive end",
    )
    g = s.guard("end + 1 < count", {"end": r, "count": n})
    s.branch(
        "fmt_penalty",
        g,
        And(r >= 0, r < n),
        lambda take: Implies(take, r + 1 < n),
        "last item never reads following penalty",
        r + 1 <= n,
        "admit sentinel as item",
    )
    g = s.guard("transitions <= 131072", {"transitions": n})
    stop = s.guard("transitions > 131072", {"transitions": n})
    s.branch(
        "fmt_partial_dp",
        g,
        n >= 0,
        lambda use: use == Not(stop),
        "interrupted table always routes to greedy fallback",
        n <= 131073,
        "reuse partial table",
    )
    g = s.guard(
        "costOverflow < bestOverflow || (costOverflow == bestOverflow && (costPenalty < bestPenalty || (costPenalty == bestPenalty && costLines <= bestLines)))",
        {
            "costOverflow": l,
            "bestOverflow": r,
            "costPenalty": p,
            "bestPenalty": q,
            "costLines": c,
            "bestLines": n,
        },
    )
    s.branch(
        "fmt_cost_order",
        g,
        True,
        lambda improve: improve == Not(Or(l > r, And(l == r, p > q), And(l == r, p == q, c > n))),
        "overflow outranks penalty then line count with latest tie winning",
        Or(l < r, p < q),
        "let cheaper penalty override overflow",
    )
