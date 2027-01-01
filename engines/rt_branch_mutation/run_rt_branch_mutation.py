#!/usr/bin/env python3
"""Real-source branch coverage and branch mutation testing for the cjcj-runtime core.

Set RT_MUT_WORK to resume cached stages. By default builds use a new temporary directory.
Each mutant is a real source edit, rebuilt with the shipping LTO pipeline in a private overlayfs
view of one warm build tree, so mutants run in parallel without sharing any file.

usage: run_rt_branch_mutation.py [--fresh] [--jobs N] [--stage base,cov,mut,report]
Results are cached per stage and per mutant. --fresh discards the cache.
exit: 0 measurement finished (surviving mutants are a result, not an error), 1 infrastructure failure.
"""
import shlex
import tempfile
import argparse, hashlib, json, os, random, re, shutil, signal, struct, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

OUT = Path(__file__).resolve().parent
RT = Path(os.getenv("RT_ROOT", OUT.parents[1] / "repos/cjcj-runtime")).resolve()
SDK = Path(os.getenv("CANGJIE_HOME", "sdk")).resolve()
# Share the selected workspace with isolated workers and allow staged resumes.
if not os.getenv("RT_MUT_WORK"):
    os.environ["RT_MUT_WORK"] = tempfile.mkdtemp(prefix="rt_mut_")
W = Path(os.environ["RT_MUT_WORK"]).resolve()
os.environ.update(RT_MUT_WORK=str(W), RT_ROOT=str(RT), CANGJIE_HOME=str(SDK))
BASE, COV, RES = W / "base", W / "cov", W / "results"
LLVM = SDK / "third_party/llvm/bin"
PKGS = {"rt_zgc": 16, "rt_zgc_cycle": 28, "rt_sched": 22, "rt_sync": 14,
        "rt_mem": 10, "rt_obj": 10, "rt_net": 20, "rt_loader": 16}
SEED = 29
# Functions whose branches guard barriers, handoff, locks, allocation, loading and the ring.
CRITICAL = {
    "rt_zgc": r"arrier|color|good|bad|heal|forward|insert|claim|mark|push|pop|publish|alloc|find|get|put|steal|retain|live|reloc",
    "rt_zgc_cycle": r"arrier|Slow|Heal|heal|Read|Write|Load|Store|Swap|Cas|Copy|lloc|Page|Remember|remset|Reloc|Forward|Mark|Root|Phase|Driver|Mutator|Park|Drain|Flush|Roll",
    "rt_sched": r"ark|eady|teal|ush|op|ake|orker|andshake|andoff|arrier|imer|xit|chedule|pawn|poll|Poll|top|ermit|lock",
    "rt_sync": r"ock|ait|otify|ake|em|arrier|aferegion|afeRegion|nter|eave|ark|ool|cquire|elease|imeout|tarv",
    "rt_mem": r".", "rt_obj": r".",
    "rt_net": r"ring|Ring|ubmit|omplet|rain|ancel|ecv|end|ccept|uffer|lose|ait|poll|Poll|ork|rob|drop|etain|elease",
    "rt_loader": r"oad|egist|nit|ind|ookup|nsert|row|urge|arse|heck|alid|ayout|nstan|eneric|ache|lose|pen",
}
# Branches in these files are not compiled into the Linux x86_64 runtime.
FOREIGN = re.compile(r"darwin|windows|pe_image|macho|aarch64|_test\.cj$|layout\.cj$")
CHECK_FILES = {"atomics_and_hooks.cj": "rt_asm/src", "scheduler.cj": "rt_sched", "checks.cj": "rt_api/src",
               "lifecycle.cj": "rt_api/src", "close.cj": "rt_net/src", "spinner.cj": "rt_sync/src",
               "zgc_checks.cj": "rt_zgc_cycle/src", "loader_checks.cj": "rt_loader/src"}
WRAP = "-Wl,--wrap=calloc,--wrap=free"
LIBREL = "lib/linux_x86_64_cjnative"
NET_PKGS = ("rt_net", "rt_sched", "rt_sync", "rt_mem")


def env(tmp, **extra):
    e = {k: v for k, v in os.environ.items() if not k.startswith(("CJCJ_", "cjHeap"))}
    libs = [f"{SDK}/runtime/{LIBREL}", f"{SDK}/tools/lib", f"{SDK}/third_party/llvm/lib"]
    e.update(CANGJIE_HOME=str(SDK), TMPDIR=str(tmp), LC_ALL="C", SDKLIBS=":".join(libs), **extra)
    return e


def run(cmd, timeout, e, cwd=None, log=None):
    """Return (rc, output). 124 means timeout. The whole process group is reaped."""
    with open(log or os.devnull, "w+b") as f:
        p = subprocess.Popen([str(c) for c in cmd], stdout=f, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, env=e, cwd=cwd, start_new_session=True)
        try:
            rc = p.wait(timeout)
        except subprocess.TimeoutExpired:
            rc = 124
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.wait()
        if not log:
            return rc, ""
        f.seek(0)
        return rc, f.read().decode(errors="replace")


# ---- Source model -----------------------------------------------------------------------

def blank(text):
    """Replace comments, strings and runes with spaces. Offsets stay valid."""
    pat = re.compile(r"//[^\n]*|/\*.*?\*/|\"\"\".*?\"\"\"|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])+'", re.S)
    return pat.sub(lambda m: re.sub(r"[^\n]", " ", m.group()), text)


def close_of(code, i, a="(", b=")"):
    depth = 0
    for j in range(i, len(code)):
        depth += (code[j] == a) - (code[j] == b)
        if depth == 0:
            return j
    return -1


def compiled_here(text, pos):
    """Evaluate the @When annotation directly above a function for linux/x86_64."""
    head = text[:pos].rstrip("\n").split("\n")
    for line in reversed(head[-8:]):
        s = line.strip()
        if not s or s.startswith("//"):
            continue
        if not s.startswith("@"):
            return True
        m = re.match(r"@When\[(.*)\]", s)
        if m:
            x = m.group(1).replace("&&", " and ").replace("||", " or ")
            x = re.sub(r"!(?!=)", " not ", x)
            try:
                if not eval(x, {"__builtins__": {}}, {"os": "Linux", "arch": "x86_64", "env": "gnu"}):
                    return False
            except Exception:
                pass
    return True


def sites(packages):
    """All if/while decisions of the core packages that exist in the Linux x86_64 build."""
    found = []
    for pkg in PKGS:
        root = packages / pkg
        for path in sorted((root / "src").glob("*.cj") if (root / "src").is_dir() else root.glob("*.cj")):
            if FOREIGN.search(path.name) or path.name in CHECK_FILES or path.name.startswith("cjcj_cov"):
                continue
            text = path.read_text()
            code = blank(text)
            funcs = []
            for m in re.finditer(r"^[ \t]*(?:[a-z]+ +)*(?:func +(\w+)|(init) *\()", code, re.M):
                funcs.append((m.start(), m.group(1) or "init", compiled_here(text, m.start())))
            for m in re.finditer(r"\b(if|while) *\(", code):
                a = m.end() - 1
                b = close_of(code, a)
                cond = code[a + 1:b]
                owner = [f for f in funcs if f[0] <= m.start()]
                name, live = (owner[-1][1], owner[-1][2]) if owner else ("", True)
                if not live or re.search(r"\blet\b|<-", cond) or cond.strip() in ("true", "false"):
                    continue
                body = code[b + 1:]
                k = len(body) - len(body.lstrip())
                early = False
                if body.lstrip().startswith("{"):
                    end = close_of(body, k, "{", "}")
                    early = end - k < 160 and bool(re.search(r"\b(return|continue|break)\b", body[k:end]))
                found.append(dict(pkg=pkg, file=f"packages/{path.relative_to(packages)}",
                                  line=text.count("\n", 0, m.start()) + 1, func=name, kind=m.group(1),
                                  a=a + 1, b=b, cond=" ".join(text[a + 1:b].split()), early=early))
    for i, s in enumerate(found):
        s["id"] = i
    return found


SWAP = {" < ": " <= ", " <= ": " < ", " > ": " >= ", " >= ": " > ", " == ": " != ", " != ": " == ",
        " && ": " || ", " || ": " && "}


def mutations(s, text):
    code = blank(text)[s["a"]:s["b"]]
    for m in re.finditer(r" (<=|>=|==|!=|&&|\|\||<|>)(?= )", code):
        old = m.group(1)
        new = SWAP[f" {old} "].strip()
        op = "relational" if old[0] in "<>" else "equality" if old in ("==", "!=") else "logical"
        yield op, f"{old} -> {new}", s["a"] + m.start(1), s["a"] + m.end(1), new
    raw = text[s["a"]:s["b"]]
    yield "invert", "invert condition", s["a"], s["b"], f"!({raw})"
    if s["early"] and s["kind"] == "if":
        yield "drop_guard", "drop early exit", s["a"], s["b"], f"false && ({raw})"


def choose(all_sites, packages):
    """Seeded choice, independent of coverage: rotate operators, at most two per function first."""
    chosen = []
    for pkg, quota in PKGS.items():
        rng = random.Random(f"{SEED}:{pkg}")
        pools = {}
        for s in all_sites:
            if s["pkg"] != pkg or not re.search(CRITICAL[pkg], s["func"]):
                continue
            for op, what, a, b, new in mutations(s, (packages.parent / s["file"]).read_text()):
                pools.setdefault(op, []).append(dict(s, site=s["id"], op=op, change=what, ma=a, mb=b, new=new))
        for p in pools.values():
            rng.shuffle(p)
        used, lines, n = {}, set(), 0
        order = [o for o in ("relational", "equality", "logical", "invert", "drop_guard") if o in pools]
        cap, idle = 1, 0
        while n < quota and idle < 40:
            progress = False
            for op in order:
                pick = next((c for c in pools[op] if used.get(c["func"], 0) < cap
                             and (c["file"], c["line"]) not in lines), None)
                if pick and n < quota:
                    pools[op].remove(pick)
                    used[pick["func"]] = used.get(pick["func"], 0) + 1
                    lines.add((pick["file"], pick["line"]))
                    pick["mid"] = f"{pkg}-{n:02d}"
                    chosen.append(pick)
                    n += 1
                    progress = True
            if not progress:
                cap += 1
                idle += 1
    return chosen


# ---- Build and check --------------------------------------------------------------------

DRIVER = "/* one binary, one check per fresh process */\n"


def names():
    text = (RT / "tests/soundness/run.sh").read_text()
    return re.search(r"for name in (.*?); do", text, re.S).group(1).replace("\\\n", " ").split()


def prepare(tree, instrument=False):
    shutil.rmtree(tree, ignore_errors=True)
    (tree / "tmp").mkdir(parents=True)
    subprocess.check_call(["rsync", "-a", "--exclude", ".git", f"{RT}/", f"{tree}/root/"])
    (tree / "src").mkdir()
    for x in ("CMakeLists.txt", "cmake", "packages", "scripts", "src"):
        subprocess.check_call(["cp", "-a", tree / "root" / x, tree / "src/"])
    link = WRAP
    if instrument:
        table = sites(tree / "root/packages")
        by = {}
        for s in table:
            by.setdefault(s["file"], []).append(s)
        for file, group in by.items():
            p = tree / "src" / file
            t = p.read_text()
            for s in sorted(group, key=lambda s: -s["a"]):  # nested decisions: inner offsets first
                t = t[:s["a"]] + f"cjcjCovBr({s['id']}u32, " + t[s["a"]:]
                b = s["b"] + len(f"cjcjCovBr({s['id']}u32, ")
                b += sum(len(f"cjcjCovBr({n['id']}u32, ") + 1 for n in group if s["a"] < n["a"] < s["b"])
                t = t[:b] + ")" + t[b:]
            p.write_text(t)
        for pkg in PKGS:
            d = tree / "src/packages" / pkg
            d = d / "src" if (d / "src").is_dir() else d
            if pkg == "rt_obj":  # explicit source list in CMake, so append to a listed file
                f = d / "stackmap.cj"
                f.write_text(f.read_text() + PROBE)
            else:
                (d / "cjcj_cov.cj").write_text(f"package {pkg}\n" + PROBE)
        (tree / "cov.c").write_text(COV_C)
        subprocess.check_call([LLVM / "clang", "-O2", "-fPIC", "-c", tree / "cov.c", "-o", tree / "cov.o"])
        link += f";{tree}/cov.o"
    for f, d in CHECK_FILES.items():
        shutil.copy(tree / "root/tests/soundness" / f, tree / "src/packages" / d)
    subprocess.check_call([sys.executable, tree / "root/tests/soundness/layout.py", tree / "src/packages"])
    (tree / "main.c").write_text("#include <string.h>\n" + "".join(f"extern int {n}(void);\n" for n in names()) +
        "int main(int c,char**v){\n" + "".join(f' if(!strcmp(v[1],"{n}"))return {n}();\n' for n in names()) +
        " return 99;}\n")
    e = env(tree / "tmp")
    rc, log = run(["cmake", "-G", "Ninja", "-S", tree / "src", "-B", tree / "out", f"-DCANGJIE_HOME={SDK}",
                   "-DCJCJ_TARGET_PLATFORM=linux-x64", f"-DCJCJ_LINK_OPTIONS={link}"], 120, e, log=tree / "cmake.log")
    if rc:
        sys.exit(f"cmake failed:\n{log[-3000:]}")
    rc, log = build(tree, e, 16)
    if rc:
        sys.exit(f"build failed:\n{log[-5000:]}")
    live = tree / "live"
    live.mkdir()
    for n in LIVE:
        le = dict(e, LD_LIBRARY_PATH=e["SDKLIBS"])
        rc, log = run([SDK / "bin/cjc", tree / f"root/tests/soundness/{n}.cj", "-O2", "-L", tree / "out" / LIBREL,
                       f"--link-options=-rpath={tree}/out/{LIBREL}", "-o", live / n], 120, le, live, tree / "live.log")
        if rc:
            sys.exit(f"live test {n} did not build:\n{log[-3000:]}")
    rc, log = run([SDK / "bin/cjc", "--freestanding", "-O2", "--import-path", tree / "out/target",
                   "--output-type=staticlib", tree / "root/packages/rt_net/tests/rt_iouring_test.cj",
                   "-o", live / "libtest.a"], 120, e, live, tree / "live.log")
    if rc:
        sys.exit(f"iouring test did not build:\n{log[-3000:]}")


PROBE = """
@FastNative
foreign func cjcj_cov_br(id: UInt32, taken: Bool): Bool
@NoStackGrow
@NoWriteBarrierRec
@NoHeapAlloc
func cjcjCovBr(id: UInt32, taken: Bool): Bool { unsafe { cjcj_cov_br(id, taken) } }
"""
COV_C = r"""
#include <fcntl.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <unistd.h>
/* Shared file mapping: counts survive crashes, _exit and SIGKILL. Counters stop near 1000. */
static uint32_t *tab;
__attribute__((constructor)) static void start(void) {
    const char *f = getenv("COV_FILE");
    int fd = f ? open(f, O_RDWR) : -1;
    if (fd < 0) return;
    void *p = mmap(0, 1 << 20, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    if (p != MAP_FAILED) tab = p;
}
__attribute__((visibility("default"))) _Bool cjcj_cov_br(uint32_t id, _Bool c) {
    uint32_t *t = tab;
    if (t && __atomic_load_n(&t[id * 2 + c], __ATOMIC_RELAXED) < 1000)
        __atomic_fetch_add(&t[id * 2 + c], 1, __ATOMIC_RELAXED);
    return c;
}
"""
STRESS = dict(CJCJ_GC_STRESS="1", CJCJ_POISON_SLAB="1", cjHeapSize="64MB")
LIVE = {"n2c_stack_grow": (dict(CJCJ_COSTACK_KB="16"), 10), "stack_slot_args": (dict(STRESS, CJCJ_COSTACK_KB="16"), 30),
        "reflected_big_sret_gc": (STRESS, 30), "sleep_unsigned_clamp": ({}, 10), "enum_reflect": ({}, 10)}


def build(tree, e, jobs):
    return run(["ninja", "-C", tree / "out", f"-j{jobs}", "cjcj-runtime-merged", "cjcj-runtime-artifacts"],
               600, e, log=tree / "build.log")


def link(tree, e):
    extra = [tree / "cov.o"] if (tree / "cov.o").exists() else []
    clang = [LLVM / "clang", "-fuse-ld=lld", WRAP]
    rc, a = run(clang + [tree / "main.c", tree / "out/target/cjcj-runtime-merged.o", *extra, "-lpthread", "-ldl",
                         "-o", tree / "checks"], 120, e, log=tree / "link.log")
    rc2, b = run(clang + ["-Wl,--defsym=main=uringTestMain,--gc-sections", tree / "live/libtest.a",
                          tree / "out" / LIBREL / "libcangjie-runtime.a", *extra, "-o", tree / "uring"],
                 120, e, log=tree / "link2.log")
    return rc or rc2, a + b


def uring(tree, e, full, binary="uring"):
    """The steps of run_iouring_test.sh except the five timing repetitions."""
    t, tr = tree / binary, tree / "tmp/trace"
    ran = []

    def st(call, args, arg, inject=None, **ex):
        inj = ["-e", f"inject={inject}"] if inject else []
        rc, _ = run(["strace", "-qq", "-e", call, "-o", tr, *inj, t, arg], 40, dict(e, **ex), tree)
        return rc, sum(l.startswith(call + "(") for l in tr.read_text(errors="replace").splitlines())
    steps = [("disabled", "io_uring_setup", "0", None, dict(CJCJ_IO_URING="0"), 0),
             ("enabled", "io_uring_setup", "1", None, dict(CJCJ_IO_URING="1"), 1),
             ("ENOSYS", "io_uring_setup", "0", "io_uring_setup:error=ENOSYS", dict(CJCJ_IO_URING="1"), None),
             ("EPERM", "io_uring_setup", "0", "io_uring_setup:error=EPERM", dict(CJCJ_IO_URING="1"), None),
             ("basic", "io_uring_setup", "basic", "io_uring_setup:error=EINVAL:when=1", {}, None),
             ("no-buffers", "io_uring_register", "no-buffers", "io_uring_register:error=EINVAL", {}, None),
             ("retry", "io_uring_enter", "retry", "io_uring_enter:error=EINTR:when=1", {}, 2)]
    for name, call, arg, inj, ex, want in steps:
        rc, n = st(call, [], arg, inj, **ex)
        ran.append(("iouring:" + name, rc or (0 if want is None or n == want else 90)))
        if ran[-1][1]:
            return ran
    ran.append(("iouring:main", run([t], 60, e, tree)[0]))
    if ran[-1][1] or not full:
        return ran
    for mode in ("uring", "ppoll"):
        rc, out = run(["strace", "-qq", "-s", "0", "-o", tr, t, mode], 120, e, tree, tree / "tmp/replay")
        if not rc:
            n = int(out.split()[0])
            c, clocks = {}, 0
            for l in open(tr, errors="replace"):
                if l.startswith("clock_gettime(CLOCK_MONOTONIC,"):
                    clocks += 1
                elif clocks == 1:
                    k = l.split("(")[0]
                    c[k] = c.get(k, 0) + 1
            ring = mode == "uring"
            ok = (clocks == 2 and set(c) <= {"gettid", "io_uring_enter", "ppoll", "sendto", "recvfrom"}
                  and c.get("sendto", 0) == n * (1 if ring else 2) == c.get("recvfrom", 0)
                  and c.get("io_uring_enter", 0) == (2 * n // 128 if ring else 0)
                  and c.get("ppoll", 0) == (0 if ring else n // 128))
            rc = 0 if ok else 91
        ran.append((f"iouring:syscalls-{mode}", rc))
    return ran


def named(tree, e, par=6):
    def one(n):
        return n, run([tree / "checks", n], 10, e, tree)[0]
    with ThreadPoolExecutor(par) as ex:
        return list(ex.map(one, names()))


def live(tree, e):
    out = []
    for n, (ex, t) in LIVE.items():
        le = dict(e, LD_LIBRARY_PATH=f"{tree}/out/{LIBREL}:{e['SDKLIBS']}", **ex)
        out.append(("live:" + n, run([tree / "live" / n], t, le, tree)[0]))
    return out


def static(tree, e):
    root = tree / "root"
    return [("static:guards", run([sys.executable, root / "tests/soundness/static_guards.py", "--root", root,
                                   "--no-siblings"], 60, e)[0]),
            ("static:formal", run([sys.executable, root / "formal/verify_formal.py"], 60, e)[0])]


def confirm(fails, e):
    """A named kill needs three more mutant failures, alternating with passes of the unmutated binary."""
    sure, shaky = [], []
    for n, _ in fails:
        rounds = []
        for _ in range(3):
            rounds.append((run([BASE / "checks", n], 10, e, BASE)[0], run([BASE / "checks.ref", n], 10, e, BASE)[0]))
            if not rounds[-1][0] or rounds[-1][1]:
                break
        ok = len(rounds) == 3 and all(a and not b for a, b in rounds)
        (sure if ok else shaky).append(n)
        if ok:
            break
    return sure, shaky


def one(mid):
    """Runs inside a private mount namespace: BASE is an overlay view."""
    m = next(x for x in json.loads((W / "mutants.json").read_text()) if x["mid"] == mid)
    e = env(BASE / "tmp")
    r = dict(status="", killed_by=[], checks_run=0)
    t0 = time.time()
    if m["op"] != "noop":
        for tree in ("root", "src"):
            p = BASE / tree / m["file"]
            t = p.read_text()
            assert " ".join(t[m["a"]:m["b"]].split()) == m["cond"], "offsets moved"
            p.write_text(t[:m["ma"]] + m["new"] + t[m["mb"]:])
    else:  # rebuild the package from a comment-only edit
        p = BASE / "src" / m["file"]
        p.write_text(p.read_text() + "\n// noop\n")
    r["static_killed_by"] = [n for n, rc in static(BASE, e) if rc]
    rc, log = build(BASE, e, 3)
    r["build_s"] = round(time.time() - t0, 1)
    if rc:
        bad = [l for l in log.splitlines() if "error" in l.lower()]
        return dict(r, status="INVALID", detail="\n".join(bad[:6]) or log[-500:])
    h = hashlib.sha256((BASE / "out/target/runtime.lto.o").read_bytes()).hexdigest()
    r["object_equal"] = h == (W / "base.sha").read_text()
    if r["object_equal"] and m["op"] != "noop":
        return dict(r, status="KILLED" if r["static_killed_by"] else "EQUIVALENT_OBJECT", killed_by=r["static_killed_by"])
    rc, log = link(BASE, e)
    if rc:
        return dict(r, status="INVALID", detail=log[-800:])
    rcs = {}
    for name, group in (("named", lambda: named(BASE, e)), ("live", lambda: live(BASE, e)),
                        ("uring", lambda: uring(BASE, e, m["pkg"] in NET_PKGS))):
        got = group()
        r["checks_run"] += len(got)
        fails = [(n, rc) for n, rc in got if rc]
        if fails:
            if name == "named":
                sure, shaky = confirm(fails[:5], e)
            else:  # the host is shared: the same steps must fail again, and pass on the reference
                again = {n for n, rc in group() if rc}
                sure = [n for n, _ in fails if n in again]
                if name == "uring" and sure and any(rc for _, rc in uring(BASE, e, m["pkg"] in NET_PKGS, "uring.ref")):
                    sure = []
                shaky = [] if sure else [n for n, _ in fails]
            rcs.update({n: rc for n, rc in fails})
            if sure:
                r["killed_by"] = sure
                r["failing"] = [n for n, _ in fails]
                break
            r.setdefault("unreproduced", []).extend(shaky)
    r["killed_by"] += r["static_killed_by"]
    return dict(r, status="KILLED" if r["killed_by"] else "SURVIVED", rcs=rcs, total_s=round(time.time() - t0, 1))


def spawn(m):
    mid = m["mid"]
    f = RES / f"{mid}.json"
    if f.exists():
        return
    d = W / "mut" / mid
    shutil.rmtree(d, ignore_errors=True)
    (d / "u").mkdir(parents=True)
    (d / "w").mkdir()
    mount = shlex.join(["mount", "-t", "overlay", "overlay", "-o",
                        f"lowerdir={BASE},upperdir={d}/u,workdir={d}/w", str(BASE)])
    worker = shlex.join([sys.executable, str(Path(__file__).resolve()), "--one", mid])
    sh = f"{mount} && ip link set lo up && exec {worker}"
    p = subprocess.run(["unshare", "-m", "-n", "bash", "-c", sh], capture_output=True, text=True, cwd="/")
    try:
        r = json.loads(p.stdout.splitlines()[-1])
        f.write_text(json.dumps(r))
    except (IndexError, ValueError):
        (W / f"infra-{mid}.log").write_text(p.stdout[-3000:] + p.stderr[-6000:])
    shutil.rmtree(d, ignore_errors=True)
    if f.exists():
        print(mid, r["status"], r["killed_by"][:3], flush=True)


def coverage():
    e = env(COV / "tmp")
    table = sites(COV / "root/packages")
    rc, log = link(COV, e)
    if rc:
        sys.exit(f"coverage link failed:\n{log[-3000:]}")
    data, status = {}, {}
    for suite in ("soundness", "iouring"):
        f = COV / f"{suite}.cov"
        f.write_bytes(b"\0" * (1 << 20))
        ce = dict(e, COV_FILE=str(f))
        status[suite] = named(COV, ce, 4) + live(COV, ce) if suite == "soundness" else uring(COV, ce, True)
        data[suite] = struct.unpack(f"<{1 << 18}I", f.read_bytes())
    for s in table:
        for suite, d in data.items():
            s[suite] = [d[2 * s["id"] + 1], d[2 * s["id"]]]
    (W / "coverage.json").write_text(json.dumps(dict(sites=table, checks=status)))


def git_state():
    g = lambda *a: subprocess.check_output(["git", "-C", str(RT), *a], text=True).strip()
    return dict(head=g("rev-parse", "HEAD"), status=g("status", "--porcelain", "--ignored"))


def report(mutants):
    cov = json.loads((W / "coverage.json").read_text())
    st = {s["id"]: s for s in cov["sites"]}
    notes = OUT / "survivor_analysis.json"
    notes = json.loads(notes.read_text()) if notes.exists() else {}
    rows, controls, infra = [], [], []
    for m in mutants:
        f = RES / f"{m['mid']}.json"
        if not f.exists():
            infra.append(m["mid"])
            continue
        r = json.loads(f.read_text())
        if m["op"] == "noop":
            controls.append(dict(id=m["mid"], **r))
            continue
        s = st[m["site"]]
        t, n = (s["soundness"][i] + s["iouring"][i] for i in (0, 1))
        rows.append(dict(id=m["mid"], package=m["pkg"], branch=f"{m['file']}:{m['line']}", function=m["func"],
                         condition=m["cond"], operator=m["op"], change=m["change"],
                         coverage="both" if t and n else "true-only" if t else "false-only" if n else "none",
                         **r, **({"analysis": notes[m["mid"]]} if m["mid"] in notes else {})))

    def rate(rs):
        k = sum(r["status"] == "KILLED" for r in rs)
        dyn = sum(r["status"] == "KILLED" and r["killed_by"] != r["static_killed_by"] for r in rs)
        s = sum(r["status"] == "SURVIVED" for r in rs)
        q = sum(r["status"] == "EQUIVALENT_OBJECT" for r in rs)
        return dict(generated=len(rs), killed=k, killed_dynamically=dyn, survived=s, equivalent_object=q,
                    invalid=sum(r["status"] == "INVALID" for r in rs),
                    kill_rate_pct=round(100 * k / (k + s), 2) if k + s else None)

    def cover(ss):
        o = dict(decisions=len(ss), outcomes=2 * len(ss))
        for name, keys in (("soundness", ["soundness"]), ("iouring", ["iouring"]), ("combined", ["soundness", "iouring"])):
            hit = sum(any(s[k][i] for k in keys) for s in ss for i in (0, 1))
            o[name + "_outcomes_hit"] = hit
            o[name + "_pct"] = round(100 * hit / (2 * len(ss)), 2) if ss else None
        o["decisions_reached"] = sum(any(s["soundness"] + s["iouring"]) for s in ss)
        o["decisions_both_ways"] = sum(all(s["soundness"][i] + s["iouring"][i] for i in (0, 1)) for s in ss)
        return o
    res = dict(
        source=git_state(), sdk=str(SDK), infrastructure_failures=infra, controls=controls,
        coverage=dict(method="decision outcomes of if/while, counted by a source probe in the real LTO build",
                      total=cover(cov["sites"]),
                      per_package={p: cover([s for s in cov["sites"] if s["pkg"] == p]) for p in PKGS},
                      failed_checks_in_instrumented_build=[c for g in cov["checks"].values() for c in g if c[1]]),
        mutation=dict(total=rate(rows), per_package={p: rate([r for r in rows if r["package"] == p]) for p in PKGS},
                      per_operator={o: rate([r for r in rows if r["operator"] == o]) for o in sorted({r["operator"] for r in rows})},
                      reached_branches=rate([r for r in rows if r["coverage"] != "none"]),
                      unreached_branches=rate([r for r in rows if r["coverage"] == "none"])),
        mutants=rows,
        branches=[dict(branch=f"{s['file']}:{s['line']}", function=s["func"], condition=s["cond"][:160],
                       soundness_true_false=s["soundness"], iouring_true_false=s["iouring"]) for s in cov["sites"]])
    (OUT / "results.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(dict(coverage=res["coverage"]["total"], mutation=res["mutation"]["total"],
                          reached=res["mutation"]["reached_branches"], infra=infra,
                          controls=[c["status"] for c in controls], protected_tree=res["source"])))
    return not infra and not res["source"]["status"] and all(c["status"] == "SURVIVED" for c in controls)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fresh", action="store_true")
    ap.add_argument("--jobs", type=int, default=14)
    ap.add_argument("--stage", default="base,cov,mut,report")
    ap.add_argument("--one")
    a = ap.parse_args()
    if a.one:
        try:
            r = one(a.one)
        finally:
            sys.stdout.flush()
        print(json.dumps(r))
        return 0
    if a.fresh:
        for p in (BASE, COV, RES, W / "mut"):
            shutil.rmtree(p, ignore_errors=True)
        for f in ("base.sha", "coverage.json", "mutants.json"):
            (W / f).unlink(missing_ok=True)
    RES.mkdir(parents=True, exist_ok=True)
    stages = a.stage.split(",")
    if "base" in stages and not (W / "base.sha").exists():
        prepare(BASE)
        e = env(BASE / "tmp")
        rc, log = link(BASE, e)
        if rc:
            sys.exit(f"link failed:\n{log[-3000:]}")
        bad = [c for c in static(BASE, e) + named(BASE, e) + live(BASE, e) + uring(BASE, e, True) if c[1]]
        if bad:
            sys.exit(f"baseline is not green: {bad}")
        shutil.copy(BASE / "checks", BASE / "checks.ref")
        shutil.copy(BASE / "uring", BASE / "uring.ref")
        sha = hashlib.sha256((BASE / "out/target/runtime.lto.o").read_bytes()).hexdigest()
        ms = choose(sites(BASE / "root/packages"), BASE / "root/packages")
        for i, p in enumerate(("rt_net/src/iouring_ring.cj", "rt_sched/sched_live.cj", "rt_zgc_cycle/src/z_heap.cj")):
            ms.insert(i * 45, dict(mid=f"control-{i}", op="noop", pkg=p.split("/")[0], file=f"packages/{p}"))
        (W / "mutants.json").write_text(json.dumps(ms))
        (W / "base.sha").write_text(sha)
        print("base ready", len(ms), "mutants", flush=True)
    if "cov" in stages and not (W / "coverage.json").exists():
        prepare(COV, True)
        coverage()
        print("coverage ready", flush=True)
    ms = json.loads((W / "mutants.json").read_text())
    if "mut" in stages:
        with ThreadPoolExecutor(a.jobs) as ex:
            list(ex.map(spawn, ms))
    return 0 if "report" not in stages or report(ms) else 1


if __name__ == "__main__":
    sys.exit(main())
