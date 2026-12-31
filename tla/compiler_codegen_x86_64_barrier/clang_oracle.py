"""Independent live Clang / llc / opt oracle for x86-64 SysV & Win64 ABI verification.

Skips gracefully if clang, llc, or opt is missing from PATH.
Checks:
  1. Exhaustive agreement between cjcj's transcribed x86-64 SysV & Win64 aggregate
     classifiers and live Clang across 30+ struct shapes (ints, floats, doubles,
     mixed, nested, @C[packed] aligned & unaligned, >16B, aligned-pair padding, empty).
  2. Negative controls: mutated SysV/Win64 classifiers are rejected by live Clang.
  3. Live Clang verification of [FIND-1] (Float16 structs -> half / <2 x half> / <4 x half>)
     and live llc machine-code verification that cjcj's unchecked ProcessParam `store float`
     into 2B {half} and `store double` into 6B {half,half,half} overwrite 8(%rsp) (return addr)!
  4. Live Clang verification of [FIND-2] (variadic _Float16 stays `half`, NOT `double`, on
     both x86_64-linux-gnu and x86_64-w64-mingw32).
  5. Live opt verification of [FIND-3] (cjcj DataLayout gives offsetof({i8,i128},1)=8 vs
     Clang's 16).
  6. Live llc positive check that SysV `byval align 1` vs `align 8` produces identical
     8-byte-aligned stack slot offsets (9(%rsp), 17(%rsp)) and `store i24` writes exactly
     3 bytes (movw + movb, no OOB store).
"""
from __future__ import annotations

import re
import shutil
import subprocess


def _run_tool(cmd: list[str], stdin: str) -> str:
    p = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=60, check=True)
    return p.stdout


def _align_up(x: int, a: int) -> int:
    return ((x + a - 1) // a) * a


def _classify_sysv_cjcj(leaves: list[tuple[int, str, int]], size: int, mutate_ignore_unaligned: bool = False) -> tuple:
    """Exact transcription of ArenaCGCFunctionType.cj:373-389, 429-475 for non-Float16 types."""
    if size == 0:
        return ("void",)
    if size > 16:
        return ("mem",)
    if not mutate_ignore_unaligned:
        for off, _, al in leaves:
            if off % al != 0:
                return ("mem",)
    if not leaves:
        return ("mem",)

    def reg_type(offset: int) -> tuple[str, int, int]:
        # returns (llvm_ty, alloc_size, align)
        sub = [(st, ty, sz) for (st, ty, sz) in leaves if offset <= st < offset + 8]
        count = len(sub)
        is_int = any(ty.startswith("i") or ty == "ptr" for _, ty, _ in sub)
        floats = sum(1 for _, ty, _ in sub if ty == "float")
        first = sub[0] if sub and sub[0][0] == offset else None
        last_byte = max(st + sz for st, _, sz in sub)
        if is_int:
            if count == 1 and first is not None:
                ty, sz = first[1], first[2]
                return (ty, sz, sz)
            nb = min(8, size - offset)
            al = 1 if nb == 1 else (2 if nb == 2 else (4 if nb <= 4 else 8))
            return (f"i{nb * 8}", al, al)
        if last_byte <= offset + 4:
            return ("float", 4, 4)
        if floats == 2:
            return ("<2 x float>", 8, 8)
        return ("double", 8, 8)

    lo_ty, lo_sz, _ = reg_type(0)
    if size <= 8 or leaves[-1][0] < 8:
        return ("reg", lo_ty)
    hi_ty, _, hi_al = reg_type(8)
    if _align_up(lo_sz, hi_al) != 8:
        lo_ty = "double" if lo_ty == "float" else "i64"
    return ("pair", lo_ty, hi_ty)


def _classify_win64_cjcj(size: int, mutate_allow_16: bool = False) -> tuple:
    """Exact transcription of ArenaCGCFunctionType.cj:391-394."""
    allowed = (1, 2, 4, 8, 16) if mutate_allow_16 else (1, 2, 4, 8)
    if size in allowed:
        return ("reg", f"i{size * 8}")
    return ("mem",)


def _parse_clang_param(sig: str) -> tuple:
    sig = sig.strip()
    if not sig:
        return ("void",)
    if "byval(" in sig or sig.startswith("ptr "):
        return ("mem",)
    parts = [p.strip() for p in sig.split(",")]
    tys = []
    for p in parts:
        m = re.match(r"(<2 x float>|<[24] x half>|float|double|half|i\d+|ptr)(?=\s|$|,)", p)
        if not m:
            return ("other", sig)
        tys.append(m.group(1))
    if len(tys) == 1:
        return ("reg", tys[0])
    return ("pair", tys[0], tys[1])


def _parse_clang_ret(ret_ty: str) -> tuple:
    ret_ty = ret_ty.strip()
    if ret_ty == "void":
        return ("void",)
    m = re.match(r"\{\s*(<2 x float>|<[24] x half>|float|double|half|i\d+|ptr)\s*,\s*(<2 x float>|<[24] x half>|float|double|half|i\d+|ptr)\s*\}", ret_ty)
    if m:
        return ("pair", m.group(1), m.group(2))
    m2 = re.match(r"(<2 x float>|<[24] x half>|float|double|half|i\d+|ptr)(?=\s|$)", ret_ty)
    if m2:
        return ("reg", m2.group(1))
    return ("other", ret_ty)


def run(rep) -> None:
    cc = shutil.which("clang")
    llc = shutil.which("llc")
    opt = shutil.which("opt")
    if not cc:
        rep.skip("clang not found in PATH; skipping live Clang ABI oracle")
        return

    # ------------------------------------------------------------------
    # 1. Non-Float16 x86-64 SysV & Win64 aggregate agreement (32 shapes)
    # ------------------------------------------------------------------
    # Each entry: (name, c_def, size, leaves=[(off, ir_ty, align)])
    cases = [
        ("I8_1", "struct I8_1 { int8_t a; };", 1, [(0, "i8", 1)]),
        ("I16_1", "struct I16_1 { int16_t a; };", 2, [(0, "i16", 2)]),
        ("I32_1", "struct I32_1 { int32_t a; };", 4, [(0, "i32", 4)]),
        ("I64_1", "struct I64_1 { int64_t a; };", 8, [(0, "i64", 8)]),
        ("I8_I8_I8", "struct I8_I8_I8 { int8_t a, b, c; };", 3, [(0, "i8", 1), (1, "i8", 1), (2, "i8", 1)]),
        ("I8_5", "struct I8_5 { int8_t a[5]; };", 5, [(i, "i8", 1) for i in range(5)]),
        ("I8_6", "struct I8_6 { int8_t a[6]; };", 6, [(i, "i8", 1) for i in range(6)]),
        ("I8_7", "struct I8_7 { int8_t a[7]; };", 7, [(i, "i8", 1) for i in range(7)]),
        ("I32_I32", "struct I32_I32 { int32_t a, b; };", 8, [(0, "i32", 4), (4, "i32", 4)]),
        ("I64_I64", "struct I64_I64 { int64_t a, b; };", 16, [(0, "i64", 8), (8, "i64", 8)]),
        ("I64_I8", "struct I64_I8 { int64_t a; int8_t b; };", 16, [(0, "i64", 8), (8, "i8", 1)]),
        ("I8_I64", "struct I8_I64 { int8_t a; int64_t b; };", 16, [(0, "i8", 1), (8, "i64", 8)]),
        ("F32_1", "struct F32_1 { float a; };", 4, [(0, "float", 4)]),
        ("F32_2", "struct F32_2 { float a, b; };", 8, [(0, "float", 4), (4, "float", 4)]),
        ("F32_3", "struct F32_3 { float a, b, c; };", 12, [(0, "float", 4), (4, "float", 4), (8, "float", 4)]),
        ("F32_4", "struct F32_4 { float a, b, c, d; };", 16, [(0, "float", 4), (4, "float", 4), (8, "float", 4), (12, "float", 4)]),
        ("F64_1", "struct F64_1 { double a; };", 8, [(0, "double", 8)]),
        ("F64_2", "struct F64_2 { double a, b; };", 16, [(0, "double", 8), (8, "double", 8)]),
        ("F32_F64", "struct F32_F64 { float a; double b; };", 16, [(0, "float", 4), (8, "double", 8)]),
        ("F64_F32", "struct F64_F32 { double a; float b; };", 16, [(0, "double", 8), (8, "float", 4)]),
        ("I32_F32", "struct I32_F32 { int32_t a; float b; };", 8, [(0, "i32", 4), (4, "float", 4)]),
        ("I64_F64", "struct I64_F64 { int64_t a; double b; };", 16, [(0, "i64", 8), (8, "double", 8)]),
        ("F64_I64", "struct F64_I64 { double a; int64_t b; };", 16, [(0, "double", 8), (8, "i64", 8)]),
        ("Big17", "struct Big17 { int8_t a[17]; };", 17, [(i, "i8", 1) for i in range(17)]),
        ("Big24", "struct Big24 { int64_t a[3]; };", 24, [(0, "i64", 8), (8, "i64", 8), (16, "i64", 8)]),
        ("Pack_I8_I32", "struct __attribute__((packed)) Pack_I8_I32 { int8_t a; int32_t b; };", 5, [(0, "i8", 1), (1, "i32", 4)]),
        ("Pack_I8_F64", "struct __attribute__((packed)) Pack_I8_F64 { int8_t a; double b; };", 9, [(0, "i8", 1), (1, "double", 8)]),
        ("Pack_I64_I8", "struct __attribute__((packed)) Pack_I64_I8 { int64_t a; int8_t b; };", 9, [(0, "i64", 8), (8, "i8", 1)]),
        ("Pack_F32_F32", "struct __attribute__((packed)) Pack_F32_F32 { float a; float b; };", 8, [(0, "float", 4), (4, "float", 4)]),
        ("PackAlign2", "struct __attribute__((packed, aligned(2))) PackAlign2 { int8_t a; int16_t b; };", 4, [(0, "i8", 1), (1, "i16", 2)]),
        ("OverAlign16", "struct __attribute__((aligned(16))) OverAlign16 { int64_t a; };", 16, [(0, "i64", 8)]),
        ("AlignedPair", "struct __attribute__((aligned(8))) _Lo { float f; }; struct AlignedPair { struct _Lo lo; int8_t hi; };", 16, [(0, "float", 4), (8, "i8", 1)]),
    ]

    src = "#include <stdint.h>\n"
    for name, cdef, _, _ in cases:
        src += f"{cdef}\nvoid p_{name}(struct {name} x) {{}}\nstruct {name} r_{name}(struct {name} *q) {{ return *q; }}\n"

    # x86-64 SysV check
    sysv_ir = _run_tool([cc, "--target=x86_64-linux-gnu", "-O2", "-w", "-x", "c", "-S", "-emit-llvm", "-o", "-", "-"], src)
    bad_sysv = []
    mut_sysv = 0
    for name, _, sz, leaves in cases:
        pm = re.search(rf"^define .*? @p_{name}\(([^)]*)\)", sysv_ir, re.M)
        rm = re.search(rf"^define (?:dso_local |noundef )*(.*?) @r_{name}\(([^)]*)\)", sysv_ir, re.M)
        assert pm and rm, f"missing IR for {name}"
        got_p = _parse_clang_param(pm.group(1))
        got_r = ("mem",) if "sret(" in rm.group(2) else _parse_clang_ret(rm.group(1))
        want = _classify_sysv_cjcj(leaves, sz)
        if got_p != want or got_r != want:
            bad_sysv.append((name, got_p, got_r, want))
        if _classify_sysv_cjcj(leaves, sz, mutate_ignore_unaligned=True) != got_p:
            mut_sysv += 1
    rep.proof(
        f"Clang_oracle_x86_64_SysV_{len(cases)}_aggregates_param_and_ret",
        not bad_sysv,
        "" if not bad_sysv else str(bad_sysv[:2]),
    )
    rep.control("Clang_oracle_x86_64_SysV_rejects_unaligned_packed_mutant", mut_sysv > 0, f"{mut_sysv} mismatches")

    # x86-64 Win64 check
    win_ir = _run_tool([cc, "--target=x86_64-w64-mingw32", "-O2", "-w", "-x", "c", "-S", "-emit-llvm", "-o", "-", "-"], src)
    bad_win = []
    mut_win = 0
    for name, _, sz, _ in cases:
        pm = re.search(rf"^define .*? @p_{name}\(([^)]*)\)", win_ir, re.M)
        rm = re.search(rf"^define (?:dso_local |noundef )*(.*?) @r_{name}\(([^)]*)\)", win_ir, re.M)
        assert pm and rm, f"missing Win64 IR for {name}"
        got_p = _parse_clang_param(pm.group(1))
        got_r = ("mem",) if "sret(" in rm.group(2) else _parse_clang_ret(rm.group(1))
        want = _classify_win64_cjcj(sz)
        if got_p != want or got_r != want:
            bad_win.append((name, got_p, got_r, want))
        if _classify_win64_cjcj(sz, mutate_allow_16=True) != got_p:
            mut_win += 1
    rep.proof(
        f"Clang_oracle_x86_64_Win64_{len(cases)}_aggregates_param_and_ret",
        not bad_win,
        "" if not bad_win else str(bad_win[:2]),
    )
    rep.control("Clang_oracle_x86_64_Win64_rejects_16B_direct_mutant", mut_win > 0, f"{mut_win} mismatches")

    # ------------------------------------------------------------------
    # 2. Live Clang confirmation of [FIND-1] (Float16 structs) & [FIND-2] (vararg _Float16)
    # ------------------------------------------------------------------
    f16_src = """
    struct F16_1 { _Float16 a; };
    struct F16_2 { _Float16 a, b; };
    struct F16_3 { _Float16 a, b, c; };
    void p1(struct F16_1 x) {}
    void p2(struct F16_2 x) {}
    void p3(struct F16_3 x) {}
    int vf(const char *s, ...);
    void call_vf(_Float16 x) { vf("%f", x); }
    """
    f16_sysv = _run_tool([cc, "--target=x86_64-linux-gnu", "-O2", "-w", "-x", "c", "-S", "-emit-llvm", "-o", "-", "-"], f16_src)
    f16_win = _run_tool([cc, "--target=x86_64-w64-mingw32", "-O2", "-w", "-x", "c", "-S", "-emit-llvm", "-o", "-", "-"], f16_src)
    rep.proof(
        "Clang_oracle_confirms_FIND-1_SysV_Float16_types_are_half_vec2_vec4",
        "@p1(half " in f16_sysv and "@p2(<2 x half> " in f16_sysv and "@p3(<4 x half> " in f16_sysv,
        "Clang emits half / <2 x half> / <4 x half> (cjcj emits float / float / double)",
    )
    rep.proof(
        "Clang_oracle_confirms_FIND-2_vararg_Float16_not_promoted_SysV_and_Win64",
        "half noundef %0)" in f16_sysv and "half noundef %0)" in f16_win,
        "Clang passes half directly to varargs on both SysV and Win64",
    )

    # ------------------------------------------------------------------
    # 3. Live llc verification of ProcessParam OOB store vs safe i24 store,
    #    and SysV byval align 1 vs align 8 equivalence
    # ------------------------------------------------------------------
    if llc:
        ir_stores = """
target triple = "x86_64-unknown-linux-gnu"
%F16_1 = type { half }
%F16_3 = type { half, half, half }
%P3 = type <{ i8, i8, i8 }>
%P5 = type <{ i8, i32 }>
declare void @use(ptr)
define void @cjcj_f16_1(float %arg) {
  %place = alloca %F16_1, align 2
  store float %arg, ptr %place, align 2
  call void @use(ptr %place)
  ret void
}
define void @cjcj_f16_3(double %arg) {
  %place = alloca %F16_3, align 2
  store double %arg, ptr %place, align 2
  call void @use(ptr %place)
  ret void
}
define void @cjcj_p3(i24 %arg) {
  %place = alloca %P3, align 1
  store i24 %arg, ptr %place, align 1
  call void @use(ptr %place)
  ret void
}
define i32 @byval_a1(ptr byval(%P5) align 1 %a, ptr byval(%P5) align 1 %b) {
  %p1 = getelementptr inbounds %P5, ptr %a, i32 0, i32 1
  %p2 = getelementptr inbounds %P5, ptr %b, i32 0, i32 1
  %v1 = load i32, ptr %p1, align 1
  %v2 = load i32, ptr %p2, align 1
  %s = add i32 %v1, %v2
  ret i32 %s
}
define i32 @byval_a8(ptr byval(%P5) align 8 %a, ptr byval(%P5) align 8 %b) {
  %p1 = getelementptr inbounds %P5, ptr %a, i32 0, i32 1
  %p2 = getelementptr inbounds %P5, ptr %b, i32 0, i32 1
  %v1 = load i32, ptr %p1, align 1
  %v2 = load i32, ptr %p2, align 1
  %s = add i32 %v1, %v2
  ret i32 %s
}
"""
        asm = _run_tool([llc, "-mtriple=x86_64-unknown-linux-gnu", "-O2", "-o", "-"], ir_stores)
        rep.proof(
            "LLC_confirms_FIND-1_store_float_double_into_2B_6B_alloca_overwrites_retaddr_at_8rsp",
            "movss\t%xmm0, 6(%rsp)" in asm and "movsd\t%xmm0, 2(%rsp)" in asm,
            "movss 6(%rsp) [6..9] and movsd 2(%rsp) [2..9] overwrite 8(%rsp)",
        )
        rep.proof(
            "LLC_verifies_i24_packed_3B_store_is_exact_3_bytes_no_OOB",
            "movw\t%di, 5(%rsp)" in asm and "movb\t%dil, 7(%rsp)" in asm,
            "store i24 lowers to 2B+1B at 5(%rsp)..7(%rsp)",
        )
        # Extract instructions of byval_a1 and byval_a8
        m1 = re.search(r"byval_a1:.*?movl\s+9\(%rsp\), %eax\s+addl\s+17\(%rsp\), %eax", asm, re.S)
        m8 = re.search(r"byval_a8:.*?movl\s+9\(%rsp\), %eax\s+addl\s+17\(%rsp\), %eax", asm, re.S)
        rep.proof(
            "LLC_verifies_SysV_byval_align1_matches_align8_stack_slots",
            m1 is not None and m8 is not None,
            "both place arg0.b at 9(%rsp) and arg1.b at 17(%rsp)",
        )
    else:
        rep.skip("llc not found; skipping machine-code checks")

    # ------------------------------------------------------------------
    # 4. Live opt verification of [FIND-3] (DataLayout i128 alignment)
    # ------------------------------------------------------------------
    if opt:
        def get_i128_off(dl: str) -> int:
            ir = f'''
target datalayout = "{dl}"
target triple = "x86_64-unknown-linux-gnu"
%S = type {{ i8, i128 }}
define i64 @off() {{
  %p = getelementptr %S, ptr null, i32 0, i32 1
  %i = ptrtoint ptr %p to i64
  ret i64 %i
}}
'''
            out = _run_tool([opt, "-passes=instcombine", "-S"], ir)
            m = re.search(r"ret i64 (\d+)", out)
            assert m, out
            return int(m.group(1))

        off_cjcj = get_i128_off("e-m:e-i64:64-f80:128-n8:16:32:64-S128")
        off_clang = get_i128_off("e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128")
        rep.proof(
            "OPT_confirms_FIND-3_missing_i128_128_gives_offset_8_vs_16",
            off_cjcj == 8 and off_clang == 16,
            f"cjcj={off_cjcj}, clang={off_clang}",
        )
    else:
        rep.skip("opt not found; skipping DataLayout i128 alignment check")
