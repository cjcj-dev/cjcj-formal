/*
 * Direct-source harness for src/stdx/crypto/x509/native/der_cert.c.
 *
 * OpenSSL is modelled with real heap objects counted per kind, so a leak, a double free, a wrong destructor or a read past a buffer shows.
 * Any call may fail, and a failure may also mean that the symbol was not found (DynMsg.found), as in dynamicLoader.
 *
 * TK_CASE 0 create a certificate   1 SAN lists of a certificate   2 SAN lists of a CSR   3 extended key usage   (TK_LEN: bit mask of matching entries,
 *         for SAN lists plus 8 * kind: DNS, email, IP)
 *         4 key usage (TK_LEN bytes)   5 verification (TK_LEN: 4 * roots + intermediates)   6 key and name parsing   7 CSR building
 */
#include "cc_common.h"
#include "opensslSymbols.h"
#include <openssl/x509v3.h>
#define malloc tk_malloc
#define free tk_free
#ifdef NEGATIVE_CONTROL
#define DYN_X509_free(c, m) ((void)(c)) /* production code with the certificate release removed */
#endif
#include TK_SRC
#undef malloc
#undef free
#undef DYN_X509_free

_Static_assert(NID_key_usage == 83 && NID_subject_alt_name == 85 && NID_ext_key_usage == 126 && NID_server_auth == 129 && NID_client_auth == 130 &&
    NID_code_sign == 131 && NID_email_protect == 132 && NID_time_stamp == 133 && NID_OCSP_sign == 180 && NID_anyExtendedKeyUsage == 910 &&
    GEN_EMAIL == 1 && GEN_DNS == 2 && GEN_IPADD == 7 && KU_DECIPHER_ONLY == 0x8000, "the stub constants are OpenSSL's");

#define N 3
#ifdef __CPROVER__
#define TK_ROOTS (TK_LEN / 4)
#define TK_INTERS (TK_LEN % 4)
#else
static int g_roots, g_inters;
#define TK_ROOTS g_roots
#define TK_INTERS g_inters
#endif
enum { F_VERSION = 1, F_SERIAL = 2, F_BEFORE = 4, F_AFTER = 8, F_SUBJECT = 16, F_ISSUER = 32, F_PUBKEY = 64, F_SIGNED = 128 };
struct x509_st { unsigned char tag; unsigned set; int exts; };
struct X509_req_st { unsigned set; int exts; };
struct X509_name_st { int entries; };
struct bignum_st { int v; };
struct evp_pkey_st { unsigned char secret; };
struct asn1_object_st { int nid; };
struct X509_extension_st { struct asn1_object_st obj; };
struct X509_VERIFY_PARAM_st { bool timed; time_t when; };
struct stk { int n; int kind; void* v[N]; };
struct x509_store_st { int n; };
struct x509_store_ctx_st { struct X509_VERIFY_PARAM_st param; bool ready; };
struct gname { GENERAL_NAME g; ASN1_STRING s; unsigned char b[4]; }; /* the text ends where the object ends */
struct bits { ASN1_BIT_STRING s; unsigned char b[4]; };

static DynMsg g_msg;
static int g_pushKind;     /* what the scenario pushes on a new stack */
static bool g_extGiven;    /* the parsed extension reached the production code */
static int g_wanted;       /* SAN type that the mask selects */
static unsigned g_mask;
static unsigned g_usageLen;
static unsigned char g_usage[4];
static unsigned char g_text[N][4];
static int g_nids[N];
static time_t g_when;
static int g_verdict;
static bool g_verified;    /* the verifier ran */
static bool g_sanPresent;  /* the parsed object has a SAN extension */
static const int g_len[N] = {2, 0, 3};

static bool bad(DynMsg* m)
{
    if (!tk_fail()) {
        return false;
    }
    if (pick(2) != 0) {
        m->found = false;
    }
    return true;
}
static void* sure(int kind, size_t size) { g_live[kind]++; return xalloc(size); }
static void* make(int kind, size_t size, DynMsg* m) { return bad(m) ? NULL : sure(kind, size); }

/* ---- certificate ---- */
static X509* new_x509(unsigned char tag, DynMsg* m) { X509* c = make(L_X509, sizeof *c, m); if (c != NULL) { *c = (X509){tag, 0, 0}; } return c; }
X509* DYN_X509_new(DynMsg* m) { return new_x509('n', m); }
void DYN_X509_free(void* c, DynMsg* m) { (void)m; obj_free(L_X509, c); }
static int set(X509* c, unsigned what, bool arg, DynMsg* m)
{
    if (bad(m) || c == NULL || !arg) {
        return 0;
    }
    VERIFY_ASSERT_MSG((c->set & F_SIGNED) == 0, "nothing changes after signing");
    c->set |= what;
    return 1;
}
int DYN_X509_set_version(X509* c, long v, DynMsg* m) { VERIFY_ASSERT_MSG(v == 2, "version 3 is encoded as 2"); return set(c, F_VERSION, true, m); }
int DYN_X509_set_serialNumber(X509* c, ASN1_INTEGER* i, DynMsg* m) { VERIFY_ASSERT(i != NULL && i->length == 5); return set(c, F_SERIAL, true, m); }
int DYN_X509_set1_notBefore(X509* c, const ASN1_TIME* t, DynMsg* m) { VERIFY_ASSERT(t == NULL || t->length == 'b'); return set(c, F_BEFORE, t != NULL, m); }
int DYN_X509_set1_notAfter(X509* c, const ASN1_TIME* t, DynMsg* m) { VERIFY_ASSERT(t == NULL || t->length == 'a'); return set(c, F_AFTER, t != NULL, m); }
int DYN_X509_set_subject_name(X509* c, const X509_NAME* n, DynMsg* m) { return set(c, F_SUBJECT, n != NULL, m); }
int DYN_X509_set_issuer_name(X509* c, const X509_NAME* n, DynMsg* m) { return set(c, F_ISSUER, n != NULL, m); }
int DYN_X509_set_pubkey(X509* c, EVP_PKEY* k, DynMsg* m) { return set(c, F_PUBKEY, k != NULL, m); }
int DYN_X509_sign(X509* c, EVP_PKEY* k, const EVP_MD* md, DynMsg* m) { (void)md; return set(c, F_SIGNED, k != NULL, m); }
int DYN_X509_add_ext(X509* c, X509_EXTENSION* e, int loc, DynMsg* m)
{
    VERIFY_ASSERT(e != NULL && loc == -1);
    if (!set(c, 0, true, m)) {
        return 0;
    }
    c->exts++;
    return 1;
}
ASN1_INTEGER* DYN_ASN1_INTEGER_new(DynMsg* m) { ASN1_INTEGER* i = make(L_INT, sizeof *i, m); if (i != NULL) { i->length = 0; } return i; }
void DYN_ASN1_INTEGER_free(ASN1_INTEGER* i, DynMsg* m) { (void)m; obj_free(L_INT, i); }
BIGNUM* DYN_BN_new(DynMsg* m) { BIGNUM* b = make(L_BN, sizeof *b, m); if (b != NULL) { b->v = 0; } return b; }
void DYN_BN_free(BIGNUM* b, DynMsg* m) { (void)m; obj_free(L_BN, b); }
int DYN_BN_hex2bn(BIGNUM** b, const char* s, DynMsg* m)
{
    VERIFY_ASSERT(s != NULL);
    if (bad(m)) {
        return 0;
    }
    if (*b == NULL) { /* like OpenSSL, allocates when the caller has none */
        *b = sure(L_BN, sizeof **b);
    }
    (*b)->v = 5;
    return 1;
}
ASN1_INTEGER* DYN_BN_to_ASN1_INTEGER(const BIGNUM* b, ASN1_INTEGER* i, DynMsg* m) { VERIFY_ASSERT(b != NULL && i != NULL); if (bad(m)) { return NULL; } i->length = b->v; return i; }
ASN1_TIME* DYN_ASN1_TIME_new(DynMsg* m) { ASN1_TIME* t = make(L_TIME, sizeof *t, m); if (t != NULL) { t->length = 0; } return t; }
void DYN_ASN1_TIME_free(ASN1_TIME* t, DynMsg* m) { (void)m; obj_free(L_TIME, t); }
int DYN_ASN1_TIME_set_string(ASN1_TIME* t, const char* s, DynMsg* m)
{
    VERIFY_ASSERT(s != NULL);
    if (bad(m)) {
        return 0;
    }
    if (t != NULL) { /* a NULL time only checks the syntax and succeeds */
        t->length = s[0];
    }
    return 1;
}

/* ---- extensions and stacks ---- */
static X509_EXTENSION* new_ext(int nid, DynMsg* m) { X509_EXTENSION* e = make(L_EXT, sizeof *e, m); if (e != NULL) { e->obj.nid = nid; } return e; }
X509_EXTENSION* DYN_X509V3_EXT_conf_nid(void* conf, X509V3_CTX* ctx, int nid, const char* v, DynMsg* m) { VERIFY_ASSERT(conf == NULL && ctx->db == NULL && v[0] != '\0'); return new_ext(nid, m); }
X509_EXTENSION* DYN_X509V3_EXT_i2d(int nid, int crit, void* names, DynMsg* m) { VERIFY_ASSERT(crit == 0 && names != NULL); return new_ext(nid, m); }
void DYN_X509_EXTENSION_free(X509_EXTENSION* e, DynMsg* m) { (void)m; obj_free(L_EXT, e); }
ASN1_OBJECT* DYN_X509_EXTENSION_get_object(X509_EXTENSION* e, DynMsg* m) { (void)m; return &e->obj; }
int DYN_OBJ_obj2nid(const ASN1_OBJECT* o, DynMsg* m) { (void)m; return o->nid; }
void* DYN_OPENSSL_sk_new_null(DynMsg* m) { struct stk* s = make(L_STACK, sizeof *s, m); if (s != NULL) { s->n = 0; s->kind = g_pushKind; } return s; }
int DYN_OPENSSL_sk_num(void* s, DynMsg* m) { (void)m; return s == NULL ? -1 : ((struct stk*)s)->n; }
void* DYN_OPENSSL_sk_value(void* p, int i, DynMsg* m)
{
    (void)m;
    struct stk* s = p;
    VERIFY_ASSERT_MSG(s != NULL && i >= 0 && i < s->n, "stack index in range");
    return s->v[i];
}
int DYN_OPENSSL_sk_push(void* p, void* e, DynMsg* m)
{
    struct stk* s = p;
    VERIFY_ASSERT(s != NULL && e != NULL && s->n < N);
    if (bad(m)) {
        return 0;
    }
    s->v[s->n++] = e;
    return s->n;
}
void DYN_OPENSSL_sk_free(void* s, DynMsg* m) { (void)m; obj_free(L_STACK, s); }
void DynPopFree(void* p, const char* name, DynMsg* m)
{
    (void)m;
    int kind = name[0] == 'G' ? L_GNAME : name[0] == 'A' ? L_OBJ : name[5] == 'E' ? L_EXT : L_X509;
    struct stk* s = p;
    if (s == NULL) {
        return;
    }
    VERIFY_ASSERT_MSG(s->kind == kind, "stack elements get their own destructor");
    for (int i = 0; i < N; i++) {
        if (i < s->n) {
            obj_free(kind, s->v[i]);
        }
    }
    obj_free(L_STACK, s);
}
static struct stk* full_stack(int kind) { struct stk* s = sure(L_STACK, sizeof *s); s->n = N; s->kind = kind; return s; }
static void* make_names(void)
{
    struct stk* s = full_stack(L_GNAME);
    for (int i = 0; i < N; i++) {
        struct gname* e = sure(L_GNAME, sizeof *e);
        e->g.type = (g_mask >> i & 1) != 0 ? g_wanted : 6; /* 6 is a URI */
        e->g.d.dNSName = &e->s;
        e->s.length = g_len[i];
        e->s.data = e->b + (4 - g_len[i]);
        for (int k = 0; k < g_len[i]; k++) {
            e->s.data[k] = g_text[i][k];
        }
        s->v[i] = e;
    }
    g_extGiven = true;
    return s;
}
void* DYN_X509_get_ext_d2i(const X509* c, int nid, int* crit, int* idx, DynMsg* m)
{
    VERIFY_ASSERT(c != NULL && crit == NULL && idx == NULL);
    if (bad(m)) { /* also: the certificate has no such extension */
        return NULL;
    }
    if (nid == NID_subject_alt_name) {
        return make_names();
    }
    g_extGiven = true;
    if (nid == NID_key_usage) {
        struct bits* b = sure(L_BITS, sizeof *b);
        b->s.length = (int)g_usageLen;
        b->s.data = g_usageLen == 0 ? NULL : b->b + (4 - g_usageLen);
        for (unsigned i = 0; i < g_usageLen; i++) {
            b->s.data[i] = g_usage[i];
        }
        return b;
    }
    VERIFY_ASSERT(nid == NID_ext_key_usage);
    struct stk* s = full_stack(L_OBJ);
    for (int i = 0; i < N; i++) {
        struct asn1_object_st* o = sure(L_OBJ, sizeof *o);
        o->nid = g_nids[i];
        s->v[i] = o;
    }
    return s;
}
void* DYN_X509V3_EXT_d2i(X509_EXTENSION* e, DynMsg* m) { VERIFY_ASSERT(e->obj.nid == NID_subject_alt_name); return bad(m) ? NULL : make_names(); }
int DYN_ASN1_STRING_length(const ASN1_STRING* s, DynMsg* m) { (void)m; return s->length; }
const unsigned char* DYN_ASN1_STRING_get0_data(const ASN1_STRING* s, DynMsg* m) { (void)m; return s->data; }
void DYN_ASN1_BIT_STRING_free(void* b, DynMsg* m) { (void)m; obj_free(L_BITS, b); }

/* ---- parsers: advance the cursor past what they used, or fail and leave it ---- */
static bool parse(const unsigned char** p, long n, DynMsg* m)
{
    VERIFY_ASSERT(p != NULL && *p != NULL);
    if (n <= 0) {
        return false;
    }
    TK_READABLE(*p, (size_t)n);
    return !bad(m);
}
X509* DYN_d2i_X509(X509** a, const unsigned char** p, long n, DynMsg* m)
{
    VERIFY_ASSERT(a == NULL);
    if (!parse(p, n, m)) {
        return NULL;
    }
    X509* c = sure(L_X509, sizeof *c);
    *c = (X509){(*p)[0], 0, 0};
    *p += n;
    return c;
}
static long g_used; /* bytes of the input that the value took */
static EVP_PKEY* parse_key(const unsigned char** p, long n, DynMsg* m)
{
    if (!parse(p, n, m)) {
        return NULL;
    }
    EVP_PKEY* k = sure(L_PKEY, sizeof *k);
    k->secret = 0xA5;
    *p += g_used;
    return k;
}
EVP_PKEY* DYN_d2i_PUBKEY(EVP_PKEY** a, const unsigned char** p, long n, DynMsg* m) { VERIFY_ASSERT(a == NULL); return parse_key(p, n, m); }
EVP_PKEY* DYN_d2i_AutoPrivateKey(EVP_PKEY** a, const unsigned char** p, long n, DynMsg* m) { VERIFY_ASSERT(a == NULL); return parse_key(p, n, m); }
void DYN_EVP_PKEY_free(EVP_PKEY* k, DynMsg* m) { (void)m; if (k != NULL) { VERIFY_ASSERT(k->secret == 0xA5); k->secret = 0; } obj_free(L_PKEY, k); } /* wipes, like OpenSSL */
void* DYN_d2i_X509_NAME(void** a, const unsigned char** p, long n, DynMsg* m)
{
    VERIFY_ASSERT(a == NULL);
    if (!parse(p, n, m)) {
        return NULL;
    }
    *p += g_used;
    return sure(L_XNAME, sizeof(X509_NAME));
}
X509_REQ* DYN_d2i_X509_REQ(X509_REQ** a, const unsigned char** p, long n, DynMsg* m) { VERIFY_ASSERT(a == NULL); return parse(p, n, m) ? sure(L_REQ, sizeof(X509_REQ)) : NULL; }
static int write_der(void* v, unsigned char** out, DynMsg* m) { if (v == NULL || bad(m)) { return -1; } if (out != NULL) { *out = NULL; } return 4; }
int DYN_i2d_X509(void* c, unsigned char** out, DynMsg* m) { return write_der(c, out, m); }
int DYN_i2d_X509_NAME(void* n, unsigned char** out, DynMsg* m) { return write_der(n, out, m); }
int DYN_i2d_X509_REQ(void* r, unsigned char** out, DynMsg* m) { return write_der(r, out, m); }

/* ---- verification ---- */
X509_STORE* DYN_X509_STORE_new(DynMsg* m) { X509_STORE* s = make(L_STORE, sizeof *s, m); if (s != NULL) { s->n = 0; } return s; }
void DYN_X509_STORE_free(X509_STORE* s, DynMsg* m) { (void)m; obj_free(L_STORE, s); }
unsigned long DYN_ERR_get_error(DynMsg* m) { (void)m; return 0; }
char* DYN_ERR_clear_error(DynMsg* m) { (void)m; return NULL; }
int DYN_X509_STORE_add_cert(X509_STORE* s, X509* c, DynMsg* m) { VERIFY_ASSERT_MSG(c->tag == 'r', "only roots become trust anchors"); if (bad(m)) { return 0; } s->n++; return 1; }
X509_STORE_CTX* DYN_X509_STORE_CTX_new(DynMsg* m) { X509_STORE_CTX* c = make(L_CTX, sizeof *c, m); if (c != NULL) { c->ready = c->param.timed = false; } return c; }
void DYN_X509_STORE_CTX_free(X509_STORE_CTX* c, DynMsg* m) { (void)m; obj_free(L_CTX, c); }
int DYN_X509_STORE_CTX_init(X509_STORE_CTX* c, X509_STORE* s, X509* leaf, STACK_OF(X509)* chain, DynMsg* m)
{
    struct stk* u = (struct stk*)chain;
    VERIFY_ASSERT_MSG(leaf->tag == 'l' && s->n == TK_ROOTS && (u == NULL ? 0 : u->n) == TK_INTERS, "leaf, every root and every intermediate are used");
    for (int i = 0; i < N; i++) {
        VERIFY_ASSERT_MSG(u == NULL || i >= u->n || ((X509*)u->v[i])->tag == 'i', "intermediates stay untrusted");
    }
    if (bad(m)) {
        return 0;
    }
    c->ready = true;
    return 1;
}
X509_VERIFY_PARAM* DYN_X509_STORE_CTX_get0_param(const X509_STORE_CTX* c, DynMsg* m) { return bad(m) ? NULL : (X509_VERIFY_PARAM*)&c->param; }
void DYN_X509_VERIFY_PARAM_set_time(X509_VERIFY_PARAM* p, time_t t, DynMsg* m) { if (tk_fail()) { m->found = false; return; } p->timed = true; p->when = t; }
int DYN_X509_verify_cert(X509_STORE_CTX* c, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT_MSG(c->ready && c->param.timed && c->param.when == g_when, "the chain is checked at the caller's time");
    g_verified = true;
    g_verdict = (int)pick(3) - 1;
    return g_verdict;
}

/* ---- names and requests ---- */
void* DYN_a2i_GENERAL_NAME(void* out, const void* method, X509V3_CTX* ctx, int type, const char* v, int nc, DynMsg* m) { VERIFY_ASSERT(out == NULL && method == NULL && ctx == NULL && type == GEN_DNS && v != NULL && nc == 0); return make(L_GNAME, sizeof(struct gname), m); }
void DYN_GENERAL_NAME_free(void* n, DynMsg* m) { (void)m; obj_free(L_GNAME, n); }
X509_NAME* DYN_X509_NAME_new(DynMsg* m) { X509_NAME* n = make(L_XNAME, sizeof *n, m); if (n != NULL) { n->entries = 0; } return n; }
void DYN_X509_NAME_free(X509_NAME* n, DynMsg* m) { (void)m; obj_free(L_XNAME, n); }
int DYN_X509_NAME_add_entry_by_txt(X509_NAME* n, char* f, int type, const unsigned char* v, int len, int loc, int set0, DynMsg* m) { VERIFY_ASSERT(f != NULL && type == 0x1001 && v != NULL && len == -1 && loc == -1 && set0 == 0); if (n == NULL || bad(m)) { return 0; } n->entries++; return 1; }
X509_REQ* DYN_X509_REQ_new(DynMsg* m) { X509_REQ* r = make(L_REQ, sizeof *r, m); if (r != NULL) { *r = (X509_REQ){0, 0}; } return r; }
void DYN_X509_REQ_free(void* r, DynMsg* m) { (void)m; obj_free(L_REQ, r); }
STACK_OF(X509_EXTENSION)* DYN_X509_REQ_get_extensions(X509_REQ* r, DynMsg* m)
{
    VERIFY_ASSERT(r != NULL);
    if (bad(m)) {
        return NULL;
    }
    struct stk* s = full_stack(L_EXT);
    unsigned san = pick(N + 1); /* N: no SAN extension */
    g_sanPresent = san < N;
    for (unsigned i = 0; i < N; i++) {
        X509_EXTENSION* e = sure(L_EXT, sizeof *e);
        e->obj.nid = i == san ? NID_subject_alt_name : NID_key_usage;
        s->v[i] = e;
    }
    return (STACK_OF(X509_EXTENSION)*)s;
}
static int req_set(X509_REQ* r, unsigned what, bool arg, DynMsg* m) { if (r == NULL || !arg || bad(m)) { return 0; } r->set |= what; return 1; }
int DYN_X509_REQ_set_subject_name(X509_REQ* r, const X509_NAME* n, DynMsg* m) { return req_set(r, F_SUBJECT, n != NULL, m); }
int DYN_X509_REQ_set_pubkey(X509_REQ* r, EVP_PKEY* k, DynMsg* m) { return req_set(r, F_PUBKEY, k != NULL, m); }
int DYN_X509_REQ_sign(X509_REQ* r, EVP_PKEY* k, const EVP_MD* md, DynMsg* m) { (void)md; return req_set(r, F_SIGNED, k != NULL, m); }
int DYN_X509_REQ_add_extensions(X509_REQ* r, const STACK_OF(X509_EXTENSION)* e, DynMsg* m) { VERIFY_ASSERT(((const struct stk*)e)->n == 1); if (bad(m)) { return 0; } r->exts++; return 1; }

/* ==== scenarios ==== */
static void start(void)
{
    TK_START();
    g_msg = (DynMsg){true, NULL};
    g_extGiven = false;
    g_verdict = -1;
    g_verified = false;
    g_sanPresent = true;
}

static void run_create(void)
{
    start();
    X509_NAME issuer = {1}, subject = {1};
    EVP_PKEY key = {0xA5};
    bool self = pick(2) != 0; /* no subject */
    bool san = pick(2) != 0;
    struct X509CertInfo info = {"5", "b", "a", san ? "DNS:x" : "", "cA", ""};
#ifdef FIND_EXT_STRING_NULL
    info.extKeyUsage = NULL;
#endif
    X509* c = DYN_CJCreateCert(&key, &key, &issuer, self ? NULL : &subject, NULL, &info, &g_msg);
    VERIFY_ASSERT_MSG(c != NULL || g_failed, "without a failure a certificate is made");
    if (c != NULL) {
        unsigned all = F_VERSION | F_SERIAL | F_BEFORE | F_AFTER | F_ISSUER | F_PUBKEY | F_SIGNED | (self ? 0 : F_SUBJECT);
        VERIFY_ASSERT_MSG(c->set == all && c->exts == (san ? 2 : 1), "a returned certificate is complete and signed");
        unsigned char* der = NULL;
        int n = DYN_CJGetCertLen(c, &der, &g_msg);
        VERIFY_ASSERT(n == 4 || n == -1);
    }
    DYN_CJCertFree(c, &g_msg);
    VERIFY_ASSERT_MSG(key.secret == 0xA5, "the caller keeps its key");
    expect_clean();
}

static void run_names(bool csr, unsigned kind, unsigned mask)
{
    start();
    unsigned char* der = xalloc(2);
    tk_fill(der, 2);
    for (int i = 0; i < N; i++) {
        tk_fill(g_text[i], 4);
    }
    g_mask = mask;
    size_t want = (mask & 1) + (mask >> 1 & 1) + (mask >> 2 & 1);
#ifdef __CPROVER__
    g_sizes[0] = want * sizeof(struct ByteResult);
    g_sizes[1] = (size_t)g_len[0];
    g_sizes[2] = (size_t)g_len[2];
#endif
    struct ByteArrayResult r = {(struct ByteResult*)der, 77};
    g_wanted = kind == 0 ? GEN_DNS : kind == 1 ? GEN_EMAIL : GEN_IPADD;
    if (kind == 0) {
        (csr ? DYN_CJGetX509CsrDnsNames : DYN_CJGetX509DnsNames)(der, 2, &r, &g_msg);
    } else if (kind == 1) {
        (csr ? DYN_CJGetX509CsrEmailAddresses : DYN_CJGetX509EmailAddresses)(der, 2, &r, &g_msg);
    } else {
        (csr ? DYN_CJGetX509CsrIpAddresses : DYN_CJGetX509IpAddresses)(der, 2, &r, &g_msg);
    }
    (csr ? DYN_CJGetX509CsrDnsNames : DYN_CJGetX509DnsNames)(der, 2, NULL, &g_msg);
    VERIFY_ASSERT_MSG(r.buffer == NULL ? r.size == 0 : g_extGiven && want > 0 && r.size == want, "the list is empty or has every matching name");
    VERIFY_ASSERT_MSG(g_failed || r.size == (g_sanPresent ? want : 0), "without a failure every matching name is there");
#ifdef FIND_SAN_OOM_SILENT
    VERIFY_ASSERT_MSG(!g_extGiven || g_msg.found == false || r.size == want, "a failed allocation is not reported as fewer names");
#endif
    if (r.buffer != NULL) {
        size_t at = 0;
        for (int i = 0; i < N; i++) {
            if ((mask >> i & 1) != 0) {
                struct ByteResult* e = &r.buffer[at++];
                VERIFY_ASSERT_MSG(g_failed || e->buffer != NULL || g_len[i] == 0, "without a failure no name is lost");
                VERIFY_ASSERT_MSG(e->buffer == NULL ? e->size == 0 : e->size == (size_t)g_len[i], "a name has its own length or is empty");
                for (int k = 0; k < g_len[i]; k++) {
                    VERIFY_ASSERT_MSG(e->buffer == NULL || e->buffer[k] == g_text[i][k], "names are copied in order");
                }
                tk_free(e->buffer);
            }
        }
        tk_free(r.buffer);
    }
    VERIFY_ASSERT_MSG(DataClone(der, 0) == NULL && DataClone(NULL, 1) == NULL && DataClone(der, (size_t)INT32_MAX + 1) == NULL && DataClone(der, SIZE_MAX) == NULL,
        "an oversized length is refused before any read");
    free(der);
    expect_clean();
}

static void run_eku(unsigned mask)
{
    static const int known[7] = {NID_anyExtendedKeyUsage, NID_server_auth, NID_client_auth, NID_email_protect, NID_code_sign, NID_OCSP_sign, NID_time_stamp};
    start();
    unsigned char der[2] = {'l', 0};
    uint16_t want[N] = {0};
    size_t n = 0;
    for (int i = 0; i < N; i++) {
        unsigned k = pick(7);
        g_nids[i] = (mask >> i & 1) != 0 ? known[k] : 1000;
        if ((mask >> i & 1) != 0) {
            want[n++] = (uint16_t)k;
        }
    }
    size_t want_n = n > 0 ? n : 1;
#ifdef __CPROVER__
    g_sizes[0] = want_n * sizeof(uint16_t);
#endif
    struct UInt16Result r = {want, 9};
#ifdef FIND_EKU_RESULT_NULL
    DYN_CJGetX509ExtKeyUsage(der, 2, NULL, &g_msg);
#endif
    DYN_CJGetX509ExtKeyUsage(der, 2, &r, &g_msg);
    VERIFY_ASSERT_MSG(r.buffer == NULL ? r.size == 0 : g_extGiven && r.size == want_n, "the list is empty or has every known purpose (or unknown sentinel)");
    VERIFY_ASSERT_MSG(g_failed || r.size == want_n, "without a failure every known purpose (or unknown sentinel) is there");
#ifdef FIND_EKU_UNKNOWN_DROPPED
    VERIFY_ASSERT_MSG(!g_extGiven || r.size != 0 || n > 0, "a purpose list with only unknown OIDs differs from no list");
#endif
    if (r.buffer != NULL) {
        if (n == 0) {
            VERIFY_ASSERT_MSG(r.size == 1 && r.buffer[0] == CJ_UNKNOWN_EXT_KEY_USAGE, "unknown-only EKU emits dedicated sentinel");
        } else {
            for (size_t i = 0; i < n; i++) {
                VERIFY_ASSERT_MSG(r.buffer[i] == want[i], "purposes keep their order and meaning");
            }
        }
    }
    tk_free(r.buffer);
    expect_clean();
}

static void run_usage(unsigned len)
{
    start();
    unsigned char der[2] = {'l', 0};
    g_usageLen = len;
    tk_fill(g_usage, 4);
    unsigned got = DYN_CJGetX509KeyUsage(der, 2, &g_msg);
    unsigned want = (len > 0 ? g_usage[0] : 0U) | (len > 1 && (g_usage[1] & 0x80U) != 0 ? 0x100U : 0U);
    VERIFY_ASSERT(g_failed || g_extGiven);
    VERIFY_ASSERT_MSG(got == (g_extGiven ? want : 0U), "key usage bits, with decipherOnly moved to 0x100");
    expect_clean();
}

static void run_verify(void)
{
    start();
    unsigned char* der = xalloc(2 * (1 + 2 * N)); /* leaf, roots, intermediates, two bytes each */
    struct RawX509Cert raw[1 + 2 * N];
    for (int i = 0; i < 1 + 2 * N; i++) {
        der[2 * i] = i == 0 ? 'l' : i <= N ? 'r' : 'i';
        der[2 * i + 1] = 0;
        raw[i] = (struct RawX509Cert){der + 2 * i, 2};
    }
    struct RawX509CertArray roots = {raw + 1, (size_t)TK_ROOTS}, inters = {raw + 1 + N, (size_t)TK_INTERS};
    g_pushKind = L_X509;
    int64_t when = (int64_t)any64();
    g_when = (time_t)when;
    int rc = DYN_CJVerifyX509Cert(raw, &roots, &inters, when, &g_msg);
    VERIFY_ASSERT_MSG(rc == g_verdict, "only the verifier's own verdict can be success");
    VERIFY_ASSERT_MSG(g_failed || g_verified, "without a failure the chain is verified");
#ifdef FIND_CONTENT_ADVANCED
    VERIFY_ASSERT_MSG(raw[0].content == der, "the caller's certificate pointers are left alone");
#endif
    free(der);
    expect_clean();
}

static void run_parse(void)
{
    start();
    unsigned char* der = xalloc(4);
    tk_fill(der, 4);
    g_used = 1 + (long)pick(4);
    const unsigned char* p = der;
    void* k = DYN_CJGetPubKeyPtr(&p, 4, &g_msg);
    VERIFY_ASSERT_MSG(k == NULL ? g_failed || g_used != 4 : g_used == 4, "exactly the inputs without trailing data are accepted");
    DYN_CJKeyFree(k, &g_msg);
    p = der;
    k = DYN_CJGetPriKeyPtr(&p, 4, &g_msg);
    VERIFY_ASSERT_MSG(k == NULL ? g_failed || g_used != 4 : g_used == 4, "exactly the inputs without trailing data are accepted");
    DYN_CJKeyFree(k, &g_msg);
    p = der;
    k = DYN_CJGetNamePtr(&p, 4, &g_msg);
    VERIFY_ASSERT_MSG(k == NULL ? g_failed || g_used != 4 : g_used == 4, "exactly the inputs without trailing data are accepted");
    DYN_CJNameFree(k, &g_msg);
    p = der;
    VERIFY_ASSERT(DYN_CJGetPubKeyPtr(&p, 0, &g_msg) == NULL && DYN_CJGetPriKeyPtr(&p, 0, &g_msg) == NULL && DYN_CJGetNamePtr(&p, 0, &g_msg) == NULL && p == der);
    free(der);
    expect_clean(); /* a refused private key went through EVP_PKEY_free, which wipes it */
}

static void run_request(void)
{
    start();
    EVP_PKEY key = {0xA5};
    g_pushKind = L_GNAME;
    void* names = DYN_CJNameStackNew(&g_msg);
    X509_NAME* name = DYN_CJNameNew(&g_msg);
    X509_REQ* req = DYN_CJX509ReqNew(&g_msg);
    char text[] = "x";
    VERIFY_ASSERT(DYN_CJX509NameAddEntry(name, text, 0x1001, text, &g_msg) == (name != NULL && name->entries == 1));
    if (names != NULL && req != NULL) {
        int added = 0;
        for (int i = 0; i < 2; i++) {
            int rc = DYN_CJAddName(names, GEN_DNS, text, &g_msg);
            added += rc > 0;
            VERIFY_ASSERT_MSG(DYN_OPENSSL_sk_num(names, &g_msg) == added && (rc <= 0 || rc == added), "a name is owned by the list or freed");
        }
        g_pushKind = L_EXT;
        int rc = DYN_CJReqAddExtension(req, names, &g_msg);
        VERIFY_ASSERT_MSG((rc > 0) == (req->exts == 1), "success means that the request has the extension");
        rc = DYN_CJX509ReqSetSubject(req, name, &g_msg) + DYN_CJX509ReqSetPubkey(req, &key, &g_msg) + DYN_CJX509ReqSign(req, &key, NULL, &g_msg);
        VERIFY_ASSERT((rc == 3) == (req->set == (F_SUBJECT | F_PUBKEY | F_SIGNED)));
    }
    VERIFY_ASSERT_MSG(g_failed || (req->exts == 1 && req->set == (F_SUBJECT | F_PUBKEY | F_SIGNED)), "without a failure the request is complete");
    char* der = NULL;
    VERIFY_ASSERT(DYN_CJGetX509ReqDer(req, &der, &g_msg) == -1 || req != NULL);
    VERIFY_ASSERT(DYN_CJGetNameDer(name, (unsigned char**)&der, &g_msg) == -1 || name != NULL);
    DYN_CJNameStackFree(names, &g_msg);
    DYN_CJNameFree(name, &g_msg);
    DYN_CJX509ReqFree(req, &g_msg);
    expect_clean();
}

#ifdef __CPROVER__
int main(void)
{
#if TK_CASE == 0
    run_create();
#elif TK_CASE == 1
    run_names(false, TK_LEN / 8, TK_LEN % 8);
#elif TK_CASE == 2
    run_names(true, TK_LEN / 8, TK_LEN % 8);
#elif TK_CASE == 3
    run_eku(TK_LEN);
#elif TK_CASE == 4
    run_usage(TK_LEN);
#elif TK_CASE == 5
    run_verify();
#elif TK_CASE == 6
    run_parse();
#else
    run_request();
#endif
    TK_REACHED();
    return 0;
}
#else
static void run_all(void)
{
    g_roots = (int)pick(N + 1);
    g_inters = (int)pick(N + 1);
    run_create();
    run_names(false, pick(3), pick(1U << N));
    run_names(true, pick(3), pick(1U << N));
    run_eku(pick(1U << N));
    run_usage(pick(4));
    run_verify();
    run_parse();
    run_request();
}
int main(void)
{
    tk_fuzz();
    return 0;
}
#endif
