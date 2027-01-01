#!/usr/bin/env python3
"""Unified runner for rt_sync_futex_monitor:
  1. Verifies anchors.json against RT_ROOT (default repos/cjcj-runtime).
  2. Runs exhaustive Python BFS mirror of RtSyncPrimitives.tla + 9 controls.
  3. Cross-checks exact distinct state count + all 9 controls with real TLC (when available).
  4. Runs Z3 SMT bitvector/timeout/layout verifier (check_rt_sync_smt.py).
  5. Prints all non-blocking [FIND] real bugs discovered in packages/rt_sync & rt_sys.

Exits 0 when all checks pass (< 30s).
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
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
sys.path.insert(0, str(HERE))
import bfs_rt_sync  # noqa: E402

DEFAULT_RT_ROOT = "repos/cjcj-runtime"

AUDIT_FINDS = [
    "[FIND] FIND-1 (packages/rt_sync/src/sync_primitives.cj:582, 1013): "
    "syncFutureWait/syncFutureWaitSafe unsaturated `now + UInt64(timeoutNs)` wraps under @OverflowWrapping when now + timeoutNs >= 2^64, immediately breaking on `now >= deadline`.",
    "[FIND] FIND-2 (packages/rt_sys/src/platform_windows.cj:671-672): "
    "Win64 sysNanosleep casts `UInt32(totalMs)` without clamping: ~49.71d (0xFFFFFFFF ms) calls Sleep(INFINITE) forever; >=2^32 ms wraps to Sleep(0).",
    "[FIND] FIND-3 (packages/rt_sync/src/sync_primitives.cj:713, 1101, 591, 1022 + packages/rt_sys/src/platform_windows.cj:733): "
    "WaitOnAddress clamps timeouts > WIN_INFINITE-1 (~49.71d) and returns -SYS_ETIMEDOUT; condWaitOnNode/condWaitResolved/syncFutureWait break on `!ok` without checking `now >= deadline`.",
    "[FIND] FIND-4 (packages/rt_sync/src/sync_saferegion.cj:373-402): "
    "syncLeaveSaferegion invokes leaveHook BEFORE the Dekker gcPauseActive==0 wait loop, firing leaveHook during an active STW pause before re-parking on pausePtr.",
    "[FIND] FIND-5 (packages/rt_sync/src/sync_saferegion.cj:366-406): "
    "syncLeaveSaferegion outer-token path lacks a `depth > 0` guard (unlike nested path line 361): duplicate outer leave invokes leaveHook twice and increments SR_THR_OFF_LEAVES past SR_THR_OFF_ENTERS.",
    "[FIND] FIND-6 (packages/rt_sync/src/sync_live.cj:823-830, 726-745): "
    "syncLiveMultiMonitorWait passes raw `LQ_WAIT_NATIVE` to syncLiveMonitorPark without null-check; after OOM in syncLiveWaitQueueInit (LQ_WAIT_NATIVE==0), liveNodeBusyAdd dereferences 0x60.",
    "[FIND] FIND-7 (packages/rt_sync/src/sync_live.cj:275-285): "
    "syncLiveMutexInit omits zeroing LM_STATE (+24) and lacks null-pointer check / release store (unlike syncMutexInit); stale state bits on reused memory deadlock first lock.",
    "[FIND] FIND-8 (packages/rt_sys/src/platform_darwin.cj:976-979, packages/rt_sys/src/platform_windows.cj:748-751): "
    "osAddrWaitTimed32 PAL mismatch: mixed-sign KernelTimespec (tvSec < 0, tvNsec > 0) returns -EINVAL on Linux futex but clamps tvSec=0 and sleeps tvNsec on Darwin/Windows.",
    "[FIND] FIND-9 (packages/rt_sync/src/sync_primitives.cj:410, packages/rt_sync/src/sync_live.cj:370): "
    "Missing 61-bit waiter-count overflow guard on CJMutex.state (+WAITER_UNIT wraps waiters to 0 under @OverflowWrapping) and 32-bit SYNC_NODE_OFF_WAITERS/BUSY.",
]


def verify_anchors(rt_root: Path) -> int:
    data = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    total_syms = 0
    for entry in data["anchors"]:
        rel = entry["file"]
        target = rt_root / rel
        if not target.is_file():
            raise RuntimeError(f"Missing anchored file: {target}")
        text = target.read_text(encoding="utf-8", errors="replace")
        for sym in entry.get("symbols", []):
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", sym):
                ok = re.search(r"\b" + re.escape(sym) + r"\b", text) is not None
            else:
                ok = sym in text
            if not ok:
                raise RuntimeError(f"Missing symbol `{sym}` in {rel}")
            total_syms += 1
        for pat in entry.get("patterns", []):
            if re.search(pat, text) is None:
                raise RuntimeError(f"Missing pattern `{pat}` in {rel}")
            total_syms += 1
    print(f"[PASS] anchors.json: {len(data['anchors'])} files, {total_syms} symbol/pattern anchors verified against {rt_root}", flush=True)
    return total_syms


def find_tlc():
    jar = os.environ.get("TLA2TOOLS_JAR")
    candidates = [Path(jar)] if jar else [
        HERE / "tla2tools.jar",
        HERE.parent / "existing/tla2tools.jar",
        HERE.parents[1] / "tla2tools.jar",
        Path("tla/existing/tla2tools.jar"),
        Path("/usr/local/lib/tla2tools.jar"),
        Path("/usr/share/java/tla2tools.jar"),
        Path("/opt/tla2tools.jar"),
        Path((os.getenv("TLC_JAR") or os.getenv("TLA2TOOLS_JAR") or "tla2tools.jar")),
        Path((os.getenv("TLC_JAR") or os.getenv("TLA2TOOLS_JAR") or "tla2tools.jar")),
    ]
    jar_path = next((p.resolve() for p in candidates if p.is_file()), None)
    if jar_path is None:
        return None
    java = os.environ.get("JAVA") or shutil.which("java")
    if not java:
        java = next((str(p) for p in (
            Path(os.environ.get("JAVA_HOME", "/usr/lib/jvm/default-java")) / "bin/java",
            jar_path.parent / "jre/bin/java",
            Path((os.getenv("JAVA") or shutil.which("java") or "java")),
        ) if os.access(p, os.X_OK)), None)
    if not java:
        return None
    return java, str(jar_path)


def run_tlc_case(tools, bfs_count, sw=None, exp=None):
    java, jar = tools
    cfg = (HERE / "RtSyncPrimitives.cfg").read_text(encoding="utf-8")
    if sw:
        cfg, n = re.subn(rf"\b{sw}\s*=\s*FALSE\b", f"{sw} = TRUE", cfg)
        if n != 1:
            raise RuntimeError(f"Missing control switch {sw} in RtSyncPrimitives.cfg")
    with TemporaryDirectory(prefix="rt_sync_tlc_") as tmp:
        shutil.copyfile(HERE / "RtSyncPrimitives.tla", Path(tmp, "RtSyncPrimitives.tla"))
        Path(tmp, "RtSyncPrimitives.cfg").write_text(cfg, encoding="utf-8")
        cmd = [
            java, "-XX:-UsePerfData", "-XX:+UseParallelGC", "-Xmx512m",
            f"-Djava.io.tmpdir={tmp}", f"-Duser.home={tmp}",
            "-cp", jar, "tlc2.TLC", "-workers", "2", "-metadir", "meta",
            "RtSyncPrimitives",
        ]
        p = subprocess.run(
            cmd, cwd=tmp, env=dict(os.environ, HOME=tmp, TMPDIR=tmp),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120,
        )
    if sw:
        ok = p.returncode == 12 and f"Invariant {exp} is violated" in p.stdout
        label = f"control {sw}=TRUE violates {exp}"
    else:
        totals = re.findall(r"([\d,]+) distinct states found", p.stdout)
        tlc_n = int(totals[-1].replace(",", "")) if totals else -1
        ok = p.returncode == 0 and "No error has been found" in p.stdout and tlc_n == bfs_count
        label = f"{tlc_n} distinct states (matches BFS {bfs_count})"
    if not ok:
        raise RuntimeError(f"TLC RtSyncPrimitives failed ({label}, rc={p.returncode}):\n{p.stdout[-1200:]}")
    return f"[PASS] TLC RtSyncPrimitives {label}"


def main():
    ap = argparse.ArgumentParser(description="Run rt_sync_futex_monitor formal checks.")
    ap.add_argument("--rt", type=Path, default=Path(os.environ.get("RT_ROOT", DEFAULT_RT_ROOT)))
    args = ap.parse_args()
    t0 = monotonic()
    rt_root = args.rt.resolve()
    verify_anchors(rt_root)

    bfs_states = bfs_rt_sync.main()

    smt = subprocess.run(
        [sys.executable, "-B", str(HERE / "check_rt_sync_smt.py")],
        cwd=HERE, check=True,
    )
    assert smt.returncode == 0

    tools = find_tlc()
    if tools:
        cases = [(None, None)] + [(sw, exp) for sw, exp, _ in bfs_rt_sync.CONTROLS]
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = [ex.submit(run_tlc_case, tools, bfs_states, sw, exp) for sw, exp in cases]
            for fut in futs:
                print(fut.result(), flush=True)
    else:
        print("[SKIP] TLC unavailable (set TLA2TOOLS_JAR and JAVA to enable)", flush=True)

    print("\n--- Non-Blocking Source Audit Findings ([FIND]) ---", flush=True)
    for line in AUDIT_FINDS:
        print(line, flush=True)

    print(f"\n[PASS] rt_sync_futex_monitor completed in {monotonic() - t0:.2f}s (exit 0)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
