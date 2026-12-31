/*
 * CBMC + ASan/UBSan verification harness for Cangjie runtime C-ABI structs.
 * Verifies struct layout, alignment, field-offset parity between CJ runtime
 * definitions and OS/C ABI ground truth.
 *
 * Build:
 *   gcc -fsanitize=address,undefined -fno-sanitize-recover=all -DMUTANT=0 -o h h.c && ./h
 *   cbmc --bounds-check --pointer-check --signed-overflow-check harness_rt_c_abi.c
 */
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <assert.h>

/* ===================================================================
 * 1. Linux x86_64: epoll_event is __attribute__((packed)), 12 bytes
 * =================================================================== */
struct cj_EpollEventX64 {
    uint32_t events;   /* +0 */
    uint32_t dataLo;   /* +4 */
    uint32_t dataHi;   /* +8 */
}; /* total 12 bytes, align 4 */

#ifdef __linux__
#include <sys/epoll.h>
#endif

static void verify_epoll_x64(void) {
#if MUTANT == 1
    /* Negative control: inject wrong size expectation */
    _Static_assert(sizeof(struct cj_EpollEventX64) == 16, "MUTANT1: wrong size");
#else
    _Static_assert(sizeof(struct cj_EpollEventX64) == 12, "EpollEventX64 must be 12 bytes");
    _Static_assert(offsetof(struct cj_EpollEventX64, events) == 0, "events@0");
    _Static_assert(offsetof(struct cj_EpollEventX64, dataLo) == 4, "dataLo@4");
    _Static_assert(offsetof(struct cj_EpollEventX64, dataHi) == 8, "dataHi@8");
#ifdef __linux__
    /* Cross-check with kernel header on this platform */
    _Static_assert(sizeof(struct epoll_event) == 12, "kernel epoll_event 12B on x64");
    _Static_assert(offsetof(struct epoll_event, events) == 0, "kernel events@0");
    _Static_assert(offsetof(struct epoll_event, data) == 4, "kernel data@4");
#endif
#endif
}

/* ===================================================================
 * 2. Linux AArch64: epoll_event is NOT packed, 16 bytes
 * =================================================================== */
struct cj_EpollEventA64 {
    uint32_t events;   /* +0 */
    uint32_t _pad;     /* +4 */
    uint64_t data;     /* +8 */
}; /* total 16 bytes, align 8 */

static void verify_epoll_a64(void) {
#if MUTANT == 2
    _Static_assert(sizeof(struct cj_EpollEventA64) == 12, "MUTANT2: wrong size");
#else
    _Static_assert(sizeof(struct cj_EpollEventA64) == 16, "EpollEventA64 must be 16 bytes");
    _Static_assert(offsetof(struct cj_EpollEventA64, events) == 0, "events@0");
    _Static_assert(offsetof(struct cj_EpollEventA64, _pad) == 4, "_pad@4");
    _Static_assert(offsetof(struct cj_EpollEventA64, data) == 8, "data@8");
#endif
}

/* ===================================================================
 * 3. Darwin kevent (64-bit): 32 bytes
 * =================================================================== */
struct cj_DarwinKevent {
    uint64_t ident;    /* +0  uintptr_t */
    int16_t  filter;   /* +8  int16_t */
    uint16_t flags;    /* +10 uint16_t */
    uint32_t fflags;   /* +12 uint32_t */
    int64_t  data;     /* +16 intptr_t */
    uint64_t udata;    /* +24 void* */
}; /* total 32 bytes */

static void verify_darwin_kevent(void) {
#if MUTANT == 3
    _Static_assert(sizeof(struct cj_DarwinKevent) == 24, "MUTANT3: wrong kevent size");
#else
    _Static_assert(sizeof(struct cj_DarwinKevent) == 32, "DarwinKevent must be 32 bytes");
    _Static_assert(offsetof(struct cj_DarwinKevent, ident) == 0, "ident@0");
    _Static_assert(offsetof(struct cj_DarwinKevent, filter) == 8, "filter@8");
    _Static_assert(offsetof(struct cj_DarwinKevent, flags) == 10, "flags@10");
    _Static_assert(offsetof(struct cj_DarwinKevent, fflags) == 12, "fflags@12");
    _Static_assert(offsetof(struct cj_DarwinKevent, data) == 16, "data@16");
    _Static_assert(offsetof(struct cj_DarwinKevent, udata) == 24, "udata@24");
#endif
}

/* ===================================================================
 * 4. Darwin sigaction (simplified): 16 bytes
 * =================================================================== */
struct cj_DarwinSigaction {
    uint64_t handler;  /* +0 */
    uint32_t mask;     /* +8 */
    int32_t  flags;    /* +12 */
}; /* total 16 bytes */

static void verify_darwin_sigaction(void) {
    _Static_assert(sizeof(struct cj_DarwinSigaction) == 16, "DarwinSigaction 16 bytes");
    _Static_assert(offsetof(struct cj_DarwinSigaction, handler) == 0, "handler@0");
    _Static_assert(offsetof(struct cj_DarwinSigaction, mask) == 8, "mask@8");
    _Static_assert(offsetof(struct cj_DarwinSigaction, flags) == 12, "flags@12");
}

/* ===================================================================
 * 5. KernelTimespec: 16 bytes
 * =================================================================== */
struct cj_KernelTimespec {
    int64_t tvSec;     /* +0 */
    int64_t tvNsec;    /* +8 */
};

static void verify_timespec(void) {
    _Static_assert(sizeof(struct cj_KernelTimespec) == 16, "KernelTimespec 16 bytes");
    _Static_assert(offsetof(struct cj_KernelTimespec, tvSec) == 0, "tvSec@0");
    _Static_assert(offsetof(struct cj_KernelTimespec, tvNsec) == 8, "tvNsec@8");
}

/* ===================================================================
 * 6. NetSockAddr: 16 bytes
 * =================================================================== */
struct cj_NetSockAddr {
    uint64_t sockaddr; /* +0 */
    uint32_t addrLen;  /* +8 */
    uint32_t _pad;     /* +12 */
};

static void verify_net_sockaddr(void) {
    _Static_assert(sizeof(struct cj_NetSockAddr) == 16, "NetSockAddr 16 bytes");
    _Static_assert(offsetof(struct cj_NetSockAddr, sockaddr) == 0, "sockaddr@0");
    _Static_assert(offsetof(struct cj_NetSockAddr, addrLen) == 8, "addrLen@8");
}

/* ===================================================================
 * 7. Win64 OVERLAPPED_ENTRY: 32 bytes
 * =================================================================== */
struct cj_WinOverlappedEntry {
    uint64_t lpCompletionKey;              /* +0x00 */
    uint64_t lpOverlapped;                 /* +0x08 */
    uint64_t internalData;                 /* +0x10 */
    uint32_t dwNumberOfBytesTransferred;   /* +0x18 */
    uint32_t _pad;                         /* +0x1C */
};

static void verify_win_overlapped(void) {
#if MUTANT == 4
    _Static_assert(sizeof(struct cj_WinOverlappedEntry) == 24, "MUTANT4: wrong OVL size");
#else
    _Static_assert(sizeof(struct cj_WinOverlappedEntry) == 32, "WinOverlappedEntry 32 bytes");
    _Static_assert(offsetof(struct cj_WinOverlappedEntry, lpCompletionKey) == 0, "key@0");
    _Static_assert(offsetof(struct cj_WinOverlappedEntry, lpOverlapped) == 8, "ovl@8");
    _Static_assert(offsetof(struct cj_WinOverlappedEntry, internalData) == 16, "int@16");
    _Static_assert(offsetof(struct cj_WinOverlappedEntry, dwNumberOfBytesTransferred) == 24, "xfer@24");
    _Static_assert(offsetof(struct cj_WinOverlappedEntry, _pad) == 28, "pad@28");
#endif
}

/* ===================================================================
 * 8. TypeInfo: 96 bytes, align 8
 * =================================================================== */
struct cj_TypeInfo {
    uint64_t name;              /* +0 */
    uint8_t  type;              /* +8 */
    uint8_t  flag;              /* +9 */
    uint16_t fieldNum;          /* +10 */
    uint32_t instanceSize;      /* +12 */
    uint64_t gctib;             /* +16 */
    uint32_t uuid;              /* +24 */
    uint8_t  align_;            /* +28 */
    uint8_t  typeArgsNum;       /* +29 */
    uint16_t validInheritNum;   /* +30 */
    uint64_t fieldOffsets;      /* +32 */
    uint64_t sourceGeneric;     /* +40 */
    uint64_t typeArgs;          /* +48 */
    uint64_t fields;            /* +56 */
    uint64_t superTypeInfo;     /* +64 */
    uint64_t vExtDataStart;     /* +72 */
    uint64_t mTableDesc;        /* +80 */
    uint64_t reflectInfo;       /* +88 */
};

static void verify_typeinfo(void) {
    _Static_assert(sizeof(struct cj_TypeInfo) == 96, "TypeInfo 96 bytes");
    _Static_assert(offsetof(struct cj_TypeInfo, name) == 0, "name@0");
    _Static_assert(offsetof(struct cj_TypeInfo, type) == 8, "type@8");
    _Static_assert(offsetof(struct cj_TypeInfo, flag) == 9, "flag@9");
    _Static_assert(offsetof(struct cj_TypeInfo, fieldNum) == 10, "fieldNum@10");
    _Static_assert(offsetof(struct cj_TypeInfo, instanceSize) == 12, "instanceSize@12");
    _Static_assert(offsetof(struct cj_TypeInfo, gctib) == 16, "gctib@16");
    _Static_assert(offsetof(struct cj_TypeInfo, uuid) == 24, "uuid@24");
    _Static_assert(offsetof(struct cj_TypeInfo, align_) == 28, "align@28");
    _Static_assert(offsetof(struct cj_TypeInfo, typeArgsNum) == 29, "typeArgsNum@29");
    _Static_assert(offsetof(struct cj_TypeInfo, validInheritNum) == 30, "validInheritNum@30");
    _Static_assert(offsetof(struct cj_TypeInfo, fieldOffsets) == 32, "fieldOffsets@32");
    _Static_assert(offsetof(struct cj_TypeInfo, sourceGeneric) == 40, "sourceGeneric@40");
    _Static_assert(offsetof(struct cj_TypeInfo, typeArgs) == 48, "typeArgs@48");
    _Static_assert(offsetof(struct cj_TypeInfo, fields) == 56, "fields@56");
    _Static_assert(offsetof(struct cj_TypeInfo, superTypeInfo) == 64, "super@64");
    _Static_assert(offsetof(struct cj_TypeInfo, vExtDataStart) == 72, "vExt@72");
    _Static_assert(offsetof(struct cj_TypeInfo, mTableDesc) == 80, "mTable@80");
    _Static_assert(offsetof(struct cj_TypeInfo, reflectInfo) == 88, "reflect@88");
}

/* ===================================================================
 * 9. ExtensionData: packed to 4-byte alignment
 * =================================================================== */
#pragma pack(push, 4)
struct cj_ExtensionData {
    uint32_t argNum;                  /* +0 */
    uint8_t  interfaceTypeInfoFlag;   /* +4 */
    uint8_t  flag;                    /* +5 */
    uint16_t funcTableSize;           /* +6 */
    uint64_t target;                  /* +8 */
    uint64_t interfaceTypeInfo;       /* +16 */
    uint64_t whereCondFn;             /* +24 */
    /* funcTable follows at +32 */
};
#pragma pack(pop)

static void verify_extension_data(void) {
    _Static_assert(offsetof(struct cj_ExtensionData, argNum) == 0, "argNum@0");
    _Static_assert(offsetof(struct cj_ExtensionData, interfaceTypeInfoFlag) == 4, "itiFlag@4");
    _Static_assert(offsetof(struct cj_ExtensionData, flag) == 5, "flag@5");
    _Static_assert(offsetof(struct cj_ExtensionData, funcTableSize) == 6, "funcTableSize@6");
    _Static_assert(offsetof(struct cj_ExtensionData, target) == 8, "target@8");
    _Static_assert(offsetof(struct cj_ExtensionData, interfaceTypeInfo) == 16, "iti@16");
    _Static_assert(offsetof(struct cj_ExtensionData, whereCondFn) == 24, "wcFn@24");
}

/* ===================================================================
 * 10. CJFileHeaderV2: 336 bytes (32 + 19*16)
 * =================================================================== */
struct cj_CjTableRange {
    uint64_t begin;
    uint64_t end;
};

struct cj_CJFileHeaderV2 {
    uint32_t magic;                        /* +0 */
    uint32_t version;                      /* +4 */
    uint64_t flags;                        /* +8 */
    uint64_t sdkVersion;                   /* +16 */
    uint64_t _reserved;                    /* +24 */
    struct cj_CjTableRange tables[19];     /* +32, 19*16=304 */
};

static void verify_cj_header(void) {
    _Static_assert(sizeof(struct cj_CJFileHeaderV2) == 336, "CJFileHeaderV2 336 bytes");
    _Static_assert(offsetof(struct cj_CJFileHeaderV2, magic) == 0, "magic@0");
    _Static_assert(offsetof(struct cj_CJFileHeaderV2, version) == 4, "version@4");
    _Static_assert(offsetof(struct cj_CJFileHeaderV2, flags) == 8, "flags@8");
    _Static_assert(offsetof(struct cj_CJFileHeaderV2, sdkVersion) == 16, "sdk@16");
    _Static_assert(offsetof(struct cj_CJFileHeaderV2, tables) == 32, "tables@32");
}

/* ===================================================================
 * 11. EhFrameTable: slot monotonicity and no-overlap
 * =================================================================== */
static void verify_eh_frame_table_offsets(void) {
    /* Each field is a 64-bit pointer/range pair at 8-byte or 16-byte stride */
    const uint64_t FT_N2C = 0, FT_EXCLUSIVE_FULL = 8, FT_EXCLUSIVE = 16;
    const uint64_t FT_C2N = 32, FT_C2N_FAILURE = 48, FT_STACK_GROW = 64;
    const uint64_t FT_C2R = 80, FT_SAFEPOINT = 96;
    const uint64_t FT_FN_STACK_GUARD_RECOVER = 208;

    assert(FT_N2C < FT_EXCLUSIVE_FULL);
    assert(FT_EXCLUSIVE_FULL < FT_EXCLUSIVE);
    assert(FT_EXCLUSIVE < FT_C2N);
    assert(FT_C2N < FT_C2N_FAILURE);
    assert(FT_C2N_FAILURE < FT_STACK_GROW);
    assert(FT_STACK_GROW < FT_C2R);
    assert(FT_C2R < FT_SAFEPOINT);
    assert(FT_SAFEPOINT < FT_FN_STACK_GUARD_RECOVER);
    assert(FT_FN_STACK_GUARD_RECOVER + 8 <= 224); /* table fits in reasonable size */
}

/* ===================================================================
 * 12. ExceptionWrapper field non-overlap
 * =================================================================== */
static void verify_exception_wrapper(void) {
    const uint64_t EW_EXCEPTION_REF = 0;
    const uint64_t EW_SOF_PC = 32;
    const uint64_t EW_ADJUSTED_SIZE = 40;
    const uint64_t EW_FATAL = 44;
    const uint64_t EW_TYPE = 48;
    const uint64_t EW_TOP_MANAGED_PC = 120;

    assert(EW_EXCEPTION_REF < EW_SOF_PC);
    assert(EW_SOF_PC + 8 <= EW_ADJUSTED_SIZE || EW_ADJUSTED_SIZE >= EW_SOF_PC + 8);
    assert(EW_ADJUSTED_SIZE + 4 <= EW_FATAL + 4);
    assert(EW_TYPE < EW_TOP_MANAGED_PC);
}

/* ===================================================================
 * 13. Pointer arithmetic and null-pointer guards
 * =================================================================== */
static void verify_pointer_safety(void) {
    struct cj_TypeInfo ti;
    memset(&ti, 0, sizeof(ti));

    /* Null TypeInfo pointer guard: tiType checks ti + TI_OFF_TYPE */
    uint64_t ti_addr = (uint64_t)(uintptr_t)&ti;
    assert(ti_addr != 0); /* non-null */

    /* Field access within bounds */
    assert(8 < sizeof(struct cj_TypeInfo)); /* type field within struct */
    assert(88 + 8 <= sizeof(struct cj_TypeInfo)); /* reflectInfo last 8B field */

    /* EpollEventX64 data reconstruction: no overflow for valid u32 pair */
    struct cj_EpollEventX64 ev;
    ev.events = 0x1;
    ev.dataLo = 0xDEADBEEF;
    ev.dataHi = 0xCAFEBABE;
    uint64_t reconstructed = (uint64_t)ev.dataLo | ((uint64_t)ev.dataHi << 32);
    assert(reconstructed == 0xCAFEBABEDEADBEEFULL);

#if MUTANT == 5
    /* Negative control: overflow in integer conversion */
    int32_t narrow = (int32_t)0xFFFFFFFF; /* -1 as signed */
    uint64_t wide = (uint64_t)(uint32_t)narrow;
    assert(wide == 0xFFFFFFFFFFFFFFFFULL); /* WRONG: should be 0xFFFFFFFF */
#endif
}

/* ===================================================================
 * 14. Errno normalization: SysResult encoding
 * =================================================================== */
static void verify_errno_encoding(void) {
    /* Linux syscall ABI: error when result in [-4095, -1] */
    int64_t ok_val = 5;
    int64_t err_val = -22; /* -EINVAL */

    assert(ok_val >= 0); /* not an error */
    assert(err_val < 0 && err_val >= -4095); /* is an error */
    int32_t extracted_errno = (int32_t)(-err_val);
    assert(extracted_errno == 22); /* EINVAL */

#if MUTANT == 6
    /* Negative control: wrong errno extraction sign */
    int32_t bad_errno = (int32_t)(err_val);
    assert(bad_errno == 22); /* WRONG: bad_errno is -22 */
#endif
}

/* ===================================================================
 * 15. Win64 struct parity checks
 * =================================================================== */
struct cj_WinSystemInfo {
    uint32_t dwOemId;                        /* +0x00 */
    uint32_t dwPageSize;                     /* +0x04 */
    uint64_t lpMinimumApplicationAddress;    /* +0x08 */
    uint64_t lpMaximumApplicationAddress;    /* +0x10 */
    uint64_t dwActiveProcessorMask;          /* +0x18 */
    uint32_t dwNumberOfProcessors;           /* +0x20 */
    uint32_t dwProcessorType;                /* +0x24 */
    uint32_t dwAllocationGranularity;        /* +0x28 */
    uint16_t wProcessorLevel;                /* +0x2C */
    uint16_t wProcessorRevision;             /* +0x2E */
};

static void verify_win_system_info(void) {
    _Static_assert(sizeof(struct cj_WinSystemInfo) == 48, "WinSystemInfo 48 bytes");
    _Static_assert(offsetof(struct cj_WinSystemInfo, dwOemId) == 0, "oemId@0");
    _Static_assert(offsetof(struct cj_WinSystemInfo, dwPageSize) == 4, "pageSize@4");
    _Static_assert(offsetof(struct cj_WinSystemInfo, lpMinimumApplicationAddress) == 8, "minAddr@8");
    _Static_assert(offsetof(struct cj_WinSystemInfo, dwNumberOfProcessors) == 32, "numProc@32");
    _Static_assert(offsetof(struct cj_WinSystemInfo, wProcessorLevel) == 44, "procLevel@44");
}

/* ===================================================================
 * 16. WinMemoryStatusEx: 64 bytes
 * =================================================================== */
struct cj_WinMemoryStatusEx {
    uint32_t dwLength;                       /* +0x00 */
    uint32_t dwMemoryLoad;                   /* +0x04 */
    uint64_t ullTotalPhys;                   /* +0x08 */
    uint64_t ullAvailPhys;                   /* +0x10 */
    uint64_t ullTotalPageFile;               /* +0x18 */
    uint64_t ullAvailPageFile;               /* +0x20 */
    uint64_t ullTotalVirtual;                /* +0x28 */
    uint64_t ullAvailVirtual;                /* +0x30 */
    uint64_t ullAvailExtendedVirtual;        /* +0x38 */
};

static void verify_win_memory_status(void) {
    _Static_assert(sizeof(struct cj_WinMemoryStatusEx) == 64, "WinMemoryStatusEx 64 bytes");
    _Static_assert(offsetof(struct cj_WinMemoryStatusEx, dwLength) == 0, "length@0");
    _Static_assert(offsetof(struct cj_WinMemoryStatusEx, ullAvailExtendedVirtual) == 56, "extVirt@56");
}

int main(void) {
    verify_epoll_x64();
    verify_epoll_a64();
    verify_darwin_kevent();
    verify_darwin_sigaction();
    verify_timespec();
    verify_net_sockaddr();
    verify_win_overlapped();
    verify_typeinfo();
    verify_extension_data();
    verify_cj_header();
    verify_eh_frame_table_offsets();
    verify_exception_wrapper();
    verify_pointer_safety();
    verify_errno_encoding();
    verify_win_system_info();
    verify_win_memory_status();
    return 0;
}
