"""Inductive comparison steps and bounded substitution/instantiation pipelines."""

from engine import *
from keys import WIDTH, record, eq


def structural():
    # Child equivalence classes implement the induction hypothesis at each edge.
    widths = dict(WIDTH, argLen=32, child0=32, child1=32)
    a, b, c = [record(p, widths) for p in "xyz"]
    for name, file, mode in [
        ("ArenaOptSameType", Q, "strict"),
        ("ArenaOptSameTypeIgnoringModal", Q, "erased"),
        ("VTableShapeMatch", V, "shape"),
    ]:
        src = body(file, name).need(
            "if(a==b){return true}", name + "(types,types.TypeArgument(a,i),types.TypeArgument(b,i))"
        )
        if mode == "strict":
            src.need(
                "left.nameId!=ARENA_INVALID_ID",
                "right.binderId=left.binderId",
                "!ArenaSameTypeDescriptor(left,right)||left.argLen!=right.argLen",
            )
        else:
            fields = re.findall(r"left\.(\w+)!=right\.\1", src.s)
            if mode == "erased":
                src.need(
                    "left.nameId!=ARENA_INVALID_ID||right.nameId!=ARENA_INVALID_ID",
                    "left.binderId==right.binderId",
                )

        def compare(x, y, mut=""):
            if mode == "strict":
                ren = And(x["kind"] == K["GENERIC"], x["nameId"] != INVALID)
                right = dict(y, binderId=If(ren, x["binderId"], y["binderId"]))
                header = And(eq(x, right), x["argLen"] == y["argLen"])
            else:
                header = allof(x[k] == y[k] for k in fields)
                if mode == "erased":
                    named = Or(x["nameId"] != INVALID, y["nameId"] != INVALID)
                    header = And(
                        header,
                        Implies(
                            x["kind"] == K["GENERIC"],
                            If(named, x["nameId"] == y["nameId"], x["binderId"] == y["binderId"]),
                        ),
                    )
            p, q = x["child0"], y["child0"]
            child = {"neg": p != q, "le": ULE(p, q), "near": Or(p == q, p == q + 1, p + 1 == q)}.get(
                mut, p == q
            )
            return And(
                header,
                Implies(UGT(x["argLen"], 0), child),
                Implies(UGT(x["argLen"], 1), x["child1"] == y["child1"]),
            )

        pre = allof(ULE(r["argLen"], 2) for r in (a, b, c))

        def sym(m):
            return Implies(compare(a, b, m), compare(b, a, m))

        def trans(m):
            return Implies(And(compare(a, b, m), compare(b, c, m)), compare(a, c, m))

        vc(
            src,
            mode + "_tree_reflexivity",
            compare(a, a),
            compare(a, a, "neg"),
            "invert recursive child test",
            pre,
        )
        vc(src, mode + "_tree_symmetry", sym(""), sym("le"), "use ordered child relation", pre)
        vc(
            src,
            mode + "_tree_transitivity",
            trans(""),
            trans("near"),
            "admit adjacent child classes",
            pre,
        )
        r = compare(a, b)
        proof(
            src,
            mode + "_last_child_preserved",
            r,
            flip(r, a["child1"] == b["child1"], BoolVal(True)),
            lambda ok: Implies(ok, a["child1"] == b["child1"]),
            "truncate recursive descent",
            And(pre, a["argLen"] == 2),
        )
        if mode != "shape":
            P = And(a["kind"] == K["GENERIC"], a["argLen"] == 0)
            proof(
                src,
                mode + "_anonymous_binder_isolation",
                r,
                flip(r, a["binderId"], b["binderId"]),
                lambda ok: Implies(ok, a["binderId"] == b["binderId"]),
                "coalesce anonymous binders",
                And(P, a["nameId"] == INVALID),
            )
    src = body(Q, "ArenaBindPattern").need(
        "if(let Some(bound)<-bindings.get(pattern)){return bound==actual}",
        "bindings[pattern]=actual",
        "!ArenaOptBind(types,types.TypeArgument(pattern,i),types.TypeArgument(actual,i),bindings)",
    )
    strict = Bool("strict")
    atoms = {
        f"left.{k}!=right.{k}": a[k] != b[k]
        for k in ["kind", "defId", "argLen", "modal", "flags", "auxBits"]
    }
    ok = Not(src.guard("left.kind", {**atoms, "matchModal": strict}))
    obligations(
        src,
        "bind",
        ok,
        [
            (k.lower(), a[k] == b[k], a[k] != b[k])
            for k in ["kind", "defId", "argLen", "flags", "auxBits"]
        ]
        + [("strict_mode", Implies(strict, a["modal"] == b["modal"]), strict)],
    )
    body(Q, "ArenaOptBind").need("matchModal:true")
    loose = body(Q, "ArenaBindReceiver").need("StripAllRefs(types,pattern)", "matchModal:false")
    inner = a["child0"] == b["child0"]
    receiver = And(substitute(ok, (strict, BoolVal(False))), inner)
    proof(
        loose,
        "receiver_nested_mode_remains_strict",
        receiver,
        flip(receiver, inner, BoolVal(True)),
        lambda z: Implies(z, inner),
        "relax nested argument too",
    )
    proof(
        loose,
        "receiver_outer_mode_erasure",
        receiver,
        And(receiver, a["modal"] == b["modal"]),
        lambda z: z == flip(z, a["modal"], b["modal"]),
        "impose outer mode",
    )
    t, u, x, y = bvs("T U X Y")
    success = And(ok, If(t == u, x == y, BoolVal(True)))
    law = lambda z: Implies(z, And(subst(t, t, u, x, y) == x, subst(u, t, u, x, y) == y))
    proof(
        src,
        "bind_substitute_roundtrip_repeated_parameter",
        success,
        ok,
        law,
        "overwrite previous binding on conflict",
    )


structural()


def chir_subst():
    s = body(Q, "ArenaOptSubstitute").need(
        "if(id==ARENA_INVALID_ID||bindings.isEmpty()){return id}",
        "if(let Some(mapped)<-bindings.get(id)){return mapped}",
        "ArenaOptSubstitute(types,types.TypeArgument(id,UInt32(i)),bindings)",
        "args[Int64(i)]!=types.TypeArgument(id,i)",
        "return types.ResolveOptType(row,args)",
    )
    t, u, x, y, p, q, z = bvs("T U X Y p q Z")
    closed = lambda v: Not(oneof(v, t, u))
    pre = And(Distinct(t, u, val(INVALID)), closed(x), closed(y), x != INVALID, y != INVALID)
    f = lambda v: subst(v, t, u, x, y)
    # A two-level type (p, (q, p)); concrete leaves are outside the domain.
    old = [p, q, p]
    new = list(map(f, old))
    law = lambda leaves: allof(closed(v) for v in leaves)
    proof(
        s,
        "nested_full_mapping_closes_all_leaves",
        new,
        [f(p), q, p],
        law,
        "omit descent into nested tuple",
        pre,
    )
    proof(
        s,
        "closed_mapping_idempotent",
        list(map(f, new)),
        [f(v) if i != 1 else q for i, v in enumerate(new)],
        lambda vs: product(vs, new),
        "return stale child on re-intern",
        pre,
    )
    proof(
        s,
        "simultaneous_substitution_commutes_disjoint_domains",
        f(p),
        subst(p, u, t, x, y),
        lambda v: v == subst(p, u, t, y, x),
        "swap actuals without swapping formals",
        pre,
    )
    proof(
        s,
        "irrelevant_binding_preserves_free_leaf",
        f(p),
        If(p == t, x, y),
        lambda r: r == p,
        "use final binding as default",
        And(pre, closed(p)),
    )
    change = Or(p != f(p), q != f(q))
    proof(
        s,
        "intern_rebuild_iff_child_changed",
        change,
        And(p != f(p), q != f(q)),
        lambda r: r == Not(product(old, new)),
        "require every child to change",
        pre,
    )
    kind, other = bvs("kind other", 8)
    aux, aux2 = bvs("source source2", 64)
    ok = s.guard(
        "candidate.kind",
        {
            "candidate.kind==row.kind": kind == other,
            "candidate.nameId==row.nameId": t == u,
            "candidate.auxBits==row.auxBits": aux == aux2,
        },
    )
    obligations(
        s,
        "named_fallback",
        ok,
        [
            ("source_identity", aux == aux2, aux == aux2),
            ("name_identity", t == u, t == u),
            ("kind_identity", kind == other, kind == other),
        ],
    )
    s.need(
        "if(candidate.modal==0)",
        "if(fallback==ARENA_INVALID_ID){fallback=to}",
        "if(row.modal!=0){ArenaOptWithModal(types,to,row.modal)}else{to}",
    )
    m, n = bvs("rowMode targetMode", 8)
    proof(
        s,
        "modal_fallback_preserves_target_when_plain",
        If(m != 0, m, n),
        m,
        lambda r: Implies(m == 0, r == n),
        "force zero modal",
    )
    plain0, plain1 = Bools("plain0 plain1")
    proof(
        s,
        "plain_candidate_precedes_modal_fallback",
        If(plain0, x, If(plain1, y, x)),
        x,
        lambda r: Implies(And(Not(plain0), plain1), r == y),
        "return first fallback eagerly",
    )
    s = body(Q, "ArenaMemberView").need(
        "ArenaOptSubstitute(types,member.typeId,bindings)", "ty=types.WithModal(ty,modal)"
    )
    demode = Bool("demode")
    change = s.guard(
        "modal",
        {"modal!=0": m != 0, "ArenaOptAttr(member.attrBits,member.attrHigh,Attribute.DEMODE)": demode},
    )
    proof(
        s,
        "member_demode_keeps_instantiated_mode",
        If(change, m, n),
        If(m != 0, m, n),
        lambda r: Implies(demode, r == n),
        "ignore DEMODE",
    )
    s = body(Q, "ArenaOwnerBindings").need(
        "ArenaRequire(def.genericParams.len==types.ReadType(ty).argLen",
        "bindings[types.DeclarationIdAt(def.genericParams,i)]=types.TypeArgument(ty,i)",
    )
    proof(
        s,
        "nominal_zip_in_range",
        t == u,
        UGE(t, u),
        lambda ok: Implies(And(ok, ULT(x, t)), ULT(x, u)),
        "permit too few actuals",
    )
    proof(
        s,
        "owner_positional_correspondence",
        f(p),
        subst(p, t, u, y, x),
        lambda r: And(Implies(p == t, r == x), Implies(p == u, r == y)),
        "reverse owner argument order",
        pre,
    )
    s = body(Q, "ArenaMemberAt").need(
        "chain.remove(at:chain.size-1)", "offset<UInt64(members.len)", "offset-=UInt64(members.len)"
    )
    j = bv("offset", 64)
    total = wide(t) + wide(u)
    proof(
        s,
        "inherited_member_offset_partition",
        If(ULT(j, wide(t)), j, j - wide(t)),
        If(ULE(j, wide(t)), j, j - wide(t)),
        lambda r: And(
            Implies(ULT(j, wide(t)), r == j),
            Implies(UGE(j, wide(t)), And(ULT(r, wide(u)), r + wide(t) == j)),
        ),
        "include base end in first slice",
        ULT(j, total),
    )


chir_subst()


def sema():
    s = body(M, "getInstantiatedGenericTy").need(
        "typeMapping.Get(ty)??return ty",
        "if(containsGeneric(visited,currentGen)){return current}",
        "visited.add(currentGen)",
        "current=mapped",
        "for(genericTy in visited){removeTypeSubst(mapping,genericTy)}",
    )
    body(M, "containsGeneric").need("Ptr<GenericsTy>(value)==Ptr<GenericsTy>(ty)")
    t, u, v, x, y = bvs("t u v x y")

    # Three binders; terminal leaves are not members of the domain.
    def walk(start, links, check=True):
        current = start
        stopped = BoolVal(False)
        seen = []
        for _ in range(4):
            hit = oneof(current, *links.keys())
            revisit = oneof(current, *seen) if seen else BoolVal(False)
            stopped = Or(stopped, Not(hit), And(check, revisit))
            nxt = current
            for k, w in links.items():
                nxt = If(current == k, w, nxt)
            seen.append(current)
            current = If(stopped, current, nxt)
        return current, stopped

    pre = Distinct(t, u, v, x)
    result, end = walk(t, {t: u, u: v, v: x})
    proof(s, "chain_closure_three_hops", result, u, lambda q: q == x, "return first rename", pre)
    links = {t: x, u: y, v: t}
    proof(
        s,
        "three_binder_chain_termination",
        walk(t, links)[1],
        walk(t, links, False)[1],
        lambda r: r,
        "disable visited-set check",
        Distinct(t, u, v),
    )
    proof(
        s,
        "cyclic_rename_returns_entry",
        walk(t, {t: u, u: v, v: u})[0],
        t,
        lambda r: r == u,
        "return original binder at repeated node",
        pre,
    )
    s = body(M, "removeTypeSubst").need("mapping.entries.remove(Ptr<GenericsTy>(tyVar))")
    proof(
        s,
        "reduced_subst_excludes_full_rename_path",
        And(oneof(y, t, u, v), y != t, y != u),
        And(oneof(y, t, u, v), y != u),
        lambda ok: ok == (y == v),
        "remove only final visited binder",
        pre,
    )
    s = body("MultiTypeSubstUtils", "GenerateTypeMapping", "func GenerateTypeMapping(decl:").need(
        "generic.typeParameters.size==typeArgs.size", "substituteMapping.Put(genTy,typeArgs[idx])"
    )
    validA, validB, formal = Bools("validA validB formal")
    valid = s.guard(
        "Ty.IsTyCorrect",
        {
            "Ty.IsTyCorrect(generic.typeParameters[idx].GetTy())": validA,
            "Ty.IsTyCorrect(typeArgs[idx])": validB,
        },
    )
    put = And(t == u, ULT(x, u), valid, formal)
    obligations(
        s,
        "mapping",
        put,
        [
            ("formal_defined", validA, validA),
            ("actual_defined", validB, validB),
            ("arity_alignment", ULT(x, t), t == u),
        ],
    )
    s = body(
        "MultiTypeSubstUtils", "generateTypeMappingByArgs", "func generateTypeMappingByArgs(srcArgs"
    ).need(
        "srcArgs.size!=instantiateArgs.size",
        "generateTypeMappingByArgs(srcTy.typeArgs,instantiateTy.typeArgs)",
    )
    reject = s.guard(
        "srcTy.kind",
        {
            "srcTy.kind!=instantiateTy.kind": x != y,
            "sameDeclOpt(Ty.GetDeclPtrOfTy(srcTy),Ty.GetDeclPtrOfTy(instantiateTy))": t == u,
        },
    )
    obligations(
        s,
        "nested_extend",
        Not(reject),
        [("nominal_identity", t == u, t == u), ("constructor_kind", x == y, x != y)],
    )
    s = body(M, "instantiateArgs").need(
        "Array<Ty>(args.size,{i=>GetInstantiatedTy(args[i],typeMapping)})"
    )
    proof(
        s,
        "map_over_arguments_preserves_order",
        [subst(a, t, u, x, y) for a in [u, t, u]],
        [x, y, x],
        lambda z: product(z, [y, x, y]),
        "use reversed input positions",
        t != u,
    )
    s = body(M, "GetInstantiatedTy").need(
        "typeMapping.IsEmpty()||!Ty.IsTyCorrect(ty)||!NeedsInstantiation(ty)",
        "getInstantiatedGenericTy(gen,typeMapping)",
    )
    # Identify factory selected for each successful dynamic cast. Distinguish
    # shared kind tags (ClassThis/Class and RefEnum/Enum) by factory.
    cases = re.findall(r"as((?!Generics)\w+Ty)\)\)\{(.*?)(?:returnGet(\w+Ty)\((.*?)\})", s.s)
    factories = {cast: (factory, args) for cast, _, factory, args in cases}
    constructors = "Array VArray Pointer Tuple Func ClassThis Class Interface Struct RefEnum Enum TypeAlias Union Intersection".split()
    for i, k in enumerate(constructors):
        factory, args = factories[k + "Ty"]
        assert factory == ("Function" if k == "Func" else k) + "Ty", (k, factory)
        unary = k in ["Array", "VArray", "Pointer"]
        if unary:
            assert "GetInstantiatedTy(" in args
        elif k not in ["Tuple", "Func"]:
            assert "instantiateArgs(" in args
        else:
            s.need("let " + ("params" if k == "Func" else "args") + "=instantiateArgs(")
    # Quantify over all 14 dynamic constructors. Compress children to two
    # binders plus a concrete leaf. One-argument constructors have no tail.
    kind = bv("constructor", 8)
    pre = And(ULT(kind, len(constructors)), Distinct(t, u, x), y != t, y != u)

    def rebuild(missing=None):
        result = BoolVal(False)
        for i, k in enumerate(constructors):
            factory, args = factories[k + "Ty"]
            if "GetInstantiatedTy(" in args:
                leaves = [t]
            elif "instantiateArgs(" in args or "params,ret" in args or args.startswith("args,"):
                leaves = [t, u, v]
            else:
                raise ValueError(args)
            new = [subst(a, t, u, x, y) for a in leaves]
            if missing == k:
                new[-1] = leaves[-1]
            result = If(kind == i, allof(Not(oneof(a, t, u)) for a in new), result)
        return result

    proof(
        s,
        "factory_dispatch_full_substitution_closed",
        rebuild(),
        rebuild("RefEnum"),
        lambda ok: ok,
        "retain final ref-enum argument",
        And(pre, oneof(v, t, u, x, y)),
    )
    for base, derived in [("Class", "ClassThis"), ("Enum", "RefEnum")]:
        # Both dynamic casts can succeed. First-match dispatch must keep the specific tag.
        is_special = Bool("special")
        order = sorted([base, derived], key=lambda k: s.s.index("as" + k + "Ty)"))
        selected = If(
            Or(is_special, order[0] == base),
            val(constructors.index(order[0])),
            val(constructors.index(order[1])),
        )
        proof(
            s,
            derived.lower() + "_preserves_specific_tag",
            selected,
            val(constructors.index(base)),
            lambda r: (r == constructors.index(derived)) == is_special,
            "test base cast first",
        )
    s.need(
        "let ret=GetInstantiatedTy(funcTy.retTy,typeMapping)",
        "let cfg=funcTy.CopyConfig()",
        "GetFunctionTy(params,ret,cfg:cfg)",
    )
    proof(
        s,
        "instantiate_function_result_closure",
        subst(u, t, u, x, y),
        u,
        lambda z: z == y,
        "skip return substitution",
        t != u,
    )
    # Array substitution also folds nested dimensions, unlike VArray.
    s = body(M, "GetArrayTy", "elemTy:").need(
        "realDims+=arrayTy.dims", "realElemTy=arrayTy.typeArgs[0]", "payload:realDims"
    )
    d, e = bvs("outer inner", 64)
    proof(
        s,
        "array_rank_conservation",
        d + e,
        d,
        lambda r: ZeroExt(1, r) == ZeroExt(1, d) + ZeroExt(1, e),
        "drop nested dimensions",
        BVAddNoOverflow(d, e, False),
    )
    s = body(M, "GetVArrayTy").need("payload:UInt64(size)")
    body(M, "DecodeVArraySize").need("return Int64(payload)")
    proof(
        s,
        "varray_signed_payload_roundtrip",
        Extract(63, 0, d),
        wide(Extract(31, 0, d)),
        lambda r: r == d,
        "narrow signed size to 32 bits",
    )
    s = body(M, "GetUnionTy").need("tys.size==0", "tys.size==1", "return tys[0]")
    proof(
        s,
        "union_singleton_normal_form",
        If(t == 0, val(INVALID), If(t == 1, x, y)),
        If(t == 0, val(INVALID), y),
        lambda r: Implies(t == 1, r == x),
        "intern singleton wrapper",
    )


sema()


def bounds():
    s = body(
        "TypeCheckGeneric",
        "CheckGenericDeclInstantiation",
        "(typeManager: TypeManager, decl: Option<Decl>",
    ).need(
        "!typeManager.CheckGenericDeclInstantiation",
        "return CheckInstTyWithUpperbound(typeManager,typeMapping)",
    )
    n, m = bvs("n m", 64)
    managed, witness = Bools("manager_check strict_bounds")
    allowed = And(
        Not(
            s.guard(
                "typeArgs", {"typeArgs.isEmpty()": n == 0, "genericParams.size!=typeArgs.size": m != n}
            )
        ),
        managed,
        witness,
    )
    obligations(
        s,
        "generic_call",
        allowed,
        [
            ("nonempty", UGT(n, 0), n == 0),
            ("arity", n == m, m != n),
            ("strict_bounds", witness, witness),
            ("manager_constraints", managed, managed),
        ],
    )
    s = body("TypeCheckGeneric", "CheckInstTyWithUpperbound", "(typeManager:").need(
        "for(upperBound in genericTy.upperBounds)", "GetInstantiatedTy(upperBound,typeMapping)"
    )

    def check(i):
        same, ctype, sub, boxed = Bools(f"same{i} ctype{i} sub{i} boxed{i}")
        opt = s.take(r"allowOptionBox:(true|false)") == "true"
        fail = s.guard(
            "(SameTy",
            {
                "SameTy(ty,upperBoundTy)": same,
                "ty.IsCType()": ctype,
                "typeManager.IsSubtype(ty,upperBoundTy,implicitBoxed:true,allowOptionBox:false)": Or(
                    sub, And(opt, boxed)
                ),
            },
        )
        return Not(fail), same, ctype, sub, boxed

    (a, p, c, r, o), (b, *_) = map(check, [0, 1])
    proof(
        s,
        "all_substituted_bounds_required",
        And(a, b),
        Or(a, b),
        lambda ok: Implies(ok, r),
        "accept any bound",
    )
    proof(
        s,
        "no_option_boxing_witness",
        a,
        flip(a, r, Or(r, o)),
        lambda ok: Implies(ok, r),
        "allow option boxing",
    )
    proof(
        s,
        "reject_ctype_self_witness",
        a,
        flip(a, c, BoolVal(False)),
        lambda ok: Implies(ok, Not(And(p, c))),
        "skip CType identity exclusion",
    )
    s = body(M, "CheckGenericConstraints").need(
        "GetInstantiatedTy(upperBound.GetTy().getOrThrow(),instantiateMap)",
        "if(isNotGeneric&&typeNotMatch)",
        "for(assumptionUpper in genericTy.upperBounds)",
        "if(IsSubtype(assumptionUpper,upperBoundTy))",
        "if(!satisfyConstraint&&typeNotMatch)",
    )
    generic, direct, has, left, right = Bools("generic direct has left right")
    sat = Or(direct, And(generic, has, Or(left, right)))
    proof(
        s,
        "concrete_bound_requires_direct_subtype",
        sat,
        flip(sat, generic, BoolVal(True)),
        lambda z: Implies(And(z, Not(generic)), direct),
        "borrow assumptions for concrete types",
    )
    proof(
        s,
        "generic_second_assumption_suffices",
        sat,
        flip(sat, right, BoolVal(False)),
        lambda z: Implies(And(generic, has, right), z),
        "stop after first assumption",
    )
    proof(
        s,
        "unbounded_generic_needs_direct_proof",
        sat,
        flip(sat, has, BoolVal(True)),
        lambda z: Implies(And(z, Not(has)), direct),
        "read stale assumption on empty set",
    )
    s = body(Q, "SubtypeArguments").need(
        "count!=types.ReadType(parent).argLen",
        "isFunction&&i+1<count",
        "!Subtype(parentArg,childArg,checking)",
        "!Subtype(childArg,parentArg,checking)",
    )
    # Use subset inclusion as a nontrivial partial-order model for child subtype calls.
    xs = bvs("x0 x1 x2", 8)
    ys = bvs("y0 y1 y2", 8)
    sub = lambda x, y: (x & y) == x

    def variance(fn, limit):
        return allof(
            If(And(fn, i + 1 < limit), sub(y, x), sub(x, y)) for i, (x, y) in enumerate(zip(xs, ys))
        )

    for key, fn, k, law in [
        ("function_parameters_contravariant", True, 2, lambda z: Implies(z, sub(ys[1], xs[1]))),
        ("function_result_covariant", True, 4, lambda z: Implies(z, sub(xs[2], ys[2]))),
        (
            "tuple_components_covariant",
            False,
            3,
            lambda z: Implies(z, allof(sub(x, y) for x, y in zip(xs, ys))),
        ),
    ]:
        proof(s, key, variance(fn, 3), variance(True, k), law, "misplace contravariant prefix boundary")
    s = body(Q, "ArenaExtensionBoundsImpliedByNominal").need(
        "extRow.argLen!=targetDef.genericParams.len",
        "extToTarget.contains(arg)",
        "extToTarget[arg]=targetParam",
        "ArenaOptSubstitute(types,types.TypeAuxiliary(binder,j),extToTarget)",
        "types.TypeAuxiliary(targetParam,k)==expected",
        "if(!found){return false}",
    )
    t, u, x, y, f, g, h, i = bvs("t u x y f g h i")
    e1, e2 = subst(f, t, u, x, y), subst(g, t, u, x, y)
    implies = And(t != u, oneof(e1, h, i), oneof(e2, h, i))
    proof(
        s,
        "extend_renamed_bounds_subset",
        implies,
        And(t != u, oneof(f, h, i), oneof(g, h, i)),
        lambda z: Implies(z, And(oneof(e1, h, i), oneof(e2, h, i))),
        "compare raw extension bounds",
    )
    proof(
        s,
        "extend_bound_permutation",
        implies,
        And(t != u, e1 == h, e2 == i),
        lambda z: Implies(And(t != u, e1 == i, e2 == h), z),
        "zip instead of searching",
    )
    proof(
        s,
        "extend_mapping_injective",
        implies,
        flip(implies, t != u, BoolVal(True)),
        lambda ok: Implies(ok, t != u),
        "permit repeated extension parameter",
    )
    s = body(Q, "ExtensionBindings").need(
        "!ArenaBindReceiver",
        "if(param==actual&&bound==rawBound){continue}",
        "if(!Subtype(actual,bound,checking))",
        "applicable=false",
    )
    ok = Or(And(t == x, f == e1), direct)
    proof(
        s,
        "nonidentity_extension_checks_subtype",
        ok,
        Or(t == x, direct),
        lambda z: Implies(And(z, e1 != f), direct),
        "skip changed self bound",
        And(t == x, u != t),
    )
    proof(
        s,
        "changed_actual_checks_unchanged_bound",
        ok,
        Or(f == e1, direct),
        lambda z: Implies(And(z, t != x), direct),
        "skip every unchanged bound",
    )


bounds()


def mono():
    s = body(G, "Instantiate").need(
        "mapping.entries.size!=params.typeParameters.size",
        "mapping.entries.ValueAt(i).HasGeneric()",
        "mapping.Put(parent.subst.entries.KeyAt(i).value,parent.subst.entries.ValueAt(i))",
        "return Register(decl,MonoBindings(mapping),owner)",
    )
    generic, helper, policy, a, b = Bools("generic helper policy free_a free_b")
    n, m = bvs("actual formal", 64)
    go = And(Or(helper, policy), Or(Not(generic), m == n), Not(a), Not(b))
    obligations(
        s,
        "mono_instantiate",
        go,
        [
            ("arity", Implies(generic, m == n), m == n),
            ("no_open_argument", Not(Or(a, b)), b),
            ("policy", Implies(Not(helper), policy), policy),
        ],
    )
    s = body(G, "Register").need(
        "if(let Some(existing)<-catalog.Find(decl,subst)){return existing}",
        "activeDeclCount[decl.objectId]=count+1",
        "catalog.Add(item)",
        "PushWalk(decl,ctx,Some(item))",
    )
    lim = s.num(r"count>=(\d+)")
    good, free, hit = Bools("well_typed free hit")
    publish = And(
        Not(hit),
        Not(
            s.guard("!Ty.IsTyCorrect", {"Ty.IsTyCorrect(concrete)": good, "concrete.HasGeneric()": free})
        ),
        n < lim,
    )
    obligations(
        s,
        "catalog",
        publish,
        [
            ("closed_declaration", Not(free), free),
            ("no_duplicate_item", Not(hit), hit),
            ("correct_type", good, good),
            ("recursion_limit", n + 1 <= lim, n < lim, n <= lim),
        ],
        n >= 0,
    )
    s = body(G, "NormalizeComposite").need(
        "let cfg=fn.CopyConfig()",
        "cfg.isClosureTy=false",
        "cfg.noCast=false",
        "tm.GetFunctionTy(params,ret,cfg:cfg)",
    )
    # Project the copied config to closure/noCast and two mode bytes.
    cfg = bv("config", 18)
    mask = val(65535, 18)
    result = cfg & mask
    proof(
        s,
        "normalize_modes_roundtrip",
        result,
        cfg & val(255, 18),
        lambda r: Extract(15, 0, r) == Extract(15, 0, cfg),
        "clear return mode byte",
    )
    proof(
        s,
        "normalize_erases_ephemeral_flags",
        result,
        cfg & val(131071, 18),
        lambda r: Extract(17, 16, r) == 0,
        "retain closure flag",
    )
    s = body("InstantiationPolicy", "RequireInstantiation").need(
        "prev|computedBit|valueBit",
        "(prev|computedBit)&(!valueBit)",
        "(bits&computedBit)!=0u8",
        "(bits&valueBit)!=0u8",
    )
    bits = bv("cache", 8)
    value, eager = Bools("value eager")

    def mask(key, mode):
        hi, lo = map(int, re.search(key + r":UInt8=if\(eager\)\{(\d+)u8\}else\{(\d+)u8\}", s.s).groups())
        return If(mode, val(hi, 8), val(lo, 8))

    mark, data = mask("computedBit", eager), mask("valueBit", eager)
    other = mask("computedBit", Not(eager)) | mask("valueBit", Not(eager))
    put = lambda old, v: If(v, old | mark | data, (old | mark) & ~data)
    nxt = put(bits, value)
    proof(
        s,
        "instantiation_cache_read_after_write",
        nxt,
        bits | mark | data,
        lambda r: And((r & mark) != 0, ((r & data) != 0) == value),
        "set positive bit on negative answer",
    )
    proof(
        s,
        "instantiation_cache_eager_isolation",
        nxt,
        nxt & ~other,
        lambda r: (r & other) == (bits & other),
        "clobber opposite cache lane",
    )
    proof(
        s,
        "instantiation_cache_last_write",
        put(nxt, Not(value)),
        nxt,
        lambda r: r == put(bits, Not(value)),
        "ignore update",
    )
    s = body("ArenaMonoFunctions", "ConcreteBindings").need(
        "if(arg.HasGeneric()){return None}",
        "ty.HasGeneric()){return None}",
        "if(value.HasGeneric()){return None}",
        "mapping.Put(formal,value)",
    )
    arg, recv, bound = Bools("open_arg open_receiver open_binding")
    ok = Not(Or(arg, recv, bound))
    obligations(
        s,
        "concrete_bindings",
        ok,
        [
            ("resolved_argument", Not(arg), arg),
            ("receiver_closed", Not(recv), recv),
            ("lexical_value_closed", Not(bound), bound),
        ],
    )
    s = body("ArenaMonoFunctions", "MatchesLexicalScope").need(
        "item.subst.Get(ty)??continue",
        "mapping.Get(ty)})??return false",
        "if(!SameMonoType(actual,expected)){return false}",
    )
    present, expected, match = Bools("present expected match")
    ok = Implies(expected, And(present, match))
    proof(
        s,
        "lexical_capture_agrees",
        ok,
        Implies(expected, present),
        lambda r: Implies(And(r, expected), match),
        "skip structural comparison",
    )
    proof(
        s,
        "lexical_capture_must_exist",
        ok,
        Implies(And(expected, present), match),
        lambda r: Implies(And(r, expected), present),
        "skip absent active binding",
    )
    s = body("ArenaMonoFunctions", "SameMonoType").need(
        "left.HasGeneric()||right.HasGeneric()",
        "MonoNominalId(left)!=MonoNominalId(right)",
        "if(!SameMonoType(left.TypeArgAt(i),right.TypeArgAt(i)))",
    )
    terms = [
        "f.SameModes(r)",
        "f.isClosureTy!=r.isClosureTy",
        "f.isC!=r.isC",
        "f.hasVariableLenArg!=r.hasVariableLenArg",
        "f.noCast!=r.noCast",
    ]
    match = s.guard("!f.SameModes", dict(zip(terms, Bools("modes closure c varied nocast"))))
    proof(
        s,
        "mono_function_mode_consistency",
        Not(match),
        flip(Not(match), Bool("modes")),
        lambda z: Implies(z, Bool("modes")),
        "invert SameModes",
    )
    s = body("ArenaMonoFunctions", "FindItem").need(
        "SameMonoBindings(item.subst,mapping)",
        "previous.mangledName!=item.mangledName",
        "throw IllegalStateException",
    )
    proof(
        s,
        "catalog_alias_ambiguity_excluded",
        Not(And(a, b, n != m)),
        Not(And(a, b, n == m)),
        lambda z: Implies(And(z, a, b), n == m),
        "invert previous symbol comparison",
    )


mono()


def composition():
    # Fold the set of free T/U/V occurrences in a type DAG into three bits.
    # Products take union. The output mask row for a mapped leaf may itself
    # contain variables. This abstraction forgets positions but no free name.
    src = body(Q, "ArenaOptSubstitute")
    rel = body(Q, "IsGenericRelated").need(
        "TypeKind.TYPE_GENERIC",
        "for(i in 0..row.argLen)",
        "IsGenericRelated(types,types.TypeArgument(id,i))",
    )
    a, b, c, t, u, v, x, y, z = bvs("a b c t u v x y z", 3)

    def apply(f, rows):
        out = val(0, 3)
        for i, r in enumerate(rows):
            out = out | If(Extract(i, i, f) == 1, r, val(0, 3))
        return out

    first = [t, u, v]
    second = [x, y, z]
    leafwise = [apply(r, second) for r in first]
    proof(
        src,
        "substitution_composition_on_free_sets",
        apply(apply(a, first), second),
        apply(apply(a, second), first),
        lambda q: q == apply(a, leafwise),
        "exchange consecutive substitutions",
    )
    proof(
        src,
        "substitution_distributes_over_product",
        apply(a | b, first),
        apply(a & b, first),
        lambda q: q == (apply(a, first) | apply(b, first)),
        "intersect child occurrence sets",
    )
    proof(
        rel,
        "recursive_free_scan_matches_union",
        Or(a != 0, b != 0, c != 0),
        Or(a != 0, c != 0),
        lambda q: q == ((a | b | c) != 0),
        "skip middle occurrence set",
    )
    reg = body(G, "Register")
    proof(
        reg,
        "registration_closed_after_two_stage_substitution",
        apply(apply(a, first), second) == 0,
        apply(a, second) == 0,
        lambda ok: Implies(
            ok, allof(Implies(Extract(i, i, a) == 1, r == 0) for i, r in enumerate(leafwise))
        ),
        "check original binder names instead of owner-renamed names",
    )
    s = body(D, "RegisterType")
    # Complete concrete bindings for every used variable. Missing keys map
    # to their own bit. A third unused formal is allowed to remain unmapped.
    covered = bv("covered", 3)
    rows = [If(Extract(i, i, covered) == 1, val(0, 3), val(1 << i, 3)) for i in range(3)]
    proof(
        s,
        "clone_all_registered_roots_closed",
        apply(a | b | c, rows),
        apply(a | b | c, rows[:2] + [val(4, 3)]),
        lambda mask: mask == 0,
        "leave final covered formal unresolved",
        ((a | b | c) & ~covered) == 0,
    )
    inst = body(G, "Instantiate")
    proof(
        inst,
        "owner_extension_cannot_reopen_disjoint_closed_substitution",
        apply(a, rows),
        apply(a, [val(1, 3)] + rows[1:]),
        lambda mask: mask == 0,
        "overwrite closed method binding with unresolved owner binder",
        And((a & ~covered) == 0, ULT(covered, 4)),
    )
    # Alias recursion limits are shared by both expansion paths.
    text = (ROOT / FILES[M]).read_text()
    depth_cap, step_cap = [
        int(re.search("MAX_TYPE_ALIAS_EXPANSION_" + k + r": Int64 = (\d+)", text)[1])
        for k in ["DEPTH", "STEPS"]
    ]
    depth, steps = bvs("depth steps", 64)
    for fn in ["substituteAlias", "instantiateAliasTarget"]:
        s = body(M, fn).need("budget.exceeded=true", "budget.steps++")
        fail = s.guard(
            "depth>",
            {
                "depth>MAX_TYPE_ALIAS_EXPANSION_DEPTH": depth > depth_cap,
                "budget.steps>=MAX_TYPE_ALIAS_EXPANSION_STEPS": steps >= step_cap,
            },
        )
        if fn == "substituteAlias":
            proof(
                s,
                "alias_budget_one_step_preservation",
                fail,
                flip(fail, steps >= step_cap, steps > step_cap),
                lambda bad: Implies(Not(bad), steps + 1 <= step_cap),
                "permit one extra expansion",
                And(depth >= 0, steps >= 0),
            )
        else:
            proof(
                s,
                "alias_depth_shared_cutoff",
                fail,
                flip(fail, depth > depth_cap, depth > depth_cap + 1),
                lambda bad: Implies(Not(bad), depth <= depth_cap),
                "increase nested target depth only",
                And(depth >= 0, steps >= 0),
            )


composition()
