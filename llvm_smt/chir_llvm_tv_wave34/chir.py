"""Local CHIR simulations, with explicit reachability and data-flow premises."""

import re

import z3 as z

from core import OPT, body, bv, capture, check, cmp, extend, low, need, refinement

RANGE = OPT + "ArenaRangeAnalysis.cj"
INLINE = OPT + "ArenaFunctionInline.cj"
SROA = OPT + "ArenaScalarReplacement.cj"


def intervals():
    init = body(RANGE, "ArenaNumber.init").code
    need(init, "case 5 | 10 => targetPtrBits", "(1u64 << width) - 1", "1u64 << (width - 1)")
    rank = body(RANGE, "Rank")
    bits = body(RANGE, "Bits")
    need(rank.code, "(bits & mask) ^ sign")
    need(bits.code, "raw = rank ^ sign", "(raw & sign) != 0", "raw | (UInt64.Max ^ mask)")
    index = body(RANGE, "IndexTarget")
    need(
        index.code,
        "r.hi < sign || (r.lo >= sign && Bits(r.lo) >= length)",
        "r.lo >= sign && Bits(r.hi) < length",
    )
    possible = body(RANGE, "PossibleBits")
    shifts = list(map(int, re.findall(r"varying \|= varying >> (\d+)", possible.code)))
    need(possible.code, "range.lo ^ range.hi", "((range.lo ^ sign) | varying) & range.possibleBits")
    for w in (8, 16, 32, 64):
        x, y, lo, hi, mask = z.BitVecs("x y lo hi allowed", w)
        sign = 1 << (w - 1)
        length = z.BitVec("length", 64)
        check(
            rank,
            f"rank_i{w}",
            x < y,
            z.ULT(x ^ sign, y ^ sign),
            z.ULT(x, y),
            "rank order equals signed machine order",
            "omit sign flip",
        )
        raw = extend(x ^ sign, 64)
        if w < 64:
            check(
                bits,
                f"unrank_i{w}",
                extend(x + sign, 64, True),
                z.If(raw & sign != 0, raw | (-(1 << w)), raw),
                raw,
                "decode and sign extend ranks",
                "zero extend a negative value",
            )
        interval = (z.ULE(lo, x), z.ULE(x, hi))

        def spread(steps, lo=lo, hi=hi, sign=sign, w=w, mask=mask):
            m = extend(lo ^ hi, 64)
            for shift in steps:
                m |= z.LShR(m, shift)
            return ((lo ^ sign) | low(m, w)) & mask

        value = x ^ sign
        check(
            possible,
            f"possible_bits_i{w}",
            value,
            value & spread(shifts),
            value & spread(shifts[1:]),
            "possible bit mask preserves each feasible interval member",
            "skip first propagation shift",
            *interval,
            value & ~mask == 0,
        )
        for signed in (True, False):
            tag = ("i" if signed else "u") + str(w)
            s = sign if signed else 0
            ok = z.And(z.UGE(x, s), z.ULT(extend(x ^ s, 64), length))
            hit = z.And(z.UGE(lo, s), z.ULT(extend(hi ^ s, 64), length))
            miss = z.Or(z.ULT(hi, s), z.And(z.UGE(lo, s), z.UGE(extend(lo ^ s, 64), length)))
            refinement(
                index,
                "index_ok_" + tag,
                ok,
                hit,
                z.And(z.UGE(lo, s), z.ULE(extend(hi ^ s, 64), length)),
                "folded success implies in bounds",
                "accept index equal to length",
                *interval,
            )
            refinement(
                index,
                "index_fail_" + tag,
                z.Not(ok),
                miss,
                z.Or(miss, z.UGE(extend(hi ^ s, 64), length)),
                "folded failure implies out of bounds",
                "use high endpoint for universal failure",
                *interval,
            )
    site = body(RANGE, "CompareBounds")
    x, y, a, b, c, d = z.BitVecs("x y xl xh yl yh", 64)
    env = {"x.lo": a, "x.hi": b, "y.lo": c, "y.hi": d}
    order = {"<": "ULT", ">": "UGT", "<=": "ULE", ">=": "UGE"}
    same = z.Bool("same")

    def predicate(expr, swap=False):
        left, p, r = capture(expr, r"([xy]\.\w+) ([<>]=?) ([xy]\.\w+)")
        cond = cmp(order[p], env[r] if swap else env[left], env[left] if swap else env[r])
        return z.Or(same, cond) if "same ||" in expr else cond

    for kind in ("LT", "LE", "GE", "GT"):
        yes, no = capture(site.code, rf"case ExprKind\.{kind} => \(([^,]+), ([^)]+)\)")
        ref = cmp("U" + kind, x, y)

        def result(bad, yes=yes, no=no, ref=ref):
            return z.If(predicate(yes, bad), True, z.If(predicate(no), False, ref))

        check(
            site,
            "interval_" + kind.lower(),
            ref,
            result(False),
            result(True),
            "constant comparison folds preserve concrete branch",
            "swap yes-test endpoints",
            z.ULE(a, x),
            z.ULE(x, b),
            z.ULE(c, y),
            z.ULE(y, d),
            z.Implies(same, x == y),
        )


def constants():
    file = OPT + "ArenaConstEval.cj"
    site = body(file, "InitSuccessors")
    n = int(capture(site.code, r"condition.bits != 0\) { first } else { first \+ (\d+)"))
    x = z.BitVec("literal", 64)
    start = z.BitVec("start", 32)
    check(
        site,
        "const_branch",
        start + z.If(x == 0, bv(1, 32), bv(0, 32)),
        z.If(x != 0, start, start + n),
        z.If(x == 0, start, start + n),
        "constant branch selects original successor",
        "reverse true and false",
        z.ULE(x, 1),
    )
    need(
        site.code,
        "BCHIRSwitchCaseValue(condition.bits, ty, is32BitPointer: is32BitPointer)",
        "key == BCHIRSwitchCaseValue(body.WordAt(cases, i), ty, is32BitPointer: is32BitPointer)",
        "body.Operand(term, first + i)",
    )
    switch = body("packages/chir/src/bchir/CHIR2BCHIRAtomic.cj", "BCHIRSwitchCaseValue")
    need(switch.code, "value & ((1u64 << width) - 1u64)")
    widths = capture(switch.code, r"if \(is32BitPointer\) { (\d+) } else { (\d+) }")
    a, b = z.BitVecs("case1 case2", 64)
    for w, t in zip((32, 64), widths):
        mask = (1 << int(t)) - 1

        def select(m):
            return z.If((x & m) == (a & m), 1, z.If((x & m) == (b & m), 2, 0))

        ref = z.If(low(x, w) == low(a, w), 1, z.If(low(x, w) == low(b, w), 2, 0))
        check(
            site,
            f"const_switch_native{w}",
            ref,
            select(mask),
            select(mask >> 1),
            "first matching native-width case or default",
            "discard selector top bit",
        )
    scalar = body(file, "Scalar")
    t, f = map(int, capture(scalar.code, r"if \(val.GetBool\(\)\) { (\d+) } else { (\d+) }"))
    flag = z.BitVec("flag", 1)
    check(
        scalar,
        "const_bool",
        extend(flag, 64),
        z.If(flag == 1, bv(t, 64), bv(f, 64)),
        z.If(flag == 1, bv(f, 64), bv(t, 64)),
        "Boolean constant materialization",
        "exchange two literal encodings",
    )


def rewrites():
    site = body(SROA, "RewriteCFG")
    need(
        site.code,
        "b.startsWith(a)) { return false",
        "ZeroBefore(alloc, ty, loc)",
        "InsertAt(alloc, ExprKind.STORE, [initial, slot]",
        "[StoreInput(expr), slot]",
        "ExprKind.LOAD, [addr]",
        "body.ReplaceUses(old, result)",
    )
    need(body(SROA, "ZeroBefore").code, "ArenaOptLiteral(body, ty, kind)")
    zero = int(capture(body(INLINE, "ArenaOptLiteral").code, r"bits!: UInt64 = (\d+)"))
    store = body(SROA, "StoreInput")
    i, j = map(int, capture(store.code, r"ExprKind.INTRINSIC\) { (\d+)u32 } else { (\d+)u32 }"))
    for w in (32, 64):
        # Two scalar members, one conditional store followed by a possibly aliasing load.
        dst, src, take, intr = z.Bools("dst src take intrinsic")
        a, b, c, stale = z.BitVecs("a b c stale", w)
        v = z.If(intr, c, a)
        original = z.If(z.And(take, src == dst), v, bv(0, w))

        def slots(initial, operand, src=src, dst=dst, take=take):
            return z.If(
                src,
                z.If(z.And(dst, take), operand, initial),
                z.If(z.And(z.Not(dst), take), operand, initial),
            )

        forwarded = z.If(intr, [a, b, c][i], [a, b, c][j])
        check(
            site,
            f"sroa_reinit_{w}",
            original,
            slots(bv(zero, w), forwarded),
            slots(stale, forwarded),
            "two disjoint slots at a repeated allocation",
            "retain previous iteration contents",
        )
    # Two consecutive writes to the same scalar location. The later intrinsic
    # wins on its edge, while the first store reaches the other edge.
    mem = z.Array("scalar", z.BitVecSort(32), z.BitVecSort(64))
    loc = z.BitVec("field", 32)
    ordinary = z.Store(mem, loc, a)
    after = z.If(intr, z.Store(ordinary, loc, c), ordinary)
    check(
        store,
        "sroa_intrinsic_input",
        after[loc],
        forwarded,
        a,
        "forward last reaching definition after conditional intrinsic store",
        "read operand zero for intrinsic",
    )
    site = body(INLINE, "ArenaOptRetargetReturnSlots")
    need(site.code, "group.returnValue == from", "returnValue: to")
    r, old, new = z.BitVecs("returnSlot old new", 32)
    mem = z.Array("frame", z.BitVecSort(32), z.BitVecSort(64))
    check(
        site,
        "inline_return",
        mem[r],
        z.Store(mem, new, mem[old])[z.If(r == old, new, r)],
        z.Store(mem, new, mem[old])[new],
        "retarget selected return slot to a fresh copy",
        "retarget unrelated group too",
        r != new,
    )
    site = body(INLINE, "ThrowingForm")
    strategy = int(
        capture(
            site.code,
            r"ExprKind.DIV \| ExprKind.MOD => if \(body.WordAt\(body.Payload\(expr\), 0\) != (\d+)u64",
        )
    )
    need(site.code, "return ExprKind.INVALID", "ExprKind.TRY_DIV")
    mode = z.BitVec("strategy", 8)
    exceptional = z.And(a == -(1 << 63), b == -1)
    refinement(
        site,
        "inline_div",
        z.And(exceptional, mode == 3) == exceptional,
        mode == strategy,
        z.Or(mode == strategy, mode == 2),
        "inlined DIV keeps MIN over minus one exception",
        "also inline wrapping division",
    )
    site = body(OPT + "ArenaDevirtualization.cj", "GuardDispatch")
    n = int(capture(site.code, r"isLastExhaustive = exhaustive && i \+ (\d+) == targets.size"))
    need(
        site.code,
        "ExprKind.EQUAL, [actual, expected]",
        "ExprKind.BRANCH, [matches, body.ReadBlock(hitBlock).value, body.ReadBlock(miss).value]",
        "meta: arm.target",
        "body.MoveExpr(expr, fb)",
    )
    for w in (32, 64):
        t, p, q = z.BitVecs("actual rttiA rttiB", w)
        table = z.Array("dispatch", z.BitVecSort(w), z.BitVecSort(32))
        exhaustive = z.Bool("closed")
        miss = z.If(z.Or(z.And(exhaustive, 1 + n == 2), t == q), table[q], table[t])
        check(
            site,
            f"devirt_rtti_{w}",
            table[t],
            z.If(t == p, table[p], miss),
            z.If(t == p, table[p], table[q]),
            "two-arm dispatch including virtual fallback",
            "treat open set as exhaustive",
            p != q,
            z.Implies(exhaustive, z.Or(t == p, t == q)),
        )
    site = body(OPT + "ArenaLatePasses.cj", "InstrumentCounter")
    inc = int(capture(site.code, r"else { LiteralKind.INT }, (\d+)\)"))
    need(
        site.code,
        "ExprKind.ADD, [old, increment]",
        "OverflowStrategy.WRAPPING",
        "CPOINTER_WRITE, [addr, offset, value]",
    )
    byte = z.BitVec("counter", 8)
    check(
        site,
        "coverage_counter",
        low(extend(byte, 9) + 1, 8),
        byte + inc,
        z.If(byte == 255, byte, byte + inc),
        "byte coverage counter increments modulo 256",
        "saturate counter",
    )
    dce = OPT + "ArenaSmallOpts.cj"
    run = body(dce, "RunDeadCodeElimination")
    need(run.code, "if (!IsDead(body, expr, protectedValues)) { continue }", "body.RemoveExpr(expr)")
    dead = body(dce, "IsDead")
    need(
        dead.code,
        "userLen != 0 || protectedValues.contains(row.result)",
        "strategy == OverflowStrategy.WRAPPING || strategy == OverflowStrategy.SATURATING",
        "CHIRFB_ANNOTATION_NEVER_OVERFLOW_INFO) != 0",
        "!ArenaOptKind(types, body.ReadValue(row.result).typeId, TypeKind.TYPE_RUNE)",
    )
    used, protected, proven = z.Bools("used protected proven")
    ok = z.And(z.Not(used), z.Not(protected), z.Or(mode == 2, mode == 4, proven))
    overflow = z.SignExt(1, a + b) != z.SignExt(1, a) + z.SignExt(1, b)
    refinement(
        run,
        "dce_add",
        z.Not(z.Or(used, protected, z.And(mode == 3, overflow))),
        ok,
        z.And(z.Not(used), z.Not(protected)),
        "removed unused add has no observable throw or use",
        "ignore overflow strategy",
        z.Implies(proven, z.Not(overflow)),
    )
    rune = z.Bool("rune")
    invalid = z.Or(z.UGT(a, 0x10FFFF), z.LShR(a, 11) == 27)
    refinement(
        dead,
        "dce_rune",
        z.Not(z.And(rune, invalid)),
        z.And(ok, z.Not(rune)),
        ok,
        "numeric cast removal preserves Rune exception",
        "omit Rune exclusion",
    )


def build():
    constants()
    rewrites()
    intervals()
