# Wasm EH, JSPI, pointer lowering and shadow-stack roots

    python3 run_compiler_wasm_eh_jspi.py [-v] [--cjcj DIR] [--rt DIR]    # the gate: under 2 s here
    python3 -B repro/run_repro.py [RT_DIR]                               # optional: llvm-mc, clang, wasm-ld, node 23

The gate exits 0 when every proof, negative control, model check and anchor holds. Findings are printed as
`[FIND]` and do not fail it. A finding that stops reproducing does fail it, so that this file gets updated.

| Module | Covers | Source it reads |
| --- | --- | --- |
| `verify_memory.py` | alloc and raw-array guards, slice bounds, pointer trunc/zext, memop width per type, field layout, size-class magic, fiber stack bounds | `ChirToWasm.cj`, `WasmBinary.cj`, `wasm_heap.cj`, `wasm_eh_reactor_jspi.cj` |
| `verify_eh.py` | parses the shipped assembly in both encodings, validates stack heights, block types and labels, then executes every path symbolically | `asm/wasm_eh_jspi.cj` |
| `verify_shadow_stack.py` | root push/pop/unwind, rethrow, chain order, context park/restore | formulas written by hand from `wasm_roots.cj`, `wasm_threads.cj` |
| `jspi_model.py`, `WasmJspiRoots.tla` | suspend/resume/reject, GC at every state, SP placement | written by hand from `wasm_eh_reactor_jspi.cj` |

The guards in `emitAlloc`, `emitRawArrayNew` and the shadow-stack code are transcribed, not parsed. Anchors only
detect a renamed or removed symbol there, not a changed guard.

## Findings

### 1. A rejected import resumes with a stale host stack pointer

`packages/rt_wasm/asm/wasm_eh_jspi.cj:159` (legacy) and `:301` (try_table)

The normal path passes the current `__stack_pointer` to `cjw_fiber_resume` (`:166`, `:293`). The unwind path passes
local 4, the `hostSP` captured when the fiber suspended. After an asynchronous rejection that value can be out of date:

1. Fiber 1 calls a non-suspending JS import. Only bindings that suspend are pivoted
   (`packages/codegen/src/WasmJspiCodeGen.cj:30`), so it runs on fiber 1's stack.
2. That import calls another promising export. Fiber 2 gets a `hostSP` inside fiber 1's slab, then suspends.
3. Fiber 1 finishes and its slab is freed.
4. Fiber 2's promise rejects. Fiber 2 restores the old `hostSP` on its next suspend or on exit.

`__stack_pointer` then points into freed memory, so later host-stack frames overwrite whatever the allocator put there.
If fiber 1 is only suspended, or the caller was an ordinary export, SP instead stays lowered.

The BFS reaches both outcomes. TLC stops at the first, `SpBalanced`, so it does not separately show the freed-slab case.
`repro/` runs the shipped legacy trampolines under V8: `resolved` restores SP, `rejected` leaves it in the freed slab. It
replaces the Cangjie fiber bookkeeping with a small C version. That the compiler's own export stub allows step 2 comes
from reading `EmitExport`, and the try_table variant was only executed symbolically.

Using the current SP unconditionally is not a complete fix. Local 4 is there so that a synchronously throwing import does
not leak its own frame, and the model shows that leak (`rule="global"`). Local 4 for a synchronous throw and the current SP
after a real suspension satisfies every invariant (`rule="split"`), but the trampoline cannot tell the two apart today.

### 2. `UNBOX_TO_REF` returns the wrong address for aggregates

`packages/wasmemit/src/ChirToWasm.cj:1468`

`BOX` (`:1452`) stores an aggregate as a pointer at box+8. `UNBOX_TO_REF` returns box+8 itself without loading that
pointer. An aggregate `LOAD` (`:1232`) passes the ref straight to the clone function, which then reads the pointer word as
struct bytes. `packages/chir/src/ArenaTypeQueries.cj:352` chooses this kind for a ref to any value type. Scalars are fine.
This comes from reading plus the address proof; no Cangjie program was compiled to trigger it.

## Limitation, not counted as a defect

`packages/wasmemit/src/ChirToWasm.cj:1104` lowers every throw to a panic, and `:1107` drops the exception successor of
`TRY_*` without a diagnostic. `WasmEmit_test.cj:191` expects a panic, so this looks intended.

## Looked at, no defect found

- `wasmemit` signed loop bounds: safe because `maxPages` is 1024. The control shows they break at 65536 pages.
- `cjw_switch_context`, `leaveExportThunk`, `cjw_selfhost_invoke_finalizer`, `cjw_trace_suspended`, static root tables.
- LLVM codegen integer/pointer casts: `CPointer` arithmetic uses the target word; `InlineMTable` skips 32-bit targets.

## Not covered

- The LLVM C++ passes that publish shadow roots and lower landing pads.
- Codegen sites beyond the integer/pointer casts and wasm target checks that a grep turned up.
- `wasm_threads.cj` under real parallelism. The model has one JS thread, two fibers and two suspensions per fiber.

## TLC

| Config | Result |
| --- | --- |
| `WasmJspiRoots.cfg` (shipped rule, no nesting) | no error, 108 distinct states |
| `WasmJspiRootsNested.cfg` (`split` rule, nesting) | no error, 1214 distinct states |
| `WasmJspiRootsShippedNested.cfg` (shipped rule, nesting) | `SpBalanced` violated, finding 1 |

The first two counts equal those of `jspi_model.py`. TLC is not part of the gate.
