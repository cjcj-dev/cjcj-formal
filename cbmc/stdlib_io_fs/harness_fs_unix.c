/*
 * Direct-source harness: stdlib/libs/std/fs/native/file_system_unix.c
 *
 * Every syscall is interposed by a function-like macro before the production file is
 * included, so no real filesystem object is ever touched. Bounds: CBMC uses paths of at
 * most 4 bytes and MAX_PATH_LEN == 12, BUF_SIZE == 8 (re-defined after file_system.h; the source is
 * unmodified and only uses the macro symbolically). Recursive removal, rename and
 * directory handles are covered by the ASan+UBSan fuzz loop only, at the real 4096.
 *
 * Fences around real bugs (lifted by -DFIND_*):
 *   FIND_ERRMSG_LEAK      malloc(FsError) does not fail right after strerror_r succeeded
 *   FIND_SELF_COPY        copy destination is not the source inode
 *   FIND_DIRSIZE_OVERFLOW st_size is at most 2^40
 */
#include <assert.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <ftw.h>
#include <libgen.h>
#include <limits.h>
#include <stdarg.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>
#include "io_fs_common.h"

#ifdef __CPROVER__
#define P_CAP 4
#define DIRENTS 3
#else
#define P_CAP 4100
#define DIRENTS 40
#endif

static int g_errno;
static int g_fd_open[64];
static int g_fds;
static int g_eintr;
static int g_no_dirs;
static int g_alias;
static int g_src_destroyed;
static int g_errmsg_pending;
static size_t g_link_len;
static int g_reads;
static size_t g_bytes_read;
static size_t g_bytes_written;
static struct { int used; int fd; unsigned left; } g_dir[32];
static int g_dirs;
static struct dirent g_ent;

static int fail_with(void)
{
    static const int errs[] = {ENOENT, EACCES, EEXIST, EISDIR, ENOTEMPTY, ELOOP, EINVAL, EPERM, EIO, ENOTDIR};
    if (choose(3) != 0) {
        return 0;
    }
    g_errno = errs[choose(10)];
    return 1;
}

static void check_str(const char* s) { VERIFY_ASSERT(s != NULL && strlen(s) <= 2 * 4096); }

static void* h_malloc(size_t n)
{
    int fence = 0;
#ifndef FIND_ERRMSG_LEAK
    fence = g_errmsg_pending;
#endif
    g_errmsg_pending = 0;
    if (!fence && choose(8) == 0) {
        g_errno = ENOMEM;
        return NULL;
    }
    g_heap_live++;
    return raw_alloc(n);
}

static void* h_calloc(size_t n, size_t sz)
{
#ifdef NEGATIVE_CONTROL
    n -= 1; /* mutation: the "+ 1" for the terminating NUL is forgotten */
#endif
    if (choose(8) == 0) {
        g_errno = ENOMEM;
        return NULL;
    }
    void* p = calloc(n, sz);
#ifdef __CPROVER__
    __CPROVER_assume(p != NULL);
#endif
    g_heap_live++;
    return p;
}

static void* h_realloc(void* old, size_t n)
{
    if (choose(4) == 0) {
        g_errno = ENOMEM;
        return NULL;
    }
    return realloc(old, n);
}

static char* h_strdup(const char* s)
{
    size_t n = strlen(s) + 1;
    char* p = (char*)h_malloc(n);
    if (p != NULL) {
        memcpy(p, s, n);
    }
    return p;
}

static int new_fd(void)
{
    for (int i = 0; i < 4 + (P_CAP > 4 ? 60 : 0); i++) {
        if (!g_fd_open[i]) {
            g_fd_open[i] = 1;
            g_fds++;
            return i + 3;
        }
    }
    g_errno = EMFILE;
    return -1;
}

static int s_open(const char* p) { check_str(p); return fail_with() ? -1 : new_fd(); }
static int s_openat(int fd, const char* p) { (void)fd; return s_open(p); }
static void check_fd(int fd) { VERIFY_ASSERT(fd >= 3 && fd < 67 && g_fd_open[fd - 3]); }

static int s_close(int fd)
{
    check_fd(fd);
    g_fd_open[fd - 3] = 0;
    g_fds--;
    return 0;
}

static int s_stat(const char* p, struct stat* st)
{
    check_str(p);
    if (fail_with()) {
        return -1; /* *st deliberately left untouched */
    }
    memset(st, 0, sizeof(*st));
    unsigned k = choose(4);
    st->st_mode = S_IFREG | 0644;
    if (!g_no_dirs) {
        st->st_mode = (k == 0 ? S_IFDIR : k == 1 ? S_IFLNK : S_IFREG) | choose(010000);
    }
    st->st_uid = choose(3);
    st->st_gid = choose(3);
#ifdef FIND_DIRSIZE_OVERFLOW
    st->st_size = (off_t)1 << 62; /* e.g. truncate -s 4E on tmpfs/xfs */
#else
    st->st_size = (off_t)choose(1u << 30) << 10;
#endif
    return 0;
}

static int s_fstat(int fd, struct stat* st) { check_fd(fd); return s_stat("f", st); }
static int s_path1(const char* p) { check_str(p); return fail_with() ? -1 : 0; }
static int s_path2(const char* a, const char* b) { check_str(a); check_str(b); return fail_with() ? -1 : 0; }

static int s_unlinkat(int fd, const char* p, int flags)
{
    (void)fd;
    check_str(p);
    if (flags == 0 && g_fds < 7 && choose(8) == 0) {
        g_errno = EISDIR;
        return -1;
    }
    if (flags != 0 && choose(3) == 0) {
        g_errno = choose(4) == 0 ? EACCES : ENOTEMPTY;
        return -1;
    }
    return 0;
}

static ssize_t s_readlink(const char* p, char* buf, size_t n)
{
    check_str(p);
    if (fail_with()) {
        return -1;
    }
    size_t len = choose(3) == 0 ? n : choose((unsigned)n + 1); /* full buffers are frequent */
    for (size_t i = 0; i < len; i++) {
        buf[i] = 'x'; /* readlink(2) never NUL-terminates */
    }
    g_link_len = len;
    return (ssize_t)len;
}

static int s_symlink(const char* target, const char* p)
{
    check_str(p);
    VERIFY_ASSERT_MSG(strlen(target) == g_link_len, "symlink target neither truncated nor over-read");
    return fail_with() ? -1 : 0;
}

static char* s_realpath(const char* p, char* out)
{
    check_str(p);
    VERIFY_ASSERT(out != NULL);
    if (fail_with()) {
        return NULL;
    }
#ifdef __CPROVER__
    size_t len = 1 + choose(3);
#else
    size_t len = choose(2) ? PATH_MAX - 1 : 1 + choose(9);
#endif
    for (size_t i = 0; i < len; i++) {
        out[i] = '/';
    }
    out[len] = '\0';
    return out;
}

static ssize_t s_read(int fd, char* buf, size_t n)
{
    check_fd(fd);
    if (fail_with()) {
        return -1;
    }
    if (g_reads++ >= 2) {
        return 0;
    }
#ifdef __CPROVER__
    size_t r = choose(3);
#else
    size_t r = choose(3) ? n : choose((unsigned)n + 1);
#endif
    for (size_t i = 0; i < r; i++) {
        buf[i] = 'r';
    }
    g_bytes_read += r;
    return (ssize_t)r;
}

static ssize_t s_write(int fd, const char* buf, size_t n)
{
    check_fd(fd);
    VERIFY_ASSERT_MSG(n >= 1 && n <= 4096, "write length never underflows");
    volatile char sink = buf[0];
    sink = buf[n - 1];
    (void)sink;
    if (g_eintr > 0 && choose(2)) {
        g_eintr--;
        g_errno = EINTR;
        return -1;
    }
    if (fail_with()) {
        return -1;
    }
    size_t w = choose((unsigned)n + 1);
    g_bytes_written += w;
    return (ssize_t)w;
}

static int s_ftruncate(int fd) { check_fd(fd); g_src_destroyed = g_alias; return fail_with() ? -1 : 0; }

static DIR* mk_dir(int fd)
{
    for (int i = 0; i < (P_CAP > 4 ? 32 : 1); i++) {
        if (!g_dir[i].used) {
            g_dir[i].used = 1;
            g_dir[i].fd = fd;
            g_dir[i].left = g_dirs == 0 ? choose(DIRENTS) : choose(3);
            g_dirs++;
            return (DIR*)(void*)&g_dir[i];
        }
    }
    g_errno = EMFILE;
    return NULL;
}

static DIR* s_opendir(const char* p) { check_str(p); return fail_with() ? NULL : mk_dir(-1); }
static DIR* s_fdopendir(int fd) { check_fd(fd); return fail_with() ? NULL : mk_dir(fd); }

static struct dirent* s_readdir(DIR* d)
{
    unsigned* left = NULL;
    for (int i = 0; i < (P_CAP > 4 ? 32 : 1); i++) {
        if ((void*)d == (void*)&g_dir[i]) {
            VERIFY_ASSERT(g_dir[i].used);
            left = &g_dir[i].left;
        }
    }
    VERIFY_ASSERT(left != NULL);
    if (*left == 0) {
        if (choose(4) == 0) {
            g_errno = EIO;
        }
        return NULL;
    }
    (*left)--;
    unsigned k = choose(P_CAP > 4 ? 5 : 4);
    g_ent.d_name[0] = k < 2 ? '.' : 'a';
    g_ent.d_name[1] = k == 1 ? '.' : k == 3 ? 'b' : '\0';
    g_ent.d_name[2] = '\0';
#ifndef __CPROVER__
    if (k == 4) {
        memset(g_ent.d_name, 'n', 255);
        g_ent.d_name[255] = '\0';
    }
#endif
    return &g_ent;
}

static int s_closedir(DIR* d)
{
    for (int i = 0; i < (P_CAP > 4 ? 32 : 1); i++) {
        if ((void*)d == (void*)&g_dir[i]) {
            VERIFY_ASSERT_MSG(g_dir[i].used, "closedir on an open handle");
            g_dir[i].used = 0;
            g_dirs--;
            if (g_dir[i].fd >= 0) {
                (void)s_close(g_dir[i].fd);
            }
            return 0;
        }
    }
    VERIFY_ASSERT_MSG(0, "closedir on a foreign handle");
    return -1;
}

static int s_strerror_r(int e, char* buf, size_t n)
{
    if (e <= 0 || choose(8) == 0) {
        return EINVAL;
    }
    memset(buf, 'e', 3);
    buf[n - 1] = '\0';
    buf[3] = '\0';
    g_errmsg_pending = 1;
    return 0;
}

static int s_getgroups(int n, gid_t* g)
{
    if (choose(4) == 0) {
        return -1;
    }
    if (n == 0) {
        return (int)choose(3);
    }
    unsigned r = choose((unsigned)n + 1);
    for (unsigned i = 0; i < r; i++) {
        g[i] = choose(3);
    }
    return (int)r;
}

static int s_fcntl(int fd)
{
    check_fd(fd);
    if (g_eintr > 0 && choose(2)) {
        g_eintr--;
        g_errno = EINTR;
        return -1;
    }
    return fail_with() ? -1 : (int)choose(2);
}

#undef errno
#define errno g_errno
#define malloc(n) h_malloc(n)
#define calloc(n, s) h_calloc(n, s)
#define realloc(p, n) h_realloc(p, n)
#define free(p) h_free(p)
#undef strdup
#define strdup(s) h_strdup(s)
#define strerror_r(e, b, n) s_strerror_r(e, b, n)
#define stat(p, b) s_stat(p, b)
#define lstat(p, b) s_stat(p, b)
#define fstat(f, b) s_fstat(f, b)
#define fstatat(f, p, b, g) s_stat(p, b)
#define open(p, ...) s_open(p)
#define openat(f, p, ...) s_openat(f, p)
#define close(f) s_close(f)
#define read(f, b, n) s_read(f, b, n)
#define write(f, b, n) s_write(f, b, n)
#define lseek(f, o, w) ((off_t)(o))
#define ftruncate(f, n) s_ftruncate(f)
#define fcntl(f, ...) s_fcntl(f)
#define mkdir(p, m) s_path1(p)
#define chmod(p, m) s_path1(p)
#define fchmod(f, m) (check_fd(f), fail_with() ? -1 : 0)
#define unlink(p) s_path1(p)
#define remove(p) s_path1(p)
#define unlinkat(f, p, g) s_unlinkat(f, p, g)
#define rename(a, b) s_path2(a, b)
#define link(a, b) s_path2(a, b)
#define symlink(a, b) s_symlink(a, b)
#define readlink(p, b, n) s_readlink(p, b, n)
#define realpath(p, o) s_realpath(p, o)
#define opendir(p) s_opendir(p)
#define fdopendir(f) s_fdopendir(f)
#define readdir(d) s_readdir(d)
#define closedir(d) s_closedir(d)
#define mkstemp(p) s_open(p)
#define mkdtemp(p) (s_path1(p) == 0 ? (p) : NULL)
#define geteuid() ((uid_t)choose(3))
#define getegid() ((gid_t)choose(3))
#define getgroups(n, g) s_getgroups(n, g)
#define getpid() ((pid_t)INT_MAX)

#include "file_system.h"
#ifdef __CPROVER__
#undef MAX_PATH_LEN
#define MAX_PATH_LEN 12
#undef BUF_SIZE
#define BUF_SIZE 8
/* Recursion into sub-directories is covered natively only. */
#undef S_ISDIR
#define S_ISDIR(m) ((void)(m), 0)
#endif
#include FS_SRC

static char g_path[P_CAP + 1];
static char g_path2[P_CAP + 1];

/* Arbitrary NUL-terminated path. */
static void make_path(char* p)
{
#ifdef __CPROVER__
    for (int i = 0; i < P_CAP; i++) {
        p[i] = (char)nondet_uchar();
    }
    p[P_CAP] = '\0';
#else
    static const char abc[] = "//..ab";
    size_t len = choose(6) == 0 ? 4094 + choose(6) : choose(10);
    for (size_t i = 0; i < len; i++) {
        p[i] = abc[choose(6)];
    }
    p[len] = '\0';
#endif
}

static void drop(FsError* r)
{
    if (r != NULL && r != GetDefaultResult()) {
        h_free(r->msg);
        h_free(r);
    }
}

static void sc_normalize(void)
{
    make_path(g_path);
#ifdef __CPROVER__
    for (int i = 0; i < CBMC_SHAPE; i++) {
        __CPROVER_assume(g_path[i] != '\0');
    }
    g_path[CBMC_SHAPE] = '\0'; /* every path of exactly CBMC_SHAPE bytes */
    g_size_hint = CBMC_SHAPE + 1;
#endif
    size_t in = strlen(g_path);
    char* n = NormalizeNoFollowPath(g_path);
    if (n != NULL) {
        size_t len = strlen(n);
        VERIFY_ASSERT(len >= 1 && len <= in);
        VERIFY_ASSERT_MSG(len == 1 || n[len - 1] != '/', "no trailing slash survives");
        VERIFY_ASSERT_MSG(len < 2 || n[len - 1] != '.' || n[len - 2] != '/', "no trailing /. survives");
        h_free(n);
    }
}

static void sc_build_sub_path(void)
{
    char dir[MAX_PATH_LEN + 1];
    char sub[5];
    int64_t plen = choose(MAX_PATH_LEN + 1);
#ifndef __CPROVER__
    if (choose(2)) {
        plen = MAX_PATH_LEN - choose(8);
    }
#endif
    for (int i = 0; i <= MAX_PATH_LEN; i++) {
        dir[i] = 'd';
    }
    dir[plen] = '/';
    for (int i = 0; i < 4; i++) {
        sub[i] = "a.\0"[choose(3)];
    }
    sub[4] = '\0';
    int64_t r = BuildSubPath(dir, plen, sub);
    VERIFY_ASSERT(r == -1 || (r > plen && r < MAX_PATH_LEN));
    if (r >= 0) {
        VERIFY_ASSERT_MSG(strlen(dir) == (size_t)r, "joined path is terminated at the returned length");
    }
}

static void sc_readlink(void)
{
    FsError* r = CJ_FS_ReadLink("l");
    if (r != NULL && r != GetDefaultResult() && r->rtnCode == 0) {
        VERIFY_ASSERT_MSG(strlen(r->msg) == g_link_len, "ReadLink target is terminated and complete");
    }
    drop(r);
}

static void sc_copylink(void)
{
    char a[2] = "a";
    char b[2] = "b";
    int8_t r = CJ_FS_CopyLink(a, b);
    VERIFY_ASSERT(r == 0 || r == -1);
}

static void sc_file_write(void)
{
    char buf[6] = {0};
    size_t n = choose(7);
    int fd = new_fd();
    bool ok = CJ_FS_FileWrite(fd, buf, n);
    VERIFY_ASSERT_MSG(ok == (g_bytes_written == n), "FileWrite is true iff every byte was written");
    (void)s_close(fd);
}

static void sc_copy(void)
{
    char a[2] = "a";
    char b[2] = "b";
#ifdef FIND_SELF_COPY
    g_alias = 1;
#endif
    FsError* r = 
#ifdef __CPROVER__
        CBMC_SHAPE
#else
        choose(2)
#endif
        ? CJ_FS_CopyREF(a, b) : CJ_FS_CopySTREAM(a, b);
    if (r == GetDefaultResult()) {
        VERIFY_ASSERT_MSG(g_bytes_read == g_bytes_written, "successful copy wrote all bytes");
    }
    VERIFY_ASSERT_MSG(!g_src_destroyed, "copy never truncates its own source");
    drop(r);
}

static void sc_mkdir_recursive(void)
{
    make_path(g_path);
    memcpy(g_path2, g_path, sizeof(g_path));
    FsError* r = CJ_FS_DirCreateRecursive(g_path);
    if (r == GetDefaultResult()) {
        VERIFY_ASSERT_MSG(memcmp(g_path, g_path2, P_CAP + 1) == 0, "path is restored on success");
    }
    drop(r);
}

static void sc_temp_file(void)
{
    char t[8] = "tXXXXXX";
    intptr_t fd = CJ_FS_CreateTempFile(t);
    VERIFY_ASSERT_MSG(g_fds == (fd >= 0 ? 1 : 0), "temp descriptor neither leaked nor lost");
    if (fd >= 0) {
        (void)s_close((int)fd);
    }
}

static void sc_open(void)
{
    FsInfo info = {0, NULL};
    int32_t rc = CJ_FS_OpenFileInto("p", (int32_t)choose(5), &info);
    VERIFY_ASSERT((rc == 0) == (info.fd >= 0));
    if (rc == 0) {
        VERIFY_ASSERT(info.msg == NULL);
        VERIFY_ASSERT(CJ_FS_CloseFile(info.fd) == 0);
    }
    h_free(info.msg);
}

static void sc_permissions(void)
{
    int8_t r = choose(2) ? CJ_FS_CanWrite("p") : CJ_FS_CanExecute("p");
    VERIFY_ASSERT(r >= -1 && r <= 1);
}

static void sc_dir_size(void)
{
    char dir[MAX_PATH_LEN + 1] = "d";
#ifdef __CPROVER__
    g_no_dirs = 1; /* no recursion under CBMC */
#endif
    VERIFY_ASSERT_MSG(GetDirectorySize(dir, 1) >= 0, "directory size does not wrap");
}

#ifndef __CPROVER__
static void sc_native_only(void)
{
    make_path(g_path);
    make_path(g_path2);
    char real[4096]; /* PATH_MAX_SIZE used by path.cj */
    uintptr_t hd = 0;
    FsError e = {0, NULL};
    switch (choose(6)) {
        case 0:
            drop(CJ_FS_Remove(g_path, choose(4) != 0));
            break;
        case 1:
            drop(CJ_FS_Rename(g_path, g_path2));
            break;
        case 2:
            if (CJ_FS_NormalizePathInto("p", real, &e) >= 0) {
                VERIFY_ASSERT(e.msg == NULL && strlen(real) == (size_t)e.rtnCode);
            }
            h_free(e.msg);
            break;
        case 3:
            (void)CJ_FS_GetDirHandleAndFirstFile("d", &hd);
            for (char* s = CJ_FS_ReadDirHandle(hd); s != NULL; s = CJ_FS_ReadDirHandle(hd)) {
                h_free(s);
            }
            CJ_FS_CloseDirHandle(hd);
            break;
        case 4:
            VERIFY_ASSERT(CJ_FS_PathSize(g_path) >= -1);
            break;
        default:
            drop(CJ_FS_NormalizePath("p", real));
            break;
    }
}
#endif

static void run_one(void)
{
    g_eintr = 1;
    switch (pick_case(P_CAP > 4 ? 14 : 13)) {
        case 0: sc_normalize(); break;
        case 1: sc_build_sub_path(); break;
        case 2: sc_readlink(); break;
        case 3: sc_copylink(); break;
        case 4: sc_file_write(); break;
        case 5: sc_copy(); break;
        case 6: sc_mkdir_recursive(); break;
        case 7: sc_temp_file(); break;
        case 8: sc_open(); break;
        case 9: sc_permissions(); break;
        case 10: sc_dir_size(); break;
        case 11: VERIFY_ASSERT(CJ_FS_ISDirEmpty("d") <= 1); break;
        case 12: drop(CJ_FS_Truncate(new_fd(), 0)); (void)s_close(3); break;
#ifndef __CPROVER__
        default: sc_native_only(); break;
#endif
    }
    VERIFY_ASSERT_MSG(g_heap_live == 0, "heap balance: no leak on any path");
    VERIFY_ASSERT_MSG(g_fds == 0, "descriptor balance: no fd leak on any path");
    VERIFY_ASSERT_MSG(g_dirs == 0, "DIR balance: no handle leak on any path");
}

int main(void)
{
#ifdef __CPROVER__
    run_one();
#else
    enum { ROUNDS = 150000 };
    for (int i = 1; i <= ROUNDS; i++) {
        g_seed = (uint64_t)i * 0x9E3779B97F4A7C15ull;
        g_errno = g_no_dirs = g_alias = g_src_destroyed = g_errmsg_pending = g_reads = 0;
        g_bytes_read = g_bytes_written = 0;
        run_one();
    }
    printf("harness_fs_unix: PASS (%d fuzz rounds)\n", ROUNDS);
#endif
    return 0;
}
