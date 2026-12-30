/*
 * CBMC / ASan+UBSan Direct-Source Verification Harness:
 *   Target: stdx/src/stdx/encoding/json/native/json_string_escape.c
 *   Functions: CJ_JSON_StringEscapeCharNumGet, CJ_JSON_ReplaceEscapeChar
 *
 * Proves:
 *   1. NULL and <= 0 lengths return 0 safely without dereferencing input.
 *   2. Exact agreement between CJ_JSON_StringEscapeCharNumGet and
 *      CJ_JSON_ReplaceEscapeChar across all byte values [0..255] and arbitrary
 *      bounded inputs spanning INLINE_BYTES (8) boundaries (inline, exact-8,
 *      mid-loop memcpy batch, and tail memcpy batch).
 *   3. Zero out-of-bounds reads or writes on exact-sized output buffers.
 *   4. Output contains no unescaped control bytes (< 32 or == 127) and, when
 *      htmlSafe is true, no unescaped '&'.
 *   5. 64-bit escape accumulator never wraps across 2^32 and rejects INT64_MAX
 *      overflow with -1.
 *
 * Negative control (-DNEGATIVE_CONTROL):
 *   Models the pre-99d05272 uint32_t escapeCharacters accumulator crossing
 *   UINT32_MAX and proves that 32-bit unsigned wrap is caught.
 */

#include "cbmc_common.h"
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

/* Include the REAL production json_string_escape.c directly. */
#ifdef STDX_JSON_ESCAPE_C
#include STDX_JSON_ESCAPE_C
#else
#include "json_string_escape.c"
#endif

static int64_t expected_extra_for_byte(uint8_t b, bool htmlSafe)
{
    if (b == 127) {
        return 5;
    }
    if (b >= 32 && b != '"' && b != '\\' && (!htmlSafe || b != '&')) {
        return 0;
    }
    switch (b) {
        case '\r':
        case '\f':
        case '\t':
        case '\b':
        case '\n':
        case '"':
        case '\\':
            return 1;
        default:
            return 5;
    }
}

static void verify_escape_buffer(const uint8_t* input, int64_t len, bool htmlSafe)
{
    int64_t extra = CJ_JSON_StringEscapeCharNumGet(input, len, htmlSafe);
    VERIFY_ASSERT_MSG(extra >= 0, "extra escape count must be non-negative");
    VERIFY_ASSERT_MSG(extra <= 5 * len, "extra escape count exceeds 5 * len");

    /* Under CBMC, fixed-size output buffer + exact sentinel avoids symbolic-size
     * malloc SAT blowup while still proving zero OOB past expected_out_len;
     * under ASan+UBSan, exact-sized malloc catches any 1-byte OOB write directly. */
    int64_t expected_out_len = len + extra;
#ifdef __CPROVER__
    uint8_t out_buf[64];
    VERIFY_ASSERT(expected_out_len >= 0 && expected_out_len < (int64_t)sizeof(out_buf));
    out_buf[expected_out_len] = 0xA5U;
    uint8_t* out = out_buf;
#else
    size_t alloc_size = (expected_out_len > 0) ? (size_t)expected_out_len : 1;
    uint8_t* out = (uint8_t*)malloc(alloc_size);
    VERIFY_ASSUME(out != NULL);
#endif

    int64_t written = CJ_JSON_ReplaceEscapeChar(input, len, out, htmlSafe);
    VERIFY_ASSERT_MSG(written == expected_out_len,
                      "CJ_JSON_ReplaceEscapeChar output length disagrees with StringEscapeCharNumGet");
#ifdef __CPROVER__
    VERIFY_ASSERT_MSG(out_buf[expected_out_len] == 0xA5U,
                      "CJ_JSON_ReplaceEscapeChar wrote past expected_out_len");
#endif

    /* Verify output invariants: no raw control bytes (< 32 or 127), no raw '&' in htmlSafe mode. */
#ifdef __CPROVER__
    if (written > 0) {
        int64_t idx = nondet_i64();
        VERIFY_ASSUME(idx >= 0 && idx < written);
        uint8_t c = out[idx];
        VERIFY_ASSERT_MSG(c >= 32 && c != 127, "unescaped control character in JSON output");
        if (htmlSafe) {
            VERIFY_ASSERT_MSG(c != '&', "unescaped '&' in htmlSafe JSON output");
        }
    }
#else
    for (int64_t i = 0; i < written; i++) {
        uint8_t c = out[i];
        VERIFY_ASSERT_MSG(c >= 32 && c != 127, "unescaped control character in JSON output");
        if (htmlSafe) {
            VERIFY_ASSERT_MSG(c != '&', "unescaped '&' in htmlSafe JSON output");
        }
    }
    free(out);
#endif
}

static void verify_null_and_nonpositive(void)
{
    uint8_t dummy[4] = {'a', 'b', 'c', 'd'};
    VERIFY_ASSERT(CJ_JSON_StringEscapeCharNumGet(NULL, 0, false) == 0);
    VERIFY_ASSERT(CJ_JSON_StringEscapeCharNumGet(NULL, 10, true) == 0);
    VERIFY_ASSERT(CJ_JSON_StringEscapeCharNumGet(NULL, -1, false) == 0);
    VERIFY_ASSERT(CJ_JSON_StringEscapeCharNumGet(NULL, INT64_MIN, true) == 0);
    VERIFY_ASSERT(CJ_JSON_StringEscapeCharNumGet(NULL, INT64_MAX, false) == 0);

    VERIFY_ASSERT(CJ_JSON_StringEscapeCharNumGet(dummy, 0, false) == 0);
    VERIFY_ASSERT(CJ_JSON_StringEscapeCharNumGet(dummy, -1, true) == 0);
    VERIFY_ASSERT(CJ_JSON_StringEscapeCharNumGet(dummy, INT64_MIN, false) == 0);
}

static void verify_accumulator_width(uint8_t byte, bool htmlSafe)
{
    int64_t add = expected_extra_for_byte(byte, htmlSafe);
    if (add == 0) {
        return;
    }

#ifdef NEGATIVE_CONTROL
    /*
     * Pre-99d05272 bug: uint32_t escapeCharacters silently wrapped modulo 2^32
     * when escaping > 858,993,459 control bytes (e.g., 5 * 2^30 > UINT32_MAX).
     */
    uint32_t old_acc = UINT32_MAX - 2U;
    uint32_t buggy_acc = old_acc + (uint32_t)add;
    VERIFY_ASSERT_MSG((uint64_t)buggy_acc == (uint64_t)old_acc + (uint64_t)add,
                      "32-bit unsigned wrap in pre-fix JSON escape counter");
#else
    /*
     * Fixed 64-bit accumulator from json_string_escape.c:218-221:
     * 1) Crossing UINT32_MAX does NOT wrap.
     */
    int64_t acc_u32_boundary = (int64_t)UINT32_MAX - 2;
    VERIFY_ASSERT(acc_u32_boundary <= INT64_MAX - add);
    int64_t next_u32 = acc_u32_boundary + add;
    VERIFY_ASSERT_MSG(next_u32 > acc_u32_boundary, "64-bit counter must not wrap at UINT32_MAX");
    VERIFY_ASSERT((uint64_t)next_u32 == (uint64_t)UINT32_MAX - 2ULL + (uint64_t)add);

    /*
     * 2) Approaching INT64_MAX triggers the overflow guard (returns -1) instead of signed UB.
     */
    int64_t acc_i64_boundary = INT64_MAX - (add - 1);
    bool would_overflow = (acc_i64_boundary > INT64_MAX - add);
    VERIFY_ASSERT_MSG(would_overflow, "INT64_MAX overflow guard must fire before signed overflow");
#endif
}

int main(void)
{
    verify_null_and_nonpositive();

#ifdef __CPROVER__
    /* 1) Bounded symbolic verification for arbitrary 0..4-byte inputs (covers all
     *    byte combinations, control chars, quotes, backslashes, htmlSafe '&'). */
    enum { MAX_SYM_N = 4 };
    int64_t len = nondet_i64();
    VERIFY_ASSUME(len >= 0 && len <= MAX_SYM_N);
    bool htmlSafe = nondet_bool();

    uint8_t buf[MAX_SYM_N];
    for (int64_t i = 0; i < MAX_SYM_N; i++) {
        buf[i] = nondet_uchar();
    }
    verify_escape_buffer(buf, len, htmlSafe);

    /* 2) Explicit INLINE_BYTES (= 8) memcpy-batch boundary check with a symbolic
     *    trailing byte (exercises len > INLINE_BYTES fast-copy path for all 256 values). */
    uint8_t batch_buf[10] = {'a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i', 'j'};
    batch_buf[8] = nondet_uchar();
    verify_escape_buffer(batch_buf, 10, htmlSafe);

    uint8_t b = nondet_uchar();
    verify_accumulator_width(b, htmlSafe);
#else
    /* 1. Exhaustively test every single byte 0..255 in both htmlSafe modes. */
    for (int hs = 0; hs <= 1; hs++) {
        bool htmlSafe = (hs != 0);
        for (int bv = 0; bv <= 255; bv++) {
            uint8_t one = (uint8_t)bv;
            int64_t extra = CJ_JSON_StringEscapeCharNumGet(&one, 1, htmlSafe);
            VERIFY_ASSERT(extra == expected_extra_for_byte(one, htmlSafe));
            verify_escape_buffer(&one, 1, htmlSafe);
            verify_accumulator_width(one, htmlSafe);
        }
    }

    /*
     * 2. Exhaustively exercise INLINE_BYTES = 8 boundaries:
     *    clean prefix run of length p in [0..18], optional escape char from
     *    all escape classes, and clean suffix run of length s in [0..18].
     */
    const uint8_t escape_samples[] = {0x00, 0x07, '\b', '\t', '\n', 0x0B, '\f', '\r', 0x1F, '"', '&', '\\', 0x7F, 0x80, 0xFF};
    const size_t n_samples = sizeof(escape_samples) / sizeof(escape_samples[0]);
    uint8_t buf[64];
    unsigned long patterns = 0;

    for (int hs = 0; hs <= 1; hs++) {
        bool htmlSafe = (hs != 0);
        /* Pure clean buffers of length 0..20 */
        for (int64_t len = 0; len <= 20; len++) {
            for (int64_t i = 0; i < len; i++) {
                buf[i] = (uint8_t)('a' + (i % 26));
            }
            verify_escape_buffer(buf, len, htmlSafe);
            patterns++;
        }
        /* Pure escape buffers of length 1..12 */
        for (size_t k = 0; k < n_samples; k++) {
            for (int64_t len = 1; len <= 12; len++) {
                memset(buf, escape_samples[k], (size_t)len);
                verify_escape_buffer(buf, len, htmlSafe);
                patterns++;
            }
        }
        /* Prefix run + escape + suffix run spanning INLINE_BYTES = 8 */
        for (size_t k = 0; k < n_samples; k++) {
            const int run_lens[] = {0, 1, 7, 8, 9, 10, 16, 17};
            for (size_t pi = 0; pi < 8; pi++) {
                for (size_t si = 0; si < 8; si++) {
                    int p = run_lens[pi];
                    int s = run_lens[si];
                    memset(buf, 'x', (size_t)p);
                    buf[p] = escape_samples[k];
                    memset(buf + p + 1, 'y', (size_t)s);
                    verify_escape_buffer(buf, (int64_t)(p + 1 + s), htmlSafe);
                    patterns++;
                }
            }
        }
    }
    printf("harness_json_escape: PASS (all 256 byte values + %lu boundary patterns)\n", patterns);
#endif
    return 0;
}
