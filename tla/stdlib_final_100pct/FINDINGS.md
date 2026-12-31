# Wave 28 · Cangjie standard library

**340 of 340 production Cangjie files have anchors.** Wave 28 adds exactly 108 files. The runner verified all 244 listed symbol sites, including two package declarations. The repository anchor checker independently accepted 108 entries with no failures or skips.

The percentage measures file-level coverage. Each new file has a model for selected behavior or a declaration contract. Symbol verification establishes that the referenced declarations exist at the pinned sites. Whole-program correctness and exhaustive verification of every function remain outside this measure.

## Reproduction

```sh
export TMPDIR=/root/cj_build/.tmp_work
python3 /tmp/wave25_codex_formal/stdlib_final_100pct/run.py
python3 /tmp/wave25_codex_formal/stdlib_final_100pct/run.py --list
python3 /tmp/wave25_codex_formal/stdlib_final_100pct/run.py --probes
```

The default and compiled-probe runs both exited **0**. The default requires Python 3, Z3 Python bindings (tested with 5.5.0), the checkout and the three manifest sources below. The runner sets TMPDIR itself. The optional probes use the Linux x86-64 SDK at `/root/cj_build/v010_work/v5_build/stage1_sdk/cangjie`. All compilation takes place under TMPDIR.

The source checkout was `/root/cj_build/wt_010_stdlib` at `46d54b403971e542b4b195b7a75364a9ee703507`. The runner uses `scripts/coverage_report.py::is_prod_source` and `scripts/check_source_anchors.py::extract_entries` from `/root/cj_build/cjcj-formal`. Of 512 files ending in `.cj` under `stdlib/libs/std/`, the production predicate excludes 172. It excludes directory components named `test`, `tests` or `unittest`, filenames starting with `test_` and names ending in `_test.cj`.

| Input in subtraction order | Production paths in input | Newly counted | Cumulative |
|---|---:|---:|---:|
| `/root/cj_build/cjcj-formal/**/anchors.json` | 124 | 124 | 124 |
| `/tmp/wave24_codex_formal/*/anchors.json` | 99 | 47 | 171 |
| `/tmp/wave25_codex_formal/*/anchors.json`, excluding this suite | 94 | 61 | 232 |
| Wave 28 | 108 | 108 | 340 |

The exact difference is the sorted file list in `anchors.json`, also printed by `--list`. It comprises 40 deriving, 28 core, 22 AST, 9 collection, 3 crypto, 3 runtime and 2 interop files plus `std.cj`. Both `std.cj` and `crypto/crypto.cj` contain only package declarations. The runner compares the live difference against the manifest on every run and checks SHA-256, declaration patterns, lines and model bindings. Separate in-memory corruption tests rejected a missing entry, duplicate entry, changed path, changed symbol and changed hash.

## Verification scope

The default run completed **18 model groups, 55 SMT proofs, 31 rejected controls and 93,354 finite checks**. It explored **86 finite-state machine instances, 1,058 reachable states and 4,383 edges**. Instances include all 64 subsets of six built-in deriving requests and six input lengths for each cursor protocol.

Every SMT obligation requires satisfiable premises and an unsatisfiable negated contract. For each control, the solver must also supply a concrete input that satisfies the original and violates the altered contract. Examples include byte sign extension, overwriting an existing handle, an off-by-one frame read, dropping a raw delimiter from the serialized size, and comparing payloads without the enum tag. A timeout, unknown answer, surviving control, dead end outside a terminal state or unexpected source change fails the run. Terminating machines check that completion is reachable from every state.

These are hand translations supplemented by extracted source tables and compiled examples. The models assume ordinary successful intrinsics, representable sizes, valid stream counts, serialized mutations where the source uses a lock, and single-threaded handle validation. Collection interfaces are checked against abstract sequence, map and set contracts. Digest and block-cipher operations are opaque calls. Only buffer and call sequencing are modeled. Finite examples include a three-handler signal slot, sequences up to five elements, streams of up to eight bytes with chunks up to three bytes, and every UInt16 token ID. Solver proofs cover the stated symbolic domains.

The ten observations below are separate from the controls. Exit 0 requires reproducing the recorded behavior. Revisit the affected model, witness and source fingerprint together after a fix. Source references below are relative to `stdlib/libs/std/` unless a documentation path is given.

## Compiled observations

### 1. Moving a raw token discards its delimiter count

The SDK probe sets `delimiterNum = 4` on a multiline raw token. After `addPosition(7, 5, 3)` the count is **1**. The API describes adding position information in `stdlib/doc/libs/std_en/ast/ast_package_api/ast_package_structs.md:252` and defines the delimiter count at line 195. The default is 1 at `ast/token.cj:18`. The constructor at `ast/token.cj:83` receives no count. The three overloads at `ast/token.cj:90`, `ast/token.cj:94` and `ast/token.cj:98` reconstruct the token and lose that field. This changes a serialized value at `ast/token.cj:152`. Copy the count as `refreshPos` does at `ast/token.cj:199` and `ast/token.cj:204`.

### 2. A partial order silently removes an included enum property

With two included properties p and q, the SDK produces `Item.Found(p: 1)` for `@DeriveOrder[p]` and `Item.Found(p: 1, q: 2)` for `@DeriveOrder[p,q]`. The equivalent struct with partial order fails compilation with `Not all attributes included: [q]`.

The enum projects the included properties onto the requested names at `deriving/impl/enumSettings.cj:36` and passes the shortened array to the target at `deriving/impl/enumSettings.cj:48`. The diagnostic builds its comparison set from that array at `deriving/impl/diagnostics.cj:161`. Its missing-name check at `deriving/impl/diagnostics.cj:189` can no longer see q. Validate against the original included set, or retain missing attributes as the class and struct path does at `deriving/impl/classLikeSettings.cj:76`–82.

### 3. Registering two interfaces can misresolve a unique name

The probe compiled the checkout's deriving API and interface resolver in a temporary shared package. Registering one implementation for `demo.A` and `demo.B` yielded two matches for A and resolved it to **std.core.A**. Multiple supported interfaces are explicitly contemplated at `deriving/api/deriving.cj:26`.

At `deriving/api/registry.cj:28` the same registration is stored under both names. Iterating values at `deriving/api/registry.cj:92` returns it twice. Expanding the supported names again at `deriving/api/registry.cj:67` duplicates the match. The uniqueness gate at `deriving/impl/interfaceResolve.cj:19` fails, reaching the fallback at `deriving/impl/interfaceResolve.cj:27`. Search the registered keys directly or deduplicate the qualified names before checking uniqueness.

### 4. Reference-type equality is nontransitive for unequal arities

A probe compiled the four `isSame` overloads from the checkout. For manually constructed ASTs it returned true for F<X> versus F, true for F versus F<Y>, and false for F<X> versus F<Y>. The comparison at `deriving/resolve/types.cj:47`–52 uses a zip that ends at the shorter list, as seen at `core/iterator.cj:366`–368. The reference overload lacks the tuple arity check at `deriving/resolve/types.cj:56`. The result influences `unionApprox` at `deriving/resolve/types.cj:141`. Check argument counts before comparing elements. The probe covers constructed nodes, without establishing that all three types occur in a well-typed program.

### 5. A cursor can issue an end mark it cannot restore

The compiled `PushbackTokensIterator` consumed one token, saved its position, pushed back and attempted to restore the mark. This raised `IndexOutOfBoundsException`. At `deriving/impl/parse_utils.cj:22` the index can reach size, and `deriving/impl/parse_utils.cj:57` saves it. The safe overload at `deriving/impl/parse_utils.cj:61` forwards it to the guard at `deriving/impl/parse_utils.cj:65`, which rejects equality with size. Allow an end cursor for rewind while retaining strict element access checks. No failing macro invocation was established.

### 6. Digest overloads handle previously written data differently

A byte-counting test double preloaded with one byte returned **2** for a one-byte stream and **1** for a one-byte array. Both left the counter at zero. The probe compiled the checkout's wrapper code and used no real digest algorithm. The stream begins reading at `crypto/digest/cryptolib.cj:51`–58 and resets only after finishing at `crypto/digest/cryptolib.cj:61`. The array resets before writing at `crypto/digest/cryptolib.cj:67` and again at line 70. The API descriptions in `stdlib/doc/libs/std_en/crypto/digest/digest_package_api/digest_package_funcs.md:9` and line 91 leave initial state unspecified. Align the two overloads or document the stream precondition explicitly.

### 7. Iterator step documentation confuses stride with skipped count

The SDK returned 0, 2, 4 over the range 0 through 4 for `step(2)`. The initialization at `core/iterator.cj:158` and reset at `core/iterator.cj:172` make k the stride. There are k − 1 skipped elements between outputs. In `stdlib/doc/libs/std_en/core/core_package_api/core_package_classes.md:2278` the prose says k elements are skipped. The example at lines 2318–2320 agrees with the implementation. Clarify the prose and the zero boundary in the source comment at `core/iterator.cj:149`. The implementation rejects zero at `core/iterator.cj:153`.

## Source and model observations

### 8. The exclude message advertises the include key

`deriving/DeriveExclude.cj:43` returns `DeriveIncludeName`, exactly as `deriving/DeriveInclude.cj:43` does. The distinct exclude constant exists at `deriving/plug.cj:13`. The main path at `deriving/Derive.cj:24` and `deriving/Derive.cj:27` uses the two constants directly, so the incorrect metadata does not establish a failure of normal exclusion. Return `DeriveExcludeName` from the exclude getter.

### 9. The generic AST route accepts two tags absent from the expression switch

`ast/parse_node.cj:22` and `ast/parse_node.cj:31` list `interpolation_expr` and `str_interpolation_expr`. The generic route at `ast/parse_node.cj:123`–124 sends both to the expression builder. Neither appears among its cases, leading to the unsupported-kind branch at `ast/parse_expr.cj:107`. This is a table inconsistency. Whether a current compiler emits either tag on this path remains unconfirmed.

### 10. Stack overflow printing assumes at least one decoded frame

At `core/exception.cj:38` and `core/exception.cj:41` frame decoding can discard every record, for example a single frame with line −1. The slice returned at `core/exception.cj:53` is then empty. `core/stack_overflow_error.cj:39` obtains that array and lines 44 and 50 access element zero without a length guard. Handle the empty case before printing the first frame. The model demonstrates the boundary condition. Native runtime production of such a stack overflow trace was not verified.
