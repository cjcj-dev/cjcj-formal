import re

import z3 as z
from z3 import And, If, Ints, Not, Or

from vc import bounded, lower, src

dep = src("cjpm/src/config/dep_version")
M = 2**63 - 1
FIELDS = ["majorVersion", "minorVersion", "patchVersion"]


def advance(s, inputs, mutate=None):
    # Lower ordered if/else-if branches. Each body writes into a fresh
    # tuple, so carries can be checked against an independent radix rank.
    arms = re.findall(r"if \((.*?)\) \{ ([^{}]+?) \}", s.body)
    assert len(arms) == 3
    env = {"this." + f: v for f, v in zip(FIELDS, inputs)}
    env["Int64.Max"] = M
    out = inputs
    for j, (guard, body) in reversed(list(enumerate(arms))):
        test = lower(guard, env)
        updates = list(inputs)
        for fld, op, rhs in re.findall(r"this\.(\w+) ([+-]?=) (\S+)", body):
            k = FIELDS.index(fld)
            value = M if rhs == "Int64.Max" else int(rhs)
            if op == "=":
                updates[k] = z.IntVal(value)
            elif mutate != j:
                updates[k] = updates[k] + (value if op == "+=" else -value)
        out = tuple(If(test, x, y) for x, y in zip(updates, out))
    return out


def rank(a, b, c):
    return (a * (M + 1) + b) * (M + 1) + c


def versions():
    a, b, c = xs = tuple(Ints("a b c"))
    ys = tuple(Ints("u v w"))
    pre = bounded(*xs)
    up, down = dep("SingleVersion.upgrade"), dep("SingleVersion.downgrade")
    for s, delta, edge, verb in [(up, 1, M, "successor"), (down, -1, 0, "predecessor")]:
        out = advance(s, xs)
        for j, (part, region) in enumerate(
            [
                ("patch", c != edge),
                ("minor", And(c == edge, b != edge)),
                ("major", And(c == edge, b == edge, a != edge)),
            ]
        ):
            s.check(
                "semver_" + verb + "_" + part,
                And(pre, region),
                out,
                advance(s, xs, j),
                lambda *v: And(bounded(*v), rank(*v) == rank(*xs) + delta),
                verb + " changes base-2^63 rank by one at " + part,
                "omit " + part + " update",
            )
        s.check(
            "semver_" + verb + "_saturates",
            And(*[x == edge for x in xs]),
            out,
            (a + delta, b, c),
            lambda *v: And(bounded(*v), rank(*v) == rank(*xs)),
            verb + " saturates at extreme",
            "force major update at limit",
        )
    s = dep("SingleVersion.compare")
    arms = re.findall(
        r"if \(([^()]+)\) \{ return if \(([^()]+)\) \{ Ordering.(\w+) \} else \{ Ordering.(\w+) \}", s.body
    )
    assert len(arms) == 3
    s.need("return Ordering.EQ")

    def cmp(xs, ys, skip=-1):
        env = {p + f: x for p, seq in [("this.", xs), ("that.", ys)] for f, x in zip(FIELDS, seq)}
        result = z.IntVal(0)
        for j, (ne, gt, left, right) in reversed(list(enumerate(arms))):
            if j != skip:
                code = {"GT": 1, "LT": -1}
                result = If(lower(ne, env), If(lower(gt, env), code[left], code[right]), result)
        return result

    both = And(pre, bounded(*ys))
    r = cmp(xs, ys)
    s.check(
        "semver_total_order",
        both,
        r,
        cmp(xs, ys, 0),
        lambda o: And((o < 0) == (rank(*xs) < rank(*ys)), (o == 0) == (rank(*xs) == rank(*ys))),
        "lexicographic comparison agrees with radix rank",
        "skip major comparison",
    )
    s.check(
        "semver_antisymmetry",
        both,
        (r, cmp(ys, xs)),
        (r, cmp(ys, xs, 1)),
        lambda x, y: x + y == 0,
        "reversing operands reverses order",
        "skip reversed minor test",
    )
    s.check(
        "semver_step_order",
        And(pre, rank(*xs) > 0),
        cmp(advance(down, xs), xs),
        cmp(advance(down, xs), xs, 2),
        lambda o: o < 0,
        "nonzero predecessor compares strictly smaller",
        "skip patch comparison",
    )
    s = dep("RequireRange.isMatchWith")
    l, v, h = Ints("lo version hi")
    match = s.expr(s.body.removeprefix("return "), {"this.floor": l, "version": v, "this.ceil": h})
    s.branch(
        "semver_closed",
        match,
        True,
        lambda yes: yes == Not(Or(v < l, h < v)),
        "both endpoints included and inverted interval empty",
        And(l < v, v <= h),
        "open lower endpoint",
    )
    s = dep("RequireVersion.init", 124)
    s.need(
        "if (floor == SingleVersion.maxVersion()) { valid = false } else { floor.upgrade() }",
        "if (ceil == SingleVersion.minVersion()) { valid = false } else { ceil.downgrade() }",
    )
    ok = s.guard(
        "valid && floor <= ceil", {"valid": And(l < (M + 1) ** 3 - 1, h > 0), "floor": l + 1, "ceil": h - 1}
    )
    s.branch(
        "semver_open_interval",
        ok,
        And(l >= 0, h < (M + 1) ** 3),
        lambda yes: yes == (h - l >= 2),
        "two open endpoints require an interior version",
        l < h,
        "test unadjusted bounds",
    )
    s.need("brokenRequireArr[index + 1]", "index += 2")
    s.witness("unpaired_range", l == 0, h == 1, l < h, l + 1 >= h, index=l, parts=h, access=l + 1)
    s = dep("SingleVersion.init", 33)
    indices = [int(v) for v in re.findall(r"verArr\[(\d+)\]", s.body)]
    assert len(indices) == 3
    s.witness("short_version", h == 2, h <= max(indices), parts=h, index=z.IntVal(max(indices)))
    s.witness("extra_version", h == 4, h > max(indices) + 1, parts=h, consumed=z.IntVal(max(indices) + 1))
