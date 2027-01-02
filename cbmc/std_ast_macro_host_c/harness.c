// Contracts for the nine CJ_* entry points of std.ast's macro_host_bridge.c.
// SOURCE names the production file (or a mutated copy). It is included so the
// harness can reset and inspect the two file-static atomics.
#include <setjmp.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#ifdef MODEL
#define CHECK(condition, name) __CPROVER_assert(condition, name)
#define ASSUME(condition) __CPROVER_assume(condition)
uint64_t nondet_u64(void);
#else
#define CHECK(condition, name)                                                                                         \
    do {                                                                                                               \
        if (!(condition)) {                                                                                            \
            fprintf(stderr, "CHECK failed: %s\n", name);                                                               \
            _Exit(1);                                                                                                  \
        }                                                                                                              \
    } while (0)
#define ASSUME(condition)                                                                                              \
    do {                                                                                                               \
        if (!(condition)) {                                                                                            \
            longjmp(g_trial, 1);                                                                                       \
        }                                                                                                              \
    } while (0)
static jmp_buf g_trial;
static uint64_t g_seed = 0x9e3779b97f4a7c15u;
static uint64_t nondet_u64(void)
{
    g_seed ^= g_seed << 13;
    g_seed ^= g_seed >> 7;
    g_seed ^= g_seed << 17;
    return g_seed >> 8;
}
#endif
#define nondet_bool() ((nondet_u64() & 1) != 0)

static int g_ownerStatus;
static int g_prepares;
static int g_live;

static void harness_abort(void)
{
    CHECK(g_prepares > 0 && g_ownerStatus != 0, "process stops only after a registrar conflict");
#ifndef MODEL
    g_live = 0;
#endif
    ASSUME(0);
}

static void* harness_malloc(size_t size)
{
    void* block = nondet_bool() ? NULL : malloc(size);
#ifdef MODEL
    __CPROVER_assume(block == NULL || size > 0);
#endif
    g_live += block != NULL;
    return block;
}

static void harness_free(void* block)
{
    CHECK(block != NULL && g_live == 1, "task storage is released once");
    g_live--;
    free(block);
}

// Each atomic access checks its memory order, then first lets a rival
// registration run. The production calls make one atomic access each, so this
// covers every order in which two of them can take effect.
static void Interfere(void);

static void CheckLoad(memory_order order)
{
    CHECK(order == memory_order_acquire || order == memory_order_seq_cst, "published pointers are read with acquire");
    Interfere();
}

static void CheckStore(memory_order order)
{
    CHECK(order == memory_order_release || order == memory_order_acq_rel || order == memory_order_seq_cst,
        "pointers are published with release");
    Interfere();
}

#ifdef __clang__
#define EXCHANGE(object, expected, desired, success, failure)                                                          \
    __c11_atomic_compare_exchange_strong(object, expected, desired, success, failure)
#else
#define EXCHANGE(object, expected, desired, success, failure)                                                          \
    __atomic_compare_exchange_n(object, expected, desired, false, success, failure)
#endif
#undef atomic_load_explicit
#undef atomic_store_explicit
#undef atomic_compare_exchange_strong_explicit
#define atomic_load_explicit(object, order) (CheckLoad(order), *(object))
#define atomic_store_explicit(object, value, order) (CheckStore(order), (void)(*(object) = (value)))
#define atomic_compare_exchange_strong_explicit(object, expected, desired, success, failure)                           \
    (CheckStore(success), EXCHANGE(object, expected, desired, success, failure))
#define abort harness_abort
#define malloc harness_malloc
#define free harness_free
#define fputs(text, stream) ((void)(text), 0)
#include SOURCE
#undef abort
#undef malloc
#undef free

static int OwnerA(CleanerRegistrar registrar)
{
    CHECK(registrar == __cxa_thread_atexit_impl, "the owner receives the native registrar");
    g_prepares++;
    return g_ownerStatus;
}

static int OwnerB(CleanerRegistrar registrar)
{
    return OwnerA(registrar);
}

static bool g_ownerSet;
static int g_calls;

// Every route into host code passes through this check.
static void EnterHost(void)
{
    g_calls++;
    CHECK(!g_ownerSet || (g_prepares == 1 && g_ownerStatus == 0), "the owner is prepared before host code runs");
}

static void* g_context;
static char* g_text;
static void* g_value;
static uint8_t g_byte;
static bool g_flag;
static unsigned int* g_fileID;
static int* g_line;
static int* g_column;
static const int* g_level;
static const uint8_t* g_tokens;
static const char* g_message;
static const char* g_hint;
static void** g_childStorage[1];

static bool HostCheckParent(void* context, char* parent, bool report)
{
    EnterHost();
    CHECK(context == g_context && parent == g_text && report == g_flag, "parent arguments are forwarded");
    return g_flag;
}

static void HostSetItem(void* context, char* key, void* value, uint8_t type)
{
    EnterHost();
    CHECK(context == g_context && key == g_text && value == g_value && type == g_byte, "item arguments are forwarded");
}

static void*** HostGetChildren(void* context, char* children)
{
    EnterHost();
    CHECK(context == g_context && children == g_text, "child arguments are forwarded");
    return g_childStorage;
}

static void HostGetPosition(void* context, unsigned int* fileID, int* line, int* column)
{
    EnterHost();
    CHECK(context == g_context && fileID == g_fileID && line == g_line && column == g_column,
        "position arguments are forwarded");
    *fileID = 7;
    *line = 8;
    *column = 9;
}

static uint8_t HostDiag(
    void* context, const int* level, const uint8_t* tokensBytes, const char* message, const char* hint)
{
    EnterHost();
    CHECK(context == g_context && level == g_level && tokensBytes == g_tokens && message == g_message && hint == g_hint,
        "diagnostic arguments are forwarded");
    return g_byte;
}

static MacroHostCallbacks MakeTable(uint64_t size)
{
    MacroHostCallbacks table = {0};
    table.structSize = size;
    table.checkParentContext = HostCheckParent;
    table.setItemInfo = HostSetItem;
    table.getChildMessages = HostGetChildren;
    table.getMacroPosition = HostGetPosition;
    table.astDiagReport = HostDiag;
    return table;
}

static void Reset(void)
{
    g_hostCallbacks = NULL;
    g_hostCleanerOwner = NULL;
    g_prepares = 0;
    g_calls = 0;
    g_live = 0;
    g_ownerStatus = (int)(nondet_u64() % 3);
    g_ownerSet = nondet_bool();
    if (g_ownerSet) {
        CHECK(CJ_MacroCall_RegisterCleanerOwnerV1((void*)OwnerA), "the first owner is accepted");
    }
}

static uint64_t PickSize(void)
{
#ifndef MODEL
    if (nondet_bool()) {
        return sizeof(MacroHostCallbacks);
    }
#endif
    return nondet_u64();
}

// Only the exact layout is published. A rejected table is read no further than
// its size field, and leaves the published table in place.
static void table_validation(void)
{
    MacroHostCallbacks first = MakeTable(sizeof(MacroHostCallbacks));
    const MacroHostCallbacks* before = nondet_bool() ? &first : NULL;
    g_hostCallbacks = before;

    const MacroHostCallbacks* candidate = NULL;
    MacroHostCallbacks full = MakeTable(PickSize());
    uint64_t sizeOnly = nondet_u64();
    bool accepted = false;
    if (nondet_bool()) {
        candidate = &full;
        accepted = full.structSize == 14 * sizeof(void*);
    } else if (nondet_bool()) {
        ASSUME(sizeOnly != sizeof(MacroHostCallbacks));
        candidate = (const MacroHostCallbacks*)(const void*)&sizeOnly;
    }
    CHECK(CJ_MacroCall_RegisterHostCallbacks(candidate) == accepted, "only the exact table size is accepted");
    CHECK(g_hostCallbacks == (accepted ? candidate : before), "a rejected table changes nothing");
}

static void null_host(void)
{
    unsigned int fileID = (unsigned int)nondet_u64();
    int line = (int)nondet_u64();
    int column = (int)nondet_u64();
    int level = 0;
    CHECK(!CJ_CheckParentContext(NULL, NULL, nondet_bool()), "no host means no parent context");
    CJ_SetItemInfo(NULL, NULL, NULL, 0);
    CHECK(CJ_GetChildMessages(NULL, NULL) == NULL, "no host means no child messages");
    CJ_GetMacroPosition(NULL, &fileID, &line, &column);
    CHECK(fileID == 0 && line == 0 && column == 0, "no host means a zero position");
    CHECK(CJ_AST_DiagReport(NULL, &level, NULL, NULL, NULL) == 0, "no host means no report");
    CHECK(g_calls == 0, "no host code runs");
}

// One query through a published table, with any owner state. A conflict stops
// the process before host code runs.
static void host_queries(void)
{
    MacroHostCallbacks table = MakeTable(sizeof(MacroHostCallbacks));
    CHECK(CJ_MacroCall_RegisterHostCallbacks(&table), "the exact table is accepted");
    int context = 0;
    char text[2] = {0};
    int line = 0;
    int column = 0;
    unsigned int fileID = 0;
    const int level = 0;
    const uint8_t tokens[1] = {0};
    g_context = nondet_bool() ? &context : NULL;
    g_text = nondet_bool() ? text : NULL;
    g_value = nondet_bool() ? &line : NULL;
    g_byte = (uint8_t)nondet_u64();
    g_flag = nondet_bool();
    g_fileID = &fileID;
    g_line = &line;
    g_column = &column;
    g_level = &level;
    g_tokens = tokens;
    g_message = text;
    g_hint = text + 1;
    switch (nondet_u64() % 5) {
        case 0:
            CHECK(CJ_CheckParentContext(g_context, g_text, g_flag) == g_flag, "the parent answer is returned");
            break;
        case 1:
            CJ_SetItemInfo(g_context, g_text, g_value, g_byte);
            break;
        case 2:
            CHECK(CJ_GetChildMessages(g_context, g_text) == g_childStorage, "the child messages are returned");
            break;
        case 3:
            CJ_GetMacroPosition(g_context, &fileID, &line, &column);
            CHECK(fileID == 7 && line == 8 && column == 9, "the host position is kept");
            break;
        default:
            CHECK(CJ_AST_DiagReport(g_context, g_level, g_tokens, g_message, g_hint) == g_byte,
                "the report status is returned");
            break;
    }
    CHECK(g_calls == 1, "the host is called once");
}

static void* PickOwner(void)
{
    const uint64_t choice = nondet_u64() % 3;
    return choice == 0 ? NULL : choice == 1 ? (void*)OwnerA : (void*)OwnerB;
}

// The first owner stays. Repeating it succeeds; a different one is refused.
static void owner_registration(void)
{
    void* current = g_ownerSet ? (void*)OwnerA : NULL;
    for (int i = 0; i < 3; i++) {
        void* requested = PickOwner();
        const bool expected = requested != NULL && (current == NULL || current == requested);
        CHECK(CJ_MacroCall_RegisterCleanerOwnerV1(requested) == expected, "the first owner wins and may repeat");
        if (expected) {
            current = requested;
        }
        CHECK((void*)g_hostCleanerOwner == current, "a registered owner never changes");
    }
}

static int g_taskArgument;
static int g_taskResult;
static int g_runMode;
static NativeTask g_deferredEntry;
static void* g_deferredArgument;
static int g_handle;

static void* TaskBody(void* argument)
{
    EnterHost();
    CHECK(argument == &g_taskArgument, "the task argument is forwarded");
    CHECK(g_live == 0, "task storage is released before the task runs");
    return &g_taskResult;
}

// 0 refuses the task, 1 runs it later, 2 runs it before returning.
// RUN_THEN_REFUSE also lets the host run the task and still return NULL.
static void* HostSubmit(NativeTask entry, void* argument)
{
    if (g_runMode == 0) {
        return NULL;
    }
    if (g_runMode == 1) {
        g_deferredEntry = entry;
        g_deferredArgument = argument;
        return &g_handle;
    }
    CHECK(entry(argument) == &g_taskResult, "the task result is returned");
#ifdef RUN_THEN_REFUSE
    return NULL;
#else
    return &g_handle;
#endif
}

static void host_task(void)
{
    void* run = nondet_bool() ? (void*)HostSubmit : NULL;
    void* callback = nondet_bool() ? (void*)TaskBody : NULL;
    g_runMode = (int)(nondet_u64() % 3);
    g_deferredEntry = NULL;
    void* handle = CJ_MacroCall_RunHostTaskV1(run, callback, &g_taskArgument);
    if (run == NULL || callback == NULL || !g_ownerSet) {
        CHECK(handle == NULL && g_calls == 0, "an incomplete request starts nothing");
    }
    if (g_deferredEntry != NULL) {
        CHECK(g_deferredEntry(g_deferredArgument) == &g_taskResult, "the deferred task result is returned");
    }
    CHECK(g_calls == (handle != NULL), "a handle stands for exactly one run");
    CHECK(g_live == 0, "task storage is always released");
}

static uint32_t g_kind;
static uintptr_t g_typeLength;
static uintptr_t g_messageLength;

static int32_t HostNotify(void* argument, uint32_t kind, const uint8_t* type, uintptr_t typeLength,
    const uint8_t* message, uintptr_t messageLength)
{
    EnterHost();
    CHECK(argument == &g_handle && kind == g_kind && type == g_tokens && typeLength == g_typeLength &&
            message == g_tokens + 1 && messageLength == g_messageLength,
        "notification arguments are forwarded");
    return (int32_t)kind;
}

static void reset_notify(void)
{
    static const uint8_t bytes[2];
    HostResetNotify notify = {HostNotify, &g_handle};
    g_kind = (uint32_t)(nondet_u64() & 0x7fffffff);
    g_tokens = bytes;
    g_typeLength = nondet_u64();
    g_messageLength = nondet_u64();
    void* context = nondet_bool() ? &notify : NULL;
    const int32_t status =
        CJ_MacroCall_ResetNotifyV1(context, g_kind, bytes, g_typeLength, bytes + 1, g_messageLength);
    CHECK(status == (context == NULL ? -1 : (int32_t)g_kind), "the notification status is returned");
    CHECK(g_calls == (context != NULL), "a missing context is not entered");
}

static void* g_rival;
static bool g_rivalDone;
static bool g_rivalWon;

static void Interfere(void)
{
    if (g_rival != NULL && !g_rivalDone && nondet_bool()) {
        g_rivalDone = true;
        g_rivalWon = CJ_MacroCall_RegisterCleanerOwnerV1(g_rival);
    }
}

// Two registrations overlap. Both callers learn which owner was installed.
static void owner_race(void)
{
    ASSUME(!g_ownerSet);
    g_rival = nondet_bool() ? (void*)OwnerA : (void*)OwnerB;
    g_rivalDone = false;
    void* rival = g_rival;
    const bool won = CJ_MacroCall_RegisterCleanerOwnerV1((void*)OwnerA);
    if (!g_rivalDone) {
        g_rivalDone = true;
        g_rivalWon = CJ_MacroCall_RegisterCleanerOwnerV1(rival);
    }
    g_rival = NULL;
    void* installed = (void*)g_hostCleanerOwner;
    CHECK(won == (installed == (void*)OwnerA) && g_rivalWon == (installed == rival),
        "overlapping registrations agree on one owner");
}

int main(void)
{
#ifdef MODEL
    Reset();
    CASE();
    CHECK(!REACH, "the case reaches its end");
#else
    for (volatile int trial = 0; trial < 20000; trial++) {
        if (setjmp(g_trial) == 0) {
            Reset();
            CASE();
        }
    }
#endif
    return 0;
}
