/*
 * Direct-source harness for src/stdx/crypto/x509/native/x509_keys_certs.c.
 *
 * The file holds one function, DYN_CJCheckKeyType. It is checked for every key id and every requested type: the
 * result matches the specification, the key is only read, and ownership stays with the caller.
 */
#include "sc_common.h"
#include SC_SRC

struct evp_pkey_st {
    void* pkey;
    int type;
};

static int g_lookups;

int DYN_EVP_PKEY_get_base_id(EVP_PKEY* key, DynMsg* m)
{
    VERIFY_ASSERT_MSG(key != NULL, "key pointer passed through");
    g_lookups++;
    if (m != NULL && !m->found) {
        return 0; /* symbol missing: the loader reports id 0 */
    }
    return key->type;
}

static void check(int id, int keyType, bool found)
{
#ifdef NEGATIVE_CONTROL
    /* A handle of the wrong type: smaller than the object the callee reads. */
    EVP_PKEY* key = xalloc(offsetof(EVP_PKEY, type));
#else
    EVP_PKEY* key = xalloc(sizeof(EVP_PKEY));
    key->pkey = NULL;
    key->type = id;
#endif
    DynMsg msg = {found, NULL};
    g_lookups = 0;
    bool got = DYN_CJCheckKeyType(key, keyType, &msg);
    int seen = found ? id : 0;
    bool want = keyType != 0 ? seen == keyType
                             : seen == EVP_PKEY_RSA || seen == EVP_PKEY_EC || seen == EVP_PKEY_DSA;
    VERIFY_ASSERT_MSG(got == want, "type check matches the specification");
    VERIFY_ASSERT_MSG(!got || seen != 0, "an unknown key never matches");
    VERIFY_ASSERT(g_lookups == 1);
#ifndef NEGATIVE_CONTROL
    VERIFY_ASSERT_MSG(key->type == id && key->pkey == NULL, "key unchanged");
#endif
    free(key); /* a double free here would mean the callee released it */
}

int main(void)
{
#ifdef __CPROVER__
    check(nondet_int(), nondet_int(), nondet_bool());
#else
    static const int IDS[] = {0, -1, EVP_PKEY_RSA, EVP_PKEY_RSA_PSS, EVP_PKEY_DH, EVP_PKEY_DSA, EVP_PKEY_EC,
        EVP_PKEY_ED25519, INT_MAX, INT_MIN};
    for (unsigned i = 0; i < 10; i++) {
        for (unsigned j = 0; j < 10; j++) {
            check(IDS[i], IDS[j], true);
            check(IDS[i], IDS[j], false);
        }
    }
    printf("200 key type combinations\n");
#endif
    return 0;
}
