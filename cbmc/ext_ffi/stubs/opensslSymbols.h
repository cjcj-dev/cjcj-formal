/*
 * Minimal stand-in for src/stdx/dynamicLoader/opensslSymbols.h, limited to what alpn.c, hostname.c and
 * tls_bio.c (plus api.h) use. Signatures follow declareFunction.inc, constants follow OpenSSL 3.
 * Each harness defines the DYN_* functions it needs as models of the documented OpenSSL contract.
 */
#ifndef HEADFILE_SSL
#define HEADFILE_SSL
#include <limits.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

typedef struct ssl_st SSL;
typedef struct ssl_ctx_st SSL_CTX;
typedef struct ssl_session_st SSL_SESSION;
typedef struct bio_st BIO;
typedef struct bio_method_st BIO_METHOD;
typedef struct X509_VERIFY_PARAM_st X509_VERIFY_PARAM;
typedef struct crypto_ex_data_st CRYPTO_EX_DATA;
typedef int CRYPTO_EX_new(void*, void*, CRYPTO_EX_DATA*, int, long, void*);
typedef void CRYPTO_EX_free(void*, void*, CRYPTO_EX_DATA*, int, long, void*);
typedef int CRYPTO_EX_dup(CRYPTO_EX_DATA*, const CRYPTO_EX_DATA*, void**, int, long, void*);
typedef int (*SSL_CTX_alpn_select_cb_func)(
    SSL*, const unsigned char**, unsigned char*, const unsigned char*, unsigned int, void*);

typedef struct DynMsg {
    bool found;
    const char* funcName;
} DynMsg;

#define OPENSSL_NPN_NEGOTIATED 1
#define OPENSSL_NPN_NO_OVERLAP 2
#define SSL_TLSEXT_ERR_OK 0
#define SSL_TLSEXT_ERR_ALERT_FATAL 2
#define SSL_TLSEXT_ERR_NOACK 3
#define TLSEXT_NAMETYPE_host_name 0
#define CRYPTO_EX_INDEX_SSL_CTX 1
#define BIO_CTRL_EOF 2
#define BIO_CTRL_PENDING 10
#define BIO_CTRL_FLUSH 11
#define BIO_TYPE_SOURCE_SINK 0x0400
#define BIO_R_NULL_PARAMETER 115
#define BIO_R_INVALID_ARGUMENT 125

/* alpn.c */
int DYN_SSL_CTX_set_alpn_protos(SSL_CTX*, const unsigned char*, unsigned int, DynMsg*);
void DYN_SSL_get0_alpn_selected(const SSL*, const unsigned char**, unsigned int*, DynMsg*);
int DYN_CRYPTO_get_ex_new_index(int, long, void*, CRYPTO_EX_new*, CRYPTO_EX_dup*, CRYPTO_EX_free*, DynMsg*);
SSL_CTX* DYN_SSL_get_SSL_CTX(const SSL*, DynMsg*);
int DYN_SSL_CTX_set_ex_data(SSL_CTX*, int, void*, DynMsg*);
void* DYN_SSL_CTX_get_ex_data(const SSL_CTX*, int, DynMsg*);
void DYN_SSL_CTX_set_alpn_select_cb(SSL_CTX*, SSL_CTX_alpn_select_cb_func, void*, DynMsg*);
int DYN_SSL_select_next_proto(unsigned char**, unsigned char*, const unsigned char*, unsigned int,
    const unsigned char*, unsigned int, DynMsg*);
bool LoadDynFuncForAlpnCallback(DynMsg*);

/* hostname.c */
const char* DYN_SSL_get_servername(const SSL*, const int, DynMsg*);
long DYN_SSL_CTX_set_tlsext_servername_callback(SSL_CTX*, int (*cb)(void*, int*, void*), DynMsg*);
int DYN_SSL_set_tlsext_host_name(SSL*, const char*, DynMsg*);
X509_VERIFY_PARAM* DYN_SSL_get0_param(SSL*, DynMsg*);
int DYN_X509_VERIFY_PARAM_set1_host(X509_VERIFY_PARAM*, const char*, size_t, DynMsg*);
int DYN_X509_VERIFY_PARAM_set1_ip_asc(X509_VERIFY_PARAM*, const char*, DynMsg*);

/* tls_bio.c */
void DYN_BIO_set_init(BIO*, int, DynMsg*);
void* DYN_BIO_get_data(BIO*, DynMsg*);
void DYN_BIO_set_data(BIO*, void*, DynMsg*);
void DYN_BIO_set_flags(BIO*, int, DynMsg*);
void DYN_BIO_clear_retry_flags(BIO*, DynMsg*);
void DYN_BIO_set_retry_read(BIO*, DynMsg*);
void DYN_BIO_set_retry_write(BIO*, DynMsg*);
void DYN_BIO_set_retry_reason(BIO*, int, DynMsg*);
int DYN_BIO_get_new_index(DynMsg*);
BIO_METHOD* DYN_BIO_meth_new(int, const char*, DynMsg*);
void DYN_BIO_meth_free(BIO_METHOD*, DynMsg*);
int DYN_BIO_meth_set_read(BIO_METHOD*, int (*)(BIO*, char*, int), DynMsg*);
int DYN_BIO_meth_set_write(BIO_METHOD*, int (*)(BIO*, const char*, int), DynMsg*);
int DYN_BIO_meth_set_puts(BIO_METHOD*, int (*)(BIO*, const char*), DynMsg*);
int DYN_BIO_meth_set_ctrl(BIO_METHOD*, long (*)(BIO*, int, long, void*), DynMsg*);
int DYN_BIO_meth_set_create(BIO_METHOD*, int (*)(BIO*), DynMsg*);
int DYN_BIO_meth_set_destroy(BIO_METHOD*, int (*)(BIO*), DynMsg*);
bool LoadDynFuncForCreateMethod(DynMsg*);
#endif
