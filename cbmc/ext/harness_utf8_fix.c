/*
 * Direct-source harness: stdx/src/stdx/fuzz/native/utf8_fix.c (CJ_fix_to_utf8)
 *
 * The caller (fuzz/data_provider.cj) passes data[0..ret) to String.fromUtf8Unchecked,
 * so memory safety of every later String operation rests on property 3.
 *
 *   1. 0 <= ret <= len, and an unconsumed tail is a truncated sequence (< 4 bytes).
 *   2. Bytes in [ret, len) are untouched; nothing outside [0, len) is accessed.
 *   3. data[0..ret) is well-formed UTF-8 (RFC 3629 oracle in ext_utf8_ref.h).
 *   4. Well-formed input is returned whole and unmodified.
 *   5. Repair is idempotent.
 *
 * NEGATIVE_CONTROL: truncated buffer. The caller claims 3 bytes for a 1-byte
 * allocation starting with a 3-byte lead (heap out-of-bounds access).
 */
#include "cbmc_common.h"
#include <string.h>
#include EXT_UTF8_FIX_C
#include "ext_utf8_ref.h"

static int64_t lead_need(uint8_t c)
{
    return c < 0x80 ? 1 : c < 0xE0 ? 2 : c < 0xF0 ? 3 : c < 0xF8 ? 4 : 1;
}

/* `data` holds a copy of `orig`; both are exactly `len` bytes. */
static void check_fix(const uint8_t* orig, uint8_t* data, uint8_t* once, int64_t len)
{
    int64_t ret = CJ_fix_to_utf8(data, len);
    VERIFY_ASSERT_MSG(ret >= 0 && ret <= len, "consumed count in range");
    if (ret < len) {
        VERIFY_ASSERT_MSG(len - ret < 4, "tail shorter than one sequence");
        VERIFY_ASSERT_MSG(lead_need(orig[ret]) > len - ret, "tail is a truncated sequence");
    }
    for (int64_t i = ret; i < len; i++) {
        VERIFY_ASSERT_MSG(data[i] == orig[i], "tail untouched");
    }
    VERIFY_ASSERT_MSG(ref_valid_utf8(data, ret), "repaired prefix is well-formed UTF-8");
    if (ref_valid_utf8(orig, len)) {
        VERIFY_ASSERT_MSG(ret == len, "valid input fully consumed");
        for (int64_t i = 0; i < len; i++) {
            VERIFY_ASSERT_MSG(data[i] == orig[i], "valid input unmodified");
        }
    }
    for (int64_t i = 0; i < len; i++) {
        once[i] = data[i];
    }
    VERIFY_ASSERT_MSG(CJ_fix_to_utf8(data, len) == ret, "idempotent count");
    for (int64_t i = 0; i < len; i++) {
        VERIFY_ASSERT_MSG(data[i] == once[i], "idempotent bytes");
    }
}

#ifdef NEGATIVE_CONTROL
int main(void)
{
    uint8_t* data = (uint8_t*)malloc(1);
    if (data == NULL) {
        return 0;
    }
    data[0] = 0xE0;
    int64_t ret = CJ_fix_to_utf8(data, 3);
    printf("negative control returned %lld\n", (long long)ret);
    free(data);
    return 0;
}
#elif defined(__CPROVER__)
#ifndef EXT_LEN
#define EXT_LEN 4
#endif
int main(void)
{
    VERIFY_ASSERT(CJ_fix_to_utf8(NULL, nondet_i64()) == 0);
    /* One concrete length per run: a symbolic length multiplies the solving time. */
    uint8_t orig[EXT_LEN];
    uint8_t once[EXT_LEN];
    uint8_t* data = (uint8_t*)malloc(EXT_LEN);
    if (data == NULL) {
        return 0;
    }
    for (int64_t i = 0; i < EXT_LEN; i++) {
        orig[i] = nondet_uchar();
        data[i] = orig[i];
    }
    check_fix(orig, data, once, EXT_LEN);
    free(data);
    return 0;
}
#else
static void run(const uint8_t* orig, uint8_t* data, uint8_t* once, int64_t len)
{
    memcpy(data, orig, (size_t)len);
    check_fix(orig, data, once, len);
}

int main(void)
{
    static const uint8_t cls[] = {0x00, 0x7F, 0x80, 0x8F, 0x90, 0x9F, 0xA0, 0xBF, 0xC0, 0xE0, 0xF0, 0xFF};
    enum { NCLS = sizeof(cls) };
    unsigned long cases = 0;
    VERIFY_ASSERT(CJ_fix_to_utf8(NULL, 16) == 0);

    /* Exact-size heap buffers, so any off-by-one lands in an ASan redzone. */
    uint8_t* o[5];
    uint8_t* d[5];
    uint8_t* t[5];
    for (int n = 1; n <= 4; n++) {
        o[n] = malloc((size_t)n);
        d[n] = malloc((size_t)n);
        t[n] = malloc((size_t)n);
        VERIFY_ASSERT(o[n] && d[n] && t[n]);
    }
    VERIFY_ASSERT(CJ_fix_to_utf8(d[1], 0) == 0);
    VERIFY_ASSERT(CJ_fix_to_utf8(d[1], -1) == 0);
    for (unsigned a = 0; a < 256; a++) {
        o[1][0] = (uint8_t)a;
        run(o[1], d[1], t[1], 1);
        cases++;
        for (unsigned b = 0; b < 256; b++) {
            o[2][0] = (uint8_t)a;
            o[2][1] = (uint8_t)b;
            run(o[2], d[2], t[2], 2);
            cases++;
        }
    }
    for (unsigned a = 0x80; a < 256; a++) {
        for (unsigned b = 0; b < 256; b++) {
            for (unsigned c = 0; c < 256; c++) {
                o[3][0] = (uint8_t)a;
                o[3][1] = (uint8_t)b;
                o[3][2] = (uint8_t)c;
                run(o[3], d[3], t[3], 3);
                cases++;
            }
            for (unsigned c = 0; c < NCLS; c++) {
                for (unsigned e = 0; e < NCLS; e++) {
                    o[4][0] = (uint8_t)a;
                    o[4][1] = (uint8_t)b;
                    o[4][2] = cls[c];
                    o[4][3] = cls[e];
                    run(o[4], d[4], t[4], 4);
                    cases++;
                }
            }
        }
    }
    for (int n = 1; n <= 4; n++) {
        free(o[n]);
        free(d[n]);
        free(t[n]);
    }
    uint64_t s = 0x9E3779B97F4A7C15u;
    for (int64_t len = 5; len <= 4099; len += 1 + len / 16) {
        uint8_t* p = malloc((size_t)len);
        uint8_t* q = malloc((size_t)len);
        uint8_t* r = malloc((size_t)len);
        VERIFY_ASSERT(p && q && r);
        for (int rep = 0; rep < 50; rep++) {
            for (int64_t i = 0; i < len; i++) {
                s ^= s << 13;
                s ^= s >> 7;
                s ^= s << 17;
                p[i] = (uint8_t)((rep & 1) ? (s >> 32) : ((s >> 32) | 0x80));
            }
            run(p, q, r, len);
            cases++;
        }
        free(p);
        free(q);
        free(r);
    }
    printf("utf8_fix: %lu cases\n", cases);
    return 0;
}
#endif
