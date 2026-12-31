"""Shared engine: z3 cases, exhaustive finite cases, source binding.

z3 cases:   build(mut) returns "assumptions AND NOT property"; mut=None must be
            UNSAT and every named mutant must be SAT.
enum cases: explore(mut) enumerates a finite space and returns
            (violation-or-None, states); mut=None must have no violation.
"""
import hashlib, itertools, json, os, re, sys
from z3 import *

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get("CJCJ_RUNTIME", "/root/cj_build/wt_010_perf_rt_v10")
STAT = dict(pos=0, neg=0)
fails, BODY = [], {}


def B(n, w=64):
    return BitVec(n, w)


def V(v, w=64):
    return BitVecVal(v, w)


def out(ok, text):
    print(("[PASS] " if ok else "[FAIL] ") + text)
    if not ok:
        fails.append(text)


def solve(cons):
    s = Solver()
    s.set("timeout", 20000)
    s.add(*cons)
    r = s.check()
    return r, (s.model() if r == sat else None)


def show(m):
    return ", ".join(sorted("%s=%s" % (d.name(), m[d]) for d in m.decls()
                            if d.arity() == 0 and d.range().kind() != Z3_ARRAY_SORT))[:170]


def z3case(name, build, muts, desc):
    r, m = solve(build(None))
    STAT["pos"] += 1
    out(r == unsat, "%s/fixed: z3 %s — %s" % (name, str(r).upper(), desc if r == unsat else m))
    for mu in muts:
        r, m = solve(build(mu))
        STAT["neg"] += 1
        out(r == sat, "%s/neg:%s: z3 %s counterexample — %s" % (name, mu, str(r).upper(), show(m) if m else ""))


def enumcase(name, explore, muts, desc):
    v, n = explore(None)
    STAT["pos"] += 1
    out(v is None and n > 1, "%s/fixed: exhaustive, no violation in %d states — %s" % (name, n, v or desc))
    for mu in muts:
        v, n = explore(mu)
        STAT["neg"] += 1
        out(v is not None, "%s/neg:%s: rejected, counterexample — %s" % (name, mu, str(v)[:170]))


class Cut(Exception):
    """Path exceeds the iteration bound; it is not checked further."""


def runs(fn):
    """Enumerate every sequence of nondeterministic choices made by fn(ch, mut)."""
    def explore(mut):
        stack, n = [[]], 0
        while stack:
            pre = stack.pop()
            tr, ar = [], []

            def ch(k):
                i = len(tr)
                c = pre[i] if i < len(pre) else 0
                tr.append(c)
                ar.append(k)
                return c
            n += 1
            try:
                bad = fn(ch, mut)
            except Cut:
                bad = None
            if bad:
                return "%s; choices=%s" % (bad, tr), n
            for i in range(len(pre), len(tr)):
                stack += [tr[:i] + [c] for c in range(1, ar[i])]
        return None, n
    return explore


def each(space, check):
    def explore(mut):
        n = 0
        for x in space():
            n += 1
            bad = check(x, mut)
            if bad:
                return "input=%r %s" % (x, bad), n
        return None, n
    return explore


def bind():
    """Fail on source drift: function lines, required snippets and cited finding lines."""
    spec = json.load(open(os.path.join(HERE, "anchors.json")))
    shas = {}
    for a in spec["anchors"]:
        data = open(os.path.join(SRC, a["file"]), "rb").read()
        shas[a["file"]] = hashlib.sha256(data).hexdigest()
        lines = data.decode().split("\n")
        for s in a["symbols"]:
            if not re.search(r"\bfunc %s\(" % re.escape(s["name"]), lines[s["line"] - 1]):
                out(False, "source drift: %s is not at %s:%d" % (s["name"], a["file"], s["line"]))
        start = a["symbols"][-1]["line"] - 1
        end = next(i for i in range(start + 1, len(lines)) if lines[i] == "}")
        BODY[a["model"]] = "\n".join(lines[start:end + 1])
        for p in a["patterns"]:
            if p not in BODY[a["model"]]:
                out(False, "source drift: %s lacks %r" % (a["model"], p))
    for f in spec["finding_lines"]:
        line = open(os.path.join(SRC, f["file"])).read().split("\n")[f["line"] - 1]
        if f["text"] not in line:
            out(False, "finding line drift: %s:%d is %r" % (f["file"], f["line"], line.strip()))
    print("source: %d functions, %d cited finding lines, %d files" % (len(BODY), len(spec["finding_lines"]), len(shas)))
    for f, h in sorted(shas.items()):
        print("  %s %s" % (h[:16], f))
