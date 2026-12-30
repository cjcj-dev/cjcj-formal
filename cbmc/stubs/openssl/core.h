#ifndef CJCJ_STUB_OPENSSL_CORE_H
#define CJCJ_STUB_OPENSSL_CORE_H

#include <stddef.h>

typedef struct ossl_lib_ctx_st OSSL_LIB_CTX;
typedef struct ossl_core_handle_st OSSL_CORE_HANDLE;
typedef struct ossl_provider_st OSSL_PROVIDER;

typedef struct ossl_dispatch_st {
    int function_id;
    void (*function)(void);
} OSSL_DISPATCH;

typedef struct ossl_algorithm_st {
    const char* algorithm_names;
    const char* property_definition;
    const OSSL_DISPATCH* implementation;
    const char* algorithm_description;
} OSSL_ALGORITHM;

typedef int (OSSL_provider_init_fn)(
    const OSSL_CORE_HANDLE* handle,
    const OSSL_DISPATCH* in,
    const OSSL_DISPATCH** out,
    void** provctx);

#define OSSL_OP_KEYMGMT 10
#define OSSL_OP_SIGNATURE 12
#define OSSL_OP_ASYM_CIPHER 13

#define OSSL_FUNC_PROVIDER_TEARDOWN 1024
#define OSSL_FUNC_PROVIDER_QUERY_OPERATION 1027

#endif /* CJCJ_STUB_OPENSSL_CORE_H */
