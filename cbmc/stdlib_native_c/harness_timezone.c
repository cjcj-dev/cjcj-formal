/*
 * Direct-source harness: stdlib/libs/std/time/native/timezone.c
 *
 * That file is NOT a TZif parser (the parser is std/time/zone_info_read.cj). It holds one function with
 * three #if variants. Each variant is compiled here from the real file by including it three times.
 *
 * Environment contract assumed: the platform getters NUL-terminate what they write (bionic documents it;
 * OH_TimeService_GetTimeZone is relied on for it). NEGATIVE_CONTROL drops that for the NDK getter.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "native_c_common.h"

static int g_open;         /* dlopen/dlclose balance */
static int g_dlopen_ok, g_dlsym_ok, g_code, g_prop_len;
static size_t g_len;       /* bytes before the terminator */
static char g_text[128];   /* what the platform getter produced */

static char* h_strdup(const char* s)
{
    size_t n = 0;
    while (s[n] != '\0') { /* over-read of the caller's stack buffer is caught here */
        n++;
    }
#if defined(__CPROVER__) && defined(NEGATIVE_CONTROL)
    __CPROVER_assume(n <= g_len); /* the over-read is already reported: keep the counterexample small */
#endif
    char* p = h_malloc(n + 1);
    if (p != NULL) {
        for (size_t i = 0; i <= n; i++) {
            p[i] = s[i];
        }
    }
    return p;
}

static void fill(char* out, size_t cap, int terminate)
{
    for (size_t i = 0; i < g_len && i < cap; i++) {
#ifdef __CPROVER__
        g_text[i] = (char)(200 + i % 50); /* content is never inspected by the wrapper: keep it concrete */
#else
        g_text[i] = (char)(1 + choose(255));
#endif
        out[i] = g_text[i];
    }
    if (terminate) {
        out[g_len] = '\0';
    }
}

int __system_property_get(const char* name, char* value)
{
    VERIFY_ASSERT(name[0] == 'p');
    g_len = g_prop_len > 0 ? (size_t)g_prop_len : 0;
    fill(value, 92, 1);
    return g_prop_len;
}

static int ndk_get(char* out, uint32_t len)
{
    VERIFY_ASSERT_MSG(len == 64, "NDK getter is told the real buffer size");
#ifdef NEGATIVE_CONTROL
    g_len = len;
    fill(out, len, 0);
#else
    fill(out, len, 1);
#endif
    return g_code;
}

static void* h_dlopen(const char* name, int flags)
{
    (void)name;
    (void)flags;
    if (!g_dlopen_ok) {
        return NULL;
    }
    g_open++;
    return &g_open;
}

static void* h_dlsym(void* handle, const char* name)
{
    VERIFY_ASSERT(handle == &g_open && g_open == 1 && name[0] == 'O');
    return g_dlsym_ok ? (void*)ndk_get : NULL;
}

static int h_dlclose(void* handle)
{
    VERIFY_ASSERT_MSG(handle == &g_open && g_open == 1, "dlclose of a live handle");
    g_open--;
    return 0;
}

#define strdup h_strdup
#define dlopen h_dlopen
#define dlsym h_dlsym
#define dlclose h_dlclose

#define CJ_TIME_GetLocalTimeZoneProperty Tz_default
#include TZ_SRC
#undef CJ_TIME_GetLocalTimeZoneProperty
#undef MAX_BUF_LENGTH

#define __android__ 1
#define CJ_TIME_GetLocalTimeZoneProperty Tz_android
#include TZ_SRC
#undef CJ_TIME_GetLocalTimeZoneProperty
#undef MAX_BUF_LENGTH
#undef __android__

#define __ohos__ 1
#define CJ_TIME_GetLocalTimeZoneProperty Tz_ohos
#include TZ_SRC
#undef CJ_TIME_GetLocalTimeZoneProperty
#undef __ohos__

static void check_result(char* r, int expect)
{
    VERIFY_ASSERT_MSG((r != NULL) == expect, "NULL exactly when a platform step failed");
    if (r != NULL) {
        size_t i = choose((unsigned)g_len + 1);
        VERIFY_ASSERT(r[g_len] == '\0');
        VERIFY_ASSERT(i == g_len || r[i] == g_text[i]);
        h_free(r); /* the Cangjie caller releases it with LibC.free */
    }
    VERIFY_ASSERT_MSG(g_heap_live == 0 && g_open == 0, "heap and dlopen balance");
}

static void run_case(unsigned c)
{
    g_malloc_fail = (int)choose(2);
    if (c == 0) {
        VERIFY_ASSERT(Tz_default() == NULL);
#ifdef __CPROVER__
        g_prop_len = CBMC_SHAPE - 1;
#else
        g_prop_len = (int)choose(93) - 1; /* error, empty, 1..91 = PROP_VALUE_MAX - 1 */
#endif
        check_result(Tz_android(), g_prop_len > 0 && !g_malloc_fail);
    } else {
        g_dlopen_ok = (int)choose(2);
        g_dlsym_ok = (int)choose(2);
        g_code = (int)choose(3) - 1;
#ifdef __CPROVER__
        g_len = CBMC_SHAPE;
#else
        g_len = choose(64);
#endif
        check_result(Tz_ohos(), g_dlopen_ok && g_dlsym_ok && g_code == 0 && !g_malloc_fail);
    }
}

int main(void)
{
#ifdef __CPROVER__
    run_case(CBMC_CASE);
#else
    enum { ROUNDS = 60000 };
    for (int i = 1; i <= ROUNDS; i++) {
        reseed(i);
        run_case((unsigned)i & 1);
    }
    printf("harness_timezone: PASS (%d rounds)\n", ROUNDS);
#endif
    return 0;
}
