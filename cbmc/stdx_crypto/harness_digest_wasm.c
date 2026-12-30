/*
 * Direct-source harness for src/stdx/crypto/digest/native/digest_wasm.c.
 *
 * SC_CASE 0    block buffering, padding and 64-bit length accounting of the shared Append64/Pad64/FinishBig64, for
 *              any high length word and the fill levels around each boundary (natively: all 64 levels). A recording
 *              compress callback replaces the hash rounds, so --unsigned-overflow-check covers production code here.
 * SC_CASE 1-7  one real algorithm each, start to finish, SC_LEN bytes fed in two parts.
 * SC_CASE 8    the HMAC wrapper for a key of SC_LEN bytes, hash callbacks replaced by range checks.
 * SC_CASE 9    one compression function each (SC_LEN = 1 MD5, 2 SHA-1, 4 SHA-256, 5 SHA-512, 7 SM3) on any input.
 *
 * Hash rounds are defined modulo 2^32 or 2^64, so cases 1-9 switch off the unsigned-overflow check for the included
 * file only. All other checks stay on.
 */
#include "sc_common.h"

#if defined(__CPROVER__) && SC_CASE != 0
#pragma CPROVER check push
#pragma CPROVER check disable "unsigned-overflow"
#endif
#include SC_SRC
#if defined(__CPROVER__) && SC_CASE != 0
#pragma CPROVER check pop
#endif

/* ---- case 0: buffering, padding, length ---- */

static uint8_t g_last[BLOCK_SIZE_64];
static unsigned g_blocks;

static void Recorder(uint32_t* state, const uint8_t* block)
{
    (void)state;
    memcpy(g_last, block, BLOCK_SIZE_64);
    g_blocks++;
}

static void check_buffer64(uint32_t high, uint32_t low, const uint8_t* data, size_t len)
{
    uint32_t state[8] = {0};
    Buffer64 buffer;
    size_t used = low % BLOCK_SIZE_64;
    size_t whole = (used + len) / BLOCK_SIZE_64;
    size_t rest = (used + len) % BLOCK_SIZE_64;
    uint64_t total = (((uint64_t)high << 32) | low) + len;
#ifdef NEGATIVE_CONTROL
    const size_t digestAlloc = SHA256_DIGEST_SIZE - 1; /* caller buffer one byte short */
#else
    const size_t digestAlloc = SHA256_DIGEST_SIZE;
#endif
    uint8_t* digest = xalloc(digestAlloc);

    memset(&buffer, 0xAA, sizeof(buffer));
    buffer.lengthLow = low;
    buffer.lengthHigh = high;
    g_blocks = 0;

    Append64(&buffer, state, Recorder, data, len);
    VERIFY_ASSERT_MSG(buffer.lengthLow == (uint32_t)total && buffer.lengthHigh == (uint32_t)(total >> 32),
        "length carries across 2^32");
    VERIFY_ASSERT_MSG(g_blocks == whole, "one compression per completed block");
#ifdef __CPROVER__
    buffer.lengthLow = (uint32_t)((uint64_t)low + len); /* the value just proved, as a constant CBMC can fold */
#endif

    FinishBig64(&buffer, state, Recorder, digest, SHA256_DIGEST_SIZE);
    VERIFY_ASSERT_MSG(g_blocks == whole + (rest > 55 ? 2 : 1), "padding uses one or two blocks");
    VERIFY_ASSERT_MSG(LoadBig64(g_last + LENGTH_OFFSET_64) == total << 3, "message bit length");
    VERIFY_ASSERT_MSG(rest > 55 || g_last[rest] == 0x80, "marker follows the message");
    if (rest <= 55 && rest >= len && len > 0) {
        size_t i = pick((unsigned)len);
        VERIFY_ASSERT_MSG(g_last[rest - len + i] == data[i], "message bytes kept");
    }
    free(digest);
}

/* ---- cases 1-8: real algorithms ---- */

static const char* const NAMES[] = {"md5", "SHA1", "sha224", "SHA256", "SHA384", "sha512", "sm3"};
#define ALG_COUNT 7

/* Digest of data[0..len) fed as [0, split) and [split, len), written to an exact-size heap buffer. */
__attribute__((unused)) static uint8_t* evp_digest(unsigned alg, const uint8_t* data, size_t len, size_t split)
{
    DynMsg msg = {false, NULL};
    unsigned int outLen = 0;
    const DigestAlgorithm* a = DYN_EVP_get_digestbyname(NAMES[alg], &msg);
    VERIFY_ASSERT(a == ALGORITHMS[alg] && msg.found);
    uint8_t* md = xalloc(a->digestSize);
    void* ctx = DYN_EVP_MD_CTX_new(&msg);
#ifdef __CPROVER__
    __CPROVER_assume(ctx != NULL);
#endif
    VERIFY_ASSERT(DYN_EVP_DigestUpdate(ctx, data, (int64_t)len, &msg) == 0); /* not started */
    VERIFY_ASSERT(DYN_EVP_DigestInit_ex(ctx, a, NULL, &msg) == 1);
    VERIFY_ASSERT(DYN_EVP_DigestUpdate(ctx, data, -1, &msg) == 0);
    VERIFY_ASSERT(DYN_EVP_DigestUpdate(ctx, data, (int64_t)split, &msg) == 1);
    VERIFY_ASSERT(DYN_EVP_DigestUpdate(ctx, data + split, (int64_t)(len - split), &msg) == 1);
    VERIFY_ASSERT(DYN_EVP_DigestFinal_ex(ctx, md, &outLen, &msg) == 1);
    VERIFY_ASSERT(outLen == a->digestSize);
    VERIFY_ASSERT(DYN_EVP_DigestFinal_ex(ctx, md, &outLen, &msg) == 0); /* already finished */
    DYN_EVP_MD_CTX_free(ctx, &msg);
    return md;
}

__attribute__((unused)) static uint8_t* hmac_digest(unsigned alg, const uint8_t* key, int keyLen, const uint8_t* data, size_t len)
{
    DynMsg msg = {false, NULL};
    unsigned int outLen = 0;
    const DigestAlgorithm* a = ALGORITHMS[alg];
    uint8_t* md = xalloc(a->digestSize);
    void* ctx = DYN_HMAC_CTX_new(&msg);
#ifdef __CPROVER__
    __CPROVER_assume(ctx != NULL);
#endif
    VERIFY_ASSERT(DYN_HMAC_Init_ex(ctx, NULL, 0, a, NULL, &msg) == 0); /* no key yet */
    VERIFY_ASSERT(DYN_HMAC_Init_ex(ctx, key, -1, a, NULL, &msg) == 0);
    VERIFY_ASSERT(DYN_HMAC_Init_ex(ctx, key, keyLen, a, NULL, &msg) == 1);
    VERIFY_ASSERT(DYN_HMAC_Update(ctx, data, len, &msg) == 1);
    VERIFY_ASSERT(DYN_HMAC_Final(ctx, md, &outLen, &msg) == 1 && outLen == a->digestSize);
    VERIFY_ASSERT(DYN_HMAC_Final(ctx, md, &outLen, &msg) == 0);
    DYN_HMAC_CTX_free(ctx, &msg);
    return md;
}

#ifdef __CPROVER__
#if SC_CASE == 8
static void FakeStart(void* ctx)
{
    SC_WRITABLE(ctx, sizeof(HashContext));
}
static void FakeAppend(void* ctx, const uint8_t* data, size_t len)
{
    SC_WRITABLE(ctx, sizeof(HashContext));
    SC_READABLE(data, len);
}
static void FakeFinish(void* ctx, uint8_t* digest)
{
    SC_WRITABLE(ctx, sizeof(HashContext));
    SC_WRITABLE(digest, MAX_DIGEST_SIZE);
}
#endif

int main(void)
{
#if SC_CASE == 0
    /* SC_LEN new bytes on top of the fill levels around each boundary, with and without a carry out of the low length word. */
    uint8_t* data = xalloc(SC_LEN);
    uint32_t high = nondet_uint();
    __CPROVER_assume(high < (1U << 29) - 1); /* the standards limit a message to 2^64 - 1 bits */
    static const unsigned USED[] = {0, 1, 47, 54, 55, 56, 62, 63};
    for (unsigned i = 0; i < sizeof(USED) / sizeof(USED[0]); i++) {
        check_buffer64(high, USED[i], data, SC_LEN);
        check_buffer64(high, 0xFFFFFFC0U + USED[i], data, SC_LEN);
    }
    free(data);
#elif SC_CASE <= ALG_COUNT
    /*
     * Concrete message and length keep the round loops foldable. Rounds never branch or index on message bytes, and
     * case 9 covers arbitrary ones. A typed context (not the HashContext union) lets CBMC propagate the fill level.
     */
    static const uint8_t data[SC_LEN] = {1, 2, 3};
#if SC_CASE == 1
    Md5Context ctx;
#elif SC_CASE == 2
    Sha1Context ctx;
#elif SC_CASE == 5 || SC_CASE == 6
    Sha512Context ctx;
#else
    Sha256Context ctx;
#endif
    const DigestAlgorithm* a = ALGORITHMS[SC_CASE - 1];
    uint8_t* md = xalloc(a->digestSize);
    VERIFY_ASSERT(StartDigest(a, &ctx, NULL) == 1);
    VERIFY_ASSERT(AppendDigest(a, &ctx, data, 2, NULL) == 1);
    VERIFY_ASSERT(AppendDigest(a, &ctx, data + 2, SC_LEN - 2, NULL) == 1);
    VERIFY_ASSERT(FinishDigest(a, md, &ctx, NULL) == 1);
    VERIFY_ASSERT_MSG(ctx.state[0] == 0 && ctx.buffer.block[0] == 0, "context wiped");
    free(md);
#elif SC_CASE == 8
    /* The HMAC wrapper itself, for any key length; the hash is replaced by callbacks that check their ranges. */
    static const DigestAlgorithm fake = {"fake", MAX_DIGEST_SIZE, MAX_BLOCK_SIZE, FakeStart, FakeAppend, FakeFinish};
    HmacContext ctx = {0};
    size_t keyLen = SC_LEN;
    uint8_t* key = xalloc(MAX_BLOCK_SIZE + 2);
    uint8_t* md = xalloc(MAX_DIGEST_SIZE);
    VERIFY_ASSERT(DYN_HMAC_Init_ex(&ctx, NULL, 0, &fake, NULL, NULL) == 0);
    VERIFY_ASSERT(DYN_HMAC_Init_ex(&ctx, key + (MAX_BLOCK_SIZE + 2 - keyLen), (int)keyLen, &fake, NULL, NULL) == 1);
    VERIFY_ASSERT(DYN_HMAC_Update(&ctx, key, 3, NULL) == 1);
    VERIFY_ASSERT(DYN_HMAC_Final(&ctx, md, NULL, NULL) == 1);
    VERIFY_ASSERT(DYN_HMAC_Final(&ctx, md, NULL, NULL) == 0);
    free(key);
    free(md);
#else
    /* Any chaining value and any block, with the block in an exact-size object. */
    uint8_t* block = xalloc(SC_LEN == 5 ? BLOCK_SIZE_128 : BLOCK_SIZE_64);
#if SC_LEN == 5
    uint64_t* state = xalloc(8 * sizeof(uint64_t));
    Sha512Compress(state, block);
#else
    uint32_t* state = xalloc((SC_LEN == 1 ? 4 : SC_LEN == 2 ? 5 : 8) * sizeof(uint32_t));
    (SC_LEN == 1 ? Md5Compress : SC_LEN == 2 ? Sha1Compress : SC_LEN == 4 ? Sha256Compress : Sm3Compress)(state, block);
#endif
    free(state);
    free(block);
#endif
    return 0;
}
#else

static uint8_t* message(size_t len)
{
    uint8_t* p = xalloc(len == 0 ? 1 : len);
    for (size_t i = 0; i < len; i++) {
        p[i] = (uint8_t)(i * 7 + 3);
    }
    return p;
}

/* Rows computed by Python hashlib/hmac, an implementation independent of the code under test. */
typedef struct Vector {
    unsigned alg;
    int keyLen; /* -1: plain digest */
    size_t len;
    const char* hex;
} Vector;
#ifdef SC_VECTORS
static const Vector VECTORS[] = {
#include SC_VECTORS
};
#endif

static void expect_hex(const uint8_t* md, const char* hex)
{
    char text[2 * MAX_DIGEST_SIZE + 1] = {0};
    for (size_t i = 0; hex[2 * i] != '\0'; i++) {
        snprintf(text + 2 * i, 3, "%02x", md[i]);
    }
    VERIFY_ASSERT_MSG(strcmp(text, hex) == 0, "digest matches the reference");
}

int main(void)
{
    static const size_t LENS[] = {0, 1, 2, 3, 54, 55, 56, 57, 63, 64, 65, 110, 111, 112, 113, 119, 120, 121, 127, 128,
        129, 183, 184, 239, 240, 255, 256, 257};
    static const uint64_t PRIOR[] = {0, 64, 0xFFFFFFC0ULL, 0x1FFFFFC0ULL, 0x20000000ULL, 0xFFFFFFFFC0ULL,
        0x1FFFFFFFFFFFF000ULL};
    unsigned long checks = 0;

    for (size_t p = 0; p < sizeof(PRIOR) / sizeof(PRIOR[0]); p++) {
        for (size_t used = 0; used < 64; used++) {
            for (size_t len = 0; len <= 200; len++) {
                uint8_t* data = message(len);
                check_buffer64((uint32_t)(PRIOR[p] >> 32), (uint32_t)PRIOR[p] + (uint32_t)used, data, len);
                free(data);
                checks++;
            }
        }
    }
    for (unsigned alg = 0; alg < ALG_COUNT; alg++) {
        for (size_t l = 0; l < sizeof(LENS) / sizeof(LENS[0]); l++) {
            uint8_t* data = message(LENS[l]);
            uint8_t* whole = evp_digest(alg, data, LENS[l], 0);
            for (size_t split = 1; split <= LENS[l]; split++) {
                uint8_t* md = evp_digest(alg, data, LENS[l], split);
                VERIFY_ASSERT_MSG(memcmp(md, whole, ALGORITHMS[alg]->digestSize) == 0, "splitting changes nothing");
                free(md);
                checks++;
            }
            free(whole);
            free(data);
        }
    }

    /* SHA-512 keeps a 128-bit length; check the carry out of the low word. */
    Sha512Context sha;
    uint8_t block[BLOCK_SIZE_128] = {0};
    Sha512Start(&sha);
    sha.buffer.lengthLow = UINT64_MAX - (BLOCK_SIZE_128 - 1);
    Sha512Append(&sha, block, sizeof(block));
    VERIFY_ASSERT(sha.buffer.lengthLow == 0 && sha.buffer.lengthHigh == 1);

    /* The context sizes native.cj allocates must be enough. */
    void* ctx = xalloc(MD5_STRUCT_SIZE);
    uint8_t* md = xalloc(MD5_DIGEST_SIZE);
    VERIFY_ASSERT(DYN_MD5_Init(ctx, NULL) && DYN_MD5_Update(ctx, "abc", 3, NULL) && DYN_MD5_Final(md, ctx, NULL));
    free(ctx);
    free(md);
    ctx = xalloc(SHA512_STRUCT_SIZE);
    md = xalloc(SHA384_DIGEST_SIZE);
    VERIFY_ASSERT(DYN_SHA384_Init(ctx, NULL) && DYN_SHA384_Update(ctx, block, 113, NULL) &&
        DYN_SHA384_Final(md, ctx, NULL));
    VERIFY_ASSERT(DYN_SHA384_Update(ctx, NULL, 1, NULL) == 0 && DYN_SHA384_Update(ctx, NULL, 0, NULL) == 1);
    free(ctx);
    free(md);
    VERIFY_ASSERT(DYN_EVP_get_digestbyname("sha25", NULL) == NULL && DYN_EVP_get_digestbyname("", NULL) == NULL);

    size_t vectors = 0;
#ifdef SC_VECTORS
    for (; vectors < sizeof(VECTORS) / sizeof(VECTORS[0]); vectors++) {
        const Vector* v = &VECTORS[vectors];
        uint8_t* data = message(v->len);
        uint8_t* key = message(v->keyLen < 0 ? 0 : (size_t)v->keyLen);
        md = v->keyLen < 0 ? evp_digest(v->alg, data, v->len, v->len / 2)
                           : hmac_digest(v->alg, key, v->keyLen, data, v->len);
        expect_hex(md, v->hex);
        free(md);
        free(key);
        free(data);
    }
#else
    (void)expect_hex;
#endif
    printf("%lu boundary checks, %zu reference vectors\n", checks, vectors);
    return 0;
}
#endif
