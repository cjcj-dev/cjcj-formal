#!/usr/bin/env python3
"""Formal verification & bug-hunting suite for cjcj x86-64 SysV/Win64 codegen:
  - 3-instruction inline ZGC read barrier & two-tier !cj.heap.slot provenance
  - x86-64 SysV & Win64 @C[packed], Float16, i128, byval/sret & variadic ABI
  - Carrier TLS register (R15) preservation & FOREIGN/CJ2C_ATTR stub discipline
  - EH invoke / landingpad / resume / catch type-tag & cleanup lowering

Usage:
  python3 run_compiler_codegen_x86_64_barrier.py [--cjcj DIR]
  CJCJ_ROOT=/tmp/wt_cjcj_integrated python3 run_compiler_codegen_x86_64_barrier.py

Exit 0: all proofs pass, all negative controls are caught, all anchors verify.
Non-blocking [FIND] entries report real soundness/ABI bugs discovered in source.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

DEFAULT_CJCJ_ROOT = "/tmp/wt_cjcj_integrated"


def locate_z3():
    try:
        import z3
        return z3
    except ImportError:
        pass
    candidates = [
        os.environ.get("Z3_PYTHONPATH", ""),
        str(HERE / ".deps"),
        "/tmp/cjcj_ext_tools/v/lib/python3.13/site-packages",
    ]
    # Also scan sibling formal .deps / .tools if hosted inside cjcj-formal
    if len(HERE.parents) >= 2:
        formal_root = HERE.parents[1]
        for pattern in ("*/*/.deps", "*/*/.tools"):
            candidates.extend(str(p) for p in sorted(formal_root.glob(pattern)))
    for place in candidates:
        if place and (Path(place) / "z3").is_dir():
            sys.path.insert(0, place)
            try:
                import z3
                return z3
            except ImportError:
                sys.path.remove(place)
    return None


class Report:
    def __init__(self) -> None:
        self.proofs = 0
        self.controls = 0
        self.skips = 0
        self.anchors_checked = 0
        self.fails: list[str] = []
        self.finds: list[tuple[str, str]] = []

    def proof(self, name: str, ok: bool, detail: str = "") -> None:
        self.proofs += 1
        suffix = f" -- {detail}" if detail else ""
        print(f"  [{'PASS' if ok else 'FAIL'}] proof   {name}{suffix}")
        if not ok:
            self.fails.append(f"proof:{name}")

    def control(self, name: str, caught: bool, detail: str = "") -> None:
        self.controls += 1
        tag = "caught" if caught else "NOT caught"
        suffix = f" ({detail[:100]})" if detail else ""
        print(f"  [{'PASS' if caught else 'FAIL'}] control {tag}: {name}{suffix}")
        if not caught:
            self.fails.append(f"control:{name}")

    def skip(self, reason: str) -> None:
        self.skips += 1
        print(f"  [SKIP] {reason}")

    def find(self, where: str, text: str) -> None:
        self.finds.append((where, text))
        print(f"  [FIND] {where}\n         {text}")


def check_anchors(rep: Report, cjcj_root: Path) -> None:
    anchors_path = HERE / "anchors.json"
    data = json.loads(anchors_path.read_text(encoding="utf-8"))
    entries = data.get("anchors", [])
    missing: list[str] = []
    sym_count = 0
    for entry in entries:
        rel = entry["file"]
        full = cjcj_root / rel
        if not full.is_file():
            missing.append(f"missing file: {rel}")
            continue
        text = full.read_text(encoding="utf-8", errors="replace")
        for sym in entry.get("symbols", []):
            sym_count += 1
            if sym not in text:
                missing.append(f"{rel}: missing symbol `{sym}`")
    rep.anchors_checked = sym_count
    rep.proof(
        f"Source_anchors_{len(entries)}_files_{sym_count}_symbols",
        not missing,
        f"verified against {cjcj_root}" if not missing else "; ".join(missing[:3]),
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="cjcj x86-64 SysV/Win64 & ZGC read barrier formal verifier")
    ap.add_argument("--cjcj", default=os.environ.get("CJCJ_ROOT", DEFAULT_CJCJ_ROOT),
                    help="Path to cjcj repository root (default: $CJCJ_ROOT or /tmp/wt_cjcj_integrated)")
    args = ap.parse_args()
    cjcj_root = Path(args.cjcj).resolve()

    t0 = time.monotonic()
    rep = Report()

    print(f"=== cjcj x86-64 SysV/Win64 + ZGC Read Barrier + TLS + EH Verification ===")
    print(f"CJCJ_ROOT={cjcj_root}")

    print("\n[1/4] Verifying anchors.json against cjcj source...")
    check_anchors(rep, cjcj_root)

    z3 = locate_z3()
    if z3 is None:
        rep.skip("z3-solver not available; skipping Z3 SMT proofs (set Z3_PYTHONPATH or install z3-solver)")
    else:
        print(f"\n[2/4] Running Z3 SMT proofs (Z3 {z3.get_version_string()}, timeout=15000ms): Barrier / TLS / EH...")
        import smt_barrier_tls_eh
        smt_barrier_tls_eh.run(rep, z3)

        print(f"\n[3/4] Running Z3 SMT proofs (Z3 {z3.get_version_string()}, timeout=15000ms): x86-64 SysV & Win64 ABI...")
        import smt_x86_64_abi
        smt_x86_64_abi.run(rep, z3)

    print("\n[4/4] Running live Clang / llc / opt ABI oracle...")
    import clang_oracle
    clang_oracle.run(rep)

    dt = time.monotonic() - t0
    print(
        f"\nSUMMARY: proofs={rep.proofs} controls={rep.controls} anchors={rep.anchors_checked} "
        f"finds={len(rep.finds)} skips={rep.skips} fails={len(rep.fails)} time={dt:.2f}s"
    )
    if rep.fails:
        print("FAILURES:", ", ".join(rep.fails))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
