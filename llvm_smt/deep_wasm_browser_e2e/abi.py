"""Host ABI, target gating, WASI shims, and the JSPI assembly in both EH dialects."""
from engine import *
ASM = text(RT, "packages/rt_wasm/asm/wasm_js_host.cj")
EH = text(RT, "packages/rt_wasm/asm/wasm_eh_jspi.cj")
HOSTF = "wasm_js_host"; HT = text(RT, "packages/rt_wasm/wasm_js_host.cj")
VER = cj("driver/src/WasmExportVerify", "VerifyWasmJsHostImports"); HOST = js("makeCjHost")
T = {"i": 1, "l": 2, ">": 3}; W = {"i32": 1, "i64": 2, "UInt32": 1, "Int32": 1, "Int64": 2}
def table(t):
    out = {}
    for m in re.finditer(r'case ((?:"\w+"(?: \| )?)+) => "([il>]+)"', t):
        for n in re.findall(r'"(\w+)"', m[1]): out[n] = [T[c] for c in m[2]]
    return out
TABLE = table(VER.t)
def functype(t, name):
    m = re.search(r"\.functype " + name + r" \(([^)]*)\) -> \(([^)]*)\)", t); need(m, name)
    return [W[x.strip()] for x in m[1].split(",") if x.strip()] + [3] + [W[x.strip()] for x in m[2].split(",") if x.strip()]
def foreign(n):
    m = re.search(r"foreign func cjw_js_" + n + r"\(([^)]*)\): (\w+)", HT)
    return m and [W[x.split(":")[1].strip()] for x in m[1].split(",") if x.strip()] + [3, W[m[2]]]
imports = re.findall(r"\.import_name cjw_js_import_\w+, (\w+)", ASM)
need(len(imports) == 14 and len(TABLE) == 15 and set(TABLE) - set(imports) == {"print"}, ("inventory", imports, list(TABLE)))
I, O = Ints("slot target")
def differs(vs): return And(I >= 0, I < 9, Or([look(I, vs[0], 0) != look(I, v, 0) for v in vs[1:]]))
ARITY = {n: len(re.sub(r"\s", "", a).split(",")) if a.strip() else 0 for n, a in re.findall(r"(?m)^(?:function )?(\w+)\(([^)]*)\) \{", HOST.t) if n in TABLE}
for n in imports:
    line = re.search(r"\.functype cjw_js_import_" + n + r" .*", ASM)[0]
    w = re.search(r"i32|i64", line)[0]
    def b(t, n=n):
        vs = [table(VER.t)[n], functype(t, "cjw_js_import_" + n), functype(t, "cjw_js_" + n)] + ([foreign(n)] if foreign(n) else [])
        return differs(vs)
    prove(VER, "abi_sig_" + n, f"cj.{n}: verifier table, asm import, asm wrapper and Cangjie declaration have one signature", b, (line, line.replace(w, "i64" if w == "i32" else "i32", 1)), src=ASM)
WRH = cj("wasmemit/src/WasmRuntimeHelpers", "WasmRuntime.init")
for n in ("print", "panic"):
    def b(t, n=n):
        m = re.search(r'addImportFunc\("cj", "' + n + r'", \[([^\]]*)\], \[([^\]]*)\]', t); need(m, n)
        k = lambda s: [{"WASM_I32": 1, "WASM_I64": 2}[x.strip()] for x in s.split(",") if x.strip()]
        return differs([TABLE[n], k(m[1]) + [3] + k(m[2])])
    prove(WRH, "abi_emit_" + n, f"wasmemit imports cj.{n} with the signature the verifier accepts", b, (f'"{n}", [WASM_I32', f'"{n}", [WASM_I64'))
def b(t):
    ar = {n: len(a.split(",")) if a.strip() else 0 for n, a in re.findall(r"(?m)^(?:function )?(\w+)\(([^)]*)\) \{", t) if n in TABLE}
    ns = sorted(TABLE)
    return And(I >= 0, I < 15, look(I, [ar.get(n, -9) for n in ns]) != look(I, [TABLE[n].index(3) for n in ns]))
prove(HOST, "abi_js_arity", "all 15 SDK host functions take exactly the verified parameter count", b, ("random_fill(ptr, len)", "random_fill(ptr)"))
GEN = cj("sema/src/NativeFFI/WasmJS/WasmJsAdapterGenerator", "WasmJsAdapterGenerator.Generate")
AD = text(CJ, GEN.a["file"])
def toks(t):
    i = t.index("function makeCjHost("); j = bal(t, t.index(") {", t.index("}, io", i)) + 2, "{", "}")
    return re.findall(r"\w+|\S", t[i:j + 1])
def b(t):
    x, y = toks(HOST.t), toks(t); d = {k: i for i, k in enumerate(dict.fromkeys(x + y))}; n = max(len(x), len(y))
    S, Q = K(IntSort(), IntVal(-1)), []
    diff = [i for i in range(n) if x[i:i + 1] != y[i:i + 1]]
    return And(I >= 0, I < n, Or([And(I == i, IntVal(d.get((x[i:i + 1] or [None])[0], -1)) != d.get((y[i:i + 1] or [None])[0], -1)) for i in diff] or [BoolVal(False)]))
prove(GEN, "abi_adapter_host_identical", "generated adapter and SDK embed token-identical cj hosts", b, ("return -58;", "return -28;"), src=AD)
# forwarding: symbolic execution of each wrapper
def wrapper(t, n): return t[t.index(f"\ncjw_js_{n}:"):t.index("end_function", t.index(f"\ncjw_js_{n}:"))].split("\n")[3:]
for n in [x for x in imports if TABLE[x][0] != 3]:
    k = TABLE[n].index(3)
    ps = [BitVec(f"p{i}", 64) for i in range(k)]
    def b(t, n=n, k=k, ps=ps):
        st, called = [], None
        for l in wrapper(t, n):
            if l.startswith("local.get"): st.append(ps[int(l.split()[1])])
            elif ".const" in l: st.append(BitVecVal(int(l.split()[1]), 64))
            elif l.startswith("call"): need(l.split()[1] == "cjw_js_import_" + n, l); called = st[-k:]
        return Or(BoolVal(len(st) != k), *[a != p for a, p in zip(called, ps)])
    i = ASM.index("local.get 0", ASM.index(f"\ncjw_js_{n}:")); 
    prove(VER, "abi_forward_" + n, f"cjw_js_{n} passes every argument to cj.{n} unchanged and in order", b, ("local.get 0", "i32.const 0"), src=ASM, nth=ASM.count("local.get 0", 0, i))
# target gating
OS = ["js", "wasi", "wasip2", "wasip3", "linux"]
def gate(s, on=None):
    s = re.sub(r'(?:asm_)?os (==|!=) "(\w+)"', lambda m: f"os {m[1]} {OS.index(m[2].lower())}", s)
    s = re.sub(r'cjw_threads (==|!=) "on"', lambda m: f"thr {m[1]} 1", s)
    return ev(s, {"os": O, "thr": Int("threads"), "$int": 1})
def directives(t):
    out = []
    for m in re.finditer(r"@When\[(.*?)\]\nglobalAsm\(#\"(.*?)\"#", t, re.S): out += [(m[1], x) for x in re.findall(r"\.import_module (\w+), (\S+)", m[2])]
    return out
WK = text(RT, "packages/rt_wasm/asm/wasm_worker.cj"); dom_os = (O >= 0, O < 5)
def b(t):
    d = directives(t); need(len(d) == 14, len(d))
    return Or([And(I == i, gate(g) != (O == 0)) for i, (g, (_, m)) in enumerate(d) if m == "cj"])
prove(VER, "gate_cj_imports_js_only", "every cj import is linked iff the target is js, so wasi/wasip2/wasip3 get none", b, ('asm_os == "js"', 'asm_os != "wasi"'), dom_os, ASM)
SP = rt("wasm_threads", "__imported_wasi_thread_spawn")
def b(t):
    d = directives(t); need(d, "worker imports")
    return Or([And(gate(g), O == 0) if m.startswith("wasi") else And(gate(g), O != 0, BoolVal(m == "cj")) for g, (_, m) in d])
g0 = [g for g, (_, m) in directives(WK) if m.startswith("wasi")][0]
prove(SP, "gate_wasi_spawn_not_js", "the wasi thread-spawn import never reaches a js link", b, (g0, 'asm_os == "js"'), dom_os, WK)
FN = [(m[1], m[2]) for m in re.finditer(r'@When\[([^\]]*)\]\n(?:@\w+\n)*(?:public )?(?:foreign )?func (\w+)', HT)]
def b(t):
    fs = [(m[1], m[2]) for m in re.finditer(r'@When\[([^\]]*)\]\n(?:@\w+\n)*(?:public )?(?:foreign )?func (\w+)', t)]
    return Or([And(I == i, gate(g) != (O == 0)) for i, (g, _) in enumerate(fs)] + [BoolVal(len(fs) != len(re.findall(r"\bfunc \w+", t)))])
prove(rt(HOSTF, "jsTransfer"), "gate_wasi_shims_js_only", "all Cangjie wasi shims and cj declarations exist only on js", b, ('os == "JS"', 'os != "JS"'), dom_os, HT)
eg = re.findall(r"@When\[(.*?)\]", EH)
prove(rt("wasm_eh_reactor_jspi", "cjw_call_catching"), "gate_eh_dialects_partition", "exactly one EH dialect is assembled per target", lambda t: (lambda g: gate(g[0]) == gate(g[1]))(re.findall(r"@When\[(.*?)\]", t)), ('!= "wasip3"', '!= "wasip2"'), dom_os, EH)
# preview1 closure
P1 = "args_get args_sizes_get environ_get environ_sizes_get clock_res_get clock_time_get fd_advise fd_allocate fd_close fd_datasync fd_fdstat_get fd_fdstat_set_flags fd_fdstat_set_rights fd_filestat_get fd_filestat_set_size fd_filestat_set_times fd_pread fd_prestat_get fd_prestat_dir_name fd_pwrite fd_read fd_readdir fd_renumber fd_seek fd_sync fd_tell fd_write path_create_directory path_filestat_get path_filestat_set_times path_link path_open path_readlink path_remove_directory path_rename path_symlink path_unlink_file poll_oneoff proc_exit sched_yield random_get sock_accept sock_recv sock_send sock_shutdown".split()
def b(t):
    have = set(re.findall(r"(?:stream|nodir|\.globl) __wasi_(\w+)", t)) | set(re.findall(r"public func __wasi_(\w+)", HT))
    return And(I >= 0, I < len(P1), look(I, [int(n in have) for n in P1]) != 1)
prove(rt(HOSTF, "__wasi_poll_oneoff"), "closure_preview1_symbols", "all 45 wasi-libc preview1 entry points resolve locally on js, leaving nothing to import", b, ("__wasi_fd_tell", "__wasi_fd_tel"), src=ASM)
SPEC = dict(fd_advise=70, fd_allocate=70, fd_close=0, fd_datasync=0, fd_fdstat_set_flags=58, fd_fdstat_set_rights=58, fd_filestat_set_size=28, fd_filestat_set_times=58, fd_pread=70, fd_pwrite=70, fd_readdir=54, fd_renumber=58, fd_seek=70, fd_sync=0, fd_tell=70, sock_accept=57, sock_recv=57, sock_send=57, sock_shutdown=57)
fd = BitVec("fd", 32); FW = rt(HOSTF, "__wasi_fd_write")
def macro(t, name):
    m = re.search(r"\.macro stream.*?\n(i32\.const \\err.*?)end_function", t, re.S); st = []
    err = int(re.search(rf'stream __wasi_{name}, ".*?", (\d+)', t)[1])
    for l in m[1].strip().split("\n"):
        o = l.split()
        if o[0] == "i32.const": st.append(BitVecVal(err if o[1] == "\\err" else int(o[1]), 32))
        elif o[0] == "local.get": st.append(fd)
        else:
            c = st.pop(); 
            if o[0] == "i32.lt_u": a = st.pop(); st.append(If(ULT(a, c), BitVecVal(1, 32), BitVecVal(0, 32)))
            elif o[0] == "i32.select": y = st.pop(); x = st.pop(); st.append(If(c != 0, x, y))
            else: raise ValueError(l)
    return st[-1]
for n, e in SPEC.items():
    old = re.search(rf'stream __wasi_{n}, ".*?", {e}\b', ASM); need(old, n)
    prove(FW, "stub_" + n, f"{n} returns errno {e} on stdio and EBADF(8) on any other fd", lambda t, n=n, e=e: macro(t, n) != If(ULT(fd, 3), BitVecVal(e, 32), BitVecVal(8, 32)), (old[0], old[0].rsplit(",", 1)[0] + ", 8"), src=ASM)
def b(t):
    m = re.search(r"\.macro nodir.*?i32\.const (\d+)\nend_function", t, re.S); return And(ULT(fd, 2**31), BitVecVal(int(m[1]), 32) != 8)
prove(FW, "stub_nodir", "all path and prestat calls fail with EBADF: js has no preopened directory", b, ("i32.const 8\nend_function\n.endm\nstream", "i32.const 0\nend_function\n.endm\nstream"), src=ASM)
# proc_exit latch
def b(t):
    s = [q for q in t[t.index("\n__wasi_proc_exit:"):t.index("end_function", t.index("\n__wasi_proc_exit:"))].split("\n")[3:] if q]
    f, c, a = BitVecs("latched old_code new_code", 32); mem = {0: f, 4: c}
    st, run, out = [], BoolVal(True), None
    for l in s:
        o = l.split()
        if o[0] == "i32.const": st.append(0 if "state" in o[1] else BitVecVal(int(o[1]), 32))
        elif o[0] == "local.get": st.append(a)
        elif o[0] == "i32.load": st.append(mem[st.pop() + int(o[1])])
        elif o[0] == "i32.eqz": st.append(st.pop() == 0)
        elif o[0] == "if": run = st.pop()
        elif o[0] == "end_if": run = BoolVal(True)
        elif o[0] == "i32.store": v = st.pop(); k = st.pop() + int(o[1]); mem[k] = If(run, v, mem[k])
        elif o[0] == "call": out = st.pop()
    return Or(out != If(f == 0, a, c), mem[0] == 0)
prove(rt(HOSTF, "__wasi_poll_oneoff"), "proc_exit_first_code_wins", "a re-entrant proc_exit reports the first exit code", b, ("i32.store 4", "i32.store 0"), src=ASM)
# ---- JSPI assembly ----
RF = "wasm_eh_reactor_jspi"
def body(t, dialect, fn):
    i = -1
    for _ in range(dialect + 1): i = t.index(f"\n{fn}:\n", i + 1)
    return i, t.index("end_function", i)
def run(t, d, fn, throw):
    i, j = body(t, d, fn); ins = [l for l in t[i:j].split("\n")[2:] if l]
    sp0, fib, host, spx, ld = BitVecs("sp0 fiber host_sp sp_at_throw saved_host_sp", 32)
    L = {k: BitVec(f"arg{k}", 32) for k in range(3)}; np = {"cjw_call_catching": 2, "cjw_jspi_entry": 2}.get(fn, 3)
    for k in range(np, 6): L[k] = BitVecVal(0, 32)
    S = dict(sp=sp0, calls=[], end="normal", ret=None); st = []; k = 0; intry = False; trapped = False
    while k < len(ins):
        l = ins[k]; o = l.split(); k += 1
        if o[0] == ".functype" or o[0] == ".local" or o[0] in ("block", "end_block", "end_try"): continue
        if o[0] in ("try", "try_table"): intry = True; ref = "catch_all_ref" in l
        elif o[0] == "end_try_table": intry = False
        elif o[0] == "catch_all": k = ins.index("end_try", k)
        elif o[0] == "local.get": st.append(L[int(o[1])])
        elif o[0] in ("local.set", "local.tee"): L[int(o[1])] = st[-1]; (o[0] == "local.set") and st.pop()
        elif o[0] == "global.get": st.append(S["sp"])
        elif o[0] == "global.set": S["sp"] = st.pop()
        elif o[0] == "i32.const": st.append(BitVecVal(int(o[1]), 32))
        elif o[0] == "i32.load": st.pop(); st.append(ld if o[1] == "0" else BitVec("wrong_field", 32))
        elif o[0] == "call":
            a = {"cjw_fiber_create": 1, "cjw_fiber_suspend": 2, "cjw_fiber_destroy": 2, "cjw_fiber_destroy_unwind": 2, "cjw_fiber_resume": 2, "cjw_fiber_resume_unwind": 3}[o[1]]
            v = [st.pop() for _ in range(a)][::-1]; S["calls"].append((o[1], v, S["sp"]))
            if o[1].endswith("create"): st.append(fib)
            if o[1].endswith("suspend"): st.append(host)
        elif o[0] == "call_indirect":
            tb = st.pop(); a = l[l.index("(") + 1:l.index(")")].count("i32"); v = [st.pop() for _ in range(a)][::-1]
            S["calls"].append(("indirect", v + [tb], S["sp"]))
            if throw and intry and not trapped:
                trapped = True; intry = False; S["sp"] = spx; st.clear()
                if "catch_all" in ins: k = ins.index("catch_all", k) + 1
                else:
                    k = ins.index("end_block", k) + 1
                    if ref: st.append(BitVec("exn", 32))
        elif o[0] in ("rethrow", "throw_ref"): S["end"] = "throw"; break
        elif o[0] == "return": break
        else: raise ValueError(l)
    S.update(top=st[-1] if st else None, sp0=sp0, fib=fib, host=host, spx=spx, ld=ld, A=[BitVec(f"arg{q}", 32) for q in range(3)])
    return S
def same(S, i, name, vals, sp):
    if len(S["calls"]) <= i or S["calls"][i][0] != name: return BoolVal(True)
    _, v, s = S["calls"][i]; return Or([x != y for x, y in zip(v, vals)] + [s != sp])
def spec(fn, thr, S):
    a = S["A"]; E = BoolVal(S["end"] != ("throw" if thr else "normal")); z = BitVecVal(int(thr), 32)
    if fn == "cjw_call_catching": return Or(BoolVal(S["end"] != "normal"), S["top"] != 1 - z, S["sp"] != S["sp0"], same(S, 0, "indirect", [a[1], a[0]], S["sp0"]))
    if fn == "cjw_call_with_cleanup": return Or(E, S["sp"] != S["sp0"], same(S, 1, "indirect", [a[1], z, a[2]], S["sp0"]), BoolVal(len(S["calls"]) != 2))
    if fn == "cjw_jspi_entry": return Or(E, S["sp"] != S["ld"], same(S, 0, "cjw_fiber_create", [S["sp0"]], S["sp0"]), same(S, 1, "indirect", [S["fib"], a[1], a[0]], S["fib"]), same(S, 2, "cjw_fiber_destroy" + "_unwind" * thr, [S["fib"], S["spx"] if thr else S["fib"]], S["ld"]))
    return Or(E, S["sp"] != S["sp0"], same(S, 0, "cjw_fiber_suspend", [a[0], S["sp0"]], S["sp0"]), same(S, 1, "indirect", [a[2], a[1]], S["host"]), same(S, 2, "cjw_fiber_resume" + "_unwind" * thr, [a[0], S["spx"], S["host"]] if thr else [a[0], S["host"]], S["sp0"]))
MUT = {"cjw_call_catching": ("i32.const 1", "i32.const 0", "local.get 2\nglobal.set", "local.get 1\nglobal.set"),
       "cjw_call_with_cleanup": ("i32.const 0", "i32.const 1", "i32.const 1", "i32.const 0"),
       "cjw_jspi_entry": ("call cjw_fiber_destroy\n", "call cjw_fiber_destroy_unwind\n", "call cjw_fiber_destroy_unwind", "call cjw_fiber_destroy"),
       "cjw_fiber_import": ("local.get 3\nglobal.set __stack_pointer\ncall cjw_fiber_resume\n", "local.get 4\nglobal.set __stack_pointer\ncall cjw_fiber_resume\n", "local.get 3\nglobal.set __stack_pointer\ncall cjw_fiber_resume_unwind", "local.get 4\nglobal.set __stack_pointer\ncall cjw_fiber_resume_unwind")}
for fn, m in MUT.items():
    for d, dn in enumerate(("legacy", "exnref")):
        for thr in (False, True):
            old, new = m[2:] if thr else m[:2]; i, j = body(EH, d, fn)
            n = EH.count(old, 0, EH.index(old, i))
            prove(rt(RF, fn), f"jspi_{fn[4:]}_{dn}_{'throw' if thr else 'normal'}", f"{fn} ({dn} EH, {'throwing' if thr else 'returning'} callee) restores the stack pointer and runs the matching epilogue once", lambda t, d=d, fn=fn, thr=thr: spec(fn, thr, run(t, d, fn, thr)), (old, new), src=EH, nth=n)
