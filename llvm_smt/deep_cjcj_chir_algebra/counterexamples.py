#!/usr/bin/env python3
"""Replay non-mutated discrepancies separately from proof/negative-control evidence."""

from paired_smt import check_z3
import sys

sys.dont_write_bytecode = True
import z3 as z

from core import CONST, OVER, body, require, solver
from graphs import edge_rule, edges, nodes, paths
from ranges import admits, masked_join


def witness(name, constraints, **terms):
    s = solver()
    s.add(*constraints)
    result = check_z3(s)
    require(result == z.sat, f"{name}: {result}")
    m = s.model()
    print(name, "SAT", ", ".join(f"{k}={m.eval(v, model_completion=True)}" for k, v in terms.items()))


def mask_order():
    x, y, z1, p = z.BitVecs("x y z point", 64)
    a, b, c = [(v, v, z.BitVecVal(-1, 64)) for v in (x, y, z1)]
    left = masked_join(masked_join(a, b), c)
    right = masked_join(a, masked_join(b, c))
    witness(
        "refined join grouping",
        [x == 0, y == 1, z1 == 4, p == 2, admits(left, p, 0), z.Not(admits(right, p, 0))],
        x=x,
        y=y,
        z=z1,
        point=p,
        left_mask=left[2],
        right_mask=right[2],
        left_contains=admits(left, p, 0),
        right_contains=admits(right, p, 0),
    )


def dead_edge():
    e = edges("edge")
    constraints = [e[i][j] == ((i, j) in ((0, 3), (1, 2))) for i in nodes for j in nodes]
    reachable = paths(e)
    count = z.If(e[1][2], 1, 0)
    flags = z.BitVec("flags", 8)
    other = z.Or(*[e[i][2] for i in nodes if i != 1])
    accepted = edge_rule(count, other, False, flags)
    witness(
        "dead edge",
        constraints + [flags == 0, z.Not(reachable[1]), z.Not(reachable[2]), accepted],
        reachable1=reachable[1],
        reachable2=reachable[2],
        copies=count,
        flags=flags,
        edgeDominates=accepted,
    )


def remainder():
    fold = body(CONST, "FoldInteger")
    fold.need(
        "if ((kind == ExprKind.DIV || kind == ExprKind.MOD) && strategy == OverflowStrategy.NA && tag == ArenaConstCell.Int && y == UInt64.Max && (SignExtend64(x) == (Int64.Min >> (64u64 - width))",
        "SignExtend64(x) == Int64(Int32.Min)))) { return unknown }",
    )
    body(OVER, "IsSignedModOverflow").need(
        "if (x == minValue && y == -1) { return IntOverflowResult(false, 0) }"
    )
    x, y = z.BitVecs("lhs rhs", 8)
    rejected = z.And(z.SignExt(56, y) == -1, z.SignExt(56, x) == (z.BitVecVal(1 << 63, 64) >> 56))
    witness(
        "Int8 MOD NA",
        [y != 0, rejected, z.SRem(x, y) == 0],
        x=z.BV2Int(x, True),
        y=z.BV2Int(y, True),
        remainder=z.SRem(x, y),
        returns_unknown=rejected,
    )


if __name__ == "__main__":
    mask_order()
    dead_edge()
    remainder()
