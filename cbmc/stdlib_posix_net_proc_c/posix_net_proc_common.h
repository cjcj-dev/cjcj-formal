/* Shared helpers: nondeterministic choice, private errno, and a leak-counted heap that fails its k-th allocation. */
#ifndef POSIX_NET_PROC_COMMON_H
#define POSIX_NET_PROC_COMMON_H
#include "cbmc_common.h"
#include <errno.h>
#include <string.h>

/* choose(n) yields any value in [0, n): nondet under CBMC, seeded PRNG natively. */
#ifdef __CPROVER__
static unsigned choose(unsigned n)
{
    unsigned v = nondet_uint();
    __CPROVER_assume(v < n);
    return v;
}
#else
static uint64_t g_seed = 1;
static unsigned choose(unsigned n)
{
    g_seed ^= g_seed >> 12;
    g_seed ^= g_seed << 25;
    g_seed ^= g_seed >> 27;
    return (unsigned)((g_seed >> 16) % n);
}
static void reseed(int i) { g_seed = (uint64_t)i * 0x9E3779B97F4A7C15ull; }
#endif

/* The runner proves one scenario per CBMC process: -DCBMC_CASE=k -DCBMC_SHAPE=concrete layout. */
#ifndef CBMC_CASE
#define CBMC_CASE 0
#endif
#ifndef CBMC_SHAPE
#define CBMC_SHAPE 0
#endif

/* An environment choice: enumerated through CBMC_SHAPE bits 16.. under CBMC (concrete control flow), random natively. */
#ifdef __CPROVER__
#define FLAG(bit) (CBMC_SHAPE >> (16 + (bit)) & 1)
#else
#define FLAG(bit) ((int)choose(2))
#endif

/* Production code sees this errno, so a sanitizer runtime can never disturb the checks. */
static int g_errno;
#undef errno
#define errno g_errno

static int g_heap_live;    /* production allocations not yet released */
static int g_alloc_n;      /* production allocations attempted in this scenario */
static int g_fail_at;      /* the k-th attempt fails (0: none); later attempts succeed again */
static int g_alloc_failed; /* the injected failure was delivered */

static void heap_reset(int fail_at)
{
    g_alloc_n = 0;
    g_fail_at = fail_at;
    g_alloc_failed = 0;
}

static int alloc_fails(void)
{
    g_alloc_n++;
    if (g_alloc_n == g_fail_at) {
        g_alloc_failed = 1;
        errno = ENOMEM;
        return 1;
    }
    return 0;
}

/* Harness-owned object of exactly n bytes: never fails, not counted. */
static void* exact(size_t n)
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

static void raw_free(void* p) { free(p); } /* for exact(): bypasses the production heap count */

/* Substituted for malloc/calloc/strdup/free inside the production files. */
static void* h_malloc(size_t n)
{
    if (alloc_fails()) {
        return NULL;
    }
    g_heap_live++;
#ifdef NEGATIVE_CONTROL
    n -= 1; /* mutation: every object is one byte short */
#endif
    return exact(n);
}

#ifdef __CPROVER__
static void* h_calloc_struct(size_t bytes); /* per harness: the production struct, zeroed */
#define PNP_ARRAY(k)                                                  \
    case k: {                                                         \
        T* a = malloc((k) * sizeof(T));                               \
        __CPROVER_assume(a != NULL);                                  \
        for (int i = 0; i < (k); i++) {                               \
            a[i] = 0;                                                 \
        }                                                             \
        return a;                                                     \
    }
/* Typed, constant-size objects keep CBMC bounds exact and pointer arrays out of byte arithmetic. */
static void* zeroed_pointers(size_t n)
{
    typedef char* T;
    switch (n) {
        PNP_ARRAY(1) PNP_ARRAY(2) PNP_ARRAY(3) PNP_ARRAY(4) PNP_ARRAY(5)
        default: VERIFY_ASSERT_MSG(0, "unmodelled pointer array size"); return NULL;
    }
}
static void* zeroed_bytes(size_t n)
{
    typedef char T;
    switch (n) {
        PNP_ARRAY(1) PNP_ARRAY(2) PNP_ARRAY(3) PNP_ARRAY(4) PNP_ARRAY(5)
        case 4096: {
            char* a = calloc(4096, 1);
            __CPROVER_assume(a != NULL);
            return a;
        }
        default: VERIFY_ASSERT_MSG(0, "unmodelled byte array size"); return NULL;
    }
}
#endif

static void* h_calloc(size_t n, size_t size)
{
    VERIFY_ASSERT_MSG(size != 0 && n <= SIZE_MAX / size, "calloc size does not overflow");
    if (alloc_fails()) {
        return NULL;
    }
    g_heap_live++;
#ifdef __CPROVER__
#ifdef NEGATIVE_CONTROL
    n -= n > 1; /* mutation: every array is one element short */
#endif
    return size == sizeof(char*) ? zeroed_pointers(n) : (size == 1 ? zeroed_bytes(n) : h_calloc_struct(n * size));
#else
    size_t bytes = n * size;
#ifdef NEGATIVE_CONTROL
    bytes -= 1; /* mutation: every object is one byte short */
#endif
    void* p = exact(bytes);
    if (bytes != 0) {
        memset(p, 0, bytes);
    }
    return p;
#endif
}

static char* h_strdup(const char* s)
{
    size_t n = 0;
    while (s[n] != '\0') { /* an unterminated argument is an over-read here */
        n++;
    }
    if (alloc_fails()) {
        return NULL;
    }
    g_heap_live++;
    char* p = exact(n + 1);
    for (size_t i = 0; i <= n; i++) {
        p[i] = s[i];
    }
    return p;
}

static void h_free(void* p)
{
    if (p != NULL) {
        g_heap_live--;
        free(p); /* double/invalid free is caught by ASan / CBMC */
    }
}
#endif
