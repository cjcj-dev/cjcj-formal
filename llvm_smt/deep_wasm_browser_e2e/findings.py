"""Reachability witnesses for defects in the current source. SAT means the defect is present."""
from engine import *
from abi import VER, GEN, AD, imports, TABLE
from rest3 import MJS, CI, PF, LD, FT, k2f, ex, dy, fr
seen = {}
def finding(sym, key, claim, build, *dom):
    try:
        verify({"model": key, **sym.a}); s = Solver(); s.set("timeout", 5000); s.add(*dom); s.add(build(sym.t)); r = s.check()
        need(r == sat, f"defect no longer reproduces: {r}"); m = s.model()
        seen[key] = ", ".join(sorted(f"{d}={m[d]}" for d in m.decls()))
        print(f"[FINDING] {key}: z3 SAT ({claim}; {seen[key]}) {sym.a['file']}:{sym.a['line']}")
    except Exception as e: failures.append(key); print(f"[FAIL] {key}: {type(e).__name__}: {str(e)[:300]}")
u = lambda b: V(b); I = Int("slot")
ms = BitVec("ms", 64)
def b(t):
    need("setTimeout(resolve, Number(ms), 0)" in AD, "sleep adapter changed")
    d = Extract(31, 0, ms); return And(ms > 0, If(d < 0, BitVecVal(0, 64), ZeroExt(32, d)) < ms)  # WebIDL long, then max(0, t)
finding(GEN, "f1_jspi_sleep_truncation", "a browser timer delay is an int32, so the sleep ends early", b)
D, P = rt("wasm_js_host", "jsPollDelay"), rt("wasm_js_host", "__wasi_poll_oneoff")
T, n1, n2 = BitVecs("deadline wall_first wall_second", 64)
def b(t):
    need(t.count("jsPollDelay(sub)") == 2, "poll passes changed")
    d = lambda n: ev(after(D.t, r"return (?=if \(timeout)"), {"timeout": u(T), "now": u(n)}); e = {"tag": V(BitVecVal(0, 8)), "sub": 0, "jsPollDelay": lambda *_: d(n2), "delay": d(n1)}
    return And(n1 == 1800000000 * 10**9, T == n1 + 10**9, ULT(n2, n1), UGT(n2, n1 - 10**9), Not(ev(cond(t, "jsPollDelay(sub)"), e)))
finding(P, "f2_poll_zero_events", "the wall clock steps back between the passes, no event is selected, success is returned", b)
HS = rt("wasm_eh_reactor_jspi", "hostSleep", 197); rc = BitVec("host_rc", 32)
def b(t): need("let _ = jsSleepNs(" in t, "result now used"); need("return -58;" in js("makeCjHost").t, "host"); return And(rc == BitVecVal(-58, 32), rc < 0)
finding(HS, "f3_sleep_error_dropped", "ENOTSUP(58) from cj.sleep_ms is discarded and the thread does not sleep", b)
keys = [k for k, _ in FT]
finding(PF, "f4_threads_flag_dropped", f"an SDK flag has no native request field, slots {keys}", lambda t: And(I >= 0, I < len(keys), look(I, [int(k in k2f(t)) for k in keys]) == 0))
RQ = cj("browser/src/BrowserCompiler", "parseCompileRequest"); c = BitVec("first_byte", 8)
def b(t):
    q = cond(t, "c.peek() != b'{'"); need(t[t.index(q) + len(q):].startswith(" { return req }"), "handled now"); return And(ev(q, {"c.peek": lambda: u(c)}), UGT(c, 32))
finding(RQ, "f5_non_object_request", "a request that does not start with '{' returns with no parse error", b)
rk = ["args", "jsAssets", "abi", "files", "optLevel"]
finding(RQ, "f6_request_keys_ignored", f"request keys the native parser skips, slots {rk}", lambda t: And(I >= 0, I < 5, look(I, [int(f'key == "{k}"' in t) for k in rk]) == 0))
lv, md = Ints("level mode")
finding(CI, "f7_unknown_option_defaults", "an unlisted level selects -O0 and an unlisted output type selects exe", lambda t: (need('case _ => "-O0"' in t and 'else { "exe" }' in t, "rejected now"), And(lv >= 6, md >= 3))[1])
mod = Int("module"); mods = ["wasi_snapshot_preview1", "wasi_unstable", "wasi", "cj", "env"]
def b(t):
    e = {"moduleName": mod}; f = lambda q: ev(re.sub(r'"(\w+)"', lambda m: str(mods.index(m[1])), q), e)
    return And(mod >= 0, mod < 3, Not(f(cond(t, '"wasi_snapshot_preview1"'))), f(cond(t, '"cj"')))
finding(VER, "f8_other_wasi_namespaces", f"a wasi import module other than preview1 is accepted, modules {mods}", b)
finding(LD, "f9_staticlib_start", "a staticlib request still exports _start", lambda t: And(md == 2, ex(t)["_start"], dy == (md == 1), Not(fr)))
JE = cj("browser/src/BrowserCompiler", "jsonEscape"); x, y = BitVecs("char_a char_b", 32)
def b(t):
    q = cond(t, "UInt32(r)").replace("UInt32(r)", "x"); need(t[t.index("UInt32(r) <"):].split("append(")[1].startswith('" ")'), "escaped now")
    return And(ev(q, {"x": u(x)}), ev(q, {"x": u(y)}), x != y, *[z != k for z in (x, y) for k in (9, 10, 13)])
finding(JE, "f10_control_chars_collapse", "two different control characters both become a space", b)
