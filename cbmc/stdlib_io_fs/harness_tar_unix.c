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
static struct utimbuf g_times;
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

static int t_chmod(const char* p, mode_t m) { (void)p; g_mode = m; return g_effect_ok ? 0 : -1; }

static int t_lchown(const char* p, uid_t u, gid_t g)
{
    (void)p;
    g_uid = u;
    g_gid = g;
    g_chowns++;
    return g_effect_ok ? 0 : -1;
}

static int t_utime(const char* p, const struct utimbuf* t) { (void)p; g_times = *t; return g_effect_ok ? 0 : -1; }

static void check_name(const char* n)
{
    VERIFY_ASSERT_MSG(strlen(n) <= NAME_FIELD, "account name is NUL-terminated within its field");
}

static struct passwd* t_pwuid(uid_t u) { VERIFY_ASSERT(u == g_st.st_uid); return g_lookup_ok ? &g_pw : NULL; }
static struct group* t_grgid(gid_t g) { VERIFY_ASSERT(g == g_st.st_gid); return g_lookup_ok ? &g_gr : NULL; }
static struct passwd* t_pwnam(const char* n) { check_name(n); return g_lookup_ok ? &g_pw : NULL; }
static struct group* t_grnam(const char* n) { check_name(n); return g_lookup_ok ? &g_gr : NULL; }

#define stat(p, b) t_stat(p, b)
#define lstat(p, b) t_stat(p, b)
#define chmod(p, m) t_chmod(p, m)
#define lchown(p, u, g) t_lchown(p, u, g)
#define utime(p, t) t_utime(p, t)
#define getpwuid(u) t_pwuid(u)
#define getgrgid(g) t_grgid(g)
#define getpwnam(n) t_pwnam(n)
#define getgrnam(n) t_grnam(n)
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
    VERIFY_ASSERT(CJ_TAR_SetUserName("p", name) == want);
    if (g_chowns > 0) {
        VERIFY_ASSERT_MSG(g_uid == g_pw.pw_uid && g_gid == g_st.st_gid, "SetUserName keeps the gid");
    }
    VERIFY_ASSERT(CJ_TAR_SetGroupName("p", name) == want);
    if (g_chowns > 1) {
        VERIFY_ASSERT_MSG(g_gid == g_gr.gr_gid && g_uid == g_st.st_uid, "SetGroupName keeps the uid");
    }
    VERIFY_ASSERT(CJ_TAR_SetUserName(NULL, name) == -1 && CJ_TAR_SetUserName("p", NULL) == -1);
    VERIFY_ASSERT(CJ_TAR_SetGroupName(NULL, name) == -1 && CJ_TAR_SetGroupName("p", NULL) == -1);

    char* u = CJ_TAR_GetUserName("p");
    char* g = CJ_TAR_GetGroupName("p");
    VERIFY_ASSERT((u != NULL) == g_stat_ok && (g != NULL) == g_stat_ok);
    if (g_stat_ok) {
        VERIFY_ASSERT(strcmp(u, g_lookup_ok ? "pw" : "") == 0);
        VERIFY_ASSERT(strcmp(g, g_lookup_ok ? "gr" : "") == 0);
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
    int32_t mode = (int32_t)choose(010000);
    VERIFY_ASSERT(CJ_TAR_SetMode("p", mode) == (g_effect_ok ? 0 : -1) && g_mode == (mode_t)mode);
    int64_t ts = (int64_t)(((uint64_t)any32() << 32) | any32());
    VERIFY_ASSERT(CJ_TAR_SetModificationTime("p", ts) == both);
    if (g_stat_ok) {
        VERIFY_ASSERT(g_times.modtime == ts && g_times.actime == g_st.st_atime);
    }
    VERIFY_ASSERT(CJ_TAR_SetAccessTime("p", ts) == both);
    if (g_stat_ok) {
        VERIFY_ASSERT(g_times.actime == ts && g_times.modtime == g_st.st_mtime);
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
