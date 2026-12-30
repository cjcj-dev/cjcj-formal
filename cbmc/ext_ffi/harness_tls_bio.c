/*
 * Direct-source harness: src/stdx/net/tls/native/tls_bio.c
 *
 *   1. Any sequence of read/write/puts/ctrl on a mapped buffer stays in bounds, moves exactly
 *      min(request, remaining) bytes, and 0 <= position <= length always holds.
 *   2. Bytes read equal the mapped input; bytes written land at the old position and nothing else changes.
 *   3. After Unmap or destroy no callback touches the old buffer or the freed BioData.
 *   4. GetMethod creates the method once, and a failed setup frees it and can be retried.
 *
 * NEGATIVE_CONTROL: Map with a length one larger than the buffer: BioWrite overflows it.
 * FIND_UNMAP_TRUNC: more than INT_MAX bytes consumed under one mapping: Unmap returns a negative count.
 */
#include "ext_ffi_common.h"
#include EXT_FFI_SRC

struct ExceptionDataS {
    const char* message;
    const char* constMessage;
};
struct bio_method_st {
    int (*read)(BIO*, char*, int);
    int (*write)(BIO*, const char*, int);
    int (*puts)(BIO*, const char*);
    long (*ctrl)(BIO*, int, long, void*);
    int (*create)(BIO*);
    int (*destroy)(BIO*);
};
struct bio_st {
    void* data;
    int init;
    int retry; /* 1 read, 2 write */
    int reason;
};
static int g_liveMethods;

void HandleError(ExceptionData* e, const char* fallback, DynMsg* d)
{
    (void)d;
    if (e != NULL) {
        e->constMessage = fallback;
    }
}
bool CheckOrFillException(ExceptionData* e, bool ok, const char* text, DynMsg* d)
{
    if (!ok) {
        HandleError(e, text, d);
    }
    return ok;
}
bool CheckNotNull(ExceptionData* e, const void* p, const char* name, DynMsg* d)
{
    return CheckOrFillException(e, p != NULL, name, d);
}

void DYN_BIO_set_init(BIO* b, int v, DynMsg* d) { (void)d; b->init = v; }
void* DYN_BIO_get_data(BIO* b, DynMsg* d) { (void)d; return b->data; }
void DYN_BIO_set_data(BIO* b, void* p, DynMsg* d) { (void)d; b->data = p; }
void DYN_BIO_set_flags(BIO* b, int f, DynMsg* d) { (void)d; b->retry |= f; }
void DYN_BIO_clear_retry_flags(BIO* b, DynMsg* d) { (void)d; b->retry = 0; }
void DYN_BIO_set_retry_read(BIO* b, DynMsg* d) { (void)d; b->retry = 1; }
void DYN_BIO_set_retry_write(BIO* b, DynMsg* d) { (void)d; b->retry = 2; }
void DYN_BIO_set_retry_reason(BIO* b, int r, DynMsg* d) { (void)d; b->reason = r; }
int DYN_BIO_get_new_index(DynMsg* d) { (void)d; return pick(4) == 0 ? -1 : 129; }
BIO_METHOD* DYN_BIO_meth_new(int type, const char* name, DynMsg* d)
{
    (void)type, (void)name, (void)d;
    BIO_METHOD* m = malloc(sizeof(*m));
    if (m != NULL) {
        BIO_METHOD empty = {NULL, NULL, NULL, NULL, NULL, NULL};
        *m = empty;
        g_liveMethods++;
    }
    return m;
}
void DYN_BIO_meth_free(BIO_METHOD* m, DynMsg* d) { (void)d; g_liveMethods--; free(m); }
int DYN_BIO_meth_set_read(BIO_METHOD* m, int (*f)(BIO*, char*, int), DynMsg* d) { (void)d; m->read = f; return 1; }
int DYN_BIO_meth_set_write(BIO_METHOD* m, int (*f)(BIO*, const char*, int), DynMsg* d) { (void)d; m->write = f; return 1; }
int DYN_BIO_meth_set_puts(BIO_METHOD* m, int (*f)(BIO*, const char*), DynMsg* d) { (void)d; m->puts = f; return 1; }
int DYN_BIO_meth_set_ctrl(BIO_METHOD* m, long (*f)(BIO*, int, long, void*), DynMsg* d) { (void)d; m->ctrl = f; return 1; }
int DYN_BIO_meth_set_create(BIO_METHOD* m, int (*f)(BIO*), DynMsg* d) { (void)d; m->create = f; return 1; }
int DYN_BIO_meth_set_destroy(BIO_METHOD* m, int (*f)(BIO*), DynMsg* d)
{
    (void)d;
    m->destroy = f;
    return pick(4) != 0; /* a failing setter must release the method */
}
bool LoadDynFuncForCreateMethod(DynMsg* d) { (void)d; return pick(4) != 0; }

static const BioData* dataOf(const BIO* b)
{
    return (const BioData*)b->data;
}

/* One operation against a mapping of n bytes whose content at map time is `before`. */
static void step(BIO* b, unsigned char* map, const unsigned char* before, size_t n, int eof, unsigned maxLen)
{
    size_t pos = dataOf(b)->position;
    size_t left = n - pos;
    unsigned op = pick(4);
    unsigned len = pick(maxLen + 1);
    size_t want = len < left ? len : left;
    if (op == 0) {
        char* out = (char*)xbuf((size_t)maxLen + 1);
        int r = BioRead(b, out, (int)len);
        if (left == 0) {
            VERIFY_ASSERT_MSG(r == (eof ? 0 : -1), "drained input is EOF or retry");
        } else if (len == 0) {
            VERIFY_ASSERT_MSG(r == -1 && b->retry == 1, "zero-length poll asks for retry");
        } else {
            VERIFY_ASSERT_MSG(r == (int)want, "read moves min(request, remaining)");
            unsigned i = pick(len);
            VERIFY_ASSERT_MSG(i >= want || (unsigned char)out[i] == map[pos + i], "read returns the mapped bytes");
        }
        VERIFY_ASSERT_MSG(dataOf(b)->position == pos + (r > 0 ? (size_t)r : 0), "read advances by its result");
        free(out);
    } else if (op == 1) {
        char* in = (char*)xbuf((size_t)maxLen + 1);
        int r = BioWrite(b, in, (int)len);
        VERIFY_ASSERT_MSG(r == (len == 0 || left == 0 ? -1 : (int)want), "write moves min(request, remaining)");
        size_t i = pick((unsigned)n);
        if (r > 0 && i >= pos && i < pos + (size_t)r) {
            VERIFY_ASSERT_MSG(map[i] == (unsigned char)in[i - pos], "write lands at the old position");
        } else {
            VERIFY_ASSERT_MSG(map[i] == before[i], "write touches nothing else");
        }
        VERIFY_ASSERT_MSG(dataOf(b)->position == pos + (r > 0 ? (size_t)r : 0), "write advances by its result");
        free(in);
    } else if (op == 2) {
        int r = BioPuts(b, "ab");
        VERIFY_ASSERT_MSG(r == (left == 0 ? -1 : (int)(left < 2 ? left : 2)), "puts writes the string without its NUL");
    } else {
        VERIFY_ASSERT(BioCtl(b, BIO_CTRL_PENDING, 0, NULL) == (long)left);
        VERIFY_ASSERT(BioCtl(b, BIO_CTRL_EOF, 0, NULL) == (left == 0 && eof));
        VERIFY_ASSERT(BioCtl(b, BIO_CTRL_FLUSH, 0, NULL) == 1 && BioCtl(b, 999, 0, NULL) == 0);
    }
    VERIFY_ASSERT_MSG(dataOf(b)->position <= n && dataOf(b)->length == n, "position stays inside the mapping");
}

static void scenario(size_t n, unsigned steps, unsigned maxLen)
{
    struct ExceptionDataS e = {NULL, NULL};
    DynMsg d = {true, NULL};
    BIO b = {NULL, 0, 0, 0};
    char c = 'x';
    if (BioCreate(&b) != 1) {
        VERIFY_ASSERT_MSG(b.data == NULL && CJ_TLS_BIO_Map(&b, &c, 1, 0, &e, &d) == CJTLS_FAIL, "no data, no map");
        VERIFY_ASSERT(BioRead(&b, &c, 1) == -1 && BioWrite(&b, &c, 1) == -1);
        return;
    }
    VERIFY_ASSERT(CJ_TLS_BIO_Map(&b, NULL, 1, 0, &e, &d) == CJTLS_FAIL);
    unsigned char* map = xbuf(n);
    unsigned char* before = xbuf(n);
    int eof = (int)pick(2);
    VERIFY_ASSERT(CJ_TLS_BIO_Map(&b, map, n, eof, &e, &d) == CJTLS_OK);
    for (unsigned s = 0; s < steps; s++) {
        for (size_t i = 0; i < n; i++) {
            before[i] = map[i];
        }
        step(&b, map, before, n, eof, maxLen);
    }
    size_t pos = dataOf(&b)->position;
    VERIFY_ASSERT_MSG(CJ_TLS_BIO_Unmap(&b, 1, &e, &d) == (int)pos, "unmap returns the bytes moved");
    free(map); /* any later access is a use after free */
    VERIFY_ASSERT_MSG(BioRead(&b, &c, 1) == 0 && BioWrite(&b, &c, 1) == -1, "unmapped BIO is at EOF and full");
    free(before);
    VERIFY_ASSERT(BioDestroy(&b) == 0 && b.data == NULL);
    VERIFY_ASSERT_MSG(BioRead(&b, &c, 1) == -1 && BioWrite(&b, &c, 1) == -1 && BioCtl(&b, BIO_CTRL_EOF, 0, NULL) == 0,
        "destroyed BIO is inert");
    VERIFY_ASSERT(BioDestroy(&b) == 0); /* second destroy must not double-free */
}

static void methodAndArguments(void)
{
    struct ExceptionDataS e = {NULL, NULL};
    BIO b = {NULL, 0, 0, 0};
    char c = 'x';
    BIO_METHOD* m = CJ_TLS_BIO_GetMethod(&e, NULL);
    VERIFY_ASSERT_MSG(g_liveMethods == (m != NULL), "failed setup leaves no method behind");
    if (m != NULL) {
        VERIFY_ASSERT_MSG(CJ_TLS_BIO_GetMethod(&e, NULL) == m, "method is created once");
        VERIFY_ASSERT(m->read == BioRead && m->write == BioWrite && m->puts == BioPuts && m->ctrl == BioCtl);
        VERIFY_ASSERT(m->create == BioCreate && m->destroy == BioDestroy);
        DYN_BIO_meth_free(m, NULL);
        g_methodPtr = 0;
    }
    VERIFY_ASSERT(BioCreate(NULL) == 0 && BioDestroy(NULL) == 1);
    VERIFY_ASSERT(BioRead(NULL, &c, 1) == -1 && BioRead(&b, &c, -1) == -1);
    VERIFY_ASSERT(BioWrite(NULL, &c, 1) == -1 && BioWrite(&b, &c, -1) == -1 && BioWrite(&b, NULL, 0) == 0);
    VERIFY_ASSERT(CJ_TLS_BIO_Map(NULL, &c, 1, 0, &e, NULL) == CJTLS_FAIL);
    VERIFY_ASSERT(CJ_TLS_BIO_Unmap(NULL, 0, &e, NULL) == CJTLS_FAIL && CJ_TLS_BIO_Unmap(&b, 0, &e, NULL) == CJTLS_FAIL);
}

int main(void)
{
#if defined(NEGATIVE_CONTROL)
    BioData* data = (BioData*)xbuf(sizeof(BioData));
    BIO b = {data, 1, 0, 0};
    unsigned char* map = xbuf(4);
    char in[5] = "abcd";
    (void)CJ_TLS_BIO_Map(&b, map, 5, 0, NULL, NULL);
    (void)BioWrite(&b, in, 5);
    free(map);
    (void)BioDestroy(&b);
#elif defined(FIND_UNMAP_TRUNC)
    /* State reached after two writes totalling INT_MAX + 1 bytes under one >2 GiB mapping. */
    BioData data = {NULL, (size_t)INT_MAX + 1, (size_t)INT_MAX + 1, 0};
    BIO b = {&data, 1, 0, 0};
    int moved = CJ_TLS_BIO_Unmap(&b, 0, NULL, NULL);
    VERIFY_ASSERT_MSG(moved >= 0, "FIND: unmap reports a negative byte count");
#elif defined(__CPROVER__)
    scenario(EXT_LEN, 2, 4);
    methodAndArguments();
#else
    static const size_t edge[] = {1, 2, 3, 255, 256, 16384, 16709, 65536};
    for (int r = 0; r < 200; r++) {
        methodAndArguments();
        for (size_t i = 0; i < sizeof(edge) / sizeof(edge[0]); i++) {
            scenario(edge[i], 1 + pick(4), (unsigned)edge[i] + 1);
        }
    }
    for (int i = 0; i < 100000; i++) {
        scenario(1 + pick(32), 1 + pick(8), 1 + pick(20));
        methodAndArguments();
    }
    puts("bio: 100000 fuzz + 1600 boundary runs ok");
#endif
    return 0;
}
