#!/usr/bin/env python3
"""Unified formal verification runner for rt_wasm_jspi_linear_mem:
  1. Verifies anchors.json against --runtime / RUNTIME_ROOT (default repos/cjcj-runtime).
  2. Runs exhaustive Python BFS mirror of RtWasmJspiMem.tla + all 9 negative controls.
  3. Runs Z3 SMT bitvector/stack/futex verifier (check_rt_wasm_jspi_mem_smt.py, timeout=15000ms).
  4. Cross-checks exact distinct state count + all 9 negative controls with real TLC
     (via TLC_HOME or JAVA/TLA2TOOLS_JAR when available).
  5. Reports all real safety/concurrency defects discovered in packages/rt_wasm/ as
     non-blocking [FIND] entries with exact file:line anchors.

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
import bfs_rt_wasm_jspi_mem  # noqa: E402

DEFAULT_RUNTIME_ROOT = "repos/cjcj-runtime"

AUDIT_FINDS = [
    "[FIND] FIND-1 (packages/rt_wasm/wasm_atomics.cj:171-177, 187-189; impact packages/rt_wasm/wasm_gc.cj:972, 1084 & packages/rt_wasm/wasm_eh_reactor_jspi.cj:677): "
    "cjw_selfhost_memory_size() computes UInt32(sbrk(0)) >> 16u32; at 65536 Wasm pages (4 GiB), sbrk(0) wraps mod 2^32 to 0, collapsing g_gcMemEnd=0 in collectLocked/cjw_gc_verify_heap (tripping checkTypeSlow integrity aborts) and limit=0 in validMetadataHeader.",
    "[FIND] FIND-2 (packages/rt_wasm/wasm_eh_reactor_jspi.cj:1207-1224; asm packages/rt_wasm/asm/wasm_eh_jspi.cj:124-126, 155-166, 266-268, 297-305): "
    "cjw_fiber_resume_unwind misclassifies an asynchronous JSPI Promise rejection as a synchronous throw whenever the original host/parent context is active at a deeper linear stack (curSP < savedHostSP), restoring stale savedHostSP on fiber unwind and silently discarding live caller frames and CjwRootFrames.",
    "[FIND] FIND-3 (packages/rt_wasm/wasm_eh_reactor_jspi.cj:1132-1154, 1223): "
    "cjw_fiber_resume_unwind unconditionally passes propagateExc=true to enterFiberEx; on an asynchronous JSPI rejection while the resuming host/event-loop context is inside a catch block (cur->inFlightException != 0), enterFiberEx zeroes and steals cur's unrelated inFlightException into the rejecting fiber.",
    "[FIND] FIND-4 (packages/rt_wasm/wasm_eh_reactor_jspi.cj:1089-1091, 1110, 1123, 1144, 1152, 1190, 1212, 1241, 1277, 1295, 1323, 1344, 1365 vs packages/rt_wasm/asm/wasm_worker.cj:24-31, 74): "
    "Under cjw_threads==\"on\", g_activeFiber, g_suspendedList, and g_hostSuspension are process-wide non-TLS non-atomic globals (unlike .tbss.cjw_worker); concurrent workers overwrite each other's active fiber/suspension state, corrupt fiber->parent chains, and trigger spurious checkFiberStack/jspiExitSuspend traps.",
    "[FIND] FIND-5 (packages/rt_wasm/wasm_gc.cj:974, 1002-1004 & packages/rt_wasm/wasm_threads.cj:428-458, 186-191): "
    "cjw_world_stop holds the non-reentrant spinlock g_registryLock until cjw_world_resume (wasm_gc.cj:1004), while collectLocked invokes cjw_selfhost_gc_hook(0/1) inside the STW window (lines 974, 1002); under threads=ON any GC hook calling thread queries (cjw_thread_counts / CJ_MCC_GetCJThreadNumber / CJ_MRT_GetCJThreadState) self-deadlocks on g_registryLock.",
    "[FIND] FIND-6 (packages/rt_wasm/wasm_threads.cj:971-983 vs 882-886): "
    "defaultAtomicWait32 normalizes both ns < 0 and Int64.Max (0x7FFFFFFFFFFFFFFF) to -1i64 for infinite wait, whereas cjw_wait_word's g_hasAtomicWaitHook branch forwards raw ns without normalizing Int64.Max, diverging on infinite-timeout waits in hook-backed hosts (e.g. JS Atomics.wait).",
    "[FIND] FIND-7 (packages/rt_wasm/wasm_atomics.cj:275-282, 322-339, 353, 358-393; packages/rt_wasm/wasm_heap.cj:1360; packages/rt_wasm/wasm_gc.cj:915-922): "
    "envScratchPtr() shares one mutable global 32-byte buffer g_shEnvScratch; under threads=ON, unlocked cjw_selfhost_prepare()->initSelfhostDiagnostics() races with locked ensureHeap()/cjw_gc_enable()->cjw_selfhost_env() writing different CJ_WASM_* names into the same buffer.",
    "[FIND] FIND-8 (packages/rt_wasm/wasm_wasip3.cj:563-568): "
    "cabi_realloc rounds allocSize = (newSize + unit - 1) & ~(unit - 1) without validating that align is a power of two; for any non-power-of-two align >= 5 (e.g. align=5, newSize=1), allocSize is not a multiple of unit, causing aligned_alloc failure/trap.",
]


def verify_anchors(runtime_root: Path) -> int:
    data = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    total = 0
    for entry in data["anchors"]:
        rel = entry["file"]
        target = runtime_root / rel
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
            total += 1
        for pat in entry.get("patterns", []):
            if re.search(pat, text) is None:
                raise RuntimeError(f"Missing pattern `{pat}` in {rel}")
            total += 1
    print(
        f"[PASS] anchors.json: {len(data['anchors'])} files, {total} symbol/pattern anchors verified against {runtime_root}",
        flush=True,
    )
    return total


def find_tlc():
    jar = os.environ.get("TLA2TOOLS_JAR")
    candidates = [Path(jar)] if jar else [
        Path((os.getenv("TLC_JAR") or os.getenv("TLA2TOOLS_JAR") or "tla2tools.jar")),
        HERE / "tla2tools.jar",
        HERE.parent / "existing/tla2tools.jar",
        Path("tla/existing/tla2tools.jar"),
        Path("/usr/local/lib/tla2tools.jar"),
        Path("/usr/share/java/tla2tools.jar"),
        Path("/opt/tla2tools.jar"),
        Path((os.getenv("TLC_JAR") or os.getenv("TLA2TOOLS_JAR") or "tla2tools.jar")),
    ]
    jar_path = next((p.resolve() for p in candidates if p.is_file()), None)
    if jar_path is None:
        return None
    java = os.environ.get("JAVA") or shutil.which("java")
    if not java:
        java = next((str(p) for p in (
            Path((os.getenv("JAVA") or shutil.which("java") or "java")),
            jar_path.parent / "jre/bin/java",
            Path(os.environ.get("JAVA_HOME", "/usr/lib/jvm/default-java")) / "bin/java",
        ) if os.access(p, os.X_OK)), None)
    if not java:
        return None
    return java, str(jar_path)


def run_tlc_case(tools, bfs_count, sw=None, exp=None):
    java, jar = tools
    cfg = (HERE / "RtWasmJspiMem.cfg").read_text(encoding="utf-8")
    if sw:
        cfg, n = re.subn(rf"\b{sw}\s*=\s*FALSE\b", f"{sw} = TRUE", cfg)
        if n != 1:
            raise RuntimeError(f"Missing control switch {sw} in RtWasmJspiMem.cfg")
    with TemporaryDirectory(prefix="rt_wasm_tlc_") as tmp:
        shutil.copyfile(HERE / "RtWasmJspiMem.tla", Path(tmp, "RtWasmJspiMem.tla"))
        Path(tmp, "RtWasmJspiMem.cfg").write_text(cfg, encoding="utf-8")
        cmd = [
            java, "-XX:-UsePerfData", "-XX:+UseParallelGC", "-Xmx512m",
            f"-Djava.io.tmpdir={tmp}", f"-Duser.home={tmp}",
            "-cp", jar, "tlc2.TLC", "-workers", "2", "-metadir", "meta",
            "RtWasmJspiMem",
        ]
        p = subprocess.run(
            cmd, cwd=tmp, env=dict(os.environ, HOME=tmp, TMPDIR=tmp),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120,
        )
    if sw:
        ok = p.returncode == 12 and f"Invariant {exp} is violated" in p.stdout
        label = f"control {sw}=TRUE violates {exp}"
    else:
        totals = re.findall(r"([\d,]+) distinct states found, 0 states left", p.stdout)
        tlc_n = int(totals[-1].replace(",", "")) if totals else -1
        ok = p.returncode == 0 and "No error has been found" in p.stdout and tlc_n == bfs_count
        label = f"{tlc_n} distinct states (matches BFS {bfs_count})"
    if not ok:
        raise RuntimeError(
            f"TLC RtWasmJspiMem failed ({label}, rc={p.returncode}):\n{p.stdout[-1200:]}"
        )
    return f"[PASS] TLC RtWasmJspiMem {label}"


def main():
    ap = argparse.ArgumentParser(description="Run rt_wasm_jspi_linear_mem formal verification suite.")
    ap.add_argument(
        "--runtime",
        type=Path,
        default=Path(os.environ.get("RUNTIME_ROOT", DEFAULT_RUNTIME_ROOT)),
        help="Path to cjcj-runtime root (default: $RUNTIME_ROOT or repos/cjcj-runtime)",
    )
    args = ap.parse_args()
    t0 = monotonic()
    runtime_root = args.runtime.resolve()

    verify_anchors(runtime_root)
    bfs_states = bfs_rt_wasm_jspi_mem.main()

    smt = subprocess.run(
        [sys.executable, "-B", str(HERE / "check_rt_wasm_jspi_mem_smt.py")],
        cwd=HERE, check=True,
    )
    assert smt.returncode == 0

    tools = find_tlc()
    if tools:
        cases = [(None, None)] + [(sw, exp) for sw, exp, _ in bfs_rt_wasm_jspi_mem.CONTROLS]
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = [ex.submit(run_tlc_case, tools, bfs_states, sw, exp) for sw, exp in cases]
            for fut in futs:
                print(fut.result(), flush=True)
    else:
        print("[SKIP] TLC unavailable (set TLA2TOOLS_JAR and JAVA to enable)", flush=True)

    print("\n--- Non-Blocking Source Audit Findings ([FIND]) ---", flush=True)
    for line in AUDIT_FINDS:
        print(line, flush=True)

    elapsed = monotonic() - t0
    print(f"\n[PASS] rt_wasm_jspi_linear_mem completed in {elapsed:.2f}s (exit 0)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
