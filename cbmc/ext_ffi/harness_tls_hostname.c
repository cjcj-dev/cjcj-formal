/*
 * Direct-source harness: src/stdx/net/tls/native/hostname.c
 *
 *   1. SetHostName and SetHostNameForVerify read a NUL-terminated name of any length without overrunning it.
 *   2. SetHostName succeeds exactly for 1..255 bytes and stores the whole name (no truncation).
 *   3. SetHostNameForVerify success on a non-empty name binds exactly one of {IP, DNS host}, full length.
 *   4. NULL arguments are rejected without touching OpenSSL.
 *
 * Model limits: hostname.c only forwards strings. SAN/wildcard matching is inside OpenSSL and is NOT verified.
 *
 * NEGATIVE_CONTROL: name without a NUL terminator: over-read.
 * FIND_EMPTY_VERIFY: name "" returns 1 although no host is bound (peer name check is off).
 * FIND_ABI: native.cj passes (stream, name, exception, dynMsg) but C takes 3 arguments, so the loader writes
 *           its "symbol missing" report into ExceptionData and the caller's DynMsg still says found.
 */
#include "ext_ffi_common.h"
#include EXT_FFI_SRC

struct X509_VERIFY_PARAM_st {
    bool hasIp;
    bool hasHost;
    size_t hostLen;
};
struct ssl_st {
    X509_VERIFY_PARAM* param;
    size_t sniLen; /* 0: no SNI */
    const char* sni;
};
struct ssl_ctx_st {
    int (*cb)(void*, int*, void*);
};
static bool g_symbolMissing;

static size_t nameLen(const char* s)
{
    size_t n = 0;
    while (s[n] != '\0') {
        n++;
    }
    return n;
}

const char* DYN_SSL_get_servername(const SSL* s, const int type, DynMsg* d)
{
    (void)d;
    return type == TLSEXT_NAMETYPE_host_name ? s->sni : NULL;
}
long DYN_SSL_CTX_set_tlsext_servername_callback(SSL_CTX* c, int (*cb)(void*, int*, void*), DynMsg* d)
{
    (void)d;
    c->cb = cb;
    return 1;
}
/* SSL_ctrl(SET_TLSEXT_HOSTNAME): accepts 1..TLSEXT_MAXLEN_host_name (255). Loader reports a missing symbol. */
int DYN_SSL_set_tlsext_host_name(SSL* s, const char* name, DynMsg* d)
{
    if (g_symbolMissing) {
        if (d != NULL) {
            d->found = false;
            d->funcName = "SSL_ctrl";
        }
        return -1;
    }
    size_t n = nameLen(name);
    s->sniLen = 0;
    if (n == 0 || n > 255) {
        return 0;
    }
    s->sniLen = n;
    return 1;
}
X509_VERIFY_PARAM* DYN_SSL_get0_param(SSL* s, DynMsg* d)
{
    (void)d;
    return s->param;
}
/* Any non-empty string may or may not be an IP literal. */
int DYN_X509_VERIFY_PARAM_set1_ip_asc(X509_VERIFY_PARAM* p, const char* name, DynMsg* d)
{
    (void)d;
    if (nameLen(name) == 0 || pick(2) == 0) {
        return 0;
    }
    p->hasIp = true;
    return 1;
}
/* int_x509_param_set_hosts: clears the old host first; an empty name then returns 1 with nothing bound. */
int DYN_X509_VERIFY_PARAM_set1_host(X509_VERIFY_PARAM* p, const char* name, size_t len, DynMsg* d)
{
    (void)d;
    if (len == 0) {
        len = nameLen(name);
    }
    p->hasHost = false;
    p->hostLen = 0;
    if (len == 0) {
        return 1;
    }
    if (pick(8) == 0) {
        return 0; /* allocation failure */
    }
    p->hasHost = true;
    p->hostLen = len;
    return 1;
}

static char* makeName(size_t n)
{
    char* s = (char*)xbuf(n + 1);
    for (size_t i = 0; i < n; i++) {
        if (s[i] == '\0') {
            s[i] = 'a';
        }
    }
    s[n] = '\0';
    return s;
}

static void scenario(size_t n)
{
    X509_VERIFY_PARAM p = {false, false, 0};
    SSL s = {pick(8) == 0 ? NULL : &p, 0, NULL};
    DynMsg d = {true, NULL};
    char* name = makeName(n);

    int rc = CJ_TLS_DYN_SetHostName(&s, name, &d);
    VERIFY_ASSERT_MSG(rc == (n >= 1 && n <= 255), "SNI accepts exactly 1..255 bytes");
    VERIFY_ASSERT_MSG(rc != 1 || s.sniLen == n, "SNI keeps the whole name");
    if (n > 0) {
        rc = CJ_TLS_DYN_SetHostNameForVerify(&s, name, &d);
        VERIFY_ASSERT_MSG(rc != 1 || p.hasIp != p.hasHost, "verify success binds IP or DNS name, not both");
        VERIFY_ASSERT_MSG(!p.hasHost || p.hostLen == n, "verify host keeps the whole name");
        VERIFY_ASSERT_MSG(s.param != NULL || rc == 0, "missing verify param is a failure");
    }
    s.sni = name;
    VERIFY_ASSERT(CJ_TLS_DYN_GetHostName(&s, &d) == name);
    free(name);
}

static void nullArguments(void)
{
    SSL s = {NULL, 0, NULL};
    SSL_CTX c = {NULL};
    int alert = 0;
    VERIFY_ASSERT(CJ_TLS_DYN_GetHostName(NULL, NULL) == NULL);
    VERIFY_ASSERT(CJ_TLS_DYN_SetHostName(NULL, "a", NULL) == 0);
    VERIFY_ASSERT(CJ_TLS_DYN_SetHostName(&s, NULL, NULL) == 0);
    VERIFY_ASSERT(CJ_TLS_DYN_SetHostNameForVerify(NULL, "a", NULL) == 0);
    VERIFY_ASSERT(CJ_TLS_DYN_SetHostNameForVerify(&s, NULL, NULL) == 0);
    VERIFY_ASSERT(CJ_TLS_DYN_ServerEnableSNI(NULL, NULL) == 0);
    VERIFY_ASSERT(CJ_TLS_DYN_ServerEnableSNI(&c, NULL) == 1 && c.cb != NULL);
    VERIFY_ASSERT(c.cb(&s, &alert, NULL) == SSL_TLSEXT_ERR_OK);
}

int main(void)
{
#if defined(NEGATIVE_CONTROL)
    X509_VERIFY_PARAM p = {false, false, 0};
    SSL s = {&p, 0, NULL};
    char* name = (char*)xbuf(4);
    name[0] = name[1] = name[2] = name[3] = 'a';
    (void)CJ_TLS_DYN_SetHostNameForVerify(&s, name, NULL);
    free(name);
#elif defined(FIND_EMPTY_VERIFY)
    X509_VERIFY_PARAM p = {false, false, 0};
    SSL s = {&p, 0, NULL};
    int rc = CJ_TLS_DYN_SetHostNameForVerify(&s, "", NULL);
    VERIFY_ASSERT_MSG(rc != 1 || p.hasIp || p.hasHost, "FIND: success without any bound peer name");
#elif defined(FIND_ABI)
    struct { const char* message; const char* constMessage; } exception = {NULL, NULL}; /* errors.c layout */
    DynMsg callerMsg = {true, NULL};
    SSL s = {NULL, 0, NULL};
    g_symbolMissing = true;
    /* what the 4-argument call from native.cj:144 delivers in the third argument register */
    int rc = CJ_TLS_DYN_SetHostName(&s, "a.example", (DynMsg*)(void*)&exception);
    VERIFY_ASSERT_MSG(rc == 0 || !callerMsg.found, "FIND: failed SNI setup is invisible to the caller");
#elif defined(__CPROVER__)
    scenario(EXT_LEN);
    nullArguments();
#else
    static const size_t edge[] = {0, 1, 2, 63, 64, 253, 254, 255, 256, 257, 4096, 65536};
    nullArguments();
    for (int r = 0; r < 50; r++) {
        for (size_t i = 0; i < sizeof(edge) / sizeof(edge[0]); i++) {
            scenario(edge[i]);
        }
    }
    for (int i = 0; i < 100000; i++) {
        scenario(pick(300));
    }
    puts("hostname: 100000 fuzz + 600 boundary runs ok");
#endif
    return 0;
}
