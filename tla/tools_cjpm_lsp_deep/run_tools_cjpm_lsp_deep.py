#!/usr/bin/env python3
"""Unified verification & audit runner for tools_cjpm_lsp_deep.

Verifies:
  1. Source anchors against cjcj-tools (via TOOLS_ROOT env var or --tools DIR).
  2. Live source-level structural invariants and non-blocking [FIND] bug audit
     with exact file:line anchors.
  3. Python BFS model checking of CjpmLspConcurrency (clean + 8 negative controls)
     and exhaustive all-finite-DAG ready-queue deadlock proof.
  4. Z3 SMT-LIB verification (check_tools_alg_smt.py, 6 obligations + 6 mutants).
  5. Real TLC verification (when tlc or Java + tla2tools.jar is available),
     proving exact state-count agreement with Python BFS and catching all 8 faults.

Usage:
  TOOLS_ROOT=/path/to/cjcj-tools python3 run_tools_cjpm_lsp_deep.py
  python3 run_tools_cjpm_lsp_deep.py --tools /path/to/cjcj-tools
Exit: 0 on pass (< 30s), non-zero on failure.
"""
import argparse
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


def default_tools_root() -> Path:
    env = os.environ.get("TOOLS_ROOT")
    if env:
        return Path(env).resolve()
    for cand in (
        Path("/tmp/neon_formal_wave15/_tools_src"),
        HERE.parents[2] / "cjcj-tools",
        HERE.parents[2] / "wt_009_tools_r2",
        Path("/root/cj_build/cjcj-tools"),
        Path("/root/cj_build/wt_009_tools_r2"),
    ):
        if (cand / "packages/cjpm/src/implement/build_parallel.cj").is_file():
            return cand.resolve()
    return Path("/tmp/neon_formal_wave15/_tools_src")


def require(ok, msg):
    if not ok:
        raise AssertionError(msg)


def verify_anchors(root: Path):
    data = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    require(data["suite"] == "tla/" + HERE.name and data["repo"] == "tools", data)
    sym_count = 0
    pat_count = 0
    for entry in data["anchors"]:
        rel = entry["file"]
        require(entry.get("repo", data["repo"]) == "tools", rel)
        full = root / rel
        require(full.is_file(), f"missing anchor file: {full}")
        text = full.read_text(encoding="utf-8")
        for sym in entry.get("symbols", []):
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", sym):
                require(re.search(r"\b" + re.escape(sym) + r"\b", text), f"missing {rel} symbol {sym}")
            else:
                require(sym in text, f"missing {rel} symbol {sym}")
            sym_count += 1
        for pat in entry.get("patterns", []):
            require(re.search(pat, text), f"missing {rel} pattern {pat}")
            pat_count += 1
    print(f"[PASS] Anchors: {len(data['anchors'])} files, {sym_count} symbols, {pat_count} patterns verified in {root}")
    return len(data["anchors"]), sym_count, pat_count


def source_audit_and_findings(root: Path):
    """Verify structural source invariants and emit non-blocking [FIND] reports with exact file:line."""
    def read(rel: str) -> str:
        return (root / rel).read_text(encoding="utf-8")

    def line_of(text: str, needle: str) -> int:
        idx = text.find(needle)
        return text.count("\n", 0, idx) + 1 if idx >= 0 else -1

    findings = []

    def emit_find(rel: str, needle: str, summary: str):
        text = read(rel)
        ln = line_of(text, needle)
        if ln > 0:
            msg = f"[FIND] {rel}:{ln} {summary}"
            print(msg)
            findings.append(msg)

    # Structural assertions on production code
    cp_cfg = read("packages/cjpm/src/config/compiler_plugins.cj")
    require('sources != 1' in cp_cfg and 'target.isSome() && artifact.isSome()' in cp_cfg,
            "compiler_plugins.cj manifest validation changed")
    bp = read("packages/cjpm/src/implement/build_parallel.cj")
    require("linkConsumesTransitiveArchives" in bp and "persistentDependencies" in bp,
            "build_parallel.cj transitive archive tracking changed")
    worker = read("packages/lsp/server/src/Worker.cj")
    require("if (stopping || ticket != generation) { break }" in worker,
            "Worker.cj diagnostic generation check changed")
    print("[PASS] Source structural contracts verified across cjpm and LSPServer")

    # [FIND-1] build_parallel.cj: missing artifact hash returns Rebuild without invalidating cache
    if "let computedHash = if (let Some(computedHash) <- task.tryComputedHash()) {" in bp:
        frag = bp.split("let computedHash = if (let Some(computedHash) <- task.tryComputedHash()) {", 1)[1].split("let newInputCache", 1)[0]
        if "return Rebuild" in frag and "cache.remove" not in frag:
            emit_find(
                "packages/cjpm/src/implement/build_parallel.cj",
                "let computedHash = if (let Some(computedHash) <- task.tryComputedHash()) {",
                "executeTask returns Rebuild when tryComputedHash() is None without calling cache.remove(id); "
                "isFailedOrIncomplete treats Rebuild as complete, leaving stale persistentCache entries visible to downstream forceComputeDepHash."
            )

    # [FIND-2] build_parallel.cj: CheckExists for ordinary native Exe/Dynamic products
    emit_find(
        "packages/cjpm/src/implement/build_parallel.cj",
        "let checkKind = if (compileTask.isPluginOutput) { CheckContents } else { CheckExists }",
        "Ordinary native Exe (and non-macro/non-plugin Dynamic) artifacts use CheckExists (Artifact.incHash() returns 0), "
        "so truncated or corrupted native binaries pass incremental cache validation when .cjo is intact."
    )

    # [FIND-3] compiler_plugins.cj: unhandled JsonException on corrupt/mismatched .plugin.json sidecar
    cp_impl = read("packages/cjpm/src/implement/compiler_plugins.cj")
    if "if (fileExists(manifest)) {" in cp_impl:
        sidecar_block = cp_impl.split("if (fileExists(manifest)) {", 1)[1].split("PluginArtifact(path, id, hash)", 1)[0]
        if "try" not in sidecar_block and ".asObject()" in sidecar_block:
            emit_find(
                "packages/cjpm/src/implement/compiler_plugins.cj",
                'let data = JsonValue.fromStr(String.fromUtf8(File.readFrom(manifest))).asObject()',
                "readPluginArtifact parses optional .plugin.json sidecar with .asObject()/.asString() without catching JSON/type errors; "
                "a corrupt or non-string sidecar aborts plugin resolution instead of falling back to the valid binary SHA-256."
            )

    # [FIND-4] Worker.cj: lock-order race on `current` & missed closedPaths eviction for unopened disk sibling
    emit_find(
        "packages/lsp/server/src/Worker.cj",
        "if (!closed.isEmpty() && current.openedUris.contains(closed)) { closedPaths.add(closed) }",
        "Worker.submit reads current.openedUris under mutex without readers (while run() finally writes current = empty under readers without mutex); "
        "also skips closedPaths.add(closed) if a sibling file was opened and closed before its open generation committed, leaving stale lastGood recovery."
    )

    # [FIND-5] Worker.cj: deferred request reply releases mutex before sending response
    emit_find(
        "packages/lsp/server/src/Worker.cj",
        "else { response(targetId, result) }",
        "AnalysisWorker.respond releases mutex before calling response(targetId, result), "
        "allowing a concurrent textDocument/didClose diagnostic clear to reach stdout before the already-claimed deferred success reply."
    )

    # [FIND-6] main.cj: $/cancelRequest is ignored
    emit_find(
        "packages/lsp/server/src/main.cj",
        'if (method == "initialized" || method == "$/cancelRequest") { return }',
        'Server.receive drops $/cancelRequest without inspecting params.id; pending or active deferred requests are never cancelled by client cancel notifications.'
    )

    # [FIND-7] Semantics.cj: bare CR line-number mismatch in HasErrorAt / FailedBody
    emit_find(
        "packages/lsp/src/Semantics.cj",
        "if (error.fileID == 0 || (error.fileID == id && error.line == point.line + 1)) { return true }",
        "HasErrorAt (and FailedBody) compares frontend 1-based line numbers (LF/CRLF only) directly against LSP ProtocolPosition.line + 1 "
        "(which also counts bare CR '\\r'), checking the wrong line whenever a preceding bare CR exists."
    )

    print(f"[INFO] Non-blocking source audit emitted {len(findings)} [FIND] real bugs")
    return findings


def find_tlc():
    java = os.getenv("JAVA") or shutil.which("java")
    if not java and os.getenv("JAVA_HOME"):
        java = str(Path(os.environ["JAVA_HOME"]) / "bin/java")
    jar = os.getenv("TLA2TOOLS_JAR")
    jars = [
        HERE / "tla2tools.jar",
        Path("/usr/share/java/tla2tools.jar"),
        Path("/opt/tla2tools.jar"),
        Path("/usr/local/lib/tla2tools.jar"),
    ]
    cache = Path("/tmp/npt_tlc_dl")
    if cache.is_dir() and not cache.is_symlink():
        jars.append(cache / "tla2tools.jar")
        if not java and os.access(cache / "jre/bin/java", os.X_OK):
            java = str(cache / "jre/bin/java")
    found = next((p.resolve() for p in ([Path(jar)] if jar else jars) if p.is_file()), None)
    if java and found:
        return [shutil.which(java) or java, "-XX:+UseParallelGC", "-Xmx512m", "-cp", str(found), "tlc2.TLC"]
    tlc = shutil.which("tlc")
    return [tlc] if tlc else None


def run_tlc(cmd, expected_states: int, faults, deadline: float):
    cfg = (HERE / "CjpmLspConcurrency.cfg").read_text(encoding="utf-8")
    require(cfg.count('"none"') == 1, cfg)
    for fault in ("none", *faults):
        with TemporaryDirectory(dir=HERE) as work:
            shutil.copy(HERE / "CjpmLspConcurrency.tla", work)
            Path(work, "CjpmLspConcurrency.cfg").write_text(cfg.replace('"none"', f'"{fault}"'), encoding="utf-8")
            opts = f"-XX:-UsePerfData -Djava.io.tmpdir={work} -Duser.home={work}"
            proc = subprocess.run(
                [*cmd, "-workers", "1", "-metadir", "meta", "CjpmLspConcurrency"],
                env=dict(os.environ, JAVA_TOOL_OPTIONS=opts, HOME=work, TMPDIR=work),
                cwd=work,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=max(1.0, deadline - monotonic()),
            )
        log = proc.stdout
        if fault == "none":
            m = re.search(r"([\d,]+) distinct states found, 0 states left", log)
            require(proc.returncode == 0 and "No error has been found" in log and m, log)
            count = int(m.group(1).replace(",", ""))
            require(count == expected_states, f"TLC states {count} != BFS states {expected_states}")
            print(f"[PASS] TLC CjpmLspConcurrency clean agrees with BFS on {count} distinct states (0 errors, 0 deadlocks)")
        else:
            require(proc.returncode != 0 and "Invariant Safety is violated" in log, f"TLC missed {fault}:\n{log}")
            print(f"[NEG]  TLC caught {fault}")


def main():
    ap = argparse.ArgumentParser(description="Formal verification & audit suite for cjcj-tools (cjpm + LSPServer).")
    ap.add_argument("--tools", type=Path, default=None, help="Path to cjcj-tools checkout (or set TOOLS_ROOT)")
    ap.add_argument("--skip-tlc", action="store_true", help="Skip TLC even if available")
    args = ap.parse_args()

    t0 = monotonic()
    deadline = t0 + 180.0
    root = args.tools.resolve() if args.tools is not None else default_tools_root()

    verify_anchors(root)
    source_audit_and_findings(root)

    import bfs_cjpm_lsp_concurrency as bfs_mod
    bfs_states = bfs_mod.main()

    sys.stdout.flush()
    subprocess.run(
        [sys.executable, "-B", str(HERE / "check_tools_alg_smt.py")],
        cwd=HERE,
        check=True,
        timeout=max(1.0, deadline - monotonic()),
    )

    if not args.skip_tlc:
        cmd = find_tlc()
        if cmd:
            run_tlc(cmd, bfs_states, list(bfs_mod.FAULTS.keys()), deadline)
        else:
            print("[SKIP] TLC unavailable (install tlc or set JAVA and TLA2TOOLS_JAR)")

    elapsed = monotonic() - t0
    print(f"[PASS] tools_cjpm_lsp_deep complete in {elapsed:.2f}s")
    require(elapsed < 30.0, f"exceeded 30s budget: {elapsed:.2f}s")


if __name__ == "__main__":
    main()
