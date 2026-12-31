/*
 * Direct-source harness: stdlib/libs/std/time/native/time_common.c, compiled with __ohos__ so that the tzdata reader
 * CJ_TIME_GetTzDataById is the production text (on other targets it is an empty stub).
 *
 * Every OS call is served by an in-memory file system whose k-th read can fail or be short. Proven: paths are copied
 * inside their allocation, descriptors, streams and heap are balanced on every exit, a zone is returned exactly when the
 * index lists it and every read was complete, and the returned bytes are the zone's own.
 *
 * Fences (each one is lifted by a FIND_* probe): index integers are below 2^31 and do not overflow when added, zone
 * names are NUL-terminated, and there is padding between the last index entry and the data.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>
#include "remaining_common.h"

enum { HEADER = 24, ENTRY = 48, MAXN = 3, FILE_CAP = HEADER + ENTRY * (MAXN + 1) + 16, FD = 5 };
static uint8_t g_file[FILE_CAP];
static int g_file_len, g_pos, g_open_fds, g_reads, g_bad_read, g_bad_kind, g_short, g_open_fails;

static int h_open(const char* path, int flags)
{
    CHECK(strcmp(path, "/system/etc/zoneinfo/tzdata") == 0 && flags == (O_RDONLY | O_CLOEXEC), "tzdata is opened");
    if (g_open_fails) {
        return -1;
    }
    g_open_fds++;
    g_pos = g_reads = g_short = 0;
    return FD;
}

static ssize_t h_read(int fd, void* buf, size_t n)
{
    CHECK(fd == FD && g_open_fds == 1, "read uses the open descriptor");
    if (++g_reads == g_bad_read && g_bad_kind == 0) {
        g_short = 1;
        return -1;
    }
    size_t avail = g_pos < g_file_len ? (size_t)(g_file_len - g_pos) : 0;
    size_t got = n < avail ? n : avail;
    if (g_reads == g_bad_read && got > 0) {
        got--;
    }
    for (size_t i = 0; i < got; i++) {
        ((uint8_t*)buf)[i] = g_file[g_pos + (int)i];
    }
    g_pos += (int)got;
    g_short |= got != n;
    return (ssize_t)got;
}

static off_t h_lseek(int fd, off_t off, int whence)
{
    CHECK(fd == FD && g_open_fds == 1, "seek uses the open descriptor");
    CHECK(whence == SEEK_SET || (whence == SEEK_CUR && off == 0), "seek modes");
    if (whence == SEEK_SET) {
        CHECK(off >= 0, "no negative file position");
        g_pos = (int)off;
    }
    return g_pos;
}

static int h_close(int fd)
{
    CHECK(fd == FD && g_open_fds == 1, "closed exactly once");
#ifndef NEGATIVE_CONTROL_FD
    g_open_fds--;
#endif
    return 0;
}

/* Byte loop instead of the libc routine, so an unterminated operand is an instrumented over-read. */
static int h_strcmp(const char* a, const char* b)
{
    size_t i = 0;
    while (a[i] != '\0' && a[i] == b[i]) {
        i++;
    }
    return (int)(unsigned char)a[i] - (int)(unsigned char)b[i];
}

/* Paths and streams */
static const char* g_path;
static int64_t g_path_len;
static int g_stat_ret, g_streams, g_fopen_fails, g_stream_err, g_os_calls, g_time_fails;
static mode_t g_mode;
static off_t g_size;
static size_t g_avail;
static long g_gmtoff;
static FILE* g_stream;

static void check_path(const char* p)
{
    g_os_calls++;
    for (int64_t i = 0; i < g_path_len; i++) {
        CHECK(p[i] == g_path[i], "path is copied");
    }
    CHECK(p[g_path_len] == '\0', "path is terminated");
}

static int h_stat(const char* p, struct stat* st)
{
    check_path(p);
    if (g_stat_ret == 0) {
        st->st_mode = g_mode;
        st->st_size = g_size;
    }
    return g_stat_ret;
}

static FILE* h_fopen(const char* p, const char* mode)
{
    check_path(p);
    CHECK(mode[0] == 'r' && mode[1] == 'b', "read only");
    if (g_fopen_fails) {
        return NULL;
    }
    g_streams++;
    return g_stream;
}

static size_t h_fread(void* buf, size_t size, size_t n, FILE* fp)
{
    CHECK(fp == g_stream && g_streams == 1 && size == 1, "reads the open stream");
    size_t got = n < g_avail ? n : g_avail;
    for (size_t i = 0; i < got; i++) {
        ((char*)buf)[i] = 'd';
    }
    return got;
}

static int h_fclose(FILE* fp)
{
    CHECK(fp == g_stream && g_streams == 1, "closed exactly once");
    g_streams--;
    return 0;
}

static struct tm* h_localtime_r(const time_t* t, struct tm* out)
{
    CHECK(*t == 1000, "current time is converted");
    if (g_time_fails) {
        return NULL;
    }
    out->tm_gmtoff = g_gmtoff;
    return out;
}

static char g_real[2];

#define malloc h_malloc
#define free h_free
#define open(p, f) h_open(p, f)
#define read(f, b, n) h_read(f, b, n)
#define lseek(f, o, w) h_lseek(f, o, w)
#define close(f) h_close(f)
#define strcmp(a, b) h_strcmp(a, b)
#define stat(p, b) h_stat(p, b)
#define fopen(p, m) h_fopen(p, m)
#define fread(b, s, n, f) h_fread(b, s, n, f)
#define fclose(f) h_fclose(f)
#define ferror(f) ((void)(f), g_stream_err)
#define time(t) (*(t) = 1000)
#define localtime_r(t, o) h_localtime_r(t, o)
#define realpath(p, r) ((void)(r), (p) == NULL ? NULL : g_real)
#ifndef __ohos__
#define __ohos__ 1
#endif
#include TIME_SRC
#undef __ohos__
#undef malloc
#undef free
#undef open
#undef read
#undef lseek
#undef close
#undef strcmp
#undef stat
#undef fopen
#undef fread
#undef fclose
#undef ferror
#undef time
#undef localtime_r
#undef realpath

static void put(int at, uint32_t v)
{
    g_file[at] = (uint8_t)(v >> 24);
    g_file[at + 1] = (uint8_t)(v >> 16);
    g_file[at + 2] = (uint8_t)(v >> 8);
    g_file[at + 3] = (uint8_t)v;
}

/* Header, n index entries, padding, then one data block of 1 + i bytes per zone. Zone i is called "Z<i>". */
static void run_tz(void)
{
    int n = (int)SHAPE(0, MAXN + 1), id_no = (int)SHAPE(4, MAXN + 1);
    g_bad_read = (int)SHAPE(8, 8);
    g_bad_kind = (int)SHAPE(12, 2); /* the bad read fails (0) or is short (1) */
    int fail = (int)SHAPE(16, 2);
    int pad = 1 + (int)SHAPE(20, 3);
#ifdef FIND_LAST_ZONE
    pad = 0; /* the data starts right after the index */
#endif
    int data = HEADER + ENTRY * n + pad;
#ifndef __CPROVER__ /* statics are zero in the single scenario CBMC runs */
    memset(g_file, 0, sizeof(g_file));
#endif
    put(16, (uint32_t)data);
    int off = 0;
    for (int i = 0; i < n; i++) {
        int at = HEADER + ENTRY * i;
        g_file[at] = 'Z';
        g_file[at + 1] = (uint8_t)('0' + i);
        put(at + 40, (uint32_t)off);
        put(at + 44, (uint32_t)(1 + i));
        for (int k = 0; k <= i; k++) {
            g_file[data + off + k] = (uint8_t)any64();
        }
        off += 1 + i;
    }
    g_file_len = data + off;
    char id[ENTRY + 1] = {'Z', (char)('0' + id_no), '\0'};
#ifdef FIND_NAME_UNTERMINATED
    if (n > 0) {
        for (int i = 0; i < ENTRY; i++) {
            id[i] = 'Z';
            g_file[HEADER + i] = 'Z';
        }
        id[ENTRY] = '\0';
    }
#endif
#ifdef FIND_READINT_SHIFT
    if (n > 0) {
        put(HEADER + 44, 0x80000001u);
    }
#endif
#ifdef FIND_OFFSET_OVERFLOW
    if (n > 0) {
        put(HEADER + 40, 0x7fffffffu);
    }
#endif
    g_open_fails = SHAPE(24, 8) == 7;
    heap_reset(fail);
    int64_t len = -7;
    uint8_t* r = CJ_TIME_GetTzDataById(id, &len);
    int expect = !g_open_fails && id_no < n && !g_short && !g_alloc_failed;
    CHECK(g_open_fds == 0, "descriptor balance");
    CHECK((r != NULL) == expect, "a listed zone is found, anything else is refused");
    CHECK(g_heap_live == (r != NULL), "heap balance");
    if (r != NULL) {
        CHECK(len == 1 + id_no, "length of the zone's block");
        for (int k = 0; k <= id_no; k++) {
            CHECK(r[k] == g_file[data + id_no * (id_no + 1) / 2 + k], "bytes of the zone's block");
        }
        h_free(r); /* the caller owns the block */
    } else {
        CHECK(len == -7, "no length without data");
    }
    CHECK(CJ_TIME_GetTzDataById(NULL, &len) == NULL && CJ_TIME_GetTzDataById(id, NULL) == NULL, "NULL arguments");
    CHECK(g_open_fds == 0 && g_heap_live == 0, "NULL arguments open nothing");
}

static void make_path(int64_t len)
{
    char* p = exact((size_t)len); /* not terminated: exactly len bytes */
    for (int64_t i = 0; i < len; i++) {
        p[i] = (char)('a' + i % 26);
    }
    g_path = p;
    g_path_len = len;
    g_os_calls = 0;
}

static void run_path(void)
{
    static const int lens[] = {1, 2, 5, 4095, 4096};
    make_path(lens[SHAPE(0, 5)]);
    static const mode_t modes[] = {S_IFREG, S_IFDIR, S_IFLNK, S_IFIFO};
    g_stat_ret = -(int)choose(2);
    g_mode = modes[choose(4)] | 0644;
    g_size = (off_t)(any64() >> 1);
    int fail = (int)choose(2);
    heap_reset(fail);
    int64_t size = CJ_TIME_GetFileSize(g_path, g_path_len);
    int ok = !fail && g_stat_ret == 0 && (S_ISREG(g_mode) || S_ISLNK(g_mode));
    CHECK(size == (ok ? g_size : -1), "size of a regular file, -1 otherwise");
    CHECK(g_heap_live == 0 && g_os_calls == !fail, "path copy is released");

    char out[4];
    g_stream = (FILE*)(void*)g_real; /* an opaque token, never dereferenced */
    g_fopen_fails = choose(4) == 0;
    g_avail = choose(6);
    g_stream_err = 0;
#ifdef FIND_FREAD_ERROR
    g_stream_err = 1; /* EIO, or EISDIR for a directory: fopen succeeds and fread returns a short count */
#endif
    int64_t cap = (int64_t)choose(6) - 1;
    cap = cap > 4 ? 4 : cap;
    int null_buf = choose(5) == 0;
    fail = (int)choose(2);
    heap_reset(fail);
    int64_t got = CJ_TIME_ReadAllBytesFromFile(g_path, g_path_len, null_buf ? NULL : out, cap);
    int64_t want = null_buf || cap <= 0 || fail || g_fopen_fails ? -1 : (int64_t)((size_t)cap < g_avail ? (size_t)cap : g_avail);
    CHECK(g_stream_err == 0 || got == -1, "a read error is not reported as a short file");
    CHECK(g_stream_err != 0 || got == want, "bytes read, -1 on failure");
    CHECK(g_heap_live == 0 && g_streams == 0, "stream and path are released");
    raw_free((void*)g_path);
}

static void run_bad_path(void)
{
    char c = 'a', out[1];
    heap_reset(0);
    g_os_calls = 0;
    int64_t bad = (int64_t)any64();
    if (bad > 0 && bad <= MAX_PATH_LEN) {
        bad = MAX_PATH_LEN + 1;
    }
    CHECK(CJ_TIME_GetFileSize(&c, bad) == -1 && CJ_TIME_ReadAllBytesFromFile(&c, bad, out, 1) == -1, "bad length");
    CHECK(CJ_TIME_GetFileSize(NULL, 1) == -1 && CJ_TIME_ReadAllBytesFromFile(NULL, 1, out, 1) == -1, "NULL path");
    CHECK(g_alloc_n == 0 && g_os_calls == 0, "refused before any allocation or OS call");
    g_time_fails = (int)choose(2);
    g_gmtoff = (long)choose(26 * 3600) - 12 * 3600;
    CHECK(CJ_TIME_GetLocalTimeOffset() == (g_time_fails ? 0 : g_gmtoff / 60), "offset in minutes");
    CHECK(CJ_TIME_GetRealPath(&c) == g_real && CJ_TIME_GetRealPath(NULL) == NULL, "real path is handed over");
}

static void run_case(unsigned c)
{
    switch (c) {
        case 0: run_tz(); break;
        case 1: run_path(); break;
        default: run_bad_path(); break;
    }
}

int main(void)
{
#ifdef __CPROVER__
    run_case(CBMC_CASE);
#else
    enum { ROUNDS = 120000 };
    for (int i = 1; i <= ROUNDS; i++) {
        reseed(i);
        run_case((unsigned)i % 3);
    }
    printf("harness_time_common: PASS (%d rounds)\n", ROUNDS);
#endif
    return 0;
}
