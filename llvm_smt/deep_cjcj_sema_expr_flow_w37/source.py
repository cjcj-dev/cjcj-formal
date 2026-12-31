"""Pinned CJ declaration lookup and path extraction for local effects."""

import re, sys
from pathlib import Path
import hashlib
from functools import cache
from paired_smt import FORMAL, source_root

sys.dont_write_bytecode = True
HOME = Path(__file__).resolve().parent
ROOT = source_root("cjcj")
sys.path.insert(0, str(FORMAL / "engines/symbol_coverage_engine"))
import symbol_coverage as sc


def path(key):
    prefix = {
        "t": "TypeCheckExpr/",
        "a": "Desugar/AfterTypeCheck/",
        "d": "Desugar/",
        "l": "LegalityOfUsage/",
        "s": "",
    }
    return "packages/sema/src/" + prefix[key[0]] + key[1:] + ".cj"


@cache
def load(key):
    src = (ROOT / path(key)).read_text()
    return src.splitlines(), sc.extract_symbols(src, native=False)


def lookup(key, line):
    lines, rows = load(key)
    row = min(
        (r for r in rows if r["has_body"] and r["line"] <= line <= r["end_line"]),
        key=lambda r: r["end_line"] - r["line"],
    )
    return row, lines


def anchor(key, line, name):
    r, L = lookup(key, line)
    return dict(
        model=name,
        repo="cjcj",
        file=path(key),
        line=r["line"],
        symbol=r["qualified"],
        pattern=L[r["line"] - 1].strip()[:72],
    )


def body(key, line):
    r, L = lookup(key, line)
    return "\n".join(x.split("//")[0] for x in L[r["line"] - 1 : r["end_line"]])


# Expressions are trees. Hex, strings, calls and pattern arguments are kept intact.
def neg(x):
    if isinstance(x, bool):
        return not x
    if x[0] == "!":
        return x[1]
    return ("!", x)


def both(x, y):
    if x is False or y is False:
        return False
    if x is True:
        return y
    if y is True:
        return x
    return ("&", x, y)


def either(x, y):
    if x is True or y is True:
        return True
    if x is False:
        return y
    if y is False:
        return x
    return ("|", x, y)


def predicate(w):
    pairs = sc.delimiters(w)
    if pairs.get(0) == len(w) - 1 and w[0] == "(":
        return predicate(w[1:-1])
    for op, combine in [("||", either), ("&&", both)]:
        i = 0
        while i < len(w):
            if w[i] == op:
                return combine(predicate(w[:i]), predicate(w[i + 1 :]))
            i = pairs.get(i, i) + 1
    if w[0] == "!":
        return neg(predicate(w[1:]))
    a = "".join(" as " if token == "as" else token for token in w)
    if a.startswith("letNone<-"):
        return neg(("p", "some:" + a[9:]))
    if m := re.fullmatch(r"letSome\(.*?\)<-(.+)", a):
        return ("p", "some:" + m[1])
    if "!=" in w and not any(i < w.index("!=") < j for i, j in pairs.items()):
        return neg(("p", a.replace("!=", "==", 1)))
    return ("p", a)


TOKEN = re.compile(
    r'"(?:\\.|[^"\\])*"|\x27[^\x27]*\x27|`[^`]+`|\w+|&&|\|\||\?\?|==|!=|<-|=>|>=|<=|\S'
)


def effect(key, line, start=None):
    """Weakest path to a statement in one iteration/case/callback.
    Nested ifs branch and rejoin. An abrupt edge cannot reach a later event.
    Calls, other loop bodies and match results are abstract at the boundary.
    """
    r, L = lookup(key, line)
    base = r["line"]
    W = []
    N = []
    for n in range(base, r["end_line"] + 1):
        tokens = TOKEN.findall(L[n - 1].split("//")[0])
        W.extend(tokens)
        N.extend([n] * len(tokens))
    P = sc.delimiters(W)
    target = N.index(line)
    cond = {}
    for i, w in enumerate(W[:-1]):
        if w == "if" and W[i + 1] == "(":
            b = P[i + 1] + 1
            if W[b] == "{":
                cond[i] = b
    controlled = set(cond.values()) | {
        i + 1 for i, w in enumerate(W[:-1]) if w == "else" and W[i + 1] == "{"
    }
    lo = max(
        i + 1
        for i, w in enumerate(W[:target])
        if w == "{" and P[i] > target and i not in controlled
    )
    if start:
        lo = N.index(start)

    def branch(i):
        b = cond[i]
        e = P[b] + 1
        g = predicate(W[i + 2 : b - 1])
        good = walk(b + 1, e - 1)
        bad = True
        if W[e : e + 1] == ["else"]:
            if W[e + 1] == "{":
                bad = walk(e + 2, P[e + 1])
                e = P[e + 1] + 1
            else:
                bad, e = branch(e + 1)
        if b < target < P[b]:
            return both(g, good), e
        if P[b] < target < e:
            return both(neg(g), bad), e
        if good == bad:
            return good, e
        return either(both(g, good), both(neg(g), bad)), e

    def walk(i, end):
        pc = True
        while i < end and i < target:
            if i in cond:
                q, i = branch(i)
                pc = both(pc, q)
            elif W[i] in ("return", "continue", "break", "throw"):
                if W[i - 1] == "??":
                    j = i - 2
                    while j > lo and W[j - 1] != "=" and N[j - 1] == N[i]:
                        j -= 1
                    pc = both(pc, ("p", "some:" + "".join(W[j : i - 1])))
                    i += 1
                else:
                    return False
            elif W[i] in "{([" and P[i] < target:
                i = P[i] + 1
            else:
                i += 1
        return pc

    return N[lo], walk(lo, target), L[line - 1].strip()


def describe(tree):
    leaves = []

    def expr(t):
        if isinstance(t, bool):
            return str(t)
        if t[0] == "p":
            if t[1] not in leaves:
                leaves.append(t[1])
            return chr(97 + leaves.index(t[1]))
        if t[0] == "!":
            return "~" + expr(t[1])
        return "(" + expr(t[1]) + t[0] + expr(t[2]) + ")"

    return expr(tree), leaves


def fingerprints(records):
    """Cover even unmodeled operations and supporting helpers in the input files."""
    return {
        name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
        for name in sorted({r["file"] for r in records})
    }
