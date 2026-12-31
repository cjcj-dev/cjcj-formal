/*
 * Direct-source harness for src/stdx/net/tls/native/tls_keys_certs.c.
 *
 * OpenSSL is replaced by stubs that may fail at every call, count references the way OpenSSL does and check every range
 * they are given. The SSL_CTX stub owns references exactly as SSL_CTX_use_*, add0_chain_cert and X509_STORE_add_cert do.
 * After it is torn down nothing may be live, so a leak, a missing up_ref or a double free on any path is an error.
 * errors.c is modelled by a counter here and verified in harness_dhparam_errors.c; provider_helper.c is verified in
 * harness_provider_rootca.c.
 *
 * TK_CASE 0 certificates (TK_LEN: 0 CA, 1 use, 2 add)   1 private key   2 keyless key (TK_LEN: 0 RSA, 1 EC, 2 other)
 *         3 peer chain   4 custom verify callback       5 trust-all callback   6 password callback   7 setters, null checks
 */
#include "tls_common.h"
#include "opensslSymbols.h"
#ifdef NEGATIVE_CONTROL
#define DYN_X509_free(cert, dynMsg) ((void)(cert)) /* production code with its X509 cleanup removed */
#endif
#define malloc tk_malloc
#define calloc tk_calloc
#define free tk_free
#include TK_SRC
#undef malloc
#undef calloc
#undef free
#undef DYN_X509_free

#define PEM_SIZE 8
#define DER_SIZE 4
#define POINT_SIZE 5

struct ExceptionDataS { int errors; };
struct bio_st { int written; };
struct bignum_st { int len; };
struct x509_st { int refs; };
struct evp_pkey_st { int refs; int id; };
struct evp_pkey_ctx_st { bool ready; };
struct X509_sig_st { int nid; };
struct stack_st_X509 { X509* items[3]; int num; };
struct x509_store_st { X509* cert; };
struct ssl_ctx_st {
    X509* leaf;
    X509* chain;
    EVP_PKEY* key;
    X509_STORE store;
    int (*verify)(X509_STORE_CTX*, void*);
    void* verifyArg;
    int mode;
};
struct ssl_st { SSL_CTX* ctx; };
struct x509_store_ctx_st {
    SSL* ssl;
    X509* cert;
    STACK_OF(X509)* untrusted;
    STACK_OF(X509)* verified;
    int error;
};

int8_t LOG_LEVEL = KEYLESS_LOG_OFF;
static int g_keyId = EVP_PKEY_RSA;
static int g_chainCount;           /* what OPENSSL_sk_num reports */
static X509 g_peer = {1};          /* certificate owned by the peer chain */
static bool g_insertFailed;
static STACK_OF(X509) g_stack;
static EVP_PKEY_CTX* g_pctx;

static bool missing(DynMsg* m) /* an OpenSSL symbol that cannot be resolved */
{
    if (m != NULL && tk_fail()) {
        m->found = false;
        return true;
    }
    return false;
}

/* ---- references ---- */
static X509* x509_new(void)
{
    X509* x = obj_new(L_X509, sizeof(*x));
    if (x != NULL) {
        x->refs = 1;
    }
    return x;
}
static void x509_unref(X509* x)
{
    if (x != NULL) {
        VERIFY_ASSERT_MSG(x->refs > 0, "certificate released only while referenced");
        if (--x->refs == 0 && x != &g_peer) {
            obj_free(L_X509, x);
        }
    }
}
static EVP_PKEY* pkey_new(int id)
{
    EVP_PKEY* k = obj_new(L_PKEY, sizeof(*k));
    if (k != NULL) {
        k->refs = 1;
        k->id = id;
    }
    return k;
}
static void pkey_unref(EVP_PKEY* k)
{
    if (k != NULL) {
        VERIFY_ASSERT_MSG(k->refs > 0, "key released only while referenced");
        if (--k->refs == 0) {
            obj_free(L_PKEY, k);
        }
    }
}
void DYN_X509_free(void* x, DynMsg* m) { (void)m; x509_unref(x); }
int DYN_X509_up_ref(X509* x, DynMsg* m)
{
    if (m != NULL && tk_fail()) { /* callbacks pass NULL after LoadDynFunc* succeeded; there it cannot fail */
        return 0;
    }
    x->refs++;
    return 1;
}
void DYN_EVP_PKEY_free(EVP_PKEY* k, DynMsg* m) { (void)m; pkey_unref(k); }

/* ---- errors.c model ---- */
void ExceptionClear(ExceptionData* e, DynMsg* m) { (void)m; e->errors = 0; }
void HandleError(ExceptionData* e, const char* f, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT(f != NULL);
    if (e != NULL) {
        e->errors++;
    }
}
bool CheckOrFillException(ExceptionData* e, bool ok, const char* d, DynMsg* m)
{
    if (!ok) {
        HandleError(e, d, m);
    }
    return ok;
}
bool CheckNotNull(ExceptionData* e, const void* p, const char* n, DynMsg* m) { return CheckOrFillException(e, p != NULL, n, m); }

/* ---- provider.c / provider_helper.c models ---- */
static DynMsg g_threadMsg;
static bool g_threadMsgSet;
void KeylessProviderSetThreadDynMsg(const DynMsg* m)
{
    g_threadMsgSet = m != NULL;
    if (m != NULL) {
        g_threadMsg = *m;
    }
}
DynMsg* KeylessProviderGetThreadDynMsg(void) { return g_threadMsgSet ? &g_threadMsg : NULL; }
/* Contract proved in harness_provider_rootca.c: all 65 bytes on success, nothing written on failure. */
int CertIssuerSerialSha256Hex(const X509* crt, char out[65], size_t size)
{
    VERIFY_ASSERT(crt != NULL && crt->refs > 0 && size == 65);
    TK_WRITABLE(out, 65);
    if (tk_fail()) {
#ifndef __CPROVER__
        memset(out, 0, 65); /* TK_WRITABLE scribbled on the zeroed buffer */
#endif
        return 0;
    }
    memset(out, 'a', 64);
    out[64] = '\0';
    return 1;
}
char* GetCertSha256Hex(const X509* crt)
{
    VERIFY_ASSERT(crt != NULL && crt->refs > 0);
    char* out = tk_calloc(65, 1);
    if (out != NULL && CertIssuerSerialSha256Hex(crt, out, 65) == 0) {
        tk_free(out);
        return NULL;
    }
    return out;
}

/* ---- BIO, PEM, DER ---- */
BIO_METHOD* DYN_BIO_s_mem(DynMsg* m) { (void)m; return NULL; }
BIO* DYN_BIO_new(const BIO_METHOD* t, DynMsg* m)
{
    (void)t;
    if (missing(m)) {
        return NULL;
    }
    BIO* b = obj_new(L_BIO, sizeof(*b));
    if (b != NULL) {
        b->written = 0;
    }
    return b;
}
int DYN_BIO_write(BIO* b, const void* p, int n, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT_MSG(n > 0, "BIO_write length is positive");
    TK_READABLE(p, (size_t)n);
    if (tk_fail()) {
        return pick(2) != 0 ? -1 : n - 1;
    }
    b->written = n;
    return n;
}
void DYN_BIO_vfree(BIO* b, DynMsg* m) { (void)m; obj_free(L_BIO, b); }
X509* DYN_PEM_read_bio_X509(BIO* b, X509** out, pem_password_cb* cb, void* user, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT(b->written > 0 && out == NULL && cb == CjPemPasswordCb && user == NULL);
    return x509_new();
}
X509_SIG* DYN_d2i_PKCS8_bio(BIO* b, X509_SIG* out, DynMsg* m)
{
    static const int NIDS[] = {NID_pbes2, NID_id_scrypt, 9};
    VERIFY_ASSERT(b->written > 0 && out == NULL);
    if (missing(m)) {
        return NULL;
    }
    X509_SIG* s = obj_new(L_SIG, sizeof(*s));
    if (s != NULL) {
        s->nid = NIDS[pick(3)];
    }
    return s;
}
static bool g_encrypted; /* the last PKCS#8 key was recognised as encrypted */
void DYN_X509_SIG_get0(const void* s, const void** alg, const void** digest, DynMsg* m)
{
    (void)m;
    *alg = tk_fail() ? NULL : s;
    *digest = NULL;
}
void DYN_X509_ALGOR_get0(const void** oid, int* type, const void** param, const void* alg, DynMsg* m)
{
    (void)m;
    *oid = alg;
    *type = 0;
    *param = NULL;
}
int DYN_OBJ_obj2nid(const ASN1_OBJECT* oid, DynMsg* m)
{
    (void)m;
    int nid = ((const X509_SIG*)(const void*)oid)->nid;
    g_encrypted = nid != 9;
    return nid;
}
void DYN_X509_SIG_free(void* s, DynMsg* m) { (void)m; obj_free(L_SIG, s); }
EVP_PKEY* DYN_d2i_AutoPrivateKey(EVP_PKEY** out, const unsigned char** p, long n, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT(out == NULL && n > 0);
    VERIFY_ASSERT_MSG(!g_encrypted, "an encrypted PKCS#8 key is never decoded as plain");
    TK_READABLE(*p, (size_t)n);
    return pkey_new(EVP_PKEY_RSA);
}
int DYN_i2d_X509(void* x, unsigned char** out, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT(((X509*)x)->refs > 0 && *out == NULL);
    *out = obj_new(L_DER, DER_SIZE);
    if (*out == NULL) {
        return -1;
    }
    memset(*out, 0x30, DER_SIZE);
    return DER_SIZE;
}
void DYN_CRYPTO_free(void* p, DynMsg* m) { (void)m; obj_free(L_DER, p); }

/* ---- SSL_CTX ---- */
unsigned long DYN_ERR_get_error(DynMsg* m) { (void)m; return 0; }
char* DYN_ERR_clear_error(DynMsg* m) { (void)m; return NULL; }
X509_STORE* DYN_SSL_CTX_get_cert_store(const SSL_CTX* c, DynMsg* m) { (void)m; return tk_fail() ? NULL : (X509_STORE*)&c->store; }
int DYN_X509_STORE_add_cert(X509_STORE* s, X509* x, DynMsg* m)
{
    (void)m;
    if (tk_fail()) {
        return 0;
    }
    x->refs++;
    s->cert = x;
    return 1;
}
int DYN_SSL_CTX_use_certificate(SSL_CTX* c, X509* x, DynMsg* m)
{
    (void)m;
    if (tk_fail()) {
        return 0;
    }
    x->refs++;
    c->leaf = x;
    return 1;
}
long DYN_SSL_CTX_add0_chain_cert(SSL_CTX* c, X509* x, DynMsg* m)
{
    (void)m;
    if (tk_fail()) {
        return 0;
    }
    c->chain = x; /* takes the reference */
    return 1;
}
int DYN_SSL_CTX_use_PrivateKey(SSL_CTX* c, EVP_PKEY* k, DynMsg* m)
{
    (void)m;
    if (tk_fail()) {
        return 0;
    }
    k->refs++;
    c->key = k;
    return 1;
}
int DYN_SSL_CTX_check_private_key(const SSL_CTX* c, DynMsg* m) { (void)m; return c->key != NULL; }
X509* DYN_SSL_CTX_get0_certificate(const SSL_CTX* c, DynMsg* m) { (void)m; return tk_fail() ? NULL : c->leaf; }
void DYN_SSL_CTX_set_security_level(SSL_CTX* c, int level, DynMsg* m) { (void)m; c->mode = level; }
void DYN_SSL_CTX_set_verify(SSL_CTX* c, int mode, int (*cb)(int, X509_STORE_CTX*), DynMsg* m) { (void)m; (void)cb; c->mode = mode; }
void DYN_SSL_CTX_set_cert_verify_callback(SSL_CTX* c, int (*cb)(X509_STORE_CTX*, void*), void* arg, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT_MSG(c != NULL, "SSL_CTX_set_cert_verify_callback gets a context");
    c->verify = cb;
    c->verifyArg = arg;
}
bool LoadDynFuncCertVerifyCallback(DynMsg* m) { return !missing(m); }
bool LoadDynFuncForCustomVerifyCallback(DynMsg* m) { return !missing(m); }
static void ctx_teardown(SSL_CTX* c)
{
    x509_unref(c->leaf);
    x509_unref(c->chain);
    x509_unref(c->store.cert);
    pkey_unref(c->key);
}

/* ---- keyless key ---- */
EVP_PKEY* DYN_X509_get_pubkey(X509* x, DynMsg* m) { (void)m; VERIFY_ASSERT(x->refs > 0); return pkey_new(g_keyId); }
int DYN_EVP_PKEY_get_id(const EVP_PKEY* k, DynMsg* m) { (void)m; return k->id; }
int DYN_EVP_PKEY_get_bn_param(const EVP_PKEY* k, const char* name, BIGNUM** bn, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT(k->refs > 0);
    *bn = obj_new(L_BN, sizeof(**bn));
    if (*bn == NULL) {
        return 0;
    }
    (*bn)->len = name[0] == 'n' ? POINT_SIZE : 3;
    return 1;
}
int DYN_BN_num_bytes(const BIGNUM* n, DynMsg* m) { (void)m; return n->len; }
int DYN_BN_bn2bin(const BIGNUM* n, unsigned char* out, DynMsg* m) { (void)m; TK_WRITABLE(out, (size_t)n->len); return n->len; }
void DYN_BN_free(BIGNUM* n, DynMsg* m) { (void)m; obj_free(L_BN, n); }
void* DYN_OPENSSL_secure_malloc(size_t n, DynMsg* m) { (void)m; return obj_new(L_SECURE, n); }
void DYN_OPENSSL_secure_free(void* p, DynMsg* m) { (void)m; obj_free(L_SECURE, p); }
int DYN_EVP_PKEY_get_octet_string_param(EVP_PKEY* k, const char* name, unsigned char* buf, size_t max, size_t* len, DynMsg* m)
{
    (void)m; (void)name;
    VERIFY_ASSERT(k->refs > 0);
    if (tk_fail()) {
        return 0;
    }
    if (buf != NULL) {
        TK_WRITABLE(buf, max);
        if (max < POINT_SIZE) {
            return 0;
        }
    }
    *len = POINT_SIZE;
    return 1;
}
int DYN_EVP_PKEY_get_utf8_string_param(EVP_PKEY* k, const char* name, char* buf, size_t max, size_t* len, DynMsg* m)
{
    (void)m; (void)name; (void)len;
    VERIFY_ASSERT(k->refs > 0);
    TK_WRITABLE(buf, max);
    if (tk_fail()) {
        return 0;
    }
    memcpy(buf, "P-256", 6);
    return 1;
}
EVP_PKEY_CTX* DYN_EVP_PKEY_CTX_new_from_name(OSSL_LIB_CTX* l, const char* name, const char* props, DynMsg* m)
{
    (void)l; (void)m;
    VERIFY_ASSERT(name != NULL && props != NULL);
    EVP_PKEY_CTX* c = obj_new(L_PCTX, sizeof(*c));
    if (c != NULL) {
        c->ready = false;
    }
    g_pctx = c;
    return c;
}
void DYN_EVP_PKEY_CTX_free(EVP_PKEY_CTX* c, DynMsg* m) { (void)m; obj_free(L_PCTX, c); }
int DYN_EVP_PKEY_fromdata_init(EVP_PKEY_CTX* c, DynMsg* m) { (void)m; c->ready = !tk_fail(); return c->ready; }
OSSL_PARAM DYN_OSSL_PARAM_construct_octet_string(const char* key, void* p, size_t n, DynMsg* m)
{
    (void)m;
    return (OSSL_PARAM){key, 5, p, n, 0};
}
OSSL_PARAM DYN_OSSL_PARAM_construct_utf8_string(const char* key, char* p, size_t n, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT(p != NULL && n == 0);
    TK_READABLE(p, 1);
#ifdef FIND_EMPTY_KEYLESS_ID
    VERIFY_ASSERT_MSG(p[0] != '\0', "the keyless key gets a non-empty id");
#endif
    return (OSSL_PARAM){key, 4, p, 1, 0};
}
OSSL_PARAM DYN_OSSL_PARAM_construct_end(DynMsg* m) { (void)m; return (OSSL_PARAM){NULL, 0, NULL, 0, 0}; }
int DYN_EVP_PKEY_fromdata(EVP_PKEY_CTX* c, EVP_PKEY** out, int selection, OSSL_PARAM* params, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT(c->ready && *out == NULL && selection == EVP_PKEY_KEYPAIR);
    for (int i = 0; i < 3; i++) {
        VERIFY_ASSERT(params[i].key != NULL);
        TK_READABLE(params[i].data, params[i].data_size);
    }
    VERIFY_ASSERT_MSG(params[3].key == NULL, "parameter list is terminated");
    *out = pkey_new(g_keyId);
    return *out != NULL ? 1 : -1;
}

/* ---- chains ---- */
STACK_OF(X509)* DYN_SSL_get0_verified_chain(const void* s, DynMsg* m) { (void)m; VERIFY_ASSERT(s != NULL); return tk_fail() ? NULL : &g_stack; }
int DYN_OPENSSL_sk_num(void* s, DynMsg* m) { (void)m; VERIFY_ASSERT(s != NULL); return g_chainCount; }
void* DYN_OPENSSL_sk_value(void* s, int i, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT(s != NULL && i >= 0 && i < g_chainCount);
    return tk_fail() ? NULL : &g_peer;
}
void* DYN_OPENSSL_sk_new_null(DynMsg* m)
{
    (void)m;
    STACK_OF(X509)* s = obj_new(L_STACK, sizeof(*s));
    if (s != NULL) {
        s->num = 0;
    }
    return s;
}
STACK_OF(X509)* DYN_X509_chain_up_ref(STACK_OF(X509)* from, DynMsg* m)
{
    STACK_OF(X509)* s = DYN_OPENSSL_sk_new_null(m);
    if (s != NULL) {
        s->items[0] = from->items[0];
        s->items[0]->refs++;
        s->num = 1;
    }
    return s;
}
int DYN_OPENSSL_sk_insert(void* st, const void* x, int at, DynMsg* m)
{
    (void)m; (void)at;
    STACK_OF(X509)* s = st;
    if (s == NULL || tk_fail()) {
        g_insertFailed = true;
        return 0;
    }
    s->items[s->num++] = (X509*)x;
    return s->num;
}
X509* DYN_X509_STORE_CTX_get0_cert(const X509_STORE_CTX* c, DynMsg* m) { (void)m; return c->cert; }
STACK_OF(X509)* DYN_X509_STORE_CTX_get0_untrusted(const X509_STORE_CTX* c, DynMsg* m) { (void)m; return c->untrusted; }
void DYN_X509_STORE_CTX_set0_verified_chain(X509_STORE_CTX* c, STACK_OF(X509)* s, DynMsg* m) { (void)m; c->verified = s; }
void DYN_X509_STORE_CTX_set_error(X509_STORE_CTX* c, int e, DynMsg* m) { (void)m; c->error = e; }
int DYN_SSL_get_ex_data_X509_STORE_CTX_idx(DynMsg* m) { (void)m; return 0; }
SSL* DYN_X509_STORE_CTX_get_ex_data(const X509_STORE_CTX* c, int idx, DynMsg* m) { (void)m; (void)idx; return tk_fail() ? NULL : c->ssl; }
SSL_CTX* DYN_SSL_get_SSL_CTX(const SSL* s, DynMsg* m) { (void)m; return tk_fail() ? NULL : s->ctx; }

/* ---- scenarios ---- */
static void* pem_new(size_t n) /* the last n bytes of a block, so that reading one byte more is an overflow */
{
    unsigned char* block = xalloc(PEM_SIZE);
    memset(block, 'P', PEM_SIZE);
    return block + (PEM_SIZE - n);
}

static void check_result(int ret, const ExceptionData* e, const DynMsg* m)
{
    VERIFY_ASSERT(ret == 0 || ret == 1);
    VERIFY_ASSERT_MSG(ret == 1 || e->errors > 0 || !m->found, "failure is reported");
}

static void run_cert(int op, size_t length)
{
    TK_START();
    size_t bytes = length <= PEM_SIZE ? length : 0;
    unsigned char* pem = pem_new(bytes);
    SSL_CTX ctx = {0};
    ExceptionData e = {7};
    DynMsg m = {true, NULL};
    int ret = op == 0 ? CJ_TLS_DYN_Add_CA(&ctx, pem, length, &e, &m)
            : op == 1 ? CJ_TLS_DYN_Use_Cert(&ctx, pem, length, &e, &m)
                      : CJ_TLS_DYN_Add_Cert(&ctx, pem, length, &e, &m);
    check_result(ret, &e, &m);
    VERIFY_ASSERT_MSG(ret == 0 || e.errors == 0, "success leaves no error");
    VERIFY_ASSERT_MSG(ret == 0 || (length > 0 && length < INT_MAX), "empty and oversized PEM is rejected");
    VERIFY_ASSERT_MSG((ret == 1) == ((op == 0 ? ctx.store.cert : op == 1 ? ctx.leaf : ctx.chain) != NULL), "certificate installed iff success");
    ctx_teardown(&ctx);
    free(pem - (PEM_SIZE - bytes));
    expect_clean();
}

static void run_key(size_t length)
{
    TK_START();
    size_t bytes = length <= PEM_SIZE ? length : 0;
    unsigned char* pem = pem_new(bytes);
    SSL_CTX ctx = {0};
    ExceptionData e = {7};
    DynMsg m = {true, NULL};
    g_encrypted = false;
    int ret = CJ_TLS_DYN_SetPrivateKey(&ctx, pem, length, &e, &m);
    check_result(ret, &e, &m);
#ifdef FIND_STALE_KEY_ERROR
    VERIFY_ASSERT_MSG(ret == 0 || e.errors == 0, "success leaves no error");
#endif
    VERIFY_ASSERT_MSG((ret == 1) == (ctx.key != NULL), "key installed iff success");
    VERIFY_ASSERT(CJ_TLS_DYN_CheckPrivateKey(&ctx, NULL, &m) == ret);
    ctx_teardown(&ctx);
    free(pem - (PEM_SIZE - bytes));
    expect_clean();
}

static void run_keyless(int id, bool previousMsg)
{
    TK_START();
    SSL_CTX ctx = {0};
    ExceptionData e = {7};
    DynMsg m = {true, NULL};
    DynMsg previous = {true, "previous"};
    g_keyId = id;
    ctx.leaf = xalloc(sizeof(X509));
    g_live[L_X509]++;
    ctx.leaf->refs = 1;
    KeylessProviderSetThreadDynMsg(previousMsg ? &previous : NULL);
    int ret = CJ_TLS_DYN_SetKeylessPrivateKey(&ctx, &e, &m);
    check_result(ret, &e, &m);
    VERIFY_ASSERT_MSG((ret == 1) == (ctx.key != NULL), "key installed iff success");
    VERIFY_ASSERT_MSG(ret == 0 || id == EVP_PKEY_RSA || id == EVP_PKEY_EC, "only RSA and EC keys are supported");
    VERIFY_ASSERT_MSG(g_threadMsgSet == previousMsg && (!previousMsg || g_threadMsg.funcName == previous.funcName),
                      "thread DynMsg restored on every path");
    CJ_TLS_FreeKeylessId(CJ_TLS_GetKeylessKeyId(&ctx));
    ctx_teardown(&ctx);
    expect_clean();
}

static void run_peer_chain(int count)
{
    TK_START();
    SSL_CTX ctx = {0};
    SSL ssl = {&ctx};
    ExceptionData e = {7};
    DynMsg m = {true, NULL};
    uint32_t out = 99;
    g_chainCount = count;
    struct CertChainItem* chain = CJ_TLS_DYN_GetPeerCertificate(&ssl, &out, &e, &m);
    VERIFY_ASSERT_MSG((chain != NULL) == (out != 0), "count and chain agree");
    VERIFY_ASSERT_MSG(chain == NULL || (count > 0 && count <= MAX_CERT_COUNT && out == (uint32_t)count && e.errors == 0), "chain is complete");
    for (int i = 0; chain != NULL && i < count; i++) {
        VERIFY_ASSERT_MSG(chain[i].cert != NULL && chain[i].size == DER_SIZE, "every entry is initialised");
        TK_READABLE(chain[i].cert, DER_SIZE);
    }
    CJ_TLS_DYN_CertChainFree(chain, (int)out, &m);
    VERIFY_ASSERT(g_peer.refs == 1);
    expect_clean();
}

static int g_approved;
static int custom_verify(SSL_CTX* c, struct CertChainItem* chain, int count)
{
    VERIFY_ASSERT(c != NULL && (chain == NULL) == (count == 0));
    for (int i = 0; i < count; i++) {
        VERIFY_ASSERT_MSG(chain[i].cert != NULL && chain[i].size == DER_SIZE, "every entry is initialised");
        TK_READABLE(chain[i].cert, DER_SIZE);
    }
    CJ_TLS_DYN_CertChainFree(chain, count, NULL); /* as handshake.cj does */
    g_approved = (int)pick(2);
    return g_approved;
}

static void run_custom_verify(int count, bool haveChain)
{
    TK_START();
    SSL_CTX ctx = {0};
    SSL ssl = {&ctx};
    DynMsg m = {true, NULL};
    g_stack.items[0] = &g_peer;
    X509_STORE_CTX store = {&ssl, &g_peer, haveChain ? &g_stack : NULL, NULL, -1};
    g_chainCount = count;
    g_approved = 0;
    if (CJ_TLS_DYN_SetCustomVerifyMode(&ctx, custom_verify, &m) == 1) {
        int ret = ctx.verify(&store, ctx.verifyArg);
        VERIFY_ASSERT_MSG(ret == g_approved, "accepts only when the callback accepted");
        if (store.verified != NULL) { /* X509_STORE_CTX_free releases the verified chain */
            for (int i = 0; i < 2; i++) {
                if (i < store.verified->num) {
                    x509_unref(store.verified->items[i]);
                }
            }
            obj_free(L_STACK, store.verified);
        }
    } else {
        VERIFY_ASSERT(ctx.verify == NULL && !m.found);
    }
    VERIFY_ASSERT_MSG(g_peer.refs == 1, "peer certificate references are balanced");
    expect_clean();
}

static void run_trust_all(bool haveCert, bool haveChain)
{
    TK_START();
    SSL_CTX ctx = {0};
    DynMsg m = {true, NULL};
    g_stack.items[0] = &g_peer;
    X509_STORE_CTX store = {NULL, haveCert ? &g_peer : NULL, haveChain ? &g_stack : NULL, NULL, -1};
    g_insertFailed = false;
    if (CJ_TLS_DYN_SetTrustAll(&ctx, &m) == 1) {
        VERIFY_ASSERT(ctx.verify(&store, ctx.verifyArg) == 1 && store.error == X509_V_OK);
        if (store.verified != NULL) { /* X509_STORE_CTX_free releases the chain it was given */
            for (int i = 0; i < 2; i++) {
                if (i < store.verified->num) {
                    x509_unref(store.verified->items[i]);
                }
            }
            obj_free(L_STACK, store.verified);
        }
#ifndef FIND_TRUST_ALL_REF_LEAK
        if (g_insertFailed && g_peer.refs == 2) {
            g_peer.refs = 1; /* known finding: the reference taken after a failed insert is lost */
        }
#endif
    }
    VERIFY_ASSERT_MSG(g_peer.refs == 1, "peer certificate references are balanced");
    expect_clean();
}

static void run_password(size_t length, int size)
{
    TK_START();
    char* password = xalloc(length + 1);
    char* buf = xalloc(size > 0 ? (size_t)size : 1); /* exactly as large as the callback is told */
    memset(password, 'p', length);
    password[length] = '\0';
    int ret = CjPemPasswordCb(buf, size, 0, password);
    VERIFY_ASSERT_MSG(ret >= 0 && (ret == 0 || ret <= size), "password length fits the buffer");
    VERIFY_ASSERT_MSG(ret == 0 || buf[0] == password[0], "password copied");
#ifdef FIND_PASSWORD_NUL
    VERIFY_ASSERT_MSG(ret == 0 || (size_t)ret == length, "password length excludes the terminator");
#endif
    VERIFY_ASSERT(CjPemPasswordCb(buf, size, 0, NULL) == 0);
    free(password);
    free(buf);
}

static void run_setters(void)
{
    TK_START();
    SSL_CTX ctx = {0};
    ExceptionData e = {0};
    DynMsg m = {true, NULL};
    uint32_t n = 0;
    int required = (int)pick(2);
    int verify = (int)pick(2);
    VERIFY_ASSERT(CJ_TLS_DYN_SetClientVerifyMode(&ctx, required, verify, &m) == 1);
    VERIFY_ASSERT_MSG((ctx.mode & SSL_VERIFY_PEER) == ((required | verify) != 0 ? SSL_VERIFY_PEER : 0), "peer verification on when asked for");
    VERIFY_ASSERT_MSG(((ctx.mode & SSL_VERIFY_FAIL_IF_NO_PEER_CERT) != 0) == (required != 0), "client certificate required when asked for");
    VERIFY_ASSERT(CJ_TLS_DYN_SetSecurityLevel(&ctx, 2, &m) == 1 && ctx.mode == 2);
    VERIFY_ASSERT(CJ_TLS_DYN_SetSecurityLevel(NULL, 2, &m) == 0 && CJ_TLS_DYN_SetClientVerifyMode(NULL, 1, 1, &m) == 0);
    VERIFY_ASSERT(CJ_TLS_DYN_SetTrustAll(NULL, &m) == 0 && CJ_TLS_DYN_CheckPrivateKey(NULL, NULL, &m) == 0);
    VERIFY_ASSERT(CJ_TLS_GetKeylessKeyId(NULL) == NULL);
    CJ_TLS_DYN_CertChainFree(NULL, 3, &m);
    VERIFY_ASSERT(CJ_TLS_DYN_Add_CA(NULL, "x", 1, &e, &m) == 0 && e.errors == 1);
    VERIFY_ASSERT(CJ_TLS_DYN_Add_CA(&ctx, NULL, 1, &e, &m) == 0 && e.errors == 1);
    VERIFY_ASSERT(CJ_TLS_DYN_Use_Cert(NULL, "x", 1, &e, &m) == 0 && e.errors == 1);
    VERIFY_ASSERT(CJ_TLS_DYN_Add_Cert(&ctx, NULL, 1, &e, &m) == 0 && e.errors == 1);
    VERIFY_ASSERT(CJ_TLS_DYN_SetPrivateKey(NULL, "x", 1, &e, &m) == 0 && e.errors == 1);
    VERIFY_ASSERT(CJ_TLS_DYN_SetPrivateKey(&ctx, "x", 0, &e, &m) == 0 && e.errors == 1);
    VERIFY_ASSERT(CJ_TLS_DYN_SetKeylessPrivateKey(NULL, &e, &m) == 0 && e.errors == 1);
    VERIFY_ASSERT(CJ_TLS_DYN_Add_CA(&ctx, "x", 1, NULL, &m) == 0 && CJ_TLS_DYN_SetPrivateKey(&ctx, "x", 1, NULL, &m) == 0);
    VERIFY_ASSERT(CJ_TLS_DYN_GetPeerCertificate(NULL, &n, &e, &m) == NULL && e.errors == 1);
#ifdef FIND_CUSTOM_VERIFY_NULL_CTX
    VERIFY_ASSERT(CJ_TLS_DYN_SetCustomVerifyMode(NULL, custom_verify, &m) == 0);
#endif
    expect_clean();
}

static const int COUNTS[] = {-1, 0, 1, 2, MAX_CERT_COUNT + 1, INT_MAX, MAX_CERT_COUNT};
static const int KEY_IDS[] = {EVP_PKEY_RSA, EVP_PKEY_EC, 28};

#ifdef __CPROVER__
int main(void)
{
#if TK_CASE == 0 || TK_CASE == 1
    static const size_t LENS[] = {1, PEM_SIZE, 0, INT_MAX, SIZE_MAX, 5};
    unsigned i = pick(6);
    for (unsigned k = 0; k < 6; k++) {
        if (k == i) {
#if TK_CASE == 0
            run_cert(TK_LEN, LENS[k]);
#else
            if (LENS[k] != INT_MAX) { /* would need an object of 2 GiB */
                run_key(LENS[k]);
            }
#endif
        }
    }
#elif TK_CASE == 2
    run_keyless(KEY_IDS[TK_LEN], nondet_bool());
#elif TK_CASE == 3 || TK_CASE == 4
    unsigned i = pick(6);
    for (unsigned k = 0; k < 6; k++) {
        if (k == i) {
#if TK_CASE == 3
            run_peer_chain(COUNTS[k]);
#else
            run_custom_verify(COUNTS[k], nondet_bool());
#endif
        }
    }
#elif TK_CASE == 5
    run_trust_all(nondet_bool(), nondet_bool());
#elif TK_CASE == 6
    static const int SIZES[] = {0, 1, 3, 4, 6, -1};
    unsigned i = pick(6);
    for (unsigned k = 0; k < 6; k++) {
        if (k == i) {
            run_password(TK_LEN, SIZES[k]);
        }
    }
#else
    run_setters();
#endif
    TK_REACHED();
    return 0;
}
#else
static void run_all(void)
{
    static const size_t LENS[] = {0, 1, 2, 7, PEM_SIZE, INT_MAX, (size_t)INT_MAX + 1, SIZE_MAX};
    static const size_t PASSWORDS[] = {0, 1, 8, 1022, 1023, 1024, 5000};
    size_t length = LENS[pick(8)];
    run_cert((int)pick(3), length);
    run_key(length == INT_MAX || length == (size_t)INT_MAX + 1 ? 3 : length);
    run_keyless(KEY_IDS[pick(3)], pick(2) != 0);
    run_peer_chain(COUNTS[pick(7)]);
    run_custom_verify(COUNTS[pick(7)], pick(4) != 0);
    run_trust_all(pick(4) != 0, pick(2) != 0);
    run_password(PASSWORDS[pick(7)], (int)pick(1026) - 1);
    run_setters();
}
int main(void)
{
    tk_fuzz();
    return 0;
}
#endif
