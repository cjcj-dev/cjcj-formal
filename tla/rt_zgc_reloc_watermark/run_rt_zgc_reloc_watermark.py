#!/usr/bin/env python3
"""Checks ZgcRelocWatermark: independent Python BFS, TLC when available, the
Z3 script and the source anchors. Exit 0 iff nothing that ran failed.

TLC needs java and tla2tools.jar ($TLA2TOOLS_JAR or a standard path). A
missing tool is reported as [SKIP]. A negative control passes only when the
one property named in its .cfg is the one violated.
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
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODULE = "ZgcRelocWatermark"
C = (0, 1)
NIL, W, IP = "nil", "w", "ip"


def put(t, i, v):
    return t[:i] + (v,) + t[i + 1:]


# --- reloc: (d, armed, cst, on, raw, twm, act, pin, flip, mpc, got, entry, claimed, done, page)
def reloc_init():
    for a in (False, True):
        for b in (False, True):
            yield ("idle", False, ("run",) * 2, (None,) * 2, (a, b), (False,) * 2, False, False,
                   False, ("idle",) * 2, (NIL,) * 2, NIL, False, False, "from")


def reloc_succ(s, neg):
    d, armed, cst, on, raw, twm, act, pin, flip, mpc, got, entry, claimed, done, page = s

    def mk(**k):
        return tuple(k.get(n, v) for n, v in zip(
            ("d", "armed", "cst", "on", "raw", "twm", "act", "pin", "flip", "mpc", "got",
             "entry", "claimed", "done", "page"), s))

    stopped = all(x in ("safe", "chk") for x in cst)
    raw_running = any(t is not None and raw[t] for t in on)
    copying = "copy" in mpc
    if d == "idle":
        yield mk(d="stop1", armed=True)
    elif d in ("stop1", "stop2") and stopped:
        yield mk(d="p" + d[-1])
    elif d == "p1":
        yield mk(d="sweep", armed=False, act=True, twm=tuple(t in on for t in C), pin=raw_running)
    elif d == "sweep":
        for t in C:
            if not twm[t]:
                yield mk(twm=put(twm, t, True), pin=pin or raw[t])
        if all(twm) or neg == "noSweep":
            yield mk(d="stop2", armed=True)
    elif d == "p2":
        pp = pin or (neg != "noCommitVisit" and raw_running)
        yield mk(d="done" if pp else "reloc", armed=False, act=False, flip=True, pin=pp)
    elif d == "reloc":
        yield mk(d="mark", entry=W if entry == NIL else entry)
        if entry == NIL:
            yield mk(d="compact", claimed=True)
    elif d == "compact" and not copying:
        yield mk(d="done", page="inplace", done=True, entry=IP if entry == NIL else entry)
    elif d == "mark":
        yield mk(d="drain", done=True, claimed=True)
    elif d == "drain" and (neg == "noDrain" or not copying):
        yield mk(d="done", page="freed")
    for c in C:
        st, m, t = cst[c], mpc[c], on[c]
        if st == "run" and m == "idle":
            if armed and neg != "noPoll":
                yield mk(cst=put(cst, c, "safe"))
            if t is None:
                for u in C:
                    if u not in on:
                        yield mk(on=put(on, c, u), twm=put(twm, u, True),
                                 pin=pin or (act and not twm[u] and raw[u]))
            else:
                yield mk(on=put(on, c, None),
                         pin=pin or (neg != "noSwitchRepin" and act and raw[t]))
                yield mk(raw=put(raw, t, False))
                if flip and not pin:
                    yield mk(mpc=put(mpc, c, "look"))
                else:
                    yield mk(raw=put(raw, t, True))
        elif st == "safe" and not armed:
            yield mk(cst=put(cst, c, "chk"))
        elif st == "chk":
            yield mk(cst=put(cst, c, "run" if neg == "noRecheck" else "leave"))
        elif st == "leave":
            yield mk(cst=put(cst, c, "safe" if armed else "run"))
        if m == "look":
            if entry != NIL:
                yield mk(mpc=put(mpc, c, "idle"), got=put(got, c, entry))
            else:
                yield mk(mpc=put(mpc, c, "wait" if claimed else "copy"))
        elif m == "copy":
            yield mk(mpc=put(mpc, c, "wait"))
            w = c if entry == NIL or neg == "noCas" else entry
            yield mk(mpc=put(mpc, c, "idle"), got=put(got, c, w), entry=w)
        elif m == "wait" and (done or entry != NIL):
            yield mk(mpc=put(mpc, c, "look"))


def reloc_bad(s):
    d, armed, cst, on, raw, twm, act, pin, flip, mpc, got, entry, claimed, done, page = s
    moved = page != "from"
    if moved and not all(twm):
        yield "ScannedBeforeMove"
    if moved and any(raw):
        yield "NoStaleStackPointer"
    if d in ("sweep", "stop2", "p2") and any(t is not None and not twm[t] for t in on):
        yield "RunningIsScanned"
    if any(g != NIL and g != entry for g in got):
        yield "UniqueWinner"
    if moved and "copy" in mpc:
        yield "NoCopyFromFreedPage"
    if d in ("p1", "p2") and "run" in cst:
        yield "PauseExcludesMutators"


# --- tlab: (tp, kind, slot(init, eden), eden, tl, rd, tgt, lock, grant, n); pages 1..2
SL, REFILLS = 2, 3


def tlab_init():
    z = (0, 0)
    yield (z, ("free",) * 2, z, z, ("idle",) * 2, z, z, None, (z, z), z)


def tlab_succ(s, neg):
    tp, kind, slot, eden, tl, rd, tgt, lock, grant, n = s

    def full(p):
        return p == 0 or tp[p - 1] == SL

    free = [p for p in (1, 2) if kind[p - 1] == "free"]
    for c in C:
        e = eden[c]
        if tl[c] == "idle" and n[c] < REFILLS:
            tl2 = put(tl, c, "want")
            if e and kind[e - 1] == "shared":
                yield (tp, kind, slot, eden if neg == "keepEden" else put(eden, c, 0),
                       tl2, rd, tgt, lock, grant, n)
            else:
                yield (tp, kind, slot, eden, tl2, rd, tgt, lock, grant, n)
                if e and tp[e - 1]:
                    i = tp[e - 1] - 1
                    g = put(grant, e - 1, put(grant[e - 1], i, grant[e - 1][i] - 1))
                    yield (put(tp, e - 1, i), kind, slot, eden, tl2, rd, tgt, lock, g, n)
        elif tl[c] == "want":
            if not full(e):
                yield (tp, kind, slot, eden, put(tl, c, "bump"), put(rd, c, tp[e - 1]),
                       put(tgt, c, e), lock, grant, n)
            else:
                for p in free:
                    yield (tp, put(kind, p - 1, "private"), slot, put(eden, c, p), tl, rd, tgt,
                           lock, grant, n)
            if lock is None or neg == "noLock":
                def take(p, k, sl):
                    return (tp, k, sl, eden, put(tl, c, "sbump"), put(rd, c, tp[p - 1]),
                            put(tgt, c, p), c, grant, n)
                for x in (0, 1):
                    if not full(slot[x]):
                        yield take(slot[x], kind, slot)
                    elif free:
                        for p in free:
                            yield take(p, put(kind, p - 1, "shared"), put(slot, x, p))
                    elif not full(slot[1 - x]):
                        yield take(slot[1 - x], kind, slot)
                    else:
                        yield (tp, kind, slot, eden, put(tl, c, "idle"), rd, tgt, lock, grant,
                               put(n, c, n[c] + 1))
        elif tl[c] in ("bump", "sbump"):
            p, i = tgt[c] - 1, rd[c]
            yield (put(tp, p, i + 1), kind, slot, put(eden, c, p + 1), put(tl, c, "idle"), rd, tgt,
                   None if tl[c] == "sbump" else lock,
                   put(grant, p, put(grant[p], i, grant[p][i] + 1)), put(n, c, n[c] + 1))


def tlab_bad(s):
    if any(g not in (0, 1) for row in s[8] for g in row):
        yield "NoOverlap"
    if any(not 0 <= x <= SL for x in s[0]):
        yield "TopInBounds"


def cfg(stem):
    text = (HERE / f"{stem}.cfg").read_text()
    mode, neg = (re.search(rf'{k} = "(\w+)"', text).group(1) for k in ("Mode", "Neg"))
    sections = re.split(r"\n(?=INVARIANTS|PROPERTIES)", text)[1:]
    return mode, neg, [w for sec in sections for w in sec.split()[1:]]


def bfs(stem):
    mode, neg, props = cfg(stem)
    init, succ, bad = ((reloc_init, reloc_succ, reloc_bad) if mode == "reloc"
                       else (tlab_init, tlab_succ, tlab_bad))
    seen, order, preds = set(), [], {}
    for s in init():
        seen.add(s)
        order.append(s)
    failed, seen_facts = None, set()
    for s in order:                       # order grows while iterating
        hit = [b for b in bad(s) if b in props]
        if hit:
            failed = hit[0]
            break
        nxt = list(succ(s, neg))
        for t in nxt:
            preds.setdefault(t, []).append(s)
            if t not in seen:
                seen.add(t)
                order.append(t)
            if mode == "tlab" and "SharedTopMonotonic" in props and any(
                    k == "shared" and b < a for k, a, b in zip(s[1], s[0], t[0])):
                failed = "SharedTopMonotonic"
        if mode == "reloc":
            seen_facts.update((s[14], "pinned" if s[7] and s[0] == "done" else ""))
        elif not nxt and not all(x == REFILLS for x in s[9]):
            failed = "deadlock"
        else:
            seen_facts.update(s[1])
        if failed:
            break

    def reaches(goal):
        work = [s for s in order if goal(s)]
        ok = set(work)
        while work:
            for p in preds.get(work.pop(), ()):
                if p not in ok:
                    ok.add(p)
                    work.append(p)
        return ok

    # Possibility checks: from every reachable state the goal stays reachable.
    # TLC checks the stronger fair-liveness form of the same names.
    if not failed and mode == "reloc":
        for name, goal, frm in (
                ("CycleCompletes", lambda s: s[0] == "done", lambda s: True),
                ("WaitersReturn", lambda s: "wait" not in s[9], lambda s: True),
                ("CarriersResume", lambda s: s[2] == ("run", "run"), lambda s: True)):
            if name in props and not all(s in g for g in (reaches(goal),) for s in order if frm(s)):
                failed = name
                break
    if not failed and neg == "none":
        want = {"freed", "inplace", "pinned"} if mode == "reloc" else {"shared", "private"}
        if not want <= seen_facts:
            failed = f"vacuous: {want - seen_facts}"
    return len(order), failed


def find_tlc():
    java = shutil.which("java") or (shutil.which(os.environ["JAVA"]) if os.environ.get("JAVA") else None)
    jars = [os.environ.get("TLA2TOOLS_JAR"), HERE.parent / "existing" / "tla2tools.jar",
            "/usr/share/java/tla2tools.jar", "/usr/local/lib/tla2tools.jar", "/opt/tla2tools.jar"]
    jar = next((str(j) for j in jars if j and Path(j).is_file()), None)
    return (java, jar) if java and jar else None


def tlc(stem, tool):
    with tempfile.TemporaryDirectory() as tmp:
        for f in (f"{MODULE}.tla", f"{stem}.cfg"):
            shutil.copy(HERE / f, tmp)
        try:
            out = subprocess.run(
                [tool[0], "-XX:+UseParallelGC", "-cp", tool[1], "tlc2.TLC", "-noGenerateSpecTE",
                 "-workers", "2", "-config", f"{stem}.cfg", f"{MODULE}.tla"],
                cwd=tmp, capture_output=True, text=True, timeout=120).stdout
        except subprocess.TimeoutExpired:
            return 0, "timeout"
    states = re.findall(r"(\d+) distinct states found, 0 states left", out)
    m = re.search(r"(?:Invariant|property) (\w+) (?:is|was) violated", out)
    if m:
        return 0, m.group(1)
    return (int(states[-1]), None) if "No error has been found" in out and states else (0, "TLC error")


def check_anchors(rt_arg=None):
    root = Path(rt_arg or os.environ.get("CJCJ_RT") or HERE.parents[2] / "cjcj-runtime")
    if not root.is_dir():
        return None
    missing = []
    for a in json.loads((HERE / "anchors.json").read_text())["anchors"]:
        f = root / a["file"]
        text = f.read_text() if f.is_file() else ""
        missing += [f"{a['file']}: {s}" for s in a.get("symbols", [])
                    if not re.search(rf"\b{re.escape(s)}\b", text)]
        missing += [f"{a['file']}: /{p}/" for p in a.get("patterns", []) if not re.search(p, text)]
    return missing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rt", default=None)
    args = ap.parse_args()
    t0, ok, counts = time.time(), True, {}
    stems = sorted(p.stem for p in HERE.glob(f"{MODULE}*.cfg"))

    def judge(tool, stem, res):
        nonlocal ok
        n, failed = res
        props = cfg(stem)[2]
        good = failed is None if "_neg_" not in stem else failed == props[0] and len(props) == 1
        if good and "_neg_" not in stem:
            good = counts.setdefault(stem, n) == n    # both tools: same state count
        ok &= good
        what = f"{n} states" if failed is None else f"violates {failed}"
        print(f"[{'PASS' if good else 'FAIL'}] {tool} {stem}: {what}")

    tool = find_tlc()
    with ProcessPoolExecutor() as px:
        bfs_res = [("BFS", s, fut.result()) for s, fut in [(s, px.submit(bfs, s)) for s in stems]]
    with ThreadPoolExecutor(4) as tx:
        smt = tx.submit(subprocess.run, [sys.executable, str(HERE / "check_zgc_reloc_smt.py")],
                        capture_output=True, text=True, timeout=120)
        tlc_jobs = [("TLC", s, tx.submit(tlc, s, tool)) for s in stems] if tool else []
        for name, stem, res in bfs_res:
            judge(name, stem, res)
        for name, stem, fut in tlc_jobs:
            judge(name, stem, fut.result())
        z = smt.result()
    if not tool:
        print("[SKIP] TLC: java or tla2tools.jar not found; fair liveness was not checked")
    if z.returncode == 77:
        print("[SKIP] SMT: z3 not installed")
    else:
        ok &= z.returncode == 0
        lines = z.stdout.strip().splitlines() or [z.stderr.strip()[-300:]]
        print(f"[{'PASS' if z.returncode == 0 else 'FAIL'}] SMT: "
              f"{sum(x.startswith('[PASS]') for x in lines)} checks, {lines[-1]}")
    missing = check_anchors(args.rt)
    if missing is None:
        print("[SKIP] anchors: runtime checkout not found (set CJCJ_RT)")
    else:
        ok &= not missing
        print("[PASS] anchors" if not missing else "[FAIL] anchors: " + "; ".join(missing))
    print(f"{'OK' if ok else 'FAILED'} in {time.time() - t0:.1f}s")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
