#!/usr/bin/env python3
"""Bounded model checks for cjcj sema / ast / chir / conditional_compilation.

The models below are hand transcriptions of the functions named in anchors.json.
anchors.json pins the source text, so an edit to a modelled line fails the run.
A pass covers the stated finite domains, not the Cangjie code itself.

Every negative control must produce a counterexample; otherwise the run fails.
z3 is optional: it adds symbolic 64-bit checks on top of the pure Python ones.
"""
import argparse
import functools
import itertools
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = []
FINDS = []


def check(name, bad, detail=""):
    print(f"[{'PASS' if bad is None else 'FAIL'}] {name}" + (f" ({detail})" if detail else ""))
    if bad is not None:
        FAILS.append(name)
        print(f"       counterexample: {bad}")


def control(name, bad):
    print(f"[{'PASS' if bad is not None else 'FAIL'}] negative control: {name}: "
          + (f"counterexample {bad}" if bad is not None else "NO counterexample found"))
    if bad is None:
        FAILS.append("control " + name)


# ---------------------------------------------------------------- Proof 1
# TopologicalSortStaticGIs lives in packages/codegen, not packages/chir.
# HEAD is a plain Kahn sort followed by CJC_ASSERT(result.size == content.size).
# It has no cycle breaker, so "visits every node" is claimed for acyclic input only.

def topo(n, pairs, prefix_bug=False):
    """Nodes 0..n-1 are content; any other id is a type outside content."""
    incoming = [[] for _ in range(n)]
    outgoing = [[] for _ in range(n)]
    indeg = [0] * n
    for small, big in pairs:
        if not 0 <= big < n:
            continue
        if prefix_bug:
            indeg[big] += 1
        if 0 <= small < n:
            incoming[big].append(small)
    queue, last = [], [-1] * n
    for t in range(n):
        for s in incoming[t]:
            if last[s] != t:
                outgoing[s].append(t)
                if not prefix_bug:
                    indeg[t] += 1
                last[s] = t
        if indeg[t] == 0:
            queue.append(t)
    out, nxt = [], 0
    while nxt < len(queue):
        cur = queue[nxt]
        nxt += 1
        out.append(cur)
        for t in outgoing[cur]:
            indeg[t] -= 1
            if indeg[t] == 0:
                queue.append(t)
    return out


def blocked(n, pairs):
    """Nodes on a cycle or reachable from one, by transitive closure."""
    r = [[False] * n for _ in range(n)]
    for s, t in pairs:
        if 0 <= s < n and 0 <= t < n:
            r[s][t] = True
    for k, i, j in itertools.product(range(n), repeat=3):
        if r[i][k] and r[k][j]:
            r[i][j] = True
    cyc = [i for i in range(n) if r[i][i]]
    return set(cyc) | {j for i in cyc for j in range(n) if r[i][j]}


def topo_bad(n, pairs, **kw):
    out = topo(n, pairs, **kw)
    want = set(range(n)) - blocked(n, pairs)
    if len(out) != len(set(out)):
        return "duplicate", n, pairs, out
    if set(out) != want:
        return "wrong node set", n, pairs, out
    pos = {v: i for i, v in enumerate(out)}
    for s, t in pairs:
        if s in pos and t in pos and pos[s] >= pos[t]:
            return "edge order", n, pairs, out
    roots = [v for v in range(n) if not any(t == v and 0 <= s < n for s, t in pairs)]
    if out[:len(roots)] != roots:
        return "root tie order", n, pairs, out
    return None


def subsets(xs):
    return itertools.chain.from_iterable(itertools.combinations(xs, k) for k in range(len(xs) + 1))


def proof1():
    print("== Proof 1: TopologicalSortStaticGIs (packages/codegen/src/EmitPackageIR.cj)")
    count = dags = 0
    bad = None
    for n in range(0, 5):
        edges = [(a, b) for a in range(n) for b in range(n) if a != b or n <= 3]
        for inner in subsets(edges):
            dags += not blocked(n, inner)
            for ext in subsets([(n, t) for t in range(n)]):
                count += 1
                bad = bad or topo_bad(n, list(inner + ext))
    check("every digraph with <=4 nodes: DAG output is a permutation honouring all edges; "
          "cyclic input omits exactly the nodes on or after a cycle", bad,
          f"{count} graphs, {dags} acyclic edge sets, sources outside content included")

    bad, count = None, 0
    tri = [(a, b) for a in range(5) for b in range(a + 1, 5)]
    for es in subsets(tri):
        for p in ((0, 1, 2, 3, 4), (4, 3, 2, 1, 0), (2, 0, 4, 1, 3), (3, 1, 4, 0, 2)):
            count += 1
            bad = bad or topo_bad(5, [(p[a], p[b]) for a, b in es])
    check("5-node DAGs under 4 content orders", bad, f"{count} graphs")

    bad = None
    e3 = [(a, b) for a in range(3) for b in range(3)]
    for es in subsets(e3):
        es = list(es)
        ref = topo(3, es)
        for v in (es[::-1], es + es, es + es[::-1]):
            if topo(3, v) != ref:
                bad = bad or (es, v)
    check("result ignores pair order and duplicate pairs", bad)

    # The only producer is Dependency(arg, info): type argument -> enclosing type.
    terms = {("L",)}
    for _ in range(2):
        terms |= {("F", a) for a in terms} | {("G", a, b) for a in terms for b in terms}
    terms = sorted(terms, key=repr)
    idx = {t: i for i, t in enumerate(terms)}
    pairs = [(idx[a], idx[t]) for t in terms for a in t[1:] if len(a) > 1]
    bad = None if len(topo(len(terms), pairs)) == len(terms) else "node dropped"
    check("producer edges (type argument -> enclosing type) are acyclic, so nothing is dropped", bad,
          f"{len(terms)} type terms")

    acyc = lambda n, ps: not blocked(n, ps) and topo_bad(n, ps, prefix_bug=True)
    ext = next((r for n in (1, 2) for es in subsets([(a, b) for a in range(n + 1) for b in range(n) if a != b])
                if (r := acyc(n, list(es)))), None)
    control("pre-8a73316c indegree counts a source outside content", ext)
    control("pre-8a73316c indegree counts duplicate pairs twice", acyc(2, [(0, 1), (0, 1)]) or None)
    full = lambda n, ps: None if len(topo(n, ps)) == n else (n, ps, topo(n, ps))
    control("claim 'cyclic input keeps every node' is false at HEAD", full(3, [(0, 2), (2, 0)]))


# ---------------------------------------------------------------- Proof 2
M64 = (1 << 64) - 1
NA, CHECKED, WRAPPING, THROWING, SATURATING = "NA", "CHECKED", "WRAPPING", "THROWING", "SATURATING"
STRATS = (NA, CHECKED, WRAPPING, THROWING, SATURATING)
UNKNOWN = "unknown"


def sx(v, w):
    v &= (1 << w) - 1
    return v - (1 << w) if v >> (w - 1) else v


def tdiv(x, y):
    q = abs(x) // abs(y)
    return -q if (x < 0) != (y < 0) else q


def smul_ov(x, y, lo, hi):
    if x == 0 or y == 0:
        return False
    if (x == lo and y == -1) or (y == lo and x == -1):
        return True
    if x > 0:
        return x > tdiv(hi, y) if y > 0 else y < tdiv(lo, x)
    return x < tdiv(lo, y) if y > 0 else y < tdiv(hi, x)


def is_int_overflow(k, x, y, w, st):
    lo, hi = -(1 << (w - 1)), (1 << (w - 1)) - 1
    x, y = sx(x, w), sx(y, w)
    if k == "NEG":
        x, k = 0, "SUB"
    if k == "DIV":
        if x == lo and y == -1:
            return True, {WRAPPING: lo, SATURATING: hi}.get(st, 0)
        return False, tdiv(x, y)
    if k == "MOD":
        return (False, 0) if x == lo and y == -1 else (False, x - y * tdiv(x, y))
    if k == "ADD":
        wr, ov = sx(x + y, w), (y > 0 and x > hi - y) or (y < 0 and x < lo - y)
    elif k == "SUB":
        wr, ov = sx(x - y, w), (y < 0 and x > hi + y) or (y > 0 and x < lo + y)
    else:
        wr, ov = sx(x * y, w), smul_ov(x, y, lo, hi)
        if ov and st == SATURATING:
            return True, hi if (x < 0) == (y < 0) else lo
        return ov, wr
    if ov and st == SATURATING:
        return True, lo if wr > x else hi
    return ov, wr


def is_uint_overflow(k, x, y, w, st):
    m = (1 << w) - 1
    x, y = x & m, y & m
    if k == "NEG":
        x, k = 0, "SUB"
    if k == "DIV":
        return False, x // y
    if k == "MOD":
        return False, x % y
    if k == "MUL":
        ov, wr = y != 0 and x > m // y, (x * y) & m
        return ov, m if ov and st == SATURATING else wr
    wr, ov = ((x + y) & m, x > m - y) if k == "ADD" else ((x - y) & m, x < y)
    if ov and st == SATURATING:
        return True, 0 if wr > x else m
    return ov, wr


def fold(k, signed, x, y, w, st, checker_w=None, native=False, bug=None):
    """FoldInteger. x and y are the mathematical operand values; cells hold them as 64 bits."""
    cx, cy = x & M64, y & M64
    checked = st not in (WRAPPING, SATURATING)
    if k in ("DIV", "MOD"):
        if cy == 0:
            return UNKNOWN
        if st == NA and signed and cy == M64 and (sx(cx, 64) == -(1 << (w - 1)) or
                                                  (native and sx(cx, 64) == -(1 << 31))):
            return UNKNOWN
    if k in ("LSHIFT", "RSHIFT"):
        if bug == "mask_shift":
            cy %= w
        if cy >= w:
            return UNKNOWN
        bits = (cx << cy) & M64 if k == "LSHIFT" else ((sx(cx, 64) >> cy) & M64 if signed else cx >> cy)
    else:
        f = is_int_overflow if signed else is_uint_overflow
        cw = checker_w or w
        ov, v = f(k, sx(cx, 64), sx(cy, 64), cw, st) if signed else f(k, cx, cy, cw, st)
        if ov and checked and bug != "ignore_overflow":
            return UNKNOWN
        bits = v & M64
    return sx(bits, w) if signed else bits & ((1 << (checker_w or w)) - 1)


def runtime(k, signed, x, y, w, st):
    """Exact integer semantics of the emitted code. 'trap' covers every non-value outcome."""
    lo, hi = (-(1 << (w - 1)), (1 << (w - 1)) - 1) if signed else (0, (1 << w) - 1)
    wrap = lambda v: sx(v, w) if signed else v & ((1 << w) - 1)
    if k in ("LSHIFT", "RSHIFT"):
        if not 0 <= y < w:
            return "trap"
        return wrap(x * 2 ** y) if k == "LSHIFT" else x // 2 ** y
    if k in ("DIV", "MOD") and y == 0:
        return "trap"
    r = {"ADD": lambda: x + y, "SUB": lambda: x - y, "MUL": lambda: x * y, "NEG": lambda: -y,
         "DIV": lambda: tdiv(x, y), "MOD": lambda: x - y * tdiv(x, y)}[k]()
    if lo <= r <= hi:
        return r
    return {WRAPPING: wrap(r), SATURATING: min(max(r, lo), hi)}.get(st, "trap")


OPS = ("ADD", "SUB", "MUL", "DIV", "MOD", "NEG", "LSHIFT", "RSHIFT")


def fold_bad(k, s, x, y, w, st, **kw):
    f, r = fold(k, s, x, y, w, st, **kw), runtime(k, s, x, y, w, st)
    if f == UNKNOWN:
        # Losing a fold is allowed only for a trap or the documented NA MIN % -1 case.
        if r == "trap" or (k == "MOD" and st == NA and y == -1):
            return None
        return "lost fold", k, s, x, y, w, st, r
    return None if f == r else ("wrong fold", k, "signed" if s else "unsigned", x, y, f"w={w}", st, f"fold={f}", f"runtime={r}")


def rng(w, s):
    return range(-(1 << (w - 1)), 1 << (w - 1)) if s else range(1 << w)


def edge_vals(w, s):
    lo, hi = (-(1 << (w - 1)), (1 << (w - 1)) - 1) if s else (0, (1 << w) - 1)
    c = {lo, lo + 1, lo + 2, hi, hi - 1, lo // 2, hi // 2, hi // 2 + 1, 0, 1, 2, 3, 7, w - 1, w, w + 1, -1, -2, -3, -w,
         1 << (w // 2), (1 << (w // 2)) - 1, -(1 << (w // 2)), hi // 3, lo // 3}
    return sorted(v for v in c if lo <= v <= hi)


def first(it):
    return next((r for r in it if r is not None), None)


def proof2(cjcj):
    print("== Proof 2: CHIR constant folding (FoldInteger + OverflowChecker)")
    cnt = [0]

    def sweep(ws, dom, strats=STRATS):
        for w in ws:
            for s in (True, False):
                vals = list(dom(w, s))
                for k, st, x, y in itertools.product(OPS, strats, vals, vals):
                    cnt[0] += 1
                    yield fold_bad(k, s, x, y, w, st)
    check("exhaustive at widths 4 and 5, all operators and strategies", first(sweep((4, 5), rng)), f"{cnt[0]} cases")
    cnt[0] = 0
    check("exhaustive at Int8/UInt8, THROWING", first(sweep((8,), rng, (THROWING,))), f"{cnt[0]} cases")
    cnt[0] = 0
    check("boundary values at widths 8, 16, 32, 64", first(sweep((8, 16, 32, 64), edge_vals)), f"{cnt[0]} cases")

    lo = -(1 << 63)
    exact = [(("DIV", WRAPPING), lo), (("DIV", SATURATING), -lo - 1), (("DIV", THROWING), UNKNOWN), (("DIV", NA), UNKNOWN),
             (("MOD", WRAPPING), 0), (("MOD", THROWING), 0), (("MOD", NA), UNKNOWN)]
    check("Int64.Min / -1 and % -1 per strategy",
          first((k, st, got) if (got := fold(k, True, lo, -1, 64, st)) != v else None for (k, st), v in exact))
    control("folding x << n with n masked to the width",
            first(fold_bad("LSHIFT", True, x, y, 8, THROWING, bug="mask_shift") for x in (1, 3) for y in range(12)))
    control("folding a throwing overflow to its wrapped value",
            first(fold_bad(k, True, x, y, 8, THROWING, bug="ignore_overflow")
                  for k in ("ADD", "DIV") for x in edge_vals(8, True) for y in edge_vals(8, True)))

    src = read(cjcj, "packages/chir/src/OverflowChecking.cj")
    by_host = '@When[arch != "x86_64" && arch != "aarch64"]\nprivate func SignedWidth(' in src
    if not by_host:
        print("[SKIP] IntNative host-width check: SignedWidth is no longer chosen by build arch")
        return
    ev = edge_vals(64, True) + [1 << 33, (1 << 31) - 1]
    cell = lambda host: first(fold_bad(k, True, x, y, 64, st, checker_w=host, native=True)
                              if not (k in ("DIV", "MOD") and st == NA) else None
                              for k in OPS for st in (THROWING, WRAPPING) for x in ev for y in ev
                              if host == 64 or fold(k, True, x, y, 64, st, checker_w=host, native=True) != UNKNOWN)
    check("IntNative with a 64-bit compiler build and a 64-bit target", cell(64))
    if cell(32) is not None:
        ex = [f"IntNative {a} {o} {b} (THROWING) folds to {fold(k, True, a, b, 64, THROWING, checker_w=32, native=True)}, "
              f"runtime gives {runtime(k, True, a, b, 64, THROWING)}"
              for k, o, a, b in (("ADD", "+", 1 << 33, 1), ("DIV", "/", 1 << 33, 2))]
        FINDS.append("chir: OverflowChecker.SignedWidth/UnsignedWidth pick the IntNative/UIntNative width from the arch the "
                     "compiler was BUILT for, but ArenaRunConstantPropagation gates on the TARGET arch. A 32-bit-hosted "
                     "compiler (e.g. wasm32) targeting x86_64/aarch64 misfolds: " + "; ".join(ex) +
                     ". Model result only; not reproduced with a compiler build. 64-bit hosts are unaffected.")


# ---------------------------------------------------------------- Proof 3
# Types are tuples. Class B <: A; Int64 is a value type; X has class upper bound A; Y is unbounded.
NOTHING, I32, I64, A, B, ANY, CT, X, Y, QUEST = (("Nothing",), ("Int32",), ("Int64",), ("A",), ("B",), ("Any",),
                                               ("CType",), ("X",), ("Y",), ("Quest",))
CLASSLIKE = {A, B, ANY, CT}


def level(t):
    n = 0
    while t[0] == "Option":
        n, t = n + 1, t[1]
    return n


def met_ctype(t):
    if t[0] == "VArray":
        return met_ctype(t[1])
    return t in (I32, I64) or t[0] == "CPointer" or (t[0] == "Func" and t[3])


def make_sub(bug=None):
    @functools.lru_cache(maxsize=None)
    def sub(l, r, boxed=False):
        if l == r:
            return True
        if QUEST in (l, r):
            return True
        if r == CT and met_ctype(l):
            return True
        if l == NOTHING or (r == ANY and (boxed or l in CLASSLIKE)):
            return True
        if r == NOTHING:
            return False
        if l == X:
            if r == ANY or r == A or sub(A, r, boxed):
                return True
        if (l, r) == (B, A):
            return True
        if boxed and r[0] == "Option" and level(l) < level(r):
            return sub(l, r[1], boxed)
        if l[0] != r[0]:
            return False
        eq = lambda a, b: sub(a, b) and sub(b, a)
        if l[0] in ("RawArray", "CPointer"):
            return sub(l[1], r[1]) if bug == "covariant_array" else eq(l[1], r[1])
        if l[0] == "VArray":
            return (bug == "varray_size" or l[2] == r[2]) and eq(l[1], r[1])
        if l[0] == "Func":
            return sub(r[1], l[1]) and (bug == "cfunc_flag" or l[3] == r[3]) and sub(l[2], r[2])
        if l[0] == "Tuple":
            return sub(l[1], r[1]) and sub(l[2], r[2])
        return False
    return sub


def subst(t, m):
    if t in m:
        return m[t]
    return tuple(subst(e, m) if isinstance(e, tuple) else e for e in t)


def universe(base):
    u = list(base)
    for c in ("Option", "RawArray", "CPointer"):
        u += [(c, t) for t in base]
    u += [("VArray", t, n) for t in base for n in (2, 3)]
    u += [("Tuple", a, b) for a in base for b in base]
    u += [("Func", a, b, c) for a in base for b in base for c in (False, True)]
    inner = [("Option", B), ("Func", A, B, False), ("Func", B, A, False), ("Tuple", B, I64), ("RawArray", B), ("VArray", I64, 2)]
    return u + [(c, t) for c in ("Option", "RawArray", "CPointer") for t in inner] + [("VArray", t, 2) for t in inner]


def trans_bad(sub, u, boxed=False):
    up = {t: [r for r in u if sub(t, r, boxed)] for t in u}
    sets = {t: set(v) for t, v in up.items()}
    return first((s, m, t) for s in u for m in up[s] for t in up[m] if t not in sets[s])


def layout_bad(sub, u):
    """Mutable containers are invariant; equal length and calling convention are required."""
    for l, r in itertools.product(u, u):
        if l == r or l[0] != r[0] or not sub(l, r):
            continue
        if l[0] in ("RawArray", "CPointer", "VArray", "Option"):
            return "distinct containers related", l, r
        if l[0] == "Func" and l[3] != r[3]:
            return "CFunc related to closure", l, r
    return None


def proof3():
    print("== Proof 3: subtyping and substitution (TypeManager.IsSubtype, ast TypeSubst)")
    sub = make_sub()
    u = universe([NOTHING, I32, A, B, ANY, X, Y])
    check("reflexive", first(t if not sub(t, t) else None for t in u), f"{len(u)} types")
    check("transitive without implicit boxing", trans_bad(sub, u))
    check("antisymmetric without implicit boxing",
          first((a, b) if a != b and sub(a, b) and sub(b, a) else None for a in u for b in u))
    check("Option/RawArray/VArray/CPointer invariant; CFunc and closure types unrelated", layout_bad(sub, u))
    bad = first((s, t, m) if sub(s, t) and not sub(subst(s, m), subst(t, m)) else None
                for m in ({X: A, Y: I32}, {X: B, Y: B}, {X: B, Y: ("Option", A)}, {X: NOTHING, Y: ("RawArray", B)})
                for s in u for t in u)
    check("bound-respecting ground substitution preserves subtyping", bad, "4 substitutions")
    g = [t for t in u if X not in t and Y not in t]
    bad = first((s, t) if level(s) > level(t) and s != NOTHING and t[0] != "Any" and sub(s, t, True) else None
                for s in g for t in g)
    check("implicit boxing never unwraps an Option", bad)

    ops = [("set", k, v) for k in range(3) for v in "ab"] + [("del", k, None) for k in range(3)]
    bad = None
    for seq in itertools.product(ops, repeat=4):
        keys, vals, ref = [], [], {}
        for o, k, v in seq:
            low, high = 0, len(keys)
            while low < high:
                mid = low + (high - low) // 2
                low, high = (mid + 1, high) if keys[mid] < k else (low, mid)
            hit = low < len(keys) and keys[low] == k
            if o == "set":
                ref[k] = v
                if hit:
                    vals[low] = v
                else:
                    keys.insert(low, k), vals.insert(low, v)
            else:
                ref.pop(k, None)
                if hit:
                    del keys[low], vals[low]
        if list(zip(keys, vals)) != sorted(ref.items()):
            bad = bad or seq
    check("ast SubstOrderedMap equals a sorted map", bad, f"{len(ops) ** 4} operation sequences")

    control("covariant RawArray", layout_bad(make_sub("covariant_array"), u))
    control("VArray length ignored", layout_bad(make_sub("varray_size"), u))
    control("CFunc flag ignored", layout_bad(make_sub("cfunc_flag"), u))
    control("Quest breaks transitivity", trans_bad(sub, [I32, QUEST, A]))
    oa, oany = ("Option", A), ("Option", ANY)
    control("implicit boxing is a coercion, not a transitive order", trans_bad(sub, [oa, ANY, oany], True))
    f, g = ("Func", A, I32, False), ("Func", A, CT, False)
    if sub(f, g) and not sub(("Func", A, I32, False), ("Func", A, ANY, False)):
        print("[NOTE] IsSubtype tests CType before implicitBoxed, so (A)->Int32 <: (A)->CType holds with boxing disabled,"
              " while (A)->Int32 <: (A)->Any does not. Whether lowering adds the box was not checked.")


# ---------------------------------------------------------------- Proof 4
class Ev:
    """CheckConditionExpr then EvalConditionExpr, with the expression cache."""
    ATOMS = [("ref", "debug"), ("ref", "test"), ("ref", "os"), ("ref", "nokey"), ("cmp", "os", "==", "Linux"),
             ("cmp", "os", "!=", "Android"), ("cmp", "os", "==", "Android"), ("cmp", "os", ">", "Linux"),
             ("cmp", "os", "==", "Plan9"), ("cmp", "feat", "==", "on"), ("cmp", "nokey", "!=", "on")]
    BOOL = ("debug", "test")
    OS = ("Windows", "Linux", "macOS", "iOS", "Android", "OHOS", "WASI", "JS")

    def __init__(self, env, bug=None):
        self.env, self.bug, self.cache = env, bug, {}

    def ok(self, e):
        k = e[0]
        if k == "ref":
            return e[1] in self.BOOL
        if k == "cmp":
            if self.bug == "unknown_is_false" and e[1] == "nokey":
                return True
            if e[1] == "os":
                return e[3] in self.OS and e[2] in ("==", "!=")
            return e[1] in self.env
        if k == "!":
            return e[1][0] == "ref" and self.ok(e[1])
        if k == "()":
            return self.ok(e[1])
        left, right = self.ok(e[1]), self.ok(e[2])
        return left and right

    def ev(self, e):
        k = e[0]
        if k == "ref":
            return self.env[e[1]] == "1"
        if k == "cmp":
            name, val = e[1], e[3]
            if name == "os" and val in ("Android", "OHOS"):
                name, val = "env", val.lower()
            return (self.env.get(name) == val) == (e[2] == "==")
        if k == "!":
            return self.env[e[1][1]] != "1"
        if k == "()":
            return self.ev(e[1])
        return (self.ev(e[1]) and self.ev(e[2])) if k == "&&" else (self.ev(e[1]) or self.ev(e[2]))

    def run(self, e):
        if e in self.cache:
            return self.cache[e], False
        if not self.ok(e):
            return False, True
        self.cache[e] = self.ev(e)
        return self.cache[e], False


def spec(e, env):
    """Independent three-valued meaning: None is an ill-formed condition."""
    k = e[0]
    if k == "ref":
        return {"debug": env["debug"] == "1", "test": env["test"] == "1"}.get(e[1])
    if k == "cmp":
        truth = {("os", "Linux"): env["os"] == "Linux", ("os", "Android"): env["env"] == "android",
                 ("feat", "on"): env["feat"] == "on"}.get((e[1], e[3]))
        return None if truth is None or e[2] not in ("==", "!=") else truth ^ (e[2] == "!=")
    if k == "()":
        return spec(e[1], env)
    vs = [spec(x, env) for x in e[1:]]
    if None in vs or (k == "!" and e[1][0] != "ref"):
        return None
    return (not vs[0]) if k == "!" else all(vs) if k == "&&" else any(vs)


def cfg_bad(env, exprs, bug=None):
    ev = Ev(env, bug)
    for e in exprs:
        want = spec(e, env)
        for _ in range(2):
            if ev.run(e) != (bool(want), want is None):
                return e, env, "got (value, diagnostic)", ev.run(e), "want", want
    return None


def prune(nodes, keep, bug=None):
    """HandleFileConditionalCompilation: pre-order erase of each container, then descend."""
    kids = {i: [] for i in range(-1, len(nodes))}
    for i, (p, _) in enumerate(nodes):
        kids[p].append(i)
    out, stack = [], [-1]
    while stack:
        box, i = kids[stack.pop()], 0
        while i < len(box):
            if not keep(nodes[box[i]][1]):
                del box[i]
                i += bug == "skip_after_erase"
            else:
                i += 1
        out += box
        stack += box
    return sorted(out)


def prune_bad(bug=None):
    for n in range(1, 6):
        for ps in itertools.product(*[range(-1, i) for i in range(n)]):
            for cs in itertools.product((None, True, False), repeat=n):
                nodes = list(zip(ps, cs))
                want = []
                for i in range(n):
                    j = i
                    while j >= 0 and cs[j] is not False:
                        j = ps[j]
                    if j < 0:
                        want.append(i)
                if prune(nodes, lambda c: c is not False, bug) != want:
                    return nodes
    return None


def proof4():
    print("== Proof 4: @When evaluation and pruning (ConditionalCompilation)")
    lvl = list(Ev.ATOMS)
    un = lambda es: [("!", e) for e in es] + [("()", e) for e in es]
    bi = lambda ls, rs: [(o, a, b) for o in ("&&", "||") for a in ls for b in rs]
    l1 = lvl + un(lvl) + bi(lvl, lvl)
    exprs = l1 + un(l1) + bi(l1, lvl) + bi(lvl, l1)
    envs = [{"debug": d, "test": t, "os": o, "env": v, "feat": f} for d in "01" for t in "01" for f in ("on", "off")
            for o, v in (("Linux", "gnu"), ("Linux", "android"), ("Windows", "gnu"))]
    check("evaluator equals the truth table; ill-formed or unknown keys give false plus a diagnostic",
          first(cfg_bad(env, exprs) for env in envs), f"{len(exprs)} conditions x {len(envs)} targets, cold and cached")
    check("a node survives exactly when it and all its ancestors are enabled", prune_bad(), "all trees with <=5 nodes")
    control("unknown key silently treated as unequal", cfg_bad(envs[0], exprs, "unknown_is_false"))
    control("erase loop that advances after removal", prune_bad("skip_after_erase"))
    last = lambda cs: cs[-1]
    control("stacked @When keeps only the last result (unreachable: the parser rejects duplicate annotations)",
            first(cs if last(cs) != all(cs) else None for cs in itertools.product((True, False), repeat=2)))


# ---------------------------------------------------------------- anchors, IR, z3
def read(root, rel):
    p = os.path.join(root, rel)
    if not os.path.isfile(p):
        return ""
    with open(p, encoding="utf-8") as fh:
        return fh.read()


def anchors(cjcj):
    print("== Anchors and LLVM IR")
    with open(os.path.join(HERE, "anchors.json"), encoding="utf-8") as fh:
        items = json.load(fh)["anchors"]
    if not os.path.isdir(cjcj):
        check("source tree present", cjcj)
        return
    bad = first((a["file"], s) for a in items for s in a["symbols"] if s not in read(cjcj, a["file"]))
    check("modelled source text unchanged", bad, f"{sum(len(a['symbols']) for a in items)} symbols, {len(items)} anchors")
    need = {"packages/sema/", "packages/ast/", "packages/chir/", "packages/conditional_compilation/"}
    check("all four packages anchored", first(p for p in sorted(need) if not any(a["file"].startswith(p) for a in items)))
    tool = shutil.which("llvm-as")
    for ll in sorted(f for f in os.listdir(HERE) if f.endswith(".ll")):
        text = read(HERE, ll)
        check(f"{ll} defines @src and @tgt", None if "@src(" in text and "@tgt(" in text else ll)
        if tool:
            r = subprocess.run([tool, "-o", os.devnull, os.path.join(HERE, ll)], capture_output=True, text=True)
            check(f"{ll} accepted by llvm-as", r.stderr.strip() or "error" if r.returncode else None)
        else:
            print(f"[SKIP] llvm-as not found, {ll} not assembled")


def z3_part():
    try:
        import z3
    except ImportError:
        print("== z3 not installed: symbolic 64-bit checks skipped, pure Python results above stand")
        return
    print("== z3", z3.get_version_string())
    x, y = z3.BitVecs("x y", 64)
    lo, hi = z3.BitVecVal(1 << 63, 64), z3.BitVecVal((1 << 63) - 1, 64)
    add = z3.Or(z3.And(y > 0, x > hi - y), z3.And(y < 0, x < lo - y))
    sub = z3.Or(z3.And(y < 0, x > hi + y), z3.And(y > 0, x < lo + y))
    wide = lambda op: op(z3.SignExt(1, x), z3.SignExt(1, y)) != z3.SignExt(1, op(x, y))

    def solve(claim):
        s = z3.Solver()
        s.set("timeout", 20000)
        s.add(z3.Not(claim))
        r = s.check()
        return None if r == z3.unsat else str(s.model()) if r == z3.sat else "solver returned unknown"
    check("z3 Int64 add overflow predicate", solve(add == wide(lambda a, b: a + b)))
    check("z3 Int64 sub overflow predicate", solve(sub == wide(lambda a, b: a - b)))
    check("z3 UInt64 add overflow predicate", solve(z3.UGT(x, ~y) == z3.ULT(x + y, x)))
    check("z3 Int64 saturating add picks the right bound",
          solve(z3.Implies(add, z3.If(x + y > x, lo, hi) == z3.If(y > 0, hi, lo))))
    check("z3 one unsigned compare guards shift counts", solve(z3.UGE(y, 64) == z3.Or(y < 0, y >= 64)))
    control("z3 signed compare alone guards shift counts", solve(z3.UGE(y, 64) == (y >= 64)))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cjcj", default="/tmp/wt_cjcj_integrated", metavar="DIR")
    cjcj = ap.parse_args().cjcj
    proof1()
    proof2(cjcj)
    proof3()
    proof4()
    z3_part()
    anchors(cjcj)
    for f in FINDS:
        print("[FIND]", f)
    print(f"== {'FAILED: ' + ', '.join(FAILS) if FAILS else 'ALL PASS'}; {len(FINDS)} finding(s)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
