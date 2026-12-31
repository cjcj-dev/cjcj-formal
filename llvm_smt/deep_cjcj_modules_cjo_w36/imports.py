"""Package resolution. Relations and access levels are finite sorts, encoded in two bits."""

from core import MOD, SEM, bv, fn, lookup, prove, re, translate, val, z

LOOK = MOD + "ImportLookup"
RES = MOD + "ImportResolution"
DEP = MOD + "PackageDependencies"
UTIL = MOD + "ModulesUtils"
DIAG = MOD + "ImportDiagnostics"
levels = ["PRIVATE", "INTERNAL", "PROTECTED", "PUBLIC"]
relations = ["NONE", "CHILD", "SAME_MODULE", "SAME_PACKAGE"]


def rank(f, x):
    arms = re.findall(r"case AccessLevel\.(\w+) => (\d+)", f.body)
    return lookup(x, [(levels.index(k), int(v)) for k, v in arms], val(-1, 8))


def visible(level, rel, sema=False, mutate=False):
    f = fn(SEM + "TypeCheckAccess", "AccessIsVisible") if sema else fn(LOOK, "IsVisibleFromPackage")
    obj, enum = ("decl", "ModulesPackageRelation") if sema else ("node", "PackageRelation")
    atoms = {obj + ".TestAttr(Attribute." + k + ")": level == i for i, k in enumerate(levels)}
    atoms.update({enum + "." + k: val(i, 2) for i, k in enumerate(relations)})
    atoms["relation"] = rel
    expr = f.body.removeprefix("return ")
    return translate(expr.replace("!=", "==") if mutate else expr, atoms)


def compatible(x, y, m=False):
    a = fn(LOOK, "ImportAccessLevelIndex")
    op = fn(LOOK, "IsCompatibleImportAccessLevel")
    return translate(
        op.body[7:].replace("<=", "<" if m else "<="),
        {"ImportAccessLevelIndex(srcLevel)": rank(a, x), "ImportAccessLevelIndex(refLevel)": rank(a, y)},
    )


def visibility():
    d, r, l, h = [bv(k, 2) for k in ["decl", "relation", "level", "next_level"]]
    spec = lookup(r, [(0, d == 3), (1, d != 0), (2, z.UGE(d, 2))], z.BoolVal(True))
    prove(
        fn(LOOK, "IsVisibleFromPackage"),
        "mod_visibility",
        "complete four-level relation matrix",
        "invert protected relation test",
        True,
        lambda m: visible(d, r, mutate=m) != spec,
    )
    prove(
        fn(SEM + "TypeCheckAccess", "AccessIsVisible"),
        "sema_visibility",
        "sema and module visibility agree for every relation",
        "reverse protected test in sema",
        True,
        lambda m: visible(d, r, True, m) != visible(d, r),
    )
    f = fn(LOOK, "IsCompatibleImportAccessLevel")
    prove(
        f,
        "mod_rank",
        "re-export access is reflexive and cannot elevate the declaration",
        "use strict rank order",
        True,
        lambda m: compatible(l, d, m) != z.ULE(l, d),
    )
    f = fn(LOOK, "IsVisibleImportedDecl")
    prove(
        f,
        "mod_filter",
        "access rank and relation jointly filter named and wildcard imports",
        "replace conjunction by disjunction",
        True,
        lambda m: (
            translate(
                f.body[7:].replace("&&", "||" if m else "&&"),
                {
                    "IsCompatibleImportAccessLevel(importLevel, GetAccessLevel(decl))": compatible(l, d),
                    "IsVisibleFromPackage(decl, relation)": visible(d, r),
                },
            )
            != z.And(z.ULE(l, d), spec)
        ),
    )
    f = fn(LOOK, "AddImportedDeclsWithAccess").need(
        "if (IsCompatibleImportAccessLevel(importLevel, GetAccessLevel(decl)))", "PutImportedDecl("
    )
    prove(
        f,
        "mod_reexport_chain",
        "two compatible hops cannot widen the original access",
        "swap access arguments on second hop",
        compatible(l, d),
        lambda m: z.And(compatible(l, h) if m else compatible(h, l), z.UGT(h, d)),
    )
    f = fn(LOOK, "AddReExportedMembers")
    f.need(
        "IsImportAll()",
        "targetMembers, name,",
        "return",
        "importedMembers.get(sourceName)",
        "if (importSpec.IsImportAlias())",
        "importSpec.content.aliasName.Val()",
        "else { sourceName }",
        "targetMembers, targetName,",
    )
    all_, alias = z.Bools("wildcard alias")
    src, dest, query = [bv(k) for k in ["source", "alias_name", "query"]]
    prove(
        f,
        "mod_alias",
        "wildcards retain keys and only named aliases rename the key",
        "apply alias to wildcard",
        True,
        lambda m: (
            (z.If(z.And(alias, z.Or(m, z.Not(all_))), dest, src) == query)
            != z.Or(z.And(z.Or(all_, z.Not(alias)), src == query), z.And(z.Not(all_), alias, dest == query))
        ),
    )
    f = fn(UTIL, "GetPackageRelation")
    f.need(
        "pureSrcFullPackageName == pureTargetFullPackageName",
        "return PackageRelation.SAME_PACKAGE",
        "targetPath.size < srcPath.size && startsWithPath(srcPath, targetPath)",
        "return PackageRelation.CHILD",
        "srcPath[0] == targetPath[0]",
        "return PackageRelation.SAME_MODULE",
        "return PackageRelation.NONE",
    )
    x, y = bv("src_len", 3), bv("dest_len", 3)
    a, b = [bv(k, 8) for k in ("src_path", "dest_path")]
    prefix = lambda n: z.And(
        *[
            z.Implies(z.UGT(n, j), z.Extract(2 * j + 1, 2 * j, a) == z.Extract(2 * j + 1, 2 * j, b))
            for j in range(4)
        ]
    )
    eq = z.And(x == y, prefix(x))

    def relation(m):
        return z.If(
            eq, 3, z.If(z.And(z.ULT(y, x), prefix(val(1, 3) if m else y)), 1, z.If(prefix(val(1, 3)), 2, 0))
        )

    prove(
        f,
        "mod_path",
        "child implies strict component prefix over paths of one to four components",
        "compare only module component",
        z.And(z.UGE(x, 1), z.UGE(y, 1), z.ULE(x, 4), z.ULE(y, 4)),
        lambda m: (relation(m) == 1) != z.And(z.ULT(y, x), prefix(y)),
    )
    f = fn(DIAG, "CheckImports")
    f.need(
        "fullPackageName != packageValue.fullPackageName",
        "package_import_inconsistent",
        "fullPackageName == pkg.fullPackageName",
        "package_import_itself_illegal",
        "IMPLICIT_ADD",
    )
    pkg, name, actual = [bv(k) for k in ("package", "name", "actual")]
    prove(
        f,
        "mod_self_cycle",
        "a resolved self-edge is diagnosed before the implicit-import exemption",
        "move exemption ahead of self test",
        z.And(name == actual, pkg == actual),
        lambda m: z.Not(z.And(name == pkg, z.Not(z.Bool("implicit")) if m else True)),
    )
    parent = z.Bool("direct_parent")
    expr = f.capture(
        r"if \(\(ImportAccessLevelIndex\(packageValue.accessible\)(.*?)\) { diag.*?package_accessibility"
    )
    expr = "(ImportAccessLevelIndex(packageValue.accessible)" + expr
    atoms = {
        "ImportAccessLevelIndex(packageValue.accessible)": d,
        "ImportAccessLevelIndex(AccessLevel.INTERNAL)": val(1, 2),
        "ImportAccessLevelIndex(AccessLevel.PROTECTED)": val(2, 2),
        "relation": r,
        "PackageRelation.NONE": val(0, 2),
        "PackageRelation.CHILD": val(1, 2),
        "IsSuperPackage(pkg.fullPackageName, fullPackageName)": parent,
    }
    prove(
        f,
        "mod_package_access",
        "internal package permits child and immediate parent, protected permits module",
        "remove immediate parent exception",
        z.And(r != 3, d != 0, z.Implies(parent, r == 2)),
        lambda m: (
            translate(
                expr,
                dict(
                    atoms, **{"IsSuperPackage(pkg.fullPackageName, fullPackageName)": False if m else parent}
                ),
            )
            != z.Or(z.And(d == 1, r != 1, z.Not(parent)), z.And(d == 2, r == 0))
        ),
    )


def backedge(targetImported, curImported, mut=False):
    f = fn(RES, "ResolveImportedPackageForFile")
    f.need(
        "if (let Some(importPkg) <- GetPackage(fullPackageName))",
        "!importPkg.TestAttr(Attribute.IMPORTED) && curPkg.TestAttr(Attribute.IMPORTED)",
        "success = false",
        "module_same_name_with_indirect_dependent_pkg",
        "HandleParsedPackage",
        "&& success",
        "ResolveImportedPackageHeaders(importPkg, isRecursive: true) && success",
    )
    expr = f.capture(r"if \((!importPkg.TestAttr\(Attribute.IMPORTED\) && .*?)\) { success = false")
    return translate(
        expr[1:] if mut else expr,
        {
            "importPkg.TestAttr(Attribute.IMPORTED)": targetImported,
            "curPkg.TestAttr(Attribute.IMPORTED)": curImported,
        },
    )


def reexport(f, level, relation):
    f.need("importSpec.IsReExport() && IsVisibleFromPackage(importSpec, relation)")
    return z.And(level != 0, visible(level, relation))


def graph():
    f = fn(RES, "ResolveImportedPackageForFile")
    fn(RES, "ResolveImportedPackageHeaders").need(
        "!ResolveImportedPackageForFile", "success = false", "return success"
    )
    # A source root and three recursively loaded headers. Each inner result
    # combines with the prior file status, even after a successful sibling.
    prior = z.Bools("prior0 prior1 prior2 sibling")

    def accepts(m):
        ok = z.Not(backedge(False, True, m))
        for old in prior:
            ok = z.And(ok, old)
        return ok

    prove(
        f,
        "mod_cycle_to_source",
        "indirect return to source fails through three header frames",
        "invert imported target test",
        True,
        accepts,
    )
    f = fn(RES, "NeedCollectDependency")
    atoms = dict(
        zip(
            [
                "depName == curName",
                "AlreadyLoaded(depName)",
                "isCurMacro",
                "isDepMacro",
                "depName == AST_PACKAGE_NAME",
                "IsReExportBy(curName, depName)",
            ],
            z.Bools("self loaded macro depmacro ast publicEdge"),
        )
    )
    self_, loaded, macro, dm, ast, rex = atoms.values()
    reject = f.guard("if (", atoms)
    include = translate(f.capture(r"if \((!isCurMacro.*?)\) { return true"), atoms)
    prove(
        f,
        "mod_collect",
        "loaded or reflexive edges are suppressed even for macro exceptions",
        "omit loaded predicate",
        True,
        lambda m: (
            z.And(z.Not(self_ if m else reject), include)
            != z.And(z.Not(z.Or(self_, loaded)), z.Or(z.Not(macro), dm, ast, rex))
        ),
    )
    f = fn(DEP, "AddDependenciesForImport")
    f.need(
        "packageValue.fullPackageName == pkg.fullPackageName",
        "return",
        "AddDependency(",
        "AddDependenciesForPackage(",
        "importSpec.IsReExport()",
        "reExports.add(fullPackageName)",
    )
    level, rel = bv("level", 2), bv("rel", 2)
    prove(
        f,
        "mod_visible_edges",
        "all re-export edges correspond to real non-self dependencies with visible specs",
        "record hidden re-exports",
        True,
        lambda m: z.And(
            z.Not(self_), level != 0, z.Or(m, reexport(f, level, rel)), z.Not(visible(level, rel))
        ),
    )
    f = fn(DEP, "GetDirectDependencyPackageDecls")
    f.need(
        "collected.add(pkgDecl)",
        "!collected.add(reExportPkgDecl)",
        "continue",
        "reExportPkgDecl.srcPackage.isMacroPackage",
        "tmpQueue.add(reExportPkgDecl)",
        "packageDecls.add(reExportPkgDecl)",
    )
    direct, a, b = z.Bools("direct pathA pathB")

    def multiplicity(m):
        seen = direct
        out = z.If(direct, 1, 0)
        for path in (a, b):
            out += z.If(z.And(path, z.Not(seen)), 1, 0)
            if not m:
                seen = z.Or(path, seen)
        return out

    prove(
        f,
        "mod_macro_diamond",
        "shared ordinary leaf appears once across direct and macro paths",
        "skip marking re-export before enqueue",
        True,
        lambda m: multiplicity(m) != z.If(z.Or(direct, a, b), 1, 0),
    )
    f = fn(DEP, "GetAllDependencyPackageNames")
    f.need(
        "stack[stack.size - 1]",
        "packageNames.contains(pkgName)",
        "continue",
        "GetEdges(pkgName)",
        "stack.add(edgeName)",
        "packageNames.add(pkgName)",
        "includeMacroPkg || !importManager.IsMacroRelatedPackageName(pkgName)",
        "sort(out,",
        "left < right",
        "Ordering.LT",
    )
    # Abstract stack operations as asynchronous expansion of one reachable node.
    # Nodes 0,1 feed 2, with an optional cycle 2 -> 0. Five edges maximum.
    e0, e1, e02, e12, e20, inc = z.Bools("rootA rootB AC BC CA includeMacro")
    flags = bv("macro_subset", 3)
    bit = lambda cond, n: z.If(cond, val(1 << n, 3), val(0, 3))

    def walk(reverse, m):
        pending = bit(e0, 0) | bit(e1, 1)
        seen = val(0, 3)
        for _ in range(3):
            item = val(0, 3)
            for j in [2, 1, 0] if reverse else [0, 1, 2]:
                item = z.If((pending & (1 << j)) != 0, val(1 << j, 3), item)
            seen = seen | item
            children = z.If(
                item == 1, bit(e02, 2), z.If(item == 2, bit(e12, 2), bit(z.And(item == 4, e20), 0))
            )
            pending = ((val(0, 3) if m else pending) | children) & ~seen
        return seen & z.If(inc, val(7, 3), ~flags)

    leaf = z.Or(z.And(e0, e02), z.And(e1, e12))
    reach = bit(z.Or(e0, z.And(leaf, e20)), 0) | bit(e1, 1) | bit(leaf, 2)
    prove(
        f,
        "mod_diamond_closure",
        "both expansion orders give exact filtered reachability even with a leaf back-edge",
        "discard pending siblings",
        True,
        lambda m: z.Or(
            walk(True, m) != walk(False, m), walk(True, m) != (reach & z.If(inc, val(7, 3), ~flags))
        ),
    )
    f = fn(LOOK, "AddPackageDeclMap")
    f.need(
        "visitedPkgs.contains(fullPackageName)",
        "return",
        "visitedPkgs.add(fullPackageName)",
        "AddPackageDeclMap(pkgName, importedPackage: fullPackageName)",
        "AddImportsToMap(",
    )
    left, right = bv("left", 2), bv("right", 2)
    prove(
        f,
        "mod_uniform_diamond",
        "same incoming relation gives the same first-visit re-export decision",
        "use unrelated relation for right traversal",
        left == right,
        lambda m: reexport(f, level, left) != reexport(f, level, val(0, 2) if m else right),
    )


def sorting():
    f = fn(LOOK, "CompNodeByPos")
    f.need("CompareFileLineCol", "cmp != 0", "return cmp < 0", "return left.objectId < right.objectId")
    x, y = [bv(k, 64) for k in ["a", "b"]]
    px, py = bv("posA"), bv("posB")

    def less(a, b, i, j, m=False):
        return z.If(a != b, z.ULT(a, b), z.BoolVal(False) if m else z.ULT(i, j))

    prove(
        f,
        "mod_decl_order",
        "distinct object IDs give a unique order even at identical positions",
        "erase object ID tie break",
        x != y,
        lambda m: less(px, py, x, y, m) == less(py, px, y, x, m),
    )
    f = fn(LOOK, "AddDeclIfMissing")
    f.need(
        "n == 0",
        "last.objectId == targetId",
        "return",
        "CompNodeByPos(last, decl)",
        "values.add(decl)",
        "hi: Int64 = n - 2",
        "while (lo <= hi)",
        "(lo + hi) >> 1",
        "cur.objectId == targetId",
        "lo = mid + 1",
        "hi = mid - 1",
        "values.add(decl, at: lo)",
    )

    # Second insertion, n=1, has an empty binary-search interval.
    def insert(i, j, a, b, m):
        before = less(a, b, i, j)
        return z.If(
            z.And(i == j, z.Not(m)), z.Concat(i, val(0, 64)), z.If(before, z.Concat(i, j), z.Concat(j, i))
        )

    prove(
        f,
        "mod_diamond_overloads",
        "two singleton paths merge canonically and deduplicate the same object",
        "omit last ID fast return",
        z.And(x != 0, y != 0, z.Implies(x == y, px == py)),
        lambda m: z.Or(
            insert(x, y, px, py, m) != insert(y, x, py, px, m),
            z.And(x == y, z.Extract(63, 0, insert(x, y, px, py, m)) != 0),
        ),
    )
    lo, hi, target = z.Ints("lo hi target")
    mid = (lo + hi) / 2
    step = f.num(r"lo = mid \+ (\d+)")
    prove(
        f,
        "mod_binary_progress",
        "each nonmatching search branch shrinks the interval and retains any matching index",
        "keep midpoint on lower advance",
        z.And(lo >= 0, lo <= target, target <= hi, target != mid, hi < 2**31),
        lambda m: z.If(
            mid < target,
            z.Or(mid + step - int(m) <= lo, mid + step - int(m) > target),
            z.Or(mid - 1 >= hi, mid - 1 < target),
        ),
    )


def run():
    visibility()
    graph()
    sorting()
