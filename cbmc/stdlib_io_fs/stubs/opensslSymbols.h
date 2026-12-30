/* Minimal OpenSSL type model for der_cert.c; objects are refcounted, stacks hold <= 8. */
#ifndef IO_FS_STUB_OPENSSL_SYMBOLS_H
#define IO_FS_STUB_OPENSSL_SYMBOLS_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <time.h>

typedef struct DynMsg {
    bool found;
    const char* funcName;
} DynMsg;

typedef struct { int refs; } X509;
typedef struct { int refs; } X509_REQ;
typedef struct { int refs; } X509_NAME;
typedef struct { int refs; } EVP_PKEY;
typedef struct { int refs; } BIGNUM;
typedef struct { int refs; } ASN1_INTEGER;
typedef struct { int refs; } ASN1_TIME;
typedef struct { int unused; } EVP_MD;
typedef struct { int nid; int refs; } ASN1_OBJECT;
typedef struct { int refs; int nid; ASN1_OBJECT* object; } X509_EXTENSION;
typedef struct { int refs; X509* certs[4]; int n; } X509_STORE;
typedef struct { int64_t time; } X509_VERIFY_PARAM;
typedef struct { int refs; int inited; X509_VERIFY_PARAM param; } X509_STORE_CTX;
typedef struct { void* db; } X509V3_CTX;
typedef struct { int refs; int length; unsigned char* data; } ASN1_STRING;
typedef ASN1_STRING ASN1_IA5STRING;
typedef ASN1_STRING ASN1_OCTET_STRING;
typedef ASN1_STRING ASN1_BIT_STRING;
typedef struct {
    int type;
    union {
        ASN1_IA5STRING* rfc822Name;
        ASN1_IA5STRING* dNSName;
        ASN1_OCTET_STRING* iPAddress;
        void* directoryName;
    } d;
    int refs;
} GENERAL_NAME;

#define STACK_OF(type) struct stack_st_##type
STACK_OF(X509_EXTENSION);
STACK_OF(X509);
typedef STACK_OF(GENERAL_NAME) GENERAL_NAMES;
typedef STACK_OF(ASN1_OBJECT) EXTENDED_KEY_USAGE;

#define GEN_EMAIL 1
#define GEN_DNS 2
#define GEN_DIRNAME 4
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
#define NID_ipsec_IKE 1022
#define NID_anyExtendedKeyUsage 910
#endif
