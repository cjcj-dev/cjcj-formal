# Actor delivery and encoding audit

The source revision is `1d65f0dedd8ab43916be029aa5b9d33a8655f8d3` in
`/tmp/wt_stdx_enc_log`. Paths below are relative to that checkout. These
findings are source traces. TLC and Python execute bounded models. Neither
executes the Cangjie runtime. No stdx files were changed.

## [FIND] A timed future read can block indefinitely

`src/stdx/actors/actor_future.cj`, `ActorFuture.execute` (86–99) and
`ActorFuture.get(timeout: Duration)` (48–69).
The contract in `doc/libs_stdx_en/actors/actors_package_api/actors_package_classes.md`
(57–68) specifies a maximum wait for positive timeouts.

1. Post one closure. The worker enters `execute`, locks `mtx` and starts
   the closure. Let the closure wait for a signal from the caller.
2. The caller invokes `get` with a positive timeout before sending the
   signal. It sees `isReady == false`, records the time and blocks acquiring
   the same mutex at line 56.
3. The deadline passes. The caller cannot reach the elapsed-time check or
   the timed condition wait. If the caller planned to signal after the
   timed call returned, neither thread can make progress.

One future and two threads suffice. Even without a dependency cycle, if
the closure simply finishes late, the caller can return `Some` after the
deadline because readiness is tested before elapsed time. A waiting reader
can also be delayed while reacquiring the mutex after a timed condition wait.
Evaluate the closure and capture its outcome outside the publication lock.
Hold the lock for result publication and notification. If late results must
be distinguished, record completion time and compare it with the deadline.
The mailbox model checks publication counts and eventual delivery under
terminating handlers. It makes no claim about reader deadlines.

## [FIND] A reentrant post can block the only consumer

`src/stdx/actors/actors.cj`, `SequentialDispatcher.startActorLoop` (31–50)
and `post` (53–56), and `src/stdx/actors/mailbox.cj`,
`BoundedMailbox.add` (22, 29–38). This depends on the blocking semantics
of `ArrayBlockingQueue.add` when full.

1. The sole worker starts one closure with access to its own dispatcher.
2. Inside that turn, submit 1,000 more closures to the same empty FIFO.
3. The next self-post waits for space. Only the blocked worker can remove
   an item. No wait on a future is needed.

This is the minimum fill from an empty queue at the default capacity.
Priority mode has the same boundary for a single level. A nonblocking
self-post that reports a full mailbox would let the caller handle this
case. The model treats a full mailbox as backpressure on external senders.

## URL findings

Unless indicated otherwise the file is `src/stdx/encoding/url/url.cj`.
The examples use short inputs so each transition can be followed directly.

### [FIND] An escaped host bracket becomes a structural delimiter

`URL.parseRegHost` (518–527), `URL.writeUserHostPath` (1039–1045),
`URL.parseFromIpv6Host` (309–329), and `src/stdx/encoding/url/url_util.cj`
(`IPV6`, `HOST` and `encodeEscapedBytes`, 102–112, 228–249).

`URL.parse("//%5B")` accepts a one-byte registered name and decodes it to
`[`. The combined host mask allows literal brackets, so `toString()` emits
`//[`. Reparsing now requires a closing bracket and throws. Use the
registered-name mask for a domain and emit brackets only for IP literals.

### [FIND] Empty passwords disappear

`URL.parseUserInfo` (626–641), `URL.hasRawUserInfo` (981–991),
`URL.writeUserHostPath` (1028–1038) and `UserInfo.toString` (1265–1269).

`URL.parse("//u:@h")` stores `Some("")` for the password. Serialization
emits `//u@h`, which reparses with `None`. The smallest field-level case
is `UserInfo("", "").toString()`, which emits an empty string instead of
`:`. Test presence of the password option independently of its length.

### [FIND] Dot removal can erase an invalid escape before validation

`URL.parsePath` (551–560), `URL.normalizePath` (569–580),
`URL.checkAndDecode` (648–691) and `src/stdx/encoding/url/url_util.cj`,
`removeDotSegments` (436–493).

`URL.parse("a:/%/..")` removes the only malformed segment, `/%`,
and validates just `/`. The same input without `/..` throws. Validate
the original escapes before removing literal dot segments. Retain the
raw spelling when deciding which segments are dots.

### [FIND] Malformed escapes survive parsing in query and opaque fields

`URL.parseURL` (242–272), `URL.parseQuery` (602–608), the `query`
getter (116–133), and `URL.toString` (1000–1025).

`URL.parse("?%")` succeeds and serializes as `?%`. Reading `query` then
throws. The shortest opaque case `URL.parse("a:%")` stores a bare percent
and emits it unchanged. Both defer or omit the escape error promised at
parse time by `doc/libs_stdx_en/encoding/url/url_package_api/url_package_classes.md`
(480–508). Syntax can be validated while retaining lazy materialization.

### [FIND] Constructed or replaced components can fail to reparse

* `URL.replace` (821–826) checks digits only. Replacing the port of
  `a://h` with `Some("0")` emits `a://h:0`, rejected by `URL.parsePort`
  (582–599). Zero is the shortest numeric witness.
* `URL.replaceUserInfo` (732–739) accepts `Some("@")` via `URL.replace`
  on `a://h` and encodes it as `%40`. The emitted `a://%40@h` is rejected by
  `URL.parseUserInfo` (626–645).
* `URL.init` (174–189) accepts an empty scheme and hostname with the
  two-character path `//`. `URL.writePath` (1057–1074) prints `//`,
  rejected by `URL.tryParseFromAuthority` (286–305). A one-byte NUL
  path also constructs successfully, serializes as `%00` and fails
  `URL.checkAndDecode` (679–682).
* `URL.replacePath` (759–774) accepts `Some("/")` on `URL.parse("a:x")`.
  The new path is `/`, but `URL.toString` (1012–1016) still emits `a:x`
  because `shallowCopy` (891–909) retained the opaque field.

These cases concern the URL object and serialization. The public
string codecs have separate contracts, including support for `%00`.

## Scope and falsified assumptions

* One dispatcher has one worker. Two sequential external senders each have
  two messages. The per-queue capacity is two. The two priority levels
  stand for 1 and 10. A pending signal can be overtaken by consumption of
  the corresponding item with another item's credit. The model abstracts
  the queue implementation, waits, notification and polling as atomic
  operations or stuttering. Result classes are fixed per message, since
  success, exception and error take the same publication path.
* **Unconditional FIFO across priorities is false by design.**
  `src/stdx/actors/priority_queue.cj`, `ConcurrentPriorityQueue.add/remove`
  (36–59), selects the highest nonempty level. One sender can post low
  then high before selection. The shortest model trace is
  `Enqueue(1) → Signal(1) → Enqueue(2) → Acquire → Start(2)`.
  The FIFO check applies to default dispatch and to stable priorities per
  sender. The mixed-priority control changes message 2 to high priority.
  An unbounded stream of higher-priority work can also starve a lower level.
* **There is no public close or rejection path.** The tuple created by
  `SequentialDispatcher.post` retains `this` while queued. Cancellation
  models `~init` once the dispatcher can be unreachable. A removed turn
  can finish before the next cancellation check. The model conservatively
  permits cancellation during that turn. A blocked submitter still
  holding a dispatcher reference precludes finalization in the source.
  The model does not require future submissions, GC or cancellation.
* `NoLostSubmittedMessage` checks conservation in every state.
  `EventualDelivery` checks eventual publication for every accepted message.
  `CancellationTerminates` checks shutdown. With finite traffic, terminating
  handlers and weak fairness of `Work`, the Python checker verifies a
  strictly increasing bounded rank on every nonstuttering edge. Therefore
  every infinite behavior eventually stutters forever. Such a suffix is
  fair only if work is disabled. Python checks both obligations there and
  checks that submissions, completions and lifecycle stages never regress.

## Reproduction and controls

From this directory run

```sh
python3 bfs_stdx_actors_encoding.py --stdx /tmp/wt_stdx_enc_log
java -cp /path/to/tla2tools.jar tlc2.TLC -workers 1 -config ActorsMailbox.cfg ActorsMailbox.tla
```

Both searches reached 664 distinct states, 1,295 generated including
explicit stutters and the two initial states. TLC checked five temporal
branches. In temporary copies, removing the idle guard from `Start`
violated `SingleTurnIsolation` after four actions (TLC exit 12).
Removing `Publish` from `Work` and permitting explicit stuttering
violated `EventualDelivery` (exit 13). The Python script additionally
requires targeted actor, codec and identifier controls to fail as expected.

The binary alphabet covers all byte strings through length two and all
strings of length three through six over six boundary bytes. Base64 checks
every two- and three-sextet padded tail against decode plus canonical
re-encoding. Hex checks both cases, empty input, the four accepted
whitespace bytes, odd digits and transitions from fast to scalar loops.
No discrepancy was found in those bounded Base64 or hex checks.

URL tests cover ASCII strings through length two, a 15-character alphabet
through length three, all escaped octet pairs, malformed escapes and form
pairs. Encoders use uppercase hex. Full URL decoding preserves the
original spelling of reserved escapes such as `%2f`. Component decoding
yields `/`. Only form decoding maps literal `+` to space. Normalization
is checked on encoder outputs with varied escape case. The object-level
findings above are separate from the string round-trip tests.
