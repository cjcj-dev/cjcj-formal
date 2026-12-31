"""WASI shim arithmetic, fibers, reactor, and heap growth."""
from engine import *
I = Int("slot")
for f in sorted((ROOTS[RT] / "packages/rt_wasm").glob("*.cj")):
    CONST.update({k: v for k, v in load_consts(RT, "packages/rt_wasm/" + f.name).items() if k not in CONST})
fd, clk, left, ptr, i, ln, rc = BitVecs("fd clock left ptr i len rc", 32)
u, s = (lambda b: V(b)), (lambda b: V(b, True))
S = lambda n, *a: rt("wasm_js_host", n, *a)
# ---- WASI shims on js ----
W, R, FS, FI = S("__wasi_fd_write"), S("__wasi_fd_read"), S("__wasi_fd_fdstat_get"), S("__wasi_fd_filestat_get")
prove(W, "shim_write_fd_guard", "only fds 1 and 2 are writable", lambda t: ev(cond(t, "fd"), {"fd": u(fd)}) == Or(fd == 1, fd == 2), ("fd != 2u32", "fd != 3u32"))
prove(R, "shim_read_fd_guard", "only fd 0 is readable", lambda t: ev(cond(t, "fd"), {"fd": u(fd)}) == (fd == 0), ("fd != 0u32", "fd != 1u32"))
prove(FS, "shim_fdstat_guard", "fdstat rejects exactly the non-stdio fds", lambda t: ev(cond(t, "fd >"), {"fd": u(fd)}) == ULT(fd, 3), ("fd > 2u32", "fd > 3u32"))
prove(FS, "shim_fdstat_rights", "rights are FD_READ(1<<1) for stdin and FD_WRITE(1<<6) otherwise", lambda t: bv(ev(args(t, "wasmWriteI64", 1)[1], {"fd": u(fd)}), 64) != If(fd == 0, BitVecVal(1 << 1, 64), BitVecVal(1 << 6, 64)), ("64i64", "32i64"))
k = BitVec("byte", 32); st0 = BitVecVal(0, 32)
def b(t):
    off = [bv(ev(args(t, "wasmWriteI64", n)[0], {"stat": u(st0)})) for n in range(3)]
    return Or([UGT(o, 16) for o in off] + [And(ULT(k, 24), *[Not(And(UGE(k, o), ULT(k, o + 8))) for o in off])])
prove(FS, "shim_fdstat_covers_24", "the three stores initialise all 24 fdstat bytes and nothing else", b, ("stat + 16u32", "stat + 24u32"))
def b(t):
    j = BitVec("iter", 32); step = ev(after(t, r"offset \+= ")).b; o = j * step
    g = ev(cond(t, "offset <"), {"offset": u(o)})
    q = LShR(k, 3) * step; gq = ev(cond(t, "offset <"), {"offset": u(q)})
    return Or(And(ULT(j, 1000), g, UGT(o + 8, 64)), And(ULT(k, 64), Not(And(gq, ULE(q, k), ULT(k, q + 8)))))
prove(FI, "shim_filestat_covers_64", "the zeroing loop covers exactly 64 filestat bytes", b, ("offset < 64u32", "offset < 65u32"))
prove(FI, "shim_filestat_type_offset", "filetype sits after the u64 dev and ino fields", lambda t: bv(ev(args(t, "wasmWriteU8")[0], {"stat": u(ptr)})) != ptr + 8 + 8, ("stat + 16u32", "stat + 8u32"))
for n in ("__wasi_clock_time_get", "__wasi_clock_res_get"):
    prove(S(n), "shim_" + n[7:] + "_guard", "clock ids 0..3 are accepted and all others rejected", lambda t: ev(cond(t, "clock >"), {"clock": u(clk)}) == ULE(clk, 3), ("clock > 3u32", "clock > 4u32"))
prove(S("__wasi_clock_res_get"), "shim_clock_resolution", "wall resolution is 1 ms and monotonic resolution is 100 us", lambda t: bv(ev(args(t, "wasmWriteI64")[1], {"clock": u(clk)}), 64) != If(clk == 0, BitVecVal(10**6, 64), BitVecVal(10**5, 64)), ("1000000i64", "100000i64"))
G = S("__wasi_random_get")
rn = lambda t: ev(rhs(t, "n"), {"left": u(left)}).b
prove(G, "shim_random_quota", "each request is nonempty, within getRandomValues' 65536 byte quota and within the buffer", lambda t: And(left != 0, Or(UGT(rn(t), 65536), UGT(rn(t), left), rn(t) == 0)), ("{ 65536u32 }", "{ 65537u32 }"))
def b(t):
    e = {"left": u(left), "n": u(rn(t))}; return ptr + ev(after(t, r"ptr \+= "), e).b + (left - ev(after(t, r"left -= "), e).b) != ptr + left
prove(G, "shim_random_end_invariant", "ptr + left is invariant, so the fill ends exactly at the buffer end", b, ("ptr += n", "ptr += left"))
def b(t):
    e = {"rc": s(rc)}; r = ev(re.search(r"return (UInt32\(0i32 . rc\))", t)[1], e).b; return And(ev(cond(t, "rc <"), e), Or(r + rc != 0, r == 0))
prove(G, "shim_random_errno", "a negative host result becomes its positive errno, never success", b, ("0i32 - rc", "0i32 + rc"))
for a in ("args", "environ"):
    A, B = S(f"__wasi_{a}_sizes_get"), S(f"__wasi_{a}_get"); e = {"len": s(ln), "ptr": u(ptr), "i": u(i), "pointers": u(left)}
    prove(A, f"shim_{a}_size_agrees", f"{a}_sizes_get counts exactly the bytes {a}_get advances per string", lambda t, B=B, e=e: And(ln >= 0, ev(after(t, r"size \+= "), e).b != ev(after(B.t, r"ptr \+= "), e).b), ("UInt32(len) + 1u32", "UInt32(len)"))
    prove(B, f"shim_{a}_nul_slot", "the NUL is the last byte of the string slot", lambda t, e=e: And(ln >= 0, ev(args(t, "wasmWriteU8")[0], e).b + 1 != ptr + ev(after(t, r"ptr \+= "), e).b), ("ptr + UInt32(len)", "ptr + UInt32(len) + 1u32"))
    prove(B, f"shim_{a}_pointer_stride", "pointer slots have the wasm32 size of char*", lambda t, e=e: ev(args(t, "wasmWriteU32")[0], e).b != left + (i << 2), ("i * 4u32", "i * 8u32"))
D = S("jsPollDelay"); sub = BitVec("sub", 32); to, now = BitVecs("timeout now", 64)
def b(t): return Or([bv(ev(args(t, f)[0], {"sub": u(sub)})) != sub + 16 + o for f, o in (("wasmReadU32", 0), ("wasmReadI64", 8), ("wasmReadU16", 24))])
prove(D, "poll_clock_field_offsets", "clock id, timeout and flags are read at subscription_clock offsets 0, 8 and 24 past the 16 byte tag", b, ("sub + 40u32", "sub + 32u32"))
prove(D, "poll_delay_saturates", "an absolute deadline yields max(timeout - now, 0) without underflow", lambda t: ev(after(t, r"return (?=if \(timeout)"), {"timeout": u(to), "now": u(now)}).b != If(UGT(to, now), to - now, BitVecVal(0, 64)), ("timeout > now", "timeout != now"))
fl = BitVec("flags", 16)
prove(D, "poll_abstime_flag", "bit 0 alone selects an absolute deadline", lambda t: ev(cond(t, "wasmReadU16"), {"wasmReadU16": lambda *_: u(fl), "sub": u(sub)}) != (Extract(0, 0, fl) == 0), ("1u16) ==", "2u16) =="))
PO = S("__wasi_poll_oneoff"); e = {"subs": u(sub), "i": u(i)}
prove(PO, "poll_subscription_stride", "both passes walk the same 48 byte subscriptions", lambda t: Or(ev(rhs(t, "sub", 0), {"subs": u(sub), "i": u(i)}).b != sub + i * 48, ev(rhs(t, "sub", 1), {"subs": u(sub), "i": u(i)}).b != sub + i * 48), ("subs + i * 48u32", "subs + i * 40u32"))
r0, r1 = BitVecs("remaining0 remaining1", 64)
def b(t):
    d = ev(after(t, r"var delay = "))
    for r in (r0, r1): d = ite(ev(cond(t, "remaining <") if "remaining < delay" in t else cond(t, "remaining >"), {"remaining": u(r), "delay": d}), u(r), d)
    return And(UGT(r0, d.b), UGT(r1, d.b))
prove(PO, "poll_min_selects_one", "the minimum delay makes at least one of two clocks ready", b, ("0xFFFFFFFFFFFFFFFFu64", "0x0u64"), (r0 != 0, r1 != 0))
ns = Int("ns"); SL = S("jsSleepNs")
ms = lambda t: ev(re.search(r"Int64\(\(ns[^\n]*?/ \d+u64 \+ \d+u64\)", t)[0], {"ns": ns, "$int": 1})
prove(SL, "sleep_rounds_up", "a sleep never ends before the requested nanoseconds nor a full millisecond late", lambda t: Or(ms(t) * 10**6 < ns, (ms(t) - 1) * 10**6 >= ns), ("+ 1u64", "+ 0u64"), (ns >= 1, ns < 2**64))
prove(SL, "sleep_ms_fits_i64", "the millisecond count of any u64 ns value is a positive i64", lambda t: Or(ms(t) <= 0, ms(t) >= 2**63), ("/ 1000000u64", "/ 1u64"), (ns >= 1, ns < 2**64))
X = S("jsTransfer"); n_, tot = BitVecs("n total", 32); xe = {"n": s(n_), "total": u(tot), "left": u(left), "iovs": u(ptr), "i": u(i), "reading": Bool("reading")}
prove(X, "transfer_partial_success", "an errno is reported only while no bytes were transferred", lambda t: ev(cond(t, "total "), xe) != And(n_ < 0, tot == 0), ("total == 0u32", "total != 0u32"))
prove(X, "transfer_short_read_stops", "a short read ends the transfer while a short write continues", lambda t: And(n_ > 0, ev(cond(t, "reading &&"), xe) != And(Bool("reading"), ULT(n_, left))), ("UInt32(n) < left", "UInt32(n) <= left"))
prove(X, "transfer_iov_stride", "iovec entries are two wasm32 words", lambda t: ev(re.search(r"iovs \+ i \* \d+u32", t)[0], xe).b != ptr + (i << 3), ("i * 8u32", "i * 16u32"))
# ---- fibers ----
F = lambda n, *a: rt("wasm_eh_reactor_jspi", n, *a)
fa, sp, slab = BitVecs("fiber sp slab", 32); STK, GRD = 1 << 20, 4096
CK, LIM, CR = F("checkFiberStack", 1178), F("cjw_jspi_stack_limit"), F("cjw_fiber_create")
def ck(t):
    e = {"fiberAddr": u(fa), "sp": u(sp), "workerGet": lambda *_: u(fa), "canary": CONST["JSPI_CANARY"], "WORKER_ACTIVE_FIBER": 0}
    e["slabAddr"] = ev(rhs(t, "slabAddr"), e); e["stackStart"] = ev(rhs(t, "stackStart"), e); return e
dm = (UGE(slab, 1024), ULE(slab, 0xFFE00000), slab & 15 == 0, fa == slab + GRD + STK)
prove(CK, "fiber_sp_bounds", "accepted stack pointers lie inside the 1 MiB fiber stack and are 16-byte aligned", lambda t: And(Not(ev(cond(t, "stackStart"), ck(t))), Or(ULT(sp, slab + GRD), UGT(sp, fa), Extract(3, 0, sp) != 0)), ("sp > fiberAddr", "sp > fiberAddr + 64u32"), dm)
prove(CK, "fiber_sp_accepts_full_range", "every aligned pointer in the fiber stack is accepted", lambda t: And(ev(cond(t, "stackStart"), ck(t)), UGE(sp, slab + GRD), ULE(sp, fa), Extract(3, 0, sp) == 0), ("sp < stackStart", "sp <= stackStart"), dm)
prove(LIM, "fiber_limit_is_stack_start", "the stack-overflow limit equals the lowest pointer the switch check accepts", lambda t: ev(after(t, r"return (?=active)"), {"active": u(fa)}).b != ck(CK.t)["stackStart"].b, ("JSPI_STACK_BYTES", "JSPI_FIBER_OFFSET"), dm)
can = lambda t: ev(args(t, "wasmWriteU32")[0], {"slabAddr": u(slab)}).b
prove(CR, "fiber_canary_same_cell", "creation writes the canary where each switch reads it", lambda t: can(t) != ev(args(CK.t, "wasmReadU32")[0], ck(CK.t)).b, ("JSPI_GUARD_BYTES - 4u32", "JSPI_GUARD_BYTES - 8u32"), dm)
prove(CR, "fiber_canary_in_guard", "the canary word lies in the guard page, below the stack", lambda t: Or(ULT(can(t), slab), UGT(can(t) + 4, slab + GRD)), ("JSPI_GUARD_BYTES - 4u32", "JSPI_GUARD_BYTES - 0u32"), dm)
sz = BitVec("fiber_size", 32)
def b(t):
    T = ev(rhs(t, "totalBytes").replace("UInt32(unsafe { sizeOf<CjwJspiFiber>() })", "fsize"), {"fsize": u(sz)}); a = ev(rhs(t, "alignedTotal"), {"totalBytes": T}).b
    return Or(ULT(a, GRD + STK + sz), a & 15 != 0, UGE(a, GRD + STK + sz + 16))
prove(CR, "fiber_slab_size_aligned", "the slab holds guard, stack and fiber and its size is the next multiple of 16", b, ("totalBytes + 15u32", "totalBytes + 7u32"), (ULE(sz, 4096),))
prove(CR, "fiber_initial_sp_aligned", "the initial stack pointer is 16-byte aligned and equals the end of the stack", lambda t: (lambda x: Or(x & 15 != 0, x != slab + GRD + STK))(ev(rhs(t, "fiberAddr"), {"slabAddr": u(slab)}).b), ("slabAddr + JSPI_FIBER_OFFSET", "slabAddr + JSPI_STACK_BYTES"), dm)
prove(CR, "fiber_owner_after_header", "the embedded context starts after the four header words", lambda t: ev(after(t, r"f\.owner = "), {"fiberAddr": u(fa)}).b != fa + 4 * 4, ("fiberAddr + 16u32", "fiberAddr + 12u32"))
SU, RU = F("cjw_fiber_suspend"), F("cjw_fiber_resume_unwind")
fo = lambda t, n: ev(args(rhs(t, n), "wasmReadU32")[0], {"fiberAddr": u(fa)}).b
prove(SU, "fiber_header_offsets", "suspend and unwinding resume read parent and host context from the same words", lambda t: Or(fo(t, "hostSP") != fa, fo(t, "parent") != fo(RU.t, "parent"), fo(t, "host") != fo(RU.t, "host")), ("fiberAddr + 8u32", "fiberAddr + 12u32"))
par, cur, sav, hst, ctx, act = BitVecs("parent curSP savedHostSP host curCtx active", 32); sm, ue = Bools("syncMatched unwindingExc")
def ru(t):
    e = {"parent": u(par), "curSP": u(cur), "savedHostSP": u(sav), "host": u(hst), "curCtx": u(ctx), "syncMatched": sm, "unwindingExc": ue, "WORKER_ACTIVE_FIBER": 0, "workerGet": lambda *_: u(act)}
    e["sameOwner"] = ev(rhs(t, "sameOwner"), e); m = re.search(r"let inSameStack = if (\(.*?\)) \{\n(.*?)\n\} else \{\n(.*?)\n\}", t, re.S)
    e["stackStart"] = ev(rhs(m[2], "stackStart"), e)
    e["inSameStack"] = If(ev(m[1], e), ev(m[2].split("\n")[-1], e), ev(m[3], e)); e["isSyncCangjieThrow"] = ev(rhs(t, "isSyncCangjieThrow"), e); e["r"] = ev(rhs(t, "hostSP"), e).b
    return e
prove(RU, "unwind_never_lowers_sp", "the resumed host pointer is never below the pointer at the throw", lambda t: ULT(ru(t)["r"], cur), ("&& inSameStack", ""))
prove(RU, "unwind_saved_only_for_sync_throw", "the saved pointer is used only for a synchronous Cangjie throw with the same owner", lambda t: And(ru(t)["r"] != cur, Not(And(sm, ue, act == par, ctx == hst))), ("&& unwindingExc ", ""))
prove(RU, "unwind_nested_stack_bound", "a nested unwind restores a pointer within the parent fiber stack", lambda t: And(par != 0, UGE(par, STK), ru(t)["isSyncCangjieThrow"], Or(UGT(ru(t)["r"], par), ULT(ru(t)["r"], par - STK))), (" && savedHostSP <= parent", ""))
# ---- reactor ----
sta, gc, dep, own = BitVecs("state guestCalls depth owner", 32)
e = {"cjw_reactor_state": lambda: u(sta), "obs": u(sta), "g_reactorGuestCalls": u(gc), "depth": u(dep), "cjw_active_fiber": lambda: u(act), "owner": u(own)}
RD, LV, CL, FC, DI, FL = [F(n) for n in ("cjw_reactor_check_ready", "cjw_reactor_leave", "cjw_reactor_call", "cjw_reactor_fiber_call", "cjw_reactor_dispose", "cjw_reactor_fail_initialization")]
RE = dict(e)
prove(RD, "reactor_entry_requires_ready", "an export enters only in state READY(2)", lambda t: ev(cond(t, "cjw_reactor_state"), RE) == (sta == 2), ("!= REACTOR_READY", "== REACTOR_FAILED"))
prove(LV, "reactor_leave_no_underflow", "leave never decrements a zero counter", lambda t: And(Not(ev(cond(t, "g_reactorGuestCalls"), RE)), Or(gc == 0, dep == 0)), (" || depth == 0u32", ""))
prove(LV, "reactor_depth_balanced", "leave undoes exactly the activity change of entry", lambda t: ev(args(t, "cjw_restore_activity")[0], {"depth": ev(args(RD.t, "cjw_restore_activity")[0], RE)}).b != dep, ("depth - 1u32", "depth - 2u32"))
prove(LV, "reactor_guest_calls_balanced", "leave removes exactly the guest call that entry adds", lambda t: gc + ev(after(RD.t, r"g_reactorGuestCalls \+= ")).b - ev(after(t, r"g_reactorGuestCalls -= ")).b != gc, ("Calls -= 1u32", "Calls -= 2u32"))
prove(CL, "reactor_plain_call_no_fiber", "a plain export call traps while a fiber is active", lambda t: ev(cond(t, "cjw_active_fiber"), RE) == (act == 0), ("!= 0u32", "== 1u32"))
prove(FC, "reactor_fiber_call_owner", "a fiber export call proceeds only for the nonzero active fiber", lambda t: Not(ev(cond(t, "owner"), RE)) != And(own != 0, own == act), ("owner == 0u32 || ", ""))
prove(DI, "reactor_dispose_quiescent", "dispose traps while initialising or while any guest call is live", lambda t: And(Not(ev(cond(t, "REACTOR_INITIALIZING"), RE)), Or(sta == 1, gc != 0)), (" || g_reactorGuestCalls != 0u32", ""))
def cas(t):
    a = args(t.replace("ptrAtomicCas<UInt32>", "CAS"), "CAS"); return ev(a[1]).b, ev(a[2]).b
prove(FL, "reactor_fail_only_initializing", "initialisation failure moves only INITIALIZING(1) to FAILED(3)", lambda t: (lambda x: If(sta == x[0], x[1], sta) != If(sta == 1, BitVecVal(3, 32), sta))(cas(t)), ("REACTOR_FAILED", "REACTOR_UNINIT"))
prove(FL, "reactor_fail_never_ready", "a failed initialisation cannot reach a state that entry accepts", lambda t: (lambda x: And(sta == 1, Not(ev(cond(RD.t, "cjw_reactor_state"), {"cjw_reactor_state": lambda: u(If(sta == x[0], x[1], sta))}))))(cas(t)), ("REACTOR_FAILED", "REACTOR_READY"))
import rest2
