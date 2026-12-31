// Fiber bookkeeping reduced to what the trampolines need; the trampolines themselves are the shipped ones.
typedef unsigned u32;
enum { STACK = 1 << 20, GUARD = 4096 };
typedef struct { u32 hostSP; } Fiber;
static _Alignas(16) char slabs[2][GUARD + STACK + 16];
static int used, freed[2];
typedef void (*Body)(u32 fiber, void *arg);
typedef void (*Call)(void *arg);

void cjw_jspi_entry(Body, void *);
void cjw_fiber_import(u32 fiber, Call, void *);
int cjw_call_catching(Call, void *);
__attribute__((import_module("js"), import_name("nested"))) void js_nested(void);
__attribute__((import_module("js"), import_name("wait"))) void js_wait(void);

u32 cjw_fiber_create(u32 hostSP) {
    Fiber *f = (Fiber *)(slabs[used++] + GUARD + STACK);
    f->hostSP = hostSP;
    return (u32)f;
}
u32 cjw_fiber_suspend(u32 f, u32 sp) { return ((Fiber *)f)->hostSP; }
void cjw_fiber_resume(u32 f, u32 hostSP) { ((Fiber *)f)->hostSP = hostSP; }
void cjw_fiber_resume_unwind(u32 f, u32 hostSP) { ((Fiber *)f)->hostSP = hostSP; }
void cjw_fiber_destroy(u32 f, u32 sp) { freed[(f - (u32)slabs) / sizeof slabs[0]] = 1; }
void cjw_fiber_destroy_unwind(u32 f, u32 sp) { cjw_fiber_destroy(f, sp); }

static void adapter(void *arg) { js_wait(); }
static void awaiting(void *fiber) { cjw_fiber_import((u32)fiber, adapter, 0); }
static void outer(u32 fiber, void *arg) { js_nested(); }
static void inner(u32 fiber, void *arg) { cjw_call_catching(awaiting, (void *)fiber); }

__attribute__((export_name("outer"))) void run_outer(void) { cjw_jspi_entry(outer, 0); }
__attribute__((export_name("inner"))) void run_inner(void) { cjw_jspi_entry(inner, 0); }
__attribute__((export_name("in_freed_slab"))) int in_freed_slab(u32 sp) {
    for (int i = 0; i < 2; i++)
        if (freed[i] && sp >= (u32)slabs[i] && sp <= (u32)slabs[i] + GUARD + STACK) return 1;
    return 0;
}
