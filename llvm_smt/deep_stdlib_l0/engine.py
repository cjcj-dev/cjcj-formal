"""Path-enumerating symbolic executor over cparse trees.

ev() yields (state, value) pairs, so a call inside `?:`, `&&` or `||` is only observed on paths that perform it.
Opaque calls are recorded with their arguments, return a fresh value and havoc every object whose address they get.
"""
import re
import z3
from cparse import TYPES, Drift

FIELDS = {"st_mode": (32, 0), "dwFileAttributes": (32, 0), "tv_usec": (32, 1), "v6": (8, 0), "port": (16, 0), "scope": (32, 0), "failed": (8, 0),
          "addrLen": (32, 0), "busy": (32, 0), "event": (32, 0), "result": (32, 0), "end": (64, 0), "errCode": (32, 1), "fd": (32, 1),
          "pti_total_user": (64, 0), "pti_total_system": (64, 0)}
STRUCT = {"tv_sec": 0, "tv_nsec": 1, "sec": 0, "nanosec": 1}
MODES = {"S_ISREG": 0o100000, "S_ISDIR": 0o040000, "S_ISCHR": 0o020000, "S_ISBLK": 0o060000, "S_ISFIFO": 0o010000, "S_ISLNK": 0o120000, "S_ISSOCK": 0o140000}
MEM = z3.Array("mem", z3.BitVecSort(64), z3.BitVecSort(8))
FLOATS = {"Float32": z3.Float32(), "Float64": z3.Float64()}


class V:
    __slots__ = ("t", "s")

    def __init__(self, t, s=1):
        self.t, self.s = t, s


class State:
    def __init__(self, env):
        self.env, self.pc, self.eff, self.ret, self.status, self.deref, self.ok = dict(env), [], [], None, "run", [], []

    def fork(self, *c):
        s = State(self.env)
        s.pc, s.eff, s.ret, s.status, s.deref, s.ok = self.pc + list(c), list(self.eff), self.ret, self.status, list(self.deref), list(self.ok)
        return s


def bv(n, w):
    return z3.BitVecVal(n, w)


def ext(v, w):
    t = v.t
    if z3.is_bool(t):
        return z3.If(t, bv(1, w), bv(0, w))
    d = w - t.size()
    return t if d == 0 else z3.Extract(w - 1, 0, t) if d < 0 else (z3.SignExt if v.s else z3.ZeroExt)(d, t)


def truth(v):
    return v.t if z3.is_bool(v.t) else v.t != 0


def conj(xs):
    return z3.And(*xs) if xs else z3.BoolVal(True)


class Exec:
    def __init__(self, consts, cj=False, types=None, checked=False, wide=0, funcs=None):
        self.consts, self.cj, self.types, self.checked, self.wide, self.funcs = consts, cj, types or {}, checked, wide, funcs or {}
        self.n, self.vars = 0, {}

    def sym(self, name, ty):
        if name not in self.vars:
            ty = (64, 1) if ty is None else ty
            if isinstance(ty, z3.FPSortRef):  # tested first: `==` on a sort raises
                self.vars[name] = V(z3.FP(name, ty))
            elif ty == "f":
                self.vars[name] = V(z3.BitVec(name, 64), "f")
            else:
                self.vars[name] = V(z3.Bool(name) if ty[0] == 1 else z3.BitVec(name, ty[0]), ty[1])
        v = self.vars[name]
        return V(ext(v, self.wide), 1) if self.wide and z3.is_bv(v.t) else v

    def typ(self, name):
        return (64, 0) if name.endswith("*") else self.types.get(name) or TYPES.get(name)

    def path(self, e):
        k = e[0]
        if k == "id":
            return e[1]
        if k == "cast":
            return self.path(e[2])
        if k == "mem":
            return self.path(e[1]) + e[2] + e[3]
        if k == "un" and e[1] in "*&":
            return self.path(e[2]) if e[1] == "&" else "*" + self.path(e[2])
        if k == "idx":
            return f"{self.path(e[1])}[{e[2][1]}]"
        if k == "call":
            return self.path(e[1]) + "()"
        raise Drift(f"path {k}")

    def read(self, st, name):
        if name in st.env and isinstance(st.env[name], V):
            return st.env[name]
        root, leaf = re.split(r"\.|->|\[", name)[0].lstrip("*"), re.split(r"\.|->", name)[-1]
        agg = st.env.get(root)
        if isinstance(agg, list) and "->" not in name:
            i = STRUCT.get(leaf, 0)
            v = agg[i] if i < len(agg) else V(bv(0, 32))
            return V(ext(v, (FIELDS.get(leaf) or (64, 1))[0]), 1)
        ep = st.env.get("@" + root)
        return self.sym(name + (f"@{ep}" if ep else ""), self.types.get(name) or self.types.get(leaf) or FIELDS.get(leaf))

    def convert(self, v, ty):
        if not isinstance(v, V) or ty is None or self.wide:
            return v
        if isinstance(ty, z3.FPSortRef):
            return V(z3.fpToFP(z3.RNE(), v.t, ty) if z3.is_fp(v.t) else (z3.fpSignedToFP if v.s else z3.fpUnsignedToFP)(z3.RNE(), v.t, ty))
        if v.s == "f":
            return V(z3.Function("fptosi", z3.BitVecSort(64), z3.BitVecSort(64))(v.t), 1)
        return V(truth(v), 0) if ty[0] == 1 else V(ext(v, ty[0]), ty[1])

    def pure(self, e):
        return e[0] not in ("call", "mem", "ite", "set") and all(self.pure(x) for x in e[1:] if isinstance(x, tuple))

    def ev(self, e, st):
        return getattr(self, "e_" + e[0])(e, st)

    def many(self, es, st):
        acc = [(st, [])]
        for e in es:
            acc = [(s2, vs + [v]) for s, vs in acc for s2, v in self.ev(e, s)]
        return acc

    def e_num(self, e, st):
        if isinstance(e[1], float):
            return [(st, V(z3.BitVec(f"flt_{e[1]}", 64), "f"))]
        ty = e[2] or ((64 if self.cj or e[1] >= 2**31 else 32), 1)
        return [(st, V(bv(e[1], self.wide or ty[0]), ty[1]))]

    def lit(self, e):
        return (e[0] == "num" and e[2] is None) or (e[0] == "un" and e[1] == "-" and self.lit(e[2])) or (e[0] == "bin" and self.lit(e[2]) and self.lit(e[3])) \
            or (e[0] == "id" and self.cj and e[1] in self.consts and e[1] not in self.types)

    def e_str(self, e, st):
        return [(st, V(z3.BitVec("str:" + e[1][:40], 64), 0))]

    def e_sizeof(self, e, st):
        v, ty = st.env.get(e[1]), self.typ(e[1]) if e[1] != "Dl_info" else None
        if isinstance(v, V):
            ty = (v.t.size(), 0)
        elif ty is None and e[1].startswith("*"):
            ty = (64, 0)
        return [(st, V(bv(ty[0] // 8, 64), 0) if ty else V(z3.BitVec("sizeof_" + e[1], 64), 0))]

    def e_id(self, e, st):
        n = e[1]
        if n in st.env and isinstance(st.env[n], (V, list)):
            return [(st, st.env[n])]
        if n in ("true", "false"):
            return [(st, V(z3.BoolVal(n == "true"), 0))]
        if n not in self.types and n in self.consts:
            c = self.consts[n]
            w = self.wide or (64 if self.cj or c >= 2**32 or c < -2**31 or n in ("NULL", "nullptr") else 32)
            return [(st, V(bv(c, w), int(self.cj or c < 2**31)))]
        return [(st, self.read(st, n))]

    def e_zero(self, e, st):
        return self.many(e[1], st) if e[1] else [(st, [])]

    def e_mem(self, e, st):
        name = e[1][1] if e[1][0] == "id" else ""
        if self.cj and name in TYPES and e[3] in ("Max", "Min"):
            w, s = TYPES[name]
            n = (2 ** (w - s) - 1) if e[3] == "Max" else (-2 ** (w - 1) if s else 0)
            return [(st, V(bv(n, self.wide or w), s))]
        if e[2] == "->":
            out = []
            for s, b in self.ev(e[1], st):
                s = s.fork()
                s.deref.append(z3.Implies(conj(s.pc), b.t != 0))
                out.append((s, self.read(s, self.path(e))))
            return out
        return [(st, self.read(st, self.path(e)))]

    def e_idx(self, e, st):
        p, out = self.path(e[1]), []
        for s, (i,) in self.many([e[2]], st):
            arr = self.consts.get(p)
            if isinstance(arr, list):
                w = self.wide or 64
                t = bv(0, w)
                for k, n in enumerate(arr):
                    t = z3.If(ext(i, w) == k, bv(n, w), t)
                out.append((s, V(t, 1)))
            elif p == "data":
                out.append((s, V(z3.Select(MEM, self.read(s, p).t + ext(i, 64)), 0)))
            else:
                f = z3.Function("at_" + p, z3.BitVecSort(64), z3.BitVecSort(64))
                out.append((s, V(ext(V(f(ext(i, 64))), self.wide or 64), 1)))
        return out

    def e_cast(self, e, st):
        return [(s, self.convert(v, self.typ(e[1]))) for s, v in self.ev(e[2], st)]

    def e_un(self, e, st):
        op, a = e[1], e[2]
        if op == "&":
            return [(st, V(z3.BitVec("&" + self.path(a), 64), 0))]
        if op == "*":
            if a[0] == "cast" and a[2][0] == "un" and a[2][1] == "&":  # *(T*)&x reinterprets the object bits
                return [(st, V(self.read(st, self.path(a[2])).t, self.typ(a[1][:-1])[1]))]
            return [(st, self.read(st, self.path(e)))]
        out = []
        for s, v in self.ev(a, st):
            if op == "!":
                v = V(z3.Not(truth(v)), 0)
            elif op == "-":
                if self.checked and not self.lit(a):
                    s.ok.append(v.t != 1 << (v.t.size() - 1))
                v = V(-v.t, v.s)
            else:
                v = V(~v.t, v.s)
            out.append((s, v))
        return out

    def e_ite(self, e, st):
        out = []
        for s, c in self.ev(e[1], st):
            t = truth(c)
            if self.cj:
                (_, a), = self.ev(e[2], s)
                (_, b), = self.ev(e[3], s)
                if z3.is_bool(a.t):
                    return [(s, V(z3.If(t, a.t, truth(b)), 0))]
                w = max(a.t.size(), b.t.size())
                return [(s, V(z3.If(t, ext(a, w), ext(b, w)), a.s))]
            out += self.ev(e[2], s.fork(t)) + self.ev(e[3], s.fork(z3.Not(t)))
        return out

    def e_bin(self, e, st):
        _, op, a, b = e
        if op in ("&&", "||"):
            if self.cj or self.pure(b):
                out = []
                for s, x in self.ev(a, st):
                    k = len(s.ok)
                    for s2, y in self.ev(b, s):
                        g = truth(x) if op == "&&" else z3.Not(truth(x))
                        s2.ok[k:] = [z3.Implies(g, o) for o in s2.ok[k:]]
                        out.append((s2, V((z3.And if op == "&&" else z3.Or)(truth(x), truth(y)), 0)))
                return out
            out = []
            for s, x in self.ev(a, st):
                t = truth(x)
                go, no = (t, z3.Not(t)) if op == "&&" else (z3.Not(t), t)
                out.append((s.fork(no), V(z3.BoolVal(op == "||"), 0)))
                out += [(s2, V(truth(y), 0)) for s2, y in self.ev(b, s.fork(go))]
            return out
        return [(s, self.arith(op, x, y, s, self.lit(a), self.lit(b))) for s, (x, y) in self.many([a, b], st)]

    def arith(self, op, a, b, s, la=0, lb=0):
        if op == "==>":
            return V(z3.Implies(truth(a), truth(b)), 0)
        if z3.is_fp(a.t):
            f = {"+": z3.fpAdd, "-": z3.fpSub}
            return V(f[op](z3.RNE(), a.t, b.t))
        if "f" in (a.s, b.s):
            return V(z3.Function({"*": "fmul", "/": "fdiv"}[op], *[z3.BitVecSort(64)] * 3)(ext(a, 64), ext(b, 64)), "f")
        if z3.is_bool(a.t) and z3.is_bool(b.t):
            return V(a.t == b.t if op == "==" else a.t != b.t, 0)
        wa, wb = (32 if z3.is_bool(x.t) else x.t.size() for x in (a, b))
        if op in ("<<", ">>") and not self.wide:
            w = wa if self.cj else max(wa, 32)
            sg = a.s if self.cj or wa >= 32 else 1
            x, y = ext(a, w), ext(V(b.t, 0), w)
            return V(x << y if op == "<<" else x >> y if sg else z3.LShR(x, y), sg)
        if self.cj:
            w, sg = (wb, b.s) if la and not lb else (wa, a.s)
        else:
            pa, pb = (max(wa, 32), a.s if wa >= 32 else 1), (max(wb, 32), b.s if wb >= 32 else 1)
            w = max(pa[0], pb[0])
            sg = pa[1] and pb[1] if pa[0] == pb[0] else (pa if pa[0] > pb[0] else pb)[1]
        w = self.wide or w
        x, y = ext(a, w), ext(b, w)
        if self.checked and op in "+-*":
            X, Y = ((z3.SignExt if sg else z3.ZeroExt)(w if op == "*" else 2, q) for q in (x, y))
            R, r = (X + Y, x + y) if op == "+" else (X - Y, x - y) if op == "-" else (X * Y, x * y)
            s.ok.append(R == (z3.SignExt if sg else z3.ZeroExt)(R.size() - w, r))
        if self.checked and op in "/%":
            s.ok.append(y != 0)
        if not sg and op in ("<", "<=", ">", ">="):
            return V({"<": z3.ULT, "<=": z3.ULE, ">": z3.UGT, ">=": z3.UGE}[op](x, y), 0)
        if op == "*" and self.types.get("mulUF"):  # 64x64 product kept abstract; the contract bounds it
            return V(z3.Function("mul64", *[z3.BitVecSort(64)] * 3)(x, y), 0)
        if op in "/%":
            return V((x / y if sg else z3.UDiv(x, y)) if op == "/" else (z3.SRem if sg else z3.URem)(x, y), sg)
        r = {"+": lambda: x + y, "-": lambda: x - y, "*": lambda: x * y, "&": lambda: x & y, "|": lambda: x | y, "^": lambda: x ^ y, "<<": lambda: x << y, ">>": lambda: x >> y,
             "==": lambda: x == y, "!=": lambda: x != y, "<": lambda: x < y, "<=": lambda: x <= y, ">": lambda: x > y, ">=": lambda: x >= y}[op]()
        return V(r, 0 if z3.is_bool(r) else sg)

    def e_call(self, e, st):
        fn, out = self.path(e[1]), []
        if self.cj and (fn in TYPES or fn in FLOATS):
            return [(s, self.convert(v, FLOATS[fn] if fn in FLOATS else TYPES[fn])) for s, v in self.ev(e[2][0], st)]
        for s, args in self.many(e[2], st):
            if fn in self.funcs:
                params, rty, body = self.funcs[fn]
                q = s.fork()
                saved = {n: q.env.get(n) for _, n in params}
                q.env.update({n: self.convert(a, self.typ(t)) for (t, n), a in zip(params, args)})
                for p in self.run(body, q):
                    r, p.ret, p.status = self.convert(p.ret, self.typ(rty)), None, "run"
                    p.env.update({n: v for n, v in saved.items() if v is not None})
                    out.append((p, r))
                continue
            if fn in MODES:
                out.append((s, V((ext(args[0], 32) & 0o170000) == MODES[fn], 0)))
                continue
            m = re.fullmatch(r"(?:__builtin_)?bswap_?(16|32|64)", fn)
            if m:
                x = ext(args[0], int(m[1]))
                out.append((s, V(z3.Concat([z3.Extract(k + 7, k, x) for k in range(0, x.size(), 8)]), 0)))
                continue
            s = s.fork()
            if fn == "__builtin_memcpy":
                name = self.path(e[2][0])
                bs = [z3.Select(MEM, args[1].t + k) for k in range(s.env[name].t.size() // 8)]
                s.env[name] = V(z3.Concat(bs if self.types["order"] == "big" else bs[::-1]), 0)
                out.append((s, args[0]))
                continue
            before = conj(s.pc)
            for a in e[2]:
                while a[0] == "cast":
                    a = a[2]
                if a[0] == "un" and a[1] == "&" or a[0] == "id" and s.env.get(a[1]) == "array":  # the object escapes
                    root = self.path(a)
                    old = s.env.get(root)
                    for k in [k for k in s.env if k.startswith((root + ".", root + "["))]:
                        del s.env[k]
                    self.n += 1
                    if isinstance(old, V):
                        s.env[root] = self.sym(f"{root}@{self.n}", (old.t.size(), old.s))
                    else:
                        s.env.pop(root, None)
                        s.env["@" + root] = self.n
                        if old == "array":
                            s.env[root] = old
            self.n += 1
            r = self.sym(f"ret_{fn}#{self.n}", self.types.get(fn) or RET.get(fn, (64, 0)))
            s.eff.append((fn, args, r, before))
            out.append((s, r))
        return out

    def e_set(self, e, st):
        out = []
        for s, v in self.ev(e[2], st):
            s, n = s.fork(), self.path(e[1])
            if e[1][0] == "mem" and e[1][2] == "->":
                s.deref.append(z3.Implies(conj(s.pc), self.read(s, self.path(e[1][1])).t != 0))
            old = self.read(s, n)
            s.env[n] = self.convert(v, (1 if z3.is_bool(old.t) else old.t.size(), old.s))
            out.append((s, s.env[n]))
        return out

    def run(self, body, st):
        sts = [st]
        for x in body:
            sts = [r for s in sts for r in (self.step(x, s) if s.status == "run" else [s])]
        return sts

    def step(self, x, st):
        k = x[0]
        if k == "expr":
            return [s for s, _ in self.ev(x[1], st)]
        if k == "if":
            return [r for s, c in self.ev(x[1], st) for r in self.run(x[2], s.fork(truth(c))) + self.run(x[3], s.fork(z3.Not(truth(c))))]
        if k in ("return", "break"):
            out = []
            for s, v in self.ev(x[1], st) if x[1] else [(st, None)]:
                s = s.fork()
                s.status, s.ret = k, v
                out.append(s)
            return out
        if k == "decl":
            _, tn, name, init, static = x
            s = st.fork()
            if init is None or static:
                ty = self.typ(tn) if tn != "Dl_info" else None
                if tn == "array":
                    s.env[name] = "array"
                elif ty:
                    s.env[name] = self.sym(("static " if static else "uninit ") + name, ty)
                return [s]
            out = []
            if init[0] == "zero":
                return [self._bind(s2, name, vs) for s2, vs in self.many(init[1], s)]
            return [self._bind(s2, name, self.convert(v, self.typ(tn))) for s2, v in self.ev(init, s)]
        out = []
        for s, c in self.ev(x[1], st):
            arms, seen = x[2], []
            test = [[self.arith("==", c, self.ev(l, s)[0][1], s).t for l in ls if l is not None] for ls, _ in arms]
            every = [t for ts in test for t in ts]
            for i, (ls, _) in enumerate(arms):
                cond = z3.Or(test[i] + ([z3.Not(z3.Or(every))] if None in ls else []))
                out += self.run([y for _, b in arms[i:] for y in b], s.fork(cond))
            if not any(None in ls for ls, _ in arms):
                out.append(s.fork(z3.Not(z3.Or(every))))
        for s in out:
            if s.status == "break":
                s.status = "run"
        return out

    @staticmethod
    def _bind(s, name, v):
        s = s.fork()
        s.env[name] = v
        return s


RET = {f: (32, 1) for f in ("fail toErrno lstat chmod _chmod clock_gettime proc_pidinfo getrusage sysctl GetFileAttrW GetFileAttr CloseHandle CreateWasiTemp memcmp dladdr CJ_SockOptionGet "
       "CJ_SockOptionSet CJ_MRT_SockRecvfromTimeout receiveUntil FillEntropy __builtin_cpu_supports CJStdCopy").split()}
RET.update({f: (64, 1) for f in "read sysconf PrintUtf8 ConsoleWriteW CJ_OS_GetStartTimeFromUnixEpoch".split()})
RET.update({f: (32, 0) for f in "GetFileType GetLastError await cjw_wasip3_await_subtask_until cjw_wasip3_await_operation_until".split()})
RET["g_enterBlockingSyscall"] = (1, 0)
