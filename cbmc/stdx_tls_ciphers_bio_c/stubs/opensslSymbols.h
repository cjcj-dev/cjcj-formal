#ifndef TK_OPENSSL_H
#define TK_OPENSSL_H
/*
 * Shadows src/stdx/dynamicLoader/opensslSymbols.h with the part of OpenSSL 3 that the verified files use, so the suite
 * builds without OpenSSL installed. The DECLAREFUNCTION lines are copied from dynamicLoader/declareFunction.inc. When the
 * OpenSSL headers are installed the runner also compiles every harness against the real header, which catches drift.
 */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define BIO_TYPE_SOURCE_SINK 0x0400
#define BIO_CTRL_EOF 2
#define BIO_CTRL_PENDING 10
#define BIO_CTRL_FLUSH 11
#define BIO_R_NULL_PARAMETER 115
#define BIO_R_INVALID_ARGUMENT 125
#define SSL_MAX_SSL_SESSION_ID_LENGTH 32
#define SSL_MAX_SID_CTX_LENGTH 32
#define SSL_SESS_CACHE_OFF 0x0000
#define SSL_SESS_CACHE_SERVER 0x0002
#define SSL_SESS_CACHE_NO_INTERNAL 0x0300
#define OPENSSL_NPN_UNSUPPORTED 0
#define OPENSSL_NPN_NEGOTIATED 1
#define OPENSSL_NPN_NO_OVERLAP 2
#define SSL_TLSEXT_ERR_OK 0
#define SSL_TLSEXT_ERR_ALERT_FATAL 2
#define SSL_TLSEXT_ERR_NOACK 3
#define CRYPTO_EX_INDEX_SSL_CTX 1

typedef struct DynMsg {
    bool found;
    const char* funcName;
} DynMsg;
typedef struct bio_st BIO;
typedef struct bio_method_st BIO_METHOD;
typedef struct ssl_st SSL;
typedef struct ssl_ctx_st SSL_CTX;
typedef struct ssl_session_st SSL_SESSION;
typedef struct crypto_ex_data_st CRYPTO_EX_DATA;
typedef void CRYPTO_EX_new(void* parent, void* ptr, CRYPTO_EX_DATA* ad, int idx, long argl, void* argp);
typedef void CRYPTO_EX_free(void* parent, void* ptr, CRYPTO_EX_DATA* ad, int idx, long argl, void* argp);
typedef int CRYPTO_EX_dup(CRYPTO_EX_DATA* to, const CRYPTO_EX_DATA* from, void** from_d, int idx, long argl, void* argp);
typedef int (*SSL_CTX_alpn_select_cb_func)(
    SSL* ssl, const unsigned char** out, unsigned char* outlen, const unsigned char* in, unsigned int inlen, void* arg);

#define DECLAREFUNCTION0(name, t0) t0 DYN_##name(DynMsg* dynMsg);
#define DECLAREFUNCTION1(name, t0, t1) t0 DYN_##name(t1 a1, DynMsg* dynMsg);
#define DECLAREFUNCTION2(name, t0, t1, t2) t0 DYN_##name(t1 a1, t2 a2, DynMsg* dynMsg);
#define DECLAREFUNCTION3(name, t0, t1, t2, t3) t0 DYN_##name(t1 a1, t2 a2, t3 a3, DynMsg* dynMsg);
#define DECLAREFUNCTION6(name, t0, t1, t2, t3, t4, t5, t6) \
    t0 DYN_##name(t1 a1, t2 a2, t3 a3, t4 a4, t5 a5, t6 a6, DynMsg* dynMsg);
#define DECLAREFUNCTIONCB2(name, t0, a1, a2) t0 DYN_##name(a1, a2, DynMsg* dynMsg);

void DYN_CRYPTO_free(void* str, DynMsg* dynMsg);
long DYN_SSL_CTX_set_session_cache_mode(SSL_CTX* ctx, long mode, DynMsg* dynMsg);
void DYN_BIO_clear_retry_flags(BIO* b, DynMsg* dynMsg);
void DYN_BIO_set_retry_read(BIO* a, DynMsg* dynMsg);
void DYN_BIO_set_retry_write(BIO* a, DynMsg* dynMsg);
bool LoadDynFuncForAlpnCallback(DynMsg* dynMsg);
bool LoadFuncForNewSessionCallback(DynMsg* dynMsg);
bool LoadDynFuncForCreateMethod(DynMsg* dynMsg);

DECLAREFUNCTION1(BIO_get_data, void*, BIO*)
DECLAREFUNCTION2(BIO_set_data, void, BIO*, void*)
DECLAREFUNCTION2(BIO_set_init, void, BIO*, int)
DECLAREFUNCTION2(BIO_set_flags, void, BIO*, int)
DECLAREFUNCTION2(BIO_set_retry_reason, void, BIO*, int)
DECLAREFUNCTION0(BIO_get_new_index, int)
DECLAREFUNCTION2(BIO_meth_new, BIO_METHOD*, int, const char*)
DECLAREFUNCTION1(BIO_meth_free, void, BIO_METHOD*)
DECLAREFUNCTIONCB2(BIO_meth_set_read, int, BIO_METHOD* arg1, int (*arg2)(BIO*, char*, int))
DECLAREFUNCTIONCB2(BIO_meth_set_write, int, BIO_METHOD* arg1, int (*arg2)(BIO*, const char*, int))
DECLAREFUNCTIONCB2(BIO_meth_set_puts, int, BIO_METHOD* arg1, int (*arg2)(BIO*, const char*))
DECLAREFUNCTIONCB2(BIO_meth_set_ctrl, int, BIO_METHOD* arg1, long (*arg2)(BIO*, int, long, void*))
DECLAREFUNCTIONCB2(BIO_meth_set_create, int, BIO_METHOD* arg1, int (*arg2)(BIO*))
DECLAREFUNCTIONCB2(BIO_meth_set_destroy, int, BIO_METHOD* arg1, int (*arg2)(BIO*))
DECLAREFUNCTION3(SSL_CTX_set_alpn_protos, int, SSL_CTX*, const unsigned char*, unsigned int)
DECLAREFUNCTION3(SSL_get0_alpn_selected, void, const SSL*, const unsigned char**, unsigned int*)
DECLAREFUNCTION6(CRYPTO_get_ex_new_index, int, int, long, void*, CRYPTO_EX_new*, CRYPTO_EX_dup*, CRYPTO_EX_free*)
DECLAREFUNCTION1(SSL_get_SSL_CTX, SSL_CTX*, const SSL*)
DECLAREFUNCTION3(SSL_CTX_set_ex_data, int, SSL_CTX*, int, void*)
DECLAREFUNCTION2(SSL_CTX_get_ex_data, void*, const SSL_CTX*, int)
DECLAREFUNCTION3(SSL_CTX_set_alpn_select_cb, void, SSL_CTX*, SSL_CTX_alpn_select_cb_func, void*)
DECLAREFUNCTION6(SSL_select_next_proto, int, unsigned char**, unsigned char*, const unsigned char*, unsigned int,
    const unsigned char*, unsigned int)
DECLAREFUNCTION2(SSL_set_session, int, SSL*, SSL_SESSION*)
DECLAREFUNCTION1(SSL_SESSION_free, void, SSL_SESSION*)
DECLAREFUNCTION2(i2d_SSL_SESSION, int, SSL_SESSION*, unsigned char**)
DECLAREFUNCTION3(d2i_SSL_SESSION, SSL_SESSION*, SSL_SESSION**, const unsigned char**, long)
DECLAREFUNCTION2(SSL_SESSION_get0_id_context, const unsigned char*, const SSL_SESSION*, unsigned int*)
DECLAREFUNCTION3(SSL_SESSION_set1_id_context, int, SSL_SESSION*, const unsigned char*, unsigned int)
DECLAREFUNCTION1(SSL_SESSION_is_resumable, int, const SSL_SESSION*)
DECLAREFUNCTION2(SSL_CTX_add_session, int, SSL_CTX*, SSL_SESSION*)
DECLAREFUNCTION3(SSL_CTX_set_session_id_context, int, SSL_CTX*, const unsigned char*, unsigned int)
DECLAREFUNCTION1(SSL_is_server, int, const SSL*)
DECLAREFUNCTION1(SSL_SESSION_up_ref, int, SSL_SESSION*)
DECLAREFUNCTION2(SSL_SESSION_get_id, const unsigned char*, const SSL_SESSION*, unsigned int*)
DECLAREFUNCTIONCB2(SSL_CTX_sess_set_new_cb, void, SSL_CTX* arg1, int(arg2)(SSL*, SSL_SESSION*))
DECLAREFUNCTIONCB2(SSL_CTX_sess_set_remove_cb, void, SSL_CTX* arg1, void(arg2)(SSL_CTX*, SSL_SESSION*))
DECLAREFUNCTIONCB2(
    SSL_CTX_sess_set_get_cb, void, SSL_CTX* arg1, SSL_SESSION*(arg2)(SSL*, const unsigned char*, int, int*))
#endif
