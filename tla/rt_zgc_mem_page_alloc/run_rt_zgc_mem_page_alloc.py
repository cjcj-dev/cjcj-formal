#!/usr/bin/env python3
"""Run the ZGC page-allocator suite.  Exit 0 = every proof and every negative
control behaved as expected and all anchors resolve.  [FIND] lines are
non-blocking.

usage: run_rt_zgc_mem_page_alloc.py [--rt DIR]     (env RT_ROOT also works)
Tool overrides: JAVA, TLA2TOOLS, Z3_PYTHON.
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
P = "packages/rt_zgc_cycle/src/"
NEG = {"leakrange": "VirtualConserved", "leakcap": "Accounting", "nocap": "CapacityBound",
       "nocoalesce": "Coalesced", "overlap": "NoOverlap"}
# id, file, function, regex of the defective statement, text
FINDS = [
 ("F1", P + "z_mcc_alloc.cj", "zTryPinnedPage", r"zAllocPage\(h, kind, zPageSizeFor\(kind, bytes\), 0u8\)",
  "pinned medium objects (>256KiB, <=4MiB) each get their own fixed 32MiB page. A 300KiB pinned object "
  "gets OOM on any empty heap < 32MiB; a 256MiB heap holds only 8 (2.4MiB of data). Reached from MCC_NewPinnedObject."),
 ("F2", P + "z_mcc_alloc.cj", "zMccNewPinnedObject", r"let addr = zAllocPinnedBytes\(h, m, bytes\)",
  "no h==0 check (zMccNewObjectSlow has one). If heap creation fails, h=0 and zAllocPinnedBytes loads from "
  "address ZH_HEAP_BASE: crash instead of OOM. Found by reading; not executed."),
 ("F8", P + "z_page_allocator.cj", "zReserveNewLocked", r"if \(size > zLd\(h \+ ZH_VIRTUAL_SIZE\) - top\)",
  "a free VMEM extent ending at VIRTUAL_TOP is not joined with the untouched tail, so an allocation can fail with "
  "enough contiguous free space. Allocator-level trace printed by the BFS (TAIL); not reproduced in a running runtime."),
 ("F3", P + "z_page_allocator.cj", "zUncommitLocked", r"let want = zAlign\(bytes - done, Z_GRANULE_SIZE\)",
  "latent, no production caller found: bytes=2^64-1 makes want=0, take=0; the loop never advances, holds ALLOC_LOCK "
  "and inserts zero-size VMEM extents. Public via zUncommit and ZPageCache.evict."),
 ("F4", P + "z_page_allocator.cj", "zPageSizeFor", r"return zAlign\(bytes, Z_GRANULE_SIZE\)",
  "latent, no production caller found: LARGE bytes > 2^64-2MiB wraps to size 0 and zAllocatePage returns a zero-size page."),
 ("F5", P + "z_mutator.cj", "zMutatorAlloc", r"zAlign\(UInt64\(ARRAY_HEADER_SIZE\) \+ count \* unit, 8u64\)",
  "latent, only test callers found: count=2^61, unit=8 allocates just the array header for a 2^61-element array."),
 ("F6", P + "z_heap.cj", "zTlabLiveExtendedEnd", r"let spare = zLd\(tlab \+ ZNT_HARD_END\) - top - sizeBytes",
  "latent, only test callers found: sizeBytes > hardEnd-top underflows spare and returns an end past hardEnd."),
]


def first(*c):
    return next((str(x) for x in c if x and (Path(x).exists() or shutil.which(str(x)))), None)


def find_z3_python():
    for c in (os.environ.get("Z3_PYTHON"), sys.executable, "python3"):
        if c and subprocess.run([c, "-c", "import z3"], capture_output=True).returncode == 0:
            return c
    return None


def check_anchors(rt):
    miss, n = [], 0
    doc = json.loads((HERE / "anchors.json").read_text())
    for a in doc["anchors"]:
        f = rt / a["file"]
        if not (HERE / a["model"]).is_file():
            miss.append("model " + a["model"])
        if not f.is_file():
            miss.append(a["file"])
            continue
        t = f.read_text(errors="replace")
        for s in a["symbols"]:
            n += 1
            if not re.search(r"\b%s\b" % re.escape(s), t):
                miss.append(a["file"] + ":" + s)
        for p in a.get("patterns", []):
            n += 1
            if not re.search(p, t):
                miss.append(a["file"] + ":/" + p + "/")
    return n, miss


def locate(rt, file, func, pat):
    f = rt / file
    if not f.is_file():
        return None
    inside = False
    for i, l in enumerate(f.read_text(errors="replace").splitlines(), 1):
        if re.search(r"\bfunc\s+\w+", l):
            inside = bool(re.search(r"\bfunc\s+%s\b" % func, l))
        if inside and re.search(pat, l):
            return i
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rt", default=os.environ.get("RT_ROOT", "repos/cjcj-runtime"))
    rt, t0, bad = Path(ap.parse_args().rt), time.time(), []

    def res(name, ok, detail):
        print("[%s] %s: %s" % ("PASS" if ok else "FAIL", name, detail))
        if not ok:
            bad.append(name)

    n, miss = check_anchors(rt)
    res("anchors", not miss, "%d symbols/patterns under %s%s" % (n, rt, "" if not miss else "; missing " + ", ".join(miss)))

    java = first(os.environ.get("JAVA"), (os.getenv("JAVA") or shutil.which("java") or "java"), "java")
    jar = first(os.environ.get("TLA2TOOLS_JAR"), os.environ.get("TLA2TOOLS"),
                "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar",
                "/opt/tla2tools.jar", (os.getenv("TLC_JAR") or os.getenv("TLA2TOOLS_JAR") or "tla2tools.jar"))
    z3py = find_z3_python()
    tmp = Path(tempfile.mkdtemp(prefix=".run_", dir=HERE))
    try:
        jobs = {}
        def spawn(name, cmd):
            out = open(tmp / (name + ".log"), "w+")
            jobs[name] = (subprocess.Popen(cmd, cwd=HERE, stdout=out, stderr=subprocess.STDOUT), out)
        if java and jar:
            for b in ["base"] + list(NEG):
                cfg = "ZgcPageAllocator.cfg" if b == "base" else "ZgcPageAllocator_neg_%s.cfg" % b
                spawn("tlc_" + b, [java, "-XX:+UseParallelGC", "-Xmx1g", "-cp", jar, "tlc2.TLC", "-workers", "2",
                      "-noGenerateSpecTE", "-metadir", str(tmp / b), "-config", cfg, "ZgcPageAllocator.tla"])
        else:
            res("tlc", False, "java or tla2tools.jar not found")
        if z3py:
            spawn("smt", [z3py, "check_page_alloc_smt.py"])
        else:
            res("smt", False, "no python with z3 found")
        spawn("bfs", [sys.executable, "page_alloc_bfs.py"])
        log = {}
        for k, (p, out) in jobs.items():
            try:
                p.wait(max(0.1, 180 - (time.time() - t0)))
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
                out.write("\nTIMEOUT\n")
            out.flush()
            out.seek(0)
            log[k] = (p.returncode, out.read())
            out.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    for k, (rc, t) in log.items():
        if k.startswith("tlc_"):
            b = k[4:]
            d = re.findall(r"([\d,]+) distinct states found", t)
            want = "No error has been found" if b == "base" else "Invariant %s is violated" % NEG[b]
            res("TLC " + b, want in t, "%s (%s distinct states)" % (want if want in t else "UNEXPECTED: " + t[-600:], d[-1] if d else "?"))
        elif k == "smt":
            res("SMT", rc == 0 and "SMT PASS" in t, "%d proofs, %d witnesses/controls; %s"
                % (len(re.findall(r"^ok +PROVE", t, re.M)), len(re.findall(r"^ok +(?:WITNESS|CONTROL)", t, re.M)), t.strip().splitlines()[-1]))
            for l in t.splitlines():
                if l.startswith("FAIL") or "Error" in l:
                    print("    " + l)
        else:
            res("BFS", rc == 0, "exit %s" % rc)
            print("    " + t.strip().replace("\n", "\n    "))

    for i, f, fn, pat, txt in FINDS:
        ln = locate(rt, f, fn, pat)
        if ln:
            print("[FIND] %s %s:%d %s: %s" % (i, f, ln, fn, txt))
        else:
            print("[INFO] %s: statement no longer present in %s (%s); re-audit" % (i, f, fn))
    print("%s in %.1fs" % ("SUITE PASS" if not bad else "SUITE FAIL (" + ", ".join(bad) + ")", time.time() - t0))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
