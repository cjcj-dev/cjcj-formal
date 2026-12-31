#!/usr/bin/env python3
"""Unified verification & audit runner for tools_cjpm_workspace_lock.

Verifies:
  1. Source anchors against cjcj-tools (via --tools DIR or TOOLS_ROOT env var,
     default /root/cj_build/wt_010_tools).
  2. Live source-level structural invariants and non-blocking [FIND] algorithmic
     defect reports with exact file:line locations.
  3. Exact-isomorphic Python BFS model checking of CjpmWorkspaceLock (clean + 9
     negative controls).
  4. Real TLC model checking (via /tmp/npt_tlc_dl or PATH when available), verifying
     exact distinct-state-count agreement with Python BFS on Fault="none" and
     confirming TLC catches all 9 negative controls.
  5. Z3 SMT formal verification (check_cjpm_workspace_lock_smt.py, timeout=15000).

Usage:
  python3 run_tools_cjpm_workspace_lock.py
  python3 run_tools_cjpm_workspace_lock.py --tools /root/cj_build/wt_010_tools
  TOOLS_ROOT=/path/to/cjcj-tools python3 run_tools_cjpm_workspace_lock.py
Exit: 0 on pass (< 30s), non-zero on failure.
"""
import argparse
from collections import deque
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent

FAULTS = (
    "F_TestMembersFromAll",
    "F_DropGitStackFrame",
    "F_IgnoreV1Pin",
    "F_OverwriteOnConflict",
    "F_WasmTargetMacro",
    "F_InvertHostScriptTarget",
    "F_StaleCutoff",
    "F_SkipTopoGuard",
    "F_AcceptCycle",
)

TASKS = ("H_host", "H_target", "M_host", "App_target")
DEFAULT_TASK_STATUS = ("pending", "pending", "pending", "pending")


def default_tools_root() -> Path:
    env = os.environ.get("TOOLS_ROOT")
    if env:
        return Path(env).resolve()
    for cand in (
        Path("/root/cj_build/wt_010_tools"),
        Path("/root/cj_build/cjcj-tools"),
    ):
        if (cand / "packages/cjpm/src/config/workspace.cj").is_file():
            return cand.resolve()
    return Path("/root/cj_build/wt_010_tools")


def require(ok: bool, msg: object) -> None:
    if not ok:
        raise AssertionError(str(msg))


# ---------------------------------------------------------------------------
# 1. Anchor Verification
# ---------------------------------------------------------------------------
def verify_anchors(root: Path) -> tuple[int, int, int]:
    data = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    require(data["suite"] == "tla/" + HERE.name and data["repo"] == "cjcj-tools", data)
    sym_count = 0
    pat_count = 0
    for entry in data["anchors"]:
        rel = entry["file"]
        require(entry.get("repo", data["repo"]) == "cjcj-tools", rel)
        full = root / rel
        require(full.is_file(), f"missing anchor file: {full}")
        text = full.read_text(encoding="utf-8")
        for sym in entry.get("symbols", []):
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", sym):
                require(bool(re.search(r"\b" + re.escape(sym) + r"\b", text)), f"missing {rel} symbol {sym}")
            else:
                require(sym in text, f"missing {rel} symbol {sym}")
            sym_count += 1
        for pat in entry.get("patterns", []):
            require(bool(re.search(pat, text)), f"missing {rel} pattern {pat}")
            pat_count += 1
    print(f"[PASS] Anchors: {len(data['anchors'])} files, {sym_count} symbols, {pat_count} patterns verified in {root}")
    return len(data["anchors"]), sym_count, pat_count


# ---------------------------------------------------------------------------
# 2. Source Structural Checks & Non-Blocking [FIND] Audit
# ---------------------------------------------------------------------------
def source_audit_and_findings(root: Path) -> list[str]:
    def read(rel: str) -> str:
        return (root / rel).read_text(encoding="utf-8")

    def line_of(text: str, needle: str) -> int:
        idx = text.find(needle)
        return text.count("\n", 0, idx) + 1 if idx >= 0 else -1

    findings: list[str] = []

    def emit_find(rel: str, needle: str, summary: str) -> None:
        text = read(rel)
        ln = line_of(text, needle)
        if ln > 0:
            msg = f"[FIND] {rel}:{ln} {summary}"
            print(msg)
            findings.append(msg)

    ws = read("packages/cjpm/src/config/workspace.cj")
    lock = read("packages/cjpm/src/config/lock.cj")
    dep_ver = read("packages/cjpm/src/config/dep_version.cj")
    dep_eng = read("packages/cjpm/src/implement/dep_engine.cj")
    dep_mod = read("packages/cjpm/src/implement/dep_model.cj")
    upd = read("packages/cjpm/src/implement/update.cj")
    bscript = read("packages/cjpm/src/implement/build_script.cj")
    graph = read("packages/cjpm/src/util/graph.cj")
    topo = read("packages/cjpm/src/implement/topological_sorting.cj")
    cross = read("packages/cjpm/src/implement/cross_compile.cj")
    build_cj = read("packages/cjpm/src/implement/build.cj")

    # Core structural contracts that must hold in production code
    require("checkParentDir(COMMON_INFO.members[k], COMMON_INFO.members[v])" in ws, "workspace nesting check missing")
    require("if (locked.source.isSome()) { return \"\" }" in dep_eng, "v1 lock pin guard missing")
    require("if (topoData.readyPkgs.size != numModules)" in topo, "topoSort cycle guard missing")
    require("if (isCrossCompile) { target } else { host }" in build_cj, "selectBinDepMap isolation missing")
    require("item.nativePlatform = true" in cross and "item.targetPlatform = false" in cross, "appendNativeData missing")
    print("[PASS] Source structural contracts verified across cjpm workspace/lock/cross/DAG modules")

    # [FIND-1] workspace.cj: verifyTestMembers defaults omitted test-members to members instead of buildMembers
    if "if (testMembers.isEmpty()) {\n        COMMON_INFO.testMembers.add(all: COMMON_INFO.members)" in ws:
        emit_find(
            "packages/cjpm/src/config/workspace.cj",
            "COMMON_INFO.testMembers.add(all: COMMON_INFO.members)",
            "verifyTestMembers defaults omitted 'test-members' to COMMON_INFO.members instead of COMMON_INFO.buildMembers; "
            "verifyMembers then enforces testMembers <= buildMembers, unconditionally rejecting any workspace with a strict build-members subset and omitted test-members.",
        )

    # [FIND-2] dep_model.cj: freshGitPathDep called with UPDATE_GLOBAL_CONFIG instead of this.globalConfig
    if "freshGitPathDep(depInfo, UPDATE_GLOBAL_CONFIG)" in dep_mod:
        emit_find(
            "packages/cjpm/src/implement/dep_model.cj",
            "freshGitPathDep(depInfo, UPDATE_GLOBAL_CONFIG)",
            "DepModel.processDependencyModule passes UPDATE_GLOBAL_CONFIG (whose gitStack is empty outside 'cjpm update') "
            "instead of this.globalConfig to freshGitPathDep; path dependencies inside Git repos are never marked pathDepInGit=true during build/check/test, causing spurious diamond path-vs-git conflicts.",
        )

    # [FIND-3] dep_version.cj: saturating downgrade()/upgrade() turns empty open intervals into closed intervals
    if "if (!ceilStr.isEmpty() && (ceilSign == \")\")) {\n                ceil.downgrade()\n            }" in dep_ver:
        if "else if (this.majorVersion > 0) {" in dep_ver and "return false" not in dep_ver.split("public func downgrade()", 1)[1].split("}", 1)[0]:
            emit_find(
                "packages/cjpm/src/config/dep_version.cj",
                "if (!ceilStr.isEmpty() && (ceilSign == \")\")) {",
                "SingleVersion.downgrade() saturates as a no-op at 0.0.0 (and upgrade() at Int64.Max.Max.Max), "
                "so mathematically empty open bounds like '(, 0.0.0)' and '[0.0.0, 0.0.0)' silently satisfy floor <= ceil and match 0.0.0.",
            )

    # [FIND-4] lock.cj: validateLockSource checks parts[0].isEmpty() before splitting on '?'
    if "if (parts.size != 2 || parts[0].isEmpty()" in lock and "let url = parts[0].split(\"?\")\n        dep.git = url[0]" in lock:
        emit_find(
            "packages/cjpm/src/config/lock.cj",
            "let parts = source.removePrefix(\"git+\").split(\"#\")",
            "validateLockSource checks parts[0].isEmpty() before splitting '?' query selectors and never checks url[0].isEmpty(); "
            "a malformed v1 lock entry like 'git+?branch=main#<40hex>' passes validation with an empty dep.git URL.",
        )

    # [FIND-5] dep_engine.cj: collectDepMap priority comparator is non-antisymmetric / order-dependent
    if "if ((indexDep.target.isSome() && depMap[indexDep.name].target.isNone()) ||\n                    (indexDep.depType.isSome() && depMap[indexDep.name].depType.isNone())) {" in dep_eng:
        emit_find(
            "packages/cjpm/src/implement/dep_engine.cj",
            "if ((indexDep.target.isSome() && depMap[indexDep.name].target.isNone()) ||",
            "collectDepMap tie-breaker '(target.isSome() && cur.target.isNone()) || (depType.isSome() && cur.depType.isNone())' "
            "is non-antisymmetric between target-only and mode-only entries, making dependency selection depend on index arrival order.",
        )

    # [FIND-6] update.cj: missing continue on diamond conflict overwrites finalDepMap and recurses
    frag_upd = upd.split("if (!errInfo.isEmpty() && !isGitLocalDep) {", 1)[1].split("if (!errInfo.isEmpty() && isGitLocalDep)", 1)[0]
    if "updateCheckFlag = false" in frag_upd and "continue" not in frag_upd:
        emit_find(
            "packages/cjpm/src/implement/update.cj",
            "if (!errInfo.isEmpty() && !isGitLocalDep) {",
            "updateDepModule sets updateCheckFlag = false on diamond conflict without 'continue', "
            "falling through to overwrite UPDATE_ANALYSIS_ENGINE.finalDepMap[name] and clone/recurse into the conflicting dependency.",
        )

    # [FIND-7] build_script.cj: inverted isCrossCompile ternary in getScriptDepLink
    if "let target = if (buildConfig.isCrossCompile) { targetConfigName } else { crossCompileTarget }" in bscript:
        emit_find(
            "packages/cjpm/src/implement/build_script.cj",
            "let target = if (buildConfig.isCrossCompile) { targetConfigName } else { crossCompileTarget }",
            "getScriptDepLink inverts the target selection: buildScriptExe runs with buildConfig.isCrossCompile=false after restoring crossCompileTarget (line 345), "
            "so host build.cj linking receives crossCompileTarget during cross-builds (leaking cross dylib/linker rules into host script linking) and empty string during native builds.",
        )

    # [FIND-8] dep_model.cj: checkTargetMacros misses isWasmCrossCompile() guard on someTargetMacros
    frag_macro = dep_mod.split("let someTargetMacros = targetConfigMap[crossCompileTarget].commonTargetInfo.someTargetMacros", 1)[1].split("this.targetMacroPkgs.add(fullName)", 1)[0]
    if "isWasmCrossCompile" not in frag_macro:
        emit_find(
            "packages/cjpm/src/implement/dep_model.cj",
            "let someTargetMacros = targetConfigMap[crossCompileTarget].commonTargetInfo.someTargetMacros",
            "checkTargetMacros guards compile-macros-for-target='all' with isWasmCrossCompile(), "
            "but omits the guard for array-form someTargetMacros (compile-macros-for-target=['pkg.mac']), allowing Wasm cross-builds to schedule macro packages for the Wasm target.",
        )

    # [FIND-9] dep_model.cj: moduleCheck runs Pre/Post build scripts twice for workspace external dependencies
    if "if (COMMON_INFO.inWorkspace && !this.globalConfig.isSkipScript && (this.globalConfig.resolveType != RESOLVE_CHECK)) {" in dep_mod:
        before_ws_if = dep_mod.split("if (COMMON_INFO.inWorkspace && !this.globalConfig.isSkipScript && (this.globalConfig.resolveType != RESOLVE_CHECK)) {", 1)[0]
        if not before_ws_if.rstrip().endswith("else"):
            emit_find(
                "packages/cjpm/src/implement/dep_model.cj",
                "if (COMMON_INFO.inWorkspace && !this.globalConfig.isSkipScript && (this.globalConfig.resolveType != RESOLVE_CHECK)) {",
                "moduleCheck uses a second standalone 'if' instead of 'else if' for workspace build scripts; "
                "for any external dependency of a workspace member (sourcePath != rootModulePath), both branches execute runScript(Pre) and push to scriptList twice.",
            )

    # [FIND-10] util/graph.cj: DAG.filterGraph drops newly-exposed zero-indegree roots from _roots
    if "let _roots = _roots.iterator().filter { it => cond(it, this._data[it]) } |> collectHashSet" in graph:
        emit_find(
            "packages/cjpm/src/util/graph.cj",
            "let _roots = _roots.iterator().filter { it => cond(it, this._data[it]) } |> collectHashSet",
            "DAG.filterGraph only filters old _roots rather than recomputing vertices whose filtered indegree is zero; "
            "when clean input roots are excluded from dirtyGraph, newly-exposed root tasks are absent from DAG.roots.",
        )

    return findings


# ---------------------------------------------------------------------------
# 3. Exact-Isomorphic Python BFS for CjpmWorkspaceLock.tla
# ---------------------------------------------------------------------------
def initial_states():
    # Mode 1: workspace
    for ws_members in (frozenset({1}), frozenset({1, 2})):
        for ws_build in (frozenset(), frozenset({1}), frozenset({1, 2})):
            if not ws_build.issubset(ws_members):
                continue
            for ws_test in (frozenset(), frozenset({1}), frozenset({2})):
                for ws_nested in (False, True):
                    yield (
                        "workspace", "init",
                        ws_members, ws_build, ws_test, ws_nested, frozenset(), frozenset(),
                        "none", "diamond_backjump", 0, 0, 0, frozenset(), "none", False, False, False,
                        "aarch64_linux", False, False, False, False, "unset", DEFAULT_TASK_STATUS,
                    )
    # Mode 2: lock_resolve
    for lock_mode in ("none", "v0", "v1"):
        for scenario in ("diamond_backjump", "diamond_v1_pin", "diamond_conflict", "git_nested_path"):
            yield (
                "lock_resolve", "init",
                frozenset(), frozenset(), frozenset(), False, frozenset(), frozenset(),
                lock_mode, scenario, 0, 0, 0, frozenset(), "none", False, False, False,
                "aarch64_linux", False, False, False, False, "unset", DEFAULT_TASK_STATUS,
            )
    # Mode 3: cross_dag
    for ct in ("aarch64_linux", "wasm32_wasi"):
        for rtm in (False, True):
            for cyc in (False, True):
                for chg in (False, True):
                    yield (
                        "cross_dag", "init",
                        frozenset(), frozenset(), frozenset(), False, frozenset(), frozenset(),
                        "none", "diamond_backjump", 0, 0, 0, frozenset(), "none", False, False, False,
                        ct, rtm, cyc, chg, False, "unset", DEFAULT_TASK_STATUS,
                    )


def successors(state, fault: str):
    (
        mode, phase,
        ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
        lm, ds, va, vb, vc, ba, kc, lc, lv, co,
        ct, rtm, cyc, chg, mtb, st, ts,
    ) = state

    if phase in ("resolved", "rejected"):
        yield state
        return

    if mode == "workspace":
        if phase == "init":
            yield (
                mode, "rejected" if ws_n else "step1",
                ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
                lm, ds, va, vb, vc, ba, kc, lc, lv, co,
                ct, rtm, cyc, chg, mtb, st, ts,
            )
        elif phase == "step1":
            build_eff = ws_m if not ws_b else ws_b
            if not ws_t:
                test_eff = ws_m if fault == "F_TestMembersFromAll" else build_eff
            else:
                test_eff = ws_t
            ok = build_eff.issubset(ws_m) and test_eff.issubset(build_eff)
            yield (
                mode, "resolved" if ok else "rejected",
                ws_m, ws_b, ws_t, ws_n, build_eff, test_eff,
                lm, ds, va, vb, vc, ba, kc, lc, lv, co,
                ct, rtm, cyc, chg, mtb, st, ts,
            )
    elif mode == "lock_resolve":
        if phase == "init":
            if ds == "diamond_backjump":
                next_a = 2 if 2 not in ba else 1
                yield (
                    mode, "step1", ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
                    lm, ds, next_a, 0, next_a, ba, "registry", lc, lv, co,
                    ct, rtm, cyc, chg, mtb, st, ts,
                )
            elif ds == "diamond_v1_pin":
                picked_c = 1 if (lm == "v1" and fault != "F_IgnoreV1Pin") else (1 if lm == "v0" else 2)
                yield (
                    mode, "step1", ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
                    lm, ds, 1, 1, picked_c, ba, "registry", lc, lv, co,
                    ct, rtm, cyc, chg, mtb, st, ts,
                )
            elif ds == "diamond_conflict":
                yield (
                    mode, "step1", ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
                    lm, ds, 1, 0, 1, ba, "git", lc, lv, co,
                    ct, rtm, cyc, chg, mtb, st, ts,
                )
            else:  # git_nested_path
                next_kc = "path" if fault == "F_DropGitStackFrame" else "git_path"
                yield (
                    mode, "step1", ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
                    lm, ds, 1, 0, 1, ba, next_kc, lc, lv, co,
                    ct, rtm, cyc, chg, mtb, st, ts,
                )
        elif phase == "step1":
            if ds == "diamond_backjump":
                if vc != 1:
                    yield (
                        mode, "init", ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
                        lm, ds, 0, 0, 0, ba | {va}, "none", lc, lv, co,
                        ct, rtm, cyc, chg, mtb, st, ts,
                    )
                else:
                    yield (
                        mode, "step2", ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
                        lm, ds, va, 1, vc, ba, kc, lc, lv, co,
                        ct, rtm, cyc, chg, mtb, st, ts,
                    )
            elif ds == "diamond_v1_pin":
                yield (
                    mode, "step2", ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
                    lm, ds, va, vb, vc, ba, kc, lc, lv, co,
                    ct, rtm, cyc, chg, mtb, st, ts,
                )
            elif ds == "diamond_conflict":
                if fault == "F_OverwriteOnConflict":
                    yield (
                        mode, "rejected", ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
                        lm, ds, va, vb, vc, ba, "path", lc, lv, True,
                        ct, rtm, cyc, chg, mtb, st, ts,
                    )
                else:
                    yield (
                        mode, "rejected", ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
                        lm, ds, va, vb, vc, ba, kc, lc, lv, False,
                        ct, rtm, cyc, chg, mtb, st, ts,
                    )
            else:  # git_nested_path
                if kc == "git_path":
                    yield (
                        mode, "step2", ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
                        lm, ds, va, 1, vc, ba, kc, lc, lv, co,
                        ct, rtm, cyc, chg, mtb, st, ts,
                    )
                else:
                    yield (
                        mode, "rejected", ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
                        lm, ds, va, vb, vc, ba, kc, lc, lv, co,
                        ct, rtm, cyc, chg, mtb, st, ts,
                    )
        elif phase == "step2":
            yield (
                mode, "resolved", ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
                lm, ds, va, vb, vc, ba, kc, True, (lm != "v1" or vc == 1), co,
                ct, rtm, cyc, chg, mtb, st, ts,
            )
    else:  # cross_dag
        if phase == "init":
            wasm_reject = (ct == "wasm32_wasi") and rtm and (fault != "F_WasmTargetMacro")
            if wasm_reject:
                yield (
                    mode, "rejected", ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
                    lm, ds, va, vb, vc, ba, kc, lc, lv, co,
                    ct, rtm, cyc, chg, False, "host", ts,
                )
            else:
                next_st = ct if fault == "F_InvertHostScriptTarget" else "host"
                yield (
                    mode, "step1", ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
                    lm, ds, va, vb, vc, ba, kc, lc, lv, co,
                    ct, rtm, cyc, chg, rtm, next_st, ts,
                )
        elif phase == "step1":
            next_phase = "rejected" if (cyc and fault != "F_AcceptCycle") else "building"
            yield (
                mode, next_phase, ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
                lm, ds, va, vb, vc, ba, kc, lc, lv, co,
                ct, rtm, cyc, chg, mtb, st, ts,
            )
        elif phase == "building":
            done = [s in ("cached", "rebuilt") for s in ts]
            for idx, name in enumerate(TASKS):
                if ts[idx] != "pending":
                    continue
                if name in ("H_host", "H_target"):
                    ready = True
                elif name == "M_host":
                    ready = done[0]
                else:
                    ready = (fault == "F_SkipTopoGuard") or (done[1] and done[2])
                if not ready:
                    continue
                if not chg:
                    ns = "cached"
                elif name == "App_target" and fault == "F_StaleCutoff":
                    ns = "cached"
                else:
                    ns = "rebuilt"
                nts = list(ts)
                nts[idx] = ns
                yield (
                    mode, phase, ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
                    lm, ds, va, vb, vc, ba, kc, lc, lv, co,
                    ct, rtm, cyc, chg, mtb, st, tuple(nts),
                )
            if all(done):
                yield (
                    mode, "resolved", ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
                    lm, ds, va, vb, vc, ba, kc, lc, lv, co,
                    ct, rtm, cyc, chg, mtb, st, ts,
                )


def check_safety(state) -> tuple[bool, str]:
    (
        mode, phase,
        ws_m, ws_b, ws_t, ws_n, ws_be, ws_te,
        lm, ds, va, vb, vc, ba, kc, lc, lv, co,
        ct, rtm, cyc, chg, mtb, st, ts,
    ) = state

    if mode == "workspace":
        if phase == "resolved":
            if ws_n or not ws_be.issubset(ws_m) or not ws_te.issubset(ws_be):
                return False, "WorkspaceInvariant(resolved)"
        if (not ws_n) and ws_b.issubset(ws_m) and (not ws_t) and phase == "rejected":
            return False, "WorkspaceInvariant(omitted_test_members)"
    elif mode == "lock_resolve":
        if co:
            return False, "LockInvariant(conflictOverwritten)"
        if phase == "resolved":
            if not lc or ds == "diamond_conflict":
                return False, "LockInvariant(canonical_or_conflict)"
            if ds == "diamond_backjump" and not (va == 1 and vb == 1 and vc == 1):
                return False, "LockInvariant(diamond_backjump)"
            if ds == "diamond_v1_pin" and lm == "v1" and not (vc == 1 and lv):
                return False, "LockInvariant(v1_pin)"
        if ds == "git_nested_path" and phase == "rejected":
            return False, "LockInvariant(git_nested_path)"
    else:
        if phase in ("step1", "building", "resolved"):
            if st != "host":
                return False, "HostMacroTargetIsolation(scriptTarget)"
            if ct == "wasm32_wasi" and mtb:
                return False, "HostMacroTargetIsolation(wasm_macro)"
        done = [s in ("cached", "rebuilt") for s in ts]
        if cyc and phase in ("building", "resolved"):
            return False, "TopoExecutionSound(cycle_accepted)"
        if done[2] and not done[0]:
            return False, "TopoExecutionSound(M_before_H)"
        if done[3] and not (done[1] and done[2]):
            return False, "TopoExecutionSound(App_before_deps)"
        if chg and any(s == "cached" for s in ts):
            return False, "IncrementalFingerprintSound(stale_cutoff)"
    return True, ""


def bfs_check(fault: str) -> tuple[bool, int, str]:
    seen = set()
    q = deque()
    for st in initial_states():
        if st not in seen:
            seen.add(st)
            q.append(st)
    while q:
        cur = q.popleft()
        ok, why = check_safety(cur)
        if not ok:
            return False, len(seen), why
        for nxt in successors(cur, fault):
            if nxt not in seen:
                seen.add(nxt)
                q.append(nxt)
    return True, len(seen), ""


def run_bfs_suite() -> int:
    ok, clean_states, why = bfs_check("none")
    require(ok, f"Python BFS clean model failed: {why}")
    print(f"[PASS] Python BFS (Fault='none'): {clean_states} distinct states, Safety holds")
    for fault in FAULTS:
        ok, visited, why = bfs_check(fault)
        require(not ok, f"Python BFS negative control '{fault}' was NOT caught!")
        print(f"[PASS] Python BFS negative control '{fault}' caught ({why}, visited={visited})")
    return clean_states


# ---------------------------------------------------------------------------
# 4. Real TLC Execution (when Java + tla2tools.jar or tlc is available)
# ---------------------------------------------------------------------------
def find_tlc_cmd() -> list[str] | None:
    dl_java = Path("/tmp/npt_tlc_dl/jre/bin/java")
    dl_jar = Path("/tmp/npt_tlc_dl/tla2tools.jar")
    if dl_java.is_file() and dl_jar.is_file():
        return [str(dl_java), "-XX:+UseParallelGC", "-cp", str(dl_jar), "tlc2.TLC"]
    tlc_bin = shutil.which("tlc")
    if tlc_bin:
        return [tlc_bin]
    java_bin = shutil.which("java")
    if java_bin and dl_jar.is_file():
        return [java_bin, "-XX:+UseParallelGC", "-cp", str(dl_jar), "tlc2.TLC"]
    return None


def run_tlc_once(tlc_cmd: list[str], cfg_path: Path) -> tuple[int, str]:
    with TemporaryDirectory(prefix="tlc_cjpm_") as tmp:
        tmp_path = Path(tmp)
        tmp_tla = tmp_path / "CjpmWorkspaceLock.tla"
        shutil.copy2(HERE / "CjpmWorkspaceLock.tla", tmp_tla)
        cmd = tlc_cmd + [
            "-workers", "1", "-deadlock", "-cleanup",
            "-metadir", str(tmp_path / "meta"),
            "-config", str(cfg_path),
            str(tmp_tla),
        ]
        proc = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, check=False)
        return proc.returncode, proc.stdout + proc.stderr


def run_tlc_suite(expected_clean_states: int) -> None:
    tlc_cmd = find_tlc_cmd()
    if tlc_cmd is None:
        print("[SKIP] TLC not found (neither /tmp/npt_tlc_dl nor tlc in PATH)")
        return
    rc, out = run_tlc_once(tlc_cmd, HERE / "CjpmWorkspaceLock.cfg")
    require(rc == 0 and "No error has been found" in out, f"TLC clean run failed (rc={rc}):\n{out}")
    m = re.search(r"(\d+)\s+distinct states found, 0 states left", out)
    require(m is not None, f"Could not parse TLC distinct state count:\n{out}")
    tlc_states = int(m.group(1))
    require(
        tlc_states == expected_clean_states,
        f"TLC distinct states ({tlc_states}) != Python BFS ({expected_clean_states})",
    )
    print(f"[PASS] TLC (Fault='none'): {tlc_states} distinct states (exact match with Python BFS)")

    with TemporaryDirectory(prefix="tlc_cjpm_cfg_") as cfg_dir:
        for fault in FAULTS:
            cfg = Path(cfg_dir) / f"{fault}.cfg"
            cfg.write_text(
                f'SPECIFICATION Spec\nCONSTANTS\n    Fault = "{fault}"\nINVARIANT Safety\n',
                encoding="utf-8",
            )
            frc, fout = run_tlc_once(tlc_cmd, cfg)
            require(
                frc != 0 and "Invariant Safety is violated" in fout,
                f"TLC negative control '{fault}' was NOT caught (rc={frc}):\n{fout}",
            )
        print(f"[PASS] TLC caught all {len(FAULTS)} negative-control faults")


# ---------------------------------------------------------------------------
# 5. Z3 SMT Suite
# ---------------------------------------------------------------------------
def run_smt_suite() -> None:
    smt = HERE / "check_cjpm_workspace_lock_smt.py"
    proc = subprocess.run([sys.executable, str(smt)], capture_output=True, text=True, check=False)
    if proc.stdout:
        print(proc.stdout.rstrip())
    if proc.stderr:
        print(proc.stderr.rstrip(), file=sys.stderr)
    require(proc.returncode == 0, f"Z3 SMT suite failed with rc={proc.returncode}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Formal verification runner for cjpm workspace/lock/cross/DAG.")
    parser.add_argument("--tools", type=Path, default=None, help="Path to cjcj-tools repository root")
    args = parser.parse_args()

    t0 = monotonic()
    root = args.tools.resolve() if args.tools else default_tools_root()
    require(root.is_dir(), f"tools root directory does not exist: {root}")

    verify_anchors(root)
    findings = source_audit_and_findings(root)
    clean_states = run_bfs_suite()
    run_tlc_suite(clean_states)
    run_smt_suite()

    elapsed = monotonic() - t0
    print(f"[SUMMARY] tools_cjpm_workspace_lock PASS ({len(findings)} non-blocking [FIND] items) in {elapsed:.2f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
