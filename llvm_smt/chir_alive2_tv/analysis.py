"""Ranked intervals and SSA constant rewrites."""

import operator
import re

from core import (
    CA,
    CL,
    RA,
    TARGETS,
    WIDTHS,
    B,
    arm,
    check,
    eq,
    fn,
    grab,
    llvm_width,
    need,
    op,
    resize,
    typename,
    z,
)


def rank(sg, n, x):
    src = fn(RA, "Rank")
    operators = grab(r"bits ([&|]) mask\) ([\^|]) sign", src[1])
    return op(
        {"^": "XOR", "|": "OR"}[operators[1]],
        op({"&": "AND", "|": "OR"}[operators[0]], x, (1 << n) - 1),
        int(sg) << (n - 1),
    )


def intervals(sg, n):
    x, y = z.BitVecs("x y", n)
    r = rank(sg, n, x)
    sign = int(sg) << (n - 1)
    name = "range_" + typename(sg, n)
    if sg:
        eq(
            name + "_order",
            fn(RA, "Rank"),
            "rank order vs signed comparison",
            "remove sign bias from lhs",
            z.ULT(r, rank(sg, n, y)),
            x < y,
            z.ULT(x, rank(sg, n, y)),
        )
    src = fn(RA, "Bits")
    need(src[1], "rank ^ sign", "(raw & sign) != 0", "raw | (UInt64.Max ^ mask)")
    a = resize(r, 64) ^ sign
    decoded = z.If((a & sign) != 0, a | B(~((1 << n) - 1), 64), a)
    if sg and n < 64:
        eq(
            name + "_decode",
            src,
            "rank decoding restores the full signed cell",
            "omit high bit fill",
            decoded,
            resize(x, 64, sg),
            a,
        )
    lo, hi = z.BitVecs("lo hi", n)
    inside = z.And(z.ULE(lo, r), z.ULE(r, hi))
    src = fn(RA, "PossibleBits")
    need(src[1], "range.lo ^ range.hi", "((range.lo ^ sign) | varying) & range.possibleBits")
    steps = list(map(int, re.findall(r"varying \|= varying >> (\d+)", src[1])))

    def possible(shifts):
        v = lo ^ hi
        for amt in shifts:
            v = v | z.LShR(v, amt)
        return (lo ^ sign) | v

    # For every member, intersecting with an existing sound mask is safe.
    prior = z.BitVec("prior_mask", n)
    fact = z.And(inside, x & prior == x)
    eq(
        name + "_bits",
        src,
        "possible bit mask contains every interval member",
        "omit propagation by one",
        x & possible(steps) & prior,
        x,
        x & possible(steps[1:]) & prior,
        fact,
    )
    src = fn(RA, "IndexTarget")
    need(
        src[1],
        "r.hi < sign || (r.lo >= sign && Bits(r.lo) >= length)",
        "r.lo >= sign && Bits(r.hi) < length",
    )
    length = z.BitVec("length", 64)

    def val(a):
        return resize(a ^ sign, 64)

    invalid = z.Or(x < 0 if sg else False, z.UGE(resize(x, 64), length))
    out = z.Or(z.ULT(hi, sign), z.And(z.UGE(lo, sign), z.UGE(val(lo), length)))

    def unsound(cmp):
        ok = z.And(z.UGE(lo, sign), cmp(val(hi), length))
        return z.And(inside, z.Or(z.And(out, z.Not(invalid)), z.And(z.Not(out), ok, invalid)))

    check(
        name + "_index",
        src,
        "definite VArray index outcomes agree with concrete bounds",
        "accept inclusive upper edge",
        unsound(z.ULT),
        unsound(z.ULE),
    )


def compare():
    src = fn(RA, "CompareBounds")
    # Rank endpoints are UInt64 for every input kind.
    l, h, p, q, x, y = z.BitVecs("xl xh yl yh x y", 64)
    same = z.Bool("same_ssa_value")
    env = {
        "x.lo": l,
        "x.hi": h,
        "y.lo": p,
        "y.hi": q,
        "same": same,
        "x.Single()": l == h,
        "y.Single()": p == q,
    }

    def formula(s):
        s = s.strip()
        if s.startswith("(") and s.endswith(")"):
            s = s[1:-1]
        if " || " in s:
            return z.Or(*map(formula, s.split(" || ")))
        if " && " in s:
            return z.And(*map(formula, s.split(" && ")))
        if s in env:
            return env[s]
        a, c, b = s.split()
        return {"<": z.ULT, "<=": z.ULE, ">": z.UGT, ">=": z.UGE, "==": operator.eq}[c](env[a], env[b])

    domain = z.And(z.ULE(l, x), z.ULE(x, h), z.ULE(p, y), z.ULE(y, q), z.Implies(same, x == y))
    for key, opname in zip(
        ("LT", "LE", "GT", "GE", "EQUAL", "_"), ("ULT", "ULE", "UGT", "UGE", "EQ", "NE")
    ):
        yes, no = map(formula, grab(r"^\((.*?), (.*?)\)\s*(?:\n|$)", arm(src[1], key)))
        truth = op(opname, x, y)

        def fails(a, b, truth=truth):
            return z.And(domain, z.Or(z.And(a, z.Not(truth)), z.And(z.Not(a), b, truth)))

        check(
            "compare_" + opname,
            src,
            "definite interval comparison implies concrete truth value",
            "swap yes and no outcomes",
            fails(yes, no),
            fails(no, yes),
        )


def identities(n):
    src = fn(CA, "Identity")
    x, y = z.BitVecs("lhs rhs", n)
    for k in ("ADD", "SUB", "LSHIFT", "RSHIFT", "MUL", "DIV"):
        arm_text = arm(src[1], k)
        value, ret = map(
            int, grab(r"rhs.IsConstant\(\) && rhs.value == (\d+)\) \{ row.op(\d)", arm_text)
        )
        spec = op({"LSHIFT": "SHL", "RSHIFT": "ASHR", "DIV": "SDIV"}.get(k, k), x, y)
        eq(
            "fold_" + k + "_" + str(n),
            src,
            "constant right operand preserves the surviving SSA value",
            "return the other operand",
            [x, y][ret],
            spec,
            [x, y][1 - ret],
            y == value,
        )
    for k in ("BITAND", "BITOR"):
        need(arm(src[1], k), "row.op0 == row.op1", "{ row.op0 }")
        check(
            "fold_" + k + "_" + str(n),
            src,
            "same SSA operand is idempotent",
            "accept different operands",
            z.And(x == y, x != op(k[3:], x, y)),
            z.And(x != y, x != op(k[3:], x, y)),
        )


def native_matrix(sg):
    # Use an unconstrained ABI selector, so the witness can choose either
    # pointer size. Check target-dependent sign fill and arithmetic jointly.
    abi = z.BitVec("target", 2)
    x, y = z.BitVecs("cell_x cell_y", 64)
    src = fn(CL, "PrimitiveLLVMLayout")
    pointer = [llvm_width(sg, "_NATIVE", arch) for arch in TARGETS]
    label = typename(sg, "Native")

    def select(vals):
        return z.If(abi == 0, vals[0], z.If(abi == 1, vals[1], z.If(abi == 2, vals[2], vals[3])))

    for k in ("ADD", "SUB", "MUL", "LSHIFT", "RSHIFT", "DIV", "MOD"):
        from native import instruction

        def result(width, k=k):
            a, b = resize(x, width), resize(y, width)
            if k.endswith("SHIFT"):
                b = b & (width - 1)
            if k in ("DIV", "MOD"):
                # Model source wrapping path with the constant divisor two.
                b = B(2, width)
            return resize(op(instruction(k, sg), a, b), 64, sg)

        actual = select([result(n) for n in pointer])
        narrow = z.UGE(abi, 2)
        mask = z.If(narrow, B(0xFFFFFFFF, 64), B(-1, 64))

        def cell(v, mask=mask, narrow=narrow):
            t = v & mask
            return z.If(z.And(narrow, sg, (t & 0x80000000) != 0), t | ~mask, t)

        a, b = cell(x), cell(y)
        if k.endswith("SHIFT"):
            b = b & z.If(narrow, B(31, 64), B(63, 64))
            ref = op("SHL" if k == "LSHIFT" else "ASHR" if sg else "LSHR", a, b)
        elif k in ("DIV", "MOD"):
            q = (a + z.If(a < 0, B(1, 64), B(0, 64))) >> 1 if sg else z.LShR(a, 1)
            ref = q if k == "DIV" else a - (q << 1)
        else:
            ref = op(k, x, y)
        eq(
            label + "_" + k.lower() + "_abi",
            src,
            "four-way target selection and normalized "
            + k
            + (
                " by two" if k in ("DIV", "MOD") else " with masked count" if k.endswith("SHIFT") else ""
            ),
            "replace remainder by quotient"
            if k == "MOD" and not sg
            else "use host 64-bit width for all targets",
            actual,
            cell(ref),
            cell(q) if k == "MOD" and not sg else result(64),
        )


def build():
    compare()
    for n in WIDTHS:
        identities(n)
        for sg in (True, False):
            intervals(sg, n)
    for sg in (True, False):
        native_matrix(sg)
