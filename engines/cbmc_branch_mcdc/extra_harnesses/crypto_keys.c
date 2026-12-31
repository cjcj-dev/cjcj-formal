/* Invalid arguments must fail before a library call or output allocation. */
static void extra(void)
{
    ExceptionData e = {0};
    DynMsg m = {true, NULL};
    char text[] = "a", *out = NULL;
    size_t len = 0;
    VERIFY_ASSERT(!DYN_CjPemPasswordCb(text, 2, 0, NULL));
    VERIFY_ASSERT(DYN_CjPemPasswordCb(text, 0, 0, "a") == -1);
    VERIFY_ASSERT(!InitBioWithPem(NULL, 1, &e, &m));
    VERIFY_ASSERT(!InitBioWithPem(text, 0, &e, &m));
    VERIFY_ASSERT(!InitBioWithPem(text, INT_MAX, &e, &m));
    VERIFY_ASSERT(!LoadPrivateKey(NULL, 0, &e, &m));
    WipePrivateKeyData(NULL, &m);
    VERIFY_ASSERT(!DYN_CJX509DescribePrivateKey(NULL, 0, NULL, &m));
    VERIFY_ASSERT(!CJX509DescribeDHParameters(NULL, 0, NULL, &m));
    VERIFY_ASSERT(!CJX509DescribeDHParameters(NULL, 0, &e, &m));
    VERIFY_ASSERT(!CJX509DescribePublicKey(NULL, 0, &e, &m));
    for (int i = 0; i < 4; ++i) {
        char value[] = "x";
        int rc = DYN_CJX509EncryptPrivateKey(text, 1, i == 3 ? NULL : value,
            i == 1 ? NULL : &out, i == 2 ? NULL : &len, i == 0 ? NULL : &e, &m);
        VERIFY_ASSERT(rc == CJ_FAIL);
        if (i == 1 || i == 2) VERIFY_ASSERT(!value[0]);
    }
    for (int i = 0; i < 5; ++i) {
        int rc = CJX509DecryptPrivateKey(i == 1 ? NULL : text, 1,
            i == 2 ? NULL : &out, i == 3 ? NULL : &len, NULL, NULL, i == 0 ? NULL : &e, &m);
        VERIFY_ASSERT(rc == CJ_FAIL && !out);
    }
    expect_clean();
}
