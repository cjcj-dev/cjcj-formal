/*
 * Direct-source harness for src/stdx/net/tls/native/alpn.c.
 *
 * The protocol list is owned by an SSL_CTX ex_data slot. The stubs follow OpenSSL 3: replacing the value of a slot that is in
 * use cannot fail, first use can (it allocates), and freeing the context hands the slot to the registered free callback.
 *
 * TK_CASE 0 server list, replaced once, then context teardown (TK_LEN bytes)   1 selection callback   2 client list, selected protocol
 */
#include "tls_common.h"
#include "opensslSymbols.h"
#define malloc tk_malloc
#ifdef NEGATIVE_CONTROL
#define free(p) ((void)(p)) /* production code with its AlpnArg cleanup removed */
#else
#define free tk_free
#endif
#include TK_SRC
#undef malloc
#undef free

struct ssl_ctx_st { void* slot; SSL_CTX_alpn_select_cb_func select; const unsigned char* client; unsigned clientLen; };
struct ssl_st { SSL_CTX* ctx; const unsigned char* selected; unsigned selectedLen; };
static DynMsg g_msg = {true, NULL};
static CRYPTO_EX_free* g_exFree; /* registered once per process, like the index */
static int g_choice;
#define EX_INDEX 7
#define BLOCK 8

int DYN_CRYPTO_get_ex_new_index(int cls, long argl, void* argp, CRYPTO_EX_new* n, CRYPTO_EX_dup* d, CRYPTO_EX_free* f, DynMsg* m)
{
    (void)argl; (void)argp; (void)m;
    VERIFY_ASSERT_MSG(g_exFree == NULL, "the index is allocated once");
    VERIFY_ASSERT(cls == CRYPTO_EX_INDEX_SSL_CTX && n == NULL && d == NULL && f == AlpnFreeCallback && g_locked == 1);
    if (tk_fail()) {
        return -1;
    }
    g_exFree = f;
    return EX_INDEX;
}
void* DYN_SSL_CTX_get_ex_data(const SSL_CTX* c, int i, DynMsg* m) { (void)m; VERIFY_ASSERT(c != NULL && i == EX_INDEX); return c->slot; }
int DYN_SSL_CTX_set_ex_data(SSL_CTX* c, int i, void* p, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT(c != NULL && i == EX_INDEX);
#ifdef FIND_CLEAR_DANGLING
    bool canFail = true;
#else
    bool canFail = c->slot == NULL;
#endif
    if (canFail && tk_fail()) {
        return 0;
    }
    c->slot = p;
    return 1;
}
SSL_CTX* DYN_SSL_get_SSL_CTX(const SSL* s, DynMsg* m) { (void)m; VERIFY_ASSERT(s != NULL); return s->ctx; }
void DYN_SSL_CTX_set_alpn_select_cb(SSL_CTX* c, SSL_CTX_alpn_select_cb_func f, void* arg, DynMsg* m) { (void)m; VERIFY_ASSERT(arg == NULL); c->select = f; }
bool LoadDynFuncForAlpnCallback(DynMsg* m)
{
    if (tk_fail()) {
        m->found = false;
        return false;
    }
    return true;
}
/* 0 is success and 1 is failure, unlike most of OpenSSL */
int DYN_SSL_CTX_set_alpn_protos(SSL_CTX* c, const unsigned char* p, unsigned n, DynMsg* m)
{
    (void)m;
    TK_READABLE(p, n);
    if (tk_fail()) {
        return 1;
    }
    c->client = p;
    c->clientLen = n;
    return 0;
}
void DYN_SSL_get0_alpn_selected(const SSL* s, const unsigned char** p, unsigned* n, DynMsg* m) { (void)m; *p = s->selected; *n = s->selectedLen; }
int DYN_SSL_select_next_proto(unsigned char** out, unsigned char* outLen, const unsigned char* server, unsigned serverLen,
    const unsigned char* client, unsigned clientLen, DynMsg* m)
{
    (void)m;
    TK_READABLE(server, serverLen);
    TK_READABLE(client, clientLen);
    g_choice = (int)pick(3);
    if (g_choice == OPENSSL_NPN_UNSUPPORTED) {
        *out = NULL;
        *outLen = 0;
    } else {
        /* no overlap: OpenSSL points at the client's first protocol, which must not be used */
        *out = (unsigned char*)(g_choice == OPENSSL_NPN_NEGOTIATED ? server : client) + 1;
        *outLen = 1;
    }
    return g_choice;
}

static void ctx_free(SSL_CTX* c)
{
    if (g_exFree != NULL) {
        AlpnFreeCallback(c, c->slot, NULL, EX_INDEX, 0, NULL); /* is g_exFree, asserted at registration */
    }
    c->slot = NULL;
}

static bool set_server(SSL_CTX* c, const unsigned char* list, unsigned n)
{
    g_msg.found = true;
    int rc = CJ_TLS_DYN_SetServerAlpnProtos(c, list, n, &g_msg);
    VERIFY_ASSERT_MSG(g_locked == 0, "the lock is released on every path");
    VERIFY_ASSERT(rc == 1 || rc == 0 || rc == -1);
    if (rc == 1) {
        const struct AlpnArg* a = c->slot;
        VERIFY_ASSERT_MSG(n > 0 && a != NULL && a->protosLen == n && a->protos != list, "the context owns a copy");
        unsigned i = pick(BLOCK);
        VERIFY_ASSERT_MSG(i >= n || a->protos[i] == list[i], "the copy is exact");
        VERIFY_ASSERT_MSG(c->select == AlpnSelectCallback, "success installs the selection callback");
    }
    return rc == 1;
}

static void run_server(unsigned n)
{
    TK_START();
    SSL_CTX c = {NULL, NULL, NULL, 0};
    unsigned char* block = xalloc(BLOCK);
    tk_fill(block, BLOCK);
    bool first = set_server(&c, block + (BLOCK - n), n);
    bool second = set_server(&c, block + (BLOCK - n), n); /* replaces and frees the first list */
    VERIFY_ASSERT(n > 0 || (!first && !second));
    void* before = c.slot;
    VERIFY_ASSERT(CJ_TLS_DYN_SetServerAlpnProtos(NULL, block, 1, &g_msg) == -1 && CJ_TLS_DYN_SetServerAlpnProtos(&c, NULL, 1, &g_msg) == -1);
    VERIFY_ASSERT_MSG(CJ_TLS_DYN_SetServerAlpnProtos(&c, block, INT_MAX, &g_msg) == -1 &&
        CJ_TLS_DYN_SetServerAlpnProtos(&c, block, UINT_MAX, &g_msg) == -1 && c.slot == before, "an oversized length is refused before any read");
    free(block);
    ctx_free(&c);
    expect_clean();
}

static void run_select(unsigned n)
{
    TK_START();
    SSL_CTX c = {NULL, NULL, NULL, 0};
    SSL s = {&c, NULL, 0};
    unsigned char list[2] = {1, 'x'};
    unsigned char* client = xalloc(BLOCK);
    tk_fill(client, BLOCK);
    const unsigned char* out = NULL;
    unsigned char outLen = 0x5a;
    VERIFY_ASSERT_MSG(AlpnSelectCallback(&s, &out, &outLen, client + (BLOCK - n), n, NULL) == SSL_TLSEXT_ERR_NOACK && out == NULL && outLen == 0x5a,
        "without a server list the handshake goes on without ALPN");
    if (set_server(&c, list, 2)) {
        int rc = AlpnSelectCallback(&s, &out, &outLen, client + (BLOCK - n), n, NULL);
        if (g_choice == OPENSSL_NPN_NEGOTIATED) {
            const struct AlpnArg* a = c.slot;
            VERIFY_ASSERT_MSG(rc == SSL_TLSEXT_ERR_OK && out == a->protos + 1 && outLen == 1 && *out == 'x', "the match comes from the context's list");
        } else {
            VERIFY_ASSERT_MSG(rc == SSL_TLSEXT_ERR_ALERT_FATAL && out == NULL && outLen == 0x5a, "no match ends the handshake and leaves the output alone");
        }
    }
    free(client);
    ctx_free(&c);
    expect_clean();
}

static void run_client(unsigned n)
{
    TK_START();
    SSL_CTX c = {NULL, NULL, NULL, 0};
    unsigned char* block = xalloc(BLOCK);
    tk_fill(block, BLOCK);
    const unsigned char* list = block + (BLOCK - n);
    int rc = CJ_TLS_DYN_SetClientAlpnProtocols(&c, list, n, &g_msg);
    VERIFY_ASSERT_MSG(rc == (c.client != NULL ? 1 : -1) && (rc != 1 || (c.client == list && c.clientLen == n)), "OpenSSL's inverted result is translated");
    VERIFY_ASSERT(n > 0 || rc == -1);
    VERIFY_ASSERT(CJ_TLS_DYN_SetClientAlpnProtocols(NULL, list, 1, &g_msg) == -1 && CJ_TLS_DYN_SetClientAlpnProtocols(&c, NULL, 1, &g_msg) == -1);

    SSL s = {&c, block, 3};
    const unsigned char* p = block;
    unsigned len = 9;
    CJ_TLS_DYN_GetAlpnSelected(&s, &p, &len, &g_msg);
    VERIFY_ASSERT(p == block && len == 3);
    CJ_TLS_DYN_GetAlpnSelected(NULL, &p, &len, &g_msg);
    VERIFY_ASSERT_MSG(p == NULL && len == 0, "a missing argument clears the outputs that exist");
    p = block;
    len = 9;
    CJ_TLS_DYN_GetAlpnSelected(&s, NULL, &len, &g_msg);
    CJ_TLS_DYN_GetAlpnSelected(&s, &p, NULL, &g_msg);
    VERIFY_ASSERT(p == NULL && len == 0);
    CJ_TLS_DYN_GetAlpnSelected(&s, NULL, NULL, &g_msg);
    free(block);
    expect_clean();
}

#ifdef __CPROVER__
int main(void)
{
#if TK_CASE == 0
    run_server(TK_LEN);
#elif TK_CASE == 1
    run_select(TK_LEN);
#else
    run_client(TK_LEN);
#endif
    TK_REACHED();
    return 0;
}
#else
static void run_all(void)
{
    run_server(pick(BLOCK + 1));
    run_select(pick(BLOCK + 1));
    run_client(pick(BLOCK + 1));
}
int main(void)
{
    g_failMask = ~0ULL << 2; /* the lists are allocated, then the index is refused; it is cached after the first success */
    run_server(2);
    VERIFY_ASSERT(g_exFree == NULL);
    tk_fuzz();
    return 0;
}
#endif
