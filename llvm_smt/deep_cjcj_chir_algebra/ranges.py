"""Inclusive rank intervals and independent concrete witnesses for transfers."""

import re
from functools import cache

import z3 as z

from algebra import CMP
from core import RANGE, body, check, cj, relation


def inside(t, v):
    return z.And(z.ULE(t[0], v), z.ULE(v, t[1]))


def subset(x, y):
    return z.And(z.UGE(x[0], y[0]), z.ULE(x[1], y[1]))


def equal(x, y):
    return z.And(*[a == b for a, b in zip(x, y)])


def profile(src, old, rhs, widen=False, mutation=None, mask=-1):
    # The early return is inside the hull, so rank endpoints are independent of mask policy.
    env = {
        "old.lo": old[0],
        "old.hi": old[1],
        "rhs.lo": rhs[0],
        "rhs.hi": rhs[1],
        "widen": z.BoolVal(widen),
        "num.mask": z.BitVecVal(mask, old[0].size()),
    }
    out = []
    for field in ("lo", "hi"):
        pred, bound, merge = src.read(r"let " + field + r" = if \((.*?)\) \{ (.*?) \} else \{ (.*?) \}")
        if field == "lo" and mutation:
            merge = mutation
        out.append(z.If(cj(pred, env), cj(bound, env), cj(merge, env)))
    return tuple(out)


def intersection(src, x, y, mutation=None):
    lo, hi, mask = src.read(r"let common = ArenaInterval\((\w+\(.*?\)), (\w+\(.*?\)), (.*?)\)")
    env = {
        k + "." + f: v for k, t in (("x", x), ("y", y)) for f, v in zip(("lo", "hi", "possibleBits"), t)
    }
    return tuple(cj(expr, env) for expr in (mutation or lo, hi, mask)[: len(x)])


def lattice():
    join = body(RANGE, "ArenaJoinFact").need(
        "rhs.lo >= old.lo && rhs.hi <= old.hi && possibleBits == oldBits",
        "return (old, false)",
        "num.Normalize(ArenaInterval(lo, hi,",
    )
    meet = body(RANGE, "ArenaRangeAnalysis.RefineEdge")
    a, b, c = [z.BitVecs(k + "l " + k + "h", 64) for k in "abc"]
    valid = z.And(*[z.ULE(*t) for t in [a, b, c]])

    def prop(name, law, mutation):
        return check(
            join,
            "interval_" + name,
            "rank hull " + name,
            "replace lower merge by " + mutation,
            valid,
            law(lambda x, y: profile(join, x, y)),
            law(lambda x, y: profile(join, x, y, mutation=mutation)),
        )

    yield prop("commutative", lambda j: equal(j(a, b), j(b, a)), "old.lo")
    yield prop("associative", lambda j: equal(j(j(a, b), c), j(a, j(b, c))), "old.lo - rhs.lo")
    yield prop("idempotent", lambda j: equal(j(a, a), a), "old.lo + 1")
    yield prop(
        "upper_bound", lambda j: z.And(subset(a, j(a, b)), subset(b, j(a, b))), "max(old.lo, rhs.lo)"
    )
    yield prop(
        "least", lambda j: z.Implies(z.And(subset(a, c), subset(b, c)), subset(j(a, b), c)), "old.lo & 0"
    )
    widened = profile(join, a, b, True)
    yield check(
        join,
        "interval_widen",
        "widening includes both inputs",
        "retain old bounds",
        valid,
        z.And(subset(a, widened), subset(b, widened)),
        subset(b, a),
    )
    yield check(
        join,
        "interval_widen_stable",
        "a repeated backedge stabilizes",
        "shrink to incoming bounds",
        valid,
        equal(profile(join, widened, b, True), widened),
        equal(b, widened),
    )

    def mono(change):
        return subset(intersection(meet, a, c, change), intersection(meet, b, c, change))

    yield check(
        meet,
        "interval_meet_monotone",
        "intersection preserves inclusion",
        "read upper endpoint for lower",
        z.And(valid, subset(a, b)),
        mono(None),
        mono("max(x.hi, y.lo)"),
    )
    p = z.BitVec("point", 64)
    for key, pre, law, bad in (
        ("greatest", z.And(subset(c, a), subset(c, b)), lambda m: subset(c, m), "max(x.hi, y.lo)"),
        (
            "lower",
            z.And(inside(a, p), inside(b, p)),
            lambda m: z.And(subset(m, a), subset(m, b)),
            "min(x.lo, y.lo)",
        ),
    ):
        yield check(
            meet,
            "interval_meet_" + key,
            "nonempty meet " + key,
            "lower bound " + bad,
            z.And(valid, pre),
            law(intersection(meet, a, b)),
            law(intersection(meet, a, b, bad)),
        )


@cache
def shifts():
    src = body(RANGE, "ArenaNumber.PossibleBits")
    src.need(
        "var varying = range.lo ^ range.hi", "return ((range.lo ^ sign) | varying) & range.possibleBits"
    )
    return tuple(map(int, re.findall(r"varying \|= varying >> (\d+)", src.code)))


def possible(t, sign, omit=False):
    lo, hi, mask = t
    varying = lo ^ hi
    for amount in shifts()[int(omit) :]:
        varying |= z.LShR(varying, amount)
    return ((lo ^ sign) | varying) & mask


def masked_join(a, b, sign=0, widen=False, mutate=False):
    """UInt8 or Int8 values, with full UInt64 storage for the default mask."""
    src = body(RANGE, "ArenaJoinFact")
    src.need(
        "let oldBits = if (joinsBits) { num.PossibleBits(old) } else { UInt64.Max }",
        "if (widened) { UInt64.Max } else { possibleBits }",
    )
    norm = body(RANGE, "ArenaNumber.Normalize")
    full = z.BitVecVal(-1, 64)
    env = {
        "refine": z.BoolVal(True),
        "num.width": 8,
        "UInt64.Max": full,
        "old.possibleBits": a[2],
        "rhs.possibleBits": b[2],
        "old.Single()": a[0] == a[1],
        "rhs.Single()": b[0] == b[1],
    }
    use = cj(src.read(r"let joinsBits = (.*?) let oldBits"), env)
    prev = z.If(use, possible(a, sign), full)
    op = src.read(r"if \(joinsBits\) \{ oldBits ([|&]) num.PossibleBits\(rhs\)")
    union = cj("x " + ("&" if mutate else op) + " y", {"x": prev, "y": possible(b, sign)})
    bits = z.If(use, union, full)
    keep = z.And(subset(b, a), bits == prev)
    lo, hi = profile(src, a, b, widen, mask=255)
    dropped = z.And(
        widen,
        z.Or(
            z.And(z.ULT(lo, a[0]), z.ULT(lo, b[0])),
            z.And(z.UGT(hi, a[1]), z.UGT(hi, b[1])),
            bits != prev,
        ),
    )
    bits = z.If(dropped, full, bits)
    span = possible((lo, hi, full), sign)
    redundant = cj(
        norm.read(r"if \((range.Single\(\).*?)\) \{ return ArenaInterval"),
        {"range.Single()": lo == hi, "range.possibleBits": bits, "mask": 255, "span": span},
    )
    return lo, hi, z.If(keep, a[2], z.If(redundant, full, bits))


def admits(t, p, sign):
    return z.And(inside(t, p), ((p ^ sign) & ~t[2]) == 0)


def masks():
    def fact(name):
        l, h, m = z.BitVecs(name + "l " + name + "h " + name + "m", 8)
        mask = z.If(z.Bool(name + "_default"), z.BitVecVal(-1, 64), z.ZeroExt(56, m))
        return z.ZeroExt(56, l), z.ZeroExt(56, h), mask

    a, b = fact("a"), fact("b")
    p = z.ZeroExt(56, z.BitVec("point", 8))
    for sign, tag in ((0, "UInt8"), (128, "Int8")):
        valid = z.And(z.ULE(a[0], a[1]), z.ULE(b[0], b[1]), z.ULE(a[1], 255), z.ULE(b[1], 255))
        yield check(
            body(RANGE, "ArenaNumber.PossibleBits"),
            tag + "_prefix",
            "every concrete bit survives prefix smear",
            "omit first shift",
            z.And(valid, admits(a, p, sign)),
            ((p ^ sign) & ~possible(a, sign)) == 0,
            ((p ^ sign) & ~possible(a, sign, True)) == 0,
        )
        for widen in [False, True]:
            joined = masked_join(a, b, sign, widen)
            mutant = a if widen else masked_join(a, b, sign, False, True)
            yield check(
                body(RANGE, "ArenaJoinFact"),
                tag + ("_masked_widen" if widen else "_masked_join"),
                "every represented input survives",
                "keep old" if widen else "intersect bit masks",
                z.And(valid, z.Or(admits(a, p, sign), admits(b, p, sign))),
                admits(joined, p, sign),
                admits(mutant, p, sign),
            )
        src = body(RANGE, "ArenaRangeAnalysis.RefineEdge")
        met = intersection(src, a, b)
        yield check(
            src,
            tag + "_masked_meet",
            "equal-edge witness retained",
            "subtract rhs mask",
            z.And(valid, admits(a, p, sign), admits(b, p, sign)),
            admits(met, p, sign),
            admits((*met[:2], a[2] & ~b[2]), p, sign),
        )


def comparisons():
    comp = body(RANGE, "CompareBounds")
    comp.need(
        "if (yes) { return ArenaInterval(1, 1) }",
        "if (no) { return ArenaInterval(0, 0) }",
        "return ArenaInterval(0, 1)",
    )
    src = body(RANGE, "ArenaRangeAnalysis.RefineEdge")
    src.need(
        "(k == ExprKind.EQUAL && truth) || (k == ExprKind.NOTEQUAL && !truth)",
        "let a = ArenaIndexOfValue(if (less) { l } else { r })",
        "let b = ArenaIndexOfValue(if (less) { r } else { l })",
    )
    x, y = z.BitVecs("xl xh", 64), z.BitVecs("yl yh", 64)
    p, q = z.BitVecs("p q", 64)
    same = z.Bool("same")
    pre = z.And(inside(x, p), inside(y, q), z.Implies(same, p == q))
    env = {
        "x.lo": x[0],
        "x.hi": x[1],
        "y.lo": y[0],
        "y.hi": y[1],
        "same": same,
        "x.Single()": x[0] == x[1],
        "y.Single()": y[0] == y[1],
    }
    for op, sym in CMP.items():
        cond = relation(sym, p, q)
        pair = comp.arms()[op if op != "NOTEQUAL" else "_"].split(" } if (yes)")[0]
        yes, no = [cj(e, env) for e in pair[1:-1].split(", ")]
        yield check(
            comp,
            "compare_bounds_" + op.lower(),
            "forced outcomes agree with concrete ranks",
            "swap true and false outcomes",
            pre,
            z.And(z.Implies(yes, cond), z.Implies(no, z.Not(cond))),
            z.And(z.Implies(yes, z.Not(cond)), z.Implies(no, cond)),
        )
        for truth in (True, False):
            if op in ("EQUAL", "NOTEQUAL"):
                continue
            mapping = {"k": op, "truth": truth, **{"ExprKind." + key: key for key in CMP}}
            less = z.is_true(z.simplify(cj(src.read(r"let less = (.*?) let strict"), mapping)))
            strict = z.is_true(z.simplify(cj(src.read(r"let strict = (.*?) let a ="), mapping)))
            a, b, u, v = (x, y, p, q) if less else (y, x, q, p)
            delta = int(
                src.read(r"let delta = if \(strict\) \{ (\d+)u64 \} else \{ (\d+)u64")[int(not strict)]
            )

            def kept(d, a=a, b=b, u=u, v=v):
                ctx = {
                    "state[a].lo": a[0],
                    "state[a].hi": a[1],
                    "state[b].lo": b[0],
                    "state[b].hi": b[1],
                    "delta": d,
                }
                ctx["floor"] = cj(src.read(r"let floor = (.*?) Write\(a,"), ctx)
                hi = cj(
                    src.read(r"Write\(a, ArenaInterval\(state\[a\].lo, (.*?), state\[a\].possibleBits"),
                    ctx,
                )
                lo = cj(src.read(r"Write\(b, ArenaInterval\((.*?), state\[b\].hi"), ctx)
                return z.And(inside((a[0], hi), u), inside((lo, b[1]), v))

            yield check(
                src,
                "refine_" + op.lower() + "_" + str(truth).lower(),
                "feasible branch retains both values",
                "increment strictness offset",
                z.And(pre, cond == truth, z.Not(z.Or(yes, no))),
                kept(delta),
                kept(delta + 1),
            )


def ranks():
    src = body(RANGE, "ArenaNumber.Rank")
    inv = body(RANGE, "ArenaNumber.Bits")
    init = body(RANGE, "ArenaNumber.init")
    init.need(
        "sign = if (kind >= 1 && kind <= 5) { 1u64 << (width - 1) } else { 0u64 }",
        "if (width == 64 || (kind >= 11 && kind <= 13)) { UInt64.Max } else { (1u64 << width) - 1 }",
    )
    a, b = z.BitVecs("a b", 64)
    for k, u, width in re.findall(r"case (\d+) \| (\d+) => (\d+)u64", init.code):
        w = int(width)
        for kind in (int(k), int(u)):
            signed = kind <= 5
            tag = ("Int" if signed else "UInt") + width
            mask = (1 << w) - 1
            sign = (1 << (w - 1)) if signed else 0

            def rank(v, mask=mask, sign=sign):
                return cj(src.code, {"bits": v, "mask": mask, "sign": sign})

            def low(v, w=w):
                return z.Extract(w - 1, 0, v)

            order = relation("<", low(a), low(b), signed)
            yield check(
                src,
                tag + "_rank_order",
                "biased ranks preserve typed ordering",
                "invert sign bias",
                True,
                z.ULT(rank(a), rank(b)) == order,
                z.ULT(rank(a) ^ (1 << (w - 1)), rank(b) ^ (1 << (w - 1))) == order,
            )
            raw = cj(inv.read(r"let raw = (.*?) return"), {"rank": rank(a), "sign": sign})
            guard, t, f = inv.read(r"return if \((.*?)\) \{ (.*?) \} else \{ (.*?) \}")
            env = {"raw": raw, "sign": sign, "mask": mask, "UInt64.Max": z.BitVecVal(-1, 64)}
            bits = z.If(cj(guard, env), cj(t, env), cj(f, env))
            expected = (z.SignExt if signed else z.ZeroExt)(64 - w, low(a))
            yield check(
                inv,
                tag + "_rank_decode",
                "round trip yields canonical cell",
                "clear top payload bit",
                True,
                bits == expected,
                (bits & ~(1 << (w - 1))) == expected,
            )


def cases():
    yield from lattice()
    yield from masks()
    yield from comparisons()
    yield from ranks()
