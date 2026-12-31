/*
 * Direct-source harness for src/stdx/net/tls/native/sessions.c.
 *
 * SSL_SESSION is modelled with a real reference count on heap memory; whoever takes a reference must give it back. The user
 * callbacks behave as sessions.cj does: put takes its own reference, find returns an extra one.
 * (cbmc/harnesses/harness_tls_sessions.c covers SetSession and AddSession only; the callbacks and id functions are new here.)
 *
 * TK_CASE 0 SetSession, AddSession   1 new-session callback   2 lookup, remove and reuse callbacks   3 id context, id query, references
 */
#include "tls_common.h"
#include "opensslSymbols.h"
#ifdef NEGATIVE_CONTROL
#define DYN_CRYPTO_free(p, m) ((void)(p)) /* production code with its DER cleanup removed */
#endif
#include TK_SRC
#undef DYN_CRYPTO_free

struct ssl_session_st { int refs; bool resumable; const unsigned char* id; unsigned idLen; unsigned char sidCtx[2]; unsigned sidCtxLen; };
struct ssl_st { bool server; SSL_SESSION* session; };
struct ssl_ctx_st {
    SSL_SESSION* session;
    long mode;
    unsigned sidLen;
    int (*onNew)(SSL*, SSL_SESSION*);
    void (*onRemove)(SSL_CTX*, SSL_SESSION*);
    SSL_SESSION* (*onGet)(SSL*, const unsigned char*, int, int*);
};
static DynMsg g_msg = {true, NULL};
static unsigned char g_id[33];
static SSL_SESSION* g_kept;   /* what the user's put callback stored */
static SSL_SESSION* g_stored; /* what the user's find callback returns */
static int g_calls;

static SSL_SESSION* sess_new(void) /* never fails; the caller holds the only reference */
{
    SSL_SESSION* s = xalloc(sizeof(*s));
    g_live[L_SESSION]++;
    memset(s, 0, sizeof(*s));
    s->refs = 1;
    s->resumable = pick(2) != 0;
    s->id = g_id;
    s->idLen = 32;
    s->sidCtx[0] = 's';
    s->sidCtxLen = pick(2);
    return s;
}
void DYN_SSL_SESSION_free(SSL_SESSION* s, DynMsg* m)
{
    (void)m;
    if (s != NULL) {
        VERIFY_ASSERT_MSG(s->refs > 0, "a reference is held");
        if (--s->refs == 0) {
            obj_free(L_SESSION, s);
        }
    }
}
int DYN_SSL_SESSION_up_ref(SSL_SESSION* s, DynMsg* m)
{
    (void)m;
#ifdef FIND_UPREF_IGNORED
    if (tk_fail()) {
        return 0;
    }
#endif
    s->refs++;
    return 1;
}
int DYN_i2d_SSL_SESSION(SSL_SESSION* s, unsigned char** out, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT(s != NULL && out != NULL && *out == NULL);
    *out = obj_new(L_DER, 4);
    if (*out == NULL) {
        return (int)pick(2) - 1;
    }
    memset(*out, 0x30, 4);
    return 4;
}
SSL_SESSION* DYN_d2i_SSL_SESSION(SSL_SESSION** out, const unsigned char** p, long n, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT(out == NULL && n == 4);
    TK_READABLE(*p, 4);
    if (tk_fail()) {
        return NULL;
    }
    *p += n;
    SSL_SESSION* s = sess_new();
    s->sidCtxLen = 0;
    return s;
}
void DYN_CRYPTO_free(void* p, DynMsg* m) { (void)m; obj_free(L_DER, p); }
const unsigned char* DYN_SSL_SESSION_get0_id_context(const SSL_SESSION* s, unsigned* n, DynMsg* m) { (void)m; *n = s->sidCtxLen; return s->sidCtx; }
int DYN_SSL_SESSION_set1_id_context(SSL_SESSION* s, const unsigned char* p, unsigned n, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT(n > 0 && n <= sizeof(s->sidCtx));
    TK_READABLE(p, n);
    memcpy(s->sidCtx, p, n);
    s->sidCtxLen = n;
    return 1;
}
int DYN_SSL_SESSION_is_resumable(const SSL_SESSION* s, DynMsg* m) { (void)m; return s->resumable; }
const unsigned char* DYN_SSL_SESSION_get_id(const SSL_SESSION* s, unsigned* n, DynMsg* m) { (void)m; *n = s->idLen; return s->id; }
int DYN_SSL_is_server(const SSL* s, DynMsg* m) { (void)m; return s->server; }
int DYN_SSL_set_session(SSL* s, SSL_SESSION* x, DynMsg* m)
{
    if (tk_fail()) {
        return 0;
    }
    x->refs++;
    DYN_SSL_SESSION_free(s->session, m);
    s->session = x;
    return 1;
}
int DYN_SSL_CTX_add_session(SSL_CTX* c, SSL_SESSION* x, DynMsg* m)
{
    (void)m;
    if (tk_fail()) {
        return 0;
    }
    VERIFY_ASSERT(c->session == NULL);
    x->refs++;
    c->session = x;
    return 1;
}
long DYN_SSL_CTX_set_session_cache_mode(SSL_CTX* c, long mode, DynMsg* m) { (void)m; long old = c->mode; c->mode = mode; return old; }
int DYN_SSL_CTX_set_session_id_context(SSL_CTX* c, const unsigned char* p, unsigned n, DynMsg* m)
{
    (void)m;
    if (n > SSL_MAX_SID_CTX_LENGTH) {
        return 0;
    }
    TK_READABLE(p, n);
    c->sidLen = n;
    return 1;
}
void DYN_SSL_CTX_sess_set_new_cb(SSL_CTX* c, int (*f)(SSL*, SSL_SESSION*), DynMsg* m) { (void)m; c->onNew = f; }
void DYN_SSL_CTX_sess_set_remove_cb(SSL_CTX* c, void (*f)(SSL_CTX*, SSL_SESSION*), DynMsg* m) { (void)m; c->onRemove = f; }
void DYN_SSL_CTX_sess_set_get_cb(SSL_CTX* c, SSL_SESSION* (*f)(SSL*, const unsigned char*, int, int*), DynMsg* m) { (void)m; c->onGet = f; }
bool LoadFuncForNewSessionCallback(DynMsg* m)
{
    if (tk_fail()) {
        m->found = false;
        return false;
    }
    return true;
}

/* ---- user callbacks ---- */
static void check_id(const unsigned char* id, size_t n, bool mayBeEmpty)
{
    VERIFY_ASSERT_MSG(n <= 32 && (mayBeEmpty || (n > 0 && id != NULL)), "the user only sees a valid session id");
    if (id != NULL) {
        TK_READABLE(id, n);
    }
}
static void on_put(const SSL* s, const unsigned char* id, size_t n, SSL_SESSION* x)
{
    check_id(id, n, !s->server);
    VERIFY_ASSERT(x != NULL && x->refs == 1 && g_kept == NULL);
    CJ_TLS_DYN_IncrementUse(x, &g_msg);
    g_kept = x;
    g_calls++;
}
static void on_remove(SSL_CTX* c, const unsigned char* id, size_t n, SSL_SESSION* x) { (void)c; check_id(id, n, false); VERIFY_ASSERT(x != NULL); g_calls++; }
static SSL_SESSION* on_find(SSL* s, const unsigned char* id, unsigned n)
{
    (void)s;
    check_id(id, n, false);
    g_calls++;
    CJ_TLS_DYN_IncrementUse(g_stored, &g_msg);
    return g_stored;
}
static void on_assign(const SSL* s, SSL_SESSION* x) { VERIFY_ASSERT(s != NULL && x != NULL); g_calls++; }

static const unsigned ID_LEN[] = {0, 1, 32, 33};

static void run_install(bool intoCtx)
{
    TK_START();
    SSL ssl = {false, NULL};
    SSL_CTX ctx = {0};
    SSL_SESSION* s = sess_new();
    bool resumable = s->resumable;
    int rc = intoCtx ? CJ_TLS_DYN_AddSession(&ctx, s, &g_msg) : CJ_TLS_DYN_SetSession(&ssl, s, &g_msg);
    SSL_SESSION* in = intoCtx ? ctx.session : ssl.session;
    VERIFY_ASSERT_MSG(rc == (in != NULL ? 0 : 1), "0 if and only if a session is installed");
    if (in != NULL) {
        VERIFY_ASSERT_MSG(in->resumable && (in == s) == resumable, "only a resumable session is installed, a copy when needed");
        VERIFY_ASSERT_MSG(in->sidCtxLen == s->sidCtxLen && (in->sidCtxLen == 0 || in->sidCtx[0] == 's'), "the copy keeps the id context");
    }
    VERIFY_ASSERT_MSG(s->refs == (in == s ? 2 : 1), "the caller keeps its reference");
    VERIFY_ASSERT(CJ_TLS_DYN_SetSession(NULL, s, &g_msg) == 1 && CJ_TLS_DYN_SetSession(&ssl, NULL, &g_msg) == 1);
    VERIFY_ASSERT(CJ_TLS_DYN_AddSession(NULL, s, &g_msg) == 1 && CJ_TLS_DYN_AddSession(&ctx, NULL, &g_msg) == 1);
    CJ_TLS_DYN_DeleteSession(in, &g_msg);
    CJ_TLS_DYN_DeleteSession(s, &g_msg);
    expect_clean();
}

static void run_new(void)
{
    TK_START();
    SSL ssl = {pick(2) != 0, NULL};
    SSL_SESSION* s = sess_new();
    s->idLen = ID_LEN[pick(4)];
    if (pick(4) == 0) {
        s->id = NULL;
    }
    g_calls = 0;
    g_kept = NULL;
    CJ_TLS_DYN_SetSessionCallback(NULL, NULL, NULL, NULL);
    VERIFY_ASSERT(NewSessionCallback(&ssl, s) == 0 && g_calls == 0);
    CJ_TLS_DYN_SetSessionCallback(on_put, on_remove, on_find, on_assign);
    VERIFY_ASSERT(NewSessionCallback(&ssl, NULL) == 0 && g_calls == 0);
    VERIFY_ASSERT_MSG(NewSessionCallback(&ssl, s) == 0 && s->refs == 1, "OpenSSL's reference is not taken");
    VERIFY_ASSERT_MSG((g_kept != NULL) == (g_calls == 1) && g_kept != s, "the user gets a private copy, once");
    CJ_TLS_DYN_DeleteSession(g_kept, &g_msg);
    CJ_TLS_DYN_DeleteSession(s, &g_msg);
    expect_clean();
}

static void run_lookup(void)
{
    TK_START();
    SSL ssl = {true, NULL};
    SSL_CTX ctx = {0};
    unsigned n = ID_LEN[pick(4)];
    g_stored = sess_new();
    g_calls = 0;
    CJ_TLS_DYN_SetSessionCallback(on_put, on_remove, on_find, on_assign);
    int copy = 1;
    SSL_SESSION* got = GetSessionCallback(&ssl, g_id, (int)n, pick(2) != 0 ? &copy : NULL);
    VERIFY_ASSERT_MSG(g_calls == (n >= 1 && n <= 32 ? 1 : 0), "the lookup runs for valid ids only");
    VERIFY_ASSERT_MSG(g_stored->refs == 1, "the reference returned by find is released");
    VERIFY_ASSERT_MSG(got == NULL || (got != g_stored && got->refs == 1), "OpenSSL owns the returned copy");
    DYN_SSL_SESSION_free(got, NULL);
    got = GetSessionCallback(&ssl, g_id, 1, &copy);
    VERIFY_ASSERT_MSG(copy == 0, "OpenSSL is told not to take another reference");
    DYN_SSL_SESSION_free(got, NULL);
    g_calls = 0;
    VERIFY_ASSERT(GetSessionCallback(&ssl, NULL, 1, &copy) == NULL && GetSessionCallback(&ssl, g_id, -1, &copy) == NULL && g_calls == 0);

    g_stored->idLen = n;
    RemoveSessionCallback(&ctx, g_stored);
    VERIFY_ASSERT_MSG(g_calls == (n >= 1 && n <= 32 ? 1 : 0), "removal is reported for valid ids only");
    g_calls = 0;
    RemoveSessionCallback(&ctx, NULL);
    SessionReusedCallback(NULL, g_stored);
    SessionReusedCallback(&ssl, NULL);
    VERIFY_ASSERT(g_calls == 0);
    SessionReusedCallback(&ssl, g_stored);
    VERIFY_ASSERT(g_calls == 1);
    CJ_TLS_DYN_SetSessionCallback(NULL, NULL, NULL, NULL);
    SessionReusedCallback(&ssl, g_stored);
    RemoveSessionCallback(&ctx, g_stored);
    VERIFY_ASSERT(GetSessionCallback(&ssl, g_id, 1, &copy) == NULL && g_calls == 1 && g_stored->refs == 1);
    CJ_TLS_DYN_DeleteSession(g_stored, &g_msg);
    expect_clean();
}

static void run_ids(void)
{
    TK_START();
    unsigned n = ID_LEN[pick(4)];
    SSL_CTX on = {0}, off = {0};
    on.mode = off.mode = -1;
    g_msg.found = true;
    int rc = CJ_TLS_DYN_SetSessionIdContext(&on, g_id, n, &g_msg);
    if (!g_msg.found) {
        VERIFY_ASSERT_MSG(rc == -1 && on.onNew == NULL && on.mode == -1, "nothing is installed when a symbol is missing");
    } else {
        VERIFY_ASSERT_MSG(rc == (n <= 32), "an id context over 32 bytes is refused");
        VERIFY_ASSERT(on.onNew == NewSessionCallback && on.onRemove == RemoveSessionCallback && on.onGet == GetSessionCallback);
        VERIFY_ASSERT(on.mode == (SSL_SESS_CACHE_SERVER | SSL_SESS_CACHE_NO_INTERNAL));
    }
    VERIFY_ASSERT(CJ_TLS_DYN_SetSessionIdOnly(&off, g_id, n, &g_msg) == (n <= 32));
    VERIFY_ASSERT_MSG(off.mode == SSL_SESS_CACHE_OFF && off.onNew == NULL && off.onRemove == NULL && off.onGet == NULL, "the stateless mode caches nothing");
    VERIFY_ASSERT(CJ_TLS_DYN_SetSessionIdContext(NULL, g_id, 1, &g_msg) == -1 && CJ_TLS_DYN_SetSessionIdContext(&on, NULL, 1, &g_msg) == -1);
    VERIFY_ASSERT(CJ_TLS_DYN_SetSessionIdOnly(NULL, g_id, 1, &g_msg) == -1 && CJ_TLS_DYN_SetSessionIdOnly(&off, NULL, 1, &g_msg) == -1);

    SSL_SESSION* s = sess_new();
    s->idLen = n;
    if (pick(4) == 0) {
        s->id = NULL;
    }
    bool valid = s->id != NULL && n >= 1 && n <= 32;
    const unsigned char* id = g_id + 1;
    size_t len = 99;
    CJ_TLS_DYN_GetSessionId(s, &id, &len, &g_msg);
    VERIFY_ASSERT_MSG(valid ? id == g_id && len == n : id == NULL && len == 0, "an invalid id reads as empty");
    CJ_TLS_DYN_GetSessionId(NULL, &id, &len, &g_msg);
    CJ_TLS_DYN_GetSessionId(s, NULL, &len, &g_msg);
    CJ_TLS_DYN_GetSessionId(s, &id, NULL, &g_msg);

    CJ_TLS_DYN_IncrementUse(NULL, &g_msg);
    CJ_TLS_DYN_DeleteSession(NULL, &g_msg);
    CJ_TLS_DYN_IncrementUse(s, &g_msg);
    VERIFY_ASSERT_MSG(s->refs == 2, "a reference is held");
    CJ_TLS_DYN_DeleteSession(s, &g_msg);
    CJ_TLS_DYN_DeleteSession(s, &g_msg);
    expect_clean();
}

#ifdef __CPROVER__
int main(void)
{
#if TK_CASE == 0
    run_install(TK_LEN != 0);
#elif TK_CASE == 1
    run_new();
#elif TK_CASE == 2
    run_lookup();
#else
    run_ids();
#endif
    TK_REACHED();
    return 0;
}
#else
static void run_all(void)
{
    run_install(false);
    run_install(true);
    run_new();
    run_lookup();
    run_ids();
}
int main(void)
{
    tk_fuzz();
    return 0;
}
#endif
