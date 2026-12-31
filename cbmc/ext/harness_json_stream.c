/*
 * Direct-source harness: stdx/src/stdx/encoding/json/stream/native/utils.c
 *   CJ_ReadString, CJ_JSON_FloatPrint
 *
 * CJ_ReadString
 *   1. Never reads outside [left, right).
 *   2. Agrees with an independent RFC 3629 / RFC 8259 scanner on every result:
 *      quote or backslash index, truncated-tail index, -1 (bad UTF-8), -2 (control).
 * CJ_JSON_FloatPrint
 *   3. NULL, non-positive and > INT32_MAX destSize are rejected with no write.
 *   4. ret == -1, or 1 <= ret <= destSize with exactly ret bytes written.
 *   5. The thread locale is restored on every path.
 *   6. (native) finite doubles round-trip bit-exactly in <= 24 bytes.
 * Built once per function: -DEXT_FLOAT selects CJ_JSON_FloatPrint, otherwise CJ_ReadString.
 * Under CBMC libc is replaced by contract stubs: snprintf may fail or report any
 * length, strtod may stop anywhere, newlocale may fail.
 *
 * NEGATIVE_CONTROL: truncated buffer. `right` exceeds the allocation, so the 3-byte
 * sequence check reads past the heap block; with EXT_FLOAT, destSize exceeds it and
 * the final memcpy writes past the end.
 */
#include "cbmc_common.h"
#include <float.h>
#include <locale.h>
#include <string.h>

#ifdef __CPROVER__
static struct __locale_struct g_c_loc;
static struct __locale_struct g_user_loc;
static locale_t g_thread_loc = &g_user_loc;

static locale_t stub_newlocale(int mask, const char* name, locale_t base)
{
    (void)mask;
    (void)name;
    (void)base;
    return nondet_bool() ? &g_c_loc : (locale_t)0;
}
static void stub_freelocale(locale_t loc)
{
    (void)loc;
}
static locale_t stub_uselocale(locale_t loc)
{
    locale_t prev = g_thread_loc;
    if (loc != (locale_t)0) {
        g_thread_loc = loc;
    }
    return prev;
}
static int stub_snprintf(char* buf, size_t n, const char* fmt, double v)
{
    (void)fmt;
    (void)v;
    __CPROVER_assert(n == 32, "snprintf bound equals the tmp buffer size");
    int r = nondet_int();
    __CPROVER_havoc_slice(buf, n);
    if (r >= 0) {
        buf[r < 31 ? r : 31] = '\0';
    }
    return r;
}
static double stub_strtod(const char* s, char** end)
{
    unsigned off = nondet_uint();
    __CPROVER_assume(off < 32);
    *end = (char*)s + off;
    double d;
    return d;
}
#define newlocale stub_newlocale
#define freelocale stub_freelocale
#define uselocale stub_uselocale
#define snprintf stub_snprintf
#define strtod stub_strtod
#endif

#if defined(__CPROVER__) && defined(EXT_LEN) && EXT_LEN < 8
/* Avoid CBMC symbolically unrolling 16B/8B SWAR loops that are unreachable for EXT_LEN < 8. */
#undef __BYTE_ORDER__
#endif

#include EXT_JSON_STREAM_UTILS_C

#ifdef __CPROVER__
#undef newlocale
#undef freelocale
#undef uselocale
#undef snprintf
#undef strtod
#endif

#include "ext_utf8_ref.h"

static int64_t ref_scan(const uint8_t* s, int64_t left, int64_t right)
{
    int64_t i = left;
    while (i < right) {
        uint8_t a = s[i];
        if (a == '"' || a == '\\') {
            return i;
        }
        if (a < 0x20) {
            return -2;
        }
        if (a >= 0x80) {
            if (a < 0xC0) {
                return -1;
            }
            int64_t need = a < 0xE0 ? 2 : a < 0xF0 ? 3 : 4;
            if (need > right - i) {
                return i;
            }
            int64_t n = ref_seq_len(s + i, right - i);
            if (n == 0) {
                return -1;
            }
            i += n;
        } else {
            i++;
        }
    }
    return i;
}

static void check_read(const uint8_t* s, int64_t left, int64_t right)
{
    int64_t r = CJ_ReadString(s, left, right);
    VERIFY_ASSERT_MSG(r == ref_scan(s, left, right), "matches reference scanner");
    VERIFY_ASSERT_MSG(r == -1 || r == -2 || (r >= left && r <= right), "result domain");
    if (r >= 0) {
        VERIFY_ASSERT_MSG(ref_valid_utf8(s + left, r - left), "accepted prefix is well-formed UTF-8");
    }
}

#if defined(NEGATIVE_CONTROL) && defined(EXT_FLOAT)
int main(void)
{
    uint8_t* dest = (uint8_t*)malloc(2);
    if (dest == NULL) {
        return 0;
    }
    int64_t r = CJ_JSON_FloatPrint(0.125, dest, 32);
    printf("negative control returned %lld\n", (long long)r);
    free(dest);
    return 0;
}
#elif defined(NEGATIVE_CONTROL)
int main(void)
{
    uint8_t* s = (uint8_t*)malloc(2);
    if (s == NULL) {
        return 0;
    }
    s[0] = 'a';
    s[1] = 0xE4;
    int64_t r = CJ_ReadString(s, 0, 4);
    printf("negative control returned %lld\n", (long long)r);
    free(s);
    return 0;
}
#elif defined(__CPROVER__)
#ifndef EXT_LEN
#define EXT_LEN 4
#endif
#define MAX_DEST 8
#ifndef EXT_FLOAT
int main(void)
{
    /* One concrete length per run: a symbolic length multiplies the solving time. */
    uint8_t* s = (uint8_t*)malloc(EXT_LEN);
    if (s != NULL) {
        for (int64_t i = 0; i < EXT_LEN; i++) {
            s[i] = nondet_uchar();
        }
        check_read(s, EXT_LEN, EXT_LEN);
        check_read(s, EXT_LEN > 1 ? 1 : 0, EXT_LEN);
        check_read(s, 0, EXT_LEN);
        free(s);
    }
    return 0;
}
#else
int main(void)
{
    double num;
    int64_t bad = nondet_i64();
    __CPROVER_assume(bad <= 0 || bad > INT32_MAX);
    uint8_t one = 0x5A;
    VERIFY_ASSERT(CJ_JSON_FloatPrint(num, NULL, nondet_i64()) == -1);
    VERIFY_ASSERT(CJ_JSON_FloatPrint(num, &one, bad) == -1);
    VERIFY_ASSERT(one == 0x5A);

    int64_t cap = nondet_i64();
    __CPROVER_assume(cap >= 1 && cap <= MAX_DEST);
    uint8_t* dest = (uint8_t*)malloc((size_t)cap);
    if (dest == NULL) {
        return 0;
    }
    int64_t k = nondet_i64();
    __CPROVER_assume(k >= 0 && k < cap);
    dest[k] = 0x5A;
    int64_t r = CJ_JSON_FloatPrint(num, dest, cap);
    VERIFY_ASSERT_MSG(r == -1 || (r >= 1 && r <= cap && r < 32), "print result domain");
    VERIFY_ASSERT_MSG(r > k || dest[k] == 0x5A, "bytes past the result are untouched");
    VERIFY_ASSERT_MSG(g_thread_loc == &g_user_loc, "thread locale restored");
    free(dest);
    return 0;
}
#endif
#else
static void check_float(double num)
{
    uint8_t big[64];
    memset(big, 0x5A, sizeof(big));
    locale_t before = uselocale((locale_t)0);
    int64_t r = CJ_JSON_FloatPrint(num, big, sizeof(big));
    VERIFY_ASSERT(uselocale((locale_t)0) == before);
    VERIFY_ASSERT(r >= 1 && r <= 24);
    VERIFY_ASSERT(big[r] == 0x5A);
    char text[64];
    memcpy(text, big, (size_t)r);
    text[r] = '\0';
    VERIFY_ASSERT(strchr(text, ',') == NULL);
    double back = strtod(text, NULL);
    VERIFY_ASSERT_MSG(memcmp(&back, &num, sizeof(num)) == 0, "round trip");

    uint8_t* exact = malloc((size_t)r);
    VERIFY_ASSERT(exact != NULL);
    VERIFY_ASSERT(CJ_JSON_FloatPrint(num, exact, r) == r);
    VERIFY_ASSERT(memcmp(exact, big, (size_t)r) == 0);
    if (r > 1) {
        memset(exact, 0x5A, (size_t)r);
        VERIFY_ASSERT(CJ_JSON_FloatPrint(num, exact, r - 1) == -1);
        VERIFY_ASSERT(exact[0] == 0x5A);
    }
    free(exact);
}

#ifndef EXT_FLOAT
int main(void)
{
    static const uint8_t cls[] = {0x00, 0x1F, 0x20, '"', '\\', 0x7F, 0x80, 0x8F, 0x90, 0x9F, 0xA0, 0xBF, 0xC0, 0xFF};
    enum { NCLS = sizeof(cls) };
    unsigned long scans = 0;
    uint8_t* b[5];
    for (int n = 0; n <= 4; n++) {
        b[n] = malloc((size_t)(n ? n : 1));
        VERIFY_ASSERT(b[n] != NULL);
    }
    check_read(b[0], 0, 0);
    for (unsigned a = 0; a < 256; a++) {
        b[1][0] = (uint8_t)a;
        check_read(b[1], 0, 1);
        for (unsigned c = 0; c < 256; c++) {
            b[2][0] = (uint8_t)a;
            b[2][1] = (uint8_t)c;
            check_read(b[2], 0, 2);
            check_read(b[2], 1, 2);
            for (unsigned d = 0; d < 256; d++) {
                b[3][0] = (uint8_t)a;
                b[3][1] = (uint8_t)c;
                b[3][2] = (uint8_t)d;
                check_read(b[3], 0, 3);
                scans++;
            }
            for (unsigned d = 0; d < NCLS; d++) {
                for (unsigned e = 0; e < NCLS; e++) {
                    b[4][0] = (uint8_t)a;
                    b[4][1] = (uint8_t)c;
                    b[4][2] = cls[d];
                    b[4][3] = cls[e];
                    check_read(b[4], 0, 4);
                    scans++;
                }
            }
        }
    }
    for (int n = 0; n <= 4; n++) {
        free(b[n]);
    }
    printf("json_stream: %lu scans\n", scans);
    return 0;
}
#else
int main(void)
{
    uint8_t one = 0x5A;
    VERIFY_ASSERT(CJ_JSON_FloatPrint(1.0, NULL, 32) == -1);
    VERIFY_ASSERT(CJ_JSON_FloatPrint(1.0, &one, 0) == -1);
    VERIFY_ASSERT(CJ_JSON_FloatPrint(1.0, &one, INT64_MIN) == -1);
    VERIFY_ASSERT(CJ_JSON_FloatPrint(1.0, &one, (int64_t)INT32_MAX + 1) == -1);
    VERIFY_ASSERT(one == 0x5A);

    static const double fixed[] = {0.0, -0.0, 1.0, 0.1, 1.0 / 3.0, 1e-7, 1e-308, 1e308, DBL_MAX, -DBL_MAX,
        DBL_MIN, -DBL_MIN, 4.9406564584124654e-324, -2.2250738585072011e-308, 9007199254740993.0, 123456789012345678.0};
    bool comma = setlocale(LC_NUMERIC, "de_DE.UTF-8") != NULL;
    for (size_t i = 0; i < sizeof(fixed) / sizeof(fixed[0]); i++) {
        check_float(fixed[i]);
    }
    uint64_t s = 0x9E3779B97F4A7C15u;
    unsigned long floats = 0;
    for (int i = 0; i < 100000; i++) {
        s ^= s << 13;
        s ^= s >> 7;
        s ^= s << 17;
        double v;
        memcpy(&v, &s, sizeof(v));
        if (v != v || v > DBL_MAX || v < -DBL_MAX) {
            continue;
        }
        check_float(v);
        floats++;
    }
    if (g_c_numeric_locale != (locale_t)0) {
        freelocale(g_c_numeric_locale);
    }
    printf("json_float_print: %lu random doubles, comma locale %s\n", floats, comma ? "used" : "not installed");
    return 0;
}
#endif
#endif
