#ifndef HEADFILE_SSL
#define HEADFILE_SSL

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include <openssl/core.h>
#include <openssl/sha.h>
#include <openssl/x509.h>

#ifndef SSL_MAX_SSL_SESSION_ID_LENGTH
#define SSL_MAX_SSL_SESSION_ID_LENGTH 32
#endif

#ifndef SSL_SESS_CACHE_OFF
#define SSL_SESS_CACHE_OFF 0x0000L
#endif

#ifndef SSL_SESS_CACHE_SERVER
#define SSL_SESS_CACHE_SERVER 0x0002L
#endif

#ifndef SSL_SESS_CACHE_NO_INTERNAL_LOOKUP
#define SSL_SESS_CACHE_NO_INTERNAL_LOOKUP 0x0100L
#endif

#ifndef SSL_SESS_CACHE_NO_INTERNAL_STORE
#define SSL_SESS_CACHE_NO_INTERNAL_STORE 0x0200L
#endif

#ifndef SSL_SESS_CACHE_NO_INTERNAL
#define SSL_SESS_CACHE_NO_INTERNAL \
    (SSL_SESS_CACHE_NO_INTERNAL_LOOKUP | SSL_SESS_CACHE_NO_INTERNAL_STORE)
#endif

typedef struct ssl_st SSL;
typedef struct ssl_ctx_st SSL_CTX;
typedef struct ssl_session_st SSL_SESSION;
typedef struct bio_st BIO;
typedef struct bio_method_st BIO_METHOD;
typedef struct ossl_provider_st OSSL_PROVIDER;

typedef struct DynMsg {
    bool found;
    const char* funcName;
} DynMsg;

/* Dynamic allocator / crypto helpers */
void DYN_CRYPTO_free(void* str, DynMsg* dynMsg);
void* DYN_OPENSSL_secure_malloc(size_t num, DynMsg* dynMsg);
void DYN_OPENSSL_secure_free(void* ptr, DynMsg* dynMsg);
void* DYN_OPENSSL_zalloc(size_t num, DynMsg* dynMsg);

/* Session symbols used by src/stdx/net/tls/native/sessions.c */
void DYN_SSL_SESSION_free(SSL_SESSION* session, DynMsg* dynMsg);
int DYN_i2d_SSL_SESSION(SSL_SESSION* in, unsigned char** pp, DynMsg* dynMsg);
SSL_SESSION* DYN_d2i_SSL_SESSION(SSL_SESSION** a, const unsigned char** pp, long length, DynMsg* dynMsg);
const unsigned char* DYN_SSL_SESSION_get0_id_context(const SSL_SESSION* s, unsigned int* len, DynMsg* dynMsg);
int DYN_SSL_SESSION_set1_id_context(SSL_SESSION* s, const unsigned char* sid_ctx, unsigned int sid_ctx_len, DynMsg* dynMsg);
int DYN_SSL_SESSION_is_resumable(const SSL_SESSION* s, DynMsg* dynMsg);
int DYN_SSL_set_session(SSL* s, SSL_SESSION* session, DynMsg* dynMsg);
int DYN_SSL_CTX_add_session(SSL_CTX* ctx, SSL_SESSION* c, DynMsg* dynMsg);
int DYN_SSL_SESSION_up_ref(SSL_SESSION* s, DynMsg* dynMsg);
int DYN_SSL_is_server(const SSL* s, DynMsg* dynMsg);
const unsigned char* DYN_SSL_SESSION_get_id(const SSL_SESSION* s, unsigned int* len, DynMsg* dynMsg);
long DYN_SSL_CTX_set_session_cache_mode(SSL_CTX* ctx, long mode, DynMsg* dynMsg);
int DYN_SSL_CTX_set_session_id_context(SSL_CTX* ctx, const unsigned char* sid_ctx, unsigned int sid_ctx_len, DynMsg* dynMsg);
void DYN_SSL_CTX_sess_set_new_cb(SSL_CTX* ctx, int (*new_session_cb)(SSL*, SSL_SESSION*), DynMsg* dynMsg);
void DYN_SSL_CTX_sess_set_remove_cb(SSL_CTX* ctx, void (*remove_session_cb)(SSL_CTX*, SSL_SESSION*), DynMsg* dynMsg);
void DYN_SSL_CTX_sess_set_get_cb(
    SSL_CTX* ctx, SSL_SESSION* (*get_session_cb)(SSL*, const unsigned char*, int, int*), DynMsg* dynMsg);
bool LoadFuncForNewSessionCallback(DynMsg* dynMsg);

/* Provider / X509 / SHA256 symbols used by provider.c and provider_helper.c */
int DYN_OSSL_PROVIDER_add_builtin(OSSL_LIB_CTX* libctx, const char* name, OSSL_provider_init_fn* init_fn, DynMsg* dynMsg);
OSSL_PROVIDER* DYN_OSSL_PROVIDER_load(OSSL_LIB_CTX* libctx, const char* name, DynMsg* dynMsg);

X509_NAME* DYN_X509_get_issuer_name(X509* a, DynMsg* dynMsg);
ASN1_INTEGER* DYN_X509_get0_serialNumber(X509* a, DynMsg* dynMsg);
int DYN_i2d_X509_NAME(void* a, unsigned char** out, DynMsg* dynMsg);
int DYN_i2d_ASN1_INTEGER(void* a, unsigned char** out, DynMsg* dynMsg);
int DYN_SHA256_Init(SHA256_CTX* c, DynMsg* dynMsg);
int DYN_SHA256_Update(SHA256_CTX* c, const void* data, size_t len, DynMsg* dynMsg);
int DYN_SHA256_Final(unsigned char* md, SHA256_CTX* c, DynMsg* dynMsg);
X509* DYN_d2i_X509(X509** a, const unsigned char** in, long len, DynMsg* dynMsg);
void DYN_X509_free(void* a, DynMsg* dynMsg);

#endif /* HEADFILE_SSL */
