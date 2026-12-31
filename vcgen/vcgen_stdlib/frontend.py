"""Structural parser for local, single-entry program slices. Reject unhandled syntax."""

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
    r'''//[^\n]*|/\*|\s+|"""[\s\S]*?"""|[rb]?(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|`[^`\n]+`|\w+|\.\.=|\.\.|&&|\|\||\?\?|::|=>|<:|<-|->|==|!=|<=|>=|<<=|>>=|<<|>>|\+\+|--|[-+*/%&|^]=|\S'''
)
BLOCK = re.compile(r"/\*|\*/")
ID = re.compile(r"(?:[^\W\d]\w*|`[^`]+`)\Z")
INT = re.compile(r"(0[xX][0-9a-fA-F_]+|0[bB][01_]+|[0-9][0-9_]*)([iu](?:8|16|32|64|size)|[uUlL]*)\Z")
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


def groups(body, line, native=False):
    raw = []
    i = 0
    while i < len(body):
        m = TOKEN.match(body, i)
        w = m[0]
        j = m.end()
        if w == "/*":
            depth = 1
            while depth and (d := BLOCK.search(body, j)):
                depth += (d[0] == "/*" and not native) - int(d[0] == "*/")
                j = d.end()
            if depth:
                raise Unsupported("comment")
        elif native and w == "#":
            # Do not splice statements across different preprocessor alternatives.
            raise Unsupported("preprocessor")
        elif not (w.isspace() or w.startswith("//")):
            if w.startswith("#"):
                raise Unsupported("raw literal")
            raw.append(Token(w, line))
        line += body.count("\n", i, j)
        i = j
    pairs = delimiters(raw)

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
    return "".join(str(t) if t.children is None else t[0] + spelling(t.children) + t[1] for t in ts)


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
                    if j + 1 == len(ts) or ts[j + 1] in ("()", ".", "{}", "@", ",", ";"):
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


def statements(ts, native=False):
    a = 0
    for i, w in enumerate(ts):
        if w == ";":
            if a < i:
                yield ts[a:i]
            a = i + 1
        elif (
            not native
            and i > a
            and w.line > ts[i - 1].line
            and w not in (".", "else", "catch", "finally", "{}", "&&", "||", "|>")
            and ts[i - 1] not in BINARY | {"=", ".", ",", ":", "=>"}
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
    for typ, ptr, name in re.findall(r"\b(\w+)\s+(\**(?:\s*const\s+)?)\s*(\w+)\s*(?=,|\))", sig):
        if "*" in ptr:
            env[name] = "un"
        elif typ in TYPES:
            env[name] = TYPES[typ]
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
    def __init__(self, env, native=False):
        self.env = env
        self.native = native
        self.occurrence = 0

    def expr(self, ts, want=None, depth=0):
        if depth > 25 or not ts or len(ts) > 100:
            raise Unsupported("expression size")

        def sub(arg, hint=None):
            return self.expr(arg, hint, depth + 1)

        ts = generic(ts) if not self.native else ts
        if len(ts) >= 3 and ts[-2] == "@" and ts[-1] == "local":
            ts = ts[:-2]
        if len(ts) >= 4 and ts[-3:-1] == ["@", "local"] and ts[-1] in ("!", "?"):
            ts = ts[:-3]
        if not ts:
            raise Unsupported("annotation")
        if len(ts) == 2 and ts[0] in ("unsafe", "exclave") and ts[1] == "{}":
            return sub(ts[1].children, want)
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
            if self.native and w == "INT32_MAX":
                return lit(2147483647, "un")
            if w in ("NULL", "nullptr"):
                return lit(0, "un")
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
        if not self.native:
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
                    if op in ("==", "!=") and x[1] == y[1] and self.native:
                        return [op, "b", x, y]
                    return call("operator" + op, "b" if op in REL else want or "v", x, y)
                return [op, "b" if op in REL else x[1], x, y]
        if ts[0] in ("!", "~", "-", "+", "&", "*"):
            op = ts[0]
            x = sub(ts[1:], want if op != "!" or not self.native else None)
            if op == "!" and x[1] == "?" and not self.native and want is None:
                x = adapt(x, "b")
            if op == "+":
                return x
            if op in ("*", "&"):
                return call("unary" + op, want or "v", x)
            if op == "!" and (self.native or x[1] == "b" or want == "b"):
                return ["not", "b", x]
            if x[1] == "v":
                return call("unary" + op, want or "v", x)
            return ["neg" if op == "-" else "~", x[1], x]
        if self.native and ts[0] == "()" and spelling(ts[0].children) in TYPES:
            return ["cast", TYPES[spelling(ts[0].children)], sub(ts[1:])]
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
            if name in TYPES and len(args) == 1 and not self.native:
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

    def guard(self, ts):
        if ts and ts[0] == "let" and "<-" in ts:
            k = ts.index("<-")
            return self.pattern(ts[1:k], self.expr(ts[k + 1 :]))
        return self.expr(ts, "b")

    def pattern(self, ps, x):
        if not ps:
            raise Unsupported("case")
        if ps[0] in ("Some", "None", "Ok", "Err", "Error") and len(ps) <= 2:
            test = call("some" if ps[0] in ("Some", "None") else "ok", "b", x)
            return ["not", "b", test] if ps[0] in ("None", "Err", "Error") else test
        if ps == ["_"]:
            raise Unsupported("default")
        if len(ps) == 1 and (INT.fullmatch(ps[0]) or ps[0] in ("true", "false")):
            y = self.expr(ps, x[1] if known(x) else None)
            x = adapt(x, y[1])
            if x[1] != y[1]:
                raise Unsupported("pattern type")
            return ["==", "b", x, y]
        if len(ps) > 12 or "where" in ps or "|" in ps:
            raise Unsupported("pattern")
        return call("matches:" + spelling(ps), "b", x)


def action(ts):
    """First effect on an outgoing edge. Include the destination, not its address."""
    if not ts:
        return "fallthrough"
    if ts[0] == "{}":
        return action(ts[0].children)
    a = next(statements(ts), [])
    if not a:
        return "fallthrough"
    if a[0] in ("return", "throw", "break", "continue"):
        return a[0] + " " + spelling(a[1:])[:90]
    if "=" in a:
        return "assign " + spelling(a[: a.index("=")])[:70]
    return "enter " + spelling(a)[:72]


def scopes(ts):
    yield ts
    for i, t in enumerate(ts):
        if (
            t != "{}"
            or "=>" in t.children
            or (i and ts[i - 1] == "()" and i > 2 and ts[i - 3] == "func")
        ):
            continue
        yield from scopes(t.children)


def decision(p, ts, j):
    w = ts[j]
    if w == "match":
        arg = ts[j + 1]
        x = p.expr(arg.children) if arg == "()" else None
        block = ts[j + 1 + int(x is not None)]
        if block != "{}":
            raise Unsupported("match body")
        tests, acts = [], []
        parts = list(chunks(block.children, "case"))
        if len(parts) < 3:
            raise Unsupported("match arity")
        for arm in parts[1:]:
            if "=>" not in arm:
                raise Unsupported("arm")
            k = arm.index("=>")
            ps = arm[:k]
            if ps == ["_"] or (
                len(tests) == 1
                and tests[0][0] in ("fn:some", "fn:ok")
                and ps
                and ps[0] in ("None", "Err", "Error")
            ):
                acts.append(action(arm[k + 1 :]))
                break
            tests.append(p.pattern(ps, x) if x is not None else p.guard(ps))
            acts.append(action(arm[k + 1 :]))
            if len(tests) >= 8:
                break
        if len(acts) == len(tests):
            acts.append("unmatched")
        if not tests:
            raise Unsupported("no match test")
        return tests, acts
    if ts[j + 1] != "()":
        raise Unsupported("condition")
    cond = ts[j + 1].children
    if w == "for":
        if p.native:
            parts = list(chunks(cond, ";"))
            if len(parts) != 3:
                raise Unsupported("for")
            cond = parts[1]
            test = p.guard(cond)
        else:
            if "in" not in cond:
                raise Unsupported("iterator")
            it = cond[cond.index("in") + 1 :]
            if "where" in it:
                raise Unsupported("filtered range")
            if ".." in it or "..=" in it:
                sep = ".." if ".." in it else "..="
                k = it.index(sep)
                lo, hi = p.expr(it[:k], "i64"), p.expr(it[k + 1 :], "i64")
                if lo[1] != hi[1] or not known(lo):
                    raise Unsupported("range type")
                test = ["<" if sep == ".." else "<=", "b", lo, hi]
            else:
                test = call("iterator.hasNext", "b", p.expr(it))
        return [test], ["iteration " + action(ts[j + 2 : j + 3]), "exit loop"]
    tests, acts = [], []
    while True:
        g = p.guard(ts[j + 1].children)
        if g[0] in ("#1", "#0"):
            raise Unsupported("constant test")
        tests.append(g)
        if j + 2 >= len(ts):
            raise Unsupported("empty branch")
        br = ts[j + 2]
        if br != "{}":
            if not p.native:
                raise Unsupported("branch body")
            acts.append(action(ts[j + 2 :]))
            acts.append("fallthrough")
            break
        acts.append(action([br]))
        j += 3
        if w == "while":
            acts.append("exit loop")
            break
        if ts[j : j + 1] == ["else"]:
            j += 1
            if ts[j : j + 1] != ["if"] or len(tests) >= 5:
                acts.append(action(ts[j : j + 1]))
                break
        elif not (
            br.children
            and br.children[0] in ("return", "throw", "break", "continue")
            and ts[j : j + 1] == ["if"]
            and len(tests) < 5
        ):
            acts.append(action(ts[j:]))
            break
        if ts[j : j + 2] != ["if", "()"]:
            raise Unsupported("else if")
    return tests, acts


def simple(p, ts, row):
    for block in scopes(ts):
        stmts = list(statements(block, p.native))
        own_get = (
            row["kind"] == "prop"
            and block is not ts
            and any(
                t == "get" and ts[j + 2 : j + 3] == ["{}"] and ts[j + 2].children is block
                for j, t in enumerate(ts)
            )
        )
        for i, a in enumerate(stmts):
            if not a:
                continue
            if a[0] in ("var", "let") or "=>" in a:
                continue
            if "=" in a:
                k = a.index("=")
                dst = spelling(a[:k])
                if k == 0 or not re.fullmatch(r"(?:this\.)?\w+", dst) or k not in (1, 3) or dst == "_":
                    continue
                try:
                    x = p.expr(a[k + 1 :], p.env.get(dst))
                except Unsupported:
                    continue
                stores = [[dst, x]]
                for nxt in stmts[i + 1 : i + 10]:
                    if "=" not in nxt:
                        break
                    k = nxt.index("=")
                    d = spelling(nxt[:k])
                    if (
                        k not in (1, 3)
                        or not re.fullmatch(r"(?:this\.)?\w+", d)
                        or d == "_"
                        or any(key == d for key, _ in stores)
                    ):
                        break
                    try:
                        y = p.expr(nxt[k + 1 :], p.env.get(d))
                    except Unsupported:
                        break
                    stores.append([d, y])
                kind = "init" if "init" in row["kind"] else "write"
                return dict(kind=kind, site=a[0].line, values=stores)
            ret = a[0] == "return"
            throwing = a[0] == "throw"
            expr = a[int(ret or throwing) :]
            if not expr:
                continue
            try:
                val = p.expr(expr)
            except Unsupported:
                continue
            app = val[0].startswith("fn:") and not val[0].startswith(
                ("fn:field:", "fn:operator", "fn:index")
            )
            unit = bool(re.search(r"\)\s*:\s*Unit\b", row["signature"]))
            if throwing or (
                app
                and (unit or (not ret and (p.native or "init" in row["kind"] or i != len(stmts) - 1)))
            ):
                if not app or len(val) < 3:
                    continue
                return dict(
                    kind="throw" if throwing else "call",
                    site=a[0].line,
                    values=[[val[0][3:] + ".arg" + str(k), v] for k, v in enumerate(val[2:])],
                )
            if unit:
                continue
            if not ret and (i != len(stmts) - 1 or p.native or "init" in row["kind"]):
                continue
            if (
                not ret
                and block is not ts
                and not own_get
                and not (len(ts) == 2 and ts[0] in ("exclave", "unsafe"))
            ):
                continue
            kind = "get" if own_get else "return"
            if (
                own_get
                and val[0].startswith("v:")
                and ts[:3] == ["get", "()", "{}"]
                and ts[3:6] == ["set", "()", "{}"]
            ):
                st = ts[5].children
                if len(st) == 3 and st[1] == "=" and ts[4].children == [st[2]] and st[0] == val[0][2:]:
                    return dict(
                        kind="roundtrip",
                        site=a[0].line,
                        values=[[str(st[0]), leaf(st[2], val[1])]],
                        read=val,
                    )
            return dict(kind=kind, site=a[0].line, values=[[kind, val]])
    raise Unsupported("no value slice")


def parse(src, row):
    if "span" not in row:
        raise Unsupported("body span")
    body = src[slice(*row["span"])]
    native = row["kind"] == "native"
    ts = groups(body, src.count("\n", 0, row["span"][0]) + 1, native)
    if not ts:
        raise Unsupported("empty")
    env = bindings(row["signature"], row["qualified"], body)
    for block in scopes(ts):
        for j, w in enumerate(block[:-1]):
            if w not in ("if", "match", "for", "while"):
                continue
            try:
                tests, acts = decision(Parser(env, native), block, j)
            except (Unsupported, IndexError):
                continue
            return dict(kind=str(w), site=w.line, tests=tests, actions=acts)
    return simple(Parser(env, native), ts, row)
