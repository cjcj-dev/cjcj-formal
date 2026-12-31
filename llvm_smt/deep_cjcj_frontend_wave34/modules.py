"""FlatBuffer fields, case tables, visibility and ABI input selection."""

import re
from z3 import (
    And,
    BitVecSort,
    BitVecVal,
    BitVecs,
    Bool,
    BoolVal,
    Bools,
    Concat,
    Extract,
    Function,
    If,
    Implies,
    Int,
    Ints,
    Not,
    Or,
    UGT,
    ULE,
    ULT,
)
from core import check, condition, finding, one, path_for, pick, source, squash, unit, within

wire = unit("modules", "CjoWireMapping")
version = unit("modules", "CjoVersion")
loader = unit("modules", "ASTSerialization")
lookup = unit("modules", "ImportLookup")
export = unit("modules", "CjoExportHashes")
schema = {
    k: int(v)
    for k, v in re.findall(
        r"const (MF_\w+): UInt16 = (\d+)u16", source(path_for("modules", "ModuleFormatSchema"))
    )
}


def versions():
    v = wire("CjoVersionBytes")
    order = re.findall(r"out.add\(CJO_(\w+)_VERSION\)", v)
    read = loader("ReadCjoVersion", "packageTable.isNone()", "cjoVer.isNone()", "return (result, true)")
    struct = unit("modules", "ModuleFormatStructs")
    fields = re.findall(r"result.(\w+) = version.(Get\w+Num)", read)
    index = {k.upper(): struct(f).num(r"pos \+ (\d)") for k, f in fields}
    vals = dict(zip(["MAJOR", "MINOR", "PATCH"], BitVecs("major minor patch", 8)))
    image = [vals[k] for k in order]
    check(
        v,
        "modules_triplet",
        "written version slots invert all three UInt8 getters",
        "rotate minor and patch",
        BoolVal(True),
        lambda m: And(*[image[(3 - i) % 3 if m else i] == vals[k] for k, i in index.items()]),
    )
    current = {
        k: int(v)
        for k, v in re.findall(
            r"CJO_(\w+)_VERSION: UInt8 = (\d+)u8", source(path_for("modules", "CjoVersion"))
        )
    }
    comp = version("CompareCjoVersion", "lhsMajor != rhsMajor", "lhsMinor < rhsMinor", "lhsMinor > rhsMinor")
    labels = re.findall(r"return CjoVersionOrder.(\w+)", comp)

    def compare(a, b, m=False):
        return If(a[0] != b[0], 3, If(ULT(a[1], b[1]), 1, If(UGT(a[1], b[1]), 1 if m else 2, 0)))

    label = dict(zip(labels, [3, 1, 2, 0]))

    def pred(body, a, b):
        return one(compare(a, b), [label[k] for k in re.findall(r"CjoVersionOrder.(\w+)", body)])

    low = version("VersionAtMost", "CompareCjoVersion(")
    high = version("VersionAtLeast", "CompareCjoVersion(")
    same = version("VersionExactly", "CompareCjoVersion(")
    a, b, c = [BitVecs(f"m{i} n{i}", 8) for i in range(3)]
    cur = [BitVecVal(current[k], 8) for k in ["MAJOR", "MINOR"]]
    check(
        comp,
        "modules_version_order",
        "older is converse of newer for all unsigned versions",
        "classify newer as older",
        a[0] == b[0],
        lambda m: (compare(a, b, m) == 1) == (compare(b, a, m) == 2),
    )
    check(
        low,
        "modules_atmost_transitive",
        "at-most composes across three comparable versions",
        "admit cross-major edge",
        pred(low, b, c),
        lambda m: Implies(Or(pred(low, a, b), And(m, a[0] != b[0])), pred(low, a, c)),
    )
    check(
        high,
        "modules_version_dual",
        "at-least and reversed at-most coincide including different majors",
        "exclude equality",
        BoolVal(True),
        lambda m: And(pred(high, a, b), Or(not m, compare(a, b) != 0)) == pred(low, b, a),
    )
    check(
        same,
        "modules_exact_meet",
        "exact match is intersection of both version bounds",
        "compare only minor",
        BoolVal(True),
        lambda m: (a[1] == b[1] if m else pred(same, a, b)) == And(pred(high, a, b), pred(low, a, b)),
    )
    compat = version("CheckCjoVersionCompat", "cjoMajor != CJO_MAJOR_VERSION", "cjoMinor > CJO_MINOR_VERSION")
    check(
        compat,
        "modules_reader_order",
        "reader acceptance equals at-most pinned version",
        "reject current minor",
        BoolVal(True),
        lambda m: And(a[0] == cur[0], (ULT if m else ULE)(a[1], cur[1])) == pred(low, a, cur),
    )
    gate = loader(
        "CheckCjoVersion",
        "if (cjoVer.isNone())",
        "CheckCjoVersionCompat(ver.GetMajorNum(), ver.GetMinorNum())",
        "CjoVersionCompat.COMPATIBLE",
    )
    some = Bool("hasVersion")
    check(
        gate,
        "modules_presence",
        "missing header never passes and current header passes",
        "accept missing struct",
        pred(same, a, cur),
        lambda m: If(some, pred(low, a, cur), m) == some,
    )


def tags():
    # IDs on the left are semantic labels. No assumption that their ordinal equals the wire value.
    for name, writer, file, reader in [
        ("operator", "OperatorKindToFlat", "CjoExprLoader", "FlatOperatorKind"),
        ("capture", "CaptureKindToFlat", "CjoExprLoader", "FlatCaptureKind"),
        ("literal", "LitConstKindToFlat", "CjoExprLoader", "FlatToLitConstKind"),
        ("string", "StringKindToFlat", "CjoExprLoader", "FlatToStringKind"),
        ("builtin", "BuiltInTypeToFlat", "CjoDeclLoader", "FlatBuiltInType"),
        ("overflow", "OverflowPolicyToFlat", "CjoExprLoader", "FlatOverflowStrategy"),
        ("primitive", "TypeKindToFlat", "CjoTypeLoader", "GetASTTypeKind"),
        ("access", "ImportAccessModifier", "CjoSignatureMaterializer", "FlatImportAccessLevel"),
    ]:
        w = wire(writer)
        r = unit("modules", file)(reader)
        enc = {k: int(v) for k, v in re.findall(r"(?:case |== )\w+\.(\w+)(?: => |\) \{ return )(\d+)u", w)}
        dec = {int(v): k for v, k in re.findall(r"(?:case |== )(\d+)u8(?: => |\) \{\s*return )\w+\.(\w+)", r)}
        if name == "string":
            dec[0] = re.search(r"case _ => StringKind\.(\w+)", r)[1]
            unknown = Int("tag")
            reencoded = pick(unknown, {i: enc[k] for i, k in dec.items()}, enc[dec[0]])
            finding(
                "unknown_string_kind",
                And(unknown == 4, reencoded != unknown),
                input=unknown,
                reencoded=reencoded,
            )
        if name == "access":
            enc["PRIVATE"] = int(re.findall(r"return (\d+)u8", w)[-1])
            dec[0] = re.findall(r"return AccessLevel\.(\w+)", r)[-1]
        if name == "primitive":
            dec = {
                schema[k]: v
                for k, v in re.findall(r"kind == (MF_TYPE_KIND_\w+)\) \{ return TypeKind\.(\w+)", r)
            }
            enc = {k: v for k, v in enc.items() if 1 <= v <= 17}
        if len(enc) != len(dec) or len(enc) < 2:
            raise ValueError((name, enc, dec))
        semantic = {k: i for i, k in enumerate(sorted(enc, reverse=True))}
        to = {semantic[k]: v for k, v in enc.items()}
        back = {v: semantic[k] for v, k in dec.items()}
        x = Int("label")
        check(
            w,
            "modules_tag_" + name,
            "all supported " + name + " tags survive writer and reader",
            "alias two wire values",
            one(x, to),
            lambda m: pick(pick(x, {**to, 0: to[int(m)]}), back) == x,
        )
    w = unit("modules", "CjoWriter")(
        "AST2FB", "AppendU64(bytes, hashes.signatureHash)", "AppendU64(bytes, hashes.exportBodyHash)"
    )
    r = unit("modules", "ModuleFormatReadBindings")(
        "GetExportHashes", "GetStruct(MF_PACKAGE_VT_EXPORT_HASHES_V1)"
    )
    unit("modules", "ModuleFormatReadBindings")("GetCjoVersion", "GetStruct(MF_PACKAGE_VT_CJOVERSION)")
    slots = w.nums(r"AddStruct\((\d+), (?:bytes|cjoVersion),")
    x = Int("slot")
    check(
        w,
        "modules_header_slots",
        "version and export fields use correct FlatBuffer vtable offsets",
        "shift struct field number",
        within(x, 0, 1),
        lambda m: (
            4 + 2 * (pick(x, dict(enumerate(slots))) + int(m))
            == If(x == 0, schema["MF_PACKAGE_VT_EXPORT_HASHES_V1"], schema["MF_PACKAGE_VT_CJOVERSION"])
        ),
    )
    append = unit("modules", "CjoTypeWriter")("AppendU64", "value & 0xffu64")
    shifts = [0] + append.nums(r"value >> (\d+)")
    sig, body = BitVecs("signature body", 64)

    def recovered(m):
        data = [Extract(s + 7, s, v) for v in (sig, body) for s in shifts]
        offset = r.num(r"offset \+ (\d+)") - int(m)
        return Concat(*reversed(data[offset : offset + 8]), *reversed(data[:8]))

    check(
        append,
        "modules_digest_roundtrip",
        "little-endian struct preserves two independent 64-bit lanes",
        "overlap lanes by one byte",
        BoolVal(True),
        lambda m: recovered(m) == Concat(body, sig),
    )


def visibility():
    ranks = lookup("ImportAccessLevelIndex")
    table = {k: int(v) for k, v in re.findall(r"case AccessLevel.(\w+) => (\d)", ranks)}
    compat = lookup(
        "IsCompatibleImportAccessLevel",
        "ImportAccessLevelIndex(srcLevel) <= ImportAccessLevelIndex(refLevel)",
    )
    visible = lookup(
        "IsVisibleFromPackage",
        "Attribute.PUBLIC",
        "relation == PackageRelation.SAME_PACKAGE",
        "Attribute.PROTECTED) && relation != PackageRelation.NONE",
        "Attribute.INTERNAL",
        "relation == PackageRelation.CHILD",
    )

    # relation levels NONE, related (non-child), CHILD, SAME
    def vis(d, r, m=False):
        comparisons = {f"node.TestAttr(Attribute.{name})": d == rank for name, rank in table.items()}
        comparisons.update(
            {
                "relation == PackageRelation.SAME_PACKAGE": r == 3,
                "relation != PackageRelation.NONE": r != 0,
                "relation == PackageRelation.CHILD": r == 2,
                "relation != PackageRelation.CHILD": r != 2,
            }
        )
        return condition(
            visible.split("return ")[1].rsplit("}", 1)[0],
            comparisons,
            ("relation == PackageRelation.CHILD", "relation != PackageRelation.CHILD") if m else None,
        )

    d, a, b, r, s = Ints("decl first second relation other")
    pre = And(*[within(i, 0, 3) for i in [d, a, b, r, s]])
    relation = unit("modules", "ModulesUtils")(
        "GetPackageRelation",
        "targetPath.size < srcPath.size && startsWithPath(srcPath, targetPath)",
        "srcPath[0] == targetPath[0]",
        "return PackageRelation.CHILD",
        "return PackageRelation.SAME_MODULE",
    )
    # Canonical non-test paths. Each component is an arbitrary interned identifier.
    paths = [Ints(" ".join(f"part{j}_{i}" for j in range(4))) for i in range(3)]
    lens = Ints("outerLength middleLength childLength")

    def child(i, j, m=False):
        prefix = And(*[Implies(k < lens[j], paths[i][k] == paths[j][k]) for k in range(4)])
        return And(prefix, lens[j] + 1 == lens[i] if m else lens[j] < lens[i])

    check(
        relation,
        "modules_child_transitive",
        "strict package descent composes and preserves internal visibility",
        "require immediate child",
        And(*[within(n, 1, 4) for n in lens]),
        lambda m: Implies(
            And(child(2, 1, m), child(1, 0, m)), vis(table["INTERNAL"], If(child(2, 0, m), 2, 1))
        ),
    )
    check(
        visible,
        "modules_visibility_lattice",
        "visibility equals the access threshold across four relationships",
        "expose internal to unrelated",
        pre,
        lambda m: vis(d, r, m) == (d + r >= 3),
    )
    check(
        compat,
        "modules_access_transitive",
        "two non-widening imports cannot amplify access",
        "allow one rank increase on second hop",
        And(pre, a <= d),
        lambda m: Implies(b <= a + int(m), b <= d),
    )
    both = lookup(
        "IsVisibleImportedDecl",
        "IsCompatibleImportAccessLevel(importLevel, GetAccessLevel(decl)) && IsVisibleFromPackage(decl, relation)",
    )
    check(
        both,
        "modules_visibility_monotone",
        "a narrower import and closer relationship preserve successful lookup",
        "reverse compatibility",
        And(pre, b <= a, s >= r, vis(d, r), a <= d),
        lambda m: And(b >= d if m else b <= d, vis(d, s)),
    )
    build = lookup(
        "BuildPackageMembers",
        "packageMembersVisited.contains(fullPackageName)",
        "packageMembersVisited.add(fullPackageName)",
        "BuildPackageMembers(importedName, importedPackage: fullPackageName)",
        "importSpec.IsReExport() && IsVisibleFromPackage(importSpec, relation)",
    )
    lookup("AddImportedDeclsWithAccess", "IsCompatibleImportAccessLevel(importLevel, GetAccessLevel(decl))")
    edge1, edge2 = Bools("reexport1 reexport2")
    check(
        build,
        "modules_reexport_chain",
        "two-hop cold traversal requires both visible re-exports with compatible declaration",
        "omit first visibility test",
        pre,
        lambda m: (
            And(edge1, Or(m, vis(a, r)), a <= d, edge2, vis(b, s), b <= d)
            == And(edge1, edge2, r + a >= 3, s + b >= 3, d >= If(a > b, a, b))
        ),
    )
    build.require("GetPackageRelation(importedPackage, fullPackageName)")
    finding(
        "contextual_reexport",
        And(
            pre,
            a == table["INTERNAL"],
            d == table["PUBLIC"],
            r == 2,
            s == 0,
            vis(a, r),
            a <= d,
            Not(vis(a, s)),
        ),
        access=a,
        firstRelation=r,
        nextRelation=s,
        memoized=vis(a, r),
        fresh=vis(a, s),
    )
    add = lookup(
        "AddImportedDeclsWithAccess", "if (IsCompatibleImportAccessLevel(importLevel, GetAccessLevel(decl)))"
    )
    check(
        add,
        "modules_access_filter",
        "widening requested re-export level can only remove declarations",
        "use reversed level comparison",
        And(pre, b >= a),
        lambda m: Implies(b >= d if m else b <= d, a >= d if m else a <= d),
    )
    dep = unit("modules", "ImportResolution")(
        "NeedCollectDependency", "if (depName == curName || AlreadyLoaded(depName))"
    )
    macro, depMacro, isAST, reexp, known, same = Bools("macro depMacro ast reexp known same")

    def collect(m):
        formula = squash(dep).split("if (!isCurMacro")[1].split(") {")[0]
        return And(
            Not(known),
            Not(same),
            condition(
                "!isCurMacro" + formula,
                {
                    "isCurMacro": macro,
                    "isDepMacro": depMacro,
                    "depName == AST_PACKAGE_NAME": isAST,
                    "IsReExportBy(curName, depName)": reexp,
                },
                (" || IsReExportBy(curName, depName)", "") if m else None,
            ),
        )

    check(
        dep,
        "modules_macro_dependency",
        "re-exported known declarations bypass macro filter while loaded and self edges stay excluded",
        "remove re-export exception",
        And(macro, reexp),
        lambda m: collect(m) == Not(Or(known, same)),
    )
    alias = lookup(
        "AddReExportedMembers",
        "importSpec.IsImportAll()",
        "if (importSpec.IsImportAlias())",
        "importSpec.content.aliasName.Val()",
        "targetMembers, targetName",
    )
    use1, use2 = Bools("alias1 alias2")
    check(
        alias,
        "modules_alias_composition",
        "last explicit alias wins over two single-name imports",
        "discard first alias on plain forwarding",
        pre,
        lambda m: If(use2, b, If(And(use1, not m), a, d)) == If(And(use1, Not(use2)), a, If(use2, b, d)),
    )


def fingerprints():
    record = export(
        "RecordExport",
        "(isTopLevel || member) && decl.IsExportedDecl() && !decl.doNotExport && !IsInDeclWithAttribute(decl, Attribute.PRIVATE)",
        "!savesBody && !(visible && (generic || CanBeSrcExported(fd)))",
        "body.body }).isNone()",
        "exportSignatures.add(signature)",
    )
    top, member, exp, hide, priv, save, gen, src, has = Bools(
        "top member exported hide private saved generic source body"
    )

    def visible(m=False):
        text = squash(record).split("let visible = ")[1].split(" if (visible)")[0]
        return condition(
            text,
            {
                "isTopLevel": top,
                "member": member,
                "decl.IsExportedDecl()": exp,
                "decl.doNotExport": hide,
                "IsInDeclWithAttribute(decl, Attribute.PRIVATE)": priv,
            },
            (" && !IsInDeclWithAttribute(decl, Attribute.PRIVATE)", "") if m else None,
        )

    def recorded(g, m=False):
        guard = squash(record).split("if (!savesBody")[1].split(") { return }")[0]
        return And(
            has,
            Not(
                condition(
                    "!savesBody" + guard,
                    {"savesBody": save, "visible": visible(), "generic": g, "CanBeSrcExported(fd)": src},
                    ("generic || ", "") if m else None,
                )
            ),
        )

    check(
        record,
        "modules_private_cut",
        "private containment suppresses signature even for exported members",
        "drop ancestor privacy",
        And(priv, member),
        lambda m: Not(visible(m)),
    )
    check(
        record,
        "modules_generic_monotone",
        "adding generic eligibility preserves body recording and includes visible implementations",
        "ignore generic eligibility",
        BoolVal(True),
        lambda m: And(
            Implies(recorded(gen, m), recorded(True, m)), Implies(And(visible(), has), recorded(True, m))
        ),
    )
    layout = export(
        "LayoutHash",
        "member.astKind == ASTKind.VAR_DECL && !member.TestAttr(Attribute.STATIC)",
        "TypedIdentity(member)",
    )
    field, static = Bools("variable static")
    check(
        layout,
        "modules_layout_private",
        "private instance fields participate while static storage is excluded",
        "filter private fields",
        And(priv, field),
        lambda m: And(field, Not(static), Or(not m, Not(priv))) == Not(static),
    )
    fold = export("FoldExports", "sort(records)", "ASTHasher.CombineHash(result, record)")
    x, y, z = BitVecs("x y seed", 64)
    combine = Function("join", *[BitVecSort(64)] * 3)

    def f(x, y, m):
        swap = And(UGT(x, y), not m)
        return combine(combine(z, If(swap, y, x)), If(swap, x, y))

    check(
        fold,
        "modules_export_shuffle",
        "adjacent exchange preserves sorted two-record hash for any combiner",
        "omit sort",
        x != y,
        lambda m: f(x, y, m) == f(y, x, m),
    )
    hashes = export(
        "ExportHashes",
        "!spec.IsImportMulti() && spec.IsReExport(noSubPkg: pkg.noSubPkg)",
        "spec.content.GetImportedPackageName()",
        "spec.content.aliasName.Val()",
        "UInt64(ImportAccessModifier(spec))",
    )
    multi, reexport = Bools("multi reexport")
    # Compare two exports lists against an independent characteristic function.
    multi2, second = Bools("multi2 second")
    selector = squash(hashes).split("if (")[1].split(") {")[0]

    def include(a, b, m):
        return condition(
            selector,
            {"spec.IsImportMulti()": a, "spec.IsReExport(noSubPkg: pkg.noSubPkg)": b},
            ("&&", "||") if m else None,
        )

    check(
        hashes,
        "modules_reexport_inputs",
        "only eligible single-spec records extend signature bag",
        "include private imports",
        BoolVal(True),
        lambda m: (
            If(include(multi, reexport, m), 1, 0) + If(include(multi2, second, m), 1, 0)
            == 2 - If(Or(multi, Not(reexport)), 1, 0) - If(Or(multi2, Not(second)), 1, 0)
        ),
    )


def prove():
    versions()
    tags()
    visibility()
    fingerprints()
