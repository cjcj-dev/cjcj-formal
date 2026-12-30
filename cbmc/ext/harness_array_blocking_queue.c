/*
 * Direct-source harness:
 *   stdlib/libs/std/collection/concurrent/native/array_blocking_queue_ffi.c
 *
 *   1. Init rejects capacity <= 0 and returns a zeroed block otherwise (or NULL).
 *   2. Any Load/Store/Cas sequence at in-range indices matches a shadow array:
 *      a failed CAS changes nothing, a successful one changes only its slot.
 *   3. (native) N threads racing CAS(0 -> id) give each slot exactly one winner.
 *
 * NEGATIVE_CONTROL: off-by-one index. Store at index == capacity.
 */
#include "cbmc_common.h"
#include EXT_ARRAY_BLOCKING_QUEUE_C

#if !defined(__CPROVER__)
#include <pthread.h>
/* Let calloc(INT64_MAX) return NULL as in production instead of aborting. */
extern const char* __asan_default_options(void);
const char* __asan_default_options(void)
{
    return "allocator_may_return_null=1";
}
#endif

static void step(uint8_t* p, uint8_t* shadow, int64_t cap, unsigned op, int64_t idx, uint8_t a, uint8_t b)
{
    if (op == 0) {
        CjStdSyncStateStore(p, idx, a);
        shadow[idx] = a;
    } else if (op == 1) {
        bool ok = CjStdSyncStateCas(p, idx, a, b);
        VERIFY_ASSERT_MSG(ok == (shadow[idx] == a), "CAS succeeds iff expected matches");
        if (ok) {
            shadow[idx] = b;
        }
    }
    for (int64_t i = 0; i < cap; i++) {
        VERIFY_ASSERT_MSG(CjStdSyncStateLoad(p, i) == shadow[i], "slots match the shadow array");
    }
}

#ifdef NEGATIVE_CONTROL
int main(void)
{
    int64_t cap = 8;
    uint8_t* p = CjStdSyncStateInit(cap);
    if (p == NULL) {
        return 0;
    }
    CjStdSyncStateStore(p, cap, 1);
    free(p);
    return 0;
}
#elif defined(__CPROVER__)
#define MAX_CAP 4
int main(void)
{
    int64_t bad = nondet_i64();
    __CPROVER_assume(bad <= 0);
    VERIFY_ASSERT(CjStdSyncStateInit(bad) == NULL);

    int64_t cap = nondet_i64();
    __CPROVER_assume(cap >= 1 && cap <= MAX_CAP);
    uint8_t* p = CjStdSyncStateInit(cap);
    if (p == NULL) {
        return 0;
    }
    uint8_t shadow[MAX_CAP] = {0};
    step(p, shadow, cap, 2, 0, 0, 0);
    for (int n = 0; n < 3; n++) {
        int64_t idx = nondet_i64();
        __CPROVER_assume(idx >= 0 && idx < cap);
        step(p, shadow, cap, nondet_uint(), idx, nondet_uchar(), nondet_uchar());
    }
    free(p);
    return 0;
}
#else
enum { THREADS = 4, SLOTS = 20000 };
static uint8_t* g_state;
static long g_wins[THREADS + 1];

static void* racer(void* arg)
{
    int id = (int)(intptr_t)arg;
    long wins = 0;
    for (int64_t i = 0; i < SLOTS; i++) {
        if (CjStdSyncStateCas(g_state, i, 0, (uint8_t)id)) {
            wins++;
        }
    }
    g_wins[id] = wins;
    return NULL;
}

int main(void)
{
    VERIFY_ASSERT(CjStdSyncStateInit(0) == NULL);
    VERIFY_ASSERT(CjStdSyncStateInit(-1) == NULL);
    VERIFY_ASSERT(CjStdSyncStateInit(INT64_MIN) == NULL);
    volatile int64_t huge = INT64_MAX;
    /* volatile: clang otherwise deletes the unused calloc and assumes it succeeded. */
    uint8_t* volatile too_big = CjStdSyncStateInit(huge);
    VERIFY_ASSERT(too_big == NULL);

    uint8_t shadow[4097];
    for (int64_t cap = 1; cap <= 4097; cap = cap * 2 + (cap == 2 ? 1 : 0)) {
        uint8_t* p = CjStdSyncStateInit(cap);
        VERIFY_ASSERT(p != NULL);
        for (int64_t i = 0; i < cap; i++) {
            shadow[i] = 0;
        }
        step(p, shadow, cap, 2, 0, 0, 0);
        step(p, shadow, cap, 0, 0, 0xFF, 0);
        step(p, shadow, cap, 0, cap - 1, 1, 0);
        step(p, shadow, cap, 1, cap - 1, 1, 2);
        step(p, shadow, cap, 1, cap - 1, 1, 3);
        free(p);
    }
    uint8_t* p = CjStdSyncStateInit(1);
    VERIFY_ASSERT(p != NULL);
    for (unsigned cur = 0; cur < 256; cur++) {
        for (unsigned exp = 0; exp < 256; exp++) {
            shadow[0] = (uint8_t)cur;
            CjStdSyncStateStore(p, 0, (uint8_t)cur);
            step(p, shadow, 1, 1, 0, (uint8_t)exp, (uint8_t)(cur ^ 0xA5));
        }
    }
    free(p);

    g_state = CjStdSyncStateInit(SLOTS);
    VERIFY_ASSERT(g_state != NULL);
    pthread_t th[THREADS];
    for (int i = 0; i < THREADS; i++) {
        VERIFY_ASSERT(pthread_create(&th[i], NULL, racer, (void*)(intptr_t)(i + 1)) == 0);
    }
    long total = 0;
    for (int i = 0; i < THREADS; i++) {
        VERIFY_ASSERT(pthread_join(th[i], NULL) == 0);
        total += g_wins[i + 1];
    }
    VERIFY_ASSERT_MSG(total == SLOTS, "exactly one CAS winner per slot");
    long owned[THREADS + 1] = {0};
    for (int64_t i = 0; i < SLOTS; i++) {
        uint8_t id = CjStdSyncStateLoad(g_state, i);
        VERIFY_ASSERT(id >= 1 && id <= THREADS);
        owned[id]++;
    }
    for (int i = 1; i <= THREADS; i++) {
        VERIFY_ASSERT(owned[i] == g_wins[i]);
    }
    free(g_state);
    printf("array_blocking_queue: %d slots, %d racing threads\n", SLOTS, THREADS);
    return 0;
}
#endif
