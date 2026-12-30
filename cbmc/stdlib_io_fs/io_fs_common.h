/* Shared helpers: nondeterministic choice + exact-size, leak-counted heap. */
#ifndef IO_FS_COMMON_H
#define IO_FS_COMMON_H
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
#endif

/* The runner proves one scenario per CBMC process (-DCBMC_CASE=k); natively all are mixed. */
static unsigned pick_case(unsigned n)
{
#ifdef CBMC_CASE
    (void)n;
    return CBMC_CASE;
#else
    return choose(n);
#endif
}

/* CBMC_SHAPE fixes the concrete layout of a scenario (lengths, accessor) for one proof. */
#ifndef CBMC_SHAPE
#define CBMC_SHAPE 0
#endif
#ifdef __CPROVER__
static size_t g_size_hint; /* expected size of the next allocations: asserted, then constant */
#endif

static int g_heap_live;

/* Never fails. Under CBMC each size is a constant-size object, so bounds stay exact. */
static void* raw_alloc(size_t n)
{
    void* p = NULL;
#ifdef __CPROVER__
    if (g_size_hint != 0) {
        VERIFY_ASSERT_MSG(n == g_size_hint, "allocation has the expected exact size");
        n = g_size_hint;
    }
    switch (n) {
        case 1: p = malloc(1); break;
        case 2: p = malloc(2); break;
        case 3: p = malloc(3); break;
        case 4: p = malloc(4); break;
        case 5: p = malloc(5); break;
        case 6: p = malloc(6); break;
        case 8: p = malloc(8); break;
        case 16: p = malloc(16); break;
        case 32: p = malloc(32); break;
        case 1024: p = malloc(1024); break;
        default: VERIFY_ASSERT_MSG(0, "unmodelled allocation size"); break;
    }
    __CPROVER_assume(p != NULL);
#else
    p = malloc(n);
    if (p == NULL) {
        abort();
    }
#endif
    return p;
}

static void h_free(void* p)
{
    if (p != NULL) {
        g_heap_live--;
        free(p); /* double free is caught by ASan / CBMC */
    }
}
#endif
