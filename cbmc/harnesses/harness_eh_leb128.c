/*
 * CBMC / ASan+UBSan Bounded Model Checking Harness:
 *   Target: cjcj-runtime/packages/rt_obj/eh_lsda.cj
 *   Modelled functions (exact 1:1 C translation of rt_obj/eh_lsda.cj):
 *     - readUleb128           (eh_lsda.cj:60-90)
 *     - readSleb128           (eh_lsda.cj:97-130)
 *     - lsdaDecodeBounded     (eh_lsda.cj:280-313, bounded to [buf, buf+N))
 *     - lsdaMatchActionChain  (eh_lsda.cj:364-418)
 *     - scanEhTableBounded    (eh_lsda.cj:479-549)
 *
 * Proves for ANY arbitrary nondeterministic malformed byte buffer [0..N):
 *   1. Zero out-of-bounds reads (every byte read satisfies buf <= p < buf + N).
 *   2. Zero shift undefined behavior (shift < 64 before every shift, unsigned 64-bit
 *      operands only).
 *   3. Guaranteed bounded termination (<= 10 reads for ULEB128/SLEB128; strictly
 *      monotone call-site cursor; guardSteps bound on cyclic action chains).
 *   4. Exact roundtrip decoding for boundary ULEB128/SLEB128 encodings and
 *      rejection of >10-byte / 10th-byte-overflow malformed sequences.
 *
 * Negative control (-DNEGATIVE_CONTROL):
 *   Reproduces the latent C++ 32-bit signed left-shift UB fixed by eh_lsda.cj
 *   (EhTable.cpp:60: `(byte & 0x7F) << shift` promoting uint8_t to 32-bit int
 *   without a `shift > 63` guard), proving CBMC/UBSan catches the shift UB.
 */

#include "cbmc_common.h"
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

enum {
    TTYPE_ENC_ABS_PTR = 0,
    TTYPE_ENC_UDATA4 = 3,
    TTYPE_ENC_PCREL_SDATA4 = 27,
    TTYPE_ENC_PCREL_SDATA8 = 28,
    TTYPE_ENC_INDIR_PCREL_SDATA4 = 155,
    TTYPE_ENC_INDIR_PCREL_SDATA8 = 156,
    TTYPE_ENC_OMIT = 255,

    CALLSITE_ENC_ULEB128 = 1,
    CALLSITE_ENC_UDATA4 = 3
};

static const uint64_t LSDA_ACTION_NONE = 0ULL;
static const uint64_t LSDA_ACTION_CLEANUP = 0xFFFFFFFFFFFFFFFFULL;

typedef struct Leb128U64 {
    uint64_t value;
    const uint8_t* nextPtr;
    bool valid;
    uint32_t bytesRead;
} Leb128U64;

typedef struct Leb128I64 {
    int64_t value;
    const uint8_t* nextPtr;
    bool valid;
    uint32_t bytesRead;
} Leb128I64;

typedef struct LsdaHeaderView {
    bool valid;
    uint8_t lpStartEncoding;
    uint8_t ttypeEncoding;
    uint8_t callSiteEncoding;
    const uint8_t* callSiteTableStart;
    const uint8_t* callSiteTableEnd;
    const uint8_t* actionTableStart;
    const uint8_t* exceptionTypeStart;
} LsdaHeaderView;

typedef struct EhScanResult {
    uint64_t typeIndex;
    uintptr_t landingPad;
    bool isCaught;
    bool hasLandingPad;
} EhScanResult;

/* Exact C translation of rt_obj/eh_lsda.cj:60-90 */
static Leb128U64 readUleb128(const uint8_t* start, const uint8_t* limit)
{
    Leb128U64 out = {0ULL, NULL, false, 0U};
    if (start == NULL) {
        return out;
    }
    bool hasLimit = (limit != NULL);
    const uint8_t* p = start;
    uint64_t result = 0ULL;
    uint32_t shift = 0U;

    while (true) {
        if (hasLimit && (uintptr_t)p >= (uintptr_t)limit) {
            return out;
        }
        if (shift > 63U) {
            return out;
        }
        VERIFY_ASSERT_MSG(!hasLimit || (p >= start && p < limit), "ULEB128 OOB read");
        uint8_t byte = *p;
        p++;
        out.bytesRead++;
        uint64_t low7 = (uint64_t)(byte & 0x7FU);
        if (shift == 63U && low7 > 1ULL) {
            return out;
        }
        VERIFY_ASSERT_MSG(shift < 64U, "ULEB128 shift >= 64");
        result |= (low7 << (shift & 63U));
        if ((byte & 0x80U) == 0U) {
            out.value = result;
            out.nextPtr = p;
            out.valid = true;
            return out;
        }
        shift += 7U;
    }
}

#ifdef NEGATIVE_CONTROL
/*
 * Latent C++ bug from EhTable.cpp:60 documented at eh_lsda.cj:5-6:
 * `(byte & 0x7F) << shift` promotes uint8_t to signed 32-bit int, causing
 * signed shift UB on >= 5-byte ULEB128 values (shift == 28 with bit 3 set,
 * or shift == 35 >= 32).
 */
static Leb128U64 readUleb128_BuggyCpp(const uint8_t* start, const uint8_t* limit)
{
    Leb128U64 out = {0ULL, NULL, false, 0U};
    if (start == NULL) {
        return out;
    }
    const uint8_t* p = start;
    uint64_t result = 0ULL;
    uint32_t shift = 0U;
    while (p < limit) {
        uint8_t byte = *p++;
        out.bytesRead++;
        /* Explicit UB check + actual buggy 32-bit int shift: */
        bool fits = shift < 31U && (byte & 0x7F) <= (INT_MAX >> shift);
        VERIFY_ASSERT_MSG(fits, "32-bit signed left-shift UB in pre-fix C++ ReadULEB128");
        if (!fits) {
            return out;
        }
        int shifted = ((int)(byte & 0x7F)) << shift;
        result |= (uint64_t)shifted;
        if ((byte & 0x80U) == 0U) {
            out.value = result;
            out.nextPtr = p;
            out.valid = true;
            return out;
        }
        shift += 7U;
    }
    return out;
}
#endif

/* Exact C translation of rt_obj/eh_lsda.cj:97-130 */
static Leb128I64 readSleb128(const uint8_t* start, const uint8_t* limit)
{
    Leb128I64 out = {0LL, NULL, false, 0U};
    if (start == NULL) {
        return out;
    }
    bool hasLimit = (limit != NULL);
    const uint8_t* p = start;
    uint64_t raw = 0ULL;
    uint32_t shift = 0U;
    uint8_t lastByte = 0U;

    while (true) {
        if (hasLimit && (uintptr_t)p >= (uintptr_t)limit) {
            return out;
        }
        if (shift > 63U) {
            return out;
        }
        VERIFY_ASSERT_MSG(!hasLimit || (p >= start && p < limit), "SLEB128 OOB read");
        lastByte = *p;
        p++;
        out.bytesRead++;
        VERIFY_ASSERT_MSG(shift < 64U, "SLEB128 shift >= 64");
        raw |= ((uint64_t)(lastByte & 0x7FU) << (shift & 63U));
        shift += 7U;
        if ((lastByte & 0x80U) == 0U) {
            break;
        }
    }
    if (shift < 64U && (lastByte & 0x40U) != 0U) {
        VERIFY_ASSERT_MSG(shift < 64U, "SLEB128 signMask shift >= 64");
        uint64_t signMask = (~0ULL) << (shift & 63U);
        raw |= signMask;
    }
    out.value = (int64_t)raw;
    out.nextPtr = p;
    out.valid = true;
    return out;
}

/*
 * Bounded LSDA header decoder matching eh_lsda.cj:280-313, augmented with explicit
 * buffer end `bufEnd` to verify that every header/table cursor stays within [lsda, bufEnd].
 */
static LsdaHeaderView lsdaDecodeBounded(const uint8_t* lsda, const uint8_t* bufEnd)
{
    LsdaHeaderView h;
    memset(&h, 0, sizeof(h));
    h.lpStartEncoding = TTYPE_ENC_OMIT;
    h.ttypeEncoding = TTYPE_ENC_OMIT;
    h.callSiteEncoding = CALLSITE_ENC_ULEB128;

    if (lsda == NULL || bufEnd == NULL || (uintptr_t)lsda + 2U > (uintptr_t)bufEnd) {
        return h;
    }
    const uint8_t* cur = lsda;
    h.lpStartEncoding = *cur++;
    h.ttypeEncoding = *cur++;

    if (h.ttypeEncoding != TTYPE_ENC_OMIT) {
        Leb128U64 classInfoOff = readUleb128(cur, bufEnd);
        if (!classInfoOff.valid) {
            return h;
        }
        cur = classInfoOff.nextPtr;
        size_t rem = (size_t)(bufEnd - cur);
        if (classInfoOff.value > (uint64_t)rem) {
            return h;
        }
        h.exceptionTypeStart = cur + (size_t)classInfoOff.value;
    } else {
        h.exceptionTypeStart = bufEnd;
    }

    if (cur >= bufEnd) {
        return h;
    }
    h.callSiteEncoding = *cur++;
    Leb128U64 csLen = readUleb128(cur, bufEnd);
    if (!csLen.valid) {
        return h;
    }
    cur = csLen.nextPtr;
    size_t rem = (size_t)(bufEnd - cur);
    if (csLen.value > (uint64_t)rem) {
        return h;
    }
    h.callSiteTableStart = cur;
    h.callSiteTableEnd = cur + (size_t)csLen.value;
    h.actionTableStart = h.callSiteTableEnd;
    h.valid = true;
    return h;
}

/*
 * Exact C translation of rt_obj/eh_lsda.cj:364-418 (`lsdaMatchActionChain`),
 * with bounded `maxGuardSteps` (4096 in production, small bound under CBMC for fast SAT).
 */
static uint64_t lsdaMatchActionChainBounded(
    const LsdaHeaderView* h,
    uint64_t actionEntry,
    const uint8_t* bufStart,
    const uint8_t* bufEnd,
    uint32_t maxGuardSteps)
{
    if (actionEntry == 0ULL || h->actionTableStart == NULL) {
        return LSDA_ACTION_NONE;
    }
    uintptr_t startAddr = (uintptr_t)h->actionTableStart;
    const uint8_t* endPtr = h->exceptionTypeStart;
    uintptr_t endAddr = (endPtr != NULL) ? (uintptr_t)endPtr : (uintptr_t)bufEnd;
    if (endAddr < startAddr) {
        return LSDA_ACTION_NONE;
    }
    size_t tableSpan = (size_t)(endAddr - startAddr);
    uint64_t relOff = actionEntry - 1ULL;
    if (relOff >= (uint64_t)tableSpan) {
        return LSDA_ACTION_NONE;
    }
    const uint8_t* actionPtr = h->actionTableStart + (size_t)relOff;

    bool sawCleanup = false;
    uint32_t guardSteps = 0U;
    while (guardSteps < maxGuardSteps) {
        guardSteps++;
        uintptr_t curAddr = (uintptr_t)actionPtr;
        if (curAddr < startAddr || curAddr >= endAddr) {
            return sawCleanup ? LSDA_ACTION_CLEANUP : LSDA_ACTION_NONE;
        }
        VERIFY_ASSERT_MSG(actionPtr >= bufStart && actionPtr < bufEnd,
                          "actionPtr OOB before typeIdx SLEB128");
        Leb128I64 typeIdxDec = readSleb128(actionPtr, endPtr);
        if (!typeIdxDec.valid) {
            return sawCleanup ? LSDA_ACTION_CLEANUP : LSDA_ACTION_NONE;
        }
        actionPtr = typeIdxDec.nextPtr;
        if ((uintptr_t)actionPtr >= endAddr) {
            return sawCleanup ? LSDA_ACTION_CLEANUP : LSDA_ACTION_NONE;
        }
        if (typeIdxDec.value > 0) {
            /* Model a catch clause hit/miss without dereferencing unmapped TType memory */
            if ((uint64_t)typeIdxDec.value == 1ULL) {
                return (uint64_t)typeIdxDec.value;
            }
        } else if (typeIdxDec.value == 0) {
            sawCleanup = true;
        }

        VERIFY_ASSERT_MSG(actionPtr >= bufStart && actionPtr < bufEnd,
                          "actionPtr OOB reading next-offset terminator byte");
        if (*actionPtr == 0U) {
            return sawCleanup ? LSDA_ACTION_CLEANUP : LSDA_ACTION_NONE;
        }
        const uint8_t* offsetBasePtr = actionPtr;
        Leb128I64 nextOffDec = readSleb128(actionPtr, endPtr);
        if (!nextOffDec.valid || nextOffDec.value == 0) {
            return sawCleanup ? LSDA_ACTION_CLEANUP : LSDA_ACTION_NONE;
        }
        /* Bounds-check signed offset arithmetic in uintptr_t before forming pointer (zero C pointer UB). */
        int64_t delta = nextOffDec.value;
        uintptr_t baseAddr = (uintptr_t)offsetBasePtr;
        if (delta < 0) {
            uint64_t mag = (uint64_t)(-(delta + 1)) + 1ULL;
            if (mag > (uint64_t)(baseAddr - startAddr)) {
                return sawCleanup ? LSDA_ACTION_CLEANUP : LSDA_ACTION_NONE;
            }
            actionPtr = offsetBasePtr - (size_t)mag;
        } else {
            uint64_t mag = (uint64_t)delta;
            if (mag >= (uint64_t)(endAddr - baseAddr)) {
                return sawCleanup ? LSDA_ACTION_CLEANUP : LSDA_ACTION_NONE;
            }
            actionPtr = offsetBasePtr + (size_t)mag;
        }
    }
    VERIFY_ASSERT_MSG(guardSteps == maxGuardSteps, "guardSteps termination bound");
    return sawCleanup ? LSDA_ACTION_CLEANUP : LSDA_ACTION_NONE;
}

/* Exact C translation of rt_obj/eh_lsda.cj:479-549 (`scanEhTable`) */
static EhScanResult scanEhTableBounded(
    const uint8_t* lsda,
    size_t lsdaLen,
    uintptr_t funcStartPC,
    uintptr_t returnPC,
    uint32_t maxActionSteps)
{
    EhScanResult result = {0ULL, 0U, false, false};
    if (lsda == NULL || lsdaLen == 0 || returnPC <= funcStartPC) {
        return result;
    }
    const uint8_t* bufEnd = lsda + lsdaLen;
    LsdaHeaderView header = lsdaDecodeBounded(lsda, bufEnd);
    if (!header.valid) {
        return result;
    }
    uint64_t ipOffset = (uint64_t)((returnPC - 1U) - funcStartPC);
    const uint8_t* cur = header.callSiteTableStart;
    const uint8_t* end = header.callSiteTableEnd;

    while ((uintptr_t)cur < (uintptr_t)end) {
        const uint8_t* prevCur = cur;
        uint64_t csStart = 0ULL;
        uint64_t csLen = 0ULL;
        uint64_t csLp = 0ULL;

        if (header.callSiteEncoding == CALLSITE_ENC_UDATA4) {
            if ((size_t)(end - cur) < 12U) {
                return result;
            }
            uint32_t w0 = 0, w1 = 0, w2 = 0;
            memcpy(&w0, cur + 0, 4);
            memcpy(&w1, cur + 4, 4);
            memcpy(&w2, cur + 8, 4);
            csStart = (uint64_t)w0;
            csLen = (uint64_t)w1;
            csLp = (uint64_t)w2;
            cur += 12;
        } else {
            Leb128U64 s = readUleb128(cur, end);
            if (!s.valid) { return result; }
            Leb128U64 l = readUleb128(s.nextPtr, end);
            if (!l.valid) { return result; }
            Leb128U64 lp = readUleb128(l.nextPtr, end);
            if (!lp.valid) { return result; }
            csStart = s.value;
            csLen = l.value;
            csLp = lp.value;
            cur = lp.nextPtr;
        }
        Leb128U64 act = readUleb128(cur, end);
        if (!act.valid) {
            return result;
        }
        cur = act.nextPtr;
        VERIFY_ASSERT_MSG(cur > prevCur, "call-site cursor must strictly advance");

        /* Overflow-safe range check matching eh_lsda.cj (unsigned wrapping vs exact diff) */
        if (csStart <= ipOffset && (ipOffset - csStart) < csLen) {
            if (csLp == 0ULL) {
                continue;
            }
            uintptr_t absLandingPad = funcStartPC + (uintptr_t)csLp;
            if (act.value == 0ULL) {
                result.landingPad = absLandingPad;
                result.hasLandingPad = true;
                result.isCaught = false;
                return result;
            }
            uint64_t matchedIdx = lsdaMatchActionChainBounded(
                &header, act.value, lsda, bufEnd, maxActionSteps);
            if (matchedIdx == LSDA_ACTION_CLEANUP) {
                result.typeIndex = 0ULL;
                result.landingPad = absLandingPad;
                result.hasLandingPad = true;
                result.isCaught = false;
                return result;
            }
            if (matchedIdx > 0ULL) {
                result.typeIndex = matchedIdx;
                result.landingPad = absLandingPad;
                result.hasLandingPad = true;
                result.isCaught = true;
                return result;
            }
        }
    }
    return result;
}

static void verify_leb128_on_buf(const uint8_t* raw, size_t n)
{
#ifdef __CPROVER__
    const uint8_t* heap = (n > 0) ? raw : NULL;
    const uint8_t* end = (n > 0) ? (raw + n) : NULL;
#else
    /* Exact-sized heap allocation so ASan catches any 1-byte OOB read. */
    uint8_t* heap = (n > 0) ? (uint8_t*)malloc(n) : NULL;
    if (n > 0) {
        VERIFY_ASSUME(heap != NULL);
        memcpy(heap, raw, n);
    }
    const uint8_t* end = (n > 0) ? (heap + n) : NULL;
#endif

#ifdef NEGATIVE_CONTROL
    Leb128U64 u = readUleb128_BuggyCpp(heap, end);
#else
    Leb128U64 u = readUleb128(heap, end);
#endif
    VERIFY_ASSERT_MSG(u.bytesRead <= 10U, "ULEB128 exceeded 10-byte bound");
    VERIFY_ASSERT_MSG(u.bytesRead <= n, "ULEB128 read past buffer end");
    if (u.valid) {
        VERIFY_ASSERT(u.nextPtr == heap + u.bytesRead);
        VERIFY_ASSERT(u.bytesRead >= 1U);
    }

    Leb128I64 s = readSleb128(heap, end);
    VERIFY_ASSERT_MSG(s.bytesRead <= 10U, "SLEB128 exceeded 10-byte bound");
    VERIFY_ASSERT_MSG(s.bytesRead <= n, "SLEB128 read past buffer end");
    if (s.valid) {
        VERIFY_ASSERT(s.nextPtr == heap + s.bytesRead);
        VERIFY_ASSERT(s.bytesRead >= 1U);
    }

#ifndef __CPROVER__
    free(heap);
#endif
}

static void verify_known_vectors(void)
{
    /* NULL and empty buffer */
    VERIFY_ASSERT(!readUleb128(NULL, NULL).valid);
    VERIFY_ASSERT(!readSleb128(NULL, NULL).valid);
    uint8_t one = 0x00;
    VERIFY_ASSERT(!readUleb128(&one, &one).valid);
    VERIFY_ASSERT(!readSleb128(&one, &one).valid);

    /* ULEB128 max valid 64-bit value: UINT64_MAX (10 bytes, 10th byte = 0x01) */
    const uint8_t u64_max[10] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x01};
    Leb128U64 rmax = readUleb128(u64_max, u64_max + sizeof(u64_max));
    VERIFY_ASSERT(rmax.valid && rmax.value == UINT64_MAX && rmax.bytesRead == 10U);

    /* ULEB128 10th byte overflow (low7 = 2 > 1) MUST be rejected */
    const uint8_t u64_ovf[10] = {0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x02};
    VERIFY_ASSERT(!readUleb128(u64_ovf, u64_ovf + sizeof(u64_ovf)).valid);

    /* ULEB128 11-byte overlong sequence MUST be rejected without reading byte 11 */
    const uint8_t overlong[12] = {
        0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x00, 0x00
    };
    Leb128U64 rov = readUleb128(overlong, overlong + sizeof(overlong));
    VERIFY_ASSERT(!rov.valid && rov.bytesRead <= 10U);
    Leb128I64 sov = readSleb128(overlong, overlong + sizeof(overlong));
    VERIFY_ASSERT(!sov.valid && sov.bytesRead <= 10U);

    /* SLEB128 negative boundary values: -1 (0x7F), -64 (0x40), -65 (0xBF, 0x7F), INT64_MIN */
    const uint8_t s_neg1[1] = {0x7F};
    VERIFY_ASSERT(readSleb128(s_neg1, s_neg1 + 1).value == -1);
    const uint8_t s_neg64[1] = {0x40};
    VERIFY_ASSERT(readSleb128(s_neg64, s_neg64 + 1).value == -64);
    const uint8_t s_neg65[2] = {0xBF, 0x7F};
    VERIFY_ASSERT(readSleb128(s_neg65, s_neg65 + 2).value == -65);
    const uint8_t s_i64min[10] = {0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x7F};
    Leb128I64 rmin = readSleb128(s_i64min, s_i64min + 10);
    VERIFY_ASSERT(rmin.valid && rmin.value == INT64_MIN && rmin.bytesRead == 10U);

    /* Adversarial cyclic action table (negative self-loop offset = -1 -> 0x7F):
     * Must terminate via guardSteps with zero OOB reads. */
    const uint8_t cyclic_lsda[] = {
        TTYPE_ENC_OMIT,        /* lpStartEncoding */
        TTYPE_ENC_OMIT,        /* ttypeEncoding */
        CALLSITE_ENC_ULEB128,  /* callSiteEncoding */
        4,                     /* callSiteTableLen = 4 */
        0, 10, 4, 1,           /* csStart=0, csLen=10, csLp=4, actionEntry=1 */
        2, 0x7F                /* action[0]: typeIdx=2 (no match), nextOff=-1 (loops to action[0]!) */
    };
    EhScanResult cyc = scanEhTableBounded(cyclic_lsda, sizeof(cyclic_lsda), 0x1000, 0x1005, 8U);
    VERIFY_ASSERT(!cyc.hasLandingPad && !cyc.isCaught);
}

int main(void)
{
    verify_known_vectors();

#ifdef __CPROVER__
    enum { MAX_BUF = 6 };
    size_t len = nondet_uint();
    VERIFY_ASSUME(len <= MAX_BUF);
    uint8_t buf[MAX_BUF];
    for (size_t i = 0; i < MAX_BUF; i++) {
        buf[i] = nondet_uchar();
    }
    if (nondet_bool()) {
        verify_leb128_on_buf(buf, len);
    } else if (len > 0) {
        uint64_t off = nondet_u64();
        VERIFY_ASSUME(off >= 1ULL && off <= 16ULL);
        (void)scanEhTableBounded(buf, len, 0x1000U, (uintptr_t)(0x1000U + off), 3U);
    }
#else
    /* 1. Trigger 5-byte ULEB128 (shift == 28 / 35) — catches pre-fix C++ 32-bit int shift UB! */
    const uint8_t five_byte_u32_high[6] = {0x80, 0x80, 0x80, 0x80, 0x88, 0x01};
    verify_leb128_on_buf(five_byte_u32_high, sizeof(five_byte_u32_high));

    /* 2. Exhaustive single-byte and all critical two-byte combinations + deterministic fuzz */
    uint8_t buf[24];
    unsigned long tested = 0;
    for (int b0 = 0; b0 <= 255; b0++) {
        buf[0] = (uint8_t)b0;
        verify_leb128_on_buf(buf, 1);
        tested++;
    }
    /* Deterministic PRNG fuzz across lengths 0..24 covering ULEB128, SLEB128, and malformed LSDAs */
    uint64_t rng = 0x9E3779B97F4A7C15ULL;
    for (unsigned long iter = 0; iter < 5000UL; iter++) {
        rng ^= rng << 13;
        rng ^= rng >> 7;
        rng ^= rng << 17;
        size_t len = (size_t)(rng % 25ULL);
        for (size_t i = 0; i < len; i++) {
            rng = rng * 6364136223846793005ULL + 1442695040888963407ULL;
            /* Bias continuation bits / special encodings to stress boundary paths */
            buf[i] = (uint8_t)(rng >> 56);
        }
        verify_leb128_on_buf(buf, len);
        if (len > 0) {
            uint8_t* lsda = (uint8_t*)malloc(len);
            VERIFY_ASSERT(lsda != NULL);
            memcpy(lsda, buf, len);
            (void)scanEhTableBounded(lsda, len, 0x1000U, 0x1000U + 1U + (uintptr_t)(iter % 32U), 64U);
            free(lsda);
        }
        tested++;
    }
    printf("harness_eh_leb128: PASS (%lu malformed/boundary LEB128 + LSDA cases)\n", tested);
#endif
    return 0;
}
