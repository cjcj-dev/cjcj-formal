#!/usr/bin/env python3
"""Run the ZGC relocate/mark race formal verification suite.

Exits 0 in <20s. Supports --runtime and RUNTIME_ROOT env var with default
repos/cjcj-runtime. Reports real concurrency defects found by static
source audit as non-blocking [FIND] with exact file:line.

Verifies:
  1. Source anchors (anchors.json) against the runtime tree.
  2. Static source audit of packages/rt_zgc_cycle/src & packages/rt_zgc/src.
  3. Z3 QF_BV SMT checks (check_zgc_relocate_mark_race_smt.py).
  4. Exhaustive Python BFS model checking mirroring ZgcRelocateMarkRace.tla
     1-to-1 (fixed protocol + 4 negative controls).
  5. TLC model checking in an isolated temp directory (cleaned on exit),
     asserting exact distinct-state parity with Python BFS and 0 states left
     on queue, plus all 4 negative controls.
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

DEFAULT_MAX_EPOCH = 2


def find_runtime(args):
    if args and args.runtime:
        return args.runtime
    return os.environ.get("RUNTIME_ROOT", "repos/cjcj-runtime")


def check_anchors(runtime_root):
    anchors_path = os.path.join(HERE, "anchors.json")
    if not os.path.exists(anchors_path):
        print("FAIL: anchors.json not found")
        return False
    with open(anchors_path, encoding="utf-8") as f:
        data = json.load(f)
    missing = 0
    total_syms = 0
    total_files = 0
    for anchor in data.get("anchors", []):
        total_files += 1
        fpath = os.path.join(runtime_root, anchor["file"])
        if not os.path.exists(fpath):
            print(f"  FAIL  anchor file missing: {anchor['file']}")
            missing += 1
            continue
        with open(fpath, encoding="utf-8", errors="replace") as f:
            content = f.read()
        for sym in anchor.get("symbols", []):
            total_syms += 1
            if sym not in content:
                print(f"  FAIL  symbol {sym} not found in {anchor['file']}")
                missing += 1
    if missing == 0:
        print(f"  PASS  anchors verified ({total_syms} symbols across {total_files} files)")
        return True
    print(f"  FAIL  {missing} anchor issues")
    return False


def _find_func_block(lines, func_sig):
    """Return (start_1idx, end_1idx, block_text) for a top-level func definition."""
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
        ln = lines[idx - 1]
        for ch in ln:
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


def report_finds(runtime_root):
    """Static source audit for real concurrency/marking/weakref defects.

    Returns a list of non-blocking [FIND] strings with exact file:line anchors.
    """
    finds = []

    # 1. Unattached-thread (m == 0) missing zMarkObjectGlobal fallback in
    #    marking keep-alive barriers (contrast z_mutator.cj:zPreStoreSlow and
    #    z_mcc_runtime.cj string dedup, which both fall back to zMarkObjectGlobal).
    unattached_targets = [
        (
            "packages/rt_zgc_cycle/src/z_mcc_barriers.cj",
            "public func zMccLoadBarrierOnWeakOopFieldPreloaded(",
            "weak-read keep-alive returns referent without calling zMarkObjectGlobal(h, addr) "
            "when zRuntimeCurrentMutator(h) == 0u64, permitting zClearWeakReferences and "
            "zSelectRelocationSet to reclaim the object while the unattached caller holds it",
        ),
        (
            "packages/rt_zgc_cycle/src/z_mcc_barriers.cj",
            "func zStoreNativeSlot(",
            "SATB keep-alive on overwritten static/native reference skips zMarkObjectGlobal(h, prev) "
            "when zRuntimeCurrentMutator(h) == 0u64",
        ),
        (
            "packages/rt_zgc_cycle/src/z_mcc_barriers.cj",
            "public func zMccAtomicSwapReference(",
            "SATB keep-alive on swapped-out prevAddr skips zMarkObjectGlobal(h, prevAddr) "
            "when zRuntimeCurrentMutator(h) == 0u64",
        ),
        (
            "packages/rt_zgc_cycle/src/z_mcc_runtime.cj",
            "public func zMccCrossAccessBarrier(",
            "cross-runtime export-handle keep-alive (which specifically serves foreign/unattached "
            "threads) skips zMarkObjectGlobal(h, addr) when zRuntimeCurrentMutator(h) == 0u64",
        ),
    ]
    for rel_path, sig, desc in unattached_targets:
        full_path = os.path.join(runtime_root, rel_path)
        if not os.path.exists(full_path):
            continue
        with open(full_path, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
        blk = _find_func_block(lines, sig)
        if not blk:
            continue
        s_ln, e_ln, text = blk
        if "zRuntimeCurrentMutator(h)" in text and "zMarkObject(" in text and "zMarkObjectGlobal(" not in text:
            hit_ln = _line_of_substr(lines, s_ln, e_ln, "zRuntimeCurrentMutator(h)")
            finds.append(f"{rel_path}:{hit_ln} ({sig.split('(')[0].split()[-1]}): {desc}")

    # 2. Missing SATB keep-alive on non-heap (!inHeap) slot in zMccAtomicCompareSwapReference.
    barriers_rel = "packages/rt_zgc_cycle/src/z_mcc_barriers.cj"
    barriers_path = os.path.join(runtime_root, barriers_rel)
    if os.path.exists(barriers_path):
        with open(barriers_path, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
        blk = _find_func_block(lines, "public func zMccAtomicCompareSwapReference(")
        if blk:
            s_ln, e_ln, text = blk
            if (
                "zStaticRootRegister(field)" in text
                and "zMarkObject(" not in text
                and "zMarkObjectGlobal(" not in text
            ):
                hit_ln = _line_of_substr(lines, s_ln, e_ln, "zStaticRootRegister(field)")
                finds.append(
                    f"{barriers_rel}:{hit_ln} (zMccAtomicCompareSwapReference): "
                    "when !inHeap (static/global AtomicReference), successful CAS overwrites "
                    "curAddr without SATB-marking curAddr during Z_PHASE_MARK (unlike "
                    "zStoreNativeSlot and zMccAtomicSwapReference)"
                )

    return finds


# ============ Python BFS model checker ============
# Exact 1-to-1 mirror of ZgcRelocateMarkRace.tla.

PH_IDLE = 0
PH_MARK = 1
PH_MARKC = 2
PH_RELOC = 3

PC_IDLE = 0
PC_COPYING = 1

OBJECTS = (1, 2)


class BFSChecker:
    def __init__(
        self,
        bug_no_satb=False,
        bug_early_free=False,
        bug_non_cas_fwd=False,
        bug_stale_fwd=False,
        max_epoch=DEFAULT_MAX_EPOCH,
    ):
        self.bug_no_satb = bug_no_satb
        self.bug_early_free = bug_early_free
        self.bug_non_cas_fwd = bug_non_cas_fwd
        self.bug_stale_fwd = bug_stale_fwd
        self.max_epoch = max_epoch

    def init_state(self):
        # State tuple mirrors all TLA+ variables in `vars`:
        #   0: phase
        #   1: epoch
        #   2: markBits (frozenset)
        #   3: markQueue (frozenset)
        #   4: satbQueue (frozenset)
        #   5: heapField (0 or 2)
        #   6: weakRef (0 or 2)
        #   7: weakCleared (bool)
        #   8: fwdTarget (tuple of len 2: obj1, obj2)
        #   9: gcObserved (tuple of len 2: obj1, obj2)
        #  10: fwdDone (bool)
        #  11: pageFreed (bool)
        #  12: pageRetainCount (int)
        #  13: relocPC (PC_IDLE or PC_COPYING)
        #  14: relocObj (0, 1, or 2)
        #  15: mutPC (m1, m2)
        #  16: mutRoot (m1, m2)
        #  17: mutTargetObj (m1, m2)
        #  18: mutDst (m1, m2)
        #  19: mutHealed (m1, m2)
        #  20: mutEpoch (m1, m2)
        return (
            PH_IDLE,
            0,
            frozenset(),
            frozenset(),
            frozenset(),
            2,
            2,
            False,
            (0, 0),
            (0, 0),
            False,
            False,
            0,
            PC_IDLE,
            0,
            (PC_IDLE, PC_IDLE),
            (1, 1),
            (0, 0),
            (0, 0),
            (False, False),
            (0, 0),
        )

    def successors(self, s):
        (
            phase,
            epoch,
            mb,
            mq,
            sq,
            hf,
            wr,
            wc,
            ft,
            gco,
            fd,
            pf,
            rc,
            rpc,
            robj,
            mpc,
            mroot,
            mtobj,
            mdst,
            mhealed,
            mep,
        ) = s

        nexts = []
        muts_idle = mpc[0] == PC_IDLE and mpc[1] == PC_IDLE

        # MutDropFieldPreGC
        if phase == PH_IDLE and epoch == 0 and hf == 2:
            nexts.append((
                phase, epoch, mb, mq, sq, 0, wr, wc,
                ft, gco, fd, pf, rc, rpc, robj,
                mpc, mroot, mtobj, mdst, mhealed, mep,
            ))

        # DriverMarkStart
        if phase == PH_IDLE and epoch < self.max_epoch and muts_idle:
            roots = frozenset(v for v in mroot if v in OBJECTS)
            nexts.append((
                PH_MARK, epoch + 1, roots, roots, frozenset(), hf, wr, False,
                ft, gco, fd, pf, rc, rpc, robj,
                mpc, mroot, mtobj, mdst, mhealed, mep,
            ))

        # DriverMarkEnd
        if phase == PH_MARK and len(mq) == 0 and muts_idle:
            final_marked = mb | sq
            new_wr = wr if wr in final_marked else 0
            nexts.append((
                PH_MARKC, epoch, final_marked, mq, frozenset(), hf, new_wr, True,
                ft, gco, fd, pf, rc, rpc, robj,
                mpc, mroot, mtobj, mdst, mhealed, mep,
            ))

        # DriverRelocStart
        if phase == PH_MARKC and muts_idle:
            nexts.append((
                PH_RELOC, epoch, mb, mq, sq, hf, wr, wc,
                (0, 0), (0, 0), False, False, 1, PC_IDLE, 0,
                mpc, mroot, mtobj, (0, 0), (False, False), mep,
            ))

        # DriverFreePage
        if phase == PH_RELOC and fd and not pf and (self.bug_early_free or rc == 0):
            nexts.append((
                phase, epoch, mb, mq, sq, hf, wr, wc,
                ft, gco, fd, True, rc, rpc, robj,
                mpc, mroot, mtobj, mdst, mhealed, mep,
            ))

        # DriverCompleteCycle
        if phase == PH_RELOC and pf and rpc == PC_IDLE and muts_idle:
            new_ft = ft if self.bug_stale_fwd else (0, 0)
            nexts.append((
                PH_IDLE, epoch, mb, mq, sq, hf, wr, False,
                new_ft, (0, 0), False, False, 0, rpc, robj,
                mpc, mroot, mtobj, (0, 0), (False, False), mep,
            ))

        # GcTraceObject
        if phase == PH_MARK and mq:
            for o in mq:
                if o == 1 and hf in OBJECTS:
                    new_mb = mb | {hf}
                    new_mq = (mq - {o}) | ({hf} if hf not in mb else frozenset())
                else:
                    new_mb = mb
                    new_mq = mq - {o}
                nexts.append((
                    phase, epoch, new_mb, new_mq, sq, hf, wr, wc,
                    ft, gco, fd, pf, rc, rpc, robj,
                    mpc, mroot, mtobj, mdst, mhealed, mep,
                ))

        # RelocPickObject
        if phase == PH_RELOC and rpc == PC_IDLE and not fd:
            for o in mb:
                if ft[o - 1] == 0:
                    nexts.append((
                        phase, epoch, mb, mq, sq, hf, wr, wc,
                        ft, gco, fd, pf, rc, PC_COPYING, o,
                        mpc, mroot, mtobj, mdst, mhealed, mep,
                    ))

        # RelocInsertObject
        if phase == PH_RELOC and rpc == PC_COPYING:
            idx = robj - 1
            if self.bug_non_cas_fwd or ft[idx] == 0:
                new_ft = (1, ft[1]) if idx == 0 else (ft[0], 1)
                new_gco = (1, gco[1]) if idx == 0 else (gco[0], 1)
            else:
                win = ft[idx]
                new_ft = ft
                new_gco = (win, gco[1]) if idx == 0 else (gco[0], win)
            nexts.append((
                phase, epoch, mb, mq, sq, hf, wr, wc,
                new_ft, new_gco, fd, pf, rc, PC_IDLE, 0,
                mpc, mroot, mtobj, mdst, mhealed, mep,
            ))

        # RelocFinishPage
        if phase == PH_RELOC and rpc == PC_IDLE and not fd:
            if all(ft[o - 1] != 0 for o in mb):
                nexts.append((
                    phase, epoch, mb, mq, sq, hf, wr, wc,
                    ft, gco, True, pf, rc - 1, rpc, robj,
                    mpc, mroot, mtobj, mdst, mhealed, mep,
                ))

        # Mutator actions for a in (0 -> "m1", 1 -> "m2")
        for a in (0, 1):
            my_dst = 2 if a == 0 else 3

            def upd(pair, val):
                return (val, pair[1]) if a == 0 else (pair[0], val)

            # MutCopyFieldToRoot(a)
            if phase == PH_MARK and mpc[a] == PC_IDLE and hf in OBJECTS and mroot[a] != hf:
                nexts.append((
                    phase, epoch, mb, mq, sq, hf, wr, wc,
                    ft, gco, fd, pf, rc, rpc, robj,
                    mpc, upd(mroot, hf), mtobj, mdst, mhealed, upd(mep, epoch),
                ))

            # MutOverwriteField(a)
            if phase == PH_MARK and mpc[a] == PC_IDLE and hf in OBJECTS:
                new_sq = sq if self.bug_no_satb else (sq | {hf})
                nexts.append((
                    phase, epoch, mb, mq, new_sq, 0, wr, wc,
                    ft, gco, fd, pf, rc, rpc, robj,
                    mpc, mroot, mtobj, mdst, mhealed, upd(mep, epoch),
                ))

            # MutWeakRead(a)
            if phase == PH_MARK and mpc[a] == PC_IDLE and wr in OBJECTS and mroot[a] != wr:
                nexts.append((
                    phase, epoch, mb, mq, sq | {wr}, hf, wr, wc,
                    ft, gco, fd, pf, rc, rpc, robj,
                    mpc, upd(mroot, wr), mtobj, mdst, mhealed, upd(mep, epoch),
                ))

            # MutLoadFastHeal(a)
            if (
                phase == PH_RELOC
                and mpc[a] == PC_IDLE
                and not mhealed[a]
                and mroot[a] in mb
                and ft[mroot[a] - 1] != 0
            ):
                dst_val = ft[mroot[a] - 1]
                nexts.append((
                    phase, epoch, mb, mq, sq, hf, wr, wc,
                    ft, gco, fd, pf, rc, rpc, robj,
                    mpc, mroot, mtobj, upd(mdst, dst_val), upd(mhealed, True), upd(mep, epoch),
                ))

            # MutRetainAndCopy(a)
            if (
                phase == PH_RELOC
                and mpc[a] == PC_IDLE
                and not mhealed[a]
                and mroot[a] in mb
                and ft[mroot[a] - 1] == 0
                and not fd
                and rc > 0
            ):
                nexts.append((
                    phase, epoch, mb, mq, sq, hf, wr, wc,
                    ft, gco, fd, pf, rc + 1, rpc, robj,
                    upd(mpc, PC_COPYING), mroot, upd(mtobj, mroot[a]), mdst, mhealed, upd(mep, epoch),
                ))

            # MutInsertAndRelease(a)
            if phase == PH_RELOC and mpc[a] == PC_COPYING:
                o = mtobj[a]
                idx = o - 1
                if self.bug_non_cas_fwd or ft[idx] == 0:
                    new_ft = (my_dst, ft[1]) if idx == 0 else (ft[0], my_dst)
                    chosen = my_dst
                else:
                    new_ft = ft
                    chosen = ft[idx]
                nexts.append((
                    phase, epoch, mb, mq, sq, hf, wr, wc,
                    new_ft, gco, fd, pf, rc - 1, rpc, robj,
                    upd(mpc, PC_IDLE), mroot, upd(mtobj, 0), upd(mdst, chosen), upd(mhealed, True), mep,
                ))

        return nexts

    def check_invariants(self, s):
        (
            phase,
            epoch,
            mb,
            mq,
            sq,
            hf,
            wr,
            wc,
            ft,
            gco,
            fd,
            pf,
            rc,
            rpc,
            robj,
            mpc,
            mroot,
            mtobj,
            mdst,
            mhealed,
            mep,
        ) = s

        violations = []

        # TypeOK
        if not (
            phase in (PH_IDLE, PH_MARK, PH_MARKC, PH_RELOC)
            and 0 <= epoch <= self.max_epoch
            and 0 <= rc <= 3
            and 0 <= mep[0] <= self.max_epoch
            and 0 <= mep[1] <= self.max_epoch
        ):
            violations.append("TypeOK")

        # NoLostMark
        if phase == PH_MARKC:
            for o in OBJECTS:
                if (mroot[0] == o or mroot[1] == o or hf == o) and o not in mb:
                    violations.append("NoLostMark")
                    break

        # NoPrematureFree
        if pf:
            if mpc[0] == PC_COPYING or mpc[1] == PC_COPYING:
                violations.append("NoPrematureFree")

        # ForwardingStable
        fwd_bad = False
        for i in (0, 1):
            if gco[i] != 0 and ft[i] != 0 and gco[i] != ft[i]:
                fwd_bad = True
        for a in (0, 1):
            if mhealed[a] and mroot[a] in OBJECTS and ft[mroot[a] - 1] != 0:
                if mdst[a] != ft[mroot[a] - 1]:
                    fwd_bad = True
        if fwd_bad:
            violations.append("ForwardingStable")

        # NoStaleForwarding
        if phase == PH_MARKC and (ft[0] != 0 or ft[1] != 0):
            violations.append("NoStaleForwarding")

        # EpochMonotone
        if mep[0] > epoch or mep[1] > epoch:
            violations.append("EpochMonotone")

        # WeakClearedConsistent
        if phase in (PH_MARKC, PH_RELOC) and wr in OBJECTS and wr not in mb:
            violations.append("WeakClearedConsistent")

        # RetainCountConsistent
        expected_rc = (1 if (phase == PH_RELOC and not fd) else 0) + (
            (1 if mpc[0] == PC_COPYING else 0) + (1 if mpc[1] == PC_COPYING else 0)
        )
        if rc != expected_rc:
            violations.append("RetainCountConsistent")

        return violations


def run_bfs(checker, expected_violation=None, max_states=100000):
    init = checker.init_state()
    init_viols = checker.check_invariants(init)
    if init_viols:
        if expected_violation and expected_violation in init_viols:
            return True, 1, 0, expected_violation
        return False, 1, 0, init_viols[0]

    visited = {init}
    queue = deque([init])
    while queue and len(visited) < max_states:
        s = queue.popleft()
        for ns in checker.successors(s):
            if ns not in visited:
                visited.add(ns)
                queue.append(ns)
                viols = checker.check_invariants(ns)
                if viols:
                    if expected_violation and expected_violation in viols:
                        return True, len(visited), len(queue), expected_violation
                    elif not expected_violation:
                        return False, len(visited), len(queue), viols[0]

    if expected_violation:
        return False, len(visited), len(queue), None
    if queue:
        return False, len(visited), len(queue), "StateCapExceeded"
    return True, len(visited), 0, None


# ============ TLC runner (always runs in isolated temp directory) ============


def run_tlc(suite_dir, overrides=None, timeout=120):
    java = (os.getenv("JAVA") or shutil.which("java") or "java")
    jar = (os.getenv("TLC_JAR") or os.getenv("TLA2TOOLS_JAR") or "tla2tools.jar")
    if not os.path.exists(java) or not os.path.exists(jar):
        return None, "SKIP: TLC not available", None, None

    tmpdir = tempfile.mkdtemp(prefix="tlc_zgc_reloc_")
    try:
        tla_src = os.path.join(suite_dir, "ZgcRelocateMarkRace.tla")
        tla_dst = os.path.join(tmpdir, "ZgcRelocateMarkRace.tla")
        shutil.copy2(tla_src, tla_dst)

        if overrides is None:
            cfg_dst = os.path.join(tmpdir, "ZgcRelocateMarkRace.cfg")
            shutil.copy2(os.path.join(suite_dir, "ZgcRelocateMarkRace.cfg"), cfg_dst)
        else:
            cfg_dst = os.path.join(tmpdir, "ZgcRelocateMarkRace.cfg")
            consts = {
                "BugNoSATB": "FALSE",
                "BugEarlyFree": "FALSE",
                "BugNonCasForward": "FALSE",
                "BugStaleForward": "FALSE",
                "MaxEpoch": str(DEFAULT_MAX_EPOCH),
            }
            consts.update(overrides)
            lines = ["SPECIFICATION Spec", "CONSTANTS"]
            for k, v in consts.items():
                lines.append(f"    {k} = {v}")
            lines.extend([
                "INVARIANTS",
                "    TypeOK",
                "    NoLostMark",
                "    NoPrematureFree",
                "    ForwardingStable",
                "    NoStaleForwarding",
                "    EpochMonotone",
                "    WeakClearedConsistent",
                "    RetainCountConsistent",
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
    except Exception as e:
        return None, f"TLC error: {e}", None, None
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", default=None)
    args = parser.parse_args()
    runtime_root = find_runtime(args)

    start = time.time()
    all_ok = True
    suite_dir = HERE

    print("=== ZGC Relocate/Mark Race Formal Verification Suite ===")
    print(f"Runtime: {runtime_root}")

    # 1. Check anchors
    print("\n--- Anchor Checks ---")
    if not check_anchors(runtime_root):
        all_ok = False

    # 2. Static source audit (non-blocking [FIND])
    print("\n--- Static Source Audit ---")
    finds = report_finds(runtime_root)
    if finds:
        for item in finds:
            print(f"[FIND] {item}")
    else:
        print("  (no findings)")

    # 3. Run SMT checks
    print("\n--- SMT Checks ---")
    smt_script = os.path.join(suite_dir, "check_zgc_relocate_mark_race_smt.py")
    try:
        proc = subprocess.run(
            [sys.executable, "-I", smt_script],
            capture_output=True,
            text=True,
            timeout=120,
        )
        print(proc.stdout.rstrip())
        if proc.returncode != 0:
            print(f"  FAIL  SMT script exited {proc.returncode}")
            if proc.stderr:
                print(proc.stderr)
            all_ok = False
    except subprocess.TimeoutExpired:
        print("  FAIL  SMT timed out")
        all_ok = False

    # 4. Run Python BFS model checking
    print("\n--- Python BFS Model Checking ---")
    bfs_fixed = BFSChecker()
    ok, bfs_states, bfs_left, viol = run_bfs(bfs_fixed)
    if ok and bfs_left == 0:
        print(f"  PASS  fixed protocol ({bfs_states} distinct states, {bfs_left} left on queue, 0 violations)")
    else:
        print(f"  FAIL  fixed protocol violated {viol} ({bfs_states} states, {bfs_left} left)")
        all_ok = False

    mutants = [
        ("BugNoSATB", {"bug_no_satb": True}, {"BugNoSATB": "TRUE"}, "NoLostMark"),
        ("BugEarlyFree", {"bug_early_free": True}, {"BugEarlyFree": "TRUE"}, "NoPrematureFree"),
        ("BugNonCasForward", {"bug_non_cas_fwd": True}, {"BugNonCasForward": "TRUE"}, "ForwardingStable"),
        ("BugStaleForward", {"bug_stale_fwd": True}, {"BugStaleForward": "TRUE"}, "NoStaleForwarding"),
    ]
    for name, py_kw, _, expected_inv in mutants:
        checker = BFSChecker(**py_kw)
        found, states, _, got = run_bfs(checker, expected_violation=expected_inv)
        if found:
            print(f"  PASS  BFS negative control {name} caught {got} ({states} states)")
        else:
            print(f"  FAIL  BFS negative control {name} missed {expected_inv} ({states} states)")
            all_ok = False

    # 5. Run TLC model checking
    print("\n--- TLC Model Checking ---")
    rc, output, tlc_distinct, tlc_left = run_tlc(suite_dir)
    tlc_available = not (rc is None and output.startswith("SKIP:"))
    if not tlc_available:
        print(f"  {output}")
    elif rc is None:
        print(f"  FAIL  {output}")
        all_ok = False
    elif rc == 0 and tlc_left == 0 and ("No error has been found" in output):
        if tlc_distinct == bfs_states:
            print(
                f"  PASS  TLC fixed protocol ({tlc_distinct} distinct states, {tlc_left} left on queue, "
                f"exact match with BFS={bfs_states})"
            )
        else:
            print(
                f"  FAIL  TLC/BFS state count mismatch: TLC={tlc_distinct} vs BFS={bfs_states}"
            )
            all_ok = False
    else:
        print(f"  FAIL  TLC fixed protocol failed (rc={rc}, distinct={tlc_distinct}, left={tlc_left})")
        for line in output.splitlines():
            if any(k in line for k in ("Error", "Invariant", "states")):
                print(f"    {line.strip()}")
        all_ok = False

    if tlc_available:
        for name, _, tlc_ov, expected_inv in mutants:
            rc, output, distinct, _ = run_tlc(suite_dir, overrides=tlc_ov, timeout=120)
            if rc is None:
                print(f"  FAIL  TLC negative control {name}: {output}")
                all_ok = False
            elif f"Invariant {expected_inv} is violated" in output:
                print(f"  PASS  TLC negative control {name} caught {expected_inv} ({distinct} states)")
            else:
                print(f"  FAIL  TLC negative control {name} did not catch {expected_inv} (rc={rc})")
                all_ok = False

    elapsed = time.time() - start
    print(f"\n=== Completed in {elapsed:.2f}s ===")
    if all_ok:
        print("All checks passed.")
        return 0
    print("Some checks failed.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
