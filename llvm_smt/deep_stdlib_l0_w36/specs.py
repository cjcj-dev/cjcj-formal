"""Independent contracts for the bodied L0 symbols. Each lambda states required behaviour of one symbolic path.

row = (file, line, name, contract, mutants, configs, summary); a config is (macros, extra types/constants).
"""
import z3
from z3 import And, BitVecVal as B, If, Implies, Not, Or, SignExt, ZeroExt, Extract, Concat, ULT, ULE, UDiv
from engine import MEM, MODES, V, ext, truth

ROWS = []
ANY = (({}, {}),)
IOS = (({}, {}), ({"__ios__": 1}, {}))
LE = ({"BYTE_ORDER": 1234, "LITTLE_ENDIAN": 1234, "__BYTE_ORDER__": 1234, "__ORDER_LITTLE_ENDIAN__": 1234, "__ORDER_BIG_ENDIAN__": 4321}, {"order": "little"})
BE = ({"BYTE_ORDER": 4321, "LITTLE_ENDIAN": 1234, "__BYTE_ORDER__": 4321, "__ORDER_LITTLE_ENDIAN__": 1234, "__ORDER_BIG_ENDIAN__": 4321}, {"order": "big"})
WASI = (({"__wasi__": 1}, {}), ({}, {}))


def K(file, line, name, contract, mutants, summary, configs=ANY):
    ROWS.append((file, line, name, contract, mutants, configs, summary))


class P:
    """One finished path."""

    def __init__(self, x, s, defs, params):
        self.x, self.s, self.defs, self.eff, self.ret, self.params = x, s, defs, s.eff, s.ret, params
        self.safe = And(*s.deref) if s.deref else z3.BoolVal(True)

    @property
    def r(self):
        return self.ret.t

    def t(self, r):
        return truth(self.ret) if r else Not(truth(self.ret))

    def v(self, name, w=None):
        v = self.x.read(self.s, name)
        return ext(v, w) if w else v.t

    def a(self, name, w=None):  # value at entry
        v = self.x.vars[name]
        return ext(v, w) if w else v.t

    def c(self, name):
        return self.x.consts[name]

    def calls(self, *names):
        return [e for e in self.eff if e[0] in names]

    def seq(self, *names):
        return z3.BoolVal([e[0] for e in self.eff] == list(names))

    def fwd(self, i, fn, *args):
        """Effect i is fn(args...); each argument equal after conversion to the wider operand."""
        if len(self.eff) <= i or self.eff[i][0] != fn or len(self.eff[i][1]) != len(args):
            return z3.BoolVal(False)
        return And(*[eq(g, w) for g, w in zip(self.eff[i][1], args)])

    def e(self, name):
        return self.x.sym(name, None)

    def res(self, i=-1):
        return self.eff[i][2]

    def is_(self, v):
        return eq(self.ret, v)


def eq(g, w):
    if isinstance(w, int):
        w = V(B(w, 64))
    if not isinstance(w, V):
        w = V(w)
    n = max(z3.is_bv(x.t) and x.t.size() or 1 for x in (g, w))
    return ext(g, n) == ext(w, n)


def frame(p):
    cs = [z3.BoolVal(not p.eff and p.ret is None)]
    for k, v in p.s.env.items():
        if isinstance(v, V):
            cs.append(v.t == p.x.sym(k, (v.t.size(), v.s)).t if z3.is_bv(v.t) else z3.BoolVal(True))
    return And(*cs)


def empty(file, line, name):
    K(file, line, name, frame, [("{", "{ g_frame = g_frame + 1;")], "no-op frame: no call, write or result")


def table(v, rows, default):
    out = default
    for k, r in reversed(rows):
        out = If(v == k, r, out)
    return out


A = "ast/native/ast_api.cpp"
empty(A, 90, "PrepareHostCleanerOwner")
K(A, 93, "GetMacroHostCallbacks", lambda p: And(p.seq("PrepareHostCleanerOwner", "g_macroHostCallbacks.load"), p.fwd(1, "g_macroHostCallbacks.load", 2), p.is_(p.res())),
  [("memory_order_acquire", "memory_order_relaxed")], "owner prepared first, table loaded with acquire order")


def parse_receiver(p):
    f = p.eff[-1]
    got = f[1][0].t
    host, own = p.eff[0][2].t, [e[2].t for e in p.calls("dladdr")]
    elf = Implies(got != 0, And(z3.BoolVal(len(own) == 2), *[t != 0 for t in own], p.v("here.dli_fbase") == p.v("parser.dli_fbase"))) if "__ELF__" in p.defs else True
    return And(z3.BoolVal(f[0] == "CJ_ParseDeclCommon"), Implies(host != 0, got == 0), Or(got == 0, got == p.a("fptr")), elf,
               eq(f[1][1], p.x.vars["tokensBytes"]), eq(f[1][3], p.x.vars["tokenCounter"]), p.is_(f[2]))


K(A, 552, "CJ_AST_ParseReceiverDecl", parse_receiver, [("fptr = nullptr;", ";"), ("here.dli_fbase != parser", "here.dli_fbase == parser")],
  "foreign parser context never reaches this parser", (({}, {}), ({"__ELF__": 1}, {})))

C = "core/native/"


def simd(p):
    old, sup = p.a("static simdSUPPORT"), p.calls("__builtin_cpu_supports")
    if "__x86_64__" in p.defs:
        fresh = truth(p.ret) == And(z3.BoolVal(len(sup) == 2), *[e[2].t != 0 for e in sup])
    else:
        fresh = p.t(1 if {"__aarch64__", "__wasm_simd128__"} & set(p.defs) else 0)
    return And(Implies(old >= 0, And(truth(p.ret) == (old > 0), z3.BoolVal(not p.eff))), Implies(old < 0, And(fresh, p.v("simdSUPPORT") >= 0)))


K(C + "SIMD_support.c", 14, "CJ_CORE_CanUseSIMD", simd, [("simdSUPPORT > 0", "simdSUPPORT >= 0"), ("&&", "||")], "cached probe equals AVX and AVX2",
  (({"__linux__": 1, "__x86_64__": 1}, {}), ({"__linux__": 1, "__aarch64__": 1}, {}), ({"__linux__": 1}, {}), ({"__wasm_simd128__": 1}, {}), ({}, {})))
K(C + "atexit.c", 38, "CJ_CORE_Abort", lambda p: p.seq("abort"), [("abort();", ";")], "abort reached on every path")
empty(C + "console_read.c", 229, "CJ_CONSOLE_ClearstdInerr")
for _l, _w in ((88, 64), (97, 32), (106, 16)):
    K(C + "endian.c", _l, f"CJ_Bswap{_w}", lambda p, w=_w: And(*[Extract(8 * i + 7, 8 * i, p.r) == (Extract(w - 8 * i - 1, w - 8 * i - 8, p.a("n")) if p.defs["BYTE_ORDER"] == 1234
      else Extract(8 * i + 7, 8 * i, p.a("n"))) for i in range(w // 8)]), [(f"bswap_{_w}(n)", f"bswap_{_w}(n ^ 1)"), ("return n;", "return n + 1;")], "bytes reversed on LE, kept on BE", (LE, BE))
K(C + "math.c", 102, "CJ_CORE_Float64ToHash", lambda p: p.r == p.a("x"), [("&x;", "&x + 1;")], "hash is the IEEE bit image")
K(C + "math.c", 107, "CJ_CORE_Float32ToHash", lambda p: p.r == SignExt(32, p.a("x")), [("(int32_t*)", "(uint32_t*)")], "hash is the sign-extended bit image")


def printer(stream, handle):
    def f(p):
        win, i = "WIN32" in p.defs, 2 if "WIN32" in p.defs else 0
        out = ("str", "len", "newLine")
        args = [p.x.vars[n] for n in out]
        con = [p.fwd(i, "PrintUtf8", p.e(stream), *args)]
        if win:
            char = p.eff[1][2].t == 2
            con = [p.fwd(0, "GetStdHandle", V(B(handle, 32), 0)), p.fwd(1, "GetFileType", p.eff[0][2]),
                   Implies(char, p.fwd(i, "ConsoleWriteW", p.eff[0][2], *args)), Implies(Not(char), con[0])]
        fl = p.calls("fflush")
        return And(*con, p.is_(p.eff[i][2]), p.a("flush") == z3.BoolVal(len(fl) == 1), z3.BoolVal(len(p.eff) == i + 1 + len(fl)), *[eq(e[1][0], p.e(stream)) for e in fl])
    return f


WIN = (({}, {}), ({"WIN32": 1}, {}))
K(C + "print.c", 80, "CJ_CORE_PrintUTF8", printer("stdout", 0xFFFFFFF5), [("if (flush)", "if (!flush)"), ("== FILE_TYPE_CHAR", "!= FILE_TYPE_CHAR")], "one stdout write, flush iff asked", WIN)
K(C + "print.c", 101, "CJ_CORE_ErrorPrintUTF8", printer("stderr", 0xFFFFFFF4), [("fflush(stderr)", "fflush(stdout)"), ("STD_ERROR_HANDLE", "STD_OUTPUT_HANDLE")], "one stderr write, flush iff asked", WIN)
K(C + "print.c", 190, "CJ_CORE_PrintOomHint", lambda p: And(p.seq("strlen", "fwrite"), p.fwd(1, "fwrite", p.eff[0][1][0], 1, p.eff[0][2], p.e("stderr"))),
  [("sizeof(uint8_t)", "sizeof(uint16_t)")], "fwrite covers exactly strlen bytes, no allocation")


def be_bytes(n):
    return lambda p: p.r == Concat([z3.Select(MEM, p.a("data") + i) for i in range(n)])


K(C + "wyhash.c", 14, "Read4", be_bytes(4), [("__builtin_bswap32", ""), ("<< 16", "<< 8")], "big-endian load in all three arms", (LE, BE, ({}, {})))
K(C + "wyhash.c", 30, "Read8", be_bytes(8), [("__builtin_bswap64", ""), ("data + 4", "data + 5")], "big-endian load in all three arms", (LE, BE, ({}, {"inline": ("Read4",)})))


def mix(p, part=None):
    a, b = p.a("a"), p.a("b")
    if "__SIZEOF_INT128__" in p.defs:
        full = ZeroExt(64, a) * ZeroExt(64, b)
        return p.r == Extract(63, 0, full) ^ Extract(127, 64, full)
    m = z3.Function("mul64", *[z3.BitVecSort(64)] * 3)
    lo, hi = (lambda x: ZeroExt(32, Extract(31, 0, x))), (lambda x: z3.LShR(x, 32))
    ll, hl, lh, hh = m(lo(a), lo(b)), m(hi(a), lo(b)), m(lo(a), hi(b)), m(hi(a), hi(b))
    lim = B((2**32 - 1) ** 2, 64)
    full = ZeroExt(64, ll) + ((ZeroExt(64, hl) + ZeroExt(64, lh)) << 32) + (ZeroExt(64, hh) << 64)
    goals = [p.v("low") == Extract(63, 0, full), p.v("high") == Extract(127, 64, full), p.r == p.v("low") ^ p.v("high")]
    return Implies(And(*[ULE(x, lim) for x in (ll, hl, lh, hh)]), And(*goals) if part is None else goals[part])


K(C + "wyhash.c", 45, "Mix", mix, [("product >> 64", "product >> 63"), ("carry += low < partial", "carry += partial < low")], "limb carries equal the 128-bit product fold",
  (({"__SIZEOF_INT128__": 1}, {}), ({}, {"mulUF": 1, "parts": 3})))

F = "fs/native/"


def chmod(p):
    if "__wasi__" in p.defs:
        return And(p.is_(0), z3.BoolVal(not p.eff), p.v("errno") == p.c("ENOTSUP"))
    r, fn = p.eff[0][2].t, "_chmod" if "_WIN32" in p.defs else "chmod"
    return And(p.fwd(0, fn, p.x.vars["cPath"], p.x.vars["mask"]), ext(p.ret, 32) == If(r == 0, 1, If(And(r == -1, p.v("errno") == p.c("EPERM")), B(p.c("ERRNO_EPERM"), 32), 0)))


K(F + "file_system.h", 94, "Chmod", chmod, [("res == 0", "res >= 0"), ("errno = ENOTSUP", "errno = EPERM")], "1 iff success, EPERM distinguished",
  (({}, {}), ({"__wasi__": 1}, {}), ({"_WIN32": 1, "__MINGW64__": 1}, {})))
K(F + "file_system.h", 129, "GetDefaultFsResult", lambda p: And(p.safe, p.seq("malloc"), p.is_(p.eff[0][2]),
  Implies(p.r != 0, And(p.v("result->msg") == 0, p.v("result->fd") == (0 if "_WIN32" in p.defs else -1)))), [("result == NULL", "result != NULL"), ("-1", "0")], "null-checked, fully initialised",
  (({}, {}), ({"_WIN32": 1, "__MINGW64__": 1}, {})))
U, W = F + "file_system_unix.c", F + "file_system_win.c"
K(U, 841, "CJ_FS_CreateTempDir", lambda p: And(p.fwd(0, "CreateWasiTemp", p.x.vars["path"], 1), truth(p.ret) == (p.eff[0][2].t == 0)) if "__wasi__" in p.defs
  else And(p.fwd(0, "mkdtemp", p.x.vars["path"]), truth(p.ret) == (p.eff[0][2].t != 0)), [("== 0", "!= 0"), ("!= NULL", "== NULL")], "true iff the directory was created", WASI)
K(U, 1173, "CJ_FS_FileRead", lambda p: And(p.fwd(0, "read", V(Extract(31, 0, p.a("fd"))), p.x.vars["buffer"], p.x.vars["maxLen"]), p.is_(p.res())), [("maxLen)", "maxLen + 1)")], "read never exceeds maxLen")
K(W, 129, "IsDirectory", lambda p: Implies(Or(p.eff[0][2].t == 0, p.eff[0][2].t == 1), ext(p.ret, 32) == If(p.eff[0][2].t == 0, B(-1, 32),
  If(p.v("wfad.dwFileAttributes") & 0x410 == 0x10, B(1, 32), B(0, 32)))), [("REPARSE_POINT) == 0", "REPARSE_POINT) != 0")], "directory bit set, reparse bit clear")
K(W, 414, "CJ_FS_Exists", lambda p: And(p.fwd(0, "GetFileAttr", p.x.vars["path"], p.e("&wfad")), ext(p.ret, 32) == If(p.eff[0][2].t == 0, B(1, 32), B(0, 32))), [("? 1 : 0", "? 0 : 1")], "1 iff the helper reports 0")
K(W, 1091, "GetDesiredAccess", lambda p: p.r == table(p.a("openMode"), [(0, B(0x80000000, 32)), (1, B(0x40000000, 32)), (2, B(0x40000000, 32)), (3, B(0xC0000000, 32))], B(0, 32)),
  [("GENERIC_READ | GENERIC_WRITE", "GENERIC_READ & GENERIC_WRITE")], "least access per mode, none for unknown")
R = "process/native/"
for _f, _l, _n in ((W, 1179, "CJ_FS_CloseFile"), (R + "process_ffi_win.c", 1086, "CJ_OS_CloseFile")):
    K(_f, _l, _n, lambda p: And(p.fwd(0, "CloseHandle", p.x.vars["fd"]), p.r == If(p.eff[0][2].t != 0, B(0, 64), B(-1, 64))), [("? 0 : -1", "? -1 : 0")], "0 iff CloseHandle succeeded")

K("net/native/net_wasi.c", 185, "CJ_RawAddressLenGet", lambda p: Implies(p.a("addrPtr") != 0, And(p.safe, p.r == p.v("addrPtr->addrLen"))), [("->addrLen", "->addrLen + 1")], "length read; needs a non-null pointer")
empty("net/native/net_wasi.c", 307, "freeaddrinfo")
ERR = [("EINVAL", "CJ_INVALID"), ("ENOTSUP", "CJ_UNSUPPORTED"), ("EBADF", "CJ_BAD_HANDLE"), ("EMFILE", "CJ_FD_LIMIT"), ("ETIMEDOUT", "CJ_TIMEOUT"), ("EAGAIN", "CJ_AGAIN"),
       ("EAFNOSUPPORT", "CJ_UNSUPPORTED"), ("EPROTONOSUPPORT", "CJ_UNSUPPORTED"), ("ENOPROTOOPT", "CJ_UNSUPPORTED"), ("ENFILE", "CJ_FD_LIMIT")]


def fwd_all(fn, *args):
    return lambda p: And(p.fwd(len(p.eff) - 1, fn, *[a(p) if callable(a) else p.x.vars[a] if isinstance(a, str) else a for a in args]), p.is_(p.res()))


for _f, _o in (("net/native/net_wasip2.c", (42, 65, 466, 559, 566, 600)), ("net/native/net_wasip3.c", (184, 207, 990, 1144, 1151, 1185))):
    K(_f, _o[0], "fail", lambda p: And(p.r == -1, p.v("socketError") == table(p.a("error"), [(p.c(k), B(p.c(v), 32)) for k, v in ERR], p.a("error"))),
      [("EBADF: socketError = CJ_BAD_HANDLE", "EBADF: socketError = CJ_TIMEOUT")], "-1 with the errno mapped to its stdlib code")
    K(_f, _o[1], "CJ_SOCKET_GetErrMessage", lambda p: And(p.seq("strerror", "strdup"), p.fwd(0, "strerror", V(table(p.a("error"), [(p.c(v), B(p.c(k), 32)) for k, v in ERR[:6]], p.a("error")))),
      p.fwd(1, "strdup", p.eff[0][2]), p.is_(p.res())), [("error = EMFILE", "error = ENFILE")], "inverse of fail() on canonical errno")
    K(_f, _o[3], "CJ_GetOptionInt", lambda p: And(p.fwd(0, "CJ_SockOptionGet", *[p.x.vars[n] for n in ("sock", "level", "option")], p.e("&value"), p.e("&len")),
      p.r == If(p.eff[0][2].t < 0, B(-1, 32), p.v("value"))), [("< 0", "<= 0")], "value only after success")
    K(_f, _o[4], "CJ_SetOptionInt", fwd_all("CJ_SockOptionSet", "sock", "level", "option", lambda p: p.e("&value"), 4), [("sizeof(value)", "sizeof(sock)")], "length equals the int object")
    K(_f, _o[5], "CJ_RawAddressLenGet", lambda p: And(p.safe, p.r == If(p.a("addr") == 0, B(0, 32), p.x.sym("addr->addrLen", (32, 0)).t)), [("addr ? addr->addrLen : 0", "addr->addrLen")], "null yields 0 without a load")
N2, N3 = "net/native/net_wasip2.c", "net/native/net_wasip3.c"
K(N2, 466, "CJ_MRT_SockRecvTimeout", fwd_all("CJ_MRT_SockRecvfromTimeout", "sock", "buf", "len", "flags", 0, "timeout"), [("NULL, timeout", "NULL, 0")], "arguments and deadline forwarded")
K(N3, 990, "CJ_MRT_SockRecvTimeout", lambda p: And(p.seq("deadline", "receiveUntil"), p.fwd(0, "deadline", p.x.vars["timeout"]),
  fwd_all("receiveUntil", "sock", "buf", "len", "flags", 0, lambda q: q.eff[0][2])(p)), [("deadline(timeout)", "timeout")], "relative timeout converted to a deadline")
K(N3, 995, "CJ_MRT_SockRecv", fwd_all("receiveUntil", "sock", "buf", "len", "flags", 0, V(B(2**64 - 1, 64), 0)), [("UINT64_MAX", "0")], "blocking receive has no deadline")


def or_fail(ok, value, code):
    def f(p):
        if not p.eff:
            return And(ok(p), value(p))
        return And(Not(ok(p)), p.seq("fail"), p.fwd(0, "fail", code(p) if callable(code) else p.c(code)), p.is_(p.res()))
    return f


fam = lambda p: Or(p.a("family") == 2, p.a("family") == 10)
K(N2, 78, "wasiFamily", or_fail(fam, lambda p: p.r == If(p.a("family") == 2, B(p.c("AF_INET"), 32), B(p.c("AF_INET6"), 32)), "EAFNOSUPPORT"), [("return AF_INET6", "return AF_INET")], "family table, else EAFNOSUPPORT")
K(N3, 239, "toFamily", or_fail(fam, lambda p: p.is_(If(p.a("family") == 10, B(1, 64), B(0, 64))), "EAFNOSUPPORT"), [("? family == CJ_INET6", "? family == CJ_INET")], "family table, else EAFNOSUPPORT")
K(N2, 141, "checkedFd", or_fail(lambda p: And(p.a("sock") >= 0, p.a("sock") < 2**31), lambda p: SignExt(32, p.r) == p.a("sock"), "EBADF"), [("sock < 0", "sock < -1"), ("sock > INT_MAX", "sock > UINT64_MAX")], "no truncated descriptor escapes")
K(N3, 234, "check", lambda p: Implies(p.a("result") != 0, And(p.safe, If(p.v("result->failed") == 0, And(z3.BoolVal(not p.eff), p.is_(0)),
  And(p.seq("toErrno", "fail"), p.fwd(1, "fail", p.eff[0][2]) if len(p.eff) == 2 else False, p.is_(p.res()) if p.eff else False)))), [(": 0", ": 1")], "failure mapped once, success is 0")


def same(p):
    v, cmp_ = (lambda n: p.v(n)), p.calls("memcmp")
    six = And(v("a->six.port") == v("b->six.port"), v("a->six.scope") == v("b->six.scope"))
    base = And(v("a->v6") == v("b->v6"), If(v("a->v6") != 0, six, v("a->four.port") == v("b->four.port")))
    return truth(p.ret) == And(base, z3.BoolVal(len(cmp_) == 1), *[e[2].t == 0 for e in cmp_])


K(N3, 310, "sameAddr", same, [("a->six.scope == b->six.scope && ", "")], "equal family, port, scope and bytes")
K(N3, 408, "runWait", lambda p: And(p.v("w->result") == p.res().t if p.eff else False, z3.BoolVal(len(p.eff) == 1), Implies(ULT(p.x.vars["w->half->busy"].t, 2**28),
  If(p.x.vars["w->event"].t == 1, And(p.fwd(0, "cjw_wasip3_await_subtask_until", V(p.eff[0][1][0].t, 0), p.x.sym("w->end", (64, 0))), z3.LShR(ext(p.eff[0][1][0], 32), 4) == p.x.vars["w->half->busy"].t),
     p.fwd(0, "cjw_wasip3_await_operation_until", p.x.vars["w->half->busy"], p.x.vars["w->event"], p.x.sym("w->cancel", None), p.x.sym("w->end", (64, 0)))))), [("<< 4", "<< 3")], "subtask status keeps the handle")
K(N3, 436, "awaitCall", lambda p: If(Extract(3, 0, p.a("status")) == 2, And(z3.BoolVal(not p.eff), p.is_(2)),
  And(p.fwd(0, "await", p.x.vars["s"], p.x.vars["half"], V(z3.LShR(p.a("status"), 4), 0), 1, 0, p.x.vars["end"]), p.is_(p.res()) if p.eff else False)), [("0xf", "0x7")], "returned tasks are never awaited")
K(N3, 442, "cancelled", lambda p: And(p.seq("fail"), p.fwd(0, "fail", V(If(p.a("end") == 0, B(p.c("EAGAIN"), 32), B(p.c("ETIMEDOUT"), 32)))), p.is_(p.res())), [("end ?", "!end ?")], "EAGAIN only when non-blocking")
K(N3, 477, "clamp", lambda p: And(ULT(p.r, 2**28), ULE(p.r, p.a("len")), Implies(ULT(p.a("len"), 2**28), p.r == p.a("len")), Implies(ULE(2**28, p.a("len")), p.r == 2**28 - 1)),
  [(": MAX_TRANSFER", ": len")], "transfer below 2^28 and maximal")

LINUX = (({"__linux__": 1}, {}), ({}, {}))


def is_type(p):
    order = ["S_ISREG", "S_ISDIR", "S_ISCHR", "S_ISBLK", "S_ISFIFO", "S_ISLNK", "S_ISSOCK"][:7 if "__linux__" in p.defs else 5]
    m = p.v("buf.st_mode") & 0o170000
    return And(p.fwd(0, "lstat", p.x.vars["fileName"], p.e("&buf")), truth(p.ret) == And(p.eff[0][2].t >= 0, Or(*[And(p.a("typeNum") == i + 1, m == MODES[n]) for i, n in enumerate(order)])))


K("posix/native/file_dirc.c", 62, "CJ_OS_IsTypeFunc", is_type, [("S_ISREG", "S_ISDIR"), ("S_ISSOCK", "S_ISLNK"), ("result < 0", "result < -1")], "type table; failed lstat is false", LINUX)
for _f, _l, _o, _m in ((R + "process_ffi_unix.c", 74, "pthread_once", 2), (R + "process_ffi_win.c", 54, "InitOnceExecuteOnce", 4)):
    K(_f, _l, "EnterBlockingSyscall", lambda p, o=_o: And(z3.BoolVal(p.eff[0][0] == o), If(p.v("g_enterBlockingSyscall") == 0, And(z3.BoolVal(len(p.eff) == 1), p.t(0)),
      And(p.seq(o, "g_enterBlockingSyscall"), p.is_(p.res())))), [("!= NULL", "== NULL")], "resolved once, never calls null")
for _f, _l in ((R + "process_ffi_wasi.c", 52), (R + "process_ffi_win.c", 197)):
    K(_f, _l, "CJ_OS_CreateProcessStartInfo", lambda p: And(p.seq("malloc"), p.fwd(0, "malloc", p.e("sizeof_ProcessStartInfo")), p.is_(p.res())), [("sizeof(ProcessStartInfo)", "sizeof(ProcessStartInfo*)")], "full object allocated")
PW, PM = R + "process_ffi_win.c", R + "process_impl_macos.c"
K(PW, 270, "HandleError", lambda p: Implies(p.a("processData") != 0, And(p.safe, p.seq("GetLastError", "GetErrMessage"), p.v("processData->errCode") == p.eff[0][2].t,
  p.fwd(1, "GetErrMessage", V(p.eff[0][2].t)), p.v("processData->errMessage") == p.res().t)), [("GetErrMessage(processData->errCode)", "GetErrMessage(0)")], "code captured before the message call")
K(PW, 294, "StartInfoStd", lambda p: p.r == table(p.a("stdIndex"), [(0, p.v("info->stdIn")), (1, p.v("info->stdOut"))], p.v("info->stdErr")), [("return info->stdOut", "return info->stdErr")], "stream index table")
K(PW, 1119, "CJ_OS_GetStdHandle", lambda p: And(Or(p.a("fd") == 0, p.a("fd") == 1, p.a("fd") == 2), p.fwd(0, "GetStdHandle", V(table(p.a("fd"), [(0, B(0xFFFFFFF6, 32)), (1, B(0xFFFFFFF5, 32))], B(0xFFFFFFF4, 32)), 0)),
  p.is_(p.res())) if p.eff else And(p.is_(0), Or(p.a("fd") < 0, p.a("fd") > 2)), [("STD_OUTPUT_HANDLE", "STD_ERROR_HANDLE")], "0..2 mapped, others 0")
empty(R + "process_impl_linux.c", 574, "CJ_OS_CloseProcessHandle")
empty(PM, 522, "CJ_OS_CloseProcessHandle")


def cpu_time(p):
    if "__ios__" in p.defs:
        user = p.a("kind") == p.c("TIMEKIND_USER")
        ms = lambda k: p.v(f"usage.ru_{k}.tv_sec") * 1000 + SignExt(32, p.v(f"usage.ru_{k}.tv_usec") / 1000)
        return p.r == If(p.eff[0][2].t != 0, B(-1, 64), If(user, ms("utime"), ms("stime")))
    f = lambda n: z3.Function(n, *[z3.BitVecSort(64)] * 3)
    ms = lambda k: z3.Function("fptosi", *[z3.BitVecSort(64)] * 2)(f("fdiv")(f("fmul")(p.v(f"pti.pti_total_{k}"), p.x.sym("TICKS_TO_NANOSECONDS", "f").t), B(p.c("MILLI_SECOND_TO_NANO_SECOND"), 64)))
    full = p.eff[0][2].t == Extract(31, 0, p.e("sizeof_pti").t)
    return And(p.fwd(0, "proc_pidinfo", p.x.vars["pid"], p.c("PROC_PIDTASKINFO"), 0, p.e("&pti"), p.e("sizeof_pti")),
               p.r == If(And(full, p.a("kind") == p.c("TIMEKIND_USER")), ms("user"), If(And(full, p.a("kind") == p.c("TIMEKIND_SYSTEM")), ms("system"), B(-1, 64))))


K(PM, 48, "GetSystemTimeOrUserTime", cpu_time, [("pti.pti_total_system", "pti.pti_total_user"), ("result != (int)sizeof(pti)", "result == 0"), ("usage.ru_stime.tv_sec", "usage.ru_utime.tv_sec")], "short reads rejected, kind table", IOS)


def cwd(p):
    n = p.v("length") if "length" in p.s.env else None
    al, cp, fr, sl = p.calls("calloc"), p.calls("CJStdCopy"), p.calls("free"), p.calls("strlen")
    if not al:
        return p.is_(0)
    pre = And(ULT(sl[0][2].t, 2**31 - 1)) if "__ios__" in p.defs else z3.BoolVal(True)
    size, n1 = ext(al[0][1][0], 64), SignExt(32, n)
    con = [size == n1 + 1, n1 >= 0, *([ULT(n1, 4096), n1 > 0] if "__ios__" not in p.defs else [])]
    if cp:
        con += [eq(cp[0][1][0], al[0][2]), ext(cp[0][1][1], 64) == size, ext(cp[0][1][3], 64) == n1, If(cp[0][2].t == 0, And(z3.BoolVal(len(fr) == 1), p.is_(0)), z3.BoolVal(not fr)),
                *[eq(e[1][0], al[0][2]) for e in fr], Implies(p.r != 0, And(p.is_(al[0][2]), p.v("workingDirectory[length]") == 0, z3.BoolVal("workingDirectory[length]" in p.s.env)))]
    else:
        con += [al[0][2].t == 0, p.is_(0)]
    return Implies(pre, And(*con))


K(PM, 457, "GetCurrentWorkingDirectory", cwd, [("free(workingDirectory);", ";"), ("length >= MAX_PATH_LEN", "length > MAX_PATH_LEN"), ("workingDirectory[length] = '\\0';", ";")], "bounded copy, terminated, freed on failure", IOS)


def by_pid(p):
    t, al, fr = p.calls("CJ_OS_GetStartTimeFromUnixEpoch"), p.calls("calloc"), p.calls("CJ_OS_FreeProcessInfo")
    good = z3.BoolVal(len(t) == 2) if len(t) != 2 or not al else And(t[0][2].t == t[1][2].t, t[1][2].t != -1, al[0][2].t != 0)
    if len(t) == 2:
        return And(p.safe, eq(t[0][1][0], p.x.vars["pid"]), eq(t[1][1][0], p.x.vars["pid"]), p.r == If(good, al[0][2].t, B(0, 64)), z3.BoolVal(len(fr) == 1) == Not(good), *[eq(e[1][0], al[0][2]) for e in fr])
    return And(p.is_(0), t[0][2].t == -1 if not al else al[0][2].t == 0, z3.BoolVal(not fr))


K(PM, 527, "CJ_OS_GetProcessInfoByPid", by_pid, [("firstTime != lastTime || ", ""), ("CJ_OS_FreeProcessInfo(result);", ";"), ("result == NULL", "false")], "PID reuse detected, record freed once", IOS)
K("random/native/random.c", 34, "CJ_RANDOM_GetSeed", fwd_all("FillEntropy", "seed", 8), [("sizeof(*seed)", "sizeof(uint32_t)")], "all 8 seed bytes requested")
empty("regex/native/regex_match.c", 123, "LockCompileCache")
empty("regex/native/regex_match.c", 124, "UnlockCompileCache")
K("runtime/native/runtime_ffi.c", 24, "CJ_OS_ProcessorCount", lambda p: And(p.fwd(0, "sysconf", p.c("_SC_NPROCESSORS_ONLN")), p.is_(p.res())) if "__linux__" in p.defs else And(p.r >= 1, z3.BoolVal(len(p.eff) in (1, 2))),
  [("sysconf(_SC", "sysconf(1 + _SC"), ("numCPU = 1;", "numCPU = 0;")], "sysctl arm is at least 1; Linux arm forwards sysconf", LINUX)


def clock(cid):
    def f(p):
        r = p.s.ret if isinstance(p.s.ret, list) else p.s.env["ret"]
        n = "wallNow" if cid == 0 else "monoNow"
        ok = And(ext(r[0], 64) == p.v(n + ".tv_sec"), ext(r[1], 64) == p.v(n + ".tv_nsec"))
        bad = p.eff[0][2].t != 0
        return And(p.fwd(0, "clock_gettime", cid, p.e("&" + n)), If(bad, And(ext(r[0], 64) == 0, ext(r[1], 64) == -1), ok) if "__wasi__" in p.defs else ok)
    return f


for _l, _n, _i in ((18, "CJ_TIME_Now", 0), (35, "CJ_TIME_MonotonicNow", 1)):
    K("time/native/time.c", _l, _n, clock(_i), [("!= 0", "< 0"), ("{sec, nanoSec}", "{nanoSec, sec}")], "clock id and both fields preserved", WASI)


def fuzz(w, op):
    def f(p):
        a = p.a("arg")
        if z3.is_fp(p.r):
            x = z3.fpUnsignedToFP(z3.RNE(), a, p.r.sort())
            want = (z3.fpAdd if op == "+" else z3.fpSub)(z3.RNE(), p.a("this"), x)
            return z3.simplify(z3.fpToIEEEBV(p.r) == z3.fpToIEEEBV(want))
        z = ZeroExt(w - 8, a)
        return And((p.r - z if op == "+" else p.r + z) == p.a("this"), Implies(a == 0, p.r == p.a("this")))
    return f


for _w, _s, _p, _q in ((16, "UInt16", 158, 160), (32, "UInt32", 191, 193), (64, "UInt64", 220, 222), (32, "Float32", 252, 254), (64, "Float64", 284, 286)):
    for _l, _op in ((_p, "+"), (_q, "-")):
        K("unittest/fuzz.cj", _l, f"{_s}.{_op}", fuzz(_w, _op), [(f"this {_op}", f"this {'-' if _op == '+' else '+'}")], "UInt8 step widened without sign and invertible" if _s[0] == "U" else "UInt8 step rounded to nearest", (({}, {"this": _s}),))
for _l, _n in ((458, "__sanitizer_cov_trace_switch"), (463, "__sanitizer_weak_hook_strcasecmp"), (468, "__sanitizer_weak_hook_memcmp"), (474, "__sanitizer_weak_hook_strncmp"), (480, "__sanitizer_weak_hook_strcmp"),
               (485, "__sanitizer_weak_hook_strncasecmp")):
    empty("unittest/native/coverage_impl.c", _l, _n)
empty("unittest/native/terminal_ansi.c", 87, "DisableANSITerminal")
