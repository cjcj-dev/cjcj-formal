# cjcj-formal

Unified formal verification suite covering the `cjcj-dev` ecosystem (`cjcj`, `cjcj-runtime`, `cangjie-runtime`, `cangjie-stdx`, `cjcj-tools`, and `cjcj-llvm`). Every positive invariant proof is paired with an explicit negative control that must violate the named safety property, ensuring checks cannot pass vacuously.

## Verification Suites

| Suite | Directory | Tooling | What It Verifies |
|---|---|---|---|
| **1. TLA+ Concurrency Models** | `tla/` | Pure-Python exhaustive BFS + TLA+ TLC | Lock-free & concurrent protocols across runtime loader, scheduler, Wasm monitors, TLS, and ZGC (`tla/existing/`, `tla/zgc/`, `tla/sched_loader/`, `tla/wasm_tls/`). |
| **2. CBMC Bounded Model Checking** | `cbmc/` | CBMC + C stubs/harnesses | Memory safety, termination, overflow freedom, and allocator contracts on C/FFI runtime and TLS native code. |
| **3. LLVM IR & Bitvector SMT** | `llvm_smt/` | `z3` (or zero-dep Python bitvector solver) + Alive2 (`alive-tv`) | Exact bitvector equivalence for real `cjcj` / `cjcj-llvm` transforms: `ti.align` `zext` vs `sext` (`128`), ZGC 3-instruction fast-path good-color mask & uncolor (`lshr 16`), `Option<RefType>` null-pointer niche round-trip, and wrapping Fibonacci hash + power-of-two masking without `nsw` poison/UB. |
| **4. 6-Repo ABI Matrix & Anchor Sync** | `abi_matrix/`, `scripts/` | Pure Python 3 + Cangjie differential generator | Cross-repo TypeInfo/Enum/ZGC ABI contracts, structural static guards across all 6 repos, Native vs Wasm32 differential type-matrix generator, and model-to-source anchor verification. |

## Quick Start (Local)

All Python verifiers run with zero external dependencies out of the box and automatically upgrade to `tlc`, `cbmc`, `z3`, `llvm-as`, and `alive-tv` when installed:

```bash
# Run all 4 suites against checked-out sibling repos
python3 scripts/verify_all.py \
  --rt /path/to/cjcj-runtime \
  --cjcj /path/to/cjcj \
  --stdlib /path/to/cangjie-runtime \
  --stdx /path/to/cangjie-stdx \
  --tools /path/to/cjcj-tools \
  --llvm /path/to/cjcj-llvm

# Run individual suites
python3 llvm_smt/run_alive2.py
python3 abi_matrix/check_abi_6repos.py --rt ... --cjcj ... --stdlib ... --stdx ... --tools ... --llvm ...
python3 scripts/check_source_anchors.py --rt ... --cjcj ... --stdlib ... --stdx ... --tools ... --llvm ...
```

Require external formal provers explicitly (fail instead of skip if a tool is missing):

```bash
TLA2TOOLS_JAR=/usr/local/lib/tla2tools.jar \
  python3 scripts/verify_all.py --require-tlc --require-cbmc --require-alive2 --require-all-repos ...
```

### Differential Native vs Wasm32 Type-Matrix Generator

`abi_matrix/generate_type_matrix.py` generates a runnable Cangjie test exercising `Int64`, `String`, `Object`, `Array<Int64>`, `VArray<Int64, $4>`, `VArray<Int64, $8>`, `CPointer<Int64>`, `Option<Int64>`, `Option<Object>`, recursive `Node` (`Option<Node>`), `@C[align: 64]`, and `@C[align: 128]` across subtype checks, interface extensions, generic boxing, and `std.reflect`:

```bash
python3 abi_matrix/generate_type_matrix.py --mode native -o /tmp/type_matrix_native.cj
python3 abi_matrix/generate_type_matrix.py --mode wasm   -o /tmp/type_matrix_wasm.cj
# Compile and execute both targets, then diff canonical `CASE|...` output lines
```

## Preventing Model-to-Code Drift

1. **Pinned source revisions (`pins.json`)**: CI checks out exact pinned commits of all `cjcj-dev/*` repositories.
2. **Source anchors (`**/anchors.json`)**: Every model/case declares the repository, file path, and function/constant symbols it abstracts. `scripts/check_source_anchors.py` fails immediately if any anchored file or symbol is renamed or deleted without updating the formal model.
3. **Cross-repo ABI & structural guards (`abi_matrix/check_abi_6repos.py`)**: Enforces bit-exact layout and safety invariants directly on the checked-out Cangjie and C/C++ sources across all 6 repositories:
   - `cjcj-runtime`: no whole-struct RMW on shared Wasm contexts (`guard1`), no silent capacity drops (`guard2`), `tiIsGenericInstance` usage (`guard3`), 64/32-bit `TypeInfo` offsets & ZGC ABI constants (`guard4`).
   - `cjcj`: `TypeInfoLayout` offsets/indices, `UG_COMMON_ENUM_KIND`, `IRBuilderTypeInfo.cj` `CreateZExt` (never `CreateSExt`) for `ti.align`, and `EmitPrespecializedTypeInfoRecord` copying global attributes via `LLVMSelfhostGlobalVariableCopyAttributes`.
   - `cangjie-runtime`: `std.reflect` `TypeInfo` offsets across `x86_64`, `aarch64`, `arm`, and `wasm32`.
   - `cangjie-stdx`: no self-recursion in `CJ_TLS_DYN_SetSession`/`CJ_TLS_DYN_AddSession`, `GetCertSha256Hex` avoids `OPENSSL_secure_malloc`, and `TlsSocket.keylessCallback` uses `ConcurrentHashMap`.
   - `cjcj-tools`: canonical `cjpm` Wasm target triples (`wasm_target.cj`).
   - `cjcj-llvm`: `CJBarrierLowering.cpp` ZGC constants (`ZPointerFixedAddressShift == 16`, `kCjHeapRangeCap == 100`, `ThreadGCDataABI` offsets) and `std::optional<AtomicOrdering>` atomic load barrier decoding.

## CI Pipeline

`.github/workflows/formal.yml` runs on `push`, `pull_request`, nightly `schedule` (`0 2 * * *` UTC), `workflow_dispatch`, and `repository_dispatch`. It installs OpenJDK 17, `tla2tools.jar`, `cbmc`, `gcc`/`clang`/`llvm-as`, and `z3-solver`, checks out all pinned `cjcj-dev/*` repos from `pins.json`, and runs `scripts/verify_all.py --require-tlc --require-cbmc --require-all-repos`.
