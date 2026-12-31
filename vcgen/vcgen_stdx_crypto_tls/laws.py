"""Mathematical specifications for pure helpers, checked with exact C widths and integer promotions."""
import z3 as z

import cfront
from native import mutate, solve

M = (1 << 32) - 1
W = {"uint8_t": (8, 0), "unsigned char": (8, 0), "uint32_t": (32, 0), "unsigned int": (32, 0), "int": (32, 1), "size_t": (64, 0), "uint64_t": (64, 0)}


def width(ty):
    return W.get(" ".join(x for x in ty.split() if x not in ("static", "const", "inline", "volatile")))


def fit(v, w, signed):
    n = v[0].size()
    if w <= n:
        return z.Extract(w - 1, 0, v[0]), signed
    return (z.SignExt if v[1] else z.ZeroExt)(w - n, v[0]), signed


def promote(v):
    return fit(v, 32, 1) if v[0].size() < 32 else v


def ev(e, env, rows):
    k = e[0]
    if k == "num":
        return z.BitVecVal(e[1], 32 if e[1] <= M else 64), 0 if e[1] > 0x7fffffff else 1
    if k == "sizeof":
        return z.BitVecVal(W[e[1]][0] // 8, 64), 0
    if k == "id":
        return env[e[1]]
    if k == "cast":
        if e[1].endswith("*"):
            return ev(e[2], env, rows)
        return fit(ev(e[2], env, rows), *width(e[1]))
    if k == "un":
        v = promote(ev(e[2], env, rows))
        return (~v[0] if e[1] == "~" else -v[0]), v[1]
    if k == "idx":
        p, i = env[e[1][1]], ev(e[2], env, rows)
        return z.Select(p[0], z.simplify(fit(i, 64, 0)[0] + p[1])), 0
    if k == "call":
        params, body = rows(e[1][1])
        args = {}
        for (n, ty), a in zip(params, e[2]):
            if ty.endswith("*"):
                off = 0
                if a[0] == "bin":
                    off, a = a[3][1], a[2]
                args[n] = (env[a[1]][0], env[a[1]][1] + off)
            else:
                args[n] = fit(ev(a, env, rows), *width(ty))
        return body_value(body, args, rows)
    if k == "bin":
        a, b = promote(ev(e[2], env, rows)), promote(ev(e[3], env, rows))
        if e[1] in ("<<", ">>"):
            n = fit(b, a[0].size(), 0)[0]
            return (a[0] << n if e[1] == "<<" else a[0] >> n if a[1] else z.LShR(a[0], n)), a[1]
        n = max(a[0].size(), b[0].size())
        unsigned = any(v[0].size() == n and not v[1] for v in (a, b))
        x, y = fit(a, n, 0)[0], fit(b, n, 0)[0]
        return {"*": x * y, "+": x + y, "-": x - y, "&": x & y, "|": x | y, "^": x ^ y}[e[1]], int(not unsigned)
    raise SyntaxError("law expression " + k)


def body_value(body, env, rows):
    env = dict(env)
    for s in body[1]:
        if s[0] == "decl":
            env[s[1]] = fit(ev(s[3], env, rows), *width(s[2]))
        elif s[0] == "return":
            return ev(s[1], env, rows)
        else:
            raise SyntaxError("law statement " + s[0])
    raise SyntaxError("law return")


mask = lambda c: z.If(c, z.BitVecVal(M, 32), z.BitVecVal(0, 32))
byte = lambda p, i: z.Select(p[0], z.BitVecVal(i, 64) + p[1])
SPEC = {
    "CtIsZero8": ("mask is all-ones exactly when the low byte is zero", lambda x: mask(z.Extract(7, 0, x) == 0), None),
    "CtEq8": ("mask is all-ones exactly when the low bytes match", lambda a, b: mask(z.Extract(7, 0, a) == z.Extract(7, 0, b)), None),
    "CtIsZeroSizeT": ("mask is all-ones exactly when the size is zero", lambda x: mask(x == 0), None),
    "CtEqSizeT": ("mask is all-ones exactly when the sizes match", lambda a, b: mask(a == b), None),
    "CtLtSizeT": ("mask equals unsigned a < b when both sizes are below 2^63", lambda a, b: mask(z.ULT(a, b)), lambda a, b: z.And(a >= 0, b >= 0)),
    "CtSelectSizeT": ("selects a when mask bit 0 is set, otherwise b", lambda m, a, b: z.If(m & 1 == 1, a, b), None),
    "LoadLittle32": ("loads four bytes in little-endian order", lambda p: z.Concat(*[byte(p, i) for i in (3, 2, 1, 0)]), None),
    "LoadBig32": ("loads four bytes in big-endian order", lambda p: z.Concat(*[byte(p, i) for i in range(4)]), None),
    "LoadBig64": ("loads eight bytes in big-endian order", lambda p: z.Concat(*[byte(p, i) for i in range(8)]), None),
}


def condition(name, params, body, rows, assume=True):
    env, args = {}, []
    for n, ty in params:
        if ty.endswith("*"):
            env[n] = (z.Array(n, z.BitVecSort(64), z.BitVecSort(8)), z.BitVecVal(0, 64))
            args.append(env[n])
        else:
            w, s = width(ty)
            env[n] = (z.BitVec(n, w), s)
            args.append(env[n][0])
    _, spec, pre = SPEC[name]
    got = body_value(body, env, rows)
    want = spec(*args)
    cs = [fit(got, want.size(), 0)[0] != want]
    return cs + [pre(*args)] if pre and assume else cs


MUT = {"swap": lambda op: {"-": "+", "|": "&", "&": "|", "^": "|", "<<": ">>", ">>": "<<", "+": "-"}[op]}


def flip(node, at):
    """Replace one source operator."""
    n = [0]

    def go(s):
        if isinstance(s, list):
            return [go(x) for x in s]
        if not isinstance(s, tuple):
            return s
        t = tuple(go(x) for x in s)
        if s and s[0] == "bin" and s[1] in "-|&^+<<>>":
            n[0] += 1
            if n[0] - 1 == at:
                return ("bin", MUT["swap"](s[1]), *t[2:])
        return t

    return go(node), n[0]


def verify(name, params, body, rows, at=None):
    if solve(*condition(name, params, body, rows))[0] != z.unsat:
        raise RuntimeError("positive SAT " + name)
    if at is None:
        cands = [("op", i) for i in range(flip(body, -1)[1])] + [("change return", 0), ("swap arguments", 0)]
    else:
        cands = [tuple(at)]
    for kind, i in cands:
        t = flip(body, i)[0] if kind == "op" else mutate(body, kind, i)[0]
        try:
            if kind == "change return":
                t = ("block", [("return", ("bin", "^", s[1], ("num", 1))) if s[0] == "return" else s for s in body[1]])
            if solve(*condition(name, params, t, rows))[0] == z.sat:
                return [kind, i]
        except (SyntaxError, KeyError):
            continue
    raise RuntimeError("surviving mutant " + name)
