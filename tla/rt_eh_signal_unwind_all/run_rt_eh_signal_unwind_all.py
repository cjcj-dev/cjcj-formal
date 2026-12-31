#!/usr/bin/env python3
"""EhSignalUnwind: Python BFS mirror + TLC (if installed) + Z3 (if installed).

Exit 0 when every executed check passes. Missing TLC or z3 is printed as SKIP;
the BFS always runs and by itself enforces the named invariant of each control.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from itertools import product
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SPEC = "EhSignalUnwind"
CASES = {  # cfg stem -> invariant that must be violated (None = must hold)
    SPEC: None,
    SPEC + "_neg1_skip_rearm": "GuardRestoredAtPad",
    SPEC + "_neg2_early_rearm": "GuardNotRestoredEarly",
    SPEC + "_neg3_miss_n2c": "BoundaryStops",
    SPEC + "_neg4_drop_root": "ExceptionPreserved",
    SPEC + "_find1": "GuardRestoredAfterInit",
    SPEC + "_find1_fixed": None,
}
KINDS = ("plain", "cleanup", "catch", "init", "apply", "unmapped")
TERMINAL = ("done", "swallowed", "abort")


def parse_cfg(stem):
    text = (HERE / (stem + ".cfg")).read_text()
    const = {}
    for k, v in re.findall(r"^\s+(\w+) = (\w+)$", text, re.M):
        const[k] = v == "TRUE" if v in ("TRUE", "FALSE") else int(v)
    return const, text.split("INVARIANTS", 1)[1].split()


# State: phase stack g fault pos guard saved slot mref obj sofp gc rt seen
def successors(s, c):
    ph, st, g, fa, pos, gd, sv, sl, mr, ob, sp, gc, rt, seen = s
    n = c["N"]

    def mk(ph=ph, pos=pos, gd=gd, sv=sv, sl=sl, mr=mr, ob=ob, sp=sp, gc=gc, rt=rt, seen=seen):
        return (ph, st, g, fa, pos, gd, sv, sl, mr, ob, sp, gc, rt, seen)

    rearmed = "armed" if (gd == "off" and sv and not c["BugSkipRearm"]
                          and (pos >= g or c["BugEarlyRearm"])) else gd
    if ph == "run":
        yield mk(ph="construct", sv=True, gd="off") if fa == "sof" else mk(ph="sigframe")
    elif ph == "sigframe":
        yield mk(ph="construct")
    elif ph == "construct":
        yield mk(ph="throw", sl=ob, sp=fa == "sof")
    elif ph == "throw":
        yield mk(ph="walk", sp=False)
    elif ph == "walk":
        kind = st[pos - 1] if pos <= n else "unmapped"
        if kind == "unmapped":
            yield mk(ph="abort")
        elif kind == "plain" or (kind in ("init", "apply") and c["BugMissN2C"]):
            yield mk(pos=pos + 1)
        elif kind in ("init", "apply"):
            yield mk(ph="boundary")
        else:
            yield mk(ph=kind, gd=rearmed, seen=seen | {pos})
    elif ph == "cleanup":
        yield mk(ph="throw", pos=pos + 1)
    elif ph == "catch":
        yield mk(ph="handler", mr=sl, sl=-1, gd=rearmed)
    elif ph == "handler":
        yield mk(ph="done")
        if rt < c["MaxRethrow"]:
            yield mk(ph="throw", sl=mr, mr=-1, pos=pos + 1, rt=rt + 1)
    elif ph == "boundary":
        if st[pos - 1] == "init":
            yield mk(ph="swallowed", sl=-1, gd=rearmed if c["InitRearm"] else gd)
        else:
            yield mk(ph="escaped", mr=sl, sl=-1)
    elif ph == "escaped":
        yield mk(ph="throw", sl=mr, mr=-1, pos=pos + 1)
    if ph in ("cleanup", "catch", "handler", "escaped") and gc < c["MaxGc"]:
        yield mk(gc=gc + 1, ob=1 - ob, sl=sl if sl == -1 or c["BugDropRoot"] else 1 - ob,
                 mr=-1 if mr == -1 else 1 - ob)


def violated(s, c, invs):
    ph, st, g, fa, pos, gd, sv, sl, mr, ob, sp, gc, rt, seen = s
    n = c["N"]
    passed = st[:pos - 1]
    ok = {
        "TypeOK": gd in ("armed", "off") and sl in (-1, 0, 1) and mr in (-1, 0, 1)
                  and 1 <= pos <= n + 1,
        "ExceptionPreserved":
            not (ph in ("throw", "walk", "cleanup", "catch", "boundary", "abort") and sl != ob)
            and not (ph in ("handler", "escaped", "done") and mr != ob),
        "GuardRestoredAtPad":
            not (sv and pos >= g and ph in ("cleanup", "catch", "handler", "done")) or gd == "armed",
        "GuardNotRestoredEarly": not (sv and pos < g) or gd == "off",
        "GuardOffOnlyForSof": gd != "off" or (sv and fa == "sof"),
        "BoundaryStops": "init" not in passed
                         and (ph != "abort" or pos > n or st[pos - 1] == "unmapped"),
        "NoMissedPad": all(j + 1 in seen for j, k in enumerate(passed) if k in ("cleanup", "catch")),
        "SofPendingConsumed": not sp or (ph == "throw" and pos == 1 and rt == 0),
        "GuardRestoredAfterInit": not (ph == "swallowed" and sv and pos >= g) or gd == "armed",
    }
    return [i for i in invs if not ok[i]]


def bfs(stem):
    """Return (distinct states, violated invariant names at the first bad state, phases)."""
    c, invs = parse_cfg(stem)
    n = c["N"]
    frontier = [("run", st, g, fa, 1, "armed", False, -1, -1, 0, False, 0, 0, frozenset())
                for st in product(KINDS, repeat=n) for fa in ("null", "div", "sof")
                for g in (range(1, n + 2) if fa == "sof" else (1,))]
    visited = set(frontier)
    phases = set()
    while frontier:
        nxt = []
        for s in frontier:
            phases.add(s[0])
            bad = violated(s, c, invs)
            if bad:
                return len(visited), bad, phases
            succ = list(successors(s, c))
            if not succ and s[0] not in TERMINAL:
                return len(visited), ["Deadlock"], phases
            for t in succ:
                if t not in visited:
                    visited.add(t)
                    nxt.append(t)
        frontier = nxt
    return len(visited), [], phases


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
    """Return (distinct states or None, violated invariant or None, tail of output)."""
    with tempfile.TemporaryDirectory(prefix="ehunw_") as d:
        shutil.copy(HERE / (SPEC + ".tla"), d)
        shutil.copy(HERE / (stem + ".cfg"), d)
        try:
            p = subprocess.run(cmd + ["-workers", "4", "-metadir", d + "/m", "-config",
                                      stem + ".cfg", SPEC + ".tla"], cwd=d, text=True,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        except subprocess.TimeoutExpired:
            return None, "Timeout", "TLC timed out"
    m = re.search(r"Invariant (\w+) is violated", p.stdout)
    n = re.search(r"(\d+) distinct states found, 0 states left", p.stdout)
    if not m and "No error has been found" not in p.stdout:
        return None, "TlcError", p.stdout[-1500:]
    return int(n.group(1)) if n else None, m.group(1) if m else None, p.stdout[-600:]


def main():
    failed = False

    def report(status, text):
        nonlocal failed
        failed |= status == "FAIL"
        print("[%s] %s" % (status, text), flush=True)

    cmd = find_tlc()
    with ProcessPoolExecutor(4) as pp:
        bfs_res = {s: fut.result() for s, fut in [(s, pp.submit(bfs, s)) for s in CASES]}
    smt = subprocess.Popen([sys.executable, "-B", str(HERE / "check_eh_lsda_smt.py")],
                           text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    with ThreadPoolExecutor(4) as tp:
        tlc_f = {s: tp.submit(tlc, cmd, s) for s in CASES} if cmd else {}
        for stem, want in CASES.items():
            count, bad, phases = bfs_res[stem]
            good = bad == ([want] if want else [])
            report("PASS" if good else "FAIL", "BFS %s: %d states, violated=%s expected=%s"
                   % (stem, count, bad or None, want))
            if stem == SPEC:
                missing = {"sigframe", "cleanup", "handler", "escaped", *TERMINAL} - phases
                report("FAIL" if missing else "PASS", "BFS reachability, missing=%s" % sorted(missing))
            if cmd:
                tn, tbad, tail = tlc_f[stem].result()
                good = tbad == want and (want is not None or tn == count)
                report("PASS" if good else "FAIL", "TLC %s: %s states, violated=%s expected=%s%s"
                       % (stem, tn, tbad, want, "" if good else "\n" + tail))
    if not cmd:
        report("SKIP", "TLC: no tlc/java + tla2tools.jar found")
    try:
        out, _ = smt.communicate(timeout=120)
        code = smt.returncode
    except subprocess.TimeoutExpired:
        smt.kill()
        out, code = "SMT script timed out", 1
    print(out.rstrip())
    report({0: "PASS", 77: "SKIP"}.get(code, "FAIL"), "check_eh_lsda_smt.py exit=%s" % code)
    print("RESULT: " + ("FAIL" if failed else "OK"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
