"""Wave 37 source slices and paired counterexample queries."""

import sys

sys.dont_write_bytecode = True
import re

from pathlib import Path
from functools import lru_cache
import z3 as z
from paired_smt import FORMAL, check_z3, source_root

HERE = Path(__file__).resolve().parent
SUITE = "deep_cjcj_plugin_inc_w37"
ROOT = source_root("cjcj")
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import symbol_coverage as sc

packages = dict(
    c="conditional_compilation",
    i="incremental_compilation",
    a="frontend",
    t="frontend_tool",
    m="macro",
    p="plugin",
    b="basic",
    d="modules",
)
B, V, K = z.Bool, z.BitVec, z.BitVecVal
A, O, N, I = z.And, z.Or, z.Not, z.If


def bits(n, width=64):
    return [V("x" + str(k), width) for k in range(n)]


def flags(n):
    return [B("b" + str(k)) for k in range(n)]


def member(x, items):
    return O(*[x == i for i in items])


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


@lru_cache(None)
def source(rel):
    text = (ROOT / rel).read_text()
    return text.splitlines(), sc.extract_symbols(text, native=False)


def file(tag):
    key, name = tag.split("/")
    return "packages/" + packages[key] + "/src/" + ("plugin/" if key == "p" else "") + name + ".cj"


# Use the coverage engine for declaration boundaries. Preserve literals for wire
# tags and enum tables while stripping comments before matching any expression.
def clean(s):
    s = re.sub(
        r""""(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|//[^\n]*|/\*.*?\*/""",
        lambda m: " " if m[0].startswith("/") else m[0],
        s,
        flags=re.S,
    )
    return " ".join(s.split())


@lru_cache(None)
def get(tag, name):
    path = file(tag)
    lines, rows = source(path)
    symbol, _, line = name.partition("@")
    hits = [
        s
        for s in rows
        if s["has_body"] and symbol in (s["name"], s["qualified"]) and (not line or s["line"] == int(line))
    ]
    require(len(hits) == 1, (tag, name, [(s["qualified"], s["line"]) for s in hits]))
    row = hits[0]
    found, status = sc.resolve(rows, row["qualified"], {row["line"]})
    require(status == "matched" and found == hits, (path, row, status))
    start = row["line"] - 1
    pattern = lines[start][row["column"] - 1 :].strip()[:75]
    raw = "\n".join(lines[start : row["end_line"]])[row["column"] - 1 :]
    body = Body(clean(raw).split("{", 1)[1].rsplit("}", 1)[0].strip())
    return body, dict(repo="cjcj", file=path, line=start + 1, symbol=row["qualified"], pattern=pattern)


def body(tag, name):
    return get(tag, name)[0]


def capture(pattern, s, k=0):
    matches = list(re.finditer(pattern, s))
    require(bool(matches) and -len(matches) <= k < len(matches), (pattern, k, s[:200]))
    return matches[k][1]


class Body(str):
    def arg(self, word="if", k=0):
        starts = list(re.finditer(r"\b" + re.escape(word) + r"\s*\(", self))
        if not starts or k >= len(starts):
            raise ValueError((word, k, self[:180]))
        start = starts[k].end()
        depth = 1
        for m in re.finditer(r""""(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[()]""", self[start:]):
            depth += (m[0] == "(") - (m[0] == ")")
            if not depth:
                return self[start : start + m.start()].strip()
        raise ValueError(self)

    def g(self, i=0):
        return self.arg("if", i)

    def ret(self):
        require("return " in self, self)
        return self.rsplit("return ", 1)[1].strip()

    def need(self, *steps):
        j = 0
        for step in steps:
            j = self.index(step, j) + len(step)
        return self

    def change(self, old, new):
        require(old in self, (old, self[:200]))
        return Body(self.replace(old, new, 1))


def cmp(op, x, y, unsigned=False):
    if op == "==":
        return x == y
    if op == "!=":
        return x != y
    if unsigned:
        return {"<": z.ULT, ">": z.UGT, "<=": z.ULE, ">=": z.UGE}[op](x, y)
    return {"<": lambda: x < y, ">": lambda: x > y, "<=": lambda: x <= y, ">=": lambda: x >= y}[op]()


# Parse boolean combinations, comparisons and arithmetic. Bind calls, casts,
# option destructuring and data fields explicitly. Unknown terms fail closed.
def expr(s, env, unsigned=False):
    s = s.strip()
    if s in env:
        return env[s]
    if s in ("true", "false"):
        return z.BoolVal(s == "true")
    if re.fullmatch(r"(?:0x[\da-fA-F]+|\d+)(?:[ui]\d+)?", s):
        return int(re.sub(r"[ui]\d+$", "", s), 0)
    if re.fullmatch("b'.'", s):
        return ord(s[2])

    def sub(x):
        return expr(x, env, unsigned)

    depth = 0
    splits = []
    for m in re.finditer(r""""[^"]*"|'[^']*'|\(|\)|\[|\]|<-|&&|\|\||==|!=|>=|<=|<<|>>|[<>+*/%&|-]""", s):
        op = m[0]
        if op in ("(", "["):
            depth += 1
        elif op in (")", "]"):
            depth -= 1
        elif not depth and op != "<-" and op[0] not in "'\"":
            splits.append(m)
    for ops in ("||", "&&", "== != < > <= >=", "|", "&", "<< >>", "+ -", "* / %"):
        for m in reversed(splits):
            op = m[0]
            if op not in ops.split():
                continue
            x, y = sub(s[: m.start()]), sub(s[m.end() :])
            if op in ("==", "!=", "<", ">", "<=", ">="):
                return cmp(op, x, y, unsigned)
            return {
                "&&": A,
                "||": O,
                "&": lambda a, b: a & b,
                "|": lambda a, b: a | b,
                "+": lambda a, b: a + b,
                "-": lambda a, b: a - b,
                "*": lambda a, b: a * b,
                "<<": lambda a, b: a << b,
                ">>": z.LShR if unsigned else lambda a, b: a >> b,
                "%": z.URem if unsigned else z.SRem,
                "/": z.UDiv if unsigned else lambda a, b: a / b,
            }[op](x, y)
    if s.startswith("!"):
        return N(sub(s[1:]))
    if s.startswith("(") and s.endswith(")"):
        return sub(s[1:-1])
    raise ValueError(("unbound source term", s, env))


def bind(names, *xs):
    return dict(zip(names.split(";"), xs, strict=True))


manifest = dict(suite=SUITE, repo="cjcj", anchors=[])
ids = set()
solver = z.Solver()
solver.set(timeout=5000)


def solve(bad, expected, model):
    solver.push()
    try:
        solver.add(bad)
        answer = check_z3(solver)
        if answer != expected:
            detail = solver.model() if answer == z.sat else solver.reason_unknown()
            raise RuntimeError(f"{model}: expected {expected}, got {answer} {detail}\n{bad}")
        if answer == z.sat:
            return solver.model()
    finally:
        solver.pop()


def proof(tag, name, model, summary, mutation, violation):
    b, anchor = get(tag, name)
    model = tag[0] + "_" + model
    require(model not in ids, model)
    ids.add(model)
    manifest["anchors"].append(dict(model=model, **anchor))
    old, new = mutation
    try:
        fixed = violation(b)
        mutant = violation(b.change(old, new))
        require(z.is_bool(fixed) and z.is_bool(mutant), (model, "non-symbolic obligation"))
        solve(fixed, z.unsat, model)
        solve(mutant, z.sat, model + "/neg")
    except Exception:
        print("failed at", model, anchor, file=sys.stderr)
        raise
    print(f"[PASS] {model}/fixed: z3 UNSAT ({summary})")
    print(f"[PASS] {model}/neg: z3 SAT ({old} -> {new})")


def group(tag):
    def check(*args):
        proof(tag, *args)

    return check


def changed(expr_text):
    for op, other in [
        ("&&", "||"),
        ("||", "&&"),
        ("!=", "=="),
        ("==", "!="),
        (">=", ">"),
        ("<=", "<"),
        (" > ", " >= "),
        (" < ", " <= "),
    ]:
        if op in expr_text:
            return expr_text, expr_text.replace(op, other, 1)
    return expr_text, expr_text[1:] if expr_text.startswith("!") else "!" + expr_text


# Local path contracts. An integer selects an if guard, 'r' the terminal
# return, a tuple a conjunction of fallthrough conditions for rejecting arms.
def local(tag):
    def law(name, model, sel, env, spec, mut=None, u=False, steps=()):
        def read(b, k):
            if isinstance(k, int):
                return b.g(k)
            if k == "r":
                return b.ret()
            if isinstance(k, str):
                word, _, idx = k.partition(":")
                return b.arg(word, int(idx or "0"))
            return k(b)

        def bad(b):
            b.need(*steps)
            ev = lambda k: expr(read(b, k), env, u)
            actual = A(*[N(ev(k)) for k in sel]) if isinstance(sel, tuple) else ev(sel)
            return actual != spec

        s = read(body(tag, name), sel[0] if isinstance(sel, tuple) else sel)
        law_mut = mut or changed(s)
        proof(tag, name, model, model.replace("_", " "), law_mut, bad)

    return law


def table(s, pattern, keys, values, x, default=-1):
    rows = re.findall(pattern, s)
    require(len(rows) > 0, (pattern, s[:180]))
    out = K(default, 16)
    for k, v in reversed(rows):
        out = I(x == keys.index(k), K(values.index(v), 16), out)
    return out


def dispatch(
    tag,
    name,
    label,
    pattern,
    keys,
    values,
):
    """For all input tags prove the dispatch table agrees with parallel ABI lists."""
    if isinstance(keys, str):
        keys = keys.split()
    if isinstance(values, str):
        values = values.split()
    require(len(keys) == len(values), label)
    universe = list(dict.fromkeys(values))
    rows = re.findall(pattern, body(tag, name))
    first = rows[0][1]
    alt = next(v for v in universe if v != first)
    hit = re.search(pattern, body(tag, name))
    i = hit.start(2) - hit.start()
    replacement = hit[0][:i] + alt + hit[0][i + len(first) :]
    x = V("tag", 16)

    def bad(s):
        val = table(s, pattern, keys, universe, x)
        return O(*[A(x == j, val != universe.index(v)) for j, v in enumerate(values)])

    proof(tag, name, label, label.replace("_", " "), (hit[0], replacement), bad)


def binary(s, a, b, u=False):
    op = capture(r"\s(==|!=|<=|>=|<|>|&&|\|\|)\s", s)
    return A(a, b) if op == "&&" else O(a, b) if op == "||" else cmp(op, a, b, u)


def predicates(tag):
    """Bind opaque calls/fields to independent Boolean input facts."""
    law = local(tag)

    def rule(fn, model, sel, terms, property, mut=None, steps=()):
        vs = flags(len(terms.split(";")))
        law(fn, model, sel, bind(terms, *vs), property(*vs), mut, steps=steps)

    return rule


def absent(*xs):
    return N(O(*xs))


def any_missing(*xs):
    return N(A(*xs))


def fold_guard(b, env, indices):
    return A(*[expr(b.g(i), env) for i in indices])
