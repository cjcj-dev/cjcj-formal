"""Extract a local decision or a basic block with observable post-state."""

import re
from laws import specialized
from inventory import delimiters
from terms import (
    Parser,
    Unsupported,
    Token,
    chunks,
    statements,
    spelling,
    generic,
    groups,
    bindings,
    call,
    lit,
    leaf,
    INT,
    TYPES,
)


def scopes(ts):
    """Visit closure bodies as local entry points. Exclude nested named functions."""
    yield ts
    for i, t in enumerate(ts):
        if t not in ("()", "[]", "{}"):
            continue
        if t == "{}" and "func" in ts[max(0, i - 5) : i]:
            continue
        inner = t.children
        if "=>" in inner and "case" not in inner:
            inner = inner[inner.index("=>") + 1 :]
        yield from scopes(inner)


def first(ts):
    if ts and ts[0] == "{}":
        ts = ts[0].children
    return spelling(next(statements(ts), [])) or "continue block"


def fold(op, seq):
    a, *rest = seq
    for b in rest:
        a = [op, "b", a, b]
    return a


def expr(p, ts, want=None):
    if not ts:
        raise Unsupported("empty expression")
    try:
        return p.expr(ts, want)
    except Unsupported:
        # Expose just the live result of an unsupported subexpression.
        return leaf("eval(" + spelling(ts) + ")", want or "v")


def pattern(p, ps, x):
    if "where" in ps:
        k = ps.index("where")
        return ["&&", "b", pattern(p, ps[:k], x), guard(p, ps[k + 1 :])]
    if "|" in ps:
        return fold("||", [pattern(p, v, x) for v in chunks(ps, "|")])
    if ps == ["_"]:
        return lit(1, "b")
    if ps[0] in ("Some", "None", "Ok", "Err"):
        tag = call("some" if ps[0] in ("Some", "None") else "ok", "b", x)
        if ps[0] in ("None", "Err"):
            return ["not", "b", tag]
        if len(ps) > 1 and ps[1] == "()":
            sub = ps[1].children
            if sub and (
                len(sub) > 1 or INT.fullmatch(sub[0]) or sub[0] in ("None", "true", "false")
            ):
                return ["&&", "b", tag, pattern(p, sub, call("unwrap", "v", x))]
        return tag
    if ps == ["()"] and x[0] == "fn:tuple":
        parts = list(chunks(ps[0].children))
        if len(parts) == len(x) - 2:
            return fold("&&", [pattern(p, q, y) for q, y in zip(parts, x[2:])])
    if len(ps) == 1:
        v = ps[0]
        if v in ("LT", "EQ", "GT"):
            return ["==", "b", x, lit(["LT", "EQ", "GT"].index(v), x[1])]
        if v in ("true", "false"):
            return x if v == "true" else ["not", "b", x]
        if INT.fullmatch(v) or v.startswith(("'", "b'")):
            return ["==", "b", x, p.expr(ps, x[1])]
        if v[0].islower():
            return lit(1, "b")  # binding
    if ":" in ps:
        return call("is:" + spelling(ps[ps.index(":") + 1 :]), "b", x)
    return call("matches:" + spelling(ps), "b", x)


def guard(p, ts):
    if ts[0] == "let" and "<-" in ts:
        if "&&" in ts:
            return fold("&&", [guard(p, x) for x in chunks(ts, "&&")])
        k = ts.index("<-")
        return pattern(p, ts[1:k], expr(p, ts[k + 1 :]))
    return expr(p, ts, "b")


def branch(kind, site, tests, actions, **extra):
    if len(actions) != len(tests) + 1:
        raise ValueError(actions)
    return dict(kind=kind, site=site, tests=tests, actions=actions, **extra)


def decision(p, ts, j):
    w = ts[j]
    if w == "match":
        arg = ts[j + 1]
        x = expr(p, arg.children) if arg == "()" else None
        block = ts[j + 1 + int(x is not None)]
        arms = list(chunks(block.children, "case"))[1:]
        if len(arms) == 1 and arms[0][0] != "_":
            arm = arms[0]
            k = arm.index("=>")
            return data(
                "single case", w.line, [["result", p.expr(arm[k + 1 :])]], event=spelling(arm[:k])
            )
        if len(arms) < 2:
            return
        tests, actions = [], []
        for arm in arms:
            k = arm.index("=>")
            ps = arm[:k]
            actions.append(first(arm[k + 1 :]))
            if ps == ["_"] or len(actions) == len(arms):
                break
            tests.append(pattern(p, ps, x) if x is not None else guard(p, ps))
        if tests:
            return branch("match", w.line, tests, actions)
    elif ts[j + 1] == "()":
        cond = ts[j + 1].children
        if w == "for":
            it = cond[cond.index("in") + 1 :]
            if "where" in it:
                it = it[: it.index("where")]
            if ".." in it or "..=" in it:
                k = it.index(".." if ".." in it else "..=")
                lo = expr(p, it[:k], "i64")
                hi = expr(p, it[k + 1 :], "i64")
                if hi[1] != lo[1]:
                    raise Unsupported("range types")
                # Arbitrary candidate in a unit-stride range, including the upper boundary.
                i = leaf("candidate", lo[1])
                g = ["&&", "b", ["<=", "b", lo, i], ["<" if it[k] == ".." else "<=", "b", i, hi]]
            else:
                g = call("iterator.hasNext", "b", expr(p, it))
        else:
            g = guard(p, cond)
        if g[0] in ("#0", "#1"):
            return
        if ts[j + 2 : j + 3] != ["{}"]:
            return
        dst = first([ts[j + 2]])
        rest = ts[j + 3 :]
        alt = first(rest[1:] if rest[:1] == ["else"] else rest) if w == "if" else "exit loop"
        return branch(str(w), w.line, [g], [dst, alt])


def decisions(p, blocks):
    for ts in blocks:
        for j, w in enumerate(ts[:-1]):
            if w in ("match", "if", "for", "while"):
                try:
                    d = decision(p, ts, j)
                except Unsupported:
                    continue
                if d:
                    yield d
    for ts in blocks:
        for st in statements(ts):
            for a in chunks(generic(st)):
                if "??" in a:
                    # Project the ordered lazy fallback chain (including early returns).
                    k = a.index("??")
                    start = max(
                        [
                            i + 1
                            for i, t in enumerate(a[:k])
                            if t in ("=", "return", "=>", ":", "case")
                        ]
                        + [0]
                    )
                    parts = list(chunks(a[start:], "??"))
                    if len(parts) < 2 or not all(parts):
                        continue
                    tests = [call("some", "b", expr(p, v)) for v in parts[:-1]]
                    actions = ["unwrap " + spelling(v) for v in parts[:-1]] + [spelling(parts[-1])]
                    yield branch("coalesce", a[k].line, tests, actions)
                for i, w in enumerate(a[:-1]):
                    if w == "?" and a[i + 1] in (".", "[]") and i:
                        start = max(
                            [j + 1 for j, t in enumerate(a[:i]) if t in ("return", "=", ":", "=>")]
                            + [0]
                        )
                        if start < i:
                            yield branch(
                                "optional",
                                w.line,
                                [call("some", "b", expr(p, a[start:i]))],
                                [spelling(a[i + 1 :]), "skip None"],
                            )
                if a[:2] == ["try", "{}"] and len(a) > 3 and a[2] == "catch":
                    yield branch(
                        "catch",
                        a[0].line,
                        [call("raises:" + spelling([a[3]]), "b", leaf(first([a[1]])))],
                        [first(a[4:]), "normal exit"],
                    )


def data(kind, site, values, **extra):
    return dict(kind=kind, site=site, values=values, **extra)


def primary(src, row):
    start, end = row["span"]
    header = src[: start - 1]
    offset = sum(len(l) + 1 for l in header.split("\n")[: row["line"] - 1]) + row["column"] - 1
    sig = groups(src[offset : start - 1], row["line"])
    fields = []
    for param in chunks(generic(sig[1].children)):
        for j, t in enumerate(param):
            if t in ("let", "var"):
                name = param[j + 1]
                ty = param[param.index(":") + 1]
                fields.append(["this." + name, leaf("argument." + name, TYPES.get(ty, "v"))])
                break
    return fields


def transfer(p, a):
    if a[-1] in ("++", "--"):
        name = spelling(a[:-1])
        ty = p.env.get(name, "i64")
        if ty == "v":
            ty = "i64"
        return [[name, [a[-1][0], ty, leaf(name, ty), lit(1, ty)]]]
    for op in ("=", "+=", "-="):
        if op not in a:
            continue
        k = a.index(op)
        if k == 0 or a[0] in ("let", "var", "_", "case"):
            return
        if k == 1 and a[0] == "()" and a[k + 1 :] == ["()"]:
            names = list(chunks(a[0].children))
            vals = list(chunks(a[k + 1].children))
            if len(names) == len(vals):
                return [[spelling(n), p.expr(v)] for n, v in zip(names, vals)]
        if op == "=":
            return [[spelling(a[:k]), p.expr(a[k + 1 :])]]
        return [
            [
                spelling(a[:k]),
                p.expr(
                    a[:k] + [Token(op[0], a[k].line)] + a[k + 1 :],
                    p.env.get(spelling(a[:k]), "i64"),
                ),
            ]
        ]


def effects(p, blocks, row):
    for block in blocks:
        stmts = list(statements(block))
        for a in stmts:
            if a[0] == "throw":
                yield data(
                    "throw", a[0].line, [["exception", expr(p, a[1:])]], event=spelling(a[1:2])
                )
        for i, a in enumerate(stmts):
            try:
                stores = transfer(p, a)
            except Unsupported:
                continue
            if stores:
                for nxt in stmts[i + 1 :]:
                    try:
                        more = transfer(p, nxt)
                    except Unsupported:
                        break
                    if not more:
                        break
                    stores += more
                yield data("write", a[0].line, stores)
        for a in reversed(stmts):
            if a[0] == "return":
                a = a[1:]
            if a[:2] == ["let", "_"] and len(a) == 4:
                continue
            if len(a) > 2 and a[-2:] == ["()", "()"]:
                args = [["callee", p.expr(a[:-1])]] + [
                    [f"arg[{j}]", p.expr(b)] for j, b in enumerate(chunks(a[-1].children))
                ]
                yield data("call", a[0].line, args, event="invoke")
            if a[:3] == ["synchronized", "()", "{}"]:
                yield data(
                    "call",
                    a[0].line,
                    [["mutex", p.expr(a[1].children)]],
                    event="synchronized.enter",
                )
            if a[:3] == ["let", "_", "="]:
                a = a[3:]
            if (
                not a
                or a[0]
                in (
                    "var",
                    "let",
                    "get",
                    "set",
                    "if",
                    "match",
                    "for",
                    "while",
                    "try",
                    "func",
                    "case",
                )
                or "=" in a
            ):
                continue
            if a[0] in ("unsafe", "synchronized", "exclave"):
                continue
            if len(a) == 1 and a[0] == "{}":
                continue
            if len(a) == 1 and a[0] == "()" and not a[0].children:
                if len(stmts) == 1:
                    yield data("unit", a[0].line, [])
                continue
            if len(a) == 1 and a[0].startswith('"') and "${" in a[0]:
                items = re.findall(r"\$\{([^{}]+)\}", a[0])
                if items:
                    yield data(
                        "interpolate",
                        a[0].line,
                        [
                            [f"part[{i}]", expr(p, groups(s, a[0].line))]
                            for i, s in enumerate(items)
                        ],
                        template=str(a[0]),
                    )
            if a[:2] == ["quote", "template"]:
                toks = a[1].children
                vals = []
                pairs = delimiters(toks)
                for i, t in enumerate(toks[:-1]):
                    if t != "$":
                        continue
                    if toks[i + 1] == "(":
                        inside = " ".join(toks[i + 2 : pairs[i + 1]])
                        value = p.expr(groups(inside, t.line))
                    else:
                        value = leaf(toks[i + 1])
                    vals.append([f"splice[{i}]", value])
                if vals:
                    yield data("quote", a[0].line, vals, template=spelling(a))
            try:
                x = p.expr(a)
            except Unsupported:
                continue
            if x[0].startswith("v:closure:"):
                continue
            if x[0].startswith("fn:") and "@" in x[0]:
                event = x[0][3:].rsplit("@", 1)[0]
                args = [[f"arg[{i}]", v] for i, v in enumerate(x[2:])]
                yield data("call", a[0].line, args, event=event)
            elif x[0] == "fn:array":
                yield data(
                    "array",
                    a[0].line,
                    [["length", x[2]]] + [[f"item[{i}]", v] for i, v in enumerate(x[3:])],
                )
            else:
                yield data("value", a[0].line, [["result", x]])


def extract(src, row):
    start, end = row["span"]
    body = src[start:end]
    line = src.count("\n", 0, start) + 1
    ts = groups(body, line)
    p = Parser(bindings(row["signature"], row["qualified"], body))
    fields = primary(src, row) if row["kind"] == "primary init" else []
    if "_crashedWorkers" in body:
        p.env["_crashedWorkers"] = "u64"
    if not ts or (ts[:3] == ["let", "_", "="] and len(ts) == 4 and ts[3].isidentifier()):
        return data("fields" if fields else "fallthrough", line, fields)
    law = specialized(row, ts)
    if law:
        return law
    if row["name"] == "toHexLower":
        vals = [[a[1], p.expr(a[3:])] for a in statements(ts) if a[1] in ("high", "low")]
        return data("hex", line, vals)
    blocks = list(scopes(ts))
    for d in decisions(p, blocks):
        if d["kind"] == "if" and "nativeLen=32" in d["actions"]:
            d["abi"] = True
        if row["qualified"].startswith(("Ordering.", "Comparable.")) and d["kind"] == "match":
            d["order"] = row["qualified"]
        return d
    if fields and ts[0] != "super":
        return data("fields", line, fields)
    # Prefer actual callback operations over the enclosing closure value.
    inner = [
        t.children[t.children.index("=>") + 1 :]
        for b in blocks
        for t in b
        if t == "{}" and "=>" in t.children and "case" not in t.children
    ]
    # Only blocks (not argument lists or selectors) have a statement result.
    statement_blocks = [ts] + [
        t.children for b in blocks for t in b if t == "{}" and "=>" not in t.children
    ]
    for d in effects(p, inner + statement_blocks, row):
        if fields:
            d["values"] += fields
        return d
    raise Unsupported("no observation")
