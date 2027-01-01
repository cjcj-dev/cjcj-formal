# cjcj-runtime Top-50 L0 symbols

## Status at v0.0.10

Checked against cjcj-runtime `c9732ffd10`: 55 theorems, 70 rejected mutants, 5 fixed findings, 0 open.

F1-F5 are all fixed. Each is now a regression pair: `fixed` proves the repaired branch (UNSAT) and `neg:before_fix` shows the old branch still violates
the property (SAT). Source anchors bind the repaired code. These are models of selected branches; the
runtime was not executed.

## Original audit (before the fixes)

Line numbers and results below refer to the revision audited at the time.

> **pins（v0.0.9）对账说明**：本套件最初基于 v0.0.10 集成树编写，正文的符号数量与源码行号沿用原稿；
> `anchors.json` 与 `run.py` 已逐条重绑到 `pins.json` 的 v0.0.9 源码，以二者为准。

Source: `../cjcj-runtime` at `cf6c1e2`, read-only. Targets are ranks 1-50 of the
cjcj-runtime table in `SYMBOL_COVERAGE_REPORT.md` (15 down to 11 decision points). None of them
appears in an existing `cjcj-formal` `anchors.json`. Twelve had moved since the report was
generated; `anchors.json` uses their current lines. `streamRead` is anchored to the Linux
implementation (line 718), not the fallback stub (line 714).

### Result

| Theorems (UNSAT) | Rejected mutants (SAT) | Finding witnesses (SAT) | Wall time |
|---:|---:|---:|---:|
| 50 | 65 | 5 | about 3.5 s |

### Findings

All five come from reading the source plus a Z3 witness. None was reproduced by running the runtime.

| ID | Status | Location | Problem |
|---|---|---|---|
| F1 | Reachable through the config API | `packages/rt_sched/sched_live.cj:6314`, `:6319` | Config keys match on five bytes only |
| F2 | Reachable through the config API | `packages/rt_sched/sched_live.cj:6295` | Decimal parser wraps past 2^64 |
| F3 | Needs a very small buffer | `packages/rt_api/src/rt_base_os.cj:1372` | Scale prefix dropped, unit kept |
| F4 | Latent: no non-test caller | `packages/rt_net/src/net_pal_darwin.cj:145` | Linux `SO_BROADCAST` not translated |
| F5 | Compiler emission of this form not confirmed | `packages/rt_eh/src/demangle_decompress.cj:746`, `:749` | Wrong scan start after `K<num>_`; span length wraps |

### F1: `schedApplyConfigV1` accepts unrelated keys

`schedCStrEqLit` (`sched_live.cj:6278-6285`) compares five bytes and never checks for the end of the
string. The comments at lines 6313 and 6318 (`"cjPro..." -> cjProcessorNum`) suggest the prefix match is
deliberate, so this is a design weakness rather than a slip. Any key starting `cjPro` sets `g_rtProcNum`, and any key starting `cjSta` sets `g_rtCoStackKB`.

- Witness: the key bytes spell `cjProfile`, which passes the test meant for `cjProcessorNum`.
- Impact: an unrelated entry overwrites the setting. Outside `sched_live.cj`, a search of `packages/`
  found these two globals read only by a test, so the effect today is on stored configuration.
- Fix: compare the full key including its NUL.

### F2: `schedParseDecimalU64` wraps, and the range check accepts the result

The parser takes up to 20 digits under `@OverflowWrapping` with no overflow test. The range checks at
`sched_live.cj:6316` and `:6321` see only the wrapped value.

- Witness: `v19=9223372036854775808, lastDigit=8`, that is the input `92233720368547758088`. Its low 64 bits are
  8, which passes `n > 0 && n <= 1024`. The smallest such input for 8 is `18446744073709551624`.
- Impact: an absurd value is accepted as 8 instead of rejected.
- Fix: use the guard already present in `parseScanU64` (`packages/rt_sched/width_ctl.cj:608`).

### F3: `rtApiFormatPrettyOrderInfo` can misstate the magnitude

The two-byte `Ki`/`Mi` prefix is skipped when it does not fit (line 1372), but the unit loop
(line 1386) still appends the unit if one byte is free.

- Witness: `number=512000`, unit `B`, `outCap=5` gives `500B` instead of `500KiB`.
- Impact: output is wrong by a factor of 1024 per dropped order. The only caller found is a test that
  passes 64 bytes, which is unaffected. Memory safety holds (theorem Types_08).
- Fix: skip the unit, or return an error, when a required prefix does not fit.

### F4: `netDarwinSockOptFromLinux` passes `SO_BROADCAST` through

For Linux `SOL_SOCKET`, option 6 (`SO_BROADCAST`) falls through to `else { optname }` and is returned
as 6. Darwin's value is `0x20`; that constant comes from the Darwin headers, not from this repo.

- Witness: `optname=6`.
- Impact: none found today: no non-test code in `packages/` calls the function. Its comment documents that
  unknown pairs pass through, so this is a gap in the table rather than a broken contract.
- Fix: add option 6 before the function is put to use.

### F5: `dcNamePath` rescans from the wrong position after `K<num>_`

When a `K<num>_` suffix is present, `flag` points past it, at `U`. Line 746 still starts the
file-number scan at `nameIdx + 1`, which is inside the suffix. The generic branch on line 755 uses
`flag`. If the scan fails, it returns `nameIdx + 1`, which is below `flag`, so `next - flag` wraps.

- Witness: `nameIdx=4, kLen=2, len=8`, matching the name `3fooK0_U`: `flag=7`, `next=5`, and the
  length passed on line 749 is 2^64 - 2.
- Impact: `dmSub` rejects the wrapped length, so no out-of-bounds read was found. The `U` part is not
  parsed, which can leave a name only partly decompressed.
- Fix: scan from `flag + 1` and handle failure before computing the span.

### Checked and rejected

- `timSatisfiesConstraint` reads `bounds.failed` and `bounds.count` after `bounds.release()`. This is
  safe: `release()` unmaps the buffer and does not touch those fields.
- `dmDemangle` with a `_CV` name lacking `$` computes `NPOS - 3`. `dmSub` rejects it (Types_02).

### Open question

`dmDemangle` (`packages/rt_eh/src/demangler.cj:1097-1098`) searches for `$real` anywhere in the name
but always strips the last five bytes. That is correct only if `$real` is always a suffix, which the
source does not say. It is not counted as a finding.

### Limits

- Models are hand-written abstractions. The patterns in `anchors.json` detect source drift; they do
  not prove that a model matches the code.
- Each theorem covers the property printed by `run.py`, not the whole function. Callee contracts and
  address ranges are assumptions stated in the model. Loops are single inductive steps or small
  unrollings. Concurrency and GC interleavings are not modelled.
- Types_06, Types_28, Types_39 and Types_43 use integer arithmetic, because their 64-bit bitvector versions
  were slow or timed out. No-wrap conditions are proved or assumed explicitly in each model.
- Types_50 excludes the `K<num>_` suffix, because the property fails there (F5).
- The F1, F3, F4 and F5 witnesses are concrete cases that Z3 confirms. Only F2 searches for its input.
- Timings were measured with Z3 5.5.0 only. Another version could be slower.
- This is not an exhaustive audit of the 50 functions.

### Run

```
RT_ROOT=/path/to/cjcj-runtime python3 run.py
```

Every solver has a 5000 ms timeout. `unknown`, source drift, or fewer than 50 theorems or 50 mutants
makes the run fail.

`check_source_anchors.py` scans only its own repository, so it was copied unmodified to a scratch
mirror holding this `anchors.json`, and run with `--no-siblings --require-all`: 50 passed, 0 failed.
