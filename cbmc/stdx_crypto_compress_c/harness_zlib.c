/*
 * Direct-source harness for src/stdx/compress/zlib/native/zlib.c.
 *
 * zlib is modelled after its documentation: a failed init leaves no state behind, deflate and inflate refuse a missing buffer, touch only
 * [next, next + avail) and move both cursors, and End releases the state once. The scenarios follow deflate.cj and inflate.cj.
 *
 * TK_CASE 0 compressor life cycle   1 decompressor life cycle (TK_LEN bytes in and out)   2 NULL, uninitialised, huge length, repeated End
 */
#include "cc_common.h"
#include "zlib.h"
#define calloc tk_calloc
#ifdef NEGATIVE_CONTROL
#define free(p) ((void)(p)) /* production code with the stream release removed */
#else
#define free tk_free
#endif
#include TK_SRC
#undef calloc
#undef free

struct internal_state { bool encoder; bool busy; };
#define BLOCK 8
static int g_args[4]; /* level, windowBits, memLevel, strategy as zlib received them */
static int g_flush;

static int new_state(z_streamp s, bool encoder, const char* version, int size)
{
    VERIFY_ASSERT_MSG(version[0] == '1' && size == (int)sizeof(z_stream), "the init macro passes the ABI check");
    if (s == NULL) {
        return Z_STREAM_ERROR;
    }
    VERIFY_ASSERT_MSG(s->state == NULL && s->zalloc == NULL && s->zfree == NULL && s->opaque == NULL && s->avail_in == 0 && s->next_in == NULL,
        "init sees a cleared stream");
    s->state = obj_new(L_STATE, sizeof(struct internal_state));
    if (s->state == NULL) {
        return Z_MEM_ERROR;
    }
    s->state->encoder = encoder;
    s->state->busy = false;
    return Z_OK;
}
int deflateInit2_(z_streamp s, int level, int method, int windowBits, int memLevel, int strategy, const char* version, int size)
{
    VERIFY_ASSERT(method == Z_DEFLATED);
    g_args[0] = level;
    g_args[1] = windowBits;
    g_args[2] = memLevel;
    g_args[3] = strategy;
    return new_state(s, true, version, size);
}
int inflateInit2_(z_streamp s, int windowBits, const char* version, int size)
{
    g_args[1] = windowBits;
    return new_state(s, false, version, size);
}
static int code(z_streamp s, int flush, bool encoder)
{
    if (s == NULL || s->state == NULL || s->state->encoder != encoder || s->next_out == NULL || (s->avail_in != 0 && s->next_in == NULL)) {
        return Z_STREAM_ERROR;
    }
    g_flush = flush;
    if (s->avail_in != 0) {
        TK_READABLE(s->next_in, s->avail_in);
    }
    if (s->avail_out != 0) {
        TK_WRITABLE(s->next_out, s->avail_out);
    }
    if (tk_fail()) {
        return encoder ? Z_BUF_ERROR : Z_DATA_ERROR;
    }
    uInt in = pick(s->avail_in + 1);
    uInt out = pick(s->avail_out + 1);
    if (in != 0) {
        s->next_in += in;
    }
    s->avail_in -= in;
    s->next_out += out;
    s->avail_out -= out;
    s->state->busy = true;
    return in == 0 && out == 0 ? Z_BUF_ERROR : (pick(2) != 0 ? Z_OK : Z_STREAM_END);
}
int deflate(z_streamp s, int flush) { return code(s, flush, true); }
int inflate(z_streamp s, int flush) { return code(s, flush, false); }
static int end(z_streamp s, bool encoder)
{
    if (s == NULL || s->state == NULL || s->state->encoder != encoder) {
        return Z_STREAM_ERROR;
    }
    bool busy = s->state->busy;
    obj_free(L_STATE, s->state);
    s->state = NULL;
    return encoder && busy ? Z_DATA_ERROR : Z_OK; /* deflateEnd reports discarded output, but has released the state */
}
int deflateEnd(z_streamp s) { return end(s, true); }
int inflateEnd(z_streamp s) { return end(s, false); }

static z_stream* open_stream(bool encoder)
{
    z_stream* s = CJ_CreateZlibStream();
    if (s == NULL) {
        VERIFY_ASSERT_MSG(g_failed, "without a failure a stream is created");
        return NULL;
    }
    VERIFY_ASSERT_MSG(s->next_in == NULL && s->next_out == NULL && s->avail_in == 0 && s->avail_out == 0 && s->total_in == 0 && s->total_out == 0 &&
        s->state == NULL && s->msg == NULL, "a new stream is cleared");
    int level = (int)any32(), bits = (int)any32(), mem = (int)any32(), strategy = (int)any32();
    int rc = encoder ? CJ_ZlibStreamEncodeInit(level, bits, mem, strategy, s) : CJ_ZlibStreamDecodeInit(s, bits);
    VERIFY_ASSERT_MSG(g_args[1] == bits && (!encoder || (g_args[0] == level && g_args[2] == mem && g_args[3] == strategy)), "init arguments arrive in order");
    if (rc != Z_OK) { /* what deflate.cj and inflate.cj do: free, without End */
        VERIFY_ASSERT_MSG(g_failed, "without a failure init succeeds");
        CJ_FreeZlibStream(s);
        return NULL;
    }
    return s;
}

static int step(bool encoder, z_stream* s, Bytef* in, uInt n, Bytef* out, uInt m, int flush, uInt* leftIn, uInt* leftOut)
{
    return encoder ? CJ_ZlibStreamEncodeStep(s, in, n, out, m, flush, leftIn, leftOut) : CJ_ZlibStreamDecodeStep(s, in, n, out, m, flush, leftIn, leftOut);
}

static void run_life(bool encoder, unsigned n)
{
    TK_START();
    z_stream* s = open_stream(encoder);
    if (s != NULL) {
        Bytef* in = xalloc(BLOCK);
        Bytef* out = xalloc(BLOCK);
        tk_fill(in, BLOCK);
        const Bytef* first = in + (BLOCK - n); /* the ranges end where the blocks end */
        Bytef* room = out + (BLOCK - n);
        uInt availIn = n, availOut = n;
        for (int i = 0; i < 2; i++) {
            uInt leftIn = 99, leftOut = 99;
            int flush = (int)pick(5);
            int rc = step(encoder, s, (Bytef*)first, availIn, room, availOut, flush, &leftIn, &leftOut);
            VERIFY_ASSERT_MSG(g_flush == flush && leftIn <= availIn && leftOut <= availOut, "the remainders are reported and never grow");
            VERIFY_ASSERT_MSG(s->avail_in == leftIn && s->avail_out == leftOut && s->next_in == first + (availIn - leftIn) &&
                s->next_out == room + (availOut - leftOut), "consumed plus remaining is the input");
            VERIFY_ASSERT(rc == Z_OK || rc == Z_STREAM_END || rc == Z_BUF_ERROR || rc == Z_DATA_ERROR);
            first += availIn - leftIn;
            room += availOut - leftOut;
            availIn = leftIn;
            availOut = leftOut;
        }
        uInt a = 1, b = 1;
        VERIFY_ASSERT_MSG(step(encoder, s, NULL, 0, room, availOut, Z_FINISH, &a, &b) != Z_STREAM_ERROR && a == 0, "a flush without input is valid");
#ifdef FIND_STALE_BUFFERS
        free(in);
        free(out);
        in = out = NULL;
        s->avail_out = 1;
        (void)(encoder ? CJ_ZlibStreamEncode(s, Z_FINISH) : CJ_ZlibStreamDecode(s, Z_FINISH));
#endif
        free(in);
        free(out);
        int rc = encoder ? CJ_ZlibStreamEncodeFini(s) : CJ_ZlibStreamDecodeFini(s);
        VERIFY_ASSERT_MSG((rc == Z_OK || rc == Z_DATA_ERROR) && s->state == NULL, "End releases the state even when it reports an error");
        CJ_FreeZlibStream(s);
    }
    expect_clean();
}

static void run_misuse(void)
{
    TK_START();
    uInt a = 7, b = 7;
    Bytef byte = 0;
    bool encoder = pick(2) != 0;
    VERIFY_ASSERT_MSG(step(encoder, NULL, &byte, 1, &byte, 1, 0, &a, &b) == Z_STREAM_ERROR && a == 7 && b == 7, "a NULL stream is refused");
    VERIFY_ASSERT(CJ_ZlibStreamEncodeFini(NULL) == Z_STREAM_ERROR && CJ_ZlibStreamDecodeFini(NULL) == Z_STREAM_ERROR);
    VERIFY_ASSERT(CJ_ZlibStreamEncodeInit(6, 15, 8, 0, NULL) == Z_STREAM_ERROR && CJ_ZlibStreamDecodeInit(NULL, 15) == Z_STREAM_ERROR);
    VERIFY_ASSERT(CJ_ZlibStreamEncode(NULL, 0) == Z_STREAM_ERROR && CJ_ZlibStreamDecode(NULL, 0) == Z_STREAM_ERROR);
    CJ_FreeZlibStream(NULL);
#ifdef FIND_SETTERS_NULL
    CJ_SetInput(&byte, 1, NULL);
#endif
    z_stream* raw = CJ_CreateZlibStream();
    if (raw != NULL) {
        VERIFY_ASSERT_MSG(step(encoder, raw, &byte, 1, &byte, 1, 0, &a, &b) == Z_STREAM_ERROR && a == 1 && b == 1, "a stream without init is refused");
        VERIFY_ASSERT(CJ_ZlibStreamEncodeFini(raw) == Z_STREAM_ERROR && CJ_ZlibStreamDecodeFini(raw) == Z_STREAM_ERROR);
        CJ_FreeZlibStream(raw);
    }
    z_stream* s = open_stream(encoder);
    if (s != NULL) {
        uInt huge = any32(), room = any32();
        huge |= 1U; /* any non-empty input */
        VERIFY_ASSERT_MSG(step(encoder, s, NULL, huge, &byte, room, 0, &a, &b) == Z_STREAM_ERROR && a == huge && b == room, "32-bit lengths are not truncated");
        CJ_SetInput(&byte, 1, s);
        CJ_SetOutput(&byte, 1, s);
        VERIFY_ASSERT(s->next_in == &byte && s->avail_in == 1 && s->next_out == &byte && s->avail_out == 1);
        VERIFY_ASSERT((encoder ? CJ_ZlibStreamEncode(s, 0) : CJ_ZlibStreamDecode(s, 0)) != Z_STREAM_ERROR && s->avail_in <= 1 && s->avail_out <= 1);
#ifdef FIND_OUTPARAM_NULL
        (void)step(encoder, s, &byte, 1, &byte, 1, 0, NULL, &b);
#endif
        VERIFY_ASSERT((encoder ? CJ_ZlibStreamDecodeFini(s) : CJ_ZlibStreamEncodeFini(s)) == Z_STREAM_ERROR);
        (void)(encoder ? CJ_ZlibStreamEncodeFini(s) : CJ_ZlibStreamDecodeFini(s));
        VERIFY_ASSERT_MSG((encoder ? CJ_ZlibStreamEncodeFini(s) : CJ_ZlibStreamDecodeFini(s)) == Z_STREAM_ERROR, "a second End is refused");
        CJ_FreeZlibStream(s);
    }
    expect_clean();
}

#ifdef __CPROVER__
int main(void)
{
#if TK_CASE == 0
    run_life(true, TK_LEN);
#elif TK_CASE == 1
    run_life(false, TK_LEN);
#else
    run_misuse();
#endif
    TK_REACHED();
    return 0;
}
#else
static void run_all(void)
{
    run_life(true, pick(BLOCK + 1));
    run_life(false, pick(BLOCK + 1));
    run_misuse();
}
int main(void)
{
    tk_fuzz();
    return 0;
}
#endif
