#!/usr/bin/env python3
"""Local inductive obligations for stdx. No Cangjie execution or external services."""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
try:
    import z3 as z
except ModuleNotFoundError:
    # Preinstalled solver in the formal workspace, outside the default interpreter.
    sys.path.extend(map(str, Path("/tmp/cjcj_ext_tools/v/lib").glob("python*/site-packages")))
    import z3 as z

MAX = (1 << 63) - 1
I, B, S = z.IntSort(), z.BoolSort(), z.StringSort()


def check(name, assumptions, goal=None):
    """Require a feasible domain and refute the negation. No timeout counts as proof."""
    solver = z.Solver()
    solver.set(timeout=15000)
    solver.add(*assumptions)
    result = solver.check()
    if result != z.sat:
        raise RuntimeError(f"{name}: infeasible or unknown ({result}, {solver.reason_unknown()})")
    if goal is None:
        print(f"[SAT] {name}")
        return
    solver.add(z.Not(goal))
    result = solver.check()
    if result != z.unsat:
        info = solver.model() if result == z.sat else solver.reason_unknown()
        raise RuntimeError(f"{name}: {result} {info}")
    print(f"[UNSAT] {name}")


def tree_sort(name):
    # Nil/cons and empty/field are the list spines of sequences and structs.
    t = z.Datatype(name)
    t.declare("null")
    t.declare("boolean", ("b", B))
    t.declare("integer", ("i", z.BitVecSort(64)))
    t.declare("floating", ("bits", z.BitVecSort(64)))
    t.declare("string", ("text", S))
    t.declare("nil")
    t.declare("cons", ("item", t), ("tail", t))
    t.declare("empty")
    t.declare("field", ("key", S), ("value", t), ("rest", t))
    return t.create()


def conversion(src, dst, rec, x):
    # One unfolding, recursive calls abstracted by rec. No decimal text step.
    return z.If(src.is_boolean(x), dst.boolean(src.b(x)),
           z.If(src.is_integer(x), dst.integer(src.i(x)),
           z.If(src.is_floating(x), dst.floating(src.bits(x)),
           z.If(src.is_string(x), dst.string(src.text(x)),
           z.If(src.is_nil(x), dst.nil,
           z.If(src.is_cons(x), dst.cons(rec(src.item(x)), rec(src.tail(x))),
           z.If(src.is_empty(x), dst.empty,
           z.If(src.is_field(x), dst.field(src.key(x), rec(src.value(x)), rec(src.rest(x))),
                dst.null))))))))


def data_model():
    dm, js = tree_sort("DataModel"), tree_sort("JsonValue")
    enc = z.Function("toJson", dm, js)
    dec = z.Function("fromJson", js, dm)
    # Structural induction on finite values in a common key order. Object
    # enumeration can be permuted by adjacent swaps (separate lemma below).
    for a, b, f, g in [(dm, js, enc, dec), (js, dm, dec, enc)]:
        x = z.Const("node", a)
        ih = []
        for kind, children in [(a.is_cons, (a.item, a.tail)), (a.is_field, (a.value, a.rest))]:
            ih.extend(z.Implies(kind(x), g(f(get(x))) == get(x)) for get in children)
        y = conversion(a, b, f, x)
        check(f"{a} structural round trip, five leaves and both spines", ih,
              conversion(b, a, g, y) == x)

    k, l, q = z.Strings("k l query")
    v, w = z.Consts("v w", js)
    m = z.Array("fields", S, js)
    ab = z.Store(z.Store(m, k, v), l, w)
    ba = z.Store(z.Store(m, l, w), k, v)
    check("unique field swaps preserve all lookups", [k != l],
          z.And(ab == ba, ab[k] == v, ab[l] == w,
                z.Implies(z.And(q != k, q != l), ab[q] == m[q])))
    check("duplicate exposed fields: last put differs from first get",
          [k == l, v != w, ab[k] != v])
    # Sparse first-occurrence index: -1 means absent. addIfAbsent and
    # replacement must preserve the inverse relation for any existing field.
    n, j = z.Ints("size j")
    idx = z.Array("idx", S, I)
    keys = z.Array("names", I, S)
    pos = z.If(idx[k] < 0, n, idx[k])
    new_idx = z.If(idx[k] < 0, z.Store(idx, k, n), idx)
    new_keys = z.Store(keys, pos, k)
    check("DataModelStruct indexed add/replace preserves inverse",
          [n > 8, n < MAX, j >= 0, j < n, idx[keys[j]] == j,
           z.Or(idx[k] == -1, z.And(idx[k] >= 0, idx[k] < n, keys[idx[k]] == k))],
          z.And(new_idx[k] == pos, new_keys[j] == keys[j], new_idx[new_keys[j]] == j,
                pos >= 0, pos < z.If(idx[k] < 0, n + 1, n)))


def exact_integer_cases(fp):
    # Split on bit length so the solver need not discover normalization
    # shifts. For length n>0, enumerate the leading 1 and leave every
    # trailing bit and the sign symbolic. These cases partition |x| < 2^p.
    sign = z.Bool("negative")
    for n in range(fp.sbits() + 1):
        mag = z.BitVecVal(int(n > 0), 64) if n <= 1 else z.Concat(
            z.BitVecVal(1, 65 - n), z.BitVec("suffix", n - 1))
        v = z.If(sign, -mag, mag)
        f = z.fpSignedToFP(z.RNE(), v, fp)
        back = z.fpToSBV(z.RTZ(), f, z.BitVecSort(64))
        solver = z.Solver()
        solver.set(timeout=15000)
        # Bound the result as well: fpToSBV is unspecified out of range.
        bound = z.FPVal(1 << fp.sbits(), fp)
        solver.add(z.Or(z.fpIsNaN(f), z.fpIsInf(f), z.fpGEQ(z.fpAbs(f), bound), back != v))
        result = solver.check()
        if result != z.unsat:
            detail = solver.model() if result == z.sat else solver.reason_unknown()
            raise RuntimeError(f"{fp} bit length {n}: {result} {detail}")
    print(f"[UNSAT] {fp} accepted integers convert exactly ({fp.sbits()+1} bit lengths)")


def numbers():
    x = z.BitVec("carrier", 64)
    for bits in (8, 16, 32, 64):
        low = z.Extract(bits - 1, 0, x)
        signed = z.SignExt(64 - bits, low)
        unsigned = z.ZeroExt(64 - bits, low)
        half = 1 << (bits - 1)
        # Checked Cangjie casts. UInt64 additionally needs a nonnegative
        # signed carrier (for both serialization and deserialization).
        check(f"Int{bits}/UInt{bits} exact representability and overflow", [], z.And(
            (signed == x) == z.And(x >= -half, x <= half - 1),
            z.And(unsigned == x, x >= 0) == z.And(x >= 0, z.ULE(x, 2*half - 1))))
    for fp, maximum in [(z.Float16(), 2047), (z.Float32(), 16777215),
                        (z.Float64(), 9007199254740991)]:
        safe = z.Not(z.Or(x > maximum, x < -maximum))
        check(f"checkSafeIntRange {fp} symmetric guard", [],
              safe == z.ULT(z.If(x < 0, -x, x), 1 << fp.sbits()))
        exact_integer_cases(fp)
        if fp != z.Float64():
            a = z.FP("small", fp)
            wide = z.fpToFP(z.RNE(), a, z.Float64())
            narrow = z.fpToFP(z.RNE(), wide, fp)
            check(f"{fp} widen/narrow preserves value, signed zero and NaN class", [],
                  z.If(z.fpIsNaN(a), z.fpIsNaN(narrow), narrow == a))
            check(f"finite Float64 can narrow to {fp} infinity",
                  [z.fpIsInf(z.fpToFP(z.RNE(), z.FPVal(1e100, z.Float64()), fp))])
    f = z.fpBVToFP(x, z.Float64())
    exp_max = z.Extract(62, 52, x) == 2047
    frac_zero = z.Extract(51, 0, x) == 0
    check("JSON text guard rejects all NaNs and both infinities", [],
          z.And(z.fpIsNaN(f) == z.And(exp_max, z.Not(frac_zero)),
                z.fpIsInf(f) == z.And(exp_max, frac_zero),
                z.Or(z.fpIsNaN(f), z.fpIsInf(f)) == exp_max))


def effects():
    # Induction for one token in an arbitrary table. Every alias addresses
    # the same slot. Claim precedes callback (including resume throwing).
    live = z.Array("live", I, B)
    uses = z.Array("uses", I, I)
    t, other = z.Ints("token other")
    attempt = z.Bool("attempt")
    take = z.And(attempt, live[t])
    after = z.Store(live, t, z.If(take, False, live[t]))
    count = z.Store(uses, t, uses[t] + z.If(take, 1, 0))
    check("one-shot induction, alias retry and unrelated tokens",
          [other != t, uses[t] == z.If(live[t], 0, 1)],
          z.And(count[t] == z.If(after[t], 0, 1), count[t] <= 1,
                z.Implies(attempt, z.Not(after[t])),
                after[other] == live[other], count[other] == uses[other]))
    check("negative control: claim after reentry permits two resumes",
          [live[t], z.If(live[t], 1, 0) + z.If(live[t], 1, 0) > 1])

    # Symbolic most-recent matching case across three arbitrary frames.
    eligible = [z.Bool(f"accept_{p}") for p in range(12)]
    selected = z.IntVal(-1)
    for p, matches in enumerate(eligible):
        selected = z.If(matches, p, selected)
    check("extra reversed, second, first, then parent or default", [],
          z.And((selected == -1) == z.Not(z.Or(*eligible)),
                *[z.And(z.Implies(h, selected >= p), z.Implies(selected == p, h))
                  for p, h in enumerate(eligible)]))
    tls = z.Array("active", I, I)
    thread, peer, d, owner, height, logged = z.Ints("thread peer d owner height logged")
    started = z.Store(tls, thread, d + 1)
    masked = z.Store(started, thread, owner - 1)
    restored = z.Store(masked, thread, started[thread])
    finalizer = z.Store(restored, thread, tls[thread])
    check("frame start, mask, finally restore and thread isolation",
          [thread != peer, tls[thread] == d, d >= 0, owner >= 1, owner <= d + 1],
          z.And(masked[thread] < owner, masked[thread] >= 0,
                masked[peer] == tls[peer], restored == started, finalizer == tls))
    log = z.Array("deferred", I, I)
    j = z.Int("earlier")
    update = z.Store(log, logged, d)
    check("unwind induction: pop before finalizer, strict LIFO",
          [height == logged + d, logged >= 0, d > 0,
           z.Implies(z.And(j >= 0, j < logged), log[j] == height - j)],
          z.And(d - 1 >= 0, d - 1 + logged + 1 == height,
                z.Implies(z.And(j >= 0, j <= logged), update[j] == height - j),
                z.Implies(d == 1, logged + 1 == height)))


def intern():
    c, n, p, a, b, h = z.Ints("cap n pending a b home")
    def configure(old, requested):
        return z.If(z.And(old == 0, requested > 0), requested, old)

    first = z.Bool("a_first")
    published = z.If(first, configure(configure(0, a), b), configure(configure(0, b), a))
    check("config CAS publishes exactly the first positive capacity",
          [a > 0, b > 0, a != b], z.And(published == z.If(first, a, b),
                                        configure(published, c) == published))
    hit = z.Bool("hit")
    size = z.If(hit, n, n + 1)
    pre = [c > 0, p >= 0, n >= 0, n <= c + p]
    check("put registers a pending spool", pre, size <= c + p + 1)
    # At a size sample <= cap retire directly; otherwise retain the
    # obligation until release. Other puts/releases may intervene.
    release = z.Bool("release")
    post = z.If(release, z.If(n < 2, 0, n - 2), n)
    check("chunk-2 spool preserves transient bound and quiescent capacity",
          pre + [p >= 1, z.Or(release, n <= c)],
          z.And(post >= 0, post <= c + p - 1, z.Implies(p == 1, post <= c)))
    # Abstract HashMap contract, no assumption about std.collection's layout.
    # Linear probe offsets are normalized once because h + a < 2*c.
    def probe(i):
        return z.If(i >= c - h, i - (c - h), h + i)
    check("abstract probe permutation, wraparound and termination",
          [c > 0, c <= MAX, h >= 0, h < c, a >= 0, a < c, b >= 0, b < c],
          z.And(probe(a) >= 0, probe(a) < c, (probe(a) == probe(b)) == (a == b),
                c - (a + 1) >= 0, c - (a + 1) < c - a))
    check("abstract signed hash normalization", [c > 0, c <= MAX, h > -c, h < c],
          z.And(z.If(h < 0, h + c, h) >= 0, z.If(h < 0, h + c, h) < c))


def fuzz():
    off, rem, count, total, i, w, peek = z.Ints("offset remaining count total i width peek")
    pre = [total == off + rem, off >= 0, rem >= 0, total <= MAX]
    for width in (1, 2, 4, 8):
        ok = z.And(count >= 0, count <= rem / width)
        amount = z.If(ok, count * width, 0)
        check(f"slice x{width}: validate before multiply, no wrap, atomic failure",
              pre + [count >= -MAX-1, count <= MAX],
              z.And(ok == z.And(count >= 0, count * width <= rem),
                    off + amount <= total, off + amount >= off, rem - amount >= 0,
                    off + amount + (rem - amount) == total,
                    z.Implies(z.Not(ok), z.And(off + amount == off, rem - amount == rem))))
    n = z.If(rem < count * 3, rem, count * 3)
    check("consumeString safe peek domain", pre + [count >= 0, count <= MAX//3],
          z.And(n >= 0, off + n <= total, count*3 <= MAX))
    check("consumeString nonnegative maxLength can overflow before min",
          pre + [count == MAX//3 + 1, rem == 1, count*3 > MAX])
    # data_len bounded so the native signed guard addition itself is representable.
    local = pre + [peek >= 0, peek <= rem, peek <= MAX-3, i >= 0, i < peek,
                   w >= 1, w <= 4]
    j = z.Int("write_index")
    next_i = z.If(i + w > peek, i, i + w)
    check("CJ_fix_to_utf8 truncated tail, clone writes, cursor commit", local,
          z.And(i+w <= MAX, next_i >= i, next_i <= peek,
                z.Implies(z.And(i <= j, j < next_i), z.And(j < peek, off+j < total)),
                off+next_i <= total, rem-next_i >= 0,
                off + next_i + (rem-next_i) == total))
    byte = z.BitVec("byte", 8)
    force = (byte | 128) & 191
    check("ASCII and ForceContinuationByte masks", [],
          z.And(z.ULE(byte & 127, 127), z.UGE(force, 128), z.ULE(force, 191),
                (force & 63) == (byte & 63)))
    check("callback/native copy fits both arrays",
          [total > 0, total <= 2**31-1, total <= rem, i >= 0, i < total],
          z.And(i < rem, i <= MAX, i < 2**32))


if __name__ == "__main__":
    print(f"[Z3] {z.get_version_string()} timeout=15000 ms per query")
    for group in (data_model, numbers, effects, intern, fuzz):
        group()
