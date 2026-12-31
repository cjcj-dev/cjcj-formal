#!/usr/bin/env python3
"""Z3 proofs for stdx e03488a9 (HTTP head parser, TimerWheel, JSON SWAR).
prove(P): UNSAT of ~P.  control(P): SAT expected (negative control / witness).
Any `unknown` counts as a failure."""
import argparse, os, re, subprocess, sys, time
from z3 import *

REF = "e03488a9"
ap = argparse.ArgumentParser()
ap.add_argument("--stdx", default=os.environ.get("STDX_ROOT", "/root/cj_build/wt_010_stdx"))
A = ap.parse_args()
def src(path):
    try:
        t = open(os.path.join(A.stdx, path), encoding="utf-8").read()
        if "HTTP_CHAR_LUT" in t or "swar_" in t or "HDR_TE" in t and "headerMask" in t: return t
    except OSError: pass
    r = subprocess.run(["git", "-C", A.stdx, "show", f"{REF}:{path}"], capture_output=True, text=True)
    if r.returncode: sys.exit(f"[ERROR] cannot read {path} at {REF} from {A.stdx}")
    return r.stdout
N = dict(proved=0, control=0, bad=0)
def solve(f, logic=None):
    s = SolverFor(logic) if logic else Solver()
    s.set("timeout", 15000); s.add(f); return s.check(), s
def prove(name, P, hyp=(), logic=None):
    r, s = solve(list(hyp) + [Not(P)], logic); ok = r == unsat
    N["proved" if ok else "bad"] += 1
    print(f"  [{'PROVED' if ok else 'FAILED ' + str(r)}] {name}")
    if r == sat: print("     cex:", str(s.model())[:400])
def control(name, P, logic=None, show=()):
    r, s = solve([P] if not isinstance(P, list) else P, logic); ok = r == sat
    N["control" if ok else "bad"] += 1
    w = " ".join(f"{v}={s.model().eval(v, model_completion=True)}" for v in show) if ok else ""
    print(f"  [{'SAT-OK' if ok else 'FAILED ' + str(r)}] {name} {w}")

# ---------------------------------------------------------------- SWAR (QF_BV)
print("== JSON SWAR, all 2^64 words ==")
w = BitVec("w", 64)
def rep(b): return BitVecVal(int.from_bytes(bytes([b]) * 8, "little"), 64)
HI, ONE = rep(0x80), rep(1)
z = lambda x: (x - ONE) & ~x
ctrl = lambda x: (x - rep(0x20)) & ~x
SW = {
 "swar_json_str_stop":   lambda x: (z(x ^ rep(0x22)) | z(x ^ rep(0x5C)) | ctrl(x)) & HI,
 "swar_ascii_str_stop":  lambda x: (x | ctrl(x) | z(x ^ rep(0x22)) | z(x ^ rep(0x5C))) & HI,
 "swar_syntax_str_stop": lambda x: (ctrl(x) | z(x ^ rep(0x22)) | z(x ^ rep(0x5C))) & HI,
 "swar_structural_stop": lambda x: (z(x ^ rep(0x22)) | z(x ^ rep(0x5C)) | z((x | rep(0x20)) ^ rep(0x7B)) | z((x | rep(0x20)) ^ rep(0x7D))) & HI,
}
eq = lambda b, *cs: Or([b == ord(c) for c in cs])
js = lambda b: Or(eq(b, '"', '\\'), ULT(b, 0x20))
SC = {"swar_json_str_stop": js, "swar_ascii_str_stop": lambda b: Or(js(b), UGE(b, 0x80)),
      "swar_syntax_str_stop": js, "swar_structural_stop": lambda b: eq(b, '"', '\\', '[', ']', '{', '}')}
L = [Extract(8*i+7, 8*i, w) for i in range(8)]
for n, f in SW.items():
    h = f(w); m = [SC[n](b) for b in L]
    prove(f"{n}: no false negative (every matching lane is flagged)", And([Implies(m[k], Extract(8*k+7, 8*k+7, h) == 1) for k in range(8)]), logic="QF_BV")
    prove(f"{n}: no false positive at or before the first match", And([Implies(And(Extract(8*k+7, 8*k+7, h) == 1, h & BitVecVal((1 << (8*k)) - 1, 64) == 0), And(m[k], *[Not(x) for x in m[:k]])) for k in range(8)]), logic="QF_BV")
    prove(f"{n}: h != 0  <=>  some byte matches", (h != 0) == Or(m), logic="QF_BV")
    prove(f"{n}: only bit 7 of a lane can be set, so ctz(h)>>3 is the lane", h & ~HI == 0, logic="QF_BV")
hj = SW["swar_json_str_stop"](w)
control("borrow does flag a non-matching lane ABOVE a real match (why ctz, not clz, is required)", And(Extract(7,7,hj) == 1, Extract(15,15,hj) == 1, Not(js(L[1]))), "QF_BV", [w])
control("negative control: dropping '& ~x' breaks quote detection", And(((w ^ rep(0x22)) - ONE) & HI != 0, Not(Or([b == 0x22 for b in L]))), "QF_BV")
control("negative control: ctrl test without '& ~w' flags non-ASCII", And((w - rep(0x20)) & HI != 0, Not(Or([ULT(b, 0x20) for b in L]))), "QF_BV")
pos, size, i, frm, hit = Ints("pos size i frm hit")
B = [0 <= frm, frm <= pos, size <= 2**62]
prove("16B/8B/1B loads stay in [from,size)", And([Implies(And(pos + k <= size, 0 <= i, i < k), And(frm <= pos + i, pos + i < size)) for k in (16, 8, 1)]), B)
prove("loop cursor cannot overflow Int64", pos + 16 < 2**63, B + [pos <= size])
prove("advance keeps 'no stop byte in [from,pos)'", And([Implies(And(pos + k <= size, hit >= pos, Not(And(pos <= hit, hit < pos + k))), hit >= pos + k) for k in (16, 8, 1)]), B)
prove("CJ prefix (min(from+16,size)) + C tail partition [from,size)", And(If(frm + 16 < size, frm + 16, size) <= size, Implies(If(frm + 16 < size, frm + 16, size) < size, If(frm + 16 < size, frm + 16, size) == frm + 16)), B)
prove("18-digit unguarded integer accumulation fits Int64", BoolVal(all(10**k - 1 < 2**63 for k in range(19))))
control("negative control: tail loop entered with pos+7<=size over-reads", [And(*B), pos + 7 <= size, pos + 7 >= size, size >= 7])

# ---------------------------------------------------------------- LUT
print("== HTTP_CHAR_LUT (match arms read from str.cj) ==")
S = src("src/stdx/net/http/str.cj"); HH = src("src/stdx/net/http/http_header.cj")
fl = {k: int(v) for k, v in re.findall(r"const CHAR_(\w+): UInt8 = (\d+)u8", S)}
body = S[S.index("let HTTP_CHAR_LUT"):S.index("let ASCII_LOWER_LUT")]
arms = []
for pat, fs in re.findall(r"case ((?:b'(?:\\.|[^'])'(?: \| )?)+) =>\s*flags \|= ([A-Z_| ]+)", body):
    cs = [c[-1] for c in re.findall(r"b'((?:\\.|[^']))'", pat)]
    arms.append((cs, [x.strip()[5:] for x in fs.split("|")]))
if len(fl) != 8 or len(arms) != 4: sys.exit("[ERROR] LUT source shape changed")
b = BitVec("b", 8)
rng = lambda x, a, c: And(UGE(x, a), ULE(x, c))
alnum = Or(rng(b, 0x30, 0x39), rng(b, 0x41, 0x5A), rng(b, 0x61, 0x7A))
F = {k: BoolVal(False) for k in fl}
fv = Or(And(UGE(b, 0x20), b != 0x7F), b == 9)
F["FIELD_VALUE"] = fv; F["ASCII_VALUE"] = And(fv, ULT(b, 0x80)); F["OWS"] = Or(b == 32, b == 9)
F["TARGET_ASCII"] = rng(b, 0x21, 0x7E); F["ASCII_UPPER"] = rng(b, 0x41, 0x5A)
for k in ("TOKEN", "HOST", "SIMPLE_PATH"): F[k] = alnum
for cs, fs in arms:
    for k in fs: F[k] = Or(F[k], And(Not(alnum), eq(b, *cs)))
F["SIMPLE_PATH"] = Or(F["SIMPLE_PATH"], eq(b, *"-_~"))
lut = Sum([If(F[k], BitVecVal(v, 8), BitVecVal(0, 8)) for k, v in fl.items()])
bit = lambda k: lut & fl[k] != 0
for a_, k in (("tchar (RFC 9110 5.6.2)", "TOKEN"), ("field-value octets (RFC 9110 5.5)", "FIELD_VALUE"), ("OWS", "OWS"),
              ("uri-host / port octets (RFC 3986 3.2.2)", "HOST"), ("VCHAR target octets", "TARGET_ASCII")):
    spec = {"TOKEN": Or(alnum, eq(b, *"!#$%&'*+-.^_`|~")), "FIELD_VALUE": Or(rng(b, 0x20, 0x7E), UGE(b, 0x80), b == 9),
            "OWS": eq(b, " ", "\t"), "HOST": Or(alnum, eq(b, *"-._~%!$&'()*+,;=:[]")), "TARGET_ASCII": rng(b, 0x21, 0x7E)}[k]
    prove(f"LUT {k} sound:    flag => {a_}", Implies(bit(k), spec), logic="QF_BV")
    prove(f"LUT {k} complete: {a_} => flag", Implies(spec, bit(k)), logic="QF_BV")
prove("CR, LF, NUL, DEL and other CTLs are never TOKEN/FIELD_VALUE/TARGET", Implies(Or(And(ULT(b, 0x20), b != 9), b == 0x7F), Not(Or(bit("TOKEN"), bit("FIELD_VALUE"), bit("TARGET_ASCII")))), logic="QF_BV")
prove("':' / SP / HTAB are not TOKEN: no space-before-colon, no obs-fold line start", Implies(eq(b, ":", " ", "\t"), Not(bit("TOKEN"))), logic="QF_BV")
control("negative control: isprint-style token test accepts a non-tchar", And(rng(b, 0x21, 0x7E), Not(bit("TOKEN"))), "QF_BV", [b])

# ---------------------------------------------------------------- identify / mask
print("== identifyHeaderSlice + headerMask ==")
ids = {k: int(v) for k, v in re.findall(r"const HDR_(\w+) = (\d+)\b", HH)}
names = re.findall(r'"([a-z-]+)"', HH[HH.index("let headerNames"):].split("]")[0])
masks = {k: int(v) for k, v in re.findall(r"const HDR_MASK_(\w+): UInt64 = 1u64 << (\d+)", S)}
extra = {k: v for k, v in re.findall(r'HDR_BYTES_(\w+) = "([a-z-]+)"', S)}
assert len(ids) == 16 == len(names) and len(masks) == 23 and len(extra) == 5
cb = S[S.index("func headerCandidate"):]; cb = cb[:cb.index("\n}\n")]
nm = [BitVec(f"n{k}", 8) for k in range(17)]; sz = Int("sz")
low = lambda x: If(rng(x, 0x41, 0x5A), x + 32, x)
C = lambda k: IntVal(ids[k])
def arm(t):
    q = re.match(r"\s*=> HDR_(\w+)\s*$", t.split("\n")[0])
    if q: return C(q[1])
    q = re.match(r"\s*=> if \(first == b'(.)'\) \{ HDR_(\w+) \} else \{ HDR_(\w+) \}", t)
    if q: return If(low(nm[0]) == ord(q[1]), C(q[2]), C(q[3]))
    d = re.search(r"case _ => HDR_(\w+)", t); e = C(d[1])
    for ch, k in re.findall(r"case b'(.)' => HDR_(\w+)", t): e = If(low(nm[0]) == ord(ch), C(k), e)
    return e
cand = IntVal(-1); parts = re.split(r"\n        case (\d+)", cb)
for k, t in zip(parts[1::2], parts[2::2]): cand = If(sz == int(k), arm(t), cand)
same = lambda s_: And(sz == len(s_), *[low(nm[k]) == ord(c) for k, c in enumerate(s_)])
rid = IntVal(-1)
for k, s_ in enumerate(names):   # eqAsciiLowerSlice compares only target.size bytes
    rid = If(And(cand == k, *[low(nm[j]) == ord(c) for j, c in enumerate(s_)]), IntVal(k), rid)
dom = [sz >= 1, sz <= 17]
prove("candidate always has the probed length (no read past the name)", And([Implies(cand == k, sz == len(s_)) for k, s_ in enumerate(names)]), dom)
for s_ in ("host", "content-length", "transfer-encoding", "connection", "te", "expect", "upgrade", "trailer"):
    prove(f"id({s_}) <=> name == '{s_}' ignoring ASCII case", (rid == names.index(s_)) == same(s_), dom)
prove("all 16 slots: id == k <=> exact name", And([(rid == k) == same(s_) for k, s_ in enumerate(names)]), dom)
prove("mask bit k is HDR id k for all 16 slots", BoolVal(all(masks[k] == v for k, v in ids.items())))
M = {k: 1 << v for k, v in masks.items()}
mv = [BitVecVal(v, 64) for v in M.values()]
prove("23 mask constants: one bit each, pairwise disjoint", And([m & (m - 1) == 0 for m in mv] + [m != 0 for m in mv] + [x & y == 0 for a_, x in enumerate(mv) for y in mv[:a_]]), logic="QF_BV")
prove("bits 16..20 names never alias a slot name", BoolVal(not set(extra.values()) & set(names)))
mk, k1 = BitVecs("mk k1", 64); H = M["HOST"]; hosts = Int("hosts")
step = lambda m, x: (m | If(And(x == H, m & H != 0), BitVecVal(M["DUPLICATE_HOST"], 64), BitVecVal(0, 64))) | x
isbit = Or([k1 == M[k] for k in ids] + [k1 == (M[k] | M["CUSTOM"]) for k in extra] + [k1 == M["CUSTOM"]])
for k in ("CONTENT_LENGTH", "TRANSFER_ENCODING", "HOST"):
    prove(f"induction: mask bit {k} set <=> such a field was seen", (step(mk, k1) & M[k] != 0) == Or(mk & M[k] != 0, k1 == M[k]), [isbit], "QF_BV")
I = lambda m, n: And(n >= 0, (m & H != 0) == (n >= 1), (m & M["DUPLICATE_HOST"] != 0) == (n >= 2))
prove("induction: DUPLICATE_HOST bit <=> at least two Host fields", I(step(mk, k1), If(k1 == H, hosts + 1, hosts)), [isbit, I(mk, hosts)])

# ---------------------------------------------------------------- slice bounds
print("== head parser bounds ==")
so, eo, p, c, bg, la, en, wn, fi, se = Ints("start endOffset pos colon beg last end winSize first second")
lim = If(eo < p + 32768, eo, p + 32768)
G = [0 <= so, so <= p, eo <= wn, p + 2 <= lim, p < c, c < lim, c + 1 <= bg, bg <= lim, bg <= la, la <= en, en + 2 <= lim]
prove("field offsets ordered, all reads < endOffset <= buffer size", And(p < eo, c < eo, bg < eo, en + 1 < eo, eo <= wn, Implies(la > bg, And(la - 1 >= 0, la - 1 < eo))), G)
prove("next pos = end+2 re-establishes start<=pos<=endOffset", And(so <= en + 2, en + 2 <= eo), G)
prove("request line: buf[second+1..second+10] in bounds", And(se + 1 >= 0, se + 10 < eo), [0 <= so, so < fi, fi + 1 < se, se + 11 <= eo])
prove("tryRequestHead (4096-byte window): UInt16 offsets lossless", And(c - so < 65536, bg - so < 65536, la - so < 65536, en - so < 65536), G + [wn == 4096])
tot = Int("total")
control("parseRequestHeadBytes on a larger caller buffer: UInt16 offset wraps although `total` < 8192 (OWS is not counted)", G + [en - so >= 65536, tot >= (c - p) + 1 + (la - bg), tot < 8192, bg - c > 20000], show=[so, p, c, en])
control("negative control: guard end+1>limit instead of end+2 reads out of bounds", [0 <= en, en + 1 <= eo, en + 1 >= eo])

# ---------------------------------------------------------------- timer (real geometry)
print("== TimerWheel, 64x250ms / 64x16s / overflow ==")
T, X = 250, 64
cur, d1, d2, now = Ints("cur d1 d2 now")
l1 = lambda t: t / X
l2 = lambda t: t / (X * X)
def bucket(cu, d):
    t = d / T
    return If(t <= cu, cu % X, If(l1(t) == l1(cu), t % X, If(l2(t) == l2(cu), 64 + l1(t) % X, IntVal(128))))
nn = [cur >= 0, d1 >= 0, d2 >= 0, now >= 0]; bb = bucket(cur, d1); nt = now / T
prove("bucketFor in 0..128, never the 255 unarmed tag", And(bb >= 0, bb <= 128), nn)
prove("nothing lands in an L0 bucket below the cursor", Implies(bb < 64, bb >= cur % X), nn)
prove("nothing lands in an L1 bucket at or below the cursor's own", Implies(And(bb >= 64, bb < 128), bb - 64 > l1(cur) % X), nn)
prove("lower bucket => strictly earlier due (first bucket holds the minimum)", Implies(bb < bucket(cur, d2), d1 < d2), nn)
bt = l1(cur) * X + bb; b1 = l2(cur) * X + (bb - 64)
prove("L0 passed bucket: bTick < nowTick => due (popHead is sound)", Implies(And(bb < 64, bt < nt), d1 <= now), nn)
prove("L0 future bucket: bTick > nowTick => not due (None is complete)", Implies(And(bb < 64, bb != cur % X, bt > nt), d1 > now), nn)
prove("L1 passed bucket: bL1 < nowL1 => due", Implies(And(bb >= 64, bb < 128, b1 < l1(nt)), d1 <= now), nn)
prove("L1 future bucket: bL1 > nowL1 => not due", Implies(And(bb >= 64, bb < 128, b1 > l1(nt)), d1 > now), nn)
prove("overflow with nowL2 <= curL2 => not due", Implies(And(bb == 128, l2(nt) <= l2(cur)), d1 > now), nn)
prove("L1 cascade lands in L0 (progress, terminates)", Implies(And(bb >= 64, bb < 128), bucket(b1 * X, d1) < 64), nn)
prove("overflow cascade: entries with dueL2 <= nowL2 leave overflow", Implies(And(bb == 128, l2(d1 / T) <= l2(nt)), bucket(l2(nt) * X * X, d1) < 128), nn)
prove("idle advance cur:=nowTick keeps an L1 entry's bucket", Implies(And(bb >= 64, bb < 128, b1 > l1(nt), nt >= cur), bucket(nt, d1) == bb), nn)
prove("idle advance cur:=nowTick keeps an overflow entry's bucket", Implies(And(bb == 128, l2(d1 / T) > l2(nt), nt >= cur), bucket(nt, d1) == 128), nn)
prove("idle advance cur:=bTick within L0 keeps same-page buckets", Implies(And(bb < 64, bb != cur % X, d2 >= d1), bucket(d1 / T, d2) == bucket(cur, d2)), nn + [bucket(cur, d2) >= bb])
prove("speculative rewind: an overflow entry stays overflow", Implies(And(bb == 128, nt < cur), bucket(nt, d1) == 128), nn)
control("without the speculative rewind, entries of different ticks share the cursor bucket (rewind restores resolution)", nn + [nt < cur, d1 / T < cur, d2 / T == cur, bucket(cur, d1) == bucket(cur, d2)])
control("in-batch order: two due timers in one L0 bucket can pop in arm order, not due order", nn + [bucket(cur, d1) == bucket(cur, d2), d1 > d2, d1 <= now, d1 - d2 > 200], show=[d1, d2, now])
ns0, dl, fire = Ints("armNs delayNs fireNs"); MS = 10**6
due = ns0 / MS + (dl + MS - 1) / MS
prove("arm(): a timer is never early by 1 ms or more", fire - ns0 > dl - MS, [ns0 >= 0, dl > 0, fire >= 0, fire / MS >= due])
control("arm(): floor(now)+ceil(delay) does allow firing up to <1 ms early", [ns0 >= 0, dl > 0, fire / MS >= due, fire - ns0 < dl], show=[ns0, dl, fire])

print("== Date cache ==")
days, era = Ints("days era")
prove("weekday and civil date repeat every 146097 days (era exhaustively checked in the runner)", And((days + 146097 + 4) % 7 == (days + 4) % 7, (days + 146097 + 719468) % 146097 == (days + 719468) % 146097, (days + 146097 + 719468) / 146097 == (days + 719468) / 146097 + 1), [days >= 0])
print(f"SMT-SUMMARY proved={N['proved']} controls={N['control']} failed={N['bad']} z3={get_version_string()} time={time.process_time():.2f}s")
sys.exit(1 if N["bad"] else 0)
