#!/usr/bin/env python3
"""Bounded and exact proofs for the CHIR optimizer (packages/chir/src/opt).

Each proof transcribes the decision rule of the real pass, compares it with an
independent concrete semantics, and requires a deliberately broken rule to be
caught. The rules are models: anchors.json only checks that the modelled
functions still exist. Pure Python decides the exit code. z3, when installed,
repeats the 64-bit range claims.
"""
import argparse
import itertools
import json
import pathlib
import re
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
OPT = "packages/chir/src/opt/"
FAILS, FINDS = [], []


def check(name, bad, detail=""):
    print(f"[{'PASS' if bad is None else 'FAIL'}] {name}" + (f" ({detail})" if detail else ""))
    if bad is not None:
        FAILS.append(name)
        print(f"       counterexample: {bad}")


def control(name, bad):
    print(f"[{'PASS' if bad is not None else 'FAIL'}] negative control: {name}: "
          + (f"caught by {bad}" if bad is not None else "NOT caught"))
    if bad is None:
        FAILS.append("control " + name)


def source(root, rel):
    try:
        return (root / rel).read_text(encoding="utf-8")
    except OSError:
        return None


# ---------------------------------------------------------------- proof 1
class Num:
    """ArenaNumber: rank = (bits & mask) ^ sign, so rank order is numeric order."""

    def __init__(self, w, signed):
        self.w, self.mask, self.sign = w, (1 << w) - 1, (1 << (w - 1)) if signed else 0
        self.min, self.max = -self.sign, self.mask - self.sign

    def bits(self, rank):
        raw = rank ^ self.sign
        return raw | (((1 << 64) - 1) ^ self.mask) if raw & self.sign else raw

    def value(self, rank):  # oracle: two's complement decoding, not used by the rules
        raw = rank ^ self.sign
        return raw - (1 << self.w) if self.sign and raw >> (self.w - 1) else raw


def index_target(n, lo, hi, length, bug=None):
    if n.w <= 1:
        return None
    nonneg = lo >= n.sign or bug == "sign"
    if hi < n.sign or (lo >= n.sign and n.bits(lo) >= length):
        return 1
    if nonneg and n.bits(hi) < length:
        return 0
    return None


def index_bad(widths, bug=None):
    for w, signed in itertools.product(widths, (True, False)):
        n = Num(w, signed)
        for lo in range(n.mask + 1):
            for hi in range(lo, n.mask + 1):
                vals = [n.value(r) for r in range(lo, hi + 1)]
                for length in range(n.mask + 3):
                    t = index_target(n, lo, hi, length, bug)
                    if t is None:
                        continue
                    for v in vals:
                        if (0 <= v < length) != (t == 0):
                            return dict(width=w, signed=signed, values=(vals[0], vals[-1]), length=length,
                                        target=t, index=v)
    return None


ARITH = {"ADD": lambda a, b: a + b, "SUB": lambda a, b: a - b, "MUL": lambda a, b: a * b, "NEG": lambda a, b: -a}


def overflow_bad(w, signed, op, bug=None):
    """ProvesNoOverflow: True must mean no input pair in the box traps."""
    n = Num(w, signed)
    size = n.mask + 1
    if op in ARITH:
        def trap(a, b):
            return not n.min <= ARITH[op](a, b) <= n.max
    else:
        def trap(a, b):  # LLVM sdiv and srem are undefined for both cases
            return b == 0 or (signed and a == n.min and b == -1)
    grid = [[trap(n.value(i), n.value(j)) for j in range(size)] for i in range(size)]
    pre = [[0] * (size + 1) for _ in range(size + 1)]
    for i in range(size):
        for j in range(size):
            pre[i + 1][j + 1] = pre[i][j + 1] + pre[i + 1][j] - pre[i][j] + grid[i][j]
    boxes = [(a, b) for a in range(size) for b in range(a, size)]
    for xl, xh in boxes:
        for yl, yh in ([(xl, xh)] if op == "NEG" else boxes):
            if op in ("DIV", "MOD"):
                if yl <= n.sign <= yh:
                    ok = False
                else:
                    ok = (n.sign == 0 or xl != 0 or yl > n.sign - 1 or yh < n.sign - 1 or bug == "min")
            elif bug == "low":  # only one corner checked
                ok = not grid[xl][yl]
            else:
                ok = not any(grid[a][b] for a in (xl, xh) for b in (yl, yh))
            if not ok:
                continue
            if op == "NEG":
                hit = any(grid[a][0] for a in range(xl, xh + 1))
            else:
                hit = pre[xh + 1][yh + 1] - pre[xl][yh + 1] - pre[xh + 1][yl] + pre[xl][yl]
            if hit:
                return dict(op=op, width=w, signed=signed, x=(n.value(xl), n.value(xh)), y=(n.value(yl), n.value(yh)))
    return None


def interval_bad(w, signed):
    """Evaluate: a non-Top ADD/SUB/MUL result interval contains every result."""
    n = Num(w, signed)
    vals = [n.value(r) for r in range(n.mask + 1)]
    boxes = [(a, b) for i, a in enumerate(vals) for b in vals[i:]]
    for xl, xh in boxes:
        for yl, yh in boxes:
            for op in ("ADD", "SUB", "MUL"):
                f = ARITH[op]
                ends = ([f(xl, yl), f(xh, yh)] if op == "ADD" else [f(xl, yh), f(xh, yl)] if op == "SUB"
                        else [f(a, b) for a in (xl, xh) for b in (yl, yh)])
                if any(not n.min <= e <= n.max for e in ends):
                    continue  # Top
                for x in range(xl, xh + 1):
                    for y in range(yl, yh + 1):
                        if not min(ends) <= f(x, y) <= max(ends):
                            return (op, (xl, xh), (yl, yh), x, y)
    return None


def fm_unsat(cons):
    """Fourier-Motzkin over the rationals. Each row means sum(c*v) + row[''] <= 0.
    No rational solution implies no integer solution, so True is a proof."""
    rows = [dict(c) for c in cons]
    for v in sorted({k for r in rows for k in r if k}):
        up = [r for r in rows if r.get(v, 0) > 0]
        dn = [r for r in rows if r.get(v, 0) < 0]
        rows = [r for r in rows if not r.get(v, 0)]
        for a, b in itertools.product(up, dn):
            ka, kb = -b[v], a[v]
            rows.append({k: ka * a.get(k, 0) + kb * b.get(k, 0) for k in set(a) | set(b) if k != v})
    return any(r.get("", 0) > 0 for r in rows)


def le(a, b, k=0):
    """a + k <= b, where a and b are dicts of coefficients."""
    out = dict(a)
    for key, c in b.items():
        out[key] = out.get(key, 0) - c
    out[""] = out.get("", 0) + k
    return out


def linear_claims(w, bug=False):
    """The linear range claims at full width, as systems that must be infeasible."""
    out = []
    for signed in (True, False):
        lo, hi = (-(1 << (w - 1)), (1 << (w - 1)) - 1) if signed else (0, (1 << w) - 1)
        c = {"lo": {"": lo}, "hi": {"": hi}, "0": {"": 0}, "1": {"": 1}}
        x, y, L = {"x": 1}, {"y": 1}, {"len": 1}
        xl, xh, yl, yh = {"xl": 1}, {"xh": 1}, {"yl": 1}, {"yh": 1}
        box = [le(xl, x), le(x, xh), le(yl, y), le(y, yh), le(c["lo"], xl), le(xh, c["hi"]),
               le(c["lo"], yl), le(yh, c["hi"]), le(c["0"], L)]
        tag = f"i{w}" if signed else f"u{w}"
        keep = box + [le(xh, L, 1)] + ([] if bug else [le(c["0"], xl)])
        out += [(tag + " index kept, x < 0", keep + [le(x, c["0"], 1)]),
                (tag + " index kept, x >= len", keep + [le(L, x)]),
                (tag + " always out, high", box + [le(c["0"], xl), le(L, xl), le(x, L, 1)]),
                (tag + " always out, negative", box + [le(xh, c["0"], 1), le(c["0"], x)])]
        add, sub = {"x": 1, "y": 1}, {"x": 1, "y": -1}
        out += [(tag + " add high", box + [le({"xh": 1, "yh": 1}, c["hi"]), le(c["hi"], add, 1)]),
                (tag + " add low", box + [le(c["lo"], {"xl": 1, "yl": 1}), le(add, c["lo"], 1)]),
                (tag + " sub high", box + [le({"xh": 1, "yl": -1}, c["hi"]), le(c["hi"], sub, 1)]),
                (tag + " sub low", box + [le(c["lo"], {"xl": 1, "yh": -1}), le(sub, c["lo"], 1)]),
                (tag + " neg high", box + [le({"xl": -1}, c["hi"]), le(c["hi"], {"x": -1}, 1)]),
                (tag + " neg low", box + [le(c["lo"], {"xh": -1}), le({"x": -1}, c["lo"], 1)]),
                (tag + " divisor above zero", box + [le(c["1"], yl), le(y, c["0"])]),
                (tag + " divisor below zero", box + [le(yh, c["0"], 1), le(c["0"], y)]),
                (tag + " dividend above MIN", box + [le(c["lo"], xl, 1), le(x, c["lo"])])]
    return out


def proof1():
    print("== Proof 1: range analysis and check elimination (ArenaRangeAnalysis.cj, ArenaRangePropagation.cj)")
    check("IndexTarget removes a bounds check only when every index is in bounds", index_bad((2, 3, 4, 5)),
          "all intervals and lengths, widths 2..5")
    bad = None
    for signed, op in itertools.product((True, False), ("ADD", "SUB", "MUL", "NEG", "DIV", "MOD")):
        bad = bad or overflow_bad(4, signed, op)
    check("ProvesNoOverflow is sound for ADD SUB MUL NEG DIV MOD", bad, "all interval pairs, i4 and u4")
    check("Evaluate intervals contain every ADD SUB MUL result", interval_bad(3, True) or interval_bad(3, False),
          "all interval pairs, i3 and u3")
    claims = linear_claims(64)
    check("the linear claims hold exactly at 64 bits", next((n for n, s in claims if not fm_unsat(s)), None),
          f"Fourier-Motzkin, {len(claims)} infeasible systems, MUL not included")
    control("IndexTarget without r.lo >= sign", index_bad((3,), "sign"))
    control("64-bit bounds claim without 0 <= lo", next((n for n, s in linear_claims(64, True) if not fm_unsat(s)), None))
    control("DIV rule without the MIN / -1 exclusion", overflow_bad(4, True, "DIV", "min"))
    control("ADD rule that checks one corner", overflow_bad(4, True, "ADD", "low"))


# ---------------------------------------------------------------- proof 2
def hierarchies(n):
    """(parent, final, closed, abstract, defines, mfinal) for each class; class 0 is the root."""
    flags = [f for f in itertools.product((False, True), repeat=5)
             if not (f[0] and f[2]) and not (f[4] and not f[3])]
    for parents in itertools.product(*[range(i) for i in range(1, n)]):
        parents = (None,) + parents
        for fs in itertools.product(flags, repeat=n):
            if any(p is not None and fs[p][0] for p in parents):
                continue  # a final class has no subclass
            h = [(parents[i],) + fs[i] for i in range(n)]
            ok = True
            for i in range(n):
                t = exact(h, i)
                if t is None and not h[i][3]:
                    ok = False  # a concrete class must have an implementation
                p = h[i][0]
                if h[i][4] and p is not None:
                    up = exact(h, p)
                    if up is not None and h[up][5]:
                        ok = False  # overriding a final method is rejected by sema
            if ok:
                yield h


def exact(h, c):
    while c is not None:
        if h[c][4]:
            return c
        c = h[c][0]
    return None


def below(h, r):
    out = []
    for i in range(len(h)):
        c = i
        while c is not None and c != r:
            c = h[c][0]
        if c == r:
            out.append(i)
    return out


def resolve(h, r, concrete, bug=None):
    """ArenaDispatchTables.Resolve for a plain non-generic class cone."""
    if concrete or h[r][1]:
        return exact(h, r)
    m = exact(h, r)
    if m is not None and h[m][5]:  # NonOverridableTarget
        return m
    if not h[r][2]:
        return None
    target = None
    for c in below(h, r):
        if not h[c][1] and not h[c][2] and bug != "open":
            return None
        if h[c][3]:
            continue
        t = exact(h, c)
        if t is None or (target is not None and t != target and bug != "first"):
            return None
        target = t if target is None else target
    return target


def dynamic_targets(h, r, concrete):
    """Every method a run can reach, including subclasses another package may add."""
    if concrete:
        return {exact(h, r)}
    out = set()
    for c in below(h, r):
        if not h[c][3]:
            out.add(exact(h, c))
        if not h[c][1] and not h[c][2]:
            m = exact(h, c)
            out.add(m if m is not None and h[m][5] else ("external", c))
    return out


def devirt_bad(hs, bug=None, complete=False):
    for h in hs:
        for r in range(len(h)):
            for concrete in ((False, True) if not h[r][3] else (False,)):
                t, real = resolve(h, r, concrete, bug), dynamic_targets(h, r, concrete)
                if t is not None and not real <= {t}:
                    return dict(classes=h, receiver=r, concrete=concrete, resolved=t, reachable=real)
                known = concrete or h[r][1] or all(h[c][1] or h[c][2] for c in below(h, r))
                if complete and known and len(real) == 1 and t is None:
                    return dict(classes=h, receiver=r, missed=real)
    return None


def proof2():
    print("== Proof 2: devirtualization (ArenaDevirtualization.cj Resolve)")
    hs = [h for n in (1, 2, 3) for h in hierarchies(n)]
    check("a resolved target is the only dynamic target, even with external subclasses", devirt_bad(hs),
          f"{len(hs)} hierarchies of up to 3 classes")
    check("exact, final and fully closed monomorphic receivers do resolve", devirt_bad(hs, complete=True))
    control("open descendants ignored", devirt_bad(hs, "open"))
    control("first override wins", devirt_bad(hs, "first"))
    print("[NOTE] not modelled: interface diamonds, generic instances, extensions (Resolve gives up on them), private-name rule")


# ---------------------------------------------------------------- proof 3
STRATS = {1: "CHECKED", 2: "WRAPPING", 3: "THROWING", 4: "SATURATING"}
PURE = set("CONSTANT TUPLE FIELD VARRAY LAMBDA GET_ELEMENT_REF NOT BITNOT BITAND BITOR BITXOR AND OR LT LE GT GE "
           "EQUAL NOTEQUAL LOAD CLASS_STATIC_CAST".split())


def match_arms(text, func):
    """Read the arms of the first match in a Cangjie function: opcode -> rule text."""
    start = text.index("func " + func + "(")
    body = re.sub(r"//[^\n]*", "", text[start:start + 6000])
    body = body[body.index("match (kind) {"):]
    end = re.search(r"case _ =>\s*false", body)
    arms = {}
    for m in re.finditer(r"case ([^=]*?)=>(.*?)(?=\n\s*case )", body[:end.start() + 6], re.S):
        for op in re.findall(r"ExprKind\.(\w+)", m.group(1)):
            arms[op] = " ".join(m.group(2).split())
    return arms


def is_dead(arms, op, strat, never, rune):
    """Evaluate one parsed arm for an expression whose result is unused."""
    rule = arms.get(op, "false")
    if rule in ("true", "false"):
        return rule == "true"
    if "!= 3u64" in rule:
        return strat != 3 and not ("TYPE_RUNE" in rule and rune)
    if "NEVER_OVERFLOW" in rule:
        return (never or ("WRAPPING" in rule and strat in (2, 4))) and not ("TYPE_RUNE" in rule and rune)
    if "ALLOCATE" in rule:
        return True
    raise ValueError(f"unrecognised rule for {op}: {rule}")


def wrap(v, w=3):
    v &= (1 << w) - 1
    return v - (1 << w) if v >> (w - 1) else v


def run_op(op, strat, rune, a, b, w=3):
    """Concrete meaning at i3: the result, or None for a trap."""
    lo, hi = -(1 << (w - 1)), (1 << (w - 1)) - 1
    if op in ("DIV", "MOD"):
        if b == 0 or (a == lo and b == -1 and op == "DIV" and strat == 3):
            return None
        q = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
        return wrap(q if op == "DIV" else a - q * b)
    if op in ("LSHIFT", "RSHIFT"):
        return None if not 0 <= b < w else wrap(a << b if op == "LSHIFT" else a >> b)
    if op == "NUMERIC_CAST":  # i3 to i2; a Rune target also has a range check
        return None if (rune and a < 0) or (strat == 3 and not -2 <= a <= 1) else wrap(a, 2)
    v = {"ADD": a + b, "SUB": a - b, "MUL": a * b, "NEG": -a, "EXP": a ** max(b, 0)}[op]
    if lo <= v <= hi:
        return v
    return None if strat == 3 else (max(lo, min(hi, v)) if strat == 4 else wrap(v))


TRAPPING = ("ADD", "SUB", "MUL", "NEG", "EXP", "DIV", "MOD", "LSHIFT", "RSHIFT", "NUMERIC_CAST")


def rule_bad(arms):
    for op in sorted(set(arms) | set(TRAPPING)):
        if op not in TRAPPING:
            if arms[op] != "false" and op not in PURE:
                return f"{op} can be deleted but has an effect"
            continue
        for strat, never, rune in itertools.product(STRATS, (False, True), (False, True)):
            if (rune and op != "NUMERIC_CAST") or not is_dead(arms, op, strat, never, rune):
                continue
            for a, b in itertools.product(range(-4, 4), repeat=2):
                # NEVER_OVERFLOW is the fact proved in proof 1, so it is assumed here.
                if run_op(op, strat, rune, a, b) is None and not never:
                    return dict(op=op, strategy=STRATS[strat], rune=rune, a=a, b=b)
    return None


MENU = [("ADD", 3), ("ADD", 2), ("DIV", 2), ("MUL", 3), ("LT", 0), ("LOAD", 0), ("STORE", 0)]


def execute(prog, ret, x, y, taken, w=2):
    """Diamond: v0 in entry, v1 or v2 in an arm, v3 in the join. Returns the observable trace."""
    vals, mem, trace = {}, 1, []
    for i in (0, 1 if taken else 2, 3):
        ins = prog[i]
        if ins is None:
            continue
        (op, strat), use = ins
        a, b = (vals[0] if use else x), y
        if op == "STORE":
            mem = a
            trace.append(("store", a))
            vals[i] = 0
        elif op in ("LOAD", "LT"):
            vals[i] = mem if op == "LOAD" else int(a < b)
        else:
            r = run_op(op, strat, False, a, b, w)
            if r is None:
                return trace + ["trap " + op]
            vals[i] = r
    return trace + [("return", vals.get(ret))]


def dce(prog, ret, arms):
    """RunDeadCodeElimination: delete unused dead results until nothing changes."""
    prog, changed = list(prog), True
    while changed:
        changed = False
        for i, ins in enumerate(prog):
            used = i == ret or (i == 0 and any(p and p[1] for p in prog[1:]))
            if ins and not used and is_dead(arms, ins[0][0], ins[0][1], False, False):
                prog[i], changed = None, True
    return prog


def cfg_bad(arms, count=None):
    uses = [(m, u) for m in MENU for u in (False, True)]
    arm = [(m, True) for m in MENU]
    total = 0
    for prog in itertools.product([(m, False) for m in MENU], arm, arm, uses):
        for ret in (0, 3):
            total += 1
            new = dce(prog, ret, arms)
            if list(prog) == new:
                continue
            for x, y, t in itertools.product(range(-2, 2), range(-2, 2), (True, False)):
                before, after = execute(prog, ret, x, y, t), execute(new, ret, x, y, t)
                if before != after:
                    return dict(program=prog, returns=f"v{ret}", x=x, y=y, before=before, after=after)
    if count is not None:
        count.append(total)
    return None


def proof3(cjcj):
    print("== Proof 3: dead code elimination (ArenaSmallOpts.cj IsDead, ArenaCFGSimplify.cj ArenaDeadIfUnused)")
    arms = {}
    for func, rel in (("IsDead", "ArenaSmallOpts.cj"), ("ArenaDeadIfUnused", "ArenaCFGSimplify.cj")):
        text = source(cjcj, OPT + rel)
        try:
            arms[func] = match_arms(text, func)
            assert len(arms[func]) >= 20, f"only {len(arms[func])} opcodes parsed"
            check(f"{func}: every deletable opcode is free of traps and effects", rule_bad(arms[func]),
                  f"{len(arms[func])} opcodes read from source, all i3 operands")
            n = []
            bad = cfg_bad(arms[func], n)
            check(f"{func}: the trace is unchanged on every diamond program", bad, f"{n[0] if n else 0} programs, all i2 inputs")
        except (TypeError, ValueError, AssertionError, AttributeError) as e:
            check(f"{func} can be read from source", repr(e))
    base = arms.get("IsDead", {op: "true" for op in PURE})
    control("DIV treated as pure", rule_bad({**base, "DIV": "true"}))
    control("throwing ADD deleted", cfg_bad({**base, "ADD": "true"}))
    control("STORE deleted", cfg_bad({**base, "STORE": "true"}))
    if "IsDead" in arms and arms["IsDead"].get("LOAD") == "true" and "ALLOCATE" in arms["ArenaDeadIfUnused"].get("LOAD", ""):
        print("[NOTE] IsDead deletes every unused LOAD, while ArenaDeadIfUnused keeps loads that are not from a local"
              " allocation because they may be volatile or weak. No wrong result was derived from this difference.")


# ---------------------------------------------------------------- proof 4
UNKNOWN, ANY = ("?", None), "any"


class Escape:
    """ArenaEscapeGraph for straight-line code: Seed, Visit, Read, Write, Propagate, State."""

    def __init__(self, allocs, params, prog, types=None, bug=None):
        self.params, self.bug, self.types = set(params), bug, types or {}
        self.origins, self.contents, self.fields = {}, {}, {}
        self.heap, self.returned, self.effects, self.caller = set(), set(), {}, set()
        for v in list(allocs) + list(params):
            self.origins[v] = {(v, None)}
        while True:
            before = self.size()
            for ins in prog:
                self.visit(ins)
            self.propagate()
            if self.size() == before or bug == "once":
                break

    def size(self):
        maps = (self.origins, self.contents, self.fields, self.effects)
        return [sum(map(len, m.values())) for m in maps] + [len(self.heap), len(self.returned), len(self.caller)]

    def org(self, v):
        return self.origins.setdefault(v, set())

    def project(self, place, f, base):
        if place == UNKNOWN or place[1] is not None:
            return place
        same = self.types.get(place[0]) == self.types.get(base)
        return (place[0], f if same else ANY)

    def visit(self, ins):
        op = ins[0]
        if op == "store":  # STORE_ELEMENT_REF src, base, field
            _, src, base, f = ins
            for o in list(self.org(base)):
                if o == UNKNOWN:
                    self.mark(self.heap, src)
                    continue
                root, idx = self.project(o, f, base)
                into = self.contents.setdefault(root, set()) if idx == ANY else self.fields.setdefault((root, idx), set())
                into |= self.org(src)
                if root in self.params:
                    self.caller |= self.org(src)
                    for s in self.org(src) - {UNKNOWN}:
                        self.effects.setdefault(s[0], set()).add((root, idx))
        elif op in ("field", "load"):  # Read, with and without a projection
            _, res, base, f = ins
            for o in list(self.org(base)):
                if o == UNKNOWN:
                    self.org(res).add(UNKNOWN)
                    continue
                root, idx = self.project(o, f, base) if op == "field" else o
                self.org(res).update(self.contents.get(root, ()))
                for (r, i), c in list(self.fields.items()):
                    if r == root and (i == idx or idx in (None, ANY)):
                        self.org(res).update(c)
                if root in self.heap:
                    self.org(res).add(UNKNOWN)
                if root in self.params:
                    self.org(res).update({UNKNOWN, (root, None)} | self.caller)
        elif op == "global":  # the global address has origin UNKNOWN
            self.mark(self.heap, ins[1])
        elif op == "return":
            self.mark(self.returned, ins[1])

    def mark(self, group, v):
        group.update(o[0] for o in self.org(v) if o != UNKNOWN)

    def propagate(self):
        if self.bug == "contents":
            return
        held = [(r, c) for r, c in self.contents.items()] + [(r, c) for (r, _), c in self.fields.items()]
        for root, places in held:
            for child in [p[0] for p in places if p != UNKNOWN]:
                for group in (self.heap, self.returned):
                    if root in group:
                        group.add(child)
                if self.effects.get(root):
                    self.effects.setdefault(child, set()).update(self.effects[root])

    def local(self, v):
        return v not in self.heap and v not in self.returned and not self.effects.get(v)


def heap_escapes(prog):
    """Concrete run. Returns the objects reachable from a global, the result or caller memory."""
    regs, heap = {"a": "a", "b": "b", "q": "Q"}, {("Q", 0): "X", ("Q", 1): "X", ("X", 0): "Q", ("X", 1): "X"}
    roots = []
    for ins in prog:
        if ins[0] == "store":
            base, src = regs[ins[2]], regs[ins[1]]
            if base is None:
                break
            heap[(base, ins[3])] = src
        elif ins[0] == "field":
            base = regs[ins[2]]
            if base is None:
                break
            regs[ins[1]] = heap.get((base, ins[3]))
        else:
            roots.append(regs[ins[1]])
    # Q's identity counts as captured only when something other than its initial owner holds it.
    holders = set(roots) | {v for (o, f), v in heap.items() if o in ("Q", "X") and (o, f) != ("X", 0)}
    if heap[("X", 0)] != "Q":
        holders.add(heap[("X", 0)])
    seen, todo = set(), [h for h in holders if h]
    while todo:
        o = todo.pop()
        if o in seen:
            continue
        seen.add(o)
        todo += [v for (h, f), v in heap.items() if h == o and v and not (h == "X" and f == 0 and v == "Q")]
    return seen


def programs(k, fields):
    """All programs of length k; a load defines r and later instructions may use it."""
    def step(i, regs):
        out = [("store", s, d, f) for s in regs for d in regs for f in fields]
        out += [("field", f"r{i}", d, f) for d in regs for f in fields]
        return out + [("global", s) for s in regs] + [("return", s) for s in regs]

    def go(i, regs, acc):
        if i == k:
            yield acc
            return
        for ins in step(i, regs):
            if i == k - 1 and ins[0] == "field":
                continue  # a trailing load is not observable
            yield from go(i + 1, regs + ((ins[1],) if ins[0] == "field" else ()), acc + (ins,))
    yield from go(0, ("a", "b", "q"), ())


def escape_bad(progs, bug=None, count=None):
    n = 0
    for prog in progs:
        n += 1
        facts, out = Escape("ab", "q", prog, bug=bug), heap_escapes(prog)
        for v, o in (("a", "a"), ("b", "b"), ("q", "Q")):
            if o in out and facts.local(v):
                return dict(program=prog, object=v, analysis="does not escape", heap="escapes")
    if count is not None:
        count.append(n)
    return None


def level_probe(cjcj):
    """LOAD of a struct slot gives the origins of its fields; each later FIELD steps down once more.

    Source shape, with q a class D object, struct S { f: C }, struct T { s: S }, class C { x: D }:
        let o = C(D()); var t = T(S(o)); if (c) { t = T(S(o)) }
        let v = t; let w = v.s; let r = w.f; r.x = q; return o
    The branch keeps scalar replacement from removing the slots.
    """
    text = source(cjcj, OPT + "ArenaEscapeAnalysis.cj") or ""
    if ("case ExprKind.LOAD | ExprKind.UNBOX_TO_VALUE =>" not in text
            or "case ExprKind.FIELD | ExprKind.FIELD_BY_NAME =>" not in text):
        print("[NOTE] LOAD/FIELD arms of ArenaEscapeGraph.Visit changed, struct probe skipped")
        return
    types = {"ss": "S", "vs": "S", "w": "S", "ts": "T", "v": "T", "o": "C", "r": "C", "m": "D", "q": "D"}
    build = (("store", "m", "o", 0), ("store", "o", "ss", 0), ("load", "vs", "ss", None))
    nest = (("store", "vs", "ts", 0), ("load", "v", "ts", None), ("field", "w", "v", 0))
    end = (("store", "q", "r", 0), ("return", "o"))
    allocs = ("ss", "ts", "o", "m")
    direct = Escape(allocs, "q", build + (("store", "q", "o", 0), ("return", "o")), types)
    one = Escape(allocs, "q", build + (("field", "r", "vs", 0),) + end, types)
    two = Escape(allocs, "q", build + nest + (("field", "r", "w", 0),) + end, types)
    lost = Escape(allocs, "", build + (("field", "r", "vs", 0), ("global", "r")), types)
    # Concretely r is o in every variant, so q (or o, in the last one) always escapes.
    print(f"       probe, q reported non-capturing: direct store={direct.local('q')}, one struct={one.local('q')},"
          f" nested structs={two.local('q')}")
    if lost.local("o"):
        print("[NOTE] with one struct, o itself stays NoEscape when r is stored to a global. Its only non-test reader found is"
              " ArenaScalarReplacement.cj, and no wrong rewrite was derived from it.")
    if two.local("q"):
        FINDS.append(
            "chir: packages/chir/src/opt/ArenaEscapeAnalysis.cj ArenaEscapeGraph.Visit/Read lose indirection levels when a"
            " struct value is loaded and then projected.\n"
            "       o = C(D()); t = T(S(o)); v = LOAD t; w = FIELD v,[0]; r = FIELD w,[0]; STORE_ELEMENT_REF q, r, [0]; return o\n"
            "       LOAD already gives Origins(v) = {o}. Each FIELD then reads the contents of the previous object, so"
            " Origins(w) = {D()} and Origins(r) = {}.\n"
            "       The store of q is dropped and IsNonCapturing(q) is true, although the returned o holds q.\n"
            "       SetEscapeAttributes (packages/codegen/src/ArenaCGModuleDeclarations.cj) then emits captures(none) for q.\n"
            "       Seen in real output: cjcj 1.2.0-alpha.20260721165458 from /tmp/final_stack_v5 (built 12-30, revision unknown)"
            " at -O2 marks q captures(none)\n"
            "       in a private function of this shape, and not in the direct or one-struct variants. No wrong program"
            " result was observed.")


def proof4(cjcj):
    print("== Proof 4: escape analysis (ArenaEscapeAnalysis.cj ArenaEscapeGraph)")
    n = []
    bad = escape_bad(programs(3, (0, 1)), count=n)
    check("NoEscape objects and non-capturing parameters never reach a global, result or caller object", bad,
          f"{n[0] if n else 0} programs, 2 allocations, 1 parameter, 2 fields")
    n = []
    tail = (p for p in programs(4, (0,)) if p[0][0] == "store" and p[3][0] in ("global", "return"))
    check("the same with one more step", escape_bad(tail, count=n), f"{n[0] if n else 0} programs, 1 field")
    control("no propagation into contents", escape_bad(programs(2, (0,)), "contents"))
    control("one pass instead of a fixpoint", escape_bad(programs(3, (0,)), "once"))
    print("[NOTE] covers references to class objects in straight-line code; struct values are excluded and probed below."
          " Closures, calls, regions and budgets are not modelled.")
    level_probe(cjcj)


# ---------------------------------------------------------------- LLVM IR, anchors, z3
def llvm_eval(body, args):
    """Evaluate straight-line i8/i1 IR. Returns an unsigned value, or 'ub' / 'poison'."""
    env = dict(args)

    def val(t):
        return env[t] if t[0] == "%" else {"true": 1, "false": 0}.get(t, None) if t in ("true", "false") else int(t) & 255

    def s(v):
        return v - 256 if v > 127 else v
    for line in body:
        if line.startswith("ret "):
            return val(line.split()[-1])
        dst, rhs = [p.strip() for p in line.split("=", 1)]
        tok = rhs.replace(",", "").split()
        if tok[0] == "icmp":
            a, b = val(tok[3]), val(tok[4])
            p = tok[1]
            if p[0] == "s":
                a, b = s(a), s(b)
            r = {"eq": a == b, "ne": a != b, "lt": a < b, "le": a <= b, "gt": a > b, "ge": a >= b}[p[-2:]]
            env[dst] = int(r)
        elif tok[0] == "select":
            env[dst] = val(tok[4] if val(tok[2]) else tok[6])
        else:
            a, b = val(tok[-2]), val(tok[-1])
            if tok[0] in ("urem", "srem", "udiv", "sdiv") and (b == 0 or (tok[0][0] == "s" and s(a) == -128 and s(b) == -1)):
                return "ub"
            if tok[0] in ("add", "sub", "mul"):
                f = ARITH[tok[0].upper()]
                if "nsw" in tok and not -128 <= f(s(a), s(b)) <= 127:
                    return "poison"
                env[dst] = f(a, b) & 255
            elif tok[0] in ("urem", "udiv"):
                env[dst] = a % b if tok[0] == "urem" else a // b
            elif tok[0] in ("srem", "sdiv"):
                x, y = s(a), s(b)
                q = abs(x) // abs(y) * (1 if (x < 0) == (y < 0) else -1)
                env[dst] = (q if tok[0] == "sdiv" else x - q * y) & 255
            else:
                env[dst] = {"and": a & b, "or": a | b, "xor": a ^ b, "lshr": a >> b}[tok[0]]
    return "ub"


def ll_pairs(path):
    funcs = {}
    for m in re.finditer(r"define \w+ @(\w+)\(([^)]*)\) \{\n(.*?)\n\}", path.read_text(), re.S):
        lines = [x.split(";")[0].strip() for x in m.group(3).splitlines()]
        funcs[m.group(1)] = (re.findall(r"%\w+", m.group(2)), [x for x in lines if x])
    return [(n, funcs[n], funcs["tgt" + n[3:]]) for n in funcs if n.startswith("src")]


def llvm_part():
    print("== LLVM IR cases")
    for name in ("chir_range_bounds_elim.ll", "chir_algebraic_identities.ll"):
        path = HERE / name
        tool = shutil.which("llvm-as")
        if tool:
            r = subprocess.run([tool, "-o", "/dev/null", str(path)], capture_output=True, text=True)
            check(f"llvm-as accepts {name}", r.stderr.strip() or "error" if r.returncode else None)
        else:
            print(f"[SKIP] llvm-as not found, {name} not assembled")
        for fn, (params, src), (_, tgt) in ll_pairs(path):
            bad = None
            for vals in itertools.product(range(256), repeat=len(params)):
                a = llvm_eval(src, zip(params, vals))
                b = llvm_eval(tgt, zip(params, vals))
                if a not in ("ub", "poison") and a != b:
                    bad = dict(zip(params, vals), src=a, tgt=b)
                    break
            (control if "_neg" in fn else check)(f"{name} @{fn} refines to @tgt{fn[3:]}", bad)


def anchors(cjcj):
    print("== Anchors")
    missing = []
    data = json.loads((HERE / "anchors.json").read_text())
    for a in data["anchors"]:
        text = source(cjcj, a["file"])
        missing += [f"{a['file']}: {s}" for s in a["symbols"] if text is None or s not in text]
    check("every anchor exists in the source tree", missing or None, f"{len(data['anchors'])} files")


def z3_part():
    try:
        import z3
    except ImportError:
        print("== z3 not installed: the pure Python results above stand on their own")
        return
    try:
        lo, hi, r, n = z3.BitVecs("lo hi r n", 64)
        sign = z3.BitVecVal(1 << 63, 64)
        inside = z3.And(z3.ULE(lo, r), z3.ULE(r, hi))
        v = r ^ sign
        keep = z3.And(z3.UGE(lo, sign), z3.ULT(hi ^ sign, n))
        out = z3.Or(z3.ULT(hi, sign), z3.And(z3.UGE(lo, sign), z3.UGE(lo ^ sign, n)))
        ok = z3.And(v >= 0, z3.ULT(v, n))
        for name, claim in (("kept index is in bounds", z3.Implies(z3.And(inside, keep), ok)),
                            ("rejected index is out of bounds", z3.Implies(z3.And(inside, out), z3.Not(ok)))):
            solver = z3.Solver()
            solver.set("timeout", 60000)
            solver.add(z3.Not(claim))
            res = solver.check()
            if res == z3.unknown:
                print(f"[SKIP] z3 {name}: unknown")
            else:
                check(f"z3 i64 {name}", str(solver.model()) if res == z3.sat else None)
    except Exception as e:  # the pure Python path decides the result
        print(f"[WARN] z3 backend error ignored: {e!r}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cjcj", default="/tmp/wt_cjcj_integrated", help="cjcj source tree")
    cjcj = pathlib.Path(ap.parse_args().cjcj)
    proof1()
    proof2()
    proof3(cjcj)
    proof4(cjcj)
    llvm_part()
    anchors(cjcj)
    z3_part()
    for f in FINDS:
        print("[FIND]", f)
    print(f"== {'FAILED: ' + ', '.join(FAILS) if FAILS else 'ALL PASS'}; {len(FINDS)} finding(s)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
