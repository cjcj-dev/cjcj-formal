#!/usr/bin/env python3
"""Offline bounded verification. Run with Python 3 and z3-solver from any cwd.

Use STDX_ROOT or --stdx to choose a checkout. TLC is optional (tlc on PATH,
or JAVA and TLA2TOOLS_JAR). All disposable TLC files stay beneath this file.
"""
import argparse
from collections import deque
from itertools import product
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
from http_algorithms import check_sources

HERE = Path(__file__).resolve().parent
MODEL = "CookieJarHeaders"
CFG = (HERE / (MODEL + ".cfg")).read_text()
FAULTS = {"age": "ExpiryOK", "mru": "EvictionOK", "append": "HeadersOK"}


def bound(name):
    return int(re.search(rf"\b{name}\s*=\s*(\d+)", CFG)[1])


def bfs(fault="none"):
    """Explore the product graph, quotienting out the TLA+ oracle variables.

    Check every edge against an oldest-first ordered map and two plain lists.
    A bad edge is checked even if its target was previously visited.
    """
    cap, keep, maxvals = map(bound, ("Capacity", "Keep", "MaxValues"))
    names = ("Host", "host", "X", "x")
    edits = tuple(product(names, ("add", "set", "del"), (1, 2)))
    attrs = ((1, 0), (0, 2), (None, 1), (None, 0), (None, None))
    # Most recent (key, lifetime) first. Each split header is (single, extras).
    empty = (0, ())
    initial = ((), (empty, empty), False)
    seen = {initial}
    todo = deque([(initial, ())])
    edges = 0

    def visit(state, op):
        nonlocal edges
        edges += 1
        if state not in seen:
            seen.add(state)
            todo.append((state, trace + (op,)))

    def bad(inv, op):
        if FAULTS.get(fault) != inv:
            raise AssertionError((inv, trace, op))
        print(f"[NEG] BFS {fault} violates {inv} via {trace + (op,)}")
        return None

    while todo:
        (jar, fields, present), trace = todo.popleft()
        old = dict(reversed(jar))
        if len(old) != len(jar) or len(jar) > cap or set(old.values()) - {1, 2}:
            raise AssertionError(("JarOK", trace))
        for key in range(1, cap + 2):
            rest = tuple(pair for pair in jar if pair[0] != key)
            if key in old:
                touched = old.copy()
                touched[key] = touched.pop(key)
                result = ((key, old[key]),) + rest
                if dict(reversed(result)) != touched or result != tuple(reversed(touched.items())):
                    raise AssertionError(("access", trace))
                visit((result, fields, present), ("access", key))
            for age, exp in attrs:
                op = ("store", key, age, exp)
                life = (exp if exp is not None else 2) if age is None or fault == "age" else age
                want = {(1, 0): 1, (0, 2): 0, (None, 1): 1,
                        (None, 0): 0, (None, None): 2}[age, exp]
                if life != want:
                    return bad("ExpiryOK", op)
                base = jar
                oracle = old.copy()
                if life and len(base) >= cap:
                    base = base[-keep:] if fault == "mru" else base[:keep]
                if want and len(oracle) == cap:
                    while len(oracle) > keep:
                        del oracle[next(iter(oracle))]
                oracle.pop(key, None)
                if want:
                    oracle[key] = want
                result = (((key, life),) if life else ()) + tuple(p for p in base if p[0] != key)
                if result != tuple(reversed(oracle.items())):
                    return bad("EvictionOK", op)
                visit((result, fields, present), op)
        swept = tuple(p for p in jar if p[1] == 2)
        if swept != tuple((k, 2) for k in reversed(old) if old[k] != 1):
            raise AssertionError(("sweep", trace))
        visit((swept, fields, present), ("sweep",))

        def lookup(slots, bit, name):
            index = int(name.lower() != "host")
            head, tail = slots[index]
            return (head,) + tail if (index and head) or (not index and bit) else ()

        before = {n.lower(): lookup(fields, present, n) for n in names}
        for name, op, v in edits:
            f = name.lower()
            if op == "add" and len(before[f]) >= maxvals:
                continue
            index = int(f != "host")
            head, tail = fields[index]
            if op == "del":
                new = empty
            elif head and (op == "add" or fault == "append"):
                new = (head, tail + (v,))
            else:
                new = (v, ())
            slots = list(fields)
            slots[index] = new
            bit = present if index else op != "del"
            oracle = before.copy()
            oracle[f] = {"add": before[f] + (v,), "set": (v,), "del": ()}[op]
            edit = (op, name, v)
            if bit != bool(slots[0][0]) or any(lookup(slots, bit, n) != oracle[n.lower()] for n in names):
                return bad("HeadersOK", edit)
            visit((jar, tuple(slots), bit), edit)
    if fault != "none":
        raise AssertionError(f"BFS missed {fault}")
    print(f"[PASS] BFS {len(seen)} states, {edges} transitions")
    return len(seen), edges


def tlc_command():
    local = Path(os.getenv("TLC_HOME", ".tools/tla"))
    java = os.getenv("JAVA") or shutil.which("java")
    if not java and (local / "jre/bin/java").is_file():
        java = str(local / "jre/bin/java")
    if "TLA2TOOLS_JAR" in os.environ:
        jar = Path(os.environ["TLA2TOOLS_JAR"]).resolve()
        if not java or not jar.is_file():
            raise RuntimeError("TLA2TOOLS_JAR requires a readable jar and Java")
    else:
        dirs = [HERE, HERE / ".tools", HERE.parent / "existing", Path("/usr/share/java"),
                Path("/usr/local/lib"), Path("/opt"), Path("/tmp"), local]
        jar = next((d / "tla2tools.jar" for d in dirs if (d / "tla2tools.jar").is_file()), None)
    if java and jar:
        return [java, "-Xmx512m", "-XX:+UseParallelGC", "-cp", str(jar), "tlc2.TLC"]
    exe = shutil.which("tlc")
    return [exe] if exe else None


def tlc(counts, deadline):
    command = tlc_command()
    if not command:
        print("[SKIP] TLC unavailable, set JAVA and TLA2TOOLS_JAR to enable")
        return
    for fault in ("none", *FAULTS):
        with tempfile.TemporaryDirectory(prefix=".tlc-", dir=HERE) as tmp:
            work = Path(tmp)
            shutil.copyfile(HERE / (MODEL + ".tla"), work / (MODEL + ".tla"))
            (work / (MODEL + ".cfg")).write_text(CFG.replace('Fault = "none"', f'Fault = "{fault}"'))
            flags = (f" -XX:-UsePerfData -Duser.home={tmp} -Djava.io.tmpdir={tmp}"
                     " -Duser.language=en -Duser.country=US")
            env = dict(os.environ, TMPDIR=tmp, HOME=tmp,
                       JAVA_TOOL_OPTIONS=os.getenv("JAVA_TOOL_OPTIONS", "") + flags)
            run = subprocess.run(command + ["-workers", "1", "-config", MODEL + ".cfg", MODEL],
                                 cwd=work, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, timeout=deadline - time.monotonic())
            out = run.stdout
            if fault != "none":
                inv = FAULTS[fault]
                if not run.returncode or f"Invariant {inv} is violated" not in out:
                    raise AssertionError(f"TLC expected {inv} for {fault}\n{out}")
                print(f"[NEG] TLC {fault} violates {inv}")
                continue
            result = re.search(r"([\d,]+) states generated, ([\d,]+) distinct states found", out)
            if run.returncode or not result or "No error has been found" not in out:
                raise AssertionError(f"TLC did not complete\n{out}")
            generated, distinct = (int(n.replace(",", "")) for n in result.groups())
            if (distinct, generated - 1) != counts:
                raise AssertionError(f"TLC vs BFS {counts}\n{out}")
            print(f"[PASS] TLC matches BFS on {distinct} states and {generated-1} transitions")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdx", type=Path, default=os.getenv("STDX_ROOT", "repos/cjcj-stdx"))
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run with Python assertions enabled")
    start = time.monotonic()
    deadline = start + 180
    findings = check_sources(args.stdx.resolve())
    counts = bfs()
    for fault in FAULTS:
        bfs(fault)
    sys.stdout.flush()
    subprocess.run([sys.executable, "-B", "check_cookie_header_smt.py"], cwd=HERE,
                   timeout=deadline - time.monotonic(), check=True)
    tlc(counts, deadline)
    print(f"[PASS] stdx_http_cookie_header in {time.monotonic()-start:.2f}s, {findings} non-blocking findings")


if __name__ == "__main__":
    main()
