/*
 * Direct-source harness: stdlib/libs/std/regex/native/regex_match.c
 *
 * PCRE2 is replaced by a model (pcre2.h here) with counted objects: what matches where is a table chosen by the harness,
 * so the wrapper's own work is checked - handle reference counts across both compile caches, ownership of the
 * thread-local match data, JIT publication, engine fallback, batching, and progress after empty matches. pthread calls
 * are served by a single-threaded model that checks lock discipline and can fail key creation and pthread_setspecific.
 *
 * CBMC proves the bounded entry points on a directly built handle; the 64-slot caches run under the sanitizers only.
 * Fences (lifted by FIND_* probes): matching never fails with PCRE2_ERROR_HEAPLIMIT and only known error codes are
 * turned into text.
 */
#define _GNU_SOURCE
#include <limits.h>
#include <pthread.h>
#include <stdatomic.h>
#include "remaining_common.h"
#include "pcre2.h"

struct pcre2_code { uint32_t options, captures; int jit, freed; size_t length; };
struct pcre2_match_context { int limits; const void* stack; };
struct pcre2_jit_stack { int alive; };
struct pcre2_match_data { uint32_t count; PCRE2_SIZE* ovector; };

enum { MAX_SUBJECT = 6 };
typedef struct { int rc; PCRE2_SIZE start, end; int interp_error, jit_error; } Outcome;
static Outcome g_table[MAX_SUBJECT + 1]; /* outcome of a match attempt starting at this offset */
static const unsigned char* g_subject;
static size_t g_length;
static int g_objects;     /* live PCRE2 objects */
static uint32_t g_captures = 1;
static int g_jit_config, g_jit_ok, g_big_code, g_syntax_error, g_matches;
static uint8_t g_names[8];

static void* pcre_new(size_t n)
{
    if (alloc_fails()) {
        return NULL;
    }
    g_objects++;
    return exact(n);
}
static void pcre_del(void* p)
{
    g_objects--;
    raw_free(p);
}

pcre2_code* pcre2_compile(PCRE2_SPTR p, PCRE2_SIZE n, uint32_t options, int* error, PCRE2_SIZE* at, void* ctx)
{
    volatile unsigned sum = 0;
    for (size_t i = 0; i < n; i++) {
        CHECK(p[i] != 0, "an embedded NUL ends the pattern");
        sum += p[i];
    }
    *error = g_syntax_error ? 101 : 121;
    *at = n;
    pcre2_code* code = g_syntax_error ? NULL : pcre_new(sizeof(*code));
    if (code != NULL) {
        *code = (pcre2_code){options, g_captures, 0, 0, n};
        *error = 100;
    }
    return code;
}
pcre2_code* pcre2_code_copy(const pcre2_code* code)
{
    pcre2_code* copy = pcre_new(sizeof(*copy));
    if (copy != NULL) {
        *copy = *code;
    }
    return copy;
}
void pcre2_code_free(pcre2_code* code)
{
    if (code != NULL) {
        code->freed = 1;
        pcre_del(code);
    }
}
int pcre2_pattern_info(const pcre2_code* code, uint32_t what, void* where)
{
    switch (what) {
        case PCRE2_INFO_CAPTURECOUNT: *(uint32_t*)where = code->captures; return 0;
        case PCRE2_INFO_ALLOPTIONS: *(uint32_t*)where = code->options; return 0;
        case PCRE2_INFO_NEWLINE: *(uint32_t*)where = PCRE2_NEWLINE_LF; return 0;
        case PCRE2_INFO_NAMECOUNT: *(uint32_t*)where = 2; return 0;
        case PCRE2_INFO_NAMEENTRYSIZE: *(uint32_t*)where = 4; return 0;
        case PCRE2_INFO_NAMETABLE: *(PCRE2_SPTR*)where = g_names; return 0;
        case PCRE2_INFO_SIZE: *(size_t*)where = g_big_code ? 5000 : 200; return 0;
        case PCRE2_INFO_JITSIZE: *(size_t*)where = code->jit ? 64 : 0; return 0;
        default: return -55; /* PCRE2_ERROR_UNSET: no explicit limits */
    }
}
int pcre2_config(uint32_t what, void* where)
{
    CHECK(what == PCRE2_CONFIG_JIT, "configuration query");
    *(uint32_t*)where = (uint32_t)g_jit_config;
    return 0;
}
int pcre2_jit_compile(pcre2_code* code, uint32_t options)
{
    code->jit = g_jit_ok;
    return g_jit_ok ? 0 : PCRE2_ERROR_NOMEMORY;
}
pcre2_jit_stack* pcre2_jit_stack_create(size_t lo, size_t hi, void* ctx)
{
    CHECK(lo <= hi, "stack sizes");
    return pcre_new(sizeof(pcre2_jit_stack));
}
void pcre2_jit_stack_assign(pcre2_match_context* ctx, void* callback, void* stack) { ctx->stack = stack; }
void pcre2_jit_stack_free(pcre2_jit_stack* stack) { pcre_del(stack); }
pcre2_match_context* pcre2_match_context_create(void* general)
{
    pcre2_match_context* ctx = pcre_new(sizeof(*ctx));
    if (ctx != NULL) {
        *ctx = (pcre2_match_context){0, NULL};
    }
    return ctx;
}
void pcre2_match_context_free(pcre2_match_context* ctx) { pcre_del(ctx); }
int pcre2_set_match_limit(pcre2_match_context* ctx, uint32_t limit) { ctx->limits |= 1; return 0; }
int pcre2_set_recursion_limit(pcre2_match_context* ctx, uint32_t limit) { ctx->limits |= 2; return 0; }
pcre2_match_data* pcre2_match_data_create(uint32_t pairs, void* general)
{
    CHECK(pairs > 0, "at least one pair");
    pcre2_match_data* md = pcre_new(sizeof(*md));
    if (md != NULL) {
        md->count = pairs;
        md->ovector = exact((size_t)pairs * 2 * sizeof(PCRE2_SIZE));
    }
    return md;
}
pcre2_match_data* pcre2_match_data_create_from_pattern(const pcre2_code* code, void* general)
{
    return pcre2_match_data_create(code->captures + 1, general);
}
void pcre2_match_data_free(pcre2_match_data* md)
{
    if (md != NULL) {
        raw_free(md->ovector);
        pcre_del(md);
#ifdef NEGATIVE_CONTROL_LEAK
        g_objects++; /* mutation: the released match data still counts as live */
#endif
    }
}
PCRE2_SIZE* pcre2_get_ovector_pointer(pcre2_match_data* md) { return md->ovector; }
uint32_t pcre2_get_ovector_count(pcre2_match_data* md) { return md->count; }

int pcre2_match(const pcre2_code* code, PCRE2_SPTR subject, PCRE2_SIZE length, PCRE2_SIZE offset, uint32_t options,
    pcre2_match_data* md, pcre2_match_context* ctx)
{
    CHECK(!code->freed && ctx->limits == 3, "live code, both limits set");
    CHECK(!code->jit || ctx->stack != NULL, "JIT code runs on its own stack");
    CHECK(subject != NULL && length == g_length && offset <= length, "offset lies in the subject");
    CHECK(length == 0 || subject == g_subject, "subject is forwarded");
    CHECK(md->count > code->captures, "every group has a pair");
    CHECK(++g_matches <= 4 * (MAX_SUBJECT + 2), "the scan terminates");
    const Outcome* o = &g_table[offset];
    int error = code->jit ? o->jit_error : o->interp_error;
    if (error != 0) {
        return error;
    }
    if (o->rc > 0) {
        for (int i = 0; i < o->rc; i++) {
            md->ovector[2 * i] = o->start;
            md->ovector[2 * i + 1] = o->end;
        }
    }
    return o->rc;
}

static int text_exists(int code) { return (code >= 100 && code <= 220) || (code < 0 && code >= -70); }
int pcre2_get_error_message(int code, unsigned char* buf, PCRE2_SIZE size)
{
    if (!text_exists(code)) {
        return PCRE2_ERROR_BADDATA; /* like PCRE2 10.46: the buffer is left untouched */
    }
    CHECK(size > 3, "room for a message");
    buf[0] = 'm';
    buf[1] = '\0';
    return 1;
}

/* pthread model */
static int g_locks, g_once_done, g_key_fails, g_set_fails;
static void (*g_dtor)(void*);
static void* g_tls_value;
static atomic_uchar* g_waited_state;
static void h_lock(void) { CHECK(g_locks == 0, "locks do not nest"); g_locks++; }
static void h_unlock(void) { CHECK(g_locks == 1, "unlock follows lock"); g_locks--; }
static int h_once(void (*init)(void))
{
    if (!g_once_done) {
        g_once_done = 1;
        init();
    }
    return 0;
}
static int h_key_create(void (*dtor)(void*))
{
    g_dtor = dtor;
    return g_key_fails;
}
static int h_setspecific(const void* value)
{
    if (g_set_fails) {
        return 12;
    }
    g_tls_value = (void*)value;
    return 0;
}
static void h_cond_wait(void);

#define malloc h_malloc
#define calloc h_calloc
#define free h_free
#define pthread_mutex_lock(m) ((void)(m), h_lock())
#define pthread_mutex_unlock(m) ((void)(m), h_unlock())
#define pthread_cond_wait(c, m) ((void)(c), h_cond_wait())
#define pthread_cond_broadcast(c) ((void)(c))
#define pthread_once(o, f) ((void)(o), h_once(f))
#define pthread_key_create(k, d) ((void)(k), h_key_create(d))
#define pthread_setspecific(k, v) ((void)(k), h_setspecific(v))
#ifdef __CPROVER__
/* CBMC's built-in memcpy loses the contents when the size is symbolic, which makes the copied ovector arbitrary.
 * Whole offset pairs are therefore copied one by one; every access is still pointer-checked, and the size still
 * comes from the production call. Any other size uses the built-in. Native builds use the real memcpy. */
typedef struct { size_t a, b; } OffsetPair;
static void* pair_memcpy(void* to, const void* from, size_t n)
{
    if (n % sizeof(OffsetPair) != 0 || n > 3 * sizeof(OffsetPair)) {
        return memcpy(to, from, n);
    }
    for (size_t i = 0; i < n / sizeof(OffsetPair); i++) {
        ((OffsetPair*)to)[i] = ((const OffsetPair*)from)[i];
    }
    return to;
}
#define memcpy pair_memcpy
#endif
#include REGEX_SRC
#ifdef __CPROVER__
#undef memcpy
#endif
#undef malloc
#undef calloc
#undef free

/* The thread that was compiling finishes while we wait; it publishes DISABLED. */
static void h_cond_wait(void)
{
    CHECK(g_locks == 1 && g_waited_state != NULL, "waiting holds the lock");
    atomic_store(g_waited_state, JIT_DISABLED);
}

static void thread_exit(void)
{
    if (g_tls_value != NULL) {
        void* v = g_tls_value;
        g_tls_value = NULL;
        g_dtor(v);
    }
    CHECK(threadMatchContext == NULL, "no pointer to a released context survives");
}

static RegexHandle* make_handle(uint32_t captures, uint32_t options, int state)
{
    RegexHandle* h = exact(sizeof(*h));
    pcre2_code* code = exact(sizeof(*code));
    *code = (pcre2_code){options, captures, 0, 0, 1};
    h->re = code;
    h->jit = NULL;
    atomic_init(&h->refs, 1);
    atomic_init(&h->jitState, (unsigned char)state);
    h->ovecCount = captures + 1;
    h->usesUtf = (options & PCRE2_UTF) != 0;
    h->usesLF = true;
    h->isAnchored = (options & PCRE2_ANCHORED) != 0;
    g_objects++;
    g_heap_live++;
    return h;
}

static void begin(int fail_at)
{
    heap_reset(fail_at);
    g_matches = 0;
    g_once_done = 0;
    unsigned fault = SHAPE(28, 16);
    g_key_fails = fault == 1;
    g_set_fails = fault == 2;
    matchContextKeyStatus = 0;
}

static void end(void)
{
    heap_reset(0);
    thread_exit();
    CHECK(g_locks == 0, "every lock is released");
    CHECK(g_heap_live == 0 && g_objects == 0, "everything is released");
}

static unsigned char* make_subject(size_t length)
{
    static const unsigned char bytes[] = {'a', 0xC3, 0xA9, 0x80, 'b'};
    unsigned char* s = exact(length);
    for (size_t i = 0; i < length; i++) {
        s[i] = bytes[choose(5)];
    }
    g_subject = s;
    g_length = length;
    return s;
}

/* Matches start at or after the attempt and do not run backwards (PCRE2 rejects \K in lookarounds by default). */
static void make_table(uint32_t captures, int limits)
{
    for (size_t o = 0; o <= g_length; o++) {
        size_t s = o + choose((unsigned)(g_length - o) + 1);
        size_t e = s + choose((unsigned)(g_length - s) + 1);
        g_table[o] = (Outcome){choose(4) == 0 ? PCRE2_ERROR_NOMATCH : 1 + (int)choose(captures + 1), s, e, 0, 0};
        if (limits && choose(4) == 0) {
            g_table[o].interp_error = choose(2) ? PCRE2_ERROR_MATCHLIMIT : PCRE2_ERROR_RECURSIONLIMIT;
        }
        if (choose(4) == 0) {
            g_table[o].jit_error = choose(2) ? PCRE2_ERROR_JIT_STACKLIMIT : PCRE2_ERROR_MATCHLIMIT;
        }
#ifdef FIND_HEAPLIMIT
        g_table[o].interp_error = PCRE2_ERROR_HEAPLIMIT; /* e.g. a pattern starting with (*LIMIT_HEAP=0) */
#endif
    }
}

static size_t next_offset(size_t s, size_t e, bool utf) /* reference: one character past an empty match */
{
    if (s != e) {
        return e;
    }
    if (e == g_length) {
        return PCRE2_UNSET;
    }
    e++;
    while (utf && e < g_length && (g_subject[e] & 0xC0) == 0x80) {
        e++;
    }
    return e;
}

static int is_reported(int64_t rc)
{
    return rc == PCRE2_ERROR_NOMEMORY || rc == PCRE2_ERROR_MATCHLIMIT || rc == PCRE2_ERROR_RECURSIONLIMIT;
}

static void run_next_offset(void)
{
    unsigned char* s = make_subject(SHAPE(0, MAX_SUBJECT + 1));
    size_t a = choose((unsigned)g_length + 1), b = a + choose((unsigned)(g_length - a) + 1);
    PCRE2_SIZE ov[2] = {a, b};
    bool utf = choose(2);
    size_t n = NextMatchOffset(s, g_length, ov, utf);
    CHECK(n == next_offset(a, b, utf), "next attempt");
    CHECK(n == PCRE2_UNSET || (n <= g_length && (n > a)), "the scan advances and stays in the subject");
    raw_free(s);
}

/* Count, MatchBatch, MatchSpan and MatchGroups against the table. */
static void run_scan(void)
{
    static const int states[] = {JIT_COLD, JIT_WARM, JIT_COMPILING, JIT_DISABLED};
    unsigned api = SHAPE(0, 4);
    size_t length = SHAPE(4, MAX_SUBJECT + 1);
    uint32_t captures = SHAPE(8, 3);
    int state = states[SHAPE(12, 4)];
    int fail = (int)SHAPE(16, 7), limits = (int)SHAPE(20, 2);
    begin(fail);
    unsigned char* s = make_subject(length);
    make_table(captures, limits);
    uint32_t options = (choose(2) ? PCRE2_UTF : 0) | (choose(4) == 0 ? PCRE2_ANCHORED : 0);
    RegexHandle* h = make_handle(captures, options, state);
    g_waited_state = &h->jitState;
    g_jit_ok = (int)choose(2);
    const unsigned char* arg = length == 0 ? NULL : s; /* empty managed strings have no storage */
    int no_context = g_key_fails || g_set_fails || g_alloc_failed;
    if (api < 2) {
        size_t offset = choose((unsigned)length + 1), at = offset;
        int64_t want = 0, limit = api == 0 ? INT64_MAX : (int64_t)choose(4) - 1;
        int64_t cap = limit > 0 && limit < CJ_REGEX_BATCH_SIZE ? limit : INT64_MAX;
        pcre2_match_data* own = SHAPE(24, 2) ? CJ_REGEX_CreateMatchData(h) : NULL;
        MatchBatch* batch = exact(sizeof(*batch));
        int64_t got = api == 0 ? CJ_REGEX_Count(h, arg, length, offset, length, own)
                               : CJ_REGEX_MatchBatch(h, arg, length, &offset, own, limit, batch);
        while (want < cap && at != PCRE2_UNSET && g_table[at].rc > 0) {
            CHECK(api == 0 || want >= got || (batch->spans[want].start == g_table[at].start &&
                  batch->spans[want].end == g_table[at].end && batch->spans[want].matchedPairs ==
                  (size_t)g_table[at].rc), "spans are the matches, in order");
            at = next_offset(g_table[at].start, g_table[at].end, h->usesUtf);
            want++;
        }
#ifdef FIND_HEAPLIMIT
        CHECK(got < 0, "an exhausted heap limit is an error, not the end of the matches");
#endif
        CHECK(got < 0 ? is_reported(got) : got == want, "every match is found exactly once");
        CHECK(got >= 0 || limits || g_alloc_failed || no_context, "errors come only from limits or memory");
        CHECK(api == 0 || got < 0 || (want < cap ? offset == PCRE2_UNSET : offset == at), "resume position");
        raw_free(batch);
        CJ_REGEX_FreeMatchData(own);
    } else {
        size_t offset = choose((unsigned)length + 1);
        bool anchored = choose(2);
        uint32_t pairs = choose(4);
        PCRE2_SIZE* out = exact(pairs * 2 * sizeof(PCRE2_SIZE));
        MatchSpan span = {77, 77, 77};
        int64_t got = api == 2 ? CJ_REGEX_MatchSpan(h, arg, length, offset, anchored, choose(4) ? &span : NULL)
                               : CJ_REGEX_MatchGroups(h, arg, length, offset, anchored, pairs ? out : NULL, pairs);
        CHECK(got == g_table[offset].rc || got == g_table[offset].interp_error || got == PCRE2_ERROR_NOMEMORY,
              "engine result, or the interpreter's error");
        CHECK(got != PCRE2_ERROR_NOMEMORY || no_context || g_alloc_failed, "no spurious memory error");
        if (got > 0 && api == 3 && pairs > 0) {
            CHECK(out[0] == g_table[offset].start && out[1] == g_table[offset].end, "whole match");
        }
        CHECK(got > 0 || span.start == 77, "no span without a match");
        raw_free(out);
    }
    MatchContext* tls = GetExistingThreadState();
    CHECK(tls == NULL || tls->matchData == NULL || tls->ovecCount == tls->matchData->count, "cached capacity is exact");
    CHECK(h->refs == 1 && (h->jitState != JIT_COMPILING || state == JIT_COMPILING), "no compilation is left open");
    CJ_REGEX_FreeCode(h);
    raw_free(s);
    end();
}

static void run_text(void)
{
    int code = (int)choose(400) - 150;
    heap_reset((int)choose(2));
#ifndef FIND_ERRORMSG_UNINIT
    if (text_exists(code))
#endif
    {
        unsigned char* m = CJ_REGEX_GetErrorMsg(code);
        CHECK((m == NULL) == g_alloc_failed, "NULL exactly without memory");
        CHECK(m == NULL || m[0] == '\0' || (m[0] == 'm' && m[1] == '\0'), "the message is initialised text");
        h_free(m);
    }
    heap_reset((int)choose(2));
    RegexHandle* h = make_handle(2, 0, JIT_DISABLED);
    NamedTableInfo* info = CJ_REGEX_GetNameTableInfo(h);
    CHECK((info == NULL) == g_alloc_failed, "NULL exactly without memory");
    CHECK(info == NULL || (info->nameCount == 2 && info->nameEntrySize == 4 && info->nameTable == g_names), "names");
    h_free(info);
    CHECK(CJ_REGEX_GetCaptureCount(h) == 2 && CJ_REGEX_UsesLF(h) && !CJ_REGEX_UsesUtf(h), "properties");
    CJ_REGEX_FreeCode(h);
    CJ_REGEX_FreeCode(NULL);
    CHECK(g_heap_live == 0 && g_objects == 0, "everything is released");
}

#ifndef __CPROVER__
/* Several compilations on one or two threads: both caches, evictions, embedded NULs, every allocation failing once. */
static void run_compile(void)
{
    enum { STEPS = 12 };
    RegexHandle* held[STEPS] = {0};
    begin((int)choose(40));
    g_jit_config = (int)choose(2);
    for (int i = 0; i < STEPS; i++) {
        size_t n = choose(8) == 0 ? CJ_REGEX_CACHE_PATTERN_LIMIT + choose(2) : choose(4);
        unsigned char* p = exact(n);
        for (size_t k = 0; k < n; k++) {
            p[k] = (unsigned char)(choose(12) == 0 ? 0 : 'a' + (n > 4 ? k % 7 : choose(3)));
        }
        const unsigned char* nul = memchr(p, 0, n);
        size_t effective = nul != NULL ? (size_t)(nul - p) : n;
        uint32_t options = choose(2) ? PCRE2_UTF : 0;
        g_syntax_error = choose(10) == 0;
        g_big_code = choose(6) == 0;
        RegexHandle* h = CJ_REGEX_TryCompileCached(n ? p : NULL, n, options);
        CHECK(h == NULL || nul == NULL, "an embedded NUL never hits the cache");
        if (h == NULL) {
            CompileResult r;
            CJ_REGEX_Compile(n ? p : NULL, n, options, &r);
            h = r.re;
            CHECK((h != NULL) == (r.errorCode == 0), "a handle exactly on success");
            CHECK(h != NULL || g_syntax_error || g_alloc_failed, "compilation fails only for a reason");
        }
        if (h != NULL) {
            CHECK(h->re->length == effective && h->re->options == options, "the handle belongs to this pattern");
            CHECK(!h->re->freed && h->refs >= 1 && h->ovecCount == g_captures + 1, "the handle is alive");
        }
        held[i] = h;
        raw_free(p);
        unsigned drop = choose(STEPS);
        CJ_REGEX_FreeCode(held[drop]);
        held[drop] = NULL;
        if (choose(10) == 0) {
            thread_exit(); /* a new thread continues with the shared cache */
        }
    }
    g_syntax_error = 0;
    for (int i = 0; i < STEPS; i++) {
        CHECK(held[i] == NULL || (!held[i]->re->freed && held[i]->refs >= 1), "held handles outlive cache eviction");
        CJ_REGEX_FreeCode(held[i]);
    }
    for (int i = 0; i < CJ_REGEX_CACHE_SLOTS; i++) { /* the process-wide cache keeps one reference per slot */
        CJ_REGEX_FreeCode(compileCache[i].handle);
        compileCache[i].handle = NULL;
    }
    end();
}
#endif

static void run_case(unsigned c)
{
    switch (c) {
        case 0: run_next_offset(); break;
        case 1: run_scan(); break;
        case 2: run_text(); break;
#ifndef __CPROVER__
        default: run_compile(); break;
#endif
    }
}

int main(void)
{
#ifdef __CPROVER__
    run_case(CBMC_CASE);
#else
    enum { ROUNDS = 100000 };
    for (int i = 1; i <= ROUNDS; i++) {
        reseed(i);
        run_case((unsigned)i & 3);
        run_scan();
    }
    printf("harness_regex_match: PASS (%d rounds)\n", ROUNDS);
#endif
    return 0;
}
