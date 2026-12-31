#!/usr/bin/env python3
"""
SPEC-DRIVEN Bidirectional (Soundness + Completeness) Formal Verification Runner
Cangjie Official Spec Chapter 02 (Types) & Chapter 09 (Generics) vs cjcj compiler.

Usage:
    python3 run_spec_ch02_ch09_types_generics.py [--cjcj DIR]
    CJCJ_ROOT=/path/to/cjcj python3 run_spec_ch02_ch09_types_generics.py

Phases:
  1. Anchor validation (`anchors.json`) against `--cjcj` / `CJCJ_ROOT`.
  2. TLC formal model checking (`SpecTypesGenerics.tla` + `.cfg`) via
     `/tmp/npt_tlc_dl` (if available) — normative run + 6 negative-control runs.
  3. Independent Python BFS state-space verifier mirroring `SpecTypesGenerics.tla`
     — normative run + 6 negative-control runs (cross-checking TLC state counts).
  4. Bidirectional Z3 SMT verification (`check_spec_types_generics_smt.py`,
     timeout=15000ms) — Soundness + Completeness + compiler bug witnesses.
  5. Live source-code audit against `cjcj` reporting every verified spec mismatch
     as non-blocking `[FIND-UNSOUND]` or `[FIND-FP]` with BOTH `cangjie_spec`
     section/line citations and `cjcj` file:line citations.

Exits 0 on full pass in < 30s.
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
from typing import Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
SUITE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SUITE_DIR))

import check_spec_types_generics_smt as smt_suite  # noqa: E402

DEFAULT_CJCJ = "/root/cj_build/wt_010_cjcj"
TLC_JAVA = Path("/tmp/npt_tlc_dl/jre/bin/java")
TLC_JAR = Path("/tmp/npt_tlc_dl/tla2tools.jar")


# =============================================================================
# Phase 1: Anchor Validation
# =============================================================================
def verify_anchors(cjcj_root: Path) -> Tuple[int, int]:
    print(f"[PHASE 1] Validating anchors.json against {cjcj_root}")
    anchors_path = SUITE_DIR / "anchors.json"
    data = json.loads(anchors_path.read_text(encoding="utf-8"))
    assert data.get("suite") == "spec_ch02_ch09_types_generics", "unexpected suite name"
    anchors = data.get("anchors", [])
    assert len(anchors) >= 10, "expected >= 10 anchor files"
    total_syms = 0
    missing = []
    for entry in anchors:
        assert entry.get("repo") == "cjcj", f"bad repo in anchor: {entry}"
        rel_file = entry["file"]
        full_path = cjcj_root / rel_file
        if not full_path.is_file():
            missing.append(f"MISSING FILE: {rel_file}")
            continue
        src = full_path.read_text(encoding="utf-8", errors="replace")
        for sym in entry["symbols"]:
            total_syms += 1
            if sym not in src:
                missing.append(f"{rel_file}: symbol not found: {sym}")
    if missing:
        for m in missing:
            print(f"  [FAIL] {m}")
        raise AssertionError(f"Anchor verification failed with {len(missing)} missing items")
    print(f"  [PASS] {len(anchors)} files, {total_syms}/{total_syms} exact symbols verified")
    return len(anchors), total_syms


# =============================================================================
# Phase 2: TLC Model Checking (Normative + 6 Negative Controls)
# =============================================================================
BUG_FLAGS = [
    ("BugCovariantGeneric",     "InvSubtypeSoundness"),
    ("BugAbstractStaticBypass", "InvGenericConstraintSoundness"),
    ("BugVarianceBoxingLeak",   "InvVarianceSoundness"),
    ("BugAllowOptionSubtype",   "InvGenericConstraintSoundness"),
    ("BugUnionPolarityInvert",  "InvJoinMeetSoundness"),
    ("BugMeetNoNothing",        "InvJoinMeetCompleteness"),
    ("BugCyclicAliasAccept",    "InvCycleAndAliasSoundness"),
]

ALL_INVARIANTS = [
    "TypeInvariant",
    "InvSubtypeSoundness",
    "InvSubtypeCompleteness",
    "InvVarianceSoundness",
    "InvVarianceCompleteness",
    "InvJoinMeetSoundness",
    "InvJoinMeetCompleteness",
    "InvGenericConstraintSoundness",
    "InvGenericConstraintCompleteness",
    "InvCycleAndAliasSoundness",
    "InvCycleAndAliasCompleteness",
]


def run_tlc_once(tla_file: Path, cfg_file: Path, metadir: Path) -> Tuple[int, str]:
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


def verify_tlc() -> Dict[str, object]:
    print("[PHASE 2] TLC Formal Model Checking (SpecTypesGenerics.tla + 7 Negative Controls)")
    stats: Dict[str, object] = {"ran": False, "generated": 0, "distinct": 0, "neg_passed": 0}
    if not (TLC_JAVA.is_file() and TLC_JAR.is_file()):
        print("  [SKIP] TLC runtime not found at /tmp/npt_tlc_dl; relying on Python BFS")
        return stats

    tla_file = SUITE_DIR / "SpecTypesGenerics.tla"
    cfg_file = SUITE_DIR / "SpecTypesGenerics.cfg"

    with tempfile.TemporaryDirectory(prefix="tlc_spec_ch02_ch09_") as tmpdir:
        tmp = Path(tmpdir)
        rc, out = run_tlc_once(tla_file, cfg_file, tmp / "meta_norm")
        if rc != 0 or "Model checking completed. No error has been found." not in out:
            raise AssertionError(f"TLC normative check failed (rc={rc}):\n{out}")
        m = re.search(r"(\d+) states generated, (\d+) distinct states found", out)
        gen = int(m.group(1)) if m else 0
        dist = int(m.group(2)) if m else 0
        stats["ran"] = True
        stats["generated"] = gen
        stats["distinct"] = dist
        print(f"  [TLC PASS] Normative spec verified: {gen} states generated, {dist} distinct states")

        neg_ok = 0
        for flag, expected_inv in BUG_FLAGS:
            neg_cfg = tmp / f"neg_{flag}.cfg"
            lines = ["SPECIFICATION Spec", "CONSTANTS"]
            for other_flag, _ in BUG_FLAGS:
                val = "TRUE" if other_flag == flag else "FALSE"
                lines.append(f"    {other_flag} = {val}")
            lines.append("INVARIANTS")
            for inv in ALL_INVARIANTS:
                lines.append(f"    {inv}")
            neg_cfg.write_text("\n".join(lines) + "\n", encoding="utf-8")

            rc_n, out_n = run_tlc_once(tla_file, neg_cfg, tmp / f"meta_{flag}")
            if rc_n == 0 or f"Invariant {expected_inv} is violated." not in out_n:
                raise AssertionError(
                    f"TLC negative control {flag} did not trigger {expected_inv} (rc={rc_n}):\n{out_n}"
                )
            neg_ok += 1
            print(f"  [TLC NEG-CTRL PASS] {flag:26s} -> violated {expected_inv}")
        stats["neg_passed"] = neg_ok
    return stats


# =============================================================================
# Phase 3: Independent Python BFS Model Checker (exact mirror of TLA+ model)
# =============================================================================
CORE_TYPES = [
    "Nothing", "Int64", "String", "StructS",
    "Object", "ClassA", "ClassB", "ClassSub",
    "Iface1", "Iface2", "Any", "AliasA",
    "Box_Sub", "Box_A", "Opt_Int",
    "Tup_Sub_A", "Tup_A_Obj",
    "Fn_Obj_Sub", "Fn_A_A", "Fn_Sub_Obj",
    "Fn_Int_Int", "Fn_Str_Int", "Fn_Nothing_Int",
    "Fn_A_Int", "Fn_A_Any",
]

SUB_QUERY_TYPES = [
    "Nothing", "Int64", "StructS", "Object", "ClassA", "ClassB",
    "ClassSub", "Iface1", "Iface2", "Any", "AliasA",
    "Box_Sub", "Box_A", "Opt_Int",
]

TRANS_TYPES = [
    "Nothing", "StructS", "ClassSub", "ClassA", "AliasA",
    "Object", "Iface1", "Any",
]

VAR_QUERY_TYPES = [
    "Box_Sub", "Box_A", "Opt_Int", "Int64",
    "Tup_Sub_A", "Tup_A_Obj",
    "Fn_Obj_Sub", "Fn_A_A", "Fn_Sub_Obj",
    "Fn_Int_Int", "Fn_Str_Int", "Fn_Nothing_Int",
    "Fn_A_Int", "Fn_A_Any",
]

JM_QUERY_TYPES = [
    "Nothing", "Int64", "String", "StructS",
    "Object", "ClassA", "ClassB", "ClassSub",
    "Iface1", "Iface2", "Any", "AliasA",
    "Box_Sub", "Box_A",
    "Fn_Int_Int", "Fn_Str_Int", "Fn_Nothing_Int",
    "Tup_Sub_A", "Tup_A_Obj",
]

GENERIC_CASES = [
    "MultiBoundOk", "MultiBoundMissing", "ImplicitBoundOk", "ImplicitBoundMissing",
    "FBoundOk", "ClassChainSameOk", "ClassChainDisjointBad", "StaticConcreteOk",
    "StaticIfaceBad", "StaticAbstractBad", "StaticNothingBad", "OptionBoxConstraintBad",
]

CYCLE_ALIAS_CASES = [
    "AliasAcyclicOk", "AliasDirectCycleBad", "AliasGenericCycleBad", "AliasMutualCycleBad",
    "AliasConstraintPropOk", "AliasVisTooWideBad", "StructDirectCycleBad",
    "StructMutualCycleBad", "StructViaArrayOk", "StructViaEnumOk",
    "EnumRecursiveOk", "GenericDirectCycleBad", "InfiniteInstBad",
]

SPEC_GENERIC_VALID = {
    "MultiBoundOk", "ImplicitBoundOk", "FBoundOk", "ClassChainSameOk", "StaticConcreteOk",
}

SPEC_CYCLE_ALIAS_VALID = {
    "AliasAcyclicOk", "AliasConstraintPropOk",
    "StructViaArrayOk", "StructViaEnumOk", "EnumRecursiveOk",
}


def bfs_canon(t: str) -> str:
    return "ClassA" if t == "AliasA" else t


CANON_CORE_TYPES = sorted({bfs_canon(t) for t in CORE_TYPES})
CANON_CORE_SET = set(CANON_CORE_TYPES)


def bfs_spec_sub(a: str, b: str) -> bool:
    ca, cb = bfs_canon(a), bfs_canon(b)
    if ca == cb or ca == "Nothing" or cb == "Any":
        return True
    if ca == "ClassSub" and cb in ("ClassA", "Object", "Iface1", "Iface2"):
        return True
    if ca == "ClassA" and cb == "Object":
        return True
    if ca == "ClassB" and cb in ("Object", "Iface1", "Iface2"):
        return True
    if ca == "StructS" and cb == "Iface1":
        return True
    if ca == "Tup_Sub_A" and cb == "Tup_A_Obj":
        return True
    if ca == "Fn_Obj_Sub" and cb in ("Fn_A_A", "Fn_Sub_Obj"):
        return True
    if ca == "Fn_A_A" and cb == "Fn_Sub_Obj":
        return True
    if ca in ("Fn_Int_Int", "Fn_Str_Int") and cb == "Fn_Nothing_Int":
        return True
    return False


BFS_LUB_CACHE: Dict[Tuple[str, str], str] = {}
BFS_GLB_CACHE: Dict[Tuple[str, str], str] = {}


def bfs_spec_lub(a: str, b: str) -> str:
    key = (bfs_canon(a), bfs_canon(b))
    if key not in BFS_LUB_CACHE:
        cs = [u for u in CANON_CORE_TYPES if bfs_spec_sub(key[0], u) and bfs_spec_sub(key[1], u)]
        leasts = [u for u in cs if all(bfs_spec_sub(u, w) for w in cs)]
        BFS_LUB_CACHE[key] = leasts[0] if len(leasts) == 1 else "NoUniqueBound"
    return BFS_LUB_CACHE[key]


def bfs_spec_glb(a: str, b: str) -> str:
    key = (bfs_canon(a), bfs_canon(b))
    if key not in BFS_GLB_CACHE:
        cs = [l for l in CANON_CORE_TYPES if bfs_spec_sub(l, key[0]) and bfs_spec_sub(l, key[1])]
        greatests = [l for l in cs if all(bfs_spec_sub(w, l) for w in cs)]
        BFS_GLB_CACHE[key] = greatests[0] if len(greatests) == 1 else "NoUniqueBound"
    return BFS_GLB_CACHE[key]


def run_bfs(bug_flag: Optional[str] = None) -> Tuple[int, Optional[str]]:
    def impl_sub(a: str, b: str) -> bool:
        ca, cb = bfs_canon(a), bfs_canon(b)
        if bug_flag == "BugCovariantGeneric" and ca == "Box_Sub" and cb == "Box_A":
            return True
        if bug_flag == "BugVarianceBoxingLeak" and ca == "Fn_A_Int" and cb == "Fn_A_Any":
            return True
        return bfs_spec_sub(ca, cb)

    def impl_var_sub(a: str, b: str) -> bool:
        ca, cb = bfs_canon(a), bfs_canon(b)
        if bug_flag == "BugVarianceBoxingLeak" and ca == "Fn_A_Int" and cb == "Fn_A_Any":
            return True
        if bug_flag == "BugCovariantGeneric" and ca == "Box_Sub" and cb == "Box_A":
            return True
        return bfs_spec_sub(ca, cb)

    def impl_join(a: str, b: str) -> str:
        ca, cb = bfs_canon(a), bfs_canon(b)
        if bug_flag == "BugUnionPolarityInvert" and (
            (ca == "Int64" and cb == "String") or (ca == "String" and cb == "Int64")
        ):
            return "Nothing"
        if bug_flag == "BugMeetNoNothing" and (
            (ca == "Fn_Int_Int" and cb == "Fn_Str_Int") or (ca == "Fn_Str_Int" and cb == "Fn_Int_Int")
        ):
            return "Invalid"
        return bfs_spec_lub(ca, cb)

    def impl_meet(a: str, b: str) -> str:
        ca, cb = bfs_canon(a), bfs_canon(b)
        if bug_flag == "BugMeetNoNothing" and not bfs_spec_sub(ca, cb) and not bfs_spec_sub(cb, ca):
            return "Invalid"
        return bfs_spec_glb(ca, cb)

    def impl_gen(c: str) -> bool:
        if bug_flag == "BugAbstractStaticBypass" and c == "StaticAbstractBad":
            return True
        if bug_flag == "BugAllowOptionSubtype" and c == "OptionBoxConstraintBad":
            return True
        return c in SPEC_GENERIC_VALID

    def impl_cyc(c: str) -> bool:
        if bug_flag == "BugCyclicAliasAccept" and c in (
            "AliasDirectCycleBad", "AliasGenericCycleBad", "AliasMutualCycleBad"
        ):
            return True
        return c in SPEC_CYCLE_ALIAS_VALID

    init = (
        "INIT", "None", "None", "None", "None", "None",
        False, False, False, False, False, False, False, False, False, False,
    )
    visited = {init}
    queue = collections.deque([init])

    while queue:
        st = queue.popleft()
        (
            phase, _op, _q1, _q2, _dec, _res,
            sub_s, sub_c, var_s, var_c, jm_s, jm_c, gen_s, gen_c, cyc_s, cyc_c,
        ) = st

        if sub_s:
            return len(visited), "InvSubtypeSoundness"
        if sub_c:
            return len(visited), "InvSubtypeCompleteness"
        if var_s:
            return len(visited), "InvVarianceSoundness"
        if var_c:
            return len(visited), "InvVarianceCompleteness"
        if jm_s:
            return len(visited), "InvJoinMeetSoundness"
        if jm_c:
            return len(visited), "InvJoinMeetCompleteness"
        if gen_s:
            return len(visited), "InvGenericConstraintSoundness"
        if gen_c:
            return len(visited), "InvGenericConstraintCompleteness"
        if cyc_s:
            return len(visited), "InvCycleAndAliasSoundness"
        if cyc_c:
            return len(visited), "InvCycleAndAliasCompleteness"

        next_states = []
        if phase == "INIT":
            for t1 in SUB_QUERY_TYPES:
                for t2 in SUB_QUERY_TYPES:
                    im = impl_sub(t1, t2)
                    sp = bfs_spec_sub(t1, t2)
                    next_states.append((
                        "SUBTYPE_DONE", "Subtype", t1, t2, "Accept" if im else "Reject", "None",
                        sub_s or (im and not sp), sub_c or (not im and sp),
                        var_s, var_c, jm_s, jm_c, gen_s, gen_c, cyc_s, cyc_c,
                    ))
        elif phase == "SUBTYPE_DONE":
            next_states.append((
                "READY_TRANS", "None", "None", "None", "None", "None",
                sub_s, sub_c, var_s, var_c, jm_s, jm_c, gen_s, gen_c, cyc_s, cyc_c,
            ))
        elif phase == "READY_TRANS":
            for t1 in TRANS_TYPES:
                for t2 in TRANS_TYPES:
                    p12 = impl_sub(t1, t2)
                    for t3 in TRANS_TYPES:
                        p23 = impl_sub(t2, t3)
                        p13 = impl_sub(t1, t3)
                        refl_v = not impl_sub(t1, t1)
                        trans_v = p12 and p23 and not p13
                        next_states.append((
                            "TRANS_DONE", "Transitivity", t1, t3, "Accept" if p13 else "Reject", t2,
                            sub_s or (p13 and not bfs_spec_sub(t1, t3)),
                            sub_c or refl_v or trans_v,
                            var_s, var_c, jm_s, jm_c, gen_s, gen_c, cyc_s, cyc_c,
                        ))
        elif phase == "TRANS_DONE":
            next_states.append((
                "READY_VARIANCE", "None", "None", "None", "None", "None",
                sub_s, sub_c, var_s, var_c, jm_s, jm_c, gen_s, gen_c, cyc_s, cyc_c,
            ))
        elif phase == "READY_VARIANCE":
            for t1 in VAR_QUERY_TYPES:
                for t2 in VAR_QUERY_TYPES:
                    im = impl_var_sub(t1, t2)
                    sp = bfs_spec_sub(t1, t2)
                    next_states.append((
                        "VARIANCE_DONE", "Variance", t1, t2, "Accept" if im else "Reject", "None",
                        sub_s, sub_c,
                        var_s or (im and not sp), var_c or (not im and sp),
                        jm_s, jm_c, gen_s, gen_c, cyc_s, cyc_c,
                    ))
        elif phase == "VARIANCE_DONE":
            next_states.append((
                "READY_JOIN_MEET", "None", "None", "None", "None", "None",
                sub_s, sub_c, var_s, var_c, jm_s, jm_c, gen_s, gen_c, cyc_s, cyc_c,
            ))
        elif phase == "READY_JOIN_MEET":
            for t1 in JM_QUERY_TYPES:
                for t2 in JM_QUERY_TYPES:
                    im_j = impl_join(t1, t2)
                    sp_j = bfs_spec_lub(t1, t2)
                    is_c_j = im_j in CANON_CORE_SET
                    next_states.append((
                        "JOIN_MEET_DONE", "Join", t1, t2, "Accept" if is_c_j else "Reject", im_j,
                        sub_s, sub_c, var_s, var_c,
                        jm_s or (is_c_j and im_j != sp_j),
                        jm_c or ((sp_j in CANON_CORE_SET) and im_j != sp_j),
                        gen_s, gen_c, cyc_s, cyc_c,
                    ))
                    im_m = impl_meet(t1, t2)
                    sp_m = bfs_spec_glb(t1, t2)
                    is_c_m = im_m in CANON_CORE_SET
                    next_states.append((
                        "JOIN_MEET_DONE", "Meet", t1, t2, "Accept" if is_c_m else "Reject", im_m,
                        sub_s, sub_c, var_s, var_c,
                        jm_s or (is_c_m and im_m != sp_m),
                        jm_c or ((sp_m in CANON_CORE_SET) and im_m != sp_m),
                        gen_s, gen_c, cyc_s, cyc_c,
                    ))
        elif phase == "JOIN_MEET_DONE":
            next_states.append((
                "READY_GENERIC", "None", "None", "None", "None", "None",
                sub_s, sub_c, var_s, var_c, jm_s, jm_c, gen_s, gen_c, cyc_s, cyc_c,
            ))
        elif phase == "READY_GENERIC":
            for c in GENERIC_CASES:
                im = impl_gen(c)
                sp = c in SPEC_GENERIC_VALID
                next_states.append((
                    "GENERIC_DONE", "GenericInst", c, "None", "Accept" if im else "Reject", "None",
                    sub_s, sub_c, var_s, var_c, jm_s, jm_c,
                    gen_s or (im and not sp), gen_c or (not im and sp),
                    cyc_s, cyc_c,
                ))
        elif phase == "GENERIC_DONE":
            next_states.append((
                "READY_CYCLE_ALIAS", "None", "None", "None", "None", "None",
                sub_s, sub_c, var_s, var_c, jm_s, jm_c, gen_s, gen_c, cyc_s, cyc_c,
            ))
        elif phase == "READY_CYCLE_ALIAS":
            for c in CYCLE_ALIAS_CASES:
                im = impl_cyc(c)
                sp = c in SPEC_CYCLE_ALIAS_VALID
                next_states.append((
                    "DONE", "CycleCheck", c, "None", "Accept" if im else "Reject", "None",
                    sub_s, sub_c, var_s, var_c, jm_s, jm_c, gen_s, gen_c,
                    cyc_s or (im and not sp), cyc_c or (not im and sp),
                ))

        for nxt in next_states:
            if nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)

    return len(visited), None


def verify_bfs(tlc_distinct: int) -> Tuple[int, int]:
    print("[PHASE 3] Independent Python BFS State-Space Verification + 7 Negative Controls")
    n_states, viol = run_bfs(None)
    if viol is not None:
        raise AssertionError(f"BFS normative run failed: violated {viol}")
    if tlc_distinct and n_states != tlc_distinct:
        raise AssertionError(f"BFS distinct state count ({n_states}) != TLC distinct ({tlc_distinct})")
    parity = f" (exact parity with TLC={tlc_distinct})" if tlc_distinct else ""
    print(f"  [BFS PASS] Normative spec verified: {n_states} distinct states{parity}")

    neg_ok = 0
    for flag, expected_inv in BUG_FLAGS:
        seen, v = run_bfs(flag)
        if v != expected_inv:
            raise AssertionError(f"BFS negative control {flag} got {v}, expected {expected_inv}")
        neg_ok += 1
        print(f"  [BFS NEG-CTRL PASS] {flag:26s} -> violated {v} (explored {seen} states)")
    return n_states, neg_ok


# =============================================================================
# Phase 5: Live Compiler-vs-Spec Audit ([FIND-UNSOUND] / [FIND-FP], non-blocking)
# =============================================================================
def find_line(lines: List[str], pattern: str, start: int = 0, end: Optional[int] = None) -> Optional[int]:
    stop = len(lines) if end is None else min(end, len(lines))
    for i in range(start, stop):
        if pattern in lines[i]:
            return i + 1
    return None


def audit_compiler_mismatches(cjcj_root: Path) -> List[str]:
    print(f"[PHASE 5] Live Spec-vs-Compiler Audit against {cjcj_root}")
    findings: List[str] = []

    def read_lines(rel: str) -> List[str]:
        p = cjcj_root / rel
        return p.read_text(encoding="utf-8", errors="replace").splitlines() if p.is_file() else []

    # FIND-UNSOUND-1: TypeCheckGeneric.cj CheckInstTyWithUpperbound skips abstract class
    tcg_rel = "packages/sema/src/TypeCheckGeneric.cj"
    tcg_lines = read_lines(tcg_rel)
    ln_fn = find_line(tcg_lines, "private func CheckInstTyWithUpperbound(ctx: ASTContext")
    if ln_fn:
        block = "\n".join(tcg_lines[ln_fn - 1 : ln_fn + 65])
        ln_cast = find_line(tcg_lines, "if (let Some(interfaceTy) <- (ty as InterfaceTy))", ln_fn - 1, ln_fn + 65)
        if ln_cast and "ty as ClassTy" not in block:
            findings.append(
                f"[FIND-UNSOUND] Incomplete abstract class allowed to instantiate generic constraint with interface static members | "
                f"spec: Chapter_09_Generics.md §Generic-Declaration-Use Checking (L522-547) | "
                f"cjcj: {tcg_rel}:{ln_cast} (CheckInstTyWithUpperbound casts only `ty as InterfaceTy`, omitting `abstract class` despite HasIncompleteStaticFuncOrProp at L492-512 supporting ABSTRACT)"
            )

    # FIND-UNSOUND-2: TypeManager.cj IsFuncTySubType uses default implicitBoxed=true
    tm_rel = "packages/sema/src/TypeManager.cj"
    tm_lines = read_lines(tm_rel)
    ln_fts = find_line(tm_lines, "public func IsFuncTySubType(type1: FuncTy, type2: FuncTy): Bool")
    if ln_fts:
        block = "\n".join(tm_lines[ln_fts - 1 : ln_fts + 5])
        if "IsSubtype(type1.retTy, type2.retTy)" in block and "implicitBoxed: false" not in block:
            findings.append(
                f"[FIND-UNSOUND] IsFuncTySubType allows implicit boxing and Option boxing on return-type subtyping for overrides | "
                f"spec: Chapter_09_Generics.md §Variance Restrictions (L206-238) & Chapter_02_Types.md §Option Type (L1640-1657) | "
                f"cjcj: {tm_rel}:{ln_fts}-{ln_fts + 3} (calls IsSubtype(type1.retTy, type2.retTy) with default implicitBoxed=true, allowOptionBox=true instead of implicitBoxed: false, allowOptionBox: false)"
            )

    # FIND-UNSOUND-3: TypeManager.cj CheckGenericConstraints omits allowOptionBox: false
    ln_cgc = find_line(tm_lines, "private func CheckGenericConstraints(decl: Decl, instantiateMap: TypeSubst): Bool")
    if ln_cgc:
        ln_sub = find_line(tm_lines, "let typeNotMatch = !IsSubtype(typeTy, upperBoundTy)", ln_cgc - 1, ln_cgc + 35)
        if ln_sub:
            findings.append(
                f"[FIND-UNSOUND] TypeManager.CheckGenericConstraints omits allowOptionBox: false, permitting Option-boxing T <: Option<T> as generic bound satisfaction | "
                f"spec: Chapter_02_Types.md §Option Type (L1640-1657) & §Subtypes (L3261-3304), Chapter_09_Generics.md §Generic Constraints (L41-55) | "
                f"cjcj: {tm_rel}:{ln_sub} (IsSubtype(typeTy, upperBoundTy) defaults allowOptionBox=true, unlike TypeCheckGeneric.cj:384,772,864)"
            )

    # FIND-UNSOUND-4: JoinAndMeet.cj ToUserVisibleTy inverts Any/Nothing polarity
    jm_rel = "packages/sema/src/JoinAndMeet.cj"
    jm_lines = read_lines(jm_rel)
    ln_vis = find_line(jm_lines, "private func ToUserVisibleTy(")
    if ln_vis:
        ln_isec = find_line(jm_lines, "return if (res.IsNothing()) { tm.GetAnyTy() } else { res }", ln_vis - 1, ln_vis + 25)
        ln_uni = find_line(jm_lines, "return if (res.IsAny()) { TypeManager.GetNothingTy() } else { res }", ln_vis - 1, ln_vis + 25)
        if ln_isec or ln_uni:
            findings.append(
                f"[FIND-UNSOUND] ToUserVisibleTy inverts Any/Nothing lattice polarity for UnionTy and IntersectionTy | "
                f"spec: Chapter_02_Types.md §Nothing Type (L560-566), §Least Common Supertype (L3306-3335), §Greatest Common Subtype (L3337-3366) | "
                f"cjcj: {jm_rel}:{ln_isec or ln_vis},{ln_uni or ln_vis} (maps IntersectionTy(..., Nothing)->Any and UnionTy(Int64, String)->Any->Nothing)"
            )

    # FIND-FP-1: JoinAndMeet.cj ModeBound(MEET) = InvalidTy & BatchMeet lacks Nothing/common-subtype search
    ln_mb = find_line(jm_lines, "private func ModeBound(")
    ln_bm = find_line(jm_lines, "private func BatchMeet(")
    if ln_mb and ln_bm:
        mb_block = "\n".join(jm_lines[ln_mb - 1 : ln_mb + 8])
        bm_block = "\n".join(jm_lines[ln_bm - 1 : ln_bm + 30])
        if "JoinMeetMode.MEET => TypeManager.GetInvalidTy()" in mb_block and "GetNothingTy()" not in bm_block:
            findings.append(
                f"[FIND-FP] BatchMeet and ModeBound fail to return Nothing (bottom) or unique common subtype as GLB, degrading contravariant function Join | "
                f"spec: Chapter_02_Types.md §Nothing Type (L560-566), §Greatest Common Subtype (L3337-3366) & Chapter_09_Generics.md §Function Type Variance (L190-196) | "
                f"cjcj: {jm_rel}:{ln_mb}-{ln_mb + 5} & {jm_rel}:{ln_bm}-{ln_bm + 26} (ModeBound(MEET)=InvalidTy and BatchMeet returns InvalidTy for incomparable types)"
            )

    # FIND-FP-2: JoinAndMeet.cj InsertRealMeetTy missing else after UnionTy branch
    ln_irm = find_line(jm_lines, "private func InsertRealMeetTy(")
    if ln_irm:
        ln_u = find_line(jm_lines, "if (let Some(unionTy) <- (ty as UnionTy))", ln_irm - 1, ln_irm + 15)
        ln_i = find_line(jm_lines, "if (let Some(intersectionTy) <- (ty as IntersectionTy))", ln_irm - 1, ln_irm + 20)
        if ln_u and ln_i and "} else if" not in jm_lines[ln_i - 1]:
            findings.append(
                f"[FIND-FP] InsertRealMeetTy missing `else` after UnionTy branch falls through and inserts unexpanded UnionTy into realTys | "
                f"spec: Chapter_02_Types.md §Greatest Common Subtype (L3337-3366) | "
                f"cjcj: {jm_rel}:{ln_u}-{ln_i + 6} (unexpanded UnionTy fails IsSubtype(_, UnionTy) in TypeManager.cj:4069-4077, causing BatchMeet to return InvalidTy)"
            )

    for f in findings:
        print(f"  {f}")
    if not findings:
        print("  [INFO] 0 mismatches detected in target compiler tree")
    return findings


# =============================================================================
# Main
# =============================================================================
def main() -> int:
    parser = argparse.ArgumentParser(description="Cangjie Spec Ch02 + Ch09 Formal Verification Suite")
    parser.add_argument(
        "--cjcj",
        default=os.environ.get("CJCJ_ROOT", DEFAULT_CJCJ),
        help=f"Path to cjcj repository root (default: $CJCJ_ROOT or {DEFAULT_CJCJ})",
    )
    args = parser.parse_args()
    cjcj_root = Path(args.cjcj).resolve()

    t0 = time.perf_counter()
    print("=" * 78)
    print("SPEC-DRIVEN BIDIRECTIONAL VERIFICATION: Cangjie Ch02 (Types) & Ch09 (Generics)")
    print("=" * 78)

    n_files, n_syms = verify_anchors(cjcj_root)
    tlc_stats = verify_tlc()
    bfs_states, bfs_neg = verify_bfs(int(tlc_stats["distinct"]))

    print("[PHASE 4] Bidirectional Z3 SMT Verification (timeout=15000ms)")
    smt_results, smt_time = smt_suite.run_all_smt(verbose=True)
    smt_failed = [r for r in smt_results if not r.passed]
    if smt_failed:
        raise AssertionError(f"SMT suite had {len(smt_failed)} failures")

    findings = audit_compiler_mismatches(cjcj_root)
    total_time = time.perf_counter() - t0

    n_sound = sum(1 for r in smt_results if r.kind == "SOUNDNESS")
    n_comp = sum(1 for r in smt_results if r.kind == "COMPLETENESS")
    n_wit = sum(1 for r in smt_results if r.kind == "WITNESS")
    n_unsound_find = sum(1 for f in findings if f.startswith("[FIND-UNSOUND]"))
    n_fp_find = sum(1 for f in findings if f.startswith("[FIND-FP]"))

    print("=" * 78)
    print(
        f"RESULT: PASS | runtime={total_time:.2f}s | anchors={n_files} files/{n_syms} syms | "
        f"TLC={tlc_stats['generated']} gen/{tlc_stats['distinct']} distinct (neg={tlc_stats['neg_passed']}/7) | "
        f"BFS={bfs_states} distinct (neg={bfs_neg}/7) | "
        f"SMT={len(smt_results)}/{len(smt_results)} (Sound={n_sound}, Comp={n_comp}, Witness={n_wit}, {smt_time:.2f}s) | "
        f"Findings: {n_unsound_find} [FIND-UNSOUND], {n_fp_find} [FIND-FP] (non-blocking)"
    )
    print("=" * 78)
    return 0


if __name__ == "__main__":
    sys.exit(main())
