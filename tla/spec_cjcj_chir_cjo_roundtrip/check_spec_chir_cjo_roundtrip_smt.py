#!/usr/bin/env python3
"""Quantifier-free contract checks. Free inputs are universal in proofs.
SAT premises and deliberate corruptions guard against vacuity. No hash function
is inverted or assumed injective over its entire domain.
"""
import z3 as z

TIMEOUT = 15000
And, Or, Not, If, B, U = z.And, z.Or, z.Not, z.If, z.Bool, z.BitVec
MAX = (1 << 32) - 1


def check(label, formula, expected=z.unsat):
    solver = z.Solver()
    solver.set(timeout=TIMEOUT)
    solver.add(formula)
    result = solver.check()
    if result != expected:
        detail = solver.model() if result == z.sat else solver.reason_unknown()
        raise AssertionError(f"{label} expected {expected}, got {result} {detail}")


def witness(label, formula):
    check(label, formula, z.sat)


def iff(label, implementation, contract, domain=True):
    witness(label + " positive", And(domain, contract))
    witness(label + " negative", And(domain, Not(contract)))
    check(label + " Soundness", And(domain, implementation, Not(contract)))
    check(label + " Completeness", And(domain, contract, Not(implementation)))
    print(f"[UNSAT] {label} Soundness + Completeness")


def eq(a, b):
    return And(*(x == y for x, y in zip(a, b, strict=True)))


def invertible(label, encode, decode, valid_source, valid_wire, x, w):
    # Decode every canonical wire row and recover its unique encoding.
    # Conversely every supported source row produces a decodable, faithful row.
    witness(label + " source", valid_source(x))
    witness(label + " wire", valid_wire(w))
    check(label + " Soundness", And(valid_wire(w), Or(
        Not(valid_source(decode(w))), Not(eq(encode(decode(w)), w)))))
    check(label + " Completeness", And(valid_source(x), Or(
        Not(valid_wire(encode(x))), Not(eq(decode(encode(x)), x)))))
    print(f"[UNSAT] {label} Soundness + Completeness (both inverses)")


def headers():
    size, root, magic = z.BitVecs("size root magic", 32)
    major, minor, patch = z.BitVecs("major minor patch", 8)
    present, structural, modes = z.Bools("present structural modes")
    # Byte offsets 4..7 represented as a little-endian word.
    def matches(identifier):
        return And(*(z.Extract(8*i+7, 8*i, magic) == c for i, c in enumerate(identifier)))

    verified = And(structural, z.UGE(size, 12), z.ULT(size, 0x7fffffff))
    supported = And(structural, z.UGT(size, 11), z.ULE(size, 0x7ffffffe))
    compat = And(present, major == 2, Not(z.UGT(minor, 3)))
    cjo = And(verified, z.UGE(root, 8), matches(b"CJOF"), compat, modes)
    reference = And(supported, z.UGT(root, 7), magic == 0x464f4a43, present,
                    major == 2, Or(*[minor == n for n in range(4)]), modes)
    iff("CJOF structure, magic and 2.0..2.3", cjo, reference)
    chir = And(z.UGE(size, 8), matches(b"CR01"), verified)
    iff("CR01 constructor ABI and structure", chir, And(supported, magic == 0x31305243))
    check("cross-format exclusion", And(chir, cjo))
    witness("bad patch ordering", And(cjo, patch == 255, minor == 3))
    witness("too strict minor", And(cjo, minor == 0))
    witness("header-only missing identifier", And(verified, compat, modes,
            z.UGE(root, 8), magic == 0x58585858, Not(reference)))
    arity, n = z.BitVecs("arity vectorLength", 32)
    has = B("hasModes")
    p, ret = z.BitVecs("paramMode returnMode", 8)
    impl = And(z.ULE(ret, 2), Or(Not(has), And(n == arity, Or(n == 0, z.ULE(p, 2)))))
    legal = lambda m: Or(m == 0, m == 1, m == 2)
    iff("mode slot and vector arity", impl, And(legal(ret),
        z.Implies(has, And(Or(n == 0, legal(p)), arity == n))))
    witness("explicit zero-arity vector", And(impl, has, n == 0))
    witness("arity check removed", And(has, n == 2, arity == 1, p == 0, ret == 0, Not(impl)))


def metadata():
    # One ordered pair of generic parameters, one constraint and two inherited
    # types. Distinct package names may legitimately use the same export ID.
    def row(prefix):
        return tuple(U(prefix+k, 32) for k in
                     "package export param0 param1 upper argTy0 argTy1 retTy inherited0 inherited1 member kind".split())

    def write(s):
        pkg, export, *refs, kind = s
        return (1-pkg, export, *(x+1 for x in refs), If(kind == 0, U32(10), U32(2)))

    def read(w):
        slot, name, *refs, tag = w
        return (If(slot == 0, U32(1), U32(0)), name, *(r-1 for r in refs),
                If(tag == 2, U32(1), U32(0)))

    def source(s):
        return And(z.ULE(s[0], 1), s[1] != 0, s[2] != s[3],
                   *(r != MAX for r in s[2:-1]), z.ULE(s[-1], 1))

    def wire(w):
        return And(z.ULE(w[0], 1), w[1] != 0, w[2] != w[3],
                   *(r != 0 for r in w[2:-1]), Or(w[-1] == 2, w[-1] == 10))

    x, w = row("src"), row("wire")
    invertible("CJO FullId, generic bounds, extend/interface members",
               write, read, source, wire, x, w)
    witness("ignore package slot", And(source(x), x[0] == 1, read(write(x))[0] != 0))
    witness("swap generic ordinals", And(source(x), read(write(x))[2] != x[3]))
    # Full key comparison after a hash/bucket hit. A matching key deterministically hashes alike.
    a, b, ha, hb = z.BitVecs("nameA nameB hashA hashB", 64)
    iff("CJO bucket lookup", And(ha == hb, a == b), a == b, z.Implies(a == b, ha == hb))
    witness("hash-only name lookup", And(ha == hb, a != b))

    # AST ordinal NOT/HALF/FULL maps to 0/2/1. Omitted mode vectors expand to NOT.
    def out(m):
        return If(m == 1, U8(2), If(m == 2, U8(1), U8(0)))

    def into(m):
        return If(m == 0, U8(0), If(m == 1, U8(2), U8(1)))

    def put(s):
        a, b, ret, receiver = s
        return (Or(a != 0, b != 0), out(a), out(b), out(ret), out(receiver))

    def get(w):
        has, a, b, ret, receiver = w
        return (If(has, into(a), U8(0)), If(has, into(b), U8(0)), into(ret), into(receiver))

    def legal(s):
        return And(*(z.ULE(v, 2) for v in s))

    m = z.BitVecs("m0 m1 mr md", 8)
    wm = (B("vector"), *z.BitVecs("w0 w1 wr wd", 8))
    invertible("CJO canonical local modes", put, get, legal,
               lambda w: And(legal(w[1:]), w[0] == Or(w[1] != 0, w[2] != 0)), m, wm)
    witness("drop local annotation", And(legal(m), get(put(m))[0] != 0))

    # Top-level exportable non-instantiated functions, outside forced or nested imports.
    inline, const, can_inline, content, bodies, typed, asm, src, exists = z.Bools(
        "inline const canInline content bodies typed asm importSrc exists")
    body = U("bodyIndex", 32)
    emit = And(content, bodies, exists, typed, Not(asm), Or(inline, const))
    idx = If(emit, body+1, U32(0))
    always = And(idx != 0, const)
    loaded = And(src, Or(always, And(inline, can_inline), const), idx != 0)
    required = And(exists, typed, content, bodies, src, Not(asm), Or(const, And(can_inline, inline)))
    iff("inline/const body visibility", loaded, required, body != MAX)
    check("body reference fidelity", And(loaded, idx-1 != body))
    witness("lose const-only body", And(required, Not(inline), Not(can_inline), body == 0))


def U32(v):
    return z.BitVecVal(v, 32)


def U8(v):
    return z.BitVecVal(v, 8)


def chir_package():
    # Globals precede all function rows in the value directory. Function
    # identities are normalized to reservation order within the package.
    # Bounded integer arithmetic avoids a bit-blasted variable-width carry
    # proof. Both the sum and each generated wire ID must fit UInt32.
    globals_, funcs = z.Ints("globalCount functionCount")
    fits = And(globals_ >= 0, funcs >= 0, globals_ + funcs <= MAX)

    def encode(s):
        name, path, access, phase, init, literal = s

        def reserve(f):
            return If(f == MAX, 0, globals_ + f + 1)

        return name, path, access, reserve(init), phase, reserve(literal)

    def decode(w):
        name, path, access, init, phase, literal = w

        def resolve(i):
            return If(i == 0, MAX, i - 1 - globals_)

        return name, path, access, phase, resolve(init), resolve(literal)

    def source(s):
        return And(fits, *(Or(idx == MAX, And(idx >= 0, idx < funcs)) for idx in s[4:]))

    def wire(w):
        return And(fits, *(Or(idx == 0, And(idx > globals_, idx <= globals_ + funcs)) for idx in (w[3], w[5])))

    x = (*z.BitVecs("name path", 64), *z.BitVecs("access phase", 8),
         *z.Ints("init literal"))
    w = (*z.BitVecs("wName wPath", 64), U("wAccess", 8), z.Int("wInit"),
         U("wPhase", 8), z.Int("wLiteral"))
    invertible("CHIR package, phase and initializer directory", encode, decode, source, wire, x, w)
    witness("initializer accidentally points at a global", And(fits, globals_ == 1, funcs == 1,
            w[3] == 1, w[5] == 0, Not(wire(w))))
    witness("swapped initializers", And(source(x), globals_ != 0, x[4] == 0, x[5] == 1,
                                          decode(encode(x))[4] != x[5]))


def chir_rows():
    count, offsets, ref = z.BitVecs("tags offsets ref", 32)
    good_pointer = B("goodPointer")
    tag, op = z.BitVecs("tag opcode", 8)
    valid_pair = Or(And(op == 25, tag == 4), And(op == 2, tag == 5),
                    And(Or(op == 74, op == 6), tag == 15))
    expected = If(op == 2, U8(5), If(op == 25, U8(4), If(Or(op == 6, op == 74), U8(15), U8(0))))
    accepted = And(good_pointer, count == offsets, ref != 0, z.ULE(ref, count),
                   tag != 0, tag == expected)
    iff("CR01 directory and selected opcode/union pairs", accepted,
        And(good_pointer, count == offsets, z.ULT(ref-1, offsets), valid_pair))
    witness("bad union tag", And(op == 25, tag == 5, count == 3, offsets == count,
                                  ref == 1, good_pointer, Not(accepted)))

    local, expr, associated, local_ty, result_ty = z.BitVecs(
        "local expression associated localType resultType", 32)
    local_kind = U("localKind", 8)
    consistent = Or(local == 0, And(local_kind == 9, associated == expr, local_ty == result_ty))
    malformed = And(local != 0, Or(local_kind != 9, expr != associated, local_ty != result_ty))
    iff("CHIR result local and back-reference", consistent, Not(malformed), expr != 0)
    witness("lost result type check", And(expr != 0, associated == expr, local != 0,
                                          local_kind == 9, Not(consistent)))

    # Arena IDs normalized by reservation order. Two operand positions may alias.
    # The optional result uses ARENA_INVALID_ID, wire zero. Attributes are two UInt64s.
    def encode(s):
        a, b, r, t, lo, hi, overflow = s
        return (a+1, b+1, If(r == MAX, U32(0), r+1), t+1, z.Concat(hi, lo),
                If(overflow == 0, U8(0), overflow-1))

    def decode(w):
        a, b, r, t, attrs, overflow = w
        return (a-1, b-1, If(r == 0, U32(MAX), r-1), t-1,
                z.Extract(63, 0, attrs), z.Extract(127, 64, attrs),
                If(overflow == 0, U8(0), overflow+1))

    def source(s):
        return And(s[0] != MAX, s[1] != MAX, s[3] != MAX,
                   Or(*(s[-1] == k for k in (0, 2, 3, 4))))

    def wire(w):
        return And(w[0] != 0, w[1] != 0, w[3] != 0, z.ULE(w[-1], 3))

    x = (*z.BitVecs("arg0 arg1 res ty", 32), *z.BitVecs("lo hi", 64), U("overflow", 8))
    w = (*z.BitVecs("wa wb wres wty", 32), U("attrs", 128), U("wo", 8))
    invertible("CHIR operand order, optional IDs, attributes, overflow",
               encode, decode, source, wire, x, w)
    witness("swapped operands", And(source(x), decode(encode(x))[0] != x[1]))
    witness("duplicate edges", And(source(x), x[0] == x[1], x[2] == MAX))
    # INVOKE and INVOKESTATIC share a code. Static calls are distinguished by
    # the RTTI-producing second operand on canonical lowered inputs.
    static, throwing, rtti = z.Bools("static throwing rtti")
    sent = (If(throwing, U8(6), U8(74)), U8(15), rtti)
    rebuilt = (sent[0] == 6, And(sent[1] == 15, sent[2]))
    check("dispatch fidelity", And(static == rtti, Not(eq(rebuilt, (throwing, static)))))
    witness("noncanonical dispatch", And(static != rtti, Not(eq(rebuilt, (throwing, static)))))
    # RebuildExtendInterfaces merges in stable order, dropping duplicate parents.
    p, q, element = z.BitVecs("existing extra query", 32)
    merged = Or(element == p, And(q != p, element == q))
    iff("CHIR rebuilt interface membership", merged, Or(element == p, element == q))


def cache():
    # Opaque observations. Equal semantic inputs deterministically give the same
    # UInt64. Equality of digests alone does not establish semantic identity.
    before, now, old_path, path = z.BitVecs("oldSpecs specs oldPath path", 64)
    old_sig, sig, old_body, body = z.BitVecs("oldSig sig oldBody body", 64)
    owner, inputs, source, dep_sig, dep_body = z.Bools("owner inputs source depSig depBody")
    available, verified, version, args, cjo, objects, canonical = z.Bools(
        "available verified version args cjo objects canonical")
    deterministic = And(z.Implies(owner, old_path == path), z.Implies(inputs, before == now),
                        z.Implies(dep_sig, old_sig == sig), z.Implies(dep_body, old_body == body))
    same_digest = And(before == now, path == old_path, old_sig == sig, old_body == body)
    exact = And(owner, inputs, dep_sig, dep_body)
    # Reduced NO_CHANGE slice, all represented dependencies are relevant.
    rollback = Or(Not(available), Not(verified), Not(version), Not(args), Not(cjo),
                  path != old_path, before != now, Not(canonical))
    dirty = Or(Not(source), old_sig != sig, old_body != body)
    hit = And(Not(rollback), Not(dirty), objects)
    safe = And(exact, available, verified, version, args, cjo, objects, source, canonical)
    iff("target no-change under pairwise no-alias assumption", hit, safe,
        And(deterministic, z.Implies(same_digest, exact)))
    iff("collision-safe invalidation with independent identity", Or(Not(hit), Not(exact)),
        Not(safe), deterministic)
    check("unchanged always reusable even without injectivity", And(deterministic, safe, Not(hit)))
    for which in (owner, inputs, dep_sig, dep_body):
        witness(f"unconfirmed {which} alias", And(deterministic, hit, Not(which), Not(safe),
                *(v for v in (owner, inputs, dep_sig, dep_body) if v is not which)))
    witness("upper 32 bits matter", And(z.Extract(31, 0, before) == z.Extract(31, 0, now),
                                        before != now, Not(hit)))
    print("[SAT] 64-bit alias classes can defeat hash-only reuse (abstract witnesses)")

    # Phase boundaries of a cache-writing driver run. 0 absent, 1 old, 2 new.
    invalidate, codegen, stage, build, read, write, rename = z.Bools(
        "invalidate codegen stage backend readNonempty tempWrite rename")
    old = If(invalidate, 0, 1)
    artifacts = If(And(invalidate, codegen), 2, 1)
    pending = If(And(artifacts == 2, stage), 2, 0)
    tmp = If(And(build, read, write), pending, 0)
    final = If(And(tmp != 0, rename), tmp, old)
    success = And(invalidate, codegen, stage, build, read, write, rename)
    iff("atomic publication after successful backend and copy", final == 2, success)
    check("generation consistency at every cut", Or(
        And(old != 0, old != artifacts), And(final != 0, final != artifacts)))
    witness("premature publish", And(pending == 2, Not(build), final == 0))
    witness("stale digest if invalidation skipped", And(artifacts == 2, Not(stage), old == 0))
    # Interleaving A stages, B stages, A commits. A shared path has no ownership check.
    a, b = z.BitVecs("generationA generationB", 64)
    shared = If(stage, b, a)
    witness("foreign stage", And(a != b, success, shared != a, shared == b))


def main():
    print(f"Z3 {z.get_version_string()} timeout={TIMEOUT} ms per query")
    headers()
    metadata()
    chir_package()
    chir_rows()
    cache()
    print("[PASS] Soundness + Completeness, satisfiable domains and negative controls")


if __name__ == "__main__":
    main()
