static void extra(void)
{
    BioData data = {.length = 1};
    BIO bio = {.data = &data};
    ExceptionData e = {0};
    char b;
    VERIFY_ASSERT(BioPuts(NULL, "a") == -1 && BioPuts(&bio, NULL) == -1);
    VERIFY_ASSERT(BioRead(&bio, &b, 1) == -1);
    VERIFY_ASSERT(BioWrite(&bio, "a", 1) == 0);
    data.position = data.length = (size_t)INT_MAX + 1;
    VERIFY_ASSERT(CJ_TLS_BIO_Unmap(&bio, 0, &e, NULL) == CJTLS_FAIL);
    VERIFY_ASSERT(e.constMessage != NULL && data.position == 0);
}
