/*
 * Direct-source harness: stdlib/libs/std/process/native/process_ffi_unix.c
 *
 * Every syscall is interposed: a descriptor table with open-file identities replaces the kernel's, fork never forks
 * and execvp is where the child-side contract is checked. No process, signal or real descriptor is ever touched.
 * One fault is injected per scenario (allocation, pipe, fcntl, close, fork, chdir, sigprocmask, exec error byte).
 *
 * Checked: parent leaves exactly the returned pipe ends open and never closes a borrowed or closed descriptor;
 * the child reaches exec with 0/1/2 mapped to the requested open files, everything else closed, and the
 * close-on-exec error pipe alive; every child failure is reported on that pipe.
 *
 * Fences around real defects (lifted by -DFIND_*):
 *   FIND_ENV_STRDUP_LEAK  strdup in GetCurrentProcessEnvironment does not fail (:1091)
 *   FIND_ERRNO_CLOBBER    strdup in GetErrMessage does not fail before errCode = errno (CJ_OS_StartProcess)
 *   FIND_WRITE_EINTR      write is not interrupted by a signal in CJ_OS_FileWrite (:176)
 *   FIND_KEEPFD_LISTED    with an error pipe born on 0/1/2 (closed stdio) and an exact fd list, close_range works (:713)
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <pwd.h>
#include <signal.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>
#include "posix_net_proc_common.h"

#ifdef __CPROVER__
enum { FDS = 14 };
#else
enum { FDS = 330 };
#endif
enum { F_NONE, F_ALLOC, F_PIPE, F_FCNTL, F_CLOSE, F_FORK, F_CHILD, F_ARGNULL, F_SIGMASK, F_CHDIR, F_DUP, FAULTS };

static int g_obj[FDS]; /* identity of the open file, 0 = closed */
static bool g_cx[FDS]; /* FD_CLOEXEC */
static int g_ids, g_fault, g_k, g_eintr;
static bool g_child, g_enosys;
static int g_pipes, g_closes, g_dups;
static int g_reported, g_reported_on;
static int g_range_mode, g_dir_mode, g_lim_mode;
static bool g_masked, g_cwd, g_exec;
static int g_err_obj;            /* identity of the exec error pipe's write end */
static int g_want[3];            /* identities expected on 0/1/2 at exec */
static char** g_want_env;
char** g_environ;                /* stands in for environ */

static int new_fd(int from, int obj, bool cx)
{
    for (int i = from; i < FDS; i++) {
        if (g_obj[i] == 0) {
            g_obj[i] = obj;
            g_cx[i] = cx;
            return i;
        }
    }
    VERIFY_ASSERT_MSG(0, "descriptor model is large enough");
    return -1;
}

static bool is_open(int fd) { return fd >= 0 && fd < FDS && g_obj[fd] != 0; }

static int h_close(int fd)
{
    if (!is_open(fd)) {
        VERIFY_ASSERT_MSG(g_child, "the parent never closes a descriptor it does not own");
        errno = EBADF;
        return -1;
    }
    g_closes++;
    if (g_fault == F_CLOSE && g_closes == g_k) {
        errno = EIO;
#ifndef NEGATIVE_CONTROL_FD
        g_obj[fd] = 0; /* Linux releases the descriptor even when close reports an error */
#endif
        return -1;
    }
    g_obj[fd] = 0;
    return 0;
}

static int make_pipe(int* p, bool cx)
{
    if (g_fault == F_PIPE && ++g_pipes == g_k) {
        errno = EMFILE;
        return -1;
    }
    p[0] = new_fd(0, ++g_ids, cx);
    p[1] = new_fd(0, ++g_ids, cx);
    return 0;
}

static int h_pipe2(int* p, int flags)
{
    VERIFY_ASSERT(flags == O_CLOEXEC);
    if (g_enosys) {
        errno = ENOSYS;
        return -1;
    }
    return make_pipe(p, true);
}

static int h_pipe(int* p) { return make_pipe(p, false); }

static int h_fcntl(const int* a)
{
    if (!is_open(a[0])) {
        errno = EBADF;
        return -1;
    }
    if (a[1] == F_DUPFD_CLOEXEC) {
        if (g_fault == F_DUP && ++g_dups == g_k) {
            errno = EMFILE;
            return -1;
        }
        return new_fd(a[2], g_obj[a[0]], true);
    }
    /* Linux never reports EINTR for F_SETFD/F_GETFD; it is injected only where SetFdCloexec has a retry loop. */
    if (g_eintr > 0 && !g_child) {
        g_eintr--;
        errno = EINTR;
        return -1;
    }
    if (g_fault == F_FCNTL && a[1] == F_SETFD) {
        errno = EIO;
        return -1;
    }
    if (a[1] == F_GETFD) {
        return g_cx[a[0]] ? FD_CLOEXEC : 0;
    }
    VERIFY_ASSERT(a[1] == F_SETFD);
    g_cx[a[0]] = (a[2] & FD_CLOEXEC) != 0;
    return 0;
}

static int h_dup2(int from, int to)
{
    VERIFY_ASSERT_MSG(is_open(from) && to >= 0 && to < 3 && from != to, "dup2 source is a live descriptor");
    if (g_fault == F_DUP && ++g_dups == g_k) {
        errno = EBUSY;
        return -1;
    }
    g_obj[to] = g_obj[from];
    g_cx[to] = false;
    return to;
}

/* FileRead/FileWrite and the error byte */
static int g_depth, g_partial, g_io_fail;
static bool g_hooks;
static const char* g_io;
static size_t g_io_done, g_io_len;
static uint8_t g_child_code;

static ssize_t h_read(int fd, void* buf, size_t n)
{
    VERIFY_ASSERT(is_open(fd));
    if (g_eintr > 0) {
        g_eintr--;
        errno = EINTR;
        return -1;
    }
    if (g_child_code == 0 || n == 0) {
        return 0;
    }
    *(uint8_t*)buf = g_child_code;
    return 1;
}

static ssize_t h_write(int fd, const void* buf, size_t n)
{
    if (g_eintr > 0) {
        g_eintr--;
        errno = EINTR;
        return -1;
    }
    if (g_io == NULL) { /* child error byte */
        VERIFY_ASSERT_MSG(is_open(fd) && g_obj[fd] == g_err_obj && n == 1, "error byte goes to the error pipe");
        g_reported = *(const unsigned char*)buf;
        g_reported_on = g_obj[fd];
        return 1;
    }
    VERIFY_ASSERT_MSG(buf == g_io + g_io_done && n == g_io_len - g_io_done, "write resumes where it stopped");
    VERIFY_ASSERT_MSG(g_depth == (g_hooks ? 1 : 0), "blocking region is entered around write");
    if (g_io_fail) {
        errno = EPIPE;
        return choose(2) ? -1 : 0;
    }
    size_t k = g_partial ? 1 + choose((unsigned)n) : n;
    g_io_done += k;
    return (ssize_t)k;
}

static int h_fork(void)
{
    if (g_fault == F_FORK) {
        errno = EAGAIN;
        return -1;
    }
    return 77; /* parent side only: the child side is driven through ChildProcess */
}

static _Noreturn void h_exit(int code)
{
    VERIFY_ASSERT_MSG(0, "no child in this model");
    abort();
}

static int h_execvp(const char* file, char* const* argv)
{
    VERIFY_ASSERT_MSG(g_masked && g_cwd, "signals unblocked and directory changed before exec");
    VERIFY_ASSERT_MSG(g_want_env == NULL || g_environ == g_want_env, "requested environment is installed");
    for (int i = 0; i < 3; i++) {
        VERIFY_ASSERT_MSG(g_obj[i] == g_want[i], "standard stream refers to the requested open file");
        VERIFY_ASSERT_MSG(g_obj[i] == 0 || !g_cx[i], "standard stream survives exec");
    }
    int alive = 0;
    for (int i = 3; i < FDS; i++) {
        if (g_obj[i] == g_err_obj) {
            alive++;
            VERIFY_ASSERT_MSG(g_cx[i], "error pipe closes itself on a successful exec");
        } else {
            VERIFY_ASSERT_MSG(g_obj[i] == 0, "no inherited descriptor leaks into the new program");
        }
    }
    VERIFY_ASSERT_MSG(alive == 1, "error pipe is alive at exec");
    g_exec = true;
    errno = ENOENT;
    return -1;
}

static long h_close_range(unsigned lo, unsigned hi)
{
    VERIFY_ASSERT_MSG(lo > 2 && lo <= hi, "close_range never touches the standard streams");
    if (g_range_mode > 0) {
        if (g_range_mode == 1 || hi == UINT_MAX) {
            errno = ENOSYS;
            return -1;
        }
    }
    for (unsigned i = lo; i < FDS && i <= hi; i++) {
        g_obj[i] = 0;
    }
    return 0;
}

static struct { int fd, pos; struct dirent ent; } g_dir;

static DIR* h_opendir(const char* name)
{
    if (g_dir_mode == 1) {
        errno = EMFILE;
        return NULL;
    }
    g_dir.fd = new_fd(0, ++g_ids, true);
    g_dir.pos = -2;
    return (DIR*)&g_dir;
}

static struct dirent* h_readdir(DIR* d)
{
    if (g_dir_mode == 2 && g_dir.pos >= 5) {
        errno = EIO;
        return NULL;
    }
    if (g_dir.pos < 0) {
        g_dir.pos++;
        g_dir.ent.d_name[0] = '.';
        return &g_dir.ent;
    }
    while (g_dir.pos < FDS && g_obj[g_dir.pos] == 0) {
        g_dir.pos++;
    }
    if (g_dir.pos == FDS) {
        return NULL;
    }
    g_dir.ent.d_name[0] = '7'; /* the number itself travels through h_strtol */
    g_dir.pos++;
    return &g_dir.ent;
}

static long h_strtol(const char* s) { return g_dir.pos - 1; }
static int h_closedir(DIR* d) { return h_close(g_dir.fd); }

static int h_getrlimit(struct rlimit* lim)
{
    lim->rlim_cur = 8;
    lim->rlim_max = g_lim_mode == 0 ? FDS - 1 : RLIM_INFINITY;
    return g_lim_mode == 2 ? -1 : 0;
}

static long h_sysconf(void) { return FDS - 1; }

static int h_chdir(void)
{
    if (g_fault == F_CHDIR) {
        errno = ENOENT;
        return -1;
    }
    g_cwd = true;
    return 0;
}

static int h_sigprocmask(void)
{
    if (g_fault == F_SIGMASK) {
        errno = EINVAL;
        return -1;
    }
    g_masked = true;
    return 0;
}

static char* h_strerror(int e)
{
#ifdef FIND_ERRNO_CLOBBER
    g_fail_at = g_alloc_n + 1;
#endif
    return "err";
}

static size_t h_strnlen(const char* s, size_t cap)
{
    size_t n = 0;
    while (n < cap && s[n] != '\0') {
        n++;
    }
    return n;
}

static int g_status, g_wait_ret, g_wait_err;
static int h_waitpid(int pid, int* status, int flags)
{
    VERIFY_ASSERT(pid == 77 && g_depth == (g_hooks && flags == 0 ? 1 : 0));
    if (g_eintr > 0) {
        g_eintr--;
        errno = EINTR;
        return -1;
    }
    if (g_wait_ret < 0) {
        errno = g_wait_err;
    } else if (g_wait_ret > 0) {
        *status = g_status;
    }
    return g_wait_ret;
}

static int h_fflush(void) { return 0; }
static bool enter_hook(void) { g_depth++; return true; }
static void exit_hook(void) { g_depth--; errno = 9999; /* thread migration trashes errno */ }

#define malloc h_malloc
#define calloc h_calloc
#define strdup h_strdup
#define free h_free
#define environ g_environ
#define close h_close
#define pipe2 h_pipe2
#define pipe h_pipe
#define fcntl(...) h_fcntl((const int[4]){__VA_ARGS__})
#define dup2 h_dup2
#define read h_read
#define write h_write
#define fork h_fork
#define _exit h_exit
#define execvp h_execvp
#define syscall(n, lo, hi, fl) h_close_range(lo, hi)
#define opendir h_opendir
#define readdir h_readdir
#define closedir h_closedir
#define strtol(s, e, b) h_strtol(s)
#define getrlimit(r, l) h_getrlimit(l)
#define sysconf(n) h_sysconf()
#define chdir(d) h_chdir()
#define sigemptyset(s) ((void)(s), 0)
#define sigprocmask(h, s, o) h_sigprocmask()
#define strerror h_strerror
#define strnlen h_strnlen
#define waitpid h_waitpid
#define kill(p, s) ((p) == 77 && ((s) == SIGKILL || (s) == SIGTERM) ? (s) : -1)
#define fflush(f) h_fflush()
#define getpid() 42
#define getuid() 0
#define getpwuid(u) NULL
#define CJ_MRT_EnterBlockingSyscall (*g_enter)
#define CJ_MRT_ExitBlockingSyscall (*g_leave)
#include FFI_SRC
bool (*g_enter)(void);
void (*g_leave)(void);

#ifdef __CPROVER__
static void* h_calloc_struct(size_t bytes)
{
    VERIFY_ASSERT(bytes == sizeof(ProcessRtnData));
    ProcessRtnData* p = exact(sizeof(ProcessRtnData));
    *p = (ProcessRtnData){0};
    return p;
}
#undef malloc
#endif

static char g_a0[2] = "a", g_a1[2] = "b";
static char* g_args[3] = {g_a0, g_a1, NULL};

/* modes: 0 pipe, 1 inherit slot i, 2 borrowed file 5, 3 borrowed slot of another stream (2>&1 and friends) */
static void setup(ProcessStartInfo* info, const unsigned mode[3], unsigned closed)
{
    g_ids = 100;
    g_pipes = g_closes = g_dups = 0;
    g_child = g_masked = g_cwd = g_exec = false;
    g_reported = -1;
    g_reported_on = 0;
    g_io = NULL;
    g_eintr = FLAG(0);
    g_enosys = FLAG(1) || g_fault == F_FCNTL;
    g_hooks = FLAG(2);
    g_enter = g_hooks ? enter_hook : NULL;
    g_leave = g_hooks ? exit_hook : NULL;
    for (int i = 0; i < FDS; i++) {
        g_obj[i] = 0;
        g_cx[i] = false;
    }
    for (int i = 0; i < 3; i++) {
        g_obj[i] = closed >> i & 1 ? 0 : 1 + i;
    }
    g_obj[5] = 6;
    g_cx[5] = true;
#ifndef __CPROVER__
    int extra = choose(40) == 0 ? 250 + (int)choose(12) : (int)choose(6); /* around CJ_FD_LIST_CAP */
    for (int i = 0; i < extra; i++) {
        g_obj[7 + i] = 200 + i;
    }
#endif
    intptr_t fd[3];
    for (int i = 0; i < 3; i++) {
        int other = i == 2 ? 1 : i + 1;
        fd[i] = mode[i] == 1 ? i : mode[i] == 2 ? 5 : mode[i] == 3 && is_open(other) ? other : -1;
        g_want[i] = fd[i] >= 0 ? g_obj[fd[i]] : 0;
    }
    *info = (ProcessStartInfo){g_a0, g_args, 2, g_a1, FLAG(3) ? g_args + 1 : NULL, 1, fd[0], fd[1], fd[2]};
}

static void run_parent(const unsigned mode[3], unsigned closed)
{
    ProcessStartInfo info;
    int before[FDS];
    char* holes[2] = {NULL, NULL};
    setup(&info, mode, closed);
    int npipes = (info.stdIn == -1) + (info.stdOut == -1) + (info.stdErr == -1);
#ifdef __CPROVER__
    g_dir_mode = 1; /* the plan is only consumed by the child side, proved separately */
    g_lim_mode = 0;
#else
    g_dir_mode = (int)choose(3);
    g_lim_mode = (int)choose(3);
#endif
    g_child_code = g_fault == F_CHILD ? 1 + (uint8_t)choose(133) : 0;
    if (g_fault == F_ARGNULL) {
        info.arguments = holes;
    }
    if (g_dir_mode != 1 && g_fault == F_CLOSE) {
        g_closes = -1; /* closedir is not one of the counted closes */
    }
    for (int i = 0; i < FDS; i++) {
        before[i] = g_obj[i];
    }
    ProcessRtnData* r = CJ_OS_StartProcess(&info);
    /* The last allocation is always the message text: losing only that leaves errCode intact and the message NULL. */
    int want = g_fault == F_ALLOC && g_alloc_failed && g_alloc_n > g_fail_at ? ENOMEM
        : g_fault == F_PIPE && g_k <= npipes + 1    ? EMFILE
        : g_fault == F_FCNTL                        ? EIO
        : g_fault == F_CLOSE && g_k <= npipes       ? EIO
        : g_fault == F_FORK                         ? EAGAIN
        : g_fault == F_ARGNULL                      ? EINVAL
        : g_fault == F_CHILD                        ? g_child_code : 0;
    if (r != NULL) {
        VERIFY_ASSERT_MSG(r->errCode == want, "errCode is the errno of the step that failed");
        int fds[3] = {(int)r->stdIn, (int)r->stdOut, (int)r->stdErr};
        bool pipe_mode[3] = {info.stdIn == -1, info.stdOut == -1, info.stdErr == -1};
        for (int i = 0; i < 3; i++) {
            VERIFY_ASSERT_MSG((fds[i] != -1) == (want == 0 && pipe_mode[i]), "pipe ends are returned only on success");
            if (fds[i] != -1) {
                VERIFY_ASSERT(is_open(fds[i]) && g_cx[fds[i]] && before[fds[i]] == 0);
                g_obj[fds[i]] = 0;
            }
        }
        bool forked = want == 0 || g_fault == F_CLOSE || g_fault == F_CHILD;
        VERIFY_ASSERT_MSG(r->pid == (forked ? 77 : -1), "a started child is always reported");
        CJ_OS_FreeProcessRtnData(r);
    } else {
        VERIFY_ASSERT(g_alloc_failed);
    }
    for (int i = 0; i < FDS; i++) {
        VERIFY_ASSERT_MSG(g_obj[i] == before[i], "descriptor balance in the parent");
    }
    VERIFY_ASSERT_MSG(g_heap_live == 0, "heap balance");
}

static void run_child(const unsigned mode[3], unsigned closed)
{
    ProcessStartInfo info;
    int filedes[STD_COUNT][WR_COUNT];
    int error[WR_COUNT];
    setup(&info, mode, closed);
#ifdef __CPROVER__
    g_range_mode = g_k % 3;
    g_dir_mode = g_k / 3 % 3;
    g_lim_mode = 0;
#else
    g_range_mode = (int)choose(3);
    g_dir_mode = (int)choose(3);
    g_lim_mode = (int)choose(3);
#endif
    bool gone[STD_COUNT] = {info.stdIn == 0 && !is_open(0), info.stdOut == 1 && !is_open(1),
        info.stdErr == 2 && !is_open(2)};
    int fault = g_fault;
    g_fault = F_NONE;
    VERIFY_ASSERT(InitFiledes(&info, filedes) == 0 && CreatePipeCloexec(error) == 0);
    g_err_obj = g_obj[error[WRITE]];
    for (int i = 0; i < 3; i++) {
        bool is_pipe = (i == 0 ? info.stdIn : i == 1 ? info.stdOut : info.stdErr) == -1;
        g_want[i] = gone[i] ? 0 : is_pipe ? g_obj[filedes[i][i == 0 ? READ : WRITE]] : g_want[i];
    }
    FdCleanupPlan plan;
    CollectInheritedFds(&plan, error[WRITE]);
    VERIFY_ASSERT(plan.fdCount <= CJ_FD_LIST_CAP && plan.ceiling == FDS - 1);
#ifndef FIND_KEEPFD_LISTED
    if (error[WRITE] < 3 && plan.hasExactList) {
        g_range_mode = 0; /* Redirect moves the error pipe onto a listed number and the list sweep closes it */
    }
#endif
    g_fault = fault;
    g_closes = g_dups = 0;
    g_child = true;
    g_want_env = info.environment;
    char** saved = environ;
    ChildProcess(&info, g_args, info.environment, filedes, error, WR_COUNT, gone, &plan);
    VERIFY_ASSERT_MSG(g_reported > 0 && g_reported_on == g_err_obj, "a child that returns has reported why");
    VERIFY_ASSERT(environ == saved && (g_exec || g_fault != F_NONE));
}

static void run_io(size_t n)
{
    char* buf = exact(n);
#ifndef __CPROVER__
    memset(buf, 'x', n);
#endif
    const unsigned mode[3] = {1, 1, 1};
    ProcessStartInfo info;
    g_fault = F_NONE;
    setup(&info, mode, 0);
    g_depth = 0;
    g_io = buf;
    g_io_done = 0;
    g_io_len = n;
    g_partial = (int)choose(2);
    g_io_fail = choose(4) == 0;
#ifndef FIND_WRITE_EINTR
    g_eintr = 0;
#endif
    bool ok = CJ_OS_FileWrite(5, buf, n);
    VERIFY_ASSERT_MSG(ok == (n == 0 || !g_io_fail), "a retryable interruption is not a write failure");
    VERIFY_ASSERT(!ok || g_io_done == n);
    g_child_code = (uint8_t)choose(3);
    g_eintr = (int)choose(2);
    int interrupted = g_eintr;
    int64_t got = CJ_OS_FileRead(5, buf, n);
    VERIFY_ASSERT(got == (interrupted ? -1 : (g_child_code != 0 && n != 0)) && g_depth == 0);
    VERIFY_ASSERT_MSG(!interrupted || errno == EINTR, "errno survives leaving the blocking region");
    raw_free(buf);

    g_eintr = (int)choose(3);
    g_wait_ret = (int)choose(3) - 1;
    g_wait_ret = g_wait_ret > 0 ? 77 : g_wait_ret;
    g_wait_err = choose(2) ? ECHILD : EINVAL;
    unsigned v = choose(256);
    bool exited = choose(2);
    g_status = exited ? (int)(v << 8) : (int)(1 + v % 126);
    int64_t code = -5;
    interrupted = g_eintr;
    int32_t polled = CJ_OS_WaitSubProcessExitNonBlocking(77, &code);
    VERIFY_ASSERT(polled == (interrupted ? 0 : g_wait_ret == 77 ? 1 : g_wait_ret));
    VERIFY_ASSERT(code == (polled == 1 ? (int64_t)(exited ? v : 1 + v % 126) : -5));
    g_wait_ret = g_wait_ret == 0 ? 77 : g_wait_ret; /* a blocking wait never returns 0 */
    int64_t w = CJ_OS_WaitSubProcessExit(77);
    VERIFY_ASSERT(w == (g_wait_ret < 0 ? -1 : (int64_t)(exited ? v : 1 + v % 126)) && g_depth == 0);
    VERIFY_ASSERT(CJ_OS_WaitSubProcessExit(0) == -1 && CJ_OS_WaitSubProcessExitNonBlocking(-1, &code) == -1);
    VERIFY_ASSERT(CJ_OS_Terminate(77, true) == SIGKILL && CJ_OS_Terminate(77, false) == SIGTERM);
    VERIFY_ASSERT(CJ_OS_HomeDir() == NULL && CJ_OS_GetCurrentPid() == 42);
}

static void run_copy(void)
{
    char* src[3] = {g_a0, FLAG(0) ? g_a1 : NULL, NULL};
    size_t n = (size_t)(FLAG(1) + FLAG(2));
    char** r = CopyTwoDimensionalArray(FLAG(3) ? src : NULL, n);
    VERIFY_ASSERT(r == NULL || (!g_alloc_failed && r[n] == NULL && (n == 0 || (r[0] != src[0] && r[0][0] == 'a'))));
    FreeTwoDimensionalArray(r);
    VERIFY_ASSERT_MSG(CopyTwoDimensionalArray(src, SIZE_MAX) == NULL && errno == EINVAL, "size + 1 does not wrap");
    VERIFY_ASSERT_MSG(g_heap_live == 0, "heap balance");

    environ = g_args;
#ifndef FIND_ENV_STRDUP_LEAK
    if (g_fail_at > g_alloc_n + 1) {
        g_fail_at = 0; /* only the calloc may fail */
    }
#endif
    int first = g_alloc_n + 1;
    char** env = GetCurrentProcessEnvironment(42);
    VERIFY_ASSERT((env == NULL) == (g_alloc_failed && g_fail_at == first) || g_fail_at > first);
    FreeTwoDimensionalArray(env);
    VERIFY_ASSERT_MSG(g_heap_live == 0, "environment copy is released completely");
    VERIFY_ASSERT(GetCurrentProcessEnvironment(43) == NULL);
}

static void pick_fault(bool child)
{
    static const int parent_faults[] = {F_NONE, F_ALLOC, F_PIPE, F_FCNTL, F_CLOSE, F_FORK, F_CHILD, F_ARGNULL};
    static const int child_faults[] = {F_NONE, F_CLOSE, F_SIGMASK, F_CHDIR, F_DUP, F_FCNTL};
#ifdef __CPROVER__
    g_fault = child ? child_faults[CBMC_SHAPE >> 9 & 7] : parent_faults[CBMC_SHAPE >> 9 & 7];
    g_k = CBMC_SHAPE >> 12 & 15;
#else
    g_fault = child ? child_faults[choose(6)] : parent_faults[choose(8)];
    g_k = 1 + (int)choose(6);
#endif
    heap_reset(!child && g_fault == F_ALLOC ? g_k : 0);
}

int main(void)
{
#ifdef __CPROVER__
    /* CBMC_SHAPE = k * 4096 + fault index * 512 + closed-stdio mask * 64 + stdin/stdout/stderr modes in base 4;
     * k selects the failing step, and in the child also the close_range / fd-list strategy. */
    const unsigned mode[3] = {CBMC_SHAPE & 3, CBMC_SHAPE >> 2 & 3, CBMC_SHAPE >> 4 & 3};
    switch (CBMC_CASE) {
        case 0: pick_fault(false); run_parent(mode, CBMC_SHAPE >> 6 & 7); break;
        case 1: pick_fault(true); run_child(mode, CBMC_SHAPE >> 6 & 7); break;
        case 2: run_io(CBMC_SHAPE); break;
        default: heap_reset(CBMC_SHAPE & 15); run_copy(); break;
    }
#else
    enum { ROUNDS = 60000 };
    ProcessStartInfo* si = CJ_OS_CreateProcessStartInfo();
    CJ_OS_FreeProcessStartInfo(si);
    CJ_OS_FreeProcessRtnData(NULL);
    for (int i = 1; i <= ROUNDS; i++) {
        reseed(i);
        unsigned mode[3] = {choose(4), choose(4), choose(4)};
        unsigned closed = choose(2) ? choose(8) : 0;
        pick_fault(false);
        run_parent(mode, closed);
        pick_fault(true);
        run_child(mode, closed);
        run_io(choose(20));
        heap_reset((int)choose(8));
        run_copy();
    }
    printf("harness_process_ffi_unix: PASS (%d rounds)\n", ROUNDS);
#endif
    return 0;
}
