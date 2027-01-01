#!/usr/bin/env python3
"""Verify that every source-code anchor referenced by formal models still exists.

Discovers all `**/anchors.json` across `tla/`, `cbmc/`, `llvm_smt/`, `vcgen/` (and
`abi_matrix/` if present) and checks that every referenced repository file
and function/constant symbol exists in the checked-out pinned repositories.

This prevents silent model-to-code drift when runtime, compiler, stdlib, stdx,
tools, or LLVM code evolves without updating the corresponding formal model.

usage: check_source_anchors.py [--rt DIR] [--cjcj DIR] [--stdlib DIR]
                               [--stdx DIR] [--tools DIR] [--llvm DIR]
                               [--no-siblings] [--require-all] [-v]
exit:  0 all checked anchors exist, 1 missing file/symbol or required repo
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN_DIRS = ("tla", "cbmc", "llvm_smt", "vcgen", "abi_matrix")

# Source-driven suites outside the _wave34 naming convention. Each prints a fixed/neg Z3 pair
# per model, and reads its checkouts from the environment.
PAIRED_SUITES = (
    "deep_tools_llvm",
    "deep_stdlib_stdx",
    "deep_cjcj_llvm_backend",
    "deep_zgc_sched_bmc",
    "chir_alive2_tv_wave35",
    "deep_driver_build_wave35",
    "deep_wasm_browser_e2e",
    "deep_gc_safepoint_abi",
    "deep_stdlib_stdx_safety",
    "deep_stdx_json_syntax_w36",
    "deep_cjcj_sema_macro_w36",
    "deep_stdlib_l0_w36",
    "deep_tools_w36",
    "deep_cjcj_sema_generics_w36",
    "deep_cjcj_diag_macro_basic_w36",
    "deep_cjcj_chir_algebra_w36",
    "deep_cjcj_wasm_lltext_w36",
    "deep_stdlib_math_time_unicode_w36",
    "deep_cjcj_ast_parse_inc_w36",
    "deep_cjcj_modules_cjo_w36",
    "deep_cjcj_bchir_ast2chir_w36",
    "deep_stdlib_core_io_regex_w36",
    "deep_tools_l0_sweep_w37",
    "deep_cjcj_chir_mono_types_w37",
    "deep_runtime_l0_bmc_w37",
    "deep_cjcj_codegen_llvm_w37",
    "deep_cjcj_plugin_inc_w37",
    "deep_cjcj_sema_expr_flow_w37",
    "deep_stdlib_fs_sync_random_w37",
    "declaration_calls",
    "stdx_body_contracts",
)

REPO_ALIASES = {
    "cjcj-runtime": "rt",
    "cjcj_runtime": "rt",
    "cjcjruntime": "rt",
    "rt": "rt",
    "cjcj": "cjcj",
    "compiler": "cjcj",
    "cangjie-compiler": "cjcj",
    "cjcj-std": "stdlib",
    "std": "stdlib",
    "cangjie-runtime": "stdlib",  # Historical manifest IDs are part of suite fingerprints.
    "cangjie_runtime": "stdlib",
    "stdlib": "stdlib",
    "runtime": "stdlib",
    "cjcj-stdx": "stdx",
    "cangjie-stdx": "stdx",
    "cangjie_stdx": "stdx",
    "stdx": "stdx",
    "cjcj-tools": "tools",
    "cjcj_tools": "tools",
    "tools": "tools",
    "cjcj-llvm": "llvm",
    "cjcj_llvm": "llvm",
    "llvm": "llvm",
}

SIBLING_PROBES = {
    "rt": (("wt_010_int_rt", "cjcj-runtime", "wt_009_rt"), "packages/rt_loader/src"),
    "cjcj": (("wt_010_int_cjcj", "cjcj", "wt_009_cjcj"), "packages/codegen/src"),
    "stdlib": (("cjcj-std", "stdlib"), "libs/std/reflect"),
    "stdx": (("cjcj-stdx", "wt_010_perf_stdx_v2", "stdx"), "src/stdx/net/tls"),
    "tools": (("wt_010_int_tools", "cjcj-tools", "tools", "wt_009_tools_r2", "wt_tools"), "packages/cjpm/src/config/wasm_target.cj"),
    "llvm": (("wt_010_fix_w25_llvm", "cjcj-llvm", "llvm", "wt_cjcj_llvm_009"), "llvm/lib/CodeGen/CJBarrierLowering.cpp"),
}


def canonical_repo(name: str) -> str:
    key = name.strip().lower()
    return REPO_ALIASES.get(key, key)


def as_list(val) -> list[str]:
    if val is None:
        return []
    if isinstance(val, str):
        return [val]
    if isinstance(val, dict):
        name = val.get("name") or val.get("symbol") or val.get("function")
        return [str(name)] if name else []
    if isinstance(val, list):
        out: list[str] = []
        for x in val:
            out.extend(as_list(x))
        return out
    return []


def extract_entries(data, default_scope: str) -> list[dict]:
    """Normalize flexible anchors.json schemas into a flat list of anchor dicts."""
    entries: list[dict] = []

    def add_item(item: dict, scope: str, inherited_repo: str | None = None):
        if not isinstance(item, dict):
            return
        repo = item.get("repo") or item.get("repository") or inherited_repo
        item_scope = str(
            item.get("model") or item.get("case") or item.get("name") or item.get("harness") or scope
        )
        # Nested `targets` / `sources` / `files` / `anchors` list inside a model/harness/repo object
        for nested_key in ("targets", "sources", "files", "anchors"):
            if nested_key in item and isinstance(item[nested_key], list):
                if nested_key == "anchors" and ("file" in item or "path" in item):
                    continue
                for sub in item[nested_key]:
                    if isinstance(sub, str):
                        add_item({"file": sub}, item_scope, repo)
                    elif isinstance(sub, dict):
                        add_item(sub, item_scope, repo)
                return
        # Direct `{ "rel/path.cj": ["sym1", "sym2"] }` mapping inside a model dict
        file_rel = item.get("file") or item.get("path")
        if not file_rel:
            for k, v in item.items():
                if "/" in k and isinstance(v, list):
                    add_item({"file": k, "symbols": v}, item_scope, repo)
            return
        symbols: list[str] = []
        for key in ("symbol", "symbols", "function", "functions", "anchors", "identifiers"):
            symbols.extend(as_list(item.get(key)))
        patterns = as_list(item.get("pattern")) + as_list(item.get("patterns"))
        entries.append({
            "scope": item_scope,
            "repo": canonical_repo(str(repo or "")),
            "raw_repo": str(repo or ""),
            "file": str(file_rel),
            "line": item.get("line"),
            "symbols": symbols,
            "patterns": patterns,
        })

    if isinstance(data, list):
        for item in data:
            add_item(item, default_scope)
    elif isinstance(data, dict):
        matched_container = False
        for container_key in ("anchors", "harnesses", "specs", "targets", "cases"):
            if container_key in data and isinstance(data[container_key], list):
                matched_container = True
                for item in data[container_key]:
                    add_item(item, default_scope, data.get("repo"))
        if matched_container:
            return entries
        if "models" in data and isinstance(data["models"], dict):
            for mname, mval in data["models"].items():
                if isinstance(mval, list):
                    for item in mval:
                        add_item(item, mname, data.get("repo"))
                elif isinstance(mval, dict):
                    add_item(mval, mname, data.get("repo"))
        elif "file" in data or "path" in data:
            add_item(data, default_scope)
        else:
            for k, v in data.items():
                if isinstance(v, list):
                    for item in v:
                        add_item(item, k)
                elif isinstance(v, dict):
                    if any(key in v for key in ("file", "path", "files", "targets", "sources")):
                        add_item(v, k)
                    else:
                        for sub_k, sub_v in v.items():
                            if isinstance(sub_v, list):
                                for item in sub_v:
                                    add_item(item, f"{k}/{sub_k}")
                            elif isinstance(sub_v, dict):
                                add_item(sub_v, f"{k}/{sub_k}")
    return entries


def file_baseline(root: Path, skip=()):
    """Rebuild the historical file inventories before symbol-level campaigns.

    Waves 25–28 assert which files each suite added. Later symbol suites
    intentionally overlap these files and must only enter the live scan.
    """
    for family in ("tla", "cbmc", "llvm_smt", "abi_matrix"):
        for manifest in sorted((root / family).rglob("anchors.json")):
            suite = manifest.parent.name
            if "top_l0" in suite or suite.endswith("_wave34") or suite in PAIRED_SUITES:
                continue
            if manifest.resolve() not in skip:
                yield manifest


def symbol_present(text: str, symbol: str, words: set[str] | None = None) -> bool:
    # A source file can have hundreds of anchors. Reuse the exact same
    # Unicode word boundaries as the original per-identifier regex checks.
    for part in symbol.split("."):
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", part):
            if words is None:
                if not re.search(r"\b" + re.escape(part) + r"\b", text):
                    return False
            elif part not in words:
                return False
        elif part not in text:
            return False
    return True


def primary_init_present(text: str, symbol: str, line: int) -> bool:
    """A Cangjie primary constructor is spelled Type(...), without the word init."""
    if not symbol.endswith(".init") or not isinstance(line, int) or line < 1:
        return False
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engines/symbol_coverage_engine"))
    try:
        from symbol_coverage import extract_symbols, resolve
    finally:
        sys.path.pop(0)
    rows, reason = resolve(extract_symbols(text), symbol, {line})
    return reason == "matched" and len(rows) == 1 and rows[0]["kind"] == "primary init"


def discover_siblings(anchor_parent: Path) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for repo_key, (names, probe) in SIBLING_PROBES.items():
        for name in names:
            cand = anchor_parent / name
            if (cand / probe).exists():
                found[repo_key] = cand.resolve()
                break
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify model-to-source anchors across pinned repos.")
    parser.add_argument("--rt", type=Path, help="cjcj-runtime checkout")
    parser.add_argument("--cjcj", type=Path, help="cjcj compiler checkout")
    parser.add_argument("--stdlib", type=Path, help="cjcj-std checkout (contains libs/std)")
    parser.add_argument("--stdx", type=Path, help="cjcj-stdx checkout")
    parser.add_argument("--tools", type=Path, help="cjcj-tools checkout")
    parser.add_argument("--llvm", type=Path, help="cjcj-llvm checkout")
    parser.add_argument("--no-siblings", action="store_true", help="disable sibling auto-discovery")
    parser.add_argument("--require-all", action="store_true", help="fail when a referenced repo checkout is absent")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    repos: dict[str, Path] = {}
    if not args.no_siblings:
        repos.update(discover_siblings(ROOT.parent))
        # Also probe sibling of --rt if --rt was explicitly provided
        if args.rt and args.rt.is_dir():
            for k, v in discover_siblings(args.rt.resolve().parent).items():
                repos.setdefault(k, v)

    explicit = {
        "rt": args.rt,
        "cjcj": args.cjcj,
        "stdlib": args.stdlib,
        "stdx": args.stdx,
        "tools": args.tools,
        "llvm": args.llvm,
    }
    for key, path in explicit.items():
        if path is None and (root := os.environ.get(key.upper() + "_ROOT")):
            path = Path(root)
        if path is not None:
            if not path.is_dir():
                parser.error(f"--{key}: {path} is not a directory")
            repos[key] = path.resolve()

    from stdlib_layout import witness_root
    with witness_root(repos.get("stdlib")) as stdlib:
        if stdlib is not None:
            repos["stdlib"] = stdlib
        return check(args, repos)


def check(args, repos):
    anchor_files: list[Path] = []
    for sub in SCAN_DIRS:
        sub_dir = ROOT / sub
        if sub_dir.is_dir():
            anchor_files.extend(sorted(sub_dir.rglob("anchors.json")))

    if not anchor_files:
        print(f"[FAIL] anchors: no anchors.json found under {ROOT}")
        return 1

    passed = 0
    failed = 0
    skipped = 0
    file_cache: dict[Path, str] = {}
    word_cache: dict[Path, set[str]] = {}

    for af in anchor_files:
        rel_af = af.relative_to(ROOT).as_posix()
        try:
            data = json.loads(af.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"[FAIL] {rel_af}: invalid JSON: {exc}")
            failed += 1
            continue

        entries = extract_entries(data, af.parent.name)
        if not entries:
            print(f"[FAIL] {rel_af}: no anchor entries parsed")
            failed += 1
            continue

        for entry in entries:
            repo_key = entry["repo"]
            scope = f"{rel_af}:{entry['scope']}"
            if not repo_key:
                print(f"[FAIL] {scope}: missing `repo` field for {entry['file']}")
                failed += 1
                continue
            repo_dir = repos.get(repo_key)
            if repo_dir is None:
                if args.require_all:
                    print(f"[FAIL] {scope}: repo `{entry['raw_repo']}` (--{repo_key}) not checked out")
                    failed += 1
                else:
                    print(f"[SKIP] {scope}: repo `{entry['raw_repo']}` (--{repo_key}) not provided")
                    skipped += 1
                continue

            rel = entry["file"]
            if repo_key == "stdlib" and rel.startswith("libs/std/"):
                rel = "stdlib/" + rel
            target = repo_dir / rel
            if not target.is_file():
                print(f"[FAIL] {scope}: missing file {entry['raw_repo']}/{entry['file']} (at {target})")
                failed += 1
                continue

            text = file_cache.get(target)
            if text is None:
                text = target.read_text(encoding="utf-8", errors="replace")
                file_cache[target] = text
                word_cache[target] = set(re.findall(r"\w+", text))

            missing_syms = [
                s for s in entry["symbols"]
                if not symbol_present(text, s, word_cache[target])
                and not (target.suffix == ".cj" and primary_init_present(text, s, entry["line"]))
            ]

            def pattern_present(pat: str, src: str) -> bool:
                if pat in src:
                    return True
                try:
                    return re.search(pat, src) is not None
                except re.error:
                    return False

            missing_pats = [p for p in entry["patterns"] if not pattern_present(p, text)]
            if missing_syms or missing_pats:
                parts = []
                if missing_syms:
                    parts.append(f"missing symbols {missing_syms}")
                if missing_pats:
                    parts.append(f"missing patterns {missing_pats}")
                print(f"[FAIL] {scope} ({entry['raw_repo']}/{entry['file']}): {'; '.join(parts)}")
                failed += 1
            else:
                passed += 1
                if args.verbose:
                    sym_count = len(entry["symbols"]) + len(entry["patterns"])
                    print(f"[PASS] {scope}: {entry['raw_repo']}/{entry['file']} ({sym_count} anchors verified)")

    status = "PASS" if failed == 0 else "FAIL"
    print(
        f"[{status}] source-anchors: {len(anchor_files)} manifest(s), "
        f"{passed} passed, {failed} failed, {skipped} skipped"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
