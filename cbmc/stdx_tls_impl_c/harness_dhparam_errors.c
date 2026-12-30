/*
 * Direct-source harness for src/stdx/net/tls/native/dhparam.c and errors.c, compiled as one unit.
 *
 * DH code: ownership of the parsed parameters and the BIO on every failure path, and a reported error for every failure.
 * Error code: message ownership (allocated and constant part), bounds of the 16-byte code buffer and of the BIO data that is
 * copied out without relying on a terminator. Native runs also compare the formatted text.
 *
 * TK_CASE 0 DH parameters   1 HandleError   2 HandleAlertError   3 CheckNotNull / CheckOrFillException
 * TK_LEN is the number of errors pending in the OpenSSL queue.
 */
#include "tls_common.h"
#include "opensslSymbols.h"
#ifdef NEGATIVE_CONTROL
#define DYN_EVP_PKEY_free(key, dynMsg) ((void)(key)) /* production code with its cleanup removed */
#endif
#ifdef __CPROVER__
/* Contract of snprintf(buf, 16, " (%d)", reason): writes inside the buffer; the return value may be anything it may report. */
static int code_snprintf(char* buf, size_t size, const char* format, int reason)
{
    VERIFY_ASSERT_MSG(__CPROVER_w_ok(buf, size) && size >= 8, "code buffer has room for a four-digit reason");
    VERIFY_ASSERT_MSG(format[4] == ')' && reason >= 0 && reason <= 0xfff, "reason is masked to 12 bits");
    buf[0] = ' ';
    buf[1] = '\0';
    return (int)pick(20) - 1;
}
#define snprintf code_snprintf
#endif
#include TK_SRC2 /* errors.c */
#include TK_SRC  /* dhparam.c */
#undef snprintf
#undef DYN_EVP_PKEY_free

#ifdef __CPROVER__
#define BIO_SIZE 64
#else
#define BIO_SIZE 40000
#endif
struct bio_st { BUF_MEM mem; char* data; };
struct evp_pkey_st { int unused; };
struct ssl_ctx_st { EVP_PKEY* dh; bool automatic; };

static unsigned g_errors = TK_LEN; /* errors queued by a failing OpenSSL call */
static unsigned g_nextError;
static bool g_anyFail;

static bool ssl_fail(void)
{
    bool f = tk_fail();
    g_anyFail = g_anyFail || f;
    return f;
}
static bool missing(DynMsg* m)
{
    if (ssl_fail()) {
        m->found = false;
        return true;
    }
    return false;
}

/* ---- error queue ---- */
static const unsigned long CODES[] = {0x0A000102UL, 0x8000000DUL, 0x0AFFFFFFUL, 0x1UL};
char* DYN_ERR_clear_error(DynMsg* m) { (void)m; g_nextError = 0; return NULL; }
unsigned long DYN_ERR_peek_error(DynMsg* m) { (void)m; return g_nextError < g_errors ? CODES[g_nextError & 3] : 0; }
unsigned long DYN_ERR_get_error(DynMsg* m) { (void)m; return g_nextError < g_errors ? CODES[g_nextError++ & 3] : 0; }
const char* DYN_ERR_reason_error_string(unsigned long e, DynMsg* m) { (void)m; (void)e; return ssl_fail() ? NULL : "why"; }

/* ---- memory BIO: data is NULL until something was written and carries no terminator ---- */
BIO_METHOD* DYN_BIO_s_mem(DynMsg* m) { (void)m; return NULL; }
BIO* DYN_BIO_new(const BIO_METHOD* t, DynMsg* m)
{
    (void)t; (void)m;
    BIO* b = ssl_fail() ? NULL : xalloc(sizeof(*b));
    if (b != NULL) {
        g_live[L_BIO]++;
        b->data = xalloc(BIO_SIZE);
        memset(&b->mem, 0, sizeof(b->mem));
    }
    return b;
}
static int bio_append(BIO* b, const char* p, size_t n)
{
    if (ssl_fail()) {
        return -1;
    }
#ifdef __CPROVER__
    __CPROVER_assume(b->mem.length + n <= BIO_SIZE); /* a memory BIO grows as needed */
#else
    VERIFY_ASSERT(b->mem.length + n <= BIO_SIZE);
    memcpy(b->data + b->mem.length, p, n);
#endif
    b->mem.length += n;
    b->mem.data = b->data;
    return (int)n;
}
int DYN_BIO_puts(BIO* b, const char* s, DynMsg* m)
{
    (void)m;
    TK_READABLE(s, 1);
#ifdef __CPROVER__
    return bio_append(b, s, pick(4)); /* the text is checked natively */
#else
    return bio_append(b, s, strlen(s));
#endif
}
int DYN_BIO_write(BIO* b, const void* p, int n, DynMsg* m) { (void)m; TK_READABLE(p, (size_t)n); return bio_append(b, p, (size_t)n); }
long DYN_BIO_get_mem_ptr(BIO* b, BUF_MEM** out, DynMsg* m)
{
    (void)m;
    if (ssl_fail()) {
        return 0;
    }
    *out = &b->mem;
    return 1;
}
int DYN_BIO_free(BIO* b, DynMsg* m)
{
    (void)m;
    if (b != NULL) {
        free(b->data);
        obj_free(L_BIO, b);
    }
    return 1;
}
void DYN_BIO_vfree(BIO* b, DynMsg* m) { DYN_BIO_free(b, m); }
char* DYN_OPENSSL_strndup(const char* s, size_t n, DynMsg* m)
{
    (void)m;
    TK_READABLE(s, n);
    if (ssl_fail()) {
        return NULL;
    }
    g_live[L_MSG]++;
#ifdef __CPROVER__
    char* p = xalloc(2);
    p[0] = 'm';
    p[1] = '\0';
#else
    size_t len = strnlen(s, n);
    char* p = xalloc(len + 1);
    memcpy(p, s, len);
    p[len] = '\0';
#endif
    return p;
}
void DYN_CRYPTO_free(void* p, DynMsg* m) { (void)m; obj_free(L_MSG, p); }

/* ---- DH ---- */
/* Contract proved in harness_tls_keys_certs.c: NULL with a reported error or a missing symbol, otherwise an owned BIO. */
BIO* InitBioWithPem(const void* pem, size_t length, ExceptionData* e, DynMsg* m)
{
    TK_READABLE(pem, length);
    if (missing(m)) {
        return NULL;
    }
    BIO* b = DYN_BIO_new(NULL, m);
    if (b == NULL) {
        HandleError(e, "Failed to create BIO for PEM", m);
    }
    return b;
}
EVP_PKEY* DYN_PEM_read_bio_Parameters(BIO* b, EVP_PKEY** out, DynMsg* m)
{
    VERIFY_ASSERT(b != NULL && out == NULL);
    if (missing(m) || ssl_fail()) {
        return NULL;
    }
    g_live[L_PKEY]++;
    return xalloc(sizeof(EVP_PKEY));
}
void DYN_EVP_PKEY_free(EVP_PKEY* k, DynMsg* m) { (void)m; obj_free(L_PKEY, k); }
int DYN_SSL_CTX_set0_tmp_dh_pkey(SSL_CTX* c, EVP_PKEY* k, DynMsg* m)
{
    TK_READABLE(k, sizeof(*k));
    if (missing(m) || ssl_fail()) {
        return 0;
    }
    c->dh = k; /* takes ownership only on success */
    return 1;
}
long DYN_SSL_CTX_set_dh_auto(SSL_CTX* c, int on, DynMsg* m)
{
#ifdef FIND_DH_NULL_DYNMSG
    if (m == NULL) {
        return 0;
    }
#endif
    if (missing(m) || ssl_fail()) {
        return 0;
    }
    c->automatic = on != 0;
    return 1;
}

/* ---- scenarios ---- */
static const char PRIOR[] = "prior";
static ExceptionData exception_new(bool message, bool constant)
{
    ExceptionData e = {NULL, constant ? PRIOR : NULL};
    if (message) {
        char* p = xalloc(4);
        memcpy(p, "old", 4);
        g_live[L_MSG]++;
        e.message = p;
    }
    return e;
}
static bool reported(const ExceptionData* e) { return e->message != NULL || e->constMessage != NULL; }
static void finish(ExceptionData* e, DynMsg* m)
{
    VERIFY_ASSERT_MSG(g_live[L_MSG] == (e->message != NULL), "exactly the current message is owned");
    if (e->message != NULL) {
        TK_READABLE(e->message, 1);
    }
    ExceptionClear(e, m);
    VERIFY_ASSERT_MSG(!reported(e), "a cleared exception is empty");
    ExceptionClear(NULL, m);
    expect_clean();
}
static void start(void)
{
    TK_START();
    g_nextError = 0;
    g_anyFail = false;
}

static void run_dh(bool havePem, size_t length, bool oldMessage)
{
    start();
    unsigned char* pem = xalloc(8);
    SSL_CTX ctx = {0};
    DynMsg m = {true, NULL};
    ExceptionData e = exception_new(oldMessage, true);
    memset(pem, 'P', 8);
    int ret = CJ_TLS_DYN_SetDHParam(&ctx, havePem ? pem + (8 - length) : NULL, length, &e, &m);
    VERIFY_ASSERT(ret == 0 || ret == 1);
    VERIFY_ASSERT_MSG(ret == 1 || reported(&e) || !m.found, "failure is reported");
    VERIFY_ASSERT_MSG(ret == 0 || !reported(&e), "success leaves no error");
    VERIFY_ASSERT_MSG((ret == 1) == (ctx.dh != NULL || ctx.automatic), "parameters applied iff success");
    VERIFY_ASSERT_MSG(!ctx.automatic || !havePem || length == 0, "defaults only without user parameters");
    VERIFY_ASSERT(CJ_TLS_DYN_SetDHParam(&ctx, pem, 8, NULL, &m) == 0);
    VERIFY_ASSERT(CJ_TLS_DYN_SetDHParam(NULL, pem, 8, &e, &m) == 0);
    DYN_EVP_PKEY_free(ctx.dh, &m);
    free(pem);
    finish(&e, &m);
#ifdef FIND_DH_NULL_DYNMSG
    e = exception_new(false, false);
    VERIFY_ASSERT(CJ_TLS_DYN_SetDHParam(&ctx, NULL, 0, &e, NULL) == 0);
#endif
}

static void run_handle_error(bool message, bool constant)
{
    start();
    DynMsg m = {true, NULL};
    ExceptionData e = exception_new(message, constant);
    HandleError(NULL, "what", &m);
    HandleError(&e, "what", &m);
    VERIFY_ASSERT_MSG(reported(&e), "HandleError always leaves a message");
#ifndef __CPROVER__
    if (!g_anyFail && g_errors > 0) {
        char want[8192];
        int n = snprintf(want, sizeof(want), "what: ");
        for (unsigned i = 0; i < g_errors && i < 100; i++) { /* production stops after 100 errors */
            n += snprintf(want + n, sizeof(want) - (size_t)n, "%swhy (%d)", i > 0 ? ", " : "", (int)(CODES[i & 3] & 0xfff));
        }
        snprintf(want + n, sizeof(want) - (size_t)n, "%s%s", constant ? ", prior" : "", message ? ", old" : "");
        VERIFY_ASSERT_MSG(strcmp(e.message, want) == 0, "formatted text");
    }
#endif
    finish(&e, &m);
}

static void run_alert(bool message, bool constant, bool description, bool type)
{
    start();
    DynMsg m = {true, NULL};
    ExceptionData e = exception_new(message, constant);
    HandleAlertError(NULL, "d", "t", &m);
    HandleAlertError(&e, description ? "d" : NULL, type ? "t" : NULL, &m);
#ifdef FIND_LOST_ERROR
    VERIFY_ASSERT_MSG(reported(&e), "the error is recorded");
#endif
#ifndef __CPROVER__
    if (!g_anyFail) {
        char want[64];
        snprintf(want, sizeof(want), "TLS alert%s%s%s%s", description ? " d" : "", type ? "(t)" : "", constant ? ", prior" : "", message ? ", old" : "");
        VERIFY_ASSERT_MSG(strcmp(e.message, want) == 0, "formatted text");
    }
#endif
    finish(&e, &m);
}

static void run_check(bool message, bool constant, bool ok, bool null)
{
    start();
    DynMsg m = {true, NULL};
    ExceptionData e = exception_new(message, constant);
    bool ret = null ? CheckNotNull(&e, ok ? &e : NULL, "ctx", &m) : CheckOrFillException(&e, ok, "n > 0", &m);
    VERIFY_ASSERT_MSG(ret == ok, "the check returns its condition");
    VERIFY_ASSERT_MSG(!ok || (e.message != NULL) == message, "a passing check leaves the exception alone");
#ifdef FIND_LOST_ERROR
    VERIFY_ASSERT_MSG(ok || reported(&e), "the error is recorded");
#endif
#ifndef __CPROVER__
    if (!g_anyFail && !ok) {
        char want[64];
        snprintf(want, sizeof(want), "%s%s%s", null ? "ctx shouldn't be NULL" : "Predicate failed: n > 0", constant ? ", prior" : "", message ? ", old" : "");
        VERIFY_ASSERT_MSG(strcmp(e.message, want) == 0, "formatted text");
    }
#endif
    VERIFY_ASSERT(!CheckNotNull(NULL, NULL, "x", &m) && !CheckOrFillException(NULL, false, "x", &m));
    VERIFY_ASSERT(!CheckNotNull(&e, NULL, NULL, &m) && !CheckOrFillException(&e, false, NULL, &m));
    finish(&e, &m);
}

#ifdef __CPROVER__
int main(void)
{
#if TK_CASE == 0
    run_dh(nondet_bool(), pick(9), nondet_bool());
#elif TK_CASE == 1
    run_handle_error(nondet_bool(), nondet_bool());
#elif TK_CASE == 2
    run_alert(nondet_bool(), nondet_bool(), nondet_bool(), nondet_bool());
#else
    run_check(nondet_bool(), nondet_bool(), nondet_bool(), nondet_bool());
#endif
    TK_REACHED();
    return 0;
}
#else
static void run_all(void)
{
    static const unsigned DEPTHS[] = {0, 1, 2, 3, 99, 100, 101, 150};
    g_errors = DEPTHS[pick(8)];
    run_dh(pick(4) != 0, pick(9), pick(2) != 0);
    run_handle_error(pick(2) != 0, pick(2) != 0);
    run_alert(pick(2) != 0, pick(2) != 0, pick(2) != 0, pick(2) != 0);
    run_check(pick(2) != 0, pick(2) != 0, pick(2) != 0, pick(2) != 0);
}
int main(void)
{
    tk_fuzz();
    return 0;
}
#endif
