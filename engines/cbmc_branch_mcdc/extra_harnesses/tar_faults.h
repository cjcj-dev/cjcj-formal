/* Preserve each harness's interposition during suite_main. Additional modes
 * simulate POSIX return codes the original mocks cannot emit. */
static int lookup_rc, fail_buffer, open_errno;
static void *tar_buf(size_t n) { return fail_buffer ? NULL : malloc(n); }
static int tar_open(const char *path, int flags)
{
    if (open_errno) {
        errno = open_errno;
        return -1;
    }
    return open(path, flags);
}
#define LOOKUP(fn, key, record) \
    static int tar_##fn(key k, record *r, char *b, size_t n, record **out) { \
        if (lookup_rc) return lookup_rc; \
        return fn(k,r,b,n,out); \
    }
LOOKUP(getpwuid_r, uid_t, struct passwd)
LOOKUP(getgrgid_r, gid_t, struct group)
LOOKUP(getpwnam_r, const char *, struct passwd)
LOOKUP(getgrnam_r, const char *, struct group)
#undef LOOKUP
#undef malloc
#undef open
#undef getpwuid_r
#undef getgrgid_r
#undef getpwnam_r
#undef getgrnam_r
#define malloc tar_buf
#define open tar_open
#define getpwuid_r tar_getpwuid_r
#define getgrgid_r tar_getgrgid_r
#define getpwnam_r tar_getpwnam_r
#define getgrnam_r tar_getgrnam_r
#include REAL_TAR
#undef malloc
#undef open
static void tar_failures(void)
{
    for (int fault = 0; fault < 3; fault++) {
        uid_t uid;
        gid_t gid;
        lookup_rc = fault == 1 ? ERANGE : EIO;
        fail_buffer = fault == 2;
        char *u = LookupUserNameByUid(1), *g = LookupGroupNameByGid(1);
        if (fail_buffer) {
            VERIFY_ASSERT(!u && !g);
        } else {
            VERIFY_ASSERT(u && g && !*u && !*g);
        }
        free(u);
        free(g);
        VERIFY_ASSERT(LookupUidByUserName("a", &uid) == -1);
        VERIFY_ASSERT(LookupGidByGroupName("a", &gid) == -1);
    }
    lookup_rc = fail_buffer = 0;
}
