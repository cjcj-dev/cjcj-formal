/*
 * packages/rt_loader/src/elf_image.cj: elfIsValid64, elfEntry, elfFindSection, elfFindSymbolAddr,
 * and the program-header loop of elfMainLoadBias. omCStrEquals comes from object_model.cj.
 * elf_image.cj has no PT_DYNAMIC / DT_* parser, so there is none to model here.
 *
 * -DNEGATIVE_CONTROL is verbatim HEAD 1e9787ce. Native cases (argv[1]):
 *   1 e_shoff + e_shnum*e_shentsize wraps    2 strtab sh_offset + sh_size wraps
 *   3 symtab sh_offset + sh_size wraps       4 unterminated .strtab at end of mapping
 *   5 e_phoff wraps                          6 e_phentsize < 56
 */
/*
 * Differences from HEAD in both builds: the symbol loop also stops when off + stride wraps, and
 * elfMainLoadBias returns 0 for an invalid image where HEAD goes on to read e_entry.
 */
#include "bp_common.h"

typedef struct { uint64_t addr, size, offset; bool found; } ElfSection;

#ifdef NEGATIVE_CONTROL
#define RANGE_BAD(off, len) (wadd((off), (len)) > g_size)          /* HEAD: off + len > m.size */
#else
#define RANGE_BAD(off, len) (!bp_in((off), (len)))                 /* GUARD (proposed) */
#endif

static bool elfIsValid64(void)
{
    if (g_size < 64) return false;
    return RDH(0, 4, "elf ident read") == 0x464c457fu && RDH(4, 1, "elf class read") == 2 &&
           RDH(5, 1, "elf data read") == 1;
}
static uint64_t elfEntry(void) { return RDH(24, 8, "elf e_entry read"); }

static ElfSection elfFindSection(const uint8_t *name, uint64_t nameLen)
{
    ElfSection res = {0, 0, 0, false};
    if (!elfIsValid64()) return res;
    uint64_t shoff = RDH(40, 8, "elf e_shoff read");
    uint64_t shentsize = RDH(58, 2, "elf e_shentsize read");
    uint64_t shnum = RDH(60, 2, "elf e_shnum read");
    BP_SMALL(shnum, 3);
    uint64_t shstrndx = RDH(62, 2, "elf e_shstrndx read");
    if (shoff == 0 || shentsize < 64 || shstrndx >= shnum || RANGE_BAD(shoff, shnum * shentsize)) return res;
    uint64_t strHdr = wadd(shoff, shstrndx * shentsize);
    uint64_t strOff = RD(wadd(strHdr, 24), 8, "elfFindSection shstrtab header read");
    uint64_t strSize = RD(wadd(strHdr, 32), 8, "elfFindSection shstrtab header read");
    if (RANGE_BAD(strOff, strSize)) return res;
    uint64_t i = 0;
    BP_HAVOC(i, i <= shnum); BP_SMALL(i, 3);
    while (i < shnum) {
        uint64_t sh = wadd(shoff, i * shentsize);
        uint64_t nameOff = RD(sh, 4, "elfFindSection section header read");
        if (nameOff + nameLen < strSize) {
            uint64_t p = wadd(strOff, nameOff);
            uint64_t k = 0;
            bool eq = true;
            while (k < nameLen) {
                if (RD(wadd(p, k), 1, "elfFindSection name read") != name[k]) { eq = false; break; }
                k = k + 1;
            }
            if (eq && RD(wadd(p, nameLen), 1, "elfFindSection name read") == 0) {
                res.addr = RD(wadd(sh, 16), 8, "elfFindSection section header read");
                res.offset = RD(wadd(sh, 24), 8, "elfFindSection section header read");
                res.size = RD(wadd(sh, 32), 8, "elfFindSection section header read");
                res.found = true;
                BP_REACH("elf section found");
                return res;
            }
        }
        i = i + 1;
        VERIFY_ASSERT_MSG(i <= shnum, "elfFindSection loop invariant");
        BP_CUT();
    }
    return res;
}

/* object_model.cj omCStrEquals(lhs, rhs): HEAD has no limit on lhs. */
static bool omCStrEquals(uint64_t lhs, const uint8_t *rhs, uint64_t limit)
{
    uint64_t i = 0;
    (void)limit;
    while (true) {
#ifndef NEGATIVE_CONTROL
        if (i >= limit) return false;                              /* GUARD (proposed) */
#endif
        uint64_t c = RD(wadd(lhs, i), 1, "elfFindSymbolAddr symbol name read");
        if (c != rhs[i]) return false;
        if (c == 0) return true;
        i += 1;
    }
}

/* The symbol loop of elfFindSymbolAddr, split out so CBMC can prove it for any in-range tables. */
static bool elfScanSymbols(uint64_t bias, const uint8_t *symName, uint64_t symOff, uint64_t symSize,
                           uint64_t stride, uint64_t strOff, uint64_t strSize, uint64_t *out)
{
    uint64_t off = 0;
    BP_HAVOC(off, off <= symSize && (off == 0 || stride <= symSize));
    while (wadd(off, stride) <= symSize && wadd(off, stride) > off) {
        uint64_t sym = wadd(symOff, off);
        uint64_t stName = RD(sym, 4, "elfFindSymbolAddr symbol read");
        uint64_t stShndx = RD(wadd(sym, 6), 2, "elfFindSymbolAddr symbol read");
        uint64_t stVal = RD(wadd(sym, 8), 8, "elfFindSymbolAddr symbol read");
        if (stShndx != 0 && stName < strSize) {
            BP_REACH("elf symbol compared");
            if (omCStrEquals(wadd(strOff, stName), symName, strSize - stName))
                { *out = wadd(stVal, bias); return true; }
        }
        uint64_t prev = off;
        off = wadd(off, stride);
        VERIFY_ASSERT_MSG(off > prev && off <= symSize, "elfFindSymbolAddr strict progress");
        BP_CUT();
    }
    return false;
}

static uint64_t elfFindSymbolAddr(uint64_t bias, const uint8_t *symName)
{
    if (!elfIsValid64()) return 0;
    uint64_t shoff = RDH(40, 8, "elf e_shoff read");
    uint64_t shentsize = RDH(58, 2, "elf e_shentsize read");
    uint64_t shnum = RDH(60, 2, "elf e_shnum read");
    BP_SMALL(shnum, 3);
    if (shoff == 0 || shentsize < 64 || RANGE_BAD(shoff, shnum * shentsize)) return 0;
    uint64_t i = 0;
    BP_HAVOC(i, i <= shnum); BP_SMALL(i, 3);
    while (i < shnum) {
        uint64_t sh = wadd(shoff, i * shentsize);
        uint64_t shType = RD(wadd(sh, 4), 4, "elfFindSymbolAddr section header read");
        if (shType == 11 || shType == 2) {
            uint64_t symOff = RD(wadd(sh, 24), 8, "elfFindSymbolAddr section header read");
            uint64_t symSize = RD(wadd(sh, 32), 8, "elfFindSymbolAddr section header read");
            uint64_t strIdx = RD(wadd(sh, 40), 4, "elfFindSymbolAddr section header read");
            BP_SMALL(strIdx, 3);
            uint64_t entSize = RD(wadd(sh, 56), 8, "elfFindSymbolAddr section header read");
            uint64_t stride = entSize >= 24 ? entSize : 24;
            if (strIdx < shnum && !RANGE_BAD(symOff, symSize)) {
                uint64_t strSh = wadd(shoff, strIdx * shentsize);
                uint64_t strOff = RD(wadd(strSh, 24), 8, "elfFindSymbolAddr strtab header read");
                uint64_t strSize = RD(wadd(strSh, 32), 8, "elfFindSymbolAddr strtab header read");
                if (!RANGE_BAD(strOff, strSize)) {
#ifdef __CPROVER__
                    /* Entry point 3 proves elfScanSymbols; here only its precondition is checked. */
#ifndef NEGATIVE_CONTROL
                    VERIFY_ASSERT_MSG(stride >= 24 && bp_in(symOff, symSize) && bp_in(strOff, strSize),
                                      "elfFindSymbolAddr tables inside image");
#endif
                    BP_REACH("elf symbol table accepted");
#else
                    uint64_t found = 0;
                    if (elfScanSymbols(bias, symName, symOff, symSize, stride, strOff, strSize, &found)) return found;
#endif
                }
            }
        }
        i = i + 1;
        VERIFY_ASSERT_MSG(i <= shnum, "elfFindSymbolAddr loop invariant");
        BP_CUT();
    }
    return 0;
}

/* elfMainLoadBias, with procAuxvGet replaced by its result. */
static uint64_t elfMainLoadBias(uint64_t atPhdr, uint64_t atEntry)
{
    if (!elfIsValid64()) return 0;
    if (atPhdr != 0) {
        uint64_t phoff = RDH(32, 8, "elf e_phoff read");
        uint64_t phentsize = RDH(54, 2, "elf e_phentsize read");
        uint64_t phnum = RDH(56, 2, "elf e_phnum read");
        BP_SMALL(phnum, 3);
        uint64_t i = 0;
        BP_HAVOC(i, i <= phnum); BP_SMALL(i, 3);
#ifdef NEGATIVE_CONTROL
        while (i < phnum && wadd(phoff, (i + 1) * phentsize) <= g_size) {
#else
        while (phentsize >= 56 && i < phnum && bp_in(phoff, (i + 1) * phentsize)) { /* GUARD (proposed) */
#endif
            uint64_t ph = wadd(phoff, i * phentsize);
            if (RD(ph, 4, "elfMainLoadBias program header read") == 6) {
                BP_REACH("elf PT_PHDR found");
                return wsub(atPhdr, RD(wadd(ph, 16), 8, "elfMainLoadBias program header read"));
            }
            i = i + 1;
            VERIFY_ASSERT_MSG(i <= phnum, "elfMainLoadBias loop invariant");
            BP_CUT();
        }
    }
    return wsub(atEntry, elfEntry());
}

#ifdef __CPROVER__
int main(void)
{
    bp_havoc_image(0);
    uint8_t name[3] = {nondet_uchar(), nondet_uchar(), 0};
    int which = nondet_int();
    BP_PICK(which);
    if (which == 0) (void)elfFindSection(name, 2);
    else if (which == 1) (void)elfFindSymbolAddr(nondet_u64(), name);
    else if (which == 3) {
        uint64_t symOff = nondet_u64(), symSize = nondet_u64(), strOff = nondet_u64(), strSize = nondet_u64();
        uint64_t stride = nondet_u64(), out;
        __CPROVER_assume(stride >= 24 && bp_in(symOff, symSize) && bp_in(strOff, strSize));
        (void)elfScanSymbols(nondet_u64(), name, symOff, symSize, stride, strOff, strSize, &out);
    } else (void)elfMainLoadBias(nondet_u64(), nondet_u64());
    return 0;
}
#else
#define N 512
static uint8_t B[N];
static void sh(unsigned i, uint32_t nm, uint32_t ty, uint64_t addr, uint64_t off, uint64_t sz, uint32_t link)
{
    uint64_t o = 192 + 64 * i;
    put(B, N, o, nm, 4); put(B, N, o + 4, ty, 4); put(B, N, o + 16, addr, 8); put(B, N, o + 24, off, 8);
    put(B, N, o + 32, sz, 8); put(B, N, o + 40, link, 4); put(B, N, o + 56, ty == 2 ? 24 : 0, 8);
}
/* 64 ehdr | 56 phdr@64 | strtab@128 (32) | symtab@160 (24) | 3 shdr@192 */
static void mk(void)
{
    memset(B, 0, N);
    memcpy(B, "\x7f" "ELF\2\1", 6);
    put(B, N, 24, 0x1000, 8); put(B, N, 32, 64, 8); put(B, N, 40, 192, 8);
    put(B, N, 54, 56, 2); put(B, N, 56, 1, 2); put(B, N, 58, 64, 2); put(B, N, 60, 3, 2); put(B, N, 62, 1, 2);
    put(B, N, 64, 6, 4); put(B, N, 80, 0x40, 8);
    memcpy(B + 128, "\0.text\0sym\0", 11);
    put(B, N, 160, 7, 4); put(B, N, 166, 1, 2); put(B, N, 168, 0x77, 8);
    sh(0, 1, 1, 0x1000, 0, 16, 0); sh(1, 0, 3, 0, 128, 32, 0); sh(2, 0, 2, 0, 160, 24, 1);
}
static void run_all(void)
{
    (void)elfFindSection((const uint8_t *)".text", 5);
    (void)elfFindSection((const uint8_t *)"cjmeta_header", 13);
    (void)elfFindSymbolAddr(1, (const uint8_t *)"sym");
    (void)elfMainLoadBias(0x5000, 0x6000);
}
int main(int argc, char **argv)
{
    int c = argc > 1 ? atoi(argv[1]) : 0;
    mk();
    img_new(B, 384);
    ElfSection s = elfFindSection((const uint8_t *)".text", 5);
    VERIFY_ASSERT_MSG(s.found && s.addr == 0x1000 && s.size == 16, "well-formed ELF: .text found");
    VERIFY_ASSERT_MSG(elfFindSymbolAddr(1, (const uint8_t *)"sym") == 0x78, "well-formed ELF: symbol found");
    uint64_t n = 384;
    switch (c) {
        case 1: put(B, N, 40, 0 - 64ULL, 8); put(B, N, 60, 1, 2); put(B, N, 62, 0, 2); break;
        case 2: put(B, N, 192 + 64 + 24, 64, 8); put(B, N, 192 + 64 + 32, 0 - 64ULL, 8);
                put(B, N, 192, 0x10000, 4); break;
        case 3: put(B, N, 192 + 128 + 24, 0 - 24ULL, 8); break;
        case 4: memcpy(B + 384, "sy", 2); n = 386; put(B, N, 192 + 64 + 24, 384, 8);
                put(B, N, 192 + 64 + 32, 2, 8); put(B, N, 160, 0, 4); break;
        case 5: put(B, N, 32, 0 - 56ULL, 8); break;
        case 6: memset(B + 380, 0, 4); put(B, N, 380, 6, 4); put(B, N, 32, 380, 8); put(B, N, 54, 4, 2);
                put(B, N, 60, 0, 2); break;
        default: break;
    }
    img_new(B, n);
    run_all();
    if (c) return 0;
    static const uint16_t f[][2] = {{32,8},{40,8},{54,2},{56,2},{58,2},{60,2},{62,2},{192,4},{216,8},{224,8},{256,4},
        {280,8},{288,8},{320,4},{324,4},{344,8},{352,8},{360,4},{376,8},{160,4},{166,2},{4,1}};
    for (uint64_t it = 0; it < 200000; it++) {
        mk();
        uint64_t sz = rnd() % 4 ? 384 : rnd() % 512;
        for (unsigned k = 0, m = 1 + rnd() % 4; k < m; k++) {
            unsigned j = rnd() % (sizeof f / sizeof f[0]);
            put(B, N, f[j][0], edge(sz), f[j][1]);
        }
        if (rnd() % 8 == 0) B[rnd() % N] = (uint8_t)rnd();
        img_new(B, sz);
        run_all();
    }
    free(g_img);
    puts("elf parser: 200000 malformed images, no violation");
    return 0;
}
#endif
