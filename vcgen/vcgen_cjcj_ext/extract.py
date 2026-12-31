"""Lift Cangjie expressions to typed, JSON-serializable operands and effects.

The boundary for a call is its actual arguments and a fresh observation of
its result. We do not assume purity, even for two textually identical calls.
"""

import re
from collections import defaultdict

CMP = {"==": "!=", "!=": "==", ">": "<=", "<=": ">", "<": ">=", ">=": "<"}
LOGIC = {"&&", "||"}
OPS = {"+", "-", "*", "&", "|", "^", ">>", "<<", "/", "%"}
LEAF = {"val", "input", "ref", "lit"}
BOOL = "b"


class Unsupported(Exception):
    pass


def scalar(t):
    if t == "Bool":
        return BOOL
    if t in ("UTF32", "Rune"):
        return "u32"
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
    if k in ("var", "string", "enum"):
        return e[2]
    if k == "named":
        return e[2] + ":" + name(e[3])
    if k in ("tuple", "list"):
        return k + "(" + ",".join(map(name, e[2])) + ")"
    if k in ("is", "as"):
        return "(" + name(e[2]) + " " + k + " " + e[3] + ")"
    if k == "gen":
        return name(e[2]) + "<" + ",".join(e[3]) + ">"
    if k == "mem":
        return name(e[2]) + ("?." if e[4] else ".") + e[3]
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
    if isinstance(e, tuple) and len(e) > 1 and isinstance(e[0], str) and isinstance(e[1], tuple):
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
        self.elements = {}
        for n, t in fn[0]:
            m = re.fullmatch(r"(?:Array|ArrayList)<(\w+)>", t)
            if m:
                self.elements[n] = scalar(m[1])
        self.locals = dict(self.params)
        self.is_string = {n for n, t in fn[0] if t == "String"}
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
        if k == "idx" and e[2][0] == "var" and e[3][0] != "range":
            return self.elements.get(e[2][2])
        if k in ("is", "bind"):
            return BOOL
        if k == "string":
            return "v64"
        if k == "call" and e[2][0] == "mem" and e[2][3] in ("isSome", "isNone", "isNull"):
            return BOOL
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

    def string(self, e):
        if e[0] == "string" or e[0] == "var" and e[2] in self.is_string:
            return True
        if e[0] == "idx" and e[3][0] == "range":
            return self.string(e[2])
        if e[0] == "bin" and e[2] == "+":
            return self.string(e[3]) or self.string(e[4])
        return e[0] == "call" and e[2][0] == "mem" and e[2][3] in ("toString", "ToString")

    def invoke(self, e, t, line):
        fn = e[2]
        base = fn[2] if fn[0] == "gen" else fn
        receiver = None
        if base[0] == "mem":
            if base[4]:
                raise Unsupported("optional call")
            obj = base[2]
            if obj[0] == "var" and obj[2][:1].isupper() and obj[2] not in self.locals:
                target = name(base)
            else:
                receiver = self.lift(obj)
                target = "." + base[3]
            if fn[0] == "gen":
                target += "<" + ",".join(fn[3]) + ">"
        else:
            target = name(fn)
        args = []
        for a in e[3]:
            label = ""
            if a[0] == "named":
                label = ":" + a[2]
                a = a[3]
            args.append((label, self.lift(a)))
        self.serial += 1
        call = f"{target}#{self.serial}"
        if receiver:
            self.record(call + ".self", receiver, line)
        for i, (label, a) in enumerate(args):
            self.record(f"{call}.arg{i}{label}", a, line)
        # A trace may stop abruptly at a call. No purity assumption.
        if target in (".isSome", ".isNone") and not args and receiver:
            tag = atom(BOOL, call + ".present")
            return tag if target == ".isSome" else ["!", BOOL, tag]
        ok = atom(BOOL, call + ".normal")
        if target == ".getOrThrow" and not args and receiver:
            ok = atom(BOOL, call + ".present")
        self.record("continue " + call, ok, line, False)
        return atom(t, call + ".result")

    def lift(self, e, want=None, trace=True):
        k, (_, line) = e[:2]
        t = self.hint(e) or want or "i64"
        if k == "block":
            return self.lift(simple_block(e), want, trace)
        if k == "num":
            if t == BOOL:
                raise Unsupported("number as Bool")
            return value(t, e[2])
        if k == "string":
            if "${" in e[2]:
                return atom("v64", e[2] + "#" + str(e[1][0]))
            return ["lit", "v64", e[2]]
        if k == "is":
            return atom(BOOL, name(e))
        if k == "bind" and e[2] in ("Some", "None"):
            p = atom(BOOL, "present(" + name(e[3]) + ")")
            return p if e[2] == "Some" else ["!", BOOL, p]
        if k == "as":
            return atom(t, name(e) + "#" + str(e[1][0]))
        if k == "locked":
            return self.lift(simple_block(e[2]), want, trace)
        if k in ("tuple", "list") and self.transfer and trace and e[2]:
            items = [self.lift(item) for item in e[2]]
            tag = k + str(e[1][0])
            for i, a in enumerate(items):
                self.record(f"{tag}[{i}]", a, line)
            return atom(t, tag + ".result")
        if k == "var":
            key = e[2]
            if key in ("true", "false"):
                return value(BOOL, key == "true")
            if key == "None":
                return ["lit", "v64", "None"]
            if key in self.env:
                return self.env[key]
            if key in self.constants and key not in self.locals:
                return value(t, self.constants[key])
            if self.transfer and key not in self.params and not key.isupper():
                key += "@" + str(self.stmt)
            return atom(t, key)
        if k == "mem" and e[4]:
            raise Unsupported("optional member")
        if k == "idx" and self.transfer and trace:
            container = self.lift(e[2])
            key = "read" + str(e[1][0])
            if e[3][0] == "range" and e[3][2] == ".." and not e[3][5]:
                lo, hi = self.lift(e[3][3]), self.lift(e[3][4])
                self.record(key + ".base", container, line)
                self.record(key + ".start", lo, line)
                self.record(key + ".stop", hi, line)
            else:
                sub = self.lift(e[3])
                self.record(key + ".base", container, line)
                self.record(key + ".index", sub, line)
            return atom(t, key + ".result")
        if k == "mem" and self.transfer and trace and e[2][0] == "call":
            base = self.lift(e[2])
            key = "field" + str(e[1][0]) + "." + e[3]
            self.record(key + ".base", base, line)
            return atom(t, key + ".result")
        if k in ("mem", "idx", "inout"):
            key = name(e)
            if k != "inout" and self.transfer:
                key += "@" + str(self.stmt)
            return atom(t, key)
        if k == "call":
            target = name(e[2]) if e[2][0] == "var" else ""
            if scalar(target) and len(e[3]) == 1:
                src = self.lift(e[3][0], None, trace)
                if BOOL in (src[1], t):
                    raise Unsupported("bool cast")
                return ["cast", t, src]
            if (
                e[2][0] == "mem"
                and not e[3]
                and e[2][3] in ("isSome", "isNone")
                and not self.transfer
            ):
                p = atom(BOOL, "present(" + name(e[2][2]) + ")")
                return p if e[2][3] == "isSome" else ["!", BOOL, p]
            # Include the full argument syntax for calls used only as
            # guard observations. Give each evaluation a separate sample.
            if not self.transfer or not trace:
                return atom(t, name(e) + "#" + str(e[1][0]))
            return self.invoke(e, t, line)
        if k == "un":
            a = self.lift(e[3], t, trace)
            return ["neg" if e[2] == "-" else "!", a[1], a]
        if k == "bin" and (e[2] in OPS or e[2] in CMP or e[2] in LOGIC):
            op = e[2]
            if op == "+" and self.string(e):
                if self.transfer and trace:
                    a, b = self.lift(e[3]), self.lift(e[4])
                    tag = "concat" + str(e[1][0])
                    self.record(tag + ".left", a, line)
                    self.record(tag + ".right", b, line)
                    return atom("v64", tag + ".result")
                return atom("v64", name(e))
            if op in CMP:
                arg = self.hint(e[3]) or self.hint(e[4]) or "i64"
            else:
                arg = t
            a = self.lift(e[3], arg, trace)
            b = self.lift(e[4], a[1], trace and op not in LOGIC)
            if op in ("<<", ">>") and b[1] != a[1]:
                b = ["cast", a[1], b]
            if "v64" in (a[1], b[1]) and op not in ("==", "!="):
                raise Unsupported("noninteger arithmetic")
            if a[1] == BOOL and op in ("<", ">", "<=", ">="):
                raise Unsupported("boolean comparison")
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


def transfer(fn, decls, text):
    """A straight-line trace ending at the first unsupported statement.
    Never keep the partial effects of a failed expression."""
    env = Lift(fn, decls, True)
    seq = fn[2][2]
    if len(seq) == 1 and seq[0][0] == "expr" and seq[0][2][0] in ("locked", "block"):
        block = seq[0][2]
        seq = (block[2] if block[0] == "locked" else block)[2]
    for i, s in enumerate(seq):
        if i >= 24 or len(env.effects) >= 60 or text.get(s[1], "").startswith("@"):
            break
        env.stmt = i
        prev = len(env.effects)
        kind, (_, line) = s[:2]
        try:
            if kind == "let" and isinstance(s[2], str) and s[4]:
                rhs = env.lift(s[4], scalar(s[3]))
                if s[2] != "_":
                    env.env[s[2]] = env.record(s[2], rhs, line, False)
                    if s[3] == "String" or env.string(s[4]):
                        env.is_string.add(s[2])
            elif kind == "assign" and s[2][0] in ("var", "mem", "idx"):
                key = name(s[2])
                if s[2][0] == "idx":
                    env.record("write index " + key, env.lift(s[2][3]), line)
                rhs = s[4] if s[3] == "=" else ("bin", s[1], s[3][:-1], s[2], s[4])
                ref = env.record("write " + key, env.lift(rhs, env.hint(s[2])), line)
                if key in env.env:
                    env.env[key] = ref
            elif kind in ("expr", "ret") and s[2]:
                e = s[2]
                if e[0] == "jump" and e[3] == "throw":
                    env.record("throw", env.lift(e[2]), line)
                    break
                if kind == "ret" or i == len(seq) - 1 and fn[1] not in ("", "Unit", "Nothing"):
                    env.record("return", env.lift(e, env.ret), line)
                    break
                if e[0] != "call":
                    break
                env.lift(e)
            else:
                break
            if "inout" in text.get(s[1], ""):
                break
        except Unsupported:
            del env.effects[prev:]
            break
    # Discard unused locals and trailing unobserved calls without operands.
    while env.effects and not env.effects[-1][3]:
        env.effects.pop()
    if env.effects:
        return env.effects


def dispatches(fn, decls, text):
    env = Lift(fn, decls)
    nodes = list(walk(fn[2]))
    tails = {}
    for e in nodes:
        if e[0] == "block":
            for i, s in enumerate(e[2]):
                if s[0] == "expr" and s[2][0] == "if":
                    tails[s[2][1]] = e[2][i + 1 : i + 2]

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
            then, otherwise = cur[3:5]
            rules.append([guard, action(then[2])])
            if otherwise:
                block = otherwise[2]
                if block and block[0][0] == "expr" and block[0][2][0] == "if":
                    cur = block[0][2]
                    continue
                return rules, action(block)
            if then[2] and (
                then[2][0][0] == "ret" or then[2][0][0] == "expr" and then[2][0][2][0] == "jump"
            ):
                tail = tails.get(cur[1], [])
                if tail and tail[0][0] == "expr" and tail[0][2][0] == "if" and len(rules) < 8:
                    cur = tail[0][2]
                    continue
                return rules, action(tail)
            return rules, "join"

    def cases(e):
        enum = any(p[0] == "enum" for pats, b in e[3] if pats and pats != "any" for p in pats)
        subject = env.lift(e[2], "v64" if enum else "u32")
        rules = []
        for pats, block in e[3]:
            if pats == "any":
                return rules, action(block[2])
            if not pats:
                raise Unsupported("pattern")
            test = None
            for p in pats:
                lit = ["lit", subject[1], p[2]] if p[0] == "enum" else env.lift(p, subject[1])
                if lit[1] != subject[1]:
                    raise Unsupported("pattern width")
                cond = ["==", BOOL, subject, lit]
                test = ["||", BOOL, test, cond] if test else cond
            rules.append([test, action(block[2])])
        return rules, "unmatched"

    def priority(e):
        return {
            "match": 0,
            "bin": 1 if e[0] == "bin" and e[2] == "??" else 5,
            "for": 2,
            "while": 2,
            "if": 3,
        }.get(e[0], 5)

    for cur in sorted(nodes, key=priority):
        kind, (_, line) = cur[:2]
        try:
            if kind == "match" and cur[2]:
                rules, other = cases(cur)
            elif kind == "if":
                rules, other = chain(cur)
            elif kind in ("while", "dowhile"):
                rules, other = [[env.lift(cur[2], BOOL), action(cur[3][2])]], "exit loop"
            elif kind == "for":
                it = cur[3]
                if it[0] == "range" and not it[5]:
                    t = env.hint(it[3]) or env.hint(it[4]) or "i64"
                    a, b = env.lift(it[3], t), env.lift(it[4], t)
                    if a[1] != b[1]:
                        raise Unsupported("range")
                    guard = ["<=" if it[2] == "..=" else "<", BOOL, a, b]
                    kind = "range-entry"
                elif it[0] != "range":
                    guard = atom(BOOL, "present(next(" + name(it) + "))")
                    kind = "iterator"
                else:
                    continue
                event = action(cur[5][2])
                if cur[4]:
                    # Only test the filter when next() produced a value.
                    rules = [[["!", BOOL, guard], "exit loop"], [env.lift(cur[4], BOOL), event]]
                    other = "advance iterator"
                else:
                    rules, other = [[guard, event]], "exit loop"
            elif kind == "bin" and cur[2] == "??":
                lhs, rhs = cur[3:]
                subject = name(lhs)
                if rhs[0] in ("ret", "jump"):
                    other = ("return" if rhs[0] == "ret" else rhs[3]) + (
                        " " + name(rhs[2]) if rhs[2] else ""
                    )
                else:
                    other = "evaluate " + name(rhs)
                rules = [[atom(BOOL, "present(" + subject + ")"), "use payload of " + subject]]
                kind = "coalesce"
            elif kind == "bin" and cur[2] in LOGIC:
                g = env.lift(cur, BOOL)
                rules, other = [[g, "yield true"]], "yield false"
                kind = "logical"
            else:
                continue
            if not rules or rules[0][0][0] == "val" or any(g[1] != BOOL for g, a in rules):
                continue
            if len({a for g, a in rules} | {other}) < 2:
                continue
            yield dict(kind=kind, line=line, rules=rules, default=other)
        except Unsupported:
            continue


def bounded_access(fn, decls, text):
    """Adjacent assertion and indexed operation, in a stable receiver state.
    Keep a short-circuit prefix if it suffices by itself."""
    env = Lift(fn, decls)
    seq = fn[2][2]
    for s, next_stmt in zip(seq, seq[1:]):
        if s[0] != "expr" or s[2][0] != "call" or s[2][2][0] != "var":
            continue
        if s[2][2][2] not in ("CJC_ASSERT", "CJC_ASSERT_WITH_MSG"):
            continue
        condition = s[2][3][0]
        try:
            target = next(e for e in walk(next_stmt) if e[0] == "idx" and e[2][0] == "var")
            receiver = name(target[2])
            if "@" in text[s[1]] or "@" in text[next_stmt[1]]:
                continue
            if (
                condition[0] == "bin"
                and condition[2] == "&&"
                and any(e[0] == "idx" for e in walk(condition[4]))
            ):
                condition = condition[3]
            size = atom("i64", receiver + ".size")
            if name(condition) == "!(" + receiver + ".isEmpty())":
                guard = ["!=", BOOL, size, value("i64", 0)]
            else:
                guard = env.lift(condition, BOOL)
            index = env.lift(target[3], "i64")
            if guard[1] == BOOL and index[1] == "i64" and receiver + ".size" in str(guard):
                yield dict(
                    kind="bounds",
                    line=s[1][1],
                    access=next_stmt[1][1],
                    guard=guard,
                    size=size,
                    index=index,
                )
        except (StopIteration, Unsupported):
            continue
