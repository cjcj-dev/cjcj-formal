/*
 * Direct-source harness for src/stdx/net/tls/native/{ciphers,versions}.c and src/stdx/encoding/json/stream/native/utils.c.
 *
 * SC_CASE 0  CJ_TLS_DYN_GetAllCipherSuites for a stack of SC_LEN ciphers (-1: sk_num fails). Every allocation, lookup and symbol
 *            resolution may fail. The harness then releases the result the way cipher_suite.cj does and expects nothing left over.
 * SC_CASE 1  CJ_TLS_DYN_GetCipherSuite, SetCipherList, SetCipherSuites and GetVersion: NULL arguments and failures.
 * SC_CASE 2  CJ_TLS_DYN_SetProtoVersions for any pair of enum values up to INT_MAX (native: also values above it).
 * SC_CASE 3  CJ_ReadString on any SC_LEN bytes, compared with an independent RFC 3629 / RFC 8259 scanner.
 * SC_CASE 4  CJ_JSON_FloatPrint with libc replaced by contract stubs (native: real libc, bit-exact round trips).
 *
 * NEGATIVE_CONTROL  case 0: a caller that forgets the names; case 3: `right` beyond the allocation.
 * NEG_CTX_LEAK      drop the release on a failed cipher lookup.
 */
#include "sc_common.h"
#include <float.h>
#include <locale.h>
#include <pthread.h>

/* ---- allocation accounting for ciphers.c ---- */

static int g_blocks; /* live blocks from the production malloc */
static int g_names;  /* live strings from OPENSSL_strdup */
static int g_ctxs;   /* live SSL_CTX objects */

static void* sc_malloc(size_t size)
{
    if (sc_fail()) {
        return NULL;
    }
    g_blocks++;
    return xalloc(size);
}

static void sc_free(void* p)
{
    if (p != NULL) {
        g_blocks--;
        free(p);
    }
}

#define malloc sc_malloc
#define free sc_free
#include SC_SRC
#include SC_SRC2
#undef malloc
#undef free

/* ---- libc contract stubs for utils.c, CBMC only ---- */

#ifdef __CPROVER__
static struct __locale_struct g_cLoc;
static struct __locale_struct g_userLoc;
static locale_t g_threadLoc = &g_userLoc;

static locale_t stub_newlocale(int mask, const char* name, locale_t base)
{
    (void)mask;
    (void)name;
    (void)base;
    return nondet_bool() ? &g_cLoc : (locale_t)0;
}
static void stub_freelocale(locale_t loc)
{
    (void)loc;
}
static locale_t stub_uselocale(locale_t loc)
{
    locale_t prev = g_threadLoc;
    if (loc != (locale_t)0) {
        g_threadLoc = loc;
    }
    return prev;
}
static int stub_snprintf(char* buf, size_t n, const char* fmt, double v)
{
    (void)fmt;
    (void)v;
    __CPROVER_assert(n == 32, "snprintf bound equals the tmp buffer size");
    int r = nondet_int();
    __CPROVER_havoc_slice(buf, n);
    if (r >= 0) {
        buf[r < 31 ? r : 31] = '\0';
    }
    return r;
}
static double stub_strtod(const char* s, char** end)
{
    unsigned off = pick(32);
    *end = (char*)s + off;
    double d;
    return d;
}
#define newlocale stub_newlocale
#define freelocale stub_freelocale
#define uselocale stub_uselocale
#define snprintf stub_snprintf
#define strtod stub_strtod
#endif
#include SC_SRC3
#ifdef __CPROVER__
#undef newlocale
#undef freelocale
#undef uselocale
#undef snprintf
#undef strtod
#endif
#include "utf8_ref.h"

/* ---- OpenSSL model ---- */

struct ssl_st { int unused; };
struct ssl_ctx_st { int unused; };
struct ssl_method_st { int unused; };
struct ssl_cipher_st { int unused; };
struct stack_st_SSL_CIPHER { int unused; };

#define MAX_CIPHERS 8
static struct ssl_st g_ssl;
static struct ssl_ctx_st g_ctx;
static struct ssl_method_st g_method;
static struct ssl_cipher_st g_cipher[MAX_CIPHERS];
static struct stack_st_SSL_CIPHER g_stack;
static int g_count;     /* what sk_num reports */
static int g_expected;  /* suites whose three steps all succeeded */
static int g_setCalls;
static int g_minVersion;
static int g_maxVersion;

static bool unresolved(DynMsg* dynMsg, const char* name)
{
    if (!sc_fail()) {
        return false;
    }
    if (dynMsg != NULL) {
        dynMsg->found = false;
        dynMsg->funcName = name;
    }
    return true;
}

int DYN_SSL_CTX_set_cipher_list(SSL_CTX* ctx, const char* str, DynMsg* dynMsg)
{
    VERIFY_ASSERT(ctx == &g_ctx && str != NULL);
    g_setCalls++;
    return unresolved(dynMsg, "SSL_CTX_set_cipher_list") ? -1 : 1;
}
int DYN_SSL_CTX_set_ciphersuites(SSL_CTX* ctx, const char* str, DynMsg* dynMsg)
{
    VERIFY_ASSERT(ctx == &g_ctx && str != NULL);
    g_setCalls++;
    return unresolved(dynMsg, "SSL_CTX_set_ciphersuites") ? -1 : 1;
}
const char* DYN_SSL_CIPHER_get_name(const SSL_CIPHER* cipher, DynMsg* dynMsg)
{
    VERIFY_ASSERT_MSG(cipher >= g_cipher && cipher < g_cipher + MAX_CIPHERS, "cipher comes from the stack");
    return unresolved(dynMsg, "SSL_CIPHER_get_name") ? NULL : "SM4";
}
char* DYN_OPENSSL_strdup(const char* str, DynMsg* dynMsg)
{
    if (str == NULL || unresolved(dynMsg, "CRYPTO_strdup")) {
        return NULL;
    }
    char* p = xalloc(4);
    memcpy(p, str, 4);
    g_names++;
    g_expected++;
    return p;
}
SSL_CIPHER* DYN_SSL_get_current_cipher(const SSL* ssl, DynMsg* dynMsg)
{
    VERIFY_ASSERT(ssl == &g_ssl);
    return unresolved(dynMsg, "SSL_get_current_cipher") ? NULL : &g_cipher[0];
}
SSL_METHOD* DYN_TLS_client_method(DynMsg* dynMsg)
{
    return unresolved(dynMsg, "TLS_client_method") ? NULL : &g_method;
}
SSL_CTX* DYN_SSL_CTX_new(const SSL_METHOD* method, DynMsg* dynMsg)
{
    if (method == NULL || unresolved(dynMsg, "SSL_CTX_new")) {
        return NULL;
    }
    g_ctxs++;
    return &g_ctx;
}
#ifdef NEG_CTX_LEAK
static bool g_lookupFailed;
#endif
STACK_OF(SSL_CIPHER)* DYN_SSL_CTX_get_ciphers(const SSL_CTX* ctx, DynMsg* dynMsg)
{
    VERIFY_ASSERT(ctx == &g_ctx && g_ctxs == 1);
    if (unresolved(dynMsg, "SSL_CTX_get_ciphers")) {
#ifdef NEG_CTX_LEAK
        g_lookupFailed = true;
#endif
        return NULL;
    }
    return &g_stack;
}
int DYN_OPENSSL_sk_num(void* stack, DynMsg* dynMsg)
{
    VERIFY_ASSERT(stack == &g_stack && g_ctxs == 1);
    return unresolved(dynMsg, "OPENSSL_sk_num") ? -1 : g_count;
}
void* DYN_OPENSSL_sk_value(void* stack, int index, DynMsg* dynMsg)
{
    VERIFY_ASSERT_MSG(stack == &g_stack && g_ctxs == 1, "stack used before its SSL_CTX is freed");
    VERIFY_ASSERT_MSG(index >= 0 && index < g_count, "stack index in range");
    return unresolved(dynMsg, "OPENSSL_sk_value") ? NULL : &g_cipher[index];
}
void DYN_SSL_CTX_free(SSL_CTX* ctx, DynMsg* dynMsg)
{
    (void)dynMsg;
    VERIFY_ASSERT_MSG(ctx == &g_ctx && g_ctxs == 1, "SSL_CTX freed once");
#ifdef NEG_CTX_LEAK
    if (g_lookupFailed) {
        return;
    }
#endif
    g_ctxs--;
}
const char* DYN_SSL_get_version(const SSL* ssl, DynMsg* dynMsg)
{
    VERIFY_ASSERT(ssl == &g_ssl);
    return unresolved(dynMsg, "SSL_get_version") ? NULL : "TLSv1.3";
}
long DYN_SSL_CTX_set_min_proto_version(SSL_CTX* ctx, int version, DynMsg* dynMsg)
{
    VERIFY_ASSERT(ctx == &g_ctx);
    g_minVersion = version;
    return unresolved(dynMsg, "SSL_CTX_ctrl") ? -1 : (sc_fail() ? 0 : 1);
}
long DYN_SSL_CTX_set_max_proto_version(SSL_CTX* ctx, int version, DynMsg* dynMsg)
{
    VERIFY_ASSERT(ctx == &g_ctx);
    g_maxVersion = version;
    return unresolved(dynMsg, "SSL_CTX_ctrl") ? -1 : (sc_fail() ? 0 : 1);
}

/* ---- checks ---- */

/* freeTlsCipherSuite in cipher_suite.cj */
static void free_suite(const TlsCipherSuite* suite)
{
    VERIFY_ASSERT_MSG(suite->name != NULL && suite->name[0] == 'S' && suite->name[3] == '\0', "suite has a name");
#ifndef NEGATIVE_CONTROL
    free((void*)suite->name);
    g_names--;
#endif
    sc_free((void*)suite);
}

__attribute__((unused)) static void check_all_suites(int count, DynMsg* dynMsg)
{
    g_count = count;
    g_expected = 0;
    g_blocks = g_names = g_ctxs = 0;
    const TlsCipherSuite** suites = CJ_TLS_DYN_GetAllCipherSuites(dynMsg);
    if (suites != NULL) {
        int n = 0;
        while (n <= MAX_CIPHERS && suites[n] != NULL) {
            free_suite(suites[n]);
            n++;
        }
        VERIFY_ASSERT_MSG(n == g_expected && n <= count, "list holds every suite that could be built");
        sc_free(suites);
    }
    VERIFY_ASSERT_MSG(g_ctxs == 0, "SSL_CTX released");
    VERIFY_ASSERT_MSG(g_blocks == 0 && g_names == 0, "every suite and name released");
}

__attribute__((unused)) static void check_single(DynMsg* dynMsg)
{
    static const char text[] = "x";
    g_blocks = g_names = g_ctxs = g_setCalls = 0;
    VERIFY_ASSERT(CJ_TLS_DYN_GetCipherSuite(NULL, dynMsg) == NULL && CJ_TLS_DYN_GetVersion(NULL, dynMsg) == NULL);
    VERIFY_ASSERT(CJ_TLS_DYN_SetCipherList(NULL, text, dynMsg) == 0 && CJ_TLS_DYN_SetCipherList(&g_ctx, NULL, dynMsg) == 0);
    VERIFY_ASSERT(CJ_TLS_DYN_SetCipherSuites(NULL, text, dynMsg) == 0 && CJ_TLS_DYN_SetCipherSuites(&g_ctx, NULL, dynMsg) == 0);
    VERIFY_ASSERT_MSG(g_setCalls == 0, "NULL arguments never reach OpenSSL");
    int r = CJ_TLS_DYN_SetCipherList(&g_ctx, text, dynMsg);
    VERIFY_ASSERT(r == 1 || r == -1);
    r = CJ_TLS_DYN_SetCipherSuites(&g_ctx, text, dynMsg);
    VERIFY_ASSERT((r == 1 || r == -1) && g_setCalls == 2);
    (void)CJ_TLS_DYN_GetVersion(&g_ssl, dynMsg);
    const TlsCipherSuite* suite = CJ_TLS_DYN_GetCipherSuite(&g_ssl, dynMsg);
    if (suite != NULL) {
        free_suite(suite);
    }
    VERIFY_ASSERT_MSG(g_blocks == 0 && g_names == 0, "every suite and name released");
}

__attribute__((unused)) static void check_versions(unsigned min, unsigned max, bool withMsg)
{
    DynMsg msg = {true, NULL};
    g_minVersion = g_maxVersion = 0;
    VERIFY_ASSERT(CJ_TLS_DYN_SetProtoVersions(NULL, (enum TlsProtoVersion)min, (enum TlsProtoVersion)max, NULL) == 0);
    int r = CJ_TLS_DYN_SetProtoVersions(&g_ctx, (enum TlsProtoVersion)min, (enum TlsProtoVersion)max, withMsg ? &msg : NULL);
    bool valid = min <= max && max <= 1;
    VERIFY_ASSERT(r == 1 || r == 0 || r == -1);
    VERIFY_ASSERT_MSG(valid || (r == -1 && g_minVersion == 0 && g_maxVersion == 0), "invalid range never reaches OpenSSL");
    if (r == 1) {
        VERIFY_ASSERT_MSG(g_minVersion == TLS1_2_VERSION + (int)min && g_maxVersion == TLS1_2_VERSION + (int)max, "version mapping");
        VERIFY_ASSERT_MSG(!withMsg || msg.found, "success needs both symbols");
    }
}

static int64_t ref_scan(const uint8_t* s, int64_t left, int64_t right)
{
    int64_t i = left;
    while (i < right) {
        uint8_t a = s[i];
        if (a == '"' || a == '\\') {
            return i;
        }
        if (a < 0x20) {
            return -2;
        }
        if (a < 0x80) {
            i++;
            continue;
        }
        if (a < 0xC0) {
            return -1;
        }
        int64_t need = a < 0xE0 ? 2 : a < 0xF0 ? 3 : 4;
        if (need > right - i) {
            return i;
        }
        int64_t n = ref_seq_len(s + i, right - i);
        if (n == 0) {
            return -1;
        }
        i += n;
    }
    return i;
}

__attribute__((unused)) static void check_read(const uint8_t* s, int64_t left, int64_t right)
{
    int64_t r = CJ_ReadString(s, left, right);
    VERIFY_ASSERT_MSG(r == ref_scan(s, left, right), "matches the reference scanner");
    VERIFY_ASSERT_MSG(r == -1 || r == -2 || (r >= left && r <= right), "result domain");
    VERIFY_ASSERT_MSG(r < 0 || ref_valid_utf8(s + left, r - left), "accepted prefix is well-formed UTF-8");
}

#if defined(NEGATIVE_CONTROL) && SC_CASE == 3
int main(void)
{
    uint8_t* s = xalloc(2);
    s[0] = 'a';
    s[1] = 0xE4;
    int64_t r = CJ_ReadString(s, 0, 4);
    free(s);
    return r == 1;
}
#elif defined(__CPROVER__)
int main(void)
{
#if SC_CASE == 0
    DynMsg msg = {true, NULL};
    check_all_suites(SC_LEN, nondet_bool() ? &msg : NULL);
#elif SC_CASE == 1
    DynMsg msg = {true, NULL};
    check_single(nondet_bool() ? &msg : NULL);
#elif SC_CASE == 2
    /* CBMC gives the enum a signed type, gcc and clang an unsigned one, so values above INT_MAX are left to the native build. */
    unsigned min = nondet_uint();
    unsigned max = nondet_uint();
    __CPROVER_assume(min <= INT_MAX && max <= INT_MAX);
    check_versions(min, max, nondet_bool());
#elif SC_CASE == 3 || SC_CASE == 5
    /* Keep the empty and shifted intervals independent of the full scan. */
    uint8_t* s = xalloc(SC_LEN);
#if SC_CASE == 5
    check_read(s, SC_LEN, SC_LEN);
    check_read(s, SC_LEN > 1 ? 1 : 0, SC_LEN);
#else
    check_read(s, 0, SC_LEN);
#endif
    free(s);
#else
    double num;
    int64_t bad = nondet_i64();
    __CPROVER_assume(bad <= 0 || bad > INT32_MAX);
    uint8_t one = 0x5A;
    VERIFY_ASSERT(CJ_JSON_FloatPrint(num, NULL, nondet_i64()) == -1);
    VERIFY_ASSERT(CJ_JSON_FloatPrint(num, &one, bad) == -1 && one == 0x5A);

    uint8_t* dest = xalloc(SC_LEN); /* the buffer holds exactly destSize bytes */
    unsigned k = pick(SC_LEN);
    dest[k] = 0x5A;
    int64_t r = CJ_JSON_FloatPrint(num, dest, SC_LEN);
    VERIFY_ASSERT_MSG(r == -1 || (r >= 1 && r <= SC_LEN && r < 32), "print result domain");
    VERIFY_ASSERT_MSG(r > k || dest[k] == 0x5A, "bytes past the result are untouched");
    VERIFY_ASSERT_MSG(g_threadLoc == &g_userLoc, "thread locale restored");
    free(dest);
#endif
    return 0;
}
#else

static void check_float(double num)
{
    uint8_t big[64];
    char text[64];
    memset(big, 0x5A, sizeof(big));
    locale_t before = uselocale((locale_t)0);
    int64_t r = CJ_JSON_FloatPrint(num, big, sizeof(big));
    VERIFY_ASSERT(uselocale((locale_t)0) == before && r >= 1 && r <= 24 && big[r] == 0x5A);
    memcpy(text, big, (size_t)r);
    text[r] = '\0';
    double back = strtod(text, NULL);
    VERIFY_ASSERT_MSG(memcmp(&back, &num, sizeof(num)) == 0, "round trip");
    uint8_t* exact = xalloc((size_t)r);
    VERIFY_ASSERT(CJ_JSON_FloatPrint(num, exact, r) == r && memcmp(exact, big, (size_t)r) == 0);
    VERIFY_ASSERT(r == 1 || CJ_JSON_FloatPrint(num, exact, r - 1) == -1);
    free(exact);
}

int main(void)
{
    unsigned long tls = 0, scans = 0, floats = 0;
    /* Every single and double failure, then random masks, for each stack size. */
    for (int count = -1; count <= MAX_CIPHERS; count++) {
        for (int i = 0; i < 64; i++) {
            for (int j = i; j < 64; j++) {
                DynMsg msg = {true, NULL};
                g_failMask = i == 63 && j == 63 ? 0 : (1ULL << i) | (1ULL << j);
                g_failPoint = 0;
                check_all_suites(count, (i ^ j) & 1 ? &msg : NULL);
                g_failPoint = 0;
                check_single(&msg);
                tls++;
            }
        }
        for (int i = 0; i < 20000; i++) {
            DynMsg msg = {true, NULL};
            g_failMask = ((uint64_t)pick(1U << 31) << 33) ^ pick(1U << 31);
            g_failPoint = 0;
            check_all_suites(count, &msg);
            tls++;
        }
    }
    static const unsigned VERSIONS[] = {0, 1, 2, 3, 0x7FFFFFFF, 0x80000000U, 0xFFFFFFFFU};
    for (size_t a = 0; a < 7; a++) {
        for (size_t b = 0; b < 7; b++) {
            for (g_failMask = 0; g_failMask < 16; g_failMask++) {
                g_failPoint = 0;
                check_versions(VERSIONS[a], VERSIONS[b], true);
                g_failPoint = 0;
                check_versions(VERSIONS[a], VERSIONS[b], false);
                tls += 2;
            }
        }
    }

    for (int64_t len = 1; len <= 3; len++) {
        uint8_t* s = xalloc((size_t)len);
        for (unsigned v = 0; v < 1U << (8 * len); v++) {
            for (int64_t i = 0; i < len; i++) {
                s[i] = (uint8_t)(v >> (8 * i));
            }
            check_read(s, 0, len);
            scans++;
        }
        free(s);
    }
    for (unsigned i = 0; i < 300000; i++) {
        static const uint8_t CLASSES[] = {'a', '"', '\\', 0x1F, 0x20, 0x7F, 0x80, 0x8F, 0x90, 0x9F, 0xA0, 0xBF, 0xC1, 0xC2, 0xDF, 0xE0, 0xE1,
            0xED, 0xEF, 0xF0, 0xF3, 0xF4, 0xF5, 0xFF};
        int64_t len = 4 + pick(20);
        uint8_t* s = xalloc((size_t)len);
        for (int64_t k = 0; k < len; k++) {
            s[k] = CLASSES[pick(sizeof(CLASSES))];
        }
        check_read(s, pick((unsigned)len + 1), len);
        free(s);
        scans++;
    }

    uint8_t one = 0x5A;
    VERIFY_ASSERT(CJ_JSON_FloatPrint(1.0, NULL, 32) == -1 && CJ_JSON_FloatPrint(1.0, &one, 0) == -1);
    VERIFY_ASSERT(CJ_JSON_FloatPrint(1.0, &one, INT64_MIN) == -1 && CJ_JSON_FloatPrint(1.0, &one, (int64_t)INT32_MAX + 1) == -1);
    static const double FIXED[] = {0.0, -0.0, 0.1, 1.0 / 3.0, 1e-7, 1e-308, 1e308, DBL_MAX, -DBL_MAX, DBL_MIN, 4.9406564584124654e-324, -5e-324};
    for (size_t i = 0; i < sizeof(FIXED) / sizeof(FIXED[0]); i++, floats++) {
        check_float(FIXED[i]);
    }
    while (floats < 100000) {
        uint64_t bits = ((uint64_t)pick(1U << 31) << 33) ^ ((uint64_t)pick(1U << 31) << 11) ^ pick(1U << 31);
        double num;
        if (((bits >> 52) & 0x7FF) == 0x7FF) {
            continue; /* json_serializable.cj rejects infinity and NaN */
        }
        memcpy(&num, &bits, sizeof(num));
        check_float(num);
        floats++;
    }
    printf("%lu TLS failure patterns, %lu JSON scans, %lu floats\n", tls, scans, floats);
    return 0;
}
#endif
