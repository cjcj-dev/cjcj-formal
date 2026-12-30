/*
 * packages/rt_loader/src/macho_image.cj: machoIsValid64, machoNameEq, machoFindSegment,
 * machoFindSection, machoContainsAddr, machoFindCjMetadataHeader.
 *
 * The load-command walk at HEAD 1e9787ce is safe: this proves it unchanged. HEAD already rejects
 * cmdsize < 8, so control 1 is SYNTHETIC (that guard removed). Control 2 is verbatim HEAD:
 * machoFindCjMetadataHeader dereferences section_64.addr + slide without checking it.
 */
#include "bp_common.h"

typedef struct { uint64_t vmaddr, runtimeAddr, vmsize; uint32_t nsects; bool found; } MachoSegment;
typedef struct { uint64_t addr, runtimeAddr, size, offset; bool found; } MachoSection;

#ifdef NEGATIVE_CONTROL
#define CMDSIZE_BAD(cs, end, off) ((cs) > (end) - (off))                       /* SYNTHETIC mutation */
#else
#define CMDSIZE_BAD(cs, end, off) ((cs) < 8 || (cs) > (end) - (off))           /* HEAD */
#endif
/* Loop invariant, termination measure (cmdsEnd - off) and induction cut shared by the walkers. */
#define WALK_INIT(i, off) \
    VERIFY_ASSERT_MSG(cmdsEnd >= 32 && cmdsEnd <= g_size, "macho command area inside mapping"); \
    BP_HAVOC(off, off >= 32 && off <= cmdsEnd); BP_HAVOC(i, i <= ncmds)
#define WALK_STEP(i, off, cs) do { uint64_t prev_ = (off); (off) = (off) + (cs); (i) = (i) + 1; \
    VERIFY_ASSERT_MSG((off) > prev_, "macho strict progress (cmdsize == 0 loops)"); \
    VERIFY_ASSERT_MSG((off) <= cmdsEnd, "macho loop invariant"); BP_CUT(); } while (0)

static bool machoIsValid64(void)
{
    if (g_size < 32) return false;
    if (RDH(0, 4, "macho magic read") != 0xFEEDFACFu) return false;
    return !(RDH(20, 4, "macho sizeofcmds read") > g_size - 32);
}
static bool machoNameEq(uint64_t fieldAddr, const uint8_t *name, int64_t nameLen)
{
    if (nameLen < 0 || nameLen > 16) return false;
    int64_t i = 0;
    while (i < nameLen) {
        if (RD(fieldAddr + (uint64_t)i, 1, "machoNameEq read") != name[i]) return false;
        i = i + 1;
    }
    if (nameLen < 16) return RD(fieldAddr + (uint64_t)nameLen, 1, "machoNameEq read") == 0;
    return true;
}
static MachoSegment machoFindSegment(int64_t slide, const uint8_t *segName, int64_t segLen)
{
    MachoSegment out = {0, 0, 0, 0, false};
    if (!machoIsValid64() || segLen <= 0 || segLen > 16) return out;
    uint64_t ncmds = RDH(16, 4, "macho ncmds read");
    uint64_t cmdsEnd = 32 + RDH(20, 4, "macho sizeofcmds read");
    uint64_t off = 32, i = 0;
    WALK_INIT(i, off);
    while (i < ncmds && off + 8 <= cmdsEnd) {
        uint64_t lc = off;
        uint64_t cmd = RD(lc, 4, "macho load command read");
        uint64_t cmdsize = RD(lc + 4, 4, "macho load command read");
        if (CMDSIZE_BAD(cmdsize, cmdsEnd, off)) break;
        if (cmd == 0x19 && cmdsize >= 72 && machoNameEq(lc + 8, segName, segLen)) {
            out.vmaddr = RD(lc + 24, 8, "machoFindSegment field read");
            out.runtimeAddr = wadd(out.vmaddr, (uint64_t)slide);
            out.vmsize = RD(lc + 32, 8, "machoFindSegment field read");
            (void)RD(lc + 40, 8, "machoFindSegment field read");
            (void)RD(lc + 48, 8, "machoFindSegment field read");
            (void)RD(lc + 56, 4, "machoFindSegment field read");
            (void)RD(lc + 60, 4, "machoFindSegment field read");
            out.nsects = (uint32_t)RD(lc + 64, 4, "machoFindSegment field read");
            out.found = true;
            BP_REACH("macho segment found");
            return out;
        }
        WALK_STEP(i, off, cmdsize);
    }
    return out;
}
static MachoSection machoFindSection(int64_t slide, const uint8_t *segName, int64_t segLen,
                                     const uint8_t *sectName, int64_t sectLen)
{
    MachoSection out = {0, 0, 0, 0, false};
    if (!machoIsValid64() || segLen <= 0 || segLen > 16 || sectLen <= 0 || sectLen > 16) return out;
    uint64_t ncmds = RDH(16, 4, "macho ncmds read");
    uint64_t cmdsEnd = 32 + RDH(20, 4, "macho sizeofcmds read");
    uint64_t off = 32, i = 0;
    WALK_INIT(i, off);
    while (i < ncmds && off + 8 <= cmdsEnd) {
        uint64_t lc = off;
        uint64_t cmd = RD(lc, 4, "macho load command read");
        uint64_t cmdsize = RD(lc + 4, 4, "macho load command read");
        if (CMDSIZE_BAD(cmdsize, cmdsEnd, off)) break;
        if (cmd == 0x19 && cmdsize >= 72 && machoNameEq(lc + 8, segName, segLen)) {
            uint64_t nsects = RD(lc + 64, 4, "machoFindSection nsects read");
            BP_SMALL(cmdsize, 1023);
            uint64_t maxSects = (cmdsize - 72) / 80;
            uint64_t safeSects = nsects <= maxSects ? nsects : maxSects;
            uint64_t j = 0;
            BP_HAVOC(j, j <= safeSects); BP_SMALL(j, 15);
            while (j < safeSects) {
                uint64_t sec = lc + 72 + j * 80;
                if (machoNameEq(sec, sectName, sectLen)) {
                    out.addr = RD(sec + 32, 8, "machoFindSection section read");
                    out.runtimeAddr = wadd(out.addr, (uint64_t)slide);
                    out.size = RD(sec + 40, 8, "machoFindSection section read");
                    out.offset = RD(sec + 48, 4, "machoFindSection section read");
                    (void)RD(sec + 52, 4, "machoFindSection section read");
                    (void)RD(sec + 64, 4, "machoFindSection section read");
                    out.found = true;
                    BP_REACH("macho section found");
                    return out;
                }
                j = j + 1;
                VERIFY_ASSERT_MSG(j <= safeSects, "macho section loop invariant");
                BP_CUT();
            }
        }
        WALK_STEP(i, off, cmdsize);
    }
    return out;
}
static bool machoContainsAddr(int64_t slide, uint64_t addr)
{
    if (!machoIsValid64() || addr == 0) return false;
    uint64_t ncmds = RDH(16, 4, "macho ncmds read");
    uint64_t cmdsEnd = 32 + RDH(20, 4, "macho sizeofcmds read");
    uint64_t off = 32, i = 0;
    WALK_INIT(i, off);
    while (i < ncmds && off + 8 <= cmdsEnd) {
        uint64_t lc = off;
        uint64_t cmd = RD(lc, 4, "macho load command read");
        uint64_t cmdsize = RD(lc + 4, 4, "macho load command read");
        if (CMDSIZE_BAD(cmdsize, cmdsEnd, off)) break;
        if (cmd == 0x19 && cmdsize >= 72) {
            uint64_t initprot = RD(lc + 60, 4, "machoContainsAddr field read");
            uint64_t vmsize = RD(lc + 32, 8, "machoContainsAddr field read");
            if (initprot != 0 && vmsize != 0) {
                uint64_t start = wadd(RD(lc + 24, 8, "machoContainsAddr field read"), (uint64_t)slide);
                if (addr >= start && (addr - start) < vmsize) { BP_REACH("macho addr contained"); return true; }
            }
        }
        WALK_STEP(i, off, cmdsize);
    }
    return false;
}

#ifdef __CPROVER__
int main(void)
{
    bp_havoc_image(0);
    uint8_t nm[2] = {nondet_uchar(), nondet_uchar()};
    int64_t a = nondet_i64(), b = nondet_i64();
    __CPROVER_assume(a <= 2 && b <= 2);
    int which = nondet_int();
    BP_PICK(which);
    if (which == 0) (void)machoFindSegment(nondet_i64(), nm, a);
    else if (which == 1) (void)machoFindSection(nondet_i64(), nm, a, nm, b);
    else (void)machoContainsAddr(nondet_i64(), nondet_u64());
    return 0;
}
#else
static uint64_t machoFindCjMetadataHeader(int64_t slide)
{
    MachoSection s = machoFindSection(slide, (const uint8_t *)"__DATA_CONST", 12, (const uint8_t *)"__cjmetaheader", 14);
    if (!s.found || s.size < 336) return 0;
#ifdef NEGATIVE_CONTROL
    return s.runtimeAddr % 8 == 0 && *(volatile uint64_t *)(uintptr_t)s.runtimeAddr ? s.runtimeAddr : 0; /* HEAD */
#else
    uint64_t last = wadd(s.runtimeAddr, 335);                      /* GUARD (proposed) */
    if (last < s.runtimeAddr || !machoContainsAddr(slide, s.runtimeAddr) || !machoContainsAddr(slide, last)) return 0;
    return s.runtimeAddr;
#endif
}
#define N 512
static uint8_t B[N];
/* header | LC_SEGMENT_64 __DATA_CONST @32 (72 + 2*80) | LC_SYMTAB @264 (24) */
static void mk(void)
{
    memset(B, 0, N);
    put(B, N, 0, 0xFEEDFACFu, 4); put(B, N, 16, 2, 4); put(B, N, 20, 256, 4);
    put(B, N, 32, 0x19, 4); put(B, N, 36, 232, 4); memcpy(B + 40, "__DATA_CONST", 12);
    put(B, N, 56, 0x4000, 8); put(B, N, 64, 0x1000, 8); put(B, N, 88, 3, 4); put(B, N, 92, 3, 4); put(B, N, 96, 2, 4);
    memcpy(B + 104, "__cjstackmap", 12); memcpy(B + 184, "__cjmetaheader", 14);
    put(B, N, 216, 0x4010, 8); put(B, N, 224, 336, 8);
    put(B, N, 264, 2, 4); put(B, N, 268, 24, 4);
}
static void run_all(void)
{
    (void)machoFindSegment(16, (const uint8_t *)"__DATA_CONST", 12);
    (void)machoFindSegment(16, (const uint8_t *)"__NONE", 6);
    (void)machoContainsAddr(-16, rnd());
#ifndef NEGATIVE_CONTROL
    (void)machoFindCjMetadataHeader(16);
#endif
}
int main(int argc, char **argv)
{
    int c = argc > 1 ? atoi(argv[1]) : 0;
    mk();
    img_new(B, 288);
    MachoSection s = machoFindSection(16, (const uint8_t *)"__DATA_CONST", 12, (const uint8_t *)"__cjmetaheader", 14);
    VERIFY_ASSERT_MSG(s.found && s.runtimeAddr == 0x4020 && s.size == 336, "well-formed Mach-O: section found");
    VERIFY_ASSERT_MSG(machoContainsAddr(0, 0x4fff) && !machoContainsAddr(0, 0x5000), "well-formed Mach-O: contains");
#ifndef NEGATIVE_CONTROL
    VERIFY_ASSERT_MSG(machoFindCjMetadataHeader(0) == 0x4010, "well-formed Mach-O: metadata header");
#endif
    if (c == 1) { put(B, N, 16, 0xFFFFFFFFu, 4); put(B, N, 268, 0, 4); img_new(B, 288); run_all(); return 0; }
    if (c == 2) { put(B, N, 216, 8, 8); img_new(B, 288); return (int)(machoFindCjMetadataHeader(0) & 1); }
    static const uint16_t f[][2] = {{16,4},{20,4},{32,4},{36,4},{56,8},{64,8},{92,4},{96,4},{216,8},{224,8},{264,4},{268,4}};
    for (uint64_t it = 0; it < 200000; it++) {
        mk();
        uint64_t sz = rnd() % 4 ? 288 : rnd() % 512;
        for (unsigned k = 0, m = 1 + rnd() % 4; k < m; k++) {
            unsigned j = rnd() % (sizeof f / sizeof f[0]);
            put(B, N, f[j][0], edge(sz), f[j][1]);
        }
        if (rnd() % 8 == 0) B[rnd() % N] = (uint8_t)rnd();
        img_new(B, sz);
        run_all();
    }
    free(g_img);
    puts("macho parser: 200000 malformed images, no violation");
    return 0;
}
#endif
