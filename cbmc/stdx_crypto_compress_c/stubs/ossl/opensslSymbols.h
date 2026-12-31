/* The part of OpenSSL 3 and of dynamicLoader/opensslSymbols.h that der_cert.c uses. The runner also compiles the harness against the real ones. */
#ifndef STUB_OPENSSL_SYMBOLS_H
#define STUB_OPENSSL_SYMBOLS_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <time.h>
#define STACK_OF(type) struct stack_st_##type
struct stack_st_X509;
struct stack_st_X509_EXTENSION;
typedef struct asn1_string_st { int length; int type; unsigned char* data; long flags; } ASN1_STRING;
typedef struct asn1_string_st ASN1_INTEGER, ASN1_TIME, ASN1_BIT_STRING, ASN1_IA5STRING, ASN1_OCTET_STRING;
typedef struct asn1_object_st ASN1_OBJECT;
typedef struct bignum_st BIGNUM;
typedef struct evp_pkey_st EVP_PKEY;
typedef struct evp_md_st EVP_MD;
typedef struct x509_st X509;
typedef struct X509_req_st X509_REQ;
typedef struct X509_name_st X509_NAME;
typedef struct X509_extension_st X509_EXTENSION;
typedef struct x509_store_st X509_STORE;
typedef struct x509_store_ctx_st X509_STORE_CTX;
typedef struct X509_VERIFY_PARAM_st X509_VERIFY_PARAM;
typedef struct v3_ext_ctx { int flags; void* db; } X509V3_CTX;
typedef struct GENERAL_NAME_st { int type; union { char* ptr; ASN1_IA5STRING* rfc822Name; ASN1_IA5STRING* dNSName; ASN1_OCTET_STRING* iPAddress; } d; } GENERAL_NAME;
typedef STACK_OF(GENERAL_NAME) GENERAL_NAMES;
typedef STACK_OF(ASN1_OBJECT) EXTENDED_KEY_USAGE;
#define GEN_EMAIL 1
#define GEN_DNS 2
#define GEN_IPADD 7
#define KU_DECIPHER_ONLY 0x8000
#define NID_key_usage 83
#define NID_subject_alt_name 85
#define NID_ext_key_usage 126
#define NID_server_auth 129
#define NID_client_auth 130
#define NID_code_sign 131
#define NID_email_protect 132
#define NID_time_stamp 133
#define NID_OCSP_sign 180
#define NID_anyExtendedKeyUsage 910
typedef struct DynMsg { bool found; const char* funcName; } DynMsg;
void DynPopFree(void* extlist, const char* funcName, DynMsg* dynMsg);
#define DECLAREFUNCTION0(n, r) r DYN_##n(DynMsg* m);
#define DECLAREFUNCTION1(n, r, a) r DYN_##n(a, DynMsg* m);
#define DECLAREFUNCTION2(n, r, a, b) r DYN_##n(a, b, DynMsg* m);
#define DECLAREFUNCTION3(n, r, a, b, c) r DYN_##n(a, b, c, DynMsg* m);
#define DECLAREFUNCTION4(n, r, a, b, c, d) r DYN_##n(a, b, c, d, DynMsg* m);
#define DECLAREFUNCTION6(n, r, a, b, c, d, e, f) r DYN_##n(a, b, c, d, e, f, DynMsg* m);
#define DECLAREFUNCTION7(n, r, a, b, c, d, e, f, g) r DYN_##n(a, b, c, d, e, f, g, DynMsg* m);
/* declarations copied from dynamicLoader */
DECLAREFUNCTION1(ASN1_BIT_STRING_free, void, void*)
DECLAREFUNCTION1(ASN1_INTEGER_free, void, ASN1_INTEGER*)
DECLAREFUNCTION0(ASN1_INTEGER_new, ASN1_INTEGER*)
DECLAREFUNCTION1(ASN1_STRING_get0_data, const unsigned char*, const ASN1_STRING*)
DECLAREFUNCTION1(ASN1_STRING_length, int, const ASN1_STRING*)
DECLAREFUNCTION1(ASN1_TIME_free, void, ASN1_TIME*)
DECLAREFUNCTION0(ASN1_TIME_new, ASN1_TIME*)
DECLAREFUNCTION2(ASN1_TIME_set_string, int, ASN1_TIME*, const char*)
DECLAREFUNCTION1(BN_free, void, BIGNUM*)
DECLAREFUNCTION2(BN_hex2bn, int, BIGNUM**, const char*)
DECLAREFUNCTION0(BN_new, BIGNUM*)
DECLAREFUNCTION2(BN_to_ASN1_INTEGER, ASN1_INTEGER*, const BIGNUM*, ASN1_INTEGER*)
DECLAREFUNCTION0(ERR_clear_error, char*)
DECLAREFUNCTION0(ERR_get_error, unsigned long)
DECLAREFUNCTION1(EVP_PKEY_free, void, EVP_PKEY*)
DECLAREFUNCTION1(GENERAL_NAME_free, void, void*)
DECLAREFUNCTION1(OBJ_obj2nid, int, const ASN1_OBJECT*)
DECLAREFUNCTION1(OPENSSL_sk_free, void, void*)
DECLAREFUNCTION0(OPENSSL_sk_new_null, void*)
DECLAREFUNCTION1(OPENSSL_sk_num, int, void*)
DECLAREFUNCTION2(OPENSSL_sk_push, int, void*, void*)
DECLAREFUNCTION2(OPENSSL_sk_value, void*, void*, int)
DECLAREFUNCTION4(X509V3_EXT_conf_nid, X509_EXTENSION*, void*, X509V3_CTX*, int, const char*)
DECLAREFUNCTION1(X509V3_EXT_d2i, void*, X509_EXTENSION*)
DECLAREFUNCTION3(X509V3_EXT_i2d, X509_EXTENSION*, int, int, void*)
DECLAREFUNCTION1(X509_EXTENSION_free, void, X509_EXTENSION*)
DECLAREFUNCTION1(X509_EXTENSION_get_object, ASN1_OBJECT*, X509_EXTENSION*)
DECLAREFUNCTION7(X509_NAME_add_entry_by_txt, int, X509_NAME*, char*, int, const unsigned char*, int, int, int)
DECLAREFUNCTION1(X509_NAME_free, void, X509_NAME*)
DECLAREFUNCTION0(X509_NAME_new, X509_NAME*)
DECLAREFUNCTION2(X509_REQ_add_extensions, int, X509_REQ*, const STACK_OF(X509_EXTENSION) *)
DECLAREFUNCTION1(X509_REQ_free, void, void*)
DECLAREFUNCTION1(X509_REQ_get_extensions, STACK_OF(X509_EXTENSION) *, X509_REQ*)
DECLAREFUNCTION0(X509_REQ_new, X509_REQ*)
DECLAREFUNCTION2(X509_REQ_set_pubkey, int, X509_REQ*, EVP_PKEY*)
DECLAREFUNCTION2(X509_REQ_set_subject_name, int, X509_REQ*, const X509_NAME*)
DECLAREFUNCTION3(X509_REQ_sign, int, X509_REQ*, EVP_PKEY*, const EVP_MD*)
DECLAREFUNCTION1(X509_STORE_CTX_free, void, X509_STORE_CTX*)
DECLAREFUNCTION1(X509_STORE_CTX_get0_param, X509_VERIFY_PARAM*, const X509_STORE_CTX*)
DECLAREFUNCTION4(X509_STORE_CTX_init, int, X509_STORE_CTX*, X509_STORE*, X509*, STACK_OF(X509) *)
DECLAREFUNCTION0(X509_STORE_CTX_new, X509_STORE_CTX*)
DECLAREFUNCTION2(X509_STORE_add_cert, int, X509_STORE*, X509*)
DECLAREFUNCTION1(X509_STORE_free, void, X509_STORE*)
DECLAREFUNCTION0(X509_STORE_new, X509_STORE*)
DECLAREFUNCTION2(X509_VERIFY_PARAM_set_time, void, X509_VERIFY_PARAM*, time_t)
DECLAREFUNCTION3(X509_add_ext, int, X509*, X509_EXTENSION*, int)
DECLAREFUNCTION1(X509_free, void, void*)
DECLAREFUNCTION4(X509_get_ext_d2i, void*, const X509*, int, int*, int*)
DECLAREFUNCTION0(X509_new, X509*)
DECLAREFUNCTION2(X509_set1_notAfter, int, X509*, const ASN1_TIME*)
DECLAREFUNCTION2(X509_set1_notBefore, int, X509*, const ASN1_TIME*)
DECLAREFUNCTION2(X509_set_issuer_name, int, X509*, const X509_NAME*)
DECLAREFUNCTION2(X509_set_pubkey, int, X509*, EVP_PKEY*)
DECLAREFUNCTION2(X509_set_serialNumber, int, X509*, ASN1_INTEGER*)
DECLAREFUNCTION2(X509_set_subject_name, int, X509*, const X509_NAME*)
DECLAREFUNCTION2(X509_set_version, int, X509*, long)
DECLAREFUNCTION3(X509_sign, int, X509*, EVP_PKEY*, const EVP_MD*)
DECLAREFUNCTION1(X509_verify_cert, int, X509_STORE_CTX*)
DECLAREFUNCTION6(a2i_GENERAL_NAME, void*, void*, const void*, X509V3_CTX*, int, const char*, int)
DECLAREFUNCTION3(d2i_AutoPrivateKey, EVP_PKEY*, EVP_PKEY**, const unsigned char**, long)
DECLAREFUNCTION3(d2i_PUBKEY, EVP_PKEY*, EVP_PKEY**, const unsigned char**, long)
DECLAREFUNCTION3(d2i_X509, X509*, X509**, const unsigned char**, long)
DECLAREFUNCTION3(d2i_X509_NAME, void*, void**, const unsigned char**, long)
DECLAREFUNCTION3(d2i_X509_REQ, X509_REQ*, X509_REQ**, const unsigned char**, long)
DECLAREFUNCTION2(i2d_X509, int, void*, unsigned char**)
DECLAREFUNCTION2(i2d_X509_NAME, int, void*, unsigned char**)
DECLAREFUNCTION2(i2d_X509_REQ, int, void*, unsigned char**)
#endif
