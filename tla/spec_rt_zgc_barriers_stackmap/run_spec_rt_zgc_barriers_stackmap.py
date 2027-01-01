#!/usr/bin/env python3
"""Formal verification runner for ZGC colored-pointer barriers, StateWord layout,
concurrent suspended-cjthread stack scanning / StackMap roots, and lock-free
relocation forwarding table CAS protocol.

Usage:
    python3 run_spec_rt_zgc_barriers_stackmap.py [--rt /path/to/cjcj-runtime]
    RT_ROOT=/path/to/cjcj-runtime python3 run_spec_rt_zgc_barriers_stackmap.py

Exits 0 in <30s on pass; reports real source defects as non-blocking
[FIND-UNSOUND] or [FIND-FP] lines with exact file:line anchors.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_RT = "repos/cjcj-runtime"
DEFAULT_MAX_CYCLES = 2


def resolve_rt_root(args):
    if args and args.rt:
        return args.rt
    return os.environ.get("RT_ROOT", DEFAULT_RT)


# =============================================================================
# 1. Anchor Verification (anchors.json)
# =============================================================================

def check_anchors(rt_root):
    anchors_path = os.path.join(HERE, "anchors.json")
    if not os.path.exists(anchors_path):
        print("  FAIL  anchors.json not found")
        return False, 0, 0
    with open(anchors_path, encoding="utf-8") as f:
        data = json.load(f)
    missing = 0
    total_syms = 0
    total_files = 0
    for anchor in data.get("anchors", []):
        total_files += 1
        rel = anchor["file"]
        fpath = os.path.join(rt_root, rel)
        if not os.path.exists(fpath):
            print(f"  FAIL  anchor file missing: {rel}")
            missing += 1
            continue
        with open(fpath, encoding="utf-8", errors="replace") as f:
            content = f.read()
        for sym in anchor.get("symbols", []):
            total_syms += 1
            if sym not in content:
                print(f"  FAIL  symbol {sym} not found in {rel}")
                missing += 1
    if missing == 0:
        print(f"  PASS  anchors verified ({total_syms} symbols across {total_files} files, repo='{data.get('repo')}')")
        return True, total_syms, total_files
    print(f"  FAIL  {missing} anchor issues")
    return False, total_syms, total_files


# =============================================================================
# 2. Static Source Audit (non-blocking [FIND-UNSOUND] / [FIND-FP])
# =============================================================================

def _find_func_block(lines, func_sig):
    start = None
    for idx, line in enumerate(lines, 1):
        if func_sig in line:
            start = idx
            break
    if start is None:
        return None
    depth = 0
    seen_open = False
    for idx in range(start, len(lines) + 1):
        for ch in lines[idx - 1]:
            if ch == "{":
                depth += 1
                seen_open = True
            elif ch == "}":
                depth -= 1
        if seen_open and depth == 0:
            return start, idx, "".join(lines[start - 1 : idx])
    return start, len(lines), "".join(lines[start - 1 :])


def _line_of_substr(lines, start_1idx, end_1idx, needle):
    for idx in range(start_1idx, end_1idx + 1):
        if needle in lines[idx - 1]:
            return idx
    return start_1idx


def audit_source(rt_root):
    """Static audit for real bidirectional defects in ZGC barriers, masks & relocation."""
    findings = []

    # [FIND-FP] 1: zMccLoadBarrierOnOopFieldPreloaded & zMccLoadBarrierOnWeakOopFieldPreloaded
    # return early on `obs.isNullAny()` without self-healing stale colored nulls to `cfg.colorNull()`.
    barriers_rel = "packages/rt_zgc_cycle/src/z_mcc_barriers.cj"
    barriers_path = os.path.join(rt_root, barriers_rel)
    if os.path.exists(barriers_path):
        with open(barriers_path, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()

        for fn_sig in (
            "public func zMccLoadBarrierOnOopFieldPreloaded(",
            "public func zMccLoadBarrierOnWeakOopFieldPreloaded(",
        ):
            blk = _find_func_block(lines, fn_sig)
            if blk:
                s_ln, e_ln, text = blk
                early_null = re.search(r"if\s*\(\s*obs\.isNullAny\(\)\s*\)\s*\{\s*return\s+0u64\s*\}", text)
                if early_null:
                    ln = _line_of_substr(lines, s_ln, e_ln, "obs.isNullAny()")
                    fn_name = fn_sig.split("(")[0].split()[-1]
                    findings.append(
                        (
                            "FIND-FP",
                            f"{barriers_rel}:{ln} ({fn_name}): early return on `obs.isNullAny()` skips "
                            "self-healing `*p` to `cfg.colorNull()`, so a stale colored null whose old remap "
                            "bits trigger `(o & loadBadMask) != 0` repeatedly traps into the inline load-barrier "
                            "slow path on every subsequent load until overwritten",
                        )
                    )

        # [FIND-FP] 2: zMccLoadBarrierOnWeakOopFieldPreloaded gates self-heal on `cfg.loadBadMask`
        # instead of `cfg.markBadMask` (and calls zBarrierSelfHealLoadGood instead of mark-good heal).
        blk = _find_func_block(lines, "public func zMccLoadBarrierOnWeakOopFieldPreloaded(")
        if blk:
            s_ln, e_ln, text = blk
            if "(o & cfg.loadBadMask) != 0u64" in text and "cfg.markGood(" in text:
                ln = _line_of_substr(lines, s_ln, e_ln, "(o & cfg.loadBadMask) != 0u64")
                findings.append(
                    (
                        "FIND-FP",
                        f"{barriers_rel}:{ln} (zMccLoadBarrierOnWeakOopFieldPreloaded): self-heal guard "
                        "checks `(o & cfg.loadBadMask) != 0u64` and invokes `zBarrierSelfHealLoadGood`, "
                        "missing load-good/mark-bad weak slots during MARK phase (where inline weak barrier "
                        "tests `markBadMask` at ThreadGCData+16), causing repeated spurious slow-path traps",
                    )
                )

    # [FIND-UNSOUND] 3: zMakeLoadGood checks `(raw & cfg.remappedOldMask) == 0u64` directly instead
    # of `cfg.isOldLoadGood(ptr)` (which applies `cfg.remapBits(raw)` for AArch64 complement mode).
    reloc_rel = "packages/rt_zgc_cycle/src/z_relocate.cj"
    reloc_path = os.path.join(rt_root, reloc_rel)
    if os.path.exists(reloc_path):
        with open(reloc_path, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
        blk = _find_func_block(lines, "public func zMakeLoadGood(")
        if blk:
            s_ln, e_ln, text = blk
            if "(raw & cfg.remappedOldMask) == 0u64" in text and "isOldLoadGood" not in text:
                ln = _line_of_substr(lines, s_ln, e_ln, "(raw & cfg.remappedOldMask) == 0u64")
                findings.append(
                    (
                        "FIND-UNSOUND",
                        f"{reloc_rel}:{ln} (zMakeLoadGood): generation dispatch tests raw uncomplemented "
                        "`(raw & cfg.remappedOldMask) == 0u64` instead of `cfg.isOldLoadGood(ptr)` "
                        "(`remapBits`); if called with `cfg.aarch64Complement == true` (supported by "
                        "`ZColorState.create(_, true)`), every old-bad pointer has 3 remap bits set so "
                        "`(raw & remappedOldMask) != 0`, misrouting old-gen relocation lookups to `ZH_YOUNG_FWD` "
                        "(latent while live `zHeapCreate`/`zColor` pass `aarch64Mode=false`)",
                    )
                )

    return findings


# =============================================================================
# 3. Independent Python BFS Model Checker (1-to-1 Mirror of SpecRtZgcBarriers.tla)
# =============================================================================

class SpecRtZgcBarriersBFS:
    def __init__(
        self,
        max_cycles=DEFAULT_MAX_CYCLES,
        bug_weak_mask=False,
        bug_spurious_trap=False,
        bug_non_cas_fwd=False,
        bug_bypass_watermark=False,
        bug_stale_fwd_reuse=False,
        bug_early_page_free=False,
        bug_skip_prune_pinned=False,
    ):
        self.max_cycles = max_cycles
        self.bug_weak_mask = bug_weak_mask
        self.bug_spurious_trap = bug_spurious_trap
        self.bug_non_cas_fwd = bug_non_cas_fwd
        self.bug_bypass_watermark = bug_bypass_watermark
        self.bug_stale_fwd_reuse = bug_stale_fwd_reuse
        self.bug_early_page_free = bug_early_page_free
        self.bug_skip_prune_pinned = bug_skip_prune_pinned

    def init_state(self):
        return (
            "IDLE",       # 0  gcPhase
            0,            # 1  cycle
            0,            # 2  colorEpoch
            0,            # 3  stackEpoch
            0,            # 4  slotColor
            "SRC",        # 5  slotLoc
            "NONE",       # 6  barrierVerdict
            False,        # 7  fwdInstalled
            0,            # 8  fwdEpoch
            "EMPTY",      # 9  fwdSlot
            "NONE",       # 10 fwdWinner
            False,        # 11 fwdDone
            False,        # 12 srcPageFreed
            0,            # 13 retainCount
            False,        # 14 mutRetained
            "SUSPENDED",  # 15 taskState
            0,            # 16 taskWatermark
            True,         # 17 taskHoldsRoot
            False,        # 18 stackRootPinned
            False,        # 19 stackRootDangled
        )

    def check_invariants(self, st):
        (
            gcPhase, cycle, colorEpoch, stackEpoch,
            slotColor, slotLoc, barrierVerdict,
            fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
            srcPageFreed, retainCount, mutRetained,
            taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled,
        ) = st

        # TypeOK
        if gcPhase not in ("IDLE", "RELOC_PAUSE1", "RELOC_SWEEP", "RELOC_PAUSE2", "CONC_RELOC"):
            return "TypeOK"
        if not (0 <= cycle <= self.max_cycles):
            return "TypeOK"
        if not (0 <= colorEpoch <= 3) or stackEpoch not in (0, 2, 4):
            return "TypeOK"
        if not (0 <= slotColor <= 3) or slotLoc not in ("SRC", "W1", "W2"):
            return "TypeOK"
        if barrierVerdict not in ("NONE", "FAST_GOOD", "SLOW_BAD", "FAST_BAD_ERR", "SLOW_GOOD_ERR"):
            return "TypeOK"
        if not (0 <= fwdEpoch <= self.max_cycles) or fwdSlot not in ("EMPTY", "W1", "W2"):
            return "TypeOK"
        if fwdWinner not in ("NONE", "W1", "W2") or not (0 <= retainCount <= 2):
            return "TypeOK"
        if taskState not in ("SUSPENDED", "SCANNING", "RUNNING") or not (0 <= taskWatermark <= 5):
            return "TypeOK"

        # BarrierSoundness
        if barrierVerdict == "FAST_BAD_ERR":
            return "BarrierSoundness"
        if gcPhase == "CONC_RELOC" and fwdInstalled and slotColor == colorEpoch and fwdWinner != "NONE":
            if slotLoc != fwdWinner:
                return "BarrierSoundness"

        # BarrierCompleteness
        if barrierVerdict == "SLOW_GOOD_ERR":
            return "BarrierCompleteness"

        # ForwardingUniqueWinner
        if fwdWinner != "NONE" and fwdSlot != fwdWinner:
            return "ForwardingUniqueWinner"

        # ForwardingEpochFresh
        if fwdInstalled and fwdEpoch != cycle:
            return "ForwardingEpochFresh"
        if gcPhase == "IDLE" and fwdInstalled:
            return "ForwardingEpochFresh"

        # NoPrematurePageFree
        if srcPageFreed and not (fwdDone and retainCount == 0 and not mutRetained):
            return "NoPrematurePageFree"

        # SuspendedStackWatermarkMutex
        if taskState == "SCANNING" and not (taskWatermark % 2 == 1 and taskWatermark == stackEpoch + 1):
            return "SuspendedStackWatermarkMutex"
        if taskState == "RUNNING" and not (taskWatermark % 2 == 0 and taskWatermark == stackEpoch):
            return "SuspendedStackWatermarkMutex"

        # StackMapRootPreserved
        if stackRootDangled:
            return "StackMapRootPreserved"
        if gcPhase == "CONC_RELOC" and stackRootPinned and fwdInstalled:
            return "StackMapRootPreserved"

        return None

    def next_states(self, st):
        (
            gcPhase, cycle, colorEpoch, stackEpoch,
            slotColor, slotLoc, barrierVerdict,
            fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
            srcPageFreed, retainCount, mutRetained,
            taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled,
        ) = st
        out = []

        # 1. GcStartRelocPause1
        if gcPhase == "IDLE" and cycle < self.max_cycles and taskState != "SCANNING":
            n_cycle = cycle + 1
            n_stack_ep = stackEpoch + 2
            n_fwd_ep = cycle if (self.bug_stale_fwd_reuse and cycle > 0) else n_cycle
            n_fwd_slot = fwdSlot if (self.bug_stale_fwd_reuse and cycle > 0) else "EMPTY"
            n_fwd_win = fwdWinner if (self.bug_stale_fwd_reuse and cycle > 0) else "NONE"
            n_twm = n_stack_ep if taskState == "RUNNING" else taskWatermark
            out.append((
                "RELOC_PAUSE1", n_cycle, colorEpoch, n_stack_ep,
                slotColor, slotLoc, barrierVerdict,
                True, n_fwd_ep, n_fwd_slot, n_fwd_win, False,
                False, 1, False,
                taskState, n_twm, taskHoldsRoot, False, stackRootDangled,
            ))

        # 2. GcLeavePause1ToSweep
        if gcPhase == "RELOC_PAUSE1":
            out.append((
                "RELOC_SWEEP", cycle, colorEpoch, stackEpoch,
                slotColor, slotLoc, barrierVerdict,
                fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                srcPageFreed, retainCount, mutRetained,
                taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled,
            ))

        # 3. WorkerClaimSuspendedStack
        if gcPhase == "RELOC_SWEEP" and taskState == "SUSPENDED" and taskWatermark < stackEpoch and (taskWatermark % 2) == 0:
            out.append((
                gcPhase, cycle, colorEpoch, stackEpoch,
                slotColor, slotLoc, barrierVerdict,
                fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                srcPageFreed, retainCount, mutRetained,
                "SCANNING", stackEpoch + 1, taskHoldsRoot, stackRootPinned, stackRootDangled,
            ))

        # 4. WorkerFinishSuspendedStack
        if gcPhase == "RELOC_SWEEP" and taskState == "SCANNING" and taskWatermark == stackEpoch + 1:
            out.append((
                gcPhase, cycle, colorEpoch, stackEpoch,
                slotColor, slotLoc, barrierVerdict,
                fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                srcPageFreed, retainCount, mutRetained,
                "SUSPENDED", stackEpoch, taskHoldsRoot, stackRootPinned or taskHoldsRoot, stackRootDangled,
            ))

        # 5. CarrierDispatchTask
        if gcPhase in ("IDLE", "RELOC_SWEEP", "CONC_RELOC") and taskState == "SUSPENDED" and (taskWatermark % 2) == 0:
            if self.bug_bypass_watermark and taskWatermark < stackEpoch:
                n_twm = taskWatermark
                n_pin = stackRootPinned
            else:
                n_twm = stackEpoch
                n_pin = (stackRootPinned or taskHoldsRoot) if (gcPhase == "RELOC_SWEEP" and taskWatermark < stackEpoch) else stackRootPinned
            out.append((
                gcPhase, cycle, colorEpoch, stackEpoch,
                slotColor, slotLoc, barrierVerdict,
                fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                srcPageFreed, retainCount, mutRetained,
                "RUNNING", n_twm, taskHoldsRoot, n_pin, stackRootDangled,
            ))

        # 6. CarrierParkTask
        if gcPhase in ("IDLE", "RELOC_SWEEP", "CONC_RELOC") and taskState == "RUNNING":
            n_pin = (stackRootPinned or taskHoldsRoot) if gcPhase == "RELOC_SWEEP" else stackRootPinned
            out.append((
                gcPhase, cycle, colorEpoch, stackEpoch,
                slotColor, slotLoc, barrierVerdict,
                fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                srcPageFreed, retainCount, mutRetained,
                "SUSPENDED", taskWatermark, taskHoldsRoot, n_pin, stackRootDangled,
            ))

        # 7. TaskToggleRoot
        if gcPhase in ("IDLE", "RELOC_SWEEP") and taskState == "RUNNING":
            out.append((
                gcPhase, cycle, colorEpoch, stackEpoch,
                slotColor, slotLoc, barrierVerdict,
                fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                srcPageFreed, retainCount, mutRetained,
                taskState, taskWatermark, not taskHoldsRoot, stackRootPinned, stackRootDangled,
            ))

        # 8. GcPause2Commit
        if gcPhase == "RELOC_SWEEP" and taskState != "SCANNING" and (self.bug_bypass_watermark or taskWatermark == stackEpoch):
            final_pinned = stackRootPinned or (taskState == "RUNNING" and taskHoldsRoot)
            prune = final_pinned and (not self.bug_skip_prune_pinned)
            out.append((
                "RELOC_PAUSE2", cycle, (colorEpoch + 1) % 4, stackEpoch,
                slotColor, slotLoc, "NONE",
                False if prune else fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                srcPageFreed, 0 if prune else retainCount, mutRetained,
                taskState, taskWatermark, taskHoldsRoot, final_pinned,
                stackRootDangled or (((not final_pinned) or self.bug_skip_prune_pinned) and taskHoldsRoot),
            ))

        # 9. GcStartConcReloc
        if gcPhase == "RELOC_PAUSE2":
            out.append((
                "CONC_RELOC", cycle, colorEpoch, stackEpoch,
                slotColor, slotLoc, barrierVerdict,
                fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                srcPageFreed, retainCount, mutRetained,
                taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled,
            ))

        # 10. InlineLoadBarrierFastPath
        if gcPhase in ("IDLE", "RELOC_SWEEP", "CONC_RELOC"):
            if slotColor == colorEpoch:
                v = "SLOW_GOOD_ERR" if self.bug_spurious_trap else "FAST_GOOD"
                out.append((
                    gcPhase, cycle, colorEpoch, stackEpoch,
                    slotColor, slotLoc, v,
                    fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                    srcPageFreed, retainCount, mutRetained,
                    taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled,
                ))
            elif self.bug_weak_mask:
                out.append((
                    gcPhase, cycle, colorEpoch, stackEpoch,
                    slotColor, slotLoc, "FAST_BAD_ERR",
                    fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                    srcPageFreed, retainCount, mutRetained,
                    taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled,
                ))

        # 11. InlineLoadBarrierSlowHeal
        if gcPhase in ("IDLE", "RELOC_SWEEP", "CONC_RELOC") and slotColor != colorEpoch and ((not fwdInstalled) or fwdSlot != "EMPTY"):
            out.append((
                gcPhase, cycle, colorEpoch, stackEpoch,
                colorEpoch, fwdSlot if fwdInstalled else slotLoc, "SLOW_BAD",
                fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                srcPageFreed, retainCount, mutRetained,
                taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled,
            ))

        # 12. MutatorRetainForReloc
        if (
            gcPhase == "CONC_RELOC"
            and fwdInstalled
            and not fwdDone
            and fwdSlot == "EMPTY"
            and not mutRetained
            and retainCount > 0
        ):
            out.append((
                gcPhase, cycle, colorEpoch, stackEpoch,
                slotColor, slotLoc, barrierVerdict,
                fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, fwdDone,
                srcPageFreed, retainCount + 1, True,
                taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled,
            ))

        # 13. MutatorCasForward
        if gcPhase == "CONC_RELOC" and fwdInstalled and mutRetained and not srcPageFreed:
            if fwdSlot == "EMPTY":
                n_slot = "W2"
                n_win = "W2" if fwdWinner == "NONE" else fwdWinner
                n_loc = "W2"
            elif self.bug_non_cas_fwd:
                n_slot = "W2"
                n_win = fwdWinner
                n_loc = "W2"
            else:
                n_slot = fwdSlot
                n_win = fwdWinner
                n_loc = fwdSlot
            out.append((
                gcPhase, cycle, colorEpoch, stackEpoch,
                colorEpoch, n_loc, "SLOW_BAD",
                fwdInstalled, fwdEpoch, n_slot, n_win, fwdDone,
                srcPageFreed, retainCount - 1, False,
                taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled,
            ))

        # 14. WorkerCasForward
        if gcPhase == "CONC_RELOC" and fwdInstalled and not fwdDone and not srcPageFreed:
            if fwdSlot == "EMPTY":
                n_slot = "W1"
                n_win = "W1" if fwdWinner == "NONE" else fwdWinner
            elif self.bug_non_cas_fwd:
                n_slot = "W1"
                n_win = fwdWinner
            else:
                n_slot = fwdSlot
                n_win = fwdWinner
            out.append((
                gcPhase, cycle, colorEpoch, stackEpoch,
                slotColor, slotLoc, barrierVerdict,
                fwdInstalled, fwdEpoch, n_slot, n_win, fwdDone,
                srcPageFreed, retainCount, mutRetained,
                taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled,
            ))

        # 15. WorkerMarkDoneAndFree
        if (
            gcPhase == "CONC_RELOC"
            and fwdInstalled
            and not srcPageFreed
            and fwdSlot != "EMPTY"
            and (self.bug_early_page_free or not mutRetained)
        ):
            n_rc = retainCount - 1 if mutRetained else 0
            out.append((
                gcPhase, cycle, colorEpoch, stackEpoch,
                slotColor, slotLoc, barrierVerdict,
                fwdInstalled, fwdEpoch, fwdSlot, fwdWinner, True,
                True, n_rc, mutRetained,
                taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled,
            ))

        # 16. GcFinishRelocCycle
        if gcPhase == "CONC_RELOC" and ((not fwdInstalled) or (srcPageFreed and not mutRetained)):
            out.append((
                "IDLE", cycle, colorEpoch, stackEpoch,
                colorEpoch, fwdSlot if fwdInstalled else slotLoc, "NONE",
                fwdInstalled if self.bug_stale_fwd_reuse else False,
                fwdEpoch,
                fwdSlot if self.bug_stale_fwd_reuse else "EMPTY",
                fwdWinner if self.bug_stale_fwd_reuse else "NONE",
                False, False, 0, False,
                taskState, taskWatermark, taskHoldsRoot, stackRootPinned, stackRootDangled,
            ))

        return out


def run_bfs(checker, expected_violation=None):
    init = checker.init_state()
    seen = {init}
    q = deque([init])
    while q:
        st = q.popleft()
        viol = checker.check_invariants(st)
        if viol is not None:
            if expected_violation is None:
                return False, len(seen), len(q), viol
            if viol == expected_violation or (
                isinstance(expected_violation, (tuple, set)) and viol in expected_violation
            ):
                return True, len(seen), len(q), viol
            return False, len(seen), len(q), viol
        for nxt in checker.next_states(st):
            if nxt not in seen:
                seen.add(nxt)
                q.append(nxt)
    if expected_violation is not None:
        return False, len(seen), 0, None
    return True, len(seen), 0, None


# =============================================================================
# 4. TLC Model Checker via TLC_HOME
# =============================================================================

def run_tlc(suite_dir, overrides=None, timeout=120):
    java = os.environ.get("JAVA") or ((os.getenv("JAVA") or shutil.which("java") or "java") if os.path.exists((os.getenv("JAVA") or shutil.which("java") or "java")) else shutil.which("java"))
    jar = next((p for p in (os.getenv("TLC_JAR"), os.getenv("TLA2TOOLS_JAR"), "tla2tools.jar", "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar") if p and os.path.exists(p)), None)
    if not java or not jar:
        return None, "SKIP: TLC not available (java / tla2tools.jar)", None, None

    tmpdir = tempfile.mkdtemp(prefix="tlc_zgc_barriers_")
    try:
        tla_dst = os.path.join(tmpdir, "SpecRtZgcBarriers.tla")
        shutil.copy2(os.path.join(suite_dir, "SpecRtZgcBarriers.tla"), tla_dst)
        cfg_dst = os.path.join(tmpdir, "SpecRtZgcBarriers.cfg")
        if overrides is None:
            shutil.copy2(os.path.join(suite_dir, "SpecRtZgcBarriers.cfg"), cfg_dst)
        else:
            consts = {
                "MaxCycles": str(DEFAULT_MAX_CYCLES),
                "BugWeakMask": "FALSE",
                "BugSpuriousTrap": "FALSE",
                "BugNonCasForward": "FALSE",
                "BugBypassWatermark": "FALSE",
                "BugStaleForwardReuse": "FALSE",
                "BugEarlyPageFree": "FALSE",
                "BugSkipPrunePinned": "FALSE",
            }
            consts.update(overrides)
            lines = ["SPECIFICATION Spec", "CONSTANTS"]
            for k, v in consts.items():
                lines.append(f"    {k} = {v}")
            lines.extend([
                "INVARIANTS",
                "    TypeOK",
                "    BarrierSoundness",
                "    BarrierCompleteness",
                "    ForwardingUniqueWinner",
                "    ForwardingEpochFresh",
                "    NoPrematurePageFree",
                "    SuspendedStackWatermarkMutex",
                "    StackMapRootPreserved",
                "CHECK_DEADLOCK FALSE",
            ])
            with open(cfg_dst, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")

        metadir = os.path.join(tmpdir, "meta")
        cmd = [
            java,
            "-XX:+UseSerialGC",
            "-Xmx512m",
            "-Xss4m",
            "-cp",
            jar,
            "tlc2.TLC",
            "-config",
            cfg_dst,
            "-metadir",
            metadir,
            "-deadlock",
            "-workers",
            "1",
            tla_dst,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=tmpdir)
        out = proc.stdout + proc.stderr
        distinct = None
        left = None
        m = re.search(r"(\d+)\s+distinct states found,\s+(\d+)\s+states left on queue", out)
        if m:
            distinct = int(m.group(1))
            left = int(m.group(2))
        return proc.returncode, out, distinct, left
    except subprocess.TimeoutExpired:
        return None, "TLC timed out", None, None
    except Exception as exc:
        return None, f"TLC error: {exc}", None, None
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description="ZGC Barriers, StateWord & StackMap Formal Suite")
    parser.add_argument("--rt", default=None, help="Path to runtime repo (default: $RT_ROOT or repos/cjcj-runtime)")
    args = parser.parse_args()
    rt_root = resolve_rt_root(args)

    t_start = time.time()
    all_ok = True

    print("=== SpecRtZgcBarriers: Bidirectional ZGC Barriers, StateWord, Forwarding & StackMap Suite ===")
    print(f"Runtime: {rt_root}")

    # 1. Anchor checks
    print("\n--- 1. Anchor Checks ---")
    anc_ok, _, _ = check_anchors(rt_root)
    if not anc_ok:
        all_ok = False

    # 2. Static source audit (non-blocking)
    print("\n--- 2. Static Source Audit (Non-Blocking Findings) ---")
    findings = audit_source(rt_root)
    if findings:
        for tag, msg in findings:
            print(f"  [{tag}] {msg}")
    else:
        print("  (no findings)")

    # 3. Z3 QF_BV SMT verification
    print("\n--- 3. Z3 QF_BV SMT Verification ---")
    smt_script = os.path.join(HERE, "check_spec_rt_zgc_barriers_smt.py")
    try:
        proc = subprocess.run([sys.executable, "-I", smt_script], capture_output=True, text=True, timeout=60)
        if proc.stdout:
            print(proc.stdout.rstrip())
        if proc.returncode != 0:
            print(f"  FAIL  SMT checker exited {proc.returncode}")
            if proc.stderr:
                print(proc.stderr.rstrip())
            all_ok = False
    except subprocess.TimeoutExpired:
        print("  FAIL  SMT checker timed out")
        all_ok = False

    # 4. Python BFS model checking
    print("\n--- 4. Python BFS Model Checking ---")
    bfs_fixed = SpecRtZgcBarriersBFS()
    ok, bfs_states, bfs_left, viol = run_bfs(bfs_fixed)
    if ok and bfs_left == 0:
        print(f"  PASS  BFS fixed protocol ({bfs_states} distinct states, {bfs_left} left on queue, 0 violations)")
    else:
        print(f"  FAIL  BFS fixed protocol violated {viol} ({bfs_states} states, {bfs_left} left)")
        all_ok = False

    mutants = [
        ("BugWeakMask", {"bug_weak_mask": True}, {"BugWeakMask": "TRUE"}, ("BarrierSoundness",)),
        ("BugSpuriousTrap", {"bug_spurious_trap": True}, {"BugSpuriousTrap": "TRUE"}, ("BarrierCompleteness",)),
        ("BugNonCasForward", {"bug_non_cas_fwd": True}, {"BugNonCasForward": "TRUE"}, ("ForwardingUniqueWinner",)),
        ("BugBypassWatermark", {"bug_bypass_watermark": True}, {"BugBypassWatermark": "TRUE"}, ("SuspendedStackWatermarkMutex",)),
        ("BugStaleForwardReuse", {"bug_stale_fwd_reuse": True}, {"BugStaleForwardReuse": "TRUE"}, ("ForwardingEpochFresh",)),
        ("BugEarlyPageFree", {"bug_early_page_free": True}, {"BugEarlyPageFree": "TRUE"}, ("NoPrematurePageFree",)),
        ("BugSkipPrunePinned", {"bug_skip_prune_pinned": True}, {"BugSkipPrunePinned": "TRUE"}, ("StackMapRootPreserved",)),
    ]

    for name, py_kw, _, expected_invs in mutants:
        checker = SpecRtZgcBarriersBFS(**py_kw)
        caught, states, _, got = run_bfs(checker, expected_violation=set(expected_invs))
        if caught:
            print(f"  PASS  BFS negative control {name} caught {got} ({states} states)")
        else:
            print(f"  FAIL  BFS negative control {name} missed {expected_invs} (got={got}, {states} states)")
            all_ok = False

    # 5. TLC model checking via TLC_HOME
    print("\n--- 5. TLC Model Checking (TLC_HOME) ---")
    rc, output, tlc_distinct, tlc_left = run_tlc(HERE)
    tlc_available = not (rc is None and output.startswith("SKIP:"))
    if not tlc_available:
        print(f"  {output}")
        all_ok = False
    elif rc is None:
        print(f"  FAIL  {output}")
        all_ok = False
    elif rc == 0 and tlc_left == 0 and ("No error has been found" in output):
        if tlc_distinct == bfs_states:
            print(
                f"  PASS  TLC fixed protocol ({tlc_distinct} distinct states, {tlc_left} left on queue, "
                f"exact parity with BFS={bfs_states})"
            )
        else:
            print(f"  FAIL  TLC/BFS state count mismatch: TLC={tlc_distinct} vs BFS={bfs_states}")
            all_ok = False
    else:
        print(f"  FAIL  TLC fixed protocol failed (rc={rc}, distinct={tlc_distinct}, left={tlc_left})")
        for line in output.splitlines():
            if any(k in line for k in ("Error", "Invariant", "states")):
                print(f"    {line.strip()}")
        all_ok = False

    if tlc_available:
        for name, _, tlc_ov, expected_invs in mutants:
            rc, output, distinct, _ = run_tlc(HERE, overrides=tlc_ov, timeout=60)
            if rc is None:
                print(f"  FAIL  TLC negative control {name}: {output}")
                all_ok = False
            else:
                matched = next((inv for inv in expected_invs if f"Invariant {inv} is violated" in output), None)
                if matched:
                    print(f"  PASS  TLC negative control {name} caught {matched} ({distinct} states)")
                else:
                    print(f"  FAIL  TLC negative control {name} did not catch {expected_invs} (rc={rc})")
                    for line in output.splitlines():
                        if any(k in line for k in ("Error", "Invariant", "states")):
                            print(f"    {line.strip()}")
                    all_ok = False

    elapsed = time.time() - t_start
    print(f"\n=== Completed in {elapsed:.2f}s ===")
    if all_ok:
        print("All checks passed.")
        return 0
    print("Some checks failed.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
