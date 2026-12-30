/*
 * Direct-source harness: src/stdx/net/tls/native/alpn.c
 *
 *   1. The server list is copied, so the caller's buffer may be freed at once; replacing it and freeing the
 *      ctx neither leaks nor double-frees, whichever allocation or OpenSSL call fails.
 *   2. For arbitrary (also malformed) server and client wire lists, a negotiated protocol lies inside the
 *      stored list, and a failed negotiation leaves *out and *outlen alone and returns ALERT_FATAL.
 *   3. SetClientAlpnProtos maps OpenSSL's inverted result; GetAlpnSelected clears outputs on NULL arguments.
 *
 * Model limits: wire parsing itself is OpenSSL's SSL_select_next_proto, modelled here after the checked
 * version (post CVE-2024-5535). alpn.c does no length-prefix parsing of its own.
 *
 * NEGATIVE_CONTROL: list length taken from the length prefix instead of the buffer: OOB read in the real memcpy.
 * FIND_CLEAR_DANGLING: set_ex_data(NULL) fails on an occupied slot, so AlpnClear leaves a freed pointer there.
 */
#include "ext_ffi_common.h"
#include EXT_FFI_SRC

struct ssl_ctx_st {
    void* ex;
    bool slotReady;
    SSL_CTX_alpn_select_cb_func cb;
};
struct ssl_st {
    SSL_CTX* ctx;
};
static CRYPTO_EX_free* g_freeCb;
static bool g_failClear;

/* RFC 7301 list: non-empty, entries of 1..255 bytes that exactly fill it. */
static bool wireOk(const unsigned char* p, unsigned int len)
{
    unsigned int i = 0;
    while (i < len) {
        unsigned int l = p[i];
        if (l == 0 || l > len - i - 1) {
            return false;
        }
        i += l + 1;
    }
    return len != 0;
}

static bool sameProto(const unsigned char* a, const unsigned char* b)
{
    if (a[0] != b[0]) {
        return false;
    }
    for (unsigned int k = 1; k <= a[0]; k++) {
        if (a[k] != b[k]) {
            return false;
        }
    }
    return true;
}

int DYN_SSL_select_next_proto(unsigned char** out, unsigned char* outlen, const unsigned char* server,
    unsigned int serverLen, const unsigned char* client, unsigned int clientLen, DynMsg* d)
{
    (void)d;
    *out = NULL;
    *outlen = 0;
    if (!wireOk(client, clientLen)) {
        return OPENSSL_NPN_NO_OVERLAP;
    }
    *out = (unsigned char*)client + 1; /* opportunistic default */
    *outlen = client[0];
    unsigned int i = 0;
    while (i < serverLen) {
        unsigned int l = server[i];
        if (l == 0 || l > serverLen - i - 1) {
            return OPENSSL_NPN_NO_OVERLAP;
        }
        for (unsigned int j = 0; j < clientLen; j += (unsigned int)client[j] + 1) {
            if (sameProto(server + i, client + j)) {
                *out = (unsigned char*)server + i + 1;
                *outlen = (unsigned char)l;
                return OPENSSL_NPN_NEGOTIATED;
            }
        }
        i += l + 1;
    }
    return OPENSSL_NPN_NO_OVERLAP;
}

int DYN_SSL_CTX_set_alpn_protos(SSL_CTX* c, const unsigned char* p, unsigned int n, DynMsg* d)
{
    (void)c;
    (void)d;
    return wireOk(p, n) ? 0 : 1; /* 0 means success */
}
void DYN_SSL_get0_alpn_selected(const SSL* s, const unsigned char** p, unsigned int* n, DynMsg* d)
{
    (void)s;
    (void)d;
    *p = NULL;
    *n = 0;
}
int DYN_CRYPTO_get_ex_new_index(
    int c, long l, void* p, CRYPTO_EX_new* n, CRYPTO_EX_dup* u, CRYPTO_EX_free* f, DynMsg* d)
{
    (void)c, (void)l, (void)p, (void)n, (void)u, (void)d;
    if (pick(4) == 0) {
        return -1;
    }
    g_freeCb = f;
    return 1;
}
SSL_CTX* DYN_SSL_get_SSL_CTX(const SSL* s, DynMsg* d)
{
    (void)d;
    return s->ctx;
}
/* CRYPTO_set_ex_data can only fail while growing its stack, so never once the slot exists. */
int DYN_SSL_CTX_set_ex_data(SSL_CTX* c, int i, void* v, DynMsg* d)
{
    (void)i, (void)d;
    if ((!c->slotReady && pick(4) == 0) || (g_failClear && c->ex != NULL)) {
        return 0;
    }
    c->slotReady = true;
    c->ex = v;
    return 1;
}
void* DYN_SSL_CTX_get_ex_data(const SSL_CTX* c, int i, DynMsg* d)
{
    (void)i, (void)d;
    return c->ex;
}
void DYN_SSL_CTX_set_alpn_select_cb(SSL_CTX* c, SSL_CTX_alpn_select_cb_func cb, void* a, DynMsg* d)
{
    (void)a, (void)d;
    c->cb = cb;
}
bool LoadDynFuncForAlpnCallback(DynMsg* d)
{
    (void)d;
    return pick(4) != 0;
}

/* SSL_CTX_free: OpenSSL hands the slot to the registered callback. */
static void ctxFree(SSL_CTX* c)
{
    if (c->ex != NULL) {
        g_freeCb(NULL, c->ex, NULL, 1, 0, NULL);
        c->ex = NULL;
    }
}

static int setServer(SSL_CTX* c, size_t n)
{
    DynMsg d = {true, NULL};
    unsigned char* list = xbuf(n);
    int rc = CJ_TLS_DYN_SetServerAlpnProtos(c, list, (unsigned int)n, &d);
    free(list); /* alpn.c must hold its own copy */
    return rc;
}

static void selectOnce(SSL_CTX* c, const unsigned char* client, size_t m)
{
    static const unsigned char mark = 0;
    SSL ssl = {c};
    const unsigned char* out = &mark;
    unsigned char outlen = 0xEE;
    int r = c->cb(&ssl, &out, &outlen, client, (unsigned int)m, NULL);
    struct AlpnArg* a = c->ex;
    if (r == SSL_TLSEXT_ERR_OK) {
        VERIFY_ASSERT_MSG(a != NULL && outlen >= 1, "negotiation needs a stored list");
        size_t off = (size_t)(out - a->protos);
        VERIFY_ASSERT_MSG(off >= 1 && off <= a->protosLen && outlen <= a->protosLen - off,
            "selected protocol lies inside the stored list");
        VERIFY_ASSERT_MSG(a->protos[off - 1] == outlen, "selected length is its wire prefix");
    } else {
        VERIFY_ASSERT_MSG(out == &mark && outlen == 0xEE, "no selection leaves the outputs alone");
        VERIFY_ASSERT_MSG(r == (a == NULL ? SSL_TLSEXT_ERR_NOACK : SSL_TLSEXT_ERR_ALERT_FATAL), "failure code");
    }
}

static void scenario(size_t n, size_t m)
{
    SSL_CTX c = {NULL, false, NULL};
    int rc = setServer(&c, n);
    VERIFY_ASSERT_MSG(rc == 1 || rc == 0 || rc == -1, "documented results only");
    VERIFY_ASSERT_MSG(rc != 1 || (c.ex != NULL && c.cb != NULL), "success stores list and callback");
    if (pick(2) == 1) {
        (void)setServer(&c, n); /* replace */
    }
    if (c.cb != NULL) {
        /* any length up to m, right-aligned so reading one byte too far leaves the block */
        unsigned char* client = xbuf(m);
        size_t len = pick(2) == 0 ? m : 1 + pick((unsigned)m);
        selectOnce(&c, client + (m - len), len);
        free(client);
    }
    ctxFree(&c);
}

static void clientAndQuery(size_t n)
{
    SSL_CTX c = {NULL, false, NULL};
    SSL ssl = {&c};
    DynMsg d = {true, NULL};
    unsigned char* list = xbuf(n);
    int rc = CJ_TLS_DYN_SetClientAlpnProtocols(&c, list, (unsigned int)n, &d);
    VERIFY_ASSERT_MSG(rc == (wireOk(list, (unsigned int)n) ? 1 : -1), "client result is un-inverted");
    VERIFY_ASSERT(CJ_TLS_DYN_SetClientAlpnProtocols(&c, list, 0, &d) == -1);
    VERIFY_ASSERT(CJ_TLS_DYN_SetServerAlpnProtos(&c, NULL, 1, &d) == -1);
    VERIFY_ASSERT(CJ_TLS_DYN_SetServerAlpnProtos(&c, list, INT_MAX, &d) == -1); /* rejected before the copy */
    const unsigned char* p = list;
    unsigned int len = 7;
    CJ_TLS_DYN_GetAlpnSelected(NULL, &p, &len, &d);
    VERIFY_ASSERT_MSG(p == NULL && len == 0, "NULL stream clears both outputs");
    len = 7;
    CJ_TLS_DYN_GetAlpnSelected(&ssl, NULL, &len, &d);
    VERIFY_ASSERT_MSG(len == 0, "NULL proto still clears len");
    free(list);
}

int main(void)
{
#if defined(NEGATIVE_CONTROL)
    SSL_CTX c = {NULL, false, NULL};
    unsigned char* list = xbuf(3);
    list[0] = 5; /* prefix claims 5 bytes, only 2 follow */
    (void)CJ_TLS_DYN_SetServerAlpnProtos(&c, list, 1u + list[0], NULL);
    ctxFree(&c);
    free(list);
#elif defined(FIND_CLEAR_DANGLING)
    SSL_CTX c = {NULL, true, NULL};
    int rc = -1;
    for (int i = 0; i < 4 && rc != 1; i++) {
        rc = setServer(&c, 2);
    }
    if (rc == 1) {
        g_failClear = true;
        (void)setServer(&c, 2);
        ctxFree(&c); /* frees the block AlpnClear already freed */
    }
#elif defined(__CPROVER__)
    scenario(EXT_LEN, 5);
    clientAndQuery(EXT_LEN);
#else
    static const unsigned char srv[] = {2, 'h', '2', 8, 'h', 't', 't', 'p', '/', '1', '.', '1'};
    static const unsigned char cli[] = {3, 'f', 'o', 'o', 8, 'h', 't', 't', 'p', '/', '1', '.', '1'};
    unsigned ok = 0;
    for (int i = 0; i < 200; i++) {
        SSL_CTX c = {NULL, false, NULL};
        if (CJ_TLS_DYN_SetServerAlpnProtos(&c, srv, sizeof(srv), NULL) == 1) {
            SSL ssl = {&c};
            const unsigned char* out = NULL;
            unsigned char outlen = 0;
            VERIFY_ASSERT(c.cb(&ssl, &out, &outlen, cli, sizeof(cli), NULL) == SSL_TLSEXT_ERR_OK);
            VERIFY_ASSERT(outlen == 8 && memcmp(out, "http/1.1", 8) == 0);
            ok++;
        }
        ctxFree(&c);
    }
    VERIFY_ASSERT(ok > 0);
    static const size_t edge[] = {1, 2, 255, 256, 257, 65535};
    for (size_t i = 0; i < 6; i++) {
        for (size_t j = 0; j < 6; j++) {
            scenario(edge[i], edge[j]);
        }
        clientAndQuery(edge[i]);
    }
    for (int i = 0; i < 100000; i++) {
        scenario(1 + pick(12), 1 + pick(12));
        clientAndQuery(1 + pick(12));
    }
    puts("alpn: 100000 fuzz + 36 boundary pairs ok");
#endif
    return 0;
}
