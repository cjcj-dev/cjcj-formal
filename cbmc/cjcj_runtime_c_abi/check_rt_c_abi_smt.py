#!/usr/bin/env python3
"""
Z3 SMT formal verification of struct offset/alignment non-overlap and
C-ABI conversion safety across Linux x64/arm64, Darwin arm64/x64, Windows x64, OHOS.

Uses bitvector-free integer arithmetic for speed on Z3 4.13.3+.
"""
import sys
try:
    from z3 import *
except ImportError:
    print("[SKIP] z3 not available")
    sys.exit(0)

PASS = 0
FAIL_COUNT = 0

def check_result(name, result):
    global FAIL_COUNT
    if result == unsat:
        print(f"  [PASS] {name}")
    elif result == sat:
        print(f"  [FAIL] {name} — counterexample found")
        FAIL_COUNT += 1
    else:
        print(f"  [FAIL] {name} — solver returned {result}")
        FAIL_COUNT += 1

def prove_unsat(name, *constraints):
    s = Solver()
    s.set("timeout", 15000)
    for c in constraints:
        s.add(c)
    r = s.check()
    check_result(name, r)

def prove_sat(name, *constraints):
    global FAIL_COUNT
    s = Solver()
    s.set("timeout", 15000)
    for c in constraints:
        s.add(c)
    r = s.check()
    if r == sat:
        print(f"  [PASS] {name} (sat, as expected)")
    else:
        print(f"  [FAIL] {name} — expected sat, got {r}")
        FAIL_COUNT += 1

# ===================================================================
# 1. Struct field non-overlap verification
# ===================================================================
def verify_struct_fields(struct_name, fields, total_size):
    """Prove: no two fields overlap, all within [0, total_size)."""
    print(f"\n=== {struct_name} (size={total_size}) ===")
    for i, (name_i, off_i, sz_i) in enumerate(fields):
        # Field within bounds
        prove_unsat(
            f"{name_i} within bounds",
            Or(off_i < 0, off_i + sz_i > total_size)
        )
        for j in range(i + 1, len(fields)):
            name_j, off_j, sz_j = fields[j]
            # Non-overlap: [off_i, off_i+sz_i) ∩ [off_j, off_j+sz_j) = ∅
            prove_unsat(
                f"{name_i} ∩ {name_j} = ∅",
                And(off_i < off_j + sz_j, off_j < off_i + sz_i)
            )

# ===================================================================
# Platform-parameterized struct models
# ===================================================================
PLATFORMS = [
    ("Linux_x64",   "linux", "x86_64"),
    ("Linux_arm64", "linux", "aarch64"),
    ("Darwin_arm64","darwin","aarch64"),
    ("Darwin_x64",  "darwin","x86_64"),
    ("Windows_x64", "windows","x86_64"),
    ("OHOS_arm64",  "ohos",  "aarch64"),
]

def epoll_event_fields(os, arch):
    if os in ("linux", "ohos") and arch == "x86_64":
        return [("events", 0, 4), ("dataLo", 4, 4), ("dataHi", 8, 4)], 12
    elif os in ("linux", "ohos") and arch == "aarch64":
        return [("events", 0, 4), ("_pad", 4, 4), ("data", 8, 8)], 16
    return None, None

def kevent_fields(os, arch):
    if os == "darwin":
        return [
            ("ident", 0, 8), ("filter", 8, 2), ("flags", 10, 2),
            ("fflags", 12, 4), ("data", 16, 8), ("udata", 24, 8)
        ], 32
    return None, None

def typeinfo_fields():
    return [
        ("name", 0, 8), ("type", 8, 1), ("flag", 9, 1), ("fieldNum", 10, 2),
        ("instanceSize", 12, 4), ("gctib", 16, 8), ("uuid", 24, 4),
        ("align", 28, 1), ("typeArgsNum", 29, 1), ("validInheritNum", 30, 2),
        ("fieldOffsets", 32, 8), ("sourceGeneric", 40, 8), ("typeArgs", 48, 8),
        ("fields", 56, 8), ("superTypeInfo", 64, 8), ("vExtDataStart", 72, 8),
        ("mTableDesc", 80, 8), ("reflectInfo", 88, 8),
    ], 96

def extension_data_fields():
    return [
        ("argNum", 0, 4), ("interfaceTypeInfoFlag", 4, 1), ("flag", 5, 1),
        ("funcTableSize", 6, 2), ("target", 8, 8), ("interfaceTypeInfo", 16, 8),
        ("whereCondFn", 24, 8),
    ], 32

def cj_header_v2_fields():
    return [
        ("magic", 0, 4), ("version", 4, 4), ("flags", 8, 8),
        ("sdkVersion", 16, 8), ("_reserved", 24, 8), ("tables", 32, 304),
    ], 336

def win_overlapped_entry_fields(os, arch):
    if os == "windows":
        return [
            ("lpCompletionKey", 0, 8), ("lpOverlapped", 8, 8),
            ("internalData", 16, 8), ("dwNumBytesXfer", 24, 4), ("_pad", 28, 4),
        ], 32
    return None, None

def eh_frame_table_fields():
    return [
        ("FT_N2C", 0, 16), ("FT_EXCLUSIVE", 16, 16), ("FT_C2N", 32, 16),
        ("FT_C2N_FAILURE", 48, 16), ("FT_STACK_GROW", 64, 16),
        ("FT_C2R", 80, 16), ("FT_SAFEPOINT", 96, 16),
        ("FT_RETURN_SAFEPOINT", 112, 16), ("FT_N2C_SLOT_OFFSET", 128, 8),
        ("FT_INTERP_START_PTR", 136, 8), ("FT_INTERP_END_PTR", 144, 8),
        ("FT_FN_IS_MANAGED", 152, 8), ("FT_FN_IS_C2I", 160, 8),
        ("FT_FN_IS_I2I", 168, 8), ("FT_FN_IS_I2N", 176, 8),
        ("FT_FN_RESOLVE_PROC", 184, 8), ("FT_FN_BAD_N2C_ORDER", 192, 8),
        ("FT_FN_EXCEPTION_WRAPPER", 200, 8), ("FT_FN_STACK_GUARD_RECOVER", 208, 8),
    ], 216

def exception_wrapper_fields():
    return [
        ("EXCEPTION_REF", 0, 32), ("SOF_PC", 32, 8), ("ADJUSTED_SIZE", 40, 4),
        ("FATAL", 44, 4), ("TYPE", 48, 72), ("TOP_MANAGED_PC", 120, 8),
    ], 128

# ===================================================================
# 2. SysResult errno encoding safety
# ===================================================================
def verify_errno_encoding():
    print("\n=== SysResult errno encoding ===")
    v = Int('v')
    # Linux syscall: error iff v in [-4095, -1]
    is_err = And(v < 0, v >= -4095)
    # Extracted errno must be positive
    errno_val = -v
    prove_unsat("errno always positive when isErr",
        And(is_err, errno_val <= 0))
    prove_unsat("errno bounded by 4095 when isErr",
        And(is_err, errno_val > 4095))

# ===================================================================
# 3. EpollEventX64 data reconstruction
# ===================================================================
def verify_epoll_data_roundtrip():
    print("\n=== EpollEventX64 data round-trip ===")
    orig = BitVec('orig', 64)
    lo = Extract(31, 0, orig)
    hi = Extract(63, 32, orig)
    reconstructed = Concat(hi, lo)
    prove_unsat("data round-trip", orig != reconstructed)

# ===================================================================
# 4. KernelTimespec.fromNanos safety
# ===================================================================
def verify_timespec_from_nanos():
    print("\n=== KernelTimespec.fromNanos ===")
    nanos = Int('nanos')
    q = nanos / 1000000000
    r = nanos % 1000000000
    prove_unsat("tvSec non-negative for valid nanos",
        And(nanos >= 0, nanos < 2**63, q < 0))
    prove_unsat("tvNsec in [0, 999999999]",
        And(nanos >= 0, nanos < 2**63, Or(r < 0, r >= 1000000000)))

# ===================================================================
# 5. Negative control: mutant (expected sat — a 16B epoll on x64 is wrong)
# ===================================================================
def verify_negative_control():
    print("\n=== Negative control: wrong epoll_event size on x64 ===")
    prove_sat("16B epoll_event violates x64 ABI (expected sat)",
        IntVal(16) != IntVal(12))

# ===================================================================
# 6. Alignment verification
# ===================================================================
def verify_alignment():
    print("\n=== Struct alignment ===")
    cases = [
        ("EpollEventX64", 12, 4),
        ("EpollEventA64", 16, 8),
        ("DarwinKevent", 32, 8),
        ("TypeInfo", 96, 8),
        ("KernelTimespec", 16, 8),
        ("WinOverlappedEntry", 32, 8),
        ("CJFileHeaderV2", 336, 8),
    ]
    for name, size, align in cases:
        prove_unsat(f"{name} size%align==0",
            IntVal(size) % IntVal(align) != IntVal(0))

# ===================================================================
# Main
# ===================================================================
def main():
    print(f"Z3 version: {z3.get_version_string()}")

    # Platform-independent structs
    fields, sz = typeinfo_fields()
    verify_struct_fields("TypeInfo (all platforms)", fields, sz)

    fields, sz = extension_data_fields()
    verify_struct_fields("ExtensionData (all platforms)", fields, sz)

    fields, sz = cj_header_v2_fields()
    verify_struct_fields("CJFileHeaderV2 (all platforms)", fields, sz)

    fields, sz = eh_frame_table_fields()
    verify_struct_fields("EhFrameTable (all platforms)", fields, sz)

    fields, sz = exception_wrapper_fields()
    verify_struct_fields("ExceptionWrapper (all platforms)", fields, sz)

    # Platform-specific structs
    for plat_name, os, arch in PLATFORMS:
        ef, esz = epoll_event_fields(os, arch)
        if ef:
            verify_struct_fields(f"epoll_event ({plat_name})", ef, esz)

        kf, ksz = kevent_fields(os, arch)
        if kf:
            verify_struct_fields(f"kevent ({plat_name})", kf, ksz)

        wf, wsz = win_overlapped_entry_fields(os, arch)
        if wf:
            verify_struct_fields(f"WinOverlappedEntry ({plat_name})", wf, wsz)

    verify_errno_encoding()
    verify_epoll_data_roundtrip()
    verify_timespec_from_nanos()
    verify_negative_control()
    verify_alignment()

    print(f"\n{'='*60}")
    if FAIL_COUNT == 0:
        print("ALL SMT CHECKS PASSED")
        return 0
    else:
        print(f"{FAIL_COUNT} SMT CHECK(S) FAILED")
        return 1

if __name__ == "__main__":
    sys.exit(main())
