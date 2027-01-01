#!/usr/bin/env python3
"""Formal verification runner for CHIR BCHIR interpreter and CR01 serializer/deserializer.

Runs:
  1. anchors.json declaration & pattern validation against cjcj sources.
  2. Python BFS state-space exploration of ChirBchirEval (+ 5 negative-control faults).
  3. Z3 SMT verification (check_chir_bchir_eval_smt.py).
  4. TLC model checking of ChirBchirEval.tla (+ exact state count match with BFS & 5 faults).
  5. Non-blocking [FIND] audit of real soundness/safety defects with exact file:line.
"""
import argparse
from collections import deque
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
MODEL = "ChirBchirEval"
DEFAULT_CJCJ = Path("repos/cjcj")
FAULTS = (
    "fuel_reset",
    "unwind_skip_restore",
    "depth_bypass",
    "ser_oob_ref",
    "ser_cycle_accept",
)


def check(cond, msg) -> None:
    if not cond:
        raise AssertionError(str(msg))


# ---------------------------------------------------------------------------
# 1. Anchor verification
# ---------------------------------------------------------------------------

def verify_anchors(root: Path) -> None:
    data = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    check(data["suite"] == "tla/compiler_chir_bchir_eval" and data["anchors"], data)
    total = 0
    for entry in data["anchors"]:
        rel = entry["file"]
        check(entry["repo"] == "cjcj" and entry["symbols"], rel)
        text = (root / rel).read_text(encoding="utf-8")
        for name in entry["symbols"]:
            decl = rf"\b(?:func|let|const|class|struct|enum)\s+{re.escape(name)}\b"
            check(re.search(decl, text), f"{rel} missing declaration {name}")
            total += 1
        for pat in entry.get("patterns", []):
            check(re.search(pat, text), f"{rel} changed pattern: {pat}")
    print(f"[PASS] {total} cjcj declarations across {len(data['anchors'])} anchors")


# ---------------------------------------------------------------------------
# 2. Exact Python BFS mirror of ChirBchirEval.tla
# ---------------------------------------------------------------------------

def parse_cfg_constants(cfg_text: str) -> dict:
    vals = {}
    for key in ("MaxDepth", "MaxSteps", "MaxArgDepth", "MaxHeap"):
        m = re.search(rf"\b{key}\s*=\s*(\d+)", cfg_text)
        check(m is not None, f"missing {key} in {MODEL}.cfg")
        vals[key] = int(m.group(1))
    return vals


def top_arg_base(ctrl: tuple) -> int:
    return 0 if not ctrl else ctrl[-1][0]


def find_handler(ctrl: tuple) -> int:
    """Return 1-based index of nearest frame with hasHandler=True, or 0."""
    for idx in range(len(ctrl), 0, -1):
        if ctrl[idx - 1][2]:
            return idx
    return 0


def restored_local_count(ctrl: tuple, env_bp: int, idx: int) -> int:
    if idx == len(ctrl):
        return env_bp
    return ctrl[idx][1]


def check_safety(state: tuple, cfg: dict) -> bool:
    (
        ser_phase, ser_hdr, ser_dir, ser_cyc, ser_refs,
        status, arg_depth, ctrl, env_bp, local_cnt,
        steps, total_steps, exc_pending, heap_cnt,
    ) = state
    max_depth = cfg["MaxDepth"]
    max_steps = cfg["MaxSteps"]
    max_arg = cfg["MaxArgDepth"]
    max_heap = cfg["MaxHeap"]

    # TypeOK
    if ser_phase not in ("idle", "verified", "decoded", "rejected"):
        return False
    if status not in ("idle", "running", "done", "exc_abort", "fuel_limit", "depth_limit"):
        return False
    if not (0 <= arg_depth <= max_arg):
        return False
    if not (0 <= env_bp <= max_depth + 2):
        return False
    if not (1 <= local_cnt <= max_depth + 2):
        return False
    if not (0 <= steps <= max_steps):
        return False
    if not (0 <= total_steps <= max_steps + 4):
        return False
    if not (0 <= heap_cnt <= max_heap):
        return False

    # StackAndFrameInv
    if arg_depth < top_arg_base(ctrl):
        return False
    if not (env_bp < local_cnt):
        return False
    if len(ctrl) == 0:
        if env_bp != 0 or local_cnt != 1:
            return False
    else:
        for arg_b, env_b, _ in ctrl:
            if arg_b < 0 or env_b < 0 or not (env_b < env_bp):
                return False
        for i in range(len(ctrl) - 1):
            if ctrl[i][0] > ctrl[i + 1][0] or not (ctrl[i][1] < ctrl[i + 1][1]):
                return False
        if local_cnt != len(ctrl) + 1:
            return False

    # CallDepthBounded
    if len(ctrl) > max_depth:
        return False

    # FuelSoundness
    if steps > max_steps or total_steps > max_steps or steps != total_steps:
        return False

    # ExceptionStateInv
    if exc_pending and status not in ("running", "fuel_limit"):
        return False

    # SerDecodeSoundness
    if ser_phase == "decoded" and not (ser_hdr and ser_dir and (not ser_cyc) and ser_refs):
        return False
    if status != "idle" and ser_phase != "decoded":
        return False

    return True


def next_states(state: tuple, cfg: dict, fault: str):
    (
        ser_phase, ser_hdr, ser_dir, ser_cyc, ser_refs,
        status, arg_depth, ctrl, env_bp, local_cnt,
        steps, total_steps, exc_pending, heap_cnt,
    ) = state
    max_depth = cfg["MaxDepth"]
    max_steps = cfg["MaxSteps"]
    max_arg = cfg["MaxArgDepth"]
    max_heap = cfg["MaxHeap"]
    out = []

    # SerVerify
    if ser_phase == "idle":
        for h in (False, True):
            for d in (False, True):
                for c in (False, True):
                    for r in (False, True):
                        np = "verified" if (h and d) else "rejected"
                        out.append((
                            np, h, d, c, r,
                            status, arg_depth, ctrl, env_bp, local_cnt,
                            steps, total_steps, exc_pending, heap_cnt,
                        ))

    # SerDecode
    if ser_phase == "verified":
        cycle_pass = (not ser_cyc) or (fault == "ser_cycle_accept")
        refs_pass = ser_refs or (fault == "ser_oob_ref")
        if cycle_pass and refs_pass:
            out.append((
                "decoded", ser_hdr, ser_dir, ser_cyc, ser_refs,
                "running", arg_depth, ctrl, env_bp, local_cnt,
                steps, total_steps, exc_pending, heap_cnt,
            ))
        else:
            out.append((
                "rejected", ser_hdr, ser_dir, ser_cyc, ser_refs,
                "idle", arg_depth, ctrl, env_bp, local_cnt,
                steps, total_steps, exc_pending, heap_cnt,
            ))

    # FuelExceeded
    if status == "running" and steps >= max_steps:
        out.append((
            ser_phase, ser_hdr, ser_dir, ser_cyc, ser_refs,
            "fuel_limit", arg_depth, ctrl, env_bp, local_cnt,
            steps, total_steps, exc_pending, heap_cnt,
        ))

    if status == "running" and steps < max_steps:
        top_ab = top_arg_base(ctrl)
        ns = steps + 1
        nts = total_steps + 1

        # PushConst
        if (not exc_pending) and arg_depth < max_arg:
            out.append((
                ser_phase, ser_hdr, ser_dir, ser_cyc, ser_refs,
                status, arg_depth + 1, ctrl, env_bp, local_cnt,
                ns, nts, exc_pending, heap_cnt,
            ))

        # AllocHeap
        if (not exc_pending) and heap_cnt < max_heap and arg_depth < max_arg:
            out.append((
                ser_phase, ser_hdr, ser_dir, ser_cyc, ser_refs,
                status, arg_depth + 1, ctrl, env_bp, local_cnt,
                ns, nts, exc_pending, heap_cnt + 1,
            ))

        # EnterCall(hasHandler)
        if (not exc_pending) and arg_depth > top_ab:
            for has_h in (False, True):
                if len(ctrl) >= max_depth and fault != "depth_bypass":
                    out.append((
                        ser_phase, ser_hdr, ser_dir, ser_cyc, ser_refs,
                        "depth_limit", arg_depth, ctrl, env_bp, local_cnt,
                        ns, nts, exc_pending, heap_cnt,
                    ))
                elif len(ctrl) <= max_depth:
                    new_ctrl = ctrl + ((arg_depth - 1, env_bp, has_h),)
                    out.append((
                        ser_phase, ser_hdr, ser_dir, ser_cyc, ser_refs,
                        status, arg_depth, new_ctrl, local_cnt, local_cnt + 1,
                        ns, nts, exc_pending, heap_cnt,
                    ))

        # ReturnFrame
        if (not exc_pending) and arg_depth > top_ab:
            if len(ctrl) == 0:
                out.append((
                    ser_phase, ser_hdr, ser_dir, ser_cyc, ser_refs,
                    "done", arg_depth, ctrl, env_bp, local_cnt,
                    ns, nts, exc_pending, heap_cnt,
                ))
            else:
                frame = ctrl[-1]
                rest = ctrl[:-1]
                r_steps = 0 if (fault == "fuel_reset" and len(rest) == 0) else ns
                out.append((
                    ser_phase, ser_hdr, ser_dir, ser_cyc, ser_refs,
                    status, frame[0] + 1, rest, frame[1], env_bp,
                    r_steps, nts, exc_pending, heap_cnt,
                ))

        # BinOpSuccess
        if (not exc_pending) and arg_depth >= top_ab + 2:
            out.append((
                ser_phase, ser_hdr, ser_dir, ser_cyc, ser_refs,
                status, arg_depth - 1, ctrl, env_bp, local_cnt,
                ns, nts, exc_pending, heap_cnt,
            ))

        # BinOpOrFault(inFrameHandler)
        if (not exc_pending) and arg_depth >= top_ab + 2:
            # inFrameHandler = True
            out.append((
                ser_phase, ser_hdr, ser_dir, ser_cyc, ser_refs,
                status, arg_depth - 2, ctrl, env_bp, local_cnt,
                ns, nts, True, heap_cnt,
            ))
            # inFrameHandler = False
            idx = find_handler(ctrl)
            if idx == 0:
                out.append((
                    ser_phase, ser_hdr, ser_dir, ser_cyc, ser_refs,
                    "exc_abort", 0, (), 0, 1,
                    ns, nts, False, heap_cnt,
                ))
            else:
                frame = ctrl[idx - 1]
                nl = local_cnt if fault == "unwind_skip_restore" else restored_local_count(ctrl, env_bp, idx)
                out.append((
                    ser_phase, ser_hdr, ser_dir, ser_cyc, ser_refs,
                    status, frame[0], ctrl[: idx - 1], frame[1], nl,
                    ns, nts, True, heap_cnt,
                ))

        # RaiseExplicit
        if (not exc_pending) and arg_depth > top_ab:
            idx = find_handler(ctrl)
            if idx == 0:
                out.append((
                    ser_phase, ser_hdr, ser_dir, ser_cyc, ser_refs,
                    "exc_abort", 0, (), 0, 1,
                    ns, nts, False, heap_cnt,
                ))
            else:
                frame = ctrl[idx - 1]
                nl = local_cnt if fault == "unwind_skip_restore" else restored_local_count(ctrl, env_bp, idx)
                out.append((
                    ser_phase, ser_hdr, ser_dir, ser_cyc, ser_refs,
                    status, frame[0], ctrl[: idx - 1], frame[1], nl,
                    ns, nts, True, heap_cnt,
                ))

        # GetException
        if exc_pending and arg_depth < max_arg:
            out.append((
                ser_phase, ser_hdr, ser_dir, ser_cyc, ser_refs,
                status, arg_depth + 1, ctrl, env_bp, local_cnt,
                ns, nts, False, heap_cnt,
            ))

    # Terminated stutter
    if ser_phase == "rejected" or status in ("done", "exc_abort", "fuel_limit", "depth_limit"):
        out.append(state)

    return out


def run_bfs(cfg: dict, fault: str = "none") -> int:
    init = (
        "idle", False, False, False, False,
        "idle", 0, (), 0, 1,
        0, 0, False, 0,
    )
    seen = {init}
    q = deque([init])
    violated = False
    while q:
        st = q.popleft()
        if not check_safety(st, cfg):
            violated = True
            break
        for nxt in next_states(st, cfg, fault):
            if nxt not in seen:
                seen.add(nxt)
                q.append(nxt)
    if fault == "none":
        check(not violated, "BFS found Safety violation on clean model")
        print(f"[PASS] Python BFS explored {len(seen)} distinct states with 0 violations")
    else:
        check(violated, f"BFS missed injected fault {fault}")
        print(f"[NEG]  Python BFS caught {fault}")
    return len(seen)


# ---------------------------------------------------------------------------
# 3. TLC runner
# ---------------------------------------------------------------------------

def tlc_command():
    java = os.getenv("JAVA") or shutil.which("java")
    if not java and os.getenv("JAVA_HOME"):
        java = str(Path(os.environ["JAVA_HOME"]) / "bin/java")
    jar = os.getenv("TLA2TOOLS_JAR")
    jars = [Path(jar)] if jar else [
        HERE / "tla2tools.jar",
        Path("/usr/share/java/tla2tools.jar"),
        Path("/usr/local/lib/tla2tools.jar"),
        Path("/opt/tla2tools.jar"),
    ]
    cache = Path(os.getenv("TLC_HOME", ".tools/tla"))
    if (
        cache.is_dir()
        and not cache.is_symlink()
        and cache.stat().st_uid == os.getuid()
        and not (cache.stat().st_mode & 0o022)
    ):
        if not java and os.access(cache / "jre/bin/java", os.X_OK):
            java = str(cache / "jre/bin/java")
        if not jar:
            jars.append(cache / "tla2tools.jar")
    found = next((p.resolve() for p in jars if p.is_file()), None)
    if java and found:
        return [shutil.which(java) or java, "-XX:+UseParallelGC", "-Xmx512m", "-cp", str(found), "tlc2.TLC"]
    launcher = shutil.which("tlc")
    return [launcher] if launcher else None


def run_tlc(cmd, cfg_text: str, expected_states: int, fault: str, deadline: float) -> None:
    with TemporaryDirectory(dir=HERE) as tmp:
        shutil.copyfile(HERE / f"{MODEL}.tla", Path(tmp, f"{MODEL}.tla"))
        Path(tmp, f"{MODEL}.cfg").write_text(cfg_text.replace('"none"', f'"{fault}"'), encoding="utf-8")
        opts = f"-XX:-UsePerfData -Djava.io.tmpdir={tmp} -Duser.home={tmp}"
        env = dict(os.environ, HOME=tmp, TMPDIR=tmp, JAVA_TOOL_OPTIONS=opts)
        res = subprocess.run(
            [*cmd, "-workers", "1", "-metadir", "meta", MODEL],
            cwd=tmp,
            env=env,
            timeout=max(5.0, deadline - monotonic()),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
    log = res.stdout
    if fault != "none":
        check(
            res.returncode != 0 and "Invariant Safety is violated" in log,
            f"TLC missed injected fault {fault}\n{log}",
        )
        print(f"[NEG]  TLC caught {fault}")
        return
    m = re.search(r"([\d,]+) distinct states found, 0 states left", log)
    check(
        res.returncode == 0
        and "No error has been found" in log
        and m is not None
        and int(m.group(1).replace(",", "")) == expected_states,
        f"TLC clean check failed (expected {expected_states} states)\n{log}",
    )
    print(f"[PASS] TLC agrees with Python BFS on {expected_states} distinct states")


# ---------------------------------------------------------------------------
# 4. Non-blocking real defect audit ([FIND] with exact file:line)
# ---------------------------------------------------------------------------

def first_line(path: Path, needle: str) -> int:
    for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if needle in line:
            return idx
    return 0


def audit_findings(root: Path) -> None:
    findings = []

    # FIND-1: BCHIRInterpreter.cj resets `steps = 0` on RETURN when CtrlSize() == 0.
    interp = root / "packages/chir/src/bchir/BCHIRInterpreter.cj"
    ln = first_line(interp, "if (interpStack.CtrlSize() == 0) { steps = 0 }")
    if ln:
        findings.append((
            f"packages/chir/src/bchir/BCHIRInterpreter.cj:{ln}",
            "Fuel/step-limit bypass: RETURN resets `steps = 0` whenever `CtrlSize() == 0`; "
            "a top-level loop calling any helper function runs indefinitely without hitting `MAX_STEPS`.",
        ))

    # FIND-2: Unbounded O(size) allocation loop in ALLOCATE_RAW_ARRAY / ALLOCATE_RAW_ARRAY_EXC
    # and missing NegativeArraySizeException dispatch on size < 0.
    ln_arr = first_line(interp, "opCode == OpCode.ALLOCATE_RAW_ARRAY || opCode == OpCode.ALLOCATE_RAW_ARRAY_EXC")
    if ln_arr:
        text = interp.read_text(encoding="utf-8")
        seg = "\n".join(text.splitlines()[ln_arr - 1 : ln_arr + 20])
        if "while (itemIdx < size)" in seg and "MAX_" not in seg:
            findings.append((
                f"packages/chir/src/bchir/BCHIRInterpreter.cj:{ln_arr}",
                "Unbounded allocation & missing exception dispatch in `ALLOCATE_RAW_ARRAY(_EXC)`: "
                "`while (itemIdx < size)` allocates O(size) entries in 1 step with no upper bound "
                "(bypassing `MAX_STEPS`), and `size < 0` aborts directly instead of dispatching to `_EXC` handler.",
            ))

    # FIND-3: FloatCastWrappingInt zeroes all finite floats outside [-2^63, 2^64).
    ln_fcw = first_line(interp, "private func FloatCastWrappingInt(")
    if ln_fcw:
        text = interp.read_text(encoding="utf-8")
        seg = "\n".join(text.splitlines()[ln_fcw - 1 : ln_fcw + 15])
        if "else {\n        0\n    }" in seg:
            findings.append((
                f"packages/chir/src/bchir/BCHIRInterpreter.cj:{ln_fcw}",
                "`FloatCastWrappingInt` zeroes all finite Float64 outside `[-2^63, 2^64)` instead of wrapping "
                "modulo `2^w` (e.g., exact Float64 `-(2^63 + 2048.0)` mod `2^16` is `-2048`, not `0`).",
            ))

    # FIND-4: BCHIRLinker omits INTRINSIC1_EXC from typeMap remapping, and OpHasExceptionHandler
    # erroneously includes GET_EXCEPTION (argSize == 0).
    linker = root / "packages/chir/src/bchir/BCHIRLinker.cj"
    opcodes = root / "packages/chir/src/OpCodes.cj"
    ln_lnk = first_line(linker, "else if (opCode == OpCode.INTRINSIC1)")
    ln_exc = first_line(opcodes, "OpCode.GET_EXCEPTION |")
    if ln_lnk and "INTRINSIC1_EXC" not in linker.read_text(encoding="utf-8"):
        findings.append((
            f"packages/chir/src/bchir/BCHIRLinker.cj:{ln_lnk}",
            "`BCHIRLinker.LinkInstructionArguments` remaps type index via `MapOptionalTypeIndex` only for "
            "`INTRINSIC1`, while `INTRINSIC1_EXC` falls through to `CopyExceptionOpArgs` without remapping type IDs.",
        ))
    if ln_exc:
        findings.append((
            f"packages/chir/src/OpCodes.cj:{ln_exc}",
            "`OpHasExceptionHandler` returns `true` for `OpCode.GET_EXCEPTION` despite `GetOpCodeArgSize == 0`, "
            "violating `OpHasExceptionHandler(op) => GetOpCodeArgSize(op) >= 1`.",
        ))

    # FIND-5: Unchecked wire ID HashMap indexing in ChirArenaDeserializer (F, G, entryBlock, genericDecl).
    deser = root / "packages/chir/src/ser/ChirArenaDeserializer.cj"
    ln_f = first_line(deser, "func F(id: UInt32): FuncId { if (id == 0) { ARENA_INVALID_ID } else { funcIds[id] } }")
    ln_ent = first_line(deser, "if (raw.GetEntryBlock() != 0) { body.SetGroupEntry(g, body.ReadValue(values[raw.GetEntryBlock()]).meta) }")
    ln_decl = first_line(deser, "UInt64(if (decl == 0) { ARENA_INVALID_ID } else { exprs[decl] })")
    if ln_f or ln_ent or ln_decl:
        locs = ", ".join(str(x) for x in (ln_f, ln_f + 1 if ln_f else 0, ln_ent, ln_decl) if x)
        findings.append((
            f"packages/chir/src/ser/ChirArenaDeserializer.cj:{ln_f or ln_ent or ln_decl}",
            f"Unchecked wire ID lookups at lines {locs}: `F(id)`/`G(id)` index `funcIds`/`globalIds` without "
            "membership checks (unlike `D`/`T`), `ReserveGroup` indexes `values[entryBlock]` without verifying "
            "block kind/group ownership, and `Lambda` indexes `exprs[decl]` unchecked — crafted CR01 inputs crash "
            "with `NoneValueException` or corrupt `group.entry`.",
        ))

    # FIND-6: FlatBuffer table verifiers use optional VerifyOffset instead of VerifyOffsetRequired
    # while ChirArenaDeserializer calls .getOrThrow(), plus VerifyAnnotation omits MatchCaseId (tag 14)
    # and Verify*ElemVector skips VerifyOffset before dereferencing union element offsets.
    pkg_fb = root / "packages/chir/src/ser/CHIRFlatBufferBindingsPackage.cj"
    core_fb = root / "packages/chir/src/ser/CHIRFlatBufferBindingsCore.cj"
    ln_pkg_name = first_line(pkg_fb, "VerifyOffset(verifier, CHIRFB_CHIR_PACKAGE_VT_NAME)")
    ln_parent = first_line(deser, "func Parent(pos: Int64): Int64 { WireTable(data, pos).GetPointer(4).getOrThrow() }")
    ln_vanno = first_line(core_fb, "func VerifyAnnotation(")
    if ln_pkg_name and ln_parent:
        findings.append((
            f"packages/chir/src/ser/CHIRFlatBufferBindingsPackage.cj:{ln_pkg_name}",
            f"Optional `VerifyOffset` accepts omitted required tables/strings (`CHIRPackage.name`, subtype `base` "
            f"at `ChirArenaDeserializer.cj:{ln_parent}`, `DebugLocation` fields) which pass `VerifyBuffer` and "
            f"then crash via `.getOrThrow()`; `VerifyAnnotation` (`CHIRFlatBufferBindingsCore.cj:{ln_vanno}`) also "
            "omits `case 14u8` (`MatchCaseId`) and `Verify*ElemVector` omits `VerifyOffset` on union offsets.",
        ))

    for loc, desc in findings:
        print(f"[FIND] {loc}: {desc}")
    print(f"[INFO] Reported {len(findings)} non-blocking [FIND] item(s)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cjcj", type=Path, default=None, help="Path to cjcj repository root")
    args = ap.parse_args()
    root = (args.cjcj or Path(os.getenv("CJCJ_ROOT", str(DEFAULT_CJCJ)))).resolve()
    check(root.is_dir(), f"cjcj root does not exist: {root}")

    t0 = monotonic()
    deadline = t0 + 180.0

    verify_anchors(root)
    cfg_text = (HERE / f"{MODEL}.cfg").read_text(encoding="utf-8")
    cfg = parse_cfg_constants(cfg_text)

    states = run_bfs(cfg, "none")
    for fault in FAULTS:
        run_bfs(cfg, fault)

    sys.stdout.flush()
    subprocess.run(
        [sys.executable, "-B", str(HERE / "check_chir_bchir_eval_smt.py")],
        cwd=HERE,
        env=dict(os.environ, CJCJ_ROOT=str(root), TMPDIR=str(HERE)),
        timeout=max(5.0, deadline - monotonic()),
        check=True,
    )

    cmd = tlc_command()
    if cmd:
        for fault in ("none", *FAULTS):
            run_tlc(cmd, cfg_text, states, fault, deadline)
    else:
        print("[SKIP] TLC unavailable. Use tlc or set JAVA and TLA2TOOLS_JAR.")

    audit_findings(root)
    print(f"[PASS] compiler_chir_bchir_eval in {monotonic() - t0:.2f}s")


if __name__ == "__main__":
    main()
