# Bounded audit of stdx effects, serialization and logging

The checkout at `/tmp/wt_stdx_enc_log` was at `6fdc0db8bfeedc1b2132bd5f17722f527ab3874f`.
The modeled files matched the stdx pin `1d65f0dedd8ab43916be029aa5b9d33a8655f8d3`.
Source paths below are relative to that checkout. The checks run pure logic
models. They do not execute Cangjie, the compiler or the runtime.

**Deferred resume is a contract assumption.** The effect build lists only
`effect.cj`, `common.cj` and `immediate.cj` in `src/stdx/effect/CMakeLists.txt:8-12`.
`src/stdx/effect/effect.cj:11-18` defines the exception and
`doc/libs_stdx_en/effect/effect_package_api/effect_package_exceptions.md:3-11`
specifies at most one resume. This checkout contains no deferred continuation
implementation or token guard in that package. Both models explore a proposed
scoped protocol. Passing those checks cannot establish runtime enforcement.

## Results

| Check | Completed search |
| --- | --- |
| TLC, deadlock checking enabled | 18,569 states generated, 4,242 distinct, depth 10, queue empty, no errors |
| Python effect BFS | 42,216 states and 208,152 transitions |
| DataModel | 1,041 typed and boundary cases, additional witnesses and 33,160 field lookups |
| Logger | 729 gate combinations and 2,115 records rendered in both formats |
| Negative controls | All 17 Python mutations detected by their designated checks |
| Source anchors | All 17 entries in this manifest passed with repository `stdx` |

Python exited 0 in about 0.6 seconds. As a separate TLC sanity check, replacing
the restore on resume with an unchanged active stack in a temporary copy
violated `ScopeRestored` after pushing A, performing A and returning a result.

## [FIND] Nested options lose presence information

At `src/stdx/serialization/serialization/serializable.cj:554-582`, `Some(x)`
serializes directly as `x`, and the decoder maps every `DataModelNull` to
outer `None`. For `Option<Option<Int8>>`, both `None` and `Some(None)` produce
the same null node. Even with the original target type the latter decodes to
`None`. The suite checks this collision explicitly. Preserving both states
would require an extra presence tag or a restriction on nullable payloads.

## [FIND] An open logger at OFF can still emit records

`src/stdx/log/logger.cj:39-54` checks the threshold in the string and lazy
overloads. The direct record overload in `src/stdx/logger/text_logger.cj:41-43`
and `src/stdx/logger/json_logger.cj:41-43` forwards to
`src/stdx/logger/common_logger.cj:74-96`, which checks closure and writes
without testing the level. A DEBUG record therefore reaches an open OFF
logger via `log(record)` even though `debug(...)` is suppressed.

There is also an equality boundary in the filtered overloads. OFF has value
`0x7FFF_FFFF` and comparison is numeric and inclusive
(`src/stdx/log/log_level.cj:13-14,37-53`). Using OFF itself as the event level
passes an OFF threshold. This does not affect the six ordinary severity helpers.
Callers relying on filtering of prebuilt records need an explicit enabled check.

## [FIND] Nested text keys can produce indistinguishable maps

`src/stdx/log/log_value.cj:18-25,85-89` emits map entries in iteration order.
`src/stdx/logger/text_logger.cj:153-169,202-215` separates nested names and
values with colons and entries with commas. Neither punctuation mark triggers
quoting in `src/stdx/logger/str_ext.cj:63-76`. A single entry with key
`a:1,b` and integer value 2 renders as `{a:1,b:2}`. The ordered entries
`a → 1` and `b → 2` render identically. The suite checks that JSON distinguishes
these inputs. Quoting every nested name would remove this ambiguity.

## [FIND] Duplicate JSON names can hide built-in fields

`src/stdx/logger/common_logger.cj:68-85,125-138,177-184` writes built-ins,
inherited attributes, then record attributes. The writer appends each name
without deduplication (`src/stdx/logger/json_logger.cj:79-86` and
`src/stdx/encoding/json/stream/json_writer.cj:99-108,161-177`). For a message
`original` and attribute `("msg", "other")`, both names appear. A consumer
that retains only the last value sees `other`. The order check uses a
pair-preserving parser so duplicate names remain observable.

## What the checks establish within the bounds

### Effects

* One thread-local box holds up to three frames. Commands A and B model
  exact type matches with compatible result casts. TLC uses registration
  sequences A, B, AB and ABAA and two fresh tokens. Python adds ABAB and
  allows three tokens. The search checks nearest frame and last registered
  matching case independently of the reverse scan, including extra slots.
  Only a miss can invoke the throwing default A or returning override B
  (`src/stdx/effect/common.cj:32-50,54-105`, `src/stdx/effect/effect.cj:20-32`).
* While a handler runs, only its parent chain is visible. A nested perform
  searches that prefix. Result, exception and error restore the saved caller,
  including any skipped frames. Frame exit restores the parent before the
  finalizer runs (`src/stdx/effect/immediate.cj:34-68`).
* A fresh top token can resume immediately or park and resume later.
  Parking blocks dispatch and keeps the saved scope. Delivery consumes only
  the top token. Spent IDs never become live again. A repeated attempt leaves
  scope and delivery counts unchanged. Python also checks rejected attempts
  to bypass a nested call. These are safety checks with no eventual-resume
  guarantee. The bounds exclude token migration, new frames inside handlers,
  reentrant finalizers, failed result casts and cross-thread scheduling.

### DataModel

* The target schema supplies integer width, float width, collection type
  and Rune versus String. Tags alone cannot reconstruct these distinctions.
  The model checks typed round trips on boundary representatives, signed
  zero, single Unicode scalars, options with non-null payloads, arrays,
  lists, sets and string-keyed maps. Ordered rows have lengths zero through
  three and include optional elements. Sets use membership equality and maps
  use a fixed iteration order. See `src/stdx/serialization/serialization/data_model.cj:22-210,444-464`
  and `src/stdx/serialization/serialization/serializable.cj:65-332,338-548,588-749`.
* Wrong tags, invalid rune lengths, out-of-range conversions, a malformed
  sequence and a non-string map key exercise rejection. The signed Int64
  carrier excludes UInt64 values above its maximum. Integer-to-float probes
  cover both signs around the explicit limits 2¹¹−1, 2²⁴−1 and 2⁵³−1
  (`src/stdx/serialization/serialization/serializable.cj:18-36,200-230,360-444`).
  Checked casts and finite IEEE binary formats are assumed.
* From 7–10 unique fields, suffixes of up to four operations exercise
  replacement, append, exposure and same-size alias edits. A linear oracle
  checks field order, lookup and null on a miss across the lazy index
  threshold of eight (`src/stdx/serialization/serialization/data_model.cj:217-231,263-305,319-385`).

### Logging

* All eight standard levels and an INFO-valued alias are crossed with three
  overloads and three close timings. Disabled lazy messages stay unevaluated.
  An enabled lazy message can run even if the record is later discarded.
  Closure before entry or at the lock prevents output
  (`src/stdx/log/logger.cj:39-54`, `src/stdx/logger/common_logger.cj:74-110`).
* Both structured formats preserve the order time, level, msg, inherited
  batches, record attributes. The text oracle checks separators, quoting,
  control escapes, nesting and one final LF. JSON is parsed with ordered
  pairs and checked for scalar types, arrays, objects and line framing.
  See `src/stdx/logger/str_ext.cj:14-76`, `src/stdx/logger/text_logger.cj:120-141,153-230,256-259`
  and `src/stdx/encoding/json/stream/string_serialize.cj:56-73,98-152`.
* An absent JSON-serializable option takes the JSON fast path to `null`.
  A direct `writeNone` writes the JSON string `"None"`
  (`src/stdx/logger/json_logger.cj:55-57,82-86`,
  `src/stdx/encoding/json/stream/json_serializable.cj:186-194`).
  Formatting uses a fixed timestamp, WARN and representative values.
  It abstracts date formatting, native numeric printing, buffering and I/O.

Negative controls change dispatch order, scope visibility, parking, error
restoration, token reuse, carriers, sequence order, float limits, index
invalidation, filtering, evaluation, close checks, attribute order, quoting,
JSON null and line termination. An unexpected failure or undetected mutation
makes the runner fail.

## Reproduce from the formal repository root

```sh
python3 scripts/check_source_anchors.py --stdx /tmp/wt_stdx_enc_log --no-siblings
cd tla/stdx_log_serialization_effect
time python3 bfs_stdx_log_serialization_effect.py
python3 - <<'CHECK'
from pathlib import Path
from shutil import copy
from subprocess import run
from tempfile import TemporaryDirectory

with TemporaryDirectory(dir=Path.cwd(), prefix=".check.") as work:
    for filename in ("EffectHandlerStack.tla", "EffectHandlerStack.cfg"):
        copy(filename, work)
    run(["/tmp/npt_tlc_dl/jre/bin/java", "-XX:-UsePerfData", "-XX:+UseParallelGC",
         "-Xmx512m", f"-Djava.io.tmpdir={work}", f"-Duser.home={work}",
         "-cp", "/tmp/npt_tlc_dl/tla2tools.jar", "tlc2.TLC", "-workers", "1",
         "-metadir", f"{work}/states", "-config", "EffectHandlerStack.cfg",
         "EffectHandlerStack.tla"], cwd=work, check=True)
CHECK
```

The anchor checker scans the whole repository. Entries for unprovided
repositories are skipped. Add `-v` to see each checked entry.
