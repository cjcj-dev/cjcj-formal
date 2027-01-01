"""Single-edit AST mutants. Decision edits come first and cover every branch point."""

SWAP = {"&&": "||", "||": "&&", "==": "!=", "!=": "==", "<": "<=", "<=": "<", ">": ">=", ">=": ">", "+": "-", "-": "+", "&": "|", "|": "&"}
MARK = lambda d: ("expr", d, ("call", d, ("var", d, "mutantEffect"), []))
DECISION = ("if", "while", "for", "match", "??", "&&", "||")


def local(e):
    """Edits at one node: (is decision, line, description, replacement)."""
    k, d = e[0], e[1] if len(e) > 1 else None
    ln = d[1] if isinstance(d, tuple) and len(d) == 2 and isinstance(d[1], int) else 0
    if k == "if" or k == "while":
        yield True, ln, f"negate {k} guard", (k, d, ("un", d, "!", e[2]), *e[3:])
    elif k == "for":
        yield True, ln, "skip loop body", (*e[:5], ("block", d, []))
        if e[4]:
            yield True, ln, "drop where filter", (*e[:4], None, e[5])
    elif k == "match":
        for i, (p, g, b) in enumerate(e[3]):
            nb = ("block", b[1], [] if b[2] else [MARK(d)])
            yield True, ln, f"replace match arm {i + 1}", (*e[:3], e[3][:i] + [(p, g, nb)] + e[3][i + 1 :])
    elif k == "bin":
        if e[2] == "??":
            yield True, ln, "always take ?? fallback", e[4]
        elif e[2] in SWAP:
            yield e[2] in ("&&", "||"), ln, f"{e[2]} -> {SWAP[e[2]]}", (k, d, SWAP[e[2]], *e[3:])
    elif k == "block":
        for i, s in enumerate(e[2]):
            if not (s[0] == "let" and s[2] == ("any",) and (not s[4] or s[4][0] == "var")):
                yield False, s[1][1], f"delete statement {i + 1}", (k, d, e[2][:i] + e[2][i + 1 :])
    elif k == "call":
        a = e[3]
        if len(a) > 1 and a[0] != a[1]:
            yield False, ln, "swap arguments", (k, d, e[2], [a[1], a[0], *a[2:]])
        f = e[2]
        if f[0] in ("var", "mem"):
            yield False, ln, "wrong callee", (k, d, (*f[:2], f[2] + "_mut") if f[0] == "var" else (*f[:3], f[3] + "_mut", *f[4:]), a)
    elif k == "num":
        yield False, ln, "literal + 1", (k, d, e[2] + 1, e[3])
    elif k == "var" and e[2] in ("true", "false"):
        yield False, ln, f"{e[2]} flipped", (k, d, "false" if e[2] == "true" else "true")
    elif k == "un" and e[2] == "!":
        yield False, ln, "drop !", e[3]
    elif k == "ret" and e[2]:
        yield False, ln, "return a different value", (k, d, ("var", d, "MutantValue"), *e[3:])
    elif k == "string" and e[2]:
        yield False, ln, "alter literal", (k, d, e[2] + "~")
    elif k == "mem":
        yield False, ln, "wrong member", (*e[:3], e[3] + "_mut", *e[4:])


def edits(e):
    if isinstance(e, tuple) and e and isinstance(e[0], str):
        yield from local(e)
    if isinstance(e, (tuple, list)):
        for i, x in enumerate(e):
            if isinstance(x, (tuple, list)):
                for dec, ln, what, y in edits(x):
                    yield dec, ln, what, type(e)([*e[:i], y, *e[i + 1 :]])


def mutants(fn, name="body"):
    """Decisions first, then remaining edits, then an injected effect."""
    todo = [(dec, ln, what, fn[:i] + [(*u[:3], b)] + fn[i + 1 :]) for i, u in enumerate(fn) for dec, ln, what, b in edits(u[3])]
    yield from (m for m in todo if m[0])
    yield from (m for m in todo if not m[0])
    u = fn[0]
    yield False, u[3][1][1], "inject an effect", [(*u[:3], ("block", u[3][1], [MARK(u[3][1]), *u[3][2]])), *fn[1:]]
