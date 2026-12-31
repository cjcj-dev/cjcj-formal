#!/usr/bin/env python3
"""Explicit BFS for BigIntDecimalOps. Use independent Python arithmetic oracles."""
from collections import deque
import decimal
from itertools import product

MODES = dict(HalfEven=decimal.ROUND_HALF_EVEN, HalfUp=decimal.ROUND_HALF_UP,
             Floor=decimal.ROUND_FLOOR, Ceiling=decimal.ROUND_CEILING, Down=decimal.ROUND_DOWN)
EDGES = {-300, -256, -255, -129, -128, -127, -1, 0, 1, 126, 127, 128, 255, 256, 300}


def jobs():
    yield from product(["mul"], range(-15, 16), range(-15, 16))
    yield from product(["div"], range(-15, 16), set(range(-6, 7)) - {0})
    yield from product(["pow"], range(-3, 4), range(7), [-5, -1, 1, 2, 4, 7])
    yield from product(["bits"], EDGES, [0, 1, 3, 7, 8, 10])
    yield from product(["scale"], range(-2, 3), range(-2, 3), range(-1, 2), range(-1, 2))
    yield from product(["round"], range(-26, 27), MODES)
    yield from product(["radix"], EDGES | set(range(-8, 9)), [2, 3, 10, 16, 36])
    yield from product(["sort"], product(range(3), repeat=4), [-1, 1])


def signed(m, negative):
    return -m if negative else m


def rounded(q, r, divisor, negative, mode, fault=None):
    carry = {"HalfUp": r*2 >= divisor, "Down": False,
             "Ceiling": not negative, "Floor": negative,
             "HalfEven": r*2 > divisor or (r*2 == divisor and (q%2 or fault == "tiesUp"))}
    return signed(q + int(bool(r and carry[mode])), negative)


def arithmetic_right(x, k, fault=None):
    if x >= 0:
        return x >> k
    if fault == "truncateShift":
        return -(abs(x) >> k)
    return -(((abs(x)-1) >> k)+1)


def insert(indices, keys, direction, fault=None):
    # sort_util.cj binaryQueryGT uses a half-open search interval.
    lo, hi = 0, len(indices)
    i = hi
    while lo < hi:
        mid = (lo+hi)//2
        diff = direction*(keys[i]-keys[indices[mid]])
        if diff < 0 or (diff == 0 and fault == "equalFirst"):
            hi = mid
        else:
            lo = mid+1
    return indices[:lo] + (i,) + indices[lo:]


def step(job, pc, v, fault):
    kind, x, y, *args = job
    if kind == "mul":
        a, b = abs(x), abs(y)
        hi, lo = divmod(a, 4)
        w, u = divmod(b, 4)
        if pc == 0:
            return 1, (a*u, lo*u, hi*w, (lo+hi)*(u+w))
        row, low, high, both = v
        cross = both-low-(0 if fault == "omitHigh" else high)
        neg = (x < 0) != (y < 0)
        return 2, (signed(row + (0 if fault == "omitRow" else 4*a*w), neg),
                   signed(low+4*cross+16*high, neg), cross)
    if kind == "div":
        if pc == 0:
            q, r = divmod(abs(x), abs(y))
            return 1, (signed(q, (x < 0) != (y < 0)), signed(r, x < 0))
        q, r = v
        if r < 0 and fault != "skipCorrection":
            q, r = q-signed(1, y < 0), r+abs(y)
        return 2, (q, r)
    if kind == "pow":
        m = abs(args[0])
        if pc == 0:
            return 1, (1%m, abs(x)%m, y)
        acc, power, n = v
        if not n:
            return 2, (signed(acc, x < 0 and y%2),)
        if n%2:
            acc = (acc*power)%m
        return 1, (acc, power if fault == "noSquare" else power*power%m, n//2)
    if kind == "bits":
        if pc == 0:
            size = 256 if -128 <= x < 128 else 65536
            raw = size-abs(x)-(fault == "noCarry") if x < 0 else x
            return 1, (*divmod(raw, 256), size, x << y, arithmetic_right(x, y, fault))
        high, low, size, left, right = v
        word = 256*high+low
        return 2, (word-size if 2*word >= size else word, arithmetic_right(left, y), right)
    if kind == "scale":
        s, t = args
        if pc == 0:
            top = max(s, t)
            return 1, (x*10**(top-s), y if fault == "unaligned" else y*10**(top-t), top)
        a, b, top = v
        return 2, (a+b, a-b, top, x*y, s+t)
    if kind == "round":
        if pc == 0:
            return 1, divmod(abs(x), 10)
        return 2, (rounded(*v, 10, x < 0, y, fault),
                   rounded(*divmod(abs(x+1), 10), 10, x+1 < 0, y, fault))
    if kind == "radix":
        acc, digits = v or (abs(x), ())
        if pc == 0:
            return int(acc < y), (acc//y, (acc%y,) + digits)
        acc = acc*(y + (fault == "wrongBase")) + digits[0]
        if len(digits) == 1:
            return 2, (signed(acc, x < 0),)
        return 1, (acc, digits[1:])
    if kind == "sort":
        out = insert(v, x, y, fault)
        return (2 if len(out) == len(x) else 1), out
    raise ValueError(job)


def invariant(job, pc, v):
    kind, x, y, *args = job
    if kind == "sort":
        return list(v) == sorted(range(len(v)), key=x.__getitem__, reverse=y < 0)
    if pc == 1 and kind == "pow":
        m = abs(args[0])
        a, b, n = v
        return 0 <= a < m and 0 <= b < m and a*pow(b, n, m)%m == pow(abs(x), y, m)
    if pc == 1 and kind == "div":
        q, r = v
        return q*y+r == x and abs(r) < abs(y) and r*x >= 0
    if kind == "radix" and v and pc < 2:
        acc, ds = v
        if not ds or not all(0 <= d < y for d in ds):
            return False
        for d in ds:
            acc = acc*y+d
        return acc == abs(x)
    if pc != 2:
        return pc in (0, 1)
    if kind == "mul":
        return v[0] == v[1] == x*y and v[2] >= 0
    if kind == "div":
        q, r = v
        return x == y*q+r and 0 <= r < abs(y)
    if kind == "pow":
        value = x**y
        return v == (signed(abs(value)%abs(args[0]), value < 0),)
    if kind == "bits":
        return v == (x, x, x//(2**y))
    if kind == "scale":
        s, t = args
        a, b = decimal.Decimal(x).scaleb(-s), decimal.Decimal(y).scaleb(-t)
        return (v[2] == max(s, t) and v[4] == s+t and
                (v[0], v[1], v[3]) == ((a+b).scaleb(v[2]), (a-b).scaleb(v[2]), (a*b).scaleb(v[4])))
    if kind == "round":
        expected = tuple(decimal.Decimal(i).scaleb(-1).to_integral_value(rounding=MODES[y])
                         for i in (x, x+1))
        return v == expected and v[0] <= v[1]
    if kind == "radix":
        return v == (x,)
    raise ValueError(job)


class Violation(Exception):
    pass


def explore(kind=None, fault=None):
    queue = deque((j, 0, ()) for j in jobs() if kind is None or j[0] == kind)
    initial = len(queue)
    seen = set()
    complete = 0
    while queue:
        state = queue.popleft()
        if state in seen:
            continue
        seen.add(state)
        job, pc, v = state
        if not invariant(job, pc, v):
            raise Violation(state)
        if pc == 2:
            complete += 1
        else:
            queue.append((job, *step(job, pc, v, fault)))
    if not initial or complete != initial:
        raise AssertionError(f"termination: {complete}/{initial}")
    return len(seen)


def main():
    total = explore()
    print(f"[BFS] {total} distinct states, all jobs terminate")
    faults = {"omitRow": "mul", "omitHigh": "mul", "skipCorrection": "div",
              "noSquare": "pow", "truncateShift": "bits", "noCarry": "bits",
              "unaligned": "scale", "tiesUp": "round", "wrongBase": "radix",
              "equalFirst": "sort"}
    for fault, kind in faults.items():
        try:
            explore(kind, fault)
        except Violation as exc:
            print(f"[NEG] {fault} detected on {exc.args[0][0]}")
        else:
            raise AssertionError(f"undetected fault: {fault}")
    return total


if __name__ == "__main__":
    main()
