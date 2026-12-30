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
#include <strings.h>

#define EVP_PKEY_RSA 6
#define EVP_PKEY_EC 408
#define EVP_PKEY_KEYPAIR 0x87
#define NID_pbes2 161
#define NID_id_scrypt 973
#define X509_V_OK 0
#define SSL_VERIFY_NONE 0
#define SSL_VERIFY_PEER 1
#define SSL_VERIFY_FAIL_IF_NO_PEER_CERT 2
#define OSSL_PKEY_PARAM_RSA_N "n"
#define OSSL_PKEY_PARAM_RSA_E "e"
#define OSSL_PKEY_PARAM_PUB_KEY "pub"
#define OSSL_PKEY_PARAM_GROUP_NAME "group"
#define STACK_OF(type) struct stack_st_##type

typedef struct DynMsg {
    bool found;
    const char* funcName;
} DynMsg;
typedef struct buf_mem_st {
    size_t length;
    char* data;
    size_t max;
    unsigned long flags;
} BUF_MEM;
typedef struct ossl_param_st {
    const char* key;
    unsigned int data_type;
    void* data;
    size_t data_size;
    size_t return_size;
} OSSL_PARAM;
typedef struct SHA256state_st {
    unsigned int h[8];
    unsigned int Nl, Nh;
    unsigned int data[16];
    unsigned int num, md_len;
} SHA256_CTX;
typedef struct bio_st BIO;
typedef struct bio_method_st BIO_METHOD;
typedef struct bignum_st BIGNUM;
typedef struct evp_pkey_st EVP_PKEY;
typedef struct evp_pkey_ctx_st EVP_PKEY_CTX;
typedef struct ossl_lib_ctx_st OSSL_LIB_CTX;
typedef struct ssl_st SSL;
typedef struct ssl_ctx_st SSL_CTX;
typedef struct ssl_session_st SSL_SESSION;
typedef struct x509_st X509;
typedef struct x509_store_st X509_STORE;
typedef struct x509_store_ctx_st X509_STORE_CTX;
typedef struct X509_name_st X509_NAME;
typedef struct X509_sig_st X509_SIG;
typedef struct X509_algor_st X509_ALGOR;
typedef struct asn1_object_st ASN1_OBJECT;
typedef struct asn1_string_st ASN1_OCTET_STRING;
typedef struct asn1_string_st ASN1_INTEGER;
typedef int pem_password_cb(char* buf, int size, int rwflag, void* userdata);

static inline int ERR_GET_REASON(unsigned long e) { return (int)(e & ((e & 0x80000000UL) != 0 ? 0x7FFFFFFFUL : 0x7FFFFFUL)); }

#define DECLAREFUNCTION0(name, t0) t0 DYN_##name(DynMsg* dynMsg);
#define DECLAREFUNCTION1(name, t0, t1) t0 DYN_##name(t1 a1, DynMsg* dynMsg);
#define DECLAREFUNCTION2(name, t0, t1, t2) t0 DYN_##name(t1 a1, t2 a2, DynMsg* dynMsg);
#define DECLAREFUNCTION3(name, t0, t1, t2, t3) t0 DYN_##name(t1 a1, t2 a2, t3 a3, DynMsg* dynMsg);
#define DECLAREFUNCTION4(name, t0, t1, t2, t3, t4) t0 DYN_##name(t1 a1, t2 a2, t3 a3, t4 a4, DynMsg* dynMsg);
#define DECLAREFUNCTION5(name, t0, t1, t2, t3, t4, t5) t0 DYN_##name(t1 a1, t2 a2, t3 a3, t4 a4, t5 a5, DynMsg* dynMsg);
#define DECLAREFUNCTIONCB3(name, t0, a1, a2, a3) t0 DYN_##name(a1, a2, a3, DynMsg* dynMsg);

void DYN_CRYPTO_free(void* str, DynMsg* dynMsg);
char* DYN_OPENSSL_strndup(const char* str, size_t s, DynMsg* dynMsg);
void* DYN_OPENSSL_secure_malloc(size_t num, DynMsg* dynMsg);
void DYN_OPENSSL_secure_free(void* ptr, DynMsg* dynMsg);
long DYN_SSL_CTX_set_dh_auto(SSL_CTX* ctx, int onoff, DynMsg* dynMsg);
long DYN_SSL_CTX_add0_chain_cert(SSL_CTX* ctx, X509* x509, DynMsg* dynMsg);
long DYN_BIO_get_mem_ptr(BIO* b, BUF_MEM** pp, DynMsg* dynMsg);
int DYN_BN_num_bytes(const BIGNUM* bn, DynMsg* dynMsg);
bool LoadDynFuncCertVerifyCallback(DynMsg* dynMsg);
bool LoadDynFuncForCustomVerifyCallback(DynMsg* dynMsg);

DECLAREFUNCTION1(BIO_free, int, BIO*)
DECLAREFUNCTION1(BIO_new, BIO*, const BIO_METHOD*)
DECLAREFUNCTION2(BIO_puts, int, BIO*, const char*)
DECLAREFUNCTION0(BIO_s_mem, BIO_METHOD*)
DECLAREFUNCTION1(BIO_vfree, void, BIO*)
DECLAREFUNCTION3(BIO_write, int, BIO*, const void*, int)
DECLAREFUNCTION2(BN_bn2bin, int, const BIGNUM*, unsigned char*)
DECLAREFUNCTION1(BN_free, void, BIGNUM*)
DECLAREFUNCTION0(ERR_clear_error, char*)
DECLAREFUNCTION0(ERR_get_error, unsigned long)
DECLAREFUNCTION0(ERR_peek_error, unsigned long)
DECLAREFUNCTION1(ERR_reason_error_string, const char*, unsigned long)
DECLAREFUNCTION1(EVP_PKEY_CTX_free, void, EVP_PKEY_CTX*)
DECLAREFUNCTION3(EVP_PKEY_CTX_new_from_name, EVP_PKEY_CTX*, OSSL_LIB_CTX*, const char*, const char*)
DECLAREFUNCTION1(EVP_PKEY_free, void, EVP_PKEY*)
DECLAREFUNCTION4(EVP_PKEY_fromdata, int, EVP_PKEY_CTX*, EVP_PKEY**, int, OSSL_PARAM*)
DECLAREFUNCTION1(EVP_PKEY_fromdata_init, int, EVP_PKEY_CTX*)
DECLAREFUNCTION3(EVP_PKEY_get_bn_param, int, const EVP_PKEY*, const char*, BIGNUM**)
DECLAREFUNCTION1(EVP_PKEY_get_id, int, const EVP_PKEY*)
DECLAREFUNCTION5(EVP_PKEY_get_octet_string_param, int, EVP_PKEY*, const char*, unsigned char*, size_t, size_t*)
DECLAREFUNCTION5(EVP_PKEY_get_utf8_string_param, int, EVP_PKEY*, const char*, char*, size_t, size_t*)
DECLAREFUNCTION1(OBJ_obj2nid, int, const ASN1_OBJECT*)
DECLAREFUNCTION3(OPENSSL_sk_insert, int, void*, const void*, int)
DECLAREFUNCTION0(OPENSSL_sk_new_null, void*)
DECLAREFUNCTION1(OPENSSL_sk_num, int, void*)
DECLAREFUNCTION2(OPENSSL_sk_value, void*, void*, int)
DECLAREFUNCTION0(OSSL_PARAM_construct_end, OSSL_PARAM)
DECLAREFUNCTION3(OSSL_PARAM_construct_octet_string, OSSL_PARAM, const char*, void*, size_t)
DECLAREFUNCTION3(OSSL_PARAM_construct_utf8_string, OSSL_PARAM, const char*, char*, size_t)
DECLAREFUNCTION2(PEM_read_bio_Parameters, EVP_PKEY*, BIO*, EVP_PKEY**)
DECLAREFUNCTION4(PEM_read_bio_X509, X509*, BIO*, X509**, pem_password_cb*, void*)
DECLAREFUNCTION2(SHA256_Final, int, unsigned char*, SHA256_CTX*)
DECLAREFUNCTION1(SHA256_Init, int, SHA256_CTX*)
DECLAREFUNCTION3(SHA256_Update, int, SHA256_CTX*, const void*, size_t)
DECLAREFUNCTION1(SSL_CTX_check_private_key, int, const SSL_CTX*)
DECLAREFUNCTION1(SSL_CTX_get0_certificate, X509*, const SSL_CTX*)
DECLAREFUNCTION1(SSL_CTX_get_cert_store, X509_STORE*, const SSL_CTX*)
DECLAREFUNCTION2(SSL_CTX_set0_tmp_dh_pkey, int, SSL_CTX*, EVP_PKEY*)
DECLAREFUNCTION2(SSL_CTX_set_security_level, void, SSL_CTX*, int)
DECLAREFUNCTIONCB3(
    SSL_CTX_set_cert_verify_callback, void, SSL_CTX* arg1, int (*arg2)(X509_STORE_CTX*, void*), void* arg3)
DECLAREFUNCTIONCB3(SSL_CTX_set_verify, void, SSL_CTX* arg1, int arg2, int (*arg3)(int, X509_STORE_CTX*))
DECLAREFUNCTION2(SSL_CTX_use_PrivateKey, int, SSL_CTX*, EVP_PKEY*)
DECLAREFUNCTION2(SSL_CTX_use_certificate, int, SSL_CTX*, X509*)
DECLAREFUNCTION1(SSL_get0_verified_chain, STACK_OF(X509) *, const void*)
DECLAREFUNCTION1(SSL_get_SSL_CTX, SSL_CTX*, const SSL*)
DECLAREFUNCTION0(SSL_get_ex_data_X509_STORE_CTX_idx, int)
DECLAREFUNCTION4(X509_ALGOR_get0, void, const void**, int*, const void**, const void*)
DECLAREFUNCTION1(X509_SIG_free, void, void*)
DECLAREFUNCTION3(X509_SIG_get0, void, const void*, const void**, const void**)
DECLAREFUNCTION1(X509_STORE_CTX_get0_cert, X509*, const X509_STORE_CTX*)
DECLAREFUNCTION1(X509_STORE_CTX_get0_untrusted, STACK_OF(X509) *, const X509_STORE_CTX*)
DECLAREFUNCTION2(X509_STORE_CTX_get_ex_data, SSL*, const X509_STORE_CTX*, int)
DECLAREFUNCTION2(X509_STORE_CTX_set0_verified_chain, void, X509_STORE_CTX*, STACK_OF(X509) *)
DECLAREFUNCTION2(X509_STORE_CTX_set_error, void, X509_STORE_CTX*, int)
DECLAREFUNCTION2(X509_STORE_add_cert, int, X509_STORE*, X509*)
DECLAREFUNCTION1(X509_chain_up_ref, STACK_OF(X509) *, STACK_OF(X509) *)
DECLAREFUNCTION1(X509_free, void, void*)
DECLAREFUNCTION1(X509_get0_serialNumber, ASN1_INTEGER*, X509*)
DECLAREFUNCTION1(X509_get_issuer_name, X509_NAME*, X509*)
DECLAREFUNCTION1(X509_get_pubkey, EVP_PKEY*, X509*)
DECLAREFUNCTION1(X509_up_ref, int, X509*)
DECLAREFUNCTION3(d2i_AutoPrivateKey, EVP_PKEY*, EVP_PKEY**, const unsigned char**, long)
DECLAREFUNCTION2(d2i_PKCS8_bio, X509_SIG*, BIO*, X509_SIG*)
DECLAREFUNCTION3(d2i_X509, X509*, X509**, const unsigned char**, long)
DECLAREFUNCTION2(i2d_ASN1_INTEGER, int, void*, unsigned char**)
DECLAREFUNCTION2(i2d_X509, int, void*, unsigned char**)
DECLAREFUNCTION2(i2d_X509_NAME, int, void*, unsigned char**)
#endif
