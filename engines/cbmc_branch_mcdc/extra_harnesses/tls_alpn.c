#define extra guard_checks
#include "alpn.c"
#undef extra
static void extra(void)
{
    guard_checks();
    SSL_CTX c = {0};
    SSL s = {&c};
    const unsigned char *p = (const unsigned char *)"a";
    unsigned n = 3;
    CJ_TLS_DYN_GetAlpnSelected(&s, &p, NULL, NULL);
    VERIFY_ASSERT(!p);
    CJ_TLS_DYN_GetAlpnSelected(&s, &p, &n, NULL);
    VERIFY_ASSERT(!p && !n);
    VERIFY_ASSERT(CJ_TLS_DYN_SetServerAlpnProtos(NULL, NULL, 0, NULL) == -1);
    VERIFY_ASSERT(CJ_TLS_DYN_SetClientAlpnProtocols(NULL, NULL, 0, NULL) == -1);
}
