/*
 * Direct-source harness for src/stdx/net/tls/native/tls_bio.c, the BIO that lets OpenSSL read and write Cangjie buffers.
 *
 * The static callbacks are called directly; CreateMethod is checked to register exactly these. Mapped ranges and OpenSSL's
 * buffers end at the end of their heap block, so one byte too many is an error. errors.c is modelled by a counter.
 *
 * TK_CASE 0 method cache, create/destroy   1 read (TK_LEN mapped bytes)   2 write (TK_LEN mapped bytes)   3 invalid arguments
 */
#include "tls_common.h"
#include "opensslSymbols.h"
#define malloc tk_malloc
#ifdef NEGATIVE_CONTROL
#define free(p) ((void)(p)) /* production code with its BioData cleanup removed */
#else
#define free tk_free
#endif
#include TK_SRC
#undef malloc
#undef free

enum { RETRY_NONE, RETRY_READ, RETRY_WRITE };
struct bio_st { void* data; int init, flags, reason, retry; };
struct bio_method_st {
    int type;
    int (*read)(BIO*, char*, int);
    int (*write)(BIO*, const char*, int);
    int (*puts)(BIO*, const char*);
    long (*ctrl)(BIO*, int, long, void*);
    int (*create)(BIO*);
    int (*destroy)(BIO*);
};
struct ExceptionDataS { int errors; };
static DynMsg g_msg = {true, NULL};
#define BIO_INDEX 130
#define BLOCK 8 /* size of every data buffer */

void HandleError(ExceptionData* e, const char* text, DynMsg* m) { (void)m; VERIFY_ASSERT(e != NULL && text != NULL); e->errors++; }
bool CheckOrFillException(ExceptionData* e, bool ok, const char* text, DynMsg* m)
{
    if (!ok) {
        HandleError(e, text, m);
    }
    return ok;
}
bool CheckNotNull(ExceptionData* e, const void* p, const char* name, DynMsg* m) { return CheckOrFillException(e, p != NULL, name, m); }

void* DYN_BIO_get_data(BIO* b, DynMsg* m) { (void)m; VERIFY_ASSERT(b != NULL); return b->data; }
void DYN_BIO_set_data(BIO* b, void* p, DynMsg* m) { (void)m; b->data = p; }
void DYN_BIO_set_init(BIO* b, int v, DynMsg* m) { (void)m; b->init = v; }
void DYN_BIO_set_flags(BIO* b, int v, DynMsg* m) { (void)m; b->flags |= v; }
void DYN_BIO_set_retry_reason(BIO* b, int v, DynMsg* m) { (void)m; b->reason = v; }
void DYN_BIO_clear_retry_flags(BIO* b, DynMsg* m) { (void)m; b->retry = RETRY_NONE; }
void DYN_BIO_set_retry_read(BIO* b, DynMsg* m) { (void)m; b->retry = RETRY_READ; }
void DYN_BIO_set_retry_write(BIO* b, DynMsg* m) { (void)m; b->retry = RETRY_WRITE; }

int DYN_BIO_get_new_index(DynMsg* m) { (void)m; return tk_fail() ? -1 : BIO_INDEX; }
BIO_METHOD* DYN_BIO_meth_new(int type, const char* name, DynMsg* m)
{
    (void)m;
    VERIFY_ASSERT(name != NULL);
    BIO_METHOD* p = obj_new(L_METHOD, sizeof(*p));
    if (p != NULL) {
        memset(p, 0, sizeof(*p));
        p->type = type;
    }
    return p;
}
void DYN_BIO_meth_free(BIO_METHOD* p, DynMsg* m) { (void)m; obj_free(L_METHOD, p); }
#define SETTER(field) \
    { \
        (void)m; \
        if (tk_fail()) { \
            return 0; \
        } \
        p->field = f; \
        return 1; \
    }
int DYN_BIO_meth_set_read(BIO_METHOD* p, int (*f)(BIO*, char*, int), DynMsg* m) SETTER(read)
int DYN_BIO_meth_set_write(BIO_METHOD* p, int (*f)(BIO*, const char*, int), DynMsg* m) SETTER(write)
int DYN_BIO_meth_set_puts(BIO_METHOD* p, int (*f)(BIO*, const char*), DynMsg* m) SETTER(puts)
int DYN_BIO_meth_set_ctrl(BIO_METHOD* p, long (*f)(BIO*, int, long, void*), DynMsg* m) SETTER(ctrl)
int DYN_BIO_meth_set_create(BIO_METHOD* p, int (*f)(BIO*), DynMsg* m) SETTER(create)
int DYN_BIO_meth_set_destroy(BIO_METHOD* p, int (*f)(BIO*), DynMsg* m) SETTER(destroy)
bool LoadDynFuncForCreateMethod(DynMsg* m)
{
    if (tk_fail()) {
        m->found = false;
        return false;
    }
    return true;
}

static void run_method(void)
{
    TK_START();
    ExceptionData e = {0};
    BIO_METHOD* p = NULL;
    for (int attempt = 0; attempt < 2 && p == NULL; attempt++) { /* a failed attempt is not cached */
        g_msg.found = true;
        e.errors = 0;
        p = CJ_TLS_BIO_GetMethod(&e, &g_msg);
        VERIFY_ASSERT_MSG(g_locked == 0, "the lock is released on every path");
        VERIFY_ASSERT_MSG((p == NULL) == (e.errors != 0 || !g_msg.found), "a missing method is reported, a method is not");
        VERIFY_ASSERT_MSG(g_live[L_METHOD] == (p != NULL ? 1 : 0), "a half-built method is freed");
    }
    if (p != NULL) {
        VERIFY_ASSERT_MSG(p->read == BioRead && p->write == BioWrite && p->puts == BioPuts && p->ctrl == BioCtl && p->create == BioCreate &&
            p->destroy == BioDestroy, "all callbacks are registered");
        VERIFY_ASSERT(p->type == (BIO_INDEX | BIO_TYPE_SOURCE_SINK));
        VERIFY_ASSERT_MSG(CJ_TLS_BIO_GetMethod(NULL, NULL) == p && g_live[L_METHOD] == 1, "the method is built once");
    }
    obj_free(L_METHOD, p); /* production keeps it for the life of the process */
    g_methodPtr = 0;
    expect_clean();
}

/* As BIO_new and BIO_free: destroy is not called when create fails. */
static bool bio_open(BIO* b)
{
    memset(b, 0, sizeof(*b));
    int ok = BioCreate(b);
    VERIFY_ASSERT_MSG(ok == (b->data != NULL) && b->init == ok, "the BIO is usable if and only if create succeeds");
    return ok == 1;
}
static void bio_close(BIO* b)
{
#ifdef FIND_DESTROY_RESULT
    VERIFY_ASSERT_MSG(BioDestroy(b) == 1, "destroy reports success as 1");
#else
    (void)BioDestroy(b);
#endif
    VERIFY_ASSERT_MSG(b->data == NULL, "no dangling data pointer");
    (void)BioDestroy(b); /* harmless without data */
}

static void run_lifecycle(void)
{
    TK_START();
    BIO b;
    if (bio_open(&b)) {
        VERIFY_ASSERT(b.flags == 0 && BioCtl(&b, BIO_CTRL_PENDING, 0, NULL) == 0 && BioCtl(&b, BIO_CTRL_EOF, 0, NULL) == 0);
        VERIFY_ASSERT_MSG(BioRead(&b, NULL, 0) == -1 && b.retry == RETRY_READ, "nothing mapped yet: retry, not end of file");
#ifdef FIND_PUTS_NULL
        (void)BioPuts(&b, NULL);
#endif
#ifdef FIND_UNMAP_TRUNCATION
        /* the state after a peer consumed 2 GiB + 5 of one mapping */
        ((BioData*)b.data)->length = (size_t)INT_MAX + 6;
        ((BioData*)b.data)->position = (size_t)INT_MAX + 6;
        ExceptionData e = {0};
        VERIFY_ASSERT_MSG(CJ_TLS_BIO_Unmap(&b, 0, &e, &g_msg) >= 0, "a successful unmap is not negative");
#endif
        bio_close(&b);
    }
    VERIFY_ASSERT(BioCreate(NULL) == 0);
    (void)BioDestroy(NULL);
    expect_clean();
}

static void run_read(unsigned n)
{
    TK_START();
    BIO b;
    if (!bio_open(&b)) {
        expect_clean();
        return;
    }
    ExceptionData e = {0};
    unsigned char* block = xalloc(BLOCK);
    unsigned char* in = block + (BLOCK - n);
    tk_fill(block, BLOCK);
    int eof = (int)pick(2);
    VERIFY_ASSERT(CJ_TLS_BIO_Map(&b, in, n, eof, &e, &g_msg) == CJTLS_OK && e.errors == 0);
    unsigned at = 0;
    for (int k = 0; k < 2; k++) {
        unsigned want = pick(BLOCK + 1);
        unsigned left = n - at;
        unsigned i = pick(BLOCK);
        char* out = xalloc(BLOCK);
        memset(out, 0x5a, BLOCK);
        int got = BioRead(&b, out + (BLOCK - want), (int)want);
        if (left == 0) {
            VERIFY_ASSERT_MSG(eof != 0 ? got == 0 && b.retry == RETRY_NONE : got == -1 && b.retry == RETRY_READ, "end of file only when flagged");
        } else if (want == 0) {
            VERIFY_ASSERT(got == -1 && b.retry == RETRY_READ);
        } else {
            VERIFY_ASSERT_MSG(got == (int)(want < left ? want : left) && b.retry == RETRY_NONE, "reads min(request, remainder)");
        }
        unsigned moved = got > 0 ? (unsigned)got : 0;
        unsigned start = BLOCK - want;
        if (i >= start && i - start < moved) {
            VERIFY_ASSERT_MSG((unsigned char)out[i] == in[at + (i - start)], "bytes arrive in order");
        } else {
            VERIFY_ASSERT_MSG(out[i] == 0x5a, "nothing is written past the returned count");
        }
        at += moved;
        free(out);
    }
    VERIFY_ASSERT(BioCtl(&b, BIO_CTRL_PENDING, 0, NULL) == (long)(n - at));
    VERIFY_ASSERT(BioCtl(&b, BIO_CTRL_EOF, 0, NULL) == (at == n && eof != 0));
    VERIFY_ASSERT_MSG(CJ_TLS_BIO_Unmap(&b, eof, &e, &g_msg) == (int)at && e.errors == 0, "unmap returns the bytes consumed");
    VERIFY_ASSERT_MSG(((BioData*)b.data)->buffer == NULL, "unmap drops the caller's pointer");
    free(block); /* the caller's buffer may be gone after unmap */
    char byte = 0;
    VERIFY_ASSERT_MSG(BioRead(&b, &byte, 1) == (eof != 0 ? 0 : -1) && byte == 0, "no access to an unmapped buffer");
    VERIFY_ASSERT(BioCtl(&b, BIO_CTRL_PENDING, 0, NULL) == 0);
    bio_close(&b);
    expect_clean();
}

static void run_write(unsigned n)
{
    TK_START();
    BIO b;
    if (!bio_open(&b)) {
        expect_clean();
        return;
    }
    ExceptionData e = {0};
    unsigned char* block = xalloc(BLOCK);
    unsigned char* out = block + (BLOCK - n);
    memset(block, 0x5a, BLOCK);
    VERIFY_ASSERT(CJ_TLS_BIO_Map(&b, out, n, 0, &e, &g_msg) == CJTLS_OK && e.errors == 0);
    unsigned at = 0;
    for (int k = 0; k < 2; k++) {
        unsigned size = pick(BLOCK + 1);
        unsigned left = n - at;
        unsigned i = pick(BLOCK);
        char* src = xalloc(BLOCK);
        tk_fill((unsigned char*)src, BLOCK);
        int put = BioWrite(&b, src + (BLOCK - size), (int)size);
        if (size == 0) {
            VERIFY_ASSERT(put == -1);
        } else if (left == 0) {
            VERIFY_ASSERT_MSG(put == -1 && b.retry == RETRY_WRITE, "a full buffer asks for a retry");
        } else {
            VERIFY_ASSERT_MSG(put == (int)(size < left ? size : left) && b.retry == RETRY_NONE, "writes min(request, room)");
        }
        unsigned moved = put > 0 ? (unsigned)put : 0;
        if (i < moved) {
            VERIFY_ASSERT_MSG(out[at + i] == (unsigned char)src[(BLOCK - size) + i], "bytes are stored in order");
        }
        at += moved;
        if (i < n - at) {
            VERIFY_ASSERT_MSG(out[at + i] == 0x5a, "nothing is written past the returned count");
        }
        free(src);
    }
    unsigned left = n - at;
    int put = BioPuts(&b, "ab");
    VERIFY_ASSERT(put == (left == 0 ? -1 : left == 1 ? 1 : 2));
    at += put > 0 ? (unsigned)put : 0;
    VERIFY_ASSERT(BioWrite(&b, NULL, 0) == 0 && BioWrite(&b, NULL, 1) == -1);
    VERIFY_ASSERT_MSG(CJ_TLS_BIO_Unmap(&b, 0, &e, &g_msg) == (int)at && e.errors == 0, "unmap returns the bytes produced");
    VERIFY_ASSERT_MSG(((BioData*)b.data)->buffer == NULL, "unmap drops the caller's pointer");
    free(block);
    VERIFY_ASSERT_MSG(BioWrite(&b, "x", 1) == -1 && b.retry == RETRY_WRITE, "no access to an unmapped buffer");
    bio_close(&b);
    expect_clean();
}

static void run_invalid(void)
{
    TK_START();
    ExceptionData e = {0};
    BIO b;
    char out[4] = {0, 0, 0, 0};
    memset(&b, 0, sizeof(b)); /* a BIO whose data is missing */
    VERIFY_ASSERT(BioRead(&b, out, 1) == -1 && b.reason == BIO_R_NULL_PARAMETER);
    VERIFY_ASSERT(BioWrite(&b, "x", 1) == -1 && b.reason == BIO_R_INVALID_ARGUMENT);
    VERIFY_ASSERT(BioCtl(&b, BIO_CTRL_EOF, 0, NULL) == 0 && BioCtl(&b, BIO_CTRL_PENDING, 0, NULL) == 0 && BioCtl(&b, BIO_CTRL_FLUSH, 0, NULL) == 1);
    VERIFY_ASSERT(CJ_TLS_BIO_Map(&b, out, 4, 0, &e, &g_msg) == CJTLS_FAIL && e.errors == 1);
    VERIFY_ASSERT(CJ_TLS_BIO_Unmap(&b, 0, &e, &g_msg) == CJTLS_FAIL && e.errors == 2);
    VERIFY_ASSERT(CJ_TLS_BIO_Map(NULL, out, 4, 0, &e, &g_msg) == CJTLS_FAIL && e.errors == 3);
    VERIFY_ASSERT(CJ_TLS_BIO_Unmap(NULL, 0, &e, &g_msg) == CJTLS_FAIL && e.errors == 4);
    VERIFY_ASSERT(BioRead(NULL, out, 1) == -1 && BioWrite(NULL, "x", 1) == -1);
    if (bio_open(&b)) {
        char* in = xalloc(3);
        memcpy(in, "abc", 3);
        VERIFY_ASSERT(CJ_TLS_BIO_Map(&b, in, 3, 1, &e, &g_msg) == CJTLS_OK);
        VERIFY_ASSERT_MSG(CJ_TLS_BIO_Map(&b, NULL, 1, 0, &e, &g_msg) == CJTLS_FAIL && e.errors == 5, "NULL needs length 0");
        VERIFY_ASSERT_MSG(BioCtl(&b, BIO_CTRL_PENDING, 0, NULL) == 3, "a rejected map leaves the old one alone");
        VERIFY_ASSERT(BioRead(&b, out, -1) == -1 && BioRead(&b, out, INT_MIN) == -1 && BioRead(&b, NULL, 4) == -1);
        VERIFY_ASSERT(BioWrite(&b, "x", -1) == -1 && BioWrite(&b, "x", INT_MIN) == -1);
        VERIFY_ASSERT_MSG(BioRead(&b, out, INT_MAX) == 3 && out[0] == 'a' && out[2] == 'c' && out[3] == 0, "the mapping bounds a huge request");
        VERIFY_ASSERT_MSG(CJ_TLS_BIO_Map(&b, in, 3, 1, &e, &g_msg) == CJTLS_OK && BioRead(&b, out, 4) == 3, "a new mapping starts at 0");
        VERIFY_ASSERT(CJ_TLS_BIO_Map(&b, NULL, 0, 1, &e, &g_msg) == CJTLS_OK && BioRead(&b, out, 4) == 0);
        VERIFY_ASSERT(BioCtl(&b, (int)pick(2), 0, NULL) == 0);
        free(in);
        bio_close(&b);
    }
    expect_clean();
}

#ifdef __CPROVER__
int main(void)
{
#if TK_CASE == 0
    run_method();
    run_lifecycle();
#elif TK_CASE == 1
    run_read(TK_LEN);
#elif TK_CASE == 2
    run_write(TK_LEN);
#else
    run_invalid();
#endif
    TK_REACHED();
    return 0;
}
#else
static void run_all(void)
{
    run_method();
    run_lifecycle();
    run_read(pick(BLOCK + 1));
    run_write(pick(BLOCK + 1));
    run_invalid();
}
int main(void)
{
    tk_fuzz();
    return 0;
}
#endif
