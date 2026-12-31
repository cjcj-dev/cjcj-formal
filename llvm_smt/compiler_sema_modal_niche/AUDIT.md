# Local Mode, Option null-niche and pattern exhaustiveness

Audited tree: `/tmp/wt_cjcj_integrated`, HEAD `3ee59075d3`. Paths are relative to `packages/`.

Run: `python3 run_compiler_sema_modal_niche.py [--cjcj DIR]` (about 1 s). Z3 is required. The
runner uses an installed module, `Z3_PYTHONPATH`, or a `.tools` directory of a sibling suite.

## Findings

### [FIND] 1. `sema/src/TypeCheckExpr/LocalModeAnalysis.cj:499` - `CheckStore` misses boxing into `?I`

`CheckStore` rejects storing a `@local!` struct into an external slot of interface type `I`,
because boxing would allocate in the wrong region. The test is `lt.IsInterface()`, so a slot of
type `?I` passes. `CheckReturn` (line 451) covers this with `allowOptionBox: false`.

| Program | Verdict of the built `cjc` |
|---|---|
| `store_box_control_local.cj`: field `I` | rejected |
| `store_option_box_local.cj`: field `?I` | **accepted** |
| `return_option_box_control_local.cj`: returned as `?I` | rejected |
| `store_generic_box_control_local.cj`: `T <: I` into `I` | rejected |
| `store_generic_option_box_local.cj`: `T <: I` into `?I` | **accepted** |

### [FIND] 2. A local struct boxed into `?I` is allocated on the heap (suspected: `sema/src/Desugar/AutoBoxing.cj:118`)

The box is a heap object even when the struct it copies holds local references. Here `S` holds a
local reference to a boxed `T`:

| Program | Allocator of the `S` box in the finalized LLVM IR |
|---|---|
| `store_internal_box_control_ir_local.cj`: into `I` | `llvm.cj.malloc.local.object` |
| `store_internal_option_box_ir_local.cj`: into `?I` | **`llvm.cj.malloc.object`** |
| `init_option_box_ir_local.cj`: `let o: ?I @local! = s` | **`llvm.cj.malloc.object`** |
| `store_option_box_ir_local.cj`: finding 1 | **`llvm.cj.malloc.object`** |

The result is a heap object that points into a local region, the escape Local Mode must prevent.
Finding 2 needs no external slot, so fixing finding 1 alone does not remove it.

Suspected cause, not confirmed: `BoxExprIfNeeded` calls `TryOptionBox` without `mode`, which defaults
to `ASTMode.NOT` (line 75). Assignments (line 333) and initializers (line 342) use this path; the block
path (line 182) passes the mode. This is inferred from the difference between `I` and `?I`. The code
that picks the allocator was not traced.

Suggested fix: pass the target's mode through `BoxExprIfNeeded`, and make `CheckStore` use the same
`IsSubtype(..., allowOptionBox: false)` test as `CheckReturn`. Neither fix has been tried.

**Limits of the evidence.** The IR shows the heap-to-region reference. No crash or corruption was
observed: these programs stop at a missing LLVM pass plugin in the only usable SDK. The `cjc` binary
is older than HEAD (01:46 against 04:41); the cited lines were read at HEAD.

## Checked, no defect found

With the built compiler:

- A `@local!` / `@local?` class value was rejected on every route tried: lambda, nested function,
  generic identity, interface implementation, override with a stricter parameter, tuple, array,
  `Some(...)`, `if`, `??`, pattern binding, `try`, global.
- `nested_option.cj`: `?C`, `??C`, `???C`, generic readers, and enums with array, string and class
  payloads keep every case distinct, by default and with `-O2 --disable-reflection`.
- `ctor_overload.cj` (`A` and `A(Int64)`) and `sealed_ext.cj` (a sealed interface extended by
  `Int64`) are correctly reported as non-exhaustive.

By reading only:

- `??C` is not collapsed: `EnumLayout` (`codegen/src/ArenaCGTypeLayouts.cj:293`) gives a null niche to
  class, raw array, box and common-enum payloads. An option-like enum payload is tagged.

Untested: whether `extend<T> Box<T> <: Copyable where T <: Copyable` could make `Box<C>` skip the mode
checks for a class `C`. A `CheckGenericDeclInstantiation` call (`sema/src/TypeManager.cj:4463`) appears to
guard this, but its body was not read, and the usable SDK has no `Copyable` to compile against.

## What the suite establishes

The rules are transcribed by hand. Nothing here runs the compiler, and an anchor only shows that the
cited text still exists. A proof must be `unsat` and a control `sat`; `unknown` fails both.

- **`verify_modal.py`**, proved over all modes, origin masks and regions: lattice, coercion,
  function and override variance, return, store, heap field and global, closure capture, branches,
  projections. The store proof excludes boxing, and findings 1 and 2 are fences that expect a
  counterexample. The two box-allocation checks illustrate finding 2 and are not a transcription. Not modelled: exclave bodies, constructor and finalizer rules, `HALF` slots.
- **`verify_niche.py`**, proved over 64-bit pointers: layout choice, round trip and injectivity for
  Option depth 1 to 3, anti-option, struct niche, tagged `?Array<T>`. Assumptions: a live reference is
  non-null, and `TypeInfo.IsReference(T)` agrees with the static layout for generic code.
- **`verify_patterns.py`**, a bounded check: a simplified copy of the usefulness algorithm agrees with
  Z3 on 400 seeded matches over enums, open enums, tuples, integers, wildcards, or-patterns and
  guards. Type patterns and sealed hierarchies are not modelled. `PatternUsefulness.cj` has no range
  constructor, so the range check covers a separate interval model and says nothing about `cjc`.

The runner prints `[FENCE-STALE]` when the code behind a finding changes.

## Repeating the compiler checks

```
CANGJIE_HOME=<sdk> CJ_RT=<dir with a matching libcangjie-runtime.so> \
    repro/run_repro.sh <cjc> <scratch-dir>
```

The results above used the `sdk_002_v2_final` SDK with its runtime directory overlaid by the runtime
built just before `cjc`. With the plain SDK, `nested_option.cj` does not link.
