# Wave 36 CHIR algebra findings

The three SAT witnesses below use the production rules in `CJCJ_ROOT`. Run `python3 counterexamples.py` to replay them. They are separate from the 408 deliberately mutated negative controls. None establishes a wrong-code result in a reachable optimized program.

## 1. Grouping changes the precision of a masked join

**Source** — `packages/chir/src/opt/ArenaRangeAnalysis.cj:123` in `ArenaJoinFact`, especially lines 123–127 and 131, and `packages/chir/src/opt/ArenaRangeAnalysis.cj:107` in `ArenaNumber.Normalize`.

**Z3 SAT counterexample** — Use UInt8, `refine=true`, `widen=false` and three singleton inputs with the default UInt64 mask. Let `A=[0,0]`, `B=[1,1]`, `C=[4,4]`. The two groupings disagree on whether the result contains 2.

| Expression | Interval | Stored possibleBits | Admits 2 |
| --- | --- | --- | --- |
| (A join B) join C | [0,4] | 18446744073709551615 | yes |
| A join (B join C) | [0,4] | 5 | no |

Joining 0 and 1 first drops a redundant mask. The next merge has one nonsingleton and two default masks, so it skips the bit union. Joining 1 and 4 first preserves the informative mask 5. Both answers contain the three input values. This disproves associativity for the refined operation and can make optimization precision depend on predecessor order. The rank hull remains associative.

**Recommended fix** — Compute the union of effective masks on every refined integer join, including the default-mask nonsingleton case. Retain the widening rule separately. Check all permutations of the example and re-evaluate the cost and associativity of the normalized domain before relying on it as a semilattice.

## 2. A disconnected edge can pass the edge-dominance query

**Source** — `packages/chir/src/opt/ArenaDominators.cj:47` and `packages/chir/src/opt/ArenaDominators.cj:55` in `ArenaDominators.EdgeDominates`. The class comment at lines 5–7 says queries about dead code answer false. `ArenaDominators.Dominates` checks both ranks at line 37.

**Z3 SAT counterexample** — In one group with entry 0, use only edges `0 → 3` and `1 → 2`. Set block 2 flags to zero. Reachability from 0 is false for 1 and 2. The unique predecessor of 2 is 1, so `edges=1` and `EdgeDominates(1,2)=true`. The loop never tests an alternative predecessor.

**Impact** — This is a query contract discrepancy. The observed caller visits ranked blocks in `packages/chir/src/opt/ArenaTypeNarrowing.cj:97` (`ArenaTypeNarrowing.Walk`) before asking the edge questions at lines 252 and 255. That traversal excludes this witness.

**Recommended fix** — Reject the query if either endpoint fails `Reachable`, or explicitly document and enforce a reachable-source precondition. Add a disconnected two-block regression case alongside the parallel-edge checks.

## 3. The NA strategy skips a representable signed remainder

**Source** — `packages/chir/src/opt/ArenaConstAnalysis.cj:179`–181 in `FoldInteger` and `packages/chir/src/OverflowChecking.cj:253`–256 in `IsSignedModOverflow`. The range transfer also conservatively returns Top for a signed interval containing this pair at `packages/chir/src/opt/ArenaRangeAnalysis.cj:1977` in `ArenaRangeAnalysis.DivRemBounds`.

**Z3 SAT counterexample** — With Int8, `kind=MOD`, `strategy=NA`, `x=-128`, `y=-1`, the canonical cells are `0xffffffffffffff80` and `0xffffffffffffffff`. The divisor is nonzero. The combined DIV/MOD guard returns unknown. Z3 signed remainder is 0 and the overflow helper returns `(false, 0)`. The distinct division operation would overflow.

**Impact** — The two layers have different precision. The conservative refusal to fold under NA may be intentional. No division-by-zero path or incorrect folded literal follows from this witness.

**Recommended fix** — If NA permits this fold, limit the signed-minimum exception to DIV and return zero for the MOD special case. Keep the zero-divisor check and test each signed width. If NA deliberately defers this operation, document that exception and test the deferral explicitly.

## Remaining scope

No further source discrepancy was established in the modeled pure operations, erasure guards, type facts or dispatch checks. The bounded checks and their assumptions are described in [README.md](README.md).
