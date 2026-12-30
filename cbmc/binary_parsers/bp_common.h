/*
 * Shared model for the binary_parsers harnesses.
 *
 * `m.base + X` in the Cangjie source is represented by the offset X (mod 2^64), so a read is legal
 * exactly when [X, X + n) lies inside [0, g_size).
 *
 * Build modes
 *   default             HEAD logic, plus the guards marked "GUARD (proposed)" where HEAD is unsafe
 *   -DNEGATIVE_CONTROL  verbatim HEAD logic at those places (or a mutation marked SYNTHETIC)
 *   -DVACUITY           CBMC only: BP_REACH() points must all be reachable
 *
 * CBMC: the file size is symbolic up to 2^40. Header bytes come from a small symbolic array and all
 * other bytes are nondeterministic (an over-approximation of any file). Each parser loop is checked
 * by induction: BP_HAVOC picks an arbitrary state satisfying the invariant, the body runs once, the
 * invariant is asserted, and BP_CUT ends the path.
 */
#ifndef BP_COMMON_H
#define BP_COMMON_H
#include <string.h>
#include "../harnesses/cbmc_common.h"

static uint64_t g_size;

/* Address arithmetic that HEAD does under @OverflowWrapping: wrapping is intended, not reported. */
#ifdef __CPROVER__
#pragma CPROVER check push
#pragma CPROVER check disable "unsigned-overflow"
#endif
static inline uint64_t wadd(uint64_t a, uint64_t b) { return a + b; }
static inline uint64_t wsub(uint64_t a, uint64_t b) { return a - b; }
static inline uint32_t wmul32(uint32_t a, uint32_t b) { return a * b; }
static inline uint32_t wadd32(uint32_t a, uint32_t b) { return a + b; }
#ifdef __CPROVER__
#pragma CPROVER check pop
#endif
static inline bool bp_in(uint64_t off, uint64_t len) { return off <= g_size && len <= g_size - off; }

#ifdef __CPROVER__
#define BP_HDRN 64
struct bp_hdr { uint8_t b[BP_HDRN]; };
extern struct bp_hdr nondet_bp_hdr(void);
static struct bp_hdr g_h;
#define g_hdr g_h.b
static uint64_t bp_ld(uint64_t off, unsigned n)
{
    (void)off;
    uint64_t v = nondet_u64();
    return n == 8 ? v : n == 4 ? (v & 0xFFFFFFFFu) : n == 2 ? (v & 0xFFFFu) : (v & 0xFFu);
}
static uint64_t bp_ldh(uint64_t o, unsigned n)
{
    uint64_t v = g_hdr[o];
    if (n >= 2) v |= (uint64_t)g_hdr[o + 1] << 8;
    if (n >= 4) v |= ((uint64_t)g_hdr[o + 2] << 16) | ((uint64_t)g_hdr[o + 3] << 24);
    if (n >= 8) v |= ((uint64_t)g_hdr[o + 4] << 32) | ((uint64_t)g_hdr[o + 5] << 40) |
                     ((uint64_t)g_hdr[o + 6] << 48) | ((uint64_t)g_hdr[o + 7] << 56);
    return v;
}
static void bp_havoc_image(uint64_t min)
{
    g_h = nondet_bp_hdr();
    g_size = nondet_u64();
    __CPROVER_assume(g_size >= min && g_size <= (1ULL << 40));
}
#define BP_HAVOC(v, inv) do { (v) = nondet_u64(); __CPROVER_assume(inv); } while (0)
#define BP_CUT() __CPROVER_assume(0)
/* Bounds one factor of a product to 2^k-1 so the multiplier stays cheap; other values are fuzzed. */
#define BP_SMALL(v, mask) do { __CPROVER_assume((v) <= (mask)); (v) &= (mask); } while (0)
/* Lets one build check a single parser function; unset means all of them. */
#ifdef ONLY
#define BP_PICK(w) __CPROVER_assume((w) == ONLY)
#else
#define BP_PICK(w) ((void)0)
#endif
#ifdef VACUITY
#define BP_REACH(tag) __CPROVER_assert(0, "REACH " tag)
#else
#define BP_REACH(tag) ((void)0)
#endif
#define BP_READ_ASSERT(c, tag) __CPROVER_assert((c), tag)
#else
static uint8_t *g_img; /* exact-size heap block, so ASan traps any overrun */
static uint64_t bp_ld(uint64_t off, unsigned n)
{
    const uint8_t *p = (const uint8_t *)((uintptr_t)g_img + (uintptr_t)off);
    uint64_t v = 0;
    /* volatile: the compiler must keep a read whose value is unused, or ASan would never see it */
    for (unsigned i = 0; i < n; i++) v |= (uint64_t)*(const volatile uint8_t *)(p + i) << (8 * i);
    return v;
}
#define bp_ldh bp_ld
#define BP_HAVOC(v, inv) ((void)0)
#define BP_CUT() ((void)0)
#define BP_SMALL(v, mask) ((void)0)
#define BP_REACH(tag) ((void)0)
#ifdef NEGATIVE_CONTROL
#define BP_READ_ASSERT(c, tag) ((void)0) /* let ASan see the real bad read */
#else
#define BP_READ_ASSERT(c, tag) VERIFY_ASSERT_MSG(c, tag)
#endif
static uint64_t g_rng = 0x9E3779B97F4A7C15ULL;
static __attribute__((no_sanitize("undefined"))) uint64_t rnd(void)
{
    g_rng ^= g_rng << 13; g_rng ^= g_rng >> 7; g_rng ^= g_rng << 17;
    return g_rng;
}
static void put(uint8_t *b, uint64_t cap, uint64_t off, uint64_t v, unsigned n)
{
    for (unsigned i = 0; i < n; i++) if (off + i < cap) b[off + i] = (uint8_t)(v >> (8 * i));
}
/* Values that sit on overflow and bounds edges. */
static uint64_t edge(uint64_t size)
{
    switch (rnd() % 12) {
        case 0: return 0;
        case 1: return size;
        case 2: return size - 1;
        case 3: return 0 - (uint64_t)(rnd() % 256);
        case 4: return 0 - size;
        case 5: return 1ULL << 63;
        case 6: return 0xFFFFFFFFu;
        case 7: return size - rnd() % (size + 1);
        case 8: return rnd();
        default: return rnd() % 256;
    }
}
static void img_new(const uint8_t *src, uint64_t n)
{
    free(g_img);
    g_img = malloc(n ? n : 1);
    if (!g_img) abort();
    memcpy(g_img, src, n);
    g_size = n;
}
#endif

/* Checked reads. RDH: constant offset inside the fixed header. RD: anywhere. */
#define RD(o, n, tag)  __extension__({ uint64_t o_ = (o); BP_READ_ASSERT(bp_in(o_, (n)), tag); bp_ld(o_, (n)); })
#define RDH(o, n, tag) __extension__({ BP_READ_ASSERT(bp_in((o), (n)), tag); bp_ldh((o), (n)); })
#endif
