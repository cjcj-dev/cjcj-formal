#ifndef STDX_CRYPTO_COMPRESS_COMMON_H
#define STDX_CRYPTO_COMPRESS_COMMON_H
/* The same checks run under CBMC (nondeterministic inputs) and natively (fixed boundaries plus seeded fuzz). */
#include "cbmc_common.h"
#include <limits.h>
#include <string.h>

#ifndef TK_CASE
#define TK_CASE 0 /* which scenario CBMC proves; native builds run all of them */
#endif
#ifndef TK_LEN
#define TK_LEN 3 /* scenario size */
#endif

#ifdef __CPROVER__
/* Arbitrary value in [0, n). */
__attribute__((unused)) static unsigned pick(unsigned n)
{
    unsigned v = nondet_uint();
    __CPROVER_assume(v < n);
    return v;
}
#define TK_READABLE(p, n) VERIFY_ASSERT_MSG(__CPROVER_r_ok((p), (n)), "callee may read the range")
#define TK_WRITABLE(p, n) VERIFY_ASSERT_MSG(__CPROVER_w_ok((p), (n)), "callee may write the range")
#else
static uint64_t g_rng = 0x9E3779B97F4A7C15ULL;
__attribute__((unused)) static unsigned pick(unsigned n)
{
    g_rng ^= g_rng << 13;
    g_rng ^= g_rng >> 7;
    g_rng ^= g_rng << 17;
    return (unsigned)((g_rng >> 11) % n);
}
/* Touch every byte so that ASan reports a range that is not accessible. */
__attribute__((unused)) static void tk_touch_read(const void* p, size_t n)
{
    volatile unsigned char sink = 0;
    for (size_t i = 0; i < n; i++) {
        sink ^= ((const volatile unsigned char*)p)[i];
    }
    (void)sink;
}
#define TK_READABLE(p, n) tk_touch_read((p), (n))
#define TK_WRITABLE(p, n) memset((p), 0x5a, (n))
#endif

/* Heap block of a constant size, so CBMC never sees a symbolic allocation. */
static void* xalloc(size_t n)
{
    void* p = malloc(n);
#ifdef __CPROVER__
    __CPROVER_assume(p != NULL);
#else
    if (p == NULL) {
        abort();
    }
#endif
    return p;
}

/* An injected failure happened. Without one the production code has to succeed. */
static bool g_failed;

/* Failure injection: under CBMC any call may fail; natively bit i of g_failMask fails call i. */
#ifdef __CPROVER__
__attribute__((unused)) static bool tk_fail(void)
{
    bool fail = nondet_bool();
    g_failed = g_failed || fail;
    return fail;
}
#else
__attribute__((unused)) static uint64_t g_failMask;
static unsigned g_failPoint;
__attribute__((unused)) static bool tk_fail(void)
{
    bool fail = ((g_failMask >> (g_failPoint++ & 63)) & 1) != 0;
    g_failed = g_failed || fail;
    return fail;
}
#endif

/* ---- live objects, counted per kind; a second release is a double free of real heap memory ---- */
enum { L_HEAP, L_STATE, L_X509, L_INT, L_BN, L_TIME, L_EXT, L_STACK, L_GNAME, L_OBJ, L_BITS, L_STORE, L_CTX, L_PKEY, L_REQ, L_XNAME, L_COUNT };
static int g_live[L_COUNT];

__attribute__((unused)) static void* obj_new(int kind, size_t size)
{
    if (tk_fail()) {
        return NULL;
    }
    g_live[kind]++;
    return xalloc(size);
}

__attribute__((unused)) static void obj_free(int kind, void* p)
{
    if (p != NULL) {
        g_live[kind]--;
        free(p);
    }
}

__attribute__((unused)) static void expect_clean(void)
{
    bool clean = true;
    for (int i = 0; i < L_COUNT; i++) {
        clean = clean && g_live[i] == 0;
    }
    VERIFY_ASSERT_MSG(clean, "every object released exactly once");
}

/* malloc, calloc and free as seen by the production source: fallible and counted. */
#ifdef __CPROVER__
/* The sizes that the scenario expects, so that every block has a constant size; any other request is an error. */
static size_t g_sizes[3];
__attribute__((unused)) static void* tk_malloc(size_t n)
{
    bool expected = n != 0 && (n == g_sizes[0] || n == g_sizes[1] || n == g_sizes[2]);
    VERIFY_ASSERT_MSG(expected, "the allocation has the size of its content");
    __CPROVER_assume(expected);
    return n == g_sizes[0] ? obj_new(L_HEAP, g_sizes[0]) : n == g_sizes[1] ? obj_new(L_HEAP, g_sizes[1]) : obj_new(L_HEAP, g_sizes[2]);
}
#else
__attribute__((unused)) static void* tk_malloc(size_t n) { return obj_new(L_HEAP, n); }
#endif
__attribute__((unused)) static void* tk_calloc(size_t n, size_t size)
{
    void* p = obj_new(L_HEAP, n * size);
    if (p != NULL) {
        memset(p, 0, n * size);
    }
    return p;
}
__attribute__((unused)) static void tk_free(void* p) { obj_free(L_HEAP, p); }

#ifndef __CPROVER__
static void run_all(void);
/* No failure, every single failure and every pair among the first 24 fallible calls; then random masks. */
__attribute__((unused)) static void tk_fuzz(void)
{
    unsigned long runs = 0;
    for (int round = 0; round < 12; round++) {
        for (int i = -1; i < 24; i++) {
            for (int j = i; j < 24; j++) {
                g_failMask = i < 0 ? 0 : (1ULL << i) | (1ULL << j);
                run_all();
                runs++;
            }
        }
    }
    for (int k = 0; k < 4000; k++) {
        g_failMask = ((uint64_t)pick(1U << 30) << 30 | pick(1U << 30)) & ((uint64_t)pick(1U << 30) << 30 | pick(1U << 30));
        run_all();
        runs++;
    }
    printf("%lu failure-injection rounds\n", runs);
}
#define TK_START() (g_failed = false, g_failPoint = 0)
#else
#define TK_START() (g_failed = false)
#ifdef REACHABILITY
#define TK_REACHED() __CPROVER_assert(0, "end of scenario") /* must fail, or the proof would be vacuous */
#else
#define TK_REACHED() ((void)0)
#endif
#endif
/* Arbitrary bytes. */
__attribute__((unused)) static void tk_fill(unsigned char* p, unsigned n)
{
    for (unsigned i = 0; i < n; i++) {
#ifdef __CPROVER__
        p[i] = nondet_uchar();
#else
        p[i] = (unsigned char)pick(256);
#endif
    }
}

/* Full-range values; natively biased towards the signed and unsigned boundaries. */
__attribute__((unused)) static uint32_t any32(void)
{
#ifdef __CPROVER__
    return nondet_uint();
#else
    static const uint32_t edge[] = {0, 1, 0x7ffffffeU, 0x7fffffffU, 0x80000000U, 0xfffffffeU, 0xffffffffU, 07777};
    return pick(3) == 0 ? edge[pick(8)] : (uint32_t)(pick(1U << 16) << 16 | pick(1U << 16));
#endif
}
__attribute__((unused)) static uint64_t any64(void) { return (uint64_t)any32() << 32 | any32(); }
#endif
