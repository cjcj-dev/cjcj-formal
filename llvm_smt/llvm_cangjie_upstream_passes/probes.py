"""Live opt / llc / llvm-readobj probes and compiler negative controls for source checks."""
import re
import subprocess
import tempfile
from pathlib import Path


def _require(cond, msg):
    if not cond:
        raise ValueError(msg)


def _run(cmd, ir_text=None, expect_ok=True):
    proc = subprocess.run(
        cmd,
        input=ir_text,
        text=True,
        capture_output=True,
        check=False,
    )
    if expect_ok and proc.returncode != 0:
        raise RuntimeError(
            f"command failed (rc={proc.returncode}): {' '.join(map(str, cmd))}\n"
            f"stdout:\n{proc.stdout[:1200]}\nstderr:\n{proc.stderr[:1200]}"
        )
    if not expect_ok and proc.returncode == 0:
        raise ValueError(
            f"negative control unexpectedly succeeded: {' '.join(map(str, cmd))}\n"
            f"stdout:\n{proc.stdout[:800]}"
        )
    return proc


def _probe_roots(here, llc):
    ir = (here / "roots.ll").read_text()
    for triple, ret_poll, ret_reg in (
        ("x86_64-unknown-linux-gnu", ("cmpq\t48(%r15), %rsp", "ja\t.Lcj_return_slow"), "rax"),
        ("aarch64-unknown-linux-gnu", ("ldr\tx16, [x28, #48]", "b.ls\t.Lcj_return_ok"), "x0"),
    ):
        asm = _run([llc, f"-mtriple={triple}", "-O2", "-filetype=asm", "-o", "-"], ir).stdout
        _require("cjmeta_stackmap" in asm, f"roots.ll ({triple}) missing cjmeta_stackmap")
        _require("DerivedInfoNums: 1" in asm, f"roots.ll ({triple}) missing derived pointer entry")
        for pat in ret_poll:
            _require(pat in asm, f"roots.ll ({triple}) missing return poll `{pat}`")
        _require(re.search(rf"#Idx\[\d+\]:.*\b{ret_reg}\b", asm),
                 f"roots.ll ({triple}) missing return root register `{ret_reg}`")


def _probe_mixed_stackmaps(here, llc, readobj):
    ir = (here / "mixed.ll").read_text()
    with tempfile.TemporaryDirectory(prefix="formal_mixed_") as td:
        for triple in ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu"):
            asm = _run([llc, f"-mtriple={triple}", "-O2", "-filetype=asm", "-o", "-"], ir).stdout
            _require(".section\t.llvm_stackmaps" in asm, f"mixed.ll ({triple}) missing .llvm_stackmaps")
            _require("cjmeta_stackmap" in asm, f"mixed.ll ({triple}) missing cjmeta_stackmap")
            _require("#StackmapFormatType: compressed bit map" in asm,
                     f"mixed.ll ({triple}) did not select compressed bitmap for sparse >1KiB frame")
            _require(".Lstack_map.managed:" in asm, f"mixed.ll ({triple}) missing managed stackmap")
            _require(".Lstack_map.standard:" not in asm,
                     f"mixed.ll ({triple}) leaked standard function into cjmeta_stackmap")

            obj = Path(td) / f"mixed_{triple}.o"
            _run([llc, f"-mtriple={triple}", "-O2", "-filetype=obj", "-o", str(obj)], ir)
            sm = _run([readobj, "--stackmap", str(obj)]).stdout
            _require("LLVM StackMap Version: 3" in sm, f"mixed.ll ({triple}) bad v3 header")
            _require("Num Functions: 1" in sm, f"mixed.ll ({triple}) managed fn leaked into v3 map")
            _require("Num Constants: 1" in sm and "4294967297" in sm,
                     f"mixed.ll ({triple}) missing 64-bit constant pool entry")
            _require("Record ID: 7" in sm, f"mixed.ll ({triple}) missing standard record ID 7")


def _probe_barrier_lowering(llc):
    ir = """\
declare ptr addrspace(1) @llvm.cj.gcread.ref(ptr addrspace(1), ptr addrspace(1))
declare void @llvm.cj.gcwrite.ref(ptr addrspace(1), ptr addrspace(1), ptr addrspace(1), ...)
declare void @safepoint()
declare token @llvm.cj.gc.statepoint(i64, i32, ptr, i32, i32, ...)
declare ptr addrspace(1) @llvm.cj.gc.relocate.p1(token, i32, i32)

define ptr addrspace(1) @read_elision(ptr addrspace(1) %obj) gc "cangjie" {
  %f = getelementptr i8, ptr addrspace(1) %obj, i64 8
  %r1 = call ptr addrspace(1) @llvm.cj.gcread.ref(ptr addrspace(1) %obj, ptr addrspace(1) %f), !cj.heap.slot !0
  %r2 = call ptr addrspace(1) @llvm.cj.gcread.ref(ptr addrspace(1) %obj, ptr addrspace(1) %f), !cj.heap.slot !0
  %sp = call token (i64, i32, ptr, i32, i32, ...) @llvm.cj.gc.statepoint(
      i64 0, i32 0, ptr elementtype(void ()) @safepoint, i32 0, i32 0) ["gc-live"(ptr addrspace(1) %obj)]
  %obj2 = call ptr addrspace(1) @llvm.cj.gc.relocate.p1(token %sp, i32 0, i32 0)
  %f2 = getelementptr i8, ptr addrspace(1) %obj2, i64 8
  %r3 = call ptr addrspace(1) @llvm.cj.gcread.ref(ptr addrspace(1) %obj2, ptr addrspace(1) %f2), !cj.heap.slot !0
  ret ptr addrspace(1) %r3
}

define void @write_barrier(ptr addrspace(1) %obj, ptr addrspace(1) %val) gc "cangjie" {
  %f = getelementptr i8, ptr addrspace(1) %obj, i64 16
  call void (ptr addrspace(1), ptr addrspace(1), ptr addrspace(1), ...) @llvm.cj.gcwrite.ref(
      ptr addrspace(1) %val, ptr addrspace(1) %obj, ptr addrspace(1) %f, i32 1), !cj.heap.slot !0
  ret void
}
!0 = !{}
"""
    out = _run(
        [llc, "-mtriple=x86_64-unknown-linux-gnu", "-O2", "-stop-after=cj-barrier-lowering", "-o", "-"],
        ir,
    ).stdout
    _require("@g_cjFixedLoadShift16 = external global i32" in out, "missing fixed load shift ABI seal")
    _require("@__cj.fixed_load_shift_16.abi" in out and "@llvm.used" in out,
             "ABI seal not pinned in @llvm.used")
    _require("lshr i64" in out and ", 16" in out, "missing 16-bit logical uncolor shift")
    _require("shl i64" in out and ", 16" in out, "missing 16-bit store color shift")
    _require("%cj.loadbadmask = load i64" in out, "missing LoadBadMask check")
    _require("%cj.storebadmask = load i32" in out, "missing StoreBadMask check")
    _require("%cj.storegoodmask = load i64" in out, "missing StoreGoodMask load")
    _require("__cj_store_barrier_medium_slow" in out, "missing outlined store-barrier medium/slow helper")
    # r2 is dominated by r1 with no safepoint (elided), whereas r3 crosses a statepoint (not elided):
    # so read_elision must have exactly 2 slow-path calls (r1 and r3), not 3.
    fn_read = out.split("define ptr addrspace(1) @read_elision")[1].split("define void @write_barrier")[0]
    slow_calls = len(re.findall(r"call ptr addrspace\(1\) @CJ_MCC_LoadBarrierOnOopFieldPreloaded\b", fn_read))
    _require(slow_calls == 2, f"expected 2 load barrier slow calls (r1, r3 with r2 elided), got {slow_calls}")


def _probe_abi_cc_poll_grow(opt, llc):
    # 1. Calling convention alias: cangjiecc parses to CallingConv::CangjieGC and prints cangjiegccc.
    cc_ir = 'define cangjiecc void @cc_alias() gc "cangjie" { ret void }\n'
    printed = _run([opt, "-S", "-o", "-"], cc_ir).stdout
    _require("define cangjiegccc void @cc_alias()" in printed, "cangjiecc did not print as cangjiegccc")

    # 2. Combined stack-check + stack-grow + inline safepoint poll + return poll on x86_64 and AArch64.
    ir = """\
@CJ_MCC_HandleSafepoint.CJStubGV = external global ptr
declare void @CJ_MCC_StackCheck()
declare void @CJ_MCC_HandleSafepoint()
declare void @callee()
declare token @llvm.cj.gc.statepoint(i64, i32, ptr, i32, i32, ...)
declare ptr addrspace(1) @llvm.cj.gc.relocate.p1(token, i32, i32)

define ptr addrspace(1) @poll_and_grow(ptr addrspace(1) %p) "frame-pointer"="all" gc "cangjie" {
  %buf = alloca [64 x i8], align 16
  call token (i64, i32, ptr, i32, i32, ...) @llvm.cj.gc.statepoint(
      i64 5, i32 0, ptr elementtype(void ()) @CJ_MCC_StackCheck, i32 0, i32 0)
  store volatile i8 1, ptr %buf
  %sp = call token (i64, i32, ptr, i32, i32, ...) @llvm.cj.gc.statepoint(
      i64 3, i32 0, ptr elementtype(void ()) @CJ_MCC_HandleSafepoint, i32 0, i32 0) ["gc-live"(ptr addrspace(1) %p)]
  %r = call ptr addrspace(1) @llvm.cj.gc.relocate.p1(token %sp, i32 0, i32 0)
  %sp2 = call token (i64, i32, ptr, i32, i32, ...) @llvm.cj.gc.statepoint(
      i64 0, i32 0, ptr elementtype(void ()) @callee, i32 0, i32 0) ["gc-live"(ptr addrspace(1) %r)]
  %r2 = call ptr addrspace(1) @llvm.cj.gc.relocate.p1(token %sp2, i32 0, i32 0)
  ret ptr addrspace(1) %r2
}

define ptr addrspace(1) @poll_only(ptr addrspace(1) %p) "frame-pointer"="all" gc "cangjie" {
  %sp = call token (i64, i32, ptr, i32, i32, ...) @llvm.cj.gc.statepoint(
      i64 3, i32 0, ptr elementtype(void ()) @CJ_MCC_HandleSafepoint, i32 0, i32 0) ["gc-live"(ptr addrspace(1) %p)]
  %r = call ptr addrspace(1) @llvm.cj.gc.relocate.p1(token %sp, i32 0, i32 0)
  ret ptr addrspace(1) %r
}
"""
    x86_o2 = _run([llc, "-mtriple=x86_64-unknown-linux-gnu", "-O2", "-filetype=asm", "-o", "-"], ir).stdout
    for pat in (
        "cmpq\t40(%r15), %rsp",
        "jbe\t.Lstack.overflow",
        "callq\tCJ_MCC_StackGrowStub",
        "testb\t$1, 48(%r15)",
        "jne\t.Ltmp",
        "cmpq\t48(%r15), %rsp",
        "ja\t.Lcj_return_slow",
    ):
        _require(pat in x86_o2, f"x86_64 -O2 poll_and_grow missing `{pat}`")
    poll_only_o2 = x86_o2.split(".Lstack_map.poll_only:")[1].split(".section")[0]
    _require("#SlotsNums: 0" in poll_only_o2,
             "x86_64 -O2 poll_only did not keep safepoint-poll root in register")

    # At -O0, SpillRoots forces register-root spill to a stack slot.
    x86_o0 = _run([llc, "-mtriple=x86_64-unknown-linux-gnu", "-O0", "-filetype=asm", "-o", "-"], ir).stdout
    poll_only_o0 = x86_o0.split(".Lstack_map.poll_only:")[1].split(".section")[0]
    _require("#SlotsNums: 1" in poll_only_o0, "x86_64 -O0 poll_only did not spill root under SpillRoots")

    arm_o2 = _run([llc, "-mtriple=aarch64-unknown-linux-gnu", "-O2", "-filetype=asm", "-o", "-"], ir).stdout
    for pat in (
        "ldr\tx9, [x28, #40]",
        "bl\tCJ_MCC_StackGrowStub",
        "ldr\tx9, [x28, #48]",
        "tbz\tw9, #0,",
        "ldr\tx16, [x28, #48]",
        "b.ls\t.Lcj_return_ok",
    ):
        _require(pat in arm_o2, f"aarch64 -O2 poll_and_grow missing `{pat}`")
    # Witness Finding 2: AArch64 stack guard currently emits signed b.gt instead of unsigned b.hi.
    _require("b.gt\t.Lstack.check.end" in arm_o2, "Finding 2 witness changed (check CangjieAArch64AsmPrinter.cpp:153)")


def _probe_preservation(opt):
    ir = """\
declare void @llvm.memcpy.p0.p0.i64(ptr noalias writeonly, ptr noalias readonly, i64, i1 immarg)
declare ptr addrspace(1) @llvm.cj.gcread.ref(ptr addrspace(1), ptr addrspace(1))
declare void @escape(ptr)
declare void @use_ref(ptr addrspace(1))

define i64 @gvn_no_coerce(ptr %slot, ptr addrspace(1) %p) gc "cangjie" {
  store ptr addrspace(1) %p, ptr %slot, align 8
  %bits = load i64, ptr %slot, align 8
  ret i64 %bits
}

define void @ic_preserve_ref_memcpy(ptr %dst) gc "cangjie" {
  %s = alloca { ptr addrspace(1) }, align 8
  call void @escape(ptr %s)
  call void @llvm.memcpy.p0.p0.i64(ptr align 8 %dst, ptr align 8 %s, i64 8, i1 false)
  ret void
}

define void @licm_no_hoist(ptr addrspace(1) %obj, i64 %n) gc "cangjie" {
entry:
  %f = getelementptr i8, ptr addrspace(1) %obj, i64 8
  br label %loop
loop:
  %i = phi i64 [ 0, %entry ], [ %next, %loop ]
  %v = call ptr addrspace(1) @llvm.cj.gcread.ref(ptr addrspace(1) %obj, ptr addrspace(1) %f)
  call void @use_ref(ptr addrspace(1) %v)
  %next = add i64 %i, 1
  %cond = icmp slt i64 %next, %n
  br i1 %cond, label %loop, label %exit
exit:
  ret void
}
"""
    gvn_out = _run([opt, "-passes=gvn", "-S", "-o", "-"], ir).stdout
    gvn_fn = gvn_out.split("define i64 @gvn_no_coerce")[1].split("define void @ic_preserve_ref_memcpy")[0]
    _require("ptrtoint" not in gvn_fn and "load i64, ptr %slot" in gvn_fn,
             "GVN/VNCoercion unexpectedly coerced ptr addrspace(1) to i64")

    ic_licm = _run([opt, "-passes=instcombine,loop-mssa(licm)", "-S", "-o", "-"], ir).stdout
    mc_fn = ic_licm.split("define void @ic_preserve_ref_memcpy")[1].split("define void @licm_no_hoist")[0]
    _require("@llvm.memcpy.p0.p0.i64" in mc_fn, "InstCombine scalarized 8-byte GC-reference memcpy to i64")
    licm_fn = ic_licm.split("define void @licm_no_hoist")[1]
    loop_part = licm_fn.split("loop:")[1]
    _require("@llvm.cj.gcread.ref" in loop_part, "LICM hoisted cj.gcread.ref out of loop")

    # Witness Finding 4: InstCombine/Loads.cpp still coerces ptr addrspace(1) -> i64 via ptrtoint.
    ic_gvn_fn = ic_licm.split("define i64 @gvn_no_coerce")[1].split("define void @ic_preserve_ref_memcpy")[0]
    _require("ptrtoint ptr addrspace(1) %p to i64" in ic_gvn_fn,
             "Finding 4 witness changed (check InstCombineLoadStoreAlloca.cpp:1106)")


def _probe_discrepancy_witnesses(llc, readobj):
    # Witness Finding 1: FixupStatepointCallerSaved skips ID=5 on non-Cangjie GC (statepoint-example).
    ir_id5 = """\
declare void @callee()
declare token @llvm.experimental.gc.statepoint.p0(i64, i32, ptr, i32, i32, ...)
declare ptr addrspace(1) @llvm.experimental.gc.relocate.p1(token, i32, i32)

define ptr addrspace(1) @id0(ptr addrspace(1) %p) gc "statepoint-example" {
  %sp = call token (i64, i32, ptr, i32, i32, ...) @llvm.experimental.gc.statepoint.p0(
      i64 0, i32 0, ptr elementtype(void ()) @callee, i32 0, i32 0, i32 0, i32 0) ["gc-live"(ptr addrspace(1) %p)]
  %r = call ptr addrspace(1) @llvm.experimental.gc.relocate.p1(token %sp, i32 0, i32 0)
  ret ptr addrspace(1) %r
}

define ptr addrspace(1) @id5(ptr addrspace(1) %p) gc "statepoint-example" {
  %sp = call token (i64, i32, ptr, i32, i32, ...) @llvm.experimental.gc.statepoint.p0(
      i64 5, i32 0, ptr elementtype(void ()) @callee, i32 0, i32 0, i32 0, i32 0) ["gc-live"(ptr addrspace(1) %p)]
  %r = call ptr addrspace(1) @llvm.experimental.gc.relocate.p1(token %sp, i32 0, i32 0)
  ret ptr addrspace(1) %r
}
"""
    with tempfile.TemporaryDirectory(prefix="formal_id5_") as td:
        obj = Path(td) / "id5.o"
        _run([llc, "-mtriple=x86_64-unknown-linux-gnu", "-O2",
              "-max-registers-for-gc-values=4", "-filetype=obj", "-o", str(obj)], ir_id5)
        sm = _run([readobj, "--stackmap", str(obj)]).stdout
        rec0 = sm.split("Record ID: 0")[1].split("Record ID: 5")[0]
        rec5 = sm.split("Record ID: 5")[1]
        _require("Indirect [" in rec0 and "Register R#" not in rec0,
                 "control ID=0 did not spill to Indirect")
        _require("Register R#" in rec5 and "Indirect [" not in rec5,
                 "Finding 1 witness changed (check FixupStatepointCallerSaved.cpp:624)")

    # Witness Finding 3: TLAB NewArrayFast emits signed jg (x86_64) and signed b.gt (AArch64).
    ir_tlab = """\
declare ptr addrspace(1) @CJ_MCC_NewArray(ptr, i64, i64)
declare token @llvm.cj.gc.statepoint(i64, i32, ptr, i32, i32, ...)
declare ptr addrspace(1) @llvm.experimental.gc.result.p1(token)

define ptr addrspace(1) @alloc_arr(ptr %ti, i64 %len, i64 %sz) gc "cangjie" {
  %sp = call token (i64, i32, ptr, i32, i32, ...) @llvm.cj.gc.statepoint(
      i64 6, i32 0, ptr elementtype(ptr addrspace(1) (ptr, i64, i64)) @CJ_MCC_NewArray,
      i32 3, i32 0, ptr %ti, i64 %len, i64 %sz)
  %r = call ptr addrspace(1) @llvm.experimental.gc.result.p1(token %sp)
  ret ptr addrspace(1) %r
}
"""
    x86_tlab = _run([llc, "-mtriple=x86_64-unknown-linux-gnu", "-O2", "-filetype=asm", "-o", "-"], ir_tlab).stdout
    arm_tlab = _run([llc, "-mtriple=aarch64-unknown-linux-gnu", "-O2", "-filetype=asm", "-o", "-"], ir_tlab).stdout
    _require("jg\t.LNewArraySlowPath" in x86_tlab, "Finding 3 x86_64 witness changed")
    _require("b.gt\t.LNewArraySlowPath" in arm_tlab, "Finding 3 aarch64 witness changed")


def _probe_negative_controls(opt, llc):
    neg_cases = [
        (
            "relocate_changes_address_space",
            [opt, "-passes=verify", "-disable-output"],
            """\
declare void @f()
declare token @llvm.cj.gc.statepoint(i64, i32, ptr, i32, i32, ...)
declare ptr @llvm.cj.gc.relocate.p0(token, i32, i32)
define ptr @bad(ptr addrspace(1) %p) gc "cangjie" {
  %sp = call token (i64, i32, ptr, i32, i32, ...) @llvm.cj.gc.statepoint(
      i64 0, i32 0, ptr elementtype(void ()) @f, i32 0, i32 0) ["gc-live"(ptr addrspace(1) %p)]
  %r = call ptr @llvm.cj.gc.relocate.p0(token %sp, i32 0, i32 0)
  ret ptr %r
}
""",
            "shouldn't change its address space",
        ),
        (
            "statepoint_arity_mismatch",
            [opt, "-passes=verify", "-disable-output"],
            """\
declare void @f()
declare token @llvm.cj.gc.statepoint(i64, i32, ptr, i32, i32, ...)
define void @bad() gc "cangjie" {
  %sp = call token (i64, i32, ptr, i32, i32, ...) @llvm.cj.gc.statepoint(
      i64 0, i32 0, ptr elementtype(void ()) @f, i32 1, i32 0)
  ret void
}
""",
            "mismatch in number of call args",
        ),
        (
            "relocate_oob_derived_index",
            [opt, "-passes=verify", "-disable-output"],
            """\
declare void @f()
declare token @llvm.cj.gc.statepoint(i64, i32, ptr, i32, i32, ...)
declare ptr addrspace(1) @llvm.cj.gc.relocate.p1(token, i32, i32)
define ptr addrspace(1) @bad(ptr addrspace(1) %p) gc "cangjie" {
  %sp = call token (i64, i32, ptr, i32, i32, ...) @llvm.cj.gc.statepoint(
      i64 0, i32 0, ptr elementtype(void ()) @f, i32 0, i32 0) ["gc-live"(ptr addrspace(1) %p)]
  %r = call ptr addrspace(1) @llvm.cj.gc.relocate.p1(token %sp, i32 0, i32 5)
  ret ptr addrspace(1) %r
}
""",
            "derived index out of bounds",
        ),
        (
            "cangjie_stack_exceeds_2gb",
            [llc, "-mtriple=x86_64-unknown-linux-gnu", "-filetype=asm", "-o", "/dev/null"],
            """\
define void @huge() gc "cangjie" {
  %a = alloca [2147483648 x i8], align 16
  store volatile i8 0, ptr %a
  ret void
}
""",
            "exceeds cangjie max stacksize(2GB)",
        ),
    ]
    for name, cmd, ir, needle in neg_cases:
        proc = _run(cmd, ir, expect_ok=False)
        combined = proc.stdout + proc.stderr
        _require(needle in combined, f"negative control `{name}` failed without expected `{needle}`: {combined[:400]}")
        print(f"  REJECTED [compiler negative control] {name}")
    return len(neg_cases)


def exercise(here, root, bin_dir):
    opt = bin_dir / "opt"
    llc = bin_dir / "llc"
    readobj = bin_dir / "llvm-readobj"
    for tool in (opt, llc, readobj):
        _require(tool.is_file(), f"missing LLVM binary: {tool}")

    _probe_roots(here, llc)
    _probe_mixed_stackmaps(here, llc, readobj)
    _probe_barrier_lowering(llc)
    _probe_abi_cc_poll_grow(opt, llc)
    _probe_preservation(opt)
    _probe_discrepancy_witnesses(llc, readobj)
    n_neg = _probe_negative_controls(opt, llc)
    print(f"Live LLVM opt/llc/llvm-readobj probes passed across x86_64 + AArch64 "
          f"(6 domains, 4 compiler negative controls rejected, 4 discrepancy witnesses confirmed)")
    return n_neg
