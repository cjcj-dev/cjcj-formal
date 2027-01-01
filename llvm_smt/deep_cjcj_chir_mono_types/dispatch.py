"""VTable construction, extension dispatch and frozen-instance selection."""

from engine import *


def tables():
    x, y, t, u, v, w, i, j = bvs("x y t u v w i j")
    s = body(V, "PatchTableTypes").need(
        "rows[i]=(ArenaRemapId(parent,ids),methods)", "var slot=methods[j]", "methods[j]=slot"
    )
    remapped = re.findall(r"slot\.(\w+)=ArenaRemapId\(slot\.\1,ids\)", s.s)
    r = body("ArenaIds", "ArenaRemapId").need(
        "!ArenaIsProvisionalId(id)", "mapping[ArenaProvisionalIndex(id)]", "mapped<ARENA_PROVISIONAL_BIT"
    )
    b = body("ArenaIds", "ArenaIsProvisionalId")
    body("ArenaIds", "ArenaProvisionalIndex").need("id^ARENA_PROVISIONAL_BIT")
    mapping = Array("mapping", BitVecSort(32), BitVecSort(32))

    def provisional(z):
        return expression(
            b.s, {"id!=ARENA_INVALID_ID": z != INVALID, "(id&ARENA_PROVISIONAL_BIT)!=0": (z & TAG) != 0}
        )

    def resolve(z):
        return If(provisional(z), Select(mapping, z ^ TAG), z)

    pre = ULT(Select(mapping, x ^ TAG), TAG)
    proof(
        r,
        "patch_committed_id_fixed_point",
        resolve(resolve(x)),
        resolve(x) ^ TAG,
        lambda z: z == resolve(x),
        "retag committed result",
        pre,
    )
    proof(
        b,
        "invalid_id_never_remapped",
        provisional(x),
        (x & TAG) != 0,
        lambda p: Implies(p, x != INVALID),
        "ignore optional sentinel",
    )
    # Array extensionality for a symbolic in-range method index.
    for name in ["signature", "originalType", "parent", "returnType"]:
        col = Array(name, BitVecSort(32), BitVecSort(32))
        z = Select(col, i)
        write = Store(col, i, resolve(z)) if name in remapped else col
        proof(
            s,
            "patch_preserves_" + name.lower() + "_index",
            write,
            Store(col, i + 1, resolve(z)),
            lambda arr: Select(arr, j) == If(j == i, resolve(z), Select(col, j)),
            "write next method slot",
        )
    s = body(V, "VTableOverride").need("var result=method")
    keep = re.findall(r"result\.(\w+)=slot\.\1", s.s)
    for field in ["signature", "genericParams", "name", "implementation", "returnType"]:
        retained = field in ["signature", "genericParams", "name"]
        # Resolve an arbitrary inherited slot after an override, including nonmatching slots.
        arr = Array("base_" + field, BitVecSort(32), BitVecSort(32))
        read = lambda inherit: Select(Store(arr, i, Select(arr, i) if inherit else x), j)
        proof(
            s,
            "override_" + field.lower() + "_alignment",
            read(field in keep),
            read(field not in keep),
            lambda z: z == If(And(j == i, not retained), x, Select(arr, j)),
            "take " + field + " from opposite method",
        )
    s = body(V, "Merge").need(
        "for(i in 0..entries.size)",
        "entries[i]=VTableOverride(entries[i],method)",
        "break",
        "if(!add){return}",
        "entries.add(method)",
    )
    first, second, virt, cls, same, ancestor = Bools("first second virt cls same ancestor")
    slots = Array("slots", BitVecSort(32), BitVecSort(32))
    merged = If(first, Store(slots, 0, x), If(second, Store(slots, 1, x), slots))
    proof(
        s,
        "merge_first_match_only",
        merged,
        If(second, Store(merged, 1, x), merged),
        lambda z: Implies(first, Select(z, 1) == Select(slots, 1)),
        "continue past first matching overload",
    )
    proof(
        s,
        "merge_keeps_base_method_offset",
        merged,
        If(first, Store(slots, 1, x), slots),
        lambda z: Implies(And(Not(first), second), Select(z, 1) == x),
        "write wrong matched offset",
    )
    add = And(t != INVALID, virt)
    stop = s.guard(
        "add&&",
        {
            "add": add,
            "ArenaOptKind(types,method.parent,TypeKind.TYPE_CLASS)": cls,
            "ArenaOptSameType(types,method.parent,parent)": same,
            "IsAncestor(method.parent,parent)": ancestor,
        },
    )
    append = And(add, Not(And(Or(first, second), stop)))
    proof(
        s,
        "merge_no_duplicate_inherited_slot",
        append,
        flip(append, ancestor),
        lambda z: Implies(And(first, Not(same), ancestor), Not(z)),
        "invert ancestor test",
    )
    proof(
        s,
        "merge_new_virtual_appended_on_miss",
        append,
        And(append, first),
        lambda z: Implies(And(add, Not(first), Not(second)), z),
        "require existing match",
    )
    s = body(V, "BindOwner").need(
        "ArenaOptBind(types,def.typeId,ty,bindings)",
        "for(ext in ArenaExtensions(types,ty))",
        "bindings[param]=types.TypeArgument(ty,i)",
    )

    # Two distinct direct generic arguments of a well-formed extension pattern.
    def bind(a, b):
        return Store(Store(mapping, t, a), u, b)

    law = lambda arr: And(
        Select(arr, t) == x,
        Select(arr, u) == y,
        Implies(And(w != t, w != u), Select(arr, w) == Select(mapping, w)),
    )
    proof(
        s,
        "extend_receiver_positional_specialization",
        bind(x, y),
        bind(y, x),
        law,
        "swap actual receiver indices",
        t != u,
    )
    s = body(V, "MergeSibling").need(
        "for((key,value)in inherited where !bindings.contains(key)){bindings[key]=value}"
    )
    proof(
        s,
        "sibling_never_overwrites_direct_binding",
        If(first, x, y),
        y,
        lambda z: Implies(first, z == x),
        "remove inherited-key filter",
    )
    s = body(V, "Generate").need(
        "if(sibling==id){continue}",
        "hierarchy.ExtensionBindings(def.extendedType,sibling,HashSet<UInt64>())??continue",
        "MergeSibling(rows,types.ReadDefinition(sibling),bindings)",
    )
    sibling = And(t != u, first)
    obligations(
        s, "sibling", sibling, [("not_self", t != u, t != u), ("bound_witness_required", first, first)]
    )
    s = body(T, "IndexExtensions").need(
        "Attribute.GENERIC_INSTANTIATED",
        "extendsByDef[target.defId].add(id)",
        "extendsByBuiltinKind[target.kind].add(id)",
    )
    inst = Bool("inst")
    admissible = Not(
        s.guard(
            "def.extendedType",
            {
                "def.extendedType==ARENA_INVALID_ID": x == INVALID,
                "ArenaOptAttr(def.attrBits,def.attrHigh,Attribute.GENERIC_INSTANTIATED)": inst,
            },
        )
    )
    nominal, builtin = And(admissible, y != INVALID), And(admissible, y == INVALID)
    proof(
        s,
        "extend_index_unique_partition",
        Xor(nominal, builtin),
        Xor(nominal, admissible),
        lambda z: z == And(x != INVALID, Not(inst)),
        "also index nominals by builtin kind",
    )
    s = body(D, "ArenaDispatchTables.init").need(
        "IndexTable(parent,id,id,table)",
        "IndexTable(parent,extended,id,table)",
        "primitiveTables[key].add((id,table))",
    )
    put = s.guard("extended!=", {"extended!=ARENA_INVALID_ID": t != INVALID, "extended!=id": t != u})
    proof(
        s,
        "extend_index_distinct_receiver_bucket",
        put,
        flip(put, t != u),
        lambda z: Implies(z, t != u),
        "duplicate self receiver entry",
    )
    s = body(D, "Method").need(
        "UInt32(slot.offset)",
        "annotation.bits>=UInt64(types.FunctionCount())",
        "return UInt32(annotation.bits)",
    )
    off = bv("offset", 64)
    valid = Not(s.guard("slot.offset", {"slot.offset>=UInt64(table.methods.len)": UGE(off, wide(x))}))
    proof(
        s,
        "dispatch_offset_narrowing_lossless",
        valid,
        ULT(Extract(31, 0, off), x),
        lambda z: Implies(z, wide(Extract(31, 0, off)) == off),
        "narrow before length check",
    )
    proof(
        s,
        "dispatch_index_in_bounds",
        valid,
        ULE(off, wide(x)),
        lambda z: Implies(z, ULT(Extract(31, 0, off), x)),
        "allow offset equal to length",
    )
    raw = ULT(off, wide(y))
    proof(
        s,
        "wrapped_target_in_function_domain",
        raw,
        ULE(off, wide(y)),
        lambda z: Implies(z, ULT(Extract(31, 0, off), y)),
        "allow one past function table",
    )
    names, static, expected, defined, abstract = Bools("names static expected defined abstract")
    ok = And(
        valid,
        Not(
            s.guard(
                "!slot.MatchesName",
                {
                    "slot.MatchesName(types,row.name)": names,
                    "ArenaOptAttr(row.attrBits,row.attrHigh,Attribute.STATIC)!=slot.staticCall": static
                    != expected,
                },
            )
        ),
        t != INVALID,
        Not(
            s.guard(
                "!declaration.defined",
                {
                    "declaration.defined": defined,
                    "ArenaOptAttr(declaration.attrBits,declaration.attrHigh,Attribute.ABSTRACT)": abstract,
                },
            )
        ),
    )
    obligations(
        s,
        "dispatch",
        ok,
        [
            ("name_matches", names, names),
            ("static_kind_matches", static == expected, static != expected),
            ("no_pure_target", Implies(abstract, defined), defined),
        ],
    )
    s = body(D, "DeclaringReceiver").need("if(ancestors.size==1){ancestors[0]}else{ARENA_INVALID_ID}")
    proof(
        s,
        "diamond_requires_unique_instantiation",
        If(x == 1, t, val(INVALID)),
        If(UGT(x, 0), t, val(INVALID)),
        lambda z: Implies(z != INVALID, x == 1),
        "take first nonempty ancestor",
    )
    s = body(D, "ArenaDispatchTables.Resolve").need(
        "target=method thisType=self", "IsPrivateTarget(target)"
    )
    old, found, self0, self1 = bvs("old found self0 self1")
    reject = s.guard(
        "self==",
        {
            "self==ARENA_INVALID_ID": self1 == INVALID,
            "target!=ARENA_INVALID_ID": old != INVALID,
            "method!=target": old != found,
            "self!=thisType": self0 != self1,
        },
    )
    obligations(
        s,
        "closed_world_consensus",
        Not(reject),
        [
            ("same_implementation", old == found, old != found),
            ("same_specialized_self", self0 == self1, self0 != self1),
            ("declaring_receiver_exists", self1 != INVALID, self1 == INVALID),
        ],
        old != INVALID,
    )


tables()


def signatures():
    n, m, x, y, t, u = bvs("n m x y t u")
    static, other, pure, waspure, modal, compatible = Bools(
        "static static_candidate pure waspure modal compatible"
    )
    s = body(V, "ArenaFuncSigIsMatched").need(
        "bindings[types.DeclarationIdAt(slot.genericParams,i)]=types.DeclarationIdAt(candidate.genericParams,i)",
        "ArenaOptSubstitute(types,types.TypeArgument(slot.signature,i),bindings)",
        "i==0&&!isStatic",
        "!VTableParamEquivalent",
    )
    header = s.guard(
        "slot.name",
        {
            "slot.name!=candidate.name": x != y,
            "slot.genericParams.len!=candidate.genericParams.len": n != m,
            "types.ReadType(slot.signature).argLen!=types.ReadType(candidate.signature).argLen": t != u,
        },
    )
    shape = s.guard(
        "isStatic",
        {
            "isStatic!=ArenaOptAttr(candidate.attrBits,candidate.attrHigh,Attribute.STATIC)": static
            != other,
            "VTablePure(types.ReadFunction(candidate.implementation))": pure,
            "VTablePure(types.ReadFunction(slot.implementation))": waspure,
        },
    )
    matched = And(Not(header), Not(shape), If(Not(static), modal, compatible))
    obligations(
        s,
        "slot_signature",
        matched,
        [
            ("spelling", x == y, x != y),
            ("generic_arity", n == m, n != m),
            ("parameter_arity", t == u, t != u),
            ("dispatch_kind", static == other, static != other),
            ("no_abstract_regression", Implies(pure, waspure), pure),
            ("receiver_mode", Implies(Not(static), modal), modal),
            ("static_first_parameter", Implies(static, compatible), compatible),
        ],
        And(UGE(t, 2), UGE(u, 2)),
    )
    s = body(V, "VTableUnbox").need(
        "ty,TypeKind.TYPE_REFTYPE", "base,TypeKind.TYPE_BOXTYPE", "return types.TypeArgument(base,0)"
    )
    r, b = Bools("ref box")
    unbox = If(And(r, b), x, t)
    proof(
        s,
        "unbox_only_ref_of_box",
        unbox,
        If(Or(r, b), x, t),
        lambda z: Implies(z != t, And(r, b)),
        "accept bare ref or box",
    )
    s = body(V, "VTableAbiMatch").need(
        "!result&&ArenaOptKind(types,ty,TypeKind.TYPE_GENERIC)",
        "flags&2)==0",
        "(pointerAbi(a)&&pointerAbi(b))||VTableShapeMatch(types,a,b)",
    )
    result, c, ref, fn, gen, same = Bools("result c ref fn gen same")
    pointer = Or(ref, And(fn, Not(c)), And(Not(result), gen))
    proof(
        s,
        "generic_result_not_pointer_by_default",
        Or(same, pointer),
        Or(same, pointer, gen),
        lambda z: Implies(And(gen, result, z), same),
        "erase return position guard",
        And(Not(ref), Not(fn)),
    )
    proof(
        s,
        "c_function_not_managed_closure",
        pointer,
        Or(pointer, fn),
        lambda z: Implies(And(fn, c), Not(z)),
        "ignore C flag",
        And(Not(ref), Not(gen)),
    )
    s = body(Q, "ArenaMethodMatches").need(
        "if(i==0&&!isStatic)",
        "!IsGeneric(types,arg)&&!ArenaOptSameType(types,expected,arg)",
        "!relaxed||!ArenaOptSameType(types,types.WithModal(expected,0),types.WithModal(arg,0))",
    )
    relaxed = Bool("relaxed")
    ok = Or(gen, same, And(relaxed, compatible))
    proof(
        s,
        "strict_overload_preserves_argument_modes",
        ok,
        Or(gen, same, compatible),
        lambda z: Implies(And(z, Not(gen), Not(relaxed)), same),
        "relax first pass",
    )
    s = body(Q, "ArenaGetExpectedFunc", "owner: DefId").need(
        "for(relaxed in [false,true])", "for((id,raw)in candidates)", "return ArenaMethodResult"
    )
    # First candidate is relaxed-only. Later exact overloads must outrank it.
    exactA, exactB, looseA, looseB = Bools("exactA exactB looseA looseB")

    def pick(order):
        ans = val(INVALID)
        for flag, method in reversed(order):
            ans = If(flag, method, ans)
        return ans

    order = [(exactA, x), (exactB, y), (looseA, x), (looseB, y)]
    proof(
        s,
        "exact_overload_priority_across_candidates",
        pick(order),
        pick([order[i] for i in [0, 2, 1, 3]]),
        lambda z: Implies(And(Not(exactA), exactB), z == y),
        "exchange candidate and relaxation loops",
    )


signatures()


def specialize():
    n, m, t, u, x, y, z = bvs("args formals t u x y z")
    s = body(D, "Specialize").need(
        "if(!imported.contains(target))",
        "if(args.len!=fn.genericParams.len)",
        "if(ArenaOptGeneric(types,actual))",
        "bindings[binder]=actual",
        "!bindings.contains(binder)",
        "if(bindings.isEmpty())",
        "CreateInstFuncIfPossible",
    )
    recv, actual, owner, bound, matched = Bools("open_receiver open_actual owner has_binding matched")
    opened = s.guard(
        "receiver==",
        {"receiver==ARENA_INVALID_ID": t == INVALID, "ArenaOptGeneric(types,receiver)": recv},
    )
    blocked = s.guard(
        "binder==",
        {"binder==ARENA_INVALID_ID": x == INVALID, "types.ReadType(binder).auxLen!=0": y != 0},
    )
    # Focus an arbitrary actual, and an owner with at least one formal if present.
    erase = And(
        Not(opened), n == m, Not(actual), Not(blocked), Implies(owner, And(matched, bound, z == 0))
    )
    obligations(
        s,
        "specialize",
        erase,
        [
            ("receiver_closed", Not(recv), recv),
            ("arity", m == n, n == m),
            ("actual_closed", Not(actual), actual),
            ("binder_exists", x != INVALID, x == INVALID),
            ("no_erased_bound", y == 0, y != 0),
            ("owner_pattern_matches", Implies(owner, matched), matched),
            ("full_owner_bindings", Implies(owner, bound), bound),
            ("no_owner_constraint_erased", Implies(owner, z == 0), z == 0),
        ],
        And(n != 0, m != 0),
    )
    s = body(D, "ArenaOptGeneric").need(
        "if(id==ARENA_INVALID_ID){return false}",
        "for(i in 0..types.ReadType(id).argLen)",
        "ArenaOptGeneric(types,types.TypeArgument(id,i))",
    )

    def free(k):
        return s.guard(
            "ArenaOptKind",
            {
                "ArenaOptKind(types,id,TypeKind.TYPE_GENERIC)": k == K["GENERIC"],
                "ArenaOptKind(types,id,TypeKind.TYPE_THIS)": k == K["THIS"],
            },
        )

    f = Or(free(x), free(y), free(z))
    proof(
        s,
        "deep_this_blocks_clone",
        f,
        flip(f, z == K["THIS"], BoolVal(False)),
        lambda a: Implies(z == K["THIS"], a),
        "ignore nested This",
    )
    proof(
        s,
        "signature_generic_blocks_clone",
        f,
        flip(f, y == K["GENERIC"], BoolVal(False)),
        lambda a: Implies(y == K["GENERIC"], a),
        "skip generic parameter",
    )
    s = body(D, "RegisterType").need(
        "ArenaOptSubstitute(types,id,bindings)",
        "TypeKind.TYPE_THIS",
        "if(row.modal!=0){ArenaOptWithModal(types,receiver,row.modal)}else{receiver}",
        "RegisterType(types.TypeArgument(id,UInt32(i)),receiver,bindings,map)",
        "if(changed){types.InternType(row,args)}else{id}",
    )
    a, b = bvs("mode receiver_mode", 8)
    proof(
        s,
        "this_replacement_preserves_explicit_mode",
        If(a != 0, a, b),
        b,
        lambda r: Implies(a != 0, r == a),
        "omit explicit receiver view",
    )
    s = body(D, "CreateInstFuncIfPossible").need(
        "let signature=register(raw.signature)",
        "if(ArenaOptGeneric(types,signature)){return None}",
        "fn.genericParams=ArenaSpan()",
        "fn.signature=signature",
        "fn.attrBits&=UInt64.Max^",
        "fn.attrBits|=",
    )
    src = And(Not(f), matched)
    proof(
        s,
        "erased_signature_has_no_free_leaf",
        src,
        matched,
        lambda r: Implies(r, allof(Not(oneof(k, K["THIS"], K["GENERIC"])) for k in [x, y, z])),
        "omit open signature veto",
    )
    clear, add = s.s.split("fn.attrBits&=")[1].split("fn.attrBits|=")
    flags = lambda p: re.findall(r"ArenaAttr\(Attribute\.(\w+)\)", p)
    remove, insert = flags(clear), flags(add)
    bits = bv("attributes", 64)
    # Distinct attribute bits, abstracting their positions.
    token = {k: val(1 << i, 64) for i, k in enumerate(sorted(set(remove + insert)))}

    def update(removed, added):
        return (bits & ~sum(token[k] for k in removed)) | sum(token[k] for k in added)

    out = update(remove, insert)
    proof(
        s,
        "clone_clears_virtual_and_generic",
        out,
        update(remove[:-1], insert),
        lambda a: allof(
            (a & token[k]) == 0 for k in ["VIRTUAL", "GENERIC", "STATIC", "OVERRIDE", "IMPORTED"]
        ),
        "retain override flag",
    )
    proof(
        s,
        "clone_marks_new_instantiation",
        out,
        update(remove, insert[1:]),
        lambda a: (a & token["GENERIC_INSTANTIATED"]) != 0,
        "omit instantiated bit",
    )
    s = body(D, "FindExistingMono").need(
        "opCount<2",
        "Int64(opCount-1)",
        "Int64(types.ReadType(sig).argLen)-1",
        "paramCount!=expectedArgCount",
        "UInt32(paramCount))!=expectedRet",
        "body.Operand(expr,UInt32(i+1))",
        "if(!matched){continue}",
        "argsAndTargets[0]=body.CreateValue",
    )
    # n = operand count including callee. m = signature length including return.
    i = bv("paramIndex")
    ok = And(UGE(n, 2), wide(n) - 1 == wide(m) - 1, x == y, matched)
    proof(
        s,
        "mono_parameter_operand_alignment",
        ok,
        flip(ok, wide(n) - 1, wide(n)),
        lambda r: Implies(And(r, ULT(i, m - 1)), And(ULT(i + 1, n), UGT(i + 1, 0))),
        "count callee as parameter",
    )
    proof(
        s,
        "mono_return_index_is_last_argument",
        ok,
        flip(ok, wide(m) - 1, wide(m)),
        lambda r: Implies(r, n - 1 == m - 1),
        "include return in parameter count",
    )
    obligations(
        s,
        "existing_mono",
        ok,
        [("return_type_match", x == y, x == y), ("all_parameters_match", matched, matched)],
    )
    s = body(D, "ArenaDevirtOwnerApplies").need(
        "!ArenaOptBind(types,def.extendedType,receiver,bindings)",
        "(bindings.get(binder)??ARENA_INVALID_ID)==ARENA_INVALID_ID",
        "return !hasBounds||ArenaExtensionBoundsImpliedByNominal(types,def)",
    )
    applies = And(matched, x != INVALID, y != INVALID, Or(z == 0, bound))
    obligations(
        s,
        "devirt_extend",
        applies,
        [
            ("no_missing_binder", y != INVALID, y != INVALID),
            ("nominal_implies_constraints", Implies(z != 0, bound), bound),
            ("pattern_match", matched, matched),
        ],
    )
    s = body(D, "ArenaDevirtImplOwnerApplies")
    good = Not(
        s.guard(
            "found==",
            {
                "found==ARENA_INVALID_ID": x == INVALID,
                "UInt64(found)>=UInt64(types.FunctionCount())": UGE(x, y),
            },
        )
    )
    proof(
        s,
        "devirt_function_index_domain",
        good,
        flip(good, UGE(x, y), UGT(x, y)),
        lambda r: Implies(r, ULT(x, y)),
        "allow one past function count",
    )


specialize()
