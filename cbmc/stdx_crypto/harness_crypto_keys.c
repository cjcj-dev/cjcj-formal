/*
 * Direct-source harness for src/stdx/crypto/keys/native/keys.c.
 *
 * OpenSSL is replaced by stubs that may fail at every call, count live objects per type and check every range they are
 * given. Each scenario must end with nothing live except what the caller owns, on every path. Double frees and
 * use-after-free show up as such because the stubs use malloc and free.
 *
 * SC_CASE 0 OAEP label   1 decrypt, legacy PEM (IV + cipher)   2 decrypt, PKCS#8   3 encrypt   4 describe
 */
#include "sc_common.h"
#include SC_SRC

#define CIPHER_BLOCK 16
#ifdef __CPROVER__
#define PEM_BUFSIZE 6 /* keeps strlen/memcpy small; the callback only sees the size */
#else
#define PEM_BUFSIZE 1024
#endif

/* ---- objects ---- */
enum { L_BIO, L_PKEY, L_ALGOR, L_SIG, L_P8, L_CCTX, L_SECURE, L_RSA, L_EC, L_DSA, L_PUBKEY, L_LABEL, L_OUT, L_COUNT };
static int g_live[L_COUNT];
static bool g_keyOnStack;    /* derived key not cleansed yet */
static bool g_freedUnwiped;  /* a private key was released before its BIGNUMs were cleared */
#ifdef FIND_NO_CLEANSE
static bool g_failSecure = true;
#else
static bool g_failSecure = false;
#endif

struct ExceptionDataS { int errors; };
struct bignum_st { int unused; };
struct bio_st { BUF_MEM mem; char data[8]; };
struct evp_pkey_st { int id; bool wiped; };
struct rsa_st { EVP_PKEY* key; };
struct ec_key_st { EVP_PKEY* key; };
struct dsa_st { EVP_PKEY* key; };
struct X509_algor_st { int nid; };
struct X509_sig_st { X509_ALGOR* algor; };
struct pkcs8_priv_key_info_st { int unused; };
struct X509_pubkey_st { int unused; };
struct evp_cipher_st { int block; };
struct evp_md_st { int unused; };
struct evp_cipher_ctx_st { int pending; };
struct evp_pkey_ctx_st { int unused; };
struct ssl_ctx_st { int unused; };
struct asn1_object_st { int nid; };

static EVP_CIPHER g_cipher = {CIPHER_BLOCK};
static EVP_MD g_md;
static BIGNUM g_bn;
static ASN1_OBJECT g_oid;

static void* obj_new(int kind, size_t size)
{
    if (sc_fail()) {
        return NULL;
    }
    g_live[kind]++;
    return xalloc(size);
}

static void obj_free(int kind, void* p)
{
    if (p != NULL) {
        g_live[kind]--;
        free(p);
    }
}

/* ---- error reporting (crypto_errors.c) ---- */
void X509ExceptionClear(ExceptionData* e, DynMsg* m) { (void)m; e->errors = 0; }
bool X509CheckOrFillException(ExceptionData* e, bool ok, const char* d, DynMsg* m)
{
    (void)d; (void)m;
    e->errors += !ok;
    return ok;
}
bool X509CheckNotNull(ExceptionData* e, const void* p, const char* n, DynMsg* m)
{
    (void)n; (void)m;
    e->errors += p == NULL;
    return p != NULL;
}
void X509HandleError(ExceptionData* e, const char* f, DynMsg* m) { (void)f; (void)m; e->errors++; }
const char* X509DescribePrivateKey(EVP_PKEY* key, DynMsg* m)
{
    (void)m;
    SC_READABLE(key, sizeof(*key));
    char* s = obj_new(L_OUT, 4);
    if (s != NULL) {
        memcpy(s, "RSA", 4);
    }
    return s;
}
char* DYN_ERR_clear_error(DynMsg* m) { (void)m; return NULL; }

/* ---- BIO and memory ---- */
BIO* DYN_BIO_new_mem(DynMsg* m)
{
    (void)m;
    BIO* b = obj_new(L_BIO, sizeof(BIO));
    if (b != NULL) {
        b->mem.length = 0;
        b->mem.data = NULL;
    }
    return b;
}
int DYN_BIO_write(BIO* b, const void* p, int n, DynMsg* m)
{
    (void)m;
    SC_READABLE(b, sizeof(*b));
    VERIFY_ASSERT_MSG(n > 0, "write size is positive");
    SC_READABLE(p, (size_t)n);
    return sc_fail() ? n - 1 : n;
}
void DYN_BIO_vfree(BIO* b, DynMsg* m)
{
    (void)m;
#ifdef NEGATIVE_CONTROL
    /* Models keys.c forgetting BIO_vfree after a parse failure. */
    if (b != NULL && b->mem.data == NULL) {
        return;
    }
#endif
    obj_free(L_BIO, b);
}
static int bio_fill(BIO* b)
{
    if (sc_fail()) {
        return 0;
    }
    memset(b->data, 0x30, sizeof(b->data));
    b->mem.data = b->data;
    b->mem.length = pick(sizeof(b->data) + 1);
    return 1;
}
long DYN_BIO_get_mem_ptr(BIO* b, BUF_MEM** pp, DynMsg* m)
{
    (void)m;
    if (sc_fail()) {
        return 0;
    }
    *pp = &b->mem;
    return 1;
}
void* DYN_OPENSSL_memdup(void* p, size_t n, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT_MSG(n > 0 && n <= 8, "duplicates only what the BIO holds");
    SC_READABLE(p, n);
    char* q = obj_new(L_OUT, 8);
    if (q != NULL) {
        memcpy(q, p, 8);
    }
    return q;
}
void* DYN_CRYPTO_malloc(size_t n, const char* f, int l, DynMsg* m)
{
    (void)f; (void)l; (void)m;
    if (n == 0 || n > 64) { /* CRYPTO_malloc(0) is NULL; huge requests fail */
        return NULL;
    }
#ifdef __CPROVER__
    return obj_new(L_LABEL, n == 1 ? 1 : 4);
#else
    return obj_new(L_LABEL, n);
#endif
}
void DYN_CRYPTO_free(void* p, DynMsg* m) { (void)m; obj_free(L_LABEL, p); }
void* DYN_OPENSSL_secure_malloc(size_t n, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT(n == KEY_BUFFER_SIZE);
    return g_failSecure ? NULL : obj_new(L_SECURE, KEY_BUFFER_SIZE);
}
void DYN_OPENSSL_secure_free(void* p, DynMsg* m) { (void)m; obj_free(L_SECURE, p); }
void DYN_OPENSSL_cleanse(void* p, size_t n, DynMsg* m)
{
    (void)m;
    SC_WRITABLE(p, n);
    if (n == EVP_MAX_KEY_LENGTH) {
        g_keyOnStack = false;
    }
}

/* ---- ciphers ---- */
void* DYN_EVP_aes_256_cbc(DynMsg* m) { (void)m; return &g_cipher; }
const EVP_MD* DYN_EVP_md5(DynMsg* m) { (void)m; return &g_md; }
const EVP_CIPHER* DYN_EVP_get_cipherbyname(const char* n, DynMsg* m)
{
    (void)m;
    SC_READABLE(n, 1);
    return sc_fail() ? NULL : &g_cipher;
}
int DYN_EVP_CIPHER_get_block_size(const EVP_CIPHER* c, DynMsg* m) { (void)m; return sc_fail() ? 0 : c->block; }
int DYN_EVP_BytesToKey(const EVP_CIPHER* c, const EVP_MD* md, const unsigned char* salt, const unsigned char* data,
    int len, int count, unsigned char* key, unsigned char* iv, DynMsg* m)
{
    (void)c; (void)md; (void)count; (void)m;
    VERIFY_ASSERT(len >= 0 && iv == NULL);
    SC_READABLE(salt, 8);
    SC_READABLE(data, (size_t)len);
    if (sc_fail()) {
        return 0;
    }
    SC_WRITABLE(key, EVP_MAX_KEY_LENGTH);
    g_keyOnStack = true;
    return 32;
}
EVP_CIPHER_CTX* DYN_EVP_CIPHER_CTX_new(DynMsg* m) { (void)m; return obj_new(L_CCTX, sizeof(EVP_CIPHER_CTX)); }
void DYN_EVP_CIPHER_CTX_free(EVP_CIPHER_CTX* c, DynMsg* m) { (void)m; obj_free(L_CCTX, c); }
int DYN_EVP_DecryptInit_ex(EVP_CIPHER_CTX* c, const EVP_CIPHER* t, ENGINE* e, const unsigned char* key,
    const unsigned char* iv, DynMsg* m)
{
    (void)t; (void)e; (void)m;
    SC_READABLE(key, EVP_MAX_KEY_LENGTH);
    SC_READABLE(iv, EVP_MAX_IV_LENGTH);
    c->pending = 0;
    return !sc_fail();
}
int DYN_EVP_DecryptUpdate(EVP_CIPHER_CTX* c, unsigned char* out, int* outl, const unsigned char* in, int inl, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT_MSG(inl > 0, "input length survives the narrowing to int");
    SC_READABLE(in, (size_t)inl);
    SC_WRITABLE(out, (size_t)inl + CIPHER_BLOCK); /* documented requirement */
    if (sc_fail()) {
        return 0;
    }
    *outl = (int)pick((unsigned)inl + 1);
    c->pending = inl - *outl;
    return 1;
}
int DYN_EVP_DecryptFinal_ex(EVP_CIPHER_CTX* c, unsigned char* out, int* outl, DynMsg* m)
{
    (void)m;
    SC_WRITABLE(out, CIPHER_BLOCK);
    if (sc_fail()) {
        return 0;
    }
    *outl = c->pending;
    return 1;
}

/* ---- keys ---- */
static EVP_PKEY* pkey_new(void)
{
    static const int IDS[] = {EVP_PKEY_RSA, EVP_PKEY_RSA_PSS, EVP_PKEY_EC, EVP_PKEY_DSA, EVP_PKEY_ED25519, 0};
    EVP_PKEY* k = obj_new(L_PKEY, sizeof(EVP_PKEY));
    if (k != NULL) {
        k->id = IDS[pick(6)];
        k->wiped = false;
    }
    return k;
}
/* A DER parser: reads at most len bytes and moves *pp past what it consumed. */
static void der_consume(const unsigned char** pp, long len)
{
    VERIFY_ASSERT_MSG(len > 0, "DER length is positive");
    SC_READABLE(*pp, (size_t)len);
    *pp += sc_fail() ? len - 1 : len;
}
EVP_PKEY* DYN_d2i_AutoPrivateKey(EVP_PKEY** a, const unsigned char** pp, long len, DynMsg* m)
{
    (void)a; (void)m;
    EVP_PKEY* k = pkey_new();
    if (k != NULL) {
        der_consume(pp, len);
    }
    return k;
}
EVP_PKEY* DYN_d2i_KeyParams(int t, EVP_PKEY** a, const unsigned char** pp, long len, DynMsg* m)
{
    VERIFY_ASSERT(t == EVP_PKEY_DH);
    return DYN_d2i_AutoPrivateKey(a, pp, len, m);
}
EVP_PKEY* DYN_d2i_PKCS8PrivateKey_bio(BIO* b, EVP_PKEY** a, void* cb, void* u, DynMsg* m)
{
    char buf[PEM_BUFSIZE];
    (void)a; (void)m;
    SC_READABLE(b, sizeof(*b));
    VERIFY_ASSERT(cb == (void*)DYN_CjPemPasswordCb);
    int n = DYN_CjPemPasswordCb(buf, PEM_BUFSIZE, 0, u);
    size_t want = strlen(u);
    if (want + 1 > PEM_BUFSIZE) {
        VERIFY_ASSERT_MSG(n < 0, "oversized password rejected with negative return");
        return NULL;
    }
    VERIFY_ASSERT_MSG(n >= 0 && n < PEM_BUFSIZE, "password length fits the buffer");
    VERIFY_ASSERT_MSG((size_t)n == want, "password reaches OpenSSL unchanged");
    return pkey_new();
}
void DYN_EVP_PKEY_free(EVP_PKEY* k, DynMsg* m)
{
    (void)m;
    if (k != NULL && k->id == EVP_PKEY_RSA && !k->wiped) {
        g_freedUnwiped = true;
    }
    obj_free(L_PKEY, k);
}
int DYN_EVP_PKEY_get_base_id(EVP_PKEY* k, DynMsg* m) { (void)m; return k->id; }
void DYN_BN_clear(BIGNUM* b, DynMsg* m) { (void)m; SC_READABLE(b, sizeof(*b)); }
static const BIGNUM* bn_or_null(void) { return sc_fail() ? NULL : &g_bn; }
RSA* DYN_EVP_PKEY_get1_RSA(EVP_PKEY* k, DynMsg* m)
{
    (void)m;
    k->wiped = true;
    return obj_new(L_RSA, sizeof(RSA));
}
void DYN_RSA_get0_key(const RSA* r, const BIGNUM** n, const BIGNUM** e, const BIGNUM** d, DynMsg* m)
{
    (void)m;
    SC_READABLE(r, sizeof(*r));
    *n = bn_or_null();
    *e = bn_or_null();
    *d = bn_or_null();
}
void DYN_RSA_free(RSA* r, DynMsg* m) { (void)m; obj_free(L_RSA, r); }
EC_KEY* DYN_EVP_PKEY_get1_EC_KEY(EVP_PKEY* k, DynMsg* m) { (void)k; (void)m; return obj_new(L_EC, sizeof(EC_KEY)); }
const BIGNUM* DYN_EC_KEY_get0_private_key(const EC_KEY* k, DynMsg* m) { (void)k; (void)m; return bn_or_null(); }
void DYN_EC_KEY_free(EC_KEY* k, DynMsg* m) { (void)m; obj_free(L_EC, k); }
DSA* DYN_EVP_PKEY_get1_DSA(EVP_PKEY* k, DynMsg* m) { (void)k; (void)m; return obj_new(L_DSA, sizeof(DSA)); }
void DYN_DSA_get0_key(const DSA* k, const BIGNUM** pub, const BIGNUM** priv, DynMsg* m)
{
    (void)k; (void)m;
    *pub = bn_or_null();
    *priv = bn_or_null();
}
void DYN_DSA_free(DSA* k, DynMsg* m) { (void)m; obj_free(L_DSA, k); }
X509_PUBKEY* DYN_d2i_X509_PUBKEY(void* a, const unsigned char** pp, long len, DynMsg* m)
{
    (void)a; (void)m;
    X509_PUBKEY* k = obj_new(L_PUBKEY, sizeof(X509_PUBKEY));
    if (k != NULL) {
        der_consume(pp, len);
    }
    return k;
}
void DYN_X509_PUBKEY_free(X509_PUBKEY* k, DynMsg* m) { (void)m; obj_free(L_PUBKEY, k); }
int DYN_SSL_CTX_check_private_key(const SSL_CTX* c, DynMsg* m) { (void)m; SC_READABLE(c, sizeof(*c)); return 1; }

/* ---- PKCS#8 ---- */
PKCS8_PRIV_KEY_INFO* DYN_EVP_PKEY2PKCS8(const EVP_PKEY* k, DynMsg* m)
{
    (void)m;
    SC_READABLE(k, sizeof(*k));
    return obj_new(L_P8, sizeof(PKCS8_PRIV_KEY_INFO));
}
void DYN_PKCS8_PRIV_KEY_INFO_free(void* p, DynMsg* m) { (void)m; obj_free(L_P8, p); }
static X509_ALGOR* algor_new(void)
{
    static const int NIDS[] = {NID_pbes2, NID_id_scrypt, 0};
    X509_ALGOR* a = obj_new(L_ALGOR, sizeof(X509_ALGOR));
    if (a != NULL) {
        a->nid = NIDS[pick(3)];
    }
    return a;
}
X509_ALGOR* DYN_PKCS5_pbe2_set_iv(const EVP_CIPHER* c, int iter, unsigned char* salt, int saltlen, unsigned char* iv,
    int prf, DynMsg* m)
{
    (void)c; (void)iter; (void)salt; (void)saltlen; (void)iv; (void)prf; (void)m;
    return algor_new();
}
X509_SIG* DYN_PKCS8_set0_pbe(const char* pass, int len, PKCS8_PRIV_KEY_INFO* p8, X509_ALGOR* a, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT(len >= 0);
    SC_READABLE(pass, (size_t)len);
    SC_READABLE(p8, sizeof(*p8));
    X509_SIG* s = obj_new(L_SIG, sizeof(X509_SIG));
    if (s != NULL) {
        s->algor = a; /* ownership moves only on success */
    }
    return s;
}
X509_SIG* DYN_d2i_PKCS8_bio(BIO* b, X509_SIG* a, DynMsg* m)
{
    (void)a; (void)m;
    SC_READABLE(b, sizeof(*b));
    X509_SIG* s = obj_new(L_SIG, sizeof(X509_SIG));
    if (s != NULL) {
        s->algor = algor_new();
    }
    return s;
}
void DYN_X509_ALGOR_free(void* p, DynMsg* m) { (void)m; obj_free(L_ALGOR, p); }
void DYN_X509_SIG_free(void* p, DynMsg* m)
{
    if (p != NULL) {
        DYN_X509_ALGOR_free(((X509_SIG*)p)->algor, m);
    }
    obj_free(L_SIG, p);
}
void DYN_X509_SIG_get0(const void* s, const void** a, const void** d, DynMsg* m)
{
    (void)m;
    *a = ((const X509_SIG*)s)->algor;
    *d = NULL;
}
void DYN_X509_ALGOR_get0(const void** oid, int* type, const void** val, const void* a, DynMsg* m)
{
    (void)m;
    g_oid.nid = ((const X509_ALGOR*)a)->nid;
    *oid = &g_oid;
    *type = 0;
    *val = NULL;
}
int DYN_OBJ_obj2nid(const ASN1_OBJECT* o, DynMsg* m) { (void)m; return o->nid; }
int DYN_i2d_PKCS8PrivateKey_bio(BIO* b, const EVP_PKEY* k, const EVP_CIPHER* c, char* p, int n, void* cb, void* u,
    DynMsg* m)
{
    (void)c; (void)p; (void)n; (void)cb; (void)u; (void)m;
    SC_READABLE(k, sizeof(*k));
    return bio_fill(b);
}
int DYN_i2d_PKCS8_bio(BIO* b, const X509_SIG* s, DynMsg* m) { (void)m; SC_READABLE(s, sizeof(*s)); return bio_fill(b); }

/* ---- OAEP ---- */
int DYN_EVP_PKEY_CTX_set_rsa_oaep_md(EVP_PKEY_CTX* c, const EVP_MD* d, DynMsg* m) { (void)c; (void)d; (void)m; return !sc_fail(); }
int DYN_EVP_PKEY_CTX_set_rsa_mgf1_md(EVP_PKEY_CTX* c, const EVP_MD* d, DynMsg* m) { (void)c; (void)d; (void)m; return !sc_fail(); }
int DYN_EVP_PKEY_CTX_set0_rsa_oaep_label(EVP_PKEY_CTX* c, char* label, int len, DynMsg* m)
{
    (void)c;
    VERIFY_ASSERT(len >= 0);
    SC_READABLE(label, (size_t)len + 1);
    VERIFY_ASSERT_MSG(label[len] == '\0', "label is terminated");
    if (sc_fail()) {
        return 0;
    }
    DYN_CRYPTO_free(label, m); /* OpenSSL owns the label once this succeeds */
    return 1;
}

/* ---- scenarios ---- */
static void expect_clean(void)
{
    for (int i = 0; i < L_COUNT; i++) {
        VERIFY_ASSERT_MSG(g_live[i] == 0, "no object leaked or freed twice");
    }
}

/* Password of len bytes in its own heap block, as mallocCString makes it. */
static char* password_new(size_t len)
{
    char* p = xalloc(len + 1);
    memset(p, 'x', len);
    p[len] = '\0';
    return p;
}

static void expect_wiped(char* password, size_t len)
{
    for (size_t i = 0; i <= len; i++) {
        VERIFY_ASSERT_MSG(password[i] == 0, "password wiped");
    }
    free(password);
}

static void run_oaep(int64_t len)
{
    size_t size = len > 0 && len <= 3 ? (size_t)len : 1;
    char* label = xalloc(size);
    EVP_PKEY_CTX ctx = {0};
    memset(label, 'L', size);
    int32_t ret = DYN_CJ_KEYS_OAEPSetting(&ctx, len == 0 ? NULL : (unsigned char*)label, len, &g_md, &g_md, NULL);
    VERIFY_ASSERT(ret == CJKEYS_OK || ret == CJKEYS_FAIL);
    VERIFY_ASSERT(ret == CJKEYS_FAIL || (len >= 0 && len <= INT32_MAX));
    free(label);
    expect_clean();
}

static void run_decrypt(bool legacy, size_t length, size_t ivLength, size_t passwordLength, bool describe)
{
    unsigned char* key = xalloc(8);
    unsigned char* iv = xalloc(EVP_MAX_IV_LENGTH + 1);
    char* password = password_new(passwordLength);
    char* body = NULL;
    const char* text = NULL;
    size_t size = 1;
    ExceptionData e = {0};
    EncryptedKeyParams params = {password, NULL, 0, NULL};
    memset(key, 0x30, 8);
    memset(iv, 1, EVP_MAX_IV_LENGTH + 1);
    if (legacy) {
        params.iv = iv + (EVP_MAX_IV_LENGTH + 1 - ivLength); /* ends where the object ends */
        params.ivLength = ivLength;
        params.cipherName = "AES-256-CBC";
    }
    g_keyOnStack = false;
    g_freedUnwiped = false;
    int32_t ret = CJX509DecryptPrivateKey(length <= 8 ? key + (8 - length) : key, length, &body, &size, &params,
        describe ? &text : NULL, &e, NULL);
    VERIFY_ASSERT(ret == CJ_OK || ret == CJ_FAIL);
    VERIFY_ASSERT_MSG(ret == CJ_OK || (body == NULL && size == 0 && text == NULL), "failure returns nothing");
    VERIFY_ASSERT_MSG(body == NULL || size > 0, "a result has a size");
#ifdef FIND_OK_NULL_BODY
    VERIFY_ASSERT_MSG(ret == CJ_FAIL || body != NULL || size == 0, "success with a size has a body");
#endif
#ifdef FIND_NO_CLEANSE
    VERIFY_ASSERT_MSG(!g_keyOnStack, "derived key cleansed on every return");
#endif
#ifdef FIND_UNWIPED_KEY
    VERIFY_ASSERT_MSG(!g_freedUnwiped, "decrypted key wiped before release");
#endif
    obj_free(L_OUT, body);
    obj_free(L_OUT, (void*)text);
    expect_wiped(password, passwordLength);
    free(key);
    free(iv);
    expect_clean();
}

static void run_encrypt(size_t length, size_t passwordLength)
{
    char* key = xalloc(8);
    char* password = password_new(passwordLength);
    char* body = NULL;
    size_t size = 1;
    ExceptionData e = {0};
    memset(key, 0x30, 8);
    int32_t ret = DYN_CJX509EncryptPrivateKey(key + (8 - length), length, password, &body, &size, &e, NULL);
    VERIFY_ASSERT(ret == CJ_OK || (ret == CJ_FAIL && body == NULL));
    VERIFY_ASSERT_MSG((body == NULL) == (size == 0) || passwordLength == 0, "body and size agree");
    obj_free(L_OUT, body);
    expect_wiped(password, passwordLength);
    free(key);
    expect_clean();
}

static void run_describe(size_t length)
{
    unsigned char* key = xalloc(8);
    const unsigned char* body = key + (8 - length);
    ExceptionData e = {0};
    SSL_CTX ssl = {0};
    memset(key, 0x30, 8);
    obj_free(L_OUT, (void*)DYN_CJX509DescribePrivateKey(body, length, &e, NULL));
    expect_clean();
    int ret = CJX509DescribePublicKey(body, length, &e, NULL);
    VERIFY_ASSERT((ret == 1) == (e.errors == 0));
    ret = CJX509DescribeDHParameters(body, length, &e, NULL);
    VERIFY_ASSERT((ret == 1) == (e.errors == 0));
    VERIFY_ASSERT(DYN_CJX509DescribePrivateKey(NULL, length, &e, NULL) == NULL && e.errors > 0);
    VERIFY_ASSERT(CJX509DescribePublicKey(body, length, NULL, NULL) == 0);
    VERIFY_ASSERT(DYN_CJX509CheckPrivateKey(NULL, NULL, NULL) == 0 && DYN_CJX509CheckPrivateKey(&ssl, NULL, NULL) == 1);
    free(key);
    expect_clean();
}

#ifdef FIND_LENGTH_WRAP
#define KEY_LENGTH (SIZE_MAX - 7) /* SIZE_MAX - 7 + 16 wraps to 8 */
#endif

#ifdef __CPROVER__
int main(void)
{
#if SC_CASE == 0
    static const int64_t LENS[] = {0, 1, 3, -1, -2, INT64_MIN, (int64_t)INT32_MAX + 1};
    unsigned i = pick(7);
    for (unsigned k = 0; k < 7; k++) {
        if (k == i) {
            run_oaep(LENS[k]);
        }
    }
#elif SC_CASE == 1 && defined(FIND_LENGTH_WRAP)
    run_decrypt(true, KEY_LENGTH, 16, 2, true);
#elif SC_CASE == 1
    run_decrypt(true, pick(9), 1 + pick(EVP_MAX_IV_LENGTH + 1), 2, nondet_bool());
#elif SC_CASE == 2
    /* Lengths 5 and 6 straddle the modelled PEM_BUFSIZE. */
    run_decrypt(false, pick(9), 0, SC_LEN, nondet_bool());
#elif SC_CASE == 3
    run_encrypt(pick(9), SC_LEN);
#else
    run_describe(pick(9));
#endif
    return 0;
}
#else

static void run_all(void)
{
#ifdef FIND_LENGTH_WRAP
    run_decrypt(true, KEY_LENGTH, 16, 2, true);
#endif
    static const int64_t LENS[] = {0, 1, 2, 3, -1, -2, INT64_MIN, (int64_t)INT32_MAX + 1, INT64_MAX - 1};
    static const size_t PASSWORDS[] = {0, 1, 8, 1022, 1023, 1024, 1025, 4000};
    run_oaep(LENS[pick(9)]);
    run_decrypt(true, pick(9), 1 + pick(EVP_MAX_IV_LENGTH + 1), PASSWORDS[pick(8)], pick(2) != 0);
    run_decrypt(false, pick(9), 0, PASSWORDS[pick(8)], pick(2) != 0);
    run_encrypt(pick(9), PASSWORDS[pick(8)]);
    run_describe(pick(9));
}

int main(void)
{
    unsigned long runs = 0;
    for (int round = 0; round < 20; round++) {
        for (int i = -1; i < 64; i++) { /* no failure, every single failure, every pair */
            for (int j = i; j < 64; j++) {
                g_failMask = i < 0 ? 0 : (1ULL << i) | (1ULL << (j < 0 ? 0 : j));
                g_failPoint = 0;
                run_all();
                runs++;
            }
        }
    }
    printf("%lu failure-injection rounds\n", runs);
    return 0;
}
#endif
