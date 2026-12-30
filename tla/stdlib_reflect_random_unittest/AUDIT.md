# Bounded audit of std.random, std.reflect and std.unittest

Source revision `114939eb29a9d00899ced18572c54f5220076701` in
`/root/cj_build/wt_009_stdlib`. Citations are relative to `stdlib/libs/std/`.
These are pure logic models. They neither compile Cangjie nor invoke runtime
intrinsics. The source checker verifies the presence of references. Equivalence
between the models and the implementation remains a review obligation.

| Check | Observed result |
| --- | --- |
| TLC, four-bit words | Passed safety, deadlock and termination checks. 4,096 initial states, 16,850 generated, 12,754 distinct, depth 14 |
| Python 3.13 | Exit 0 in 1.88 s. All 21 negative controls detected |
| Source anchors | All 177 symbol and pattern checks in this manifest passed across 15 files |

## Logic edge cases

These examples run in the Python suite without mutations. They describe
observable implications of the source logic, including intentional policies.

### [FIND] Any can be its own superinterface

For the canonical `Any` interface the loop drops an entry equal to its own
pointer. The fallback then adds `Any` if absent. Even an empty incoming list
therefore produces a self edge. A recursive hierarchy walk needs a visited set.
The model checks reachability with this edge present.
See `reflect/type_info_cjnative.cj:669-694`.

### [FIND] A dotted generic argument can change the sealed package lookup

Given the qualified name `p.Root<q.T>`, the last dot selects `p.Root<q` as the
package. A failed package lookup then yields an empty collection, just like a
successful scan with no matches. This is a conditional string-level witness.
Whether a particular backend exposes a sealed specialization under that spelling
remains unverified. See `reflect/type_info_cjnative.cj:533-542,560-572`,
`reflect/interface_type_info_cjnative.cj:66-83` and
`reflect/package_info_cjnative.cj:51-67`.

### [FIND] Suite hooks can run when the name filter selects no cases

Take suite `S` with one ordinary case `foo`, no skip flags and filter `S.other`.
The suite name passes. The framework retains the case, so the lifecycle runs.
Only inside `tryRun` does the user filter reject `S.foo`. With successful hooks
the trace is `BeforeAll → Skip → AfterAll`. An explicit skip on the only case
would suppress both hooks. See `unittest/filtration.cj:204-258`,
`unittest/execution.cj:107-118` and
`unittest/suite_executor.cj:31-58,82-112,265-270`.

### [FIND] A second failure during cleanup can disappear from the aggregate

When both suite hooks fail, `AfterAll` still executes and receives a completion
callback, but only the `BeforeAll` failure enters the suite result. Likewise a
failed body followed by a failed `AfterEach` keeps only the earlier failure.
The latter suppression is explicitly documented in the code. The model tracks
execution separately from the failure retained by the aggregate.
See `unittest/suite_executor.cj:46-69,115-128,159-178`.

## Verified properties and bounds

### Integer sampling

- The TLA+ spec covers every signed and unsigned four-bit upper bound, seed
  and odd stride modulo 16. Invalid bounds terminate without consuming a word.
  Valid calls reject negatives and the high tail, advance once per draw and
  return the first acceptable residue in `[0, upper)`. A full cycle visits
  zero, so weak fairness of algorithm steps suffices for termination. Python
  independently runs reverse BFS from acceptable words for all 48,896 analogous
  eight-bit graphs. Every starting word reaches acceptance in at most 192 draws.
- Let `C = Max + 1` count nonnegative words and `u > 0`. The source's inclusive
  threshold equals `floor(C/u) * u - 1`. Each residue has exactly `floor(C/u)`
  accepted preimages. Python counts them for every bound at 3, 4 and 8 bits
  and checks boundary values at 16, 32 and 64 bits. For UInt8 and upper 3,
  only 255 is rejected, leaving 85 preimages per residue. Signed calls also
  reject the entire negative half, even for upper 1.
  See `random/random.cj:194-221,249-291,305-383,397-475`.
- The Python cache model checks three 312-word blocks for each seed in
  `{0, 1, 5489, 2^63, 2^64-1}` against same-seed replay and an append-only
  MT19937-64 recurrence. They share initialization and tempering. A fixed
  first-word check for 5489 supplements that comparison. From each of 624
  offsets per seed it tests every valid eight-bit bound and eight representative
  bounds per wider signedness and width. All 1,341,600 calls completed within
  the 64-draw budget. The maximum was 26. See `random/random.cj:41-55,76-93`,
  `random/random.cj:112-150,233-239,609-624`.

Equal preimage counts address modulo bias for uniform raw draws. They do
not establish independence or statistical uniformity of MT streams. The
full-cycle abstraction and measured MT prefixes give separate bounded
termination results. A stream that repeats a rejected word forever would
never terminate. Default seeding, floats and Gaussian sampling are outside scope.

### Reflection

- For 24,576 hierarchies, BFS through reflected edges agrees with transitive
  closure on declared edges. The domain has Object, three derived classes,
  Any and three other interfaces. Classes choose earlier class parents.
  Twelve optional edges cover implements and interface inheritance. Checks
  include reflexivity, transitivity, antisymmetry on canonical types, class
  root reachability, interface kinds, universal Any and boxed targets.
  The native `isSubType` relation is assumed to be nominal reachability on
  this domain. Metadata is well formed, with unique input interface entries.
  See `reflect/intrinsic_cjnative.cj:212-216`,
  `reflect/type_info_cjnative.cj:669-724` and
  `reflect/class_type_info_cjnative.cj:93-107`.
- All 8,192 low 13-bit masks exercise decoding, flag membership, sealed
  visibility, variable mutability and abstract construction rejection before
  constructor lookup. This checks bit semantics independently of which flag
  combinations the compiler permits. Sealed scans for one class and one
  interface cover both package partitions, skip Nothing and return empty for
  unavailable metadata or unsealed roots. Under reflexive subtyping the scan
  includes the root if listed. See `reflect/modifier_info.cj:25-59,104-140`,
  `reflect/package_info_cjnative.cj:234-253`,
  `reflect/class_type_info_cjnative.cj:113-161` and
  `reflect/interface_type_info_cjnative.cj:48-96`.

### Unit tests

- 842 name inputs cover up to two clauses over ten patterns with both signs,
  ordinary and top-level names. The wildcard dynamic program is checked against
  full regex matches. Another 400 inputs check tag groups over two tags using
  set inclusion, including case additions to suite tags. All 256 combinations
  of framework exclusion, skip flags, no-run and name/tag decisions are composed
  with the lifecycle. See `unittest/filtration.cj:95-101,118-125,134-285,288-386`
  and `unittest/common/configuration.cj:206-221`.
- BFS compares complete histories against a declarative trace language for
  zero to two cases, including framework removal, explicit skips, user filters,
  no-run and both outcomes of each hook and body. The 266 terminal histories
  across plans check ordering, setup failure gates, cleanup and result retention.
  See `unittest/suite_executor.cj:31-88,90-113,135-179` and
  `unittest/result.cj:204-214,289-291`.
- All 121 programs of up to four checks cover success, failed expectation and
  failed assertion. Expectations continue, uncaught assertions stop the body
  and their recorded failures count once. See `unittest/assert.cj:46-69,101-122`,
  `unittest/framework.cj:118-136,253-283,294-308` and
  `unittest/test_case_executor.cj:201-212,318-331`. The model assumes ordinary
  sequential tests, one body execution, no parent assertion context and no
  user catch. It excludes worker scheduling, timeout races, mocks and shrinking.

## Sensitivity and reproduction

Each Python mutation must violate its designated property. Surviving faults,
wrong properties and unexpected exceptions fail the run. Controls cover cache
refill, range guards, modulo bias, retry progress, hierarchy and mask errors,
filter precedence, assertion accounting and lifecycle failures. A separate
temporary TLC copy replacing the threshold by Max violated `Balanced` at
unsigned upper 3.

Run from the formal repository root. The checker scans other manifests too
and skips repositories without a supplied checkout.

```sh
python3 scripts/check_source_anchors.py --stdlib /root/cj_build/wt_009_stdlib --no-siblings
(
  set -e
  cd tla/stdlib_reflect_random_unittest
  timeout 30s python3 -B bfs_stdlib_reflect_random_unittest.py
  tools=/tmp/npt_tlc_dl
  tmp=$(mktemp -d "$PWD/.check.XXXXXX")
  trap 'find "$tmp" -depth -delete' EXIT
  HOME="$tmp" TMPDIR="$tmp" "$tools/jre/bin/java" -XX:-UsePerfData -XX:+UseParallelGC \
    -Xmx512m -Duser.home="$tmp" -Djava.io.tmpdir="$tmp" -cp "$tools/tla2tools.jar" \
    tlc2.TLC -workers 1 -metadir "$tmp/states" \
    -config RandomRangeSampling.cfg RandomRangeSampling.tla
)
```
