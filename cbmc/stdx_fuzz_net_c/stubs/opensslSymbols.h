/* Opaque OpenSSL types and the DYN_ symbols that ciphers.c and versions.c call. Signatures follow dynamicLoader/declareFunction.inc. */
#ifndef SNC_OPENSSL_SYMBOLS_H
#define SNC_OPENSSL_SYMBOLS_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define TLS1_2_VERSION 0x0303
#define TLS1_3_VERSION 0x0304
#define STACK_OF(type) struct stack_st_##type

typedef struct ssl_st SSL;
typedef struct ssl_ctx_st SSL_CTX;
typedef struct ssl_method_st SSL_METHOD;
typedef struct ssl_cipher_st SSL_CIPHER;
typedef struct ssl_session_st SSL_SESSION;
typedef struct bio_st BIO;
typedef struct bio_method_st BIO_METHOD;
typedef struct x509_st X509;
typedef struct evp_pkey_st EVP_PKEY;
STACK_OF(SSL_CIPHER);

typedef struct DynMsg {
    bool found;
    const char* funcName;
} DynMsg;

int DYN_SSL_CTX_set_cipher_list(SSL_CTX* ctx, const char* str, DynMsg* dynMsg);
int DYN_SSL_CTX_set_ciphersuites(SSL_CTX* ctx, const char* str, DynMsg* dynMsg);
const char* DYN_SSL_CIPHER_get_name(const SSL_CIPHER* cipher, DynMsg* dynMsg);
char* DYN_OPENSSL_strdup(const char* str, DynMsg* dynMsg);
SSL_CIPHER* DYN_SSL_get_current_cipher(const SSL* ssl, DynMsg* dynMsg);
SSL_METHOD* DYN_TLS_client_method(DynMsg* dynMsg);
SSL_CTX* DYN_SSL_CTX_new(const SSL_METHOD* method, DynMsg* dynMsg);
STACK_OF(SSL_CIPHER)* DYN_SSL_CTX_get_ciphers(const SSL_CTX* ctx, DynMsg* dynMsg);
int DYN_OPENSSL_sk_num(void* stack, DynMsg* dynMsg);
void* DYN_OPENSSL_sk_value(void* stack, int index, DynMsg* dynMsg);
void DYN_SSL_CTX_free(SSL_CTX* ctx, DynMsg* dynMsg);
const char* DYN_SSL_get_version(const SSL* ssl, DynMsg* dynMsg);
long DYN_SSL_CTX_set_min_proto_version(SSL_CTX* ctx, int version, DynMsg* dynMsg);
long DYN_SSL_CTX_set_max_proto_version(SSL_CTX* ctx, int version, DynMsg* dynMsg);
#endif
