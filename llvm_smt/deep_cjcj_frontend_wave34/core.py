"""Source selection, guarded extraction, and paired counterexample queries."""

import sys
import os
import re
import hashlib
import functools
from pathlib import Path
from z3 import (
    And,
    Or,
    Not,
    If,
    Solver,
    sat,
    unsat,
    is_bool,
    is_true,
    is_false,
)

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SUITE = "deep_cjcj_frontend_wave34"
ROOT = Path(os.environ.get("CJCJ_ROOT", Path(__file__).resolve().parents[3] / "cjcj"))
FORMAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import symbol_coverage as coverage

manifest = dict(suite=SUITE, repo="cjcj", anchors=[])
pins = {}
ids = set()
witnesses = {}


@functools.cache
def source(path):
    s = (ROOT / path).read_text()
    pins[path] = hashlib.sha256(s.encode()).hexdigest()
    return s


@functools.cache
def rows(path):
    return coverage.extract_symbols(source(path), native=False)


def path_for(pkg, file):
    return f"packages/{pkg}/src/{file}.cj"


def squash(s):
    return " ".join(s.split())


class Body(str):
    def require(self, *fragments):
        for fragment in fragments:
            if squash(fragment) not in squash(self):
                raise ValueError((self.anchor, fragment))
        return self

    def nums(self, rx):
        out = re.findall(rx, self)
        if not out:
            raise ValueError((self.anchor, rx))
        return list(map(int, out))

    def num(self, rx):
        (v,) = self.nums(rx)
        return v


def unit(pkg, file):
    path = path_for(pkg, file)

    def select(name, *fragments, line=None):
        matches, why = coverage.resolve(rows(path), name, {line} if line else set())
        if why != "matched" or len(matches) != 1:
            raise ValueError((path, name, why))
        (row,) = matches
        if not row["has_body"]:
            raise ValueError(row)
        i = row["line"]
        lines = source(path).splitlines()[i - 1 : row["end_line"]]
        b = Body("\n".join(lines))
        b.anchor = dict(
            repo="cjcj", file=path, line=i, symbol=row["qualified"], pattern=lines[0].strip()[:80]
        )
        return b.require(*fragments)

    return select


def pick(x, table, default=-1):
    result = default
    for key, value in reversed(list(table.items())):
        result = If(x == key, value, result)
    return result


def one(x, values):
    return Or(*[x == v for v in values])


def within(x, lo, hi):
    return And(x >= lo, x <= hi)


def check(body, key, goal, mutation, pre, law):
    """law(False) and law(True) share all specifications and preconditions."""
    if key in ids:
        raise ValueError(key)
    ids.add(key)
    manifest["anchors"].append(dict(model=key, **body.anchor))
    solver = Solver()
    solver.set(timeout=5000)
    solver.add(pre)
    for mutant, expected, tag, summary in [(False, unsat, "fixed", goal), (True, sat, "neg", mutation)]:
        post = law(mutant)
        if not is_bool(post) or is_true(post) or is_false(post):
            raise ValueError(key)
        solver.push()
        solver.add(Not(post))
        answer = solver.check()
        if answer != expected:
            raise RuntimeError(
                (key, tag, answer, solver.model() if answer == sat else solver.reason_unknown())
            )
        solver.pop()
        print(f"[PASS] {key}/{tag}: z3 {str(answer).upper()} ({summary})")


def finding(key, constraints, **outputs):
    solver = Solver()
    solver.set(timeout=5000)
    solver.add(constraints)
    if solver.check() != sat:
        raise RuntimeError(key)
    model = solver.model()
    witnesses[key] = {k: str(model.eval(v, model_completion=True)) for k, v in outputs.items()}


def condition(text, values, edit=None):
    """Compile a checked subset of Cangjie Boolean expressions, longest atoms first.

    The caller names abstract predicates (including calls) and supplies Z3 terms.
    Only logical connectives and parentheses remain after atom substitution.
    """
    expr = squash(text)
    if edit:
        before, after = edit
        if before not in expr:
            raise ValueError((before, expr))
        expr = expr.replace(before, after, 1)
    tokens = []
    atoms = sorted(values, key=len, reverse=True) + ["&&", "||", "!", "(", ")"]
    while expr:
        for k in atoms:
            if expr.startswith(k):
                tokens.append(k)
                expr = expr[len(k) :].lstrip()
                break
        else:
            raise ValueError(expr)
    tokens.reverse()

    def parse(rank):
        if rank < 2:
            term = parse(rank + 1)
            while tokens and tokens[-1] == ["||", "&&"][rank]:
                tokens.pop()
                term = (Or, And)[rank](term, parse(rank + 1))
            return term
        op = tokens.pop()
        if op == "!":
            return Not(parse(2))
        if op == "(":
            val = parse(0)
            if tokens.pop() != ")":
                raise ValueError(text)
            return val
        return values[op]

    result = parse(0)
    if tokens:
        raise ValueError(tokens)
    return result
