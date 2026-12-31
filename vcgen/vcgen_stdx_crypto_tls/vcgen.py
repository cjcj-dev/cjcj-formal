"""Local verification conditions. No decisions are taken from the receipts."""

import ast
import re
from dataclasses import dataclass

import z3 as z

from syntax import (
    CMP,
    NEG,
    action,
    expr,
    for_test,
    regions,
    render,
    split,
    statements,
    walk,
    words,
)


@dataclass
class VC:
    domain: list
    bad: object
    mutant: object
    live: list
    summary: str
    change: str


class Checks:
    def __init__(self):
        self.s = z.Solver()
        self.s.set(timeout=5000)

    def check(self, *xs):
        self.s.push()
        try:
            self.s.add(*xs)
            result = self.s.check()
            if result == z.unknown:
                raise RuntimeError(self.s.reason_unknown())
            return result
        finally:
            self.s.pop()

    def prove(self, vc):
        self.s.push()
        try:
            self.s.add(*vc.domain)
            if self.check(vc.bad) != z.unsat:
                return "positive SAT"
            if any(self.check(p) != z.sat for p in vc.live):
                return "infeasible"
            if self.check(vc.mutant) != z.sat:
                return "surviving mutant"
            return "proved"
        finally:
            self.s.pop()


def number(x):
    m = re.fullmatch(r"(-?(?:0[xX][a-fA-F0-9_]+|0[bB][01_]+|[0-9][0-9_]*))(?:[iu](?:8|16|32|64))?", x)
    if m:
        return int(m[1].replace("_", ""), 0 if "x" in x.lower() or "b" in x.lower() else 10)
    if x.startswith(("r'", "b'")) and x.endswith("'"):
        if m := re.fullmatch(r"[rb]'\\u\{(\w+)\}'", x):
            return int(m[1], 16)
        try:
            return ord(ast.literal_eval(x[1:]))
        except (SyntaxError, ValueError, TypeError):
            pass
    if x == "true":
        return 1
    if x == "false":
        return 0


def compare(op, a, b, unsigned=False):
    if op == "==":
        return a == b
    if op == "!=":
        return a != b
    if unsigned:
        return {">": z.UGT, ">=": z.UGE, "<": z.ULT, "<=": z.ULE}[op](a, b)
    if op == "<":
        return a < b
    if op == ">":
        return a > b
    if op == "<=":
        return a <= b
    if op == ">=":
        return a >= b
    raise ValueError(op)


class State:
    """Typed integer parameters. Unknown values are abstract observations,
    with distinct BV names for opaque values and literal equivalence classes."""

    def __init__(self, sig):
        self.types = dict(re.findall(r"(\w+)!?\s*:\s*(U?Int(?:8|16|32|64)|Byte|Rune)\b", sig))
        self.domain = {}
        self.strings = {}
        self.ids = {}

    def sym(self, name):
        return "v" + str(self.ids.setdefault(name, len(self.ids)))

    def sort(self, key):
        t = self.types.get(key, "")
        if key.endswith(".size"):
            return 64, False
        if t == "Byte":
            return 8, True
        if t == "Rune":
            return 32, True
        if t:
            return int(re.search("[0-9]+", t)[0]), t.startswith("U")
        return None

    def value(self, key, bits=64):
        if key.startswith("enum::"):
            return z.BitVecVal(self.strings.setdefault(key, len(self.strings) + 1), bits)
        n = number(key)
        if n is not None:
            return z.BitVecVal(n, bits)
        if (
            key.startswith(('"', "'"))
            and key.endswith(key[0])
            and "${" not in key
            and key.count(key[0]) == 2
        ):
            return z.BitVecVal(self.strings.setdefault(key, len(self.strings) + 1), bits)
        # Recognize simple Int64 index/limit computations, keeping other
        # arithmetic as an observation (e.g. overloaded concatenation).
        if bits == 64 and (m := re.fullmatch(r"([\w.]+)([+-])(\d+)", key)):
            lhs = self.value(m[1])
            return lhs + int(m[3]) if m[2] == "+" else lhs - int(m[3])
        v = z.BitVec(self.sym(("value", key, bits)), bits)
        if key.endswith(".size"):
            self.domain[key] = v >= 0
        return v

    def atom(self, e):
        op, x, *rest = e
        if op in ("tag", "bool"):
            if op == "bool" and x in ("true", "false"):
                return z.BoolVal(x == "true")
            return z.Bool(self.sym((op, x)))
        y = rest[0]
        width, unsigned = self.sort(x) or self.sort(y) or (64, False)
        return compare(op, self.value(x, width), self.value(y, width), unsigned)

    def test(self, e):
        if e[0] == "!":
            return z.Not(self.test(e[1]))
        if e[0] in ("&&", "||"):
            return (z.And if e[0] == "&&" else z.Or)(*[self.test(t) for t in e[1:]])
        return self.atom(e)

    def branch(self, e, yes, no):
        # Compile short-circuit jump instructions in continuation-passing form.
        if e[0] == "!":
            return self.branch(e[1], no, yes)
        if e[0] == "&&":
            for term in reversed(e[1:]):
                yes = self.branch(term, yes, no)
            return yes
        if e[0] == "||":
            for term in reversed(e[1:]):
                no = self.branch(term, yes, no)
            return no
        return z.If(self.atom(e), yes, no)


def normalize(e, neg=False):
    if e[0] == "!":
        return normalize(e[1], not neg)
    if e[0] in ("&&", "||"):
        op = e[0] if not neg else ("||" if e[0] == "&&" else "&&")
        return [op, *[normalize(p, neg) for p in e[1:]]]
    if neg:
        return [NEG[e[0]], *e[1:]] if e[0] in CMP else ["!", e]
    return e


def specification(region):
    # Frozen decision table, expressed as ordered rejection tests.
    kind, line, rules, other = region
    return dict(
        kind=kind,
        line=line,
        reject=[[normalize(test, True), event] for test, event in rules],
        default=other,
    )


def brief(s):
    return " ".join(str(s).split())[:95]


def dispatch(row, region, contract):
    kind, line, rules, other = region
    env = State(row["signature"])
    codes = {}

    def label(s):
        if kind == "predicate":
            return z.BoolVal(s == "return true")
        return z.BitVecVal(codes.setdefault(s, len(codes)), 16)

    def lower(mutate):
        dest = label(other)
        for i in reversed(range(len(rules))):
            t, ev = rules[i]
            dest = (
                env.branch(t, dest, label(ev))
                if mutate and i == 0
                else env.branch(t, label(ev), dest)
            )
        return dest

    fixed = lower(False)
    mutant = lower(True)
    pc = z.Bool("returned") if kind == "predicate" else z.BitVec("next_event", 16)
    # Weakest preconditions for each dispatch result: earlier cases have
    # to fail before the next arm can run. The default has its own clause.
    path = z.BoolVal(True)
    violations = []
    for reject, event in contract["reject"]:
        miss = env.test(reject)
        violations.append(z.And(path, z.Not(miss), pc != label(event)))
        path = z.And(path, miss)
    violations.append(z.And(path, pc != label(contract["default"])))
    wrong = z.Or(*violations)
    guard = env.test(rules[0][0])
    if kind == "coalesce":
        # Selecting the payload on None is a distinct safety error, even if
        # the two successor expressions happen to return equal data.
        wrong = z.Or(wrong, z.And(z.Not(guard), pc == label("take Some payload")))
    return VC(
        list(env.domain.values()),
        z.And(pc == fixed, wrong),
        z.And(pc == mutant, wrong),
        [guard, z.Not(guard)],
        f"L{line} {kind} {len(rules)} guard(s), first action {brief(rules[0][1])}",
        f"L{line} swap first {kind} successors",
    )


def decisions(row, body):
    found = []
    for reg in regions(body):
        k, line, rules, other = reg
        if len(rules) > 400 or rules[0][0] in (["bool", "true"], ["bool", "false"]):
            continue
        if len(set([a for _, a in rules] + [other])) < 2:
            continue
        if any(len(str(g)) > 5500 for g, _ in rules):
            continue
        score = 5 * min(len(rules), 8) + min(6, str(rules[0][0]).count("["))
        score += 3 * any(x in str(rules[0][0]) for x in ("tag", ".size", "==", "!=", "<", ">"))
        score += 3 * rules[0][1].startswith(("return", "throw", "break", "continue"))
        score -= 6 * (k == "for")
        found.append((score, reg))
    work = body
    # The condition of ?. is a tag test. The method invocation is skipped on None.
    for ns in walk(body):
        for st in statements(ns):
            if words(st[1:3]) == ["?", "."] and len(st) == 5 and st[-1].word == "()":
                found.append(
                    (
                        14,
                        (
                            "optional",
                            st[1].line,
                            [(["tag", st[0].word], render(st[3:]))],
                            "skip call",
                        ),
                    )
                )
    if words(work) == ["synchronized", "()", "{}"]:
        work = work[2].parts
    if words(work[:3]) == ["get", "()", "{}"]:
        work = work[2].parts
    stmts = list(statements(work))
    for st in stmts:
        w = words(st)
        if not st:
            continue
        if "??" in w and w.count("??") == 1:
            i = w.index("??")
            left = st[:i]
            if "=" in w[:i]:
                left = st[w.index("=") + 1 : i]
            elif w[0] == "return":
                left = left[1:]
            if left and not set(words(left)) & {"&&", "||", "if", ",", "=>"}:
                found.append(
                    (
                        11,
                        (
                            "coalesce",
                            st[i].line,
                            [(["tag", render(left)], "take Some payload")],
                            action(st[i + 1 :]),
                        ),
                    )
                )
        if w[0] == "return":
            st = st[1:]
        elif st is not stmts[-1]:
            continue
        if st and not set(words(st)) & {
            "=",
            "let",
            "var",
            "if",
            "match",
            "??",
            "for",
            "while",
            "throw",
        }:
            test = expr(st)
            if test[0] in (*CMP, "&&", "||", "!", "tag") and (
                "Bool" in row["signature"] or test[0] in ("&&", "||", "==", "!=", "tag")
                or (test[0] == "!" and test[1][0] in CMP)
            ):
                found.append((15, ("predicate", st[0].line, [(test, "return true")], "return false")))
    return [r for score, r in sorted(found, key=lambda p: -p[0])]


NAME = r"[a-zA-Z_]\w*(?:\.\w+)*"
SIMPLE = r"(?:[0-9]+|" + NAME + r"(?:[+-]\d+)?)"


def accesses(ns):
    for block in walk(ns):
        for i, n in enumerate(block):
            if not i:
                continue
            if n.word == "[]" or (n.word == "getOrThrow" and block[i - 1].word == "." and i >= 2):
                k = i if n.word == "[]" else i - 1
                j = k - 1
                while j >= 2 and block[j - 1].word == "." and re.fullmatch(r"\w+", block[j - 2].word):
                    j -= 2
                a = render(block[j:k])
                if not re.fullmatch(NAME, a) or a in ("return", "in", "case", "else", "let", "var"):
                    continue
                if n.word == "getOrThrow":
                    yield "option", a, None, n.line
                else:
                    idx = render(n.parts)
                    if ".." in idx and idx.count("..") == 1:
                        l, h = idx.split("..")
                        if all(not x or re.fullmatch(SIMPLE, x) for x in (l, h)):
                            yield "slice", a, [l or "0", h or a + ".size"], n.line
                    elif re.fullmatch(SIMPLE, idx):
                        yield "index", a, [idx], n.line


def monotone(block, i, var, arm):
    # A very small induction rule: zero/one initialization, unit increments
    # only. Exclude shadowing and escapes. Normal checked steps preserve
    # nonnegativity. The read is checked separately from the back edge.
    prefix = list(statements(block[:i]))
    init = None
    if not var.isidentifier():
        return None
    for j, stmt in enumerate(prefix):
        if re.fullmatch(r"var " + var + r"(?::Int64)?=[01]", render(stmt)):
            init = (j, int(stmt[-1].word))
    if init is None:
        return None
    rest = [t for st in prefix[init[0] + 1 :] for t in st] + arm
    count = 0
    for ns in walk(rest):
        w = words(ns)
        for j, v in enumerate(w):
            if v != var:
                continue
            if j and w[j - 1] in ("var", "let", "inout", "++", "--"):
                return None
            if j + 1 == len(w):
                continue
            if w[j + 1] in ("=", "--", "+=", "-=", "*=", "/=", "in", "=>"):
                return None
            count += w[j + 1] == "++"
    if count == 1:
        return init[1]


def protected(body):
    for ns in walk(body):
        for i, n in enumerate(ns):
            if n.word not in ("while", "if", "for") or words(ns[i + 1 : i + 3]) != ["()", "{}"]:
                continue
            test = ns[i + 1].parts
            cond = for_test(test) if n.word == "for" else expr(test)
            if not cond:
                continue
            arm = ns[i + 2].parts
            first = next(statements(arm), [])
            paths = [(cond, first)]
            if n.word == "if" and first and first[0].word in ("return", "throw", "break", "continue"):
                tail = ns[i + 3 :]
                if tail and tail[0].word == "else":
                    tail = tail[1].parts if len(tail) > 1 and tail[1].word == "{}" else []
                paths.append((["!", cond], next(statements(tail), [])))
            if n.word != "for":
                for sep in ("||", "&&"):
                    if sep == "&&" and "||" in words(test):
                        continue
                    ps = list(split(test, sep))
                    for j in range(1, len(ps)):
                        prev = [expr(p) if sep == "&&" else ["!", expr(p)] for p in ps[:j]]
                        paths.append((["&&", *prev], ps[j]))
            # A consecutive chain of rejecting guards dominates the next statement.
            if n.word == "if" and first and first[0].word in ("return", "throw", "break", "continue"):
                seen = [["!", cond]]
                for following in statements(ns[i + 3 :]):
                    if (
                        len(following) == 3
                        and words(following) == ["if", "()", "{}"]
                        and following[2].parts
                        and following[2].parts[0].word in ("return", "throw", "break", "continue")
                    ):
                        seen.append(["!", expr(following[1].parts)])
                    else:
                        if len(seen) > 1:
                            paths.append((["&&", *seen], following))
                        break
            for pred, stmt in paths:
                if not stmt or set(words(stmt)) & {"{}", "++", "--"}:
                    continue
                for kind, a, idx, line in accesses(stmt):
                    ref = a + ".size" if idx else a
                    if repr(ref) in str(pred):
                        info = dict(kind=kind, line=line, guard=pred, base=a, indices=idx)
                        if (
                            n.word == "while"
                            and idx
                            and kind == "index"
                            and ["<", idx[0], ref] in ([cond] + cond[1:])
                        ):
                            start = monotone(ns, i, idx[0], arm)
                            if start is not None:
                                info.update(initial=start)
                        yield info


def safety(row, c):
    env = State(row["signature"])
    g = env.test(c["guard"])
    a = c["base"]
    idx = c["indices"]
    k = c["kind"]
    if k == "option":
        unsafe = z.Not(env.atom(["tag", a]))
    else:
        v = env.value(a + ".size")
        lo = env.value(idx[0])
        if k == "slice":
            hi = env.value(idx[1])
            unsafe = z.Or(lo < 0, lo > hi, hi > v)
        else:
            unsafe = z.Or(lo < 0, lo >= v)
    label = a + ("[" + "..".join(idx) + "]" if idx else ".getOrThrow()")
    if "initial" in c:
        # Inductive base and step use the *raw* loop guard. RHS reads in
        # the loop test are likewise preceded by the dominating comparison.
        init = z.BitVecVal(c["initial"], 64)
        pos = z.Or(init < 0, z.And(lo >= 0, g, z.Or(unsafe, lo + 1 < 0)))
        neg = z.And(lo >= 0, z.Not(g), unsafe)
        return VC(
            list(env.domain.values()),
            pos,
            neg,
            [z.And(lo == init, g)],
            f"L{c['line']} cursor invariant and {label} bounds",
            "invert loop test",
        )
    return VC(
        list(env.domain.values()),
        z.And(g, unsafe),
        z.And(z.Not(g), unsafe),
        [g],
        f"L{c['line']} {k} safety {label}",
        "invert reaching guard",
    )


def transfers(row, body):
    """Extract actual field stores, direct return reads and call arguments."""
    if words(body[:3]) == ["get", "()", "{}"]:
        body = body[2].parts
    writes = []
    for st in statements(body):
        w = words(st)
        if "=" not in w:
            break
        j = w.index("=")
        left, right = render(st[:j]), render(st[j + 1 :])
        if not re.fullmatch(NAME, left) or not re.fullmatch(NAME + r"|-?\d+", right):
            break
        if row["kind"] not in ("init", "primary init") and not left.startswith("this."):
            break
        writes.append([left, right])
    if writes:
        yield dict(kind="stores", mapping=writes, line=row["line"])
    ss = list(statements(body))
    if len(ss) != 1:
        return
    ns = ss[0]
    if ns[0].word == "return":
        ns = ns[1:]
    if not ns:
        return
    key = render(ns)
    if re.fullmatch(NAME + r"|-?\d+", key) or (
        len(ns) == 1 and key.startswith('"') and "${" not in key and len(key) < 100
    ):
        if key not in ("return", "break", "continue"):
            yield dict(kind="projection", mapping=[["result", key]], line=ns[0].line)
    if ns[-1].word == "()" and re.fullmatch(NAME, render(ns[:-1])):
        target = render(ns[:-1])
        args = []
        for i, val in enumerate(split(ns[-1].parts, ",")):
            if ":" in words(val):
                val = val[words(val).index(":") + 1 :]
            rhs = render(val)
            if re.fullmatch(NAME + r"|-?\d+", rhs):
                args.append([target + "#" + str(i), rhs])
        if args and len(args) == len(list(split(ns[-1].parts, ","))):
            yield dict(kind="arguments", mapping=args, line=ns[0].line)


def transfer(row, actual, contract):
    env = State(row["signature"])

    # SSA for straight-line assignments. A contract is a projection of
    # the final store onto the specified output slots and entry values.
    def compile_stores(change):
        mem = {}
        equations = []

        def entry(src):
            if src in ("true", "false", "None"):
                return z.BoolVal(src == "true")
            if re.search(r"\b" + re.escape(src) + r"!?\s*:\s*Bool\b", row["signature"]):
                return env.atom(["bool", src])
            return env.value(src, (env.sort(src) or (64, False))[0])

        for i, (dst, src) in enumerate(actual["mapping"]):
            value = mem.get(src, entry(src))
            if change and i == len(actual["mapping"]) - 1:
                value = z.Not(value) if z.is_bool(value) else value ^ 1
            slot = z.Const("store" + str(i), value.sort())
            equations.append(slot == value)
            mem[dst] = slot
        errors = [mem[dst] != entry(src) for dst, src in contract["mapping"]]
        return z.And(*equations, z.Or(*errors))

    pos = compile_stores(False)
    neg = compile_stores(True)
    dst, src = actual["mapping"][-1]
    return VC(
        list(env.domain.values()),
        pos,
        neg,
        [z.And(*pos.children()[:-1])],
        f"{actual['kind']} {len(actual['mapping'])} slots including {dst} <- {brief(src)}",
        f"flip Boolean or low bit of value written to {dst}",
    )
