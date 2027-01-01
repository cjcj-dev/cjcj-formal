"""Cross-phase option, cast, aggregate, FFI, GC and physical niche checks."""

from engine import *


def option():
    a, b, n = bvs("payload0 payload1 ctorCount")
    ex = Bool("exhaustive")

    def shape(s, left, right, guard, atoms):
        s.need("return false")
        env = {x + "==" + str(k): y == k for k in [0, 1] for x, y in [(left, a), (right, b)]}
        return And(
            Not(s.guard(guard, atoms)),
            expression(s.s.split("returnfalse}")[-1].split("return")[-1], env),
        )

    s = body("ArenaDeclarations", "IsOptionLayout").need("def.constructors,0", "def.constructors,1")
    opt = shape(s, "a", "b", "!def", {"def.isExhaustive": ex, "def.constructors.len!=2": n != 2})
    ast = body("TranslatorAST", "IsOptionLikeEnumDecl").need("constructors[0]", "constructors[1]")
    check = shape(
        ast,
        "firstPayloads",
        "secondPayloads",
        "enumDecl",
        {"enumDecl.hasEllipsis": Not(ex), "enumDecl.constructors.size!=2": n != 2},
    )
    proof(
        ast,
        "ast_chir_option_agreement",
        check,
        flip(check, b == 1, b == 2),
        lambda r: r == opt,
        "recognize binary second payload",
    )
    proof(
        s,
        "option_unique_payload",
        opt,
        flip(opt, b == 0, BoolVal(True)),
        lambda r: Implies(r, wide(a) + wide(b) == 1),
        "omit empty second constructor check",
    )
    proof(
        s,
        "option_order_independent",
        opt,
        flip(opt, a == 1, BoolVal(False)),
        lambda r: r == substitute(r, (a, b), (b, a)),
        "accept payload-last order only",
    )
    obligations(s, "option", opt, [("exhaustive", ex, ex), ("two_constructors", n == 2, n != 2)])
    sel = body("TranslatorPattern", "GetEnumSelectorType", "ty: ChirTypeId").need(
        "IsOptionLayout", "pool.GetBoolTy()}else{pool.GetUInt32Ty()"
    )
    w = If(opt, val(1), val(32))
    proof(
        sel,
        "enum_selector_fits_constructor_domain",
        w,
        val(1),
        lambda r: Implies(r == 1, ULE(n, 2)),
        "use bool on all enums",
    )
    proof(
        sel,
        "option_selector_matches_ast",
        w,
        val(32),
        lambda r: (r == 1) == check,
        "use UInt32 selector for option",
    )
    s = body(L, "EnumLayout").need(
        "if(args<=1){continue}",
        "nonempty++",
        "if(!def.isExhaustive)",
        "if(args==2){payload=arg;payloadIndex=i}",
        "ctors.len==2&&nonempty==1&&let Some(arg)<-payload",
    )
    # Signatures include their result. Restrict to valid lengths and nonrecursive payloads.
    p, q = a + 1, b + 1
    nonempty = If(UGT(p, 1), 1, 0) + If(UGT(q, 1), 1, 0)
    valid = And(n == 2, a != INVALID, b != INVALID)
    candidate = And(ex, nonempty == 1, Or(p == 2, q == 2))
    proof(
        s,
        "option_layout_from_signature_counts",
        candidate,
        flip(candidate, nonempty == 1, nonempty >= 1),
        lambda z: z == opt,
        "ignore second populated constructor",
        valid,
    )
    proof(
        s,
        "option_payload_index_points_at_unary_ctor",
        If(q == 2, 1, 0),
        If(p == 2, 1, 0),
        lambda i: If(i == 0, a == 1, b == 1),
        "swap selected payload index",
        And(valid, candidate),
    )
    size = bv("unionSize", 64)
    arity = bv("args")
    zero = s.guard(
        "def.isExhaustive",
        {
            "def.isExhaustive": ex,
            "ctors.len==1": n == 1,
            "ty.row.argLen==0": arity == 0,
            "unionSize==Some(0i64)": size == 0,
        },
    )
    obligations(
        s,
        "zero_enum",
        zero,
        [
            ("single_tag", n == 1, n == 1),
            ("monomorphic", arity == 0, arity == 0),
            ("empty_payload", size == 0, size == 0),
        ],
    )
    tag = s.num(r"letsize=(\d+)\+\(unionSize")
    s.need("UInt32(size)")
    proof(
        s,
        "inline_enum_byte_count_when_representable",
        wide(Extract(31, 0, size + tag)),
        wide(Extract(15, 0, size + tag)),
        lambda r: r == size + 4,
        "truncate array length to UInt16",
        ULE(size, 2**32 - 5),
    )


option()


def layout():
    s = body("CFFICheck", "IsZeroSizedTyImpl")
    n = bv("len", 64)
    elem, has = Bools("elem_zero has_elem")
    z = expression(
        s.take(r"return(va.size.*?visited\)\))\}"),
        {
            "va.size==0": n == 0,
            "va.typeArgs.isEmpty()": Not(has),
            "IsZeroSizedTyImpl(va.typeArgs[0],visited)": elem,
        },
    )
    proof(
        s,
        "empty_varray_zero_independent_of_element",
        z,
        flip(z, n == 0, BoolVal(False)),
        lambda r: Implies(n == 0, r),
        "drop zero-length arm",
    )
    proof(
        s,
        "positive_varray_inherits_zero_size",
        z,
        flip(z, elem),
        lambda r: r == elem,
        "invert element predicate",
        And(has, n > 0),
    )
    proof(
        s,
        "incomplete_varray_positive_length_conservative",
        z,
        flip(z, has),
        lambda r: Implies(And(Not(has), n > 0), Not(r)),
        "ignore absent element",
    )
    s = body("CFFICheck", "IsStructZeroSized").need(
        "SameTy(ty,structTy)",
        "visited.add(structTy)",
        "member.TestAttr(Attribute.STATIC)",
        "if(!IsZeroSizedTyImpl(memberTy,visited)){return false}",
    )
    seen, static, e1, e2 = Bools("seen static e1 e2")
    zero = And(Not(seen), Or(static, e1), e2)
    proof(
        s,
        "active_record_cycle_conservative",
        zero,
        flip(zero, seen),
        lambda r: Implies(seen, Not(r)),
        "admit visited record",
    )
    proof(
        s,
        "static_member_excluded_from_zero_fold",
        zero,
        flip(zero, static),
        lambda r: Implies(And(static, Not(seen)), r == e2),
        "count static storage",
    )
    proof(
        s,
        "record_tail_storage_prevents_zero",
        zero,
        flip(zero, e2),
        lambda r: Implies(r, e2),
        "skip final field",
    )
    s = body("InlineAsmExpr", "ContainsManagedRef").need(
        "if(!visited.add(resolved)){return false}",
        "return !ft.isC",
        "!vd.TestAttr(Attribute.STATIC)",
        "ContainsManagedRef(fieldTy,typeManager,visited)",
        "ContainsManagedRef(p,typeManager,visited)",
    )
    args = s.s.split("caseTypeKind.TYPE_")
    for kind, extra in [
        ("STRUCT", And(Not(static), e1)),
        ("ENUM", e1),
        ("TUPLE", False),
        ("VARRAY", False),
    ]:
        assert any(
            kind in arm.split("=>")[0] and "ContainsManagedRef(arg,typeManager,visited)" in arm
            for arm in args
        ) or (kind == "TUPLE" and "TYPE_TUPLE|TypeKind.TYPE_VARRAY" in s.s)
        fold = And(Not(seen), Or(extra, e2))
        if kind == "STRUCT":
            law = lambda r: Implies(And(e1, Not(static), Not(seen)), r)
        elif kind == "ENUM":
            law = lambda r: Implies(And(e1, Not(seen)), r)
        else:
            continue
        proof(
            s,
            kind.lower() + "_declared_payload_propagates_reference",
            fold,
            And(Not(seen), e2),
            law,
            "skip declared payload",
        )
    s.need("TYPE_TUPLE|TypeKind.TYPE_VARRAY", "for(arg in resolved.typeArgs)")
    proof(
        s,
        "tuple_varray_recursive_reference_fold",
        And(Not(seen), Or(e1, e2)),
        And(Not(seen), e1, e2),
        lambda z: Implies(Not(seen), z == Not(And(Not(e1), Not(e2)))),
        "require references in all children",
    )
    s = body(L, "EnumPayloadContainsRef").need(
        "LLVMGetPointerAddressSpace(llvmTy)}==1u32",
        "LLVMGetArrayLength(llvmTy)}!=0u32&&",
        "while(idx<Int64(elementCount))",
        "result=true break",
    )
    addr, count = bvs("addrSpace length")
    live = And(count != 0, addr == 1)
    struct = Or(e1, live)
    proof(
        s,
        "nested_array_reference_survives_struct",
        struct,
        e1,
        lambda z: Implies(And(addr == 1, UGT(count, 0)), z),
        "skip trailing array",
    )
    proof(
        s,
        "zero_array_no_physical_reference",
        live,
        addr == 1,
        lambda z: Implies(count == 0, Not(z)),
        "descend into zero length",
    )
    proof(
        s,
        "non_gc_address_space_excluded",
        live,
        And(count != 0, addr != 0),
        lambda z: Implies(z, addr == 1),
        "count every nonzero address space",
    )
    s = body("ArenaScalarReplacement", "CompositeSlotWidth").need(
        "ctorWidth+=CompositeSlotWidth",
        "ctorWidth>maxPayload",
        "if(maxPayload==0){1}else{maxPayload}",
        "total>ARENA_SROA_MAX_COMPOSITE_WIDTH",
        "!owner.HasExpectedArity()",
    )
    cap = int(
        re.search(r"ARENA_SROA_MAX_COMPOSITE_WIDTH: Int64 = (\d+)", (ROOT / s.path).read_text())[1]
    )
    a, b = bvs("w1 w2", 64)
    small = And(a >= 0, b >= 0, a <= cap, b <= cap)
    peak = If(a > b, a, b)
    slots = If(peak == 0, val(1, 64), peak)
    proof(
        s,
        "scalarized_enum_capacity_dominates_arms",
        slots,
        If(a < b, a, b),
        lambda r: And(r >= a, r >= b),
        "retain smaller constructor",
        small,
    )
    proof(s, "empty_aggregate_reserves_slot", slots, peak, lambda r: r > 0, "drop one-slot floor", small)
    proof(
        s,
        "tuple_width_budget",
        a + b <= cap,
        Or(a <= cap, b <= cap),
        lambda r: Implies(r, a <= cap - b),
        "check each field independently",
        small,
    )
    s = body(L, "ContainsActiveEnum", "visiting:").need(
        "ty.kind==TypeKind.TYPE_ENUM&&activeEnums.contains",
        "ty.kind==TypeKind.TYPE_CPOINTER||ty.kind==TypeKind.TYPE_BOXTYPE",
        "return ContainsActiveEnum(base,visiting)",
        "if(pendingRecords.contains",
        "if(!visiting.add(ty.id))",
        "ContainsActiveEnum(field,visiting)",
        "ContainsActiveEnum(ty.Arg(i),visiting)",
    )
    k = bv("kind", 8)
    active, ptr, pending, child = Bools("active pointerBase pending child")
    cut = oneof(k, K["CPOINTER"], K["BOXTYPE"])
    detect = If(
        And(k == K["ENUM"], active),
        True,
        If(
            cut,
            False,
            If(
                k == K["REFTYPE"],
                And(Not(ptr), child),
                If(k == K["STRUCT"], Or(pending, And(Not(seen), child)), child),
            ),
        ),
    )
    proof(
        s,
        "recursive_pointer_cuts_layout_path",
        detect,
        flip(detect, cut, BoolVal(False)),
        lambda r: Implies(cut, Not(r)),
        "follow pointer target",
    )
    proof(
        s,
        "pending_struct_is_recursive",
        detect,
        flip(detect, pending, BoolVal(False)),
        lambda r: Implies(And(k == K["STRUCT"], pending), r),
        "ignore pending records",
    )
    proof(
        s,
        "inline_varray_cycle_reaches_enum",
        detect,
        flip(detect, child, And(child, k != K["VARRAY"])),
        lambda r: Implies(k == K["VARRAY"], r == child),
        "treat fixed array as pointer",
    )


layout()


def niche():
    s = body(L, "CanUseStructNiche").need(
        "owner??return false",
        'ctorName!="None"',
        "!ctorName.startsWith",
        "&&HasNonNullRefAtStart(payload,layout)",
    )
    names = "PRIVATE INTERNAL PUBLIC PROTECTED IMPORTED NON_RECOMPILE NO_REFLECT_INFO GENERIC GENERIC_INSTANTIATED FOREIGN COMPILER_ADD".split()
    flags = {k: Bool(k) for k in names}
    attr = {"hasAttr(Attribute." + k + ")": v for k, v in flags.items()}
    priv = flags["PRIVATE"]
    attr["isPrivate"] = priv
    disable, exe, same, inc, cg, test, lead, none, reserved = Bools(
        "disable exec samepkg inc cg test lead none reserved"
    )
    args, decl, params = bvs("args decl params")
    top = s.guard(
        "!options",
        {
            "options.disableReflection": disable,
            "options.outputMode!=OutputMode.EXECUTABLE": Not(exe),
            "ty.row.argLen!=0": args != 0,
            "def.genericDecl!=ARENA_INVALID_ID": decl != INVALID,
            "def.genericParams.len!=0": params != 0,
            "declarations.Name(def.packageName)!=declarations.GetName()": Not(same),
        },
    )
    vis = s.guard("!(isPrivate", attr)
    internal = s.guard(
        "!isPrivate",
        {
            **attr,
            "options.enIncrementalCompilation": inc,
            "context.GetCGPkgContext().IsIncrementEnabled()": cg,
            "options.exportForTest": test,
        },
    )
    gate = And(Not(top), Not(vis), Not(internal), Not(none), Not(reserved), lead)
    obligations(
        s,
        "niche",
        gate,
        [
            ("reflection_disabled", disable, disable),
            ("executable", exe, exe),
            ("same_package", same, same),
            ("no_type_arguments", args == 0, args != 0),
            ("no_generic_origin", decl == INVALID, decl != INVALID),
            ("no_formals", params == 0, params != 0),
            ("package_visibility", Or(priv, flags["INTERNAL"]), flags["INTERNAL"]),
            ("no_public_export", Not(flags["PUBLIC"]), flags["PUBLIC"]),
            ("no_import", Not(flags["IMPORTED"]), flags["IMPORTED"]),
            ("incremental_internal_excluded", Implies(Not(priv), Not(Or(inc, cg))), cg),
            ("no_test_export", Implies(Not(priv), Not(test)), test),
            ("non_null_prefix", lead, lead),
            ("reserved_constructor", Not(Or(none, reserved)), reserved),
        ],
    )
    s = body(L, "HasNonNullRefAtStart").need(
        "layout.PhysicalFieldIndex(UInt32(i))",
        "GetOffsetOfElement(layout.valueType,physical)!=0u64",
        "member.ContainsGeneric()",
        "member.kind==TypeKind.TYPE_STRUCT&&HasNonNullRefAtStart",
        "base.kind==TypeKind.TYPE_RAWARRAY",
    )
    struct, known, open_, incomplete, cstruct, packed, managed, raw, cls, pointer = Bools(
        "struct known open incomplete cstruct packed managed raw cls pointer"
    )
    offset = bv("physicalOffset", 64)
    space = bv("space")
    top = s.guard(
        "ty.kind",
        {
            "ty.kind!=TypeKind.TYPE_STRUCT": Not(struct),
            "layout.knownSize.isNone()": Not(known),
            "ty.ContainsGeneric()": open_,
            "layout.incompleteCFunc": incomplete,
        },
    )
    base = s.guard("def.isCStruct", {"def.isCStruct": cstruct, "def.isPacked": packed})
    # Single resolved non-aggregate field, with four foreign-class exclusions.
    skip = s.guard(
        "member.kind!=",
        {
            "member.kind!=TypeKind.TYPE_REFTYPE": Not(managed),
            "unsafe{LLVMGetTypeKind(field.valueType)}!=LLVM_POINTER_TYPE_KIND": Not(pointer),
            "unsafe{LLVMGetPointerAddressSpace(field.valueType)}!=1u32": space != 1,
        },
    )
    foreign = re.findall(r"!ArenaDeclAttr\(cls.attrBits,cls.attrHigh,Attribute.(\w+)\)", s.s)
    assert len(foreign) == 4
    allowed = And(
        Not(top), Not(base), offset == 0, Not(skip), Or(raw, And(cls, Not(Or(*map(Bool, foreign)))))
    )
    obligations(
        s,
        "niche_field",
        allowed,
        [
            ("resolved_struct", And(struct, known), known),
            ("closed_payload", Not(open_), open_),
            ("no_packed_record", Not(packed), packed),
            ("physical_offset_zero", offset == 0, offset == 0),
            ("gc_address_space", space == 1, space != 1),
            ("pointer_representation", pointer, pointer),
            ("class_not_foreign", Implies(cls, Not(Or(*map(Bool, foreign)))), Bool(foreign[0])),
        ],
        Not(And(raw, cls)),
    )


niche()


def casts():
    s = body("Enums", "TypeKindIndex")
    ids = {k: int(i) for k, i in re.findall(r"caseTypeKind.TYPE_(\w+)=>(\d+)", s.s)}
    assert set(ids) == set(K)

    def wire(k, table):
        out = val(255, 8)
        for name, index in table.items():
            out = If(k == index, val(K[name], 8), out)
        return out

    k, d = bvs("src_kind dst_kind", 8)
    proof(
        s,
        "wire_kind_inverse",
        wire(k, ids),
        wire(k, dict(ids, ENUM=ids["STRUCT"])),
        lambda r: r == k,
        "decode enum at struct index",
        ULT(k, len(K)),
    )
    s = body(Q, "ArenaOptIsNumericKind")
    lo, hi = [ids[t] for t in re.findall(r"TypeKind.TYPE_(\w+)", s.s)]
    numeric = And(UGE(k, lo), ULE(k, hi))
    expected = oneof(k, *[idx for name, idx in K.items() if name.startswith(("INT", "UINT", "FLOAT"))])
    proof(
        s,
        "numeric_interval_exact",
        numeric,
        And(UGE(k, lo), ULT(k, hi)),
        lambda r: r == expected,
        "exclude last float",
    )
    s = body(Q, "ArenaOptIsValueKind").need("ArenaOptIsNumericKind(kind)", "=>true case _=>false")
    valtags = [ids[t] for t in re.findall(r"TypeKind.TYPE_(\w+)", s.s)]
    value = Or(numeric, oneof(k, *valtags))
    ref = body(Q, "ArenaOptIsReferenceKind")
    refs = [ids[t] for t in re.findall(r"TypeKind.TYPE_(\w+)", ref.s)]
    reference = oneof(k, *refs)
    proof(
        ref,
        "reference_value_disjoint",
        reference,
        Or(reference, k == K["STRUCT"]),
        lambda r: Not(And(r, value)),
        "treat struct as reference",
    )
    proof(
        s,
        "inline_composites_value_classified",
        value,
        flip(value, k == K["VARRAY"], BoolVal(False)),
        lambda r: Implies(oneof(k, K["TUPLE"], K["STRUCT"], K["ENUM"], K["VARRAY"]), r),
        "omit VArray arm",
    )
    s = body(Q, "IsValueType").need("IsNothing(types,id)||ArenaOptIsValueKind")
    isval = Or(value, k == K["NOTHING"])
    proof(
        s,
        "bottom_in_value_domain",
        isval,
        value,
        lambda r: Implies(k == K["NOTHING"], r),
        "drop Nothing",
    )
    s = body(Q, "ArenaCastKind").need(
        "srcDepth<=1&&IsValueType",
        "dstDepth==1&&ArenaOptIsReferenceKind",
        "srcValue&&dstRef",
        "srcRef&&dstValue",
        "if(dstDepth==0){ExprKind.UNBOX_TO_VALUE}else{ExprKind.UNBOX_TO_REF}",
        "srcValue&&dstRef&&srcDepth==1",
    )
    a, b = bvs("srcDepth dstDepth", 64)
    src_val = And(a <= 1, isval)
    dst_val = And(b <= 1, flip(isval, k, d))
    src_ref = And(a == 1, reference)
    dst_ref = And(b == 1, flip(reference, k, d))
    box = And(src_val, dst_ref)
    unbox = And(src_ref, dst_val)
    pre = And(a >= 0, b >= 0)
    proof(
        s,
        "box_unbox_disjoint",
        box,
        Or(box, src_ref),
        lambda z: Not(And(z, unbox)),
        "box from reference source",
        pre,
    )
    proof(
        s,
        "boxing_load_exactly_one_indirection",
        And(box, a == 1),
        box,
        lambda z: Implies(z, And(a == 1, b == 1)),
        "always load while boxing",
        pre,
    )
    proof(
        s,
        "enum_unbox_by_value",
        And(unbox, b == 0),
        And(unbox, b != 0),
        lambda z: Implies(And(unbox, d == K["ENUM"]), z == (b == 0)),
        "reverse unbox depth",
        pre,
    )
    proof(
        s,
        "box_unbox_dual_under_reversal",
        box,
        flip(box, a <= 1, a == 0),
        lambda z: z == substitute(unbox, (a, b), (b, a), (k, d), (d, k)),
        "exclude borrowed values",
        pre,
    )
    unsigned = body(Q, "IsUnsignedInteger")
    low, high = [ids[t] for t in re.findall(r"TypeKind.TYPE_(\w+)", unsigned.s)]
    rep = lambda ty: Or(ty == K["TUPLE"], And(UGE(ty, low), ULE(ty, high)))
    enum = lambda ty: ty == K["ENUM"]
    gate = expression(
        s.take(r"letenumTupleOrUInt=(.*?)letskipGeneric"),
        {
            "srcDepth==0": a == 0,
            "dstDepth==0": b == 0,
            "srcKind==TypeKind.TYPE_ENUM": enum(k),
            "dstKind==TypeKind.TYPE_ENUM": enum(d),
            "srcKind==TypeKind.TYPE_TUPLE": k == K["TUPLE"],
            "dstKind==TypeKind.TYPE_TUPLE": d == K["TUPLE"],
            "IsUnsignedInteger(types,to)": And(UGE(d, low), ULE(d, high)),
            "IsUnsignedInteger(types,from)": And(UGE(k, low), ULE(k, high)),
        },
    )
    proof(
        s,
        "enum_repr_cast_symmetric",
        gate,
        flip(gate, enum(k), BoolVal(False)),
        lambda z: z == substitute(z, (a, b), (b, a), (k, d), (d, k)),
        "omit forward enum arm",
    )
    proof(
        s,
        "enum_representation_skip_generic",
        gate,
        flip(gate, d == K["TUPLE"], BoolVal(False)),
        lambda r: Implies(And(a == 0, b == 0, enum(k), rep(d)), r),
        "route tuple representation through generic cast",
    )
    proof(
        s,
        "enum_reference_not_raw_payload",
        gate,
        flip(gate, a == 0, BoolVal(True)),
        lambda r: Implies(r, And(a == 0, b == 0)),
        "omit source-depth guard",
    )
    s = body(D, "ArenaDevirtConversion").need(
        "if(target==to){ExprKind.UNBOX_TO_VALUE}else{ExprKind.UNBOX_TO_REF}"
    )
    x, y, p, q, elem = bvs("source target from to payload")
    hit = s.guard(
        "from!=source",
        {
            "from!=source": p != x,
            "ArenaOptKind(types,from,TypeKind.TYPE_BOXTYPE)": k == K["BOXTYPE"],
            "types.TypeArgument(from,0)==to": elem == q,
        },
    )
    obligations(
        s,
        "devirt_unbox",
        hit,
        [("payload_identity", elem == q, elem == q), ("boxed_reference", p != x, p != x)],
    )
    s = body("ArenaCHIRType", "TranslateFunc")
    c = Bool("isC")
    byref = s.guard("fn.IsCFunc", {"fn.IsCFunc()": c, "IsVArray(types,id)": k == K["VARRAY"]})
    proof(
        s,
        "c_varray_parameter_passed_by_reference",
        byref,
        Or(c, k == K["VARRAY"]),
        lambda r: r == And(c, k == K["VARRAY"]),
        "pass all C arguments by reference",
    )
    s = body(T, "GetFuncTy").need("paramTypes.concat([retType])")
    v = Bool("vararg")
    var, cf = [int(t) for t in re.findall(r"\)\{(\d+)u16\}else", s.s)]
    bits = If(v, val(var, 16), val(0, 16)) | If(c, val(cf, 16), val(0, 16))
    for name, flag in [("HasVarArg", v), ("IsCFunc", c)]:
        q = body(Q, name)
        mask = q.num(r"flags&(\d+)")
        proof(
            q,
            name.lower() + "_factory_roundtrip",
            (bits & mask) != 0,
            (bits & (3 ^ mask)) != 0,
            lambda r: r == flag,
            "read sibling ABI flag",
        )


casts()
