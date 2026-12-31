# Wave 34 findings

All paths below are relative to `stdlib/libs/std/` in `STDLIB_ROOT`. The 21 Z3 SAT queries use the original branch conditions and concrete inputs. They are independent of the negative controls in `run.py`. The examples describe source-level paths, with native match results supplied as indicated. They do not claim execution of a compiled Cangjie program.

## core

- **C1 — zero-length copy contract.** `core/array.cj:860`, `:888` and `:1839`, `Array.copyTo`. The main overload documents index exceptions at lines 854–856. SAT on each overload with `srcStart=-1, dstStart=0, copyLen=0` returns before checking either index. No memory is accessed. Document the no-op exception to validation or validate the indices before the early return.
- **C2 — unchecked backward cursor.** `core/char_extension.cj:209` and `:213`, `Rune.getPreviousFromUtf8`. SAT with `arr=[0x61], index=2` gives `i=1`, outside the one-byte array. The checked subscript fails before the UTF-8 error path. Validate `0 < index <= arr.size` before subtracting, which also avoids wrapping at Int64.Min.
- **C3 — decoding past the requested prefix.** `core/char_extension.cj:218`, `Rune.getPreviousFromUtf8`, calls `Rune.fromUtf8` at `core/char_extension.cj:166` with the full array end. SAT with `arr=[0xC3,0xA9], index=1` gives `start=0, decoded_end=2`. The prefix through byte zero contains no complete rune, contrary to the prefix interpretation at lines 204–205. Pass the cursor as the exclusive decoder limit or explicitly require and check a code point boundary.

The comment in `core/option.cj:172` describes an earlier compiler/runtime problem with generic local payloads. The algebraic models do not model heap references or reproduce that report.

## regex

- **R1 — full match uses whole input.** `regex/matcher.cj:46`, `:49` and `:52`, `Matcher.fullMatch`. The contract at lines 42–43 says entire region. R1a is SAT for input `ab`, pattern `ab`, region `[0,1)`, match `[0,2)` accepted. R1b is SAT for the same input, pattern `b`, region `[1,2)` with an exact candidate rejected before searching. Anchor at the region start and constrain matching to the region end. Check both returned endpoints.
- **R2 — prefix escapes region.** `regex/matcher.cj:65`, `Matcher.matchStart`, and `regex/regex.cj:400`, `Regex.findAt`. SAT for `ab`, pattern `ab`, region `[0,1)`. The anchored call can return `[0,2)` because it receives the full length. Pass the upper bound through the anchored operation and validate the returned span.
- **R3 — collection and region disagree.** `regex/matcher.cj:134`, `Matcher.findAll`. SAT for input `ab`, pattern `a`, region `[1,2)`. Whole-input search returns `[0,1)` while `region()` still reports `[1,2)`. The comment at line 131 mentions reset, but no reset occurs. Either reset explicitly and document whole-input semantics or enumerate only within the configured region.
- **R4 — byte match cannot always become a String.** `regex/regex.cj:152`, `BytePattern.next`, via `Regex.find` at `regex/regex.cj:385`, and `regex/match_data.cj:40`, `MatchData.matchString`. SAT under normal options and LF newline mode with pattern `a.` on `aé` (bytes `61 C3 A9`). The span `[0,2)` is ordered and within length 3, yet byte 2 is 169, a continuation. `String.[]` rejects this endpoint at `core/string.cj:3186`. Define byte-mode retrieval explicitly, offer byte results for partial runes, and require complete scalar boundaries for String retrieval.
- **R5 — exception contract.** `regex/match_data.cj:49`, `MatchData.matchString`, delegates to `MatchData.matchPosition` at `regex/match_data.cj:90`–`91`. SAT with `pairCount=1, group=1` reaches IllegalArgumentException. Line 46 promises IndexOutOfBoundsException. Align the documented and thrown exception types, including the disabled-group path at line 88.

## ast

- **A1 — mutable children invalidate concatenation length.** `ast/tokens.cj:574`–`576`, `ConcatTokens.init`, `ast/tokens.cj:216`, `Tokens.remove`, and `ast/tokens.cj:597`, `ConcatTokens.get`. SAT with one token in each child and index 1. Remove the left token through its original reference. Cached size stays 2 while actual size becomes 1. The parent passes the index and routes it to right index 1 of length 1. Snapshot children or invalidate cached sizes when a shared child changes.
- **A2 — cyclic concatenation.** `ast/tokens.cj:644`–`645`, `ConcatTokens.append`, and `ast/tokens.cj:593`–`597`, `ConcatTokens.get`. SAT for `P = left + right` with lengths 1 and 0, then `P.append(P)` followed by `left.remove(0)`. The new right child is `Q = right + P`. Cached sizes are 2 and 1. Both left sizes are now zero, so `P[0] → Q[0] → P[0]` repeats with no decrease. Prevent cycles by immutable concatenation or snapshot the appended sequence before a potentially aliasing update.
- **A3 — empty raw body falls through.** `ast/totokens.cj:194` and `:198`, `String.toTokens`. SAT for `##""##` with two hashes, six runes and `fixlen=3`. The strict inner length test fails and line 204 treats the whole spelling as an ordinary body. If raw literal conversion includes empty bodies, accept equality at both length tests while retaining prefix and suffix verification.
- **A4 — delimiter width.** `ast/totokens.cj:155` and `:160`, `countDelimiter`. SAT with 65,536 leading hashes, a quoted body, and matching trailing hashes. Counting reaches 65,536 but the UInt16 low bits are 0. This is a representability failure, whether checked overflow throws or wrapping loses the count. Count in Int64 and reject unsupported widths before narrowing or constructing repeated prefixes.
- **A5 — intentionally non-round-tripping raw rendering.** `ast/tokens.cj:513`–`514`, `tokenToString`. SAT for a raw body ending in a single backslash with one hash and double quotes. The character after the opening hash is 92 instead of quote 34. Lines 501–505 acknowledge the compatibility behavior. Document the exception to round-trip guarantees or use a re-lexable escaped literal for this case.
- **A6 — wire count width.** `ast/tokens.cj:310` and `:319`, `Tokens.toBytes`. SAT for logical count 4,294,967,296, attainable as a logical length by doubling a shared one-token concatenation 32 times. UInt32 low bits are 0. This is a conditional serialization limit. The witness does not assume that allocation or traversal of that many tokens succeeds. Reject counts above UInt32.Max before sizing and allocation.

## argopt

All three examples concern the deprecated `ArgOpt` implementation.

- **P1 — dash-prefixed detached value.** `argopt/arg_opt.cj:361`–`366`, `ParserHelper.doLongParser`. SAT for long specs `["testA=", "testB"]`, argv `["--testA", "--testB"]`, index 0, split -1. Both slots are consumed, including next byte 45 at the start of the second option. This conflicts with line 98. Enforce the documented prefix policy or document consumption of any following token.
- **P2 — short option splits a rune.** `argopt/arg_opt.cj:377`, `ParserHelper.doShortParser`. SAT for `-é`, bytes `2D C3 A9`. The size is 3, so line 373 allows a two-byte slice ending at continuation byte 169. `String.[]` rejects it before option lookup. Check the ASCII option byte before slicing or split by rune.
- **P3 — value marker becomes a flag.** `argopt/arg_opt.cj:378`–`388`, `ParserHelper.doShortParser`. SAT for short format `a:` and argv `["-:"]`. The colon matches index 1 of a two-byte format and is accepted as a standalone flag. Index only the letters in parsed specifications and keep the colon as metadata.

## env and process

- **E1 — different empty-key policies.** `env/env.cj:114`, `isValidEnvKey`, and `process/process.cj:1173`, `snapshotValidatedEnvironment`. SAT with key length 0, value `v`, no NUL or embedded equals. The process snapshot accepts the entry while the environment mutation validator rejects it. Decide whether the APIs should share key policy and reuse the validator or document this distinction. No claim is made about OS acceptance.

## reflect and random

No additional source discrepancy was found in the modeled reflection paths or random samplers. Reflection assumes valid native metadata storage for the reported counts. Uniformity is conditional on independent uniform draws.
