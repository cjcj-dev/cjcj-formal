# Wave 31 verification results

The suite covers **40 declarations in 30 files**, representing **1,327 reported decision points**. It proves one selected property per declaration and checks one negative-control mutant against each property. Five separate satisfiable models record behaviors that violate a different expectation. These are source-level traces backed by SMT models. The suite does not compile or execute Cangjie or C.

## Reproduction

```sh
python3 /tmp/wave31_formal/stdlib_stdx_tools_top_l0_wave31/run.py
```

Tested with Python 3 and Z3 5.5.0. Each solver has a 5,000 ms timeout. Each check first requires satisfiable premises, then an unsatisfiable negation of the property, then a satisfiable violation by the mutant under the same premises. The runner prints the mutant assignments. It also requires all five `FINDING` queries to produce witnesses. An unexpected result, including `unknown`, a missing check, or source drift fails the run. Exit zero means the expected proof, mutation and finding results all reproduced. The defects remain in the read-only sources.

## Findings

Paths below are relative to the worktree for the named repository. The numbers match the global ranks in `anchors.json`.

### 31 · stdx · A successful subtype check can invalidate its sibling

In `src/stdx/chir/type.cj:55-66`, the tuple helper passes one visited list to all element checks. At `src/stdx/chir/type.cj:547-552` a repeated unequal pair returns false. The function adds the pair before testing the bottom type at `src/stdx/chir/type.cj:568-570`. Tuple dispatch is at `src/stdx/chir/type.cj:591-595`.

Take default-modal types `N = NothingType.get()` and `I = IntType.getInt64()`. Compare `TupleType.get([N, N])` to `TupleType.get([I, I])` with an initially empty list. Each independent `N <: I` comparison succeeds because `N` is bottom. In the tuple, position zero succeeds and leaves `(N, I)` in the list. Position one encounters that completed pair and returns false. No recursive type cycle is involved. The witness has `first = true` and `second = false`.

A fix could remove each active pair on return, including early returns, or distinguish in-progress comparisons from cached answers.

### 34 · tools · Method generic names leak into subsequent union scans

In `packages/hle/src/tool/global_config.cj:185-210` the set of generic names is allocated once per class. The interface branch repeats this at `packages/hle/src/tool/global_config.cj:218-243`. The union helper tests membership at `packages/hle/src/tool/global_config.cj:355-369` and constructs the generated reference at `packages/hle/src/tool/global_config.cj:371-377`.

Use a module with a concrete type `T`, an empty union cache, and this method order.

```ts
interface T { value: number }
interface Service {
    first<T>(): T
    second(): T | string
}
```

The first method leaves `T` in the shared set. The second method declares no type parameters and refers to the module's `T`. The helper nevertheless collects `["T"]` instead of `[]` for the second union. Reversing the two methods on a fresh scan changes that result. A fresh copy of the owner's generic names for each method would preserve lexical scope.

### 26 · tools · A literal UTF-8 glob can miss its own filename

`packages/cjpm/src/implement/bundle.cj:397-400` indexes a string by byte and converts each byte to a rune. The literal branch appends that rune at `packages/cjpm/src/implement/bundle.cj:437-441`. String indexing returns a single byte at stdlib `stdlib/libs/std/core/string.cj:3198-3203`.

Use `path = "é"` and `rule = "é"` with normalization preserving the literal. UTF-8 bytes `C3 A9` become U+00C3 and U+00A9. The constructed expression is `^(.*/)?Ã©(/.*)?$`, which misses the single U+00E9 path. The same conversion affects include and exclude rules at `packages/cjpm/src/implement/bundle.cj:309` and `packages/cjpm/src/implement/bundle.cj:322`. Iterate decoded runes, including inside bracket classes, or copy literal UTF-8 spans intact.

### 40 · tools · Two different type trees produce the same text

At `packages/hle/src/tool/ts_type.cj:66-67` an intersection joins its operands with ` & `. The array branch at `packages/hle/src/tool/ts_type.cj:72-75` parenthesizes a union only.

* `Array(Intersection(A, B))` renders as `A & B[]`.
* `Intersection(A, Array(B))` also renders as `A & B[]`.

The first tree needs `(A & B)[]` to preserve grouping. The collision also survives removal of spaces, which matters when rendered text is used as a union cache key at `packages/hle/src/tool/global_config.cj:362-365`. The witness proves the text collision. It does not assume that a particular project reaches both cache entries.

### 1 · tools · An escaped line feed skews scanner line numbers

Use the seven input bytes `22 61 5C 0A 22 20 78` in hexadecimal. These are a double quote, `a`, backslash, LF, double quote, space and `x`. The ordinary quoted-string loop at `packages/cjpm/src/implement/map.cj:243-255` consumes the backslash and LF together without incrementing the line. The identifier emission at `packages/cjpm/src/implement/map.cj:273-279` therefore records `x` on line 1 instead of physical line 2. The triple-quoted branch already counts this LF at `packages/cjpm/src/implement/map.cj:231-233`.

This is a scanner accounting issue on raw input, including potentially malformed source. It makes no claim about whether the language parser accepts that string literal.

## Selection and source binding

The ranking uses the three requested sections of `/root/cj_build/cjcj-formal/engines/symbol_coverage_engine/SYMBOL_COVERAGE_REPORT.md`. The exclusion list comes from `/root/cj_build/cjcj-formal/tla/stdlib_stdx_tools_top_l0_symbols/anchors.json`. Matching uses declaration identity so an enclosing function and a previously covered local function remain distinct. Equal scores retain report order. Rank 40 has 29 decisions and the next entry has 28.

| Manifest key | Read-only source root | Declarations | Decisions |
|---|---|---:|---:|
| stdlib | `/root/cj_build/wt_010_fix_w28_stdlib` | 13 | 413 |
| stdx | `/root/cj_build/wt_010_fix_w28_stdx` | 11 | 355 |
| tools | `/root/cj_build/wt_010_fix_w28_tools` | 16 | 559 |

The manifest carries the reported line, current declaration line, inclusive end, signature prefix, and whole-file SHA-256. Two positions changed. The serializer moved from report line 1205 to `src/stdx/chir/serialize.cj:1202`. The run detector moved from 3358 to `stdlib/libs/std/collection/array_list.cj:3363`. The two Float64 overloads have separate anchors and properties. Replay pins the manifest and checks all source files before invoking Z3.

## Proof boundaries

The runner extracts selected dispatch tables, tag mappings, widths, and delimiter sites from the pinned bodies. Other models manually encode the indicated branch or transition. Integer arithmetic is mathematical unless a bit vector is used. Size and range assumptions appear in the models. The decision count is a ranking measure, not an executed-branch count.

| Rank | Property and scope |
|---:|---|
| 1 | One nested block-comment step advances within bounds, preserves nonnegative depth and counts LF. |
| 2 | Nonempty argument or parameter payloads with at most one trailing comma leave exactly the required separator. |
| 3 | All 23 serializer tag choices agree with the arm type and use an in-range zero-based slot. |
| 4 | Resolved variable references pass the attribute filter and mutable globals are promoted only inside spawn. |
| 5 | An eligible interpolation repair starts after the last dot or trimmed prefix and stays within the expression. |
| 6 | The accepted non-query buffer layout fits the output capacity and leaves at least eight padding bytes. |
| 7 | One parsed entry emits the right frontend token count for inputs, driver options and separated values. |
| 8 | All 11 array specializations account for brackets and separators, including empty arrays. |
| 9 | Reverse row propagation equals transitive closure on every forward-edge graph with five notable segments. |
| 10 | With monotone cancellation and completed indexing, the recovery gate selects failed analyses eligible for repair. |
| 11 | The 19 simple modal factories preserve kind and install the requested modal. |
| 12 | After an equality callback, a modified miss restarts and a modified hit uses the saved entry. |
| 13 | One nonoverlapping replacement advances the source and conserves the destination length adjustment. |
| 14 | One successful GCM stream read retains the correct suffix length and consumes older bytes first. |
| 15 | A recognized lock or unlock updates the abstract held key while preserving unrelated known locks. |
| 16 | Four ordinary ASCII character classes over four positions agree with the identifier/operator grammar. |
| 17 | Fixed-six rounding is nearest-even given the exact product quotient and remainder for exponents 1006–1066. |
| 18 | All 31 type tags map to their expected ordinal codes. |
| 19 | A 32-bit wait status distinguishes termination, clone, exit and other stopped events. |
| 20 | With parsed elements and balanced delimiters, only tuples accept an empty list among the three list tags. |
| 21–22 | Forward and backward scalar merge steps select the appropriate extreme, preserve stability and maintain the cursor gap. |
| 23 | All 14 explicit annotation variants select corresponding readers and setters for present values. |
| 24 | Diagnostic emission for one path argument matches the two verification modes. |
| 25 | Host, configured cross and guest target selection obey precedence in the outer function. |
| 26 | A glob star advances by one, two or three bytes according to bounded lookahead. |
| 27 | Reversing and rotating a descending run preserves equal-prefix order and distinct in-range destinations. |
| 28 | Getter hits select saved or live values correctly and changed misses honor re-lookup. |
| 29 | The ordinary Float64 overload uses the low limb for nearest-even rounding at exponents 1002–1004. |
| 30 | The local overload scales fractions within UInt32 and rounds nearest-even at exponents 1067–1074. |
| 31 | Identity, cycle and modal guards have the specified precedence for non-reference equal-data or bottom cases. |
| 32 | Section bounds for all eight widths are equivalent to nonoverlap and containment before the fingerprint. |
| 33 | Invalid numeric IDs distinguish a children request error from skipped cluster entries, assuming other handlers succeed. |
| 34 | Namespace methods start fresh and owner methods retain required names. The separate witness checks unwanted names. |
| 35 | Two same-line bindings obey half-open spans and reject conflicting identities at overlapping hits. |
| 36 | A retained match with a positive cap above one uses the remaining suffix exactly when truncation requires it. |
| 37 | Cold-cache expression reads invert the serializer's tag selection and index convention for supported variants. |
| 38 | All 19 binary kinds retain their operation and only the eight supported operations gain try variants. |
| 39 | A single decimal extension and signed finalization agree with UInt64 and Int64 bounds. |
| 40 | All 12 primitive type tags round-trip through parsing and rendering. |
