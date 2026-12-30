#!/usr/bin/env python3
"""Bounded-exhaustive models of the CHIR closure / devirt / inline / fold guards.

Every suite is ONE model function `model(off)`, where `off` is the set of source
guards switched off.  `off = {}` must agree with an independently written reference
over the whole domain; switching off any single guard must produce a witness.  A
surviving mutant fails the run.  These are hand-written models of the cited source,
not extracted code: anchors.json detects drift of the text they were written from.
Paths are relative to packages/chir/src/opt.  Z3 is optional.
"""
import itertools, json, math, sys, time

SUITES, CASES = [], [0]
def suite(name, cite, guards):
    def deco(fn): SUITES.append((name, cite, guards, fn)); return fn
    return deco
def tick(n=1): CASES[0] += n

# ---------------------------------------------------------------- integers
M64 = (1 << 64) - 1
def cut(v, w): return v & ((1 << w) - 1)
def sext(v, w):
    v = cut(v, w); return v - (1 << w) if v >> (w - 1) else v
def rng(w, s): return (-(1 << (w-1)), (1 << (w-1)) - 1) if s else (0, (1 << w) - 1)
ARITH = ("ADD", "SUB", "MUL", "DIV", "MOD", "NEG")
def tdiv(a, b): q = abs(a) // abs(b); return q if (a < 0) == (b < 0) else -q
def exact(op, a, b):
    if op == "ADD": return a + b
    if op == "SUB": return a - b
    if op == "MUL": return a * b
    if op == "NEG": return -a
    if op == "DIV": return tdiv(a, b)
    return a - b * tdiv(a, b)

def reference(op, w, s, a, b, st, dst=None):
    """Language result: int, 'trap', or 'unspec' (NA strategy, overflow not specified here)."""
    lo, hi = rng(*(dst or (w, s))); dw, ds = dst or (w, s)
    if op in ("DIV", "MOD") and b == 0: return "trap"
    if op in ("SHL", "SHR"):
        if not 0 <= b < w: return "trap"
        if op == "SHR": return a // (1 << b)
        r = (a * (1 << b)) % (1 << w); return r - (1 << w) if s and r > hi else r
    if op in ("AND", "OR", "XOR"):
        r = sum(1 << i for i in range(w) if {"AND": min, "OR": max, "XOR": lambda p, q: p ^ q}[op](a >> i & 1, b >> i & 1))
        return r - (1 << w) if s and r > hi else r
    if op == "MOD" and st == "NA" and s and a == lo and b == -1: return "unspec"
    r = a if op == "CAST" else exact(op, a, b)
    if lo <= r <= hi: return r
    if st == "THROW": return "trap"
    if st == "NA": return "unspec"
    if st == "SAT": return hi if r > hi else lo
    r %= 1 << dw; return r - (1 << dw) if ds and r > hi else r

def fold(op, w, s, a, b, st, off=frozenset(), dst=None):
    """FoldInteger on 64-bit cells.  None = unknown.  OverflowChecker is taken by contract."""
    x, y = a & M64, b & M64
    checked = st not in ("WRAP", "SAT")
    dw, ds = dst or (w, s)
    if op in ("DIV", "MOD") and y == 0:
        if "div_zero" not in off: return None
        return 0
    if (op in ("DIV", "MOD") and st == "NA" and s and y == M64 and sext(x, 64) == -(1 << (w-1))
            and "na_min_neg1" not in off): return None
    if op == "AND": bits = x & y
    elif op == "OR": bits = x | y
    elif op == "XOR": bits = x ^ y
    elif op in ("SHL", "SHR"):
        if y >= w and "shift_range" not in off: return None
        y &= 63
        if op == "SHL": bits = x << y
        elif s and "arith_shift" not in off: bits = sext(x, 64) >> y
        else: bits = x >> y
        bits &= M64
    else:
        lo, hi = rng(dw, ds); va = sext(x, 64) if s else x; vb = sext(y, 64) if s else y
        r = va if op == "CAST" else exact(op, va, vb)
        over = not lo <= r <= hi
        if over and checked and "checked_overflow" not in off: return None
        bits = (hi if r > hi else lo) if over and st == "SAT" else r
        bits &= M64
    if "normalize" in off: return sext(bits, 64) if ds else bits
    return sext(bits, dw) if ds else cut(bits, dw)

def edge(w, s):
    lo, hi = rng(w, s)
    return sorted({v for v in (lo, lo+1, -w, -2, -1, 0, 1, 2, 3, 7, w-1, w, w+1, hi//2, hi//2+1, hi-1, hi) if lo <= v <= hi})
def int_domain():
    ops = ARITH + ("SHL", "SHR", "AND", "OR", "XOR"); sts = ("THROW", "WRAP", "SAT", "NA")
    for s in (True, False):
        lo, hi = rng(5, s)
        for op in ops:
            for st in sts:
                for a in range(lo, hi+1):
                    for b in range(lo, hi+1): yield op, 5, s, a, b, st
        for w in (8, 16, 32, 64):
            for op in ops:
                for st in sts:
                    for a in edge(w, s):
                        for b in edge(w, s): yield op, w, s, a, b, st
        lo, hi = rng(8, s)
        for op in ("ADD", "MUL", "DIV", "SHR"):
            for a in range(lo, hi+1):
                for b in range(lo, hi+1): yield op, 8, s, a, b, "THROW"

@suite("fold_integer_exact", "ArenaConstAnalysis.cj:169-216",
       ["div_zero", "na_min_neg1", "shift_range", "arith_shift", "checked_overflow", "normalize"])
def m_fold(off):
    for op, w, s, a, b, st in int_domain():
        tick(); got = fold(op, w, s, a, b, st, off); want = reference(op, w, s, a, b, st)
        if (got is None) != isinstance(want, str) or (got is not None and got != want):
            return f"{op} {'i' if s else 'u'}{w} {a},{b} {st}: fold={got} ref={want}"

@suite("fold_numeric_cast_exact", "ArenaConstAnalysis.cj:191-196", ["checked_overflow", "normalize"])
def m_cast(off):
    kinds = [(w, s) for w in (8, 16, 32, 64) for s in (True, False)]
    for (w, s), dst, st in itertools.product(kinds, kinds, ("THROW", "WRAP", "SAT", "NA")):
        for a in (range(rng(8, s)[0], rng(8, s)[1]+1) if w == 8 else edge(w, s)):
            tick(); got = fold("CAST", w, s, a, 0, st, off, dst); want = reference("CAST", w, s, a, 0, st, dst)
            if (got is None) != isinstance(want, str) or (got is not None and got != want):
                return f"cast {(w,s)}->{dst} {a} {st}: fold={got} ref={want}"

@suite("native_width_target_guard", "ArenaRulesCleanup.cj:405-414 + ArenaConstAnalysis.cj:126", ["native64_skip"])
def m_native(off):
    # The analysis evaluates IntNative at 64 bits; the target may be 32-bit (wasm32/arm32).
    for bits, s, op, st in itertools.product((64, 32), (True, False), ARITH + ("SHL", "SHR"), ("THROW", "WRAP", "SAT")):
        if bits != 64 and "native64_skip" not in off: tick(); continue
        for a, b in itertools.product(edge(bits, s), repeat=2):
            tick(); got = fold(op, 64, s, a, b, st); want = reference(op, bits, s, a, b, st)
            if got is not None and got != want:
                return f"{'Int' if s else 'UInt'}Native {op} {a},{b} {st} on {bits}-bit target: fold={got} ref={want}"

@suite("native_switch_both_widths", "ArenaConstAnalysis.cj:558-582", ["agree_at_32"])
def m_switch(off):
    def pick(cases, v, w): return next((i+1 for i, c in enumerate(cases) if cut(c, w) == cut(v, w)), 0)
    vals = (0, 1, 1 << 32, (1 << 32) + 1, M64, 0xffffffff)
    for cases in itertools.permutations(vals, 2):
        for v in vals:
            tick(); sel = pick(cases, v, 64)
            if "agree_at_32" not in off and sel != pick(cases, v, 32): continue
            for w in (64, 32):
                if sel != pick(cases, v, w): return f"cases={cases} selector={v}: arm {sel}, {w}-bit target takes {pick(cases, v, w)}"

@suite("algebraic_identities", "ArenaConstAnalysis.cj:509-539",
       ["same_operand_nonfloat", "zero_mul_integer_only", "exp_zero_needs_positive_rhs", "decisive_operand"])
def m_ident(off):
    ints = range(-16, 16); floats = (0.0, -0.0, 1.5, math.inf, -math.inf, math.nan)
    def same(p, q): return p == q or (p != p and q != q)
    for dom, isf in ((ints, False), (floats, True)):
        for x in dom:
            tick(6)
            if not isf or "same_operand_nonfloat" in off:
                for got, want, n in ((0, x - x, "x-x"), (True, x == x, "x==x"), (False, x != x, "x!=x"), (True, x <= x, "x<=x")):
                    if not same(got, want): return f"{n} x={x}: fold={got} ref={want}"
            if (not isf or "zero_mul_integer_only" in off) and not same(0, x * 0): return f"x*0 x={x}: fold=0 ref={x*0}"
            if not isf and x - tdiv(x, 1) != 0: return f"x%1 x={x}"
    for a, y in itertools.product(ints, range(8)):
        tick(); got = 1 if y == 0 and "exp_zero_needs_positive_rhs" not in off else a if a in (0, 1) else None
        if got is not None and got != a ** y: return f"{a}**{y}: fold={got} ref={a**y}"
    for op, l, r in itertools.product(("AND", "OR"), (True, False, None), (True, False, None)):
        dec = (op == "OR") != ("decisive_operand" in off); tick()
        if dec not in (l, r): continue
        for a, b in itertools.product((True, False), repeat=2):
            if l in (None, a) and r in (None, b) and dec != ((a and b) if op == "AND" else (a or b)): return f"{op} {l},{r}: fold={dec}, runtime {a},{b}"

@suite("sccp_join_and_trap_edges", "ArenaConstAnalysis.cj:33, :585-606, :678-691",
       ["join_conflict_to_unknown", "trap_needs_concrete", "trap_shift_range", "trap_na_divmod"])
def m_sccp(off):
    for a, b in itertools.product(("BOT", "TOP", 0, 1, 2), repeat=2):
        j = b if a == "BOT" else a if b == "BOT" or a == b else a if "join_conflict_to_unknown" in off else "TOP"; tick()
        for c in (a, b):
            if c != "BOT" and j != "TOP" and j != c: return f"join({a},{b})={j} loses {c}"
    lo, hi = rng(4, True); cells = ["TOP"] + list(range(lo, hi+1))
    for op, st in [(o, "THROW") for o in ARITH + ("SHL", "SHR")] + [("DIV", "NA"), ("MOD", "NA")]:
        for a, b in itertools.product(cells, repeat=2):
            tick(); conc = "TOP" not in (a, b)
            f = fold(op, 4, True, a, b, st) if conc else None
            if f is not None: sel = "ok"
            elif not conc and "trap_needs_concrete" not in off: sel = None
            elif not conc: sel = "trap"
            elif op in ("DIV", "MOD") and st == "NA" and b != 0 and "trap_na_divmod" not in off: sel = None
            else: sel = "trap"
            if "trap_shift_range" in off and op == "SHL" and conc and b >= 3: sel = "trap"
            if sel is None: continue
            for x in (range(lo, hi+1) if a == "TOP" else [a]):
                for y in (range(lo, hi+1) if b == "TOP" else [b]):
                    r = reference(op, 4, True, x, y, st)
                    if (r == "trap") != (sel == "trap") or r == "unspec": return f"TRY_{op} {a},{b} {st}: edge={sel}, runtime {x},{y} -> {r}"

# ---------------------------------------------------------------- type tests
@suite("instanceof_narrowing", "ArenaTypeNarrowing.cj:171-200, :265-340; ArenaConstAnalysis.cj:442",
       ["rooted_at_object", "interfaces_excluded", "reverse_inherits", "exact_allocation_only", "isnot_direction"])
def m_type(off):
    # 0 = Object, 1..3 classes, 4 = interface.  Imported classes may have an invisible superclass,
    # and any class may gain the interface from an extension this package cannot see.
    for par in itertools.product((0,), (0, 1), (0, 1, 2)):
        real = {1: par[0], 2: par[1], 3: par[2]}
        def up(c):
            out = [c]
            while c: c = real[c]; out.append(c)
            return out
        for hidden in ((), (1,), (2,), (3,)):
            for impl in ((), (1,), (2,)):
                def vis(c):
                    out = [c]
                    while c and c not in hidden: c = real[c]; out.append(c)
                    return out
                def rooted(c): return vis(c)[-1] == 0
                def inh(c, p): return p in vis(c)
                def sub(c, p): return c == p or (c != 4 and (p in vis(c) if p != 4 else any(i in vis(c) for i in impl)))
                def runtime(d, t):  # possible answers for an object of dynamic class d
                    if t != 4: return {t in up(d)}
                    return {True} if any(i in up(d) for i in impl) else {True, False}
                def ok(t): return t != 4 or "interfaces_excluded" in off
                def decide(k, t, isexact):
                    if sub(k, t): return True
                    if ok(k) and ok(t) and (k == 4 or rooted(k) or "rooted_at_object" in off) and (t == 4 or rooted(t) or "rooted_at_object" in off):
                        if k != 4 and not inh(k, t) and (isexact or "reverse_inherits" in off or (t != 4 and not inh(t, k))): return False
                    return None
                for k, t in itertools.product((0, 1, 2, 3), (0, 1, 2, 3, 4)):
                    tick(); below = [d for d in range(4) if k in up(d)]
                    a = decide(k, t, False)
                    if a is not None and any(runtime(d, t) != {a} for d in below): return f"static {k} is {t}: {a}, parents={real} hidden={hidden}"
                    e = decide(k, t, True)
                    if e is not None and any(runtime(d, t) != {e} for d in (below if "exact_allocation_only" in off else [k])): return f"exact {k} is {t}: {e}, parents={real}"
                    if t != 4 and k and t:  # fact: object is NOT k; question: is t?
                        if (sub(k, t) if "isnot_direction" in off else sub(t, k)):
                            for d in range(4):
                                if k not in up(d) and t in up(d): return f"not {k} => not {t}, but dynamic {d}, parents={real}"

@suite("branch_edge_facts", "ArenaTypeNarrowing.cj:234-262", ["not_chain_swap", "edge_dominates", "same_target_returns"])
def m_edges(off):
    for nots, same, xy, xn in itertools.product(range(4), (0, 1), (0, 1), (0, 1)):
        tick(); yes, no = "Y", "Y" if same else "N"
        paths = {("Y" if v ^ (nots & 1) else no): set() for v in (True, False)}
        for v in (True, False): paths[yes if v ^ bool(nots & 1) else no].add(v)  # v = `obj is T`
        for blk, extra in (("Y", xy), ("N", xn)):
            if extra: paths.setdefault(blk, set()).update((True, False))
        if same and "same_target_returns" not in off: continue
        ty, tn = (yes, no) if not nots & 1 or "not_chain_swap" in off else (no, yes)
        for blk, fact in ((ty, True), (tn, False)):
            dom = not (xy if blk == "Y" else xn)          # unique predecessor block
            if (dom or "edge_dominates" in off) and paths[blk] != {fact}: return f"nots={nots} same={same} extra={xy, xn}: {blk} assumes {fact}, reaches {paths[blk]}"

# ---------------------------------------------------------------- devirtualization
@suite("resolve_unique_target", "ArenaDevirtualization.cj:338-394, :724-740",
       ["base_closed", "descendant_closed", "all_targets_agree", "extension_refused", "sealed_not_imported", "sealed_not_common", "private_not_exported"])
def m_resolve(off):
    B = (False, True)
    for cw, bseal, bimp, bcom, bpriv in itertools.product(B, repeat=5):
        for dfin, dseal, dover, ext, tpriv in itertools.product(B, repeat=5):
            tick()
            def shut(seal, imp, com, priv, drop):       # IsClosed
                if drop: return True
                ls = seal and (not imp or "sealed_not_imported" in off) and (not com or "sealed_not_common" in off)
                return (not imp or "sealed_not_imported" in off) and (cw or priv or ls)
            def extendable(fin, seal, imp, com, priv):  # reference: who may add an unseen subclass
                return not fin and (imp or not (cw or priv or (seal and not com)))
            if ext and "extension_refused" not in off: continue
            if not shut(bseal, bimp, bcom, bpriv, "base_closed" in off): continue
            if not dfin and not shut(dseal, False, False, False, "descendant_closed" in off): continue
            if dover and "all_targets_agree" not in off: continue
            if not cw and not bpriv and tpriv and "private_not_exported" not in off: continue
            seen = {"base", "derived" if dover else "base"}
            if ext: seen.add("conditional-extension")
            if extendable(False, bseal, bimp, bcom, bpriv) or extendable(dfin, dseal, False, False, False): seen.add("unseen")
            if seen != {"base"}: return f"direct call to base; runtime may reach {sorted(seen)} (closedWorld={cw} sealed={bseal} imported={bimp} common={bcom})"
            if tpriv and not cw and not bpriv: return "private callee named in an exported inlinable body"

@suite("non_overridable_member", "ArenaDevirtualization.cj:403-416", ["final", "plain_owner", "not_static", "not_common", "open_world_private"])
def m_nonover(off):
    for fin, plain, stat, com, priv, cw in itertools.product((False, True), repeat=6):
        tick(); req = {"final": fin, "plain_owner": plain, "not_static": not stat, "not_common": not com, "open_world_private": cw or not priv}
        if all(v or g in off for g, v in req.items()):
            if not fin or not plain or stat or com: return f"redefinable member bound directly: open={not fin} plain={plain} static={stat} common={com}"
            if priv and not cw: return "private callee named in an exported inlinable body"

@suite("guarded_dispatch", "ArenaDevirtualization.cj:442-515, :1098-1180",
       ["exhaustive_closed_world", "exhaustive_abstract_root", "exhaustive_plain_intermediates", "exact_typeinfo_compare"])
def m_guard(off):
    B = (False, True)
    for cw, abst, plain, midsub, n in itertools.product(B, B, B, B, (1, 2, 3)):
        arms = [f"L{i}" for i in range(n)]
        exh = (n >= 2 and (cw or "exhaustive_closed_world" in off) and (abst or "exhaustive_abstract_root" in off)
               and (plain or "exhaustive_plain_intermediates" in off))
        run = list(arms) + ([] if abst else ["Root"]) + ([] if cw else ["Unseen"]) + ([] if plain else ["ViaForeignMid"])
        if midsub and not cw: run.append("SubOf:L0")         # overriding subclass of a guarded leaf
        for obj in run:
            tick(); called = None
            for i, a in enumerate(arms):
                hit = obj == a or ("exact_typeinfo_compare" in off and obj == "SubOf:" + a)
                if hit or (exh and i == n - 1): called = a; break
            if (called or obj) != obj: return f"receiver {obj} dispatched to {called} (closed={cw} abstractRoot={abst} plain={plain})"

# ---------------------------------------------------------------- inliner
@suite("throwing_form", "ArenaFunctionInline.cj:1520-1583; codegen TypeCastImpl.cj:846-864",
       ["shift_to_try", "divmod_strategy", "checked_arith_to_try", "rune_cast_refused", "throwing_cast_refused", "foreign_refused"])
def m_throw(off):
    lo, hi = rng(4, True); R = range(lo, hi+1)
    for op, st in itertools.product(ARITH + ("SHL", "SHR", "CAST", "RUNE", "FOREIGN", "NOTHROW_CALL"), ("THROW", "WRAP", "SAT")):
        if op in ("SHL", "SHR"): form = "keep" if "shift_to_try" in off else "try"
        elif op in ("DIV", "MOD"): form = "try" if st == "THROW" or "divmod_strategy" in off else "refuse"
        elif op in ARITH: form = "try" if st == "THROW" and "checked_arith_to_try" not in off else "keep"
        elif op == "CAST": form = "refuse" if st == "THROW" and "throwing_cast_refused" not in off else "keep"
        elif op == "RUNE": form = "keep" if "rune_cast_refused" in off else "refuse"
        elif op == "FOREIGN": form = "keep" if "foreign_refused" in off else "refuse"
        else: form = "keep"
        for a, b in itertools.product(R, repeat=2):
            tick()
            if form == "refuse": break
            if op in ("FOREIGN", "RUNE"): src = "trap" if a < 0 else a   # may throw under every strategy
            elif op == "NOTHROW_CALL": src = a
            elif op == "CAST": src = reference("CAST", 4, True, a, 0, st, (3, True))
            else: src = reference(op, 4, True, a, b, st)
            if form == "keep" and src == "trap": return f"{op} {a},{b} {st}: throws past the handler"
            if form == "try" and op not in ("SHL", "SHR") and reference(op, 4, True, a, b, "THROW") != src:
                return f"TRY_{op} forces THROWING: {a},{b} {st} source={src}"

@suite("inline_cfg_clone", "ArenaFunctionInline.cj:1352-1470, :1506", ["redirect_throw", "exit_stores_result", "params_by_value", "exit_to_continuation"])
def m_inline(off):
    OPS = ("inc", "throw_if_odd", "ret_p", "ret_7")
    def callee(code, p):
        for o in code:
            if o == "inc": p += 1
            elif o == "throw_if_odd":
                if p % 2: return "exc", None
            else: return "ok", p if o == "ret_p" else 7
        return "ok", 0
    def spec(code, v):
        k, r = callee(code, v)
        return (-1 if k == "exc" else r + 100, v)            # +100 is the caller's suffix
    def inlined(code, v):
        slots = {"v": v}; pk = "v" if "params_by_value" in off else "p"
        slots[pk] = v; res = None; 
        for o in tuple(code) + ("ret_0",):
            if o == "inc": slots[pk] += 1
            elif o == "throw_if_odd":
                if slots[pk] % 2:
                    if "redirect_throw" in off: return ("escaped", slots["v"])
                    return (-1, slots["v"])
            else:
                if "exit_stores_result" not in off: res = {"ret_p": slots[pk], "ret_7": 7, "ret_0": 0}[o]
                if "exit_to_continuation" in off: return (res, slots["v"])
                return ((res if res is not None else 0) + 100, slots["v"])
    for n in range(5):
        for code in itertools.product(OPS, repeat=n):
            for v in (0, 1, 2):
                tick(); a, b = spec(code, v), inlined(code, v)
                if a != b: return f"callee={code} arg={v}: call={a} inlined={b}"

@suite("inline_fuel_bound", "ArenaInlineFuel.cj:54-85; ArenaFunctionInline.cj:446-466", ["can_afford", "min_cost_one", "budget_nonnegative"])
def m_fuel(off):
    # g and h call each other, so expansion re-exposes work forever unless fuel stops it.
    for budget, cg, ch in itertools.product((-3, 0, 1, 5, 9), range(4), range(4)):
        size = {"g": cg, "h": ch}; bud = budget if "budget_nonnegative" in off else max(0, budget)
        spent = steps = 0; cur = "g"
        while steps <= 40:
            tick(); c = size[cur] if "min_cost_one" in off else max(1, size[cur])
            rem = max(0, bud - spent) if "budget_nonnegative" not in off else bud - spent
            if "can_afford" not in off and c > rem: break
            spent += c; steps += 1; cur = "h" if cur == "g" else "g"
        if spent > max(0, budget) or steps > max(0, budget): return f"budget={budget} sizes={size}: spent={spent} steps={steps}"
        if bud - spent < 0: return f"budget={budget}: negative remaining fuel {bud - spent}"

# ---------------------------------------------------------------- closure conversion
@suite("box_mutable_capture", "ArenaClosureConversion.cj:2162-2235", ["store_through_box", "load_through_box", "exit_copies_return_slot"])
def m_box(off):
    for n in range(1, 7):
        for prog in itertools.product(("outer=5", "outer+=1", "lam*=2", "nested+=3"), repeat=n):
            tick(); x = 0
            for o in prog: x = 5 if o == "outer=5" else x + 1 if o == "outer+=1" else x * 2 if o == "lam*=2" else x + 3
            box = slot = 0
            for o in prog:
                if o.startswith("outer"):
                    cur = slot if "load_through_box" in off else box
                    val = 5 if o == "outer=5" else cur + 1
                    if "store_through_box" in off: slot = val
                    else: box = val
                else: box = box * 2 if o == "lam*=2" else box + 3
            if "exit_copies_return_slot" not in off: slot = box
            if slot != x: return f"{prog}: shared cell={x}, converted={slot}"

@suite("throwing_return_box_retry", "ArenaClosureConversion.cj:2062-2160", ["clear_each_attempt", "set_on_success", "branch_on_flag"])
def m_retry(off):
    for n in range(1, 6):
        for tries in itertools.product((True, False), repeat=n):
            tick(); has, boxslot = False, None
            for i, good in enumerate(tries):
                if "clear_each_attempt" not in off: has = False
                if good:
                    boxslot = i
                    if "set_on_success" not in off: has = True
            copied = boxslot if has or "branch_on_flag" in off else "raw"
            want = n - 1 if tries[-1] else "raw"
            if copied != want: return f"attempts={tries}: exit copies box {copied}, expected {want}"

@suite("nested_capture_collection", "ArenaClosureConversion.cj:1322-1490", ["walk_nested_groups", "exclude_defined", "exclude_self"])
def m_capture(off):
    V = ("a", "b", "self"); subs = [frozenset(c) for r in range(4) for c in itertools.combinations(V, r)]
    defs = [frozenset(), frozenset("a"), frozenset("b")]
    for u0, d0, u1, d1 in itertools.product(subs, defs, subs, defs):
        for u2 in subs:
            tick()
            if d0 & d1: continue                                # SSA: one definition per value
            want = ((((u2 | u1) - d1) | u0) - d0) - {"self"}    # free variables of the tree
            uses = u0 | (u1 | u2 if "walk_nested_groups" not in off else frozenset())
            if "exclude_defined" not in off: uses = uses - (d0 | d1)
            if "exclude_self" not in off: uses = uses - {"self"}
            if d1 & u0: continue                                # inner definition cannot dominate outer use
            if uses != want: return f"uses={sorted(u0)},{sorted(u1)},{sorted(u2)} defs={sorted(d0)},{sorted(d1)}: env={sorted(uses)} free={sorted(want)}"

@suite("generic_box_instantiation", "ArenaClosureConversion.cj:2174-2181, :1865", ["visible_generics", "share_env_nongeneric"])
def m_generic(off):
    tys = ["Int", "T", "U", ("Pair", "T", "U"), ("Pair", "T", "T"), ("Pair", ("Pair", "U", "Int"), "T")]
    def gens(t, out):
        if isinstance(t, tuple):
            for x in t[1:]: gens(x, out)
        elif t in ("T", "U") and t not in out: out.append(t)
        return out
    def sub(t, m): return (t[0],) + tuple(sub(x, m) for x in t[1:]) if isinstance(t, tuple) else m.get(t, t)
    shared = {}
    for t, bt, bu in itertools.product(tys, ("Int", "Str"), ("Int", "Str")):
        tick(); m = {"T": bt, "U": bu}; params = [] if "visible_generics" in off else gens(t, [])
        got = sub(t, dict(zip(params, [m[p] for p in params])))
        if got != sub(t, m): return f"$Captured_{t} at {m}: field={got}"
        if not gens(t, []) or "share_env_nongeneric" in off:
            if shared.setdefault(repr(t), sub(t, m)) != sub(t, m): return f"shared env for {t} reused at {m}"

def z3_crosscheck():
    try: import z3
    except ImportError: return "skipped (z3 not installed)"
    for w in (8, 32, 64):
        x, y = z3.BitVecs("x y", w); s = z3.Solver(); s.set("timeout", 15000)
        s.add(z3.Or(x - x != 0, x * 0 != 0, z3.URem(x, z3.BitVecVal(1, w)) != 0, z3.SRem(x, z3.BitVecVal(1, w)) != 0))
        if s.check() != z3.unsat: return "FAILED"
    return "proved"

def main():
    t0 = time.time(); bad = checks = killed = total = 0
    for name, cite, guards, fn in SUITES:
        w = fn(frozenset()); checks += 1
        print(f"[{'PASS' if w is None else 'FAIL'}] {name}  <{cite}>" + (f"\n       counterexample: {w}" if w else "")); bad += w is not None
        for g in guards:
            total += 1; w = fn(frozenset([g]))
            if w is None: bad += 1; print(f"  [FAIL] control without {g}: mutant SURVIVED")
            else: killed += 1; print(f"  [kill] {g}: {w[:120]}")
    try: z = z3_crosscheck()
    except Exception as e: z = f"skipped (z3 error: {type(e).__name__})"
    bad += z == "FAILED"
    print(json.dumps({"checks": checks, "negative_controls": total, "controls_killed": killed, "cases": CASES[0], "z3": z,
                      "findings": [], "failures": bad, "seconds": round(time.time() - t0, 2)}))
    return 1 if bad else 0
if __name__ == "__main__": sys.exit(main())
