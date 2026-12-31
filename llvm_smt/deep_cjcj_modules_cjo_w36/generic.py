"""Signature projection, instantiation policy, constraint and extension checks."""

from core import BUILD, MOD, READ, SCHEMA, SEM, bv, constants, fn, prove, re, translate, val, wide, z
from imports import LOOK, rank

DW, DL, TW, TL, IX = [
    MOD + k for k in ("CjoDeclWriter", "CjoDeclLoader", "CjoTypeWriter", "CjoTypeLoader", "CjoPackageIndex")
]
GEN, EXT, ACC, POL = [
    SEM + k
    for k in (
        "TypeCheckGeneric",
        "TypeCheckExtend",
        "TypeCheckAccess",
        "GenericInstantiation/InstantiationPolicy",
    )
]


def signature():
    n, i, j = [bv(k) for k in ("oldsize", "index", "other")]
    f = fn(MOD + "CjoWriter", "GetDeclIndex")
    inc = f.num(r"UInt32\(allDecls.size \+ (\d+)\)")
    f.need(
        "return existing",
        "declKeyToIndex[key] = next",
        "allDecls.add(0u32)",
        "SaveDecl(decl, next",
        "return next",
    )
    slot = fn(IX, "SlotForWire")
    slot.need("wire == 0 || Int64(wire) > rows.size", "return ABSENT_CJO_SLOT")
    bias = slot.num(r"return wire - (\d+)")
    prove(
        f,
        "generic_decl_id",
        "fresh declaration survives one-based indexing and later appends",
        "allocate at old size",
        z.And(z.ULT(n, j), z.ULT(j, 2**31)),
        lambda m: z.Or(n + inc - int(m) == 0, z.UGT(n + inc - int(m), j), n + inc - int(m) - bias != n),
    )
    prove(
        slot,
        "generic_decl_slot",
        "successful non-null slot lies inside the rows",
        "admit one-past row count",
        z.And(i != 0, wide(i) <= wide(n) + 1),
        lambda m: z.And(wide(i) <= wide(n) + int(m), z.UGE(i - bias, n)),
    )
    f = fn(TW, "SaveType")
    inc = f.num(r"UInt32\(allTypes.size \+ (\d+)\)")
    f.need("savedTypeMap[tyKey] = index", "allTypes.add(0u32)", "allTypes[Int64(index) - 1]")
    load = fn(TL, "LoadType").need(
        "tyIndex == 0u32", "CheckCjoTypeIndex(tyIndex, typeCache.size)", "typeCache[Int64(index)]"
    )
    bias = load.num(r"index = tyIndex - (\d+)u32")
    prove(
        f,
        "generic_type_id",
        "the type cache slot equals the pre-reservation vector length",
        "double increment fresh type ID",
        z.ULT(n, 0xFFFFFFFF),
        lambda m: z.Or(n + inc + int(m) == 0, n + inc + int(m) - bias != n),
    )
    f = fn(IX, "CheckCjoTypeIndex")
    prove(
        load,
        "generic_load_type",
        "nonzero accepted reference maps to exactly one valid type slot",
        "permit one extra type",
        i != 0,
        lambda m: (
            z.Not(f.guard("if (", {"Int64(typeIndex)": wide(i), "typeCount": wide(n) + int(m)}))
            != z.ULT(i - bias, n)
        ),
    )
    f = fn(DL, "MapFlatGenericParameters")
    f.need(
        "reader.VectorLength(typeParams) < generic.typeParameters.size",
        "reader.VectorLength(typeParams) } else { generic.typeParameters.size }",
        "while (idx < limit)",
        "flatGenericParamDecls[reader.VectorU32(typeParams, idx)] = generic.typeParameters[idx]",
        "idx++",
    )
    prove(
        f,
        "generic_existing_zip",
        "existing binders map exactly the common prefix",
        "choose longer parameter list",
        True,
        lambda m: z.ULT(i, z.If(z.UGT(n, j) if m else z.ULT(n, j), n, j)) != z.And(z.ULT(i, n), z.ULT(i, j)),
    )
    f = fn(DW, "SaveGeneric")
    f.need(
        "for (param in generic.typeParameters)",
        "typeParameters.add(GetDeclIndex(declToSave))",
        "builder.CreateVectorU32(typeParameters)",
        "builder.CreateVectorOffsets(constraints)",
    )
    g = fn(DL, "SetFlatGeneric")
    g.need(
        "while (idx < count)",
        "reader.VectorU32(typeParams, idx)",
        "GetFormatDeclByIndexImpl(paramIndex)",
        "EnsureFlatGenericParamMangle(gpd, decl, idx)",
        "generic.typeParameters.add(gpd)",
        "idx++",
    )
    c = constants(SCHEMA)
    top = fn(MOD + "ModuleFormatWriteBindings", "CreateDecl").num(r"AddOffset\((\d+), generic\)")
    read = g.num(r"OffsetField\(record.table, (\d+)")
    vec = g.num(r"VectorField\(genericTable, (\d+)")
    params = f.num(r"AddOffset\((\d+), typeParamVec")
    constraints = f.num(r"AddOffset\((\d+), constraintVec")

    def bad(m):
        # Distinct prebuilt handles, with the declaration pointing at Generic.
        obj, params_vec, cs = [bv(k) for k in ("generic", "parameters", "constraints")]
        table = z.Store(z.K(z.IntSort(), val(0)), 4 + 2 * top, obj)
        row = z.Store(z.Store(z.K(z.IntSort(), val(0)), 4 + 2 * params, params_vec), 4 + 2 * constraints, cs)
        return z.Or(
            table[read] != obj, row[vec + 2 * int(m)] != params_vec, row[c["MF_GENERIC_VT_CONSTRAINTS"]] != cs
        )

    prove(
        f,
        "generic_projection",
        "Decl to Generic recovers parameter and constraint handles at distinct slots",
        "read constraints as binders",
        True,
        bad,
    )
    vecw = fn(BUILD, "CreateVectorU32")
    stride = vecw.num(r"StartVector\((\d+)")
    first = vecw.num(r"idx = values.size - (\d+)")
    vecr = fn(MOD + "CjoReader", "VectorU32")
    header, scale = map(int, re.search(r"vector \+ (\d+) \+ index \* (\d+)", vecr.body).groups())
    prove(
        g,
        "generic_ordinal",
        "each resolvable parameter at ordinal i is read at its reverse-prepend address",
        "advance binder reader by one element",
        z.ULT(i, n),
        lambda m: (
            4 + wide(n) * stride - (wide(n) - first - wide(i) + 1) * stride
            != header + (wide(i) + int(m)) * scale
        ),
    )
    f = fn(DW, "SaveGenericConstraint")
    f.need(
        "uppers.add(SaveType",
        "builder.CreateVectorU32(uppers)",
        "SaveType(TypeNodeTyForSerialization(refType))",
    )
    fn(TL, "LoadGenericConstraintsRef").need(
        "LoadType(rawConstraint.GetType())",
        "rawConstraint.GetUppers()",
        "LoadType(upperBounds.GetUInt32(upperIndex))",
        "rawConstraint.GetIsImplicitlyIntroduced()",
    )
    pairs = [
        ("typeIndex", "Type"),
        ("upperVec", "Uppers"),
        ("constraint.isImplicitlyIntroduced", "IsImplicitlyIntroduced"),
    ]

    def slots(m):
        mem = z.K(z.IntSort(), val(0))
        bad = []
        for k, (arg, getter) in enumerate(pairs):
            idx = f.num(r"Add\w+\((\d+), " + re.escape(arg) + r"\)")
            mem = z.Store(mem, 4 + 2 * (idx + int(k == 0 and m)), [i, n, j][k])
        for k, (_, getter) in enumerate(pairs):
            tag = fn(READ, "PackageFormat_Constraint.Get" + getter).capture(r"Get(?:Field|Pointer)\((\w+)")
            bad.append(mem[c[tag]] != [i, n, j][k])
        return z.Or(*bad)

    prove(
        f,
        "generic_constraint",
        "constraint reference, uppers and implicit flag remain independent",
        "overwrite uppers with reference",
        z.ULE(j, 1),
        slots,
    )
    f = fn(TW, "SaveGenericTyInfo")
    f.need("SaveSortedUpperBounds", "CreateFullIdForDecl", "builder.StartTable(2)")
    a, b = [f.num(r"AddOffset\((\d+), " + name + r"\)") for name in ("decl", "upperVec")]
    fields = [
        fn(READ, "PackageFormat_GenericTyInfo.Get" + name).capture(r"GetPointer\((\w+)")
        for name in ("DeclPtr", "UpperBounds")
    ]
    prove(
        f,
        "generic_full_id",
        "generic owner FullId and sorted bounds decode independently",
        "write owner in upper slot",
        i != j,
        lambda m: z.Or(
            *[
                z.Select(
                    z.Store(z.Store(z.K(z.IntSort(), val(0)), 4 + 2 * (a + int(m)), i), 4 + 2 * b, j), c[tag]
                )
                != value
                for tag, value in zip(fields, [i, j])
            ]
        ),
    )
    f = fn(TL, "SetGenericTy")
    f.need(
        "CacheType(tyIndex, genericTy)",
        "LoadType(upperBounds.GetUInt32(index))",
        "!upperBoundIdentities.contains(upperKey)",
        "upperBoundIdentities.add(upperKey)",
        "genericTy.upperBounds.add(upperTy)",
    )
    old = bv("upper_set", 8)
    mask = val(1, 8) << bv("upper_id", 8)
    prove(
        f,
        "generic_bounds_union",
        "two equal upper references append once at most",
        "fail to record first insertion",
        mask != 0,
        lambda m: (
            z.If((old & mask) == 0, 1, 0) + z.If(((old if m else old | mask) & mask) == 0, 1, 0)
            != z.If((old & mask) == 0, 1, 0)
        ),
    )
    f = fn(TW, "SaveFuncTyInfo")
    f.need(
        "funcTy.ParamMode(i) != ASTMode.NOT",
        "for (j in 0..funcTy.paramTys.size)",
        "slots.add(SaveMode(funcTy.ParamMode(j)))",
        "params = builder.CreateVectorOffsets(slots)",
        "break",
    )
    fn(READ, "VerifyModes").need("if (let Some(modes) <- ParamModes()) { return modes.size() == arity }")
    modes = [bv("mode" + str(idx), 2) for idx in range(3)]

    def mode_loss(m):
        # Three parameter signature. Emission begins on the first modal
        # argument but the nested loop copies even preceding NOT entries.
        length = val(0, 8)
        values = val(0, 6)
        for idx in reversed(range(3)):
            slots = modes[idx:] if m else modes
            packed = val(0, 6)
            for u, item in enumerate(slots):
                packed = packed | (z.ZeroExt(4, item) << (u * 2))
            length = z.If(modes[idx] != 0, val(len(slots), 8), length)
            values = z.If(modes[idx] != 0, packed, values)
        return z.Or(z.And(length != 0, length != 3), values != z.Concat(*reversed(modes)))

    prove(
        f,
        "generic_modes",
        "arity-three modal signatures preserve every position and pass VerifyModes",
        "begin copy at first modal argument",
        z.And(*[mode != 3 for mode in modes]),
        mode_loss,
    )
    f = fn(DW, "ShouldIgnoreGeneric")
    ctor, enum, inst, gen = z.Bools("ctor enum inst gen")
    f.need("TestAnyAttr(Attribute.ENUM_CONSTRUCTOR, Attribute.CONSTRUCTOR)", "return true")
    last = f.body.rsplit("return ", 1)[1]
    prove(
        f,
        "generic_emission",
        "only constructors and instantiated generic copies suppress present signatures",
        "suppress either generic flag",
        True,
        lambda m: (
            z.Or(
                ctor,
                enum,
                translate(
                    last.replace("&&", "||" if m else "&&"),
                    {
                        "decl.TestAttr(Attribute.GENERIC_INSTANTIATED)": inst,
                        "decl.TestAttr(Attribute.GENERIC)": gen,
                    },
                ),
            )
            != z.Or(ctor, enum, z.And(inst, gen))
        ),
    )


def instantiation():
    n, i, j = [wide(bv(k)) for k in ("arity", "index", "actual")]
    f = fn(GEN, "CheckGenericDeclInstantiation", "typeManager: TypeManager, decl: Option")
    f.need(
        "!Ty.IsTyCorrect(value.GetTy())",
        "typeArgs.isEmpty() || genericParams.size != typeArgs.size",
        "!typeManager.CheckGenericDeclInstantiation",
        "GenerateTypeMapping(value, typeArgs)",
        "return CheckInstTyWithUpperbound",
    )
    s = f.capture(r"if \((typeArgs.isEmpty\(\).*?)\) { return false")
    prove(
        f,
        "sema_arity",
        "nonempty actuals and parameters are in bijection before substitution",
        "allow surplus actuals",
        True,
        lambda m: (
            z.Not(
                translate(
                    s.replace("!=", ">" if m else "!="),
                    {"typeArgs.isEmpty()": j == 0, "genericParams.size": n, "typeArgs.size": j},
                )
            )
            != z.And(n > 0, j == n)
        ),
    )
    f = fn(GEN, "getGenericConstraintDiagNode")
    f.need("0..genericParams.size", "return typeNodes[i]")
    match, generated = z.Bools("match generated")
    prove(
        f,
        "sema_diag_index",
        "only user-written matching in-range arguments can replace the diagnostic node",
        "allow index equal to syntax length",
        i < n,
        lambda m: (
            f.guard(
                "if (",
                {
                    "SameTy(genericParams[i], constrained)": match,
                    "i": i,
                    "typeNodes.size": j + int(m),
                    "typeNodes[i].TestAttr(Attribute.COMPILER_ADD)": generated,
                },
            )
            != z.And(match, i < j, z.Not(generated))
        ),
    )
    f = fn(GEN, "CheckInstTyWithUpperbound", "typeManager: TypeManager")
    same, ctype, sub = z.Bools("same ctype subtype")
    expr = f.capture(r"if \((.*?)\) { return false")
    prove(
        f,
        "sema_upper",
        "instantiated upper bound requires subtype and excludes CType self-match",
        "omit CType exception",
        True,
        lambda m: (
            translate(
                expr,
                {
                    "SameTy(ty, upperBoundTy)": same,
                    "ty.IsCType()": False if m else ctype,
                    "typeManager.IsSubtype(ty, upperBoundTy, implicitBoxed: true, allowOptionBox: false)": sub,
                },
            )
            == z.And(sub, z.Or(z.Not(ctype), z.Not(same)))
        ),
    )
    f = fn(POL, "RequireInstantiation")
    f.need(
        "outputMode == OutputMode.CHIR",
        "return false",
        "bits & computedBit",
        "bits & valueBit",
        "prev | computedBit | valueBit",
        "(prev | computedBit) & (!valueBit)",
        "cache[key] = next",
    )
    eager, result = z.Bools("eager result")
    old = bv("cache", 8)

    def bit(name, e):
        a, b = map(
            int, re.search(name + r": UInt8 = if \(eager\) { (\d+)u8 } else { (\d+)u8 }", f.body).groups()
        )
        return z.If(e, val(a, 8), val(b, 8))

    cb, vb = bit("computedBit", eager), bit("valueBit", eager)
    other = bit("computedBit", z.Not(eager)) | bit("valueBit", z.Not(eager))

    def bad(m):
        new = z.If(result, old | cb | (cb if m else vb), (old | cb) & ~vb)
        return z.Or((new & cb) == 0, ((new & vb) != 0) != result, (new & other) != (old & other))

    prove(
        f,
        "sema_inst_memo",
        "cache miss stores this result without changing the other eagerness mode",
        "set computed bit twice",
        (old & cb) == 0,
        bad,
    )
    f = fn(POL, "computeRequireInstantiation")
    f.need(
        "eager && IsDeferredLocalFrozenMember",
        "IsCPointerFrozenMember",
        "decl.astKind == ASTKind.INTERFACE_DECL",
        "return false",
        "decl.IsNominalDecl()",
        "!decl.TestAttr(Attribute.IMPORTED)",
        "decl.TestAttr(Attribute.GENERIC)",
        "RequireInstantiation(member, eager: eager)",
    )
    imp, opt, free, interface, generic, member = z.Bools("imp opt free interface generic member")
    prove(
        f,
        "sema_nominal",
        "imported non-pointer nominal needs a generic member demand, interfaces never use fast path",
        "drop imported exclusion",
        imp,
        lambda m: (
            z.And(z.Not(interface), z.Or(z.And(z.Or(free, opt), z.Or(m, z.Not(imp))), z.And(generic, member)))
            != z.And(z.Not(interface), generic, member)
        ),
    )


def extensions():
    a, b, c, d = [bv(k, 2) for k in ("target", "bound", "interface1", "interface2")]
    r = fn(EXT, "TypeCheckExtendAccessRank")
    prove(
        r,
        "sema_access_rank",
        "extend and import orders coincide",
        "exchange internal and protected",
        True,
        lambda m: (
            rank(r, z.If(z.And(m, a == 1), val(2, 2), a)) != rank(fn(LOOK, "ImportAccessLevelIndex"), a)
        ),
    )

    def fold(x, y, minimum, m=False):
        f = fn(EXT, "TypeCheckExtend" + ("Min" if minimum else "Max") + "Access")
        f.need("return left", "return right")
        pred = f.guard(
            "if (",
            {"TypeCheckExtendAccessRank(left)": rank(r, x), "TypeCheckExtendAccessRank(right)": rank(r, y)},
        )
        return z.If(z.Not(pred) if m else pred, x, y)

    f = fn(EXT, "SetExtendExternalAttr")
    f.need(
        "TypeCheckExtendMinAccess(accessLevel, GetAccessLevel(decl))",
        "if (differentPackage)",
        "TypeCheckExtendMaxAccess(interfaceAccessLevel, GetAccessLevel(decl))",
        "TypeCheckExtendMinAccess(accessLevel, interfaceAccessLevel)",
    )
    ask = bv("consumer", 2)
    prove(
        f,
        "sema_extend_access",
        "external visibility is bounded by target, constraint and best resolved interface",
        "take minimum across interfaces",
        True,
        lambda m: (
            z.ULE(ask, fold(fold(a, b, True), fold(c, d, False, m), True))
            != z.And(z.ULE(ask, a), z.ULE(ask, b), z.Or(z.ULE(ask, c), z.ULE(ask, d)))
        ),
    )
    f = fn(ACC, "AccessIsExtendAccessible")
    f.need(
        "if (!inSamePackage)",
        "hasAnyInterfacesImported = true",
        "extendedTypeAccessible = AccessIsTypeAccessible",
    )
    exp, base, u, v, it, jt = z.Bools("export base u v it jt")
    fn(ACC, "AccessIsExtendAllUpperBoundsImported").need(
        "!AccessIsTypeAccessible", "return false", "return true"
    )
    prove(
        f,
        "sema_extend_use",
        "external extend requires export, target, all bounds and some interface",
        "accept only one accessible upper bound",
        True,
        lambda m: (
            translate(
                f.body.rsplit("return ", 1)[1],
                {
                    "extendDecl.IsExportedDecl()": exp,
                    "allUpperBoundsImported": (z.Or if m else z.And)(u, v),
                    "hasAnyInterfacesImported": z.Or(it, jt),
                    "extendedTypeAccessible": base,
                },
            )
            != z.And(exp, base, u, v, z.Or(it, jt))
        ),
    )
    f = fn(EXT, "CheckExtendOrphanRule")
    f.need(
        "var isImportedExtendedType = extendedTy.IsBuiltin()",
        "target.fullPackageName != ctx.fullPackageName",
        "isImportedExtendedType = true",
        "decl.fullPackageName != ctx.fullPackageName && !otherPackageExtendInterfaceTy.Contains(superTy)",
        "externalDecls.Add(superTy)",
        "isImportedExtendedType && !externalDecls.values.isEmpty()",
        "return false",
    )
    builtin, foreign, known1, known2 = z.Bools("builtin foreign known1 known2")
    prove(
        f,
        "sema_orphan",
        "a local check rejects fresh foreign interfaces on foreign or builtin targets",
        "forget inherited interface closure",
        True,
        lambda m: (
            z.And(z.Or(builtin, foreign), z.Or(z.And(it, z.Or(m, z.Not(known1))), z.And(jt, z.Not(known2))))
            == z.Or(
                z.And(z.Not(foreign), z.Not(builtin)), z.And(z.Implies(it, known1), z.Implies(jt, known2))
            )
        ),
    )
    f = fn(EXT, "TypeCheckExtendMergeTypeSubstNoConflict")
    f.need(
        "if (let Some(existing) <- target.Get(tyVar.value))",
        "!SameTy(existing, ty)",
        "return false",
        "target.Put(tyVar.value, ty)",
    )
    key1, key2, ty1, ty2 = [bv(k) for k in ["k1", "k2", "ty1", "ty2"]]
    prove(
        f,
        "sema_subst",
        "a two-entry merge is functional precisely when shared binders agree",
        "overwrite conflicting target binding",
        True,
        lambda m: z.Or(key1 != key2, m, ty1 == ty2) != z.Implies(key1 == key2, ty1 == ty2),
    )
    f = fn(EXT, "TypeCheckExtendCheckInterfacesForTy")
    f.need(
        "GetBestInstantiatedTy",
        "TypeCheckExtendRecordInterfaceType",
        "!interfaceType.TestAttr(Attribute.IMPORTED)",
        "TypeCheckExtendDiagDuplicateInterface",
        "valid = false",
    )
    inherited, imported = z.Bools("inherited imported")
    expr = f.capture(r"if \((inheritedInterfaces.Contains.*?)\) {")
    prove(
        f,
        "sema_duplicate",
        "a local latest interface conflicts with inherited or repeated instantiated interface",
        "require three occurrences",
        z.UGT(ty1, 0),
        lambda m: (
            z.And(
                z.Not(imported),
                translate(
                    expr.replace("> 1", "> 2" if m else "> 1"),
                    {
                        "inheritedInterfaces.Contains(interfaceTys[idx])": inherited,
                        "interfaceTypes[idx].size": wide(ty1),
                    },
                ),
            )
            != z.And(z.Not(imported), z.Or(inherited, ty1 != 1))
        ),
    )
    f = fn(EXT, "CheckExtendGenerics")
    f.need(
        "if (isMovedCommon)",
        "return true",
        "SameTy(usedTy, paramTy)",
        "if (!found)",
        "unused.add",
        "unused.isEmpty()",
        "return true",
    )
    moved = f.guard(
        "let isMovedCommon = ",
        {
            "extendDecl.TestAttr(Attribute.IMPORTED)": imported,
            "extendDecl.TestAttr(Attribute.FROM_COMMON_PART)": u,
            "extendDecl.TestAttr(Attribute.COMMON)": v,
        },
        " if (isMovedCommon)",
    )
    prove(
        f,
        "sema_extend_binders",
        "imported generic extensions cannot skip the used-parameter rule through common flags",
        "drop imported exclusion",
        imported,
        lambda m: z.Or(z.And(u, v) if m else moved, z.And(it, jt)) != z.And(it, jt),
    )


def run():
    signature()
    instantiation()
    extensions()
