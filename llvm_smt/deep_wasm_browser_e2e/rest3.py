"""Browser compiler protocol: JSON, flags, artifact reset, and link arguments."""
from engine import *
I = Int("slot"); u = lambda b: V(b)
BC = lambda n: cj("browser/src/BrowserCompiler", n); HX, UE, U8 = BC("readHex4"), BC("readUnicodeEscape"), BC("appendUtf8"); hh = BitVec("h", 8)
def b(t):
    x = t[t.index("let d: UInt32 = ") + 16:t.index("else { return None }")] + "else { 99u32 }"
    d = ev(x, {"h": u(hh)}).b; z = ZeroExt(24, hh)
    return d != If(And(z >= 48, z <= 57), z - 48, If(And(z >= 97, z <= 102), z - 87, If(And(z >= 65, z <= 70), z - 55, BitVecVal(99, 32))))
prove(HX, "json_hex_digit", "each hex digit decodes to its value and every other byte is rejected", b, ("b'a' + 10u8", "b'a' + 11u8"))
un, lo, cp = BitVecs("unit low cp", 32)
def ue(t):
    e = {"unit": u(un), "low": u(lo)}
    return And(Not(ev(cond(t, "unit < "), e)), Not(ev(cond(t, "unit > 0xDBFF").split(" || pos")[0] + ")", e)), Not(ev(cond(t, "low <"), e))), ev(after(t, r"return Some(?=\(0x10000)"), e).b
prove(UE, "json_surrogate_range", "a surrogate pair decodes to a supplementary code point", lambda t: And(ue(t)[0], Or(ULT(ue(t)[1], 0x10000), UGT(ue(t)[1], 0x10FFFF))), ("low > 0xDFFFu32", "low > 0xFFFFu32"))
prove(UE, "json_surrogate_bits", "the pair's ten high and ten low bits are preserved", lambda t: And(ue(t)[0], ue(t)[1] - 0x10000 != ((un & 0x3FF) << 10) | (lo & 0x3FF)), ("<< 10", "<< 9"))
prove(UE, "json_bmp_not_surrogate", "a single escape never yields a lone surrogate", lambda t: And(ev(cond(t, "unit < "), {"unit": u(un)}), UGE(un, 0xD800), ULE(un, 0xDFFF)), ("unit > 0xDFFFu32", "unit > 0xDBFFu32"))
def spec8():
    f = lambda sh, o: Extract(7, 0, o | (LShR(cp, sh) & 63)); H = lambda sh, o: Extract(7, 0, o | LShR(cp, sh)); z = lambda n: BitVecVal(0, n)
    return If(ULT(cp, 0x80), Concat(z(24), H(0, 0)), If(ULT(cp, 0x800), Concat(z(16), H(6, 0xC0), f(0, 0x80)), If(ULT(cp, 0x10000), Concat(z(8), H(12, 0xE0), f(6, 0x80), f(0, 0x80)), Concat(H(18, 0xF0), f(12, 0x80), f(6, 0x80), f(0, 0x80)))))
def b(t):
    acc = BitVecVal(0, 32); e = {"cp": u(cp)}; first = ev(cond(t, "cp < "), e)
    for n, m in enumerate(re.finditer(r"out\.add\((.*)\)\n", t)):
        g = [ev(c, e) if p else Not(ev(c, e)) for c, p in guards(t, m[0])] if t.count(m[0]) == 1 else None
        need(g is not None, "duplicate add"); g += [Not(first)] if n else []
        acc = If(And(g + [BoolVal(True)]), (acc << 8) | ZeroExt(24, ev(m[1], e).b), acc)
    return acc != spec8()
for nm, mu, d in (("ascii", ("cp < 0x80u32", "cp < 0x7Fu32"), ULT(cp, 0x80)), ("two", ("0xC0u32", "0xE0u32"), And(UGE(cp, 0x80), ULT(cp, 0x800))), ("three", ("0xE0u32 | (cp >> 12)", "0xE0u32 | (cp >> 11)"), And(UGE(cp, 0x800), ULT(cp, 0x10000))), ("four", ("0xF0u32", "0xE0u32"), And(UGE(cp, 0x10000), ULE(cp, 0x10FFFF)))):
    prove(U8, "json_utf8_" + nm, f"code points of the {nm}-byte class get their exact UTF-8 encoding", b, mu, (d,))
prove(BC("jsonEscape"), "json_no_raw_control", "no control character reaches the response unescaped", lambda t: And(ULT(cp, 32), Not(ev(cond(t, "UInt32(r)").replace("UInt32(r)", "cp"), {"cp": u(cp)}))), ("< 0x20u32", "< 0x1Fu32"))
CI, PF = BC("browserCompileImpl"), BC("parseRequestFlags"); MJS = raw(CJ, js("resolveFlags").a["file"])
FT = [(m[1], m[2]) for m in re.finditer(r"key: '(\w+)', cli: '([^']+)'", MJS)]
def differ(xs, ys): d = {v: q for q, v in enumerate(dict.fromkeys(xs + ys))}; return And(I >= 0, I < len(xs), look(I, [d[v] for v in xs]) != look(I, [d[v] for v in ys], -2))
six = [f for f in FT if f[0] != "threads"]; need(len(six) == 6, FT)
k2f = lambda t: dict(re.findall(r'key == "(\w+)"\) \{ req\.(\w+) =', t)); f2c = lambda t: dict(re.findall(r'if \(req\.(\w+)\) \{ argv\.add\("([^"]+)"\)', t))
prove(CI, "browser_flag_argv", "the six non-thread SDK flags reach argv with the option the SDK table names", lambda t: differ([c for _, c in six], [f2c(t).get(k2f(PF.t).get(q), "?") for q, _ in six]), ('"--wasm-fp16"', '"--wasm-jspi"'))
prove(PF, "browser_flag_parse", "each SDK flag key sets its own request field", lambda t: differ([c for _, c in six], [f2c(CI.t).get(k2f(t).get(q), "?") for q, _ in six]), ('"tailCall"', '"tailcall"'))
OL = ["O0", "O1", "O2", "O3", "Os", "Oz"]; need(all(re.search(r"\b" + o + r"\b", MJS) for o in OL), "SDK levels")
om = lambda t: {q: m[2] for m in re.finditer(r'case (.*?) => "(-O\w)"', t[t.index("let optArg"):]) for q in re.findall(r'"([^"]+)"', m[1])}
prove(CI, "browser_opt_levels", "every SDK optimisation level selects the same native -O option", lambda t: differ(["-" + o for o in OL], [om(t).get(o, "-O0") for o in OL]), ('=> "-Oz"', '=> "-Os"'))
def b(t):
    ps = [t.index(v + " = ") for v in ("lastWasmArtifact", "lastMjsArtifact", "lastLlArtifact")]; return And(I >= 0, I < 3, look(I, ps) > t.index("parseCompileRequest("))
rs, rq = "lastLlArtifact = Array<UInt8>()\n", "let req = parseCompileRequest(requestJson)\n"
prove(CI, "browser_reset_before_parse", "all three previous artifacts are cleared before a request can fail", b, (rs + rq, rq + rs))
fin = ["DestroyASTResources()", "OverrideFunctionResolver.ClearCache()", "OptRemarks.Reset()", "TimeTrace.Reset()"]
def b(t): z = t.rindex("finally {"); q = t[z:bal(t, t.index("{", z), "{", "}")]; return And(I >= 0, I < 4, look(I, [q.count(f) for f in fin]) != 1)
prove(CI, "browser_reentrancy_reset", "the finally block resets every process-global compiler cache once", b, ("TimeTrace.Reset()", "TimeTrace.Stop()"))
LD = BC("buildWasmJsLdArgs"); GL = cj("driver/src/Wasm_CJNATIVE", "GenerateLinking"); dy, fr = Bools("dylib freestanding")
def ex(t):
    r = {}
    for m in re.finditer(r'args\.add\("--export=(\w+)"\)', t):
        r[m[1]] = And([(lambda v: v if p else Not(v))(ev(c.replace('outModeArg == "dylib"', "dy").replace("options.freestanding", "fr"), {"dy": dy, "fr": fr, "record.futureResults.isEmpty": lambda: Bool("no_futures")})) for c, p in guards(t, m[0])] + [BoolVal(True)])
    return r
prove(LD, "browser_entry_export", "a module exports exactly one of _initialize and _start, selected by dylib", lambda t: Or(ex(t)["_initialize"] != dy, ex(t)["_start"] != Not(dy)), ('(outModeArg == "dylib")', '(!(outModeArg == "dylib"))'))
prove(LD, "browser_runtime_init_exports", "runtime initialisers and the allocator are exported exactly for non-freestanding modules", lambda t: Or([ex(t)[q] != Not(fr) for q in ("CJ_MRT_CjRuntimeInit", "CJ_MRT_PreInitializePackage", "malloc", "free")]), ("!options.freestanding", "options.freestanding"))
stk = lambda t: int(re.search(r"stack-size=(\d+)", t)[1])
prove(LD, "browser_stack_size_agrees", "browser and native links reserve the same stack, equal to one JSPI fiber stack", lambda t: And(I == stk(t), Or(I != stk(GL.t), I != simplify(CONST["JSPI_STACK_BYTES"].b).as_long())), ("stack-size=1048576", "stack-size=65536"))
