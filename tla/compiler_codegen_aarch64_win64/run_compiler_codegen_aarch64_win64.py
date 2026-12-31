#!/usr/bin/env python3
"""Formal verification suite for cjcj AArch64 (AAPCS64 / Darwin ARM64 / OHOS / Android / iOS)
and Windows x64 (Win64 ABI) codegen, EH unwind/cleanup pads, and GC statepoint/barrier lowering.

Usage:
  python3 run_compiler_codegen_aarch64_win64.py [--cjcj DIR]
  CJCJ_ROOT=/root/cj_build/wt_010_cjcj python3 run_compiler_codegen_aarch64_win64.py

Exit 0: all anchors, Python BFS + negative controls, TLC + negative controls,
and Z3 SMT proofs + negative controls pass.
Non-blocking [FIND] lines report real ABI/soundness defects in the compiler source.
"""
from __future__ import annotations

import argparse
from collections import deque
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

DEFAULT_CJCJ_ROOT = "/root/cj_build/wt_010_cjcj"
TLA_NAME = "CodegenAarch64Win64"
TLC_CACHE = Path("/tmp/npt_tlc_dl")

# Negative controls: Fault -> expected violated invariant name (must match .tla)
CONTROLS: dict[str, str] = {
    "aarch64_sret_takes_gpr": "InvRegSlotBounds",
    "win64_byval_no_copy": "InvWin64IndirectNoByVal",
    "darwin_vararg_packed": "InvDarwinVarargAlignment",
    "lpad_no_personality": "InvLandingPadPersonality",
    "cleanup_self_unwind": "InvCleanupCompleteness",
    "drop_heap_barrier": "InvGCBarrierSoundness",
}


class Report:
    def __init__(self) -> None:
        self.proofs = 0
        self.controls = 0
        self.skips = 0
        self.anchors_checked = 0
        self.fails: list[str] = []
        self.finds: list[tuple[str, str]] = []

    def proof(self, name: str, ok: bool, detail: str = "") -> None:
        self.proofs += 1
        suffix = f" -- {detail}" if detail else ""
        print(f"  [{'PASS' if ok else 'FAIL'}] proof   {name}{suffix}")
        if not ok:
            self.fails.append(f"proof:{name}")

    def control(self, name: str, caught: bool, detail: str = "") -> None:
        self.controls += 1
        tag = "caught" if caught else "NOT caught"
        suffix = f" ({detail})" if detail else ""
        print(f"  [{'PASS' if caught else 'FAIL'}] control {tag}: {name}{suffix}")
        if not caught:
            self.fails.append(f"control:{name}")

    def skip(self, reason: str) -> None:
        self.skips += 1
        print(f"  [SKIP] {reason}")

    def find(self, where: str, text: str) -> None:
        self.finds.append((where, text))
        print(f"  [FIND] {where}\n         {text}")


# ---------------------------------------------------------------------------
# 1. Anchors check
# ---------------------------------------------------------------------------
def check_anchors(rep: Report, cjcj_root: Path) -> dict[str, tuple[Path, str]]:
    anchors_path = HERE / "anchors.json"
    doc = json.loads(anchors_path.read_text(encoding="utf-8"))
    assert doc.get("repo") == "cjcj", "anchors.json repo must be cjcj"
    entries = doc.get("anchors", [])
    missing: list[str] = []
    sym_count = 0
    files: dict[str, tuple[Path, str]] = {}
    for entry in entries:
        rel = entry["file"]
        full = cjcj_root / rel
        if not full.is_file():
            missing.append(f"missing file: {rel}")
            continue
        text = full.read_text(encoding="utf-8", errors="replace")
        files[rel] = (full, text)
        for sym in entry.get("symbols", []):
            sym_count += 1
            if sym not in text:
                missing.append(f"{rel}: missing symbol `{sym}`")
    rep.anchors_checked = sym_count
    rep.proof(
        f"Source_anchors_{len(entries)}_files_{sym_count}_symbols",
        not missing,
        f"verified against {cjcj_root}" if not missing else "; ".join(missing[:3]),
    )
    return files


# ---------------------------------------------------------------------------
# 2. Pure-Python BFS mirroring CodegenAarch64Win64.tla exactly
# ---------------------------------------------------------------------------
def align_up(val: int, align: int) -> int:
    return ((val + align - 1) // align) * align


def check_invariants(st: tuple) -> list[str]:
    (
        target, phase, hasSret, sretInX8, gprUsed, fprUsed, stackOff,
        shadowBytes, paramIdx, aggKind, usedByVal, copiedIndirect,
        varargAligned, hasPersonality, hasLandingPad, inTryScope,
        cleanupTokenLive, cleanupSelfInvoke, gcStoreKind, gcBarrierEmitted,
    ) = st
    violated: list[str] = []

    # TypeOK
    if not (
        target in ("aapcs64", "darwin_arm64", "win64")
        and phase in (
            "init", "ret_classified", "params_lowering", "call_emitted",
            "unwind_active", "cleanup_running", "gc_store_done", "done",
        )
        and 0 <= gprUsed <= 9
        and 0 <= fprUsed <= 9
        and 0 <= stackOff <= 64
        and shadowBytes in (0, 32)
        and 0 <= paramIdx <= 3
        and aggKind in ("none", "hfa2", "indirect_agg", "direct_pow2")
        and gcStoreKind in ("none", "plain_local", "heap_ref", "heap_varray")
    ):
        violated.append("TypeOK")

    # InvRegSlotBounds
    reg_ok = True
    if target in ("aapcs64", "darwin_arm64"):
        if not (gprUsed <= 8 and fprUsed <= 8 and shadowBytes == 0):
            reg_ok = False
    if target == "win64":
        if not (gprUsed + fprUsed <= 4 and (phase == "init" or shadowBytes == 32)):
            reg_ok = False
    if phase != "init" and hasSret and target in ("aapcs64", "darwin_arm64"):
        if not (sretInX8 and (paramIdx != 0 or gprUsed == 0)):
            reg_ok = False
    if phase != "init" and hasSret and target == "win64":
        if not ((not sretInX8) and gprUsed >= 1):
            reg_ok = False
    if not reg_ok:
        violated.append("InvRegSlotBounds")

    # InvWin64IndirectNoByVal
    win64_ok = (not usedByVal)
    if target == "win64" and aggKind in ("hfa2", "indirect_agg") and not copiedIndirect:
        win64_ok = False
    if target in ("aapcs64", "darwin_arm64") and aggKind == "indirect_agg" and not copiedIndirect:
        win64_ok = False
    if not win64_ok:
        violated.append("InvWin64IndirectNoByVal")

    # InvDarwinVarargAlignment
    darwin_ok = True
    if target == "darwin_arm64" and not varargAligned:
        darwin_ok = False
    if target == "darwin_arm64" and paramIdx == 3 and (stackOff % 8 != 0):
        darwin_ok = False
    if not darwin_ok:
        violated.append("InvDarwinVarargAlignment")

    # InvLandingPadPersonality
    if hasLandingPad and not hasPersonality:
        violated.append("InvLandingPadPersonality")

    # InvCleanupCompleteness
    cleanup_ok = (not cleanupSelfInvoke)
    if phase in ("cleanup_running", "gc_store_done", "done"):
        if cleanupTokenLive or inTryScope:
            cleanup_ok = False
    if not cleanup_ok:
        violated.append("InvCleanupCompleteness")

    # InvGCBarrierSoundness
    gc_ok = True
    if gcStoreKind in ("heap_ref", "heap_varray") and not gcBarrierEmitted:
        gc_ok = False
    if gcStoreKind == "plain_local" and gcBarrierEmitted:
        gc_ok = False
    if not gc_ok:
        violated.append("InvGCBarrierSoundness")

    return violated


def next_states(st: tuple, fault: str) -> list[tuple]:
    (
        target, phase, hasSret, sretInX8, gprUsed, fprUsed, stackOff,
        shadowBytes, paramIdx, aggKind, usedByVal, copiedIndirect,
        varargAligned, hasPersonality, hasLandingPad, inTryScope,
        cleanupTokenLive, cleanupSelfInvoke, gcStoreKind, gcBarrierEmitted,
    ) = st
    out: list[tuple] = []

    if phase == "init":
        n_shadow = 32 if target == "win64" else 0
        if hasSret:
            if target == "win64":
                n_sret_x8, n_gpr = False, 1
            elif fault == "aarch64_sret_takes_gpr":
                n_sret_x8, n_gpr = False, 1
            else:
                n_sret_x8, n_gpr = True, 0
        else:
            n_sret_x8, n_gpr = False, 0
        out.append((
            target, "ret_classified", hasSret, n_sret_x8, n_gpr, fprUsed, stackOff,
            n_shadow, paramIdx, aggKind, usedByVal, copiedIndirect,
            varargAligned, hasPersonality, hasLandingPad, inTryScope,
            cleanupTokenLive, cleanupSelfInvoke, gcStoreKind, gcBarrierEmitted,
        ))
    elif phase == "ret_classified" and paramIdx == 0:
        for kind in ("hfa2", "indirect_agg", "direct_pow2"):
            if kind == "hfa2":
                if target == "win64":
                    n_gpr, n_fpr = gprUsed + 1, fprUsed
                    if fault == "win64_byval_no_copy":
                        n_byval, n_copy = True, False
                    else:
                        n_byval, n_copy = False, True
                else:
                    n_gpr, n_fpr = gprUsed, fprUsed + 2
                    n_byval, n_copy = False, False
            elif kind == "indirect_agg":
                n_gpr, n_fpr = gprUsed + 1, fprUsed
                if target == "win64" and fault == "win64_byval_no_copy":
                    n_byval, n_copy = True, False
                else:
                    n_byval, n_copy = False, True
            else:
                n_gpr, n_fpr = gprUsed + 1, fprUsed
                n_byval, n_copy = False, False
            out.append((
                target, "params_lowering", hasSret, sretInX8, n_gpr, n_fpr, stackOff,
                shadowBytes, 1, kind, n_byval, n_copy,
                varargAligned, hasPersonality, hasLandingPad, inTryScope,
                cleanupTokenLive, cleanupSelfInvoke, gcStoreKind, gcBarrierEmitted,
            ))
    elif phase == "params_lowering" and paramIdx == 1:
        n_stack = stackOff + (1 if target == "darwin_arm64" else 8)
        out.append((
            target, "params_lowering", hasSret, sretInX8, gprUsed, fprUsed, n_stack,
            shadowBytes, 2, aggKind, usedByVal, copiedIndirect,
            varargAligned, hasPersonality, hasLandingPad, inTryScope,
            cleanupTokenLive, cleanupSelfInvoke, gcStoreKind, gcBarrierEmitted,
        ))
    elif phase == "params_lowering" and paramIdx == 2:
        if target == "darwin_arm64":
            if fault == "darwin_vararg_packed":
                n_stack, n_va = align_up(stackOff, 4) + 4, False
            else:
                n_stack, n_va = align_up(stackOff, 8) + 8, True
        else:
            n_stack, n_va = align_up(stackOff, 8) + 8, True
        out.append((
            target, "call_emitted", hasSret, sretInX8, gprUsed, fprUsed, n_stack,
            shadowBytes, 3, aggKind, usedByVal, copiedIndirect,
            n_va, hasPersonality, hasLandingPad, inTryScope,
            cleanupTokenLive, cleanupSelfInvoke, gcStoreKind, gcBarrierEmitted,
        ))
    elif phase == "call_emitted":
        # Path A: normal return
        out.append((
            target, "cleanup_running", hasSret, sretInX8, gprUsed, fprUsed, stackOff,
            shadowBytes, paramIdx, aggKind, usedByVal, copiedIndirect,
            varargAligned, hasPersonality, hasLandingPad, False,
            False, cleanupSelfInvoke, gcStoreKind, gcBarrierEmitted,
        ))
        # Path B: throwing invoke -> landingpad
        out.append((
            target, "unwind_active", hasSret, sretInX8, gprUsed, fprUsed, stackOff,
            shadowBytes, paramIdx, aggKind, usedByVal, copiedIndirect,
            varargAligned, (fault != "lpad_no_personality"), True, True,
            True, cleanupSelfInvoke, gcStoreKind, gcBarrierEmitted,
        ))
    elif phase == "unwind_active":
        if fault == "cleanup_self_unwind":
            n_try, n_self, n_tok = True, True, True
        else:
            n_try, n_self, n_tok = False, False, False
        out.append((
            target, "cleanup_running", hasSret, sretInX8, gprUsed, fprUsed, stackOff,
            shadowBytes, paramIdx, aggKind, usedByVal, copiedIndirect,
            varargAligned, hasPersonality, hasLandingPad, n_try,
            n_tok, n_self, gcStoreKind, gcBarrierEmitted,
        ))
    elif phase == "cleanup_running":
        for kind in ("plain_local", "heap_ref", "heap_varray"):
            if kind == "plain_local":
                n_bar = False
            elif kind == "heap_ref":
                n_bar = True
            else:
                n_bar = (fault != "drop_heap_barrier")
            out.append((
                target, "gc_store_done", hasSret, sretInX8, gprUsed, fprUsed, stackOff,
                shadowBytes, paramIdx, aggKind, usedByVal, copiedIndirect,
                varargAligned, hasPersonality, hasLandingPad, inTryScope,
                cleanupTokenLive, cleanupSelfInvoke, kind, n_bar,
            ))
    elif phase == "gc_store_done":
        out.append((
            target, "done", hasSret, sretInX8, gprUsed, fprUsed, stackOff,
            shadowBytes, paramIdx, aggKind, usedByVal, copiedIndirect,
            varargAligned, hasPersonality, hasLandingPad, inTryScope,
            cleanupTokenLive, cleanupSelfInvoke, gcStoreKind, gcBarrierEmitted,
        ))
    elif phase == "done":
        out.append(st)

    return out


def run_bfs(fault: str = "none") -> tuple[int, set[str]]:
    visited: set[tuple] = set()
    q: deque[tuple] = deque()
    violated_all: set[str] = set()
    for target in ("aapcs64", "darwin_arm64", "win64"):
        for hasSret in (False, True):
            init = (
                target, "init", hasSret, False, 0, 0, 0,
                0, 0, "none", False, False,
                True, False, False, False,
                False, False, "none", False,
            )
            if init not in visited:
                visited.add(init)
                q.append(init)
    while q:
        st = q.popleft()
        v = check_invariants(st)
        if v:
            violated_all.update(v)
            if fault != "none":
                return len(visited), violated_all
        for nxt in next_states(st, fault):
            if nxt not in visited:
                visited.add(nxt)
                q.append(nxt)
    return len(visited), violated_all


# ---------------------------------------------------------------------------
# 3. TLC invocation via /tmp/npt_tlc_dl (when available)
# ---------------------------------------------------------------------------
def locate_tlc() -> list[str] | None:
    java = os.getenv("JAVA") or str(TLC_CACHE / "jre/bin/java")
    if not shutil.which(java):
        java = shutil.which("java") or shutil.which(
            str(Path(os.getenv("JAVA_HOME", "/")) / "bin/java")
        )
    jar_env = os.getenv("TLA2TOOLS_JAR")
    candidates = (
        [Path(jar_env)]
        if jar_env
        else [TLC_CACHE / "tla2tools.jar", HERE / "tla2tools.jar", Path("/usr/share/java/tla2tools.jar")]
    )
    jar = next((p.resolve() for p in candidates if p.is_file()), None)
    if java and jar:
        return [
            str(Path(shutil.which(java)).resolve()),
            "-Xmx384m",
            "-XX:+UseParallelGC",
            "-cp",
            str(jar),
            "tlc2.TLC",
        ]
    if shutil.which("tlc"):
        return [shutil.which("tlc")]
    return None


def check_tlc(rep: Report, bfs_states: int, deadline: float) -> None:
    cmd = locate_tlc()
    if not cmd:
        rep.skip("TLC not found (no /tmp/npt_tlc_dl or tlc in PATH); BFS & SMT remain mandatory")
        return
    cfg_text = (HERE / f"{TLA_NAME}.cfg").read_text(encoding="utf-8")
    assert cfg_text.count('"none"') == 1, "expected single Fault=\"none\" in .cfg"

    for fault in ["none", *CONTROLS.keys()]:
        rem = max(1.0, deadline - time.monotonic())
        with tempfile.TemporaryDirectory(dir=HERE, prefix=".tlc-") as tmp:
            shutil.copyfile(HERE / f"{TLA_NAME}.tla", Path(tmp, f"{TLA_NAME}.tla"))
            Path(tmp, f"{TLA_NAME}.cfg").write_text(
                cfg_text.replace('"none"', f'"{fault}"'), encoding="utf-8"
            )
            opts = f'-XX:-UsePerfData -Djava.io.tmpdir="{tmp}" -Duser.home="{tmp}"'
            env = dict(os.environ, HOME=tmp, TMPDIR=tmp, JAVA_TOOL_OPTIONS=opts)
            proc = subprocess.run(
                [*cmd, "-workers", "1", "-metadir", "states", TLA_NAME],
                cwd=tmp,
                env=env,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=rem,
            )
        log = proc.stdout
        if fault == "none":
            m = re.search(r"([\d,]+) distinct states found, 0 states left", log)
            tlc_states = int(m.group(1).replace(",", "")) if m else -1
            ok = (
                proc.returncode == 0
                and "No error has been found" in log
                and tlc_states == bfs_states
            )
            rep.proof(
                "TLC_ModelCheck_Matches_BFS",
                ok,
                f"TLC={tlc_states} distinct states, BFS={bfs_states}" if ok else log[-300:],
            )
        else:
            inv = CONTROLS[fault]
            caught = proc.returncode != 0 and f"Invariant {inv} is violated" in log
            rep.control(
                f"TLC_{fault}",
                caught,
                f"violates {inv}" if caught else log[-200:],
            )


# ---------------------------------------------------------------------------
# 4. Source-level ABI / EH / GC defect scanner (non-blocking [FIND])
# ---------------------------------------------------------------------------
def line_of(text: str, needle: str) -> int:
    idx = text.find(needle)
    if idx < 0:
        return 1
    return text.count("\n", 0, idx) + 1


def scan_source_findings(rep: Report, cjcj_root: Path) -> None:
    def read_rel(rel: str) -> str:
        p = cjcj_root / rel
        return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""

    # FIND-1: Synthetic alignment wrapper [0 x <align x i8>] disqualifies nested over-aligned HFA
    cfunc_src = read_rel("packages/codegen/src/ArenaCGCFunctionType.cj")
    layouts_src = read_rel("packages/codegen/src/ArenaCGTypeLayouts.cj")
    if (
        "if (unsafe { LLVMGetTypeKind(field) } == 11) { return None }" in cfunc_src
        and "let alignedType = unsafe { LLVMVectorType(byteType, UInt32(alignment)) }" in layouts_src
        and "let alignmentMember = unsafe { LLVMArrayType(alignedType, 0u32) }" in layouts_src
    ):
        l1 = line_of(cfunc_src, "if (unsafe { LLVMGetTypeKind(field) } == 11) { return None }")
        l2 = line_of(layouts_src, "let alignmentMember = unsafe { LLVMArrayType(alignedType, 0u32) }")
        rep.find(
            f"packages/codegen/src/ArenaCGCFunctionType.cj:{l1} (+ ArenaCGTypeLayouts.cj:{l2})",
            "AArch64/Darwin HFA misclassification: AlignedStructFieldType wraps over-aligned "
            "@C[align: N] struct fields in { T, [0 x <N x i8>] }, and Homogeneous() rejects ANY "
            "size-0 LLVMArrayTypeKind (11) without distinguishing synthetic alignment vectors from "
            "user VArray<T, $0>, lowering nested over-aligned HFA structs (e.g. WrapHD2A16) into "
            "GPRs (i128/[2 x i64]) instead of FPRs ([2 x double]).",
        )

    # FIND-2: Missing alignstack(N) for over-aligned HFA parameters on Linux/OHOS/Android AAPCS64
    if (
        "if (let Some((base, count)) <- Homogeneous(layout.valueType))" in cfunc_src
        and "alignstack" not in cfunc_src
    ):
        l1 = line_of(cfunc_src, "if (let Some((base, count)) <- Homogeneous(layout.valueType))")
        rep.find(
            f"packages/codegen/src/ArenaCGCFunctionType.cj:{l1}",
            "AArch64 AAPCS64 missing alignstack(N) on over-aligned HFA parameters: Homogeneous HFA "
            "params are lowered to [count x base] without recording/emitting LLVM alignstack(16) "
            "in SetAttributes(), misaligning stack-spilled over-aligned HFA arguments after v0..v7.",
        )

    # FIND-3: iOS ARM64 gets macOS target triple arm64-apple-macosx12.0.0
    cgmod_src = read_rel("packages/codegen/src/CGModule.cj")
    triple_src = read_rel("packages/option/src/Triple.cj")
    if (
        'return "arm64-apple-macosx12.0.0"' in cgmod_src
        and "if (target.IsMacOS())" in cgmod_src
        and "os == OSType.DARWIN || os == OSType.IOS" in triple_src
    ):
        l1 = line_of(cgmod_src, 'return "arm64-apple-macosx12.0.0"')
        l2 = line_of(triple_src, "os == OSType.DARWIN || os == OSType.IOS")
        rep.find(
            f"packages/codegen/src/CGModule.cj:{l1} (+ packages/option/src/Triple.cj:{l2})",
            "iOS ARM64 target triple hijacked to macOS: TripleInfo.IsMacOS() is true for OSType.IOS, "
            "so CGModule.GetTargetTripleString() unconditionally emits 'arm64-apple-macosx12.0.0' "
            "for iOS / iOS-simulator targets instead of an iOS triple.",
        )

    # FIND-4: Linux/OHOS/Android AArch64 and non-LTO macOS x86_64 get wrong ELF x86-64 DataLayout
    if (
        'return "e-m:e-i64:64-i128:128-f80:128-n8:16:32:64-S128"' in cgmod_src
        and "if (isLTO && target.IsMacOS() && target.arch == ArchType.X86_64)" in cgmod_src
    ):
        l1 = line_of(cgmod_src, 'return "e-m:e-i64:64-i128:128-f80:128-n8:16:32:64-S128"')
        rep.find(
            f"packages/codegen/src/CGModule.cj:{l1}",
            "Wrong LLVM DataLayout fallback: Linux/OHOS/Android AArch64 falls through to the x86-64 "
            "ELF DataLayout (f80:128-n8:16:32:64 instead of AArch64 i8:8:32-i16:16:32-n32:64-Fn32), "
            "and non-LTO macOS x86_64 falls through to ELF mangling (m:e) instead of Mach-O (m:o).",
        )

    # FIND-5: Win64 sret wrapper ignores declared @C[align: N], and direct CFunc sret call sites omit align
    apply_src = read_rel("packages/codegen/src/ApplyImpl.cj")
    if (
        "let align = if (abi.target.windows) { GetTypeAlignment(cgMod, sretType) }" in apply_src
        and "AddSRetAttribute(callRet, cgMod.GetArenaCGType(retTy).GetLLVMType())" in apply_src
    ):
        l1 = line_of(apply_src, "let align = if (abi.target.windows) { GetTypeAlignment(cgMod, sretType) }")
        l2 = line_of(apply_src, "AddSRetAttribute(callRet, cgMod.GetArenaCGType(retTy).GetLLVMType())")
        rep.find(
            f"packages/codegen/src/ApplyImpl.cj:{l1} (+ ApplyImpl.cj:{l2})",
            "Win64 sret alignment mismatch: AddAttributeForWrapper uses LLVM struct ABI alignment "
            "GetTypeAlignment(cgMod, sretType) on Windows instead of declared @C[align: N] "
            "layout.alignment (e.g. align 8 instead of align 16), and direct CFunc call sites in "
            "CreateCFuncCallOrInvoke omit AddAlignAttributeAtIndex on sret.",
        )

    # FIND-6: CreateVArrayStore drops GC write barrier on single-GEP heap VArray slots
    gc_src = read_rel("packages/codegen/src/IRBuilderGC.cj")
    if (
        "var basePtr = unsafe { LLVMConstNull(ArenaCGType.GetRefType(GetLLVMContext())) }" in gc_src
        and "while (!unsafe { LLVMIsAGetElementPtrInst(operand) }.isNull()) {" in gc_src
    ):
        l1 = line_of(gc_src, "while (!unsafe { LLVMIsAGetElementPtrInst(operand) }.isNull()) {")
        rep.find(
            f"packages/codegen/src/IRBuilderGC.cj:{l1}",
            "GC write-barrier drop in CreateVArrayStore: when `place` is a single-level GEP over "
            "BitCast(baseObj) (or any tracked managed GEP), `operand` is not a GEP so the while loop "
            "never runs, leaving basePtr=null; CreateRefStore then matches IsStackPlainOwner(null) "
            "and emits a bare store without a GC write barrier into a heap-embedded VArray.",
        )

    # FIND-7: ArchType.ARM64 aborts PrimitiveLLVMLayout and bypasses NeedsAArch64GlobalStructTag
    call_src = read_rel("packages/codegen/src/IRBuilderCall.cj")
    if (
        "if (archType == ArchType.X86_64 || archType == ArchType.AARCH64)" in layouts_src
        and "return target.arch == ArchType.AARCH64 && target.env != EnvironmentType.ANDROID" in call_src
    ):
        l1 = line_of(layouts_src, "if (archType == ArchType.X86_64 || archType == ArchType.AARCH64)")
        l2 = line_of(call_src, "return target.arch == ArchType.AARCH64 && target.env != EnvironmentType.ANDROID")
        rep.find(
            f"packages/codegen/src/ArenaCGTypeLayouts.cj:{l1} (+ IRBuilderCall.cj:{l2})",
            "ArchType.ARM64 inconsistency: ArenaCGCFunctionType/CGModule/Option treat ArchType.ARM64 "
            "as 64-bit ARM, but PrimitiveLLVMLayout (IntNative/UIntNative) aborts with "
            "'Unsupported ArchType.' on ArchType.ARM64 and NeedsAArch64GlobalStructTag omits ARM64.",
        )

    # FIND-8: STORE_ELEMENT_BY_NAME omits CJ2C_ATTR on stored foreign function pointers
    arr_src = read_rel("packages/codegen/src/ArrayImpl.cj")
    by_name_idx = arr_src.find("ExprKind.STORE_ELEMENT_BY_NAME")
    if by_name_idx >= 0:
        tail = arr_src[by_name_idx: by_name_idx + 1200]
        if "CJ2C_ATTR" not in tail:
            l1 = arr_src.count("\n", 0, by_name_idx) + 1
            rep.find(
                f"packages/codegen/src/ArrayImpl.cj:{l1}",
                "Missing CJ2C_ATTR on STORE_ELEMENT_BY_NAME: GenerateStore (:226) and "
                "STORE_ELEMENT_REF (:690) attach CJ2C_ATTR when storing non-FastNative FOREIGN "
                "function pointers, but STORE_ELEMENT_BY_NAME omits this attribute, risking missing "
                "CJ-to-C transition wrapper discipline on indirect foreign calls.",
            )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--cjcj",
        default=os.environ.get("CJCJ_ROOT", DEFAULT_CJCJ_ROOT),
        help="Read-only cjcj repository root (default: $CJCJ_ROOT or /root/cj_build/wt_010_cjcj)",
    )
    args = ap.parse_args()
    cjcj_root = Path(args.cjcj).resolve()

    t0 = time.monotonic()
    rep = Report()

    print("=== cjcj AArch64 (AAPCS64/Darwin/OHOS/Android/iOS) & Win64 Formal Verification ===")
    print(f"CJCJ_ROOT={cjcj_root}")

    print("\n[1/5] Verifying anchors.json against cjcj source...")
    check_anchors(rep, cjcj_root)

    print("\n[2/5] Running Python BFS over CodegenAarch64Win64 state machine + negative controls...")
    bfs_states, violations = run_bfs("none")
    rep.proof(
        "BFS_Baseline_AllInvariantsHold",
        not violations and bfs_states > 0,
        f"{bfs_states} distinct states, 0 invariant violations",
    )
    for fault, expected_inv in CONTROLS.items():
        n_vis, vset = run_bfs(fault)
        rep.control(
            f"BFS_{fault}",
            expected_inv in vset,
            f"violates {expected_inv} (visited {n_vis} states)"
            if expected_inv in vset
            else f"got {sorted(vset)}",
        )

    print("\n[3/5] Running TLC verification on CodegenAarch64Win64.tla + negative controls...")
    check_tlc(rep, bfs_states, t0 + 25.0)

    print("\n[4/5] Running Z3 SMT proofs (timeout=15000ms) + negative controls...")
    import check_codegen_aarch64_win64_smt as smt
    smt.run(rep)

    print("\n[5/5] Scanning cjcj source for non-blocking ABI/EH/GC defects ([FIND])...")
    scan_source_findings(rep, cjcj_root)

    dt = time.monotonic() - t0
    print(
        f"\nSUMMARY: proofs={rep.proofs} controls={rep.controls} anchors={rep.anchors_checked} "
        f"finds={len(rep.finds)} skips={rep.skips} fails={len(rep.fails)} time={dt:.2f}s"
    )
    if rep.fails:
        print("FAILURES:", ", ".join(rep.fails))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
