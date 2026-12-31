static SSL_SESSION *miss(SSL *ssl, const unsigned char *id, unsigned n)
{
    g_calls++;
    return NULL;
}
static void extra(void)
{
    SSL ssl = {true, NULL};
    SSL_CTX ctx = {0};
    int copy = 1;
    g_calls = 0;
    CJ_TLS_DYN_SetSessionCallback(on_put, on_remove, miss, on_assign);
    VERIFY_ASSERT(!GetSessionCallback(&ssl, g_id, 1, &copy) && copy == 1 && g_calls == 1);
    SSL_SESSION *s = sess_new();
    s->id = NULL;
    s->idLen = 1;
    RemoveSessionCallback(&ctx, s);
    VERIFY_ASSERT(g_calls == 1);
    DYN_SSL_SESSION_free(s, NULL);
    expect_clean();
}
