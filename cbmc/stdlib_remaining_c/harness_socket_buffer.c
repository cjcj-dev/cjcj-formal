/*
 * Direct-source harness: stdlib/libs/std/net/native/socket_buffer.c
 *
 * The CJ_MRT_Sock* runtime entries are modelled here. While one of them "blocks", another party may close the socket or
 * replace its handle, so every reference-count interleaving at a blocking point runs against the real memory. Proven:
 * the window handed to the runtime stays inside the buffer for every offset/size, no use after free, no double free,
 * every allocation failure is unwound completely, and the reference count returns to its previous value.
 *
 * Not covered: preemption between two atomic operations (a thread-level property), and callers that use a SocketBuffer
 * after releasing their own reference (excluded by SocketHolder on the Cangjie side).
 */
#define _GNU_SOURCE
#include <netdb.h>
#include <stdatomic.h>
#include <sys/socket.h>
#include "remaining_common.h"

#define malloc h_malloc
#define calloc h_calloc
#define free h_free
#include SOCKBUF_SRC
#undef malloc
#undef calloc
#undef free

enum { FD = 7, FD2 = 8, FLAGS = 3 };
enum { QUIET, CLOSES, REPLACES, NESTED }; /* what happens while the runtime call blocks */

static SocketBuffer* g_sb;
static struct SockAddr g_addr;
static int g_event, g_io_calls, g_closed;
static char* g_want_buf;
static unsigned g_want_len;
static uint64_t g_want_timeout;
static int g_timed; /* the entry with a timeout is expected */
static int32_t g_ret;
static long long g_closed_handle;

int32_t CJ_MRT_SockClose(long long sock)
{
    g_closed++;
    g_closed_handle = sock;
    return 0;
}

static int32_t io(long long sock, char* buf, unsigned len, int flags, int timed, uint64_t timeout, int writes)
{
    g_io_calls++;
    CHECK(sock == FD && flags == FLAGS, "handle and flags are forwarded");
    CHECK(buf == g_want_buf && len == g_want_len, "window is exactly the clamped request");
    CHECK(timed == g_timed && (!timed || timeout == g_want_timeout), "timeout is forwarded");
    if (g_event == CLOSES) {
        CHECK(CJ_SOCKET_BufferClose(g_sb, -1) == 0, "close succeeds while an operation blocks");
#ifdef NEGATIVE_CONTROL_REF
        (void)CJ_SocketDecreaseRef(g_sb); /* mutation: the blocked operation loses its own reference */
#endif
    } else if (g_event == REPLACES) {
        CJ_SOCKET_BufferSetHandle(g_sb, FD2);
    } else if (g_event == NESTED) {
        CHECK(CJ_SOCKET_BufferWCopy(g_sb, "x", 1, 1) == 1, "a concurrent copy proceeds");
    }
    /* The kernel touches the whole window, after the other party ran. */
    if (writes) {
        buf[0] = 'r';
        buf[len - 1] = 'r';
    } else {
        volatile char sink = buf[0];
        sink = buf[len - 1];
        (void)sink;
    }
    return g_ret;
}

int32_t CJ_MRT_SockSend(long long s, const char* b, unsigned n, int f) { return io(s, (char*)b, n, f, 0, 0, 0); }
int32_t CJ_MRT_SockRecv(long long s, const char* b, unsigned n, int f) { return io(s, (char*)b, n, f, 0, 0, 1); }
int32_t CJ_MRT_SockSendTimeout(long long s, const char* b, unsigned n, int f, unsigned long long t)
{
    return io(s, (char*)b, n, f, 1, t, 0);
}
int32_t CJ_MRT_SockRecvTimeout(long long s, const char* b, unsigned n, int f, unsigned long long t)
{
    return io(s, (char*)b, n, f, 1, t, 1);
}
int32_t CJ_MRT_SockSendto(long long s, const char* b, unsigned n, int f, const struct SockAddr* a)
{
    CHECK(a == &g_addr, "address is forwarded");
    return io(s, (char*)b, n, f, 0, 0, 0);
}
int32_t CJ_SockSendtoTimeout(
    long long s, const char* b, unsigned n, int f, const struct SockAddr* a, unsigned long long t)
{
    CHECK(a == &g_addr, "address is forwarded");
    return io(s, (char*)b, n, f, 1, t, 0);
}
int32_t CJ_MRT_SockRecvfromTimeout(long long s, void* b, unsigned n, int f, struct SockAddr* a, unsigned long long t)
{
    CHECK(a == &g_addr, "address is forwarded");
    return io(s, b, n, f, 1, t, 1);
}

static SocketBuffer* make(int32_t r, int32_t w)
{
    heap_reset(0);
    g_closed = g_io_calls = 0;
    g_event = QUIET;
    SocketBuffer* sb = CJ_SOCKET_BufferInit(FD, r, w);
    CHECK(sb != NULL && g_heap_live == 3, "initialised");
    return sb;
}

static void run_init(void)
{
    static const int32_t sizes[] = {INT32_MIN, -1, 0, 1, 4};
    int32_t r = sizes[SHAPE(0, 5)], w = sizes[SHAPE(4, 5)];
    long long handle = choose(4) == 0 ? -1 : (long long)choose(1000);
    int fail = (int)choose(5);
    heap_reset(fail);
    SocketBuffer* sb = CJ_SOCKET_BufferInit(handle, r, w);
    int valid = handle != -1 && r > 0 && w > 0;
    CHECK((sb != NULL) == (valid && !(fail >= 1 && fail <= 3)), "NULL exactly for bad arguments or no memory");
    CHECK(valid || g_alloc_n == 0, "bad arguments allocate nothing");
    if (sb == NULL) {
        CHECK(g_heap_live == 0, "a failed initialisation releases everything");
        return;
    }
    CHECK(sb->rBufSize == r && sb->wBufSize == w && sb->count == 1 && sb->handle == handle, "fields");
    CHECK(sb->rBuf[r - 1] == 0 && sb->wBuf[w - 1] == 0, "buffers are zeroed to their full size");
    CHECK(CJ_SOCKET_BufferClose(sb, handle) == 0 && g_heap_live == 0, "the last reference releases everything");
}

static void run_malloc(void)
{
    heap_reset(0);
    size_t big = (size_t)any64();
    if (big == 0 || big > MAX_MALLOC_SIZE) {
        CHECK(CJ_SOCKET_MallocWithInit(big) == NULL && g_alloc_n == 0, "size 0 and sizes above 2 GiB are rejected");
    }
}

/* op: 0 read, 1 recvfrom, 2 write, 3 sendto */
static void run_io(void)
{
    static const int32_t sizes[] = {1, 2, 4};
    unsigned op = SHAPE(0, 4), event = SHAPE(4, 4);
    int32_t r = sizes[SHAPE(8, 3)], w = sizes[SHAPE(12, 3)];
    g_sb = make(r, w);
    int32_t cap = op < 2 ? r : w;
    size_t off = choose(4) == 0 ? (size_t)any64() : choose(6);
    int32_t want = choose(4) == 0 ? (int32_t)any64() : (int32_t)choose(7) - 1;
    int64_t timeout = (int64_t)any64();
    int32_t window = want <= 0 || off >= (size_t)cap ? 0 :
        ((size_t)want < (size_t)cap - off ? want : (int32_t)((size_t)cap - off));
    g_want_buf = window == 0 ? NULL : (op < 2 ? g_sb->rBuf : g_sb->wBuf) + off;
    g_want_len = (unsigned)window;
    g_want_timeout = (uint64_t)timeout;
    g_timed = op == 1 || timeout >= 0;
    g_event = (int)event;
    g_ret = (int32_t)choose((unsigned)window + 2) - 1;
    int32_t n;
    switch (op) {
        case 0: n = CJ_SOCKET_BufferRead(g_sb, off, want, timeout, FLAGS); break;
        case 1: n = CJ_SOCKET_BufferRecvFrom(g_sb, off, want, timeout, &g_addr, FLAGS); break;
        case 2: n = CJ_SOCKET_BufferWrite(g_sb, off, want, timeout, FLAGS); break;
        default: n = CJ_SOCKET_BufferSendto(g_sb, off, want, timeout, &g_addr, FLAGS); break;
    }
    CHECK(g_io_calls == (window != 0), "the runtime is entered exactly for a non-empty window");
    if (window != 0 && event == CLOSES) {
        CHECK(g_heap_live == 0 && g_closed == 1, "the blocked operation releases the closed buffer");
        CHECK(n == (op < 2 ? 0 : g_ret), "a read reports closure, a write its own result");
        return;
    }
    CHECK(n == (window != 0 ? g_ret : 0), "result is forwarded");
    CHECK(g_sb->count == 1 && g_heap_live == 3, "reference count is balanced");
    long long now = window != 0 && event == REPLACES ? FD2 : FD;
    CHECK(CJ_SOCKET_BufferClose(g_sb, now) == 0 && g_closed_handle == now && g_heap_live == 0, "closed once");
}

static void run_copy(void)
{
    static const int32_t sizes[] = {1, 2, 4};
    unsigned out = SHAPE(0, 2), len = SHAPE(4, 5) + 1;
    int32_t r = sizes[SHAPE(8, 3)], w = sizes[SHAPE(12, 3)];
    SocketBuffer* sb = make(r, w);
    int32_t cap = out ? r : w;
    char* user = exact(len); /* the caller's array has exactly len bytes */
    for (unsigned i = 0; i < len; i++) {
        user[i] = (char)('a' + i);
    }
    for (int32_t i = 0; i < r; i++) {
        sb->rBuf[i] = (char)('A' + i);
    }
    int64_t buf_len = (int64_t)choose(len + 1);
    int32_t n = (int32_t)choose(8) - 1;
#ifdef FIND_RCOPY_LARGE_ARRAY
    /* The array is larger than 2 GiB; only its first copyLen bytes may be touched, so len bytes back it here. */
    if (out && n > 0 && (unsigned)n <= len) {
        buf_len = (int64_t)INT32_MAX + 1;
    }
#endif
    int32_t got = out ? CJ_SOCKET_BufferRCopy(sb, user, buf_len, n) : CJ_SOCKET_BufferWCopy(sb, user, buf_len, n);
    int32_t expect = buf_len <= 0 || n <= 0 ? 0 : (n > cap || n > buf_len ? -1 : n);
    CHECK(got == expect, "a copy that fits both buffers succeeds, any other is refused");
    for (int32_t i = 0; i < (int32_t)len; i++) {
        char before = (char)('a' + i);
        CHECK(user[i] == (out && i < got ? (char)('A' + i) : before), "only the copied prefix changes");
    }
    for (int32_t i = 0; !out && i < got; i++) {
        CHECK(sb->wBuf[i] == (char)('a' + i), "bytes arrive in the send buffer");
    }
    CHECK(sb->count == 1 && g_heap_live == 3, "reference count is balanced");
    raw_free(user);
    CHECK(CJ_SOCKET_BufferClose(sb, -1) == 0 && g_heap_live == 0, "released");
}

static void run_close(void)
{
    SocketBuffer* sb = make(1, 1);
    int held = (int)SHAPE(0, 2);
    long long known = (long long)choose(3) - 1 + (choose(2) ? FD : 0); /* includes -1 and FD */
    if (held) {
        CHECK(!CJ_SocketIncreaseRef(sb) && sb->count == 2, "a second party holds the buffer");
    }
    int hit = known == -1 || known == FD;
    CHECK(CJ_SOCKET_BufferClose(sb, known) == (hit ? 0 : -1) && g_closed == hit, "only the matching handle is closed");
    if (held && hit) {
        CHECK(sb->count == 1 && sb->handle == -1 && g_heap_live == 3, "the holder keeps the memory");
        CHECK(CJ_SOCKET_BufferClose(sb, choose(2) ? -1 : FD) != 1 && g_closed == 1, "a second close is harmless");
        CHECK(CJ_SocketIncreaseRef(sb) && sb->count == 1, "no operation starts on a closed socket");
        CHECK(CJ_SOCKET_BufferRead(sb, 0, 1, -1, FLAGS) == 0 && CJ_SOCKET_BufferWCopy(sb, "x", 1, 1) == 0, "refused");
        CHECK(sb->count == 1 && CJ_SocketDecreaseRef(sb), "the holder is last");
    } else if (held) {
        CHECK(!CJ_SocketDecreaseRef(sb) && sb->count == 1, "still referenced");
    }
    if (!hit) {
        CHECK(sb->handle == FD && CJ_SOCKET_BufferClose(sb, FD) == 0, "a mismatch changes nothing");
    }
    CHECK(g_heap_live == 0, "everything is released exactly once");
    CHECK(CJ_SOCKET_BufferRead(NULL, 0, 1, 0, 0) == 0 && CJ_SOCKET_BufferWrite(NULL, 0, 1, 0, 0) == 0 &&
          CJ_SOCKET_BufferRecvFrom(NULL, 0, 1, 0, NULL, 0) == 0 && CJ_SOCKET_BufferSendto(NULL, 0, 1, 0, NULL, 0) == 0 &&
          CJ_SOCKET_BufferRCopy(NULL, "x", 1, 1) == 0 && CJ_SOCKET_BufferWCopy(NULL, "x", 1, 1) == 0,
          "a NULL buffer is refused");
}

static void run_case(unsigned c)
{
    switch (c) {
        case 0: run_init(); break;
        case 1: run_malloc(); break;
        case 2: run_io(); break;
        case 3: run_copy(); break;
        default: run_close(); break;
    }
}

int main(void)
{
#ifdef __CPROVER__
    run_case(CBMC_CASE);
#else
    enum { ROUNDS = 150000 };
    for (int i = 1; i <= ROUNDS; i++) {
        reseed(i);
        run_case((unsigned)i % 5);
    }
    printf("harness_socket_buffer: PASS (%d rounds)\n", ROUNDS);
#endif
    return 0;
}
