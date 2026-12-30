/*
 * packages/rt_loader/src/pe_image.cj: peParseHeader, peRvaToAddr, peParseCoffStrOffset,
 * peMatchSectionName, peFindSection, peGetDataDirectory, and the header probe of
 * peTryMetadataSection (cjHeaderIsValid reads the first bytes of the section it is given).
 * Addresses are offsets from img.base, so BP_NONE stands for the source's 0 "not found" result.
 *
 * -DNEGATIVE_CONTROL is verbatim HEAD 1e9787ce. Native cases (argv[1]):
 *   1 peFindSection checks SizeOfRawData but reports VirtualSize: read past the file buffer
 *   2 peGetDataDirectory checks UInt32(dirIndex) but indexes with UInt64(dirIndex)
 */
#include "bp_common.h"

#define BP_NONE UINT64_MAX
typedef struct {
    bool valid; uint32_t numberOfSections, sizeOfImage, sizeOfHeaders, numDataDirectories, numberOfSymbols;
    uint64_t sectionTableOffset, dataDirectoryOffset, symbolTableOffset;
} PeHeaderInfo;
typedef struct { uint64_t addr, size; bool found; } PeSection;
typedef struct { uint64_t addr; uint32_t rva, size; bool valid; } PeDataDirectory;

static PeHeaderInfo peParseHeaderBody(void)
{
    PeHeaderInfo info = {0};
    if (g_size < 64) return info;
    if (RDH(0, 2, "pe dos magic read") != 0x5A4D) return info;
    uint64_t eLfanew = RDH(0x3C, 4, "pe e_lfanew read");
    if (eLfanew < 64 || eLfanew + 4 + 20 > g_size) return info;
    if (RD(eLfanew, 4, "pe signature read") != 0x4550) return info;
    uint64_t coffOff = eLfanew + 4;
    (void)RD(coffOff, 2, "pe coff header read");
    uint32_t numSections = (uint32_t)RD(coffOff + 2, 2, "pe coff header read");
    uint64_t ptrSymTab = RD(coffOff + 8, 4, "pe coff header read");
    uint32_t numSymbols = (uint32_t)RD(coffOff + 12, 4, "pe coff header read");
    uint64_t sizeOptHdr = RD(coffOff + 16, 2, "pe coff header read");
    uint64_t optOff = coffOff + 20;
    if (sizeOptHdr < 112 || optOff + sizeOptHdr > g_size) return info;
    if (RD(optOff, 2, "pe optional header read") != 0x20B) return info;
    uint64_t secTableOff = optOff + sizeOptHdr;
    BP_SMALL(numSections, 7);
    BP_SMALL(numSymbols, 15);
    uint64_t secTableBytes = (uint64_t)numSections * 40;
    if (secTableOff + secTableBytes > g_size) return info;
    uint32_t numRvaSizes = (uint32_t)RD(optOff + 108, 4, "pe optional header read");
    uint32_t maxDirs = (uint32_t)((sizeOptHdr - 112) / 8);
    info.valid = true;
    info.numberOfSections = numSections;
    (void)RD(optOff + 24, 8, "pe optional header read");
    (void)RD(optOff + 16, 4, "pe optional header read");
    info.sizeOfImage = (uint32_t)RD(optOff + 56, 4, "pe optional header read");
    info.sizeOfHeaders = (uint32_t)RD(optOff + 60, 4, "pe optional header read");
    info.numDataDirectories = numRvaSizes < maxDirs ? numRvaSizes : maxDirs;
    info.sectionTableOffset = secTableOff;
    info.dataDirectoryOffset = optOff + 112;
    info.symbolTableOffset = ptrSymTab;
    info.numberOfSymbols = numSymbols;
    return info;
}

#ifdef __CPROVER__
/* Entry point 3 proves these facts of peParseHeaderBody; the other entry points assume only them. */
static bool peHeaderFacts(const PeHeaderInfo *h)
{
    return !h->valid ||
           (bp_in(h->sectionTableOffset, (uint64_t)h->numberOfSections * 40) &&
            bp_in(h->dataDirectoryOffset, (uint64_t)h->numDataDirectories * 8) &&
            h->numberOfSections <= 7 && h->numberOfSymbols <= 15 && h->symbolTableOffset <= 0xFFFFFFFFu);
}
static PeHeaderInfo peParseHeader(void)
{
    PeHeaderInfo h = {nondet_bool(), nondet_uint(), nondet_uint(), nondet_uint(), nondet_uint(), nondet_uint(),
                      nondet_u64(), nondet_u64(), nondet_u64()};
    __CPROVER_assume(peHeaderFacts(&h));
    return h;
}
#else
static PeHeaderInfo peParseHeader(void) { return peParseHeaderBody(); }
#endif

static uint64_t peRvaToAddr(bool mapped, uint32_t rva)
{
    PeHeaderInfo hdr = peParseHeader();
    if (!hdr.valid) return BP_NONE;
    uint64_t rva64 = rva;
    if (mapped) {
        if (rva64 >= g_size || (hdr.sizeOfImage != 0 && rva64 >= hdr.sizeOfImage)) return BP_NONE;
        return rva64;
    }
    if (rva64 < hdr.sizeOfHeaders && rva64 < g_size) return rva64;
    uint64_t i = 0, n = hdr.numberOfSections;
    BP_HAVOC(i, i <= n); BP_SMALL(i, 7);
    while (i < n) {
        uint64_t sh = hdr.sectionTableOffset + i * 40;
        uint64_t vaddr = RD(sh + 12, 4, "peRvaToAddr section header read");
        uint64_t vsize = RD(sh + 8, 4, "peRvaToAddr section header read");
        uint64_t rawSize = RD(sh + 16, 4, "peRvaToAddr section header read");
        uint64_t rawPtr = RD(sh + 20, 4, "peRvaToAddr section header read");
        uint64_t span = vsize > rawSize ? vsize : rawSize;
        if (rva64 >= vaddr && rva64 < vaddr + span) {
            uint64_t delta = rva64 - vaddr;
            if (delta < rawSize && rawPtr + delta < g_size) { BP_REACH("pe rva resolved"); return rawPtr + delta; }
            return BP_NONE;
        }
        i = i + 1;
        VERIFY_ASSERT_MSG(i <= n, "peRvaToAddr loop invariant");
        BP_CUT();
    }
    return BP_NONE;
}

static uint64_t peParseCoffStrOffset(uint64_t sh)
{
    if (RD(sh, 1, "pe section name read") != '/') return 0;
    uint64_t acc = 0, i = 1;
    int digits = 0;
    while (i < 8) {
        uint64_t ch = RD(sh + i, 1, "pe section name read");
        if (ch == 0) break;
        if (ch < 48 || ch > 57) return 0;
        acc = acc * 10 + (ch - 48);
        digits = digits + 1;
        i = i + 1;
    }
    return digits == 0 ? 0 : acc;
}

static bool peMatchSectionName(bool mapped, const PeHeaderInfo *hdr, uint64_t sh, const uint8_t *name, int64_t nameLen)
{
    if (nameLen <= 0) return false;
#ifdef __CPROVER__
    /* Entry point 2 proves peParseCoffStrOffset for every sh with [sh, sh+8) in the image: result <= 9999999. */
    VERIFY_ASSERT_MSG(bp_in(sh, 8), "pe section name read precondition");
    uint64_t strOff = nondet_u64();
    __CPROVER_assume(strOff <= 9999999);
#else
    uint64_t strOff = peParseCoffStrOffset(sh);
#endif
    if (!mapped && strOff != 0 && hdr->symbolTableOffset != 0 && hdr->numberOfSymbols != 0) {
        uint64_t strTabOff = hdr->symbolTableOffset + (uint64_t)hdr->numberOfSymbols * 18;
        if (strTabOff + 4 <= g_size) {
            uint64_t strTabSize = RD(strTabOff, 4, "pe string table size read");
            if (strOff + (uint64_t)nameLen < strTabSize && strTabOff + strOff + (uint64_t)nameLen < g_size) {
                uint64_t p = strTabOff + strOff;
                for (int64_t k = 0; k < nameLen; k++)
                    if (RD(p + (uint64_t)k, 1, "pe long name read") != name[k]) return false;
                BP_REACH("pe long section name matched");
                return RD(p + (uint64_t)nameLen, 1, "pe long name read") == 0;
            }
        }
        return false;
    }
    if (nameLen > 8) return false;
    for (int64_t k = 0; k < nameLen; k++)
        if (RD(sh + (uint64_t)k, 1, "pe section name read") != name[k]) return false;
    if (nameLen < 8 && RD(sh + (uint64_t)nameLen, 1, "pe section name read") != 0) return false;
    return true;
}

static PeSection peFindSection(bool mapped, const uint8_t *name, int64_t nameLen)
{
    PeSection res = {BP_NONE, 0, false};
    PeHeaderInfo hdr = peParseHeader();
    if (!hdr.valid) return res;
    uint64_t i = 0, n = hdr.numberOfSections;
    BP_HAVOC(i, i <= n); BP_SMALL(i, 7);
    while (i < n) {
        uint64_t sh = hdr.sectionTableOffset + i * 40;
        if (peMatchSectionName(mapped, &hdr, sh, name, nameLen)) {
            uint64_t vsize = RD(sh + 8, 4, "peFindSection section header read");
            uint64_t vaddr = RD(sh + 12, 4, "peFindSection section header read");
            uint64_t rawSize = RD(sh + 16, 4, "peFindSection section header read");
            uint64_t rawPtr = RD(sh + 20, 4, "peFindSection section header read");
            (void)RD(sh + 36, 4, "peFindSection section header read");
            uint64_t effSize = vsize != 0 ? vsize : rawSize;
#ifndef NEGATIVE_CONTROL
            if (!mapped && effSize > rawSize) effSize = rawSize;   /* GUARD (proposed) */
#endif
            res.size = effSize;
            if (mapped) {
                if (vaddr + effSize <= g_size) { res.addr = vaddr; res.found = true; }
            } else {
                if (rawPtr + rawSize <= g_size) { res.addr = rawPtr; res.found = true; }
            }
            if (res.found) BP_REACH("pe section found");
            return res;
        }
        i = i + 1;
        VERIFY_ASSERT_MSG(i <= n, "peFindSection loop invariant");
        BP_CUT();
    }
    return res;
}

/* peTryMetadataSection: found, big enough for CjFileHeaderV2 (336), then cjHeaderIsValid reads it. */
static uint64_t peTryMetadataSection(bool mapped, const uint8_t *name, int64_t nameLen)
{
    PeSection sec = peFindSection(mapped, name, nameLen);
    if (sec.found && sec.size >= 336) {
        BP_READ_ASSERT(bp_in(sec.addr, sec.size), "peFindSection reported range inside image");
        if (RD(sec.addr, 8, "peTryMetadataSection header read") == 0x4A43) return sec.addr;
    }
    return BP_NONE;
}

static PeDataDirectory peGetDataDirectory(bool mapped, int64_t dirIndex)
{
    PeDataDirectory dd = {BP_NONE, 0, 0, false};
    PeHeaderInfo hdr = peParseHeader();
#ifdef NEGATIVE_CONTROL
    if (!hdr.valid || dirIndex < 0 || (uint32_t)((uint64_t)dirIndex & 0xFFFFFFFFu) >= hdr.numDataDirectories) return dd;
#else
    if (!hdr.valid || dirIndex < 0 || (uint64_t)dirIndex >= hdr.numDataDirectories) return dd; /* GUARD (proposed) */
#endif
    uint64_t off = wadd(hdr.dataDirectoryOffset, (uint64_t)dirIndex << 3);
    uint32_t rva = (uint32_t)RD(off, 4, "peGetDataDirectory entry read");
    uint32_t sz = (uint32_t)RD(wadd(off, 4), 4, "peGetDataDirectory entry read");
    if (rva == 0 || sz == 0) return dd;
    uint64_t resolved = peRvaToAddr(mapped, rva);
    if (resolved == BP_NONE) return dd;
    VERIFY_ASSERT_MSG(resolved < g_size, "peGetDataDirectory address inside image");
    dd.rva = rva; dd.size = sz; dd.addr = resolved; dd.valid = true;
    return dd;
}

#ifdef __CPROVER__
int main(void)
{
    bp_havoc_image(0);
    uint8_t name[3] = {nondet_uchar(), nondet_uchar(), nondet_uchar()};
    int64_t nameLen = nondet_i64();
    __CPROVER_assume(nameLen <= 3);
    bool mapped = nondet_bool();
    int which = nondet_int();
    BP_PICK(which);
    if (which == 2) {
        uint64_t sh = nondet_u64();
        __CPROVER_assume(bp_in(sh, 8));
        VERIFY_ASSERT_MSG(peParseCoffStrOffset(sh) <= 9999999, "peParseCoffStrOffset result bound");
    } else if (which == 3) {
        PeHeaderInfo h = peParseHeaderBody();
        VERIFY_ASSERT_MSG(peHeaderFacts(&h), "peParseHeader result inside image");
        if (h.valid) BP_REACH("pe header valid");
    } else if (which == 0) (void)peTryMetadataSection(mapped, name, nameLen);
    else (void)peGetDataDirectory(mapped, nondet_i64());
    return 0;
}
#else
#define N 1024
static uint8_t B[N];
/* DOS 64 | NT@64 | COFF@68 | opt@88 (112 + 2 dirs) | 2 sections@216 | strtab@296 (32) | raw@328 (336) = 664 */
static void mk(void)
{
    memset(B, 0, N);
    put(B, N, 0, 0x5A4D, 2); put(B, N, 0x3C, 64, 4); put(B, N, 64, 0x4550, 4); put(B, N, 68, 0x8664, 2);
    put(B, N, 70, 2, 2); put(B, N, 76, 278, 4); put(B, N, 80, 1, 4); put(B, N, 84, 128, 2);
    put(B, N, 88, 0x20B, 2); put(B, N, 144, 0x3000, 4); put(B, N, 148, 296, 4); put(B, N, 196, 2, 4);
    put(B, N, 200, 0x1000, 4); put(B, N, 204, 16, 4);
    memcpy(B + 216, ".header", 7); put(B, N, 224, 336, 4); put(B, N, 228, 0x1000, 4); put(B, N, 232, 336, 4); put(B, N, 236, 328, 4);
    memcpy(B + 256, "/4", 2); put(B, N, 264, 8, 4); put(B, N, 268, 0x2000, 4); put(B, N, 272, 8, 4); put(B, N, 276, 328, 4);
    put(B, N, 296, 32, 4); memcpy(B + 300, "cjmeta_header", 13);
    put(B, N, 328, 0x4A43, 8);
}
static void run_all(void)
{
    for (int m = 0; m < 2; m++) {
        (void)peTryMetadataSection(m, (const uint8_t *)".header", 7);
        (void)peTryMetadataSection(m, (const uint8_t *)"cjmeta_header", 13);
        for (int64_t d = -1; d < 4; d++) (void)peGetDataDirectory(m, d);
#ifndef NEGATIVE_CONTROL
        (void)peGetDataDirectory(m, 1LL << 32);
        (void)peGetDataDirectory(m, INT64_MAX);
#endif
    }
}
int main(int argc, char **argv)
{
    int c = argc > 1 ? atoi(argv[1]) : 0;
    mk();
    img_new(B, 664);
    VERIFY_ASSERT_MSG(peTryMetadataSection(false, (const uint8_t *)".header", 7) == 328, "well-formed PE: .header found");
    PeSection l = peFindSection(false, (const uint8_t *)"cjmeta_header", 13);
    VERIFY_ASSERT_MSG(l.found && l.addr == 328 && l.size == 8, "well-formed PE: long name found");
    PeDataDirectory d = peGetDataDirectory(false, 0);
    VERIFY_ASSERT_MSG(d.valid && d.addr == 328 && d.size == 16, "well-formed PE: data directory resolved");
    if (c == 1) { put(B, N, 224, 336, 4); put(B, N, 232, 0, 4); put(B, N, 236, 664, 4); img_new(B, 664); run_all(); return 0; }
    if (c == 2) { (void)peGetDataDirectory(false, 1LL << 32); return 0; }
    static const uint16_t f[][2] = {{0x3C,4},{70,2},{76,4},{80,4},{84,2},{144,4},{148,4},{196,4},{200,4},{204,4},
        {224,4},{228,4},{232,4},{236,4},{264,4},{268,4},{272,4},{276,4},{296,4}};
    for (uint64_t it = 0; it < 200000; it++) {
        mk();
        uint64_t sz = rnd() % 4 ? 664 : rnd() % 1024;
        for (unsigned k = 0, m = 1 + rnd() % 4; k < m; k++) {
            unsigned j = rnd() % (sizeof f / sizeof f[0]);
            put(B, N, f[j][0], edge(sz), f[j][1]);
        }
        if (rnd() % 4 == 0) B[257 + rnd() % 7] = (uint8_t)('0' + rnd() % 11);
        if (rnd() % 8 == 0) B[rnd() % N] = (uint8_t)rnd();
        img_new(B, sz);
        run_all();
    }
    free(g_img);
    puts("pe parser: 200000 malformed images, no violation");
    return 0;
}
#endif
