/* Shared helpers: nondeterministic choice and exact-size, leak-counted heap. */
#ifndef NATIVE_C_COMMON_H
#define NATIVE_C_COMMON_H
#include "cbmc_common.h"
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

/* The runner proves one scenario per CBMC process: -DCBMC_CASE=k -DCBMC_SHAPE=concrete size. */
#ifndef CBMC_CASE
#define CBMC_CASE 0
#endif
#ifndef CBMC_SHAPE
#define CBMC_SHAPE 0
#endif

static int g_heap_live;   /* allocations made by production code and not yet released */
static int g_malloc_fail; /* next production allocations fail */

/* Harness-owned object of exactly n bytes: never fails, not counted. */
static uint8_t* exact(size_t n)
{
    uint8_t* p = malloc(n);
#ifdef __CPROVER__
    __CPROVER_assume(p != NULL);
#else
    if (p == NULL) {
        abort();
    }
#endif
    return p;
}

/* Substituted for malloc/free inside the production files. */
static void* h_malloc(size_t n)
{
    if (g_malloc_fail) {
        return NULL;
    }
    g_heap_live++;
    return exact(n);
}

static void h_free(void* p)
{
    if (p != NULL) {
        g_heap_live--;
        free(p); /* double/invalid free is caught by ASan / CBMC */
    }
}
#endif
