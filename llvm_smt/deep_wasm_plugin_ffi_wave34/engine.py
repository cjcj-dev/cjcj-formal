"""Source slices, finite-domain encodings and paired counterexample queries."""

import sys

sys.dont_write_bytecode = True
import json, os, re, hashlib
from functools import cache
from pathlib import Path
from z3 import *

HERE = Path(__file__).resolve().parent
NAME = "deep_wasm_plugin_ffi_wave34"
ROOT = Path(os.environ.get("CJCJ_ROOT", Path(__file__).resolve().parents[3] / "cjcj"))
FORMAL = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(FORMAL / "engines/symbol_coverage_engine"), str(FORMAL / "scripts")]
import symbol_coverage as sc

anchors = []
digests = {}
witnesses = {}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


@cache
def source(path):
    raw = (ROOT / path).read_bytes()
    digests[path] = hashlib.sha256(raw).hexdigest()
    return raw.decode("utf-8-sig")


@cache
def symbols(path):
    return sc.extract_symbols(source(path), native=False)


def flat(s):
    return " ".join(s.split())


def grab(s, rx):
    m = re.search(rx, s, re.S)
    require(m, f"Unrecognized source /{rx}/ in {s[:110]}")
    return m[1] if len(m.groups()) == 1 else m.groups()


def numbers(s, rx):
    t = grab(s, rx)
    return [int(x, 0) for x in ([t] if isinstance(t, str) else t)]


class Body(str):
    def need(self, *fragments):
        pos = 0
        for f in fragments:
            i = self.find(f, pos)
            require(i >= 0, f"{self.a}: missing {f}")
            pos = i + len(f)
        return self


def path(file):
    return "packages/" + file + ".cj"


@cache
def body(file, name, line=None):
    p = path(file)
    rows = symbols(p)
    found, why = sc.resolve(rows, name, [line] if line else [])
    require(why == "matched" and len(found) == 1 and found[0]["has_body"], (p, name, why))
    row = found[0]
    lines = source(p).splitlines()
    i = row["line"] - 1
    s = Body(flat(re.sub(r"//[^\n]*", "", "\n".join(lines[i : row["end_line"]]))))
    s.a = dict(repo="cjcj", file=p, line=i + 1, symbol=row["qualified"], pattern=lines[i].strip()[:78])
    return s


def verify(a):
    ((ref, lines),) = sc.references(a)
    rows, why = sc.resolve(symbols(a["file"]), ref, lines)
    require(
        why == "matched"
        and len(rows) == 1
        and rows[0]["line"] == a["line"]
        and rows[0]["has_body"]
        and a["pattern"] in source(a["file"]).splitlines()[a["line"] - 1],
        (why, a),
    )


def prove(b, key, claim, mutation, bad, *domain):
    """bad(False/True) denotes violation on original/mutated semantics."""
    require(key not in witnesses and re.fullmatch("[a-z0-9_]+", key), key)
    a = dict(model=key, **b.a)
    verify(a)
    s = Solver()
    s.set(timeout=5000)
    s.add(*domain)
    for mutant, expected, label, summary in [(False, unsat, "fixed", claim), (True, sat, "neg", mutation)]:
        s.push()
        q = bad(mutant)
        require(is_bool(q), key)
        s.add(q)
        r = s.check()
        if r != expected:
            raise RuntimeError(f"{key}/{label} {r} {s.model() if r == sat else s.reason_unknown()}")
        if mutant:
            witnesses[key] = str(s.model())
        print(f"[PASS] {key}/{label}: z3 {str(r).upper()} ({summary})")
        s.pop()
    anchors.append(a)


def lookup(x, vals, default=-1):
    r = default
    for i, v in reversed(list(enumerate(vals))):
        r = If(x == i, v, r)
    return r


def table(b, key, claim, observed, spec, inject=False):
    """Finite token strings interned without hashing. Index is the source type."""
    keys = list(spec)
    tokens = list(dict.fromkeys([*spec.values(), *observed.values(), None]))
    actual = [tokens.index(observed.get(k)) for k in keys]
    required = [tokens.index(spec[k]) for k in keys]
    swap = next(i for i, v in enumerate(actual) if v != actual[0])
    x, y = Ints("type_a type_b")

    def fail(m):
        arr = actual.copy()
        if m:
            arr[0] = arr[swap]
        wrong = lookup(x, arr) != lookup(x, required)
        if inject:
            return Or(wrong, And(x != y, lookup(x, arr) == lookup(y, arr)))
        return wrong

    prove(
        b,
        key,
        claim,
        "substitute " + keys[swap] + " result for " + keys[0],
        fail,
        x >= 0,
        x < len(keys),
        y >= 0,
        y < len(keys),
    )


def logic(expr, atoms):
    """Interpret CJ Boolean connectives. Leaves are supplied domain predicates."""
    expr = flat(expr)
    terms = {}
    for k in sorted(atoms, key=len, reverse=True):
        tag = "@" + str(len(terms)) + "@"
        if k in expr:
            terms[tag] = atoms[k]
            expr = expr.replace(k, tag)

    def parse(t):
        t = t.strip()
        if t in terms:
            return terms[t]
        for op, fn in [("||", Or), ("&&", And)]:
            d = 0
            for i, c in enumerate(t):
                d += (c == "(") - (c == ")")
                if d == 0 and t.startswith(op, i):
                    return fn(parse(t[:i]), parse(t[i + 2 :]))
        if t.startswith("!"):
            return Not(parse(t[1:]))
        if t.startswith("(") and t.endswith(")"):
            return parse(t[1:-1])
        raise ValueError("unknown guard " + t)

    return parse(expr)


def guard(b, key, claim, rx, atoms, expected, change, *domain):
    expr = grab(b, rx)
    old, new = change
    require(old in expr, expr)
    prove(
        b,
        key,
        claim,
        f"{old} becomes {new}",
        lambda m: logic(expr.replace(old, new, 1) if m else expr, atoms) != expected,
        *domain,
    )


def manifest():
    return dict(suite=NAME, repo="cjcj", anchors=anchors)


def check_manifest():
    expected = json.loads((HERE / "anchors.json").read_text())
    require(manifest() == expected, "manifest no longer matches extracted models")
    require(
        digests == json.loads((HERE / "sources.json").read_text()),
        "source drift outside translated fragments, review required",
    )
    require(len(anchors) >= 120, "too few proofs")
