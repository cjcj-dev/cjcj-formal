#ifndef EXT_FFI_COMMON_H
#define EXT_FFI_COMMON_H
/* The same scenario body runs under CBMC (nondeterministic) and natively (seeded fuzz + fixed boundary cases). */
#include "cbmc_common.h"
#include <string.h>

#ifdef __CPROVER__
/* Arbitrary value in [0, n). */
static unsigned pick(unsigned n)
{
    unsigned v = nondet_uint();
    __CPROVER_assume(v < n);
    return v;
}
#else
static uint64_t g_rng = 0x9E3779B97F4A7C15ULL;
static unsigned pick(unsigned n)
{
    g_rng ^= g_rng << 13;
    g_rng ^= g_rng >> 7;
    g_rng ^= g_rng << 17;
    return (unsigned)((g_rng >> 11) % n);
}
#endif

/* Exact-size heap block, so a one-byte overrun is visible to ASan and CBMC. Contents are arbitrary. */
static unsigned char* xbuf(size_t n)
{
    unsigned char* p = malloc(n);
#ifdef __CPROVER__
    __CPROVER_assume(p != NULL); /* contents of a fresh block are already nondeterministic */
#else
    if (p == NULL) {
        abort();
    }
    for (size_t i = 0; i < n; i++) {
        p[i] = (unsigned char)(pick(4) != 0 ? pick(4) : pick(256)); /* bias to small length prefixes */
    }
#endif
    return p;
}
#endif
