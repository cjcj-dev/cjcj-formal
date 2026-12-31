# ObjectPool, Random and Regex verification

## Status at v0.0.10

The name overload of `matchPosition` now calls the numeric overload, so an unreturned trailing group raises IllegalArgumentException instead of an array bounds error. The Python model covers this. The TLA+ file was edited to match but TLC was not run.

Run `python3 run_stdlib_regex_pool_random.py` from this directory. The runner
reads `wt_009_stdlib` next to the formal repository. Set `STDLIB_ROOT` to
select another checkout. It validates the manifest and the threshold, loop
guard and result expression in all eight bounded integer overloads.

Z3 is required through Python, a shared library or the CLI. Each query has a
15,000 ms timeout. Every domain must be satisfiable and every negated theorem
unsatisfiable. Unknown results fail the run. TLC runs when available through
Java and `TLA2TOOLS_JAR`, the local tool cache or a `tlc` launcher. Its
temporary files stay in this directory. The checks use algorithm models and
read-only source anchors. They do not invoke Cangjie or PCRE2.

## Results and bounds

The source checkout inspected had HEAD `114939eb29a9d00899ced18572c54f5220076701`.
Python BFS and TLC agreed on both state counts. TLC also checked the temporal
properties. Six fault injections must violate their designated invariants in
both checkers. Python checks three additional Random mutations, and Z3
requires satisfiable counterexamples to three incorrect claims.

| Component | Scope | Distinct states |
| --- | --- | ---: |
| ObjectPoolHandoff | 2 clients, 2 shards, 2 fast slots each, 3 identities | 21,281 |
| RegexMatcherProgress | Scan, group lookup and cache as independent initial cases | 2,679 |

- **Pool**. Each CAS, payload transfer, publication and reclamation is a
  separate step. A caller returns each borrowed identity at most once. A
  configured reset succeeds and preserves identity. The queue is a FIFO
  with atomic operations. Allocation beyond the identity bound models a
  fresh object that is discarded after use. Weak fairness of the owner's
  local steps gives eventual publication or reclamation. No scheduler,
  memory-order or queue implementation is verified. Z3 checks the real
  64-shard mask and 128 fast slots. Overflow has no modeled fixed capacity.
- **Random**. The proof counts accepted inputs for each residue under
  uniform draws. It assumes independent retries and makes no distribution
  claim about the generator. Z3 checks the word update, in-place indexing
  and dyadic unit interval. The masked integers have at most 11, 24 or 53
  significant bits, and the smallest positive result is normal in each
  destination type. Python compares four seeded streams against an
  unrolled recurrence across refills, exercises rounding and exhausts the
  8-bit signed and unsigned domains.
- **Regex**. Scans cover 0–4 bytes, all continuation layouts, valid starting
  boundaries and arbitrary well-formed matches. With weak fairness and no
  reset, a miss ends the loop and every success decreases the remaining
  rank. Z3 generalizes the rank to lengths with representable size plus one.
  The terminal native sentinel corresponds to that same exit. Group checks
  cover numeric and resolved named indices at returned pair counts 1, 2, 3,
  64 and 65. A named trailing group can exceed the returned vector. The
  model accounts for checked indexing at `regex/match_data.cj:106`.
  The cache models two colliding keys, two thread-local caches and three
  handle generations per key. It combines the locked lookup or replacement
  with TLS installation and checks caller and cache reference counts after
  eviction. Private losing compilations and deferred releases are abstracted.

## Non-blocking source findings

Both examples use a fresh deprecated Matcher for pattern `a`, subject `ba`
and region `[0,1)`. Paths below are relative to `stdlib/libs/std/`.

- **[FIND]** `regex/regex.cj:179` and `regex/native/regex_match.c:939`
  bound the search cursor but count a returned span outside the region.
  The byte scanner reports one match. `find()` rejects the span at
  `regex/matcher.cj:94`. The native loop has the same limit rule.
- **[FIND]** `regex/matcher.cj:165` searches the whole remaining subject.
  Replacing with `X` yields `bX`. The assignment at `regex/matcher.cj:177`
  then leaves the public region inverted at `[2,1)`.
