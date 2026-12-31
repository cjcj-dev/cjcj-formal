/* Shared helpers: assertions, nondeterministic choice and a leak-counted heap that fails its k-th allocation. */
#ifndef REMAINING_COMMON_H
#define REMAINING_COMMON_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef __CPROVER__
extern unsigned int nondet_uint(void);
extern uint64_t nondet_u64(void);
#define CHECK(cond, msg) __CPROVER_assert((cond), msg)
static unsigned choose(unsigned n) /* any value in [0, n) */
{
    unsigned v = nondet_uint();
    __CPROVER_assume(v < n);
    return v;
}
static uint64_t any64(void) { return nondet_u64(); }
#else
#define CHECK(cond, msg)                                                                        \
    do {                                                                                        \
        if (!(cond)) {                                                                          \
            fprintf(stderr, "CHECK FAILED at %s:%d: %s (%s)\n", __FILE__, __LINE__, msg, #cond); \
            fflush(stderr);                                                                     \
            abort();                                                                            \
        }                                                                                       \
    } while (0)
static uint64_t g_seed = 1;
static uint64_t any64(void)
{
    g_seed ^= g_seed >> 12;
    g_seed ^= g_seed << 25;
    g_seed ^= g_seed >> 27;
    return g_seed * 0x2545F4914F6CDD1Dull;
}
static unsigned choose(unsigned n) { return (unsigned)((any64() >> 32) % n); }
static void reseed(int i) { g_seed = (uint64_t)i * 0x9E3779B97F4A7C15ull; }
#endif

/* The runner proves one scenario per CBMC process: -DCBMC_CASE=k -DCBMC_SHAPE=concrete layout. */
#ifndef CBMC_CASE
#define CBMC_CASE 0
#endif
#ifndef CBMC_SHAPE
#define CBMC_SHAPE 0
#endif
/* A layout parameter: concrete under CBMC (bits of CBMC_SHAPE), random natively. */
#ifdef __CPROVER__
#define SHAPE(shift, n) ((unsigned)(CBMC_SHAPE) >> (shift) & 15u)
#else
#define SHAPE(shift, n) choose(n)
#endif

static int g_heap_live;    /* production allocations not yet released */
static int g_alloc_n;      /* allocations attempted in this scenario */
static int g_fail_at;      /* the k-th attempt fails (0: none) */
static int g_alloc_failed; /* the injected failure was delivered */

static void heap_reset(int fail_at)
{
    g_alloc_n = 0;
    g_fail_at = fail_at;
    g_alloc_failed = 0;
}

static int alloc_fails(void)
{
    if (++g_alloc_n == g_fail_at) {
        g_alloc_failed = 1;
        return 1;
    }
    return 0;
}

/* Harness-owned object of exactly n bytes: never fails, not counted. Native contents are poisoned. */
static void* exact(size_t n)
{
    void* p = malloc(n);
#ifdef __CPROVER__
    __CPROVER_assume(p != NULL);
#else
    if (p == NULL) {
        abort();
    }
    memset(p, 0xA5, n);
#endif
    return p;
}

static void raw_free(void* p) { free(p); }

/* Substituted for malloc/calloc/free inside the production files. */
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

static void* h_calloc(size_t n, size_t size)
{
    CHECK(size != 0 && n <= SIZE_MAX / size, "calloc size does not overflow");
    if (alloc_fails()) {
        return NULL;
    }
    g_heap_live++;
    size_t bytes = n * size;
#ifdef NEGATIVE_CONTROL
    bytes -= 1;
#endif
#ifdef __CPROVER__
    void* p = calloc(1, bytes);
    __CPROVER_assume(p != NULL);
#else
    void* p = exact(bytes);
    memset(p, 0, bytes);
#endif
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
