/*
 * Direct-source harness: stdlib/libs/std/convert/native/floatparse.c
 *
 * The file is a length-delimited wrapper around libc strtod_l/strtof_l; digit, exponent and mantissa
 * arithmetic happens inside libc. Natively the real libc runs. Under CBMC libc is modelled: it may stop
 * at any point up to the first NUL and return any value, so the proofs cover the wrapper, not libc.
 */
#define _GNU_SOURCE
#include <locale.h>
#include <math.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "native_c_common.h"

#ifdef __CPROVER__
static size_t g_len;     /* length the wrapper was given */
static size_t g_stop;    /* where the modelled strtod stopped */
static double g_value;
static int g_newlocale_calls, g_locale_ok, g_used_l;
static char g_locale_obj;
extern double nondet_double(void);
extern float nondet_float(void);

static double model(const char* s, char** end, int single)
{
    VERIFY_ASSERT_MSG(s[g_len] == '\0', "buffer is NUL-terminated at len");
    g_stop = choose((unsigned)g_len + 1);
#if CBMC_SHAPE <= 8
    for (size_t i = 0; i < g_len; i++) {
        if (s[i] == '\0') {
            __CPROVER_assume(g_stop <= i);
        }
    }
#endif
    *end = (char*)s + g_stop;
    g_value = single ? (double)nondet_float() : nondet_double();
    return g_value;
}
static locale_t m_newlocale(int mask, const char* name, locale_t base)
{
    VERIFY_ASSERT(mask == LC_NUMERIC_MASK && name[0] == 'C' && name[1] == '\0' && base == (locale_t)0);
    g_newlocale_calls++;
    return g_locale_ok ? (locale_t)(void*)&g_locale_obj : (locale_t)0;
}
static double m_strtod_l(const char* s, char** e, locale_t l) { (void)l; g_used_l = 1; return model(s, e, 0); }
static float m_strtof_l(const char* s, char** e, locale_t l) { (void)l; g_used_l = 1; return (float)model(s, e, 1); }
static double m_strtod(const char* s, char** e) { g_used_l = 0; return model(s, e, 0); }
static float m_strtof(const char* s, char** e) { g_used_l = 0; return (float)model(s, e, 1); }
#define newlocale m_newlocale
#define strtod_l m_strtod_l
#define strtof_l m_strtof_l
#define strtod m_strtod
#define strtof m_strtof
#endif
#define malloc h_malloc
#define free h_free
#include FP_SRC
#undef malloc
#undef free

static int same(double a, double b) { return a == b ? signbit(a) == signbit(b) : (a != a && b != b); }

static void null_args(void)
{
    uint8_t b[1] = {'1'};
    double d = 7.0;
    float f = 7.0f;
    VERIFY_ASSERT(CJ_STRTOD_LEN(NULL, 1, &d) == 0 && CJ_STRTOD_LEN(b, 0, &d) == 0 && CJ_STRTOD_LEN(b, 1, NULL) == 0);
    VERIFY_ASSERT(CJ_STRTOF_LEN(NULL, 1, &f) == 0 && CJ_STRTOF_LEN(b, 0, &f) == 0 && CJ_STRTOF_LEN(b, 1, NULL) == 0);
    VERIFY_ASSERT(CJ_STRTOD(NULL) == NULL && d == 7.0 && f == 7.0f && g_heap_live == 0);
}

#ifdef __CPROVER__
/* case 0: CJ_STRTOD_LEN, case 1: CJ_STRTOF_LEN; shape = len, input object is exactly len bytes. */
static void len_case(int single)
{
    size_t len = CBMC_SHAPE;
#ifdef NEGATIVE_CONTROL
    uint8_t* in = exact(len - 1);
#else
    uint8_t* in = exact(len);
#endif
    double d = 7.0;
    float f = 7.0f;
    g_len = len;
    g_locale_ok = (int)choose(2);
    g_malloc_fail = (int)choose(2);
    int32_t ok = single ? CJ_STRTOF_LEN(in, len, &f) : CJ_STRTOD_LEN(in, len, &d);
    if (g_malloc_fail && len >= 512) {
        VERIFY_ASSERT_MSG(ok == 0 && g_newlocale_calls == 0, "allocation failure is a reject");
    } else {
        VERIFY_ASSERT_MSG(ok == (g_stop == len), "accept exactly when all len bytes were consumed");
        VERIFY_ASSERT(g_used_l == g_locale_ok && g_newlocale_calls == 1);
    }
    VERIFY_ASSERT_MSG(!ok || (single ? same(f, (float)g_value) : same(d, g_value)), "value stored unchanged");
    VERIFY_ASSERT_MSG(ok || (d == 7.0 && f == 7.0f), "out untouched on reject");
    VERIFY_ASSERT_MSG(g_heap_live == 0, "heap balance");
}

/* case 2: CJ_STRTOD on a string of at most shape bytes; the locale is initialised once for two calls. */
static void cstr_case(void)
{
    char* s = (char*)exact(CBMC_SHAPE + 1);
    s[CBMC_SHAPE] = '\0';
    size_t n = 0;
    while (s[n] != '\0') {
        n++;
    }
#ifndef FIND_STRTOD_EMPTY
    __CPROVER_assume(n > 0);
#endif
    g_len = n;
    g_locale_ok = (int)choose(2);
    g_malloc_fail = (int)choose(2);
    for (int i = 0; i < 2; i++) {
        double* r = CJ_STRTOD(s);
        VERIFY_ASSERT((r != NULL) == (g_stop == n && !g_malloc_fail));
        VERIFY_ASSERT_MSG(r == NULL || n > 0, "empty string is not a number");
        VERIFY_ASSERT(r == NULL || same(*r, g_value));
        h_free(r);
    }
    VERIFY_ASSERT(g_newlocale_calls == 1 && g_heap_live == 0);
}
#else
/* Reference: libc on a private copy; accepted iff the whole buffer (no embedded NUL) is consumed. */
static void check(const char* bytes, size_t len)
{
#ifdef NEGATIVE_CONTROL
    uint8_t* in = exact(len - 1);
    memcpy(in, bytes, len - 1);
#else
    uint8_t* in = exact(len);
    memcpy(in, bytes, len);
#endif
    char* ref = (char*)exact(len + 1);
    memcpy(ref, bytes, len);
    ref[len] = '\0';
    char* end;
    double rd = strtod(ref, &end);
    int okd = (size_t)(end - ref) == len;
    float rf = strtof(ref, &end);
    int okf = (size_t)(end - ref) == len;
    double d = 7.0;
    float f = 7.0f;
    VERIFY_ASSERT(CJ_STRTOD_LEN(in, len, &d) == okd && same(d, okd ? rd : 7.0));
    VERIFY_ASSERT(CJ_STRTOF_LEN(in, len, &f) == okf && same(f, okf ? rf : 7.0f));
    if (memchr(ref, 0, len) == NULL) {
        double* r = CJ_STRTOD(ref);
        VERIFY_ASSERT((r != NULL) == okd && (r == NULL || same(*r, rd)));
        h_free(r);
    }
    g_malloc_fail = 1;
    VERIFY_ASSERT(CJ_STRTOD_LEN(in, len, &d) == (okd && len < 512));
    g_malloc_fail = 0;
    VERIFY_ASSERT_MSG(g_heap_live == 0, "heap balance");
    free(in);
    free(ref);
}

static void known(const char* s, double want)
{
    double d = 7.0;
    VERIFY_ASSERT(CJ_STRTOD_LEN((const uint8_t*)s, strlen(s), &d) == 1 && same(d, want));
    check(s, strlen(s));
}
#endif

int main(void)
{
#ifdef __CPROVER__
    switch (CBMC_CASE) {
        case 0: len_case(0); break;
        case 1: len_case(1); break;
        case 2: cstr_case(); break;
        default: null_args(); break;
    }
#else
#ifdef FIND_STRTOD_EMPTY
    char empty[1] = "";
    VERIFY_ASSERT_MSG(CJ_STRTOD(empty) == NULL, "empty string is not a number");
#endif
    enum { ROUNDS = 40000 };
    static const char alpha[] = "0123456789.eE+-xXpPinfatyNAN() \t";
    static char b[4096];
    null_args();
    known("1.5", 1.5);
    known("-0.0", -0.0);
    known("+.5e1", 5.0);
    known("inf", INFINITY);
    known("-Infinity", -INFINITY);
    known("nan", NAN);
    known("1e400", INFINITY);
    known("-1e99999999999999999999", -INFINITY);
    known("1e-99999999999999999999", 0.0);
    known("0x1.8p1", 3.0);
    known("0x1p-1074", 0x1p-1074);
    known("0x1p-1075", 0.0);
    known("0x1p99999999999999999999", INFINITY);
    known("1.7976931348623157e308", 0x1.fffffffffffffp1023);
    known("9007199254740993", 9007199254740992.0);
    check("1\0002", 3);
    check("\0", 1);
    check("1.5 ", 4);
    check("1e", 2);
    check("0x", 2);
    for (int i = 1; i <= ROUNDS; i++) {
        reseed(i);
        size_t len = 1 + choose(24);
        if (i % 16 == 0) {
            len = 505 + choose(16); /* the 512-byte stack/heap switch */
        } else if (i % 257 == 0) {
            len = 2000 + choose(2000);
        }
        unsigned mode = choose(4); /* 0: any byte, 1: alphabet, 2-3: digits with one '.' or exponent */
        for (size_t k = 0; k < len; k++) {
            b[k] = (char)(mode == 0 ? choose(256) : mode == 1 ? alpha[choose(sizeof(alpha))] : '0' + choose(10));
        }
        if (mode >= 2 && len > 4) {
            b[choose((unsigned)len - 3)] = '.';
            if (mode == 3) {
                b[len - 3] = 'e';
                b[len - 2] = "+-1"[choose(3)];
            }
        }
        check(b, len);
    }
    printf("harness_floatparse: PASS (%d rounds)\n", ROUNDS);
#endif
    return 0;
}
