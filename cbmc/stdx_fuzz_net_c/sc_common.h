#ifndef STDX_FUZZ_NET_COMMON_H
#define STDX_FUZZ_NET_COMMON_H
/* The same checks run under CBMC (nondeterministic inputs) and natively (fixed boundaries plus seeded fuzz). */
#include "cbmc_common.h"
#include <limits.h>
#include <string.h>

#ifndef SC_CASE
#define SC_CASE 0 /* which scenario CBMC proves; native builds run all of them */
#endif
#ifndef SC_LEN
#define SC_LEN 3 /* scenario size */
#endif

#ifdef __CPROVER__
/* Arbitrary value in [0, n). */
__attribute__((unused)) static unsigned pick(unsigned n)
{
    unsigned v = nondet_uint();
    __CPROVER_assume(v < n);
    return v;
}
#define SC_READABLE(p, n) VERIFY_ASSERT_MSG(__CPROVER_r_ok((p), (n)), "callee may read the range")
#define SC_WRITABLE(p, n) VERIFY_ASSERT_MSG(__CPROVER_w_ok((p), (n)), "callee may write the range")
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
__attribute__((unused)) static void sc_touch_read(const void* p, size_t n)
{
    volatile unsigned char sink = 0;
    for (size_t i = 0; i < n; i++) {
        sink ^= ((const volatile unsigned char*)p)[i];
    }
    (void)sink;
}
#define SC_READABLE(p, n) sc_touch_read((p), (n))
#define SC_WRITABLE(p, n) memset((p), 0x5a, (n))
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

/* Failure injection: under CBMC any call may fail; natively bit i of g_failMask fails call i. */
#ifdef __CPROVER__
__attribute__((unused)) static bool sc_fail(void)
{
    return nondet_bool();
}
#else
__attribute__((unused)) static uint64_t g_failMask;
static unsigned g_failPoint;
__attribute__((unused)) static bool sc_fail(void)
{
    return ((g_failMask >> (g_failPoint++ & 63)) & 1) != 0;
}
#endif
#endif
