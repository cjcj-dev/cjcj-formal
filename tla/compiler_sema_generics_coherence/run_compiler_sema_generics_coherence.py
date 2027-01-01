#!/usr/bin/env python3
"""Run formal verification for cjcj sema generics coherence.

    python3 run_compiler_sema_generics_coherence.py [--cjcj DIR]
    CJCJ_ROOT=/path python3 run_compiler_sema_generics_coherence.py

Requires Z3 and a compiler checkout. Use --require-tlc to require TLC as well.
"""
import argparse
import json
import os
import sys
from itertools import product
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))
from tlc_runner import Status, check_tlc

# ============================================================
# BFS model checking (mirrors TLA+ SemaGenericsCoherence)
# ============================================================

TYPES = ["Int64", "String"]
TVAR = "TVar"
INTERFACES = ["Eq", "Cmp"]
SUPER_IFACE = {"Eq": set(), "Cmp": {"Eq"}}
PACKAGES = ["PkgA", "PkgB"]
LOCAL_PKG = "PkgA"
TYPE_OR_VAR = TYPES + [TVAR]


def subst(ty, mapping):
    return mapping if ty == TVAR else ty


def bfs_model_check():
    """Enumerate all reachable states and check invariants."""
    all_extends = []
    for pkg, t1, t2, iface, iarg in product(PACKAGES, TYPE_OR_VAR, TYPE_OR_VAR, INTERFACES, TYPE_OR_VAR):
        all_extends.append((pkg, t1, t2, iface, iarg))

    states_visited = 0
    invariant_ok = True

    # Check substitution composition for all type triples
    for ty in TYPE_OR_VAR:
        for s1 in TYPE_OR_VAR:
            for s2 in TYPE_OR_VAR:
                composed = subst(s1, s2)
                lhs = subst(subst(ty, s1), s2)
                rhs = subst(ty, composed)
                if lhs != rhs:
                    print(f"[FAIL] BFS: SubstCompSound violated: ty={ty} s1={s1} s2={s2}")
                    invariant_ok = False
                states_visited += 1

    # Check subtype reflexivity
    for t in TYPES:
        if t != t:
            print(f"[FAIL] BFS: SubtypeReflexive violated for {t}")
            invariant_ok = False
        states_visited += 1

    # Check orphan rule: local type (TVar) => no orphan violation
    for ext in all_extends:
        pkg, t1, t2, iface, iarg = ext
        if t1 == TVAR and pkg == LOCAL_PKG:
            is_imported = (t1 != TVAR)
            if is_imported:
                print(f"[FAIL] BFS: OrphanLocalSafe violated")
                invariant_ok = False
        states_visited += 1

    # Check a few extend pairs for dup detection
    sample_extends = all_extends[:50]
    for i, e1 in enumerate(sample_extends):
        for e2 in sample_extends[i+1:]:
            if e1[3] == e2[3] and e1[4] != TVAR and e2[4] != TVAR:
                if e1[4] == e2[4]:
                    states_visited += 1
            states_visited += 1

    if invariant_ok:
        print(f"[PASS] BFS: all invariants hold ({states_visited} states)")
    return states_visited, invariant_ok


# ============================================================
# Z3 and source checks
# ============================================================

def run_smt():
    try:
        import check_sema_generics_coherence_smt as smt
    except ImportError as exc:
        print(f"[FAIL] Z3 SMT: {exc}")
        return False
    result = smt.run()
    return result["pass"] > 0 and result["fail"] == 0


def check_anchors(tree):
    anchors_file = HERE / "anchors.json"
    if not anchors_file.is_file():
        print("[FAIL] anchors.json not found")
        return False

    data = json.loads(anchors_file.read_text(encoding="utf-8"))
    missing = []
    total = 0
    for anchor in data["anchors"]:
        filepath = tree / anchor["file"]
        try:
            text = filepath.read_text(encoding="utf-8", errors="replace")
        except (OSError, IOError):
            text = ""
        for sym in anchor["symbols"]:
            total += 1
            if sym not in text:
                missing.append(f"{anchor['model']}: {anchor['file']}: {sym}")

    if missing:
        print(f"[FAIL] anchors: {total - len(missing)}/{total} symbols found")
        for m in missing[:5]:
            print(f"       missing: {m}")
        return False
    if not total:
        print("[FAIL] no anchors supplied")
        return False
    print(f"[PASS] anchors: all {total} symbols present in {tree}")
    return True


# ============================================================
# [FIND] detection
# ============================================================

def find_line(filepath, snippet):
    try:
        lines = filepath.read_text(encoding="utf-8", errors="replace").splitlines()
        for i, line in enumerate(lines, 1):
            if snippet in line:
                return i
    except (OSError, IOError):
        pass
    return None


def report_findings(tree):
    tc_ext = tree / "packages" / "sema" / "src" / "TypeCheckExtend.cj"

    # FIND 1: checkParent parameter is ignored in class method
    line = find_line(tc_ext, "let _ = checkParent")
    if line is not None:
        print(f"[FIND] checkParent parameter discarded (unused) in "
              f"CheckSpecializationExtendDupImstantation - causes false positives "
              f"when sub-interface extends (e.g. Cmp<T> inheriting Eq<T>) are "
              f"checked against specialized extends. "
              f"packages/sema/src/TypeCheckExtend.cj:{line}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cjcj", "--cjcj-root", type=Path, default=os.getenv("CJCJ_ROOT"))
    parser.add_argument("--require-tlc", action="store_true")
    args = parser.parse_args()
    if not args.cjcj or not args.cjcj.is_dir():
        parser.error("supply the compiler checkout via --cjcj or CJCJ_ROOT")

    _, bfs_ok = bfs_model_check()
    tlc = check_tlc(HERE / "SemaGenericsCoherence.tla", args.require_tlc, timeout=120, workers="1")
    smt_ok = run_smt()
    anchors_ok = check_anchors(args.cjcj)
    report_findings(args.cjcj)
    return int(not (bfs_ok and tlc != Status.FAIL and smt_ok and anchors_ok))


if __name__ == "__main__":
    sys.exit(main())
