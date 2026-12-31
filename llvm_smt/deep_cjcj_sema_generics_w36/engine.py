"""Source locations, expression lowering and paired verification."""

from paired_smt import FORMAL, source_root, check_z3
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from functools import lru_cache

import z3 as z

HERE = Path(__file__).resolve().parent
SUITE = "deep_cjcj_sema_generics_w36"
ROOT = source_root("cjcj")
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import symbol_coverage as coverage


def path(file):
    pkg = "macro" if file.startswith("Macro") else "sema"
    return f"packages/{pkg}/src/{file}.cj"


@lru_cache(None)
def source(file):
    raw = (ROOT / path(file)).read_text()
    return raw.splitlines(), coverage.extract_symbols(raw, native=False)


@lru_cache(None)
def locate(file, line):
    lines, rows = source(file)
    sym = max(
        (s for s in rows if s["has_body"] and s["line"] <= line <= s["end_line"]), key=lambda s: s["line"]
    )
    matches, status = coverage.resolve(rows, sym["qualified"], {sym["line"]})
    if status != "matched" or matches != [sym]:
        raise ValueError((file, sym, status))
    return sym


def anchor(model, file, line):
    sym = locate(file, line)
    start = sym["line"]
    return dict(
        model=model,
        repo="cjcj",
        file=path(file),
        line=start,
        symbol=sym["qualified"],
        pattern=source(file)[0][start - 1].strip()[:86],
    )


def body(file, line):
    sym = locate(file, line)
    return "\n".join(source(file)[0][sym["line"] - 1 : sym["end_line"]])


def compact(s):
    return " ".join(re.sub(r"//[^\n]*", "", s).split())


def clause(file, line):
    """Extract multiline if/while tests, return values and Boolean initializers."""
    lines, _ = source(file)
    end = locate(file, line)["end_line"]
    text = compact("\n".join(lines[line - 1 : end]))
    test = re.match(r"(?:}\s*else\s+)?(?:if|while)\s*\(", text)
    if test:
        depth = 1
        for i in range(test.end(), len(text)):
            depth += (text[i] == "(") - (text[i] == ")")
            if depth == 0:
                return text[test.end() : i].strip()
    i = line
    expr = lines[i - 1].strip()
    while expr.endswith(("&&", "||", ",", "(", "==", "!=")) and i < end:
        expr += " " + lines[i].strip()
        i += 1
    expr = re.sub(r"^(?:return |(?:let |var )?\w+(?:: Bool)? = |case .*? => )", "", expr)
    return expr.strip().rstrip(";")


# Parse the Boolean fragment, preserving nested calls/casts/subscripts as opaque
# leaves. A lifted let-None test is the negation of Option presence.
def split_top(s, ops):
    depth = 0
    for m in re.finditer(r'"(?:[^"\\]|\\.)*"|[()\[\]{}]|&&|\|\||==|!=|<=|>=| < | > ', s):
        op = m[0]
        if op in ("(", "[", "{"):
            depth += 1
        elif op in (")", "]", "}"):
            depth -= 1
        elif depth == 0 and op.strip() in ops:
            return s[: m.start()].strip(), op.strip(), s[m.end() :].strip()


def tree(s):
    for ops in [("||",), ("&&",), ("==", "!=", "<", ">", "<=", ">=")]:
        parts = split_top(s, ops)
        if parts:
            a, op, b = parts
            if op in ("||", "&&"):
                return (op, tree(a), tree(b))
            return (op, a, b)
    if s.startswith("!"):
        return ("!", tree(s[1:].strip()))
    if s.startswith("(") and s.endswith(")") and balanced(s[1:-1]):
        return tree(s[1:-1].strip())
    if s.startswith("let None <- "):
        return ("!", ("atom", s[12:]))
    if s.startswith("let Some(") and " <- " in s:
        return ("atom", s.split(" <- ", 1)[1])
    return ("atom", s)


def balanced(s):
    depth = 0
    for c in s:
        depth += (c == "(") - (c == ")")
        if depth < 0:
            return False
    return depth == 0


def lower(t, atom, comparison):
    op = t[0]
    if op == "atom":
        if t[1] in ("true", "false"):
            return z.BoolVal(t[1] == "true")
        return atom(t[1])
    if op == "!":
        return z.Not(lower(t[1], atom, comparison))
    if op in ("&&", "||"):
        f = z.And if op == "&&" else z.Or
        return f(lower(t[1], atom, comparison), lower(t[2], atom, comparison))
    return comparison(*t)


def compare(op, a, b):
    return {"==": a == b, "!=": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]


class Slice:
    """One production slice. Mutation is applied before lowering."""

    def __init__(self, file, change=None):
        self.file = file
        self.change = change
        self.hits = 0
        self.used = set()

    def read(self, n, whole=False):
        self.used.add((self.file, n))
        s = compact(body(self.file, n)) if whole else clause(self.file, n)
        if self.change and n == self.change[0]:
            _, old, new = self.change
            if old not in s:
                raise ValueError((self.file, n, old, s))
            s = s.replace(old, new, 1)
            self.hits += 1
        return s

    def guard(self, n, atoms):
        def cmp(op, a, b):
            return compare(op, atoms[a], atoms[b])

        return lower(tree(self.read(n)), atoms.__getitem__, cmp)

    def require(self, n, *fragments):
        s = self.read(n, True)
        for fragment in fragments:
            if fragment not in s:
                raise ValueError((self.file, n, fragment))
        return s


models = {}


def register(name, file, n, summary, change, build):
    if name in models:
        raise ValueError(name)
    models[name] = (file, n, summary, change, build)


def manifest():
    return dict(
        suite=SUITE,
        repo="cjcj",
        anchors=[anchor(name, file, n) for name, (file, n, *_) in models.items()],
    )


def verify():
    if len(models) < 200 or len({(f, c) for f, _, _, c, _ in models.values()}) != len(models):
        raise ValueError("too few models or duplicate source mutations")
    expected = manifest()
    if expected != json.loads((HERE / "anchors.json").read_text()):
        raise ValueError("anchors.json differs from production declarations")
    fingerprints = {}
    results = []
    solver = z.Solver()
    solver.set(timeout=5000)
    for name, (file, n, summary, change, build) in models.items():
        for neg in (False, True):
            src = Slice(file, change if neg else None)
            try:
                violation = build(src)
                if neg and not src.hits:
                    raise ValueError("mutation was not consumed")
                if not any(locate(f, i) == locate(file, n) for f, i in src.used if f == file):
                    raise ValueError("unanchored proof")
                for f, i in src.used:
                    sym = locate(f, i)
                    key = f"{path(f)}:{sym['line']}"
                    if key not in fingerprints:
                        fingerprints[key] = hashlib.sha256(body(f, i).encode()).hexdigest()
                solver.push()
                solver.add(violation)
                answer = check_z3(solver)
                wanted = z.sat if neg else z.unsat
                if answer != wanted:
                    raise ValueError(
                        (answer, solver.model() if answer == z.sat else solver.reason_unknown())
                    )
                if neg:
                    witness = solver.model()
                    if not z.is_true(witness.eval(violation, model_completion=True)):
                        raise ValueError("invalid witness")
                    nline, old, new = change
                    info = f"{file}.cj:{nline} change {old} to {new}"
                else:
                    info = summary
                solver.pop()
                results.append(
                    f"[PASS] {name}/{'neg' if neg else 'fixed'}: z3 {str(answer).upper()} ({info})"
                )
            except Exception:
                print("[FAIL]", name, file, n, change, "neg" if neg else "fixed", file=sys.stderr)
                raise
    return results, fingerprints
