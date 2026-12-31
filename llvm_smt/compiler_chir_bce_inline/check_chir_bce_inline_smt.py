#!/usr/bin/env python3
"""Z3 models of CHIR range/BCE, inlining/escape/zero-init and mono/devirt guards.

Each model is a hand transcription of the cited source, not extracted code. A
`prove` needs satisfiable premises and an unsat negated goal. A `control`
removes one guard from the same model and must be satisfiable. `unknown` fails
both. [FIND] lines report source findings and never change the exit code.
Exit codes: 0 pass, 1 failure, 3 Z3 unavailable. The last is not 0 because
scripts/verify_all.py reports 0 as PASS and nothing would have been proved.
Z3 comes from the system, $Z3_PYTHONPATH or ./.deps (untracked).
"""
import os
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))


def load_z3():
    try:
        import z3
        return z3
    except ImportError:
        pass
    for path in (os.environ.get("Z3_PYTHONPATH"), os.path.join(HERE, ".deps")):
        if path and os.path.isdir(path):
            sys.path.insert(0, path)
            try:
                import z3
                return z3
            except ImportError:
                sys.path.remove(path)
    return None


z3 = load_z3()
if z3 is None:
    print("SKIPPED: Z3 is unavailable, no proof was run. Install python3-z3, or run "
          "python3 -m pip install --target .deps z3-solver in the suite directory")
    sys.exit(3)
from z3 import (And, Bool, Bools, BitVec, BitVecs, BitVecVal, Distinct, Function, If, Implies, Int, Ints,
                IntSort, LShR, Not, Or, SignExt, Solver, Sum, UGE, UGT, ULE, ULT, sat, unsat)

BUDGET_SECONDS = 120.0
RA = "packages/chir/src/opt/ArenaRangeAnalysis.cj"
RP = "packages/chir/src/opt/ArenaRangePropagation.cj"
FI = "packages/chir/src/opt/ArenaFunctionInline.cj"
IF = "packages/chir/src/opt/ArenaInlineFuel.cj"
EA = "packages/chir/src/opt/ArenaEscapeAnalysis.cj"
SO = "packages/chir/src/opt/ArenaSmallOpts.cj"
LE = "packages/chir/src/ArenaLocalEdits.cj"
DV = "packages/chir/src/opt/ArenaDevirtualization.cj"
MF = "packages/chir/src/translate/ArenaMonoFunctions.cj"

# case -> [(file, line, exact text on that line)]; the runner checks each one.
CITES = {
    "rank_order": [(RA, 69, "func Rank(bits: UInt64): UInt64 { (bits & mask) ^ sign }")],
    "index_target": [
        (RA, 59, "if (r.hi < sign || (r.lo >= sign && Bits(r.lo) >= length)) { return 1 }"),
        (RA, 60, "if (r.lo >= sign && Bits(r.hi) < length) { return 0 }")],
    "possible_bits": [(RA, 85, "return ((range.lo ^ sign) | varying) & range.possibleBits")],
    "bitand_transfer": [
        (RA, 90, "return if ((allowed & sign) == 0) { ArenaInterval(sign, Rank(allowed), allowed) }"),
        (RA, 1885, "return num.FromPossibleBits(num.PossibleBits(x) & num.PossibleBits(y))")],
    "join_fact": [
        (RA, 127, "if (rhs.lo >= old.lo && rhs.hi <= old.hi && possibleBits == oldBits) { return (old, false) }"),
        (RA, 128, "let lo = if (widen && rhs.lo < old.lo) { 0u64 } else { min(old.lo, rhs.lo) }")],
    "add_sub_endpoints": [
        (RA, 1957, "let low = ArenaArithmeticPoint(num, op, x.lo, if (op == ExprKind.SUB) { y.hi } else { y.lo }, strategy)"),
        (RA, 1959, "if ((low.isOverflow || high.isOverflow) && (!point ||")],
    "product_corners": [(RA, 2017, "if (product.isOverflow) { return num.Top() }")],
    "division_guard": [
        (RP, 170, "if (y.lo <= num.sign && y.hi >= num.sign) { return false }"),
        (RP, 173, "return num.sign == 0 || x.lo != 0 || y.lo > num.sign - 1 || y.hi < num.sign - 1")],
    "gap_compare": [(RA, 1315, "let diff = Int64(fwd) + roff - loff")],
    "step_less": [(RA, 1347, "if (below != ARENA_ORDER_LT || x == r) { continue }")],
    "inline_fuel": [
        (IF, 79, "public func CanAfford(cost: Int64): Bool { cost <= Remaining() }"),
        (FI, 453, "if (!controller.CanAfford(inlineCost)) {"),
        (FI, 470, "if (let Some(controller) <- fuel) { controller.Spend(inlineCost) }")],
    "inline_eligibility": [
        (FI, 406, "if (target == body.FunctionId() || graph.IsDirectRecursive(target)) {"),
        (FI, 414, "if (waveBodies.isNone() && HasThrowBoundary(target, source)) {"),
        (FI, 420, "if (row.signature == ARENA_INVALID_ID || Blacklisted(types, row)) { return InlineMiss(body, expr, target) }"),
        (FI, 463, "if (group.paramLen + 1 != body.FirstSuccessor(expr)) { return InlineMiss(body, expr, target) }")],
    "inline_threshold": [
        (FI, 984, "threshold = max(threshold, min(boosted, 96i64))"),
        (FI, 1011, "threshold = max(threshold, 40)"),
        (FI, 1016, "if (numeric) { threshold = max(threshold, if (singleCaller) { 40 } else { 32 }) }")],
    "escape_join": [(EA, 13, "if (IsGlobalEscape() || other.IsGlobalEscape()) { return GlobalEscape }")],
    "escape_propagation": [
        (EA, 689, "PropagateContents(location, contents)"),
        (EA, 699, "if (let Some(reason) <- location.heap) { Heap(child, reason) }"),
        (EA, 789, "HeapValue(source, ArenaEscapeReason.GlobalStorage)")],
    "escape_projection": [
        (EA, 741, "let precise = field < ESCAPE_FIELD_LIMIT && field < LayoutFields(baseTy) && rootTy == baseTy")],
    "zero_init_elision": [
        (SO, 216, "if (zero == ARENA_INVALID_ID || !OptIntrinsic(body, zero, IntrinsicKind.OBJECT_ZERO_VALUE) ||"),
        (SO, 218, "if (!ArenaIsFreshArrayFill(body, expr, body.Operand(expr, 0), body.Operand(expr, 1))) { return false }"),
        (LE, 206, "if (expr != constantLambda && body.OwnedGroups(expr).len != 0) { return false }"),
        (LE, 208, "if (body.Operand(expr, i) == array) { return false }")],
    "mono_members": [
        (MF, 56, "while (i < right.size && (used[i] || !SameMonoType(ty, right[i]))) { i++ }")],
    "mono_find_item": [(MF, 260, "previous.mangledName != item.mangledName")],
    "mono_can_use": [
        (MF, 133, "let fn = arena.typeArena.ReadFunction(caller ?? return false)"),
        (MF, 134, "return item.isConst && ArenaHasAttr((fn.attrBits, fn.attrHigh), Attribute.CONST) &&")],
    "devirt_resolve": [
        (DV, 361, "if (!IsClosed(base, closedWorld, packageName)) {"),
        (DV, 375, "if (!ArenaOptFinal(types, def.typeId) && !IsClosed(def, closedWorld, packageName)) {"),
        (DV, 383, "(method != target || self != thisType))) { return (ARENA_INVALID_ID, ARENA_INVALID_ID) }"),
        (DV, 726, "def.packageName == packageName &&")],
    "devirt_exhaustive": [
        (DV, 476, "if (targets.size == limit || def.packageName != packageName || def.extendedType != ARENA_INVALID_ID ||"),
        (DV, 513, "let exhaustive = closedWorld && targets.size >= 2 && IsPlainClass(root) &&"),
        (DV, 515, "ArenaOptAttr(root.attrBits, root.attrHigh, Attribute.ABSTRACT) &&")],
}

stats = {"proofs": 0, "controls": 0, "failed": []}


def ask(*constraints):
    solver = Solver()
    solver.set('timeout', 15000)
    solver.add(*constraints)
    return solver.check()


def report(kind, case, what, ok, detail=""):
    stats[kind] += 1
    if not ok:
        stats["failed"].append(f"{case}: {what}")
    where = ", ".join(f"{os.path.basename(f)}:{n}" for f, n, _ in CITES[case][:2])
    print(f"[{'PASS' if ok else 'FAIL'}] {'proof  ' if kind == 'proofs' else 'control'} {case}: {what} ({where}){detail}")


def prove(case, what, premises, goal):
    live = ask(*premises)
    result = ask(*premises, Not(goal))
    report("proofs", case, what, live == sat and result == unsat,
           "" if live == sat and result == unsat else f" premises={live} negation={result}")


def control(case, what, *constraints):
    result = ask(*constraints)
    report("controls", case, what, result == sat, "" if result == sat else f" got={result}")


def between(lo, x, hi):
    return And(ULE(lo, x), ULE(x, hi))


def umin(a, b):
    return If(ULE(a, b), a, b)


def umax(a, b):
    return If(UGE(a, b), a, b)


# ---------------------------------------------------------------- 1. ranges and BCE
def rank_order():
    a, b = BitVecs("a b", 64)
    sign = BitVecVal(1 << 63, 64)
    prove("rank_order", "rank order is signed order (Int64)", [], ULT(a ^ sign, b ^ sign) == (a < b))
    control("rank_order", "no sign flip", ULT(a, b) != (a < b))


def index_target():
    lo, hi, x, length = BitVecs("lo hi x length", 64)
    sign = BitVecVal(1 << 63, 64)
    index = x ^ sign
    in_bounds = And(index >= 0, ULT(index, length))
    base = [between(lo, x, hi)]
    trap = Or(ULT(hi, sign), And(UGE(lo, sign), UGE(lo ^ sign, length)))
    safe = And(UGE(lo, sign), ULT(hi ^ sign, length))
    prove("index_target", "target 0 (check removed) means every index is in bounds", base + [safe], in_bounds)
    prove("index_target", "target 1 means every index is out of bounds", base + [trap], Not(in_bounds))
    control("index_target", "drop r.lo >= sign", *base, ULT(hi ^ sign, length), Not(in_bounds))
    control("index_target", "use <= length", *base, UGE(lo, sign), ULE(hi ^ sign, length), Not(in_bounds))


def smear(v, width):
    step = 1
    while step < width:
        v = v | LShR(v, step)
        step *= 2
    return v


def possible(lo, hi, mask, sign, width, smeared=True):
    varying = lo ^ hi
    return ((lo ^ sign) | (smear(varying, width) if smeared else varying)) & mask


def possible_bits():
    w = 32
    lo, hi, x, mask = BitVecs("lo hi x mask", w)
    sign = BitVecVal(1 << (w - 1), w)
    bits = x ^ sign
    base = [between(lo, x, hi), bits & ~mask == 0]
    prove("possible_bits", "every member's bits are allowed (32-bit)", base,
          bits & ~possible(lo, hi, mask, sign, w) == 0)
    control("possible_bits", "no smear below the top differing bit", *base,
            bits & ~possible(lo, hi, mask, sign, w, smeared=False) != 0)


def bitand_transfer():
    w = 64
    x, y, ax, ay = BitVecs("x y ax ay", w)
    sign = BitVecVal(1 << (w - 1), w)
    allowed, value = ax & ay, x & y
    base = [x & ~ax == 0, y & ~ay == 0]
    nonneg = between(sign, value ^ sign, allowed ^ sign)
    prove("bitand_transfer", "x & y lies in FromPossibleBits (Int64)", base,
          And(value & ~allowed == 0, Implies(allowed & sign == 0, nonneg)))
    control("bitand_transfer", "drop the sign test", *base, Not(nonneg))


def join_fact():
    w = 16
    ol, oh, om, rl, rh, rm, v = BitVecs("ol oh om rl rh rm v", w)
    widen = Bool("widen")
    sign, top = BitVecVal(1 << (w - 1), w), BitVecVal((1 << w) - 1, w)
    joins = Or(om != top, rm != top, And(ol == oh, rl == rh))
    old_bits = If(joins, possible(ol, oh, om, sign, w), top)
    bits = If(joins, old_bits | possible(rl, rh, rm, sign, w), top)
    inside = And(UGE(rl, ol), ULE(rh, oh))
    lo = If(And(widen, ULT(rl, ol)), BitVecVal(0, w), umin(ol, rl))
    hi = If(And(widen, UGT(rh, oh)), top, umax(oh, rh))
    widened = And(widen, Or(ULT(lo, umin(ol, rl)), UGT(hi, umax(oh, rh)), bits != old_bits))

    def member(a, b, m):
        return And(between(a, v, b), (v ^ sign) & ~m == 0)

    def result(keep):
        return If(keep, member(ol, oh, om), member(lo, hi, If(widened, top, bits)))
    base = [ULE(ol, oh), ULE(rl, rh), Or(member(ol, oh, om), member(rl, rh, rm))]
    prove("join_fact", "join keeps every value of both inputs, widened or not (16-bit)", base,
          result(And(inside, bits == old_bits)))
    control("join_fact", "keep old on bounds alone, ignoring the mask", *base, Not(result(inside)))


def add_sub_endpoints():
    w = 16
    xl, xh, yl, yh, x, y = [SignExt(4, v) for v in BitVecs("xl xh yl yh x y", w)]
    low, high = -(1 << (w - 1)), (1 << (w - 1)) - 1
    base = [xl <= x, x <= xh, yl <= y, y <= yh]

    def fits(v):
        return And(v >= low, v <= high)
    prove("add_sub_endpoints", "ADD: clean endpoints bound the sum, which cannot overflow (Int16)",
          base + [fits(xl + yl), fits(xh + yh)], And(fits(x + y), xl + yl <= x + y, x + y <= xh + yh))
    prove("add_sub_endpoints", "SUB: clean swapped endpoints bound the difference (Int16)",
          base + [fits(xl - yh), fits(xh - yl)], And(fits(x - y), xl - yh <= x - y, x - y <= xh - yl))
    control("add_sub_endpoints", "drop the high-endpoint overflow test", *base, fits(xl + yl), Not(fits(x + y)))
    control("add_sub_endpoints", "SUB without swapping y", *base, fits(xl - yl), fits(xh - yh),
            Not(And(xl - yl <= x - y, x - y <= xh - yh)))


def product_corners():
    w = 5  # Narrow on purpose: the corner argument does not depend on width.
    xl, xh, yl, yh, x, y = [SignExt(w, v) for v in BitVecs("xl xh yl yh x y", w)]
    low, high = -(1 << (w - 1)), (1 << (w - 1)) - 1
    base = [xl <= x, x <= xh, yl <= y, y <= yh]
    corners = [xl * yl, xl * yh, xh * yl, xh * yh]

    def bounded(cs):
        return And(Or([c <= x * y for c in cs]), Or([x * y <= c for c in cs]))
    clean = [And(c >= low, c <= high) for c in corners]
    prove("product_corners", "four clean corners bound every product (Int5)", base + clean,
          And(x * y >= low, x * y <= high, bounded(corners)))
    control("product_corners", "only lo*lo and hi*hi", *base, *clean, Not(bounded([corners[0], corners[3]])))


def division_guard():
    w = 64
    xl, xh, yl, yh, x, y = BitVecs("xl xh yl yh x y", w)
    sign = BitVecVal(1 << (w - 1), w)
    base = [between(xl, x, xh), between(yl, y, yh)]
    no_zero = Not(And(ULE(yl, sign), UGE(yh, sign)))
    no_min = Or(xl != 0, UGT(yl, sign - 1), ULT(yh, sign - 1))
    defined = And(y != sign, Not(And(x == 0, y == sign - 1)))
    prove("division_guard", "never-overflow DIV/MOD excludes 0 and MIN/-1 (Int64)", base + [no_zero, no_min], defined)
    control("division_guard", "drop the MIN/-1 guard", *base, no_zero, Not(defined))
    control("division_guard", "drop the zero guard", *base, no_min, Not(defined))


def gap_compare():
    a, b, g, lo, ro, left, right, k = Ints("a b g loff roff left right k")
    m = 1 << 63
    limit = 1_000_000_000
    base = [-m <= a, a < m, -m <= b, b < m, g > 0, a + g <= b, -limit <= lo, lo <= limit, -limit <= ro, ro <= limit,
            -m <= left, left < m, -m <= right, right < m, right == b + ro]
    diff = g + ro - lo
    goal = And(Implies(diff >= 1, left < right), Implies(diff == 0, left <= right))
    prove("gap_compare", "a gap plus THROWING offsets decides the order", base + [left == a + lo], goal)
    control("gap_compare", "accept WRAPPING offsets", *base, left == a + lo + k * 2 * m, Not(goal))


def step_less():
    b, x, r = Ints("b x r")
    prove("step_less", "b < x < r gives b + 1 < r", [b < x, x < r], b + 1 < r)
    control("step_less", "accept b <= x", b <= x, x < r, Not(b + 1 < r))


# ---------------------------------------------------------------- 2. inlining, escape, zero-init
def inline_fuel():
    requested, spent, cost = Ints("requested spent cost")
    limited = Bool("limited")
    budget = If(requested > 0, requested, 0)
    remaining = If(budget - spent > 0, budget - spent, 0)
    base = [spent >= 0, spent <= budget, cost >= 1]
    after = If(limited, spent + cost, spent)
    prove("inline_fuel", "one expansion keeps spent <= budget, so Spend cannot trap",
          base + [Implies(limited, cost <= remaining)], And(after >= 0, after <= budget))
    control("inline_fuel", "spend without CanAfford", *base, after > budget)


def inline_eligibility():
    names = "self_call recursive wave boundary blacklisted forced small within_cost affordable arity"
    self_call, recursive, wave, boundary, black, forced, small, cost, afford, arity = Bools(names)
    guards = {
        "recursion": Not(Or(self_call, recursive)),
        "throw boundary": Not(And(Not(wave), boundary)),
        "blacklist": Not(black),
        "arity": arity,
        "cost": Or(forced, small, cost),
        "fuel": Or(forced, afford),
    }
    legal = And(Not(self_call), Not(recursive), Not(black), arity, Implies(boundary, wave))
    prove("inline_eligibility", "forced or tiny callees still pass every legality guard",
          list(guards.values()), legal)
    for name in ("recursion", "throw boundary", "blacklist", "arity"):
        control("inline_eligibility", f"drop {name}", *[g for n, g in guards.items() if n != name], Not(legal))


def thresholds():
    """WithinCost below Os at O2/O3; returns inputs, ranges and the threshold per variant."""
    single, operator, profile_hot, numeric, callback, direct = Bools("single operator phot numeric callback direct")
    scale = Int("scale")
    start = If(operator, 24, If(single, 24, 20))
    boosted = If(single, 48, 36) * scale

    def final(is_numeric, has_callback, cap=True):
        lifted = If(boosted < 96, boosted, 96) if cap else boosted
        t = If(And(profile_hot, lifted > start), lifted, start)
        cb_t = If(direct, 96, 40)
        t = If(And(has_callback, cb_t > t), cb_t, t)
        num_t = If(single, 40, 32)
        return If(And(is_numeric, num_t > t), num_t, t)
    # A function-typed parameter is not numeric, so both cannot hold.
    rules = [scale >= 1, scale <= 4, Not(And(numeric, callback))]
    return rules, final, (single, profile_hot, numeric, callback, direct)


def inline_threshold():
    rules, final, (_, _, numeric, callback, _) = thresholds()
    value = final(numeric, callback)
    prove("inline_threshold", "the threshold stays within 20..96", rules, And(value >= 20, value <= 96))
    control("inline_threshold", "drop min(boosted, 96)", *rules, final(numeric, callback, cap=False) > 96)


def escape_join():
    a, b, c = Ints("a b c")
    base = [And(v >= 0, v <= 2) for v in (a, b, c)]  # NoEscape, ArgEscape, GlobalEscape

    def join(p, q, first=True):
        rest = If(p == 0, q, p)
        return If(Or(p == 2, q == 2), 2, rest) if first else rest
    prove("escape_join", "Join is a commutative, associative upper bound", base,
          And(join(a, b) == join(b, a), join(a, join(b, c)) == join(join(a, b), c), join(a, b) >= a, join(a, b) >= b))
    control("escape_join", "drop the GlobalEscape test", *base, join(a, b, first=False) < b)


def escape_propagation():
    n = 4
    heap = [Bool(f"heap{i}") for i in range(n)]
    direct = [[Bool(f"d{i}{j}") for j in range(n)] for i in range(n)]
    field = [[Bool(f"f{i}{j}") for j in range(n)] for i in range(n)]
    leaked = [Bool(f"leak{i}") for i in range(n)]  # Stored through an unknown destination.
    pairs = [(i, j) for i in range(n) for j in range(n)]
    seed = [Implies(leaked[i], heap[i]) for i in range(n)]
    through_direct = [Implies(And(heap[i], direct[i][j]), heap[j]) for i, j in pairs]
    through_field = [Implies(And(heap[i], field[i][j]), heap[j]) for i, j in pairs]
    reach = leaked
    for _ in range(n - 1):
        reach = [Or(reach[j], *[And(reach[i], Or(direct[i][j], field[i][j])) for i in range(n)]) for j in range(n)]
    sound = And([Implies(reach[i], heap[i]) for i in range(n)])
    prove("escape_propagation", "at the fixpoint all memory reachable from a leak is heap (4 objects)",
          seed + through_direct + through_field + [Or(leaked)], sound)
    control("escape_propagation", "skip fieldContents", *seed, *through_direct, Not(sound))
    control("escape_propagation", "ignore stores to unknown places", *through_direct, *through_field, Not(sound))


def escape_projection():
    root, tw, tr, f, g, limit = Ints("root tw tr f g limit")
    offset = Function("offset", IntSort(), IntSort(), IntSort())
    any_field = -1
    base = [f >= 0, g >= 0, limit > 0, offset(tw, f) == offset(tr, g),
            Implies(And(tw == tr, f != g), offset(tw, f) != offset(tr, g))]

    def found(typed):
        wrote = If(And(f < limit, Or(not typed, tw == root)), f, any_field)
        read = If(And(g < limit, Or(not typed, tr == root)), g, any_field)
        return Or(wrote == any_field, read == any_field, wrote == read)
    prove("escape_projection", "a load sees each store to the same offset, across casts", base, found(True))
    control("escape_projection", "drop rootTy == baseTy", *base, Not(found(False)))


def zero_init_elision():
    n = 3
    mentions = [Bool(f"mentions{i}") for i in range(n)]
    owns = [Bool(f"owns{i}") for i in range(n)]
    writes = [Bool(f"writes{i}") for i in range(n)]
    stored = [BitVec(f"stored{i}", 8) for i in range(n)]
    fill = BitVec("fill", 8)
    cell = BitVecVal(0, 8)  # Allocation zeroes the payload.
    for w, v in zip(writes, stored):
        cell = If(w, v, cell)
    # Only an expression that names the array, or owns a nested body, can reach a fresh one.
    base = [Implies(writes[i], Or(mentions[i], owns[i])) for i in range(n)]
    no_mention, no_owned = Not(Or(mentions)), Not(Or(owns))
    prove("zero_init_elision", "dropping a zero fill leaves the element unchanged",
          base + [no_mention, no_owned, fill == 0], cell == fill)
    control("zero_init_elision", "allow earlier uses of the array", *base, no_owned, fill == 0, cell != fill)
    control("zero_init_elision", "allow owned groups", *base, no_mention, fill == 0, cell != fill)
    control("zero_init_elision", "allow a nonzero fill value", *base, no_mention, no_owned, cell != fill)


# ---------------------------------------------------------------- 3. monomorphization and devirtualization
def mono_members():
    n = 3
    left = [Int(f"l{i}") for i in range(n)]
    right = [Int(f"r{i}") for i in range(n)]  # Equal integers stand for SameMonoType.

    def greedy(track):
        used, ok = [z3.BoolVal(False)] * n, z3.BoolVal(True)
        for ty in left:
            open_ = [And(ty == right[i], Not(used[i])) if track else ty == right[i] for i in range(n)]
            pick = [And(open_[i], Not(Or(open_[:i]))) for i in range(n)]
            ok = And(ok, Or(open_))
            used = [Or(used[i], pick[i]) for i in range(n)]
        return ok
    same = And([Sum([If(v == t, 1, 0) for v in left]) == Sum([If(v == t, 1, 0) for v in right]) for t in left + right])
    prove("mono_members", "greedy matching is multiset equality (3 members)", [], greedy(True) == same)
    control("mono_members", "drop used[i]", greedy(False), Not(same))


def mono_find_item():
    n = 3
    match = [Bool(f"m{i}") for i in range(n)]
    name = [Int(f"n{i}") for i in range(n)]

    def scan():
        found, has, threw = Int("none"), z3.BoolVal(False), z3.BoolVal(False)
        for m, item in zip(match, name):
            threw = Or(threw, And(m, has, found != item))
            found, has = If(m, item, found), Or(has, m)
        return found, has, threw
    found, has, threw = scan()
    unique = And([Implies(match[i], name[i] == found) for i in range(n)])
    prove("mono_find_item", "without an exception all matches share the returned symbol", [has, Not(threw)], unique)
    control("mono_find_item", "drop the ambiguity check", has, Not(unique))


def mono_can_use():
    generic, item_const, has_caller, const, init, imported, noinline = Bools(
        "generic item_const has_caller const init imported noinline")
    body = And(item_const, const, Or(init, And(imported, noinline)))
    allowed = Or(Not(generic), And(has_caller, body))
    # Policy: a symbol without its own specialization is only for const evaluation.
    policy = Implies(generic, And(has_caller, item_const, const))
    prove("mono_can_use", "a generic symbol is used only from a known const caller", [allowed], policy)
    control("mono_can_use", "accept an unknown caller", Or(Not(generic), body), Not(policy))
    control("mono_can_use", "drop item.isConst",
            Or(Not(generic), And(has_caller, const, Or(init, And(imported, noinline)))), Not(policy))


def devirt_resolve():
    n = 3  # Class 0 is the receiver, 1 extends 0, 2 extends 1.
    local, final, private, sealed, abstract = [[Bool(f"{k}{i}") for i in range(n)]
                                               for k in ("local", "final", "private", "sealed", "abstract")]
    method = [Int(f"method{i}") for i in range(n)]
    closed_world = Bool("closed_world")
    target, runtime, parent, outside = Ints("target runtime parent outside")
    closed = [And(local[i], Or(closed_world, private[i], sealed[i])) for i in range(n)]
    known = Or([And(runtime == i, Not(abstract[i]), outside == method[i]) for i in range(n)])
    # An unseen subclass may extend any class that is neither final nor closed, with its own override.
    unseen = And(runtime == n, Or([And(parent == i, Not(final[i]), Not(closed[i])) for i in range(n)]))
    world = [Or(known, unseen), Not(final[0]), Not(final[1])]
    base_closed = closed[0]
    all_closed = [Or(final[i], closed[i]) for i in range(n)]
    agree = [Implies(Not(abstract[i]), method[i] == target) for i in range(n)]
    prove("devirt_resolve", "a resolved call reaches the receiver's method, in any world",
          world + [base_closed] + all_closed + agree, outside == target)
    control("devirt_resolve", "check only that the root is closed", *world, base_closed, *agree, outside != target)
    control("devirt_resolve", "drop target agreement", *world, base_closed, *all_closed,
            Or([target == m for m in method]), outside != target)


def devirt_exhaustive():
    n = 5
    abstract = [Bool(f"abstract{i}") for i in range(n)]  # Class 0 is the root.
    runtime = Int("runtime")
    count = Sum([If(abstract[i], 0, 1) for i in range(1, n)])
    base = [count >= 2, count <= 4, Or([And(runtime == i, Not(abstract[i])) for i in range(n)])]
    covered = Or([And(runtime == i, Not(abstract[i])) for i in range(1, n)])
    prove("devirt_exhaustive", "with an abstract root some arm matches, so the last needs no test",
          base + [abstract[0]], covered)
    control("devirt_exhaustive", "allow a concrete root", *base, Not(covered))


MODELS = [rank_order, index_target, possible_bits, bitand_transfer, join_fact, add_sub_endpoints, product_corners,
          division_guard, gap_compare, step_less, inline_fuel, inline_eligibility, inline_threshold, escape_join,
          escape_propagation, escape_projection, zero_init_elision, mono_members, mono_find_item, mono_can_use,
          devirt_resolve, devirt_exhaustive]


def find_hot_threshold():
    rules, final, (single, hot, _, _, _) = thresholds()
    no, yes = z3.BoolVal(False), z3.BoolVal(True)
    solver = Solver()
    solver.set('timeout', 15000)
    solver.add(*rules, hot, final(yes, no) < final(no, no))
    if solver.check() != sat:
        return None
    m = solver.model()

    def at(v):
        return m.eval(v, model_completion=True)
    always = ask(*rules, hot, final(yes, no) >= final(no, no)) == unsat
    return (f"{FI}:995 overwrites the profile-hot boost from {FI}:963 without max. A profile-hot all-numeric "
            f"helper at O2/O3 gets threshold {at(final(yes, no))} where the boost gave {at(final(no, no))} "
            f"(singleCaller={at(single)}, hotScale={at(Int('scale'))}); "
            f"{'it is lower for every input' if always else 'it is lower for some inputs'}. "
            f"{FI}:990 also resets it to 40 for a function-typed parameter with no direct callback. "
            "Effect: missed inlining only, not a miscompile.")


def main():
    start = time.monotonic()
    for model in MODELS:
        try:
            model()
        except Exception as error:  # A broken model must fail the run.
            stats["failed"].append(f"{model.__name__}: {type(error).__name__}: {error}")
            print(f"[FAIL] {model.__name__}: {type(error).__name__}: {error}")
    try:
        finding = find_hot_threshold()
        print(f"[FIND] {finding}" if finding else "[FIND] none confirmed")
    except Exception as error:
        print(f"[FIND] probe error, ignored: {type(error).__name__}: {error}")
    elapsed = time.monotonic() - start
    if elapsed >= BUDGET_SECONDS:
        stats["failed"].append(f"took {elapsed:.1f}s, limit {BUDGET_SECONDS:.0f}s")
    print(f"z3 {z3.get_version_string()}: {len(MODELS)} models, {stats['proofs']} proofs, "
          f"{stats['controls']} controls, {len(stats['failed'])} failed, {elapsed:.2f}s")
    for line in stats["failed"]:
        print(f"  failed: {line}")
    return 1 if stats["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
