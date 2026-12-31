/*
 * Direct-source harness: stdlib/libs/std/process/native/process_impl_linux.c
 *
 * /proc is a byte stream owned by the harness; no real file is opened. CBMC proves the parsers over every byte
 * content of a concrete stream length (CBMC_SHAPE). The sscanf based time readers and the 4096-byte buffer growth
 * are covered by the ASan+UBSan loop only, with lengths forced around 4095/4096/8191.
 *
 * Fences around real defects (lifted by -DFIND_*):
 *   FIND_ENV_OOM_TRUNC  no allocation failure inside ReadUntil while an environment snapshot is read (:130)
 *   FIND_EMPTY_ENTRY    no empty string among the environment entries (:97, via :130)
 *   FIND_EMPTY_ARGV0    argv[0] of the inspected process is not empty (:97, via GetProcessCmdline)
 */
#define _GNU_SOURCE
#include <inttypes.h>
#include <limits.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "posix_net_proc_common.h"
#include "../../checked_buffer.h"

enum { STREAM_CAP = 9000, SELF = 42, OTHER = 77 };

typedef struct { const char* data; size_t len, pos; int open; } Stream;
enum { S_ENV, S_CMD, S_STAT, S_BOOT, S_COUNT };
static Stream g_s[S_COUNT];
static int g_open;       /* fopen/fclose balance */
static int g_open_fails; /* bit k: fopen of stream k fails */
static int g_next;       /* stream returned by fopen under CBMC */
static ssize_t g_link_len;

static FILE* h_fopen(const char* path, const char* mode)
{
    int k = g_next;
    VERIFY_ASSERT(mode[0] == 'r');
#ifndef __CPROVER__
    if (strcmp(path, "/proc/stat") == 0) {
        k = S_BOOT;
    } else if (strcmp(path, "/proc/77/environ") == 0) {
        k = S_ENV;
    } else if (strcmp(path, "/proc/77/cmdline") == 0 || strcmp(path, "/proc/42/cmdline") == 0) {
        k = S_CMD;
    } else {
        VERIFY_ASSERT(strcmp(path, "/proc/77/stat") == 0 || strcmp(path, "/proc/42/stat") == 0);
        k = S_STAT;
    }
#endif
    if (g_open_fails >> k & 1) {
        errno = ENOENT;
        return NULL;
    }
    VERIFY_ASSERT(!g_s[k].open);
    g_s[k].open = 1;
    g_s[k].pos = 0;
    g_open++;
    return (FILE*)&g_s[k];
}

static int h_fclose(FILE* fp)
{
    Stream* s = (Stream*)fp;
    VERIFY_ASSERT_MSG(s->open, "fclose of an open stream");
    s->open = 0;
    g_open--;
    return 0;
}

static int h_fgetc(FILE* fp)
{
    Stream* s = (Stream*)fp;
    VERIFY_ASSERT(s->open);
    return s->pos < s->len ? (unsigned char)s->data[s->pos++] : EOF;
}

static char* h_fgets(char* buf, int n, FILE* fp)
{
    Stream* s = (Stream*)fp;
    int i = 0;
    while (i < n - 1 && s->pos < s->len) {
        buf[i] = s->data[s->pos++];
        if (buf[i++] == '\n') {
            break;
        }
    }
    if (i == 0) {
        return NULL;
    }
    buf[i] = '\0';
    return buf;
}

static ssize_t h_readlink(const char* path, char* buf, size_t cap)
{
    VERIFY_ASSERT_MSG(cap == 4095, "one byte is reserved for the terminator");
    if (g_link_len < 0) {
        errno = EACCES;
        return -1;
    }
    for (size_t i = 0; i < (size_t)g_link_len; i++) {
        buf[i] = '/';
    }
    return g_link_len;
}

static int h_format(char* dest, size_t cap, const char* fmt, ...)
{
    VERIFY_ASSERT(dest != NULL && cap == 4096 && fmt[0] == '/');
    dest[0] = 'p';
    dest[1] = '\0';
    return 1;
}

static int h_getpid(void) { return SELF; }
static long h_sysconf(int name) { return name == _SC_CLK_TCK ? 100 : -1; }

#define calloc h_calloc
#define strdup h_strdup
#define free h_free
#define fopen h_fopen
#define fclose h_fclose
#define fgetc h_fgetc
#define fgets h_fgets
#define readlink h_readlink
#define getpid h_getpid
#define sysconf h_sysconf
#ifdef __CPROVER__
#define CJStdFormat h_format
#endif
#include IMPL_SRC
#ifdef __CPROVER__
static void* h_calloc_struct(size_t bytes)
{
    VERIFY_ASSERT(bytes == sizeof(EnvListNode));
    EnvListNode* p = malloc(sizeof(EnvListNode));
    __CPROVER_assume(p != NULL);
    p->env = NULL;
    p->next = NULL;
    return p;
}
#endif

/* The two externals live in process_ffi_unix.c, which has its own harness. */
void FreeTwoDimensionalArray(char** a)
{
    if (a != NULL) {
        for (char** p = a; *p != NULL; ++p) {
            free(*p);
        }
        free(a);
    }
}

char** GetCurrentProcessEnvironment(int32_t pid)
{
    VERIFY_ASSERT(pid == SELF);
    return calloc(1, sizeof(char*));
}

static void check_clean(void)
{
    VERIFY_ASSERT_MSG(g_heap_live == 0, "heap balance");
    VERIFY_ASSERT_MSG(g_open == 0, "fopen/fclose balance");
}

/* Number of strings in data[0..n) and check that a[] is exactly that list, starting at string `skip`. */
static void check_list(char** a, const char* data, size_t n, size_t skip)
{
    size_t k = 0;
    size_t start = 0;
    for (size_t i = 0; i < n; i++) {
        if (data[i] == '\0') {
            if (k >= skip) {
                VERIFY_ASSERT_MSG(a[k - skip] != NULL, "no string is lost");
                for (size_t j = start; j <= i; j++) {
                    VERIFY_ASSERT_MSG(a[k - skip][j - start] == data[j], "string content");
                }
            }
            k++;
            start = i + 1;
        }
    }
    VERIFY_ASSERT_MSG(a[k - skip] == NULL, "list is NULL-terminated at the right place");
}

static void run_command(char* buf, size_t n)
{
    char* cmd = GetCommand(buf, n);
    int valid = n != 0 && buf[n - 1] == '\0';
    VERIFY_ASSERT((cmd != NULL) == (valid && !g_alloc_failed));
    if (cmd != NULL) {
        for (size_t i = 0;; i++) {
            VERIFY_ASSERT(cmd[i] == buf[i]);
            if (cmd[i] == '\0') {
                break;
            }
        }
        free(cmd);
    }
    check_clean();
}

static void run_arguments(char* buf, size_t n)
{
    char** args = GetArguments(buf, n);
    int valid = n != 0 && buf[n - 1] == '\0';
    VERIFY_ASSERT_MSG((args != NULL) == (valid && !g_alloc_failed), "NULL exactly for a bad block or a failed calloc");
    if (args != NULL) {
        check_list(args, buf, n, 1);
        FreeTwoDimensionalArray(args);
    }
    check_clean();
}

static void run_command_line(size_t argc)
{
    char a0[2] = {(char)choose(256), 0}, a1[2] = {(char)choose(256), 0}, cmd[2] = {(char)choose(256), 0};
    char* args[3] = {argc > 0 ? a0 : NULL, argc > 1 ? a1 : NULL, NULL};
    char** line = GetCommandLine(choose(8) ? cmd : NULL, choose(8) ? args : NULL);
    if (line != NULL) {
        VERIFY_ASSERT(!g_alloc_failed && line[0][0] == cmd[0] && line[argc + 1] == NULL);
        VERIFY_ASSERT((argc < 1 || line[1][0] == a0[0]) && (argc < 2 || line[2][0] == a1[0]));
        FreeTwoDimensionalArray(line);
    }
    check_clean();
}

static void run_environment(const char* data, size_t n)
{
    g_next = S_ENV;
    g_s[S_ENV] = (Stream){data, n, 0, 0};
    char** env = GetEnvironment(OTHER);
    if (g_open_fails >> S_ENV & 1) {
        VERIFY_ASSERT(env == NULL);
    } else if (!g_alloc_failed) {
        VERIFY_ASSERT(env != NULL);
        check_list(env, data, n, 0);
    }
#ifdef FIND_ENV_OOM_TRUNC
    VERIFY_ASSERT_MSG(!g_alloc_failed || env == NULL, "out of memory must not yield a truncated environment");
#endif
    FreeTwoDimensionalArray(env);
    check_clean();
}

static void run_cwd(void)
{
    char* wd = GetWorkingDirectory(OTHER);
    VERIFY_ASSERT((wd != NULL) == (g_link_len >= 0 && !g_alloc_failed));
    if (wd != NULL) {
        VERIFY_ASSERT_MSG(wd[g_link_len] == '\0', "working directory is terminated");
        free(wd);
    }
    check_clean();
}

#ifdef __CPROVER__
/* CBMC_SHAPE = length + 8 * NUL-position mask + 256 * failing allocation (cases 1 and 3; else just the length).
 * The parsers only distinguish NUL from non-NUL, so enumerating every layout covers all contents of that length. */
int main(void)
{
    enum { N = CBMC_SHAPE & 7, NULS = CBMC_SHAPE >> 3 & 31, FAIL = CBMC_SHAPE >> 8 };
    size_t n = N;
    char data[N + 1];
    for (size_t i = 0; i < n; i++) {
        data[i] = (char)nondet_uchar();
#if CBMC_CASE == 1 || CBMC_CASE == 3
        data[i] = NULS >> i & 1 ? '\0' : (char)('a' + i); /* the parsers branch on NUL only */
#endif
    }
    heap_reset(CBMC_CASE == 1 || CBMC_CASE == 3 ? FAIL : (int)choose(8));
    switch (CBMC_CASE) {
        case 0: run_command(data, n); break;
        case 1: run_arguments(data, n); break;
        case 2: run_command_line(n); break;
        case 3:
            /* shapes respect the kernel contract (block ends with NUL) and the no-empty-entry fence */
            g_open_fails = (int)choose(2);
            run_environment(data, n);
            break;
        default:
            g_link_len = (ssize_t)n - 1;
            run_cwd();
            break;
    }
    return 0;
}
#else
static char g_env[STREAM_CAP], g_cmd[STREAM_CAP], g_stat[400], g_boot[200];

/* NUL-terminated strings with total length n; empty strings only when allowed (allow bit 0: first, bit 1: others). */
static void fill_strings(char* out, size_t n, int allow_first, int allow_rest)
{
    unsigned density = choose(2) ? 6 : 6000;
    size_t start = 0;
    for (size_t i = 0; i < n; i++) {
        int may_end = i > start || (start == 0 ? allow_first : allow_rest);
        out[i] = may_end && choose(density) == 0 ? '\0' : (char)(1 + choose(255));
        if (out[i] == '\0') {
            start = i + 1;
        }
    }
    if (n != 0) {
        out[n - 1] = '\0';
        if (n > 1 && out[n - 2] == '\0' && !(allow_first && allow_rest)) {
            out[n - 2] = 'x';
        }
    }
}

static size_t pick_len(void)
{
    static const size_t edge[] = {2, 4094, 4095, 4096, 4097, 8190, 8191, 8192, 8193};
    return choose(12) == 0 ? edge[choose(9)] : (choose(20) == 0 ? 0 : 2 + choose(40));
}

static void run_info(int32_t pid)
{
    unsigned long long ut = choose(1u << 30), st = choose(1u << 30), start = choose(1u << 30);
    int bad_stat = choose(16) == 0;
    int n = snprintf(g_stat, sizeof(g_stat), "%d (a) b%c S 1 2 3 4 5 6 7 8 9 10 %llu %llu 1 2 3 4 5 6 %llu 9\n", pid,
        bad_stat ? '(' : ')', ut, st, start);
    if (bad_stat && choose(2)) {
        n = 0;
    }
    g_s[S_STAT] = (Stream){g_stat, (size_t)n, 0, 0};
    long long btime = choose(4) ? (long long)choose(2000000000) : -1;
    n = snprintf(g_boot, sizeof(g_boot), "cpu 1 2\nintr 5\n%s%lld\nx 1\n", choose(8) ? "btime " : "btime x", btime);
    g_s[S_BOOT] = (Stream){g_boot, (size_t)n, 0, 0};
    int stat_ok = !(g_open_fails >> S_STAT & 1) && g_s[S_STAT].len != 0;
    int64_t boot = CJ_OS_GetStartTimeFromBoot(pid);
    int64_t want = (int64_t)start * 10;
    VERIFY_ASSERT(boot == -1 || (stat_ok && llabs(boot - want) <= 1));
    int64_t user = CJ_OS_GetUserTime(pid), sys = CJ_OS_GetSystemTime(pid);
    VERIFY_ASSERT((user == -1) == (boot == -1) && (sys == -1) == (boot == -1));
    VERIFY_ASSERT(boot == -1 || (llabs(user - (int64_t)ut * 10) <= 1 && llabs(sys - (int64_t)st * 10) <= 1));
    int64_t epoch = CJ_OS_GetStartTimeFromUnixEpoch(pid);
    VERIFY_ASSERT(epoch == -1 || (btime >= 0 && epoch == btime * 1000 + boot));
    int8_t alive = CJ_OS_GetProcessAliveStatus(pid, boot);
    VERIFY_ASSERT(alive == (boot == -1 ? PROCESS_STATUS_NOT_EXIST : PROCESS_STATUS_ALIVE));
    VERIFY_ASSERT(boot <= 0 || CJ_OS_GetProcessAliveStatus(pid, boot + 1) == PROCESS_STATUS_PID_REUSED);

    heap_reset(choose(2) ? 0 : 1 + (int)choose(14));
    ProcessInfo* info = CJ_OS_GetProcessInfoByPid(pid);
    VERIFY_ASSERT((info == NULL) == (boot == -1 || (g_alloc_failed && g_alloc_n == 1)));
    if (info != NULL) {
        size_t clen = g_s[S_CMD].len;
        int readable = !(g_open_fails >> S_CMD & 1) && clen != 0;
        if (!g_alloc_failed && readable) {
            VERIFY_ASSERT_MSG(info->command != NULL && info->arguments != NULL && info->commandLine != NULL,
                "a readable command line is reported");
            check_list(info->commandLine, g_cmd, clen, 0);
            check_list(info->arguments, g_cmd, clen, 1);
        }
        CJ_OS_FreeProcessInfo(info);
    }
    check_clean();
}

int main(void)
{
    enum { ROUNDS = 12000 };
    int empty_first = 0, empty_env = 0;
#ifdef FIND_EMPTY_ARGV0
    empty_first = 1;
#endif
#ifdef FIND_EMPTY_ENTRY
    empty_env = 1;
#endif
    CJ_OS_FreeProcessInfo(NULL);
    for (int i = 1; i <= ROUNDS; i++) {
        reseed(i);
        size_t en = pick_len(), cn = pick_len();
        fill_strings(g_env, en, empty_env, empty_env);
        fill_strings(g_cmd, cn, empty_first, 1);
        g_open_fails = choose(3) ? 0 : (int)choose(16);
        g_link_len = choose(4) ? (ssize_t)choose(60) - 1 : 4095;
        g_s[S_CMD] = (Stream){g_cmd, cn, 0, 0};
        char* tight = exact(cn); /* exact-size copy: any over-read is reported */
        memcpy(tight, g_cmd, cn);
        if (cn != 0 && choose(8) == 0) {
            tight[cn - 1] = 'z';
        }
        heap_reset((int)choose(6));
        run_command(tight, cn);
        heap_reset((int)choose(6));
        run_arguments(tight, cn);
        raw_free(tight);
        heap_reset((int)choose(6));
        run_command_line(choose(3));
        heap_reset(choose(2) ? 0 : (int)choose(8));
        run_environment(g_env, en);
        heap_reset((int)choose(3));
        run_cwd();
        heap_reset(0);
        run_info(choose(2) ? SELF : OTHER);
    }
    printf("harness_process_impl_linux: PASS (%d rounds)\n", ROUNDS);
    return 0;
}
#endif
