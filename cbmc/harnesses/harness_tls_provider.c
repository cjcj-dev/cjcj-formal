/*
 * CBMC / ASan+UBSan Direct-Source Verification Harness:
 *   Targets:
 *     - stdx/src/stdx/net/tls/native/provider.c (KeylessProviderNewctx,
 *       KeylessProviderFreectx, KeylessLookupSignCb, KeylessLookupDecryptCb,
 *       DYN_CJ_TLS_RegisterKeylessSignCallback, DYN_CJ_TLS_RegisterKeylessDecryptCallback)
 *     - stdx/src/stdx/net/tls/native/provider_helper.c (CertIssuerSerialSha256Hex,
 *       GetCertSha256Hex, CJ_TLS_GetCertId)
 *
 * Proves:
 *   1. PROVIDER_CTX is atomically cleared to NULL BEFORE pthread_rwlock_destroy
 *      and BEFORE DYN_OPENSSL_secure_free(ctx), so any concurrent lookup during
 *      teardown observes NULL and never accesses a destroyed rwlock.
 *   2. GetCertSha256Hex / CJ_TLS_GetCertId allocates its returned hex string
 *      from the standard libc heap (calloc), matching caller free(), with zero
 *      allocator-domain mismatch and zero memory leaks across all failure paths.
 *
 * Negative control (-DNEGATIVE_CONTROL):
 *   1. Exercises pre-99d05272 KeylessProviderFreectx (destroys callbackLock
 *      before clearing PROVIDER_CTX) -> caught inside mock_rwlock_destroy.
 *   2. Exercises pre-99d05272 GetCertSha256Hex (allocates return string via
 *      DYN_OPENSSL_secure_malloc, freed by caller with free()) -> caught by
 *      allocator-domain check.
 */

#include "cbmc_common.h"
#include <pthread.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

#include "opensslSymbols.h"

#ifdef __CPROVER__
#define __thread
#endif

/* --- 3-domain allocator tracker (detects allocator mismatch, double-free, leaks) --- */

typedef enum AllocDomain {
    ALLOC_STD_LIBC = 1,
    ALLOC_OPENSSL_HEAP = 2,
    ALLOC_OPENSSL_SECURE = 3
} AllocDomain;

enum { MAX_PROV_ALLOCS = 16 };

typedef struct ProvAlloc {
    void* ptr;
    AllocDomain domain;
    bool live;
} ProvAlloc;

static ProvAlloc g_pallocs[MAX_PROV_ALLOCS];
static int g_palloc_cnt = 0;
static int g_palloc_live = 0;

static void reset_pallocs(void)
{
    for (int i = 0; i < MAX_PROV_ALLOCS; i++) {
        g_pallocs[i].ptr = NULL;
        g_pallocs[i].domain = ALLOC_STD_LIBC;
        g_pallocs[i].live = false;
    }
    g_palloc_cnt = 0;
    g_palloc_live = 0;
}

static void* track_alloc(size_t size, AllocDomain domain, bool zero)
{
    void* p = zero ? calloc(1, size == 0 ? 1 : size) : malloc(size == 0 ? 1 : size);
#ifdef __CPROVER__
    __CPROVER_assume(p != NULL);
#else
    if (p == NULL) {
        return NULL;
    }
#endif
    VERIFY_ASSERT_MSG(g_palloc_cnt < MAX_PROV_ALLOCS, "provider alloc tracker full");
    g_pallocs[g_palloc_cnt].ptr = p;
    g_pallocs[g_palloc_cnt].domain = domain;
    g_pallocs[g_palloc_cnt].live = true;
    g_palloc_cnt++;
    g_palloc_live++;
    return p;
}

static void track_free_libc(void* p)
{
    if (p == NULL) {
        return;
    }
    for (int i = 0; i < g_palloc_cnt; i++) {
        if (g_pallocs[i].ptr == p) {
            VERIFY_ASSERT_MSG(g_pallocs[i].live, "double-free via libc free()");
            VERIFY_ASSERT_MSG(g_pallocs[i].domain == ALLOC_STD_LIBC,
                              "allocator mismatch: libc free() called on OpenSSL secure/heap buffer");
            g_pallocs[i].live = false;
            g_palloc_live--;
            free(p);
            return;
        }
    }
    VERIFY_ASSERT_MSG(0, "libc free() on untracked pointer");
}

static void track_free_openssl_secure(void* p)
{
    if (p == NULL) {
        return;
    }
    for (int i = 0; i < g_palloc_cnt; i++) {
        if (g_pallocs[i].ptr == p) {
            VERIFY_ASSERT_MSG(g_pallocs[i].live, "double-free via DYN_OPENSSL_secure_free()");
            VERIFY_ASSERT_MSG(g_pallocs[i].domain == ALLOC_OPENSSL_HEAP ||
                              g_pallocs[i].domain == ALLOC_OPENSSL_SECURE,
                              "allocator mismatch: DYN_OPENSSL_secure_free() on libc buffer");
            g_pallocs[i].live = false;
            g_palloc_live--;
            free(p);
            return;
        }
    }
    VERIFY_ASSERT_MSG(0, "DYN_OPENSSL_secure_free() on untracked pointer");
}

static void* tracked_calloc_prov(size_t n, size_t s)
{
    return track_alloc(n * s, ALLOC_STD_LIBC, true);
}

static void* tracked_malloc_prov(size_t s)
{
    return track_alloc(s, ALLOC_STD_LIBC, false);
}

static char* tracked_strdup_prov(const char* s)
{
    if (s == NULL) {
        return NULL;
    }
    size_t len = strlen(s) + 1;
    char* dup = (char*)track_alloc(len, ALLOC_STD_LIBC, false);
    if (dup != NULL) {
        memcpy(dup, s, len);
    }
    return dup;
}

/* --- Mock rwlock to verify teardown ordering and zero use-after-destroy --- */

typedef enum LockState {
    LOCK_UNINIT = 0,
    LOCK_ALIVE = 1,
    LOCK_DESTROYED = 2
} LockState;

typedef struct mock_rwlock_s {
    LockState state;
    int readers;
    int writers;
} mock_rwlock_t;

static bool g_fail_rwlock_init = false;
static bool g_teardown_check_enabled = false;
static bool g_destroy_observed = false;

/* Forward-declared hook invoked inside mock_rwlock_destroy */
static void assert_provider_ctx_cleared_before_destroy(void);

static int mock_rwlock_init(mock_rwlock_t* l, const void* attr)
{
    (void)attr;
    if (g_fail_rwlock_init) {
        return -1;
    }
    l->state = LOCK_ALIVE;
    l->readers = 0;
    l->writers = 0;
    return 0;
}

static int mock_rwlock_destroy(mock_rwlock_t* l)
{
    VERIFY_ASSERT_MSG(l->state == LOCK_ALIVE, "pthread_rwlock_destroy on non-alive lock");
    VERIFY_ASSERT_MSG(l->readers == 0 && l->writers == 0, "destroying held rwlock");
    if (g_teardown_check_enabled) {
        assert_provider_ctx_cleared_before_destroy();
    }
    l->state = LOCK_DESTROYED;
    g_destroy_observed = true;
    return 0;
}

static int mock_rwlock_rdlock(mock_rwlock_t* l)
{
    VERIFY_ASSERT_MSG(l->state == LOCK_ALIVE, "rdlock on destroyed/uninit rwlock (teardown race!)");
    VERIFY_ASSERT_MSG(l->writers == 0, "rdlock while write-locked");
    l->readers++;
    return 0;
}

static int mock_rwlock_wrlock(mock_rwlock_t* l)
{
    VERIFY_ASSERT_MSG(l->state == LOCK_ALIVE, "wrlock on destroyed/uninit rwlock (teardown race!)");
    VERIFY_ASSERT_MSG(l->readers == 0 && l->writers == 0, "wrlock while locked");
    l->writers++;
    return 0;
}

static int mock_rwlock_unlock(mock_rwlock_t* l)
{
    VERIFY_ASSERT_MSG(l->state == LOCK_ALIVE, "unlock on destroyed/uninit rwlock");
    if (l->writers > 0) {
        l->writers--;
    } else {
        VERIFY_ASSERT(l->readers > 0);
        l->readers--;
    }
    return 0;
}

/* Redirect pthread_rwlock_* and libc allocators inside real provider.c + provider_helper.c */
#define pthread_rwlock_t mock_rwlock_t
#define pthread_rwlock_init mock_rwlock_init
#define pthread_rwlock_destroy mock_rwlock_destroy
#define pthread_rwlock_rdlock mock_rwlock_rdlock
#define pthread_rwlock_wrlock mock_rwlock_wrlock
#define pthread_rwlock_unlock mock_rwlock_unlock
#define calloc tracked_calloc_prov
#define malloc tracked_malloc_prov
#define free track_free_libc
#define strdup tracked_strdup_prov

/* Provide dummy algorithm arrays referenced by provider.c */
const OSSL_ALGORITHM keylessKeymgmtAlgorithms[] = {{NULL, NULL, NULL, NULL}};
const OSSL_ALGORITHM keylessSignatureAlgorithms[] = {{NULL, NULL, NULL, NULL}};
const OSSL_ALGORITHM keylessAsymcipherAlgorithms[] = {{NULL, NULL, NULL, NULL}};

/* Include the REAL production provider.c and provider_helper.c directly! */
#ifdef STDX_PROVIDER_C
#include STDX_PROVIDER_C
#else
#include "provider.c"
#endif

#ifdef STDX_PROVIDER_HELPER_C
#include STDX_PROVIDER_HELPER_C
#else
#include "provider_helper.c"
#endif

#undef strdup
#undef free
#undef malloc
#undef calloc
#undef pthread_rwlock_unlock
#undef pthread_rwlock_wrlock
#undef pthread_rwlock_rdlock
#undef pthread_rwlock_destroy
#undef pthread_rwlock_init
#undef pthread_rwlock_t

/* --- Teardown invariant check (has direct access to static PROVIDER_CTX!) --- */

static void assert_provider_ctx_cleared_before_destroy(void)
{
    VERIFY_ASSERT_MSG(atomic_load(&PROVIDER_CTX) == NULL,
                      "PROVIDER_CTX must be atomically cleared to NULL BEFORE pthread_rwlock_destroy");
    /* Simulate concurrent readers probing right as callbackLock is destroyed: */
    VERIFY_ASSERT_MSG(KeylessLookupSignCb("cert-1") == NULL,
                      "concurrent KeylessLookupSignCb must observe NULL during teardown");
    VERIFY_ASSERT_MSG(KeylessLookupDecryptCb("cert-1") == NULL,
                      "concurrent KeylessLookupDecryptCb must observe NULL during teardown");
}

/* --- Mock OpenSSL / TLS helper symbols --- */

struct x509_st { int id; };
struct X509_name_st { int id; };
struct asn1_string_st { int id; };

typedef struct CertMockCfg {
    int d2i_ok;
    int issuer_ok;
    int serial_ok;
    int i2d_issuer_ok;
    int i2d_serial_ok;
    int sha_init_ok;
    int sha_upd1_ok;
    int sha_upd2_ok;
    int sha_final_ok;
} CertMockCfg;

static CertMockCfg g_cert_cfg;
static int g_sha_upd_step = 0;
static struct x509_st g_mock_x509 = {1};
static struct X509_name_st g_mock_issuer = {2};
static struct asn1_string_st g_mock_serial = {3};
static bool g_x509_live = false;
static bool g_fail_zalloc = false;

void HandleError(ExceptionData* exception, const char* fallback, DynMsg* dynMsg)
{
    (void)exception; (void)fallback; (void)dynMsg;
}

void* DYN_OPENSSL_zalloc(size_t num, DynMsg* dynMsg)
{
    (void)dynMsg;
    if (g_fail_zalloc) {
        return NULL;
    }
    return track_alloc(num, ALLOC_OPENSSL_HEAP, true);
}

void* DYN_OPENSSL_secure_malloc(size_t num, DynMsg* dynMsg)
{
    (void)dynMsg;
    return track_alloc(num, ALLOC_OPENSSL_SECURE, false);
}

void DYN_OPENSSL_secure_free(void* ptr, DynMsg* dynMsg)
{
    (void)dynMsg;
    if (ptr != NULL && g_teardown_check_enabled) {
        KeylessProviderCtx* cur = atomic_load(&PROVIDER_CTX);
        VERIFY_ASSERT_MSG(cur != ptr, "PROVIDER_CTX still points to ctx being freed");
    }
    track_free_openssl_secure(ptr);
}

int DYN_OSSL_PROVIDER_add_builtin(
    OSSL_LIB_CTX* libctx, const char* name, OSSL_provider_init_fn* init_fn, DynMsg* dynMsg)
{
    (void)libctx; (void)name; (void)init_fn; (void)dynMsg;
    return 1;
}

OSSL_PROVIDER* DYN_OSSL_PROVIDER_load(OSSL_LIB_CTX* libctx, const char* name, DynMsg* dynMsg)
{
    (void)libctx; (void)name; (void)dynMsg;
    return NULL;
}

X509* DYN_d2i_X509(X509** a, const unsigned char** in, long len, DynMsg* dynMsg)
{
    (void)a; (void)in; (void)len; (void)dynMsg;
    if (!g_cert_cfg.d2i_ok) {
        return NULL;
    }
    g_x509_live = true;
    return &g_mock_x509;
}

void DYN_X509_free(void* a, DynMsg* dynMsg)
{
    (void)dynMsg;
    if (a == NULL) {
        return;
    }
    VERIFY_ASSERT_MSG(g_x509_live, "double X509_free");
    g_x509_live = false;
}

X509_NAME* DYN_X509_get_issuer_name(X509* a, DynMsg* dynMsg)
{
    (void)a; (void)dynMsg;
    return g_cert_cfg.issuer_ok ? &g_mock_issuer : NULL;
}

ASN1_INTEGER* DYN_X509_get0_serialNumber(X509* a, DynMsg* dynMsg)
{
    (void)a; (void)dynMsg;
    return g_cert_cfg.serial_ok ? &g_mock_serial : NULL;
}

int DYN_i2d_X509_NAME(void* a, unsigned char** out, DynMsg* dynMsg)
{
    (void)a; (void)dynMsg;
    if (!g_cert_cfg.i2d_issuer_ok) {
        *out = NULL;
        return -1;
    }
    unsigned char* buf = (unsigned char*)track_alloc(4, ALLOC_OPENSSL_HEAP, true);
    if (buf == NULL) {
        *out = NULL;
        return -1;
    }
    buf[0] = 0x30; buf[1] = 0x02; buf[2] = 0x01; buf[3] = 0x01;
    *out = buf;
    return 4;
}

int DYN_i2d_ASN1_INTEGER(void* a, unsigned char** out, DynMsg* dynMsg)
{
    (void)a; (void)dynMsg;
    if (!g_cert_cfg.i2d_serial_ok) {
        *out = NULL;
        return -1;
    }
    unsigned char* buf = (unsigned char*)track_alloc(3, ALLOC_OPENSSL_HEAP, true);
    if (buf == NULL) {
        *out = NULL;
        return -1;
    }
    buf[0] = 0x02; buf[1] = 0x01; buf[2] = 0x07;
    *out = buf;
    return 3;
}

int DYN_SHA256_Init(SHA256_CTX* c, DynMsg* dynMsg)
{
    (void)dynMsg;
    g_sha_upd_step = 0;
    if (!g_cert_cfg.sha_init_ok) {
        return 0;
    }
    c->state = 0x5A;
    c->bytes_seen = 0;
    return 1;
}

int DYN_SHA256_Update(SHA256_CTX* c, const void* data, size_t len, DynMsg* dynMsg)
{
    (void)dynMsg;
    VERIFY_ASSERT(c != NULL && data != NULL && len > 0);
    g_sha_upd_step++;
    if (g_sha_upd_step == 1 && !g_cert_cfg.sha_upd1_ok) {
        return 0;
    }
    if (g_sha_upd_step == 2 && !g_cert_cfg.sha_upd2_ok) {
        return 0;
    }
    c->bytes_seen += (uint32_t)len;
    return 1;
}

int DYN_SHA256_Final(unsigned char* md, SHA256_CTX* c, DynMsg* dynMsg)
{
    (void)dynMsg;
    if (!g_cert_cfg.sha_final_ok) {
        return 0;
    }
    for (int i = 0; i < 32; i++) {
        md[i] = (unsigned char)((c->state + (uint32_t)i) & 0xFFU);
    }
    return 1;
}

static char* dummy_sign_cb(const char* keyId, const char* alg, const unsigned char* digest,
                           const int64_t size, int64_t* written)
{
    (void)keyId; (void)alg; (void)digest; (void)size; (void)written;
    return NULL;
}

static char* dummy_decrypt_cb(const char* keyId, const unsigned char* digest,
                              const int64_t size, int64_t* written)
{
    (void)keyId; (void)digest; (void)size; (void)written;
    return NULL;
}

#if defined(NEGATIVE_CONTROL) || defined(NEGATIVE_CONTROL_ALLOC)
/* Exact pre-99d05272 buggy teardown: destroys rwlock BEFORE clearing PROVIDER_CTX! */
static void KeylessProviderFreectx_Buggy(void* vctx)
{
    KeylessProviderCtx* ctx = (KeylessProviderCtx*)vctx;
    if (!ctx) {
        return;
    }
    KeylessClearCallbacks(ctx);
    mock_rwlock_destroy(&ctx->callbackLock);
    if (atomic_load(&PROVIDER_CTX) == ctx) {
        atomic_store(&PROVIDER_CTX, NULL);
    }
    DYN_OPENSSL_secure_free(ctx, NULL);
}

/* Exact pre-99d05272 buggy GetCertSha256Hex: returns DYN_OPENSSL_secure_malloc buffer to free(). */
static char* GetCertSha256Hex_Buggy(const X509* crt)
{
    const size_t bufSize = 65;
    char* buf = (char*)track_alloc(bufSize, ALLOC_STD_LIBC, true);
    if (buf == NULL) {
        return NULL;
    }
    if (!CertIssuerSerialSha256Hex(crt, buf, bufSize)) {
        track_free_libc(buf);
        return NULL;
    }
    char* out = (char*)DYN_OPENSSL_secure_malloc(bufSize, NULL);
    if (!out) {
        track_free_libc(buf);
        return NULL;
    }
    memcpy(out, buf, bufSize);
    track_free_libc(buf);
    return out;
}
#endif

static void verify_provider_lifecycle(bool fail_zalloc, bool fail_rwlock)
{
    reset_pallocs();
    atomic_store(&PROVIDER_CTX, NULL);
    g_fail_zalloc = fail_zalloc;
    g_fail_rwlock_init = fail_rwlock;
    g_teardown_check_enabled = false;
    g_destroy_observed = false;

    void* vctx = KeylessProviderNewctx(NULL, NULL, NULL);
    if (fail_zalloc || fail_rwlock) {
        VERIFY_ASSERT(vctx == NULL);
        VERIFY_ASSERT(atomic_load(&PROVIDER_CTX) == NULL);
        VERIFY_ASSERT_MSG(g_palloc_live == 0, "leak on KeylessProviderNewctx failure");
        return;
    }

    VERIFY_ASSERT(vctx != NULL);
    VERIFY_ASSERT(atomic_load(&PROVIDER_CTX) == vctx);

    DynMsg dynMsg = {true, NULL};
    DYN_CJ_TLS_RegisterKeylessSignCallback("cert-1", dummy_sign_cb, NULL, &dynMsg);
    DYN_CJ_TLS_RegisterKeylessDecryptCallback("cert-1", dummy_decrypt_cb, NULL, &dynMsg);
    VERIFY_ASSERT(KeylessLookupSignCb("cert-1") == dummy_sign_cb);
    VERIFY_ASSERT(KeylessLookupDecryptCb("cert-1") == dummy_decrypt_cb);
    VERIFY_ASSERT(KeylessLookupSignCb(NULL) == NULL);

    g_teardown_check_enabled = true;
#if defined(NEGATIVE_CONTROL) && !defined(NEGATIVE_CONTROL_ALLOC)
    KeylessProviderFreectx_Buggy(vctx);
#else
    KeylessProviderFreectx(vctx);
#endif
    g_teardown_check_enabled = false;

    VERIFY_ASSERT(g_destroy_observed);
    VERIFY_ASSERT(atomic_load(&PROVIDER_CTX) == NULL);
    VERIFY_ASSERT(KeylessLookupSignCb("cert-1") == NULL);
    VERIFY_ASSERT(KeylessLookupDecryptCb("cert-1") == NULL);
    VERIFY_ASSERT_MSG(g_palloc_live == 0, "memory leak after KeylessProviderFreectx");
}

static void verify_cert_sha256_hex(CertMockCfg cfg)
{
    reset_pallocs();
    g_cert_cfg = cfg;
    g_x509_live = false;
    g_fail_zalloc = false;
    g_teardown_check_enabled = false;

    unsigned char der[4] = {0x30, 0x02, 0x05, 0x00};
#if defined(NEGATIVE_CONTROL) || defined(NEGATIVE_CONTROL_ALLOC)
    (void)der;
    char* hex = NULL;
    if (cfg.d2i_ok) {
        hex = GetCertSha256Hex_Buggy(&g_mock_x509);
    }
#else
    char* hex = CJ_TLS_GetCertId(der, sizeof(der));
#endif

    bool expected_ok = cfg.d2i_ok && cfg.issuer_ok && cfg.serial_ok &&
                       cfg.i2d_issuer_ok && cfg.i2d_serial_ok &&
                       cfg.sha_init_ok && cfg.sha_upd1_ok &&
                       cfg.sha_upd2_ok && cfg.sha_final_ok;

    if (expected_ok) {
        VERIFY_ASSERT_MSG(hex != NULL, "CJ_TLS_GetCertId unexpectedly returned NULL");
        VERIFY_ASSERT_MSG(hex[64] == '\0', "hex fingerprint missing NUL terminator at [64]");
#ifdef __CPROVER__
        int idx = nondet_int();
        VERIFY_ASSUME(idx >= 0 && idx < 64);
        char c = hex[idx];
        VERIFY_ASSERT((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'));
#else
        for (int i = 0; i < 64; i++) {
            char c = hex[i];
            VERIFY_ASSERT((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'));
        }
#endif
        /* Caller frees with standard libc free() -> verifies ALLOC_STD_LIBC domain! */
        track_free_libc(hex);
    } else {
        VERIFY_ASSERT_MSG(hex == NULL, "CJ_TLS_GetCertId must return NULL on error");
    }

    VERIFY_ASSERT_MSG(!g_x509_live, "X509 cert leaked");
    VERIFY_ASSERT_MSG(g_palloc_live == 0, "DER or hex buffer leaked in GetCertSha256Hex");
}

int main(void)
{
#ifdef __CPROVER__
    if (nondet_bool()) {
        verify_provider_lifecycle(nondet_bool(), nondet_bool());
    } else {
        CertMockCfg cfg;
        cfg.d2i_ok = nondet_bool() ? 1 : 0;
        cfg.issuer_ok = nondet_bool() ? 1 : 0;
        cfg.serial_ok = nondet_bool() ? 1 : 0;
        cfg.i2d_issuer_ok = nondet_bool() ? 1 : 0;
        cfg.i2d_serial_ok = nondet_bool() ? 1 : 0;
        cfg.sha_init_ok = nondet_bool() ? 1 : 0;
        cfg.sha_upd1_ok = nondet_bool() ? 1 : 0;
        cfg.sha_upd2_ok = nondet_bool() ? 1 : 0;
        cfg.sha_final_ok = nondet_bool() ? 1 : 0;
        verify_cert_sha256_hex(cfg);
    }
#else
    /* 1. Provider lifecycle + teardown ordering */
    verify_provider_lifecycle(true, false);
    verify_provider_lifecycle(false, true);
    verify_provider_lifecycle(false, false);

    /* 2. Exhaustively test all 2^9 = 512 failure/success paths in GetCertSha256Hex / CJ_TLS_GetCertId */
    unsigned long cert_cases = 0;
    for (int mask = 0; mask < (1 << 9); mask++) {
        CertMockCfg cfg = {
            (mask >> 0) & 1, (mask >> 1) & 1, (mask >> 2) & 1,
            (mask >> 3) & 1, (mask >> 4) & 1, (mask >> 5) & 1,
            (mask >> 6) & 1, (mask >> 7) & 1, (mask >> 8) & 1
        };
        verify_cert_sha256_hex(cfg);
        cert_cases++;
    }
    printf("harness_tls_provider: PASS (3 lifecycle cases + %lu cert-hex cases)\n", cert_cases);
#endif
    return 0;
}
