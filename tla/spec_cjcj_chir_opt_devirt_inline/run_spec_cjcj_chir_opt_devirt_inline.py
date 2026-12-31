#!/usr/bin/env python3
"""Read-only source anchor check, real defect audit, TLC + Python BFS differential
check (with Soundness & Completeness negative controls), and Z3 SMT proofs for
CHIR optimizer passes (Devirtualization, FunctionInline, ConstPropagation, DCE,
RedundantLoadElimination, ValueRange / ArrayBoundsCheckElimination).
"""
import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
MODEL = "SpecChirOptDeep"
DEFAULT_CJCJ = "/root/cj_build/wt_010_cjcj"
TLC_DIR = Path("/tmp/npt_tlc_dl")
REVIEWED_REV = "a406e35d394dde2082eaf6bf903c325e34c054ae"
NONE_VAL = -99


def require(ok, message):
    if not ok:
        raise AssertionError(message)


# ---------------------------------------------------------------------------
# 1. Source anchor verification
# ---------------------------------------------------------------------------

def strip_comments(code: str) -> str:
    code = re.sub(r"//[^\n]*", "", code)
    return re.sub(r"/\*.*?\*/", lambda m: "\n" * m[0].count("\n"), code, flags=re.S)


def verify_sources(root: Path):
    require(root.is_dir(), f"missing cjcj directory {root}")
    if (root / ".git").exists():
        rev = subprocess.check_output(
            ["git", "--no-optional-locks", "-C", str(root), "rev-parse", "HEAD"],
            text=True, timeout=5,
        ).strip()
        print(f"cjcj {root} HEAD {rev}")
        if rev != REVIEWED_REV:
            print(f"[WARN] model reviewed at {REVIEWED_REV[:8]}, checking supplied sources for drift")
    else:
        print(f"cjcj source snapshot {root} (no git metadata)")

    catalog = json.loads((HERE / "anchors.json").read_text(encoding="utf8"))
    require(catalog["repo"] == "cjcj" and catalog["suite"] == "tla/spec_cjcj_chir_opt_devirt_inline",
            "unexpected anchors.json suite/repo")
    files = {}
    total_symbols = 0
    total_patterns = 0
    for anchor in catalog["anchors"]:
        rel = anchor["file"]
        require(anchor["model"] == MODEL and anchor["repo"] == "cjcj" and
                rel.startswith("packages/") and ".." not in Path(rel).parts and
                rel.endswith(".cj") and anchor["symbols"], f"invalid anchor {rel}")
        raw = (root / rel).read_text(encoding="utf8")
        code = strip_comments(raw)
        for sym in anchor["symbols"]:
            decl = r"\b(?:class|struct|enum|let|const|func|var)\s+" + re.escape(sym) + r"\b"
            require(re.search(decl, code), f"missing symbol declaration {rel}:{sym}")
            total_symbols += 1
        for pat in anchor.get("patterns", []):
            require(re.search(pat, code), f"anchor pattern drift {rel} /{pat}/")
            total_patterns += 1
        stem = Path(rel).stem
        require(stem not in files, f"duplicate anchor stem {stem}")
        files[stem] = (rel, raw, code)
    print(f"[PASS] {len(files)} source files, {total_symbols} symbols, {total_patterns} anchor patterns")
    return files


# ---------------------------------------------------------------------------
# 2. Real defect scanner (non-blocking [FIND-UNSOUND] / [FIND-FP] with file:line)
# ---------------------------------------------------------------------------

def line_of(raw: str, fragment: str) -> int:
    idx = raw.index(fragment)
    return raw.count("\n", 0, idx) + 1


def scan_findings(files):
    """Report real defects found in the actual source files (non-blocking)."""
    findings = []

    def loc(stem: str, fragment: str) -> str:
        rel, raw, _ = files[stem]
        return f"{rel}:{line_of(raw, fragment)}"

    def emit(tag: str, sites, msg: str) -> None:
        where = " ".join(loc(s, f) for s, f in sites)
        line = f"[{tag}] {where} {msg}"
        findings.append(line)
        print(line)

    # Finding 1 [UNSOUND]: ArenaRangeAnalysis.ExceptionalTarget drops exception edges for
    # OverflowStrategy.NA / CHECKED on TRY_NUMERIC_CAST and for NA on TRY_* arithmetic.
    ra_code = files["ArenaRangeAnalysis"][2]
    m_cast = re.search(
        r"if\s*\(kind\s*==\s*ExprKind\.TRY_NUMERIC_CAST\)\s*\{.*?"
        r"if\s*\(strategy\s*!=\s*OverflowStrategy\.THROWING\)\s*\{\s*return\s*0\s*\}",
        ra_code, flags=re.S,
    )
    m_arith = re.search(
        r"if\s*\(result\.isOverflow\s*&&\s*strategy\s*==\s*OverflowStrategy\.CHECKED\)\s*\{\s*return\s*ARENA_INVALID_ID\s*\}\s*"
        r"return\s+if\s*\(result\.isOverflow\s*&&\s*strategy\s*==\s*OverflowStrategy\.THROWING\)\s*\{\s*1u32\s*\}\s*else\s*\{\s*0u32\s*\}",
        ra_code, flags=re.S,
    )
    if m_cast and m_arith:
        emit("FIND-UNSOUND", [
            ("ArenaRangeAnalysis", "if (strategy != OverflowStrategy.THROWING) { return 0 }"),
            ("ArenaRangeAnalysis", "return if (result.isOverflow && strategy == OverflowStrategy.THROWING) { 1u32 } else { 0u32 }"),
        ], "ArenaRangeAnalysis.ExceptionalTarget returns normal edge 0 (dropping the catch handler) "
           "for TRY_NUMERIC_CAST under OverflowStrategy.NA/CHECKED and for overflowing TRY_* arithmetic "
           "under OverflowStrategy.NA, contradicting ArenaConstAnalysis (checked = strategy != WRAPPING && != SATURATING) "
           "and ChirArena2BCHIR (which promotes NA to THROWING on throwing ops).")

    # Finding 2 [UNSOUND]: ArenaCFGSimplify.ArenaDeadIfUnused deletes unused LSHIFT/RSHIFT and
    # TYPE_RUNE NUMERIC_CAST whenever CHIRFB_ANNOTATION_NEVER_OVERFLOW_INFO != 0.
    cfg_code = files["ArenaCFGSimplify"][2]
    if re.search(
        r"case\s+ExprKind\.DIV\s*\|\s*ExprKind\.MOD\s*\|\s*ExprKind\.LSHIFT\s*\|\s*ExprKind\.RSHIFT\s*\|\s*ExprKind\.NUMERIC_CAST\s*=>\s*"
        r"ArenaAnnotationBits\(body,\s*body\.ExprAnnotations\(expr\),\s*CHIRFB_ANNOTATION_NEVER_OVERFLOW_INFO\)\s*!=\s*0",
        cfg_code,
    ):
        emit("FIND-UNSOUND", [
            ("ArenaCFGSimplify", "case ExprKind.DIV | ExprKind.MOD | ExprKind.LSHIFT | ExprKind.RSHIFT | ExprKind.NUMERIC_CAST =>"),
            ("ArenaSmallOpts", "!ArenaOptKind(types, body.ReadValue(row.result).typeId, TypeKind.TYPE_RUNE)"),
        ], "ArenaCFGSimplify.ArenaDeadIfUnused eliminates unused LSHIFT/RSHIFT and TYPE_RUNE NUMERIC_CAST "
           "whenever NEVER_OVERFLOW_INFO != 0. CodeGen OverflowDispatcher explicitly keeps shift-count "
           "checks independent of NEVER_OVERFLOW_INFO, and ArenaSmallOpts.IsDead guards TYPE_RUNE casts "
           "against invalid Unicode scalar traps and keeps LSHIFT/RSHIFT live.")

    # Finding 3 [UNSOUND]: ArenaRedundantGetOrThrowElimination omits INLINE_ASM and STORE_ELEMENT_BY_NAME
    # from InvalidateMutable().
    got_code = files["ArenaRedundantGetOrThrowElimination"][2]
    m_got = re.search(r"match\s*\(ArenaKind\(arena,\s*expr\)\)\s*\{(.*?)case\s*_\s*=>", got_code, flags=re.S)
    if m_got and "INLINE_ASM" not in m_got.group(1) and "STORE_ELEMENT_BY_NAME" not in m_got.group(1):
        emit("FIND-UNSOUND", [
            ("ArenaRedundantGetOrThrowElimination", "ExprKind.VARRAY_BUILDER => InvalidateMutable()"),
            ("ArenaRedundantLoadElimination", "case ExprKind.INLINE_ASM =>"),
        ], "ArenaGetOrThrowFlow.Transfer does not call InvalidateMutable() on ExprKind.INLINE_ASM "
           "(non-readonly/non-nomem) or ExprKind.STORE_ELEMENT_BY_NAME, unlike ArenaReachingLoads.Transfer; "
           "a mutable Option<T>& overwritten by inline assembly between two getOrThrow() calls can elide "
           "the second call and return a stale value instead of throwing NoneValueException.")

    # Finding 4 [UNSOUND]: ArenaUselessAllocateElimination.HasFinalizer does not fail closed on
    # Attribute.IMPORTED / Attribute.FOREIGN classes.
    uae_code = files["ArenaUselessAllocateElimination"][2]
    m_fin = re.search(r"private\s+static\s+func\s+HasFinalizer\b(.*?)\n    \}", uae_code, flags=re.S)
    if m_fin and "IMPORTED" not in m_fin.group(1) and "FOREIGN" not in m_fin.group(1):
        emit("FIND-UNSOUND", [
            ("ArenaUselessAllocateElimination", "private static func HasFinalizer("),
            ("ArenaConcreteClass", "if (ArenaHasAttr(attrs, Attribute.IMPORTED) || ArenaHasAttr(attrs, Attribute.FOREIGN)) { return false }"),
        ], "ArenaUselessAllocateElimination.HasFinalizer walks local def.methods/superClass without failing "
           "closed on Attribute.IMPORTED or Attribute.FOREIGN definitions (unlike ArenaConcreteClass.NeverFinalized), "
           "risking elimination of allocations whose imported/foreign class or superclass declares ~init().")

    # Finding 5 [FP]: GuardTargets and InterfaceGuardTargets reject inherited leaf methods (fn.owner != id).
    dv_code = files["ArenaDevirtualization"][2]
    if ("!fn.defined || fn.owner != id || fn.genericParams.len != 0" in dv_code and
            "if (fn.owner != id || fn.genericParams.len != 0" in dv_code):
        emit("FIND-FP", [
            ("ArenaDevirtualization", "if (!fn.defined || fn.owner != id || fn.genericParams.len != 0 ||"),
            ("ArenaDevirtualization", "if (fn.owner != id || fn.genericParams.len != 0 ||"),
        ], "ArenaDispatchTables.GuardTargets and InterfaceGuardTargets reject any concrete leaf class that "
           "inherits the resolved method from a superclass without overriding it (fn.owner != id), even though "
           "ExactSetGuardTargets and GuardDispatch already support inherited implementations via upcast.")

    # Finding 6 [FP]: DCE completeness asymmetry between ArenaCFGSimplify.ArenaDeadIfUnused and
    # ArenaSmallOpts.IsDead.
    so_code = files["ArenaSmallOpts"][2]
    if ("case ExprKind.DIV | ExprKind.MOD | ExprKind.LSHIFT | ExprKind.RSHIFT => false" in so_code and
            "CLASS_STATIC_CAST" not in cfg_code.split("private func ArenaDeadIfUnused", 1)[1].split("\n}", 1)[0]):
        emit("FIND-FP", [
            ("ArenaCFGSimplify", "private func ArenaDeadIfUnused("),
            ("ArenaSmallOpts", "case ExprKind.DIV | ExprKind.MOD | ExprKind.LSHIFT | ExprKind.RSHIFT => false"),
        ], "ArenaCFGSimplify.ArenaDeadIfUnused fails to eliminate unused WRAPPING/SATURATING non-Rune "
           "NUMERIC_CAST and CLASS_STATIC_CAST (eliminated by ArenaSmallOpts.IsDead), while ArenaSmallOpts.IsDead "
           "unconditionally retains unused DIV/MOD even when ArenaRangePropagation.ProvesNoOverflow stamped "
           "NEVER_OVERFLOW_INFO proving non-zero divisor and non-(MIN,-1).")

    return findings


# ---------------------------------------------------------------------------
# 3. Independent Python BFS model checker for SpecChirOptDeep.tla
# ---------------------------------------------------------------------------

def _wrap(x: int) -> int:
    return ((x + 4) % 8) - 4


def _in_range(x: int) -> bool:
    return 0 <= x < 2


def _programs():
    progs = []
    # D: {1} x 0..3 x 0..3 x 0..1 x 0..3
    for a in range(4):
        for b in range(4):
            for c in range(2):
                for d in range(4):
                    progs.append((1, a, b, c, d))
    # I: {2} x 0..4 x 0..1 x 0..1 x 0..1
    for a in range(5):
        for b in range(2):
            for c in range(2):
                for d in range(2):
                    progs.append((2, a, b, c, d))
    # C: {3} x -4..3 x -4..3 x 0..2 x 0..1
    for a in range(-4, 4):
        for b in range(-4, 4):
            for c in range(3):
                for d in range(2):
                    progs.append((3, a, b, c, d))
    # L: {4} x 0..2 x 0..3 x 2..3 x 0..1 : b != 2 or c < 3 or d == 0
    for a in range(3):
        for b in range(4):
            for c in range(2, 4):
                for d in range(2):
                    if b != 2 or c < 3 or d == 0:
                        progs.append((4, a, b, c, d))
    # R: {5} x 0..3 x 0..3 x 0..1 x 0..3
    for a in range(4):
        for b in range(4):
            for c in range(2):
                for d in range(4):
                    progs.append((5, a, b, c, d))
    # B: {6} x -1..2^4 : a <= c <= b
    for a in range(-1, 3):
        for b in range(-1, 3):
            for c in range(-1, 3):
                for d in range(-1, 3):
                    if a <= c <= b:
                        progs.append((6, a, b, c, d))
    return progs


BAD_INPUTS = [
    (1, 0, 1, 1, 1),
    (2, 1, 1, 1, 1),
    (3, 3, 1, 0, 1),
    (4, 0, 2, 3, 0),
    (5, 1, 1, 0, 2),
    (6, 0, 1, 1, 2),
]

MISS_INPUTS = [
    (1, 2, 2, 1, 1),
    (2, 1, 0, 1, 0),
    (3, 3, 2, 1, 1),
    (4, 0, 1, 3, 0),
    (5, 3, 3, 1, 1),
    (6, 0, 1, 1, 0),
]


def _before(p):
    k, a, b, c, d = p
    rt = a if c == 0 else b
    if k == 1:
        return (rt // 2, 0, rt, 0)
    if k == 2:
        if b == 1:
            return (0, 1, -1, 1 if a == 0 else 14)
        if c == 1:
            return (0, 2, -1, 12 if a == 0 else 124)
        if d == 1:
            return (0, 3, -1, 123)
        return (7, 0, -1, 123)
    if k == 3:
        s = a + b
        if -4 <= s <= 3:
            return (s, 0, -1, 0)
        if c == 0:
            return (0, 5, -1, 0)
        if c == 1:
            return (s + 8 if s < -4 else s - 8, 0, -1, 0)
        return (-4 if s < -4 else 3, 0, -1, 0)
    if k == 4:
        if b == 3:
            return (0, 0, -1, 5)
        if b == 2 and c == 3:
            return (0, 5, -1, 0)
        return (0 if a == 0 else _wrap(c + 1), 0, -1, 0)
    if k == 5:
        return (9 if d >= 2 else (8 if rt == 0 else rt), 0, -1, 0)
    # k == 6
    if not _in_range(c):
        return (0, 6, -1, 0)
    if not _in_range(d):
        return (0, 7, -1, 0)
    return (2 * c + d, 0, -1, 0)


def _analyze(p):
    k, a, b, c, d = p
    rt = a if c == 0 else b
    if k == 1:
        if d == 0:
            return rt
        if d == 1 and a == b:
            return a
        if d == 2 and c == 0:
            return a
        return NONE_VAL
    if k == 2:
        return a if a < 2 else NONE_VAL
    if k == 3:
        if d == 0:
            return NONE_VAL
        s = a + b
        if c == 1:
            return _wrap(s)
        if c == 2:
            return 3 if s > 3 else (-4 if s < -4 else s)
        return NONE_VAL if (s < -4 or s > 3) else s
    if k == 4:
        return NONE_VAL if (a != 0 or b == 3 or (b == 2 and d == 0)) else 0
    if k == 5:
        return NONE_VAL if (a != b or a == 0 or d in (2, 3)) else a
    # k == 6
    return 0 if (a >= 0 and b < 2 and d >= 0 and d < 2) else NONE_VAL


def _unsafe(p):
    k, a, b, _, _ = p
    return {1: a, 2: 2, 3: _wrap(a + b), 4: 0, 5: a, 6: 0}[k]


def _after(p, edit):
    if edit == NONE_VAL:
        return _before(p)
    k, a, b, c, d = p
    if k == 1:
        return (edit // 2, 0, edit, 0)
    if k == 2:
        first = 2 if (edit == 2 and c == 1) else (1 if b == 1 else (2 if c == 1 else 0))
        path = 1 if first == 1 else 12
        if first != 0:
            return (0, first, -1, path if edit == 0 else 10 * path + 4)
        return (0 if d == 1 else 7, 3 * d, -1, 10 * path + 3)
    if k == 3:
        return (edit, 0, -1, 0)
    if k == 4:
        return (0, 0, -1, 0)
    if k == 5:
        return (edit, 0, -1, 0)
    return (2 * c + d, 0, -1, 0)


def _must(p):
    k, a, b, c, d = p
    if k == 1:
        return d == 0 or (d == 1 and a == b) or (d == 2 and c == 0)
    if k == 2:
        return a in (0, 1)
    if k == 3:
        return d == 1 and _before(p)[1] == 0
    if k == 4:
        return a == 0 and (b in (0, 1) or (b == 2 and d == 1))
    if k == 5:
        return d < 2 and a == b and a in (1, 2, 3)
    return all(_in_range(i) and _in_range(d) for i in range(a, b + 1))


def bfs_explore(fault: int):
    inputs = _programs() if fault == 0 else (BAD_INPUTS if fault == 1 else MISS_INPUTS)
    init_states = [(p, 0, NONE_VAL, NONE_VAL, (0, 0, -1, 0)) for p in inputs]
    seen = {}
    queue = deque()
    generated = 0
    sound_viol = 0
    comp_viol = 0
    type_viol = 0

    for st in init_states:
        generated += 1
        if st not in seen:
            seen[st] = 1
            queue.append(st)

    while queue:
        st = queue.popleft()
        depth = seen[st]
        p, pc, fact, edit, obs = st
        # Check invariants TypeOK, Soundness, Completeness
        valid_val = lambda v: v == NONE_VAL or (-4 <= v <= 3)
        if not (0 <= pc <= 3 and 1 <= p[0] <= 6 and len(p) == 5 and
                valid_val(fact) and valid_val(edit) and len(obs) == 4):
            type_viol += 1
        if pc == 3 and obs != _before(p):
            sound_viol += 1
        if pc == 3 and _must(p) and edit == NONE_VAL:
            comp_viol += 1

        if pc == 0:
            nxt = (p, 1, _analyze(p), edit, obs)
        elif pc == 1:
            plan = _unsafe(p) if fault == 1 else (NONE_VAL if fault == 2 else fact)
            nxt = (p, 2, fact, plan, obs)
        elif pc == 2:
            nxt = (p, 3, fact, edit, _after(p, edit))
        else:
            nxt = st
        generated += 1
        if nxt not in seen:
            seen[nxt] = depth + 1
            queue.append(nxt)

    max_depth = max(seen.values())
    return {
        "initial": len(init_states),
        "generated": generated,
        "distinct": len(seen),
        "depth": max_depth,
        "type_viol": type_viol,
        "sound_viol": sound_viol,
        "comp_viol": comp_viol,
    }


# ---------------------------------------------------------------------------
# 4. TLC model checker driver (using /tmp/npt_tlc_dl)
# ---------------------------------------------------------------------------

def locate_tlc():
    java = (os.environ.get("JAVA") or
            (str(TLC_DIR / "jre/bin/java") if (TLC_DIR / "jre/bin/java").is_file() else shutil.which("java")))
    jar = next((p for p in (
        os.environ.get("TLA2TOOLS_JAR"),
        str(TLC_DIR / "tla2tools.jar"),
        "/usr/local/lib/tla2tools.jar",
        "/usr/share/java/tla2tools.jar",
    ) if p and Path(p).is_file()), None)
    require(bool(java) and bool(jar), "need java and tla2tools.jar (expected under /tmp/npt_tlc_dl)")
    return str(java), str(jar)


def run_tlc(fault: int, cont: bool = False):
    java, jar = locate_tlc()
    cfg = (HERE / f"{MODEL}.cfg").read_text(encoding="utf8")
    require(cfg.count("Fault = 0") == 1, "baseline SpecChirOptDeep.cfg must set Fault = 0")
    with TemporaryDirectory(dir=HERE, prefix=f".tlc-f{fault}-") as tmp:
        work = Path(tmp)
        shutil.copyfile(HERE / f"{MODEL}.tla", work / f"{MODEL}.tla")
        (work / f"{MODEL}.cfg").write_text(cfg.replace("Fault = 0", f"Fault = {fault}"), encoding="utf8")
        cmd = [
            java, "-XX:-UsePerfData", "-XX:+UseParallelGC", "-XX:ActiveProcessorCount=2",
            "-XX:TieredStopAtLevel=1", "-Xmx384m",
            "-Djava.io.tmpdir=" + str(work), "-Duser.home=" + str(work),
            "-cp", jar, "tlc2.TLC", "-workers", "1", "-seed", "21", "-fp", "0",
            "-cleanup", "-noGenerateSpecTE", "-metadir", str(work / "meta"),
        ]
        if cont:
            cmd.append("-continue")
        cmd.extend(["-config", f"{MODEL}.cfg", f"{MODEL}.tla"])
        res = subprocess.run(
            cmd, cwd=work, capture_output=True, text=True, timeout=120,
            env=dict(os.environ, TMPDIR=str(work), HOME=str(work)),
        )
        log = res.stdout + res.stderr
        counts = re.search(r"([\d,]+) states generated, ([\d,]+) distinct states found, 0 states left", log)
        depth = re.search(r"depth of the complete state graph search is (\d+)", log)
        return {
            "rc": res.returncode,
            "log": log,
            "generated": int(counts.group(1).replace(",", "")) if counts else None,
            "distinct": int(counts.group(2).replace(",", "")) if counts else None,
            "depth": int(depth.group(1)) if depth else None,
            "sound_viol": log.count("Error: Invariant Soundness is violated."),
            "comp_viol": log.count("Error: Invariant Completeness is violated."),
            "type_viol": log.count("Error: Invariant TypeOK is violated."),
        }


def verify_tlc_and_bfs():
    # Run baseline (Fault=0) + both negative-control suites (Fault=1, Fault=2)
    # in parallel: -continue enumerates all 6 passes; fail-fast confirms non-zero exit.
    jobs = [(0, False), (1, True), (2, True), (1, False), (2, False)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        tlc_results = list(pool.map(lambda args: run_tlc(*args), jobs))
    tlc0, tlc1_all, tlc2_all, tlc1_stop, tlc2_stop = tlc_results

    bfs0 = bfs_explore(0)
    bfs1 = bfs_explore(1)
    bfs2 = bfs_explore(2)

    # Baseline Fault=0
    require(tlc0["rc"] == 0 and "No error has been found" in tlc0["log"], f"TLC Fault=0 failed:\n{tlc0['log']}")
    require((tlc0["generated"], tlc0["distinct"], tlc0["depth"]) ==
            (bfs0["generated"], bfs0["distinct"], bfs0["depth"]),
            f"Fault=0 mismatch TLC={(tlc0['generated'], tlc0['distinct'], tlc0['depth'])} BFS={bfs0}")
    require(bfs0["type_viol"] == 0 and bfs0["sound_viol"] == 0 and bfs0["comp_viol"] == 0,
            f"BFS Fault=0 violations: {bfs0}")
    print(f"[PASS] TLC = BFS baseline (Fault=0): {bfs0['initial']} initial, "
          f"{bfs0['generated']} generated, {bfs0['distinct']} distinct, depth {bfs0['depth']}")

    # Soundness negative controls (Fault=1)
    require(tlc1_stop["rc"] != 0 and tlc1_stop["sound_viol"] >= 1,
            f"TLC Fault=1 fail-fast did not fail:\n{tlc1_stop['log']}")
    require(tlc1_all["sound_viol"] == 6 and tlc1_all["comp_viol"] == 0 and tlc1_all["type_viol"] == 0,
            f"TLC Fault=1 -continue expected 6 Soundness violations:\n{tlc1_all['log']}")
    require((tlc1_all["generated"], tlc1_all["distinct"], tlc1_all["depth"]) ==
            (bfs1["generated"], bfs1["distinct"], bfs1["depth"]) and bfs1["sound_viol"] == 6,
            f"Fault=1 BFS mismatch: {bfs1}")
    print(f"[NEG] TLC = BFS Soundness controls (Fault=1): 6/6 passes detected, "
          f"{bfs1['generated']} generated, {bfs1['distinct']} distinct, rc={tlc1_stop['rc']}")

    # Completeness negative controls (Fault=2)
    require(tlc2_stop["rc"] != 0 and tlc2_stop["comp_viol"] >= 1,
            f"TLC Fault=2 fail-fast did not fail:\n{tlc2_stop['log']}")
    require(tlc2_all["comp_viol"] == 6 and tlc2_all["sound_viol"] == 0 and tlc2_all["type_viol"] == 0,
            f"TLC Fault=2 -continue expected 6 Completeness violations:\n{tlc2_all['log']}")
    require((tlc2_all["generated"], tlc2_all["distinct"], tlc2_all["depth"]) ==
            (bfs2["generated"], bfs2["distinct"], bfs2["depth"]) and bfs2["comp_viol"] == 6,
            f"Fault=2 BFS mismatch: {bfs2}")
    print(f"[NEG] TLC = BFS Completeness controls (Fault=2): 6/6 passes detected, "
          f"{bfs2['generated']} generated, {bfs2['distinct']} distinct, rc={tlc2_stop['rc']}")


def main():
    start = monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cjcj", type=Path, default=os.environ.get("CJCJ_ROOT") or DEFAULT_CJCJ,
        help="read-only cjcj source root (overrides CJCJ_ROOT)",
    )
    root = parser.parse_args().cjcj.expanduser().resolve()

    files = verify_sources(root)
    findings = scan_findings(files)
    verify_tlc_and_bfs()

    import check_spec_chir_opt_deep_smt as smt
    smt.main()

    elapsed = monotonic() - start
    print(f"[PASS] {MODEL} complete ({len(findings)} source findings reported) in {elapsed:.2f}s")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, OSError, ValueError, KeyError, ImportError, subprocess.SubprocessError) as e:
        sys.exit(f"[FAIL] {e}")
