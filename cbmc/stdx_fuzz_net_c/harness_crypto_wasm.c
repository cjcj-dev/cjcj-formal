/*
 * Direct-source harness for src/stdx/crypto/crypto/native/crypto_wasm.c: secure random bytes and SM4 in ECB, CBC, CTR, OFB, CFB, GCM.
 * (The file has no AES, HMAC or PBKDF2.)
 *
 * Cases 3-6 are inductive steps: they start from an arbitrary context that satisfies the invariant in check_context, make one call
 * and prove the invariant again. All keys, IVs, chaining values and data are arbitrary; fill levels and sizes are constant per run.
 *
 * SC_CASE 0  CheckPadding on any block equals a plain PKCS#7 reference.
 * SC_CASE 1  RandomBytes for SC_LEN bytes: getentropy requests stay in range and never exceed 256 bytes; any request may fail.
 * SC_CASE 2  The real primitives on exact-size objects: ExpandKey (SC_LEN 0), CryptBlock (1), CryptBlock in place (2), MultiplyHash
 *            and IncrementCounter (3).
 * SC_CASE 3  UpdateCipher in ECB/CBC, SC_LEN bytes: the output buffer has exactly the size that must be written.
 * SC_CASE 4  FinishCipher in ECB/CBC with a 16-byte output buffer.
 * SC_CASE 5  UpdateCipher in CTR/OFB/CFB, SC_LEN bytes, output buffer of SC_LEN bytes.
 * SC_CASE 6  GCM: nonce of SC_LEN bytes, then AAD, text and tag.
 * SC_CASE 7  GCM control calls and InitCipher: any type and argument; key, IV and tag buffers of exactly the documented size.
 * SC_CASE 8  UpdateCipher and FinishCipher reject bad arguments and contexts that are not ready, with *outLen == 0.
 *            SC_LEN is the CipherMode. No loop of the source is ever entered: a bound of 5 suffices.
 *
 * Block arithmetic wraps on purpose (masks, counters), so the unsigned-overflow check is off for the included file only.
 *
 * NEGATIVE_CONTROL: the buffer for the final block is one byte short.
 */
#include "sc_common.h"
#include <unistd.h>

static size_t g_entropyCalls;
static uint8_t* g_entropyNext;
static size_t g_entropyLeft;

int sc_getentropy(void* buf, size_t size)
{
    VERIFY_ASSERT_MSG(size >= 1 && size <= 256, "getentropy request size");
    VERIFY_ASSERT_MSG(buf == g_entropyNext && size <= g_entropyLeft, "requests are consecutive and in range");
    g_entropyCalls++;
    if (sc_fail()) {
        return -1;
    }
    SC_WRITABLE(buf, size);
    g_entropyNext += size;
    g_entropyLeft -= size;
    return 0;
}

/*
 * One symbolic SM4 block costs seconds, so case 2 proves the three primitives and the other cases call their contracts instead:
 * the operands must be accessible and the result is arbitrary. __COUNTER__ numbers each use of a primitive's name, in file order.
 * Definitions keep a numbered name and calls are mapped to the contract. The assertion below catches a change in the number of uses.
 */
#if defined(__CPROVER__) && SC_CASE != 2
#define PRIMITIVE_CONTRACTS
static void BlockContract(const uint32_t* roundKeys, bool encrypting, const uint8_t* in, uint8_t* out);
static void KeyContract(uint32_t* roundKeys, const uint8_t* key);
static void HashContract(void* gcm);
#define PASTE_(a, b) a##b
#define PASTE(a, b) PASTE_(a, b)
#define ExpandKey PASTE(ExpandKey, __COUNTER__)
#define CryptBlock PASTE(CryptBlock, __COUNTER__)
#define MultiplyHash PASTE(MultiplyHash, __COUNTER__)
#define CryptBlock2 BlockContract   /* EncryptBlock */
#define CryptBlock3 BlockContract   /* FlushPending, ECB */
#define CryptBlock4 BlockContract   /* FlushPending, CBC decryption */
#define MultiplyHash6 HashContract  /* HashBytes */
#define MultiplyHash7 HashContract  /* PadHash */
#define ExpandKey8 KeyContract      /* InitCipher */
#endif

#define getentropy sc_getentropy
#ifdef __CPROVER__
#pragma CPROVER check push
#pragma CPROVER check disable "unsigned-overflow"
#endif
#include SC_SRC
#ifdef __CPROVER__
#pragma CPROVER check pop
#endif
#undef getentropy

#ifdef PRIMITIVE_CONTRACTS
_Static_assert(__COUNTER__ == 9, "uses of the block primitives changed, renumber the contracts");
static void BlockContract(const uint32_t* roundKeys, bool encrypting, const uint8_t* in, uint8_t* out)
{
    (void)encrypting;
    SC_READABLE(roundKeys, SM4_ROUNDS * sizeof(uint32_t));
    SC_READABLE(in, SM4_BLOCK_SIZE);
    SC_WRITABLE(out, SM4_BLOCK_SIZE);
    __CPROVER_havoc_slice(out, SM4_BLOCK_SIZE);
}
static void KeyContract(uint32_t* roundKeys, const uint8_t* key)
{
    SC_READABLE(key, SM4_BLOCK_SIZE);
    SC_WRITABLE(roundKeys, SM4_ROUNDS * sizeof(uint32_t));
    __CPROVER_havoc_slice(roundKeys, SM4_ROUNDS * sizeof(uint32_t));
}
static void HashContract(void* gcm)
{
    SC_WRITABLE(gcm, sizeof(GcmContext));
    __CPROVER_havoc_slice(((GcmContext*)gcm)->hash, SM4_BLOCK_SIZE);
}
#endif

#ifdef NEGATIVE_CONTROL
#define FINAL_SIZE (SM4_BLOCK_SIZE - 1)
#else
#define FINAL_SIZE SM4_BLOCK_SIZE
#endif

static void check_context(const CipherContext* ctx)
{
    VERIFY_ASSERT_MSG(ctx->pendingSize < SM4_BLOCK_SIZE || (ctx->pendingSize == SM4_BLOCK_SIZE && ctx->padding && !ctx->encrypting),
        "a full block is held back only when decrypting with padding");
    VERIFY_ASSERT_MSG(ctx->keystreamUsed < SM4_BLOCK_SIZE, "keystream index in range");
    VERIFY_ASSERT_MSG(ctx->gcm.hashUsed < SM4_BLOCK_SIZE, "hash index in range");
    VERIFY_ASSERT_MSG(ctx->gcm.nonceSize >= 1 && ctx->gcm.nonceSize <= GCM_MAX_NONCE_SIZE, "nonce size in range");
    VERIFY_ASSERT_MSG(ctx->gcm.tagSize <= GCM_TAG_SIZE, "tag size in range");
}

/* Plain PKCS#7 check with branches. */
__attribute__((unused)) static size_t ref_padding(const uint8_t* block)
{
    size_t n = block[SM4_BLOCK_SIZE - 1];
    if (n == 0 || n > SM4_BLOCK_SIZE) {
        return 0;
    }
    for (size_t i = SM4_BLOCK_SIZE - n; i < SM4_BLOCK_SIZE; i++) {
        if (block[i] != n) {
            return 0;
        }
    }
    return n;
}

__attribute__((unused)) static void check_random(int len)
{
    DynMsg msg = {false, "x"};
    uint8_t* buf = xalloc(len == 0 ? 1 : (size_t)len);
    g_entropyNext = buf;
    g_entropyLeft = (size_t)len;
    g_entropyCalls = 0;
    int r = DYN_RAND_bytes(buf, len, &msg);
    VERIFY_ASSERT_MSG(r == 0 || (r == 1 && g_entropyLeft == 0), "success means the whole buffer is random");
    VERIFY_ASSERT_MSG(msg.found == (r == 1) && (r == 1) == (msg.funcName == NULL), "failure names the entropy function");
    VERIFY_ASSERT(g_entropyCalls <= ((size_t)len + 255) / 256);
    g_entropyCalls = 0;
    VERIFY_ASSERT(DYN_RAND_priv_bytes(NULL, len, NULL) == (len == 0) && g_entropyCalls == 0);
    VERIFY_ASSERT(DYN_RAND_bytes(buf, -1, NULL) == 0 && DYN_RAND_bytes(buf, INT_MIN, NULL) == 0 && g_entropyCalls == 0);
    free(buf);
}

#ifdef __CPROVER__

/* Arbitrary contents, constant control fields. */
static void any_context(CipherContext* ctx, CipherMode mode, bool encrypting, bool padding)
{
    __CPROVER_havoc_object(ctx);
    ctx->cipher = &CIPHERS[mode];
    ctx->encrypting = encrypting;
    ctx->padding = padding;
    ctx->hasKey = true;
    ctx->hasIv = true;
    ctx->pendingSize = 0;
    ctx->keystreamUsed = 0;
    ctx->gcm.state = GCM_READY;
    ctx->gcm.nonceSize = GCM_DEFAULT_NONCE_SIZE;
    ctx->gcm.hashUsed = 0;
    ctx->gcm.tagSize = 0;
    ctx->gcm.aadSize = 0;
    ctx->gcm.textSize = 0;
}

int main(void)
{
    static CipherContext ctx;
    int outLen = -7;
#if SC_CASE == 0
    uint8_t* block = xalloc(SM4_BLOCK_SIZE);
    VERIFY_ASSERT_MSG(CheckPadding(block) == ref_padding(block), "padding size");
    free(block);
#elif SC_CASE == 1
    check_random(SC_LEN);
#elif SC_CASE == 2
    uint32_t* keys = xalloc(SM4_ROUNDS * sizeof(uint32_t));
    uint8_t* in = xalloc(SM4_BLOCK_SIZE);
#if SC_LEN == 0
    ExpandKey(keys, in);
#elif SC_LEN == 1
    uint8_t* out = xalloc(SM4_BLOCK_SIZE);
    CryptBlock(keys, nondet_bool(), in, out);
    free(out);
#elif SC_LEN == 2
    CryptBlock(keys, nondet_bool(), in, in);
#else
    GcmContext* gcm = xalloc(sizeof(GcmContext));
    MultiplyHash(gcm);
    IncrementCounter(in, sizeof(uint32_t));
    IncrementCounter(in, SM4_BLOCK_SIZE);
    free(gcm);
#endif
    free(keys);
    free(in);
#elif SC_CASE == 3
    static const size_t FILL[] = {0, 1, 15, 16};
    uint8_t* in = xalloc(SC_LEN);
    for (unsigned c = 0; c < 4; c++) {
        bool encrypting = c & 1;
        bool padding = c >> 1;
        bool hold = padding && !encrypting;
        for (unsigned f = 0; f < 4; f++) {
            size_t total = FILL[f] + SC_LEN;
            if (FILL[f] == 16 && !hold) {
                continue;
            }
            size_t expected = (hold ? total - 1 : total) / SM4_BLOCK_SIZE * SM4_BLOCK_SIZE;
            VERIFY_ASSERT_MSG(expected <= SC_LEN + SM4_BLOCK_SIZE, "output is at most one block longer than the input");
            uint8_t* out = xalloc(expected == 0 ? 1 : expected);
            any_context(&ctx, (f & 1) ? MODE_ECB : MODE_CBC, encrypting, padding);
            ctx.pendingSize = FILL[f];
            VERIFY_ASSERT(UpdateCipher(&ctx, out, &outLen, in, SC_LEN, encrypting) == 1);
            VERIFY_ASSERT_MSG(outLen == (int)expected && ctx.pendingSize == total - expected, "written and kept sizes");
            check_context(&ctx);
            free(out);
        }
    }
    free(in);
#elif SC_CASE == 4
    static const size_t FILL[] = {0, 1, 15, 16};
    bool encrypting = SC_LEN & 1;
    bool padding = (SC_LEN >> 1) & 1;
    for (unsigned f = 0; f < 4; f++) {
        if (FILL[f] == 16 && (encrypting || !padding)) {
            continue;
        }
        uint8_t* out = xalloc(FINAL_SIZE);
        any_context(&ctx, (SC_LEN >> 2) ? MODE_ECB : MODE_CBC, encrypting, padding);
        ctx.pendingSize = FILL[f];
        int r = FinishCipher(&ctx, out, &outLen, encrypting);
        VERIFY_ASSERT(r == 0 || r == 1);
        VERIFY_ASSERT_MSG(outLen >= 0 && outLen <= SM4_BLOCK_SIZE && (r == 1 || outLen == 0), "final size");
        if (encrypting && padding) {
            VERIFY_ASSERT_MSG(r == 1 && outLen == SM4_BLOCK_SIZE, "encryption always adds padding");
        } else if (!padding) {
            VERIFY_ASSERT_MSG(r == (FILL[f] == 0) && outLen == 0, "a partial block fails without padding");
        } else {
            VERIFY_ASSERT_MSG(FILL[f] == 16 || r == 0, "a truncated message fails");
            VERIFY_ASSERT_MSG(r == 0 || outLen < SM4_BLOCK_SIZE, "at least one padding byte removed");
        }
        check_context(&ctx);
        free(out);
    }
#elif SC_CASE == 5
    static const size_t USED[] = {0, 1, 15};
    static const CipherMode MODES[] = {MODE_CTR, MODE_OFB, MODE_CFB};
    uint8_t* in = xalloc(SC_LEN);
    uint8_t* out = xalloc(SC_LEN);
    for (unsigned m = 0; m < 3; m++) {
        for (unsigned u = 0; u < 3; u++) {
            bool encrypting = nondet_bool();
            any_context(&ctx, MODES[m], encrypting, nondet_bool());
            ctx.keystreamUsed = USED[u];
            VERIFY_ASSERT(UpdateCipher(&ctx, out, &outLen, in, SC_LEN, encrypting) == 1 && outLen == SC_LEN);
            VERIFY_ASSERT(ctx.keystreamUsed == (USED[u] + SC_LEN) % SM4_BLOCK_SIZE);
            check_context(&ctx);
        }
    }
    free(in);
    free(out);
#elif SC_CASE == 6
    enum { AAD = 5, TEXT = 17 };
    uint8_t* aad = xalloc(AAD);
    uint8_t* in = xalloc(TEXT);
    uint8_t* out = xalloc(TEXT);
    for (unsigned e = 0; e < 2; e++) {
        any_context(&ctx, MODE_GCM, e, nondet_bool());
        ctx.gcm.nonceSize = SC_LEN;
        ctx.gcm.tagSize = e ? 0 : GCM_TAG_SIZE;
        VERIFY_ASSERT(UpdateCipher(&ctx, NULL, &outLen, aad, AAD, e) == 1 && outLen == AAD);
        check_context(&ctx);
        VERIFY_ASSERT(UpdateCipher(&ctx, out, &outLen, in, TEXT, e) == 1 && outLen == TEXT);
        check_context(&ctx);
        VERIFY_ASSERT_MSG(UpdateCipher(&ctx, NULL, &outLen, aad, AAD, e) == 0 && outLen == 0, "no AAD after text");
        uint64_t before = ctx.gcm.textSize;
        ctx.gcm.textSize = GCM_MAX_TEXT_SIZE - pick(TEXT); /* room for fewer than TEXT bytes */
        VERIFY_ASSERT_MSG(UpdateCipher(&ctx, out, &outLen, in, TEXT, e) == 0, "text limit of SP 800-38D");
        ctx.gcm.textSize = before;
        int r = FinishCipher(&ctx, NULL, &outLen, e);
        VERIFY_ASSERT((r == 1 || (r == 0 && !e)) && outLen == 0);
        VERIFY_ASSERT_MSG(ctx.gcm.state == GCM_NEEDS_NONCE && !IsReady(&ctx, e), "a nonce is used once");
        check_context(&ctx);
    }
    free(aad);
    free(in);
    free(out);
#elif SC_CASE == 7
    /* SC_LEN is a tag size (1-16) and a nonce size. */
    bool encrypting = nondet_bool();
    any_context(&ctx, MODE_GCM, encrypting, true);
    ctx.gcm.state = (GcmState)pick(4);
    int type = nondet_int();
    int arg = nondet_int();
    size_t oldNonce = ctx.gcm.nonceSize;
    uint8_t* tag = xalloc(SC_LEN);
    if (type == CTRL_AEAD_SET_IV_LENGTH) {
        int r = DYN_EVP_CIPHER_CTX_ctrl(&ctx, type, arg, NULL, NULL);
        VERIFY_ASSERT(r == (arg >= 1 && arg <= GCM_MAX_NONCE_SIZE));
        VERIFY_ASSERT_MSG(ctx.gcm.nonceSize == (r ? (size_t)arg : oldNonce), "nonce size");
        VERIFY_ASSERT_MSG(ctx.gcm.nonceSize == oldNonce || ctx.gcm.state == GCM_NEEDS_NONCE, "a new size needs a new nonce");
    } else {
        ctx.gcm.tagSize = pick(GCM_TAG_SIZE + 1);
        bool known = (type == CTRL_AEAD_GET_TAG && encrypting && ctx.gcm.tagSize > 0) || (type == CTRL_AEAD_SET_TAG && !encrypting);
        VERIFY_ASSERT(DYN_EVP_CIPHER_CTX_ctrl(&ctx, type, SC_LEN, NULL, NULL) == 0);
        VERIFY_ASSERT(DYN_EVP_CIPHER_CTX_ctrl(&ctx, type, SC_LEN, tag, NULL) == (known && SC_LEN <= GCM_TAG_SIZE));
        __CPROVER_assume(arg <= 0 || arg > GCM_TAG_SIZE);
        VERIFY_ASSERT_MSG(DYN_EVP_CIPHER_CTX_ctrl(&ctx, type, arg, tag, NULL) == 0, "bad tag size");
    }
    check_context(&ctx);
    free(tag);

    uint8_t* key = xalloc(SM4_BLOCK_SIZE);
    uint8_t* nonce = xalloc(SC_LEN);
    uint8_t* iv = xalloc(SM4_BLOCK_SIZE);
    uint8_t* shortIv = xalloc(1);
    VERIFY_ASSERT(DYN_EVP_EncryptInit_ex(&ctx, &CIPHERS[MODE_GCM], NULL, NULL, NULL, NULL) == 1 && !IsReady(&ctx, true));
    VERIFY_ASSERT(DYN_EVP_CIPHER_CTX_ctrl(&ctx, CTRL_AEAD_SET_IV_LENGTH, SC_LEN, NULL, NULL) == 1);
    VERIFY_ASSERT(DYN_EVP_EncryptInit_ex(&ctx, NULL, NULL, key, nonce, NULL) == 1 && IsReady(&ctx, true));
    check_context(&ctx);
    VERIFY_ASSERT(DYN_EVP_DecryptInit_ex(&ctx, &CIPHERS[MODE_CBC], NULL, key, NULL, NULL) == 1 && !IsReady(&ctx, false));
    VERIFY_ASSERT(DYN_EVP_DecryptInit_ex(&ctx, NULL, NULL, NULL, iv, NULL) == 1 && IsReady(&ctx, false) && !IsReady(&ctx, true));
    check_context(&ctx);
    VERIFY_ASSERT_MSG(DYN_EVP_DecryptInit_ex(&ctx, &CIPHERS[MODE_ECB], NULL, key, shortIv, NULL) == 1, "ECB does not read the IV");
    check_context(&ctx);
    VERIFY_ASSERT(DYN_EVP_CIPHER_CTX_ctrl(&ctx, CTRL_AEAD_SET_IV_LENGTH, 12, NULL, NULL) == 0);
    VERIFY_ASSERT(InitCipher(NULL, &CIPHERS[0], key, iv, true) == 0);
    memset(&ctx, 0, sizeof(ctx));
    VERIFY_ASSERT(InitCipher(&ctx, NULL, key, iv, true) == 0);
    free(key);
    free(nonce);
    free(iv);
    free(shortIv);
#else
    uint8_t byte = 0;
    CipherMode mode = (CipherMode)SC_LEN;
    for (unsigned e = 0; e < 2; e++) {
        any_context(&ctx, mode, e, nondet_bool());
        VERIFY_ASSERT(UpdateCipher(&ctx, &byte, NULL, &byte, 1, e) == 0 && FinishCipher(&ctx, &byte, NULL, e) == 0);
        VERIFY_ASSERT(UpdateCipher(NULL, &byte, &outLen, &byte, 1, e) == 0 && outLen == 0);
        VERIFY_ASSERT(UpdateCipher(&ctx, NULL, &outLen, NULL, 0, e) == 1 && outLen == 0);
        VERIFY_ASSERT(UpdateCipher(&ctx, &byte, &outLen, NULL, 1, e) == 0);
        VERIFY_ASSERT(mode == MODE_GCM || UpdateCipher(&ctx, NULL, &outLen, &byte, 1, e) == 0);
        static const int64_t LIMITS[] = {INT64_MIN, -1, INT32_MAX - SM4_BLOCK_SIZE + 1, INT64_MAX};
        for (unsigned i = 0; i < 4; i++) {
            outLen = -7;
            VERIFY_ASSERT_MSG(UpdateCipher(&ctx, &byte, &outLen, &byte, LIMITS[i], e) == 0 && outLen == 0, "input size limit");
        }
        for (unsigned broken = mode == MODE_ECB; broken < 4; broken++) {
            any_context(&ctx, mode, e, nondet_bool());
            if (broken == 0) {
                ctx.hasIv = false;
                ctx.gcm.state = GCM_NEEDS_NONCE;
            } else if (broken == 1) {
                ctx.hasKey = false;
            } else if (broken == 2) {
                ctx.encrypting = !e;
            } else {
                ctx.cipher = NULL;
            }
            outLen = -7;
            VERIFY_ASSERT_MSG(UpdateCipher(&ctx, &byte, &outLen, &byte, 1, e) == 0 && outLen == 0, "context not ready");
            outLen = -7;
            VERIFY_ASSERT_MSG(FinishCipher(&ctx, &byte, &outLen, e) == 0 && outLen == 0, "context not ready");
        }
    }
#if SC_LEN >= 2
    /* Any rejected size. The size check comes before the mode is looked at, and in ECB and CBC this query takes too long. */
    int64_t len = nondet_i64();
    __CPROVER_assume(len < 0 || len > INT32_MAX - SM4_BLOCK_SIZE);
    any_context(&ctx, mode, true, true);
    outLen = -7;
    VERIFY_ASSERT_MSG(UpdateCipher(&ctx, &byte, &outLen, &byte, len, true) == 0 && outLen == 0, "input size limit");
#endif
#endif
    return 0;
}
#else

static uint8_t* bytes(size_t len)
{
    uint8_t* p = xalloc(len == 0 ? 1 : len);
    for (size_t i = 0; i < len; i++) {
        p[i] = (uint8_t)pick(256);
    }
    return p;
}

static uint8_t* unhex(const char* hex)
{
    size_t len = strlen(hex) / 2;
    uint8_t* p = xalloc(len);
    for (size_t i = 0; i < len; i++) {
        unsigned v = 0;
        VERIFY_ASSERT(sscanf(hex + 2 * i, "%2x", &v) == 1);
        p[i] = (uint8_t)v;
    }
    return p;
}

static CipherContext* start(CipherMode mode, bool encrypting, bool padding, const uint8_t* key, const uint8_t* iv, int ivLen)
{
    CipherContext* ctx = DYN_EVP_CIPHER_CTX_new(NULL);
    VERIFY_ASSERT(ctx != NULL && DYN_EVP_CIPHER_CTX_set_padding(ctx, padding, NULL) == 1);
    VERIFY_ASSERT(InitCipher(ctx, &CIPHERS[mode], NULL, NULL, encrypting) == 1);
    if (mode == MODE_GCM) {
        VERIFY_ASSERT(DYN_EVP_CIPHER_CTX_ctrl(ctx, CTRL_AEAD_SET_IV_LENGTH, ivLen, NULL, NULL) == 1);
    }
    VERIFY_ASSERT(InitCipher(ctx, NULL, key, iv, encrypting) == 1);
    return ctx;
}

/* Feeds `len` bytes in random pieces. Each piece is copied to and from exact-size buffers. Returns the bytes written to `out`. */
static size_t feed(CipherContext* ctx, uint8_t* out, const uint8_t* in, size_t len, bool encrypting)
{
    size_t total = 0;
    while (len > 0) {
        size_t n = 1 + pick((unsigned)(len < 40 ? len : 40));
        bool block = ctx->cipher->mode == MODE_ECB || ctx->cipher->mode == MODE_CBC;
        bool hold = ctx->padding && !encrypting;
        size_t cap = block ? (ctx->pendingSize + n - hold) / SM4_BLOCK_SIZE * SM4_BLOCK_SIZE : n;
        uint8_t* src = xalloc(n);
        uint8_t* dst = xalloc(cap == 0 ? 1 : cap);
        int outLen = -1;
        memcpy(src, in, n);
        VERIFY_ASSERT(UpdateCipher(ctx, dst, &outLen, src, (int64_t)n, encrypting) == 1 && outLen == (int)cap);
        check_context(ctx);
        memcpy(out + total, dst, cap);
        total += cap;
        in += n;
        len -= n;
        free(src);
        free(dst);
    }
    return total;
}

static int finish(CipherContext* ctx, uint8_t* out, bool encrypting)
{
    uint8_t* last = xalloc(FINAL_SIZE);
    int outLen = -1;
    int r = FinishCipher(ctx, last, &outLen, encrypting);
    VERIFY_ASSERT(outLen >= 0 && outLen <= SM4_BLOCK_SIZE && (r == 1 || outLen == 0));
    check_context(ctx);
    memcpy(out, last, (size_t)outLen);
    free(last);
    return r == 1 ? outLen : -1;
}

static void check_modes(CipherMode mode, bool padding, size_t len)
{
    uint8_t* key = bytes(SM4_BLOCK_SIZE);
    uint8_t* iv = bytes(SM4_BLOCK_SIZE);
    uint8_t* plain = bytes(len);
    uint8_t* sealed = xalloc(len + SM4_BLOCK_SIZE);
    uint8_t* opened = xalloc(len + SM4_BLOCK_SIZE);
    bool block = mode == MODE_ECB || mode == MODE_CBC;
    CipherContext* ctx = start(mode, true, padding, key, iv, 0);
    size_t n = feed(ctx, sealed, plain, len, true);
    int last = finish(ctx, sealed + n, true);
    DYN_EVP_CIPHER_CTX_free(ctx, NULL);
    if (block && !padding && len % SM4_BLOCK_SIZE != 0) {
        VERIFY_ASSERT(last == -1);
    } else {
        VERIFY_ASSERT(last >= 0);
        n += (size_t)last;
        VERIFY_ASSERT(n == (block && padding ? (len / SM4_BLOCK_SIZE + 1) * SM4_BLOCK_SIZE : len));
        ctx = start(mode, false, padding, key, iv, 0);
        size_t m = feed(ctx, opened, sealed, n, false);
        last = finish(ctx, opened + m, false);
        VERIFY_ASSERT_MSG(last >= 0 && m + (size_t)last == len && memcmp(opened, plain, len) == 0, "round trip");
        DYN_EVP_CIPHER_CTX_free(ctx, NULL);
        if (n > 0) { /* any corruption is memory-safe */
            sealed[pick((unsigned)n)] ^= (uint8_t)(1 + pick(255));
            ctx = start(mode, false, padding, key, iv, 0);
            m = feed(ctx, opened, sealed, n - pick(2), false);
            (void)finish(ctx, opened + m, false);
            DYN_EVP_CIPHER_CTX_free(ctx, NULL);
        }
    }
    free(key);
    free(iv);
    free(plain);
    free(sealed);
    free(opened);
}

static void check_gcm(int nonceLen, size_t aadLen, size_t len, int tagLen)
{
    uint8_t* key = bytes(SM4_BLOCK_SIZE);
    uint8_t* nonce = bytes((size_t)nonceLen);
    uint8_t* aad = bytes(aadLen);
    uint8_t* plain = bytes(len);
    uint8_t* sealed = xalloc(len + 1);
    uint8_t* opened = xalloc(len + 1);
    uint8_t* tag = xalloc((size_t)tagLen);
    int outLen;
    CipherContext* ctx = start(MODE_GCM, true, true, key, nonce, nonceLen);
    VERIFY_ASSERT(UpdateCipher(ctx, NULL, &outLen, aad, (int64_t)aadLen, true) == 1);
    feed(ctx, sealed, plain, len, true);
    VERIFY_ASSERT(FinishCipher(ctx, NULL, &outLen, true) == 1);
    VERIFY_ASSERT(DYN_EVP_CIPHER_CTX_ctrl(ctx, CTRL_AEAD_GET_TAG, tagLen, tag, NULL) == 1);
    VERIFY_ASSERT_MSG(FinishCipher(ctx, NULL, &outLen, true) == 0, "nonce reuse");
    DYN_EVP_CIPHER_CTX_free(ctx, NULL);
    for (unsigned forged = 0; forged < 2; forged++) {
        tag[pick((unsigned)tagLen)] ^= (uint8_t)(forged << pick(8));
        ctx = start(MODE_GCM, false, true, key, nonce, nonceLen);
        VERIFY_ASSERT_MSG(FinishCipher(ctx, NULL, &outLen, false) == 0, "no tag, no success");
        VERIFY_ASSERT(UpdateCipher(ctx, NULL, &outLen, aad, (int64_t)aadLen, false) == 1);
        feed(ctx, opened, sealed, len, false);
        VERIFY_ASSERT(DYN_EVP_CIPHER_CTX_ctrl(ctx, CTRL_AEAD_SET_TAG, tagLen, tag, NULL) == 1);
        VERIFY_ASSERT_MSG(FinishCipher(ctx, NULL, &outLen, false) == (int)(1 - forged), "tag check");
        VERIFY_ASSERT(memcmp(opened, plain, len) == 0);
        DYN_EVP_CIPHER_CTX_free(ctx, NULL);
    }
    free(key);
    free(nonce);
    free(aad);
    free(plain);
    free(sealed);
    free(opened);
    free(tag);
}

/* GB/T 32907-2016 example 1 and the SM4-GCM example of RFC 8998, appendix A.1. */
static void check_vectors(void)
{
    uint8_t* key = unhex("0123456789abcdeffedcba9876543210");
    uint8_t* expected = unhex("681edf34d206965e86b3e94f536e4246");
    uint8_t* out = xalloc(80);
    int outLen;
    CipherContext* ctx = start(MODE_ECB, true, false, key, NULL, 0);
    VERIFY_ASSERT(UpdateCipher(ctx, out, &outLen, key, 16, true) == 1 && outLen == 16);
    VERIFY_ASSERT_MSG(memcmp(out, expected, 16) == 0, "GB/T 32907 vector");
    DYN_EVP_CIPHER_CTX_free(ctx, NULL);
    free(expected);

    uint8_t* nonce = unhex("00001234567800000000abcd");
    uint8_t* aad = unhex("feedfacedeadbeeffeedfacedeadbeefabaddad2");
    uint8_t* plain = unhex("aaaaaaaaaaaaaaaabbbbbbbbbbbbbbbbccccccccccccccccdddddddddddddddd"
                           "eeeeeeeeeeeeeeeeffffffffffffffffeeeeeeeeeeeeeeeeaaaaaaaaaaaaaaaa");
    expected = unhex("17f399f08c67d5ee19d0dc9969c4bb7d5fd46fd3756489069157b282bb200735"
                     "d82710ca5c22f0ccfa7cbf93d496ac15a56834cbcf98c397b4024a2691233b8d");
    uint8_t* tag = unhex("83de3541e4c2b58177e065a9bf7b62ec");
    ctx = start(MODE_GCM, true, true, key, nonce, 12);
    VERIFY_ASSERT(UpdateCipher(ctx, NULL, &outLen, aad, 20, true) == 1);
    VERIFY_ASSERT(UpdateCipher(ctx, out, &outLen, plain, 64, true) == 1 && FinishCipher(ctx, NULL, &outLen, true) == 1);
    VERIFY_ASSERT(DYN_EVP_CIPHER_CTX_ctrl(ctx, CTRL_AEAD_GET_TAG, 16, out + 64, NULL) == 1);
    VERIFY_ASSERT_MSG(memcmp(out, expected, 64) == 0 && memcmp(out + 64, tag, 16) == 0, "RFC 8998 vector");
    DYN_EVP_CIPHER_CTX_free(ctx, NULL);
    free(key);
    free(expected);
    free(out);
    free(nonce);
    free(aad);
    free(plain);
    free(tag);
}

int main(void)
{
    unsigned long runs = 0;
    check_vectors();
    for (unsigned n = 0; n < 256; n++) {
        for (unsigned bad = 0; bad < 17; bad++) { /* bad == 16: valid padding whenever n is 1-16 */
            uint8_t block[SM4_BLOCK_SIZE];
            memset(block, (int)n, sizeof(block));
            block[bad % 16] ^= bad < 15;
            VERIFY_ASSERT(CheckPadding(block) == ref_padding(block));
        }
    }
    static const int SIZES[] = {0, 1, 255, 256, 257, 512, 513, 1000};
    for (unsigned i = 0; i < 8; i++) {
        for (g_failMask = 0; g_failMask < 32; g_failMask++) {
            g_failPoint = 0;
            check_random(SIZES[i]);
        }
    }
    g_failMask = 0;
    for (unsigned rep = 0; rep < 6; rep++) {
        for (size_t len = 0; len <= 66; len++) {
            for (unsigned mode = MODE_ECB; mode <= MODE_CFB; mode++) {
                check_modes((CipherMode)mode, true, len);
                check_modes((CipherMode)mode, false, len);
                runs += 2;
            }
        }
    }
    for (int nonceLen = 1; nonceLen <= GCM_MAX_NONCE_SIZE; nonceLen++) {
        for (unsigned rep = 0; rep < 4; rep++) {
            check_gcm(nonceLen, pick(40), pick(70), 1 + (int)pick(16));
            runs++;
        }
    }
    printf("%lu cipher round trips, 2 reference vectors\n", runs);
    return 0;
}
#endif
