#!/usr/bin/env python3
"""Run anchors, Python BFS, Z3 SMT, and TLC for `rt_sched_worksteal_timer`.
Exits 0 in < 30s when every available check passes. TLC and z3 are optional
tools and reported as [SKIP] when absent. [FIND] lines report real source
defects and do not affect the exit code.
Env: RT_ROOT (default repos/cjcj-runtime), TLA2TOOLS_JAR, JAVA."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
RT = os.environ.get("RT_ROOT", "repos/cjcj-runtime")
FORMAL_TLA = os.path.join(HERE, "..")

CFGS = {  # cfg basename -> expected violated invariant (None = clean)
    "MnWorkStealTimer": None,
    "Neg_DropNeedSpinning": "NoLostWakeup",
    "Neg_NoStealCas": "NoDoubleExec",
    "Neg_ParkIdleWithWork": "IdleProcHasNoLocalWork",
    "Neg_TimerNoLockRelease": "NoTimerUseAfterFree",
    "Find_BoundSyscallExit": "BoundThreadNeverIdleListed",
    "Find_DispatchSlotPreempt": "PreemptTargetsRunningTask",
    "Find_ForeignTimerParkDeadlock": "NoForeignSelfDeadlock",
    "Find_PeriodicTimerHoL": "NoTimerHeadOfLineDeadlock",
    "Find_MrawAwaitingFirst": "AwaitingFirstClearedOnRun",
}


def check_anchors():
    if not os.path.isdir(RT):
        return 0, f"[SKIP] anchors: {RT} not found"
    miss = []
    n = 0
    data = json.load(open(os.path.join(HERE, "anchors.json"), encoding="utf-8"))
    for a in data["anchors"]:
        fpath = os.path.join(RT, a["file"])
        try:
            text = open(fpath, encoding="utf-8").read()
        except OSError:
            miss.append(a["file"])
            continue
        for sym in a.get("symbols", []):
            n += 1
            if not re.search(rf"\b{re.escape(sym)}\b", text):
                miss.append(f"{a['file']}: symbol {sym}")
        for rx in a.get("patterns", []):
            n += 1
            if not re.search(rx, text):
                miss.append(f"{a['file']}: pattern {rx}")
    return int(bool(miss)), "\n".join([f"[ANCHORS] {n} checked, {len(miss)} missing"] + miss)


def run_script(name):
    try:
        p = subprocess.run(
            [sys.executable, "-B", os.path.join(HERE, name)],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except subprocess.TimeoutExpired:
        return 1, f"[FAIL] {name}: timeout"
    return int(p.returncode not in (0, 77)), (p.stdout + p.stderr).rstrip()


def find_tlc():
    jars = [
        os.environ.get("TLA2TOOLS_JAR"),
        (os.getenv("TLC_JAR") or os.getenv("TLA2TOOLS_JAR") or "tla2tools.jar"),
        os.path.join(FORMAL_TLA, "existing", "tla2tools.jar"),
        os.path.join(FORMAL_TLA, "stdx_json_url_ser", ".tools", "tla2tools.jar"),
        "tla/existing/tla2tools.jar",
        "/usr/local/lib/tla2tools.jar",
        "/usr/share/java/tla2tools.jar",
        "/opt/tla2tools.jar",
    ]
    javas = [
        os.environ.get("JAVA"),
        shutil.which("java"),
        (os.getenv("JAVA") or shutil.which("java") or "java"),
        os.path.join(FORMAL_TLA, "stdx_json_url_ser", ".tools", "jdk4py", "java-runtime", "bin", "java"),
    ]
    pick = lambda xs: next((x for x in xs if x and os.path.exists(x)), None)
    return pick(javas), pick(jars)


def run_tlc(java, jar, cfg, want, tmp):
    workdir = os.path.join(tmp, cfg)
    os.makedirs(workdir, exist_ok=True)
    tla_link = os.path.join(workdir, "MnWorkStealTimer.tla")
    os.symlink(os.path.join(HERE, "MnWorkStealTimer.tla"), tla_link)
    try:
        p = subprocess.run(
            [
                java,
                "-XX:+UseSerialGC",
                "-cp",
                jar,
                "tlc2.TLC",
                "-workers",
                "1",
                "-deadlock",
                "-nowarning",
                "-metadir",
                os.path.join(workdir, "meta"),
                "-config",
                os.path.join(HERE, cfg + ".cfg"),
                tla_link,
            ],
            cwd=workdir,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except subprocess.TimeoutExpired:
        return 1, f"[FAIL] TLC {cfg}: timeout"
    m = re.search(r"Invariant (\w+) is violated", p.stdout)
    got = m.group(1) if m else (None if p.returncode == 0 else f"rc={p.returncode}")
    nums = re.findall(r"(\d+) distinct states found", p.stdout)
    ok = got == want
    msg = f"[{'TLC' if ok else 'FAIL'}] {cfg}: {got or 'clean'}, {nums[-1] if nums else '?'} distinct states"
    return int(not ok), msg if ok else msg + "\n" + p.stdout[-1500:]


def main():
    global RT
    ap = argparse.ArgumentParser()
    ap.add_argument("--rt", default=RT)
    RT = ap.parse_args().rt
    t0 = time.time()
    fail = 0
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=6) as ex:
        jobs = [
            ex.submit(check_anchors),
            ex.submit(run_script, "bfs_mn_worksteal_timer.py"),
            ex.submit(run_script, "check_rt_sched_smt.py"),
        ]
        java, jar = find_tlc()
        if java and jar:
            jobs += [ex.submit(run_tlc, java, jar, c, w, tmp) for c, w in CFGS.items()]
        for j in jobs:
            bad, msg = j.result()
            fail |= bool(bad)
            print(msg)
        if not (java and jar):
            print("[SKIP] TLC: java or tla2tools.jar not found")
    for line in open(os.path.join(HERE, "AUDIT.md"), encoding="utf-8"):
        if line.startswith("[FIND]"):
            print(line.rstrip())
    dt = time.time() - t0
    if dt >= 30.0:
        fail = 1
        print(f"[FAIL] 30s budget exceeded ({dt:.2f}s)")
    print(f"{'FAIL' if fail else 'PASS'} rt_sched_worksteal_timer in {dt:.2f}s")
    return int(fail)


if __name__ == "__main__":
    sys.exit(main())
