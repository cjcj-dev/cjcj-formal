#!/usr/bin/env python3
"""Formal verification runner for CHIR optimization passes (compiler_chir_opt_deep).

Verifies:
1. Source anchors (anchors.json) against the CJCJ compiler source tree.
2. Source soundness audit reporting confirmed CHIR opt defects as non-blocking [FIND].
3. Python BFS exact refinement of ChirOptDeep.tla (Fault=0) + negative controls (Fault=1..8).
4. Optional TLC model checking of ChirOptDeep.tla (Fault=0 + Fault=1..8) agreeing with BFS.
5. Z3 SMT soundness proofs + SAT negative controls (check_chir_opt_deep_smt.py).
"""
import argparse
from collections import deque
import itertools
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
DEFAULT_CJCJ = Path(os.environ.get("CJCJ_ROOT", "repos/cjcj")).resolve()


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def check_anchors(root: Path) -> None:
    data = json.loads((HERE / "anchors.json").read_text(encoding="utf8"))
    require(data["suite"] == "tla/" + HERE.name and data["repo"] == "cjcj", data)
    decl_total = 0
    pat_total = 0
    for entry in data["anchors"]:
        rel = entry["file"]
        require(entry["repo"] == "cjcj" and entry["symbols"], rel)
        full = root / rel
        require(full.is_file(), f"missing anchor file: {full}")
        text = full.read_text(encoding="utf8")
        for sym in entry["symbols"]:
            pat = r"\b(?:func|class|let|var|enum|struct|const|interface)\s+" + re.escape(sym) + r"\b"
            require(re.search(pat, text), f"missing {rel} declaration {sym}")
            decl_total += 1
        for pattern in entry.get("patterns", []):
            require(re.search(pattern, text), f"changed {rel} pattern {pattern}")
            pat_total += 1
    print(f"[PASS] {decl_total} declarations and {pat_total} patterns in {len(data['anchors'])} cjcj anchors")


def source_findings(root: Path) -> list[str]:
    """Audit real CHIR optimization passes and report confirmed defects as non-blocking [FIND]."""
    findings = []

    def report(rel_path: str, needle: str, message: str) -> None:
        full = root / rel_path
        text = full.read_text(encoding="utf8")
        idx = text.find(needle)
        if idx >= 0:
            line = text.count("\n", 0, idx) + 1
            msg = f"[FIND] {rel_path}:{line} {message}"
            findings.append(msg)
            print(msg)

    # Finding 1 & 2: ArenaSmallOpts.IsDead drops CHECKED/NA overflowing ops and volatile/external LOADs.
    small_opts = "packages/chir/src/opt/ArenaSmallOpts.cj"
    small_text = (root / small_opts).read_text(encoding="utf8")
    if "private func IsDead(" in small_text:
        is_dead = small_text.split("private func IsDead(", 1)[1].split("public func RunUselessFuncElimination", 1)[0]
        if "body.WordAt(body.Payload(expr), 0) != 3u64" in is_dead and "OverflowStrategy.WRAPPING" not in is_dead:
            report(
                small_opts,
                "body.WordAt(body.Payload(expr), 0) != 3u64",
                "ArenaSmallOpts.IsDead only excludes strategy 3 (THROWING) on NEG/ADD/SUB/MUL/EXP/NUMERIC_CAST, "
                "unsoundly deleting unused CHECKED (1) and NA (0) overflowing ops (unlike ArenaCFGSimplify.cj:28).",
            )
        if "ExprKind.AND | ExprKind.OR | ExprKind.LOAD" in is_dead:
            report(
                small_opts,
                "ExprKind.AND | ExprKind.OR | ExprKind.LOAD",
                "ArenaSmallOpts.IsDead unconditionally treats ExprKind.LOAD as dead, deleting unused loads from "
                "globals, fields, and volatile/external addresses (unlike ArenaCFGSimplify.cj:21-26).",
            )

    # Finding 3: ArenaUselessAllocateElimination.HasFinalizer does not walk superClass.
    useless_alloc = "packages/chir/src/opt/ArenaUselessAllocateElimination.cj"
    ua_text = (root / useless_alloc).read_text(encoding="utf8")
    if "private static func HasFinalizer(" in ua_text:
        has_fin = ua_text.split("private static func HasFinalizer(", 1)[1].split("private static func IsUpcast", 1)[0]
        if "superClass" not in has_fin:
            report(
                useless_alloc,
                "private static func HasFinalizer(",
                "HasFinalizer inspects only the leaf class methods without walking superClass, allowing "
                "write-only subclass allocations with inherited ~init() finalizers to be deleted.",
            )

    # Finding 4: ArenaConstAnalysis.IntegerWidth + OverflowChecking hardcode host/64-bit width for IntNative/UIntNative.
    const_analysis = "packages/chir/src/opt/ArenaConstAnalysis.cj"
    ca_text = (root / const_analysis).read_text(encoding="utf8")
    if "private func IntegerWidth(" in ca_text:
        int_width = ca_text.split("private func IntegerWidth(", 1)[1].split("private func MakeBool", 1)[0]
        if "TYPE_INT_NATIVE" not in int_width and "case _ => 64u64" in int_width:
            report(
                const_analysis,
                "private func IntegerWidth(",
                "IntegerWidth returns 64u64 for TYPE_INT_NATIVE/TYPE_UINT_NATIVE without target pointer width, "
                "and OverflowChecking.cj:343 uses host @When[arch] rather than target triple; cross-compiling "
                "to 32-bit targets (e.g. wasm32) folds 32..63-bit shifts and 32-bit overflows unsoundly.",
            )

    # Finding 5: ArenaRedundantGetOrThrowElimination matches any std.core::*::getOrThrow without mutation invalidation.
    get_or_throw = "packages/chir/src/opt/ArenaRedundantGetOrThrowElimination.cj"
    got_text = (root / get_or_throw).read_text(encoding="utf8")
    if 'types.ReadString(row.sourceName) == "getOrThrow"' in got_text and "ExprKind.STORE" not in got_text:
        report(
            get_or_throw,
            'types.ReadString(row.sourceName) == "getOrThrow"',
            "Matches any std.core::*::getOrThrow regardless of owner type, receiver mutability, or overload "
            "return type, and keys solely on Operand(expr, 1) without invalidating on STORE/APPLY/INVOKE.",
        )

    print(f"[INFO] Source audit completed: {len(findings)} confirmed [FIND] item(s) (non-blocking)")
    return findings


# --- Python BFS refinement of ChirOptDeep.tla ---

INPUTS = [
    (x, mode, hierarchy, publish, alias, index)
    for x, mode, hierarchy, publish, alias, index in itertools.product(
        (-4, 1, 3),
        ("throw", "wrap", "sat"),
        range(4),
        (False, True),
        (False, True),
        (-1, 0, 1),
    )
]

PENDING = (0, frozenset(), frozenset(), 0, False, 0)
ALL_SLOTS = frozenset(range(4))
BLOCKS_0_6 = frozenset(range(7))
INVARIANT_NAMES = (
    "TypeOK",
    "FoldOK",
    "DispatchOK",
    "EdgesOK",
    "EffectsOK",
    "LifetimeOK",
    "LoadOK",
    "BoundsOK",
    "CaptureOK",
)
EXPECTED_FAULT_VIOLATION = {
    1: "FoldOK",
    2: "DispatchOK",
    3: "EdgesOK",
    4: "EffectsOK",
    5: "LifetimeOK",
    6: "LoadOK",
    7: "BoundsOK",
    8: "CaptureOK",
}


def step_helpers(p, fault: int):
    x, mode, hierarchy, publish, alias, index = p
    overflow = x > 1
    trap = mode == "throw" and overflow
    if trap and fault != 1:
        fold = 9
    elif overflow and mode == "sat":
        fold = 3
    else:
        fold = ((x + 6) % 8) - 4

    if hierarchy == 1:
        known = frozenset({(1, 1), (2, 1)})
    elif hierarchy == 2:
        known = frozenset({(1, 1), (1, 2)})
    else:
        known = frozenset({(1, 1)})
    runtime = known | frozenset({(2, 2)}) if hierarchy == 3 else known
    if hierarchy != 3 and (len(known) == 1 or (fault == 2 and hierarchy == 2)):
        resolve = frozenset({(1, 1)})
    else:
        resolve = frozenset()

    memory = 2 if alias else 1
    return overflow, trap, fold, known, runtime, resolve, memory


def mark_step(p, live: frozenset, fold: int, fault: int) -> frozenset:
    x = p[0]
    add = set(live)
    for b in live:
        if b == 0:
            add.add(2 if x < 0 else 1)
            if fault != 4:
                add.add(9)
        elif b == 1:
            add.add(4 if fold == 9 else 3)
        elif b == 2:
            add.add(3)
            if fault != 3:
                add.add(4)
        elif b == 3:
            add.add(0)
            add.add(5)
            add.add(7)
        elif b == 4:
            add.add(5)
            add.add(7)
        elif b == 7:
            add.add(8)
    return frozenset(add)


def propagate_step(escaped: frozenset, fault: int) -> frozenset:
    if fault == 5:
        return escaped
    add = set(escaped)
    for i in escaped:
        if i < 2:
            add.add(i + 1)
    return frozenset(add)


def check_invariants(p, live: frozenset, escaped: frozenset, result, fault: int) -> list[str]:
    x, mode, hierarchy, publish, alias, index = p
    overflow, trap, _fold, _known, runtime, _resolve, memory = step_helpers(p, fault)
    literal, direct, stack, load, skip, captured = result
    done = result != PENDING
    violated = []

    type_ok = (
        live.issubset(range(11))
        and escaped.issubset(range(4))
        and (literal in range(-4, 4) or literal == 9)
        and stack.issubset(range(4))
        and direct.issubset(runtime)
        and isinstance(skip, bool)
        and load in (0, 1, 2)
        and captured in (0, 1, 2)
    )
    if not type_ok:
        violated.append("TypeOK")

    if done:
        expected_lit = 9 if trap else (x + 2 if x + 2 <= 3 else (x - 6 if mode == "wrap" else 3))
        if literal != expected_lit:
            violated.append("FoldOK")
        if direct not in (frozenset(), runtime):
            violated.append("DispatchOK")
        if x < 0:
            paths = frozenset({0, 2, 3, 4, 5})
        elif trap:
            paths = frozenset({0, 1, 4, 5})
        else:
            paths = frozenset({0, 1, 3, 5})
        if (live & BLOCKS_0_6) != paths:
            violated.append("EdgesOK")
        if not ({7, 8, 9}.issubset(live) and 10 not in live):
            violated.append("EffectsOK")
        if not (3 in stack and (not publish or not (stack & {0, 1, 2}))):
            violated.append("LifetimeOK")
        if load != memory:
            violated.append("LoadOK")
        if skip and index != 0:
            violated.append("BoundsOK")
        if captured != memory:
            violated.append("CaptureOK")
    return violated


def run_bfs(fault: int):
    visited = set()
    queue = deque()
    for p in INPUTS:
        seeds = frozenset({0}) if p[3] else frozenset()
        st = (p, frozenset({0}), seeds, PENDING)
        visited.add(st)
        queue.append(st)

    first_violation = None
    while queue:
        p, live, escaped, result = queue.popleft()
        violated = check_invariants(p, live, escaped, result, fault)
        if violated:
            first_violation = violated
            if fault != 0:
                return len(visited), first_violation
            raise AssertionError(f"Fault={fault} violated {violated} at p={p}")

        _ovf, _trap, fold, _known, _runtime, resolve, memory = step_helpers(p, fault)
        alias = p[4]
        index = p[5]
        m_live = mark_step(p, live, fold, fault)
        p_esc = propagate_step(escaped, fault)

        nxt_states = []
        if live != m_live:
            nxt_states.append((p, m_live, escaped, result))
        if escaped != p_esc:
            nxt_states.append((p, live, p_esc, result))
        if live == m_live and escaped == p_esc:
            commit = (
                fold,
                resolve,
                ALL_SLOTS - escaped,
                1 if (fault == 6 or not alias) else memory,
                (fault == 7) or (0 <= index < 1),
                1 if fault == 8 else memory,
            )
            nxt_states.append((p, live, escaped, commit))

        for nxt in nxt_states:
            if nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)

    return len(visited), first_violation


def tlc_launcher():
    java = os.getenv("JAVA") or shutil.which("java")
    if not java and os.getenv("JAVA_HOME"):
        java = str(Path(os.environ["JAVA_HOME"]) / "bin/java")
    jar = os.getenv("TLA2TOOLS_JAR")
    jars = [
        HERE / "tla2tools.jar",
        HERE.parents[1] / "tla2tools.jar",
        Path("/usr/share/java/tla2tools.jar"),
        Path("/opt/tla2tools.jar"),
        Path("/usr/local/lib/tla2tools.jar"),
    ]
    cache = Path(os.getenv("TLC_HOME", ".tools/tla"))
    if (
        cache.is_dir()
        and not cache.is_symlink()
        and cache.stat().st_uid == os.getuid()
        and not (cache.stat().st_mode & 0o022)
    ):
        jars.append(cache / "tla2tools.jar")
        if not java and os.access(cache / "jre/bin/java", os.X_OK):
            java = str(cache / "jre/bin/java")
    found = next((p.resolve() for p in ([Path(jar)] if jar else jars) if p.is_file()), None)
    if java and found:
        return [shutil.which(java) or java, "-XX:+UseParallelGC", "-Xmx512m", "-cp", str(found), "tlc2.TLC"]
    if jar:
        raise RuntimeError("TLA2TOOLS_JAR requires a readable jar and Java")
    tlc = shutil.which("tlc")
    return [tlc] if tlc else None


def run_tlc(cmd: list[str], fault: int, expected_states: int, deadline: float) -> None:
    cfg = (HERE / "ChirOptDeep.cfg").read_text(encoding="utf8")
    require(cfg.count("Fault = 0") == 1, cfg)
    with TemporaryDirectory(dir=HERE) as work:
        shutil.copy(HERE / "ChirOptDeep.tla", work)
        Path(work, "ChirOptDeep.cfg").write_text(cfg.replace("Fault = 0", f"Fault = {fault}"), encoding="utf8")
        opts = f"-XX:-UsePerfData -Djava.io.tmpdir={work} -Duser.home={work}"
        proc = subprocess.run(
            [*cmd, "-workers", "1", "-metadir", "meta", "ChirOptDeep"],
            env=dict(os.environ, JAVA_TOOL_OPTIONS=opts, HOME=work, TMPDIR=work),
            cwd=work,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=max(1.0, deadline - monotonic()),
        )
    log = proc.stdout
    if fault == 0:
        match = re.search(r"([\d,]+) distinct states found, 0 states left", log)
        require(proc.returncode == 0 and "No error has been found" in log and match, log)
        count = int(match[1].replace(",", ""))
        require(count == expected_states, f"TLC {count} vs BFS {expected_states}")
        print(f"[PASS] TLC ChirOptDeep Fault=0 agrees with BFS on {count} distinct states")
    else:
        inv = EXPECTED_FAULT_VIOLATION[fault]
        require(proc.returncode != 0 and f"Invariant {inv} is violated" in log, log)
        print(f"[NEG] TLC ChirOptDeep Fault={fault} caught {inv}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Verify CHIR optimization soundness suite.")
    ap.add_argument("--cjcj", type=Path, default=None, help="Path to CJCJ compiler repository root.")
    args = ap.parse_args()
    root = (args.cjcj if args.cjcj is not None else DEFAULT_CJCJ).resolve()

    start = monotonic()
    deadline = start + 180.0

    # 1. Source anchors
    check_anchors(root)

    # 2. Source audit ([FIND] non-blocking)
    source_findings(root)

    # 3. Python BFS exact model + all 8 negative controls
    bfs_states, violation = run_bfs(0)
    require(violation is None and bfs_states == 4752, f"BFS Fault=0 got {bfs_states} states, viol={violation}")
    print(f"[PASS] Python BFS ChirOptDeep Fault=0 verified {bfs_states} distinct states (9 invariants)")
    for fault in range(1, 9):
        _, viols = run_bfs(fault)
        expected = EXPECTED_FAULT_VIOLATION[fault]
        require(viols is not None and viols[0] == expected, f"BFS Fault={fault} expected first={expected}, got {viols}")
        print(f"[NEG] Python BFS ChirOptDeep Fault={fault} caught {expected} (all={viols})")

    # 4. Z3 SMT proofs + SAT negative controls
    sys.stdout.flush()
    subprocess.run(
        [sys.executable, "-B", str(HERE / "check_chir_opt_deep_smt.py")],
        cwd=HERE,
        env=dict(os.environ, TMPDIR=str(HERE)),
        check=True,
        timeout=max(1.0, deadline - monotonic()),
    )

    # 5. Optional TLC model checking (Fault=0 + all 8 negative controls)
    cmd = tlc_launcher()
    if cmd:
        for fault in range(0, 9):
            run_tlc(cmd, fault, bfs_states, deadline)
    else:
        print("[SKIP] TLC unavailable. Install tlc or set JAVA and TLA2TOOLS_JAR.")

    elapsed = monotonic() - start
    require(elapsed < 30.0, f"Suite exceeded 30s budget: {elapsed:.2f}s")
    print(f"[PASS] compiler_chir_opt_deep completed in {elapsed:.2f}s")


if __name__ == "__main__":
    main()
