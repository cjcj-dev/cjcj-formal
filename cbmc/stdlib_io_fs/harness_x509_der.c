/*
 * Direct-source harness: src/stdx/crypto/x509/native/der_cert.c
 *
 * The DYN_* wrappers are replaced by a refcounted model that follows the documented
 * OpenSSL ownership contracts (X509_add_ext dups, X509_STORE_add_cert up-refs, sk_push
 * borrows, sk_pop_free frees the elements and the stack, d2i_* advances *pp only on
 * success). Every fallible call may fail independently. Bounds: at most 2 names / EKUs /
 * intermediates under CBMC and 6 natively.
 *
 * Fences around real bugs (lifted by -DFIND_*):
 *   FIND_SERIAL_LEAK  BN_to_ASN1_INTEGER does not fail when given an existing object
 *   FIND_UNKNOWN_EKU  every EKU OID is known to der_cert.c (or is anyExtendedKeyUsage)
 */
#include "io_fs_common.h"
#include "opensslSymbols.h"

#ifdef __CPROVER__
#define NMAX 2
#else
#define NMAX 6
#endif

static int g_ossl_live;
static DynMsg g_msg;
static int g_rec_n;
static int g_rec_type[8];
static int g_rec_len[8];
static unsigned char g_rec_byte[8];
static int g_eku_n;
static int g_eku_nid[8];
static int g_ku_len;
static unsigned char g_ku[2];
static int g_ctx_ready;

static int fails(void) { return choose(6) == 0; }

static void* h_malloc(size_t n)
{
#if defined(__CPROVER__) && defined(CBMC_CASE)
    if (CBMC_CASE < 2 && CBMC_SHAPE >= 3) {
        VERIFY_ASSERT_MSG(0, "no result is allocated when no name matches");
        return NULL;
    }
#endif
    if (choose(6) == 0) {
        return NULL;
    }
    g_heap_live++;
    return raw_alloc(n);
}

#define NEW(T, p)                              \
    T* p = (T*)malloc(sizeof(T));              \
    MUST(p);                                   \
    memset(p, 0, sizeof(T));                   \
    p->refs = 1;                               \
    g_ossl_live++
#ifdef __CPROVER__
#define MUST(p) __CPROVER_assume((p) != NULL)
#else
#define MUST(p) do { if ((p) == NULL) { abort(); } } while (0)
#endif

/* Returns 1 when the last reference went away. */
#define UNREF(p) (VERIFY_REFS((p)->refs), --(p)->refs == 0 ? (g_ossl_live--, 1) : 0)
static void VERIFY_REFS(int refs) { VERIFY_ASSERT_MSG(refs > 0, "release of a live reference"); }

#define SIMPLE(T)                                                                              \
    static T* DYN_##T##_new(DynMsg* m) { (void)m; if (fails()) { return NULL; } NEW(T, p); return p; } \
    static void DYN_##T##_free(void* v, DynMsg* m) { (void)m; T* p = (T*)v; if (p != NULL && UNREF(p)) { free(p); } }

SIMPLE(X509)
SIMPLE(X509_REQ)
SIMPLE(X509_NAME)
SIMPLE(ASN1_INTEGER)
SIMPLE(ASN1_TIME)
static void DYN_EVP_PKEY_free(void* v, DynMsg* m) { (void)m; EVP_PKEY* p = v; if (p != NULL && UNREF(p)) { free(p); } }
static BIGNUM* DYN_BN_new(DynMsg* m) { (void)m; if (fails()) { return NULL; } NEW(BIGNUM, p); return p; }
static void DYN_BN_free(BIGNUM* p, DynMsg* m) { (void)m; if (p != NULL && UNREF(p)) { free(p); } }

static ASN1_STRING* new_string(int len, unsigned char byte)
{
    NEW(ASN1_STRING, s);
    s->length = len;
    if (len > 0) {
        s->data = raw_alloc((size_t)len);
        for (int i = 0; i < len; i++) {
            s->data[i] = byte;
        }
    }
    return s;
}

static void free_string(ASN1_STRING* s)
{
    if (s != NULL && UNREF(s)) {
        free(s->data);
        free(s);
    }
}
static void DYN_ASN1_BIT_STRING_free(void* s, DynMsg* m) { (void)m; free_string(s); }
static int DYN_ASN1_STRING_length(const ASN1_STRING* s, DynMsg* m) { (void)m; return s->length; }
static const unsigned char* DYN_ASN1_STRING_get0_data(const ASN1_STRING* s, DynMsg* m) { (void)m; return s->data; }

static void free_name(GENERAL_NAME* n)
{
    if (n != NULL && UNREF(n)) {
        if (n->type != GEN_DIRNAME) {
            free_string(n->d.dNSName);
        }
        free(n);
    }
}
static void DYN_GENERAL_NAME_free(void* n, DynMsg* m) { (void)m; free_name(n); }

static X509_EXTENSION* new_ext(int nid)
{
    NEW(X509_EXTENSION, e);
    e->nid = nid;
    return e;
}
static void DYN_X509_EXTENSION_free(X509_EXTENSION* e, DynMsg* m)
{
    (void)m;
    if (e != NULL && UNREF(e)) {
        free(e);
    }
}

enum kind { K_ANY, K_NAME, K_EXT, K_OBJ, K_CERT };
struct hstack { int refs; enum kind kind; int n; void* v[8]; };

static struct hstack* new_stack(enum kind k) { NEW(struct hstack, s); s->kind = k; return s; }
static void* DYN_OPENSSL_sk_new_null(DynMsg* m) { (void)m; return fails() ? NULL : new_stack(K_ANY); }
static int DYN_OPENSSL_sk_num(void* s, DynMsg* m) { (void)m; return s == NULL ? -1 : ((struct hstack*)s)->n; }
static void* DYN_OPENSSL_sk_value(void* v, int i, DynMsg* m)
{
    (void)m;
    struct hstack* s = v;
    VERIFY_ASSERT_MSG(s != NULL && i >= 0 && i < s->n, "stack index in range");
    return s->v[i];
}
static int DYN_OPENSSL_sk_push(void* v, void* item, DynMsg* m)
{
    (void)m;
    struct hstack* s = v;
    if (s == NULL || fails()) {
        return 0;
    }
    VERIFY_ASSERT(s->n < 8);
    s->v[s->n++] = item;
    return s->n;
}
static void DYN_OPENSSL_sk_free(void* v, DynMsg* m)
{
    (void)m;
    struct hstack* s = v;
    if (s != NULL && UNREF(s)) {
        free(s);
    }
}

/* The element destructor is selected by name, exactly like the production resolver. */
static void DynPopFree(void* v, const char* fn, DynMsg* m)
{
    struct hstack* s = v;
    if (s == NULL) {
        return;
    }
    enum kind k = fn[0] == 'G' ? K_NAME : fn[0] == 'A' ? K_OBJ : fn[5] == 'E' ? K_EXT : K_CERT;
    VERIFY_ASSERT_MSG(s->kind == K_ANY || s->kind == k, "elements freed with their own destructor");
    for (int i = 0; i < s->n; i++) {
        if (k == K_NAME) {
            free_name(s->v[i]);
        } else if (k == K_EXT) {
            DYN_X509_EXTENSION_free(s->v[i], m);
        } else if (k == K_CERT) {
            DYN_X509_free(s->v[i], m);
        } else {
            ASN1_OBJECT* o = s->v[i];
            if (UNREF(o)) {
                free(o);
            }
        }
    }
    DYN_OPENSSL_sk_free(s, m);
}

#ifdef __CPROVER__
/* wanted type, count, {type, len} per name */
static const int g_shape[5][6] = {
    {GEN_DNS, 2, GEN_DNS, 2, GEN_DNS, 0},
    {GEN_EMAIL, 2, GEN_DIRNAME, 0, GEN_EMAIL, 1},
    {GEN_IPADD, 2, GEN_IPADD, 4, GEN_DNS, 1},
    {GEN_DNS, 1, GEN_EMAIL, 3, 0, 0},
    {GEN_DNS, 0, 0, 0, 0, 0}, /* shape 4: the extension itself may be absent or unparsable */
};
static int san_fails(void) { return CBMC_SHAPE == 4 ? fails() : 0; }
#else
static int san_fails(void) { return fails(); }
#endif

static struct hstack* new_names(void)
{
    struct hstack* s = new_stack(K_NAME);
#ifdef __CPROVER__
    int cnt = g_shape[CBMC_SHAPE][1];
#else
    int cnt = (int)choose(NMAX + 1);
#endif
    g_rec_n = cnt;
    for (int i = 0; i < cnt; i++) {
        static const int types[] = {GEN_EMAIL, GEN_DNS, GEN_IPADD, GEN_DIRNAME};
        NEW(GENERAL_NAME, n);
#ifdef __CPROVER__
        (void)types;
        n->type = g_shape[CBMC_SHAPE][2 + 2 * i];
        g_rec_len[i] = g_shape[CBMC_SHAPE][3 + 2 * i];
#else
        n->type = types[choose(4)];
        g_rec_len[i] = (int)choose(5);
        if (choose(8) == 0) {
            g_rec_len[i] = 16 << choose(9);
        }
#endif
        g_rec_type[i] = n->type;
        g_rec_byte[i] = (unsigned char)choose(256);
        if (n->type != GEN_DIRNAME) {
            n->d.dNSName = new_string(g_rec_len[i], g_rec_byte[i]);
        }
        s->v[i] = n;
        s->n = i + 1;
    }
    return s;
}

static void* DYN_X509_get_ext_d2i(const X509* c, int nid, int* crit, int* idx, DynMsg* m)
{
    (void)crit;
    (void)idx;
    VERIFY_ASSERT(c != NULL && c->refs > 0);
    if (nid == NID_subject_alt_name ? san_fails() : fails()) {
        m->found = choose(2); /* absent extension, or unresolved symbol */
        return NULL;
    }
    if (nid == NID_subject_alt_name) {
        return new_names();
    }
    if (nid == NID_key_usage) {
        g_ku_len = (int)choose(3);
        ASN1_STRING* s = new_string(g_ku_len, 0);
        for (int i = 0; i < g_ku_len; i++) {
            g_ku[i] = s->data[i] = (unsigned char)choose(256);
        }
        return s;
    }
    struct hstack* s = new_stack(K_OBJ);
    static const int nids[] = {NID_server_auth, NID_client_auth, NID_code_sign, NID_email_protect,
        NID_time_stamp, NID_OCSP_sign, NID_anyExtendedKeyUsage, NID_ipsec_IKE};
    g_eku_n = (int)choose(NMAX + 1);
    for (int i = 0; i < g_eku_n; i++) {
        NEW(ASN1_OBJECT, o);
#ifdef FIND_UNKNOWN_EKU
        o->nid = nids[choose(8)];
#else
        o->nid = nids[choose(7)];
#endif
        g_eku_nid[i] = o->nid;
        s->v[i] = o;
        s->n = i + 1;
    }
    return s;
}

static int DYN_OBJ_obj2nid(const ASN1_OBJECT* o, DynMsg* m) { (void)m; return o->nid; }
static ASN1_OBJECT* DYN_X509_EXTENSION_get_object(X509_EXTENSION* e, DynMsg* m)
{
    (void)m;
    static ASN1_OBJECT obj;
    obj.nid = e->nid;
    return &obj;
}

/* d2i contract: read inside [*pp, *pp + len), advance *pp only on success. */
static int d2i_ok(const unsigned char** pp, long len)
{
    VERIFY_ASSERT(pp != NULL && len >= 0);
    if (len == 0 || fails()) {
        return 0;
    }
    volatile unsigned char sink = (*pp)[0];
    sink = (*pp)[len - 1];
    (void)sink;
    *pp += choose(2) ? len : 1 + (long)choose((unsigned)len);
    return 1;
}
#define D2I(name, T) \
    static T* DYN_d2i_##name(void* a, const unsigned char** pp, long len, DynMsg* m) \
    { (void)a; (void)m; if (!d2i_ok(pp, len)) { return NULL; } NEW(T, p); return p; }
D2I(X509, X509)
D2I(X509_REQ, X509_REQ)
D2I(X509_NAME, X509_NAME)
D2I(PUBKEY, EVP_PKEY)
D2I(AutoPrivateKey, EVP_PKEY)

static int i2d(void* p, unsigned char** out) { (void)out; return p == NULL ? -1 : 1; }
#define DYN_i2d_X509(p, o, m) i2d(p, o)
#define DYN_i2d_X509_NAME(p, o, m) i2d(p, o)
#define DYN_i2d_X509_REQ(p, o, m) i2d(p, o)

static int ok_if(const void* a) { return a != NULL && !fails(); }
#define DYN_X509_set_version(c, v, m) ok_if(c)
#define DYN_X509_set1_notBefore(c, t, m) ok_if(c)
#define DYN_X509_set1_notAfter(c, t, m) ok_if(c)
#define DYN_X509_set_subject_name(c, n, m) ok_if(c)
#define DYN_X509_set_issuer_name(c, n, m) ok_if(c)
#define DYN_X509_set_pubkey(c, k, m) ok_if(c)
#define DYN_X509_sign(c, k, d, m) ok_if(c)
#define DYN_X509_add_ext(c, e, l, m) (VERIFY_REFS((e)->refs), ok_if(c))
#define DYN_X509_REQ_set_subject_name(r, n, m) ok_if(r)
#define DYN_X509_REQ_set_pubkey(r, k, m) ok_if(r)
#define DYN_X509_REQ_sign(r, k, d, m) ok_if(r)
#define DYN_X509_REQ_add_extensions(r, e, m) ok_if(r)
#define DYN_X509_NAME_add_entry_by_txt(n, f, t, s, l, o, x, m) ok_if(n)
#define DYN_ASN1_TIME_set_string(t, s, m) (strlen(s) > 0 && !fails())
static int DYN_X509_set_serialNumber(X509* c, ASN1_INTEGER* s, DynMsg* m) { (void)m; return c != NULL && ok_if(s); }

static int DYN_BN_hex2bn(BIGNUM** bn, const char* hex, DynMsg* m)
{
    VERIFY_ASSERT(hex != NULL);
    if (fails()) {
        return 0;
    }
    if (*bn == NULL) {
        *bn = DYN_BN_new(m);
    }
    return *bn == NULL ? 0 : 2;
}

/* OpenSSL frees nothing it was given: on failure the caller still owns `ai`. */
static ASN1_INTEGER* DYN_BN_to_ASN1_INTEGER(const BIGNUM* bn, ASN1_INTEGER* ai, DynMsg* m)
{
    VERIFY_ASSERT(bn != NULL);
#ifdef FIND_SERIAL_LEAK
    if (fails()) {
        return NULL;
    }
#endif
    return ai != NULL ? ai : DYN_ASN1_INTEGER_new(m);
}

static X509_EXTENSION* DYN_X509V3_EXT_conf_nid(void* c, X509V3_CTX* x, int nid, const char* v, DynMsg* m)
{
    (void)c;
    (void)m;
    VERIFY_ASSERT(x != NULL && x->db == NULL && strlen(v) > 0);
    return fails() ? NULL : new_ext(nid);
}
static X509_EXTENSION* DYN_X509V3_EXT_i2d(int nid, int crit, void* st, DynMsg* m)
{
    (void)crit;
    (void)m;
    return st == NULL || fails() ? NULL : new_ext(nid);
}
static void* DYN_X509V3_EXT_d2i(X509_EXTENSION* e, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT(e->refs > 0 && e->nid == NID_subject_alt_name);
    return san_fails() ? NULL : new_names();
}
static void* DYN_X509_REQ_get_extensions(X509_REQ* r, DynMsg* m)
{
    VERIFY_ASSERT(r != NULL);
    if (san_fails()) {
        return NULL;
    }
    struct hstack* s = new_stack(K_EXT);
#ifdef __CPROVER__
    int cnt = 2;
#else
    int cnt = (int)choose(NMAX + 1);
#endif
    for (int i = 0; i < cnt; i++) {
#ifdef __CPROVER__
        int san = i;
#else
        int san = (int)choose(2);
#endif
        s->v[i] = new_ext(san ? NID_subject_alt_name : NID_key_usage);
        s->n = i + 1;
    }
    (void)m;
    return s;
}
static void* DYN_a2i_GENERAL_NAME(void* o, const void* t, void* c, int type, const char* v, int nc, DynMsg* m)
{
    (void)o; (void)t; (void)c; (void)nc; (void)m;
    if (v == NULL || fails()) {
        return NULL;
    }
    NEW(GENERAL_NAME, n);
    n->type = type;
    n->d.dNSName = new_string(1, 'n');
    return n;
}

SIMPLE(X509_STORE_CTX)
static X509_STORE* DYN_X509_STORE_new(DynMsg* m) { (void)m; if (fails()) { return NULL; } NEW(X509_STORE, p); return p; }
static void DYN_X509_STORE_free(X509_STORE* s, DynMsg* m)
{
    if (s != NULL && UNREF(s)) {
        for (int i = 0; i < s->n; i++) {
            DYN_X509_free(s->certs[i], m);
        }
        free(s);
    }
}
static unsigned long DYN_ERR_get_error(DynMsg* m) { (void)m; return 0; }
static void DYN_ERR_clear_error(DynMsg* m) { (void)m; }
static int DYN_X509_STORE_add_cert(X509_STORE* s, X509* c, DynMsg* m)
{
    (void)m;
    if (fails()) {
        return 0;
    }
    VERIFY_ASSERT(s->n < 4);
    c->refs++;
    s->certs[s->n++] = c;
    return 1;
}
static int DYN_X509_STORE_CTX_init(X509_STORE_CTX* c, X509_STORE* s, X509* x, void* chain, DynMsg* m)
{
    (void)chain;
    (void)m;
    VERIFY_ASSERT(c != NULL && s != NULL && x != NULL);
    c->inited = !fails();
    return c->inited;
}
static X509_VERIFY_PARAM* DYN_X509_STORE_CTX_get0_param(X509_STORE_CTX* c, DynMsg* m)
{
    if (fails()) {
        m->found = choose(2);
        return NULL;
    }
    return &c->param;
}
static void DYN_X509_VERIFY_PARAM_set_time(X509_VERIFY_PARAM* p, time_t t, DynMsg* m)
{
    (void)m;
    p->time = t;
    g_ctx_ready = 1;
}
static int DYN_X509_verify_cert(X509_STORE_CTX* c, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT_MSG(c->inited && g_ctx_ready, "verification only on a fully configured context");
    return (int)choose(3) - 1;
}

#define malloc(n) h_malloc(n)
#define free(p) h_free(p)
#ifdef NEGATIVE_CONTROL
/* mutation: AddExt / DYN_CJReqAddExtension forget to release the extension */
#define DYN_X509_EXTENSION_free(e, m) ((void)(e))
#endif
#ifdef NEGATIVE_CONTROL_DOUBLE_FREE
/* mutation: X509StoreRawCert treats add_cert as taking ownership and frees twice */
#define DYN_X509_STORE_add_cert(s, c, m) (DYN_X509_free(c, m), DYN_X509_STORE_add_cert(s, c, m))
#endif
#include X509_SRC
#undef malloc
#undef free
#undef DYN_X509_EXTENSION_free
#undef DYN_X509_STORE_add_cert

/* DER input in an exact-size buffer, so any over-read is visible. */
static unsigned char* g_der[8];
static int g_der_n;
static struct RawX509Cert raw_cert(void)
{
    struct RawX509Cert r;
#if defined(__CPROVER__) && defined(CBMC_CASE)
    r.size = CBMC_CASE < 2 ? 2 : 1 + choose(3);
#else
    r.size = 1 + choose(3);
#endif
    unsigned char* p = raw_alloc(r.size);
    for (size_t i = 0; i < r.size; i++) {
        p[i] = 0x30;
    }
    r.content = p;
    g_der[g_der_n++] = p;
    return r;
}

static void sc_names(int csr)
{
    struct ByteArrayResult res;
    struct RawX509Cert in = raw_cert();
    g_rec_n = 0;
    int type;
#ifdef __CPROVER__
    int want = g_shape[CBMC_SHAPE][0];
#else
    static const int wants[] = {GEN_DNS, GEN_EMAIL, GEN_IPADD};
    int want = wants[choose(3)];
#endif
    switch (want) {
        case GEN_DNS:
            type = GEN_DNS;
            (csr ? DYN_CJGetX509CsrDnsNames : DYN_CJGetX509DnsNames)(in.content, in.size, &res, &g_msg);
            break;
        case GEN_EMAIL:
            type = GEN_EMAIL;
            (csr ? DYN_CJGetX509CsrEmailAddresses : DYN_CJGetX509EmailAddresses)(in.content, in.size, &res, &g_msg);
            break;
        default:
            type = GEN_IPADD;
            (csr ? DYN_CJGetX509CsrIpAddresses : DYN_CJGetX509IpAddresses)(in.content, in.size, &res, &g_msg);
            break;
    }
    if (res.buffer == NULL) {
        VERIFY_ASSERT_MSG(res.size == 0, "no buffer implies size 0");
        return;
    }
    size_t k = 0;
    for (int i = 0; i < g_rec_n; i++) {
        if (g_rec_type[i] != type) {
            continue;
        }
        VERIFY_ASSERT(k < res.size);
        struct ByteResult* b = &res.buffer[k++];
        if (b->buffer == NULL) {
            VERIFY_ASSERT_MSG(b->size == 0, "failed clone reports size 0");
        } else {
            VERIFY_ASSERT(b->size == (size_t)g_rec_len[i]);
            VERIFY_ASSERT(b->buffer[0] == g_rec_byte[i] && b->buffer[b->size - 1] == g_rec_byte[i]);
        }
        h_free(b->buffer);
    }
    VERIFY_ASSERT_MSG(k == res.size, "one result per matching name");
    h_free(res.buffer);
}

static void sc_key_usage(void)
{
    struct RawX509Cert in = raw_cert();
    g_ku_len = 0;
    uint16_t got = DYN_CJGetX509KeyUsage(in.content, in.size, &g_msg);
    uint16_t want = 0;
    if (g_ku_len > 0) {
        want = g_ku[0];
    }
    if (g_ku_len > 1 && (g_ku[1] & 0x80) != 0) {
        want |= 0x0100;
    }
    VERIFY_ASSERT(got == want);
}

static void sc_ext_key_usage(void)
{
    struct UInt16Result res;
    struct RawX509Cert in = raw_cert();
    g_eku_n = 0;
    DYN_CJGetX509ExtKeyUsage(in.content, in.size, &res, &g_msg);
    VERIFY_ASSERT(res.size == (res.buffer == NULL ? 0 : (size_t)g_eku_n));
    for (size_t i = 0; i < res.size; i++) {
        VERIFY_ASSERT(res.buffer[i] <= CJ_TIME_STAMPING);
        VERIFY_ASSERT_MSG((res.buffer[i] == CJ_ANY_KEY) == (g_eku_nid[i] == NID_anyExtendedKeyUsage),
            "only anyExtendedKeyUsage is reported as AnyKey");
    }
    h_free(res.buffer);
}

static void sc_create(void)
{
    struct X509CertInfo info = {"1F", "20250101000000Z", "20350101000000Z", choose(2) ? "DNS:a" : "",
        choose(2) ? "critical" : "", choose(2) ? "serverAuth" : ""};
    int k = 0;
    void* c = DYN_CJCreateCert(&k, &k, &k, choose(2) ? &k : NULL, &k, &info, &g_msg);
    DYN_CJCertFree(c, &g_msg);
}

static void sc_verify(void)
{
    struct RawX509Cert cert = raw_cert();
    struct RawX509Cert roots[2];
    struct RawX509Cert inter[2];
    struct RawX509CertArray ra = {roots, choose(NMAX > 2 ? 3 : 2)};
    struct RawX509CertArray ia = {inter, choose(3)};
    for (size_t i = 0; i < ra.size; i++) {
        roots[i] = raw_cert();
    }
    for (size_t i = 0; i < ia.size; i++) {
        inter[i] = raw_cert();
    }
    g_ctx_ready = 0;
    int r = DYN_CJVerifyX509Cert(&cert, &ra, &ia, 1, &g_msg);
    VERIFY_ASSERT(r >= -1 && r <= 1);
    VERIFY_ASSERT_MSG(r != 1 || g_ctx_ready, "success is only reported after a configured verification");
}

static void sc_csr_build(void)
{
    char name[2] = "n";
    void* names = DYN_CJNameStackNew(&g_msg);
    int added = names == NULL ? 0 : DYN_CJAddName(names, GEN_DNS, name, &g_msg);
    VERIFY_ASSERT(added >= 0 && added <= 1);
    void* req = DYN_CJX509ReqNew(&g_msg);
    void* subj = DYN_CJNameNew(&g_msg);
    (void)DYN_CJX509NameAddEntry(subj, name, 1, name, &g_msg);
    (void)DYN_CJX509ReqSetSubject(req, subj, &g_msg);
    (void)DYN_CJReqAddExtension(req, names, &g_msg);
    DYN_CJNameFree(subj, &g_msg);
    DYN_CJNameStackFree(names, &g_msg);
    DYN_CJX509ReqFree(req, &g_msg);
}

static void sc_strict_der(void)
{
    struct RawX509Cert in = raw_cert();
    const unsigned char* start = in.content;
    long len = (long)in.size;
    unsigned which = choose(3);
    void* p = which == 0 ? DYN_CJGetPubKeyPtr(&in.content, len, &g_msg)
            : which == 1 ? DYN_CJGetPriKeyPtr(&in.content, len, &g_msg)
                         : DYN_CJGetNamePtr(&in.content, len, &g_msg);
    VERIFY_ASSERT_MSG(p == NULL || in.content == start + len, "trailing bytes are rejected");
    if (which == 2) {
        DYN_CJNameFree(p, &g_msg);
    } else {
        DYN_CJKeyFree(p, &g_msg);
    }
}

static void run_one(void)
{
    g_msg.found = true;
    g_der_n = 0;
    switch (pick_case(8)) {
        case 0: sc_names(0); break;
        case 1: sc_names(1); break;
        case 2: sc_key_usage(); break;
        case 3: sc_ext_key_usage(); break;
        case 4: sc_create(); break;
        case 5: sc_verify(); break;
        case 6: sc_csr_build(); break;
        default: sc_strict_der(); break;
    }
    for (int i = 0; i < g_der_n; i++) {
        free(g_der[i]);
    }
    VERIFY_ASSERT_MSG(g_ossl_live == 0, "OpenSSL object balance: no leak on any path");
    VERIFY_ASSERT_MSG(g_heap_live == 0, "result heap balance: no leak on any path");
}

int main(void)
{
#ifdef __CPROVER__
    run_one();
#else
    enum { ROUNDS = 300000 };
    for (int i = 1; i <= ROUNDS; i++) {
        g_seed = (uint64_t)i * 0x9E3779B97F4A7C15ull;
        run_one();
    }
    printf("harness_x509_der: PASS (%d fuzz rounds)\n", ROUNDS);
#endif
    return 0;
}
