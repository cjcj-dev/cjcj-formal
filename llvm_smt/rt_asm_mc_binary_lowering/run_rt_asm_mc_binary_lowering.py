#!/usr/bin/env python3
"""Target-MC Binary Lowering Verification Suite for cjcj-runtime assembly.

Closes the formal-verification gap exposed by the darwin-x64 `$264 -> 0x40`
Mach-O parameterless-macro bug by actually assembling EVERY active assembly
unit across ALL 5 native targets with `clang --target=<triple> -c` and
verifying the lowered Mach-O / ELF / COFF machine code via `llvm-objdump`
and `llvm-nm`, plus source-level macro/align invariants and negative controls.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Dict, List, Optional, Sequence, Set, Tuple

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
DEFAULT_RT = "/root/cj_build/wt_010_perf_rt_v10"


@dataclass(frozen=True)
class UnitSpec:
    rel_path: str
    need_layout: bool = False
    need_x64_vocab: bool = False
    need_bindings: bool = False
    runtime_ir: Optional[str] = None  # None | "elf" | "darwin" | "coff" | "bounds"
    expect_code: bool = True


@dataclass(frozen=True)
class TargetSpec:
    triple: str
    arch: str
    os_name: str
    obj_format_substr: str
    clang_flags: Tuple[str, ...]
    units: Tuple[UnitSpec, ...]


TARGETS: Tuple[TargetSpec, ...] = (
    TargetSpec(
        triple="x86_64-apple-darwin",
        arch="x86_64",
        os_name="darwin",
        obj_format_substr="mach-o 64-bit x86-64",
        clang_flags=("-mmacosx-version-min=12.0",),
        units=(
            UnitSpec("packages/rt_asm/src/asm/x86_64.cj", need_layout=True, need_x64_vocab=True, runtime_ir="darwin"),
            UnitSpec("packages/rt_asm/src/asm/cpu_gate_x86_64.cj", need_x64_vocab=True),
            UnitSpec("packages/rt_asm/src/asm/rt_stubs_x86_64.cj", need_layout=True, need_x64_vocab=True),
            UnitSpec("packages/rt_asm/src/asm/cjstart_x86_64_darwin.cj"),
        ),
    ),
    TargetSpec(
        triple="aarch64-apple-darwin",
        arch="aarch64",
        os_name="darwin",
        obj_format_substr="mach-o arm64",
        clang_flags=("-mmacosx-version-min=12.0",),
        units=(
            UnitSpec("packages/rt_asm/src/asm/aarch64.cj", need_layout=True, runtime_ir="darwin"),
            UnitSpec("packages/rt_asm/src/asm/rt_stubs_aarch64.cj", need_layout=True),
            UnitSpec("packages/rt_asm/src/asm/cjstart_aarch64_darwin.cj"),
        ),
    ),
    TargetSpec(
        triple="x86_64-unknown-linux-gnu",
        arch="x86_64",
        os_name="linux",
        obj_format_substr="elf64-x86-64",
        clang_flags=("-fPIC",),
        units=(
            UnitSpec("packages/rt_asm/src/asm/x86_64.cj", need_layout=True, need_x64_vocab=True, runtime_ir="elf"),
            UnitSpec("packages/rt_asm/src/asm/cpu_gate_x86_64.cj", need_x64_vocab=True),
            UnitSpec("packages/rt_asm/src/asm/rt_stubs_x86_64.cj", need_layout=True, need_x64_vocab=True, need_bindings=True),
            UnitSpec("packages/rt_asm/src/asm/cjstart_x86_64.cj"),
            UnitSpec("packages/rt_asm/src/asm/cjpgo_x86_64.cj"),
            UnitSpec("packages/rt_asm/src/ir/atomics_and_hooks.ll", runtime_ir="bounds", expect_code=False),
            UnitSpec("src/cjcj_abi_bridge.S"),
        ),
    ),
    TargetSpec(
        triple="aarch64-unknown-linux-gnu",
        arch="aarch64",
        os_name="linux",
        obj_format_substr="elf64-littleaarch64",
        clang_flags=("-fPIC",),
        units=(
            UnitSpec("packages/rt_asm/src/asm/aarch64.cj", need_layout=True, runtime_ir="elf"),
            UnitSpec("packages/rt_asm/src/asm/cpu_gate_aarch64.cj"),
            UnitSpec("packages/rt_asm/src/asm/rt_stubs_aarch64.cj", need_layout=True, need_bindings=True),
            UnitSpec("packages/rt_asm/src/asm/cjstart_aarch64.cj"),
            UnitSpec("packages/rt_asm/src/asm/cjpgo_aarch64.cj"),
            UnitSpec("packages/rt_asm/src/ir/atomics_and_hooks.ll", runtime_ir="bounds", expect_code=False),
            UnitSpec("src/cjcj_abi_bridge.S"),
        ),
    ),
    TargetSpec(
        triple="x86_64-w64-mingw32",
        arch="x86_64",
        os_name="windows",
        obj_format_substr="coff-x86-64",
        clang_flags=(),
        units=(
            UnitSpec("packages/rt_asm/src/asm/x86_64_win.cj", need_layout=True, need_x64_vocab=True, runtime_ir="coff"),
            UnitSpec("packages/rt_asm/src/asm/cjstart_x86_64_win.cj"),
            UnitSpec("packages/rt_asm/src/asm/cjstartdllentry_x86_64_win.cj"),
        ),
    ),
)

SCHED_OFFSET_RE = re.compile(
    r"^([a-z ]*)const [A-Z0-9_]+: UInt64 = (CJT_OFF_CONTEXT \+ )?"
    r"(0x[0-9A-Fa-f]+|[0-9]+)u64 // asm: ([A-Z0-9_]+)$"
)
WHEN_GLOBAL_ASM_RE = re.compile(r"@When\[([^\]]+)\]\s*globalAsm\(")


@dataclass
class Insn:
    sec: str
    sym: str
    addr: int
    raw: str
    text: str


@dataclass
class UnitAuditResult:
    triple: str
    arch: str
    os_name: str
    rel_path: str
    obj_size: int = 0
    obj_format: str = ""
    insn_count: int = 0
    symbol_count: int = 0
    reloc_count: int = 0
    max_text_sec_size: int = 0
    errors: List[str] = field(default_factory=list)
    checks: List[str] = field(default_factory=list)


def find_tool(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise RuntimeError(f"Required LLVM toolchain binary not found in PATH: {name}")
    return found


def parse_sched_offsets(rt_root: Path) -> str:
    sched_live = rt_root / "packages/rt_sched/sched_live.cj"
    if not sched_live.is_file():
        raise RuntimeError(f"Missing {sched_live}")
    equs: List[str] = []
    for line in sched_live.read_text(encoding="utf-8").splitlines():
        if "// asm: " in line:
            m = SCHED_OFFSET_RE.match(line)
            if not m:
                raise RuntimeError(f"Invalid context offset line in sched_live.cj: {line}")
            equs.append(f".equ L{m.group(4)}, {m.group(3)}")
    if not equs:
        raise RuntimeError(f"No `// asm:` offsets found in {sched_live}")
    return "\n".join(equs) + "\n"


def eval_when(cond: str, asm_arch: str, asm_os: str) -> bool:
    expr = cond.replace("&&", " and ").replace("||", " or ")
    return bool(eval(expr, {"__builtins__": {}}, {"asm_arch": asm_arch, "asm_os": asm_os}))


def extract_global_asm(path: Path, asm_arch: str, asm_os: str) -> str:
    txt = path.read_text(encoding="utf-8")
    n = len(txt)
    blocks: List[str] = []
    for m in WHEN_GLOBAL_ASM_RE.finditer(txt):
        cond = m.group(1)
        pos = m.end()
        while pos < n and txt[pos] in " \t\r\n":
            pos += 1
        if txt[pos : pos + 2] == '#"':
            start = pos + 2
            end = txt.find('"#', start)
            if end == -1:
                raise RuntimeError(f"Unterminated raw globalAsm literal in {path}")
            body = txt[start:end]
        elif txt[pos] == '"':
            start = pos + 1
            end = start
            while end < n:
                if txt[end] == "\\":
                    end += 2
                    continue
                if txt[end] == '"':
                    break
                end += 1
            if end >= n:
                raise RuntimeError(f"Unterminated string globalAsm literal in {path}")
            body = bytes(txt[start:end], "utf-8").decode("unicode_escape")
        else:
            raise RuntimeError(f"Unsupported globalAsm argument syntax at {path}:{pos}")
        if eval_when(cond, asm_arch, asm_os):
            blocks.append(body)
    return "\n".join(blocks) + ("\n" if blocks else "")


def apply_global_asm_darwin_lowering(asm_text: str, arch: str, os_name: str, x64_vocab: bool) -> str:
    """Replicate cmake/GlobalAsm.cmake Mach-O syntax lowering verbatim."""
    if x64_vocab and os_name == "darwin":
        asm_text = re.sub(r"\.LMCC_", "MCC_", asm_text)
        asm_text = re.sub(r"\.L([A-Za-z0-9_\\])", r"L\1", asm_text)
        asm_text = re.sub(r"([A-Za-z0-9_\\]+)@PLT", r"_\1", asm_text)
    elif arch == "aarch64" and os_name == "darwin":
        asm_text = asm_text.replace(".L", "L")
    return asm_text


def extract_native_ir_partition(rt_root: Path, mode: str) -> str:
    """Replicate cmake/NativeIR.cmake partitioning of packages/rt_asm/src/ir/atomics_and_hooks.ll."""
    ir_path = rt_root / "packages/rt_asm/src/ir/atomics_and_hooks.ll"
    ir = ir_path.read_text(encoding="utf-8")
    idx_darwin = ir.find(";--- darwin")
    idx_bounds = ir.find(";--- bounds")
    if idx_darwin < 1 or idx_bounds <= idx_darwin:
        raise RuntimeError(f"Missing ;--- darwin / ;--- bounds partitions in {ir_path}")
    if mode == "bounds":
        return ir[idx_bounds:]
    if mode == "darwin":
        part = ir[:idx_bounds]
        return re.sub(
            r"(@cj_rt_root_slots_bss = )internal (global [^\n]+)",
            r'\1\2, section "__DATA,__bss"',
            part,
        )
    return ir[:idx_darwin]


def asm_to_ll_module_asm(asm_text: str) -> str:
    lines: List[str] = []
    for raw in asm_text.splitlines():
        esc = raw.replace("\\", "\\5C").replace('"', "\\22")
        lines.append(f'module asm "{esc}"')
    return "\n".join(lines) + "\n"


def assemble_unit(
    clang: str,
    triple: str,
    flags: Sequence[str],
    src_path: Path,
    out_obj: Path,
    is_ir: bool = False,
) -> None:
    extra = ["-O2", "-Wno-override-module", "-fno-addrsig", "-x", "ir"] if is_ir else []
    cmd = [clang, f"--target={triple}", *flags, *extra, "-c", str(src_path), "-o", str(out_obj)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"clang failed (rc={proc.returncode}) for {triple} {src_path.name}:\n{proc.stderr}"
        )


def parse_objdump_dis(
    llvm_objdump: str,
    obj_path: Path,
    arch: str,
) -> Tuple[str, List[Insn], List[Tuple[str, str, str, str]]]:
    proc = subprocess.run(
        [llvm_objdump, "-d", "-r", str(obj_path)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"llvm-objdump -d -r failed (rc={proc.returncode}): {proc.stderr}")
    obj_fmt = ""
    insns: List[Insn] = []
    relocs: List[Tuple[str, str, str, str]] = []
    cur_sec = ""
    cur_sym = "<none>"
    for line in proc.stdout.splitlines():
        if "file format " in line:
            obj_fmt = line.split("file format ", 1)[1].strip()
            continue
        msec = re.match(r"^Disassembly of section ([^:]+):", line)
        if msec:
            cur_sec = msec.group(1)
            continue
        msym = re.match(r"^[0-9a-f]+\s+<([^>]+)>:$", line)
        if msym:
            cur_sym = msym.group(1)
            continue
        if arch == "x86_64":
            mi = re.match(r"^\s*([0-9a-f]+):\s+((?:[0-9a-f]{2}\s+)+)\s*(.*)$", line)
            if mi:
                text = re.sub(r"\s+#.*$", "", mi.group(3)).strip()
                insns.append(Insn(cur_sec, cur_sym, int(mi.group(1), 16), mi.group(2).strip(), text))
                continue
        else:
            mi = re.match(r"^\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+(.*)$", line)
            if mi:
                text = re.sub(r"\s+//.*$", "", mi.group(3)).strip()
                insns.append(Insn(cur_sec, cur_sym, int(mi.group(1), 16), mi.group(2).strip(), text))
                continue
        mr = re.match(r"^\s*[0-9a-f]+:\s+([A-Z0-9_]+)\s+(.*)$", line)
        if mr:
            relocs.append((cur_sec, cur_sym, mr.group(1), mr.group(2).strip()))
    return obj_fmt, insns, relocs


def parse_nm_symbols(llvm_nm: str, obj_path: Path) -> List[Tuple[int, str, str]]:
    proc = subprocess.run(
        [llvm_nm, "--numeric-sort", "--defined-only", str(obj_path)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"llvm-nm failed (rc={proc.returncode}): {proc.stderr}")
    syms: List[Tuple[int, str, str]] = []
    for line in proc.stdout.splitlines():
        m = re.match(r"^([0-9a-fA-F]+)\s+([A-Za-z])\s+(.+)$", line.strip())
        if m:
            syms.append((int(m.group(1), 16), m.group(2), m.group(3)))
    return syms


def parse_section_sizes(llvm_objdump: str, obj_path: Path) -> List[Tuple[str, int, str]]:
    proc = subprocess.run(
        [llvm_objdump, "-h", str(obj_path)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"llvm-objdump -h failed (rc={proc.returncode}): {proc.stderr}")
    secs: List[Tuple[str, int, str]] = []
    for line in proc.stdout.splitlines():
        m = re.match(r"^\s*\d+\s+(\S+)\s+([0-9a-fA-F]+)\s+[0-9a-fA-F]+\s+(.*)$", line)
        if m:
            secs.append((m.group(1), int(m.group(2), 16), m.group(3).strip()))
    return secs


def split_att_operands(ops: str) -> List[str]:
    out: List[str] = []
    cur: List[str] = []
    depth = 0
    for ch in ops:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            s = "".join(cur).strip()
            if s:
                out.append(s)
            cur = []
        else:
            cur.append(ch)
    s = "".join(cur).strip()
    if s:
        out.append(s)
    return out


def find_x86_sib_abs_operands(insns: Sequence[Insn]) -> List[str]:
    """Detect unintended x86_64 absolute-address SIB-disp32 (`ModRM mod=00, rm=100; SIB=0x25`)
    memory operands (such as `48 2b 24 25 40 00 00 00` = `subq 0x40, %rsp`).
    Legitimate TLS/TEB segment-prefixed memory accesses (`%fs:0x...`, `%gs:0x...`) are allowed.
    """
    hits: List[str] = []
    for ins in insns:
        parts = ins.text.split(None, 1)
        mnem = parts[0] if parts else ""
        ops = parts[1] if len(parts) > 1 else ""
        if re.match(r"^(j\w+|callq?|nop\w*|int\w*|ret\w*|loop\w*|movabs\w*)$", mnem):
            continue
        is_seg_tls = ("%fs:" in ops) or ("%gs:" in ops)
        if is_seg_tls:
            continue

        # Criterion A: AT&T disassembly has a bare numeric memory address operand (no `$`, no `(%reg)`)
        op_list = split_att_operands(ops)
        bare_abs = any(re.match(r"^-?(?:0x[0-9a-fA-F]+|\d+)$", op) for op in op_list)

        # Criterion B: Raw machine-code encoding contains ModRM(mod=00, rm=100) + SIB(0x25) + disp32
        # Specifically catches `24 25 <disp32>` and any `(modrm & 0xc7) == 0x04` followed by `25`.
        bs = ins.raw.split()
        has_sib25 = False
        for k in range(len(bs) - 5):
            if bs[k + 1] == "25" and (int(bs[k], 16) & 0xC7) == 0x04:
                has_sib25 = True
                break

        if bare_abs or (has_sib25 and "(%" not in ops and "%rip" not in ops):
            hits.append(f"<{ins.sym}> @ 0x{ins.addr:x}: [{ins.raw}] {ins.text}")
    return hits


def check_pic_relocs(triple: str, relocs: Sequence[Tuple[str, str, str, str]]) -> List[str]:
    bad: List[str] = []
    for sec, sym, rtype, rsym in relocs:
        if triple == "x86_64-unknown-linux-gnu":
            if rtype in ("R_X86_64_32", "R_X86_64_32S", "R_X86_64_64"):
                bad.append(f"{sec} <{sym}>: {rtype} {rsym}")
        elif triple == "x86_64-apple-darwin":
            if rtype == "X86_64_RELOC_UNSIGNED":
                bad.append(f"{sec} <{sym}>: {rtype} {rsym}")
        elif triple == "aarch64-unknown-linux-gnu":
            if rtype in ("R_AARCH64_ABS64", "R_AARCH64_ABS32"):
                bad.append(f"{sec} <{sym}>: {rtype} {rsym}")
    return bad


def slice_function_by_nm(
    target_sym: str,
    nm_syms: Sequence[Tuple[int, str, str]],
    insns: Sequence[Insn],
) -> List[Insn]:
    """Extract exact instruction range for a function using llvm-nm symbol table,
    skipping internal unwind/body labels so aliased end labels never merge adjacent functions.
    """
    text_syms = [
        (addr, name)
        for addr, kind, name in nm_syms
        if kind in ("T", "t")
        and not re.match(
            r"^(_?unwindPC|windows\w+Body|windows\w+Return|windows\w+Call|"
            r"windows\w+Failure|L_|\.L)",
            name,
        )
    ]
    text_syms.sort(key=lambda x: x[0])
    start_addr: Optional[int] = None
    end_addr: Optional[int] = None
    for idx, (addr, name) in enumerate(text_syms):
        if name == target_sym:
            start_addr = addr
            for j in range(idx + 1, len(text_syms)):
                if text_syms[j][0] > start_addr:
                    end_addr = text_syms[j][0]
                    break
            break
    if start_addr is None:
        return []
    return [
        ins
        for ins in insns
        if ins.addr >= start_addr and (end_addr is None or ins.addr < end_addr)
    ]


def verify_x64_sysv_allregs_stub(
    stub_name: str,
    insns: Sequence[Insn],
    is_stack_grow: bool,
    os_name: str,
) -> List[str]:
    errs: List[str] = []
    if not insns:
        return [f"Missing disassembled instructions for {stub_name}"]

    # 1. Exact stack-frame immediate symmetry: subq $0x108, %rsp == addq $0x108, %rsp
    subs = [
        int(m.group(1), 0)
        for ins in insns
        for m in [re.match(r"^subq\s+\$(0x[0-9a-fA-F]+|\d+),\s*%rsp$", ins.text)]
        if m
    ]
    adds = [
        int(m.group(1), 0)
        for ins in insns
        for m in [re.match(r"^addq\s+\$(0x[0-9a-fA-F]+|\d+),\s*%rsp$", ins.text)]
        if m
    ]
    expected_adds = 2 if is_stack_grow else 1
    if subs != [0x108]:
        errs.append(f"{stub_name}: expected subq $0x108, %rsp (1x), got {[hex(x) for x in subs]}")
    if adds != [0x108] * expected_adds:
        errs.append(
            f"{stub_name}: expected addq $0x108, %rsp ({expected_adds}x), got {[hex(x) for x in adds]}"
        )

    # 2. Exact GPR push/pop pairing (16 pushes vs 16 pops per exit path)
    pushes = [
        m.group(1)
        for ins in insns
        for m in [re.match(r"^pushq\s+(%\w+)$", ins.text)]
        if m
    ]
    pops = [
        m.group(1)
        for ins in insns
        for m in [re.match(r"^popq\s+(%\w+)$", ins.text)]
        if m
    ]
    expected_pushes = [
        "%rbp", "%rax", "%rbx", "%rcx", "%rdx", "%rdi", "%rsi", "%rsp",
        "%r8", "%r9", "%r10", "%r11", "%r12", "%r13", "%r14", "%r15",
    ]
    if pushes != expected_pushes:
        errs.append(f"{stub_name}: GPR push sequence mismatch: got {pushes}")

    # Unified ELF/Mach-O rt_stubs_x86_64.cj: SafepointStub uses `popq %rsp`,
    # StackGrowStub uses PopStubFrame (`popq %rsi; popq %rsi` since stack moved).
    if is_stack_grow:
        expected_one_pop = [
            "%rax", "%r14", "%r13", "%r12", "%r11", "%r10", "%r9", "%r8",
            "%rsi", "%rsi", "%rdi", "%rdx", "%rcx", "%rbx", "%rax", "%rbp",
        ]
    else:
        expected_one_pop = [
            "%rax", "%r14", "%r13", "%r12", "%r11", "%r10", "%r9", "%r8",
            "%rsp", "%rsi", "%rdi", "%rdx", "%rcx", "%rbx", "%rax", "%rbp",
        ]
    expected_pops = expected_one_pop * expected_adds
    if pops != expected_pops:
        errs.append(
            f"{stub_name}: GPR pop sequence mismatch: got {len(pops)} pops {pops[:18]} "
            f"expected {len(expected_pops)}"
        )

    # 3. Exact 16-XMM movapd save/restore symmetry at 0x0..0xf0(%rsp) (16-byte aligned!)
    xmm_saves: Dict[str, int] = {}
    xmm_rests: Dict[str, List[int]] = {}
    for ins in insns:
        ms = re.match(r"^movapd\s+(%xmm\d+),\s*(?:(0x[0-9a-fA-F]+|\d+)?\(%rsp\))$", ins.text)
        if ms:
            off = int(ms.group(2), 0) if ms.group(2) else 0
            xmm_saves[ms.group(1)] = off
        mr = re.match(r"^movapd\s+(?:(0x[0-9a-fA-F]+|\d+)?\(%rsp\)),\s*(%xmm\d+)$", ins.text)
        if mr:
            off = int(mr.group(1), 0) if mr.group(1) else 0
            xmm_rests.setdefault(mr.group(2), []).append(off)
    for k in range(16):
        reg = f"%xmm{k}"
        exp_off = k * 16
        if xmm_saves.get(reg) != exp_off:
            errs.append(f"{stub_name}: {reg} save offset mismatch: got {xmm_saves.get(reg)}, expected {exp_off}")
        if xmm_rests.get(reg) != [exp_off] * expected_adds:
            errs.append(
                f"{stub_name}: {reg} restore offsets mismatch: got {xmm_rests.get(reg)}, "
                f"expected {[exp_off] * expected_adds}"
            )
    return errs


def verify_x64_win_allregs_stub(
    stub_name: str,
    insns: Sequence[Insn],
    is_stack_grow: bool,
) -> List[str]:
    errs: List[str] = []
    if not insns:
        return [f"Missing disassembled instructions for {stub_name}"]

    expected_exits = 2 if is_stack_grow else 1
    subs = [
        int(m.group(1), 0)
        for ins in insns
        for m in [re.match(r"^subq\s+\$(0x[0-9a-fA-F]+|\d+),\s*%rsp$", ins.text)]
        if m
    ]
    adds = [
        int(m.group(1), 0)
        for ins in insns
        for m in [re.match(r"^addq\s+\$(0x[0-9a-fA-F]+|\d+),\s*%rsp$", ins.text)]
        if m
    ]
    if subs != [0x190]:
        errs.append(f"{stub_name}: expected subq $0x190, %rsp (1x), got {[hex(x) for x in subs]}")
    if adds != [0x190] * expected_exits:
        errs.append(
            f"{stub_name}: expected addq $0x190, %rsp ({expected_exits}x), got {[hex(x) for x in adds]}"
        )

    pushes = [ins.text for ins in insns if ins.text.startswith("pushq")]
    pops = [ins.text for ins in insns if ins.text.startswith("popq")]
    if pushes != ["pushq\t%rbp"]:
        errs.append(f"{stub_name}: expected ['pushq\\t%rbp'], got {pushes}")
    if pops != ["popq\t%rbp"] * expected_exits:
        errs.append(f"{stub_name}: expected {expected_exits}x popq %rbp, got {pops}")

    # Check GPR save/restore slots -8..-104(%rbp) (and %r15 saved at -112(%rbp), reloaded via TLS)
    expected_gprs = {
        "%rax": -8, "%rbx": -16, "%rcx": -24, "%rdx": -32,
        "%rdi": -40, "%rsi": -48, "%r8": -56, "%r9": -64,
        "%r10": -72, "%r11": -80, "%r12": -88, "%r13": -96, "%r14": -104,
    }
    gpr_saves: Dict[str, Set[int]] = {}
    gpr_rests: Dict[str, List[int]] = {}
    for ins in insns:
        ms = re.match(r"^movq\s+(%\w+),\s*(-?0x[0-9a-fA-F]+|-?\d+)\(%rbp\)$", ins.text)
        if ms:
            gpr_saves.setdefault(ms.group(1), set()).add(int(ms.group(2), 0))
        mr = re.match(r"^movq\s+(-?0x[0-9a-fA-F]+|-?\d+)\(%rbp\),\s*(%\w+)$", ins.text)
        if mr:
            gpr_rests.setdefault(mr.group(2), []).append(int(mr.group(1), 0))
    for reg, off in expected_gprs.items():
        if off not in gpr_saves.get(reg, set()):
            errs.append(f"{stub_name}: missing save {reg} -> {off}(%rbp)")
        if gpr_rests.get(reg, []).count(off) < expected_exits:
            errs.append(f"{stub_name}: missing restore {off}(%rbp) -> {reg} ({expected_exits}x)")
    if -112 not in gpr_saves.get("%r15", set()):
        errs.append(f"{stub_name}: missing save %r15 -> -112(%rbp)")

    # Check 16 XMM movapd slots -128..-368(%rbp) (all 16-byte aligned!)
    xmm_saves: Dict[str, int] = {}
    xmm_rests: Dict[str, List[int]] = {}
    for ins in insns:
        ms = re.match(r"^movapd\s+(%xmm\d+),\s*(-?0x[0-9a-fA-F]+|-?\d+)\(%rbp\)$", ins.text)
        if ms:
            xmm_saves[ms.group(1)] = int(ms.group(2), 0)
        mr = re.match(r"^movapd\s+(-?0x[0-9a-fA-F]+|-?\d+)\(%rbp\),\s*(%xmm\d+)$", ins.text)
        if mr:
            xmm_rests.setdefault(mr.group(2), []).append(int(mr.group(1), 0))
    for k in range(16):
        reg = f"%xmm{k}"
        exp_off = -128 - k * 16
        if xmm_saves.get(reg) != exp_off:
            errs.append(f"{stub_name}: {reg} save offset mismatch: {xmm_saves.get(reg)} != {exp_off}")
        if xmm_rests.get(reg) != [exp_off] * expected_exits:
            errs.append(f"{stub_name}: {reg} restore offset mismatch: {xmm_rests.get(reg)}")
    return errs


def verify_a64_allregs_stub(
    stub_name: str,
    insns: Sequence[Insn],
    is_stack_grow: bool,
    os_name: str,
) -> List[str]:
    errs: List[str] = []
    if not insns:
        return [f"Missing disassembled instructions for {stub_name}"]

    expected_exits = 2 if is_stack_grow else 1
    subs = [
        int(m.group(1), 0)
        for ins in insns
        for m in [re.match(r"^sub\s+sp,\s*sp,\s*#(0x[0-9a-fA-F]+|\d+)$", ins.text)]
        if m
    ]
    adds = [
        int(m.group(1), 0)
        for ins in insns
        for m in [re.match(r"^add\s+sp,\s*sp,\s*#(0x[0-9a-fA-F]+|\d+)$", ins.text)]
        if m
    ]
    if subs != [0x310]:
        errs.append(f"{stub_name}: expected sub sp, sp, #0x310 (1x), got {[hex(x) for x in subs]}")
    if adds != [0x310] * expected_exits:
        errs.append(
            f"{stub_name}: expected add sp, sp, #0x310 ({expected_exits}x), got {[hex(x) for x in adds]}"
        )

    q_save: Dict[str, int] = {}
    q_rest: Dict[str, List[int]] = {}
    x_save: Dict[str, Set[int]] = {}
    x_rest: Dict[str, List[int]] = {}
    for ins in insns:
        ms = re.match(r"^stp\s+([qx]\d+),\s*([qx]\d+),\s*\[sp(?:,\s*#(0x[0-9a-fA-F]+|\d+))?\]$", ins.text)
        if ms:
            r1, r2 = ms.group(1), ms.group(2)
            off = int(ms.group(3), 0) if ms.group(3) else 0
            if r1.startswith("q"):
                q_save[r1] = off
                q_save[r2] = off + 16
            else:
                x_save.setdefault(r1, set()).add(off)
                x_save.setdefault(r2, set()).add(off + 8)
            continue
        mr = re.match(r"^ldp\s+([qx]\d+),\s*([qx]\d+),\s*\[sp(?:,\s*#(0x[0-9a-fA-F]+|\d+))?\]$", ins.text)
        if mr:
            r1, r2 = mr.group(1), mr.group(2)
            off = int(mr.group(3), 0) if mr.group(3) else 0
            if r1.startswith("q"):
                q_rest.setdefault(r1, []).append(off)
                q_rest.setdefault(r2, []).append(off + 16)
            else:
                x_rest.setdefault(r1, []).append(off)
                x_rest.setdefault(r2, []).append(off + 8)
            continue
        m1 = re.match(r"^ldr\s+(x\d+),\s*\[sp(?:,\s*#(0x[0-9a-fA-F]+|\d+))?\]$", ins.text)
        if m1:
            r1 = m1.group(1)
            off = int(m1.group(2), 0) if m1.group(2) else 0
            x_rest.setdefault(r1, []).append(off)

    for k in range(32):
        reg = f"q{k}"
        exp_off = 0x110 + k * 16
        if q_save.get(reg) != exp_off:
            errs.append(f"{stub_name}: {reg} save offset mismatch: {q_save.get(reg)} != {hex(exp_off)}")
        if q_rest.get(reg) != [exp_off] * expected_exits:
            errs.append(f"{stub_name}: {reg} restore mismatch: {q_rest.get(reg)}")

    for k in range(31):
        reg = f"x{k}"
        if os_name == "darwin" and reg == "x18":
            if reg in x_rest:
                errs.append(f"{stub_name}: Darwin ABI violation: platform register x18 restored ({x_rest[reg]})")
            continue
        if reg == "x29":
            if 0 not in x_save.get(reg, set()) or x_rest.get(reg, []).count(0) < expected_exits:
                errs.append(f"{stub_name}: x29 frame slot [sp, #0] save/restore mismatch")
            continue
        if reg == "x30":
            if 8 not in x_save.get(reg, set()) or x_rest.get(reg, []).count(8) < expected_exits:
                errs.append(f"{stub_name}: x30 LR slot [sp, #8] save/restore mismatch")
            continue
        exp_off = 0x10 + k * 8
        if exp_off not in x_save.get(reg, set()):
            errs.append(f"{stub_name}: missing save {reg} at [sp, #{hex(exp_off)}]")
        if x_rest.get(reg, []).count(exp_off) < expected_exits:
            errs.append(f"{stub_name}: missing restore {reg} from [sp, #{hex(exp_off)}] ({expected_exits}x)")

    return errs


def check_darwin_a64_x18_immutable(insns: Sequence[Insn]) -> List[str]:
    """On Apple Darwin arm64, x18 is platform-reserved and must NEVER be written/restored."""
    errs: List[str] = []
    for ins in insns:
        m = re.match(r"^(ldp|ldr|ldur|mov|add|sub|orr|and|eor|adr|adrp)\s+([^,]+)(?:,\s*([^,]+))?", ins.text)
        if not m:
            continue
        mnem = m.group(1)
        op1 = m.group(2).strip()
        op2 = (m.group(3) or "").strip()
        if mnem == "ldp":
            if op1 in ("x18", "w18") or op2 in ("x18", "w18"):
                errs.append(f"<{ins.sym}> @ 0x{ins.addr:x}: {ins.text}")
        elif op1 in ("x18", "w18"):
            errs.append(f"<{ins.sym}> @ 0x{ins.addr:x}: {ins.text}")
    return errs


def check_zero_sp_deltas(arch: str, insns: Sequence[Insn]) -> List[str]:
    """Detect zero-delta stack-frame adjustments (symptom of macro arg / .equ expansion to 0)."""
    errs: List[str] = []
    for ins in insns:
        if arch == "x86_64":
            if re.match(r"^(sub|add)q\s+\$0x0,\s*%rsp$", ins.text):
                errs.append(f"<{ins.sym}> @ 0x{ins.addr:x}: {ins.text}")
        else:
            if re.match(r"^(sub|add)\s+sp,\s*sp,\s*#0(?:x0)?\b", ins.text):
                errs.append(f"<{ins.sym}> @ 0x{ins.addr:x}: {ins.text}")
    return errs


def check_source_macros_and_aligns(
    rt_root: Path,
    extra_text_override: Optional[Tuple[str, str]] = None,
) -> Tuple[List[str], Dict[str, int]]:
    """Source-level guard across ALL rt_asm/*.cj and cjcj_abi_bridge.S:
    1. Zero `$[0-9]` or `$n` inside parameterless Darwin `.macro` blocks.
    2. Zero `.align N` (N > 6) power-of-2 blowups anywhere (critical on Mach-O / AArch64).
    """
    asm_dir = rt_root / "packages/rt_asm/src/asm"
    files = sorted(asm_dir.glob("*.cj")) + [rt_root / "src/cjcj_abi_bridge.S"]
    errors: List[str] = []
    stats = {
        "files_scanned": 0,
        "darwin_parameterless_macros": 0,
        "darwin_parameterized_macros": 0,
        "align_directives": 0,
    }

    for path in files:
        rel = str(path.relative_to(rt_root))
        if extra_text_override and extra_text_override[0] == rel:
            txt = extra_text_override[1]
        else:
            txt = path.read_text(encoding="utf-8")
        stats["files_scanned"] += 1
        is_darwin = (
            "darwin" in path.name
            or path.name in ("00_x86_64.cj", "x86_64.cj", "cpu_gate_x86_64.cj", "rt_stubs_x86_64.cj", "aarch64.cj", "rt_stubs_aarch64.cj")
        )
        in_macro: Optional[str] = None
        macro_params: List[str] = []

        for lineno, line in enumerate(txt.splitlines(), 1):
            code = re.sub(r"//.*$", "", line)
            # Check .align N anywhere
            ma = re.match(r"^\s*\.align\s+(\S+)", code)
            if ma:
                stats["align_directives"] += 1
                val_s = ma.group(1).rstrip(",")
                try:
                    val = int(val_s, 0)
                except ValueError:
                    val = 999
                if val > 6:
                    errors.append(
                        f"{rel}:{lineno}: forbidden `.align {val_s}` (N>6 risks 2^N blowup on Mach-O/AArch64; use .p2align)"
                    )

            mm = re.match(r"^\s*\.macro\s+([A-Za-z0-9_]+)(.*)$", code)
            if mm:
                in_macro = mm.group(1)
                rest = re.sub(r"[#;].*$", "", mm.group(2)).strip()
                macro_params = [x.strip() for x in re.split(r"[,\s]+", rest) if x.strip()] if rest else []
                if is_darwin:
                    if not macro_params:
                        stats["darwin_parameterless_macros"] += 1
                    else:
                        stats["darwin_parameterized_macros"] += 1
                continue
            if in_macro and re.match(r"^\s*\.endm\b", code):
                in_macro = None
                macro_params = []
                continue
            if in_macro and is_darwin and not macro_params:
                # Parameterless Darwin .macro uses Mach-O positional $0..$9 / $n expansion!
                code_no_semi = re.sub(r";.*$", "", code)
                hits = re.findall(r"\$(?:[0-9]+|n)\b", code_no_semi)
                if hits:
                    errors.append(
                        f"{rel}:{lineno}: forbidden {hits} inside parameterless Darwin "
                        f"`.macro {in_macro}` (Mach-O expands $0..$9/$n as macro args): {line.strip()}"
                    )
    return errors, stats


def audit_single_unit(
    clang: str,
    llvm_objdump: str,
    llvm_nm: str,
    rt_root: Path,
    sched_equ: str,
    target: TargetSpec,
    unit: UnitSpec,
    tmp_dir: Path,
) -> UnitAuditResult:
    res = UnitAuditResult(
        triple=target.triple,
        arch=target.arch,
        os_name=target.os_name,
        rel_path=unit.rel_path,
    )
    src_file = rt_root / unit.rel_path
    if not src_file.is_file():
        res.errors.append(f"Missing source file: {src_file}")
        return res

    safe_name = f"{target.triple}__{unit.rel_path.replace('/', '_')}"
    out_obj = tmp_dir / f"{safe_name}.o"

    try:
        if unit.rel_path.endswith(".S"):
            assemble_unit(clang, target.triple, target.clang_flags, src_file, out_obj)
        elif unit.runtime_ir == "bounds":
            ir_text = extract_native_ir_partition(rt_root, "bounds")
            ll_path = tmp_dir / f"{safe_name}.ll"
            ll_path.write_text(ir_text, encoding="utf-8")
            assemble_unit(clang, target.triple, target.clang_flags, ll_path, out_obj, is_ir=True)
        else:
            asm_dir = rt_root / "packages/rt_asm/src/asm"
            body = extract_global_asm(src_file, target.arch, target.os_name)
            if not body.strip():
                res.errors.append(f"Empty globalAsm extraction for {unit.rel_path} ({target.arch}/{target.os_name})")
                return res
            asm_text = ""
            if unit.need_layout:
                ctx_asm = extract_global_asm(asm_dir / "00_context.cj", target.arch, target.os_name)
                asm_text += sched_equ + ctx_asm
            if unit.need_x64_vocab:
                vocab_asm = extract_global_asm(asm_dir / "00_x86_64.cj", target.arch, target.os_name)
                asm_text += vocab_asm
            if unit.need_bindings:
                asm_text += ".equ .Ldirect_throw, 1\n"
                bound_syms = set(re.findall(r"\.LMCC_[A-Za-z0-9_]+", body))
                # C2RStubs expands each bare name into a local MCC binding.
                for group in re.findall(r"^\s*C2RStubs\s+[01],\s*(.+)$", body, re.M):
                    for name in group.split(","):
                        if re.fullmatch(r"\w+", name.strip()):
                            bound_syms.add(".LMCC_" + name.strip())
                if target.arch == "aarch64":
                    for m_a64 in re.finditer(r"(?:C2RStub\s+[A-Za-z0-9_]+,\s*|A64CallRt\s+)(MCC_[A-Za-z0-9_]+)", body):
                        bound_syms.add(".L" + m_a64.group(1))
                for sym in sorted(bound_syms):
                    asm_text += f".set {sym}, {sym[2:]}\n"
            asm_text += body
            asm_text = apply_global_asm_darwin_lowering(
                asm_text, target.arch, target.os_name, unit.need_x64_vocab
            )
            if unit.runtime_ir:
                ir_part = extract_native_ir_partition(rt_root, unit.runtime_ir)
                ll_text = asm_to_ll_module_asm(asm_text) + "\n" + ir_part + "\n"
                ll_path = tmp_dir / f"{safe_name}.ll"
                ll_path.write_text(ll_text, encoding="utf-8")
                extra_flags = list(target.clang_flags)
                if target.arch == "aarch64":
                    extra_flags.append("-mno-outline-atomics")
                assemble_unit(clang, target.triple, extra_flags, ll_path, out_obj, is_ir=True)
            else:
                s_path = tmp_dir / f"{safe_name}.s"
                s_path.write_text(asm_text, encoding="utf-8")
                assemble_unit(clang, target.triple, target.clang_flags, s_path, out_obj)
    except Exception as exc:
        res.errors.append(str(exc))
        return res

    res.obj_size = out_obj.stat().st_size
    obj_fmt, insns, relocs = parse_objdump_dis(llvm_objdump, out_obj, target.arch)
    nm_syms = parse_nm_symbols(llvm_nm, out_obj)
    secs = parse_section_sizes(llvm_objdump, out_obj)

    res.obj_format = obj_fmt
    res.insn_count = len(insns)
    res.symbol_count = len(nm_syms)
    res.reloc_count = len(relocs)

    # Verify real object format and non-zero code emission
    if target.obj_format_substr not in obj_fmt.lower():
        res.errors.append(
            f"Unexpected object format '{obj_fmt}', expected substring '{target.obj_format_substr}'"
        )
    if unit.expect_code and res.insn_count == 0:
        res.errors.append(f"Zero disassembled instructions in code-bearing unit {unit.rel_path}")

    # Verify no .align power-of-2 blowup in any TEXT section (limit: 128 KiB per unit)
    for sec_name, sec_size, sec_type in secs:
        if "TEXT" in sec_type:
            res.max_text_sec_size = max(res.max_text_sec_size, sec_size)
            if sec_size > 131072:
                res.errors.append(
                    f"Section {sec_name} size 0x{sec_size:x} ({sec_size}B) exceeds 128KiB blowup guard"
                )

    # Gate 1: Zero unintended x86_64 absolute-address SIB-disp32 operands
    if target.arch == "x86_64":
        sib_hits = find_x86_sib_abs_operands(insns)
        if sib_hits:
            res.errors.extend([f"SIB-disp32 absolute memory operand: {h}" for h in sib_hits[:10]])
        else:
            res.checks.append(f"x86_64_zero_sib_abs({res.insn_count} insns)")

    # Gate 1b: Zero non-PIC relocations in PIC ELF/Mach-O text sections
    bad_relocs = check_pic_relocs(target.triple, relocs)
    if bad_relocs:
        res.errors.extend([f"Non-PIC text relocation: {b}" for b in bad_relocs[:10]])

    # Gate 1c: Zero zero-delta SP adjustments
    zero_sp = check_zero_sp_deltas(target.arch, insns)
    if zero_sp:
        res.errors.extend([f"Zero SP delta: {z}" for z in zero_sp[:10]])

    # Gate 2a: Darwin AArch64 platform register x18 immutability across ALL functions
    if target.triple == "aarch64-apple-darwin":
        x18_hits = check_darwin_a64_x18_immutable(insns)
        if x18_hits:
            res.errors.extend([f"Darwin arm64 x18 write violation: {h}" for h in x18_hits[:10]])
        else:
            res.checks.append("darwin_a64_x18_immutable")

    # Gate 2d: Verify shared LLVM IR atomics_and_hooks.ll symbols are emitted on all 5 native targets
    if unit.runtime_ir in ("elf", "darwin", "coff"):
        pfx = "_" if target.os_name == "darwin" else ""
        defined = {name for _, _, name in nm_syms}
        for req_sym in (
            f"{pfx}cj_atomic_load_u64",
            f"{pfx}cj_atomic_store_u64",
            f"{pfx}cj_atomic_cas_u64",
            f"{pfx}__atomic_load_8",
            f"{pfx}__atomic_store_8",
        ):
            if req_sym not in defined:
                res.errors.append(f"Missing lowered IR symbol {req_sym} from atomics_and_hooks.ll in {unit.rel_path}")
        if not any("Missing lowered IR symbol" in e for e in res.errors):
            res.checks.append("atomics_and_hooks_ir_lowered")

    # Gate 2b: Exact stack-frame immediate symmetry + GPR/vector pairing in Safepoint / ReturnSafepoint / StackGrowStub
    base = Path(unit.rel_path).name
    if base in ("rt_stubs_x86_64.cj", "rt_stubs_aarch64.cj", "x86_64_win.cj"):
        pfx = "_" if target.os_name == "darwin" else ""
        stub_specs = [
            (f"{pfx}CJ_MCC_HandleSafepoint", False),
            (f"{pfx}CJ_MCC_HandleReturnSafepoint", False),
            (f"{pfx}CJ_MCC_StackGrowStub", True),
        ]
        for sym_name, is_sg in stub_specs:
            fn_insns = slice_function_by_nm(sym_name, nm_syms, insns)
            if target.arch == "x86_64" and target.os_name in ("darwin", "linux"):
                errs = verify_x64_sysv_allregs_stub(sym_name, fn_insns, is_sg, target.os_name)
            elif target.arch == "x86_64" and target.os_name == "windows":
                errs = verify_x64_win_allregs_stub(sym_name, fn_insns, is_sg)
            else:
                errs = verify_a64_allregs_stub(sym_name, fn_insns, is_sg, target.os_name)
            if errs:
                res.errors.extend(errs)
            else:
                res.checks.append(f"allregs_symmetry:{sym_name}")

        # Gate 2c: CalleeSaved & LocalRegion stub spot-check (exact stack delta symmetry)
        for sample_sym, exp_delta in (
            (f"{pfx}CJ_MCC_NewObject", 0x40 if target.arch == "x86_64" and target.os_name != "windows" else (0x60 if target.os_name == "windows" else 0x70)),
            (f"{pfx}CJ_MCC_StartLocalRegion", 0x40 if target.arch == "x86_64" and target.os_name != "windows" else (0x60 if target.os_name == "windows" else 0x70)),
        ):
            fn_insns = slice_function_by_nm(sample_sym, nm_syms, insns)
            if not fn_insns:
                res.errors.append(f"Missing expected stub {sample_sym} in {base}")
                continue
            if target.arch == "x86_64" and target.os_name != "windows":
                s_ok = any(ins.text == f"subq\t$0x{exp_delta:x}, %rsp" for ins in fn_insns)
                a_ok = any(ins.text == f"addq\t$0x{exp_delta:x}, %rsp" for ins in fn_insns)
                if not (s_ok and a_ok):
                    res.errors.append(f"{sample_sym}: missing balanced subq/addq $0x{exp_delta:x}, %rsp")
                else:
                    res.checks.append(f"c2r_symmetry:{sample_sym}")
            elif target.os_name == "windows":
                s_ok = any(ins.text == f"subq\t$0x{exp_delta:x}, %rsp" for ins in fn_insns)
                l_ok = any(re.match(r"^leaq\s+(?:0x0)?\(%rbp\),\s*%rsp$", ins.text) for ins in fn_insns)
                if not (s_ok and l_ok):
                    res.errors.append(f"{sample_sym}: missing Win64 subq $0x{exp_delta:x}, %rsp + leaq (%rbp), %rsp")
                else:
                    res.checks.append(f"c2r_symmetry:{sample_sym}")
            else:
                pre_ok = any(re.search(rf"\[sp,\s*#-0x{exp_delta:x}\]!", ins.text) for ins in fn_insns)
                post_ok = any(re.search(rf"\[sp\],\s*#0x{exp_delta:x}$", ins.text) for ins in fn_insns)
                if not (pre_ok and post_ok):
                    res.errors.append(f"{sample_sym}: missing balanced AArch64 [sp, #-0x{exp_delta:x}]! / [sp], #0x{exp_delta:x}")
                else:
                    res.checks.append(f"c2r_symmetry:{sample_sym}")

    return res


def run_negative_controls(
    clang: str,
    llvm_objdump: str,
    llvm_nm: str,
    rt_root: Path,
    sched_equ: str,
    tmp_dir: Path,
) -> Tuple[List[str], List[str]]:
    """Run adversarial negative controls (mutated sources assembled through real clang MC)
    to prove every binary & source gate genuinely rejects real defects.
    """
    passed: List[str] = []
    errors: List[str] = []

    asm_dir = rt_root / "packages/rt_asm/src/asm"
    x64_stubs_src = (asm_dir / "rt_stubs_x86_64.cj").read_text(encoding="utf-8")
    a64_stubs_src = (asm_dir / "rt_stubs_aarch64.cj").read_text(encoding="utf-8")
    ctx_x64 = extract_global_asm(asm_dir / "00_context.cj", "x86_64", "darwin")
    vocab_x64 = extract_global_asm(asm_dir / "00_x86_64.cj", "x86_64", "darwin")
    ctx_a64 = extract_global_asm(asm_dir / "00_context.cj", "aarch64", "darwin")

    def build_darwin_x64(mut_src: str, tag: str) -> Tuple[List[Insn], List[Tuple[int, str, str]]]:
        f = tmp_dir / f"{tag}_rt_stubs_x86_64.cj"
        f.write_text(mut_src, encoding="utf-8")
        asm_text = sched_equ + ctx_x64 + vocab_x64 + extract_global_asm(f, "x86_64", "darwin")
        asm_text = apply_global_asm_darwin_lowering(asm_text, "x86_64", "darwin", True)
        s = tmp_dir / f"{tag}.s"
        o = tmp_dir / f"{tag}.o"
        s.write_text(asm_text, encoding="utf-8")
        assemble_unit(clang, "x86_64-apple-darwin", ("-mmacosx-version-min=12.0",), s, o)
        _, insns, _ = parse_objdump_dis(llvm_objdump, o, "x86_64")
        nm = parse_nm_symbols(llvm_nm, o)
        return insns, nm

    # -------------------------------------------------------------------------
    # Negative Control 1: Exact `$264 -> 0x40` Darwin parameterless-macro bug
    # Inject a parameterless `.macro BadSub` containing `subq $264, %rsp` into
    # unified `rt_stubs_x86_64.cj` and assemble for `x86_64-apple-darwin`,
    # proving LLVM MC emits `48 2b 24 25 40 00 00 00` AND both gates catch it!
    # -------------------------------------------------------------------------
    mut1_cj = x64_stubs_src.replace(
        ".macro EnterStubFrame prefix",
        ".macro MutBadSub\n    subq    $264, %rsp\n.endm\n.macro EnterStubFrame prefix",
        1,
    ).replace(
        "    subq    $.LSTUB_VECTOR_BYTES, %rsp",
        "    MutBadSub",
        1,
    )
    if mut1_cj == x64_stubs_src:
        errors.append("NC1 setup failed: could not locate subq $.LSTUB_VECTOR_BYTES in rt_stubs_x86_64.cj")
    else:
        src_errs, _ = check_source_macros_and_aligns(
            rt_root, extra_text_override=("packages/rt_asm/src/asm/rt_stubs_x86_64.cj", mut1_cj)
        )
        if not any("$264" in e and "MutBadSub" in e for e in src_errs):
            errors.append(f"NC1a FAILED: source macro scanner missed $264 mutant: {src_errs}")
        else:
            passed.append("NC1a: source scanner caught $264 in parameterless Darwin .macro MutBadSub")

        mut1_insns, mut1_nm = build_darwin_x64(mut1_cj, "nc1")
        exact_bytes_found = any(
            ins.raw == "48 2b 24 25 40 00 00 00" and "0x40" in ins.text
            for ins in mut1_insns
        )
        sib_hits = find_x86_sib_abs_operands(mut1_insns)
        sym_errs = verify_x64_sysv_allregs_stub(
            "_CJ_MCC_HandleSafepoint",
            slice_function_by_nm("_CJ_MCC_HandleSafepoint", mut1_nm, mut1_insns),
            is_stack_grow=False,
            os_name="darwin",
        )
        if not exact_bytes_found:
            errors.append("NC1b FAILED: clang did not emit expected `48 2b 24 25 40 00 00 00`")
        elif not any("48 2b 24 25 40 00 00 00" in h for h in sib_hits):
            errors.append(f"NC1b FAILED: binary SIB-disp32 checker missed `48 2b 24 25 40 00 00 00` (hits={sib_hits})")
        elif not sym_errs:
            errors.append("NC1b FAILED: stack-frame symmetry checker did not fail on mutated stub")
        else:
            passed.append(
                f"NC1b: binary checker caught exact `48 2b 24 25 40 00 00 00` (`subq 0x40, %rsp`) "
                f"({len(sib_hits)} SIB-abs hits + symmetry rejection)"
            )

    # -------------------------------------------------------------------------
    # Negative Control 2: Asymmetric stack-frame immediate (`subq $0x108` vs `addq $0x100`)
    # -------------------------------------------------------------------------
    mut2_cj = x64_stubs_src.replace(
        "    StubXMMs 0\n    addq    $.LSTUB_VECTOR_BYTES, %rsp\n    .irp r, rax, r14, r13, r12, r11, r10, r9, r8, rsp,",
        "    StubXMMs 0\n    .equ .LMUT_BAD_BYTES, 256\n    addq    $.LMUT_BAD_BYTES, %rsp\n    .irp r, rax, r14, r13, r12, r11, r10, r9, r8, rsp,",
        1,
    )
    assert mut2_cj != x64_stubs_src, "NC2 mutation did not apply"
    mut2_insns, mut2_nm = build_darwin_x64(mut2_cj, "nc2")
    nc2_errs = verify_x64_sysv_allregs_stub(
        "_CJ_MCC_HandleSafepoint",
        slice_function_by_nm("_CJ_MCC_HandleSafepoint", mut2_nm, mut2_insns),
        is_stack_grow=False,
        os_name="darwin",
    )
    if any("0x100" in e for e in nc2_errs):
        passed.append("NC2: stack-frame symmetry checker caught subq $0x108 vs addq $0x100 mismatch")
    else:
        errors.append(f"NC2 FAILED: symmetry checker missed 0x108 vs 0x100 mismatch: {nc2_errs}")

    # -------------------------------------------------------------------------
    # Negative Control 3: GPR pop mismatch in SafepointStub
    # -------------------------------------------------------------------------
    mut3_cj = x64_stubs_src.replace(
        ".irp r, rax, r14, r13, r12, r11, r10, r9, r8, rsp,",
        ".irp r, rax, r13, r13, r12, r11, r10, r9, r8, rsp,",
        1,
    )
    assert mut3_cj != x64_stubs_src, "NC3 mutation did not apply"
    mut3_insns, mut3_nm = build_darwin_x64(mut3_cj, "nc3")
    nc3_errs = verify_x64_sysv_allregs_stub(
        "_CJ_MCC_HandleSafepoint",
        slice_function_by_nm("_CJ_MCC_HandleSafepoint", mut3_nm, mut3_insns),
        is_stack_grow=False,
        os_name="darwin",
    )
    if any("GPR pop sequence mismatch" in e for e in nc3_errs):
        passed.append("NC3: GPR pairing checker caught popq %r14 -> popq %r13 mismatch")
    else:
        errors.append(f"NC3 FAILED: GPR pairing checker missed pop mismatch: {nc3_errs}")

    # -------------------------------------------------------------------------
    # Negative Control 4: Darwin AArch64 x18 restore + `.align 16` power-of-2 blowup
    # -------------------------------------------------------------------------
    mut4_cj = a64_stubs_src.replace(
        "    ldr     x19, [sp, #0xa8]",
        "    ldp     x18, x19, [sp, #0xa0]",
        1,
    )
    assert mut4_cj != a64_stubs_src, "NC4 mutation did not apply"
    mut4_cj_file = tmp_dir / "nc4_rt_stubs_aarch64.cj"
    mut4_cj_file.write_text(mut4_cj, encoding="utf-8")
    mut4_s = tmp_dir / "nc4.s"
    mut4_o = tmp_dir / "nc4.o"
    mut4_asm = sched_equ + ctx_a64 + extract_global_asm(mut4_cj_file, "aarch64", "darwin")
    mut4_asm = apply_global_asm_darwin_lowering(mut4_asm, "aarch64", "darwin", False)
    mut4_s.write_text(mut4_asm, encoding="utf-8")
    assemble_unit(clang, "aarch64-apple-darwin", ("-mmacosx-version-min=12.0",), mut4_s, mut4_o)
    _, mut4_insns, _ = parse_objdump_dis(llvm_objdump, mut4_o, "aarch64")
    nc4_x18 = check_darwin_a64_x18_immutable(mut4_insns)
    if nc4_x18:
        passed.append(f"NC4a: Darwin AArch64 x18 guard caught `ldp x18, x19` clobber ({len(nc4_x18)} hits)")
    else:
        errors.append("NC4a FAILED: Darwin AArch64 x18 guard missed `ldp x18, x19` mutant")

    # NC4b: `.align 16` power-of-2 blowup on Mach-O AArch64 (emits 2^16 = 65536B alignment!)
    mut4b_s = tmp_dir / "nc4b_align.s"
    mut4b_o = tmp_dir / "nc4b_align.o"
    mut4b_s.write_text(
        ".section __TEXT,__text,regular,pure_instructions\n"
        "_f1:\n  ret\n"
        ".align 16\n"
        "_f2:\n  ret\n"
        ".align 16\n"
        "_f3:\n  ret\n",
        encoding="utf-8",
    )
    assemble_unit(clang, "aarch64-apple-darwin", ("-mmacosx-version-min=12.0",), mut4b_s, mut4b_o)
    nc4b_secs = parse_section_sizes(llvm_objdump, mut4b_o)
    text_sz = max((sz for _, sz, tp in nc4b_secs if "TEXT" in tp), default=0)
    src_align_errs, _ = check_source_macros_and_aligns(
        rt_root,
        extra_text_override=("packages/rt_asm/src/asm/rt_stubs_aarch64.cj", a64_stubs_src + "\n    .align 16\n"),
    )
    if text_sz >= 0x20000 and any(".align 16" in e for e in src_align_errs):
        passed.append(
            f"NC4b: `.align 16` Mach-O AArch64 blowup proven (section grew to 0x{text_sz:x}B = {text_sz}B) "
            f"& caught by source+binary guards"
        )
    else:
        errors.append(f"NC4b FAILED: text_sz={text_sz}, src_align_errs={src_align_errs}")

    return passed, errors


def check_anchors(rt_root: Path) -> Tuple[int, int, List[str]]:
    anchors_path = HERE / "anchors.json"
    data = json.loads(anchors_path.read_text(encoding="utf-8"))
    errs: List[str] = []
    if data.get("repo") != "cjcj-runtime":
        errs.append(f"anchors.json repo must be 'cjcj-runtime', got {data.get('repo')!r}")
    anchors = data.get("anchors", [])
    sym_total = 0
    for entry in anchors:
        if entry.get("repo") != "cjcj-runtime":
            errs.append(f"Anchor entry {entry.get('file')} repo != 'cjcj-runtime'")
        fpath = rt_root / entry["file"]
        if not fpath.is_file():
            errs.append(f"Missing anchored file: {fpath}")
            continue
        txt = fpath.read_text(encoding="utf-8")
        for sym in entry.get("symbols", []):
            sym_total += 1
            if sym not in txt:
                errs.append(f"Anchor symbol {sym!r} not found in {entry['file']}")
    return len(anchors), sym_total, errs


def check_full_file_coverage(rt_root: Path) -> List[str]:
    """Ensure EVERY active `.cj` file in packages/rt_asm/src/asm/*.cj is covered."""
    asm_dir = rt_root / "packages/rt_asm/src/asm"
    disk_files = {f"packages/rt_asm/src/asm/{p.name}" for p in asm_dir.glob("*.cj")}
    covered = {"packages/rt_asm/src/asm/00_context.cj", "packages/rt_asm/src/asm/00_x86_64.cj"}
    for t in TARGETS:
        for u in t.units:
            covered.add(u.rel_path)
    missing = sorted(disk_files - covered)
    return [f"Uncovered assembly file in packages/rt_asm/src/asm/: {m}" for m in missing]


def main() -> int:
    t0 = time.monotonic()
    ap = argparse.ArgumentParser(description="Target-MC Binary Lowering Verification Suite")
    ap.add_argument(
        "--rt",
        default=os.environ.get("RT_ROOT", DEFAULT_RT),
        help="Path to cjcj-runtime checkout (or set RT_ROOT)",
    )
    args = ap.parse_args()
    rt_root = Path(args.rt).resolve()

    if not rt_root.is_dir():
        print(f"FAIL: runtime root does not exist: {rt_root}", file=sys.stderr)
        return 1

    clang = find_tool("clang")
    llvm_objdump = find_tool("llvm-objdump")
    llvm_nm = find_tool("llvm-nm")

    all_errors: List[str] = []

    print("=" * 78)
    print("  Target-MC Binary Lowering Verification Suite (cjcj-runtime)")
    print(f"  RT_ROOT : {rt_root}")
    print(f"  CLANG   : {clang}")
    print("=" * 78)

    # Step 1: Anchor & complete file coverage check
    n_files, n_syms, anchor_errs = check_anchors(rt_root)
    cov_errs = check_full_file_coverage(rt_root)
    all_errors.extend(anchor_errs)
    all_errors.extend(cov_errs)
    print(f"[1/4] Anchors & file coverage: {n_files} files, {n_syms} symbols, errors={len(anchor_errs) + len(cov_errs)}")

    # Step 2: Source macro & .align scan across ALL rt_asm/*.cj + cjcj_abi_bridge.S
    src_errs, src_stats = check_source_macros_and_aligns(rt_root)
    all_errors.extend(src_errs)
    print(
        f"[2/4] Source macro/.align audit: {src_stats['files_scanned']} files, "
        f"darwin_paramless_macros={src_stats['darwin_parameterless_macros']}, "
        f"darwin_param_macros={src_stats['darwin_parameterized_macros']}, "
        f"align_directives={src_stats['align_directives']}, errors={len(src_errs)}"
    )

    # Step 3: Real clang MC assembly + llvm-objdump/llvm-nm binary audit across ALL 5 targets
    sched_equ = parse_sched_offsets(rt_root)
    jobs: List[Tuple[TargetSpec, UnitSpec]] = [
        (target, unit) for target in TARGETS for unit in target.units
    ]

    with tempfile.TemporaryDirectory(prefix="rt_asm_mc_") as td:
        tmp_dir = Path(td)
        with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as pool:
            futs = [
                pool.submit(
                    audit_single_unit,
                    clang,
                    llvm_objdump,
                    llvm_nm,
                    rt_root,
                    sched_equ,
                    target,
                    unit,
                    tmp_dir,
                )
                for target, unit in jobs
            ]
            results = [f.result() for f in futs]

        total_insns = 0
        print(f"[3/4] Real LLVM MC binary lowering across {len(TARGETS)} targets ({len(results)} units):")
        by_target: Dict[str, List[UnitAuditResult]] = {}
        for r in results:
            by_target.setdefault(r.triple, []).append(r)
        for t in TARGETS:
            t_res = by_target[t.triple]
            t_insns = sum(r.insn_count for r in t_res)
            t_errs = sum(len(r.errors) for r in t_res)
            total_insns += t_insns
            status = "PASS" if t_errs == 0 else "FAIL"
            print(
                f"  - {t.triple:26s} [{status}] units={len(t_res)} insns={t_insns:5d} "
                f"fmt={t_res[0].obj_format}"
            )
            for r in t_res:
                if r.errors:
                    for e in r.errors:
                        all_errors.append(f"[{r.triple} {r.rel_path}] {e}")
        print(f"  Total lowered & verified instructions: {total_insns}")

        # Step 4: Adversarial negative controls
        nc_passed, nc_errors = run_negative_controls(
            clang, llvm_objdump, llvm_nm, rt_root, sched_equ, tmp_dir
        )
        all_errors.extend(nc_errors)
        print(f"[4/4] Negative controls ({len(nc_passed)} passed, {len(nc_errors)} failed):")
        for p in nc_passed:
            print(f"  - PASS: {p}")

    elapsed = time.monotonic() - t0
    if all_errors:
        print("\nFAILURES:", file=sys.stderr)
        for e in all_errors:
            print(f"  * {e}", file=sys.stderr)
        print(f"\nRESULT: FAIL ({len(all_errors)} errors) in {elapsed:.2f}s", file=sys.stderr)
        return 1

    print(f"\nRESULT: PASS (all 5 targets, {len(results)} units, {total_insns} insns, {len(nc_passed)} negative controls) in {elapsed:.2f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
