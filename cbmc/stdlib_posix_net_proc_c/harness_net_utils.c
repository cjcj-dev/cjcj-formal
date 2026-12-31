/*
 * Direct-source harness: stdlib/libs/std/net/native/utils.c
 *
 * The file is included twice so both strerror_r contracts (GNU: returns a pointer, POSIX: returns a code) are the
 * production text. The weak runtime entry netSockWritevNonBlock is turned into a harness-owned function pointer:
 * NULL selects the sendmsg fallback, non-NULL the runtime path, in both CBMC and native builds.
 *
 * Environment contract assumed: sendmsg returns at most MAX_RW_COUNT (0x7ffff000) bytes, so the (int32_t) cast of its
 * result is lossless. No production defect was found in this file, hence no FIND_* probe.
 */
#define _GNU_SOURCE
#include <netdb.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <sys/uio.h>
#include "posix_net_proc_common.h"

#ifdef __CPROVER__
static void* h_calloc_struct(size_t bytes) { (void)bytes; return NULL; } /* this file never calls calloc */
#endif

enum { ERRBUF = 200, MSG_CAP = 260 };
static char g_msg[MSG_CAP];  /* the C library's static message */
static size_t g_msg_len;
static int g_mode;           /* strerror_r behaviour */
static int g_code;

static void fill_msg(char* out, size_t cap)
{
    size_t n = g_msg_len < cap ? g_msg_len : cap - 1;
    for (size_t i = 0; i < n; i++) {
        out[i] = g_msg[i];
    }
    out[n] = '\0';
}

static char* h_strerror_gnu(int n, char* buf, size_t cap)
{
    VERIFY_ASSERT(n == g_code && cap == ERRBUF);
    if (g_mode == 0) {
        return g_msg; /* static string, buf untouched */
    }
    if (g_mode == 1) {
        fill_msg(buf, cap);
        return buf;
    }
    return NULL;
}

static int h_strerror_posix(int n, char* buf, size_t cap)
{
    VERIFY_ASSERT(n == g_code && cap == ERRBUF);
    if (g_mode == 0) {
        fill_msg(buf, cap);
        return g_msg_len < cap ? 0 : ERANGE;
    }
    return EINVAL;
}

/* sendmsg model */
static const uint8_t* g_first;
static const uint8_t* g_second;
static uint32_t g_len1, g_len2;
static int g_eintr, g_calls, g_hook_calls, g_send_errno;
static ssize_t g_sent;

static ssize_t h_sendmsg(int fd, const struct msghdr* msg, int flags)
{
    g_calls++;
    VERIFY_ASSERT(fd == 9 && flags == (MSG_DONTWAIT | MSG_NOSIGNAL));
    VERIFY_ASSERT_MSG(msg->msg_iovlen == 2 && msg->msg_name == NULL && msg->msg_control == NULL, "message header");
    VERIFY_ASSERT_MSG(msg->msg_iov[0].iov_base == g_first && msg->msg_iov[0].iov_len == g_len1, "first span");
    VERIFY_ASSERT_MSG(msg->msg_iov[1].iov_base == g_second && msg->msg_iov[1].iov_len == g_len2, "second span");
    if (g_eintr > 0) {
        g_eintr--;
        errno = EINTR;
        return -1;
    }
    if (g_send_errno != 0) {
        errno = g_send_errno;
        return -1;
    }
    return g_sent;
}

static int32_t rt_writev(int32_t fd, uint64_t first, uint32_t len1, uint64_t second, uint32_t len2)
{
    g_hook_calls++;
    VERIFY_ASSERT(fd == 9 && len1 == g_len1 && len2 == g_len2);
    VERIFY_ASSERT(first == (uintptr_t)g_first && second == (uintptr_t)g_second);
    return (int32_t)g_sent;
}

#define malloc h_malloc
#define free h_free
#define sendmsg h_sendmsg
#define netSockWritevNonBlock (*g_rt_hook)

#define strerror_r h_strerror_gnu
#include UTILS_SRC
#undef strerror_r

#undef _GNU_SOURCE
#define strerror_r h_strerror_posix
#define CJ_SOCKET_GetErrMessage Posix_GetErrMessage
#define CJ_SOCKET_GetAddrFromAddrinfo Posix_GetAddr
#define CJ_SOCKET_WritevNonBlock Posix_WritevNonBlock
#include UTILS_SRC
#undef CJ_SOCKET_GetErrMessage
#undef CJ_SOCKET_GetAddrFromAddrinfo
#undef CJ_SOCKET_WritevNonBlock
#undef strerror_r
#undef malloc
#undef free

int32_t (*g_rt_hook)(int32_t, uint64_t, uint32_t, uint64_t, uint32_t); /* the object both declarations refer to */

static void check_message(char* r, int expect, size_t want)
{
    VERIFY_ASSERT_MSG((r != NULL) == expect, "NULL exactly when allocation or strerror_r failed");
    if (r != NULL) {
        size_t i = choose((unsigned)want + 1);
        VERIFY_ASSERT_MSG(r[want] == '\0', "message is terminated inside the 200-byte buffer");
        VERIFY_ASSERT(i == want || r[i] == g_msg[i]);
        h_free(r); /* the caller always owns the result, even for a static message */
    }
    VERIFY_ASSERT_MSG(g_heap_live == 0, "heap balance");
}

static void run_message(unsigned posix)
{
    static const size_t lens[] = {0, 1, 50, 198, 199, 200, 201, 259};
#ifdef __CPROVER__
    g_msg_len = lens[CBMC_SHAPE];
#else
    g_msg_len = choose(2) ? lens[choose(8)] : choose(MSG_CAP);
#endif
    for (size_t i = 0; i < g_msg_len; i++) {
        g_msg[i] = (char)(1 + i % 120);
    }
    g_msg[g_msg_len] = '\0';
    size_t want = g_msg_len < ERRBUF ? g_msg_len : ERRBUF - 1;
    g_code = (int)choose(200) - 20;
    heap_reset((int)choose(2));
    if (posix) {
        g_mode = (int)choose(2);
        char* r = Posix_GetErrMessage(g_code);
        check_message(r, !g_alloc_failed && g_mode == 0 && g_msg_len < ERRBUF, want);
    } else {
        g_mode = (int)choose(3);
        char* r = CJ_SOCKET_GetErrMessage(g_code);
        check_message(r, !g_alloc_failed && g_mode != 2, want);
    }
}

static void run_writev(unsigned variant)
{
    static const int errs[] = {0, EAGAIN, EPIPE, ECONNRESET, ENOBUFS};
    uint8_t a, b;
    g_first = &a;
    g_second = &b;
    g_len1 = choose(UINT32_MAX);
    g_len2 = choose(UINT32_MAX);
    uint64_t total = (uint64_t)g_len1 + g_len2;
    uint64_t cap = total < 0x7ffff000u ? total : 0x7ffff000u;
    g_sent = (ssize_t)choose((unsigned)cap + 1);
    g_eintr = (int)choose(4);
    g_send_errno = errs[choose(5)];
    g_calls = g_hook_calls = 0;
    int hook = (int)choose(2);
    g_rt_hook = hook ? rt_writev : NULL;
    int retries = g_eintr;
    int32_t error = 0;
    int32_t n = variant ? Posix_WritevNonBlock(9, g_first, g_len1, g_second, g_len2, &error)
                        : CJ_SOCKET_WritevNonBlock(9, g_first, g_len1, g_second, g_len2, &error);
    if (hook) {
        VERIFY_ASSERT_MSG(g_hook_calls == 1 && g_calls == 0 && n == g_sent && error == 0, "runtime entry preferred");
    } else {
        VERIFY_ASSERT_MSG(g_hook_calls == 0 && g_calls == retries + 1, "EINTR is retried, nothing else is");
        VERIFY_ASSERT_MSG(error == g_send_errno, "errno is handed to the caller, never EINTR");
        VERIFY_ASSERT(n == (g_send_errno != 0 ? -1 : (int32_t)g_sent));
    }
}

static void run_addr(void)
{
    struct sockaddr sa;
    struct addrinfo info = {.ai_addr = choose(2) ? &sa : NULL};
    VERIFY_ASSERT(CJ_SOCKET_GetAddrFromAddrinfo(&info) == info.ai_addr);
}

static void run_case(unsigned c)
{
    switch (c) {
        case 0: run_message(0); break;
        case 1: run_message(1); break;
        case 2: run_writev(CBMC_SHAPE); break;
        default: run_addr(); break;
    }
}

int main(void)
{
#ifdef __CPROVER__
    run_case(CBMC_CASE);
#else
    enum { ROUNDS = 200000 };
    for (int i = 1; i <= ROUNDS; i++) {
        reseed(i);
        run_case((unsigned)i & 3);
        run_writev(1);
    }
    printf("harness_net_utils: PASS (%d rounds)\n", ROUNDS);
#endif
    return 0;
}
