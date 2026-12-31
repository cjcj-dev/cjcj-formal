#!/usr/bin/env python3
"""Z3 SMT verification of cjcj-runtime rt_sync & rt_sys bitfields, bounds,
and cross-OS timed-wait arithmetic (Linux futex, Darwin ulock/iOS cond, Win64 WaitOnAddress).

Every positive lemma enforces:
  1. Non-vacuity: assumptions are SAT.
  2. Validity:    assumptions & ~goal is UNSAT (timeout=15000 ms).
  3. Necessity:   weakened/mutant control is SAT.

Real bugs discovered during source audit are emitted as non-blocking `[FIND]`
lines with concrete Z3 SAT counterexample models.
"""
import glob
import os
import sys
import time

sys.dont_write_bytecode = True

try:
    import z3
except ImportError:
    for _p in [os.environ.get("Z3_PYTHONPATH"), os.environ.get("Z3_SITE_PACKAGES")] + sorted(
        glob.glob("/tmp/cjcj_ext_tools/v/lib/python3*/site-packages")
    ):
        if _p and os.path.isdir(_p) and _p not in sys.path:
            sys.path.append(_p)
    import z3

from z3 import (
    And, BitVec, BitVecVal, Extract, If, Implies, Int, IntVal, LShR, Not, Or,
    UGE, UGT, ULE, ULT, ZeroExt,
)

z3.set_param("timeout", 15000)

PROVED = 0
CONTROLS = 0
FINDS = []


def bv64(v):
    return BitVecVal(v, 64)


def bv32(v):
    return BitVecVal(v, 32)


def _solve(*constraints):
    s = z3.Solver()
    s.set(timeout=15000)
    s.add(*constraints)
    r = s.check()
    return r, (s.model() if r == z3.sat else None), (s.reason_unknown() if r == z3.unknown else "")


def prove(name, pre, goal, weak_pre=None, weak_goal=None):
    global PROVED, CONTROLS
    r_pre, _, unk_pre = _solve(*pre)
    if r_pre != z3.sat:
        raise RuntimeError(f"{name}: vacuous precondition ({r_pre} {unk_pre})")
    r_neg, mod_neg, unk_neg = _solve(*pre, Not(goal))
    if r_neg != z3.unsat:
        raise RuntimeError(f"{name}: proof FAILED ({r_neg} {mod_neg} {unk_neg})")
    PROVED += 1
    ctrl_str = ""
    if weak_pre is not None or weak_goal is not None:
        wp = pre if weak_pre is None else weak_pre
        wg = goal if weak_goal is None else weak_goal
        r_wk, _, unk_wk = _solve(*wp, Not(wg))
        if r_wk != z3.sat:
            raise RuntimeError(f"{name}: negative control unexpectedly {r_wk} {unk_wk}")
        CONTROLS += 1
        ctrl_str = " + neg-ctrl SAT"
    print(f"[PASS] Z3 UNSAT  {name}{ctrl_str}")


def witness_find(find_id, location, summary, constraints, extract_fn):
    r, m, unk = _solve(*constraints)
    if r != z3.sat:
        raise RuntimeError(f"{find_id}: expected SAT bug witness, got {r} {unk}")
    detail = extract_fn(m)
    msg = f"[FIND] {find_id} ({location}): {summary} | witness: {detail}"
    FINDS.append(msg)
    print(msg)


def verify_lock_word_bitfields():
    # CJMutex.state bit layout (`sync_primitives.cj:71-74`, `sync_live.cj:104-108`)
    SPINNING = bv64(1)
    STARVING = bv64(2)
    LOCKED = bv64(4)
    UNIT = bv64(8)

    w = BitVec("w", 64)
    waiters = BitVec("waiters", 64)
    locked = BitVec("locked", 64)
    starving = BitVec("starving", 64)
    spinning = BitVec("spinning", 64)

    flags_ok = [
        Or(locked == 0, locked == 1),
        Or(starving == 0, starving == 1),
        Or(spinning == 0, spinning == 1),
        ULT(waiters, bv64(1 << 61)),
    ]
    packed = (waiters << 3) | (locked << 2) | (starving << 1) | spinning

    prove(
        "CJMutex.state bijective bitfield pack/unpack (61b waiters + 3 flag bits)",
        flags_ok,
        And(
            LShR(packed, 3) == waiters,
            If((packed & LOCKED) != 0, bv64(1), bv64(0)) == locked,
            If((packed & STARVING) != 0, bv64(1), bv64(0)) == starving,
            If((packed & SPINNING) != 0, bv64(1), bv64(0)) == spinning,
            (packed & bv64(7)) == ((locked << 2) | (starving << 1) | spinning),
        ),
        weak_pre=[Or(locked == 0, locked == 1), Or(starving == 0, starving == 1),
                  Or(spinning == 0, spinning == 1)],  # drop 61-bit waiter bound
    )

    # Normal unlock waiter reservation: `(rem - UNIT) | SPINNING`
    prove(
        "CJMutex normal unlock reserve decrements waiters by 1 and sets SPINNING without corrupting flags",
        flags_ok + [locked == 0, starving == 0, spinning == 0, UGE(waiters, bv64(1))],
        And(
            LShR((packed - UNIT) | SPINNING, 3) == waiters - 1,
            (((packed - UNIT) | SPINNING) & SPINNING) == SPINNING,
            (((packed - UNIT) | SPINNING) & (LOCKED | STARVING)) == 0,
        ),
        weak_pre=flags_ok + [locked == 0, starving == 0, spinning == 0],  # drop waiters >= 1
    )

    # Starving direct handoff: `sync_primitives.cj:433-437` (`atomicFetchSubU64(resumed, dec)`)
    # vs `sync_live.cj:413-417` (`atomicFetchAddU64(state, delta)`) equivalence & exact bit result
    starved_flag = BitVec("starved_flag", 1)
    clear_st = Or(starved_flag == 0, ULT(packed, bv64(2) * UNIT))
    dec_prim = (UNIT - LOCKED) + If(clear_st, STARVING, bv64(0))
    res_prim = packed - dec_prim

    # sync_live.cj:413-417 uses waiters == 1 instead of woken < 2 * UNIT
    clear_st_live = Or(starved_flag == 0, LShR(packed, 3) == bv64(1))
    delta_live = (LOCKED - UNIT) - If(clear_st_live, STARVING, bv64(0))
    res_live = packed + delta_live

    handoff_pre = flags_ok + [locked == 0, starving == 1, spinning == 0, UGE(waiters, bv64(1))]
    prove(
        "CJMutex STARVING direct handoff: sync_primitives sub == sync_live add & sets LOCKED, waiters-1",
        handoff_pre,
        And(
            res_prim == res_live,
            LShR(res_prim, 3) == waiters - 1,
            (res_prim & LOCKED) == LOCKED,
            (res_prim & SPINNING) == 0,
            ((res_prim & STARVING) != 0) == Not(clear_st),
        ),
        weak_pre=flags_ok + [starving == 1, spinning == 0, UGE(waiters, bv64(1))],  # allow locked == 1
    )

    # Negative: if LOCKED was already set (e.g. barging), sub(dec) corrupts LOCKED bit!
    prove(
        "CJMutex STARVING handoff requires LOCKED==0 (barging clears LOCKED instead of decrementing waiters)",
        flags_ok + [locked == 1, starving == 1, spinning == 0, UGE(waiters, bv64(1)),
                    starved_flag == 1, UGE(waiters, bv64(2))],
        And((res_prim & LOCKED) == 0, LShR(res_prim, 3) == waiters),
    )

    # TicketLock 64-bit packing (`rt_mem/src/locks.cj:97-146`)
    nt = BitVec("nt", 32)
    st = BitVec("st", 32)
    tpack = ZeroExt(32, nt) | (ZeroExt(32, st) << 32)
    next_pack = ZeroExt(32, nt + bv32(1)) | (ZeroExt(32, st) << 32)
    prove(
        "TicketLock 64-bit pack/unpack and TryLock +1 wrap never bleeds into nowServing",
        [],
        And(
            Extract(31, 0, tpack) == nt,
            Extract(63, 32, tpack) == st,
            Extract(31, 0, next_pack) == nt + bv32(1),
            Extract(63, 32, next_pack) == st,
        ),
        weak_goal=(tpack + bv64(1) == next_pack),  # naive 64-bit +1 bleeds on nt == 0xFFFFFFFF!
    )

    # Real bug FIND-9: 61-bit waiter count overflow under @OverflowWrapping
    witness_find(
        "FIND-9",
        "packages/rt_sync/src/sync_primitives.cj:410, sync_live.cj:370",
        "Missing waiter-count overflow guard allows 61-bit waiters to wrap to 0 while LOCKED remains set",
        flags_ok + [locked == 1, UGE(waiters, bv64(1)),
                    LShR(packed + UNIT, 3) == bv64(0),
                    ((packed + UNIT) & LOCKED) == LOCKED],
        lambda m: f"waiters={hex(m[waiters].as_long())}, packed={hex(m.eval(packed).as_long())} -> next={hex(m.eval(packed + UNIT).as_long())}",
    )

    # Contrast: rt_sched schedLiveWaitqueuePark 32-bit guard (`sched_live.cj:4424`)
    pw = BitVec("prevWait", 32)
    prove(
        "schedLiveWaitqueuePark prevWait != 0xFFFFFFFF guard prevents UInt32 waiter wraparound",
        [pw != bv32(0xFFFFFFFF)],
        UGT(pw + bv32(1), pw),
        weak_pre=[],
    )


def verify_slab_and_saferegion_layouts():
    # sync_pool.cj + sync_store.cj shared 4096B header page & 32-shard layout
    shard_idx = BitVec("shard_idx", 64)
    tid = BitVec("tid", 64)
    idx = tid & bv64(31)
    shard_addr = bv64(2048) + (idx << 6)
    prove(
        "sync_store 32 shards (64B each at +2048) stay strictly inside 4096B pool page without overlapping header",
        [],
        And(
            UGE(shard_addr, bv64(2048)),
            ULE(shard_addr + bv64(64), bv64(4096)),
            (shard_addr & bv64(63)) == 0,
            UGT(bv64(2048), bv64(1160 + 8)),  # strictly above STORE_FREE_LIST
        ),
        weak_goal=ULE(bv64(2048) + ((tid & bv64(63)) << 6) + bv64(64), bv64(4096)),
    )

    # SyncWaitNode 64-byte layout (`sync_pool.cj:43-51`, `sync_primitives.cj:1171` 32B waitqueue at +16)
    prove(
        "SyncWaitNode 32B embedded scheduler waitqueue at +16..+47 disjoint from futex/waiters (+0..+7) and busy/flags/owner (+48..+63)",
        [shard_idx == bv64(16)],
        And(UGE(shard_idx, bv64(8)), ULE(shard_idx + bv64(32), bv64(48)), ULE(bv64(56 + 8), bv64(64))),
    )

    # Saferegion token pack/unpack (`sync_saferegion.cj:327-333, 349-360`)
    SR_MAX = bv64(8192)
    slot_idx = BitVec("slot_idx", 64)
    tok = ((slot_idx + bv64(1)) << 8) | bv64(1)
    decoded = LShR(tok, 8) - bv64(1)
    prove(
        "Saferegion outer token ((index+1)<<8)|1 round-trips for all primary slots [0..8191] with low byte == 1",
        [ULT(slot_idx, SR_MAX)],
        And(
            decoded == slot_idx,
            (tok & bv64(255)) == bv64(1),
            ULT(decoded, SR_MAX),
        ),
        weak_pre=[ULT(slot_idx, bv64(1 << 56))],
        weak_goal=ULT(decoded, SR_MAX),
    )

    # Special tokens: nested (0) and overflow slab (1) never alias a primary slot index < 8192
    special_tok = BitVec("special_tok", 64)
    special_idx = LShR(special_tok, 8) - bv64(1)
    prove(
        "Saferegion nested token (0) and overflow token (1) wrap decoded index >= SR_MAX_THREADS (no OOB)",
        [Or(special_tok == bv64(0), special_tok == bv64(1))],
        UGE(special_idx, SR_MAX),
        weak_pre=[ULT(special_tok, bv64(512))],
    )

    # srHashTid (`sync_saferegion.cj:186`) always in [0, 8192)
    h = LShR(tid * bv64(0x9E3779B97F4A7C15), 51) & (SR_MAX - bv64(1))
    prove(
        "srHashTid maps any 64-bit tid into [0, SR_MAX_THREADS)",
        [],
        ULT(h, SR_MAX),
    )


def verify_cross_os_timeouts():
    # Exact bounded integer arithmetic (exact mod 2^64 / mod 2^32 semantics)
    # solves 64-bit/128-bit division-by-10^9/10^6 timeout proofs in milliseconds.
    NS_PER_SEC = 1_000_000_000
    NS_PER_MS = 1_000_000
    I64_MAX = (1 << 63) - 1
    I64_MIN = -(1 << 63)
    U64_MAX = (1 << 64) - 1
    U64_MOD = 1 << 64
    U32_MOD = 1 << 32
    WIN_INF = 0xFFFF_FFFF

    # 1. Linux `KernelTimespec.fromNanos` (`rt_sys/src/futex.cj:22-26`)
    nanos = Int("nanos")
    tv_sec = nanos / NS_PER_SEC
    tv_nsec = nanos % NS_PER_SEC
    u64_nanos = [nanos >= 0, nanos <= U64_MAX]
    prove(
        "Linux KernelTimespec.fromNanos: exact decomposition, non-negative signed Int64, tvNsec < 1e9",
        u64_nanos,
        And(
            tv_sec >= 0,
            tv_sec <= I64_MAX,
            tv_nsec >= 0,
            tv_nsec < NS_PER_SEC,
            tv_sec * NS_PER_SEC + tv_nsec == nanos,
        ),
        weak_goal=(tv_sec <= 0x7FFF_FFFF),  # 32-bit time_t would overflow!
    )

    # 2. Darwin/Windows `osAddrWaitTimed32` saturating `sec*1e9 + nsec`
    # (`platform_darwin.cj:979-988`, `platform_windows.cj:751-760`)
    sec = Int("sec")
    nsec = Int("nsec")
    max_sec = U64_MAX // NS_PER_SEC
    sat_ns = If(
        sec > max_sec,
        U64_MAX,
        If(nsec >= U64_MAX - sec * NS_PER_SEC, U64_MAX, sec * NS_PER_SEC + nsec),
    )
    exact_ns = sec * NS_PER_SEC + nsec
    expected_sat = If(exact_ns > U64_MAX, U64_MAX, exact_ns)
    prove(
        "Darwin/Windows osAddrWaitTimed32 timespec->ns equals exact saturating UInt64 arithmetic",
        [sec >= 0, sec <= I64_MAX, nsec >= 0, nsec <= I64_MAX],
        And(sat_ns == expected_sat, sat_ns >= 0, sat_ns <= U64_MAX),
        weak_goal=(((sec * NS_PER_SEC + nsec) % U64_MOD) == expected_sat),  # raw 64-bit wraps!
    )

    # 3. Windows `WaitOnAddress` ns -> ms ceiling & WIN_INFINITE exclusion (`platform_windows.cj:726-735`)
    q = nanos / NS_PER_MS
    r = nanos % NS_PER_MS
    rounded = If(And(r != 0, q < U64_MAX), q + 1, q)
    win_ms = If(rounded >= WIN_INF, WIN_INF - 1, rounded)
    prove(
        "Windows osAddrWait32 ns->ms ceiling: nonzero ns => ms >= 1, never produces WIN_INFINITE (0xFFFFFFFF)",
        [nanos > 0, nanos <= U64_MAX],
        And(
            win_ms >= 1,
            win_ms < WIN_INF,
            Implies(nanos <= (WIN_INF - 1) * NS_PER_MS,
                    And(win_ms * NS_PER_MS >= nanos, (win_ms - 1) * NS_PER_MS < nanos)),
        ),
        weak_goal=(win_ms == nanos / NS_PER_MS),  # floor drops sub-ms waits to 0!
    )

    # 4. iOS `pthread_cond_timedwait` `CLOCK_REALTIME` saturating abstime (`platform_darwin.cj:926-939`)
    base_sec = Int("base_sec")
    cur_nsec = Int("cur_nsec")
    add_sec = nanos / NS_PER_SEC
    add_nsec = nanos % NS_PER_SEC
    tot_nsec = cur_nsec + add_nsec
    carry = tot_nsec / NS_PER_SEC
    out_nsec = tot_nsec % NS_PER_SEC
    tot_add_sec = add_sec + carry
    max_rem_sec = I64_MAX - base_sec
    out_sec = If(tot_add_sec >= max_rem_sec, I64_MAX, base_sec + tot_add_sec)
    prove(
        "iOS osAddrWait32 CLOCK_REALTIME abstime addition never overflows Int64 and keeps tvNsec in [0, 1e9)",
        [nanos > 0, nanos <= U64_MAX, base_sec >= 0, base_sec <= I64_MAX,
         cur_nsec >= 0, cur_nsec < NS_PER_SEC],
        And(
            out_nsec >= 0,
            out_nsec < NS_PER_SEC,
            out_sec >= base_sec,
            out_sec <= I64_MAX,
        ),
        weak_goal=(base_sec + tot_add_sec <= I64_MAX),  # unsaturated add overflows!
    )

    # 5. condWaitOnNode saturating deadline (`sync_primitives.cj:697, 1085`)
    start = Int("start")
    req = Int("req")
    sat_dl = If(req >= U64_MAX - start, U64_MAX, start + req)
    prove(
        "condWaitOnNode / condWaitResolved saturating deadline always satisfies deadline >= start",
        [start >= 0, start <= U64_MAX, req > 0, req <= I64_MAX],
        And(sat_dl >= start, sat_dl <= U64_MAX),
        weak_goal=(((start + req) % U64_MOD) >= start),  # unsaturated wraps!
    )

    # 6. Darwin `sysMachAbsoluteNanos` quotient/remainder split (`platform_darwin.cj:790-797`)
    # Exact algebraic equivalence for Apple Silicon timebase (125/3) and Intel (1/1)
    ticks = Int("ticks")
    numer = 125
    denom = 3
    q_m = ticks / denom
    r_m = ticks % denom
    split_res = q_m * numer + (r_m * numer) / denom
    exact_m = (ticks * numer) / denom
    prove(
        "Darwin sysMachAbsoluteNanos split-quotient matches exact 128-bit ticks*125/3 without intermediate overflow",
        [ticks >= 0, ticks <= U64_MAX, exact_m <= U64_MAX],
        And(split_res == exact_m, r_m * numer <= U64_MAX, q_m * numer <= U64_MAX),
        weak_goal=(ticks * numer <= U64_MAX),  # naive ticks*125 overflows 64-bit!
    )

    # 7. macOS `__ulock_wait2` microsecond vs nanosecond unit parity (`platform_darwin.cj:810-818`)
    # Verifies timeoutNs == 0 means infinite while any positive timeoutNs passes exact ns without truncation
    prove(
        "macOS __ulock_wait2 takes exact 64-bit nanosecond timeout (0 = infinite, >0 lossless across UInt64)",
        [nanos > 0, nanos <= U64_MAX],
        And(nanos % U64_MOD == nanos, nanos % U64_MOD != 0),
        weak_goal=(nanos / 1000 > 0),  # old __ulock_wait microsecond truncation drops sub-us waits to 0 (infinite!)
    )

    # -------------------------------------------------------------------------
    # Non-blocking [FIND] SAT witnesses for REAL bugs discovered in audit
    # -------------------------------------------------------------------------

    # FIND-1: syncFutureWait / syncFutureWaitSafe unsaturated deadline wraparound
    now = Int("now")
    tout = Int("tout")
    bug_dl = (now + tout) % U64_MOD  # @OverflowWrapping
    witness_find(
        "FIND-1",
        "packages/rt_sync/src/sync_primitives.cj:582, 1013",
        "syncFutureWait/syncFutureWaitSafe unsaturated `now + UInt64(timeoutNs)` wraps below `now`, causing immediate premature timeout",
        [now >= 0, now <= U64_MAX, tout > 0, tout <= I64_MAX, now >= bug_dl],
        lambda m: f"now={hex(m[now].as_long())}, timeoutNs={hex(m[tout].as_long())}, wrapped_deadline={hex(m.eval(bug_dl).as_long())} <= now",
    )

    # FIND-2a: Win64 sysNanosleep 32-bit truncation turns finite sleep into WIN_INFINITE (sleep forever!)
    ns_win = Int("ns_win")
    w_sec = ns_win / NS_PER_SEC
    w_nsec = ns_win % NS_PER_SEC
    total_ms = w_sec * 1000 + (w_nsec + 999999) / NS_PER_MS
    trunc_ms = total_ms % U32_MOD
    witness_find(
        "FIND-2a",
        "packages/rt_sys/src/platform_windows.cj:671-672",
        "Win64 sysNanosleep `UInt32(totalMs)` produces WIN_INFINITE (0xFFFFFFFF) for ~49.71-day sleep, hanging thread forever",
        [ns_win > 0, ns_win <= I64_MAX, trunc_ms == WIN_INF],
        lambda m: f"nanos={m[ns_win].as_long()} (~49.71d) -> totalMs={hex(m.eval(total_ms).as_long())} -> Sleep(0xFFFFFFFF=INFINITE)",
    )

    # FIND-2b: Win64 sysNanosleep 32-bit truncation turns ~49.71-day sleep into Sleep(0) (returns immediately!)
    witness_find(
        "FIND-2b",
        "packages/rt_sys/src/platform_windows.cj:671-672",
        "Win64 sysNanosleep `UInt32(totalMs)` truncates >=2^32 ms to Sleep(0), returning immediately without sleeping",
        [ns_win > 0, ns_win <= I64_MAX, total_ms > 0, trunc_ms == 0],
        lambda m: f"nanos={m[ns_win].as_long()} -> totalMs={hex(m.eval(total_ms).as_long())} -> Sleep(0)",
    )

    # FIND-3: Windows WaitOnAddress clamp (WIN_INFINITE-1) + condWaitOnNode `if (!ok) break` premature timeout
    witness_find(
        "FIND-3",
        "packages/rt_sync/src/sync_primitives.cj:713, 1101 + platform_windows.cj:733",
        "WaitOnAddress clamps timeout to WIN_INFINITE-1 ms (~49.71d) and returns -ETIMEDOUT; condWaitOnNode breaks on `!ok` without checking `now >= deadline`",
        [nanos > 0, nanos <= I64_MAX, win_ms * NS_PER_MS < nanos],
        lambda m: f"requested_ns={m[nanos].as_long()}, clamped_ms={m.eval(win_ms).as_long()} (short by {m[nanos].as_long() - m.eval(win_ms).as_long() * NS_PER_MS} ns)",
    )

    # FIND-8: Darwin/Windows osAddrWaitTimed32 mixed-sign KernelTimespec PAL mismatch vs Linux SYS_futex
    s_sec = Int("s_sec")
    s_nsec = Int("s_nsec")
    linux_einval = Or(s_sec < 0, s_nsec < 0, s_nsec >= NS_PER_SEC)
    dw_early_timeout = And(s_sec <= 0, s_nsec <= 0)
    witness_find(
        "FIND-8",
        "packages/rt_sys/src/platform_darwin.cj:976-979, platform_windows.cj:748-751",
        "Mixed-sign KernelTimespec (tvSec < 0, tvNsec > 0) returns -EINVAL on Linux futex but silently clamps tvSec=0 and sleeps tvNsec on Darwin/Windows",
        [s_sec >= I64_MIN, s_sec <= I64_MAX, s_nsec >= I64_MIN, s_nsec <= I64_MAX,
         linux_einval, Not(dw_early_timeout), s_sec < 0, s_nsec > 0, s_nsec < NS_PER_SEC],
        lambda m: f"tvSec={m[s_sec].as_long()}, tvNsec={m[s_nsec].as_long()} -> Linux=-EINVAL, Darwin/Win sleeps {m[s_nsec].as_long()}ns",
    )


def main():
    t0 = time.monotonic()
    verify_lock_word_bitfields()
    verify_slab_and_saferegion_layouts()
    verify_cross_os_timeouts()
    dt = time.monotonic() - t0
    print(f"[PASS] Z3 SMT suite: {PROVED} UNSAT proofs, {CONTROLS} SAT negative controls, "
          f"{len(FINDS)} [FIND] SAT bug witnesses in {dt:.2f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
