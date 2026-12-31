"""Small, fail-closed source frontend and incremental relational VC checker."""

from paired_smt import check_z3
import ast
import operator
import re
from functools import lru_cache

import z3 as z
from z3 import And, Not, Or

from inventory import ROOT, sc

SUITE = "deep_tools_l0_sweep_w37"
anchors = []
hashes = {}
solver = z.Solver()
solver.set(timeout=5000)
results = []
witnesses = {}


def norm(text):
    return " ".join(text.split())


@lru_cache(None)
def read(file):
    path = ROOT / file
    hashes[file] = sc.digest(path)
    code = path.read_text(encoding="utf-8-sig")
    return code.splitlines(), sc.extract_symbols(code, native=path.suffix != ".cj")


class Source:
    def __init__(self, file, name, line=None):
        self.file = file
        lines, syms = read(file)
        rows, reason = sc.resolve(syms, name, {line} if line else set())
        if reason != "matched" or len(rows) != 1 or not rows[0]["has_body"]:
            raise ValueError(
                (
                    file,
                    name,
                    line,
                    reason,
                    [(s["qualified"], s["line"]) for s in syms if s["name"] == name.split(".")[-1]],
                )
            )
        self.row = s = rows[0]
        self.name = s["qualified"]
        self.line = s["line"]
        self.pattern = lines[self.line - 1].strip()[:74]
        self.prefix = "\n".join(lines[: self.line - 1])
        block = "\n".join(lines[self.line - 1 : s["end_line"]])[s["column"] - 1 :]
        tokens, pos = sc.lex(block)
        pairs = sc.delimiters(tokens)
        # Skip parameter defaults (which themselves may contain closures).
        i = pairs[tokens.index("(")] + 1 if s["kind"] != "prop" else 0
        start = tokens.index("{", i)
        end = pairs[start]
        self.header = block[: pos[start]]
        self.raw = block[pos[start] + 1 : pos[end]]
        self.body = norm(self.raw)

    def anchor(self, id):
        return dict(
            model=id,
            repo="cjcj-tools",
            file=self.file,
            line=self.line,
            symbol=self.name,
            pattern=self.pattern,
        )

    def need(self, *parts):
        offset = 0
        for p in parts:
            p = norm(p)
            ix = self.body.find(p, offset)
            if ix < 0:
                raise ValueError((self.name, self.line, p))
            offset = ix + len(p)
        return self

    def find(self, pattern):
        m = re.search(pattern, self.body)
        if not m:
            raise ValueError((self.name, pattern))
        return m

    def expr(self, fragment, env):
        self.need(fragment)
        start = self.body.index(norm(fragment))
        return lower(self.body[start : start + len(norm(fragment))], env)

    def guard(self, fragment, env):
        self.need("(" + fragment + ")")
        return self.expr(fragment, env)

    def check(self, id, pre, actual, mutant, post, summary, mutation):
        # Use a separate post-state symbol for each observable. The same
        # precondition and contract apply to both transition relations.
        if not isinstance(actual, tuple):
            actual, mutant = (actual,), (mutant,)
        assert len(actual) == len(mutant) > 0
        out = [z.Const("out_" + str(i), x.sort()) for i, x in enumerate(actual)]
        bad = Not(post(*out))
        solver.push()
        solver.add(pre)
        if check_z3(solver) != z.sat:
            raise AssertionError(("infeasible", id))
        for variant, want in [(actual, z.unsat), (mutant, z.sat)]:
            solver.push()
            solver.add(*[a == b for a, b in zip(out, variant)], bad)
            got = check_z3(solver)
            if got != want:
                raise AssertionError(
                    (id, want, got, solver.model() if got == z.sat else solver.reason_unknown())
                )
            solver.pop()
        solver.pop()
        anchors.append(self.anchor(id))
        results.append((id, summary, mutation))

    def branch(self, id, guard, pre, post, summary, mutant=None, mutation="reverse branch"):
        self.check(id, pre, guard, Not(guard) if mutant is None else mutant, post, summary, mutation)

    def witness(self, id, *constraints, **fields):
        solver.push()
        solver.add(*constraints)
        if check_z3(solver) != z.sat:
            raise AssertionError(id)
        m = solver.model()
        assert id not in witnesses
        witnesses[id] = {k: str(m.eval(v, model_completion=True)) for k, v in fields.items()}
        solver.pop()


# Cangjie expression subset. Calls, enum cases and field reads are bound
# explicitly by each model. No evaluation of source text as Python code.
OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}


def lower(text, env):
    keys = sorted(env, key=len, reverse=True)
    bindings = {"v" + str(i): env[k] for i, k in enumerate(keys)}
    if keys:
        rx = "|".join(
            (r"(?<!\w)" if k[0].isalnum() else "") + re.escape(k) + (r"(?!\w)" if k[-1].isalnum() else "")
            for k in keys
        )
        text = re.sub(rx, lambda m: "v" + str(keys.index(m[0])), text)
    text = re.sub(r"\b[rb]('(?:\\.|[^'])')", lambda m: str(ord(ast.literal_eval(m[1]))), text)
    text = text.replace("&&", " and ").replace("||", " or ")
    text = re.sub("!(?!=)", " not ", text).strip()

    def parse(t):
        if isinstance(t, ast.Constant) and type(t.value) == int:
            return t.value
        if isinstance(t, ast.Name):
            return bindings[t.id]
        if isinstance(t, ast.BoolOp):
            return (And if isinstance(t.op, ast.And) else Or)(*[parse(a) for a in t.values])
        if isinstance(t, ast.UnaryOp) and isinstance(t.op, ast.Not):
            return Not(parse(t.operand))
        if isinstance(t, ast.UnaryOp) and isinstance(t.op, ast.USub):
            return -parse(t.operand)
        if isinstance(t, ast.BinOp):
            return OPS[type(t.op)](parse(t.left), parse(t.right))
        if isinstance(t, ast.Compare) and len(t.ops) == 1:
            return OPS[type(t.ops[0])](parse(t.left), parse(t.comparators[0]))
        raise ValueError(text)

    return parse(ast.parse(text, mode="eval").body)


def src(file):
    return lambda name, line=None: Source("packages/" + file + ".cj", name, line)


def byte(x):
    return And(x >= 0, x < 256)


def bounded(*xs):
    return And(*[And(x >= 0, x <= 2**63 - 1) for x in xs])
