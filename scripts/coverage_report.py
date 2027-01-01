#!/usr/bin/env python3
"""Compute auditable Formal Verification Coverage across cjcj-dev repositories.

Measures three orthogonal, machine-verifiable coverage metrics directly from
the checked-out source trees and formal verification manifests (`**/anchors.json`,
`tla/`, `cbmc/`, `llvm_smt/`, `vcgen/`, `abi_matrix/`):

  1. Core Package / Subsystem Coverage (% of core packages covered by at least
     one verified formal model, CBMC harness, SMT proof, or ABI/static guard).
  2. Source File Coverage (% of non-test production source files directly
     anchored by formal specs/harnesses/proofs).
  3. Anchored Critical Symbol Coverage (count of verified symbols/functions
     anchored across models + total TLA+ specs, CBMC harnesses, SMT proofs).

Usage:
  python3 scripts/coverage_report.py \
    --rt /path/to/cjcj-runtime \
    --cjcj /path/to/cjcj \
    --stdlib /path/to/cjcj-std \
    --stdx /path/to/cjcj-stdx \
    --tools /path/to/cjcj-tools \
    --llvm /path/to/cjcj-llvm \
    [--markdown /path/to/out.md] [--json /path/to/out.json] \
    [--min-rt-pkg-pct 0] [--min-compiler-pkg-pct 0]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_source_anchors as csa  # noqa: E402

# Core packages of cjcj-runtime (all 14 runtime packages)
RUNTIME_CORE_PACKAGES = [
    "rt_asm",
    "rt_sys",
    "rt_mem",
    "rt_obj",
    "rt_diag",
    "rt_zgc",
    "rt_zgc_cycle",
    "rt_loader",
    "rt_sched",
    "rt_eh",
    "rt_sync",
    "rt_net",
    "rt_api",
    "rt_wasm",
]

# Core pipeline packages of the cjcj compiler (excluding test/browser/CLI glue)
COMPILER_CORE_PACKAGES = [
    "lex",
    "parse",
    "ast",
    "conditional_compilation",
    "macro",
    "modules",
    "flatbuffers",
    "sema",
    "chir",
    "codegen",
    "mangle",
    "wasmemit",
    "lltext",
    "incremental_compilation",
    "driver",
    "frontend",
    "plugin",
]

# Packages in cjcj-runtime covered by structural/ABI static guards in
# abi_matrix/check_abi_6repos.py & cjcj-runtime/tests/soundness/
STATIC_GUARD_PACKAGES = {
    "rt": {
        "rt_asm": ["abi_guard:n2cStackPinGuard(5-arch)", "abi_guard:freestandingGlobalsGuard"],
        "rt_sys": ["abi_guard:freestandingGlobalsGuard"],
        "rt_diag": ["abi_guard:freestandingGlobalsGuard"],
        "rt_obj": ["abi_guard:TypeInfoLayout(64/32)"],
        "rt_zgc": ["abi_guard:ZgcConstants"],
        "rt_loader": ["abi_guard:TypeInfoLayout(64/32)", "abi_guard:genericInstancePredicate"],
        "rt_wasm": ["abi_guard:wasmStructRmw", "abi_guard:TypeInfoLayout(wasm32)"],
    },
    "cjcj": {
        "codegen": [
            "abi_guard:TypeInfoLayout",
            "abi_guard:CreateZExt(ti.align)",
            "abi_guard:PrespecializedGlobalAttrs",
        ],
    },
}


def is_prod_source(path: Path) -> bool:
    if path.suffix not in (".cj", ".c", ".cpp", ".h", ".hpp"):
        return False
    name = path.name
    parts = set(path.parts)
    if name.endswith("_test.cj") or name.endswith("_test.c") or name.startswith("test_"):
        return False
    if "tests" in parts or "test" in parts or "unittest" in parts or "testdata" in parts or "target" in parts:
        return False
    return True


def classify_suite(anchor_file: Path) -> str:
    rel = anchor_file.relative_to(ROOT).as_posix()
    if rel.startswith("tla/"):
        return "TLA+"
    if rel.startswith("cbmc/"):
        return "CBMC"
    if rel.startswith("llvm_smt/"):
        return "SMT"
    if rel.startswith("vcgen/"):
        return "VCGen"
    if rel.startswith("abi_matrix/"):
        return "ABI"
    return "OTHER"


def collect_anchors() -> list[dict]:
    records: list[dict] = []
    for sub in csa.SCAN_DIRS:
        sub_dir = ROOT / sub
        if not sub_dir.is_dir():
            continue
        for af in sorted(sub_dir.rglob("anchors.json")):
            try:
                data = json.loads(af.read_text(encoding="utf-8"))
            except Exception:
                continue
            suite_kind = classify_suite(af)
            suite_path = af.parent.relative_to(ROOT).as_posix()
            for entry in csa.extract_entries(data, af.parent.name):
                records.append({
                    **entry,
                    "kind": suite_kind,
                    "suite_dir": suite_path,
                    "manifest": af.relative_to(ROOT).as_posix(),
                })
    return records


def count_artifacts() -> dict[str, int]:
    tla_specs = [
        p for p in (ROOT / "tla").rglob("*.tla")
        if p.with_suffix(".cfg").is_file()
    ] if (ROOT / "tla").is_dir() else []
    cbmc_harnesses = list((ROOT / "cbmc").rglob("harness_*.c")) if (ROOT / "cbmc").is_dir() else []
    smt_ll = list((ROOT / "llvm_smt").rglob("*.ll")) if (ROOT / "llvm_smt").is_dir() else []
    bfs_runners = (
        list((ROOT / "tla").rglob("bfs_*.py")) + list((ROOT / "tla").rglob("verify_formal.py"))
        if (ROOT / "tla").is_dir()
        else []
    )
    return {
        "tla_specs": len(tla_specs),
        "bfs_runners": len(bfs_runners),
        "cbmc_harnesses": len(cbmc_harnesses),
        "smt_ir_cases": len(smt_ll),
    }


def extract_package(repo_key: str, rel_file: str) -> str:
    parts = Path(rel_file).parts
    if repo_key in ("rt", "cjcj", "tools") and len(parts) >= 2 and parts[0] == "packages":
        return parts[1]
    if repo_key == "stdlib":
        parts = Path(rel_file.removeprefix("stdlib/")).parts
        if len(parts) >= 3 and parts[:2] == ("libs", "std"):
            return f"std.{parts[2]}"
    if repo_key == "stdx" and len(parts) >= 4 and parts[0] == "src" and parts[1] == "stdx":
        return f"stdx.{parts[2]}.{parts[3]}"
    if repo_key == "llvm" and len(parts) >= 3:
        return "/".join(parts[:3])
    return parts[0] if parts else "root"


def analyze_repo_packages(
    repo_key: str,
    repo_dir: Path | None,
    core_packages: list[str],
    anchors: list[dict],
) -> dict:
    pkg_models: dict[str, set[str]] = defaultdict(set)
    pkg_kinds: dict[str, set[str]] = defaultdict(set)
    pkg_anchored_files: dict[str, set[str]] = defaultdict(set)
    pkg_anchored_syms: dict[str, set[str]] = defaultdict(set)

    for pkg, guards in STATIC_GUARD_PACKAGES.get(repo_key, {}).items():
        for g in guards:
            pkg_models[pkg].add(g)
            pkg_kinds[pkg].add("ABI")

    for rec in anchors:
        if rec["repo"] != repo_key:
            continue
        rel = rec["file"]
        pkg = extract_package(repo_key, rel)
        pkg_models[pkg].add(f"{rec['kind']}:{rec['scope']}")
        pkg_kinds[pkg].add(rec["kind"])
        pkg_anchored_files[pkg].add(rel)
        for s in rec["symbols"]:
            pkg_anchored_syms[pkg].add(s)

    rows = []
    total_files = 0
    covered_files = 0
    covered_pkgs = 0
    formal_model_pkgs = 0

    for pkg in core_packages:
        prod_files: list[str] = []
        if repo_dir is not None and (repo_dir / "packages" / pkg).is_dir():
            for f in sorted((repo_dir / "packages" / pkg).rglob("*")):
                if f.is_file() and is_prod_source(f):
                    prod_files.append(f.relative_to(repo_dir).as_posix())
        afiles = pkg_anchored_files.get(pkg, set())
        # Count anchored files that actually exist in prod_files (or all anchored files if repo absent)
        matched_files = len(afiles & set(prod_files)) if prod_files else len(afiles)
        total_files += len(prod_files)
        covered_files += matched_files

        kinds = sorted(pkg_kinds.get(pkg, set()))
        has_any = len(kinds) > 0
        has_formal = any(k in ("TLA+", "CBMC", "SMT", "VCGen") for k in kinds)
        if has_any:
            covered_pkgs += 1
        if has_formal:
            formal_model_pkgs += 1

        rows.append({
            "package": pkg,
            "covered": has_any,
            "formal_model": has_formal,
            "kinds": kinds,
            "models": sorted(pkg_models.get(pkg, set())),
            "prod_files": len(prod_files),
            "anchored_files": matched_files,
            "anchored_symbols": len(pkg_anchored_syms.get(pkg, set())),
        })

    n_pkgs = len(core_packages)
    return {
        "repo": repo_key,
        "core_packages_total": n_pkgs,
        "core_packages_covered": covered_pkgs,
        "core_packages_formal_model": formal_model_pkgs,
        "package_coverage_pct": round(100.0 * covered_pkgs / n_pkgs, 1) if n_pkgs else 0.0,
        "formal_model_package_pct": round(100.0 * formal_model_pkgs / n_pkgs, 1) if n_pkgs else 0.0,
        "prod_files_total": total_files,
        "anchored_files_total": covered_files,
        "file_coverage_pct": round(100.0 * covered_files / total_files, 1) if total_files else 0.0,
        "anchored_symbols_total": sum(r["anchored_symbols"] for r in rows),
        "packages": rows,
    }


def render_markdown(summary: dict) -> str:
    art = summary["artifacts"]
    lines = [
        "# cjcj-formal 形式化验证覆盖率报告",
        "",
        "## 总体规模",
        f"- **TLA+ 并发规约**：`{art['tla_specs']}` 个（配 `{art['bfs_runners']}` 个穷举 BFS 验证器）",
        f"- **CBMC 源码直连桩**：`{art['cbmc_harnesses']}` 个",
        f"- **LLVM IR / SMT 位向量证明**：`{art['smt_ir_cases']}` 个",
        f"- **跨仓源码锚点总数**：`{summary['total_anchor_entries']}` 条（覆盖 `{summary['total_anchor_symbols']}` 个关键符号）",
        "",
    ]

    for title, key in (
        ("`cjcj-runtime` 核心包覆盖（14 个包）", "runtime"),
        ("`cjcj` 编译器核心包覆盖（17 个核心包）", "compiler"),
    ):
        sec = summary[key]
        lines.append(f"## {title}")
        lines.append(
            f"- **包级综合覆盖率（含形式化模型 + ABI/结构守卫）**："
            f"`{sec['core_packages_covered']}/{sec['core_packages_total']}` "
            f"(**{sec['package_coverage_pct']}%**)"
        )
        lines.append(
            f"- **包级深度形式化覆盖率（TLA+ / CBMC / SMT / VCGen）**："
            f"`{sec['core_packages_formal_model']}/{sec['core_packages_total']}` "
            f"(**{sec['formal_model_package_pct']}%**)"
        )
        lines.append(
            f"- **生产源文件直接锚定覆盖率**："
            f"`{sec['anchored_files_total']}/{sec['prod_files_total']}` "
            f"(**{sec['file_coverage_pct']}%**)，锚定关键符号 `{sec['anchored_symbols_total']}` 个"
        )
        lines.append("")
        lines.append("| 包 | 状态 | 验证方式 | 锚定文件 / 总文件 | 锚定符号数 | 关联模型 / 守卫 |")
        lines.append("|---|---|---|---:|---:|---|")
        for r in sec["packages"]:
            st = "COVERED" if r["formal_model"] else ("GUARD" if r["covered"] else "GAP")
            kinds = ", ".join(r["kinds"]) if r["kinds"] else "-"
            models = ", ".join(r["models"][:4]) + (" ..." if len(r["models"]) > 4 else "")
            if not models:
                models = "-"
            lines.append(
                f"| `{r['package']}` | {st} | {kinds} | "
                f"{r['anchored_files']}/{r['prod_files']} | {r['anchored_symbols']} | {models} |"
            )
        lines.append("")

    # Other repos summary
    lines.append("## 其余生态仓库锚点覆盖")
    lines.append("| 仓库 | 锚定文件数 | 锚定符号数 | 覆盖模型 |")
    lines.append("|---|---:|---:|---|")
    for rk, info in summary["other_repos"].items():
        models = ", ".join(info["models"][:6]) + (" ..." if len(info["models"]) > 6 else "")
        lines.append(f"| `{rk}` | {info['files']} | {info['symbols']} | {models or '-'} |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Compute formal verification coverage report.")
    parser.add_argument("--rt", type=Path)
    parser.add_argument("--cjcj", type=Path)
    parser.add_argument("--stdlib", type=Path)
    parser.add_argument("--stdx", type=Path)
    parser.add_argument("--tools", type=Path)
    parser.add_argument("--llvm", type=Path)
    parser.add_argument("--markdown", type=Path, help="Write Markdown report to path")
    parser.add_argument("--json", type=Path, help="Write JSON report to path")
    parser.add_argument("--min-rt-pkg-pct", type=float, default=0.0)
    parser.add_argument("--min-compiler-pkg-pct", type=float, default=0.0)
    args = parser.parse_args()

    repos = csa.discover_siblings(ROOT.parent)
    for key in ("rt", "cjcj", "stdlib", "stdx", "tools", "llvm"):
        val = getattr(args, key)
        if val is not None and val.is_dir():
            repos[key] = val.resolve()

    anchors = collect_anchors()
    rt_sec = analyze_repo_packages("rt", repos.get("rt"), RUNTIME_CORE_PACKAGES, anchors)
    comp_sec = analyze_repo_packages("cjcj", repos.get("cjcj"), COMPILER_CORE_PACKAGES, anchors)

    other_repos = {}
    for rk in ("stdlib", "stdx", "tools", "llvm"):
        recs = [a for a in anchors if a["repo"] == rk]
        files = {a["file"] for a in recs}
        syms = {s for a in recs for s in a["symbols"]}
        models = sorted({f"{a['kind']}:{a['scope']}" for a in recs})
        other_repos[rk] = {"files": len(files), "symbols": len(syms), "models": models}

    summary = {
        "artifacts": count_artifacts(),
        "total_anchor_entries": len(anchors),
        "total_anchor_symbols": sum(len(a["symbols"]) for a in anchors),
        "runtime": rt_sec,
        "compiler": comp_sec,
        "other_repos": other_repos,
    }

    md = render_markdown(summary)
    print(md)

    if args.markdown:
        args.markdown.write_text(md, encoding="utf-8")
    if args.json:
        args.json.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    ok = True
    if rt_sec["package_coverage_pct"] < args.min_rt_pkg_pct:
        print(
            f"[FAIL] runtime package coverage {rt_sec['package_coverage_pct']}% < {args.min_rt_pkg_pct}%",
            file=sys.stderr,
        )
        ok = False
    if comp_sec["package_coverage_pct"] < args.min_compiler_pkg_pct:
        print(
            f"[FAIL] compiler package coverage {comp_sec['package_coverage_pct']}% < {args.min_compiler_pkg_pct}%",
            file=sys.stderr,
        )
        ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
