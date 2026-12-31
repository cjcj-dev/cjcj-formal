#!/usr/bin/env python3
"""SAT probes on original code only. No negative controls, no evidence counts."""

import sys

sys.dont_write_bytecode = True
import json
from z3 import Solver, Bool, Bools, BitVec, BitVecs, And, Or, Not, If, sat
from paired_smt import check_z3
from source import HOME, fingerprints, effect, describe, path, lookup
from run import lower
from semantics import src, extract, FLOW, FOR


def pc(k, line, *values):
    _, tree, _ = effect(k, line)
    names = describe(tree)[1]
    if len(names) != len(values):
        raise ValueError((k, line, names))
    return lower(tree, dict(zip(names, values)), None)


def witness(k, n, violation, *observed):
    s = Solver()
    s.set(timeout=5000)
    s.add(violation)
    if check_z3(s) != sat:
        raise ValueError((k, n, s.sexpr()))
    m = s.model()
    q = lookup(k, n)[0]["qualified"]

    def render(x):
        v = m.eval(x, model_completion=True)
        return v.as_signed_long() if hasattr(v, "as_signed_long") and v.size() == 64 else v

    print(f"{path(k)}:{n} {q} SAT", *(f"{x}={render(x)}" for x in observed))


def probes():
    records = json.loads((HOME / "anchors.json").read_text())["anchors"]
    if fingerprints(records) != json.loads((HOME / "source_pins.json").read_text()):
        raise ValueError("unreviewed source")

    k = "tLoopExprs"
    bot, generic, ph, manager, decl, typed = Bools("bottom generic placeholder manager found typed")
    available = And(manager, decl)
    witness(
        k,
        47,
        And(pc(k, 47, bot, generic, ph), manager, Not(available)),
        bot,
        generic,
        ph,
        manager,
        decl,
    )
    witness(
        k,
        56,
        And(pc(k, 56, bot, generic, ph, available), Not(generic), Not(typed)),
        bot,
        generic,
        manager,
        decl,
        typed,
    )
    present, valid = Bools("present valid")
    witness("tIfExpr", 65, And(pc("tIfExpr", 65, True, And(present, valid)), Not(present)), present)
    k = "tThrowExpr"
    inner, typed, bad = Bools("inner typed invalid")
    s = src(k, 79)
    stored, returned = extract(
        s,
        r"let nothingTy = TypeManager.Get(\w+)Ty\(\) te.SetTy\(nothingTy\).*?return TypeManager.Get(\w+)Ty",
    )
    witness(k, 79, And(pc(k, 79, inner, typed, bad), stored != returned), inner, typed, bad)
    k = "sTypeCheckMatchExpr"
    second, first, checker = Bools("second_ok first_ok checker")
    fails = pc(k, 209, True, True, checker, second)
    ignores = "let _ = ChkMatchCaseActions(typeManager, firstTy, secondCase" in src(k, 380)
    witness(
        k,
        380,
        And(pc(k, 380, True, True, True, True, first), fails, ignores),
        first,
        checker,
        second,
    )
    k = "aStrInterpolationExpr"
    part, direct = Bools("interpolation direct")
    size = BitVec("builder_conversions", 64)
    moved = Or(pc(k, 240, part, direct), pc(k, 259, part, direct))
    published = pc(k, 378, False, True, True, True, True, True, size == 1)
    witness(k, 378, And(moved, direct, Not(published), size == 0), part, direct, size)
    has_block = Bool("block_present")
    witness(
        "tLitConstExpr", 215, And(pc("tLitConstExpr", 215, part), Not(has_block)), part, has_block
    )
    k = FOR
    compatible, expected, typed = Bools("compatible expected typed")
    accepted = Or(
        pc(k, 259, True, False, compatible, expected, typed, True),
        pc(k, 263, True, False, compatible, expected),
    )
    fallback = "Some(targets[0])" in src(k, 268).split("return funcDecl")[-1]
    witness(k, 268, And(fallback, expected, typed, Not(accepted)), compatible, expected, typed)
    elem = Bool("element_call")
    witness(k, 937, And(pc(k, 937, True, True), Not(pc(k, 284, True, True, elem))), elem)
    normal = Bool("normal_body")
    block_ty, case_ty = extract(
        src(k, 836), r"CreateBlock\(someNodes, (\w+)\(\)\).*caseSome.SetTy\((\w+)"
    )
    witness(
        k,
        836,
        And(
            pc(k, 836, True, True, True, True, True, True),
            normal,
            block_ty == "NothingTy",
            case_ty == "NothingTy",
        ),
        normal,
    )
    k = "lLegalityOfUsage"
    x, y, locals_ = BitVecs("first second parentLocals", 2)
    stops = extract(src(k, 233), r"CAPTURE return VisitAction.(\w+)") == "STOP_NOW"
    actual = If(And(stops, x != 0), x, x | y)
    witness(
        k, 233, And(x == 1, y == 2, actual & ~locals_ == 0, (x | y) & ~locals_ != 0), x, y, locals_
    )
    k = FLOW
    argc = BitVec("argc", 64)
    decrement = extract(src(k, 1793), r"count(\+\+|--)")
    idx = argc + (-1 if decrement == "--" else 1)
    ordinary = Bool("ordinary")
    index = BitVec("index", 64)
    witness(
        k, 1793, And(pc(k, 1793, ordinary), argc >= 0, idx < 0, index == idx), ordinary, argc, index
    )
    count = BitVec("definite_size", 64)
    i = BitVec("index", 64)
    cmp = extract(src(k, 36), r"return index (\S+) definite.size")
    witness(k, 37, And(count == 0, i == -1, i < count, cmp == "<"), i, count)
    ret, final, initial = Bools("default_return final_init entry_init")
    saved = src(k, 1714)
    leaked = And(
        ret,
        "RestoreFlow(entry)" in saved,
        "TakeFlowExits" not in saved,
        "flowExits" not in saved,
        "for (exit in flowExits)" in src(k, 919),
    )
    completion = If(leaked, And(final, initial), final)
    witness(k, 1717, And(final, Not(completion)), ret, final, initial)
    target, base = Bools("member_init base_init")
    seen = Or(pc(k, 428, True, target), pc(k, 428, True, base))
    tree = effect(k, 1590, 1583)[1]
    hit = lower(tree, dict(zip(describe(tree)[1], [True, seen, False, False])), None)
    witness(k, 1590, And(Not(target), Not(hit)), target, base)
    sparse = Bool("missing_slot")
    witness(k, 1786, And(argc == 1, sparse, "values[i].getOrThrow()" in src(k, 1786)), argc, sparse)
    k = "aUtils"
    arg = Bool("argument_created")
    disabled = pc(k, 228, False, *([True] * 8))
    commit = pc(k, 277, False, *([True] * 10), arg)
    witness(k, 228, And(disabled, Not(commit)), arg)
    k = "tClosureCapture"
    global_, outer, local, marked = Bools("global outer local marked")
    fallback = pc(k, 74, False, local, True, True, True)
    updated = pc(k, 78, False, local, True, True, global_, marked, Not(outer))
    witness(
        k,
        74,
        And(
            local == And(Not(global_), Not(outer)),
            Not(global_),
            Not(marked),
            fallback,
            Not(updated),
        ),
        global_,
        outer,
        local,
        marked,
    )


if __name__ == "__main__":
    probes()
