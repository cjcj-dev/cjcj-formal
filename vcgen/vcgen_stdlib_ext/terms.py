"""Token tree and typed expressions adapted from Wave 34 vcgen_stdlib/frontend.py."""

import re
from inventory import delimiters


class Unsupported(Exception):
    pass


class Token(str):
    def __reduce__(self):
        return (str, (str(self),))

    def __new__(cls, text, line, children=None):
        obj = super().__new__(cls, text)
        obj.line, obj.children = line, children
        return obj


# Keep literal payloads opaque, including interpolation. Avoid treating quoted
# macro templates, embedded declarations and comments as executable branches.
TOKEN = re.compile(
    r'''\|>|//[^\n]*|/\*|\s+|"""[\s\S]*?"""|[rb]?(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|`[^`\n]+`|\w+|\.\.=|\.\.|&&|\|\||\?\?|::|=>|<:|<-|->|==|!=|<=|>=|<<=|>>=|<<|>>|\+\+|--|[-+*/%&|^]=|\S'''
)
BLOCK = re.compile(r"/\*|\*/")
ID = re.compile(r"(?:[^\W\d]\w*|`[^`]+`)\Z")
INT = re.compile(
    r"(0[xX][0-9a-fA-F_]+|0[bB][01_]+|[0-9][0-9_]*)([iu](?:8|16|32|64|size)|[uUlL]*)\Z"
)
TYPES = {
    "Bool": "b",
    "bool": "b",
    "Byte": "u8",
    "int": "i32",
    "size_t": "un",
    "uintptr_t": "un",
    "ssize_t": "in",
    "ptrdiff_t": "in",
    "Rune": "u32",
}
for n in ("8", "16", "32", "64", "Native"):
    for s in ("i", "u"):
        ty = s + ("n" if n == "Native" else n)
        TYPES[("U" if s == "u" else "") + "Int" + n] = ty
        TYPES[("u" if s == "u" else "") + "int" + n + "_t"] = ty


def groups(body, line):
    raw = []
    i = 0
    while i < len(body):
        m = TOKEN.match(body, i)
        w = m[0]
        j = m.end()
        if w == "#" and (raw_string := re.match(r'(#+)"[\s\S]*?"\1', body[i:])):
            w = raw_string[0]
            j = i + len(w)
        if w == "/*":
            depth = 1
            while depth and (d := BLOCK.search(body, j)):
                depth += (d[0] == "/*") - int(d[0] == "*/")
                j = d.end()
            if depth:
                raise Unsupported("comment")
        elif not (w.isspace() or w.startswith("//")):
            if w == "#":
                raise Unsupported("raw literal")
            raw.append(Token(w, line))
        line += body.count("\n", i, j)
        i = j
    pairs = delimiters(raw)

    if "quote" in raw:
        folded = []
        i = 0
        while i < len(raw):
            if raw[i] == "(" and i and raw[i - 1] == "quote":
                j = pairs[i]
                folded.append(Token("template", raw[i].line, raw[i + 1 : j]))
                i = j + 1
            else:
                folded.append(raw[i])
                i += 1
        raw = folded
        pairs = delimiters(raw)

    # Keep the exact template separately from executable groups.
    def group(a, b):
        out = []
        while a < b:
            w = raw[a]
            if w in ("(", "[", "{"):
                if a not in pairs or pairs[a] >= b:
                    raise Unsupported("delimiter")
                end = pairs[a]
                out.append(Token(w + raw[end], w.line, group(a + 1, end)))
                a = end
            elif w in (")", "]", "}"):
                raise Unsupported("delimiter")
            else:
                out.append(w)
            a += 1
        return out

    return group(0, len(raw))


def spelling(ts):
    return "".join(
        (
            str(t)
            if t.children is None
            else (
                "(" + " ".join(t.children) + ")"
                if t == "template"
                else t[0] + spelling(t.children) + t[1]
            )
        )
        for t in ts
    )


def chunks(ts, sep=","):
    a = 0
    for i, t in enumerate(ts):
        if t == sep:
            yield ts[a:i]
            a = i + 1
    if a < len(ts):
        yield ts[a:]


def generic(ts):
    """Coalesce specialization suffixes, never interpret a comparison as a type list."""
    out = []
    i = 0
    while i < len(ts):
        w = ts[i]
        if w == "<" and out and ID.fullmatch(out[-1]):
            d = 1
            for j in range(i + 1, len(ts)):
                v = ts[j]
                d += {"<": 1, ">": -1, ">>": -2}.get(v, 0)
                if d == 0:
                    if j + 1 == len(ts) or ts[j + 1] in (
                        "()",
                        ".",
                        "{}",
                        "@",
                        ",",
                        ";",
                        "&&",
                        "||",
                    ):
                        out[-1] = Token(out[-1] + spelling(ts[i : j + 1]), w.line)
                        i = j
                    break
                if d < 0 or not (
                    ID.fullmatch(v)
                    or v in ("<", ">", ">>", ",", "?", ".", "$", "()", "->", ":")
                    or v.isdigit()
                ):
                    break
            if ts[i] == "<":
                out.append(w)
        else:
            out.append(w)
        i += 1
    return out


def statements(ts):
    a = 0
    for i, w in enumerate(ts):
        if w == ";":
            if a < i:
                yield ts[a:i]
            a = i + 1
        elif (
            i > a
            and w.line > ts[i - 1].line
            and w not in ("??", ".", "else", "catch", "finally", "{}", "&&", "||", "|>")
            and ts[i - 1] not in BINARY | {"??", "=", ".", ",", ":", "=>"}
        ):
            yield ts[a:i]
            a = i
    if a < len(ts):
        yield ts[a:]


def bindings(sig, qual, body):
    env = {}
    env["this"] = TYPES.get(qual.split(".")[0], "v")
    for name, typ in re.findall(r"(\w+)\s*!?\s*:\s*([\w]+)", sig):
        env[name] = TYPES.get(typ, "v")
    for name, ty in re.findall(r"\b(?:let|var)\s+(\w+)\s*:\s*(\w+)", body):
        if ty in TYPES and name not in env:
            env[name] = TYPES[ty]
    return env


PRECEDENCE = [
    ("||",),
    ("&&",),
    ("|",),
    ("^",),
    ("&",),
    ("==", "!="),
    ("<", ">", "<=", ">="),
    ("<<", ">>"),
    ("+", "-"),
    ("*", "/", "%"),
]
BINARY = set().union(*PRECEDENCE)
REL = {"==", "!=", ">", "<", ">=", "<="}


def leaf(name, ty="v"):
    return ["v:" + name, ty]


def lit(x, ty):
    return ["#" + str(x), ty]


def call(name, ty, *args):
    return ["fn:" + name, ty, *args]


def adapt(x, ty):
    if ty and x[1] == "?":
        if x[0] in ("neg", "~"):
            return [x[0], ty, adapt(x[2], ty)]
        return [x[0], ty, *x[2:]]
    return x


def known(x):
    return x[1] not in ("v", "?")


class Parser:
    def __init__(self, env):
        self.env = env
        self.occurrence = 0

    def expr(self, ts, want=None, depth=0):
        if depth > 25 or not ts or len(ts) > 100:
            raise Unsupported("expression size")

        def sub(arg, hint=None):
            return self.expr(arg, hint, depth + 1)

        ts = generic(ts)
        if len(ts) >= 3 and ts[-2] == "@" and ts[-1] == "local":
            ts = ts[:-2]
        if len(ts) >= 4 and ts[-3:-1] == ["@", "local"] and ts[-1] in ("!", "?"):
            ts = ts[:-3]
        if not ts:
            raise Unsupported("annotation")
        if len(ts) == 2 and ts[0] in ("unsafe", "exclave") and ts[1] == "{}":
            return sub(ts[1].children, want)
        if ts[0] == "inout":
            return sub(ts[1:], want)
        if len(ts) == 1 and ts[0] == "{}":
            return leaf("closure:" + spelling(ts), "v")
        if len(ts) == 2 and ts[0] == "quote" and ts[1] == "template":
            return leaf("tokens:" + spelling(ts), "v")
        if len(ts) > 1 and ts[-1] == "{}":
            if ts[-2] == "()":
                args = list(ts[-2].children)
                if args:
                    args.append(Token(",", ts[-1].line))
                return sub(ts[:-2] + [Token("()", ts[-1].line, args + [ts[-1]])], want)
            return sub(ts[:-1] + [Token("()", ts[-1].line, [ts[-1]])], want)
        if len(ts) == 1 and ts[0] == "[]":
            parts = list(chunks(generic(ts[0].children)))
            return call("array", "v", lit(len(parts), "i64"), *(sub(a) for a in parts))
        if len(ts) == 1 and ts[0] == "()" and not ts[0].children:
            return lit(0, "u8")
        if len(ts) == 1 and ts[0].startswith(('"', "'", "#")):
            value = ts[0]
            if value.startswith("'") and len(value) == 3:
                return lit(ord(value[1]), want or "u32")
            return leaf("literal:" + value, "v")
        if "??" in ts:
            k = ts.index("??")
            a, b = sub(ts[:k]), sub(ts[k + 1 :], want)
            return ["default", b[1], a, b]
        if "|>" in ts:
            k = len(ts) - 1 - ts[::-1].index("|>")
            return call("pipe:" + spelling(ts[k + 1 :]), want or "v", sub(ts[:k]))
        if ".." in ts or "..=" in ts:
            k = ts.index(".." if ".." in ts else "..=")
            return call(
                "range" + ts[k],
                "v",
                sub(ts[:k], "i64") if k else lit(0, "i64"),
                sub(ts[k + 1 :], "i64") if k + 1 < len(ts) else leaf("end", "i64"),
            )
        if len(ts) == 1:
            w = ts[0]
            if w == "()":
                if not w.children:
                    raise Unsupported("unit")
                cs = list(chunks(generic(w.children)))
                if len(cs) == 1:
                    return sub(cs[0], want)
                return call("tuple", "v", *(sub(c) for c in cs))
            if w in ("true", "false"):
                return lit(int(w == "true"), "b")
            if m := INT.fullmatch(w):
                raw, s = m.groups()
                ty = s.replace("size", "n") if s in TYPES.values() or s.endswith("size") else want
                if s and s.lower() in ("u", "ul", "ull", "ll", "l"):
                    ty = ("u" if "u" in s.lower() else "i") + ("64" if "l" in s.lower() else "32")
                try:
                    value = int(raw, 0)
                except ValueError:
                    raise Unsupported("integer")
                return lit(value, ty or "?")
            if w[0] in ('"', "'") or w.startswith(("r'", "b'")):
                if "${" in w or len(w) > 100:
                    raise Unsupported("interpolation")
                if w.startswith(("r'", "b'", "'")) and len(w.split("'")[1]) == 1:
                    return lit(ord(w.split("'")[1]), want or ("u8" if w.startswith("b") else "u32"))
                return leaf("literal:" + w, "v")
            if ID.fullmatch(w) or re.fullmatch(r"\w+<.*>", w):
                if w in (
                    "return",
                    "break",
                    "continue",
                    "throw",
                    "try",
                    "else",
                    "let",
                    "var",
                    "do",
                    "case",
                    "void",
                    "_",
                ):
                    raise Unsupported("keyword")
                return leaf(w, self.env.get(w, want or "?"))
            raise Unsupported("atom")
        prec = PRECEDENCE
        # Mixed bitwise/comparison chains in this subset require parentheses.
        if (
            any(t in REL for t in ts)
            and any(t in ("&", "|", "^") for t in ts)
            and not any(t in ("&&", "||") for t in ts)
        ):
            raise Unsupported("precedence")
        for ops in prec:
            for j in range(len(ts) - 1, 0, -1):
                op = ts[j]
                if op not in ops or ts[j - 1] in BINARY | {"!", "~"}:
                    continue
                if op in ("&&", "||"):
                    return [op, "b", sub(ts[:j], "b"), sub(ts[j + 1 :], "b")]
                hint = None if op in REL else want
                x = sub(ts[:j], hint)
                y = sub(ts[j + 1 :], None if op in ("<<", ">>") else hint)
                ty = next((t[1] for t in (x, y) if known(t)), hint or "i64")
                if (
                    op in REL
                    and x[1] == "?"
                    and y[1] == "?"
                    and not any(t[0].startswith("#") for t in (x, y))
                ):
                    # Unresolved order/equality can be overloaded (including floats).
                    return call("operator" + op, "b", x, y)
                if ty == "b" and op not in ("==", "!=", "&", "|", "^"):
                    ty = "v"
                x = adapt(x, ty)
                y = adapt(y, ty)
                # Unknown overloaded arithmetic and ordered comparisons are
                # abstract functions rather than integer operations on handles.
                if "v" in (x[1], y[1]) or (x[1] != y[1] and op not in ("<<", ">>")):
                    return call("operator" + op, "b" if op in REL else want or "v", x, y)
                return [op, "b" if op in REL else x[1], x, y]
        if "is" in ts or "as" in ts:
            k = ts.index("is" if "is" in ts else "as")
            return call(
                ts[k] + ":" + spelling(ts[k + 1 :]), "b" if ts[k] == "is" else "v", sub(ts[:k])
            )
        if ts[0] in ("!", "~", "-", "+", "&", "*"):
            op = ts[0]
            x = sub(ts[1:], want)
            if op == "!" and x[1] == "?" and want is None:
                x = adapt(x, "b")
            if op == "+":
                return x
            if op in ("*", "&"):
                return call("unary" + op, want or "v", x)
            if op == "!" and (x[1] == "b" or want == "b"):
                return ["not", "b", x]
            if x[1] == "v":
                return call("unary" + op, want or "v", x)
            return ["neg" if op == "-" else "~", x[1], x]
        if ts[-1] in ("()", "[]"):
            if ts[-1] == "[]":
                cs = list(chunks(ts[-1].children))
                if len(cs) != 1:
                    raise Unsupported("index")
                return call("index", want or "?", sub(ts[:-1]), sub(cs[0], "i64"))
            name = ts[-2]
            if not (ID.fullmatch(name) or re.fullmatch(r"\w+<.*>", name)):
                raise Unsupported("callee")
            if name in ("if", "for", "while", "match", "quote", "catch", "sizeof", "switch"):
                raise Unsupported("special")
            args = []
            if len(ts) > 2:
                if ts[-3] not in (".", "->"):
                    raise Unsupported("callee base")
                args.append(sub(ts[:-3]))
                name = "." + name
            for c in chunks(generic(ts[-1].children)):
                if len(c) > 2 and c[1] == ":":
                    name += ":" + c[0]
                    c = c[2:]
                args.append(sub(c))
            if name in ("Float16", "Float32", "Float64"):
                return call(name, "v", *args)
            if name in TYPES and len(args) == 1:
                if args[0][1] == "v":
                    return call("convert:" + name, TYPES[name], *args)
                return ["cast", TYPES[name], args[0]]
            if name in (".isNone", ".isSome", ".isNull") and len(args) == 1:
                if name == ".isNull":
                    return ["==", "b", ["bits", "un", args[0]], lit(0, "un")]
                tag = call("some", "b", *args)
                return ["not", "b", tag] if name == ".isNone" else tag
            self.occurrence += 1
            if name in (".toUIntNative", ".toIntNative"):
                want = "un" if "UInt" in name else "in"
            if name.split(".")[-1] in TYPES:
                want = TYPES[name.split(".")[-1]]
            if name.lstrip(".") in ("suggestInt64", "nextInt64", "suggestUInt64", "nextUInt64"):
                want = "u64" if name.endswith("UInt64") else "i64"
            return call(name + "@" + str(self.occurrence), want or "?", *args)
        if ts[-2] in (".", "->") and (ID.fullmatch(ts[-1]) or ts[-1].isdigit()):
            if len(ts) == 3 and ts[0] in TYPES and ts[-1] in ("Max", "Min"):
                return [ts[-1], TYPES[ts[0]]]
            return call("field:" + ts[-1], want or "?", sub(ts[:-2]))
        raise Unsupported("postfix")
