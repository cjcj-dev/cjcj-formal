/*
 * Direct-source harness for src/stdx/compress/tar/native/tar_native_unix.c (the non-WASI half).
 *
 * The real system headers are used; only the system calls are modelled. The path names a symbolic link: lstat and lchown act on the link,
 * stat, chmod and utime act on its target, as on Linux. Any call may fail, and a failed call changes nothing.
 *
 * TK_CASE 0 getters   1 owner setters   2 mode and time setters   3 NULL and negative arguments
 */
#include "cc_common.h"
#include <sys/types.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <pwd.h>
#include <grp.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>
#include <utime.h>
#include <time.h>

static const char g_path[] = "p";
static struct stat g_link, g_target;
static unsigned g_calls;
static char g_name[2], g_groupName[2]; /* getpwuid and getgrgid each reuse a static record, as in glibc */
static struct passwd g_pw;
static struct group g_gr;

static bool sys(const char* path)
{
    VERIFY_ASSERT_MSG(path == g_path, "the kernel gets the caller's path");
    g_calls++;
    return !tk_fail();
}
static int m_lstat(const char* p, struct stat* s) { if (!sys(p)) { return -1; } *s = g_link; return 0; }
static int m_stat(const char* p, struct stat* s) { if (!sys(p)) { return -1; } *s = g_target; return 0; }
static int m_chmod(const char* p, mode_t mode)
{
    if (!sys(p)) {
        return -1;
    }
    g_target.st_mode = (g_target.st_mode & ~(mode_t)07777) | (mode & 07777);
    return 0;
}
static int m_lchown(const char* p, uid_t u, gid_t g)
{
    if (!sys(p)) {
        return -1;
    }
    g_link.st_uid = u;
    g_link.st_gid = g;
    return 0;
}
static int m_utime(const char* p, const struct utimbuf* t)
{
    if (!sys(p)) {
        return -1;
    }
    g_target.st_atim = (struct timespec){t->actime, 0};
    g_target.st_mtim = (struct timespec){t->modtime, 0};
    return 0;
}
static struct passwd* m_getpwuid(uid_t u) { if (tk_fail()) { return NULL; } g_name[0] = (char)('a' + u % 16); g_pw.pw_uid = u; g_pw.pw_name = g_name; return &g_pw; }
static struct group* m_getgrgid(gid_t g) { if (tk_fail()) { return NULL; } g_groupName[0] = (char)('a' + g % 16); g_gr.gr_gid = g; g_gr.gr_name = g_groupName; return &g_gr; }
static struct passwd* m_getpwnam(const char* n) { VERIFY_ASSERT(n != NULL); if (tk_fail()) { return NULL; } g_pw.pw_uid = any32(); return &g_pw; }
static struct group* m_getgrnam(const char* n) { VERIFY_ASSERT(n != NULL); if (tk_fail()) { return NULL; } g_gr.gr_gid = any32(); return &g_gr; }
static unsigned m_major(dev_t d) { return (unsigned)((d >> 8) & 0xfff) | (unsigned)((d >> 32) & ~(dev_t)0xfff); }
static unsigned m_minor(dev_t d) { return (unsigned)(d & 0xff) | (unsigned)((d >> 12) & ~(dev_t)0xff); }

#define lstat(p, s) m_lstat((p), (s))
#define stat(p, s) m_stat((p), (s)) /* struct stat is not followed by a parenthesis */
#define chmod(p, m) m_chmod((p), (m))
#ifdef NEGATIVE_CONTROL
#define lchown(p, u, g) m_lchown((p), (g), (u)) /* production code with the two ids swapped */
#else
#define lchown(p, u, g) m_lchown((p), (u), (g))
#endif
#define utime(p, t) m_utime((p), (t))
#define getpwuid(u) m_getpwuid(u)
#define getgrgid(g) m_getgrgid(g)
#define getpwnam(n) m_getpwnam(n)
#define getgrnam(n) m_getgrnam(n)
#undef major
#undef minor
#define major(d) m_major(d)
#define minor(d) m_minor(d)
#include TK_SRC

#define OWNER "an owner change touches only the requested id"

/* Runs one production call and notes whether anything failed during it. */
#define CALL(e) (g_failed = false, (e))
static void any_node(struct stat* s, mode_t type)
{
    s->st_mode = type | (any32() & 07777);
    s->st_uid = any32();
    s->st_gid = any32();
    s->st_rdev = any64();
#ifndef FIND_DEVICE_SIGN
    s->st_rdev &= 0xffffffffULL; /* 12-bit major and 20-bit minor, all that the Linux kernel hands out */
#endif
    s->st_atim = (struct timespec){(time_t)any64(), (long)pick(1000000000)};
    s->st_mtim = (struct timespec){(time_t)any64(), (long)pick(1000000000)};
}
static void start(void)
{
    TK_START();
    g_calls = 0;
    any_node(&g_link, S_IFLNK);
    any_node(&g_target, S_IFREG);
}
static bool same(const struct stat* a, const struct stat* b)
{
    return a->st_mode == b->st_mode && a->st_uid == b->st_uid && a->st_gid == b->st_gid && a->st_rdev == b->st_rdev && a->st_atim.tv_sec == b->st_atim.tv_sec &&
        a->st_atim.tv_nsec == b->st_atim.tv_nsec && a->st_mtim.tv_sec == b->st_mtim.tv_sec && a->st_mtim.tv_nsec == b->st_mtim.tv_nsec;
}

static void run_get(void)
{
    start();
    struct stat link = g_link, target = g_target;
    int32_t mode = CALL(CJ_TAR_GetMode(g_path));
    VERIFY_ASSERT_MSG(mode == (g_failed ? -1 : (int32_t)(link.st_mode & 07777)), "only permission bits are returned");
    int32_t uid = CALL(CJ_TAR_GetUid(g_path));
    VERIFY_ASSERT_MSG(uid == (g_failed || link.st_uid > INT32_MAX ? -1 : (int32_t)link.st_uid), "a uid that does not fit is an error, any other is exact");
    int32_t gid = CALL(CJ_TAR_GetGid(g_path));
    VERIFY_ASSERT_MSG(gid == (g_failed || link.st_gid > INT32_MAX ? -1 : (int32_t)link.st_gid), "a gid that does not fit is an error, any other is exact");
    int32_t maj = CALL(CJ_TAR_GetDeviceMajor(g_path));
    VERIFY_ASSERT_MSG(g_failed ? maj == -1 : maj >= 0 && (unsigned)maj == m_major(link.st_rdev), "a device number is not negative");
    int32_t min = CALL(CJ_TAR_GetDeviceMinor(g_path));
    VERIFY_ASSERT_MSG(g_failed ? min == -1 : min >= 0 && (unsigned)min == m_minor(link.st_rdev), "a device number is not negative");
    const char* user = CALL(CJ_TAR_GetUserName(g_path));
    VERIFY_ASSERT_MSG(g_failed || user == g_name, "without a failure there is a name");
    VERIFY_ASSERT_MSG(user == NULL || user[0] == '\0' || (user == g_name && user[0] == (char)('a' + link.st_uid % 16)), "the name belongs to the link's uid");
#ifdef FIND_STATIC_NAME
    char before = user != NULL ? user[0] : '\0';
    g_link.st_uid = any32(); /* the next entry, or another thread, has another owner */
    (void)CJ_TAR_GetUserName(g_path);
    g_link.st_uid = link.st_uid;
#endif
    const char* group = CALL(CJ_TAR_GetGroupName(g_path));
    VERIFY_ASSERT_MSG(g_failed || group == g_groupName, "without a failure there is a name");
    VERIFY_ASSERT_MSG(group == NULL || group[0] == '\0' || (group == g_groupName && group[0] == (char)('a' + link.st_gid % 16)), "the name belongs to the link's gid");
#ifdef FIND_STATIC_NAME
    VERIFY_ASSERT_MSG(user == NULL || user[0] == before, "a returned name survives the next lookup");
#endif
    VERIFY_ASSERT_MSG(same(&link, &g_link) && same(&target, &g_target), "a getter changes nothing");
}

/* Exactly one id of the link may change, to `want`, and only if the call succeeded. */
static void check_owner(int rc, struct stat old, bool user, uint32_t want)
{
    VERIFY_ASSERT(rc == 0 ? !g_failed : rc == -1 && (g_failed || want > INT32_MAX));
    if (rc == 0) {
        *(user ? &old.st_uid : &old.st_gid) = want;
    }
    VERIFY_ASSERT_MSG(same(&g_link, &old), OWNER);
}
static void run_owner(void)
{
    start();
    struct stat target = g_target, old = g_link;
    int32_t id = (int32_t)any32();
    int rc = CALL(CJ_TAR_SetUid(g_path, id));
    VERIFY_ASSERT_MSG(rc == (id < 0 || g_failed ? -1 : 0), "only a negative id or a failed call is refused");
    check_owner(rc, old, true, (uint32_t)id);
    old = g_link;
    rc = CALL(CJ_TAR_SetGid(g_path, id));
    VERIFY_ASSERT_MSG(rc == (id < 0 || g_failed ? -1 : 0), "only a negative id or a failed call is refused");
    check_owner(rc, old, false, (uint32_t)id);
    old = g_link;
    rc = CALL(CJ_TAR_SetUserName(g_path, "u"));
    check_owner(rc, old, true, g_pw.pw_uid);
    old = g_link;
    rc = CALL(CJ_TAR_SetGroupName(g_path, "g"));
    check_owner(rc, old, false, g_gr.gr_gid);
    VERIFY_ASSERT_MSG(same(&target, &g_target), "an owner change does not follow the link");
}

static void run_mode_time(void)
{
    start();
    struct stat link = g_link, old = g_target;
    int32_t mode = (int32_t)any32();
    int rc = CALL(CJ_TAR_SetMode(g_path, mode));
    if (rc == 0) {
        old.st_mode = S_IFREG | ((mode_t)mode & 07777);
    }
    VERIFY_ASSERT_MSG(rc == (g_failed ? -1 : 0) && same(&g_target, &old), "chmod changes the permission bits or fails");
#ifdef FIND_CHMOD_FOLLOWS_LINK
    VERIFY_ASSERT_MSG(rc != 0 || (g_link.st_mode & 07777) == ((mode_t)mode & 07777), "the mode lands on the archive entry itself");
#endif
    int64_t when = (int64_t)any64();
    old = g_target;
    rc = CALL(CJ_TAR_SetModificationTime(g_path, when));
    VERIFY_ASSERT(rc == (g_failed ? -1 : 0));
    VERIFY_ASSERT_MSG(rc == 0 ? g_target.st_mtim.tv_sec == when && g_target.st_atim.tv_sec == old.st_atim.tv_sec : same(&g_target, &old), "mtime is set and atime kept");
#ifdef FIND_TIME_TRUNCATED
    VERIFY_ASSERT_MSG(g_target.st_atim.tv_nsec == old.st_atim.tv_nsec, "the other timestamp keeps its nanoseconds");
#endif
    old = g_target;
    when = (int64_t)any64();
    rc = CALL(CJ_TAR_SetAccessTime(g_path, when));
    VERIFY_ASSERT(rc == (g_failed ? -1 : 0));
    VERIFY_ASSERT_MSG(rc == 0 ? g_target.st_atim.tv_sec == when && g_target.st_mtim.tv_sec == old.st_mtim.tv_sec : same(&g_target, &old), "atime is set and mtime kept");
    VERIFY_ASSERT(same(&link, &g_link));
}

static void run_refused(void)
{
    start();
    int32_t neg = (int32_t)(any32() | 0x80000000U);
    VERIFY_ASSERT(CJ_TAR_GetMode(NULL) == -1 && CJ_TAR_GetUid(NULL) == -1 && CJ_TAR_GetGid(NULL) == -1);
    VERIFY_ASSERT(CJ_TAR_GetDeviceMajor(NULL) == -1 && CJ_TAR_GetDeviceMinor(NULL) == -1);
    VERIFY_ASSERT(CJ_TAR_GetUserName(NULL) == NULL && CJ_TAR_GetGroupName(NULL) == NULL);
    VERIFY_ASSERT(CJ_TAR_SetMode(NULL, 0644) == -1 && CJ_TAR_SetUid(NULL, 0) == -1 && CJ_TAR_SetGid(NULL, 0) == -1);
    VERIFY_ASSERT(CJ_TAR_SetUid(g_path, neg) == -1 && CJ_TAR_SetGid(g_path, neg) == -1);
    VERIFY_ASSERT(CJ_TAR_SetUserName(NULL, "u") == -1 && CJ_TAR_SetUserName(g_path, NULL) == -1);
    VERIFY_ASSERT(CJ_TAR_SetGroupName(NULL, "g") == -1 && CJ_TAR_SetGroupName(g_path, NULL) == -1);
    VERIFY_ASSERT_MSG(g_calls == 0, "bad arguments are refused before any system call");
#ifdef FIND_TIME_NULL_PATH
    (void)CJ_TAR_SetModificationTime(NULL, 0);
#endif
}

#ifdef __CPROVER__
int main(void)
{
#if TK_CASE == 0
    run_get();
#elif TK_CASE == 1
    run_owner();
#elif TK_CASE == 2
    run_mode_time();
#else
    run_refused();
#endif
    TK_REACHED();
    return 0;
}
#else
static void run_all(void)
{
    run_get();
    run_owner();
    run_mode_time();
    run_refused();
}
int main(void)
{
    tk_fuzz();
    return 0;
}
#endif
