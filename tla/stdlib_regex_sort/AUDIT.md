# Sorting, Unicode and regex audit

The models check logic against stdlib revision `87eeeb9761238d31d903b644eec18ce4013129bd`.
Source references below are relative to `stdlib/libs/std/`. The suite runs without
compiling Cangjie or invoking PCRE2. The findings are source-level examples
reproduced by the models. They have no dependency on the injected faults.

## Results

| Check | Bound | Result |
| --- | --- | --- |
| SortInvariant | Length 0–5, three keys, every subrange, both directions | TLC passed 40,336 distinct states |
| RegexMatcher | 0–5 abstract bytes, two patterns, byte and UTF modes | TLC passed 26,368 distinct states |
| Python | Exhaustive finite domains and directed examples below | Exit 0 in 3.47 s, all 11 negative controls detected |
| Source anchors | 11 files, 74 symbol or pattern checks | All passed for this manifest |

TLC checked deadlocks, state invariants and eventual completion under weak
fairness of the algorithm steps. Only finished states have explicit self-loops.
As a separate sensitivity check, temporary copies with a lower-bound insertion
rule and a stalled empty match failed `Partition` and `Progress`, respectively.

## Logic edge cases

### [FIND] Matcher.allCount can count a match outside the region

For the normal pattern `a` on `ba`, set region `[0,1)` on the deprecated
`Matcher`. A fresh `find()` rejects span `[1,2)`, but `allCount()` returns 1.
The region is half-open. The scanner tests the search cursor against the limit,
then searches the full subject and increments the count without testing the
returned end. The native count loop uses the same cursor condition. The example
exercises the byte scanner. Consumers using the count to size region results
can therefore disagree with iteration.

See `regex/matcher.cj:18-19`, `regex/matcher.cj:90-97`,
`regex/matcher.cj:146-148`, `regex/matcher.cj:250-278`,
`regex/regex.cj:138-159`, `regex/regex.cj:164-184`,
`regex/regex.cj:458-473` and `regex/native/regex_match.c:934-944`.

### [FIND] U+0130 has different Rune and String results in TR and AZ

For Turkish and Azeri options, lowercasing the single Rune `İ` returns U+0130.
Lowercasing the one-character String returns U+0069 (`i`). The Rune path
returns the input immediately for a special mapping, before considering the
locale. The String path explicitly handles dotted I. This is observable even
though the locale-specific result fits in one Rune. Treat it as an API
distinction pending clarification of the intended single-Rune behavior.

See `unicode/unicode_extension.cj:2578`, `unicode/unicode_extension.cj:2910`,
`unicode/unicode_extension.cj:3143-3147`, `unicode/unicode_extension.cj:3496-3500`,
`unicode/unicode_extension.cj:3620-3624` and `unicode/unicode_extension.cj:3815-3819`.

## Properties and limits

### Sorting

- The TLA+ model uses a total key order, immutable original indices and a
  half-open range. It checks binary search bounds and the partition around
  the insertion point, sorted prefixes, final order, permutation, stability,
  and untouched positions outside the processed prefix. A shift and placement
  form one logical move. See `sort/sort.cj:32-58`, `sort/sort_util.cj:75-85`
  and `sort/sort_util.cj:306-335`.
- Python checks 54,128 subranges of ternary arrays through length 6 in both
  directions. It normalizes the first run, preserving the equal prefix when
  reversing a descending tail, then extends the run by binary insertion.
  It also checks the heap fallback with relative child indices, without
  requiring stability there. Directed whole-array cases cover lengths around
  8, 16, 64 and 128. See `sort/sort_util.cj:24-71`, `sort/sort_util.cj:173-221`,
  `sort/sort_util.cj:224-303` and `sort/unstable_sort.cj:88-116`.
- The 19,692 merges exercise both directions at each internal split. Forward
  ties take the left item and backward ties take the right. A separate BFS
  explores 31,615 collapsed stacks of positive runs totaling at most 72,
  including pushes shorter than the actual minimum run. It checks length
  conservation, allocated depth before collapse, decreasing lengths and
  strict triple inequalities afterward. See `sort/stable_sort.cj:387-429`,
  `sort/stable_sort.cj:730-767`, `sort/stable_sort.cj:945-969`,
  `sort/stable_sort.cj:1058-1082` and `sort/stable_sort.cj:1192-1200`.
- These component checks omit primitive specializations, NaN comparators,
  quicksort partitioning, galloping optimizations and machine arithmetic.

### UTF-8 and Rune

- All 1,112,064 scalar values round-trip at their shortest width. The encoder
  model enforces the caller's scalar precondition. The decoder checks offsets,
  truncation, continuation tags, overlong forms, surrogate encodings and the
  upper limit. The 284,417 probes include empty input and every lead byte with
  zero to three suffix bytes from ten boundary values. Decoding consumes one
  scalar and may leave a suffix. See `unicode/unicode_extension.cj:3286-3319`,
  `core/char_extension.cj:162-187`, `core/string_common.cj:59-69`,
  `core/string_common.cj:103-129` and `core/string_common.cj:183-215`.
- Binary lookup is compared with linear membership at interval edges. Coverage
  includes all ASCII, the full whitespace table and selected non-ASCII rows
  for letters, numbers, case properties and mappings. Examples include
  alternating pairs, titlecase, supplementary letters, sharp S expansion,
  Turkic I and final sigma across combining acute. This samples the checkout's
  Unicode tables and locale rules. See `unicode/unicode_extension.cj:2072-2084`,
  `unicode/unicode_extension.cj:2567-2579`, `unicode/unicode_extension.cj:2908-2910`,
  `unicode/unicode_extension.cj:3089-3109`, `unicode/unicode_extension.cj:3211-3232`,
  `unicode/unicode_extension.cj:3393-3482` and `unicode/unicode_extension.cj:3678-3705`.

### Regex

- TLA+ models candidate selection, optional capture, greedy consumption, retry,
  emission and exhaustion for `(a)?(b*)` and `(a)?(b+)`. It checks leftmost
  search, cursor progress, greedy ends, group zero, the absent first group
  and a participating second group that may be empty. Abstract byte classes
  distinguish `a`, `b`, other leads and up to three continuations.
- Python explores 5,746 cursor states and 102,603 successful transitions for
  strings of up to four units chosen from `a`, `é`, `中` and `🙂` in both modes.
  Every legal whole span at or after the cursor is possible. A miss ends the
  consumer. Success strictly decreases the remaining byte budget, including
  an empty match later than the cursor. Native exhaustion corresponds to the
  managed past-end cursor. See `regex/regex.cj:48-57`, `regex/regex.cj:493-499`,
  `regex/regex.cj:708-737` and `regex/native/regex_match.c:798-814`.
- Capture checks cover paired unset sentinels, omitted trailing groups,
  disabled access, invalid indices and the 64-pair copy boundary with a
  deterministic retry. Containment applies to ordinary consuming groups here.
  Lookarounds, native engine search costs and errors are outside the model.
  See `regex/regex.cj:414-455`, `regex/native/regex_match.c:763-770` and
  `regex/match_data.cj:83-94,117-119`.
- The byte scanner checks all 256 word classifications and 6,825 scans of
  `\w+`, `ab`, `aa*`, `ab*` and `aa.` against enumerated substrings over
  `a`, `b`, underscore and LF through length 5. See `regex/regex.cj:60-106`
  and `regex/regex.cj:123-184`.

Python fails if a negative control survives or triggers the wrong invariant.
Controls cover unstable insertion, duplication, disorder, an outside write,
overlong and surrogate admission, an excluded range endpoint, stalled or
misaligned empty matches, a half-unset pair and a truncated capture vector.

## Reproduction

From the repository root, use Java 17 and set `TLA2TOOLS_JAR` to an absolute
path to the v1.8.0 jar. This checkout has no `tla/run_tla.py`. Discovery is in
`scripts/verify_all.py:85-100` and the release pin is in
`.github/workflows/formal.yml:27-28`.

```sh
python3 scripts/check_source_anchors.py --stdlib /root/cj_build/wt_009_stdlib
python3 scripts/check_source_anchors.py --stdlib /root/cj_build/wt_009_stdlib --no-siblings -v
cd tla/stdlib_regex_sort
timeout 30s python3 bfs_stdlib_regex_sort.py
(
  set -e
  tmp=$(mktemp -d "$PWD/.check.XXXXXXXX")
  trap 'rm -r -- "$tmp"' EXIT
  cp *.tla *.cfg "$tmp/"
  cd "$tmp"
  for model in SortInvariant RegexMatcher
  do
    java -XX:-UsePerfData -XX:+UseParallelGC -Djava.io.tmpdir="$tmp" -Duser.home="$tmp" \
      -cp "$TLA2TOOLS_JAR" tlc2.TLC -workers 2 -metadir "$tmp/$model-meta" "$model"
  done
)
```

The first command discovered sibling checkouts and exited 1 with 97 failures
in other manifests. The stdlib-only command exited 0 with 55 passing entries,
including all 11 here. Anchor checks establish file, symbol and pattern
presence. They do not establish equivalence of the models and the source.
