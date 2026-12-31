#!/usr/bin/env python3
"""Run anchors, BFS, SMT and TLC for this suite. Exit 0 when every available
check passes. TLC and z3 are optional tools and are reported as [SKIP] when
absent. [FIND] lines are source defects and do not affect the exit code.
Env: RT_ROOT (runtime checkout), TLA2TOOLS_JAR, JAVA."""
import argparse, json, os, re, shutil, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
RT = os.environ.get("RT_ROOT", "/root/cj_build/wt_009_rt")
TOOLS = os.path.join(HERE, "..", "stdx_json_url_ser", ".tools")
CFGS = {  # expected violation, None = clean
    "MnNetPollerBackends": None, "Fix_WaitOnlyTimeout": None,
    "Neg_NoGenCheck": "NoStaleEvent", "Neg_ClearReadyBeforePark": "NoLostWakeup",
    "Neg_IocpNoRepark": "BufferOwned", "Neg_NoTimerDrain": "NoLateTimer",
    "Neg_UringWakeOnOpCqe": "BufferOwned", "Find_WaitOnlyTimeout": "NoLostWakeup"}


def anchors():
    if not os.path.isdir(RT):
        return 0, f"[SKIP] anchors: {RT} not found"
    miss, n = [], 0
    for a in json.load(open(os.path.join(HERE, "anchors.json")))["anchors"]:
        try:
            text = open(os.path.join(RT, a["file"]), encoding="utf-8").read()
        except OSError:
            miss.append(a["file"])
            continue
        for rx in [rf"\b{re.escape(s)}\b" for s in a["symbols"]] + a.get("patterns", []):
            n += 1
            if not re.search(rx, text):
                miss.append(f"{a['file']}: {rx}")
    return bool(miss), "\n".join([f"[ANCHORS] {n} checked, {len(miss)} missing"] + miss)


def script(name):
    try:
        p = subprocess.run([sys.executable, "-B", os.path.join(HERE, name)],
                           capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return 1, f"[FAIL] {name}: timeout"
    return p.returncode not in (0, 77), (p.stdout + p.stderr).rstrip()


def tlc_tools():
    jars = [os.environ.get("TLA2TOOLS_JAR"), os.path.join(HERE, "..", "existing", "tla2tools.jar"),
            os.path.join(TOOLS, "tla2tools.jar"), "/usr/local/lib/tla2tools.jar",
            "/usr/share/java/tla2tools.jar", "/opt/tla2tools.jar"]
    javas = [os.environ.get("JAVA"), shutil.which("java"),
             os.path.join(TOOLS, "jdk4py", "java-runtime", "bin", "java")]
    pick = lambda xs: next((x for x in xs if x and os.path.exists(x)), None)
    return pick(javas), pick(jars)


def tlc(java, jar, cfg, want, tmp):
    try:
        p = subprocess.run([java, "-XX:+UseSerialGC", "-cp", jar, "tlc2.TLC", "-workers", "1",
                            "-metadir", os.path.join(tmp, cfg), "-config", cfg + ".cfg",
                            "MnNetPollerBackends.tla"], cwd=HERE, capture_output=True,
                           text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return 1, f"[FAIL] TLC {cfg}: timeout"
    m = re.search(r"Invariant (\w+) is violated", p.stdout)
    got = m.group(1) if m else (None if p.returncode == 0 else f"rc={p.returncode}")
    n = re.findall(r"(\d+) distinct states found", p.stdout)
    ok = got == want
    msg = f"[{'TLC' if ok else 'FAIL'}] {cfg}: {got or 'clean'}, {n[-1] if n else '?'} states"
    return not ok, msg if ok else msg + "\n" + p.stdout[-1500:]


def main():
    global RT
    ap = argparse.ArgumentParser()
    ap.add_argument("--rt", default=RT)
    RT = ap.parse_args().rt
    t0, fail = time.time(), 0
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(4) as ex:
        jobs = [ex.submit(anchors), ex.submit(script, "bfs_net_poller.py"),
                ex.submit(script, "check_rt_net_smt.py")]
        java, jar = tlc_tools()
        if java and jar:
            jobs += [ex.submit(tlc, java, jar, c, w, tmp) for c, w in CFGS.items()]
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
    if dt >= 180:
        fail = 1
        print("[FAIL] 180 s budget exceeded")
    print(f"{'FAIL' if fail else 'PASS'} rt_net_all_backends in {dt:.1f}s")
    return int(fail)


if __name__ == "__main__":
    sys.exit(main())
