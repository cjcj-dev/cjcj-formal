#!/usr/bin/env python3
"""Print a Z3 SAT witness from the live source for every defect in FINDINGS.md. SAT means the defect is present."""
from paired_smt import check_z3
import sys

sys.dont_write_bytecode = True
import z3  # noqa: E402
import run  # noqa: E402
from engine import conj  # noqa: E402

RT, TM = "runtime/native/runtime_ffi.c", "time/native/time.c"
N1, N2, N3, PM = "net/native/net_wasi.c", "net/native/net_wasip2.c", "net/native/net_wasip3.c", "process/native/process_impl_macos.c"


def field(p, i):
    from engine import ext
    return ext((p.s.ret if isinstance(p.s.ret, list) else p.s.env["ret"])[i], 64)


CASES = [
    ("F1", RT, 24, "CJ_OS_ProcessorCount", {"__linux__": 1}, lambda p: z3.Or(p.r >= 1, p.r != -1), "the documented sysconf failure value is not returned as a count"),
    ("F2", TM, 18, "CJ_TIME_Now", {}, lambda p: z3.Implies(p.eff[0][2].t != 0, field(p, 1) < 0), "clock failure is reported through nanosec < 0"),
    ("F2", TM, 35, "CJ_TIME_MonotonicNow", {}, lambda p: z3.Implies(p.eff[0][2].t != 0, field(p, 1) < 0), "clock failure is reported through nanosec < 0"),
    ("F3", N1, 185, "CJ_RawAddressLenGet", {}, lambda p: p.safe, "no null dereference"),
    ("F4", N2, 559, "CJ_GetOptionInt", {}, lambda p: z3.Implies(p.r == -1, p.eff[0][2].t < 0), "-1 only on failure"),
    ("F4", N3, 1144, "CJ_GetOptionInt", {}, lambda p: z3.Implies(p.r == -1, p.eff[0][2].t < 0), "-1 only on failure"),
    ("F5", PM, 48, "GetSystemTimeOrUserTime", {"__ios__": 1}, lambda p: z3.Implies(z3.And(p.a("kind") != p.c("TIMEKIND_USER"), p.a("kind") != p.c("TIMEKIND_SYSTEM")), p.r == -1), "unknown kind is rejected"),
]
rc = 0
for tag, f, line, name, defs, want, text in CASES:
    s = z3.Solver()
    s.set("timeout", run.TIMEOUT_MS)
    s.add(z3.Or(*[z3.And(conj(p.s.pc), z3.Not(want(p))) for p in run.paths(f, line, name, defs, {})]))
    r = check_z3(s)
    rc |= r != z3.sat
    m = s.model() if r == z3.sat else []
    print(f"[{tag}] {f}:{line} {name}: '{text}' z3 {str(r).upper()}: " + ", ".join(f"{d} = {m[d].as_signed_long() if z3.is_bv_value(m[d]) else m[d]}" for d in m))
sys.exit(rc)
