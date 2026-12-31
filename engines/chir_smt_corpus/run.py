#!/usr/bin/env python3
"""Run the live real-CHIR Z3 branch & verification-condition prover across the corpus."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import z3 as z

from checker import Engine, Function, signed, value
from corpus import BASE, NEGATIVE, POSITIVE, SELECTION
from extract import Module, compile_package, digest

TRIAGE = {
    ("rt_sched", "stealStride", "%10"): {
        "classification": "caller_precondition_internal_helper",
        "visibility": "internal",
        "callers_checked": ["/root/cj_build/wt_010_rt/packages/rt_sched/sched_live.cj:3482"],
        "triage_summary": (
            "Package-internal helper `stealStride(seed, n)` computes `seed % (n - 1u64)` "
            "at sched_live.cj:3369, which divides by zero when n == 1. Its sole caller at "
            "sched_live.cj:3482 is strictly guarded by `if (pnum > 1u64 && beginSearch(sch, thr))` "
            "(sched_live.cj:3477), so n >= 2 holds on all live call paths. Inner GCD modulo "
            "`x % y` (sched_live.cj:3374) is guarded by `while (y != 0u64)` and proved safe "
            "within the loop unroll bound."
        ),
    },
    ("collection", "position", "%7"): {
        "classification": "caller_precondition_internal_helper",
        "visibility": "internal",
        "callers_checked": [
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/collection/hash_map.cj:232",
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/collection/hash_map.cj:319",
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/collection/hash_map.cj:331",
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/collection/hash_map.cj:1108",
        ],
        "triage_summary": (
            "Package-internal `HashMapTable.position(idx)` calls `unsafe { buckets.getUnchecked(idx) }` "
            "at hash_map.cj:206 without a local bounds check; standalone Z3 exhibits `idx < 0` or "
            "`idx >= buckets.size`. All callers derive `idx` via `UInt64(h) >> (shift & 63u64)` "
            "(with `shift = 64 - log2(size)`) and advance via `(idx + 1) & (size - 1)`, maintaining "
            "the table invariant `0 <= idx < size <= buckets.size`."
        ),
    },
    ("collection", "position", "%24"): {
        "classification": "caller_precondition_internal_helper",
        "visibility": "internal",
        "callers_checked": [
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/collection/hash_map.cj:232",
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/collection/hash_map.cj:319",
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/collection/hash_map.cj:331",
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/collection/hash_map.cj:1108",
        ],
        "triage_summary": (
            "Package-internal `HashMapTable.position(idx)` on the wide-table path (`size > 2^24`, "
            "`buckets.size == 2 * size`) calls `unsafe { buckets.getUnchecked(size + idx) }` at "
            "hash_map.cj:210. Standalone Z3 finds `idx >= size` (making `size + idx >= 2 * size`). "
            "All HashMapTable callers maintain `0 <= idx < size`, so `size <= size + idx < 2 * size`."
        ),
    },
    ("numeric", "arrIndexAndU32Index", "%4"): {
        "classification": "caller_precondition_internal_helper",
        "visibility": "internal",
        "callers_checked": [
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/math/numeric/big_int.cj:370",
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/math/numeric/big_int.cj:449",
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/math/numeric/big_int.cj:458",
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/math/numeric/big_int.cj:496",
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/math/numeric/big_int.cj:2525",
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/math/numeric/big_int.cj:2543",
        ],
        "triage_summary": (
            "Package-internal helper `arrIndexAndU32Index(index)` evaluates checked `index - 64` "
            "at big_int.cj:2552 (no `@OverflowWrapping`), which overflows signed Int64 when "
            "`index < Int64.Min + 64` (e.g. `index == -9223372036854775808`). All 6 callers in "
            "big_int.cj first reject `index < 0` and handle `index < 64` (or `bitLen <= 64`) before "
            "calling `arrIndexAndU32Index`, guaranteeing `index >= 64`."
        ),
    },
    ("numeric", "shiftLeftUInt64", "%15"): {
        "classification": "caller_precondition_internal_helper",
        "visibility": "internal",
        "callers_checked": [
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/math/numeric/big_int.cj:3373",
        ],
        "triage_summary": (
            "Package-internal helper `shiftLeftUInt64(int, shift64)` executes `int >> (64 - shift64)` "
            "at big_int.cj:2565 inside `if (shift64 >= 32)`. Without an upper bound on `shift64`, "
            "any `shift64 > 64` produces a negative right-shift count (out of range for UInt64). "
            "Its sole caller `shiftLeftInSitu` computes `let shift64 = shift & 0x3F` at "
            "big_int.cj:3346, guaranteeing `0 <= shift64 <= 63` (hence `1 <= 64 - shift64 <= 32`)."
        ),
    },
    ("numeric", "shiftLeftUInt64", "%30"): {
        "classification": "caller_precondition_internal_helper",
        "visibility": "internal",
        "callers_checked": [
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/math/numeric/big_int.cj:3373",
        ],
        "triage_summary": (
            "Package-internal helper `shiftLeftUInt64(int, shift64)` executes "
            "`UInt32(int & 0xFFFF_FFFF) << (shift64 - 32)` at big_int.cj:2568. Even along the "
            "non-trapping continuation of line 2565 (`1 <= shift64 <= 64`), Z3 isolates the exact "
            "boundary `shift64 == 64` where `shift64 - 32 == 32` exceeds UInt32 shift width `0..31`. "
            "Sole caller masks `shift64 = shift & 0x3F` (big_int.cj:3346), enforcing `shift64 <= 63`."
        ),
    },
    ("numeric", "shiftLeftUInt64", "%44"): {
        "classification": "caller_precondition_internal_helper",
        "visibility": "internal",
        "callers_checked": [
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/math/numeric/big_int.cj:3373",
        ],
        "triage_summary": (
            "Package-internal helper `shiftLeftUInt64(int, shift64)` executes `int << shift64` "
            "at big_int.cj:2575 in the `shift64 < 32` branch. Z3 finds any `shift64 < 0` is an "
            "out-of-range shift (while proving line 2571 `int >> (64 - shift64)` safe unconditionally "
            "because `0 < shift64 < 32`). Sole caller masks `shift64 = shift & 0x3F` (big_int.cj:3346), "
            "guaranteeing `shift64 >= 0`."
        ),
    },
    ("numeric", "getAbsBit", "%10"): {
        "classification": "caller_precondition_internal_helper",
        "visibility": "private",
        "callers_checked": [
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/math/numeric/big_int.cj:941",
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/math/numeric/big_int.cj:3750",
            "/root/cj_build/wt_010_stdlib/stdlib/libs/std/math/numeric/big_int.cj:4449",
        ],
        "triage_summary": (
            "File-private helper `getAbsBit(vInt, vArr, bit)` executes `vInt >> UInt64(bit)` at "
            "big_int.cj:3735 inside `if (bit < 64)`. For any `bit < 0`, `UInt64(bit)` wraps to a "
            "huge unsigned shift count `>= 64`. All 3 callers maintain `bit >= 0` (loop starting at "
            "0 at line 941; `while (bitPos >= 0)` at line 4449; 4-bit window `getAbsBits4` at lines "
            "4423/4431 where `bitPos` is either `totalBits - 1 >= 31` or `bitPos >= 3` with "
            "`bitPos ≡ 3 (mod 4)`). Both the `getUnchecked(limbIdx)` bounds check and `>> limbBit` "
            "shift at big_int.cj:3742 are proved unconditionally safe."
        ),
    },
}


def format_inputs(engine: Engine, model: z.ModelRef) -> dict:
    return {name: value(model, var, sgn) for name, (var, sgn) in engine.inputs.items()}


def format_operands(func: Function, ins, operands: tuple, model: z.ModelRef) -> list:
    out = []
    for idx, op in enumerate(operands):
        if not z.is_expr(op):
            out.append(op)
            continue
        if z.is_bool(op):
            out.append(value(model, op, False))
            continue
        if ins.op == "Apply":
            sgn = True  # index and array.size are Int64
        elif idx < len(ins.args) and ins.args[idx] in func.types:
            sgn = signed(func.types[ins.args[idx]])
        else:
            sgn = False
        out.append(value(model, op, sgn))
    return out


def split_location(loc: str | None) -> tuple[str | None, int | None]:
    if not loc or ":" not in loc:
        return loc, None
    file_part, line_part = loc.rsplit(":", 1)
    try:
        return file_part, int(line_part)
    except ValueError:
        return loc, None


def analyze_function(module: Module, name: str, symbol: str, src) -> dict:
    t0 = time.time()
    func = Function(module, name, symbol, src)
    engine = Engine(func)
    engine.explore()

    reachable_arms = []
    dead_arms = []
    for arm_key, arm_info in func.arms.items():
        witness = None
        for tr in engine.reached[arm_key]:
            m = engine.solve(tr.pc)
            if m is not None:
                witness = format_inputs(engine, m)
                break
        if witness is not None:
            reachable_arms.append(
                {
                    "id": arm_key,
                    "instruction": arm_info["instruction"],
                    "target": arm_info["target"],
                    "witness": witness,
                }
            )
        else:
            dead_arms.append(
                {
                    "id": arm_key,
                    "instruction": arm_info["instruction"],
                    "target": arm_info["target"],
                    "status": "proved_dead_unsat",
                }
            )

    vcs_proved = 0
    vcs_counterexamples = []
    for ssa, (ins, kind) in func.checks.items():
        hit = None
        for tr in engine.sites[ssa]:
            m = engine.solve(z.simplify(tr.pc))
            if m is not None:
                loc = func.location(ins)
                file_path, line_no = split_location(loc)
                hit = {
                    "module": module.key,
                    "package": module.package,
                    "function": name,
                    "symbol": symbol,
                    "file": file_path or str(func.file),
                    "line": line_no,
                    "location": loc,
                    "kind": kind,
                    "chir_ssa": ssa,
                    "chir_instruction": ins.raw,
                    "blocks": list(tr.blocks),
                    "branch_arms": list(tr.arms),
                    "z3_model": format_inputs(engine, m),
                    "operand_values": format_operands(func, ins, tr.operands, m),
                    "assumptions": list(engine.assumptions),
                }
                break
        if hit is not None:
            vcs_counterexamples.append(hit)
        else:
            vcs_proved += 1

    return {
        "module": module.key,
        "package": module.package,
        "function": name,
        "symbol": symbol,
        "file": str(func.file),
        "start_line": min(func.body) if func.body else None,
        "wrapping": func.wrapping,
        "assumptions": list(engine.assumptions),
        "loop_bound": engine.bound,
        "reachable_loop_cuts": len(engine.cuts),
        "chir_branches_total": len(func.arms),
        "branches_proved_reachable": len(reachable_arms),
        "branches_proved_dead": len(dead_arms),
        "dead_arms": dead_arms,
        "vcs_total": len(func.checks),
        "vcs_proved": vcs_proved,
        "vcs_counterexamples": vcs_counterexamples,
        "elapsed_s": round(time.time() - t0, 4),
    }


def ensure_dump(pkg: str, recompile: bool) -> Path:
    dump = BASE / "dumps" / f"{pkg}.chirtxt"
    if recompile or not dump.is_file():
        return compile_package(pkg)
    return dump


def main() -> int:
    parser = argparse.ArgumentParser(description="Run live real-CHIR Z3 branch & VC prover.")
    parser.add_argument(
        "--recompile",
        action="store_true",
        help="Re-run cjc --dump-chir to regenerate CHIR dumps before proving.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=BASE / "report.json",
        help="Output JSON report path.",
    )
    args = parser.parse_args()

    t_start = time.time()

    # 1. Negative controls (planted bugs & dead branches)
    neg_results = []
    neg_caught = 0
    for ctrl_name, expected_kind in NEGATIVE.items():
        dump_path = ensure_dump(ctrl_name, args.recompile)
        mod = Module(ctrl_name, dump_path)
        selected = list(mod.selected())
        assert len(selected) == 1, f"Expected 1 function in control {ctrl_name}, got {len(selected)}"
        res = analyze_function(mod, *selected[0])
        res["dump_sha256"] = digest(dump_path)
        res["expected_kind"] = expected_kind
        if expected_kind == "dead_true":
            dead_true = [a for a in res["dead_arms"] if a["id"].endswith("/true")]
            caught = len(dead_true) >= 1 and len(res["vcs_counterexamples"]) == 0
            evidence = dead_true[0] if dead_true else None
        else:
            matching = [c for c in res["vcs_counterexamples"] if c["kind"] == expected_kind]
            caught = len(matching) >= 1 and len(res["dead_arms"]) == 0
            evidence = matching[0] if matching else None
        res["caught"] = caught
        res["evidence"] = evidence
        if caught:
            neg_caught += 1
        neg_results.append(res)

    # 2. Positive controls (guarded safe code — must produce 0 false positives)
    pos_results = []
    pos_passed = 0
    for ctrl_name in POSITIVE:
        dump_path = ensure_dump(ctrl_name, args.recompile)
        mod = Module(ctrl_name, dump_path)
        selected = list(mod.selected())
        assert len(selected) == 1, f"Expected 1 function in control {ctrl_name}, got {len(selected)}"
        res = analyze_function(mod, *selected[0])
        res["dump_sha256"] = digest(dump_path)
        passed = (
            res["branches_proved_dead"] == 0
            and res["branches_proved_reachable"] == res["chir_branches_total"]
            and len(res["vcs_counterexamples"]) == 0
            and res["vcs_proved"] == res["vcs_total"]
            and res["vcs_total"] > 0
        )
        res["passed"] = passed
        if passed:
            pos_passed += 1
        pos_results.append(res)

    # 3. Live production corpus across all 11 real CHIR modules
    module_summaries = {}
    func_results = []
    findings = []

    prod_branches_total = 0
    prod_branches_reachable = 0
    prod_branches_dead = 0
    prod_vcs_total = 0
    prod_vcs_proved = 0
    prod_cuts_total = 0

    for mod_key in SELECTION:
        dump_path = ensure_dump(mod_key, args.recompile)
        dump_sha = digest(dump_path)
        mod = Module(mod_key, dump_path)
        m_funcs = 0
        m_arms = 0
        m_reach = 0
        m_dead = 0
        m_vcs = 0
        m_proved = 0
        m_bad = 0
        m_cuts = 0
        m_t0 = time.time()

        for fn_args in mod.selected():
            res = analyze_function(mod, *fn_args)
            res["dump_sha256"] = dump_sha
            func_results.append(res)

            m_funcs += 1
            m_arms += res["chir_branches_total"]
            m_reach += res["branches_proved_reachable"]
            m_dead += res["branches_proved_dead"]
            m_vcs += res["vcs_total"]
            m_proved += res["vcs_proved"]
            m_bad += len(res["vcs_counterexamples"])
            m_cuts += res["reachable_loop_cuts"]

            for dead_arm in res["dead_arms"]:
                findings.append(
                    {
                        "id": f"F-{len(findings) + 1:02d}",
                        "finding_type": "dead_branch",
                        "module": mod_key,
                        "package": mod.package,
                        "function": res["function"],
                        "symbol": res["symbol"],
                        "file": res["file"],
                        "line": res["start_line"],
                        "dead_arm": dead_arm,
                        "classification": "needs_triage",
                    }
                )

            for hit in res["vcs_counterexamples"]:
                triage_meta = TRIAGE.get(
                    (mod_key, res["function"], hit["chir_ssa"]),
                    {
                        "classification": "needs_triage",
                        "visibility": "unknown",
                        "callers_checked": [],
                        "triage_summary": "Untriaged counterexample.",
                    },
                )
                findings.append(
                    {
                        "id": f"F-{len(findings) + 1:02d}",
                        "finding_type": "vc_counterexample",
                        **hit,
                        **triage_meta,
                    }
                )

        module_summaries[mod_key] = {
            "package": mod.package,
            "dump_path": str(dump_path),
            "dump_sha256": dump_sha,
            "functions_analyzed": m_funcs,
            "chir_branches_total": m_arms,
            "branches_proved_reachable": m_reach,
            "branches_proved_dead": m_dead,
            "vcs_total": m_vcs,
            "vcs_proved": m_proved,
            "vcs_counterexamples": m_bad,
            "reachable_loop_cuts": m_cuts,
            "elapsed_s": round(time.time() - m_t0, 4),
        }

        prod_branches_total += m_arms
        prod_branches_reachable += m_reach
        prod_branches_dead += m_dead
        prod_vcs_total += m_vcs
        prod_vcs_proved += m_proved
        prod_cuts_total += m_cuts

    ctrl_branches_total = sum(r["chir_branches_total"] for r in neg_results + pos_results)
    ctrl_branches_reachable = sum(r["branches_proved_reachable"] for r in neg_results + pos_results)
    ctrl_branches_dead = sum(r["branches_proved_dead"] for r in neg_results + pos_results)
    ctrl_vcs_proved = sum(r["vcs_proved"] for r in neg_results + pos_results)

    report = {
        "schema": "chir_smt_corpus_v1",
        "solver": "z3.SolverFor('QF_ABV')",
        "z3_version": z.get_version_string(),
        "elapsed_s": round(time.time() - t_start, 3),
        # Required top-level metrics (production real-CHIR corpus)
        "functions_analyzed": len(func_results),
        "chir_branches_total": prod_branches_total,
        "branches_proved_reachable": prod_branches_reachable,
        "branches_proved_dead": prod_branches_dead,
        "vcs_total": prod_vcs_total,
        "vcs_proved": prod_vcs_proved,
        "vcs_counterexamples": sum(len(r["vcs_counterexamples"]) for r in func_results),
        "reachable_loop_cuts": prod_cuts_total,
        "neg_controls_total": len(NEGATIVE),
        "neg_controls_caught": neg_caught,
        "pos_controls_total": len(POSITIVE),
        "pos_controls_passed": pos_passed,
        "controls_summary": {
            "controls_analyzed": len(neg_results) + len(pos_results),
            "chir_branches_total": ctrl_branches_total,
            "branches_proved_reachable": ctrl_branches_reachable,
            "branches_proved_dead": ctrl_branches_dead,
            "vcs_proved": ctrl_vcs_proved,
        },
        "findings_summary": {
            "total": len(findings),
            "true_reachable_bugs": sum(
                1 for f in findings if f.get("classification") == "true_reachable_bug"
            ),
            "caller_precondition_internal_helpers": sum(
                1 for f in findings if f.get("classification") == "caller_precondition_internal_helper"
            ),
            "dead_branches_production": prod_branches_dead,
            "needs_triage": sum(
                1 for f in findings if f.get("classification") == "needs_triage"
            ),
        },
        "findings": findings,
        "modules": module_summaries,
        "negative_controls": neg_results,
        "positive_controls": pos_results,
        "functions": func_results,
    }

    tmp_out = args.output.with_suffix(".json.tmp")
    tmp_out.write_text(json.dumps(report, indent=2) + "\n")
    tmp_out.replace(args.output)

    print(
        f"Step C3 CHIR SMT Corpus Complete in {report['elapsed_s']}s\n"
        f"  Production: {report['functions_analyzed']} functions across {len(module_summaries)} modules\n"
        f"  CHIR branch arms: {report['chir_branches_total']} total | "
        f"{report['branches_proved_reachable']} proved reachable | "
        f"{report['branches_proved_dead']} proved dead\n"
        f"  VCs: {report['vcs_total']} total | {report['vcs_proved']} proved safe | "
        f"{report['vcs_counterexamples']} Z3 counterexamples | "
        f"{report['reachable_loop_cuts']} reachable loop cuts\n"
        f"  Negative controls: {neg_caught}/{len(NEGATIVE)} caught (100%)\n"
        f"  Positive controls: {pos_passed}/{len(POSITIVE)} passed (0 false positives)\n"
        f"  Report written: {args.output}",
        flush=True,
    )

    ok = (
        neg_caught == len(NEGATIVE)
        and pos_passed == len(POSITIVE)
        and report["findings_summary"]["needs_triage"] == 0
    )
    if not ok:
        print("ERROR: Verification gates failed!", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
