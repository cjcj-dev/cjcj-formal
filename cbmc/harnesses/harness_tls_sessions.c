/*
 * CBMC / ASan+UBSan Direct-Source Verification Harness:
 *   Target: stdx/src/stdx/net/tls/native/sessions.c
 *   Functions: CJ_TLS_DYN_SetSession, CJ_TLS_DYN_AddSession
 *
 * Proves:
 *   1. Bounded termination: at most 1 CopySession attempt (zero recursion),
 *      even when CopySession produces a still-non-resumable session.
 *   2. Exact SSL_SESSION and DER buffer allocation/free balance across ALL
 *      nondeterministic combinations of:
 *        (stream/ctx_null, session_null, orig_resumable,
 *         i2d_ok, d2i_ok, has_id_ctx, copy_resumable, ssl_set_ok)
 *   3. Zero double-free, zero memory leak, and exact return-value semantics.
 *
 * Negative control (-DNEGATIVE_CONTROL):
 *   Simulates the pre-99d05272 recursive implementation of CJ_TLS_DYN_SetSession
 *   and proves that the recursion / copy-attempt bound assertion fails when
 *   (orig_resumable == 0 && i2d_ok && d2i_ok && copy_resumable == 0).
 */

#include "cbmc_common.h"
#include <stdlib.h>
#include <string.h>

#include "opensslSymbols.h"

struct ssl_st {
    int dummy;
};

struct ssl_ctx_st {
    int dummy;
};

struct ssl_session_st {
    int is_resumable;
    int live;
    int is_copy;
    int refcnt;
    unsigned char id_ctx[4];
    unsigned int id_ctx_len;
};

typedef struct MockConfig {
    int orig_resumable;
    int i2d_ok;
    int d2i_ok;
    int has_id_ctx;
    int copy_resumable;
    int ssl_set_ok;
} MockConfig;

static MockConfig g_cfg;
static int g_copy_attempts = 0;
static int g_live_sessions = 0;
static int g_live_der_bufs = 0;
static int g_ssl_set_calls = 0;
static int g_ctx_add_calls = 0;

/* Include the REAL production sessions.c directly (zero transcription drift). */
#ifdef STDX_SESSIONS_C
#include STDX_SESSIONS_C
#else
#include "sessions.c"
#endif

/* --- Minimal OpenSSL DYN_* mocks --- */

void DYN_SSL_SESSION_free(SSL_SESSION* session, DynMsg* dynMsg)
{
    (void)dynMsg;
    if (session == NULL) {
        return;
    }
    VERIFY_ASSERT_MSG(session->live == 1, "double-free or invalid SSL_SESSION_free");
    VERIFY_ASSERT_MSG(g_live_sessions > 0, "g_live_sessions underflow");
    session->live = 0;
    g_live_sessions--;
    if (session->is_copy) {
        free(session);
    }
}

int DYN_i2d_SSL_SESSION(SSL_SESSION* in, unsigned char** pp, DynMsg* dynMsg)
{
    (void)dynMsg;
    VERIFY_ASSERT_MSG(in != NULL && in->live == 1, "i2d on invalid/freed SSL_SESSION");
    VERIFY_ASSERT_MSG(pp != NULL, "i2d null out-pointer");
    g_copy_attempts++;
    if (!g_cfg.i2d_ok) {
        *pp = NULL;
        return 0;
    }
    unsigned char* buf = (unsigned char*)malloc(8);
#ifdef __CPROVER__
    __CPROVER_assume(buf != NULL);
#else
    if (buf == NULL) {
        *pp = NULL;
        return -1;
    }
#endif
    memset(buf, 0xA5, 8);
    g_live_der_bufs++;
    *pp = buf;
    return 8;
}

SSL_SESSION* DYN_d2i_SSL_SESSION(SSL_SESSION** a, const unsigned char** pp, long length, DynMsg* dynMsg)
{
    (void)a;
    (void)dynMsg;
    VERIFY_ASSERT_MSG(pp != NULL && *pp != NULL && length == 8, "d2i invalid DER input");
    if (!g_cfg.d2i_ok) {
        return NULL;
    }
    SSL_SESSION* copy = (SSL_SESSION*)malloc(sizeof(SSL_SESSION));
#ifdef __CPROVER__
    __CPROVER_assume(copy != NULL);
#else
    if (copy == NULL) {
        return NULL;
    }
#endif
    memset(copy, 0, sizeof(*copy));
    copy->is_resumable = g_cfg.copy_resumable;
    copy->live = 1;
    copy->is_copy = 1;
    copy->refcnt = 1;
    g_live_sessions++;
    return copy;
}

void DYN_CRYPTO_free(void* str, DynMsg* dynMsg)
{
    (void)dynMsg;
    if (str == NULL) {
        return;
    }
    VERIFY_ASSERT_MSG(g_live_der_bufs > 0, "double-free of DER buffer");
    g_live_der_bufs--;
    free(str);
}

const unsigned char* DYN_SSL_SESSION_get0_id_context(const SSL_SESSION* s, unsigned int* len, DynMsg* dynMsg)
{
    (void)dynMsg;
    VERIFY_ASSERT_MSG(s != NULL && s->live == 1, "get0_id_context on invalid session");
    if (g_cfg.has_id_ctx) {
        if (len != NULL) {
            *len = s->id_ctx_len;
        }
        return s->id_ctx;
    }
    if (len != NULL) {
        *len = 0;
    }
    return NULL;
}

int DYN_SSL_SESSION_set1_id_context(
    SSL_SESSION* s, const unsigned char* sid_ctx, unsigned int sid_ctx_len, DynMsg* dynMsg)
{
    (void)dynMsg;
    VERIFY_ASSERT_MSG(s != NULL && s->live == 1, "set1_id_context on invalid session");
    VERIFY_ASSERT_MSG(sid_ctx != NULL && sid_ctx_len > 0 && sid_ctx_len <= sizeof(s->id_ctx),
                      "invalid sid_ctx");
    memcpy(s->id_ctx, sid_ctx, sid_ctx_len);
    s->id_ctx_len = sid_ctx_len;
    return 1;
}

int DYN_SSL_SESSION_is_resumable(const SSL_SESSION* s, DynMsg* dynMsg)
{
    (void)dynMsg;
    VERIFY_ASSERT_MSG(s != NULL && s->live == 1, "is_resumable on invalid session");
    return s->is_resumable;
}

int DYN_SSL_set_session(SSL* s, SSL_SESSION* session, DynMsg* dynMsg)
{
    (void)dynMsg;
    VERIFY_ASSERT_MSG(s != NULL, "SSL_set_session null SSL");
    VERIFY_ASSERT_MSG(session != NULL && session->live == 1, "SSL_set_session invalid session");
    VERIFY_ASSERT_MSG(session->is_resumable != 0, "SSL_set_session called with non-resumable session");
    g_ssl_set_calls++;
    return g_cfg.ssl_set_ok ? 1 : 0;
}

int DYN_SSL_CTX_add_session(SSL_CTX* ctx, SSL_SESSION* c, DynMsg* dynMsg)
{
    (void)dynMsg;
    VERIFY_ASSERT_MSG(ctx != NULL, "SSL_CTX_add_session null SSL_CTX");
    VERIFY_ASSERT_MSG(c != NULL && c->live == 1, "SSL_CTX_add_session invalid session");
    VERIFY_ASSERT_MSG(c->is_resumable != 0, "SSL_CTX_add_session called with non-resumable session");
    g_ctx_add_calls++;
    return g_cfg.ssl_set_ok ? 1 : 0;
}

/* Stubs for other symbols referenced by non-target functions in sessions.c */
int DYN_SSL_SESSION_up_ref(SSL_SESSION* s, DynMsg* dynMsg)
{
    (void)dynMsg;
    if (s != NULL) {
        s->refcnt++;
    }
    return 1;
}
int DYN_SSL_is_server(const SSL* s, DynMsg* dynMsg) { (void)s; (void)dynMsg; return 0; }
const unsigned char* DYN_SSL_SESSION_get_id(const SSL_SESSION* s, unsigned int* len, DynMsg* dynMsg)
{
    (void)s; (void)dynMsg;
    if (len != NULL) {
        *len = 0;
    }
    return NULL;
}
long DYN_SSL_CTX_set_session_cache_mode(SSL_CTX* ctx, long mode, DynMsg* dynMsg)
{
    (void)ctx; (void)mode; (void)dynMsg;
    return 0;
}
int DYN_SSL_CTX_set_session_id_context(
    SSL_CTX* ctx, const unsigned char* sid_ctx, unsigned int sid_ctx_len, DynMsg* dynMsg)
{
    (void)ctx; (void)sid_ctx; (void)sid_ctx_len; (void)dynMsg;
    return 1;
}
void DYN_SSL_CTX_sess_set_new_cb(SSL_CTX* ctx, int (*cb)(SSL*, SSL_SESSION*), DynMsg* dynMsg)
{
    (void)ctx; (void)cb; (void)dynMsg;
}
void DYN_SSL_CTX_sess_set_remove_cb(SSL_CTX* ctx, void (*cb)(SSL_CTX*, SSL_SESSION*), DynMsg* dynMsg)
{
    (void)ctx; (void)cb; (void)dynMsg;
}
void DYN_SSL_CTX_sess_set_get_cb(
    SSL_CTX* ctx, SSL_SESSION* (*cb)(SSL*, const unsigned char*, int, int*), DynMsg* dynMsg)
{
    (void)ctx; (void)cb; (void)dynMsg;
}
bool LoadFuncForNewSessionCallback(DynMsg* dynMsg) { (void)dynMsg; return true; }

#ifdef NEGATIVE_CONTROL
/*
 * Exact pre-99d05272 buggy recursive implementation:
 * unconditionally recursed on CopySession(session), which loops forever when
 * CopySession returns a non-resumable session. Bounded with g_rec_depth to
 * assert zero recursion cleanly instead of overflowing the OS stack.
 */
static int g_rec_depth = 0;

static int CJ_TLS_DYN_SetSession_Buggy(SSL* stream, SSL_SESSION* session, DynMsg* dynMsg)
{
    g_rec_depth++;
    VERIFY_ASSERT_MSG(g_rec_depth <= 1, "unbounded recursion in pre-fix CJ_TLS_DYN_SetSession");
    /* Model the native assertion's abort: never recurse past a failed check. */
    if (g_rec_depth > 1) {
        abort();
    }
    if (stream == NULL || session == NULL) {
        g_rec_depth--;
        return 1;
    }
    if (DYN_SSL_SESSION_is_resumable(session, dynMsg) == 0) {
        SSL_SESSION* copy = CopySession(session, dynMsg);
        int result = CJ_TLS_DYN_SetSession_Buggy(stream, copy, dynMsg);
        DYN_SSL_SESSION_free(copy, dynMsg);
        g_rec_depth--;
        return result;
    }
    int r = (DYN_SSL_set_session(stream, session, dynMsg) == 0) ? 1 : 0;
    g_rec_depth--;
    return r;
}
#endif

static void verify_one_case(int is_add, int target_null, int session_null, MockConfig cfg)
{
    g_cfg = cfg;
    g_copy_attempts = 0;
    g_live_der_bufs = 0;
    g_ssl_set_calls = 0;
    g_ctx_add_calls = 0;

    SSL ssl = {0};
    SSL_CTX ctx = {0};
    SSL_SESSION orig;
    memset(&orig, 0, sizeof(orig));
    orig.is_resumable = cfg.orig_resumable;
    orig.live = 1;
    orig.is_copy = 0;
    orig.refcnt = 1;
    orig.id_ctx[0] = 0x11;
    orig.id_ctx[1] = 0x22;
    orig.id_ctx_len = 2;

    g_live_sessions = session_null ? 0 : 1;
    SSL_SESSION* sess_ptr = session_null ? NULL : &orig;
    DynMsg dynMsg = {true, NULL};

    int ret;
#ifdef NEGATIVE_CONTROL
    if (!is_add) {
        g_rec_depth = 0;
        ret = CJ_TLS_DYN_SetSession_Buggy(target_null ? NULL : &ssl, sess_ptr, &dynMsg);
    } else {
        ret = CJ_TLS_DYN_AddSession(target_null ? NULL : &ctx, sess_ptr, &dynMsg);
    }
#else
    if (!is_add) {
        ret = CJ_TLS_DYN_SetSession(target_null ? NULL : &ssl, sess_ptr, &dynMsg);
    } else {
        ret = CJ_TLS_DYN_AddSession(target_null ? NULL : &ctx, sess_ptr, &dynMsg);
    }
#endif

    /* Invariant 1: At most 1 copy attempt (zero recursion). */
    VERIFY_ASSERT_MSG(g_copy_attempts <= 1, "more than 1 CopySession attempt (recursion)");

    /* Invariant 2: Exact memory balance for DER buffers and SSL_SESSION objects. */
    VERIFY_ASSERT_MSG(g_live_der_bufs == 0, "DER buffer leak");
    VERIFY_ASSERT_MSG(g_live_sessions == (session_null ? 0 : 1), "SSL_SESSION leak or over-free");
    if (!session_null) {
        VERIFY_ASSERT_MSG(orig.live == 1, "caller-owned session was erroneously freed");
    }

    /* Invariant 3: Exact functional return semantics. */
    int expected_ret = 1;
    if (!target_null && !session_null) {
        if (cfg.orig_resumable) {
            VERIFY_ASSERT(g_copy_attempts == 0);
            expected_ret = cfg.ssl_set_ok ? 0 : 1;
        } else {
            VERIFY_ASSERT(g_copy_attempts == 1);
            expected_ret = (cfg.i2d_ok && cfg.d2i_ok && cfg.copy_resumable && cfg.ssl_set_ok) ? 0 : 1;
        }
    } else {
        VERIFY_ASSERT(g_copy_attempts == 0);
    }
    VERIFY_ASSERT_MSG(ret == expected_ret, "unexpected SetSession/AddSession return status");
}

int main(void)
{
#ifdef __CPROVER__
    MockConfig cfg;
    cfg.orig_resumable = nondet_bool() ? 1 : 0;
    cfg.i2d_ok = nondet_bool() ? 1 : 0;
    cfg.d2i_ok = nondet_bool() ? 1 : 0;
    cfg.has_id_ctx = nondet_bool() ? 1 : 0;
    cfg.copy_resumable = nondet_bool() ? 1 : 0;
    cfg.ssl_set_ok = nondet_bool() ? 1 : 0;
    int is_add = nondet_bool() ? 1 : 0;
    int target_null = nondet_bool() ? 1 : 0;
    int session_null = nondet_bool() ? 1 : 0;
    verify_one_case(is_add, target_null, session_null, cfg);
#else
    /* Exhaustively enumerate all 2^9 = 512 boolean state combinations. */
    unsigned long cases = 0;
    for (int is_add = 0; is_add <= 1; is_add++) {
        for (int target_null = 0; target_null <= 1; target_null++) {
            for (int session_null = 0; session_null <= 1; session_null++) {
                for (int orig_res = 0; orig_res <= 1; orig_res++) {
                    for (int i2d_ok = 0; i2d_ok <= 1; i2d_ok++) {
                        for (int d2i_ok = 0; d2i_ok <= 1; d2i_ok++) {
                            for (int has_ctx = 0; has_ctx <= 1; has_ctx++) {
                                for (int copy_res = 0; copy_res <= 1; copy_res++) {
                                    for (int set_ok = 0; set_ok <= 1; set_ok++) {
                                        MockConfig cfg = {
                                            orig_res, i2d_ok, d2i_ok, has_ctx, copy_res, set_ok
                                        };
                                        verify_one_case(is_add, target_null, session_null, cfg);
                                        cases++;
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    printf("harness_tls_sessions: PASS (%lu exhaustive state combinations)\n", cases);
#endif
    return 0;
}
