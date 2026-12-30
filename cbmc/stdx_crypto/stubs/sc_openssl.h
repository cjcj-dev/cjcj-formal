#ifndef SC_OPENSSL_H
#define SC_OPENSSL_H
/*
 * The part of OpenSSL that keys.c and x509_keys_certs.c use. Prototypes follow dynamicLoader/declareFunction.inc and
 * constants follow the OpenSSL 3 headers, so the harnesses build without OpenSSL installed.
 */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#define EVP_PKEY_RSA 6
#define EVP_PKEY_RSA_PSS 912
#define EVP_PKEY_DH 28
#define EVP_PKEY_DSA 116
#define EVP_PKEY_EC 408
#define EVP_PKEY_ED25519 1087
#define EVP_MAX_KEY_LENGTH 64
#define EVP_MAX_IV_LENGTH 16
#define PKCS5_DEFAULT_ITER 2048
#define NID_pbes2 161
#define NID_id_scrypt 973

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
typedef struct bio_st BIO;
typedef struct bignum_st BIGNUM;
typedef struct rsa_st RSA;
typedef struct ec_key_st EC_KEY;
typedef struct dsa_st DSA;
typedef struct evp_pkey_st EVP_PKEY;
typedef struct evp_pkey_ctx_st EVP_PKEY_CTX;
typedef struct evp_md_st EVP_MD;
typedef struct evp_cipher_st EVP_CIPHER;
typedef struct evp_cipher_ctx_st EVP_CIPHER_CTX;
typedef struct engine_st ENGINE;
typedef struct ssl_ctx_st SSL_CTX;
typedef struct X509_algor_st X509_ALGOR;
typedef struct X509_sig_st X509_SIG;
typedef struct X509_pubkey_st X509_PUBKEY;
typedef struct pkcs8_priv_key_info_st PKCS8_PRIV_KEY_INFO;
typedef struct asn1_string_st ASN1_OCTET_STRING;
typedef struct asn1_object_st ASN1_OBJECT;

BIO* DYN_BIO_new_mem(DynMsg*);
long DYN_BIO_get_mem_ptr(BIO*, BUF_MEM**, DynMsg*);
void DYN_BIO_vfree(BIO*, DynMsg*);
int DYN_BIO_write(BIO*, const void*, int, DynMsg*);
void DYN_BN_clear(BIGNUM*, DynMsg*);
void DYN_CRYPTO_free(void*, DynMsg*);
void* DYN_CRYPTO_malloc(size_t, const char*, int, DynMsg*);
void* DYN_OPENSSL_memdup(void*, size_t, DynMsg*);
void* DYN_OPENSSL_secure_malloc(size_t, DynMsg*);
void DYN_OPENSSL_secure_free(void*, DynMsg*);
void DYN_OPENSSL_cleanse(void*, size_t, DynMsg*);
char* DYN_ERR_clear_error(DynMsg*);
RSA* DYN_EVP_PKEY_get1_RSA(EVP_PKEY*, DynMsg*);
void DYN_RSA_get0_key(const RSA*, const BIGNUM**, const BIGNUM**, const BIGNUM**, DynMsg*);
void DYN_RSA_free(RSA*, DynMsg*);
EC_KEY* DYN_EVP_PKEY_get1_EC_KEY(EVP_PKEY*, DynMsg*);
const BIGNUM* DYN_EC_KEY_get0_private_key(const EC_KEY*, DynMsg*);
void DYN_EC_KEY_free(EC_KEY*, DynMsg*);
DSA* DYN_EVP_PKEY_get1_DSA(EVP_PKEY*, DynMsg*);
void DYN_DSA_get0_key(const DSA*, const BIGNUM**, const BIGNUM**, DynMsg*);
void DYN_DSA_free(DSA*, DynMsg*);
int DYN_EVP_BytesToKey(const EVP_CIPHER*, const EVP_MD*, const unsigned char*, const unsigned char*, int, int,
    unsigned char*, unsigned char*, DynMsg*);
EVP_CIPHER_CTX* DYN_EVP_CIPHER_CTX_new(DynMsg*);
void DYN_EVP_CIPHER_CTX_free(EVP_CIPHER_CTX*, DynMsg*);
int DYN_EVP_CIPHER_get_block_size(const EVP_CIPHER*, DynMsg*);
int DYN_EVP_DecryptInit_ex(EVP_CIPHER_CTX*, const EVP_CIPHER*, ENGINE*, const unsigned char*, const unsigned char*,
    DynMsg*);
int DYN_EVP_DecryptUpdate(EVP_CIPHER_CTX*, unsigned char*, int*, const unsigned char*, int, DynMsg*);
int DYN_EVP_DecryptFinal_ex(EVP_CIPHER_CTX*, unsigned char*, int*, DynMsg*);
void* DYN_EVP_aes_256_cbc(DynMsg*);
const EVP_CIPHER* DYN_EVP_get_cipherbyname(const char*, DynMsg*);
const EVP_MD* DYN_EVP_md5(DynMsg*);
int DYN_EVP_PKEY_CTX_set0_rsa_oaep_label(EVP_PKEY_CTX*, char*, int, DynMsg*);
int DYN_EVP_PKEY_CTX_set_rsa_mgf1_md(EVP_PKEY_CTX*, const EVP_MD*, DynMsg*);
int DYN_EVP_PKEY_CTX_set_rsa_oaep_md(EVP_PKEY_CTX*, const EVP_MD*, DynMsg*);
void DYN_EVP_PKEY_free(EVP_PKEY*, DynMsg*);
int DYN_EVP_PKEY_get_base_id(EVP_PKEY*, DynMsg*);
PKCS8_PRIV_KEY_INFO* DYN_EVP_PKEY2PKCS8(const EVP_PKEY*, DynMsg*);
void DYN_PKCS8_PRIV_KEY_INFO_free(void*, DynMsg*);
X509_ALGOR* DYN_PKCS5_pbe2_set_iv(const EVP_CIPHER*, int, unsigned char*, int, unsigned char*, int, DynMsg*);
X509_SIG* DYN_PKCS8_set0_pbe(const char*, int, PKCS8_PRIV_KEY_INFO*, X509_ALGOR*, DynMsg*);
void DYN_X509_ALGOR_free(void*, DynMsg*);
void DYN_X509_ALGOR_get0(const void**, int*, const void**, const void*, DynMsg*);
void DYN_X509_SIG_free(void*, DynMsg*);
void DYN_X509_SIG_get0(const void*, const void**, const void**, DynMsg*);
int DYN_OBJ_obj2nid(const ASN1_OBJECT*, DynMsg*);
int DYN_SSL_CTX_check_private_key(const SSL_CTX*, DynMsg*);
EVP_PKEY* DYN_d2i_AutoPrivateKey(EVP_PKEY**, const unsigned char**, long, DynMsg*);
EVP_PKEY* DYN_d2i_KeyParams(int, EVP_PKEY**, const unsigned char**, long, DynMsg*);
EVP_PKEY* DYN_d2i_PKCS8PrivateKey_bio(BIO*, EVP_PKEY**, void*, void*, DynMsg*);
X509_SIG* DYN_d2i_PKCS8_bio(BIO*, X509_SIG*, DynMsg*);
X509_PUBKEY* DYN_d2i_X509_PUBKEY(void*, const unsigned char**, long, DynMsg*);
void DYN_X509_PUBKEY_free(X509_PUBKEY*, DynMsg*);
int DYN_i2d_PKCS8PrivateKey_bio(BIO*, const EVP_PKEY*, const EVP_CIPHER*, char*, int, void*, void*, DynMsg*);
int DYN_i2d_PKCS8_bio(BIO*, const X509_SIG*, DynMsg*);
#endif
