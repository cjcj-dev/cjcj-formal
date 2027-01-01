#!/usr/bin/env python3
"""Runs DynLibMetadataLifecycle through TLC (when available) and an independent
Python BFS, then the Z3 format proofs and the source anchors.

The .cfg files drive both explorers. A control passes only when its single
listed invariant is the one violated. Exit 0 iff nothing that ran failed;
missing tools are reported as [SKIP].

env: RT_ROOT, JAVA, TLA2TOOLS_JAR, Z3_SITE_PACKAGES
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
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
MODULE = "DynLibMetadataLifecycle"
RT_ROOT = Path(os.environ.get("RT_ROOT", ROOT.parent / "cjcj-runtime"))
FIELDS = ("plat target rg rh slot ti est ehdr einit symPc symImg timPc timImg "
          "pc meta ops spurious exiting").split()
G, H = 1, 2                                 # bit masks for the two images
BIT = {"guest": G, "host": H}


def expected(stem):
    return "violated" if re.search(r"_(neg|find\d)_", stem) and not stem.endswith("_fixed") else None


def read_cfg(stem):
    text = (HERE / f"{stem}.cfg").read_text()
    const = {k: v == "TRUE" for k, v in re.findall(r"(\w+) = (TRUE|FALSE)", text)}
    const["MaxOps"] = int(re.search(r"MaxOps = (\d+)", text).group(1))
    return const, text.split("INVARIANTS")[1].split()


def invariants(s):
    d = dict(zip(FIELDS, s))
    refs = {"guest": d["rg"], "host": d["rh"]}
    present = d["slot"] | d["ti"]
    usable = d["est"] == "open" and d["einit"] in ("no", "ok")
    return {
        "TypeOK": 0 <= d["rg"] <= 4 and 0 <= d["rh"] <= 4 and 0 <= d["slot"] <= 3 and 0 <= d["ti"] <= 3,
        "LoadedImageMatchesRegisteredHeader":
            all(p != "resolved" or m == d["target"] for p, m in zip(d["pc"], d["meta"])),
        "NoSpuriousDlclose": not d["spurious"],
        "RegisteredImageMapped": all(refs[h] > 0 for h in BIT if present & BIT[h]),
        "SymReaderQuiescence": d["symPc"] != "dlsym" or refs[d["symImg"]] > 0,
        "TypeInfoReaderQuiescence": d["timPc"] != "hold" or refs[d["timImg"]] > 0,
        "InitImageMapped": all(p != "irun" or refs[m] > 0 for p, m in zip(d["pc"], d["meta"])),
        "HostTypeInfoNeverPurged": d["rh"] == 0 or bool(d["slot"] & H and d["ti"] & H),
        "OpenLibraryIndexed":
            not usable or bool(d["slot"] & BIT[d["ehdr"]] and d["ti"] & BIT[d["ehdr"]]),
    }


def successors(s, k):
    d = dict(zip(FIELDS, s))
    target, tbit = d["target"], BIT[d["target"]]

    def go(**kw):
        return tuple(kw.get(f, d[f]) for f in FIELDS)

    def put(name, t, value):
        old = d[name]
        return old[:t] + (value,) + old[t + 1:]

    def back(t):
        return {"pc": put("pc", t, "idle"), "meta": put("meta", t, "none")}

    def dlclose():
        """None while the destructor purge waits for a TypeInfo reader."""
        key = "rg" if target == "guest" else "rh"
        fini = d[key] == 1 and not d["exiting"] and d["slot"] & tbit
        if fini and k["DrainTim"] and d["timPc"] != "idle":
            return None
        out = {key: d[key] - 1}
        if fini:
            out.update(slot=d["slot"] & ~tbit, ti=d["ti"] & ~tbit)
        return out

    no_sym = not k["DrainSym"] or d["symPc"] == "idle"
    no_tim = not k["DrainTim"] or d["timPc"] == "idle"
    for t in (0, 1):
        p, m = d["pc"][t], d["meta"][t]
        mbit = BIT.get(m, 0)

        def at(phase):
            return put("pc", t, phase)

        if p == "idle" and d["ops"][t] < k["MaxOps"]:
            ops = put("ops", t, d["ops"][t] + 1)
            if d["est"] == "free":
                yield f"T{t} LoadCheck", go(pc=at("dlopen"), ops=ops)
            if d["est"] == "open":
                own = put("meta", t, d["ehdr"])
                if d["einit"] == "no":
                    yield f"T{t} InitBegin", go(pc=at("irun"), ops=ops, einit="busy", meta=own)
                if d["einit"] != "busy" or not k["InitBlocksUnload"]:
                    yield f"T{t} UnloadBegin", go(pc=at("udrain"), ops=ops, est="closing", meta=own)
        elif p == "dlopen":
            first = (d["rg"] if target == "guest" else d["rh"]) == 0
            key = "rg" if target == "guest" else "rh"
            reg = tbit if first else 0
            yield f"T{t} dlopen", go(pc=at("resolve"), slot=d["slot"] | reg, ti=d["ti"] | reg,
                                     **{key: d[key] + 1})
        elif p == "resolve":
            sym = "cell" if d["plat"] == "macho" else target
            got = target if sym == "cell" and k["DerefCell"] else sym
            yield f"T{t} resolve={got}", go(pc=at("resolved"), meta=put("meta", t, got))
        elif p == "resolved":
            yield f"T{t} ImageSlot", go(pc=at("bind" if d["slot"] & mbit else "onload"))
        elif p == "onload":
            if mbit:
                yield f"T{t} OnLoad", go(pc=at("bind"), slot=d["slot"] | mbit, ti=d["ti"] | mbit)
            else:
                yield f"T{t} OnLoad rejects", go(pc=at("failclose"))
        elif p == "failclose":
            c = dlclose()
            if c is not None:
                yield f"T{t} dlclose (E_ARGS)", go(spurious=True, **c, **back(t))
        elif p == "bind" and d["est"] != "closing":
            if not d["slot"] & mbit:
                yield f"T{t} Bind re-registers", go(slot=d["slot"] | mbit, ti=d["ti"] | mbit)
            elif d["est"] == "free":
                yield f"T{t} Bind", go(est="open", ehdr=m, einit="no", **back(t))
            else:
                yield f"T{t} Bind duplicate", go(pc=at("dupclose"))
        elif p == "dupclose":
            c = dlclose()
            if c is not None:
                yield f"T{t} dlclose (duplicate)", go(**c, **back(t))
        elif p == "irun":
            yield f"T{t} Init ok", go(einit="ok", **back(t))
            yield f"T{t} Init fails", go(pc=at("ipurge"))
        elif p == "ipurge":
            yield f"T{t} Init purge", go(pc=at("iwait"), ti=d["ti"] & ~mbit)
        elif p == "iwait" and no_tim:
            yield f"T{t} Init FAILED", go(einit="failed", **back(t))
        elif p == "udrain" and no_sym:
            yield f"T{t} Unload drained", go(pc=at("unreg"))
        elif p == "unreg":
            if d["exiting"] or not d["slot"] & mbit:
                yield f"T{t} UnLoad returns 0", go(pc=at("udlclose"))
            elif k["AtomicUnload"]:
                yield f"T{t} Unregister+purge", go(pc=at("purgewait"), slot=d["slot"] & ~mbit,
                                                   ti=d["ti"] & ~mbit)
            else:
                yield f"T{t} UnregisterImage", go(pc=at("purge"), slot=d["slot"] & ~mbit)
        elif p == "purge":
            yield f"T{t} PurgeImageMetadata", go(pc=at("purgewait"), ti=d["ti"] & ~mbit)
        elif p == "purgewait" and no_tim:
            yield f"T{t} purge drained", go(pc=at("udlclose"))
        elif p == "udlclose":
            c = dlclose()
            if c is not None:
                yield f"T{t} dlclose (unload)", go(pc=at("uclear"), **c)
        elif p == "uclear":
            yield f"T{t} Unload clears entry", go(est="free", ehdr="none", einit="no", **back(t))
    if d["symPc"] == "dlsym":
        yield "FindCJSymbol end", go(symPc="idle", symImg="none")
    elif d["est"] == "open" and d["einit"] != "failed":
        yield "FindCJSymbol pin", go(symPc="dlsym", symImg=d["ehdr"])
    if d["timPc"] == "idle":
        yield "TypeInfo pin", go(timPc="pinned")
    else:
        if d["timPc"] == "pinned":
            for h, b in BIT.items():
                if d["ti"] & b:
                    yield f"TypeInfo follow {h}", go(timPc="hold", timImg=h)
        yield "TypeInfo end", go(timPc="idle", timImg="none")
    if k["AllowExit"] and not d["exiting"]:
        yield "BeginProcessExit", go(exiting=True)


def bfs(stem):
    k, names = read_cfg(stem)
    parent = {}
    for plat in ("elf", "macho", "pe"):
        for target in (("guest", "host") if k["AllowHostAlias"] else ("guest",)):
            parent[(plat, target, 0, 1, H, H, "free", "none", "no", "idle", "none", "idle",
                    "none", ("idle",) * 2, ("none",) * 2, (0, 0), False, False)] = None
    queue = deque(parent)
    while queue:
        s = queue.popleft()
        holds = invariants(s)
        for name in names:
            if not holds[name]:
                trace, plat, target = [], s[0], s[1]
                while parent[s]:
                    s, action = parent[s]
                    trace.append(action)
                return len(parent), name, f"{plat}/{target}: " + " > ".join(reversed(trace))
        for action, nxt in successors(s, k):
            if nxt not in parent:
                parent[nxt] = (s, action)
                queue.append(nxt)
    return len(parent), None, ""


def find_tlc():
    if shutil.which("tlc"):
        return ["tlc"]

    def first(*paths):
        return next((str(p) for p in paths if p and Path(p).is_file()), None)
    java = first(os.environ.get("JAVA"), shutil.which("java"), (os.getenv("JAVA") or shutil.which("java") or "java"))
    jar = first(os.environ.get("TLA2TOOLS_JAR"), ROOT / "tla/existing/tla2tools.jar",
                ROOT / "tla2tools.jar", "/usr/local/lib/tla2tools.jar",
                "/usr/share/java/tla2tools.jar", "/opt/tla2tools.jar",
                (os.getenv("TLC_JAR") or os.getenv("TLA2TOOLS_JAR") or "tla2tools.jar"))
    return [java, "-XX:+UseParallelGC", "-cp", jar, "tlc2.TLC"] if java and jar else None


def tlc(cmd, stem):
    with tempfile.TemporaryDirectory() as tmp:
        for name in (f"{MODULE}.tla", f"{stem}.cfg"):
            shutil.copy(HERE / name, tmp)
        try:
            r = subprocess.run(cmd + ["-workers", "2", "-metadir", f"{tmp}/meta", "-config",
                                      f"{stem}.cfg", MODULE],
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


def smt():
    try:
        return subprocess.run([sys.executable, "-B", str(HERE / "check_loader_format_smt.py")],
                              capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return None


def anchors():
    data = json.loads((HERE / "anchors.json").read_text())
    missing, checked = [], 0
    for item in data["anchors"]:
        path = RT_ROOT / item["file"]
        text = path.read_text() if path.is_file() else ""
        for symbol in item.get("symbols", []):
            checked += 1
            if not re.search(r"(?<!\w)" + re.escape(symbol) + r"(?!\w)", text):
                missing.append(f"{item['file']}: {symbol}")
        for pattern in item.get("patterns", []):
            checked += 1
            if not re.search(pattern, text):
                missing.append(f"{item['file']}: /{pattern}/")
    return checked, missing


def main():
    global RT_ROOT
    ap = argparse.ArgumentParser()
    ap.add_argument("--rt", type=Path, default=RT_ROOT)
    RT_ROOT = ap.parse_args().rt
    began, failures = time.time(), []

    def report(ok, text):
        print(f"[{'PASS' if ok else 'FAIL'}] {text}", flush=True)
        if not ok:
            failures.append(text)

    stems = sorted(p.stem for p in HERE.glob(f"{MODULE}*.cfg"))
    want = {s: read_cfg(s)[1][0] if expected(s) else None for s in stems}
    cmd = find_tlc()
    with ProcessPoolExecutor() as cpu:
        explored = {s: cpu.submit(bfs, s).result() for s in stems}
    with ThreadPoolExecutor(len(stems) + 1) as pool:
        proofs = pool.submit(smt)
        checked = {s: pool.submit(tlc, cmd, s) for s in stems} if cmd else {}
        for s in stems:
            n, bad, trace = explored[s]
            report(bad == want[s], f"BFS {s}: expected={want[s]} got={bad} states={n}")
            if trace:
                print(f"       {trace}")
            if s in checked:
                m, tlc_bad = checked[s].result()
                same = want[s] is not None or m == n
                report(tlc_bad == want[s] and same, f"TLC {s}: expected={want[s]} got={tlc_bad}"
                       + ("" if want[s] else f" states={m}, BFS agrees={same}"))
        if not cmd:
            print("[SKIP] TLC not found (need java and tla2tools.jar); BFS result stands alone")
        r = proofs.result()
    if r is None:
        report(False, "SMT: timeout")
    else:
        print((r.stdout + r.stderr).rstrip())
        if r.returncode == 77:
            print("[SKIP] SMT proofs did NOT run")
        else:
            report(r.returncode == 0, f"SMT exit={r.returncode}")
    if RT_ROOT.is_dir():
        total, missing = anchors()
        report(not missing, f"anchors: {total} checked against {RT_ROOT}, missing={missing}")
    else:
        print(f"[SKIP] anchors: no runtime checkout at {RT_ROOT}")
    elapsed = time.time() - began
    report(elapsed < 180, f"time budget: {elapsed:.1f}s < 180s")
    print(f"{'FAILED' if failures else 'OK'}: {len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
