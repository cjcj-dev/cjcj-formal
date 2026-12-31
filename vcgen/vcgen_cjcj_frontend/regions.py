"""Extract local, acyclic control regions and safety obligations from syntax.py."""

import re

from syntax import (
    Unsupported,
    expr,
    index,
    lines,
    neg,
    number,
    spelling,
    split,
    text,
    tokens,
    ungroup,
    var,
)

BRANCH = ("if", "match", "for", "while")
END = ("return", "throw", "continue", "break")
STOP = ["event", "fallthrough"]
SIMPLE = re.compile(r"[\w`]+(?:\.[\w`]+)*$")
TYPES = re.compile(r"\b(\w+)\s*!?\s*:\s*(Bool|U?Int(?:Native|8|16|32|64)|UTF32)\b")


def event(ts):
    if not ts:
        return STOP
    if ts[0].op in END:
        if ts[0].op == "return" and len(ts) == 2 and ts[1].op in ("true", "false"):
            return ["event", ts[1].op]
        return ["event", ts[0].op + " " + text(ts[1:])[:160]]
    return ["event", "enter " + text(ts)[:160]]


def pattern(key, case):
    parts = list(split(case, "|"))
    if len(parts) > 1:
        return ["||", pattern(key, parts[0]), pattern(key, case[len(parts[0]) + 1 :])]
    if not case:
        raise Unsupported("empty case")
    if case[0].op in ("None", "Some"):
        test = ["present", key]
        return test if case[0].op == "Some" else neg(test)
    if len(case) > 1 and case[-1].op == "(":
        return ["test", key + " matches " + text(case)]
    if SIMPLE.fullmatch(text(case)) or len(case) == 1:
        return ["==", var(key), expr(case)]
    return ["test", key + " matches " + text(case)]


def loop_guard(t):
    p = index(t, "in")
    if p < 1:
        raise Unsupported("iterator")
    seq = t[p + 1 :]
    r = index(seq, "..")
    if r > 0 and index(seq, ":") < 0:
        return [
            "&&",
            [">=", var(text(t[:p])), expr(seq[:r])],
            ["<", var(text(t[:p])), expr(seq[r + 1 :])],
        ]
    return ["<", var("$cursor" + str(t[0].line)), var("count(" + text(seq) + ")")]


def tree(stmts, depth=0):
    """Decision tree up to the next non-branch statement or transfer.
    Sequential no-else tests are visited on the false successor. A loop
    records one head dispatch only. Do not traverse a back edge.
    """
    if not stmts:
        return STOP
    st = stmts[0]
    if depth >= 5 or not st:
        return event(st)
    k = next((j for j, t in enumerate(st) if t.op in BRANCH), -1)
    if k < 0 or k + 2 >= len(st) or st[k + 1].op != "(" or st[k + 2].op != "{":
        return event(st)
    flag, cond, body = st[k].op, st[k + 1].kids, st[k + 2].kids

    def arm(kids):
        return tree(list(lines(kids)), depth + 1)

    if flag == "match":
        cases = list(split(body, "case"))[1:]
        if not cases:
            raise Unsupported("match")
        tail = ["event", "other cases"]
        for c in reversed(cases[:8]):
            arrow = index(c, "=>")
            if arrow < 1:
                raise Unsupported("case")
            result = arm(c[arrow + 1 :])
            tail = (
                result
                if text(c[:arrow]) == "_"
                else ["if", pattern(text(cond), c[:arrow]), result, tail]
            )
        return tail
    if flag == "for":
        return ["if", loop_guard(cond), arm(body), ["event", "exhausted"]]
    if flag == "while":
        return ["if", expr(cond), arm(body), ["event", "loop exit"]]
    rest = st[k + 3 :]
    if rest and rest[0].op == "else" and len(rest) > 1:
        other = arm(rest[1].kids) if rest[1].op == "{" else tree([rest[1:]], depth + 1)
    elif k == 0:
        other = tree(stmts[1:], depth + 1)
    else:
        other = STOP
    return ["if", expr(cond), arm(body), other]


def subblocks(ts):
    # Nested declarations are attributed only to their own symbol.
    yield list(lines(ts))
    for st in lines(ts):
        if index(st, "func") >= 0:
            continue
        for g in st:
            if g.op == "{" and index(g.kids, "=>") < 0:
                yield from subblocks(g.kids)


def observations(ts, pc):
    """Short-circuit predecessors and subscripts in a single expression."""
    ts = ungroup(ts)
    for op in ("||", "&&"):
        k = index(ts, op)
        if k > 0:
            yield from observations(ts[:k], pc)
            pre = expr(ts[:k])
            yield from observations(ts[k + 1 :], pc + [pre if op == "&&" else neg(pre)])
            return
    for j, t in enumerate(ts):
        if t.op == "(":
            for group in split(t.kids, ","):
                yield from observations(group, pc)
        if t.op == "[" and t.kids:
            yield from observations(t.kids, pc)
        if t.op == "[" or (t.op == "getOrThrow" and j > 0 and ts[j - 1].op == "."):
            a = b = j - int(t.op == "getOrThrow")
            if not a or not SIMPLE.fullmatch(ts[a - 1].op):
                continue
            a -= 1
            while a >= 2 and ts[a - 1].op == "." and SIMPLE.fullmatch(ts[a - 2].op):
                a -= 2
            key = text(ts[a:b])
            if key in ("return", "in", "case", "else", "throw"):
                continue
            if key and pc and key in str(pc):
                if t.op == "getOrThrow":
                    if any(key in str(x) and "present" in str(x) for x in pc):
                        yield ["option", t.line, pc, ["present", key]]
                elif key + ".size" in str(pc) and t.kids and index(t.kids, ",") < 0:
                    r = index(t.kids, "..")
                    if r < 0:
                        if index(t.kids, "..=") < 0:
                            yield ["bounds", t.line, pc, key, expr(t.kids)]
                    else:
                        lo = expr(t.kids[:r]) if r else number(0)
                        hi = expr(t.kids[r + 1 :]) if r + 1 < len(t.kids) else var(key + ".size")
                        yield ["slice", t.line, pc, key, lo, hi]


def safety(stmts, pc=(), depth=0):
    """Straight-line suffix of guards, in an unchanged observation snapshot.
    Discard facts across calls/writes and joins without a must-exit arm.
    """
    if depth > 5:
        return
    pc = list(pc)
    for st in stmts:
        if not st:
            continue
        if (
            len(st) >= 3
            and st[0].op in ("for", "if", "while")
            and st[1].op == "("
            and st[2].op == "{"
        ):
            h = st[1].kids
            guard = loop_guard(h) if st[0].op == "for" else expr(h)
            if st[0].op != "for":
                yield from observations(h, pc)
            arm = list(lines(st[2].kids))
            yield from safety(arm, pc + [guard], depth + 1)
            if st[0].op == "if":
                if len(st) == 3 and arm and arm[-1][0].op in END:
                    pc.append(neg(guard))
                    pc = pc[-5:]
                    continue
                if len(st) == 5 and st[3].op == "else" and st[4].op == "{":
                    yield from safety(list(lines(st[4].kids)), pc + [neg(guard)], depth + 1)
        elif pc:
            yield from observations(st[1:] if st[0].op == "return" else st, pc)
        pc = []
        if st[0].op in END:
            break


def candidates(r, src):
    a, b = r["span"]
    body = tokens(src[a:b], r["body_line"])
    if not body:
        return
    sig = r["signature"]
    args = dict(TYPES.findall(sig))
    top = list(lines(body))
    if r["kind"] == "prop" and len(body) >= 3 and body[0].op == "get" and body[2].op == "{":
        top = list(lines(body[2].kids))
    if not top:
        return

    def task(kind, line, *data):
        return [kind, line, args, *data]

    if ("[" in src[a:b] or "getOrThrow" in src[a:b]) and r["branches"]:
        for kind, line, *data in safety(top):
            yield task(kind, line, *data)
    for block in subblocks(body):
        for n, st in enumerate(block):
            k = next((j for j, t in enumerate(st) if t.op in BRANCH), -1)
            if k >= 0:
                tr = tree(block[n:])
                if tr[0] == "if":
                    yield task(st[k].op, st[k].line, tr)
            p = index(st, "??")
            if p > 0:
                start = max(index(st, "="), index(st, "return")) + 1
                if start < p:
                    x = text(st[start:p])
                    yield task(
                        "coalesce",
                        st[p].line,
                        ["if", ["present", x], ["event", "unwrap " + x], event(st[p + 1 :])],
                    )
    if r["kind"] in ("init", "primary init") or sig.endswith("Unit"):
        writes = []
        # Model just the field initialization segment after the base call.
        segment = top[1:] if top[0][0].op == "super" else top
        for st in segment:
            k = index(st, "=")
            if k < 1 or not SIMPLE.fullmatch(text(st[:k])) or st[0].op in ("let", "var"):
                break
            if index(st, "{") >= 0 or text(st[:k]) == "_":
                break
            writes.append([text(st[:k]).removeprefix("this."), expr(st[k + 1 :])])
            if len(writes) == 8:
                break
        if writes:
            yield task("stores", segment[0][0].line, writes)
        return
    st = top[-1]
    if st[0].op == "return":
        st = st[1:]
    if not st or any(t.op in ("{", "=", "=>", "throw", "let", "var", ";") for t in st):
        return
    rhs = expr(st)
    if sig.endswith("Bool") and rhs[0] not in ("var", "bool", "call"):
        yield task("predicate", st[0].line, ["if", rhs, ["event", "true"], ["event", "false"]])
    elif rhs[0] == "??":
        x = spelling(rhs[1])
        yield task(
            "coalesce",
            st[0].line,
            ["if", ["present", x], ["event", "unwrap " + x], ["event", spelling(rhs[2])]],
        )
    elif (
        rhs[0] == "var"
        and SIMPLE.fullmatch(rhs[1])
        and len(top) == 1
        and rhs[1] not in ("None", "this")
    ):
        yield task("read", st[0].line, rhs)
    elif rhs[0] == "call" and any(v in spelling(rhs) for v in re.findall(r"(\w+)\s*!?\s*:", sig)):
        yield task("forward", st[0].line, rhs)
    elif rhs[0] in ("+", "-", "&", "|", "^", "*", "/", "%", "<<", ">>", "cast") and re.search(
        r"U?Int(8|16|32|64|Native)$", sig
    ):
        yield task("word", st[0].line, rhs, sig.split(":")[-1].strip())
