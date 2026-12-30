#ifndef CJCJ_STUB_OPENSSL_SHA_H
#define CJCJ_STUB_OPENSSL_SHA_H
#include <stdint.h>
typedef struct SHA256state_st {
    uint32_t state;
    uint32_t bytes_seen;
} SHA256_CTX;
#endif
