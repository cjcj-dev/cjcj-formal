# Codegen GC barriers, exception lowering and dispatch offsets

`run_compiler_codegen_gc_eh.py` checks hand-written models of the cjcj code generator by exhaustive
enumeration over small bounds. It proves properties of the transcribed rules, not of the compiler
binary or of emitted IR. It is pure Python; Z3 is not used, so there is no solver timeout.

Paths are relative to `packages/codegen/src/` unless they start with `packages/`.

## What was verified

| Proof | Property | Bound | Source |
|---|---|---|---|
| 1 | `IsTypeContainsRef` is true exactly when an `addrspace(1)` leaf exists; the enum-payload version agrees on vector-free types | 1566 types, depth 3 | `IRBuilderGC.cj:1344-1377`, `ArenaCGTypeLayouts.cj:1065-1097` |
| 2 | Every sized store of a ref-bearing value to a heap or static slot gets a barrier; stack slots and ref-free values get none | 30 cases | `ArrayImpl.cj:279-347`, `:443-521`, `IRBuilderGC.cj:443-470` |
| 2 | `CreateRefStore` (`isBaseObjStruct = false`) emits a barrier for every AS1 owner and every struct pointer | 22 cases; the other 3 are finding 2's input class | `IRBuilderGC.cj:724-790` |
| 2 | The 8-byte memcpy path for unknown-size members is taken only for ref-free kinds | all flag combinations | `IRBuilderGC.cj:472-514` |
| 3 | Casts, GEPs and payload access keep the address space, and derived AS1 addresses keep the object start as base; PHIs reject conflicting bases | 3379 chains, length 5 | `IRBuilderGC.cj:624-667`, `IRBuilderMemory.cj:663-707`, `:833-847`, `IRBuilderArithmetic.cj:211`, `:382-404` |
| 4 | Write-kind selection, and the five preconditions for a native store instead of an intrinsic | 144 and 72 rows | `ModalWrite.cj:54-63`, `IRBuilderGC.cj:857-894` |
| 5 | A call becomes an invoke to its innermost pad, in its own function, and stays a call outside a scope | 162 scope trees | `IRBuilderCall.cj:92-108`, `CGContext.cj:471-486`, `BlockScopeImpl.cj:52-72`, `IRBuilderControlFlow.cj:309-364`, `TerminatorExprDispatcher.cj:160-200` |
| 6 | The lowered CFG has the same trace and outcome as a reference semantics; `finally` runs exactly once on normal, return and exceptional exits | 14362 programs, nesting 3 | `packages/chir/src/translate/TranslatorException.cj:20-116`, `:202-297`, `:355-388`, `ArenaEmitFunctionIR.cj:76-94` |
| 7 | TypeInfo layout (offsets read from the source), box payload offset, vtable segment `depth - 1`, interface dispatch through the mtable, two closure method slots | chains of 5 classes | `RuntimeLayout.cj`, `InvokeImpl.cj:43-103`, `AllocateImpl.cj:27-53` |

Each proof has negative controls that remove or alter a modelled rule. The run fails if one is not caught.

## Findings

None of these fails the run.

1. **Confirmed, harmless: dead branches.** `TryCreateGenericStore` returns at `IRBuilderMemory.cj:274`
   when the destination has any tracked base. `GetTrackedManagedBase` needs a tracked base
   (`IRBuilderGC.cj:433`), so the managed paths at `:290`, `:309` and `:317` cannot run.
   `TryCreateManagedMemberStore` handles those destinations, so no barrier is lost.
2. **Unconfirmed: possible unbarriered global store.** With `isBaseObjStruct = false` and a non-AS1
   owner, `CreateRefStore` sends a bare reference or VArray pointer bound for a global to a plain store
   (`IRBuilderGC.cj:782-789`). This looks latent: the only non-test caller found is `CreateVArrayStore`
   (`:837`), and sema reports `varray_arg_type_with_reftype` for VArray elements that contain references
   (`packages/sema/src/TypeCheckType.cj:249-252`). Whether that check sees every VArray type was not verified.
3. **Unconfirmed: stale type cache.** An opaque struct answers false without being cached
   (`IRBuilderGC.cj:1353-1355`), but its parent's false is cached (`:1375`) and cleared only by
   `CGContext.Clear` (`CGContext.cj:113`). This matters only if a parent is queried before the nested
   body is set. No such path was found.
4. **Unconfirmed: boxing inside `try`.** There is no `TRY_BOX` kind, and only `TRY_*` and `RAISE` open an
   unwind scope, so a box allocation there is emitted as `call`. Whether that allocation can throw was
   not checked.

## Not covered

- **Safepoints and statepoints.** Codegen only sets the `gc "cangjie"` attribute and leaf markers
  (`CGModule.cj:16-25`, `ArenaCGModuleDeclarations.cj:482-514`). Poll placement and root relocation,
  including liveness on exception edges, happen in LLVM passes and are not modelled. Null-initialisation of
  ref-bearing entry allocas (`IRBuilderMemory.cj:51-54`) was read; Proof 1 covers only its type test.
- **Landing-pad details.** The personality (`CGModule.cj:14`, `IRBuilderControlFlow.cj:200-214`) was
  read, not proved. The normal `finally` path uses catch-all plus re-raise. `resume`, `cleanup` and
  `catchswitch` were seen only as builder helpers.
- **Assumptions in Proof 2.** Heap slots have a tracked base (Proof 3 shows this for the listed
  operations; `CreateAddrSpaceCast` deliberately does not propagate it) and first-class values match the
  slot type. Controls show that a barrier is lost if either fails. A null owner is modelled only with stack
  slots. `CreateVArrayStore` can pass one for other slots too (`IRBuilderGC.cj:823`); `CreateRefStore` then
  delegates to `CreateStore` (`:734-740`), and that combination is not modelled.
  Type kinds below `UG_VARRAY` are taken to be ref-free; the runtime's kind numbering was not checked.
- **Other gaps.** `CreateRefStore` with `isBaseObjStruct = true`, volatile stores, reference-to-inline
  stores and generic stores to untracked destinations. For Proof 6: `break`/`continue`, exception subclassing, and
  `return` inside `finally`; on the exceptional path the source turns such an exit into a re-raise
  (`TranslatorException.cj:372-374`).
- **Proof 7** assumes the runtime orders vtable segments from the root class down.

## Reproduce

From the `cjcj-formal` root:

```
python3 llvm_smt/compiler_codegen_gc_eh/run_compiler_codegen_gc_eh.py --cjcj /tmp/wt_cjcj_integrated
python3 scripts/check_source_anchors.py --cjcj /tmp/wt_cjcj_integrated --no-siblings
```
