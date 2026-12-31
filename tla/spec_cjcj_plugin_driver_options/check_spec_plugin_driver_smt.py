#!/usr/bin/env python3
"""Directional refinement checks over independent relations. No quantified strings."""

import z3 as z

from z3 import And, Or, Not, If

TIMEOUT = 15000
proofs = controls = 0


def solve(label, formula, want):
    s = z.Solver()
    s.set(timeout=TIMEOUT)
    s.add(formula)
    got = s.check()
    if got != want:
        detail = s.model() if got == z.sat else s.reason_unknown()
        raise RuntimeError(f"{label} expected {want}, got {got} {detail}")


def check(name, domain, machine, contract, extra, missing):
    """machine/contract are sets of accepted (input, observation) pairs."""
    global proofs, controls
    for label, left, right, want in (
        ("Soundness", machine, contract, z.unsat),
        ("Completeness", contract, machine, z.unsat),
        ("extra", extra, contract, z.sat),
        ("missing", contract, missing, z.sat),
    ):
        solve(name + " " + label, And(domain, left, Not(right)), want)
    proofs += 2
    controls += 2
    print(f"[SMT] {name}  Soundness UNSAT  Completeness UNSAT  controls SAT/SAT")


def between(x, a, b):
    return And(x >= a, x <= b)


def one(x, *values):
    return Or(*[x == v for v in values])


def bits(values):
    return z.Sum([If(v, 1 << i, 0) for i, v in enumerate(values)])


def sdk():
    flags = z.Bools("generator checker pre post")
    stage, mask, abi, version = z.Ints("stage mask abi version")
    good_name, value_ok = z.Bools("goodName valueOK")
    advertised = bits(flags)
    valid = And(abi == 1, version > 0, good_name, value_ok, mask > 0, mask <= 15)
    selected = Or(*[And(stage == 2**j, (mask / (2**j)) % 2 == 1) for j in range(4)])
    run = And(valid, mask == advertised, selected)
    # Registration set encoded by membership, independently of addition.
    same = And(*[f == ((z.Int2BV(mask, 4) & (1 << j)) != 0) for j, f in enumerate(flags)])
    spec = And(
        abi == 1,
        version >= 1,
        good_name,
        value_ok,
        same,
        Or(*[And(stage == 1 << j, f) for j, f in enumerate(flags)]),
    )
    check(
        "SDK describe, validate and dispatch",
        between(mask, 0, 15),
        run,
        spec,
        And(mask == advertised, selected),
        And(run, stage != 8),
    )
    a, b, c, u, v = z.Ints("priorityA priorityB priorityC first second")
    pr = [a, b, c]
    # Insert each new item after equal priorities. Compute final index by
    # counting how many earlier entries stay left and later ones pass it.
    rank = [
        z.Sum([If(pr[k] <= p if k < j else pr[k] < p, 1, 0) for k in range(3) if k != j])
        for j, p in enumerate(pr)
    ]

    def at(values, j):
        return If(j == 0, values[0], If(j == 1, values[1], values[2]))

    precedes = at(rank, u) < at(rank, v)
    pu, pv = at(pr, u), at(pr, v)
    check(
        "stable priority and CLI tie order",
        And(between(u, 0, 2), between(v, 0, 2), u != v),
        precedes,
        Or(pu < pv, And(pu == pv, u < v)),
        pu <= pv,
        pu < pv,
    )
    kind, val = z.Ints("kind val")
    given, required, known = z.Bools("given required known")
    # val is the resolved value class (bool, int, other).
    accept = And(
        known,
        Not(And(required, Not(given))),
        If(kind == 1, val == 1, If(kind == 2, val == 2, kind == 3)),
    )
    spec = And(known, Or(given, Not(required)), Or(kind == 3, And(kind == val, one(val, 1, 2))))
    check(
        "v2 required option and type",
        between(val, 1, 3),
        accept,
        spec,
        Or(accept, Not(known)),
        And(accept, given),
    )


def registration():
    # Host-side checks also cover non-SDK descriptions with arbitrary masks.
    mask, abi, priority = z.Ints("descriptorMask descriptorAbi priority")
    name, version = z.Bools("nonemptyName nonemptyVersion")
    bad = Or(
        mask <= 0, mask > 15, abi != 1, Not(name), Not(version), priority < -(2**31), priority >= 2**31
    )
    spec = And(one(mask, *range(1, 16)), abi == 1, name, version, between(priority, -(2**31), 2**31 - 1))
    check(
        "descriptor limits and ABI",
        True,
        Not(bad),
        spec,
        Or(Not(bad), mask == 0),
        And(Not(bad), priority != 0),
    )

    # Three registrations. Descriptions remain distinct even when absolute
    # paths are equal. Every same-path registration borrows the first runner.
    a, b, c = z.Ints("abs1 abs2 abs3")
    idx, owner = z.Ints("cliIndex runnerOwner")
    paths = [a, b, c]
    table = z.K(z.IntSort(), 0)
    for j, path in enumerate(paths, 1):
        table = z.Store(table, path, If(table[path] == 0, j, table[path]))
    chosen = If(idx == 1, a, If(idx == 2, b, c))
    actual = owner == table[chosen]
    ref = Or(
        *[
            And(owner == j, path == chosen, *[q != chosen for q in paths[: j - 1]])
            for j, path in enumerate(paths, 1)
        ]
    )
    check(
        "absolute-path runner sharing",
        between(idx, 1, 3),
        actual,
        ref,
        owner == idx,
        And(actual, owner == idx),
    )

    i1, i2, i3, query, key, key2 = z.Ints("id1 id2 id3 queried key key2")
    v1, v2, v3, out = z.Ints("v1 v2 v3 retrieved")
    # Values are opaque, with a distinct presence bit for absent keys.
    present = z.Bool("present")
    ids = [i1, i2, i3]
    keys = [key, key2, key]
    values = [v1, v2, v3]
    seen = False
    val = 0
    for i, k, v in zip(ids, keys, values):
        hit = And(i == query, k == key)
        seen = Or(hit, seen)
        val = If(hit, v, val)
    impl = And(seen, present, out == val)
    matches = [And(i == query, k == key) for i, k in zip(ids, keys)]
    ref = Or(
        *[
            And(present, hit, out == values[j], *[Not(later) for later in matches[j + 1 :]])
            for j, hit in enumerate(matches)
        ]
    )
    check(
        "scoped plugin option last assignment",
        True,
        impl,
        ref,
        Or(impl, And(present, out == v3)),
        And(impl, query == i1),
    )
    inc = z.Bools("inc1 inc2 inc3")
    stages = z.IntVector("stageMask", 3)
    v2s = z.Bools("v2a v2b v2c")
    incr, lower = True, False
    for flag, m, protocol in zip(inc, stages, v2s):
        incr = And(incr, flag)
        lower = Or(lower, And(protocol, (z.Int2BV(m, 4) & 12) != 0))
    observation = z.Int("modeBits")
    expected = bits(
        [Not(Or(*[Not(f) for f in inc])), Or(*[And(p, m >= 4) for p, m in zip(v2s, stages)])]
    )
    actual = observation == bits([incr, lower])
    check(
        "incremental veto and v2 lowering aggregation",
        And(*[between(m, 1, 15) for m in stages]),
        actual,
        observation == expected,
        observation == bits([inc[-1], lower]),
        And(actual, inc[0]),
    )

    # Failure is observed at a hook boundary. Earlier commits remain visible.
    enable = z.Bools("e1 e2 e3 e4")
    fail = z.Bools("fail1 fail2 fail3 fail4")
    clean = True
    calls = []
    for enabled, error in zip(enable, fail):
        calls.append(And(enabled, clean))
        clean = And(clean, Not(And(enabled, error)))
    stage = z.Int("hookOrdinal")
    reaches = Or(*[And(stage == j, called) for j, called in enumerate(calls)])
    required = Or(
        *[
            And(stage == j, enable[j], *[Or(Not(enable[k]), Not(fail[k])) for k in range(j)])
            for j in range(4)
        ]
    )
    check(
        "stop on first enabled hook error",
        True,
        reaches,
        required,
        Or(*[And(stage == j, f) for j, f in enumerate(enable)]),
        And(reaches, stage != 3),
    )


def globs():
    # Literal components 1,2, star 3, globstar 4. Lengths delimit each vector.
    n, m = z.Ints("pkgLen patLen")
    pkg = z.IntVector("pkg", 4)
    pat = z.IntVector("pat", 4)
    dom = And(
        between(n, 1, 4),
        between(m, 0, 4),
        *[between(v, 1, 2) for v in pkg],
        *[between(v, 1, 4) for v in pat],
    )
    row = [True, False, False, False, False]
    matches = [m == 0]  # no constraint
    for i, t in enumerate(pat):
        nxt = [And(t == 4, row[0])]
        for j, literal in enumerate(pkg):
            nxt.append(If(t == 4, Or(row[j + 1], nxt[j]), And(row[j], Or(t == 3, t == literal))))
        row = nxt
        matches += [And(m == i + 1, n == j, row[j]) for j in range(1, 5)]

    # Reference language partitions the entire name into consecutive slices.
    def partitions(i, j):
        if i == 4:
            return And(m == i, n == j)
        alts = [And(m == i, n == j)]
        if j < 4:
            alts.append(And(i < m, Or(pat[i] == 3, pat[i] == pkg[j]), partitions(i + 1, j + 1)))
        alts.append(And(i < m, pat[i] == 4, Or(*[partitions(i + 1, k) for k in range(j, 5)])))
        return Or(*alts)

    impl = Or(*matches)
    check(
        "apply-to whole dotted components",
        dom,
        impl,
        Or(m == 0, partitions(0, 0)),
        Or(impl, pat[0] == pkg[0]),
        And(impl, pat[0] != 4),
    )


def cjo():
    a, b, v, w, k, p, out = z.Ints("keyA keyB valA valB patchKey patchVal loaded")
    imported, reserved, absolute, common, span = z.Bools("imported reserved absolute common span")
    dom = And(a != b, one(k, a, b))
    writable = Not(Or(imported, reserved))
    va, vb = If(And(writable, k == a), p, v), If(And(writable, k == b), p, w)
    first, second = If(a < b, a, b), If(a < b, b, a)
    lo, hi = If(a < b, va, vb), If(a < b, vb, va)
    q = z.Int("lookup")
    impl = Or(And(q == first, out == lo), And(q == second, out == hi))
    original = Or(And(q == a, out == v), And(q == b, out == w))
    oracle = If(Or(q != k, imported, reserved), original, out == p)
    check(
        "CJO sorted key/value offsets, imported and reserved guards",
        dom,
        impl,
        oracle,
        Or(impl, And(q == k, out == p)),
        And(q == first, out == lo),
    )
    normalize = And(Not(absolute), Not(common), span)
    check(
        "span/annotations path policy",
        True,
        normalize,
        Not(Or(absolute, common, Not(span))),
        span,
        And(normalize, imported),
    )
    width, slot = z.Ints("width slot")
    check(
        "FlatBuffer declaration vtable slot",
        width == 2,
        slot == 4 + 21 * width,
        slot == 46,
        one(slot, 44, 46),
        slot == 48,
    )


def worker():
    j, b, n = z.Ints("jsonBytes binaryBytes frameBytes")
    same, parse = z.Bools("replyIdOK parseOK")
    J, B = 1 << 24, 1 << 28
    valid = And(same, parse, j <= J, j <= n - 4, b <= B, b <= n - j - 8, n == 8 + j + b)
    expected = And(parse, same, n == j + b + 8, between(j, 0, J), between(b, 0, B))
    check(
        "worker correlation and exact two-field frame",
        And(j >= 0, b >= 0, n >= 0),
        valid,
        expected,
        And(parse, n == 8 + j + b, j <= J, b <= B),
        And(valid, b < B),
    )
    header = z.BitVec("header", 32)
    decoded = sum(z.ZeroExt(24, z.Extract(i + 7, i, header)) << i for i in range(0, 32, 8))
    check(
        "SDK little-endian length cap",
        True,
        z.ULE(decoded, J),
        z.ULT(header, J + 1),
        decoded <= J,
        z.ULT(decoded, J),
    )
    desc, core, eh, failed, wasmtime, node = z.Bools("desc core eh failed wasmtime node")
    use_node = And(core, node, If(wasmtime, And(failed, desc, eh), True))
    spec = And(node, core, Or(Not(wasmtime), And(desc, eh, failed)))
    check(
        "describe-only Wasmtime fallback",
        True,
        use_node,
        spec,
        And(core, node),
        And(use_node, Not(wasmtime)),
    )
    keep = z.Bool("persistent")
    events = z.IntVector("event", 3)
    pid, seq, starts = 0, 0, 0
    for e in events:
        starts = starts + If(And(e != 4, pid == 0), 1, 0)
        live = And(keep, e == 1)
        pid, seq = If(live, starts, 0), If(live, seq + 1, 0)
    a, b, c = events
    count = z.Sum(
        If(a != 4, 1, 0),
        If(And(b != 4, Or(Not(keep), a != 1)), 1, 0),
        If(And(c != 4, Or(Not(keep), b != 1)), 1, 0),
    )
    run = If(And(keep, c == 1), If(b == 1, If(a == 1, 3, 2), 1), 0)
    P, S, L = z.Ints("pid seq launches")
    observed = And(P == pid, S == seq, L == starts)
    ref = And(L == count, S == run, P == If(run > 0, count, 0))
    check(
        "Node reuse, timeout, failure, close and restart",
        And(*[between(e, 1, 4) for e in events]),
        observed,
        ref,
        Or(observed, And(P == 1, c == 3)),
        And(observed, S < 2),
    )


def cli():
    # Each byte maps to legal name, colon, equals or other. The value is opaque.
    chars = z.IntVector("byte", 7)
    n = z.Int("length")
    dom = And(between(n, 0, 7), *[between(c, 0, 3) for c in chars])

    def first(code):
        pos = -1
        for j in reversed(range(7)):
            pos = If(And(j < n, chars[j] == code), j, pos)
        return pos

    i, k = first(1), first(2)
    names = And(*[z.Implies(And(j < k, j != i), c == 0) for j, c in enumerate(chars)])
    ok = And(i > 0, k > i + 1, k != n - 1, names)
    grammar = Or(
        *[
            And(
                r + 1 < n,
                chars[colon] == 1,
                chars[r] == 2,
                *[chars[j] == 0 for j in range(r) if j != colon],
            )
            for colon in range(1, 5)
            for r in range(colon + 2, 6)
        ]
    )
    check(
        "plugin-option first delimiters and nonempty value",
        dom,
        ok,
        grammar,
        And(i > 0, k > i + 1, names),
        And(ok, k == n - 2),
    )
    # Tokenizer classification (FLAG, SEPARATED, FLAG_WITH_ARG, unknown)
    kind, consume = z.Ints("flagKind consumed")
    joined, following, stop = z.Bools("joined following afterDashDash")
    partial = And(kind == 1, Not(joined))
    impl = If(
        stop,
        consume == 0,
        And(
            kind < 3,
            Or(kind != 0, Not(joined)),
            Or(Not(partial), following),
            consume == If(partial, 2, 1),
        ),
    )
    ref = Or(
        And(stop, consume == 0),
        And(Not(stop), consume == 1, Or(And(kind == 0, Not(joined)), kind == 2, And(kind == 1, joined))),
        And(Not(stop), kind == 1, Not(joined), following, consume == 2),
    )
    check(
        "CLI value consumption and --",
        between(kind, 0, 3),
        impl,
        ref,
        Or(impl, kind == 3),
        And(impl, consume != 2),
    )


def target():
    # Wasm spellings wasi/wasip1/wasip2/wasip3/js -> OS 5/5/6/7/8.
    sys, parts, os_, llvm = z.Ints("system parts os llvm")
    unknown = z.Bool("unknownVendor")
    wasm = And(
        Or(parts == 2, And(parts == 3, unknown)),
        between(sys, 0, 4),
        os_ == If(sys < 2, 5, sys + 4),
        llvm == If(os_ == 7, 6, If(os_ == 8, 0, os_)),
    )
    rows = [(5, 5), (5, 5), (6, 6), (7, 6), (8, 0)]
    lang = And(
        Or(parts == 2, And(unknown, parts == 3)),
        Or(*[And(sys == j, os_ == s, llvm == effective) for j, (s, effective) in enumerate(rows)]),
    )
    check(
        "Wasm OS and effective LLVM target",
        True,
        wasm,
        lang,
        Or(wasm, And(parts == 3, sys == 4)),
        And(wasm, sys != 1),
    )
    # Token classes x86, aarch64, arm64, arm, other; Linux/Windows/w64.
    a, s, arch, system = z.Ints("a s arch system")
    native = And(
        between(a, 1, 4), between(s, 1, 3), arch == If(a == 3, 2, a), system == If(s == 3, 2, s)
    )
    table = And(
        Or(And(a == 1, arch == 1), And(one(a, 2, 3), arch == 2), And(a == 4, arch == 4)),
        Or(And(s == 1, system == 1), And(one(s, 2, 3), system == 2)),
    )
    check("native arch and OS aliases", True, native, table, Or(native, a == 0), And(native, a != 3))
    api = z.Int("androidAPI")
    check(
        "explicit decimal Android API",
        True,
        Not(Or(api < 23, api > 10000)),
        between(api, 23, 10000),
        api >= 23,
        between(api, 24, 10000),
    )
    root, result = z.Ints("root result")
    comp, mac, has_sdk = z.Bools("component apple sdk")
    dom = And(between(root, 0, 2), Not(And(comp, mac)))
    resolved = And(
        Not(And(comp, root == 2)), result == If(And(root != 1, mac, has_sdk), 2, If(root == 1, 1, 0))
    )
    ref = Or(
        And(root == 1, result == 1),
        And(
            root != 1,
            Or(root == 0, Not(comp)),
            Or(And(mac, has_sdk, result == 2), And(Or(Not(mac), Not(has_sdk)), result == 0)),
        ),
    )
    check(
        "sysroot explicit, SDK, default or invalid",
        dom,
        resolved,
        ref,
        Or(resolved, And(root == 2, result == 0)),
        And(resolved, result != 2),
    )
    threads, async_, jsasset = z.Bools("threads asyncFlag jsAsset")
    valid = And(
        Or(os_ == 7, Not(async_)),
        Or(os_ >= 5, Not(threads)),
        Not(And(one(os_, 6, 7), threads)),
        Or(Not(jsasset), os_ == 8),
    )
    spec = And(
        z.Implies(threads, one(os_, 5, 8)), z.Implies(async_, os_ == 7), z.Implies(jsasset, os_ == 8)
    )
    check(
        "target feature gates",
        between(os_, 1, 8),
        valid,
        spec,
        Or(valid, threads),
        And(valid, Not(async_)),
    )


def pipeline():
    mode, ct, result = z.Ints("mode compileTarget effective")
    exp = z.Bool("experimental")
    # exe, staticlib, dylib, cjo, chir, obj. ct=0 means unspecified.
    dom = between(ct, 0, 3)
    parsed = And(
        between(mode, 0, 5),
        Or(exp, Not(one(mode, 3, 4))),
        result == If(mode == 5, If(ct == 0, 1, ct), 0),
    )
    spec = Or(
        And(one(mode, 0, 1, 2), result == 0),
        And(exp, one(mode, 3, 4), result == 0),
        And(mode == 5, Or(And(ct == 0, result == 1), And(ct > 0, result == ct))),
    )
    check(
        "output type, experimental gate and obj default",
        dom,
        parsed,
        spec,
        Or(parsed, And(mode == 6, result == 0)),
        And(parsed, mode != 5),
    )
    emit, obs = z.Ints("emit events")
    lower = z.Bool("lower")
    # bit order early save, CHIR, optimize, late save, codegen, toolchain
    dom = And(between(mode, 0, 5), between(emit, 0, 2), z.Implies(one(mode, 3, 4), emit == 0))
    chir = Or(mode != 3, lower)
    optimize = And(chir, mode != 4, emit != 1)
    native = And(chir, mode != 3, mode != 4, emit == 0)
    late = Or(lower, mode == 4)
    model = bits([Not(late), chir, optimize, late, native, native])
    # Independent complete path table, including CJO with lowering.
    want = If(
        mode == 3,
        If(lower, 14, 1),
        If(
            mode == 4,
            10,
            If(emit == 1, If(lower, 10, 3), If(emit == 2, If(lower, 14, 7), If(lower, 62, 55))),
        ),
    )
    check(
        "save order, CHIR cutoff, codegen and backend",
        dom,
        obs == model,
        obs == want,
        obs == model + If(mode == 3, 32, 0),
        obs == model - If(mode == 4, 8, 0),
    )


if __name__ == "__main__":
    for family in (sdk, registration, globs, cjo, worker, cli, target, pipeline):
        family()
    print(f"[SMT] Z3 {z.get_version_string()} timeout={TIMEOUT}ms  {proofs} proofs  {controls} controls")
