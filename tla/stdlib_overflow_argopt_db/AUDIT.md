# Overflow, command-line parsing and SQL lifecycle audit

The models cover stdlib revision `114939eb29a9d00899ced18572c54f5220076701`.
Source paths below are relative to `stdlib/libs/std/` unless otherwise marked.
These are finite logic checks. They neither execute Cangjie nor require a database.

| Check | Observed result |
| --- | --- |
| TLC with the supplied configuration | 1,109,465 states generated, 119,512 distinct, depth 19, queue empty, no errors |
| Python arithmetic | 676,536 vectors, each covering five policies |
| Python parser | 14,425 argument lists plus specification registration checks |
| Python SQL BFS | 5,951 states and 18,556 edges at capacity 1, 37,052 states and 208,117 edges at capacity 2 |
| Python controls | All 18 mutations detected, full script exited 0 in about 1.7 seconds locally |
| Source anchors | All 16 files and 167 symbol or pattern checks in this manifest passed |

## Findings in the unmodified logic

### [FIND] Closing the pool need not wait for checked-out connections

The close comment promises to block until all connections have returned and
closed. In the trace `reserve → create → close`, the entry remains with the
borrower. Pool close marks the pool closed, cancels the timer and drains the
idle queue. It never waits on the live list. The outer call then closes the
underlying datasource. A driver that returns immediately allows close to
finish with a borrower outstanding. A later proxy return takes the discard path.

A related trace is `reserve → close → create`. A constructor that succeeds
across close can still publish an entry. The successful acquisition branch
returns a proxy without rechecking the close flag. This concerns a call
already in progress. A fresh call observes the closed flag and is rejected.

See `database/sql/pooled_datasource.cj:159-173,186-197`,
`database/sql/resource_pool.cj:187-220,241-245,299-314` and
`database/sql/proxy_conn.cj:38-43`.

### [FIND] The default idle limit and an explicit zero behave differently

The constructor passes zero directly to the options record. On the first
idle-timeout sweep the survivor list starts empty, so its size already meets
the limit. Even a fresh idle entry is discarded. Setting the public property
to zero instead stores `Int32.Max`. The Python trace `enqueue → trim 0`
models the constructor path. The limit applies at a sweep, not at enqueue.

See `database/sql/pooled_datasource.cj:21-22,43-52,112-123`,
`database/sql/pool_option.cj:28-34` and
`database/sql/resource_pool.cj:69-79,123-148,324-336`.

### [FIND] A proxy can return an entry while its transaction is active

With the caller precondition removed, the model reaches
`create → begin → proxy close → enqueue → reuse`. The proxy forwards
transaction creation to its delegate. Its close method guards against
duplicate release but does not check transaction state or invoke rollback.
An unexpired, valid entry can reach another proxy. Whether transaction state
persists depends on driver cleanup. The positive models assume callers finish
before returning a connection.

See `database/sql/proxy_conn.cj:38-43,52-57`, `database/sql/pool.cj:48-51`,
`database/sql/resource_pool.cj:232-265` and `database/sql/transaction.cj:151-202`.

### [FIND] A repeated short flag reaches the “unreachable” error

With `a` a no-value flag, `-aa` accepts one prefix rune and stops at the
duplicate. The last-rune branch then handles another no-value option by
raising the internal-error variant of `ArgumentParseException`. Separate
`-a -a` has the same outcome. No queued callbacks run. Repeated
`--alpha --alpha` succeeds for the corresponding full specification.

See `argopt/arg_opt.cj:627-645,649-684,722,786-792`.

### [FIND] Duplicate detection depends on registration order for non-ASCII names

Registering short `é` before long `é` succeeds. The reverse order raises
a duplicate error. The long-option check consults short names only for
one-byte strings, while the short-option check converts the rune to a full
string. These two accepted specs can share one result-map key.

See `argopt/arg_opt.cj:572-605,611-624` and `core/string.cj:91-101,525-531`.

### [FIND] Checked and throwing remainder differ at signed MIN and −1

For Int8, `-128 % -1` has mathematical remainder zero. The checked intrinsic
uses the signed division overflow guard for both operations and returns
`None`. Carrying therefore produces `(true, 0)`. Throwing remainder returns
zero, while throwing division raises overflow. A blanket equivalence between
checked failure and thrown overflow would be false. Zero divisors take the
arithmetic exception path in every policy.

The stdlib declares these intrinsics in `overflow/checked_op_cjnative.cj:20-24`,
`overflow/throwing_op.cj:20-24` and `overflow/wrapping_op.cj:20-24`.
See also `overflow/carrying_op.cj:41-47`. For this boundary the model uses
the local compiler checkout `wt_009_cjcj` at
`cbad7d193414e80fed3b2ac9b74fe966a2eab9b6`,
`packages/codegen/src/OverflowDispatcher.cj:551-587,625-645,663-675`.
Compiler behavior is an explicit assumption outside the stdlib-only manifest.

### [FIND] The documented shift exception differs from the implementation

The throwing interface mentions `OverflowException` and negative counts.
The operand type is UInt64. A count equal to the width raises
`OvershiftException`, which directly extends `Exception`.
See `overflow/throwing_op.cj:80-88,153-165,748-760,836-848`.

## Verified properties and bounds

### Integer policies

The Python suite enumerates all signed and unsigned byte pairs. For 16, 32
and 64 bits it uses the Cartesian product of endpoints, their inner neighbors,
half the maximum, 0, 1, 2 and signed −1 and −2. The 32- and 64-bit cases
also represent the two native widths. It checks add, subtract, multiply,
divide, remainder, increment, decrement, negation and both shifts. Int64
power uses exponents 0, 1, 2, 3, 62, 63, 64 and 65.

The oracle checks modular congruence and range, endpoint saturation, checked
presence, throwing results and the carrying pair. Integer quotient truncates
toward zero. Remainders have the dividend's sign or are zero, and reconstruct
the dividend with the quotient modulo the word size. Signed MIN divided by
−1 wraps to MIN and saturates to MAX. The checked remainder exception above
is explicit. Non-shift arithmetic models the integer policies of the intrinsic
declarations, without proving their compiled implementation.

For width W, counts include 0 through W+1, 2W−1, 2W and UInt64.Max. Checked
and throwing shifts validate the count. Wrapping masks it, and saturation
caps it at W−1. Valid left shifts may discard high bits. For example, Int8
`127 << 1` yields −2 without a carry. The independent oracle uses powers
of two, floor division and modular arithmetic.

See `overflow/checked_op.cj:11-48,67-229`,
`overflow/checked_op_cjnative.cj:11-36`, `overflow/carrying_op.cj:28-68,174-176`,
`overflow/saturating_op.cj:11-36,89-102,434-449`,
`overflow/wrapping_op.cj:11-36,81-97,437-449` and
`overflow/throwing_op.cj:11-36,153-165`.

### Argument parser

All lists of length 0 through 3 over 24 tokens are compared with a separate
table of token meanings. The state machine follows Start, Option, NonOption
and End. A decreasing rank checks progress on token reprocessing. Tests cover
single-dash long priority, short clusters, required and optional values,
empty and embedded equals, missing and unknown options, full-name aliases,
last-value wins, positional order and the sticky terminator. A required option
can consume `--` as its value. Success invokes callbacks in occurrence order
with the non-option callback last. Parse failure invokes none. The model
assumes nonthrowing callbacks on every spec and checks error classes rather
than diagnostic text. The deprecated ArgOpt class is outside this model.

See `argopt/arg_opt.cj:445-470,557-625,627-741,743-793,810-812`,
`core/string.cj:1247-1252,3348-3356,3483-3502` and
`collection/hash_map.cj:1273-1282`.

### Pool and transactions

TLC explores three clients, two simultaneous slots, three fresh entry
identities, two transaction handles per lease and two savepoint names.
Idle entries can be reused indefinitely. A constructor can fail even when
the supply of fresh identities is exhausted. The checks cover these rules.

- The count equals live entries plus pending reservations and stays within capacity.
- Every live entry belongs to exactly one borrower or one idle queue position.
  A pending client holds no lease. Destruction occurs at most once per identity.
- Close drains idle entries. Shutdown prevents new admissions and count growth.
  Admitted constructors and borrowers may remain outstanding.
- Only a lease holder can begin. At most one handle is active per lease.
  A terminal handle resets only on return. Savepoints are unique and scoped
  to an active transaction.

Python additionally separates the proxy close flag change from pool return,
retains three single-use proxy identities, checks FIFO reuse and idle trimming,
and uses one transaction handle per proxy. Each savepoint name is unique
while live. Rollback to a name retains it and removes later names. Release
removes the target and later names. Full rollback and commit clear all names.
These are chosen driver rules. The stdlib supplies interfaces and disallows
parallel transactions, leaving detailed savepoint semantics to drivers.

Both models use a fixed capacity, successful destruction and atomic idle
maintenance. Timeouts and rejected operations with no state change are
implicit. Expiration is nondeterministic. The models omit resizing, queue
internals, the gap before reservation after the outer close check, driver
errors during transaction operations, isolation levels and progress guarantees.

See `database/sql/resource_pool.cj:95-120,151-220,232-314,324-336`,
`database/sql/connection.cj:52-58` and `database/sql/transaction.cj:167-201`.

## Negative controls and reproduction

Seven arithmetic mutations corrupt carry, saturation, shift bounds or
div/mod behavior. Three parser mutations run actions early, lose an alias
or ignore the terminator. Eight SQL mutations overbook, leak a reservation,
requeue after close, repeat a proxy return, retain savepoints after completion,
finish twice, drop a rollback target or over-trim idle entries. The script
fails if a mutation survives. Separate scratch TLC runs changing the capacity
guard from `<` to `<=` and removing the no-active-handle guard from Begin
violated Accounting and TransactionSafety respectively.

Run from the formal repository root. The checker scans all manifests and
skips entries for repositories omitted from the command. No entry from this
manifest was skipped. The scratch directory confines TLC state and JVM
temporary files to the model directory.

```sh
python3 scripts/check_source_anchors.py --stdlib /root/cj_build/wt_009_stdlib --no-siblings
cd tla/stdlib_overflow_argopt_db
python3 bfs_stdlib_overflow_argopt_db.py
(
  set -e
  scratch=$(mktemp -d "$PWD/.check.XXXXXXXX")
  trap 'find "$scratch" -depth -delete' EXIT
  cp SqlPoolTransaction.tla SqlPoolTransaction.cfg "$scratch/"
  cd "$scratch"
  TMPDIR="$PWD" HOME="$PWD" /tmp/npt_tlc_dl/jre/bin/java \
    -XX:-UsePerfData -XX:+UseParallelGC -Xmx512m \
    -Djava.io.tmpdir="$PWD" -Duser.home="$PWD" \
    -cp /tmp/npt_tlc_dl/tla2tools.jar tlc2.TLC -workers 1 SqlPoolTransaction
)
```
