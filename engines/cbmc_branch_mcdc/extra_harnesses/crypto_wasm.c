/* Functional API validation only. Exercise public argument and lifecycle checks. */
static void extra(void)
{
    uint8_t data[32] = {0}, out[64] = {0};
    int n = 0;
    const void *cbc = DYN_EVP_CIPHER_fetch(NULL, "SM4-CBC", NULL, NULL);
    const void *gcm = DYN_EVP_CIPHER_fetch(NULL, "SM4-GCM", NULL, NULL);
    VERIFY_ASSERT(cbc && gcm && !DYN_EVP_CIPHER_fetch(NULL, NULL, NULL, NULL));
    VERIFY_ASSERT(!DYN_EVP_CIPHER_fetch(NULL, "unknown", NULL, NULL));
    void *c = DYN_EVP_CIPHER_CTX_new(NULL);
    VERIFY_ASSERT(c && !DYN_EVP_CIPHER_CTX_set_padding(NULL, 0, NULL));
    VERIFY_ASSERT(!DYN_EVP_EncryptInit_ex(NULL, cbc, NULL, NULL, NULL, NULL));
    VERIFY_ASSERT(!DYN_EVP_EncryptInit_ex(c, NULL, NULL, NULL, NULL, NULL));
    VERIFY_ASSERT(!DYN_EVP_EncryptUpdate(NULL, out, &n, data, 1, NULL));
    VERIFY_ASSERT(!DYN_EVP_EncryptUpdate(c, out, &n, data, 1, NULL));
    VERIFY_ASSERT(!DYN_EVP_EncryptFinal_ex(c, out, NULL, NULL));
    VERIFY_ASSERT(!DYN_EVP_CIPHER_CTX_ctrl(NULL, 0, 1, data, NULL));
    VERIFY_ASSERT(!DYN_EVP_CIPHER_CTX_ctrl(c, 0, 1, data, NULL));
    VERIFY_ASSERT(DYN_EVP_EncryptInit_ex(c, cbc, NULL, NULL, NULL, NULL));
    VERIFY_ASSERT(!DYN_EVP_CIPHER_CTX_ctrl(c, 0, 1, data, NULL));
    VERIFY_ASSERT(!DYN_EVP_EncryptUpdate(c, out, &n, data, 1, NULL));
    VERIFY_ASSERT(DYN_EVP_EncryptInit_ex(c, NULL, NULL, data, NULL, NULL));
    VERIFY_ASSERT(!DYN_EVP_EncryptUpdate(c, out, &n, data, 1, NULL));
    VERIFY_ASSERT(DYN_EVP_EncryptInit_ex(c, NULL, NULL, NULL, data, NULL));
    VERIFY_ASSERT(!DYN_EVP_DecryptUpdate(c, out, &n, data, 1, NULL));
    VERIFY_ASSERT(!DYN_EVP_EncryptUpdate(c, out, NULL, data, 1, NULL));
    VERIFY_ASSERT(!DYN_EVP_EncryptUpdate(c, out, &n, data, -1, NULL));
    VERIFY_ASSERT(!DYN_EVP_EncryptUpdate(c, out, &n, data, INT32_MAX, NULL));
    VERIFY_ASSERT(!DYN_EVP_EncryptUpdate(c, out, &n, NULL, 1, NULL));
    VERIFY_ASSERT(!DYN_EVP_EncryptUpdate(c, NULL, &n, data, 1, NULL));
    VERIFY_ASSERT(DYN_EVP_EncryptInit_ex(c, gcm, NULL, data, data, NULL));
    VERIFY_ASSERT(!DYN_EVP_CIPHER_CTX_ctrl(c, CTRL_AEAD_SET_IV_LENGTH, 0, NULL, NULL));
    VERIFY_ASSERT(!DYN_EVP_CIPHER_CTX_ctrl(c, CTRL_AEAD_SET_IV_LENGTH, INT_MAX, NULL, NULL));
    VERIFY_ASSERT(!DYN_EVP_CIPHER_CTX_ctrl(c, CTRL_AEAD_GET_TAG, 1, NULL, NULL));
    VERIFY_ASSERT(!DYN_EVP_CIPHER_CTX_ctrl(c, CTRL_AEAD_GET_TAG, 17, out, NULL));
    VERIFY_ASSERT(!DYN_EVP_CIPHER_CTX_ctrl(c, CTRL_AEAD_GET_TAG, 16, out, NULL));
    VERIFY_ASSERT(!DYN_EVP_CIPHER_CTX_ctrl(c, CTRL_AEAD_SET_TAG, 16, out, NULL));
    DYN_EVP_CIPHER_CTX_free(c, NULL);
    DYN_EVP_CIPHER_CTX_free(NULL, NULL);
}
