/*
 * Direct-source harness for src/stdx/net/tls/native/provider_helper.c. (rootca.c is entirely inside #ifdef _WIN32, so on
 * this platform it is an empty translation unit and there is nothing to verify.)
 *
 * TK_CASE 0 issuer/serial digest, key id allocation   1 DER to key id   2 key accessors   3 group name to order bits, log level
 */
#include "tls_common.h"
#include "opensslSymbols.h"
#ifdef NEGATIVE_CONTROL
#define DYN_OPENSSL_secure_free(p, dynMsg) ((void)(p)) /* production code with its cleanup removed */
#endif
#define calloc tk_calloc
#define free tk_free
#include TK_SRC
#undef calloc
#undef free
#undef DYN_OPENSSL_secure_free

struct x509_st { int unused; };
struct X509_name_st { int unused; };
static unsigned char g_serial;
static struct X509_name_st g_issuer;
static unsigned char g_digest[32];
static size_t g_hashed;
static DynMsg g_msg = {true, NULL};
int8_t LOG_LEVEL = KEYLESS_LOG_OFF;

DynMsg* KeylessProviderGetThreadDynMsg(void) { return tk_fail() ? NULL : &g_msg; }
bool KeylessCheckDynMsg(const DynMsg* m, const char* context) { VERIFY_ASSERT(context != NULL); return m == NULL || m->found; }

X509_NAME* DYN_X509_get_issuer_name(X509* x, DynMsg* m) { (void)m; VERIFY_ASSERT(x != NULL); return tk_fail() ? NULL : &g_issuer; }
ASN1_INTEGER* DYN_X509_get0_serialNumber(X509* x, DynMsg* m) { (void)m; VERIFY_ASSERT(x != NULL); return tk_fail() ? NULL : (ASN1_INTEGER*)(void*)&g_serial; }
static int i2d(unsigned char** out, int n) /* a negative length leaves *out alone, as OpenSSL does */
{
    VERIFY_ASSERT(*out == NULL);
    *out = obj_new(L_DER, (size_t)n);
    if (*out == NULL) {
        return -1;
    }
    memset(*out, 0x30, (size_t)n);
    return n;
}
int DYN_i2d_X509_NAME(void* x, unsigned char** out, DynMsg* m) { (void)m; VERIFY_ASSERT(x == &g_issuer); return i2d(out, 6); }
int DYN_i2d_ASN1_INTEGER(void* x, unsigned char** out, DynMsg* m) { (void)m; VERIFY_ASSERT(x == &g_serial); return i2d(out, 3); }
void DYN_OPENSSL_secure_free(void* p, DynMsg* m) { (void)m; obj_free(L_DER, p); } /* also frees ordinary OpenSSL memory */
int DYN_SHA256_Init(SHA256_CTX* c, DynMsg* m) { (void)m; TK_WRITABLE(c, sizeof(*c)); g_hashed = 0; return !tk_fail(); }
int DYN_SHA256_Update(SHA256_CTX* c, const void* p, size_t n, DynMsg* m)
{
    (void)m; (void)c;
    TK_READABLE(p, n);
    g_hashed += n;
    return !tk_fail();
}
int DYN_SHA256_Final(unsigned char* out, SHA256_CTX* c, DynMsg* m)
{
    (void)m; (void)c;
    VERIFY_ASSERT_MSG(g_hashed == 9, "issuer and serial are both hashed");
    TK_WRITABLE(out, 32);
    if (tk_fail()) {
        return 0;
    }
    for (int i = 0; i < 32; i++) {
#ifdef __CPROVER__
        g_digest[i] = nondet_uchar();
#else
        g_digest[i] = (unsigned char)pick(256);
#endif
        out[i] = g_digest[i];
    }
    return 1;
}
X509* DYN_d2i_X509(X509** out, const unsigned char** p, long n, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT(out == NULL && n >= 0);
    TK_READABLE(*p, (size_t)n);
    X509* x = n == 0 ? NULL : obj_new(L_X509, sizeof(*x));
    if (x != NULL) {
        *p += n;
    }
    return x;
}
void DYN_X509_free(void* x, DynMsg* m) { (void)m; obj_free(L_X509, x); }

static int unhex(char c) { return c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1; }
static void check_id(const char* id)
{
    unsigned i = pick(32);
    VERIFY_ASSERT_MSG(unhex(id[i * 2]) == g_digest[i] >> 4 && unhex(id[i * 2 + 1]) == (g_digest[i] & 15), "id is the digest in lower-case hex");
    VERIFY_ASSERT_MSG(id[64] == '\0', "id is terminated");
}

static void run_digest(void)
{
    TK_START();
    X509 cert = {0};
    char* out = xalloc(65);
    unsigned at = pick(65);
    memset(out, '#', 65);
    int ok = CertIssuerSerialSha256Hex(&cert, out, 65);
    VERIFY_ASSERT(ok == 0 || ok == 1);
    if (ok == 1) {
        check_id(out);
    } else {
        VERIFY_ASSERT_MSG(out[at] == '#', "failure writes nothing");
    }
    expect_clean();
    VERIFY_ASSERT(CertIssuerSerialSha256Hex(NULL, out, 65) == 0 && CertIssuerSerialSha256Hex(&cert, NULL, 65) == 0);
    VERIFY_ASSERT_MSG(CertIssuerSerialSha256Hex(&cert, out, 64) == 0 && CertIssuerSerialSha256Hex(&cert, out, 66) == 0, "only a 65-byte buffer is accepted");
    free(out);
    char* id = GetCertSha256Hex(&cert);
    if (id != NULL) {
        check_id(id);
    }
    tk_free(id);
    VERIFY_ASSERT(GetCertSha256Hex(NULL) == NULL);
    expect_clean();
}

static void run_cert_id(size_t length)
{
    TK_START();
    unsigned char* der = xalloc(8);
    memset(der, 0x30, 8);
    char* id = CJ_TLS_GetCertId(der + (8 - length), length);
    VERIFY_ASSERT(id == NULL || length > 0);
    if (id != NULL) {
        check_id(id);
    }
    tk_free(id);
    free(der);
    expect_clean();
}

static void run_accessors(int type)
{
    unsigned char n[2] = {1, 2};
    KeylessKey k;
    memset(&k, 0, sizeof(k));
    k.type = type;
    k.n = n;
    k.nLen = 2;
    bool rsa = type == KEYLESS_KEY_TYPE_RSA;
    VERIFY_ASSERT(KeylessKeyGetSize(&k) == (rsa ? 2u : type == KEYLESS_KEY_TYPE_EC ? 80u : 0u));
    VERIFY_ASSERT_MSG(KeylessKeyGetN(&k) == (rsa ? n : NULL) && KeylessKeyGetNLen(&k) == (rsa ? 2u : 0u), "the modulus is exposed for RSA only");
    VERIFY_ASSERT(KeylessKeyGetSize(NULL) == 0 && KeylessKeyGetN(NULL) == NULL && KeylessKeyGetNLen(NULL) == 0);
}

static const struct { const char* name; unsigned bits; } GROUPS[] = {
    {"P-256", 256}, {"p256", 256}, {"PRIME256V1", 256}, {"secp256r1", 256}, {"secp256k1", 256}, {"P-384", 384}, {"p384", 384},
    {"SECP384R1", 384}, {"p-521", 521}, {"P521", 521}, {"secp521r1", 521}, {"", 0}, {"P-25", 0}, {"P-2566", 0}, {"X25519", 0}};
#define GROUP_COUNT (sizeof(GROUPS) / sizeof(GROUPS[0]))

static void run_group(unsigned i)
{
    char* name = xalloc(16); /* arbitrary bytes, terminated in the last one */
    for (int k = 0; k < 16; k++) {
#ifdef __CPROVER__
        name[k] = (char)nondet_uchar();
#else
        name[k] = (char)pick(256);
#endif
    }
    name[15] = '\0';
    unsigned bits = GetEcOrderBitsFromGroup(name);
    VERIFY_ASSERT(bits == 0 || bits == 256 || bits == 384 || bits == 521);
    free(name);
    VERIFY_ASSERT(GetEcOrderBitsFromGroup(NULL) == 0);
    VERIFY_ASSERT_MSG(GetEcOrderBitsFromGroup(GROUPS[i].name) == GROUPS[i].bits, "known groups map to their order size");
}

static void run_log_level(void)
{
    int8_t level = GetKeylessLogLevel();
    VERIFY_ASSERT((level == 0 || level == 1) && GetKeylessLogLevel() == level);
}

#ifdef __CPROVER__
int main(void)
{
#if TK_CASE == 0
    run_digest();
#elif TK_CASE == 1
    run_cert_id(pick(9));
#elif TK_CASE == 2
    run_accessors(nondet_int());
#else
    unsigned i = pick(GROUP_COUNT);
    for (unsigned k = 0; k < GROUP_COUNT; k++) {
        if (k == i) {
            run_group(k);
        }
    }
    run_log_level();
#endif
    TK_REACHED();
    return 0;
}
#else
static void run_all(void)
{
    run_digest();
    run_cert_id(pick(9));
    run_accessors((int)pick(5) - 1);
    run_group(pick(GROUP_COUNT));
    run_log_level();
}
int main(void)
{
    setenv("CJ_KEYLESS_DEBUG", "1", 1);
    tk_fuzz();
    VERIFY_ASSERT(GetKeylessLogLevel() == 1);
    return 0;
}
#endif
