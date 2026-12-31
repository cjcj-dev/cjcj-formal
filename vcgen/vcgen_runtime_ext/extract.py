"""Lift Cangjie expressions to typed, JSON-serializable operands and effects.

The boundary for a call is its actual arguments and a fresh observation of
its result. We do not assume purity, even for two textually identical calls.
"""

import re
from collections import defaultdict

CMP = {"==": "!=", "!=": "==", ">": "<=", "<=": ">", "<": ">=", ">=": "<"}
LOGIC = {"&&", "||"}
OPS = {"+", "-", "*", "&", "|", "^", ">>", "<<", "/", "%"}
LEAF = {"val", "input", "ref"}
BOOL = "b"


class Unsupported(Exception):
    pass


def scalar(t):
    if t == "Bool":
        return BOOL
    if t == "Byte":
        return "u8"
    if t and (m := re.fullmatch(r"(U?)Int(8|16|32|64)", t)):
        return ("u" if m[1] else "i") + m[2]


def declarations(source, rows):
    types = defaultdict(set)
    values = defaultdict(set)
    for r in rows:
        m = re.search(r"\)\s*:\s*(\w+)\s*$", r["signature"])
        if m:
            types[r["name"] + "()"].add(scalar(m[1]))
    for m in re.finditer(
        r"(?m)^[ \t]*(?:(?:private|public|static|internal)\s+)*(?:let|var|const)\s+(\w+)\s*:\s*(\w+)",
        source,
    ):
        types[m[1]].add(scalar(m[2]))
    # Only unambiguous integer literals declared at file scope.
    for m in re.finditer(
        r"(?m)^(?:public |private |internal )?const\s+(\w+)\s*:\s*(U?Int\d+)\s*=\s*(-?(?:0[xX][\da-fA-F_]+|[\d_]+))(?:[iu]\d+)?[ \t]*(?://.*)?$",
        source,
    ):
        values[m[1]].add(int(m[3].replace("_", ""), 0))
    unique = lambda d: {k: next(iter(v)) for k, v in d.items() if len(v) == 1 and None not in v}
    return unique(types), unique(values)


def name(e):
    k = e[0]
    if k == "var":
        return e[2]
    if k == "gen":
        return name(e[2]) + "<" + ",".join(e[3]) + ">"
    if k == "mem" and not e[4]:
        return name(e[2]) + "." + e[3]
    if k == "idx":
        return name(e[2]) + "[" + name(e[3]) + "]"
    if k == "call":
        return name(e[2]) + "(" + ",".join(map(name, e[3])) + ")"
    if k == "num":
        return str(e[2]) + (scalar(e[3]) or "")
    if k == "inout":
        return "&" + name(e[2])
    if k == "un":
        return e[2] + "(" + name(e[3]) + ")"
    if k == "bin":
        return "(" + name(e[3]) + e[2] + name(e[4]) + ")"
    if k == "block" and len(e[2]) == 1 and e[2][0][0] == "expr":
        return name(e[2][0][2])
    raise Unsupported(k)


def walk(e):
    if isinstance(e, tuple) and len(e) > 1 and isinstance(e[1], tuple):
        yield e
        for x in e[2:]:
            yield from walk(x)
    elif isinstance(e, (tuple, list)):
        for x in e:
            yield from walk(x)


def atom(t, k):
    return ["input", t, k]


def value(t, v):
    return ["val", t, v]


def simple_block(b):
    if b and len(b[2]) == 1 and b[2][0][0] == "expr":
        return b[2][0][2]
    raise Unsupported("complex block")


class Lift:
    def __init__(self, fn, decls, transfer=False):
        self.types, self.constants = decls
        self.params = {n: scalar(t) for n, t in fn[0]}
        self.pointers = {n for n, t in fn[0] if t.startswith("CPointer<")}
        self.locals = dict(self.params)
        self.ret = scalar(fn[1])
        self.env = {}
        self.effects = []
        self.transfer = transfer
        self.serial = 0
        self.stmt = 0
        # Infer scalar sorts for region-local operands without equating a
        # mutable local at a decision to its initial value.
        for e in walk(fn[2]):
            if e[0] == "let" and isinstance(e[2], str) and e[2] != "_":
                self.locals[e[2]] = scalar(e[3]) or self.hint(e[4])

    def hint(self, e):
        if not e:
            return None
        k = e[0]
        if k == "var":
            return (
                BOOL if e[2] in ("true", "false") else self.locals.get(e[2], self.types.get(e[2]))
            )
        if k == "mem":
            return self.types.get(e[3])
        if k == "num":
            return scalar(e[3])
        if k == "un":
            return self.hint(e[3])
        if k == "bin":
            if e[2] in CMP or e[2] in LOGIC:
                return BOOL
            return self.hint(e[3]) or (self.hint(e[4]) if e[2] not in ("<<", ">>") else None)
        if k == "call" and e[2][0] == "var":
            return scalar(e[2][2]) or self.types.get(e[2][2] + "()")
        if k == "block":
            try:
                return self.hint(simple_block(e))
            except Unsupported:
                return None

    def record(self, slot, expr, line, output=True):
        self.effects.append([slot, expr, line, output])
        return ["ref", expr[1], len(self.effects) - 1]

    def lift(self, e, want=None, trace=True):
        k, (_, line) = e[:2]
        t = self.hint(e) or want or "i64"
        if k == "block":
            return self.lift(simple_block(e), want, trace)
        if k == "num":
            return value(t, e[2])
        if k == "var":
            key = e[2]
            if key in ("true", "false"):
                return value(BOOL, key == "true")
            if key in self.env:
                return self.env[key]
            if key in self.constants and key not in self.locals:
                return value(t, self.constants[key])
            if self.transfer and key not in self.params and not key.isupper():
                key += "@" + str(self.stmt)
            return atom(t, key)
        if k in ("mem", "idx", "inout"):
            key = name(e)
            if k != "inout" and self.transfer:
                key += "@" + str(self.stmt)
            return atom(t, key)
        if k == "call":
            target = name(e[2])
            if scalar(target) and len(e[3]) == 1:
                src = self.lift(e[3][0], None, trace)
                if BOOL in (src[1], t):
                    raise Unsupported("bool cast")
                return ["cast", t, src]
            if target.endswith(".isNull") and not e[3] and target[:-7] in self.pointers:
                return ["==", BOOL, atom("u64", name(e[2][2])), value("u64", 0)]
            if e[2][0] == "gen" and target.startswith("CPointer<") and not e[3]:
                return value("u64", 0)
            # Include the full argument syntax for calls used only as
            # guard observations. Give each evaluation a separate sample.
            if not self.transfer or not trace:
                return atom(t, name(e) + "#" + str(e[1][0]))
            args = [self.lift(a) for a in e[3]]
            self.serial += 1
            call = f"{target}#{self.serial}"
            for i, a in enumerate(args):
                self.record(f"{call}.arg{i}", a, line)
            return atom(t, call + ".result")
        if k == "un":
            a = self.lift(e[3], t, trace)
            return ["neg" if e[2] == "-" else "!", a[1], a]
        if k == "bin" and (e[2] in OPS or e[2] in CMP or e[2] in LOGIC):
            op = e[2]
            if op in CMP:
                arg = self.hint(e[3]) or self.hint(e[4]) or "i64"
            else:
                arg = t
            a = self.lift(e[3], arg, trace)
            b = self.lift(e[4], a[1], trace and op not in LOGIC)
            if op in ("<<", ">>") and b[1] != a[1]:
                b = ["cast", a[1], b]
            if a[1] != b[1] or (op in LOGIC and a[1] != BOOL) or (op in OPS and a[1] == BOOL):
                raise Unsupported("mixed " + op)
            if op in ("/", "%") and (b[0] != "val" or not b[2]):
                raise Unsupported("variable divisor")
            return [op, BOOL if op in CMP or op in LOGIC else a[1], a, b]
        if k == "if" and e[4]:
            cond = self.lift(e[2], BOOL, trace)
            if cond[1] != BOOL:
                raise Unsupported("if test")
            a = self.lift(simple_block(e[3]), want, False)
            b = self.lift(simple_block(e[4]), a[1], False)
            if a[1] != b[1]:
                raise Unsupported("if type")
            return ["ite", a[1], cond, a, b]
        raise Unsupported(k)


def statements(block):
    for s in block[2]:
        if s[0] == "expr" and s[2][0] == "block":
            yield from statements(s[2])
        else:
            yield s


def transfer(fn, decls, text):
    """Select a straight-line prefix; project actual writes, arguments and
    explicit returns. A local binding alone cannot earn a proof."""
    env = Lift(fn, decls, True)
    for i, s in enumerate(statements(fn[2])):
        if i >= 18 or len(env.effects) >= 36 or "@ When" in text.get(s[1], ""):
            break
        env.stmt = i
        kind, (_, line) = s[:2]
        prev = len(env.effects)
        try:
            if kind == "let" and isinstance(s[2], str) and s[4]:
                rhs = env.lift(s[4], scalar(s[3]))
                if s[2] != "_":
                    env.env[s[2]] = env.record(s[2], rhs, line, False)
            elif kind == "assign" and s[2][0] in ("var", "mem", "idx"):
                key = name(s[2])
                e = s[4] if s[3] == "=" else ("bin", s[1], s[3][:-1], s[2], s[4])
                rhs = env.lift(e, env.hint(s[2]))
                ref = env.record("write " + key, rhs, line)
                # A field write invalidates the pre-write value of an
                # aggregate. Its field stores stay observable individually.
                root = re.split(r"[.\[]", key, maxsplit=1)[0]
                if root != key:
                    env.env.pop(root, None)
                if key in env.env:
                    env.env[key] = ref
            elif kind == "expr" and s[2][0] == "call":
                env.lift(s[2])
            elif kind == "ret" and s[2]:
                if s[2][0] == "var" and any(
                    dst.startswith(("write " + s[2][2] + ".", "write " + s[2][2] + "["))
                    for dst, _, _, _ in env.effects
                ):
                    break
                rhs = env.lift(s[2], env.ret)
                env.record("return", rhs, line)
                break
            else:
                break
            if "inout" in text.get(s[1], ""):
                break
        except Unsupported:
            del env.effects[prev:]
            break
    if any(out for _, _, _, out in env.effects):
        return env.effects


def dispatches(fn, decls, text):
    env = Lift(fn, decls)

    def action(stmts):
        if not stmts:
            return "join"
        st = stmts[0]
        if st[0] == "expr" and st[2][0] == "block":
            return action(st[2][2])
        phrase = text.get(st[1], "")
        if not phrase and st[0] == "expr" and st[2][0] == "if":
            return "if " + text[st[2][2][1]]
        if not phrase:
            raise Unsupported("successor")
        return phrase.split(" { ", 1)[0] if phrase.startswith(("if ", "while ", "for ")) else phrase

    def chain(cur):
        rules = []
        while True:
            guard = env.lift(cur[2], BOOL)
            if guard[1] != BOOL:
                raise Unsupported("guard")
            then, otherwise = cur[3:5]
            rules.append([guard, action(then[2])])
            if otherwise:
                block = otherwise[2]
                if block and block[0][0] == "expr" and block[0][2][0] == "if":
                    cur = block[0][2]
                    continue
                return rules, action(block)
            tail = tails.get(cur[1], [])
            if then[2] and then[2][0][0] in ("ret", "jump"):
                if tail and tail[0][0] == "expr" and tail[0][2][0] == "if" and len(rules) < 8:
                    cur = tail[0][2]
                    continue
                return rules, action(tail)
            return rules, "join"

    def cases(e):
        subject = env.lift(e[2], "u64")
        rules = []
        for pats, block in e[3]:
            if pats == "any":
                return rules, action(block[2])
            if not pats:
                raise Unsupported("pattern")
            test = None
            for p in pats:
                cond = ["==", BOOL, subject, env.lift(p, subject[1])]
                test = ["||", BOOL, test, cond] if test else cond
            rules.append([test, action(block[2])])
        return rules, "unmatched"

    tails = {}
    for e in walk(fn[2]):
        if e[0] == "block":
            for i, s in enumerate(e[2]):
                if s[0] == "expr" and s[2][0] == "if":
                    tails[s[2][1]] = e[2][i + 1 : i + 2]
    for cur in walk(fn[2]):
        kind, (_, line) = cur[:2]
        try:
            if kind == "match" and cur[2]:
                rules, other = cases(cur)
            elif kind == "if":
                rules, other = chain(cur)
            elif kind in ("while", "dowhile"):
                guard = env.lift(cur[2], BOOL)
                rules, other = [[guard, action(cur[3][2])]], "exit loop"
            else:
                continue
            if (
                not rules
                or rules[0][0][0] == "val"
                or len(set([v for g, v in rules] + [other])) < 2
            ):
                continue
            if any(g[1] != BOOL for g, v in rules):
                continue
            yield dict(kind=kind, line=line, rules=rules, default=other)
        except Unsupported:
            continue
