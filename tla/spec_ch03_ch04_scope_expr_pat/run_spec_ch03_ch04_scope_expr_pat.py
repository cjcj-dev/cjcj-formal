#!/usr/bin/env python3
"""Unified runner for SPEC-DRIVEN bidirectional verification of Cangjie Spec
Chapter 03 (Names, Scope, Variables, Modifiers) & Chapter 04 (Expressions &
Patterns) + Chapter 05 (`mut func`) against the real cjcj compiler.

Usage:
    python3 run_spec_ch03_ch04_scope_expr_pat.py [--cjcj DIR]
    CJCJ_ROOT=/path/to/cjcj python3 run_spec_ch03_ch04_scope_expr_pat.py

Verifies:
  1. Source anchors (`anchors.json`) against `--cjcj` / `CJCJ_ROOT`.
  2. TLA+ model (`SpecScopeExprPat.tla` + `.cfg`) via TLC (when `TLC_HOME`
     is available) including a TLC negative-control run.
  3. Independent Python BFS state-space verifier of `SpecScopeExprPat` in
     `"SOUND"` mode plus all 4 negative-control modes (`NEG_IF_UNION`,
     `NEG_STRUCT_MUT`, `NEG_GUARD_EXHAUST`, `NEG_SHORT_CIRCUIT`).
  4. Bidirectional (Soundness + Completeness) Z3 SMT verification
     (`check_spec_scope_expr_pat_smt.py`, timeout=15000).
  5. Reports every real compiler-vs-spec mismatch as non-blocking
     `[FIND-UNSOUND]` or `[FIND-FP]` with both `cangjie_spec` and `cjcj` file:line.

Exits 0 on full pass (all anchors, TLC, Python BFS, SMT proofs, and negative
controls pass) in < 30s.
"""
import argparse
import collections
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import check_spec_scope_expr_pat_smt as smt_suite  # noqa: E402


def check_anchors(tree: Path):
    data = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    missing = []
    symbol_count = 0
    anchor_count = len(data["anchors"])
    for anchor in data["anchors"]:
        path = tree / anchor["file"]
        text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
        for symbol in anchor["symbols"]:
            symbol_count += 1
            if symbol not in text:
                missing.append(f"{anchor['case']}: {anchor['file']}: {symbol}")
    status = "FAIL" if missing else "PASS"
    print(
        f"[{status}] anchors: {anchor_count} entries, "
        f"{symbol_count - len(missing)}/{symbol_count} symbols verified in {tree}"
    )
    for item in missing:
        print(f"       missing {item}")
    return missing


# =============================================================================
# Independent Python BFS verifier mirroring SpecScopeExprPat.tla
# =============================================================================
MAX_STEPS = 6
DOMAIN_VALS = frozenset(["A", "B"])


def visible_levels(depth, bindings, in_rhs):
    return {l for l in bindings if (l < depth if in_rhs else l <= depth)}


def check_invariants(st):
    (
        scope_depth, active_bindings, resolved_level, _in_rhs, _redef_err,
        var_kind, def_init, may_init, read_uninit_fault, let_reassign_fault,
        _struct_recv_mut, _in_non_mut, struct_mut_fault,
        domain_covered, match_closed, or_has_binding, non_exhaustive_fault,
        _rhs_eval, short_circuit_fault, _in_loop, _crossed_func, jump_fault,
        _ctrl_xfer, _ovf_strat, _step_count,
    ) = st
    if not (resolved_level == -1 or (resolved_level <= scope_depth and resolved_level in active_bindings)):
        return "InvScopeShadowingSound"
    if read_uninit_fault or let_reassign_fault or (def_init and not may_init):
        return "InvDefiniteInitSound"
    if struct_mut_fault:
        return "InvStructMutSound"
    if non_exhaustive_fault or or_has_binding or (match_closed and domain_covered != DOMAIN_VALS):
        return "InvPatternExhaustiveSound"
    if short_circuit_fault:
        return "InvShortCircuitEvalSound"
    if jump_fault:
        return "InvControlTransferNothing"
    if var_kind not in ("let", "var"):
        return "TypeInvariant"
    return None


def bfs_verify(mode):
    init_states = []
    for vk in ("let", "var"):
        for srm in (False, True):
            for inm in (False, True):
                init_states.append((
                    1, frozenset([0, 1]), 1, False, False,
                    vk, False, False, False, False,
                    srm, inm, False,
                    frozenset(), False, False, False,
                    False, False, False, False, False,
                    False, "Throwing", 0,
                ))
    visited = set(init_states)
    queue = collections.deque(init_states)
    while queue:
        st = queue.popleft()
        viol = check_invariants(st)
        if viol is not None:
            return False, viol, len(visited)
        (
            scope_depth, active_bindings, resolved_level, in_rhs, redef_err,
            var_kind, def_init, may_init, read_uninit_fault, let_reassign_fault,
            struct_recv_mut, in_non_mut, struct_mut_fault,
            domain_covered, match_closed, or_has_binding, non_exhaustive_fault,
            rhs_eval, short_circuit_fault, in_loop, crossed_func, jump_fault,
            ctrl_xfer, ovf_strat, step_count,
        ) = st
        if step_count >= MAX_STEPS:
            continue
        nxt_step = step_count + 1
        succs = []

        # 1. EnterScopeAndDeclare
        if scope_depth < 3:
            nd = scope_depth + 1
            rv = visible_levels(nd, active_bindings, True)
            rr = max(rv) if rv else -1
            succs.append((
                nd, active_bindings | {nd}, rr, False, False,
                var_kind, def_init, may_init, read_uninit_fault, let_reassign_fault,
                struct_recv_mut, in_non_mut, struct_mut_fault,
                domain_covered, match_closed, or_has_binding, non_exhaustive_fault,
                rhs_eval, short_circuit_fault, in_loop, crossed_func, jump_fault,
                ctrl_xfer, ovf_strat, nxt_step,
            ))

        # 2. ExitScope
        if scope_depth > 1:
            pd = scope_depth - 1
            rem = active_bindings - {scope_depth}
            vis = visible_levels(pd, rem, False)
            rr = max(vis) if vis else -1
            succs.append((
                pd, rem, rr, False, redef_err,
                var_kind, def_init, may_init, read_uninit_fault, let_reassign_fault,
                struct_recv_mut, in_non_mut, struct_mut_fault,
                domain_covered, match_closed, or_has_binding, non_exhaustive_fault,
                rhs_eval, short_circuit_fault, in_loop, crossed_func, jump_fault,
                ctrl_xfer, ovf_strat, nxt_step,
            ))

        # 3. AssignVar
        if not ctrl_xfer:
            if var_kind == "let" and may_init:
                di, mi = def_init, may_init
            else:
                di, mi = True, True
            succs.append((
                scope_depth, active_bindings, resolved_level, in_rhs, redef_err,
                var_kind, di, mi, read_uninit_fault, False,
                struct_recv_mut, in_non_mut, struct_mut_fault,
                domain_covered, match_closed, or_has_binding, non_exhaustive_fault,
                rhs_eval, short_circuit_fault, in_loop, crossed_func, jump_fault,
                ctrl_xfer, ovf_strat, nxt_step,
            ))

        # 4. IfOneSidedAssign
        if not ctrl_xfer and not may_init:
            if mode == "NEG_IF_UNION":
                di, mi, ruf = True, True, True
            else:
                di, mi, ruf = False, True, False
            succs.append((
                scope_depth, active_bindings, resolved_level, in_rhs, redef_err,
                var_kind, di, mi, ruf, let_reassign_fault,
                struct_recv_mut, in_non_mut, struct_mut_fault,
                domain_covered, match_closed, or_has_binding, non_exhaustive_fault,
                rhs_eval, short_circuit_fault, in_loop, crossed_func, jump_fault,
                ctrl_xfer, ovf_strat, nxt_step,
            ))

        # 5. ReadVar
        if not ctrl_xfer and def_init:
            succs.append((
                scope_depth, active_bindings, resolved_level, in_rhs, redef_err,
                var_kind, def_init, may_init, not def_init, let_reassign_fault,
                struct_recv_mut, in_non_mut, struct_mut_fault,
                domain_covered, match_closed, or_has_binding, non_exhaustive_fault,
                rhs_eval, short_circuit_fault, in_loop, crossed_func, jump_fault,
                ctrl_xfer, ovf_strat, nxt_step,
            ))

        # 6. MutateStructField
        if not ctrl_xfer:
            if mode == "NEG_STRUCT_MUT":
                smf = (not struct_recv_mut) or in_non_mut
                succs.append((
                    scope_depth, active_bindings, resolved_level, in_rhs, redef_err,
                    var_kind, def_init, may_init, read_uninit_fault, let_reassign_fault,
                    struct_recv_mut, in_non_mut, smf,
                    domain_covered, match_closed, or_has_binding, non_exhaustive_fault,
                    rhs_eval, short_circuit_fault, in_loop, crossed_func, jump_fault,
                    ctrl_xfer, ovf_strat, nxt_step,
                ))
            elif struct_recv_mut and not in_non_mut:
                succs.append((
                    scope_depth, active_bindings, resolved_level, in_rhs, redef_err,
                    var_kind, def_init, may_init, read_uninit_fault, let_reassign_fault,
                    struct_recv_mut, in_non_mut, False,
                    domain_covered, match_closed, or_has_binding, non_exhaustive_fault,
                    rhs_eval, short_circuit_fault, in_loop, crossed_func, jump_fault,
                    ctrl_xfer, ovf_strat, nxt_step,
                ))

        # 7. MatchCaseArm
        if not match_closed:
            for v in ("A", "B"):
                for guarded in (False, True):
                    if guarded:
                        if mode == "NEG_GUARD_EXHAUST":
                            dc, nef = domain_covered | {v}, True
                        else:
                            dc, nef = domain_covered, False
                    else:
                        dc, nef = domain_covered | {v}, False
                    succs.append((
                        scope_depth, active_bindings, resolved_level, in_rhs, redef_err,
                        var_kind, def_init, may_init, read_uninit_fault, let_reassign_fault,
                        struct_recv_mut, in_non_mut, struct_mut_fault,
                        dc, match_closed, or_has_binding, nef,
                        rhs_eval, short_circuit_fault, in_loop, crossed_func, jump_fault,
                        ctrl_xfer, ovf_strat, nxt_step,
                    ))

        # 8. FinalizeMatch
        if not match_closed and domain_covered == DOMAIN_VALS:
            succs.append((
                scope_depth, active_bindings, resolved_level, in_rhs, redef_err,
                var_kind, def_init, may_init, read_uninit_fault, let_reassign_fault,
                struct_recv_mut, in_non_mut, struct_mut_fault,
                domain_covered, True, or_has_binding, non_exhaustive_fault,
                rhs_eval, short_circuit_fault, in_loop, crossed_func, jump_fault,
                ctrl_xfer, ovf_strat, nxt_step,
            ))

        # 9. EvalShortCircuit
        if not ctrl_xfer:
            if mode == "NEG_SHORT_CIRCUIT":
                re_v, scf = True, True
            else:
                re_v, scf = False, False
            succs.append((
                scope_depth, active_bindings, resolved_level, in_rhs, redef_err,
                var_kind, def_init, may_init, read_uninit_fault, let_reassign_fault,
                struct_recv_mut, in_non_mut, struct_mut_fault,
                domain_covered, match_closed, or_has_binding, non_exhaustive_fault,
                re_v, scf, in_loop, crossed_func, jump_fault,
                ctrl_xfer, ovf_strat, nxt_step,
            ))

        # 10. Loop & Jump
        if not in_loop:
            succs.append((
                scope_depth, active_bindings, resolved_level, in_rhs, redef_err,
                var_kind, def_init, may_init, read_uninit_fault, let_reassign_fault,
                struct_recv_mut, in_non_mut, struct_mut_fault,
                domain_covered, match_closed, or_has_binding, non_exhaustive_fault,
                rhs_eval, short_circuit_fault, True, False, jump_fault,
                ctrl_xfer, ovf_strat, nxt_step,
            ))
        if in_loop and not crossed_func:
            succs.append((
                scope_depth, active_bindings, resolved_level, in_rhs, redef_err,
                var_kind, def_init, may_init, read_uninit_fault, let_reassign_fault,
                struct_recv_mut, in_non_mut, struct_mut_fault,
                domain_covered, match_closed, or_has_binding, non_exhaustive_fault,
                rhs_eval, short_circuit_fault, True, True, jump_fault,
                ctrl_xfer, ovf_strat, nxt_step,
            ))
            succs.append((
                scope_depth, active_bindings, resolved_level, in_rhs, redef_err,
                var_kind, def_init, may_init, read_uninit_fault, let_reassign_fault,
                struct_recv_mut, in_non_mut, struct_mut_fault,
                domain_covered, match_closed, or_has_binding, non_exhaustive_fault,
                rhs_eval, short_circuit_fault, True, False, False,
                True, ovf_strat, nxt_step,
            ))

        # 11. SetOverflowAttr
        for s in ("Throwing", "Wrapping", "Saturating"):
            if s != ovf_strat:
                succs.append((
                    scope_depth, active_bindings, resolved_level, in_rhs, redef_err,
                    var_kind, def_init, may_init, read_uninit_fault, let_reassign_fault,
                    struct_recv_mut, in_non_mut, struct_mut_fault,
                    domain_covered, match_closed, or_has_binding, non_exhaustive_fault,
                    rhs_eval, short_circuit_fault, in_loop, crossed_func, jump_fault,
                    ctrl_xfer, s, nxt_step,
                ))

        for ns in succs:
            if ns not in visited:
                visited.add(ns)
                queue.append(ns)
    return True, None, len(visited)


def run_python_bfs():
    errs = []
    ok, viol, nstates = bfs_verify("SOUND")
    if ok:
        print(f"[PASS]  Python BFS SOUND: {nstates} distinct states explored, all 6 invariants hold")
    else:
        errs.append(f"Python BFS SOUND violated {viol}")
        print(f"[FAIL]  Python BFS SOUND violated {viol}")

    neg_cases = [
        ("NEG_IF_UNION", "InvDefiniteInitSound"),
        ("NEG_STRUCT_MUT", "InvStructMutSound"),
        ("NEG_GUARD_EXHAUST", "InvPatternExhaustiveSound"),
        ("NEG_SHORT_CIRCUIT", "InvShortCircuitEvalSound"),
    ]
    for mode, expected_inv in neg_cases:
        ok_n, viol_n, n_n = bfs_verify(mode)
        if not ok_n and viol_n == expected_inv:
            print(f"[CTRL]  Python BFS {mode}: caught expected violation {viol_n} ({n_n} states)")
        else:
            errs.append(f"Python BFS {mode}: expected violation {expected_inv}, got ok={ok_n}, viol={viol_n}")
            print(f"[FAIL]  Python BFS {mode}: expected {expected_inv}, got ok={ok_n}, viol={viol_n}")
    return errs


def run_tlc():
    tlc_jar = Path((os.getenv("TLC_JAR") or os.getenv("TLA2TOOLS_JAR") or "tla2tools.jar"))
    java_bin = Path((os.getenv("JAVA") or shutil.which("java") or "java"))
    if not java_bin.is_file():
        found = shutil.which("java")
        java_bin = Path(found) if found else None
    if not tlc_jar.is_file() or java_bin is None:
        print("[SKIP]  TLC unavailable (TLA2TOOLS_JAR or java missing); covered by Python BFS")
        return []

    errs = []
    with tempfile.TemporaryDirectory(prefix="tlc_ch03_ch04_") as tmpdir:
        # 1. Sound run
        cmd_sound = [
            str(java_bin), "-XX:+UseParallelGC", "-Xmx512m",
            "-cp", str(tlc_jar), "tlc2.TLC",
            "-workers", "2", "-cleanup",
            "-metadir", tmpdir,
            "-config", str(HERE / "SpecScopeExprPat.cfg"),
            str(HERE / "SpecScopeExprPat.tla"),
        ]
        res = subprocess.run(cmd_sound, cwd=str(HERE), capture_output=True, text=True, timeout=120)
        combined = res.stdout + "\n" + res.stderr
        if res.returncode == 0 and "Model checking completed. No error has been found." in combined:
            distinct_line = [ln.strip() for ln in combined.splitlines() if "distinct states found" in ln]
            detail = distinct_line[-1] if distinct_line else "no errors"
            print(f"[PASS]  TLC SpecScopeExprPat.tla (SOUND): {detail}")
        else:
            errs.append(f"TLC SOUND failed (rc={res.returncode})")
            print(f"[FAIL]  TLC SOUND failed (rc={res.returncode})")
            print(combined[-1200:])

        # 2. Negative control run (copy spec into tmpdir so TLC leaves zero _TTrace_ files behind)
        shutil.copy2(HERE / "SpecScopeExprPat.tla", Path(tmpdir) / "SpecScopeExprPat.tla")
        shutil.copy2(HERE / "SpecScopeExprPatNegControl.cfg", Path(tmpdir) / "SpecScopeExprPatNegControl.cfg")
        cmd_neg = [
            str(java_bin), "-XX:+UseParallelGC", "-Xmx512m",
            "-cp", str(tlc_jar), "tlc2.TLC",
            "-workers", "2", "-cleanup",
            "-metadir", tmpdir,
            "-config", str(Path(tmpdir) / "SpecScopeExprPatNegControl.cfg"),
            str(Path(tmpdir) / "SpecScopeExprPat.tla"),
        ]
        res_n = subprocess.run(cmd_neg, cwd=tmpdir, capture_output=True, text=True, timeout=120)
        combined_n = res_n.stdout + "\n" + res_n.stderr
        if res_n.returncode != 0 and "Invariant AllSafety is violated" in combined_n:
            print("[CTRL]  TLC SpecScopeExprPatNegControl.cfg (NEG_GUARD_EXHAUST): caught expected invariant violation")
        else:
            errs.append(f"TLC negative control did not report expected violation (rc={res_n.returncode})")
            print(f"[FAIL]  TLC negative control unexpected result (rc={res_n.returncode})")
            print(combined_n[-800:])
    return errs


def main():
    default_root = os.environ.get("CJCJ_ROOT", "repos/cjcj")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cjcj", "--cjcj-root", dest="cjcj_root", type=Path, default=Path(default_root),
        help="cjcj compiler checkout (default: $CJCJ_ROOT or repos/cjcj)",
    )
    args = parser.parse_args()
    t0 = time.time()

    missing_anchors = check_anchors(args.cjcj_root)
    bfs_errs = run_python_bfs()
    tlc_errs = run_tlc()
    smt_suite.run()

    failed = len(missing_anchors) + len(bfs_errs) + len(tlc_errs) + len(smt_suite.failures)
    c = smt_suite.counts
    elapsed = time.time() - t0
    print(
        f"{'FAIL' if failed else 'OK'}: "
        f"{c['PROOF']} SMT proofs, {c['CONTROL']} SMT controls, "
        f"{c['FIND-UNSOUND']} FIND-UNSOUND, {c['FIND-FP']} FIND-FP, "
        f"{failed} failures, {elapsed:.2f}s"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
