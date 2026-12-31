"""Lower the remaining stdx syntax to typed expressions and structured effects."""

import re
from bisect import bisect_left

import cjparse
from inventory import delimiters, lex


def parse(source, row):
    start, brace, end = row["span"]
    lines = [m.start() for m in re.finditer("\n", source)]
    pos = lambda x: bisect_left(lines, x) + 1
    toks = cjparse.lex(source, start)
    parser = cjparse.P(toks, pos)
    _, rt, body = parser.func()
    if (
        parser.i != len(toks)
        or toks[-1][2] != end
        or not any(t[2] == brace and t[1] == "{" for t in toks)
    ):
        raise ValueError("body span")
    return parser.params, rt, body, parser.text


def initializers(source, row):
    """Direct instance fields only. Skip method bodies, arguments and static fields."""
    words, offsets = lex(source)
    pairs = delimiters(words)
    p = bisect_left(offsets, row["span"][0])
    owner = max(i for i in range(p) if words[i] == "{" and pairs[i] > p)
    i = owner + 1
    while i < pairs[owner]:
        if words[i] in ("(", "[", "{"):
            i = pairs[i] + 1
            continue
        if words[i] in ("var", "let") and words[i - 1] != "static":
            line = source[offsets[i] :].split("\n", 1)[0]
            ts = cjparse.lex("{" + line + "\n}", 0)
            parser = cjparse.P(ts, lambda _, off=offsets[i]: source.count("\n", 0, off) + 1)
            (stmt,) = parser.block()[2]
            if stmt[0] != "let" or stmt[4] is None:
                raise ValueError(line)
            yield stmt[2], stmt[3], stmt[4], parser.text
        i += 1


def sort(ty):
    if ty == "Bool":
        return "bool"
    if ty == "Rune":
        return "u32"
    if ty and (m := re.fullmatch(r"(U?)Int(8|16|32|64)", ty)):
        return ("u" if m[1] else "i") + m[2]
    if ty and (ty.startswith(("?", "Option<"))):
        # MSB is presence. Keep the full 64-bit payload even for Int64.
        return "opt65"
    return "ref64"


def val(t, v):
    return ["val", t, v]


def free(t, n):
    return ["in", t, n]


def test(op, x, y):
    return [op, "bool", x, y]


def negate(x):
    return ["!", "bool", x]


def name(e):
    k = e[0]
    if k == "var":
        return e[2]
    if k == "mem" and not e[4]:
        return name(e[2]) + "." + e[3]
    if k == "gen":
        return name(e[2]) + "<" + ",".join(e[3]) + ">"
    if k == "call" and not e[3]:
        return name(e[2]) + "()"
    raise ValueError(e)


def emit(dst, *args):
    return ["event", dst, list(args)]


def branch(cond, yes, no, line):
    if cond[1] != "bool":
        raise ValueError(cond)
    return ["if", cond, yes, no, line]


class Lift:
    """Calls contribute their actual argument trace. Results are fresh inputs.
    Only local, non-aliasing assignments are substituted in later expressions."""

    def __init__(self, text):
        self.text = text
        self.env = {}
        self.seq = []
        self.serial = 0

    def expression(self, e, want=None, observe=True):
        k, (_, line) = e[:2]
        if k == "num":
            return val(sort(e[3]) if e[3] else ("i64" if want == "opt65" else want or "i64"), e[2])
        if k == "string":
            return ["literal", "ref64", e[2]]
        if k == "float":
            return ["literal", "ref64", e[2]]
        if k == "lambda":
            return ["literal", "ref64", self.text[e[1]]]
        if k == "list" and not e[2]:
            return free("ref64", f"emptyList@{line}.{e[1][0]}")
        if k in ("var", "mem"):
            n = name(e)
            if n == "None" or n == "Option<String>.None":
                return val("opt65", 0)
            if n in ("true", "false"):
                return val("bool", n == "true")
            if n in self.env:
                return self.env[n]
            if n in ("READ_CHUNK_SIZE", "SERVER_CONN_SHARD_COUNT", "blockSize"):
                return free("i64", n)
            if n == "UInt32.Max":
                return val("u32", 2**32 - 1)
            if n.endswith(
                (".preheat", ".capacity", ".queueCapacity", ".length", ".size")
            ) or n.startswith("SERVER_COROUTINE_POOL_"):
                want = "i64"
            return free(want or "ref64", n)
        if k == "is":
            return free("bool", name(e[2]) + " is " + e[3])
        if k == "bind" and e[2] == "Some":
            return ["present", "bool", self.expression(e[3])]
        if k == "un" and e[2] == "!":
            return negate(self.expression(e[3], "bool"))
        if k == "un" and e[2] == "-":
            return ["neg", want or "i64", self.expression(e[3], want)]
        if k == "idx" and e[3][0] == "range" and e[3][2] == ".." and not e[3][5]:
            a, b = e[3][3:5]
            self.seq.append(emit("slice " + name(e[2]), self.expression(a), self.expression(b)))
            return free("ref64", "slice@" + str(line))
        if k == "bin":
            op = e[2]
            if op == "*" and e[3][0] == "mem" and name(e[3]).startswith("Duration."):
                # Unit conversion is opaque. Record the scale operand, not a BV duration law.
                return ["duration", "ref64", name(e[3]), self.expression(e[4])]
            if op in ("*", "+", "-", "**"):
                a = self.expression(e[3], want, observe)
                b = self.expression(e[4], a[1], observe)
                if op == "**" and (b[0] != "val" or b[2] > 63):
                    raise ValueError(e)
                return [op, a[1], a, b]
            if op in ("<", ">", "<=", ">=", "!=", "==", "&&", "||"):
                a = self.expression(e[3])
                return test(op, a, self.expression(e[4], a[1]))
        if k == "call":
            target = name(e[2])
            if target == "refEq":
                a, b = e[3]
                return test("==", self.expression(a), self.expression(b))
            if target.endswith(".isNull") and not e[3]:
                return test("==", self.expression(e[2][2]), val("ref64", 0))
            if target.endswith(".isSome") and not e[3]:
                return ["present", "bool", self.expression(e[2][2])]
            if target in ("UInt32", "Int64"):
                return ["cast", sort(target), self.expression(e[3][0])]
            if target == "Some":
                return ["some", "opt65", self.expression(e[3][0])]
            if target == "assert":
                predicate = self.expression(e[3][0])
                self.seq.append(branch(predicate, [], [["exit", "assert-fail"]], line))
                return
            args = []
            labels = []
            for a in e[3]:
                labels.append(a[2] if a[0] == "named" else "")
                args.append(self.expression(a[3] if a[0] == "named" else a, observe=observe))
            self.serial += 1
            call = target + "(" + ",".join(labels) + ")"
            if observe:
                self.seq.append(emit("call " + call, *args))
            return free(
                "i64" if target == "body.read" else want or "ref64", f"{call}#{self.serial}"
            )
        raise ValueError(e)

    def subblock(self, b, dst=None, bindings=None):
        parent, env = self.seq, self.env
        self.seq = []
        self.env = {**env, **(bindings or {})}
        if b:
            for i, stmt in enumerate(b[2]):
                self.statement(stmt, dst if i == len(b[2]) - 1 else None)
        child = self.seq
        self.seq, self.env = parent, env
        return child

    def match(self, e, dst):
        subj = self.expression(e[2]) if e[2] else None
        choices = []
        for (tag, binder), body in e[3]:
            bindings = {}
            if tag == "_":
                cond = None
            elif subj is None:
                cond = self.env[tag]
            elif tag in ("Some", "None"):
                cond = ["present", "bool", subj]
                if tag == "None":
                    cond = negate(cond)
                elif binder:
                    bindings[binder] = ["payload", "i64", subj]
            else:
                # Type/variant alternatives are disjoint. Last exhaustive arm
                # uses the residual of the preceding tags.
                which = free("u8", name(e[2]) + ".tag")
                if subj[0] == "ite":
                    which = ["ite", "u8", subj[2], which, ["tag", "u8", subj[4][2]]]
                cond = test("==", which, ["tag", "u8", tag])
                if binder:
                    bindings[binder] = free("ref64", tag + ".payload")
            choices.append((cond, self.subblock(body, dst, bindings)))
        if choices[-1][0] is not None and {p[0] for p, _ in e[3]} not in (
            {"FirstRow", "Override", "Custom"},
            {"Some", "None"},
        ):
            raise ValueError("match is not exhaustive")
        tail = choices[-1][1]
        for cond, code in reversed(choices[:-1]):
            tail = [branch(cond, code, tail, e[1][1])]
        self.seq.extend(tail)

    def statement(self, s, dst=None):
        kind, (_, line) = s[:2]
        if kind == "let":
            self.env[s[2]] = self.expression(s[4])
            return
        if kind == "ret":
            if s[2]:
                self.seq.append(emit("result", self.expression(s[2])))
            self.seq.append(["exit", "return"])
            return
        if kind == "assign" and s[3] == "=":
            dst = name(s[2])
            e = s[4]
        elif kind == "expr":
            e = s[2]
        else:
            raise ValueError(s)
        if e[0] == "match":
            self.match(e, dst)
        elif e[0] in ("if", "while"):
            cond = self.expression(e[2])
            bind = {}
            if e[2][0] == "bind":
                bind[e[2][4]] = ["payload", "ref64", self.expression(e[2][3])]
            yes = self.subblock(e[3], bindings=bind)
            if e[0] == "while":
                # Observe the first body step up to its back edge.
                yes.append(["exit", "backedge"])
                no = []
            else:
                no = self.subblock(e[4])
            self.seq.append(branch(cond, yes, no, line))
        elif e[0] == "jump" and e[3] == "throw":
            self.expression(e[2])
            self.seq.append(["exit", "throw"])
        elif e[0] == "unit":
            self.seq.append(["exit", "unit"])
        else:
            v = self.expression(e)
            if dst:
                if dst == "request._bodySize" and v[1] != "opt65":
                    v = ["some", "opt65", v]
                self.seq.append(emit("write " + dst, v))
                self.env[dst] = v
            elif e[0] != "call":
                raise ValueError(s)


def program(source, row):
    params, rt, body, text = parse(source, row)
    env = Lift(text)
    if row["kind"] == "init":
        for key, ty, rhs, t in initializers(source, row):
            env.text = t
            t = sort(ty) if ty else None
            v = env.expression(rhs, None if t == "opt65" else t)
            if t == "opt65" and v[1] != "opt65":
                v = ["some", "opt65", v]
            env.seq.append(emit("initialize " + key, v))
        env.text = text
    for key, ty, field, default in params:
        t = sort(ty)
        v = free(t, key)
        if default:
            # Values of opaque default expressions are sampled on the omitted arm.
            d = env.expression(default, t, False)
            if t == "opt65" and d[1] != "opt65":
                d = ["some", "opt65", d]
            if d[1] != t:
                raise ValueError((key, d, t))
            v = ["ite", t, free("bool", "supplied." + key), v, d]
        env.env[key] = v
        if field:
            env.seq.append(emit("capture " + key, v))
    for stmt in body[2]:
        env.statement(stmt)
    if not env.seq or env.seq[-1][0] != "exit":
        if rt not in ("", "Unit"):
            raise ValueError(rt)
        env.seq.append(["exit", "fallthrough"])
    return env.seq
