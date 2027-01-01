#!/usr/bin/env python3
"""Replay stronger properties which do not follow from the current source.
No negative-control edits are made in these queries.
"""

import sys

sys.dont_write_bytecode = True
from core import CH, MOD, RT, bv, check, constants, fn, re, translate, wide, z
from imports import LOOK, DEP, RES, backedge, reexport
from generic import DL


def witness(label, condition, **fields):
    values = check(condition, z.sat, label, tuple(fields.values()))
    print("SAT", label, *(k + "=" + v for k, v in zip(fields, values)))


def run():
    f = fn(RES, "HandleParsedPackage")
    f.need(
        "IsOnlyUsedByMacro(pkg.fullPackageName) && shouldPromoteMacroUse",
        "return ResolveImportedPackageHeaders",
        "return true",
    )
    cur, dest, macro, prior, active = z.Bools(
        "current_imported target_imported macro_only prior_success active"
    )
    # Ordinary already parsed package, existing path, no macro promotion.
    ok = z.And(prior, z.Not(backedge(dest, cur)), z.Not(macro))
    witness(
        "imported_cycle",
        z.And(cur, dest, active, ok),
        current_imported=cur,
        target_imported=dest,
        active_ancestor=active,
        macro_only=macro,
        success=ok,
    )

    for name, seen in [
        ("AddPackageDeclMap", "visitedPkgs"),
        ("BuildPackageMembers", "packageMembersVisited"),
    ]:
        f = fn(LOOK, name)
        f.need(
            seen + ".contains(fullPackageName)) { return }",
            seen + ".add(fullPackageName)",
            "GetPackageRelation(importedPackage, fullPackageName)",
            "importedPackage: fullPackageName",
        )
        level, a, b = [bv(k, 2) for k in ("level", "A", "B")]

        # The visited branch returns the map from the first visit unchanged.
        def cached(first, second):
            def visit(visited, previous, relation):
                return z.If(visited, previous, reexport(f, level, relation))

            return visit(True, visit(False, False, first), second)

        ab, ba = cached(a, b), cached(b, a)
        witness(
            name,
            z.And(level == 1, a == 1, b == 2, ab != ba),
            access=level,
            first_relation=a,
            other_relation=b,
            child_first=ab,
            sibling_first=ba,
        )
    f = fn(DEP, "GetDirectDependencyPackageDecls")
    f.need(
        "sort(edgeNames",
        "for (reExportPackageName in reExports)",
        "!collected.add(reExportPkgDecl)",
        "packageDecls.add(reExportPkgDecl)",
        "return packageDecls",
    )
    if "sort(" in f.body.split("for (reExportPackageName in reExports)")[1]:
        raise ValueError("recheck re-export order")
    x, y = bv("X", 8), bv("Y", 8)
    # Distinct nonmacro declarations, neither previously collected.
    witness(
        "macro_reexport_order",
        z.And(x == 1, y == 2, z.Concat(x, y) != z.Concat(y, x)),
        first=x,
        second=y,
        xy=z.Concat(x, y),
        yx=z.Concat(y, x),
    )
    f = fn(DL, "MapFlatGenericParameters")
    f.need(
        "reader.VectorLength(typeParams) < generic.typeParameters.size",
        "reader.VectorLength(typeParams) } else { generic.typeParameters.size }",
        "while (idx < limit)",
        "idx++",
    )
    wire, existing = bv("wire"), bv("existing")
    limit = z.If(z.ULT(wire, existing), wire, existing)
    witness(
        "partial_binder_mapping",
        z.And(wire == 2, existing == 1, z.ULT(limit, wire)),
        wire=wire,
        existing=existing,
        mapped=limit,
        unmapped=wire - limit,
    )
    f = fn(RT, "VerifierTemplate.Verify", "elemLen")
    p, n, w = [wide(bv(k)) for k in ("p", "n", "w")]
    accepted = translate(f.capture(r"return Check\((.*)\)$"), {"elem": p, "size_": n, "elemLen": w})
    read = fn(MOD + "CjoReader", "IsInBounds").guard("return ", {"pos": p, "data.size": n, "width": w})
    witness(
        "full_span",
        z.And(n == 16, w == n, p == 0, accepted != read),
        start=p,
        length=w,
        size=n,
        reader=read,
        verifier=accepted,
    )
    path = CH + "CHIRFlatBufferBindingsExpression"
    f = fn(path, "PackageFormat_MultiBranch.Verify")
    c = constants(CH + "CHIRFlatBufferSchema")
    field = fn(path, "PackageFormat_MultiBranch.GetSourceExpr")
    off = c[field.capture(r"GetField\((\w+)")]
    wd = fn(CH + "CHIRFlatBufferWriteBindingsExpression", "MultiBranchBuilder.add_sourceExpr")
    slot = wd.num(r"AddU8\((\d+), sourceExpr")
    default = c[wd.capture(r"defaultValue: (\w+)")]
    touched = [c[t] for t in set(re.findall(r"CHIRFB_MULTI_BRANCH_VT_\w+", f.body))]
    payload, vt = bv("source_expr", 8), bv("voffset", 16)
    covered = z.Or(*[vt == k for k in touched])
    witness(
        "multibranch_projection",
        z.And(payload == 1, payload != default, vt == 4 + slot * 2, vt == off, z.Not(covered)),
        value=payload,
        vt=vt,
        verified=covered,
    )


if __name__ == "__main__":
    run()
