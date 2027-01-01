"""Source slicing, scalar Cangjie expressions, and paired counterexample checks."""

import os, sys, re, json, operator, functools, hashlib
from z3.z3util import get_vars
from pathlib import Path
from z3 import *

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = Path(os.getenv("CJCJ_ROOT", Path(__file__).resolve().parents[3] / "cjcj"))
FORMAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import symbol_coverage as coverage


def require(cond, why):
    if not cond:
        raise ValueError(why)


files = {}


@functools.cache
def read_source(path):
    data = (ROOT / path).read_bytes()
    files[path] = hashlib.sha256(data).hexdigest()
    return data.decode("utf-8")


@functools.cache
def source(path):
    text = read_source(path)
    return text.splitlines(), coverage.extract_symbols(text, native=False)


def norm(s):
    return " ".join(re.sub(r"//[^\n]*|/\*.*?\*/", " ", s, flags=re.S).split())


def grab(pattern, s):
    m = re.search(pattern, s)
    require(m, (pattern, s[:140]))
    return m.group(1) if m.lastindex == 1 else m.groups()


def guards(s):
    for m in re.finditer(r"\b(?:if|while) \(", s):
        level = 1
        for j in range(m.end(), len(s)):
            level += (s[j] == "(") - (s[j] == ")")
            if not level:
                yield s[m.end() : j]
                break


# Opaque leaves are call results, fields, option matches and type tests.
# Only split at top-level operators, respecting Cangjie precedence.
ops = {
    "||": Or,
    "&&": And,
    "==": operator.eq,
    "!=": operator.ne,
    ">=": operator.ge,
    "<=": operator.le,
    ">": operator.gt,
    "<": operator.lt,
    "|": operator.or_,
    "&": operator.and_,
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
}
groups = [("||",), ("&&",), ("==", "!=", ">=", "<=", ">", "<"), ("|",), ("&",), ("+", "-"), ("*",)]


def parse(s):
    s = s.strip()
    if s.startswith("let "):
        return s
    level = 0
    cuts = []
    outer = s.startswith("(")
    for m in re.finditer(r"[()\[\]{}]|&&|\|\|| [<>!=]= | [<>+*|&-] ", s):
        op = m.group().strip()
        if op in ("(", "[", "{"):
            level += 1
        elif op in (")", "]", "}"):
            level -= 1
            if level == 0 and m.end() != len(s):
                outer = False
        elif level == 0:
            cuts.append((op, m.start(), m.end()))
    require(level == 0, s)
    for group in groups:
        for op, i, j in reversed(cuts):
            if op in group:
                return (ops[op], parse(s[:i]), parse(s[j:]))
    if s.startswith("!"):
        return (lambda x: Not(x) if is_bool(x) or isinstance(x, bool) else ~x, parse(s[1:]))
    if outer and s.endswith(")"):
        return parse(s[1:-1])
    if s in ("true", "false"):
        return BoolVal(s == "true")
    if re.fullmatch(r"-?\d+(?:u8|u64|i64)?", s):
        return int(re.match(r"-?\d+", s)[0])
    return s


def expr(s):
    tree = parse(s)

    def evaluate(*values):
        args = iter(values)

        def visit(t):
            if isinstance(t, str):
                return next(args)
            if isinstance(t, tuple):
                return t[0](*[visit(x) for x in t[1:]])
            return t

        try:
            ans = visit(tree)
        except (RuntimeError, StopIteration) as e:
            raise ValueError((s, tree, values)) from e
        require(not list(args), (s, tree, values))
        return ans

    return evaluate


def bv(names, w=64):
    return BitVecs(names, w)


def bits(names):
    return Bools(names)


def bit(x):
    return If(x, 1, 0)


def sub(a, b):
    return (a & b) == a  # subset model of a finite partial order


def same(xs, ys):
    return And(*[x == y for x, y in zip(xs, ys, strict=True)])


def member(x, xs):
    return Or(*[x == a for a in xs])


def pick(xs, i, default):
    for j, x in reversed(list(enumerate(xs))):
        default = If(i == j, x, default)
    return default


solver = Solver()
solver.set(timeout=5000)
records = {}
evidence = []
saved = {}


def replay(formula, values):
    # Verify the exported assignment even if the solver picks another model.
    substitutions = []
    variables = get_vars(formula)
    require(set(values) == {str(x) for x in variables}, "counterexample variables changed")
    for x in variables:
        raw = values[str(x)]
        if is_bool(x):
            require(raw in ("True", "False"), raw)
            value = BoolVal(raw == "True")
        elif is_bv(x):
            value = BitVecVal(int(raw), x.size())
        else:
            value = IntVal(raw)
        substitutions.append((x, value))
    return is_true(simplify(substitute(formula, *substitutions)))


def solve(formula, want):
    solver.push()
    try:
        solver.add(simplify(formula, som=True))
        r = solver.check()
        if r != want:
            raise AssertionError((r, solver.model() if r == sat else solver.reason_unknown(), formula))
        if r == sat:
            m = solver.model()
            require(is_true(m.eval(formula, model_completion=True)), "invalid countermodel")
            return {str(d): str(m.eval(d, model_completion=True)) for d in get_vars(formula)}
    finally:
        solver.pop()


class Site:
    def __init__(self, file, line):
        pkg = "macro" if file.startswith("@") else "ast" if file.startswith("%") else "sema"
        self.path = f"packages/{pkg}/src/{file.lstrip('@%')}.cj"
        lines, rows = source(self.path)
        candidates = [s for s in rows if s["line"] <= line <= s["end_line"] and s["has_body"]]
        require(candidates, (self.path, line))
        self.row = r = min(candidates, key=lambda s: s["end_line"] - s["line"])
        self.body = (
            norm("\n".join(lines[r["line"] - 1 : r["end_line"]]))
            .split("{", 1)[1]
            .rsplit("}", 1)[0]
            .strip()
        )
        self.pattern = lines[r["line"] - 1].strip()[:88]
        self.line = r["line"]
        self.name = r["qualified"]
        found, status = coverage.resolve(
            rows, "func ==(" if self.name.endswith(".==") else self.name, {self.line}
        )
        require(status == "matched" and found == [r], (self.name, self.line, status))

    def guard(self, key):
        matches = [g for g in guards(self.body) if key in g]
        require(matches, (self.name, key))
        return min(matches, key=len)

    def get(self, s):
        require(s in self.body, (self.name, s))
        return self.body[self.body.index(s) : self.body.index(s) + len(s)]

    def test(self, name, desc, fragment, edit, law, raw=False):
        require(name not in records, name)
        before = self.get(fragment)
        old, new = edit
        require(old in before and old != new, (name, edit, before))
        after = before.replace(old, new, 1)

        def build(s):
            return law(s if raw else expr(s))

        try:
            fixed = build(before)
            mutant = build(after)
            require(is_bool(fixed) and is_bool(mutant), name)
            solve(Not(fixed), unsat)
            model = solve(Not(mutant), sat)
            if saved:
                require(replay(Not(mutant), saved[name]["counterexample"]), name)
        except Exception:
            print("FAILED", name, self.name, before, edit, file=sys.stderr)
            raise
        records[name] = dict(
            model=name,
            repo="cjcj",
            file=self.path,
            line=self.line,
            symbol=self.name,
            pattern=self.pattern,
        )
        offset = self.body.index(before) + before.index(old)
        evidence.append(
            dict(
                model=name,
                contract=desc,
                edit=list(edit),
                context=self.body[max(0, offset - 55) : offset + len(old) + 55],
                counterexample=model,
            )
        )
        print(f"[PASS] {name}/fixed: z3 UNSAT ({desc})")
        mutation = f"{old} -> {new}" if new else "remove " + old
        print(f"[PASS] {name}/neg: z3 SAT ({mutation})")

    def check(self, name, desc, key, edit, law):
        self.test(name, desc, self.guard(key), edit, law)

    def block(self, name, desc, edit, law):
        self.test(name, desc, self.body, edit, law, True)
