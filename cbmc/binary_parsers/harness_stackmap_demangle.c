/*
 * Part A, packages/rt_obj/stackmap.cj: BitsCursor, decodeVarInt, FramePrologueView.decode,
 * StackMapTableView (decode, pcOffsetAt, findRow, getDerivedPtrRows), SlotTableView.decode,
 * StackSlotStream.nextSlotAddr / countSlots.
 * Part B, packages/rt_eh/src/demangle_decompress.cj, whole file, with its helpers from
 * demangle_text.cj (dmAlloc, dmCell, dmAt, dmSub, dmFrom, dmCat, dmCat3, dmEq, ...).
 *
 * HEAD's stackmap decoder takes no buffer length. This harness gives it one (g_size).
 *
 * -DNEGATIVE_CONTROL native cases (argv[1]); 1-5 and 7 are verbatim HEAD 1e9787ce:
 *   1 getBits always loads 5 bytes: over-read at the end of the record
 *   2 u32 rowBits * recordNum wraps, so nextTable points at the wrong place
 *   3 getDerivedPtrRows: totalDerivedRows + 1 wraps
 *   4 run-length bomb: 38 bits expand to 31 * 0xFFFFFFFF slots
 *   5 findRow: (left + right) wraps in u32 and the search stops converging
 *   6 SYNTHETIC: dmAlloc without its capacity check (HEAD has the check)
 *   7 dcGetNumber: base-62 value wraps in u64 and names a valid tree entry
 */
#include "bp_common.h"

/* ---------------------------------------------------------------- Part A: stackmap.cj */

#define SM_MAX_ROW_BITS 1024u  /* GUARD (proposed): 32 + 8 fields of at most 64 bits is 544 */
#define SM_MAX_SLOTS 1048576u  /* GUARD (proposed): slots one frame may describe */

typedef struct { uint64_t addr; uint32_t bitPos; } BitsCursor;

#ifdef __CPROVER__
/* Entry point 9 proves this read for every cursor; the other entry points then use any 40-bit value. */
static bool g_bits_proved;
#endif
static uint64_t connect5BytesLE(BitsCursor c)
{
#ifdef __CPROVER__
    if (g_bits_proved) return nondet_u64() & 0xFFFFFFFFFFULL;
#endif
#ifdef NEGATIVE_CONTROL
    return RD(c.addr, 4, "stackmap getBits read") | (RD(wadd(c.addr, 4), 1, "stackmap getBits read") << 32);
#else
    if (bp_in(c.addr, 5))
        return RD(c.addr, 4, "stackmap getBits read") | (RD(c.addr + 4, 1, "stackmap getBits read") << 32);
    uint64_t v = 0;                                            /* GUARD (proposed): zero past the end */
    for (unsigned i = 0; i < 4; i++)
        if (bp_in(c.addr, (uint64_t)i + 1)) v |= RD(c.addr + i, 1, "stackmap getBits read") << (8 * i);
    return v;
#endif
}
static uint32_t getBits(BitsCursor c, uint32_t bitLen)
{
    if (bitLen == 0) return 0;
    uint64_t shifted = connect5BytesLE(c) >> (c.bitPos & 7);
    if (bitLen >= 32) return (uint32_t)(shifted & 0xFFFFFFFFu);
    return (uint32_t)(shifted & ((1ULL << (bitLen & 31)) - 1));
}
static BitsCursor next(BitsCursor c, uint64_t bitsLen)
{
#ifdef NEGATIVE_CONTROL
    bitsLen &= 0xFFFFFFFFu;                                    /* HEAD: UInt32 parameter */
#endif
    BitsCursor o = {wadd(c.addr, bitsLen >> 3), c.bitPos + (uint32_t)(bitsLen & 7)};
    if (o.bitPos >= 8) { o.addr = wadd(o.addr, 1); o.bitPos -= 8; }
    return o;
}
typedef struct { uint32_t value, bitLen; } VarInt;
static VarInt decodeVarInt(BitsCursor b)
{
    uint32_t tag = getBits(b, 4);
    if (tag <= 11) return (VarInt){tag, 4};
    BitsCursor p = next(b, 4);
    uint32_t len = tag == 12 ? 8 : tag == 13 ? 16 : tag == 14 ? 24 : 32;
    return (VarInt){getBits(p, len), len + 4};
}
static uint32_t take(BitsCursor *cur) { VarInt v = decodeVarInt(*cur); *cur = next(*cur, v.bitLen); return v.value; }

typedef struct { uint32_t frameSize, slotFormat, savedRegCount, savedAbove; BitsCursor nextTable; } FramePrologueView;
static FramePrologueView prologueDecode(void)
{
    FramePrologueView v = {0};
    BitsCursor cur = {0, 0};
    v.frameSize = take(&cur);
    v.slotFormat = take(&cur);
    uint32_t mask = take(&cur), count = 0, above = 0;
#ifdef __CPROVER__
    mask = nondet_uint(); count = nondet_uint(); above = nondet_uint();
    cur.addr = nondet_u64(); cur.bitPos = nondet_uint();
    __CPROVER_assume(count <= 32 && above <= count && cur.bitPos < 8);
    __CPROVER_assume(mask == 0 || count < 32);
#endif
    while (mask != 0) {
        if (mask & 1) {
            uint32_t off = take(&cur);
            count += 1;
            if (off > 1) above += 1;
        }
        uint32_t prev = mask;
        mask >>= 1;
        VERIFY_ASSERT_MSG(mask < prev && count <= 32, "prologue register loop terminates");
        BP_CUT();
    }
    v.savedRegCount = count; v.savedAbove = above; v.nextTable = cur;
    return v;
}
typedef struct {
    uint32_t recordNum, regBits, slotBits, lineBits, deriveBits, rowBitsLen; bool bad; BitsCursor data, nextTable;
} StackMapTableView;
static StackMapTableView tableDecode(BitsCursor cur, uint32_t format, bool hasSP)
{
    StackMapTableView t = {0};
    t.recordNum = take(&cur); t.regBits = take(&cur); t.slotBits = take(&cur);
    t.lineBits = take(&cur); t.deriveBits = take(&cur);
    uint64_t rowBits = 32 + (uint64_t)t.regBits + t.slotBits + t.lineBits + t.deriveBits;
    if (hasSP) { rowBits += take(&cur); rowBits += take(&cur); }
    if (format & 2) { rowBits += take(&cur); rowBits += take(&cur); }
    uint32_t pad = take(&cur);
    t.data = next(cur, pad);
#ifdef NEGATIVE_CONTROL
    t.rowBitsLen = (uint32_t)(rowBits & 0xFFFFFFFFu);          /* HEAD: u32 sum and u32 product */
    uint32_t total = wmul32(t.rowBitsLen, t.recordNum);
    VERIFY_ASSERT_MSG(rowBits <= 0xFFFFFFFFu && (t.recordNum == 0 || rowBits <= 0xFFFFFFFFu / t.recordNum),
                      "stackmap rowBits * recordNum does not wrap");
    t.nextTable = next(t.data, total);
#else
    if (rowBits > SM_MAX_ROW_BITS) { t.bad = true; return t; } /* GUARD (proposed) */
    t.rowBitsLen = (uint32_t)rowBits;
    t.nextTable = next(t.data, rowBits * t.recordNum);         /* GUARD (proposed): u64 product */
#endif
    BP_REACH("stackmap table decoded");
    return t;
}
static uint32_t pcOffsetAt(const StackMapTableView *t, uint32_t row)
{
#ifdef NEGATIVE_CONTROL
    return getBits(next(t->data, wmul32(row, t->rowBitsLen)), 32);
#else
    return getBits(next(t->data, (uint64_t)row * t->rowBitsLen), 32);
#endif
}
#ifndef __CPROVER__
static bool g_abstract_pc; /* case 5: a sorted table far larger than memory, only the arithmetic matters */
#endif
static uint32_t rowPc(const StackMapTableView *t, uint32_t row)
{
#ifndef __CPROVER__
    if (g_abstract_pc) return row < t->recordNum - 1 ? 1 : 3;
#endif
    return pcOffsetAt(t, row);
}
/* Returns the row, or -1 for a miss. */
static int64_t findRow(const StackMapTableView *t, uint32_t target)
{
    if (t->recordNum == 0) return -1;
    uint32_t left = 0, right = t->recordNum - 1;
    uint32_t l = rowPc(t, left), r = rowPc(t, right);
    if (target < l || target > r) return -1;
    if (l == target) return left;
    if (r == target) return right;
#ifdef __CPROVER__
    left = nondet_uint(); right = nondet_uint();
    __CPROVER_assume(right < t->recordNum && left <= t->recordNum);
#endif
    while (left <= right) {
        uint32_t span = right - left;
#ifdef NEGATIVE_CONTROL
        uint32_t mid = wadd32(left, right) >> 1;
#else
        uint32_t mid = left + ((right - left) >> 1);           /* GUARD (proposed) */
#endif
        VERIFY_ASSERT_MSG(mid >= left && mid <= right, "stackmap findRow midpoint inside [left, right]");
        uint32_t pc = rowPc(t, mid);
        if (pc == target) return mid;
        if (pc < target) left = mid + 1;
        else { if (mid == 0) break; right = mid - 1; }
        VERIFY_ASSERT_MSG(left > right || right - left < span, "stackmap findRow converges");
        BP_CUT();
    }
    return -1;
}
static uint32_t derivePtrIdxAt(const StackMapTableView *t, uint32_t row)
{
    uint32_t skip = wadd32(wadd32(32, t->regBits), wadd32(t->slotBits, t->lineBits));
#ifdef NEGATIVE_CONTROL
    return getBits(next(t->data, wadd32(wmul32(row, t->rowBitsLen), skip)), t->deriveBits);
#else
    return getBits(next(t->data, (uint64_t)row * t->rowBitsLen + skip), t->deriveBits);
#endif
}
static uint32_t getDerivedPtrRows(const StackMapTableView *t, uint32_t currentStart, uint32_t total)
{
    if (currentStart == 0 || currentStart > total) return 0;
#ifndef NEGATIVE_CONTROL
    if (total == 0xFFFFFFFFu) return 0;                        /* GUARD (proposed) */
#endif
    uint32_t nextStart = wadd32(total, 1), r = 0;
#ifdef __CPROVER__
    r = nondet_uint();
    __CPROVER_assume(r <= t->recordNum);
    if (nondet_bool()) { nextStart = nondet_uint(); __CPROVER_assume(nextStart > currentStart && nextStart <= total); }
#endif
    while (r < t->recordNum) {
        uint32_t cand = derivePtrIdxAt(t, r);
        if (cand > currentStart && cand < nextStart) {
            nextStart = cand;
            if (nextStart == currentStart + 1) break;
        }
        r += 1;
        BP_CUT();
    }
    VERIFY_ASSERT_MSG(nextStart > currentStart && nextStart - 1 <= total, "getDerivedPtrRows result inside table");
    return nextStart - currentStart;
}
typedef struct {
    BitsCursor bits; uint64_t slotCursor, wordBytes, literalBase, onesCursor, pendingOnes;
    uint32_t remaining, curMask, budget; bool compressed;
} StackSlotStream;
static uint32_t ctz32(uint32_t v) { return (uint32_t)__builtin_ctz(v); }
static uint64_t nextSlotAddr(StackSlotStream *s)
{
    while (true) {
        if (s->curMask != 0) {
            uint32_t bit = ctz32(s->curMask);
            s->curMask &= s->curMask - 1;
            return wsub(s->literalBase, (uint64_t)bit * s->wordBytes);
        }
        if (s->pendingOnes != 0) {
            uint64_t a = s->onesCursor;
            s->onesCursor = wsub(s->onesCursor, s->wordBytes);
            s->pendingOnes -= 1;
            return a;
        }
        if (s->remaining == 0) return 0;
        uint32_t before = s->remaining;
        if (s->compressed) {
            bool isLiteral = getBits(s->bits, 1) != 0;
            s->bits = next(s->bits, 1);
            s->remaining -= 1;
            if (!isLiteral) {
                if (s->remaining < 5) { s->remaining = 0; return 0; }
                bool ones = getBits(s->bits, 1) != 0;
                VarInt run = decodeVarInt(next(s->bits, 1));
                uint32_t consumed = 1 + run.bitLen;
                if (run.value == 0 || consumed > s->remaining) { s->remaining = 0; return 0; }
                uint64_t count = (uint64_t)run.value * 31;
#ifndef NEGATIVE_CONTROL
                if (count > s->budget) { s->remaining = 0; return 0; } /* GUARD (proposed) */
                s->budget -= (uint32_t)count;
#endif
                if (ones) {
                    VERIFY_ASSERT_MSG(count <= SM_MAX_SLOTS, "stackmap run-length expansion is bounded");
                    s->onesCursor = s->slotCursor;
                    s->pendingOnes = count;
                    BP_REACH("stackmap ones run");
                }
                s->slotCursor = wsub(s->slotCursor, count * s->wordBytes);
                s->bits = next(s->bits, consumed);
                s->remaining -= consumed;
                VERIFY_ASSERT_MSG(s->remaining < before, "stackmap slot stream progress");
                BP_CUT();
                continue;
            }
        }
        uint32_t maxChunk = s->compressed ? 31 : 32;
        uint32_t length = s->remaining < maxChunk ? s->remaining : maxChunk;
        if (length == 0) { s->remaining = 0; return 0; }
        s->literalBase = s->slotCursor;
        s->curMask = getBits(s->bits, length);
        s->slotCursor = wsub(s->slotCursor, (uint64_t)length * s->wordBytes);
        s->bits = next(s->bits, length);
        s->remaining -= length;
        VERIFY_ASSERT_MSG(s->remaining < before, "stackmap slot stream progress");
        BP_CUT();
    }
}

/* ---------------------------------------------------------------- Part B: demangle_*.cj */

enum { DM_CAP = 0, DM_USED = 8, DM_OVF = 16, DM_MN = 40, DM_REC = 64, DM_TN = 72, DM_TB = 80, DM_TC = 88,
       DM_DCI = 96, DM_DEC = 104, DM_OUTIDX = 112, DM_SPARE_DI = 192, DM_HDR_BYTES = 512 };
#define DM_NPOS UINT64_MAX

/* `cx` is offset 0; the arena is exactly g_size bytes. */
#ifdef __CPROVER__
#define DW 68 /* header plus a two-entry tree at 512 keep their values; other arena bytes are nondet */
static uint64_t g_w[DW];
#endif
static uint64_t m64(uint64_t o)
{
    BP_READ_ASSERT(bp_in(o, 8), "demangle arena read");
#ifdef __CPROVER__
    return o < DW * 8 ? g_w[o >> 3] : nondet_u64();
#else
    return bp_ld(o, 8);
#endif
}
static void w64(uint64_t o, uint64_t v)
{
    BP_READ_ASSERT(bp_in(o, 8), "demangle arena write");
#ifdef __CPROVER__
    if (o < DW * 8) g_w[o >> 3] = v;
#else
    uint8_t *p = (uint8_t *)((uintptr_t)g_img + (uintptr_t)o);
    for (unsigned i = 0; i < 8; i++) p[i] = (uint8_t)(v >> (8 * i));
#endif
}
static void mcopy(uint64_t d, uint64_t s, uint64_t n)
{
    BP_READ_ASSERT(bp_in(d, n) && bp_in(s, n), "demangle arena copy");
#ifndef __CPROVER__
    if (n) memcpy(g_img + d, g_img + s, n);
#else
    (void)d; (void)s; (void)n;
#endif
}
#define hg(f) m64(f)
#define hs(f, v) w64((f), (v))
static uint64_t dmLen(uint64_t s) { return s & 0xFFFFFFFFu; }
static uint64_t dmStr(uint64_t off, uint64_t len) { return (off << 32) | len; }
static uint64_t dmAlloc(uint64_t bytes)
{
    uint64_t used = hg(DM_USED), need = (bytes + 7) & ~7ULL;
#ifndef NEGATIVE_CONTROL
    if (need > hg(DM_CAP) - used) { hs(DM_OVF, 1); return 0; } /* HEAD */
#endif                                                         /* SYNTHETIC mutation: check removed */
    hs(DM_USED, used + need);
    VERIFY_ASSERT_MSG(used + need <= hg(DM_CAP), "demangle expansion bounded by arena");
    return used;
}
static uint64_t dmCell(uint64_t v)
{
    uint64_t off = dmAlloc(8), a = off == 0 ? DM_SPARE_DI : off;
    w64(a, v);
    return a;
}
static uint8_t dmAt(uint64_t s, uint64_t i)
{
    if (i >= dmLen(s)) return 0;
    return (uint8_t)RD((s >> 32) + i, 1, "demangle dmAt read");
}
static uint64_t dmSub(uint64_t s, uint64_t index, uint64_t len)
{
    uint64_t total = dmLen(s);
    if (index > total || len > total - index) return 0;
    return dmStr((s >> 32) + index, len);
}
static uint64_t dmFrom(uint64_t s, uint64_t index) { return index >= dmLen(s) ? 0 : dmSub(s, index, dmLen(s) - index); }
static uint64_t dmCat(uint64_t a, uint64_t b)
{
    uint64_t la = dmLen(a), lb = dmLen(b);
    if (lb == 0) return a;
    if (la == 0) return b;
    uint64_t off = dmAlloc(la + lb);
    if (off == 0) return 0;
    mcopy(off, a >> 32, la);
    mcopy(off + la, b >> 32, lb);
    return dmStr(off, la + lb);
}
static uint64_t dmCat3(uint64_t a, uint64_t b, uint64_t c) { return dmCat(dmCat(a, b), c); }
static bool dmIsDigit(uint8_t c) { return c >= 48 && c <= 57; }
static uint64_t dmBase62(uint8_t c)
{
    if (dmIsDigit(c)) return (uint64_t)c - 48;
    if (c >= 65 && c <= 90) return (uint64_t)c - 55;
    if (c >= 97 && c <= 122) return (uint64_t)c - 61;
    return 62;
}
static bool dcIsAlnum(uint8_t c) { return dmBase62(c) < 62; }
static uint64_t dcTreeAddr(uint64_t i) { return hg(DM_TB) + i * 16; }
static uint64_t dcTreeStr(uint64_t s, uint64_t i) { uint64_t e = dcTreeAddr(i); return dmSub(s, m64(e), m64(e + 8)); }
static uint64_t dcNumber(uint64_t s, uint64_t idx)
{
    uint64_t i = idx;
    while (dcIsAlnum(dmAt(s, i))) i = i + 1;
    return dmAt(s, i) == '_' ? i + 1 : idx;
}
static uint64_t dcGetNumber(uint64_t s)
{
    uint64_t n = dmLen(s);
    if (n <= 1) return 0;
    uint64_t v = 0, i = 0;
    while (i < n - 1) {
        uint64_t d = dmBase62(dmAt(s, i));
        if (d == 62) return DM_NPOS;
#ifdef NEGATIVE_CONTROL
        VERIFY_ASSERT_MSG(v <= (UINT64_MAX - 62) / 62, "dcGetNumber base-62 value does not wrap");
#else
        if (v > (UINT64_MAX - 62) / 62) return DM_NPOS;        /* GUARD (proposed) */
#endif
        v = v * 62 + d;
        i = i + 1;
    }
    return v + 1;
}
static uint64_t dcSplice(uint64_t mp, uint64_t idx, uint64_t cur, uint64_t id)
{
    uint64_t s = m64(mp), text = dcTreeStr(s, id);
    w64(mp, dmCat3(dmSub(s, 0, idx), text, dmFrom(s, cur)));
    return m64(dcTreeAddr(id) + 8);
}
static uint64_t tail_of(uint64_t mp, uint64_t idx) { uint64_t n = dmLen(m64(mp)); return idx < n ? n - idx : 0; }
static uint64_t dcExpandAt(uint64_t mp, uint64_t start)
{
    uint64_t change = 0, idx = start;
    while (dmAt(m64(mp), idx) == 'Y' && hg(DM_TN) != 0) {
        uint64_t s = m64(mp), before = tail_of(mp, idx);
        uint64_t cur = dcNumber(s, idx + 1);
        if (cur == idx + 1) break;
        uint64_t id = dcGetNumber(dmSub(s, idx + 1, cur - idx - 1));
        if (id >= hg(DM_TN) || m64(dcTreeAddr(id) + 8) == 0) break;
        idx = wadd(idx, dcSplice(mp, idx, cur, id));
        change = change + 1;
        BP_REACH("demangle back-reference expanded");
        VERIFY_ASSERT_MSG(tail_of(mp, idx) < before, "demangle back-reference expansion terminates");
    }
    hs(DM_OUTIDX, idx);
    return change;
}
static void dcExpandRange(uint64_t mp, uint64_t sid, uint64_t eid)
{
    uint64_t idx = sid, end = eid;
    while (idx < end) {
        uint64_t s = m64(mp);
        if (dmAt(s, idx) != 'Y' || hg(DM_TN) == 0 || idx + 1 >= dmLen(s)) { idx = idx + 1; continue; }
        uint64_t cur = dcNumber(s, idx + 1);
        if (cur == idx + 1) { idx = idx + 1; continue; }
        uint64_t id = dcGetNumber(dmSub(s, idx + 1, cur - idx - 1));
        if (id >= hg(DM_TN)) return;
        if (m64(dcTreeAddr(id) + 8) == 0) { idx = idx + 1; continue; }
        uint64_t before = tail_of(mp, idx);
        idx = wadd(idx, dcSplice(mp, idx, cur, id));
        end = dmLen(m64(mp));
        VERIFY_ASSERT_MSG(tail_of(mp, idx) < before, "demangle range expansion terminates");
    }
}

#ifdef __CPROVER__
static uint64_t any_str(uint64_t maxlen, uint64_t used)
{
    uint64_t off = nondet_u64(), len = nondet_u64();
    __CPROVER_assume(len <= maxlen && off <= used && len <= used - off);
    return dmStr(off, len);
}
int main(void)
{
    int which = nondet_int();
    BP_PICK(which);
    g_bits_proved = which != 9;
    if (which == 9) {
        bp_havoc_image(0);
        BitsCursor c = {nondet_u64(), nondet_uint()};
        __CPROVER_assume(c.bitPos < 8);
        (void)getBits(c, nondet_uint());
    } else if (which < 5) {
        bp_havoc_image(0);
        StackMapTableView t;
        t.recordNum = nondet_uint(); t.regBits = nondet_uint(); t.slotBits = nondet_uint(); t.lineBits = nondet_uint();
        t.deriveBits = nondet_uint(); t.rowBitsLen = nondet_uint(); t.bad = false;
        t.data.addr = nondet_u64(); t.data.bitPos = nondet_uint();
        __CPROVER_assume(t.data.bitPos < 8);
#ifndef NEGATIVE_CONTROL
        __CPROVER_assume(t.rowBitsLen <= SM_MAX_ROW_BITS);
#endif
        if (which == 0) (void)prologueDecode();
        else if (which == 1) (void)tableDecode(t.data, nondet_uint(), nondet_bool());
        else if (which == 2) (void)findRow(&t, nondet_uint());
        else if (which == 3) (void)getDerivedPtrRows(&t, nondet_uint(), nondet_uint());
        else {
            StackSlotStream s;
            s.bits = t.data; s.slotCursor = nondet_u64(); s.wordBytes = 8; s.literalBase = nondet_u64();
            s.onesCursor = nondet_u64(); s.pendingOnes = nondet_u64(); s.remaining = nondet_uint();
            s.curMask = nondet_uint(); s.budget = nondet_uint(); s.compressed = nondet_bool();
            __CPROVER_assume(s.budget <= SM_MAX_SLOTS && s.pendingOnes <= SM_MAX_SLOTS);
            (void)nextSlotAddr(&s);
        }
    } else {
        uint64_t cap = nondet_u64(), used = nondet_u64();
        __CPROVER_assume(cap >= DW * 8 && cap <= 0xFFFFFFF8u && cap % 8 == 0);
        __CPROVER_assume(used >= DW * 8 && used <= cap && used % 8 == 0);
        g_size = cap;
        g_w[DM_CAP / 8] = cap; g_w[DM_USED / 8] = used; g_w[DM_OVF / 8] = nondet_bool();
        g_w[DM_TB / 8] = 512; g_w[DM_TC / 8] = 2; g_w[DM_TN / 8] = nondet_u64();
        __CPROVER_assume(g_w[DM_TN / 8] <= 2);
        for (unsigned i = 64; i < DW; i++) { g_w[i] = nondet_u64(); __CPROVER_assume(g_w[i] <= 0xFFFFFFFFu); }
        if (which == 5) {
            uint64_t bytes = nondet_u64();
            __CPROVER_assume(bytes <= 0x1FFFFFFFEULL);
            uint64_t off = dmAlloc(bytes);
            VERIFY_ASSERT_MSG(off == 0 || bp_in(off, bytes), "dmAlloc block inside arena");
        } else if (which == 6) {
            uint64_t r = dmCat(any_str(0xFFFFFFFFu, used), any_str(0xFFFFFFFFu, used));
            VERIFY_ASSERT_MSG(dmLen(r) == 0 || bp_in(r >> 32, dmLen(r)), "dmCat result inside arena");
        } else {
            uint64_t s = any_str(2, used), idx = nondet_u64();
            g_w[DM_DEC / 8] = s;
            __CPROVER_assume(idx <= 3);
            if (which == 7) (void)dcExpandAt(DM_DEC, idx);
            else dcExpandRange(DM_DEC, idx, dmLen(s));
            VERIFY_ASSERT_MSG(hg(DM_USED) <= cap, "demangle expansion bounded by arena");
        }
    }
    return 0;
}
#else
#include "demangle_grammar.inc"

static uint64_t smDecodeAll(uint32_t target)
{
    FramePrologueView p = prologueDecode();
    StackMapTableView t = tableDecode(p.nextTable, p.slotFormat, true);
    if (t.bad) return 0;
    int64_t row = findRow(&t, target);
    if (row < 0) return 0;
    BitsCursor cur = t.nextTable;
    uint64_t rn = take(&cur), rb = take(&cur);
    if (rb > 64) return 0;
    cur = next(cur, rn * rb);
    uint64_t sn = take(&cur), bo = take(&cur), bm = take(&cur);
    if (sn == 0 || bo > 32 || bm > SM_MAX_SLOTS) return 1;
    StackSlotStream s = {next(cur, bo), 0x10000000, 8, 0, 0, 0, (uint32_t)bm, 0, SM_MAX_SLOTS, (p.slotFormat & 1) != 0};
    uint64_t n = 0;
    while (nextSlotAddr(&s) != 0) VERIFY_ASSERT_MSG(++n <= 2ULL * SM_MAX_SLOTS, "stackmap slot count bounded");
    (void)getDerivedPtrRows(&t, 1, (uint32_t)rnd());
    return 1 + n;
}
typedef struct { uint8_t b[256]; uint32_t pos; } BW;
static void bw(BW *w, uint64_t v, unsigned n)
{
    for (unsigned i = 0; i < n && w->pos < 2048; i++, w->pos++)
        if (v >> i & 1) w->b[w->pos >> 3] |= (uint8_t)(1u << (w->pos & 7));
}
static void bv(BW *w, uint32_t v)
{
    if (v <= 11) bw(w, v, 4);
    else if (v < 256) { bw(w, 12, 4); bw(w, v, 8); }
    else if (v < 65536) { bw(w, 13, 4); bw(w, v, 16); }
    else { bw(w, 15, 4); bw(w, v, 32); }
}
static uint32_t mut(uint32_t v) { return rnd() % 12 ? v : (uint32_t)edge(256); }
static void sm_build(BW *w, bool fuzz)
{
#define F(x) (fuzz ? mut(x) : (uint32_t)(x))
    memset(w, 0, sizeof *w);
    bv(w, F(64)); bv(w, F(1)); bv(w, F(5)); bv(w, F(1)); bv(w, F(2)); /* frame, format, bitmap, 2 offsets */
    uint32_t rows = F(3);
    bv(w, rows); bv(w, F(2)); bv(w, F(2)); bv(w, F(0)); bv(w, F(2)); bv(w, F(0)); bv(w, F(0)); bv(w, F(0));
    for (uint32_t i = 0; i < 3; i++) { bw(w, 16 * (i + 1), 32); bw(w, 1, 2); bw(w, 1, 2); bw(w, 1, 2); }
    bv(w, F(1)); bv(w, F(4)); bw(w, 5, 4);
    bv(w, F(1)); bv(w, F(8)); bv(w, F(14));
    bw(w, 0xF0, 8); bw(w, 0, 1); bw(w, 1, 1); bw(w, fuzz && rnd() % 6 == 0 ? 15 : 2, 4); bw(w, 1, 1); bw(w, 0x2A, 7);
    bw(w, fuzz ? rnd() : 0, 64);
}
int main(int argc, char **argv)
{
    int c = argc > 1 ? atoi(argv[1]) : 0;
    BW w;
    sm_build(&w, false);
    img_new(w.b, 64);
    uint64_t good = smDecodeAll(32);
    VERIFY_ASSERT_MSG(good == 1 + 62 + 3, "well-formed stackmap: 62-slot run plus 3 literal slots");
#ifndef NEGATIVE_CONTROL
    demangle_selftest();
#endif
    StackMapTableView t = {0};
    if (c == 1) { uint8_t one = 0x04; img_new(&one, 1); return (int)(getBits((BitsCursor){0, 0}, 4) & 0); }
    if (c == 2) {
        memset(&w, 0, sizeof w);
        bv(&w, 0x10000000); for (int i = 0; i < 8; i++) bv(&w, 0);
        img_new(w.b, 64);
        (void)tableDecode((BitsCursor){0, 0}, 0, false);
        return 0;
    }
    if (c == 3) { (void)getDerivedPtrRows(&t, 1, 0xFFFFFFFFu); return 0; }
    if (c == 4) {
        memset(&w, 0, sizeof w);
        bw(&w, 0, 1); bw(&w, 1, 1); bw(&w, 15, 4); bw(&w, 0xFFFFFFFFu, 32);
        img_new(w.b, 16);
        StackSlotStream s = {{0, 0}, 0x10000000, 8, 0, 0, 0, 38, 0, 0, true};
        (void)nextSlotAddr(&s);
        return 0;
    }
    if (c == 5) { g_abstract_pc = true; t.recordNum = 0xFFFFFFFFu; (void)findRow(&t, 2); return 0; }
    if (c == 6) { demangle_bomb(); return 0; }
    if (c == 7) { demangle_wrap(); return 0; }
    for (uint64_t it = 0; it < 100000; it++) {
        sm_build(&w, true);
        if (rnd() % 4 == 0) w.b[rnd() % 64] ^= (uint8_t)(1u << rnd() % 8);
        img_new(w.b, rnd() % 65);
        (void)smDecodeAll((uint32_t)(16 * (rnd() % 5)));
    }
    demangle_fuzz();
    free(g_img);
    puts("stackmap/demangle: 100000 malformed stackmaps and 60000 malformed names, no violation");
    return 0;
}
#endif
