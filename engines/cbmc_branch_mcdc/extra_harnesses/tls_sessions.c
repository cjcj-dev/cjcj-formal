static int called;
static void assigned(const SSL *s, SSL_SESSION *ss) { called++; }
static void stored(const SSL *s, const unsigned char *p, size_t n, SSL_SESSION *ss) { called++; }
static void removed(SSL_CTX *c, const unsigned char *p, size_t n, SSL_SESSION *ss) { called++; }
static SSL_SESSION session;
static SSL_SESSION *lookup(SSL *s, const unsigned char *p, unsigned n)
{
    if (*p == 0) return NULL;
    session.live = 1;
    g_live_sessions++;
    return &session;
}
static void extra(void)
{
    SSL s = {0};
    SSL_CTX ctx = {0};
    unsigned char id = 0;
    const unsigned char *bytes = &id;
    size_t n = 1;
    session.live = 1;
    g_live_sessions = 1;
    CJ_TLS_DYN_DeleteSession(NULL, NULL);
    VERIFY_ASSERT(!CJ_TLS_DYN_IncrementUse(NULL, NULL) && CJ_TLS_DYN_IncrementUse(&session, NULL));
    CJ_TLS_DYN_GetSessionId(NULL, &bytes, &n, NULL);
    CJ_TLS_DYN_GetSessionId(&session, NULL, &n, NULL);
    CJ_TLS_DYN_GetSessionId(&session, &bytes, NULL, NULL);
    CJ_TLS_DYN_GetSessionId(&session, &bytes, &n, NULL);
    VERIFY_ASSERT(!bytes && !n);
    for (int i = 0; i < 3; ++i) {
        SSL_CTX *c = i == 0 ? NULL : &ctx;
        unsigned char *p = i == 1 ? NULL : &id;
        VERIFY_ASSERT(CJ_TLS_DYN_SetSessionIdOnly(c,p,1,NULL) == (i==2 ? 1 : -1));
        VERIFY_ASSERT(CJ_TLS_DYN_SetSessionIdContext(c,p,1,NULL) == (i==2 ? 1 : -1));
    }
    NewSessionCallback(&s, NULL);
    NewSessionCallback(&s, &session);
    RemoveSessionCallback(&ctx, NULL);
    RemoveSessionCallback(&ctx, &session);
    SessionReusedCallback(NULL, &session);
    SessionReusedCallback(&s, NULL);
    SessionReusedCallback(&s, &session);
    VERIFY_ASSERT(!GetSessionCallback(&s, &id, 1, NULL));
    CJ_TLS_DYN_SetSessionCallback(stored, removed, lookup, assigned);
    SessionReusedCallback(&s, &session);
    RemoveSessionCallback(&ctx, &session);
    g_cfg = (MockConfig){.has_id_ctx=1};
    NewSessionCallback(&s, &session);
    g_cfg.i2d_ok = g_cfg.d2i_ok = 1;
    NewSessionCallback(&s, &session);
    VERIFY_ASSERT(called == 2);
    CJ_TLS_DYN_DeleteSession(&session, NULL);
    int copy = 1;
    VERIFY_ASSERT(!GetSessionCallback(&s, NULL, 1, &copy));
    VERIFY_ASSERT(!GetSessionCallback(&s, &id, 0, &copy));
    VERIFY_ASSERT(!GetSessionCallback(&s, &id, 33, &copy));
    VERIFY_ASSERT(!GetSessionCallback(&s, &id, 1, &copy) && copy == 1);
    id = 1;
    CJ_TLS_DYN_DeleteSession(GetSessionCallback(&s, &id, 1, NULL), NULL);
    CJ_TLS_DYN_DeleteSession(GetSessionCallback(&s, &id, 1, &copy), NULL);
    VERIFY_ASSERT(!copy && !g_live_sessions && !g_live_der_bufs);
}
