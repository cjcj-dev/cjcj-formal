/*
 * Direct-source harness: src/stdx/compress/zlib/native/zlib.c
 *
 *   1. Create sets every field that Init and Step rely on; allocation failure returns NULL.
 *   2. EncodeStep/DecodeStep hand the codec exactly the caller's windows, so it never leaves them, and report
 *      avail_in/avail_out unchanged, including NULL input with availIn == 0.
 *   3. create/init/step/fini/free is leak-free and never double-frees, also when Init fails.
 *   4. A NULL stream returns Z_STREAM_ERROR without writing the out parameters.
 *
 * Model limits: deflate/inflate are modelled by their documented window contract (consume <= avail_in, produce
 * <= avail_out). With EXT_FFI_REAL_ZLIB the native build round-trips through the system zlib instead.
 *
 * NEGATIVE_CONTROL: a 64-bit length that went negative is narrowed to uint32: 0xFFFFFFFF output window.
 * FIND_UNINIT_STATE: Create leaves z_stream.state unset; Init rejecting its parameters, then Fini, reads it.
 */
#include "ext_ffi_common.h"
#include EXT_FFI_SRC

#ifndef EXT_FFI_REAL_ZLIB
struct internal_state {
    z_streamp strm;
};

static voidpf modelAlloc(voidpf o, uInt n, uInt s) { (void)o; return malloc((size_t)n * s); }
static void modelFree(voidpf o, voidpf p) { (void)o; free(p); }

static int modelInit(z_streamp s, bool paramsOk)
{
    if (s == NULL) {
        return Z_STREAM_ERROR;
    }
    s->msg = NULL;
    if (s->zalloc == NULL) {
        s->zalloc = modelAlloc;
        s->opaque = NULL;
    }
    if (s->zfree == NULL) {
        s->zfree = modelFree;
    }
    if (!paramsOk) {
        return Z_STREAM_ERROR; /* like zlib: state is not written on this path */
    }
    struct internal_state* st = s->zalloc(s->opaque, 1, sizeof(struct internal_state));
    if (st == NULL) {
        return Z_MEM_ERROR;
    }
    st->strm = s;
    s->state = st;
    return Z_OK;
}
/* deflateStateCheck / inflateStateCheck */
static bool stateBad(z_streamp s)
{
    return s == NULL || s->zalloc == NULL || s->zfree == NULL || s->state == NULL || s->state->strm != s;
}
static int modelEnd(z_streamp s)
{
    if (stateBad(s)) {
        return Z_STREAM_ERROR;
    }
    s->zfree(s->opaque, s->state);
    s->state = NULL;
    return Z_OK;
}
/* Consumes and produces any amount the windows allow, touching every byte it claims. */
static int modelCode(z_streamp s)
{
    if (stateBad(s) || s->next_out == NULL || (s->avail_in != 0 && s->next_in == NULL)) {
        return Z_STREAM_ERROR;
    }
    unsigned char acc = 0;
    while (s->avail_in != 0 && pick(8) != 0) {
        acc ^= *s->next_in++;
        s->avail_in--;
        s->total_in++;
    }
    while (s->avail_out != 0 && pick(8) != 0) {
        *s->next_out++ = acc;
        s->avail_out--;
        s->total_out++;
    }
    return pick(2) == 0 ? Z_OK : Z_BUF_ERROR;
}
int deflateInit2_(z_streamp s, int level, int method, int w, int mem, int strategy, const char* v, int size)
{
    (void)v;
    bool ok = level >= -1 && level <= 9 && method == Z_DEFLATED && w >= -15 && w <= 31 && mem >= 1 && mem <= 9 &&
        strategy >= 0 && strategy <= 4 && size == (int)sizeof(z_stream);
    return modelInit(s, ok);
}
int inflateInit2_(z_streamp s, int w, const char* v, int size)
{
    (void)v;
    return modelInit(s, w >= -15 && w <= 47 && size == (int)sizeof(z_stream));
}
int deflate(z_streamp s, int f) { (void)f; return modelCode(s); }
int inflate(z_streamp s, int f) { (void)f; return modelCode(s); }
int deflateEnd(z_streamp s) { return modelEnd(s); }
int inflateEnd(z_streamp s) { return modelEnd(s); }

static void oneStep(z_stream* z, bool enc, size_t n, size_t m)
{
    bool noInput = pick(4) == 0;
    unsigned char* in = noInput ? NULL : xbuf(n);
    unsigned char* out = xbuf(m);
    uInt availIn = noInput ? 0 : (uInt)n;
    uInt leftIn = 77;
    uInt leftOut = 77;
    uLong in0 = z->total_in;
    uLong out0 = z->total_out;
    int rc = enc ? CJ_ZlibStreamEncodeStep(z, in, availIn, out, (uInt)m, Z_NO_FLUSH, &leftIn, &leftOut)
                 : CJ_ZlibStreamDecodeStep(z, in, availIn, out, (uInt)m, Z_NO_FLUSH, &leftIn, &leftOut);
    VERIFY_ASSERT_MSG(rc == Z_OK || rc == Z_BUF_ERROR, "codec result is passed through");
    VERIFY_ASSERT_MSG(leftIn <= availIn && z->total_in - in0 == availIn - leftIn, "input accounting is exact");
    VERIFY_ASSERT_MSG(leftOut <= m && z->total_out - out0 == m - leftOut, "output accounting is exact");
    VERIFY_ASSERT_MSG(noInput || z->next_in == in + (n - leftIn), "codec saw the caller's input window");
    VERIFY_ASSERT_MSG(z->next_out == out + (m - leftOut), "codec saw the caller's output window");
    free(in);
    free(out);
}

static void scenario(size_t n, size_t m, unsigned steps)
{
    z_stream* z = CJ_CreateZlibStream();
    if (z == NULL) {
        return;
    }
    VERIFY_ASSERT_MSG(z->zalloc == NULL && z->zfree == NULL && z->opaque == NULL, "default allocators");
    VERIFY_ASSERT_MSG(z->next_in == NULL && z->avail_in == 0 && z->total_in == 0, "empty input window");
    VERIFY_ASSERT_MSG(z->next_out == NULL && z->avail_out == 0 && z->total_out == 0, "empty output window");
    bool enc = pick(2) == 0;
    int level = (int)pick(12) - 1; /* 10 is invalid */
    int rc = enc ? CJ_ZlibStreamEncodeInit(level, 15, 8, 0, z) : CJ_ZlibStreamDecodeInit(z, 15);
    if (rc != Z_OK) {
        CJ_FreeZlibStream(z); /* as deflate.cj and inflate.cj do: no Fini after a failed Init */
        return;
    }
    for (unsigned i = 0; i < steps; i++) {
        oneStep(z, enc, n, m);
    }
    /* the split SetInput/SetOutput API reaches the same windows */
    unsigned char* in = xbuf(n);
    unsigned char* out = xbuf(m);
    CJ_SetInput(in, (uInt)n, z);
    CJ_SetOutput(out, (uInt)m, z);
    rc = enc ? CJ_ZlibStreamEncode(z, Z_FINISH) : CJ_ZlibStreamDecode(z, Z_FINISH);
    VERIFY_ASSERT(rc == Z_OK || rc == Z_BUF_ERROR);
    VERIFY_ASSERT(z->avail_in <= n && z->avail_out <= m);
    free(in);
    free(out);
    VERIFY_ASSERT((enc ? CJ_ZlibStreamEncodeFini(z) : CJ_ZlibStreamDecodeFini(z)) == Z_OK);
    VERIFY_ASSERT_MSG((enc ? CJ_ZlibStreamEncodeFini(z) : CJ_ZlibStreamDecodeFini(z)) == Z_STREAM_ERROR,
        "second Fini is rejected, not a double free");
    CJ_FreeZlibStream(z);
}
#else
static void roundTrip(size_t n, int level, size_t chunk)
{
    unsigned char* src = xbuf(n);
    size_t cap = n + n / 8 + 256;
    unsigned char* packed = malloc(cap);
    unsigned char* back = malloc(n + 1);
    VERIFY_ASSERT(packed != NULL && back != NULL);
    size_t used = 0;
    for (int pass = 0; pass < 2; pass++) {
        z_stream* z = CJ_CreateZlibStream();
        VERIFY_ASSERT(z != NULL);
        VERIFY_ASSERT((pass == 0 ? CJ_ZlibStreamEncodeInit(level, 15, 8, 0, z) : CJ_ZlibStreamDecodeInit(z, 15)) == Z_OK);
        const unsigned char* in = pass == 0 ? src : packed;
        size_t inLeft = pass == 0 ? n : used;
        size_t outPos = 0;
        size_t outCap = pass == 0 ? cap : n + 1;
        int rc = Z_OK;
        while (rc != Z_STREAM_END) {
            uInt a = (uInt)(inLeft < chunk ? inLeft : chunk);
            uInt o = (uInt)(outCap - outPos < chunk ? outCap - outPos : chunk);
            uInt la = 0;
            uInt lo = 0;
            int flush = a == inLeft ? Z_FINISH : Z_NO_FLUSH;
            rc = pass == 0 ? CJ_ZlibStreamEncodeStep(z, in, a, (pass == 0 ? packed : back) + outPos, o, flush, &la, &lo)
                           : CJ_ZlibStreamDecodeStep(z, in, a, back + outPos, o, Z_NO_FLUSH, &la, &lo);
            VERIFY_ASSERT(rc == Z_OK || rc == Z_STREAM_END || rc == Z_BUF_ERROR);
            VERIFY_ASSERT(rc == Z_STREAM_END || la < a || lo < o); /* progress until the end */
            in += a - la;
            inLeft -= a - la;
            outPos += o - lo;
        }
        VERIFY_ASSERT((pass == 0 ? CJ_ZlibStreamEncodeFini(z) : CJ_ZlibStreamDecodeFini(z)) == Z_OK);
        CJ_FreeZlibStream(z);
        if (pass == 0) {
            used = outPos;
        } else {
            VERIFY_ASSERT_MSG(outPos == n && memcmp(src, back, n) == 0, "round trip restores the input");
        }
    }
    free(src);
    free(packed);
    free(back);
}
#endif

static void nullStream(void)
{
    uInt a = 5;
    uInt b = 6;
    unsigned char c = 0;
    VERIFY_ASSERT(CJ_ZlibStreamEncodeStep(NULL, &c, 1, &c, 1, 0, &a, &b) == Z_STREAM_ERROR);
    VERIFY_ASSERT(CJ_ZlibStreamDecodeStep(NULL, &c, 1, &c, 1, 0, &a, &b) == Z_STREAM_ERROR);
    VERIFY_ASSERT(CJ_ZlibStreamEncodeFini(NULL) == Z_STREAM_ERROR && CJ_ZlibStreamDecodeFini(NULL) == Z_STREAM_ERROR);
    VERIFY_ASSERT_MSG(a == 5 && b == 6, "NULL stream leaves the out parameters alone");
    CJ_FreeZlibStream(NULL);
}

int main(void)
{
#if defined(NEGATIVE_CONTROL)
    z_stream* z = CJ_CreateZlibStream();
    if (z != NULL && CJ_ZlibStreamDecodeInit(z, 15) == Z_OK) {
        unsigned char* in = xbuf(4);
        unsigned char* out = xbuf(4);
        int64_t remaining = 4 - 5; /* caller overshot its capacity by one */
        uInt li = 0;
        uInt lo = 0;
        /* 4294967295 bytes of "space" behind a 4-byte buffer */
        for (int i = 0; i < 2; i++) {
            (void)CJ_ZlibStreamDecodeStep(z, in, 4, out + 4, (uInt)remaining, Z_NO_FLUSH, &li, &lo);
        }
    }
#elif defined(FIND_UNINIT_STATE)
    z_stream* z = CJ_CreateZlibStream();
    if (z != NULL) {
        VERIFY_ASSERT(CJ_ZlibStreamEncodeInit(10, 15, 8, 0, z) == Z_STREAM_ERROR);
        (void)CJ_ZlibStreamEncodeFini(z);
        CJ_FreeZlibStream(z);
    }
#elif defined(__CPROVER__)
    scenario(EXT_LEN, EXT_LEN, 1);
    nullStream();
#elif defined(EXT_FFI_REAL_ZLIB)
    static const size_t sizes[] = {1, 2, 255, 4096, 65535, 65536, 300000};
    nullStream();
    for (size_t i = 0; i < sizeof(sizes) / sizeof(sizes[0]); i++) {
        for (int level = 0; level <= 9; level += 3) {
            roundTrip(sizes[i], level, 1 + pick(5000));
        }
    }
    for (int i = 0; i < 500; i++) {
        roundTrip(1 + pick(3000), (int)pick(10), 1 + pick(64));
    }
    puts("zlib (system library): 528 round trips ok");
#else
    static const size_t edge[] = {1, 2, 255, 256, 65536};
    nullStream();
    for (int r = 0; r < 100; r++) {
        for (size_t i = 0; i < 25; i++) {
            scenario(edge[i / 5], edge[i % 5], 2);
        }
    }
    for (int i = 0; i < 200000; i++) {
        scenario(1 + pick(24), 1 + pick(24), pick(4));
    }
    puts("zlib: 200000 fuzz + 2500 boundary runs ok");
#endif
    return 0;
}
