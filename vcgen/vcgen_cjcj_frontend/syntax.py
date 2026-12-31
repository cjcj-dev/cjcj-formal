"""Small Cangjie parser for expressions and control regions. No compiler execution."""

import re
from typing import NamedTuple

from inventory import delimiters


class Token(NamedTuple):
    op: str
    line: int
    text: str
    kids: tuple = ()
    end: int = 0


def text(ts):
    return "".join(t.text for t in ts)


def index(ts, op):
    return next((i for i, t in enumerate(ts) if t.op == op), -1)


def split(ts, sep):
    a = 0
    for j, t in enumerate(ts):
        if t.op == sep:
            yield ts[a:j]
            a = j + 1
    yield ts[a:]


# Keep string contents (including interpolations) opaque. The engine discards
# literals. Reinsert them for branch comparisons and byte-valued operations.
scanner = re.compile(
    r'''//[^\n]*|/\*|\#+["']|"""|'{3}|[br]?["']|`[^`\n]+`|\w+|\.\.=|\.\.|==|!=|>=|<=|&&|\|\||\?\?|::|=>|<:|<-|<<|>>|\+\+|--|[+\-*/%&|^]=|\S'''
)
comment = re.compile(r"/\*|\*/")


def tokens(s, line):
    w, loc, stops, positions = [], [], [], []
    i = 0
    while m := scanner.search(s, i):
        x = m[0]
        start = m.start()
        line += s.count("\n", i, start)
        i = m.end()
        if x.startswith("//"):
            continue
        if x == "/*":
            depth = 1
            while depth and (q := comment.search(s, i)):
                depth += 1 if q[0] == "/*" else -1
                i = q.end()
            line += s.count("\n", start, i)
            continue
        if x[-1] in ('"', "'") and x[0] != "`":
            end = x[-1] + x[:-1] if x.startswith("#") else x.lstrip("br")
            while i < len(s):
                j = s.find(end, i)
                if j < 0:
                    i = len(s)
                    break
                i = j + len(end)
                if x.startswith("#") or (j - len(s[:j].rstrip("\\"))) % 2 == 0:
                    break
            x = s[start:i]
        w.append(x)
        loc.append(line)
        positions.append(start)
        line += x.count("\n")
        stops.append(line)
    pairs = delimiters(w)

    def build(a, b):
        while a < b:
            word = w[a]
            if word in ("[", "(", "{"):
                z = pairs.get(a, b)
                if z >= b:
                    raise Unsupported("delimiter in literal or template")
                kids = tuple(build(a + 1, z))
                yield Token(word, loc[a], word + text(kids) + w[z], kids, stops[z])
                a = z + 1
            elif word in ("]", ")", "}"):
                raise Unsupported("delimiter")
            else:
                yield Token(word, loc[a], word, (), stops[a])
                a += 1

    return tuple(build(0, len(w)))


class Unsupported(Exception):
    pass


def lines(ts):
    """Split a block at top-level statement boundaries only."""
    a = 0
    for i, t in enumerate(ts):
        if t.op == ";":
            if i > a:
                yield ts[a:i]
            a = i + 1
        elif (
            i > a
            and t.line > ts[i - 1].end
            and t.op not in (".", "||", "&&", "else", "{", "catch", "finally", "|", "??")
            and ts[i - 1].op
            not in (".", "||", "&&", "|", "&", "+", "-", "*", "/", "??", "=", ",", "=>")
        ):
            yield ts[a:i]
            a = i
    if a < len(ts):
        yield ts[a:]


def ungroup(ts):
    while len(ts) == 1 and ts[0].op == "(" and index(ts[0].kids, ",") < 0:
        ts = ts[0].kids
    return ts


# JSON expression IR. Unknown calls, projected fields and nominal values are
# source-named observations at the entry of the local control region.
num = re.compile(r"(0[xX][0-9a-fA-F_]+|0[bB][01_]+|[0-9][0-9_]*)([iu](?:8|16|32|64))?$")
typ = re.compile(r"(U?)Int(8|16|32|64|Native)$")


def number(n, kind=""):
    return ["num", n, kind]


def var(s):
    return ["var", s]


def neg(e):
    return ["!", e]


def expr(ts):
    ts = ungroup(ts)
    if not ts:
        raise Unsupported("empty expression")
    s = text(ts)
    if len(ts) == 1:
        if s in ("true", "false"):
            return ["bool", s == "true"]
        if m := num.fullmatch(s):
            v = m[1].replace("_", "")
            return number(int(v, 0 if v.lower().startswith(("0x", "0b")) else 10), m[2] or "")
        if s.startswith("b'"):
            import ast

            try:
                return number(ast.literal_eval(s)[0], "u8")
            except (SyntaxError, ValueError, IndexError):
                pass
        return var(s)
    ops = [t.op for t in ts]
    # Hide generic argument lists from infix parsing.
    if "<" in ops:
        for i, k in enumerate(ops):
            if k != "<" or not i:
                continue
            depth = 1
            for j in range(i + 1, len(ops)):
                depth += {"<": 1, ">": -1, ">>": -2}.get(ops[j], 0)
                if depth == 0:
                    if j + 1 == len(ops) or ops[j + 1] in ("(", ".", "[", "{"):
                        ops[i : j + 1] = ["type"] * (j - i + 1)
                    break
                if ops[j] in ("&&", "||", "==", "!="):
                    break
    for level in [("??",), ("||",), ("&&",)]:
        for i in range(len(ts) - 1, 0, -1):
            if ops[i] in level:
                return [ops[i], expr(ts[:i]), expr(ts[i + 1 :])]
    if ops[0] == "let" and "<-" in ops:
        i = ops.index("<-")
        rhs = text(ts[i + 1 :])
        if ops[1] in ("Some", "None"):
            p = ["present", rhs]
            return p if ops[1] == "Some" else neg(p)
        return ["test", rhs + " matches " + text(ts[1:i])]
    for level in [
        ("==", "!=", "<", ">", "<=", ">=", "is"),
        ("|",),
        ("^",),
        ("&",),
        ("<<", ">>"),
        ("+", "-"),
        ("*", "/", "%"),
    ]:
        for i in range(len(ts) - 2, 0, -1):
            if ops[i] in level:
                if ops[i] == "is":
                    return ["test", text(ts[:i]) + " is " + text(ts[i + 1 :])]
                return [ops[i], expr(ts[:i]), expr(ts[i + 1 :])]
    if ops[0] in ("!", "-"):
        return ["!" if ops[0] == "!" else "minus", expr(ts[1:])]
    if len(ts) == 2 and ops[1] == "(" and typ.fullmatch(ops[0]):
        return ["cast", ops[0], expr(ts[1].kids)]
    if ops[-3:] in ([".", "isNone", "("], [".", "isSome", "("]):
        p = ["present", text(ts[:-3])]
        return neg(p) if ops[-2] == "isNone" else p
    if ops[-3:] == [".", "isEmpty", "("]:
        return ["==", var(text(ts[:-3]) + ".size"), number(0)]
    if ops[-3:] == [".", "size", "("]:
        return var(text(ts[:-1]))
    if len(ts) >= 2 and ops[-1] == "(" and index(ts[:-1], "{") < 0:
        args = list(split(ts[-1].kids, ","))
        if all(args) and len(args) <= 6 and not any(index(a, "{") >= 0 for a in args):
            return ["call", text(ts[:-1]), *[expr(a[index(a, ":") + 1 :]) for a in args]]
    return var(s)


def spelling(e):
    op = e[0]
    if op == "num":
        return str(e[1]) + e[2]
    if op == "bool":
        return str(e[1]).lower()
    if op in ("var", "test"):
        return e[1]
    if op == "present":
        return e[1] + ".isSome()"
    if op in ("call", "cast"):
        return e[1] + "(" + ",".join(map(spelling, e[2:])) + ")"
    if len(e) == 2:
        return ("-" if op == "minus" else op) + "(" + spelling(e[1]) + ")"
    return "(" + spelling(e[1]) + " " + op + " " + spelling(e[2]) + ")"
