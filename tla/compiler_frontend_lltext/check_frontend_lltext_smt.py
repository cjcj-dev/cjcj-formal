#!/usr/bin/env python3
"""Quantifier-free verification conditions. Negated theorems must be UNSAT."""
import z3 as z


def query(label, *constraints, witness=False):
    solver = z.Solver()
    solver.set(timeout=15000)
    solver.add(*constraints)
    result = solver.check()
    expected = z.sat if witness else z.unsat
    if result != expected:
        detail = solver.reason_unknown() if result == z.unknown else solver.model() if result == z.sat else ""
        raise AssertionError(f"{label}: expected {expected}, got {result} {detail}")
    print(f"[{'CONTROL' if witness else 'SMT'}] {result} {label}")


def frontend():
    # Symbolic request and outcome for *every* stage, including initialization.
    # 15 = sentinel, 16/17/18/19 = native, output CHIR, emit only, CJO.
    r = z.Int("request")
    lower = z.Bool("lowering")
    domain = z.And(0 <= r, r <= 19)
    end = z.If(r < 15, r, z.If(r == 15, 14, z.If(r == 19, 11, 12)))
    ids = range(-1, 15)
    ok = {i: z.Bool(f"return_{i}") for i in ids}
    diag = {i: z.Bool(f"error_{i}") for i in ids}
    bad = {i: z.Or(z.Not(ok[i]), diag[i]) for i in ids}

    def dispatch(ignore_diag=False, eager=False, swap=False):
        # Unroll RunPipeline. The branch at index 11 consumes both 11 and
        # 12, even for end == 11. Use the external tail only after CHIR.
        live = z.BoolVal(True)
        calls = {i: [] for i in ids}
        times = {i: z.IntVal(-1) for i in ids}
        tick = 0

        def invoke(i, enabled, force=None):
            nonlocal tick, live
            do = z.And(enabled, live if force is None else force)
            calls[i].append(do)
            times[i] = z.If(do, tick, times[i])
            live = z.And(live, z.Implies(enabled, ok[i] if ignore_diag else z.Not(bad[i])))
            tick += 1

        invoke(-1, True)
        for i in range(15):
            if i == 11:
                invoke(12, z.And(lower, end >= 11))
            if i == 12:
                invoke(i, z.And(z.Not(lower), end >= 12))
            else:
                invoke({4: 6, 6: 4}.get(i, i) if swap else i, end >= i)
        compiled = live
        invoke(13, r == 16)
        invoke(14, z.Or(r == 16, r == 17), compiled if eager else None)
        return {i: z.Or(calls[i]) for i in ids}, times, live, calls

    ran, when, success, sites = dispatch()
    # Independent declarative specification by phase, not by dispatch site.
    want = {i: z.BoolVal(True) if i < 0 else end >= i for i in ids}
    want[12] = z.Or(end >= 12, z.And(lower, end == 11))
    want[13] = z.Or(end >= 13, r == 16)
    want[14] = z.Or(end >= 14, r == 16, r == 17)
    rank = {i: z.IntVal(i) for i in ids}
    rank[11], rank[12] = z.If(lower, 12, 11), z.If(lower, 11, 12)
    complete, halt, ordered = [], [], []
    for i in ids:
        earlier = [z.And(want[j], rank[j] < rank[i], bad[j]) for j in ids if j != i]
        complete.append(ran[i] == z.And(want[i], z.Not(z.Or(earlier))))
        ordered.append(z.AtMost(*sites[i], 1))
        for j in ids:
            if i != j:
                both = z.And(ran[i], ran[j])
                ordered.append(z.Implies(both, (when[i] < when[j]) == (rank[i] < rank[j])))
                halt.append(z.Not(z.And(both, bad[i], when[i] < when[j])))
    query("exact requested prefix and lowering exception", domain, z.Not(z.And(complete)))
    query("unique dispatch and pairwise order including macro, sema, CHIR", domain, z.Not(z.And(ordered)))
    query("strict gate stops at first false return or error diagnostic", domain, z.Not(z.And(halt)))
    query("success iff all requested stages are clean", domain,
          success != z.And([z.Implies(want[i], z.Not(bad[i])) for i in ids]))
    # Source guard properties, without assuming that every diagnostic yields false.
    src, clocks, source_result, _ = dispatch(ignore_diag=True, eager=True)
    query("source RunPipeline false return halts all later core calls", domain, r <= 15,
          z.Or([z.And(src[i], z.Not(ok[i]), src[j], clocks[i] < clocks[j])
                for i in ids for j in ids if i != j]))
    query("source tool never returns success after codegen failure",
          r == 16, src[13], z.Not(ok[13]), source_result)
    # FullCompileStrategy with a nonempty source package. MacroExpand uses
    # a delta, RunRealSema checks the absolute count. No cancellation or
    # counter wrap between the two observations.
    before, after, final = z.Ints("before_macro after_macro after_sema")
    counts = z.And(0 <= before, before <= after, after <= final)
    macro_hook, strategy, sema_hook = z.Bools("macro_hook strategy sema_hook")
    macro_ok = z.And(before == after, macro_hook)
    sema_ok = z.And(strategy, final == 0, sema_hook)
    query("new counted macro error prevents AST diff", counts, after > before, macro_ok)
    query("full sema rejects outstanding errors before CHIR", counts, macro_ok,
          sema_ok, z.Or(before > 0, after > 0, final > 0))
    query("preexisting diagnostics can cross a delta-only macro gate",
          counts, before > 0, macro_ok, witness=True)
    query("source tool calls save after failed codegen", r == 16, src[13], z.Not(ok[13]), src[14], witness=True)
    query("return-only gate admits parse diagnostics", r == 1, src[1], ok[1], diag[1],
          z.Not(success), z.Not(diag[-1]), z.Not(diag[0]), witness=True)
    flipped, t, _, _ = dispatch(swap=True)
    query("mutant sema before macro", domain, flipped[4], flipped[6], t[6] < t[4], witness=True)


def codec():
    # Lists of bytes, not Unicode strings. Prove structural induction over an
    # arbitrary suffix by unfolding the decoder once. D is uninterpreted beyond
    # the induction hypotheses, so these checks impose no string length bound.
    byte = z.BitVecSort(8)
    L = z.Datatype("Bytes")
    L.declare("nil")
    L.declare("cons", ("head", byte), ("tail", L))
    L = L.create()
    nil, cons, head, tail = L.nil, L.cons, L.head, L.tail
    D = z.Function("decode_suffix", L, L)
    x, y = z.BitVecs("x y", 8)
    xs, ys, tx, ty = z.Consts("xs ys encoded_xs encoded_ys", L)
    quote, slash = 34, 92

    def between(b, lo, hi):
        return z.And(z.UGE(b, lo), z.ULE(b, hi))

    def clean(b):
        return z.And(between(b, 32, 126), b != quote, b != slash)

    def first(b):
        return z.Or(between(b, 65, 90), between(b, 97, 122), *[b == c for c in b'-$._'])

    def legal(b):
        return z.Or(first(b), between(b, 48, 57))

    def hexchar(n):
        return z.If(z.ULT(n, 10), n + 48, n + 55)

    def unhex(c):
        return z.If(between(c, 48, 57), c - 48, c - 65 + 10)

    def emit(b, rest, broken=False):
        hi = hexchar(z.LShR(b, 4))
        lo = hexchar(z.LShR(b, 4) if broken else b & 15)
        return z.If(clean(b), cons(b, rest), cons(slash, cons(hi, cons(lo, rest))))

    def step(w):
        # The closing quote terminates the quoted payload. Valid encodings
        # never present a dangling slash, invalid digit, or embedded raw quote.
        c = head(w)
        hi, lo = head(tail(w)), head(tail(tail(w)))
        return z.If(z.Or(w == nil, c == quote), nil,
                    z.If(c == slash, cons((unhex(hi) << 4) | unhex(lo), D(tail(tail(tail(w))))),
                         cons(c, D(tail(w)))))

    def decode_name(w):
        return step(z.If(head(w) == quote, tail(w), w))

    def name(b, rest, encoded_rest, more_legal):
        # encoded_rest ends with the closing quote in this branch.
        plain = z.And(legal(b), z.Not(between(b, 48, 57)), more_legal)
        return z.If(plain, cons(b, rest), cons(quote, emit(b, encoded_rest)))

    empty_name = cons(quote, cons(quote, nil))
    query("Escape and QuoteName empty bases",
          z.Or(step(nil) != nil, decode_name(empty_name) != nil))
    digits = [hexchar(z.LShR(x, 4)), hexchar(x & 15)]
    query("wire alphabet and clean fast path", z.Or(
        z.And(legal(x), z.Not(clean(x))),
        z.And(legal(x), z.Not(between(x, 48, 57))) != first(x),
        z.And(clean(x), emit(x, tx) != cons(x, tx)),
        *[z.Not(z.Or(between(c, 48, 57), between(c, 65, 70))) for c in digits]))
    query("Escape round-trip induction step", D(tx) == xs,
          step(emit(x, tx)) != cons(x, xs))
    query("Escape prefix code even with unrelated following bytes", x != y, emit(x, tx) == emit(y, ty))
    # The plain branch uses D(xs) = xs for a suffix of legal bytes. This
    # follows by induction from the clean fast path and the next lemma.
    query("plain suffix induction step", legal(x), D(xs) == xs, step(cons(x, xs)) != cons(x, xs))
    px, py, ex, ey = z.Bools("legal_tail_x legal_tail_y empty_x empty_y")
    nx, ny = name(x, xs, tx, px), name(y, ys, ty, py)
    query("QuoteName round-trip induction step", D(tx) == xs, z.Implies(px, D(xs) == xs),
          decode_name(nx) != cons(x, xs))
    # Pairwise induction. For equal nonempty encodings, suffixes with
    # the same encoding must represent the same source. Include nil vs cons.
    different = z.If(ex, nil, cons(x, xs)) != z.If(ey, nil, cons(y, ys))
    query("Escape injectivity", different, z.Implies(tx == ty, xs == ys),
          z.If(ex, nil, emit(x, tx)) == z.If(ey, nil, emit(y, ty)))
    query("QuoteName injectivity across plain, quoted and empty names", different,
          z.Implies(tx == ty, xs == ys),
          z.If(ex, empty_name, nx) == z.If(ey, empty_name, ny))
    query("mutant duplicates high nibble", x != y, emit(x, nil, True) == emit(y, nil, True), witness=True)
    # Mutate the identifier character class to admit a raw double quote.
    mutant_plain = z.And(z.Or(first(x), x == quote), z.Or(legal(y), y == quote))
    query("mutant raw quote collides with empty quoted name", mutant_plain,
          cons(x, cons(y, nil)) == empty_name, witness=True)


def constants():
    # Source masks before rendering and sign extends only on request for i>64.
    raw = z.BitVec("raw", 64)
    sign = z.Bool("signExtend")
    failures = []
    for width in range(1, 65):
        mask = (1 << width) - 1
        top = 1 << (width - 1)
        signed = ((raw & mask) ^ top) - top
        expected = z.SignExt(64 - width, z.Extract(width - 1, 0, raw))
        failures.append(signed != expected)
    query("LLContext.Signed for all widths 1..64", z.Or(failures))
    wide = z.If(z.And(sign, raw < 0), z.SignExt(64, raw), z.ZeroExt(64, raw))
    query("i128 negative-wide and unsigned rendering", wide != z.If(sign, z.SignExt(64, raw), z.ZeroExt(64, raw)))


def main():
    frontend()
    codec()
    constants()


if __name__ == "__main__":
    main()
