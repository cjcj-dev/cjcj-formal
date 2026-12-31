#!/usr/bin/env python3
"""Runner: source anchors, Python BFS, TLC, SMT and a fixed clang ABI table.

Exit status reflects the verification only; [FIND-*] lines are non-blocking.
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
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
MODEL = "SpecLlvmAbiGc"
JAVA = os.environ.get("TLC_JAVA") or os.environ.get("JAVA") or ("/tmp/npt_tlc_dl/jre/bin/java" if Path("/tmp/npt_tlc_dl/jre/bin/java").is_file() else shutil.which("java") or "java")
JAR = next((p for p in (os.environ.get("TLA2TOOLS_JAR"), "/tmp/npt_tlc_dl/tla2tools.jar", "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar") if p and Path(p).is_file()), "/tmp/npt_tlc_dl/tla2tools.jar")
MAX_ARGS = 3

# --- Python transliteration of SpecLlvmAbiGc.tla ---------------------------
ABIS = ("sysv", "win64", "aapcs64", "darwin", "wasm32")
SHAPES = ("i32x2", "bool", "pair128", "mix", "hfa", "big", "packed")
REFS = ("a", "c", "d")
BASE = {"a": "a", "d": "a", "c": "c"}
LAYOUTS = ("r", "wr", "rwr", "wwwr", "ww")
MAXG = {"sysv": 6, "win64": 4, "aapcs64": 8, "darwin": 8, "wasm32": 99}
MAXF = {"sysv": 8, "win64": 4, "aapcs64": 8, "darwin": 8, "wasm32": 99}
ARM = ("aapcs64", "darwin")
# Fault -> the invariant it must violate (in both TLC and the BFS)
FAULTS = {"PackedInReg": "ClassExact", "OddPair": "RegSound",
          "SpillConsumesRegs": "RegComplete", "WrongBase": "MapSound",
          "DropDerived": "MapComplete", "SkipReloc": "NoStaleRef",
          "NativeSlotOnWasm": "BitmapExact"}
FACTS = {"i32x2": (8, 4, ((0, 4, False), (4, 4, False))),
         "bool": (1, 1, ((0, 1, False),)),
         "pair128": (16, 16, ((0, 8, False), (8, 8, False))),
         "mix": (16, 8, ((0, 4, False), (8, 8, True))),
         "hfa": (16, 8, ((0, 8, True), (8, 8, True))),
         "big": (24, 8, ((0, 8, False), (8, 8, False), (16, 8, False))),
         "packed": (5, 1, ((0, 1, False), (1, 4, False)))}


class Loc(NamedTuple):
    reg: bool
    g0: int
    g: int
    f0: int
    f: int
    ind: bool


class State(NamedTuple):
    mode: str
    abi: str
    pre: int
    args: tuple
    locs: tuple
    gpr: int
    fpr: int
    live: frozenset
    layout: str
    phase: str
    map: frozenset
    addr: tuple


def align_up(x, n):
    return (x + n - 1) // n * n


def need(b, s, fault):
    """(g, f, indirect, even) as produced by the cjcj classifier."""
    if b == "sysv":
        if s == "packed" and fault == "PackedInReg":
            return 1, 0, False, False
        return {"i32x2": (1, 0), "bool": (1, 0), "pair128": (2, 0), "mix": (1, 1),
                "hfa": (0, 2)}.get(s, (0, 0)) + (False, False)
    if b == "win64":
        return 1, 0, s not in ("i32x2", "bool"), False
    if b == "wasm32":
        return 1, 0, s != "bool", False
    if s in ("i32x2", "bool", "packed"):
        return 1, 0, False, False
    if s == "pair128":
        return 2, 0, False, b == "aapcs64" and fault != "OddPair"
    if s == "mix":
        return 2, 0, False, False
    if s == "hfa":
        return 0, 2, False, False
    return 1, 0, True, False


def spec_need(b, s):
    size, align, leaves = FACTS[s]
    words = {o // 8 for o, _, _ in leaves}
    ints = {o // 8 for o, _, fp in leaves if not fp}
    if b == "sysv":
        if size > 16 or any(o % n for o, n, _ in leaves):
            return 0, 0, False, False
        return len(ints), len(words - ints), False, False
    if b == "win64":
        return 1, 0, size not in (1, 2, 4, 8), False
    if b == "wasm32":
        return 1, 0, len(leaves) != 1, False
    if len(leaves) <= 4 and all(fp for _, _, fp in leaves):
        return 0, len(leaves), False, False
    if size > 16:
        return 1, 0, True, False
    return align_up(size, 8) // 8, 0, False, b == "aapcs64" and align == 16


def ptr(b):
    return 4 if b == "wasm32" else 8


def offsets(b, layout):
    out, end = [], 0
    for k in layout:
        n = ptr(b) if k == "r" else 4
        out.append(align_up(end, n))
        end = out[-1] + n
    return out, end


def init_states():
    old = ("old",) * 3
    none = frozenset()
    for b in ABIS:
        for pre in (0, 1, 5):
            yield State("abi", b, pre, (), (), min(pre, MAXG[b]), 0, none, "", "args", none, old)
        for m in range(8):
            live = frozenset(r for i, r in enumerate(REFS) if m >> i & 1)
            for lay in LAYOUTS:
                yield State("gc", b, 0, (), (), 0, 0, live, lay, "running", none, old)


def successors(s, fault):
    if s.mode == "abi" and len(s.args) < MAX_ARGS:
        for shape in SHAPES:
            g, f, ind, even = need(s.abi, shape, fault)
            g0 = align_up(s.gpr, 2) if even else s.gpr
            fits = (g + f > 0 and (g == 0 or g0 + g <= MAXG[s.abi])
                    and s.fpr + f <= MAXF[s.abi])
            gpr, fpr = s.gpr, s.fpr
            if g:
                gpr = (g0 + g if fits else MAXG[s.abi]
                       if s.abi in ARM or fault == "SpillConsumesRegs" else gpr)
            if f:
                fpr = s.fpr + f if fits else MAXF[s.abi] if s.abi in ARM else fpr
            loc = Loc(fits, g0 if g else 0, g, s.fpr if f else 0, f, ind)
            yield s._replace(args=s.args + (shape,), locs=s.locs + (loc,), gpr=gpr, fpr=fpr)
    if s.mode == "gc" and s.phase == "running":
        refs = s.live - {"d"} if fault == "DropDerived" else s.live
        yield s._replace(phase="parked", map=frozenset(
            (r if fault == "WrongBase" else BASE[r], r) for r in refs))
    if s.mode == "gc" and s.phase == "parked":
        held = {r for p in s.map for r in p} if fault != "SkipReloc" else set()
        yield s._replace(phase="resumed", addr=tuple(
            "new" if r in held else v for r, v in zip(REFS, s.addr)))


def violated(s):
    bad = set()
    g_end, f_end = min(s.pre, MAXG[s.abi]), 0
    g_closed = f_closed = False
    for shape, loc in zip(s.args, s.locs):
        g, f, ind, even = spec_need(s.abi, shape)
        first = align_up(g_end, 2) if even else g_end
        fits = (g + f > 0 and (g == 0 or (not g_closed and first + g <= MAXG[s.abi]))
                and (f == 0 or (not f_closed and f_end + f <= MAXF[s.abi])))
        if (loc.g, loc.f, loc.ind) != (g, f, ind):
            bad.add("ClassExact")
        if loc.reg and not (fits and (not g or loc.g0 == first) and (not f or loc.f0 == f_end)):
            bad.add("RegSound")
        if fits and not loc.reg:
            bad.add("RegComplete")
        if loc.reg:
            g_end = max(g_end, loc.g0 + loc.g) if loc.g else g_end
            f_end = max(f_end, loc.f0 + loc.f) if loc.f else f_end
        elif s.abi in ARM:
            g_closed, f_closed = g_closed or loc.g > 0, f_closed or loc.f > 0
    if s.phase in ("parked", "resumed"):
        if any(d not in s.live or b != BASE[d] for b, d in s.map):
            bad.add("MapSound")
        if s.live - {d for _, d in s.map}:
            bad.add("MapComplete")
    if s.phase == "resumed" and any(v != "new" for r, v in zip(REFS, s.addr) if r in s.live):
        bad.add("NoStaleRef")
    return bad


def bitmap_violated(s, fault):
    if s.mode != "gc":
        return False
    off, end = offsets(s.abi, s.layout)
    refs = [o for o, k in zip(off, s.layout) if k == "r"]
    width = 8 if fault == "NativeSlotOnWasm" else ptr(s.abi)
    bits = {o // width for o in refs}
    slots = align_up(end, ptr(s.abi)) // ptr(s.abi)
    return any((k in bits) != (k * ptr(s.abi) in refs) for k in range(slots)) or \
        any(k >= slots for k in bits)


def bfs(fault):
    seen, bad, generated = set(), set(), 0
    frontier = []
    for s in init_states():
        generated += 1
        if s not in seen:
            seen.add(s)
            frontier.append(s)
    while frontier:
        nxt = []
        for s in frontier:
            bad |= violated(s)
            if bitmap_violated(s, fault):
                bad.add("BitmapExact")
            for t in successors(s, fault):
                generated += 1
                if t not in seen:
                    seen.add(t)
                    nxt.append(t)
        frontier = nxt
    return generated, len(seen), bad


# --- TLC -------------------------------------------------------------------
def run_tlc(fault, root):
    d = Path(root) / fault
    d.mkdir()
    shutil.copy(HERE / f"{MODEL}.tla", d)
    cfg = (HERE / f"{MODEL}.cfg").read_text()
    if 'Fault = "none"' not in cfg:
        return None, None, "cfg has no Fault setting"
    if fault != "none":
        cfg = cfg.replace('Fault = "none"', f'Fault = "{fault}"')
        # Check only the designated invariant, so the verdict is its own.
        head, _ = cfg.split("INVARIANTS")
        cfg = f"{head}INVARIANTS\n  {FAULTS[fault]}\nCHECK_DEADLOCK FALSE\n"
    (d / f"{MODEL}.cfg").write_text(cfg)
    p = subprocess.run([JAVA, "-XX:+UseSerialGC", "-XX:TieredStopAtLevel=1", f"-Djava.io.tmpdir={d}",
                        "-cp", JAR, "tlc2.TLC", "-metadir", str(d / "meta"), "-workers", "1", MODEL],
                       cwd=d, text=True, capture_output=True, timeout=120)
    out = p.stdout + p.stderr
    m = re.search(r"(\d+) states generated, (\d+) distinct states found, 0 states left", out)
    v = re.search(r"Invariant (\w+) is violated", out)
    clean = "No error has been found" in out and p.returncode == 0
    verdict = v.group(1) if v else "ok" if clean else "ERROR: " + " | ".join(out.splitlines()[-4:])
    return (int(m.group(1)), int(m.group(2))) if m else None, p.returncode, verdict


# --- clang table -----------------------------------------------------------
C_SRC = """
struct i32x2 { int a, b; };
struct bool1 { _Bool a; };
struct pair128 { _Alignas(16) long long a; long long b; };
struct mix { int a; double b; };
struct hfa { double a, b; };
struct big { long long a, b, c; };
struct __attribute__((packed)) packed { char a; int b; };
#define T(n) void f_##n(struct n x) {}
T(i32x2) T(bool1) T(pair128) T(mix) T(hfa) T(big) T(packed)
"""
_ARM = "i64;i64;i128;[2 x i64];[2 x double];ptr;i64"
# Coercions read off Classify by hand, in C_SRC order (wasm32 keeps the raw i1 leaf)
CLANG = {
    "sysv": ("x86_64-linux-gnu", "i64;i8;i64,i64;i32,double;double,double;ptr;ptr"),
    "win64": ("x86_64-pc-windows-msvc", "i64;i8;ptr;ptr;ptr;ptr;ptr"),
    "aapcs64": ("aarch64-linux-gnu", _ARM),
    "darwin": ("arm64-apple-macosx11", _ARM),
    "wasm32": ("wasm32-wasi", "ptr;i1;ptr;ptr;ptr;ptr;ptr"),
}


def clang_types(triple):
    p = subprocess.run(["clang", "-target", triple, "-ffreestanding", "-O0", "-S", "-emit-llvm", "-w",
                        "-x", "c", "-", "-o", "-"], input=C_SRC, text=True, capture_output=True, timeout=30)
    if p.returncode:
        return None
    rows = []
    for m in re.finditer(r"^define .*?@f_\w+\((.*)\)[^()]*\{$", p.stdout, re.M):
        rows.append(",".join(re.match(r"\s*(\[[^\]]*\]|\w+)", a).group(1) for a in m.group(1).split(", ")))
    return ";".join(rows)


# --- anchors and findings --------------------------------------------------
def check_anchors(roots):
    data = json.loads((HERE / "anchors.json").read_text())
    n, bad = 0, []
    for a in data["anchors"]:
        path = roots[a["repo"]] / a["file"]
        if not path.is_file():
            bad.append(f"{a['file']}: missing")
            continue
        text = path.read_text(errors="replace")
        for kind, items in (("symbol", a["symbols"]), ("pattern", a["patterns"])):
            for x in items:
                n += 1
                rx = rf"\b{re.escape(x)}\b" if kind == "symbol" else x
                if not re.search(rx, text):
                    bad.append(f"{a['file']}: {kind} {x}")
    return n, bad


def find_line(path, pattern):
    try:
        for i, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            if re.search(pattern, line):
                return i
    except OSError:
        pass
    return None


def findings(roots):
    rel = "packages/codegen/src/ArenaCGCFunctionType.cj"
    line = find_line(roots["cjcj"] / rel, r"isFloatTy\(low\) \|\| lowKind == 1 \|\| lowKind == 17")
    if line is None:
        print(f"[SKIP] finding site not present in {rel}")
        return 0
    print(f"[FIND-UNSOUND] {rel}:{line} SysV Classify widens a low eightbyte of type <2 x half> to i64 "
          "when the high eightbyte has alignment <= 4, so the SSE class becomes INTEGER, e.g. "
          "struct { Float16 a, b; struct { @align(8) Float32 c; } d; }. Source reading; GCC and the psABI use "
          "xmm0, clang 20 has the same defect. Latent: IsPrimitiveCType omits FLOAT16, "
          "so no route from user @C code was demonstrated.")
    return 1


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--llvm", default=os.environ.get("LLVM_ROOT", "/root/cj_build/wt_010_llvm"))
    ap.add_argument("--cjcj", default=os.environ.get("CJCJ_ROOT", "/root/cj_build/wt_010_cjcj"))
    opt = ap.parse_args()
    roots = {"cjcj-llvm": Path(opt.llvm), "cjcj": Path(opt.cjcj)}
    t0 = time.time()
    failures = 0

    def report(ok, msg):
        nonlocal failures
        failures += not ok
        print(f"[{'PASS' if ok else 'FAIL'}] {msg}", flush=True)

    n, bad = check_anchors(roots)
    report(not bad, f"anchors: {n} checked" + "".join(f"\n       {b}" for b in bad))

    smt = subprocess.Popen([sys.executable, "-B", str(HERE / "check_spec_llvm_abi_gc_smt.py")],
                           text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    names = ["none", *FAULTS]
    have_tlc = bool(shutil.which(JAVA) or Path(JAVA).is_file()) and Path(JAR).is_file()
    with tempfile.TemporaryDirectory(prefix=".tlc-", dir=HERE) as tmp, ThreadPoolExecutor(4) as pool:
        jobs = {f: pool.submit(run_tlc, f, tmp) for f in names} if have_tlc else {}
        gen, distinct, viol = bfs("none")
        report(not viol, f"bfs none: generated={gen} distinct={distinct} violated={sorted(viol)}")
        for f, inv in FAULTS.items():
            _, _, viol = bfs(f)
            report(inv in viol, f"bfs control {f}: violated={sorted(viol)} expected={inv}")
        if not have_tlc:
            report(False, f"tlc unavailable: {JAVA} / {JAR}")
        for f, job in jobs.items():
            counts, _, verdict = job.result()
            if f == "none":
                report(verdict == "ok" and counts == (gen, distinct),
                       f"tlc none: (generated, distinct)={counts} verdict={verdict}; equals BFS")
            else:
                report(verdict == FAULTS[f], f"tlc control {f}: {verdict} expected={FAULTS[f]}")

    if shutil.which("clang"):
        for abi, (triple, want) in CLANG.items():
            got = clang_types(triple)
            if got is None:
                print(f"[SKIP] clang cannot target {triple}")
            else:
                report(got == want, f"clang {abi}: {got}" + ("" if got == want else f" expected {want}"))
    else:
        print("[SKIP] clang not found: ABI table not cross-checked")

    out, _ = smt.communicate()
    print(out, end="")
    report(smt.returncode == 0, "smt suite")

    count = findings(roots)
    print("[NOTE] StackMaps.cpp parseImmOperand/parseRegOperand skip constant/undef operands without a "
          "RefPairs entry; correctness needs base and derived to be recordable together (SMT control). "
          "Not reproduced as a miscompile.")
    print("[NOTE] StackMaps slot size is configured only by the X86 and AArch64 printers; wasm32 stack roots "
          "are outside this suite, which covers wasm32 struct bitmaps only.")
    print(f"SUMMARY states={gen}/{distinct} (generated/distinct) model_controls={len(FAULTS)}x2 "
          f"findings={count} failures={failures} time={time.time() - t0:.1f}s")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
