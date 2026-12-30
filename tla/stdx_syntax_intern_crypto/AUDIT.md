# Bounded audit of stdx streams, string interning and syntax positions

Reviewed `/tmp/wt_stdx_enc_log` at `6fdc0db8bfeedc1b2132bd5f17722f527ab3874f`.
Source paths below are relative to `src/stdx/`. The checks execute pure logic.
They compare wrapper decisions and ordered input transcripts without computing
digests, ciphertext, tags or keys. They assume successful native operations
except for the explicit finalization outcomes below.

## Results

TLC 2026.12.27.014309 completed with **753 distinct states**, 37,235 states
generated, depth 4, an empty queue and no errors. The configuration allows
binary words of length 0–5 and a two-symbol tag. Arbitrary chunks up to the
bound include a whole message in one step. Resets and empty calls can cycle.

Python completed in 0.75 s with exit code 0. BFS checks incoming edges even
when the destination was already visited.

| Positive search | States | Transitions |
| --- | ---: | ---: |
| Digest | 5,462 | 368,684 |
| Plain cipher loop | 5,462 | 360,491 |
| GCM decrypt loop | 2,058 | 181,221 |
| Serialized intern calls | 327 | 1,659 |
| Two interleaved callers | 3,027 | 18,783 |
| Syntax per starting position | 4,681 | 4,680 |

All 23 files in this manifest passed the anchor checker. The repository-wide
run reported 126 passed and 0 failed. Entries for other repositories were skipped.
Anchors check names and source patterns. They cannot establish model equivalence.

## Properties and boundaries

**Digest lifecycle.** A successful finish closes the stream. Further writes
(including empty writes) and finishes are rejected without a state change.
A wrong output length leaves an open stream usable. Successful reset clears
the transcript and permits another finish, even with no intervening data.
See `crypto/digest/sha256.cj:41-84`, `crypto/digest/sm3.cj:60-104` and
`crypto/digest/hmac.cj:251-307`. The model serializes calls per context.

**Cipher lifecycle.** SM4 creates and frees a context per stream invocation.
Reset means a new invocation and the closed-state guard models the end of
that context's lifetime. The plain loop can call update with length zero
on empty input. The models erase such calls from the transcript and use
finish for EOF. See `crypto/crypto/sm4.cj:532-589`,
`crypto/crypto/sm4.cj:619-635` and `crypto/crypto/sm4.cj:708-740`.

**Chunk equivalence.** TLC compares the incremental state to the unsplit
message. Python also retains update boundaries for binary messages up to
six symbols. Each accepted prefix must have exactly the same ordered payload
and suffix as a one-shot split. An empty successful finalization has a receipt
distinct from no receipt. For GCM decryption, short input or a failed final
must produce no publication. Only this path models deferred output. The
plain loop can write before finalization. See `crypto/crypto/sm4.cj:635-727`.
A separate positional check covered all 307,275 combinations of tag size
12–16, old tail length 0 through tag size, and read length 0–4096
(`crypto/crypto/sm4.cj:17-25`, `crypto/crypto/sm4.cj:89-95`).
Output values, native buffering, I/O failures and padding are outside scope.

**Interning.** The model includes unconfigured access, first configuration
wins, capacities 1 and 2, maximum length 1, empty and oversize bypasses,
and three eligible keys with two possible backing identities each. Hits
return the resident representative. Serialized calls preserve it until
eviction. Under interleaving, the map and LRU contain the same keys exactly
once. Live keys and their representatives form a content-preserving bijection.
The capacity bound applies when both callers are idle. See
`string_intern/intern_string.cj:42-73`, `string_intern/intern_string.cj:104-111`,
`string_intern/intern_string_pool.cj:16-60`, `string_intern/lru_memory_cache.cj:28-39`
and `string_intern/concurrent_skiping_link_list.cj:40-59,80-85,120-130`.
The model assumes stable string contents, completed lock operations and
atomic size observations. It separates lookup, put, size read and release.
It does not establish memory visibility or deadlock freedom.

**Syntax.** For both (1,1) and (3,7), Python enumerates up to four leaves
from eight samples covering ASCII, Unicode, spaces, repeated hashes and
newlines, and a multiline value containing CRLF. It checks every two-part
grouping against a rune scan. Half-open token spans must be ordered,
nonoverlapping, inside the parent and at the expected coordinates. Skipped
spaces still advance the cursor. Token ends are inferred from movement.
The scope is one file with valid starts and no integer overflow or CRLF
split between leaves. See `syntax/code_position.cj:53-63,108-114,126`,
`syntax/offset.cj:19-52`, `syntax/syntax_node_impl.cj:78-97,147-176`
and `syntax/syntax_tree_node.cj:95-142,153-157`.

## Logic edge cases

### [FIND] Concurrent misses can return different representatives

The BFS trace starts with capacity 1. Both callers miss on the same content,
then T0 puts a0 and T1 puts a1. Size stays 1. Each returns its own candidate
and the cache retains a1. This breaks stable backing identity without eviction.
String contents still compare equal. The overloads perform separate lookup
and insertion in `string_intern/intern_string_pool.cj:35-39,54-59`.
The proxy delegates them separately in `string_intern/cache_proxy.cj:35-49`.
The locks cover individual operations in `string_intern/base_memory_cache.cj:65-73`
and `string_intern/base_double_linked_list_memory_cache.cj:85-95`.

### [FIND] A capacity-one pool can evict its newest entry

Replaying serialized inserts of a and b produced LRU order [b, a] followed
by an empty pool. At size 2 the configured release chunk is 2. Both entries
are removed before b returns. This is a retention edge case within the
capacity bound. The size sample also occurs outside the put lock, so an
over-capacity state can be visible before release. See
`string_intern/intern_string_pool.cj:18-23`, `string_intern/base_memory_cache.cj:90-92`
and `string_intern/base_double_linked_list_memory_cache.cj:66-77,85-107`.

### [FIND] Annotation identifier width can exceed its parent

For an accepted identifier such as 中, the model of `@中` starts the name
at (1,2). Its UTF-8 byte count gives end (1,5), while the parent ends at
(1,3) by rune count. The builder creates a valued terminal and the translator
records its start in `syntax/syntax_node_impl_creator.cj:208-218` and
`syntax/syntax_node_impl_translator.cj:460-466`. Compare the addition of
`identifier.size` in `syntax/syntax_tree_node.cj:336-338` with the parent
range in `syntax/syntax_tree_node.cj:364-367` and rune counting in
`syntax/offset.cj:31-43`. The witness assumes identifier acceptance.
The native identifier checker was not run.

### [FIND] Several digest resets discard the initializer status

Source review found an unchecked return in `crypto/digest/md5.cj:65-68`,
`crypto/digest/sha1.cj:65-68`, `crypto/digest/sha224.cj:65-68`,
`crypto/digest/sha256.cj:65-68`, `crypto/digest/sha384.cj:65-68` and
`crypto/digest/sha512.cj:65-68`. If the initializer returns a non-success
status without throwing, reset still clears `hasFinished`. The helpers
return the status after checking symbol availability in
`crypto/digest/native.cj:323-363,371-376`. The SHA256 constructor checks
it in `crypto/digest/native.cj:185-190`. This conditional case is outside
the successful-reset assumption. No native failure was induced.

## Controls and reproduction

The Python run requires all 18 injected faults to fail the intended check.
They cover reuse, sizing, empty writes, stale reset data, dropped chunks,
tail movement, premature output, identity, LRU consistency, capacity,
configuration and span errors. It separately requires the concurrent-miss
and annotation witnesses above. On temporary TLC copies, allowing writes
after closure violated `NoReuseWithoutReset`. Suppressing short-read overflow
or retaining input across reset violated `ChunkEquivalence`.

Run from the formal repository root with the supplied JRE and jar.

```sh
python3 scripts/check_source_anchors.py --stdx /tmp/wt_stdx_enc_log --no-siblings
cd tla/stdx_syntax_intern_crypto
python3 bfs_stdx_syntax_intern_crypto.py
(
  scratch=$(mktemp -d "$PWD/.check.XXXXXX") || exit 1
  trap 'find "$scratch" -depth -delete' EXIT
  TMPDIR="$scratch" /tmp/npt_tlc_dl/jre/bin/java -XX:-UsePerfData -XX:+UseParallelGC \
    -Xmx512m -Djava.io.tmpdir="$scratch" -Duser.home="$scratch" \
    -cp /tmp/npt_tlc_dl/tla2tools.jar tlc2.TLC -workers 1 -metadir "$scratch/states" \
    -config CryptoStreamState.cfg CryptoStreamState.tla
)
```
