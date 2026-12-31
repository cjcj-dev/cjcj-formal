#!/usr/bin/env python3
"""CHIR capture boxing, exception-edge SSA, constant folding and DCE: Z3 proofs plus a source check.

Exit 1 if a proof fails, a control finds no witness, or a cited line moved. [FIND] and [NOTE] never fail the run."""
import argparse
import json
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True                   # harness.py may import z3 from a sibling suite's .deps

import harness
import cfg_model
import closure_model
import fold_model

HERE = Path(__file__).resolve().parent
SRC = "packages/chir/src/"
CLOSURE, CONST = SRC + "opt/ArenaClosureConversion.cj", SRC + "opt/ArenaConstAnalysis.cj"
CHECKER, SMALL = SRC + "OverflowChecking.cj", SRC + "opt/ArenaSmallOpts.cj"
DOMS, VERIFIER = SRC + "opt/ArenaDominators.cj", SRC + "ChirArenaVerifier.cj"

# case: [(file, line, exact text on that line)]; anchors.json is this table without the line numbers.
CITES = {
    "closure.mutable_box_aliasing": [
        (CLOSURE, 1570, "let captures = rawCaptures.map({ capture => BoxMutableCapture(source, capture) })"),
        (CLOSURE, 1632, "substitutions[capture] = Insert(target, entry, ARENA_INVALID_ID, ExprKind.LOAD, [field], ty: ty)"),
        (CLOSURE, 2204, "Rewrite(body, user, ExprKind.STORE_ELEMENT_REF, [body.Operand(user, 0), box], [0u64])"),
        (CLOSURE, 2207, "ReplaceOperands(body, user, capture, field)")],
    "closure.immutable_snapshot": [
        (CLOSURE, 2169, "if (op != ExprKind.ALLOCATE && op != ExprKind.TRY_ALLOCATE) { return capture }")],
    "closure.box_per_iteration": [
        (CLOSURE, 2194, "let box = Insert(body, block, alloc, ExprKind.ALLOCATE, [], ty: Ref(classTy),")],
    "closure.return_slot_copy": [
        (CLOSURE, 2228, "Insert(body, parent, point, ExprKind.STORE, [current, slot], loc: loc)")],
    "eh.result_not_live_on_exception_edge": [
        (SRC + "translate/TranslatorCall.cj", 332,
         "let term = emit.CreateTryApply(resultTy, callee, callContext, successBlock, errorBlock,"),
        (SRC + "translate/TranslatorCall.cj", 335, "currentBlock = successBlock")],
    "eh.edge_dominance_implies_defined": [
        (DOMS, 47, "if (IsEntry(to) || body.ReadBlock(to).flags != 0) { return false }"),
        (DOMS, 53, "} else if (!Dominates(to, pred)) { return false }"),
        (DOMS, 55, "return edges == 1")],
    "eh.block_split_preserves_dominance": [
        (CLOSURE, 1231, "MoveInlineSuffix(dst, expr, success)"),
        (CLOSURE, 1232, "ArenaOptOperands(dst, expr).concat([dst.ReadBlock(success).value, handler])")],
    "eh.folded_terminator_keeps_dominance": [
        (CONST, 683, "if (fact.IsConstant()) { selected = body.FirstSuccessor(expr) }")],
    "eh.initialized_slot_edge_facts": [
        (CONST, 657, "initializedSlot = slot"), (CONST, 691, "if (initializedSlot != ARENA_INVALID_ID) {")],
    "fold.arithmetic": [
        (CONST, 172, "let checked = strategy != OverflowStrategy.WRAPPING && strategy != OverflowStrategy.SATURATING"),
        (CONST, 177, "if ((kind == ExprKind.DIV || kind == ExprKind.MOD) && y == 0) { return unknown }"),
        (CONST, 207, "if (checked && result.isOverflow) { return unknown }"),
        (CONST, 212, "if (checked && result.isOverflow) { return unknown }"),
        (CHECKER, 196, "let overflow = (y > 0 && x > maxValue - y) || (y < 0 && x < minValue - y)"),
        (CHECKER, 208, "let overflow = (y < 0 && x > maxValue + y) || (y > 0 && x < minValue + y)"),
        (CHECKER, 220, "let overflow = SignedMulOverflows(x, y, minValue, maxValue)"),
        (CHECKER, 264, "let overflow = x > maxValue - y"),
        (CHECKER, 275, "let overflow = x < y"),
        (CHECKER, 286, "let overflow = y != 0u64 && x > maxValue / y")],
    "fold.shifts": [(CONST, 189, "if (y >= width) { return unknown }")],
    "fold.shortcuts": [
        (CONST, 544, "(kind == ExprKind.MOD && rhs.IsConstant() && rhs.value == 1))) { return ArenaConstCell(tag) }")],
    "trap_edge": [
        (CONST, 607, "ArenaStrategy(body, expr) != OverflowStrategy.NA)"),
        (CONST, 684, "else if (scalarOp != kind && KnownIntegerTrap(expr, scalarOp, row)) {"),
        (CONST, 685, "selected = body.FirstSuccessor(expr) + 1")],
    "note.checked_division": [
        (CONST, 606, "return rhs.tag == dst && (rhs.value == 0 || (op != ExprKind.DIV && op != ExprKind.MOD) ||"),
        ("packages/utils/src/Utils.cj", 17, '("checked", OverflowStrategy.CHECKED),'),
        ("packages/codegen/src/OverflowDispatcher.cj", 593, "private func EmitCheckedDivOrMod(ir: IRBuilder2, kind: ExprKind,")],
    "dce.dead_expression_is_unobservable": [
        (SMALL, 852, "if (body.IsDeleted(expr) || body.IsTerminator(expr)) { return false }"),
        (SMALL, 858, "case ExprKind.DIV | ExprKind.MOD | ExprKind.LSHIFT | ExprKind.RSHIFT => false"),
        (SMALL, 861, "strategy == OverflowStrategy.WRAPPING || strategy == OverflowStrategy.SATURATING ||"),
        (SMALL, 869, "!ArenaOptKind(types, body.ReadValue(row.result).typeId, TypeKind.TYPE_RUNE)")],
    "refuted.native_width_on_32bit_targets": [
        (SRC + "opt/ArenaRulesCleanup.cj", 414, "if (!native64 && HasNativeIntegerValue(body)) { return }")],
    "note.verifier_has_no_dominance_check": [
        (VERIFIER, 151, "catch list on an ordinary block"),
        (VERIFIER, 172, "private func VerifyExpr(id: ExprId, block: BlockId, group: GroupId): Unit {")],
}


def anchors():
    rows = []
    for case, cites in CITES.items():
        files = {}
        for file, _, text in cites:
            symbols = files.setdefault(file, [])
            if text not in symbols:
                symbols.append(text)
        rows += [{"case": case, "repo": "cjcj", "file": f, "symbols": s} for f, s in files.items()]
    return {"suite": "llvm_smt/" + HERE.name, "anchors": rows}


def source_check(root):
    good = True
    for case, cites in CITES.items():
        for file, line, text in cites:
            path = root / file
            lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
            if line > len(lines) or text not in lines[line - 1]:
                good = False
                print(f"[FAIL] cite {case}: {file}:{line} lacks {text!r}; now on {[i + 1 for i, s in enumerate(lines) if text in s]}")
    if json.loads((HERE / "anchors.json").read_text(encoding="utf-8")) != anchors():
        good = False
        print("[FAIL] anchors.json differs from CITES; rerun with --write-anchors")
    print(f"[{'PASS' if good else 'FAIL'}] source  {sum(map(len, CITES.values()))} cited lines in {root}")
    return good


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cjcj", type=Path, default=Path("/tmp/wt_cjcj_integrated"))
    parser.add_argument("--write-anchors", action="store_true")
    args = parser.parse_args()
    if args.write_anchors:
        (HERE / "anchors.json").write_text(json.dumps(anchors(), indent=2) + "\n", encoding="utf-8")
    start = time.time()
    for model in (closure_model, cfg_model, fold_model):
        model.run()
    print(f"solver time {time.time() - start:.2f}s")
    good = source_check(args.cjcj)
    print("[FIND] none confirmed")
    verifier = args.cjcj / VERIFIER
    if verifier.is_file() and "dominat" not in verifier.read_text(encoding="utf-8").lower():
        print(f"[NOTE] {VERIFIER}:172 VerifyExpr checks operand ownership and CFG links, not SSA dominance, so a use of a "
              "TRY_* result on its exception edge would pass. No pass is known to create one.")
    print(f"[NOTE] {CONST}:598 KnownIntegerTrap would raise for a CHECKED TRY_DIV of MIN / -1, which codegen lowers without the "
          "machine division. Reachability was not traced; see AUDIT.md.")
    failed = harness.failures
    print(f"== {'ALL PASS' if good and not failed else 'FAILED: ' + ', '.join(failed or ['source check'])}; "
          f"{harness.counts['PROOF']} proofs, {harness.counts['CONTROL']} controls")
    return 0 if good and not failed else 1


if __name__ == "__main__":
    sys.exit(main())
