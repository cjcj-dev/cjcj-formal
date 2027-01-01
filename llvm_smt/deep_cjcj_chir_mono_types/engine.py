"""Read-only CJ frontend and paired VC runner. Each query gets an isolated solver scope."""

from paired_smt import FORMAL, source_root, check_z3
import sys

sys.dont_write_bytecode = True
import os, re, json, hashlib, functools, time
from pathlib import Path
from z3 import *

HERE = Path(__file__).resolve().parent
ROOT = source_root("cjcj")
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import symbol_coverage as coverage

FILES = {}
for pkg, names in dict(
    chir="Enums ArenaCHIRType ArenaTypeQueries ChirTypeArena ArenaIds ArenaMethodIndex translate/ArenaDeclarations translate/TranslatorPattern translate/TranslatorAST translate/ArenaMonoFunctions opt/ArenaVTable opt/ArenaConcreteClass opt/ArenaScalarReplacement opt/ArenaDevirtualization",
    sema="TypeManager TypeCheckGeneric MultiTypeSubstUtils EliminateRecursiveTypes GenericInstantiation/MonoCollector GenericInstantiation/InstantiationPolicy FFI/CFFICheck TypeCheckExpr/InlineAsmExpr",
    codegen="ArenaCGTypeLayouts",
).items():
    for n in names.split():
        FILES[n.split("/")[-1]] = f"packages/{pkg}/src/{n}.cj"
Q, T, M, D, V, G, L, R = (
    "ArenaTypeQueries ChirTypeArena TypeManager ArenaDevirtualization ArenaVTable MonoCollector ArenaCGTypeLayouts EliminateRecursiveTypes".split()
)


def compact(s):
    return re.sub(r"\s+", "", re.sub(r"//[^\n]*|/\*.*?\*/", "", s, flags=re.S))


@functools.cache
def read(path):
    txt = (ROOT / path).read_text()
    return txt.splitlines(), coverage.extract_symbols(txt, native=False)


pins = {}


class Body:
    def __init__(self, file, name, selector):
        self.path = FILES[file]
        lines, rows = read(self.path)
        matches = [
            r
            for r in rows
            if r["has_body"] and name in (r["qualified"], r["name"]) and selector in r["signature"]
        ]
        if len(matches) != 1:
            raise ValueError((file, name, selector, [(r["qualified"], r["signature"]) for r in matches]))
        (r,) = matches
        self.symbol, self.line = r["qualified"], r["line"]
        assert coverage.resolve(rows, self.symbol, {self.line}) == ([r], "matched")
        self.pattern = lines[self.line - 1].strip()[:84]
        raw = "\n".join(lines[self.line - 1 : r["end_line"]])
        self.s = compact(raw).split("{", 1)[1].rsplit("}", 1)[0]
        pins[f"{self.path}:{self.line}:{self.symbol}"] = hashlib.sha256(raw.encode()).hexdigest()

    def need(self, *parts):
        for part in parts:
            if compact(part) not in self.s:
                raise ValueError((self.symbol, self.line, part, self.s[:450]))
        return self

    def take(self, rx):
        m = re.search(rx, self.s)
        if not m:
            raise ValueError((self.symbol, rx, self.s[:400]))
        return m[1]

    def num(self, rx):
        return int(self.take(rx), 0)

    def guard(self, starts, atoms):
        # Locate the entire condition, including nested calls.
        p = self.s.index("if(" + compact(starts)) + 3
        level = 1
        for j in range(p, len(self.s)):
            level += (self.s[j] == "(") - (self.s[j] == ")")
            if not level:
                return expression(self.s[p:j], atoms)
        raise ValueError(starts)

    def anchor(self, key):
        return dict(
            model=key,
            repo="cjcj",
            file=self.path,
            line=self.line,
            symbol=self.symbol,
            pattern=self.pattern,
        )


@functools.cache
def body(file, name, selector=""):
    return Body(file, name, selector)


def expression(source, atoms):
    """Lower a pure CJ Boolean expression. Calls/comparisons are typed by the caller."""
    s = compact(source)
    env = {}
    for i, (a, v) in enumerate(sorted(atoms.items(), key=lambda kv: -len(kv[0]))):
        key = f"@{i}@"
        s = s.replace(compact(a), key)
        env[key] = v

    def lower(t):
        if t in env:
            return env[t]
        for op, fn in [("||", Or), ("&&", And)]:
            n = 0
            for j, c in enumerate(t):
                n += (c == "(") - (c == ")")
                if not n and t.startswith(op, j):
                    return fn(lower(t[:j]), lower(t[j + 2 :]))
        if t.startswith("!"):
            return Not(lower(t[1:]))
        if t.startswith("(") and t.endswith(")"):
            return lower(t[1:-1])
        raise ValueError((source, t))

    return lower(s)


def bv(n, w=32):
    return BitVec(n, w)


def bvs(names, w=32):
    return BitVecs(names, w)


def val(x, w=32):
    return BitVecVal(x, w)


def wide(x):
    return ZeroExt(64 - x.size(), x)


def flip(expr, part, other=None):
    return substitute(expr, (part, Not(part) if other is None else other))


def oneof(x, *xs):
    return Or(*[x == y for y in xs])


def product(xs, ys):
    return And(*[a == b for a, b in zip(xs, ys, strict=True)])


def allof(xs):
    return And(*list(xs))


def anyof(xs):
    return Or(*list(xs))


def subst(x, k0, k1, y0, y1):
    return If(x == k0, y0, If(x == k1, y1, x))


def constants():
    ids = (ROOT / FILES["ArenaIds"]).read_text()

    def num(n):
        return int(re.search(n + r": UInt32 = (0x[\dA-F_]+)u32", ids)[1], 16)

    table = (ROOT / FILES[T]).read_text().split("let arenaWireTypeKinds = [")[1].split("]")[0]
    return (
        num("ARENA_INVALID_ID"),
        num("ARENA_PROVISIONAL_BIT"),
        {k: i for i, k in enumerate(re.findall(r"TypeKind.TYPE_(\w+)", table))},
    )


INVALID, TAG, K = constants()

models = {}


def vc(src, name, good, bad, mutation, pre=True, summary=None):
    if name in models or not re.fullmatch("[a-z0-9_]+", name):
        raise ValueError(name)
    models[name] = (
        src.anchor(name),
        And(pre, Not(good)),
        And(pre, good, Not(bad)),
        summary or name.replace("_", " "),
        mutation,
    )


def proof(src, name, impl, mut, law, why, pre=True, summary=None):
    vc(src, name, law(impl), law(mut), why, pre, summary)


def obligations(src, prefix, decision, items, pre=True):
    """Each row states an independent necessary condition and a mutation site."""
    for key, post, part, *replace in items:
        mut = flip(decision, part, *replace)
        proof(
            src,
            prefix + "_" + key,
            decision,
            mut,
            lambda ok: Implies(ok, post),
            ("replace" if replace else "invert") + " " + key.replace("_", " ") + " guard",
            pre,
        )


def manifest():
    return dict(suite=HERE.name, repo="cjcj", anchors=[v[0] for v in models.values()])


def verify():
    assert len(models) >= 200
    assert len({(p.hash(), n.hash()) for _, p, n, *_ in models.values()}) == len(models)
    for name, data in [("anchors", manifest()), ("sources", pins)]:
        if json.loads((HERE / (name + ".json")).read_text()) != data:
            raise RuntimeError(name + " drift")
    solver = Solver()
    solver.set(timeout=5000)
    for key, (_, pos, neg, pdesc, ndesc) in models.items():
        for kind, formula, want, desc in [("fixed", pos, unsat, pdesc), ("neg", neg, sat, ndesc)]:
            solver.push()
            solver.add(formula)
            result = check_z3(solver)
            if result != want:
                raise RuntimeError(
                    (
                        key,
                        kind,
                        str(result),
                        solver.model() if result == sat else solver.reason_unknown(),
                    )
                )
            solver.pop()
            print(f"[PASS] {key}/{kind}: z3 {str(result).upper()} ({desc})")
