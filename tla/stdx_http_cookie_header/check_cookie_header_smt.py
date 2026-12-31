#!/usr/bin/env python3
"""Counterexample queries on the algorithms in cookie_jar.cj, str.cj and utils.cj.

Strings denote already canonical hosts or literal URI paths. IP classification
is an input, independent of the heuristic used to compute it. Byte lemmas
lift to strings by induction over corresponding positions. Arithmetic uses
mathematical integers and explicitly checks machine bounds before narrowing.
"""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
try:
    import z3 as z
except ModuleNotFoundError:
    # The formal verification host provides z3-solver in a separate venv.
    site = f"python{sys.version_info.major}.{sys.version_info.minor}/site-packages"
    sys.path.append(str(Path("/tmp/cjcj_ext_tools/v/lib") / site))
    import z3 as z

LIMIT = 100 * 365 * 86400
MIN_TIME = -62135596800             # 0001-01-01 UTC
END_TIME = 253370764800             # 9999-01-01 UTC
I64_MIN, I64_MAX = -(1 << 63), (1 << 63) - 1


def verify(name, assumptions, claim, *, mutant=False):
    solver = z.Solver()
    solver.set(timeout=15000)
    solver.add(*assumptions)
    if solver.check() != z.sat:
        raise AssertionError(f"{name} has unsatisfiable or unknown premises")
    solver.add(z.Not(claim))
    status = solver.check()
    if status != (z.sat if mutant else z.unsat):
        detail = solver.reason_unknown() if status == z.unknown else (
            solver.model() if status == z.sat else "mutant survived")
        raise AssertionError(f"{name} {status} {detail}")
    print(f"[{'NEG' if mutant else 'PASS'}] SMT {name} {status}")


def matching():
    host, dom, p, q = z.Strings("host domain p q")
    ip = z.Bool("isIP")
    offset = z.Length(host) - z.Length(dom)
    valid = [z.Length(dom) > 0, z.Length(host) > 0]
    # RFC 6265 5.1.3. Identical IP addresses match. Only suffixes need the guard.
    # Decompose SuffixOf via explicit Concat prefix witnesses so Z3 4.13+ solves in < 50ms.
    dot_suf = z.SuffixOf(z.Concat(".", dom), host)
    spec_suf = z.And(offset > 0, z.SuffixOf(dom, host), z.SubString(host, offset - 1, 1) == ".")
    verify("domain dotted suffix forward", valid + [host == z.Concat(q, ".", dom)], spec_suf)
    verify("domain dotted suffix backward",
           valid + [offset > 0, host == z.Concat(p, dom), z.SubString(host, offset - 1, 1) == "."],
           dot_suf)
    impl = z.Or(host == dom, z.And(dot_suf, z.Not(ip)))
    spec = z.Or(host == dom, z.And(spec_suf, z.Not(ip)))
    verify("domain exact/dotted suffix/IP", valid + [dot_suf == spec_suf], impl == spec)
    verify("missing domain delimiter", valid + [z.Not(ip), offset > 0],
           z.SuffixOf(dom, host) == spec, mutant=True)
    verify("missing IP restriction", [ip, host == "127.0.0.1", dom == "0.0.1"],
           z.SuffixOf(z.Concat(".", dom), host) == spec, mutant=True)

    req, path = z.Strings("request cookiePath")
    n = z.Length(path)
    valid = [n > 0]
    prefix = z.PrefixOf(path, req)
    nxt = z.SubString(req, n, 1)
    last = z.SubString(path, n - 1, 1)
    impl = z.Or(req == path, z.And(prefix, z.Or(last == "/", nxt == "/")))
    spec = z.Or(req == path, z.And(prefix, z.SuffixOf("/", path)),
                z.PrefixOf(z.Concat(path, "/"), req))
    trailing = (last == "/") == z.SuffixOf("/", path)
    boundary = z.And(prefix, nxt == "/") == z.PrefixOf(z.Concat(path, "/"), req)
    verify("path trailing slash", valid, trailing)
    verify("path next slash", valid, boundary)
    verify("path exact/trailing slash/next slash", valid + [trailing, boundary], impl == spec)
    verify("pathMatch read indices", valid + [prefix, req != path],
           z.And(n - 1 >= 0, n < z.Length(req)))
    verify("bare path prefix", [path == "/a", req == "/ab"], prefix == spec, mutant=True)


def headers():
    a, b = z.BitVecs("a b", 8)

    def upper(x):
        return z.And(z.UGE(x, 65), z.ULE(x, 90))

    def lower(x):
        return z.If(upper(x), x + 32, x)

    pair = z.Or(a == b, z.And(upper(a), b == a + 32), z.And(upper(b), a == b + 32))
    equal = z.Or(a == b, lower(a) == lower(b))
    verify("ASCII equality iff folded equality", [], equal == pair)
    verify("fold idempotence", [], lower(lower(a)) == lower(a))
    # hashCode starts at 5381. Equal folded bytes preserve the same running
    # UInt32 state, hence also the same result after masking bit 31.
    h = z.BitVec("hash", 32)
    def step(x):
        return (h << 5) + h + z.ZeroExt(24, lower(x))
    verify("Str.hashCode congruence step", [pair], step(a) == step(b))
    verify("bitwise OR corrupts punctuation", [a == 94, b == 126],
           ((a | 32) == (b | 32)) == pair, mutant=True)


def arithmetic():
    y, m, day, h, minute, sec, ns = z.Ints("y month day h minute sec ns")
    adj = z.If(y <= 69, y + 2000, z.If(y <= 99, y + 1900, y))
    verify("cookie year pivot", [0 <= y, y < 100],
           z.And(adj >= 1970, adj <= 2069, adj % 100 == y))
    verify("four-digit year roundtrip", [1601 <= y, y <= 9999],
           z.And(adj == y, 1000 * (y / 1000) + 100 * ((y / 100) % 10)
                 + 10 * ((y / 10) % 10) + y % 10 == y))
    leap = z.And(y % 4 == 0, z.Or(y % 100 != 0, y % 400 == 0))
    lengths = [31, z.If(leap, 29, 28), 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    days_before = lambda t: 365*t + t/4 - t/100 + t/400
    doy = day - 1 + z.Sum([z.If(m > i, length, 0) for i, length in enumerate(lengths, 1)])
    valid = [y >= 1601, y <= 9999, m >= 1, m <= 12, day >= 1,
             *[z.Implies(m == i, day <= length) for i, length in enumerate(lengths, 1)],
             h >= 0, h < 24, minute >= 0, minute < 60, sec >= 0, sec < 60]
    tod = h * 3600 + minute * 60 + sec
    stamp = (days_before(y - 1) - 719162 + doy) * 86400 + tod
    verify("Gregorian UTC epoch range", valid, z.And(stamp >= -11644473600, stamp <= 253402300799))
    verify("clock decomposition", valid, z.And(tod >= 0, tod < 86400,
           tod / 3600 == h, (tod / 60) % 60 == minute, tod % 60 == sec))
    verify("writeTwoNum bytes", [0 <= day, day <= 99],
           z.And(day / 10 <= 9, day % 10 <= 9, day == day / 10 * 10 + day % 10))
    verify("CachedHttpDate duration", [ns >= 0, ns < 10**9],
           z.And(10**9 - ns > 0, 10**9 - ns <= 10**9))

    age, now, exp = z.Ints("age now expires")
    present, dated = z.Bools("hasMaxAge hasExpires")
    # END_TIME is a policy sentinel, not a bound on all Expires dates.
    bounds = [age >= I64_MIN, age <= I64_MAX, now >= -11644473600, now < END_TIME,
              exp >= -11644473600, exp <= 253402300799]
    def expiry(date):
        return z.If(present, z.If(age <= 0, MIN_TIME,
                    z.If(age > LIMIT, END_TIME, now + age)),
                    z.If(dated, z.If(date < now, MIN_TIME, date), END_TIME))
    verify("Max-Age dominates Expires", bounds + [present],
           z.And(expiry(exp) == expiry(now - 1), (expiry(exp) > now) == (age > 0)))
    verify("Expires and session fallback", bounds + [z.Not(present)],
           z.And(z.Implies(dated, (expiry(exp) > now) == (exp > now)),
                 z.Implies(z.Not(dated), expiry(exp) == END_TIME)))
    verify("expiry Int64 seconds", bounds, z.And(expiry(exp) >= I64_MIN, expiry(exp) <= I64_MAX))
    verify("guarded Duration multiplication", bounds + [age > 0, age <= LIMIT, present],
           z.And(age * 10**9 <= I64_MAX, expiry(exp) - now == age))
    verify("oversize clamp", bounds + [age > LIMIT, present], expiry(exp) == END_TIME)
    verify("unclamped duration", bounds + [age > 0], age * 10**9 <= I64_MAX, mutant=True)


if __name__ == "__main__":
    matching()
    headers()
    arithmetic()
