/*
 * Copyright (c) Huawei Technologies Co., Ltd. 2025. All rights reserved.
 * This source file is part of the Cangjie project, licensed under Apache-2.0
 * with Runtime Library Exception.
 *
 * See https://cangjie-lang.cn/pages/LICENSE for license information.
 */

/*
 * Connects std.ast to the compiler that evaluates macros. Only the compiler knows the macro call behind a context handle,
 * so it registers its implementation of every context-dependent entry point before it evaluates any macro. The entry
 * points below forward to that table. Without a host there is no macro call, and they answer that nothing is known.
 *
 * On ELF a host that exports the entry points itself also takes their place through symbol interposition.
 */

#include <stdatomic.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* The layout is shared with the host. The slots up to 'astParseTopLevel' belonged to parsers that std.ast now has itself. */
typedef struct {
    uint64_t structSize; /* must equal sizeof(MacroHostCallbacks); rejects layout skew */
    void (*astLex)(void);
    void (*astParseExpr)(void);
    void (*astParsePattern)(void);
    void (*astParseType)(void);
    void (*astParseDecl)(void);
    void (*astParsePropMemberDecl)(void);
    void (*astParsePrimaryConstructor)(void);
    void (*astParseTopLevel)(void);
    bool (*checkParentContext)(void* context, char* parent, bool report);
    void (*setItemInfo)(void* context, char* key, void* value, uint8_t type);
    void*** (*getChildMessages)(void* context, char* children);
    void (*getMacroPosition)(void* context, unsigned int* fileID, int* line, int* column);
    uint8_t (*astDiagReport)(
        void* context, const int* level, const uint8_t* tokensBytes, const char* message, const char* hint);
} MacroHostCallbacks;

_Static_assert(offsetof(MacroHostCallbacks, checkParentContext) == sizeof(uint64_t) + 8 * sizeof(void (*)(void)),
    "the host lays out the table without padding");

static _Atomic(const MacroHostCallbacks*) g_hostCallbacks;

#if defined(__linux__) && defined(__GLIBC__)
#include <stdio.h>
#include <stdlib.h>

typedef int (*CleanerRegistrar)(void (*)(void*), void*, void*);
typedef int (*SetCleanerOwner)(CleanerRegistrar);
typedef void* (*NativeTask)(void*);
typedef void* (*SubmitTask)(NativeTask, void*);

extern int __cxa_thread_atexit_impl(void (*)(void*), void*, void*);

static _Atomic(SetCleanerOwner) g_hostCleanerOwner;

static void PrepareHostCleanerOwner(void)
{
    SetCleanerOwner setOwner = atomic_load_explicit(&g_hostCleanerOwner, memory_order_acquire);
    if (setOwner != NULL && setOwner(__cxa_thread_atexit_impl) != 0) {
        /* Never enter managed code of the host after a conflicting registration. */
        (void)fputs("macro host cleaner registrar conflict before managed entry\n", stderr);
        abort();
    }
}

typedef struct {
    NativeTask callback;
    void* argument;
} HostTask;

static void* RunHostTask(void* argument)
{
    const HostTask task = *(HostTask*)argument;
    free(argument);
    PrepareHostCleanerOwner();
    return task.callback(task.argument);
}

/*
 * These entries are versioned on their own: the callback table keeps its layout. An isolated host resolves all three
 * before it exposes a macro.
 */
bool CJ_MacroCall_RegisterCleanerOwnerV1(void* setter)
{
    if (setter == NULL) {
        return false;
    }
    SetCleanerOwner expected = NULL;
    const SetCleanerOwner requested = (SetCleanerOwner)setter;
    return atomic_compare_exchange_strong_explicit(
        &g_hostCleanerOwner, &expected, requested, memory_order_release, memory_order_acquire) || expected == requested;
}

void* CJ_MacroCall_RunHostTaskV1(void* run, void* callback, void* argument)
{
    if (run == NULL || callback == NULL || atomic_load_explicit(&g_hostCleanerOwner, memory_order_acquire) == NULL) {
        return NULL;
    }
    HostTask* task = malloc(sizeof(HostTask));
    if (task == NULL) {
        return NULL;
    }
    task->callback = (NativeTask)callback;
    task->argument = argument;
    void* handle = ((SubmitTask)run)(RunHostTask, task);
    if (handle == NULL) {
        free(task);
    }
    return handle;
}

typedef struct {
    int32_t (*callback)(void*, uint32_t, const uint8_t*, uintptr_t, const uint8_t*, uintptr_t);
    void* argument;
} HostResetNotify;

int32_t CJ_MacroCall_ResetNotifyV1(void* context, uint32_t kind, const uint8_t* type, uintptr_t typeLength,
    const uint8_t* message, uintptr_t messageLength)
{
    if (context == NULL) {
        return -1;
    }
    PrepareHostCleanerOwner();
    const HostResetNotify* notify = context;
    return notify->callback(notify->argument, kind, type, typeLength, message, messageLength);
}
#else
static void PrepareHostCleanerOwner(void)
{
}
#endif

static const MacroHostCallbacks* GetHostCallbacks(void)
{
    PrepareHostCleanerOwner();
    return atomic_load_explicit(&g_hostCallbacks, memory_order_acquire);
}

bool CJ_MacroCall_RegisterHostCallbacks(const MacroHostCallbacks* table)
{
    if (table == NULL || table->structSize != sizeof(MacroHostCallbacks)) {
        return false;
    }
    atomic_store_explicit(&g_hostCallbacks, table, memory_order_release);
    return true;
}

bool CJ_CheckParentContext(void* context, char* parent, bool report)
{
    const MacroHostCallbacks* host = GetHostCallbacks();
    return host != NULL && host->checkParentContext(context, parent, report);
}

void CJ_SetItemInfo(void* context, char* key, void* value, uint8_t type)
{
    const MacroHostCallbacks* host = GetHostCallbacks();
    if (host != NULL) {
        host->setItemInfo(context, key, value, type);
    }
}

void*** CJ_GetChildMessages(void* context, char* children)
{
    const MacroHostCallbacks* host = GetHostCallbacks();
    return host == NULL ? NULL : host->getChildMessages(context, children);
}

void CJ_GetMacroPosition(void* context, unsigned int* fileID, int* line, int* column)
{
    const MacroHostCallbacks* host = GetHostCallbacks();
    if (host != NULL) {
        host->getMacroPosition(context, fileID, line, column);
        return;
    }
    *fileID = 0;
    *line = 0;
    *column = 0;
}

uint8_t CJ_AST_DiagReport(
    void* context, const int* level, const uint8_t* tokensBytes, const char* message, const char* hint)
{
    const MacroHostCallbacks* host = GetHostCallbacks();
    return host == NULL ? 0 : host->astDiagReport(context, level, tokensBytes, message, hint);
}
