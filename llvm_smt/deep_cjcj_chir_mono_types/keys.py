"""Descriptor products, hash buckets, recursive equality and mode slices."""

from engine import *
from itertools import permutations

WIDTH = dict(kind=8, modal=8, flags=16, auxBits=64, defId=32, binderId=32, nameId=32)
desc = body(T, "ArenaSameTypeDescriptor")


def record(prefix, widths):
    return {k: bv(prefix + k, w) for k, w in widths.items()}


def key_algebra(src, prefix, widths, first, second):
    # Decode every conjunct, retaining its actual operands and declaration order.
    pairs = re.findall(first + r"(\w+)==" + second + r"(\w+)", src.s.removeprefix("return"))
    assert len(pairs) == len(widths) == src.s.count("&&") + 1
    a, b, c = [record(x, widths) for x in "abc"]

    def eq(x, y, mode=""):
        terms = [x[i] == y[j] for i, j in pairs]
        l, r = x[pairs[0][0]], y[pairs[0][1]]
        if mode == "invert":
            terms[0] = And(l == r, l != 0)
        if mode == "order":
            terms[0] = ULE(l, r)
        if mode == "near":
            terms[0] = Or(l == r, l == r + 1, l + 1 == r)
        return And(terms)

    for k in widths:
        # Collision of interned keys must not conflate distinct component values.
        proof(
            src,
            prefix + "_separates_" + k.lower(),
            eq(a, b),
            flip(eq(a, b), a[k] == b[k], BoolVal(True)),
            lambda ok: Implies(ok, a[k] == b[k]),
            "omit " + k + " comparison",
        )
    vc(src, prefix + "_reflexive", eq(a, a), eq(a, a, "invert"), "reject zero first component")

    def sym(m):
        return Implies(eq(a, b, m), eq(b, a, m))

    def trans(m):
        return Implies(And(eq(a, b, m), eq(b, c, m)), eq(a, c, m))

    vc(src, prefix + "_symmetric", sym(""), sym("order"), "replace first equality by unsigned order")
    vc(src, prefix + "_transitive", trans(""), trans("near"), "accept adjacent first components")
    return a, b, eq


A, B, eq = key_algebra(desc, "descriptor", WIDTH, r"a\.", r"b\.")
key_algebra(
    body("ArenaMethodIndex", "ArenaMethodKey.=="),
    "method_key",
    dict(owner=32, arity=64, params=64, isStatic=1, name=32),
    "",
    r"that\.",
)
key_algebra(
    body(M, "SubtypeCacheKey.=="),
    "subtype_cache",
    dict(leaf=64, root=64, implicitBoxed=1, allowOptionBox=1, includeArkTSImplicitSupertype=1),
    "",
    r"right\.",
)
key_algebra(
    body(M, "LocalTypeKey.Matches"),
    "local_type",
    dict(arguments=64, resultAndFlags=64, payload=64),
    "",
    r"other\.",
)


def packing():
    a, b, c, d = bvs("left right otherLeft otherRight")
    for file, sym, sel, key in [
        (M, "LocalTypeKey.init", "", "arguments"),
        (M, "SubtypeIdKey.init", "", "pair"),
        (D, "IndexTable", "", "key"),
        (D, "ArenaCachedSubtype", "", "key"),
        (Q, "Subtype", "checking:", "key"),
    ]:
        s = body(file, sym, sel)
        shift = s.num(key + r"=\(UInt64\([\w.]+\)<<(\d+)\)\|UInt64")

        def pack(x, y, n):
            return (wide(x) << n) | wide(y)

        def law(n):
            if sym == "IndexTable":
                table = Array("exactTable", BitVecSort(64), BitVecSort(32))
                write = Store(table, pack(a, b, n), bv("tableID"))
                return Implies(
                    Or(a != c, b != d), Select(write, pack(c, d, n)) == Select(table, pack(c, d, n))
                )
            if sym == "ArenaCachedSubtype":
                return Implies(a != b, pack(a, b, n) != pack(b, a, n))
            if sym == "Subtype":
                return Implies(And(a != c, b != d), pack(a, b, n) != pack(c, d, n))
            if sym == "SubtypeIdKey.init":
                return And(Extract(63, 32, pack(a, b, n)) == a, Extract(31, 0, pack(a, b, n)) == b)
            return Implies(pack(a, b, n) == pack(c, d, n), And(a == c, b == d))

        vc(
            s,
            sym.lower().replace(".", "_") + "_ordered_pair_injective",
            law(shift),
            law(0 if sym == "ArenaCachedSubtype" else shift - 1),
            "drop or shorten high ID shift",
        )
    s = body(M, "LocalTypeKey.init")
    n = s.num(r"resultAndFlags=\(UInt64\(result.raw\)<<(\d+)\)")
    f, g = bvs("flags flags2", 16)

    def inject(k):
        return Implies(((wide(a) << k) | wide(f)) == ((wide(b) << k) | wide(g)), And(a == b, f == g))

    vc(s, "return_flags_injective", inject(n), inject(n - 1), "overlap low result bit with flags")
    s = body(M, "SubtypeIdKey.init")
    masks = [int(x) for x in re.findall(r"\)\{(\d+)u8\}else", s.s)]
    x, y = bvs("options options2", 3)

    def bits(v, m):
        return reduce_or([If(Extract(i, i, v) == 1, val(k, 8), val(0, 8)) for i, k in enumerate(m)])

    def mode(m):
        return Implies(bits(x, m) == bits(y, m), x == y)

    vc(
        s,
        "subtype_option_masks_disjoint",
        mode(masks),
        mode(masks[:2] + [masks[1]]),
        "reuse option boxing bit",
    )


def reduce_or(xs):
    return functools.reduce(lambda a, b: a | b, xs)


packing()


def interner():
    row = body(T, "SameTypeKey").need(
        "!ArenaSameTypeDescriptor(a,b)",
        "Int64(a.argLen)!=args.size",
        "arguments[a.argStart+UInt32(i)]!=args[i]",
    )
    n, m, i = bvs("n m i")
    x, y, u, v = bvs("arg0 arg1 query0 query1")
    # Prefix length 0..2, with arbitrary trailing garbage.
    same = And(eq(A, B), n == m, Implies(UGT(n, 0), x == u), Implies(UGT(n, 1), y == v))
    obligations(
        row,
        "ordered_key",
        same,
        [
            ("arity", n == m, n == m),
            ("descriptor", eq(A, B), eq(A, B)),
            ("first", Implies(n == 2, x == u), x == u),
            ("last", Implies(n == 2, y == v), y == v),
        ],
        ULE(n, 2),
    )
    src = body(T, "FindType").need(
        "while(id!=ARENA_INVALID_ID)",
        "if(SameTypeKey(types[id],descriptor,args)){return id}",
        "id=typeNext[id]",
        "return ARENA_INVALID_ID",
    )
    tail = Bool("nextMatches")
    result = If(same, val(2), If(tail, val(1), val(INVALID)))
    proof(
        src,
        "collision_chain_recovers_tail",
        result,
        If(same, val(2), val(INVALID)),
        lambda r: r == 1,
        "drop next link",
        And(Not(same), tail),
    )
    proof(
        src,
        "collision_chain_rejects_miss",
        result,
        If(same, val(2), val(1)),
        lambda r: r == INVALID,
        "reuse final mismatched row",
        And(Not(same), Not(tail)),
    )
    s = body(T, "InternTypeLocked").need(
        "if(existing!=ARENA_INVALID_ID){return existing}",
        "typeNext.Add(head)",
        "typeHeads[hash]=id",
        "row.argLen=span.len",
        "types.size<ARENA_PROVISIONAL_BIT",
    )
    old, size = bvs("old size")
    hit = old != INVALID
    fresh = If(hit, old, size)
    pre = And(ULT(size, TAG), Or(Not(hit), ULT(old, size)))
    proof(
        s, "intern_hit_stable", fresh, size, lambda r: Implies(hit, ULT(r, size)), "allocate on hit", pre
    )
    proof(
        s,
        "intern_fresh_outside_prefix",
        fresh,
        If(hit, old, size - 1),
        lambda r: Implies(Not(hit), And(UGE(r, size), ULT(r, TAG))),
        "reuse previous index",
        pre,
    )
    gen, plain, named, occupied = Bools("generic plain named occupied")
    publish = s.guard(
        "row.kind",
        {
            "row.kind==UInt8(TypeKindIndex(TypeKind.TYPE_GENERIC))": gen,
            "row.modal==0": plain,
            "row.nameId!=ARENA_INVALID_ID": named,
            "genericTypes.contains(row.nameId)": occupied,
        },
    )
    obligations(
        s,
        "generic_registry",
        publish,
        [
            ("stable_first_binder", Not(occupied), occupied),
            ("exclude_modal", plain, plain),
            ("no_anonymous_alias", named, named),
        ],
    )
    s = body(T, "ReserveBinderLocked").need(
        "binderCount!=ARENA_INVALID_ID", "let id=binderCount binderCount++ return id"
    )
    proof(
        s,
        "binder_successor_no_wrap",
        size + 1,
        size + 2,
        lambda z: UGT(z, size),
        "double increment",
        size != INVALID,
    )
    s = body(M, "CanonicalTypeStore.Intern").need(
        "let Some(ty)<-entry.ty", "&&MatchesSlot(", "&&MatchesLive(", "raw=entry.next", "next:head"
    )
    exists, slot, live = Bools("exists slot live")
    reuse = And(exists, slot, live)
    obligations(
        s,
        "canonical_reuse",
        reuse,
        [
            ("no_tombstone", exists, exists),
            ("no_stale_live_type", live, live),
            ("no_hash_only_hit", slot, slot),
        ],
    )
    s = body(M, "MatchesSlot")
    fields = [
        "slot.kind!=desc.kindIndex",
        "slot.flags!=desc.flags",
        "slot.payload!=desc.payload",
        "slot.returnTyId!=ret",
        "Int64(slot.argLen)!=argLen",
        "Int64(slot.modeLen)!=modeLen",
    ]
    pairs = [bvs(f"l{i} r{i}", w) for i, w in enumerate([8, 16, 64, 32, 64, 64])]
    env = {name: a != b for name, (a, b) in zip(fields, pairs)}
    accept = Not(s.guard("slot.kind", env))
    obligations(
        s,
        "canonical_slot",
        accept,
        [
            (k, a == b, a != b)
            for k, (a, b) in zip("kind flags payload return_id argument_count mode_count".split(), pairs)
        ],
    )
    # Equality implies identical sequences of inputs to the opaque hash combiner.
    s = body(T, "ArenaTypeHash").need("for(arg in args)", "HashCombine(hash,Int64(arg))")
    order = re.findall(r"descriptor\.(\w+)", s.s)
    H = Function("mix", BitVecSort(64), BitVecSort(64), BitVecSort(64))

    def digest(row, args):
        return functools.reduce(H, [wide(row[k]) for k in order] + [wide(z) for z in args])

    proof(
        s,
        "hash_congruence_on_equal_keys",
        digest(A, [x, y]),
        digest(A, [x, y + 1]),
        lambda h: h == digest(B, [u, v]),
        "perturb last argument on insertion",
        And(same, n == 2),
    )


interner()


def sets():
    a, b, c, x, y, z = bvs("a b c x y z", 5)
    left, right = [a, b, c], [x, y, z]
    perm = anyof(product(left, p) for p in permutations(right))
    for name in ["MatchSet", "MatchesArguments"]:
        s = body(M, name).need("balance++", "balance--", "if(balance!=0){return false}")

        def balance(xs, ys, step=1):
            return allof(
                Sum([If(t == u, 1, 0) for u in xs]) == Sum([If(t == v, step, 0) for v in ys]) for t in xs
            )

        membership = allof(oneof(t, *right) for t in left)
        if name == "MatchesArguments":
            s.need("if(!desc.IsSet()){return false}", "if(args.size!=argLen){return false}")
            is_set = Bool("is_set")
            ordered = product(left, right)
            accept = Or(ordered, And(is_set, balance(left, right)))
            proof(
                s,
                "live_arguments_order_sensitive_outside_sets",
                accept,
                Or(ordered, balance(left, right)),
                lambda r: Implies(And(r, Not(is_set)), ordered),
                "omit set discriminator",
            )
            proof(
                s,
                "live_set_ordered_fast_path_coherent",
                accept,
                ordered,
                lambda r: Implies(is_set, r == perm),
                "reject reordered live set",
            )
            continue
        proof(
            s,
            name.lower() + "_multiplicity",
            balance(left, right),
            membership,
            lambda r: Implies(r, perm),
            "use membership without counting",
        )
        proof(
            s,
            name.lower() + "_permutation_complete",
            balance(left, right),
            balance(left, right, 2),
            lambda r: Implies(perm, r),
            "double stored decrement",
        )
    s = body("ArenaMonoFunctions", "SameMonoMembers").need(
        "used[i]||!SameMonoType(ty,right[i])", "if(i==right.size){return false}", "used[i]=true"
    )

    def greedy(xs, ys, consume):
        used = [False] * 3
        found = []
        for t in xs:
            seen = False
            for j, u in enumerate(ys):
                take = And(Not(seen), Not(used[j]), t == u)
                if consume:
                    used[j] = Or(used[j], take)
                seen = Or(seen, take)
            found.append(seen)
        return And(found)

    proof(
        s,
        "mono_member_bijection",
        greedy(left, right, True),
        greedy(left, right, False),
        lambda r: r == perm,
        "do not consume matched index",
    )
    s = body(M, "CanonicalTypeStore.Hash").need("sum+=raw*(raw+", "MixDescriptorHash(hash,sum)")
    k = s.num(r"raw\+\s*(0x\w+?)u64")

    def total(xs):
        return sum(wide(t) * (wide(t) + k) for t in xs)

    # Adjacent swaps generate permutations. No injectivity claim for hashes.
    proof(
        s,
        "set_hash_swap_invariance",
        total(left),
        total(left) + wide(a),
        lambda h: h == total([b, a, c]),
        "add positional salt",
    )


sets()


def function_modes():
    s = body(M, "MatchesFunction")
    flags = "isC hasVariableLenArg isClosureTy noCast retMode".split()
    env = {"ty." + k + "!=config." + k: bv(k, 8) != bv(k + "2", 8) for k in flags}
    env.update(
        {
            "refEq(ty.retTy,ret.getOrThrow())": bv("ret") == bv("queryRet"),
            "ty.paramTys.size!=args.size": bv("params", 64) != bv("argc", 64),
        }
    )
    same = Not(s.guard("ty.isC", env))
    s.need("!refEq(ty.paramTys[i],args[i])||ty.ParamMode(i).WireValue()!=Mode(i)")
    args, mode = Bools("sameArgs sameModes")
    ok = And(same, args, mode)
    obligations(
        s,
        "function_identity",
        ok,
        [
            (k.lower(), Not(t) if i != 5 else t, t)
            for i, (k, t) in enumerate(zip(flags + ["return_type", "arity"], env.values()))
        ]
        + [("parameters", args, args), ("parameter_modes", mode, mode)],
    )
    s = body(M, "ModeCount").need(
        "config.retMode!=ASTMode.NOT", "config.paramModes[i]!=ASTMode.NOT", "return 0"
    )
    extra = s.num(r"args.size\+(\d+)")
    n = bv("arity", 64)
    ret, anyparam = Bools("ret param")
    count = If(Or(ret, anyparam), n + extra, val(0, 64))
    pre = And(ULT(n, 1 << 62), Implies(anyparam, n != 0))
    proof(
        s,
        "mode_slice_includes_result",
        count,
        flip(count, ret, BoolVal(False)),
        lambda r: Implies(ret, UGT(r, n)),
        "ignore return-only mode",
        pre,
    )
    proof(
        s,
        "mode_slice_nondefault_param",
        count,
        flip(count, anyparam, BoolVal(False)),
        lambda r: Implies(anyparam, r == n + 1),
        "skip parameter scan",
        pre,
    )
    s = body(M, "TypeDescriptor.Mode").need(
        "index==args.size", "return config.retMode.WireValue()", "config.paramModes.isEmpty()", "0u8"
    )
    i = bv("idx", 64)
    r, p = bvs("r p", 8)
    empty = Bool("empty")
    mode = If(i == n, r, If(empty, val(0, 8), p))
    proof(
        s,
        "mode_decoder_boundary",
        mode,
        flip(mode, i == n, UGT(i, n)),
        lambda m: Implies(i == n, m == r),
        "read parameter at result index",
        ULE(i, n),
    )
    proof(
        s,
        "mode_decoder_implicit_not",
        mode,
        flip(mode, empty),
        lambda m: Implies(And(empty, ULT(i, n)), m == 0),
        "read absent mode slice",
    )
    s = body(M, "GetFunctionTy")
    m = bv("modeLen", 64)
    reject = s.guard(
        "!cfg", {"cfg.paramModes.isEmpty()": m == 0, "cfg.paramModes.size!=paramTys.size": m != n}
    )
    proof(
        s,
        "explicit_modes_have_parameter_arity",
        reject,
        flip(reject, m != n, UGT(m, n)),
        lambda fail: Implies(Not(fail), Or(m == 0, m == n)),
        "allow short explicit slices",
    )


function_modes()


def constructors():
    body(T, "ArenaDescriptor").need(
        "row.kind=UInt8(TypeKindIndex(kind))", "row.defId=defId", "row.auxBits=bits"
    )

    # A constructor denotes a product of a header and ordered edges. Use the
    # real factory arguments to populate only those fields serialized by it.
    def make(name, d, bits, args, mutation=None):
        factory = body(T, "Get" + name + "Ty")
        match = re.fullmatch(
            r"ResolveOptType\(ArenaDescriptor\(TypeKind.TYPE_(\w+)(.*?)\),(.+)\)", factory.s
        )
        tag, opts, children = match.groups()
        row = {k: val(INVALID if k.endswith("Id") else 0, w) for k, w in WIDTH.items()}
        row["kind"] = val(K[tag], 8)
        if "defId:defId" in opts and mutation != "owner":
            row["defId"] = d
        if "bits:" in opts:
            row["auxBits"] = bits if mutation != "truncate" else wide(Extract(31, 0, bits))
        if children.startswith("["):
            assert len(args) == 1
        else:
            assert children in ("typeArgs", "elems")
        if mutation == "reverse":
            args = args[::-1]

        return row, args

    def same(left, right):
        a, x = left
        b, y = right
        return And(eq(a, b), product(x, y))

    d, e, x, y, u, v = bvs("d e x y u v")
    m, n = bvs("m n", 64)
    for name in ["Class", "Struct", "Enum", "RawArray", "VArray", "Ref", "Box", "CPointer", "Tuple"]:
        src = body(T, "Get" + name + "Ty")
        nominal = name in ["Class", "Struct", "Enum"]
        sized = name in ["VArray", "RawArray"]
        two = nominal or name == "Tuple"
        l, r = ([x, y], [u, v]) if two else ([x], [u])
        expected = And(product(l, r), d == e if nominal else True, m == n if sized else True)

        def agree(mut=None):
            return same(make(name, d, m, l, mut), make(name, e, n, r, mut)) == expected

        fault = "owner" if nominal else "truncate" if sized else None
        if name == "Tuple":
            vc(
                src,
                "tuple_intern_ordered_edges",
                agree(),
                same(make(name, d, m, l, "reverse"), make(name, e, n, r)) == expected,
                "reverse lookup tuple",
            )
        elif name in ["Ref", "Box", "CPointer"]:
            other = {"Ref": "Box", "Box": "CPointer", "CPointer": "Ref"}[name]
            vc(
                src,
                name.lower() + "_wrapper_domain_separate",
                Not(same(make(name, d, m, l), make(other, e, n, r))),
                Not(same(make(other, d, m, l), make(other, e, n, r))),
                "use sibling wrapper tag",
                True,
                name + " and " + other + " have disjoint keys",
            )
        else:
            vc(
                src,
                name.lower() + "_constructor_key_injective",
                agree(),
                agree(fault),
                "omit declaration ID" if nominal else "truncate dimension to 32 bits",
            )
    # Two inserts into one bucket. The preexisting row gets the old ID and
    # distinct inputs must never alias, even when the bucket hashes collide.
    s = body(T, "InternTypeLocked")
    old, next_id = bvs("oldID nextID")
    left = make("Struct", d, m, [x, y])
    right = make("Struct", e, n, [u, v])
    hit = same(left, right)
    pre = And(ULT(old, next_id), ULT(next_id, TAG))
    proof(
        s,
        "collision_resilient_struct_intern_injectivity",
        If(hit, old, next_id),
        If(eq(left[0], right[0]), old, next_id),
        lambda z: (z == old) == And(d == e, x == u, y == v),
        "ignore children on descriptor hit",
        pre,
    )


constructors()
