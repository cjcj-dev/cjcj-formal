/*
 * Direct-source harness: stdlib/libs/std/net/native/utils.c (CJ_SOCKET_GetErrMessage)
 *
 * Built twice by run_cbmc_ext.py: with -D_GNU_SOURCE (GNU strerror_r, char*) and
 * without it (XSI strerror_r, int), so both #if branches of the real file are checked.
 *
 *   1. A non-NULL result is a fresh heap block, NUL-terminated within BUF_SIZE, that
 *      the Cangjie caller can free() (net/socket_util.cj formatError).
 *   2. A NULL result leaks nothing, including when malloc fails.
 *   3. A successful strerror_r always yields a non-NULL message.
 *   4. GNU: static strings are copied, and messages >= BUF_SIZE are truncated.
 *
 * NEGATIVE_CONTROL: strerror_r has the other flavour's return convention (the
 * GNU/XSI mix-up). The real code then drops a valid message, violating property 3.
 */
#include "cbmc_common.h"
#include <errno.h>
#include <limits.h>
#include <netdb.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <sys/uio.h>

#if defined(_GNU_SOURCE) && defined(__GLIBC__)
#define GNU_FLAVOUR 1
#else
#define GNU_FLAVOUR 0
#endif

enum source { SRC_REAL, SRC_BUF, SRC_SHORT, SRC_LONG, SRC_FAIL };
static enum source g_source;
static bool g_fail_malloc;
static int g_allocs;
static int g_frees;

#define TEN "0123456789"
#define SEVENTY TEN TEN TEN TEN TEN TEN TEN
static const char k_short[] = "short";
static const char k_long[] = SEVENTY SEVENTY SEVENTY; /* 210 characters */

static void* h_malloc(size_t n)
{
    if (g_fail_malloc) {
        return NULL;
    }
    void* p = malloc(n);
#ifdef __CPROVER__
    __CPROVER_assume(p != NULL);
#endif
    g_allocs++;
    return p;
}

static void h_free(void* p)
{
    if (p != NULL) {
        g_frees++;
    }
    free(p);
}

static void put_buf(char* buf)
{
    buf[0] = 'b';
    buf[1] = '\0';
}

#if GNU_FLAVOUR
static char* h_strerror_r(int n, char* buf, size_t size)
{
    VERIFY_ASSERT(size == 200);
#ifdef NEGATIVE_CONTROL
    (void)n;
    put_buf(buf);
    return (char*)(intptr_t)0; /* XSI convention: 0 means success */
#else
    switch (g_source) {
        case SRC_BUF:
            put_buf(buf);
            return buf;
        case SRC_SHORT:
            return (char*)k_short;
        case SRC_LONG:
            return (char*)k_long;
        case SRC_FAIL:
            return NULL;
        default:
            return strerror_r(n, buf, size);
    }
#endif
}
#elif defined(NEGATIVE_CONTROL)
static char* h_strerror_r(int n, char* buf, size_t size)
{
    (void)n;
    (void)size;
    put_buf(buf);
    return buf; /* GNU convention: non-NULL means success */
}
#else
static int h_strerror_r(int n, char* buf, size_t size)
{
    VERIFY_ASSERT(size == 200);
    switch (g_source) {
        case SRC_FAIL:
            return EINVAL;
        case SRC_REAL:
            return strerror_r(n, buf, size);
        default:
            put_buf(buf);
            return 0;
    }
}
#endif

#define malloc h_malloc
#define free h_free
#define strerror_r h_strerror_r
#include EXT_NET_UTILS_C
#undef malloc
#undef free
#undef strerror_r

static void check_stubbed(enum source source, bool fail_malloc)
{
    g_source = source;
    g_fail_malloc = fail_malloc;
    g_allocs = 0;
    g_frees = 0;
    char* r = CJ_SOCKET_GetErrMessage(EAGAIN);
    if (fail_malloc || source == SRC_FAIL) {
        VERIFY_ASSERT_MSG(r == NULL, "failure is reported as NULL");
        VERIFY_ASSERT_MSG(g_allocs == g_frees, "NULL result leaks nothing");
        return;
    }
    VERIFY_ASSERT_MSG(r != NULL, "successful strerror_r yields a message");
    VERIFY_ASSERT_MSG(g_allocs == 1 && g_frees == 0, "result is the live malloc block");
#if GNU_FLAVOUR
    const char* want = source == SRC_SHORT ? k_short : source == SRC_LONG ? k_long : "b";
    size_t want_len = source == SRC_SHORT ? sizeof(k_short) - 1 : source == SRC_LONG ? BUF_SIZE - 1 : 1;
#else
    const char* want = "b";
    size_t want_len = 1;
#endif
    VERIFY_ASSERT_MSG(r[want_len] == '\0', "terminated inside BUF_SIZE");
#ifdef __CPROVER__
    size_t i = nondet_uint(); /* one symbolic index stands for every position */
    __CPROVER_assume(i < want_len);
    VERIFY_ASSERT_MSG(r[i] == want[i], "message text preserved");
#else
    VERIFY_ASSERT_MSG(memcmp(r, want, want_len) == 0, "message text preserved");
#endif
    VERIFY_ASSERT_MSG(r != k_short && r != k_long, "result is not the static string");
    free(r);
}

#ifdef __CPROVER__
int main(void)
{
    enum source source = (enum source)nondet_int();
    __CPROVER_assume(source == SRC_BUF || source == SRC_SHORT || source == SRC_LONG || source == SRC_FAIL);
    check_stubbed(source, nondet_bool());
    return 0;
}
#else
int main(void)
{
    for (int s = SRC_BUF; s <= SRC_FAIL; s++) {
        check_stubbed((enum source)s, false);
        check_stubbed((enum source)s, true);
    }
#ifndef NEGATIVE_CONTROL
    int text = 0;
    int null = 0;
    g_source = SRC_REAL;
    g_fail_malloc = false;
    for (int i = -3; i <= 4097; i++) {
        int n = i == -3 ? INT_MIN : i == 4097 ? INT_MAX : i;
        g_allocs = 0;
        g_frees = 0;
        char* r = CJ_SOCKET_GetErrMessage(n);
        if (r == NULL) {
            VERIFY_ASSERT(g_allocs == g_frees);
            VERIFY_ASSERT_MSG(!GNU_FLAVOUR, "GNU strerror_r always has text");
            VERIFY_ASSERT_MSG(strncmp(strerror(n), "Unknown error", 13) == 0, "known errno has a message");
            null++;
        } else {
            VERIFY_ASSERT(strnlen(r, BUF_SIZE) < BUF_SIZE);
            VERIFY_ASSERT(strcmp(r, strerror(n)) == 0);
            free(r);
            text++;
        }
    }
    printf("net_strerror (%s): %d messages, %d unknown errno -> NULL\n", GNU_FLAVOUR ? "GNU" : "XSI", text, null);
#endif
    return 0;
}
#endif
