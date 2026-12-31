#!/usr/bin/env python3
"""Z3 bounds for rt_net / rt_sched poller arithmetic. Each obligation is refuted
as (hypotheses and not claim); each [CTRL] drops a guard and must be SAT.
The production timer is a 4-ary heap (timer_live.cj), not a wheel, so the
timeout section covers deadline, millisecond and heap-index arithmetic.
Exit 0 ok, 1 failed or unknown, 77 z3 missing."""
import os, sys, time
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
try:
    import z3
except ImportError:
    sys.path.insert(0, os.path.join(HERE, "..", "stdx_json_url_ser", ".deps"))
    try:
        import z3
    except ImportError:
        print("[SKIP] z3 module not found")
        sys.exit(77)
from z3 import (And, BitVec, BitVecVal, Concat, Extract, If, Implies, LShR, Not, Or,
                Solver, UDiv, UGE, UGT, ULE, ULT, URem, ZeroExt, sat, unsat)

fails, count = 0, 0
B64 = lambda n: BitVecVal(n, 64)
MAX64 = B64(2**64 - 1)


def run(name, want, *cons):
    global fails, count
    s = Solver()
    s.set(timeout=15000)
    s.add(*cons)
    r = s.check()
    count += 1
    if r != want:
        fails += 1
        print(f"[FAIL] {name}: {r}, wanted {want}", s.model() if r == sat else "")
    else:
        print(f"[{'OK' if want == unsat else 'CTRL'}] {name}")


prove = lambda name, hyp, claim: run(name, unsat, *hyp, Not(claim))
control = lambda name, hyp, claim: run(name, sat, *hyp, Not(claim))


def fd_table():
    fd, a, b = BitVec("fd", 64), BitVec("a", 64), BitVec("b", 64)
    g, h = BitVec("g", 32), BitVec("h", 32)
    ok = ULE(fd, 2097151)
    l1, l2 = LShR(fd, 10), fd & 1023
    prove("fd table: L1/L2 indices in range", [ok], And(ULT(l1, 2048), ULT(l2, 1024)))
    control("fd table: without SCHDFD_MAX_FD the L1 index escapes",
            [ULE(fd, 2**31 - 1)], ULT(l1, 2048))
    for size, os_ in ((320, "posix"), (384, "windows")):
        prove(f"fd table: {os_} entry stays inside its chunk", [ok],
              ULE(l2 * size + size, B64(1024 * size)))
    prove("fd table: (l1,l2) is injective", [ULE(a, 2097151), ULE(b, 2097151), a != b],
          Or(LShR(a, 10) != LShR(b, 10), (a & 1023) != (b & 1023)))
    ck = lambda f, x: (ZeroExt(32, x) << 32) | (f << 2) | 2
    fits = [ok, ULE(b, 2097151)]
    prove("cookie: fd field stays below the generation", fits, ULT((fd << 2) | 3, B64(2**32)))
    prove("cookie: equal cookies mean equal fd and generation", fits,
          Implies(ck(fd, g) == ck(b, h), And(fd == b, g == h)))
    prove("cookie: pin bit is free and socket tag set", fits,
          And(ck(fd, g) & 1 == 0, ck(fd, g) & 2 == 2, ck(fd, g) != 0))
    prove("generation: +4 keeps the LIVE/BUSY bits and changes the value", [g & 3 == 0],
          And((g + 4) & 3 == 0, g + 4 != g))
    n = BitVec("n", 32)
    prove("generation: no ABA within 2^30-1 reuses", [n != 0, ULT(n, 2**30)], g + 4 * n != g)
    control("generation: 2^30 reuses of one fd wrap (known limit)",
            [n != 0, ULE(n, 2**30)], g + 4 * n != g)
    ref = BitVec("ref", 64)
    prove("refcount: pin below 2^63-1 never reaches the closing bit",
          [ULT(ref, 2**63 - 1)], LShR(ref + 1, 63) == 0)


def rings():
    head, tail, mask = BitVec("head", 32), BitVec("tail", 32), BitVec("mask", 32)
    k = BitVec("k", 32)
    p2 = [mask & (mask + 1) == 0, ULE(mask, 32767)]
    used = tail - head
    prove("sq ring: enqueue keeps occupancy <= entries across u32 wrap",
          p2 + [ULE(used, mask + 1), Not(UGT(used, mask))], ULE(tail + 1 - head, mask + 1))
    control("sq ring: without the full check occupancy overflows",
            p2 + [ULE(used, mask + 1)], ULE(tail + 1 - head, mask + 1))
    prove("sq ring: new slot never aliases a pending one",
          p2 + [ULE(used, mask), ULT(k, used)], ((head + k) & mask) != (tail & mask))
    for name, sz in (("sqe", 64), ("cqe", 16)):
        off = ZeroExt(32, tail & mask) * sz
        prove(f"{name}: byte offset inside the mapping", p2,
              ULE(off + sz, (ZeroExt(32, mask) + 1) * sz))
    ops = BitVec("ops", 64)
    prove("cq ring: two CQEs per op fit a 2x CQ (assumes kernel default CQ size)",
          [ULE(ops, 1024)], ULE(ops * 2, B64(2048)))
    cnt, t16, i = BitVec("cnt", 64), BitVec("t16", 16), BitVec("i", 16)
    bp = [cnt != 0, cnt & (cnt - 1) == 0, ULE(cnt, 32768)]
    m16 = Extract(15, 0, cnt) - 1
    prove("buf ring: descriptor + owned bytes do not overlap or overflow", bp,
          And(ULE(cnt * 16 + ZeroExt(48, t16 & m16) + 1, cnt * 17), ULE(cnt * 17, B64(557056))))
    prove("buf ring: distinct entries keep distinct slots across u16 tail wrap",
          bp + [i != 0, ULT(ZeroExt(48, i), cnt)], ((t16 + i) & m16) != (t16 & m16))
    fd = BitVec("sfd", 64)
    prove("stream table: 128-byte slot inside its 1024-slot chunk", [ULE(fd, 2097151)],
          And(ULT(LShR(fd, 10), 2048), ULE((fd & 1023) * 128 + 128, B64(131072))))


def poller():
    n, i, buf = BitVec("n", 64), BitVec("i", 64), BitVec("buf", 64)
    for sz, name in ((12, "epoll"), (16, "epoll-aligned"), (32, "kevent/iocp")):
        prove(f"poll batch: {name} event {sz} B inside NP_META", [ULE(n, 256), ULT(i, n)],
              ULE(32 + i * sz + sz, B64(32 + 256 * sz)))
    prove("poll batch: two tasks per event fit the ready array",
          [ULE(buf, 512), ULE(n, LShR(buf, 1)), ULT(i, n)], ULE(2 * i + 2, buf))
    control("poll batch: maxEv = bufLen would overflow it",
            [ULE(buf, 512), ULE(n, buf), ULT(i, n)], ULE(2 * i + 2, buf))


def timeouts():
    now, t, dl = BitVec("now", 64), BitVec("t", 64), BitVec("dl", 64)
    s = now + t
    end = If(UGE(t, MAX64 - now), MAX64 - 1, s)  # schdfd.cj fdDeadline
    live = [ULT(now, MAX64)]
    prove("deadline: saturating add is monotone and never the infinite marker",
          live, And(UGE(end, now), end != MAX64))
    control("deadline: plain addition wraps into the past", live, UGE(s, now))
    ns = dl - now
    ms = UDiv(ns - 1, B64(1000000)) + 1  # timer_live.cj timerDelayMs
    d = If(ULE(dl, now), B64(0), If(UGT(ms, 2147483647), B64(2147483647), ms))
    prove("timer delay: fits Int32 and is 0 only when due", [],
          And(ULE(d, 2147483647), Implies(UGT(dl, now), d != 0)))
    r = BitVec("r", 64)
    q = BitVec("q", 64)
    # ns-1 = q*1e6 + r is the division identity; avoids bit-blasting a divider.
    prove("timer delay: ceil never fires early and is < 1 ms late",
          [ULE(q, B64((2**64 - 1) // 1000000 - 1)), ULT(r, 1000000)],
          And(UGE((q + 1) * 1000000, q * 1000000 + r + 1),
              ULT((q + 1) * 1000000 - (q * 1000000 + r + 1), 1000000)))
    m = BitVec("m", 64)
    prove("kqueue timespec: nsec < 1e9 for any Int32 ms", [ULE(m, 2147483647)],
          ULT(URem(m, B64(1000)) * 1000000, 1000000000))
    i, n = BitVec("hi", 64), BitVec("hn", 64)
    k = BitVec("hk", 64)
    prove("timer heap: 4-ary child/parent index and slot bytes do not wrap",
          [ULT(i, n), ULE(n, 2**32), UGE(k, 1), ULE(k, 4)],
          And(LShR(4 * i + k - 1, 2) == i, UGT(4 * i + k, i), ULT((4 * i + k) * 16, B64(2**39))))


def iovecs():
    a, b = BitVec("la", 32), BitVec("lb", 32)
    A, B = ZeroExt(32, a), ZeroExt(32, b)
    prove("iovec: two u32 lengths sum in u64 without wrap", [],
          And(UGE(A + B, A), ULE(A + B, B64(2**33 - 2))))
    control("iovec: the same sum in u32 wraps", [], UGE(a + b, a))
    ret = BitVec("ret", 64)
    prove("iovec: kernel MAX_RW_COUNT keeps the result in Int32 (kernel assumption)",
          [ULE(ret, A + B), ULE(ret, 0x7FFFF000)], ULE(ret, 0x7FFFFFFF))
    control("iovec: without that cap Int32 truncates", [ULE(ret, A + B)], ULE(ret, 0x7FFFFFFF))
    cnt, i = BitVec("cnt", 64), BitVec("ix", 64)
    prove("iovec: 16-byte records stay in the fixed two-entry array",
          [UGE(cnt, 1), ULE(cnt, 2), ULT(i, cnt)], ULE(i * 16 + 16, B64(32)))
    off, n, size = BitVec("off", 64), BitVec("len", 64), BitVec("size", 64)
    room = If(ULT(off, size), size - off, B64(0))
    got = If(UGT(n, room), room, n)
    prove("socket buffer: clamped window ends inside the buffer",
          [ULE(size, 0x10000000), ULE(off, size)], ULE(off + got, size))
    control("socket buffer: unclamped length escapes",
            [ULE(size, 0x10000000), ULE(off, size)], ULE(off + n, size))
    prove("socket buffer: header + page rounding cannot wrap", [ULE(size, 0x10000000)],
          And(UGE((size + 64 + 4095) & ~B64(4095), size + 64),
              ULE((size + 64 + 4095) & ~B64(4095), B64(0x10002000))))


if __name__ == "__main__":
    t0 = time.time()
    for f in (fd_table, rings, poller, timeouts, iovecs):
        f()
    dt = time.time() - t0
    print(f"[SMT] {count} checks, {fails} failed, {dt:.2f}s, z3 {z3.get_version_string()}")
    if dt >= 15:
        print("[FAIL] SMT budget of 15 s exceeded")
        fails += 1
    sys.exit(1 if fails else 0)
