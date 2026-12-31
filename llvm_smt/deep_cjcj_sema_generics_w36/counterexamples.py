#!/usr/bin/env python3
"""SAT searches over unmutated source slices. Excluded from proof counts."""

from paired_smt import check_z3
import sys

sys.dont_write_bytecode = True
import z3 as z
from engine import Slice
from semantic import macro_pair, MR, AC, TM, macro_constants


def witness(tag, condition, **fields):
    solver = z.Solver()
    solver.set(timeout=5000)
    solver.add(condition)
    if check_z3(solver) != z.sat:
        raise ValueError("unreproduced observation " + tag)
    model = solver.model()
    print(
        "SAT",
        tag,
        ", ".join(f"{name}={model.eval(v, model_completion=True)}" for name, v in fields.items()),
    )


def bounds():
    # Start with an empty assumption collection and an explicit bound T <: T.
    a = Slice("Assumption")
    a.require(304, "if (Ptr<Ty>(subTy) == Ptr<Ty>(baseTy)) { return true }")
    a.require(348, "typeConstraintCollection)) { continue } AddConstraint(")
    a.require(226, "exposedUpperBounds.remove(Ptr<Ty>(genericTy))", "genericTy.upperBounds.clear()")
    Slice("PreCheck").require(709, "ExposeGenericUpperBounds(ctx, generic) AssumptionSanityCheck(")
    sub, base = z.BitVecs("sub base", 4)
    hit = a.guard(306, {"Ptr<Ty>(subTy)": sub, "Ptr<Ty>(baseTy)": base})
    skip = a.guard(
        363,
        {
            "subTy.IsGeneric()": True,
            "LookUpConstraintCollection(subTy, baseTy, typeConstraintCollection)": hit,
        },
    )
    stored = z.Not(skip)
    after = z.And(stored, sub != base)
    cycle = a.guard(
        107,
        {
            "upper.IsGeneric()": True,
            "AreUpperBoundsDirectlyRecursive(HashSet<Ptr<GenericsTy>>(), upper)": after,
        },
    )
    witness(
        "S1",
        z.And(sub == 1, sub == base, z.Not(cycle)),
        T=sub,
        bound=base,
        stored=stored,
        cycleDiagnostic=cycle,
    )


def order():
    a = Slice(AC)
    a.require(
        306,
        "for (superType in extendDecl.inheritedTypes) { if (let Some(implInterface) <- AccessFindImplementInterface(typeManager, file, member, superType)) { return AccessIsTypeAccessible(typeManager, file, implInterface) } } return false",
    )
    a.require(
        285, "if (typeManager.PairIsOverrideOrImpl(member, candidate)) { return Some(interfaceType) }"
    )
    ma, mb, ia, ib = z.Bools("implementsA implementsB importedA importedB")

    def decision(seq):
        answer = z.BoolVal(False)
        for matches, imported in reversed(seq):
            found = a.guard(
                324, {"AccessFindImplementInterface(typeManager, file, member, superType)": matches}
            )
            access = a.guard(325, {"AccessIsTypeAccessible(typeManager, file, implInterface)": imported})
            answer = z.If(found, access, answer)
        return answer

    rows = [(ma, ia), (mb, ib)]
    ab, ba = decision(rows), decision(rows[::-1])
    permitted = a.guard(
        282,
        {
            "extendDecl.IsExportedDecl()": True,
            "allUpperBoundsImported": True,
            "hasAnyInterfacesImported": z.Or(ia, ib),
            "extendedTypeAccessible": True,
        },
    )
    witness(
        "S2",
        z.And(permitted, z.Not(ab), ba),
        implementsA=ma,
        implementsB=mb,
        importedA=ia,
        importedB=ib,
        AB=ab,
        BA=ba,
    )


def context():
    a = Slice(TM)
    a.require(2144, "return IsSubtype(leftFunc.retTy, rightFunc.retTy, implicitBoxed: noCast,")
    a.require(4195, "if (implicitBoxed) {", "return IsSubtype(leaf, root.TypeArgAt(0),")
    # 0 = Int64, 1 = Option<Int64>. Same empty params, ABI and modes.
    p, q, r = z.Bools("p q r")

    def sub(flag1, flag2, i, j):
        box = a.guard(2150, {"leftFunc.noCast": flag1, "rightFunc.noCast": flag2})
        peel = a.guard(
            4213,
            {
                "root.IsCoreOptionType()": j == 1,
                "root.TypeArgCount()": j,
                "1": 1,
                "allowOptionBox": True,
                "CountOptionNestedLevel(leaf)": i,
                "CountOptionNestedLevel(root)": j,
            },
        )
        return z.Or(i == j, z.And(box, peel))

    ab, bc, ac = sub(p, q, 0, 1), sub(q, r, 1, 1), sub(p, r, 0, 1)
    witness("S3", z.And(ab, bc, z.Not(ac)), A_noCast=p, B_noCast=q, C_noCast=r, AB=ab, BC=bc, AC=ac)


def macros():
    a = Slice(MR)
    a.require(
        100,
        "return false } } if ((let None <- decl.curFile)",
        "if (let Some(fd) <- (decl as FuncDecl)) { fds.add(fd) }",
        "macCall.BindDefinition(fds[0]) return true",
    )
    ismacro, parentheses, func, package, body = z.Bools("macro parens func package body")
    badkind = a.guard(
        105,
        {
            "decl.TestAttr(Attribute.MACRO_FUNC)": ismacro,
            "ASTKindEquals(decl.astKind, ASTKind.FUNC_DECL)": func,
        },
    )
    rejected = z.And(badkind, a.guard(106, {"invocation.hasParenthesis": parentheses}))
    skipped = a.guard(
        111,
        {
            "decl.curFile": True,
            "decl.curFile.getOrThrow().curPackage": True,
            "decl.curFile.getOrThrow().curPackage.getOrThrow().isMacroPackage": package,
        },
    )
    collected = z.And(z.Not(rejected), z.Not(skipped), a.guard(115, {"(decl as FuncDecl)": func}))
    n = z.If(collected, 1, 0)
    arity = z.BitVec("arity", 4)
    single = a.guard(
        130, {"fds.size": n, "1": 1, "fds[0].funcBody.getOrThrow().paramLists.isEmpty()": False}
    )
    mismatch = a.guard(137, {"argsSize": arity, **macro_constants})
    bind = z.And(single, body, z.Not(mismatch))
    witness(
        "M1",
        z.And(z.Not(ismacro), bind),
        macro=ismacro,
        func=func,
        parens=parentheses,
        macroPackage=package,
        arity=arity,
        bind=bind,
    )
    # Read the first short-circuit test only. The RHS throws before it
    # has a truth value when a candidate lacks a body.
    head, tail = a.read(130).split(" && ")
    if head != "fds.size == 1" or "funcBody.getOrThrow()" not in tail:
        raise ValueError("new macro body validation")
    witness(
        "M2", z.And(ismacro, parentheses, n == 1, z.Not(body)), macro=ismacro, candidates=n, body=body
    )
    from semantic import x, y

    a.require(
        100, "if (argsSize1 == argsSize2)", "if (argsSize1 == MACRO_ATTR_ARGS) { fds[0] } else { fds[1] }"
    )
    ambiguous, chosen = macro_pair(a, True)
    witness(
        "M3",
        z.And(x == 1, y == 3, z.Not(ambiguous), chosen != macro_constants["MACRO_ATTR_ARGS"]),
        first=x,
        second=y,
        attributedArity=chosen,
    )


if __name__ == "__main__":
    bounds()
    order()
    context()
    macros()
