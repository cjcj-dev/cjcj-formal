#!/usr/bin/env python3
"""Runs MnStackLifecycle through TLC (when available) and an independent
Python BFS, plus the Z3 layout proofs. Exit 0 iff nothing that ran failed.

A control passes only when the NAMED invariant is the one violated.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
MODULE = "MnStackLifecycle"
UNSET, FULL, LIMIT, MARGIN = 9999999, 8192, 8192, 64
MAXSTACK, GROWCAP, OVF_BOUND, MAXGEN = 1048576, 8192, 5, 2
FRAMES = (16, 64)

# cfg stem -> (DefaultKbNoGrow, UnwindProgress, invariant expected to fail)
CASES = {
    "MnStackLifecycle": (8192, True, None),
    "MnStackLifecycle_neg16k": (16, True, "FullStackWhenGrowthDisabled"),
    "MnStackLifecycle_negloop": (8192, False, "NoDoubleOverflowLoop"),
    "MnStackLifecycle_find1": (8192, True, "UnpooledUnwindHeadroom"),
}


def next_size(cur, need):
    if need > MAXSTACK:
        return MAXSTACK + 1
    while True:
        cur = MAXSTACK if cur > MAXSTACK // 2 else cur * 2
        if cur >= need:
            return cur


def bfs_config(cfg, default_kb, progress, only):
    """BFS for one fixed configuration; returns (distinct, violated, depth).

    State: (phase, size, guard, expanded, tls, saved, sp, deep, ovf, catchK, gen)
    """
    page, grow, prot, ce, je = cfg
    env = ce if ce != UNSET else je if je != UNSET else 0
    default_used = env == 0 or env > 1048576
    kb = (16 if grow else default_kb) if default_used else env
    kb = max(kb, 128) if prot else kb
    init = (max(kb, 8) + page - 1) // page * page
    pooled = not prot and init <= LIMIT
    res = 64 if prot else 4
    retain = min(max(init, 256 // page * page), MAXSTACK)
    want_full = grow == 0 and (default_used or env >= FULL)

    def violated(s):
        ph, size, g, exp, tls, _, _, deep, ovf, _, _ = s
        if ph == "boot":
            return None
        checks = (
            ("FullStackWhenGrowthDisabled", not want_full or size >= FULL),
            ("GuardInBounds", 0 < g <= size),
            ("GuardCleanWhenRunning", ph not in ("run", "handler")
             or (not exp and g == size - res and tls == g)),
            ("ResetNeverRejects", ph != "dead"),
            ("UnwindHeadroom", (not pooled or deep <= LIMIT + MARGIN)
             and (not prot or deep <= size)),
            ("NoDoubleOverflowLoop", ovf <= OVF_BOUND),
            ("WithinReservation", not pooled or size <= LIMIT),
        )
        if only == "UnpooledUnwindHeadroom":
            return None if pooled or deep <= size else only
        for name, ok in checks:
            if not ok and only in (None, name):
                return name
        return None

    def succ(s):
        ph, size, g, exp, tls, sv, sp, deep, ovf, ck, gen = s
        if ph == "boot":
            b = init - res
            yield ("run", init, b, False, b, b, 1, deep, ovf, ck, gen)
        elif ph == "run":
            for d in (1, 33):
                if g - d > sp:
                    yield ("run", size, g, exp, tls, sv, g - d, deep, ovf, ck, gen)
            for f in FRAMES:
                if sp + f < g:
                    continue
                t = next_size(size, sp + f + res)
                if t <= GROWCAP:
                    b = t - res
                    yield ("run", t, b, exp, b, b, sp + f, deep, ovf, ck, gen)
                if grow == 0 or t > GROWCAP:
                    b = size - res
                    yield ("construct", size, g, exp, 0, b, sp, deep, ovf + 1, ck, gen)
                    yield ("construct", size, size, True, size, b, sp, deep, ovf + 1, ck, gen)
            yield ("exited",) + s[1:]
        elif ph == "construct":
            for h in FRAMES:
                yield ("unwind", size, g, exp, tls, sv, sp, sp + h, ovf, ck, gen)
        elif ph == "unwind":
            for k in range(ck, 6):
                c = sv - 1 - 16 * k
                if 1 <= c <= sp:
                    yield ("handler", size, sv, False, sv, sv, c, deep, ovf, k, gen)
            yield ("exited",) + s[1:]
        elif ph == "handler":
            for p in FRAMES:
                if sp + p < g:
                    yield ("run", size, g, exp, tls, sv, sp, 0, 0, 0, gen)
                elif ovf <= OVF_BOUND:
                    n, b = (ck + 1 if progress else ck), size - res
                    yield ("construct", size, g, exp, 0, b, sp, deep, ovf + 1, n, gen)
                    yield ("construct", size, size, True, size, b, sp, deep, ovf + 1, n, gen)
        elif ph == "exited" and gen < MAXGEN:
            if (g - res if exp else g) != size - res:
                yield ("dead",) + s[1:]
            else:
                n = min(size, retain)
                b = n - res
                yield ("run", n, b, False, b, b, 1, 0, 0, 0, gen + 1)

    start = ("boot", 0, 0, False, 0, 0, 0, 0, 0, 0, 0)
    seen, layer, depth = {start}, [start], 0
    while layer:
        nxt = []
        for s in layer:
            bad = violated(s)
            if bad:
                return len(seen), bad, depth
            for t in succ(s):
                if t not in seen:
                    seen.add(t)
                    nxt.append(t)
        layer, depth = nxt, depth + 1
    return len(seen), None, depth


def bfs(stem):
    default_kb, progress, expected = CASES[stem]
    total = 0
    for cfg in product((4, 16), (0, 1), (False, True),
                       (UNSET, 0, 1, 64, 8192, 16384, 1048576, 2000000),
                       (UNSET, 0, 16, 8192, 2000000)):
        n, bad, depth = bfs_config(cfg, default_kb, progress, expected)
        total += n
        if bad:
            return total, bad, f"cfg(page,grow,prot,CJCJ_COSTACK_KB,cjStackSize)={cfg} depth={depth}"
    return total, None, ""


def find_tlc():
    if shutil.which("tlc"):
        return ["tlc"]
    java = os.environ.get("JAVA") or shutil.which("java")
    jars = [os.environ.get("TLA2TOOLS_JAR"), ROOT / "tla/existing/tla2tools.jar",
            ROOT / "tla2tools.jar", "/usr/local/lib/tla2tools.jar",
            "/usr/share/java/tla2tools.jar", "/opt/tla2tools.jar"]
    jar = next((str(j) for j in jars if j and Path(j).is_file()), None)
    if java and jar:
        return [java, "-XX:+UseParallelGC", "-cp", jar, "tlc2.TLC"]
    return None


def tlc(cmd, stem):
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(HERE / f"{MODULE}.tla", tmp)
        shutil.copy(HERE / f"{stem}.cfg", tmp)
        try:
            r = subprocess.run(cmd + ["-workers", "auto", "-metadir", f"{tmp}/meta",
                                      "-config", f"{stem}.cfg", MODULE],
                               cwd=tmp, capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            return None, "TIMEOUT"
    out = r.stdout + r.stderr
    count = re.search(r"([\d,]+) distinct states found, 0 states left", out)
    count = int(count.group(1).replace(",", "")) if count else None
    bad = re.search(r"Invariant (\w+) is violated", out)
    if bad:
        return count, bad.group(1)
    if r.returncode == 0 and "No error has been found" in out:
        return count, None
    return count, "ERROR: " + " ".join(out.split())[-300:]


def main():
    began, failures = time.time(), []

    def report(ok, text):
        print(f"[{'PASS' if ok else 'FAIL'}] {text}", flush=True)
        if not ok:
            failures.append(text)

    cmd = find_tlc()
    with ThreadPoolExecutor(4) as pool:
        smt = pool.submit(subprocess.run,
                          [sys.executable, "-B", str(HERE / "check_stack_layout_smt.py")],
                          capture_output=True, text=True, timeout=120)
        jobs = {s: pool.submit(tlc, cmd, s) for s in CASES} if cmd else {}
        counts = {}
        for stem, (_, _, expected) in CASES.items():
            n, bad, where = bfs(stem)
            counts[stem] = n
            report(bad == expected, f"BFS {stem}: expected={expected} got={bad} states={n} {where}")
        for stem, job in jobs.items():
            n, bad = job.result()
            expected = CASES[stem][2]
            report(bad == expected, f"TLC {stem}: expected={expected} got={bad}")
            if expected is None and bad is None:
                report(n == counts[stem], f"TLC/BFS distinct states agree: {n} vs {counts[stem]}")
        if not cmd:
            print("[SKIP] TLC not found (set JAVA and TLA2TOOLS_JAR); BFS covers the same model")
        r = smt.result()
        print(r.stdout.rstrip())
        if r.returncode != 77:
            report(r.returncode == 0, f"SMT exit={r.returncode} {r.stderr.strip()[-300:]}")
    print(f"{'FAILED' if failures else 'OK'} in {time.time() - began:.1f}s")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
