/*
 * Direct-source harness: src/stdx/compress/tar/native/tar_native_unix.c
 *
 * All syscalls and passwd/group lookups are interposed; nothing on disk is touched.
 * Fence (lifted by -DFIND_ID_SENTINEL): uid/gid values fit in int32_t, because the FFI
 * reports errors in-band as -1 and passes (uid_t)-1 ("leave unchanged") to lchown.
 */
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <pwd.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>
#include <utime.h>
#include "io_fs_common.h"

#ifdef __CPROVER__
#define NAME_FIELD 6
#else
#define NAME_FIELD 32 /* ustar uname/gname width */
#endif

static uint32_t any32(void) { return (choose(1u << 16) << 16) | choose(1u << 16); }

static uint32_t any_id(void)
{
#ifdef FIND_ID_SENTINEL
    return UINT32_MAX - choose(2);
#else
    return any32() >> 1;
#endif
}

static struct stat g_st;
static int g_stat_ok;
static int g_effect_ok;
static int g_chowns;
static uid_t g_uid;
static gid_t g_gid;
static mode_t g_mode;
static struct timespec g_ts[2];
static struct passwd g_pw;
static struct group g_gr;
static int g_lookup_ok;
static char g_name[NAME_FIELD + 1];

static int t_stat(const char* p, struct stat* st)
{
    VERIFY_ASSERT(p != NULL && strlen(p) == 1);
    if (!g_stat_ok) {
        return -1;
    }
    *st = g_st;
    return 0;
}

static int t_open(const char* p, int flags, ...) { (void)p; (void)flags; return 7; }
static int t_close(int fd) { VERIFY_ASSERT(fd == 7); return 0; }
static int t_chmod(const char* p, mode_t m) { (void)p; g_mode = m; return g_effect_ok ? 0 : -1; }
static int t_fchmod(int fd, mode_t m) { VERIFY_ASSERT(fd == 7); g_mode = m; return g_effect_ok ? 0 : -1; }

static int t_lchown(const char* p, uid_t u, gid_t g)
{
    (void)p;
    g_uid = u;
    g_gid = g;
    g_chowns++;
    return g_effect_ok ? 0 : -1;
}

static int t_utimensat(int dirfd, const char* p, const struct timespec times[2], int flags)
{
    VERIFY_ASSERT(dirfd == AT_FDCWD && p != NULL && (flags & AT_SYMLINK_NOFOLLOW) != 0);
    g_ts[0] = times[0];
    g_ts[1] = times[1];
    return g_effect_ok ? 0 : -1;
}

static void check_name(const char* n)
{
    VERIFY_ASSERT_MSG(strlen(n) <= NAME_FIELD, "account name is NUL-terminated within its field");
}

static int t_getpwuid_r(uid_t u, struct passwd* pwd, char* buf, size_t buflen, struct passwd** result)
{
    (void)buf; (void)buflen;
    VERIFY_ASSERT(u == g_st.st_uid);
    if (g_lookup_ok) {
        *pwd = g_pw;
        *result = pwd;
    } else {
        *result = NULL;
    }
    return 0;
}

static int t_getgrgid_r(gid_t g, struct group* grp, char* buf, size_t buflen, struct group** result)
{
    (void)buf; (void)buflen;
    VERIFY_ASSERT(g == g_st.st_gid);
    if (g_lookup_ok) {
        *grp = g_gr;
        *result = grp;
    } else {
        *result = NULL;
    }
    return 0;
}

static int t_getpwnam_r(const char* n, struct passwd* pwd, char* buf, size_t buflen, struct passwd** result)
{
    (void)buf; (void)buflen;
    check_name(n);
    if (g_lookup_ok) {
        *pwd = g_pw;
        *result = pwd;
    } else {
        *result = NULL;
    }
    return 0;
}

static int t_getgrnam_r(const char* n, struct group* grp, char* buf, size_t buflen, struct group** result)
{
    (void)buf; (void)buflen;
    check_name(n);
    if (g_lookup_ok) {
        *grp = g_gr;
        *result = grp;
    } else {
        *result = NULL;
    }
    return 0;
}

#define stat(p, b) t_stat(p, b)
#define lstat(p, b) t_stat(p, b)
#define open(...) t_open(__VA_ARGS__)
#define close(fd) t_close(fd)
#define chmod(p, m) t_chmod(p, m)
#define fchmod(fd, m) t_fchmod(fd, m)
#define lchown(p, u, g) t_lchown(p, u, g)
#define utimensat(d, p, t, f) t_utimensat(d, p, t, f)
#define getpwuid_r(u, p, b, l, r) t_getpwuid_r(u, p, b, l, r)
#define getgrgid_r(g, p, b, l, r) t_getgrgid_r(g, p, b, l, r)
#define getpwnam_r(n, p, b, l, r) t_getpwnam_r(n, p, b, l, r)
#define getgrnam_r(n, p, b, l, r) t_getgrnam_r(n, p, b, l, r)
#ifdef __CPROVER__
/* glibc's gnu_dev_major/minor have no body under CBMC; same bit layout. */
#undef major
#undef minor
#define major(d) ((unsigned)((((d) >> 8) & 0xfffu) | (((d) >> 32) & ~0xfffu)))
#define minor(d) ((unsigned)(((d) & 0xffu) | (((d) >> 12) & ~0xffu)))
#endif

#include TAR_SRC

/* The header field may fill all NAME_FIELD bytes without a NUL, as ustar permits. */
static void account_names(void)
{
    char field[NAME_FIELD];
    unsigned used = choose(NAME_FIELD + 1);
    for (unsigned i = 0; i < NAME_FIELD; i++) {
        field[i] = i < used ? 'u' : '\0';
    }
#ifdef NEGATIVE_CONTROL
    const char* name = field; /* bug class: raw ustar field handed over as a C string */
#else
    memcpy(g_name, field, NAME_FIELD);
    g_name[NAME_FIELD] = '\0';
    const char* name = g_name;
#endif
    int want = g_lookup_ok && g_stat_ok && g_effect_ok ? 0 : -1;
    int rc_u = CJ_TAR_SetUserName("p", name);
    VERIFY_ASSERT(want == -1 ? rc_u == -1 : (rc_u == 0 || rc_u == -1));
    if (g_chowns > 0) {
        VERIFY_ASSERT_MSG(g_uid == g_pw.pw_uid && g_gid == g_st.st_gid, "SetUserName keeps the gid");
    }
    int rc_g = CJ_TAR_SetGroupName("p", name);
    VERIFY_ASSERT(want == -1 ? rc_g == -1 : (rc_g == 0 || rc_g == -1));
    if (g_chowns > 1) {
        VERIFY_ASSERT_MSG(g_gid == g_gr.gr_gid && g_uid == g_st.st_uid, "SetGroupName keeps the uid");
    }
    VERIFY_ASSERT(CJ_TAR_SetUserName(NULL, name) == -1 && CJ_TAR_SetUserName("p", NULL) == -1);
    VERIFY_ASSERT(CJ_TAR_SetGroupName(NULL, name) == -1 && CJ_TAR_SetGroupName("p", NULL) == -1);

    char* u = CJ_TAR_GetUserName("p");
    char* g = CJ_TAR_GetGroupName("p");
    if (!g_stat_ok) {
        VERIFY_ASSERT(u == NULL && g == NULL);
    } else {
        if (u != NULL) {
            VERIFY_ASSERT(strcmp(u, g_lookup_ok ? "pw" : "") == 0);
            free(u);
        }
        if (g != NULL) {
            VERIFY_ASSERT(strcmp(g, g_lookup_ok ? "gr" : "") == 0);
            free(g);
        }
    }
    VERIFY_ASSERT(CJ_TAR_GetUserName(NULL) == NULL && CJ_TAR_GetGroupName(NULL) == NULL);
}

static void getters(void)
{
    int32_t mode = CJ_TAR_GetMode("p");
    int32_t uid = CJ_TAR_GetUid("p");
    int32_t gid = CJ_TAR_GetGid("p");
    if (g_stat_ok) {
        VERIFY_ASSERT(mode >= 0 && mode == (int32_t)(g_st.st_mode & 07777));
        VERIFY_ASSERT_MSG(uid >= 0 && (uid_t)uid == g_st.st_uid, "a successful GetUid is not an error value");
        VERIFY_ASSERT_MSG(gid >= 0 && (gid_t)gid == g_st.st_gid, "a successful GetGid is not an error value");
        VERIFY_ASSERT(CJ_TAR_GetDeviceMajor("p") == (int32_t)major(g_st.st_rdev));
        VERIFY_ASSERT(CJ_TAR_GetDeviceMinor("p") == (int32_t)minor(g_st.st_rdev));
    } else {
        VERIFY_ASSERT(mode == -1 && uid == -1 && gid == -1);
        VERIFY_ASSERT(CJ_TAR_GetDeviceMajor("p") == -1 && CJ_TAR_GetDeviceMinor("p") == -1);
    }
    VERIFY_ASSERT(CJ_TAR_GetMode(NULL) == -1 && CJ_TAR_GetUid(NULL) == -1 && CJ_TAR_GetGid(NULL) == -1);
    VERIFY_ASSERT(CJ_TAR_GetDeviceMajor(NULL) == -1 && CJ_TAR_GetDeviceMinor(NULL) == -1);
}

static void setters(void)
{
    int both = g_stat_ok && g_effect_ok ? 0 : -1;
    int32_t id = (int32_t)any_id();
    VERIFY_ASSERT(CJ_TAR_SetUid("p", id) == both);
    if (g_stat_ok) {
        VERIFY_ASSERT_MSG(g_uid != (uid_t)-1, "SetUid never asks lchown to leave the uid unchanged");
        VERIFY_ASSERT(g_uid == (uid_t)id && g_gid == g_st.st_gid);
    }
    VERIFY_ASSERT(CJ_TAR_SetGid("p", id) == both);
    if (g_stat_ok) {
        VERIFY_ASSERT(g_gid == (gid_t)id && g_uid == g_st.st_uid);
    }
    int is_lnk = S_ISLNK(g_st.st_mode);
    int non_lnk = g_stat_ok && !is_lnk && g_effect_ok ? 0 : -1;
    int32_t mode = (int32_t)choose(010000);
    VERIFY_ASSERT(CJ_TAR_SetMode("p", mode) == non_lnk);
    if (g_stat_ok && !is_lnk) {
        VERIFY_ASSERT(g_mode == (mode_t)mode);
    }
    int64_t ts = (int64_t)(((uint64_t)any32() << 32) | any32());
    VERIFY_ASSERT(CJ_TAR_SetModificationTime("p", ts) == non_lnk);
    if (g_stat_ok && !is_lnk) {
        VERIFY_ASSERT(g_ts[1].tv_sec == (time_t)ts && g_ts[0].tv_nsec == UTIME_OMIT);
    }
    VERIFY_ASSERT(CJ_TAR_SetAccessTime("p", ts) == non_lnk);
    if (g_stat_ok && !is_lnk) {
        VERIFY_ASSERT(g_ts[0].tv_sec == (time_t)ts && g_ts[1].tv_nsec == UTIME_OMIT);
    }
    VERIFY_ASSERT(CJ_TAR_SetMode(NULL, 0) == -1 && CJ_TAR_SetUid(NULL, 0) == -1 && CJ_TAR_SetGid(NULL, 0) == -1);
}

static void run_one(void)
{
    g_st.st_mode = any32();
    g_st.st_uid = any_id();
    g_st.st_gid = any_id();
    g_st.st_rdev = ((dev_t)(any32() >> 1) << 8) | choose(256);
    g_st.st_atime = any32();
    g_st.st_mtime = any32();
    g_stat_ok = (int)choose(2);
    g_effect_ok = (int)choose(2);
    g_lookup_ok = (int)choose(2);
    g_chowns = 0;
    g_pw.pw_name = (char*)"pw";
    g_pw.pw_uid = any_id();
    g_gr.gr_name = (char*)"gr";
    g_gr.gr_gid = any_id();
    getters();
    account_names();
    setters();
}

int main(void)
{
#ifdef __CPROVER__
    run_one();
#else
    enum { ROUNDS = 200000 };
    for (int i = 1; i <= ROUNDS; i++) {
        g_seed = (uint64_t)i * 0x9E3779B97F4A7C15ull;
        run_one();
    }
    printf("harness_tar_unix: PASS (%d fuzz rounds)\n", ROUNDS);
#endif
    return 0;
}
