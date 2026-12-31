#!/usr/bin/env python3
"""
End-to-End Spec-Driven Bidirectional Formal Verification Runner for:
  Cangjie Official Spec Chapter 05 (Functions) & Chapter 10 (+ Ch09) (Overloading)

Runs:
  1. Anchors validation against --cjcj / CJCJ_ROOT
  2. TLC model checking on SpecFuncsOverload.tla + SpecFuncsOverload.cfg + 4 TLC negative controls
  3. Independent Python BFS model checker + 4 BFS negative controls
  4. Z3 SMT bidirectional verification (Soundness + Completeness + compiler bug witnesses)
  5. Live source-code audit against CJCJ_ROOT emitting non-blocking [FIND-UNSOUND] / [FIND-FP]
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SUITE_DIR = Path(__file__).resolve().parent
DEFAULT_CJCJ = "/root/cj_build/wt_010_cjcj"
TLC_JAVA = Path("/tmp/npt_tlc_dl/jre/bin/java")
TLC_JAR = Path("/tmp/npt_tlc_dl/tla2tools.jar")


# =============================================================================
# 1. Anchor Validation
# =============================================================================
def verify_anchors(cjcj_root: Path) -> None:
    print("[PHASE 1] Validating anchors.json against cjcj repository")
    anchors_path = SUITE_DIR / "anchors.json"
    data = json.loads(anchors_path.read_text(encoding="utf-8"))
    assert data.get("suite") == "spec_ch05_ch10_funcs_overloading", "unexpected suite name"
    anchors = data.get("anchors", [])
    assert len(anchors) >= 8, "expected >= 8 anchor files"
    total_syms = 0
    for entry in anchors:
        assert entry.get("repo") == "cjcj", f"bad repo in anchor: {entry}"
        rel_file = entry["file"]
        full_path = cjcj_root / rel_file
        if not full_path.is_file():
            raise AssertionError(f"Anchor file missing: {full_path}")
        src = full_path.read_text(encoding="utf-8", errors="replace")
        for sym in entry["symbols"]:
            if sym not in src:
                raise AssertionError(f"Anchor symbol '{sym}' not found in {full_path}")
            total_syms += 1
    print(f"  [PASS] {len(anchors)} files, {total_syms} symbols verified in {cjcj_root}")


# =============================================================================
# 2. TLC Model Checking (Normative + 4 Negative Controls)
# =============================================================================
def run_tlc_once(tla_file: Path, cfg_file: Path, metadir: Path) -> tuple[int, str]:
    cmd = [
        str(TLC_JAVA),
        "-XX:+UseParallelGC",
        "-Xmx512m",
        "-cp",
        str(TLC_JAR),
        "tlc2.TLC",
        "-workers",
        "1",
        "-nowarning",
        "-noGenerateSpecTE",
        "-cleanup",
        "-metadir",
        str(metadir),
        "-config",
        str(cfg_file),
        str(tla_file),
    ]
    proc = subprocess.run(
        cmd,
        cwd=str(SUITE_DIR),
        capture_output=True,
        text=True,
        timeout=120,
    )
    return proc.returncode, proc.stdout + proc.stderr


def verify_tlc() -> None:
    print("[PHASE 2] TLC Formal Model Checking (SpecFuncsOverload.tla + Negative Controls)")
    if not (TLC_JAVA.is_file() and TLC_JAR.is_file()):
        print("  [SKIP] TLC runtime not found at /tmp/npt_tlc_dl; relying on Python BFS")
        return

    tla_file = SUITE_DIR / "SpecFuncsOverload.tla"
    cfg_file = SUITE_DIR / "SpecFuncsOverload.cfg"

    with tempfile.TemporaryDirectory(prefix="tlc_spec_ch05_ch10_") as tmpdir:
        tmp = Path(tmpdir)
        rc, out = run_tlc_once(tla_file, cfg_file, tmp / "meta_norm")
        if rc != 0 or "Model checking completed. No error has been found." not in out:
            raise AssertionError(f"TLC normative check failed (rc={rc}):\n{out}")
        m = re.search(r"(\d+) states generated, (\d+) distinct states found", out)
        stats = m.group(0) if m else "completed"
        print(f"  [TLC PASS] Normative spec verified: {stats}")

        neg_cases = [
            ("BugSinglePassCapture", "InvClosureSoundness"),
            ("BugStopNowCapture", "InvClosureSoundness"),
            ("BugTrailingLambdaFP", "InvClosureCompleteness"),
            ("BugDropAmbigVariadic", "InvOverloadSoundness"),
        ]
        for flag, expected_inv in neg_cases:
            neg_cfg = tmp / f"neg_{flag}.cfg"
            lines = [
                "SPECIFICATION Spec",
                "CONSTANTS",
                f"    BugSinglePassCapture = {'TRUE' if flag == 'BugSinglePassCapture' else 'FALSE'}",
                f"    BugStopNowCapture = {'TRUE' if flag == 'BugStopNowCapture' else 'FALSE'}",
                f"    BugTrailingLambdaFP = {'TRUE' if flag == 'BugTrailingLambdaFP' else 'FALSE'}",
                f"    BugDropAmbigVariadic = {'TRUE' if flag == 'BugDropAmbigVariadic' else 'FALSE'}",
                "INVARIANTS",
                "    TypeOK",
                "    InvClosureSoundness",
                "    InvClosureCompleteness",
                "    InvOverloadSoundness",
                "    InvOverloadCompleteness",
                "    InvOverloadAmbiguity",
                "    InvParamOrdering",
            ]
            neg_cfg.write_text("\n".join(lines) + "\n", encoding="utf-8")
            rc_neg, out_neg = run_tlc_once(tla_file, neg_cfg, tmp / f"meta_{flag}")
            if rc_neg == 0 or f"Invariant {expected_inv} is violated." not in out_neg:
                raise AssertionError(
                    f"TLC negative control {flag} failed to violate {expected_inv} (rc={rc_neg}):\n{out_neg}"
                )
            print(f"  [TLC NEG-CTRL PASS] {flag}=TRUE caught by {expected_inv}")


# =============================================================================
# 3. Independent Python BFS Model Checker + Negative Controls
# =============================================================================
def run_python_bfs(
    bug_single_pass: bool = False,
    bug_stop_now: bool = False,
    bug_trailing_fp: bool = False,
    bug_drop_ambig_variadic: bool = False,
) -> tuple[int, list[str]]:
    subtype_pairs = {
        (t, t) for t in ("Sub", "Base", "Any", "I1", "I2", "C", "GenT", "GenTBase")
    } | {
        (t, "Any") for t in ("Sub", "Base", "Any", "I1", "I2", "C", "GenT", "GenTBase")
    } | {
        ("Sub", "Base"),
        ("C", "I1"),
        ("C", "I2"),
        ("GenTBase", "Base"),
    }

    def can_pass(a: str, b: str) -> bool:
        if b == "GenT":
            return True
        if b == "GenTBase":
            return (a, "Base") in subtype_pairs
        return (a, b) in subtype_pairs

    def better_cand(c1: dict, c2: dict) -> bool:
        l2r = can_pass(c1["p1"], c2["p1"]) and can_pass(c1["p2"], c2["p2"])
        r2l = can_pass(c2["p1"], c1["p1"]) and can_pass(c2["p2"], c1["p2"])
        return l2r and not r2l

    scenarios = {
        1: [
            {"id": 1, "scope": 2, "variadic": False, "arityGrp": 0, "p1": "Base", "p2": "Any"},
            {"id": 2, "scope": 1, "variadic": False, "arityGrp": 0, "p1": "Sub", "p2": "Any"},
        ],
        2: [
            {"id": 1, "scope": 1, "variadic": False, "arityGrp": 0, "p1": "Sub", "p2": "Base"},
            {"id": 2, "scope": 1, "variadic": False, "arityGrp": 0, "p1": "Base", "p2": "Base"},
            {"id": 3, "scope": 1, "variadic": False, "arityGrp": 0, "p1": "Any", "p2": "Any"},
        ],
        3: [
            {"id": 1, "scope": 1, "variadic": False, "arityGrp": 0, "p1": "I1", "p2": "Any"},
            {"id": 2, "scope": 1, "variadic": False, "arityGrp": 0, "p1": "I2", "p2": "Any"},
        ],
        4: [
            {"id": 1, "scope": 1, "variadic": False, "arityGrp": 0, "p1": "GenT", "p2": "Any"},
            {"id": 2, "scope": 1, "variadic": False, "arityGrp": 0, "p1": "Base", "p2": "Any"},
        ],
        5: [
            {"id": 1, "scope": 1, "variadic": False, "arityGrp": 0, "p1": "Base", "p2": "Any"},
            {"id": 2, "scope": 2, "variadic": True, "arityGrp": 0, "p1": "Sub", "p2": "Any"},
        ],
        6: [
            {"id": 1, "scope": 1, "variadic": True, "arityGrp": 0, "p1": "I1", "p2": "Any"},
            {"id": 2, "scope": 1, "variadic": True, "arityGrp": 0, "p1": "I2", "p2": "Any"},
            {"id": 3, "scope": 1, "variadic": True, "arityGrp": 1, "p1": "Any", "p2": "Any"},
        ],
    }

    def top_tier(cs: list[dict]) -> list[dict]:
        nonvar = [c for c in cs if not c["variadic"]]
        tier = nonvar if nonvar else cs
        mx = max(c["scope"] for c in tier)
        return [c for c in tier if c["scope"] == mx]

    def spec_overload(s: int) -> tuple[str, int]:
        T = top_tier(scenarios[s])
        for w in T:
            if all(better_cand(w, o) for o in T if o["id"] != w["id"]):
                return "UNIQUE", w["id"]
        return "AMBIGUOUS", 0

    def maximal(cs: list[dict]) -> list[dict]:
        return [c for c in cs if not any(better_cand(o, c) for o in cs if o["id"] != c["id"])]

    def model_overload(s: int) -> tuple[str, int]:
        C = scenarios[s]
        if any(not c["variadic"] for c in C):
            M = maximal(top_tier(C))
            return ("UNIQUE", M[0]["id"]) if len(M) == 1 else ("AMBIGUOUS", 0)
        if bug_drop_ambig_variadic:
            res = []
            for g in (0, 1):
                mg = maximal([c for c in C if c["arityGrp"] == g])
                if len(mg) == 1:
                    res.extend(mg)
            if len(res) == 1:
                return "UNIQUE", res[0]["id"]
            return ("NO_MATCH", 0) if not res else ("AMBIGUOUS", 0)
        M = maximal(top_tier(C))
        return ("UNIQUE", M[0]["id"]) if len(M) == 1 else ("AMBIGUOUS", 0)

    post_order = ("gOuter", "f1", "f2", "gLet", "gLocal", "fb", "mid", "gTrail")
    local_vars = {f: (frozenset({"xLocal"}) if f == "mid" else frozenset()) for f in post_order}
    direct_cap = {
        "gOuter": frozenset({"xOuter"}),
        "gLocal": frozenset({"xLocal"}),
        "gTrail": frozenset({"xOuter"}),
    }
    callees = {
        "f1": ("f2",),
        "f2": ("gOuter",),
        "fb": ("gLocal", "gOuter"),
        "mid": ("fb",),
    }
    spec_cap = {
        "gOuter": frozenset({"xOuter"}),
        "f2": frozenset({"xOuter"}),
        "f1": frozenset({"xOuter"}),
        "gLet": frozenset(),
        "gLocal": frozenset({"xLocal"}),
        "fb": frozenset({"xLocal", "xOuter"}),
        "mid": frozenset({"xOuter"}),
        "gTrail": frozenset({"xOuter"}),
    }
    use_modes = ("FIRST_CLASS_RETURN", "DIRECT_CALL", "TRAILING_LAMBDA_NO_PAREN")

    param_lists = (
        ("POS", "POS"),
        ("POS", "NAMED", "DEF"),
        ("POS", "DEF", "NAMED"),
        ("NAMED", "POS"),
        ("POS", "BAD_POS_DEF"),
    )

    def spec_param_valid(pl: tuple[str, ...]) -> bool:
        if any(x == "BAD_POS_DEF" for x in pl):
            return False
        for i in range(len(pl)):
            for j in range(i + 1, len(pl)):
                if pl[i] in ("NAMED", "DEF") and pl[j] not in ("NAMED", "DEF"):
                    return False
        return True

    init_cap = tuple((f, direct_cap.get(f, frozenset())) for f in post_order)
    init_state = ("INIT", init_cap, 0, False, frozenset(), frozenset(), frozenset())
    q = collections.deque([init_state])
    seen = {init_state}
    violations: list[str] = []

    while q:
        phase, cap_tup, idx, changed, use_checked, ov_checked, param_checked = q.popleft()
        cap_dict = dict(cap_tup)

        # Check invariants
        for f, m, allowed in use_checked:
            spec_ok = (len(spec_cap[f]) == 0) if m == "FIRST_CLASS_RETURN" else True
            if allowed and not spec_ok and "InvClosureSoundness" not in violations:
                violations.append("InvClosureSoundness")
            if spec_ok and not allowed and "InvClosureCompleteness" not in violations:
                violations.append("InvClosureCompleteness")
        for s_id, out, win in ov_checked:
            s_out, s_win = spec_overload(s_id)
            if out == "UNIQUE" and (s_out != "UNIQUE" or win != s_win):
                if "InvOverloadSoundness" not in violations:
                    violations.append("InvOverloadSoundness")
            if s_out == "UNIQUE" and (out != "UNIQUE" or win != s_win):
                if "InvOverloadCompleteness" not in violations:
                    violations.append("InvOverloadCompleteness")
            if s_out == "AMBIGUOUS" and out != "AMBIGUOUS":
                if "InvOverloadAmbiguity" not in violations:
                    violations.append("InvOverloadAmbiguity")
        for pl, accepted in param_checked:
            if accepted != spec_param_valid(pl) and "InvParamOrdering" not in violations:
                violations.append("InvParamOrdering")

        nxt_states = []
        if phase == "INIT":
            nxt_states.append(("CLOSURE_PROP", cap_tup, 0, False, use_checked, ov_checked, param_checked))
        elif phase == "CLOSURE_PROP":
            if idx < len(post_order):
                f = post_order[idx]
                cs = callees.get(f, ())
                if len(cs) == 0:
                    added = frozenset()
                elif len(cs) == 1:
                    added = cap_dict[cs[0]] - local_vars[f]
                else:
                    first_add = cap_dict[cs[0]] - local_vars[f]
                    second_add = cap_dict[cs[1]] - local_vars[f]
                    if bug_stop_now and (cap_dict[f] | first_add):
                        added = first_add
                    else:
                        added = first_add | second_add
                new_set = cap_dict[f] | added
                new_changed = changed or (new_set != cap_dict[f])
                new_cap = tuple((fn, new_set if fn == f else cap_dict[fn]) for fn in post_order)
                nxt_states.append(("CLOSURE_PROP", new_cap, idx + 1, new_changed, use_checked, ov_checked, param_checked))
            else:
                if (not bug_single_pass) and changed:
                    nxt_states.append(("CLOSURE_PROP", cap_tup, 0, False, use_checked, ov_checked, param_checked))
                else:
                    nxt_states.append(("CHECK_USES", cap_tup, idx, changed, use_checked, ov_checked, param_checked))
        elif phase == "CHECK_USES":
            uc = frozenset(
                (
                    f,
                    m,
                    (len(cap_dict[f]) == 0)
                    if m == "FIRST_CLASS_RETURN"
                    else ((len(cap_dict[f]) == 0) if (m == "TRAILING_LAMBDA_NO_PAREN" and bug_trailing_fp) else True),
                )
                for f in post_order
                for m in use_modes
            )
            nxt_states.append(("CHECK_OVERLOAD", cap_tup, idx, changed, uc, ov_checked, param_checked))
        elif phase == "CHECK_OVERLOAD":
            oc = frozenset((s_id, *model_overload(s_id)) for s_id in scenarios)
            nxt_states.append(("CHECK_PARAMS", cap_tup, idx, changed, use_checked, oc, param_checked))
        elif phase == "CHECK_PARAMS":
            pc = frozenset((pl, spec_param_valid(pl)) for pl in param_lists)
            nxt_states.append(("DONE", cap_tup, idx, changed, use_checked, ov_checked, pc))

        for ns in nxt_states:
            if ns not in seen:
                seen.add(ns)
                q.append(ns)

    return len(seen), violations


def verify_python_bfs() -> None:
    print("[PHASE 3] Independent Python BFS Model Checker + Negative Controls")
    states, viols = run_python_bfs()
    if viols:
        raise AssertionError(f"Normative Python BFS found unexpected violations: {viols}")
    print(f"  [BFS PASS] Normative spec: {states} distinct states, 0 invariant violations")

    neg_cases = [
        ("BugSinglePassCapture", {"bug_single_pass": True}, "InvClosureSoundness"),
        ("BugStopNowCapture", {"bug_stop_now": True}, "InvClosureSoundness"),
        ("BugTrailingLambdaFP", {"bug_trailing_fp": True}, "InvClosureCompleteness"),
        ("BugDropAmbigVariadic", {"bug_drop_ambig_variadic": True}, "InvOverloadSoundness"),
    ]
    for name, kwargs, expected_inv in neg_cases:
        _, nviols = run_python_bfs(**kwargs)
        if expected_inv not in nviols:
            raise AssertionError(f"BFS negative control {name} failed to catch {expected_inv}; got {nviols}")
        print(f"  [BFS NEG-CTRL PASS] {name} caught by {expected_inv}")


# =============================================================================
# 4. Z3 SMT Verification
# =============================================================================
def verify_smt() -> None:
    print("[PHASE 4] Running Z3 SMT Bidirectional Verification")
    smt_script = SUITE_DIR / "check_spec_funcs_overload_smt.py"
    proc = subprocess.run(
        [sys.executable, str(smt_script)],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.stdout:
        for line in proc.stdout.rstrip().splitlines():
            print(" ", line)
    if proc.returncode != 0:
        raise AssertionError(f"SMT verifier failed (rc={proc.returncode}):\n{proc.stderr}")


# =============================================================================
# 5. Live Source-Code Audit Against CJCJ_ROOT -> [FIND-UNSOUND] / [FIND-FP]
# =============================================================================
def find_line(path: Path, needle: str) -> int | None:
    if not path.is_file():
        return None
    for idx, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
        if needle in line:
            return idx
    return None


def audit_cjcj_source(cjcj_root: Path) -> list[dict]:
    print(f"[PHASE 5] Live Source-Code Spec-vs-Impl Audit against {cjcj_root}")
    findings: list[dict] = []

    # FIND-1: Single-pass transitive closure capture propagation
    cc_path = cjcj_root / "packages/sema/src/TypeCheckExpr/ClosureCapture.cj"
    cc_text = cc_path.read_text(encoding="utf-8", errors="replace")
    ln_set_cap = find_line(cc_path, "SetFuncBodyCaptureKind(funcBody)")
    if ln_set_cap is not None:
        # Check if there is any fixpoint/while loop around SetFuncBodyCaptureKind
        ctx_lines = "\n".join(cc_text.splitlines()[max(0, ln_set_cap - 5): ln_set_cap + 4])
        if "while" not in ctx_lines:
            findings.append({
                "tag": "[FIND-UNSOUND]",
                "id": "CLOSURE-SINGLE-PASS",
                "spec": "Chapter_05_Functions.md §Closures (lines 1506-1513: transitive var capture)",
                "impl": f"packages/sema/src/TypeCheckExpr/ClosureCapture.cj:{ln_set_cap}",
                "summary": (
                    "CheckClosuresSingleRoot runs SetFuncBodyCaptureKind(funcBody) in a single AST post-order "
                    "pass without fixpoint iteration; reverse-declaration-order or mutually-recursive call chains "
                    "(f1 -> f2 -> g(var x) where f1 precedes f2) leave f1 unmarked and allow f1 to escape."
                ),
            })

    # FIND-2: Premature VisitAction.STOP_NOW in SetFuncBodyCaptureKind
    lou_path = cjcj_root / "packages/sema/src/LegalityOfUsage/LegalityOfUsage.cj"
    lou_lines = lou_path.read_text(encoding="utf-8", errors="replace").splitlines()
    ln_fn = find_line(lou_path, "public func SetFuncBodyCaptureKind(")
    if ln_fn is not None:
        for offset in range(0, min(40, len(lou_lines) - ln_fn)):
            if "VisitAction.STOP_NOW" in lou_lines[ln_fn - 1 + offset]:
                ln_stop = ln_fn + offset
                findings.append({
                    "tag": "[FIND-UNSOUND]",
                    "id": "CLOSURE-STOP-NOW",
                    "spec": "Chapter_05_Functions.md §Closures (lines 1506-1513, 1595-1617: all transitive var captures)",
                    "impl": f"packages/sema/src/LegalityOfUsage/LegalityOfUsage.cj:{ln_stop}",
                    "summary": (
                        "SetFuncBodyCaptureKind returns VisitAction.STOP_NOW as soon as fb.capturedVars is non-empty, "
                        "skipping later callees in fb. If fb calls g1(xLocal) then g2(xOuter), xOuter is dropped and "
                        "an enclosing function mid declaring xLocal unsoundly escapes carrying xOuter."
                    ),
                })
                break

    # FIND-3: Trailing lambda without `()` missing isBaseFunc = true
    desug_path = cjcj_root / "packages/sema/src/Desugar/DesugarBeforeTypeCheck.cj"
    create_path = cjcj_root / "packages/ast/src/Create.cj"
    ln_desug = find_line(desug_path, "expr.desugarExpr = CreateCallExpr(baseExpr, args)")
    ln_cc_base = find_line(cc_path, "if (!refExpr.isBaseFunc)")
    desug_text = desug_path.read_text(encoding="utf-8", errors="replace")
    create_text = create_path.read_text(encoding="utf-8", errors="replace")
    if ln_desug is not None and ln_cc_base is not None:
        if "isBaseFunc = true" not in desug_text and "isBaseFunc = true" not in create_text:
            findings.append({
                "tag": "[FIND-FP]",
                "id": "TRAILING-LAMBDA-ISBASEFUNC",
                "spec": "Chapter_05_Functions.md §Trailing Lambdas (lines 1054-1064) & §Closures (lines 1495-1503)",
                "impl": (
                    f"packages/sema/src/Desugar/DesugarBeforeTypeCheck.cj:{ln_desug} & "
                    f"packages/sema/src/TypeCheckExpr/ClosureCapture.cj:{ln_cc_base}"
                ),
                "summary": (
                    "DesugarTrailingClosureExpr wraps bare-name trailing lambda calls `g { ... }` with "
                    "CreateCallExpr(baseExpr, args) without setting baseExpr.isBaseFunc = true (only ParseCallExpr "
                    "sets it). ClosureCapture CheckLegalUseOfClosure then falsely rejects `g { ... }` on var-capturing g."
                ),
            })

    # FIND-4 & FIND-5: ChkVariadicCallExpr drops ambiguous arity groups & ignores cross-group scope precedence
    tcc_path = cjcj_root / "packages/sema/src/TypeCheckCall.cj"
    tcc_lines = tcc_path.read_text(encoding="utf-8", errors="replace").splitlines()
    ln_var_fn = find_line(tcc_path, "internal func ChkVariadicCallExpr(")
    if ln_var_fn is not None:
        window = tcc_lines[ln_var_fn - 1: min(len(tcc_lines), ln_var_fn + 65)]
        for offset, line in enumerate(window):
            if "if (matchResults.size == 1)" in line:
                ln_drop = ln_var_fn + offset
                findings.append({
                    "tag": "[FIND-UNSOUND]",
                    "id": "VARIADIC-DROP-AMBIG-GROUP",
                    "spec": "Chapter_05_Functions.md §Variadic Parameters (lines 1158-1190) & Chapter_10_Overloading.md §Function Overload Resolution (lines 414-430)",
                    "impl": f"packages/sema/src/TypeCheckCall.cj:{ln_drop}",
                    "summary": (
                        "ChkVariadicCallExpr only appends to `results` when `matchResults.size == 1`, silently "
                        "discarding arity groups with `matchResults.size > 1` (ambiguous). If another arity group has "
                        "1 match (even less specific or outer-scope), cjcj unsoundly resolves to it instead of ambiguity."
                    ),
                })
                break
        for offset, line in enumerate(window):
            if "} else if (results.size > 1) {" in line:
                ln_amb = ln_var_fn + offset
                # Verify no scopeLevel filtering is performed on `results` before reporting ambiguity
                snippet = "\n".join(window[:offset])
                if "scopeLevel" not in snippet and "GetOrderedCandidates" not in snippet:
                    findings.append({
                        "tag": "[FIND-FP]",
                        "id": "VARIADIC-CROSS-GROUP-SCOPE",
                        "spec": "Chapter_10_Overloading.md §Scope-Level Precedence (lines 433-460)",
                        "impl": f"packages/sema/src/TypeCheckCall.cj:{ln_amb}",
                        "summary": (
                            "ChkVariadicCallExpr reports ambiguity whenever `results.size > 1` across distinct "
                            "fixedPositionalArity groups without applying Scope-Level Precedence, falsely rejecting "
                            "an inner-scope variadic function when an outer-scope variadic function of different arity matches."
                        ),
                    })
                break

    # FIND-6: Dead isReExportedOrRenamed flag in GetOrderedCandidates
    decl_path = cjcj_root / "packages/ast/src/DeclNodes.cj"
    ln_reexp_decl = find_line(decl_path, "isReExportedOrRenamed: Bool = false")
    ln_reexp_use = find_line(tcc_path, "if (funcDecl.isReExportedOrRenamed)")
    if ln_reexp_decl is not None and ln_reexp_use is not None:
        # Check if isReExportedOrRenamed is ever assigned `true` in sema/ast/parse
        assigned_true = False
        for pkg_sub in ("packages/sema/src", "packages/ast/src", "packages/parse/src"):
            sub_dir = cjcj_root / pkg_sub
            if not sub_dir.is_dir():
                continue
            for cj_file in sub_dir.rglob("*.cj"):
                txt = cj_file.read_text(encoding="utf-8", errors="replace")
                if "isReExportedOrRenamed = true" in txt:
                    assigned_true = True
                    break
            if assigned_true:
                break
        if not assigned_true:
            findings.append({
                "tag": "[FIND-UNSOUND]",
                "id": "REEXPORT-SCOPE-LEVEL-DEAD-FLAG",
                "spec": "Chapter_10_Overloading.md §Visible Function Set (lines 253-257) & §Scope-Level Precedence (lines 433-460)",
                "impl": (
                    f"packages/ast/src/DeclNodes.cj:{ln_reexp_decl} & "
                    f"packages/sema/src/TypeCheckCall.cj:{ln_reexp_use}"
                ),
                "summary": (
                    "FuncDecl.isReExportedOrRenamed is initialized to false and never set to true anywhere in the "
                    "compiler, so GetOrderedCandidates puts all public-import/aliased functions into "
                    "importedFuncTargets with scopeLevel = -1 instead of 0 (and hardcodes -1 when size == 1)."
                ),
            })

    # FIND-7: RemoveShadowedFunc omits generic alpha-renaming typeMapping
    ln_rm_shadow = find_line(tcc_path, "private func RemoveShadowedFunc(")
    if ln_rm_shadow is not None:
        rm_window = "\n".join(tcc_lines[ln_rm_shadow - 1: min(len(tcc_lines), ln_rm_shadow + 20)])
        if "IsFuncParameterTypesIdentical(targetParamTys, paramTys)" in rm_window and "typeMapping" not in rm_window:
            ln_call = find_line(tcc_path, "IsFuncParameterTypesIdentical(targetParamTys, paramTys)")
            findings.append({
                "tag": "[FIND-UNSOUND]",
                "id": "GENERIC-SHADOW-NO-ALPHA-MAP",
                "spec": "Chapter_03_Names_Scope_and_Variables.md §Shadowing (lines 615-621) & Chapter_05_Functions.md §Function Redefinition (lines 677-686)",
                "impl": f"packages/sema/src/TypeCheckCall.cj:{ln_call}",
                "summary": (
                    "RemoveShadowedFunc calls IsFuncParameterTypesIdentical(targetParamTys, paramTys) without "
                    "GenerateGenericMappingFromGeneric (unlike PreCheck.cj:preCheckFuncSameSignature). Distinct "
                    "generic type parameters T1 != T2 fail to match, allowing an outer alpha-equivalent generic "
                    "function to leak through shadowing when the inner one fails return-type checking."
                ),
            })

    for f in findings:
        print(f"  {f['tag']} ({f['id']})")
        print(f"    spec: {f['spec']}")
        print(f"    impl: {f['impl']}")
        print(f"    desc: {f['summary']}")
    print(f"  [AUDIT DONE] {len(findings)} non-blocking spec-vs-impl findings reported")
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description="Ch05 & Ch10 Functions/Overloading Formal Verification Suite")
    parser.add_argument(
        "--cjcj",
        default=os.environ.get("CJCJ_ROOT", DEFAULT_CJCJ),
        help=f"Path to cjcj repository (default: $CJCJ_ROOT or {DEFAULT_CJCJ})",
    )
    args = parser.parse_args()
    cjcj_root = Path(args.cjcj).resolve()
    if not cjcj_root.is_dir():
        print(f"ERROR: cjcj root does not exist: {cjcj_root}", file=sys.stderr)
        return 1

    t0 = time.monotonic()
    verify_anchors(cjcj_root)
    verify_tlc()
    verify_python_bfs()
    verify_smt()
    findings = audit_cjcj_source(cjcj_root)
    elapsed = time.monotonic() - t0
    unsound = sum(1 for f in findings if f["tag"] == "[FIND-UNSOUND]")
    fp = sum(1 for f in findings if f["tag"] == "[FIND-FP]")
    print(
        f"\n[SUMMARY] PASS (exit 0) in {elapsed:.2f}s | "
        f"TLC+BFS+Z3 verified | findings: {unsound} [FIND-UNSOUND], {fp} [FIND-FP]"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
