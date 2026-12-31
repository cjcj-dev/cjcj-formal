/* API contracts for null inputs, uninitialized contexts and optional length outputs. */
static void extra(void)
{
    unsigned char out[64];
    DynMsg msg = {0};
    VERIFY_ASSERT(!DYN_SHA256_Init(NULL, &msg));
    VERIFY_ASSERT(!DYN_SHA256_Update(NULL, NULL, 0, &msg));
    VERIFY_ASSERT(!DYN_SHA256_Final(out, NULL, &msg));
    VERIFY_ASSERT(!DYN_SHA256_Final(NULL, out, &msg));
    VERIFY_ASSERT(!DYN_CRYPTO_memcmp("x","x",1,&msg));
    VERIFY_ASSERT(DYN_CRYPTO_memcmp("x","y",1,&msg));
    VERIFY_ASSERT(!DYN_EVP_get_digestbyname(NULL, &msg));
    VERIFY_ASSERT(!DYN_EVP_get_digestbyname("sha256{", &msg));
    const void *type = DYN_EVP_get_digestbyname("sha256", &msg);
    VERIFY_ASSERT(type);
    void *d = DYN_EVP_MD_CTX_new(&msg), *h = DYN_HMAC_CTX_new(&msg);
    VERIFY_ASSERT(d && h);
    for (int i = 0; i < 2; i++) {
        VERIFY_ASSERT(!DYN_EVP_DigestInit_ex(i ? d : NULL, NULL, NULL, &msg));
        VERIFY_ASSERT(!DYN_HMAC_Init_ex(i ? h : NULL, NULL, 0, NULL, NULL, &msg));
        VERIFY_ASSERT(!DYN_HMAC_Update(i ? h : NULL, out, 0, &msg));
        VERIFY_ASSERT(!DYN_HMAC_Final(i ? h : NULL, out, NULL, &msg));
    }
    VERIFY_ASSERT(!DYN_EVP_DigestUpdate(NULL, out, 0, &msg));
    VERIFY_ASSERT(!DYN_EVP_DigestFinal_ex(NULL, out, NULL, &msg));
    VERIFY_ASSERT(DYN_EVP_DigestInit_ex(d, type, NULL, &msg));
    VERIFY_ASSERT(!DYN_EVP_DigestFinal_ex(d, NULL, NULL, &msg));
    VERIFY_ASSERT(DYN_EVP_DigestFinal_ex(d, out, NULL, &msg));
    VERIFY_ASSERT(DYN_HMAC_Init_ex(h, "a", 1, type, NULL, &msg));
    VERIFY_ASSERT(DYN_HMAC_Init_ex(h, NULL, 0, NULL, NULL, &msg));
    VERIFY_ASSERT(!DYN_HMAC_Final(h, NULL, NULL, &msg));
    VERIFY_ASSERT(DYN_HMAC_Final(h, out, NULL, &msg));
    DYN_HMAC_CTX_free(h, &msg);
    DYN_HMAC_CTX_free(NULL, &msg);
    DYN_EVP_MD_CTX_free(d, &msg);
    DYN_EVP_MD_CTX_free(NULL, &msg);
}
