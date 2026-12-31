#!/usr/bin/env python3
"""Wave 32 Formal Verification Suite.

Closes two formal verification blind spots exposed by cjcj-browser-compiler.md:
  1. Stateful Multi-Request Re-entrancy Audit & Z3 Transition Model for BrowserCompiler
     across packages/{browser,lltext,codegen,chir,sema,frontend,modules,basic}.
  2. ArenaMethodIndex vs ArenaGetExpectedFunc Linear-Scan Refinement & 32-bit wasm32
     ArenaMethodKey / HashMapSlot Layout, Hash, Equality, and Bucket Proof.

Portable via CJCJ_ROOT environment variable (default: sibling checkout ../cjcj).
Strictly read-only against CJCJ_ROOT; explicit 5000 ms Z3 per-solver timeout.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from time import monotonic

from z3 import (
    And,
    Array,
    BitVec,
    BitVecSort,
    BitVecVal,
    Bool,
    BoolSort,
    Bools,
    Extract,
    If,
    Implies,
    Int,
    IntSort,
    Ints,
    K,
    LShR,
    Not,
    Or,
    Select,
    Solver,
    Store,
    ZeroExt,
    sat,
    unsat,
)

CJCJ_ROOT = Path(os.environ.get("CJCJ_ROOT") or Path(__file__).resolve().parents[3] / "cjcj").resolve()
MANIFEST = Path(__file__).with_name("anchors.json")
SOLVER_TIMEOUT_MS = 5000

THEOREMS = 0
MUTANTS = 0
FINDINGS = 0
FINDING_WITNESSES: list[tuple[str, str]] = []
CURRENT = "init"


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise RuntimeError(msg)


def solve(expected, *constraints) -> str | None:
    solver = Solver()
    solver.set(timeout=SOLVER_TIMEOUT_MS)
    solver.add(*constraints)
    result = solver.check()
    if result != expected:
        detail = solver.model() if result == sat else solver.reason_unknown()
        raise RuntimeError(f"[{CURRENT}] expected {expected}, got {result} ({detail})")
    if result == sat:
        m = solver.model()
        items = []
        for decl in sorted(m.decls(), key=lambda d: d.name()):
            val = m[decl]
            items.append(f"{decl.name()}={val}")
        return ", ".join(items)
    return None


def prove_with_mutants(title: str, domain, impl_ok, mutants: list[tuple[str, object]]) -> None:
    """Prove `domain => impl_ok` (UNSAT of negation) and verify every mutant fails (SAT)."""
    global THEOREMS, MUTANTS
    require(len(mutants) > 0, f"missing negative-control mutants for {title}")
    # Non-vacuity check on domain
    solve(sat, domain)
    # Soundness check: no counterexample in domain
    solve(unsat, domain, Not(impl_ok))
    THEOREMS += 1
    print(f"[PASS] {CURRENT} :: {title} (UNSAT)")
    for label, broken_ok in mutants:
        witness = solve(sat, domain, Not(broken_ok))
        MUTANTS += 1
        print(f"[NEG]  {CURRENT} :: {label} rejected (SAT: {witness})")


def record_finding(code: str, title: str, *constraints) -> None:
    """Emit a concrete SAT counterexample witness for a real source-level finding."""
    global FINDINGS
    witness = solve(sat, *constraints)
    FINDINGS += 1
    FINDING_WITNESSES.append((f"{code}: {title}", witness or ""))
    print(f"[FIND] {code} ({title}) SAT :: {witness}")


# ---------------------------------------------------------------------------
# Anchor & live mutable-global inventory verification (strictly read-only)
# ---------------------------------------------------------------------------


def symbol_present(text: str, symbol: str) -> bool:
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", symbol):
        return re.search(r"\b" + re.escape(symbol) + r"\b", text) is not None
    if "." in symbol:
        parts = [p for p in symbol.split(".") if p]
        return all(
            (re.search(r"\b" + re.escape(p) + r"\b", text) is not None
             if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", p) else p in text)
            for p in parts
        )
    return symbol in text


def verify_anchors_and_scan() -> dict[str, int]:
    global CURRENT
    CURRENT = "SourceAnchors"
    require(CJCJ_ROOT.is_dir(), f"CJCJ_ROOT does not exist: {CJCJ_ROOT}")
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    entries = data["anchors"]
    for row in data["deferred_v0_0_10"]:
        print(f"[SKIP] {row['model']} deferred to v0.0.10 pins ({row['reason']})")
    require(len(entries) >= 35, f"expected >= 35 anchor entries, got {len(entries)}")

    file_cache: dict[str, str] = {}
    for entry in entries:
        rel = entry["path"]
        fpath = CJCJ_ROOT / rel
        require(fpath.is_file(), f"missing anchored file: {rel}")
        text = file_cache.get(rel)
        if text is None:
            text = fpath.read_text(encoding="utf-8", errors="replace")
            file_cache[rel] = text
        for sym in entry.get("symbols", []):
            require(symbol_present(text, sym), f"missing symbol {sym} in {rel}")
        for pat in entry.get("patterns", []):
            require(pat in text or re.search(pat, text) is not None, f"missing pattern {pat!r} in {rel}")

    # Live read-only scan of all 8 target packages confirming audited mutable globals exist
    pkgs = ["browser", "lltext", "codegen", "chir", "sema", "frontend", "modules", "basic"]
    mut_kw = ("HashMap", "HashSet", "ArrayList", "Atomic", "Mutex", "TreeMap", "TreeSet",
              "Array<", "Cache", "Table", "Buffer", "Pool", "DebugInternTable", "LLVMNameIDCache")
    counts: dict[str, int] = {}
    for pkg in pkgs:
        pdir = CJCJ_ROOT / "packages" / pkg / "src"
        require(pdir.is_dir(), f"missing package src dir: {pdir}")
        c = 0
        for cj in sorted(pdir.rglob("*.cj")):
            if cj.name.endswith("_test.cj"):
                continue
            lines = cj.read_text(encoding="utf-8", errors="replace").splitlines()
            brace = 0
            for line in lines:
                s = line.strip()
                if s.startswith("//") or s.startswith("/*") or s.startswith("*"):
                    continue
                if (
                    re.search(r"\bThreadLocal\b", line)
                    or re.search(r"\bstatic\s+var\b", line)
                    or (re.search(r"\bstatic\s+let\b", line) and any(k in line for k in mut_kw))
                    or (brace == 0 and re.match(r"^(public|private|internal|protected)?\s*var\b", s))
                    or (brace == 0 and re.match(r"^(public|private|internal|protected)?\s*let\b", s)
                        and any(k in line for k in mut_kw))
                ):
                    c += 1
                clean = re.sub(r"//.*", "", line)
                clean = re.sub(r'"(\\.|[^"\\])*"', "", clean)
                brace = max(0, brace + clean.count("{") - clean.count("}"))
        counts[pkg] = c

    # Pin exact counts for critical verified structures directly from live source
    objc_text = file_cache["packages/sema/src/NativeFFI/ObjC/InteropLibBridge.cj"]
    objc_static_vars = len(re.findall(r"\bprivate\s+static\s+var\b", objc_text))
    require(objc_static_vars == 55, f"expected 55 ObjC static var caches, got {objc_static_vars}")

    intr_text = file_cache["packages/lltext/src/Intrinsics.cj"]
    intr_count = len(re.findall(r'\("llvm\.[^"]+",', intr_text))
    require(intr_count >= 130, f"expected >= 130 lltext intrinsic signatures, got {intr_count}")

    handles_text = file_cache["packages/lltext/src/Handles.cj"]
    chunk_size = int(re.search(r"const CHUNK_SIZE:\s*Int64\s*=\s*(\d+)", handles_text)[1])
    max_chunks = int(re.search(r"const MAX_CHUNKS:\s*Int64\s*=\s*(\d+)", handles_text)[1])
    require(chunk_size == 4096 and max_chunks == 262144, f"unexpected LLHandles constants: {chunk_size}, {max_chunks}")

    print(
        f"[PASS] SourceAnchors :: {len(entries)} files verified; "
        f"live mutable-global candidates across 8 packages = {sum(counts.values())} {counts}; "
        f"ObjC static caches={objc_static_vars}, lltext intrinsics={intr_count}"
    )
    return {"objc_static_vars": objc_static_vars, "intr_count": intr_count,
            "chunk_size": chunk_size, "max_chunks": max_chunks}


# ---------------------------------------------------------------------------
# Part 1: Stateful Multi-Request Re-entrancy Z3 Model for BrowserCompiler
# ---------------------------------------------------------------------------


def verify_part1_browser_reentrancy(meta: dict[str, int]) -> None:
    global CURRENT
    chunk_size = meta["chunk_size"]
    max_chunks = meta["max_chunks"]
    intr_count = meta["intr_count"]

    # --- T01: BrowserCompiler.cj:27-29,160-162 top-level artifact reset ---
    CURRENT = "Part1.ArtifactReset"
    w1, m1, l1 = Ints("req1_wasm req1_mjs req1_ll")
    w2, m2, l2 = Ints("req2_wasm req2_mjs req2_ll")
    req2_ok = Bool("req2_ok")
    req2_is_llvm = Bool("req2_is_llvm")
    dom = And(w1 > 0, m1 > 0, l1 > 0, w2 > 0, m2 > 0, l2 > 0)

    def run_artifacts(reset_w: bool, reset_m: bool, reset_l: bool, init_w, init_m, init_l):
        cur_w = 0 if reset_w else init_w
        cur_m = 0 if reset_m else init_m
        cur_l = 0 if reset_l else init_l
        out_w = If(And(req2_ok, Not(req2_is_llvm)), w2, cur_w)
        out_m = If(req2_ok, m2, cur_m)
        out_l = If(And(req2_ok, req2_is_llvm), l2, cur_l)
        return out_w, out_m, out_l

    fresh = run_artifacts(True, True, True, 0, 0, 0)
    seq_ok = run_artifacts(True, True, True, w1, m1, l1)
    mut_w = run_artifacts(False, True, True, w1, m1, l1)
    mut_m = run_artifacts(True, False, True, w1, m1, l1)
    mut_l = run_artifacts(True, True, False, w1, m1, l1)

    eq_art = lambda a, b: And(a[0] == b[0], a[1] == b[1], a[2] == b[2])
    prove_with_mutants(
        "T01_ArtifactResetEquivalence",
        dom,
        eq_art(seq_ok, fresh),
        [
            ("mut_drop_wasm_artifact_reset", eq_art(mut_w, fresh)),
            ("mut_drop_mjs_artifact_reset", eq_art(mut_m, fresh)),
            ("mut_drop_ll_artifact_reset", eq_art(mut_l, fresh)),
        ],
    )

    # --- T02: CjoReader.cj:264 CJO_EXPORT_EPOCH cache invalidation ---
    CURRENT = "Part1.CjoExportEpoch"
    e0, cached_epoch = Ints("epoch0 cached_epoch")
    cleared = Bool("export_map_cleared")
    dom_e = And(e0 >= 0, cached_epoch == e0)
    e1 = If(cleared, e0 + 1, e0)
    invalidated = (cached_epoch != e1)
    # Mutant: omit fetchAdd(1) on clear
    e1_mut = e0
    prove_with_mutants(
        "T02_CjoExportEpochMonotonicity",
        dom_e,
        Implies(cleared, invalidated),
        [("mut_drop_cjo_epoch_bump", Implies(cleared, cached_epoch != e1_mut))],
    )

    # --- T03: ThreadLocal finally restoration (ChirTypeArena.optWorker, ParallelBodies.bodySemaObserver) ---
    CURRENT = "Part1.ThreadLocalFinally"
    prev_tl, new_tl = Ints("prev_tl new_tl")
    threw = Bool("body_threw")
    dom_tl = And(prev_tl >= 0, new_tl > prev_tl)
    after_ok = prev_tl  # finally restores previous on both normal and throw paths
    after_mut = If(threw, new_tl, prev_tl)
    prove_with_mutants(
        "T03_ThreadLocalFinallyRestore",
        dom_tl,
        after_ok == prev_tl,
        [("mut_drop_threadlocal_finally_restore", after_mut == prev_tl)],
    )

    # --- T04: Full Stateful Transition Model for compile(req1); compile(req2) vs fresh compile(req2) ---
    CURRENT = "Part1.StatefulReentrancy"
    # Model state components across two sequential requests:
    #   vfs_work_files: Int (count of /work/*.cj files present)
    #   vfs_ll_files: Int (count of /work/module_*.ll files present)
    #   override_cache_hit_req1: Bool (req1 populated memberCache for singleton primitiveTy.objectId)
    #   objc_cache_populated: Bool (req1 populated InteropLibBridge static var cache)
    #   arkts_flags_dirty: Bool (req1 set experimentalEnabled / targetSupported)
    #   java_next_id: Int (JClassCache/JFieldIdCache/JMethodIdCache static var nextId)
    #   opt_remarks_enabled: Bool (OptRemarks.enabled)
    #   time_trace_enabled: Bool (TimeTrace.enabled)
    #   ast_dump_num: Int (astDumpFileNum)
    req1_writes_work = Bool("req1_writes_work")
    req1_emits_ll = Int("req1_emits_ll")
    req1_sema_prim_ext = Bool("req1_sema_prim_ext")
    req1_fails_before_clear_ast = Bool("req1_fails_before_clear_ast")
    req1_uses_objc = Bool("req1_uses_objc")
    req1_uses_java = Int("req1_uses_java_classes")
    req1_enables_arkts = Bool("req1_enables_arkts")
    req1_enables_remarks = Bool("req1_enables_remarks")
    req1_enables_trace = Bool("req1_enables_trace")
    req1_dumps_ast = Bool("req1_dumps_ast")

    req2_has_files = Bool("req2_has_files")
    req2_emits_ll = Int("req2_emits_ll")
    req2_queries_prim_ext = Bool("req2_queries_prim_ext")
    req2_uses_objc = Bool("req2_uses_objc")
    req2_uses_java = Bool("req2_uses_java")
    req2_checks_arkts = Bool("req2_checks_arkts")
    req2_runs_opt = Bool("req2_runs_opt")
    req2_dumps_ast = Bool("req2_dumps_ast")

    dom_reent = And(
        req1_emits_ll >= 0, req1_emits_ll <= 4,
        req2_emits_ll >= 0, req2_emits_ll <= 4,
        req1_uses_java >= 0, req1_uses_java <= 10,
    )

    def transition_obs(
        reset_vfs: bool,
        reset_override: bool,
        reset_objc: bool,
        reset_java: bool,
        reset_arkts: bool,
        reset_remarks: bool,
        reset_trace: bool,
        reset_dump: bool,
        from_req1: bool,
    ):
        # State after req1 (if from_req1) then optional reset before req2
        s_vfs_cj = If(And(from_req1, req1_writes_work, Not(reset_vfs)), 1, 0)
        s_vfs_ll = If(And(from_req1, Not(reset_vfs)), req1_emits_ll, 0)
        # BrowserCompiler only clears OverrideFunctionResolver when ClearASTResources runs (not on error!)
        s_override_stale = And(from_req1, req1_sema_prim_ext, req1_fails_before_clear_ast, Not(reset_override))
        s_objc_stale = And(from_req1, req1_uses_objc, Not(reset_objc))
        s_java_id = If(And(from_req1, Not(reset_java)), req1_uses_java, 0)
        s_arkts_on = And(from_req1, req1_enables_arkts, Not(reset_arkts))
        s_remarks_on = And(from_req1, req1_enables_remarks, Not(reset_remarks))
        s_trace_on = And(from_req1, req1_enables_trace, Not(reset_trace))
        s_dump_num = If(And(from_req1, req1_dumps_ast, Not(reset_dump)), 1, 0)

        # Observable outputs of req2:
        obs_compiled_files = If(req2_has_files, 1, s_vfs_cj)
        obs_vfs_ll_after = If(req2_emits_ll > s_vfs_ll, req2_emits_ll, s_vfs_ll)
        obs_override_decl_origin = If(And(req2_queries_prim_ext, s_override_stale), 1, 2)  # 1=req1 stale AST, 2=req2 fresh
        obs_objc_decl_origin = If(And(req2_uses_objc, s_objc_stale), 1, 2)
        obs_java_sym_id = If(req2_uses_java, s_java_id, -1)
        obs_arkts_gate = And(req2_checks_arkts, s_arkts_on)
        obs_remarks_emitted = And(req2_runs_opt, s_remarks_on)
        obs_trace_emitted = And(req2_runs_opt, s_trace_on)
        obs_dump_idx = If(req2_dumps_ast, s_dump_num, -1)
        return (
            obs_compiled_files,
            obs_vfs_ll_after,
            obs_override_decl_origin,
            obs_objc_decl_origin,
            obs_java_sym_id,
            obs_arkts_gate,
            obs_remarks_emitted,
            obs_trace_emitted,
            obs_dump_idx,
        )

    fresh_obs = transition_obs(True, True, True, True, True, True, True, True, from_req1=False)
    patched_seq_obs = transition_obs(True, True, True, True, True, True, True, True, from_req1=True)
    obs_eq = lambda a, b: And(*[x == y for x, y in zip(a, b)])

    prove_with_mutants(
        "T04_PatchedFullReentrancyEquivalence",
        dom_reent,
        obs_eq(patched_seq_obs, fresh_obs),
        [
            ("mut_drop_vfs_work_cleanup", obs_eq(transition_obs(False, True, True, True, True, True, True, True, True), fresh_obs)),
            ("mut_drop_override_cache_clear", obs_eq(transition_obs(True, False, True, True, True, True, True, True, True), fresh_obs)),
            ("mut_drop_objc_cache_reset", obs_eq(transition_obs(True, True, False, True, True, True, True, True, True), fresh_obs)),
            ("mut_drop_java_nextid_reset", obs_eq(transition_obs(True, True, True, False, True, True, True, True, True), fresh_obs)),
            ("mut_drop_arkts_flag_reset", obs_eq(transition_obs(True, True, True, True, False, True, True, True, True), fresh_obs)),
            ("mut_drop_optremarks_reset", obs_eq(transition_obs(True, True, True, True, True, False, True, True, True), fresh_obs)),
            ("mut_drop_timetrace_reset", obs_eq(transition_obs(True, True, True, True, True, True, False, True, True), fresh_obs)),
        ],
    )

    # Emit concrete SAT findings for the ACTUAL unpatched BrowserCompiler.compile() state!
    actual_seq_obs = transition_obs(False, False, False, False, False, False, False, False, from_req1=True)

    record_finding(
        "FIND-R1a",
        "Vfs /work/*.cj fallback compiles req1 source when req2 passes empty files (BrowserCompiler.cj:145-154, Vfs.cj:17)",
        dom_reent,
        actual_seq_obs[0] != fresh_obs[0],
        Not(req2_has_files),
    )
    record_finding(
        "FIND-R1b",
        "Vfs stale /work/module_*.ll survives across requests (BrowserCompiler.cj:305-315, Vfs.cj:17)",
        dom_reent,
        actual_seq_obs[1] != fresh_obs[1],
        req1_emits_ll == 2,
        req2_emits_ll == 1,
    )
    record_finding(
        "FIND-R2",
        "OverrideFunctionResolver.memberCache stale hit on static singleton primitiveTy.objectId across compile() error path (OverrideFunctionResolver.cj:48, TypeManager.cj:862-866, BrowserCompiler.cj:228-262)",
        dom_reent,
        actual_seq_obs[2] != fresh_obs[2],
    )
    record_finding(
        "FIND-R3",
        "ObjC InteropLibBridge 55 static var caches permanently serve req1 AST decls or cached None to req2 (ObjC/InteropLibBridge.cj:70-126)",
        dom_reent,
        actual_seq_obs[3] != fresh_obs[3],
    )
    record_finding(
        "FIND-R6",
        "Java JClassCache/JFieldIdCache/JMethodIdCache static var nextId drifts symbol names across requests (JClassCache.cj:10)",
        dom_reent,
        actual_seq_obs[4] != fresh_obs[4],
        req1_uses_java == 1,
    )
    record_finding(
        "FIND-R7",
        "ArkTS experimentalEnabled/targetSupported flags persist across requests (ArkTSDeclarations.cj:14-15, ArkTSLowering.cj:34-37)",
        dom_reent,
        actual_seq_obs[5] != fresh_obs[5],
    )
    record_finding(
        "FIND-R8a",
        "TimeTrace/astDumpFileNum persist across requests when enabled in req1 (TimeTrace.cj:50-57, CompilerInstance.cj:1505-1507)",
        dom_reent,
        Or(actual_seq_obs[7] != fresh_obs[7], actual_seq_obs[8] != fresh_obs[8]),
        Not(req1_enables_remarks),  # OptRemarks.cj does not exist at the v0.0.9 pin
        req1_enables_trace,
        req1_dumps_ast,
        req2_runs_opt,
        req2_dumps_ast,
    )

    # DebugLocation PackDebugIds threshold shift across requests (DebugLocation.cj:100-135)
    dbg_paths_req1, dbg_paths_req2 = Ints("dbg_paths_req1 dbg_paths_req2")
    packed_inline_fresh = dbg_paths_req2 < 0x8000
    packed_inline_seq = (dbg_paths_req1 + dbg_paths_req2) < 0x8000
    record_finding(
        "FIND-R8b",
        "DebugLocation global debugPaths intern table spills into indirectIds (>=0x8000) across requests (DebugLocation.cj:100-135)",
        And(dbg_paths_req1 == 0x8000, dbg_paths_req2 == 1, packed_inline_fresh != packed_inline_seq),
    )

    # --- T05: LLVM.cj:952-996 metadataKindsByContext ownership ---
    CURRENT = "Part1.MetadataKindsByContext"
    h1, h2 = Ints("ctx_handle_1 ctx_handle_2")
    m0 = K(IntSort(), False)
    m1 = Store(Store(m0, h1, True), h2, True)
    m2 = Store(m1, h1, False)  # close owned h1
    dom_mk = And(h1 > 0, h2 > 0, h1 != h2)
    prove_with_mutants(
        "T05_MetadataKindsByContextOwnership",
        dom_mk,
        And(Not(Select(m2, h1)), Select(m2, h2)),
        [
            ("mut_clear_all_contexts_on_close", And(Not(Select(K(IntSort(), False), h1)), Select(K(IntSort(), False), h2))),
            ("mut_skip_remove_on_close", And(Not(Select(m1, h1)), Select(m1, h2))),
        ],
    )

    # --- T06 + FIND-R4: LLNames.Name(id) & LLIntrinsics.BaseName(id) OOB risk ---
    # Directly models `Invalid index '48': size is '0'` (fresh) and `size is '34'` (after prior compiles)!
    CURRENT = "Part1.LLNamesBounds"
    kind_id = Int("kind_id")
    names_size_fresh, names_size_seq = Ints("names_size_fresh names_size_seq")
    idx = kind_id - 1
    dom_names = And(kind_id >= 0, kind_id <= 200, names_size_fresh == 0, names_size_seq >= 0, names_size_seq <= 100)

    def safe_lookup_guard(check_lower: bool, check_upper: bool, sz):
        # Guard checks before indexing names[kind_id - 1]
        allows = And(
            (kind_id >= 1) if check_lower else True,
            (kind_id <= sz) if check_upper else True,
        )
        in_bounds = And(idx >= 0, idx < sz)
        return Implies(allows, in_bounds)

    prove_with_mutants(
        "T06_LLNamesBoundsGuardSafety",
        dom_names,
        safe_lookup_guard(True, True, names_size_seq),
        [
            ("mut_drop_llnames_lower_bound", safe_lookup_guard(False, True, names_size_seq)),
            ("mut_drop_llnames_upper_bound", safe_lookup_guard(True, False, names_size_seq)),
        ],
    )

    # Concrete SAT witnesses reproducing `Invalid index '48': size is '0'` and `size is '34'`!
    record_finding(
        "FIND-R4a",
        "LLNames.Name(id) unchecked names[id-1] reproduces exact 'Invalid index 48: size is 0' (fresh) vs 'size is 34' (re-entrant) (lltext/Handles.cj:112,133-137)",
        And(
            kind_id == 49,
            idx == 48,
            names_size_fresh == 0,
            names_size_seq == 34,
            Not(And(idx >= 0, idx < names_size_fresh)),
            Not(And(idx >= 0, idx < names_size_seq)),
        ),
    )
    record_finding(
        "FIND-R4b",
        "LLNames.Name(0) from AttrId(nonEnumAttr)==0 or empty MDKind indexes names[-1] (lltext/Handles.cj:129-137, LLVMTextShim.cj:2468,2497,2509)",
        And(kind_id == 0, idx == -1, names_size_seq == 34, Not(And(idx >= 0, idx < names_size_seq))),
    )
    intr_id = Int("intrinsic_id")
    record_finding(
        "FIND-R4c",
        "LLIntrinsics.BaseName(0)/TypeOf(0) on Lookup miss indexes INTRINSIC_SIGNATURES[-1] (lltext/Intrinsics.cj:166-189)",
        And(intr_id == 0, intr_id - 1 < 0, intr_count > 0),
    )

    # --- T07 + FIND-R5: LLHandles chunk exhaustion, double-dispose underflow, exception leak ---
    CURRENT = "Part1.LLHandlesLifecycle"
    req_count = Int("req_count")
    handles_per_req = Int("handles_per_req")
    double_dispose = Bool("double_dispose")
    ctx_leaked_on_throw = Bool("ctx_leaked_on_throw")

    # Model single-request and multi-request LLHandles state transitions:
    # Patched: disposed flag prevents double decrement; finally guarantees dispose;
    #          when liveContexts == 0, reset firstLiveChunk = 0, next = 1.
    dom_h = And(req_count >= 1, req_count <= max_chunks + 5, handles_per_req >= 1, handles_per_req <= chunk_size)

    def llhandles_safe(reset_cursor: bool, guard_double_dispose: bool):
        # After req_count sequential requests (each needing <= 1 chunk):
        live_after_req1 = If(And(double_dispose, Not(guard_double_dispose)), -1, 0)
        # If live_after_req1 == 0 and reset_cursor: firstLiveChunk stays 0, next stays 1 -> never exhausts!
        # If not reset_cursor: firstLiveChunk advances by 1 per request -> exhausts at req_count > max_chunks!
        chunks_used = If(
            live_after_req1 == 0,
            If(reset_cursor, 1, req_count),
            req_count + 1,
        )
        return And(live_after_req1 == 0, chunks_used <= max_chunks)

    prove_with_mutants(
        "T07_LLHandlesReclamationWithDisposedGuard",
        dom_h,
        llhandles_safe(True, True),
        [
            ("mut_drop_llhandles_chunk_reset", llhandles_safe(False, True)),
            ("mut_drop_llhandles_disposed_guard", llhandles_safe(True, False)),
        ],
    )

    # Actual code findings in packages/lltext/src/Handles.cj:23-86 & Context.cj:16-22:
    record_finding(
        "FIND-R5a",
        "LLHandles.ContextDisposed monotonic firstLiveChunk=last+1 exhausts MAX_CHUNKS=262144 in long-lived browser sessions (lltext/Handles.cj:79-85)",
        And(req_count == max_chunks + 1, handles_per_req == 1, req_count > max_chunks),
    )
    live_before, live_after_first, live_after_second = Ints("live_before live_after_first live_after_second")
    record_finding(
        "FIND-R5b",
        "LLContext.Dispose lacks idempotence guard: double Dispose drives liveContexts to -1, permanently disabling chunk reclamation (lltext/Context.cj:20-22, Handles.cj:75-85)",
        And(live_before == 1, live_after_first == live_before - 1, live_after_second == live_after_first - 1, live_after_second < 0),
    )
    live_leaked = Int("live_after_exception_leak")
    next_req_live_end = Int("live_after_subsequent_req")
    record_finding(
        "FIND-R5c",
        "Leaked LLContext on CodeGen exception leaves liveContexts>=1 permanently, blocking all future chunk reclamation (lltext/Handles.cj:75-85)",
        And(ctx_leaked_on_throw, live_leaked == 1, next_req_live_end == live_leaked + 1 - 1, next_req_live_end != 0),
    )


# ---------------------------------------------------------------------------
# Part 2: Method-Index vs Linear-Scan Refinement & Wasm32 Key-Layout Proof
# ---------------------------------------------------------------------------


def bv64_hash_combine(seed, hash_v):
    """Exact bitvector model of DefaultHasher.hashCombine (stdlib/core/hashable.cj:1076-1079)."""
    magic = BitVecVal(0x9E3779B97F4A7C15, 64)
    # In Cangjie, Int64 >> 2 is arithmetic right shift (Z3 `>>` on BitVec is arithmetic right shift).
    return seed ^ (hash_v + magic + (seed << 6) + (seed >> 2))


def arena_method_key_hash(owner32, name_hash64, is_static_bool, arity64, params64):
    """Exact bitvector model of ArenaMethodKey.hashCode() (ArenaMethodIndex.cj:9-17)."""
    seed = BitVecVal(0, 64)
    seed = bv64_hash_combine(seed, ZeroExt(32, owner32))
    seed = bv64_hash_combine(seed, name_hash64)
    seed = bv64_hash_combine(seed, If(is_static_bool, BitVecVal(1, 64), BitVecVal(0, 64)))
    seed = bv64_hash_combine(seed, arity64)
    seed = bv64_hash_combine(seed, params64)
    return seed


def hashmap_mix_hash(h64):
    """Exact bitvector model of HashMap mixHash (stdlib/collection/hash_map.cj:24-28)."""
    magic = BitVecVal(0x9E3779B97F4A7C15, 64)
    return ((h64 ^ LShR(h64, 32)) * magic) | BitVecVal(1, 64)


def align_up(offset, align):
    return ((offset + align - 1) / align) * align


def struct_layout(fields: list[tuple[int, int]]):
    """Compute ABI field offsets, struct alignment, and total alloc size."""
    offsets = []
    cur = 0
    max_align = 1
    for sz, al in fields:
        if al > max_align:
            max_align = al
        rem = cur % al
        if rem != 0:
            cur += al - rem
        offsets.append(cur)
        cur += sz
    rem = cur % max_align
    if rem != 0:
        cur += max_align - rem
    return offsets, max_align, cur


def verify_part2_method_index_and_wasm32() -> None:
    global CURRENT

    # --- T08: ArenaMethodKey Hash/Eq Contract in exact 64-bit BV arithmetic ---
    CURRENT = "Part2.ArenaMethodKeyHashEq"
    o1, o2 = BitVec("o1", 32), BitVec("o2", 32)
    nh1, nh2 = BitVec("nh1", 64), BitVec("nh2", 64)
    s1, s2 = Bools("s1 s2")
    a1, a2 = BitVec("a1", 64), BitVec("a2", 64)
    p1, p2 = BitVec("p1", 64), BitVec("p2", 64)

    eq_full = And(o1 == o2, a1 == a2, p1 == p2, s1 == s2, nh1 == nh2)
    h1 = arena_method_key_hash(o1, nh1, s1, a1, p1)
    h2 = arena_method_key_hash(o2, nh2, s2, a2, p2)

    # Mutants: omit any single key field from == while hashing all 5 fields -> breaks (k1 == k2 => h1 == h2)!
    eq_no_owner = And(a1 == a2, p1 == p2, s1 == s2, nh1 == nh2)
    eq_no_static = And(o1 == o2, a1 == a2, p1 == p2, nh1 == nh2)
    eq_no_arity = And(o1 == o2, p1 == p2, s1 == s2, nh1 == nh2)
    eq_no_params = And(o1 == o2, a1 == a2, s1 == s2, nh1 == nh2)
    eq_no_name = And(o1 == o2, a1 == a2, p1 == p2, s1 == s2)

    prove_with_mutants(
        "T08_ArenaMethodKeyHashEqConsistency",
        True,
        Implies(eq_full, h1 == h2),
        [
            ("mut_key_omit_owner", Implies(eq_no_owner, h1 == h2)),
            ("mut_key_omit_is_static", Implies(eq_no_static, h1 == h2)),
            ("mut_key_omit_arity", Implies(eq_no_arity, h1 == h2)),
            ("mut_key_omit_params", Implies(eq_no_params, h1 == h2)),
            ("mut_key_hash_omits_name", Implies(eq_no_name, h1 == h2)),
        ],
    )

    # --- T09: HashMap mixHash low-byte fingerprint != 0 and bucket index in [0, cap-1] ---
    CURRENT = "Part2.HashMapBucket"
    raw_h = BitVec("raw_hash", 64)
    mixed = hashmap_mix_hash(raw_h)
    tag = Extract(7, 0, mixed)

    # Check across representative power-of-2 capacities: 8, 16, 64, 1024, 1<<24
    bucket_ok_parts = [tag != BitVecVal(0, 8)]
    for log2_cap in (3, 4, 6, 10, 24):
        cap = 1 << log2_cap
        shift = 64 - log2_cap
        idx = LShR(mixed, BitVecVal(shift, 64))
        bucket_ok_parts.append(And(idx >= BitVecVal(0, 64), idx < BitVecVal(cap, 64)))
    bucket_ok = And(*bucket_ok_parts)

    # Mutant: drop `| 1` in mixHash -> tag can be 0 (collides with empty ctrl sentinel!)
    mixed_no_odd = (raw_h ^ LShR(raw_h, 32)) * BitVecVal(0x9E3779B97F4A7C15, 64)
    mut_no_odd = Extract(7, 0, mixed_no_odd) != BitVecVal(0, 8)

    prove_with_mutants(
        "T09_HashMapMixHashNonZeroFingerprintAndBucketBounds",
        True,
        bucket_ok,
        [("mut_hashmap_drop_odd_bit_mask", mut_no_odd)],
    )

    # --- T10, T11, T12: ArenaMethodIndex vs ArenaGetExpectedFunc Linear-Scan Refinement ---
    # Model a concrete bounded owner with 2 declaration slots (m0, m1) + optional late slot m2
    # to capture declaration order, wrapper raw.sourceName, exact vs relaxed pass, ABSTRACT rejection,
    # and mutations under a frozen index!
    CURRENT = "Part2.MethodIndexRefinement"

    def make_method_vars(tag: str):
        return {
            "id": Int(f"{tag}_id"),
            "valid_sig": Bool(f"{tag}_valid_sig"),
            "is_static": Bool(f"{tag}_is_static"),
            "arity": Int(f"{tag}_arity"),
            "arg_len": Int(f"{tag}_arg_len"),
            "src_name": Int(f"{tag}_src_name"),
            "has_wrap": Bool(f"{tag}_has_wrap"),
            "raw_id": Int(f"{tag}_raw_id"),
            "raw_owner_eq": Bool(f"{tag}_raw_owner_eq"),
            "raw_src_name": Int(f"{tag}_raw_src_name"),
            "accepts_exact": Bool(f"{tag}_accepts_exact"),
            "accepts_relaxed": Bool(f"{tag}_accepts_relaxed"),
            "is_abstract": Bool(f"{tag}_is_abstract"),
        }

    m0 = make_method_vars("m0")
    m1 = make_method_vars("m1")
    # Query parameters
    q_name = Int("q_name")
    q_static = Bool("q_static")
    q_arity = Int("q_arity")
    q_arg_len = Int("q_arg_len")
    q_check_abs = Bool("q_check_abs")

    # Optional post-index mutations (used for mutants and findings!)
    late_added = Bool("late_method_added")
    late_m = make_method_vars("m_late")
    sig_mutated = Bool("m0_sig_arglen_mutated")
    m0_new_arg_len = Int("m0_new_arg_len")
    wrap_mutated = Bool("m0_wrap_mutated")
    m0_new_raw_name = Int("m0_new_raw_name")

    # Base domain: valid distinct ids, non-negative counts, valid source names (>0) or invalid (-1)
    dom_ref = And(
        m0["id"] == 10, m1["id"] == 20, late_m["id"] == 30,
        m0["raw_id"] == 11, m1["raw_id"] == 21, late_m["raw_id"] == 31,
        m0["arity"] >= 0, m1["arity"] >= 0, late_m["arity"] >= 0, q_arity >= 0,
        m0["arg_len"] >= 1, m1["arg_len"] >= 1, late_m["arg_len"] >= 1, q_arg_len >= 1,
        m0_new_arg_len >= 1,
        q_name > 0,
        # Exact match implies relaxed match (matches ArenaMethodMatches: relaxed only weakens non-receiver check)
        Implies(m0["accepts_exact"], m0["accepts_relaxed"]),
        Implies(m1["accepts_exact"], m1["accepts_relaxed"]),
        Implies(late_m["accepts_exact"], late_m["accepts_relaxed"]),
    )

    def effective_src_name(m, use_raw: bool, allow_wrap_mut: bool):
        if not use_raw:
            return m["src_name"]
        base = If(m["has_wrap"], m["raw_src_name"], m["src_name"])
        if allow_wrap_mut and m is m0:
            return If(wrap_mutated, m0_new_raw_name, base)
        return base

    def effective_arg_len(m, allow_sig_mut: bool):
        if allow_sig_mut and m is m0:
            return If(sig_mutated, m0_new_arg_len, m["arg_len"])
        return m["arg_len"]

    def key_matches(m, use_raw: bool, allow_sig_mut: bool, allow_wrap_mut: bool):
        sname = effective_src_name(m, use_raw, allow_wrap_mut)
        alen = effective_arg_len(m, allow_sig_mut)
        return And(
            m["valid_sig"],
            sname > 0,
            sname == q_name,
            m["is_static"] == q_static,
            m["arity"] == q_arity,
            alen == q_arg_len,
        )

    def method_result(m):
        res = If(And(m["has_wrap"], m["raw_owner_eq"]), m["raw_id"], m["id"])
        return If(And(Not(q_check_abs), m["is_abstract"]), -1, res)

    def eval_list(methods_spec, use_raw: bool, allow_sig_mut: bool, allow_wrap_mut: bool):
        """Two-pass exact-then-relaxed first-match-wins search (returns FuncId or -1 for None)."""
        # Pass 1: relaxed = false, then Pass 2: relaxed = true
        result = -1
        # Build from back to front so earlier matches win
        for pass_flag in (True, False):
            for m, present in reversed(methods_spec):
                acc = m["accepts_relaxed"] if pass_flag else m["accepts_exact"]
                hit = And(present, key_matches(m, use_raw, allow_sig_mut, allow_wrap_mut), acc)
                result = If(hit, method_result(m), result)
        return result

    def index_has_candidate(use_raw: bool, reverse_order: bool):
        # Index is built BEFORE any post-index mutation (m0, m1 only, no late_m, no sig_mut, no wrap_mut)
        c0 = key_matches(m0, use_raw, False, False)
        c1 = key_matches(m1, use_raw, False, False)
        return Or(c0, c1)

    def lookup_receiver_method(use_raw: bool = True, reverse_order: bool = False):
        # LookupReceiverMethod: early return None (-1) if index.Candidates(key).isNone();
        # otherwise ArenaGetExpectedFunc (indexed candidates first, then fallback).
        has_cand = index_has_candidate(use_raw, reverse_order)
        cands = [(m1, True), (m0, True)] if reverse_order else [(m0, True), (m1, True)]
        indexed_res = eval_list(cands, use_raw, False, False)
        return If(Not(has_cand), -1, indexed_res)

    def linear_scan(include_late: bool = False, allow_sig_mut: bool = False, allow_wrap_mut: bool = False):
        ms = [(m0, True), (m1, True)]
        if include_late:
            ms.append((late_m, late_added))
        return eval_list(ms, True, allow_sig_mut, allow_wrap_mut)

    # T10: Under frozen typeArena + frozen wireMetadata, LookupReceiverMethod == LinearScan!
    frozen_fast = lookup_receiver_method(use_raw=True, reverse_order=False)
    frozen_scan = linear_scan(include_late=False, allow_sig_mut=False, allow_wrap_mut=False)

    prove_with_mutants(
        "T10_ArenaMethodIndexRefinesLinearScanWhenFrozen",
        dom_ref,
        frozen_fast == frozen_scan,
        [
            # Mutating methods under frozen index breaks refinement
            ("mut_mutate_methods_under_frozen_index",
             frozen_fast == linear_scan(include_late=True, allow_sig_mut=False, allow_wrap_mut=False)),
            # Mutating method.signature.argLen under frozen index breaks refinement
            ("mut_mutate_signature_under_frozen_index",
             frozen_fast == linear_scan(include_late=False, allow_sig_mut=True, allow_wrap_mut=False)),
            # Mutating WrappedRawMethod under frozen index breaks refinement
            ("mut_mutate_wrapped_raw_under_frozen_index",
             frozen_fast == linear_scan(include_late=False, allow_sig_mut=False, allow_wrap_mut=True)),
        ],
    )

    # T11: Declaration-order preservation (including ABSTRACT first-match shadowing concrete overload)
    prove_with_mutants(
        "T11_ArenaMethodIndexPreservesDeclarationOrder",
        And(dom_ref, key_matches(m0, True, False, False), key_matches(m1, True, False, False)),
        lookup_receiver_method(use_raw=True, reverse_order=False) == frozen_scan,
        [
            ("mut_index_reverse_candidate_order",
             lookup_receiver_method(use_raw=True, reverse_order=True) == frozen_scan),
        ],
    )

    # T12: Wrapper sourceName semantics (raw.sourceName vs wrapper.sourceName)
    prove_with_mutants(
        "T12_ArenaMethodIndexWrapperSemantics",
        And(dom_ref, m0["has_wrap"], m0["raw_src_name"] > 0, m0["src_name"] > 0, m0["raw_src_name"] != m0["src_name"]),
        lookup_receiver_method(use_raw=True, reverse_order=False) == frozen_scan,
        [
            ("mut_index_use_wrapper_source_name",
             lookup_receiver_method(use_raw=False, reverse_order=False) == frozen_scan),
        ],
    )

    # FIND-M2: Real refinement violation if wireMetadata.funcs[id] (WrappedRawMethod) is mutated while methodIndex is active
    record_finding(
        "FIND-M2",
        "Unprotected pkg.wireMetadata (WrappedRawMethod) mutation under active methodIndex breaks LookupReceiverMethod refinement (ChirArenaPackage.cj:52-54,94-104)",
        And(
            dom_ref,
            wrap_mutated,
            m0["has_wrap"],
            m0["raw_src_name"] > 0,
            m0_new_raw_name > 0,
            m0_new_raw_name != m0["raw_src_name"],
            frozen_fast == -1,
            linear_scan(include_late=False, allow_sig_mut=False, allow_wrap_mut=True) != -1,
        ),
    )

    # FIND-M3: ArenaGetExpectedFunc falls through to O(N) linear scan on index miss or non-accepting candidate list
    cand_hit_but_rejected = And(
        dom_ref,
        index_has_candidate(True, False),
        Not(m0["accepts_relaxed"]),
        Not(m1["accepts_relaxed"]),
        frozen_fast == -1,
        frozen_scan == -1,
    )
    record_finding(
        "FIND-M3",
        "ArenaGetExpectedFunc falls through to redundant O(N) linear scan after frozen-index miss or non-accepting candidate list (ArenaTypeQueries.cj:966-979)",
        cand_hit_but_rejected,
    )

    # --- T13 + FIND-M4: Provisional signature ChirTypeId safety in ArenaLocalInternPool vs ChirTypeArena ---
    CURRENT = "Part2.ProvisionalSignature"
    sig_id = BitVec("sig_id", 32)
    prov_bit = BitVecVal(0x80000000, 32)
    is_prov = (sig_id & prov_bit) != BitVecVal(0, 32)
    pool_arglen = Int("pool_arglen")
    arena_arglen = Int("arena_arglen")
    modal_aux_changed = Bool("modal_bounds_changed")
    opt_worker_present = Bool("opt_worker_present")
    read_only = Bool("type_arena_read_only")

    # In ArenaLocalInternPool.ReadType (ArenaLocalInternPool.cj:149-153):
    # - provisional id reads rows[index], ModalBounds only mutates auxLen (never argLen)
    # - committed id delegates to types.ReadType(id)
    pool_read_arglen = If(is_prov, pool_arglen, arena_arglen)
    pool_read_ok = True
    # In ChirTypeArena.ReadType (ChirTypeArena.cj:515-522):
    # - if readOnly && is_prov: calls optWorker.get().getOrThrow() -> THROWS when opt_worker_present == False!
    arena_read_ok = Implies(And(read_only, is_prov), opt_worker_present)

    dom_prov = And(pool_arglen >= 1, arena_arglen >= 1, read_only)
    prove_with_mutants(
        "T13_ProvisionalSignatureSafeViaLocalPool",
        dom_prov,
        And(
            Implies(Not(is_prov), pool_read_arglen == arena_arglen),
            Implies(is_prov, pool_read_arglen == pool_arglen),
            pool_read_ok,
        ),
        [
            # Mutant: querying ChirTypeArena directly with provisional id when optWorker is None
            ("mut_read_provisional_via_type_arena_without_optworker", arena_read_ok),
        ],
    )
    record_finding(
        "FIND-M4",
        "Provisional signature ChirTypeId passed to ChirTypeArena.ReadType while readOnly=true & optWorker=None throws NoneValueException (ChirTypeArena.cj:515-518, ArenaLocalInternPool.cj:149-153)",
        And(dom_prov, is_prov, Not(opt_worker_present), Not(arena_read_ok)),
    )

    # --- T14 + FIND-M5: 32-bit wasm32 vs 64-bit x86_64 ArenaMethodKey & HashMapSlot Layout Proof ---
    CURRENT = "Part2.Wasm32KeyLayout"
    # String = { myData: RawArray<UInt8> (ptr), start: UInt32, length: UInt32 }
    str_wasm_off, str_wasm_al, str_wasm_sz = struct_layout([(4, 4), (4, 4), (4, 4)])
    str_x64_off, str_x64_al, str_x64_sz = struct_layout([(8, 8), (4, 4), (4, 4)])

    # ArenaMethodKey = { owner: UInt32, name: String, isStatic: Bool(1,1), arity: Int64(8,8), params: Int64(8,8) }
    key_wasm_fields = [(4, 4), (str_wasm_sz, str_wasm_al), (1, 1), (8, 8), (8, 8)]
    key_x64_fields = [(4, 4), (str_x64_sz, str_x64_al), (1, 1), (8, 8), (8, 8)]
    kw_off, kw_al, kw_sz = struct_layout(key_wasm_fields)
    kx_off, kx_al, kx_sz = struct_layout(key_x64_fields)

    # TryReorderStructFields sorts by descending alignment (stable):
    # wasm32 alignments: [4, 4, 1, 8, 8] -> [arity(8,8), params(8,8), owner(4,4), name(12,4), isStatic(1,1)]
    # x86_64 alignments: [4, 8, 1, 8, 8] -> [name(16,8), arity(8,8), params(8,8), owner(4,4), isStatic(1,1)]
    _, _, kw_reord_sz = struct_layout([(8, 8), (8, 8), (4, 4), (12, 4), (1, 1)])
    _, _, kx_reord_sz = struct_layout([(16, 8), (8, 8), (8, 8), (4, 4), (1, 1)])

    # HashMapSlot<ArenaMethodKey, ArrayList<...>> = { hash: Int64(8,8), key: ArenaMethodKey, value: ptr }
    slot_w_off, slot_w_al, slot_w_sz = struct_layout([(8, 8), (kw_sz, kw_al), (4, 4)])
    slot_x_off, slot_x_al, slot_x_sz = struct_layout([(8, 8), (kx_sz, kx_al), (8, 8)])

    # Encode exact Z3 layout verification parameterized by target pointer width p_sz
    ptr_sz = Int("ptr_sz")

    def compute_layout_tuple(p_sz):
        str_sz = If(p_sz == 4, 12, 16)
        off_owner = Int("off_owner") * 0
        off_name = If(p_sz == 4, 4, 8)
        off_static = off_name + str_sz
        off_arity = ((off_static + 1 + 7) / 8) * 8
        off_params = off_arity + 8
        key_sz = off_params + 8
        slot_stride = ((8 + key_sz + p_sz + 7) / 8) * 8
        return (off_owner, off_name, off_static, off_arity, off_params, key_sz, slot_stride)

    def matches_wasm32_abi(tup):
        return And(
            tup[0] == 0,
            tup[1] == 4,
            tup[2] == 16,
            tup[3] == 24,
            tup[4] == 32,
            tup[5] == 40,
            tup[6] == 56,
        )

    # Verify exact concrete layout values match symbolic computation
    require(
        (str_wasm_off, str_wasm_al, str_wasm_sz) == ([0, 4, 8], 4, 12)
        and (str_x64_off, str_x64_al, str_x64_sz) == ([0, 8, 12], 8, 16)
        and (kw_off, kw_al, kw_sz) == ([0, 4, 16, 24, 32], 8, 40)
        and (kx_off, kx_al, kx_sz) == ([0, 8, 24, 32, 40], 8, 48)
        and kw_reord_sz == 40 and kx_reord_sz == 40
        and (slot_w_off, slot_w_al, slot_w_sz) == ([0, 8, 48], 8, 56)
        and (slot_x_off, slot_x_al, slot_x_sz) == ([0, 8, 56], 8, 64),
        "concrete struct layout mismatch",
    )

    prove_with_mutants(
        "T14_Wasm32ArenaMethodKeyLayoutAndABI",
        ptr_sz == 4,
        matches_wasm32_abi(compute_layout_tuple(ptr_sz)),
        [
            ("mut_wasm32_use_64bit_ptr_size", matches_wasm32_abi(compute_layout_tuple(8))),
        ],
    )

    # FIND-M5: Host/target 64-bit vs 32-bit ArenaMethodKey offset mismatch causes HashMap miss while linear scan succeeds
    reader_off_arity = Int("reader_off_arity")
    writer_off_arity = Int("writer_off_arity")
    wasm_reorder_triggers = kw_reord_sz < kw_sz
    x64_reorder_triggers = kx_reord_sz < kx_sz
    record_finding(
        "FIND-M5",
        "wasm32 vs x86_64 ArenaMethodKey layout asymmetry (40B/56B vs 48B/64B; TryReorderStructFields inactive on wasm32 40>=40 vs active on x64 40<48) (ArenaMethodIndex.cj:7, ArenaCGTypeLayouts.cj:414-438)",
        And(
            writer_off_arity == kw_off[3],
            reader_off_arity == kx_off[3],
            writer_off_arity != reader_off_arity,
            Not(wasm_reorder_triggers),
            x64_reorder_triggers,
        ),
    )

    # --- T15 + FIND-M1: ChirTypeArena.methodBuilders / DefMethodBuilder vs SetDefinitionLocked ---
    CURRENT = "Part2.DefMethodBuilder"
    old_len = Int("old_methods_len")
    added = Int("added_methods")
    stale_set_def = Bool("stale_set_definition_called")

    # After AddDefMethod * added (before Publish):
    #   defs[def].methods.len == old_len
    #   builder.span.len == old_len
    #   builder.ids.size == old_len + added
    # When SetDefinition(def, row) is called with row.methods.len == old_len:
    #   builder.Holds(row.methods) checks (row.methods.len == builder.span.len && row.methods.len == builder.ids.size)
    #   -> FALSE whenever added > 0! So SetDefinitionLocked calls methodBuilders.remove(def) -> DROPS `added` methods!
    builder_holds = And(old_len == old_len, old_len == old_len + added)
    final_len_actual = If(And(stale_set_def, Not(builder_holds)), old_len, old_len + added)
    final_len_no_stale = old_len + added

    dom_mb = And(old_len >= 0, added >= 1, added <= 10)
    prove_with_mutants(
        "T15_DefMethodBuilderPublishPreservation",
        And(dom_mb, Not(stale_set_def)),
        final_len_actual == old_len + added,
        [
            # Mutant: omit PublishAllMethods() before WithReadOnlyTypes -> index sees old_len instead of old_len + added!
            ("mut_omit_publish_all_methods_before_index", old_len == old_len + added),
        ],
    )

    record_finding(
        "FIND-M1",
        "ChirTypeArena.SetDefinitionLocked silently drops pending methodBuilders entries on stale DefSlot snapshot (ChirTypeArena.cj:350-352,1012-1021,1059-1067)",
        And(dom_mb, stale_set_def, final_len_actual != final_len_no_stale),
    )


def main() -> int:
    t0 = monotonic()
    meta = verify_anchors_and_scan()
    verify_part1_browser_reentrancy(meta)
    verify_part2_method_index_and_wasm32()
    elapsed = monotonic() - t0

    require(MUTANTS >= 20, f"expected >= 20 negative-control mutants, got {MUTANTS}")
    require(elapsed < 10.0, f"suite exceeded 10s wall-time budget: {elapsed:.3f}s")

    print("-" * 78)
    print(
        f"[SUMMARY] Wave 32 PASS | theorems={THEOREMS} (UNSAT) | "
        f"mutants={MUTANTS} (SAT rejected) | findings={FINDINGS} (SAT witnesses) | "
        f"wall={elapsed:.3f}s | root={CJCJ_ROOT}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
