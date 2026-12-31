#!/usr/bin/env python3
"""Z3 obligations for ArenaRangeAnalysis transfers and their backend lowering.

PROVE  the negation must be unsat (unknown/timeout is a failure)
SAT    completeness: a witness that a kept check is needed or a bound is tight
NEG    a deliberately broken rule must yield a counterexample

Values are held in the source's rank encoding: rank = bits ^ sign, so signed
and unsigned order are both plain unsigned order on ranks.
"""
import sys
import time
from concurrent.futures import ProcessPoolExecutor

from z3 import (And, BitVec, BitVecVal, BoolVal, Extract, If, Implies, Int, Ints, LShR, Not, Or, Solver,
                SignExt, SRem, UDiv, UGE, UGT, ULE, ULT, URem, ZeroExt, sat, unsat)

TIMEOUT_MS = 15000
GAP_CAP = 1_000_000_000
CASES = []


def case(mode, name):
    def deco(fn):
        CASES.append((mode, name, fn))
        return fn
    return deco


def V(name, w):
    return BitVec(name, w)


def C(v, w):
    return BitVecVal(v, w)


def INT_MIN(w):
    return C(1 << (w - 1), w)


def INT_MAX(w):
    return C((1 << (w - 1)) - 1, w)


def umin(a, b):
    return If(ULE(a, b), a, b)


def umax(a, b):
    return If(UGE(a, b), a, b)


def inside(r, lo, hi):
    return And(ULE(lo, r), ULE(r, hi))


def rank(bits, sign):
    return bits ^ sign


def sgn(w, signed):
    return INT_MIN(w) if signed else C(0, w)


def ext(x, signed, extra=2):
    return SignExt(extra, x) if signed else ZeroExt(extra, x)


def le(a, b, signed):
    return a <= b if signed else ULE(a, b)


def lt(a, b, signed):
    return a < b if signed else ULT(a, b)


# ---- 1. transitive order, symbolic gap, step-k overflow ----
WIDTHS = [(64, True), (64, False), (32, True), (32, False)]


def tag(w, s):
    return f"{'i' if s else 'u'}{w}"


def order_cases(w, s):
    t = tag(w, s)
    i, n, z, m = (V(x, w) for x in ("i", "n", "z", "m"))
    X = lambda v: ext(v, s)
    k = lambda v: C(v, w + 2)
    ge0 = lambda v: le(C(0, w), v, s)

    @case("PROVE", f"order.hop2 i<n<=size => 0<=i<size and unsigned bound check passes {t}")
    def _():
        return [ge0(i), lt(i, n, s), le(n, z, s)], And(lt(i, z, s), ULT(i, z))

    @case("PROVE", f"order.hop2 all LT/LE/EQ combinations {t}")
    def _():
        return [le(i, n, s), le(n, z, s)], And(le(i, z, s), Implies(Or(lt(i, n, s), lt(n, z, s)), lt(i, z, s)))

    @case("NEG", f"order.hop2 treats LE,LE as strict {t}")
    def _():
        return [le(i, n, s), le(n, z, s)], lt(i, z, s)

    @case("NEG", f"order.hop1 drops limit<=size {t}")
    def _():
        return [ge0(i), lt(i, n, s), ge0(z)], ULT(i, z)

    g1 = V("g1", w + 2)
    small = lambda g: ULE(g, k(GAP_CAP))

    @case("PROVE", f"gap.compose a+g1<=m, m+g2<=b => a+sat(g1+g2)<=b {t}")
    def _():
        # Gaps are defined over exact integers, so this one is QF_LIA.
        a, b, c, p, q = Ints("a b c p q")
        lo, hi = (-2 ** (w - 1), 2 ** (w - 1) - 1) if s else (0, 2 ** w - 1)
        hyp = [And(lo <= v, v <= hi) for v in (a, b, c)] + [And(0 <= g, g <= GAP_CAP) for g in (p, q)]
        return hyp + [a + p <= b, b + q <= c], a + If(p + q > GAP_CAP, GAP_CAP, p + q) <= c

    @case("PROVE", f"gap.strict-hop a+g1<=m, m<b => a+g1+1<=b {t}")
    def _():
        return [small(g1), X(i) + g1 <= X(m), lt(m, n, s)], X(i) + g1 + 1 <= X(n)

    @case("PROVE", f"gap.affine i+c<n over a throwing ADD => gap c+1 {t}")
    def _():
        c = V("c", w)
        j = i + c
        noovf = X(i) + ZeroExt(2, c) == X(j)
        return [ULE(c, C(GAP_CAP, w)), noovf, lt(j, n, s)], X(i) + ZeroExt(2, c) + 1 <= X(n)

    @case("NEG", f"gap.affine with a WRAPPING add {t}")
    def _():
        c = V("c", w)
        return [ULE(c, C(GAP_CAP, w)), lt(i + c, n, s)], X(i) + ZeroExt(2, c) + 1 <= X(n)

    @case("PROVE", f"gap.range tightening left.hi=min(hi,r.hi-g), right.lo=max(lo,l.lo+g) {t}")
    def _():
        sg = sgn(w, s)
        ilo, ihi, nlo, nhi, g = (V(x, w) for x in ("ilo", "ihi", "nlo", "nhi", "g"))
        ri, rn = rank(i, sg), rank(n, sg)
        hyp = [ULE(g, C(GAP_CAP, w)), inside(ri, ilo, ihi), inside(rn, nlo, nhi),
               X(i) + ZeroExt(2, g) <= X(n)]
        hi = If(ULT(nhi, g), ihi, umin(ihi, nhi - g))
        lo = If(UGT(ilo, C(-1, w) - g), nlo, umax(nlo, ilo + g))
        return hyp, And(ULE(ri, hi), UGE(rn, lo))

    st = V("k", w)

    @case("PROVE", f"step.k gap>=k elides i+=k (while i+k-1<n) {t}")
    def _():
        g = V("g", w)
        hyp = [ULE(g, C(GAP_CAP, w)), ULE(st, g), X(i) + ZeroExt(2, g) <= X(n)]
        return hyp, X(i + st) == X(i) + ZeroExt(2, st)

    @case("PROVE", f"step.2 while(i+1<n) i+=2 never overflows and i<=n after {t}")
    def _():
        j = i + 1
        return [X(j) == X(i) + 1, lt(j, n, s)], And(X(i + 2) == X(i) + 2, le(i + 2, n, s))

    @case("PROVE", f"step.1 while(i<n) i+=1 never overflows {t}")
    def _():
        return [lt(i, n, s)], X(i + 1) == X(i) + 1

    @case("NEG", f"step.2 while(i<n) i+=2 elided {t}")
    def _():
        return [ge0(i), lt(i, n, s)], X(i + 2) == X(i) + 2

    mx = INT_MAX(w) if s else C(-1, w)

    @case("SAT", f"step.2 the trapping state is exactly i=MAX-1,n=MAX {t}")
    def _():
        return And(i == mx - 1, n == mx, lt(i, n, s), X(i + 2) != X(i) + 2)

    @case("PROVE", f"step.2 that state is the only one {t}")
    def _():
        return [lt(i, n, s), X(i + 2) != X(i) + 2], And(i == mx - 1, n == mx)

    @case("SAT", f"step.k gap=k-1 is not enough (minimal gap) {t}")
    def _():
        return And(X(i) + 4 <= X(n), X(i + 5) != X(i) + 5)


for _w, _s in WIDTHS:
    order_cases(_w, _s)


@case("PROVE", "order.negative-start needs i>=0: signed i<size with i<0 always fails ge_u i64")
def _():
    i, z = V("i", 64), V("z", 64)
    return [i < z, z >= 0, i < 0], UGE(i, z)


@case("PROVE", "size.nonneg !range [0,2^63) equals signed >= 0")
def _():
    z = V("z", 64)
    return [], ULT(z, INT_MIN(64)) == (z >= 0)


@case("PROVE", "width.native32 IntNative facts hold only at 32 bits: no overflow at 64 => none at 32 is gap-based")
def _():
    i, n = V("i", 32), V("n", 32)
    return [i + 1 < n, i != INT_MAX(32)], SignExt(32, i + 2) == SignExt(32, i) + 2


@case("NEG", "width.confusion proving i+2 at 64 bits then adding at 32 bits")
def _():
    i, n = V("i", 32), V("n", 32)
    x = SignExt(32, i)
    return [i < n, x + 2 > x], SignExt(32, i + 2) == x + 2


# ---- 2. DIV / MOD ----
def big_abs(r, sign):
    """|value| for a signed rank, as an unsigned magnitude."""
    return If(UGE(r, sign), r - sign, sign - r)


def div_bounds(w, signed, op, xl, xh, yl, yh, mut=None):
    """DivRemBounds on ranks: (is_top, lo, hi). Divisor excludes zero."""
    top_lo, top_hi, zero = C(0, w), C(-1, w), C(0, w)
    if not signed:
        if op == "div":
            return BoolVal(False), UDiv(xl, yh), UDiv(xh, yl)
        small = UGT(yl, xh)
        cap = yh if mut == "capoff" else yh - 1
        hi = umin(xh, cap - 1) if mut == "tight" else umin(xh, cap)
        return BoolVal(False), If(small, xl, zero), If(small, xh, hi)
    sg = INT_MIN(w)
    m1 = sg - 1
    top = And(xl == 0, ULE(yl, m1), ULE(m1, yh))
    if mut == "nomin":
        top = BoolVal(False)
    if op == "div":
        q = [(a ^ sg) / (b ^ sg) ^ sg for a in (xl, xh) for b in (yl, yh)]
        lo = umin(umin(q[0], q[1]), umin(q[2], q[3]))
        hi = umax(umax(q[0], q[1]), umax(q[2], q[3]))
    else:
        cap = umax(big_abs(yl, sg), big_abs(yh, sg)) - 1
        if mut == "tight":
            cap = cap - 1
        lo = If(UGE(xl, sg), sg, umax(xl, sg - cap))
        hi = If(ULE(xh, sg), sg, umin(xh, sg + cap))
        if mut == "nonneg":
            lo = sg
    return top, If(top, top_lo, lo), If(top, top_hi, hi)


def div_obligation(w, signed, op, mut=None):
    sg = sgn(w, signed)
    x, y, xl, xh, yl, yh = (V(v, w) for v in ("x", "y", "xl", "xh", "yl", "yh"))
    zero = sg
    hyp = [inside(x, xl, xh), inside(y, yl, yh), Not(inside(zero, yl, yh))]
    a, b = x ^ sg, y ^ sg
    if signed:
        r = (a / b if op == "div" else SRem(a, b)) ^ sg
        if op == "div":  # MIN / -1 throws, so it reaches no normal result
            hyp.append(Not(And(a == INT_MIN(w), b == C(-1, w))))
    else:
        r = UDiv(a, b) if op == "div" else URem(a, b)
    _, lo, hi = div_bounds(w, signed, op, xl, xh, yl, yh, mut)
    return hyp, inside(r, lo, hi)


for _signed in (True, False):
    for _op in ("div", "mod"):
        case("PROVE", f"{_op}.interval DivRemBounds sound, all operands {tag(8, _signed)}")(
            lambda s=_signed, o=_op: div_obligation(6, s, o))
CASES[-4:] = [(m, n.replace("8", "6"), f) for m, n, f in CASES[-4:]]
case("NEG", "mod.interval cap off by one (signed) i6")(lambda: div_obligation(6, True, "mod", "tight"))
case("NEG", "mod.interval assumes nonnegative remainder i6")(lambda: div_obligation(6, True, "mod", "nonneg"))
case("NEG", "mod.interval cap off by one (unsigned) u6")(lambda: div_obligation(6, False, "mod", "tight"))


@case("NEG", "div.interval drops the MIN/-1 Top guard: corner hull misses a feasible quotient i6")
def _():
    return div_obligation(6, True, "div", "nomin")


def no_ovf_rule(xl, yl, yh, sg):
    """ProvesNoOverflow for DIV/MOD on ranks."""
    zero, m1 = sg, sg - 1
    return And(Not(inside(zero, yl, yh)), Or(xl != 0, Not(inside(m1, yl, yh))))


def corner_cases(w):
    x, y = V("x", w), V("y", w)
    mn, m1 = INT_MIN(w), C(-1, w)

    @case("PROVE", f"div.elide rule excludes y=0 and MIN/-1 i{w}")
    def _():
        rx, ry, xl, xh, yl, yh = (V(v, w) for v in ("rx", "ry", "xl", "xh", "yl", "yh"))
        hyp = [inside(rx, xl, xh), inside(ry, yl, yh), no_ovf_rule(xl, yl, yh, mn)]
        a, b = rx ^ mn, ry ^ mn
        return hyp, And(b != 0, Not(And(a == mn, b == m1)))

    @case("PROVE", f"div.elide rule is exact: kept only if a trapping pair is in range i{w}")
    def _():
        xl, xh, yl, yh = (V(v, w) for v in ("xl", "xh", "yl", "yh"))
        trap = Or(inside(mn, yl, yh), And(inside(C(0, w), xl, xh), inside(mn - 1, yl, yh)))
        return [ULE(xl, xh), ULE(yl, yh), Not(no_ovf_rule(xl, yl, yh, mn))], trap

    @case("PROVE", f"div MIN/-1 wraps to MIN, mod MIN%-1 is 0 i{w}")
    def _():
        return [x == mn, y == m1], And(x / y == mn, SRem(x, y) == 0)

    @case("SAT", f"mod MIN%-1 is exactly 0 yet the elision rule keeps its check i{w}")
    def _():
        exact = SRem(SignExt(2, mn), SignExt(2, m1))
        return And(exact == 0, Not(no_ovf_rule(rank(mn, mn), rank(m1, mn), rank(m1, mn), mn)))

    @case("SAT", f"mod [5,6]%[10,20] is exactly [5,6] but the signed bound is [0,6] i{w}")
    def _():
        r = lambda v: C(v, w) ^ mn
        _, lo, hi = div_bounds(w, True, "mod", r(5), r(6), r(10), r(20))
        _, ulo, uhi = div_bounds(w, False, "mod", C(5, w), C(6, w), C(10, w), C(20, w))
        return And(lo == r(0), hi == r(6), ulo == 5, uhi == 6)

    @case("PROVE", f"mod h%size keeps the sign of h (h=-1 gives -1) i{w}")
    def _():
        return [x == m1, y > 1], And(SRem(x, y) == m1, UGE(SRem(x, y), y))

    @case("SAT", f"mod h%size with h=MIN,size=3 is negative i{w}")
    def _():
        return And(x == mn, y == 3, SRem(x, y) < 0)


for _w in (64, 32):
    corner_cases(_w)


def mod_edge(w, require_h, require_n):
    """`h % n < n` edge; exhaustive over a short word, both signs of h."""
    h, n = V("h", w), V("n", w)
    hyp = [n != 0]
    if require_h:
        hyp.append(h >= 0)
    if require_n:
        hyp.append(n > 0)
    r = SRem(h, n)
    return hyp, And(r >= 0, r < n)


case("PROVE", "mod.edge h>=0, size>0 => 0<=h%size<size i10")(lambda: mod_edge(10, True, True))
case("NEG", "mod.edge without h>=0 i10")(lambda: mod_edge(10, False, True))
case("NEG", "mod.edge without size>0 i10")(lambda: mod_edge(10, True, False))


@case("PROVE", "mod.edge unsigned n>0 => h%n<n u10")
def _():
    h, n = V("h", 10), V("n", 10)
    return [n != 0], ULT(URem(h, n), n)


@case("PROVE", "mod.edge normal result implies size!=0, so h>=0 alone suffices for a size i10")
def _():
    h, n = V("h", 10), V("n", 10)
    return [h >= 0, n >= 0, n != 0], And(SRem(h, n) >= 0, SRem(h, n) < n)


# ---- 3. BITOR / BITXOR known-possible-bits transfer ----
def smear(x, w):
    k = 1
    while k < w:
        x = x | LShR(x, k)
        k *= 2
    return x


def possible(lo, hi, w, sg):
    return (lo ^ sg) | smear(lo ^ hi, w)


def from_possible(bits, w, sg):
    neg = (bits & sg) != 0
    return If(neg, C(0, w), sg), If(neg, C(-1, w), bits ^ sg)


def bit_obligation(w, signed, op, mut=None):
    sg = sgn(w, signed)
    x, y, xl, xh, yl, yh = (V(v, w) for v in ("x", "y", "xl", "xh", "yl", "yh"))
    hyp = [inside(x, xl, xh), inside(y, yl, yh)]
    a, b = x ^ sg, y ^ sg
    px, py = possible(xl, xh, w, sg), possible(yl, yh, w, sg)
    if mut == "nosmear":
        px, py = (xl ^ sg) | (xl ^ xh), (yl ^ sg) | (yl ^ yh)
    lo, hi = from_possible(px | py, w, sg)
    if op == "or" or mut == "xorlo":
        both = And(UGE(xl, sg), UGE(yl, sg))
        lo = If(both, umax(lo, umax(xl, yl)), lo)
    if mut == "xorlo":
        op = "xor"
    r = (a | b if op == "or" else a ^ b) ^ sg
    return hyp, inside(r, lo, hi)


# The possible-bits lemma per operand is width-generic; the combined transfer
# follows bitwise and is checked in full.
for _w, _s in WIDTHS:
    for _op in ("or", "xor"):
        case("PROVE", f"bit{_op}.interval sound {tag(_w, _s)}")(
            lambda w=_w, s=_s, o=_op: bit_obligation(w, s, o))
case("NEG", "bitxor.interval reuses the BITOR lower bound i64")(lambda: bit_obligation(64, True, "xor", "xorlo"))
case("NEG", "bitor.interval without the varying-bit smear i64")(lambda: bit_obligation(64, True, "or", "nosmear"))
case("NEG", "bitor.interval without the varying-bit smear u32")(lambda: bit_obligation(32, False, "or", "nosmear"))


@case("SAT", "bitor.interval hull is attained: [0,4]|[0,3] reaches 7 u64")
def _():
    x, y = V("x", 64), V("y", 64)
    z = C(0, 64)
    _, hi = from_possible(possible(z, C(4, 64), 64, z) | possible(z, C(3, 64), 64, z), 64, z)
    return And(ULE(x, 4), ULE(y, 3), (x | y) == hi)


# ---- 4. Wasm / LLVM lowering ----
@case("PROVE", "wasm.bounds i64.ge_u(idx, extend_u(len)) traps iff idx<0 or idx>=len (len<2^31)")
def _():
    i, n = V("i", 64), V("n", 32)
    return [n >= 0], UGE(i, ZeroExt(32, n)) == Or(i < 0, i >= SignExt(32, n))


@case("PROVE", "wasm.size ARRAY_SIZE extend_s agrees with the bounds check's extend_u (len<2^31)")
def _():
    n = V("n", 32)
    return [n >= 0], SignExt(32, n) == ZeroExt(32, n)


@case("SAT", "wasm.size assumption boundary: the two extensions differ at len=2^31")
def _():
    n = V("n", 32)
    return And(n == INT_MIN(32), SignExt(32, n) != ZeroExt(32, n))


@case("PROVE", "wasm.elided i32.wrap_i64(idx) is lossless for 0<=idx<len")
def _():
    i, n = V("i", 64), V("n", 32)
    return [n >= 0, i >= 0, i < SignExt(32, n)], ZeroExt(32, Extract(31, 0, i)) == i


@case("NEG", "wasm.elided wrap without the bound proof aliases a valid slot")
def _():
    i, n = V("i", 64), V("n", 32)
    return [n > 0, UGE(i, ZeroExt(32, n))], UGE(Extract(31, 0, i), n)


@case("PROVE", "wasm.elided i64.add wrap equals exact sum when NEVER_OVERFLOW came from a gap")
def _():
    i, n, k = V("i", 64), V("n", 64), V("k", 64)
    return [ULE(k, GAP_CAP), SignExt(2, i) + SignExt(2, k) <= SignExt(2, n)], (i + k) >= i


# Panic layouts: compact table at base p, or the four full messages back to back.
LAYOUTS = {"compact": ([0, 1, 2, 3], [1, 1, 1, 1]), "full": ([0, 13, 30, 55], [13, 17, 25, 19])}


def panic_layout(which, swapped=False):
    base, a, b = Int("base"), Int("a"), Int("b")
    off, ln = LAYOUTS[which]
    pick = lambda t, v: If(t == 0, v[0], If(t == 1, v[1], If(t == 2, v[2], v[3])))
    push = lambda t: (base + pick(t, off), pick(t, ln))
    pa, la = push(a)
    pb, lb = push(b)
    if swapped:
        pa, la = la, pa
    end = base + off[-1] + ln[-1]
    hyp = [base >= 1024, end < 2 ** 31, 0 <= a, a <= 3, 0 <= b, b <= 3]
    return hyp, And(la >= 1, pa >= base, pa + la <= end, Implies(a != b, Or(pa + la <= pb, pb + lb <= pa)))


for _k in LAYOUTS:
    case("PROVE", f"abi.{_k} cj.panic(ptr,len) in bounds, non-empty, disjoint per trap kind")(
        lambda k=_k: panic_layout(k))
case("NEG", "abi.compact ptr/len pushed in the wrong order")(lambda: panic_layout("compact", True))


# ---- 5. CGU tier classification (ClassifyLLVMModuleOptTier) ----
META, COLD, HOT = 0, 1, 2


def tier_of(init, cold, regular, mut=False):
    """Counts of defined functions: init, cold/glue/ODR, everything else."""
    if mut:  # broken: one cold function drags the whole CGU down
        return If(cold + regular == 0, META, If(cold > 0, COLD, HOT))
    return If(cold + regular == 0, META, If(regular == 0, COLD, HOT))


def tier_case(goal, mut=False):
    n = Ints("init cold regular")
    return [v >= 0 for v in n], goal(*n, tier_of(*n, mut))


case("PROVE", "tier Hot iff a regular function is defined")(lambda: tier_case(lambda i, c, r, t: (t == HOT) == (r > 0)))
case("PROVE", "tier MetadataOnly iff nothing but init functions")(
    lambda: tier_case(lambda i, c, r, t: (t == META) == And(c == 0, r == 0)))
case("PROVE", "tier ColdGlue iff cold present and nothing regular")(
    lambda: tier_case(lambda i, c, r, t: (t == COLD) == And(c > 0, r == 0)))
case("PROVE", "tier adding a function never lowers the tier")(
    lambda: tier_case(lambda i, c, r, t: And(tier_of(i + 1, c, r) >= t, tier_of(i, c + 1, r) >= t, tier_of(i, c, r + 1) >= t)))
case("NEG", "tier one cold function demotes a CGU with regular code")(
    lambda: tier_case(lambda i, c, r, t: Implies(r > 0, t == HOT), True))


# ---- 6. full-width corner sweep (plain integers, no solver) ----
def corner_sweep(args):
    """Run the shipped DIV/MOD/BITOR/BITXOR formulas on every interval whose ends
    are corner values, at real width, against every corner operand inside.
    Returns (checks, unsound cases)."""
    w, signed = args
    mask, sg = (1 << w) - 1, (1 << (w - 1)) if signed else 0
    mn, mx = (-(1 << (w - 1)), (1 << (w - 1)) - 1) if signed else (0, mask)
    vals = sorted({v for v in (mn, mn + 1, -7, -2, -1, 0, 1, 2, 3, 7, 8, mx // 2, mx - 1, mx) if mn <= v <= mx})
    rk = lambda v: (v & mask) ^ sg
    val = lambda r: r - sg
    quot = lambda a, b: abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
    rem = lambda a, b: a - b * quot(a, b)

    def divrem(op, xl, xh, yl, yh):
        if yl <= sg <= yh:
            return 0, mask
        if not signed:
            if op == "div":
                return xl // yh, xh // yl
            return (xl, xh) if yl > xh else (0, min(xh, yh - 1))
        if xl == 0 and yl <= sg - 1 <= yh:
            return 0, mask
        if op == "div":
            q = [rk(quot(val(a), val(b))) for a in (xl, xh) for b in (yl, yh)]
            return min(q), max(q)
        cap = max(abs(val(yl)) - 1, abs(val(yh)) - 1)
        assert 0 <= sg - cap and sg + cap <= mask, "UInt64 arithmetic in the source would throw"
        return (sg if xl >= sg else max(xl, sg - cap)), (sg if xh <= sg else min(xh, sg + cap))

    def bitop(op, xl, xh, yl, yh):
        pb = lambda lo, hi: (lo ^ sg) | ((1 << (lo ^ hi).bit_length()) - 1)
        b = pb(xl, xh) | pb(yl, yh)
        lo, hi = (0, mask) if b & sg else (sg, b ^ sg)
        if op == "or" and xl >= sg and yl >= sg:
            lo = max(lo, xl, yl)
        return lo, hi

    iv = [(a, b, vals[i:j + 1]) for i, a in enumerate(vals) for j, b in enumerate(vals) if i <= j]
    n, bad = 0, []
    for xl, xh, xs in iv:
        for yl, yh, ys in iv:
            for op in ("div", "mod", "or", "xor"):
                lo, hi = (divrem if op in ("div", "mod") else bitop)(op, rk(xl), rk(xh), rk(yl), rk(yh))
                for x in xs:
                    for y in ys:
                        if op in ("div", "mod"):
                            if y == 0 or (op == "div" and x == mn and y == -1):
                                continue
                            r = quot(x, y) if op == "div" else rem(x, y)
                        else:
                            r = x | y if op == "or" else x ^ y
                        n += 1
                        if not lo <= rk(r) <= hi:
                            bad.append((op, (xl, xh), (yl, yh), x, y))
    return n, bad


# ---- driver ----
def solve(idx):
    mode, name, fn = CASES[idx]
    t0 = time.time()
    s = Solver()
    s.set("timeout", TIMEOUT_MS)
    ob = fn()
    if mode == "SAT":
        s.add(ob)
        want = sat
    else:
        hyp, goal = ob
        s.add(*hyp)
        if mode == "PROVE" and s.check() != sat:  # reject vacuous proofs
            return mode, name, False, "vacuous-or-unknown hypotheses", time.time() - t0
        s.add(Not(goal))
        want = unsat if mode == "PROVE" else sat
    r = s.check()
    return mode, name, r == want, str(r), time.time() - t0


def run(jobs=16, verbose=False):
    with ProcessPoolExecutor(jobs) as ex:
        sweeps = [ex.submit(corner_sweep, a) for a in WIDTHS]
        res = list(ex.map(solve, range(len(CASES))))
        sweeps = [f.result() for f in sweeps]
    bad = [b for _, bs in sweeps for b in bs]
    for b in bad[:5]:
        print(f"  [FAIL] CORNER {b}")
    counts = {}
    for mode, name, ok, r, dt in res:
        good, total = counts.get(mode, (0, 0))
        counts[mode] = (good + ok, total + 1)
        if verbose or not ok or dt > 5:
            print(f"  [{'OK' if ok else 'FAIL'}] {mode:5} {name}: {r} ({dt:.2f}s)")
    checks = sum(n for n, _ in sweeps)
    counts["CORNER"] = (checks - len(bad), checks)
    return counts, not bad and all(r[2] for r in res), max(r[4] for r in res)


def main():
    t0 = time.time()
    counts, ok, slow = run(verbose="-v" in sys.argv)
    print("SMT " + " ".join(f"{m}={g}/{t}" for m, (g, t) in counts.items())
          + f" slowest={slow:.2f}s wall={time.time() - t0:.2f}s {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
