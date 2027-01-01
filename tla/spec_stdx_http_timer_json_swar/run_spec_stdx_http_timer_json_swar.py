#!/usr/bin/env python3
"""Runs TLC, Python BFS, Z3, the compiled-C differential and source checks.
Exit 0 = every proof/control behaved as expected; [FIND-*] lines never fail the run."""
import argparse, concurrent.futures as cf, datetime, json, multiprocessing, os, re, shutil, subprocess, sys, tempfile, time
sys.dont_write_bytecode = True
D = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, D)
import bfs_spec_stdx_http_timer_json as B
REF = "653bf585"
ap = argparse.ArgumentParser()
ap.add_argument("--stdx", default=os.environ.get("STDX_ROOT", "repos/cjcj-stdx"))
A = ap.parse_args(); T0 = time.time(); fails = []; W = None
MARK = {"timer_wheel.cj": "class TimerWheel", "json_string_escape.c": "swar_json_str_stop", "stream/native/utils.c": "swar_ascii_str_stop",
        "str.cj": "HTTP_CHAR_LUT", "buffered_conn.cj": "parseRequestHeadBytes", "http_header.cj": "headerMask", "json/native.cj": "findJsonStringStop",
        "http/utils.cj": "writeRfc9110DateLine", "http_server1_1.cj": "simpleOrigin"}
origin = {}
def git(*a): return subprocess.run(["git", "-C", A.stdx, *a], capture_output=True, text=True)
def src(path):
    mark = next((m for k, m in MARK.items() if path.endswith(k)), None)
    try:
        t = open(os.path.join(A.stdx, path), encoding="utf-8").read()
        if mark is None or mark in t: origin[path] = "worktree"; return t
    except OSError: pass
    r = git("show", f"{REF}:{path}")
    if r.returncode: sys.exit(f"[ERROR] {path}: not in {A.stdx} worktree and not readable at {REF}")
    origin[path] = REF; return r.stdout
def say(ok, m):
    print(f"[{'PASS' if ok else 'FAIL'}] {m}", flush=True)
    if not ok: fails.append(m)

JAVA = os.environ.get("JAVA") or ((os.getenv("JAVA") or shutil.which("java") or "java") if os.path.isfile((os.getenv("JAVA") or shutil.which("java") or "java")) else shutil.which("java") or "java")
JAR = next((p for p in (os.getenv("TLC_JAR"), os.getenv("TLA2TOOLS_JAR"), "tla2tools.jar", "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar") if p and os.path.isfile(p)), (os.getenv("TLC_JAR") or os.getenv("TLA2TOOLS_JAR") or "tla2tools.jar"))
def tlc(name, workers, sub=None, inv=None):
    c = open(f"{D}/SpecStdxHttpTimerJson.cfg").read()
    for k, v in (sub or {}).items(): c = re.sub(rf"(?m)^  {k} = .*", f"  {k} = {v}", c)
    if inv: c = re.sub(r"(?s)INVARIANTS.*?CHECK", f"INVARIANTS\n  {inv}\nCHECK", c)
    p = f"{W}/{name}"; os.makedirs(p); open(p + "/m.cfg", "w").write(c)
    shutil.copy(f"{D}/SpecStdxHttpTimerJson.tla", p)
    w = min(workers, 4)
    r = subprocess.run([JAVA, "-XX:+UseParallelGC", f"-XX:ParallelGCThreads={min(w, 2)}", "-Xmx512m", "-cp", JAR, "tlc2.TLC", "-workers", str(w),
                        "-metadir", p + "/m", "-config", "m.cfg", "SpecStdxHttpTimerJson.tla"], cwd=p, capture_output=True, text=True, timeout=180)
    v = re.search(r"Invariant (\w+) is violated", r.stdout); n = re.search(r"(\d+) states generated, (\d+) distinct states found, 0 states left", r.stdout)
    return r.returncode, v and v[1], n and (int(n[1]), int(n[2])), r.stdout[-600:]
q = lambda m: {"Modes": '{"%s"}' % m}
MUT = [("obsFold", "line", {"LineSound"}), ("bareLF", "line", {"LineSound"}), ("clte", "frame", {"FrameSound"}), ("dupcl", "frame", {"FrameSound"}),
       ("duphost", "frame", {"MaskExact"}), ("noCascade", "timer", {"TPopComplete"}), ("noGen", "timer", {"TNoLost"}), ("noNotify", "timer", {"TNoLostWakeup"}),
       ("noRewind", "timer", {"TCurBehindNow"}), ("swarNoNot", "swar", {"SwarNoFalsePos"}), ("tail", "scan", {"ScanBounds"})]
PROBE = [("RScanTail", "scan"), ("RSwarFalseLane", "swar"), ("ROverflow", "timer"), ("RCascaded", "timer"), ("RStaleCancel", "timer")]
XF = [("XStrictDueOrder", {"TrackOrder": "TRUE"}), ("XNoFireAfterCancelRet", {"AllowError": "TRUE"}), ("XWorkerSurvivesError", {"AllowError": "TRUE"})]

def cdiff():
    j, u = "src/stdx/encoding/json/native/json_string_escape.c", "src/stdx/encoding/json/stream/native/utils.c"
    p = f"{W}/c"; os.makedirs(p)
    base = os.path.dirname(j)
    hdr_path = os.path.join(A.stdx, base, "json_string_escape.h")
    if os.path.isfile(hdr_path):
        open(p + "/json_string_escape.h", "w").write(open(hdr_path, encoding="utf-8").read())
    else:
        r = git("show", f"{REF}:{base}/json_string_escape.h")
        open(p + "/json_string_escape.h", "w").write(r.stdout)
    open(p + "/new_j.c", "w").write(src(j)); open(p + "/new_u.c", "w").write(src(u))
    o = git("show", f"{REF}~1:{u}")
    have_old = (o.returncode == 0 and bool(o.stdout.strip()))
    if have_old:
        open(p + "/old_u.c", "w").write(o.stdout)
    inc = ["-I" + p] + (["-DHAVE_OLD_READSTRING"] if have_old else [])
    def cc(a): return subprocess.run(["gcc", "-O2", "-w", *inc, *a], cwd=p, capture_output=True, text=True)
    objs = ["new_j.o", "new_u.o", "d.o"]
    jobs = [["-c", "new_j.c"], ["-c", "new_u.c"], ["-c", f"{D}/swar_diff.c", "-o", "d.o"]]
    if have_old:
        jobs.append(["-c", "old_u.c"])
        objs.insert(2, "old_u.o")
    for a in jobs:
        r = cc(a)
        if r.returncode: return False, r.stderr[:500]
    if have_old:
        subprocess.run(["objcopy", "--redefine-sym", "CJ_ReadString=old_ReadString", "--keep-global-symbol=old_ReadString", "old_u.o"], cwd=p)
    r = cc([*objs, "-lm", "-o", "t"])
    if r.returncode: return False, r.stderr[:500]
    r = subprocess.run([p + "/t"], capture_output=True, text=True, timeout=60)
    return r.returncode == 0, r.stdout.strip() or f"rc={r.returncode}"

def date_check():
    """port of writeRfc9110DateLine's civil-from-days over one full 400-year era"""
    MON = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(); DOW = "Sun Mon Tue Wed Thu Fri Sat".split()
    d0 = datetime.date(1970, 1, 1).toordinal()
    for days in range(146097):
        z = days + 719468; era = z // 146097; doe = z - era * 146097
        yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365; doy = doe - (365*yoe + yoe//4 - yoe//100)
        mp = (5*doy + 2) // 153; day = doy - (153*mp + 2)//5 + 1; mo = mp + 3 if mp < 10 else mp - 9; y = yoe + era*400 + (mo <= 2)
        g = datetime.date.fromordinal(d0 + days)
        if (y, mo, day, (days + 4) % 7) != (g.year, g.month, g.day, g.isoweekday() % 7): return False, str(g)
        if days % 97 == 0 and len(f"Date: {DOW[(days+4)%7]}, {day:02d} {MON[mo-1]} {y:04d} 00:00:00 GMT\r\n") != 37: return False, "length"
    return True, "146097 days (one Gregorian era)"

def bug(f, *a):
    try: return f(*a), None
    except B.Bug as e: return None, str(e)

PINS = {
 "src/stdx/net/http/timer_wheel.cj": ["let b = firstBucket()", "if (bTick < nowTick) { return popHead(b) }", "if (bL1 > nowL1) { if (nowTick > curTick) { curTick = nowTick } return None }",
   "curTick = bL1 << L0_BITS reinsertChain(chain)", "curTick = nowL2 << L2_SHIFT reinsertChain(chain)", "if (nowL2 <= c2) { return None }", "if (t <= curTick) { return Int64(curTick & L0_MASK) }",
   "if (idx >= generations.size || generations[idx] != gen) { return }", "} else if (dueMs < workerWakeMs) {", "L0_TICK_MS: UInt64 = 250u64"],
 "src/stdx/net/http/buffered_conn.cj": ["if (colon == pos || colon >= fLimit || buf[colon] != SYMBOL_COLON) { return None }", "if (end + 2 > fLimit || buf[end] != CR || buf[end + 1] != LF) { return None }",
   "if (id == HDR_HOST && (mask & HDR_MASK_HOST) != 0u64) { mask |= HDR_MASK_DUPLICATE_HOST }"],
 "src/stdx/net/http/http_server1_1.cj": ["id == HDR_CONTENT_LENGTH || id == HDR_TRANSFER_ENCODING || id == HDR_HOST"],
 "src/stdx/net/http/utils.cj": ['if (isChunked) { throw HttpException("Both content-length and transfer-encoding are present.")', "let z = days + 719468"],
 "src/stdx/net/http/message_utils.cj": ["v.trim() == first"],
 "src/stdx/encoding/json/native/json_string_escape.c": ["uint64_t ctrl = (w - 0x2020202020202020ULL) & ~w; return (((q - 0x0101010101010101ULL) & ~q) | ((b - 0x0101010101010101ULL) & ~b) | ctrl) & 0x8080808080808080ULL;", "while (pos + 16 <= size)", "while (pos + 8 <= size)"],
 "src/stdx/encoding/json/stream/native/utils.c": ["return (w | ctrl | ((q - 0x0101010101010101ULL) & ~q) | ((b - 0x0101010101010101ULL) & ~b)) & 0x8080808080808080ULL;", "uint64_t folded = w | 0x2020202020202020ULL;"],
}
HT = "src/stdx/net/http/"
FIND = [
 ("FIND-UNSOUND", HT + "timer_wheel.cj", "return popHead(b)", "in-batch firing is not in due order: popHead/popDueInBucket take the first DUE entry in list order. Witness: arm 200 ms, then 100 ms, driver polls at 260 ms -> fires 200, 100. Never early by the ms clock, never missed; across drains order holds. popDue's doc comment does not promise due order"),
 ("FIND-UNSOUND", HT + "timer_wheel.cj", "for (cb in dueTasks)", "cancel() can return and the callback still run: runLoop bumps the generation and moves callbacks to dueTasks under mtx, then runs them unlocked; a cancel in that window is a silent no-op. Callbacks close the connection. A slow earlier callback in the batch widens the window. At-most-once still holds"),
 ("FIND-UNSOUND", HT + "timer_wheel.cj", "catch (_: Exception)", "conditional: a callback that throws an Error (not an Exception) leaves runLoop with workerRunning = true, so arm() never starts another driver and every later HTTP timeout is lost"),
 ("FIND-UNSOUND", HT + "timer_wheel.cj", "let deltaMs = UInt64", "arm() adds ceil(delay) to floor(now): a timer can fire up to (but never) 1 ms before the requested delay"),
 ("FIND-UNSOUND", HT + "buffered_conn.cj", "FieldSpan(UInt16(colon - start)", "latent: parseRequestHeadBytes narrows offsets to UInt16 but only bounds name+value bytes, not OWS, so a caller buffer > 64 KiB can get wrong spans. Only tests/benchmarks call it; tryRequestHead uses a 4096-byte window, where offsets are proved lossless"),
 ("FIND-FP", HT + "http_header.cj", "headerMask |= HDR_MASK_CUSTOM", "headerMask is not exact after parsing: put() of range/if-range/if-none-match/if-modified-since/accept-encoding sets only CUSTOM (bits 16..20 missed), and remove() never clears those bits. No production reader today; CL/TE checks use slots, not the mask"),
]
norm = lambda t: re.sub(r"\s+", " ", re.sub(r"(?m)^\s*//.*$", "", t))

def main():
    global W
    W = tempfile.mkdtemp(prefix=".run_", dir=D)
    try:
        head = git("rev-parse", "--short=8", "HEAD").stdout.strip()
        drift = sum(p_ not in norm(src(f)) for f, ps in PINS.items() for p_ in map(norm, ps)); npins = sum(map(len, PINS.values()))
        an = json.load(open(f"{D}/anchors.json"))["anchors"]
        miss = [(a["file"], y) for a in an for y in a["symbols"] if not re.search(rf"\b{re.escape(y)}\b", src(a["file"]))]
        print(f"stdx={A.stdx} HEAD={head}; sources: {sum(v == 'worktree' for v in origin.values())} from worktree, {sum(v == REF for v in origin.values())} from git object {REF}")
        if head != REF: print(f"[NOTE] {A.stdx} is not checked out at {REF}; files without the P0 code are read with `git show {REF}:<path>`")
        say(not miss, f"anchors: {sum(len(a['symbols']) for a in an)} symbols in {len(an)} files {miss or ''}")
        print(f"[{'PASS' if not drift else 'DRIFT'}] source pins {npins - drift}/{npins}" + (" - models describe " + REF + ", not this source" if drift else ""))
        with cf.ThreadPoolExecutor(4) as tp, cf.ProcessPoolExecutor(4, mp_context=multiprocessing.get_context("spawn")) as pp:
            smt = tp.submit(subprocess.run, [sys.executable, f"{D}/check_spec_stdx_http_timer_json_smt.py", "--stdx", A.stdx], capture_output=True, text=True, timeout=120)
            main_ = tp.submit(tlc, "main", 14); cd = tp.submit(cdiff); dt = pp.submit(date_check)
            mu = [(m, e, tp.submit(tlc, "mut_" + m, 2, {**q(md), "Mutant": f'"{m}"'})) for m, md, e in MUT]
            pr = [(i, tp.submit(tlc, i, 2, q(md), i)) for i, md in PROBE]; xf = [(i, tp.submit(tlc, i, 2, {**q("timer"), **s_}, i)) for i, s_ in XF]
            bf = pp.submit(bug, B.wheel_bfs, 2, 9, (0, 1, 3, 9)); le = pp.submit(bug, B.line_enum, 6)
            rn = [pp.submit(bug, B.wheel_random, sd, 40000) for sd in range(6)]
            bm = [(m, pp.submit(bug, B.wheel_bfs, 2, 9, (0, 1, 3, 9), m)) for m in ("nocascade", "nodirty", "stalemask")]
            rc, v, n, tail = main_.result(); say(rc == 0 and n, f"TLC main: {n[0] if n else '?'} states generated, {n[1] if n else '?'} distinct, 20 invariants" + ("" if rc == 0 else f" violated={v} {tail}"))
            for m, e, f in mu: r = f.result(); say(r[1] in e, f"TLC negative control {m}: violates {r[1]}" + ("" if r[1] else r[3]))
            for i, f in pr: r = f.result(); say(r[1] == i, f"TLC reachability probe {i}: {'reached' if r[1] == i else 'NOT reached ' + r[3]}")
            conf = {}
            for i, f in xf: r = f.result(); conf[i] = r[1] == i; print(f"[INFO] TLC {i}: {'counterexample found (backs a finding)' if conf[i] else 'no counterexample'}")
            r, e = bf.result(); say(not e, f"Python BFS exact wheel port: {r and r[0]} states, {r and r[1]} transitions {e or ''}")
            rs = [f.result() for f in rn]; say(all(not e for _, e in rs), f"real-geometry random runs: 6 x 40000 steps, {sum(r[0] for r, e in rs if r)} pops, {sum(r[1] for r, e in rs if r)} steps with overflow entries {[e for _, e in rs if e] or ''}")
            for m, f in bm: r, e = f.result(); say(bool(e), f"BFS negative control {m}: {e}")
            r, e = le.result(); say(not e, f"field-line enumeration vs regular grammar: {r} strings {e or ''}")
            ok, m = dt.result(); say(ok, f"Date civil-from-days: {m}")
            ok, m = cd.result(); say(ok, f"compiled C vs byte loops / previous CJ_ReadString, guard page: {m}")
            s_ = smt.result(); L = [x for x in s_.stdout.splitlines() if "FAILED" in x or "SMT-SUMMARY" in x]; say(s_.returncode == 0, "Z3 " + " | ".join(L) + s_.stderr[-300:])
        say(B.order_witness() == [200, 100], "in-batch order witness reproduces on the exact port")
        g = git("grep", "-nE", r"parseRequestHeadBytes\(", "HEAD", "--", "src").stdout.splitlines(); print(f"[INFO] parseRequestHeadBytes occurrences in src at HEAD: {len(g)} (1 = definition only)")
        nf = 0
        for tag, f, pat, msg in FIND:
            ln = [i for i, x in enumerate(src(f).splitlines(), 1) if pat in x]
            if "UInt16" in pat: ln = ln[:1]  # line 2 is tryRequestHead, proved lossless
            if ln: nf += 1; print(f"[{tag}] {f}:{','.join(map(str, ln))} {msg}")
            else: print(f"[GONE] {f}: pattern for a {tag} no longer present")
        print(f"RESULT {'FAIL' if fails else 'OK'} findings={nf} (non-blocking) time={time.time() - T0:.1f}s"); return bool(fails)
    finally: shutil.rmtree(W, ignore_errors=True)
if __name__ == "__main__": sys.exit(main())
