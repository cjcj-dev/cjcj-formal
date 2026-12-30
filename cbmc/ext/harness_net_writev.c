/*
 * Direct-source harness: stdlib/libs/std/net/native/utils.c
 *   CJ_SOCKET_WritevNonBlock, CJ_SOCKET_GetAddrFromAddrinfo
 *
 * Built twice: the sendmsg fallback (weak rt_net symbol absent), and with
 * -DEXT_WITH_RT_NET, where the harness supplies the rt_net entry point.
 *
 *   1. sendmsg gets exactly the two caller spans, DONTWAIT|NOSIGNAL, no name/control.
 *   2. EINTR is retried and never reported; any other errno goes to *error.
 *   3. On success the byte count is returned and *error is untouched.
 *   4. With rt_net present, arguments and result are forwarded unchanged.
 *   5. GetAddrFromAddrinfo returns ai_addr with family, port and address intact.
 *
 * NEGATIVE_CONTROL: truncated buffer. len2 is one larger than the second span.
 */
#include "cbmc_common.h"
#include <errno.h>
#include <netdb.h>
#include <netinet/in.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <sys/uio.h>
#ifndef __CPROVER__
#include <unistd.h>
#endif

static bool g_real;
static const void* g_first;
static const void* g_second;
static uint32_t g_len1;
static uint32_t g_len2;
static int g_eintr;
static int g_errno;
static ssize_t g_result;
static int g_calls;
static volatile uint8_t g_sink;

static void touch(const void* p, size_t n)
{
    for (size_t i = 0; i < n; i++) {
        g_sink = ((const uint8_t*)p)[i];
    }
}

static ssize_t h_sendmsg(int fd, const struct msghdr* msg, int flags)
{
#ifndef __CPROVER__
    if (g_real) {
        return sendmsg(fd, msg, flags);
    }
#endif
    g_calls++;
    VERIFY_ASSERT(fd == 7);
    VERIFY_ASSERT_MSG(flags == (MSG_DONTWAIT | MSG_NOSIGNAL), "never blocks, never raises SIGPIPE");
    VERIFY_ASSERT(msg->msg_iovlen == 2);
    VERIFY_ASSERT(msg->msg_name == NULL && msg->msg_namelen == 0);
    VERIFY_ASSERT(msg->msg_control == NULL && msg->msg_controllen == 0);
    VERIFY_ASSERT(msg->msg_iov[0].iov_base == g_first && msg->msg_iov[0].iov_len == g_len1);
    VERIFY_ASSERT(msg->msg_iov[1].iov_base == g_second && msg->msg_iov[1].iov_len == g_len2);
    touch(msg->msg_iov[0].iov_base, msg->msg_iov[0].iov_len);
    touch(msg->msg_iov[1].iov_base, msg->msg_iov[1].iov_len);
    if (g_calls <= g_eintr) {
        errno = EINTR;
        return -1;
    }
    if (g_result < 0) {
        errno = g_errno;
    }
    return g_result;
}

#if defined(__CPROVER__) && !defined(EXT_WITH_RT_NET)
/* CBMC gives every function a non-NULL address, so model the absent weak symbol
 * as a NULL function pointer. The real declaration below then declares it. */
#define netSockWritevNonBlock (*g_rt_entry)
#endif
#define sendmsg h_sendmsg
#include EXT_NET_UTILS_C
#undef sendmsg
#if defined(__CPROVER__) && !defined(EXT_WITH_RT_NET)
#undef netSockWritevNonBlock
int32_t (*g_rt_entry)(int32_t, uint64_t, uint32_t, uint64_t, uint32_t) = NULL;
#endif

#ifdef EXT_WITH_RT_NET
int32_t netSockWritevNonBlock(int32_t fd, uint64_t p1, uint32_t n1, uint64_t p2, uint32_t n2)
{
    g_calls++;
    VERIFY_ASSERT(fd == 7);
    VERIFY_ASSERT(p1 == (uintptr_t)g_first && n1 == g_len1);
    VERIFY_ASSERT(p2 == (uintptr_t)g_second && n2 == g_len2);
    touch(g_first, n1);
    touch(g_second, n2);
    return (int32_t)g_result;
}
#endif

static void check_writev(uint32_t len1, uint32_t len2, int eintr, ssize_t result, int err)
{
    uint8_t* a = (uint8_t*)malloc(len1);
    uint8_t* b = (uint8_t*)malloc(len2);
    if (a != NULL && b != NULL) {
        for (uint32_t i = 0; i < len1; i++) {
            a[i] = 1;
        }
        for (uint32_t i = 0; i < len2; i++) {
            b[i] = 2;
        }
        g_first = a;
        g_second = b;
        g_len1 = len1;
        g_len2 = len2;
#ifdef NEGATIVE_CONTROL
        g_len2 = len2 + 1;
#endif
        g_eintr = eintr;
        g_result = result;
        g_errno = err;
        g_calls = 0;
        int32_t error = 12345;
        int32_t r = CJ_SOCKET_WritevNonBlock(7, a, g_len1, b, g_len2, &error);
        VERIFY_ASSERT_MSG(r == result, "result forwarded");
#ifdef EXT_WITH_RT_NET
        VERIFY_ASSERT_MSG(g_calls == 1 && error == 12345, "rt_net owns errno reporting");
#else
        VERIFY_ASSERT_MSG(g_calls == eintr + 1, "EINTR retried exactly");
        VERIFY_ASSERT_MSG(error == (result < 0 ? err : 12345), "errno saved only on failure");
#endif
    }
    free(a);
    free(b);
}

static void check_addrinfo(uint16_t port, uint32_t addr)
{
    struct sockaddr_in sin;
    memset(&sin, 0, sizeof(sin));
    sin.sin_family = AF_INET;
    sin.sin_port = htons(port);
    sin.sin_addr.s_addr = addr;
    struct addrinfo info;
    memset(&info, 0, sizeof(info));
    VERIFY_ASSERT(CJ_SOCKET_GetAddrFromAddrinfo(&info) == NULL);
    info.ai_addr = (struct sockaddr*)&sin;
    struct sockaddr* got = CJ_SOCKET_GetAddrFromAddrinfo(&info);
    VERIFY_ASSERT(got == (struct sockaddr*)&sin && got->sa_family == AF_INET);
    const struct sockaddr_in* in = (const struct sockaddr_in*)got;
    VERIFY_ASSERT(ntohs(in->sin_port) == port && in->sin_addr.s_addr == addr);
}

#ifdef __CPROVER__
int main(void)
{
    uint32_t len1 = nondet_uint();
    uint32_t len2 = nondet_uint();
    int eintr = nondet_int();
    int err = nondet_int();
    ssize_t result = nondet_i64();
    __CPROVER_assume(len1 <= 4 && len2 <= 4 && eintr >= 0 && eintr <= 3);
    __CPROVER_assume(result >= -1 && result <= (ssize_t)len1 + len2);
    __CPROVER_assume(err > 0 && err != EINTR);
    check_writev(len1, len2, eintr, result, err);
    check_addrinfo((uint16_t)nondet_uint(), nondet_uint());
    return 0;
}
#else
#ifndef EXT_WITH_RT_NET
static void check_real_socket(void)
{
    int sv[2];
    char got[16] = {0};
    int32_t error = 0;
    g_real = true;
    VERIFY_ASSERT(socketpair(AF_UNIX, SOCK_STREAM, 0, sv) == 0);
    VERIFY_ASSERT(CJ_SOCKET_WritevNonBlock(sv[0], "hello ", 6, "world", 5, &error) == 11 && error == 0);
    VERIFY_ASSERT(read(sv[1], got, sizeof(got)) == 11 && memcmp(got, "hello world", 11) == 0);
    VERIFY_ASSERT(CJ_SOCKET_WritevNonBlock(sv[0], NULL, 0, "x", 1, &error) == 1 && error == 0);
    static char big[65536];
    int32_t r;
    do {
        r = CJ_SOCKET_WritevNonBlock(sv[0], big, sizeof(big), big, sizeof(big), &error);
    } while (r >= 0);
    VERIFY_ASSERT_MSG(r == -1 && error == EAGAIN, "full socket reports EAGAIN");
    VERIFY_ASSERT(close(sv[1]) == 0);
    VERIFY_ASSERT(CJ_SOCKET_WritevNonBlock(sv[0], "x", 1, "y", 1, &error) == -1);
    VERIFY_ASSERT_MSG(error == EPIPE || error == ECONNRESET, "closed peer is an errno, not SIGPIPE");
    VERIFY_ASSERT(close(sv[0]) == 0);
    VERIFY_ASSERT(CJ_SOCKET_WritevNonBlock(sv[0], "x", 1, "y", 1, &error) == -1 && error == EBADF);
    g_real = false;
}
#endif

int main(void)
{
    static const uint32_t lens[] = {0, 1, 2, 63, 4096, 70000};
    static const int errs[] = {EAGAIN, EPIPE, EBADF, ENOBUFS};
    for (int i = 0; i < 6; i++) {
        for (int j = 0; j < 6; j++) {
            for (int e = 0; e < 4; e++) {
                check_writev(lens[i], lens[j], e, (ssize_t)lens[i] + lens[j], 0);
                check_writev(lens[i], lens[j], e, 0, 0);
                check_writev(lens[i], lens[j], e, -1, errs[e]);
            }
        }
    }
    /* MAX_RW_COUNT is the largest count Linux returns, so the int32_t cast is exact. */
    check_writev(1, 1, 0, 0x7ffff000, 0);
    for (unsigned port = 0; port <= 65535; port++) {
        check_addrinfo((uint16_t)port, 0x0100007Fu ^ port);
    }
#ifndef EXT_WITH_RT_NET
    check_real_socket();
    printf("net_writev: sendmsg fallback, real socketpair checked\n");
#else
    printf("net_writev: rt_net entry point forwarded\n");
#endif
    return 0;
}
#endif
