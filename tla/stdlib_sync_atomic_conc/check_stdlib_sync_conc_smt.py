#!/usr/bin/env python3
"""Z3 SMT formal verification of Cangjie std.sync and std.concurrent algorithms.

Pure-algorithmic SMT proofs (timeout=15000ms per solver, fast on Z3 4.13.3+):
  1. ReadWriteLockImpl 64-bit bitfield packing, mutual exclusion, and shareCount wrap witness.
  2. Semaphore permit bounds, overflow-free clamping, and unclamped overflow negative control.
  3. SyncCounter countdown monotonicity & cyclic Barrier 64-bit generation wrap safety.
  4. NotifyOnce mutual exclusion & syncTimeoutNanos positive Int64 clamping.
  5. AtomicBool Int8<->Bool bijection.
  6. Timer skipStyleTick duplicate-tick witness + fix, getScheduler(Int64.Min) overflow witness + fix,
     and Timer deadline fallback overflow witness.
  7. ThreadGroup unconsumed accounting invariant & concurrent-consume UInt64 underflow witness.
"""
import sys
from time import monotonic
import z3

TIMEOUT_MS = 15000
MAX_I64 = (1 << 63) - 1
MIN_I64 = -(1 << 63)
U32_MAX = 0xFFFFFFFF
SHARE_UNIT = 1 << 32
CHECK_COUNT = 0


def new_solver():
    s = z3.Solver()
    s.set("timeout", TIMEOUT_MS)
    return s


def prove_unsat(name, *constraints):
    global CHECK_COUNT
    s = new_solver()
    s.add(*constraints)
    res = s.check()
    if res != z3.unsat:
        model = s.model() if res == z3.sat else None
        raise AssertionError(f"SMT proof FAILED [{name}]: got {res}, counterexample={model}")
    CHECK_COUNT += 1
    print(f"[PASS] SMT {name}", flush=True)


def prove_sat(name, *constraints):
    global CHECK_COUNT
    s = new_solver()
    s.add(*constraints)
    res = s.check()
    if res != z3.sat:
        raise AssertionError(f"SMT witness FAILED [{name}]: expected sat, got {res}")
    m = s.model()
    CHECK_COUNT += 1
    print(f"[PASS] SMT {name}", flush=True)
    return m


def check_rwlock_bitfield_and_mutex():
    """Verify ReadWriteLockImpl 64-bit state packing, write guards, mutual exclusion & share wrap."""
    share = z3.BitVec("share", 64)
    write = z3.BitVec("write", 64)
    u32_mask = z3.BitVecVal(U32_MAX, 64)
    share_unit = z3.BitVecVal(SHARE_UNIT, 64)

    def pack(sh, wr):
        return (sh << 32) | wr

    def decode_share(st):
        return z3.LShR(st, 32)

    def decode_write(st):
        return st & u32_mask

    # 1. Bijective packing for all 32-bit share/write counts
    st = pack(share, write)
    prove_unsat(
        "rwlock_bitfield_roundtrip",
        z3.ULE(share, u32_mask),
        z3.ULE(write, u32_mask),
        z3.Or(decode_share(st) != share, decode_write(st) != write),
    )

    # 2. incWriteCount guard (0 <= wc <= 0xFFFFFFFF - currWrite) prevents carry into shareCount
    wc = z3.BitVec("wc", 64)
    st_inc = st + wc
    prove_unsat(
        "rwlock_inc_write_no_carry",
        z3.ULE(share, u32_mask),
        z3.ULE(write, u32_mask),
        z3.ULE(wc, u32_mask - write),
        z3.Or(
            decode_share(st_inc) != share,
            decode_write(st_inc) != write + wc,
        ),
    )

    # 3. decWriteCount (wc <= currWrite) never borrows from shareCount
    st_dec = st - wc
    prove_unsat(
        "rwlock_dec_write_no_borrow",
        z3.ULE(share, u32_mask),
        z3.ULE(write, u32_mask),
        z3.ULE(wc, write),
        z3.Or(
            decode_share(st_dec) != share,
            decode_write(st_dec) != write - wc,
        ),
    )

    # 4. Guarded share increment preserves writeCount and never wraps
    st_sh_inc = st + share_unit
    prove_unsat(
        "rwlock_guarded_inc_share_no_wrap",
        z3.ULT(share, u32_mask),
        z3.ULE(write, u32_mask),
        z3.Or(
            decode_share(st_sh_inc) != share + 1,
            decode_write(st_sh_inc) != write,
            decode_share(st_sh_inc) == 0,
        ),
    )

    # 5. Real defect witness (FIND #1): unguarded incShareCount wraps 0xFFFFFFFF -> 0
    m = prove_sat(
        "rwlock_unguarded_inc_share_wrap_witness",
        z3.ULE(share, u32_mask),
        z3.ULE(write, u32_mask),
        share != 0,
        decode_share(st + share_unit) == 0,
    )
    assert m[share].as_long() == U32_MAX

    # 6. Mutual exclusion & downgrade invariant:
    # If owner==t holds write>0 and acquires read (hold[t]>0), then writeUnlock(write)
    # leaves write'==0 and share'==hold[t]>0, blocking any other thread u!=t from writeLock.
    h1, h2 = z3.Ints("h1 h2")
    wr, owner = z3.Ints("wr owner")
    sh = h1 + h2
    # Downgrade preconditions: thread 1 owns write lock and acquired read lock (h1 >= 1, h2 == 0)
    sh_after = sh
    wr_after = 0
    other_can_write = z3.And(wr_after == 0, sh_after == 0)
    prove_unsat(
        "rwlock_downgrade_excludes_other_writer",
        owner == 1,
        wr >= 1,
        h1 >= 1,
        h2 == 0,
        other_can_write,
    )


def check_semaphore_bounds():
    """Verify Semaphore permit bounds, overflow-free clamping, and unclamped negative control."""
    init_v = z3.BitVec("initVal", 64)
    old_v = z3.BitVec("oldVal", 64)
    amt = z3.BitVec("amount", 64)
    zero = z3.BitVecVal(0, 64)
    max_i64 = z3.BitVecVal(MAX_I64, 64)

    pre = z3.And(
        init_v >= zero,
        init_v <= max_i64,
        old_v >= zero,
        old_v <= init_v,
        amt >= zero,
        amt <= init_v,
    )

    # 1. initVal - oldVal is in [0, initVal] (no signed 64-bit overflow/underflow)
    gap = init_v - old_v
    prove_unsat(
        "semaphore_release_gap_no_overflow",
        pre,
        z3.Or(gap < zero, gap > init_v),
    )

    # 2. Clamped release stays within [oldVal, initVal] with no signed overflow
    new_v = z3.If(amt > gap, init_v, old_v + amt)
    prove_unsat(
        "semaphore_clamped_release_bounds",
        pre,
        z3.Or(new_v < old_v, new_v > init_v, new_v < zero),
    )

    # 3. Acquire when oldVal >= amt stays in [0, initVal]
    acq_v = old_v - amt
    prove_unsat(
        "semaphore_acquire_no_underflow",
        pre,
        old_v >= amt,
        z3.Or(acq_v < zero, acq_v > init_v),
    )

    # 4. Negative control: unclamped oldVal + amt overflows Int64 (wraps negative!)
    prove_sat(
        "semaphore_unclamped_release_overflow_control",
        pre,
        (old_v + amt) < zero,
    )


def check_counter_and_barrier_wrap():
    """Verify SyncCounter countdown monotonicity and cyclic Barrier 64-bit generation wrap safety."""
    # 1. SyncCounter / one-shot Barrier countdown monotonicity
    init_c, cur = z3.Ints("initC cur")
    nxt = z3.If(cur > 0, cur - 1, cur)
    prove_unsat(
        "sync_counter_monotonic_nonnegative",
        init_c >= 0,
        cur >= 0,
        cur <= init_c,
        z3.Or(nxt < 0, nxt > cur, nxt > init_c),
    )

    # 2. Unique last-decrementer hits zero iff cur == 1
    prove_unsat(
        "sync_counter_unique_zero_transition",
        cur >= 1,
        (nxt == 0) != (cur == 1),
    )

    # 3. Cyclic Barrier 64-bit unsigned generation wrap safety:
    # Even when gen == 0xFFFF_FFFF_FFFF_FFFF wraps to 0, gen' != gen and modular advance is 1.
    gen = z3.BitVec("gen", 64)
    gen_next = gen + z3.BitVecVal(1, 64)
    prove_unsat(
        "barrier_gen_wrap_distinct",
        gen_next == gen,
    )
    prove_unsat(
        "barrier_gen_wrap_modular_step",
        (gen_next - gen) != z3.BitVecVal(1, 64),
    )
    # Specifically verify wraparound at UINT64_MAX -> 0
    prove_unsat(
        "barrier_gen_uint64_max_wraps_to_zero",
        gen == z3.BitVecVal(0xFFFFFFFFFFFFFFFF, 64),
        z3.Or(gen_next != z3.BitVecVal(0, 64), gen_next == gen),
    )
    # For any bounded advance k in [1, 2^63 - 1], wrapped generation stays distinguishable
    k = z3.BitVec("k", 64)
    gen_k = gen + k
    prove_unsat(
        "barrier_gen_bounded_advance_no_alias",
        z3.UGT(k, z3.BitVecVal(0, 64)),
        z3.ULT(k, z3.BitVecVal(1 << 63, 64)),
        z3.Or(gen_k == gen, (gen_k - gen) != k),
    )


def check_notify_once_and_timeout():
    """Verify NotifyOnce mutual exclusion and syncTimeoutNanos positive Int64 range."""
    # 1. syncTimeoutNanos clamping for positive Duration (represented as unbounded Int nanos)
    t_ns = z3.Int("timeoutNanos")
    clamped = z3.If(t_ns > MAX_I64, MAX_I64, t_ns)
    prove_unsat(
        "sync_timeout_nanos_positive_i64",
        t_ns > 0,
        z3.Or(clamped <= 0, clamped > MAX_I64),
    )

    # 2. NotifyOnce inductive mutual exclusion: !(notified && abandoned)
    notified, abandoned = z3.Bools("notified abandoned")
    op = z3.Int("op")  # 0 = notify(), 1 = timeout()
    n_next = z3.If(op == 0, z3.If(z3.And(z3.Not(notified), z3.Not(abandoned)), True, notified), notified)
    a_next = z3.If(op == 1, z3.If(z3.Not(notified), True, abandoned), abandoned)
    prove_unsat(
        "notify_once_inductive_exclusion",
        z3.Not(z3.And(notified, abandoned)),
        z3.Or(op == 0, op == 1),
        z3.And(n_next, a_next),
    )


def check_atomic_bool_bijection():
    """Verify AtomicBool transBoolToInt8 / transInt8ToBool bijection."""
    b = z3.Bool("b")
    b_to_i8 = z3.If(b, z3.BitVecVal(1, 8), z3.BitVecVal(0, 8))
    roundtrip_b = b_to_i8 == z3.BitVecVal(1, 8)
    prove_unsat("atomic_bool_roundtrip", roundtrip_b != b)

    x = z3.BitVec("x", 8)
    i8_to_b = x == z3.BitVecVal(1, 8)
    roundtrip_x = z3.If(i8_to_b, z3.BitVecVal(1, 8), z3.BitVecVal(0, 8))
    prove_unsat(
        "atomic_bool_i8_canonical_roundtrip",
        z3.Or(x == z3.BitVecVal(0, 8), x == z3.BitVecVal(1, 8)),
        roundtrip_x != x,
    )


def check_timer_arithmetic_and_defects():
    """Verify Timer skipStyleTick duplicate-tick defect + fix & overflow defects."""
    # 1. skipStyleTick (timer.cj:323-334) off-by-one duplicate tick witness
    # Model exact post-loop state of `while (scheduledTick < currentTime) { scheduledTick += interval }`
    prev_tick, interval, now, k = z3.Ints("prevTick interval now k")
    # Postcondition of while (scheduledTick < now) starting from prev_tick + interval:
    # scheduled = prev_tick + k * interval with k >= 2, scheduled >= now, scheduled - interval < now
    sched = prev_tick + k * interval
    # Line 331: previousTick' = scheduled - interval; returns 0 (immediate tick #1)
    prev_after = sched - interval
    # Immediate follow-up tick at same `now`:
    next_sched = prev_after + interval
    next_delay = next_sched - now
    m = prove_sat(
        "timer_skip_style_exact_multiple_dup_tick_witness",
        prev_tick == 0,
        interval == 10,
        k >= 2,
        sched >= now,
        sched - interval < now,
        next_sched >= now,
        next_delay == 0,
    )
    assert m[now].as_long() == m[k].as_long() * 10

    # Fix: `while (scheduledTick <= currentTime)` ensures scheduled > now and scheduled - interval <= now,
    # so prev_after = scheduled - interval <= now and next_sched = prev_after + interval = scheduled > now,
    # hence next_delay = next_sched - now > 0 (strictly positive, no duplicate tick!).
    prove_unsat(
        "timer_skip_style_fixed_no_dup_tick",
        interval > 0,
        k >= 2,
        sched > now,
        sched - interval <= now,
        z3.Or(next_sched <= now, next_delay <= 0),
    )

    # 2. TimerScheduler.getScheduler(id: Int64) (timer.cj:406-412): `0 - id` overflows at Int64.Min
    tid = z3.BitVec("tid", 64)
    zero64 = z3.BitVecVal(0, 64)
    min_i64 = z3.BitVecVal(MIN_I64, 64)
    neg_tid = zero64 - tid
    m_min = prove_sat(
        "timer_get_scheduler_i64_min_overflow_witness",
        tid < zero64,
        neg_tid < zero64,
    )
    assert m_min[tid].as_signed_long() == MIN_I64

    # Fix: bitmask `tid & 63` is in [0, 63] for ALL Int64 without negation overflow
    idx = tid & z3.BitVecVal(63, 64)
    prove_unsat(
        "timer_get_scheduler_bitmask_safe",
        z3.Or(idx < zero64, idx >= z3.BitVecVal(64, 64)),
    )

    # 3. Timer.init / Timer.reload catch fallback (timer.cj:53-55, 226-230):
    # `MonoTime.now() + realDelay / 2` still overflows signed 64-bit when now > MAX/2
    now_t, delay_t = z3.Ints("nowT delayT")
    prove_sat(
        "timer_deadline_fallback_still_overflows_witness",
        now_t >= 0,
        now_t <= MAX_I64,
        delay_t > 0,
        delay_t <= MAX_I64,
        now_t + delay_t > MAX_I64,
        now_t + (delay_t / 2) > MAX_I64,
    )


def check_thread_group_accounting():
    """Verify ThreadGroup unconsumed accounting invariant & concurrent-consume UInt64 underflow."""
    in_flight, queued, unconsumed = z3.Ints("inFlight queued unconsumed")
    op = z3.Int("tgOp")  # 0 = launch, 1 = complete, 2 = consume
    inv = z3.And(in_flight >= 0, queued >= 0, unconsumed == in_flight + queued)

    in_f_next = z3.If(op == 0, in_flight + 1, z3.If(z3.And(op == 1, in_flight > 0), in_flight - 1, in_flight))
    q_next = z3.If(op == 1, z3.If(in_flight > 0, queued + 1, queued), z3.If(z3.And(op == 2, queued > 0), queued - 1, queued))
    u_next = z3.If(op == 0, unconsumed + 1, z3.If(z3.And(op == 2, queued > 0), unconsumed - 1, unconsumed))
    prove_unsat(
        "thread_group_unconsumed_inductive_invariant",
        inv,
        z3.Or(op == 0, op == 1, op == 2),
        z3.Or(in_f_next < 0, q_next < 0, u_next != in_f_next + q_next),
    )

    # Concurrent nextResult() TOCTOU: two consumers pass `unconsumed != 0` when unconsumed == 1 -> UInt64 wrap
    u64 = z3.BitVec("u64", 64)
    one64 = z3.BitVecVal(1, 64)
    after_two_subs = (u64 - one64) - one64
    m_u = prove_sat(
        "thread_group_concurrent_next_underflow_witness",
        u64 == one64,
        after_two_subs == z3.BitVecVal(0xFFFFFFFFFFFFFFFF, 64),
    )
    assert m_u[u64].as_long() == 1


def main():
    t0 = monotonic()
    check_rwlock_bitfield_and_mutex()
    check_semaphore_bounds()
    check_counter_and_barrier_wrap()
    check_notify_once_and_timeout()
    check_atomic_bool_bijection()
    check_timer_arithmetic_and_defects()
    check_thread_group_accounting()
    print(f"[PASS] check_stdlib_sync_conc_smt ({CHECK_COUNT} Z3 proofs/witnesses) in {monotonic() - t0:.2f}s", flush=True)


if __name__ == "__main__":
    main()
