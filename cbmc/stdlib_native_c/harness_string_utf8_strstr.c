/*
 * Direct-source harness: stdlib/libs/std/core/native/string_utf8.c and string_strstr.c
 *
 * string_utf8.c is an encoder only (no decoder or validator exists there). Search functions are driven
 * the way core/native/string.c drives them (HashStr -> RabinKarp) and compared with naive oracles.
 * The uint32_t hash arithmetic wraps by design, so --unsigned-overflow-check is not used.
 *
 * Fences, each lifted by one define: FIND_SURROGATE, FIND_LASTINDEX_NULL, FIND_LASTINDEX_MISS,
 * FIND_EMPTY_NEEDLE_NULL, FIND_COUNTINDEX_OVERFLOW, FIND_HASHREV_OVERFLOW.
 */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "native_c_common.h"

#ifdef __CPROVER__
/* CBMC ships no memchr body. Reads stop at the first match, as C11 7.24.5.1 specifies. */
static void* m_memchr(const void* s, int c, size_t n)
{
    const uint8_t* p = s;
    for (size_t i = 0; i < n; i++) {
        if (p[i] == (uint8_t)c) {
            return (void*)(p + i);
        }
    }
    return NULL;
}
#define memchr m_memchr
#endif
#if defined(__GNUC__) && !defined(__clang__) && !defined(__CPROVER__)
#undef __ELF__ /* GCC emits the "std.core:..." alias labels unquoted and gas rejects them; Clang builds them */
#endif
#define malloc h_malloc
#include UTF8_SRC
#include STRSTR_SRC
#undef malloc

static void utf8_case(uint32_t c)
{
#ifndef FIND_SURROGATE
    VERIFY_ASSUME(!(c >= 0xD800 && c <= 0xDFFF)); /* a Cangjie Rune is a Unicode scalar value */
#endif
    if (c > 0x10FFFF) {
        VERIFY_ASSERT_MSG(CJ_CORE_FromCharToUtf8(c, NULL) == -1, "out of range: -1 and no write");
        return;
    }
    int64_t want = c < 0x80 ? 1 : c < 0x800 ? 2 : c < 0x10000 ? 3 : 4;
#ifdef NEGATIVE_CONTROL
    size_t cap = c < 0x80 ? 1 : c < 0x10000 ? 2 : 4; /* one byte short for 3-byte sequences */
#else
    size_t cap = (size_t)want;
#endif
    uint8_t* out = cap == 1 ? exact(1) : cap == 2 ? exact(2) : cap == 3 ? exact(3) : exact(4);
    VERIFY_ASSERT(CJ_CORE_FromCharToUtf8(c, out) == want);
    /* Independent decode following RFC 3629. */
    uint32_t v = out[0];
    v -= want == 1 ? 0 : want == 2 ? 0xC0 : want == 3 ? 0xE0 : 0xF0;
    VERIFY_ASSERT(v < (want == 1 ? 0x80u : want == 2 ? 0x20u : want == 3 ? 0x10u : 0x08u));
    for (int64_t i = 1; i < want; i++) {
        VERIFY_ASSERT(out[i] >= 0x80 && out[i] <= 0xBF);
        v = v * 64 + (out[i] - 0x80u);
    }
    VERIFY_ASSERT_MSG(v == c, "encoding round-trips");
    VERIFY_ASSERT_MSG(!(v >= 0xD800 && v <= 0xDFFF), "output is well-formed UTF-8 (no surrogates)");
    free(out);
}

static uint8_t* any_bytes(size_t n)
{
    uint8_t* p = exact(n);
#ifndef __CPROVER__ /* CBMC heap contents already are nondeterministic */
    unsigned span = 1 + choose(choose(2) ? 3 : 256);
    for (size_t i = 0; i < n; i++) {
        p[i] = (uint8_t)(255 - choose(span)); /* high bytes: exposes signed-char mistakes */
    }
#endif
    return p;
}

/* SAT cannot invert the 32-bit hash over free bytes, so multi-byte needles use a two-symbol alphabet. */
static void restrict_alphabet(const uint8_t* p, int64_t n)
{
#ifdef __CPROVER__
    for (int64_t i = 0; i < n; i++) {
        __CPROVER_assume(p[i] == 0x7F || p[i] == 0xFF);
    }
#else
    (void)p;
    (void)n;
#endif
}

static int match_at(const uint8_t* o, const uint8_t* s, int64_t m)
{
    for (int64_t k = 0; k < m; k++) {
        if (o[k] != s[k]) {
            return 0;
        }
    }
    return 1;
}

static void search_case(int64_t n, int64_t m, int reverse)
{
    uint8_t* o = any_bytes((size_t)n);
    uint8_t* s = any_bytes((size_t)m);
    if (m > 1) {
        restrict_alphabet(o, n);
        restrict_alphabet(s, m);
    }
    Strptr org = {o, n};
    Strptr sub = {s, m};
    uint32_t hash = 0;
    uint32_t pow = 0;
    int64_t want = -1;
    int64_t got;
    if (reverse) {
        CJ_CORE_HashStrRev(s, m, &hash, &pow);
        for (int64_t i = 0; i + m <= n; i++) {
            want = match_at(o + i, s, m) ? i : want;
        }
        got = CJ_CORE_RabinKarpR(&org, &sub, hash, pow);
    } else {
        CJ_CORE_HashStr(s, m, &hash, &pow);
        for (int64_t i = n - m; i >= 0; i--) {
            want = match_at(o + i, s, m) ? i : want;
        }
        got = CJ_CORE_RabinKarp(&org, &sub, hash, pow);
    }
    VERIFY_ASSERT_MSG(got == want, "search agrees with the naive oracle");
    free(o);
    free(s);
}

/* Whatever hash is supplied (so also on a collision), a hit is a real match: memcmp must confirm it. */
static void collision_case(int64_t n, int64_t m)
{
    uint8_t* o = any_bytes((size_t)n);
    uint8_t* s = any_bytes((size_t)m);
    Strptr org = {o, n};
    Strptr sub = {s, m};
    uint32_t hash = 0;
    uint32_t pow = 0;
    int64_t at = choose((unsigned)(n - m) + 1);
    CJ_CORE_HashStr(o + at, m, &hash, &pow); /* the hash of a haystack window, not of the needle */
    int64_t r = CJ_CORE_RabinKarp(&org, &sub, hash, pow);
    VERIFY_ASSERT_MSG(r == -1 || (r >= 0 && r + m <= n && match_at(o + r, s, m)), "hash hit is confirmed");
    CJ_CORE_HashStrRev(o + at, m, &hash, &pow);
    r = CJ_CORE_RabinKarpR(&org, &sub, hash, pow);
    VERIFY_ASSERT_MSG(r == -1 || (r >= 0 && r + m <= n && match_at(o + r, s, m)), "hash hit is confirmed");
    free(o);
    free(s);
}

static void byte_case(int64_t n)
{
    uint8_t* o = any_bytes((size_t)n);
    uint8_t pat = (uint8_t)(255 - choose(choose(2) ? 3 : 256));
    int64_t first = -1;
    int64_t last = -1;
    int64_t count = 0;
    for (int64_t i = 0; i < n; i++) {
        if (o[i] == pat) {
            first = first < 0 ? i : first;
            last = i;
            count++;
        }
    }
    VERIFY_ASSERT(CJ_CORE_IndexOfByte(o, n, pat) == first);
#if defined(__CPROVER__) && !defined(FIND_LASTINDEX_MISS)
    if (count == 0) { /* fence: a miss forms orgStr - 1, so give it a byte in front to point at */
        uint8_t* guarded = exact((size_t)n + 1);
        for (int64_t i = 0; i < n; i++) {
            guarded[i + 1] = o[i];
        }
        VERIFY_ASSERT(CJ_CORE_LastIndexOfByte(guarded + 1, n, pat) == -1);
        free(guarded);
    } else
#endif
    VERIFY_ASSERT(CJ_CORE_LastIndexOfByte(o, n, pat) == last);
    VERIFY_ASSERT(CJ_CORE_CountOfByte(o, n, pat) == count);
    g_malloc_fail = (int)choose(2);
    int64_t* r = CJ_CORE_CountAndIndexOfByte(o, n, pat); /* exactly n + 1 slots */
    VERIFY_ASSERT((r == NULL) == g_malloc_fail);
    if (r != NULL) {
        VERIFY_ASSERT(r[0] == count);
        int64_t k = 0;
        for (int64_t i = 0; i < n; i++) {
            if (o[i] == pat) {
                k++;
                VERIFY_ASSERT_MSG(r[k] == i, "every index is reported in order");
            }
        }
        h_free(r);
    }
    VERIFY_ASSERT(g_heap_live == 0);
    g_malloc_fail = 0;
    free(o);
}

/* Any negative size, and needle longer than haystack, must be rejected before a dereference. */
static void reject_case(void)
{
#ifdef __CPROVER__
    int64_t n = nondet_i64();
    int64_t m = nondet_i64();
#else
    int64_t n = (int64_t)(((uint64_t)choose(1u << 31) << 33) ^ choose(1u << 31));
    int64_t m = (int64_t)(((uint64_t)choose(1u << 31) << 33) ^ choose(1u << 31));
#endif
    Strptr org = {NULL, n};
    Strptr sub = {NULL, m};
    if (m < 0 || n < 0 || n < m) {
        VERIFY_ASSERT(CJ_CORE_RabinKarp(&org, &sub, 0, 0) == -1);
        VERIFY_ASSERT(CJ_CORE_RabinKarpR(&org, &sub, 0, 0) == -1);
    }
    if (n < 0) {
        VERIFY_ASSERT(CJ_CORE_IndexOfByte(NULL, n, 0) == -1 && CJ_CORE_LastIndexOfByte(NULL, n, 0) == -1);
        VERIFY_ASSERT(CJ_CORE_CountOfByte(NULL, n, 0) == 0 && CJ_CORE_CountAndIndexOfByte(NULL, n, 0) == NULL);
    }
    VERIFY_ASSERT(CJ_CORE_IndexOfByte(NULL, 0, 0) == -1 && CJ_CORE_CountOfByte(NULL, 0, 0) == 0);
}

/* Non-positive sizes read nothing. INT64_MIN is excluded for HashStrRev: see FIND_HASHREV_OVERFLOW. */
static void hash_case(void)
{
    static const int64_t sizes[] = {0, -1, INT64_MIN + 1, INT64_MIN};
    for (int i = 0; i < 4; i++) {
        uint32_t h = 1;
        uint32_t p = 0;
        CJ_CORE_HashStr(NULL, sizes[i], &h, &p);
        VERIFY_ASSERT(h == 0 && p % 2 == 1);
        if (sizes[i] != INT64_MIN) {
            h = 1;
            CJ_CORE_HashStrRev(NULL, sizes[i], &h, &p);
            VERIFY_ASSERT(h == 0 && p % 2 == 1);
        }
    }
}

/* Counterexample probes, compiled only when the matching fence is lifted. */
static void find_probes(void)
{
#ifdef FIND_LASTINDEX_NULL
    VERIFY_ASSERT(CJ_CORE_LastIndexOfByte(NULL, 0, 0) == -1);
#endif
#ifdef FIND_LASTINDEX_MISS
    uint8_t one[1] = {1};
    VERIFY_ASSERT(CJ_CORE_LastIndexOfByte(one, 1, 2) == -1);
#endif
#ifdef FIND_EMPTY_NEEDLE_NULL
    uint8_t hay[1] = {1};
    Strptr org = {hay, 1};
    Strptr sub = {NULL, 0};
    VERIFY_ASSERT(CJ_CORE_RabinKarpR(&org, &sub, 0, 1) == 1);
#endif
#ifdef FIND_COUNTINDEX_OVERFLOW
    VERIFY_ASSERT(CJ_CORE_CountAndIndexOfByte(NULL, INT64_MAX, 0) == NULL);
#endif
#ifdef FIND_HASHREV_OVERFLOW
    uint32_t h, p;
    CJ_CORE_HashStrRev(NULL, INT64_MIN, &h, &p);
#endif
}

int main(void)
{
#ifdef __CPROVER__
    switch (CBMC_CASE) {
        case 0: utf8_case(nondet_uint()); break;
        case 1: search_case(CBMC_SHAPE / 8, CBMC_SHAPE % 8, 0); break; /* shape = n * 8 + m */
        case 2: search_case(CBMC_SHAPE / 8, CBMC_SHAPE % 8, 1); break;
        case 3: byte_case(CBMC_SHAPE); break;
        case 4: reject_case(); break;
        case 5: hash_case(); break;
        case 6: collision_case(CBMC_SHAPE / 8, CBMC_SHAPE % 8); break;
        default: find_probes(); break;
    }
#else
    find_probes();
    hash_case();
    for (uint32_t c = 0; c <= 0x110400; c++) { /* exhaustive over the codespace */
        utf8_case(c);
    }
    utf8_case(UINT32_MAX);
    enum { ROUNDS = 60000 };
    for (int i = 1; i <= ROUNDS; i++) {
        reseed(i);
        int64_t n = choose(40);
        search_case(n, choose((unsigned)n + 3), i & 1);
        byte_case(i % 64 == 0 ? 1000 + choose(4000) : choose(40)); /* >= 1024 takes the memchr path */
        reject_case();
        int64_t m = 1 + choose(4);
        collision_case(m + choose(12), m);
    }
    printf("harness_string_utf8_strstr: PASS (codespace + %d rounds)\n", ROUNDS);
#endif
    return 0;
}
