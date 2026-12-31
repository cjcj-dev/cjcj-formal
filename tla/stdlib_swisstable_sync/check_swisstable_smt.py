#!/usr/bin/env python3
"""Discharge arithmetic lemmas by refutation. Requires z3-solver."""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.append(str(Path(__file__).resolve().parent / ".tools"))
import z3 as z

MAX = (1 << 63) - 1
LIMIT = 1 << 62
LOAD_LIMIT = 3 << 60


def check(name, assumptions, violation, expected=z.unsat):
    solver = z.Solver()
    solver.set(timeout=15000)
    solver.add(*assumptions)
    # Guard against vacuous proofs as well as inconclusive solver answers.
    if solver.check() != z.sat:
        raise RuntimeError(f"{name}: inconsistent domain or {solver.reason_unknown()}")
    solver.add(violation)
    result = solver.check()
    if result != expected:
        detail = solver.model() if result == z.sat else solver.reason_unknown()
        raise RuntimeError(f"{name}: expected {expected}, got {result} {detail}")
    if expected == z.unsat:
        print(f"[PASS] Z3 UNSAT  {name}")
    else:
        print(name)


def prove(name, assumptions, *claims):
    check(name, assumptions, z.Not(z.And(*claims)))


def probes():
    # Real ctrl is scalar. An arbitrary hash code, including a negative one.
    raw, cap, i = z.BitVecs("raw cap i", 64)
    h = ((raw ^ z.LShR(raw, 32)) * 0x9E3779B97F4A7C15) | 1
    prove("mixHash cannot emit empty or even ctrl", [], (h & 255) != 0, h & 1 == 1)
    powers = [cap >= 8, cap < LIMIT, cap & (cap - 1) == 0]
    shift, remaining = z.BitVecVal(64, 64), cap
    for width in (32, 16, 8, 4, 2, 1):
        take = remaining >= (1 << width)
        shift = z.If(take, shift - width, shift)
        remaining = z.If(take, z.LShR(remaining, width), remaining)
    home = z.LShR(raw, shift & 63)
    prove("shiftForCap selects exactly the high bucket bits", powers,
          shift >= 3, shift <= 61, cap == (1 << (64 - shift)),
          home >= 0, home < cap)
    step = (i + 1) & (cap - 1)
    prove("linear mask implements circular successor", powers + [i >= 0, i < cap],
          step == z.If(i + 1 == cap, 0, i + 1))
    pos, dist = z.BitVecs("pos dist", 64)
    packed = pos | (z.If(dist < 255, dist, 255) << 24)
    prove("narrow position and saturated distance", [pos >= 0, pos < 2**24, dist >= 0],
          packed & 0xffffff == pos, z.LShR(packed, 24) == z.If(dist < 255, dist, 255))

    # An empty slot exists by the count bound. Choose ANY such slot (or
    # bucketFor's live target). Distance is a variant in [0,c). Every
    # nonterminal probe decreases it, so at most c slots are inspected.
    c, n, deleted, x, target, y = z.Ints("c n deleted x target y")
    load = c - c / 4
    bounds = [c >= 8, c <= LIMIT // 2, c % 4 == 0, n >= 0, n <= load]
    prove("3/4 load, entry pool, wide words and grow", bounds,
          4 * load == 3 * c, c - n >= c / 4, 2*c <= MAX, n + 1 <= 2*c - (2*c)/4)
    prove("optional tombstone budget still leaves an empty byte",
          bounds + [deleted >= 0, deleted < c/4], c - n - deleted > 0)

    def distance(a, b):
        return z.If(b >= a, b - a, c - a + b)

    domain = [c >= 8, x >= 0, x < c, target >= 0, target < c]
    rank = distance(x, target)
    nxt = z.If(x + 1 == c, 0, x + 1)
    prove("probe termination by decreasing distance", domain,
          rank >= 0, rank < c, (rank == 0) == (x == target),
          z.Implies(x != target, distance(nxt, target) == rank - 1))
    # x = home, y = hole, target = cur. An occupied slot moves iff its
    # path crosses the hole. Its corrected distance must be exact.
    gap = distance(y, target)
    prove("erase wraparound and distance repair", domain + [y >= 0, y < c, y != target],
          (rank >= gap) == (distance(x, y) < rank),
          z.Implies(rank >= gap, distance(x, y) == rank - gap))

    # Optional batching of the SAME consecutive probes, not SIMD in this
    # revision. A target has a unique group and lane by Euclidean division.
    for width in (1, 8, 16):
        group, lane = rank / width, rank % width
        base = x + group * width
        wrapped = z.If(base + lane >= c, base + lane - c, base + lane)
        prove(f"group width {width}: full coverage and lane bounds",
              domain + [c <= LIMIT // 2, c % width == 0],
              group >= 0, group < c / width, lane >= 0, lane < width,
              group * width + width <= c, base + lane <= MAX, wrapped == target)
    # One partial group for the minimum capacity at width 16.
    prove("8-slot table masks lanes 8..15 at width 16", domain + [c == 8],
          rank / 16 == 0, rank % 16 < c)
    check("[PASS] Z3 SAT control: stride two misses an odd target",
          [c == 8, x == 0, target == 3],
          z.And(*[(x + 2*j) % c != target for j in range(8)]), z.sat)


def capacity():
    # Shared n |= n >> ... idiom: prove the exact rounding relation for
    # every input to the bit-smearing core, including powers of two.
    v = z.BitVec("v", 64)
    bits = v - 1
    for k in (1, 2, 4, 8, 16, 32):
        bits |= z.LShR(bits, k)
    rounded = bits + 1
    prove("tableSizeFor and tableSizeForCapacity round to least power of two",
          [v >= 1, v <= LIMIT], rounded >= v, rounded <= LIMIT,
          rounded & (rounded - 1) == 0, z.LShR(rounded, 1) < v)
    r, c, size, extra = z.Ints("required capacity size extra")
    need = r + (r + 2) / 3
    prove("HashMap ceil(4r/3) before rounding", [r > 6, r < LOAD_LIMIT],
          need <= LIMIT, 3*need >= 4*r, 3*(need-1) < 4*r, r + 2 <= MAX)
    required = z.If(LOAD_LIMIT - size < extra, LOAD_LIMIT, size + extra)
    prove("HashMap reserve clamps without signed overflow",
          [size >= 0, size <= LOAD_LIMIT, extra > 0, extra <= MAX],
          required == z.If(size + extra > LOAD_LIMIT, LOAD_LIMIT, size + extra),
          required <= MAX)
    # LIMIT itself is rejected by HashMapTable.init before cap * 2.
    old = [size >= 0, size <= c, c <= MAX, extra > c - size, extra <= MAX]
    geo = c + c/2
    new = z.If(geo < size + extra, size + extra, geo)
    prove("ArrayList reserve/grow on representable sums",
          old + [extra <= MAX - size, c <= (2*MAX+1)//3],
          new >= size + extra, new > c, new <= MAX)
    check("[FIND] stdlib/libs/std/collection/array_list.cj:1616 "
          "reserve(Int64.Max) with size=1 overflows mySize + additional",
          old + [size == 1, c == 16, extra == MAX], size + extra > MAX, z.sat)


def concurrent():
    h, cap, locks = z.BitVecs("hash sz locks", 64)
    old, new = h & (cap - 1), h & (2*cap - 1)
    prove("ConcurrentHashMap split, pre mask, stripe and count indices",
          [cap >= 16, cap < LIMIT, cap & (cap-1) == 0,
           locks >= 16, locks <= LIMIT, locks & (locks-1) == 0],
          2*cap > 0, new >= 0, new < 2*cap, new & (cap-1) == old,
          z.Or(new == old, new == old + cap),
          (new & (locks-1)) >= 0, (new & (locks-1)) < locks,
          (h & 15) >= 0, (h & 15) < 16)
    stripe_count = z.BitVec("stripe_count", 64)
    prove("signed COUNT_SIZE shift preserves the trigger below 2^59",
          [cap >= 16, cap <= LIMIT, cap & (cap-1) == 0,
           stripe_count >= 0, stripe_count <= MAX // 16],
          (stripe_count << 4) >= 0,
          ((stripe_count << 4) < cap) == (stripe_count < z.LShR(cap, 4)))
    k, total, sz, before, after = z.Ints("k total sz before after")
    prove("resize count trigger in signed range",
          [k >= 0, k <= MAX // 16, sz >= 16, sz <= LIMIT, sz % 16 == 0],
          k*16 <= MAX, (k*16 < sz) == (k < sz/16))
    prove("sticky migration failure cannot elect a publisher",
          [total >= 16, total <= LIMIT, k >= 0, k <= total], -(1 << 63) + k < 0)
    prove("entryView rebase delta on current presence",
          [before >= 0, before <= 1, after >= 0, after <= 1,
           total >= before, total < MAX],
          total + (after - before) >= 0, total + (after - before) <= MAX)
    check("[FIND] stdlib/libs/std/collection/concurrent/concurrent_hash_map.cj:1328 "
          "at MAX_SIZE (2^62), sz << 1 is Int64.Min if resize is reached",
          [cap == LIMIT], (cap << 1) == -(1 << 63), z.sat)
    check("[FIND] stdlib/libs/std/collection/concurrent/concurrent_hash_map.cj:1257 "
          "a stripe count of 2^59 makes the shifted resize test negative",
          [stripe_count == 1 << 59], (stripe_count << 4) < 0, z.sat)


def sync():
    init, old, amount = z.Ints("init old amount")
    domain = [0 <= init, init <= MAX, old >= 0, old <= init, amount >= 0, amount <= init]
    acquire = z.If(old >= amount, old - amount, old)
    release = z.If(amount > init - old, init, old + amount)
    prove("Semaphore acquire or unchanged on insufficient permits", domain,
          0 <= acquire, acquire <= init, old - acquire == z.If(amount <= old, amount, 0))
    prove("Semaphore release clamps before signed add", domain, old <= release,
          release <= init, release == z.If(old + amount > init, init, old + amount),
          z.Implies(amount <= init-old, old + amount <= MAX))
    check("[PASS] Z3 SAT control: uncapped release exceeds init", domain,
          old + amount > init, z.sat)
    word = z.BitVec("word", 64)
    check("[FIND] stdlib/libs/std/sync/reentrant_read_write_mutex.cj:164 "
          "the 2^32nd recursive write hold carries into the reader field",
          [word == 0xffffffff], z.And((word + 1) & 0xffffffff == 0,
                                     z.LShR(word + 1, 32) == 1), z.sat)


if __name__ == "__main__":
    probes()
    capacity()
    concurrent()
    sync()
